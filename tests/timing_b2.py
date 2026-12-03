#!/usr/bin/env python3
"""Timing check, rev 4 (R2-B1, R2-B2, R3-B1, R3-S1, R3-S4).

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
