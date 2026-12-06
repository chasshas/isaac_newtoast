"""Dynamic profile of compiled NTF programs (examples/snake.f90, examples/bench.f90).
Counts executed instruction mix and the idioms that the ISA proposals A-D would remove:
  A  ALU A,[X] / ALU A,[Y]        'LD [X|X+|Y|Y+]; TAR Rn' whose Rn feeds a later ALU A,Rn
  B  INC r / DEC r                'TRA Rn; ADD|SUB A,#1; TAR Rn'  (the INCR / DECR macro)
  C  ALU A,[IO:k]                 'LD [IO:k]; TAR Rn' whose Rn feeds a later ALU A,Rn
  D  CALLP page latch             'LDI XH,#; LDI XL,#; CALL X'   (CALLF macro: far call through X)
Proposals are NOT implemented; this only measures how often the patterns occur.
Usage: python3 tools/profile_ntf.py   (writes build/profile_ntf.txt)"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "compiler"))
import isaac_newtoast as d  # noqa: E402
from disasm import _disasm_raw  # noqa: E402
import ntf  # noqa: E402

ALU = {"ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "CMP", "TST"}


def parse(txt):
    t = re.sub(r";.*", "", txt).strip()
    m = t.split(None, 1)
    o = m[1].replace(" ", "").upper() if len(m) > 1 else ""
    o = re.sub(r"#0X([0-9A-F]+)", lambda x: "#" + str(int(x.group(1), 16)), o)
    return m[0].upper(), o


class Dev:
    def __init__(self):
        self.n = 0

    def rd(self, k):
        if k == 0x07:
            return 0x11
        if k == 0x05:
            self.n += 1
            return 1 if self.n <= 4 else 2
        return 0

    def wr(self, k, v):
        pass


def trace(path, max_steps=2_000_000):
    info = ntf.compile_and_assemble(Path(path).read_text(), str(path))
    cpu = d.CPU()
    cpu.load(info["mem"])
    dev = Dev()
    cpu.port_read, cpu.port_write = dev.rd, dev.wr
    tr, cache = [], {}
    while not cpu.halted and cpu.steps < max_steps:
        w = cpu.mem[cpu.pc] << 8 | cpu.mem[cpu.pc + 1]
        ins = cache.get(w) or cache.setdefault(w, parse(_disasm_raw(w, cpu.pc)))
        c0 = cpu.cycles
        cpu.step()
        tr.append((ins[0], ins[1], cpu.cycles - c0))
    return tr


def analyse(tr):
    n, steps = len(tr), sum(x[2] for x in tr)
    mix = Counter(x[0] for x in tr)
    pairs = Counter((a[0] + " " + re.sub(r"R[0-3]|XL|XH|YL|YH", "r", a[1]), b[0] + " " + re.sub(r"R[0-3]|XL|XH|YL|YH", "r", b[1]))
                    for a, b in zip(tr, tr[1:]))
    pat = {"A": [0, 0], "B": [0, 0], "C": [0, 0], "D": [0, 0], "Bmem": [0, 0], "CALLP": [0, 0]}
    for i, (m, o, st) in enumerate(tr):
        # B: TRA Rn ; ADD|SUB A,#1 ; TAR Rn
        if m == "TRA" and i + 2 < n and tr[i + 1][0] in ("ADD", "SUB") and tr[i + 1][1] == "A,#1" and \
                tr[i + 2][0] == "TAR" and tr[i + 2][1] == o and re.fullmatch(r"R[0-3]|XL|XH|YL|YH", o):
            pat["B"][0] += 1
            pat["B"][1] += st + tr[i + 1][2] + tr[i + 2][2]
        if m == "LD" and i + 2 < n and tr[i + 1][0] in ("ADD", "SUB") and tr[i + 1][1] == "A,#1" and \
                tr[i + 2][0] == "ST" and tr[i + 2][1] == o:
            pat["Bmem"][0] += 1
        if m == "LDI" and o.startswith("XH,") and i + 2 < n and tr[i + 1][0] == "LDI" and \
                tr[i + 1][1].startswith("XL,") and tr[i + 2] [0:2] == ("CALL", "X"):
            pat["D"][0] += 1
            pat["D"][1] += st + tr[i + 1][2] + tr[i + 2][2]
        if m == "CALLP":
            pat["CALLP"][0] += 1
        # A / C: load into Rn, later consumed by ALU A,Rn before Rn is rewritten
        if m == "LD" and i + 1 < n and tr[i + 1][0] == "TAR":
            reg = tr[i + 1][1]
            kind = "C" if o.startswith("[IO:") else "A" if re.fullmatch(r"\[[XY]\+?\]", o) else None
            if kind:
                for j in range(i + 2, min(i + 9, n)):
                    mj, oj, _ = tr[j]
                    if mj in ALU and oj == f"A,{reg}":
                        pat[kind][0] += 1
                        pat[kind][1] += st + tr[i + 1][2]
                        break
                    if (mj in ("TAR",) and oj == reg) or (mj == "MOV" and oj.startswith(reg + ",")) or \
                            mj in ("CALL", "RET", "BRA", "BEQ", "BNE", "BCS", "BCC", "BMI", "BPL", "JMP", "CALLP"):
                        break
    return n, steps, mix, pat, pairs


def main():
    out = []
    for name in ("examples/snake.f90", "examples/bench.f90"):
        tr = trace(ROOT / name)
        n, steps, mix, pat, pairs = analyse(tr)
        out.append(f"== {name}: {n} instructions, {steps} clock steps (emulator, today's microcode)")
        out.append("   top mnemonics: " + ", ".join(f"{m} {c} ({100 * c / n:.1f}%)" for m, c in mix.most_common(8)))
        out.append("   top adjacent pairs: " + "; ".join(f"{a} -> {b} {c} ({100 * c / n:.1f}%)" for (a, b), c in pairs.most_common(6)))
        out.append("   memory operand idioms (dynamic counts):")
        for key, label in (("A", "A  ALU A,[X]/[Y]  (LD [ptr]; TAR Rn ... ALU A,Rn)"),
                           ("C", "C  ALU A,[IO:k]   (LD [IO:k]; TAR Rn ... ALU A,Rn)"),
                           ("B", "B  INC/DEC r      (TRA Rn; ADD/SUB A,#1; TAR Rn)"),
                           ("D", "D  CALLP latch    (LDI XH; LDI XL; CALL X)")):
            c, s = pat[key]
            save_i = {"A": 2, "C": 2, "B": 2, "D": 2}[key] * c
            out.append(f"   {label}: {c} occurrences = {100 * c / n:.2f}% of instructions; "
                       f"instruction savings if 1 instruction replaced it: {save_i} ({100 * save_i / n:.2f}%); "
                       f"steps spent in the idiom's removed part: {s} ({100 * s / steps:.2f}% of steps)")
        out.append(f"   other: memory counter 'LD [IO:k]; ADD/SUB A,#1; ST [IO:k]' {pat['Bmem'][0]} "
                   f"(not covered by INC r), CALLP calls into the stdlib page {pat['CALLP'][0]}")
    text = "\n".join(out)
    print(text)
    Path(ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "profile_ntf.txt").write_text(text + "\n", newline="\n")


if __name__ == "__main__":
    main()
