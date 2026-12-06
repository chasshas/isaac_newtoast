"""DOOM8 v3 data generator. Run before assembling doom8v3.asm. Writes (in this folder):
  font.inc     font RAM images (A1/A2 = level wall sets, AT = text set, B = game tiles); 8 bytes/glyph, bit 7 = left pixel
  glyphs.inc   glyph-number EQUs (HUD, fill, ...) used by the CPU code
  sprites.inc  sprite descriptors + pointer tables, face/digit tables, GTAB1/GTAB2
  tables.inc   ray tables (per angle, per column: ray dir x/y, delta dist x/y), trig, quarter squares, distance tables
  levels.inc   2 maps + thing lists + strings (text-set glyph numbers)
Also importable: python reference ray caster (refcast) that mirrors the CPU's integer arithmetic exactly.
"""
import math
from pathlib import Path

import glyphs_v3 as G
import art_v3 as A

HERE = Path(__file__).resolve().parent
NANG, NCOL = 64, 20    # 20 ray columns x 2 cells = the 40 visible columns of the video card (DL-029)
RAYROW = 128           # bytes per angle in RAYT (NCOL x 4 used, the rest 0): the CPU finds an angle's row at ANG x 128
RD_SCALE = 80          # ray direction scale (int8)
COSS = 64              # trig scale (movement 64/256 cell per frame, projection)

# --------------------------------------------------------------------------- levels
CELLCH = {"#": 1, "T": 2, "X": 3, "D": 4, "B": 5}
ITEMCH = {"m": 0, "s": 1, "a": 2, "h": 3, "k": 4, "g": 5}
LEVELS = [
    dict(name="E1M1", wall="brick", start=(1, 1), angle=0, map="""\
################
#P.....#.......#
#......#...i...#
#..a...D.......#
#......#.....s.#
###D#####D######
#.....#........#
#.g...#...i....#
#.....D........#
#..i..#......m.#
#.....#........#
###D#####D######
#..............#
#...i.........i#
#..h...........#
########X#######""".splitlines()),
    dict(name="E1M2", wall="tech", start=(1, 1), angle=0, map="""\
TTTTTTTTTTTTTTTT
TP.....T.......T
T......T...i...T
T..h...D.......T
T......T.....s.T
TTTDTTTTTTTDTTTT
T....T.........T
T.i..T....i....T
T....D......m..T
T..a.T.........T
T....T.....k...T
TTTTTTTTTTTTBTTT
T..............T
T..i.......i...T
T..............T
TTTTTTTTTXTTTTTT""".splitlines()),
]


def parse_level(lv):
    rows = lv["map"]
    assert len(rows) == 16 and all(len(r) == 16 for r in rows), lv["name"]
    cells, things = [], []
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            cells.append(CELLCH.get(ch, 0))
            if ch == "i":
                things.append((1, x * 8 + 4, y * 8 + 4, 1))
            elif ch in ITEMCH:
                things.append((2, x * 8 + 4, y * 8 + 4, ITEMCH[ch]))
    return cells, things


# --------------------------------------------------------------------------- tables
def r_i8(v):
    return int(round(v))


def trig_tables():
    cos = [r_i8(COSS * math.cos(2 * math.pi * a / NANG)) & 0xFF for a in range(NANG)]
    sin = [r_i8(COSS * math.sin(2 * math.pi * a / NANG)) & 0xFF for a in range(NANG)]
    return cos, sin


def s8(b):
    return b - 256 if b >= 128 else b


def ray_tables():
    rt = []
    for a in range(NANG):
        th = 2 * math.pi * a / NANG
        cs, sn = math.cos(th), math.sin(th)
        rdx, rdy, ddx, ddy = [], [], [], []
        for c in range(NCOL):
            cam = (2 * c + 1) / NCOL - 1.0
            x = cs - sn * cam
            y = sn + cs * cam
            xi, yi = r_i8(RD_SCALE * x), r_i8(RD_SCALE * y)
            rdx.append(xi & 0xFF)
            rdy.append(yi & 0xFF)
            ddx.append(min(255, r_i8(8 * RD_SCALE / abs(xi))) if abs(xi) > 2 else 255)
            ddy.append(min(255, r_i8(8 * RD_SCALE / abs(yi))) if abs(yi) > 2 else 255)
        rt.append([v for c in range(NCOL) for v in (rdx[c], rdy[c], ddx[c], ddy[c])])
    return rt


def sq_tables():
    sq = [n * n // 4 for n in range(512)]
    return [v & 0xFF for v in sq], [v >> 8 for v in sq]


def slt():
    return [r_i8(s8(i) * 0.8) & 0xFF for i in range(256)]


def wh():       # t (1/8 cell) -> wall half height in rows 1..8
    return [8 if t < 10 else max(1, min(8, r_i8(80.0 / t))) for t in range(256)]


def dband():
    out = []
    for t in range(256):
        out.append(0 if t < 14 else 1 if t < 28 else 2 if t < 52 else 3)
    return out


def rec():      # depth (1/8 cell) -> 640 / depth (clamped), sx offset = lat * rec >> 5 = 20 cells per unit of lat / depth
    return [255 if d < 3 else min(255, r_i8(640.0 / d)) for d in range(256)]


# --------------------------------------------------------------------------- python reference of the CPU ray caster
TABLES = {}


def init_ref():
    TABLES["ray"] = ray_tables()
    TABLES["slt"] = slt()
    TABLES["wh"] = wh()
    TABLES["band"] = dband()
    TABLES["gt"] = {lv: G.level_wall_set(lv)[0] for lv in (1, 2)}


def refcast(px, py, ang, cells, level, col):
    """px,py = 16-bit 8.8 positions. Returns (hh, ga, gb, t) for one column, same integer maths as the asm."""
    if not TABLES:
        init_ref()
    rt = TABLES["ray"][ang]
    rdx, rdy, ddx, ddy = s8(rt[4 * col]), s8(rt[4 * col + 1]), rt[4 * col + 2], rt[4 * col + 3]
    pxl, pyl = px & 0xFF, py & 0xFF
    idx = (py >> 8) * 16 + (px >> 8)
    stepx = 1 if rdx >= 0 else -1
    stepy = 16 if rdy >= 0 else -16
    dx = (pxl ^ 0xFF) if rdx >= 0 else pxl
    dy = (pyl ^ 0xFF) if rdy >= 0 else pyl
    sx = (dx * ddx) >> 8
    sy = (dy * ddy) >> 8
    while True:
        if sx < sy:
            t = sx
            sx = min(255, sx + ddx)
            idx = (idx + stepx) & 0xFF
            side = 0
        else:
            t = sy
            sy = min(255, sy + ddy)
            idx = (idx + stepy) & 0xFF
            side = 1
        if cells[idx]:
            break
    cell = cells[idx]
    if side == 0:
        base, sl = pyl, TABLES["slt"][rdy & 0xFF]
    else:
        base, sl = pxl, TABLES["slt"][rdx & 0xFF]
    S = (t * s8(sl)) & 0xFFFF
    wp = (base + ((S >> 1) & 0xFF)) & 0xFF
    u = (wp >> 5) & 1
    L = min(3, TABLES["band"][t] + side)
    gt = TABLES["gt"][level]
    return TABLES["wh"][t], gt[(cell, u, 0, L)], gt[(cell, u, 1, L)], t, side, cell, u


# --------------------------------------------------------------------------- output helpers
def db(vals, per=16):
    lines = []
    for i in range(0, len(vals), per):
        lines.append("        DB " + ",".join(str(v) for v in vals[i:i + per]))
    return lines


def main():
    o = G.build()
    B = o["B"]
    out_font = ["; generated by gen_v3.py - font RAM images, 8 bytes per glyph (bit 7 = leftmost pixel)",
                "; FONT_A1/A2/AT = glyphs 0..48 (glyph 0 blank), FONT_B = glyphs 49..254"]
    walls = {}
    for lv in (1, 2):
        gt, reg = G.level_wall_set(lv)
        walls[lv] = (gt, reg)
        out_font += [f"FONT_A{lv}:"] + db(list(bytes(8) + reg.blob()), 8)
    tg, treg = G.text_set()
    out_font += ["FONT_AT:"] + db(list(bytes(8) + treg.blob()), 8)
    out_font += ["FONT_B:"] + db(list(B.blob()), 8)
    (HERE / "font.inc").write_text("\n".join(out_font) + "\n", newline="\n")

    # glyph classes for the PC renderer's display tint (never part of the card)
    cls = {0: "blank", **B.classes()}
    classes = {"A1": {0: "blank", **walls[1][1].classes()}, "A2": {0: "blank", **walls[2][1].classes()},
               "AT": {0: "blank", **treg.classes()}, "B": cls}

    ge = ["; generated by gen_v3.py - glyph numbers"]
    for k, v in o["hud"].items():
        ge.append(f"G_{k.upper()} EQU {v}")
    ge.append(f"G_PCT_T EQU {o['pct'][0]}")
    ge.append(f"G_PCT_B EQU {o['pct'][1]}")
    ge.append(f"A_GLYPHS EQU {G.A_N + 1}")
    ge.append(f"B_FIRST EQU {G.B_FIRST}")
    ge.append(f"B_GLYPHS EQU {255 - G.B_FIRST}")
    (HERE / "glyphs.inc").write_text("\n".join(ge) + "\n", newline="\n")

    sp = ["; generated by gen_v3.py - sprites: descriptor = DB w, h, w/2, then glyph per cell (0 = transparent)"]
    def desc(label, grid):
        h, w = len(grid), len(grid[0])
        vals = [w, h, w // 2] + [g for row in grid for g in row]
        return [f"{label}:"] + db(vals, 16)
    names = {}
    def reg_desc(label, grid):
        key = tuple(tuple(r) for r in grid)
        if key in names:
            return names[key]
        names[key] = label
        sp.extend(desc(label, grid))
        return label
    imp_ptr = []
    for f in range(8):
        for s in range(4):
            if s == 3:
                imp_ptr.append(imp_ptr[-1])
            else:
                imp_ptr.append(reg_desc(f"imp_{f}_{s}", o["imp"][(s, f)]))
    item_ptr = [reg_desc(f"item_{i}", o["items"][i]) for i in range(6)]
    fb_ptr = [reg_desc("fb_ball0", o["fire"]["ball0"]), reg_desc("fb_ball1", o["fire"]["ball1"]),
              reg_desc("fb_boom0", o["fire"]["boom0"]), reg_desc("fb_boom1", o["fire"]["boom1"])]
    gun_ptr = [reg_desc("gun_p_idle", o["guns"]["pistol_idle"]), reg_desc("gun_p_flash", o["guns"]["pistol_flash"]),
               reg_desc("gun_p_idle", o["guns"]["pistol_idle"]),
               reg_desc("gun_s_idle", o["guns"]["shotgun_idle"]), reg_desc("gun_s_flash", o["guns"]["shotgun_flash"]),
               reg_desc("gun_s_pump", o["guns"]["shotgun_pump"])]
    sp += ["        ALIGN 2", "IMPT:"] + [f"        DW {p}" for p in imp_ptr]
    sp += ["ITEMT:"] + [f"        DW {p}" for p in item_ptr]
    sp += ["FBT:"] + [f"        DW {p}" for p in fb_ptr]
    sp += ["GUNT:"] + [f"        DW {p}" for p in gun_ptr]
    faces = [g for f in o["faces"] for g in f]
    sp += ["FACEG:"] + db(faces, 4)
    sp += ["        ALIGN 16", "DIGT:"] + db([t for t, b in o["dig"]], 10) + ["        ALIGN 16", "DIGB:"] + db([b for t, b in o["dig"]], 10)
    sp += ["        ALIGN 8", "FILLC:"] + db([c for c, f in o["fill"]], 8) + ["        ALIGN 8", "FILLF:"] + db([f for c, f in o["fill"]], 8)
    for lv in (1, 2):
        gt = walls[lv][0]
        arr = [0] * 256
        for (cell, u, v, L), g in gt.items():
            arr[(cell << 5) | (u << 4) | (v << 3) | L] = g
        sp += ["        ALIGN 256", f"GTAB{lv}:"] + db(arr, 16)
    (HERE / "sprites.inc").write_text("\n".join(sp) + "\n", newline="\n")

    t = ["; generated by gen_v3.py - tables", "        ORG RAYT_ORG", "RAYT:"]
    for a, row in enumerate(ray_tables()):
        t += db(row + [0] * (RAYROW - len(row)), 32)
    lo, hi = sq_tables()
    t += ["        ORG SQ_ORG", "SQLO:"] + db(lo, 16) + ["SQHI:"] + db(hi, 16)
    cos, sin = trig_tables()
    t += ["        ORG MISC_ORG", "        ALIGN 256", "WHT:"] + db(wh(), 16) + ["DBANDT:"] + db(dband(), 16)
    t += ["RECT:"] + db(rec(), 16) + ["SLTT:"] + db(slt(), 16)
    t += ["COST:"] + db(cos, 16) + ["SINT:"] + db(sin, 16)
    drow = [7, 6, 5, 4, 3, 2, 1, 0, 0, 1, 2, 3, 4, 5, 6, 7]
    t += ["DROW:"] + db(drow, 16)
    # imp scale by wall half-height (0..8): near -> far; sprite rows scale from hh
    t += ["IMPSC:"] + db([2, 2, 2, 1, 1, 0, 0, 0, 0], 9)
    (HERE / "tables.inc").write_text("\n".join(t) + "\n", newline="\n")

    lev = ["; generated by gen_v3.py - levels", "        ALIGN 256", "LEVTAB:"]
    for i, lv in enumerate(LEVELS, 1):
        cells, things = parse_level(lv)
        sx, sy = lv["start"]
        lev += [f"        DW MAP{i}, THINGS{i}, FONT_A{i}",
                f"        DB {len(things)},{sx},{sy},{lv['angle']},hi(GTAB{i}),{sum(1 for t_ in things if t_[0] == 1)},{sum(1 for t_ in things if t_[0] == 2)},0,0,0"]
    for i, lv in enumerate(LEVELS, 1):
        cells, things = parse_level(lv)
        sx, sy = lv["start"]
        lev += [f"MAP{i}:"] + db(cells, 16) + [f"THINGS{i}:"]
        for (k, x, y, st) in things:
            lev.append(f"        DB {k},{x},{y},{st}")
    # strings: text-set glyph numbers, 0-terminated
    def S(txt):
        return [0 if ch == " " else tg[ch] for ch in txt]
    strings = {"s_finished": "LEVEL COMPLETE!", "s_kills": "KILLS", "s_items": "ITEMS", "s_time": "TIME",
               "s_died": "YOU DIED", "s_end": "THE END", "s_next": "ENTERING NEXT MAP", "s_title": "DOOM8 E1M1",
               "s_e1m1": "E1M1", "s_e1m2": "E1M2", "s_ready": "GET PSYCHED", "s_pct": "%", "s_colon": ":"}
    for k, v in strings.items():
        lev += [f"{k}:"] + db(S(v) + [255], 24)       # 255 terminates (glyph 255 is never a character)
    lev += ["TG_DIGITS:"] + db([tg[c] for c in "0123456789"], 10)
    (HERE / "levels.inc").write_text("\n".join(lev) + "\n", newline="\n")
    print("generated; region B tiles", len(B.tiles), "/", 255 - G.B_FIRST + 1 - 1, "walls", {k: len(v[1].tiles) for k, v in walls.items()}, "text", len(treg.tiles))
    return classes


if __name__ == "__main__":
    main()
