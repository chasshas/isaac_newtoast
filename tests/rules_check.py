#!/usr/bin/env python3
"""Check isaac_newtoast.isa against the Section 6 requirement rules quoted in the
1st-unit guide (Pasted_text.txt). This is our own re-implementation, not the
official checker; report it as 'own check' only."""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import isaac_newtoast as d  # noqa: E402

EXCLUDED = {"MUL", "DIV", "IN", "OUT", "DAA", "LDIR", "LDDR", "CPIR"}
problems = []
warnings = []


def opcode_set(ins):
    mh = (ins.mask >> 8) & 0xFF
    mt = (ins.match >> 8) & 0xFF
    return {v for v in range(256) if v & mh == mt}


# NOP at 0x00, HLT at 0xFF
nop = [i for i in d.INSTRS if i.name == "NOP"]
hlt = [i for i in d.INSTRS if i.name == "HLT"]
if not nop or (nop[0].match >> 8) != 0x00 or (nop[0].mask >> 8) != 0xFF:
    problems.append("NOP not fixed at 0x00")
if not hlt or (hlt[0].match >> 8) != 0xFF or (hlt[0].mask >> 8) != 0xFF:
    problems.append("HLT not fixed at 0xFF")

# Conditional branches: upper 5 bits shared, low 3 = condition, BRA = 0
branches = [i for i in d.INSTRS if i.name in d.BRANCHES]
conds = {}
for b in branches:
    op = b.match >> 8
    if (b.mask >> 8) & 0xF8 != 0xF8:
        problems.append(f"{b.name}: upper 5 bits not fixed")
    c = op & 7
    if c in conds:
        problems.append(f"condition {c} used by {b.name} and {conds[c]}")
    conds[c] = b.name
if conds.get(0) != "BRA":
    problems.append("condition 0 is not BRA")
if len({b.match >> 8 & 0xF8 for b in branches}) != 1:
    problems.append("branches do not share upper 5 bits")

# Step count 3..16; 2 only for the branches, which the DL-017 step-1 decode ends after the operand fetch
for i in d.INSTRS:
    if i.steps is None:
        problems.append(f"L{i.line} {i.name}: no steps=")
    elif not (3 <= i.steps <= 16 or (i.steps == 2 and i in branches)):
        problems.append(f"L{i.line} {i.name}: steps {i.steps} outside 3..16 (2 only for branches, DL-017)")

# Excluded instructions
for i in d.INSTRS:
    if i.name in EXCLUDED:
        warnings.append(f"L{i.line} {i.name}: excluded instruction")

# No A in a register set
if "A" in d.REG_NAMES:
    problems.append("accumulator A is inside a register set")

# Register fields: single-register forms in b2-b0 (operand), two-register in b5-b3 + b2-b0
for i in d.INSTRS:
    for letter, pos in i.free:
        if d.FIELD_TYPE[letter] != "rsel":
            continue
        bits = [15 - p for p in pos]  # weights
        wt = sorted(bits)
        opcode_bits = [w for w in wt if w >= 8]
        if opcode_bits:
            warnings.append(f"L{i.line} {i.name}: register field {letter} in opcode bits {opcode_bits} (costs opcodes)")

# Opcode-only decoding: if an opcode is shared, every sharer must be direct
op_owners = defaultdict(list)
for i in d.INSTRS:
    for op in opcode_set(i):
        op_owners[op].append(i)
# direct is not recorded on Instr; read it from the spec text
direct_lines = set()
src = (Path(__file__).resolve().parent.parent / "isaac_newtoast.isa").read_text(encoding="utf-8").splitlines()
for n, raw in enumerate(src, 1):
    line = raw.split(";", 1)[0]
    if "direct" in line.lower():
        direct_lines.add(n)
for op, owners in sorted(op_owners.items()):
    if len(owners) > 1:
        names = [o.name for o in owners]
        # every sharer must carry direct (inline or via its format)
        undirect = []
        for o in owners:
            line_src = src[o.line - 1].split(";", 1)[0]
            fmt_name = line_src.split()[1].upper() if len(line_src.split()) > 1 else ""
            is_direct = "direct" in line_src.lower()
            if not is_direct and fmt_name in d.FORMATS:
                fline = [x for x in src if x.lower().lstrip().startswith("format " + fmt_name.lower())]
                is_direct = bool(fline) and "direct" in fline[0].lower()
            if not is_direct:
                undirect.append(o.name)
        if undirect:
            problems.append(f"opcode {op:02X} shared by {names}; not direct: {undirect}")

# Encoding space
used_ops = sum(1 for op in range(256) if op in op_owners)
enc = sum(2 ** (16 - bin(i.mask).count("1")) for i in d.INSTRS)
print(f"instruction lines: {len(d.INSTRS)}  mnemonics: {len({i.name for i in d.INSTRS})}")
print(f"opcodes used: {used_ops}/256  raw encodings (overlap-free): {enc}/65536")
# ROM address budget (S7): computed from the named parts, not typed in.
ROM_PARTS = {"irq_row": 1, "opcode": 8, "step": 4}   # A12, A11-A4, A3-A0 (COND is a load gate, not an address bit)
rom_used = sum(ROM_PARTS.values())
print(f"ROM budget: {' + '.join(f'{k} {v}' for k, v in ROM_PARTS.items())} = {rom_used} of 17 address bits")
if rom_used > 17:
    problems.append(f"ROM address budget exceeded: {rom_used} > 17")
for w in warnings:
    print("WARN", w)
for p in problems:
    print("ERR ", p)
print("result:", "PASS" if not problems else f"FAIL ({len(problems)})")
sys.exit(1 if problems else 0)
