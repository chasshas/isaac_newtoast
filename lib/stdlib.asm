; =====================================================================
; Isaac Newtoast standard library (stdlib.asm) - call page 0x80 (RAM)
; Use:   INCLUDE "stdlib.asm"   (from a file in the same folder; the
;        library sets its own ORG 0x8000 and restores nothing else, so
;        put your own ORG after the INCLUDE)
;        CALLP sl_init once at start, then CALLP <routine>.
; Convention: arguments in A / R0-R3 / X as listed. A and the flags are
; always clobbered. X is caller-saved, Y is callee-saved (never touched).
; Fast page 0xF0-0xFF is reserved for the library.
; Video (port contract DL-013): VADDR_L/H = ports 0x00/0x01, VDATA = 0x02, address = y*64 + x.
; STATUS (0x07) b7 = BUSY (TXBUSY | VBUSY): wait before every video write.
; =====================================================================
SL_STATUS  EQU 0x07
SL_VADDR_L EQU 0x00
SL_VADDR_H EQU 0x01
SL_VDATA   EQU 0x02
SL_CUR_L   EQU 0xF0          ; cursor = VRAM address of the next putc
SL_CUR_H   EQU 0xF1
SL_RNG     EQU 0xF2          ; random state (never 0)
SL_CNT     EQU 0xF3          ; scratch counter (mul8)
SL_COLS    EQU 64

        ORG 0x8000
; ---- sl_init: cursor = 0, random seed = 0xA5. Clobbers A.
sl_init:
        LDI  A,#0
        ST   [IO:SL_CUR_L]
        ST   [IO:SL_CUR_H]
        LDI  A,#0xA5
        ST   [IO:SL_RNG]
        RET

; ---- vwait: wait until STATUS.BUSY = 0. Clobbers A.
vwait:  LD   [IO:SL_STATUS]
        BMI  vwait
        RET

; ---- gotoxy: R0 = x (0-63), R1 = y (0-63) -> cursor = y*64 + x. Clobbers A.
gotoxy:
        TRA  R1
        AND  A,#3
        SWAP A               ; (y & 3) << 4
        SHL  A
        SHL  A               ; (y & 3) << 6
        OR   A,R0
        ST   [IO:SL_CUR_L]
        TRA  R1
        SHR  A
        SHR  A               ; y >> 2
        ST   [IO:SL_CUR_H]
        RET

; ---- putc: A = character, written at the cursor; cursor + 1. Clobbers A.
putc:
        PUSH A
        CALLP vwait
        LD   [IO:SL_CUR_L]
        ST   [IO:SL_VADDR_L]
        CALLP vwait
        LD   [IO:SL_CUR_H]
        ST   [IO:SL_VADDR_H]
        CALLP vwait
        POP  A
        ST   [IO:SL_VDATA]
        LD   [IO:SL_CUR_L]
        ADD  A,#1
        ST   [IO:SL_CUR_L]
        LD   [IO:SL_CUR_H]
        ADC  A,#0
        ST   [IO:SL_CUR_H]
        RET

; ---- puts: X = address of a 0-terminated string. X ends after the 0.
puts:
.next:  LD   [X+]
        BEQ  .done           ; F1: LD sets Z
        CALLP putc
        BRA  .next
.done:  RET

; ---- puthex: A = byte, printed as two hex digits. Clobbers A.
puthex:
        PUSH A
        SWAP A
        CALLP .digit
        POP  A
.digit: AND  A,#0x0F
        CMP  A,#10
        BLO  .num
        ADD  A,#'A' - '0' - 10
.num:   ADD  A,#'0'
        CALLP putc
        RET

; ---- mul8: R3:R2 = R0 * R1 (unsigned). Clobbers A, R0.
mul8:
        LDI  A,#0
        TAR  R2
        TAR  R3
        LDI  A,#8
        ST   [IO:SL_CNT]
.loop:  TRA  R2              ; result <<= 1
        SHL  A
        TAR  R2
        TRA  R3
        ROL  A
        TAR  R3
        TRA  R0              ; multiplier <<= 1, top bit -> C
        SHL  A
        TAR  R0
        BCC  .skip
        TRA  R2              ; result += R1
        ADD  A,R1
        TAR  R2
        TRA  R3
        ADC  A,#0
        TAR  R3
.skip:  LD   [IO:SL_CNT]
        SUB  A,#1
        ST   [IO:SL_CNT]
        BNE  .loop
        RET

; ---- rand: A = next value of an 8-bit Galois LFSR (period 255, never 0).
rand:
        LD   [IO:SL_RNG]
        SHR  A
        BCC  .keep
        XOR  A,#0xB8
.keep:  ST   [IO:SL_RNG]
        RET
sl_end:
