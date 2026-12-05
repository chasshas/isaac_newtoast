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
for md in sorted(ROOT.glob("*.md")):
    text = md.read_text(encoding="utf-8")
    for m in re.finditer(r"(\d+)/256 opcode", text):
        if int(m.group(1)) != TRUTH["opcodes"]:
            problems.append(f"{md.name}: '{m.group(0)}' != {TRUTH['opcodes']}/256")
    for m in re.finditer(r"([\d,]+)/65,?536", text):
        if int(m.group(1).replace(",", "")) != TRUTH["encodings"]:
            problems.append(f"{md.name}: '{m.group(0)}' != {TRUTH['encodings']}/65536")
    for m in re.finditer(r"(?:Tests?|테스트)[^\n\d]{0,20}(\d+)\s*/\s*(\d+)", text):
        n_pass, n_all = int(m.group(1)), int(m.group(2))
        if n_pass != n_all:
            problems.append(f"{md.name}: '{m.group(0)}' not all-pass")
    for m in re.finditer(r"(\d+)\s*(?:instruction lines|명령 줄|명령)", text):
        if int(m.group(1)) != TRUTH["instruction_lines"]:
            problems.append(f"{md.name}: '{m.group(0)}' != {TRUTH['instruction_lines']} instruction lines")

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
                problems.append(f"{md.name}: '{m.group(0)}' != {TRUTH['tests']}/{TRUTH['tests']} tests")

# cross-check 2026-12-03: any "N of 17" ROM address claim must match rules_check
_rc = _sp.run([sys.executable, str(ROOT / "tests" / "rules_check.py")], capture_output=True, text=True).stdout
_m = _re.search(r"= (\d+) of 17 address bits", _rc)
if _m:
    TRUTH["rom_bits"] = int(_m.group(1))
    for md in [ROOT / "isaac_newtoast_isa_rev3_decisions.md", ROOT / "isaac_newtoast_opcode_plan.md",
               ROOT / "decision-log-with-dl007.md", ROOT / "SEQUENCER.md"]:
        for m in _re.finditer(r"= (\d+) of 17", md.read_text(encoding="utf-8")):
            if int(m.group(1)) != TRUTH["rom_bits"]:
                problems.append(f"{md.name}: '{m.group(0)}' != {TRUTH['rom_bits']} of 17 ROM address bits")
else:
    problems.append("rules_check did not report the ROM budget")

if "--json" in sys.argv:
    import json
    print(json.dumps({"truth": TRUTH, "problems": problems}))
    sys.exit(1 if problems else 0)
print("truth:", TRUTH)
for p in problems:
    print("MISMATCH", p)
print("result:", "PASS" if not problems else f"FAIL ({len(problems)})")
sys.exit(1 if problems else 0)
