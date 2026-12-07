#!/usr/bin/env python3
"""Timing check, rev 4 (R2-B1, R2-B2, R3-B1, R3-S1, R3-S4, DL-011, DL-014, DL-016, DL-017, DL-018, DL-019,
DL-020, DL-022).

Delays: TI SN74HC family, VCC 4.5 V, -40..85 C MAX column, CL 50 pF unless a
row says otherwise. Datasheet text in tests/datasheets/. Rows marked
UNVERIFIED come from a speed grade or a review, not from a saved datasheet.
Phase rule (rev 4, 2026-12-03): data-bus source enables (BUS decode, register
read select) are NOT phase-gated; they drive for the whole step. Write strobes
(WE, port strobes), counter clocks and register load clocks ARE qualified
with the second half of the step.
DL-018 (2026-12-05): rows follow the CPU board netlist (hardware/cpu.py) where it differs from the earlier
block-level model: C flag through COUT AND + 74HC151, flags after DEST=F through the result latch, RAM /CE tied
low with A15 in the /OE and /WE gates, X/Y address enables one OR gate after the pipeline, pre-decoded pipeline
bits forced by END_EFF, step-1 next-step logic as built.
DL-022 (2026-12-06, video card, hardware/video.py): pixel-rate paths (12.5 MHz pixel clock) are required at the
TA = 25 C MAX column (accepted by the owner 2026-12-07, DL-022: the bench check decides); their -40..85 C figures are printed and fail. Cell-rate and
CPU-side video paths use -40..85 C like every other row.
Exit 1 if a required path fails.
"""
import json
import os
import sys

BUDGET = 250       # one microstep at 4 MHz
HALF = 125         # second half of the step

# ---------------------------------------------------------------- ALU
# Register read select (found 2026-12-03): pipeline RD field -> 4:1 source mux -> read decoder.
REG_SELECT = [("574 CLK->Q (pipeline RD field)", 45, "sn74hc574"), ("153 select->Y (RD source mux)", 38, "sn74hc153"),
              ("138 A->Y (register read decode)", 45, "sn74hc138")]
# Fix: data-bus source enables are NOT phase-gated; the register drives the bus for the whole step.
REG_TO_B = REG_SELECT + [("245 OE->bus (ten)", 58, "sn74hc245"), ("86 invert B", 25, "sn74hc86"),
                         ("574 setup (B latch)", 25, "sn74hc574")]
# Rejected: half-clock gating of the register 245 OE (decoded AND 2nd half, 74HC00 gate).
REG_TO_B_GATED = REG_SELECT + [("74HC00 phase gate", 23, "sn74hc00"), ("245 OE->bus (ten)", 58, "sn74hc245"),
                               ("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
ALU_TO_A_BUS = [("574 CLK->Q (B latch)", 45, "sn74hc574"), ("283 An/Bn->COUT (low)", 49, "cd74hc283"),
                ("283 CIN->S3 (high)", 58, "cd74hc283"), ("153 select->Y (worst)", 38, "sn74hc153"),
                ("245 A->B tpd (ALU->bus)", 26, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]
SHIFT_BUS = [("574 CLK->Q (pipeline BUS field)", 45, "sn74hc574"), ("138 A->Y (BUS decode)", 45, "sn74hc138"),
             ("245 OE->bus (ten)", 58, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]

# ---------------------------------------------------------------- flags (R3-S4)
# N is taken from bus bit 7, so it is the ALU->bus path, with setup into the 74
N_FROM_BUS = ALU_TO_A_BUS[:-1] + [("74HC74 setup (N)", 25, "sn74hc74")]
# DL-018 netlist: logic ops clear C (COUT AND add-select), then the 74HC151 C-source select (SEC 1, carry, A0,
# CLC 0; after DEST=F the result latch, delayed one step), straight into the 74 D input.
C_PATH = [("574 CLK->Q (B latch)", 45, "sn74hc574"), ("283 An/Bn->COUT (low)", 49, "cd74hc283"),
          ("283 CIN->COUT (high)", 49, "cd74hc283"), ("74HC08 AND (COUT AND add-select)", 25, "sn74hc08"),
          ("151 D->Y (C-source select)", 49, "sn74hc151"), ("74HC74 setup (C)", 25, "sn74hc74")]
Z_NEXT = [("574 CLK->Q (result latch)", 45, "sn74hc574"), ("74HC02 NOR2", 23, "sn74hc02"),
          ("74HC00 NAND2", 23, "sn74hc00"), ("74HC02 NOR2", 23, "sn74hc02"),
          ("157 Z input select A/B->Y", 38, "sn74hc157"),
          ("74HC74 setup (Z)", 25, "sn74hc74")]

# ---------------------------------------------------------------- memory (R3-B1, fixes 1+2)
# Fix 1: ADDR field decoded BEFORE the pipeline register -> address-source enables come from a 574.
# Fix 2: flash /CE = A15; RAM /CE = NOT A15 (one gate); the port qualifier gates RAM /OE and /WE, not /CE.
# DL-016: the port qualifier is PORT = ADDR=IO AND k < 0x20, from the pre-decoded address-source enable and IRL
# (the instruction's low byte, static since the fetch); no address-bus I/O-hole decode.
ADDR_VALID = [("574 CLK->Q (pre-decoded ADDR enables)", 45, "sn74hc574"),
              ("245 OE->address bus (ten)", 58, "sn74hc245")]
# DL-018 netlist: RAM /CE is tied low; RAM /OE = NAND3(MEMRD, NOT PORT, A15). After an address-source change
# the A15 term is the late one: address valid + NAND3 + tOE (177) is later than address valid + tAA (173).
RAM_READ = ADDR_VALID + [("74HC10 NAND3 (A15) -> RAM /OE (RAM /CE tied low, DL-018)", 24, "sn74hc10"),
                         ("CS18LV02565-70 tOE (OE valid -> data)", 50, "cs18lv02565"),
                         ("574 setup (destination)", 25, "sn74hc574")]
RAM_READ_TAA = ADDR_VALID + [("CS18LV02565-70 tAA (address -> data)", 70, "cs18lv02565"),
                             ("574 setup (destination)", 25, "sn74hc574")]
FLASH_READ = ADDR_VALID + [("SST39SF010A-55 TAA", 55, "sst39sf010a"),
                           ("574 setup (destination)", 25, "sn74hc574")]
# DL-016 port qualifier: the 574 holding the pre-decoded ADDR enables gives /ADDR_IO (active low, it also drives
# the IO address 245's /OE). The static term "k >= 0x20" (IRL b7-b5 not all zero; split by IRL b3 for the two port
# 138s) is settled since the fetch, so the only timed level is one 74HC02 NOR2 -> PORT (active high).
PORT_QUAL = [("574 CLK->Q (pre-decoded /ADDR_IO)", 45, "sn74hc574"),
             ("74HC02 NOR2 (/ADDR_IO, static k >= 0x20) -> PORT", 23, "sn74hc02")]
# Port read, no setup step (DL-016): port read 138 has A-C = IRL b2-b0 (static), G1 = PORT (68 ns),
# /G2A = /MEMRD from the BUS decode (90 ns, the later one), /G2B = static IRL b3 split.
IO_READ = [("574 CLK->Q (pipeline BUS field)", 45, "sn74hc574"), ("138 A->Y (BUS decode, /MEMRD)", 45, "sn74hc138"),
           ("138 enable->Y (port read select)", 39, "sn74hc138"),
           ("device 245 OE->bus (ten)", 58, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]
# ---------------------------------------------------------------- DL-011 ALU A,[p] (amended 2026-12-03)
# First instruction that reads memory into the B latch, which loads through the 74HC86.
# 4-step form (read step right after the address-source change): NOT USED, shown for the record.
ALU_MEM_4STEP = RAM_READ[:-1] + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
ALU_MEM_4STEP_150 = ([ADDR_VALID[0], ("245 OE->address bus (ten) @150 pF", 67, "sn74hc245")]
                     + ALU_MEM_4STEP[2:])
# 5-step form (used): ADDR=PTR in a setup step, so address and RAM /CE (tACE) settle a full step before the
# read step. In the read step only BUS=MEM -> RAM /OE -> tOE counts.
# /OE gating (DL-018 netlist): RAM /OE = NAND3(MEMRD, NOT PORT, A15), MEMRD = NOT /MEMRD (74HC04).
# PORT settles at 68 ns and NOT PORT at 92 ns, before MEMRD (114 ns).
ALU_MEM_5STEP = [("574 CLK->Q (pipeline BUS field)", 45, "sn74hc574"),
                 ("138 A->Y (BUS decode, /MEMRD)", 45, "sn74hc138"),
                 ("74HC04 /MEMRD -> MEMRD", 24, "sn74hc04"),
                 ("74HC10 NAND3 -> RAM /OE", 24, "sn74hc10"),
                 ("CS18LV02565-70 tOE (OE valid -> data)", 50, "cs18lv02565"),
                 ("86 invert B", 25, "sn74hc86"),
                 ("574 setup (B latch)", 25, "sn74hc574")]
# DL-012 ALU A,[IO:k] on a port (k < 0x20): port -> 86 -> B latch (5-step form keeps its setup step).
PORT_ALU_5STEP = IO_READ[:-1] + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
# ---------------------------------------------------------------- DL-014: LD r,[p] / [p+], TSTV [IO:k]
# DL-016 removed their setup steps: the read step sees both the address path (RAM_READ, tACE) and the read-enable
# path (/MEMRD -> RAM /OE -> tOE, same /OE model as above). Both are required rows; the *_SET_UP lists below are
# the read-enable path (names kept from DL-014).
# Destination: register file 574 (R0-R3) or, for XL..YH, the pointer counter's parallel load
# (SN74HC161 tsu A-D before CLK 38 ns at 4.5 V, -40..85 C; /LOAD tsu 34 ns is on the decode path, not the data path).
MEM_TO_REG_SET_UP = ALU_MEM_5STEP[:5] + [("574 setup (register R0-R3)", 25, "sn74hc574")]
MEM_TO_PTR_SET_UP = ALU_MEM_5STEP[:5] + [("161 tsu A-D (pointer byte XL..YH, parallel load)", 38, "sn74hc161")]
MEM_TO_FLAGS_SET_UP = ALU_MEM_5STEP[:5] + [("74HC74 setup (N; Z via result latch 574 setup, same figure)", 25, "sn74hc74")]
PORT_TO_FLAGS = IO_READ[:-1] + [("74HC74 setup (N)", 25, "sn74hc74")]
# Tables in flash read through a pointer: flash /OE = /MEMRD directly (DL-018 netlist; no gate).
FLASH_TO_REG_SET_UP = ALU_MEM_5STEP[:2] + [("SST39SF010A-55 TOE (OE valid -> data)", 35, "sst39sf010a"),
                                           MEM_TO_PTR_SET_UP[-1]]
# Existing paths into the pointer counters (found with the 161 datasheet, 2026-12-03):
# POP p (0x67) reads the low byte right after the address source switches to SP (no setup step).
POP_P_TO_PTR = RAM_READ[:-1] + [MEM_TO_PTR_SET_UP[-1]]
POP_P_TO_PTR_150 = [ADDR_VALID[0], ("245 OE->address bus (ten) @150 pF", 67, "sn74hc245")] + POP_P_TO_PTR[2:]
# LD XL..YH,[IO:k] (0x6C-0x6F) from a port (DL-016: no setup step, port select from IRL).
PORT_TO_PTR = IO_READ[:-1] + [MEM_TO_PTR_SET_UP[-1]]
# DL-016 address paths (no setup step): the read starts with the address-source change.
MEM_TO_REG = RAM_READ[:-1] + [("574 setup (register R0-R3 / A)", 25, "sn74hc574")]
MEM_TO_FLAGS = RAM_READ[:-1] + [("74HC74 setup (N; Z via result latch 574 setup, same figure)", 25, "sn74hc74")]
FLASH_TO_PTR = FLASH_READ[:-1] + [MEM_TO_PTR_SET_UP[-1]]
# Port write select vs the 2nd-half write strobe (R3-S3: a phase-qualified strobe needs its decoded select settled
# before the phase starts, i.e. by HALF = 125 ns).
# [IO:k] stores, no setup step (DL-016): port write 138 with A-C = IRL b2-b0 (static), G1 = PORT (PORT_QUAL, 68 ns),
# /G2A = /MEMW from the DEST decode, /G2B = second-half phase (the strobe itself). Every input except the phase must
# be settled before the phase starts at 125 ns; /MEMW is the later one. RAM /WE is gated with NOT PORT (68 ns).
# Pointer and SP stores never strobe a port (PORT needs ADDR=IO), so the address change cannot glitch a strobe.
IO_WRITE_SELECT = [("574 CLK->Q (pipeline: pre-decoded /DEST3)", 45, "sn74hc574"),
                   ("139 G->Y (DEST 8-11 decode, /MEMW; DL-018)", 44, "sn74hc139")]
WRITE_DATA = [("574 CLK->Q (pipeline)", 45, "sn74hc574"), ("138 BUS decode A->Y", 45, "sn74hc138"),
              ("245 OE->bus (A drives data)", 58, "sn74hc245"),
              ("CS18LV02565-70 tDW data to end of write", 30, "cs18lv02565")]

# ---------------------------------------------------------------- SRAM write (CS18LV02565-70 datasheet rev 2.8)
# WE = MEM_W decoded line AND second half of the step: starts at 125 (+ gate), ends at the step edge (+ gate).
WE_GATE = 23          # 74HC00 tpd max, used for the WE qualification gate
ADDR_AT = 45 + 58     # address valid (pre-decoded ADDR enable)
CE_AT = 0             # RAM /CE tied low (DL-018)
DATA_AT = 45 + 45 + 58
SRAM_WRITE = [  # (name, available ns, required ns)
    ("tAS address setup before WE start", HALF + 0 - ADDR_AT, 0),
    ("tAW address valid to end of write", BUDGET - ADDR_AT, 70),
    ("tCW chip select to end of write (/CE tied low)", BUDGET - CE_AT, 70),
    ("tWP write pulse width (2nd half, gate skew)", HALF - WE_GATE, 50),
    ("tDW data valid to end of write", BUDGET - DATA_AT, 30),
]

# ---------------------------------------------------------------- DL-017: step-1 decode
# In the operand fetch (step 1) the pipeline bit S1 (control bit 31) enables a 74HC138 on IR_H: A-C = IR_H b5-b3,
# G1 = S1, /G2A = IR_H b7, /G2B = IR_H b6. /Y2 = /BR1 (0x10-0x17), /Y5 = /IMM1 (0x28-0x2F). IR_H was loaded at the
# end of step 0, so it is valid 45 ns into step 1 (the G1 path, 45 + 39, is shorter).
S1_DECODE = [("574 CLK->Q (IR_H, loaded at the end of step 0)", 45, "sn74hc574"),
             ("138 A->Y (step-1 group decode)", 45, "sn74hc138")]
# B latch load enable = DEST=B OR IMM1 = NAND(/DEST_B, /IMM1); like every load clock it is qualified with the
# second half of the step, so it must settle by HALF.
S1_B_ENABLE = S1_DECODE + [("74HC00 NAND2 (/DEST_B, /IMM1) -> B load enable", 23, "sn74hc00")]
# 86 invert control in step 1: a 74HC153 half looks up SUB/SBC/CMP from IR_H b2-b0 (select = b2 b1, C0 = 0, C1 = 1,
# C2 = 0, C3 = b0), /G = /IMM1 so the output is 0 outside the decode; one 74HC86 gate merges it with the microcode
# invert (never both 1). The strobe path is the late one (select: 45 + 38 = 83 ns).
S1_INV = S1_DECODE + [("153 G->Y (invert lookup, /G = /IMM1)", 24, "sn74hc153"),
                      ("86 XOR (microcode invert, step-1 invert)", 25, "sn74hc86"),
                      ("86 invert B (control -> output)", 25, "sn74hc86"),
                      ("574 setup (B latch)", 25, "sn74hc574")]
# The operand byte in step 1: the address source stays PC (enables unchanged since step 0), the PC counter moved at
# the edge, so the address path is 161 CLK->Q + the already enabled address 245 (tpd), then RAM tAA. /CE and /OE do
# not change (the opcode and operand bytes are an even-aligned pair in one chip).
OPERAND_AT = [("161 CLK->Q (PC count at the end of step 0)", 51, "sn74hc161"),
              ("245 A->B tpd (address bus, enabled)", 26, "sn74hc245"),
              ("CS18LV02565-70 tAA (address -> data)", 70, "cs18lv02565")]
OPERAND_AT_150 = [OPERAND_AT[0], ("245 A->B tpd (address bus) @150 pF", 34, "sn74hc245"), OPERAND_AT[2]]
S1_OPERAND_TO_B = OPERAND_AT + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
S1_OPERAND_TO_B_150 = OPERAND_AT_150 + S1_OPERAND_TO_B[-2:]
S1_FLASH_OPERAND_TO_B = OPERAND_AT[:2] + [("SST39SF010A-55 TAA", 55, "sst39sf010a")] + S1_OPERAND_TO_B[-2:]
S1_OPERAND_TO_PCL = OPERAND_AT + [("161 tsu A-D (PCL parallel load)", 38, "sn74hc161")]
S1_OPERAND_TO_PCL_150 = OPERAND_AT_150 + [S1_OPERAND_TO_PCL[-1]]
# Branch taken: L1 = BR1 AND condition = NOR(/BR1, W), W = complement output of the existing condition 74HC151
# (select = IR_H b2-b0, D = flags; D7 tied low so the reserved 0x17 never loads PCL). PCL /LOAD = NOR(L0, L1),
# L0 = the existing microcode PCL load term. /LOAD overrides the PC+ count of the step (161 synchronous load).
# The select path is the late one: flags are 74HC74 outputs (44 ns) + D->W 49 = 93 ns.
# DL-018 netlist: /L1 = NAND(BR1, COND_OK) (151 Y output, BR1 = NOT /BR1), PCL /LOAD = AND(/D_PCL, /L1).
S1_BRANCH_LOAD = [("574 CLK->Q (IR_H)", 45, "sn74hc574"), ("151 A,B,C->Y (condition select)", 63, "sn74hc151"),
                  ("74HC00 NAND2 (BR1, COND_OK) -> /L1", 23, "sn74hc00"),
                  ("74HC08 AND2 (/D_PCL, /L1) -> PCL /LOAD", 25, "sn74hc08"),
                  ("161 tsu LOAD (PCL)", 34, "sn74hc161")]
S1_BRANCH_LOAD_BR1 = S1_DECODE + [("74HC04 /BR1 -> BR1", 24, "sn74hc04")] + S1_BRANCH_LOAD[2:]
# End after step 1: BR1_OK = NOR(/BR1, EX17), EX17 = NOR(NAND(b2, b1), NOT b0) excludes the reserved 0x17 (it keeps
# its HLT row); END_EFF = NOR(BR1_OK, END) (active low). The next-step logic is not designed yet: this row allows it
# ONE gate level to force the ROM step address (A3-A0) to 0, then the microcode flash and the pipeline register.
# Interrupt sampling (irq_row -> ROM A12) uses the same END_EFF and the same budget (phase 2; exhibition 1 ties
# IRQ and NMI inactive, DL-008).
# DL-018 netlist: EX17 = NOT NAND3(IR_H b2-b0) settles at 45 + 24 + 24 = 93 ns, after /BR1 (90 ns), so it is the
# later input of BR1_OK; the next-step logic is one 74HC08 level (ROM A3-A0 = counter AND /END_EFF).
EX17_AT = [("574 CLK->Q (IR_H)", 45, "sn74hc574"), ("74HC10 NAND3 (IR_H b2-b0)", 24, "sn74hc10"),
           ("74HC04 -> EX17", 24, "sn74hc04")]
S1_END = EX17_AT + [("74HC02 NOR2 (/BR1, EX17) -> BR1_OK", 23, "sn74hc02"),
                    ("74HC02 NOR2 (BR1_OK, END) -> /END_EFF", 23, "sn74hc02"),
                    ("74HC08 AND2 (counter AND /END_EFF) -> ROM A3-A0", 25, "sn74hc08"),
                    ("SST39SF010A-55 TAA (microcode, next word)", 55, "sst39sf010a"),
                    ("574 setup (pipeline register)", 25, "sn74hc574")]
S1_END_COUNTER = S1_END[:5] + [("161 tsu LOAD (step counter)", 34, "sn74hc161")]
# Pre-decoded pipeline bits (ADDR enables, /DEST3): flash -> 139 -> (AND) -> pipeline normally; at END_EFF the
# next word is FETCH0, and the bits are forced from END_EFF (139 /G, AND, NAND) without waiting for the flash.
PREDECODE_NORMAL = [("161 CLK->Q (step counter)", 51, "sn74hc161"), ("74HC08 AND2 -> ROM A3-A0", 25, "sn74hc08"),
                    ("SST39SF010A-55 TAA", 55, "sst39sf010a"), ("139 A,B->Y (ADDR pre-decode)", 44, "sn74hc139"),
                    ("74HC08 AND2 (PC force)", 25, "sn74hc08"), ("574 setup (pipeline register 4)", 25, "sn74hc574")]
PREDECODE_S1_END = S1_END[:5] + [("74HC04 /END_EFF -> END_EFF", 24, "sn74hc04"),
                                 ("139 G->Y (ADDR pre-decode forced off)", 44, "sn74hc139"),
                                 ("574 setup (pipeline register 4)", 25, "sn74hc574")]

# ---------------------------------------------------------------- DL-018: CPU board netlist
# Gated-clock enables must settle before the second half (HALF). Worst of: EN_RES/EN_C/EN_I (FLAG field ->
# 74HC32/00/86 -> 74HC00), A (/D_A OR no-write), B (row s1_b_enable), R0-R3 write select (WR0 -> 157 -> 138).
FLAG_ENABLES = [("574 CLK->Q (pipeline FLAG field)", 45, "sn74hc574"), ("74HC32 OR2 (FLAG b0, b1)", 25, "sn74hc32"),
                ("74HC00 NAND2 -> /ZN", 23, "sn74hc00"), ("74HC00 NAND2 (/ZN, /D_F) -> result latch enable", 23, "sn74hc00")]
A_ENABLE = [("574 CLK->Q (pipeline DEST field)", 45, "sn74hc574"), ("138 A->Y (DEST decode, /D_A)", 45, "sn74hc138"),
            ("74HC32 OR2 (/D_A, no-write) -> A load enable", 25, "sn74hc32")]
WRITE_SELECT = [("574 CLK->Q (pipeline WR field)", 45, "sn74hc574"), ("157 select->Y (OPLO / OPC)", 38, "sn74hc157")]
# Flags after DEST=F (POP F, RTI, LD F): the bus byte goes into the result latch (574 D = bus), and Z C N I load
# from it in the next step. RAM_READ is the late case (address-source change in the read step).
DEST_F_TO_LATCH = RAM_READ
DEST_F_PORT_TO_LATCH = IO_READ
LATCH_TO_C = [("574 CLK->Q (result latch)", 45, "sn74hc574"), ("151 D->Y (C-source select)", 49, "sn74hc151"),
              ("74HC74 setup (C)", 25, "sn74hc74")]
# N after DEST=F: /PRE or /CLR from a 139 half (A = result latch b2, B = /F_LOAD_D, /G = CLKD2): the select must
# settle before the second-half pulse starts; the pulse is then the whole second half (tw 25 ns needed).
LATCH_TO_N_SELECT = [("574 CLK->Q (result latch)", 45, "sn74hc574"), ("139 A->Y (N set/clear select)", 44, "sn74hc139")]
# X/Y address enables: /XA_OE = /ADDR_PTR OR IR_L b0 (one 74HC32 level after the pipeline: IR_L b0 is loaded on
# the same edge as the pipeline word of step 2, so it cannot be pre-decoded).
ADDR_VALID_PTR = [ADDR_VALID[0], ("74HC32 OR2 (/ADDR_PTR, IR_L b0) -> X/Y address enable", 25, "sn74hc32"),
                  ADDR_VALID[1]]
PTR_RAM_TO_REG = ADDR_VALID_PTR + RAM_READ[2:]
PTR_RAM_TO_PTR = ADDR_VALID_PTR + RAM_READ[2:-1] + [("161 tsu A-D (pointer byte, parallel load)", 38, "sn74hc161")]
PTR_RAM_TO_PTR_150 = ([ADDR_VALID_PTR[0], ADDR_VALID_PTR[1], ("245 OE->address bus (ten) @150 pF", 67, "sn74hc245")]
                      + PTR_RAM_TO_PTR[3:])
PTR_FLASH_TO_PTR = ADDR_VALID_PTR + [("SST39SF010A-55 TAA", 55, "sst39sf010a"), PTR_RAM_TO_PTR[-1]]

# ---------------------------------------------------------------- DL-019: clock module (hardware/clock.py)
# TB = timebase (oscillator or 555 after the glitch-free switch); CLK = TB OR /EN; the CPU's edge is two inverter
# levels after CLK (nCLKD1 -> CLK_SEQ / CLK_PC, hardware/cpu.py). Wiring delay between the boards not included.
# /EN must settle while TB is still high (first half), or CLK would get a short pulse:
CLK_GATE_ENABLE = [("74HC74 CLK->Q (STEP sync P1 / previous P2, IRUN)", 44, "sn74hc74"),
                   ("74HC32 OR2 (P1, /P2) -> /step pulse", 25, "sn74hc32"),
                   ("74HC08 AND2 (/step pulse, /IRUN) -> /EN", 25, "sn74hc08")]
CPU_EDGE = [("74HC32 OR2 (TB, /EN) -> CLK", 25, "sn74hc32"), ("74HC04 CLK -> nCLKD1 (CPU board)", 24, "sn74hc04"),
            ("74HC04 nCLKD1 -> CLK_SEQ / CLK_PC", 24, "sn74hc04")]
# instruction step: IRUN samples ISTART (/D_IRH) of the step that is ending, at the next TB edge
IRUN_KEEP = CPU_EDGE + [("574 CLK->Q (pipeline DEST field)", 45, "sn74hc574"),
                        ("138 A->Y (DEST decode, /D_IRH = ISTART)", 45, "sn74hc138"),
                        ("74HC00 NAND2 (IRUN, /D_IRH) -> /keep", 23, "sn74hc00"),
                        ("74HC00 NAND2 -> IRUN D", 23, "sn74hc00"), ("74HC74 setup (IRUN)", 25, "sn74hc74")]
RESET_TO_IRUN = CPU_EDGE + [("74HC74 CLK->Q (CPU reset synchronizer -> RESET)", 44, "sn74hc74"),
                            ("74HC04 RESET -> /RESET", 24, "sn74hc04"),
                            ("74HC10 NAND3 (RUN, pulse, reset) -> set", 24, "sn74hc10"),
                            ("74HC04 set -> /set", 24, "sn74hc04"),
                            ("74HC00 NAND2 -> IRUN D", 23, "sn74hc00"), ("74HC74 setup (IRUN)", 25, "sn74hc74")]
# glitch-free switch: a source's enable changes after that source's falling edge and must settle while it is low
SWITCH_ENABLE = [("74HC04 source -> inverted (falling edge)", 24, "sn74hc04"),
                 ("74HC74 CLK->Q (enable sync 2)", 44, "sn74hc74")]
# oscillator divider (debounce clock, synchronous 74HC161 chain): carry through stages 1-2 into stage 3's ENT
DIVIDER_CARRY = [("161 CLK->RCO (stage 0)", 54, "sn74hc161"), ("161 ENT->RCO (stage 1)", 49, "sn74hc161"),
                 ("161 ENT->RCO (stage 2)", 49, "sn74hc161"), ("161 tsu ENP, ENT (stage 3)", 43, "sn74hc161")]

# ---------------------------------------------------------------- DL-020: I/O board (hardware/ioboard.py)
# Times from the CPU edge (CLK_SEQ). The I/O board clocks on CLK itself, which the CPU board passes through two
# 74HC04 levels (CPU_EDGE[1:], 48 ns max) before its own edge; TI gives no minimum delays, so an I/O-board flip-flop
# on CLK can see the end of a step up to 48 ns before the CPU does: its budget is BUDGET - 48.
IO_CLK_BUDGET = BUDGET - sum(v for _, v, _ in CPU_EDGE[1:])
# STATUS and DDATA are 74HC574 ports: the byte is already in the register when the read starts (STATUS sampled at
# every step edge, DDATA latched by the ESP32's strobe), so the read is the select plus the 574 output enable.
IO_READ_574 = IO_READ[:3] + [("574 OE->Q (ten, STATUS / DDATA)", 38, "sn74hc574"), ("574 setup (A)", 25, "sn74hc574")]
PORT_574_TO_B_150 = IO_READ[:3] + [("574 OE->Q (ten) @150 pF", 59, "sn74hc574"), ("86 invert B", 25, "sn74hc86"),
                                   ("574 setup (B latch)", 25, "sn74hc574")]
# RXRDY clears at the end of a DDATA read step: D = RXRDY AND /PR6, sampled by the I/O board's CLK.
RXRDY_CLEAR = IO_READ[:3] + [("74HC08 AND2 (RXRDY, /PR6) -> D", 25, "sn74hc08"), ("74HC74 setup (RXRDY)", 25, "sn74hc74")]
# Port write latches (TX 273, KROW / TONE 574, SOUND 74) clock on the rising write strobe at the end of the write
# step; their data come from the data bus (WRITE_DATA without the SRAM figure) and stay through the hold step.
# SOUND b1 (tone on, DL-032) is the second half of the same 74HC74 (this row). Its Q drives the tone output 161's
# asynchronous /CLR: no timed path. If its release falls inside the 161's CLR-inactive setup before an OSC edge,
# the output only starts one oscillator period (250 ns) later: audio only.
IO_WRITE_DATA = WRITE_DATA[:3] + [("273 / 574 / 74 setup (port latch)", 25, "sn74hc273")]
# Tone divider (OSC domain, 250 ns): the clock module's DIV_RCO1 is the only timed input; ALL1 (counter = 255)
# settles 255 oscillator periods earlier. Wiring delay between the boards not included.
TONE_RELOAD = DIVIDER_CARRY[:2] + [("74HC00 NAND2 (ALL1, DIV_RCO1) -> /LOAD", 23, "sn74hc00"),
                                   ("161 tsu LOAD low (tone divider)", 34, "sn74hc161")]
TONE_ENABLE = DIVIDER_CARRY[:2] + [("161 tsu ENP (tone divider, tone output)", 43, "sn74hc161")]
# Rejected (shown for the record): the DL-006 / first-draft structure, tick into ENT of a two-stage carry chain and
# the reload from its last RCO through an inverter; and the DL-002 HCT245 driving the data bus for DDATA.
TONE_RELOAD_CHAIN = DIVIDER_CARRY[:2] + [("161 ENT->RCO (divider bits 0-3)", 49, "sn74hc161"),
                                         ("161 ENT->RCO (divider bits 4-7)", 49, "sn74hc161"),
                                         ("74HC04 RCO -> /LOAD", 24, "sn74hc04"),
                                         ("161 tsu LOAD low", 34, "sn74hc161")]
HCT_DDATA_TO_B_150 = IO_READ[:3] + [("HCT245 OE->bus (ten) @150 pF", 74, "sn74hct245"), ("86 invert B", 25, "sn74hc86"),
                                    ("574 setup (B latch)", 25, "sn74hc574")]

# ---------------------------------------------------------------- DL-022: video card (hardware/video.py)
# Pixel clock PCLK = 25 MHz / 2 (74HC74); one pixel clock PIX = 80 ns, half HALF_PIX = 40 ns (the 74HC74 divides by
# two, so the duty cycle is set by the 74's Q / /Q skew, which TI does not specify: bench). Phases P0..P7 change at
# the falling edge of PCLK (phase register clocked by /PCLK); a gated clock Gk = AND3(PCLK, Pk) rises in the middle
# of its phase. Times below are from a phase start (PCLK falling) unless a row says otherwise.
PIX, HALF_PIX, CELL = 80, 40, 640
# pixel rate: required at TA = 25 C (SN74HC... "TA = 25 C" MAX column); same paths at -40..85 C for the record
VID_PHASE_COUNT = [("161 CLK->RCO (PHC = 15)", 54, "sn74hc161"), ("574 tsu (phase register D0)", 25, "sn74hc574")]
VID_PHASE_SHIFT = [("574 CLK->Q (Pk)", 45, "sn74hc574"), ("574 tsu (P(k+1))", 25, "sn74hc574")]
# P(k-1) must fall while PCLK is still low, or G(k-1) = AND3(PCLK, P(k-1)) gives a second rising edge
VID_PHASE_IN_LOW_25 = [("574 CLK->Q at 25 C (phase register)", 36, "sn74hc574")]
VID_PHASE_IN_LOW_85 = [("574 CLK->Q at -40..85 C (phase register)", 45, "sn74hc574")]
# SH/LD = NAND3(PCLK, P7) rises when PCLK falls; the 165's next CLK rise is half a pixel clock later
VID_SHLD_SETUP_25 = [("74HC10 NAND3 at 25 C: PCLK falls -> SH/LD rises", 19, "sn74hc10"),
                     ("165 tsu SH/LD high before CLK rises, 25 C", 16, "sn74hc165")]
VID_SHLD_SETUP_85 = [("74HC10 NAND3 at -40..85 C", 24, "sn74hc10"),
                     ("165 tsu SH/LD high before CLK rises, -40..85 C", 20, "sn74hc165")]
# cell rate (-40..85 C). Edges in a window (from the start of P7): CCLK = G7 at 40, G0 at 120, G3 at 360, G5 at 520,
# next CCLK at 680. SEL = PHC Q2 changes at the start of P0 (80) and of P4 (400).
VID_COL_TO_LATCH = [("161 CLK->Q (column counter, G5)", 51, "sn74hc161"), ("157 A/B->Y (text RAM address)", 38, "sn74hc157"),
                    ("CS18LV02565-70 tAA", 70, "cs18lv02565"), ("574 tsu (character / attribute latch, G0)", 25, "sn74hc574")]
VID_ATTR_TO_BG = [("574 CLK->Q (attribute latch, G0)", 45, "sn74hc574"), ("157 A/B->Y (palette index)", 38, "sn74hc157"),
                  ("125 A->Y (index -> palette RAM A0-A3)", 36, "sn74hc125"), ("CS18LV02565-70 tAA", 70, "cs18lv02565"),
                  ("574 tsu (background pre-latch, G3)", 25, "sn74hc574")]
VID_SEL_TO_COLOUR = [("161 CLK->Q (PHC Q2 = SEL, at a phase start)", 51, "sn74hc161"),
                     ("157 select->Y (palette index)", 38, "sn74hc157"), ("125 A->Y", 36, "sn74hc125"),
                     ("CS18LV02565-70 tAA", 70, "cs18lv02565"), ("574 tsu (background pre-latch G3 / foreground CCLK)", 25, "sn74hc574")]
# hold: what a Gk edge samples changes at the next phase start, half a pixel clock after PCLK rises
VID_LATCH_HOLD = [("74HC11 AND3 PCLK -> Gk (max)", 25, "sn74hc11"), ("574 th", 5, "sn74hc574")]
VID_CHAR_TO_SHIFT = [("574 CLK->Q (character latch, G0)", 45, "sn74hc574"), ("CS18LV02565-70 tAA (font RAM)", 70, "cs18lv02565"),
                     ("165 tsu data before SH/LD falls", 25, "sn74hc165")]
VID_TIMING_FLASH = [("161 CLK->Q (cell / line counter, CCLK)", 51, "sn74hc161"), ("SST39SF010A-55 TAA", 55, "sst39sf010a"),
                    ("574 tsu (timing register)", 25, "sn74hc574")]
VID_LINE_CARRY = [("574 CLK->Q (ENDL)", 45, "sn74hc574"), ("161 ENT->RCO (line counter bits 0-3)", 49, "sn74hc161"),
                  ("161 ENT->RCO (bits 4-7)", 49, "sn74hc161"), ("161 tsu ENT (bits 8-9)", 43, "sn74hc161")]
VID_SEQ_START = [("74HC74 CLK->Q (VBUSY synchronizer)", 44, "sn74hc74"), ("74HC11 AND3 (WREQ)", 25, "sn74hc11"),
                 ("74HC14 (/WREQ)", 31, "sn74hc14"), ("74HC11 AND3 (idle, nothing to start)", 25, "sn74hc11"),
                 ("74HC14 (RUN)", 31, "sn74hc14"), ("161 tsu ENP, ENT (write sequencer)", 43, "sn74hc161")]
VID_DRV_REG = [("161 CLK->Q (sequencer state, CCLK)", 51, "sn74hc161"), ("74HC14 (/WS)", 31, "sn74hc14"),
               ("74HC21 AND4 (idle)", 28, "sn74hc21"), ("74HC14 (RAM off)", 31, "sn74hc14"),
               ("74HC74 tsu (RAM /OE, DRV registers at G3)", 25, "sn74hc74")]
# CPU write into the card's RAMs: DRV is set at G3 of state 2, /WE falls at the start of P3 of state 3 (600 ns later);
# the address goes through the 245s (ten) or the 157s (select), the data through the VDATA 574s (ten)
VID_WE_ADDR_SETUP = [("74HC74 CLK->Q (DRV, G3 of state 2)", 44, "sn74hc74"), ("245 OE->B (ten, CPU address)", 58, "sn74hc245"),
                     ("CS18LV02565-70 tAS", 0, "cs18lv02565")]
VID_WE_DATA_SETUP = [("74HC74 CLK->Q (DRV)", 44, "sn74hc74"), ("574 OE->Q (ten, VDATA latch)", 38, "sn74hc574"),
                     ("CS18LV02565-70 tDW", 30, "cs18lv02565")]
# CPU side (port write strobes, -40..85 C, budget BUDGET - 48 as the I/O board's port latches, DL-020)
VID_VADDR_LOAD = WRITE_DATA[:3] + [("161 tsu D (VADDR, straight from DB)", 38, "sn74hc161")]
VID_VDATA_LATCH = WRITE_DATA[:3] + [("74HCT245 tpd (card data buffer)", 28, "sn74hct245"),
                                    ("574 / 74 setup (VDATA latch, VCTRL)", 25, "sn74hc574")]
VID_VADDR_LOAD_BUFFERED = WRITE_DATA[:3] + [("74HCT245 tpd (card data buffer)", 28, "sn74hct245"),
                                            ("161 tsu D (VADDR)", 38, "sn74hc161")]
# VBUSY set by the VDATA strobe, sampled into STATUS by the I/O board at the end of the hold step. The strobe rises
# up to 89 ns after the CPU's CLK edge (74HC08 CLKD2, 74HC32 write pulse, 138 enable->Y); the I/O board samples on
# CLK itself one step later.
VID_VBUSY_TO_STATUS = [("CPU board: 74HC08 + 74HC32 + 138 enable->Y (strobe after the CLK edge)", 25 + 25 + 39, "sn74hc138"),
                       ("74HC74 CLK->Q (VBUSY set)", 44, "sn74hc74"), ("74HC32 OR2 (BUSY, I/O board)", 25, "sn74hc32"),
                       ("574 tsu (STATUS)", 25, "sn74hc574")]

# ---------------------------------------------------------------- heavy bus (R3-S1)
# ~17 tri-state drivers + ~30 inputs: > 150 pF. SN74HC245 150 pF table: tpd 34, ten 67 (SCLS131F).
ALU_TO_A_150 = ALU_TO_A_BUS[:4] + [("245 A->B tpd @150 pF", 34, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]
REG_TO_B_150 = REG_SELECT + [("245 OE->bus (ten) @150 pF", 67, "sn74hc245")] + REG_TO_B[-2:]
# DL-016: the port device's 245 drives the heavy data bus into the B latch (ALU A,[IO:k] on a port).
PORT_TO_B_150 = PORT_ALU_5STEP[:3] + [("device 245 OE->bus (ten) @150 pF", 67, "sn74hc245")] + PORT_ALU_5STEP[-2:]


def total(rows):
    return sum(v for _, v, _ in rows)


def show(title, rows, budget):
    t = total(rows)
    ok = t <= budget
    print(f"{'PASS' if ok else 'FAIL'}  {title}: {t} ns / {budget} (margin {budget - t:+d})")
    for name, v, src in rows:
        print(f"        {v:3d}  {name}  [{src}]")
    return ok


def bench():
    f = os.path.join(os.path.dirname(__file__), "bench", "measured.json")
    k = json.load(open(f)).get("max_pass_clock_khz")
    if k is None:
        print("BENCH not measured yet (tests/bench/measured.json). Datasheet result only.")
        return None
    ok = k >= 4000
    print(f"{'PASS' if ok else 'FAIL'}  bench max passing clock {k} kHz (need >= 4000)")
    if not ok:
        print("  fallback: 25 MHz / 8 = 3.125 MHz (74HC161, 50% duty); other fixes: ALU +1 step, shorter bus")
    return ok


# ---------------------------------------------------------------- bus pin capacitance (DL-035, report only)
# Datasheet pin capacitance (max unless noted) by part and pin class. HC / HCT inputs: Ci 10 pF max (every saved TI
# SN74HC / SN74HCT / CD74HC datasheet, 2 V to 6 V). 245 A / B ports: the datasheets give Ci for DIR / OE only
# ("does not apply to transceiver I/O ports", SN74HCT245): no figure. 3-state and other outputs on the bus (574 Q,
# 273 Q, 125 Y): no output capacitance in the datasheets: no figure. Memories at 25 C (no max column given):
# SST39SF010A CI/O 12 pF, CIN 6 pF (Table 9); CS18LV02565 CDQ 8 pF, CIN 6 pF.
PIN_C_MEM = {"SST39SF010A": (12, 6, "sst39sf010a"), "CS18LV02565": (8, 6, "cs18lv02565")}
HC_CI = 10


def bus_capacitance():
    """Summed datasheet pin capacitance on each heavy bus of the four-board netlist (CPU board, clock module, I/O
    board, video card; hardware/check_connectors.py). Report only: the verdicts above keep their 150 pF rows."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hardware"))
    try:
        import check_connectors
        from parts import PARTS, is_output
    except Exception as e:                                  # report only: never fails the timing check
        print(f"  (bus capacitance not computed: {e})")
        return
    d, _, _ = check_connectors.combined()
    print("\n-- heavy bus pin capacitance (REPORT ONLY, DL-035; verdicts above unchanged) --")
    print(f"  HC / HCT inputs Ci {HC_CI} pF max (tests/datasheets/sn74hc*.txt, sn74hct245.txt, cd74hc283.txt); memories")
    print("  at 25 C: SST39SF010A CI/O 12 / CIN 6 pF (sst39sf010a.txt), CS18LV02565 CDQ 8 / CIN 6 pF (cs18lv02565.txt);")
    print("  245 A/B ports and 3-state / register outputs: no datasheet figure (UNVERIFIED, counted, not summed).")
    print("  Wiring and breadboard capacitance not included (UNVERIFIED).")
    groups = (("data bus", [f"DB{i}" for i in range(8)]), ("address bus", [f"AB{i}" for i in range(16)]))
    for title, nets in groups:
        worst = None
        for net in nets:
            if net not in d.nets:
                continue
            known, n_in, n_mem, unk = 0, 0, 0, []
            ics = [(c, p) for c, p in d.nets[net] if not PARTS[c.ptype].get("passive")]
            for c, p in ics:
                if c.ptype in PIN_C_MEM:
                    io, cin, _ = PIN_C_MEM[c.ptype]
                    known += io if p.startswith("DQ") else cin
                    n_mem += 1
                elif c.ptype in ("74HC245", "74HCT245") and p[0] in "AB" or is_output(c.ptype, p):
                    unk.append(c.ptype)
                else:
                    known += HC_CI
                    n_in += 1
            row = (known, net, len(ics), n_in, n_mem, len(unk))
            worst = max(worst, row) if worst else row
        known, net, n, n_in, n_mem, n_unk = worst
        print(f"  {title}, worst net {net}: {n} IC pins = {n_in} HC/HCT inputs x {HC_CI} pF + {n_mem} memory pin(s) "
              f"-> {known} pF from datasheet figures, plus {n_unk} transceiver / output pins with no figure "
              f"(UNVERIFIED); the heavy rows assume 150 pF " + ("(EXCEEDED: bench item)" if known > 150 else ""))


def main():
    res = {}
    b = bench()
    if b is not None:
        res["bench_clock"] = b
    res["reg_to_B"] = show("step N: RD select -> register 245 -> 86 -> B latch (full step)", REG_TO_B, BUDGET)
    print("REJECTED (shown for the record):")
    show("  same path with half-clock OE gating", REG_TO_B_GATED, BUDGET)
    res["alu_to_A_via_bus"] = show("step N+1: B latch -> ALU -> 245 -> A", ALU_TO_A_BUS, BUDGET)
    res["shift_bus"] = show("SHR/ROR/SWAP: BUS decode -> 245 -> A", SHIFT_BUS, BUDGET)
    res["N_from_bus"] = show("N flag from bus bit 7", N_FROM_BUS, BUDGET)
    res["C_path"] = show("C flag: COUT -> C-source select -> 74", C_PATH, BUDGET)
    res["Z_next_step"] = show("Z from result latch, next step, with input select", Z_NEXT, BUDGET)
    res["ram_read"] = show("RAM read after address-source change", RAM_READ, BUDGET)
    res["flash_read"] = show("flash read after address-source change", FLASH_READ, BUDGET)
    res["addr_before_strobe"] = show("address valid before 2nd-half write strobe", ADDR_VALID, HALF)
    res["write_data"] = show("write data valid before WE end", WRITE_DATA, BUDGET)
    print("SRAM write (CS18LV02565-70):")
    ok_w = True
    for name, avail, need in SRAM_WRITE:
        ok = avail >= need
        ok_w &= ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {avail} ns available, {need} required")
    res["sram_write"] = ok_w
    # tWR / data hold: every write step is followed by a microcode hold step (same ADDR and BUS,
    # no WE, counts moved there). Address and data stay valid a full step after WE ends.
    hold = BUDGET
    print(f"  PASS  tWR address hold after WE end: {hold} ns (hold step), 0 required")
    print("\n-- DL-016: port select from IRL (PORT = ADDR=IO AND k < 0x20), no I/O-hole decode, no setup steps --")
    res["port_qual"] = show("PORT qualifier settled before the 2nd-half strobe (port write 138 G1, RAM /WE gate)",
                            PORT_QUAL, HALF)
    res["io_write_select"] = show("[IO:k] store: /MEMW at the port write 138 settled before the 2nd-half strobe",
                                  IO_WRITE_SELECT, HALF)
    res["io_read"] = show("port -> A ([IO:k], k < 0x20)", IO_READ, BUDGET)
    res["port_to_flags"] = show("port -> N/Z flags (TSTV / LD F [IO:k], k < 0x20)", PORT_TO_FLAGS, BUDGET)
    res["port_to_ptr"] = show("port -> pointer byte (LD XL..YH,[IO:k], 161 load)", PORT_TO_PTR, BUDGET)
    res["port_alu_to_B"] = show("port -> 86 -> B latch (ALU A,[IO:k], 5-step form)", PORT_ALU_5STEP, BUDGET)
    print("  RAM, address path (LD A,[p], LD r,[p], [IO:k] with k >= 0x20; address changes in the read step):")
    res["mem_to_reg"] = show("  RAM -> A / R0-R3", MEM_TO_REG, BUDGET)
    res["mem_to_flags"] = show("  RAM -> N/Z flags (TSTV / LD F on fast RAM)", MEM_TO_FLAGS, BUDGET)
    res["mem_to_ptr"] = show("  RAM -> pointer byte XL..YH (161 load) = POP p path", POP_P_TO_PTR, BUDGET)
    res["mem_to_ptr_150pF"] = show("  same, address bus @150 pF", POP_P_TO_PTR_150, BUDGET)
    res["flash_to_ptr"] = show("  flash table -> pointer byte (LD r,[p] on ROM)", FLASH_TO_PTR, BUDGET)
    print("  RAM, read-enable path in the same step (/MEMRD -> RAM /OE -> tOE):")
    res["oe_mem_to_reg"] = show("  RAM -> register R0-R3 / A", MEM_TO_REG_SET_UP, BUDGET)
    res["oe_mem_to_ptr"] = show("  RAM -> pointer byte XL..YH", MEM_TO_PTR_SET_UP, BUDGET)
    res["oe_flash_to_ptr"] = show("  flash -> pointer byte (flash /OE = /MEMRD)", FLASH_TO_REG_SET_UP, BUDGET)
    res["oe_mem_to_flags"] = show("  fast RAM -> N/Z flags", MEM_TO_FLAGS_SET_UP, BUDGET)
    print("  Pointer and SP accesses to 0xFF00-0xFF1F are RAM accesses (PORT = 0): covered by the RAM rows.")
    print("\n-- DL-011 ALU A,[p] / [p+] (0x22/0x23) and ALU A,[IO:k] on fast RAM: memory -> 86 -> B latch --")
    res["alu_mem_to_B"] = show("RAM -> 86 -> B latch, address already set up (5-step form, used)",
                               ALU_MEM_5STEP, BUDGET)
    print("  /OE model: RAM /OE = /MEMRD OR PORT, 2 gate levels (74HC02 + 74HC00); PORT settles before /MEMRD.")
    print("  RAM /CE (NOT A15) and the address are valid from the setup step, so tACE/tAA are not in this path.")
    print("  RAM tOE is quoted at the datasheet AC test load; data-bus loading beyond it is not modelled.")
    print("INFORMATIONAL (not used; shows why ALU A,[p] keeps its setup step, not a required pass):")
    show("  RAM -> 86 -> B latch after address change (4-step form)", ALU_MEM_4STEP, BUDGET)
    show("  same, address bus @150 pF", ALU_MEM_4STEP_150, BUDGET)
    print("\n-- existing loads into the pointer counters (SN74HC161 data setup 38 ns) --")
    res["pop_p_to_ptr"] = show("POP p: RAM -> XL/YL after address change to SP", POP_P_TO_PTR, BUDGET)
    res["pop_p_to_ptr_150pF"] = show("same, address bus @150 pF", POP_P_TO_PTR_150, BUDGET)
    print("\n-- DL-017: step-1 decode (S1 AND IR_H group): branches end after step 1, ALU A,#imm loads B in step 1 --")
    res["s1_b_enable"] = show("B load enable (DEST=B OR IMM1) settled before the 2nd-half clock", S1_B_ENABLE, HALF)
    res["s1_inv"] = show("step-1 invert (SUB/SBC/CMP #imm) -> 86 -> B latch", S1_INV, BUDGET)
    res["s1_operand_to_B"] = show("operand (RAM) -> 86 -> B latch in step 1", S1_OPERAND_TO_B, BUDGET)
    res["s1_operand_to_B_150pF"] = show("same, address bus @150 pF", S1_OPERAND_TO_B_150, BUDGET)
    res["s1_flash_operand_to_B"] = show("operand (flash) -> 86 -> B latch in step 1", S1_FLASH_OPERAND_TO_B, BUDGET)
    res["s1_operand_to_PCL"] = show("operand (RAM) -> PCL parallel load in step 1 (branch taken)",
                                    S1_OPERAND_TO_PCL, BUDGET)
    res["s1_operand_to_PCL_150pF"] = show("same, address bus @150 pF", S1_OPERAND_TO_PCL_150, BUDGET)
    res["s1_branch_load"] = show("branch condition -> PCL /LOAD", S1_BRANCH_LOAD, BUDGET)
    res["s1_branch_load_br1"] = show("/BR1 -> PCL /LOAD", S1_BRANCH_LOAD_BR1, BUDGET)
    res["s1_end"] = show("END after step 1 -> next-step address -> microcode flash -> pipeline", S1_END, BUDGET)
    res["s1_end_counter"] = show("END after step 1 -> step counter /LOAD", S1_END_COUNTER, BUDGET)
    print("  RAM tAA is quoted at the datasheet AC test load; data-bus loading beyond it is not modelled.")
    print("  Next-step logic as built (DL-018): one 74HC08 level; EX17 from a 74HC10 + 74HC04 (93 ns, after /BR1).")

    print("\n-- DL-018: CPU board netlist (hardware/cpu.py) --")
    res["predecode_normal"] = show("pre-decoded pipeline bits: counter -> flash -> 139 -> AND -> pipeline",
                                   PREDECODE_NORMAL, BUDGET)
    res["predecode_s1_end"] = show("pre-decoded bits forced at END_EFF (step-1 branch end)", PREDECODE_S1_END, BUDGET)
    res["flag_enables"] = show("flag / result-latch clock enables settled before the 2nd half", FLAG_ENABLES, HALF)
    res["a_enable"] = show("A load enable settled before the 2nd half", A_ENABLE, HALF)
    res["write_select"] = show("R0-R3 write select (157) settled before the 2nd-half write clocks", WRITE_SELECT, HALF)
    res["dest_f_ram_to_latch"] = show("DEST=F from RAM (POP F, RTI) -> result latch", DEST_F_TO_LATCH, BUDGET)
    res["dest_f_port_to_latch"] = show("DEST=F from a port (LD F,[IO:k]) -> result latch", DEST_F_PORT_TO_LATCH, BUDGET)
    res["latch_to_C"] = show("next step: result latch -> 151 -> C", LATCH_TO_C, BUDGET)
    res["latch_to_N_select"] = show("next step: result latch b2 -> N /PRE,/CLR select before the 2nd half",
                                    LATCH_TO_N_SELECT, HALF)
    res["ptr_ram_to_reg"] = show("X/Y pointer read, address change: RAM -> A / R0-R3", PTR_RAM_TO_REG, BUDGET)
    res["ptr_ram_to_ptr"] = show("X/Y pointer read, address change: RAM -> pointer byte", PTR_RAM_TO_PTR, BUDGET)
    res["ptr_ram_to_ptr_150pF"] = show("same, address bus @150 pF", PTR_RAM_TO_PTR_150, BUDGET)
    res["ptr_flash_to_ptr"] = show("X/Y pointer read: flash table -> pointer byte", PTR_FLASH_TO_PTR, BUDGET)
    print("  RAM address path for comparison (tAA from the address, not limiting):", total(RAM_READ_TAA), "ns")
    t = total(ADDR_VALID_PTR)
    print(f"  INFO  X/Y pointer store with an address change (ST r,[p], rows 0x52/0x53/0x58/0x59 step 2): address")
    print(f"        valid at {t} ns; RAM /WE falls 4 gate levels after the half-step point (74HC08 CLKD2, 74HC32,")
    print(f"        74HC04, 74HC10). SRAM tAS = 0 needs those 4 levels to take >= {t - HALF} ns in total. TI gives no")
    print("        minimum delays, so this is not provable from the datasheets: check address vs /WE on the bench.")

    print("\n-- DL-019: clock module (hardware/clock.py), 4 MHz oscillator, 50 % duty assumed --")
    res["clk_gate_enable"] = show("clock gate: /EN settled while TB is high (no short CLK pulse)",
                                  CLK_GATE_ENABLE, HALF)
    res["irun_keep"] = show("instruction step: CPU edge -> ISTART (/D_IRH) -> IRUN D before the next TB edge",
                            IRUN_KEEP, BUDGET)
    res["reset_to_irun"] = show("reset: CPU edge -> RESET -> IRUN D before the next TB edge", RESET_TO_IRUN, BUDGET)
    res["switch_enable"] = show("glitch-free switch: enable settled while its source is low (oscillator)",
                                SWITCH_ENABLE, HALF)
    res["divider_carry"] = show("oscillator divider carry chain (74HC161 x4 at 4 MHz)", DIVIDER_CARRY, BUDGET)
    print("  74HC161 fclock max 25 MHz and 74HC74 fclock max 25 MHz (4.5 V, -40..85 C): 4 MHz is inside both.")
    print("  UNVERIFIED (no datasheet saved): oscillator duty cycle (every HALF row assumes 125 ns), NE555 output")
    print("  high level and edge rate, contact bounce < 16.4 ms. Panel lines: 1k pull-up, wiring capacitance")
    print("  assumed <= 100 pF: RC 100 ns, rise 10-90 % about 220 ns, inside the HC input transition limit")
    print("  (500 ns at 4.5 V, SN74HC74 / SN74HC161 recommended operating conditions).")

    print("\n-- DL-020: I/O board (hardware/ioboard.py) --")
    res["io_read_574"] = show("STATUS / DDATA read: port select -> 574 /OE -> A", IO_READ_574, BUDGET)
    res["rxrdy_clear"] = show(f"DDATA read -> RXRDY D before the I/O board's CLK edge (budget {BUDGET} - 48)",
                              RXRDY_CLEAR, IO_CLK_BUDGET)
    res["io_write_data"] = show(f"port write: data bus -> I/O latch setup before the strobe rises (budget {BUDGET} - 48)",
                                IO_WRITE_DATA, IO_CLK_BUDGET)
    res["tone_reload"] = show("tone divider: DIV_RCO1 -> NAND -> 161 /LOAD (one oscillator period)", TONE_RELOAD, BUDGET)
    res["tone_enable"] = show("tone divider: DIV_RCO1 -> 161 ENP (one oscillator period)", TONE_ENABLE, BUDGET)
    print("REJECTED (shown for the record):")
    show("  tone reload through the two-stage carry chain + inverter", TONE_RELOAD_CHAIN, BUDGET)
    show("  DDATA from a 74HCT245 on the data bus -> 86 -> B latch @150 pF", HCT_DDATA_TO_B_150, BUDGET)
    print("  Port write hold: the hold step keeps the data bus and AB0-AB2 driven a full step after the strobe rises;")
    print("  SN74HC273 th 0 ns, SN74HC574 th 5 ns, SN74HC74 th 0 ns. RXRDY D hold: /PR6 changes only after the")
    print("  CPU edge (two 74HC04 levels after CLK), SN74HC74 th 0 ns. KCOL / JOY / JOY2 are 74HC245 ports: rows")
    print("  io_read and port_to_B_150pF above. ESP32 side (asynchronous, microseconds): the firmware sets RXD0-7 at")
    print("  least 100 ns before pulling nRXSET low (SN74HCT245 tpd 28 ns + 574 tsu 25 ns; nRXSET low >= 25 ns,")
    print("  SN74HC74 tw PRE). STATUS bits are sampled asynchronously; a read uses a sample at least one step old.")

    print("\n-- DL-022: video card (hardware/video.py), pixel clock 12.5 MHz (25 MHz / 2) --")
    print("  pixel rate (one pixel clock = 80 ns; required at the TA = 25 C MAX column, -40..85 C for the record):")
    print("  PASS  74HC74 divider at 25 MHz: fclock max 31 MHz at 25 C, 25 MHz at -40..85 C (margin 0)")
    print("  PASS  12.5 MHz clocks: SN74HC161 fclock 25, SN74HC574 24, SN74HC165 25 MHz at -40..85 C; tw high or low"
          " 40 ns >= 20 (161, 574, 165 CLK and SH/LD low, -40..85 C)")
    res["vid_phase_count"] = show("phase counter RCO -> phase register (-40..85 C)", VID_PHASE_COUNT, PIX)
    res["vid_phase_shift"] = show("phase register shift (-40..85 C)", VID_PHASE_SHIFT, PIX)
    res["vid_phase_in_low"] = show("phase change inside PCLK low (no second Gk edge), 25 C", VID_PHASE_IN_LOW_25, HALF_PIX)
    res["vid_shld_setup"] = show("165 SH/LD high before the next CLK rise, 25 C", VID_SHLD_SETUP_25, HALF_PIX)
    print("FAIL at -40..85 C (not required: accepted at 25 C, DL-022; bench check: no double G edges, clean first pixel):")
    show("  phase change inside PCLK low, -40..85 C", VID_PHASE_IN_LOW_85, HALF_PIX)
    show("  165 SH/LD high before CLK rise, -40..85 C", VID_SHLD_SETUP_85, HALF_PIX)
    print("  cell rate (-40..85 C; budgets are the distance between the two edges in a 640 ns window):")
    res["vid_col_to_latch"] = show("column counter (G5) -> text RAM -> character / attribute latch (G0)",
                                   VID_COL_TO_LATCH, 3 * PIX)
    res["vid_attr_to_bg"] = show("attribute latch (G0) -> palette RAM -> background pre-latch (G3)", VID_ATTR_TO_BG, 3 * PIX)
    res["vid_sel_to_colour"] = show("SEL (phase start) -> palette RAM -> colour latch (3.5 pixel clocks)",
                                    VID_SEL_TO_COLOUR, 3 * PIX + HALF_PIX)
    res["vid_latch_hold"] = show("hold: Gk edge to the next phase start (SEL, attribute change)", VID_LATCH_HOLD, HALF_PIX)
    res["vid_char_to_shift"] = show("character latch (G0) -> font RAM -> 165 data before SH/LD falls (7 pixel clocks)",
                                    VID_CHAR_TO_SHIFT, 7 * PIX)
    res["vid_timing_flash"] = show("cell / line counter -> timing flash -> timing register", VID_TIMING_FLASH, CELL)
    res["vid_line_carry"] = show("ENDL -> line counter carry chain", VID_LINE_CARRY, CELL)
    res["vid_seq_start"] = show("VBUSY synchronizer -> write sequencer enable", VID_SEQ_START, CELL)
    res["vid_drv_reg"] = show("sequencer state -> RAM /OE, DRV registers (CCLK -> G3)", VID_DRV_REG, 4 * PIX)
    res["vid_we_addr"] = show("write: CPU address at the RAM before /WE falls (G3 -> next P3 start)",
                              VID_WE_ADDR_SETUP, CELL + 4 * PIX - (4 * PIX + HALF_PIX))
    res["vid_we_data"] = show("write: VDATA at the RAM before /WE rises (G3 -> next P4 start)", VID_WE_DATA_SETUP,
                              CELL + 5 * PIX - (4 * PIX + HALF_PIX))
    print("  PASS  /WE pulse = one phase (P3 of state 3): 80 ns >= tWP 50 ns (CS18LV02565-70), less the rise/fall skew")
    print("        of 574 -> 74HC21 -> 138 -> 139 (or 74HC11 -> 74HC14 for the font RAM), which TI does not specify.")
    print("        Address and data hold after /WE rises: the address changes at the end of P3 of state 4 (VADDR +1),")
    print("        the data bus is driven until G3 of state 6 (tWR 0, tDH 0).")
    print("  CPU side (port write strobes, budget 250 - 48 as DL-020):")
    res["vid_vaddr_load"] = show("VADDR load: data bus -> 161 D (straight from DB) before the strobe rises",
                                 VID_VADDR_LOAD, IO_CLK_BUDGET)
    res["vid_vdata_latch"] = show("VDATA / VCTRL: data bus -> 74HCT245 -> 574 / 74 before the strobe rises",
                                  VID_VDATA_LATCH, IO_CLK_BUDGET)
    res["vid_vbusy_status"] = show("VBUSY set -> I/O board STATUS before the end of the hold step", VID_VBUSY_TO_STATUS, BUDGET)
    print("REJECTED (shown for the record):")
    show("  VADDR load behind the 74HCT245 buffer", VID_VADDR_LOAD_BUFFERED, IO_CLK_BUDGET)
    print("  The RAM figures are the CS18LV02565-70 (0..70 C); the timing flash is the SST39SF010A-55. Data hold at the")
    print("  card: the hold step keeps DB a full step after the strobe rises (SN74HC574 th 5, SN74HC161 th 0, SN74HC74")
    print("  th 0). VBUSY enters the card's cell clock through two 74HC74 (one 640 ns window each). Colour latches (CCLK ->")
    print("  574 -> 157) and the first pixel (SH/LD -> 165 -> 157 select) change within one pixel clock of each other; the")
    print("  skew is not provable without minimum delays: bench item (a thin line at the left edge of each cell).")

    print("\n-- heavy data bus (>150 pF): required, near-zero margin --")
    res["alu_to_A_150pF"] = show("step N+1 @150 pF", ALU_TO_A_150, BUDGET)
    res["reg_to_B_150pF"] = show("register -> B latch @150 pF", REG_TO_B_150, BUDGET)
    res["port_to_B_150pF"] = show("port -> 86 -> B latch @150 pF (DL-016)", PORT_TO_B_150, BUDGET)
    res["port_574_to_B_150pF"] = show("574 port (STATUS / DDATA) -> 86 -> B latch @150 pF (DL-020)",
                                      PORT_574_TO_B_150, BUDGET)
    bus_capacitance()
    print("\nAll rows from saved datasheets (tests/datasheets/). SRAM figures are 0..70 C (commercial part).")
    print("Breadboard wiring capacitance is not included. The bench clock sweep decides.")
    bad = [k for k, v in res.items() if not v]
    print("result:", "PASS" if not bad else f"FAIL {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
