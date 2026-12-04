; CPU self-test for Isaac Newtoast rev 4 (DL-001..DL-017). ROM image at 0x0000.
;
; Every expected value below is worked out by hand from isaac_newtoast.isa
; (freeze note 4 for flags), not taken from the emulator.
; F = flag byte as TFA reads it: Z b0, C b1, N b2, I b3.
;
; Result (see tests/diag/README.md):
;   pass: HLT at label pass_halt, A = 0xA5, fast RAM [IO:RESULT] = 0xA5
;   fail: HLT at label fail_halt, A = test group number (T n),
;         [IO:FAILV] = the wrong value (A, or F for a flag check),
;         [IO:FAILID]/[IO:FAILIDH] = check id (tests/diag/run_diag.py names the source line)
; Needs: ROM 0x0000-0x7FFF, RAM 0x8000-0x82FF and the fast page 0xFF20-0xFF3F.
; No port (k < 0x20) is touched, so it runs without the I/O coprocessor or the video card.
; The page padding (NOPs before checks that would straddle a 256-byte page) is added
; by run_diag.py when it builds build/diag/cpu_selftest.bin.

TNUM    EQU 0x20        ; fast page: current test group
RESULT  EQU 0x21        ; 0x00 running, 0xA5 pass, 0xEE fail
FAILV   EQU 0x22
FAILID  EQU 0x23
FAILIDH EQU 0x24
SAVA    EQU 0x25        ; CHKF scratch
EXPECT  EQU 0x26        ; 0x5B while a BRK is expected
FD0     EQU 0x30        ; fast-page data for ALU A,[IO:k], TSTV, ST F / LD F
FD1     EQU 0x31
DATA    EQU 0x8100      ; RAM data
STACK   EQU 0x82FF      ; SP = next free byte, grows down
CPR     EQU 0x8040      ; CALLP routine, copied to RAM at run time

; ---- check macros. A failing check loads its id into R1:R0 and jumps to fail.
MACRO T n
        LDI  A,#n
        ST   [IO:TNUM]
ENDM

MACRO CHKA v            ; A must equal v. Leaves A; flags become those of CMP.
        CMP  A,#v
        BEQ  ok\@
        LDI  R0,#lo(\@)
        LDI  R1,#hi(\@)
        JMPF fail
ok\@:
ENDM

MACRO CHKF f            ; F must equal f. Keeps A; Z N then follow A.
        ST   [IO:SAVA]
        TFA
        CMP  A,#f
        BEQ  ok\@
        LDI  R0,#lo(\@)
        LDI  R1,#hi(\@)
        JMPF fail
ok\@:   LD   A,[IO:SAVA]
ENDM

MACRO CHKAF v, f        ; flags first (any later instruction changes them), then A
        CHKF f
        CHKA v
ENDM

MACRO CHKR r, v         ; register r must equal v (A destroyed)
        TRA  r
        CHKA v
ENDM

MACRO CHKM a, v         ; RAM byte at a must equal v (A and X destroyed)
        LDI  XH,#hi(a)
        LDI  XL,#lo(a)
        LD   A,[X]
        CHKA v
ENDM

MACRO SETF f            ; F <- f (TAF also loads I from b3); A = f afterwards
        LDI  A,#f
        TAF
ENDM

MACRO BRT op, f         ; with F = f the branch must be taken
        SETF f
        op   ok\@
        LDI  R0,#lo(\@)
        LDI  R1,#hi(\@)
        JMPF fail
ok\@:
ENDM

MACRO BRN op, f         ; with F = f the branch must fall through
        SETF f
        op   bad\@
        BRA  ok\@
bad\@:  LDI  R0,#lo(\@)
        LDI  R1,#hi(\@)
        JMPF fail
ok\@:
ENDM

; ---- vectors
        ORG  0x0000
        JMPF start
        HLT
        ORG  0x0008             ; IRQ vector, also BRK
        JMPF irq
        HLT
        ORG  0x0010             ; NMI vector: never expected
        LDI  R0,#0xFE
        LDI  R1,#0xFF
        JMPF fail

; ---- start
        ORG  0x0020
start:  LDI  XH,#hi(STACK)
        LDI  XL,#lo(STACK)
        MOV  SP,X
        DI
        LDI  A,#0
        ST   [IO:RESULT]
        ST   [IO:EXPECT]

; ---- 1-3: LDI A and its flags (F1: Z N from the value, C kept)
        T 1
        SETF 0x02
        LDI  A,#0x5A
        CHKAF 0x5A, 0x02
        T 2
        SETF 0x02
        LDI  A,#0x00
        CHKAF 0x00, 0x03
        T 3
        SETF 0x00
        LDI  A,#0x80
        CHKAF 0x80, 0x04

; ---- 4: LDI r and TAR leave all flags
        T 4
        SETF 0x07
        LDI  R0,#0x00
        TAR  R1
        CHKF 0x07
        CHKR R1, 0x07
        CHKR R0, 0x00

; ---- 5: TAR / TRA on all eight registers, TRA flags
        T 5
        LDI  A,#0x11
        TAR  R0
        LDI  A,#0x22
        TAR  R1
        LDI  A,#0x33
        TAR  R2
        LDI  A,#0x44
        TAR  R3
        LDI  A,#0x55
        TAR  XL
        LDI  A,#0x66
        TAR  XH
        LDI  A,#0x77
        TAR  YL
        LDI  A,#0x88
        TAR  YH
        CHKR R0, 0x11
        CHKR R1, 0x22
        CHKR R2, 0x33
        CHKR R3, 0x44
        CHKR XL, 0x55
        CHKR XH, 0x66
        CHKR YL, 0x77
        CHKR YH, 0x88
        SETF 0x00
        TRA  YH
        CHKAF 0x88, 0x04
        LDI  A,#0x00
        TAR  R2
        SETF 0x02
        TRA  R2
        CHKAF 0x00, 0x03

; ---- 6: MOV d,s copies and leaves all flags
        T 6
        LDI  R1,#0x22
        LDI  YH,#0x88
        SETF 0x05
        MOV  R3,R1
        MOV  XL,YH
        CHKF 0x05
        CHKR R3, 0x22
        CHKR XL, 0x88

; ---- 7: TAF / TFA with I (TFA: Z N from the value, C kept)
        T 7
        SETF 0x0F
        TFA
        CHKAF 0x0F, 0x0A
        DI

; ---- 8: SEC CLC EI DI NOP
        T 8
        SETF 0x00
        SEC
        CHKF 0x02
        SETF 0x07
        CLC
        CHKF 0x05
        SETF 0x00
        EI
        CHKF 0x08
        SETF 0x08
        DI
        CHKF 0x00
        SETF 0x05
        NOP
        CHKAF 0x05, 0x05

; ---- 10-19: ALU A,#imm and TST #imm (C = no borrow; logic ops clear C)
        T 10
        SETF 0x00
        LDI  A,#0xFF
        ADD  A,#0x01
        CHKAF 0x00, 0x03
        SETF 0x02
        LDI  A,#0x7F
        ADD  A,#0x01
        CHKAF 0x80, 0x04
        T 12
        SETF 0x02
        LDI  A,#0x10
        ADC  A,#0x20
        CHKAF 0x31, 0x00
        SETF 0x02
        LDI  A,#0xFF
        ADC  A,#0x00
        CHKAF 0x00, 0x03
        SETF 0x00
        LDI  A,#0xFF
        ADC  A,#0x00
        CHKAF 0xFF, 0x04
        T 13
        SETF 0x00
        LDI  A,#0x10
        SUB  A,#0x01
        CHKAF 0x0F, 0x02
        SETF 0x02
        LDI  A,#0x00
        SUB  A,#0x01
        CHKAF 0xFF, 0x04
        SETF 0x00
        LDI  A,#0x05
        SUB  A,#0x05
        CHKAF 0x00, 0x03
        T 14
        SETF 0x02
        LDI  A,#0x10
        SBC  A,#0x01
        CHKAF 0x0F, 0x02
        SETF 0x00
        LDI  A,#0x10
        SBC  A,#0x01
        CHKAF 0x0E, 0x02
        SETF 0x00
        LDI  A,#0x00
        SBC  A,#0x00
        CHKAF 0xFF, 0x04
        T 15
        SETF 0x02
        LDI  A,#0xF0
        AND  A,#0x3C
        CHKAF 0x30, 0x00
        SETF 0x02
        LDI  A,#0x0F
        AND  A,#0xF0
        CHKAF 0x00, 0x01
        T 16
        SETF 0x02
        LDI  A,#0x80
        OR   A,#0x01
        CHKAF 0x81, 0x04
        T 17
        SETF 0x02
        LDI  A,#0xFF
        XOR  A,#0xFF
        CHKAF 0x00, 0x01
        SETF 0x02
        LDI  A,#0x5A
        XOR  A,#0xFF
        CHKAF 0xA5, 0x04
        T 18
        SETF 0x00
        LDI  A,#0x40
        CMP  A,#0x40
        CHKAF 0x40, 0x03
        SETF 0x02
        LDI  A,#0x40
        CMP  A,#0x41
        CHKAF 0x40, 0x04
        SETF 0x00
        LDI  A,#0x41
        CMP  A,#0x40
        CHKAF 0x41, 0x02
        T 19
        SETF 0x02
        LDI  A,#0x81
        TST  #0x80
        CHKAF 0x81, 0x04
        SETF 0x02
        LDI  A,#0x81
        TST  #0x02
        CHKAF 0x81, 0x01

; ---- 20: ALU A,r (R0 = 0x01, R1 = 0x80, R2 = 0xFF, R3 = 0x0F)
        T 20
        LDI  R0,#0x01
        LDI  R1,#0x80
        LDI  R2,#0xFF
        LDI  R3,#0x0F
        SETF 0x00
        LDI  A,#0xFF
        ADD  A,R0
        CHKAF 0x00, 0x03
        SETF 0x02
        LDI  A,#0x01
        ADC  A,R2
        CHKAF 0x01, 0x02
        SETF 0x02
        LDI  A,#0x00
        SUB  A,R1
        CHKAF 0x80, 0x04
        SETF 0x00
        LDI  A,#0x05
        SBC  A,R0
        CHKAF 0x03, 0x02
        SETF 0x00
        LDI  A,#0x0F
        CMP  A,R3
        CHKAF 0x0F, 0x03
        SETF 0x02
        LDI  A,#0xF5
        AND  A,R3
        CHKAF 0x05, 0x00
        SETF 0x02
        LDI  A,#0x7F
        TST  A,R1
        CHKAF 0x7F, 0x01
        SETF 0x02
        LDI  A,#0xFF
        BIC  A,R3
        CHKAF 0xF0, 0x04
        SETF 0x02
        LDI  A,#0x01
        OR   A,R1
        CHKAF 0x81, 0x04
        SETF 0x02
        LDI  A,#0x0F
        XOR  A,R2
        CHKAF 0xF0, 0x04
        CHKR R0, 0x01
        CHKR R1, 0x80
        CHKR R2, 0xFF
        CHKR R3, 0x0F

; ---- 21: ALU d,s -> A (registers unchanged), SHL r / ROL r aliases
        T 21
        LDI  R0,#0x01
        LDI  R1,#0x80
        LDI  R2,#0xFF
        LDI  R3,#0x0F
        SETF 0x00
        ADD  R1,R2
        CHKAF 0x7F, 0x02
        SETF 0x02
        ADC  R0,R0
        CHKAF 0x03, 0x00
        SETF 0x02
        SUB  R0,R1
        CHKAF 0x81, 0x04
        SETF 0x00
        SBC  R3,R0
        CHKAF 0x0D, 0x02
        SETF 0x02
        AND  R2,R3
        CHKAF 0x0F, 0x00
        SETF 0x02
        OR   R1,R0
        CHKAF 0x81, 0x04
        SETF 0x02
        XOR  R2,R1
        CHKAF 0x7F, 0x00
        SETF 0x00
        CMP  R3,R3
        CHKAF 0x0F, 0x03
        SETF 0x00
        SHL  R1
        CHKAF 0x00, 0x03
        SETF 0x02
        ROL  R0
        CHKAF 0x03, 0x00
        CHKR R0, 0x01
        CHKR R1, 0x80
        CHKR R2, 0xFF
        CHKR R3, 0x0F

; ---- 22: ALU A,[p] / A,[p+]  (DATA: 0x01 0x80 0xFF 0x0F)
        T 22
        LDI  XH,#hi(DATA)
        LDI  XL,#lo(DATA)
        LDI  A,#0x01
        ST   [X+]
        LDI  A,#0x80
        ST   [X+]
        LDI  A,#0xFF
        ST   [X+]
        LDI  A,#0x0F
        ST   [X+]
        LDI  XL,#lo(DATA)
        LDI  YH,#hi(DATA)
        LDI  YL,#lo(DATA)+2
        SETF 0x00
        LDI  A,#0xFF
        ADD  A,[X]
        CHKAF 0x00, 0x03
        SETF 0x02
        LDI  A,#0x00
        ADC  A,[Y+]
        CHKAF 0x00, 0x03
        SETF 0x00
        LDI  A,#0x05
        SUB  A,[X+]
        CHKAF 0x04, 0x02
        SETF 0x00
        LDI  A,#0x00
        SBC  A,[X]
        CHKAF 0x7F, 0x00
        SETF 0x00
        LDI  A,#0x0F
        CMP  A,[Y]
        CHKAF 0x0F, 0x03
        SETF 0x02
        LDI  A,#0xF3
        AND  A,[Y]
        CHKAF 0x03, 0x00
        SETF 0x02
        LDI  A,#0x80
        TST  A,[X+]
        CHKAF 0x80, 0x04
        SETF 0x02
        LDI  A,#0x5A
        BIC  A,[X]
        CHKAF 0x00, 0x01
        SETF 0x02
        LDI  A,#0x80
        OR   A,[Y+]
        CHKAF 0x8F, 0x04
        SETF 0x02
        LDI  A,#0x0F
        XOR  A,[X+]
        CHKAF 0xF0, 0x04
        CHKR XH, 0x81
        CHKR XL, 0x03
        CHKR YH, 0x81
        CHKR YL, 0x04

; ---- 23: ALU A,[IO:k] on fast RAM (FD0 = 0x80, FD1 = 0x01)
        T 23
        LDI  A,#0x80
        ST   [IO:FD0]
        LDI  A,#0x01
        ST   [IO:FD1]
        SETF 0x00
        LDI  A,#0x80
        ADD  A,[IO:FD0]
        CHKAF 0x00, 0x03
        SETF 0x02
        LDI  A,#0x00
        ADC  A,[IO:FD1]
        CHKAF 0x02, 0x00
        SETF 0x02
        LDI  A,#0x00
        SUB  A,[IO:FD1]
        CHKAF 0xFF, 0x04
        SETF 0x00
        LDI  A,#0x81
        SBC  A,[IO:FD0]
        CHKAF 0x00, 0x03
        SETF 0x02
        LDI  A,#0xFF
        AND  A,[IO:FD0]
        CHKAF 0x80, 0x04
        SETF 0x02
        LDI  A,#0x00
        OR   A,[IO:FD1]
        CHKAF 0x01, 0x00
        SETF 0x02
        LDI  A,#0x81
        XOR  A,[IO:FD0]
        CHKAF 0x01, 0x00
        SETF 0x00
        LDI  A,#0x80
        CMP  A,[IO:FD0]
        CHKAF 0x80, 0x03

; ---- 24: shifts and swap, A and register forms
        T 24
        SETF 0x00
        LDI  A,#0x81
        SHL
        CHKAF 0x02, 0x02
        SETF 0x00
        LDI  A,#0x81
        SHR
        CHKAF 0x40, 0x02
        SETF 0x02
        LDI  A,#0x40
        ROL
        CHKAF 0x81, 0x04
        SETF 0x02
        LDI  A,#0x02
        ROR
        CHKAF 0x81, 0x04
        SETF 0x02
        LDI  A,#0x3C
        SWAP
        CHKAF 0xC3, 0x06
        LDI  R0,#0x03
        LDI  R1,#0x80
        LDI  R3,#0x0F
        SETF 0x00
        SHR  R0
        CHKAF 0x01, 0x02
        SETF 0x00
        ROR  R0
        CHKAF 0x01, 0x02
        SETF 0x02
        ROR  R1
        CHKAF 0xC0, 0x04
        SETF 0x00
        SWAP R3
        CHKAF 0xF0, 0x04
        CHKR R0, 0x03
        CHKR R1, 0x80
        CHKR R3, 0x0F

; ---- 25: LD / ST through pointers, the I/O page and INC p
        T 25
        LDI  XH,#hi(DATA+0x10)
        LDI  XL,#lo(DATA+0x10)
        SETF 0x01
        ST   [X]                ; [0x8110] = 0x01, flags kept
        CHKF 0x01
        LDI  A,#0x9C
        ST   [X+]               ; [0x8110] = 0x9C, X = 0x8111
        LDI  A,#0x00
        ST   [X]                ; [0x8111] = 0x00
        LDI  XL,#lo(DATA+0x10)
        SETF 0x02
        LD   A,[X+]
        CHKAF 0x9C, 0x06
        CHKR XL, 0x11
        SETF 0x02
        LD   A,[X]
        CHKAF 0x00, 0x03
        T 26
        LDI  XL,#lo(DATA+0x10)
        SETF 0x05
        LD   R2,[X]             ; flags kept
        LD   R3,[X+]
        LD   YL,[X]
        CHKF 0x05
        CHKR R2, 0x9C
        CHKR R3, 0x9C
        CHKR YL, 0x00
        CHKR XL, 0x11
        T 27
        LDI  XH,#hi(DATA+0x20)
        LDI  XL,#lo(DATA+0x20)
        LDI  R0,#0x5C
        SETF 0x04
        ST   R0,[X]             ; [0x8120] = 0x5C
        ST   XL,[X+]            ; stores XL before the increment: [0x8120] = 0x20
        ST   R0,[X+]            ; [0x8121] = 0x5C, X = 0x8122
        CHKF 0x04
        CHKR XL, 0x22
        CHKM DATA+0x20, 0x20
        CHKM DATA+0x21, 0x5C
        T 28
        LDI  A,#0xC3
        ST   [IO:FD1]
        SETF 0x01
        LD   R1,[IO:FD1]        ; flags kept
        CHKF 0x01
        CHKR R1, 0xC3
        SETF 0x00
        LD   A,[IO:FD1]
        CHKAF 0xC3, 0x04
        T 29
        LDI  XH,#0x81
        LDI  XL,#0xFF
        SETF 0x07
        INC  X                  ; carries into XH, flags kept
        CHKF 0x07
        CHKR XL, 0x00
        CHKR XH, 0x82
        LDI  YH,#0xFF
        LDI  YL,#0xFF
        INC  Y                  ; 0xFFFF -> 0x0000
        CHKR YL, 0x00
        CHKR YH, 0x00
        LDI  XH,#0x81
        LDI  XL,#0xFF
        LD   A,[X+]             ; post-increment crosses the page too
        CHKR XL, 0x00
        CHKR XH, 0x82

; ---- 30-32: stack (SP = 0x82FF, next free byte; PUSH p = high then low)
        T 30
        LDI  R0,#0x11
        LDI  XH,#0x12
        LDI  XL,#0x34
        LDI  A,#0x22
        PUSH R0                 ; [0x82FF] = 0x11
        PUSH A                  ; [0x82FE] = 0x22
        SETF 0x05
        PUSHF                   ; [0x82FD] = 0x05
        PUSH X                  ; [0x82FC] = 0x12, [0x82FB] = 0x34
        CHKF 0x05
        LDI  YH,#0x82
        LDI  YL,#0xFB
        LD   A,[Y+]
        CHKA 0x34
        LD   A,[Y+]
        CHKA 0x12
        LD   A,[Y+]
        CHKA 0x05
        LD   A,[Y+]
        CHKA 0x22
        LD   A,[Y+]
        CHKA 0x11
        T 31
        LDI  XH,#0
        LDI  XL,#0
        LDI  R1,#0
        POP  X
        SETF 0x02
        POPF
        CHKF 0x05
        SETF 0x07
        POP  A                  ; A = 0x22, Z N from the value, C kept
        CHKAF 0x22, 0x02
        SETF 0x07
        POP  R1                 ; flags kept
        CHKF 0x07
        CHKR R1, 0x11
        CHKR XH, 0x12
        CHKR XL, 0x34
        T 32
        LDI  A,#0x6D            ; SP must be back at 0x82FF
        PUSH A
        POP  R2
        CHKM STACK, 0x6D
        CHKR R2, 0x6D

; ---- 33-36: JMP, CALL, RET, CALLP
        T 33
        LDI  XH,#hi(jx)
        LDI  XL,#lo(jx)
        JMP  X
        LDI  R0,#0xFD
        LDI  R1,#0xFF
        JMPF fail
jx:     LDI  YH,#hi(jy)
        LDI  YL,#lo(jy)
        JMP  Y
        LDI  R0,#0xFC
        LDI  R1,#0xFF
        JMPF fail
jy:
        T 34
        LDI  R2,#0
        LDI  XH,#hi(sub1)
        LDI  XL,#lo(sub1)
        CALL X
ret1:   CHKR R2, 0x5E
        CHKR R3, lo(ret1)
        CHKR R0, hi(ret1)
        T 35
        LDI  R2,#0
        LDI  YH,#hi(sub2)
        LDI  YL,#lo(sub2)
        CALL Y
        CHKR R2, 0x6F
        T 36
        LDI  XH,#hi(cpsrc)      ; copy the CALLP routine from ROM to the call page
        LDI  XL,#lo(cpsrc)
        LDI  YH,#hi(CPR)
        LDI  YL,#lo(CPR)
        LD   A,[X+]
        ST   [Y+]
        LD   A,[X+]
        ST   [Y+]
        LD   A,[X+]
        ST   [Y+]
        LD   A,[X+]
        ST   [Y+]
        LDI  R2,#0
        CALLP CPR
        CHKR R2, 0x77

; ---- 37: BRK and RTI (BRK pushes PCH, PCL, F | 0x10; I <- 0; RTI restores F and I)
        T 37
        LDI  R3,#0
        LDI  A,#0x5B
        ST   [IO:EXPECT]
        SETF 0x0A               ; C = 1, I = 1
        BRK  #0x2A
brk_ret:
        CHKF 0x0A
        DI
        CHKR R3, 0xB1
        LD   A,[IO:EXPECT]
        CHKA 0x00

; ---- 38: all branch conditions, taken and not taken
        T 38
        BRT  BRA, 0x00
        BRT  BRA, 0x07
        BRT  BEQ, 0x01
        BRN  BEQ, 0x06
        BRT  BNE, 0x06
        BRN  BNE, 0x01
        BRT  BCS, 0x02
        BRN  BCS, 0x05
        BRT  BCC, 0x05
        BRN  BCC, 0x02
        BRT  BMI, 0x04
        BRN  BMI, 0x03
        BRT  BPL, 0x03
        BRN  BPL, 0x04
        JMPF t39

; ---- 40-41: TSTV, ST F,[IO:k], LD F,[IO:k]
t40:    T 40
        LDI  A,#0x80
        ST   [IO:FD0]
        SETF 0x02
        TSTV [IO:FD0]           ; Z N from the byte, A C I kept
        CHKAF 0x02, 0x06
        LDI  A,#0x00
        ST   [IO:FD0]
        SETF 0x04
        TSTV [IO:FD0]
        CHKAF 0x04, 0x01
        T 41
        SETF 0x0B
        ST   F,[IO:FD1]         ; flags kept
        CHKF 0x0B
        DI
        LD   A,[IO:FD1]
        CHKA 0x0B
        LDI  A,#0x05
        ST   [IO:FD1]
        SETF 0x0A
        LD   F,[IO:FD1]         ; loads Z C N and I
        CHKF 0x05

; ---- all passed
        LDI  A,#0xA5
        ST   [IO:RESULT]
pass_halt:
        HLT

; ---- failure: R1:R0 = check id, A = wrong value
fail:   ST   [IO:FAILV]
        TRA  R0
        ST   [IO:FAILID]
        TRA  R1
        ST   [IO:FAILIDH]
        LDI  A,#0xEE
        ST   [IO:RESULT]
        LD   A,[IO:TNUM]
fail_halt:
        HLT

; ---- subroutines and the BRK handler
sub1:   LDI  R2,#0x5E           ; stacked return address: [0x82FF] = PCH, [0x82FE] = PCL
        LDI  YH,#0x82
        LDI  YL,#0xFE
        LD   R3,[Y+]
        LD   R0,[Y]
        RET
sub2:   LDI  R2,#0x6F
        RET
cpsrc:  LDI  R2,#0x77           ; copied to CPR, runs from RAM
        RET

irq:    LD   A,[IO:EXPECT]
        CMP  A,#0x5B
        BEQ  .ok
        LDI  R0,#0xFB
        LDI  R1,#0xFF
        JMPF fail
.ok:    LDI  A,#0
        ST   [IO:EXPECT]
        TFA                     ; the entry cleared I
        AND  A,#0x08
        BEQ  .f
        LDI  R0,#0xFA
        LDI  R1,#0xFF
        JMPF fail
.f:     LDI  YH,#0x82           ; frame: [0x82FF] PCH, [0x82FE] PCL, [0x82FD] F | 0x10
        LDI  YL,#0xFD
        LD   A,[Y+]
        CMP  A,#0x1A
        BNE  .bad
        LD   A,[Y+]
        CMP  A,#lo(brk_ret)
        BNE  .bad
        LD   A,[Y]
        CMP  A,#hi(brk_ret)
        BNE  .bad
        LDI  YH,#hi(brk_ret-1)  ; service code at return address - 1
        LDI  YL,#lo(brk_ret-1)
        LD   A,[Y]
        CMP  A,#0x2A
        BNE  .bad
        LDI  R3,#0xB1
        SETF 0x05               ; RTI must restore the stacked flags
        RTI
.bad:   LDI  R0,#0xF9
        LDI  R1,#0xFF
        JMPF fail

; ---- 39: branch from the last word of a page into the next page
;      (target page = page of the next instruction, DL-017 PCL load with PCH carry)
        ORG  0x1FF6
t39:    T 39
        SETF 0x00
        BRA  pg2                ; at 0x1FFE: next instruction 0x2000, so page 0x20
        LDI  R0,#0xF8
        LDI  R1,#0xFF
        JMPF fail
        ORG  0x2010
pg2:    SETF 0x01
        BNE  .bad               ; Z = 1: not taken
        BEQ  .ok
.bad:   LDI  R0,#0xF7
        LDI  R1,#0xFF
        JMPF fail
.ok:    JMPF t40
