// Circuit model for the ROM programmer test (tests/romprog/test_romprog.py).
//
// Builds tools/romprog/romprog.ino against Arduino.h (this folder) and models, from the wiring list
// (wiring_gen.h, generated from tools/romprog/romprog.py WIRING):
//   - the Nano's ports (output = PORT bit, input = what drives the net; pull-ups on WE#/OE#/CE#),
//   - two cascaded 74HC595 (shift on SRCLK rising, storage on RCLK rising, QH' feeds the next SER;
//     TI SCLS041J function table),
//   - an SST39SF010A (Microchip DS20005022C): read when CE# and OE# low and WE# high; address latched on
//     the later falling edge of WE#/CE#, data on the earlier rising edge; the command sequences of Table 4
//     (address A14-A0 compared); Byte-Program clears bits only; 4 KB sectors; software ID BF/B5;
//     Toggle Bit DQ6 and Data# Polling DQ7 while busy; writes ignored while busy; OE# low inhibits writes.
//     Busy times: program 14 us (TBP max 20), sector erase 18 ms and chip erase 70 ms (typical).
// Model violations (bus contention, write with an undriven data bus, read of a floating bus, a write cycle
// the flash ignores because OE# is low) print "SIM ERROR" on stderr and exit with code 3.
//
// The serial port is a pseudo-terminal: the first line on stdout is its path. Faults: environment SIM_FAULT
// = dq3_stuck (DQ3 reads and programs as 0), slow_erase (chip erase takes 600 ms).
#include "Arduino.h"

#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

#include <algorithm>
#include <string>
#include <vector>

#include "wiring_gen.h"

Reg PORTB('P', 'B'), PORTC('P', 'C'), PORTD('P', 'D'), DDRB('D', 'B'), DDRC('D', 'C'), DDRD('D', 'D');
PinReg PINB{'B'}, PINC{'C'}, PIND{'D'};
SimSerial Serial;

static uint64_t now_ns = 0;
static const uint64_t T_ACCESS = 125;   // one register access: sbi/cbi at 16 MHz is 2 cycles
static int master_fd = -1;
static std::string fault;

[[noreturn]] static void sim_error(const char *msg) {
  fprintf(stderr, "SIM ERROR: %s (t = %.3f ms)\n", msg, now_ns / 1e6);
  exit(3);
}

uint32_t micros() { now_ns += T_ACCESS; return (uint32_t)(now_ns / 1000); }
uint32_t millis() { now_ns += T_ACCESS; return (uint32_t)(now_ns / 1000000); }
void delayMicroseconds(unsigned int us) { now_ns += (uint64_t)us * 1000; }

// ------------------------------------------------------------------------------------------ wiring
struct NanoPin { char port; int bit; };
static NanoPin nano_pin(const std::string &name) {   // Arduino AVR core, variants/standard/pins_arduino.h
  if (name[0] == 'D') {
    int n = atoi(name.c_str() + 1);
    return n < 8 ? NanoPin{'D', n} : NanoPin{'B', n - 8};
  }
  return NanoPin{'C', atoi(name.c_str() + 1)};
}

static NanoPin pin_dq[8], pin_a16, pin_we, pin_oe, pin_ce, pin_ser, pin_srclk[2], pin_rclk[2];
static bool pullup_we, pullup_oe, pullup_ce;
static int q_to_a[2][8];                // 595 chip (0 = U2, 1 = U3), output QA..QH -> flash address bit

static bool find_from(const std::string &to, std::string *from, std::string *note = nullptr) {
  for (const auto &w : WIRES)
    if (to == w.to) { *from = w.from; if (note) *note = w.note; return true; }
  return false;
}

static NanoPin need_nano(const std::string &to, bool *pullup = nullptr) {
  std::string from, note;
  if (!find_from(to, &from, &note) || from.rfind("Nano ", 0) != 0) {
    fprintf(stderr, "SIM ERROR: wiring: nothing from the Nano drives %s\n", to.c_str());
    exit(3);
  }
  if (pullup) *pullup = note.find("pull-up") != std::string::npos;
  return nano_pin(from.substr(5));
}

static void load_wiring() {
  for (int i = 0; i < 8; i++) pin_dq[i] = need_nano("U1 DQ" + std::to_string(i));
  pin_a16 = need_nano("U1 A16");
  pin_we = need_nano("U1 WE#", &pullup_we);
  pin_oe = need_nano("U1 OE#", &pullup_oe);
  pin_ce = need_nano("U1 CE#", &pullup_ce);
  pin_ser = need_nano("U2 SER");
  pin_srclk[0] = need_nano("U2 SRCLK");
  pin_srclk[1] = need_nano("U3 SRCLK");
  pin_rclk[0] = need_nano("U2 RCLK");
  pin_rclk[1] = need_nano("U3 RCLK");
  std::string from;
  if (!find_from("U3 SER", &from) || from != "U2 QH'") sim_error("wiring: U3 SER is not fed from U2 QH'");
  static const char *Q[8] = {"QA", "QB", "QC", "QD", "QE", "QF", "QG", "QH"};
  for (int c = 0; c < 2; c++)
    for (int q = 0; q < 8; q++) q_to_a[c][q] = -1;
  for (const auto &w : WIRES) {
    std::string f = w.from, t = w.to;
    if ((f.rfind("U2 Q", 0) == 0 || f.rfind("U3 Q", 0) == 0) && f != "U2 QH'" && t.rfind("U1 A", 0) == 0) {
      int c = f[1] == '2' ? 0 : 1;
      for (int q = 0; q < 8; q++)
        if (f.substr(3) == Q[q]) q_to_a[c][q] = atoi(t.c_str() + 4);
    }
  }
  bool seen[16] = {};
  for (int c = 0; c < 2; c++)
    for (int q = 0; q < 8; q++) {
      int a = q_to_a[c][q];
      if (a < 0 || a > 15 || seen[a]) sim_error("wiring: 595 outputs do not map one-to-one onto A0-A15");
      seen[a] = true;
    }
}

// ------------------------------------------------------------------------------------------ nano ports
static Reg &port_reg(char p) { return p == 'B' ? PORTB : p == 'C' ? PORTC : PORTD; }
static Reg &ddr_reg(char p) { return p == 'B' ? DDRB : p == 'C' ? DDRC : DDRD; }
static bool is_out(NanoPin p) { return ddr_reg(p.port).v & (1u << p.bit); }
static int out_level(NanoPin p) { return (port_reg(p.port).v >> p.bit) & 1; }

static int control_level(NanoPin p, bool pullup) {
  if (is_out(p)) return out_level(p);
  if (pullup) return 1;
  sim_error("a control line floats (input, no pull-up)");
}

// ------------------------------------------------------------------------------------------ 74HC595 x2
static uint8_t shreg[2], store[2];
static int prev_srclk[2], prev_rclk[2];

static uint32_t address() {
  uint32_t a = 0;
  for (int c = 0; c < 2; c++)
    for (int q = 0; q < 8; q++)
      if ((store[c] >> q) & 1) a |= 1u << q_to_a[c][q];
  if (out_level(pin_a16) && is_out(pin_a16)) a |= 0x10000;
  return a;
}

static void update_595() {
  int sr[2] = {out_level(pin_srclk[0]), out_level(pin_srclk[1])};
  int rc[2] = {out_level(pin_rclk[0]), out_level(pin_rclk[1])};
  int ser_in[2] = {out_level(pin_ser), (shreg[0] >> 7) & 1};   // QH' before the edge (hold time 0)
  for (int c = 0; c < 2; c++)
    if (sr[c] && !prev_srclk[c]) shreg[c] = (uint8_t)((shreg[c] << 1) | ser_in[c]);
  for (int c = 0; c < 2; c++)
    if (rc[c] && !prev_rclk[c]) store[c] = shreg[c];
  for (int c = 0; c < 2; c++) { prev_srclk[c] = sr[c]; prev_rclk[c] = rc[c]; }
}

// ------------------------------------------------------------------------------------------ SST39SF010A
static std::vector<uint8_t> mem(0x20000);
static int we = 1, oe = 1, ce = 1;
static uint32_t latched_addr;
static int cmd_state = 0;               // 0 read, 1 AA, 2 AA 55, 3 program (next write is data),
                                        // 4 80, 5 80 AA, 6 80 AA 55
static bool id_mode = false;
static uint64_t busy_until = 0;
static bool busy_erase = false;
static uint8_t busy_data = 0;
static int toggle = 0;
static long writes_inhibited = 0;

static bool busy() { return now_ns < busy_until; }
static bool outputs_on() { return !ce && !oe && we; }

static uint8_t flash_out() {
  uint32_t a = address();
  if (busy()) {
    uint8_t dq7 = busy_erase ? 0 : (uint8_t)(~busy_data & 0x80);
    return (uint8_t)(dq7 | (toggle ? 0x40 : 0));
  }
  uint8_t v;
  if (id_mode) v = (a & 0x1FFFE) == 0 ? ((a & 1) ? 0xB5 : 0xBF) : 0x00;
  else v = mem[a];
  if (fault == "dq3_stuck") v &= (uint8_t)~0x08;
  return v;
}

static uint8_t nano_data_bus() {
  uint8_t d = 0;
  int driven = 0;
  for (int i = 0; i < 8; i++)
    if (is_out(pin_dq[i])) { driven++; d |= (uint8_t)(out_level(pin_dq[i]) << i); }
  if (driven != 8) sim_error("write cycle with the data bus not driven by the Nano");
  return d;
}

static void write_cycle(uint32_t a, uint8_t d) {
  if (busy()) return;                   // commands during an internal operation are ignored
  uint32_t a15 = a & 0x7FFF;
  switch (cmd_state) {
    case 0:
      if (a15 == 0x5555 && d == 0xAA) cmd_state = 1;
      else if (d == 0xF0) id_mode = false;
      return;
    case 1: cmd_state = (a15 == 0x2AAA && d == 0x55) ? 2 : 0; return;
    case 2:
      cmd_state = 0;
      if (a15 != 0x5555) return;
      if (d == 0xA0) cmd_state = 3;
      else if (d == 0x80) cmd_state = 4;
      else if (d == 0x90) id_mode = true;
      else if (d == 0xF0) id_mode = false;
      return;
    case 3:
      cmd_state = 0;
      if (fault == "dq3_stuck") d &= (uint8_t)~0x08;
      mem[a] &= d;
      busy_erase = false;
      busy_data = d;
      busy_until = now_ns + 14000;
      return;
    case 4: cmd_state = (a15 == 0x5555 && d == 0xAA) ? 5 : 0; return;
    case 5: cmd_state = (a15 == 0x2AAA && d == 0x55) ? 6 : 0; return;
    case 6:
      cmd_state = 0;
      if (d == 0x30) {
        uint32_t base = a & 0x1F000;
        for (uint32_t i = 0; i < 0x1000; i++) mem[base + i] = 0xFF;
        busy_erase = true;
        busy_until = now_ns + 18000000ull;
      } else if (d == 0x10 && a15 == 0x5555) {
        std::fill(mem.begin(), mem.end(), 0xFF);
        busy_erase = true;
        busy_until = now_ns + (fault == "slow_erase" ? 600000000ull : 70000000ull);
      }
      return;
  }
}

static void update_flash() {
  int nwe = control_level(pin_we, pullup_we);
  int noe = control_level(pin_oe, pullup_oe);
  int nce = control_level(pin_ce, pullup_ce);
  bool was_on = outputs_on();
  // address latched on the later falling edge of WE# / CE#
  if ((we && !nwe && !nce) || (ce && !nce && !nwe)) latched_addr = address();
  // data latched on the earlier rising edge of WE# / CE#, ending a write cycle
  bool ending = (!we && !ce) && (nwe || nce);
  if (ending) {
    if (!oe) { writes_inhibited++; sim_error("write cycle with OE# low (inhibited by the flash)"); }
    write_cycle(latched_addr, nano_data_bus());
  }
  we = nwe; oe = noe; ce = nce;
  if (outputs_on() && !was_on) toggle ^= 1;   // a new read access: DQ6 toggles while busy
  if (outputs_on())
    for (int i = 0; i < 8; i++)
      if (is_out(pin_dq[i])) sim_error("bus contention: flash outputs on while the Nano drives the data bus");
}

void sim_reg_written(char, char) {
  now_ns += T_ACCESS;
  update_595();
  update_flash();
}

uint8_t sim_pin_read(char port) {
  now_ns += T_ACCESS;
  uint8_t v = 0;
  for (int b = 0; b < 8; b++) {
    NanoPin p{port, b};
    int level;
    if (is_out(p)) {
      level = out_level(p);
    } else {
      int dq = -1;
      for (int i = 0; i < 8; i++)
        if (pin_dq[i].port == port && pin_dq[i].bit == b) dq = i;
      if (dq < 0) { level = 0; }
      else if (!outputs_on()) sim_error("read of the data bus while the flash outputs are off (floating)");
      else level = (flash_out() >> dq) & 1;
    }
    v |= (uint8_t)(level << b);
  }
  return v;
}

// ------------------------------------------------------------------------------------------ serial
static std::vector<uint8_t> rx;
static size_t rx_pos = 0;

int SimSerial::available() {
  if (rx_pos < rx.size()) return (int)(rx.size() - rx_pos);
  rx.clear();
  rx_pos = 0;
  struct pollfd pf = {master_fd, POLLIN, 0};
  if (poll(&pf, 1, 1) > 0) {
    uint8_t b[4096];
    ssize_t n = ::read(master_fd, b, sizeof b);
    if (n > 0) rx.assign(b, b + n);
  }
  if (rx.empty()) now_ns += 1000000;    // one idle millisecond
  return (int)rx.size();
}

int SimSerial::read() { return available() ? rx[rx_pos++] : -1; }

size_t SimSerial::write(const uint8_t *b, size_t n) {
  size_t done = 0;
  while (done < n) {
    ssize_t k = ::write(master_fd, b + done, n - done);
    if (k > 0) done += (size_t)k;
    else usleep(1000);
  }
  return n;
}

void SimSerial::print(const char *s) { write((const uint8_t *)s, strlen(s)); }

void SimSerial::print(uint32_t v, int) {
  char b[12];
  snprintf(b, sizeof b, "%X", (unsigned)v);
  print(b);
}

// ------------------------------------------------------------------------------------------ main
#include "romprog.ino"

int main() {
  if (getenv("SIM_FAULT")) fault = getenv("SIM_FAULT");
  load_wiring();
  srand(1);
  for (auto &b : mem) b = (uint8_t)rand();   // a used chip: must be erased before programming
  master_fd = posix_openpt(O_RDWR | O_NOCTTY);
  if (master_fd < 0 || grantpt(master_fd) || unlockpt(master_fd)) { perror("pty"); return 2; }
  const char *slave = ptsname(master_fd);
  int sfd = open(slave, O_RDWR | O_NOCTTY);   // kept open so the line settings stay
  struct termios t;
  tcgetattr(sfd, &t);
  cfmakeraw(&t);
  tcsetattr(sfd, TCSANOW, &t);
  printf("%s\n", slave);
  fflush(stdout);
  // the pins come up as inputs: the pull-ups hold WE#, OE#, CE# high
  setup();
  for (;;) loop();
}
