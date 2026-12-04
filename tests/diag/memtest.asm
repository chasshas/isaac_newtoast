; Memory test for Isaac Newtoast rev 4 machines. ROM image at 0x0000.
;
; Uses registers only (no stack, no RAM variables), so it can test all of RAM.
; Phase 1  ROM checksum: 16-bit sum of 0x0000-0x7FFD must equal the word at
;          0x7FFE (low) / 0x7FFF (high); run_diag.py writes it into the image.
; Phase 2  address-in-address: every RAM byte gets (address low XOR address high),
;          then all are read back. Finds shorted, open or swapped address lines.
; Phase 3  March C- with background 0x00 / 0xFF        (stuck-at, transition,
; Phase 4  March C- with background 0x55 / 0xAA         coupling faults)
;          up w0; up r0 w1; up r1 w0; down r0 w1; down r1 w0; up r0
; RAM range: RAM_LO (page-aligned) to 0xFFFF, which includes 0xFF00-0xFF1F
; (RAM for pointers, DL-016) and the fast page.
;
; Result: pass = HLT at pass_halt (A = 0xA5).
;         fail = HLT at fail_halt, R1 = phase (1-4), X = failing address
;         (phase 1: X = 0x7FFE), A = value read, R2 = value expected (phases 3-4).

RAM_LO  EQU 0x8000
ROMSUM  EQU 0x7FFE

        ORG  0x0000
        JMPF start
        ORG  0x0008             ; IRQ / BRK: not expected
        LDI  R1,#0xF0
        JMPF fail
        ORG  0x0010             ; NMI: not expected
        LDI  R1,#0xF1
        JMPF fail

        ORG  0x0020
; ---- phase 1: ROM checksum
start:  DI
        LDI  R1,#1
        LDI  R0,#0              ; the sum lives in R3 (high) : R2 (low)
        LDI  R2,#0
        LDI  R3,#0
        LDI  XH,#0
        LDI  XL,#0
.sum:   LD   A,[X+]
        ADD  A,R2
        TAR  R2
        TRA  R3
        ADC  A,#0
        TAR  R3
        TRA  XL
        CMP  A,#lo(ROMSUM)
        BNE  .sum
        TRA  XH
        CMP  A,#hi(ROMSUM)
        BNE  .sum
        LD   A,[X+]             ; X = 0x7FFE
        CMP  A,R2
        BNE  .bad
        LD   A,[X]
        CMP  A,R3
        BEQ  p2
.bad:   LDI  XH,#hi(ROMSUM)
        LDI  XL,#lo(ROMSUM)
        JMPF fail

; ---- phase 2: address in address
p2:     LDI  R1,#2
        LDI  XH,#hi(RAM_LO)
        LDI  XL,#lo(RAM_LO)
.w:     TRA  XL
        XOR  A,XH
        ST   [X+]
        TRA  XH
        BNE  .w                 ; X wraps from 0xFFFF to 0x0000
        LDI  XH,#hi(RAM_LO)
.r:     TRA  XL
        XOR  A,XH
        TAR  R2
        LD   A,[X]
        CMP  A,R2
        BNE  .bad
        INC  X
        TRA  XH
        BNE  .r
        JMPF p3
.bad:   JMPF fail

; ---- phases 3 and 4: March C-. R2 = background, R3 = its complement.
p3:     LDI  R1,#3
        LDI  R2,#0x00
        LDI  R3,#0xFF
        JMPF march
p4:     LDI  R1,#4
        LDI  R2,#0x55
        LDI  R3,#0xAA
        JMPF march
done:   LDI  A,#0xA5
pass_halt:
        HLT

; ---- one March C- run with R2 / R3; returns to p4 or done by phase number
        ORG  0x0200
march:  LDI  XH,#hi(RAM_LO)     ; up: w0
        LDI  XL,#lo(RAM_LO)
.e1:    TRA  R2
        ST   [X+]
        TRA  XH
        BNE  .e1
        LDI  XH,#hi(RAM_LO)     ; up: r0 w1
.e2:    LD   A,[X]
        CMP  A,R2
        BNE  .f0
        TRA  R3
        ST   [X+]
        TRA  XH
        BNE  .e2
        LDI  XH,#hi(RAM_LO)     ; up: r1 w0
.e3:    LD   A,[X]
        CMP  A,R3
        BNE  .f1
        TRA  R2
        ST   [X+]
        TRA  XH
        BNE  .e3
        LDI  XH,#0xFF           ; down: r0 w1
        LDI  XL,#0xFF
.e4:    LD   A,[X]
        CMP  A,R2
        BNE  .f0
        TRA  R3
        ST   [X]
        TRA  XL                 ; X <- X - 1 (pointers only count up)
        SUB  A,#1
        TAR  XL
        TRA  XH
        SBC  A,#0
        TAR  XH
        CMP  A,#hi(RAM_LO)
        BCS  .e4                ; XH >= first RAM page
        LDI  XH,#0xFF           ; down: r1 w0
        LDI  XL,#0xFF
.e5:    LD   A,[X]
        CMP  A,R3
        BNE  .f1
        TRA  R2
        ST   [X]
        TRA  XL
        SUB  A,#1
        TAR  XL
        TRA  XH
        SBC  A,#0
        TAR  XH
        CMP  A,#hi(RAM_LO)
        BCS  .e5
        LDI  XH,#hi(RAM_LO)     ; up: r0
        LDI  XL,#lo(RAM_LO)
.e6:    LD   A,[X]
        CMP  A,R2
        BNE  .f0
        INC  X
        TRA  XH
        BNE  .e6
        TRA  R1
        CMP  A,#3
        BNE  .last
        JMPF p4
.last:  JMPF done
.f1:    TAR  R0                 ; expected the complement: report it in R2
        TRA  R3
        TAR  R2
        TRA  R0
.f0:    JMPF fail

fail:
fail_halt:
        HLT
