#!/usr/bin/env python3
"""Simulate the CPU board netlist (hardware/cpu.py) against the microcode pipeline model, step by step.

The netlist runs from the real ROM images (build/microcode_rom0..3.bin) and a program ROM image. After every
clock step the architectural state read off the netlist's nets (A, R0-R3, X, Y, PC, SP, Z C N I, IR_H) must
equal microcode.PipeCPU's state; RAM and the port-write log are compared at the end. Z is compared only when no
delayed Z load is pending (R2-B2: the hardware Z lands one step after the flag step).

Runs: random programs (every rev 4 opcode with random operands, ports included), cpu_selftest, apps
(tests/diag). The program sits in one of the four program ROM images, picked by the image select jumpers
(DL-028; the random programs use images 0-3 in turn); the other three images hold a scrambled copy. Also: the static netlist checks, bus contention in every settled half step, undefined values
clocked into registers or RAM.

    python3 hardware/check_cpu.py            # everything (about 2 minutes)
    python3 hardware/check_cpu.py --quick    # random programs + cpu_selftest
Ports: the read strobes decode IR_L b2-b0 only (port k and k + 8 share one), so the model's port reads alias the
same way (port_read). Flags: Z C N I are compared one step late after DEST=F (they load from the result latch).
Exit code: number of failing runs (0 = pass).
"""
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "diag"))

import isaac_newtoast as d  # noqa: E402
import microcode as mc  # noqa: E402
from cpu import design  # noqa: E402
from sim import Sim, PortDevice  # noqa: E402

ROM_END = 0x8000


def port_value(k):
    """What the test port device returns on read strobe /PRk (k = 0..7)."""
    return (k * 37 + 11) & 0xFF


def port_read(k):
    """What [IO:k] reads on this board: the read 138 does not decode IR_L b3, so ports k and k + 8 share a read
    strobe (DL-018); ports 0x10-0x1F are not decoded and read 0xFF through the data bus pull-ups."""
    return port_value(k & 7) if k < 0x10 else 0xFF


def microcode_rules(words):
    """Static checks of the ROM images against what this netlist relies on (DL-018)."""
    problems = []
    D = mc.decode_word
    for a, w in enumerate(words):
        st = D(w)
        if w >> 28 & 1:
            problems.append(f"word {a:#06x}: COND (bit 28) set; the board has no COND gate")
        if st.get("DEST") == "F" and st.get("FLAG", "NONE") != "NONE":
            problems.append(f"word {a:#06x}: DEST=F with a FLAG update in the same step")
        if st.get("DEST") != "F":
            continue
        nxt = [r * 16 for r in range(512)] if st.get("SEQ") == "END" else [a + 1]   # END: any FETCH0
        for b in nxt:
            n = D(words[b])
            bad = [f for f, v in (("FLAG", n.get("FLAG", "NONE") != "NONE"), ("BUS=F", n.get("BUS") == "F"),
                                  ("BUS=ROR", n.get("BUS") == "ROR"), ("CUSE", bool(n.get("ALU_CUSE"))),
                                  ("S1", bool(n.get("S1")))) if v]
            if bad:
                problems.append(f"word {b:#06x} follows DEST=F at {a:#06x} but uses {', '.join(bad)} "
                                "(flags load from the result latch in that step)")
                break
    return problems


class HWPipe(mc.PipeCPU):
    """PipeCPU with the board's memory map: writes below 0x8000 hit the flash, whose /WE is tied high."""
    def mwrite(self, a, v, io):
        if not io and a < ROM_END:
            return
        super().mwrite(a, v, io)


class Board:
    def __init__(self, program, ram, seed, image=3):
        """image: the program ROM image the jumpers select (DL-028, 0-3; 3 = no jumpers). The program goes into
        that 32 KB of the flash, the other three hold a scrambled copy, so a fetch from the wrong image breaks
        lockstep."""
        self.des, probs = design()
        if probs:
            raise SystemExit("static netlist check failed:\n  " + "\n  ".join(probs))
        mcrom = [(ROOT / "build" / f"microcode_rom{c}.bin").read_bytes() for c in range(4)]
        prog = bytes(program[:ROM_END]).ljust(ROM_END, b"\xff")
        flash = bytearray(b"\xff" * 0x20000)
        for k in range(4):
            flash[k * ROM_END:(k + 1) * ROM_END] = prog if k == image else bytes(x ^ 0xA5 for x in prog)
        mems = {f"microcode_rom{c}": mcrom[c] for c in range(4)}
        mems["program"] = flash
        mems["RAM 0x8000-0xFFFF"] = bytearray(ram)
        self.ram = mems["RAM 0x8000-0xFFFF"]
        self.sim = s = Sim(self.des, mems, rng=random.Random(seed))
        self.portlog = []
        s.add(PortDevice(s, port_value, lambda k, x: self.portlog.append((k, x))))
        s.step_no = "reset"
        for bit, net in ((0, "ROM_A15"), (1, "ROM_A16")):
            if not (image >> bit) & 1:
                s.set(net, 0)     # jumper wire to GND; an open line is left to its pull-up
        s.set("RST_REQ", 1)
        s.set("nRST_REQ", 0)      # DL-019: RESET asserts through the synchronizer's /PRE
        s.set("CLK", 0)
        s.settle(full=True)
        for _ in range(3):
            s.set("CLK", 1)
            s.set("CLK", 0)
        s.set("nRST_REQ", 1)
        s.set("RST_REQ", 0)
        s.set("CLK", 1)           # reset releases just after this edge: step 0 starts here
        s.armed = True
        s.step_no = 0
        self.contention = []

    def step(self):
        s = self.sim
        s.set("CLK", 0)
        self._contention("second half")
        s.set("CLK", 1)
        s.step_no += 1
        self._contention("first half")

    def _contention(self, phase):
        c = self.sim.contention()
        if c and len(self.contention) < 20:
            self.contention.append(f"step {self.sim.step_no} {phase}: " + "; ".join(f"{n}: {', '.join(x)}" for n, x in c))

    def w(self, names):
        return self.sim.word(names)

    def state(self):
        s = self.sim
        regs = [self.w([f"R{r}_{i}" for i in range(8)]) for r in range(4)]
        x, y = self.w([f"X{i}" for i in range(16)]), self.w([f"Y{i}" for i in range(16)])
        regs += [None if x is None else x & 0xFF, None if x is None else x >> 8,
                 None if y is None else y & 0xFF, None if y is None else y >> 8]
        return dict(A=self.w([f"A_{i}" for i in range(8)]), R=tuple(regs),
                    pc=self.w([f"PC{i}" for i in range(16)]), SP=self.w([f"SP{i}" for i in range(16)]),
                    Z=s.get("FZ"), C=s.get("FC"), N=s.get("FN"), I=s.get("FI"),
                    IRH=self.w([f"IRH{i}" for i in range(8)]), z_pending=s.get("nZLD") == 0,
                    f_pending=s.get("nFLD") == 0)


def pipe_state(p):
    return dict(A=p.A, R=tuple(p.R), pc=p.pc, SP=p.SP, Z=p.Z, C=p.C, N=p.N, I=p.I, IRH=p.IRH)


def lockstep(name, program, ram, seed, limit, words, image=3):
    """Run the board and PipeCPU side by side, the program in ROM image `image` (DL-028).
    Returns (problems, pipe, board, steps)."""
    b = Board(program, ram, seed, image)
    hs = b.state()
    p = HWPipe(words)
    p.mem[:ROM_END] = bytes(program[:ROM_END]).ljust(ROM_END, b"\xff")
    p.mem[ROM_END:] = bytes(b.ram)    # power-up garbage before the reset synchronizer can write RAM (harmless)
    # power-up register contents are whatever the board has (undefined by the ISA, freeze note 2)
    p.A, p.R, p.SP = hs["A"], list(hs["R"]), hs["SP"]
    p.Z, p.C, p.N, p.I = hs["Z"], hs["C"], hs["N"], 0
    p.IRH = hs["IRH"]
    p.port_read = port_read
    plog = []
    p.port_write = lambda k, v: plog.append((k, v)) if k < 0x10 else None
    problems = []
    if hs["I"] != 0 or hs["pc"] != 0:
        problems.append(f"{name}: after reset PC = {hs['pc']}, I = {hs['I']} (want 0, 0)")
    steps = 0
    while steps < limit and not problems:
        if not p.clock():
            break
        b.step()
        steps += 1
        hs, ps = b.state(), pipe_state(p)
        # Z lands one step after a flag step (R2-B2); Z C N I land one step after DEST=F (DL-018)
        flags = ("Z", "C", "N", "I")
        diff = [k for k in ps if k not in flags and hs[k] != ps[k]]
        if not hs["f_pending"]:
            diff += [k for k in flags if hs[k] != ps[k] and not (k == "Z" and hs["z_pending"])]
        if diff:
            problems.append(f"{name}: step {steps}, PC {ps['pc']:04X}, IR_H {ps['IRH']:02X}: "
                            + ", ".join(f"{k} board {hs[k]!r} model {ps[k]!r}" for k in diff))
        if b.sim.errors:
            problems.append(f"{name}: " + "; ".join(b.sim.errors[:5]))
        if b.contention:
            problems.append(f"{name}: bus contention: " + " | ".join(b.contention[:3]))
        if p.halted:
            break
    if not problems:
        if bytes(b.ram) != bytes(p.mem[ROM_END:]):
            a = next(i for i in range(len(b.ram)) if b.ram[i] != p.mem[ROM_END + i])
            problems.append(f"{name}: RAM differs at {ROM_END + a:04X}: board {b.ram[a]:02X} model {p.mem[ROM_END + a]:02X}")
        if b.portlog != plog:
            problems.append(f"{name}: port writes differ: board {b.portlog[:8]} model {plog[:8]}")
    return problems, p, b, steps


def random_program(rng):
    """Setup (pointers into RAM, SP) then random instructions over every rev 4 opcode (WAI, HLT excluded)."""
    ops = sorted({op for op in range(256) if mc.program(op) is not None} - {0x07, 0xFF})
    # LD XL/XH,[X+] and LD YL/YH,[Y+] are undefined (freeze note 5): skip those encodings
    undefined = lambda o, k: (o in (0x84, 0x85) and k & 1 == 0) or (o in (0x86, 0x87) and k & 1 == 1)  # noqa: E731
    img = bytearray(b"\xff" * ROM_END)
    setup = [0x0C, 0xFF, 0x0D, 0xFE, 0x1B, 0x00,     # LDI XL,#FF; LDI XH,#FE; MOV SP,X
             0x0D, 0x80, 0x0F, 0x90, 0x0C, rng.randrange(256), 0x0E, rng.randrange(256)]
    img[:len(setup)] = bytes(setup)
    a = len(setup)
    while a < 0x200:
        o = rng.choice(ops)
        k = rng.randrange(256) if rng.random() < 0.6 else rng.randrange(0x20)   # ports often
        if 0x10 <= o <= 0x16:
            k &= 0xFE
        # control transfers out of the code (RET, RTI, JMP/CALL p, CALLP, MOV SP, BRK) are left to cpu_selftest;
        # random programs keep to in-page branches so they run long
        if undefined(o, k) or o in (0x05, 0x06, 0x18, 0x19, 0x1A, 0x1B, 0xFE):
            continue
        img[a], img[a + 1] = o, k
        a += 2
    return img


def port_program():
    """Every [IO:k] form (DL-012, DL-014, DL-016) for k = 0x00..0x21: ports, reserved ports, fast page."""
    img = bytearray(b"\xff" * ROM_END)
    code = []
    for k in range(0x22):
        code += [0x43, (k * 29 + 3) & 0xFF,          # LDI A,#v
                 0x55, k,                             # ST [IO:k]
                 0x54, k,                             # LD A,[IO:k]
                 0x68 + (k & 3), k,                   # LD r,[IO:k]
                 0x70 + (k & 7), k,                   # ALU A,[IO:k]
                 0x46, k,                             # ST F,[IO:k]
                 0x48, k,                             # TSTV [IO:k]
                 0x47, k,                             # LD F,[IO:k]
                 0x60, k & 3,                         # PUSH r (stack in RAM)
                 0x40 + 0, k & 3]                     # TRA r
    img[:6] = bytes([0x0C, 0xFF, 0x0D, 0xFE, 0x1B, 0x00])
    img[6:6 + len(code)] = bytes(code)
    return img


def main(argv):
    quick = "--quick" in argv
    words = mc.load_words(ROOT / "build")
    rng = random.Random(2026_12_05)
    failures = 0
    t0 = time.time()
    des, probs = design()
    ics = [c for c in des.chips if not c.ptype.startswith(("LED", "SIP", "R10K"))]
    print(f"netlist: {len(ics)} ICs, {len(des.nets)} nets, static check: {'OK' if not probs else probs}")
    failures += bool(probs)
    rules = microcode_rules(words)
    print(f"microcode rules the board relies on (no COND, flags after DEST=F): {'OK' if not rules else rules[:3]}")
    failures += bool(rules)

    n_rand = 12 if quick else 40
    port_ops = steps_total = 0
    rand_fail = 0
    for t in range(n_rand):
        img = random_program(rng)
        ram = bytes(rng.randrange(256) for _ in range(0x8000))
        problems, p, b, steps = lockstep(f"random {t} (image {t % 4})", img, ram, seed=t, limit=3000, words=words,
                                         image=t % 4)
        steps_total += steps
        port_ops += len(b.portlog)
        if problems:
            failures += 1
            rand_fail += 1
            print("FAIL", problems[0])
            for x in problems[1:3]:
                print("     ", x)
    print(f"random programs: {n_rand} (ROM images 0-3 in turn), {steps_total} clock steps, {port_ops} port writes, "
          f"{'all match' if not rand_fail else str(rand_fail) + ' failed'} ({time.time() - t0:.0f} s)")

    t1 = time.time()
    problems, p, b, steps = lockstep("ports", port_program(), bytes(0x8000), seed=5, limit=20_000, words=words,
                                     image=0)
    nw = len(b.portlog)
    ok = not problems and p.halted and nw == 16 * 2
    print(f"[IO:k] program: {'PASS' if ok else 'FAIL'}, {steps} clock steps, {nw} port write strobes "
          f"(want 32: ST and ST F for k = 0x00-0x0F) ({time.time() - t1:.0f} s)")
    for x in problems[:3]:
        print("     ", x)
    failures += not ok

    import run_diag  # noqa: E402
    for name in (["cpu_selftest"] if quick else ["cpu_selftest", "apps"]):
        t1 = time.time()
        image = {"cpu_selftest": 0, "apps": 2}[name]      # their images in the bring-up layout (rom/pack.py)
        mem, labels, lines = run_diag.build(name, write=False)
        ram = run_diag.power_up_ram(7)
        problems, p, b, steps = lockstep(name, bytes(mem[:ROM_END]), ram, seed=11, limit=200_000, words=words,
                                         image=image)
        ok = not problems and run_diag.result_ok(name, p, labels, lines, verbose=False)
        where = run_diag.halt_label(p, labels)
        print(f"{name} (ROM image {image}): {'PASS' if ok else 'FAIL'}, board and model in lockstep for {steps} clock steps, "
              f"halted at {where} ({time.time() - t1:.0f} s)")
        for x in problems[:3]:
            print("     ", x)
        failures += not ok
    print(f"\nFAILURES: {failures}")
    return failures


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
