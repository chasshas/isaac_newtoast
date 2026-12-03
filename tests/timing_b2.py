#!/usr/bin/env python3
"""Timing check, rev 4 (R2-B1, R2-B2, R3-B1, R3-S1, R3-S4, DL-011, DL-014).

Delays: TI SN74HC family, VCC 4.5 V, -40..85 C MAX column, CL 50 pF unless a
row says otherwise. Datasheet text in tests/datasheets/. Rows marked
UNVERIFIED come from a speed grade or a review, not from a saved datasheet.
Phase rule (rev 4, 2026-12-03): data-bus source enables (BUS decode, register
read select) are NOT phase-gated; they drive for the whole step. Write strobes
(WE, port strobes), counter clocks and register load clocks ARE qualified
with the second half of the step.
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
C_PATH = [("574 CLK->Q (B latch)", 45, "sn74hc574"), ("283 An/Bn->COUT (low)", 49, "cd74hc283"),
          ("283 CIN->COUT (high)", 49, "cd74hc283"), ("153 C-source select (COUT/A0/bus/0)", 38, "sn74hc153"),
          ("74HC74 setup (C)", 25, "sn74hc74")]
Z_NEXT = [("574 CLK->Q (result latch)", 45, "sn74hc574"), ("74HC02 NOR2", 23, "sn74hc02"),
          ("74HC00 NAND2", 23, "sn74hc00"), ("74HC02 NOR2", 23, "sn74hc02"),
          ("157 Z input select A/B->Y", 38, "sn74hc157"),
          ("74HC74 setup (Z)", 25, "sn74hc74")]

# ---------------------------------------------------------------- memory (R3-B1, fixes 1+2)
# Fix 1: ADDR field decoded BEFORE the pipeline register -> address-source enables come from a 574.
# Fix 2: flash /CE = A15; RAM /CE = NOT A15 (one gate); I/O hole gates RAM /OE and /WE, not /CE.
ADDR_VALID = [("574 CLK->Q (pre-decoded ADDR enables)", 45, "sn74hc574"),
              ("245 OE->address bus (ten)", 58, "sn74hc245")]
RAM_READ = ADDR_VALID + [("74HC00 as inverter, RAM /CE", 23, "sn74hc00"),
                         ("CS18LV02565-70 tACE (CE valid -> data)", 70, "cs18lv02565"),
                         ("574 setup (destination)", 25, "sn74hc574")]
FLASH_READ = ADDR_VALID + [("SST39SF010A-55 TAA", 55, "sst39sf010a"),
                           ("574 setup (destination)", 25, "sn74hc574")]
# I/O: address set up one step earlier (LD/ST [IO:k] = 4 steps), so only the strobe path counts
IO_READ = [("574 CLK->Q (pipeline)", 45, "sn74hc574"), ("138 port read select A->Y", 45, "sn74hc138"),
           ("device 245 OE->bus (ten)", 58, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]
# ---------------------------------------------------------------- DL-011 ALU A,[p] (amended 2026-12-03)
# First instruction that reads memory into the B latch, which loads through the 74HC86.
# 4-step form (read step right after the address-source change): NOT USED, shown for the record.
ALU_MEM_4STEP = RAM_READ[:-1] + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
ALU_MEM_4STEP_150 = ([ADDR_VALID[0], ("245 OE->address bus (ten) @150 pF", 67, "sn74hc245")]
                     + ALU_MEM_4STEP[2:])
# 5-step form (used): ADDR=PTR in a setup step, so address, RAM /CE (tACE) and the I/O-hole decode
# settle a full step before the read step. In the read step only BUS=MEM -> RAM /OE -> tOE counts.
# /OE gating model (R3-B1 fix 2, "the I/O hole gates RAM /OE and /WE"): RAM /OE = /MEMRD OR HOLE.
# The BUS 138 gives /MEMRD active low; with only 74HC00/02 (saved datasheets) that is two gate levels:
# NOR2(/MEMRD, HOLE) = OE (active high), then a 74HC00 inverter. HOLE is assumed settled in the setup step.
ALU_MEM_5STEP = [("574 CLK->Q (pipeline BUS field)", 45, "sn74hc574"),
                 ("138 A->Y (BUS decode, /MEMRD)", 45, "sn74hc138"),
                 ("74HC02 NOR2 (/MEMRD, I/O hole) -> OE", 23, "sn74hc02"),
                 ("74HC00 as inverter -> RAM /OE", 23, "sn74hc00"),
                 ("CS18LV02565-70 tOE (OE valid -> data)", 50, "cs18lv02565"),
                 ("86 invert B", 25, "sn74hc86"),
                 ("574 setup (B latch)", 25, "sn74hc574")]
# I/O page (0xFF00-0xFF1F) read through a pointer. The old 3-step LD A,[p] (0x50/0x51, no setup step) is shown
# for the record; since DL-014 option (a) (owner decision 2026-12-03) LD A,[p] has an address-setup step.
# The I/O-hole decode circuit is not designed yet. Model: A15-A8 all ones by NAND2 -> NOR2 -> NAND2
# (3 gate levels) into a port-select 138 enable; A7-A5 zero on the other enables (in parallel, shorter).
IO_HOLE_DECODE = [("74HC00 NAND2 (A15..A8 pairs)", 23, "sn74hc00"), ("74HC02 NOR2", 23, "sn74hc02"),
                  ("74HC00 NAND2 -> /HOLE", 23, "sn74hc00")]
IO_PTR_READ = ADDR_VALID + IO_HOLE_DECODE + [("138 enable->Y (port read select)", 39, "sn74hc138"),
                                             ("device 245 OE->bus (ten)", 58, "sn74hc245"),
                                             ("574 setup (A)", 25, "sn74hc574")]
# Lower bound: the whole hole decode as one gate level (not buildable with 2-input gates for 11 bits).
IO_PTR_READ_MIN = ADDR_VALID + IO_HOLE_DECODE[-1:] + IO_PTR_READ[-3:]
IO_PTR_ALU_4STEP = IO_PTR_READ[:-1] + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
IO_PTR_ALU_5STEP = IO_READ[:-1] + [("86 invert B", 25, "sn74hc86"), ("574 setup (B latch)", 25, "sn74hc574")]
# ---------------------------------------------------------------- DL-014: LD r,[p] / [p+], TSTV [IO:k]
# Both have an address-setup step, so the read step sees only the read-enable path (same /OE model as above).
# Destination: register file 574 (R0-R3) or, for XL..YH, the pointer counter's parallel load
# (SN74HC161 tsu A-D before CLK 38 ns at 4.5 V, -40..85 C; /LOAD tsu 34 ns is on the decode path, not the data path).
MEM_TO_REG_SET_UP = ALU_MEM_5STEP[:5] + [("574 setup (register R0-R3)", 25, "sn74hc574")]
MEM_TO_PTR_SET_UP = ALU_MEM_5STEP[:5] + [("161 tsu A-D (pointer byte XL..YH, parallel load)", 38, "sn74hc161")]
MEM_TO_FLAGS_SET_UP = ALU_MEM_5STEP[:5] + [("74HC74 setup (N; Z via result latch 574 setup, same figure)", 25, "sn74hc74")]
PORT_TO_FLAGS = IO_READ[:-1] + [("74HC74 setup (N)", 25, "sn74hc74")]
# Tables in flash read through a pointer: flash /CE = A15 settled in the setup step; flash /OE gating assumed
# to be the same two gate levels as RAM /OE (conservative: the flash needs no I/O-hole term).
FLASH_TO_REG_SET_UP = ALU_MEM_5STEP[:2] + [("74HC02 NOR2 (assumed flash /OE gating, level 1)", 23, "sn74hc02"),
                                           ("74HC00 as inverter -> flash /OE (assumed, level 2)", 23, "sn74hc00"),
                                           ("SST39SF010A-55 TOE (OE valid -> data)", 35, "sst39sf010a"),
                                           MEM_TO_PTR_SET_UP[-1]]
# Existing paths into the pointer counters (found with the 161 datasheet, 2026-12-03):
# POP p (0x67) reads the low byte right after the address source switches to SP (no setup step).
POP_P_TO_PTR = RAM_READ[:-1] + [MEM_TO_PTR_SET_UP[-1]]
POP_P_TO_PTR_150 = [ADDR_VALID[0], ("245 OE->address bus (ten) @150 pF", 67, "sn74hc245")] + POP_P_TO_PTR[2:]
# LD XL..YH,[IO:k] (0x6C-0x6F) from a port, address set up one step earlier.
PORT_TO_PTR = IO_READ[:-1] + [MEM_TO_PTR_SET_UP[-1]]
# Port write select vs the 2nd-half write strobe (R3-S3: a phase-qualified strobe needs its decoded select settled
# before the phase starts, i.e. by HALF = 125 ns).
# [IO:k] stores (setup step): address and I/O-hole decode settled in the previous step; only the pipeline -> 138 path.
IO_WRITE_SELECT = [("574 CLK->Q (pipeline)", 45, "sn74hc574"), ("138 port write select A->Y", 45, "sn74hc138")]
# Pointer stores (0x52/0x53, 0x58/0x59) and SP pushes (0x19 0x1A 0x60 0x62 0x64 0x66 0xFE, interrupt entry) switch
# the address source in the write step itself: the I/O-hole decode settles inside the strobe window (211 ns) and can
# glitch during the address change. DL-015 (w2): port write strobes are also qualified with the ADDR=IO enable, so
# these stores never strobe a port; the row below is informational only.
PTR_WRITE_SELECT = ADDR_VALID + IO_HOLE_DECODE + [("138 enable->Y (port write select)", 39, "sn74hc138")]
# DL-015 (w2): the ADDR=IO enable must be valid before the 2nd-half strobe and stays stable for the whole step.
# Same pre-decoded ADDR enables as ADDR_VALID (one 574 output). If it were decoded after the pipeline register
# instead, one 138 level adds 45 ns: 90/125, still a pass.
ADDR_IO_ENABLE = [ADDR_VALID[0]]
WRITE_DATA = [("574 CLK->Q (pipeline)", 45, "sn74hc574"), ("138 BUS decode A->Y", 45, "sn74hc138"),
              ("245 OE->bus (A drives data)", 58, "sn74hc245"),
              ("CS18LV02565-70 tDW data to end of write", 30, "cs18lv02565")]

# ---------------------------------------------------------------- SRAM write (CS18LV02565-70 datasheet rev 2.8)
# WE = MEM_W decoded line AND second half of the step: starts at 125 (+ gate), ends at the step edge (+ gate).
WE_GATE = 23          # 74HC00 tpd max, used for the WE qualification gate
ADDR_AT = 45 + 58     # address valid (pre-decoded ADDR enable)
CE_AT = ADDR_AT + 23  # RAM /CE = NOT A15
DATA_AT = 45 + 45 + 58
SRAM_WRITE = [  # (name, available ns, required ns)
    ("tAS address setup before WE start", HALF + 0 - ADDR_AT, 0),
    ("tAW address valid to end of write", BUDGET - ADDR_AT, 70),
    ("tCW chip select to end of write", BUDGET - CE_AT, 70),
    ("tWP write pulse width (2nd half, gate skew)", HALF - WE_GATE, 50),
    ("tDW data valid to end of write", BUDGET - DATA_AT, 30),
]

# ---------------------------------------------------------------- heavy bus (R3-S1)
# ~17 tri-state drivers + ~30 inputs: > 150 pF. SN74HC245 150 pF table: tpd 34, ten 67 (SCLS131F).
ALU_TO_A_150 = ALU_TO_A_BUS[:4] + [("245 A->B tpd @150 pF", 34, "sn74hc245"), ("574 setup (A)", 25, "sn74hc574")]
REG_TO_B_150 = REG_SELECT + [("245 OE->bus (ten) @150 pF", 67, "sn74hc245")] + REG_TO_B[-2:]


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
    res["io_read"] = show("I/O read (address set up one step earlier)", IO_READ, BUDGET)
    res["io_write_select"] = show("[IO:k] store: port write select settled before 2nd-half strobe",
                                  IO_WRITE_SELECT, HALF)
    res["addr_io_enable"] = show("DL-015 ADDR=IO enable for port write strobes settled before 2nd-half strobe",
                                 ADDR_IO_ENABLE, HALF)
    print("INFORMATIONAL (DL-015: port strobe gated off by ADDR=IO, no port write): pointer store / SP push")
    show("  port write select settled before 2nd-half strobe", PTR_WRITE_SELECT, HALF)
    print("\n-- DL-011 ALU A,[p] / [p+] (0x22/0x23): memory -> 86 -> B latch --")
    res["alu_mem_to_B"] = show("RAM -> 86 -> B latch, address already set up (5-step form, used)",
                               ALU_MEM_5STEP, BUDGET)
    print("  /OE model: RAM /OE = /MEMRD OR HOLE, 2 gate levels (74HC02 + 74HC00); HOLE settled in the setup step.")
    print("  RAM /CE (NOT A15) and the address are valid from the setup step, so tACE/tAA are not in this path.")
    print("  RAM tOE is quoted at the datasheet AC test load; data-bus loading beyond it is not modelled.")
    print("  Same path: DL-012 ALU A,[IO:k] on fast RAM (k >= 0x20), which has the setup step too.")
    print("\n-- DL-014: LD r,[p] / [p+] (0x78-0x87), TSTV [IO:k] (0x48), address set up one step earlier --")
    res["dl014_mem_to_reg"] = show("RAM -> register R0-R3 (LD r,[p] / [p+])", MEM_TO_REG_SET_UP, BUDGET)
    res["dl014_mem_to_ptr"] = show("RAM -> pointer byte XL..YH (LD r,[p] / [p+], 161 load)", MEM_TO_PTR_SET_UP, BUDGET)
    res["dl014_flash_to_reg"] = show("flash -> pointer byte (LD r,[p] on a ROM table, worst destination)",
                                     FLASH_TO_REG_SET_UP, BUDGET)
    res["dl014_mem_to_flags"] = show("fast RAM -> N/Z flags (TSTV [IO:k], k >= 0x20)", MEM_TO_FLAGS_SET_UP, BUDGET)
    res["dl014_port_to_flags"] = show("port -> N/Z flags (TSTV [IO:k], k < 0x20)", PORT_TO_FLAGS, BUDGET)
    print("  LD r,[p] into a port through a pointer reads like the 0x68-0x6F I/O row (173 ns): the setup step covers it.")
    print("INFORMATIONAL (not used; shows why the setup step exists, not a required pass):")
    show("  RAM -> 86 -> B latch after address change (4-step form)", ALU_MEM_4STEP, BUDGET)
    show("  same, address bus @150 pF", ALU_MEM_4STEP_150, BUDGET)
    print("\n-- LD A,[p] / [p+] (0x50/0x51), 4 steps with an address-setup step (DL-014 option a) --")
    res["ld_a_p_ram"] = show("RAM -> A, address set up one step earlier", MEM_TO_REG_SET_UP, BUDGET)
    res["ld_a_p_port"] = show("port -> A through a pointer, address set up one step earlier", IO_READ, BUDGET)
    print("INFORMATIONAL (old 3-step forms, replaced; not a required pass): I/O page read through a pointer")
    print("  hole decode not designed yet; model = 3 x 2-input gate levels into the port-select 138 enable")
    show("  LD A,[p] old 3-step form (no setup step) after address change", IO_PTR_READ, BUDGET)
    show("  same, lower bound (hole decode = 1 gate level)", IO_PTR_READ_MIN, BUDGET)
    show("  ALU A,[p] 4-step form (not used) after address change", IO_PTR_ALU_4STEP, BUDGET)
    show("  ALU A,[p] 5-step form (used), address set up one step earlier", IO_PTR_ALU_5STEP, BUDGET)
    print("\n-- existing loads into the pointer counters (SN74HC161 data setup 38 ns) --")
    res["pop_p_to_ptr"] = show("POP p: RAM -> XL/YL after address change to SP", POP_P_TO_PTR, BUDGET)
    res["pop_p_to_ptr_150pF"] = show("same, address bus @150 pF", POP_P_TO_PTR_150, BUDGET)
    res["port_to_ptr"] = show("LD XL..YH,[IO:k] from a port (setup step)", PORT_TO_PTR, BUDGET)
    print("\n-- heavy data bus (>150 pF): required, near-zero margin --")
    res["alu_to_A_150pF"] = show("step N+1 @150 pF", ALU_TO_A_150, BUDGET)
    res["reg_to_B_150pF"] = show("register -> B latch @150 pF", REG_TO_B_150, BUDGET)
    print("\nAll rows from saved datasheets (tests/datasheets/). SRAM figures are 0..70 C (commercial part).")
    print("Breadboard wiring capacitance is not included. The bench clock sweep decides.")
    bad = [k for k, v in res.items() if not v]
    print("result:", "PASS" if not bad else f"FAIL {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
