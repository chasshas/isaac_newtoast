# Isaac Newtoast

**Isaac Newtoast** is the instruction set (ISA) of the first machine of **MACROHARD**, a growing family of custom
computers built from discrete 74-series logic. This repository holds the ISA, microcode, sequencer notes and the
whole toolchain around it: assembler/emulator, a Fortran-subset compiler (NTF), standard library, example programs
and games. It also carries the project's decision log, component registry and the hand-over notes a new team member
needs.

The first machine is built for **Exhibition 1 (no schedule: the parts order waits for the school budget, date not known, DL-030)**: a discrete 8-bit-data / 16-bit-address CPU
on breadboards, an LED display of machine state, a discrete text-mode VGA card, an ESP32-S3 I/O coprocessor, a
keyboard, two joysticks and TUI games.

## Start here (new team member)

1. Read [`claude/handover-2026-11-30.md`](claude/handover-2026-11-30.md): current state, constraints, what is
   open. Despite the file name it is kept up to date (last update: 2026-12-08).
2. Read [`claude/decision-log.md`](claude/decision-log.md) (DL-001 to DL-039). **The decision log wins** when it
   disagrees with any other document. DL-007 (ISA freeze sign-off) was written on 2026-12-04;
   [`decision-log-with-dl007.md`](decision-log-with-dl007.md) is its superseded draft, kept as history.
3. Read [`claude/component-registry.md`](claude/component-registry.md): names, revisions, status.
4. Skim the ISA header in [`isaac_newtoast.isa`](isaac_newtoast.isa) (freeze notes 1-12, opcode map), then
   [`ASSEMBLER.md`](ASSEMBLER.md) and [`SEQUENCER.md`](SEQUENCER.md).
5. Parts and budget: [`docs/ORDER.md`](docs/ORDER.md), [`docs/order-2026-12-01.csv`](docs/order-2026-12-01.csv) and the
   planned top-up [`docs/order-2026-12-06-topup.csv`](docs/order-2026-12-06-topup.csv) (DL-024).
6. Run the checks below, then pick work from the backlog in the hand-over (section 6).

## Status (2026-12-08)

Details and history of every item are in the decision log; this table shows only the current state.

| Item | State |
|---|---|
| Isaac Newtoast rev 4 | **Frozen 2026-12-04** (owner sign-off, DL-007). May still change after the freeze (DL-010: review, DL entry, new revision number). Last ISA / microcode change: DL-017 (step-1 decode, 2026-12-04) |
| Latest decision | **DL-039 (2026-12-08, PROPOSED):** NTF runtime fix, no ISA, compiler or language change: `ntf_divs16` returned +1 instead of the documented -1 for a negative number divided by zero; found by a new differential fuzz (bit intrinsics, conversions, division edges), new test `tests/ntf/38_div_zero.f90` |
| Previous decisions | **DL-038 (2026-12-08, PROPOSED):** bug fixes, no ISA, microcode, board or contract change: the monitor's line input lets backspace go back over a wrapped line (it shortened the buffer while the screen stayed, so the command run was not the one shown); the assembler rejects a `LDP` / `JMPF` / long-branch operand outside 0x0000-0xFFFF (it wrapped silently) and an odd jump target. Same day, DL-037 amended: the games' random generator gave correlated bytes (two possible next pieces, 123 of 988 ball cells), right pressed with left held moved the piece left, build errors in included files named the wrong line **DL-037 (2026-12-08, PROPOSED):** two more games in the system ROM (image 3, from 0x1000), asked for by the owner from the DL-005 list: snake (`G 1000`) and an original falling-block puzzle, working title "FALLING BLOCKS" (`G 1008`); either joystick panel plays, attract mode (the game plays itself, silent) until fire, GAME OVER and best score, Esc returns to the monitor; sources `games/lib`, `games/snake`, `games/blocks`, checked by `tests/rom/test_games.py` (bots play both games against the contract model). No ISA, microcode, board or port contract change **DL-036 (2026-12-08, PROPOSED):** the emulator and the microcode model drop a store to the program ROM 0x0000-0x7FFF, as the CPU board does (flash /WE tied high, RAM /WE gated by A15); they used to write it, so a ROM variable or a stack below 0x8000 passed every software check. First stores recorded in `CPU.rom_write`, which the game, NTF, diag and system ROM checks fail on; the ISA example `addscore` kept SCORE in ROM and moves to RAM 0x8100. No ISA, microcode image or hardware change **DL-035 (2026-12-08, PROPOSED):** I/O board, change to DL-020: a 3.3k pull-down on nRXSET_3V (divider with the pull-up, so no ESP32 pin is pulled above 3.3 V) and a maximum nTXACK low width of 500 ns, sent with interrupts masked (a longer ack loses a CPU write); checkers hardened (explicit DL-021 spare strobes, fault injection in `check_io.py`, default-tie report). Same day: DL-033 crowbar revised (R3 / R4 500 ohm, short-circuit current marked ASSUMED). **DL-034 (2026-12-08, PROPOSED):** ROM programmer serial protocol 2 (change to DL-025): the firmware resyncs after a bad line (discards input until 50 ms of quiet), so image bytes can no longer run as commands; erase needs a one-time key (`K`, then `C` / `S` with it); wrap-safe address range check; firmware ID `ROMPROG 2`, the Nano must be re-flashed. **DL-033 (2026-12-07, PROPOSED):** supply crowbar on the distribution board at T0 (KIA431A + 2N3906 + TYN610, change to DL-023), asked for by the owner in the DL-023 review because the LRS-50-5 OVP can trip above the chips' 7 V absolute maximum; checked in `hardware/check_power.py`, not built, its 3 parts not on the order sheet. **Owner review 2026-12-07:** DL-023 (power distribution, set point 5.25 V, no fuse per branch, Pico 2 W on its own USB), DL-025 (ROM programmer) and DL-029 (doom8v3) accepted; DL-024 (top-up) review items closed (earth wire colour accepted); DL-028 exhibition image layout decided. **DL-032 (2026-12-07):** SOUND b1 = tone on (cleared by RESET): an off switch for the tone generator, port contract change; with it the owner accepted DL-018 to DL-022 (CPU board, clock module, I/O board, connectors, video card). **DL-031 (2026-12-07):** one combined order: all 25 top-up lines and the 3 spare SST39SF010A are on the owner's order sheet with the 12-01 list. **DL-030 (2026-12-07):** no schedule: the parts order waits for the budget from the school, date not known. **DL-029 (2026-12-06):** `games/doom8v3` ported to the exhibition-1 hardware contract (accepted 2026-12-07; walk-in doors and restart at E1M1 implemented 2026-12-07; `games/doom8` dropped for exhibition 1). **DL-028 (2026-12-06):** program ROM image select jumpers on U131 A15 / A16, four 32 KB images (exhibition layout 0 selftest / 1 memtest / 2 doom8v3 / 3 system decided 2026-12-07; other details PROPOSED). **DL-027 (2026-12-06):** the 12-01 order was never placed |
| Software checks | All 26 `tools/loop.sh` stages pass (86 unit tests, 114 instruction lines, 115/256 opcodes), run 2026-12-08 on Linux after DL-039 (new stage `rom_games`: both system ROM games played by bots); the last Windows run (2026-12-07, 25 stages) passed 24 (`romprog` needs g++) |
| Video card contract | DL-013: VADDR_L/H, VDATA (auto-increment), VCTRL b0-b2, VBUSY polling, DL-006 address layout; details in DL-022, accepted 2026-12-07 (attribute nibbles, font bit order, VCTRL cleared by RESET). Ports +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2 confirmed by DL-007 |
| Hardware (checked by the `hardware/check_*.py` tools, none built; PROPOSED unless noted) | CPU board 131 ICs (DL-018 revision 2 **accepted 2026-12-07**, `hardware/cpu.py`); clock module and control panel 15 ICs (DL-019 **accepted 2026-12-07**, `hardware/clock.py`); I/O board 23 ICs (DL-020 **accepted 2026-12-07**, with the DL-032 tone on/off bit, `hardware/ioboard.py`); video card 68 ICs (DL-022 **accepted 2026-12-07**, `hardware/video.py`; pixel-rate timing passes at 25 C only: bench check); inter-board connectors (DL-021 **accepted 2026-12-07**, `hardware/connectors.py`); power distribution (DL-023 **accepted 2026-12-07**, `hardware/power.py`; supply crowbar PROPOSED, DL-033). Wire lists and parts counts in `build/hw/` |
| Bring-up tools | ROM programmer (DL-025 **accepted 2026-12-07**, `tools/romprog/`: Arduino Nano + two 74HC595); diagnostic ROM programs (`tests/diag/`); system ROM (DL-026, `rom/`; with the games snake and falling blocks since DL-037); program ROM with four jumper-selected images (DL-028, `rom/pack.py`). Burn plan: `python3 tools/romprog/romprog.py plan` |
| Parts | **None on hand: the 12-01 order was never placed (DL-027); the order waits for the school budget (DL-030).** 76-line 12-01 list (462,671 KRW incl. VAT) and the top-up (DL-024, 25 lines, 34,485 KRW incl. VAT without its own delivery fee; plus 3 PROPOSED crowbar lines, DL-033, 4,400 KRW incl. VAT, not on the order sheet); one order with the 3 spare flash chips (DL-031): 497,156 KRW incl. VAT at the recorded prices without the flash, whose price is not in the repo (re-check prices and stock first). With the top-up no part in `build/hw/parts_summary.md` is short |

## Layout

| Path | Contents |
|---|---|
| `isaac_newtoast.isa`, `isaac_newtoast_*.md` | ISA definition, opcode plan, design decisions and review history |
| `isaac_newtoast.py` | Assembler and emulator |
| `microcode.py`, `build/` | Microcode generator, ROM images (`microcode_rom0..3.bin`), tables, sample programs. `build/diag/` and `build/rom/` are generated and not committed |
| `SEQUENCER.md` | Control unit: sequencer, ROM address map, control-word bit map (PROPOSED) |
| `compiler/ntf.py` | NTF: Fortran 90-style subset compiler (see `FORTRAN.md`) |
| `lib/` | Standard library and NTF runtime (assembly) |
| `examples/` | Fortran examples (`snake.f90`, `bench.f90`) |
| `games/` | `doom8`, `doom8v3`; `snake`, `blocks` and their shared `lib` (assembled into the system ROM, DL-037) |
| `hardware/` | Netlists (CPU board, clock module, I/O board, video card), inter-board connectors, power distribution, part library with datasheet pinouts, logic simulator, wire-list and parts-count generator (see `hardware/README.md`) |
| `build/hw/` | Generated wire lists, net lists and parts counts of the four boards, connector taps, video timing flash image, power budget and wiring; `parts_summary.md` vs the order and the top-up |
| `tests/` | Test suites, benchmarks, timing analysis, component datasheets (`tests/datasheets/`), diagnostic ROM programs for bring-up (`tests/diag/`), ROM programmer and system ROM checks (`tests/romprog/`, `tests/rom/`) |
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
tools/loop.sh                         # every stage; doom8v3 takes about 4 min on Linux, 8 on Windows, 12 on macOS
python3 tests/diag/run_diag.py        # diagnostic ROM programs, both CPU models, fault injection (tests/diag/README.md)
python3 hardware/check_cpu.py         # CPU board netlist vs the microcode model (about 2.5 min; --quick about 40 s)
python3 hardware/check_clock.py       # clock module driving the CPU board netlist (about 1.5 min; --quick about 20 s)
python3 hardware/check_io.py          # I/O board alone and with the CPU board netlist (about 6 s)
python3 hardware/check_video.py       # video card: CPU writes and whole frames vs the contract (about 3 min; --quick about 40 s)
python3 hardware/check_connectors.py  # inter-board connector pinout against the four board netlists (under 1 s)
python3 hardware/check_power.py       # power distribution: coverage, load bound, supply at every breadboard, noise margins (under 1 s)
python3 hardware/report.py            # build/hw/: wire list, net list, parts count vs the order, connectors, timing flash image, power
python3 rom/build.py                  # system ROM image build/rom/system_rom.bin (rom/README.md)
python3 tests/rom/test_system_rom.py  # system ROM on the emulator and the microcode model against a port model (about 30 s)
python3 rom/pack.py                   # program ROM build/rom/program_rom.bin: four 32 KB images, jumper select (DL-028)
python3 tests/rom/test_pack.py        # image select: netlist contract, layout, board fetch from each image
python3 tests/romprog/test_romprog.py # ROM programmer firmware against a circuit and flash model (needs g++; about 30 s)
python3 tools/romprog/romprog.py plan # which image goes into which chip, with CRC-32 (tools/romprog/README.md)
```

`tools/loop.sh` exits with the number of failing stages and writes `tests/results/<timestamp>/` (git-ignored).
Run it before pushing any change to the ISA, microcode, assembler, compiler or library. If the microcode changes,
the ROM images in `build/` must be regenerated (`python3 microcode.py`) and committed together with the change.

The `doom8` and `doom8v3` stages and `tools/screenshot.py` need the DejaVu Sans Mono font (`DejaVuSansMono.ttf`,
`DejaVuSansMono-Bold.ttf`). `tools/fontpath.py` looks in the usual font folders of Linux, macOS and Windows; set
`DEJAVU_DIR` to use another folder, for example matplotlib's `mpl-data/fonts/ttf`. doom8v3 draws its glyph tiles from
the bold font, so after a run on a new machine check that `git diff games/doom8v3/` is empty.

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
