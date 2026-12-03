# Isaac Newtoast

A 16-bit-instruction, 8-bit-data CPU design (ISA, microcode, sequencer) together with its toolchain:
assembler/emulator, a Fortran-subset compiler (NTF), standard library, example programs and games.

## Layout
| Path | Contents |
|---|---|
| `isaac_newtoast.isa`, `isaac_newtoast_*.md` | ISA definition, opcode plan, design decisions |
| `isaac_newtoast.py` | Assembler and emulator |
| `microcode.py`, `build/` | Microcode generator, ROM images, tables, sample programs |
| `compiler/ntf.py` | NTF: Fortran 90-style subset compiler (see `FORTRAN.md`) |
| `lib/` | Standard library and NTF runtime (assembly) |
| `examples/` | Fortran examples (`snake.f90`, `bench.f90`) |
| `games/` | `doom8`, `doom8v3` |
| `tests/` | Test suites, benchmarks, component datasheets |
| `tools/` | Profilers, disassembler, bug-hunting and loop scripts |

## Docs
[ASSEMBLER.md](ASSEMBLER.md) · [FORTRAN.md](FORTRAN.md) · [SEQUENCER.md](SEQUENCER.md)

## Quick start
```
pip install -r requirements.txt       # Python 3.10+
python3 isaac_newtoast.py run build/snake.asm
python3 compiler/ntf.py examples/snake.f90 -o build/snake.asm --run
python3 tests/ntf_check.py
```
