"""Exhibition-1 machine as DOOM8 v3 sees it through the ports: a model of the contract (DL-007, DL-013, DL-020,
DL-022, DL-028, DL-032), not of the game. Used by run_doom8v3.py and tools/profile_mix.py.

Video card: VADDR_L 0x00, VADDR_H 0x01, VDATA 0x02 (VADDR + 1 after each write), VCTRL 0x03 (b0 display enable,
b2 palette mode); 64 KB video address space with random contents at power-on: characters row x 64 + col, attributes
0x0800 (b3-0 foreground, b7-4 background), registers 0x1000-0x1003 (alias every 4 up to 0x1FFF), palette
0x2000-0x2FFF (RGB332), font 0x8000 + page x 2048 + char x 8 + line (bit 7 = left pixel); 40 x 30 cells shown,
ROWOFF / COLOFF wrap mod 32 rows / 64 columns.
Timing (steps of the 4 MHz clock): one line = 32 us = 128 steps, 525 lines a frame, VBLANK in lines 480-524. A VDATA
write sets VBUSY; the card performs it in blanking: with the display on, one write per line during lines 0-479 (it
ends 21 steps after the next line starts, about 31,000 writes/s) and 21 steps (8 cells, 5.12 us) in vertical
blanking or with the display off. Writes to VADDR / VCTRL take effect at once (their latches load while VBUSY is 0).
STATUS 0x07: b2 VBLANK, b4 VBUSY, b7 BUSY (= VBUSY; TXBUSY stays 0 with the ESP32 unplugged unless esp32=True).
JOY 0x0A / JOY2 0x0D: b0 up b1 down b2 left b3 right b4 fire, active low, b5-b7 read 1. TONE 0x0C: reload value N.
SOUND 0x0B: b0 beeper, b1 tone on (DL-032), b2-b7 reserved; both bits cleared at power-on (RESET); the TONE latch
has random contents at power-on.
The read strobes decode port bits 2-0 only (DL-018): a read of a port with no device is a violation.

Rules checked (Card.violations): a write to ports 0-3 while BUSY; VCTRL reserved bits (b1, b3-b7) set; a write to a
port with no device; a read of a port with no device; SOUND reserved bits (b2-b7) set; the tone switched on
before TONE was written since power-on; the display switched on before the palette entries and font
glyphs it shows were written since power-on (checked again for every picture rendered from a snapshot).

joy_cb(frame) returns the game's own input bits (b0 forward b1 back b2 left b3 right b4 fire b5 strafe / use
b6 weapon switch); Card.panels() turns them into the two panels' buttons the way readjoy (engine5.inc) reads them
back. A JOY read counts a frame.
"""
import random

import numpy as np

COLS, ROWS = 40, 30            # visible cells
LINE = 128                     # steps per line (32 us at 4 MHz)
LINES, VIS_LINES = 525, 480
WRITE = 21                     # steps per card write in blanking (8 cells of 640 ns)

KEY_FWD, KEY_BACK, KEY_L, KEY_R, KEY_FIRE, KEY_USE, KEY_SW = 1, 2, 4, 8, 16, 32, 64
READ_PORTS = {0x07: "STATUS", 0x0A: "JOY", 0x0D: "JOY2"}            # what the game may read (others: violation)
WRITE_PORTS = {0x00: "VADDR_L", 0x01: "VADDR_H", 0x02: "VDATA", 0x03: "VCTRL", 0x04: "DCMD", 0x05: "DARG",
               0x06: "DDATA", 0x08: "KROW", 0x0B: "SOUND", 0x0C: "TONE"}


def panels(keys):
    """Game input bits -> (JOY, JOY2) port values (active low, b5-b7 = 1)."""
    p1 = keys & (KEY_FWD | KEY_BACK | KEY_FIRE)
    p2 = 0
    if keys & KEY_USE:
        if keys & (KEY_L | KEY_R):
            p2 |= keys & (KEY_L | KEY_R)            # strafe: panel 2 left / right
        else:
            p2 |= 0x10                              # use: panel 2 fire
    else:
        p1 |= keys & (KEY_L | KEY_R)                # turn: panel 1 left / right
    if keys & KEY_SW:
        p2 |= 0x01                                  # weapon switch: panel 2 up
    return (~p1 & 0xFF) | 0xE0, (~p2 & 0xFF) | 0xE0


def rgb332(v):
    return ((v >> 5) * 255 // 7, ((v >> 2) & 7) * 255 // 7, (v & 3) * 255 // 3)


RGB = np.array([rgb332(v) for v in range(256)], np.uint8)


class Card:
    def __init__(self, joy_cb=None, clock=None, seed=1, esp32=False):
        self.rng = random.Random(seed)
        self.vmem = bytearray(self.rng.randrange(256) for _ in range(0x10000))
        self.written = bytearray(0x10000)           # 1 = written since power-on
        self.vaddr = self.rng.randrange(0x10000)
        self.vctrl = 0                              # cleared by RESET (DL-022)
        self.clock = clock or (lambda: 0)
        self.vbusy_until = 0
        self.esp32 = esp32
        self.txbusy_until = 0
        self.joy_cb = joy_cb
        self.frame_hook = None
        self.frame = 0
        self.keys = 0
        self.writes = 0                             # all port writes
        self.vram_writes = 0                        # character / attribute writes
        self.font_writes = 0
        self.vdata_writes = 0
        self.vreg_writes = 0                        # VADDR_L / VADDR_H / VCTRL
        self.version = 0                            # + 1 on every font, palette or register write
        self.tone = []                              # TONE writes (frame, N)
        self.sound = 0                              # SOUND latch (b0 beeper, b1 tone on): cleared by RESET
        self.tone_n = None                          # TONE latch (None: random, never written)
        self.heard = []                             # (frame, N) for every frame in which the tone is on
        self.tone_on_frames = 0
        self.violations = []
        self.reads = {}

    # ---- timing
    def busy(self, t):
        return t < self.vbusy_until or (self.esp32 and t < self.txbusy_until)

    @staticmethod
    def vblank(t):
        return (t // LINE) % LINES >= VIS_LINES

    def done_at(self, t):
        if not self.vctrl & 1 or self.vblank(t):
            return t + WRITE
        return (t // LINE + 1) * LINE + WRITE       # one write per visible line, in its horizontal blanking

    def _bad(self, msg):
        if len(self.violations) < 50:
            self.violations.append(f"step {self.clock()}: {msg}")

    # ---- ports
    def rd(self, k):
        t = self.clock()
        self.reads[k] = self.reads.get(k, 0) + 1
        if k == 0x07:
            vb, tx = t < self.vbusy_until, self.esp32 and t < self.txbusy_until
            return (0x80 if (vb or tx) else 0) | (0x10 if vb else 0) | (4 if self.vblank(t) else 0) | (1 if tx else 0)
        if k == 0x0A:
            if self.sound & 2:
                self.tone_on_frames += 1
            self.frame += 1
            if self.frame_hook:
                self.frame_hook(self.frame)
            self.keys = self.joy_cb(self.frame) if self.joy_cb else 0
            return panels(self.keys)[0]
        if k == 0x0D:
            return panels(self.keys)[1]
        self._bad(f"read of port {k:#04x}, which has no device")
        return 0xFF

    def wr(self, k, v):
        t = self.clock()
        self.writes += 1
        if k not in WRITE_PORTS:
            self._bad(f"write {v:#04x} to port {k:#04x}, which has no device")
            return
        if k <= 3 and self.busy(t):
            self._bad(f"write to {WRITE_PORTS[k]} while BUSY")
        if self.esp32 and k <= 6:
            self.txbusy_until = t + self.rng.randrange(10, 60)
        if k == 0:
            self.vaddr = (self.vaddr & 0xFF00) | v
            self.vreg_writes += 1
        elif k == 1:
            self.vaddr = (v << 8) | (self.vaddr & 0xFF)
            self.vreg_writes += 1
        elif k == 2:
            self.store(self.vaddr, v)
            self.vaddr = (self.vaddr + 1) & 0xFFFF
            self.vbusy_until = self.done_at(t)
            self.vdata_writes += 1
        elif k == 3:
            self.vreg_writes += 1
            if v & 0xFA:
                self._bad(f"VCTRL {v:#04x}: reserved bits set")
            if v & 1 and not self.vctrl & 1:
                self.vctrl = v
                for p in self.unwritten_shown():
                    self._bad(f"display on while {p}")
            self.vctrl = v
        elif k == 0x0C:
            self.tone.append((self.frame, v))
            self.tone_n = v
        elif k == 0x0B:
            if v & 0xFC:
                self._bad(f"SOUND {v:#04x}: reserved bits set")
            if v & 2 and self.tone_n is None:
                self._bad("tone switched on before TONE was written")
            self.sound = v
            if v & 2:
                self.heard.append((self.frame, self.tone_n))

    def store(self, a, v):
        if a >= 0x8000:
            self.font_writes += 1
            self.version += 1
        elif a < 0x1000:
            self.vram_writes += 1
        elif a < 0x2000:
            a = 0x1000 | (a & 3)
            self.version += 1
        elif a < 0x3000:
            self.version += 1
        else:
            self._bad(f"VDATA write to {a:#06x} (no memory there)")
            return
        self.vmem[a] = v
        self.written[a] = 1

    # ---- picture
    def regs(self):
        return tuple(self.vmem[0x1000:0x1004])

    def cells(self, vmem=None):
        """(chars, attrs) of the 40 x 30 visible cells, after ROWOFF / COLOFF."""
        vm = np.frombuffer(bytes(vmem if vmem is not None else self.vmem), np.uint8)
        rowoff, coloff = int(vm[0x1000]) & 31, int(vm[0x1001]) & 63
        r = (rowoff + np.arange(ROWS)) % 32
        c = (coloff + np.arange(COLS)) % 64
        idx = r[:, None] * 64 + c[None, :]
        return vm[idx], vm[0x0800 + idx]

    def unwritten_shown(self, vmem=None, written=None):
        """What the display would show that was never written: palette entries, glyph rows, cells."""
        vm = bytes(vmem if vmem is not None else self.vmem)
        wr = bytes(written if written is not None else self.written)
        out = []
        if not all(wr[0x1000:0x1004]):
            out.append("ROWOFF / COLOFF / FONTPAGE / PALBANK not all written")
        ch, at = self.cells(vm)
        rowoff, coloff = vm[0x1000] & 31, vm[0x1001] & 63
        cells = [((rowoff + r) % 32) * 64 + (coloff + c) % 64 for r in range(ROWS) for c in range(COLS)]
        if not all(wr[a] and wr[0x800 + a] for a in cells):
            out.append("visible characters / attributes not all written")
        page, bank = vm[0x1002] & 15, vm[0x1003]
        attrs = {int(x) for x in at.flat}
        pal = {0x2000 + bank * 16 + (x & 15) for x in attrs} | {0x2000 + bank * 16 + (x >> 4) for x in attrs}
        if self.vctrl & 4:
            out.append("per-scanline palette mode (not used by the game)")
        elif not all(wr[a] for a in pal):
            out.append(f"palette entries shown but not written: {sorted(hex(a) for a in pal if not wr[a])[:4]}")
        glyphs = {int(x) for x in ch.flat}
        missing = [g for g in glyphs if not all(wr[0x8000 + page * 2048 + g * 8:0x8000 + page * 2048 + g * 8 + 8])]
        if missing:
            out.append(f"glyphs shown but not written to font page {page}: {sorted(missing)[:8]}")
        return out

    def picture(self, vmem=None, vctrl=None):
        """320 x 240 RGB array of what the card shows (black with the display off)."""
        vm = bytes(vmem if vmem is not None else self.vmem)
        vctrl = self.vctrl if vctrl is None else vctrl
        if not vctrl & 1:
            return np.zeros((ROWS * 8, COLS * 8, 3), np.uint8)
        ch, at = self.cells(vm)
        a = np.frombuffer(vm, np.uint8)
        page, bank = int(a[0x1002]) & 15, int(a[0x1003])
        font = a[0x8000 + page * 2048:0x8000 + page * 2048 + 2048].reshape(256, 8)
        bits = np.unpackbits(font[:, :, None], axis=2)                       # (256, 8 lines, 8 px), bit 7 left
        px = bits[ch].transpose(0, 2, 1, 3).reshape(ROWS * 8, COLS * 8)     # 1 = foreground
        pal = a[0x2000 + bank * 16:0x2000 + bank * 16 + 16]
        fg = np.kron(pal[at & 15], np.ones((8, 8), np.uint8))
        bg = np.kron(pal[at >> 4], np.ones((8, 8), np.uint8))
        return RGB[np.where(px == 1, fg, bg)]
