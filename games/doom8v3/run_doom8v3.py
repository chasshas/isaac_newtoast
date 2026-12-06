"""Run DOOM8 v3 on the Isaac Newtoast emulator: device model, bot player (both maps), true-pixel renders, video, checks.

Video card model is ASSUMED (DL-006 not final), see dev_v3.py / top of doom8v3.asm:
  VCTRL b3 selects font RAM; glyph*8+row addressing; 64 x 19 text VRAM; monochrome glyphs (tint below is display only);
  JOY 0x05 (b0 fwd b1 back b2 left b3 right b4 fire b5 strafe/use b6 weapon switch); TONE 0x0C (period byte, 0 = silence).
Outputs: build/doom8v3_screens.png, with --video build/doom8v3_play.mp4. Exit code = number of problems.
Options: --video, --max-frames N, --start-level 2 (development only), --no-lockstep, --quick (stop after N frames, no checks)
"""
import math
import random
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import isaac_newtoast as d  # noqa: E402
import gen_v3  # noqa: E402
import glyphs_v3  # noqa: E402
import dev_v3  # noqa: E402
from tools.fontpath import dejavu  # noqa: E402

ARGV = sys.argv[1:]
opt = lambda n, default=None: (ARGV[ARGV.index(n) + 1] if n in ARGV and ARGV.index(n) + 1 < len(ARGV) else default)
MAX_FRAMES = int(opt("--max-frames", 4000))
START_LEVEL = int(opt("--start-level", 1))
WANT_VIDEO = "--video" in ARGV

gen_v3.main()
src = (HERE / "doom8v3.asm").read_text(encoding="utf-8")
mem, lab, _ = d.assemble(src, base_dir=HERE)
S = d.SYMS
problems = []
if lab["cp_end"] > 0x8100:
    problems.append("call page overflow")
if lab["rom_end"] > 0x8000:
    problems.append(f"code+tables do not fit below 0x8000: {lab['rom_end']:#x}")
image = bytearray(65536)
for k, v in mem.items():
    image[k] = v
if START_LEVEL != 1:
    image[lab["start_level_ldi"] + 1] = START_LEVEL
print(f"assembled: code+tables end {lab['rom_end']:#06x} (ROM limit 0x8000), call page end {lab['cp_end']:#06x}")

cpu = d.CPU()
cpu.mem[:] = image
io = lambda n: cpu.mem[0xFF00 + S[n]]
THG, MAPR, IDB = 0x8400, 0x8300, 0x82A0

JOY_FWD, JOY_BACK, JOY_L, JOY_R, JOY_FIRE, JOY_USE, JOY_SW = 1, 2, 4, 8, 16, 32, 64


# ======================================================================= bot
def things():
    out = []
    for i in range(24):
        r = cpu.mem[THG + 16 * i:THG + 16 * i + 16]
        if r[0]:
            out.append(dict(id=i, k=r[0], x=r[1], y=r[2], st=r[3], tm=r[4], hp=r[5], vy=r[6], aux=r[7], dep=r[8], sx=r[9]))
    return out


def a_to(dx, dy):
    return int(round(math.atan2(dy, dx) / (2 * math.pi) * 64)) & 63


def angerr(want, have):
    return ((want - have + 32) & 63) - 32


class Bot:
    def __init__(self):
        self.stuck_ref = (0.0, 0.0)
        self.stuck_n = 0
        self.jig = 0
        self.use_toggle = 0
        self.sw_toggle = 0
        self.log = []

    def pos(self):
        return io("PXH") + io("PXL") / 256.0, io("PYH") + io("PYL") / 256.0

    def passable(self, mp, c, keys):
        v = mp[c]
        return v == 0 or v in (4, 6, 7) or (v == 5 and keys)

    def bfs(self, start, goals, mp, keys, allow_goal_wall=False):
        prev = {start: None}
        q = deque([start])
        while q:
            c = q.popleft()
            if c in goals:
                path = []
                while c is not None:
                    path.append(c)
                    c = prev[c]
                return path[::-1]
            for dc in (-16, 16, -1, 1):
                n = c + dc
                if not (0 <= n < 256) or (dc in (-1, 1) and (n >> 4) != (c >> 4)) or n in prev:
                    continue
                if self.passable(mp, n, keys) or (n in goals and allow_goal_wall):
                    prev[n] = c
                    q.append(n)
        return None

    def decide(self):
        st = io("STATE")
        if io("FONTSET") == 3 or st != 0:
            return JOY_FIRE if (self.use_toggle ^ 1) else 0
        mp = bytes(cpu.mem[MAPR:MAPR + 256])
        keys = io("KEYS")
        th = things()
        hp = io("HP")
        weap, wt = io("WEAP"), io("WEAPT")
        x, y = self.pos()
        ang = io("ANG")
        key = 0
        # ---- weapon choice
        if io("HAVESG") and weap == 0 and io("SHELLS") > 0 and wt == 0:
            self.sw_toggle ^= 1
            if self.sw_toggle:
                key |= JOY_SW
        elif weap == 1 and io("SHELLS") == 0 and io("AMMO") > 0 and wt == 0:
            self.sw_toggle ^= 1
            if self.sw_toggle:
                key |= JOY_SW
        # ---- fireball dodge: strafe away from an incoming ball
        for t in th:
            if t["k"] == 3 and t["sx"] != 0xFF and t["dep"] <= 56 and abs(t["sx"] - 64) <= 9:
                key |= JOY_USE | (JOY_L if t["sx"] >= 64 else JOY_R)
                break
        dodge = bool(key & JOY_USE)
        # ---- combat: imps drawn in the id buffer
        idb = cpu.mem[IDB:IDB + 64]
        imps = {t["id"]: t for t in th if t["k"] == 1 and t["st"] in (1, 2, 3)}
        cols = {}
        for c in range(64):
            if idb[c] in imps:
                cols.setdefault(idb[c], []).append(c)
        if cols:
            tid = min(cols, key=lambda i: imps[i]["dep"])
            cs = cols[tid]
            c0 = min(cs, key=lambda c: abs(c - 31.5))
            if 31 <= c0 <= 32:
                if wt == 0:
                    key |= JOY_FIRE
            elif not dodge:
                key |= JOY_L if c0 < 31 else JOY_R
            if imps[tid]["dep"] > 56 and not dodge and 28 <= c0 <= 35:
                key |= JOY_FWD
            return key
        if dodge:
            return key
        # ---- objectives: items, imps, exit
        goals = {}
        for t in th:
            if t["k"] == 2:
                s = t["st"]
                if s in (0, 1) and hp >= 100:
                    continue
                if s == 2 and io("AMMO") >= 190:
                    continue
                if s == 3 and io("SHELLS") >= 46:
                    continue
                goals[(t["y"] >> 3) * 16 + (t["x"] >> 3)] = "item"
        if not goals:
            for t in th:
                if t["k"] == 1 and t["st"] in (1, 2, 3):
                    goals[(t["y"] >> 3) * 16 + (t["x"] >> 3)] = "imp"
        exitc = [i for i in range(256) if mp[i] == 3]
        if not goals:
            for e in exitc:
                goals[e] = "exit"
        cell = int(y) * 16 + int(x)
        path = self.bfs(cell, set(goals), mp, keys, allow_goal_wall=True)
        if path is None:
            # try without the blue door being passable etc.: wander
            self.jig += 1
            return key | JOY_L | (JOY_FWD if (self.jig // 8) % 2 else 0)
        kind = goals[path[-1]]
        if len(path) == 1:
            tgt = path[0]
        else:
            tgt = path[1]
        tx, ty = (tgt & 15) + 0.5, (tgt >> 4) + 0.5
        # waypoint: aim at the next cell, or the one after when already close to its centre line
        if len(path) > 2 and math.hypot(tx - x, ty - y) < 0.45 and mp[tgt] == 0:
            tgt = path[2]
            tx, ty = (tgt & 15) + 0.5, (tgt >> 4) + 0.5
        want = a_to(tx - x, ty - y)
        err = angerr(want, ang)
        nxt = path[1] if len(path) > 1 else path[0]
        door_next = mp[nxt] in (4, 5) and nxt != cell
        exit_next = mp[nxt] == 3
        dist = math.hypot(tx - x, ty - y)
        if abs(err) >= 2:
            key |= JOY_L if err < 0 else JOY_R
            if abs(err) <= 4 and dist > 0.7:
                key |= JOY_FWD
        else:
            if (door_next or exit_next) and dist < 1.15:
                self.use_toggle ^= 1
                if self.use_toggle:
                    key |= JOY_USE
                elif exit_next or door_next:
                    pass
                if not (door_next and mp[nxt] == 5 and not keys):
                    return key
            key |= JOY_FWD
        # stuck detection
        if (abs(x - self.stuck_ref[0]) + abs(y - self.stuck_ref[1])) < 0.08:
            self.stuck_n += 1
        else:
            self.stuck_n = 0
            self.stuck_ref = (x, y)
        if self.stuck_n > 30 and not (door_next or exit_next):
            self.jig += 1
            return (JOY_USE | (JOY_L if (self.jig // 6) % 2 else JOY_R)) | (JOY_FWD if self.jig % 3 else 0)
        return key


# ======================================================================= device + run
bot = Bot()
card = dev_v3.Card()
snap = []          # per JOY read: dict
A_CLS = {1: {0: "blank", **glyphs_v3.level_wall_set(1)[1].classes()}, 2: {0: "blank", **glyphs_v3.level_wall_set(2)[1].classes()},
         3: {0: "blank", **glyphs_v3.text_set()[1].classes()}}
B_CLS = {0: "blank", **glyphs_v3.build()["B"].classes()}


def snapshot():
    return dict(vram=bytes(card.vram), fontset=io("FONTSET"), font=None, pos=(io("PXH"), io("PXL"), io("PYH"), io("PYL")),
                ang=io("ANG"), hp=io("HP"), ammo=io("AMMO"), shells=io("SHELLS"), weap=io("WEAP"), wt=io("WEAPT"), state=io("STATE"),
                level=io("LEVEL"), kills=io("KILLS"), picked=io("PICKED"), keys=io("KEYS"),
                things=bytes(cpu.mem[THG:THG + 384]), map=bytes(cpu.mem[MAPR:MAPR + 256]), cycles=cpu.cycles, writes=card.writes,
                tone=len(card.tone))


last_key = [0]


def joy(frame):
    s = snapshot()
    if len(snap) == 0 or frame % 1 == 0:
        s["font"] = bytes(card.font) if (len(snap) < 2 or s["fontset"] != snap[-1]["fontset"] or frame % 40 == 0) else None
    s["input"] = last_key[0]
    snap.append(s)
    if len(snap) > 1:
        snap[-2]["input_next"] = None
    k = bot.decide() if len(snap) < MAX_FRAMES else 0
    snap[-1]["input_out"] = k
    last_key[0] = k
    return k


card.joy_cb = joy
cpu.port_read, cpu.port_write = card.rd, card.wr
t0 = time.time()
saved = {}          # CPU states captured during play, replayed under the microcode model afterwards


def save_state(tag):
    saved[tag] = dict(mem=bytes(cpu.mem), A=cpu.A, R=list(cpu.R), pc=cpu.pc, SP=cpu.SP, Z=cpu.Z, C=cpu.C, N=cpu.N, I=cpu.I, frame=len(snap))


while not cpu.halted and len(snap) < MAX_FRAMES:
    cpu.step()
    n_ = len(snap)
    if n_ == 40 and "early play" not in saved:
        save_state("early play")
    elif n_ > 40 and "fireball" not in saved and n_ % 2 == 0 and any(cpu.mem[THG + 16 * j] == 3 for j in range(24)):
        save_state("fireball in flight")
    elif n_ > 40 and "intermission" not in saved and io("FONTSET") == 3 and io("STATE") == 1:
        save_state("intermission")
wall = time.time() - t0
snap.append(snapshot())
snap[-1]["font"] = bytes(card.font)
snap[-1]["input_out"] = 0
for s in snap:
    s.setdefault("input_out", 0)
state, level, hp = io("STATE"), io("LEVEL"), io("HP")
print(f"run: halted={cpu.halted} state={state} level={level} HP={hp} frames={len(snap) - 1} wall {wall:.0f}s")
if not (cpu.halted and state == 3 and level == 2):
    problems.append(f"bot did not finish both maps (state {state}, level {level}, halted {cpu.halted}, pc {cpu.pc:04X}, frames {len(snap)})")
for nm in ("illegal", "odd_fetch"):
    if getattr(cpu, nm):
        problems.append(f"{nm}: {getattr(cpu, nm)}")
if bytes(cpu.mem[0:0x8000]) != bytes(image[0:0x8000]):
    problems.append("ROM area (< 0x8000) was modified by the program")

# ---- per-level results (take the frame before each intermission)
res = {}
for i, s in enumerate(snap):
    if s["fontset"] == 3 and i > 0 and snap[i - 1]["fontset"] != 3 and snap[i - 1]["level"] not in res:
        p = snap[i - 1]
        res[p["level"]] = dict(frame=i, kills=p["kills"], picked=p["picked"], hp=p["hp"])
print("per level:", res)
for lv in (1, 2):
    if START_LEVEL <= lv and lv not in res:
        problems.append(f"level {lv} intermission not reached")

# ---- frame cost (gameplay frames only; first two frames after a level load re-blit everything and are reported separately)
cyc, wr, boot = [], [], []
for i in range(1, len(snap)):
    a, b = snap[i - 1], snap[i]
    c, w = b["cycles"] - a["cycles"], b["writes"] - a["writes"]
    first_after_load = i <= 2 or (a["fontset"] != b["fontset"]) or (b["level"] != a["level"]) or b["state"] != 0 or a["state"] != 0 or b["fontset"] == 3
    (boot if first_after_load else cyc).append((c, w))
if cyc:
    ac = sum(c for c, w in cyc) / len(cyc)
    aw = sum(w for c, w in cyc) / len(cyc)
    mc = max(c for c, w in cyc)
    print(f"gameplay frames: {len(cyc)}: {ac:,.0f} clock steps avg (max {mc:,}) -> {4e6 / ac:.1f} fps CPU-bound at 4 MHz (measured steps); "
          f"{aw:,.0f} port writes avg (max {max(w for c, w in cyc):,}) -> {30000 / aw:.1f} fps if the card takes 30,000 writes/s (ASSUMED)")
    print(f"slowest gameplay frame: {4e6 / mc:.1f} fps CPU-bound; level-load / text frames: {len(boot)}, max {max((c for c, w in boot), default=0):,} steps, {max((w for c, w in boot), default=0):,} writes")
else:
    ac = aw = 0
sounds = {}
for fr, v in card.tone:
    sounds[v] = sounds.get(v, 0) + 1
names = {S["SOUND_PISTOL"]: "pistol", S["SOUND_SHOTGUN"]: "shotgun", S["SOUND_SIGHT"]: "imp sight", S["SOUND_FIRE"]: "fireball",
         S["SOUND_PAIN"]: "pain", S["SOUND_DOOR"]: "door", S["SOUND_PICKUP"]: "pickup", S["SOUND_DENY"]: "locked", S["SOUND_DEATH"]: "imp death"}
print("TONE events (period: count):", {names.get(v, v): n for v, n in sorted(sounds.items())})
for v in names:
    if v not in sounds and names[v] not in ("locked",):
        problems.append(f"sound event never played: {names[v]}")
print(f"vram writes {card.vram_writes}, font writes {card.font_writes}, total port writes {card.writes}")

# ======================================================================= rendering (true pixels from the uploaded font RAM)
TINT = dev_v3.TINT
FALLBACK_FONT = {}


def class_color_table(fontset):
    tab = np.zeros((256, 3), np.uint8)
    for g in range(256):
        c = B_CLS.get(g) or A_CLS.get(fontset, {}).get(g) or ("blank" if g == 0 else "hud")
        if g <= glyphs_v3.A_N:
            c = A_CLS.get(fontset, {}).get(g, "blank")
        else:
            c = B_CLS.get(g, "blank")
        tab[g] = TINT.get(c, (220, 220, 220))
    return tab


COLTAB = {fs: class_color_table(fs) for fs in (1, 2, 3)}
cur_font = [bytes(2048)]


def font_for(i):
    j = i
    while j >= 0 and snap[j]["font"] is None:
        j -= 1
    return snap[j]["font"] if j >= 0 else bytes(2048)


def render_snap(i, scale=2):
    s = snap[i]
    font = font_for(i)
    bits = np.unpackbits(np.frombuffer(font, np.uint8).reshape(256, 8, 1), axis=2)          # (256, 8, 8)
    g = np.frombuffer(s["vram"], np.uint8).reshape(19, 64)
    px = bits[g]                                                                         # (19, 64, 8, 8)
    px = px.transpose(0, 2, 1, 3).reshape(152, 512)
    col = COLTAB.get(s["fontset"], COLTAB[1])[g]                                         # (19, 64, 3)
    col = np.repeat(np.repeat(col, 8, axis=0), 8, axis=1) if False else np.kron(col, np.ones((8, 8, 1), np.uint8)).astype(np.uint8)
    col = col.reshape(152, 512, 3) if col.shape != (152, 512, 3) else col
    img = (px[:, :, None] * col).astype(np.uint8)
    im = Image.fromarray(img, "RGB")
    return im.resize((512 * scale, 152 * scale), Image.NEAREST) if scale != 1 else im


F = dejavu("DejaVuSansMono.ttf")
f12, f15 = ImageFont.truetype(F, 12), ImageFont.truetype(F, 15)
NAMES = {JOY_FWD: "FWD", JOY_BACK: "BACK", JOY_L: "LEFT", JOY_R: "RIGHT", JOY_FIRE: "FIRE", JOY_USE: "STRAFE/USE", JOY_SW: "SWITCH"}


def keys_text(k):
    return "+".join(n for b, n in NAMES.items() if k & b) or "-"


def minimap(i, size=14):
    s = snap[i]
    im = Image.new("RGB", (16 * size + 2, 16 * size + 2), (10, 10, 14))
    g = ImageDraw.Draw(im)
    col = {0: (30, 30, 36), 1: (140, 80, 50), 2: (60, 110, 140), 3: (60, 220, 90), 4: (200, 200, 70), 5: (60, 90, 255), 6: (150, 150, 60), 7: (110, 110, 50)}
    for c in range(256):
        x, y = c & 15, c >> 4
        g.rectangle((1 + x * size, 1 + y * size, 1 + x * size + size - 2, 1 + y * size + size - 2), fill=col.get(s["map"][c], (255, 0, 255)))
    for j in range(24):
        r = s["things"][16 * j:16 * j + 16]
        if not r[0]:
            continue
        cx, cy = 1 + r[1] * size / 8, 1 + r[2] * size / 8
        c = {1: (80, 230, 80) if r[3] <= 3 else (110, 70, 50), 2: (255, 255, 255), 3: (255, 120, 20), 4: (255, 60, 60)}[r[0]]
        rad = 4 if r[0] == 1 else 2
        g.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=c)
    px, py = s["pos"][0] + s["pos"][1] / 256, s["pos"][2] + s["pos"][3] / 256
    cx, cy = 1 + px * size, 1 + py * size
    a = s["ang"] * 2 * math.pi / 64
    g.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(255, 230, 80))
    g.line((cx, cy, cx + 14 * math.cos(a), cy + 14 * math.sin(a)), fill=(255, 230, 80), width=2)
    return im


def full_frame(i, title=""):
    s = snap[i]
    W, H = 1024 + 250, 372
    im = Image.new("RGB", (W, H), (6, 6, 8))
    im.paste(render_snap(i), (8, 30))
    im.paste(minimap(i), (1024 + 18, 30))
    g = ImageDraw.Draw(im)
    g.text((8, 6), f"DOOM8 v3 on Isaac Newtoast (emulator, bot)  E1M{s['level']}  frame {i}/{len(snap) - 1}  {title}", font=f12, fill=(170, 170, 180))
    g.text((8, 342), f"input: {keys_text(s.get('input_out', 0))}", font=f15, fill=(235, 235, 235))
    g.text((300, 346), f"HP {s['hp']}  AMMO {s['ammo']}  SHELLS {s['shells']}  KILLS {s['kills']}  ITEMS {s['picked']}", font=f12, fill=(170, 170, 180))
    g.text((1024 + 18, 256), "minimap (from RAM, debug)\nyellow = player, green = imp\nwhite = item, orange = fireball", font=f12, fill=(150, 150, 160))
    return im


def thing_list(s):
    out = []
    for j in range(24):
        r = s["things"][16 * j:16 * j + 16]
        if r[0]:
            out.append(dict(id=j, k=r[0], x=r[1], y=r[2], st=r[3], dep=r[8], sx=r[9], tm=r[4]))
    return out


def pick_frames():
    picks = [(min(2, len(snap) - 1), "start of E1M1")]
    n = len(snap)
    def first(pred, lo=1):
        for i in range(lo, n):
            try:
                if pred(snap[i], i):
                    return i
            except Exception:
                pass
        return None
    p = first(lambda s, i: s["fontset"] == 1 and s["state"] == 0 and i > 25 and not any(t["k"] in (1, 3) and t["sx"] != 0xFF for t in thing_list(s))
              and len(set(s["vram"][r * 64 + 20] for r in range(16))) > 1 and snap[i]["pos"] != snap[i - 5]["pos"])
    if p:
        picks.append((p, "textured corridor / walls"))
    best = None
    for i in range(1, n):
        s = snap[i]
        for t in thing_list(s):
            if t["k"] == 1 and t["st"] in (1, 2) and t["sx"] != 0xFF and 6 < t["dep"] < 40 and 24 <= t["sx"] <= 40 + 24 and s["state"] == 0:
                if best is None or t["dep"] < best[0]:
                    best = (t["dep"], i)
    if best:
        picks.append((best[1], "imp close-up"))
    p = first(lambda s, i: s["weap"] == 1 and s["wt"] == 1)
    if p:
        picks.append((p, "shotgun flash"))
    p = first(lambda s, i: any(t["k"] == 3 and t["sx"] != 0xFF and t["dep"] < 44 and 40 < t["sx"] < 90 for t in thing_list(s)))
    if p:
        picks.append((p, "fireball incoming"))
    p = first(lambda s, i: s["picked"] > snap[i - 1]["picked"])
    if p:
        picks.append((min(p + 1, n - 1), "item picked up"))
    p = first(lambda s, i: any(v in (6, 7) for v in s["map"]) and s["state"] == 0)
    if p:
        picks.append((p, "door opening"))
    p = first(lambda s, i: s["fontset"] == 3 and i > 3 and s["state"] in (1, 0) and any(s["vram"][3 * 64:4 * 64]))
    if p:
        picks.append((min(p + 3, n - 1), "intermission"))
    return picks


picks = pick_frames()
imgs = [full_frame(i, t) for i, t in picks]
cols = 2
rows = (len(imgs) + cols - 1) // cols
sheet = Image.new("RGB", (imgs[0].width * cols, imgs[0].height * rows), (0, 0, 0))
for k, im in enumerate(imgs):
    sheet.paste(im, ((k % cols) * im.width, (k // cols) * im.height))
(ROOT / "build").mkdir(exist_ok=True)
sheet.save(ROOT / "build" / "doom8v3_screens.png")
print("contact sheet:", ROOT / "build" / "doom8v3_screens.png", [(i, t) for i, t in picks])
wanted = ["start", "textured", "imp close-up", "shotgun flash", "fireball", "item picked", "door opening", "intermission"]
for w in wanted:
    if not any(w in t for i, t in picks):
        problems.append(f"contact sheet is missing: {w}")

# ---- picture sanity: frames must not be garbage
def sanity(i):
    a = np.array(render_snap(i, 1))
    lit = (a.sum(axis=2) > 0).mean()
    return lit, len(np.unique(a.reshape(-1, 3), axis=0))
for i, t in picks:
    lit, ncol = sanity(i)
    ok = (0.03 < lit < 0.8 and ncol >= 3) if snap[i]['fontset'] != 3 else (0.002 < lit < 0.3 and ncol >= 2)
    print(f"  frame {i:4d} {t:28s} lit pixels {lit * 100:5.1f}%  colours {ncol}  {'ok' if ok else 'SUSPICIOUS'}")
    if not ok:
        problems.append(f"frame {i} ({t}) looks like garbage (lit {lit:.2f}, colours {ncol})")

# ---- video
if WANT_VIDEO:
    out = ROOT / "build" / "doom8v3_play.mp4"
    W, H = 1274, 372
    W, H = W + (W % 2), H + (H % 2)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-framerate", "8", "-i", "-",
                           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    n = 0
    for i in range(len(snap)):
        im = full_frame(i)
        if im.size != (W, H):
            c = Image.new("RGB", (W, H), (6, 6, 8))
            c.paste(im, (0, 0))
            im = c
        buf = im.tobytes()
        for _ in range(16 if i in (0, len(snap) - 1) else 1):
            ff.stdin.write(buf)
            n += 1
    ff.stdin.close()
    ff.wait()
    print(f"video: {out}  {n} frames at 8 fps = {n / 8:.1f} s")

# ======================================================================= microcode lockstep
if "--no-lockstep" not in ARGV:
    import microcode as mc
    err = mc.lockstep(bytes(image), 60000)
    print("microcode lockstep, first 60,000 instructions (boot + font upload):", err or "OK")
    if err:
        problems.append(err)
    for tag, st in saved.items():
        def setup(c, st=st):
            c.mem[:] = st["mem"]
            c.A, c.pc, c.SP, c.Z, c.C, c.N, c.I = st["A"], st["pc"], st["SP"], st["Z"], st["C"], st["N"], st["I"]
            c.R[:] = st["R"]
        e2 = mc.lockstep(bytes(st["mem"]), 60000, setup=setup)
        print(f"microcode lockstep, 60,000 instructions from a mid-game snapshot ({tag}, frame {st['frame']}):", e2 or "OK")
        if e2:
            problems.append(f"lockstep {tag}: {e2}")
print("PROBLEMS:", len(problems))
for p in problems:
    print("  -", p)
sys.exit(len(problems))
