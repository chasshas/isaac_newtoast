"""Diagnostic programs: build, run on both CPU models, and prove they catch faults.

Programs (tests/diag/*.asm, ROM images at 0x0000, see tests/diag/README.md):
  cpu_selftest  every instruction form against values worked out from isaac_newtoast.isa
  memtest       ROM checksum, RAM address-in-address test, March C- on two data backgrounds
  apps          LFSR, sort, CRC-16, 16x16 multiply, 16/8 divide, decimal print; checked against Python

For each program this script
  1. builds it: a short branch that would straddle a 256-byte page gets a NOP in front
     (the source stays readable), writes build/diag/<name>.asm (padded), .lst and .bin
     (32 KB image of 0x0000-0x7FFF, unused bytes 0xFF = HLT);
  2. runs it on the emulator (isaac_newtoast.CPU) and on the pipeline model that runs the
     real microcode ROM images (microcode.PipeCPU), with RAM filled with random bytes as
     after power-up, and requires the same end state, memory and clock steps from both;
  3. checks the result (pass label, result bytes, Python reference values);
  4. with --faults (default in the loop): injects faults and requires the program to fail
     or hang on each one:
       cpu_selftest: every microcode control bit stuck at 0 and stuck at 1 (64 faults)
       memtest:      RAM stuck-at bits, address lines shorted or open, coupling, ROM bit flip
       apps:         ALU result faults in the emulator (carry chain, one adder bit)
Usage: python3 tests/diag/run_diag.py [--quick] [--no-faults] [program ...]
       python3 tests/diag/run_diag.py --explain ID    (cpu_selftest check id -> source line)
  --quick: memtest runs on the emulator only, without its fault list (the full memtest run
  takes about 4 minutes; tools/loop.sh uses --quick). cpu_selftest and apps run in full.
Exit code = number of failed checks."""
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402
import microcode as mc  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = ROOT / "build" / "diag"
ROM_END = 0x8000
STEP_LIMIT = 60_000_000
problems = []


def problem(msg):
    problems.append(msg)
    print("  PROBLEM:", msg)


# ---------------------------------------------------------------- build
def build(name, source=None, write=True):
    """Assemble with page padding. Returns (mem bytearray, labels, padded source lines)."""
    lines = (source if source is not None else (HERE / f"{name}.asm").read_text(encoding="utf-8")).splitlines()
    for _ in range(2000):
        try:
            mem_d, labels, listing = d.assemble("\n".join(lines), base_dir=HERE)
            break
        except d.AsmError as e:
            m = re.match(r"line (\d+): branch .* crosses page", str(e))
            if not m:
                raise
            i = int(m.group(1)) - 1
            lab = re.match(r"^(\s*[A-Za-z_.][\w.]*:)(.*)$", lines[i])
            if lab:   # keep the label on the NOP so it still names the next instruction
                lines[i:i + 1] = [lab.group(1), "        NOP", "        " + lab.group(2).strip()]
            else:
                lines.insert(i, "        NOP")
    else:
        raise RuntimeError(f"{name}: page padding did not converge")
    mem = bytearray(b"\xff" * 0x10000)
    for a, v in mem_d.items():
        mem[a] = v
    if any(a >= ROM_END for a in mem_d):
        raise RuntimeError(f"{name}: code or data outside the ROM (0x0000-0x7FFF)")
    if re.search(r"^ROMSUM\s+EQU\s+0x7FFE\b", "\n".join(lines), re.M):   # memtest: 16-bit sum of 0x0000-0x7FFD at 0x7FFE (low) / 0x7FFF (high)
        s = sum(mem[0:0x7FFE]) & 0xFFFF
        mem[0x7FFE], mem[0x7FFF] = s & 0xFF, s >> 8
    if write:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{name}.asm").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (OUT / f"{name}.lst").write_text("\n".join(listing) + "\n", encoding="utf-8")
        (OUT / f"{name}.bin").write_bytes(bytes(mem[:ROM_END]))
    return mem, labels, lines


def check_source_line(lines, check_id):
    """Source line of the macro call whose expansion carries check id (LDI R0,#lo(id))."""
    for ln, text, _origin, _raw in d._preprocess("\n".join(lines), HERE):
        if re.search(rf"#lo\({check_id}\)", text):
            return ln, lines[ln - 1].strip()
    return None, "?"


# ---------------------------------------------------------------- run
def power_up_ram(seed):
    rng = random.Random(seed)
    return bytes(rng.randrange(256) for _ in range(0x10000 - ROM_END))


def load(cpu, mem, ram):
    cpu.mem[:] = mem
    cpu.mem[ROM_END:] = ram


def run_emu(mem, ram, cpu_cls=d.CPU, limit=STEP_LIMIT):
    c = cpu_cls()
    load(c, mem, ram)
    c.port_read = lambda k: 0xFF
    c.port_write = lambda k, v: None
    while not c.halted and c.cycles < limit:
        c.step()
    return c


class Unsimulated:
    """Stands in for a pipeline run the model cannot do (a control field value outside its lists)."""
    halted = False

    def __init__(self, why):
        self.crash = why


def run_pipe(mem, ram, words, limit=STEP_LIMIT):
    try:
        p = mc.PipeCPU(words)
    except (IndexError, KeyError) as e:
        return Unsimulated(f"reset word does not decode: {e!r}")
    load(p, mem, ram)
    p.port_read = lambda k: 0xFF
    try:
        while p.cycles < limit and p.clock():
            pass
    except Exception as e:  # noqa: BLE001
        # with a fault: a control field value the model has no meaning for, a load from a floating
        # bus, a step-counter overflow, a flag left undefined. Real hardware does something here;
        # the model cannot say what. In a normal run main() reports this as a problem.
        p.crash = f"outside the model: {e}"
    return p


def halt_label(cpu, labels):
    """Label of the HLT the CPU stopped on (PC has already moved past it)."""
    if not cpu.halted:
        return None
    for name in ("pass_halt", "fail_halt"):
        if name in labels and cpu.pc in (labels[name], labels[name] + 2):
            return name
    return f"pc {cpu.pc:04X}"


# ---------------------------------------------------------------- per-program result checks
def py_reference():
    """Independent Python values for apps.asm (not the emulator)."""
    v, seq = 0x01, []
    for _ in range(64):
        v = (v >> 1) ^ (0xB8 if v & 1 else 0)
        seq.append(v)
    srt = sorted(seq)
    crc = 0xFFFF
    for b in srt:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    prod = 0xBEEF * 0x1234
    q, r = divmod(0xBEEF, 0x2D)
    return {"lfsr": seq, "sorted": srt, "crc": crc, "prod": prod, "quot": q, "rem": r,
            "dec": [ord(ch) for ch in f"{0xBEEF:05d}"]}


def result_ok(name, cpu, labels, lines, verbose=True):
    """True if the run ended in the program's pass state."""
    where = halt_label(cpu, labels)
    if where != "pass_halt":
        if verbose:
            msg = f"{name}: ended at {where or 'no halt (step limit)'}"
            if where == "fail_halt" and name == "cpu_selftest":
                m = cpu.mem
                cid = m[0xFF23] | m[0xFF24] << 8
                ln, text = check_source_line(lines, cid)
                msg += f", group {cpu.A}, check id {cid} (build/diag/cpu_selftest.asm line {ln}: {text}), wrong value 0x{m[0xFF22]:02X}"
            elif where == "fail_halt" and name == "memtest":
                msg += f", phase {cpu.R[1]}, address 0x{cpu.R[5] << 8 | cpu.R[4]:04X}, read 0x{cpu.A:02X}"
            problem(msg)
        return False
    if name == "cpu_selftest" and cpu.mem[0xFF21] != 0xA5:
        if verbose:
            problem(f"{name}: pass label reached but RESULT = 0x{cpu.mem[0xFF21]:02X}")
        return False
    if name == "apps":
        ref, m = py_reference(), cpu.mem
        got = {"lfsr": list(m[0x8100:0x8140]), "sorted": list(m[0x8200:0x8240]),
               "crc": m[0x8300] | m[0x8301] << 8,
               "prod": int.from_bytes(m[0x8304:0x8308], "little"),
               "quot": m[0x8308] | m[0x8309] << 8, "rem": m[0x830A],
               "dec": list(m[0x8310:0x8315])}
        bad = [k for k in ref if ref[k] != got[k]]
        if bad:
            if verbose:
                for k in bad:
                    problem(f"apps: {k} = {got[k]!r}, Python reference {ref[k]!r}")
            return False
    return True


def emu_flags(name, c):
    out = []
    if c.illegal: out.append(f"unused opcode at {c.illegal[0]:04X}")
    if c.odd_fetch: out.append(f"odd fetch {c.odd_fetch}")
    if c.undefined: out.append(f"undefined encoding {c.undefined}")
    if c.uninit_sp_uses: out.append(f"{c.uninit_sp_uses} stack uses before MOV SP")
    if getattr(c, "rom_write", None): out.append(f"store to the program ROM {c.rom_write} (dropped, DL-036)")
    if c.port_range_ptr and name != "memtest":   # memtest walks 0xFF00-0xFF1F on purpose (RAM, DL-016)
        out.append(f"pointer access to the port range {c.port_range_ptr}")
    return out


# ---------------------------------------------------------------- fault injection
class FaultyRAM(d.CPU):
    """Emulator with one RAM fault (only memory accesses at 0x8000-0xFFFF are affected)."""
    fault = None

    def _map(self, a):
        kind, arg = self.fault[0], self.fault[1:]
        if a < ROM_END:
            return a
        if kind == "short":         # address line k stuck at the value of line j (wired-AND short)
            k, j = arg
            bit = (a >> k) & (a >> j) & 1
            return (a & ~(1 << k)) | (bit << k)
        if kind == "open":          # address line k open: reads as 0 at the RAM
            return a & ~(1 << arg[0])
        return a

    def rd(self, a, io=False):
        if io and a - 0xFF00 < d.IO_PORT_COUNT:
            return super().rd(a, io)
        a2 = self._map(a)
        v = self.mem[a2]
        if self.fault[0] == "stuck" and a2 == self.fault[1]:
            v = (v | (1 << self.fault[2])) if self.fault[3] else (v & ~(1 << self.fault[2]))
        return v

    def wr(self, a, v, io=False):
        if io and a - 0xFF00 < d.IO_PORT_COUNT or a & 0xFFFF < ROM_END:   # ports, and the ROM (store dropped, DL-036)
            return super().wr(a, v, io)
        a2 = self._map(a)
        self.mem[a2] = v & 0xFF
        if self.fault[0] == "couple" and a2 == self.fault[1]:   # write to cell a toggles bit b of cell v
            self.mem[self.fault[2]] ^= 1 << self.fault[3]


class FaultyALU(d.CPU):
    fault = None

    def alu(self, ss, inv, use_c, a, b):
        kind, arg = self.fault
        if kind == "nocarry":       # carry out of adder bit arg lost (broken 74HC283 cascade)
            if ss == 0:
                bb = (~b & 0xFF) if inv else b
                cin = self.C if use_c else inv
                lo_mask = (1 << (arg + 1)) - 1
                low = (a & lo_mask) + (bb & lo_mask) + cin
                hi = ((a >> (arg + 1)) + (bb >> (arg + 1))) << (arg + 1)
                full = (low & lo_mask) + hi
                self.C = 1 if full > 0xFF else 0
                res = full & 0xFF
                self.Z, self.N = int(res == 0), res >> 7
                return res
        r = super().alu(ss, inv, use_c, a, b)
        if kind == "sumbit" and ss == 0:   # one sum output stuck at 0
            r &= ~(1 << arg)
            self.Z, self.N = int(r == 0), r >> 7
        return r


def fault_runs(name, mem, labels, lines, words, ram, normal_cycles):
    caught = total = 0
    missed = []
    if name == "cpu_selftest":
        limit = 20 * normal_cycles
        for bit in range(32):
            for v in (0, 1):
                w2 = [(w | (1 << bit)) if v else (w & ~(1 << bit)) for w in words]
                total += 1
                if w2 == words:
                    missed.append(f"control bit {bit} stuck at {v}: no effect, every microcode word has it at {v}")
                    continue
                p = run_pipe(mem, ram, w2, limit=limit)
                if getattr(p, "crash", None):
                    missed.append(f"control bit {bit} stuck at {v}: not simulated ({p.crash})")
                elif result_ok(name, p, labels, lines, verbose=False):
                    missed.append(f"control bit {bit} stuck at {v}: NOT CAUGHT")
                else:
                    caught += 1
    elif name == "memtest":
        faults = []
        for a, b in ((0x8000, 0), (0x9235, 7), (0xFEFF, 3), (0xFF10, 5), (0xFFFF, 1)):
            faults += [("stuck", a, b, 0), ("stuck", a, b, 1)]
        faults += [("short", k, j) for k, j in ((0, 1), (3, 9), (8, 14), (12, 2))]
        faults += [("open", k) for k in (0, 7, 8, 13, 14)]
        faults += [("couple", 0x8400, 0x8401, 0), ("couple", 0xA000, 0x9FFF, 6), ("couple", 0xC123, 0xC923, 2)]
        for f in faults:
            cls = type("F", (FaultyRAM,), {"fault": f})
            c = run_emu(mem, ram, cls)
            total += 1
            if result_ok(name, c, labels, lines, verbose=False):
                missed.append(f"RAM fault {f}")
            else:
                caught += 1
        for a, b in ((0x0100, 0), (0x7FFE, 3), (0x7000, 7)):     # ROM byte with one bit flipped (bad burn)
            m2 = bytearray(mem)
            m2[a] ^= 1 << b
            c = run_emu(m2, ram)
            total += 1
            if result_ok(name, c, labels, lines, verbose=False):
                missed.append(f"ROM bit flip at {a:04X} bit {b}")
            else:
                caught += 1
    elif name == "apps":
        for f in [("nocarry", k) for k in range(7)] + [("sumbit", k) for k in range(8)]:
            cls = type("F", (FaultyALU,), {"fault": f})
            c = run_emu(mem, ram, cls, limit=20 * normal_cycles)
            total += 1
            if result_ok(name, c, labels, lines, verbose=False):
                missed.append(f"ALU fault {f}")
            else:
                caught += 1
    return caught, total, missed


# ---------------------------------------------------------------- main
def main(argv):
    if "--explain" in argv:
        cid = int(argv[argv.index("--explain") + 1], 0)
        _, _, lines = build("cpu_selftest", write=False)
        ln, text = check_source_line(lines, cid)
        print(f"check id {cid}: build/diag/cpu_selftest.asm (padded) line {ln}: {text}" if ln else f"check id {cid}: not found")
        return 0 if ln else 1
    faults = "--no-faults" not in argv
    quick = "--quick" in argv
    names = [a for a in argv if not a.startswith("--")] or ["cpu_selftest", "memtest", "apps"]
    words = mc.load_words(mc.ROOT / "build")
    ram = power_up_ram(2026)
    for name in names:
        print(f"== {name}")
        mem, labels, lines = build(name)
        print("  halt addresses (PC LEDs): " + ", ".join(
            f"{k} 0x{labels[k]:04X}" for k in ("pass_halt", "fail_halt") if k in labels))
        e = run_emu(mem, ram)
        for f in emu_flags(name, e):
            problem(f"{name}: emulator reports {f}")
        ok = result_ok(name, e, labels, lines)
        if quick and name == "memtest":
            print(f"  {'PASS' if ok else 'FAIL'}: {e.cycles:,} clock steps ({e.cycles / 4e6 * 1000:.1f} ms at 4 MHz), "
                  f"emulator only (--quick)")
            continue
        p = run_pipe(mem, ram, words)
        if getattr(p, "crash", None):
            problem(f"{name}: pipeline model crashed: {p.crash}")
        elif mc.state(p) != mc.state(e) or p.mem != e.mem:
            problem(f"{name}: emulator and microcode pipeline end in different states "
                    f"(emu {mc.state(e)}, pipe {mc.state(p)})")
        elif p.cycles != e.cycles:
            problem(f"{name}: clock steps differ: emulator {e.cycles}, pipeline {p.cycles}")
        size = max(a for a in range(ROM_END - 2) if mem[a] != 0xFF) + 1   # without the memtest checksum word
        print(f"  {'PASS' if ok else 'FAIL'}: {e.cycles:,} clock steps ({e.cycles / 4e6 * 1000:.1f} ms at 4 MHz), "
              f"code {size:,} bytes, emulator = microcode pipeline: "
              f"{'yes' if not getattr(p, 'crash', None) and mc.state(p) == mc.state(e) and p.mem == e.mem else 'NO'}")
        if faults and ok:
            caught, total, missed = fault_runs(name, mem, labels, lines, words, ram, e.cycles)
            print(f"  faults caught: {caught}/{total}")
            for m in missed:
                print(f"    not caught: {m}")
            if name in ("memtest", "apps") and missed:
                problem(f"{name}: {len(missed)} injected fault(s) not caught")
    print(f"PROBLEMS: {len(problems)}")
    return len(problems)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
