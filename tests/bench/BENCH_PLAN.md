# Bench timing plan (rev 4, R3-S2)

Goal: confirm the 4 MHz paths (ALU 241 ns, 249 ns on a heavy bus; RAM read 221 ns) on the real build.

## Why a clock sweep
The ordered logic analyzer samples at 24 MHz (41.7 ns per sample). It cannot resolve a few ns.
Find the highest clock at which the self-checking program still ends at "pass".

## Clock sources: 50% duty only
The half-clock rule makes timing depend on both clock halves, so every test point needs 50% duty.
- Arduino Nano Timer1 in toggle (CTC) mode: 16 MHz / 2n -> 8, 4, 2.67, 2 MHz. (Fast-PWM points such as 5.33 or 3.2 MHz have uneven duty: do not use. Check the ATmega328P datasheet, Timer1 CTC toggle.)
- 25 MHz video oscillator through a 74HC161: /4 = 6.25 MHz, /8 = 3.125 MHz (fallback clock).
- ESP32-S3 LEDC: only if a 50% setting between 4 and 6 MHz is confirmed.

## Program
`tests/bench/alu_stress.asm`: 4096 iterations; carry chain, borrow, N, CMP -> branch (delayed Z), shifts,
PUSH/POP, CALLP/RET, RAM store/load after an address switch, I/O-page path (0xFF20).
- Ends at HLT "pass": PC LEDs show 0x0062. Any failure: PC LEDs show 0x00F2.
- About 533,000 clock steps: 0.13 s at 4 MHz.

## Procedure
1. 2 MHz, then 2.67, 3.125, 4, 6.25, 8 MHz. Record pass/fail at each.
2. Warm the CPU board for 10 min, repeat at 4 MHz.
3. Write the highest passing clock into `measured.json` (`max_pass_clock_khz`) and run `./tools/loop.sh`.

## Pass rule
- >= 6250 kHz: real margin. Keep 4 MHz.
- 4000-6249 kHz: works, thin margin. Keep 4 MHz, re-test after wiring changes.
- < 4000 kHz: FAIL. Use the 3.125 MHz fallback and report the result.
