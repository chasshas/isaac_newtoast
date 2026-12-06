#!/usr/bin/env python3
"""Simulate the I/O board netlist (hardware/ioboard.py, DL-020): its interface, on its own, and wired to the CPU board.

1. Interface: every I/O connector input of the I/O board is a net of the board that drives it (hardware/cpu.py,
   hardware/clock.py); the video card is not netlisted yet (VBLANK, VBUSY are driven by the test bench).
2. System run: the CPU board (real microcode ROM images) and the I/O board in one netlist, joined by net name.
   A test program (assembled here) scans the keyboard, reads both joysticks, writes SOUND and TONE, sends DCMD,
   DARG, a video write and a DDATA write to the ESP32 through the TX latch (polling STATUS b7 BUSY), reads two bytes from DDATA
   (polling STATUS b1 RXRDY) and ends with HLT. Stand-ins: a key matrix with three keys down (two in one column,
   so a selected row and an open row meet through the keys), joystick buttons, and an ESP32 that acknowledges
   after a delay, feeds the next byte as soon as RXRDY is 0 and drops its data lines right after each nRXSET
   pulse. RAM results, the ESP32's log and the latches are compared with expected values; every settled half step
   is checked for bus contention.
3. Board alone: tone frequency for several N (f = 15625 / (2 (256 - N)) Hz, DL-006) from 4 MHz oscillator
   periods, with DIV_RCO1 made as the clock module makes it (high for one oscillator period in 256); ESP32 absent
   (pull resistors) keeps TXBUSY clear; STATUS bits; RESET clears SOUND (b0 beeper, b1 tone on), TXBUSY and
   RXRDY; the tone is silent while SOUND b1 = 0 and stops when it is cleared (DL-032).

    python3 hardware/check_io.py            # full run
    python3 hardware/check_io.py --quick    # what tools/loop.sh runs (tone N = 255, 254, 240 only)
"""
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import isaac_newtoast as isa  # noqa: E402
import clock  # noqa: E402
import cpu  # noqa: E402
import ioboard  # noqa: E402
from sim import Sim  # noqa: E402
from parts import Z  # noqa: E402

PROGRAM = """
        ORG 0
        LDI  A,#0xFE        ; keyboard row 0 low
        ST   [IO:0x08]
        LD   [IO:0x09]      ; KCOL
        ST   [IO:0x20]
        LDI  A,#0xFB        ; row 2 low
        ST   [IO:0x08]
        LD   [IO:0x09]
        ST   [IO:0x21]
        LD   [IO:0x0A]      ; JOY
        ST   [IO:0x22]
        LD   [IO:0x0D]      ; JOY2
        ST   [IO:0x23]
        LDI  A,#3
        ST   [IO:0x0B]      ; SOUND b0 = 1 (beeper), b1 = 1 (tone on, DL-032)
        LDI  A,#0xC8
        ST   [IO:0x0C]      ; TONE N = 200
w1:     LD   [IO:0x07]
        BMI  w1
        LDI  A,#0x42
        ST   [IO:0x04]      ; DCMD
w2:     LD   [IO:0x07]
        BMI  w2
        LDI  A,#0x17
        ST   [IO:0x05]      ; DARG
w3:     LD   [IO:0x07]
        BMI  w3
        LDI  A,#0x99
        ST   [IO:0x02]      ; VDATA (the ESP32 snoops it)
w4:     LD   [IO:0x07]
        BMI  w4
        LDI  A,#0x66
        ST   [IO:0x06]      ; DDATA write (storage data byte)
rx1:    LD   [IO:0x07]
        AND  A,#2
        BEQ  rx1
        LD   [IO:0x06]      ; DDATA
        ST   [IO:0x24]
rx2:    LD   [IO:0x07]
        AND  A,#2
        BEQ  rx2
        LD   [IO:0x06]
        ST   [IO:0x25]
        LD   [IO:0x07]      ; STATUS at the end
        ST   [IO:0x26]
        HLT
"""

KEYS = {(0, 3), (2, 5), (4, 3)}     # (row, column) pressed; rows 0 and 4 share column 3
JOY = {"JOY_UP", "JOY_FIRE", "JOY2_LEFT"}
RX_BYTES = [0x5A, 0xC3]


class Keyboard:
    """Key matrix stand-in. A row is driven while its KROW latch bit is 0 (KRQr = 0: its 74HC125 is enabled) and
    then shows the level the 125 drives. A pressed key joins its row and column: a column is low when a pressed key
    in it sits on a row driven low, and an open row (KRQr = 1) is pulled low through its pressed keys by such a
    column (the passive matrix as seen by the nets; the stand-in never drives a row the 125 drives)."""
    def __init__(self, sim):
        self.chip = None
        idx = sim.idx
        self.krq = [idx[f"KRQ{r}"] for r in range(8)]
        self.rows = [idx[f"KROW{r}"] for r in range(8)]
        self.ins = self.krq + self.rows
        self.outs = [idx[f"KCOL{c}"] for c in range(8)] + [idx[f"KROW{r}"] for r in range(8)]
        self.tri = True

    def eval(self, v):
        driven = {r for r in range(8) if v[self.krq[r]] == 0}
        low_cols = {c for r, c in KEYS if r in driven and v[self.rows[r]] == 0}
        cols = [0 if c in low_cols else Z for c in range(8)]
        rows = [0 if r not in driven and v[self.krq[r]] == 1 and any((r, c) in KEYS for c in low_cols) else Z
                for r in range(8)]
        return cols + rows


class Esp32:
    """ESP32 stand-in, run at every half step: acks a TX write after `delay` steps; when RXRDY is 0 it puts the
    next byte on RXD0-7, pulses nRXSET and then drives other data (the DDATA latch must hold the byte)."""
    def __init__(self, sim, delay=25):
        self.s, self.delay = sim, delay
        self.log, self.rx, self.wait = [], list(RX_BYTES), 0
        for n, x in (("nTXACK_3V", 1), ("nRXSET_3V", 1), ("ERR_3V", 0)):
            sim.set(n, x)

    def poll(self, half):
        s = self.s
        if half and s.get("TXBUSY") == 1:
            self.wait += 1
            if self.wait >= self.delay:
                self.log.append((s.word(["TXID0", "TXID1", "TXID2"]), s.word([f"TXD{i}" for i in range(8)])))
                s.set("nTXACK_3V", 0)
                s.set("nTXACK_3V", 1)
                self.wait = 0
        if self.rx and s.get("RXRDY") == 0:
            x = self.rx.pop(0)
            for i in range(8):
                s.set(f"RXD{i}", x >> i & 1)
            s.set("nRXSET_3V", 0)
            s.set("nRXSET_3V", 1)
            for i in range(8):
                s.set(f"RXD{i}", (~x) >> i & 1)


def interface():
    """Every I/O connector input exists as a net on the board that drives it."""
    nets = {"cpu": set(cpu.build().nets), "clock": set(clock.build().nets)}
    out = []
    for n, src in ioboard.INPUTS.items():
        if src in nets:
            out.append((f"I/O input {n} is a net of the {src} board", n in nets[src], ""))
    return out


def system_run():
    mem, _, _ = isa.assemble(PROGRAM)
    d = cpu.build()
    ioboard.build(d)
    for n in ("OSC", "DIV_RCO1", "VBLANK", "VBUSY"):
        d.external(n, "test bench")
    d.materialize_passives(sips=set(cpu.MODULES))
    problems = d.finalize(cpu.MODULES + ioboard.MODULES)
    if problems:
        return [(f"static check: {p}", False, "") for p in problems]
    mcrom = [(ROOT / "build" / f"microcode_rom{c}.bin").read_bytes() for c in range(4)]
    flash = bytearray(b"\xff" * 0x20000)
    for a, x in mem.items():      # image 3 (0x18000): the image the CPU runs with the jumpers open (DL-028)
        flash[0x18000 + a] = x
    mems = {f"microcode_rom{c}": mcrom[c] for c in range(4)}
    mems["program"] = flash
    rng = random.Random(7)
    mems["RAM 0x8000-0xFFFF"] = ram = bytearray(rng.randrange(256) for _ in range(0x8000))
    s = Sim(d, mems, rng=rng)
    s.add(Keyboard(s))
    for n in ("JOY_UP", "JOY_DOWN", "JOY_LEFT", "JOY_RIGHT", "JOY_FIRE",
              "JOY2_UP", "JOY2_DOWN", "JOY2_LEFT", "JOY2_RIGHT", "JOY2_FIRE"):
        s.set(n, 0 if n in JOY else 1)
    for n, x in (("OSC", 0), ("DIV_RCO1", 0), ("VBLANK", 1), ("VBUSY", 0)):
        s.set(n, x)
    esp = Esp32(s)
    s.step_no = "reset"
    s.set("RST_REQ", 1)
    s.set("nRST_REQ", 0)                # DL-019: RESET asserts through the synchronizer's /PRE
    s.set("CLK", 0)
    s.settle(full=True)
    for _ in range(3):
        s.set("CLK", 1)
        s.set("CLK", 0)
    s.set("nRST_REQ", 1)
    s.set("RST_REQ", 0)
    s.set("CLK", 1)
    s.armed = True
    s.step_no = 0
    contention = []
    halted, same, last_pc = False, 0, None
    for _ in range(20_000):
        s.set("CLK", 0)
        c1 = s.contention()
        esp.poll(False)
        s.set("CLK", 1)
        s.step_no += 1
        c2 = s.contention()
        if (c1 or c2) and len(contention) < 5:
            contention.append((s.step_no, c1 or c2))
        esp.poll(True)
        pc = s.word([f"PC{i}" for i in range(16)])
        same = same + 1 if pc == last_pc else 0
        last_pc = pc
        if same >= 20:                  # HLT: PC stands still
            halted = True
            break
    got = {k: ram[0x7F00 + k] for k in range(0x20, 0x27)}
    want = {0x20: 0xFF & ~(1 << 3), 0x21: 0xFF & ~(1 << 5), 0x22: 0xEE, 0x23: 0xFB,
            0x24: RX_BYTES[0], 0x25: RX_BYTES[1], 0x26: 0x04}
    out = [("program ran to HLT", halted, f"{s.step_no} steps")]
    for k in want:
        out.append((f"RAM 0xFF{k:02X} = {want[k]:#04x}", got[k] == want[k], f"{got[k]:#04x}"))
    want_log = [(4, 0x42), (5, 0x17), (2, 0x99), (6, 0x66)]
    out.append((f"ESP32 log [(port, byte)] = {[(p, hex(x)) for p, x in want_log]}", esp.log == want_log,
                str([(p, hex(x)) for p, x in esp.log])))
    out.append(("SOUND b0 latched", s.get("SPK") == 1, str(s.get("SPK"))))
    out.append(("SOUND b1 (tone on) latched", s.get("TONE_EN") == 1, str(s.get("TONE_EN"))))
    out.append(("TONE latch = 200", s.word([f"TN{i}" for i in range(8)]) == 200,
                str(s.word([f"TN{i}" for i in range(8)]))))
    out.append(("KROW latch = 0xFB", s.word([f"KRQ{i}" for i in range(8)]) == 0xFB, ""))
    out.append(("no bus contention", not contention, str(contention[:2])))
    out.append(("no simulator errors", not s.errors, str(s.errors[:3])))
    return out


def board_alone(quick):
    out = []
    d, problems = ioboard.design()
    if problems:
        return [(f"static check: {p}", False, "") for p in problems]
    s = Sim(d, {}, rng=random.Random(3))
    for n in ioboard.INPUTS:
        s.set(n, 1 if n.startswith("n") else 0)
    s.set("CLK", 1)
    for n, x in (("nTXACK_3V", 0), ("nRXSET_3V", 1), ("ERR_3V", 0)):   # ESP32 absent: the pull resistors
        s.set(n, x)
    for i in range(8):
        s.set(f"RXD{i}", 0)
    s.settle(full=True)

    def write(port, x):
        for i in range(8):
            s.set(f"DB{i}", x >> i & 1)
        for i in range(3):
            s.set(f"AB{i}", port >> i & 1)
        s.set(f"nPW{port}", 0)
        s.set(f"nPW{port}", 1)

    def step():
        s.set("CLK", 0)
        s.set("CLK", 1)

    def read(sel):
        for i in range(8):              # the bench stops driving the data bus
            n = s.idx[f"DB{i}"]
            s.fixed.pop(n, None)
            s.v[n] = s.resolve(n)
        s.set(sel, 0)
        x = s.word([f"DB{i}" for i in range(8)])
        step()                           # the read select lasts one step
        s.set(sel, 1)
        return x

    s.set("RESET", 1)
    s.set("RESET", 0)
    write(4, 0x42)
    step()
    out.append(("ESP32 absent: TXBUSY stays clear after a DCMD write", s.get("TXBUSY") == 0, ""))
    s.set("VBUSY", 1)
    step()
    x = read("nPR7")
    out.append(("STATUS with VBUSY = 1 reads 0x90 (b4 VBUSY, b7 BUSY)", x == 0x90, f"{x:#04x}"))
    s.set("VBUSY", 0)
    s.set("VBLANK", 1)
    step()
    x = read("nPR7")
    out.append(("STATUS with VBLANK = 1 reads 0x04", x == 0x04, f"{x:#04x}"))
    # ESP32 present: TX, RX handshake on the board alone, then RESET clears the flags
    s.set("nTXACK_3V", 1)
    write(5, 0x3C)
    out.append(("TX latch: port 5, byte 0x3C, TXBUSY = 1",
                (s.word(["TXID0", "TXID1", "TXID2"]), s.word([f"TXD{i}" for i in range(8)]), s.get("TXBUSY"))
                == (5, 0x3C, 1), ""))
    for i in range(8):
        s.set(f"RXD{i}", 0xA5 >> i & 1)
    s.set("nRXSET_3V", 0)
    s.set("nRXSET_3V", 1)
    for i in range(8):
        s.set(f"RXD{i}", 0)
    step()
    x = read("nPR7")
    out.append(("STATUS after an RX byte and a TX write reads 0x87 (b0 TXBUSY, b1 RXRDY, b2, b7)", x == 0x87,
                f"{x:#04x}"))
    write(11, 0x03)
    out.append(("SOUND 0x03 sets b0 beeper and b1 tone on", (s.get("SPK"), s.get("TONE_EN")) == (1, 1),
                str((s.get("SPK"), s.get("TONE_EN")))))
    s.set("RESET", 1)
    s.set("RESET", 0)
    flags = (s.get("SPK"), s.get("TONE_EN"), s.get("TXBUSY"), s.get("RXRDY"))
    out.append(("RESET clears SOUND b0 and b1, TXBUSY and RXRDY", flags == (0, 0, 0, 0), str(flags)))
    x = read("nPR6")
    out.append(("DDATA holds the ESP32 byte after its data lines changed: 0xA5", x == 0xA5, f"{x:#04x}"))
    # tone: frequency from oscillator periods; DIV_RCO1 high for one OSC period in 256 (clock module divider)
    div = 0

    def run_osc(periods):
        """Run the oscillator; return the periods at which TONE changed."""
        nonlocal div
        last, edges = s.get("TONE"), []
        for t in range(periods):
            s.set("OSC", 1)                  # rising edge: the counters sample DIV_RCO1 of the period that ends
            div = (div + 1) & 0xFF
            s.set("DIV_RCO1", int(div == 255))
            s.set("OSC", 0)
            x = s.get("TONE")
            if x != last:
                edges.append(t)
                last = x
        return edges

    # tone off after RESET (SOUND b1 = 0): TONE stays 0 for several half periods of N = 255 (DL-032)
    write(12, 255)
    edges = run_osc(65536 + 4 * 256 + 600)   # the divider starts anywhere: up to 256 ticks to the first reload
    out.append(("tone off after RESET: TONE stays 0 with N = 255", not edges and s.get("TONE") == 0,
                f"{len(edges)} edges, TONE {s.get('TONE')}"))
    write(11, 0x02)                          # SOUND b1 = 1: tone on (beeper off)
    for n in ((255, 254, 240) if quick else (255, 254, 200, 0)):
        write(12, n)
        want_half = 256 * (256 - n)          # oscillator periods per half period of the tone
        # the divider starts anywhere (no clear): the first reload can take up to 256 ticks
        edges = run_osc(65536 + 3 * want_half + 600)
        halves = [b - a for a, b in zip(edges[1:], edges[2:])]
        f = 4e6 / (2 * halves[-1]) if halves else 0
        out.append((f"TONE N = {n}: half period {want_half} oscillator periods, "
                    f"f = {15625 / (2 * (256 - n)):.1f} Hz", bool(halves) and all(h == want_half for h in halves),
                    f"measured {halves[:3]} -> {f:.1f} Hz"))
    write(12, 255)                           # fast reloads again, so a tone that kept running would show edges
    run_osc(65536 + 600)
    write(11, 0x00)                          # SOUND b1 = 0: the tone stops at once and stays 0
    stopped = s.get("TONE")
    edges = run_osc(4 * 256 + 600)
    out.append(("SOUND b1 = 0 stops the tone: TONE 0, no edges", stopped == 0 and not edges,
                f"TONE {stopped}, {len(edges)} edges"))
    out.append(("no simulator errors", not s.errors, str(s.errors[:3])))
    return out


def main(argv):
    quick = "--quick" in argv
    fails = 0
    for title, fn in (("I/O connector", interface), ("I/O board alone", lambda: board_alone(quick)),
                      ("CPU board + I/O board", system_run)):
        print(f"== {title}")
        for name, ok, info in fn():
            print(("ok    " if ok else "FAIL  ") + name + (f"  [{info}]" if info else ""))
            fails += not ok
    print("PROBLEMS:", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
