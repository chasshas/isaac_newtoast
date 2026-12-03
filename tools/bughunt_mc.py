"""Bug hunt, machine level: emulator vs microcode lockstep with new seeds and
denser edge-case states (pointers at page/region edges, SP near 0x8000/0xFFFF,
branches at the last word of a page, A/flags at 0x00/0x7F/0x80/0xFF).
Usage: python3 tools/bughunt_mc.py [n] [seed]
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402
import microcode as mc  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 99)
isa_ops = set()
for i in d.INSTRS:
    mh, mt = (i.mask >> 8) & 0xFF, (i.match >> 8) & 0xFF
    isa_ops |= {v for v in range(256) if v & mh == mt}
ops = [o for o in sorted(isa_ops) if o not in (0x07, 0xFF)]
EDGE8 = [0x00, 0x01, 0x7F, 0x80, 0xFE, 0xFF]
EDGE16 = [0x80FF, 0x8100, 0xFEFE, 0xFEFF, 0xFF00, 0xFF1F, 0xFF20, 0xFFFE, 0xFFFF, 0x0000, 0x7FFF, 0x8000]
problems = []
for trial in range(N):
    mem = bytearray(rng.randrange(256) for _ in range(65536)) if trial % 4 == 0 else bytearray(65536)
    base = rng.choice([0x0000, 0x00F0, 0x01F8, 0x7FF0, 0x80F0, 0x8100])
    for a in range(base, base + 0x200, 2):
        o = rng.choice(ops)
        mem[a & 0xFFFF], mem[(a + 1) & 0xFFFF] = o, rng.randrange(256) & (0xFE if 0x10 <= o <= 0x16 else 0xFF)
    mem[0x0008], mem[0x0009] = 0x43, 0x01
    mem[0x000A], mem[0x000B] = 0x55, 0x0F
    mem[0x000C], mem[0x000D] = 0x06, 0x00
    regs = [rng.choice(EDGE8 + [rng.randrange(256)]) for _ in range(8)]
    px, py, sp = rng.choice(EDGE16), rng.choice(EDGE16), rng.choice(EDGE16 + [0xFEFF, 0x9000])
    a_ = rng.choice(EDGE8)
    fl = rng.randrange(16)

    def setup(c, regs=regs, px=px, py=py, sp=sp, a_=a_, fl=fl, base=base):
        c.R = list(regs)
        c.R[4], c.R[5], c.R[6], c.R[7] = px & 0xFF, px >> 8, py & 0xFF, py >> 8
        c.A = a_
        c.pc = base
        if hasattr(c, "SP"):
            c.SP = sp
        elif hasattr(c, "sp"):
            c.sp = sp
        c.Z, c.C, c.N, c.I = fl & 1, fl >> 1 & 1, fl >> 2 & 1, fl >> 3 & 1
    try:
        err = mc.lockstep(mem, 2000, setup, irq_at=rng.randrange(20, 400) if trial % 3 == 0 else None,
                          nmi_at=rng.randrange(400, 900) if trial % 5 == 0 else None)
    except Exception as e:  # noqa: BLE001
        err = f"crash {type(e).__name__}: {e}"
    if err:
        problems.append(f"trial {trial} base {base:04X} X {px:04X} Y {py:04X} SP {sp:04X}: {err}")
        if len(problems) >= 8:
            break
print(f"lockstep edge-state random programs: {trial + 1}, problems {len(problems)}")
for p in problems:
    print("  -", p[:400])
sys.exit(len(problems))
