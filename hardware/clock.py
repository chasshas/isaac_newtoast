"""Clock module and control panel netlist for the first machine, exhibition 1 (DL-019, accepted 2026-12-07).

Source of truth for the clock module wiring. `python3 hardware/check_clock.py` simulates it together with the
CPU board netlist (hardware/cpu.py); `python3 hardware/report.py` writes the wire list and parts count.

What it does (DL-002, DL-004, DL-006, SEQUENCER.md section 6 ISTART, DL-018 reset):
- Two clock sources: the 4 MHz can oscillator (FAST) and an NE555 astable with the knob (SLOW, two ranges).
  A glitch-free 2:1 switch (two 74HC74 per side, each side clocked on the falling edge of its own source)
  makes the timebase TB. In STEP mode the switch always takes FAST, so a step press never waits for the 555.
- CLK = TB OR /EN. EN comes from flip-flops clocked by the rising edge of TB and settles while TB is still high,
  so CLK never gets a short pulse: when the CPU stops, CLK stays HIGH (first half of a step, nothing written),
  and every run starts and ends on a whole step.
- RUN/STEP toggle, STEP button (one step per press), INSTRUCTION STEP button (run until the CPU is in fetch step 1
  of the next instruction: the step that ends is FETCH0, seen through ISTART = /D_IRH), RESET button.
- Switching RUN -> STEP finishes the current instruction (stops in fetch step 1, like an instruction step).
- Buttons are debounced by sampling: a 16-bit 74HC161 divider of the oscillator gives DCLK = 4 MHz / 65536
  (61 Hz, 16.4 ms), longer than the contact bounce; no 74HC14 and no RC. Panel lines have 1k pull-ups (fast
  edges for the HC inputs, Δt/Δv 500 ns) and switches to GND; the toggles are SPDT with both throws used.
- Reset (changes the CPU board, DL-019): the debounced button drives the CPU reset synchronizer's D input
  (RST_REQ) and its /PRE (nRST_REQ), so RESET asserts at once (also with the clock stopped or at 0.7 Hz) and
  releases on a clock edge. RESET also starts the clock (EN), and the CPU then stops in fetch step 1 of the
  instruction at 0x0000 when the panel is in STEP mode.

Not in this netlist (no pinout datasheet in tests/datasheets/, see DL-019): the NE555 and its RC parts, the
4 MHz oscillator can, the switches and the knob; their nets are externals (OSC, CK555, nBTN_*, nSW_*).
No power-on reset (needs a Schmitt input: 74HC14 is on the order, its datasheet is not saved yet).
Status: accepted by the owner 2026-12-07 (DL-019), not built.
"""
from netlist import Design

V, G = "VCC", "GND"
MODULES = ["clk_div", "clk_sel", "clk_gate"]


def build(d=None, fast_src="OSC", dclk_bit=15):
    """Add the clock module to design `d` (a new Design if None).

    fast_src: "OSC" (4 MHz, default) or "DIV2" (2 MHz from divider bit 0, exact 50 % duty: a jumper wire on
    the breadboard, for the bench clock sweep). dclk_bit: divider bit used as the debounce clock; 15 on the
    board (61 Hz). check_clock.py also builds it with a low bit so the simulation runs in reasonable time.
    """
    own = d is None
    if own:
        d = Design("clock module")
        d.order = MODULES
    else:
        d.order = list(getattr(d, "order", [])) + MODULES

    # ================================================================ oscillator, divider, debounce
    d.module = "clk_div"
    d.external("OSC", "4 MHz can oscillator output (order: OSC 4M HALF; pinout, output levels and duty cycle not "
                      "from a saved datasheet: UNVERIFIED). Also clocks the tone generator on the I/O board (DL-020)")
    stages = (dclk_bit // 4) + 1
    if fast_src == "DIV2":
        stages = max(stages, 1)
    ent = V
    for k in range(stages):
        c = d.chip("74HC161", f"oscillator divider bits {4 * k}-{4 * k + 3}", CLR=V, CLK="OSC", LOAD=V, ENP=V, ENT=ent,
                   D0=G, D1=G, D2=G, D3=G)
        for i in range(4):
            b = 4 * k + i
            if b == dclk_bit:
                d.connect(c, f"Q{i}", "DCLK")
            elif b == 0 and fast_src == "DIV2":
                d.connect(c, "Q0", "CK2M")
        if k < stages - 1:
            d.connect(c, "RCO", f"DIV_RCO{k}")
            ent = f"DIV_RCO{k}"
    if stages >= 3:
        d.external("DIV_RCO1", "OSC / 256 clock enable (one OSC period in 256), used by the tone generator "
                               "on the I/O board (DL-020: replaces its own two 74HC161 prescaler stages, DL-006)")
    # panel lines: switch to GND, 1k pull-up (fast rising edge for the HC input)
    for n, what in (("nBTN_RST", "RESET button (tact, to GND when pressed)"),
                    ("nBTN_STEP", "STEP button (tact)"),
                    ("nBTN_IST", "INSTRUCTION STEP button (tact)"),
                    ("nSW_RUN", "RUN/STEP toggle (SPDT, common to GND): low in RUN"),
                    ("nSW_STEP", "RUN/STEP toggle: low in STEP"),
                    ("nSW_FAST", "FAST/SLOW toggle (SPDT, common to GND): low in FAST"),
                    ("nSW_SLOW", "FAST/SLOW toggle: low in SLOW")):
        d.pull(n, "up", "panel line, 1k so the rising edge is fast enough for an HC input", ohms=1_000)
        d.external(n, f"control panel: {what}")
    # debounce by sampling at DCLK (period longer than the contact bounce)
    d.ff("nBTN_RST", "DCLK", q="nRST_REQ", nq="RST_REQ", label="debounce: RESET")
    d.ff("nBTN_STEP", "DCLK", q="nSTEP_DB", label="debounce: STEP")
    d.ff("nBTN_IST", "DCLK", q="nIST_DB", label="debounce: INSTRUCTION STEP")
    d.external("RST_REQ", "to the CPU board: reset synchronizer D (active high)")
    d.external("nRST_REQ", "to the CPU board: reset synchronizer /PRE (active low, asserts RESET at once)")

    # ================================================================ glitch-free source switch
    d.module = "clk_sel"
    d.external("CK555", "NE555 astable output (knob RV24 1M + 1k, R1 1k, 10 nF + switched 1 uF: about 0.7 Hz-48 kHz, "
                        "DL-002). Output high level vs HC VIH not verified (no NE555 datasheet saved)")
    fast = "OSC" if fast_src == "OSC" else "CK2M"
    d.inv(fast, out="nCKF", label="fast source inverted (switch flip-flops clock on its falling edge)")
    d.inv("CK555", out="nCK5", label="555 inverted (switch flip-flops clock on its falling edge)")
    # fast wanted: not in SLOW, or not in RUN (STEP mode always steps from the oscillator)
    d.or_("nSW_SLOW", "nSW_RUN", out="FAST_WANT", label="fast wanted: FAST position or STEP mode")
    d.and_("FAST_WANT", "nSEN", out="FREQ", label="fast request (slow side off)")
    d.ff("FREQ", "nCKF", q="FA1", label="fast enable sync 1")
    d.ff("FA1", "nCKF", q="FEN", nq="nFEN", label="fast enable sync 2")
    d.nand3("nSW_FAST", "nSW_STEP", "nFEN", out="nSREQ", label="/slow request: SLOW, RUN and fast side off")
    d.ff("nSREQ", "nCK5", q="SA1", label="slow enable sync 1 (inverted)")
    d.ff("SA1", "nCK5", q="nSEN", nq="SEN", label="slow enable sync 2 (inverted)")
    d.nand(fast, "FEN", out="TB_A", label="fast source gate")
    d.nand3("CK555", "SEN", V, out="TB_B", label="555 gate")
    d.nand("TB_A", "TB_B", out="TB", label="timebase TB")

    # ================================================================ run control and clock gate (TB domain)
    d.module = "clk_gate"
    d.external("nD_IRH", "from the CPU board: ISTART = DEST decode IR_H (low in fetch step 0)")
    d.external("RESET", "from the CPU board: RESET (synchronizer Q, active high)")
    # step: one TB period per press (edge detect on the debounced level)
    d.ff("nSTEP_DB", "TB", q="P1", label="STEP sync")
    d.ff("P1", "TB", nq="nP2", label="STEP previous")
    d.or_("P1", "nP2", out="nSP", label="/step pulse: pressed now, released before")
    # instruction step: edge detect, then IRUN until the step that ends is FETCH0
    d.ff("nIST_DB", "TB", q="Q1", label="INSTRUCTION STEP sync")
    d.ff("Q1", "TB", nq="nQ2", label="INSTRUCTION STEP previous")
    d.or_("Q1", "nQ2", out="nIP", label="/instruction-step pulse")
    d.inv("RESET", out="nRESET_IN", label="RESET inverted")
    d.nand3("nSW_RUN", "nIP", "nRESET_IN", out="IRUN_SET", label="RUN position, instruction-step pulse or RESET")
    d.inv("IRUN_SET", out="nIRUN_SET")
    d.nand("IRUN", "nD_IRH", out="nIRUN_KEEP", label="/keep running: running and the step that ends is not FETCH0")
    d.nand("nIRUN_SET", "nIRUN_KEEP", out="IRUN_D", label="IRUN next")
    d.ff("IRUN_D", "TB", q="IRUN", nq="nIRUN", label="IRUN: clock runs (RUN, instruction step, reset)")
    d.and_("nSP", "nIRUN", out="nEN", label="/clock enable: no step pulse and not running")
    d.or_("TB", "nEN", out="CLK", label="CPU clock: TB when enabled, held high when stopped")
    d.external("CLK", "to the CPU board: master clock (clock distribution, BB1)")
    return d


def design(**kw):
    d = build(**kw)
    d.materialize_passives()
    problems = d.finalize(MODULES)
    return d, problems


if __name__ == "__main__":
    d, problems = design()
    ics = [c for c in d.chips if not c.ptype.startswith(("LED", "SIP", "R1"))]
    print(f"{len(ics)} ICs, {len(d.chips) - len(ics)} passives, {len(d.nets)} nets")
    for p in problems:
        print("  -", p)
