> **HISTORY (note added 2026-12-08):** design record of rev 3 / rev 4, kept for its rationale. DL-007 froze the ISA
> on 2026-12-04 (owner sign-off) and DL-009 ended the separate ISA team, so "ISA team signs off" below is history.
> Q4's call page 0x01 was superseded: the CALLP page is 0x80 (memory-map table below, DL-007).
> [`claude/decision-log.md`](claude/decision-log.md) wins over this file.

# Unit 1 ISA — rev 3 decisions (designer proposal)

Status: proposal (file = rev 4: rev 3 decisions + rev 4 additions below). ISA team signs off. Current (after DL-014): 114 instruction lines, 51 mnemonics, 115/256 opcodes, 28,912/65536 encodings, 0 overlaps.

| Q | Topic | Decision | Why | HW impact / check |
|---|---|---|---|---|
| Q1 | Branch page, alignment | Target page = page of next instruction; even addresses only | Matches §3 and §7.7; no adder | Assembler rejects cross-page targets (done) |
| Q2 | LDI r in opcode | Keep, 8 opcodes (0x08–0x0F) | §1 requires LDI r / XL / XH | +1 157 on opcode b2–b0 path; accepted warning |
| Q3 | V flag, slot 7 | No V. 0x17 reserved | V is 선택 | Frees 1 microcode branch |
| Q4 | CALLP page | Call page = 0x01 (system ROM, even entries, ≤128) | Needs a fixed high byte | Constant-driver select for PC high byte vs IO high byte: one 157 select, check |
| Q5 | Carry / BIC | C = no borrow after SUB/SBC/CMP; BIC kept; no XNOR/ORN mnemonic. Emulator applies the operand inv bit to all logic ops, so ALU_R operand ss=10 i=1 = A OR NOT r and ss=11 i=1 = XNOR (raw encodings) | Matches DL-007 draft (requirements doc, not yet in decision-log.md) and §2 | Execute path (138→245→bus→283×2→153→A) still to check vs 250 ns |
| Q6 | I/O page | LD/ST [IO:k]; IO_BASE = 0xFF00 | 256-byte aligned; counts as replacement for IN/OUT (§5) | Memory map must put IO at 0xFF00; stack below it |
| Q7 | Shifts | SHL SHR ROL ROR SWAP kept; INC A/DEC A/NOT/NEG as macros | SHL needed (ADD A,A not encodable) | Second 153 mux level: count chips and delay |
| Q8 | INC/DEC | INC p only; no DEC p | 161 count-up only; DEC X needs 193 (not for exhibition 1) | Revisit only if game code needs DEC X |
| Q9 | Stack, interrupts, reset | Stack grows down, SP = next free. RESET 0x0000, IRQ 0x0008, NMI 0x0010. Entry pushes PCH, PCL, F, clears I. RTI pops F, PCL, PCH, sets I. IRQ/NMI chosen by one ROM address bit | Answers §4 request; rev 1 single vector + NMI | Vector addresses are a proposal; memory map must match |
| Q10 | Store timing | Stores and PUSH in one 250 ns step (3 steps) | Matches draft | **Resolved 2026-12-03:** tWR hold step after every write (stores 4 steps). Datasheet values checked; bench measurement optional |
| Q11 | Flags | Z C I N. ALU only. Shifts set C. CMP/TST set Z N C. AND/OR/XOR/BIC clear C. Loads/transfers set none | Simpler flag logic | Loops testing a loaded byte need CMP/TST (+3 steps). Accepted |
| Q12 | Instruction start | One microcode bit, 1 in first fetch step | Step button, IRQ sampling, LEDs | Uses 1 of 32 control bits |
| Q13 | Two-reg ALU destroys A | Accepted. step2 A←d, step3 A←A op s | About 3 extra ICs to keep A | **Resolved 2026-12-03:** bus source enables are not half-clock gated (gated = 259 ns, fails) |
| Q14 | Names | TRA (A←r), TAR (r←A). MOV A,r / MOV r,A accepted as assembler aliases | Checker cannot tell MOV A,r from MOV r,A | Coverage card: add req= on TRA/TAR, PUSHF/POPF, LD/ST [p+], MOV SP,p, TST |

## Interrupt entry (Q9), as implemented in isaac_newtoast.py

1. Sampled at each instruction boundary, before fetch.
2. NMI: taken regardless of I.
3. IRQ: taken only if I = 1.
4. Entry: push PCH, push PCL, push F, I ← 0, PC ← vector.
5. HLT stops the CPU; interrupts are ignored while halted (not specified by the ISA; assumption).

## Emulator / assembler status

- 114 instruction lines parsed from `isaac_newtoast.isa` (73 lines before DL-010, 76 before DL-011, 101 before DL-012, 111 before DL-014). Zero overlaps.
- Rev 3 test set (9 tests at the time; current count: see tools/loop.sh): ALU, loop/branch, IO store, CALLP/RET, IRQ+RTI, NMI, IO vs stack placement.
- Not verified: the real checker (no checker file provided); cycle counts are from the step= estimates, not from microcode.

## Open after rev 3 (needs hardware or ISA-team input)

- Q10 resolved by the tWR hold step (2026-12-03).
- Q5 execute-path timing against 250 ns.
- Q4 constant-driver implementation.
- Vector addresses vs final memory map.
- Whether NMI should wake a HLT (currently no).
- LD A,[X+imm8] (선택) not included; needs an adder.

## Rev 4 additions (designer proposal)

| Opcode | Mnemonic | Source | HW cost / note |
|---|---|---|---|
| 0x57 | DEC p | REMOVED | Would need X/Y as 74HC193. No extra order approved, so Q8 stands: INC p only. |
| 0x66 | PUSH p | doc 4 (권장) | No new parts; uses SP path. Pushes high byte then low. |
| 0x67 | POP p | doc 4 (권장) | Pops low byte then high. |
| 0xFE | BRK | doc 6 (선택) | Software interrupt: pushes PC, F; I<-0; vector 0x0008. Shares IRQ entry. |
| macro | INC A, DEC A, NOT A | Q7 | Assembler rewrites to ADD A,#1 / SUB A,#1 / XOR A,#0xFF. NEG A not added (needs 2 instructions). |

Counts after rev 4 (DEC removed): 73 lines, 46 mnemonics; after DL-010 (register shifts): 76 lines, 46 mnemonics; after DL-011: 101 lines, 48 mnemonics; after DL-012: 111 lines, 50 mnemonics; after DL-014: 114 instruction lines, 51 mnemonics.
Test count: checked by tests/doccheck.py against `python3 tests/test_cpu.py`. Rules check: PASS. Added after review: odd-address rejection (instructions, branch and CALLP targets); inv bit applied to OR/XOR.

## B2 decision (ALU timing): option 1 adopted

- One 74HC574 B-operand latch after the 74HC86 inverter, before the 283 adders.
- Steps: ALU_R, ALU_I, TST(#imm) 3 -> 4. ALU_RR 4 -> 5. Shifts and transfers unchanged.
- Worst-case path (reviewer's datasheet figures, not re-verified here): step N 192 ns, step N+1 215 ns, both under 250 ns.
- Flag logic (Z/N/C) still unchecked. Bench-verify before PCB.
- Latch LEDs show the B operand to visitors. Adds 1 IC, 8 LEDs.

## S1 decision: option A adopted
- I/O ports: 0xFF00-0xFF1F (`[IO:k]`, k=0x00-0x1F), routed to device hooks.
- Fast variables: `[IO:k]`, k=0x20-0xFF, plain RAM at 0xFF20-0xFFFF. 3 steps, X preserved.
- Assembler rejects `[IO:k]` with k>0xFF.
- Not decided: final memory map (RAM 0x8000-0xFEFF + 0xFF20-0xFFFF proposed).

## S2 decision: level IRQ model
- IRQ is a device-owned level (`irq_line`). CPU samples it through a 1-boundary synchronizer (`irq_sync`).
- Ack: write to port IRQ_ACK = 0x0F clears the level (PROPOSED port, not in the port map yet).
- WAI wakes on NMI or synchronized IRQ level, regardless of I. I=0: continue, level stays pending.
- NMI stays edge (one-shot pulse, releases HLT).
- Handler without ack re-enters forever (tested).

## B2 verification (tests/timing_b2.py)
- VERIFIED from TI SN74HC574 datasheet (SCLS148H): tpd CLK->Q 45 ns max at 4.5 V, -40..85 C; setup 25 ns.
- NOT verified (reviewer figures used): 138, 245, 86, 283, 153.
- Path without flags: step N 192 ns, step N+1 215 ns. PASS against 250 ns.
- OPEN PROBLEM: flags computed in the same step as the adder result (287 ns with assumed flag logic) FAIL.
  Options: (a) flags from A register output in step N+2 (A CLK->Q 45 + zero detect + setup, about 120 ns, fits)
  (b) CMP/TST get 5 steps with a result-to-flags step.
  Decision needed. Flag logic values must come from datasheets.

## Z flag decision: option A (chosen 2026-12-02)
- Z is computed from a latched result in the NEXT step, not in the same step (same-step = 284 ns, fails).
- Needs a result latch: one 74HC574 from the spare stock (no purchase). Also used by CMP/TST, which do not write A.
- Z path with latch: 45 (574 CLK->Q) + 23 + 23 + 23 (3 gate levels) + 25 (74HC74 setup) = 139 ns.
- N and C stay same-step (verified, pass).
- Microcode: one extra step for flag-only results (CMP/TST) is NOT needed with the result latch; confirm during microcode design.

## Memory map (rev 4, DECIDED by builder 2026-12-02; frozen by the owner's sign-off 2026-12-04, DL-007)

| Range | Use | Notes |
|---|---|---|
| 0x0000-0x0007 | RESET vector area | RESET = 0x0000 |
| 0x0008 | IRQ vector | level IRQ, ack via port 0x0F |
| 0x0010 | NMI vector | edge |
| 0x8000-0x80FF | CALLP page 0x80 (first RAM page; part of RAM) | CALLP entries are low byte only. Moved from 0x01 (Q4) to 0x80 in round 3 so programs loaded into RAM can CALLP hot helpers; the monitor/loader fills it |
| 0x0000-0x7FFF | ROM | boot/monitor, system font source |
| 0x8000-0xFEFF | RAM | stack grows down from SP=0xFEFF |
| 0xFF00-0xFF1F | I/O ports (device hooks) | `[IO:k]`, k=0x00-0x1F |
| 0xFF20-0xFFFF | fast variables (RAM) | `[IO:k]`, k=0x20-0xFF |

Port IRQ_ACK = 0x0F (PROPOSED, S2). Video/keyboard/joystick/tone ports use the DL-002/005/006 map, offsets +0x0..+0xD.

## Parts policy (revised 2026-12-02, replaces "no additional parts orders")

- Prefer the 12-01 order (12-01 수정 주문안, 462,671 KRW incl. VAT) and its spare stock.
- A few additional parts MAY be bought when they clearly help (flexible, owner decides per case).
- Every proposal that adds an IC states: count, unit price, source, and the stock-only alternative.
- Earlier rejections made under the strict rule (e.g. DEC p, needs 74HC193 x6) can be reopened.
## Port map addition (rev 4, 2026-12-02): IRQ acknowledge

| Offset (from IO_BASE 0xFF00) | Name | Dir | Function |
|---|---|---|---|
| +0x0F | IRQ_ACK | W | any write clears the IRQ level (S2). PROPOSED, not yet in DL-002 table |

Ports used by the emulator: +0x00-+0x1F (device hooks). Fast variables: +0x20-+0xFF (RAM).

## Remaining review items: decided by the builder (2026-12-02), name still TBD

| Item | Decision |
|---|---|
| S5 SP/regs at power-up | Emulator does not hide it: `uninit_sp_uses` counts any push/pop/call/interrupt before `MOV SP,X`. Tests check it. Real code must init SP first. |
| S7 ROM budget | Computed in rules_check from named parts: superseded by the microcode design (R3-B2): irq_row 1 + opcode 8 + step 4 = 13 of 17 (condition is a load gate, IRQ sync is a flip-flop, neither is a ROM address bit). Header comments fixed (WAI at 0x07). |
| U1 MOV field order | MOV d,s is `--sss ddd`: d in b2-b0 (write select), s in b5-b3 (read select). ALU_RR keeps its own layout. |
| U2 IRQ vector stub | Vector 0x0008 = `CALLP irq_dispatch` / `RTI`. Dispatcher lives in the call page (0x0100-0x01FF; superseded in round 3: the call page is now 0x8000-0x80FF, see item A below). Test: irq_dispatch acks and returns. |
| U3 register convention | X = caller-saved (scratch, also clobbered by JMPF). Y = callee-saved. Software convention only, no hardware. |
| U6 0xFE prefix | Not used. BRK stays at 0xFE. Reserved for a later prefix only if microcode state allows. |
| U4 NMI wakes HLT | Implemented (already). |
| U5 x/y labels | Rejected by assembler (reserved names). |

## Still open (not decidable from the software side)

- Q10 resolved: tWR hold step after every write (2026-12-03).
- Q13 resolved: bus source enables are not half-clock gated (2026-12-03).
- Hardware margins (241/250 ns, 249 ns at 150 pF) and the bench sweep are accepted as is by the owner: the design is at its practical limit; 3.125 MHz stays the fallback clock.
- DL-007: not registered in decision-log.md. Decision log belongs to the user; not edited here.
- Name: "Isaac Newtoast" (owner final decision 2026-12-03).
- IRQ_ACK 0x0F: not yet in DL-002 table.
- Official checker: not available.

## Round 2 review responses (2026-12-02)

- R2-S1: prose corrected (CALLP page 0x0100-0x01FF, test count, B2 step N+1 215 ns, memory map status).
- R2-S3: BRK pushes F with bit 4 = 1; dispatcher must skip ack when bit 4 is set (tested in emulator). BRK entry cost in emulator = 3 + 8 steps.
- R2-B1 (A input structure, bus-only A load via 74HC245) and R2-B2 (Z delayed-load flip-flop): recommended, NOT yet adopted. Owner/hardware decision.
- R2-S2 (IRQ ack bit per source), R2-S4 (spare-part count from netlist), R2-S5 (DL-007 expansion), R2-S6 (microcode spec): open.
- Question to owner: is the no-extra-parts rule yours? Will exhibition 1 use IRQ or polling only?

## Round 2 decisions (2026-12-02, owner: "both, go")

### R2-B1: A loads only from the bus (ADOPTED, design proposal)
- ALU result -> 74HC245 -> bus -> A. A has no direct ALU input. Same 245 used for TRA/POP A/LDI A.
- Timing: step N+1 = 241 ns (budget 250, margin +9). Half-clock bus phase (reg -> 86 -> B latch) = 108 ns (budget 125, margin +17).
- Shifts: SHL and ROL go through the adder (ADD A,A / ADC A,A), 4 steps. ROR 4 steps (carry injected by one 74HC32 OR gate, spare stock). SHR and SWAP are bus-wired 245 permutations, 3 steps.
- ISA changed: SHL, ROL, ROR steps 3 -> 4.

### R2-B2: delayed Z (ADOPTED, hardware spec)
- Z_LOAD_D flip-flop (74HC74, already counted) = Z_LOAD delayed one step. Z flip-flop takes the zero-detect output when Z_LOAD_D = 1; holds otherwise. POPF/RTI load Z from the bus.
- Z is valid at the end of fetch step 0 of the next instruction. Branch reads Z in step 2: OK.
- Interrupt entry right after an ALU op: Z lands in entry step 0, F pushed later: OK.
- Known visible issue: with the instruction-step button (DL-006), the Z LED shows the old value until the next press. Document it or stop one edge later (owner choice).

### DEC p (re-check under "existing parts first")
- Needs X and Y as up/down counters: 74HC193 x8, order has 6 (4 used by SP, 2 spare). Not enough from stock.
- Alternative: ALU decrement (SUB with carry, 2 passes of 8 bits). Busy: all 4 adders used by ALU. Costs 5 to 8 steps.
- Decision: keep DEC p OUT of rev 4. Opcode 0x57 stays reserved. Revisit only if games need reverse loops and owner accepts buying 193 x6.

### Impact
- Opcode count, encodings: unchanged at the time (71 of 256 opcodes, 18,000 of 65,536 encodings).
- Cycle counts: SHL, ROL, ROR +1 step.

## Round 2 follow-up (2026-12-02, builder resolved)

- ROR corrected to 3 steps. SHR and ROR share one wired 74HC245 (A >> 1). Bit 7 input = C AND ROR_SEL (one 74HC08 gate, spare). Bus phase 58 + 25 = 83 ns <= 125. SHL/ROL stay 4 steps (adder path).
- Z LED with the instruction-step button: DOCUMENTED, no hardware. After an ALU instruction, the Z LED shows the new value one press later. Reason: zero parts; the flag value used by the next branch is correct.
- R2-B1 is adopted as the design baseline. Hardware leads may still override before microcode freeze.
- Spare use under R2-B1 (estimate, to be replaced by netlist count): 74HC245 3 of 5 (ALU->bus, SHR/ROR, SWAP), 74HC574 2 of 5, 74HC08 1 gate, 74HC74 1 package (Z_LOAD_D + Z) of 3.
- Not modeled in the emulator: the one-step Z delay (instruction-level model; architecturally invisible because branches read Z in step 2).

## Simulation sweep findings (tests/simulate.py, 2026-12-02)

| Finding | Type | Action |
|---|---|---|
| `BIC A,r` crashed the emulator ("unhandled BIC") | emulator bug | Fixed; regression test added |
| 40 ALU_R words (logic op with c=1) decode to AND/TST/BIC/OR/XOR but are not in the ISA | spec gap | Hardware-identical aliases (carry-in unused by logic). Documented as undocumented aliases; assembler never emits them |
| Unused opcodes had no defined behaviour (emulator raised an error) | spec gap | Defined: unused opcodes run the HLT microcode. Microcode ROM generator must fill all unused opcodes with the HLT sequence. Emulator halts and records `illegal` |
| addscore example expected 260 | test data error | 0xF6 = 246, result 256 is correct (exercises carry into high byte) |
| jtab check expected the wrong end PC | harness error | Fixed |
| Decode vs ISA over all 65,536 16-bit instruction encodings | check | 0 mismatches |
| ALU vs independent reference (10 ops x 2 forms x 81 operand pairs x carry, plus ALU_RR) | check | 0 mismatches |
| Random fuzz, 300 programs | check | 0 internal errors |

Not covered by this simulation: gate-level timing, bus contention, microcode step sequencing (no microcode yet).

## Microcode spec and verification (microcode.py, 2026-12-02)

- Control word: 31 bits (BUS 4, DEST 4, ADDR 2, RD 2, WR 2, ALU 4, ALU_OP 1, COUNT 3, PCHC 2, FLAG 3, PUSH_B 1, COND 1, SEQ 2); bit 31 spare. 4 x SST39SF010A for microcode + 1 boot ROM (DL-002/DL-006: 5 flash in use).
- ROM address used: IRQ 1 + opcode 8 + step 4 = 13 of 17 bits. Unused opcodes and unused steps = HLT.
- Outputs: build/microcode_table.csv (machine-readable control table, R2-S6), build/flags_table.csv (per-instruction flag effects), build/microcode_rom0..3.bin.
- Verification: micro-step simulator in lockstep with the instruction emulator, comparing A, R0-YH, PC, SP, Z C N I, halt and clock steps after every instruction, plus full 64 KB memory at the end. 4,380 single-opcode runs (every ISA opcode x random operands/state), 200 random programs with IRQ and NMI injected, sample_loop and alu_stress. Result: 0 divergences.

### Problems found by the lockstep run (all fixed)

| Finding | Fix |
|---|---|
| Step counts shorter than the ISA: RET 6->5, RTI 8->6, PUSH p 6->4, POP p 8->5 (read and SP+ in one step, same as LD [p+]) | ISA updated |
| BRK listed as 3 steps; real sequence is 6 | ISA BRK steps=6; emulator no longer adds entry steps on top |
| Interrupt entry assumed 8 steps | 4 steps (push PCH, PCL, F; vector). Written in isaac_newtoast.isa and the emulator |
| Emulator read the stack and pointers from RAM even at 0xFF00-0xFF1F; hardware decodes every address, so those hit I/O ports | All emulator memory accesses go through one address decoder |
| Undocumented ALU_R words fell back to 3 steps | Steps are per opcode (microcode is indexed by opcode) |
| B-latch inverter: the inv control must be valid in the step that LOADS B (86 is in front of the latch), not only in the ALU step | Encoded in the microcode: ALU control is set in both steps |

### Hardware notes from the control table
- A loads from the bus only; the ALU write is gated by the operand w bit for 0x20 (CMP/TST forms).
- C for SHR/ROR is A0, taken from the A register output, not the bus.
- Flag logic is driven by the FLAG field decode (3 -> 8, one 74HC138).
- Z is computed from the bus value captured by the result latch (R2-B2).

## Owner decisions 2026-12-02 (recommended options accepted)

| Item | Decision |
|---|---|
| IRQ in exhibition 1 | Polling only (STATUS b2 VBLANK, DL-005). IRQ hardware (synchronizer, source flip-flops, IRQ_ACK decode) is NOT built for exhibition 1. The ISA, emulator and microcode keep the IRQ design. The inter-board bus pinout reserves one IRQ pin (open-collector, pull-up on the CPU side). Planned phase-2 sources: bit 0 VBLANK (video card, edge-set flip-flop), bit 1 ESP32 |
| Microcode flash | 4 x SST39SF010A for microcode (32-bit control word) + 1 boot ROM = 5 flash in use. One 74HC574 pipeline register per microcode ROM (4) |
| Instruction-start signal | ISTART = DEST decoder line IR_H (active only in fetch step 0). No ROM bit; bit 31 spare (R3-S5) |
| DEC p | Not in exhibition 1. Opcode 0x57 reserved (runs HLT). Workaround: 16-bit decrement in software (TRA/SUB/TAR/TRA/SBC/TAR). Revisit for phase 2 (74HC193 x6 extra, async load and ripple borrow need a timing check) |

Consequence: 74HC74 and decode parts for IRQ stay in spare stock for exhibition 1. WAI is usable only with NMI until the IRQ hardware exists.

## Round 3 review responses (2026-12-03)

| Item | Action | Verified by |
|---|---|---|
| R3-B1 memory/I/O timing | ADOPTED (design proposal): (1) ADDR field decoded before the pipeline register (+1 74HC574 from spares, +1 74HC139 half before it); (2) flash /CE = A15, RAM /CE = NOT A15, I/O hole gates RAM /OE and /WE; (3) LD/ST [IO:k] get an address-setup step: 3 -> 4 steps; (4) memory, write and I/O paths added to timing_b2.py | timing_b2.py: RAM read 221, flash 183, address before strobe 103/125, write data 178, I/O read 173 ns. SRAM/flash access times are speed grades, UNVERIFIED |
| R3-B2 sequencer | Spec written (SEQUENCER.md). Pipeline-aware simulator `PipeCPU` runs from the ROM images with a prefetching pipeline register (next = END ? 0 : k+1, opcode as it was at the start of the step, HALT freezes) | microcode.py pipeline lockstep: 150 random programs + 2 samples + unused-opcode halt, 0 divergences |
| R3-S1 heavy bus | 150 pF rows added: ALU 249/250, bus phase 117/125. Fallback clock 25 MHz / 8 = 3.125 MHz (74HC161, 50% duty) | timing_b2.py |
| R3-S2 bench | Stress program rewritten: self-checking, 4096 iterations, PUSH/POP, CALLP/RET, CMP->branch, store/load after address switch, I/O page path; ends at pass (0x0062) or fail (0x00F2). Plan: 50%-duty clock sources only | simulate.py: ends at pass |
| R3-S3 glitch rule | Written into SEQUENCER.md (phase qualification) | review only |
| R3-S4 flag paths | N from bus (241 ns), C through C-source select (206 ns), Z with input select (177 ns) | timing_b2.py |
| R3-S5 control word | ISTART freed (DEST=IR_H line), 31 of 32 bits, bit map and ROM pin map in SEQUENCER.md and DL-007 | microcode.py checks DEST=IR_H is exclusive to step 0 |
| R3-S6 part count | Estimate in SEQUENCER.md; netlist count still needed (owner may top up, DL-008) | open |
| R3-S7 doc drift | ROM address budget 13 bits in rules_check; test-count claims checked by doccheck | doccheck.py |
| R3-S8 DL-007 | Sequencer, bit map, ROM map, timing rule, phase rule, bus caveat added to the draft; DL-008 drafted in the same copy | review only |
| flags_table | SHL/ROL C = A7, BRK B bit, RTI note | build/flags_table.csv |

## Verification of previously unverified items (2026-12-03)

Datasheets saved in tests/datasheets/ (PDF + text):
- SN74HC157 (TI): A/B -> Y 38 ns max, G -> Y 34 ns (4.5 V, -40..85 C, 50 pF). Review figure confirmed.
- SST39SF010A (Microchip DS20005022C): -55 grade TAA 55, TCE 55, TOE 35 ns. The order is SST39SF010A-55-4C-NHE.
- CS18LV02565 (Chiplus rev 2.8), -70 grade, 0..70 C, VCC 5 V: tAA 70, tACE 70, tOE 50, tOHZ 30, tWC 70, tCW 70, tAS 0, tAW 70, tWP 50, tWR 0, tDW 30, tWHZ 35 ns.
- SN74HC245 150 pF table: ten 67, tpd 34 ns (confirmed in the saved text).

Order sheet ("12-01 수정 주문안", planned / ordered): microcode flash "마이크로코드 4 · 시스템 ROM 1" confirmed. 74HC574 27/32, 74HC245 30/35, 74HC138 7/10, 74HC139 1/4, 74HC157 9/12, 74HC74 13/16, 74HC02 1/3, 74HC273 0/4, 74HC125 1/4.

Results (timing_b2.py, all rows now from saved datasheets): every path passes, including the SRAM write checks (tAS 22/0, tAW 147/70, tCW 124/70, tWP 102/50, tDW 102/30 ns).

### New finding: SRAM address hold at the end of a write (tWR = 0)
WE is the decoded MEM_W line AND the second half of the step, so it ends at the step edge plus the gate delay. The address changes at the same edge plus the MINIMUM delay of the pipeline 574 and the address 245. TI gives only maximum delays, so this is a race. If the address moves first, the last nanoseconds of the write land at the next address.
Options (owner decision):
1. Microcode hold step: every write step is followed by a step that keeps ADDR and BUS with no WE. Zero parts; stores, pushes, CALL/CALLP/BRK and interrupt entry get +1 step per write.
2. End WE before the edge with a faster phase: CPU clock from an 8 MHz source divided by 2 (74HC74), WE = third quarter of the step. One 74HC74 half, needs an 8 MHz oscillator (not in the 12-01 order: purchase).
3. Accept the race and test it on the bench (stress program checks the stored value).
Recommended: 1 (guaranteed, no parts).

### Part check against the order (estimate, not a netlist)
| Part | Spare (ordered - planned) | New rev 4 control-unit use | Left |
|---|---|---|---|
| 74HC574 | 5 | B latch, result latch, pre-decoded ADDR = 3 | 2 (+4 74HC273 usable as pipeline registers, cleared by reset) |
| 74HC245 | 5 | X/Y bytes to data bus 4, PCL/PCH 2, F 1, SHR/ROR 1, SWAP 1, VEC 1, I/O page address 2, IMM 1 = about 13 | about -8: SHORT |
| 74HC138 | 3 | COUNT 1, FLAG 1 | 1 |
| 74HC139 | 3 | ADDR, RD/WR, PCHC/SEQ = 3 | 0 |
| 74HC157 | 3 | PCH page mux 2, Z input select 1 | 0 |
| 74HC74 | 3 | Z + Z_LOAD_D 1 | 2 |
| 74HC02 | 2 | second package for the 5-gate zero detect | 1 |
Conclusion: 74HC245 is short by about 8 (DeviceMart 400 KRW each, about 4,000 KRW for 10 with spares). 139 and 157 have no breakage spare left.

## Owner decision 2026-12-03: buy 74HC245 x10
- Reason: rev 4 control unit needs about 13 more data/address bus drivers; spare was 5 (short by about 8). +10 covers it with 2 breakage spares.
- DeviceMart 74HC245 (DIP), code 168, 400 KRW each excl. VAT (12-01 sheet): 4,000 KRW, about 4,400 KRW incl. VAT.
- New 74HC245 count: ordered 45, planned 30 + 13 = 43, spare 2 (estimate until the netlist count).
- Still open: SRAM write address-hold (tWR) fix, options 1-3 above.

## Owner decision 2026-12-03: tWR fix option 1 (microcode hold step)
- Every write step is followed by a hold step: same ADDR and BUS, no WE. Counts (SP-, PTR+) and END move to the hold step.
- Steps: ST [p] 3->4, ST [p+] 3->4, ST [IO:k] 4->5, PUSH r/A/F 3->4, PUSH p 4->6, CALL 6->8, CALLP 5->7, BRK 6->9, interrupt entry 4->7.
- Zero parts. Address and data hold = one full step (250 ns) after WE ends; tWR = 0 required.

## Finding 2026-12-03: register read select path was not in the timing model
- Register read select = pipeline RD field -> 74HC153 4:1 source mux -> 74HC138 read decode: 45 + 38 + 45 = 128 ns.
- With the half-clock rule (register 245 /OE = decoded AND second half, 74HC00 gate 23 ns), register -> 86 -> B latch = 259 ns / 250: FAIL by 9 ns. Earlier models started the bus phase at the 245 /OE and left out both the mux and the gate.
- Fix (zero parts, zero steps): data-bus source enables are NOT phase-gated. The register drives the bus for the whole step: 236 ns / 250 (245 ns at 150 pF). Write strobes, counter clocks and load clocks stay phase-qualified (R3-S3).
- Deviation: the requirements document recommends the half-clock rule for bus drivers. Accepted risk: brief two-driver overlap while the decoders settle after the edge. Bench check: watch the data bus for glitches with the logic analyzer during the stress program.
- Shift path re-checked with the BUS decode included: 173 ns / 250.
- The pointer-encoding reduction (fewer register-select sources) is deferred by the owner: fix found problems first, reduce later.

## ISA review 2026-12-03 (ISA only, owner: "do not dig into hardware")

Assembler bugs (fuzz, 20,000 random lines): `MOV X,SP` crashed with ValueError, `ORG #hi(lab),` recursed forever. Both now raise AsmError with the line number. Regression test added.

| # | ISA gap | Decision |
|---|---|---|
| 1 | Branches reach only the current 256-byte page | Assembler long branches `BEQF BNEF BCSF BCCF BMIF BPLF BRAF`: inverted short branch over JMPF, 8 bytes, clobbers X. No hardware |
| 2 | No absolute jump that keeps X | 4-byte LJMP/LCALL (two 16-bit instruction units) REJECTED permanently (owner 2026-12-03): no variable-length instructions or instructions longer than 2 bytes, ever; it would roughly double the control circuit. 2-byte page-latch jump stays reserved at 0x1C-0x1D |
| 3 | No INC/DEC/CMP on R0-R3 (ALU input fixed to A) | Macros `INCR r` / `DECR r` = TRA, ADD/SUB A,#1, TAR (3 instructions, clobbers A, sets Z N C). No ISA change |
| 4 | No pointer + offset (table indexing) | Macro `ADDP X|Y` = p += A (unsigned), 5 instructions, clobbers A. No ISA change |
| 5 | SP cannot be read | Deferred (not needed by the exhibition games) |

Programming rules that follow from the ISA:
- X is the scratch register of JMPF, BxxF and ADDP X. Keep long-lived pointers in Y (Y is callee-saved).
- Keep hot loops inside one 256-byte page; the assembler rejects page-crossing short branches.

## ISA analysis before freeze (review 2026-12-03): actions

| Item | Action |
|---|---|
| F1 A writes set Z and N | ADOPTED. TRA, LDI A, LD A,[p]/[p+]/[IO:k], POP A set Z N (C unchanged); emulator + microcode (FLAG=NZ, existing field value, no hardware). Test: XL-counter copy loop terminates; LDI r stays flag-neutral |
| Freeze notes 1-10 | Written into the isaac_newtoast.isa header (status: rev 4 freeze candidate, owner sign-off pending). Stale header text removed |
| Assembler | Aliases BHS/BLO (+BHSF/BLOF), macro LDP p,#addr16, directive ALIGN n, warnings to stderr: WAI (no wake source, DL-008) and a flag lint (conditional branch with no flag-setting instruction in the same straight-line block). No warnings on the existing examples |
| Reserved opcodes | 0x17 BVS/BVC, 0x1C-0x1D far jump via page latch, 0x1E MOV p,SP, 0x57 DEC p (listed in the header) |
| Section 7 STATUS b7 = VBUSY | NOT applied: port map is the owner's call (DL-004 proposes b4). With F1, b7 would make the wait loop `LD A,[IO:STATUS]; BMI wait` |

## Owner decision 2026-12-03: STATUS b7 = BUSY
- STATUS (+0x07) b7 = BUSY = TXBUSY OR VBUSY. b0 TXBUSY and b4 VBUSY stay readable on their own.
- Reason: a video-port write must wait for BOTH the discrete card (VBUSY) and the ESP32 latch that snoops the write (TXBUSY, DL-002/DL-004), so the useful single bit is the OR. With F1 the wait loop is `LD A,[IO:STATUS]` / `BMI wait`: 2 instructions, 7 steps per poll (was LD/AND/BNE, 11 steps).
- Hardware: one OR gate from the spare 74HC32 (no purchase). Example 6.1 vwait updated.

## Name and ISA review (2026-12-03)
- Final name: Isaac Newtoast (owner). Folder, files and module renamed (isaac_newtoast.*).
- BRK #k: the BRK operand is a software service code (0-255), readable by the handler at (stacked return address - 1). Bare "BRK" = BRK #0. Encoding space unchanged (the operand bits were "-" before).

Open ISA findings (owner decision):
| # | Finding | Evidence | Proposal |
|---|---|---|---|
| A | CALLP cannot reach programs loaded into RAM (games run from RAM, DL-002); call page 0x01 is ROM | RAM call via X: 22 cycles incl. HLT/RET and clobbers X; CALLP: 15 | Move the call page to 0x80 (first RAM page) for hot helpers (vwait, putc, rand); monitor services via BRK #k. Constant change only |
| B | Pointer post-increment runs from RAM into the I/O window | ST [X+] at 0xFEFF leaves X = 0xFF00; the next store writes port 0 | Convention: no buffer may end at 0xFEFF (stack top lives there anyway); assembler/monitor note |
| C | ALU_RR (0x30-0x37) duplicates TRA + ALU A,r for 2 steps saved, costs 8 opcodes and the b5-b3 read path; CMP r,r destroys A | measured: ALU_RR 5 steps vs TRA+ALU 7 | Reduction candidate, deferred by owner ("reduce later") |
| D | No unsigned > / <= branch (needs Z and C) | two branches today | Macros BHI/BLS (no ISA change) |

## Owner decision 2026-12-03: findings A, B, D applied
- A: CALLP page 0x01 -> 0x80 (RAM 0x8000-0x80FF). Games loaded into RAM can CALLP their hot helpers. ROM monitor services move to BRK #k. Hardware: the constant high byte driven onto the PC-high path changes from 0x01 to 0x80 (rewire the tied inputs, no part change). Consequences: the IRQ dispatcher (phase 2) lives in RAM and the monitor must install it before EI; programs must not store into 0x8000-0x80FF (found at once: alu_stress used 0x8000 as its scratch byte and overwrote its own CALLP target; moved to 0x8100).
- B: header note 11: pointer post-increment runs into the I/O window past 0xFEFF; no buffer may end at 0xFEFF.
- D: assembler macros BHI (A > x, unsigned, = BEQ skip / BCS t) and BLS (A <= x, = BEQ t / BCC t), in-page targets.

## Owner rule 2026-12-03: fixed length only
- Every instruction is exactly 16 bits (2 bytes: opcode + operand). The data word is 8 bits. No variable-length instructions, prefixes or extension bytes, in any phase (owner: the circuit would roughly double). Range and addressing gaps are solved with macros, reserved 2-byte opcodes or conventions.

## ISA probe 2026-12-03 (programming-model edge cases)
Checked in the emulator: POPF restores I (intended), INC p carries 0x80FF -> 0x8100 and leaves flags, PUSH X / POP Y moves 16 bits, 16-bit borrow chain, LD [X] inside 0xFF00-0xFF1F reads a port (memory-mapped, intended), CMP r,r leaves r1 in A (documented).
- Finding: JMP p / CALL p / RET to an odd address were not defined; the machine then fetches misaligned pairs and runs garbage. Decision: undefined by the ISA (header note 12), no hardware change (PC bit 0 is needed for the two-byte fetch, so it cannot be tied to 0). Emulator debug aid: CPU.odd_fetch records the first odd fetch; execution is unchanged so the microcode lockstep still holds.

## Cross-check findings 2026-12-03 (owner: hardware items accepted, fix the rest)
- CLI: `isaac_newtoast.py run FILE.asm --max-steps N` (alu_stress needs about 160,000 instructions; default stays 100,000).
- ROM address bits: S7 row updated to 13 of 17; doccheck now checks every "N of 17" claim against rules_check.
- rules_check WARN "LDI r uses opcode bits 8-10": accepted. LDI r takes 8 opcodes (0x08-0x0F) so the 8-bit immediate fits; 185 opcodes stay free.
- 136 ALU_R words outside the documented set (40 hardware-identical aliases): reserved by header note 5; the assembler never emits them.
- TBD text in decision-log-with-dl007.md: historical entries are kept as written; a status note at the top lists what is resolved.

## Assembler upgrade 2026-12-03 (no ISA change)
Expression evaluator (precedence, parentheses, characters, $), DB strings, DW, DS, EQU with labels, INCLUDE, user MACRO/ENDM with parameters and \@, local labels (.name -> global.name), clearer reserved-name error, `asm --steps` listing. Reference: ASSEMBLER.md. Existing programs assemble to identical bytes (examples listing unchanged). Tests 56.

## Standard library 2026-12-03 (no ISA change)
lib/stdlib.asm in call page 0x80: sl_init, vwait, gotoxy, putc, puts, puthex, mul8, rand (172 bytes). Fast page 0xF0-0xFF reserved for it. Tests: text positions, mul8 incl. 255*255, rand full period 255; emulator vs microcode lockstep OK. Reference: ASSEMBLER.md.

## Disassembler and debugger 2026-12-03 (no ISA change)
tools/disasm.py: byte-exact round trip for all 65,536 words (new loop stage `disasm`); scriptable debugger with breakpoints, write watch, step, registers, memory, disassembly. Tests 60.

## DOOM8 demo 2026-12-03 (no ISA change)
games/doom8: first-person grid shooter. 32 rays cast through a 16x16 map in RAM every frame (precomputed ray-cell templates per facing, 3 KB), 64x16 character view, HUD, imps, shooting, exit. Emulator run of a planned 37-frame route reaches the exit; 89,366 steps per frame (44.8 fps CPU-bound at 4 MHz), 2,166 port writes per frame (13.9 fps if the video card takes 30,000 writes/s, assumption). First 60,000 instructions match the microcode model. Assembler bugs found while writing it and fixed: "expr + 0" crashed (eager division), ORG could not use labels defined above.

## DOOM8 v2 2026-12-03 (no ISA change)
Doom-style rewrite after the owner asked for real Doom behaviour: frame buffer + dirty-check blit, imps as billboard sprites (4 sizes, per-column depth test against the walls, drawn far to near), Doom imp states (walk A/B, attack raise/throw fireball 3-10 dmg, pain, death 2 frames, corpse; chase), pistol with idle / muzzle flash / recoil frames and walking bob, hitscan on the centre columns (1-2 dmg, imp 3 HP; Doom 5-15 vs 60 HP, scaled), Doom status bar (AMMO, HEALTH, ARMS, face with look/ouch/grin/dead, ARMOR, KILLS). Bot run: all 4 imps killed, exit reached in 107 frames, 112,283 steps/frame (35.6 fps CPU-bound at 4 MHz), 1,153 port writes/frame (26 fps at an assumed 30,000 writes/s). First 60,000 instructions match the microcode model.

## DOOM8 v3 2026-12-03 (no ISA change)
games/doom8v3: textured, free-movement Doom-style shooter built only from the frozen ISA (no new instruction, no microcode change, no assembler change).
- Renderer: 8.8 fixed-point position, 64 facing angles, DDA ray cast of 32 columns with per-angle-per-column tables (ray dir, delta dist; 8 KB), quarter-square multiply tables (call-page routine `qmul`), camera-plane perpendicular distance (no fisheye), wall glyph chosen by texture / texture-u / row parity / distance shade (x-side and y-side shades differ).
- Art: every tile is a 1 bpp 8x8 glyph generated by gen_v3.py (walls, floor/ceiling dither, imp 8 states at 3 scales, fireball, pistol and shotgun, Doomguy faces with 3 blood levels, big digits, items, doors). 256-glyph font RAM: region A (glyphs 1-48) = per-level wall set, overwritten by the text set on intermission / death screens; region B = common game tiles.
- Gameplay: imp state machine with sight check, greedy chase, real fireball projectiles, shotgun (7 pellets) + pistol, weapon switch, pickups, doors, blue keycard + locked door, 2 maps, intermission (KILLS, ITEMS, TIME), death screen.
- ASSUMED video/tone model (DL-006 not final; documented at the top of doom8v3.asm and in dev_v3.py): VCTRL b3 = 1 selects font RAM; VADDR_H:VADDR_L = glyph*8 + row, VDATA writes one 8-pixel row, bit 7 = leftmost pixel, no auto-increment; text VRAM 64 x 19; monochrome glyphs (colour in the PC renderer is a display tint by glyph class only); JOY b5 = strafe modifier / use, b6 = weapon switch; TONE port 0x0C = period byte (0 = silence), one write per frame. TIME on the intermission screen assumes 10 frames per second. **Superseded 2026-12-06 by DL-029:** the game now follows the exhibition-1 contract (DL-007, DL-013, DL-020, DL-022): 20 ray columns on a 40 x 19 area of the 40 x 30 screen, font at 0x8000 with auto-increment, JOY / JOY2 active low (panel 2 = strafe, use, weapon switch), TONE reload values, a 32 KB program ROM image that copies its call page to RAM (`build_v3.py`). Still no ISA change.
- Verified by games/doom8v3/run_doom8v3.py (new loop stage `doom8v3`): bot completes both maps, DDA columns match the Python reference, microcode lockstep. Since DL-032 (2026-12-07) the game switches the tone on with SOUND b1 only in frames with a sound event. Since 2026-12-07 (DL-029 owner review) doors and the exit switch also work by walking into them, and the game restarts at E1M1 after the death screen and the last map instead of HLT. Since DL-029 against the contract model `dev_v3.py` (card timing, random RAM and VRAM at power-on).

## NTF Fortran compiler 2026-12-03 (no ISA change)
Owner decision: programs are written in Fortran with pointer and port extensions instead of hand assembly. `compiler/ntf.py` compiles a Fortran 90-style subset (INTEGER*1, BYTE, INTEGER*2, LOGICAL; arrays, DO/IF/SELECT, subprograms with by-reference arguments, COMMON/MODULE, Cray pointers, PEEK/POKE, INP/OUTP and PORT variables, FAST/AT placement, inline ASM, PRINT) to assembly for the existing assembler; runtime in `lib/ntf_rt.asm`. Reference: FORTRAN.md.
- ISA, microcode, CPU semantics and the assembler are unchanged; no new instruction. The compiler only uses documented behaviour (F1 flags, in-page branches, `BxxF` long-branch macros, CALLP page 0x80 for the stdlib, fast page for hot scalars).
- Branches: emitted symbolic, "crosses page" assembler errors turn that branch into the long form and the program is assembled again (a long branch that would straddle a page is moved with `ALIGN 256`). The compiler keeps X dead across every branch because the long form clobbers X.
- Verified by loop stage `ntf` (`tests/ntf_check.py`): 50 programs in `tests/ntf` + `examples` (54 after the DL-011 additions), 600 random integer expressions and 450 random comparisons against a Python model, `examples/snake.f90` against `tests/game_sim.asm` (same VRAM/port writes), microcode lockstep on 11 compiled programs.
- DL-011 usage (2026-12-03, no ISA change): the code generator emits `ALU A,[X]` for 8-bit memory operands, `LD r,[IO:k]` for fast-page/PORT operands, 16-bit fast loads and fast pointers, and `ST r,[X]` / `ST r,[X+]` for stores whose address code leaves R1/R3 alone; `v = v +/- constant` on a fast `INTEGER*2` is LD/ADD/ST per byte. `ALU A,[p+]`, `ST r,[p+]`, TFA and TAF are not emitted (no use in generated code). Measured effect: see compiler/REPORT.md section 8. `tests/ntf/60-63_dl011_*.f90` check that each pattern is emitted (`ASM:` / `NOASM:` header lines in `tests/ntf_check.py`) and that results are unchanged.
- ISA proposals A (ALU A,[X]/[Y]), B (INC/DEC r), C (ALU A,[IO:k]), D (CALLP page latch) were only measured on compiled code (`tools/profile_ntf.py`, numbers in compiler/REPORT.md); none is implemented.

## Register shifts and ISA change policy 2026-12-03 (DL-010)
Owner decision: the ISA may change after the freeze; each change gets a review, a new revision number and a decision-log entry, and an incompatible change lists every program and tool it affects (replaces "after freeze: reserved opcodes / bits only").
- New: SHR r 0x3D, ROR r 0x3E, SWAP r 0x3F (format SHF_R, operand `---- -rrr`, register field direct to the read decoder). A <- op(r), r unchanged, A destroyed, flags as the A form computed on r (C = old r0). 4 steps: A <- r (flags kept), then the existing A-form step.
- SHL r / ROL r are assembler aliases of ADD r,r / ADC r,r (ALU_RR, 5 steps, C = old r7). No opcode.
- No hardware change: the step-2 register read (BUS=REG, RD=OPLO) is the TRA path; no new control signal; microcode ROM rows for 0x3D-0x3F already exist (they held HLT). Added to rev 4 before sign-off; rev 4 programs are unaffected (they never used 0x3D-0x3F).
- Rejected: register field in the operand of the existing 0x38-0x3C opcodes (the microcode ROM does not see the operand, and operand 0 = R0 would change every existing SHL); in-place r <- op(r) forms (one more step, and five forms need eight opcodes outside the shift group).
- Verified: unit test test_register_shifts_dl010, microcode lockstep and pipeline check, decode vs ISA over all encodings, disassembler round trip (tools/loop.sh).

## Zero-cost instructions from existing control signals 2026-12-03 (DL-011)
Owner decision: add the instructions that need only new microcode ROM rows (no new control signal, no new field, no hardware change). Added to rev 4 before sign-off.
- 0x22 ALU A,[X]/[Y] and 0x23 ALU A,[X+]/[Y+]: operand-direct like 0x20 (b7-b6 ss, b5 inv, b4 cuse, b3 inhibit A write, b2-b1 = 0, b0 = pointer). 5 steps: address setup (ADDR = p, no bus source), B <- [p] (0x23 counts in that step), A <- result. The setup step was added on 2026-12-03 (DL-011 amended): the 4-step read went RAM -> 74HC86 -> B latch right after the address change, 246/250 ns (fails at 150 pF); with the setup step the read step is 236/250 ns (tests/timing_b2.py). Flags as ALU A,r. Mnemonics ADD ADC SUB SBC CMP AND TST BIC OR XOR (20 ISA lines). Realises proposal A above.
- 0x44 TFA (A <- F; Z, N from the value, C kept) and 0x45 TAF (F <- A; Z C N and I all loaded, so TAF can set or clear I). 3 steps each.
- 0x58 ST r,[p] and 0x59 ST r,[p+]: r in operand b5-b3, b0 = pointer. 4 steps (write + hold). Flags unchanged. ST XL,[X+] stores XL before the increment. The pointer address (ADDR field) and the register read select (RD field) are independent fields.
- 0x68-0x6F LD r,[IO:k]: r in opcode b2-b0, operand = k. 4 steps (address setup + read). Flags unchanged.
- Rejected: INC/DEC r (the ALU always takes A), DEC p and [p-] (no down-count on the pointers), LD p,SP (no SP bus source), conditional far jump / RET (COND gates PCL only), ST #imm,[p] (operand b0 conflict), ST r,[IO:k] (no register field left).
- Verified: unit tests test_dl011_*, microcode lockstep and pipeline check from ROM images, decode vs ISA, disassembler round trip (tools/loop.sh). See claude/decision-log.md DL-011.

## I/O-page instructions 2026-12-03 (DL-012)
Owner delegated the choice; recommended option adopted. New microcode ROM rows only, no new control signal, no hardware change. Added to rev 4 before sign-off. `[IO:k]` = address 0xFF00 | k (ports for k < 0x20, fast RAM for k >= 0x20); every access has the R3-B1 address-setup step first.
- 0x70-0x77 `ADD ADC SUB SBC AND OR XOR CMP A,[IO:k]`: function from the opcode (order of ALU A,#imm 0x28-0x2F), operand = k. 5 steps. Flags as ALU A,#imm; CMP keeps A.
- 0x46 `ST F,[IO:k]` (ISA line STF): [IO:k] <- flags byte (Z b0 C b1 N b2 I b3, b4-b7 = 0), flags unchanged, 5 steps. 0x47 `LD F,[IO:k]` (ISA line LDF): F <- [IO:k], loads Z C N and I like POPF, 4 steps.
- Rejected: JPP [IO:k] (niche), ST r,[IO:k] and ST #imm,[IO:k] (the operand is k, no field left), INC [IO:k] (the ALU always takes A), 16-bit pointer load from [IO:k] (no k+1 path).
- Verified: unit tests test_dl012_*, microcode lockstep and pipeline check from ROM images, decode vs ISA, disassembler round trip (tools/loop.sh). See claude/decision-log.md DL-012.

## Pointer register loads and I/O value test 2026-12-03 (DL-014, accepted by the owner 2026-12-04)
New microcode ROM rows only (no new control signal, field or part).
- 0x78-0x7F LD r,[p] and 0x80-0x87 LD r,[p+]: r in opcode b2-b0 (register write select WR=OPC, as LD r,[IO:k]); pointer in operand b0. 4 steps: address setup (ADDR = p), then r <- [p] (0x80-0x87 count p in the read step). Flags and A unchanged. `LD XL,[X+]`, `LD XH,[X+]`, `LD YL,[Y+]`, `LD YH,[Y+]` are rejected by the assembler (the pointer byte would load and count on the same edge). The register cannot sit in operand b5-b3 as for ST r,[p], because WR has no operand-middle select.
- 0x48 TSTV [IO:k]: Z and N from the byte read, A, C and I unchanged, nothing written (FLAG=NZ with no bus destination, as CMP). 4 steps: address setup, then read.
- Timing (tests/timing_b2.py, address set up one step earlier): RAM -> R0-R3 211/250 ns, RAM -> XL..YH 224 (SN74HC161 data setup 38 ns), flash table -> XL..YH 209, fast RAM -> flags 211, port -> flags 173. Existing POP p into XL/YL: 234 (243 at 150 pF).
- Decided by the owner 2026-12-03 (option a): LD A,[p] / [p+] (0x50/0x51) get an address-setup step, 3 -> 4 steps; the old 3-step read of a port through a pointer was 294/250 ns, now 173 (RAM 211). See DL-014 in claude/decision-log.md.

## Port writes only from [IO:k] stores 2026-12-04 (DL-015, owner option w2)
- Port write strobes are qualified with the pre-decoded ADDR=IO enable (45/125 ns, tests/timing_b2.py required row). Pointer stores (0x52, 0x53, 0x58, 0x59) and SP pushes into 0xFF00-0xFF1F no longer strobe a port and have no effect; the hole-decode glitch during their address change cannot strobe a port either. Freeze note 11. No step, encoding or ROM change. See DL-015 in claude/decision-log.md.

## Ports only through [IO:k], port select from IRL 2026-12-04 (DL-016)
- Port selects and the RAM gating use PORT = ADDR=IO AND k < 0x20 (pre-decoded /ADDR_IO and IRL b7-b5; one 74HC02 level, 68/125 ns) instead of an address-bus I/O-hole decode (A15-A5, never designed; modelled at 3 gate levels). Port read 138: A-C = IRL b2-b0, G1 = PORT, /G2A = /MEMRD. Port write 138: /G2A = /MEMW, /G2B = second-half phase. RAM /OE = /MEMRD OR PORT; RAM /WE gated with NOT PORT.
- ISA: only [IO:k] instructions reach a port, reads and writes. Pointer, stack and fetch accesses to 0xFF00-0xFF1F read and write RAM (freeze note 11). Replaces the DL-015 "no effect" wording and the DL-014 "pointer reads read the port" rule.
- Steps: LD A,[p] / [p+], LD r,[p] / [p+], LD A,[IO:k], LD r,[IO:k], LD F,[IO:k], TSTV 4 -> 3; ST [IO:k], ST F,[IO:k] 5 -> 4. ALU A,[p] and ALU A,[IO:k] keep their setup step (B latch path). doom8 -7.06 %, doom8v3 -7.33 %, NTF snake -6.54 % clock steps.
- Timing (tests/timing_b2.py, required rows): port -> A 212/250, port -> flags 212, port -> XL..YH 225, port -> 86 -> B 237 (246 at 150 pF); RAM -> A / R0-R3 221, RAM -> XL..YH 234 (243 at 150 pF), flash -> XL..YH 196; read-enable paths 209-224; PORT before the strobe 68/125, /MEMW 90/125. See DL-016 in claude/decision-log.md.
