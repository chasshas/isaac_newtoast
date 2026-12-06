#!/usr/bin/env python3
"""Simulate the clock module (hardware/clock.py) driving the CPU board netlist (hardware/cpu.py) (DL-019).

One combined netlist: clock module + CPU board. A test bench drives the oscillator (4 MHz), the NE555 output, the
panel buttons (with contact bounce) and the toggles (with break-before-make); the CPU board runs from the real
microcode ROM images in lockstep with microcode.PipeCPU, compared after every rising edge of CLK, from each
release of RESET.

Checked:
- static netlist checks of the clock module alone and of the combined netlist;
- CLK and TB: no pulse shorter than half an oscillator period (no glitch, no runt, also while switching between
  the oscillator and the 555 and while starting and stopping), CLK high whenever the CPU is stopped;
- RUN: cpu_selftest passes at FAST, at SLOW, with source switches, and with a reset in the middle of the run;
- STEP: each STEP press (bouncing) gives exactly one CPU step; each INSTRUCTION STEP press runs to fetch step 1 of
  the next instruction (model step 1, pipeline DEST = IR_L, step counter 2); toggles between their throws for
  several 555 periods keep one source; RESET in STEP mode asserts at once,
  then the CPU leaves reset by itself and stops in fetch step 1 of the instruction at 0x0000; RUN -> STEP stops in
  fetch step 1; STEP -> RUN resumes.

Simulation time is compressed: the debounce clock is divider bit 3 (OSC / 16, 4 us) instead of bit 15 (16.4 ms),
the bounce lasts 3 us and the 555 runs at about 330 kHz. Without --quick one run uses the real bit 15 with 5 ms of
bounce (about a minute). The simulator has no delays: timing is tests/timing_b2.py (DL-019 rows).

    python3 hardware/check_clock.py            # everything
    python3 hardware/check_clock.py --quick    # what tools/loop.sh runs
Exit code: number of failing checks.
"""
import heapq
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "diag"))

import microcode as mc  # noqa: E402
import cpu  # noqa: E402
import clock  # noqa: E402
from check_cpu import HWPipe, ROM_END, port_value, port_read, pipe_state  # noqa: E402
from sim import Sim, PortDevice  # noqa: E402

OSC_HALF = 125                 # ns, 4 MHz
S555 = (1713, 1291)            # ns high, low (compressed; the real 555 is 0.7 Hz-48 kHz)
CTRL_DEST = ["DEST0", "DEST1", "DEST2", "DEST3"]


def combined(dclk_bit, fast_src="OSC"):
    d = cpu.build()
    clock.build(d, fast_src=fast_src, dclk_bit=dclk_bit)
    d.materialize_passives()
    return d, d.finalize(cpu.MODULES + clock.MODULES)


class Bench:
    def __init__(self, program, seed, words, dclk_bit=3, run=True, fast=True):
        self.des, probs = combined(dclk_bit)
        if probs:
            raise SystemExit("static check of the combined netlist failed:\n  " + "\n  ".join(probs))
        rng = random.Random(seed)
        mcrom = [(ROOT / "build" / f"microcode_rom{c}.bin").read_bytes() for c in range(4)]
        flash = bytearray(b"\xff" * 0x20000)
        # image 3 (0x18000): the image the CPU runs with the select jumpers open (DL-028)
        flash[0x18000:0x18000 + len(program)] = program
        mems = {f"microcode_rom{c}": mcrom[c] for c in range(4)}
        mems["program"] = flash
        mems["RAM 0x8000-0xFFFF"] = bytearray(rng.randrange(256) for _ in range(0x8000))
        self.ram = mems["RAM 0x8000-0xFFFF"]
        self.program = program
        self.words = words
        self.s = s = Sim(self.des, mems, rng=rng)
        self.portlog = []
        s.add(PortDevice(s, port_value, lambda k, x: self.portlog.append((k, x))))
        self.clk = s.watch("CLK")
        self.tb = s.watch("TB")
        self.rst = s.watch("RESET")
        self.dclk_period = 2 * OSC_HALF << dclk_bit
        self.rng = random.Random(seed + 1)
        self.events = []
        self.seq = 0
        s.step_no = "power-up"
        for n in ("nBTN_RST", "nBTN_STEP", "nBTN_IST"):
            s.set(n, 1)
        self._toggle("RUN" if run else "STEP", at_once=True)
        self._toggle("FAST" if fast else "SLOW", at_once=True)
        s.set("OSC", 0)
        s.set("CK555", 0)
        s.settle(full=True)
        self.t = 0
        self.osc_next, self.s5_next, self.s5 = OSC_HALF, S555[1], 0
        self.ci = self.ri = 0              # trace positions already processed
        self.model = None
        self.problems = []
        self.edges = 0                     # CPU rising edges since the last release of RESET
        self.released = 0                  # releases of RESET seen

    # ------------------------------------------------------------------ stimulus
    def at(self, t, net, val):
        heapq.heappush(self.events, (t, self.seq, net, val))
        self.seq += 1

    def _toggle(self, pos, at_once=False, t=None, brk=2000):
        lo, hi = {"RUN": ("nSW_RUN", "nSW_STEP"), "STEP": ("nSW_STEP", "nSW_RUN"),
                  "FAST": ("nSW_FAST", "nSW_SLOW"), "SLOW": ("nSW_SLOW", "nSW_FAST")}[pos]
        if at_once:
            self.s.set(lo, 0)
            self.s.set(hi, 1)
            return
        self.at(t, hi, 1)                          # break before make: both throws open for brk ns
        self.at(t + brk, lo, 0)
        for k in range(4):                         # bounce on the closing contact
            self.at(t + brk + 300 * k + 150, lo, 1)
            self.at(t + brk + 300 * k + 300, lo, 0)

    def toggle(self, pos, after=0, brk=2000):
        self._toggle(pos, t=self.t + after, brk=brk)

    def press(self, button, hold=None, after=0):
        """Bouncing press and release of nBTN_<button>; returns the time the release has settled."""
        net = f"nBTN_{button}"
        t = self.t + after
        hold = hold or 4 * self.dclk_period
        bounce = min(3000, self.dclk_period * 3 // 4)
        for k in range(6):
            self.at(t + k * bounce // 6, net, 0 if k % 2 == 0 else 1)
        self.at(t + bounce, net, 0)
        t2 = t + bounce + hold
        for k in range(6):
            self.at(t2 + k * bounce // 6, net, 1 if k % 2 == 0 else 0)
        self.at(t2 + bounce, net, 1)
        return t2 + bounce

    # ------------------------------------------------------------------ time
    def run(self, until, stop=None):
        """Advance to time `until` (ns), or until stop() is true after an event."""
        s = self.s
        while True:
            t = min(self.osc_next, self.s5_next, self.events[0][0] if self.events else 1 << 62)
            if t > until:
                self.t = until
                return False
            self.t = s.now = t
            if t == self.osc_next:
                s.set("OSC", 1 - s.get("OSC"))
                self.osc_next += OSC_HALF
            elif t == self.s5_next:
                self.s5 = 1 - self.s5
                s.set("CK555", self.s5)
                self.s5_next += S555[0] if self.s5 else S555[1]
            else:
                _, _, net, val = heapq.heappop(self.events)
                s.set(net, val)
            self._after_event()
            if self.problems:
                return True
            if stop and stop():
                return True

    def run_for(self, dt, stop=None):
        return self.run(self.t + dt, stop)

    # ------------------------------------------------------------------ checking
    def _after_event(self):
        s = self.s
        rises = [t for t, v in self.clk[self.ci:] if v == 1]
        changed = len(self.clk) > self.ci
        self.ci = len(self.clk)
        rst_new = self.rst[self.ri:]
        self.ri = len(self.rst)
        if len(rises) > 1:
            self.problems.append(f"t={self.t} ns: {len(rises)} CLK rising edges in one event (glitch)")
            return
        if changed and s.armed:
            c = s.contention()
            if c:
                self.problems.append(f"t={self.t} ns: bus contention: {c[:2]}")
        if any(v == 0 for _, v in rst_new) and s.get("RESET") == 0:
            self._reset_released()
            return
        if s.get("RESET") != 0:
            self.model = None
            return
        if rises and self.model is not None:
            self.edges += 1
            self._step()

    def _reset_released(self):
        s = self.s
        if not s.armed:
            s.errors.clear()              # power-up garbage before the first reset (no power-on reset, DL-019)
            s.armed = True
        self.released += 1
        self.edges = 0
        s.step_no = 0
        hs = self.board_state()
        p = HWPipe(self.words)
        p.mem[:ROM_END] = bytes(self.program[:ROM_END]).ljust(ROM_END, b"\xff")
        p.mem[ROM_END:] = bytes(self.ram)
        p.A, p.R, p.SP = hs["A"], list(hs["R"]), hs["SP"]
        p.Z, p.C, p.N, p.I = hs["Z"], hs["C"], hs["N"], 0
        p.IRH = hs["IRH"]
        p.port_read = port_read
        self.plog = []
        self.portlog.clear()
        p.port_write = lambda k, v: self.plog.append((k, v)) if k < 0x10 else None
        if hs["pc"] != 0 or hs["I"] != 0:
            self.problems.append(f"t={self.t} ns: after reset PC = {hs['pc']}, I = {hs['I']} (want 0, 0)")
        self.model = p

    def _step(self):
        p, s = self.model, self.s
        s.step_no = self.edges
        if p.halted:
            return
        p.clock()
        hs, ps = self.board_state(), pipe_state(p)
        flags = ("Z", "C", "N", "I")
        diff = [k for k in ps if k not in flags and hs[k] != ps[k]]
        if not hs["f_pending"]:
            diff += [k for k in flags if hs[k] != ps[k] and not (k == "Z" and hs["z_pending"])]
        if diff:
            self.problems.append(f"t={self.t} ns, step {self.edges}, PC {ps['pc']:04X}: "
                                 + ", ".join(f"{k} board {hs[k]!r} model {ps[k]!r}" for k in diff))
        if s.errors:
            self.problems.append("; ".join(s.errors[:3]))

    def board_state(self):
        s, w = self.s, self.s.word
        regs = [w([f"R{r}_{i}" for i in range(8)]) for r in range(4)]
        x, y = w([f"X{i}" for i in range(16)]), w([f"Y{i}" for i in range(16)])
        regs += [None if x is None else x & 0xFF, None if x is None else x >> 8,
                 None if y is None else y & 0xFF, None if y is None else y >> 8]
        return dict(A=w([f"A_{i}" for i in range(8)]), R=tuple(regs), pc=w([f"PC{i}" for i in range(16)]),
                    SP=w([f"SP{i}" for i in range(16)]), Z=s.get("FZ"), C=s.get("FC"), N=s.get("FN"),
                    I=s.get("FI"), IRH=w([f"IRH{i}" for i in range(8)]), z_pending=s.get("nZLD") == 0,
                    f_pending=s.get("nFLD") == 0)

    def in_fetch1(self):
        """Board in fetch step 1: pipeline DEST = IR_L, step counter (next step) = 2; model step 1."""
        s = self.s
        return (s.get("nD_IRL") == 0 and s.word([f"CNT{i}" for i in range(4)]) == 2
                and self.model is not None and self.model.step_no == 1)

    def stopped_for(self, dt):
        """True if CLK stays high with no edge for dt ns from now."""
        n = len(self.clk)
        self.run_for(dt)
        return len(self.clk) == n and self.s.get("CLK") == 1

    def pulse_check(self, trace, name, since=0):
        """Shortest high and low pulse of a traced net after time `since` must be >= OSC_HALF."""
        tr = [(t, v) for t, v in trace if t >= since]
        bad = []
        for (t0, v0), (t1, _) in zip(tr, tr[1:]):
            if t1 - t0 < OSC_HALF:
                bad.append(f"{name} {'high' if v0 else 'low'} for {t1 - t0} ns at t={t0}")
        return bad

    def final_compare(self):
        out = []
        if self.model is not None and bytes(self.ram) != bytes(self.model.mem[ROM_END:]):
            a = next(i for i in range(len(self.ram)) if self.ram[i] != self.model.mem[ROM_END + i])
            out.append(f"RAM differs at {ROM_END + a:04X}")
        if self.model is not None and self.portlog != self.plog:
            out.append(f"port writes differ: board {self.portlog[:6]} model {self.plog[:6]}")
        return out


# ---------------------------------------------------------------------- scenarios
def selftest_image():
    import run_diag
    mem, labels, lines = run_diag.build("cpu_selftest", write=False)
    return bytes(mem[:ROM_END]), labels, lines


def finish(b, name, ok, extra=(), since=0):
    probs = list(b.problems) + list(extra)
    probs += b.pulse_check(b.clk, "CLK", since) + b.pulse_check(b.tb, "TB", since)
    probs += b.final_compare()
    good = ok and not probs
    print(f"{name}: {'PASS' if good else 'FAIL'}")
    for p in probs[:4]:
        print("      ", p)
    return 0 if good else 1


def run_selftest(b, labels, lines, limit_ns):
    import run_diag
    b.run(limit_ns, stop=lambda: b.model is not None and b.model.halted)
    p = b.model
    ok = p is not None and p.halted and run_diag.result_ok("cpu_selftest", p, labels, lines, verbose=False)
    return ok, (run_diag.halt_label(p, labels) if p else "no model")


def sc_run_fast(words, seed):
    img, labels, lines = selftest_image()
    b = Bench(img, seed, words, run=True, fast=True)
    b.press("RST", after=1000)
    ok, where = run_selftest(b, labels, lines, 3_000_000)
    print(f"  RUN FAST: cpu_selftest halted at {where}, {b.edges} steps in lockstep")
    return finish(b, "run_fast", ok, since=b.rst[-1][0] if b.rst else 0)


def sc_run_slow_switching(words, seed):
    """RUN at SLOW, switch to FAST and back several times while cpu_selftest runs; reset in the middle."""
    img, labels, lines = selftest_image()
    b = Bench(img, seed, words, run=True, fast=False)
    b.press("RST", after=1000)
    b.run(60_000)
    since = b.rst[-1][0]
    b.run_for(400_000)
    slow_edges = b.edges
    for k in range(3):
        # k = 2: the toggle stays between its throws (both open) for 20 us, several 555 periods: both sides
        # are wanted and the enabled one must stay the only one
        brk = 20_000 if k == 2 else 2000
        b.toggle("FAST", brk=brk)
        b.run_for(150_000)
        b.toggle("SLOW", brk=brk)
        b.run_for(300_000)
    mid = b.edges
    r0 = b.released
    b.press("RST")                     # reset in the middle of the run (at SLOW)
    b.run_for(60_000)
    restarted = b.released == r0 + 1
    b.toggle("FAST")
    ok, where = run_selftest(b, labels, lines, b.t + 4_000_000)
    print(f"  RUN SLOW: {slow_edges} steps at SLOW, {mid} before the mid-run reset; after it cpu_selftest halted "
          f"at {where} ({b.edges} steps)")
    extra = [] if restarted else ["the mid-run reset did not restart the CPU"]
    return finish(b, "run_slow_switching_reset", ok and restarted, extra, since=since)


def sc_step_mode(words, seed):
    img, labels, lines = selftest_image()
    b = Bench(img, seed, words, run=False, fast=False)     # STEP mode, SLOW selected: stepping uses the oscillator
    extra = []
    b.run(3 * b.dclk_period + 5_000)      # power-up: a random RESET is released at the first debounce sample
    r0 = b.released
    t_rel = b.press("RST", after=500)
    b.run(t_rel + 2 * b.dclk_period + 20_000)
    since = b.rst[-1][0] if b.rst else 0
    if not (b.released == r0 + 1 and b.edges == 1 and b.in_fetch1() and b.stopped_for(20_000)):
        extra.append(f"after reset in STEP mode: {b.edges} steps, in fetch step 1: {b.in_fetch1()} "
                     "(want 1 step, stopped in fetch step 1 of the instruction at 0x0000)")
    # RESET asserts at once with the clock stopped
    t_press = b.t
    b.press("RST", hold=6 * b.dclk_period)
    b.run_for(3 * b.dclk_period)
    up = [t for t, v in b.rst if v == 1 and t >= t_press]
    if not up or up[0] - t_press > 2 * b.dclk_period + 3000:
        extra.append("RESET did not assert within two debounce periods with the clock stopped")
    b.run_for(8 * b.dclk_period)
    if not (b.released == r0 + 2 and b.edges == 1 and b.in_fetch1()):
        extra.append("second reset in STEP mode did not end in fetch step 1")
    steps_ok = 0
    for k in range(25):
        e0 = b.edges
        b.run(b.press("STEP") + 2 * b.dclk_period)
        if b.edges - e0 == 1 and b.stopped_for(5_000):
            steps_ok += 1
        else:
            extra.append(f"STEP press {k}: {b.edges - e0} steps (want 1)")
            break
    ist_ok, steps = 0, []
    for k in range(25):
        e0 = b.edges
        b.run(b.press("IST") + 2 * b.dclk_period)
        if b.in_fetch1() and b.stopped_for(5_000) and b.edges > e0:
            ist_ok += 1
            steps.append(b.edges - e0)
        else:
            extra.append(f"INSTRUCTION STEP press {k}: {b.edges - e0} steps, in fetch step 1: {b.in_fetch1()}")
            break
    print(f"  STEP: reset -> fetch step 1 at 0x0000; {steps_ok}/25 STEP presses gave one step each; "
          f"{ist_ok}/25 INSTRUCTION STEP presses stopped in fetch step 1 (steps per press {min(steps or [0])}-"
          f"{max(steps or [0])})")
    return finish(b, "step_mode", not extra, extra, since=since)


def sc_run_to_step(words, seed):
    img, labels, lines = selftest_image()
    b = Bench(img, seed, words, run=True, fast=True)
    b.press("RST", after=1000)
    b.run(60_000)
    since = b.rst[-1][0]
    extra = []
    for k in range(6):
        b.run_for(37_000 + 11_000 * k)
        b.toggle("STEP")
        b.run_for(10_000)
        if not (b.in_fetch1() and b.stopped_for(10_000)):
            extra.append(f"RUN -> STEP {k}: not stopped in fetch step 1 (model step {b.model.step_no})")
            break
        b.run(b.press("IST") + 2 * b.dclk_period)
        if not b.in_fetch1():
            extra.append(f"INSTRUCTION STEP after RUN -> STEP {k}: not in fetch step 1")
            break
        b.toggle("RUN")
    ok, where = run_selftest(b, labels, lines, b.t + 3_000_000)
    print(f"  RUN <-> STEP: 6 stops in fetch step 1, resumed; cpu_selftest halted at {where}")
    return finish(b, "run_to_step", ok and not extra, extra, since=since)


def sc_debounce_full(words, seed):
    """Real debounce clock (divider bit 15, 16.4 ms) and 5 ms of contact bounce: one step per press."""
    img, labels, lines = selftest_image()
    b = Bench(img, seed, words, dclk_bit=15, run=False, fast=True)
    extra = []
    # reset with 5 ms bounce
    def press_ms(button, hold_ms):
        net = f"nBTN_{button}"
        t = b.t + 1000
        for k in range(10):
            b.at(t + k * 500_000, net, k % 2)
        b.at(t + 5_000_000, net, 0)
        t2 = t + 5_000_000 + hold_ms * 1_000_000
        for k in range(10):
            b.at(t2 + k * 500_000, net, 1 - k % 2)
        b.at(t2 + 5_000_000, net, 1)
        return t2 + 5_000_000
    r0 = b.released
    b.run(press_ms("RST", 30) + 40_000_000)
    if not (b.released == r0 + 1 and b.in_fetch1()):
        extra.append(f"reset: released {b.released}, in fetch step 1 {b.in_fetch1()}")
    for k in range(2):
        e0 = b.edges
        b.run(press_ms("STEP", 40) + 40_000_000)
        if b.edges - e0 != 1:
            extra.append(f"STEP press {k} with 5 ms bounce: {b.edges - e0} steps (want 1)")
    print(f"  real debounce clock (61 Hz), 5 ms bounce: reset then 2 STEP presses, {b.edges} steps")
    return finish(b, "debounce_full", not extra, extra, since=b.rst[-1][0] if b.rst else 0)


def main(argv):
    quick = "--quick" in argv
    words = mc.load_words(ROOT / "build")
    fails = 0
    d, probs = clock.design()
    ics = [c for c in d.chips if not c.ptype.startswith(("LED", "SIP", "R1"))]
    print(f"clock module netlist: {len(ics)} ICs, {len(d.chips) - len(ics)} passives, static check: "
          f"{'OK' if not probs else probs}")
    fails += bool(probs)
    for fs in ("DIV2",):
        _, p2 = clock.design(fast_src=fs)
        if p2:
            print(f"  fast source {fs}: {p2}")
            fails += 1
    _, pc = combined(3)
    print(f"combined netlist (CPU board + clock module): static check {'OK' if not pc else pc[:3]}")
    fails += bool(pc)
    scen = [sc_run_fast, sc_step_mode, sc_run_to_step, sc_run_slow_switching]
    if not quick:
        scen.append(sc_debounce_full)
    for i, f in enumerate(scen):
        t0 = time.time()
        fails += f(words, 100 + i)
        print(f"       ({time.time() - t0:.0f} s)")
    print(f"\nFAILURES: {fails}")
    return fails


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
