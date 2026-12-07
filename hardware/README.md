# Hardware netlists (first machine, exhibition 1)

Status: CPU board revision 2 (DL-018), the clock module and control panel with the CPU board reset change (DL-019)
the I/O board with the SOUND b1 tone on/off bit (DL-020, DL-032), the inter-board connectors (DL-021) and the video
card (DL-022) and the power distribution (DL-023) **accepted by the owner 2026-12-07**; everything else **PROPOSED**
(the CPU board's DL-028 jumper details, the reserved nIRQ / nNMI pin names), not reviewed by the owner. None built. Netlisted:
the CPU board, the clock module, the I/O board, the video card, the connectors between them and the power
distribution.

| File | Contents |
|---|---|
| `cpu.py` | CPU board netlist: the source of truth for its wiring. Function-level Python: chips by function, gates packed into packages automatically |
| `clock.py` | Clock module and control panel netlist (DL-019): oscillator, 555 switch, step, instruction step, reset debounce |
| `ioboard.py` | I/O board netlist (DL-020): ESP32 link, STATUS, keyboard, joysticks, beeper, tone generator |
| `video.py` | Video card netlist (DL-022): text-mode VGA, palette, font RAM, scroll, CPU write sequencer; `timing_rom()` makes the timing flash image |
| `connectors.py` | Inter-board connector pinout (DL-021): clock link, clock-to-I/O link, I/O bus |
| `power.py` | Power distribution (DL-023): AC wiring, trunk, distribution board, branches, rail jumpers, load bounds, resistor-network solve |
| `parts.py` | Part library: DIP pinouts (each checked against the datasheet in `tests/datasheets/`) and the logic models |
| `netlist.py` | Netlist builder: nets, chips, gate packing, unused-input tie-off (a control pin of a used unit left unconnected is reported as a "default tie" problem), LEDs and pull resistors, static checks |
| `sim.py` | Delta-cycle logic simulator (zero delay per part, bus contention and undefined-value checks) |
| `check_cpu.py` | Runs the netlist from the real microcode ROM images in lockstep with `microcode.PipeCPU` |
| `check_clock.py` | Clock module driving the CPU board netlist: panel scenarios with bouncing buttons, glitch check, lockstep |
| `check_io.py` | I/O board: connector names against the CPU board and clock module, the board alone (tone, flags), ESP32 line levels, a program on the CPU board netlist using every I/O port, the nTXACK width against the fastest poll-and-write loop (DL-035), ten injected wiring faults |
| `check_video.py` | Video card alone: timing image, CPU writes through the port protocol, whole frames compared pixel by pixel with a model of the contract, fault injection |
| `check_connectors.py` | The four boards in one netlist: every shared net is on a connector, drivers match the pinout, every input driven |
| `check_power.py` | Power distribution against the four netlists: every breadboard fed, load bound vs the LRS-50-5, supply at every chip, noise margins across breadboards, connector GND currents, fuse, supply crowbar (DL-033) |
| `report.py` | Writes `build/hw/<board>_wirelist.md`, `<board>_netlist.csv`, `<board>_parts.md` (cpu, clock, io, video), `parts_summary.md`, `connectors.md`, `video_timing_rom.bin`, `power_wirelist.md` and `power_budget.md` |

```
python3 hardware/check_cpu.py            # full check, about 2.5 minutes
python3 hardware/check_cpu.py --quick    # what tools/loop.sh runs, about 40 s
python3 hardware/check_clock.py          # clock module + CPU board, about 1.5 minutes
python3 hardware/check_clock.py --quick  # what tools/loop.sh runs, about 20 s
python3 hardware/check_io.py             # I/O board, about 6 s (--quick: tone N = 255, 254, 240 only)
python3 hardware/check_video.py          # video card, about 3 minutes (--quick: one palette mode, no fault injection, about 40 s)
python3 hardware/check_connectors.py     # connector pinout against the four boards, under 1 s
python3 hardware/check_power.py          # power distribution against the four boards, under 1 s
python3 hardware/report.py               # wire lists, net lists, parts count vs the order, connectors, power
```

## What the check proves, and what it does not

`check_cpu.py` builds the netlist, runs the static checks (every input driven or tied, no two totem-pole
outputs on one net, no unused driven net), then simulates the board from reset: microcode ROMs from
`build/microcode_rom0..3.bin`, program ROM from the test program (in one of the four images the A15 / A16
jumpers select, DL-028), RAM with random power-up contents, a test
device on the port strobes. After every clock step it compares A, R0-R3, X, Y, PC, SP, Z C N I and IR_H with
`microcode.PipeCPU` (Z only when no delayed Z load is pending, R2-B2; Z C N I not in the step right after DEST=F); at the end RAM and the port-write log.
Every settled half step is checked for bus contention, and every register, counter and RAM write for an
undefined input.

Runs: 40 random programs over every rev 4 opcode (ports included; RET/RTI/JMP/CALL/CALLP/MOV SP/BRK are left to
the self-test), a program with every `[IO:k]` form for k = 0x00-0x21, `tests/diag/cpu_selftest` and
`tests/diag/apps`. Six wiring faults injected by hand into revision 1 (lost adder carry, wrong mux input, wrong IR_L
bit, swapped branch condition, miswired SP carry chain, wrong step-counter reload value) and eight into the
revision-2 logic (N set/clear, Z mux, C source, pointer-byte select, COUNT decode, pre-decode PC force, pointer
write select, R0-R3 write-clock enable) were all caught. It also checks the microcode rules the board relies on:
COND (bit 28) never set, no flag use in the step after DEST=F.

Not covered: real propagation delays (that is `tests/timing_b2.py`), minimum delays and hold margins (datasheets
give maxima only) and analog effects (ringing, ground bounce, wiring capacitance).
The clock module, the I/O board and the video card have their own checks, `check_clock.py`, `check_io.py` and
`check_video.py` (below). The simulator gives every part one delta of delay, so it does check that every clock edge
reaches its register through the same number of parts (see "Clocking").

## CPU board design notes

Signal names: `n` prefix = active low. `DB0-7` data bus, `AB0-15` address bus.

**Clocking.** One step = one clock period; the step boundary is the rising edge of `CLK`; `CLK` is high in
the first half. `CLK` reaches every edge input through exactly two gate levels: distribution buffers
`CLKD1`, `CLKD2` (74HC08, true) and `nCLKD1..3` (74HC04, inverted), then a branch buffer (`CLK_SEQ`, `CLK_PC`,
`CLK_PTR` = INV of `nCLKDn`) or a gated clock: `OR(/enable, CLKDn)` (74HC32) or `NAND(enable, nCLKDn)` (74HC00).
A gated clock is high in the first half, follows the enable in the second half and rises at the step edge
(R3-S3). Load enables must settle before the second half (125 ns at 4 MHz). The register-write clocks R0-R3 come
from a 138 with `/G2B = CLKD2`, the N flag set/clear from a 139 half with `/G = CLKD2`.

**Reset.** `RST_REQ` / `nRST_REQ` (debounced button, clock module) go to a 74HC74: `nRST_REQ` on /PRE asserts
`RESET` at once, also with the clock stopped or slow (DL-019); `RST_REQ` on D releases it just after a rising
edge, so the first step is a full FETCH0. A reset during a write step can corrupt the byte being written. While `RESET` is high: the five pipeline 574s have /OE high
(pull-downs give every control field its inactive value, SEQUENCER.md section 4), `/ADDR_PC` is pulled low so the
PC drives the address bus, PC and the I flag are cleared, and the step address is forced to 0 while the step
counter loads 1.

**Sequencer.** The 74HC161 step counter holds the *next* step number. ROM A3-A0 = counter AND `/END_EFF`
(one gate level, as `tests/timing_b2.py` row `s1_end` assumes). `END_EFF` = (SEQ = END) OR reset OR `BR1_OK`;
on `END_EFF` the counter loads 1. SEQ = HALT or WAIT stops the counter (ENP = ENT = 0); the pipeline then
reloads the next word of the row, which is the HALT word, every step.

**Differences from the earlier estimates** (`SEQUENCER.md` section 8, DL-017, isaac_newtoast_isa_rev3_decisions.md).
Revision 2 (DL-018) fits the 12-01 order with no top-up:
- Step-1 invert lookup: a 74HC151 (select IR_H b2-b0, D2 = D3 = D7 = 1, /G = /IMM1) instead of a 74HC153 half.
- Pre-decoded fifth pipeline 574: ADDR enables (139 half) and `/DEST3`, forced to FETCH0 values by `END_EFF` so a
  step-1 branch end does not wait for the flash (timing row `predecode_s1_end`).
- DEST 8-11 and COUNT on 139 halves; R0-R3 write select through two 157 levels; pointer-byte loads from a 139 half.
- **Flags after DEST=F load one step late** from the result latch (`F_LOAD_D`); N through /PRE, /CLR (exception
  to the SEQUENCER.md rule, see DL-018), Z and I through a 157 input, C from a 74HC151 (SEC, carry AND add, A0,
  CLC, latch b1). N on ALU steps takes bus bit 7 directly. Microcode rule: the step after DEST=F uses no flags.
- No COND gate (bit 28 must be 0); PCL /LOAD = AND(/D_PCL, NAND(BR1, COND_OK)).
- X/Y increment: ENP = PTR+ on all eight 161s, ENT of the low stage = IR_L b0 select.
- RAM /CE tied low; RAM /OE, /WE = NAND3(..., NOT PORT, A15) (74HC10). Flash /OE = /MEMRD.
- Ports: write strobes 0x00-0x0F (two 138s); **read strobes `nPR0-7` from one 138 without IR_L b3: port k and
  k + 8 share `/PRk`** (DDATA /PR6, STATUS /PR7, KCOL /PR1, JOY /PR2, JOY2 /PR5; reserved E reads DDATA). 0x10-0x1F
  not decoded: reads 0xFF (data-bus pull-ups), writes go nowhere, never RAM.
- Pointer stores to their own pointer bytes stay undefined (freeze note 5); the check avoids them.

**LEDs (DL-004).** 192 LEDs in 25 groups on always-driven outputs: pipeline (32), step counter (4), IR_H, IR_L,
A, B, flags (4), R0-R3, X, Y, PC, SP, and the data and address buses through one always-enabled 245 per 8 lines.
1 kohm bussed SIPs to GND. Colours fit the 12-01 order (96 red, 60 green, 36 yellow). The pre-decoded ADDR
register has none: pipeline register 1 already shows the ADDR field.

## Clock module and control panel (DL-019)

Signal names: `n` prefix = active low. Off-board nets are listed at the end of `build/hw/clock_wirelist.md`.

**Sources.** `OSC` (4 MHz can; jumper option `fast_src="DIV2"`: 2 MHz from divider bit 0, exact 50 % duty) and
`CK555` (NE555 astable, knob RV24 1M with a 1k in series, R1 1k, 10 nF fixed plus 1 uF switched in parallel by the
RANGE toggle, so the 555 never loses its capacitor during the throw: about 72 Hz-48 kHz and 0.72-480 Hz,
DL-002). The 555, oscillator, switches and knob are not in the netlist (no pinout datasheet saved).

**Glitch-free switch.** Each side: two 74HC74 clocked on the falling edge of its own source, enabled only when the
other side is off; `TB = NAND(NAND(OSC, FEN), NAND(CK555, SEN))`. FAST is taken in FAST position or in STEP mode;
SLOW only in SLOW position and RUN mode. With the toggle between its throws both sides are wanted and the enabled
one stays.

**Clock gate.** `CLK = TB OR /EN`, `EN = step pulse OR IRUN`, both from flip-flops on the rising edge of TB: /EN
settles while TB is high (94/125 ns), so CLK has no short pulse and, when stopped, stays HIGH (first half of a
step: nothing is written, the LEDs show the state after the edge).

**Run control.** `IRUN` (74HC74) next = RUN position OR instruction-step pulse OR `RESET` OR (IRUN AND the step
that ends is not FETCH0, `/D_IRH` = ISTART). So: RUN runs; RUN -> STEP and INSTRUCTION STEP stop in **fetch step 1**
(IR_H holds the next opcode; the registers show the previous instruction's result); RESET starts the clock, and in
STEP mode the CPU stops in fetch step 1 of the instruction at 0x0000. STEP gives one TB period of clock per press.
A halted CPU never reaches FETCH0: instruction step and RUN -> STEP keep the clock running until RESET.

**Debounce.** Buttons and toggles switch to GND with a 1k pull-up (fast rising edge). The three buttons are sampled
by 74HC74s at `DCLK` = OSC / 65536 = 61 Hz (16.4 ms, longer than the bounce); STEP and INSTRUCTION STEP are
then edge-detected in the TB domain (two flip-flops each). No 74HC14, no RC. No power-on reset: press RESET after
power-on.

**What `check_clock.py` proves.** It builds the clock module into the CPU board netlist and drives the oscillator,
the 555 and the panel (bouncing buttons, toggles with break-before-make and bounce); the CPU runs `cpu_selftest` in
lockstep with `microcode.PipeCPU` from every reset release. Runs: RUN at FAST; STEP mode (reset ends in fetch
step 1 at 0x0000, reset asserts with the clock stopped, 25 STEP presses = 25 steps, 25 INSTRUCTION STEP presses each
end in fetch step 1); RUN -> STEP -> INSTRUCTION STEP -> RUN six times; RUN at SLOW with FAST/SLOW switches (one
with the toggle between its contacts for several 555 periods) and a reset mid-run; without `--quick` also the
real 61 Hz debounce clock with 5 ms bounce. CLK and TB must have no pulse shorter than half an oscillator period.
Time is compressed in the other runs (debounce clock = divider bit 3, 555 at about 330 kHz). Not covered:
delays (`tests/timing_b2.py` DL-019 rows), the analog 555 and oscillator, metastability. Seven injected wiring
faults: six caught; removing the slow side's interlock is not (see DL-019).

**Used by the tone generator (DL-019 offer, taken up by DL-020):** `OSC` and `DIV_RCO1` (high for one oscillator
period in 256), so the tone generator on the I/O board needs no prescaler of its own.

## I/O board (DL-020)

Port devices on the CPU board's `nPW0-15` / `nPR0-7` strobes and `DB0-7` (ports from DL-007). Off-board nets are
listed at the end of `build/hw/io_wirelist.md`.

| Port | Device |
|---|---|
| 0x0-0x6 W | ESP32 TX latch: two 74HC273 (byte, port number from `AB2-AB0`) clocked by `nTXW` = AND of `nPW0-6`; sets TXBUSY |
| 0x6 DDATA R | 74HC574 latched by the ESP32 (`nRXSET` falling edge, through an always-enabled 74HCT245); RXRDY set by `nRXSET`, cleared at the end of a DDATA read step |
| 0x7 STATUS R | 74HC574 sampled at every step edge (`CLK`): b0 TXBUSY, b1 RXRDY, b2 VBLANK, b3 ERR, b4 VBUSY, b7 BUSY |
| 0x8 KROW W | 74HC574; each bit enables a 74HC125 gate with its input tied low (row driven low or open: no row diodes) |
| 0x9 KCOL, 0xA JOY, 0xD JOY2 R | 74HC245 each; 10k pull-ups on the columns and buttons; JOY b5-b7 read 1 |
| 0xB SOUND W | 74HC74, both halves: b0 beeper, b1 tone on (DL-032); both cleared by RESET |
| 0xC TONE W | 74HC574 (N) + 8-bit reload divider (two 74HC161) clocked by `OSC`, counting on the clock module's `DIV_RCO1` (OSC / 256), reload = NAND(counter = 255, tick), output = bit 0 of a third 161, held clear (silent) while SOUND b1 = 0; mixed with the beeper into the LM386 module, MUTE toggle |

Every write lands on its latch at the rising strobe; the CPU's hold step keeps `DB` and `AB` valid a full step
after it. ESP32 levels: 1k / 1.5k dividers out (3.0 V), 74HCT245 in; 3.3k resistors define every ESP32 line
when the ESP32 is not plugged in (TXBUSY then never sets; `nRXSET` by a 3.3k / 3.3k divider, DL-035 PROPOSED).
`check_io.py` runs a program on the CPU board netlist
that scans the keyboard (three keys, two in one column), reads both joysticks, writes SOUND, TONE, DCMD, DARG,
VDATA and DDATA and reads two DDATA bytes against an ESP32 stand-in, then checks RAM, the ESP32's log and bus
contention; the board alone checks the tone frequency for several N, the flags, RESET and the ESP32-absent case.
Ten injected wiring faults (in the script since DL-035) are caught, three by the static check; the nTXACK width
(DL-035, PROPOSED: 25-500 ns) is run against the fastest poll-and-write loop at every phase (a 3.5 us ack loses
bytes); the ESP32 lines into the 74HCT245s are checked for a defined level with the ESP32 absent (5 % resistors,
VCC 4.5-5.5 V). Not covered: the ESP32 firmware, the output dividers' levels at the ESP32 and the audio mix
(ESP32-S3 pin figures UNVERIFIED), metastability of the asynchronous flags.

## Video card (DL-022)

Discrete text-mode VGA card on the I/O bus (`DB0-7`, `nPW0-3`, `RESET` in; `VBLANK`, `VBUSY` out), port contract
DL-013. 68 ICs on 15 breadboards; the 25 MHz oscillator can and the VGA D-SUB are off-board connections.

| Block | Parts |
|---|---|
| Pixel clock and phases | 74HC74 divides 25 MHz by 2 (PCLK 12.5 MHz). A 74HC161 on the falling edge (states 9..15, 0) and a 74HC574 shift chain give one-hot phases P0-P7 (nets `PH0-PH7`); gated clocks Gk = AND3(PCLK, Pk) (74HC11). Cell clock `CCLK` = G7 |
| H/V timing | Cell counter (0-49) and line counter (0-524), five 74HC161, address a spare SST39SF010A (`build/hw/video_timing_rom.bin`, from `video.timing_rom()`); a 74HC574 registers /HSYNC, /VSYNC, BLANK, VBLANK, end of line, end of frame, column load and write-allowed for the next cell. No decode gates |
| Text | Row (ROWOFF, +1 every 16 lines) and column (COLOFF, +1 per cell) counters; three 74HC157 select them or VADDR for the character and attribute RAMs (two CS18LV02565, address row x 64 + column) |
| Font | Character latch (574, /OE) + FONTPAGE (574, /OE) + line bits (74HC125), or VADDR through two 74HC245, address the font RAM; its byte goes straight into a 74HC165 (bit 7 = left pixel) |
| Palette | Read twice per cell: background index (attribute b7-4) then foreground (b3-0) through a 74HC157 (select = the phase counter's Q2) and four 74HC125; high address PALBANK (574) or the scanline copy (574) by VCTRL b2; background pre-latch at G3, both colour latches at `CCLK` |
| Output | Two 74HC157 select foreground or background colour per pixel from the 165; their strobe = BLANK forces black; RGB332 resistor DAC (820 / 1.5k / 3.3k, 680 / 1.3k) |
| CPU side | VADDR: four 74HC161 loaded from `DB` while idle, +1 after each card write; VDATA: four 74HC574 (one per RAM data bus) through the spare 74HCT245; VCTRL b0, b2 in a 74HC74 (cleared by RESET); VBUSY set by the VDATA strobe. A 74HC161 sequencer writes in blanking only (flash bit "write allowed"): RAM outputs off, address and data on, one-phase /WE (74HC138 + 74HC139 target decode), VADDR + 1, VBUSY clear; RAM /OE and the drive enable are registered at G3 |

`check_video.py` checks the timing image (400 pixel clocks per line: 320 visible, 8 / 48 / 24; 525 lines: 480
visible, 10 / 2 / 33), then simulates the card from its 25 MHz input: a bench CPU writes font bytes (across a 256-byte
VADDR boundary), palette entries, characters and attributes (across a row end) and the four registers, polling
VBUSY as the software does; every byte is checked in the RAMs. With the display on it writes to hidden rows and an
unused palette bank during visible lines (horizontal blanking only) while a whole frame (525 x 400 pixel clocks) is
recorded and compared with a software model of
the contract (scroll, font page, bank and per-scanline palette, attribute nibbles, sync). Bus contention is checked
in every write sequence and on sampled pixel clocks. Three injected wiring faults (165 bit order, palette nibble
select, VADDR bits) are caught. Not covered: real delays (`tests/timing_b2.py`, DL-022 rows; two pixel-rate paths
pass at 25 C only), the analog DAC levels, the floating RAM data buses during the write sequence (held by wiring
capacitance in the model, `keepers`).

## Inter-board connectors (DL-021)

Three connectors, named by function; pin numbers are the contract (`connectors.py`), the tap pins on each board are
in `build/hw/connectors.md`.

| Connector | Boards | Pins |
|---|---|---|
| clock link | CPU board <-> clock module | 1 GND, 2 CLK, 3 GND, 4 RST_REQ, 5 nRST_REQ, 6 nD_IRH, 7 RESET, 8 GND |
| clock-to-I/O link | clock module -> I/O board | 1 GND, 2 CLK, 3 GND, 4 OSC, 5 GND, 6 DIV_RCO1, 7 GND |
| I/O bus | CPU board -> I/O board, video card | 1 GND, 2-9 DB0-7, 10 GND, 11-13 AB0-2, 14 RESET, 15 GND, 16-19 nPW0-3, 20 GND, 21-24 nPW4-7, 25 GND, 26-29 nPW8-11, 30 GND, 31-34 nPW12-15, 35 GND, 36-39 nPR0-3, 40 GND, 41-44 nPR4-7, 45 GND, 46 VBLANK, 47 VBUSY, 48 nIRQ (reserved), 49 nNMI (reserved), 50 GND |

Exhibition 1 builds each pin as one jumper wire (no headers on the order); a GND pin is a wire between the two
boards' GND rails, bundled with its signals; a pin with no load on the far board stays unwired but keeps its number.
CLK reaches the I/O board straight from the clock module. `check_connectors.py` builds the four boards into one
netlist (gates packed per board, `Design.board`) and checks that every net on two boards is on a connector joining
them, that each pin's driver is the only board driving it (DB0-7 three-state), that every input is driven, and that
a driven pin without a load is one of the DL-021 spare strobes / selects (explicit list; SOUND moved to nPW12 is
an injected fault the check catches). Not covered: wiring capacitance and delay (bench items in DL-021).

## Power distribution (DL-023)

Mains -> AC inlet (switch, 2 A time-lag fuse) -> LRS-50-5 set to **5.25 V** (terminals 5 / 4, machine running) ->
0.3 m 18 AWG trunk -> distribution board (6x8 protoboard: BR-500C 2P blocks T0-T8, VCC and GND bars, 2 x 100 uF) ->
one twisted 18 AWG pair per branch:

| Block | Feeds | Feed breadboards |
|---|---|---|
| T1-T4 | CPU board BB1-8, BB9-16, BB17-24, BB25-32 | the two middle breadboards of each run |
| T5 | clock module BB33-35 and I/O board BB36-40 | BB36, BB37 |
| T6, T7 | video card BB41-48, BB49-55 | BB44, BB45; BB51, BB52 |
| T8 | ESP32-S3 board, LM386 module (own pigtails, never through a breadboard rail); the Pico 2 W runs from its own USB | — |

Each branch conductor ends in four 0.6 mm pigtails (upper and lower rail pair of both feed breadboards). The
breadboards of a branch are snapped together in a column; on each a bridge joins its upper and lower rail pair at
both ends, and a link joins the lower pair of one to the upper pair of the next at both ends.

`check_power.py` takes every chip, LED, resistor and module of the four netlists with an upper-bound current
(datasheet ICC and Cpd at each net's fastest rate, memory ICC max, LEDs at 5.5 V / 1k, ASSUMED module allowances),
solves the tree as a resistor network (VCC a star; GND the same plus the connectors' GND pins) with the supply at
its lowest, and checks: every breadboard in one branch, the load bound against the LRS-50-5 rating and derating,
every chip between 4.5 V and 5.5 V, noise margins for every net that crosses breadboards (rail offsets of both
ends), the current in each connector GND jumper, the fuse against the input current, and the supply crowbar
(DL-033): trip window, peak at T0 in a supply fault (transient model), gate drive, SCR surge. It reports how far the
ASSUMED resistances (breadboard contacts, terminals, rails: no datasheets) may grow before a chip falls below
4.5 V (x1.51). Nine injected faults are caught (five of them crowbar divider and gate errors). Not covered: transients and ripple (the LRS-50-5 runs in burst mode
below half load), inrush against the fuse, the real contact resistances and module currents (bench items, DL-023).

Owner rules (2026-12-07): no fuse per branch, so measure each branch VCC to GND for a short before connecting it to
its block; the ESP32-S3 board never has USB to a PC and the T8 pigtail at the same time. The LRS-50-5 OVP (5.9-7.3 V)
can exceed the chips' 7 V absolute maximum (risk not accepted): **supply crowbar PROPOSED (DL-033)** at T0 across the
bars: KIA431A shunt reference on a 1.5k / 1k divider, 2N3906 gate driver (R3, R4 two 1k in parallel each,
revision 2026-12-08), TYN610 SCR; trip 5.73-6.79 V (above the
highest normal 5.395 V and the ADJ range top 5.65 V, below 7 V); peak at T0 6.82 V in the modelled fault. When it
fires the LRS-50-5 hiccups until it is switched off at the inlet. Wiring, pins and the bench firing test (R2 = 3.3k)
in `build/hw/power_wirelist.md`.
