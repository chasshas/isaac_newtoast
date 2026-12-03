; Bench stress test, rev 4 (R3-S2). Self-checking, 4096 iterations.
; Ends at "pass" or "fail" (HLT). The PC LEDs show which; A holds the last value.
; Covers: full carry chain, borrow, N, CMP -> branch (delayed Z), shifts,
; PUSH/POP and CALLP/RET (SP write + count), store then load after an
; address-source switch, and the I/O page address path (fast variable 0xFF20).
        LDI  XH,#0xFE
        LDI  XL,#0xFF
        MOV  SP,X           ; SP = 0xFEFF
        LDI  R0,#0          ; inner counter (256)
        LDI  R1,#0          ; outer counter (16)
        LDI  YH,#0x81       ; data at 0x8100 (0x8000-0x80FF = call page)
        LDI  YL,#0x00
loop:
        LDI  A,#0xFF
        ADD  A,#0x01        ; 0x00: Z=1 C=1 (full carry chain)
        BNE  fail
        BCC  fail
        LDI  A,#0x7F
        ADD  A,#0x01        ; 0x80: N=1
        BPL  fail
        CMP  A,#0x80        ; delayed Z, then branch
        BNE  fail
        SUB  A,#0x81        ; 0xFF, borrow: C=0
        BCS  fail
        SHR  A              ; 0x7F, C=1
        BCC  fail
        ROR  A              ; 0xBF, C=1
        SWAP A              ; 0xFB
        CMP  A,#0xFB
        BNE  fail
        PUSH A
        CALLP sub           ; clobbers A
        POP  A
        CMP  A,#0xFB
        BNE  fail
        ST   [Y]            ; RAM store (Q10)
        LDI  A,#0
        LD   [Y]            ; read after address switch
        CMP  A,#0xFB
        BNE  fail
        ST   [IO:0x20]      ; fast variable, I/O page address path
        LDI  A,#0
        LD   [IO:0x20]
        CMP  A,#0xFB
        BNE  fail
        TRA  R0
        ADD  A,#0x01
        TAR  R0
        BNE  loop
        TRA  R1
        ADD  A,#0x01
        TAR  R1
        CMP  A,#0x10
        BNE  loop
pass:   HLT                 ; PC LEDs stop at pass + 2

        ORG  0x00F0
fail:   HLT                 ; PC LEDs stop at 0x00F2

        ORG  0x8000         ; CALLP page 0x80 (RAM; the loader puts it there)
sub:    LDI  A,#0x11
        RET
