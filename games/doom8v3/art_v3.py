"""DOOM8 v3 art: all 8x8 1bpp glyph tiles, drawn procedurally (no external assets).

Pixel convention (ASSUMED video card): glyph byte = one 8-pixel row, bit 7 = leftmost pixel.
Everything here is a function returning PIL "1" images; gen_v3.py slices them into tiles,
removes duplicates and assigns glyph numbers.  1 = lit pixel, 0 = background (black).
Brown/colour in the preview is only a display tint by glyph class (the card is monochrome).
"""
import hashlib
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.fontpath import dejavu  # noqa: E402

FONT_B = dejavu("DejaVuSansMono-Bold.ttf")


def canvas(wc, hc):
    return Image.new("1", (wc * 8, hc * 8), 0)


def dither(level, x, y):
    """level 0 = solid ... 4 = very sparse. Returns 1 if the pixel is lit."""
    if level == 0:
        return 1
    if level == 1:
        return 0 if (x & 1) and (y & 1) else 1           # 75 %
    if level == 2:
        return 1 if (x + y) & 1 == 0 else 0              # 50 %
    if level == 3:
        return 1 if (x & 1) == 0 and (y & 1) == 0 else 0  # 25 %
    return 1 if (x & 3) == 0 and (y & 3) == 0 else 0     # 6 %


def noise(x, y, k):
    return hashlib.md5(f"{k}:{x}:{y}".encode()).digest()[0] / 255.0


# ------------------------------------------------------------------ walls (one tile each)
def wall_tile(kind, u, v, L):
    im = canvas(1, 1)
    px = im.load()
    for y in range(8):
        for x in range(8):
            lit = 1
            if kind == "brick":
                r = y // 4
                joint = (4 * r + 3 * u + 2 * v) % 8
                mortar = (y % 4 == 3) or (x == joint and y % 4 != 3)
                lit = 0 if mortar else 1
                if L <= 1 and noise(x, y, f"b{u}{v}") < 0.07:
                    lit = 0
            elif kind == "tech":
                lit = 1
                if y in (0, 7) or (u == 0 and x == 0) or (u == 1 and x == 7):
                    lit = 0 if (y == 0 or y == 7) and (x + y) % 2 == 0 else 1
                if y == 4:
                    lit = 0
                if (x, y) in ((2, 2), (5, 2), (2, 6), (5, 6)):
                    lit = 0                                  # rivets
                if u == 1 and (x, y) in ((4, 1), (5, 1), (4, 2), (5, 2)):
                    lit = 1
            elif kind == "exit":
                lit = 1 if (x in (0, 7) or y in (0, 7)) else 0
                if 2 <= y <= 5 and 1 <= x <= 6:
                    lit = 1 if (x + y + u) % 3 else 0
                if u == 0 and y in (3, 4) and 2 <= x <= 5:
                    lit = 1
            elif kind in ("door", "blue"):
                lit = 1
                if y in (0, 4):
                    lit = 0
                if (u == 0 and x == 0) or (u == 1 and x == 7):
                    lit = 0
                if kind == "blue":
                    lit = 1 if (x + y) % 4 else 0            # hatched = locked door
                    if (u == 0 and x in (5, 6) and y in (2, 3)) or (u == 1 and x in (1, 2) and y in (2, 3)):
                        lit = 1                              # key plate
                    if y == 0:
                        lit = 0
            elif kind in ("ajar1", "ajar2"):
                lit = 1 if y not in (0, 4) else 0
                keep = 0.55 if kind == "ajar1" else 0.2
                if noise(x, y, f"a{u}") > keep:
                    lit = 0
            px[x, y] = 1 if (lit and dither(L if L < 4 else 3, x, y)) else 0
    return im


WALL_KINDS = {1: "brick", 2: "tech", 3: "exit", 4: "door", 5: "blue", 6: "ajar1", 7: "ajar2"}


def floor_ceil(kind, d):
    """d = 0 (far, next to horizon) ... 7 (near, screen edge)."""
    im = canvas(1, 1)
    px = im.load()
    for y in range(8):
        for x in range(8):
            if kind == "floor":
                dens = [0, 0, 1, 2, 2, 3, 3, 4][d]           # sparser = darker... near = lighter
                lvl = {0: 9, 1: 4, 2: 3, 3: 2, 4: 1}[dens] if False else None
                on = 0
                if d >= 7:
                    on = 1 if (x + y) % 2 == 0 and (x % 4 != 0 or y % 4 != 0) else 0
                    on = on or (y == 7 and x % 2 == 0)
                elif d >= 5:
                    on = 1 if (x % 2 == 0 and y % 2 == 0) or (x == 0 or y == 7) and (x + y) % 2 == 0 else 0
                elif d >= 3:
                    on = 1 if x % 4 == 0 and y % 4 == 0 else 0
                elif d >= 1:
                    on = 1 if x % 8 == 0 and y % 8 == 0 else 0
            else:
                on = 0
                if d >= 6:
                    on = 1 if (x % 4 == 1 and y % 4 == 1) or y == 0 and x % 2 == 0 else 0
                elif d >= 3:
                    on = 1 if x % 4 == 1 and y % 4 == 1 else 0
                elif d >= 2:
                    on = 1 if x % 8 == 1 and y % 4 == 1 else 0
            px[x, y] = on
    return im


# ------------------------------------------------------------------ text, digits
def text_tile(ch):
    im = Image.new("L", (24, 24), 0)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_B, 11)
    d.text((1, 0), ch, font=f, fill=255)
    bbox = d.textbbox((1, 0), ch, font=f)
    # centre into 8x8, threshold
    crop = im.crop((0, 1, 8, 9))
    out = canvas(1, 1)
    po, pc = out.load(), crop.load()
    for y in range(8):
        for x in range(8):
            po[x, y] = 1 if pc[x, y] > 110 else 0
    return out


TEXT_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ%:.!-/*"
FONT5 = {   # 5x7 hand font, used for text (more legible than a scaled TTF at 8x8)
 "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
 "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
 "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
 "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
 "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
 "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
 "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
 "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
 "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
 "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
 "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
 "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
 "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
 "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
 "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
 "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
 "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
 "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
 "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
 "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
 "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
 "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
 "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
 "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
 "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
 "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
 "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
 "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
 "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
 "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
 "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
 "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
 "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
 "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
 "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
 "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
 "%": ["11001", "11010", "00010", "00100", "01000", "01011", "10011"],
 ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
 ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
 "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
 "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
 "/": ["00001", "00010", "00010", "00100", "01000", "01000", "10000"],
 "*": ["00000", "10101", "01110", "11111", "01110", "10101", "00000"],
}


def text_tile5(ch):
    im = canvas(1, 1)
    px = im.load()
    for y, row in enumerate(FONT5[ch]):
        for x, c in enumerate(row):
            if c == "1":
                px[x + 1, y] = 1
    return im


def big_digit(d):
    """8x16 px numeral (two tiles stacked): bold strokes."""
    im = Image.new("L", (32, 64), 0)
    g = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_B, 54)
    ch = str(d)
    bb = g.textbbox((0, 0), ch, font=f)
    g.text(((32 - (bb[2] - bb[0])) // 2 - bb[0], (64 - (bb[3] - bb[1])) // 2 - bb[1] + 0), ch, font=f, fill=255)
    sm = im.resize((8, 16), Image.LANCZOS)
    out = canvas(1, 2)
    po, ps = out.load(), sm.load()
    for y in range(16):
        for x in range(8):
            po[x, y] = 1 if ps[x, y] > 90 else 0
    return out


def big_pct():
    im = canvas(1, 2)
    d = ImageDraw.Draw(im)
    d.ellipse((0, 2, 3, 5), outline=1)
    d.ellipse((4, 10, 7, 13), outline=1)
    d.line((6, 2, 1, 13), fill=1, width=1)
    return im


# ------------------------------------------------------------------ imp
SP = {   # normalised pose parts (x, y in 0..1 of the sprite box)
}


def _poly(d, pts, W, H, fill=1):
    d.polygon([(x * W, y * H) for x, y in pts], fill=fill)


def _line(d, pts, W, H, w, fill=1):
    d.line([(x * W, y * H) for x, y in pts], fill=fill, width=max(1, int(round(w))))


def _ell(d, cx, cy, rx, ry, W, H, fill=1):
    d.ellipse(((cx - rx) * W, (cy - ry) * H, (cx + rx) * W, (cy + ry) * H), fill=fill)


def imp_art(pose, wc, hc):
    """Doom imp (TROO): brown (dither) spiky humanoid, white (solid) spikes/claws, glowing eyes."""
    W, H = wc * 8, hc * 8
    k = W / 40.0
    body = Image.new("1", (W, H), 0)
    solid = Image.new("1", (W, H), 0)
    dark = Image.new("1", (W, H), 0)          # forced-off pixels (eye sockets, mouth, gaps)
    bd, sd, kd = ImageDraw.Draw(body), ImageDraw.Draw(solid), ImageDraw.Draw(dark)
    # --- pose parameters
    hx, hy = 0.5, 0.17
    sh_l, sh_r = (0.34, 0.33), (0.66, 0.33)          # shoulders
    hand_l, hand_r = (0.16, 0.62), (0.84, 0.62)
    elb_l, elb_r = (0.22, 0.46), (0.78, 0.46)
    foot_l, foot_r = (0.37, 0.96), (0.63, 0.96)
    knee_l, knee_r = (0.4, 0.78), (0.6, 0.78)
    top, bot = 0.30, 0.62
    eyes = "open"
    fire = None
    mouth = "closed"
    if pose == "walkA":
        foot_l, knee_l = (0.33, 0.97), (0.38, 0.8)
        foot_r, knee_r = (0.6, 0.9), (0.58, 0.77)
        hand_l, hand_r = (0.15, 0.66), (0.86, 0.52)
    elif pose == "walkB":
        foot_r, knee_r = (0.67, 0.97), (0.62, 0.8)
        foot_l, knee_l = (0.4, 0.9), (0.42, 0.77)
        hand_r, hand_l = (0.85, 0.66), (0.14, 0.52)
    elif pose == "atk1":     # arm raised, fireball in the claw
        elb_r, hand_r = (0.82, 0.3), (0.8, 0.12)
        fire = (0.8, 0.07, 0.1)
        mouth = "open"
    elif pose == "atk2":     # throwing: arm forward
        elb_r, hand_r = (0.8, 0.4), (0.7, 0.55)
        hand_l = (0.2, 0.55)
        fire = (0.7, 0.62, 0.12)
        mouth = "open"
    elif pose == "pain":
        hx, hy = 0.46, 0.2
        top, bot = 0.33, 0.62
        sh_l, sh_r = (0.33, 0.36), (0.65, 0.35)
        hand_l, hand_r = (0.12, 0.45), (0.9, 0.42)
        elb_l, elb_r = (0.2, 0.42), (0.8, 0.4)
        foot_l, foot_r = (0.34, 0.95), (0.62, 0.95)
        eyes = "shut"
        mouth = "open"
    elif pose == "die1":
        hx, hy = 0.42, 0.36
        top, bot = 0.47, 0.72
        sh_l, sh_r = (0.32, 0.49), (0.6, 0.5)
        hand_l, hand_r = (0.1, 0.5), (0.9, 0.62)
        elb_l, elb_r = (0.18, 0.55), (0.78, 0.55)
        knee_l, knee_r = (0.36, 0.86), (0.6, 0.86)
        foot_l, foot_r = (0.3, 0.97), (0.66, 0.97)
        eyes = "shut"
        mouth = "open"
    elif pose == "die2":
        hx, hy = 0.2, 0.74
        top, bot = 0.68, 0.9
        sh_l, sh_r = (0.3, 0.72), (0.5, 0.7)
        hand_l, hand_r = (0.12, 0.9), (0.62, 0.62)
        elb_l, elb_r = (0.2, 0.84), (0.55, 0.66)
        knee_l, knee_r = (0.62, 0.8), (0.7, 0.9)
        foot_l, foot_r = (0.92, 0.88), (0.95, 0.98)
        eyes = "shut"
    elif pose == "corpse":
        hx, hy = 0.2, 0.86
        top, bot = 0.8, 0.97
        sh_l, sh_r = (0.3, 0.84), (0.5, 0.84)
        hand_l, hand_r = (0.1, 0.96), (0.58, 0.8)
        elb_l, elb_r = (0.18, 0.93), (0.5, 0.82)
        knee_l, knee_r = (0.66, 0.9), (0.74, 0.97)
        foot_l, foot_r = (0.93, 0.95), (0.97, 0.99)
        eyes = "shut"
    if pose in ("die2", "corpse"):
        # lying: torso is a flat horizontal blob
        _poly(bd, [(0.28, top), (0.7, top + 0.02), (0.7, bot), (0.28, bot - 0.02)], W, H)
    else:
        _poly(bd, [(0.33, top), (0.67, top), (0.6, bot), (0.4, bot)], W, H)
        _poly(kd, [(0.45, top + 0.08), (0.55, top + 0.08), (0.5, bot - 0.05)], W, H)   # chest gap
    # legs
    _line(bd, [(0.44, bot - 0.02), knee_l, foot_l], W, H, 5 * k)
    _line(bd, [(0.56, bot - 0.02), knee_r, foot_r], W, H, 5 * k)
    for f in (foot_l, foot_r):
        if pose not in ("die2", "corpse"):
            _line(sd, [(f[0] - 0.05, f[1]), (f[0] + 0.05, f[1])], W, H, 2 * k)
    # arms
    _line(bd, [sh_l, elb_l, hand_l], W, H, 4 * k)
    _line(bd, [sh_r, elb_r, hand_r], W, H, 4 * k)
    for hnd in (hand_l, hand_r):                    # claws
        for dx in (-0.04, 0.0, 0.04):
            _line(sd, [hnd, (hnd[0] + dx * 1.4, hnd[1] + 0.07)], W, H, max(1, k))
    # head
    _ell(bd, hx, hy, 0.15, 0.115, W, H)
    if eyes == "open":
        for ex in (hx - 0.07, hx + 0.07):
            _ell(kd, ex, hy - 0.01, 0.055, 0.035, W, H)
            _ell(sd, ex, hy - 0.01, 0.03, 0.02, W, H)       # glowing eyes
    else:
        for ex in (hx - 0.07, hx + 0.07):
            _line(sd, [(ex - 0.04, hy - 0.02), (ex + 0.04, hy + 0.01)], W, H, max(1, k))
    if mouth == "open":
        _ell(kd, hx, hy + 0.075, 0.06, 0.035, W, H)
    else:
        _line(kd, [(hx - 0.06, hy + 0.07), (hx + 0.06, hy + 0.07)], W, H, max(1, k))
    # spikes (white): head horns, shoulders, elbows, knees
    sp = [((hx - 0.12, hy - 0.08), (hx - 0.17, hy - 0.17)), ((hx + 0.12, hy - 0.08), (hx + 0.17, hy - 0.17)),
          (sh_l, (sh_l[0] - 0.07, sh_l[1] - 0.09)), (sh_r, (sh_r[0] + 0.07, sh_r[1] - 0.09)),
          (elb_l, (elb_l[0] - 0.07, elb_l[1] - 0.02)), (elb_r, (elb_r[0] + 0.07, elb_r[1] - 0.02)),
          (knee_l, (knee_l[0] - 0.07, knee_l[1])), (knee_r, (knee_r[0] + 0.07, knee_r[1]))]
    for a, b in sp:
        _line(sd, [a, b], W, H, max(1, 1.5 * k))
    if fire:
        fx, fy, fr = fire
        _ell(sd, fx, fy, fr, fr * W / H, W, H)
        _ell(kd, fx, fy, fr * 0.45, fr * 0.45 * W / H, W, H)
    out = Image.new("1", (W, H), 0)
    po, pb, ps, pk = out.load(), body.load(), solid.load(), dark.load()
    for y in range(H):
        for x in range(W):
            v = 1 if pb[x, y] and (x + y) % 2 == 0 else 0
            if pb[x, y] and pose in ("pain", "die1") and (x // 2 + y) % 3 == 0:
                v = 1
            if pk[x, y]:
                v = 0
            if ps[x, y]:
                v = 1
            po[x, y] = v
    return out


IMP_POSES = ["walkA", "walkB", "atk1", "atk2", "pain", "die1", "die2", "corpse"]


def fireball_art(kind, wc, hc):
    W, H = wc * 8, hc * 8
    im = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(im)
    cx, cy = W / 2, H / 2
    if kind == "ball":
        r = min(W, H) * 0.32
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=1)
        r2 = r * 0.45
        d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=0)
        d.line((cx - r * 1.4, cy + r * 0.8, cx - r * 0.6, cy + r * 0.2), fill=1, width=1)
    else:   # explosion: spiky burst
        pts = []
        for i in range(16):
            a = i * math.pi / 8
            rr = min(W, H) * (0.46 if i % 2 == 0 else 0.22)
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=1)
        r2 = min(W, H) * 0.12
        d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=0)
    return im


# ------------------------------------------------------------------ guns (first person, 4 x 3 cells = 32 x 24 px)
def _star(d, cx, cy, ro, ri, n=8):
    pts = []
    for i in range(2 * n):
        a = i * math.pi / n
        rr = ro if i % 2 == 0 else ri
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) * 0.9))
    d.polygon(pts, fill=1)


def _hand(d, pts):
    d.polygon(pts, outline=1, fill=0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        for x in range(int(min(xs)), int(max(xs)) + 1):
            if (x + y) % 2 == 0 and d.im.getpixel((x, y)) == 0 and _inside(pts, x + 0.5, y + 0.5):
                d.point((x, y), fill=1)


def _inside(pts, x, y):
    ins = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            ins = not ins
        j = i
    return ins


def gun_art(kind):
    im = Image.new("1", (32, 24), 0)
    d = ImageDraw.Draw(im)
    flash = kind.endswith("flash")
    if kind.startswith("pistol"):
        _hand(d, [(7, 23), (10, 15), (21, 15), (24, 23)])
        d.rectangle((11, 9, 20, 15), outline=1, fill=0)          # slide
        d.line((12, 11, 19, 11), fill=1)
        d.rectangle((14, 5, 17, 9), outline=1, fill=0)           # barrel
        d.line((15, 6, 15, 8), fill=1)
        d.point((16, 4), fill=1)
        d.line((13, 18, 18, 18), fill=1)                         # fingers
        d.line((12, 20, 19, 20), fill=1)
        if flash:
            _star(d, 15.5, 2.5, 5.5, 2.2)
    else:
        pump = 3 if kind.endswith("pump") else 0
        _hand(d, [(4, 23), (8, 16 + pump), (23, 16 + pump), (27, 23)])
        d.rectangle((14, 5, 17, 17 + pump), outline=1, fill=0)   # barrel
        d.line((15, 6, 15, 15), fill=1)
        d.line((16, 6, 16, 15), fill=1)
        d.rectangle((9, 11 + pump, 22, 16 + pump), outline=1, fill=0)   # pump grip
        for xx in range(11, 22, 2):
            d.line((xx, 12 + pump, xx, 15 + pump), fill=1)
        if flash:
            _star(d, 15.5, 2.5, 7.5, 2.8, 10)
    return im


# ------------------------------------------------------------------ items (near 2x2 / far 1x1)
def item_art(kind, wc):
    S = wc * 8
    im = Image.new("1", (S, S), 0)
    d = ImageDraw.Draw(im)
    s = S / 16.0
    def R(x0, y0, x1, y1, **kw):
        d.rectangle((x0 * s, y0 * s, max(x0 * s, x1 * s - 1), max(y0 * s, y1 * s - 1)), **kw)
    if kind == "medkit":
        R(2, 6, 14, 15, outline=1, fill=0)
        R(7, 7.5, 9, 13.5, fill=1)
        R(4.5, 9.5, 11.5, 11.5, fill=1)
    elif kind == "stim":
        R(6, 5, 10, 14, outline=1, fill=0)
        R(7, 8, 9, 13, fill=1)
        R(5, 3, 11, 5, fill=1)
        R(7, 1, 9, 3, fill=1)
    elif kind == "clip":
        R(4, 4, 12, 15, outline=1, fill=0)
        for x in (5.5, 8, 10.5):
            R(x, 5.5, x + 1, 13, fill=1)
    elif kind == "shells":
        for x in (3, 7, 11):
            R(x, 6, x + 3, 14, outline=1, fill=0)
            R(x, 9, x + 3, 14, fill=1)
    elif kind == "key":
        d.ellipse((2 * s, 3 * s, 7 * s, 8 * s), outline=1)
        R(6, 5, 14, 7, fill=1)
        R(11, 7, 12.5, 10, fill=1)
        R(8.5, 7, 9.5, 9, fill=1)
        R(2, 10, 8, 14, outline=1, fill=0)
    elif kind == "shotgun":
        R(1, 9, 15, 11, fill=1)
        R(1, 11, 9, 12.5, fill=1)
        R(9, 11, 15, 14, outline=1, fill=0)
        R(5, 10, 8, 12, fill=0)
    return im


# ------------------------------------------------------------------ Doomguy face (16 x 16 px = 2 x 2 tiles)
def face_art(look, blood):
    im = Image.new("1", (16, 16), 0)
    d = ImageDraw.Draw(im)
    dead = look == "dead"
    d.ellipse((2, 2, 13, 14), outline=1, fill=0)                       # head
    d.rectangle((3, 1, 12, 4), fill=1)                                  # hair
    d.point([(2, 4), (13, 4)], fill=1)
    ex = {"C": 0, "L": -1, "R": 1}.get(look, 0)
    if look == "ouch":
        d.line((4, 6, 6, 7), fill=1)
        d.line((9, 7, 11, 6), fill=1)
        d.ellipse((6, 10, 9, 13), fill=1)
    elif look == "grin":
        d.line((4, 5, 6, 6), fill=1)
        d.line((9, 6, 11, 5), fill=1)
        d.rectangle((4, 7, 6, 8), fill=1)
        d.rectangle((9, 7, 11, 8), fill=1)
        d.line((4, 10, 11, 10), fill=1)
        d.line((5, 11, 10, 11), fill=1)
        d.point([(6, 11), (8, 11)], fill=0)
    elif dead:
        d.line((4, 6, 6, 8), fill=1)
        d.line((6, 6, 4, 8), fill=1)
        d.line((9, 6, 11, 8), fill=1)
        d.line((11, 6, 9, 8), fill=1)
        d.line((5, 11, 10, 12), fill=1)
    else:
        d.rectangle((4 + ex, 6, 6 + ex, 7), fill=1)
        d.rectangle((9 + ex, 6, 11 + ex, 7), fill=1)
        d.point([(5 + ex, 6), (10 + ex, 6)], fill=0)
        d.line((6, 11, 9, 11), fill=1)
        d.point([(7, 9), (8, 9)], fill=1)
    if blood >= 1:
        for p in ((3, 8), (12, 9), (4, 12), (11, 5)):
            d.point(p, fill=1 if (p[0] + p[1]) % 2 else 0)
        d.line((3, 5, 3, 7), fill=1)
    if blood >= 2:
        d.line((12, 4, 12, 9), fill=1)
        d.line((7, 3, 8, 6), fill=1)
        d.point([(5, 10), (10, 10), (7, 12)], fill=0)
    return im


def hud_tile(kind):
    im = canvas(1, 1)
    px = im.load()
    d = ImageDraw.Draw(im)
    if kind == "bg":
        for y in range(8):
            for x in range(8):
                px[x, y] = 1 if (x + y) % 4 == 0 else 0
    elif kind == "top":
        d.line((0, 7, 7, 7), fill=1)
        d.line((0, 6, 7, 6), fill=0)
        d.line((0, 5, 7, 5), fill=1)
        for x in range(0, 8, 2):
            px[x, 3] = 1
    elif kind == "keyslot":
        d.rectangle((1, 1, 6, 6), outline=1)
    elif kind == "keyblue":
        d.rectangle((1, 1, 6, 6), outline=1, fill=1)
        d.rectangle((3, 3, 4, 4), fill=0)
    elif kind == "gun1":
        d.rectangle((1, 2, 6, 3), fill=1)
        d.rectangle((1, 4, 3, 6), fill=1)
    elif kind == "gun2":
        d.rectangle((0, 2, 7, 3), fill=1)
        d.rectangle((0, 3, 4, 5), fill=1)
        d.rectangle((5, 4, 7, 6), outline=1)
    elif kind == "gun1_on":
        d.rectangle((0, 0, 7, 7), outline=1)
        d.rectangle((1, 2, 6, 3), fill=1)
        d.rectangle((1, 4, 3, 6), fill=1)
    elif kind == "gun2_on":
        d.rectangle((0, 0, 7, 7), outline=1)
        d.rectangle((1, 2, 6, 3), fill=1)
        d.rectangle((1, 3, 4, 5), fill=1)
    elif kind == "ammoicon":
        d.rectangle((2, 1, 5, 6), outline=1)
        d.rectangle((3, 2, 4, 5), fill=1)
    elif kind == "heart":
        d.rectangle((2, 1, 5, 6), fill=1)
        d.rectangle((1, 3, 6, 4), fill=1)
        d.rectangle((3, 2, 4, 5), fill=0)
        d.rectangle((2, 3, 5, 4), fill=1)
    elif kind == "dash":
        d.line((0, 3, 7, 3), fill=1)
    return im
