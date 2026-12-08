#!/usr/bin/env python3
"""Build the system ROM (PROPOSED, DL-026): rom/system.asm -> build/rom/system_rom.bin (32 KB, 0xFF fill),
system_rom.lst (listing) and system_rom.padded.asm (the source as assembled).

Branches reach only their own 256-byte page (ISA Q1). Where one would cross, a NOP is inserted: before the
branch (forward target) or before the target label (backward target), until the source assembles.

    python3 rom/build.py
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

SRC = HERE / "system.asm"
OUT = ROOT / "build" / "rom"
ROM_END = 0x8000


def _label_line(lines, i, name):
    """Index of the line at or before i that defines label name (global or .local)."""
    local = name.split(".")[-1] if "." in name else name
    pat = re.compile(rf"^\s*\.?{re.escape(local)}:")
    for j in range(i, -1, -1):
        if pat.match(lines[j]):
            return j
    return i


_INCLUDE = re.compile(r'^\s*INCLUDE\s+"([^"]+)"', re.I)


def expand_includes(text, base_dir, depth=0, name="rom/system.asm", where=None):
    """Source lines with every INCLUDE replaced by the file's lines (paths relative to the including file).
    The assembler reports every line of an included file under the INCLUDE's line number, so the page
    padding below could not place a NOP inside one (the games, DL-037); expanded, every line has its own.
    If where is a list, it gets one (file, line number) per returned line, for error messages."""
    if depth > 8:
        raise RuntimeError("INCLUDE nested deeper than 8")
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        m = _INCLUDE.match(line)
        if m:
            path = (base_dir / m.group(1)).resolve()
            try:
                rel = path.relative_to(ROOT).as_posix()
            except ValueError:
                rel = str(path)
            out += expand_includes(path.read_text(encoding="utf-8"), path.parent, depth + 1, rel, where)
        else:
            out.append(line)
            if where is not None:
                where.append((name, n))
    return out


def _locate(msg, where):
    """An assembler message with "line N" (a line of the expanded source) given as "file:line"."""
    m = re.match(r"line (\d+): ", msg)
    if not m or not 0 < int(m.group(1)) <= len(where) or where[int(m.group(1)) - 1] is None:
        return msg
    f, n = where[int(m.group(1)) - 1]
    return f"{f}:{n}: " + msg[m.end():]


def assemble(source=None):
    where = []
    lines = expand_includes(source if source is not None else SRC.read_text(encoding="utf-8"), HERE,
                            where=where)
    for _ in range(4000):
        try:
            mem_d, labels, listing = d.assemble("\n".join(lines), base_dir=HERE)
            break
        except d.AsmError as e:
            m = re.match(r"line (\d+): branch (\S+) crosses page \(from ([0-9A-F]+) to ([0-9A-F]+)\)", str(e))
            if not m:
                raise d.AsmError(_locate(str(e), where)) from e
            i = int(m.group(1)) - 1
            if int(m.group(4), 16) < int(m.group(3), 16):
                i = _label_line(lines, i, m.group(2))
            lines.insert(i, "        NOP                         ; page padding (rom/build.py)")
            where.insert(i, None)
    else:
        raise RuntimeError("page padding did not converge")
    if any(a >= ROM_END for a in mem_d):
        raise RuntimeError("code or data outside the ROM (0x0000-0x7FFF)")
    mem = bytearray(b"\xff" * ROM_END)
    for a, v in mem_d.items():
        mem[a] = v
    return bytes(mem), labels, listing, lines


def build():
    img, labels, listing, lines = assemble()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "system_rom.bin").write_bytes(img)
    (OUT / "system_rom.lst").write_text("\n".join(listing) + "\n", encoding="utf-8")
    (OUT / "system_rom.padded.asm").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return img, labels


if __name__ == "__main__":
    img, labels = build()
    end = max(a for a in range(len(img)) if img[a] != 0xFF) + 1
    print(f"wrote build/rom/system_rom.bin (32 KB; code 0x0000-0x{labels['PALETTE'] - 1:04X}, "
          f"font 0x{labels['FONT']:04X}-0x{labels['FONT_END'] - 1:04X}, "
          f"games 0x{labels['GAMES']:04X}-0x{end - 1:04X})")
