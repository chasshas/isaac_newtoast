#!/usr/bin/env python3
"""Build outputs from the netlists into build/hw/, for each board (<b> = cpu: hardware/cpu.py, clock:
hardware/clock.py, io: hardware/ioboard.py, video: hardware/video.py):

- <b>_wirelist.md   per module: breadboard, chip, pin by pin: net and where else the net goes; off-board nets
- <b>_netlist.csv   one row per pin: net, ref, pin number, pin name, part, function, module, breadboard
- <b>_parts.md      parts count vs the 12-01 order (docs/order-2026-12-01.csv), breadboard plan
- parts_summary.md  every netlisted board together vs the 12-01 order and the planned 12-06 top-up
                    (docs/order-2026-12-06-topup.csv, DL-024): what is left, what is short
- video_timing_rom.bin  image of the video card's timing flash (hardware/video.py timing_rom(), DL-022)
- connectors.md     inter-board connector pinout (hardware/connectors.py, DL-021) with the tap pin of every wire
- power_wirelist.md AC wiring, trunk, distribution board, branches, rail jumpers (hardware/power.py, DL-023)
- power_budget.md   current bound per breadboard and module, worst-case supply at every breadboard, assumptions

    python3 hardware/report.py
"""
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import clock  # noqa: E402
import connectors  # noqa: E402
import cpu  # noqa: E402
import ioboard  # noqa: E402
import power  # noqa: E402
import video  # noqa: E402
from parts import PARTS, pin_names  # noqa: E402

OUT = ROOT / "build" / "hw"
# wire list status of boards the owner has reviewed; the others stay "PROPOSED netlist, ... not reviewed by the owner"
WIRELIST_STATUS = {
    "cpu": "netlist revision 2 and the DL-019 reset change accepted by the owner 2026-12-07 (DL-018, DL-019; the "
           "DL-028 jumper details PROPOSED)",
    "clock": "netlist accepted by the owner 2026-12-07 (DL-019)",
    "io": "netlist accepted by the owner 2026-12-07 with the SOUND b1 tone on/off bit (DL-020, DL-032)",
    "video": "netlist accepted by the owner 2026-12-07 (DL-022; pixel-rate timing required at 25 C, bench check)",
}

# part type -> order line (item text prefix in docs/order-2026-12-01.csv)
ORDER_ITEM = {
    "74HC00": "74HC00 (DIP)", "74HC02": "74HC02 (DIP)", "74HC10": "74HC10 (DIP)", "74HC04": "74HC04 (DIP)", "74HC08": "SN74HC08N (DIP)",
    "74HC32": "74HC32 (DIP)", "74HC74": "74HC74 (DIP)", "74HC86": "74HC86 (DIP)", "74HC138": "74HC138 (DIP)",
    "74HC139": "74HC139 (DIP)", "74HC151": "74HC151N (DIP)", "74HC153": "74HC153 (DIP)", "74HC157": "74HC157 (DIP)",
    "74HC161": "74HC161 (DIP)", "74HC193": "74HC193N (DIP)", "74HC245": "74HC245 (DIP)", "74HC283": "74HC283N (DIP)",
    "74HC574": "74HC574 (DIP)", "SST39SF010A": "SST39SF010A-55-4C-NHE (PLCC32)",
    "CS18LV02565": "CS18LV02565PCR70 (DIP28 32Kx8 70ns)", "SIP9_10K": "SIP 9x103J 10k", "SIP9_1K": "SIP 9x102J 1k",
    "R10K": "Resistor 1/4W 5% 10k", "R1K": "Resistor 1/4W 5% 1k", "LED3_R": "LED 3mm red (3R4HT)", "LED3_G": "LED 3mm green (3G4HT)",
    "LED3_Y": "LED 3mm yellow (3Y4HT)",
    "74HC21": "74HC21N (DIP)", "74HC125": "74HC125 (DIP)", "74HC273": "74HC273 (DIP)", "74HCT245": "74HCT245D (SO20)",
    "R1K5": "Resistor 1/4W 5% 1.5k", "R3K3": "Resistor 1/4W 5% 3.3k", "TOGGLE": "Toggle switch MTS-102",
    "74HC11": "74HC11N (DIP)", "74HC14": "74HC14 (DIP)", "74HC165": "74HC165N (DIP)",
    "R820": "Resistor 1/4W 5% 820R", "R680": "Resistor 1/4W 5% 680R", "R1K3": "Resistor 1/4W 5% 1.3k",
}
BB_COLUMNS = 63          # MB-102 830-point breadboard: 63 columns per half (datasheet not saved: UNVERIFIED)
BB_USABLE = 56           # leave room at the ends for the bus and power jumpers

# board key, design function, module order, title, source file
BOARDS = [("cpu", cpu.design, cpu.MODULES, "CPU board", "hardware/cpu.py", False),
          ("clock", clock.design, clock.MODULES, "Clock module and control panel", "hardware/clock.py", True),
          ("io", ioboard.design, ioboard.MODULES, "I/O board", "hardware/ioboard.py", True),
          ("video", video.design, video.MODULES, "Video card", "hardware/video.py", True)]


def is_ic(c):
    return not PARTS[c.ptype].get("passive")


def function(c):
    if c.units:
        used = [u for u in c.units if u]
        return "; ".join(used) if used else "(unused)"
    return c.label


def plan_breadboards(d, modules, offset=0, pack=False):
    """Assign ICs to breadboards in module order: DIP-n takes n/2 columns + 2 for spacing; each LED group of
    8 (+ SIP) is assumed on the same board, 10 columns on the other half. A starting proposal for the build.
    Boards are numbered from offset + 1 (machine-wide numbering). pack: fill a board across module boundaries
    (small boards), else each module starts a new breadboard."""
    boards = []
    cur, used = [], 0
    for m in modules:
        chips = [c for c in d.chips if c.module == m and is_ic(c)]
        if not pack and cur:
            boards.append((m_prev, cur))
            cur, used = [], 0
        m_prev = m
        for c in chips:
            w = PARTS[c.ptype]["npins"] // 2 + 2
            if cur and used + w > BB_USABLE:
                boards.append((m, cur)); cur, used = [], 0
            cur.append(c); used += w
    if cur:
        boards.append((m_prev, cur))
    if pack:      # a packed board is named after every module on it
        boards = [(" + ".join(dict.fromkeys(c.module for c in chips)), chips) for _, chips in boards]
    where = {}
    for i, (m, chips) in enumerate(boards, offset + 1):
        for c in chips:
            where[c.ref] = f"BB{i}"
    for c in d.chips:      # passives go with the board of the chip they connect to
        if c.ref not in where:
            for pin, net in c.conn.items():
                others = [x for x, _ in d.nets[net] if x is not c and x.ref in where]
                if others and net not in ("VCC", "GND"):
                    where[c.ref] = where[others[0].ref]
                    break
    return boards, where


def order_lines():
    rows = list(csv.DictReader(open(ROOT / "docs" / "order-2026-12-01.csv", encoding="utf-8")))
    return {r["item"]: r for r in rows}


def topup_lines():
    """The 12-06 top-up order (DL-024): item -> quantity. PLANNED: not recorded as placed or delivered."""
    rows = csv.DictReader(open(ROOT / "docs" / "order-2026-12-06-topup.csv", encoding="utf-8"))
    return {r["item"]: int(r["qty"]) for r in rows}


def board(key, design, modules, title, source, bb_offset=0, pack=False):
    """Write the three files of one board. Returns (design, parts Counter, breadboards used, problems, plan) with
    plan = (breadboards, breadboard of each ref)."""
    d, problems = design()
    if problems:
        print(f"{title}: static check failed:", *problems, sep="\n  ")
        return d, Counter(), 0, problems, ([], {})
    OUT.mkdir(parents=True, exist_ok=True)
    boards, where = plan_breadboards(d, modules, bb_offset, pack)
    ref_of = {id(c): c.ref for c in d.chips}

    # ---------------------------------------------------------------- net list
    with open(OUT / f"{key}_netlist.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["net", "ref", "pin", "pin_name", "part", "function", "module", "breadboard"])
        for net in sorted(d.nets, key=str):
            for c, pin in sorted(d.nets[net], key=lambda x: (x[0].ref, x[1])):
                num = {v: k for k, v in pin_names(c.ptype).items()}.get(pin, pin) if is_ic(c) else pin
                w.writerow([net, c.ref, num, pin, c.ptype, function(c), c.module, where.get(c.ref, "")])

    # ---------------------------------------------------------------- wire list
    L = [f"# {title} wire list (generated by hardware/report.py from {source}; do not edit)", "",
         f"Status: {WIRELIST_STATUS.get(key, 'PROPOSED netlist')}, simulated (`python3 hardware/check_{key}.py`), "
         f"{'not built' if key in WIRELIST_STATUS else 'not reviewed by the owner, not built'}. Pin numbers: DIP packages, from the datasheets in "
         "`tests/datasheets/`. Every IC also gets VCC, GND and a 0.1 uF capacitor next to its VCC pin.", "",
         "Columns: pin, pin name, net, other pins on the net (ref.pin). Unused inputs are tied to GND "
         "(or VCC for an active-low enable of an unused 139/153 half); unused outputs stay open.", ""]
    for i, (m, chips) in enumerate(boards, bb_offset + 1):
        L.append(f"## BB{i} ({m})")
        L.append("")
        for c in chips:
            L.append(f"### {c.ref} {c.ptype}: {function(c)}")
            L.append("")
            L.append("| pin | name | net | also on the net |")
            L.append("|---|---|---|---|")
            names = pin_names(c.ptype)
            for num in sorted(names):
                nm = names[num]
                net = c.conn.get(nm)
                if net is None:
                    L.append(f"| {num} | {nm} | (open) | |")
                    continue
                if net in ("VCC", "GND"):
                    L.append(f"| {num} | {nm} | **{net}** | |")
                    continue
                others = [f"{x.ref}.{({v: k for k, v in pin_names(x.ptype).items()}.get(p, p) if is_ic(x) else p)}"
                          + ("" if where.get(x.ref) == f"BB{i}" else f" ({where.get(x.ref, '?')})")
                          for x, p in d.nets[net] if not (x is c and p == nm)]
                pull = f" (pull-{d.pulls[net]})" if net in d.pulls else ""
                L.append(f"| {num} | {nm} | {net}{pull} | {', '.join(others[:12])}{' ...' if len(others) > 12 else ''} |")
            L.append("")
    ext = sorted(n for n in d.externals if n in d.nets)
    L += ["## Off-board connections", "",
          "Nets that leave this board (connectors, panel, parts not in this netlist). Pins: ref.pin on this board.", "",
          "| net | what | pins on this board |", "|---|---|---|"]
    for n in ext:
        pins = [f"{x.ref}.{({v: k for k, v in pin_names(x.ptype).items()}.get(p, p) if is_ic(x) else p)}"
                for x, p in d.nets[n]]
        L.append(f"| {n} | {d.externals[n]} | {', '.join(pins[:10])}{' ...' if len(pins) > 10 else ''} |")
    L.append("")
    passives = [c for c in d.chips if not is_ic(c)]
    L.append("## Passives (LEDs, SIP resistor networks, pull resistors)")
    L.append("")
    L.append("| ref | part | function | breadboard | connections |")
    L.append("|---|---|---|---|---|")
    for c in passives:
        conns = ", ".join(f"{p}: {n}" for p, n in sorted(c.conn.items(), key=lambda x: (not x[0].isdigit(), int(x[0]) if x[0].isdigit() else 0, x[0])))
        L.append(f"| {c.ref} | {c.ptype} | {c.label} | {where.get(c.ref, '')} | {conns} |")
    (OUT / f"{key}_wirelist.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")

    # ---------------------------------------------------------------- parts vs order
    need = Counter(c.ptype for c in d.chips if c.ptype != "HDR")   # HDR: connector to an off-board module
    ics = sum(1 for c in d.chips if is_ic(c))
    orders = order_lines()
    P = [f"# {title} parts count vs the 12-01 order (generated by hardware/report.py; do not edit)", "",
         f"Netlist: {ics} ICs, {len(passives)} passives, {len(boards)} breadboards (plan below). "
         "Order figures: `docs/order-2026-12-01.csv` (qty_ordered). The 74HC245 x10 of the owner's decision of "
         "2026-12-03 are already in the 12-01 list's 35 (DL-031), not a separate purchase.", "",
         f"\"left\" below is the order minus this board only; `parts_summary.md` subtracts every netlisted "
         "board.", "",
         f"| part | {title} | ordered | ordered minus this board | order note |", "|---|---|---|---|---|"]
    for pt in sorted(need, key=lambda p: (not is_ic(next(c for c in d.chips if c.ptype == p)), p)):
        item = ORDER_ITEM.get(pt)
        r = orders.get(item, {})
        q = int(r["qty_ordered"]) if r else 0
        left = q - need[pt]
        flag = " **SHORT**" if left < 0 else ""
        note = (r.get("purpose_notes", "") or "")[:70]
        P.append(f"| {pt} | {need[pt]} | {q} | {left}{flag} | {note} |")
    caps = ics
    P.append(f"| 0.1 uF decoupling | {caps} | {orders['Mono cap 0.1uF 50V']['qty_ordered']} | "
             f"{int(orders['Mono cap 0.1uF 50V']['qty_ordered']) - caps} | one per IC |")
    P.append(f"| 100 uF per breadboard | {len(boards)} | {orders['Electrolytic 16V 100uF 105C 5x12']['qty_ordered']} | "
             f"{int(orders['Electrolytic 16V 100uF 105C 5x12']['qty_ordered']) - len(boards)} | |")
    P.append(f"| breadboard MB-102 | {len(boards)} | {orders['Breadboard 830-pin MB-102']['qty_ordered']} | "
             f"{int(orders['Breadboard 830-pin MB-102']['qty_ordered']) - len(boards)} | |")
    P += ["", "## Breadboard plan (proposal)", "",
          f"Columns per board assumed {BB_USABLE} of {BB_COLUMNS} (MB-102 figure not from a saved datasheet: "
          "UNVERIFIED); a DIP-n takes n/2 + 2 columns. LED groups sit on the same board as their chip.", "",
          "| board | module | chips |", "|---|---|---|"]
    for i, (m, chips) in enumerate(boards, bb_offset + 1):
        P.append(f"| BB{i} | {m} | " + ", ".join(f"{c.ref} {c.ptype} ({function(c)[:40]})" for c in chips) + " |")
    # fan-out
    fo = d.fanout()
    heavy = sorted(((n, k) for n, k in fo.items() if k >= 10), key=lambda x: -x[1])
    P += ["", "## Heavily loaded nets (10 or more inputs)", "",
          "Each HC input is a capacitive load; see R3-S1 (150 pF rows in `tests/timing_b2.py`).", "",
          "| net | inputs |", "|---|---|"]
    P += [f"| {n} | {k} |" for n, k in heavy]
    (OUT / f"{key}_parts.md").write_text("\n".join(P) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}/{key}_wirelist.md, {key}_netlist.csv, {key}_parts.md "
          f"({ics} ICs, {len(boards)} breadboards)")
    need["0.1 uF decoupling"] = ics
    return d, need, len(boards), [], (boards, where)


def pin_num(c, p):
    return {v: k for k, v in pin_names(c.ptype).items()}.get(p, p) if is_ic(c) else p


def connector_report(built):
    """connectors.md: the pinout of each inter-board connector and, per board, the pin each wire lands on.
    built: board key -> (design, (breadboards, breadboard of each ref), first breadboard number)."""
    L = ["# Inter-board connectors (generated by hardware/report.py from hardware/connectors.py; do not edit)", "",
         "Status: pinout accepted by the owner 2026-12-07 (DL-021; the reserved nIRQ / nNMI names PROPOSED until "
         "phase 2), checked against the board netlists by `python3 hardware/check_connectors.py`; not built. No aliases or codes assigned: connectors are named by function.", "",
         "Exhibition 1 builds every pin as one jumper wire between the tap pins below (a tap is a pin of that net "
         "on the breadboard nearest to the connector's place on the board; the board's own wire list carries the "
         "net on from there). A GND pin is a wire between the two boards' GND rails, bundled with the signals "
         "next to it. \"not wired\" = no load on that board in exhibition 1: the pin keeps its number for a "
         "later header or ribbon cable (none on the 12-01 order). Power comes from the power distribution board.",
         ""]
    for conn in connectors.CONNECTORS:
        boards = conn["boards"]
        anchor = {}
        for b in boards:
            if b in built and conn["at"].get(b):
                d, (plan, where), first = built[b]
                k = next(i for i, (m, _) in enumerate(plan) if conn["at"][b] in m.split(" + "))
                anchor[b] = first + k
        L += [f"## {conn['title']}", "", conn["desc"], "",
              "Place: " + ", ".join(f"{connectors.BOARD_TITLE[b]} BB{anchor[b]}" if b in anchor
                                    else f"{connectors.BOARD_TITLE[b]} (not netlisted)" for b in boards), "",
              "| pin | signal | from | " + " | ".join(connectors.BOARD_TITLE[b] for b in boards) + " | note |",
              "|---|---|---|" + "---|" * len(boards) + "---|"]
        wires = 0
        for n, net, drv, note in connectors.numbered(conn):
            cells = []
            for b in boards:
                if b not in built:
                    cells.append("(not netlisted)")
                    continue
                d, (plan, where), first = built[b]
                if net == "GND":
                    cells.append(f"GND rail BB{anchor[b]}")
                    continue
                if net is None or net not in d.nets:
                    cells.append("not wired")
                    continue
                pins = [(c, p) for c, p in d.nets[net] if where.get(c.ref)]
                pins.sort(key=lambda cp: (not is_ic(cp[0]), abs(int(where[cp[0].ref][2:]) - anchor[b]),
                                          cp[0].ref, str(cp[1])))
                c, p = pins[0]
                cells.append(f"{c.ref}.{pin_num(c, p)} ({where[c.ref]})")
            wired = sum(1 for x in cells if x not in ("not wired", "(not netlisted)"))
            wires += wired >= 2
            src = "—" if net == "GND" else "reserved" if drv == "reserved" else connectors.BOARD_TITLE[drv]
            L.append(f"| {n} | {net or '—'} | {src} | " + " | ".join(cells) + f" | {note} |")
        nb = [b for b in boards if b in built]
        L += ["", f"Wires between the {' and '.join(connectors.BOARD_TITLE[b] for b in nb)}: {wires} "
              f"(of {len(conn['pins'])} pins).", ""]
    (OUT / "connectors.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}/connectors.md")


def summary(results):
    """parts_summary.md: every netlisted board vs the order."""
    orders = order_lines()
    keys = [k for k, *_ in BOARDS]
    titles = [t for _, _, _, t, _, _ in BOARDS]
    parts = sorted({p for _, need, _ in results for p in need} - {"0.1 uF decoupling"},
                   key=lambda p: (p not in PARTS or bool(PARTS[p].get("passive")), p))
    extra = {"0.1 uF decoupling": "Mono cap 0.1uF 50V", "breadboard MB-102": "Breadboard 830-pin MB-102",
             "100 uF per breadboard": "Electrolytic 16V 100uF 105C 5x12"}
    topup = topup_lines()
    S = ["# Parts used by the netlisted boards vs the 12-01 order and the 12-06 top-up (generated by hardware/report.py; "
         "do not edit)", "",
         "Boards netlisted: " + ", ".join(f"{t} (`{k}_parts.md`)" for k, t in zip(keys, titles)) + ". "
         "\"left\" is what remains after every board of exhibition 1 (the tone generator is on the I/O board); "
         "a negative \"left\" is short on the 12-01 order. \"top-up\" is the 12-06 top-up order "
         "(`docs/order-2026-12-06-topup.csv`, DL-024): PLANNED, not recorded as placed or delivered; \"with top-up\" "
         "counts it. The 74HC245 x10 of the owner's decision of 2026-12-03 are already in the 12-01 list's 35 "
         "(DL-031), not a separate purchase. Parts on the order that no netlist uses (74HC595, NE555, tact switches, "
         "...) are not listed, nor the parts modelled as off-board connections: the 25 MHz oscillator can and the "
         "VGA D-SUB on the video card, the 4 MHz oscillator, the ESP32-S3 board, the LM386 module, the piezo "
         "stage.", "",
         "| part | " + " | ".join(titles) + " | total | ordered | left | top-up | with top-up | order note |",
         "|---|" + "---|" * len(titles) + "---|---|---|---|---|---|"]
    bb = [n for _, _, n in results]
    for pt in parts + list(extra):
        if pt in extra:
            per = [need.get("0.1 uF decoupling", 0) for _, need, _ in results] if pt == "0.1 uF decoupling" else bb
            item = extra[pt]
        else:
            per = [need.get(pt, 0) for _, need, _ in results]
            item = ORDER_ITEM.get(pt)
        r = orders.get(item, {})
        q = int(r["qty_ordered"]) if r else 0
        left = q - sum(per)
        flag = " **SHORT**" if left < 0 else ""
        t = topup.get(item, 0)
        flag_t = " **SHORT**" if left + t < 0 else ""
        S.append(f"| {pt} | " + " | ".join(str(x) for x in per) + f" | {sum(per)} | {q} | {left}{flag} | "
                 f"{t or ''} | {left + t}{flag_t} | {(r.get('purpose_notes', '') or '')[:60]} |")
    (OUT / "parts_summary.md").write_text("\n".join(S) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}/parts_summary.md")
    orders_ = {p: int(orders[ORDER_ITEM[p]]["qty_ordered"]) for p in parts if p in ORDER_ITEM and ORDER_ITEM[p] in orders}
    for p, q in orders_.items():
        tot = sum(need.get(p, 0) for _, need, _ in results)
        t = topup.get(ORDER_ITEM[p], 0)
        if tot > q + t:
            print(f"  SHORT: {p} netlisted boards need {tot}, ordered {q} + top-up {t}")


def power_report():
    """power_wirelist.md and power_budget.md from hardware/power.py (DL-023)."""
    P = power
    per, built = P.loads()
    res = P.solve(per, built)
    mf = P.margin_factor(per, built)
    orders = order_lines()
    title_of = {first + k: f"{title} ({m})" for key, title, d, where, plan, first in built
                for k, (m, _) in enumerate(plan)}
    ics_on = Counter(int(where[c.ref][2:]) for key, title, d, where, plan, first in built for c in d.chips
                     if is_ic(c) and c.ref in where)
    v_lo = P.V_SET * (1 - P.LRS["tol"]) - P.LRS["ripple_pp"] / 2
    W = ["# Power distribution wire list (generated by hardware/report.py from hardware/power.py; do not edit)", "",
         "Status: accepted by the owner 2026-12-07 (DL-023), checked by `python3 hardware/check_power.py`; not "
         "built. Before a branch is connected to its terminal block, check its VCC-GND with a meter for a short "
         "(no per-branch fuse). The Pico 2 W runs from its own USB; the ESP32-S3 board never has USB to a PC and "
         f"the T8 pigtail at once. Supply crowbar: PROPOSED ({P.CROWBAR_DL}, section below; not reviewed by the owner). Supply figures: Mean Well LRS-50 specification (`tests/datasheets/lrs-50.pdf`, LRS-50-5 column). "
         "Lengths and contact resistances are ASSUMED (layout not fixed): `power_budget.md` lists them.", "",
         "## AC side (mains: an experienced adult wires and checks it; LRS-50-5 terminal cover on, DL-003)", "",
         "| from | to | wire |", "|---|---|---|"]
    W += [f"| {a} | {b} | {w} |" for a, b, w in P.AC_WIRES]
    W += ["",
          f"- Fuse: {P.FUSE_A:g} A time-lag 5x20 in the inlet (DL-006). LRS-50-5 input {P.LRS['ac_in_typ'][0]} A typ "
          f"at {P.LRS['ac_in_typ'][1]} VAC and rated load; inrush {P.LRS['inrush_typ'][0]} A typ cold start: the "
          "fuse's I2t is not known (no fuse datasheet saved), so switch the machine on cold 20 times on the bench.",
          "- The inlet's terminal layout (which tab is L, N, earth; whether the switch breaks both poles) is not from "
          "a saved datasheet: identify the tabs with a continuity tester before wiring. Korean sockets are not "
          "polarized, so \"L\" may carry neutral: treat both AC wires as live.",
          "- Earth: plug earth pin -> inlet earth tab -> LRS-50-5 FG (terminal 3, the metal case). Check the plug "
          "earth pin to the LRS case with a continuity tester before the first power-on.",
          "- The DC output is not tied to FG (floating); the VGA monitor and a USB-connected PC tie GND to their own "
          "earth through their cables.", "",
          f"## Set point", "",
          f"Turn the LRS-50-5 ADJ trimmer to **{P.V_SET:.2f} V** measured across its terminals 5 (+V) and 4 (-V) "
          "with the whole machine running. With the datasheet's +-2 % this keeps every chip between "
          f"{P.V_CHIP_MIN} V and {P.v_high_at_chip():.3f} V (limit {P.V_CHIP_MAX} V, CS18LV02565 / SST39SF010A).", "",
          "## Trunk (LRS-50-5 -> distribution board)", "",
          "| from | to | wire | length |", "|---|---|---|---|"]
    W += [f"| {a} | {b} | {w} | {ln:g} m |" for a, b, w, ln in P.DC_WIRES]
    W += ["", "## Distribution board (6x8 cm protoboard, next to the LRS-50-5)", "",
          f"- {P.TERMINAL_BLOCKS} two-pole terminal blocks BR-500C 2P in a row: T0 (trunk in), "
          + ", ".join(b[0] for b in P.BRANCHES) + f", {P.MODULE_BRANCH[0]}; pole 1 = VCC, pole 2 = GND on every block.",
          "- VCC bar and GND bar: a length of stripped 18 AWG (or solder-filled tracks) along each row of poles, "
          "soldered to every pole pin.",
          f"- {P.BULK_DIST} x 100 uF 16 V electrolytic across the bars at T0 (minus to GND).",
          "- Label each block with its branch.", "",
          f"## Supply crowbar at T0 ({P.CROWBAR_DL}, PROPOSED)", "",
          "On the distribution board next to T0, across the VCC and GND bars (short leads, the SCR's anode and "
          "cathode soldered straight to the bars). If the LRS-50-5 regulation fails, the crowbar shorts the bars "
          "before the chips reach their 7 V absolute maximum; the LRS-50-5 then hiccups (OLP) until the mains "
          "switch is turned off. **Machine dark and the supply ticking: switch off at the inlet.**", "",
          "| ref | part | connection | DeviceMart | source |", "|---|---|---|---|---|"]
    W += [f"| {r} | {pt} | {c} | {no} | {src} |" for r, pt, c, no, src in P.CROWBAR_PARTS]
    lo, nom, hi = P.crowbar_trip()
    W += ["", f"- Trip {lo:.2f}-{hi:.2f} V at T0 (nominal {nom:.2f} V; `check_power.py`): above the highest normal "
          f"supply {P.v_high_at_chip():.3f} V and the top of the ADJ range {P.v_adj_high():.2f} V, below 7 V.",
          f"- Pins (from the saved datasheets): TYN610 {P.SCR['pins']}; KIA431A {P.REF431['pins']}. The 2N3906 "
          "is a JCET part whose own datasheet is not saved: find E, B, C with a meter (diode test) before "
          "soldering. Keep the SCR's metal tab clear of every other conductor.",
          "- No capacitor on U1's REF or on the SCR gate (it would delay the trip).",
          "- Test before the first power-on of the machine (distribution board alone on the LRS-50-5): fit R2 = "
          "3.3k instead of 1k (trip about 3.6 V): at power-on the SCR fires and the LRS-50-5 ticks (hiccup); note "
          "the SCR case temperature after 5 minutes, switch off, fit R2 = 1k again, power on: the bars must show "
          "the set point (the SCR blocks). Repeat the firing 10 times before the final R2 goes in. During the "
          "R2 = 3.3k firing, measure the SCR current (peak and hiccup duty): the 15 A short-circuit current of the model is ASSUMED (the LRS-50-5 datasheet "
          "gives the overload as 110-150 % of rated output power; up to about 35 A if it holds that power into the "
          "SCR).", "",
          "## Branches (one red / black 18 AWG pair each, twisted together)", "",
          "| block | feeds | breadboards | feed breadboards | length (ASSUMED) | current bound |",
          "|---|---|---|---|---|---|"]
    for tb, title, chain, feed, length in P.BRANCHES:
        W.append(f"| {tb} | {title} | BB{chain[0]}-BB{chain[-1]} | " + ", ".join(f"BB{f}" for f in feed)
                 + f" | {length:g} m | {res['branch'][tb]['i']:.2f} A |")
    mb = P.MODULE_BRANCH
    W.append(f"| {mb[0]} | {mb[1]} | (none) | (module leads) | {mb[2]:g} m | {res['branch'][mb[0]]['i']:.2f} A |")
    W += ["", "At the breadboard end each conductor is soldered to four 0.6 mm solid-wire pigtails (heat-shrink over "
          "the splice): red into the VCC rail and black into the GND rail of the upper and of the lower rail pair "
          "of both feed breadboards.", "",
          "## Rail jumpers (0.6 mm solid wire, red VCC / black GND)", "",
          "The breadboards of a branch are snapped together in a column, long sides touching. On every breadboard: "
          "a **bridge** joins the upper and lower rail pair (VCC to VCC, GND to GND) at both ends (4 jumpers). "
          "Between neighbours: a **link** joins the lower pair of one breadboard to the upper pair of the next "
          "(VCC to VCC, GND to GND) at both ends (4 short jumpers). If a rail is split in the middle (some MB-102 "
          "boards; check with a continuity tester), bridge the split on every rail as well.", "",
          "| branch | jumpers |", "|---|---|"]
    for tb, title, chain, feed, length in P.BRANCHES:
        parts = [f"bridges BB{chain[0]}-BB{chain[-1]} ({4 * len(chain)})",
                 "links " + ", ".join(f"BB{a}-BB{b}" for a, b in zip(chain, chain[1:])) + f" ({4 * (len(chain) - 1)})",
                 "pigtails " + ", ".join(f"BB{f}" for f in feed) + f" ({4 * len(feed)} per conductor pair)"]
        W.append(f"| {tb} | " + "; ".join(parts) + " |")
    W += ["", "## Decoupling", "",
          "Every IC: one 0.1 uF ceramic from its VCC pin to its GND pin, as short as the breadboard allows (the "
          "board wire lists). Every breadboard: one 100 uF 16 V electrolytic across a rail pair (minus to GND), "
          "on the feed breadboards next to the pigtails.", "",
          "| breadboard | board (modules) | ICs (0.1 uF) | 100 uF |", "|---|---|---|---|"]
    W += [f"| BB{n} | {title_of[n]} | {ics_on.get(n, 0)} | 1 |" for n in sorted(title_of)]
    W += ["", f"## Modules branch ({mb[0]})", "",
          "Each module gets its own red / black pigtail pair from the T8 splice to its power pins (or the strip "
          "they sit in), so its current never crosses a rail jumper. Modules on the logic rails:", "",
          "| module | feed | allowance |", "|---|---|---|"]
    for b, net, name, amps, note, feed in P.MODULES:
        W.append(f"| {name} | {'T8 pigtails' if feed != 'rail' else 'rails next to its pins (' + b + ' board)'} | "
                 f"{amps:g} A ({note}) |")
    W += ["", "## Not on these wires", "",
          "Power never runs over the inter-board connectors (DL-021). Their GND pins join the boards' GND rails and "
          "carry a small share of the return current (`check_power.py`)."]
    (OUT / "power_wirelist.md").write_text("\n".join(W) + "\n", encoding="utf-8", newline="\n")

    B = ["# Power budget (generated by hardware/report.py from hardware/power.py; do not edit)", "",
         "Status: accepted by the owner 2026-12-07 (DL-023). Every current is an upper bound (sources below); the supply is solved as a "
         "resistor network with the LRS-50-5 at its lowest "
         f"({P.V_SET:.2f} V - 2 % - ripple / 2 = {v_lo:.3f} V) and every load at its bound.", "",
         "## Totals", "",
         "| what | current bound |", "|---|---|"]
    for key, title, d, where, plan, first in built:
        tot = sum(a for n in range(first, first + len(plan)) for _, a, _ in per[n])
        B.append(f"| {title} (BB{first}-BB{first + len(plan) - 1}) | {tot:.3f} A |")
    B.append(f"| off-board modules on {mb[0]} | {res['branch'][mb[0]]['i']:.3f} A |")
    B.append(f"| **total** | **{res['i_tot']:.3f} A** of {P.LRS['rated_a']:g} A rated "
             f"({res['i_tot'] / P.LRS['rated_a']:.0%}) |")
    B += ["", f"Distribution board: VCC {res['dist_v']:.3f} V, GND {res['dist_g']:.3f} V above the LRS -V terminal "
          f"(supply {res['dist_v'] - res['dist_g']:.3f} V). Every assumed resistance may grow x{mf:.2f} before a chip "
          f"falls below {P.V_CHIP_MIN} V.", "",
          "## Per breadboard", "",
          "Rail potentials at the breadboard; chip supply = worst chip on it (after the breadboard's own rail and "
          "the chip's VCC / GND jumper).", "",
          "| breadboard | branch | current bound | VCC rail | GND rail | worst chip supply |", "|---|---|---|---|---|---|"]
    for n in sorted(res["bb"]):
        b = res["bb"][n]
        B.append(f"| BB{n} | {b['branch']} | {b['i'] * 1e3:.0f} mA | {b['rail_v']:.3f} V | {b['rail_g']:.3f} V | "
                 f"{b['vcc'] - b['gnd']:.3f} V |")
    B += ["", "## Modules", "", "| module | current | supply |", "|---|---|---|"]
    for name, m in res["module"].items():
        B.append(f"| {name} | {m['i']:.2f} A | {m['vcc'] - m['gnd']:.3f} V |")
    B += ["", "## Sources of the figures", "",
          "| figure | value | source |", "|---|---|---|",
          f"| HC static current | {P.ICC_SSI * 1e6:.0f} uA (gates, flip-flops), {P.ICC_MSI * 1e6:.0f} uA (MSI) | "
          "largest ICC in each saved TI datasheet |",
          "| HC dynamic current | Cpd x VCC x f per section + 50 pF x VCC x f per output | Cpd (typical) from the "
          f"saved TI datasheets; VCC {P.V_DYN} V; f per net: CPU board, clock module, I/O board 4 MHz on clock nets, "
          "2 MHz on others; video card 25 MHz OSC25, 12.5 MHz PCLK, 6.25 MHz pixel data, 1.5625 MHz (cell rate) "
          "on others; each chip at its fastest net |",
          f"| CS18LV02565 | {P.SRAM_ICC * 1e3:.0f} mA | ICC max at f = 1/tRC, always counted |",
          f"| SST39SF010A | {P.FLASH_ICC * 1e3:.0f} mA | IDD read max, always counted |",
          f"| 74HCT245 at ESP32 levels | +{P.HCT_DICC * 1e3:.1f} mA per input | SN74HCT245 delta ICC max |",
          f"| LED | {P.LED_I * 1e3:.1f} mA | bound {P.V_CHIP_MAX} V / 1k with Vf = 0 (no LED datasheet saved) |",
          f"| resistors | {P.V_CHIP_MAX} V / R per element | bound |",
          f"| LRS-50-5 | {P.LRS['rated_a']:g} A, +-{P.LRS['tol']:.0%}, {P.LRS['ripple_pp'] * 1e3:.0f} mVp-p, "
          f"adjust {P.LRS['adj'][0]}-{P.LRS['adj'][1]} V | Mean Well LRS-50 specification |",
          f"| copper | {P.RHO_CU * 1e9:.2f} nohm m x {P.WARM} | IEC 60028 annealed copper; x{P.WARM} ASSUMED for "
          "temperature and stranding |",
          f"| 18 AWG | {P.A_18AWG * 1e6:.3f} mm2 | AWG definition |",
          f"| 0.6 mm solid | {P.A_SOLID * 1e6:.3f} mm2 | conductor 0.6 mm: DeviceMart product page 1153807, read 2026-12-06 "
          "(no datasheet) |"]
    B += [f"| crowbar SCR TYN610 | IGT {P.SCR['igt'] * 1e3:.0f} mA, VGT {P.SCR['vgt']} V, ITSM "
          f"{P.SCR['itsm_10ms']:g} A, I2t {P.SCR['i2t']:g} A2s, Vto {P.SCR['vto']} V + Rt {P.SCR['rt']} ohm, "
          f"Rth(j-a) {P.SCR['rth_ja']:g} C/W | ST TYN210-TYN1010 datasheet (`tests/datasheets/tyn610.pdf`) |",
          f"| crowbar reference KIA431A | Vref {P.REF431['vref'][0]}-{P.REF431['vref'][1]} V, +-"
          f"{P.REF431['dvref_temp'] * 1e3:.0f} mV over temperature, Iref <= {P.REF431['iref_max'] * 1e6:g} uA | KEC "
          "KIA431/F/A/AF datasheet (`tests/datasheets/kia431a.pdf`, transcribed in `kia431a.txt`) |",
          f"| crowbar driver 2N3906 | IC <= {P.PNP['ic_max'] * 1e3:.0f} mA, hFE >= {P.PNP['hfe_min_50ma']} at 50 mA | "
          "Fairchild 2N3906 datasheet linked by DeviceMart (`tests/datasheets/2n3906.pdf`; JCET part, own "
          "datasheet not saved) |",
          f"| crowbar timing | {P.T_RESP * 1e6:.0f} us from trip to SCR on | ASSUMED (typical figures only) |",
          f"| crowbar divider current | {P.crowbar_idle_a() * 1e3:.1f} mA | R1 + R2 at {P.v_adj_high():.2f} V; not in "
          "the totals above |"]
    for k, v in P.R.items():
        B.append(f"| contact / rail: {k} | {v * 1e3:.0f} mohm | ASSUMED |")
    for k, v in P.L.items():
        B.append(f"| length: {k} | {v:g} m | ASSUMED |")
    for b, net, name, amps, note, feed in P.MODULES:
        B.append(f"| {name} | {amps:g} A | {note} |")
    B += ["", "## Every load (per breadboard)", ""]
    for n in sorted(k for k in per if isinstance(k, int)):
        B.append(f"### BB{n} ({title_of[n]}): {sum(a for _, a, _ in per[n]) * 1e3:.0f} mA")
        B.append("")
        B += [f"- {w}: {a * 1e3:.2f} mA ({why})" for w, a, why in sorted(per[n], key=lambda x: -x[1])]
        B.append("")
    (OUT / "power_budget.md").write_text("\n".join(B).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}/power_wirelist.md, power_budget.md ({res['i_tot']:.2f} A bound, "
          f"lowest chip supply {min(b['vcc'] - b['gnd'] for b in res['bb'].values()):.3f} V)")
    red, black = P.wire_metres()
    return [("LRS-50-5", 1, "MEANWELL LRS-50-5"), ("AC inlet JR-101-1FR", 1, "AC inlet JR-101-1FR 10A (switch + fuse holder)"),
            ("5x20 2 A time-lag fuse", 1, "Ceramic fuse 5x20 2A slow-blow (ORISEL 55T)"),
            ("insulated fork terminal", 5, "Insulated fork terminal JOPF 0514 (AWG16-22 4.3mm)"),
            ("terminal block BR-500C 2P", P.TERMINAL_BLOCKS, "Terminal block BR-500C 2P"),
            ("protoboard 6x8 cm (distribution board)", 1, None),
            ("100 uF on the distribution board", P.BULK_DIST, None),
            (f"18 AWG red (m, ASSUMED lengths)", round(red, 1), "UL1007 18AWG red 10 m"),
            (f"18 AWG black (m, ASSUMED lengths)", round(black, 1), "UL1007 18AWG black 10 m"),
            ("18 AWG earth wire, green (m)", 0.3, "UL1007 18AWG green 10 m"),
            ("0.6 mm solid wire for power jumpers (m, ASSUMED lengths)", round(P.solid_metres()),
             "Solid wire 0.6 mm 3-colour (1 m)"),
            (f"crowbar SCR1 TYN610 ({P.CROWBAR_DL})", 1, "TYN610 (TO-220AB)"),
            (f"crowbar U1 KIA431A ({P.CROWBAR_DL})", 1, "KIA431A (TO-92)"),
            (f"crowbar Q1 2N3906 ({P.CROWBAR_DL})", 1, "2N3906 (TO-92)"),
            ("crowbar R2, R3a/b, R4a/b, R7: 1 kohm", 6, None),
            ("crowbar R1: 1.5 kohm", 1, None),
            ("crowbar R5, R6: 270 ohm", 2, None)]


def main():
    results, off, bad, built = [], 0, 0, {}
    for key, des, mods, title, src, pack in BOARDS:
        d, need, nbb, probs, plan = board(key, des, mods, title, src, bb_offset=off, pack=pack)
        built[key] = (d, plan, off + 1)
        off += nbb
        bad += bool(probs)
        results.append((key, need, nbb))
    summary(results)
    (OUT / "video_timing_rom.bin").write_bytes(video.timing_rom())
    print(f"wrote {OUT.relative_to(ROOT)}/video_timing_rom.bin")
    if not bad:
        connector_report(built)
        power_parts(power_report())
    return bad


def power_parts(rows):
    """Append the power distribution parts (DL-023) to parts_summary.md."""
    orders = order_lines()
    topup = topup_lines()
    S = ["", "## Power distribution (DL-023, `power_wirelist.md`)", "",
         "| part | used | ordered | top-up (DL-024, PLANNED) |", "|---|---|---|---|"]
    for part, used, item in rows:
        t = topup.get(item, "") if item else ""
        if item and item in orders:
            q = orders[item]["qty_ordered"]
            if item.startswith("UL1007"):
                q = "10 m"
            elif item.startswith("Solid wire"):
                q = f"{q} m ({orders[item]['qty_used_in_design']} m planned for signal wiring)"
                t = f"{t} m" if t else t
            elif int(q) < used:
                q = f"{q} (**SHORT** {used - int(q)})"
        elif item and item in topup:
            q = "not on the 12-01 order"
            t = f"{topup[item]} x 10 m" if item.startswith("UL1007") else f"{topup[item]} (PROPOSED, {power.CROWBAR_DL})"
        else:
            q = {"protoboard 6x8 cm (distribution board)": "13 (12 planned: \"power 1\" among them)",
                 "100 uF on the distribution board": "60 (55 on the breadboards above): 3 left",
                 "crowbar R2, R3a/b, R4a/b, R7: 1 kohm": "12-01 line 1k: 10 left after the netlists",
                 "crowbar R1: 1.5 kohm": "12-01 line 1.5k: 15 left after the netlists",
                 "crowbar R5, R6: 270 ohm": "12-01 line 270R: 30, none used by the netlists"}.get(part, "")
        S.append(f"| {part} | {used} | {q} | {t} |")
    with open(OUT / "parts_summary.md", "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(S) + "\n")
    print(f"appended the power distribution parts to {OUT.relative_to(ROOT)}/parts_summary.md")


if __name__ == "__main__":
    sys.exit(main())
