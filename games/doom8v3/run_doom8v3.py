"""Run DOOM8 v3 on the Isaac Newtoast emulator against the exhibition-1 hardware contract (DL-029): the 32 KB program
ROM image from build_v3.py, RAM with random contents at power-on, the port model of dev_v3.py (video card with its
blanking-only write timing, STATUS, both joystick panels, TONE), a bot that plays both maps through the two panels,
pictures of what the card shows, checks. Exit code = number of problems.

Checks: the bot finishes both maps; no contract violation (dev_v3.Card: a port write while BUSY, VCTRL reserved bits,
ports with no device, anything shown that was never written: checked every frame); every sound event plays; the ray
caster matches the Python reference (gen_v3.refcast) in all 20 columns every 10th gameplay frame; ROM never written;
the first frames are the same with other RAM and card contents at power-on (no read of uninitialised memory);
microcode lockstep from RESET and from snapshots taken during play.
Outputs: build/doom8v3_screens.png, with --video build/doom8v3_play.mp4.
Options: --video, --max-frames N, --start-level 2 (development only), --no-lockstep, --no-rerun, --esp32 (TXBUSY
from an ESP32 that acks after 10-60 steps).
"""
import hashlib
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
import dev_v3  # noqa: E402
import build_v3  # noqa: E402
from tools.fontpath import dejavu  # noqa: E402

ARGV = sys.argv[1:]
opt = lambda n, default=None: (ARGV[ARGV.index(n) + 1] if n in ARGV and ARGV.index(n) + 1 < len(ARGV) else default)
MAX_FRAMES = int(opt("--max-frames", 4000))
START_LEVEL = int(opt("--start-level", 1))
WANT_VIDEO = "--video" in ARGV
ESP32 = "--esp32" in ARGV
RERUN_FRAMES = 150

problems = []
try:
    rom, lab, S = build_v3.build(START_LEVEL)
except build_v3.BuildError as e:
    print("PROBLEMS: 1\n  -", e)
    sys.exit(1)
print(f"assembled: code+tables end {lab['rom_end']:#06x} (ROM limit 0x8000), call page 0x8000-{lab['cp_end'] - 1:#06x} "
      f"(ROM copy at {lab['CP_IMG']:#06x})")

THG, MAPR, IDB = 0x8400, 0x8300, 0x82A0
COLE, COLO, DEPTH = 0x8200, 0x8240, 0x8280
VIEWW = S["VIEWW"]
CENTRE = VIEWW / 2 - 0.5                       # between columns 19 and 20
SX0 = VIEWW // 2 + 32                          # thing screen x + 32 at the centre
K = dev_v3
JOY_FWD, JOY_BACK, JOY_L, JOY_R, JOY_FIRE, JOY_USE, JOY_SW = (K.KEY_FWD, K.KEY_BACK, K.KEY_L, K.KEY_R, K.KEY_FIRE,
                                                              K.KEY_USE, K.KEY_SW)


def power_on(seed):
    """CPU with the ROM image at 0x0000-0x7FFF and random RAM (reset state: PC 0)."""
    c = d.CPU()
    c.mem[:0x8000] = rom
    r = random.Random(seed)
    c.mem[0x8000:] = bytes(r.randrange(256) for _ in range(0x8000))
    return c


# ======================================================================= bot
def a_to(dx, dy):
    return int(round(math.atan2(dy, dx) / (2 * math.pi) * 64)) & 63


def angerr(want, have):
    return ((want - have + 32) & 63) - 32


class Bot:
    """Plays from the game's RAM state; returns the game's input bits (dev_v3.panels() makes the button presses)."""
    def __init__(self, cpu):
        self.cpu = cpu
        self.stuck_ref = (0.0, 0.0)
        self.stuck_n = 0
        self.jig = 0
        self.use_toggle = 0
        self.sw_toggle = 0

    def io(self, n):
        return self.cpu.mem[0xFF00 + S[n]]

    def things(self):
        out = []
        for i in range(24):
            r = self.cpu.mem[THG + 16 * i:THG + 16 * i + 16]
            if r[0]:
                out.append(dict(id=i, k=r[0], x=r[1], y=r[2], st=r[3], tm=r[4], hp=r[5], vy=r[6], aux=r[7], dep=r[8],
                                sx=r[9]))
        return out

    def pos(self):
        io = self.io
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
        io, cpu = self.io, self.cpu
        st = io("STATE")
        if io("FONTSET") == 3 or st != 0:
            return JOY_FIRE if (self.use_toggle ^ 1) else 0
        mp = bytes(cpu.mem[MAPR:MAPR + 256])
        keys = io("KEYS")
        th = self.things()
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
            if t["k"] == 3 and t["sx"] != 0xFF and t["dep"] <= 56 and abs(t["sx"] - SX0) <= 6:
                key |= JOY_USE | (JOY_L if t["sx"] >= SX0 else JOY_R)
                break
        dodge = bool(key & JOY_USE)
        # ---- combat: imps drawn in the id buffer
        idb = cpu.mem[IDB:IDB + VIEWW]
        imps = {t["id"]: t for t in th if t["k"] == 1 and t["st"] in (1, 2, 3)}
        cols = {}
        for c in range(VIEWW):
            if idb[c] in imps:
                cols.setdefault(idb[c], []).append(c)
        if cols:
            tid = min(cols, key=lambda i: imps[i]["dep"])
            cs = cols[tid]
            c0 = min(cs, key=lambda c: abs(c - CENTRE))
            if CENTRE - 0.5 <= c0 <= CENTRE + 0.5:
                if wt == 0:
                    key |= JOY_FIRE
            elif not dodge:
                key |= JOY_L if c0 < CENTRE else JOY_R
            if imps[tid]["dep"] > 56 and not dodge and abs(c0 - CENTRE) <= 2.5:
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
            self.jig += 1
            return key | JOY_L | (JOY_FWD if (self.jig // 8) % 2 else 0)
        tgt = path[0] if len(path) == 1 else path[1]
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


# ======================================================================= run
class Play:
    """One power-on: CPU, card, bot. snaps[i] = state at the i-th JOY read (start of a frame's logic)."""
    def __init__(self, seed, max_frames, record):
        self.cpu = cpu = power_on(seed)
        self.init_mem = bytes(cpu.mem)
        self.card = dev_v3.Card(joy_cb=self.joy, clock=lambda: cpu.cycles, seed=seed + 100, esp32=ESP32)
        cpu.port_read, cpu.port_write = self.card.rd, self.port_write
        self.bot = Bot(cpu)
        self.max_frames = max_frames
        self.record = record
        self.snaps = []
        self.trace = hashlib.sha256()
        self.frame_hashes = []
        self.saved = {}
        self.vstore = {}              # card.version -> (palette 4 KB, font 32 KB)
        self.dda_checked = self.dda_bad = 0
        self.dda_msgs = []
        self.shown_msgs = []

    def io(self, n):
        return self.cpu.mem[0xFF00 + S[n]]

    def port_write(self, k, v):
        self.trace.update(bytes((k, v)))
        self.card.wr(k, v)

    def joy(self, frame):
        self.frame_hashes.append(self.trace.hexdigest()[:16])
        if self.record:
            self.snapshot()
        if len(self.snaps) >= self.max_frames or frame > self.max_frames:
            return 0
        k = self.bot.decide()
        if self.record:
            self.snaps[-1]["input_out"] = k
        return k

    def snapshot(self):
        io, card, cpu = self.io, self.card, self.cpu
        if card.vctrl & 1:
            for m in card.unwritten_shown():
                if len(self.shown_msgs) < 10:
                    self.shown_msgs.append(f"frame {len(self.snaps)}: {m}")
        if card.version not in self.vstore:
            self.vstore[card.version] = (bytes(card.vmem[0x2000:0x3000]), bytes(card.vmem[0x8000:]))
        s = dict(low=bytes(card.vmem[0:0x1004]), ver=card.version, vctrl=card.vctrl, fontset=io("FONTSET"),
                 pos=(io("PXH"), io("PXL"), io("PYH"), io("PYL")), ang=io("ANG"), hp=io("HP"), ammo=io("AMMO"),
                 shells=io("SHELLS"), weap=io("WEAP"), wt=io("WEAPT"), state=io("STATE"), level=io("LEVEL"),
                 kills=io("KILLS"), picked=io("PICKED"), keys=io("KEYS"), things=bytes(cpu.mem[THG:THG + 384]),
                 map=bytes(cpu.mem[MAPR:MAPR + 256]), cycles=cpu.cycles, writes=card.writes,
                 vdata=card.vdata_writes, vregs=card.vreg_writes, tone=len(card.tone), input_out=0)
        self.snaps.append(s)
        n = len(self.snaps)
        if s["state"] == 0 and s["fontset"] in (1, 2) and n > 2 and n % 10 == 0:
            self.dda_check(s)

    def dda_check(self, s):
        """COLE / COLO / DEPTH from the last render vs gen_v3.refcast at the same position and map."""
        cpu = self.cpu
        px, py = (s["pos"][0] << 8) | s["pos"][1], (s["pos"][2] << 8) | s["pos"][3]
        cells = list(s["map"])
        for c in range(gen_v3.NCOL):
            hh, ga, gb, tt, *_ = gen_v3.refcast(px, py, s["ang"], cells, s["level"], c)
            got = (cpu.mem[COLE + 2 * c], cpu.mem[COLE + 2 * c + 1], cpu.mem[COLO + 2 * c], cpu.mem[COLO + 2 * c + 1],
                   cpu.mem[DEPTH + c])
            self.dda_checked += 1
            if got != (hh, ga, hh, gb, tt):
                self.dda_bad += 1
                if len(self.dda_msgs) < 5:
                    self.dda_msgs.append(f"frame {len(self.snaps)} column {c}: asm {got} ref {(hh, ga, hh, gb, tt)}")

    def save_state(self, tag):
        c = self.cpu
        self.saved[tag] = dict(mem=bytes(c.mem), A=c.A, R=list(c.R), pc=c.pc, SP=c.SP, Z=c.Z, C=c.C, N=c.N, I=c.I,
                               frame=len(self.snaps))

    def run(self):
        cpu = self.cpu
        while not cpu.halted and len(self.snaps) < self.max_frames and self.card.frame <= self.max_frames:
            cpu.step()
            if not self.record:
                continue
            n_ = len(self.snaps)
            if n_ == 40 and "early play" not in self.saved:
                self.save_state("early play")
            elif n_ > 40 and "fireball" not in self.saved and n_ % 2 == 0 and \
                    any(cpu.mem[THG + 16 * j] == 3 for j in range(24)):
                self.save_state("fireball in flight")
            elif n_ > 40 and "intermission" not in self.saved and self.io("FONTSET") == 3 and self.io("STATE") == 1:
                self.save_state("intermission")
        return self


t0 = time.time()
P = Play(seed=29, max_frames=MAX_FRAMES, record=True).run()
cpu, card, snap = P.cpu, P.card, P.snaps
wall = time.time() - t0
P.snapshot()
io = P.io
state, level, hp = io("STATE"), io("LEVEL"), io("HP")
print(f"run: halted={cpu.halted} state={state} level={level} HP={hp} frames={len(snap) - 1} wall {wall:.0f}s")
if not (cpu.halted and state == 3 and level == 2):
    problems.append(f"bot did not finish both maps (state {state}, level {level}, halted {cpu.halted}, pc {cpu.pc:04X}, "
                    f"frames {len(snap)})")
for nm in ("illegal", "odd_fetch"):
    if getattr(cpu, nm):
        problems.append(f"{nm}: {getattr(cpu, nm)}")
if bytes(cpu.mem[0:0x8000]) != rom:
    problems.append("ROM area (< 0x8000) was written by the program")
print(f"contract (dev_v3): {len(card.violations)} violations; port reads {dict(sorted((hex(k), n) for k, n in card.reads.items()))}")
for v in card.violations[:10]:
    problems.append(f"contract: {v}")
for m in P.shown_msgs:
    problems.append(f"shown but never written: {m}")
print(f"ray caster vs gen_v3.refcast: {P.dda_checked} columns checked, {P.dda_bad} differ")
if not P.dda_checked or P.dda_bad:
    problems.append(f"ray caster: {P.dda_bad} of {P.dda_checked} columns differ {P.dda_msgs}")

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

# ---- frame cost (gameplay frames; the first frames after a level load re-blit everything and are reported apart)
cyc, boot = [], []
for i in range(1, len(snap)):
    a, b = snap[i - 1], snap[i]
    c, w, vd, vr = b["cycles"] - a["cycles"], b["writes"] - a["writes"], b["vdata"] - a["vdata"], b["vregs"] - a["vregs"]
    first_after_load = i <= 2 or (a["fontset"] != b["fontset"]) or (b["level"] != a["level"]) or b["state"] != 0 or \
        a["state"] != 0 or b["fontset"] == 3
    (boot if first_after_load else cyc).append((c, w, vd, vr))
if cyc:
    n = len(cyc)
    ac, aw = sum(x[0] for x in cyc) / n, sum(x[1] for x in cyc) / n
    avd, avr = sum(x[2] for x in cyc) / n, sum(x[3] for x in cyc) / n
    mc = max(x[0] for x in cyc)
    print(f"gameplay frames: {n}: {ac:,.0f} clock steps avg (max {mc:,}) -> {4e6 / ac:.1f} fps at 4 MHz, slowest "
          f"{4e6 / mc:.1f} fps (CPU and the card's write timing in dev_v3 together); port writes {aw:,.0f} avg "
          f"({avd:,.0f} VDATA, {avr:,.0f} VADDR, max {max(x[1] for x in cyc):,})")
    print(f"level-load / text frames: {len(boot)}, max {max((x[0] for x in boot), default=0):,} steps, "
          f"{max((x[1] for x in boot), default=0):,} writes")
sounds = {}
for fr, v in card.heard:                # frames in which the game switched the tone on (SOUND b1, DL-032)
    sounds[v] = sounds.get(v, 0) + 1
names = {S["SOUND_PISTOL"]: "pistol", S["SOUND_SHOTGUN"]: "shotgun", S["SOUND_SIGHT"]: "imp sight",
         S["SOUND_FIRE"]: "fireball", S["SOUND_PAIN"]: "pain", S["SOUND_DOOR"]: "door", S["SOUND_PICKUP"]: "pickup",
         S["SOUND_DENY"]: "locked", S["SOUND_DEATH"]: "imp death"}
print("sounds heard (tone on, N: count):", {names.get(v, v): n for v, n in sorted(sounds.items())})
print(f"frames with the tone on: {card.tone_on_frames} (one per sound event; no idle tone, DL-032)")
if card.tone_on_frames > len(card.heard):
    problems.append(f"tone on in {card.tone_on_frames} frames but only {len(card.heard)} sound events")
for v in names:
    if v not in sounds and names[v] not in ("locked",):
        problems.append(f"sound event never played: {names[v]}")
unknown = [v for v in sounds if v not in names]
if unknown:
    problems.append(f"TONE values that are no sound event: {unknown}")
print(f"VDATA writes {card.vdata_writes} (characters / attributes {card.vram_writes}, font {card.font_writes}), "
      f"VADDR / VCTRL writes {card.vreg_writes}, all port writes {card.writes}")

# ---- the same start with other RAM / VRAM contents at power-on
if "--no-rerun" not in ARGV:
    Q = Play(seed=7, max_frames=RERUN_FRAMES, record=False).run()
    k = min(len(Q.frame_hashes), RERUN_FRAMES)
    same = Q.frame_hashes[:k] == P.frame_hashes[:k]
    print(f"other RAM / VRAM at power-on: first {k} frames' port writes {'identical' if same else 'DIFFER'}")
    if not same or k < RERUN_FRAMES:
        i = next((j for j in range(k) if Q.frame_hashes[j] != P.frame_hashes[j]), k)
        problems.append(f"port writes depend on the RAM contents at power-on (first difference in frame {i})")

# ======================================================================= pictures (what the card shows)
F = dejavu("DejaVuSansMono.ttf")
f12, f15 = ImageFont.truetype(F, 12), ImageFont.truetype(F, 15)
NAMES = {JOY_FWD: "FWD", JOY_BACK: "BACK", JOY_L: "LEFT", JOY_R: "RIGHT", JOY_FIRE: "FIRE", JOY_USE: "STRAFE/USE",
         JOY_SW: "SWITCH"}
SCALE = 2


def vmem_of(s):
    pal, font = P.vstore[s["ver"]]
    vm = bytearray(0x10000)
    vm[0:0x1004] = s["low"]
    vm[0x2000:0x3000] = pal
    vm[0x8000:] = font
    return vm


def picture(i):
    s = snap[i]
    return card.picture(vmem_of(s), s["vctrl"])


def keys_text(k):
    return "+".join(n for b, n in NAMES.items() if k & b) or "-"


def panels_text(k):
    j1, j2 = dev_v3.panels(k)
    b = ("U", "D", "L", "R", "F")
    return " ".join(f"P{p}:" + ("".join(b[x] for x in range(5) if not (j >> x) & 1) or "-") for p, j in ((1, j1), (2, j2)))


def minimap(i, size=14):
    s = snap[i]
    im = Image.new("RGB", (16 * size + 2, 16 * size + 2), (10, 10, 14))
    g = ImageDraw.Draw(im)
    col = {0: (30, 30, 36), 1: (140, 80, 50), 2: (60, 110, 140), 3: (60, 220, 90), 4: (200, 200, 70), 5: (60, 90, 255),
           6: (150, 150, 60), 7: (110, 110, 50)}
    for c in range(256):
        x, y = c & 15, c >> 4
        g.rectangle((1 + x * size, 1 + y * size, 1 + x * size + size - 2, 1 + y * size + size - 2),
                    fill=col.get(s["map"][c], (255, 0, 255)))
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


PW, PH = dev_v3.COLS * 8 * SCALE, dev_v3.ROWS * 8 * SCALE


def full_frame(i, title=""):
    s = snap[i]
    W, H = PW + 260, PH + 70
    im = Image.new("RGB", (W, H), (6, 6, 8))
    im.paste(Image.fromarray(picture(i), "RGB").resize((PW, PH), Image.NEAREST), (8, 30))
    im.paste(minimap(i), (PW + 26, 30))
    g = ImageDraw.Draw(im)
    g.text((8, 6), f"DOOM8 v3, video card contract 40x30 (emulator, bot)  E1M{s['level']}  frame {i}/{len(snap) - 1}  {title}",
           font=f12, fill=(170, 170, 180))
    k = s.get("input_out", 0)
    g.text((8, PH + 38), f"input: {keys_text(k)}   panels: {panels_text(k)}", font=f15, fill=(235, 235, 235))
    g.text((PW + 26, 270), "minimap (from RAM, debug)\nyellow = player\ngreen = imp\nwhite = item\norange = fireball",
           font=f12, fill=(150, 150, 160))
    return im


def thing_list(s):
    out = []
    for j in range(24):
        r = s["things"][16 * j:16 * j + 16]
        if r[0]:
            out.append(dict(id=j, k=r[0], x=r[1], y=r[2], st=r[3], dep=r[8], sx=r[9], tm=r[4]))
    return out


def chars(s):
    return np.frombuffer(s["low"][:0x800], np.uint8).reshape(32, 64)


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
    p = first(lambda s, i: s["fontset"] == 1 and s["state"] == 0 and i > 25 and
              not any(t["k"] in (1, 3) and t["sx"] != 0xFF for t in thing_list(s)) and
              len(set(chars(s)[0:16, 12])) > 1 and snap[i]["pos"] != snap[i - 5]["pos"])
    if p:
        picks.append((p, "textured corridor / walls"))
    best = None
    for i in range(1, n):
        s = snap[i]
        for t in thing_list(s):
            if t["k"] == 1 and t["st"] in (1, 2) and t["sx"] != 0xFF and 6 < t["dep"] < 40 and \
                    SX0 - 12 <= t["sx"] <= SX0 + 12 and s["state"] == 0:
                if best is None or t["dep"] < best[0]:
                    best = (t["dep"], i)
    if best:
        picks.append((best[1], "imp close-up"))
    p = first(lambda s, i: s["weap"] == 1 and s["wt"] == 1)
    if p:
        picks.append((p, "shotgun flash"))
    p = first(lambda s, i: any(t["k"] == 3 and t["sx"] != 0xFF and t["dep"] < 44 and SX0 - 15 < t["sx"] < SX0 + 15
                               for t in thing_list(s)))
    if p:
        picks.append((p, "fireball incoming"))
    p = first(lambda s, i: s["picked"] > snap[i - 1]["picked"])
    if p:
        picks.append((min(p + 1, n - 1), "item picked up"))
    p = first(lambda s, i: any(v in (6, 7) for v in s["map"]) and s["state"] == 0)
    if p:
        picks.append((p, "door opening"))
    p = first(lambda s, i: s["fontset"] == 3 and i > 3 and s["state"] in (1, 0) and chars(s)[3].any())
    if p:
        while p + 1 < n and snap[p + 1]["fontset"] == 3:     # the last frame of the text screen (it ends on fire)
            p += 1
        picks.append((p, "intermission"))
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
for w in ["start", "textured", "imp close-up", "shotgun flash", "fireball", "item picked", "door opening", "intermission"]:
    if not any(w in t for i, t in picks):
        problems.append(f"contact sheet is missing: {w}")


def sanity(i):
    """Lit pixels and colours of the 40 x 19 game area (screen rows 5-23)."""
    a = picture(i)[5 * 8:24 * 8]
    lit = (a.sum(axis=2) > 0).mean()
    return lit, len(np.unique(a.reshape(-1, 3), axis=0))


for i, t in picks:
    lit, ncol = sanity(i)
    ok = (0.03 < lit < 0.8 and ncol >= 3) if snap[i]["fontset"] != 3 else (0.002 < lit < 0.3 and ncol >= 2)
    print(f"  frame {i:4d} {t:28s} lit pixels {lit * 100:5.1f}%  colours {ncol}  {'ok' if ok else 'SUSPICIOUS'}")
    if not ok:
        problems.append(f"frame {i} ({t}) looks like garbage (lit {lit:.2f}, colours {ncol})")
    blank = picture(i)
    if blank[:5 * 8].any() or blank[24 * 8:].any():
        problems.append(f"frame {i} ({t}): something is shown outside screen rows 5-23")

# ---- video
if WANT_VIDEO:
    out = ROOT / "build" / "doom8v3_play.mp4"
    im0 = full_frame(0)
    W, H = im0.width + im0.width % 2, im0.height + im0.height % 2
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-framerate", "8", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags",
                           "+faststart", str(out)], stdin=subprocess.PIPE)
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
    err = mc.lockstep(P.init_mem, 60000)
    print("microcode lockstep, first 60,000 instructions from RESET (boot, call page copy, video set-up, fonts):",
          err or "OK")
    if err:
        problems.append(err)
    for tag, st in P.saved.items():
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
