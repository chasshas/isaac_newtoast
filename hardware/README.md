# Hardware netlists (first machine, exhibition 1)

Status: **PROPOSED** (DL-018). Not reviewed by the owner, not built. The CPU board is the only netlisted
board so far.

| File | Contents |
|---|---|
| `cpu.py` | CPU board netlist: the source of truth for its wiring. Function-level Python: chips by function, gates packed into packages automatically |
| `parts.py` | Part library: DIP pinouts (each checked against the datasheet in `tests/datasheets/`) and the logic models |
| `netlist.py` | Netlist builder: nets, chips, gate packing, unused-input tie-off, LEDs and pull resistors, static checks |
| `sim.py` | Delta-cycle logic simulator (zero delay per part, bus contention and undefined-value checks) |
| `check_cpu.py` | Runs the netlist from the real microcode ROM images in lockstep with `microcode.PipeCPU` |
| `report.py` | Writes `build/hw/cpu_wirelist.md`, `cpu_netlist.csv`, `cpu_parts.md` |

```
python3 hardware/check_cpu.py            # full check, about 2.5 minutes
python3 hardware/check_cpu.py --quick    # what tools/loop.sh runs, about 40 s
python3 hardware/report.py               # wire list, net list, parts count vs the order
```

## What the check proves, and what it does not

`check_cpu.py` builds the netlist, runs the static checks (every input driven or tied, no two totem-pole
outputs on one net, no unused driven net), then simulates the board from reset: microcode ROMs from
`build/microcode_rom0..3.bin`, program ROM from the test program, RAM with random power-up contents, a test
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
give maxima only), analog effects (ringing, ground bounce, wiring capacitance), the clock module, the I/O boards
and the video card. The simulator gives every part one delta of delay, so it does check that every clock edge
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

**Reset.** `RST_REQ` (debounced button) is synchronized by a 74HC74 on the clock, so `RESET` releases just after
a rising edge and the first step is a full FETCH0. While `RESET` is high: the five pipeline 574s have /OE high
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

## Not netlisted yet

Clock module and control panel (4 MHz oscillator, 555 knob, step, instruction step from `nD_IRH` = ISTART,
reset debounce), I/O boards (port devices on `nPR0-7` / `nPW0-15` and `DB0-7`: video port latches, ESP32
interface, STATUS, keyboard, joysticks, sound, tone), video card, inter-board connector pinout, power
distribution.
