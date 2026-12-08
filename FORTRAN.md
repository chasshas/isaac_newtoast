# NTF: Fortran subset for Isaac Newtoast

`compiler/ntf.py` compiles a Fortran 90-style, F77-semantics subset to assembly for `isaac_newtoast.py`.
The ISA, microcode and assembler are unchanged; the compiler only emits ordinary assembly source.
Runtime routines are in `lib/ntf_rt.asm`; the compiler copies only the ones a program uses.

```
python3 compiler/ntf.py prog.f90 -o build/prog.asm            # compile (+ assemble check), prints size to stderr
python3 compiler/ntf.py prog.f90 -o build/prog.asm --run       # also run on the emulator, print port writes
python3 compiler/ntf.py prog.f90 --run --max-steps 500000 --in 5=1,5=2   # scripted port reads (port=value, in order)
python3 isaac_newtoast.py run build/prog.asm                   # the .asm is a normal assembler source
python3 tests/ntf_check.py                                     # all checks (also loop stage `ntf`)
python3 tools/profile_ntf.py                                   # dynamic profile of snake + benchmark
```
Errors are `file:line:col: error: message`; exit status 1.

## 1. Source form
Free form, case-insensitive (string literals keep their case), `!` comments, `&` continuation (trailing `&`, optional
leading `&`), numeric statement labels (`10 CONTINUE`). `IMPLICIT NONE` is required in every program unit.
Numbers: decimal, `0x2A`, `0b1010`. A one-character string (`'A'`) is the integer constant of its code.
Units: `PROGRAM`, `SUBROUTINE`, `[type] FUNCTION`, `MODULE` (variables only). `CONTAINS` inside a PROGRAM
introduces further subprograms; they are ordinary units (no host association).

## 2. Types
| Declaration | Meaning |
|---|---|
| `INTEGER*1` | signed 8 bit |
| `BYTE` | unsigned 8 bit |
| `INTEGER*2`, `INTEGER` | signed 16 bit (plain `INTEGER` is 16 bit) |
| `LOGICAL` | 8 bit, 0 or 1 |
Not supported (compile error with a message): `REAL`, `DOUBLE PRECISION`, `COMPLEX`, `CHARACTER` variables,
`INTEGER*4`, real literals (`3.5`, `1E3`), `**`. Strings exist only as literals in `PRINT`, `DATA`, `CALL PUTS`, `ASM`.

Declarations: `TYPE [, attr]... [::] name[(dims)] [= init] ...`. Attributes: `PARAMETER`, `FAST`, `AT(addr)`,
`PORT(k)`, `DIMENSION(...)`, `INTENT(...)` (ignored), `SAVE` (ignored; all variables are static). Also the statements
`PARAMETER (n = 10)`, `DIMENSION`, `DATA x /1/, a /3*0, 5/`, `COMMON /blk/ a, b(4)`, `POINTER (p, buf)`, `USE mod`.
Arrays: 1-D or 2-D, constant bounds (`n`, `lo:hi`), column-major, lower bound default 1, no bounds checking.
Dummy arrays may end in `*` (assumed size). A `DATA` string fills consecutive bytes: `DATA msg /'Hi'/`.
`COMMON` blocks are matched by name; all units must declare the same sequence of types and sizes
(storage association is by position, checked). `MODULE m` with variable declarations plus `USE m` shares them.

## 3. Expressions
Operators by precedence: `.EQV. .NEQV.` < `.OR.` < `.AND.` < `.NOT.` < `== /= < <= > >=` (and `.EQ.` ...) < `+ -` < `* / MOD`.
`.AND./.OR.` short-circuit. Integer operators never accept LOGICAL operands and vice versa.

Typing (documented rule, checked by the fuzz tests):
* An integer *constant* (literal, `PARAMETER`, one-char string, folded constant expression) adapts to the other
  operand: it takes that operand's type if the value fits (`INTEGER*1` -128..127, `BYTE` 0..255), else the result is `INTEGER*2`.
* Two operands of the same 8-bit type give that 8-bit type and **wrap** (BYTE 200 + 100 = 44).
* Anything else (8 with 16 bit, `BYTE` with `INTEGER*1`) is computed in `INTEGER*2`; 8-bit values are sign- (`INTEGER*1`)
  or zero- (`BYTE`, `LOGICAL`) extended.
* So `y * 64` with `BYTE y` is an 8-bit product; write `INT2(y) * 64` for a 16-bit one.
* Assignment converts to the target type (truncation or extension). A constant that cannot fit the target
  (`INTEGER*1 x; x = 300`) is a compile error.
* `/` and `MOD` truncate toward zero (`MOD` has the sign of the dividend); the operands are evaluated in 16 bit signed.
  Division by zero is not trapped: quotient -1, remainder = dividend (for either sign of the dividend; fixed by DL-039).
* Comparisons use the common type; `INTEGER*1` and `INTEGER*2` compare signed, `BYTE` unsigned.
* Constant expressions are folded exactly (arbitrary precision) and must fit the type where they are used.

Intrinsics: `IAND IOR IEOR NOT ISHFT ISHFTC BTEST IBSET IBCLR ABS MIN MAX MOD INT1 UINT1 INT2 LOC PEEK INP RAND MUL8`.
`ISHFT(i, n)` shifts the bit pattern of `i` at its own width (logical; `n` > 0 left, < 0 right; |n| >= width gives 0; `n` may be
a variable). `ISHFTC` needs a constant shift and the full width (8 or 16). `BTEST`, `IBSET`, `IBCLR` need a constant bit
position. `INT1`/`UINT1`/`INT2` convert (`UINT1` gives `BYTE`). `ABS(-128)` stays -128 (8-bit wrap).
`MIN`/`MAX` take 2 or more arguments and use the typing rule above.

## 4. Statements
`=`, `CALL`, `IF (c) stmt`, `IF/ELSE IF/ELSE/END IF`, `DO v = a, b [, step]` / `END DO` (also the labelled form
`DO 10 v = ...`, terminal labels may be shared), `DO WHILE (c)`, bare `DO` (loop until `EXIT`), `EXIT`, `CYCLE`, `GOTO n`
(also `GO TO`), `CONTINUE`, `SELECT CASE (int) / CASE (v, lo:hi, :hi, lo:) / CASE DEFAULT / END SELECT`, `RETURN`, `STOP`
(= `HLT`), `PRINT *, items`, `ASM`.
`DO` follows Fortran: trip count `MAX((b - a + s) / s, 0)` is computed once; the loop variable ends at the last value plus
the step; the step may be a variable (it is evaluated once). A `DO` loop with constant bounds and step costs
one counter (8 bit up to 255 trips, else 16 bit) kept in memory.
Statement functions, arithmetic IF, computed GOTO, `ENTRY`, `EQUIVALENCE`, formatted I/O are not supported.

## 5. Extensions for this machine
**Cray pointers.** `POINTER (p, buf)` with `INTEGER*2 :: p` and `buf` declared as an ordinary scalar or array
(it gets no storage). `buf` and `buf(i)` access memory at `p`. `p = LOC(x)` (also `LOC(a(i))`, `LOC(dummy)`) or a constant address; `p = p + 2`
is plain 16-bit arithmetic. *Pointer-walk loops:* in a `DO` loop whose body touches a scalar 1-byte pointee exactly once in
a top-level assignment and ends its pointer use with `p = p + 1` (no `EXIT/CYCLE/GOTO/ASM` in the body), the compiler
keeps `p` in Y and emits `LD [Y+]` / `ST [Y+]` (Y is saved with `PUSH Y`/`POP Y` in subprograms, and `p` is written back after the loop).
**PEEK/POKE.** `PEEK(addr)` returns a `BYTE`; `CALL POKE(addr, v)`. Constant addresses in the fast page / port page use `[IO:k]`. `PEEK` and `POKE` with a variable address go through a pointer, which never reaches a port (DL-016: such an access to 0xFF00-0xFF1F reads or writes RAM there); use `INP` / `OUTP` or a constant address for ports.
**Ports.** `INP(k)` and `CALL OUTP(k, v)` with a constant `k` in 0..0x1F. `INTEGER*1, PORT(0x02) :: vdata`
makes the variable a port: `vdata = c` is `ST [IO:2]`, reading it is `LD [IO:2]`. Port variables are 8-bit scalars.
**Placement.** `INTEGER*1, FAST :: hp` forces a scalar (or small array) into the fast page; `INTEGER*1, AT(0x8300) :: map(256)`
fixes the address (RAM 0x8100-0xFEFF or the fast page 0xFF20-0xFFE7; overlaps are errors). Without attributes the compiler
puts the most-used scalars in the fast page (use counts weighted by loop depth, measured in a first code-generation pass).
**Inline assembly.** `ASM 'LDI A,#1'`, or a block
```
  ASM
    LD  [IO:{hp.io}]     ; {name} = 16-bit address of a variable, {name.io} = fast-page/port offset
    ADD A,#1
  END ASM
```
Block lines are copied verbatim (assembler syntax, `;` comments). The compiler keeps no values in registers between
statements; ASM may clobber A, R0-R3, X, flags (not Y, not SP).
**stdlib calls** (`lib/stdlib.asm`, included automatically at 0x8000 when used, `CALLP sl_init` is added to the start-up):

| Statement / function | Argument convention (by value) |
|---|---|
| `CALL GOTOXY(x, y)` | R0 = x, R1 = y (0..63): text cursor = y*64 + x |
| `CALL PUTC(c)` | A = character code |
| `CALL PUTHEX(b)` | A = byte, prints two hex digits |
| `CALL PUTS('text')` or `CALL PUTS(addr)` | X = address of a 0-terminated string |
| `CALL VWAIT` | waits for STATUS.BUSY = 0 |
| `RAND()` | `BYTE` from the 8-bit LFSR (never 0). Each value is the previous one shifted right by one bit (XOR 0xB8 when a 1 is shifted out), so consecutive values are strongly related; see `ASSEMBLER.md`, standard library |
| `MUL8(a, b)` | `INTEGER*2` = a*b of two unsigned bytes (value above 32767 appears negative) |
`PRINT *, 'TEXT', n, ...` writes strings with `puts` and integers as signed decimal (`INTEGER*2`; `BYTE`/`LOGICAL` extended;
`LOGICAL` prints 0/1) with the runtime `ntf_putdec`, then moves the cursor to the next row. No separators are added between items.
The cursor is the stdlib cursor (`0xF0/0xF1`); use `CALL GOTOXY` to position it.

## 6. Calling convention and code generation
* Evaluation: an 8-bit value is in A, a 16-bit value in R3:A (R3 = high). Binary operations evaluate the left side,
  spill it with `PUSH` if the right side is not a constant or simple variable, move the right side to R1 (R2:R1 for 16 bit),
  and use ALU `A,R1` forms (`ADC R3,R2` etc. for the high byte). R0 is the scratch register. All of R0-R3, A, X and the flags are
  clobbered by any expression; nothing is live in registers across statements.
* All variables, dummy-argument slots and compiler temporaries are static (no recursion; recursion, direct or through other units,
  is a compile error naming the cycle). Frames are not on the stack: the stack holds only return addresses, expression spills and
  the digits printed by `ntf_putdec`.
* Arguments are by reference (Fortran). Every dummy argument has a 2-byte static slot holding the address of the actual argument;
  the caller writes the slots, then `CALLF unit` (assembler macro: `LDI XH / LDI XL / CALL X`). A variable or array element is passed by address; any other
  expression (including a constant) is evaluated into a temporary whose address is passed (changes made by the callee are
  discarded; port variables are passed this way too). If every call site of a unit passes the same address for an argument
  (the usual case for singleton helpers), the slot is written once in the start-up code and the call sites skip it.
  Argument types must match exactly (`INTEGER*1` vs `BYTE` is an error); arrays/scalars must match the dummy.
* A `FUNCTION` returns its value in A (and R3 for `INTEGER*2`); the result variable is the function name.
* X is caller-saved, Y is callee-saved and never changed (except the pointer-walk loop above). SP is set to 0xFEFF at reset.
* Branches are emitted symbolically; if the assembler reports a page crossing the compiler rewrites that branch into the long form
  (`BxxF`, clobbers X; the compiler never keeps X live across a branch) and assembles again. A long branch that would itself
  straddle a page boundary is moved with `ALIGN 256`.
* DL-011 instructions in generated code (measured in compiler/REPORT.md and the job report): an 8-bit `+ - AND OR XOR` or comparison whose right
  operand is a memory byte (RAM scalar, array element with a fast-page `INTEGER*2` or `BYTE` index, or a by-reference/pointer scalar whose slot is in the
  fast page) is emitted as `ALU A,[X]`; a fast-page or PORT scalar of the operand's own type goes straight into R1 (and R2) with `LD r,[IO:k]`, so the
  left operand never needs PUSH/POP; 16-bit fast values load as `LD R3,[IO:k+1]` + `LD [IO:k]`; pointers in the fast page load as `LD XL/XH,[IO:k]`;
  a fast-page `INTEGER*2` index (+/- constant) becomes `LD / ADD / TAR XL / LD / ADC / TAR XH` with the constant folded into the base (the carry survives LD and TAR);
  stores to an element/pointee whose address code uses only A, XL, XH park the value in R1 (R3) and use `ST R1,[X]` / `ST R1,[X+]` + `ST R3,[X]`;
  a constant or fast-page value is stored after the address is built (no PUSH/POP at all); `v = v +/- constant` on a fast-page `INTEGER*2` is `LD / ADD / ST` per byte.
  Not used: `ALU A,[X+]` / `[Y+]` and `ST r,[p+]` for ALU operands (no walking-pointer pattern outside the existing `LD/ST [Y+]` loop), `TFA` / `TAF`
  (generated code never saves or restores the flag byte; no real use found). `ALU A,[X]` does not apply to 16-bit operands (the high byte would need `ADC R3,[X]`, which does not exist).
* Peephole clean-ups (adjacent `TRA/TAR` pairs, `ST/LD` of the same fast-page cell (never a port: a port read is kept, since it reads a different register and can have side effects), `PUSH/POP`, branch to the next label, redundant `TST`, `LD [IO:k]; TAR r` followed by an instruction that overwrites A becomes `LD r,[IO:k]`)
  run before assembling. Constant powers of two are shifts; a `BYTE` widened and multiplied by a power of two uses SWAP/AND.
* Runtime routines (all in `lib/ntf_rt.asm`, called with `CALLF`, scratch bytes 0xFFE8-0xFFEF): `ntf_mul16` (R3:A * R2:R1, three `mul8`
  calls), `ntf_divs16` (signed divide/mod), `ntf_divmod10`, `ntf_putdec`, `ntf_newline`, `ntf_ishft`, `ntf_copy`. 8-bit `*` is `mul8` from the stdlib.
  Measured on the emulator (steps include the operand loads and the store): 16-bit `+` 55, 16-bit `*` 1667, 16-bit `/` 1665,
  `PRINT *, a` of a 4-digit value 4181. These figures predate DL-016 (2026-12-04), which removed one step from every
  `[IO:k]` load and store and from `LD [p]` / `LD r,[p]`, and DL-017 (2026-12-04, accepted by the owner), which removes one step
  from every branch and every `ALU A,#imm`; read them as upper bounds until re-measured.

## 7. Memory layout of a compiled program
| Address | Contents |
|---|---|
| 0x0000 | reset stub: `SP = 0xFEFF`, jump to start. 0x0008 / 0x0010: `RTI` (IRQ/BRK and NMI vectors, no handler) |
| 0x0018 | start-up (stdlib init, constant argument slots, DATA initialisation), `PROGRAM`, then the subprograms |
| after the code | string literals (0-terminated), DATA tables, runtime routines. Must stay below 0x8000 |
| 0x8000-0x80AB | stdlib (172 bytes, only when used; the image contains it, the loader/monitor copies it to RAM) |
| 0x8100-0xFDFF | static variables not placed in the fast page; `AT` objects |
| 0xFEFF down | stack |
| 0xFF20-0xFFE7 | fast page: hot scalars and `FAST`/`AT` objects (`LD/ST [IO:k]`, k = 0x20..0xE7) |
| 0xFFE8-0xFFEF | NTF runtime scratch; 0xFFF0-0xFFFF stdlib cursor, seed, counter |
`DATA` initial values are stored in ROM and copied/stored by the start-up code; uninitialised variables are not cleared.

## 8. Examples
`examples/snake.f90` (the snake frame loop of `tests/game_sim.asm`), `examples/bench.f90` (sieve + bubble sort).
```fortran
program demo
  implicit none
  integer*1, port(0x02) :: vdata
  integer*1, fast :: hp
  integer*2 :: p
  integer*1 :: cell, row(8)
  pointer (p, cell)
  integer :: i
  hp = 20
  p = loc(row(1))
  do i = 1, 8
    cell = hp + i
    p = p + 1
  end do
  vdata = row(8)
  print *, 'ROW8=', row(8)
end program demo
```

## 9. Limits and known behaviour
* Code (including runtime and strings) must fit below 0x8000; variables below 0xFE00. Arrays up to 28 KB each.
* No bounds checks; no uninitialised-variable checks. The 8-bit wrap rule (section 3) is deliberate and easy to trip over.
* 16-bit `*` and `/` are software routines (about 1,670 steps each); 8-bit `*` is the stdlib `mul8` (587 steps for 255*255, ASSEMBLER.md).
* Argument passing costs 4-5 instructions per dummy-scalar access (address slot, then `[X]`); loops over scalars of the same unit are cheaper than through arguments.
* Internal procedures (`CONTAINS`) do not see the host's variables; use `COMMON` or a `MODULE`.
* `ASM` blocks inside pointer-walk loops disable the Y optimisation; ASM must not change Y or SP.
* No interrupt handlers (IRQ/NMI vectors are `RTI`); use `ASM` and your own vectors if needed.
* The stdlib is copied by the loader, not by the start-up code.
* Expression depth: about 90 levels of parentheses, or about 240 terms in one sum such as `a + b + ...`;
  beyond that the compiler stops with `nested too deeply` at that line. Split long sums into several statements.
