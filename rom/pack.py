#!/usr/bin/env python3
"""Pack the program ROM (CPU board U131, SST39SF010A, 128 KB) from four 32 KB images (PROPOSED, DL-028).

Two jumpers on U131 A16 / A15 pick the image the CPU sees at 0x0000-0x7FFF; image n is at 0x8000 x n in the chip.
Each line has a 10k pull-up, so an open line reads 1 and a jumper wire from the line to GND makes it 0. With no
jumpers the CPU runs image 3. Move a jumper only with the power off or RESET held, then release RESET.

| image | chip address | A16 | A15 | jumpers to GND | bring-up layout (default) |
|---|---|---|---|---|---|
| 0 | 0x00000-0x07FFF | 0 | 0 | A16 and A15 | `cpu_selftest` (tests/diag) |
| 1 | 0x08000-0x0FFFF | 0 | 1 | A16 | `memtest` (tests/diag) |
| 2 | 0x10000-0x17FFF | 1 | 0 | A15 | `apps` (tests/diag) |
| 3 | 0x18000-0x1FFFF | 1 | 1 | none | `system` ROM (rom/system.asm, DL-026) |

Exhibition layout (owner, 2026-12-07): the same with image 2 = doom8v3 (`--image 2=doom8v3`) once bring-up is done.

    python3 rom/pack.py                                 # bring-up layout -> build/rom/program_rom.bin (+ .txt)
    python3 rom/pack.py --image 2=build/game.bin        # any 32 KB image of 0x0000-0x7FFF into image 2
    python3 rom/pack.py --image 2=doom8v3               # a program by name, built from source (SOURCES)
    python3 rom/pack.py --image 1=empty                 # leave image 1 erased (0xFF)
    python3 tools/romprog/romprog.py -p PORT burn program               # the whole chip
    python3 tools/romprog/romprog.py -p PORT write FILE --image 2       # one image only (erases its 8 sectors)

The images are built from source here (not taken from earlier build outputs), so the packed ROM is never stale.
"""
import argparse
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "diag"))

IMAGE = 0x8000
IMAGES = 4
FLASH_SIZE = IMAGE * IMAGES
OUT = ROOT / "build" / "rom"
# image -> jumpers to GND (the net names are those of hardware/cpu.py)
JUMPERS = {0: ("ROM_A16", "ROM_A15"), 1: ("ROM_A16",), 2: ("ROM_A15",), 3: ()}
BRINGUP = {0: "cpu_selftest", 1: "memtest", 2: "apps", 3: "system"}
SOURCES = ("cpu_selftest", "memtest", "apps", "system", "doom8v3")   # --image N=NAME builds these from source


def source_image(name):
    """32 KB image of 0x0000-0x7FFF built from source: a tests/diag program, the system ROM or games/doom8v3
    (DL-029; from its committed generated .inc files)."""
    if name == "system":
        import build as rom_build
        img = rom_build.assemble()[0]
    elif name == "doom8v3":
        sys.path.insert(0, str(ROOT / "games" / "doom8v3"))
        import build_v3
        img = build_v3.build(generate=False)[0]
    else:
        import run_diag
        img = bytes(run_diag.build(name, write=False)[0][:IMAGE])
    if len(img) != IMAGE:
        raise ValueError(f"{name}: image is {len(img)} bytes, want {IMAGE}")
    return img


def file_image(path):
    data = Path(path).read_bytes()
    if len(data) > IMAGE:
        raise ValueError(f"{path}: {len(data)} bytes; an image holds 0x0000-0x7FFF ({IMAGE} bytes)")
    return data.ljust(IMAGE, b"\xff")


def pack(images):
    """images: image number -> 32 KB bytes (missing = erased). Returns the 128 KB chip image."""
    rom = bytearray(b"\xff" * FLASH_SIZE)
    for n, img in images.items():
        if not 0 <= n < IMAGES or len(img) != IMAGE:
            raise ValueError(f"image {n}: bad number or size")
        rom[n * IMAGE:(n + 1) * IMAGE] = img
    return bytes(rom)


def layout_table(rom, names):
    rows = ["| image | chip address | jumpers to GND | contents | CRC-32 of the image |",
            "|---|---|---|---|---|"]
    for n in range(IMAGES):
        img = rom[n * IMAGE:(n + 1) * IMAGE]
        jump = " and ".join(j[4:] for j in JUMPERS[n]) or "none"
        rows.append(f"| {n} | 0x{n * IMAGE:05X}-0x{(n + 1) * IMAGE - 1:05X} | {jump} | {names.get(n, 'erased')} | "
                    f"{zlib.crc32(img):08X} |")
    return "\n".join(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--image", action="append", default=[], metavar="N=FILE",
                    help="image N (0-3) from a 32 KB file, N=NAME (" + ", ".join(SOURCES) + ") or N=empty; repeatable")
    ap.add_argument("-o", "--out", default=str(OUT / "program_rom.bin"))
    a = ap.parse_args(argv)
    names = dict(BRINGUP)
    files = {}
    for spec in a.image:
        n, _, f = spec.partition("=")
        if not n.isdigit() or not 0 <= int(n) < IMAGES or not f:
            ap.error(f"--image {spec}: want N=FILE with N 0-3")
        files[int(n)] = f
    images = {}
    for n in range(IMAGES):
        if n in files:
            if files[n] == "empty":
                names[n] = "erased"
                continue
            if files[n] in SOURCES:
                images[n], names[n] = source_image(files[n]), f"`{files[n]}`"
                continue
            images[n], names[n] = file_image(files[n]), f"`{files[n]}`"
        else:
            images[n] = source_image(BRINGUP[n])
            names[n] = f"`{BRINGUP[n]}`"
    rom = pack(images)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(rom)
    table = layout_table(rom, names)
    out.with_suffix(".txt").write_text(table + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({FLASH_SIZE} bytes, CRC-32 {zlib.crc32(rom):08X})\n{table}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
