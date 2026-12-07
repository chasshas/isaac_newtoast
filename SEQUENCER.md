# isaac_newtoast control unit: sequencer, ROM map and control-word bit map (rev 4, DL-017 step-1 decode)

Term: in this file "word" = one 32-bit microcode word (control-ROM entry), not the 8-bit data word or the 16-bit instruction.

Status: PROPOSED (R3-B2, R3-S3, R3-S5). Checked in software by the pipeline model
`PipeCPU` in `microcode.py`, which runs from the real ROM images. Hardware leads
may change the circuit, but the ROM image and this map must change together.
Note 2026-12-08: the step-1 decode (DL-017, accepted 2026-12-04) and the CPU board netlist built on this map
(DL-018, accepted 2026-12-07) are accepted; the status of the control-word map itself is for the owner to confirm.

## 1. Blocks

```
            +-----------------------------------------------+
 IR_H[7:0] -+-> A11-A4                                       |
 next_step -+-> A3-A0     4 x SST39SF010A    D[7:0] x4       |
 irq_row  --+-> A12       (microcode ROM) ----------------+  |
 GND      ----> A16-A13                                   |  |
                                ADDR field -> 74HC139 ----+  |  (R3-B1 fix 1: pre-decoded)
                                                          v  |
                              pipeline register: 5 x 74HC574 |
                              (4 x control bytes + 1 x ADDR enables)
                                       |                     |
             field decoders (138/139) <+  SEQ field --> next-step logic
```

- The ROM is read one step ahead. During step k the pipeline register holds
  word k, and the ROM address points at word k+1 of the same opcode row.
- Step counter: 4-bit 74HC161 (synchronous load and clear).

## 2. ROM address pin map

| ROM pin | Signal |
|---|---|
| A0-A3 | next step number (0-15) |
| A4-A11 | IR_H (opcode) as it was at the START of the current step |
| A12 | irq_row (1 = interrupt-entry rows) |
| A13-A16 | tied low |

Address = irq_row << 12 | opcode << 4 | step. Every unused step holds the HALT
word; every unused opcode holds the HLT sequence.

## 3. Next-step rule

| SEQ field of the word in the pipeline register | Next step | Notes |
|---|---|---|
| NONE | counter + 1 | normal |
| END | 0 | instruction boundary: sample NMI / synchronized IRQ, set irq_row |
| (step-1 decode) BR1_OK | 0 | DL-017: same as END, from hardware, not from the ROM word (§9) |
| HALT | frozen | counter and pipeline register hold; NMI restarts at irq row step 0 |
| WAIT | frozen | WAI; wake on NMI or IRQ level (phase 2 hardware) |

- Step 0 and step 1 words (fetch) are identical in every opcode row, so it does
  not matter that the row still uses the OLD opcode while fetching.
- Step 2 is prefetched during step 1, after IR_H was loaded at the end of step 0.
- END_EFF = SEQ=END OR BR1_OK (DL-017). Every use of END (next step 0, interrupt
  sampling, irq_row) takes END_EFF. A branch row therefore never reaches step 2.
- The step counter overflowing past 15 is a microcode bug; the generator rejects it.

## 4. Reset

- Hold the /OE of all pipeline 574s high while reset is asserted.
- Pull resistors on the 574 outputs give every field its inactive value
  (BUS = NONE, DEST = NONE, COUNT = NONE, SEQ = NONE, S1 = 0, strobes inactive).
- On reset release: step counter = 0, irq_row = 0, the pipeline register is
  loaded with word 0 (FETCH0), PC = 0x0000.
- Reset asserts asynchronously (the reset synchronizer's /PRE from the clock
  module) and releases synchronously, just after a rising clock edge (DL-019).
  The clock module keeps the clock running while RESET is high.

## 5. Phase-qualification rule (R3-S3, requirement H7)

Decoder outputs (74HC138/139) glitch while their select inputs change after the
clock edge. These inputs must only see a decoded line ANDed with a stable clock
phase, or a synchronous enable:

| Input | Rule |
|---|---|
| Data-bus source enables (BUS decode, register read select -> 245 /OE) | NOT phase-gated: full step. Half-clock gating fails the register -> B latch path (259 ns / 250). Risk: brief overlap of two drivers while the decoders settle after the edge (no damage expected at HC drive levels; check on the bench) |
| SRAM /WE, port write strobes | decoded line AND second half of the step. Port write strobes also need PORT (below), so only `[IO:k]` stores write a port (DL-015, DL-016) |
| PORT (port select qualifier, DL-016) | PORT = pre-decoded `/ADDR_IO` (574, stable for the step) NOR the static IRL term "k >= 0x20" (IRL b7-b5, settled since the fetch): one 74HC02 level, 68 ns after the edge. Port read 138s: A-C = IRL b2-b0, G1 = PORT, /G2A = /MEMRD. Port write 138s: same, /G2A = /MEMW, /G2B = second-half phase. RAM /OE = /MEMRD OR PORT, RAM /WE also gated with NOT PORT. No address-bus I/O-hole decode: pointer, stack and fetch accesses to 0xFF00-0xFF1F are RAM |
| 74HC193 UP/DOWN (SP+, SP-) | decoded line AND clock phase |
| 74HC74 /PRE, /CLR (EI, DI, CLC, SEC) | do not use; load the flag D input through a mux and clock it. Exception (DL-018): the N flag's delayed DEST=F load uses /PRE, /CLR from a 139 half enabled in the second half; its selects come from registers (result latch, F_LOAD_D), not from the control word |
| PCH constant page (PCHC) | D-input mux on PCH (2 x 74HC157: bus / constant page), never 74HC161 /CLR |
| 574 loads (A, B, registers, F) | clock gated by a stable phase, or a 157 recirculation mux |

## 6. Control word bit map (32 of 32 bits; bit 31 = S1 since DL-017)

| ROM | Bits | Fields |
|---|---|---|
| ROM0 | 0-7 | BUS 0-3, DEST 4-7 |
| ROM1 | 8-15 | ADDR 8-9, RD 10-11, WR 12-13, ALU 14-15 |
| ROM2 | 16-23 | ALU 16-17, ALU_OP 18, COUNT 19-21, PCHC 22-23 |
| ROM3 | 24-31 | FLAG 24-26, PUSH_B 27, COND 28, SEQ 29-30, S1 31 (DL-017) |

Field values are listed in `microcode.py` (BUS, DEST, ADDR, RD, WR, COUNT, PCHC,
FLAG, SEQ lists; index = encoded value).

- ISTART (instruction-step button, DL-006) = DEST decoder output for IR_H. It is
  active only in fetch step 0. No ROM bit. The clock module samples it at the
  step edge, so an instruction step stops in fetch step 1 (DL-019).
- The ADDR field (bits 8-9) is decoded by a 74HC139 BEFORE the extra pipeline
  574, so the address-source 245 enables come straight from a register (R3-B1).

## 7. Interrupt entry (phase 2 hardware)

- irq_row is set at an END boundary from NMI (edge latch) or the synchronized
  IRQ level with I = 1. It selects rows 0x1000-0x1FFF; entry = 7 steps (`INT_ENTRY` in
  `microcode.py`: three pushes, each with a write hold step, then the vector; `INT_ENTRY_STEPS` in the emulator).
- The VEC bus driver puts the vector low byte on the bus (0x08 IRQ, 0x10 NMI),
  PCH gets constant page 0x00.

## 8. Part estimate for the control unit (R3-S6, ESTIMATE, not a netlist count)

Superseded by the netlist count (DL-018, accepted 2026-12-07): `hardware/cpu.py` implements this file, and
`build/hw/cpu_parts.md` has the real count. Differences from the text here: the step-1 invert lookup is a
74HC151 (same function as the 153 half of section 9), the FLAG field drives the flag enables through gates (no
FLAG 138), and the step counter holds the next step number (ROM A3-A0 = counter AND /END_EFF, section 3 rules).
Revision 2 of the netlist (DL-018, fits the 12-01 order) also changes:
- **DEST=F loads the flags one step late:** the bus byte goes into the result latch (the R2-B2 Z latch), and Z C
  N I load from it in the next step. **Microcode rule:** the step after a DEST=F step has FLAG = NONE and uses
  none of BUS=F, BUS=ROR, CUSE, S1 (checked by `hardware/check_cpu.py`; true for every DL-017 word).
- **COND (bit 28) is not built:** it must stay 0 in every word (checked by `hardware/check_cpu.py`).
- DEST 8-11 and COUNT are decoded by 74HC139 halves (DEST 12-15 and COUNT 5-7 are never encoded); DEST b3 is
  pre-inverted into the fifth pipeline 574 with the ADDR enables; those bits are forced to their FETCH0 values
  by END_EFF.
- Port read strobes: one 138 without IR_L b3, so /PRk serves ports k and k + 8 (DL-018).
- RAM /CE tied low; A15 and NOT PORT gate RAM /OE and /WE in one 74HC10 level.
The estimate below is kept as history.

| Part | Use | Count |
|---|---|---|
| SST39SF010A | microcode | 4 |
| 74HC574 | pipeline (4) + pre-decoded ADDR (1) | 5 |
| 74HC161 | step counter | 1 |
| 74HC138 | BUS 2, DEST 2, COUNT 1, FLAG 1, step-1 decode 1 (DL-017) | 7 |
| 74HC139 | ADDR (pre-pipeline), RD, WR, PCHC, SEQ | 3 packages (5 halves) |
| 74HC157 | PCH constant-page mux | 2 |
| 74HC245 | data-bus drivers about 17, address-bus drivers 10 | about 27 |
| 74HC153 | step-1 invert lookup (DL-017) | 1 half |
| 74HC00 / 74HC02 / 74HC86 | step-1 decode glue (DL-017): 2 NAND2, 6 NOR2, 1 XOR | about 2 packages + 1 gate |

Order (12-01): 74HC138 x10 (7 planned elsewhere), 74HC139 x4 (1 planned),
74HC245 x35 (30 planned, much of it for the video card, LED buffers and input
ports). The 138 and 245 counts are probably short. A real netlist count is
needed before 2026-12-04. Owner decision 2026-12-03: buy 74HC245 x10 (ordered 45, spare about 2).

## 9. Step-1 decode (DL-017)

The step-1 word (operand fetch) is the same in every row because it is prefetched
with the old opcode. During that step IR_H already holds the new opcode, so a small
hardware decode does the work that used to need a ROM step of its own.

| Signal | Circuit | Effect in step 1 |
|---|---|---|
| S1 | control bit 31, set only in the step-1 word (pull-down at reset) | enables the decode |
| /BR1, /IMM1 | 74HC138: A-C = IR_H b5-b3, G1 = S1, /G2A = IR_H b7, /G2B = IR_H b6; /Y2 = /BR1 (0x10-0x17), /Y5 = /IMM1 (0x28-0x2F) | valid 90 ns |
| B load enable | NAND2(/DEST_B, /IMM1), then the usual second-half qualification | ALU A,#imm: B <- operand through the 74HC86 |
| step-1 invert | 74HC153 half: select = IR_H b2 b1, C0 = 0, C1 = 1, C2 = 0, C3 = IR_H b0, /G = /IMM1; XOR (74HC86) with the microcode invert | inverted operand for SUB, SBC, CMP |
| L1 (branch taken) | NOR2(/BR1, W), W = complement output of the condition 74HC151 (select IR_H b2-b0; D7 tied low) | PCL /LOAD = NOR2(L0, L1): PCL <- operand; the load overrides the PC+ count of the step, PCH still takes the PCL carry |
| BR1_OK | NOR2(/BR1, EX17), EX17 = NOR2(NAND2(b2, b1), NOR2(b0, b0)) | END_EFF: the branch ends after step 1; 0x17 keeps its HLT row |

Results: branches 3 -> 2 steps, ALU A,#imm 4 -> 3 steps. TST #imm (0x21) and every
other row are unchanged. Timing rows: `tests/timing_b2.py` (DL-017 section); the tightest
is END after step 1 -> next-step address -> microcode flash -> pipeline, 239/250 ns,
which allows the next-step logic one gate level. With two levels, drop the 0x17
exclusion (0x17 then runs as a 2-step no-op).
