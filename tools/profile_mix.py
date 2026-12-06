"""Dynamic instruction-mix profiler for ISA improvement work.

Runs DOOM8 v3 (scripted joystick, N frames) on the emulator and counts, per
executed instruction: mnemonic/operand shape, clock steps, adjacent pairs and
triples. Prints the hot list and writes build/profile_mix.txt.
Usage: python3 tools/profile_mix.py [frames]
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "games/doom8v3"))
import isaac_newtoast as d  # noqa: E402
from disasm import _disasm_raw  # noqa: E402
import build_v3  # noqa: E402
import dev_v3  # noqa: E402

FRAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 40
HERE = ROOT / "games/doom8v3"
rom, lab, _ = build_v3.build()               # 32 KB program ROM image; the game copies its call page to RAM
cpu = d.CPU()
cpu.mem[:0x8000] = rom
script = [1, 1, 1, 8, 8, 1, 1, 16, 0, 1, 4, 4, 1, 1, 16, 1, 32, 1, 8, 1]
card = dev_v3.Card(joy_cb=lambda f: script[f % len(script)], clock=lambda: cpu.cycles)
cpu.port_read, cpu.port_write = card.rd, card.wr   # the steps include the waits for the video card (dev_v3 timing)


def shape(txt):
    t = re.sub(r";.*", "", txt).strip()
    t = re.sub(r"#\S+", "#imm", t)
    t = re.sub(r"\[IO:[^\]]+\]", "[IO:k]", t)
    t = re.sub(r"0x[0-9A-Fa-f]+", "addr", t)
    t = re.sub(r"\b(R[0-3]|XL|XH|YL|YH)\b", "r", t)
    return t


cache = {}
mix, cyc, pairs, triples = Counter(), Counter(), Counter(), Counter()
prev = prev2 = None
total_c = total_i = 0
# skip boot (font upload) until the first JOY read
while card.frame < 2 and not cpu.halted:
    cpu.step()
while card.frame < FRAMES + 2 and not cpu.halted:
    w = cpu.mem[cpu.pc] << 8 | cpu.mem[cpu.pc + 1]
    s = cache.get(w) or cache.setdefault(w, shape(_disasm_raw(w, cpu.pc)))
    c0 = cpu.cycles
    cpu.step()
    dc = cpu.cycles - c0
    mix[s] += 1
    cyc[s] += dc
    total_c += dc
    total_i += 1
    if prev:
        pairs[(prev, s)] += 1
        if prev2:
            triples[(prev2, prev, s)] += 1
    prev2, prev = prev, s
out = [f"DOOM8 v3, {FRAMES} frames: {total_i:,} instructions, {total_c:,} steps, CPI {total_c / total_i:.2f}",
       "", "top by steps (share, count, steps/instr):"]
for s, c in cyc.most_common(30):
    out.append(f"  {100 * c / total_c:5.1f}%  {mix[s]:>9,}  {c / mix[s]:.1f}  {s}")
out += ["", "top pairs (share of instructions):"]
for p, n in pairs.most_common(25):
    out.append(f"  {100 * n / total_i:5.1f}%  {p[0]}  ->  {p[1]}")
out += ["", "top triples:"]
for p, n in triples.most_common(20):
    out.append(f"  {100 * n / total_i:5.1f}%  {' -> '.join(p)}")
txt = "\n".join(out)
(ROOT / "build/profile_mix.txt").write_text(txt + "\n", newline="\n")
print(txt)
