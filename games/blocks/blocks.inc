; =====================================================================================================
; Falling blocks for the system ROM (PROPOSED, DL-037): a falling-block puzzle (DL-005 target list).
; Start: G 1008 in the monitor (game table in rom/system.asm).
; Pieces of four blocks fall into a well 10 wide and 20 deep; left / right move, up or fire turns, down
; drops faster. A full row is removed; 1, 2, 3 or 4 rows at once give 100, 300, 500 or 800 points times
; the level; every 10 rows the level rises (1-9) and the pieces fall faster. Attract mode (DL-005): the
; game plays itself (bk_ai picks the deepest place for each piece) until fire is pressed; after a game
; over the attract mode comes back. Esc on the keyboard returns to the monitor.
;
; Board: BK_BOARD + row * 16 + column (row 0 = top), 0 = empty, else the attribute of the block there.
; A piece is 4 cells in a 4 x 4 box (BK_PIECES: cell = row * 4 + column); the box's top left corner is at
; board row BK_Y, column BK_X (BK_X may be -1 or -2). Rotation = the next entry of the piece.
; Fast page [IO:0x60-0x89].
; =====================================================================================================

BK_ROW0   EQU 5                 ; screen row of board row 0
BK_COL0   EQU 15                ; screen column of board column 0
BK_W      EQU 10
BK_H      EQU 20
BK_BOARD  EQU 0x8C00            ; 0x8C00-0x8D3F
BK_PROW   EQU 2                 ; next-piece box in board coordinates (screen row 7, column 29)
BK_PCOL   EQU 14
A_BWALL   EQU 0x80              ; dark grey block
A_BTITLE  EQU 0x0B              ; light cyan text
A_HELP    EQU 0x07              ; grey text
T_LOCK    EQU 251               ; 15625 / (2 x 5) = 1563 Hz click
T_LINE    EQU 240               ; 15625 / (2 x 16) = 488 Hz

BK_P      EQU 0x60              ; piece 0-6
BK_R      EQU 0x61              ; rotation 0-3
BK_Y      EQU 0x62              ; board row of the box
BK_X      EQU 0x63              ; board column of the box
BK_TP     EQU 0x64              ; the same four for a trial position (bk_fits, bk_paint, bk_try, bk_place)
BK_TR     EQU 0x65
BK_TY     EQU 0x66
BK_TX     EQU 0x67
BK_NEXT   EQU 0x68
BK_FALL   EQU 0x69              ; frames to the next row
BK_SPEED  EQU 0x6A              ; frames per row
BK_DEMO   EQU 0x6B              ; 1 = attract mode
BK_RPT    EQU 0x6C              ; left / right auto-repeat counter
BK_PA     EQU 0x6D              ; attribute for bk_paint / bk_place
BK_CNT    EQU 0x6E
BK_CLR    EQU 0x6F              ; rows removed by the last piece
BK_LVL    EQU 0x70              ; level 1-9 (printed as one digit)
BK_LTEN   EQU 0x71              ; rows towards the next level
BK_LINES  EQU 0x72              ; rows removed: 3 decimal digits (0x72-0x74)
BK_AR     EQU 0x75              ; bk_ai: rotation and column tried
BK_AX     EQU 0x76
BK_SDR    EQU 0x77              ; bk_ai: sum of the cell rows
BK_BEST   EQU 0x78              ; bk_ai: best value so far
BK_DR     EQU 0x79              ; attract mode: rotation and column chosen for the piece
BK_DX     EQU 0x7A
BK_TT     EQU 0x7B
BK_MDIR   EQU 0x7C              ; left / right button that moves and repeats (the one pressed last)
BK_HGT    EQU 0x80              ; bk_ai: first filled row of each column, BK_H if empty (0x80-0x89)

; BKX: X = BK_BOARD + R2 * 16 + R3 (R2 < 32, R3 < 16). Clobbers A. A macro, not a call: CALLR clobbers X.
MACRO BKX
        TRA  R2
        SWAP A
        AND  A,#0xF0
        OR   A,R3
        TAR  XL
        TRA  R2
        SWAP A
        AND  A,#0x0F
        ADD  A,#hi(BK_BOARD)
        TAR  XH
ENDM

; ---- entry (game table): best score 0, fixed seed for the attract mode
bk_start:
        LDP  Y,#G_FAST + G_HI
        LDI  R0,#6
        CALLR g_zdig
        LDI  A,#0x5D
        ST   [IO:G_RNDL]
        LDI  A,#0x3B
        ST   [IO:G_RNDH]
bk_title:
        LDI  A,#1
        ST   [IO:BK_DEMO]
bk_new: CALLR bk_setup
        CALLR bk_spawn              ; fits: the board is empty
bk_loop:
        CALLR g_frame
        LD   [IO:BK_DEMO]
        BEQ  .play
        LD   [IO:G_JOYP]
        AND  A,#J_FIRE
        BEQ  .demo
        CALLR g_seed                ; a player: new game
        LDI  A,#0
        ST   [IO:BK_DEMO]
        JMPF bk_new
.demo:  LDI  R2,#27
        LDI  R3,#11
        CALLR g_blink
        CALLR bk_dctl               ; the attract mode's buttons replace the panels'
.play:  CALLR bk_ctl
        BNE  .end
        JMPF bk_loop
.end:   LD   [IO:BK_DEMO]
        BEQ  .over
        JMPF bk_new                 ; attract mode: start again
.over:  CALLR g_hiupd
        CALLR bk_pnum
        LDI  R2,#27
        LDI  R3,#15
        CALLR g_over
        BEQ  .title
        CALLR g_seed                ; fire: the next game at once
        JMPF bk_new
.title: JMPF bk_title

; ---- bk_setup: screen (well, texts, numbers), empty board, score 0, level 1, first next piece.
bk_setup:
        CALLR g_init
        LDP  Y,#BK_BOARD            ; board: 512 bytes of 0
        LDI  R0,#0
        LDI  R1,#2
        LDI  R2,#0
.clr:   ST   R0,[Y+]
        DECR R2
        BNE  .clr
        DECR R1
        BNE  .clr
        LDI  A,#A_BWALL
        ST   [IO:G_ATTR]
        LDI  R2,#BK_ROW0 + BK_H     ; floor
        LDI  R3,#BK_COL0 - 1
        LDI  R0,#BK_W + 2
        CALLR g_hline
        LDI  R2,#BK_ROW0
.side:  LDI  R3,#BK_COL0 - 1
        LDI  A,#A_BWALL
        CALLR g_attr
        LDI  R3,#BK_COL0 + BK_W
        LDI  A,#A_BWALL
        CALLR g_attr
        INCR R2
        TRA  R2
        CMP  A,#BK_ROW0 + BK_H
        BNE  .side
        LDP  Y,#BK_TEXTS
        CALLR g_texts
        LDP  Y,#G_FAST + G_SCORE
        LDI  R0,#6
        CALLR g_zdig
        LDP  Y,#G_FAST + BK_LINES
        LDI  R0,#3
        CALLR g_zdig
        LDI  A,#1
        ST   [IO:BK_LVL]
        LDI  A,#0
        ST   [IO:BK_LTEN]
        CALLR bk_speed
        CALLR bk_rand7
        ST   [IO:BK_NEXT]
        JMPF bk_pnum

; ---- bk_speed: BK_SPEED for the level. Clobbers A, Y.
bk_speed:
        LDP  Y,#BK_SPDT
        LD   [IO:BK_LVL]
        ADDP Y
        LD   [Y]
        ST   [IO:BK_SPEED]
        RET

; ---- bk_rand7: A = random piece 0-6. Clobbers A.
bk_rand7:
        CALLR g_rand
        AND  A,#7
        CMP  A,#7
        BEQ  bk_rand7
        RET

; ---- bk_pnum: score, rows, level and best score on the right. Clobbers A, R0, R2, R3, Y.
bk_pnum:
        LDI  A,#A_TEXT
        ST   [IO:G_ATTR]
        LDI  R2,#12
        LDI  R3,#28
        LDP  Y,#G_FAST + G_SCORE
        LDI  R0,#6
        CALLR g_pdig
        LDI  R2,#15
        LDI  R3,#28
        LDP  Y,#G_FAST + BK_LINES
        LDI  R0,#3
        CALLR g_pdig
        LDI  R2,#18
        LDI  R3,#28
        LDP  Y,#G_FAST + BK_LVL
        LDI  R0,#1
        CALLR g_pdig
        LDI  R2,#21
        LDI  R3,#28
        LDP  Y,#G_FAST + G_HI
        LDI  R0,#6
        JMPF g_pdig

; ---- bk_cur2t: trial position = the piece's position. Clobbers A.
bk_cur2t:
        LD   [IO:BK_P]
        ST   [IO:BK_TP]
        LD   [IO:BK_R]
        ST   [IO:BK_TR]
        LD   [IO:BK_Y]
        ST   [IO:BK_TY]
        LD   [IO:BK_X]
        ST   [IO:BK_TX]
        RET

; ---- bk_pcol: A = attribute of piece BK_TP. Clobbers A, Y.
bk_pcol:
        LDP  Y,#BK_COLS
        LD   [IO:BK_TP]
        ADDP Y
        LD   [Y]
        RET

; ---- bk_tab: Y = BK_PIECES + BK_TP * 16 + BK_TR * 4: the trial piece's four cells. Clobbers A.
bk_tab: LD   [IO:BK_TP]
        SWAP A
        ST   [IO:BK_TT]
        LD   [IO:BK_TR]
        SHL
        SHL
        OR   A,[IO:BK_TT]
        LDP  Y,#BK_PIECES
        ADDP Y
        RET

; ---- bk_cell: the next cell from [Y+]: R2 = BK_TY + its row, R3 = BK_TX + its column. Clobbers A.
bk_cell:
        LD   [Y+]
        TAR  R3
        SHR
        SHR
        ADD  A,[IO:BK_TY]
        TAR  R2
        TRA  R3
        AND  A,#3
        ADD  A,[IO:BK_TX]
        TAR  R3
        RET

; ---- bk_fits: A = 1 (Z = 0) if the trial piece is inside the well and on empty cells, else A = 0 (Z = 1).
;      Clobbers A, R1-R3, X, Y.
bk_fits:
        CALLR bk_tab
        LDI  R1,#4
.c:     CALLR bk_cell
        TRA  R3
        CMP  A,#BK_W
        BHS  .no                    ; left or right of the well (columns -1, -2 are 0xFF, 0xFE)
        TRA  R2
        CMP  A,#BK_H
        BHS  .no                    ; below the floor
        BKX
        LD   [X]
        BNE  .no
        DECR R1
        BNE  .c
        LDI  A,#1
        RET
.no:    LDI  A,#0
        RET

; ---- bk_paint: A = attribute of the trial piece's four cells on the screen. Clobbers A, R1-R3, Y.
bk_paint:
        ST   [IO:BK_PA]
        CALLR bk_tab
        LDI  R1,#4
.c:     CALLR bk_cell
        TRA  R2
        ADD  A,#BK_ROW0
        TAR  R2
        TRA  R3
        ADD  A,#BK_COL0
        TAR  R3
        LD   [IO:BK_PA]
        CALLR g_attr
        DECR R1
        BNE  .c
        RET

; ---- bk_place: the piece's four cells into the board, with its colour. Clobbers A, R1-R3, X, Y.
bk_place:
        CALLR bk_cur2t
        CALLR bk_pcol
        ST   [IO:BK_PA]
        CALLR bk_tab
        LDI  R1,#4
.c:     CALLR bk_cell
        BKX
        LD   [IO:BK_PA]
        ST   [X]
        DECR R1
        BNE  .c
        RET

; ---- bk_try: if the trial position fits, the piece moves there (erased, drawn again): A = 1 (Z = 0);
;      else nothing changes and A = 0 (Z = 1). Clobbers A, R1-R3, X, Y.
bk_try: CALLR bk_fits
        BNE  .ok
        RET
.ok:    LD   [IO:BK_TR]
        PUSH A
        LD   [IO:BK_TY]
        PUSH A
        LD   [IO:BK_TX]
        PUSH A
        CALLR bk_cur2t
        LDI  A,#0
        CALLR bk_paint
        POP  A
        ST   [IO:BK_X]
        ST   [IO:BK_TX]
        POP  A
        ST   [IO:BK_Y]
        ST   [IO:BK_TY]
        POP  A
        ST   [IO:BK_R]
        ST   [IO:BK_TR]
        CALLR bk_pcol
        CALLR bk_paint
        LDI  A,#1
        RET

; ---- bk_spawn: the next piece at the top (row 0, column 3), a new next piece and its box; in the attract
;      mode bk_ai picks its place. A = 1 (Z = 0) if it does not fit (game over), else 0 and it is drawn.
bk_spawn:
        LD   [IO:BK_NEXT]
        ST   [IO:BK_P]
        LDI  A,#0
        ST   [IO:BK_R]
        ST   [IO:BK_Y]
        LDI  A,#3
        ST   [IO:BK_X]
        LD   [IO:BK_SPEED]
        ST   [IO:BK_FALL]
        CALLR bk_rand7
        ST   [IO:BK_NEXT]
        CALLR bk_prev
        LD   [IO:BK_DEMO]
        BEQ  .fit
        CALLR bk_ai
.fit:   CALLR bk_cur2t
        CALLR bk_fits
        BEQ  .over
        CALLR bk_pcol
        CALLR bk_paint
        LDI  A,#0
        RET
.over:  LDI  A,#1
        RET

; ---- bk_prev: the next piece in its box (rotation 0; rows 0-1 of the 4 x 4 box hold every piece).
bk_prev:
        LDI  A,#0
        ST   [IO:G_ATTR]
        LDI  R2,#BK_ROW0 + BK_PROW
        LDI  R3,#BK_COL0 + BK_PCOL
        LDI  R0,#4
        CALLR g_hline
        LDI  R2,#BK_ROW0 + BK_PROW + 1
        LDI  R3,#BK_COL0 + BK_PCOL
        LDI  R0,#4
        CALLR g_hline
        LD   [IO:BK_NEXT]
        ST   [IO:BK_TP]
        LDI  A,#0
        ST   [IO:BK_TR]
        LDI  A,#BK_PROW
        ST   [IO:BK_TY]
        LDI  A,#BK_PCOL
        ST   [IO:BK_TX]
        CALLR bk_pcol
        JMPF bk_paint

; ---- bk_ctl: one frame of play from G_JOY / G_JOYP: turn, move (auto-repeat after 12 frames, then every
;      4; the left / right button pressed last wins), fall (every BK_SPEED frames, every second frame with
;      down held), lock. A = 1 (Z = 0) when a locked piece leaves no room for the next one (game over),
;      else 0.
bk_ctl: LD   [IO:G_JOYP]
        AND  A,#J_UP | J_FIRE
        BEQ  .lr
        CALLR bk_cur2t
        LD   [IO:BK_R]
        ADD  A,#1
        AND  A,#3
        ST   [IO:BK_TR]
        CALLR bk_try
        BNE  .lr
        LD   [IO:BK_X]              ; against the wall or a block: one column left, then one right
        SUB  A,#1
        ST   [IO:BK_TX]
        CALLR bk_try
        BNE  .lr
        LD   [IO:BK_X]
        ADD  A,#1
        ST   [IO:BK_TX]
        CALLR bk_try
.lr:    LD   [IO:G_JOY]
        AND  A,#J_LEFT | J_RIGHT
        BEQ  .dn
        LD   [IO:G_JOYP]
        AND  A,#J_LEFT | J_RIGHT
        BEQ  .held
        ST   [IO:BK_MDIR]           ; the button pressed now moves the piece (left if both)
        LDI  A,#12
        ST   [IO:BK_RPT]
        BRA  .mv
.held:  LD   [IO:G_JOY]
        AND  A,[IO:BK_MDIR]
        AND  A,#J_LEFT | J_RIGHT
        BNE  .rpt                   ; the button pressed last is still down: it repeats
        LD   [IO:G_JOY]             ; it was let go: the other one, held from before, repeats
        AND  A,#J_LEFT | J_RIGHT
        ST   [IO:BK_MDIR]
.rpt:   LD   [IO:BK_RPT]
        SUB  A,#1
        ST   [IO:BK_RPT]
        BNE  .dn
        LDI  A,#4
        ST   [IO:BK_RPT]
.mv:    CALLR bk_cur2t
        LD   [IO:BK_MDIR]
        AND  A,#J_LEFT
        BEQ  .right
        LD   [IO:BK_X]
        SUB  A,#1
        BRA  .go
.right: LD   [IO:BK_X]
        ADD  A,#1
.go:    ST   [IO:BK_TX]
        CALLR bk_try
.dn:    LD   [IO:G_JOY]
        AND  A,#J_DOWN
        BEQ  .grav
        LD   [IO:G_FRAME]
        AND  A,#1
        BEQ  .fall
.grav:  LD   [IO:BK_FALL]
        SUB  A,#1
        ST   [IO:BK_FALL]
        BEQ  .fall
        LDI  A,#0
        RET
.fall:  LD   [IO:BK_SPEED]
        ST   [IO:BK_FALL]
        CALLR bk_cur2t
        LD   [IO:BK_Y]
        ADD  A,#1
        ST   [IO:BK_TY]
        CALLR bk_try
        BEQ  .lock
        LDI  A,#0
        RET
.lock:  JMPF bk_lock

; ---- bk_lock: the piece stays: into the board, full rows removed and counted, next piece.
;      A = 1 (Z = 0) if the next piece does not fit.
bk_lock:
        CALLR bk_place
        LDI  A,#T_LOCK
        LDI  R0,#2
        CALLR bk_tone
        CALLR bk_lines
        LD   [IO:BK_CLR]
        BEQ  .next
        CALLR bk_score
        CALLR bk_redraw
.next:  JMPF bk_spawn

; ---- bk_tone: g_tone, but silent in the attract mode. Clobbers A.
bk_tone:
        TSTV [IO:BK_DEMO]
        BNE  .x
        JMPF g_tone
.x:     RET

; ---- bk_rowy: Y = BK_BOARD + R2 * 16 (R2 < 32). Clobbers A.
bk_rowy:
        TRA  R2
        SWAP A
        AND  A,#0xF0
        TAR  YL
        TRA  R2
        SWAP A
        AND  A,#0x0F
        ADD  A,#hi(BK_BOARD)
        TAR  YH
        RET

; ---- bk_lines: remove every full row (top to bottom: a row that moves down was already checked);
;      BK_CLR = their number. Clobbers A, R0-R2, X, Y.
bk_lines:
        LDI  A,#0
        ST   [IO:BK_CLR]
        LDI  R2,#0
.row:   CALLR bk_rowy
        LDI  R1,#BK_W
.c:     LD   [Y+]
        BEQ  .nf
        DECR R1
        BNE  .c
        CALLR bk_drop
        LD   [IO:BK_CLR]
        ADD  A,#1
        ST   [IO:BK_CLR]
.nf:    INCR R2
        TRA  R2
        CMP  A,#BK_H
        BNE  .row
        RET

; ---- bk_drop: remove board row R2: the rows above move down one, row 0 is empty. Keeps R2.
;      Clobbers A, R0, R1, X, Y.
bk_drop:
        PUSH R2
.lp:    TRA  R2
        BEQ  .top
        CALLR bk_rowy
        MOV  XL,YL                  ; X = row r
        MOV  XH,YH
        TRA  YL                     ; Y = row r - 1
        SUB  A,#16
        TAR  YL
        TRA  YH
        SBC  A,#0
        TAR  YH
        LDI  R1,#BK_W
.cp:    LD   [Y+]
        ST   [X+]
        DECR R1
        BNE  .cp
        DECR R2
        BRA  .lp
.top:   LDP  Y,#BK_BOARD
        LDI  R0,#0
        LDI  R1,#BK_W
.z:     ST   R0,[Y+]
        DECR R1
        BNE  .z
        POP  R2
        RET

; ---- bk_redraw: the whole board on the screen (after rows were removed). Clobbers A, R1-R3, Y.
bk_redraw:
        LDI  R2,#0
.row:   PUSH R2
        TRA  R2
        ADD  A,#BK_ROW0
        TAR  R2
        LDI  R3,#BK_COL0
        CALLR g_vat
        POP  R2
        CALLR bk_rowy
        LDI  R1,#BK_W
.c:     LD   [Y+]                   ; VADDR runs on along the row
        VD
        DECR R1
        BNE  .c
        INCR R2
        TRA  R2
        CMP  A,#BK_H
        BNE  .row
        RET

; ---- bk_score: BK_CLR rows removed: sound, points (BK_PTS hundreds times the level), rows, level.
bk_score:
        LDI  A,#T_LINE
        LDI  R0,#12
        CALLR bk_tone
        LD   [IO:BK_LVL]
        ST   [IO:BK_CNT]
.pts:   LDP  Y,#BK_PTS
        LD   [IO:BK_CLR]
        ADDP Y
        LD   [Y]
        LDI  R0,#G_SCORE + 3        ; hundreds digit
        LDI  R1,#G_SCORE
        CALLR g_addd
        LD   [IO:BK_CNT]
        SUB  A,#1
        ST   [IO:BK_CNT]
        BNE  .pts
.ln:    LDI  A,#1
        LDI  R0,#BK_LINES + 2
        LDI  R1,#BK_LINES
        CALLR g_addd
        LD   [IO:BK_LTEN]
        ADD  A,#1
        ST   [IO:BK_LTEN]
        CMP  A,#10
        BNE  .nl
        LDI  A,#0
        ST   [IO:BK_LTEN]
        LD   [IO:BK_LVL]
        CMP  A,#9
        BEQ  .nl
        ADD  A,#1
        ST   [IO:BK_LVL]
        CALLR bk_speed
.nl:    LD   [IO:BK_CLR]
        SUB  A,#1
        ST   [IO:BK_CLR]
        BNE  .ln
        JMPF bk_pnum

; ---- bk_dctl: attract mode: the buttons for this frame in G_JOY / G_JOYP: turn to rotation BK_DR, then
;      move to column BK_DX (a press every 4 frames, so visitors can follow), then hold down.
bk_dctl:
        LD   [IO:BK_R]
        CMP  A,[IO:BK_DR]
        BEQ  .col
        LD   [IO:G_FRAME]
        AND  A,#3
        BNE  .none
        LDI  A,#J_UP
        BRA  .set
.col:   LD   [IO:BK_X]
        CMP  A,[IO:BK_DX]
        BEQ  .down
        LD   [IO:G_FRAME]
        AND  A,#3
        BNE  .none
        LD   [IO:BK_X]              ; columns -2..9: compare them plus 2
        ADD  A,#2
        ST   [IO:BK_TT]
        LD   [IO:BK_DX]
        ADD  A,#2
        CMP  A,[IO:BK_TT]
        LDI  A,#J_RIGHT             ; LDI A keeps C
        BCS  .set
        LDI  A,#J_LEFT
.set:   ST   [IO:G_JOY]
        ST   [IO:G_JOYP]
        RET
.down:  LDI  A,#J_DOWN
        ST   [IO:G_JOY]
        LDI  A,#0
        ST   [IO:G_JOYP]
        RET
.none:  LDI  A,#0
        ST   [IO:G_JOY]
        ST   [IO:G_JOYP]
        RET

; ---- bk_ai: attract mode: the place for a new piece (BK_DR, BK_DX). For every rotation and column, the
;      row where the piece would land if dropped straight down comes from the column heights; the place
;      with the largest sum of cell rows (the deepest) wins, the first one on a tie.
;      Clobbers A, R0-R3, X, Y and the trial position.
bk_ai:  LDI  XH,#hi(G_FAST)         ; heights: BK_H, then the topmost filled row of each column
        LDI  XL,#BK_HGT
        LDI  R0,#BK_H
        LDI  R1,#BK_W
.h0:    ST   R0,[X+]
        DECR R1
        BNE  .h0
        LDI  R2,#BK_H - 1           ; from the bottom row up: the last filled cell seen is the top one
.hr:    CALLR bk_rowy
        LDI  XH,#hi(G_FAST)
        LDI  XL,#BK_HGT
        LDI  R1,#BK_W
.hc:    LD   [Y+]
        BEQ  .he
        ST   R2,[X]
.he:    INC  X
        DECR R1
        BNE  .hc
        DECR R2
        BPL  .hr
        LDI  A,#0
        ST   [IO:BK_BEST]
        ST   [IO:BK_TY]
        ST   [IO:BK_AR]
        LD   [IO:BK_R]
        ST   [IO:BK_DR]
        LD   [IO:BK_X]
        ST   [IO:BK_DX]
        LD   [IO:BK_P]
        ST   [IO:BK_TP]
.rot:   LDI  A,#0xFE
        ST   [IO:BK_AX]
.x:     LD   [IO:BK_AR]
        ST   [IO:BK_TR]
        LD   [IO:BK_AX]
        ST   [IO:BK_TX]
        CALLR bk_tab
        LDI  A,#0
        ST   [IO:BK_SDR]
        LDI  R1,#0xFF               ; lowest q = height + 7 - cell row over the four cells
        LDI  R0,#4
.cell:  CALLR bk_cell               ; R2 = cell row (BK_TY = 0), R3 = column
        TRA  R3
        CMP  A,#BK_W
        BHS  .skip
        TRA  R2
        ADD  A,[IO:BK_SDR]
        ST   [IO:BK_SDR]
        LDI  XH,#hi(G_FAST)
        TRA  R3
        ADD  A,#BK_HGT
        TAR  XL
        LD   [X]
        ADD  A,#7
        SUB  A,R2
        CMP  A,R1
        BHS  .nmin
        TAR  R1
.nmin:  DECR R0
        BNE  .cell
        TRA  R1                     ; landing row of the box = q - 8
        CMP  A,#8
        BLO  .skip                  ; it would stick out at the top
        SHL
        SHL
        ADD  A,[IO:BK_SDR]          ; 4 q + sum of cell rows = sum of the landing rows + 32
        CMP  A,[IO:BK_BEST]
        BLO  .skip
        BEQ  .skip
        ST   [IO:BK_BEST]
        LD   [IO:BK_AR]
        ST   [IO:BK_DR]
        LD   [IO:BK_AX]
        ST   [IO:BK_DX]
.skip:  LD   [IO:BK_AX]
        ADD  A,#1
        ST   [IO:BK_AX]
        CMP  A,#BK_W
        BNE  .x
        LD   [IO:BK_AR]
        ADD  A,#1
        ST   [IO:BK_AR]
        CMP  A,#4
        BNE  .rot
        RET

; ---- data
BK_TEXTS:                           ; row, column, attribute, text (g_texts)
        DB 1, 13, A_BTITLE, "FALLING BLOCKS", 0
        DB 5, 28, A_TEXT, "NEXT", 0
        DB 11, 28, A_TEXT, "SCORE", 0
        DB 14, 28, A_TEXT, "LINES", 0
        DB 17, 28, A_TEXT, "LEVEL", 0
        DB 20, 28, A_TEXT, "HI", 0
        DB 7, 1, A_HELP, "LEFT RIGHT", 0
        DB 8, 2, A_HELP, "MOVE", 0
        DB 10, 1, A_HELP, "UP OR FIRE", 0
        DB 11, 2, A_HELP, "TURN", 0
        DB 13, 1, A_HELP, "DOWN", 0
        DB 14, 2, A_HELP, "DROP", 0
        DB 0xFF
BK_SPDT:  DB 0, 30, 26, 22, 18, 14, 11, 8, 6, 4     ; frames per row for levels 1-9 (index 0 unused)
BK_PTS:   DB 0, 1, 3, 5, 8                          ; hundreds of points for 1-4 rows at once (times the level)
BK_COLS:  DB 0xC0, 0x90, 0xA0, 0xE0, 0xD0, 0xB0, 0x60   ; background colour of pieces 0-6 (foreground 0: shadow)
BK_PIECES:                          ; 7 pieces x 4 rotations x 4 cells, cell = row * 4 + column in the 4 x 4 box
        DB 4, 5, 6, 7,     2, 6, 10, 14,  8, 9, 10, 11,  1, 5, 9, 13    ; 0: four in a line
        DB 1, 2, 5, 6,     1, 2, 5, 6,    1, 2, 5, 6,    1, 2, 5, 6     ; 1: square
        DB 1, 4, 5, 6,     1, 5, 6, 9,    4, 5, 6, 9,    1, 4, 5, 9     ; 2: T shape
        DB 1, 2, 4, 5,     1, 5, 6, 10,   5, 6, 8, 9,    0, 4, 5, 9     ; 3: S shape
        DB 0, 1, 5, 6,     2, 5, 6, 9,    4, 5, 9, 10,   1, 4, 5, 8     ; 4: Z shape
        DB 0, 4, 5, 6,     1, 2, 5, 9,    4, 5, 6, 10,   1, 5, 8, 9     ; 5: J shape
        DB 2, 4, 5, 6,     1, 5, 9, 10,   4, 5, 6, 8,    0, 1, 5, 9     ; 6: L shape
        ALIGN 2
