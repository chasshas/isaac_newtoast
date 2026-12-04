; Application test for Isaac Newtoast rev 4. ROM image at 0x0000.
;
; Small real programs whose results run_diag.py checks against Python:
;   0x8100  64 bytes  8-bit Galois LFSR (taps 0xB8), seed 0x01
;   0x8200  64 bytes  the same bytes sorted ascending (bubble sort, unsigned)
;   0x8300  2 bytes   CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) of the sorted bytes, low byte first
;   0x8304  4 bytes   0xBEEF * 0x1234, low byte first (shift-and-add)
;   0x8308  2 bytes   0xBEEF / 0x2D quotient, low byte first (restoring division)
;   0x830A  1 byte    remainder
;   0x8310  5 bytes   0xBEEF in decimal ASCII ("48879")
; Uses the assembler macros LDP, INCR, DECR, BLS and JMPF, subroutines through CALL X,
; and the pointer ALU forms (ADC A,[X+], CMP A,[X]).
; Result: pass = HLT at pass_halt (A = 0xA5). A wrong result is only seen by the
; checker (on hardware: dump RAM 0x8100-0x8314 through the monitor).

LFSR    EQU 0x8100
SORTED  EQU 0x8200
CRC     EQU 0x8300
PROD    EQU 0x8304
QUOT    EQU 0x8308
REM     EQU 0x830A
DEC     EQU 0x8310
MCAND   EQU 0x8320          ; 32-bit multiplicand work area
MPLIER  EQU 0x8324          ; 16-bit multiplier work area

MACRO DIGIT p               ; R1:R0 = value; ASCII digit of value / p -> [X+], R1:R0 = value mod p
        LDI  R2,#0x30
.d\@:   TRA  R0
        SUB  A,#lo(p)
        TAR  YL
        TRA  R1
        SBC  A,#hi(p)
        BCC  .e\@
        TAR  R1
        TRA  YL
        TAR  R0
        INCR R2
        BRA  .d\@
.e\@:   ST   R2,[X+]
ENDM

        ORG  0x0000
        JMPF start
        ORG  0x0008
        JMPF trap
        ORG  0x0010
        JMPF trap

        ORG  0x0020
start:  DI
        LDP  X,#0xFEFF
        MOV  SP,X
        LDP  X,#lfsr
        CALL X
        LDP  X,#sort
        CALL X
        LDP  X,#crc16
        CALL X
        LDP  X,#mul16
        CALL X
        LDP  X,#div16
        CALL X
        LDP  X,#decimal
        CALL X
        LDI  A,#0xA5
pass_halt:
        HLT
trap:
fail_halt:
        HLT

; ---- LFSR: 64 values
        ORG  0x0100
lfsr:   LDP  X,#LFSR
        LDI  A,#0x01
        LDI  R1,#64
.l:     SHR
        BCC  .n
        XOR  A,#0xB8
.n:     ST   [X+]
        TAR  R0
        DECR R1
        BEQ  .done
        TRA  R0
        BRA  .l
.done:  RET

; ---- copy and bubble sort
sort:   LDP  X,#LFSR
        LDP  Y,#SORTED
        LDI  R1,#64
.cp:    LD   A,[X+]
        ST   [Y+]
        DECR R1
        BNE  .cp
        LDI  R3,#63             ; compares in this pass
.pass:  LDP  X,#SORTED
        MOV  R2,R3
.in:    MOV  YL,XL              ; Y = address of a[i]
        MOV  YH,XH
        LD   R0,[X+]            ; R0 = a[i], X -> a[i+1]
        TRA  R0
        CMP  A,[X]
        BLS  .ok                ; a[i] <= a[i+1]
        LD   A,[X]
        ST   [Y]
        ST   R0,[X]
.ok:    DECR R2
        BNE  .in
        DECR R3
        BNE  .pass
        RET

; ---- CRC-16/CCITT-FALSE, crc in R1 (high) : R0 (low)
        ORG  0x0200
crc16:  LDI  R0,#0xFF
        LDI  R1,#0xFF
        LDP  X,#SORTED
        LDI  R3,#64
.byte:  LD   A,[X+]
        XOR  A,R1
        TAR  R1
        LDI  R2,#8
.bit:   SHL  R0                 ; A <- R0 << 1, C = old bit 7
        TAR  R0
        ROL  R1                 ; A <- R1 << 1 | C, C = old bit 7
        TAR  R1
        BCC  .nx
        TRA  R0
        XOR  A,#0x21
        TAR  R0
        TRA  R1
        XOR  A,#0x10
        TAR  R1
.nx:    DECR R2
        BNE  .bit
        DECR R3
        BNE  .byte
        LDP  X,#CRC
        ST   R0,[X+]
        ST   R1,[X]
        RET

; ---- 16 x 16 -> 32 multiply, shift and add through RAM
        ORG  0x0300
mul16:  LDP  X,#MCAND
        LDI  A,#0xEF
        ST   [X+]
        LDI  A,#0xBE
        ST   [X+]
        LDI  A,#0
        ST   [X+]
        ST   [X+]
        LDI  A,#0x34            ; MPLIER follows MCAND
        ST   [X+]
        LDI  A,#0x12
        ST   [X]
        LDP  X,#PROD
        LDI  A,#0
        ST   [X+]
        ST   [X+]
        ST   [X+]
        ST   [X]
        LDI  R3,#16
.loop:  LDP  Y,#MPLIER+1        ; multiplier >>= 1, C = old bit 0
        LD   A,[Y]
        SHR
        ST   [Y]
        LDP  Y,#MPLIER
        LD   A,[Y]
        ROR
        ST   [Y]
        BCC  .shift
        LDP  X,#MCAND           ; PROD += MCAND
        LDP  Y,#PROD
        LD   A,[Y]
        ADD  A,[X+]
        ST   [Y+]
        LD   A,[Y]
        ADC  A,[X+]
        ST   [Y+]
        LD   A,[Y]
        ADC  A,[X+]
        ST   [Y+]
        LD   A,[Y]
        ADC  A,[X+]
        ST   [Y]
.shift: LDP  X,#MCAND           ; MCAND <<= 1
        LD   A,[X]
        SHL
        ST   [X+]
        LD   A,[X]
        ROL
        ST   [X+]
        LD   A,[X]
        ROL
        ST   [X+]
        LD   A,[X]
        ROL
        ST   [X]
        DECR R3
        BNE  .loop
        RET

; ---- 16 / 8 restoring division: R1:R0 = dividend -> quotient, R2 = remainder
        ORG  0x0400
div16:  LDI  R0,#0xEF
        LDI  R1,#0xBE
        LDI  R2,#0
        LDI  R3,#16
.loop:  SHL  R0
        TAR  R0
        ROL  R1
        TAR  R1
        ROL  R2
        TAR  R2
        BCS  .sub               ; 9-bit remainder: always >= divisor
        CMP  A,#0x2D
        BCC  .no
.sub:   TRA  R2
        SUB  A,#0x2D
        TAR  R2
        TRA  R0
        OR   A,#1
        TAR  R0
.no:    DECR R3
        BNE  .loop
        LDP  X,#QUOT
        ST   R0,[X+]
        ST   R1,[X+]
        ST   R2,[X]
        RET

; ---- decimal ASCII of 0xBEEF
        ORG  0x0500
decimal:
        LDI  R0,#0xEF
        LDI  R1,#0xBE
        LDP  X,#DEC
        DIGIT 10000
        DIGIT 1000
        DIGIT 100
        DIGIT 10
        TRA  R0
        ADD  A,#0x30
        ST   [X]
        RET
