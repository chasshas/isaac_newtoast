# NTF worklog (update as stages complete)
Started 2026-12-03. Baseline tools/loop.sh run started before any change.

## Design decisions
- Single file compiler/ntf.py (lexer, parser, sema, codegen, peephole, branch relaxation, CLI).
- Eval convention: 8-bit value in A, 16-bit value in R3:A (R3 = high). Spills on the hardware stack.
- Static allocation; hot scalars to fast page by weighted use count (two-pass codegen).
- Runtime routines in lib/ntf_rt.asm, called via CALLF macro (LDI XH/XL + CALL X); stdlib via CALLP.
- Branches emitted symbolic; assembler "crosses page" error -> that line relaxed to BxxF, repeat.

## Stages
- [x] 0 baseline loop.sh (11 stages PASS before changes)
- [x] 1 lexer/parser
- [x] 2 codegen core + runtime + CLI
- [x] 3 tests/ntf (32 run + 7 error programs) + ntf_check.py + fuzz 600 expr + 450 compare (all pass)
- [x] 4 snake.f90 vs game_sim.asm
- [x] 5 microcode lockstep
- [x] 6 loop.sh stage ntf
- [x] 7 FORTRAN.md
- [x] 8 profile + ISA proposals
- [x] 9 decisions.md section, REPORT.md

## Final state (all stages done)
- [x] 4 snake vs asm equal (27 writes); 5 lockstep 7 programs; 6 loop.sh stage ntf, full loop 12/12 PASS
- [x] 7 FORTRAN.md; 8 tools/profile_ntf.py + REPORT section 5; 9 decisions.md section + compiler/REPORT.md (Korean)
- Remaining / not done: DOOM8 port (optional), register argument passing, real-hardware run.
