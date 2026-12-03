"""Proof on a real program: examples/snake.f90 (NTF) vs tests/game_sim.asm (hand assembly).
Same device stubs, same joystick script. Compares VRAM/port writes and the final fast-page state, and
measures code size and instructions / clock steps per frame. Exit code = number of problems."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "compiler"))
import isaac_newtoast as d  # noqa: E402
import ntf  # noqa: E402


class Dev:
    """STATUS (0x07) reads BUSY on every 3rd read when busy=True; JOY (0x05): 4x right then down."""

    def __init__(self, busy=True):
        self.busy, self.joy_reads, self.status_reads, self.writes = busy, 0, 0, []
        self.joy_marks = []          # (instructions, clock steps) at each JOY read
        self.cpu = None

    def rd(self, k):
        if k == 0x07:
            self.status_reads += 1
            return 0x91 if self.busy and self.status_reads % 3 == 1 else 0x11
        if k == 0x05:
            self.joy_reads += 1
            self.joy_marks.append((self.cpu.steps, self.cpu.cycles))
            return 1 if self.joy_reads <= 4 else 2
        return 0

    def wr(self, k, v):
        self.writes.append((k, v))


def run_mem(mem, busy):
    dev = Dev(busy)
    cpu = d.CPU()
    cpu.load(mem)
    dev.cpu = cpu
    cpu.port_read, cpu.port_write = dev.rd, dev.wr
    cpu.run(500000)
    return cpu, dev


def per_frame(dev, cpu):
    m = dev.joy_marks + [(cpu.steps, cpu.cycles)]
    fr = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(m, m[1:])]
    mid = fr[1:-1]                      # steady-state frames (skip first and last)
    return len(fr), sum(x[0] for x in mid) / len(mid), sum(x[1] for x in mid) / len(mid), fr


def main(verbose=True):
    problems = []
    asm_mem, asm_lab, _ = d.assemble((ROOT / "tests/game_sim.asm").read_text())
    info = ntf.compile_and_assemble((ROOT / "examples/snake.f90").read_text(), "snake.f90")
    res = {}
    for busy in (True, False):
        ca, da = run_mem(asm_mem, busy)
        cf, df = run_mem(info["mem"], busy)
        if da.writes != df.writes:
            problems.append(f"VRAM/port writes differ (busy={busy}): asm {da.writes[:6]} fortran {df.writes[:6]}")
        for a, name in ((0xFF20, "HEADX"), (0xFF21, "HEADY"), (0xFF23, "FRAMES")):
            if ca.mem[a] != cf.mem[a]:
                problems.append(f"{name}: asm {ca.mem[a]} fortran {cf.mem[a]}")
        if not (ca.halted and cf.halted):
            problems.append("a program did not halt")
        res[busy] = (per_frame(da, ca), per_frame(df, cf), len(da.writes), ca, cf, da, df)
    # code size
    rom_f = [a for a in info["mem"] if a < 0x8000]
    f_total = len(info["mem"])
    f_logic = max(rom_f) + 1 - info["labels"]["ntf_start"]
    a_total = len(asm_mem)
    a_logic = (asm_lab["finish"] - asm_lab["start"]) + (max(a for a in asm_mem if a >= 0x8000) + 1 - 0x8000)
    out = [f"snake equality: VRAM/port writes {res[True][2]} equal = {not problems}",
           f"code size (bytes): asm game logic {a_logic} (image total {a_total}); Fortran logic {f_logic} "
           f"(image total {f_total}, includes the 8-byte vector stubs)"]
    for busy in (True, False):
        (n, ai, ac, _), (_, fi, fc, _), *_ = res[busy]
        out.append(f"steady-state frame, STATUS {'busy every 3rd read' if busy else 'never busy'}: "
                   f"asm {ai:.1f} instr / {ac:.1f} clock steps; Fortran {fi:.1f} instr / {fc:.1f} clock steps "
                   f"(x{fc / ac:.2f} steps)")
    if verbose:
        print("\n".join(out))
    print("PROBLEMS:", len(problems))
    for p in problems:
        print("  -", p)
    return problems, out


if __name__ == "__main__":
    sys.exit(len(main()[0]))
