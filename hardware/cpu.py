"""CPU board netlist for the first machine, exhibition 1 (Isaac Newtoast rev 4, microcode with DL-017).

Source of truth for the CPU wiring. Run `python3 hardware/check_cpu.py` to simulate it against the
microcode pipeline model and `python3 hardware/report.py` for the wire lists and the parts count.

Spec followed: SEQUENCER.md (sections 1-9), DL-004 (LEDs), DL-007 (memory and port map), DL-008 (no
interrupt hardware), DL-015/DL-016 (port select), DL-017 (step-1 decode), isaac_newtoast_isa_rev3_decisions.md
(R2-B1 A loads from the bus, R2-B2 delayed Z, R3-B1 pre-decoded ADDR, tWR hold step), DL-018 (this netlist,
revision 2: fits the 12-01 order without a top-up, timing fixes), DL-019 (reset asserted through the
synchronizer's /PRE from the clock module, hardware/clock.py), DL-028 (program ROM image select
jumpers on U131 A15 / A16).
Status: revision 2 and the DL-019 reset change accepted by the owner 2026-12-07 (DL-018, DL-019); DL-028 jumper
details PROPOSED. Not built.

Clocking (one step = one clock period, step boundary = rising edge of CLK, first half CLK = 1):
- CLK reaches every edge input through exactly two gate levels. Level 1: CLKD1, CLKD2 (74HC08, true) and
  nCLKD1..3 (74HC04, inverted). Level 2: branch buffers INV(nCLKD) for the counters and the pipeline, or a
  gated clock for a register load: OR(/enable, CLKDn) (74HC32), NAND(enable, nCLKDn) (74HC00), or a decoder
  whose enable is CLKD2 (74HC138 R0-R3 write clocks, 74HC139 N flag set/clear). A gated clock is high (or
  inactive) in the first half, follows the enable in the second half and rises at the step edge (R3-S3).
- Enables of gated clocks settle before the second half (125 ns at 4 MHz); synchronous controls (161 /LOAD,
  ENP, ENT) are levels settled before the edge.
- Write strobes (RAM /WE, port write) are low in the second half of the step only.
"""
from netlist import Design

DB = [f"DB{i}" for i in range(8)]
AB = [f"AB{i}" for i in range(16)]
V, G = "VCC", "GND"

# control word bit -> net name (SEQUENCER.md section 6; microcode.py FIELDS)
CTRL = (["BUS0", "BUS1", "BUS2", "BUS3", "DEST0", "DEST1", "DEST2", "DEST3"]
        + ["ADDRF0", "ADDRF1", "RD0", "RD1", "WR0", "WR1", "ALU_CUSE", "ALU_INV"]
        + ["ALU_SS0", "ALU_SS1", "ALU_OP", "COUNT0", "COUNT1", "COUNT2", "PCHC0", "PCHC1"]
        + ["FLAG0", "FLAG1", "FLAG2", "PUSH_B", "COND", "SEQ0", "SEQ1", "S1"])

MODULES = ["clock", "seq", "ir", "regs", "alu", "flags", "ptr", "pc", "sp", "mem"]


def nib(nets, k):
    return nets[4 * k:4 * k + 4]


def build():
    d = Design("CPU board")
    d.order = MODULES
    IRH = [f"IRH{i}" for i in range(8)]
    IRL = [f"IRL{i}" for i in range(8)]

    # ================================================================ clock and reset
    d.module = "clock"
    d.external("CLK", "master clock from the clock module (hardware/clock.py, DL-019): 4 MHz oscillator / 555 knob / "
                      "step; held high when stopped")
    d.external("RST_REQ", "reset request, active high, from the clock module (debounced reset button, DL-019)")
    d.external("nRST_REQ", "reset request, active low, from the clock module: /PRE of the synchronizer (DL-019)")
    for k in (1, 2):
        d.and_("CLK", V, out=f"CLKD{k}", label=f"clock distribution {k} (true)")
    for k in (1, 2, 3):
        d.inv("CLK", out=f"nCLKD{k}", label=f"clock distribution {k} (inverted)")
    d.inv("nCLKD1", out="CLK_SEQ", label="clock: pipeline register, step counter")
    d.inv("nCLKD1", out="CLK_PC", label="clock: PC, Z_LOAD_D, F_LOAD_D, reset sync")
    d.inv("nCLKD2", out="CLK_PTR", label="clock: X, Y pointers")
    # reset synchronizer (DL-019): RESET asserts at once through /PRE (also with the clock stopped or slow) and
    # releases just after a rising edge, so the first step after reset is a full FETCH0 step
    d.ff("RST_REQ", "CLK_PC", q="RESET", nq="nRESET", pre="nRST_REQ", label="reset synchronizer")

    # ================================================================ control store and sequencer
    d.module = "seq"
    NS = [f"NS{i}" for i in range(4)]
    for c in range(4):
        rom = d.chip("SST39SF010A", f"microcode ROM {c}", CE=G, OE=G, WE=V)
        rom.rom = f"microcode_rom{c}"
        for i in range(4):
            d.connect(rom, f"A{i}", NS[i])
        for i in range(8):
            d.connect(rom, f"A{4 + i}", IRH[i])
        d.connect(rom, "A12", "IRQ_ROW")
        for i in range(13, 17):
            d.connect(rom, f"A{i}", G)
        for i in range(8):
            d.connect(rom, f"DQ{i}", f"MC{c}_{i}")
        pl = d.chip("74HC574", f"pipeline register {c}", OE="RESET", CLK="CLK_SEQ")
        for i in range(8):
            d.connect(pl, f"D{i}", f"MC{c}_{i}")
            d.connect(pl, f"Q{i}", CTRL[8 * c + i])
            d.pull(CTRL[8 * c + i], "down", "inactive value while RESET holds the pipeline /OE high")
    d.pull("IRQ_ROW", "down", "ROM A12 irq_row: no interrupt hardware in exhibition 1 (DL-008); pin kept for phase 2")
    d.external("IRQ_ROW", "phase-2 interrupt row select (pulled low)")
    # pre-decoded fields (R3-B1 fix 1): logic between the microcode flash and a fifth pipeline 574.
    # END_EFF (a branch ending after step 1, DL-017) can switch the ROM step address late in the step; the next
    # word is then FETCH0 (ADDR = PC, DEST = IR_H) in every row, so the pre-decoded bits are forced to those values
    # from END_EFF instead of waiting for the flash (timing_b2.py rows predecode_*).
    d.dec139("END_EFF", "MC1_0", "MC1_1", ["PD_PC0", "PD_PTR", "PD_SP", "PD_IO"],
             label="ADDR pre-decode (/G = END_EFF forces all off)")
    d.and_("PD_PC0", "nEND_EFF", out="PD_PC", label="ADDR pre-decode: PC on at END_EFF (FETCH0)")
    d.nand("MC0_7", "nEND_EFF", out="PD_nDEST3", label="DEST b3 pre-inverted, 1 at END_EFF (FETCH0 DEST = IR_H)")
    pa = d.chip("74HC574", "pipeline register 4 (pre-decoded ADDR, /DEST3)", OE="RESET", CLK="CLK_SEQ",
                D0="PD_PC", D1="PD_PTR", D2="PD_SP", D3="PD_IO", D4="PD_nDEST3",
                Q0="nADDR_PC", Q1="nADDR_PTR", Q2="nADDR_SP", Q3="nADDR_IO", Q4="nDEST3")
    d.pull("nADDR_PC", "down", "PC drives the address bus during reset")
    for n in ("nADDR_PTR", "nADDR_SP", "nADDR_IO", "nDEST3"):
        d.pull(n, "up", "off during reset")

    # field decoders (levels, not phase-gated: SEQUENCER.md section 5)
    d.chip("74HC138", "BUS decode 0-7", A="BUS0", B="BUS1", C="BUS2", G1=V, G2A="BUS3", G2B=G,
           Y1="nBUS_MEM", Y2="nBUS_REG", Y3="nBUS_A", Y4="nBUS_ALU", Y5="nBUS_IMM", Y6="nBUS_PCL", Y7="nBUS_PCH")
    d.chip("74HC138", "BUS decode 8-15", A="BUS0", B="BUS1", C="BUS2", G1="BUS3", G2A=G, G2B=G,
           Y0="nBUS_F", Y1="nBUS_SHR", Y2="nBUS_ROR", Y3="nBUS_SWAP", Y4="nBUS_VEC")
    d.chip("74HC138", "DEST decode 0-7", A="DEST0", B="DEST1", C="DEST2", G1=V, G2A="DEST3", G2B=G,
           Y1="nD_IRH", Y2="nD_IRL", Y3="nD_A", Y4="nD_REG", Y5="nD_B", Y6="nD_PCL", Y7="nD_PCH")
    # DEST 8-11 on a 139 half: DEST 12-15 are never encoded (12 values), so DEST b3 = 1 means 8-11
    d.dec139("nDEST3", "DEST0", "DEST1", ["nD_F", "nD_SPL", "nD_SPH", "nD_MEMW"], label="DEST decode 8-11")
    d.external("nD_IRH", "ISTART (DEST=IR_H, fetch step 0 only) to the instruction-step logic of the clock module")
    # COUNT on a 139 half: values 0-4 only (NONE, PC+, PTR+, SP+, SP-), so b2 = 1 means SP-
    d.dec139("COUNT2", "COUNT0", "COUNT1", [None, "nC_PC", "nC_PTR", "nC_SPP"], label="COUNT decode (SP- = b2)")

    # step-1 decode (DL-017, SEQUENCER.md section 9)
    d.chip("74HC138", "step-1 decode", A=IRH[3], B=IRH[4], C=IRH[5], G1="S1", G2A=IRH[7], G2B=IRH[6],
           Y2="nBR1", Y5="nIMM1")
    d.pull("S1", "down")
    d.nand3(IRH[2], IRH[1], IRH[0], out="nEX17", label="EX17: IR_H b2-b0 = 111")
    d.inv("nEX17", out="EX17", label="EX17 = opcode 0x17 (reserved, keeps its HLT row)")
    d.nor("nBR1", "EX17", out="BR1_OK", label="BR1_OK: branch ends after step 1")
    # sequencer: the step counter holds the NEXT step number; END (or reset) forces the ROM step address to 0
    d.inv("SEQ1", out="nSEQ1", label="SEQ: not HALT/WAIT")
    d.and_("SEQ0", "nSEQ1", out="SEQ_END", label="SEQ = END")
    d.or_("SEQ_END", "RESET", out="END_R", label="END or reset")
    d.nor("END_R", "BR1_OK", out="nEND_EFF", label="/END_EFF (DL-017)")
    d.inv("nEND_EFF", out="END_EFF", label="END_EFF (pre-decode force)")
    cnt = d.chip("74HC161", "step counter (next step)", CLR=V, CLK="CLK_SEQ", LOAD="nEND_EFF",
                 ENP="nSEQ1", ENT="nSEQ1", D0=V, D1=G, D2=G, D3=G)
    for i in range(4):
        d.connect(cnt, f"Q{i}", f"CNT{i}")
        d.and_(f"CNT{i}", "nEND_EFF", out=NS[i], label=f"next step address bit {i}")

    # ================================================================ IR, immediate, I/O page address
    d.module = "ir"
    d.or_("nD_IRH", "CLKD1", out="CK_IRH", label="IR_H load clock")
    d.or_("nD_IRL", "CLKD1", out="CK_IRL", label="IR_L load clock")
    irh = d.chip("74HC574", "IR_H (opcode)", OE=G, CLK="CK_IRH")
    irl = d.chip("74HC574", "IR_L (operand)", OE=G, CLK="CK_IRL")
    d.bus(irh, "D", DB); d.bus(irh, "Q", IRH)
    d.bus(irl, "D", DB); d.bus(irl, "Q", IRL)
    imm = d.chip("74HC245", "IMM -> data bus", DIR=V, OE="nBUS_IMM")
    d.bus(imm, "A", IRL); d.bus(imm, "B", DB)
    ioa = d.chip("74HC245", "I/O page address low (IR_L)", DIR=V, OE="nADDR_IO")
    d.bus(ioa, "A", IRL); d.bus(ioa, "B", AB[:8])
    ioh = d.chip("74HC245", "I/O page address high (0xFF)", DIR=V, OE="nADDR_IO")
    d.bus(ioh, "A", [V] * 8); d.bus(ioh, "B", AB[8:])
    vec = d.chip("74HC245", "VEC -> data bus (0x08, BRK; NMI 0x10 is phase 2)", DIR=V, OE="nBUS_VEC")
    d.bus(vec, "A", [G, G, G, V, G, G, G, G]); d.bus(vec, "B", DB)

    # ================================================================ A, R0-R3, shifts
    d.module = "regs"
    # register read select (RD field: OPLO, OPMID, PTRL, PTRH): 4:1 muxes, one level (bus-read path is critical)
    RS = ["RS0", "RS1", "RS2"]
    d.mux153(("RD0", "RD1"), G, (IRL[0], IRL[3], G, V), RS[0], label="read select b0 (OPLO, OPMID, PTRL, PTRH)")
    d.mux153(("RD0", "RD1"), G, (IRL[1], IRL[4], IRL[0], IRL[0]), RS[1], label="read select b1")
    d.mux153(("RD0", "RD1"), G, (IRL[2], IRL[5], V, V), RS[2], label="read select b2")
    d.chip("74HC138", "register read decode", A=RS[0], B=RS[1], C=RS[2], G1=V, G2A="nBUS_REG", G2B=G,
           Y0="nRD_R0", Y1="nRD_R1", Y2="nRD_R2", Y3="nRD_R3", Y4="nRD_XL", Y5="nRD_XH", Y6="nRD_YL", Y7="nRD_YH")
    # register write select (WR field: OPLO, OPC, PTRL, PTRH) with 157s: M = OPLO/OPC choice (one level) feeds
    # the R0-R3 write clocks, which need their select settled before the second half; P adds the pointer modes
    # (two levels) for the pointer byte loads, which are levels with a whole step to settle.
    M = ["WM0", "WM1", "WM2"]
    P = ["WP0", "WP1", "WP2"]
    for i in range(3):
        d.mux157("WR0", IRL[i], IRH[i], M[i], label=f"write select b{i}: OPLO (IR_L) / OPC (IR_H)")
    for i, k in enumerate(("WR0", IRL[0], V)):
        d.mux157("WR1", M[i], k, P[i], label=f"write select b{i}: pointer modes (PTRL/PTRH)")
    d.inv("WR1", out="nWR1", label="WR is OPLO or OPC")
    d.chip("74HC138", "register write clocks R0-R3 (second half)", A=M[0], B=M[1], C=M[2], G1="nWR1",
           G2A="nD_REG", G2B="CLKD2", Y0="CK_R0", Y1="CK_R1", Y2="CK_R2", Y3="CK_R3")
    d.inv("nD_REG", out="D_REG")
    d.nand("D_REG", P[2], out="nPTRW", label="pointer byte write (DEST=REG, index 4-7)")
    d.dec139("nPTRW", P[0], P[1], ["nLD_XL", "nLD_XH", "nLD_YL", "nLD_YH"], label="pointer byte load select (levels)")
    for r in range(4):
        q = [f"R{r}_{i}" for i in range(8)]
        reg = d.chip("74HC574", f"R{r}", OE=G, CLK=f"CK_R{r}")
        d.bus(reg, "D", DB); d.bus(reg, "Q", q)
        drv = d.chip("74HC245", f"R{r} -> data bus", DIR=V, OE=f"nRD_R{r}")
        d.bus(drv, "A", q); d.bus(drv, "B", DB)
    # A: loads only from the bus (R2-B1); 0x20 ALU A,r: operand bit 3 (w) suppresses the load
    AQ = [f"A_{i}" for i in range(8)]
    d.and_("ALU_OP", IRL[3], out="NW", label="ALU_OP: no-write bit (IR_L b3)")
    d.or_("nD_A", "NW", out="nA_EN", label="A load enable")
    d.or_("nA_EN", "CLKD1", out="CK_A", label="A load clock")
    a = d.chip("74HC574", "A (accumulator)", OE=G, CLK="CK_A")
    d.bus(a, "D", DB); d.bus(a, "Q", AQ)
    ab = d.chip("74HC245", "A -> data bus", DIR=V, OE="nBUS_A")
    d.bus(ab, "A", AQ); d.bus(ab, "B", DB)
    # SHR / ROR share one wired 245 (A >> 1); bit 7 = C AND ROR (isaac_newtoast_isa_rev3_decisions.md)
    d.nor("nBUS_ROR", "nFC", out="ROR7", label="ROR bit 7 = C AND BUS=ROR")
    d.and_("nBUS_SHR", "nBUS_ROR", out="nSHIFT_OE", label="SHR/ROR 245 enable")
    sh = d.chip("74HC245", "SHR/ROR (A >> 1) -> data bus", DIR=V, OE="nSHIFT_OE")
    d.bus(sh, "A", AQ[1:] + ["ROR7"]); d.bus(sh, "B", DB)
    sw = d.chip("74HC245", "SWAP (A nibbles) -> data bus", DIR=V, OE="nBUS_SWAP")
    d.bus(sw, "A", AQ[4:] + AQ[:4]); d.bus(sw, "B", DB)

    # ================================================================ ALU
    d.module = "alu"
    # ALU control: microcode bits or, with ALU_OP (0x20), IR_L b4 (c), b5 (inv), b7-b6 (ss)
    d.mux157("ALU_OP", "ALU_CUSE", IRL[4], "CUSE", label="ALU control: carry use")
    d.mux157("ALU_OP", "ALU_INV", IRL[5], "INV", label="ALU control: invert B")
    d.mux157("ALU_OP", "ALU_SS0", IRL[6], "SS0", label="ALU control: function b0")
    d.mux157("ALU_OP", "ALU_SS1", IRL[7], "SS1", label="ALU control: function b1")
    # step-1 invert (DL-017): SUB, SBC, CMP #imm; a 151 instead of the 153 half of SEQUENCER.md section 9
    # (same function: select IR_H b2-b0, D2 = D3 = D7 = 1, /G = /IMM1 forces Y = 0 outside the decode)
    d.chip("74HC151", "step-1 invert lookup (SUB, SBC, CMP #imm)", A=IRH[0], B=IRH[1], C=IRH[2], G="nIMM1",
           D0=G, D1=G, D2=V, D3=V, D4=G, D5=G, D6=G, D7=V, Y="INV_S1")
    d.xor("INV", "INV_S1", out="INV_B", label="B invert = microcode invert XOR step-1 invert")
    BIN = [f"BX_{i}" for i in range(8)]
    for i in range(8):
        d.xor(DB[i], "INV_B", out=BIN[i], label=f"B input invert bit {i}")
    d.nand("nD_B", "nIMM1", out="B_EN", label="B load enable = DEST=B OR IMM1")
    d.nand("B_EN", "nCLKD2", out="CK_B", label="B load clock")
    BQ = [f"B_{i}" for i in range(8)]
    b = d.chip("74HC574", "B latch", OE=G, CLK="CK_B")
    d.bus(b, "D", BIN); d.bus(b, "Q", BQ)
    # carry in = C when carry use, else the invert bit (ADD 0, SUB 1)
    d.mux157("CUSE", "INV", "FC", "CIN", label="adder carry in")
    SUM = [f"SUM_{i}" for i in range(8)]
    lo = d.chip("74HC283", "adder bits 0-3", CIN="CIN", COUT="C4")
    hi = d.chip("74HC283", "adder bits 4-7", CIN="C4", COUT="COUT")
    for i in range(4):
        d.connect(lo, f"A{i}", AQ[i]); d.connect(lo, f"B{i}", BQ[i]); d.connect(lo, f"S{i}", SUM[i])
        d.connect(hi, f"A{i}", AQ[4 + i]); d.connect(hi, f"B{i}", BQ[4 + i]); d.connect(hi, f"S{i}", SUM[4 + i])
    RES = [f"ALU_{i}" for i in range(8)]
    for i in range(8):
        an = d.and_(AQ[i], BQ[i], out=f"AND_{i}", label=f"ALU AND bit {i}")
        orr = d.or_(AQ[i], BQ[i], out=f"OR_{i}", label=f"ALU OR bit {i}")
        xo = d.xor(AQ[i], BQ[i], out=f"XOR_{i}", label=f"ALU XOR bit {i}")
        d.mux153(("SS0", "SS1"), G, (SUM[i], an, orr, xo), RES[i], label=f"ALU result select bit {i}")
    alub = d.chip("74HC245", "ALU -> data bus", DIR=V, OE="nBUS_ALU")
    d.bus(alub, "A", RES); d.bus(alub, "B", DB)

    # ================================================================ flags
    d.module = "flags"
    # FLAG field: 0 NONE, 1 EI, 2 DI, 3 CLC, 4 SEC, 5 ALU_NZC, 6 SHIFT_NZC, 7 NZ
    d.or_("FLAG0", "FLAG1", out="F01", label="FLAG b0 OR b1")
    d.and_("FLAG2", "F01", out="ZN", label="ZN: FLAG in {5,6,7} (N now, Z next step)")
    d.nand("FLAG2", "F01", out="nZN", label="/ZN")
    d.nand("FLAG1", "FLAG0", out="nF11")
    d.xor("FLAG2", "nF11", out="nCSET", label="/C update: FLAG not in {3,4,5,6}")
    d.inv("FLAG2", out="nFLAG2")
    d.xor("FLAG0", "FLAG1", out="F0X1")
    d.nand("nFLAG2", "F0X1", out="nISET", label="/I update: FLAG not in {1,2}")
    # Delayed loads (R2-B2, extended by DL-018): the result latch takes the bus at the end of a ZN step and of a
    # DEST=F step; Z loads from it in the step after a ZN step (Z_LOAD_D), and Z C N I load from it in the step
    # after a DEST=F step (F_LOAD_D). N from an ALU/shift/NZ step loads directly from bus bit 7 (241 ns path,
    # no input mux), so its DEST=F value comes in through /PRE and /CLR in the second half of the next step.
    d.ff("ZN", "CLK_PC", nq="nZLD", label="Z_LOAD_D: Z loads from the result latch in the step after ZN")
    d.ff("nD_F", "CLK_PC", q="nFLD", label="F_LOAD_D (active low): flags load from the result latch after DEST=F")
    d.nand("nZN", "nD_F", out="EN_RES", label="result latch load: ZN or DEST=F")
    d.nand("EN_RES", "nCLKD3", out="CK_RES", label="result latch clock")
    RL = [f"RL_{i}" for i in range(8)]
    rl = d.chip("74HC574", "result latch (Z source, DEST=F byte)", OE=G, CLK="CK_RES")
    d.bus(rl, "D", DB); d.bus(rl, "Q", RL)
    n01 = d.nor(RL[0], RL[1]); n23 = d.nor(RL[2], RL[3]); n45 = d.nor(RL[4], RL[5]); n67 = d.nor(RL[6], RL[7])
    a03 = d.nand(n01, n23); a47 = d.nand(n45, n67)
    d.nor(a03, a47, out="ZERO", label="result latch == 0")
    # Z: ZERO (delayed ZN) or result latch b0 (delayed DEST=F)
    d.mux157("nFLD", RL[0], "ZERO", "DZ", label="Z input (result latch b0 after DEST=F, else ZERO)")
    d.nand("nZLD", "nFLD", out="EN_Z", label="Z update (delayed ZN or delayed DEST=F)")
    d.nand("EN_Z", "nCLKD3", out="CK_Z", label="Z flag clock")
    d.ff("DZ", "CK_Z", q="FZ", nq="nFZ", label="Z flag")
    # C: 74HC151, select FLAG b0, b1 and /F_LOAD_D: 4 SEC -> 1, 5 ALU -> carry (adder only), 6 SHIFT -> A0,
    # 3 CLC -> 0; after DEST=F the result latch b1 (the FLAG field is NONE in that step: microcode rule)
    d.nor("SS0", "SS1", out="ADDSEL", label="ALU function = add")
    d.and_("COUT", "ADDSEL", out="COUT_EFF", label="carry out (logic ops clear C)")
    d.chip("74HC151", "C source select", A="FLAG0", B="FLAG1", C="nFLD", G=G,
           D0=RL[1], D1=RL[1], D2=RL[1], D3=RL[1], D4=V, D5="COUT_EFF", D6="A_0", D7=G, Y="DC")
    d.nand("nCSET", "nFLD", out="EN_C", label="C update")
    d.nand("EN_C", "nCLKD2", out="CK_C", label="C flag clock")
    d.ff("DC", "CK_C", q="FC", nq="nFC", label="C flag")
    # N: bus bit 7 on ZN steps; result latch b2 after DEST=F through /PRE, /CLR (second half, 74HC139 half
    # enabled by CLKD2 like the R0-R3 write clocks)
    d.nand("ZN", "nCLKD3", out="CK_N", label="N flag clock")
    d.dec139("CLKD2", RL[2], "nFLD", ["nN_CLR", "nN_PRE", None, None],
             label="N load after DEST=F: /CLR (b2 = 0), /PRE (b2 = 1)")
    d.ff(DB[7], "CK_N", q="FN", nq="nFN", clr="nN_CLR", pre="nN_PRE", label="N flag")
    # I: EI/DI (FLAG b0) or result latch b3 after DEST=F
    d.mux157("nFLD", RL[3], "FLAG0", "DI", label="I input (result latch b3 after DEST=F, else EI = 1, DI = 0)")
    d.nand("nISET", "nFLD", out="EN_I", label="I update")
    d.nand("EN_I", "nCLKD2", out="CK_I", label="I flag clock")
    d.ff("DI", "CK_I", q="FI", clr="nRESET", label="I flag (cleared by reset)")
    fb = d.chip("74HC245", "F -> data bus", DIR=V, OE="nBUS_F")
    d.bus(fb, "A", ["FZ", "FC", "FN", "FI", "PUSH_B", G, G, G]); d.bus(fb, "B", DB)
    # branch condition (IR_H b2-b0): 0 always, 1 Z, 2 /Z, 3 C, 4 /C, 5 N, 6 /N, 7 never (0x17 reserved)
    d.chip("74HC151", "branch condition select", A=IRH[0], B=IRH[1], C=IRH[2], G=G,
           D0=V, D1="FZ", D2="nFZ", D3="FC", D4="nFC", D5="FN", D6="nFN", D7=G, Y="COND_OK")

    # ================================================================ PC
    d.module = "pc"
    # PCL /LOAD = microcode PCL load OR step-1 branch taken (DL-017). The COND gate (bit 28) is not built:
    # bit 28 is 0 in every microcode word since DL-017 (checked by hardware/check_cpu.py).
    d.inv("nBR1", out="BR1")
    d.nand("BR1", "COND_OK", out="nL1", label="/L1: step-1 branch taken")
    d.and_("nD_PCL", "nL1", out="nLD_PCL", label="PCL /LOAD")
    d.xor("PCHC0", "PCHC1", out="PCHC_ANY", label="PCH constant page (PCHC 1 or 2; 3 is not encoded)")
    d.inv("PCHC_ANY", out="nPCHC_ANY")
    d.and_("nD_PCH", "nPCHC_ANY", out="nLD_PCH", label="PCH /LOAD")
    d.inv("nC_PC", out="C_PC", label="PC+ count enable")
    PCH_D = [f"PCHD_{i}" for i in range(8)]
    for i in range(8):
        d.mux157("PCHC_ANY", DB[i], "PCHC1" if i == 7 else G, PCH_D[i], label=f"PCH input bit {i} (bus / page)")
    PC = [f"PC{i}" for i in range(16)]
    ent = V
    for k in range(4):
        c = d.chip("74HC161", f"PC bits {4 * k}-{4 * k + 3}", CLR="nRESET", CLK="CLK_PC", ENP="C_PC", ENT=ent,
                   LOAD="nLD_PCL" if k < 2 else "nLD_PCH")
        if k < 3:
            d.connect(c, "RCO", f"PC_RCO{k}")
        src = DB if k < 2 else PCH_D
        for i in range(4):
            d.connect(c, f"D{i}", src[4 * (k % 2) + i])
            d.connect(c, f"Q{i}", PC[4 * k + i])
        ent = f"PC_RCO{k}"
    for name, nets, oe in (("PCL -> data bus", PC[:8], "nBUS_PCL"), ("PCH -> data bus", PC[8:], "nBUS_PCH")):
        x = d.chip("74HC245", name, DIR=V, OE=oe)
        d.bus(x, "A", nets); d.bus(x, "B", DB)
    for name, nets, ab in (("PC -> address low", PC[:8], AB[:8]), ("PC -> address high", PC[8:], AB[8:])):
        x = d.chip("74HC245", name, DIR=V, OE="nADDR_PC")
        d.bus(x, "A", nets); d.bus(x, "B", ab)

    # ================================================================ X, Y pointers
    d.module = "ptr"
    # PTR+ counts the pointer selected by IR_L b0: ENP = PTR+ on all eight 161s, ENT of the low stage = select
    d.inv(IRL[0], out="nIRL0", label="pointer select (IR_L b0 = 1: Y)")
    d.inv("nC_PTR", out="C_PTR", label="PTR+ count enable")
    d.or_("nADDR_PTR", IRL[0], out="nXA_OE", label="X -> address bus")
    d.or_("nADDR_PTR", "nIRL0", out="nYA_OE", label="Y -> address bus")
    for p, sel, oe in (("X", "nIRL0", "nXA_OE"), ("Y", IRL[0], "nYA_OE")):
        Q = [f"{p}{i}" for i in range(16)]
        ent = sel
        for k in range(4):
            byte = f"{p}{'L' if k < 2 else 'H'}"
            c = d.chip("74HC161", f"{p} bits {4 * k}-{4 * k + 3}", CLR=V, CLK="CLK_PTR", ENP="C_PTR", ENT=ent,
                       LOAD=f"nLD_{byte}")
            if k < 3:
                d.connect(c, "RCO", f"{p}_RCO{k}")
            for i in range(4):
                d.connect(c, f"D{i}", DB[4 * (k % 2) + i])
                d.connect(c, f"Q{i}", Q[4 * k + i])
            ent = f"{p}_RCO{k}"
        for half, nets in (("L", Q[:8]), ("H", Q[8:])):
            x = d.chip("74HC245", f"{p}{half} -> data bus", DIR=V, OE=f"nRD_{p}{half}")
            d.bus(x, "A", nets); d.bus(x, "B", DB)
        for half, nets, ab in (("low", Q[:8], AB[:8]), ("high", Q[8:], AB[8:])):
            x = d.chip("74HC245", f"{p} -> address {half}", DIR=V, OE=oe)
            d.bus(x, "A", nets); d.bus(x, "B", ab)

    # ================================================================ SP (74HC193, async load, ripple carry)
    d.module = "sp"
    d.or_("nC_SPP", "CLKD1", out="SP_UP", label="SP+ count pulse (rises at the step edge)")
    d.nand("COUNT2", "nCLKD3", out="SP_DN", label="SP- count pulse (COUNT = 4)")
    d.or_("nD_SPL", "CLKD2", out="nLD_SPL", label="SPL load pulse (second half)")
    d.or_("nD_SPH", "CLKD2", out="nLD_SPH", label="SPH load pulse (second half)")
    SP = [f"SP{i}" for i in range(16)]
    up, dn = "SP_UP", "SP_DN"
    for k in range(4):
        c = d.chip("74HC193", f"SP bits {4 * k}-{4 * k + 3}", CLR=G, UP=up, DOWN=dn,
                   LOAD="nLD_SPL" if k < 2 else "nLD_SPH")
        if k < 3:
            d.connect(c, "CO", f"SP_CO{k}"); d.connect(c, "BO", f"SP_BO{k}")
        for i in range(4):
            d.connect(c, f"D{i}", DB[4 * (k % 2) + i])
            d.connect(c, f"Q{i}", SP[4 * k + i])
        up, dn = f"SP_CO{k}", f"SP_BO{k}"
    for half, nets, ab in (("low", SP[:8], AB[:8]), ("high", SP[8:], AB[8:])):
        x = d.chip("74HC245", f"SP -> address {half}", DIR=V, OE="nADDR_SP")
        d.bus(x, "A", nets); d.bus(x, "B", ab)

    # ================================================================ memory and ports
    d.module = "mem"
    rom = d.chip("SST39SF010A", "program ROM 0x0000-0x7FFF", CE=AB[15], OE="nBUS_MEM", WE=V,
                 A15="ROM_A15", A16="ROM_A16")   # image select jumpers (DL-028), below
    rom.rom = "program"
    # RAM /CE is tied low; A15 and PORT gate /OE and /WE in one 74HC10 level, so a pointer read pays tAA from
    # the address, not an inverter plus tACE (timing_b2.py DL-018 rows)
    ram = d.chip("CS18LV02565", "RAM 0x8000-0xFFFF", CE=G, OE="nRAM_OE", WE="nRAM_WE")
    for c in (rom, ram):
        for i in range(15):
            d.connect(c, f"A{i}", AB[i])
        for i in range(8):
            d.connect(c, f"DQ{i}", DB[i])
    # PORT = ADDR=IO AND k < 0x20 (DL-016); ports 0x10-0x1F are reserved and not decoded
    d.or_(IRL[7], IRL[6], out="K76")
    d.or_("K76", IRL[5], out="KHI", label="k >= 0x20")
    d.nor("nADDR_IO", "KHI", out="PORT", label="PORT (DL-016)")
    d.inv("PORT", out="nPORT")
    d.inv("nBUS_MEM", out="BUS_MEM")
    d.nand3("BUS_MEM", "nPORT", AB[15], out="nRAM_OE", label="RAM /OE = BUS=MEM AND A15 AND NOT PORT")
    d.or_("nD_MEMW", "CLKD2", out="nWR_PULSE", label="write pulse (second half)")
    d.inv("nWR_PULSE", out="WR_P")
    d.nand3("WR_P", "nPORT", AB[15], out="nRAM_WE", label="RAM /WE = write pulse AND A15 AND NOT PORT")
    d.or_(IRL[3], IRL[4], out="nP_LO", label="ports 0x00-0x07")
    d.or_("nPORT", IRL[4], out="nP_HI", label="ports 0x08-0x0F")
    PR = [f"nPR{i}" for i in range(8)]
    PW = [f"nPW{i}" for i in range(16)]
    # reads: one 138, IR_L b3 not decoded: /PRk serves ports k and k + 8 (read ports 6 DDATA, 7 STATUS, 9 KCOL,
    # A JOY, D JOY2 land on /PR6, /PR7, /PR1, /PR2, /PR5; reads of write-only or reserved ports are undefined)
    d.chip("74HC138", "port read select (k and k + 8)", A=IRL[0], B=IRL[1], C=IRL[2], G1="PORT", G2A="nBUS_MEM",
           G2B=IRL[4], **{f"Y{i}": PR[i] for i in range(8)})
    d.chip("74HC138", "port write strobe 0-7", A=IRL[0], B=IRL[1], C=IRL[2], G1="PORT", G2A="nWR_PULSE",
           G2B="nP_LO", **{f"Y{i}": PW[i] for i in range(8)})
    d.chip("74HC138", "port write strobe 8-15", A=IRL[0], B=IRL[1], C=IRL[2], G1=IRL[3], G2A="nWR_PULSE",
           G2B="nP_HI", **{f"Y{i}": PW[8 + i] for i in range(8)})
    for n in PR:
        d.external(n, "I/O connector: port read select, ports k and k + 8 (device 245 /OE)")
    for n in PW:
        d.external(n, "I/O connector: port write strobe (rising edge = data valid)")
    for n in DB:
        d.pull(n, "up", "data bus pull-up (10k SIP): defined level when no source drives")
        d.external(n, "I/O connector: data bus")
    # program ROM image select (DL-028): flash A16 A15 pick one of four 32 KB images (image n at 0x8000 x n in
    # the chip). 10k pull-up per line: no jumper = 1, so with no jumpers the CPU runs image 3 (the system ROM);
    # a jumper wire from the line to GND makes it 0. Declared after the data bus pulls so DB0-DB7 keep their SIP.
    for n, pin in (("ROM_A15", "A15 (image bit 0)"), ("ROM_A16", "A16 (image bit 1)")):
        d.pull(n, "up", f"program ROM {pin}: open = 1")
        d.external(n, f"image select jumper: wire from U131 {pin} to GND = 0, open = 1 (10k pull-up); "
                      "move it only with power off or RESET held")
    d.external("RESET", "I/O connector: RESET (active high, synchronous)")

    # ================================================================ LEDs (DL-004: always-driven outputs only)
    leds = d.led_groups = []
    leds += [(f"pipeline {c} (control bits {8 * c}-{8 * c + 7})", CTRL[8 * c:8 * c + 8], "R") for c in range(4)]
    # colours fit the 12-01 order (97 red, 62 green, 36 yellow): 96 / 60 / 36 used. The pre-decoded ADDR
    # register has no LEDs: the ADDR field already shows on pipeline register 1 (bits 8-9).
    leds += [("step counter (next step)", [f"CNT{i}" for i in range(4)], "Y"),
             ("IR_H", IRH, "Y"), ("IR_L", IRL, "Y"),
             ("A", AQ, "R"), ("B latch", BQ, "G"),
             ("flags Z C N I", ["FZ", "FC", "FN", "FI"], "G")]
    leds += [(f"R{r}", [f"R{r}_{i}" for i in range(8)], "G") for r in range(4)]
    leds += [("X", [f"X{i}" for i in range(16)], "G"), ("Y", [f"Y{i}" for i in range(16)], "R"),
             ("PC", PC, "R"), ("SP", SP, "Y")]
    # tri-state buses through one always-enabled 245 each (DL-004)
    for name, nets in (("data bus", DB), ("address bus low", AB[:8]), ("address bus high", AB[8:])):
        bl = [f"LED_{name.replace(' ', '_')}_{i}" for i in range(8)]
        x = d.chip("74HC245", f"LED buffer: {name}", module="mem", DIR=V, OE=G)
        d.bus(x, "A", nets); d.bus(x, "B", bl)
        leds.append((name, bl, "R"))
    return d


def design():
    d = build()
    d.materialize_passives()
    problems = d.finalize(MODULES)
    return d, problems


if __name__ == "__main__":
    d, problems = design()
    print(f"{len(d.chips)} chips, {len(d.nets)} nets")
    for p in problems:
        print("  -", p)
