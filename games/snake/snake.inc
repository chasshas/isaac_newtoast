; =====================================================================================================
; Snake for the system ROM (PROPOSED, DL-037). Start: G 1000 in the monitor (game table in rom/system.asm).
; Either joystick panel steers; the snake grows by 3 cells for every ball eaten (+10 points) and gets
; faster every 4 balls. Attract mode (DL-005): the snake steers itself towards the ball until fire is
; pressed; after a game over the attract mode comes back. Esc on the keyboard returns to the monitor.
;
; Screen: row 0 title, score and best score; row 1 messages; wall on rows 2 and 29 and columns 0 and 39;
; playfield rows SN_TOP-SN_BOT, columns SN_LEFT-SN_RIGHT.
; RAM: SN_RING_R / SN_RING_C hold the body as a ring of 256 cells (row, column; index SN_T = tail,
; SN_H = head, at most 255 cells); SN_GRID is row * 64 + column, laid out as the character RAM: 0 free,
; 1 wall or snake, 2 ball. Fast page [IO:0x40-0x4F].
; =====================================================================================================

SN_TOP    EQU 3
SN_BOT    EQU 28
SN_LEFT   EQU 1
SN_RIGHT  EQU 38
SN_RING_R EQU 0x8200
SN_RING_C EQU 0x8300
SN_GRID   EQU 0x8400            ; 0x8400-0x8BFF
SN_SLOW   EQU 6                 ; frames per move at the start (10 moves/s)
SN_FAST   EQU 3                 ; fewest frames per move (20 moves/s)
A_WALL    EQU 0x80              ; dark grey block
A_BODY    EQU 0x20              ; green block
A_HEAD    EQU 0xA0              ; light green block
A_BALL    EQU 0x0C              ; light red ball on black
A_STITLE  EQU 0x0A              ; light green text
T_EAT     EQU 247               ; 15625 / (2 x 9) = 868 Hz
T_CRASH   EQU 200               ; 15625 / (2 x 56) = 140 Hz

SN_DIR    EQU 0x40              ; 0 up, 1 down, 2 left, 3 right (the JOY bit numbers)
SN_NDIR   EQU 0x41              ; direction asked for (0xFF = none), taken at the next move
SN_H      EQU 0x42
SN_T      EQU 0x43
SN_GROW   EQU 0x44              ; cells still to grow
SN_WAIT   EQU 0x45              ; frames to the next move
SN_SPEED  EQU 0x46              ; frames per move
SN_DEMO   EQU 0x47              ; 1 = attract mode
SN_FR     EQU 0x48              ; ball row, column
SN_FC     EQU 0x49
SN_HR     EQU 0x4A              ; head row, column
SN_HC     EQU 0x4B
SN_EATN   EQU 0x4C              ; balls eaten

; ---- entry (game table): best score 0, fixed seed for the attract mode
sn_start:
        LDP  Y,#G_FAST + G_HI
        LDI  R0,#6
        CALLR g_zdig
        LDI  A,#0xE1
        ST   [IO:G_RNDL]
        LDI  A,#0xAC
        ST   [IO:G_RNDH]
sn_title:
        LDI  A,#1
        ST   [IO:SN_DEMO]
sn_new: CALLR sn_setup
sn_loop:
        CALLR g_frame
        LD   [IO:SN_DEMO]
        BEQ  .play
        LD   [IO:G_JOYP]
        AND  A,#J_FIRE
        BEQ  .demo
        CALLR g_seed                ; a player: new game
        LDI  A,#0
        ST   [IO:SN_DEMO]
        JMPF sn_new
.demo:  LDI  R2,#1
        LDI  R3,#11
        CALLR g_blink
        CALLR sn_ai
        BRA  .move
.play:  CALLR sn_joy
.move:  LD   [IO:SN_WAIT]
        SUB  A,#1
        ST   [IO:SN_WAIT]
        BNE  .next
        LD   [IO:SN_SPEED]
        ST   [IO:SN_WAIT]
        CALLR sn_step
        BNE  .dead
.next:  JMPF sn_loop
.dead:  LD   [IO:SN_DEMO]
        BEQ  .over
        JMPF sn_new                 ; attract mode: start again
.over:  CALLR g_hiupd
        CALLR sn_pscore
        LDI  R2,#1
        LDI  R3,#15
        CALLR g_over
        BEQ  .title
        CALLR g_seed                ; fire: the next game at once
        JMPF sn_new
.title: JMPF sn_title

; ---- sn_setup: screen, grid with the wall, snake of 3 cells in the middle heading right, score 0, ball.
sn_setup:
        CALLR g_init
        LDP  Y,#SN_GRID             ; grid: 2 KB of 0
        LDI  R0,#0
        LDI  R1,#8
        LDI  R2,#0
.clr:   ST   R0,[Y+]
        DECR R2
        BNE  .clr
        DECR R1
        BNE  .clr
        LDI  R2,#SN_TOP - 1
        CALLR sn_hwall
        LDI  R2,#SN_BOT + 1
        CALLR sn_hwall
        LDI  R2,#SN_TOP
.side:  LDI  R3,#SN_LEFT - 1
        CALLR sn_wall
        LDI  R3,#SN_RIGHT + 1
        CALLR sn_wall
        INCR R2
        TRA  R2
        CMP  A,#SN_BOT + 1
        BNE  .side
        LDP  Y,#SN_TEXTS
        CALLR g_texts
        LDP  Y,#G_FAST + G_SCORE
        LDI  R0,#6
        CALLR g_zdig
        CALLR sn_pscore
        LDI  A,#0
        ST   [IO:SN_T]
        ST   [IO:SN_GROW]
        ST   [IO:SN_EATN]
        LDI  A,#0xFF                ; empty ring: SN_H + 1 = SN_T
        ST   [IO:SN_H]
        ST   [IO:SN_NDIR]
        LDI  A,#3
        ST   [IO:SN_DIR]
        LDI  A,#SN_SLOW
        ST   [IO:SN_SPEED]
        ST   [IO:SN_WAIT]
        LDI  R2,#15
        LDI  R3,#18
        CALLR sn_addh
        LDI  R3,#19
        CALLR sn_addh
        LDI  R3,#20
        CALLR sn_addh
        JMPF sn_ball

; ---- sn_hwall: wall across the screen on row R2. Clobbers A, R3, Y.
sn_hwall:
        LDI  R3,#0
.lp:    CALLR sn_wall
        INCR R3
        TRA  R3
        CMP  A,#40
        BNE  .lp
        RET

; ---- sn_wall: cell (R2, R3) is wall. Clobbers A, Y.
sn_wall:
        CALLR sn_gaddr
        LDI  A,#1
        ST   [Y]
        LDI  A,#A_WALL
        JMPF g_attr

; ---- sn_gaddr: Y = SN_GRID + R2 * 64 + R3. Clobbers A.
sn_gaddr:
        TRA  R2
        AND  A,#3
        SWAP A
        SHL
        SHL
        OR   A,R3
        TAR  YL
        TRA  R2
        SHR
        SHR
        ADD  A,#hi(SN_GRID)
        TAR  YH
        RET

; ---- sn_pscore: score and best score on row 0. Clobbers A, R0, R2, R3, Y.
sn_pscore:
        LDI  A,#A_TEXT
        ST   [IO:G_ATTR]
        LDI  R2,#0
        LDI  R3,#18
        LDP  Y,#G_FAST + G_SCORE
        LDI  R0,#6
        CALLR g_pdig
        LDI  R3,#30
        LDP  Y,#G_FAST + G_HI
        LDI  R0,#6
        JMPF g_pdig

; ---- sn_addh: new head at (R2, R3): the old head becomes body, ring and grid updated, head drawn.
;      Keeps R2, R3. Clobbers A, Y.
sn_addh:
        PUSH R2
        PUSH R3
        LD   [IO:SN_H]
        ADD  A,#1
        CMP  A,[IO:SN_T]
        BEQ  .first                 ; empty ring: no old head
        LD   R2,[IO:SN_HR]
        LD   R3,[IO:SN_HC]
        LDI  A,#A_BODY
        CALLR g_attr
.first: POP  R3
        POP  R2
        LD   [IO:SN_H]
        ADD  A,#1
        ST   [IO:SN_H]
        LDI  YH,#hi(SN_RING_R)
        TAR  YL
        ST   R2,[Y]
        LDI  YH,#hi(SN_RING_C)
        ST   R3,[Y]
        TRA  R2
        ST   [IO:SN_HR]
        TRA  R3
        ST   [IO:SN_HC]
        CALLR sn_gaddr
        LDI  A,#1
        ST   [Y]
        LDI  A,#A_HEAD
        ST   [IO:G_ATTR]
        LDI  A,#GL_BLOCK            ; the cell may have shown the ball glyph
        JMPF g_cellc

; ---- sn_cut: remove the tail cell. Clobbers A, R2, R3, Y.
sn_cut: LD   [IO:SN_T]
        LDI  YH,#hi(SN_RING_R)
        TAR  YL
        LD   R2,[Y]
        LDI  YH,#hi(SN_RING_C)
        LD   R3,[Y]
        ADD  A,#1
        ST   [IO:SN_T]
        CALLR sn_gaddr
        LDI  A,#0
        ST   [Y]
        LDI  A,#0
        JMPF g_attr

; ---- sn_next: (R2, R3) one cell on in direction A (0 up, 1 down, 2 left, 3 right). Clobbers A.
sn_next:
        CMP  A,#1
        BEQ  .dn
        BHS  .lr
        DECR R2
        RET
.dn:    INCR R2
        RET
.lr:    CMP  A,#2
        BNE  .rt
        DECR R3
        RET
.rt:    INCR R3
        RET

; ---- sn_step: one move. A = 1 (Z = 0) if the snake hit the wall or itself, else 0.
sn_step:
        LD   [IO:SN_NDIR]
        CMP  A,#4
        BHS  .keep
        XOR  A,#1
        CMP  A,[IO:SN_DIR]
        BEQ  .keep                  ; never straight back into the body
        XOR  A,#1
        ST   [IO:SN_DIR]
.keep:  LDI  A,#0xFF
        ST   [IO:SN_NDIR]
        LD   R2,[IO:SN_HR]
        LD   R3,[IO:SN_HC]
        LD   [IO:SN_DIR]
        CALLR sn_next
        CALLR sn_gaddr
        LD   [Y]
        CMP  A,#1
        BNE  .live
        LDI  A,#T_CRASH
        LDI  R0,#40
        CALLR sn_tone
        LDI  A,#1
        RET
.live:  CMP  A,#2
        BNE  .tail
        CALLR sn_eat
.tail:  LD   [IO:SN_GROW]
        BEQ  .cut
        LD   [IO:SN_H]              ; 255 cells: the ring is full, stop growing
        ADD  A,#2
        CMP  A,[IO:SN_T]
        BEQ  .cut
        LD   [IO:SN_GROW]
        SUB  A,#1
        ST   [IO:SN_GROW]
        BRA  .head
.cut:   PUSH R2
        PUSH R3
        CALLR sn_cut
        POP  R3
        POP  R2
.head:  CALLR sn_addh
        LDI  A,#0
        RET

; ---- sn_eat: the head reaches the ball at (R2, R3): grow 3, +10 points, faster every 4 balls, new ball.
;      Keeps R2, R3.
sn_eat: LD   [IO:SN_GROW]
        ADD  A,#3
        ST   [IO:SN_GROW]
        PUSH R2
        PUSH R3
        LDI  A,#T_EAT
        LDI  R0,#4
        CALLR sn_tone
        LDI  A,#1
        LDI  R0,#G_SCORE + 4        ; tens digit
        LDI  R1,#G_SCORE
        CALLR g_addd
        CALLR sn_pscore
        LD   [IO:SN_EATN]
        ADD  A,#1
        ST   [IO:SN_EATN]
        AND  A,#3
        BNE  .ball
        LD   [IO:SN_SPEED]
        CMP  A,#SN_FAST + 1
        BLO  .ball
        SUB  A,#1
        ST   [IO:SN_SPEED]
.ball:  CALLR sn_ball
        POP  R3
        POP  R2
        RET

; ---- sn_tone: g_tone, but silent in the attract mode. Clobbers A.
sn_tone:
        TSTV [IO:SN_DEMO]
        BNE  .x
        JMPF g_tone
.x:     RET

; ---- sn_ball: a ball on a random free cell of the playfield. Clobbers A, R2, R3, Y.
sn_ball:
.r:     CALLR g_rand
        AND  A,#31
        CMP  A,#SN_BOT - SN_TOP + 1
        BHS  .r
        ADD  A,#SN_TOP
        TAR  R2
.c:     CALLR g_rand
        AND  A,#63
        CMP  A,#SN_RIGHT - SN_LEFT + 1
        BHS  .c
        ADD  A,#SN_LEFT
        TAR  R3
        CALLR sn_gaddr
        LD   [Y]
        BNE  .r
        LDI  A,#2
        ST   [Y]
        TRA  R2
        ST   [IO:SN_FR]
        TRA  R3
        ST   [IO:SN_FC]
        LDI  A,#A_BALL
        ST   [IO:G_ATTR]
        LDI  A,#GL_BALL
        JMPF g_cellc

; ---- sn_joy: SN_NDIR from the panels: a button pressed this frame first, else one held down.
sn_joy: LD   [IO:G_JOYP]
        AND  A,#0x0F
        BNE  .got
        LD   [IO:G_JOY]
        AND  A,#0x0F
        BEQ  .x
.got:   TAR  R1
        LDI  R0,#0
.bit:   TRA  R1                     ; lowest bit set: its number is the direction
        SHR
        TAR  R1
        BCS  .dir
        INCR R0
        BRA  .bit
.dir:   TRA  R0
        ST   [IO:SN_NDIR]
.x:     RET

; ---- sn_ai: attract mode: SN_NDIR towards the ball (row first, then column), else straight on, else any
;      direction that does not hit the wall or the body.
sn_ai:  LD   [IO:SN_FR]
        CMP  A,[IO:SN_HR]
        BEQ  .h
        LDI  R0,#1                  ; ball below: down
        BCS  .v
        LDI  R0,#0                  ; above: up
.v:     CALLR sn_try
        BNE  .x
.h:     LD   [IO:SN_FC]
        CMP  A,[IO:SN_HC]
        BEQ  .s
        LDI  R0,#3
        BCS  .hh
        LDI  R0,#2
.hh:    CALLR sn_try
        BNE  .x
.s:     LD   R0,[IO:SN_DIR]
        CALLR sn_try
        BNE  .x
        LDI  R0,#0
.any:   CALLR sn_try
        BNE  .x
        INCR R0
        TRA  R0
        CMP  A,#4
        BNE  .any
.x:     RET

; ---- sn_try: direction R0: if it is not straight back and the cell it leads to is free or the ball,
;      SN_NDIR = R0 and A = 1 (Z = 0); else A = 0 (Z = 1). Keeps R0. Clobbers A, R2, R3, Y.
sn_try: TRA  R0
        XOR  A,#1
        CMP  A,[IO:SN_DIR]
        BEQ  .no
        LD   R2,[IO:SN_HR]
        LD   R3,[IO:SN_HC]
        TRA  R0
        CALLR sn_next
        CALLR sn_gaddr
        LD   [Y]
        CMP  A,#1
        BEQ  .no
        TRA  R0
        ST   [IO:SN_NDIR]
        LDI  A,#1
        RET
.no:    LDI  A,#0
        RET

; ---- data: row, column, attribute, text (g_texts)
SN_TEXTS:
        DB 0, 1, A_STITLE, "SNAKE", 0
        DB 0, 12, A_TEXT, "SCORE", 0
        DB 0, 27, A_TEXT, "HI", 0
        DB 0xFF
        ALIGN 2
