#!/usr/bin/env python3
"""PC side of the SST39SF010A ROM programmer (DL-025, accepted by the owner 2026-12-07). Firmware: tools/romprog/romprog.ino.

    python3 tools/romprog/romprog.py plan                       # which image goes on which chip
    python3 tools/romprog/romprog.py wiring                     # the breadboard wiring (as in README.md)
    python3 tools/romprog/romprog.py -p PORT id                 # expect BF B5
    python3 tools/romprog/romprog.py -p PORT burn microcode0    # erase, write, verify one image of the plan
    python3 tools/romprog/romprog.py -p PORT write FILE         # erase, write, verify any image (<= 128 KB)
    python3 tools/romprog/romprog.py -p PORT write FILE --image 2   # program ROM: one 32 KB image (DL-028)
    python3 tools/romprog/romprog.py -p PORT verify FILE [--image N]
    python3 tools/romprog/romprog.py -p PORT read FILE [--size N]
    python3 tools/romprog/romprog.py -p PORT blank              # check that the chip reads FF everywhere

PORT: /dev/ttyUSB0 (Linux), /dev/cu.usbserial-* or /dev/cu.wchusbserial* (macOS), COM3 (Windows).
Needs pyserial (`pip install pyserial`). Tested without hardware by tests/romprog/test_romprog.py.
"""
import argparse
import csv
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLASH_SIZE = 0x20000
BLOCK = 256
FW_ID = "ROMPROG 2"   # serial protocol revision (DL-034: erase key, resync after a bad line)
ID_SST39SF010A = (0xBF, 0xB5)   # SST39SF010A data sheet DS20005022C, Table 4 note 5

# ---------------------------------------------------------------------------------------------------- wiring
# Single source of the wiring: README.md shows `romprog.py wiring`, the test builds its circuit model from it.
# Flash pins are the 32-pin PDIP numbers (SST39SF010A data sheet Figure 4), i.e. the DIP side of the
# PLCC32-to-DIP32 adapter (assumed to follow the JEDEC PDIP pinout: hardware/parts.py). 74HC595 pins:
# TI SCLS041J, page 3 drawing. Arduino Nano pin -> AVR port: Arduino AVR core 1.8.8,
# variants/standard/pins_arduino.h (D0-D7 = PD0-PD7, D8-D13 = PB0-PB5, A0-A5 = PC0-PC5).
# U1 = flash (on its adapter), U2 = first 74HC595 (A0-A7), U3 = second 74HC595 (A8-A15).
NANO_PORT = {**{f"D{i}": ("D", i) for i in range(8)}, **{f"D{i}": ("B", i - 8) for i in range(8, 14)},
             **{f"A{i}": ("C", i) for i in range(6)}}
FLASH_PIN = {"A16": 2, "A15": 3, "A12": 4, "A7": 5, "A6": 6, "A5": 7, "A4": 8, "A3": 9, "A2": 10, "A1": 11,
             "A0": 12, "DQ0": 13, "DQ1": 14, "DQ2": 15, "VSS": 16, "DQ3": 17, "DQ4": 18, "DQ5": 19, "DQ6": 20,
             "DQ7": 21, "CE#": 22, "A10": 23, "OE#": 24, "A11": 25, "A9": 26, "A8": 27, "A13": 28, "A14": 29,
             "NC": 30, "WE#": 31, "VDD": 32}
HC595_PIN = {"QB": 1, "QC": 2, "QD": 3, "QE": 4, "QF": 5, "QG": 6, "QH": 7, "GND": 8, "QH'": 9, "SRCLR#": 10,
             "SRCLK": 11, "RCLK": 12, "OE#": 13, "SER": 14, "QA": 15, "VCC": 16}
Q = ["QA", "QB", "QC", "QD", "QE", "QF", "QG", "QH"]

# (from, to, note); "Nano Dn" / "U1 name" / "U2 name" / "U3 name"
WIRING = (
    [(f"Nano D{2 + i}", f"U1 DQ{i}", "data") for i in range(6)]
    + [("Nano D8", "U1 DQ6", "data"), ("Nano D9", "U1 DQ7", "data"),
       ("Nano D10", "U2 SER", "address shift data"),
       ("Nano D11", "U2 SRCLK", "shift clock"), ("Nano D11", "U3 SRCLK", "shift clock"),
       ("Nano D12", "U2 RCLK", "latch clock"), ("Nano D12", "U3 RCLK", "latch clock"),
       ("U2 QH'", "U3 SER", "cascade"),
       ("Nano A0", "U1 A16", ""), ("Nano A1", "U1 WE#", "10k pull-up to 5V"),
       ("Nano A2", "U1 OE#", "10k pull-up to 5V"), ("Nano A3", "U1 CE#", "10k pull-up to 5V")]
    + [(f"U2 {q}", f"U1 A{i}", "") for i, q in enumerate(Q)]
    + [(f"U3 {q}", f"U1 A{8 + i}", "") for i, q in enumerate(Q)]
    + [("5V", "U1 VDD", "0.1 uF to GND at the pin"), ("GND", "U1 VSS", ""),
       ("5V", "U2 VCC", "0.1 uF to GND at the pin"), ("GND", "U2 GND", ""),
       ("5V", "U3 VCC", "0.1 uF to GND at the pin"), ("GND", "U3 GND", ""),
       ("5V", "U2 SRCLR#", "never clear"), ("5V", "U3 SRCLR#", ""),
       ("GND", "U2 OE#", "outputs always on"), ("GND", "U3 OE#", ""),
       ("Nano 5V", "5V", "breadboard rail; the Nano is powered from USB"), ("Nano GND", "GND", "")]
)


def _pin(end):
    if " " not in end:
        return end
    who, name = end.split(" ", 1)
    if who == "U1":
        return f"U1.{FLASH_PIN[name]} ({name})"
    if who in ("U2", "U3"):
        return f"{who}.{HC595_PIN[name]} ({name})"
    return end


def wiring_table():
    rows = ["| from | to | note |", "|---|---|---|"]
    rows += [f"| {_pin(a)} | {_pin(b)} | {n} |" for a, b, n in WIRING]
    return "\n".join(rows)


# ---------------------------------------------------------------------------------------------------- plan
def _breadboard(board, ref):
    f = ROOT / "build" / "hw" / f"{board}_netlist.csv"
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r["ref"] == ref and r["breadboard"]:
                return r["breadboard"]
    return "?"


# label -> (image, how to make it, board, ref)
PLAN = {
    **{f"microcode{c}": (f"build/microcode_rom{c}.bin", "python3 microcode.py", "cpu", f"U{22 + c}")
       for c in range(4)},
    "program": ("build/rom/program_rom.bin", "python3 rom/pack.py", "cpu", "U131"),
    "video_timing": ("build/hw/video_timing_rom.bin", "python3 hardware/report.py", "video", "U14"),
}
PLAN_NOTE = ("program holds four 32 KB images (DL-028, rom/pack.py): 0 cpu_selftest, 1 memtest, 2 apps, 3 system "
             "ROM in the bring-up layout; jumpers on U131 A16 / A15 to GND select one (none = image 3). "
             "`write FILE --image N` replaces one image and keeps the other three. ")
IMAGE = 0x8000          # program ROM image (DL-028)
SECTOR = 0x1000         # SST39SF010A data sheet DS20005022C, features: "Uniform 4 KByte sectors"


def plan_table():
    rows = ["| label | image | make it with | board | ref | breadboard | size | CRC-32 |",
            "|---|---|---|---|---|---|---|---|"]
    for label, (img, how, board, ref) in PLAN.items():
        p = ROOT / img
        size, crc = ("missing", "") if not p.exists() else (f"{p.stat().st_size}", f"{zlib.crc32(p.read_bytes()):08X}")
        rows.append(f"| {label} | `{img}` | `{how}` | {board} | {ref} | {_breadboard(board, ref)} | {size} | {crc} |")
    return "\n".join(rows)


# ---------------------------------------------------------------------------------------------------- link
class ProgError(Exception):
    pass


class Programmer:
    def __init__(self, port, timeout=5.0):
        import serial   # pyserial; imported here so `plan` and `wiring` work without it
        self.s = serial.Serial(port, 115200, timeout=timeout)
        self._sync()

    def _line(self):
        b = self.s.readline()
        if not b.endswith(b"\n"):
            raise ProgError(f"no answer from the programmer (got {b!r})")
        return b.decode("ascii", "replace").strip()

    def _sync(self):
        # Opening the port resets the Nano (DTR); it prints READY after its boot loader (about 2 s).
        # A board that does not reset on open sends nothing: after 3 s ask anyway.
        old, self.s.timeout = self.s.timeout, 0.25
        t0 = time.time()
        while time.time() - t0 < 3.0:
            if self.s.readline().startswith(b"READY"):
                break
        self.s.timeout = old
        self.s.reset_input_buffer()
        ans = self.cmd("V")
        if ans.startswith("ERR"):
            # a board that did not reset may have held a partial line: it discarded it and our V (DL-034)
            ans = self.cmd("V")
        if ans != f"OK {FW_ID}":
            raise ProgError(f"unexpected firmware: {ans!r} (want 'OK {FW_ID}')")

    def cmd(self, text):
        self.s.write((text + "\n").encode("ascii"))
        return self._line()

    def _ok(self, ans):
        if not ans.startswith("OK"):
            raise ProgError(ans)
        return ans

    def ident(self):
        parts = self._ok(self.cmd("I")).split()
        return int(parts[1], 16), int(parts[2], 16)

    def _key(self):
        """Erase key (DL-034): valid only for the next line, so an erase is always K then C / S."""
        parts = self._ok(self.cmd("K")).split()
        if len(parts) != 2:
            raise ProgError(f"erase key: {' '.join(parts)!r}")
        return parts[1]

    def chip_erase(self):
        self._ok(self.cmd(f"C {self._key()}"))

    def sector_erase(self, addr):
        self._ok(self.cmd(f"S {addr:X} {self._key()}"))

    def write_block(self, addr, data):
        self.s.write(f"W {addr:X} {len(data):X} {sum(data) & 0xFFFF:X}\n".encode("ascii") + bytes(data))
        ans = self._line()
        if ans != "OK":
            raise ProgError(f"write at {addr:05X}: {ans}")

    def read_block(self, addr, n):
        self._ok(self.cmd(f"R {addr:X} {n:X}"))
        data = self.s.read(n)
        if len(data) != n:
            raise ProgError(f"read at {addr:05X}: {len(data)} of {n} bytes")
        if int(self._line(), 16) != sum(data) & 0xFFFF:
            raise ProgError(f"read at {addr:05X}: checksum")
        return data

    def read(self, size, progress=None, base=0):
        out = bytearray()
        for a in range(0, size, BLOCK):
            out += self.read_block(base + a, min(BLOCK, size - a))
            if progress:
                progress(a + BLOCK, size)
        return bytes(out)

    def close(self):
        self.s.close()


def _progress(what):
    def f(done, total):
        done = min(done, total)
        if done == total or done % 0x2000 == 0:
            print(f"\r{what} {done * 100 // total:3d} %", end="" if done < total else "\n", flush=True)
    return f


def check_id(p):
    m, d = p.ident()
    if (m, d) != ID_SST39SF010A:
        raise ProgError(f"chip ID {m:02X} {d:02X}, want BF B5 (SST39SF010A): chip seated? wiring? 5 V?")
    print("chip ID BF B5 (SST39SF010A)")


def image_base(image):
    """Chip address of program ROM image `image` (DL-028), or 0 for a whole-chip write (image None)."""
    if image is None:
        return 0
    if not 0 <= image < FLASH_SIZE // IMAGE:
        raise ProgError(f"image {image}: want 0-{FLASH_SIZE // IMAGE - 1}")
    return image * IMAGE


def write_image(p, data, erase=True, image=None):
    """Whole chip (image None): chip erase, then write from 0. One image: erase only its eight 4 KB sectors,
    write it padded to 32 KB with FF, so the other images stay."""
    base = image_base(image)
    if image is not None:
        if len(data) > IMAGE:
            raise ProgError(f"image is {len(data)} bytes, one program ROM image holds {IMAGE}")
        data = data.ljust(IMAGE, b"\xff")
    elif len(data) > FLASH_SIZE:
        raise ProgError(f"image is {len(data)} bytes, the chip has {FLASH_SIZE}")
    check_id(p)
    if erase and image is None:
        print("chip erase")
        p.chip_erase()
    elif erase:
        print(f"erase image {image} (0x{base:05X}-0x{base + IMAGE - 1:05X})")
        for a in range(base, base + IMAGE, SECTOR):
            p.sector_erase(a)
    prog = _progress("write ")
    for a in range(0, len(data), BLOCK):
        blk = data[a:a + BLOCK]
        if any(b != 0xFF for b in blk):
            p.write_block(base + a, blk)
        prog(a + BLOCK, len(data))
    verify_image(p, data, base)


def verify_image(p, data, base=0):
    got = p.read(len(data), _progress("verify"), base)
    bad = [a for a in range(len(data)) if got[a] != data[a]]
    if bad:
        a = bad[0]
        raise ProgError(f"verify: {len(bad)} bytes differ, first at {base + a:05X} "
                        f"(want {data[a]:02X}, read {got[a]:02X})")
    print(f"verify OK: {len(data)} bytes at {base:05X}, CRC-32 {zlib.crc32(data):08X}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-p", "--port", help="serial port of the Nano")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    sub.add_parser("wiring")
    sub.add_parser("id")
    sub.add_parser("blank")
    b = sub.add_parser("burn")
    b.add_argument("label", choices=list(PLAN))
    for name in ("write", "verify"):
        s = sub.add_parser(name)
        s.add_argument("file")
        s.add_argument("--image", type=int, choices=range(4), metavar="N",
                       help="program ROM image 0-3 (DL-028): at 0x8000 x N, 32 KB; write erases only its sectors")
        if name == "write":
            s.add_argument("--no-erase", action="store_true", help="the chip (or the image) is already erased")
    r = sub.add_parser("read")
    r.add_argument("file")
    r.add_argument("--size", type=lambda x: int(x, 0), default=FLASH_SIZE)
    a = ap.parse_args(argv)

    if a.cmd == "plan":
        print(plan_table())
        print("\n" + PLAN_NOTE + "Write the label and the CRC-32 on the chip (marker or tape).")
        return 0
    if a.cmd == "wiring":
        print(wiring_table())
        return 0
    if not a.port:
        ap.error("-p PORT is needed")
    try:
        p = Programmer(a.port)
    except ProgError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    try:
        if a.cmd == "id":
            check_id(p)
        elif a.cmd == "blank":
            check_id(p)
            got = p.read(FLASH_SIZE, _progress("read  "))
            used = [i for i, x in enumerate(got) if x != 0xFF]
            print("blank" if not used else f"NOT blank: {len(used)} bytes, first at {used[0]:05X}")
            return 0 if not used else 1
        elif a.cmd == "burn":
            img, how, board, ref = PLAN[a.label]
            path = ROOT / img
            if not path.exists():
                raise ProgError(f"{img} is missing: run `{how}`")
            print(f"{a.label}: {img} -> {board} board {ref}")
            write_image(p, path.read_bytes())
        elif a.cmd == "write":
            write_image(p, Path(a.file).read_bytes(), erase=not a.no_erase, image=a.image)
        elif a.cmd == "verify":
            check_id(p)
            data = Path(a.file).read_bytes()
            if a.image is not None:
                if len(data) > IMAGE:
                    raise ProgError(f"image is {len(data)} bytes, one program ROM image holds {IMAGE}")
                data = data.ljust(IMAGE, b"\xff")
            verify_image(p, data, image_base(a.image))
        elif a.cmd == "read":
            check_id(p)
            Path(a.file).write_bytes(p.read(min(a.size, FLASH_SIZE), _progress("read  ")))
            print(f"wrote {a.file}")
    except ProgError as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        return 1
    finally:
        p.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
