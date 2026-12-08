#!/usr/bin/env python3
"""Simulation sweep: find problems by running the emulator, not by reading code.

Checks:
  1. decode-vs-ISA: every one of 65,536 words; the hand-written decoder must
     agree with the parsed ISA (mnemonic and legal/illegal).
  2. ALU reference: every ALU_R / ALU_I / ALU_RR encoding x sampled operands,
     compared to an independent reference model (C = no borrow, logic clears C).
  3. run every example program with device stubs; report crashes and results.
  4. random fuzz: random legal instruction streams; emulator must never raise
     an internal error, SP/PC stay 16-bit, registers stay 8-bit.
Writes tests/results/sim_<ts>.txt. Exit code = number of failing checks.
"""
import random
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

problems = []
log = []


def note(msg):
    log.append(msg)
    print(msg)


# ---------------------------------------------------------------- 1
def isa_name(word):
    hits = [i.name for i in d.INSTRS if word & i.mask == i.match]
    return hits[0] if hits else None


mismatch = {}
for w in range(65536):
    want = isa_name(w)
    got, _ = d.decode(w >> 8, w & 0xFF)
    got = None if got == "ILLEGAL" else got
    if got == "ALU_R":
        got = "ALU_R(undocumented)"
    if want != got:
        key = (want, got)
        mismatch.setdefault(key, []).append(w)
undoc = mismatch.pop((None, "ALU_R(undocumented)"), [])
# ALU_R logic ops with the c bit set: the adder carry-in is unused by AND/OR/XOR,
# so the hardware computes the same as c=0. Count them as aliases, not decoder bugs.
alias = []
for key in [k for k in mismatch if k[0] is None and k[1] in ("AND", "TST", "BIC", "OR", "XOR")]:
    ws = mismatch.pop(key)
    if all((w >> 8) in (0x20, 0x22, 0x23) and (w >> 4) & 1 for w in ws):   # 0x22/0x23: DL-011
        alias += ws
    else:
        mismatch[key] = ws
note(f"    ALU_R logic+c aliases (hardware-identical, undocumented): {len(alias)} words")
note(f"[1] decode vs ISA: {sum(len(v) for v in mismatch.values())} mismatching words; "
     f"{len(undoc)} ALU_R words decode to undocumented combinations")
for (want, got), ws in sorted(mismatch.items(), key=lambda kv: -len(kv[1]))[:15]:
    msg = f"    ISA={want} decoder={got}: {len(ws)} words, e.g. {ws[0]:04X}"
    note(msg)
    problems.append("decode: " + msg.strip())


# ---------------------------------------------------------------- 2
def ref(name, a, b, c):
    """Independent ALU reference. Returns (A_after, C, Z, N, writes_A)."""
    if name in ("ADD", "ADC", "SUB", "SBC", "CMP"):
        inv = name in ("SUB", "SBC", "CMP")
        bb = (~b & 0xFF) if inv else b
        cin = {"ADD": 0, "ADC": c, "SUB": 1, "SBC": c, "CMP": 1}[name]
        full = a + bb + cin
        r, cout = full & 0xFF, full >> 8
    else:
        r = {"AND": a & b, "TST": a & b, "BIC": a & ~b & 0xFF, "OR": a | b, "XOR": a ^ b}[name]
        cout = 0
    w = name not in ("CMP", "TST")
    return (r if w else a), cout, int(r == 0), r >> 7, w


samples = [0x00, 0x01, 0x7F, 0x80, 0xFF, 0x55, 0xAA, 0x0F, 0xF0]
bad = 0
for name in ["ADD", "ADC", "SUB", "SBC", "CMP", "AND", "TST", "BIC", "OR", "XOR"]:
    for form in ("R", "I"):
        if form == "I" and name == "BIC":
            continue
        src = f"{name} A,R1\nHLT\n" if form == "R" else f"{name} A,#{{b}}\nHLT\n"
        for a in samples:
            for b in samples:
                for cin in (0, 1):
                    mem, _, _ = d.assemble(src.format(b=b))
                    cpu = d.CPU(); cpu.load(mem)
                    cpu.A, cpu.R[1], cpu.C = a, b, cin
                    cpu.run(100)
                    ea, ec, ez, en, _ = ref(name, a, b, cin)
                    if (cpu.A, cpu.C, cpu.Z, cpu.N) != (ea, ec, ez, en):
                        bad += 1
                        if bad <= 8:
                            msg = (f"    {name} A,{'R1' if form == 'R' else '#'} a={a:02X} b={b:02X} c={cin}: "
                                   f"emu A={cpu.A:02X} C={cpu.C} Z={cpu.Z} N={cpu.N} / ref A={ea:02X} C={ec} Z={ez} N={en}")
                            note(msg)
                            problems.append("alu: " + msg.strip())
# two-register form: A <- d op s
for name in ["ADD", "SUB", "AND", "OR", "XOR", "CMP"]:
    for a in samples:
        for b in samples:
            mem, _, _ = d.assemble(f"{name} R1,R2\nHLT\n")
            cpu = d.CPU(); cpu.load(mem)
            cpu.R[1], cpu.R[2], cpu.C = a, b, 0
            cpu.run(100)
            ea, ec, ez, en, w = ref(name, a, b, 0)
            exp_A = ea if w else a          # ALU_RR: A <- d first, CMP leaves A = d
            if (cpu.A, cpu.C, cpu.Z, cpu.N) != (exp_A, ec, ez, en):
                bad += 1
                if bad <= 12:
                    msg = f"    {name} R1,R2 d={a:02X} s={b:02X}: emu A={cpu.A:02X} C={cpu.C} Z={cpu.Z} / ref A={exp_A:02X} C={ec} Z={ez}"
                    note(msg)
                    problems.append("alu_rr: " + msg.strip())
note(f"[2] ALU vs reference: {bad} mismatches")


# ---------------------------------------------------------------- 3
def run_prog(path, setup=None, max_steps=200000):
    src = (ROOT / path).read_text(encoding="utf-8")
    mem, labels, _ = d.assemble(src)
    cpu = d.CPU(); cpu.load(mem)
    writes = []
    cpu.port_read = lambda k: 0x00          # STATUS: never busy
    cpu.port_write = lambda k, v: writes.append((k, v))
    if setup:
        setup(cpu, labels)
    try:
        cpu.run(max_steps)
        return cpu, labels, writes, None
    except Exception as e:  # noqa: BLE001
        return cpu, labels, writes, f"{type(e).__name__}: {e}"


# sample loop
cpu, _, w, err = run_prog("tests/sample_loop.asm")
note(f"[3] sample_loop: err={err} A={cpu.A:02X} ports={w}")
if err or w != [(0, 0x42)]:
    problems.append(f"sample_loop: err={err} ports={w}")

# stress program (R3-S2): self-checking, must stop at "pass"
src_stress = (ROOT / "tests/bench/alu_stress.asm").read_text(encoding="utf-8")
_, lab_stress, _ = d.assemble(src_stress)
cpu, _, w, err = run_prog("tests/bench/alu_stress.asm", max_steps=400000)
note(f"[3] alu_stress: err={err} pc={cpu.pc:04X} pass={lab_stress['pass']:04X} cycles={cpu.cycles} uninit_sp={cpu.uninit_sp_uses}")
if err or cpu.pc != lab_stress["pass"] + 2 or cpu.uninit_sp_uses:
    problems.append(f"alu_stress: err={err} ended at pc={cpu.pc:04X}")

# examples 6.x: call each routine as a subroutine
EX = {"vwait": None, "fontcopy": None, "addscore": None, "rand": None, "jtab": None}
src = (ROOT / "tests/examples_1isa.asm").read_text(encoding="utf-8")
mem, labels, _ = d.assemble(src)
for entry in ["vwait", "fontcopy", "addscore", "rand", "jtab"]:
    cpu = d.CPU(); cpu.load(mem)
    writes = []
    cpu.port_read = lambda k: 0x00
    cpu.port_write = lambda k, v, writes=writes: writes.append((k, v))
    # call stub at 0x7000: CALL X ; HLT
    cpu.mem[0x7000], cpu.mem[0x7001] = 0x19, 0x00          # CALL X
    cpu.mem[0x7002], cpu.mem[0x7003] = 0xFF, 0x00          # HLT
    cpu.pc = 0x7000
    cpu.sp_init = True
    t = labels[entry]
    cpu.R[4], cpu.R[5] = t & 0xFF, t >> 8
    if entry == "rand":
        cpu.R[3] = 1
    if entry == "jtab":
        cpu.A = 0
        cpu.mem[0x0010], cpu.mem[0x0011] = 0xFF, 0x00   # HLT at table target 0x0010
    try:
        cpu.run(200000)
        err = None
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    extra = ""
    if entry == "addscore":
        s = labels["SCORE"]
        val = cpu.mem[s] | cpu.mem[s + 1] << 8
        extra = f" SCORE={val} (expect 256)"
        if val != 256:
            problems.append(f"example addscore: SCORE={val}, expected 256")
    if entry == "rand":
        extra = f" R3={cpu.R[3]:02X}"
    if entry == "fontcopy":
        extra = f" port writes={len(writes)} (VDATA expected 2048)"
        n_vdata = sum(1 for k, _ in writes if k == 2)
        if n_vdata != 2048:
            problems.append(f"example fontcopy: {n_vdata} VDATA writes, expected 2048")
    if entry == "jtab":
        extra = f" pc={cpu.pc:04X} (jump target 0x0010 expected)"
    note(f"[3] example {entry}: err={err} halted={cpu.halted}{extra}")
    if err:
        problems.append(f"example {entry}: {err}")
    if entry == "jtab" and (err or cpu.pc != 0x0012):
        problems.append(f"example jtab: ended at pc={cpu.pc:04X}")


# ---------------------------------------------------------------- 4
rng = random.Random(1)
legal = [i for i in d.INSTRS if i.name not in ("HLT", "WAI", "BRK", "RTI", "RET", "JMP", "CALL", "CALLP", "POP", "POPF")]
crashes = 0
for trial in range(300):
    cpu = d.CPU()
    cpu.sp_init = True
    cpu.port_read = lambda k: rng.randrange(256)
    for k in range(0, 400, 2):
        ins = rng.choice(legal)
        word = ins.match | (rng.randrange(65536) & ~ins.mask & 0xFFFF)
        if ins.name in d.BRANCHES:
            word = (word & 0xFF00) | (rng.randrange(0, 200) & 0xFE)
        cpu.mem[k], cpu.mem[k + 1] = word >> 8, word & 0xFF
    cpu.mem[400], cpu.mem[401] = 0xFF, 0x00
    try:
        cpu.run(5000)
    except RuntimeError as e:
        if "step limit" in str(e):
            continue
        crashes += 1
        if crashes <= 5:
            problems.append(f"fuzz trial {trial}: {e}")
    except Exception:  # noqa: BLE001
        crashes += 1
        if crashes <= 5:
            problems.append(f"fuzz trial {trial}: {traceback.format_exc().splitlines()[-1]}")
    regs_ok = all(0 <= r <= 0xFF for r in cpu.R) and 0 <= cpu.A <= 0xFF and 0 <= cpu.SP <= 0xFFFF
    if not regs_ok:
        problems.append(f"fuzz trial {trial}: register out of range")
note(f"[4] fuzz: 300 programs, {crashes} internal errors")

note("")
note(f"PROBLEMS: {len(problems)}")
for p in problems:
    note("  - " + p)
from datetime import datetime  # noqa: E402
out = ROOT / "tests" / "results" / f"sim_{datetime.now():%Y%m%d_%H%M%S}.txt"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(log) + "\n", encoding="utf-8")
sys.exit(min(len(problems), 100))
