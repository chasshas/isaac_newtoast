"""DOOM8 v3 program ROM image (DL-028, DL-029).

Assembles doom8v3.asm and returns the 32 KB image of CPU addresses 0x0000-0x7FFF, as it goes into one image of the
program ROM (`python3 rom/pack.py --image N=build/rom/doom8v3.bin`). The call page (lib/stdlib.asm + qmul, assembled at
0x8000-0x80FF in RAM) is copied into the ROM block CP_IMG; the game copies it back to RAM at boot. Nothing else may be
assembled at 0x8000 or above: RAM holds random data at power-on.

    python3 games/doom8v3/build_v3.py            # build/rom/doom8v3.bin (and .txt: addresses, sizes)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import isaac_newtoast as d  # noqa: E402

ROM_SIZE = 0x8000
CALL_PAGE = 0x8000


class BuildError(Exception):
    pass


def build(start_level=1, generate=True):
    """-> (image: 32 KB bytes, labels, syms). generate=False skips gen_v3 (the .inc files must be current)."""
    if generate:
        import gen_v3
        gen_v3.main()
    src = (HERE / "doom8v3.asm").read_text(encoding="utf-8")
    mem, lab, _ = d.assemble(src, base_dir=HERE)
    syms = dict(d.SYMS)
    if lab["rom_end"] > ROM_SIZE:
        raise BuildError(f"code + tables end at {lab['rom_end']:#06x}, past the 32 KB ROM image")
    cp_end = lab["cp_end"]
    if cp_end > CALL_PAGE + 0x100:
        raise BuildError(f"call page overflow: ends at {cp_end:#06x}")
    stray = sorted(a for a in mem if a >= ROM_SIZE and not CALL_PAGE <= a < cp_end)
    if stray:
        raise BuildError(f"bytes assembled into RAM outside the call page (not in the ROM image): {stray[0]:#06x}..")
    img = bytearray(b"\xff" * ROM_SIZE)          # erased flash
    for a, v in mem.items():
        if a < ROM_SIZE:
            img[a] = v
    cp = lab["CP_IMG"]
    if cp + 0x100 > ROM_SIZE:
        raise BuildError("CP_IMG does not fit in the ROM image")
    img[cp:cp + 0x100] = bytes(mem.get(CALL_PAGE + i, 0) for i in range(0x100))
    if start_level != 1:
        img[lab["start_level_ldi"] + 1] = start_level
    return bytes(img), lab, syms


def main():
    img, lab, _ = build()
    out = ROOT / "build" / "rom" / "doom8v3.bin"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(img)
    txt = [f"doom8v3.bin: 32 KB program ROM image (CPU 0x0000-0x7FFF), DL-028 / DL-029",
           f"code + tables end   {lab['rom_end']:#06x}",
           f"call page (RAM)     0x8000-{lab['cp_end'] - 1:#06x}, ROM copy at CP_IMG {lab['CP_IMG']:#06x}",
           f"free (FF)           {0x8000 - lab['rom_end']} bytes"]
    out.with_suffix(".txt").write_text("\n".join(txt) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(txt))
    print("wrote", out)


if __name__ == "__main__":
    main()
