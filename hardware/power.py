"""Power distribution for the first machine, exhibition 1 (DL-023, accepted by the owner 2026-12-07).

Source of truth for the AC wiring, the 5 V tree (trunk, distribution board, branches, breadboard rail links) and
the load model used by `hardware/check_power.py` and `hardware/report.py` (`build/hw/power_wirelist.md`,
`power_budget.md`).

    mains -> AC inlet JR-101-1FR (switch, 5x20 fuse) -> LRS-50-5 (terminals 1 AC/L, 2 AC/N, 3 FG)
    LRS-50-5 terminals 5 +V / 4 -V -> 18 AWG trunk (red / black) -> distribution board (6x8 protoboard),
        terminal block T0; VCC and GND bars; two 100 uF bulk capacitors; supply crowbar across the bars at T0
        (DL-033, PROPOSED: KIA431A + 2N3906 + TYN610)
    T1..T7 -> one 18 AWG red / black pair per branch (a run of up to eight breadboards) -> splice -> four
        0.6 mm pigtails per conductor: upper and lower rail pair of the two middle breadboards of the run
    T8 -> splice -> one pigtail pair per off-board module (ESP32-S3 board, LM386 module); the Pico 2 W runs from
        its own USB, never from the machine (owner, 2026-12-07)
    on every breadboard a bridge joins the upper and lower rail pair; a link joins the lower pair of one breadboard
        to the upper pair of the next (each: two 0.6 mm jumpers per rail, one at each end)

Breadboards are numbered as in the board wire lists (`hardware/report.py`): BB1-BB32 CPU board, BB33-BB35 clock
module, BB36-BB40 I/O board, BB41-BB55 video card. Power never runs over the inter-board connectors (DL-021); their
GND pins join the boards' GND rails and so carry a share of the return current (`check_power.py` bounds it).

Every figure has a source: a datasheet in `tests/datasheets/` (named), a calculation, or ASSUMED (a value chosen
here, not measured or published: breadboard contacts, wire lengths, module currents). `check_power.py` reports how
far the assumed resistances can grow before a chip drops below 4.5 V; the bench measurements in DL-023 replace them.
"""
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from parts import PARTS, is_output  # noqa: E402

# ------------------------------------------------------------------ power supply (Mean Well LRS-50 spec,
# tests/datasheets/lrs-50.pdf, file "LRS-50-SPEC 2025-04-07", column LRS-50-5)
LRS = dict(
    rated_a=10.0,                 # RATED CURRENT 10 A
    adj=(4.5, 5.5),               # VOLTAGE ADJ. RANGE 4.5 ~ 5.5 V
    tol=0.020,                    # VOLTAGE TOLERANCE +-2.0 % (setup tolerance, line and load regulation; note 3)
    ripple_pp=0.080,              # RIPPLE & NOISE 80 mVp-p max (20 MHz bandwidth, 0.1 uF + 47 uF at the probe; note 2)
    burst_below=0.50,             # note 7: 5 V model below 50 % load runs in burst mode, ripple beyond the spec
    olp=(1.10, 1.50),             # OVER LOAD 110 ~ 150 % rated output power, hiccup mode
    ovp=(5.9, 7.3),               # OVER VOLTAGE 5.9 ~ 7.3 V, shut down, re-power on to recover
    ac_in_typ=(0.56, 230),        # AC CURRENT (Typ.) 0.56 A / 230 VAC (at rated load, note 1)
    inrush_typ=(45, 230),         # INRUSH CURRENT (Typ.) cold start 45 A / 230 VAC
    eff_typ=0.83,                 # EFFICIENCY (Typ.) 83 % (rated load)
    derate=((50, 1.00), (70, 0.60)),   # derating curve, 230 VAC: 100 % to 50 C, 60 % at 70 C
    terminals={1: "AC/L", 2: "AC/N", 3: "FG (earth)", 4: "DC OUTPUT -V", 5: "DC OUTPUT +V"},
)
V_SET = 5.25          # set point (accepted 2026-12-07, DL-023) at the LRS-50-5 +V / -V terminals, machine running (trimmer ADJ)
MAINS_V = 220         # Korean mains (nominal)
FUSE_A = 2.0          # 5x20 time-lag fuse in the inlet (DL-006, order line "ORISEL 55T"); no fuse datasheet saved

# ------------------------------------------------------------------ chip supply limits (datasheets)
V_CHIP_MIN = 4.5      # tests/timing_b2.py uses the 4.5 V columns; CS18LV02565 and SST39SF010A: 4.5-5.5 V
V_CHIP_MAX = 5.5      # CS18LV02565 "operates for a single 4.5 to 5.5V supply"; SST39SF010A "4.5-5.5V"
V_ABS_MAX = 7.0       # SN74HC574 VCC -0.5..7 V absolute maximum; CS18LV02565 VCC -0.5..+7 V
V_DYN = 5.5           # supply voltage used for the dynamic current bound (upper end)

# HC input thresholds: SN74HC574 (SCLS148) VIH 3.15 V / VIL 1.35 V at 4.5 V, 4.2 / 1.8 at 6 V: 0.7 / 0.3 x VCC at both
# points (linear in between). Output at 20 uA: VOH >= VCC - 0.1, VOL <= 0.1 (4.5 V and 6 V rows, -40..85 C); at
# 6 mA (a net with an LED): VOH >= 3.84 V at 4.5 V (VCC - 0.66), VOL <= 0.33 V.
VIH_FRAC, VIL_FRAC = 0.7, 0.3
VOH_DROP_CMOS, VOL_CMOS = 0.1, 0.1
VOH_DROP_LED, VOL_LED = 0.66, 0.33

# ------------------------------------------------------------------ chip currents (datasheets, upper bounds)
# Static: the largest ICC in each saved TI datasheet (-40..85 or -55..125 C column, 6 V): 40 uA for the gate and
# flip-flop packages, 160 uA for the MSI packages. Dynamic: Cpd (typical: TI gives no maximum) x VCC x f per
# section, plus 50 pF per driven output (the datasheets' test load) x VCC x f of that output's net.
ICC_SSI, ICC_MSI = 40e-6, 160e-6
SSI = {"74HC00", "74HC02", "74HC04", "74HC08", "74HC10", "74HC11", "74HC14", "74HC21", "74HC32", "74HC74", "74HC86"}
# part: (Cpd pF, sections it applies to, datasheet wording)
CPD = {
    "74HC00": (20, 4, "per gate"), "74HC02": (4.5, 4, "per gate"), "74HC04": (20, 6, "per gate"),
    "74HC08": (20, 4, "per gate"), "74HC10": (25, 3, "per gate"), "74HC11": (25, 3, "per gate"),
    "74HC14": (20, 6, "per gate"), "74HC21": (25, 2, "per gate"), "74HC32": (20, 4, "per gate"),
    "74HC74": (35, 2, "per gate"), "74HC86": (35, 4, "per gate"), "74HC125": (45, 4, "per gate (no per-unit "
    "wording; taken per buffer)"), "74HC138": (85, 1, "per package"), "74HC139": (25, 2, "per decoder"),
    "74HC151": (70, 1, "per package"), "74HC153": (40, 2, "per multiplexer"),
    "74HC157": (40, 4, "no per-unit wording; taken per channel"), "74HC161": (60, 1, "per package"),
    "74HC165": (75, 1, "per package"), "74HC193": (50, 1, "per package"),
    "74HC245": (40, 8, "per transceiver"), "74HCT245": (40, 8, "per transceiver"),
    "74HC273": (35, 8, "per flip-flop"), "74HC283": (82, 1, "per package (CD74HC283, larger of 70 / 82)"),
    "74HC574": (100, 8, "per flip-flop"),
}
C_LOAD = 50e-12
HCT_DICC = 2.9e-3      # SN74HCT245 delta ICC per input at 0.5 V or 2.4 V, max (-40..85 C): inputs from the ESP32
SRAM_ICC = 30e-3       # CS18LV02565 ICC max at f = 1/tRC (always counted as active)
FLASH_ICC = 25e-3      # SST39SF010A IDD read max (always counted as active)
MEM_ICC = {"CS18LV02565": (SRAM_ICC, "CS18LV02565 ICC max (f = 1/tRC)"),
           "SST39SF010A": (FLASH_ICC, "SST39SF010A IDD read max")}

# Signal rates (Hz, full cycles) per board for the dynamic bound: an edge net (any clock pin on it) runs at F_EDGE,
# any other net at F_DATA, unless named in F_NET. A chip runs every section at the fastest net it touches.
F_EDGE = {"cpu": 4e6, "clock": 4e6, "io": 4e6, "video": 1.5625e6}
F_DATA = {"cpu": 2e6, "clock": 2e6, "io": 2e6, "video": 1.5625e6}
F_NET = {"clock": {"OSC": 4e6}, "io": {"OSC": 4e6},
         "video": {"OSC25": 25e6, "PCLK": 12.5e6, "nPCLK": 12.5e6, "PIXB": 6.25e6,
                   **{f"PX{i}": 6.25e6 for i in range(8)}}}
EDGE_PINS = {"CLK", "UP", "DOWN"}

# Off-netlist modules: (board, net on the breadboard it sits next to, name, amps, note, feed). The amps are ASSUMED
# allowances (no datasheet saved): measure each module with the bench meter before it goes on the rail.
# feed "rail": from its breadboard's rails; "T8": its own pair from terminal block T8 (modules branch), so its
# current never crosses a breadboard contact and the speaker amplifier's pulses stay off the logic branches.
MODULES = [
    ("clock", "OSC", "4 MHz oscillator can (OSC 4M HALF)", 0.05, "ASSUMED allowance", "rail"),
    ("clock", "CK555", "NE555 variable clock", 0.02, "ASSUMED allowance", "rail"),
    ("io", "TXD0", "ESP32-S3 board (5 V pin)", 0.50, "ASSUMED allowance (Wi-Fi transmit peaks)", "T8"),
    ("io", "AUDIO", "LM386 module with speaker", 0.50, "ASSUMED allowance", "T8"),
    ("io", "SPK", "piezo beeper NPN stage", 0.05, "ASSUMED allowance", "rail"),
    ("video", "OSC25", "25 MHz oscillator can (OSC 25M HALF)", 0.05, "ASSUMED allowance", "rail"),
]
LED_I = V_CHIP_MAX / 1_000      # LED through a 1k SIP element: bound with Vf = 0 (no LED datasheet saved)

# ------------------------------------------------------------------ wiring resistances
RHO_CU = 1 / 58e6               # annealed copper, ohm m (IEC 60028: 1/58 ohm mm2/m at 20 C)
WARM = 1.2                      # allowance for conductor temperature and stranding (ASSUMED)


def awg_area(n):
    """Conductor cross-section (m2) of AWG n from the AWG definition d = 0.127 mm x 92^((36 - n) / 39)."""
    d = 0.127e-3 * 92 ** ((36 - n) / 39)
    return math.pi * d * d / 4


A_18AWG = awg_area(18)          # 0.823 mm2 (UL1007 18 AWG red / black, order lines)
A_SOLID = math.pi * 0.3e-3 ** 2  # 0.6 mm solid wire (order line "Solid wire 0.6 mm"): 0.283 mm2. Conductor 0.6 mm
                                 # (about 1.3 mm over the insulation) per the DeviceMart product page 1153807, read
                                 # 2026-12-06; no datasheet, copper not stated


def r_wire(length_m, area):
    return RHO_CU * length_m / area * WARM


R = dict(                        # ohm per connection, ASSUMED (no datasheets saved; bench measurement in DL-023)
    bb_contact=0.050,            # one breadboard spring contact (wire or pin into a strip), pessimistic
    screw=0.010,                 # one screw-terminal clamp (BR-500C on the distribution board)
    fork=0.010,                  # one insulated fork terminal under an LRS-50-5 terminal screw
    solder=0.002,                # one soldered splice (pigtail to 18 AWG)
    bar=0.005,                   # VCC or GND bar on the distribution board, T0 to the farthest terminal block
    bb_rail=0.030,               # a breadboard's rail from the feed or link point to its farthest contact
)
L = dict(trunk=0.3, branch=1.0, link=0.03, bridge=0.07, pigtail=0.07, pin=0.05, conn=0.3)   # metres, ASSUMED (layout not
# fixed): trunk with the distribution board next to the LRS-50-5; conn = an inter-board connector jumper

# ------------------------------------------------------------------ topology (PROPOSED)
# Branch: (terminal block, title, breadboards in chain order, feed breadboards, branch length m). The branch pair
# ends in a splice; each conductor goes on as four pigtails, into the upper and lower rail pair of both feed
# breadboards (the two in the middle of the run).
BRANCHES = [
    ("T1", "CPU board BB1-BB8", list(range(1, 9)), (4, 5), L["branch"]),
    ("T2", "CPU board BB9-BB16", list(range(9, 17)), (12, 13), L["branch"]),
    ("T3", "CPU board BB17-BB24", list(range(17, 25)), (20, 21), L["branch"]),
    ("T4", "CPU board BB25-BB32", list(range(25, 33)), (28, 29), L["branch"]),
    ("T5", "clock module BB33-BB35, I/O board BB36-BB40", list(range(33, 41)), (36, 37), L["branch"]),
    ("T6", "video card BB41-BB48", list(range(41, 49)), (44, 45), L["branch"]),
    ("T7", "video card BB49-BB55", list(range(49, 56)), (51, 52), L["branch"]),
]
# Modules branch: (terminal block, title, length m); each module has its own pigtail pair from the splice
MODULE_BRANCH = ("T8", "off-board modules: ESP32-S3 board, LM386 module", L["branch"])
TERMINAL_BLOCKS = 2 + len(BRANCHES)     # T0 (trunk in) + one per branch + T8
BULK_DIST = 2                           # 100 uF on the distribution board (order: 60 ordered, 55 on breadboards)


# ------------------------------------------------------------------ the boards
def boards():
    """Build the four board netlists and their breadboard plans as hardware/report.py does.
    Returns [(key, title, design, where: ref -> 'BBn', breadboards [(module, chips)], first number)]."""
    import report
    out, off = [], 0
    for key, des, mods, title, _src, pack in report.BOARDS:
        d, problems = des()
        if problems:
            raise RuntimeError(f"{title}: static check failed: {problems[:3]}")
        plan, where = report.plan_breadboards(d, mods, off, pack)
        out.append((key, title, d, where, plan, off + 1))
        off += len(plan)
    return out


def net_rates(key, d):
    """{net: Hz} for one board (see F_EDGE / F_DATA / F_NET)."""
    edge = set()
    for net, pins in d.nets.items():
        for c, p in pins:
            if not PARTS[c.ptype].get("passive") and p.split(".")[-1] in EDGE_PINS:
                edge.add(net)
    rate = {}
    for net in d.nets:
        rate[net] = F_NET.get(key, {}).get(net, F_EDGE[key] if net in edge else F_DATA[key])
    return rate


def chip_current(key, d, c, rate):
    """(amps, breakdown text) for one IC: static + dynamic + memory active current (resistor and LED loads are
    counted at the resistor)."""
    pt = c.ptype
    if pt in MEM_ICC:
        a, why = MEM_ICC[pt]
        return a, why
    nets = [n for p, n in c.conn.items() if n not in ("VCC", "GND")]
    f = max((rate[n] for n in nets), default=0.0)
    cpd, k, _ = CPD[pt]
    dyn = cpd * 1e-12 * k * V_DYN * f
    outs = [n for p, n in c.conn.items() if is_output(pt, p) and n not in ("VCC", "GND")]
    load = sum(C_LOAD * V_DYN * rate[n] for n in outs)
    icc = ICC_SSI if pt in SSI else ICC_MSI
    extra = 0.0
    if pt == "74HCT245":     # inputs at ESP32 levels (3.3 V) count delta ICC
        ext = [n for p, n in c.conn.items() if p.startswith("A") and n in d.externals]
        extra = HCT_DICC * len(ext)
    total = icc + dyn + load + extra
    txt = (f"ICC {icc * 1e3:.2f} + Cpd {cpd:g} pF x {k} x {V_DYN} V x {f / 1e6:g} MHz = {dyn * 1e3:.1f} + "
           f"{len(outs)} outputs x 50 pF = {load * 1e3:.1f}" + (f" + dICC {extra * 1e3:.1f}" if extra else "")
           + " mA")
    return total, txt


def resistor_current(c):
    """Upper bound for a resistor, SIP or LED: V_CHIP_MAX / R per element (LED: through its 1k)."""
    pt = c.ptype
    if pt.startswith("LED"):
        return LED_I, "LED, bound VCC / 1k (Vf = 0)"
    if pt == "SIP9_1K":
        return 0.0, "LED resistors (counted at the LEDs)"
    ohms = {"SIP9_10K": 10e3, "R10K": 10e3, "R1K": 1e3, "R1K5": 1.5e3, "R3K3": 3.3e3, "R820": 820, "R680": 680,
            "R1K3": 1.3e3}.get(pt)
    if ohms is None:
        return 0.0, ""
    used = sum(1 for p in c.conn if p != "1") if pt.startswith("SIP") else 1
    return V_CHIP_MAX / ohms * used, f"{used} x {V_CHIP_MAX} V / {ohms:g} ohm (bound)"


def loads(built=None):
    """Per breadboard number (and per module branch key, e.g. "T8"): list of (what, amps, note);
    returns ({bb number or branch: [...]}, built)."""
    built = built or boards()
    per = defaultdict(list)
    for key, title, d, where, plan, first in built:
        rate = net_rates(key, d)
        for c in d.chips:
            bb = where.get(c.ref)
            if bb is None or c.ptype in ("HDR", "TOGGLE"):
                continue
            n = int(bb[2:])
            if PARTS[c.ptype].get("passive"):
                a, why = resistor_current(c)
            else:
                a, why = chip_current(key, d, c, rate)
            if a:
                per[n].append((f"{c.ref} {c.ptype}", a, why))
        for b, net, name, amps, note, feed in MODULES:
            if b != key:
                continue
            pins = [x for x, _ in d.nets.get(net, []) if where.get(x.ref)]
            n = int(where[pins[0].ref][2:])
            per[feed if feed != "rail" else n].append((name, amps, note + f" (next to BB{n})"))
    return per, built


# ------------------------------------------------------------------ resistances of the tree
def r_trunk():
    """One conductor of the trunk: fork terminal at the LRS, 18 AWG, screw clamp at T0, the bar."""
    return R["fork"] + r_wire(L["trunk"], A_18AWG) + R["screw"] + R["bar"]


def r_branch(length):
    """One conductor of a branch up to its splice: screw clamp at Tk, 18 AWG."""
    return R["screw"] + r_wire(length, A_18AWG)


def r_pigtail():
    """Splice -> one rail pair of the feed breadboard: solder, 0.6 mm pigtail, one breadboard contact. Each branch
    conductor has two: one into the upper, one into the lower rail pair."""
    return R["solder"] + r_wire(L["pigtail"], A_SOLID) + R["bb_contact"]


def r_module_lead():
    """One conductor from the modules-branch splice to one module: solder, pigtail, the strip the module's power
    pin sits in (two contacts: pigtail and module pin)."""
    return R["solder"] + r_wire(L["pigtail"], A_SOLID) + 2 * R["bb_contact"]


def r_bridge():
    """Upper rail pair <-> lower rail pair of one breadboard (one rail): two jumpers in parallel (both ends of the
    board), each 0.6 mm solid wire across the board with a contact at both ends."""
    return (r_wire(L["bridge"], A_SOLID) + 2 * R["bb_contact"]) / 2


def r_link():
    """Lower rail pair of one breadboard <-> upper rail pair of the next (boards snapped together, the two pairs
    side by side; one rail): two short jumpers in parallel (both ends), a contact at both ends."""
    return (r_wire(L["link"], A_SOLID) + 2 * R["bb_contact"]) / 2


def r_pin():
    """A chip's own VCC (or GND) jumper from its pin's strip to the rail: wire + two breadboard contacts."""
    return r_wire(L["pin"], A_SOLID) + 2 * R["bb_contact"]


def connector_ground_wires(built):
    """GND jumpers of the inter-board connectors (DL-021): [(connector, BB a, BB b, number of GND pins)]. A
    connector's place on each board is the breadboard of its `at` module (as build/hw/connectors.md). On the
    three-board I/O bus each GND pin is ASSUMED to be two wires from the CPU board: one to the I/O board, one to the
    video card (DL-021 says one wire per pin between two boards)."""
    import connectors
    anchor = {}
    for key, title, d, where, plan, first in built:
        for conn in connectors.CONNECTORS:
            at = conn["at"].get(key)
            if at:
                k = next(i for i, (m, _) in enumerate(plan) if at in m.split(" + "))
                anchor[(conn["key"], key)] = first + k
    out = []
    for conn in connectors.CONNECTORS:
        n = sum(1 for _, net, _, _ in connectors.numbered(conn) if net == "GND")
        b0 = conn["boards"][0]
        for b in conn["boards"][1:]:
            out.append((conn["title"], anchor[(conn["key"], b0)], anchor[(conn["key"], b)], n))
    return out


def _nodal(edges, inject, ref="LRS"):
    """Node potentials (drops from `ref`) of a resistor network: edges [(a, b, ohms)], inject {node: amps drawn
    from the network at that node}; the current returns at `ref` (potential 0). Dense Gaussian elimination."""
    nodes = sorted({x for a, b, _ in edges for x in (a, b)} - {ref}, key=str)
    idx = {n: i for i, n in enumerate(nodes)}
    m = len(nodes)
    g = [[0.0] * m for _ in range(m)]
    rhs = [0.0] * m
    for a, b, r in edges:
        y = 1.0 / r
        for u, v in ((a, b), (b, a)):
            if u != ref:
                g[idx[u]][idx[u]] += y
                if v != ref:
                    g[idx[u]][idx[v]] -= y
    for n, a in inject.items():
        rhs[idx[n]] += a
    for col in range(m):                      # the matrix is symmetric positive definite: no pivoting needed
        piv = g[col][col]
        for row in range(col + 1, m):
            f = g[row][col] / piv
            if f:
                gr, gc = g[row], g[col]
                for k in range(col, m):
                    gr[k] -= f * gc[k]
                rhs[row] -= f * rhs[col]
    x = [0.0] * m
    for row in range(m - 1, -1, -1):
        acc = rhs[row] - sum(g[row][k] * x[k] for k in range(row + 1, m))
        x[row] = acc / g[row][row]
    return {n: x[idx[n]] for n in nodes} | {ref: 0.0}


def solve(per, built, scale=1.0):
    """Worst-case potentials with every assumed resistance (R) multiplied by `scale`, all loads at their bound.
    Potentials are relative to the LRS -V terminal; LRS +V at its lowest: V_SET x (1 - tol) - ripple / 2.
    The VCC side is a star (trunk, branches, rail links); the GND side is the same plus the connectors' GND
    jumpers. Per breadboard: rail potentials, and the worst chip pins (rail minus the breadboard's own rail
    and the chip's VCC / GND jumper)."""
    saved = dict(R)
    try:
        for k in R:
            R[k] = saved[k] * scale
        bb_i = {n: sum(a for _, a, _ in per.get(n, [])) for n in range(1, 56)}
        mod = per.get(MODULE_BRANCH[0], [])
        edges = [("LRS", "DIST", r_trunk())]
        for tb, title, chain, feed, length in BRANCHES:
            edges.append(("DIST", f"SPL{tb}", r_branch(length)))
            edges += [(f"SPL{tb}", f"BB{f}{side}", r_pigtail()) for f in feed for side in "UL"]
            edges += [(f"BB{n}U", f"BB{n}L", r_bridge()) for n in chain]
            edges += [(f"BB{a}L", f"BB{b}U", r_link()) for a, b in zip(chain, chain[1:])]
        edges.append(("DIST", "SPLICE8", r_branch(MODULE_BRANCH[2])))
        inject_m = {}
        for name, a, _ in mod:
            edges.append(("SPLICE8", f"MOD:{name}", r_module_lead()))
            inject_m[f"MOD:{name}"] = a
        # chips take VCC from the upper rail pair (VCC pins in the top row) and return GND to the lower pair
        inject_v = {f"BB{n}U": a for n, a in bb_i.items()} | inject_m
        inject_g = {f"BB{n}L": a for n, a in bb_i.items()} | inject_m
        gwires = connector_ground_wires(built)
        r_gw = r_wire(L["conn"], A_SOLID) + 2 * R["bb_contact"]
        gedges = edges + [(f"BB{a}L", f"BB{b}L", r_gw / n) for _, a, b, n in gwires]
        dv = _nodal(edges, inject_v)
        dg = _nodal(gedges, inject_g)
        v_lo = V_SET * (1 - LRS["tol"]) - LRS["ripple_pp"] / 2
        res = {"i_tot": sum(inject_v.values()), "dist_v": v_lo - dv["DIST"], "dist_g": dg["DIST"], "bb": {},
               "branch": {}, "module": {}, "gnd_wires": []}
        for tb, title, chain, feed, length in BRANCHES:
            res["branch"][tb] = dict(i=sum(bb_i[n] for n in chain), title=title)
        res["branch"][MODULE_BRANCH[0]] = dict(i=sum(a for _, a, _ in mod), title=MODULE_BRANCH[1])
        for name, a, _ in mod:
            k = f"MOD:{name}"
            res["module"][name] = dict(i=a, vcc=v_lo - dv[k], gnd=dg[k])
        branch_of = {n: tb for tb, _, chain, _, _ in BRANCHES for n in chain}
        for n in range(1, 56):
            big = max((a for _, a, _ in per.get(n, [])), default=0.0)
            local = bb_i[n] * R["bb_rail"] + big * r_pin()
            kv, kg = f"BB{n}U", f"BB{n}L"
            res["bb"][n] = dict(i=bb_i[n], rail_v=v_lo - dv[kv], rail_g=dg[kg], vcc=v_lo - dv[kv] - local,
                                gnd=dg[kg] + local, branch=branch_of[n])
        for title, a, b, n in gwires:
            res["gnd_wires"].append(dict(conn=title, a=a, b=b, n=n,
                                         i_each=abs(dg[f"BB{a}L"] - dg[f"BB{b}L"]) / r_gw))
        return res
    finally:
        R.clear()
        R.update(saved)


def v_high_at_chip():
    """Highest chip supply: LRS at V_SET x (1 + tol) + ripple / 2, no load (no drop)."""
    return V_SET * (1 + LRS["tol"]) + LRS["ripple_pp"] / 2


def margin_factor(per, built):
    """Largest common factor on every ASSUMED resistance (R) for which every chip still has >= V_CHIP_MIN."""
    lo, hi = 0.0, 64.0

    def ok(s):
        r = solve(per, built, s)
        return all(b["vcc"] - b["gnd"] >= V_CHIP_MIN for b in r["bb"].values())
    if not ok(0.0):
        return 0.0
    if ok(hi):
        return hi
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


# ------------------------------------------------------------------ supply crowbar (CROWBAR_DL, PROPOSED)
# On the distribution board at T0, across the VCC and GND bars. The LRS-50-5 OVP (5.9-7.3 V) can let the supply
# reach the chips' 7 V absolute maximum before it shuts down; the crowbar shorts the bars first and the LRS-50-5
# then sits in its OLP hiccup until the mains switch is turned off.
#
#   VCC bar -+- R1 1.5k -+- R2 1k - GND bar          U1 KIA431A: REF = R1/R2 junction, anode GND bar
#            |           +-- U1 REF                  Q1 2N3906: emitter VCC bar, base - R3 500 - VCC bar,
#            +- Q1 E                                            base - R4 500 - U1 cathode
#               Q1 C - R5 270 || R6 270 - SCR gate   SCR TYN610: anode VCC bar, cathode GND bar,
#                                                               gate - R7 1k - GND bar (cathode)
# Below the trip U1 is off (Ioff), Q1 off (R3), the gate held at the cathode by R7. Above it U1 sinks current
# through R4, Q1 turns on and drives the gate through R5 || R6. No filter capacitor (it would delay the trip).
# R3 and R4 are each two 1k in parallel (500 ohm; DL-033 revision 2026-12-08): Q1 starts to conduct only when U1
# already sinks VBE / R3 >= 1.24 mA, above the KIA431A's Imin (1.0 mA max), where its Vref is specified.
CROWBAR_DL = "DL-033"
SCR = dict(                      # STMicroelectronics TYN210-TYN1010 (tests/datasheets/tyn610.pdf, Ed 1A), TYN610
    part="TYN610", vdrm=600, it_rms=10.0, itsm_10ms=100.0, i2t=50.0, didt=50.0,
    igt=15e-3, vgt=1.5, vgd=0.2, ih=30e-3, il_typ=50e-3, tgt_typ=2e-6,
    vto=0.9, rt=0.035,           # Fig. 8, maximum values at Tj max
    tj_max=125, rth_ja=60.0, pins="1 K, 2 A, 3 G (TO-220AB)",
    igt_10c=1.2,                 # Fig. 5: IGT at 10 C relative to 25 C (read from the graph)
)
REF431 = dict(                   # KEC KIA431/F/A/AF (tests/datasheets/kia431a.pdf, rev 4), KIA431A (TO-92)
    part="KIA431A", vref=(2.470, 2.520), dvref_temp=0.030, dvref_dvka=-2.7e-3, iref_max=6.5e-6,
    imin=1.0e-3, ioff=1.0e-6, ik_max=0.100, vka_max=37, t_resp_typ=1e-6, pins="1 REF, 2 anode, 3 cathode (TO-92)",
)
PNP = dict(                      # 2N3906 (tests/datasheets/2n3906.pdf, Fairchild; the JCET part's own datasheet
    part="2N3906",               # is not saved): JEDEC limits
    ic_max=0.200, hfe_min_50ma=60, vce_at_hfe=1.0, vbe_sat=(0.65, 0.95), icex=50e-9, t_on=70e-9,
)
CROWBAR = dict(r1=1500.0, r2=1000.0, r3=1000.0 / 2, r4=1000.0 / 2, r_g=270.0 / 2, r_gk=1000.0,
               r_tol=0.05)       # 5 % resistors from the 12-01 order (1.5k, 1k, 270R); R3, R4: two 1k in parallel
# LRS-50-5 current into a short or a fired SCR. The datasheet gives OVER LOAD as 110-150 % of rated output POWER,
# hiccup mode (tests/datasheets/lrs-50.txt), not a current. I_OLP_ASSUMED reads it as 150 % of the rated current
# (ASSUMED); I_OLP_POWER is the sensitivity case where the supply holds 150 % of 50 W into the SCR's on-state
# voltage (Vto + Rt I, maximum values): about 35 A. The bench item measures the real current.
I_OLP_ASSUMED = LRS["olp"][1] * LRS["rated_a"]
T_AMB_MIN = 10                   # C, lowest room temperature at the exhibition (ASSUMED) for the SCR's IGT
T_AMB_MAX = 40                   # C, highest air temperature next to the distribution board (ASSUMED)
T_RESP = 10e-6                   # s, trip to SCR on: ASSUMED bound (typical: KIA431 ~1 us + 2N3906 <= 70 ns +
                                 # TYN610 tgt 2 us; no maximum is published)
C_BULK_TOL = 0.20                # 100 uF electrolytics taken 20 % low (ASSUMED: no capacitor datasheet saved)


def v_adj_high():
    """Highest supply the LRS-50-5 can be set to: ADJ range top x (1 + tol) + ripple / 2."""
    return LRS["adj"][1] * (1 + LRS["tol"]) + LRS["ripple_pp"] / 2


def crowbar_trip(cb=None):
    """(lowest, nominal, highest) supply at T0 at which U1 reaches its specified Vref (IK = 10 mA). Lowest: Vref
    min - full temperature deviation - dVref/dVKA x (VKA at the trip - Vref), R1 low, R2 high; highest: Vref max +
    temperature deviation, R1 high, R2 low, + Iref max x R1."""
    cb = cb or CROWBAR
    t = cb["r_tol"]
    r1lo, r1hi, r2lo, r2hi = cb["r1"] * (1 - t), cb["r1"] * (1 + t), cb["r2"] * (1 - t), cb["r2"] * (1 + t)
    nom = 2.495 * (1 + cb["r1"] / cb["r2"])
    vka = nom - PNP["vbe_sat"][0]          # U1 cathode at the trip: one VEB below the supply, at most
    lo = (REF431["vref"][0] - REF431["dvref_temp"] + REF431["dvref_dvka"] * (vka - 2.495)) * (1 + r1lo / r2hi)
    hi = (REF431["vref"][1] + REF431["dvref_temp"]) * (1 + r1hi / r2lo) + REF431["iref_max"] * r1hi
    return lo, nom, hi


def crowbar_gate(v, cb=None):
    """Worst-case gate current (A) into the SCR with the supply at v and U1 on: Q1 at VCE <= 1 V (hFE >= 60 at
    50 mA, VCE 1 V), VGT at its maximum, R5 || R6 high, R7 low. Returns (gate current, Q1 base current needed,
    U1 cathode current, U1 cathode voltage)."""
    cb = cb or CROWBAR
    t = cb["r_tol"]
    ic = (v - PNP["vce_at_hfe"] - SCR["vgt"]) / (cb["r_g"] * (1 + t))
    ig = ic - SCR["vgt"] / (cb["r_gk"] * (1 - t))
    ib = ic / PNP["hfe_min_50ma"]
    ik = ib + PNP["vbe_sat"][1] / (cb["r3"] * (1 - t))
    vka = v - PNP["vbe_sat"][1] - ik * cb["r4"] * (1 + t)
    return ig, ib, ik, vka


def crowbar_turn_on_ik(cb=None):
    """Lowest U1 cathode current at which Q1 can start to conduct: VBE(sat) min (0.65 V at 10 mA, the lowest VBE the
    2N3906 datasheet bounds) across R3 at its highest value. Must be >= the KIA431A Imin (1.0 mA max), so the trip
    happens with U1 in its specified (regulating) range. A VBE below 0.65 V at small collector currents is not
    bounded by the datasheet (typical curve only)."""
    cb = cb or CROWBAR
    return PNP["vbe_sat"][0] / (cb["r3"] * (1 + cb["r_tol"]))


def i_olp_power():
    """SCR current if the LRS-50-5 holds its OLP power limit (150 % of 50 W) into the SCR's on-state voltage
    Vto + Rt I: solves Rt I^2 + Vto I = P (sensitivity case for the ASSUMED 15 A)."""
    p = LRS["olp"][1] * LRS["rated_a"] * 5.0
    vto, rt = SCR["vto"], SCR["rt"]
    return (-vto + math.sqrt(vto * vto + 4 * rt * p)) / (2 * rt)


def crowbar_q1_max(v, cb=None):
    """Highest Q1 collector current: supply v, VCE and VGT taken as 0, R5 || R6 low."""
    cb = cb or CROWBAR
    return v / (cb["r_g"] * (1 - cb["r_tol"]))


def r_branch_loop(length):
    """Both conductors of one branch from the T0 bars to its feed breadboards (the four pigtails in parallel)."""
    return 2 * (r_branch(length) + r_pigtail() / 4)


def crowbar_transient(branches=None, i_src=None, t_resp=T_RESP, dt=20e-9):
    """Supply fault: the LRS-50-5 regulation fails and it pushes its OLP limit (150 % of rated current, ASSUMED to
    act as a current source) into the T0 bars from the highest normal supply, no load drawn (worst). T0 bulk
    capacitors at the bars; each branch's 100 uF per breadboard lumped behind its loop resistance (ESR 0, LRS
    output capacitors 0: both ASSUMED, pessimistic). The crowbar fires T_RESP after T0 reaches the highest trip.
    Returns (time to the trip, peak at T0, peak at the breadboard capacitors). The rails of every breadboard stay
    between its capacitor and T0, so the T0 peak bounds every chip."""
    branches = BRANCHES if branches is None else branches
    i_src = I_OLP_ASSUMED if i_src is None else i_src
    c_t0 = BULK_DIST * 100e-6 * (1 - C_BULK_TOL)
    paths = [(r_branch_loop(b[4]), len(b[2]) * 100e-6 * (1 - C_BULK_TOL)) for b in branches]
    trip = crowbar_trip()[2]
    v0 = v_high_at_chip()
    vt, vb = v0, [v0] * len(paths)
    t, fired, peak_t0, peak_bb = 0.0, None, v0, v0
    while t < 0.1:
        i_out = sum((vt - vb[k]) / r for k, (r, c) in enumerate(paths))
        vt += (i_src - i_out) / c_t0 * dt
        for k, (r, c) in enumerate(paths):
            vb[k] += (vt - vb[k]) / (r * c) * dt
        t += dt
        peak_t0 = max(peak_t0, vt)
        peak_bb = max([peak_bb] + vb)
        if fired is None and vt >= trip:
            fired = t
        if fired is not None and t >= fired + t_resp:
            return fired, peak_t0, peak_bb
    return None, peak_t0, peak_bb


def crowbar_surge(v_fire, i_olp=None):
    """SCR current when it fires at v_fire: the T0 capacitors (wiring and ESR 0) and every branch's capacitors
    discharge through the SCR (Vto + Rt, Fig. 8), plus the LRS-50-5 at its OLP limit for the 10 ms of the I2t
    rating. Per path I2t = C (V - Vto)^2 / (2 (R + Rt)); the paths add as norms (Minkowski), so the sum of their
    square roots squared bounds the total. Returns (total I2t, [(path, I2t)], charge in coulombs)."""
    vto, rt = SCR["vto"], SCR["rt"]
    paths = [("T0 bulk", BULK_DIST * 100e-6, 0.0)]
    paths += [(f"branch {b[0]}", len(b[2]) * 100e-6, r_branch_loop(b[4])) for b in BRANCHES]
    rows = [(name, c * (v_fire - vto) ** 2 / (2 * (r + rt))) for name, c, r in paths]
    i_olp = I_OLP_ASSUMED if i_olp is None else i_olp
    rows.append(("LRS-50-5 at OLP for 10 ms", i_olp ** 2 * 0.010))
    total = sum(math.sqrt(x) for _, x in rows) ** 2
    q = sum(c for _, c, _ in paths) * v_fire
    return total, rows, q


def crowbar_hiccup(i=None):
    """SCR on the LRS-50-5 OLP: on-state power at the OLP current i (default the ASSUMED 15 A; Vto + Rt I, maximum
    values), the average power the SCR may take without a heatsink at T_AMB_MAX, and the largest hiccup duty that
    keeps Tj <= Tj max."""
    i = I_OLP_ASSUMED if i is None else i
    p = i * (SCR["vto"] + SCR["rt"] * i)
    p_ok = (SCR["tj_max"] - T_AMB_MAX) / SCR["rth_ja"]
    return i, p, p_ok, p_ok / p


def crowbar_idle_a():
    """Current the crowbar draws below its trip: the R1 + R2 divider at the highest supply (R low)."""
    cb = CROWBAR
    return v_adj_high() / ((cb["r1"] + cb["r2"]) * (1 - cb["r_tol"]))


CROWBAR_PARTS = [                # (ref, part, value / role, DeviceMart product, source in the order)
    ("SCR1", "TYN610 (STMicroelectronics, TO-220AB)", "crowbar thyristor, anode VCC bar, cathode GND bar", 14103,
     "new line"),
    ("U1", "KIA431A (KEC, TO-92)", "shunt reference: REF from R1 / R2, anode GND bar, cathode to R4", 1057930,
     "new line (sold in tens)"),
    ("Q1", "2N3906 (JCET, TO-92, bent leads)", "gate driver: emitter VCC bar, base R3 / R4, collector R5 and R6 (in parallel)",
     1610, "new line (sold in tens)"),
    ("R1", "1.5 kohm 1/4 W 5 %", "VCC bar -> U1 REF", 874, "12-01 order (1.5k: 15 left)"),
    ("R2", "1 kohm 1/4 W 5 %", "U1 REF -> GND bar", 876, "12-01 order (1k: 10 left)"),
    ("R3a, R3b", "1 kohm 1/4 W 5 % (two in parallel, 500 ohm)", "Q1 base -> VCC bar (Q1 off below the trip; turn-on "
     "only above U1's Imin)", 876, "12-01 order"),
    ("R4a, R4b", "1 kohm 1/4 W 5 % (two in parallel, 500 ohm)", "Q1 base -> U1 cathode", 876, "12-01 order"),
    ("R5, R6", "270 ohm 1/4 W 5 % (two in parallel)", "Q1 collector -> SCR gate", 888, "12-01 order (270R: 30, "
     "none used by the netlists)"),
    ("R7", "1 kohm 1/4 W 5 %", "SCR gate -> GND bar (cathode)", 876, "12-01 order"),
]


# ------------------------------------------------------------------ AC side (PROPOSED wiring, DL-006 parts)
AC_WIRES = [
    ("AC cable ML-PWB020 (C13 end)", "AC inlet JR-101-1FR (C14)", "unmodified cable (DL-006)"),
    ("inlet output L (after switch and fuse)", "LRS-50-5 terminal 1 AC/L",
     "18 AWG red (the order has no brown), insulated fork terminal at the LRS; heat-shrink over the inlet tab; "
     "an \"AC\" heat-shrink label at both ends"),
    ("inlet output N (after switch)", "LRS-50-5 terminal 2 AC/N",
     "18 AWG black (the order has no blue), insulated fork terminal at the LRS; heat-shrink over the inlet tab; "
     "an \"AC\" heat-shrink label at both ends"),
    ("inlet earth tab", "LRS-50-5 terminal 3 FG",
     "18 AWG green (12-06 top-up, DL-024: DeviceMart sells no green-yellow 18 AWG) with yellow heat-shrink bands "
     "along its length and at both ends, or green-yellow wire if found; fork terminal at the LRS"),
]
DC_WIRES = [
    ("LRS-50-5 terminal 5 +V", "distribution board T0 VCC", "18 AWG red, fork terminal at the LRS", L["trunk"]),
    ("LRS-50-5 terminal 4 -V", "distribution board T0 GND", "18 AWG black, fork terminal at the LRS", L["trunk"]),
]


def wire_metres():
    """18 AWG red and black metres used (DC trunk + branches, AC L and N as red / black)."""
    ac = 0.3                        # ASSUMED: inlet to the LRS terminals, per conductor
    red = L["trunk"] + sum(b[4] for b in BRANCHES) + ac
    black = L["trunk"] + sum(b[4] for b in BRANCHES) + ac
    return red, black


def solid_metres():
    """0.6 mm solid wire for the rail links, rail bridges and pigtails (estimate from the ASSUMED lengths)."""
    links = sum(len(b[2]) - 1 for b in BRANCHES) * 4 * L["link"]     # 2 rails x 2 ends
    bridges = sum(len(b[2]) for b in BRANCHES) * 4 * L["bridge"]     # 2 rails x 2 ends
    pigtails = sum(len(b[3]) for b in BRANCHES) * 4 * L["pigtail"] + 3 * 2 * L["pigtail"]
    return links + bridges + pigtails
