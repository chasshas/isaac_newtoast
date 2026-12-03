"""Device model for DOOM8 v3 (ASSUMED video card, DL-006 not final) + PNG rendering from the UPLOADED font RAM.

Card: VADDR_L 0x00, VADDR_H 0x01, VDATA 0x02, VCTRL 0x03 (b0 display, b3 = font RAM selected), JOY 0x05,
STATUS 0x07 (b7 BUSY), TONE 0x0C. Text VRAM 64 x 19 cells (address = y*64 + x); font RAM 256 glyphs x 8 bytes
(address = glyph*8 + row, bit 7 = left pixel). No auto-increment. Pixels are exact; colour is only a display tint by glyph class.
"""
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

COLS, ROWS = 64, 19

TINT = {"blank": (0, 0, 0), "wall": (176, 112, 72), "floor": (96, 82, 66), "imp": (214, 126, 66), "fire": (255, 170, 40),
        "gun": (196, 196, 206), "face": (236, 186, 150), "digit": (236, 48, 36), "item": (90, 214, 130),
        "hud": (150, 150, 160), "text": (236, 236, 236)}


class Card:
    def __init__(self, joy_cb=None):
        self.vl = self.vh = self.vctrl = 0
        self.vram = bytearray(COLS * ROWS)
        self.font = bytearray(2048)
        self.writes = 0
        self.vram_writes = 0
        self.font_writes = 0
        self.polls = 0
        self.frame = 0
        self.tone = []            # (frame, value)
        self.joy_cb = joy_cb
        self.frame_hook = None

    def rd(self, k):
        if k == 0x07:
            self.polls += 1
            return 0x80 if self.polls % 4 == 0 else 0
        if k == 0x05:
            self.frame += 1
            if self.frame_hook:
                self.frame_hook(self.frame)
            return self.joy_cb(self.frame) if self.joy_cb else 0
        return 0

    def wr(self, k, v):
        self.writes += 1
        if k == 0:
            self.vl = v
        elif k == 1:
            self.vh = v
        elif k == 2:
            a = self.vh << 8 | self.vl
            if self.vctrl & 8:
                self.font[a & 0x7FF] = v
                self.font_writes += 1
            elif a < len(self.vram):
                self.vram[a] = v
                self.vram_writes += 1
        elif k == 3:
            self.vctrl = v
        elif k == 0x0C and v:
            self.tone.append((self.frame, v))


def glyph_image(font, g):
    return font[g * 8:g * 8 + 8]


def render(vram, font, classes_of, scale=2, tint=True):
    """vram: bytes 64x19; classes_of(glyph)->class name. Returns a PIL RGB image 512x152 * scale."""
    img = Image.new("RGB", (COLS * 8, ROWS * 8), (0, 0, 0))
    px = img.load()
    for r in range(ROWS):
        for c in range(COLS):
            g = vram[r * COLS + c]
            rows = font[g * 8:g * 8 + 8]
            col = TINT.get(classes_of(g), (220, 220, 220)) if tint else (255, 255, 255)
            for y in range(8):
                b = rows[y]
                for x in range(8):
                    if b & (0x80 >> x):
                        px[c * 8 + x, r * 8 + y] = col
    if scale != 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    return img
