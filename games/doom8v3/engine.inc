; ---------------------------------------------------------------- frame
        ALIGN 256
frame:
        CALLR logic
        CALLR calcpw
        CALLR things_update
        LDP  X,#IDB
        LDI  R0,#32
.ci:    LDI  A,#0xFF
        ST   [X+]
        ST   [X+]
        DECR R0
        BNE  .ci
        CALLR render
        CALLR fill
        CALLR project
        CALLR drawthings
        CALLR drawgun
        CALLR hud
        CALLR blit
        LD   [IO:SND]             ; sound event of this frame (0 = none)
        BEQ  .snd                 ; none: A = 0 switches the tone off
        ST   [IO:TONE]
        LDI  A,#SOUND_ON
.snd:   ST   [IO:SOUND]           ; tone on only in a frame with a sound event (DL-032)
        LDI  A,#0
        ST   [IO:SND]
        LD   [IO:FRAMEL]
        ADD  A,#1
        ST   [IO:FRAMEL]
        LD   [IO:FRAMEH]
        ADC  A,#0
        ST   [IO:FRAMEH]
        RET

; ---------------------------------------------------------------- upload_font
; Y = source bytes, R0 = first glyph number, R1 = number of glyphs. Font page 0: VADDR = 0x8000 + glyph x 8 + line,
; set once; VADDR auto-increments after each VDATA write (DL-013). Clobbers A, R0-R3.
        ALIGN 256
upload_font:
        TRA  R0
        SHL  A
        SHL  A
        SHL  A
        TAR  R2                  ; (glyph x 8) low byte
        TRA  R0
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        SHR  A
        OR   A,#0x80
        TAR  R3                  ; 0x80 | glyph >> 5
        WAITB
        TRA  R2
        ST   [IO:VADDR_L]
        WAITB
        TRA  R3
        ST   [IO:VADDR_H]
.g:     LDI  R2,#8
.r:     LD   R3,[Y+]
        WAITB
        TRA  R3
        ST   [IO:VDATA]
        DECR R2
        BNE  .r
        DECR R1
        BNE  .g
        RET

; ---------------------------------------------------------------- vinit: video card after RESET (DL-013, DL-022)
; Display off; ROWOFF = 27, COLOFF = FONTPAGE = PALBANK = 0; palette bank 0 = PALETTE; characters 0x0000-0x07FF = 0
; (blank glyph); attributes 0x0800-0x0FFF = ATTR_VIEW, rows 16-18 from ATTR_HUD. The display is switched on by main
; once the fonts are loaded. Clobbers A, X, Y, R0-R3.
vinit:
        WAITB
        LDI  A,#0
        ST   [IO:VCTRL]
        LDI  R0,#0x00
        LDI  R1,#0x10
        CALLR vsetaddr
        LDP  Y,#VREGS
        LDI  R1,#4
        CALLR vcopy
        LDI  R0,#0x00
        LDI  R1,#0x20
        CALLR vsetaddr
        LDP  Y,#PALETTE
        LDI  R1,#16
        CALLR vcopy
        LDI  R0,#0x00
        LDI  R1,#0x00
        CALLR vsetaddr
        LDI  A,#0
        LDI  R1,#8               ; 0x0000-0x07FF
        CALLR vfill
        LDI  A,#ATTR_VIEW
        LDI  R1,#8               ; 0x0800-0x0FFF (VADDR continues)
        CALLR vfill
        LDI  R0,#0x00
        LDI  R1,#0x0C            ; 0x0800 + 16 x 64
        CALLR vsetaddr
        LDP  Y,#ATTR_HUD
        LDI  R1,#192
        CALLR vcopy
        RET
; vsetaddr: VADDR = R1:R0. Clobbers A.
vsetaddr:
        WAITB
        TRA  R0
        ST   [IO:VADDR_L]
        WAITB
        TRA  R1
        ST   [IO:VADDR_H]
        RET
; vcopy: R1 bytes (1-255) from Y to VDATA. Clobbers A, R1, R3; Y advances.
vcopy:  LD   R3,[Y+]
        WAITB
        TRA  R3
        ST   [IO:VDATA]
        DECR R1
        BNE  vcopy
        RET
; vfill: A = byte, written R1 x 256 times to VDATA. Clobbers A, R0-R2.
vfill:  TAR  R2
        LDI  R0,#0
.l:     WAITB
        TRA  R2
        ST   [IO:VDATA]
        DECR R0
        BNE  .l
        DECR R1
        BNE  .l
        RET

; ---------------------------------------------------------------- loadlevel
; LEVEL (1,2) -> map, things, start position, wall font, counters. Clears the screen cache.
        ALIGN 256
loadlevel:
        LD   [IO:LEVEL]
        SUB  A,#1
        SWAP A
        ADD  A,#lo(LEVTAB)
        TAR  YL
        LDI  YH,#hi(LEVTAB)
        LD   [Y+]
        ST   [IO:T3]             ; map ptr
        LD   [Y+]
        ST   [IO:T4]
        LD   [Y+]
        ST   [IO:T5]             ; things ptr
        LD   [Y+]
        ST   [IO:T6]
        LD   [Y+]
        ST   [IO:T7]             ; font ptr
        LD   [Y+]
        ST   [IO:T8]
        LD   [Y+]
        ST   [IO:T1]             ; thing count
        LD   [Y+]
        ST   [IO:PXH]
        LD   [Y+]
        ST   [IO:PYH]
        LD   [Y+]
        ST   [IO:ANG]
        LD   [Y+]
        ST   [IO:GTABHI]
        LD   [Y+]
        ST   [IO:TKILLS]
        LD   [Y+]
        ST   [IO:TITEMS]
        LDI  A,#128
        ST   [IO:PXL]
        ST   [IO:PYL]
        LDI  A,#0
        ST   [IO:KILLS]
        ST   [IO:PICKED]
        ST   [IO:FRAMEL]
        ST   [IO:FRAMEH]
        ST   [IO:WEAPT]
        ST   [IO:FACET]
        ST   [IO:GRINT]
        ST   [IO:BOB]
        ST   [IO:STATE]
        ST   [IO:KEYS]
        ST   [IO:DTIME]
        LDI  A,#0xFF
        ST   [IO:HUDK0]
        ST   [IO:INPP]           ; every button counts as held: one held across the level start is not a new press
        LD   [IO:LEVEL]
        ST   [IO:FONTSET]
        ; copy the map to RAM
        LD   YL,[IO:T3]
        LD   YH,[IO:T4]
        LDP  X,#MAPR
        LDI  R1,#0
.cm:    LD   [Y+]
        ST   [X+]
        DECR R1
        BNE  .cm
        LDP  X,#loadlevel2
        JMP  X
        ALIGN 256
loadlevel2:
        ; clear things
        LDP  X,#THG
        LDI  R0,#192
.ct:    LDI  A,#0
        ST   [X+]
        ST   [X+]
        DECR R0
        BNE  .ct
        ; place things: (kind, x, y, subtype) -> record
        LD   YL,[IO:T5]
        LD   YH,[IO:T6]
        LDP  X,#THG
.pt:    LD   [IO:T1]
        BEQ  .ptd
        SUB  A,#1
        ST   [IO:T1]
        LD   [Y+]
        ST   [IO:T2]             ; kind
        ST   [X+]                ; 0 kind
        LD   [Y+]
        ST   [X+]                ; 1 x
        LD   [Y+]
        ST   [X+]                ; 2 y
        LD   [Y+]
        ST   [X+]                ; 3 subtype
        LDI  A,#0
        ST   [X+]                ; 4 timer
        LD   [IO:T2]
        CMP  A,#1
        BEQ  .imp
        LDI  A,#0
        BRA  .nohp
.imp:   LDI  A,#12               ; imp hit points (Doom: 60)
.nohp:  ST   [X+]                ; 5 hp
        LDI  A,#0
        ST   [X+]                ; 6
        ST   [X+]                ; 7 aux (cooldown / awake)
        ST   [X+]                ; 8 depth
        LDI  A,#0xFF
        ST   [X+]                ; 9 screen x (0xFF = not visible)
        LDI  A,#0
        ST   [X+]                ; 10..15
        ST   [X+]
        ST   [X+]
        ST   [X+]
        ST   [X+]
        ST   [X+]
        BRA  .pt
.ptd:
        ; door list, id buffer
        LDP  X,#DOORS
        LDI  R0,#8
.cd:    LDI  A,#0
        ST   [X+]
        DECR R0
        BNE  .cd
        ; screen cache: shadow = 0xFF so every cell is rewritten (clears the card's VRAM)
        LDP  X,#SHADOW
        LDI  R0,#0
        LDI  R1,#5
.cs:    LDI  A,#0xFF
        ST   [X+]
        DECR R0
        BNE  .cs
        DECR R1
        BNE  .cs
        ; wall font of this level (glyphs 0..48)
        LD   YL,[IO:T7]
        LD   YH,[IO:T8]
        LDI  R0,#0
        LDI  R1,#A_GLYPHS
        CALLR upload_font
        RET

; ---------------------------------------------------------------- trymove: A = direction angle, step 64/256 cell, wall sliding
        ALIGN 256
trymove:
        AND  A,#63
        TAR  R0
        LDI  XH,#hi(COST)
        ADD  A,#lo(COST)
        TAR  XL
        LD   [X]
        ST   [IO:T1]             ; mvx (signed, 1/256 cell)
        TRA  R0
        ADD  A,#lo(SINT)
        TAR  XL
        LD   [X]
        ST   [IO:T2]             ; mvy
        ; ---- x axis
        LD   R0,[IO:T1]
        LD   [IO:PXL]
        ADD  A,R0
        TAR  R1                  ; new low byte
        LD   [IO:PXH]
        ADC  A,#0
        TAR  R2
        LD   [IO:T1]
        BPL  .xp
        TRA  R2
        SUB  A,#1
        TAR  R2                  ; sign extension of a negative step
        TRA  R1
        SUB  A,#48               ; probe 0.19 cell ahead
        TRA  R2
        SBC  A,#0
        BRA  .xt
.xp:    TRA  R1
        ADD  A,#48
        TRA  R2
        ADC  A,#0
.xt:    TAR  R3
        LD   [IO:PYH]
        SWAP A
        OR   A,R3
        TAR  XL
        LDI  XH,#MAPHI
        LD   [X]
        BEQ  .xm
        TRA  XL                  ; blocked: remember the cell (bump, walk-into use)
        ST   [IO:BUMPC]
        BRA  .xb
.xm:    TRA  R1
        ST   [IO:PXL]
        TRA  R2
        ST   [IO:PXH]
        LDI  A,#1
        ST   [IO:MOVED]
.xb:    ; ---- y axis
        LD   R0,[IO:T2]
        LD   [IO:PYL]
        ADD  A,R0
        TAR  R1
        LD   [IO:PYH]
        ADC  A,#0
        TAR  R2
        LD   [IO:T2]
        BPL  .yp
        TRA  R2
        SUB  A,#1
        TAR  R2
        TRA  R1
        SUB  A,#48
        TRA  R2
        SBC  A,#0
        BRA  .yt
.yp:    TRA  R1
        ADD  A,#48
        TRA  R2
        ADC  A,#0
.yt:    SWAP A
        TAR  R3
        LD   [IO:PXH]
        OR   A,R3
        TAR  XL
        LDI  XH,#MAPHI
        LD   [X]
        BEQ  .ym
        TRA  XL                  ; blocked: remember the cell (bump, walk-into use)
        ST   [IO:BUMPC]
        BRA  .yb
.ym:    TRA  R1
        ST   [IO:PYL]
        TRA  R2
        ST   [IO:PYH]
        LDI  A,#1
        ST   [IO:MOVED]
.yb:    RET

; ---------------------------------------------------------------- castray: Y -> (rdx, rdy, ddx, ddy), advances Y by 4
; In: COLN. Out: ARR_E/ARR_O/DEPTH entries of column COLN. Clobbers A, X, R0-R3.
        ALIGN 256
castray:
        LD   [Y+]
        ST   [IO:RDX]
        LD   [Y+]
        ST   [IO:RDY]
        LD   [Y+]
        ST   [IO:DDX]
        LD   [Y+]
        ST   [IO:DDY]
        LD   [IO:RDX]
        BMI  .xn
        LDI  A,#1
        ST   [IO:STEPX]
        LD   [IO:PXL]
        XOR  A,#0xFF
        BRA  .xd
.xn:    LDI  A,#0xFF
        ST   [IO:STEPX]
        LD   [IO:PXL]
.xd:    TAR  R0
        LD   R1,[IO:DDX]
        CALLP qmul
        TRA  R3
        ST   [IO:SX]
        LD   [IO:RDY]
        BMI  .yn
        LDI  A,#0x10
        ST   [IO:STEPY]
        LD   [IO:PYL]
        XOR  A,#0xFF
        BRA  .yd
.yn:    LDI  A,#0xF0
        ST   [IO:STEPY]
        LD   [IO:PYL]
.yd:    TAR  R0
        LD   R1,[IO:DDY]
        CALLP qmul
        TRA  R3
        ST   [IO:SY]
        LD   [IO:PYH]
        SWAP A
        TAR  R0
        LD   [IO:PXH]
        OR   A,R0
        TAR  XL
        LDI  XH,#MAPHI
        LD   R0,[IO:SX]
        LD   R1,[IO:SY]
        LD   R2,[IO:DDX]
        LD   R3,[IO:DDY]
.dda:   TRA  R0
        CMP  A,R1
        BCS  .ys
        ST   [IO:TT]             ; x step: t = sideX
        ADD  A,R2
        BCC  .x1
        LDI  A,#255
.x1:    TAR  R0
        LD   [IO:STEPX]
        ADD  A,XL
        TAR  XL
        LD   [X]
        BEQ  .dda
        ST   [IO:CELL]
        LDI  A,#0
        ST   [IO:SIDE]
        BRA  .fin
.ys:    TRA  R1                  ; y step: t = sideY
        ST   [IO:TT]
        ADD  A,R3
        BCC  .y1
        LDI  A,#255
.y1:    TAR  R1
        LD   [IO:STEPY]
        ADD  A,XL
        TAR  XL
        LD   [X]
        BEQ  .dda
        ST   [IO:CELL]
        LDI  A,#1
        ST   [IO:SIDE]
.fin:   LD   [IO:SIDE]
        BNE  .fy
        LD   XL,[IO:RDY]
        LD   [IO:PYL]
        BRA  .sl
.fy:    LD   XL,[IO:RDX]
        LD   [IO:PXL]
.sl:    ST   [IO:BASE]
        LDI  XH,#hi(SLTT)
        LD   [X]
        ST   [IO:SLQ]
        TAR  R1
        LD   R0,[IO:TT]
        CALLP qmul               ; R3:R2 = t * (slq & 255)
        LD   [IO:SLQ]
        BPL  .sp
        LD   R0,[IO:TT]
        TRA  R3
        SUB  A,R0
        TAR  R3
.sp:    TRA  R3
        SHR  A                   ; C = bit 0 of the high byte
        TRA  R2
        ROR  A                   ; A = (S >> 1) & 255
        TAR  R0
        LD   [IO:BASE]
        ADD  A,R0                ; hit position along the wall (1/256 cell)
        AND  A,#0x20
        SHR  A                   ; u bit -> 0x10
        TAR  R0
        LD   XL,[IO:TT]
        LDI  XH,#hi(DBANDT)
        LD   R1,[X]
        LD   [IO:SIDE]
        ADD  A,R1
        CMP  A,#4
        BCC  .lk
        LDI  A,#3
.lk:    OR   A,R0
        TAR  R0
        LD   [IO:CELL]
        SWAP A
        SHL  A
        OR   A,R0
        TAR  XL                  ; (cell<<5 | u<<4 | shade)
        LD   XH,[IO:GTABHI]
        LD   R2,[X]              ; glyph, even rows
        TRA  XL
        ADD  A,#8
        TAR  XL
        LD   R3,[X]              ; glyph, odd rows
        LD   XL,[IO:TT]
        LDI  XH,#hi(WHT)
        LD   R1,[X]              ; half height
        LD   [IO:COLN]
        SHL  A
        TAR  XL
        LDI  XH,#hi(COLE)
        TRA  R1
        ST   [X+]
        TRA  R2
        ST   [X]
        LD   [IO:COLN]
        SHL  A
        ADD  A,#lo(COLO)
        TAR  XL
        TRA  R1
        ST   [X+]
        TRA  R3
        ST   [X]
        LD   [IO:COLN]
        ADD  A,#lo(DEPTH)
        TAR  XL
        LD   [IO:TT]
        ST   [X]
        RET

; ---------------------------------------------------------------- render: 32 rays
        ALIGN 256
render:
        LD   [IO:ANG]
        SHR  A
        TAR  R0
        LDI  A,#0
        ROR  A
        TAR  YL
        TRA  R0
        ADD  A,#hi(RAYT)
        TAR  YH
        LDI  A,#0
        ST   [IO:COLN]
.c:     CALLR castray
        LD   [IO:COLN]
        ADD  A,#1
        ST   [IO:COLN]
        CMP  A,#NCOL
        BNE  .c
        RET

; ---------------------------------------------------------------- fill: walls, floor, ceiling into the frame buffer
        ALIGN 256
fill:
        LDP  X,#FB
        LDI  A,#0
        TAR  R0
.row:   LDI  YH,#hi(DROW)
        TRA  R0
        ADD  A,#lo(DROW)
        TAR  YL
        LD   [Y]
        TAR  R2                  ; distance from the horizon
        ADD  A,#lo(FILLC)
        TAR  YL
        LDI  YH,#hi(FILLC)
        TRA  R0
        CMP  A,#8
        BCC  .ce
        TRA  R2
        ADD  A,#lo(FILLF)
        TAR  YL
        LDI  YH,#hi(FILLF)
.ce:    LD   [Y]
        ST   [IO:FILL]
        TRA  R0
        AND  A,#1
        SWAP A
        SHL  A
        SHL  A
        TAR  YL
        LDI  YH,#hi(COLE)
.c:     LD   [Y+]
        CMP  A,R2
        BHI  .w
        LD   [Y+]
        LD   [IO:FILL]
        BRA  .put
.w:     LD   [Y+]
.put:   ST   [X+]
        ST   [X+]
        TRA  XL                  ; FB is 256-aligned, 64-byte rows: the visible cells end at XL & 63 = VIEWW
        AND  A,#63
        CMP  A,#VIEWW
        BNE  .c
        TRA  XL                  ; next row: skip the 24 cells the card does not show
        ADD  A,#64 - VIEWW
        TAR  XL
        BCC  .nh
        TRA  XH
        ADD  A,#1
        TAR  XH
.nh:    INCR R0
        CMP  A,#16
        BNE  .row
        RET

; ---------------------------------------------------------------- blit: copy changed cells to the card
; Rows 0-18, columns 0-39. VADDR_L is written only where a run of changed cells starts: after a VDATA write VADDR
; already points at the next cell (auto-increment, DL-013). R1 = YL of the cell VADDR points at (0xFF = none).
        ALIGN 256
blit:
        LDP  X,#FB
        LDP  Y,#SHADOW
        LDI  A,#0
        TAR  R0
.row:   LDI  R1,#0xFF
        WAITB
        TRA  R0
        SHR  A
        SHR  A
        ST   [IO:VADDR_H]
.c:     LD   [X+]
        CMP  A,[Y]               ; frame buffer cell vs shadow (DL-011)
        BEQ  .same
        TAR  R2
        ST   [Y]
        TRA  YL                  ; SHADOW is 256-aligned, 64-cell rows: YL = (row & 3) << 6 | column
        CMP  A,R1
        BEQ  .run
        WAITB
        TRA  YL
        ST   [IO:VADDR_L]
.run:   WAITB
        TRA  R2
        ST   [IO:VDATA]
        TRA  YL
        ADD  A,#1
        TAR  R1
.same:  INC  Y
        TRA  YL
        AND  A,#63
        CMP  A,#VIEWW            ; end of the visible 40 cells
        BNE  .c
        TRA  YL                  ; next row: X and Y + 24 (XL = YL: both buffers are 256-aligned)
        ADD  A,#64 - VIEWW
        TAR  YL
        TAR  XL
        BCC  .nh
        TRA  YH
        ADD  A,#1
        TAR  YH
        TRA  XH
        ADD  A,#1
        TAR  XH
.nh:    INCR R0
        CMP  A,#19
        BNE  .row
        RET
