; =====================================================================
; NTF runtime (lib/ntf_rt.asm). The compiler copies only the routines a program
; uses. Each routine starts with ";;; ROUTINE name [dependencies] [stdlib]".
; Called with the CALLF macro (LDI XH / LDI XL / CALL X), so X is clobbered.
; Scratch bytes in the fast page: NT0..NT7 = 0xE8..0xEF (reserved by NTF).
; Y is never touched. Flags and A are clobbered.
; =====================================================================
NT0 EQU 0xE8
NT1 EQU 0xE9
NT2 EQU 0xEA
NT3 EQU 0xEB
NT4 EQU 0xEC
NT5 EQU 0xED
NT6 EQU 0xEE
NT7 EQU 0xEF

;;; ROUTINE ntf_mul16 stdlib
; R3:A * R2:R1 -> R3:A (low 16 bits; same for signed and unsigned). Clobbers R0-R3.
ntf_mul16:
        ST   [IO:NT0]          ; xl
        TRA  R3
        ST   [IO:NT1]          ; xh
        TRA  R1
        ST   [IO:NT2]          ; yl
        TRA  R2
        ST   [IO:NT3]          ; yh
        LD   [IO:NT0]
        TAR  R0
        LD   [IO:NT2]
        TAR  R1
        CALLP mul8             ; R3:R2 = xl*yl
        TRA  R2
        ST   [IO:NT4]
        TRA  R3
        ST   [IO:NT5]
        LD   [IO:NT0]
        TAR  R0
        LD   [IO:NT3]
        TAR  R1
        CALLP mul8             ; xl*yh, low byte only
        LD   [IO:NT5]
        ADD  A,R2
        ST   [IO:NT5]
        LD   [IO:NT1]
        TAR  R0
        LD   [IO:NT2]
        TAR  R1
        CALLP mul8             ; xh*yl, low byte only
        LD   [IO:NT5]
        ADD  A,R2
        TAR  R3
        LD   [IO:NT4]
        RET

;;; ROUTINE ntf_divs16
; Signed 16-bit division, truncating toward zero (Fortran). In: R3:A = n, R2:R1 = d.
; Out: R3:A = n / d, R2:R1 = MOD(n, d) (sign of n). Division by zero: quotient -1, remainder n.
ntf_divs16:
        ST   [IO:NT0]          ; NL (becomes the quotient)
        TRA  R1
        OR   A,R2
        BNE  .dnz
        LD   [IO:NT0]          ; d = 0: remainder n, quotient -1 (the loop below gives a quotient of all ones,
        TAR  R1                ; which the sign fix-up turned into +1 for a negative n)
        TRA  R3
        TAR  R2
        LDI  A,#0xFF
        TAR  R3
        RET
.dnz:   TRA  R3
        ST   [IO:NT1]          ; NH
        AND  A,#0x80
        ST   [IO:NT5]          ; remainder sign
        TRA  R3
        XOR  A,R2
        AND  A,#0x80
        ST   [IO:NT4]          ; quotient sign
        TRA  R3
        TST  A,#0x80
        BEQ  .np
        LD   [IO:NT0]
        TAR  R0
        LDI  A,#0
        SUB  A,R0
        ST   [IO:NT0]
        LD   [IO:NT1]
        TAR  R0
        LDI  A,#0
        SBC  A,R0
        ST   [IO:NT1]
.np:    TRA  R2
        TST  A,#0x80
        BEQ  .dp
        LDI  A,#0
        SUB  A,R1
        TAR  R1
        LDI  A,#0
        SBC  A,R2
        TAR  R2
.dp:    LDI  A,#0
        ST   [IO:NT2]          ; RL
        ST   [IO:NT3]          ; RH
        LDI  R0,#16
.lp:    LD   [IO:NT0]
        SHL  A
        ST   [IO:NT0]
        LD   [IO:NT1]
        ROL  A
        ST   [IO:NT1]
        LD   [IO:NT2]
        ROL  A
        ST   [IO:NT2]
        LD   [IO:NT3]
        ROL  A
        ST   [IO:NT3]
        LD   [IO:NT2]
        SUB  A,R1
        TAR  R3
        LD   [IO:NT3]
        SBC  A,R2
        BCC  .sk
        ST   [IO:NT3]
        TRA  R3
        ST   [IO:NT2]
        LD   [IO:NT0]
        OR   A,#1
        ST   [IO:NT0]
.sk:    DECR R0
        BNE  .lp
        LD   [IO:NT4]
        BEQ  .qp
        LD   [IO:NT0]
        TAR  R0
        LDI  A,#0
        SUB  A,R0
        ST   [IO:NT0]
        LD   [IO:NT1]
        TAR  R0
        LDI  A,#0
        SBC  A,R0
        ST   [IO:NT1]
.qp:    LD   [IO:NT5]
        BEQ  .rp
        LD   [IO:NT2]
        TAR  R0
        LDI  A,#0
        SUB  A,R0
        ST   [IO:NT2]
        LD   [IO:NT3]
        TAR  R0
        LDI  A,#0
        SBC  A,R0
        ST   [IO:NT3]
.rp:    LD   [IO:NT3]
        TAR  R2
        LD   [IO:NT2]
        TAR  R1
        LD   [IO:NT1]
        TAR  R3
        LD   [IO:NT0]
        RET

;;; ROUTINE ntf_divmod10
; Unsigned R3:R0 / 10 -> quotient in R3:R0, remainder in A. Clobbers R1, R2.
ntf_divmod10:
        LDI  A,#0
        TAR  R1
        LDI  R2,#16
.l:     TRA  R0
        SHL  A
        TAR  R0
        TRA  R3
        ROL  A
        TAR  R3
        TRA  R1
        ROL  A
        TAR  R1
        CMP  A,#10
        BCC  .s
        SUB  A,#10
        TAR  R1
        TRA  R0
        OR   A,#1
        TAR  R0
.s:     DECR R2
        BNE  .l
        TRA  R1
        RET

;;; ROUTINE ntf_putdec ntf_divmod10 stdlib
; Print R3:A as a signed decimal number at the text cursor.
ntf_putdec:
        TAR  R0
        TRA  R3
        TST  A,#0x80
        BEQ  .pos
        LDI  A,#'-'
        CALLP putc
        LDI  A,#0
        SUB  A,R0
        TAR  R0
        LDI  A,#0
        SBC  A,R3
        TAR  R3
.pos:   LDI  A,#0
        PUSH A
.dl:    CALLF ntf_divmod10
        ADD  A,#'0'
        PUSH A
        TRA  R0
        OR   A,R3
        BNE  .dl
.pl:    POP  A
        BEQ  .done
        CALLP putc
        BRA  .pl
.done:  RET

;;; ROUTINE ntf_newline stdlib
; Move the text cursor to the start of the next row (y*64 + x layout).
ntf_newline:
        LD   [IO:SL_CUR_L]
        AND  A,#0xC0
        ADD  A,#0x40
        ST   [IO:SL_CUR_L]
        LD   [IO:SL_CUR_H]
        ADC  A,#0
        ST   [IO:SL_CUR_H]
        RET

;;; ROUTINE ntf_ishft
; ISHFT on a 16-bit pattern: R3:A value, R1 = signed shift count (positive = left, logical).
ntf_ishft:
        TAR  R0
        TRA  R1
        TST  A,#0x80
        BNE  .right
.ll:    TRA  R1
        BEQ  .done
        TRA  R0
        SHL  A
        TAR  R0
        TRA  R3
        ROL  A
        TAR  R3
        DECR R1
        BRA  .ll
.right: LDI  A,#0
        SUB  A,R1
        TAR  R1
.rl:    TRA  R1
        BEQ  .done
        TRA  R3
        SHR  A
        TAR  R3
        TRA  R0
        ROR  A
        TAR  R0
        DECR R1
        BRA  .rl
.done:  TRA  R0
        RET

;;; ROUTINE ntf_copy
; Copy R3:R2 bytes (nonzero) from R1:R0 (hi:lo address) to [Y]. Start-up DATA initialiser only.
        ALIGN 32               ; whole routine inside one page: its branch must stay short (X is live)
ntf_copy:
        MOV  XL,R0
        MOV  XH,R1
.l:     LD   [X+]
        ST   [Y+]
        TRA  R2
        SUB  A,#1
        TAR  R2
        TRA  R3
        SBC  A,#0
        TAR  R3
        OR   A,R2
        BNE  .l
        RET
