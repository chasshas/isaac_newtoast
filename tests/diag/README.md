# Diagnostic programs (not games)

Three self-checking programs for Isaac Newtoast rev 4 machines. They find bugs in the emulator, the microcode
and the toolchain now, and faults in the real machine at bring-up.
- Each one is a ROM image at 0x0000.
- None of them touches a port (k < 0x20), so they run without the I/O coprocessor or the video card.

| Program | What it checks | Clock steps | Time at 4 MHz |
|---|---|---|---|
| `cpu_selftest.asm` | Every instruction form and addressing mode, flags, stack, CALL/CALLP/RET, BRK/RTI, all branch conditions taken and not taken, a branch from the last word of a page. Expected values are worked out from `isaac_newtoast.isa`, not from the emulator. | 4,587 | 1.1 ms |
| `memtest.asm` | ROM checksum (catches a bad burn), RAM address-in-address (shorted, open or swapped address lines), March C- with backgrounds 0x00/0xFF and 0x55/0xAA (stuck, transition and coupling faults). Covers all of RAM, 0x8000-0xFFFF, using registers only. | 12,059,805 | 3.0 s |
| `apps.asm` | Small real programs: an LFSR, a bubble sort, CRC-16/CCITT-FALSE, a 16x16 multiply, a 16/8 divide and decimal printing. The results are compared with Python. It also uses the assembler macros (LDP, INCR, DECR, BLS, JMPF). | 104,817 | 26 ms |

## Software use

```
python3 tests/diag/run_diag.py              # build, run, fault injection (about 4 min, mostly memtest)
python3 tests/diag/run_diag.py --quick      # what tools/loop.sh runs (memtest on the emulator only)
python3 tests/diag/run_diag.py --explain 86 # cpu_selftest check id -> source line
```

**Build.** `run_diag.py` writes these files into `build/diag/` (git-ignored):
- `<name>.bin`: a 32 KB image of 0x0000-0x7FFF. Unused bytes are 0xFF (HLT).
- `<name>.lst`: the listing.
- `<name>.asm`: the source with page padding. A check whose short branch would straddle a 256-byte page gets a
  NOP in front, so the source in `tests/diag/` does not need hand padding.

**Run.** Each program runs on two models:
- the emulator;
- the pipeline model that runs the real microcode ROM images (`microcode.PipeCPU`).

Before each run, RAM is filled with random bytes, as after power-up. Both models must end in the same state, with
the same memory and the same number of clock steps.

**Fault injection.** This shows that the programs really catch faults:
- **cpu_selftest:** each microcode control bit is stuck at 0 and at 1 (64 faults).
  - 52 are caught.
  - 11 cannot be simulated: for example, a stuck DEST bit loads a floating bus, and real hardware would load
    garbage there.
  - 1 has no effect: bit 28 (COND) is 0 in every microcode word since DL-017.
- **memtest:** all 25 injected faults are caught:
  - RAM stuck-at bits, in both directions, at 5 addresses;
  - 4 address-line shorts;
  - 5 open address lines;
  - 3 coupling faults;
  - 3 ROM bit flips.
- **apps:** all 15 injected adder faults are caught: a lost carry between bits and a sum bit stuck at 0.

## Bring-up on the machine

The program ROM holds all three programs and the system ROM at once (DL-028): `python3 rom/pack.py`, then
`python3 tools/romprog/romprog.py -p PORT burn program`. Jumper wires from U131 A16 / A15 to GND pick the image;
move them with RESET held. Image 0 `cpu_selftest` (both jumpers), 1 `memtest` (A16), 2 `apps` (A15), 3 system ROM
(none).

1. Put both jumpers in (image 0, `cpu_selftest`), switch on and **press RESET** (there is no power-on reset, DL-019;
   until RESET the CPU runs from random state), then run it from reset.
   - It needs RAM 0x8000-0x82FF and the fast page 0xFF20-0xFF3F.
   - It ends within about 1 ms at 4 MHz.
2. Read the PC LEDs when it halts. `run_diag.py` prints the halt addresses, and the listing has them too.
   - **pass:** `pass_halt` and A = 0xA5.
   - **fail:** `fail_halt` and A = the test group (`T n` in the source).
     - The fast page holds the details: 0xFF22 = the wrong value (A, or F for a flag check), and 0xFF23/0xFF24 =
       the check id.
     - `--explain <id>` names the source line. Group numbers alone already narrow it down: 1-8 transfers and flags,
       10-19 ALU #imm, 20-23 ALU on registers, pointers and the I/O page, 24 shifts, 25-29 loads, stores and INC p,
       30-32 stack, 33-37 jumps, calls, CALLP and BRK/RTI, 38-39 branches, 40-41 TSTV and ST F / LD F.
3. Hold RESET, take the A15 jumper out (image 1, `memtest`), release RESET. On a pass it halts at `pass_halt`. On a fail it halts at `fail_halt` with:
   - R1 = phase: 1 ROM checksum, 2 address lines, 3 March 0x00/0xFF, 4 March 0x55/0xAA;
   - X = the failing address;
   - A = the value read;
   - R2 = the value expected.
4. Hold RESET, put the A15 jumper back and take the A16 jumper out (image 2, `apps`), release RESET. It halts at `pass_halt`, but it does not check its own results.
   - **Results:** at 0x8100-0x8314, laid out in the header of `apps.asm`. Read them out with the monitor once it
     exists.
   - **Clock steps:** the step count is a timing reference for the clock knob.
5. For clock margin, use `tests/bench/alu_stress.asm` and `tests/bench/BENCH_PLAN.md`. The self-test can be swept
   the same way.

## Not covered

- Ports k < 0x20 (no device is assumed).
- WAI, IRQ and NMI hardware (phase 2, DL-008).
- Video output.
- The ALU A,[IO:k] port path. The fast-RAM path is covered.
