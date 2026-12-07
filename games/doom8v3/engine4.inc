; ---------------------------------------------------------------- logic: input, turning, moving, use, weapons
        ALIGN 256
logic:
        CALLR readjoy            ; both joystick panels -> INP bits (DL-029)
        ST   [IO:INP]
        LD   [IO:STATE]
        BEQ  .play
        LDI  A,#0
        ST   [IO:INP]
.play:  LDI  A,#0
        ST   [IO:MOVED]
        LD   [IO:WEAPT]          ; weapon animation: pistol 1..3, shotgun 1..6
        BEQ  .nowt
        LD   [IO:WEAP]
        TAR  R1
        SHL  A
        ADD  A,R1
        ADD  A,#4
        TAR  R1
        LD   [IO:WEAPT]
        ADD  A,#1
        ST   [IO:WEAPT]
        CMP  A,R1
        BNE  .nowt
        LDI  A,#0
        ST   [IO:WEAPT]
.nowt:  LD   [IO:INP]
        AND  A,#0x20
        BNE  .strafe
        LD   [IO:INP]
        AND  A,#4
        BEQ  .nl
        LD   [IO:ANG]
        SUB  A,#1
        AND  A,#63
        ST   [IO:ANG]
.nl:    LD   [IO:INP]
        AND  A,#8
        BEQ  .fb
        LD   [IO:ANG]
        ADD  A,#1
        AND  A,#63
        ST   [IO:ANG]
        BRA  .fb
.strafe:
        LD   [IO:INP]
        AND  A,#12
        BNE  .sm
        LD   [IO:INPP]           ; use: on the rising edge only
        AND  A,#0x20
        BNE  .fb
        CALLR douse
        BRA  .fb
.sm:    LD   [IO:INP]
        AND  A,#4
        BEQ  .sl
        LD   [IO:ANG]
        SUB  A,#16
        CALLR trymove
.sl:    LD   [IO:INP]
        AND  A,#8
        BEQ  .fb
        LD   [IO:ANG]
        ADD  A,#16
        CALLR trymove
.fb:    LDI  A,#0
        ST   [IO:BUMPC]
        LD   [IO:INP]
        AND  A,#1
        BEQ  .nbp
        LD   [IO:ANG]
        CALLR trymove
        LD   [IO:BUMPC]
        BEQ  .nbp
        CALLR bump               ; walked into a door or the exit switch
.nbp:   LD   [IO:BUMPC]
        ST   [IO:BUMPP]
.nf:    LD   [IO:INP]
        AND  A,#2
        BEQ  .nb
        LD   [IO:ANG]
        ADD  A,#32
        CALLR trymove
.nb:    LD   [IO:INP]            ; weapon switch (rising edge)
        AND  A,#0x40
        BEQ  .nsw
        LD   [IO:INPP]
        AND  A,#0x40
        BNE  .nsw
        LD   [IO:HAVESG]
        BEQ  .nsw
        LD   [IO:WEAPT]
        BNE  .nsw
        LD   [IO:WEAP]
        XOR  A,#1
        ST   [IO:WEAP]
.nsw:   LD   [IO:INP]
        AND  A,#0x10
        BEQ  .nfire
        LD   [IO:WEAPT]
        BNE  .nfire
        CALLR doshoot
.nfire: LD   [IO:MOVED]
        BEQ  .nob
        LD   [IO:BOB]
        XOR  A,#1
        ST   [IO:BOB]
        BRA  .tm
.nob:   LDI  A,#0
        ST   [IO:BOB]
.tm:    LD   [IO:FACET]
        BEQ  .t1
        SUB  A,#1
        ST   [IO:FACET]
.t1:    LD   [IO:GRINT]
        BEQ  .t2
        SUB  A,#1
        ST   [IO:GRINT]
.t2:    LD   [IO:INP]
        ST   [IO:INPP]
        RET

; ---------------------------------------------------------------- doshoot: pistol (1 pellet) or shotgun (7 pellets)
        ALIGN 256
doshoot:
        LD   [IO:WEAP]
        BNE  .sg
        LD   [IO:AMMO]
        BEQ  .r
        SUB  A,#1
        ST   [IO:AMMO]
        LDI  A,#1
        ST   [IO:WEAPT]
        ST   [IO:PBASE]
        LDI  A,#SOUND_PISTOL
        ST   [IO:SND]
        LDI  A,#VIEWW / 2        ; pistol: the column right of the centre line
        CALLR pellet
.r:     RET
.sg:    LD   [IO:SHELLS]
        BEQ  .r
        SUB  A,#1
        ST   [IO:SHELLS]
        LDI  A,#1
        ST   [IO:WEAPT]
        LDI  A,#2
        ST   [IO:PBASE]
        LDI  A,#SOUND_SHOTGUN
        ST   [IO:SND]
        LDI  A,#VIEWW / 2 - 3    ; shotgun: 7 pellets, columns 17-23
        ST   [IO:NPEL]
.pl:    LD   [IO:NPEL]
        CALLR pellet
        LD   [IO:NPEL]
        ADD  A,#1
        ST   [IO:NPEL]
        CMP  A,#VIEWW / 2 + 4
        BNE  .pl
        RET

; pellet: A = screen column. Damages the imp drawn there (id buffer of the last frame)
pellet: ADD  A,#lo(IDB)
        TAR  XL
        LDI  XH,#hi(IDB)
        LD   [X]
        CMP  A,#0xFF
        BEQ  .ret
        CALLR setrec
        CALLR objload
        LD   [IO:O_K]
        CMP  A,#1
        BNE  .ret
        LD   [IO:O_ST]
        SUB  A,#1
        CMP  A,#3
        BCS  .ret                ; only walking / attacking / pain states are alive
        CALLP rand
        AND  A,#3
        CMP  A,#3
        BNE  .dm
        LDI  A,#1
.dm:    TAR  R0
        LD   [IO:PBASE]
        ADD  A,R0
        TAR  R0                  ; damage
        LD   [IO:O_HP]
        SUB  A,R0
        BEQ  .kill
        BCC  .kill
        ST   [IO:O_HP]
        LDI  A,#3
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_TM]
        LDI  A,#1
        ST   [IO:O_AUX]
        BRA  .save
.kill:  LDI  A,#0
        ST   [IO:O_HP]
        LDI  A,#4
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_TM]
        LD   [IO:KILLS]
        ADD  A,#1
        ST   [IO:KILLS]
        LDI  A,#12
        ST   [IO:GRINT]
        LDI  A,#SOUND_DEATH
        ST   [IO:SND]
.save:  CALLR objsave
.ret:   RET

; ---------------------------------------------------------------- douse: switch / door 0.75 cell ahead
        ALIGN 256
; bump: this frame's forward move was blocked by map cell BUMPC: used as with the use button (a door opens, the exit
; switch ends the level), so panel 1 alone finishes a map (DL-029 owner review 2026-12-07). A locked door without
; the key sounds once per contact (BUMPP = last frame's cell), not every frame. Clobbers A, X, R0-R3.
bump:   LD   [IO:BUMPC]
        ST   [IO:T3]
        TAR  XL
        LDI  XH,#MAPHI
        LD   [X]
        CMP  A,#5
        BNE  useact
        LD   [IO:KEYS]
        BNE  useact
        LD   R0,[IO:BUMPP]
        LD   [IO:BUMPC]
        CMP  A,R0
        BNE  useact
        RET
douse:
        LD   [IO:ANG]
        ADD  A,#lo(COST)
        TAR  XL
        LDI  XH,#hi(COST)
        LD   [X]
        ST   [IO:T1]
        LD   [IO:ANG]
        ADD  A,#lo(SINT)
        TAR  XL
        LD   [X]
        ST   [IO:T2]
        LD   R0,[IO:PXL]
        LD   R1,[IO:PXH]
        LDI  R2,#3
.lx:    LD   [IO:T1]
        ADD  A,R0
        TAR  R0
        LD   [IO:T1]
        BMI  .nx
        TRA  R1
        ADC  A,#0
        BRA  .dx
.nx:    TRA  R1
        ADC  A,#0xFF
.dx:    TAR  R1
        DECR R2
        BNE  .lx
        LD   R0,[IO:PYL]
        LD   R3,[IO:PYH]
        LDI  R2,#3
.ly:    LD   [IO:T2]
        ADD  A,R0
        TAR  R0
        LD   [IO:T2]
        BMI  .ny
        TRA  R3
        ADC  A,#0
        BRA  .dy
.ny:    TRA  R3
        ADC  A,#0xFF
.dy:    TAR  R3
        DECR R2
        BNE  .ly
        TRA  R3
        SWAP A
        OR   A,R1
        ST   [IO:T3]             ; map index of the probed cell
        TAR  XL
        LDI  XH,#MAPHI
useact: LD   [X]                 ; X = T3 = the cell: exit switch, door, locked door (douse, bump)
        CMP  A,#3
        BNE  .n3
        LDI  A,#1                ; exit switch
        ST   [IO:STATE]
        RET
.n3:    CMP  A,#4
        BEQ  .open
        CMP  A,#5
        BNE  .no
        LD   [IO:KEYS]
        BNE  .open
        LDI  A,#SOUND_DENY       ; locked: needs the blue key
        ST   [IO:SND]
.no:    RET
.open:  LDP  Y,#DOORS
        LDI  R0,#4
.fs:    LD   [Y]
        BEQ  .free
        INC  Y
        INC  Y
        DECR R0
        BNE  .fs
        RET
.free:  LD   [IO:T3]
        ST   [Y+]
        LDI  A,#1
        ST   [Y]
        LD   XL,[IO:T3]
        LDI  A,#6
        ST   [X]                 ; door starts to open
        LDI  A,#SOUND_DOOR
        ST   [IO:SND]
        RET

; ---------------------------------------------------------------- drawgun: first-person weapon with recoil / pump / bob
        ALIGN 256
drawgun:
        LD   [IO:WEAP]
        SHL  A
        SHL  A
        SHL  A
        TAR  R0
        LD   [IO:WEAPT]
        ADD  A,R0
        TAR  R0
        ADD  A,#lo(GSEL)
        TAR  XL
        LDI  XH,#hi(GSEL)
        LD   [X]
        ST   [IO:T1]
        TRA  R0
        ADD  A,#lo(GYS)
        TAR  XL
        LD   [X]
        ST   [IO:T2]
        LD   [IO:T1]
        SHL  A
        ADD  A,#lo(GUNT)
        TAR  XL
        LDI  A,#hi(GUNT)
        ADC  A,#0
        TAR  XH
        LD   YL,[X+]
        LD   YH,[X]
        LD   [Y+]
        ST   [IO:SPW]
        LD   [Y+]
        ST   [IO:SPH]
        LD   R0,[Y+]
        LD   [IO:BOB]
        ADD  A,#VIEWW / 2
        SUB  A,R0
        ST   [IO:SPXL]
        LD   R0,[IO:SPH]
        LDI  A,#16
        SUB  A,R0
        TAR  R0
        LD   [IO:T2]
        ADD  A,R0
        ST   [IO:SPYT]
        LDI  A,#0
        ST   [IO:SPZ]
        LDI  A,#0xFF
        ST   [IO:CURID]
        LDP  X,#drawspr
        CALL X
        RET
        ALIGN 16
GSEL:   DB 0,1,2,2,0,0,0,0, 3,4,3,5,5,5,3,0
GYS:    DB 0,0,1,1,0,0,0,0, 0,0,1,1,2,1,0,0
LOOKT:  DB 1,0,1,2
