// Host stand-in for the Arduino AVR core, just enough for tools/romprog/romprog.ino.
// Port registers are objects: every write re-evaluates the circuit model in sim.cpp (74HC595 pair and
// SST39SF010A wired as in tools/romprog/romprog.py WIRING). Time is virtual (sim_now_ns).
#pragma once
#include <ctype.h>
#include <stddef.h>
#include <stdint.h>

#define _BV(b) (1u << (b))
#define HEX 16

void sim_reg_written(char what, char port);
uint8_t sim_pin_read(char port);
uint32_t micros();
uint32_t millis();
void delayMicroseconds(unsigned int us);

struct Reg {
  char what, port;
  uint8_t v;
  Reg(char w, char p) : what(w), port(p), v(0) {}
  Reg &operator=(int x) { v = (uint8_t)x; sim_reg_written(what, port); return *this; }
  Reg &operator|=(int x) { return *this = v | x; }
  Reg &operator&=(int x) { return *this = v & x; }
  operator uint8_t() const { return v; }
};

struct PinReg {
  char port;
  operator uint8_t() const { return sim_pin_read(port); }
};

extern Reg PORTB, PORTC, PORTD, DDRB, DDRC, DDRD;
extern PinReg PINB, PINC, PIND;

struct SimSerial {
  void begin(unsigned long) {}
  int available();
  int read();
  size_t write(const uint8_t *b, size_t n);
  size_t write(uint8_t b) { return write(&b, 1); }
  void print(const char *s);
  void print(char c) { write((uint8_t)c); }
  void print(uint32_t v, int base);
};
extern SimSerial Serial;
