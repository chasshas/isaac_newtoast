# Task: NTF — a Fortran subset compiler for Isaac Newtoast

Workdir: /home/ubuntu/isaac_newtoast. Owner decision (2026-12-03): programs will be written in Fortran with pointer and
port extensions instead of hand assembly (assembly costs too many tokens and is too complex).
All code, comments, docs, file names in ENGLISH. Final reply and compiler/REPORT.md in Korean.

Read first: ASSEMBLER.md, isaac_newtoast.isa (header freeze notes), lib/stdlib.asm, tests/game_sim.asm,
games/doom8/doom8.asm (v2), the skill notes below.

## Hard rules
- ISA is frozen for this task: do NOT change isaac_newtoast.isa, CPU semantics, microcode.py. 16-bit fixed instructions
  only. Assembler bug fixes allowed (+ regression test in tests/test_cpu.py).
- Compiler output = assembly source for the existing assembler (isaac_newtoast.py). Never emit machine code directly.
- Keep every existing stage of tools/loop.sh passing. Server: 2 OCPU / 11 GB; stop if MemAvailable < 2 GB.
- Report only measured numbers. Write progress to compiler/WORKLOG.md as you go (done / remaining).

## Machine facts the code generator must respect
- Accumulator machine: A + R0-R3 (8-bit), X, Y (16-bit pointers, post-increment only), SP. XL/XH/YL/YH addressable.
- Flags Z C N (C = no borrow). Every instruction that writes A sets Z,N. Branches are in-page (256 B);
  assembler errors on a page cross. Long-branch macros BxxF/JMPF clobber X. Handle this (e.g. relaxation: assemble,
  on "crosses page" error switch that branch to the long form, repeat).
- Fast page [IO:k], k = 0x20..0xEF (0xF0-0xFF reserved by stdlib): 1-instruction access — put hot scalars there.
- Ports: [IO:k] k < 0x20 at 0xFF00-0xFF1F. RAM 0x8000-0xFEFF; 0x8000-0x80FF = CALLP page (stdlib + helpers, keep <= 0x8100).
  Program code may live in ROM (0x0000-0x7FFF) or RAM, as existing programs do. X caller-saved, Y callee-saved.

## Language (free-form, Fortran 90 style syntax, F77 semantics)
- IMPLICIT NONE required. Case-insensitive. `!` comments. `&` continuation.
- Types: INTEGER*1 (signed 8), BYTE (unsigned 8), INTEGER*2 (signed 16), LOGICAL (8-bit), CHARACTER constants only
  (string literals for PRINT / DATA). No REAL/DOUBLE/COMPLEX (compile error with a clear message).
- PARAMETER, DATA, arrays 1-D and 2-D with constant bounds (column-major, 1-based, custom lower bound allowed),
  module-level globals via COMMON or a single MODULE with variables.
- PROGRAM, SUBROUTINE, FUNCTION, CALL, RETURN, STOP. Arguments by reference (Fortran semantics); scalars may be passed
  in registers as an optimisation if semantics are kept. No recursion (static frames, compile error if detected).
- Control: IF / ELSE IF / ELSE / END IF, logical IF, DO i = a, b [, step] / END DO, DO WHILE, EXIT, CYCLE,
  numeric labels + GOTO, CONTINUE, SELECT CASE (integer).
- Operators: + - * / MOD, comparisons (.EQ. and ==, ...), .AND. .OR. .NOT. .EQV., unary minus.
  Mixed 8/16-bit arithmetic with Fortran-like promotion. * and / via runtime routines (8x8, 16x16, div/mod).
- Intrinsics: IAND IOR IEOR NOT ISHFT ISHFTC BTEST IBSET IBCLR ABS MIN MAX, INT1/INT2 conversions, LOC(x) (address).

## Extensions (pointer + port, the owner's requirement)
- Cray pointers: `POINTER (p, buf)` with `INTEGER*2 :: p`; `buf` can be scalar or array; p = LOC(x) or a constant.
  Code generator should map hot pointer loops onto X/Y with [p+] post-increment where it can.
- PEEK(addr) / POKE(addr, v) for raw memory.
- Ports: `INP(k)` function and `CALL OUTP(k, v)` (k constant 0..0x1F -> [IO:k]); also a declaration form
  `INTEGER*1, PORT(0x02) :: vdata` so `vdata = c` writes the port.
- Placement: `INTEGER*1, FAST :: hp` puts a scalar in the fast page; `INTEGER*1, AT(0x8300) :: map(256)` fixes an address.
- `ASM 'LDI A,#1'` / `ASM ... END ASM` block for inline assembly; `CALL name` to stdlib routines
  (vwait gotoxy putc puts puthex mul8 rand) with a documented argument convention.
- `PRINT *, 'TEXT', n` lowered to stdlib puts/putdec on the text screen (cursor via CALL GOTOXY(x,y)).

## Deliverables
1. compiler/ntf.py: lexer, parser, semantic checks (clear line:col errors), codegen to asm, peephole optimiser,
   CLI: `python3 compiler/ntf.py prog.f90 -o build/prog.asm [--run] [--max-steps N]` (--run assembles and runs on the
   emulator, prints ports/halt state). Runtime routines in lib/ntf_rt.asm.
2. tests/ntf/: >= 25 small programs with expected results checked automatically (tests/ntf_check.py): arithmetic 8/16-bit
   incl. signed compare and mul/div/mod edge cases, arrays 1-D/2-D, DO with negative step, nested loops, EXIT/CYCLE,
   SELECT CASE, functions/subroutines with by-reference args, pointers, PEEK/POKE, ports, FAST/AT placement,
   inline ASM, PRINT, compile errors (REAL, recursion, undeclared) produce errors. Also random expression fuzz:
   generate random integer expressions, compile, run, compare with a Python reference (>= 300 cases).
3. Proof on a real program: rewrite tests/game_sim.asm's game (snake frame loop) in Fortran (examples/snake.f90)
   and show its VRAM/port output equals the asm version's for the same input; report code size and steps per frame
   vs hand assembly (measured). Optionally the DOOM8 v2 game logic.
4. Microcode lockstep on at least 3 compiled programs (import microcode; mc.lockstep(img, n)).
5. Add stage `ntf` to tools/loop.sh; full loop must pass; tests/test_cpu.py must pass.
6. FORTRAN.md (English): language reference, extensions, calling convention, memory layout, examples, limits.
7. Run tools/profile_mix.py-style dynamic profile on compiled snake + one benchmark and list in REPORT.md which
   ISA proposals (A: ALU A,[X]/[Y]; B: INC/DEC r; C: ALU A,[IO:k]; D: CALLP page latch) would help compiled code most,
   with measured pattern frequencies. Do not implement them.
8. Append a short "NTF Fortran compiler" section to isaac_newtoast_isa_rev3_decisions.md (no ISA change).
