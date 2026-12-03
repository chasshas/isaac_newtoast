; ---------------------------------------------------------------- small helpers
MACRO ABSA
        BPL  .ab\@
        XOR  A,#0xFF
        ADD  A,#1
.ab\@:
ENDM

        ALIGN 256
; wfree: FX, FY (1/8 cell) -> A = map cell (Z = 1 when empty)
wfree:  LD   [IO:FY]
        SHR  A
        SHR  A
        SHR  A
        SWAP A
        TAR  R0
        LD   [IO:FX]
        SHR  A
        SHR  A
        SHR  A
        OR   A,R0
        TAR  XL
        LDI  XH,#MAPHI
        LD   [X]
        RET

; hurt: A = damage to the player
hurt:   TAR  R0
        LD   [IO:HP]
        SUB  A,R0
        BCS  .ok
        LDI  A,#0
.ok:    ST   [IO:HP]
        LDI  A,#8
        ST   [IO:FACET]
        LDI  A,#SOUND_PAIN
        ST   [IO:SND]
        LD   [IO:HP]
        BNE  .r
        LDI  A,#2
        ST   [IO:STATE]
.r:     RET

; setfp: record pointer of thing id A -> CURL/CURH
setrec: ST   [IO:T1]
        SWAP A
        AND  A,#0xF0
        ST   [IO:CURL]
        LD   [IO:T1]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        ADD  A,#hi(THG)
        ST   [IO:CURH]
        RET

; ---------------------------------------------------------------- imp line of sight: A = 1 when the player can be seen
        ALIGN 256
imp_los:
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        TAR  R1
        TRA  R0
        SUB  A,R1                ; dx
        ST   [IO:TMP1]
        TRA  R1
        SHR  A
        SHR  A
        SHR  A
        ST   [IO:TMP5]           ; x16 high = O_X >> 3
        TRA  R1
        AND  A,#7
        SWAP A
        SHL  A                   ; (O_X & 7) << 5
        OR   A,#16
        ST   [IO:TMP6]           ; x16 low
        LD   [IO:TMP1]           ; step = dx * 4 as 16 bit
        SHL  A
        SHL  A
        ST   [IO:TMP2]           ; step low
        LD   [IO:TMP1]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        TAR  R0
        LD   [IO:TMP1]
        BPL  .xp
        TRA  R0
        OR   A,#0xFC
        TAR  R0
.xp:    TRA  R0
        ST   [IO:TMP3]           ; step high
        ; y
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP1]
        TRA  R1
        SHR  A
        SHR  A
        SHR  A
        ST   [IO:TMP7]           ; y16 high
        TRA  R1
        AND  A,#7
        SWAP A
        SHL  A
        OR   A,#16
        ST   [IO:TMP8]           ; y16 low
        LD   [IO:TMP1]
        SHL  A
        SHL  A
        ST   [IO:T6]             ; ystep low
        LD   [IO:TMP1]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        TAR  R0
        LD   [IO:TMP1]
        BPL  .yp
        TRA  R0
        OR   A,#0xFC
        TAR  R0
.yp:    TRA  R0
        ST   [IO:T7]             ; ystep high
        LD   [IO:TMP6]
        TAR  R0
        LD   [IO:TMP5]
        TAR  R1
        LD   [IO:TMP8]
        TAR  R2
        LD   [IO:TMP7]
        TAR  R3
        LDI  A,#7
        ST   [IO:T8]
.st:    LD   [IO:TMP2]
        ADD  A,R0
        TAR  R0
        LD   [IO:TMP3]
        ADC  A,R1
        TAR  R1
        LD   [IO:T6]
        ADD  A,R2
        TAR  R2
        LD   [IO:T7]
        ADC  A,R3
        TAR  R3
        SWAP A
        OR   A,R1
        TAR  XL
        LDI  XH,#MAPHI
        LD   [X]
        BNE  .blk
        LD   [IO:T8]
        SUB  A,#1
        ST   [IO:T8]
        BNE  .st
        LDI  A,#1
        RET
.blk:   LDI  A,#0
        RET

; ---------------------------------------------------------------- imp movement one step toward the player
        ALIGN 256
imp_move:
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP1]           ; dx
        ABSA
        ST   [IO:TMP3]           ; |dx|
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP2]           ; dy
        ABSA
        ST   [IO:TMP4]           ; |dy|
        LD   [IO:TMP3]
        TAR  R0
        LD   [IO:TMP4]
        ADD  A,R0
        CMP  A,#14
        BCC  .stay               ; close enough
        LD   [IO:TMP3]
        TAR  R0
        LD   [IO:TMP4]
        CMP  A,R0
        BHI  .ydom               ; |dy| > |dx|
        CALLR imp_stepx
        BEQ  .done
        CALLR imp_stepy
        BRA  .done
.ydom:  CALLR imp_stepy
        BEQ  .done
        CALLR imp_stepx
.done:  LDI  A,#1
        RET
.stay:  LDI  A,#0
        RET

; imp_stepx / imp_stepy: try one step along an axis toward the player; Z = 1 when moved
        ALIGN 256
imp_stepx:
        LD   [IO:TMP1]
        BEQ  .rnd                ; already aligned: sidestep
        BPL  .p
        LD   [IO:O_X]
        SUB  A,#1
        BRA  .t
.p:     LD   [IO:O_X]
        ADD  A,#1
        BRA  .t
.rnd:   LD   [IO:FRAMEL]
        AND  A,#8
        BEQ  .rp
        LD   [IO:O_X]
        SUB  A,#1
        BRA  .t
.rp:    LD   [IO:O_X]
        ADD  A,#1
.t:     ST   [IO:FX]
        LD   [IO:O_Y]
        ST   [IO:FY]
        CALLR wfree
        BNE  .no
        LD   [IO:FX]
        ST   [IO:O_X]
        LDI  A,#0
        RET
.no:    LDI  A,#1
        RET
imp_stepy:
        LD   [IO:TMP2]
        BEQ  .rnd
        BPL  .p
        LD   [IO:O_Y]
        SUB  A,#1
        BRA  .t
.p:     LD   [IO:O_Y]
        ADD  A,#1
        BRA  .t
.rnd:   LD   [IO:FRAMEL]
        AND  A,#8
        BEQ  .rp
        LD   [IO:O_Y]
        SUB  A,#1
        BRA  .t
.rp:    LD   [IO:O_Y]
        ADD  A,#1
.t:     ST   [IO:FY]
        LD   [IO:O_X]
        ST   [IO:FX]
        CALLR wfree
        BNE  .no
        LD   [IO:FY]
        ST   [IO:O_Y]
        LDI  A,#0
        RET
.no:    LDI  A,#1
        RET

; ---------------------------------------------------------------- spawn a fireball from the imp in O_* toward the player
        ALIGN 256
spawn_fb:
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP1]           ; dx
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        TAR  R1
        TRA  R0
        SUB  A,R1
        ST   [IO:TMP2]           ; dy
        LD   [IO:TMP1]
        ABSA
        ST   [IO:TMP3]
        TAR  R0
        LD   [IO:TMP2]
        ABSA
        ST   [IO:TMP4]
        CMP  A,R0
        BCS  .mx
        TRA  R0                  ; M = max(|dx|, |dy|)
.mx:    ST   [IO:TMP5]           ; M (A = max after either branch)
        LD   [IO:TMP3]
        CALLR fbq
        ST   [IO:TMP6]           ; |vx|
        LD   [IO:TMP4]
        CALLR fbq
        ST   [IO:TMP7]           ; |vy|
        LD   [IO:TMP6]
        TAR  R0
        LD   [IO:TMP7]
        OR   A,R0
        BNE  .nz
        LDI  A,#3
        ST   [IO:TMP6]
.nz:    LD   [IO:TMP1]
        BPL  .sx
        LD   [IO:TMP6]
        TAR  R0
        LDI  A,#0
        SUB  A,R0
        ST   [IO:TMP6]
.sx:    LD   [IO:TMP2]
        BPL  .sy
        LD   [IO:TMP7]
        TAR  R0
        LDI  A,#0
        SUB  A,R0
        ST   [IO:TMP7]
.sy:    LDP  X,#THG              ; find a free record
.fr:    LD   [X]
        BEQ  .got
        LDI  A,#16
        ADDP X
        TRA  XH
        CMP  A,#hi(THG) + 1
        BNE  .fr
        TRA  XL
        CMP  A,#0x80
        BNE  .fr
        RET                      ; no free record
.got:   LDI  A,#3
        ST   [X+]
        LD   [IO:O_X]
        ST   [X+]
        LD   [IO:O_Y]
        ST   [X+]
        LDI  A,#0
        ST   [X+]                ; state
        ST   [X+]                ; timer
        LD   [IO:TMP6]
        ST   [X+]                ; vx
        LD   [IO:TMP7]
        ST   [X+]                ; vy
        LDI  A,#0
        ST   [X+]
        ST   [X+]
        LDI  A,#0xFF
        ST   [X+]
        LDI  A,#SOUND_FIRE
        ST   [IO:SND]
        RET
        ALIGN 256
; fbq: A = |component|, TMP5 = M -> A = 3, 2, 1 or 0 (component / M scaled to 0..3)
fbq:    TAR  R0
        LD   [IO:TMP5]
        SHR  A
        SHR  A
        TAR  R1                  ; M/4
        LD   [IO:TMP5]
        SUB  A,R1                ; 0.75 M
        TAR  R2
        TRA  R0
        CMP  A,R2
        BCC  .l2
        LDI  A,#3
        RET
.l2:    LD   [IO:TMP5]
        SHR  A
        TAR  R2                  ; M/2
        TRA  R0
        CMP  A,R2
        BCC  .l1
        LDI  A,#2
        RET
.l1:    LD   [IO:TMP5]
        SHR  A
        SHR  A
        SHR  A
        TAR  R2                  ; M/8
        TRA  R0
        CMP  A,R2
        BCC  .l0
        LDI  A,#1
        RET
.l0:    LDI  A,#0
        RET

; ---------------------------------------------------------------- upd_imp: Doom-style state machine
; states: 1 walk/chase, 2 attack, 3 pain, 4 dying, 5 corpse. awake flag = O_AUX bit 0, cooldown = O_VY
        ALIGN 256
upd_imp:
        LD   [IO:O_ST]
        CMP  A,#5
        BNE  .n5
        LDI  A,#7
        ST   [IO:O_FR]
        RET
.n5:    CMP  A,#4
        BNE  .n4
        LD   [IO:O_TM]
        ADD  A,#1
        ST   [IO:O_TM]
        CMP  A,#3
        BCS  .d2
        LDI  A,#5
        ST   [IO:O_FR]
        RET
.d2:    CMP  A,#6
        BCS  .d3
        LDI  A,#6
        ST   [IO:O_FR]
        RET
.d3:    LDI  A,#5
        ST   [IO:O_ST]
        LDI  A,#7
        ST   [IO:O_FR]
        RET
.n4:    CMP  A,#3
        BNE  .n3
        LDI  A,#4
        ST   [IO:O_FR]
        LD   [IO:O_TM]
        ADD  A,#1
        ST   [IO:O_TM]
        CMP  A,#3
        BCC  .pr
        LDI  A,#1
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_TM]
.pr:    RET
.n3:    CMP  A,#2
        BNE  .walk
        LD   [IO:O_TM]
        ADD  A,#1
        ST   [IO:O_TM]
        CMP  A,#4
        BCS  .a2
        LDI  A,#2
        ST   [IO:O_FR]
        RET
.a2:    LDI  A,#3
        ST   [IO:O_FR]
        LD   [IO:O_TM]
        CMP  A,#7
        BCC  .ar
        CALLR spawn_fb
        LDI  A,#1
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_TM]
        CALLP rand
        AND  A,#15
        ADD  A,#20
        ST   [IO:O_VY]           ; cooldown before the next attack
.ar:    RET
.walk:  LD   [IO:FRAMEL]
        SHR  A
        SHR  A
        AND  A,#1
        ST   [IO:O_FR]
        LDP  X,#imp_ai
        JMP  X

        ALIGN 256
imp_ai:
        LD   [IO:O_AUX]
        AND  A,#1
        BNE  .awake
        ; asleep: wake when the player is near and visible
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        SUB  A,R0
        ABSA
        CMP  A,#72
        BCS  .ret
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        SUB  A,R0
        ABSA
        CMP  A,#72
        BCS  .ret
        CALLR imp_los
        BEQ  .ret
        LDI  A,#1
        ST   [IO:O_AUX]
        LDI  A,#SOUND_SIGHT
        ST   [IO:SND]
.ret:   RET
.awake: LD   [IO:O_VY]
        BEQ  .try
        SUB  A,#1
        ST   [IO:O_VY]
        BRA  .chase
.try:   LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        SUB  A,R0
        ABSA
        CMP  A,#88
        BCS  .chase
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        SUB  A,R0
        ABSA
        CMP  A,#88
        BCS  .chase
        CALLP rand
        AND  A,#3
        BNE  .chase
        CALLR imp_los
        BEQ  .chase
        LDI  A,#2
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_TM]
        RET
.chase: CALLR imp_move
        RET

; ---------------------------------------------------------------- fireballs, explosions, items
        ALIGN 256
upd_fb:
        LD   [IO:O_TM]
        ADD  A,#1
        ST   [IO:O_TM]
        CMP  A,#60
        BCC  .mv
        LDI  A,#0
        ST   [IO:O_K]
        RET
.mv:    LD   [IO:O_HP]
        TAR  R0
        LD   [IO:O_X]
        ADD  A,R0
        ST   [IO:O_X]
        ST   [IO:FX]
        LD   [IO:O_VY]
        TAR  R0
        LD   [IO:O_Y]
        ADD  A,R0
        ST   [IO:O_Y]
        ST   [IO:FY]
        CALLR wfree
        BNE  .boom
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        SUB  A,R0
        ADD  A,#3
        CMP  A,#7
        BCS  .r
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        SUB  A,R0
        ADD  A,#3
        CMP  A,#7
        BCS  .r
        CALLP rand
        AND  A,#7
        ADD  A,#3
        CALLR hurt
.boom:  LDI  A,#4
        ST   [IO:O_K]
        LDI  A,#0
        ST   [IO:O_TM]
.r:     RET
upd_boom:
        LD   [IO:O_TM]
        ADD  A,#1
        ST   [IO:O_TM]
        CMP  A,#4
        BCC  .r
        LDI  A,#0
        ST   [IO:O_K]
.r:     RET

; upd_item: pick up when the player is within half a cell
upd_item:
        LD   [IO:PXW]
        TAR  R0
        LD   [IO:O_X]
        SUB  A,R0
        ADD  A,#4
        CMP  A,#9
        BCS  .r
        LD   [IO:PYW]
        TAR  R0
        LD   [IO:O_Y]
        SUB  A,R0
        ADD  A,#4
        CMP  A,#9
        BCS  .r
        LD   [IO:O_ST]
        CMP  A,#1
        BEQ  .stim
        BCC  .med
        CMP  A,#3
        BCC  .clip
        BEQ  .shell
        CMP  A,#5
        BEQ  .sg
        LDI  A,#1                ; key
        ST   [IO:KEYS]
        BRA  .took
.med:   LD   [IO:HP]
        CMP  A,#100
        BCS  .r
        ADD  A,#25
        BRA  .hp
.stim:  LD   [IO:HP]
        CMP  A,#100
        BCS  .r
        ADD  A,#10
.hp:    CMP  A,#100
        BCC  .hs
        LDI  A,#100
.hs:    ST   [IO:HP]
        BRA  .took
.clip:  LD   [IO:AMMO]
        CMP  A,#190
        BCS  .r
        ADD  A,#10
        ST   [IO:AMMO]
        BRA  .took
.shell: LD   [IO:SHELLS]
        CMP  A,#46
        BCS  .r
        ADD  A,#4
        ST   [IO:SHELLS]
        BRA  .took
.sg:    LDI  A,#1
        ST   [IO:HAVESG]
        ST   [IO:WEAP]
        LDI  A,#0
        ST   [IO:WEAPT]
        LD   [IO:SHELLS]
        ADD  A,#8
        ST   [IO:SHELLS]
.took:  LDI  A,#0
        ST   [IO:O_K]
        LD   [IO:PICKED]
        ADD  A,#1
        ST   [IO:PICKED]
        LDI  A,#SOUND_PICKUP
        ST   [IO:SND]
.r:     RET

; ---------------------------------------------------------------- doors: opening animation (map cell 4/5 -> 6 -> 7 -> 0)
        ALIGN 256
upd_doors:
        LDI  A,#0
        ST   [IO:T3]
.dl:    LD   [IO:T3]
        SHL  A
        ADD  A,#lo(DOORS)
        TAR  YL
        LDI  YH,#hi(DOORS)
        LD   [Y+]                ; cell (0 = free slot)
        BEQ  .nx
        TAR  R0
        LD   [Y]
        ADD  A,#1
        ST   [Y]                 ; timer + 1
        CMP  A,#4
        BNE  .t8
        LDI  R2,#7               ; half open
        BRA  .setc
.t8:    CMP  A,#8
        BNE  .nx
        LDI  R2,#0               ; fully open: the cell becomes floor, slot is freed
        LDI  A,#0
        ST   [Y]
        TRA  YL
        SUB  A,#1
        TAR  YL
        LDI  A,#0
        ST   [Y]
.setc:  LDI  XH,#MAPHI
        TRA  R0
        TAR  XL
        TRA  R2
        ST   [X]
.nx:    LD   [IO:T3]
        ADD  A,#1
        ST   [IO:T3]
        CMP  A,#4
        BNE  .dl
        RET

; ---------------------------------------------------------------- things_update
        ALIGN 256
things_update:
        CALLR firstrec
.th:    CALLR objload
        LD   [IO:O_K]
        BEQ  .skip
        CMP  A,#1
        BNE  .k2
        CALLR upd_imp
        BRA  .sv
.k2:    CMP  A,#2
        BNE  .k3
        CALLR upd_item
        BRA  .sv
.k3:    CMP  A,#3
        BNE  .k4
        CALLR upd_fb
        BRA  .sv
.k4:    CALLR upd_boom
.sv:    CALLR objsave
.skip:  CALLR nextrec
        BNE  .th
        CALLR upd_doors
        RET
