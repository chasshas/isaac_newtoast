"""Render a 'screenshot' of tests/game_sim.asm running on the emulator.

Everything drawn comes from the real run: the VRAM writes the CPU made
(address = y*64 + x, data byte), the final register file, the fast-page
variables, the last executed instructions and the run statistics.
Output: build/screenshot_game_sim.png
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402
from tools.fontpath import dejavu  # noqa: E402

src = (ROOT / "tests/game_sim.asm").read_text(encoding="utf-8")
mem, lab, listing = d.assemble(src)
addr_text = {}
for line in listing:
    try:
        addr_text[int(line[:4], 16)] = line[12:].split(";")[0].strip()
    except ValueError:
        pass


class Dev:
    def __init__(self):
        self.joy = 0
        self.st = 0
        self.vaddr = 0
        self.vram = {}
        self.frames = []          # snapshot of VRAM after each VDATA write

    def rd(self, k):
        if k == 0x07:
            self.st += 1
            return 0x91 if self.st % 3 == 1 else 0x11
        if k == 0x05:
            self.joy += 1
            return 1 if self.joy <= 4 else 2
        return 0

    def wr(self, k, v):
        if k == 0x00:
            self.vaddr = (self.vaddr & 0xFF00) | v
        elif k == 0x01:
            self.vaddr = (self.vaddr & 0x00FF) | v << 8
        elif k == 0x02:
            self.vram[self.vaddr] = v
            self.frames.append(dict(self.vram))


dev = Dev()
cpu = d.CPU()
cpu.load(mem)
cpu.port_read, cpu.port_write = dev.rd, dev.wr
trace = []
while not cpu.halted and cpu.steps < 200000:
    pc = cpu.pc
    cpu.step()
    trace.append(pc)
trace = trace[-12:]

W, H = 1400, 860
img = Image.new("RGB", (W, H), (18, 20, 26))
g = ImageDraw.Draw(img)
F = dejavu("DejaVuSansMono.ttf")
f = ImageFont.truetype(F, 16)
fs = ImageFont.truetype(F, 14)
fb = ImageFont.truetype(F, 22)
GREEN, DIM, WHITE, YEL, RED = (90, 230, 120), (110, 120, 135), (230, 232, 236), (240, 200, 80), (240, 90, 90)

g.text((20, 14), "Isaac Newtoast ISA rev 4 - emulator run of tests/game_sim.asm", font=fb, fill=WHITE)
ok = cpu.pc == lab["pass"] + 2
g.text((20, 44), f"result: {'PASS' if ok else 'FAIL'}  (halted at {cpu.pc:04X}; pass = {lab['pass'] + 2:04X})",
       font=f, fill=GREEN if ok else RED)

# ---- text screen: 64 columns, show rows 0-15, cell 12x22
X0, Y0, CW, CH, COLS, ROWS = 20, 90, 12, 22, 64, 16
g.rectangle((X0 - 6, Y0 - 6, X0 + COLS * CW + 6, Y0 + ROWS * CH + 6), outline=(60, 70, 85), width=2)
g.text((X0, Y0 + ROWS * CH + 12), "video RAM as written by the CPU (address = y*64 + x), rows 0-15", font=fs, fill=DIM)
for y in range(ROWS):
    for x in range(COLS):
        if (x + y) % 2 == 0:
            g.rectangle((X0 + x * CW, Y0 + y * CH, X0 + x * CW + CW - 1, Y0 + y * CH + CH - 1), fill=(24, 27, 34))
last = max(dev.vram) if dev.vram else None
order = []
for fr in dev.frames:
    for a in fr:
        if a not in order:
            order.append(a)
for i, a in enumerate(order):
    y, x = divmod(a, 64)
    if y < ROWS:
        col = YEL if a == order[-1] else GREEN
        g.text((X0 + x * CW + 1, Y0 + y * CH + 1), chr(dev.vram[a]), font=f, fill=col)
        g.text((X0 + x * CW - 2, Y0 + y * CH - 10), str(i + 1), font=ImageFont.truetype(F, 9), fill=DIM)

# ---- right panel: registers + fast page
RX = 820
g.text((RX, 90), "registers (final)", font=f, fill=WHITE)
regs = [("A", cpu.A), ("R0", cpu.R[0]), ("R1", cpu.R[1]), ("R2", cpu.R[2]), ("R3", cpu.R[3])]
for i, (n, v) in enumerate(regs):
    g.text((RX + (i % 5) * 110, 116), f"{n:>2}={v:02X}", font=f, fill=GREEN)
g.text((RX, 140), f" X={cpu.R[5] << 8 | cpu.R[4]:04X}   Y={cpu.R[7] << 8 | cpu.R[6]:04X}   SP={cpu.SP:04X}   PC={cpu.pc:04X}",
       font=f, fill=GREEN)
g.text((RX, 164), f" Z={cpu.Z} C={cpu.C} N={cpu.N} I={cpu.I}", font=f, fill=GREEN)
g.text((RX, 200), "fast page variables", font=f, fill=WHITE)
for i, (n, a) in enumerate([("HEADX", 0xFF20), ("HEADY", 0xFF21), ("LEN", 0xFF22), ("FRAMES", 0xFF23), ("SVC", 0xFF24)]):
    g.text((RX + (i % 3) * 180, 226 + (i // 3) * 24), f"{n}={cpu.mem[a]}" + (f" ({cpu.mem[a]:#04x})" if n == "SVC" else ""),
           font=f, fill=GREEN)
g.text((RX, 290), "last instructions executed", font=f, fill=WHITE)
for i, pc in enumerate(trace):
    g.text((RX, 314 + i * 19), f"{pc:04X}  {addr_text.get(pc, '?')}", font=fs, fill=GREEN if i == len(trace) - 1 else DIM)

# ---- stats
SY = 620
stats = [
    f"instructions {cpu.steps:,}   clock steps {cpu.cycles:,}   time @ 4 MHz {cpu.cycles / 4e3:.3f} ms",
    f"VRAM writes {len(dev.frames)}   BUSY polls {dev.st}   joystick reads {dev.joy}   odd fetch {cpu.odd_fetch}   illegal {cpu.illegal}",
    "features in this run: CALLP page 0x80 (RAM), F1 flags, STATUS b7 BUSY + BMI, BEQF/BNEF/BRAF,",
    "                      DECR, ADDP, LDP, BHI/BLS, BRK #0x42 service code, ALIGN, fast page",
    "same program also matches the microcode model and the ROM-image pipeline model (tests/game_sim.py)",
]
for i, s in enumerate(stats):
    g.text((20, SY + 24 * i), s, font=f, fill=WHITE if i < 2 else DIM)
g.text((20, H - 30), "Rendered from the emulator state, not a photo of hardware. Path: 4 frames right, 5 down from (10,5); the demo does not erase the tail.",
       font=fs, fill=DIM)

out = ROOT / "build" / "screenshot_game_sim.png"
img.save(out)
print(out, "pass" if ok else "FAIL", len(dev.frames), "writes")
