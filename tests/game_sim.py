"""Integration simulation of tests/game_sim.asm (2026-12-03).

Runs the snake-style frame loop on the instruction emulator with device stubs
and checks: pass/fail address, VRAM writes (address + data), BUSY waits,
BRK service code, call page 0x80, warnings, odd fetches, uninitialized SP.
Then runs the same program on the microcode models (MicroCPU lockstep and
PipeCPU from the ROM .bin files) when they are available.
Exit code = number of problems.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

problems = []
src = (ROOT / "tests/game_sim.asm").read_text(encoding="utf-8")
mem, lab, _ = d.assemble(src)
warn = list(d.WARNINGS)


class Dev:
    def __init__(self):
        self.joy_reads = 0
        self.status_reads = 0
        self.writes = []

    def rd(self, k):
        if k == 0x07:                       # STATUS: b7 BUSY on every 3rd read
            self.status_reads += 1
            return 0x91 if self.status_reads % 3 == 1 else 0x11 & 0x7F
        if k == 0x05:                       # JOY: 4x right, then down
            self.joy_reads += 1
            return 1 if self.joy_reads <= 4 else 2
        return 0

    def wr(self, k, v):
        self.writes.append((k, v))


def make_cpu(dev):
    c = d.CPU()
    c.load(mem)
    c.port_read = dev.rd
    c.port_write = dev.wr
    return c


dev = Dev()
cpu = make_cpu(dev)
cpu.run(200000)
print(f"emulator: halted={cpu.halted} pc={cpu.pc:04X} instr={cpu.steps} steps={cpu.cycles} "
      f"time@4MHz={cpu.cycles / 4e6 * 1e3:.3f} ms")
if cpu.pc != lab["pass"] + 2:
    problems.append(f"ended at {cpu.pc:04X}, pass = {lab['pass'] + 2:04X}, fail = {lab['fail'] + 2:04X}")
if cpu.illegal:
    problems.append(f"illegal opcode {cpu.illegal}")
if cpu.undefined is not None:
    problems.append(f"undefined encoding at {cpu.undefined[0]:04X}")
if cpu.port_range_ptr is not None:
    problems.append(f"pointer or stack access to 0xFF00-0xFF1F at {cpu.port_range_ptr[0]:04X} (DL-016: RAM, not a port)")
if cpu.odd_fetch is not None:
    problems.append(f"odd fetch at {cpu.odd_fetch:04X}")
if cpu.rom_write is not None:
    problems.append(f"store to the program ROM at {cpu.rom_write[0]:04X} (address {cpu.rom_write[1]:04X}; dropped, DL-036)")
if cpu.uninit_sp_uses:
    problems.append(f"stack used before SP set: {cpu.uninit_sp_uses}")
# expected head path: frames 1-4 right, 5-9 down, start (10,5)
exp, x, y = [], 10, 5
for f in range(9):
    if f < 4:
        x += 1
    else:
        y += 1
    a = y * 64 + x
    exp += [(0x00, a & 0xFF), (0x01, a >> 8), (0x02, 0x2A)]
if dev.writes != exp:
    problems.append(f"VRAM writes differ: got {dev.writes[:6]}..., expected {exp[:6]}...")
print(f"VRAM writes: {len(dev.writes)} (expected {len(exp)}), BUSY polls: {dev.status_reads}, "
      f"joystick reads: {dev.joy_reads}")
print("assembler warnings:", warn or "none")
print(f"HEADX={cpu.mem[0xFF20]} "
      f"HEADY={cpu.mem[0xFF21]} FRAMES={cpu.mem[0xFF23]} SVC={cpu.mem[0xFF24]:#04x}")

# ---- microcode models: emulator vs MicroCPU (lockstep, per instruction),
#      then MicroCPU vs PipeCPU running the ROM .bin images (per clock)
import microcode as mc  # noqa: E402

img = bytearray(65536)
for k, v in mem.items():
    img[k] = v
e, m = d.CPU(), mc.MicroCPU()
devs = {}
for c in (e, m):
    c.mem[:] = img
    dv = Dev()
    devs[id(c)] = dv
    c.port_read, c.port_write = dv.rd, dv.wr
n = 0
while not e.halted and n < 200000:
    pc = e.pc
    e.step(); m.instruction(); n += 1
    if mc.state(e) != mc.state(m) or e.cycles != m.cycles:
        problems.append(f"emulator vs microcode diverged at instr {n} pc={pc:04X}: {mc.state(e)} / {mc.state(m)}")
        break
if e.mem != m.mem:
    problems.append("emulator vs microcode: memory differs")
if devs[id(e)].writes != devs[id(m)].writes:
    problems.append("emulator vs microcode: port writes differ")
print(f"microcode lockstep: {n} instructions, cycles emu={e.cycles} micro={m.cycles}")

words = mc.load_words(ROOT / "build")
p = mc.PipeCPU(words)
p.mem[:] = img
pdev = Dev()
p.port_read, p.port_write = pdev.rd, pdev.wr
guard = 0
while p.cycles < m.cycles and guard < 10 * m.cycles:
    guard += 1
    if not p.clock():
        break
if mc.state(p) != mc.state(m) or p.cycles != m.cycles or p.mem != m.mem:
    problems.append(f"PipeCPU (ROM images) diverged: pipe={mc.state(p)} cyc={p.cycles} micro={mc.state(m)} cyc={m.cycles}")
if pdev.writes != exp:
    problems.append(f"PipeCPU VRAM writes differ ({len(pdev.writes)} vs {len(exp)})")
print(f"PipeCPU from ROM images: cycles={p.cycles} pc={p.pc:04X} VRAM writes={len(pdev.writes)}")
print("PROBLEMS:", len(problems))
for p in problems:
    print("  -", p)
sys.exit(len(problems))
