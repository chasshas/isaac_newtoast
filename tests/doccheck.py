#!/usr/bin/env python3
"""Doc-consistency check: numbers quoted in the markdown docs must match the
tool output. Fails on any mismatch. Run from the repo root."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

ops = set()
for i in d.INSTRS:
    mh = (i.mask >> 8) & 0xFF
    mt = (i.match >> 8) & 0xFF
    ops |= {v for v in range(256) if v & mh == mt}
enc = sum(2 ** (16 - bin(i.mask).count("1")) for i in d.INSTRS)
TRUTH = {
    "instruction_lines": len(d.INSTRS),
    "mnemonics": len({i.name for i in d.INSTRS}),
    "opcodes": len(ops),
    "encodings": enc,
}

problems = []
# Current-state docs scanned for the quoted numbers. The decision log is left out on purpose: each entry records the
# counts of its own day (history), and the log wins over the other documents.
EXTRA_DOCS = sorted(p for p in (ROOT / "claude").glob("*.md") if p.name != "decision-log.md") + \
    sorted((ROOT / "docs").glob("*.md")) + \
    [ROOT / f for f in ["rom/README.md", "hardware/README.md", "tools/romprog/README.md", "tests/diag/README.md"]
     if (ROOT / f).exists()]
for md in sorted(ROOT.glob("*.md")) + EXTRA_DOCS:
    text = md.read_text(encoding="utf-8")
    for m in re.finditer(r"(\d+)/256 opcode", text):
        if int(m.group(1)) != TRUTH["opcodes"]:
            problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' != {TRUTH['opcodes']}/256")
    for m in re.finditer(r"([\d,]+)/65,?536", text):
        if int(m.group(1).replace(",", "")) != TRUTH["encodings"]:
            problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' != {TRUTH['encodings']}/65536")
    for m in re.finditer(r"(?:Tests?|테스트)[^\n\d]{0,20}(\d+)\s*/\s*(\d+)", text):
        n_pass, n_all = int(m.group(1)), int(m.group(2))
        if n_pass != n_all:
            problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' not all-pass")
    for m in re.finditer(r"(\d+)\s*(?:instruction lines|명령 줄|명령)", text):
        if int(m.group(1)) != TRUTH["instruction_lines"]:
            problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' != {TRUTH['instruction_lines']} instruction lines")

# header revision of the ISA and the code must match
isa_head = "\n".join((ROOT / "isaac_newtoast.isa").read_text(encoding="utf-8").splitlines()[:4])
if "rev 4" not in isa_head:
    problems.append(f"isaac_newtoast.isa header not rev 4: {isa_head}")
py_head = (ROOT / "isaac_newtoast.py").read_text(encoding="utf-8").splitlines()[1]
if "rev 4" not in py_head:
    problems.append(f"isaac_newtoast.py header not rev 4: {py_head}")

# datasheet files used by timing_b2.py must be present
for f in ["sn74hc574","sn74hc138","sn74hc245","sn74hc86","cd74hc283","sn74hc153","sn74hc02","sn74hc00","sn74hc74","sn74hc161"]:
    ds = ROOT / "tests" / "datasheets"
    if not ((ds / f"{f}.pdf").exists() or (ds / f"{f}.txt").exists()):
        problems.append(f"missing datasheet {f}.pdf")

# every part with a pinout in hardware/parts.py names its datasheet; it must be in tests/datasheets/
sys.path.insert(0, str(ROOT / "hardware"))
from parts import PARTS as _HW_PARTS  # noqa: E402
for _pt, _p in _HW_PARTS.items():
    if _p.get("ds") and not (ROOT / "tests" / "datasheets" / f"{_p['ds']}.txt").exists():
        problems.append(f"hardware/parts.py {_pt}: datasheet tests/datasheets/{_p['ds']}.txt missing")

# R3-S7: any "Tests: N/N" or "N/N tests" claim must equal the current test count
import subprocess as _sp
_out = _sp.run([sys.executable, str(ROOT / "tests" / "test_cpu.py")], capture_output=True, text=True).stdout
TRUTH["tests"] = sum(1 for l in _out.splitlines() if l.startswith("PASS"))
import re as _re
for md in [ROOT / "isaac_newtoast_isa_rev3_decisions.md", ROOT / "isaac_newtoast_opcode_plan.md", ROOT / "decision-log-with-dl007.md"]:
    for m in _re.finditer(r"(?:Tests: |\b)(\d+)/(\d+)(?= tests| \(|$)", md.read_text(encoding="utf-8"), _re.M):
        if m.group(0).startswith("Tests") or "tests" in md.read_text(encoding="utf-8")[m.end():m.end() + 7]:
            if int(m.group(1)) != TRUTH["tests"] or int(m.group(2)) != TRUTH["tests"]:
                problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' != {TRUTH['tests']}/{TRUTH['tests']} tests")

# cross-check 2026-12-03: any "N of 17" ROM address claim must match rules_check
_rc = _sp.run([sys.executable, str(ROOT / "tests" / "rules_check.py")], capture_output=True, text=True).stdout
_m = _re.search(r"= (\d+) of 17 address bits", _rc)
if _m:
    TRUTH["rom_bits"] = int(_m.group(1))
    for md in [ROOT / "isaac_newtoast_isa_rev3_decisions.md", ROOT / "isaac_newtoast_opcode_plan.md",
               ROOT / "decision-log-with-dl007.md", ROOT / "SEQUENCER.md"]:
        for m in _re.finditer(r"= (\d+) of 17", md.read_text(encoding="utf-8")):
            if int(m.group(1)) != TRUTH["rom_bits"]:
                problems.append(f"{md.relative_to(ROOT).as_posix()}: '{m.group(0)}' != {TRUTH['rom_bits']} of 17 ROM address bits")
else:
    problems.append("rules_check did not report the ROM budget")

# ---------------------------------------------------------------- project state (2026-12-08 consistency sweep)
import csv as _csv


def _rel(p):
    return p.relative_to(ROOT).as_posix()


def _current(path):
    """Text of a doc without its history: struck-through spans (~~...~~) and, in the hand-over, the dated
    "What changed on ..." sections are history and may quote superseded figures."""
    text = path.read_text(encoding="utf-8")
    if path.name.startswith("handover"):
        parts = _re.split(r"(?m)^(?=## )", text)
        text = "".join(s for s in parts if not _re.match(r"## [^\n]*What changed on", s))
    return _re.sub(r"~~.*?~~", "", text, flags=_re.S)


def _num(s):
    return int(s.replace(",", ""))


def _vat(x):  # x1.1, rounded half up, integer KRW
    return (x * 11 + 5) // 10


README = ROOT / "README.md"
HANDOVER = ROOT / "claude" / "handover-2026-11-30.md"
REGISTRY = ROOT / "claude" / "component-registry.md"
ORDER_MD = ROOT / "docs" / "ORDER.md"
DLOG = (ROOT / "claude" / "decision-log.md").read_text(encoding="utf-8")
STATE_DOCS = [README, HANDOVER, REGISTRY, ORDER_MD]

# 1. "DL-001 to DL-0NN" names the last entry of the decision log
_dl_heads = [int(n) for n in _re.findall(r"(?m)^## DL-(\d{3})\b", DLOG)]
TRUTH["last_dl"] = max(_dl_heads)
for md in [README, HANDOVER]:
    for m in _re.finditer(r"DL-001 to DL-(\d{3})", md.read_text(encoding="utf-8")):
        if int(m.group(1)) != TRUTH["last_dl"]:
            problems.append(f"{_rel(md)}: '{m.group(0)}' but the last entry is DL-{TRUTH['last_dl']:03d}")

# 2. PROPOSED / accepted quoted for a single DL must match that DL's **Status:** line
_dl_status = {}
for m in _re.finditer(r"(?m)^## DL-(\d{3})\b(.*?)(?=^## DL-|\Z)", DLOG, _re.S):
    st = _re.search(r"(?m)^\*\*Status\b(.*)$", m.group(2))
    if st:
        head = st.group(1).lstrip(":* ").lower()[:60]
        if head.startswith("proposed"):
            _dl_status[int(m.group(1))] = "proposed"
        elif "accepted" in head or "decided by the owner" in head:
            _dl_status[int(m.group(1))] = "accepted"


def _status_conflict(cell):
    """None, or a message when a text cell citing exactly one DL disagrees with that DL's status.
    Cells that name both PROPOSED and accepted (partial acceptance) are not judged."""
    dls = set(int(n) for n in _re.findall(r"DL-(\d{3})", cell))
    if len(dls) != 1:
        return None
    n = dls.pop()
    has_p, has_a = "PROPOSED" in cell, _re.search(r"\baccepted\b|\bdecided\b", cell) is not None
    st = _dl_status.get(n)
    if has_p and not has_a and st == "accepted":
        return f"says PROPOSED but DL-{n:03d} is accepted"
    if has_a and not has_p and st == "proposed":
        return f"says accepted but DL-{n:03d} is PROPOSED"
    return None


# 2a. registry summary table: Revision and Status columns
_reg = REGISTRY.read_text(encoding="utf-8")
_hdr = next(l for l in _reg.splitlines() if l.startswith("| Alias |"))
_cols = [c.strip() for c in _hdr.strip("|").split("|")]
for line in _reg.split(_hdr, 1)[1].split("\n---", 1)[0].splitlines():
    if not line.startswith("|") or line.startswith("|---"):
        continue
    cells = [c.strip() for c in line.strip("|").split("|")]
    for col in ("Revision", "Status"):
        msg = _status_conflict(cells[_cols.index(col)])
        if msg:
            problems.append(f"{_rel(REGISTRY)}: summary row '{cells[0]}' {col} {msg}")
# 2b. short status quotes anywhere in the current-state docs: "(DL-020, PROPOSED)", "PROPOSED (DL-025)"
for md in STATE_DOCS:
    for m in _re.finditer(r"\(DL-\d{3}, (?:PROPOSED|accepted)[^)]*\)|(?:PROPOSED|accepted) \(DL-\d{3}\)",
                          _current(md)):
        msg = _status_conflict(m.group(0))
        if msg:
            problems.append(f"{_rel(md)}: '{m.group(0)}' {msg}")

# 3. order CSV arithmetic and the KRW totals quoted in the docs
_o1 = list(_csv.DictReader(open(ROOT / "docs" / "order-2026-12-01.csv", encoding="utf-8")))
_o2 = list(_csv.DictReader(open(ROOT / "docs" / "order-2026-12-06-topup.csv", encoding="utf-8")))
for name, rows, qcol in [("order-2026-12-01.csv", _o1, "qty_ordered"), ("order-2026-12-06-topup.csv", _o2, "qty")]:
    for r in rows:
        if int(r[qcol]) * int(r["unit_price_krw_ex_vat"]) != int(r["line_total_krw_ex_vat"]):
            problems.append(f"docs/{name}: {r['item']}: {r[qcol]} x {r['unit_price_krw_ex_vat']} "
                            f"!= {r['line_total_krw_ex_vat']}")
_kind = {k: [r for r in _o2 if r["kind"] == k] for k in ("required", "spare", "proposed")}
if sum(len(v) for v in _kind.values()) != len(_o2):
    problems.append("docs/order-2026-12-06-topup.csv: kind other than required / spare / proposed")
_ex = {k: sum(int(r["line_total_krw_ex_vat"]) for r in v) for k, v in _kind.items()}
_ex["12-01"] = sum(int(r["line_total_krw_ex_vat"]) for r in _o1)
_ex["topup"] = _ex["required"] + _ex["spare"]            # the DL-024 lines on the owner's order sheet (DL-031)
_ex["combined"] = _ex["12-01"] + _ex["topup"]
_ex["with_crowbar"] = _ex["combined"] + _ex["proposed"]
_inc = {k: _vat(v) for k, v in _ex.items()}
BUDGET = 500000
TRUTH.update(order_lines=len(_o1), order_incl=_inc["12-01"], topup_lines=len(_kind["required"]) + len(_kind["spare"]),
             topup_incl=_inc["topup"], combined_incl=_inc["combined"])
_ok_ex = set(_ex.values())
_ok_inc = set(_inc.values())
_ok_left = {BUDGET - _inc["12-01"], BUDGET - _inc["combined"], _inc["with_crowbar"] - BUDGET}
for md in [README, HANDOVER, ORDER_MD]:
    t = _current(md)
    for m in _re.finditer(r"([\d,]{4,}) KRW\**,? (incl|excl)\. VAT", t):
        ok = _ok_inc if m.group(2) == "incl" else _ok_ex
        if _num(m.group(1)) not in ok:
            problems.append(f"{_rel(md)}: '{m.group(0)}' is none of the order totals {sorted(ok)}")
    for m in _re.finditer(r"([\d,]+) KRW (?:under|over) budget|\(([\d,]+) KRW left\)", t):
        if _num(m.group(1) or m.group(2)) not in _ok_left:
            problems.append(f"{_rel(md)}: '{m.group(0)}' != budget {BUDGET:,} minus an order total {sorted(_ok_left)}")
    for m in _re.finditer(r"(\d+)-line 12-01 list|12-01[^\n]{0,40}?\((\d+) lines,", t):
        if int(m.group(1) or m.group(2)) != len(_o1):
            problems.append(f"{_rel(md)}: '{m.group(0)}' != {len(_o1)} lines")
    for m in _re.finditer(r"top-up \(DL-024, (\d+) lines", t):
        if int(m.group(1)) != TRUTH["topup_lines"]:
            problems.append(f"{_rel(md)}: '{m.group(0)}' != {TRUTH['topup_lines']} DL-024 lines")
_ot = _current(ORDER_MD)
for pat, want in [(r"\| Lines \| (\d+) \|", len(_o1)), (r"\| Total excl\. VAT \| ([\d,]+) KRW", _ex["12-01"]),
                  (r"\| Total incl\. VAT \(x1\.1, rounded\) \| \**([\d,]+) KRW", _inc["12-01"]),
                  (r"\| Lines \| \d+ \((\d+) required", len(_kind["required"])),
                  (r"\| Lines \| \d+ \(\d+ required, (\d+) spares", len(_kind["spare"])),
                  (r"\| Lines \| (\d+) \(\d+ required", TRUTH["topup_lines"])]:
    for m in _re.finditer(pat, _ot):
        if _num(m.group(1)) != want:
            problems.append(f"docs/ORDER.md: '{m.group(0)}' != {want:,}")

# 4. IC counts next to board names, and the loop.sh stage and unit-test counts
sys.path.insert(0, str(ROOT / "hardware"))
import report as _hwr  # noqa: E402  (no side effects on import)
_ics = {}
for _k, _design, _mods, _title, _src, _sub in _hwr.BOARDS:
    _d = _design()[0]
    _ics[_title.lower()] = sum(1 for c in _d.chips if _hwr.is_ic(c))
TRUTH["board_ics"] = _ics
_alias = {"cpu board": "cpu board", "clock module and control panel": "clock module and control panel",
          "clock module": "clock module and control panel", "i/o board": "i/o board", "video card": "video card"}
_stages = len(_re.findall(r"(?m)^run\s+\w+", (ROOT / "tools" / "loop.sh").read_text(encoding="utf-8")))
TRUTH["loop_stages"] = _stages
for md in [p for p in sorted(ROOT.glob("*.md")) + EXTRA_DOCS]:
    t = _current(md)
    for m in _re.finditer(r"(CPU board|[Cc]lock module(?: and control panel)?|I/O board|[Vv]ideo card)"
                          r"(?: netlist)?[ ,(]{1,3}(?:discrete, )?(?:`[^`]+` \()?(\d+) ICs", t):
        want = _ics[_alias[m.group(1).lower()]]
        if int(m.group(2)) != want:
            problems.append(f"{_rel(md)}: '{m.group(0)}' != {want} ICs in the netlist")
for md in [README, HANDOVER]:
    t = _current(md)
    for m in _re.finditer(r"[Aa]ll (\d+) (?:`tools/loop\.sh` )?stages", t):
        if int(m.group(1)) != _stages:
            problems.append(f"{_rel(md)}: '{m.group(0)}' but tools/loop.sh has {_stages} stages")
    for m in _re.finditer(r"\((\d+) unit tests", t):
        if int(m.group(1)) != TRUTH["tests"]:
            problems.append(f"{_rel(md)}: '{m.group(0)}' != {TRUTH['tests']} unit tests")

# 5. with the top-up no part is short (build/hw/parts_summary.md, generated by hardware/report.py)
_ps = (ROOT / "build" / "hw" / "parts_summary.md").read_text(encoding="utf-8").splitlines()
_hi = next(i for i, l in enumerate(_ps) if l.startswith("| part |") and "with top-up" in l)
_wc = [c.strip() for c in _ps[_hi].strip("|").split("|")].index("with top-up")
for l in _ps[_hi + 2:]:
    if not l.startswith("|"):
        break
    c = [x.strip() for x in l.strip("|").split("|")]
    m = _re.match(r"-?\d+", c[_wc])
    if m and int(m.group(0)) < 0:
        problems.append(f"build/hw/parts_summary.md: {c[0]} with top-up {c[_wc]} (short)")

# 6. stale phrases (history sections and struck-through text excepted; the decision log is not scanned)
STALE = [
    (r"JOY2[^|\n]{0,40}remains? PROPOSED", "DL-007 confirmed +0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2"),
    (r"74HC245[^|\n]{0,300}NOT counted|whether it was bought is not\s+recorded",
     "DL-031: the 74HC245 x10 are in the 12-01 list's 35"),
    (r"\+ ?2,700 KRW delivery|37,185 KRW", "DL-031: no own delivery fee for the top-up in the combined order"),
    (r"DL-007 is reserved", "DL-007 was written 2026-12-04"),
]
_stale_files = STATE_DOCS + [p for p in EXTRA_DOCS if p not in STATE_DOCS] + sorted(ROOT.glob("*.md")) + \
    sorted((ROOT / "build" / "hw").glob("*.md"))
for md in dict.fromkeys(_stale_files):
    t = _current(md)
    for pat, why in STALE:
        for m in _re.finditer(pat, t):
            problems.append(f"{_rel(md)}: stale '{m.group(0)[:60]}' ({why})")
# the generator of build/hw/*.md, with its adjacent string literals joined
_rep = _re.sub(r'"\s*\n\s*f?"', "", (ROOT / "hardware" / "report.py").read_text(encoding="utf-8"))
for pat, why in STALE[1:2]:
    if _re.search(pat, _rep):
        problems.append(f"hardware/report.py: generates stale text ({why})")

if "--json" in sys.argv:
    import json
    print(json.dumps({"truth": TRUTH, "problems": problems}))
    sys.exit(1 if problems else 0)
print("truth:", TRUTH)
for p in problems:
    print("MISMATCH", p)
print("result:", "PASS" if not problems else f"FAIL ({len(problems)})")
sys.exit(1 if problems else 0)
