; ---------------------------------------------------------------- thing records
; record (16 B): 0 kind (0 none, 1 imp, 2 item, 3 fireball, 4 explosion), 1 x, 2 y (1/8 cell), 3 state / item type,
; 4 timer, 5 hp / vx, 6 cooldown / vy, 7 aux, 8 depth, 9 screen x + 32, 10 scale, 11 bottom row, 12 frame
        ALIGN 256
objload:
        LD   [IO:CURL]
        TAR  YL
        LD   [IO:CURH]
        TAR  YH
        LD   [Y+]
        ST   [IO:O_K]
        LD   [Y+]
        ST   [IO:O_X]
        LD   [Y+]
        ST   [IO:O_Y]
        LD   [Y+]
        ST   [IO:O_ST]
        LD   [Y+]
        ST   [IO:O_TM]
        LD   [Y+]
        ST   [IO:O_HP]
        LD   [Y+]
        ST   [IO:O_VY]
        LD   [Y+]
        ST   [IO:O_AUX]
        LD   [Y+]
        ST   [IO:O_DEP]
        LD   [Y+]
        ST   [IO:O_SX]
        LD   [Y+]
        ST   [IO:O_SC]
        LD   [Y+]
        ST   [IO:O_BOT]
        LD   [Y+]
        ST   [IO:O_FR]
        RET
objsave:
        LD   [IO:CURL]
        TAR  YL
        LD   [IO:CURH]
        TAR  YH
        LD   [IO:O_K]
        ST   [Y+]
        LD   [IO:O_X]
        ST   [Y+]
        LD   [IO:O_Y]
        ST   [Y+]
        LD   [IO:O_ST]
        ST   [Y+]
        LD   [IO:O_TM]
        ST   [Y+]
        LD   [IO:O_HP]
        ST   [Y+]
        LD   [IO:O_VY]
        ST   [Y+]
        LD   [IO:O_AUX]
        ST   [Y+]
        LD   [IO:O_DEP]
        ST   [Y+]
        LD   [IO:O_SX]
        ST   [Y+]
        LD   [IO:O_SC]
        ST   [Y+]
        LD   [IO:O_BOT]
        ST   [Y+]
        LD   [IO:O_FR]
        ST   [Y+]
        RET
; advance CURL/CURH to the next record; Z = 1 when past the last one
nextrec:
        LD   [IO:CURL]
        ADD  A,#16
        ST   [IO:CURL]
        LD   [IO:CURH]
        ADC  A,#0
        ST   [IO:CURH]
        CMP  A,#hi(THG) + 1
        BNE  .no
        LD   [IO:CURL]
        CMP  A,#0x80
.no:    RET
firstrec:
        LDI  A,#lo(THG)
        ST   [IO:CURL]
        LDI  A,#hi(THG)
        ST   [IO:CURH]
        RET

; ---------------------------------------------------------------- smul: R3:R2 = R0 * R1 (both signed 8 bit). Clobbers A, X, R0, R1.
        ALIGN 256
smul:
        TRA  R0
        ST   [IO:T1]
        TRA  R1
        ST   [IO:T2]
        CALLP qmul
        LD   [IO:T1]
        BPL  .a
        LD   [IO:T2]
        TAR  R0
        TRA  R3
        SUB  A,R0
        TAR  R3
.a:     LD   [IO:T2]
        BPL  .b
        LD   [IO:T1]
        TAR  R0
        TRA  R3
        SUB  A,R0
        TAR  R3
.b:     RET

; ---------------------------------------------------------------- project: every thing -> depth, screen x, visible list
        ALIGN 256
project:
        LDI  A,#0
        ST   [IO:NVIS]
        CALLR firstrec
.th:    CALLR objload
        LD   [IO:O_K]
        BEQ  .skip
        LDI  A,#0xFF
        ST   [IO:O_SX]
        LDI  A,#0
        ST   [IO:O_DEP]
        CALLR projA
        LD   [IO:O_DEP]
        BEQ  .sv
        CALLR projB
.sv:    CALLR objsave
.skip:  CALLR nextrec
        BNE  .th
        RET

; projA: dx, dy and depth (O_DEP = 0 when behind / too far)
        ALIGN 256
projA:
        LD   [IO:O_X]
        TAR  R0
        LD   [IO:PXW]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP1]           ; dx (signed)
        LD   [IO:O_Y]
        TAR  R0
        LD   [IO:PYW]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP2]           ; dy
        LD   [IO:TMP1]
        TAR  R0
        LD   [IO:CS]
        TAR  R1
        CALLR smul
        TRA  R2
        ST   [IO:TMP3]
        TRA  R3
        ST   [IO:TMP4]           ; dx * cos
        LD   [IO:TMP2]
        TAR  R0
        LD   [IO:SN]
        TAR  R1
        CALLR smul
        LD   [IO:TMP3]
        ADD  A,R2
        TAR  R2                  ; depth16 low
        LD   [IO:TMP4]
        ADC  A,R3
        TAR  R3                  ; depth16 high
        BMI  .out                ; behind the player
        CMP  A,#0x20
        BCS  .out                ; 128 cells/8 or more away
        SHL  A
        SHL  A
        ST   [IO:T5]
        TRA  R2
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        TAR  R1
        LD   [IO:T5]
        OR   A,R1
        CMP  A,#4
        BCS  .dk
        LDI  A,#4
.dk:    ST   [IO:O_DEP]
.out:   RET

; projB: lateral position -> screen column, scale, bottom row, visible list
        ALIGN 256
projB:
        LD   [IO:TMP2]
        TAR  R0
        LD   [IO:CS]
        TAR  R1
        CALLR smul
        TRA  R2
        ST   [IO:TMP3]
        TRA  R3
        ST   [IO:TMP4]           ; dy * cos
        LD   [IO:TMP1]
        TAR  R0
        LD   [IO:SN]
        TAR  R1
        CALLR smul
        LD   [IO:TMP3]
        SUB  A,R2
        TAR  R2                  ; lateral16 = dy*cos - dx*sin
        LD   [IO:TMP4]
        SBC  A,R3
        TAR  R3
        ADD  A,#0x20
        CMP  A,#0x40
        BCS  .out                ; |lateral| > 127 units
        TRA  R3
        SHL  A
        SHL  A
        ST   [IO:T5]
        TRA  R2
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        TAR  R1
        LD   [IO:T5]
        OR   A,R1
        ST   [IO:TMP4]           ; lateral (signed 8 bit, 1/8 cell)
        BPL  .ab
        XOR  A,#0xFF
        ADD  A,#1
.ab:    TAR  R0
        LD   [IO:O_DEP]
        SHL  A
        CMP  A,R0
        BCC  .out                ; outside +-63 degrees
        LD   [IO:O_DEP]
        TAR  XL
        LDI  XH,#hi(RECT)
        LD   [X]
        ST   [IO:T6]
        TAR  R1
        LD   [IO:TMP4]
        TAR  R0
        CALLP qmul
        LD   [IO:TMP4]
        BPL  .lp
        LD   [IO:T6]
        TAR  R0
        TRA  R3
        SUB  A,R0
        TAR  R3
.lp:    TRA  R3
        SHL  A
        SHL  A
        SHL  A
        ST   [IO:T5]
        TRA  R2
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        TAR  R1
        LD   [IO:T5]
        OR   A,R1
        ADD  A,#64
        ST   [IO:O_SX]
        LD   [IO:O_DEP]
        TAR  XL
        LDI  XH,#hi(WHT)
        LD   [X]
        ST   [IO:T7]             ; half height at this depth
        ADD  A,#7
        CMP  A,#16
        BCC  .bk
        LDI  A,#15
.bk:    ST   [IO:O_BOT]
        LD   [IO:T7]
        ADD  A,#lo(IMPSC)
        TAR  XL
        LDI  XH,#hi(IMPSC)
        LD   [X]
        ST   [IO:O_SC]
        ; append to the visible list with its depth bucket
        LD   [IO:CURL]
        SWAP A
        AND  A,#15
        TAR  R0
        LD   [IO:CURH]
        SUB  A,#hi(THG)
        SWAP A
        OR   A,R0
        TAR  R1                  ; thing id
        LD   [IO:NVIS]
        ADD  A,#lo(VISL)
        TAR  XL
        LDI  XH,#hi(VISL)
        TRA  R1
        ST   [X]
        LD   [IO:NVIS]
        ADD  A,#0x20+lo(VISL)
        TAR  XL
        LD   [IO:O_DEP]
        SHR  A
        SHR  A
        SHR  A
        ST   [X]                 ; bucket (VISL + 0x20)
        LD   [IO:NVIS]
        ADD  A,#1
        ST   [IO:NVIS]
.out:   RET

; ---------------------------------------------------------------- drawthings: far to near, depth-tested per column
        ALIGN 256
drawthings:
        LDI  A,#15
        ST   [IO:PASS]
.pass:  LDI  A,#0
        ST   [IO:T8]
.li:    LD   [IO:NVIS]
        TAR  R0
        LD   [IO:T8]
        CMP  A,R0
        BCS  .np
        ADD  A,#0x20+lo(VISL)
        TAR  XL
        LDI  XH,#hi(VISL)
        LD   [X]                 ; bucket
        TAR  R1
        LD   [IO:PASS]
        CMP  A,R1
        BNE  .nx
        LD   [IO:T8]
        ADD  A,#lo(VISL)
        TAR  XL
        LD   [X]
        ST   [IO:CURID]
        SWAP A
        AND  A,#0xF0
        ST   [IO:CURL]
        LD   [IO:CURID]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        ADD  A,#hi(THG)
        ST   [IO:CURH]
        CALLR objload
        CALLR drawone
.nx:    LD   [IO:T8]
        ADD  A,#1
        ST   [IO:T8]
        BRA  .li
.np:    LD   [IO:PASS]
        SUB  A,#1
        ST   [IO:PASS]
        BPL  .pass
        RET

; drawone: sprite of the thing in O_* (kind, frame, scale) at its projected place
        ALIGN 256
drawone:
        LD   [IO:O_K]
        CMP  A,#1
        BNE  .nimp
        LD   [IO:O_FR]
        SHL  A
        SHL  A
        TAR  R0
        LD   [IO:O_SC]
        ADD  A,R0
        SHL  A
        ADD  A,#lo(IMPT)
        TAR  XL
        LDI  A,#hi(IMPT)
        ADC  A,#0
        TAR  XH
        BRA  .ptr
.nimp:  CMP  A,#2
        BNE  .nit
        LD   [IO:O_ST]
        SHL  A
        ADD  A,#lo(ITEMT)
        TAR  XL
        LDI  A,#hi(ITEMT)
        ADC  A,#0
        TAR  XH
        BRA  .ptr
.nit:   LD   [IO:O_SC]           ; fireball / explosion
        CMP  A,#2
        LDI  A,#0
        ADC  A,#0                ; 1 when far (scale >= 2)
        TAR  R0
        LD   [IO:O_K]
        SUB  A,#3
        SHL  A
        OR   A,R0
        SHL  A
        ADD  A,#lo(FBT)
        TAR  XL
        LDI  A,#hi(FBT)
        ADC  A,#0
        TAR  XH
.ptr:   LD   [X+]
        TAR  YL
        LD   [X]
        TAR  YH
        LD   [Y+]
        ST   [IO:SPW]
        LD   [Y+]
        ST   [IO:SPH]
        LD   [Y+]
        TAR  R0                  ; centre column offset
        LD   [IO:O_SX]
        SUB  A,#32
        SUB  A,R0
        ST   [IO:SPXL]
        LD   [IO:O_K]
        CMP  A,#3
        BCS  .fire
        LD   [IO:SPH]            ; things standing on the floor
        TAR  R0
        LD   [IO:O_BOT]
        SUB  A,R0
        ADD  A,#1
        ST   [IO:SPYT]
        BRA  .go
.fire:  LD   [IO:SPH]            ; fireballs fly at eye height
        SHR  A
        TAR  R0
        LDI  A,#8
        SUB  A,R0
        ST   [IO:SPYT]
.go:    LD   [IO:O_DEP]
        ST   [IO:SPZ]
        LDP  X,#drawspr
        CALL X
        RET

; ---------------------------------------------------------------- drawspr: Y -> glyph cells; SPXL SPYT SPW SPH SPZ CURID
        ALIGN 256
drawspr:
        LD   [IO:SPZ]
        TAR  R0
        LD   [IO:SPYT]
        TAR  R2
        LD   [IO:SPH]
        ST   [IO:ROWC]
.row:   LD   [IO:SPXL]
        TAR  R1
        LD   [IO:SPW]
        ST   [IO:COLC]
.px:    LD   [Y+]
        BEQ  .sk                 ; transparent cell
        TAR  R3
        TRA  R2
        CMP  A,#16
        BCS  .sk                 ; row outside the view (negative rows wrap high)
        TRA  R1
        CMP  A,#64
        BCS  .sk
        SHR  A
        ADD  A,#lo(DEPTH)
        TAR  XL
        LDI  XH,#hi(DEPTH)
        LD   [X]
        CMP  A,R0
        BCC  .sk                 ; a wall is nearer in this column
        TRA  R2
        SHR  A
        SHR  A
        ADD  A,#hi(FB)
        TAR  XH
        TRA  R2
        AND  A,#3
        SWAP A
        SHL  A
        SHL  A
        OR   A,R1
        TAR  XL
        TRA  R3
        ST   [X]
        LD   [IO:CURID]
        CMP  A,#0xFF
        BEQ  .sk
        TRA  R1
        ADD  A,#lo(IDB)
        TAR  XL
        LDI  XH,#hi(IDB)
        LD   [IO:CURID]
        ST   [X]
.sk:    INCR R1
        LD   [IO:COLC]
        SUB  A,#1
        ST   [IO:COLC]
        BNE  .px
        INCR R2
        LD   [IO:ROWC]
        SUB  A,#1
        ST   [IO:ROWC]
        BNE  .row
        RET

; ---------------------------------------------------------------- calcpw: player position in 1/8 cell, cos/sin of the angle
        ALIGN 256
calcpw:
        LD   [IO:PXH]
        SHL  A
        SHL  A
        SHL  A
        TAR  R0
        LD   [IO:PXL]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        OR   A,R0
        ST   [IO:PXW]
        LD   [IO:PYH]
        SHL  A
        SHL  A
        SHL  A
        TAR  R0
        LD   [IO:PYL]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        OR   A,R0
        ST   [IO:PYW]
        LD   [IO:ANG]
        ADD  A,#lo(COST)
        TAR  XL
        LDI  XH,#hi(COST)
        LD   [X]
        ST   [IO:CS]
        LD   [IO:ANG]
        ADD  A,#lo(SINT)
        TAR  XL
        LD   [X]
        ST   [IO:SN]
        RET
