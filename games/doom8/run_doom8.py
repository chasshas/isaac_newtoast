"""Run DOOM8 v2 on the Isaac Newtoast emulator: bot player, screenshots, video.

The bot reads the game state from emulator RAM at each joystick read (like a
player looking at the screen): it fires when a live imp is under the
crosshair (TARGET, set by the CPU's sprite renderer) and otherwise walks the
shortest path to the exit, treating live imps as obstacles; if only an imp
blocks the way it walks up to it and shoots.
Outputs build/doom8_screens.png and, with --video, build/doom8_play.mp4.
Exit code = number of problems.
"""
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import isaac_newtoast as d  # noqa: E402
import gen_tables  # noqa: E402
from tools.fontpath import dejavu  # noqa: E402

F = dejavu("DejaVuSansMono.ttf")  # look it up before the game run, so a missing font fails at once
gen_tables.main()
mem, lab, _ = d.assemble((HERE / "doom8.asm").read_text(encoding="utf-8"), base_dir=HERE)
problems = []
if lab["cp_end"] > 0x8100:
    problems.append("call page overflow")
FWD_K, BACK_K, LEFT, RIGHT, FIRE = 1, 2, 4, 8, 16
NAMES = {0: "-", 1: "FORWARD", 2: "BACK", 4: "TURN LEFT", 8: "TURN RIGHT", 16: "FIRE"}
STEP = [-16, 1, 16, -1]
cpu = d.CPU()
cpu.load(mem)
io = lambda k: cpu.mem[0xFF00 + k]


def objs():
    return [(cpu.mem[0x8280 + 8 * i], cpu.mem[0x8281 + 8 * i]) for i in range(4)]


def bfs(pos, fac, blocked, hunt=()):
    """Shortest input sequence; goal = exit, or (hunt) facing an adjacent imp."""
    mapb = cpu.mem[0x8300:0x8400]
    start = (pos, fac)
    prev = {start: None}
    q = deque([start])
    while q:
        s = q.popleft()
        p, f = s
        if (hunt and p + STEP[f] in hunt) or (not hunt and mapb[p] == 3):
            if s == start:
                return 0
            while prev[s] and prev[s][0] != start:
                s = prev[s][0]
            return prev[s][1] if prev[s] else 0
        n = p + STEP[f]
        cand = [((p, (f - 1) & 3), LEFT), ((p, (f + 1) & 3), RIGHT)]
        if mapb[n] in (0, 3) and n not in blocked:
            cand.append(((n, f), FWD_K))
        for ns, k in cand:
            if ns not in prev:
                prev[ns] = (s, k)
                q.append(ns)
    return None


def bot():
    tgt, weapt = io(0x3C), io(0x3B)
    ob = objs()
    if tgt != 0xFF and 1 <= ob[tgt][1] <= 3:
        return FIRE if weapt == 0 else 0
    alive = {c for c, st in ob if 1 <= st <= 3}
    if alive:                      # Doom-style: clear the level, then exit
        k = bfs(io(0x30), io(0x31), alive, hunt=alive)
        if k is not None:
            return FIRE if (k == 0 and weapt == 0) else k
    k = bfs(io(0x30), io(0x31), alive)
    if k is None:
        k = bfs(io(0x30), io(0x31), set())
        if k == FWD_K and io(0x30) + STEP[io(0x31)] in alive:
            return FIRE if weapt == 0 else 0
    return k or 0


class Dev:
    def __init__(self):
        self.lo = self.hi = 0
        self.screen = {}
        self.writes = 0
        self.polls = 0
        self.frames = []            # (screen, meta, input)

    def rd(self, k):
        if k == 0x07:
            self.polls += 1
            return 0x80 if self.polls % 4 == 0 else 0x00
        if k == 0x05:
            key = bot() if len(self.frames) < 600 else 0
            meta = (io(0x30), io(0x31), io(0x32), io(0x33), io(0x34), objs(), bytes(cpu.mem[0x8300:0x8400]))
            self.frames.append((dict(self.screen), meta, key))
            return key
        return 0

    def wr(self, k, v):
        self.writes += 1
        if k == 0:
            self.lo = v
        elif k == 1:
            self.hi = v
        elif k == 2:
            self.screen[self.hi << 8 | self.lo] = v


dev = Dev()
cpu.port_read, cpu.port_write = dev.rd, dev.wr
cyc, wrt = [], []
lc = lw = lf = 0
while not cpu.halted and len(dev.frames) <= 600:
    cpu.step()
    if len(dev.frames) != lf:
        cyc.append(cpu.cycles - lc)
        wrt.append(dev.writes - lw)
        lc, lw, lf = cpu.cycles, dev.writes, len(dev.frames)
meta_end = (io(0x30), io(0x31), io(0x32), io(0x33), io(0x34), objs(), bytes(cpu.mem[0x8300:0x8400]))
dev.frames.append((dict(dev.screen), meta_end, 0))
state, hp, ammo, kills = io(0x35), io(0x32), io(0x33), io(0x34)
shots = sum(1 for f in dev.frames if f[2] == FIRE)
print(f"halted={cpu.halted} state={state} HP={hp} AMMO={ammo} KILLS={kills} frames={len(dev.frames) - 1} fire inputs={shots}")
if not (cpu.halted and state == 1):
    problems.append(f"level not completed (state {state}, pc {cpu.pc:04X}, frames {len(dev.frames)})")
for name in ("illegal", "odd_fetch", "rom_write"):
    if getattr(cpu, name):
        problems.append(f"{name}: {getattr(cpu, name)}")
c2 = cyc[1:] or cyc
avg_c, avg_w = sum(c2) / len(c2), sum(wrt[1:] or wrt) / len(c2)
print(f"per frame: {avg_c:,.0f} clock steps avg (max {max(c2):,}) -> {4e6 / avg_c:.1f} fps CPU-bound at 4 MHz; "
      f"{avg_w:,.0f} port writes avg (first frame {wrt[0]:,}) -> {30000 / avg_w:.1f} fps if the card takes 30,000 writes/s (assumed)")
seen = set()
for scr, meta, key in dev.frames:
    for st in (s for _, s in meta[5]):
        seen.add(st)
print("imp states seen:", sorted(seen))

# ---------------------------------------------------------------- drawing
font, small, big = ImageFont.truetype(F, 15), ImageFont.truetype(F, 12), ImageFont.truetype(F, 18)
WALL = {"#": 250, "%": 230, "H": 200, "X": 185, "+": 150, "*": 140, "=": 110, ":": 100, "-": 80, "~": 75}
IMPC = set("&ow^vx,()O/\\|_")


def colour(ch, r, c):
    if r >= 16:
        return (235, 60, 40) if r == 17 else (200, 160, 60)
    if ch == "@":
        return (255, 190, 40)
    if ch in WALL:
        v = WALL[ch]
        return (v, int(v * 0.55), int(v * 0.35))
    if ch == "E":
        return (90, 160, 255)
    if ch in ".,;":
        return (95, 75, 55)
    if 8 <= r and 26 <= c <= 39 and ch in "[]_n()|/\\":
        return (175, 175, 185)
    if ch in IMPC or ch == "&":
        return (200, 120, 60) if ch == "&" else (240, 230, 200) if ch in "oOx" else (170, 90, 50)
    return (220, 220, 220)


def frame_image(i, title):
    scr, meta, key = dev.frames[i]
    pos, fac, hp_, am, kl, ob, mp = meta
    img = Image.new("RGB", (940, 470), (8, 8, 10))
    g = ImageDraw.Draw(img)
    g.text((20, 6), title, font=small, fill=(150, 150, 160))
    for r in range(19):
        for c in range(64):
            v = scr.get(r * 64 + c, 32)
            ch = chr(v) if 32 <= v < 127 else "?"
            if ch != " ":
                g.text((20 + c * 10, 28 + r * 19 + (6 if r >= 16 else 0)), ch, font=font, fill=colour(ch, r, c))
    g.line((20, 28 + 16 * 19 + 2, 660, 28 + 16 * 19 + 2), fill=(90, 70, 50), width=2)
    ox, oy, cs = 690, 36, 14
    g.text((ox, 12), "map from RAM 0x8300 (debug)", font=small, fill=(150, 150, 160))
    for y in range(16):
        for x in range(16):
            v = mp[y * 16 + x]
            colr = {0: (28, 28, 34), 1: (140, 70, 45), 3: (70, 140, 255)}.get(v, (255, 0, 255))
            g.rectangle((ox + x * cs, oy + y * cs, ox + x * cs + cs - 2, oy + y * cs + cs - 2), fill=colr)
    for cell, st in ob:
        if st:
            col = (60, 220, 60) if st <= 3 else (110, 60, 40)
            g.rectangle((ox + (cell & 15) * cs + 2, oy + (cell >> 4) * cs + 2,
                         ox + (cell & 15) * cs + cs - 4, oy + (cell >> 4) * cs + cs - 4), fill=col)
    cx, cy = ox + (pos & 15) * cs + cs // 2 - 1, oy + (pos >> 4) * cs + cs // 2 - 1
    g.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(255, 230, 80))
    dx, dy = [(0, -1), (1, 0), (0, 1), (-1, 0)][fac]
    g.line((cx, cy, cx + dx * 12, cy + dy * 12), fill=(255, 230, 80), width=3)
    g.text((ox, oy + 16 * cs + 8), "green = imp, brown = corpse", font=small, fill=(150, 150, 160))
    g.text((20, 420), f"input: {NAMES.get(key, key)}", font=big, fill=(240, 240, 240))
    if i < len(cyc):
        g.text((300, 424), f"{cyc[i]:,} clock steps, {wrt[i]:,} port writes this frame", font=small, fill=(150, 150, 160))
    return img


def first(pred):
    return next((i for i, f in enumerate(dev.frames) if pred(f)), None)


def has_char(f, chars):
    return any(chr(v) in chars for a, v in f[0].items() if a < 16 * 64 and 30 <= (a & 63) <= 34)


picks = [(0, "start")]
i_imp = first(lambda f: any(chr(v) == "&" for a, v in f[0].items() if a < 16 * 64))
if i_imp is not None:
    picks.append((i_imp, "imp in view"))
i_flash = first(lambda f: any(chr(v) == "@" for a, v in f[0].items() if a < 16 * 64 and (a >> 6) >= 8 and 27 <= (a & 63) <= 37))
if i_flash is not None:
    picks.append((i_flash, "pistol fired: muzzle flash"))
i_pain = first(lambda f: any(st == 3 for _, st in f[1][5]))
if i_pain is not None:
    picks.append((i_pain + 1, "imp in pain"))
i_atk = first(lambda f: any(st == 2 for _, st in f[1][5]))
if i_atk is not None:
    picks.append((i_atk + 4, "imp throws a fireball"))
i_die = first(lambda f: any(st == 4 for _, st in f[1][5]))
if i_die is not None:
    picks.append((i_die + 1, "imp dying"))
picks.append((len(dev.frames) - 1, "end"))
picks = [(min(p, len(dev.frames) - 1), t) for p, t in picks]
imgs = [frame_image(p, f"frame {p}: {t}") for p, t in picks]
cols = 2
sheet = Image.new("RGB", (imgs[0].width * cols, imgs[0].height * ((len(imgs) + cols - 1) // cols)), (0, 0, 0))
for k, im in enumerate(imgs):
    sheet.paste(im, ((k % cols) * im.width, (k // cols) * im.height))
sheet.save(ROOT / "build" / "doom8_screens.png")
print("screenshots:", ROOT / "build" / "doom8_screens.png", picks)

if "--video" in sys.argv:
    tmp = Path(tempfile.mkdtemp(dir=str(ROOT / "build")))
    n = 0
    for i in range(len(dev.frames)):
        im = frame_image(i, f"DOOM8 on Isaac Newtoast (emulator, bot player)  frame {i}/{len(dev.frames) - 1}")
        for _ in range(12 if i in (0, len(dev.frames) - 1) else 1):
            im.save(tmp / f"f{n:05d}.png")
            n += 1
    out = ROOT / "build" / "doom8_play.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "8", "-i", str(tmp / "f%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
    for f_ in tmp.iterdir():
        f_.unlink()
    tmp.rmdir()
    print(f"video: {out} {n / 8:.1f} s at 8 fps")

import microcode as mc  # noqa: E402
img = bytearray(65536)
for k, v in mem.items():
    img[k] = v
err = mc.lockstep(img, 60000)
print("microcode lockstep, first 60,000 instructions:", err or "OK")
if err:
    problems.append(err)
print("PROBLEMS:", len(problems))
for p in problems:
    print("  -", p)
sys.exit(len(problems))
