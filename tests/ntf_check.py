"""NTF compiler checks: runs every tests/ntf/*.f90 program (compile, assemble, run on the emulator)
and compares port writes / screen text / compile errors with the expectations in its header comments.

Header directives (Fortran comments):
  ! EXPECT: 1=5 1=0x10 2=7     port=value writes in order (values compared as 8-bit)
  ! IN: 5=1,5=2                scripted port reads (per port, in order; last value repeats)
  ! SCREEN: 0,0 "HI 5"         text found in VRAM at row,col (VADDR ports 0/1, VDATA port 2)
  ! ERROR: substring           compile must fail; message must contain substring and have line:col
  ! MAXSTEPS: n                emulator instruction limit (default 2,000,000)
  ! ASM: text                  generated assembly must contain this instruction text (DL-011 codegen patterns);
                              " ; " in the text stands for a line break (consecutive instructions)
  ! NOASM: text                generated assembly must NOT contain this text (several lines allowed for both)
Then the random expression fuzz (>= 300 cases) against a Python reference model.
Exit code = number of failures.
"""
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "compiler"))
sys.path.insert(0, str(ROOT / "tests"))
import ntf  # noqa: E402

TDIR = ROOT / "tests" / "ntf"
fails = []


def parse_num(s):
    return int(s, 0)


def run_prog(src, name, inputs=None, max_steps=2_000_000):
    info = ntf.compile_and_assemble(src, name)
    cpu, ports, timeout = ntf.run_image(info["mem"], inputs, max_steps)
    return info, cpu, ports, timeout


def screen_of(writes):
    vram, lo, hi = {}, 0, 0
    for k, v in writes:
        if k == 0:
            lo = v
        elif k == 1:
            hi = v
        elif k == 2:
            vram[(hi << 8) | lo] = v
    return vram


def check_file(path):
    src = path.read_text()
    exp = {"EXPECT": None, "IN": "", "SCREEN": [], "ERROR": None, "MAXSTEPS": 2_000_000, "ASM": [], "NOASM": []}
    for m in re.finditer(r"^\s*!\s*(EXPECT|IN|SCREEN|ERROR|MAXSTEPS|NOASM|ASM):\s*(.*)$", src, re.M):
        k, v = m.group(1), m.group(2).strip()
        if k in ("SCREEN", "ASM", "NOASM"):
            exp[k].append(v)
        elif k == "MAXSTEPS":
            exp[k] = int(v)
        else:
            exp[k] = v
    name = path.name
    if exp["ERROR"] is not None:
        try:
            ntf.compile_and_assemble(src, name)
        except ntf.NtfError as e:
            msg = e.fmt(name)
            if exp["ERROR"].lower() not in e.msg.lower():
                return f"{name}: error message {msg!r} lacks {exp['ERROR']!r}"
            if not (e.line > 0 and e.col > 0):
                return f"{name}: error has no line:col: {msg}"
            return None
        return f"{name}: expected a compile error containing {exp['ERROR']!r}, but it compiled"
    inputs = {}
    for part in filter(None, exp["IN"].split(",")):
        k, v = part.split("=")
        inputs.setdefault(parse_num(k), []).append(parse_num(v))
    try:
        info, cpu, ports, timeout = run_prog(src, name, inputs, exp["MAXSTEPS"])
    except ntf.NtfError as e:
        return e.fmt(name)
    if timeout or not cpu.halted:
        return f"{name}: did not halt (pc={cpu.pc:04X})"
    if cpu.illegal or cpu.odd_fetch is not None or cpu.undefined is not None:
        return f"{name}: illegal opcode / odd fetch / undefined encoding {cpu.illegal} {cpu.odd_fetch} {cpu.undefined}"
    if cpu.port_range_ptr is not None:
        return f"{name}: pointer or stack access to 0xFF00-0xFF1F (DL-016: RAM, not a port) {cpu.port_range_ptr}"
    if cpu.rom_write is not None:
        return f"{name}: store to the program ROM 0x0000-0x7FFF (dropped, DL-036) {cpu.rom_write}"
    if exp["EXPECT"] is not None:
        want = [(parse_num(a), parse_num(b) & 0xFF) for a, b in (p.split("=") for p in exp["EXPECT"].split())]
        got = [(k, v) for k, v in ports.writes if not (name.startswith("print") or k in (0, 1, 2) and exp["SCREEN"])]
        if got != want:
            return f"{name}: ports differ\n   got  {got}\n   want {want}"
    for sc in exp["SCREEN"]:
        m = re.match(r'(\d+),(\d+)\s+"(.*)"$', sc)
        r, c, text = int(m.group(1)), int(m.group(2)), m.group(3)
        vram = screen_of(ports.writes)
        got = "".join(chr(vram.get(r * 64 + c + i, 0x20)) for i in range(len(text)))
        if got != text:
            return f"{name}: screen row {r} col {c}: got {got!r}, want {text!r}"
    if info["warnings"]:
        return f"{name}: assembler warnings: {info['warnings'][:3]}"
    body = "\n".join(re.sub(r";.*", "", ln).strip() for ln in info["text"].splitlines())
    for want in exp["ASM"]:
        if want.replace(" ; ", "\n") not in body:
            return f"{name}: generated assembly lacks {want!r}"
    for bad in exp["NOASM"]:
        if bad.replace(" ; ", "\n") in body:
            return f"{name}: generated assembly contains {bad!r}"
    return None


# ------------------------------------------------------------------ fuzz
def tyinfo(t):
    return {"I1": (8, True), "U1": (8, False), "I2": (16, True)}[t]


def wrapv(v, t):
    bits, sg = tyinfo(t)
    v &= (1 << bits) - 1
    return v - (1 << bits) if sg and v >> (bits - 1) else v


def fits(v, t):
    return {"I1": -128 <= v <= 127, "U1": 0 <= v <= 255, "I2": True}[t]


class FE:
    """Random expression with its Python reference value computed under the documented NTF rules."""

    def __init__(self, text, ty, val, const=False):
        self.text, self.ty, self.val, self.const = text, ty, val, const


def common(a, b):
    if a.const and b.const:
        return None
    if a.const:
        return b.ty if fits(a.val, b.ty) else "I2"
    if b.const:
        return a.ty if fits(b.val, a.ty) else "I2"
    return a.ty if a.ty == b.ty else "I2"


def tdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def gen_expr(rng, vars_, depth):
    if depth == 0 or rng.random() < 0.25:
        if rng.random() < 0.3:
            v = rng.choice([0, 1, 2, 3, 5, 7, 10, 100, 127, 128, 255, 300, 1000, 20000, -1, -3, -100, -128, -1000])
            return FE(f"({v})" if v < 0 else str(v), "C", v, True)
        n, t, v = rng.choice(vars_)
        return FE(n, t, v)
    op = rng.choice(["+", "-", "*", "/", "MOD", "IAND", "IOR", "IEOR", "NEG", "ABS", "MIN", "MAX", "ISHFT"])
    a = gen_expr(rng, vars_, depth - 1)
    if op in ("NEG", "ABS"):
        if a.const:
            a = FE(vars_[0][0], vars_[0][1], vars_[0][2])
        if op == "NEG":
            return FE(f"(-{a.text})", a.ty, wrapv(-a.val, a.ty))
        return FE(f"ABS({a.text})", a.ty, wrapv(abs(a.val), a.ty))
    if op == "ISHFT":
        if a.const:
            a = FE(vars_[0][0], vars_[0][1], vars_[0][2])
        n = rng.choice([-9, -3, -1, 0, 1, 2, 5, 9])
        bits = tyinfo(a.ty)[0]
        pat = a.val & ((1 << bits) - 1)
        r = (pat << n) if n >= 0 else (pat >> -n)
        return FE(f"ISHFT({a.text}, {n})", a.ty, wrapv(r, a.ty))
    b = gen_expr(rng, vars_, depth - 1)
    if a.const and b.const:
        a = FE(vars_[0][0], vars_[0][1], vars_[0][2])
    T = common(a, b)
    if op in ("/", "MOD"):
        if b.val == 0:      # documented: not trapped, quotient -1, remainder = dividend (FORTRAN.md section 3)
            r = -1 if op == "/" else a.val
        else:
            r = tdiv(a.val, b.val) if op == "/" else a.val - tdiv(a.val, b.val) * b.val
        txt = f"({a.text} / {b.text})" if op == "/" else f"MOD({a.text}, {b.text})"
        return FE(txt, T, wrapv(r, T))
    if op in ("MIN", "MAX"):
        # type per the documented rule: constants must fit the common non-constant type
        r = min(a.val, b.val) if op == "MIN" else max(a.val, b.val)
        return FE(f"{op}({a.text}, {b.text})", T, wrapv(r, T))
    if op in ("IAND", "IOR", "IEOR"):
        bits = tyinfo(T)[0]
        m = (1 << bits) - 1
        x, y = a.val & m, b.val & m
        r = {"IAND": x & y, "IOR": x | y, "IEOR": x ^ y}[op]
        return FE(f"{op}({a.text}, {b.text})", T, wrapv(r, T))
    r = {"+": a.val + b.val, "-": a.val - b.val, "*": a.val * b.val}[op]
    return FE(f"({a.text} {op} {b.text})", T, wrapv(r, T))


def run_fuzz(n_cases, seed=1234):
    rng = random.Random(seed)
    bad = 0
    per_prog = 12
    for chunk in range(0, n_cases, per_prog):
        vals = {"a": ("I1", rng.randint(-128, 127)), "b": ("U1", rng.randint(0, 255)),
                "c": ("I2", rng.randint(-32768, 32767)), "d": ("I2", rng.randint(-300, 300)),
                "e": ("U1", rng.randint(0, 255)), "f": ("I1", rng.randint(-128, 127))}
        vars_ = [(n, t, v) for n, (t, v) in vals.items()]
        exprs = [gen_expr(rng, vars_, rng.randint(1, 3)) for _ in range(per_prog)]
        lines = ["program fz", "  implicit none", "  integer*1 :: a, f", "  byte :: b, e", "  integer*2 :: c, d, r"]
        lines += [f"  {n} = {v}" for n, (t, v) in vals.items()]
        want = []
        for fe in exprs:
            lines.append(f"  r = {fe.text}")
            lines.append("  call outp(1, r)")
            lines.append("  call outp(2, ishft(r, -8))")
            # r is INTEGER*2: value converted from the expression type (sign/zero extension)
            v = fe.val
            want += [(1, v & 0xFF), (2, (v & 0xFFFF) >> 8)]
        lines.append("end program fz")
        src = "\n".join(lines) + "\n"
        try:
            info, cpu, ports, timeout = run_prog(src, f"fuzz{chunk}.f90")
        except ntf.NtfError as e:
            fails.append(f"fuzz chunk {chunk}: compile error {e.fmt()}\n{src}")
            bad += 1
            continue
        got = ports.writes
        if got != want:
            for i in range(len(want) // 2):
                if got[2 * i:2 * i + 2] != want[2 * i:2 * i + 2]:
                    fails.append(f"fuzz: r = {exprs[i].text}\n   vars {vals}\n   got {got[2*i:2*i+2]} want {want[2*i:2*i+2]}")
                    bad += 1
    return bad


def run_cmp_fuzz(n_cases, seed=77):
    """Random comparisons (all six operators, signed/unsigned/mixed widths) against Python."""
    rng = random.Random(seed)
    bad, per = 0, 15
    ops = {"==": lambda a, b: a == b, "/=": lambda a, b: a != b, "<": lambda a, b: a < b,
           "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}
    for chunk in range(0, n_cases, per):
        vals = {"a": ("I1", rng.choice([-128, -1, 0, 1, 127, rng.randint(-128, 127)])),
                "b": ("U1", rng.choice([0, 1, 127, 128, 255, rng.randint(0, 255)])),
                "c": ("I2", rng.choice([-32768, -129, -128, -1, 0, 127, 128, 255, 256, 32767, rng.randint(-32768, 32767)])),
                "d": ("I2", rng.randint(-300, 300))}
        vars_ = [(n, t, v) for n, (t, v) in vals.items()]
        lines = ["program fc", "  implicit none", "  integer*1 :: a", "  byte :: b", "  integer*2 :: c, d"]
        lines += [f"  {n} = {v}" for n, (t, v) in vals.items()]
        want, cases = [], []
        for _ in range(per):
            x, y = gen_expr(rng, vars_, rng.randint(0, 2)), gen_expr(rng, vars_, rng.randint(0, 2))
            if x.const and y.const:
                x = FE("a", "I1", vals["a"][1])
            op = rng.choice(list(ops))
            lines.append(f"  if ({x.text} {op} {y.text}) then")
            lines.append("    call outp(3, 1)")
            lines.append("  else")
            lines.append("    call outp(3, 0)")
            lines.append("  end if")
            want.append((3, int(ops[op](x.val, y.val))))
            cases.append(f"{x.text} {op} {y.text}")
        lines.append("end program fc")
        src = "\n".join(lines) + "\n"
        try:
            info, cpu, ports, timeout = run_prog(src, f"cmpfuzz{chunk}.f90")
        except ntf.NtfError as e:
            fails.append(f"cmp fuzz chunk {chunk}: compile error {e.fmt()}")
            bad += 1
            continue
        for i, (g, w) in enumerate(zip(ports.writes, want)):
            if g != w:
                fails.append(f"cmp fuzz: {cases[i]}  vars {vals}: got {g[1]} want {w[1]}")
                bad += 1
        if len(ports.writes) != len(want):
            fails.append(f"cmp fuzz chunk {chunk}: wrong number of outputs")
            bad += 1
    return bad


LOCKSTEP = ["examples/snake.f90", "tests/ntf/04_muldiv.f90", "tests/ntf/11_array_arg.f90", "tests/ntf/17_print.f90",
            "tests/ntf/21_bits.f90", "tests/ntf/30_shifts.f90", "tests/ntf/12_pointer.f90",
            "tests/ntf/60_dl011_alu_mem.f90", "tests/ntf/61_dl011_reg_load.f90", "tests/ntf/62_dl011_store.f90",
            "tests/ntf/63_dl011_step16.f90"]


def run_lockstep():
    """Instruction emulator vs microcode model (microcode.lockstep) on compiled programs."""
    import microcode as mc
    n_bad = 0
    for rel in LOCKSTEP:
        info = ntf.compile_and_assemble((ROOT / rel).read_text(), rel)
        img = bytearray(65536)
        for a, v in info["mem"].items():
            img[a] = v
        r = mc.lockstep(img, 400000)
        print(("PASS " if r is None else "FAIL ") + f"lockstep {rel}")
        if r is not None:
            fails.append(f"lockstep {rel}: {r}")
            n_bad += 1
    return n_bad


def main():
    files = sorted(TDIR.glob("*.f90")) + sorted((ROOT / "examples").glob("*.f90"))
    for p in files:
        r = check_file(p)
        print(("PASS " if r is None else "FAIL ") + p.name)
        if r:
            fails.append(r)
    nf = 600
    bad = run_fuzz(nf)
    print(f"fuzz: {nf} random expressions, {bad} mismatching")
    nc = 450
    badc = run_cmp_fuzz(nc)
    print(f"compare fuzz: {nc} random comparisons, {badc} mismatching")
    run_lockstep()
    import ntf_snake
    problems, report = ntf_snake.main(verbose=False)
    print("snake vs asm: " + ("equal" if not problems else "DIFFERENT"))
    fails.extend(problems)
    print(f"programs: {len(files)}, failures: {len(fails)}")
    for f in fails:
        print("  -", f)
    return len(fails)


if __name__ == "__main__":
    sys.exit(main())
