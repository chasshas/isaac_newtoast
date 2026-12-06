#!/usr/bin/env python3
"""Program ROM image select check (DL-028), no hardware.

  - hardware/cpu.py: U131 (program ROM) A15 / A16 on the jumper nets ROM_A15 / ROM_A16, each with a pull-up and
    listed as an external (the jumper), no chip output on them, and the jumper table of rom/pack.py matches:
    image n = (A16, A15), a jumper to GND makes a bit 0, no jumpers = image 3;
  - rom/pack.py: the bring-up layout puts cpu_selftest, memtest, apps and the system ROM at 0x8000 x n, each
    byte-equal to the image built from source; image 3 is the system ROM; --image N=FILE / N=empty; an image
    over 32 KB is refused;
  - the jumper settings on the board netlist simulation: with each jumper setting the board fetches its first
    instruction from that image (hardware/check_cpu.py runs whole programs from all four images);
  - games/doom8v3 (DL-029) as image 2 on the board netlist with random RAM: 12,000 clock steps in lockstep, its call
    page copied from ROM to RAM and run from there, the first video set-up writes.

    python3 tests/rom/test_pack.py
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "rom"))
sys.path.insert(0, str(ROOT / "hardware"))
import pack  # noqa: E402

failures = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        failures.append(what)


def netlist_contract():
    import cpu
    from parts import PARTS
    d, probs = cpu.design()
    check(not probs, "CPU board netlist: static check clean")
    rom = [c for c in d.chips if c.ptype == "SST39SF010A" and c.rom == "program"]
    check(len(rom) == 1, "one program ROM (SST39SF010A, rom = program) on the CPU board")
    pins = dict(rom[0].conn) if rom else {}
    check(pins.get("A15") == "ROM_A15" and pins.get("A16") == "ROM_A16", "U131 A15 -> ROM_A15, A16 -> ROM_A16")
    for net in ("ROM_A15", "ROM_A16"):
        check(d.pulls.get(net) == "up", f"{net} has a pull-up (open jumper = 1)")
        check(net in d.externals and "jumper" in d.externals[net], f"{net} is listed as an external (the jumper)")
        drivers = [(c.label, p) for c, p in d.nets[net]
                   if not PARTS[c.ptype].get("passive") and c is not rom[0]]
        check(not drivers, f"{net}: no other chip on the net ({drivers})")
        res = [c for c, p in d.nets[net] if c.ptype == "R10K"]
        check(len(res) == 1, f"{net}: one single 10k resistor (not a SIP pin)")
    for n, jumpers in pack.JUMPERS.items():
        a15 = 0 if "ROM_A15" in jumpers else 1
        a16 = 0 if "ROM_A16" in jumpers else 1
        check(a16 * 2 + a15 == n, f"jumper table: image {n} = jumpers to GND on {list(jumpers) or 'none'}")
    check(pack.JUMPERS[3] == () and pack.BRINGUP[3] == "system", "no jumpers = image 3 = system ROM")


def layout():
    imgs = {n: pack.source_image(name) for n, name in pack.BRINGUP.items()}
    rom = pack.pack(imgs)
    check(len(rom) == pack.FLASH_SIZE == 0x20000, "packed program ROM is 128 KB (SST39SF010A)")
    for n, name in pack.BRINGUP.items():
        check(rom[n * 0x8000:(n + 1) * 0x8000] == imgs[n], f"image {n} at 0x{n * 0x8000:05X} = {name}")
    import build as rom_build
    check(imgs[3] == rom_build.assemble()[0], "image 3 is the system ROM built by rom/build.py")
    check(len(set(imgs.values())) == 4, "four different images")
    with tempfile.TemporaryDirectory() as t:
        small = Path(t) / "small.bin"
        small.write_bytes(bytes(range(16)))
        big = Path(t) / "big.bin"
        big.write_bytes(bytes(0x8001))
        out = Path(t) / "p.bin"
        rc = pack.main(["--image", f"2={small}", "--image", "1=empty", "-o", str(out)])
        got = out.read_bytes() if out.exists() else b""
        check(rc == 0 and got[0x10000:0x10010] == bytes(range(16)) and set(got[0x10010:0x18000]) == {0xFF},
              "--image 2=FILE: the file at 0x10000, padded with FF")
        check(set(got[0x8000:0x10000]) == {0xFF}, "--image 1=empty: image 1 erased")
        check(got[0x18000:] == imgs[3] and got[:0x8000] == imgs[0], "the other images keep the bring-up layout")
        check((Path(t) / "p.txt").exists(), "layout table written next to the image (.txt)")
        try:
            pack.main(["--image", f"0={big}", "-o", str(out)])
            check(False, "an image over 32 KB is refused")
        except ValueError:
            check(True, "an image over 32 KB is refused")


def board_fetch():
    """Reset the board netlist with each jumper setting; the first instruction register load comes from that
    image (each image starts with a different LDI value)."""
    sys.argv = [sys.argv[0]]
    import check_cpu
    import microcode as mc
    words = mc.load_words(ROOT / "build")
    for n in range(4):
        prog = bytearray(b"\xff" * 0x8000)
        prog[:2] = bytes([0x43, 0x10 + n])        # LDI A,#(0x10 + n)
        prob, p, b, steps = check_cpu.lockstep(f"image {n}", prog, bytes(0x8000), seed=n, limit=8, words=words,
                                               image=n)
        check(not prob and p.A == 0x10 + n and b.state()["A"] == 0x10 + n,
              f"board with jumpers {list(pack.JUMPERS[n]) or 'none'}: runs image {n} ({prob[:1]})")


def doom8v3_on_board():
    """DOOM8 v3 (DL-029) as image 2 on the board netlist, random RAM: the first 12,000 clock steps in lockstep with
    the microcode model. The game copies its call page from ROM to RAM, runs sl_init from there and starts the video
    set-up (first port writes as games/doom8v3 vinit)."""
    import random
    sys.path.insert(0, str(ROOT / "games" / "doom8v3"))
    import build_v3
    import check_cpu
    import microcode as mc
    rom, lab, _ = build_v3.build(generate=False)     # the committed .inc files (no font needed here)
    check(len(rom) == 0x8000 and lab["rom_end"] <= 0x8000, f"doom8v3: 32 KB image, code + tables end {lab['rom_end']:#06x}")
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "p.bin"
        rc = pack.main(["--image", "2=doom8v3", "-o", str(out)])
        check(rc == 0 and out.read_bytes()[0x10000:0x18000] == rom, "--image 2=doom8v3: built from source into image 2")
    ram = bytes(random.Random(29).randrange(256) for _ in range(0x8000))
    prob, p, b, steps = check_cpu.lockstep("doom8v3", rom, ram, seed=29, limit=12_000,
                                           words=mc.load_words(ROOT / "build"), image=2)
    check(not prob and steps == 12_000, f"doom8v3 from image 2 on the board: {steps} clock steps in lockstep {prob[:1]}")
    cp = rom[lab["CP_IMG"]:lab["CP_IMG"] + 0x100]
    check(bytes(b.ram[0:lab["cp_end"] - 0x8000]) == cp[:lab["cp_end"] - 0x8000] and b.ram[0x7FF2] == 0xA5,
          "doom8v3 on the board: call page copied to 0x8000, sl_init ran from it (random seed 0xA5)")
    want = [(3, 0), (0, 0x00), (1, 0x10), (2, 27), (2, 0), (2, 0), (2, 0)]
    check(b.portlog[:7] == want, f"doom8v3 on the board: VCTRL = 0, VADDR = 0x1000, ROWOFF 27, COLOFF / FONTPAGE / "
          f"PALBANK 0 ({b.portlog[:7]})")


if __name__ == "__main__":
    netlist_contract()
    layout()
    board_fetch()
    doom8v3_on_board()
    print(f"FAILURES: {len(failures)}")
    sys.exit(1 if failures else 0)
