; ---------------------------------------------------------------- hud: Doom-style status bar into the frame buffer (rows 16-18)
        ALIGN 256
hud:
        LD   [IO:HP]
        BNE  .a
        LDI  A,#11               ; dead face
        BRA  .fc
.a:     LD   [IO:FACET]
        BEQ  .b
        LDI  A,#9                ; ouch
        BRA  .fc
.b:     LD   [IO:GRINT]
        BEQ  .c
        LDI  A,#10               ; evil grin after a kill
        BRA  .fc
.c:     LD   [IO:FRAMEL]
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        AND  A,#3
        ADD  A,#lo(LOOKT)
        TAR  XL
        LDI  XH,#hi(LOOKT)
        LD   [X]
        TAR  R1                  ; looking left / centre / right
        LD   [IO:HP]
        CMP  A,#67
        BCS  .b0
        CMP  A,#34
        BCS  .b1
        LDI  A,#6                ; bloody
        BRA  .bb
.b1:    LDI  A,#3
        BRA  .bb
.b0:    LDI  A,#0
.bb:    ADD  A,R1
.fc:    ST   [IO:HUDF]
        LD   [IO:WEAP]
        BEQ  .pa
        LD   [IO:SHELLS]
        BRA  .ca
.pa:    LD   [IO:AMMO]
.ca:    ST   [IO:TMP6]
        LD   [IO:HP]
        TAR  R0
        LD   [IO:HUDK0]
        CMP  A,R0
        BNE  .redraw
        LD   [IO:TMP6]
        TAR  R0
        LD   [IO:HUDK1]
        CMP  A,R0
        BNE  .redraw
        LD   [IO:WEAP]
        TAR  R0
        LD   [IO:HUDK2]
        CMP  A,R0
        BNE  .redraw
        LD   [IO:HAVESG]
        TAR  R0
        LD   [IO:HUDK3]
        CMP  A,R0
        BNE  .redraw
        LD   [IO:KEYS]
        TAR  R0
        LD   [IO:HUDK4]
        CMP  A,R0
        BNE  .redraw
        LD   [IO:HUDF]
        TAR  R0
        LD   [IO:HUDK5]
        CMP  A,R0
        BNE  .redraw
        RET
.redraw:
        LD   [IO:HP]
        ST   [IO:HUDK0]
        LD   [IO:TMP6]
        ST   [IO:HUDK1]
        LD   [IO:WEAP]
        ST   [IO:HUDK2]
        LD   [IO:HAVESG]
        ST   [IO:HUDK3]
        LD   [IO:KEYS]
        ST   [IO:HUDK4]
        LD   [IO:HUDF]
        ST   [IO:HUDK5]
        LDP  X,#hud_draw
        JMP  X

        ALIGN 256
hud_draw:
        LDP  X,#FB + 16 * 64
        LDI  R0,#64
.l1:    LDI  A,#G_TOP
        ST   [X+]
        DECR R0
        BNE  .l1
        LDI  R0,#128
.l2:    LDI  A,#G_BG
        ST   [X+]
        DECR R0
        BNE  .l2
        LDP  X,#FB + 17 * 64 + 1
        LDI  A,#G_AMMOICON
        ST   [X]
        LDP  X,#FB + 17 * 64 + 8
        LDI  A,#G_HEART
        ST   [X]
        LDP  X,#FB + 17 * 64 + 16
        LD   [IO:WEAP]
        BNE  .g1
        LDI  A,#G_GUN1_ON
        BRA  .g1w
.g1:    LDI  A,#G_GUN1
.g1w:   ST   [X+]
        LD   [IO:HAVESG]
        BEQ  .nosg
        LD   [IO:WEAP]
        BEQ  .g2
        LDI  A,#G_GUN2_ON
        BRA  .g2w
.g2:    LDI  A,#G_GUN2
        BRA  .g2w
.nosg:  LDI  A,#G_DASH
.g2w:   ST   [X]
        LD   [IO:KEYS]
        BEQ  .nok
        LDI  A,#G_KEYBLUE
        BRA  .kw
.nok:   LDI  A,#G_KEYSLOT
.kw:    LDP  X,#FB + 17 * 64 + 38
        ST   [X]
        LD   [IO:HUDF]           ; face: 2 x 2 glyphs
        SHL  A
        SHL  A
        ADD  A,#lo(FACEG)
        TAR  XL
        LDI  A,#hi(FACEG)
        ADC  A,#0
        TAR  XH
        LD   [X+]
        ST   [IO:T1]
        LD   [X+]
        ST   [IO:T2]
        LD   [X+]
        ST   [IO:T3]
        LD   [X]
        ST   [IO:T4]
        LDP  X,#FB + 17 * 64 + 30
        LD   [IO:T1]
        ST   [X+]
        LD   [IO:T2]
        ST   [X]
        LDP  X,#FB + 18 * 64 + 30
        LD   [IO:T3]
        ST   [X+]
        LD   [IO:T4]
        ST   [X]
        LDP  X,#FB + 17 * 64 + 12
        LDI  A,#G_PCT_T
        ST   [X]
        LDP  X,#FB + 18 * 64 + 12
        LDI  A,#G_PCT_B
        ST   [X]
        LDP  Y,#FB + 17 * 64 + 2
        LD   [IO:TMP6]
        CALLR hud3
        LDP  Y,#FB + 17 * 64 + 9
        LD   [IO:HP]
        CALLR hud3
        RET

; hud3: A = value (0..255), Y = top-left cell of a 3-digit big number (2 rows); leading zeros blank
hud3:   TAR  R1
        LDI  R0,#0
.h:     TRA  R1
        CMP  A,#100
        BCC  .hd
        SUB  A,#100
        TAR  R1
        INCR R0
        BRA  .h
.hd:    TRA  R0
        ST   [IO:T3]
        LDI  R0,#0
.t:     TRA  R1
        CMP  A,#10
        BCC  .td
        SUB  A,#10
        TAR  R1
        INCR R0
        BRA  .t
.td:    TRA  R0
        ST   [IO:T4]
        TRA  R1
        ST   [IO:T5]
        LD   [IO:T3]
        BNE  .h1
        LDI  A,#0xFF
.h1:    CALLR put_digit
        LD   [IO:T3]
        BNE  .t1
        LD   [IO:T4]
        BNE  .t1
        LDI  A,#0xFF
        BRA  .t2
.t1:    LD   [IO:T4]
.t2:    CALLR put_digit
        LD   [IO:T5]
        CALLR put_digit
        RET
; put_digit: A = digit 0..9 or 0xFF (blank) -> top at [Y], bottom at [Y + 64]; Y + 1
put_digit:
        CMP  A,#0xFF
        BNE  .d
        LDI  R1,#G_BG
        LDI  R2,#G_BG
        BRA  .w
.d:     TAR  R0
        ADD  A,#lo(DIGT)
        TAR  XL
        LDI  XH,#hi(DIGT)
        LD   [X]
        TAR  R1
        TRA  R0
        ADD  A,#lo(DIGB)
        TAR  XL
        LD   [X]
        TAR  R2
.w:     TRA  R1
        ST   [Y]
        TRA  YL
        ADD  A,#64
        TAR  XL
        TRA  YH
        ADC  A,#0
        TAR  XH
        TRA  R2
        ST   [X]
        INC  Y
        RET

; ---------------------------------------------------------------- text screens
        ALIGN 256
clrscr:
        LDI  R1,#0
.row:   LDI  R0,#0
        CALLP gotoxy
        LDI  R2,#64
.c:     LDI  A,#0
        CALLP putc
        DECR R2
        BNE  .c
        INCR R1
        CMP  A,#19
        BNE  .row
        RET
puts255:
.n:     LD   [Y+]
        CMP  A,#255
        BEQ  .d
        CALLP putc
        BRA  .n
.d:     RET
; putnum3: A = 0..255 as up to 3 digits, right aligned in 3 cells (text set digits)
putnum3:
        TAR  R1
        LDI  R0,#0
.h:     TRA  R1
        CMP  A,#100
        BCC  .hd
        SUB  A,#100
        TAR  R1
        INCR R0
        BRA  .h
.hd:    TRA  R0
        ST   [IO:T3]
        LDI  R0,#0
.t:     TRA  R1
        CMP  A,#10
        BCC  .td
        SUB  A,#10
        TAR  R1
        INCR R0
        BRA  .t
.td:    TRA  R0
        ST   [IO:T4]
        TRA  R1
        ST   [IO:T5]
        LD   [IO:T3]
        BEQ  .bl
        CALLR putdig
        BRA  .tt
.bl:    LDI  A,#0
        CALLP putc
.tt:    LD   [IO:T3]
        BNE  .tw
        LD   [IO:T4]
        BEQ  .bl2
.tw:    LD   [IO:T4]
        CALLR putdig
        BRA  .oo
.bl2:   LDI  A,#0
        CALLP putc
.oo:    LD   [IO:T5]
        CALLR putdig
        RET
; putdig: A = digit -> text glyph
putdig: ADD  A,#lo(TG_DIGITS)
        TAR  XL
        LDI  XH,#hi(TG_DIGITS)
        LD   [X]
        CALLP putc
        RET
; put2: A = 0..99 as two digits with a leading zero
put2:   TAR  R1
        LDI  R0,#0
.t:     TRA  R1
        CMP  A,#10
        BCC  .td
        SUB  A,#10
        TAR  R1
        INCR R0
        BRA  .t
.td:    TRA  R0
        CALLR putdig
        TRA  R1
        CALLR putdig
        RET

        ALIGN 256
; pct: TMP1 = n, TMP2 = total -> A = n * 100 / total (100 when total = 0)
pct:    LD   [IO:TMP2]
        BNE  .go
        LDI  A,#100
        RET
.go:    TAR  R2
        LD   [IO:TMP1]
        TAR  R3
        LDI  R0,#0
        LDI  A,#0
        ST   [IO:TMP3]
        LDI  R1,#100
.l:     TRA  R0
        ADD  A,R3
        TAR  R0
        CMP  A,R2
        BCC  .nx
        SUB  A,R2
        TAR  R0
        LD   [IO:TMP3]
        ADD  A,#1
        ST   [IO:TMP3]
.nx:    DECR R1
        BNE  .l
        LD   [IO:TMP3]
        RET
; waitkey: a few frames, then fire / use or a timeout
waitkey:
        LDI  R0,#0
.w:     LD   [IO:JOY]
        ST   [IO:T1]
        INCR R0
        CMP  A,#80
        BCS  .d
        CMP  A,#12
        BCC  .w
        LD   [IO:T1]
        AND  A,#0x30
        BEQ  .w
.d:     RET

        ALIGN 256
intermission:
        CALLR clrscr
        LDP  Y,#FONT_AT
        LDI  R0,#0
        LDI  R1,#A_GLYPHS
        CALLR upload_font
        LDI  A,#3
        ST   [IO:FONTSET]
        LDI  R0,#28
        LDI  R1,#3
        CALLP gotoxy
        LD   [IO:LEVEL]
        CMP  A,#1
        BNE  .m2
        LDP  Y,#s_e1m1
        BRA  .m3
.m2:    LDP  Y,#s_e1m2
.m3:    CALLR puts255
        LDI  R0,#24
        LDI  R1,#5
        CALLP gotoxy
        LDP  Y,#s_finished
        CALLR puts255
        LDI  R0,#20
        LDI  R1,#8
        CALLP gotoxy
        LDP  Y,#s_kills
        CALLR puts255
        LDI  R0,#34
        LDI  R1,#8
        CALLP gotoxy
        LD   [IO:KILLS]
        ST   [IO:TMP1]
        LD   [IO:TKILLS]
        ST   [IO:TMP2]
        CALLR pct
        CALLR putnum3
        LDP  Y,#s_pct
        CALLR puts255
        LDI  R0,#20
        LDI  R1,#10
        CALLP gotoxy
        LDP  Y,#s_items
        CALLR puts255
        LDI  R0,#34
        LDI  R1,#10
        CALLP gotoxy
        LD   [IO:PICKED]
        ST   [IO:TMP1]
        LD   [IO:TITEMS]
        ST   [IO:TMP2]
        CALLR pct
        CALLR putnum3
        LDP  Y,#s_pct
        CALLR puts255
        LDI  R0,#20
        LDI  R1,#12
        CALLP gotoxy
        LDP  Y,#s_time
        CALLR puts255
        LDP  X,#intermission2
        JMP  X

        ALIGN 256
intermission2:
        ; seconds = frames / 10 (ASSUMED 10 frames per second)
        LD   [IO:FRAMEL]
        TAR  R0
        LD   [IO:FRAMEH]
        TAR  R1
        LDI  A,#0
        ST   [IO:TMP5]
.ds:    TRA  R1
        BNE  .sub
        TRA  R0
        CMP  A,#10
        BCC  .dd
.sub:   TRA  R0
        SUB  A,#10
        TAR  R0
        TRA  R1
        SBC  A,#0
        TAR  R1
        LD   [IO:TMP5]
        ADD  A,#1
        ST   [IO:TMP5]
        BRA  .ds
.dd:    LDI  R2,#0               ; minutes
.mm:    LD   [IO:TMP5]
        CMP  A,#60
        BCC  .md
        SUB  A,#60
        ST   [IO:TMP5]
        INCR R2
        BRA  .mm
.md:    ST   [IO:TMP6]
        TRA  R2
        ST   [IO:TMP7]
        LDI  R0,#34
        LDI  R1,#12
        CALLP gotoxy
        LD   [IO:TMP7]
        CALLR put2
        LDP  Y,#s_colon
        CALLR puts255
        LD   [IO:TMP6]
        CALLR put2
        LDI  R0,#22
        LDI  R1,#15
        CALLP gotoxy
        LD   [IO:LEVEL]
        CMP  A,#2
        BCC  .nx
        LDP  Y,#s_end
        BRA  .pp
.nx:    LDP  Y,#s_next
.pp:    CALLR puts255
        CALLR waitkey
        RET

deathscreen:
        CALLR clrscr
        LDP  Y,#FONT_AT
        LDI  R0,#0
        LDI  R1,#A_GLYPHS
        CALLR upload_font
        LDI  A,#3
        ST   [IO:FONTSET]
        LDI  R0,#28
        LDI  R1,#8
        CALLP gotoxy
        LDP  Y,#s_died
        CALLR puts255
        CALLR waitkey
        RET
