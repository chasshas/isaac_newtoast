# MACROHARD Component Registry

Format: **PROPOSED** (registry format is still an open item). One summary table, then one section per component. Aliases and codes are assigned by the owner only; "—" under Code is normal and is not an omission. Revisions are written `<alias> rev <n>`.

| Alias | Code | Function | Revision | Status | Machines |
|---|---|---|---|---|---|
| Isaac Newtoast | — | Instruction set architecture of the first machine | rev 4, frozen 2026-12-04 (DL-007; includes DL-010..DL-016) | design (ISA frozen, hardware not built) | first machine (alias TBD) |
| CPU board (function name, no alias) | — | CPU of the first machine: control store, sequencer, datapath, program ROM, RAM, port decode | netlist revision 2 accepted (DL-018, 2026-12-07) with the DL-019 reset change (accepted 2026-12-07); DL-028 jumper details PROPOSED | design (netlist simulated against the microcode model, not built) | first machine (alias TBD) |
| Clock module and control panel (function names, no alias) | — | CPU clock (4 MHz oscillator, 555 knob, glitch-free switch), RUN/STEP, step, instruction step, reset debounce | netlist accepted (DL-019, 2026-12-07) | design (netlist simulated with the CPU board netlist, not built) | first machine (alias TBD) |
| I/O board (function name, no alias) | — | Port devices: ESP32 link (TX latch, DDATA, flags), STATUS, keyboard, joysticks, beeper, tone generator | netlist accepted (DL-020, 2026-12-07) with the DL-032 tone on/off bit | design (netlist simulated with the CPU board netlist, not built) | first machine (alias TBD) |
| Inter-board connectors (function names, no alias) | — | Clock link (CPU board <-> clock module), clock-to-I/O link (clock module -> I/O board), I/O bus (CPU board -> I/O board, video card; IRQ/NMI pins reserved) | pinout accepted (DL-021, 2026-12-07; nIRQ / nNMI names PROPOSED) | design (checked against the four board netlists, not built) | first machine (alias TBD) |
| Video board (function name, no alias) | — | Discrete text-mode VGA card (40x30 text, RGB332 palette, font RAM, coarse scroll), port contract for exhibition 1 | contract DL-013; netlist accepted (DL-022, 2026-12-07) | design (netlist simulated alone, frames compared with the contract; not built) | first machine (alias TBD) |
| Power distribution (function names, no alias) | — | LRS-50-5 supply, AC input, distribution board (nine terminal blocks, supply crowbar), branches T1-T8, breadboard rail jumpers, bulk decoupling | accepted (DL-023, 2026-12-07); crowbar PROPOSED (DL-033) | design (checked against the four board netlists, network-solved; not built) | first machine (alias TBD) |
| ROM programmer (function name, no alias) | — | Burns and verifies the SST39SF010A chips (microcode ROMs, program ROM, video timing flash): Arduino Nano + two 74HC595, firmware and PC program | accepted (DL-025, 2026-12-07) | design (firmware built for the Nano; tested against a circuit and flash model; not built) | first machine (alias TBD), exhibition 1 (tool, not part of the machine) |
| System ROM: boot code and monitor (function name, no alias; DL-001 "boot ROM/monitor") | — | Program ROM image: video set-up (palette, font, screen), monitor / loader (D, M, G, C, Intel HEX) on keyboard and ESP32 input, BRK / NMI traps, entry table for programs; games snake and falling blocks (`G 1000` / `G 1008`) | PROPOSED (DL-026; games DL-037) | design (runs on the emulator and, for the boot, on the microcode model against a port model; not burned) | first machine (alias TBD) |

---

## Isaac Newtoast

| Field | Value |
|---|---|
| Alias | Isaac Newtoast |
| Code | — |
| Function | Instruction set architecture (ISA) of the first machine: 16-bit fixed-length instructions (8-bit opcode + 8-bit operand), 8-bit data, 16-bit addresses, accumulator A + R0–R3, pointers X/Y, 16-bit SP, flags Z C N I |
| Revision | rev 4 — **frozen 2026-12-04 by the owner's sign-off (DL-007)**; freeze candidate since 2026-12-03. Includes SHR/ROR/SWAP r (0x3D–0x3F), added before sign-off (DL-010). Also includes ALU A,[p] / [p+] (0x22–0x23), TFA / TAF (0x44–0x45), ST r,[p] / [p+] (0x58–0x59), LD r,[IO:k] (0x68–0x6F), added before sign-off (DL-011). Also includes ALU A,[IO:k] (0x70–0x77), ST F,[IO:k] / LD F,[IO:k] (0x46–0x47), added before sign-off (DL-012) |
| Status | design (ISA frozen; hardware not built) |
| Machines | first machine (alias TBD), exhibition 1 |
| Interfaces (contracts) | Instruction encoding and semantics (`isaac_newtoast.isa`, freeze notes 1–12); memory map ROM 0x0000–0x7FFF, RAM 0x8000–0xFEFF, I/O ports 0xFF00–0xFF1F (`[IO:k]` only, DL-016; +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2 by DL-007), fast page 0xFF20–0xFFFF; vectors RESET 0x0000 / IRQ 0x0008 / NMI 0x0010; CALLP page 0x80; BRK #k service codes; flag byte layout; X caller-saved / Y callee-saved; STATUS b7 BUSY |
| Dependencies | DL-001 (CPU baseline), DL-002 (port interface, I/O map), DL-008 (polling only), DL-009 (alias, shared ownership), DL-010 (change policy, register shifts), DL-011 (new ROM rows only), DL-012 (I/O-page instructions), DL-014 (LD r,[p], TSTV), DL-015 (port writes only from [IO:k]), DL-016 (ports only through [IO:k], port select from IRL), DL-017 (step-1 decode, step counts only); microcode image (alias TBD); CPU datapath (B latch, A loads from bus only, delayed Z) |
| Used by | microcode generator `microcode.py`, assembler/emulator `isaac_newtoast.py`, NTF compiler `compiler/ntf.py`, stdlib `lib/stdlib.asm`, games |
| Compatibility | The ISA may change after the freeze, incompatibly too (DL-010): each change gets a review, a DL entry and a new revision number; an incompatible change lists every affected program, tool and component and updates them in the same change. DL-010's register shifts and the instructions of DL-011 and DL-012 are additive (their opcodes used to run HLT), so existing programs are unaffected. Reserved for planned features: 0x17, 0x1C–0x1E, 0x57 |
| Notes | Earlier working name "daeseong" (a nickname, never an alias). Reviews: `claude/isa-review-daeseong-*.md`, `claude/isa-analysis-rev4-2026-12-03.md`, `claude/ntf-review-2026-12-03.md` (not in the repository as of 2026-12-03; ask the owner). Doc fixes done 2026-12-03: freeze notes 7 and 11–12 are in order in `isaac_newtoast.isa`; the memory-map table in `isaac_newtoast_isa_rev3_decisions.md` now says CALLP page 0x80. DL-010 (2026-12-03): SHR/ROR/SWAP r at 0x3D–0x3F, SHL r / ROL r = assembler aliases of ADD r,r / ADC r,r. DL-011 (2026-12-03): ALU A,[p] / [p+] at 0x22–0x23, TFA / TAF at 0x44–0x45 (TAF loads I too), ST r,[p] / [p+] at 0x58–0x59, LD r,[IO:k] at 0x68–0x6F; ROM rows only. DL-012 (2026-12-03): ALU A,[IO:k] at 0x70–0x77, ST F,[IO:k] / LD F,[IO:k] at 0x46–0x47 (LD F loads I too); ROM rows only. DL-014 (accepted by the owner 2026-12-04): LD r,[p] / [p+] at 0x78–0x87, TSTV [IO:k] at 0x48; ROM rows only. Owner decision 2026-12-03 (DL-014 option a): LD A,[p] / [p+] (0x50/0x51) 3 -> 4 steps (address-setup step). DL-015 (2026-12-04, option w2): only [IO:k] stores write a port. DL-016 (2026-12-04): ports only through [IO:k], reads too; port select from IRL (ADDR=IO AND k < 0x20), no address-bus I/O-hole decode; pointer and stack accesses to 0xFF00–0xFF1F are RAM; setup steps removed from the [IO:k] and pointer loads/stores (doom8 −7.06 %, doom8v3 −7.33 % clock steps); microcode images changed. DL-017 (accepted by the owner 2026-12-04): step-1 decode in the control unit (control bit 31 = S1); branches 3 -> 2 steps, ALU A,#imm 4 -> 3 steps; encodings and semantics unchanged, so rev 4 stays; microcode images changed. DL-036 (2026-12-08, PROPOSED): the emulator and the microcode model drop a store to the program ROM 0x0000-0x7FFF as the CPU board does (`CPU.rom_write` records it); tools only, rev 4 and the microcode images unchanged. DL-038 (2026-12-08, PROPOSED): the assembler range-checks the 16-bit operand of `LDP`, `JMPF` and the long branches (no silent wrap) and rejects an odd jump target; same bytes for every existing program |

---

## Video board (function name; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only) |
| Code | — |
| Function | Discrete text-mode VGA card, 40x30 cells of 8x8, RGB332 palette, font RAM, coarse scroll (DL-004, DL-006); the ESP32/Pico interim display uses the same ports |
| Revision | Port contract fixed by DL-013 (2026-12-03). Netlist 2026-12-06 (DL-022; accepted by the owner 2026-12-07): 68 ICs on 15 breadboards; needs one 74HC157 and two 74HC245 beyond the 12-01 order (buy list in DL-022; in the 12-06 top-up plan, DL-024). Registry format PROPOSED |
| Status | design: netlist in `hardware/video.py`, simulated from its 25 MHz input with a bench CPU writing through the port protocol, whole frames compared with a model of the contract (`hardware/check_video.py`); timing flash image `build/hw/video_timing_rom.bin`; accepted by the owner 2026-12-07 (DL-022: pixel-rate timing required at 25 C, bench check); not built |
| Machines | first machine (alias TBD), exhibition 1 only; another machine or card version is its own configuration |
| Interfaces (contracts) | I/O page offsets: **+0x0 VADDR_L, +0x1 VADDR_H, +0x2 VDATA (VADDR auto-increments after the write), +0x3 VCTRL (b0 display enable, b1 text/tile mode, b2 palette mode 0 = bank / 1 = per-scanline, others reserved)**. Transfer: single pending-write latch, VRAM write during blanking only, CPU polls STATUS b4 VBUSY before each write to +0x0..+0x3 (wait loop on b7 BUSY = TXBUSY OR VBUSY); about 31,000 writes/s, up to about 32 µs latency. Video address layout: 0x0000-0x07FF characters (row x 64 + col), 0x0800-0x0FFF attributes, 0x1000 ROWOFF, 0x1001 COLOFF, 0x1002 FONTPAGE, 0x1003 PALBANK, 0x2000-0x2FFF palette (RGB332), 0x8000-0xFFFF font (page x 2048 + char x 8 + line). +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2 confirmed by DL-007 (SOUND b1 tone on: DL-032) |
| Dependencies | DL-002, DL-004, DL-006 (origin of the items), DL-008 (STATUS b7 BUSY); STATUS register of the I/O coprocessor; DL-021 (I/O bus pins), DL-022 (netlist; pixel-rate timing accepted at 25 C, bench check); datasheets SN74HC11, SN74HC14, SN74HC165 |
| Used by | `lib/stdlib.asm`, `games/doom8v3` (ported to the contract by DL-029; model `games/doom8v3/dev_v3.py`), `games/doom8` (differs: see Compatibility; dropped for exhibition 1, owner 2026-12-07), `rom/system.asm`, `tests/game_sim.asm`, `tools/screenshot.py`, NTF `PORT` variables |
| Compatibility | `games/doom8` differs from the contract: no auto-increment (DL-013), a 64 x 19 screen, JOY at port 5, active-high joystick bits (decision log, open items, 2026-12-06). `games/doom8v3` follows it since DL-029 (2026-12-06): 40 x 19 cells at ROWOFF 27, font page 0 with auto-increment, JOY / JOY2 active low, attributes and palette bank 0 set at boot |
| Notes | Rejected write paths: FIFO per H-blank, VBLANK-only burst, interleaved CPU/display slots (DL-013). Netlist details (DL-022, accepted 2026-12-07): attribute b3-0 foreground / b7-4 background, font bit 7 = left pixel, VCTRL cleared by RESET, VCTRL b1 not built, registers alias over 0x1000-0x1FFF; I/O bus inputs `DB0-7`, `nPW0-3`, `RESET`, outputs `VBLANK` (lines 480-524), `VBUSY`. Bench items in DL-022 |

---

## CPU board (function name; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only) |
| Code | — |
| Function | CPU of the first machine for exhibition 1: microcode control store (4 x SST39SF010A + 5 pipeline 574s), sequencer with the DL-017 step-1 decode, IR, A, B, R0-R3, ALU (2 x 283 + logic + 153 result mux), flags (delayed Z; Z C N I one step late after DEST=F), X, Y (74HC161), PC (74HC161), SP (74HC193), program ROM (four 32 KB images, jumper select on A15 / A16, DL-028), RAM, port decode for ports 0x00-0x0F, reset synchronizer, LEDs |
| Revision | Netlist revision 2 (DL-018, 2026-12-05; accepted by the owner 2026-12-07); 131 ICs, fits the 12-01 order. 2026-12-05: reset synchronizer /PRE from the clock module (DL-019, accepted 2026-12-07). 2026-12-06: program ROM image select jumpers (DL-028: R7 / R8 10k pull-ups on `ROM_A15` / `ROM_A16`) |
| Status | design: netlist in `hardware/cpu.py`, simulated in lockstep with `microcode.PipeCPU` (`hardware/check_cpu.py`); revision 2 accepted by the owner 2026-12-07 (DL-018: COND gate dropped, address-bus LED buffers kept); DL-019 reset change accepted 2026-12-07; DL-028 jumper details PROPOSED; not built |
| Machines | first machine (alias TBD), exhibition 1 only |
| Interfaces (contracts) | Isaac Newtoast rev 4 (DL-007), microcode ROM images and control-word bit map (`SEQUENCER.md` section 6), port strobes `nPR0-7` (read: port k and k + 8 share `/PRk`) / `nPW0-15` with `DB0-7` and `RESET` toward the I/O boards (I/O bus pinout, DL-021), master `CLK`, `RST_REQ` and `nRST_REQ` (reset synchronizer /PRE, DL-019) from the clock module, `nD_IRH` (ISTART) and `RESET` to the clock module (clock link pinout, DL-021) |
| Dependencies | DL-001, DL-004 (LEDs), DL-007, DL-008 (no interrupt hardware; ROM A12 pulled low), DL-015, DL-016, DL-017, DL-028; `SEQUENCER.md`; datasheets in `tests/datasheets/` |
| Used by | first machine; wire list and parts count in `build/hw/` (generated by `hardware/report.py`) |
| Compatibility | Runs the DL-017 microcode images unchanged; needs COND (bit 28) = 0 everywhere and no flag use in the step after DEST=F (checked by `hardware/check_cpu.py`). Ports 0x10-0x1F are not decoded (reads 0xFF); reserved port E reads DDATA |
| Notes | Within the 12-01 order; left for the other boards in `build/hw/cpu_parts.md` (none of 74HC02, 74HC151, 74HC153; 74HC245: 37 used machine-wide, 35 on the 12-01 list + 2 on the top-up, DL-031); see DL-018 |

---

## Clock module and control panel (function names; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only) |
| Code | — |
| Function | CPU clock for exhibition 1: 4 MHz oscillator (FAST) and NE555 knob in two ranges (SLOW) through a glitch-free switch, clock gate that stops with CLK high, RUN/STEP, STEP (one step per press), INSTRUCTION STEP (to fetch step 1 of the next instruction), RESET; buttons debounced by sampling at 61 Hz from a 74HC161 divider. Panel: toggles, buttons and knob on the 120 x 180 protoboard (DL-003) |
| Revision | Netlist 2026-12-05 (DL-019; accepted by the owner 2026-12-07); 15 ICs, within the 12-01 order |
| Status | design: netlist in `hardware/clock.py`, simulated driving the CPU board netlist with the CPU in lockstep with `microcode.PipeCPU` (`hardware/check_clock.py`); accepted by the owner 2026-12-07 (DL-019: no power-on reset for exhibition 1); not built |
| Machines | first machine (alias TBD), exhibition 1 only |
| Interfaces (contracts) | To the CPU board: `CLK`, `RST_REQ`, `nRST_REQ`; from it: `nD_IRH` (ISTART), `RESET` (clock link pinout, DL-021). Panel lines `nBTN_RST`, `nBTN_STEP`, `nBTN_IST`, `nSW_RUN`/`nSW_STEP`, `nSW_FAST`/`nSW_SLOW` (switch to GND, 1k pull-up). Offered to the tone generator (accepted with DL-019): `OSC`, `DIV_RCO1` (OSC / 256 enable), taken up by the I/O board's tone generator (DL-020, accepted 2026-12-07), which also takes `CLK` (clock-to-I/O link, DL-021) |
| Dependencies | DL-002 (sources, ranges), DL-003 (panel), DL-004 (no LEDs on clock lines), DL-006 (instruction step), DL-008 (no NMI/IRQ buttons), DL-018 (CPU board), R3-S5 (ISTART); datasheets SN74HC74, SN74HC161 and the gate datasheets in `tests/datasheets/` |
| Used by | first machine; wire list and parts count in `build/hw/clock_*` and `build/hw/parts_summary.md` |
| Compatibility | Needs the CPU board reset synchronizer's /PRE on `nRST_REQ` (DL-019). No power-on reset: RESET must be pressed after power-on |
| Notes | NE555, oscillator, switches and knob are not in the netlist (no pinout datasheet saved). Bench items in DL-019: oscillator duty and levels, NE555 output level, bounce < 16.4 ms, panel-wire capacitance |

---

## I/O board (function name; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only) |
| Code | — |
| Function | Port devices of exhibition 1 on the CPU board's port strobes: ESP32 link (ports 0-6 TX latch with port number and TXBUSY, DDATA latch with RXRDY, ERR), STATUS (sampled every step), keyboard rows and columns, JOY, JOY2, SOUND (b0 beeper, b1 tone on, DL-032), TONE (tone generator from the clock module's `OSC` / `DIV_RCO1`), MUTE toggle |
| Revision | Netlist 2026-12-06 (DL-020; accepted by the owner 2026-12-07); 23 ICs, within the 12-01 order. 2026-12-07: SOUND b1 tone on/off on the spare half of the SOUND 74HC74 (DL-032, no new parts) |
| Status | design: netlist in `hardware/ioboard.py`, simulated alone and with the CPU board netlist (`hardware/check_io.py`); accepted by the owner 2026-12-07 (DL-020, DL-032); not built |
| Machines | first machine (alias TBD), exhibition 1 only |
| Interfaces (contracts) | Port map and bits: DL-007, DL-013; SOUND b1 = tone on (DL-032). From the CPU board: `DB0-7`, `AB0-AB2`, `RESET`, `nPW0-6`, `nPW8`, `nPW11`, `nPW12`, `nPR1`, `nPR2`, `nPR5`, `nPR6`, `nPR7`; from the clock module: `CLK`, `OSC`, `DIV_RCO1`; from the video card: `VBLANK`, `VBUSY` (I/O bus and clock-to-I/O link pinouts, DL-021). ESP32 side: `TXD0-7`, `TXID0-2`, `TXBUSY`, `RXRDY` out (1k / 1.5k dividers), `RXD0-7`, `nTXACK`, `nRXSET`, `ERR` in (74HCT245), with the handshake rules in DL-020 (PROPOSED by DL-035: `nTXACK` low 25-500 ns with interrupts masked; `nRXSET` held by a 3.3k / 3.3k divider). Keypad rows `KROW0-7` (driven low or open), columns `KCOL0-7`; joystick buttons to GND; `AUDIO` to the LM386 module, `SPK` to the piezo stage |
| Dependencies | DL-002, DL-005, DL-006, DL-007, DL-013, DL-016, DL-018 (port strobes, hold step), DL-019 (`CLK`, `OSC`, `DIV_RCO1`); datasheets SN74HC21, SN74HC125, SN74HC273, SN74HCT245, SN74HC574, SN74HC245, SN74HC161, SN74HC74 and the gate datasheets in `tests/datasheets/` |
| Used by | first machine; ESP32 firmware (not in the repo); wire list and parts count in `build/hw/io_*` and `build/hw/parts_summary.md`; `games/doom8v3` (DL-029, DL-032: STATUS, JOY, JOY2, SOUND, TONE; since 2026-12-07 JOY alone finishes a map: doors and the exit switch are used by walking into them, JOY2 stays for strafe, use and weapon switch) |
| Compatibility | Software sees the DL-007 / DL-013 port contract unchanged; SOUND (b0 beeper, b1 tone on) is cleared by RESET; the tone sounds only while SOUND b1 = 1 (DL-032; write TONE first, its latch is random at power-on). Works without the ESP32 plugged in (TXBUSY never sets) |
| Notes | Not in the netlist: ESP32-S3 board, keypads, joystick buttons, LM386 module, piezo stage. Bench items in DL-020: ESP32 input threshold vs the dividers, SO20 adapter numbering, keypad pinout, audio level |

---

## Power distribution (function names; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only; DL-002 / DL-006 list "power distribution board", "AC power input" and "power supply (LRS-50-5)" among the components without an alias) |
| Code | — |
| Function | Mains to every chip of exhibition 1: AC inlet (switch, 2 A time-lag fuse) -> Mean Well LRS-50-5 set to 5.25 V -> 0.3 m 18 AWG trunk -> distribution board (6x8 protoboard, BR-500C 2P blocks T0-T8, VCC / GND bars, 2 x 100 uF) -> branches T1-T7 (one 18 AWG pair each, eight breadboards, fed at the two middle ones) and T8 (ESP32-S3 board, LM386 module; the Pico 2 W runs from its own USB) -> rail bridges and links (0.6 mm solid wire) |
| Revision | 2026-12-06 (DL-023; accepted by the owner 2026-12-07) |
| Status | design: `hardware/power.py`, checked by `hardware/check_power.py` (coverage, load bound 4.30 A, lowest chip supply 4.669 V, noise margins, connector GND currents, fuse, supply crowbar); wire list and budget in `build/hw/power_wirelist.md`, `power_budget.md`; accepted by the owner 2026-12-07; supply crowbar at T0 PROPOSED (DL-033: KIA431A + 2N3906 + TYN610, trip 5.73-6.79 V; revised 2026-12-08: R3 / R4 500 ohm, 15 A short-circuit current ASSUMED); not built |
| Machines | first machine (alias TBD), exhibition 1 only |
| Interfaces (contracts) | Set point 5.25 V at the LRS-50-5 terminals; every chip between 4.5 V and 5.5 V; breadboard numbering BB1-BB55 of the board wire lists; power never on the inter-board connectors (DL-021) |
| Dependencies | DL-002 (soldered distribution board), DL-003 (terminal cover), DL-006 (AC input parts), DL-018-DL-022 (the loads); datasheet Mean Well LRS-50 (`tests/datasheets/lrs-50.pdf`); TI and memory datasheets for the load bounds; crowbar: ST TYN210-TYN1010 (`tyn610.pdf`), KEC KIA431/F/A/AF (`kia431a.pdf`), 2N3906 (`2n3906.pdf`, Fairchild file; the JCET part's own datasheet not saved) |
| Used by | CPU board, clock module, I/O board, video card, ESP32-S3 board, LM386 module (not the Pico 2 W: own USB, owner 2026-12-07) |
| Compatibility | No change to any board's wiring, the connectors, the port map, the microcode or the ISA |
| Notes | Contact resistances, lengths and module currents are ASSUMED (bench items in DL-023); terminal blocks and the earth wire on the combined order (DL-024, DL-031: green 18 AWG with yellow heat-shrink bands, accepted 2026-12-07); no fuse per branch: meter each branch for a VCC-GND short before connecting it; the ESP32-S3 board never has USB to a PC and the T8 pigtail at once (owner, 2026-12-07); OVP 5.9-7.3 V can exceed the chips' 7 V absolute maximum: the owner did not accept the risk; crowbar PROPOSED in DL-033 (fires below 6.79 V; the LRS-50-5 then hiccups until switched off; hiccup heat, surge and nuisance-trip ripple are bench items) |

---

## Inter-board connectors (function names; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only; DL-008 lists "inter-board bus/connector" among the components without an alias) |
| Code | — |
| Function | Every signal between boards of exhibition 1: **clock link** (CPU board <-> clock module, 8 pins: CLK, RST_REQ, nRST_REQ, nD_IRH, RESET), **clock-to-I/O link** (clock module -> I/O board, 7 pins: CLK, OSC, DIV_RCO1), **I/O bus** (CPU board -> I/O board and video card, 50 pins: DB0-7, AB0-2, RESET, nPW0-15, nPR0-7, VBLANK, VBUSY, nIRQ and nNMI reserved), GND pins between groups |
| Revision | Pinout 2026-12-06 (DL-021; accepted by the owner 2026-12-07) |
| Status | design: pin tables in `hardware/connectors.py`, checked against the CPU board, clock module, I/O board and video card netlists (`hardware/check_connectors.py`, four boards since DL-022); tap pins per board in `build/hw/connectors.md`; accepted by the owner 2026-12-07 (direct jumper wires for exhibition 1; reserved pin names PROPOSED until phase 2); not built |
| Machines | first machine (alias TBD), exhibition 1 only |
| Interfaces (contracts) | The pin numbers and signal directions in DL-021. Exhibition 1 builds each pin as one jumper wire; pins with no load stay unwired but keep their numbers |
| Dependencies | DL-002 (inter-module bus), DL-008 (IRQ/NMI reserved), DL-013 (VBLANK, VBUSY), DL-018, DL-019, DL-020 (the boards' connector signals) |
| Used by | CPU board, clock module, I/O board, video card (taps added by DL-022) |
| Compatibility | No change to any board's wiring, the port map, the microcode or the ISA |
| Notes | Wiring capacitance and delay not included in `tests/timing_b2.py` (data bus rows have +1 to +12 ns at 150 pF): bench items in DL-021. Power is not on these connectors (power distribution board) |

---

## ROM programmer (function name; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only; DL-001 lists "Arduino ROM programmer" as prep work) |
| Code | — |
| Function | Burns and verifies SST39SF010A flash chips on a PLCC32-to-DIP32 adapter: Arduino Nano, two 74HC595 for A0-A15, direct A16, WE#, OE#, CE#, data bus; PC program with a burn plan (label -> image -> board, ref) |
| Revision | 2026-12-06 (DL-025; accepted by the owner 2026-12-07); 2026-12-08 serial protocol 2: resync after a bad line, keyed erase, wrap-safe range check (DL-034, PROPOSED) |
| Status | design: `tools/romprog/romprog.ino` (the DL-025 version builds for `arduino:avr:nano`; the DL-034 version not yet built for it), `tools/romprog/romprog.py`, wiring in `tools/romprog/README.md`; checked by `tests/romprog/test_romprog.py` (loop stage `romprog`) against a model of the circuit and the flash; accepted by the owner 2026-12-07; not built, not tried on a chip |
| Machines | first machine (alias TBD), exhibition 1: a tool, not part of the machine |
| Interfaces (contracts) | Serial line protocol (115200 baud, `tools/romprog/README.md` and the comment in `romprog.ino`, firmware ID "ROMPROG 2" since DL-034: `K` erase key before `C` / `S`); wiring table `WIRING` in `romprog.py`; image files `build/microcode_rom0-3.bin`, `build/hw/video_timing_rom.bin`, program ROM `build/rom/program_rom.bin` (128 KB: four 32 KB images at 0x8000 x n, `rom/pack.py`, DL-028); `write` / `verify --image N` |
| Dependencies | DL-001 (prep work), DL-006 (order: Nano, 74HC595, PLCC socket), DL-022 (timing flash image), DL-034 (protocol 2); datasheets SST39SF010A (`tests/datasheets/sst39sf010a.pdf`), SN74HC595 (`tests/datasheets/sn74hc595.pdf`); Arduino AVR core 1.8.8 pin map |
| Used by | Bring-up of the CPU board and the video card (every flash chip) |
| Compatibility | No change to any board, the ISA, the microcode or the images |
| Notes | Uses one breadboard and three 0.1 uF of the machine's count until all chips are burned; the PLCC adapter pinout is an assumption (continuity test first); burn plan label `program` (U131) holds the diagnostics and the system ROM as four images (DL-028; the DL-026 label `system` was removed) |

---

## System ROM: boot code and monitor (function name; no alias assigned)

| Field | Value |
|---|---|
| Alias | — (assigned by the owner only; DL-001 / DL-002 list "boot ROM/monitor (alias TBD)") |
| Code | — |
| Function | Contents of the program ROM (CPU board U131): boot (SP, video registers, palette bank 0, font page 0 + inverse, empty screen, display on), monitor / loader (`D`, `M`, `G`, `C`, Intel HEX) reading the keyboard matrix and the ESP32's DDATA, BRK / NMI traps, entry table putc / getc / puthex / warm; since DL-037 two games from 0x1000 (snake, falling blocks; sources in `games/`) |
| Revision | PROPOSED 2026-12-06 (DL-026); games added 2026-12-08 (DL-037, PROPOSED); line input backspace over a wrapped line fixed 2026-12-08 (DL-038, PROPOSED) |
| Status | design: `rom/system.asm`, `rom/font.inc` (temporary font, `rom/gen_font.py`), `rom/build.py` -> `build/rom/system_rom.bin`; checked by `tests/rom/test_system_rom.py` (loop stage `system_rom`) on the emulator and (boot, `D`) the microcode model against a model of the video card, keyboard and ESP32 link; the games by `tests/rom/test_games.py` (loop stage `rom_games`: bots play both games against the contract model, microcode lockstep from snapshots); not burned, not run on hardware |
| Machines | first machine (alias TBD), exhibition 1 |
| Interfaces (contracts) | Uses: memory map and vectors (DL-007), video port contract and address layout (DL-013, DL-022 details), STATUS / DDATA / KROW / KCOL (DL-020). Offers (PROPOSED): entry table 0x0020 putc, 0x0028 getc, 0x0030 puthex, 0x0038 warm (`LDP X` / `CALL X`, Y kept); monitor commands and Intel HEX input; RAM use fast page 0xFFDC-0xFFEF, 0xFC00-0xFC4F, stack from 0xFEFF (`M` and Intel HEX refuse these, the whole stack page 0xFE00-0xFEFF and the port range 0xFF00-0xFF1F, 2026-12-08); SOUND = 0 at every monitor entry; game table 0x1000 snake, 0x1008 falling blocks (DL-037); the games use fast page 0xFF20-0xFF89 and RAM 0x8200-0x8D3F and leave with Esc (keyboard row 7, column 3) |
| Dependencies | DL-001 (keyboard, 2-key rollover), DL-006 (font RAM, palette), DL-013, DL-020, DL-022, DL-025 (burn plan; since DL-028 image 3 of label `program`, the image that runs with no jumpers); font8x8 by Daniel Hepper (public domain, `rom/third_party/`) |
| Used by | Every program loaded through the monitor; bring-up after the diagnostics |
| Compatibility | No change to the ISA, microcode, boards or port contract. Programs may use the whole fast page (the monitor re-syncs after them); stdlib (0xF0-0xFF, call page) untouched |
| Notes | Key map, font and palette are PROPOSED placeholders (owner's design). Game titles ("SNAKE", "FALLING BLOCKS") PROPOSED. Bench items: keyboard settle time and bounce (DL-026); the games' playability on the real monitor and joysticks (DL-037) |
