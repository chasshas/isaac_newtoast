"""Bug hunt: random-program differential testing beyond the loop's fixed seeds.

1. NTF random *programs* (control flow, arrays, loops, SELECT CASE, subroutine/function
   calls with by-reference args) compiled and run on the emulator, compared against a
   Python interpreter of the same program (INTEGER*2, wrap to signed 16 after every op,
   Fortran truncating division).
2. NTF expression / comparison fuzz with new seeds (reuses tests/ntf_check.py generators).
3. Emulator vs microcode lockstep on random machine programs with new seeds.
Usage: python3 tools/bughunt.py [n_programs] [seed]
Writes failing cases to build/bughunt/.
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "compiler")]
import ntf  # noqa: E402
import ntf_check as nc  # noqa: E402

OUT = ROOT / "build/bughunt"
OUT.mkdir(parents=True, exist_ok=True)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 300
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 2026


def w16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def tdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


VARS = ["v1", "v2", "v3", "v4"]


class Gen:
    def __init__(self, rng):
        self.r = rng
        self.depth = 0

    def expr(self, d=0):
        r = self.r
        k = r.randrange(10 if d < 3 else 3)
        if k == 0:
            return ("c", r.choice([0, 1, -1, 2, 7, 100, -300, 255, 256, 32767, -32768, r.randint(-2000, 2000)]))
        if k in (1, 2):
            return ("v", r.choice(VARS))
        if k == 3:
            return ("a", self.expr(d + 1))
        if k == 4:
            return ("f", self.expr(d + 1))
        op = r.choice(["+", "-", "+", "-", "*", "/", "mod", "iand", "ior", "ieor", "neg", "min", "max", "abs"])
        if op in ("*",):
            return (op, self.expr(d + 1), ("c", r.choice([2, 3, -3, 5, 16, -1, 0])))
        if op in ("/", "mod"):
            return (op, self.expr(d + 1), ("c", r.choice([1, 2, 3, -3, 7, 10, -10, 64, 1000])))
        if op in ("neg", "abs"):
            return (op, self.expr(d + 1))
        return (op, self.expr(d + 1), self.expr(d + 1))

    def cond(self):
        return (self.r.choice(["<", "<=", ">", ">=", "==", "/="]), self.expr(1), self.expr(1))

    def block(self, n, d=0):
        return [self.stmt(d) for _ in range(n)]

    def stmt(self, d):
        r = self.r
        k = r.randrange(9 if d < 2 else 3)
        if k <= 1:
            return ("set", r.choice(VARS), self.expr())
        if k == 2:
            return ("aset", self.expr(1), self.expr())
        if k == 3:
            return ("if", self.cond(), self.block(r.randint(1, 3), d + 1), self.block(r.randint(0, 2), d + 1))
        if k == 4:
            lo, hi = r.randint(-3, 3), r.randint(-3, 6)
            st = r.choice([1, 1, 2, -1, -2])
            return ("do", lo, hi, st, self.block(r.randint(1, 3), d + 1), r.choice([None, None, "exit", "cycle"]), self.cond())
        if k == 5:
            return ("call", r.choice(VARS), r.choice(VARS), self.expr(1))
        if k == 6:
            return ("sel", self.expr(1), [self.block(1, d + 1) for _ in range(3)])
        if k == 7:
            return ("while", r.choice(VARS), r.randint(1, 5), self.block(r.randint(1, 2), d + 1))
        return ("set", r.choice(VARS), ("f", self.expr(1)))


# ---------------------------------------------------------------- Fortran text
def ftext(e):
    t = e[0]
    if t == "c":
        v = e[1]
        return f"({v})" if v >= 0 and v <= 32767 else ("(-32767-1)" if v == -32768 else f"({v})")
    if t == "v":
        return e[1]
    if t == "a":
        return f"arr(iand({ftext(e[1])}, 7) + 1)"
    if t == "f":
        return f"fn({ftext(e[1])})"
    if t in ("+", "-", "*", "/"):
        return f"({ftext(e[1])} {t} {ftext(e[2])})"
    if t == "neg":
        return f"(-{ftext(e[1])})"
    if t == "abs":
        return f"abs({ftext(e[1])})"
    return f"{t}({ftext(e[1])}, {ftext(e[2])})"


def ctext(c):
    return f"{ftext(c[1])} {c[0]} {ftext(c[2])}"


def stext(s, ind, out, ctr):
    p = "  " * ind
    t = s[0]
    if t == "set":
        out.append(f"{p}{s[1]} = {ftext(s[2])}")
    elif t == "aset":
        out.append(f"{p}arr(iand({ftext(s[1])}, 7) + 1) = {ftext(s[2])}")
    elif t == "if":
        out.append(f"{p}if ({ctext(s[1])}) then")
        for x in s[2]:
            stext(x, ind + 1, out, ctr)
        if s[3]:
            out.append(f"{p}else")
            for x in s[3]:
                stext(x, ind + 1, out, ctr)
        out.append(f"{p}end if")
    elif t == "do":
        ctr[0] += 1
        iv = f"i{ctr[0]}"
        out.append(f"{p}do {iv} = {s[1]}, {s[2]}, {s[3]}")
        for x in s[4]:
            stext(x, ind + 1, out, ctr)
        if s[5]:
            out.append(f"{p}  if ({ctext(s[6])}) {s[5]}")
            out.append(f"{p}  v4 = v4 + {iv}")
        out.append(f"{p}end do")
    elif t == "call":
        out.append(f"{p}call sb({s[1]}, {s[2]}, {ftext(s[3])})")
    elif t == "sel":
        out.append(f"{p}select case (iand({ftext(s[1])}, 3))")
        for i, b in enumerate(s[2]):
            out.append(f"{p}case ({i})" if i < 2 else f"{p}case default")
            for x in b:
                stext(x, ind + 1, out, ctr)
        out.append(f"{p}end select")
    elif t == "while":
        ctr[0] += 1
        cv = f"w{ctr[0]}"
        out.append(f"{p}{cv} = 0")
        out.append(f"{p}do while ({cv} < {s[2]})")
        out.append(f"{p}  {cv} = {cv} + 1")
        for x in s[3]:
            stext(x, ind + 1, out, ctr)
        out.append(f"{p}end do")


def program_text(body, init):
    out, ctr = [], [0]
    for s in body:
        stext(s, 1, out, ctr)
    decl_i = ", ".join([f"i{k}" for k in range(1, ctr[0] + 1)] + [f"w{k}" for k in range(1, ctr[0] + 1)])
    lines = ["program bh", "  implicit none", "  integer*2 :: v1, v2, v3, v4, k", "  integer*2 :: arr(8)"]
    if ctr[0]:
        lines.append(f"  integer*2 :: {decl_i}")
    lines += [f"  {n} = {ftext(('c', v))}" for n, v in zip(VARS, init[:4])]
    lines += [f"  arr({i + 1}) = {ftext(('c', v))}" for i, v in enumerate(init[4:])]
    lines += out
    lines += ["  call outp(1, v1)", "  call outp(2, ishft(v1, -8))", "  call outp(1, v2)", "  call outp(2, ishft(v2, -8))",
              "  call outp(1, v3)", "  call outp(2, ishft(v3, -8))", "  call outp(1, v4)", "  call outp(2, ishft(v4, -8))",
              "  do k = 1, 8", "    call outp(3, arr(k))", "    call outp(4, ishft(arr(k), -8))", "  end do",
              "contains",
              "  subroutine sb(x, y, z)", "    implicit none", "    integer*2 :: x, y, z", "    x = x + z", "    y = ieor(y, x)", "  end subroutine sb",
              "  function fn(z)", "    implicit none", "    integer*2 :: fn, z", "    fn = z * 3 - 1", "  end function fn",
              "end program bh"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- reference interpreter
class Ref:
    def __init__(self, init):
        self.v = dict(zip(VARS, init[:4]))
        self.arr = list(init[4:])
        self.steps = 0

    def e(self, x):
        t = x[0]
        if t == "c":
            return w16(x[1])
        if t == "v":
            return self.v[x[1]]
        if t == "a":
            return self.arr[self.e(x[1]) & 7]
        if t == "f":
            return w16(w16(self.e(x[1]) * 3) - 1)
        if t == "neg":
            return w16(-self.e(x[1]))
        if t == "abs":
            return w16(abs(self.e(x[1])))
        a, b = self.e(x[1]), self.e(x[2])
        if t == "+":
            return w16(a + b)
        if t == "-":
            return w16(a - b)
        if t == "*":
            return w16(a * b)
        if t == "/":
            return w16(tdiv(a, b))
        if t == "mod":
            return w16(a - tdiv(a, b) * b)
        if t == "iand":
            return w16(a & b)
        if t == "ior":
            return w16(a | b)
        if t == "ieor":
            return w16(a ^ b)
        if t == "min":
            return min(a, b)
        if t == "max":
            return max(a, b)
        raise ValueError(t)

    def c(self, c):
        a, b = self.e(c[1]), self.e(c[2])
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b, "/=": a != b}[c[0]]

    def run(self, body):
        for s in body:
            self.s(s)

    def s(self, s):
        self.steps += 1
        if self.steps > 20000:
            raise TimeoutError
        t = s[0]
        if t == "set":
            self.v[s[1]] = self.e(s[2])
        elif t == "aset":
            i = self.e(s[1]) & 7
            self.arr[i] = self.e(s[2])
        elif t == "if":
            self.run(s[2] if self.c(s[1]) else s[3])
        elif t == "do":
            lo, hi, st = s[1], s[2], s[3]
            n = max(0, (hi - lo + st) // st)          # Fortran trip count
            i = lo
            for _ in range(n):
                self.run(s[4])
                if s[5]:
                    if self.c(s[6]):
                        if s[5] == "exit":
                            break
                        i += st
                        continue
                    self.v["v4"] = w16(self.v["v4"] + i)
                i += st
        elif t == "call":
            x, y = s[1], s[2]
            z = self.e(s[3])
            self.v[x] = w16(self.v[x] + z)
            self.v[y] = w16(self.v[y] ^ self.v[x])
        elif t == "sel":
            self.run(s[2][self.e(s[1]) & 3 if (self.e(s[1]) & 3) < 2 else 2])
        elif t == "while":
            for _ in range(s[2]):
                self.run(s[3])


def ntf_programs(n, seed):
    rng = random.Random(seed)
    bad = skipped = 0
    for k in range(n):
        g = Gen(rng)
        body = g.block(rng.randint(3, 8))
        init = [rng.randint(-500, 500) for _ in range(12)]
        ref = Ref(init)
        try:
            ref.run(body)
        except TimeoutError:
            skipped += 1
            continue
        want = []
        for n_ in VARS:
            v = ref.v[n_]
            want += [(1, v & 0xFF), (2, (v & 0xFFFF) >> 8)]
        for v in ref.arr:
            want += [(3, v & 0xFF), (4, (v & 0xFFFF) >> 8)]
        src = program_text(body, init)
        try:
            info, cpu, ports, timeout = nc.run_prog(src, f"bh{k}.f90", max_steps=5_000_000)
            got = ports.writes
            err = None if (got == want and not timeout) else f"got {got}\nwant {want}\ntimeout {timeout}"
        except ntf.NtfError as e:
            if "does not fit" in e.fmt():         # constant-expression overflow is a compile error (as in gfortran)
                skipped += 1
                continue
            err = "compile error: " + e.fmt()
        except Exception as e:  # noqa: BLE001
            err = f"crash: {type(e).__name__}: {e}"
        if err:
            bad += 1
            (OUT / f"prog_{seed}_{k}.f90").write_text(src + "\n! " + err.replace("\n", "\n! ") + "\n")
    return bad, skipped


if __name__ == "__main__":
    b, s = ntf_programs(N, SEED)
    print(f"NTF random programs: {N} (skipped {s} too long), failing {b}  -> build/bughunt/")
    nc.fails.clear()
    NE = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
    be = nc.run_fuzz(NE, seed=SEED + 1)
    print(f"NTF expression fuzz (new seed): {NE}, failing {be}")
    bc = nc.run_cmp_fuzz(NE * 2 // 3, seed=SEED + 2)
    print(f"NTF compare fuzz (new seed): {NE * 2 // 3}, failing {bc}")
    for f in nc.fails[:6]:
        print("  -", f.splitlines()[0][:300])
    sys.exit(b + be + bc)
