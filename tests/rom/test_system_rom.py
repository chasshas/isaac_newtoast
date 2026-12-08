#!/usr/bin/env python3
"""System ROM check without hardware (DL-026).

Runs build/rom/system_rom.bin (built here from rom/system.asm) on the emulator (isaac_newtoast.CPU), and the
boot also on the microcode model (microcode.PipeCPU with the real microcode ROM images), against a model of
the machine's ports:
  - video card (DL-013 / DL-022): VADDR_L/H, VDATA with auto-increment, VCTRL; after every VDATA write BUSY
    stays 1 for a random 5-130 CPU steps (one write per line while the picture is shown); a write to ports
    0-3 while BUSY is 1 is a contract violation; registers 0x1000-0x1FFF decode address bits 1-0 only,
    0x3000-0x7FFF ignore writes; video RAM powers up random;
  - keyboard (DL-020): KROW (a 0 bit selects a row), KCOL (a selected row's pressed keys read 0); every key
    bounces for 2 ms when pressed and released (4 MHz steps);
  - ESP32 link (DL-020): bytes for DDATA with RXRDY; optionally TXBUSY (STATUS b0, part of BUSY) after every
    write to ports 0-6.
Checks: the boot writes font, palette and registers before the display is enabled; the whole video memory
afterwards (font page 0 + inverse, palette bank 0, 2048 characters, 2048 attributes); the screen as text
against a terminal model of every command typed or sent (D, M, G, C, Intel HEX with good and bad records,
BRK trap, backspace, Shift, unknown command, scrolling through ROWOFF); no port-contract violation; RAM
contents after M and Intel HEX. Writes a picture of the final screen to tests/results/system_rom_screen.png.

    python3 tests/rom/test_system_rom.py [--quick]     (--quick: no microcode-model boot)
"""
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "rom"))
import isaac_newtoast as d  # noqa: E402
import build as rom_build  # noqa: E402
import gen_font  # noqa: E402

MHZ = 4
COLS, ROWS = 40, 30
BANNER = "ISAAC NEWTOAST REV 4  SYSTEM ROM\rD aaaa  M aaaa bb..  G aaaa  C  :hex\rGAMES: G 1000 SNAKE  G 1008 BLOCKS\r"
failures = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        failures.append(what)
    return ok


# ------------------------------------------------------------------------------------------- machine model
class Machine:
    def __init__(self, cpu, seed, esp32=False):
        self.cpu = cpu
        self.rng = random.Random(seed)
        self.vmem = bytearray(self.rng.randrange(256) for _ in range(0x10000))
        self.vaddr = self.rng.randrange(0x10000)
        self.vctrl = 0
        self.vbusy_until = 0
        self.esp32 = esp32
        self.txbusy_until = 0
        self.violations = []
        self.enable_snapshot = None   # (font, palette, regs) when VCTRL b0 went 0 -> 1
        self.krow = self.rng.randrange(256)
        self.keys = []                # (t_down, t_up, row, col)
        self.rx = []                  # bytes waiting for DDATA
        self.rx_ready_at = None
        self.rx_byte = None
        self.vwrites = 0
        self.sound = 0                # SOUND (DL-032): b0 beeper, b1 tone on; cleared by RESET
        self.sound_writes = []
        cpu.port_read = self.port_read
        cpu.port_write = self.port_write

    @property
    def t(self):
        return self.cpu.cycles

    def busy(self):
        return self.t < self.vbusy_until or (self.esp32 and self.t < self.txbusy_until)

    # ---- video card
    def vstore(self, a, v):
        if a < 0x1000 or 0x2000 <= a < 0x3000 or a >= 0x8000:
            self.vmem[a] = v
        elif a < 0x2000:
            self.vmem[0x1000 | (a & 3)] = v      # registers alias every 4 bytes (DL-022)

    def port_write(self, k, v):
        if k <= 3 and self.busy():
            self.violations.append(f"write to port {k} while BUSY at step {self.t} (pc {self.cpu.ipc:04X})")
        if self.esp32 and k <= 6:
            self.txbusy_until = self.t + self.rng.randrange(10, 60)
        if k == 0:
            self.vaddr = (self.vaddr & 0xFF00) | v
        elif k == 1:
            self.vaddr = (v << 8) | (self.vaddr & 0xFF)
        elif k == 2:
            self.vstore(self.vaddr, v)
            self.vaddr = (self.vaddr + 1) & 0xFFFF
            self.vbusy_until = self.t + self.rng.randrange(5, 131)
            self.vwrites += 1
        elif k == 3:
            if v & 1 and not self.vctrl & 1:
                self.enable_snapshot = (bytes(self.vmem[0x8000:0x8800]), bytes(self.vmem[0x2000:0x2010]),
                                        bytes(self.vmem[0x1000:0x1004]))
            self.vctrl = v
        elif k == 8:
            self.krow = v
        elif k == 0x0B:
            self.sound = v
            self.sound_writes.append(v)

    def port_read(self, k):
        t = self.t
        if k == 7:
            rxrdy = self.rx_byte is not None
            tx = self.esp32 and t < self.txbusy_until
            vb = t < self.vbusy_until
            return (0x80 if (tx or vb) else 0) | (0x10 if vb else 0) | (2 if rxrdy else 0) | (1 if tx else 0)
        if k == 9:
            col = 0xFF
            for down, up, r, c in self.keys:
                if not (self.krow >> r) & 1 and self.key_closed(t, down, up):
                    col &= ~(1 << c)
            return col
        if k == 6:
            b = self.rx_byte if self.rx_byte is not None else 0xFF
            self.rx_byte = None
            self.rx_ready_at = t + self.rng.randrange(20, 200)
            return b
        return 0xFF

    def key_closed(self, t, down, up):
        bounce = 2000 * MHZ
        if t < down or t >= up + bounce:
            return False
        if t < down + bounce or t >= up:   # bouncing: closed and open in 37-step pieces
            return ((t - (down if t < down + bounce else up)) // 37) % 2 == 0
        return True

    def tick(self):
        if self.rx_byte is None and self.rx and (self.rx_ready_at is None or self.t >= self.rx_ready_at):
            self.rx_byte = self.rx.pop(0)

    # ---- views
    def screen(self):
        rowoff, coloff = self.vmem[0x1000] & 31, self.vmem[0x1001] & 63
        out = []
        for r in range(ROWS):
            p = (rowoff + r) % 32
            out.append(bytes(self.vmem[p * 64 + (coloff + c) % 64] for c in range(COLS)))
        return out


def text_of(row):
    return "".join(chr(b) if 0x20 <= b < 0x7F else ("#" if b == 0xA0 else "~") for b in row)


# ------------------------------------------------------------------------------------------- terminal model
class Term:
    """What the screen should show: the monitor's putc rules (wrap after column 39, CR = new line)."""

    def __init__(self):
        self.lines = [""]
        self.wrapped = [False]          # the line began by a wrap after column 39 (not by CR)

    def put(self, s):
        """s as getline echoes it: BS at column 0 of a wrapped line goes back to the row above."""
        for ch in s:
            if ch == "\r":
                self.lines.append("")
                self.wrapped.append(False)
            elif ch == "\b":
                if not self.lines[-1] and self.wrapped[-1]:
                    self.lines.pop()
                    self.wrapped.pop()
                if self.lines[-1]:
                    self.lines[-1] = self.lines[-1][:-1]
            else:
                self.lines[-1] += ch
                if len(self.lines[-1]) == COLS:
                    self.lines.append("")
                    self.wrapped.append(True)

    def screen(self, cursor=True):
        rows = self.lines[-ROWS:] if len(self.lines) >= ROWS else self.lines + [""] * (ROWS - len(self.lines))
        rows = [r.ljust(COLS) for r in rows]
        if cursor:
            i = min(len(self.lines), ROWS) - 1
            rows[i] = rows[i][:len(self.lines[-1])] + "#" + rows[i][len(self.lines[-1]) + 1:]
        return rows


# ------------------------------------------------------------------------------------------- driver
class Run:
    def __init__(self, img, labels, seed, cpu=None, esp32=False):
        self.cpu = cpu or d.CPU()
        self.cpu.mem[:0x8000] = img
        rng = random.Random(seed + 1)
        self.cpu.mem[0x8000:] = bytes(rng.randrange(256) for _ in range(0x8000))
        self.m = Machine(self.cpu, seed, esp32)
        self.labels = labels
        self.keymap = {}
        for shift, base in ((0, labels["KEYMAP"]), (1, labels["KEYMAP_S"])):
            for i in range(64):
                ch = img[base + i]
                if ch and i != 56 and (chr(ch), 0) not in self.keymap.values():
                    self.keymap.setdefault(chr(ch), (i, shift))

    def step(self):
        self.m.tick()
        if hasattr(self.cpu, "clock"):
            if not self.cpu.clock():
                raise RuntimeError("halted")
        else:
            if self.cpu.halted:
                raise RuntimeError(f"halted at {self.cpu.pc:04X}")
            self.cpu.step()

    def run_to(self, label, limit):
        """Run until PC is at label (an instruction start) or limit steps pass. True if reached."""
        target = self.labels[label]
        end = self.cpu.cycles + limit
        while self.cpu.cycles < end:
            self.step()
            if self.cpu.pc == target and self.at_boundary():
                return True
        return False

    def at_boundary(self):
        return getattr(self.cpu, "step_no", 0) == 0

    def idle_in_getline(self, limit=4_000_000):
        """Run until the monitor waits for a key with nothing left to do: inside getc, all keys released,
        nothing queued from the ESP32."""
        end = self.cpu.cycles + limit
        while self.cpu.cycles < end:
            if not self.run_to("getc", end - self.cpu.cycles):
                return False
            m = self.m
            if not m.rx and m.rx_byte is None and all(self.cpu.cycles > up + 2000 * MHZ for _, up, _, _ in m.keys):
                return True
        return False

    def type_text(self, s, hold_ms=12, gap_ms=12):
        """Press keys one after another (Shift where the character is only in KEYMAP_S), run through them."""
        t = self.cpu.cycles + 10 * 1000 * MHZ   # the scanner arms after 24 key-up scans (about 4 ms)
        for ch in s:
            code, shift = self.keymap["\r" if ch == "\n" else ch]
            down, up = t, t + hold_ms * 1000 * MHZ
            if shift:
                self.m.keys.append((down - 4000, up + 4000, 7, 0))
            self.m.keys.append((down, up, code // 8, code % 8))
            t = up + gap_ms * 1000 * MHZ
        while self.cpu.cycles < t + 3000 * MHZ:
            self.step()

    def send(self, s):
        self.m.rx += list(s.encode("ascii"))


# ------------------------------------------------------------------------------------------- checks
def expected_video(img, labels):
    font = gen_font.font_bytes()
    pal = img[labels["PALETTE"]:labels["PALETTE"] + 16]
    return font + bytes(b ^ 0xFF for b in font), pal


def boot_checks(r, img, labels, name):
    m = r.m
    ok = r.run_to("getc", 3_000_000)
    check(ok, f"{name}: boot reaches the monitor's getc")
    font, pal = expected_video(img, labels)
    snap = m.enable_snapshot
    check(snap is not None and snap[0] == font and snap[1] == pal and snap[2] == b"\0\0\0\0",
          f"{name}: font page 0 (0x00-0x7F + inverse), palette bank 0 and the four registers written before "
          "VCTRL b0 = 1 (DL-013)")
    check(m.vctrl == 1, f"{name}: VCTRL = 1 (display on, palette bank mode)")
    check(bytes(m.vmem[0x0800:0x1000]) == bytes([0x0F]) * 2048, f"{name}: all 2048 attributes = 0x0F")
    used = {p * 64 + c for p in range(4) for c in range(COLS)}   # banner (3 lines) and the prompt
    check(all(m.vmem[a] == 0x20 for a in range(0x800) if a not in used), f"{name}: the rest of the character RAM is spaces")
    check(not m.violations, f"{name}: no write to ports 0-3 while BUSY ({len(m.violations)} violations"
          f"{': ' + m.violations[0] if m.violations else ''})")
    if hasattr(r.cpu, "port_range_ptr"):   # emulator debug aid (DL-016)
        check(r.cpu.port_range_ptr is None, f"{name}: no pointer or stack access to 0xFF00-0xFF1F")
        check(r.cpu.rom_write is None, f"{name}: no store to the program ROM 0x0000-0x7FFF (DL-036)")
    return m.vwrites, r.cpu.cycles


def screen_ok(r, term, what, cursor=True):
    got = [text_of(row) for row in r.m.screen()]
    want = term.screen(cursor)
    ok = got == want
    check(ok, what)
    if not ok:
        for i, (g, w) in enumerate(zip(got, want)):
            if g != w:
                print(f"      row {i:2}: got  |{g}|\n              want |{w}|")
    return ok


def dump_lines(mem, a):
    out = []
    for i in range(8):
        b = [mem[(a + 8 * i + j) & 0xFFFF] for j in range(8)]
        out.append(f"{(a + 8 * i) & 0xFFFF:04X}" + "".join(f" {x:02X}" for x in b) + " "
                   + "".join(chr(x) if 0x20 <= x < 0x7F else "." for x in b) + "\r")
    return "".join(out)


def ihex(addr, data, rtype=0, bad=False):
    rec = [len(data), addr >> 8, addr & 0xFF, rtype] + list(data)
    cs = (-sum(rec)) & 0xFF
    if bad:
        cs ^= 1
    return ":" + "".join(f"{x:02X}" for x in rec + [cs])


def render(m, path):
    from PIL import Image
    im = Image.new("RGB", (320, 240))
    px = im.load()
    rowoff, coloff, page, bank = m.vmem[0x1000] & 31, m.vmem[0x1001] & 63, m.vmem[0x1002] & 15, m.vmem[0x1003]
    for y in range(240):
        for x in range(320):
            a = ((rowoff + y // 8) % 32) * 64 + (coloff + x // 8) % 64
            c, t = m.vmem[a], m.vmem[0x800 + a]
            bit = m.vmem[0x8000 + page * 2048 + c * 8 + y % 8] >> (7 - x % 8) & 1
            v = m.vmem[0x2000 + (bank << 4 | ((t & 15) if bit else t >> 4))]
            px[x, y] = ((v >> 5) * 255 // 7, (v >> 2 & 7) * 255 // 7, (v & 3) * 255 // 3)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.resize((640, 480), Image.NEAREST).save(path)


def keymap_table(img, labels):
    """Markdown table of KEYMAP / KEYMAP_S as rom/README.md shows it."""
    names = {0: "", 0x08: "BS", 0x0D: "Enter", 0x1B: "Esc", 0x20: "Space", 0x60: "grave", 0x7C: "\\|"}

    def name(b):
        return names.get(b, chr(b).replace("|", "\\|").replace("`", "\\`"))
    rows = ["| row \\ column | " + " | ".join(str(c) for c in range(8)) + " |", "|---" * 9 + "|"]
    for r in range(8):
        cells = []
        for c in range(8):
            if r * 8 + c == 56:
                cells.append("**Shift**")
                continue
            a, b = img[labels["KEYMAP"] + r * 8 + c], img[labels["KEYMAP_S"] + r * 8 + c]
            cells.append(f"`{name(a)}`" + (f" / `{name(b)}`" if b != a else "") if a else "")
        rows.append(f"| {r} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def main(argv):
    quick = "--quick" in argv
    check(gen_font.OUT.read_text(encoding="utf-8") == gen_font.text(), "rom/font.inc is what rom/gen_font.py writes")
    img, labels = rom_build.build()
    check(len(img) == 0x8000, "build/rom/system_rom.bin is 32 KB")
    entries = {0x0000: "reset", 0x0008: "trap_brk", 0x0010: "trap_nmi", 0x0020: "putc", 0x0028: "getc",
               0x0030: "puthex", 0x0038: "warm"}
    ok = True
    for a, name in entries.items():
        want, _, _ = d.assemble(f"ORG 0x{a:04X}\nJMPF 0x{labels[name]:04X}")
        ok &= all(img[x] == v for x, v in want.items())
    check(ok, "vectors 0x0000 / 0x0008 / 0x0010 and the entry table 0x0020-0x0038 jump to their routines")
    check(img[labels["KEYMAP"] + 8 * 1 + 5] == ord("D") and img[labels["KEYMAP"] + 8 * 7 + 2] == 0x0D,
          "KEYMAP: 'D' at row 1 column 5, Enter at row 7 column 2 (PROPOSED layout as documented)")
    readme = (ROOT / "rom" / "README.md").read_text(encoding="utf-8")
    table = keymap_table(img, labels)
    if "--print-keymap" in argv:
        print(table)
    check(table in readme, "rom/README.md shows the keyboard map of the ROM (KEYMAP / KEYMAP_S)")

    # ---- boot, emulator, no ESP32
    r = Run(img, labels, seed=26)
    writes, steps = boot_checks(r, img, labels, "boot (emulator)")
    print(f"      boot: {writes} video writes, {steps} steps = {steps / MHZ / 1000:.1f} ms at {MHZ} MHz")
    term = Term()
    term.put(BANNER + "*")
    screen_ok(r, term, "boot screen: banner, help line, prompt with the block cursor")

    # ---- keyboard: M, D, backspace, Shift (lower case), unknown command
    r.type_text("M 8100 12 34 AB\n")
    term.put("M 8100 12 34 AB\r*")
    check(bytes(r.cpu.mem[0x8100:0x8103]) == b"\x12\x34\xAB", "keyboard: M 8100 12 34 AB stores the three bytes")
    r.type_text("m 8103 cd\n")
    term.put("m 8103 cd\r*")
    check(r.cpu.mem[0x8103] == 0xCD, "keyboard with Shift: m 8103 cd (lower case) stores CD")
    r.type_text("D 819\b00\n")
    check(r.idle_in_getline(), "monitor idle after D")
    term.put("D 8100\r" + dump_lines(r.cpu.mem, 0x8100) + "*")
    screen_ok(r, term, "keyboard: D 819<BS>00 dumps 8100-813F (bytes and characters as RAM holds them)")
    r.type_text("X\n")
    term.put("X\r?\r*")
    r.type_text("M 7000 01\n")
    term.put("M 7000 01\r?\r*")
    check(r.idle_in_getline(), "monitor idle")
    screen_ok(r, term, "unknown command and M into the ROM area print ?")

    # ---- ESP32: Intel HEX, G, BRK
    prog = """
        ORG 0x8200
        LDI  A,#'H'
        LDP  X,#0x0020
        CALL X
        LDI  A,#'I'
        LDP  X,#0x0020
        CALL X
        LDP  X,#0x0030
        LDI  A,#0x3C
        CALL X
        LDI  A,#0x0D
        LDP  X,#0x0020
        CALL X
        RET
        ORG 0x8240
        LDI  A,#0x5A
        BRK  #1
    """
    pm, plab, _ = d.assemble(prog)
    code = bytes(pm[a] for a in sorted(pm) if a < 0x8240)
    brk = bytes(pm[a] for a in sorted(pm) if a >= 0x8240)
    recs = [ihex(0x8200 + i, code[i:i + 16]) for i in range(0, len(code), 16)] + [ihex(0x8240, brk)]
    for rec in recs:
        r.send(rec + "\n")
        term.put(rec + "\r*")
    bad = ihex(0x8300, b"\x99\x98", bad=True)
    r.send(bad + "\r\n")
    term.put(bad + "\rERR\r*")
    r.send(ihex(0, b"", rtype=1) + "\n")
    term.put(":00000001FF\rOK\r*")
    check(r.idle_in_getline(), "monitor idle after the Intel HEX lines")
    check(bytes(r.cpu.mem[0x8200:0x8200 + len(code)]) == code and bytes(r.cpu.mem[0x8240:0x8240 + len(brk)]) == brk,
          f"ESP32 Intel HEX: {len(recs)} data records stored in RAM")
    check(r.cpu.mem[0x8300] != 0x99 or r.cpu.mem[0x8301] != 0x98, "Intel HEX with a bad checksum stores nothing")
    screen_ok(r, term, "Intel HEX lines echoed (wrapped at 40 columns), ERR for the bad checksum, OK for end of file")
    r.send("G 8200\n")
    term.put("G 8200\rHI3C\r*")
    check(r.idle_in_getline(), "monitor idle after G")
    screen_ok(r, term, "G 8200 runs the program: putc / puthex through the entry table, RET back to the monitor")
    r.send("g 8240\n")
    term.put("g 8240\rBRK 8244 A=5A\r*")
    check(r.idle_in_getline(), "monitor idle after the BRK")
    screen_ok(r, term, "BRK in a program: BRK pppp A=aa (return address), back to the monitor")

    # ---- scrolling
    for a in (0x8100, 0x8140, 0x8180, 0x81C0):
        r.send(f"D {a:04X}\n")
        term.put(f"D {a:04X}\r" + dump_lines(r.cpu.mem, a) + "*")
        check(r.idle_in_getline(), f"monitor idle after D {a:04X}")
    check(r.m.vmem[0x1000] != 0, f"screen scrolled through ROWOFF (now {r.m.vmem[0x1000]})")
    screen_ok(r, term, "after scrolling the 30 visible rows are the last 30 lines of the session")
    # ---- backspace back over a wrapped line, on the bottom row (the wrap scrolls the screen)
    typed = "D 8100" + " " * 30 + "9" * 9           # 45 characters: the last 6 on the next row
    r.send(typed + "\b" * 9 + "\n")
    term.put(typed + "\b" * 9 + "\r" + dump_lines(r.cpu.mem, 0x8100) + "*")
    check(r.idle_in_getline(), "monitor idle after a line edited back over its wrap")
    screen_ok(r, term, "backspace at column 0 of a wrapped line goes back to the row above (screen = line buffer)")
    check(not r.m.violations, f"session: no write to ports 0-3 while BUSY ({len(r.m.violations)})")
    check(r.cpu.port_range_ptr is None,
          "session: no pointer or stack access to 0xFF00-0xFF1F")
    check(r.cpu.rom_write is None, "session: no store to the program ROM 0x0000-0x7FFF (DL-036)")
    render(r.m, ROOT / "tests" / "results" / "system_rom_screen.png")
    # ---- a program that uses the monitor's fast-page bytes and changes the video registers and palette
    vw = "w{n}: TSTV [IO:7]\n        BMI w{n}\n"
    scrib = "        ORG 0x8280\n        LDI A,#0xFF\n" + "".join(f"        ST [IO:0x{k:02X}]\n" for k in range(0xDC, 0xF0))
    for n, (port, val) in enumerate([(0, 0x01), (1, 0x10), (2, 5), (2, 7), (2, 3), (0, 0x00), (1, 0x20), (2, 0x55)]):
        scrib += vw.format(n=n) + f"        LDI A,#0x{val:02X}\n        ST [IO:{port}]\n"
    scrib += "        RET\n"
    sm, _, _ = d.assemble(scrib)
    scode = bytes(sm[a] for a in sorted(sm))
    for i in range(0, len(scode), 16):
        r.send(ihex(0x8280 + i, scode[i:i + 16]) + "\n")
    r.send("G 8280\n")
    check(r.idle_in_getline(), "monitor idle after a program that overwrote 0xFFDC-0xFFEF and the video registers")
    v = r.m.vmem
    check(v[0x1001] == 0 and v[0x1002] == 0 and v[0x1003] == 0 and r.m.vctrl == 1 and v[0x1000] == 31,
          "after G: resync rewrote COLOFF = FONTPAGE = PALBANK = 0, VCTRL = 1, ROWOFF from its clamped variable (31)")
    r.send("D 8100\n")
    check(r.idle_in_getline(), "monitor idle after D")
    got = [text_of(x).rstrip() for x in r.m.screen()]
    want = ["*D 8100"] + dump_lines(r.cpu.mem, 0x8100).rstrip("\r").split("\r") + ["*#"]
    if not check(got[-10:] == want, "after G: the monitor works on (prompt on the bottom row, D output, scrolling)"):
        print("\n".join(f"      |{g}|" for g in got[-12:]))
    r.send("C\n")
    check(r.idle_in_getline(), "monitor idle after C")
    font, pal = expected_video(img, labels)
    v = r.m.vmem
    check(bytes(v[0x8000:0x8800]) == font and bytes(v[0x2000:0x2010]) == pal and bytes(v[0x1000:0x1004]) == b"\0" * 4
          and bytes(v[0x800:0x1000]) == b"\x0f" * 2048 and r.m.vctrl == 1,
          "C repeats the video set-up: font, palette (entry 0 was overwritten), registers, attributes")
    term = Term()
    term.put("*")
    screen_ok(r, term, "C clears the screen; prompt at the top")
    check(not r.m.violations, f"whole session: no write to ports 0-3 while BUSY ({len(r.m.violations)})")

    # ---- SOUND off after a program returns or stops with BRK; the monitor's own memory (line buffer
    #      0xFC00-0xFC4F, stack page 0xFE00-0xFEFF, variables 0xFFDC-0xFFEF) and the port range
    #      0xFF00-0xFF1F (RAM to a pointer store, DL-016): M and Intel HEX check every byte's address and
    #      store nothing on ERR (follow-ups 2026-12-08)
    r5 = Run(img, labels, seed=29)
    r5.run_to("getc", 3_000_000)
    snd = d.assemble("""
        ORG 0x8300
        LDI  A,#0x80
        ST   [IO:0x0C]
        LDI  A,#0x03
        ST   [IO:0x0B]
        RET
        ORG 0x8310
        LDI  A,#0x03
        ST   [IO:0x0B]
        BRK  #2
    """)[0]
    for a0 in (0x8300, 0x8310):
        r5.send(ihex(a0, bytes(snd[a] for a in sorted(snd) if a0 <= a < a0 + 16)) + "\n")
    r5.send("G 8300\n")
    check(r5.idle_in_getline() and 3 in r5.m.sound_writes and r5.m.sound == 0,
          f"SOUND: a program that returns with the beeper and the tone on (SOUND 0x03) is silenced (SOUND = "
          f"{r5.m.sound:#04x})")
    r5.m.sound_writes.clear()
    r5.send("G 8310\n")
    check(r5.idle_in_getline() and 3 in r5.m.sound_writes and r5.m.sound == 0,
          f"SOUND: a program that stops with BRK and the sound on is silenced (SOUND = {r5.m.sound:#04x})")
    check(all(v == 0 for v in r5.m.sound_writes if v != 3), "SOUND: the monitor writes only 0 (b2-b7 reserved)")
    check(not r5.m.violations, f"SOUND session: no write to ports 0-3 while BUSY ({len(r5.m.violations)})")
    r4 = Run(img, labels, seed=28)
    r4.run_to("getc", 3_000_000)
    term = Term()
    term.put(BANNER + "*")
    mem = r4.cpu.mem
    refused = [("M FEF0 " + " ".join(["A5"] * 16), 0xFEF0, 16), ("M FBFE 5A 5A 5A", 0xFBFE, 3),
               ("M FFDA 5A 5A 5A", 0xFFDA, 3), ("M FFFF 5A 5A", 0xFFFF, 1),
               ("M FF00 5A", 0xFF00, 1), ("M FF1F 5A", 0xFF1F, 1)]
    for line, a, n in refused:
        before = bytes(mem[a:a + n])
        r4.type_text(line + "\n")
        term.put(line + "\rERR\r*")
        after = bytes(mem[a:a + n])
        v = int(line.split()[2], 16)          # the stack page changes anyway (calls): count the written value there
        same = after.count(v) <= before.count(v) if a >> 8 == 0xFE else after == before
        check(r4.idle_in_getline() and same,
              f"M into the monitor's memory, the port range or past 0xFFFF refused, nothing stored: {line[:16]}..")
    recs = [ihex(0xFEF8, bytes([0xA5] * 8)), ihex(0xFBF8, bytes([0x5A] * 16)), ihex(0xFFD0, bytes([0x5A] * 16)),
            ihex(0xFC40, bytes([0x5A] * 4)), ihex(0xFF10, bytes([0x5A] * 16)), ihex(0xFF18, bytes([0x5A] * 16))]
    befores = [bytes(mem[0xFBF8:0xFC08]), bytes(mem[0xFFD0:0xFFE0]), bytes(mem[0xFF00:0xFF28])]
    for rec in recs:
        r4.send(rec + "\n")
        term.put(rec + "\rERR\r*")
    check(r4.idle_in_getline() and bytes(mem[0xFBF8:0xFC00]) == befores[0][:8] and
          bytes(mem[0xFFD0:0xFFDC]) == befores[1][:12] and bytes(mem[0xFF00:0xFF28]) == befores[2],
          "Intel HEX records over the stack page, the line buffer, the variables or the port range: ERR, "
          "nothing stored")
    r4.type_text("M FC50 11 22\n")
    term.put("M FC50 11 22\r*")
    r4.type_text("M FF20 33 44\n")
    term.put("M FF20 33 44\r*")
    edge = ihex(0xFDF8, bytes(range(1, 9))) + "\n" + ihex(0xFFF0, bytes(range(0x10, 0x20)))
    r4.send(edge + "\n")
    term.put(edge.replace("\n", "\r*") + "\r*")
    check(r4.idle_in_getline() and bytes(mem[0xFC50:0xFC52]) == b"\x11\x22" and
          bytes(mem[0xFDF8:0xFE00]) == bytes(range(1, 9)) and bytes(mem[0xFFF0:0x10000]) == bytes(range(0x10, 0x20))
          and bytes(mem[0xFF20:0xFF22]) == b"\x33\x44",
          "next to the protected areas M and Intel HEX still store (0xFC50, 0xFDF8-0xFDFF, 0xFF20, 0xFFF0-0xFFFF)")
    r4.send("D FC50\n")
    term.put("D FC50\r" + dump_lines(mem, 0xFC50) + "*")
    check(r4.idle_in_getline(), "monitor idle after D FC50")
    screen_ok(r4, term, "after the refused writes the monitor works on: ERR lines, then D shows the stored bytes")
    check(not r4.m.violations, f"protected memory session: no write to ports 0-3 while BUSY "
          f"({len(r4.m.violations)})")

    # ---- ESP32 present: TXBUSY after every write to ports 0-6 is part of BUSY
    r2 = Run(img, labels, seed=27, esp32=True)
    boot_checks(r2, img, labels, "boot with TXBUSY (ESP32 plugged in)")

    # ---- the checks catch faults: mutated ROM sources must fail
    src = rom_build.SRC.read_text(encoding="utf-8")
    mut = src.replace(".w\\@:   TSTV [IO:P_STATUS]\n        BMI  .w\\@", ".w\\@:   TSTV [IO:P_STATUS]", 1)
    assert mut != src
    mimg, mlab, _, _ = rom_build.assemble(mut)
    rm = Run(mimg, mlab, seed=26)
    rm.run_to("getc", 3_000_000)
    check(len(rm.m.violations) > 0, f"fault: no BUSY wait before port writes is caught ({len(rm.m.violations)} violations)")
    mut = src.replace("DEBOUNCE  EQU 24", "DEBOUNCE  EQU 1", 1)
    assert mut != src
    mimg, mlab, _, _ = rom_build.assemble(mut)
    rm = Run(mimg, mlab, seed=26)
    rm.run_to("getc", 3_000_000)
    rm.type_text("M 8100 12\n")
    check(rm.cpu.mem[0x8100] != 0x12 or [text_of(x) for x in rm.m.screen()][2].rstrip() != "*M 8100 12",
          "fault: debounce of 1 scan against bouncing keys is caught (repeated or lost characters)")

    # ---- the real microcode
    if not quick:
        import microcode as mc
        words = mc.load_words(ROOT / "build")
        r3 = Run(img, labels, seed=26, cpu=mc.PipeCPU(words))
        boot_checks(r3, img, labels, "boot on the microcode model (PipeCPU, build/microcode_rom*.bin)")
        term = Term()
        term.put(BANNER + "*")
        screen_ok(r3, term, "microcode model: boot screen")
        r3.send("D 0000\n")
        term.put("D 0000\r" + dump_lines(r3.cpu.mem, 0) + "*")
        check(r3.idle_in_getline(), "microcode model: monitor idle after D 0000")
        screen_ok(r3, term, "microcode model: D 0000 dumps the ROM's first 64 bytes")


if __name__ == "__main__":
    main(sys.argv[1:])
    print(f"FAILURES: {len(failures)}")
    sys.exit(1 if failures else 0)
