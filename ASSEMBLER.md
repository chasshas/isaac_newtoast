# Isaac Newtoast assembler reference (isaac_newtoast.py)

Usage: `python3 isaac_newtoast.py asm FILE.asm [OUT.bin] [--steps]` and `python3 isaac_newtoast.py run FILE.asm [--max-steps N]`.
`--steps` adds each instruction's clock steps (today's microcode; steps are not part of the ISA).

## Lines
- `label: instruction ; comment`. Labels and mnemonics are case-insensitive for mnemonics, case-sensitive for labels.
- Reserved names (any case, cannot be labels or EQU names): A F X Y SP PC R0-R3 XL XH YL YH.
- Every instruction is 16 bits (2 bytes) at an even address.
- Each symbol is defined once: a second label, a second `EQU`, or a label and an `EQU` with the same name are errors.
- Every byte goes to an address in 0x0000-0xFFFF and is written once: code or data past 0xFFFF and two lines that
  write the same address (`NOP` / `ORG 0` / `HLT`) are errors. A label may sit at 0x10000, just after the last byte.

## Operands
- `A` is written only where the ISA syntax has it: as the first operand (`ADD A,R0`, `LDI A,#1`, `LD A,[X]`,
  `ST A,[IO:k]`, `TST A,#imm`, `MOV A,r` / `MOV r,A`) or as the only operand of `PUSH`, `POP` and the shifts
  (`PUSH A`, `SHL A`). Anywhere else it is an error: `SUB R0,A` and `CMP R1,A` are not `SUB A,R0` / `CMP A,R1`.
- Memory operands through a pointer need brackets: `[X]`, `[Y]`, `[X+]`, `[Y+]` (LD, ST, the ALU forms).
  `LD A,X`, `ST R0,Y`, `ADD A,X` are errors.
- Instructions that name the pointer register itself take it without brackets: `JMP X`, `CALL Y`, `MOV SP,X`,
  `INC X`, `PUSH X`, `POP Y`. `JMP [Y]` and `INC [X]` are errors.

## Expressions
Numbers `42`, `0x2A`, `0b101010`; characters `'*'`, `'\n'`; symbols; `$` = address of the current line; `hi(e)`, `lo(e)`; parentheses.
`$` works in instruction operands (`BRA $`, `LDI A,#lo($)`), data, `ORG`/`DS` and `EQU` (`HERE EQU $` = address of the
EQU line); in a built-in macro it is the address of the macro line, not of the instruction it expands to.
Operators, low to high precedence: `|`, `^`, `&`, `<< >>`, `+ -`, `* / %`, unary `- ~ +`.
Immediates take `#`: `LDI A,#W*2+1`. Like `DB`, an 8-bit immediate is -128..255 and stored as 8 bits
(`ADD A,#-1` = `ADD A,#0xFF`, `LDI R0,#~0x0F` = `#0xF0`). An expression that cannot be evaluated (`1<<-1`) is an
assembler error. The shift count of `<<` and `>>` must be 0-63 (`1<<64` is an error), so an expression such as
`1<<100000000000` fails at once instead of trying to build a huge number. Parentheses and unary signs nest
about 100 deep; deeper is an assembler error (`nested too deeply`).

## Directives
| Directive | Meaning |
|---|---|
| `NAME EQU expr` | Constant. May use labels (resolved after pass 1). NAME may contain dots like a local label (`draw.loop`) |
| `ORG expr` | Set the address (0x0000-0xFFFF) |
| `ALIGN n` | Next multiple of n (power of two) |
| `DB e, "text", 'c'` | Bytes; strings give one byte per character (no terminator added) |
| `DW e, ...` | 16-bit values, low byte first (matches PCL/PCH order) |
| `DS n [,fill]` | Reserve n bytes (not past 0xFFFF); without fill nothing is written to the image |
| `INCLUDE "file"` | Insert a file (path relative to the including file) |
| `MACRO NAME p1, p2` ... `ENDM` | User macro. Parameters are replaced as whole words; `\@` is a unique number per expansion |

## Local labels
`.name` belongs to the last global label: `.loop` after `draw:` is the symbol `draw.loop`. Inside a macro use `.name\@` for a unique label per expansion.
Text inside `"strings"` and `'c'` literals is never rewritten (`DB "Hi .ok"` stays as written).

## Built-in macros (expand to ordinary instructions)
`INC A`, `DEC A`, `NOT A`; `JMPF t` (clobbers X); `BEQF BNEF BCSF BCCF BMIF BPLF BRAF BHSF BLOF t` (long branch, clobbers X); `BHS`/`BLO` (= BCS/BCC); `BHI`/`BLS` t (unsigned >, <= after CMP, in-page); `INCR r`, `DECR r` (clobber A); `ADDP X|Y` (p += A, clobbers A); `LDP p,#addr16`; `BRK` = `BRK #0`. The 16-bit operand of `LDP`, `JMPF` and the long branches must be 0x0000-0xFFFF, and a `JMPF` / long-branch target must be even (DL-038).
When the internal skip branch of `BxxF`, `BHI` or `BLS` would cross a page, the error names the macro and its source
line: `line N: branch BHI crosses page (from 00FC to 0100): internal skip branch of the BHI macro in 'BHI t'`
(the `line N: branch X crosses page (from A to B)` start is what `rom/build.py`, `tests/diag/run_diag.py` and
`compiler/ntf.py` read to insert page padding).

## Shifts on a register (DL-010)
`SHR r`, `ROR r`, `SWAP r` (opcodes 0x3D-0x3F) put the shifted or swapped value of r into A; r is unchanged, A is overwritten, flags are those of the A form computed on r (SHR/ROR: C = old r0). 4 steps.
`SHL r` and `ROL r` are aliases of `ADD r,r` and `ADC r,r` (C = old r7, 5 steps). Plain `SHL` (or `SHL A`) still shifts A.
Example, R1:R0 >>= 1: `SHR R1` / `TAR R1` / `ROR R0` / `TAR R0` (TAR keeps C).

## Memory operands, flag transfer, register I/O loads (DL-011)
- `ADD ADC SUB SBC CMP AND TST BIC OR XOR A,[X]` / `[Y]` / `[X+]` / `[Y+]` (opcodes 0x22 / 0x23): A <- A op memory, flags as the register form (CMP, TST keep A). `[X+]` / `[Y+]` add 1 to the pointer after the read. 5 steps (an address-setup step before the read; DL-011, amended 2026-12-03). The brackets are required (`ADD A,X` is an error).
- `TFA` (0x44): A <- flags byte (Z b0, C b1, N b2, I b3); Z and N are set from that value (N is always 0), C is kept. `TAF` (0x45): flags <- A b0-b3; **TAF loads I as well**, so it can enable or disable interrupts. 3 steps each. `TFA` / `TAF` round-trips the flags.
- `ST r,[X]` / `[Y]` / `[X+]` / `[Y+]` (0x58 / 0x59, r = R0-R3 XL XH YL YH): memory <- r, flags unchanged, 4 steps. `ST XL,[X+]` stores XL before the increment.
- **DL-016: ports only through `[IO:k]`** (reads and writes; replaces the DL-015 rule). Ports are selected from the instruction (`ADDR=IO` and k < 0x20), not from the address bus. Every pointer, stack or fetch access to 0xFF00-0xFF1F is ordinary RAM: `ST [p]`, `ST r,[p]`, pushes, `LD [p]`, `LD r,[p]`, `ALU A,[p]` and pops there read and write 32 bytes of RAM, never a port, and `[IO:k]` with k < 0x20 never touches that RAM. The emulator records the first such pointer or stack access in `CPU.port_range_ptr` (pc, address); `tests/game_sim.py` and `tests/ntf_check.py` fail on it.
- **DL-036: the program ROM 0x0000-0x7FFF is read-only.** A store there (`ST [p]`, `ST r,[p]`, a push or the stack writes of `CALL` / `CALLP` / `BRK` / interrupt entry with SP below 0x8000) changes nothing: the CPU board ties the flash /WE high and gates RAM /WE with A15 (DL-018). The emulator and the microcode model drop the store as the board does and the emulator records the first one in `CPU.rom_write` (pc, address). `tests/game_sim.py`, `tests/ntf_check.py`, the doom8 / doom8v3 runners, `tests/diag/run_diag.py` and `tests/rom/test_system_rom.py` fail on it. Variables go in RAM (0x8000 and up) or the fast page.
- `LD r,[IO:k]` (0x68-0x6F): r <- port or fast-RAM byte, flags unchanged, 3 steps (DL-016). `LD A,[IO:k]` keeps its own opcode (0x54) and sets Z N.
- **DL-014:** `LD r,[X]` / `[Y]` (0x78-0x7F) and `LD r,[X+]` / `[Y+]` (0x80-0x87): r <- [p] (`[p+]` adds 1 to the pointer after the read), flags and A unchanged, 3 steps (DL-016 removed the address-setup step). `LD A,[p]` keeps 0x50/0x51 and sets Z N, 3 steps (the 2026-12-03 setup step was removed by DL-016). Brackets are required (`LD R0,X` is an error), and loading a byte of the pointer that counts (`LD XL,[X+]`) is an error. Typical use: load a pointer from a table, `LD YL,[X+]` / `LD YH,[X+]`.
- **DL-014:** `TSTV [IO:k]` (0x48): Z N from the port or fast-RAM byte; A, C and I unchanged; nothing written. 3 steps (DL-016). Busy-wait without losing A: `w: TSTV [IO:STATUS]` / `BMI w`. The port is still read, so a port with read side effects (one that clears or advances on read) sees the read, exactly as with `LD [IO:k]`.

## I/O-page ALU operand and flag transfers (DL-012)
- `ADD ADC SUB SBC AND OR XOR CMP A,[IO:k]` (0x70-0x77): A <- A op [IO:k], flags as `ALU A,#imm` (CMP keeps A). k < 0x20 reads a port, k >= 0x20 fast RAM. 5 steps. `TST` and `BIC` have no `[IO:k]` form.
- `ST F,[IO:k]` (0x46): [IO:k] <- flags byte (Z b0, C b1, N b2, I b3, upper bits 0), flags unchanged, 4 steps (DL-016). `LD F,[IO:k]` (0x47): flags <- [IO:k] bits 0-3, **I is loaded too** (like POPF), 3 steps (DL-016). The ISA lines are named `STF` / `LDF`; the assembler and disassembler use the `ST F,...` / `LD F,...` spelling.

## Warnings (stderr)
WAI (no wake source in exhibition 1); a conditional branch with no flag-setting instruction earlier in the same straight-line block.

## Standard library (lib/stdlib.asm, call page 0x80)
`INCLUDE "stdlib.asm"` (path relative to your file; copy or point base_dir at `lib/`), then `CALLP sl_init` once. A and flags are always clobbered; X caller-saved; Y never touched. Fast page 0xF0-0xFF is reserved for the library. The whole library is 0x8000-0x80AB (172 bytes), leaving 84 bytes of the call page for game helpers.

| Routine | In | Out / clobbers | Steps (CALLP to return, one busy poll per port wait as in `tests/test_cpu.py`; measured 2026-12-04 after DL-017) |
|---|---|---|---|
| sl_init | - | cursor 0, seed 0xA5 | |
| vwait | - | waits for STATUS b7 = 0 | |
| gotoxy | R0 = x, R1 = y (0-63) | cursor = y*64 + x | 50 |
| putc | A = char | at cursor, cursor + 1 | 124 |
| puts | X = 0-terminated string | X after the 0 | 672 for 5 chars |
| puthex | A = byte | two hex digits | 308 |
| mul8 | R0, R1 | R3:R2 = R0*R1; clobbers R0 | 532 (255*255) |
| rand | - | A = 8-bit LFSR, period 255, never 0 | 27 |

Verified by tests (text output positions, 25 multiplications incl. 255*255, full rand period) and by emulator vs microcode lockstep.

`rand` clocks the LFSR once per call, so each value is the previous one shifted right by one bit (XOR 0xB8 when the bit shifted out was 1): two calls in a row are strongly related (the same flaw in the games' first generator let a snake ball reach only 123 of 988 cells). Clock it several times, or keep a wider generator, where values must look independent (the system ROM games use a 16-bit LFSR clocked 8 times per byte, `g_rand`, DL-037). Noted in DL-039; changing `rand` is an owner decision because it changes the output of NTF programs that call `RAND()`.

## Disassembler and debugger (tools/disasm.py)
- `python3 tools/disasm.py FILE.bin [--org ADDR]` or `--asm SOURCE.asm` (uses its labels, local ones as `global.local`).
  The image must fit in 0x0000-0xFFFF from ADDR; a missing file, a bad `--org` or an assembler error is one line
  on stderr (exit 1, or 2 for a bad option).
- Output always assembles back to the same bytes (checked for all 65,536 words in tests/disasm_check.py). Unused opcodes, undocumented ALU_R combinations and words with reserved bits set are printed as `DB` with the nearest instruction in a comment.
- `python3 tools/disasm.py debug SOURCE.asm [-x SCRIPT]`, commands: `b ADDR|LABEL` breakpoint, `w ADDR` stop on write, `s [N]` step, `c` continue, `r` registers, `m ADDR [N]` memory, `d [ADDR] [N]` disassemble, `q` quit. Local labels are written `global.local`. A bad command (unknown label,
  missing argument, address past 0xFFFF) prints `error: ...` and the session goes on; `d` wraps at 0xFFFF like the PC.
