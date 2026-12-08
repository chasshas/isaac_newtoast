; 1호기 ISA 요구사항 §6 예제 (1_ISA_.docx). Reconstructed from the document text.
; Changes from the document, all marked:
;   6.5  ADD A,A is not encodable (Q7). Replaced by SHL A (the doc says SHL may
;        replace it, and the rev-2 notes say example 6.5 must use SHL).
;   6.3  SCORE is a RAM variable at 0x8100 (it was in the ROM data block at 0x0702,
;        where the store is dropped: the ROM is read-only, DL-036). Its initial value
;        is loaded with the program, like vwait at 0x8000.
; Symbols below are from DL-002 / DL-006 PROPOSED maps.
STATUS   EQU 0x07        ; b0 TXBUSY, b4 VBUSY, b7 BUSY = TXBUSY | VBUSY
VADDR_L  EQU 0x00
VADDR_H  EQU 0x01
VDATA    EQU 0x02

; ---- 6.1 video port write wait --------------------------------------
        ORG 0x8000        ; call page 0x80 = first RAM page (CALLP target)
vwait:  LD   A, [IO:STATUS]  ; F1: N = b7 = BUSY
        BMI  vwait
        RET

; ---- 6.2 font copy 2 KB --------------------------------------------
        ORG 0x0200
fontcopy:
        CALLP vwait
        LDI  A, #0x00
        ST   A, [IO:VADDR_L]
        CALLP vwait
        LDI  A, #0x80
        ST   A, [IO:VADDR_H]
        LDI  XH, #hi(FONT)
        LDI  XL, #0x00
loop:   CALLP vwait
        LD   A, [X+]
        ST   A, [IO:VDATA]
        MOV  A, XH
        CMP  A, #hi(FONT)+8
        BNE  loop
        RET

; ---- 6.3 16-bit score += 10 ----------------------------------------
        ORG 0x0300
addscore:
        LDI  XH, #hi(SCORE)
        LDI  XL, #lo(SCORE)
        LD   A, [X]
        ADD  A, #10
        ST   A, [X+]
        LD   A, [X]
        ADC  A, #0
        ST   A, [X]
        RET

        ORG 0x8100        ; RAM variable (DL-036: a store to 0x0000-0x7FFF is dropped)
SCORE:  DB 0xF6, 0x00     ; 246 (+10 = 256, carry into high byte)

; ---- 6.4 8-bit Galois LFSR, state in R3 ----------------------------
        ORG 0x0400
rand:   MOV  A, R3
        SHR  A
        BCC  noflip
        XOR  A, #0xB8
noflip: MOV  R3, A
        RET

; ---- 6.5 jump table ------------------------------------------------
        ORG 0x0500
jtab:   SHL  A            ; x2  (was ADD A,A in the document)
        LDI  XH, #hi(STATES)
        MOV  XL, A
        LD   A, [X+]
        MOV  R0, A
        LD   A, [X]
        MOV  XH, A
        MOV  A, R0
        MOV  XL, A
        JMP  X

; ---- 6.6 far jump macro --------------------------------------------
        ORG 0x0600
farjmp: JMPF far_target

; ---- data ----------------------------------------------------------
        ORG 0x0700
STATES: DB 0x10, 0x00, 0x20, 0x00      ; index 0 -> 0x0010, index 1 -> 0x0020
        ORG 0x3000
far_target:
        HLT
        ORG 0x4000
FONT:   DB 0x00                        ; placeholder (2 KB font in real image)
