# Isaac Newtoast

**Isaac Newtoast** is the instruction set (ISA) of the first machine of **MACROHARD**, a growing family of custom
computers built from discrete 74-series logic. This repository holds the ISA, microcode, sequencer notes and the
whole toolchain around it: assembler/emulator, a Fortran-subset compiler (NTF), standard library, example programs
and games. It also carries the project's decision log, component registry and the hand-over notes a new team member
needs.

The first machine is built for **Exhibition 1 (build days 2026-12-07/08)**: a discrete 8-bit-data / 16-bit-address CPU
on breadboards, an LED display of machine state, a discrete text-mode VGA card, an ESP32-S3 I/O coprocessor, a
keyboard, two joysticks and TUI games.

## Start here (new team member)

1. Read [`claude/handover-2026-11-30.md`](claude/handover-2026-11-30.md): current state, constraints, what is
   open. Despite the file name it is kept up to date (last update: 2026-12-06).
2. Read [`claude/decision-log.md`](claude/decision-log.md) (DL-001 to DL-026). **The decision log wins** when it
   disagrees with any other document. DL-007 is reserved for the ISA freeze sign-off; its draft is
   [`decision-log-with-dl007.md`](decision-log-with-dl007.md).
3. Read [`claude/component-registry.md`](claude/component-registry.md): names, revisions, status.
4. Skim the ISA header in [`isaac_newtoast.isa`](isaac_newtoast.isa) (freeze notes 1-12, opcode map), then
   [`ASSEMBLER.md`](ASSEMBLER.md) and [`SEQUENCER.md`](SEQUENCER.md).
5. Parts and budget: [`docs/ORDER.md`](docs/ORDER.md), [`docs/order-2026-12-01.csv`](docs/order-2026-12-01.csv) and the
   planned top-up [`docs/order-2026-12-06-topup.csv`](docs/order-2026-12-06-topup.csv) (DL-024).
6. Run the checks below, then pick work from the backlog in the hand-over (section 6).

## Status (2026-12-05)

| Item | State |
|---|---|
| Isaac Newtoast rev 4 | **Frozen 2026-12-04** (owner sign-off, DL-007). May still change after the freeze (DL-010: review, DL entry, new revision number) |
| Last change | **DL-017 (2026-12-04, accepted by the owner):** step-1 decode in the control unit (S1 = control bit 31, one 74HC138 on IR_H during the operand fetch, about 4 packages): branches 3 -> 2 steps, `ALU A,#imm` 4 -> 3 steps, semantics unchanged (doom8 -9.16 %, doom8v3 -8.47 % clock steps); all four microcode ROM images changed. Before that, DL-007 (2026-12-04): rev 4 signed off and frozen; ports +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2 confirmed. Before that, DL-016 (2026-12-04): ports only through `[IO:k]`, reads too; port select from IRL (`ADDR=IO` AND k < 0x20), no address-bus I/O-hole decode; pointer and stack accesses to 0xFF00-0xFF1F are RAM; address-setup steps removed from `LD A,[p]`, `LD r,[p]`, `LD`/`ST [IO:k]`, `LD`/`ST F`, `TSTV` (doom8 -7.06 %, doom8v3 -7.33 % clock steps); all four microcode ROM images changed. Before that, DL-015 (2026-12-04, owner option w2): only `[IO:k]` stores write a port (port write strobe AND `ADDR=IO`); pointer and stack stores into 0xFF00-0xFF1F have no effect; no step, encoding or ROM change. Before that, DL-014, accepted by the owner 2026-12-04: `LD r,[p]` / `[p+]` at 0x78-0x87, `TSTV [IO:k]` at 0x48, and `LD A,[p]` / `[p+]` (0x50/0x51) with an address-setup step (3 -> 4 steps, owner decision 2026-12-03); all four ROM images change. Before that, DL-011 amended 2026-12-03: `ALU A,[p]` / `[p+]` got an address-setup step (4 -> 5 steps) for the RAM -> 74HC86 -> B latch timing; all four ROM images changed. Before that, DL-012: `ADD ADC SUB SBC AND OR XOR CMP A,[IO:k]` at 0x70-0x77, `ST F,[IO:k]` / `LD F,[IO:k]` at 0x46-0x47 (new microcode ROM rows only) |
| Software checks | DL-026 (system ROM): all 24 `tools/loop.sh` stages pass, including the new `system_rom` (61 checks: boot on the emulator and the microcode model, a keyboard and ESP32 session, two injected faults), run 2026-12-06 on Linux. DL-025 (ROM programmer): all 23 `tools/loop.sh` stages pass, including the new `romprog` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux; the firmware builds for the Nano (arduino-cli 1.6.0, AVR core 1.8.8). DL-024 (top-up order plan; `report.py` and `check_power.py` read it): all 22 `tools/loop.sh` stages pass (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux. DL-023 (power distribution): all 22 `tools/loop.sh` stages pass, including the new `hw_power` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux. DL-022 (video card): all 21 `tools/loop.sh` stages pass, including the new `hw_video` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux; full `hardware/check_video.py`: 0 problems. DL-021 (inter-board connectors): all 20 `tools/loop.sh` stages pass, including the new `hw_conn` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux. DL-020 (I/O board): all 19 `tools/loop.sh` stages pass, including `hw_cpu`, `hw_clock` and the new `hw_io` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-06 on Linux; full `hardware/check_io.py`: 0 failures. DL-019 (clock module): 16 of the 18 `tools/loop.sh` stages pass, including `hw_cpu` and the new `hw_clock` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-05 on macOS; `doom8` and `doom8v3` did not run there (Pillow and NumPy not installed; ISA, microcode and games unchanged by DL-019). Full `hardware/check_cpu.py` and `hardware/check_clock.py`: 0 failures. DL-018 revision 2 (CPU board fits the 12-01 order): all 17 `tools/loop.sh` stages pass, including `hw_cpu` (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-05 on Linux. DL-017: all 15 `tools/loop.sh` stages pass (74 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-04 on Linux. DL-016: all 15 `tools/loop.sh` stages pass (73 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-04 on Linux. DL-015: all 15 `tools/loop.sh` stages pass (73 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-04 on Linux. DL-014 (72 unit tests) passed all 15 on macOS (DejaVu Sans Mono 2.35 mapped to the Linux path the game scripts hard-code) and on Linux. doom8v3 regenerated its assets byte-identical to the committed `.inc` files |
| Video card contract | DL-013 fixes the exhibition-1 port contract: VADDR_L/H, VDATA (auto-increment), VCTRL b0-b2, VBUSY polling, DL-006 address layout. +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2 confirmed by DL-007 |
| Hardware | **CPU board netlist PROPOSED (DL-018, 2026-12-05):** `hardware/cpu.py` revision 2, 131 ICs, simulated in lockstep with the microcode model (`cpu_selftest` and `apps` pass on the netlist). Wire list and parts count in `build/hw/`. Fits the 12-01 order; 74HC245 is short machine-wide (by 2 after all four boards, DL-022) unless the 10 more decided on 2026-12-03 were bought. **Clock module and control panel netlist PROPOSED (DL-019):** `hardware/clock.py`, 15 ICs, simulated driving the CPU board netlist (`hardware/check_clock.py`); the CPU reset synchronizer now asserts through /PRE. **I/O board netlist PROPOSED (DL-020):** `hardware/ioboard.py`, 23 ICs (ESP32 link, STATUS, keyboard, joysticks, beeper, tone generator on the clock module's `OSC` / `DIV_RCO1`), simulated with the CPU board netlist (`hardware/check_io.py`). Machine-wide parts left: `build/hw/parts_summary.md` (74HC00/04/08/32 used up). **Inter-board connector pinout PROPOSED (DL-021):** `hardware/connectors.py` (clock link, clock-to-I/O link, 50-pin I/O bus with IRQ/NMI reserved), checked against the board netlists (`hardware/check_connectors.py`); tap pins in `build/hw/connectors.md`. **Video card netlist PROPOSED (DL-022):** `hardware/video.py`, 68 ICs (timing flash, phase-chain pixel pipeline, palette per cell, font RAM, scroll, write sequencer in blanking), simulated with whole frames compared with the contract (`hardware/check_video.py`); pixel-rate timing passes at 25 C only (owner decision). Machine-wide top-up: 74HC157 x1, 74HC245 x2, 0.1 uF x57, breadboards x3. **Power distribution PROPOSED (DL-023):** `hardware/power.py` (LRS-50-5 at 5.25 V, distribution board with nine terminal blocks, seven breadboard branches and a modules branch, rail jumpers), checked against the four netlists by `hardware/check_power.py` (load bound 4.54 A, lowest chip supply 4.653 V with assumed contact resistances); adds BR-500C 2P x1 and green-yellow earth wire to the buy list |
| Parts | 76-line order planned for 2026-12-01 (462,671 KRW incl. VAT); outcome of the order is not recorded here yet. Top-up planned 2026-12-06 (DL-024, not placed): 25 lines from DeviceMart, 37,185 KRW incl. VAT and delivery; with it no part in `build/hw/parts_summary.md` is short |

## Layout

| Path | Contents |
|---|---|
| `isaac_newtoast.isa`, `isaac_newtoast_*.md` | ISA definition, opcode plan, design decisions and review history |
| `isaac_newtoast.py` | Assembler and emulator |
| `microcode.py`, `build/` | Microcode generator, ROM images (`microcode_rom0..3.bin`), tables, sample programs |
| `SEQUENCER.md` | Control unit: sequencer, ROM address map, control-word bit map (PROPOSED) |
| `compiler/ntf.py` | NTF: Fortran 90-style subset compiler (see `FORTRAN.md`) |
| `lib/` | Standard library and NTF runtime (assembly) |
| `examples/` | Fortran examples (`snake.f90`, `bench.f90`) |
| `games/` | `doom8`, `doom8v3` |
| `hardware/` | Netlists (CPU board, clock module, I/O board), part library with datasheet pinouts, logic simulator, wire-list and parts-count generator (see `hardware/README.md`) |
| `build/hw/` | Generated wire lists, net lists and parts counts of the CPU board and the clock module; `parts_summary.md` vs the order |
| `tests/` | Test suites, benchmarks, timing analysis, component datasheets (`tests/datasheets/`), diagnostic ROM programs for bring-up (`tests/diag/`) |
| `rom/` | System ROM: boot code, temporary font, monitor / loader (`rom/README.md`; DL-026) |
| `tools/` | Profilers, disassembler, bug-hunting and loop scripts; `tools/romprog/` ROM programmer (Arduino Nano firmware, PC program, wiring; DL-025) |
| `claude/` | Decision log, component registry, hand-over (see "Documents and naming") |
| `docs/` | Parts order and other project documents |

## Setup and checks

```
pip install -r requirements.txt       # Python 3.10+ (Pillow, numpy)
python3 isaac_newtoast.py run build/snake.asm
python3 compiler/ntf.py examples/snake.f90 -o build/snake.asm --run
python3 tests/test_cpu.py             # unit tests
python3 tests/doccheck.py             # numbers quoted in docs vs. the tools
tools/loop.sh                         # every stage; the doom8v3 stage takes about 4 minutes
python3 tests/diag/run_diag.py        # diagnostic ROM programs, both CPU models, fault injection (tests/diag/README.md)
python3 hardware/check_cpu.py         # CPU board netlist vs the microcode model (about 2.5 min; --quick about 40 s)
python3 hardware/check_clock.py       # clock module driving the CPU board netlist (about 1.5 min; --quick about 20 s)
python3 hardware/check_io.py          # I/O board alone and with the CPU board netlist (about 6 s)
python3 hardware/check_video.py       # video card: CPU writes and whole frames vs the contract (about 3 min; --quick about 40 s)
python3 hardware/check_connectors.py  # inter-board connector pinout against the four board netlists (under 1 s)
python3 hardware/check_power.py       # power distribution: coverage, load bound, supply at every breadboard, noise margins (under 1 s)
python3 hardware/report.py            # build/hw/: wire list, net list, parts count vs the order, connectors, timing flash image, power
```

`tools/loop.sh` exits with the number of failing stages and writes `tests/results/<timestamp>/` (git-ignored).
Run it before pushing any change to the ISA, microcode, assembler, compiler or library. If the microcode changes,
the ROM images in `build/` must be regenerated (`python3 microcode.py`) and committed together with the change.

## Documents and naming

- **Decision log** (`claude/decision-log.md`): one entry per significant decision (date, components, decision,
  rationale, rejected alternatives). Add an entry for anything that changes an interface or an earlier decision.
- **Component registry** (`claude/component-registry.md`): one entry per named component.
- **Aliases and codes are assigned by the owner only.** Never invent, rename, merge or reuse one. A missing code is
  normal. If something needs a name, propose it and mark it **PROPOSED** until the owner confirms. Until aliases are
  assigned, refer to components by function ("video board", "CPU board"). Only **Isaac Newtoast** is named so far.
  The earlier file name "daeseong" was a nickname, not an alias.
- **Revisions** are written `<alias> rev <n>`; say whether a new revision is compatible with machines using the
  old one. Each machine and machine version is its own configuration: do not carry assumptions between them.
- **Docs follow design:** a change to an interface (ports, memory map, bus, microcode) updates the registry,
  the decision log and the affected documents in the same commit.
- Datasheet values come from the manufacturer's datasheet, not from memory; verified copies are in
  `tests/datasheets/`. Say so when a figure is unverified.
- Everything in the repo is in English. Commit messages look like `<alias or area>: short summary`, one logical
  change per commit (for example `isaac_newtoast: add SHR/ROR/SWAP r (DL-010)`).

## Things that are not in this repository

- The order spreadsheet (a Claude Sheet owned by the project owner); the repo copy is `docs/order-2026-12-01.csv`.
- The school-submission order form (`MACROHARD_주문목록_1201.xlsx`) and the school's original form.
- Review documents referenced by the registry and decision log (`claude/isa-review-*.md`,
  `claude/isa-analysis-rev4-2026-12-03.md`, `claude/ntf-review-2026-12-03.md`) and the requirements document
  "1호기 ISA 요구사항". They are **not in the repo at the time of writing**; ask the owner for them.
