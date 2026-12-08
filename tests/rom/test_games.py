#!/usr/bin/env python3
"""System ROM games check without hardware (DL-037): snake (G 1000) and falling blocks (G 1008).

Builds build/rom/system_rom.bin from rom/system.asm (which includes games/), boots it on the emulator
(isaac_newtoast.CPU) against the port model of games/doom8v3/dev_v3.py (video card with its blanking-only write
timing and VBLANK, SOUND / TONE rules, display-enable rule), extended by the keyboard row 7 (Esc), both joystick
panels and the ESP32 receive path, and starts the games the way a person does: "G 1000" / "G 1008" sent to the
monitor. Bots play through the panels:
  snake:  attract mode (the snake steers itself, silent), fire starts a game, a bot steers to each ball by a
          breadth-first search until it has eaten SNAKE_BALLS balls, then runs into the wall: GAME OVER, best
          score, attract mode again; Esc returns to the monitor (prompt, font restored, sound off).
  blocks: attract mode (bk_ai places the pieces, silent), fire starts a game, a bot places pieces with a
          height / holes / bumpiness rule until BLOCKS_PIECES pieces are down, then only holds down: GAME OVER,
          attract mode again; Esc returns to the monitor.
Checks: every frame (when the game waits for the next blanking) the screen against the game state in RAM:
snake wall, body ring, head and ball cells, characters and attributes; blocks well, board, falling piece, next
piece, score / rows / level digits. At every lock the board against a Python model (piece table from the ROM,
full rows removed) and score, rows and level against the rules; the piece table's rotations are rotations; no
port-contract violation; no tone in the attract modes, a tone with TONE written first in play; no store to the
ROM, no pointer access to 0xFF00-0xFF1F, no odd fetch, no undefined encoding. Two mutated sources must fail.
Microcode lockstep from snapshots taken during both games. Pictures in tests/results/rom_games_*.png.
The wait loop at the top of g_frame is skipped in whole iterations (same reads, same result) to save time; one
run checks that skipping changes nothing.

    python3 tests/rom/test_games.py [--quick]      (--quick: no microcode lockstep, no mutations)
"""
import random
import tempfile
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "rom"))
sys.path.insert(0, str(ROOT / "games" / "doom8v3"))
import isaac_newtoast as d  # noqa: E402
import build as rom_build  # noqa: E402
import gen_font  # noqa: E402
import dev_v3  # noqa: E402

FRAME = dev_v3.LINE * dev_v3.LINES          # 67,200 steps
VB_START = dev_v3.VIS_LINES * dev_v3.LINE   # VBLANK starts at line 480 of a frame
SNAKE_BALLS = 8
BLOCKS_PIECES = 30
failures = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        failures.append(what)
    return ok


class Machine(dev_v3.Card):
    """dev_v3.Card (video, STATUS, SOUND / TONE, violations) with the panels, KROW / KCOL and DDATA."""

    def __init__(self, cpu, seed):
        self.cpu = cpu
        super().__init__(clock=lambda: cpu.cycles, seed=seed)
        self.p1 = self.p2 = 0xFF
        self.krow = 0xFF
        self.esc = False
        self.rx = []
        self.sound_log = []                          # (step, value) of every SOUND write
        cpu.port_read = self.rd
        cpu.port_write = self.wr

    @property
    def frame(self):
        return self.clock() // FRAME

    @frame.setter
    def frame(self, v):
        pass

    def rd(self, k):
        if k == 0x0A:
            return self.p1
        if k == 0x0D:
            return self.p2
        if k == 0x09:
            return 0xF7 if self.esc and not self.krow & 0x80 else 0xFF
        if k == 0x06:
            if not self.rx:
                self._bad("DDATA read without RXRDY")
                return 0xFF
            return self.rx.pop(0)
        if k == 0x07:
            return super().rd(k) | (2 if self.rx else 0)
        return super().rd(k)

    def wr(self, k, v):
        if k == 0x08:
            self.krow = v
        if k == 0x0B:
            self.sound_log.append((self.clock(), v))
        super().wr(k, v)


class Run:
    def __init__(self, img, labels, seed, skip=True, cpu=None):
        self.cpu = cpu or d.CPU()
        self.cpu.mem[:0x8000] = img
        rng = random.Random(seed + 1)
        self.cpu.mem[0x8000:] = bytes(rng.randrange(256) for _ in range(0x8000))
        self.m = Machine(self.cpu, seed)
        self.L = labels
        self.skip = skip
        self.w1, self.w2 = labels["g_frame"], labels["g_frame.w2"]
        self.next_vb = VB_START
        self.bot = None                 # called at the start of every VBLANK
        self.at_w2 = None               # called once per frame when the game waits for the next VBLANK
        self.hooks = {}                 # pc -> function, called at that instruction
        self.want_w2 = False
        self.frames = 0
        self.late = 0                   # frames in which the game was still busy at the next blanking
        self.work = 0                   # most steps from a blanking start to the game's next frame wait
        self.vb_at = 0

    def step(self):
        cpu, m = self.cpu, self.m
        if cpu.halted:
            raise RuntimeError(f"halted at {cpu.pc:04X}")
        if cpu.cycles >= self.next_vb:
            if self.want_w2:
                self.late += 1          # the game did not reach the frame wait before this blanking
            self.vb_at = self.next_vb
            self.next_vb += FRAME
            self.frames += 1
            self.want_w2 = True
            if self.bot:
                self.bot(self)
        pc = cpu.pc
        if pc == self.w2 and self.want_w2:
            self.want_w2 = False
            self.work = max(self.work, cpu.cycles - self.vb_at)
            if self.at_w2:
                self.at_w2(self)
        if pc in self.hooks:
            self.hooks[pc](self)
        if self.skip and pc in (self.w1, self.w2):
            t = cpu.cycles
            if pc == self.w1:
                t_c = (t // FRAME + 1) * FRAME if m.vblank(t) else t
            else:
                t_c = (t // FRAME) * FRAME + VB_START if not m.vblank(t) else t
            n = (t_c - t) // 8 - 2      # LD [IO:7] 3 + AND #4 3 + BNE 2 steps per pass (checked in main)
            if n > 0:
                cpu.cycles += 8 * n
        cpu.step()

    def run_frames(self, n, stop=None):
        """Run n frames; stop(self) is asked once per frame. True if it said so."""
        end, seen = self.frames + n, self.frames
        while self.frames < end:
            self.step()
            if stop and self.frames != seen:
                seen = self.frames
                if stop(self):
                    return True
        return False

    def run_to(self, label, limit):
        target, end = self.L[label], self.cpu.cycles + limit
        while self.cpu.cycles < end:
            self.step()
            if self.cpu.pc == target:
                return True
        return False

    def send(self, s):
        self.m.rx += list(s.encode("ascii"))

    # ---- views
    def cell(self, r, c):
        a = r * 64 + c
        return self.m.vmem[a], self.m.vmem[0x800 + a]

    def text(self, r, c, n):
        return "".join(chr(self.m.vmem[r * 64 + c + i]) for i in range(n))

    def attr_row(self, r, c, n):
        return [self.m.vmem[0x800 + r * 64 + c + i] for i in range(n)]

    def fast(self, k, n=1):
        return self.cpu.mem[0xFF00 + k] if n == 1 else bytes(self.cpu.mem[0xFF00 + k:0xFF00 + k + n])

    def digits(self, k, n):
        return int("".join(str(x) for x in self.fast(k, n)))


def joy(*bits):
    v = 0xFF
    for b in bits:
        v &= ~b
    return v


UP, DOWN, LEFT, RIGHT, FIRE = 1, 2, 4, 8, 16


def save_picture(m, path):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(m.picture()).resize((640, 480), Image.NEAREST).save(path)


def no_cpu_faults(r, name):
    c = r.cpu
    check(c.rom_write is None and c.port_range_ptr is None and c.odd_fetch is None and c.undefined is None
          and c.illegal is None,
          f"{name}: no store to the ROM, no pointer access to 0xFF00-0xFF1F, no odd fetch, no undefined or unused "
          f"encoding ({c.rom_write}, {c.port_range_ptr}, {c.odd_fetch}, {c.undefined}, {c.illegal})")


def monitor_back(r, name, font):
    """After Esc: the monitor's prompt on a cleared screen, font page 0 as the boot loads it, sound off."""
    r.m.esc = True
    r.run_frames(3)
    r.m.esc = False
    ok = r.run_to("getc", 3_000_000)
    v = r.m.vmem
    check(ok and r.text(0, 0, 1) == "*" and bytes(v[0x8000:0x8800]) == font and r.m.sound == 0
          and all(v[a] == 0x20 for a in range(64, 0x800)) and r.m.vctrl == 1,
          f"{name}: Esc returns to the monitor: prompt, empty screen, font page 0 restored (glyphs 1 and 2), "
          "SOUND = 0, display on")


# ===================================================================================================== snake
class Snake:
    def __init__(self, r, S):
        self.r, self.S = r, S
        self.problems = []
        self.checks = 0
        self.eaten = 0
        self.crash = False

    def grid(self, row, col):
        return self.r.cpu.mem[self.S["SN_GRID"] + row * 64 + col]

    def body(self):
        r, S = self.r, self.S
        t, h = r.fast(S["SN_T"]), r.fast(S["SN_H"])
        n = (h - t) % 256 + 1
        return [(r.cpu.mem[S["SN_RING_R"] + (t + i) % 256], r.cpu.mem[S["SN_RING_C"] + (t + i) % 256])
                for i in range(n)]

    def consistent(self, r):
        """Screen and grid against the ring, the wall and the ball."""
        S = self.S
        top, bot, left, right = S["SN_TOP"], S["SN_BOT"], S["SN_LEFT"], S["SN_RIGHT"]
        body = self.body()
        head = body[-1]
        fr, fc = r.fast(S["SN_FR"]), r.fast(S["SN_FC"])
        bad = []
        if len(set(body)) != len(body):
            bad.append("body ring holds a cell twice")
        if (r.fast(S["SN_HR"]), r.fast(S["SN_HC"])) != head:
            bad.append("SN_HR / SN_HC is not the ring's head")
        bset = set(body)
        for row in range(top - 1, bot + 2):
            for col in range(left - 1, right + 2):
                ch, at = r.cell(row, col)
                g = self.grid(row, col)
                wall = row in (top - 1, bot + 1) or col in (left - 1, right + 1)
                if wall:
                    want = (1, 1, S["A_WALL"])
                elif (row, col) == head:
                    want = (1, 1, S["A_HEAD"])
                elif (row, col) in bset:
                    want = (1, 1, S["A_BODY"])
                elif (row, col) == (fr, fc):
                    want = (2, 2, S["A_BALL"])
                else:
                    want = (0, 1, 0)
                if (g, ch, at) != want:
                    bad.append(f"cell ({row},{col}): grid/char/attr {g},{ch},{at:#04x}, want {want}")
                    break
            if len(bad) > 2:
                break
        score = r.digits(S["G_SCORE"], 6)
        shown = r.text(0, 18, 6)
        if shown != f"{score:06d}":
            bad.append(f"score shown {shown!r}, RAM {score}")
        if bad and len(self.problems) < 5:
            self.problems.append(f"frame {r.frames}: " + "; ".join(bad[:3]))
        self.checks += 1

    def bot(self, r):
        """Breadth-first search from the head to the ball over free cells; the first step's button."""
        S = self.S
        if r.fast(S["SN_DEMO"]):
            r.m.p1 = r.m.p2 = 0xFF
            return
        if self.crash:
            r.m.p1 = joy(UP)            # into the top wall (straight on if it is heading down)
            return
        hr, hc = r.fast(S["SN_HR"]), r.fast(S["SN_HC"])
        goal = (r.fast(S["SN_FR"]), r.fast(S["SN_FC"]))
        steps = {0: (-1, 0), 1: (1, 0), 2: (0, -1), 3: (0, 1)}
        back = r.fast(S["SN_DIR"]) ^ 1
        seen = {(hr, hc): None}
        q = deque()
        for dr in range(4):
            if dr == back:
                continue
            p = (hr + steps[dr][0], hc + steps[dr][1])
            if self.grid(*p) != 1:
                seen[p] = dr
                q.append(p)
        first = None
        while q:
            p = q.popleft()
            if p == goal:
                first = seen[p]
                break
            for dr in range(4):
                n = (p[0] + steps[dr][0], p[1] + steps[dr][1])
                if n not in seen and self.grid(*n) != 1:
                    seen[n] = seen[p]
                    q.append(n)
        if first is None:
            first = next((dr for dr in range(4) if dr != back and
                          self.grid(hr + steps[dr][0], hc + steps[dr][1]) != 1), r.fast(S["SN_DIR"]))
        r.m.p1 = joy(1 << first)


def snake_session(r, S, labels, font):
    sn = Snake(r, S)
    r.send("G 1000\r")
    ok = r.run_to("sn_start", 10_000_000)
    check(ok, "monitor: G 1000 starts the snake (game table 0x1000)")
    r.at_w2 = sn.consistent
    r.bot = sn.bot
    r.run_frames(5)
    check(r.fast(S["SN_DEMO"]) == 1, "snake starts in the attract mode")
    check("PRESS FIRE TO PLAY" in r.text(1, 0, 40) or r.run_frames(64, lambda x: "PRESS FIRE" in x.text(1, 0, 40)),
          "attract mode: PRESS FIRE TO PLAY blinks on row 1")
    s0, snd0 = r.digits(S["G_SCORE"], 6), len(r.m.sound_log)
    r.run_frames(900, lambda x: x.digits(S["G_SCORE"], 6) >= s0 + 20)
    demo_score = r.digits(S["G_SCORE"], 6)
    check(demo_score >= s0 + 20, f"attract mode: the snake steers itself to the balls (score {s0} -> {demo_score})")
    check(all(v & 2 == 0 for _, v in r.m.sound_log[snd0:]), "attract mode is silent (SOUND b1 never set)")
    # ---- a player
    r.m.p1 = joy(FIRE)
    r.bot = None
    r.run_frames(2)
    r.m.p1 = 0xFF
    r.run_frames(8)                     # the video set-up of a new game takes about 4 frames
    r.bot = sn.bot
    r.late = r.work = 0
    check(r.fast(S["SN_DEMO"]) == 0 and r.digits(S["G_SCORE"], 6) == 0 and len(sn.body()) == 3,
          "fire starts a game: score 0, snake of 3 cells")
    lens = []
    last = 0

    def ate(x):
        nonlocal last
        sc = x.digits(S["G_SCORE"], 6)
        if sc != last:
            last = sc
            lens.append((sc, len(sn.body()) + x.fast(S["SN_GROW"])))
        return sc >= SNAKE_BALLS * 10
    snd1 = len(r.m.sound_log)
    ok = r.run_frames(SNAKE_BALLS * 400, ate)
    check(ok, f"bot eats {SNAKE_BALLS} balls (score {r.digits(S['G_SCORE'], 6)}, {r.frames} frames so far)")
    check([n for _, n in lens] == [3 + 3 * i for i in range(1, len(lens) + 1)],
          f"every ball: +10 points, the snake grows by 3 cells ({lens[:4]}..)")
    check(r.late == 0, f"play: every frame's work done before the next blanking (at most {r.work:,} steps = "
          f"{100 * r.work / FRAME:.0f} % of a frame)")
    check(r.fast(S["SN_SPEED"]) == S["SN_SLOW"] - SNAKE_BALLS // 4,
          f"faster every 4 balls: {r.fast(S['SN_SPEED'])} frames per move after {SNAKE_BALLS}")
    tones = [(t, v) for t, v in r.m.sound_log[snd1:] if v & 2]
    check(len(tones) >= SNAKE_BALLS and any(n == S["T_EAT"] for _, n in r.m.heard),
          f"a tone for every ball (N = {S['T_EAT']}, {len(tones)} tone-on writes), TONE written first")
    save_picture(r.m, ROOT / "tests" / "results" / "rom_games_snake.png")
    snap = snapshot(r)
    # ---- crash, game over, attract mode again
    sn.crash = True
    final = r.digits(S["G_SCORE"], 6)
    ok = r.run_frames(400, lambda x: "GAME OVER" in x.text(1, 0, 40))
    check(ok, "the snake runs into the wall: GAME OVER on row 1")
    check(r.digits(S["G_HI"], 6) == final and r.text(0, 30, 6) == f"{final:06d}",
          f"best score = the game's score ({final}), shown on row 0")
    check(any(n == S["T_CRASH"] for _, n in r.m.heard), "crash tone")
    sn.crash = False
    ok = r.run_frames(300, lambda x: x.fast(S["SN_DEMO"]) == 1)
    check(ok, "after GAME OVER (4 s) the attract mode comes back")
    r.run_frames(30)
    check(r.digits(S["G_HI"], 6) == final, "the best score stays for the next games")
    check(r.m.sound == 0, "tone off after the timer ran out")
    check(sn.checks > 1000 and not sn.problems,
          f"snake: screen = grid = ring every frame ({sn.checks} frames checked)"
          + (": " + " | ".join(sn.problems) if sn.problems else ""))
    r.at_w2 = r.bot = None
    monitor_back(r, "snake", font)
    return snap


# ==================================================================================================== blocks
class Blocks:
    def __init__(self, r, S, img, labels):
        self.r, self.S = r, S
        base = labels["BK_PIECES"]
        self.pieces = [[[img[base + p * 16 + q * 4 + i] for i in range(4)] for q in range(4)] for p in range(7)]
        self.cols = list(img[labels["BK_COLS"]:labels["BK_COLS"] + 7])
        self.pts = list(img[labels["BK_PTS"]:labels["BK_PTS"] + 5])
        self.problems = []
        self.checks = 0
        self.locks = 0
        self.cleared = 0
        self.max_clear = 0
        self.pending = None
        self.plan = None
        self.spawns = 0
        self.mode = "bot"
        self.held = False

    def cells(self, p, q, y, x):
        return [(y + v // 4, ((x + v % 4) + 128) % 256 - 128) for v in self.pieces[p][q]]

    def board(self):
        b = self.r.cpu.mem[self.S["BK_BOARD"]:self.S["BK_BOARD"] + 20 * 16]
        return [list(b[r * 16:r * 16 + 10]) for r in range(20)]

    def fits(self, b, p, q, y, x):
        return all(0 <= c < 10 and 0 <= r < 20 and not b[r][c] for r, c in self.cells(p, q, y, x))

    def piece(self):
        S, r = self.S, self.r
        x = r.fast(S["BK_X"])
        return r.fast(S["BK_P"]), r.fast(S["BK_R"]), r.fast(S["BK_Y"]), x - 256 if x >= 128 else x

    def state(self):
        S, r = self.S, self.r
        return r.digits(S["G_SCORE"], 6), r.digits(S["BK_LINES"], 3), r.fast(S["BK_LVL"])

    # ---- lock: board model
    def on_lock(self, r):
        self.pending = (self.board(), self.piece(), self.state())

    def on_spawn(self, r):
        self.spawns += 1
        if self.pending is None:
            return
        b, (p, q, y, x), (score, lines, lvl) = self.pending
        self.pending = None
        self.locks += 1
        if not all(0 <= rr < 20 and 0 <= cc < 10 for rr, cc in self.cells(p, q, y, x)):
            if len(self.problems) < 5:
                self.problems.append(f"lock {self.locks}: piece outside the well at row {y}, column {x}")
            return
        for rr, cc in self.cells(p, q, y, x):
            b[rr][cc] = self.cols[p]
        keep = [row for row in b if not all(row)]
        n = 20 - len(keep)
        b = [[0] * 10 for _ in range(n)] + keep
        self.cleared += n
        self.max_clear = max(self.max_clear, n)
        got = self.board()
        bad = []
        if got != b:
            bad.append("board differs from the model")
        want = (score + self.pts[n] * 100 * lvl, lines + n, min(9, 1 + (lines + n) // 10)) if n else (score, lines, lvl)
        if self.state() != want:
            bad.append(f"score / rows / level {self.state()}, want {want}")
        if bad and len(self.problems) < 5:
            self.problems.append(f"lock {self.locks}: " + "; ".join(bad))

    # ---- every frame: screen
    def consistent(self, r):
        S = self.S
        b = self.board()
        p, q, y, x = self.piece()
        shown = [row[:] for row in b]
        if self.fits(b, p, q, y, x):
            for rr, cc in self.cells(p, q, y, x):
                shown[rr][cc] = self.cols[p]
        r0, c0 = S["BK_ROW0"], S["BK_COL0"]
        bad = []
        for rr in range(20):
            if r.attr_row(r0 + rr, c0, 10) != shown[rr]:
                bad.append(f"row {rr}: screen {r.attr_row(r0 + rr, c0, 10)}, want {shown[rr]}")
                break
        wall = S["A_BWALL"]
        if any(r.cell(r0 + rr, c0 - 1)[1] != wall or r.cell(r0 + rr, c0 + 10)[1] != wall for rr in range(20)) or \
                r.attr_row(r0 + 20, c0 - 1, 12) != [wall] * 12:
            bad.append("well walls or floor changed")
        if any(r.cell(r0 + rr, c0 + cc)[0] != 1 for rr in range(21) for cc in range(10)):
            bad.append("a character in the well is not glyph 1")
        nxt = r.fast(S["BK_NEXT"])
        box = [[0] * 4 for _ in range(2)]
        for rr, cc in self.cells(nxt, 0, 0, 0):
            box[rr][cc] = self.cols[nxt]
        if [r.attr_row(r0 + S["BK_PROW"] + i, c0 + S["BK_PCOL"], 4) for i in range(2)] != box:
            bad.append("next piece box")
        score, lines, lvl = self.state()
        if (r.text(12, 28, 6), r.text(15, 28, 3), r.text(18, 28, 1)) != (f"{score:06d}", f"{lines:03d}", str(lvl)):
            bad.append(f"numbers shown {r.text(12, 28, 6)} {r.text(15, 28, 3)} {r.text(18, 28, 1)}")
        if bad and len(self.problems) < 5:
            self.problems.append(f"frame {r.frames}: " + "; ".join(bad[:3]))
        self.checks += 1

    # ---- bot
    def best(self, b, p):
        top = None
        for q in range(4):
            for x in range(-2, 10):
                if not self.fits(b, p, q, 0, x):
                    continue
                y = 0
                while self.fits(b, p, q, y + 1, x):
                    y += 1
                nb = [row[:] for row in b]
                for rr, cc in self.cells(p, q, y, x):
                    nb[rr][cc] = 1
                full = sum(all(row) for row in nb)
                nb = [[0] * 10 for _ in range(full)] + [row for row in nb if not all(row)]
                h = [next((20 - rr for rr in range(20) if nb[rr][c]), 0) for c in range(10)]
                holes = sum(1 for c in range(10) for rr in range(20 - h[c], 20) if not nb[rr][c])
                val = -0.51 * sum(h) + 0.76 * full - 0.36 * holes - 0.18 * sum(abs(h[i] - h[i + 1]) for i in range(9))
                if top is None or val > top[0]:
                    top = (val, q, x)
        return top

    def bot(self, r):
        S = self.S
        if r.fast(S["BK_DEMO"]):
            r.m.p1 = 0xFF
            return
        if self.mode == "drop":
            r.m.p1 = joy(DOWN)
            return
        p, q, y, x = self.piece()
        if self.plan is None or self.plan[0] != self.spawns:
            t = self.best(self.board(), p)
            self.plan = (self.spawns, t[1], t[2]) if t else (self.spawns, q, x)
        _, tq, tx = self.plan
        if self.held:                   # release between presses: the game takes presses, not levels
            self.held = False
            r.m.p1 = 0xFF
        elif q != tq:
            self.held = True
            r.m.p1 = joy(UP)
        elif x != tx:
            self.held = True
            r.m.p1 = joy(LEFT if x > tx else RIGHT)
        else:
            r.m.p1 = joy(DOWN)


def blocks_session(r, S, img, labels, font):
    bk = Blocks(r, S, img, labels)
    rot_ok = True
    for p in range(7):
        for q in range(4):
            a = {(v // 4, v % 4) for v in bk.pieces[p][q]}
            nb = {(c, -rr) for rr, c in a}             # turned by 90 degrees
            b = {(v // 4, v % 4) for v in bk.pieces[p][(q + 1) % 4]}

            def norm(s):
                m0, m1 = min(x for x, _ in s), min(y for _, y in s)
                return {(x - m0, y - m1) for x, y in s}
            rot_ok &= len(a) == 4 and (norm(nb) == norm(b) or norm({(-c, rr) for rr, c in a}) == norm(b))
    check(rot_ok, "BK_PIECES: 7 pieces, every rotation 4 cells and a quarter turn of the one before")
    r.send("G 1008\r")
    ok = r.run_to("bk_start", 10_000_000)
    check(ok, "monitor: G 1008 starts falling blocks (game table 0x1008)")
    r.hooks = {labels["bk_lock"]: bk.on_lock, labels["bk_spawn"]: bk.on_spawn}
    r.at_w2 = bk.consistent
    r.bot = bk.bot
    snd0 = len(r.m.sound_log)
    r.run_frames(5)
    check(r.fast(S["BK_DEMO"]) == 1, "falling blocks starts in the attract mode")
    r.run_frames(1200, lambda x: bk.locks >= 12)
    check(bk.locks >= 12, f"attract mode: the game plays itself ({bk.locks} pieces placed)")
    check(all(v & 2 == 0 for _, v in r.m.sound_log[snd0:]), "attract mode is silent (SOUND b1 never set)")
    demo_locks = bk.locks
    # ---- a player
    r.bot = None
    r.m.p1 = joy(FIRE)
    r.run_frames(2)
    r.m.p1 = 0xFF
    r.run_frames(8)
    check(r.fast(S["BK_DEMO"]) == 0 and bk.state() == (0, 0, 1) and not any(any(x) for x in bk.board()),
          "fire starts a game: empty board, score 0, rows 0, level 1")
    # ---- left held, then right pressed as well: the button pressed last moves and repeats
    x0 = bk.piece()[3]
    r.m.p1 = joy(LEFT)
    r.run_frames(3)
    x1 = bk.piece()[3]
    r.m.p1 = joy(LEFT, RIGHT)
    r.run_frames(3)
    x2 = bk.piece()[3]
    r.run_frames(14)
    x3 = bk.piece()[3]
    r.m.p1 = 0xFF
    r.run_frames(2)
    check(x1 == x0 - 1 and x2 == x0 and x3 > x2,
          f"left held, right pressed too: the piece moves right and repeats right (columns {x0}, {x1}, {x2}, {x3})")
    r.bot = bk.bot
    r.late = r.work = 0
    snd1 = len(r.m.sound_log)
    ok = r.run_frames(BLOCKS_PIECES * 120, lambda x: bk.locks >= demo_locks + BLOCKS_PIECES)
    check(ok, f"bot places {BLOCKS_PIECES} pieces ({r.frames} frames so far)")
    check(bk.cleared >= 4, f"full rows are removed and counted ({bk.cleared} rows, at most {bk.max_clear} at once, "
          f"score {bk.state()[0]})")
    check(r.late == 0, f"play: every frame's work done before the next blanking (at most {r.work:,} steps = "
          f"{100 * r.work / FRAME:.0f} % of a frame, rows removed and the well redrawn)")
    check(any(n == S["T_LOCK"] for _, n in r.m.heard) and any(n == S["T_LINE"] for _, n in r.m.heard)
          and any(v & 2 for _, v in r.m.sound_log[snd1:]),
          "lock click and row tone in play, TONE written first")
    save_picture(r.m, ROOT / "tests" / "results" / "rom_games_blocks.png")
    snap = snapshot(r)
    # ---- game over
    bk.mode = "drop"
    final_ok = r.run_frames(3000, lambda x: "GAME OVER" in x.text(27, 0, 40))
    final = bk.state()[0]
    check(final_ok, "holding down only: the well fills, GAME OVER on row 27")
    check(r.digits(S["G_HI"], 6) == final and r.text(21, 28, 6) == f"{final:06d}",
          f"best score = the game's score ({final}), shown")
    bk.mode = "bot"
    ok = r.run_frames(300, lambda x: x.fast(S["BK_DEMO"]) == 1)
    check(ok, "after GAME OVER (4 s) the attract mode comes back")
    r.run_frames(60)
    check(bk.checks > 1500 and not bk.problems,
          f"blocks: screen = board + piece + numbers every frame ({bk.checks} frames), board = model at every lock "
          f"({bk.locks} locks)" + (": " + " | ".join(bk.problems) if bk.problems else ""))
    r.at_w2 = r.bot = None
    r.hooks = {}
    monitor_back(r, "blocks", font)
    return snap


# ================================================================================================ lockstep
def snapshot(r):
    c = r.cpu
    return {"mem": bytes(c.mem), "A": c.A, "R": list(c.R), "pc": c.pc, "SP": c.SP, "Z": c.Z, "C": c.C, "N": c.N,
            "I": c.I}


def lockstep(snap, n):
    import microcode as mc

    def setup(c):
        c.mem[:] = snap["mem"]
        c.A, c.pc, c.SP, c.Z, c.C, c.N, c.I = snap["A"], snap["pc"], snap["SP"], snap["Z"], snap["C"], snap["N"], snap["I"]
        c.R[:] = snap["R"]
        rng = random.Random(7)
        reads = [0]

        def rd(k):              # same sequence on both CPUs: VBLANK every 64th STATUS read, random panels
            reads[0] += 1
            if k == 7:
                return 0x04 if reads[0] % 64 < 3 else 0x00
            if k in (0x0A, 0x0D):
                return rng.randrange(256) | 0xE0
            return 0xFF
        c.port_read = rd
    return mc.lockstep(snap["mem"], n, setup=setup)


# ==================================================================================================== main
def rand_calls(img, labels, routine, n, seed=(0x5D, 0x3B)):
    """A from n calls of routine (g_rand or bk_rand7) on the emulator, from a stub in RAM."""
    stub, _, _ = d.assemble(f"""
        ORG 0x9000
        LDP  X,#0xFEFF
        MOV  SP,X
        LDP  Y,#0xA000
        LDI  R1,#{n // 256}
        LDI  R0,#0
lp:     LDP  X,#0x{labels[routine]:04X}
        CALL X
        ST   [Y+]
        DECR R0
        BNE  lp
        DECR R1
        BNE  lp
        HLT
""")
    cpu = d.CPU()
    cpu.mem[:0x8000] = img
    for a, v in stub.items():
        cpu.mem[a] = v
    cpu.mem[0xFF24], cpu.mem[0xFF25] = seed
    cpu.pc = 0x9000
    for _ in range(400 * n):
        if cpu.halted:
            break
        cpu.step()
    if not cpu.halted or cpu.illegal:
        raise RuntimeError(f"{routine} stub did not end at its HLT (pc {cpu.pc:04X})")
    return list(cpu.mem[0xA000:0xA000 + n])


def rand_quality(img, labels):
    """g_rand gives new bytes: one LFSR clock per byte gave each byte 7 bits of the one before, so a piece had
    only two possible successors and a ball's column followed from its row (123 of 988 cells reachable)."""
    seq = rand_calls(img, labels, "bk_rand7", 2048)
    succ = {}
    for a, b in zip(seq, seq[1:]):
        succ.setdefault(a, set()).add(b)
    cnt = [seq.count(k) for k in range(7)]
    check(set(seq) == set(range(7)) and all(len(succ[k]) == 7 for k in range(7))
          and min(cnt) > 2048 / 7 * 0.8 and max(cnt) < 2048 / 7 * 1.2,
          f"bk_rand7: 2048 pieces, every piece followed by each of the 7 (counts {cnt})")
    by = rand_calls(img, labels, "g_rand", 8192, seed=(0xE1, 0xAC))
    pairs = {(a & 31, b & 63) for a, b in zip(by[0::2], by[1::2])}
    check(len(pairs) > 1650, f"g_rand: consecutive bytes independent ({len(pairs)} of the 2048 row / column "
          "values sn_ball draws, from 4096 pairs; about 1771 for random pairs, at most 128 with one clock a byte)")


def boot(img, labels, seed, skip=True):
    r = Run(img, labels, seed, skip=skip)
    if not r.run_to("getc", 3_000_000):
        raise RuntimeError("the monitor did not reach getc")
    return r


def main(argv):
    quick = "--quick" in argv
    img, labels = rom_build.build()
    S = dict(d.SYMS)
    font = gen_font.font_bytes()
    font = font + bytes(b ^ 0xFF for b in font)
    for a, name in ((0x1000, "sn_start"), (0x1008, "bk_start")):
        want, _, _ = d.assemble(f"ORG 0x{a:04X}\nJMPF 0x{labels[name]:04X}")
        check(all(img[x] == v for x, v in want.items()), f"game table: 0x{a:04X} jumps to {name}")
    w1, w2 = labels["g_frame"], labels["g_frame.w2"]
    check(bytes(img[w1:w1 + 6]) == bytes([0x54, 0x07, 0x2C, 0x04, 0x12, w1 & 0xFF]) and
          bytes(img[w2:w2 + 6]) == bytes([0x54, 0x07, 0x2C, 0x04, 0x11, w2 & 0xFF]),
          "g_frame wait loops are LD [IO:7] / AND A,#4 / BNE or BEQ (8 steps a pass: the harness skips whole passes)")
    end = max(a for a in range(0x8000) if img[a] != 0xFF)
    check(labels["GAMES"] == 0x1000 and end < 0x8000 and labels["FONT_END"] <= 0x1000,
          f"games at 0x1000-0x{end:04X}, after the font, inside the 32 KB image")

    # ---- skipping the wait loop changes nothing (60 frames of the snake attract mode, then compare)
    ra, rb = boot(img, labels, 41, skip=True), boot(img, labels, 41, skip=False)
    for x in (ra, rb):
        x.send("G 1000\r")
        x.run_to("sn_start", 10_000_000)
        x.run_frames(60)
        while x.cpu.pc != x.w2:
            x.step()
    check(ra.cpu.mem == rb.cpu.mem and ra.m.vmem == rb.m.vmem and ra.m.vdata_writes == rb.m.vdata_writes,
          "skipping whole passes of the g_frame wait loops gives the same RAM, video memory and writes (60 frames)")

    rand_quality(img, labels)
    # ---- a build error in an included file names that file and line (not a line of the expanded source)
    snk = (ROOT / "games" / "snake" / "snake.inc").read_text(encoding="utf-8")
    n = snk.splitlines().index("sn_cut: LD   [IO:SN_T]") + 1
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "snake.inc"
        bad.write_text(snk.replace("sn_cut: LD   [IO:SN_T]", "sn_cut: LDX  [IO:SN_T]"), encoding="utf-8")
        src = rom_build.SRC.read_text(encoding="utf-8")
        try:
            rom_build.assemble(src.replace('INCLUDE "../games/snake/snake.inc"', f'INCLUDE "{bad.as_posix()}"'))
            err = "no error"
        except d.AsmError as e:
            err = str(e)
        check(err.startswith(f"{bad.resolve()}:{n}: no instruction LDX"),
              f"build: an error in an included file names its file and line (snake.inc:{n}: {err[-40:]!r})")

    r = boot(img, labels, 37)
    banner = r.text(2, 0, 34)
    check(banner == "GAMES: G 1000 SNAKE  G 1008 BLOCKS", f"monitor banner names the games ({banner!r})")
    snap_s = snake_session(r, S, labels, font)
    snap_b = blocks_session(r, S, img, labels, font)
    check(not r.m.violations, f"whole session: no port-contract violation ({len(r.m.violations)}"
          + (": " + r.m.violations[0] if r.m.violations else "") + ")")
    no_cpu_faults(r, "whole session")
    print(f"      session: {r.frames} frames ({r.frames / 60:.0f} s of play), {r.m.vdata_writes} VDATA writes")

    if not quick:
        for tag, snap in (("snake", snap_s), ("blocks", snap_b)):
            err = lockstep(snap, 40000)
            check(err is None, f"microcode lockstep, 40,000 instructions from a {tag} snapshot: {err or 'OK'}")
        # ---- the checks catch faults
        src = rom_build.SRC.read_text(encoding="utf-8")
        lib = (ROOT / "games" / "lib" / "gamelib.inc").read_text(encoding="utf-8")
        mut = lib.replace("        OR   A,R3\n        VW\n        ST   [IO:P_VADDR_L]",
                          "        OR   A,R3\n        ST   [IO:P_VADDR_L]", 1)
        assert mut != lib
        mimg, mlab, _, _ = rom_build.assemble(src.replace('INCLUDE "../games/lib/gamelib.inc"', mut))
        rm = boot(mimg, mlab, 37)
        rm.send("G 1000\r")
        rm.run_to("sn_start", 10_000_000)
        rm.run_frames(120)
        check(len(rm.m.violations) > 0, f"fault: no BUSY wait before VADDR_L in g_va is caught ({len(rm.m.violations)} "
              "violations)")
        blk = (ROOT / "games" / "blocks" / "blocks.inc").read_text(encoding="utf-8")
        mut = blk.replace("        TRA  R2\n        CMP  A,#BK_H\n        BHS  .no                    ; below the floor\n",
                          "", 1)
        assert mut != blk
        mimg, mlab, _, _ = rom_build.assemble(src.replace('INCLUDE "../games/blocks/blocks.inc"', mut))
        rm = boot(mimg, mlab, 37)
        bk = Blocks(rm, S, mimg, mlab)
        rm.send("G 1008\r")
        rm.run_to("bk_start", 10_000_000)
        rm.hooks = {mlab["bk_lock"]: bk.on_lock, mlab["bk_spawn"]: bk.on_spawn}
        rm.at_w2 = bk.consistent
        try:
            rm.run_frames(400, lambda x: bk.problems)
        except RuntimeError:
            bk.problems.append("halted")
        check(bool(bk.problems), f"fault: no floor check in bk_fits is caught ({(bk.problems or ['-'])[0][:70]})")


if __name__ == "__main__":
    main(sys.argv[1:])
    print(f"FAILURES: {len(failures)}")
    sys.exit(1 if failures else 0)
