"""Glyph allocation for DOOM8 v3: turns art_v3 images into the 256-glyph font RAM contents.

Glyph 0 = blank/transparent. Region A (glyphs 1..A_N) = per-level wall set; it is overwritten by the
text set on intermission / death screens. Region B (A_N+1 .. 254) = game tiles. Glyph 255 unused.
"""
import art_v3 as A

A_N = 48
B_FIRST = A_N + 1
BLANK = bytes(8)


def tiles(im):
    w, h = im.size[0] // 8, im.size[1] // 8
    px = im.load()
    return [[bytes(sum(px[tx * 8 + x, ty * 8 + y] << (7 - x) for x in range(8)) for y in range(8)) for tx in range(w)]
            for ty in range(h)]


class Region:
    def __init__(self, first, last, name):
        self.first, self.last, self.name = first, last, name
        self.tiles = []              # index -> bytes
        self.cls = []
        self.index = {}

    def add(self, tile, cls):
        if not any(tile):
            return 0
        if tile in self.index:
            return self.first + self.index[tile]
        gid = self.first + len(self.tiles)
        assert gid <= self.last, f"region {self.name} overflow at {cls}: {len(self.tiles)} tiles"
        self.index[tile] = len(self.tiles)
        self.tiles.append(tile)
        self.cls.append(cls)
        return gid

    def grid(self, im, cls):
        return [[self.add(t, cls) for t in row] for row in tiles(im)]

    def blob(self):
        out = b"".join(self.tiles)
        return out.ljust((self.last - self.first + 1) * 8, b"\0")

    def classes(self):
        return {self.first + i: c for i, c in enumerate(self.cls)}


SHADES = 4
# near -> far
IMP_SCALES = [(3, 5), (2, 3), (1, 2)]
IMP_POSE_FOR_SCALE = {      # state-frame index -> pose drawn at that scale
    0: ["walkA", "walkB", "atk1", "atk2", "pain", "die1", "die2", "corpse"],
    1: ["walkA", "walkB", "atk1", "atk1", "pain", "die2", "die2", "corpse"],
    2: ["walkA", "walkA", "atk1", "atk1", "pain", "die2", "die2", "corpse"],
}
ITEMS = ["medkit", "stim", "clip", "shells", "key", "shotgun"]
FACES = [(look, b) for b in range(3) for look in ("L", "C", "R")] + [("ouch", 0), ("grin", 0), ("dead", 0)]


def level_wall_set(level):
    """Return Region A for a level: dict (cell, u, v, shade) -> glyph, and the Region."""
    kinds = {1: [1, 3, 4, 6, 7], 2: [2, 3, 4, 5, 6, 7]}[level]
    reg = Region(1, A_N, f"A{level}")
    gt = {}
    for cell in kinds:
        k = A.WALL_KINDS[cell]
        for u in (0, 1):
            for v in (0, 1):
                for L in range(SHADES):
                    gt[(cell, u, v, L)] = reg.add(tiles(A.wall_tile(k, u, v, L))[0][0], "wall")
    return gt, reg


def text_set():
    reg = Region(1, A_N, "text")
    gl = {}
    for ch in A.TEXT_CHARS:
        gl[ch] = reg.add(tiles(A.text_tile5(ch))[0][0], "text")
    return gl, reg


def build():
    out = {}
    B = Region(B_FIRST, 254, "B")
    out["B"] = B
    out["fill"] = [(B.grid(A.floor_ceil("ceil", d), "floor")[0][0], B.grid(A.floor_ceil("floor", d), "floor")[0][0]) for d in range(8)]
    out["hud"] = {k: B.grid(A.hud_tile(k), "hud")[0][0] for k in
                  ["bg", "top", "keyslot", "keyblue", "gun1", "gun2", "gun1_on", "gun2_on", "ammoicon", "heart", "dash"]}
    out["dig"] = []
    for dgt in range(10):
        g = B.grid(A.big_digit(dgt), "digit")
        out["dig"].append((g[0][0], g[1][0]))
    g = B.grid(A.big_pct(), "digit")
    out["pct"] = (g[0][0], g[1][0])
    out["faces"] = []
    for look, b in FACES:
        g = B.grid(A.face_art(look, b), "face")
        out["faces"].append([g[0][0], g[0][1], g[1][0], g[1][1]])
    out["imp"] = {}
    for si in (1, 2, 0):
        wc, hc = IMP_SCALES[si]
        for fi in range(8):
            if si == 0 and fi >= 6:          # near corpses reuse the mid-size art (flat on the floor anyway)
                out["imp"][(0, fi)] = out["imp"][(1, fi)]
                continue
            out["imp"][(si, fi)] = B.grid(A.imp_art(IMP_POSE_FOR_SCALE[si][fi], wc, hc), "imp")
    out["fire"] = {"ball0": B.grid(A.fireball_art("ball", 2, 2), "fire"), "ball1": B.grid(A.fireball_art("ball", 1, 1), "fire"),
                   "boom0": B.grid(A.fireball_art("boom", 2, 2), "fire"), "boom1": B.grid(A.fireball_art("boom", 1, 1), "fire")}
    out["items"] = [B.grid(A.item_art(k, 1), "item") for k in ITEMS]
    out["guns"] = {}
    for k in ("pistol_idle", "pistol_flash", "shotgun_idle", "shotgun_flash", "shotgun_pump"):
        out["guns"][k] = B.grid(A.gun_art(k), "gun")
    return out


if __name__ == "__main__":
    o = build()
    B = o["B"]
    print("region B used", len(B.tiles), "of", B.last - B.first + 1)
    from collections import Counter
    print(Counter(B.cls))
    for lv in (1, 2):
        gt, reg = level_wall_set(lv)
        print("level", lv, "wall glyphs", len(reg.tiles), "of", A_N)
    gl, reg = text_set()
    print("text glyphs", len(reg.tiles))
