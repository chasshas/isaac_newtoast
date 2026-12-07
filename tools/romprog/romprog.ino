// ROM programmer for the SST39SF010A (PROPOSED, DL-025).
//
// Arduino Nano (ATmega328P, 5 V) + two 74HC595 (address A0-A15) + the flash on its PLCC32-to-DIP32 adapter.
// Wiring: tools/romprog/README.md (generated from WIRING in tools/romprog/romprog.py). PC side:
// python3 tools/romprog/romprog.py. Tested against a model of the circuit and of the flash:
// tests/romprog/test_romprog.py (no hardware).
//
// Pins (Arduino name = AVR port bit):
//   D2-D7  = PD2-PD7  flash DQ0-DQ5          D8, D9 = PB0, PB1  flash DQ6, DQ7
//   D10    = PB2      595 SER (first 595)     D11    = PB3       595 SRCLK (both)
//   D12    = PB4      595 RCLK (both)         D13    = PB5       on-board LED: busy
//   A0     = PC0      flash A16               A1     = PC1       flash WE#
//   A2     = PC2      flash OE#               A3     = PC3       flash CE#
// 16 address bits are shifted A15 first, so the first 595 ends up with A0-A7 on QA-QH and the second one
// (fed from QH' of the first) with A8-A15.
//
// Flash figures (Microchip SST39SF010A data sheet DS20005022C, tests/datasheets/sst39sf010a.txt):
// commands from Table 4; TBP 20 us, TSE 25 ms, TSCE 100 ms (max); TWP 40 ns, TWPH 30 ns, TDS 40 ns,
// TAH 30 ns (min); TIDA 150 ns. 74HC595 (TI SCLS041J): RCLK to Q 37 ns max at 4.5 V. Every pulse and wait
// here is 1 us or more, far above these.
//
// Serial protocol (115200 baud, lines end in '\n'; the board prints "READY ROMPROG 2" after a reset):
//   V                    -> OK ROMPROG 2
//   I                    -> OK <manufacturer id> <device id>      (hex; SST39SF010A: BF B5)
//   K                    -> OK <key>                               erase key, valid for the next line only
//   C <key>              -> OK | ERR erase timeout                 chip erase
//   S <addr> <key>       -> OK | ERR erase timeout                 erase the 4 KB sector holding addr
//   W <addr> <n> <sum>   then n raw bytes (n 1-256, sum = 16-bit sum of the bytes, hex)
//                        -> OK | ERR checksum | ERR timeout <addr> | ERR verify <addr> <wanted> <read>
//                        bytes equal to FF are not programmed (the sector must be erased) but are verified
//   R <addr> <n>         -> OK, then n raw bytes, then <sum>\n     (n 1-256)
// Addresses and numbers are hex, at most 8 digits; nothing may follow the last argument. addr + n must not
// pass the end of the chip. C and S erase only with the key of a K on the line just before (DL-034): a new
// key on every K, any other line clears it. ERR line, ERR command, ERR args, ERR confirm, ERR checksum and
// ERR data timeout mean the input may be out of step: the firmware first discards input until the line has
// been quiet for QUIET_MS, then replies, so bytes of a block that follow a broken command line are never
// taken as commands. The other ERR replies come with the input in step.

#include <Arduino.h>

#define FW_ID "ROMPROG 2"
static const uint32_t FLASH_SIZE = 0x20000UL;  // 128 KB
// Resync after a bad line: quiet this long ends the discard. The PC sends a command and its block in one
// write and then waits for the reply, so the gaps inside one transfer are byte times (87 us at 115200 8N1)
// plus USB-serial packet gaps; 50 ms is assumed to be far above those (not measured on the CH340 Nano).
static const uint32_t QUIET_MS = 50;

// ----------------------------------------------------------------------------------------------- pins
#define SER_BIT   _BV(2)  // PORTB
#define SRCLK_BIT _BV(3)  // PORTB
#define RCLK_BIT  _BV(4)  // PORTB
#define LED_BIT   _BV(5)  // PORTB
#define A16_BIT   _BV(0)  // PORTC
#define WE_BIT    _BV(1)  // PORTC
#define OE_BIT    _BV(2)  // PORTC
#define CE_BIT    _BV(3)  // PORTC

static void dataOutput() {             // OE# must already be high
  DDRD |= 0xFC;
  DDRB |= 0x03;
}

static void dataInput() {
  DDRD &= 0x03;
  DDRB &= (uint8_t)~0x03;
  PORTD &= 0x03;                       // no pull-ups on the data bus
  PORTB &= (uint8_t)~0x03;
}

static void dataWrite(uint8_t v) {
  PORTD = (PORTD & 0x03) | (uint8_t)(v << 2);
  PORTB = (PORTB & (uint8_t)~0x03) | (uint8_t)(v >> 6);
}

static uint8_t dataRead() {
  return (uint8_t)((PIND >> 2) | ((PINB & 0x03) << 6));
}

static void setAddress(uint32_t a) {
  for (int8_t i = 15; i >= 0; i--) {
    if ((a >> i) & 1) PORTB |= SER_BIT; else PORTB &= (uint8_t)~SER_BIT;
    PORTB |= SRCLK_BIT;
    PORTB &= (uint8_t)~SRCLK_BIT;
  }
  PORTB |= RCLK_BIT;
  PORTB &= (uint8_t)~RCLK_BIT;
  if (a & 0x10000UL) PORTC |= A16_BIT; else PORTC &= (uint8_t)~A16_BIT;
  delayMicroseconds(1);                // address settled before CE#/WE#/OE# go low
}

// ----------------------------------------------------------------------------------------------- bus cycles
static void readMode() {               // flash may drive the bus
  dataInput();
}

static void writeMode() {              // Nano drives the bus; OE# is high between cycles
  PORTC |= OE_BIT;
  delayMicroseconds(1);
  dataOutput();
}

static void busWrite(uint32_t a, uint8_t v) {   // in write mode
  setAddress(a);
  dataWrite(v);
  PORTC &= (uint8_t)~CE_BIT;
  PORTC &= (uint8_t)~WE_BIT;           // address latched here
  delayMicroseconds(1);
  PORTC |= WE_BIT;                     // data latched here
  PORTC |= CE_BIT;
  delayMicroseconds(1);
}

static uint8_t busRead(uint32_t a) {   // in read mode
  setAddress(a);
  PORTC &= (uint8_t)~CE_BIT;
  PORTC &= (uint8_t)~OE_BIT;
  delayMicroseconds(1);
  uint8_t v = dataRead();
  PORTC |= OE_BIT;
  PORTC |= CE_BIT;
  delayMicroseconds(1);
  return v;
}

static void command(uint8_t cmd) {     // the three-cycle SDP prefix plus a command byte at 5555
  busWrite(0x5555, 0xAA);
  busWrite(0x2AAA, 0x55);
  busWrite(0x5555, cmd);
}

// Toggle bit (DQ6) stops toggling when the program or erase is done. As the data sheet asks, a result is
// accepted only after two more reads agree.
static bool waitDone(uint32_t a, uint32_t timeout_us) {
  readMode();
  uint32_t t0 = micros();
  uint8_t prev = busRead(a) & 0x40;
  for (;;) {
    uint8_t cur = busRead(a) & 0x40;
    if (cur == prev) {
      uint8_t c2 = busRead(a) & 0x40;
      uint8_t c3 = busRead(a) & 0x40;
      if (c2 == cur && c3 == cur) return true;
      cur = c3;
    }
    prev = cur;
    if (micros() - t0 > timeout_us) return false;
  }
}

static bool programByte(uint32_t a, uint8_t v) {
  writeMode();
  command(0xA0);
  busWrite(a, v);
  return waitDone(a, 1000);            // TBP 20 us max
}

static bool chipErase() {
  writeMode();
  command(0x80);
  command(0x10);
  return waitDone(0, 500000UL);        // TSCE 100 ms max
}

static bool sectorErase(uint32_t a) {
  writeMode();
  command(0x80);
  busWrite(0x5555, 0xAA);
  busWrite(0x2AAA, 0x55);
  busWrite(a & 0x1F000UL, 0x30);
  return waitDone(a, 125000UL);        // TSE 25 ms max
}

static void readId(uint8_t *mfr, uint8_t *dev) {
  writeMode();
  command(0x90);
  delayMicroseconds(1);                // TIDA 150 ns
  readMode();
  *mfr = busRead(0);
  *dev = busRead(1);
  writeMode();
  busWrite(0, 0xF0);                   // software ID exit
  delayMicroseconds(1);
  readMode();
}

// ----------------------------------------------------------------------------------------------- serial
static char line[40];
static uint8_t buf[256];

static bool readLine() {               // false on timeout or overlong line
  uint8_t n = 0;
  uint32_t t0 = millis();
  for (;;) {
    if (Serial.available()) {
      char c = (char)Serial.read();
      if (c == '\r') continue;
      if (c == '\n') { line[n] = 0; return true; }
      if (n >= sizeof(line) - 1) return false;
      line[n++] = c;
      t0 = millis();
    } else if (n && millis() - t0 > 2000) {
      return false;
    }
  }
}

static bool readBytes(uint8_t *dst, uint16_t n) {
  uint16_t got = 0;
  uint32_t t0 = millis();
  while (got < n) {
    if (Serial.available()) { dst[got++] = (uint8_t)Serial.read(); t0 = millis(); }
    else if (millis() - t0 > 2000) return false;
  }
  return true;
}

static const char *hexArg(const char *p, uint32_t *v) {   // one hex number (1-8 digits), NULL if none
  while (*p == ' ') p++;
  if (!isxdigit(*p)) return NULL;
  uint32_t x = 0;
  for (uint8_t digits = 0; isxdigit(*p); digits++) {
    if (digits == 8) return NULL;      // would not fit in 32 bits
    char c = *p++;
    x = (x << 4) | (uint32_t)(c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10);
  }
  *v = x;
  return p;
}

static bool argsEnd(const char *p) {   // only spaces left on the line
  if (!p) return false;
  while (*p == ' ') p++;
  return *p == 0;
}

static bool inChip(uint32_t a, uint32_t n) {   // a .. a + n - 1 inside the chip, without 32-bit wrap
  return a < FLASH_SIZE && n <= FLASH_SIZE - a;
}

static void resync() {                 // discard input until the line has been quiet for QUIET_MS
  uint32_t t0 = millis();
  while (millis() - t0 < QUIET_MS) {
    if (Serial.available()) { Serial.read(); t0 = millis(); }
  }
}

static void printHex(uint32_t v) {
  Serial.print(v, HEX);
}

static void reply(const char *s) {
  Serial.print(s);
  Serial.print('\n');
}

static void fail(const char *s) {      // an error that may leave the input out of step
  resync();
  reply(s);
}

static uint32_t key_state = 1;         // xorshift32; never 0

static uint32_t newKey() {
  key_state ^= micros();
  if (!key_state) key_state = 1;
  key_state ^= key_state << 13;
  key_state ^= key_state >> 17;
  key_state ^= key_state << 5;
  return key_state;
}

void setup() {
  PORTC |= WE_BIT | OE_BIT | CE_BIT;   // high before they become outputs
  DDRC |= A16_BIT | WE_BIT | OE_BIT | CE_BIT;
  PORTB &= (uint8_t)~(SER_BIT | SRCLK_BIT | RCLK_BIT | LED_BIT);
  DDRB |= SER_BIT | SRCLK_BIT | RCLK_BIT | LED_BIT;
  dataInput();
  Serial.begin(115200);
  reply("READY " FW_ID);
}

void loop() {
  static bool armed = false;           // a K was the line before: key holds the erase key
  static uint32_t key = 0;
  bool was_armed = armed;
  armed = false;
  if (!readLine()) { fail("ERR line"); return; }
  if (!line[0]) return;
  PORTB |= LED_BIT;
  uint32_t a = 0, n = 0, sum = 0, k = 0;
  const char *p = line + 1;
  switch (line[0]) {
    case 'V':
      if (!argsEnd(p)) { fail("ERR args"); break; }
      reply("OK " FW_ID);
      break;
    case 'I': {
      if (!argsEnd(p)) { fail("ERR args"); break; }
      uint8_t m, d;
      readId(&m, &d);
      Serial.print("OK ");
      printHex(m);
      Serial.print(' ');
      printHex(d);
      Serial.print('\n');
      break;
    }
    case 'K':
      if (!argsEnd(p)) { fail("ERR args"); break; }
      key = newKey();
      armed = true;
      Serial.print("OK ");
      printHex(key);
      Serial.print('\n');
      break;
    case 'C':
      if (!argsEnd(hexArg(p, &k))) { fail("ERR args"); break; }
      if (!was_armed || k != key) { fail("ERR confirm"); break; }
      reply(chipErase() ? "OK" : "ERR erase timeout");
      break;
    case 'S':
      if (!(p = hexArg(p, &a)) || !argsEnd(hexArg(p, &k)) || !inChip(a, 1)) { fail("ERR args"); break; }
      if (!was_armed || k != key) { fail("ERR confirm"); break; }
      reply(sectorErase(a) ? "OK" : "ERR erase timeout");
      break;
    case 'W': {
      if (!(p = hexArg(p, &a)) || !(p = hexArg(p, &n)) || !argsEnd(hexArg(p, &sum)) || n < 1 || n > 256
          || sum > 0xFFFF || !inChip(a, n)) { fail("ERR args"); break; }
      if (!readBytes(buf, (uint16_t)n)) { fail("ERR data timeout"); break; }
      uint16_t s = 0;
      for (uint16_t i = 0; i < n; i++) s += buf[i];
      if (s != (uint16_t)sum) { fail("ERR checksum"); break; }
      bool ok = true;
      for (uint16_t i = 0; i < n && ok; i++) {
        if (buf[i] != 0xFF && !programByte(a + i, buf[i])) {
          Serial.print("ERR timeout ");
          printHex(a + i);
          Serial.print('\n');
          ok = false;
        }
      }
      if (!ok) break;
      readMode();
      for (uint16_t i = 0; i < n && ok; i++) {
        uint8_t r = busRead(a + i);
        if (r != buf[i]) {
          Serial.print("ERR verify ");
          printHex(a + i);
          Serial.print(' ');
          printHex(buf[i]);
          Serial.print(' ');
          printHex(r);
          Serial.print('\n');
          ok = false;
        }
      }
      if (ok) reply("OK");
      break;
    }
    case 'R': {
      if (!(p = hexArg(p, &a)) || !argsEnd(hexArg(p, &n)) || n < 1 || n > 256 || !inChip(a, n)) {
        fail("ERR args");
        break;
      }
      readMode();
      uint16_t s = 0;
      for (uint16_t i = 0; i < n; i++) { buf[i] = busRead(a + i); s += buf[i]; }
      reply("OK");
      Serial.write(buf, (size_t)n);
      printHex(s);
      Serial.print('\n');
      break;
    }
    default:
      fail("ERR command");
  }
  PORTB &= (uint8_t)~LED_BIT;
}
