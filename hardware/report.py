#!/usr/bin/env python3
"""Build outputs from the netlists into build/hw/, for each board (<b> = cpu: hardware/cpu.py, clock:
hardware/clock.py, io: hardware/ioboard.py, video: hardware/video.py):

- <b>_wirelist.md   per module: breadboard, chip, pin by pin: net and where else the net goes; off-board nets
- <b>_netlist.csv   one row per pin: net, ref, pin number, pin name, part, function, module, breadboard
- <b>_parts.md      parts count vs the 12-01 order (docs/order-2026-12-01.csv), breadboard plan
- parts_summary.md  every netlisted board together vs the order: what is left for the boards not netlisted yet
- video_timing_rom.bin  image of the video card's timing flash (hardware/video.py timing_rom(), DL-022)
- connectors.md     inter-board connector pinout (hardware/connectors.py, DL-021) with the tap pin of every wire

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
import video  # noqa: E402
from parts import PARTS, pin_names  # noqa: E402

OUT = ROOT / "build" / "hw"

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
        w = csv.writer(fh)
        w.writerow(["net", "ref", "pin", "pin_name", "part", "function", "module", "breadboard"])
        for net in sorted(d.nets, key=str):
            for c, pin in sorted(d.nets[net], key=lambda x: (x[0].ref, x[1])):
                num = {v: k for k, v in pin_names(c.ptype).items()}.get(pin, pin) if is_ic(c) else pin
                w.writerow([net, c.ref, num, pin, c.ptype, function(c), c.module, where.get(c.ref, "")])

    # ---------------------------------------------------------------- wire list
    L = [f"# {title} wire list (generated by hardware/report.py from {source}; do not edit)", "",
         f"Status: PROPOSED netlist, simulated (`python3 hardware/check_{key}.py`), "
         "not reviewed by the owner, not built. Pin numbers: DIP packages, from the datasheets in "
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
    (OUT / f"{key}_wirelist.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    # ---------------------------------------------------------------- parts vs order
    need = Counter(c.ptype for c in d.chips if c.ptype != "HDR")   # HDR: connector to an off-board module
    ics = sum(1 for c in d.chips if is_ic(c))
    orders = order_lines()
    P = [f"# {title} parts count vs the 12-01 order (generated by hardware/report.py; do not edit)", "",
         f"Netlist: {ics} ICs, {len(passives)} passives, {len(boards)} breadboards (plan below). "
         "Order figures: `docs/order-2026-12-01.csv` (qty_ordered). The owner's decision of 2026-12-03 to buy "
         "74HC245 x10 more is recorded in `isaac_newtoast_isa_rev3_decisions.md`; whether it was bought is not "
         "recorded, so it is NOT counted here.", "",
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
    (OUT / f"{key}_parts.md").write_text("\n".join(P) + "\n", encoding="utf-8")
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
         "Status: PROPOSED (DL-021), checked against the board netlists by `python3 hardware/check_connectors.py`; "
         "not reviewed by the owner, not built. No aliases or codes assigned: connectors are named by function.", "",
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
    (OUT / "connectors.md").write_text("\n".join(L) + "\n", encoding="utf-8")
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
    S = ["# Parts used by the netlisted boards vs the 12-01 order (generated by hardware/report.py; do not edit)", "",
         "Boards netlisted: " + ", ".join(f"{t} (`{k}_parts.md`)" for k, t in zip(keys, titles)) + ". "
         "\"left\" is what remains after every board of exhibition 1 (the tone generator is on the I/O board); "
         "a negative \"left\" is a part to buy. The owner's decision of 2026-12-03 to buy 74HC245 x10 more is NOT "
         "counted (not recorded as bought). Parts on the order that no netlist uses (74HC595, NE555, tact switches, "
         "...) are not listed, nor the parts modelled as off-board connections: the 25 MHz oscillator can and the "
         "VGA D-SUB on the video card, the 4 MHz oscillator, the ESP32-S3 board, the LM386 module, the piezo "
         "stage.", "",
         "| part | " + " | ".join(titles) + " | total | ordered | left | order note |",
         "|---|" + "---|" * len(titles) + "---|---|---|---|"]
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
        S.append(f"| {pt} | " + " | ".join(str(x) for x in per) + f" | {sum(per)} | {q} | {left}{flag} | "
                 f"{(r.get('purpose_notes', '') or '')[:60]} |")
    (OUT / "parts_summary.md").write_text("\n".join(S) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}/parts_summary.md")
    orders_ = {p: int(orders[ORDER_ITEM[p]]["qty_ordered"]) for p in parts if p in ORDER_ITEM and ORDER_ITEM[p] in orders}
    for p, q in orders_.items():
        tot = sum(need.get(p, 0) for _, need, _ in results)
        if tot > q:
            print(f"  SHORT: {p} netlisted boards need {tot}, ordered {q}")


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
    return bad


if __name__ == "__main__":
    sys.exit(main())
