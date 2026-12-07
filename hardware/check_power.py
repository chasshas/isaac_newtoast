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
7. AC side: fuse against the input current; notes for what the datasheets cannot settle (inrush I2t, OVP,
   short-circuit current into a branch).
8. Fault injection: a breadboard left out of every branch, a set point too high, a feed outside its branch;
   each must be caught.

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
    notes.append(f"OVP {P.LRS['ovp'][0]}-{P.LRS['ovp'][1]} V: a supply fault can reach {P.LRS['ovp'][1]} V before "
                 f"the shutdown, above the chips' {P.V_ABS_MAX} V absolute maximum (no crowbar yet: the owner asked for one to be designed, 2026-12-07)")
    lo, hi = P.LRS["olp"]
    i_sc = hi * P.LRS["rated_a"]
    half = i_sc / 2                     # links and bridges are pairs of jumpers
    notes.append(f"short circuit across a breadboard's rails: the LRS-50-5 delivers up to {i_sc:.0f} A "
                 f"({hi:.0%} OLP) before it hiccups; the rail jumpers are pairs, so about {half:.1f} A each: "
                 f"{half ** 2 * P.r_wire(P.L['bridge'], P.A_SOLID):.1f} W in a {P.L['bridge'] * 100:.0f} cm "
                 f"0.6 mm bridge and {half ** 2 * P.R['bb_contact']:.1f} W in a "
                 f"{P.R['bb_contact'] * 1e3:.0f} mohm breadboard contact (ASSUMED) until the short is removed "
                 "(owner, 2026-12-07: no fuse per branch; meter each branch for a VCC-GND short before connecting it)")
    return out, notes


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
    return out


def main():
    per, built = P.loads()
    res = P.solve(per, built)
    mf = P.margin_factor(per, built)
    ac, notes = ac_checks(res)
    sections = [
        ("coverage", coverage(built, P.BRANCHES)),
        ("loads", load_checks(res)),
        ("supply", supply_checks(res)),
        ("margin", [(f"every ASSUMED resistance may grow x{mf:.2f} before a chip falls below {P.V_CHIP_MIN} V",
                     mf >= 1.0, "")]),
        ("noise margins", noise_checks(res, built)),
        ("connector GND pins", gnd_wire_checks(res)),
        ("AC side", ac),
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
