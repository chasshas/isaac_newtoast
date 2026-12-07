#!/usr/bin/env python3
"""Check the power distribution (hardware/power.py, DL-023) against the four board netlists.

1. Coverage: every breadboard of the four boards' plans (BB1-BB55, as build/hw/*_wirelist.md) is in exactly one
   branch, a branch is a run of neighbouring breadboards with its feed inside it, every IC sits on a breadboard,
   every off-netlist module has a feed.
2. Loads: every chip, LED, resistor and module current bounded (sources in power.py); the total within the
   LRS-50-5 rating, and within the derating at 50 C.
3. Supply window: the set point within the LRS-50-5 adjustment range; the highest chip supply (set point + 2 %
   + ripple, no load) <= 5.5 V (CS18LV02565, SST39SF010A); the lowest (set point - 2 % - ripple, every load at its
   bound, every drop of the tree solved as a resistor network) >= 4.5 V at every chip and module.
4. Margin: how far every ASSUMED resistance (breadboard contacts, terminals, rails) can grow before (3) fails.
5. Noise margins: for every net with a driver on one breadboard and an HC input on another (connector nets
   across boards included), the driver's output against the receiver's VIH / VIL with both boards' rail offsets.
6. Connector GND pins: the return current each GND jumper carries.
7. AC side: fuse against the input current; notes for what the datasheets cannot settle (inrush I2t,
   short-circuit current into a branch).
8. Supply crowbar (power.py, CROWBAR_DL): trip window above the highest normal supply and the top of the LRS-50-5
   adjustment range, below the chips' 7 V absolute maximum; peak at T0 in a supply fault (transient model); gate
   drive at the lowest trip; Q1 and U1 limits; SCR surge (I2t) and the AC fuse during the OLP hiccup.
9. Fault injection: a breadboard left out of every branch, a set point too high, a feed outside its branch,
   crowbar divider errors; each must be caught.

    python3 hardware/check_power.py
"""
import copy
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import connectors  # noqa: E402
import power as P  # noqa: E402
from parts import PARTS, is_output  # noqa: E402

CONN_GND_LIMIT = 0.25    # A per connector GND jumper (0.6 mm solid wire), ASSUMED: no wire datasheet saved


def coverage(built, branches):
    out = []
    all_bb = set()
    for key, title, d, where, plan, first in built:
        all_bb |= set(range(first, first + len(plan)))
        ics = [c for c in d.chips if not PARTS[c.ptype].get("passive")]
        bad = [c.ref for c in ics if c.ref not in where]
        out.append((f"{title}: all {len(ics)} ICs on a breadboard (BB{first}-BB{first + len(plan) - 1})", not bad,
                    str(bad[:5])))
    seen = defaultdict(list)
    for tb, title, chain, feed, length in branches:
        for n in chain:
            seen[n].append(tb)
        ok = chain == list(range(chain[0], chain[0] + len(chain))) and bool(feed) and set(feed) <= set(chain)
        out.append((f"branch {tb} ({title}): neighbouring breadboards BB{chain[0]}-BB{chain[-1]}, feeds "
                    + ", ".join(f"BB{f}" for f in feed) + " inside it", ok, ""))
    missing = sorted(all_bb - set(seen))
    twice = sorted(n for n, t in seen.items() if len(t) > 1)
    extra = sorted(set(seen) - all_bb)
    out.append((f"every breadboard (BB1-BB{max(all_bb)}) fed by exactly one branch", not (missing or twice or extra),
                f"missing {missing} twice {twice} unknown {extra}"))
    keys = {k for k, *_ in built}
    bad = [m[2] for m in P.MODULES if m[0] not in keys or m[5] not in ("rail", P.MODULE_BRANCH[0])]
    out.append(("every off-netlist module has a board and a feed", not bad, str(bad)))
    return out


def load_checks(res):
    out = []
    i = res["i_tot"]
    out.append((f"total load bound {i:.2f} A <= LRS-50-5 rated {P.LRS['rated_a']:g} A", i <= P.LRS["rated_a"], ""))
    t, frac = P.LRS["derate"][0]
    out.append((f"total load bound {i:.2f} A <= {frac:.0%} of rated at {t} C ambient (derating curve)",
                i <= frac * P.LRS["rated_a"], ""))
    return out


def supply_checks(res):
    out = []
    lo, hi = P.LRS["adj"]
    out.append((f"set point {P.V_SET} V inside the LRS-50-5 adjustment range {lo}-{hi} V", lo <= P.V_SET <= hi, ""))
    vh = P.v_high_at_chip()
    out.append((f"highest chip supply {vh:.3f} V (set point + 2 % + ripple / 2, no load) <= {P.V_CHIP_MAX} V",
                vh <= P.V_CHIP_MAX, ""))
    worst = min(res["bb"].items(), key=lambda kv: kv[1]["vcc"] - kv[1]["gnd"])
    n, b = worst
    out.append((f"lowest chip supply {b['vcc'] - b['gnd']:.3f} V (BB{n}, branch {b['branch']}) >= {P.V_CHIP_MIN} V "
                f"at every chip (55 breadboards, every load at its bound)",
                all(x["vcc"] - x["gnd"] >= P.V_CHIP_MIN for x in res["bb"].values()), ""))
    for name, m in res["module"].items():
        out.append((f"module {name}: {m['vcc'] - m['gnd']:.3f} V >= {P.V_CHIP_MIN} V (requirement ASSUMED: no "
                    "module datasheet saved)", m["vcc"] - m["gnd"] >= P.V_CHIP_MIN, ""))
    return out


def receivers_and_drivers(built):
    """{net key: (driver breadboards, receiver breadboards, LED on the net)}; connector nets are joined across
    boards by name, other nets are per board."""
    joined = {net for conn in connectors.CONNECTORS for _, net, _, _ in connectors.signal_pins(conn)}
    out = defaultdict(lambda: [set(), set(), False])
    for key, title, d, where, plan, first in built:
        for net, pins in d.nets.items():
            if net in ("VCC", "GND"):
                continue
            k = net if net in joined else (key, net)
            for c, p in pins:
                bb = where.get(c.ref)
                if bb is None:
                    continue
                n = int(bb[2:])
                if c.ptype.startswith("LED"):
                    out[k][2] = True
                elif PARTS[c.ptype].get("passive"):
                    continue
                elif is_output(c.ptype, p):
                    out[k][0].add(n)
                else:
                    out[k][1].add(n)
    return out


def noise_checks(res, built):
    """Worst-case low and high noise margins over every driver / receiver breadboard pair (see module doc)."""
    v_lo = P.V_SET * (1 - P.LRS["tol"]) - P.LRS["ripple_pp"] / 2
    worst_h, worst_l, pairs = (9, None), (9, None), 0
    for k, (drv, rcv, led) in receivers_and_drivers(built).items():
        for a in drv:
            for b in rcv:
                if a == b:
                    continue
                pairs += 1
                A, B = res["bb"][a], res["bb"][b]
                voh = A["vcc"] - (P.VOH_DROP_LED if led else P.VOH_DROP_CMOS)
                vih = P.VIH_FRAC * v_lo + (1 - P.VIH_FRAC) * B["gnd"]
                vol = A["gnd"] + (P.VOL_LED if led else P.VOL_CMOS)
                vil = P.VIL_FRAC * B["vcc"]
                name = k if isinstance(k, str) else f"{k[0]}:{k[1]}"
                if voh - vih < worst_h[0]:
                    worst_h = (voh - vih, f"{name} BB{a} -> BB{b}")
                if vil - vol < worst_l[0]:
                    worst_l = (vil - vol, f"{name} BB{a} -> BB{b}")
    return [(f"high-level noise margin >= 0 on {pairs} driver -> receiver breadboard pairs: worst "
             f"{worst_h[0]:.3f} V ({worst_h[1]})", worst_h[0] > 0, ""),
            (f"low-level noise margin >= 0: worst {worst_l[0]:.3f} V ({worst_l[1]})", worst_l[0] > 0, "")]


def gnd_wire_checks(res):
    out = []
    for g in res["gnd_wires"]:
        out.append((f"{g['conn']} GND pins BB{g['a']} <-> BB{g['b']}: {g['n']} jumpers, {g['i_each'] * 1e3:.0f} mA "
                    f"each <= {CONN_GND_LIMIT * 1e3:.0f} mA (limit ASSUMED)", g["i_each"] <= CONN_GND_LIMIT, ""))
    return out


def ac_checks(res):
    out, notes = [], []
    a_typ, v_ref = P.LRS["ac_in_typ"]
    a_in = a_typ * v_ref / P.MAINS_V
    out.append((f"fuse {P.FUSE_A:g} A >= 2 x the input current at rated load ({a_typ} A typ at {v_ref} VAC, "
                f"{a_in:.2f} A at {P.MAINS_V} VAC)", P.FUSE_A >= 2 * a_in, ""))
    frac = res["i_tot"] / P.LRS["rated_a"]
    notes.append(f"load bound {frac:.0%} of rated: the LRS-50-5 runs in burst mode below 50 % load and its ripple "
                 "may exceed 80 mVp-p (datasheet note 7): bench item (ripple at the farthest breadboard)")
    notes.append(f"inrush {P.LRS['inrush_typ'][0]} A typ (cold start, {P.LRS['inrush_typ'][1]} VAC): whether the "
                 f"{P.FUSE_A:g} A time-lag fuse survives it depends on its I2t (no fuse datasheet saved): UNVERIFIED, "
                 "bench item (20 cold starts)")
    lo, hi = P.LRS["olp"]
    i_sc = hi * P.LRS["rated_a"]
    half = i_sc / 2                     # links and bridges are pairs of jumpers
    notes.append(f"short circuit across a breadboard's rails: the LRS-50-5 delivers up to {i_sc:.0f} A "
                 f"({hi:.0%} OLP, read as a current: ASSUMED, DL-033) before it hiccups; the rail jumpers are "
                 f"pairs, so about {half:.1f} A each: "
                 f"{half ** 2 * P.r_wire(P.L['bridge'], P.A_SOLID):.1f} W in a {P.L['bridge'] * 100:.0f} cm "
                 f"0.6 mm bridge and {half ** 2 * P.R['bb_contact']:.1f} W in a "
                 f"{P.R['bb_contact'] * 1e3:.0f} mohm breadboard contact (ASSUMED) until the short is removed "
                 "(owner, 2026-12-07: no fuse per branch; meter each branch for a VCC-GND short before connecting it)")
    return out, notes


def crowbar_checks(cb=None):
    """Supply crowbar (see power.py). Returns (rows, notes)."""
    cb = cb or P.CROWBAR
    saved = dict(P.CROWBAR)
    P.CROWBAR.update(cb)
    try:
        out, notes = [], []
        lo, nom, hi = P.crowbar_trip()
        vh, va = P.v_high_at_chip(), P.v_adj_high()
        out.append((f"crowbar trip {lo:.3f}-{hi:.3f} V (nominal {nom:.3f} V) above the highest normal supply "
                    f"{vh:.3f} V (set point + 2 % + ripple / 2)", lo > vh, ""))
        out.append((f"crowbar lowest trip {lo:.3f} V above the top of the LRS-50-5 adjustment range {va:.3f} V "
                    f"({P.LRS['adj'][1]} V + 2 % + ripple / 2): the ADJ trimmer cannot fire it", lo > va, ""))
        out.append((f"crowbar highest trip {hi:.3f} V below the chips' {P.V_ABS_MAX} V absolute maximum",
                    hi < P.V_ABS_MAX, ""))
        t, pk0, pkb = P.crowbar_transient()
        out.append((f"supply fault (LRS-50-5 pushing {P.LRS['olp'][1] * P.LRS['rated_a']:.0f} A, no load, all "
                    f"branches): fires {t * 1e6:.0f} us after the start; peak at T0 {pk0:.3f} V (bounds every "
                    f"chip; breadboard capacitors {pkb:.3f} V) < {P.V_ABS_MAX} V with {P.T_RESP * 1e6:.0f} us trip "
                    "to SCR on (ASSUMED)", t is not None and pk0 < P.V_ABS_MAX, ""))
        need = P.SCR["igt"] * P.SCR["igt_10c"]
        ig, ib, ik, vka = P.crowbar_gate(lo)
        out.append((f"gate drive at the lowest trip {lo:.3f} V: {ig * 1e3:.1f} mA >= IGT {P.SCR['igt'] * 1e3:.0f} mA "
                    f"x {P.SCR['igt_10c']} ({P.T_AMB_MIN} C, Fig. 5) = {need * 1e3:.1f} mA (Q1 VCE <= 1 V, VGT "
                    f"{P.SCR['vgt']} V, resistors at their tolerance)", ig >= need, ""))
        out.append((f"U1 at the lowest trip: cathode current {ik * 1e3:.2f} mA (Q1 base {ib * 1e3:.2f} mA + R3) "
                    f"within {P.REF431['imin'] * 1e3:.0f}-{P.REF431['ik_max'] * 1e3:.0f} mA, cathode {vka:.2f} V "
                    "above Vref (regulating range)",
                    vka >= P.REF431["vref"][1] and P.REF431["imin"] <= ik <= P.REF431["ik_max"], ""))
        ion = P.crowbar_turn_on_ik()
        out.append((f"U1 cathode current when Q1 can start to conduct: VBE(sat) min {P.PNP['vbe_sat'][0]} V / R3 "
                    f"{cb['r3'] * (1 + cb['r_tol']):.0f} ohm (high) = {ion * 1e3:.2f} mA >= Imin "
                    f"{P.REF431['imin'] * 1e3:.1f} mA (KIA431A max): the trip happens with U1 in its specified "
                    "range", ion >= P.REF431["imin"], ""))
        v = P.V_ABS_MAX
        r4lo, rglo = cb["r4"] * (1 - cb["r_tol"]), cb["r_g"] * (1 - cb["r_tol"])
        p_u1, p_r4, p_q1 = v * v / (4 * r4lo), v * v / r4lo, v * v / (4 * rglo)
        p_r56 = v * v / rglo / 2 if cb["r_g"] < 200 else v * v / rglo
        out.append((f"dissipation bounds at {v} V (Q1 and U1 fully on; lasts until the SCR shorts the bars): U1 <= "
                    f"{p_u1 * 1e3:.0f} mW (KIA431A PD 700 mW), U1 current <= {v / r4lo * 1e3:.1f} mA (100 mA), R4 "
                    f"pair <= {p_r4 * 1e3:.0f} mW in all, Q1 <= {p_q1 * 1e3:.0f} mW (2N3906 PD 625 mW at 25 C, "
                    f"5.0 mW/C above), R5 / R6 <= {p_r56 * 1e3:.0f} mW each (1/4 W order line)",
                    p_u1 <= 0.7 and v / r4lo <= P.REF431["ik_max"] and p_q1 <= 0.625 - 0.005 * (P.T_AMB_MAX - 25)
                    and p_r4 / (2 if cb["r4"] < 800 else 1) <= 0.25 and p_r56 <= 0.25, ""))
        q1 = P.crowbar_q1_max(P.V_ABS_MAX)
        out.append((f"Q1 collector current {q1 * 1e3:.0f} mA at {P.V_ABS_MAX} V (VCE, VGT 0) <= "
                    f"{P.PNP['ic_max'] * 1e3:.0f} mA", q1 <= P.PNP["ic_max"], ""))
        off = P.REF431["ioff"] * cb["r3"] * (1 + cb["r_tol"])
        gate_off = P.PNP["icex"] * cb["r_gk"] * (1 + cb["r_tol"])
        out.append((f"below the trip: U1 off-state {P.REF431['ioff'] * 1e6:.0f} uA x R3 = {off * 1e3:.1f} mV on Q1's "
                    f"base-emitter (< {P.PNP['vbe_sat'][0]} V); Q1 leakage x R7 = {gate_off * 1e6:.0f} uV at the gate "
                    f"< VGD {P.SCR['vgd']} V", off < P.PNP["vbe_sat"][0] / 10 and gate_off < P.SCR["vgd"], ""))
        i2t, rows, q = P.crowbar_surge(pk0)
        out.append((f"SCR I2t when it fires at {pk0:.2f} V: {i2t:.1f} A2s (capacitor discharge {q * 1e3:.0f} mC + "
                    f"OLP for 10 ms, paths added as norms) <= {P.SCR['i2t']:g} A2s (10 ms rating)",
                    i2t <= P.SCR["i2t"], ""))
        i_olp, p_on, p_ok, duty = P.crowbar_hiccup()
        out.append((f"SCR peak current in the OLP hiccup {i_olp:.0f} A (ASSUMED: 150 % of the rated current) <= ITSM "
                    f"{P.SCR['itsm_10ms']:g} A", i_olp <= P.SCR["itsm_10ms"], ""))
        i_pw = P.i_olp_power()
        i2t_pw, _, _ = P.crowbar_surge(pk0, i_pw)
        _, p_pw, _, duty_pw = P.crowbar_hiccup(i_pw)
        out.append((f"sensitivity: LRS-50-5 holding its OLP power ({P.LRS['olp'][1]:.0%} of 50 W, the datasheet "
                    f"figure) into the SCR: {i_pw:.1f} A; I2t {i2t_pw:.1f} A2s <= {P.SCR['i2t']:g} A2s, peak <= ITSM "
                    f"{P.SCR['itsm_10ms']:g} A", i2t_pw <= P.SCR["i2t"] and i_pw <= P.SCR["itsm_10ms"], ""))
        p_rated = P.LRS["rated_a"] * 5.0
        out.append((f"AC side while the SCR holds the output: at most {i_olp:.0f} A x {p_on / i_olp:.2f} V = "
                    f"{p_on:.0f} W out, below the {p_rated:.0f} W rating, so the input current stays below its "
                    f"rated-load value and the {P.FUSE_A:g} A fuse does not open (the crowbar relies on the "
                    "LRS-50-5 OLP, not on the fuse)", p_on < p_rated, ""))
        notes.append(f"LRS-50-5 OVP {P.LRS['ovp'][0]}-{P.LRS['ovp'][1]} V and crowbar {lo:.2f}-{hi:.2f} V overlap: "
                     "whichever acts first stops the rise (OVP: shut down until re-powered; crowbar: OLP hiccup)")
        notes.append(f"crowbar: the SCR's {i2t:.1f} A2s are compared with the 10 ms rating; the capacitor discharge "
                     "lasts microseconds and the TYN610 datasheet gives no rating below 1 ms (Fig. 7), nor for "
                     f"turn-on dI/dt above {P.SCR['didt']:g} A/us with a weaker gate drive than its 100 mA test: "
                     "UNVERIFIED, bench item (fire it 10 times, then check it still blocks)")
        notes.append(f"crowbar hiccup: {p_on:.1f} W in the SCR at {i_olp:.0f} A (ASSUMED current; Vto {P.SCR['vto']} V "
                     f"+ Rt {P.SCR['rt']} ohm, maximum values); without a heatsink it may average {p_ok:.2f} W at "
                     f"{P.T_AMB_MAX} C (Rth(j-a) {P.SCR['rth_ja']:g} C/W): an OLP hiccup duty up to {duty:.1%} "
                     f"({duty_pw:.1%} in the {i_pw:.0f} A / {p_pw:.0f} W sensitivity case). The LRS-50-5 datasheet "
                     "gives no hiccup duty and no short-circuit current: bench item (fire the crowbar with R2 = 3.3k, "
                     "measure the SCR current (peak and hiccup duty), SCR case temperature after 5 minutes); rule: "
                     "machine dark and the supply ticking -> switch off at the inlet")
        a_in = P.LRS["ac_in_typ"][0] * P.LRS["ac_in_typ"][1] / P.MAINS_V
        notes.append(f"crowbar sensitivity, AC side: at {p_pw:.0f} W out the input current is about "
                     f"{p_pw / (P.LRS['rated_a'] * 5.0):.1f} x its rated-load value ({a_in:.2f} A typ at "
                     f"{P.MAINS_V} VAC -> about {a_in * p_pw / (P.LRS['rated_a'] * 5.0):.2f} A, efficiency at "
                     f"overload not given), below the {P.FUSE_A:g} A fuse; the fuse still does not open")
        rip = 2 * (lo - P.V_SET * (1 + P.LRS["tol"]))
        notes.append(f"crowbar nuisance trip: the ripple at T0 must stay below {rip:.2f} Vp-p (2 x (lowest trip - "
                     "set point - 2 %)); the LRS-50-5 is in burst mode below 50 % load (datasheet note 7): "
                     "bench item, with the ripple measurement")
        t1, p1, b1 = P.crowbar_transient(branches=[P.BRANCHES[1][:2] + ([P.BRANCHES[1][2][0]],) +
                                                  ((P.BRANCHES[1][2][0],), P.BRANCHES[1][4])])
        notes.append(f"crowbar during bring-up with a single breadboard on the supply: a supply fault would take T0 "
                     f"to {p1:.2f} V and that breadboard's capacitor to {b1:.2f} V in the same model (less "
                     "capacitance to slow the rise); the full machine stays below 7 V (check above)")
        notes.append(f"crowbar idle current {P.crowbar_idle_a() * 1e3:.1f} mA (R1 + R2 at {P.v_adj_high():.2f} V); "
                     "U1 and Q1 off")
        return out, notes
    finally:
        P.CROWBAR.clear()
        P.CROWBAR.update(saved)


def parts_notes(res):
    import report
    orders = report.order_lines()
    red, black = P.wire_metres()
    q = {k: int(orders[v]["qty_ordered"]) for k, v in (("tb", "Terminal block BR-500C 2P"),
                                                       ("fork", "Insulated fork terminal JOPF 0514 (AWG16-22 4.3mm)"),
                                                       ("c100", "Electrolytic 16V 100uF 105C 5x12"))}
    t = report.topup_lines()
    tb_t = t.get("Terminal block BR-500C 2P", 0)
    return [f"terminal blocks BR-500C 2P: {P.TERMINAL_BLOCKS} used, {q['tb']} ordered + {tb_t} in the 12-06 top-up "
            "(DL-024, PLANNED)"
            + (" (SHORT)" if P.TERMINAL_BLOCKS > q["tb"] + tb_t else ""),
            f"fork terminals: 5 used (LRS-50-5 terminals 1-5), {q['fork']} ordered",
            f"100 uF: 55 breadboards + {P.BULK_DIST} on the distribution board = {55 + P.BULK_DIST}, "
            f"{q['c100']} ordered",
            f"18 AWG red {red:.1f} m, black {black:.1f} m of 10 m each (lengths ASSUMED)",
            f"0.6 mm solid wire for rail links, bridges and pigtails: about {P.solid_metres():.0f} m "
            f"(+{t.get('Solid wire 0.6 mm 3-colour (1 m)', 0)} m in the 12-06 top-up)",
            f"earth wire: {t.get('UL1007 18AWG green 10 m', 0)} x 10 m UL1007 18 AWG green in the 12-06 top-up"]


def faults(per, built):
    """Each injected fault must make at least one check fail."""
    out = []
    saved = copy.deepcopy(P.BRANCHES)
    try:
        P.BRANCHES[2] = (P.BRANCHES[2][0], P.BRANCHES[2][1], P.BRANCHES[2][2][:-1], P.BRANCHES[2][3],
                         P.BRANCHES[2][4])
        caught = not all(ok for _, ok, _ in coverage(built, P.BRANCHES))
        out.append(("fault: BB24 left out of branch T3 -> caught", caught, ""))
        P.BRANCHES[:] = copy.deepcopy(saved)
        P.BRANCHES[0] = (P.BRANCHES[0][0], P.BRANCHES[0][1], P.BRANCHES[0][2], (4, 12), P.BRANCHES[0][4])
        caught = not all(ok for _, ok, _ in coverage(built, P.BRANCHES))
        out.append(("fault: branch T1 also fed at BB12 (outside its breadboards) -> caught", caught, ""))
    finally:
        P.BRANCHES[:] = saved
    v = P.V_SET
    try:
        P.V_SET = 5.45
        caught = not all(ok for _, ok, _ in supply_checks(P.solve(per, built)))
        out.append(("fault: set point 5.45 V -> caught (chip supply above 5.5 V)", caught, ""))
        P.V_SET = 4.9
        caught = not all(ok for _, ok, _ in supply_checks(P.solve(per, built)))
        out.append(("fault: set point 4.9 V -> caught (chip supply below 4.5 V)", caught, ""))
    finally:
        P.V_SET = v
    for what, cb, why in (("R2 3.3k (the bench firing test value) left in", dict(r2=3300.0), "fires in normal use"),
                          ("R1 and R2 swapped", dict(r1=1000.0, r2=1500.0), "fires in normal use"),
                          ("R1 3.3k instead of 1.5k", dict(r1=3300.0), "trips above 7 V"),
                          ("R5 || R6 replaced by one 1k", dict(r_g=1000.0), "gate drive too weak"),
                          ("R3 a single 1k (one of the pair left out)", dict(r3=1000.0),
                           "Q1 turns on below U1's Imin")):
        caught = not all(ok for _, ok, _ in crowbar_checks({**P.CROWBAR, **cb})[0])
        out.append((f"fault: crowbar {what} -> caught ({why})", caught, ""))
    return out


def main():
    per, built = P.loads()
    res = P.solve(per, built)
    mf = P.margin_factor(per, built)
    ac, notes = ac_checks(res)
    crow, crow_notes = crowbar_checks()
    notes += crow_notes
    sections = [
        ("coverage", coverage(built, P.BRANCHES)),
        ("loads", load_checks(res)),
        ("supply", supply_checks(res)),
        ("margin", [(f"every ASSUMED resistance may grow x{mf:.2f} before a chip falls below {P.V_CHIP_MIN} V",
                     mf >= 1.0, "")]),
        ("noise margins", noise_checks(res, built)),
        ("connector GND pins", gnd_wire_checks(res)),
        ("AC side", ac),
        ("supply crowbar", crow),
        ("fault injection", faults(per, built)),
    ]
    fails = 0
    for title, rows in sections:
        print(f"== {title}")
        for name, ok, info in rows:
            print(("ok    " if ok else "FAIL  ") + name + (f"  [{info}]" if info and not ok else ""))
            fails += not ok
    print("== notes (not pass / fail)")
    for n in notes + parts_notes(res):
        print("note  " + n)
    print("PROBLEMS:", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
