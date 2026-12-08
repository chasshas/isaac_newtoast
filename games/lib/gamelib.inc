; =====================================================================================================
; Shared routines of the system ROM games (PROPOSED, DL-037): frame tick, input, cells and text, decimal
; digits, random numbers, tone. Included by rom/system.asm after the monitor; uses its macros (CALLR, VW,
; VD, VA), routines (vinit, fill2k, warm) and constants (ports, V_ATTR, V_FONT).
;
; Contract used (DL-007 / DL-013 / DL-020 / DL-022 / DL-032): STATUS b2 VBLANK and b7 BUSY (waited for
; before every write to ports 0-3); JOY / JOY2 active low (b0 up, b1 down, b2 left, b3 right, b4 fire,
; b5-b7 read 1); SOUND b1 = tone on, written only after TONE; KROW / KCOL for the Esc key.
; Screen: ROWOFF = COLOFF = 0 (vinit), so cell (row r, column c) is character r * 64 + c and attribute
; 0x0800 + r * 64 + c. g_init fills every character with glyph 1 (a block with a one-pixel shadow on its
; right and bottom edge) and every attribute with 0x00, so a game draws a block by its attribute alone:
; background = the block's colour, foreground 0 = black shadow; attribute 0x00 = an empty black cell.
; Fast page used here: [IO:0x20-0x3F]; the games use 0x40-0x9F. The monitor's 0xDC-0xEF are not touched.
; Calls: CALLR clobbers X, so no routine takes an argument in X.
; =====================================================================================================

P_JOY     EQU 0x0A
P_TONE    EQU 0x0C
P_JOY2    EQU 0x0D
ST_VBLANK EQU 0x04
J_UP      EQU 0x01              ; G_JOY / G_JOYP bits: active high, both panels together
J_DOWN    EQU 0x02
J_LEFT    EQU 0x04
J_RIGHT   EQU 0x08
J_FIRE    EQU 0x10
ESC_ROW   EQU 0x7F              ; KROW value: row 7 low (Esc = row 7, column 3 in the PROPOSED key map, DL-026)
ESC_COL   EQU 0x08              ; KCOL bit of column 3 (0 = down)
GL_BLOCK  EQU 0x01              ; glyphs written by g_init into font page 0 (0x01-0x1F are blank in the ROM font)
GL_BALL   EQU 0x02
A_TEXT    EQU 0x0F              ; white on black
A_MSG     EQU 0x0E              ; yellow on black
A_WARN    EQU 0x0C              ; light red on black

G_JOY     EQU 0x20              ; buttons down this frame
G_JOYP    EQU 0x21              ; buttons pressed this frame (down now, up in the frame before)
G_FRAME   EQU 0x22              ; frame counter (60 Hz)
G_SNDT    EQU 0x23              ; frames left of the current tone, 0 = off
G_RNDL    EQU 0x24              ; random generator state (16-bit Galois LFSR, never 0)
G_RNDH    EQU 0x25
G_ATTR    EQU 0x26              ; attribute for g_cellc, g_putch, g_puts, g_hline
G_T0      EQU 0x27
G_T1      EQU 0x28
G_T2      EQU 0x29
G_CNT     EQU 0x2A
G_RCNT    EQU 0x2B              ; g_rand: clocks left
G_SCORE   EQU 0x30              ; score: 6 decimal digits, most significant first (0x30-0x35)
G_HI      EQU 0x36              ; best score since the game was started from the monitor (0x36-0x3B)
G_FAST    EQU 0xFF00            ; [IO:k] for k >= 0x20 is RAM 0xFF00 + k: pointer address of the fast page

; ---- g_init: the game screen: the monitor's video set-up (font, palette, registers), glyphs 1 and 2, every
;      character glyph 1 and every attribute 0x00 (black), display on; tone off, no button counts as new.
;      Clobbers A, R0-R3, Y.
g_init: CALLR vinit
        LDI  A,#0
        VW
        ST   [IO:P_VCTRL]          ; display off: the fills below run at blanking speed
        LDI  R0,#lo(V_FONT + 8 * GL_BLOCK)
        LDI  R1,#hi(V_FONT + 8 * GL_BLOCK)
        VA
        LDP  Y,#G_GLYPHS
        LDI  R2,#G_GLYPHS_END - G_GLYPHS
.gl:    LD   [Y+]
        VD
        DECR R2
        BNE  .gl
        LDI  R0,#0
        LDI  R1,#0
        VA
        LDI  A,#GL_BLOCK
        CALLR fill2k                ; characters 0x0000-0x07FF
        LDI  A,#0
        CALLR fill2k                ; attributes 0x0800-0x0FFF (VADDR runs on)
        LDI  A,#1
        VW
        ST   [IO:P_VCTRL]          ; display on, palette bank mode
        LDI  A,#0
        ST   [IO:P_SOUND]
        ST   [IO:G_SNDT]
        ST   [IO:G_JOYP]
        LDI  A,#0x1F                ; a button held from before (the fire that started the game) is not new
        ST   [IO:G_JOY]
        RET

; ---- g_frame: wait for the start of the next vertical blanking (60 Hz tick, DL-005), count G_FRAME, run
;      the tone timer, read both joystick panels (either one plays) into G_JOY / G_JOYP, and leave for the
;      monitor if Esc is down. Clobbers A.
g_frame:
.w1:    LD   [IO:P_STATUS]          ; still in the last blanking: wait for the picture
        AND  A,#ST_VBLANK
        BNE  .w1
.w2:    LD   [IO:P_STATUS]          ; wait for the next blanking
        AND  A,#ST_VBLANK
        BEQ  .w2
        LD   [IO:G_FRAME]
        ADD  A,#1
        ST   [IO:G_FRAME]
        LD   [IO:G_SNDT]
        BEQ  .joy
        SUB  A,#1
        ST   [IO:G_SNDT]
        BNE  .joy
        ST   [IO:P_SOUND]          ; A = 0: tone (and beeper) off
.joy:   LD   [IO:P_JOY]
        AND  A,[IO:P_JOY2]          ; active low: a button down on either panel reads 0
        XOR  A,#0xFF
        AND  A,#0x1F
        ST   [IO:G_T0]
        LD   [IO:G_JOY]
        XOR  A,#0xFF
        AND  A,[IO:G_T0]
        ST   [IO:G_JOYP]
        LD   [IO:G_T0]
        ST   [IO:G_JOY]
        LDI  A,#ESC_ROW
        ST   [IO:P_KROW]
        NOP                         ; columns settle, as in kscan (bench item)
        NOP
        NOP
        NOP
        LD   [IO:P_KCOL]
        ST   [IO:G_T0]
        LDI  A,#0xFF
        ST   [IO:P_KROW]           ; all rows open again
        LD   [IO:G_T0]
        AND  A,#ESC_COL
        BEQ  g_quit
        RET

; ---- g_quit: back to the monitor: sound off, the monitor's video set-up (restores glyphs 1 and 2), prompt.
g_quit: LDI  A,#0
        ST   [IO:P_SOUND]
        CALLR vinit
        JMPF warm

; ---- g_rand: A = next random byte (16-bit Galois LFSR, taps 0xB400, period 65535), clocked 8 times so
;      that every byte is new: one clock per byte would give bytes that share 7 bits with the one before
;      (the next piece would depend on the last one, a ball's column on its row). Clobbers A.
g_rand: LDI  A,#8
        ST   [IO:G_RCNT]
.lp:    LD   [IO:G_RNDH]
        SHR
        ST   [IO:G_RNDH]
        LD   [IO:G_RNDL]
        ROR
        ST   [IO:G_RNDL]
        BCC  .n
        LD   [IO:G_RNDH]
        XOR  A,#0xB4
        ST   [IO:G_RNDH]
.n:     LD   [IO:G_RCNT]
        SUB  A,#1
        ST   [IO:G_RCNT]
        BNE  .lp
        LD   [IO:G_RNDL]
        RET

; ---- g_seed: mix the frame counter into the generator when a player starts a game (DL-005); the high
;      byte gets b6 set, so the state is never 0. Clobbers A.
g_seed: LD   [IO:G_FRAME]
        XOR  A,[IO:G_RNDL]
        ST   [IO:G_RNDL]
        LD   [IO:G_RNDH]
        OR   A,#0x40
        ST   [IO:G_RNDH]
        RET

; ---- g_vch / g_vat: VADDR = character (g_vch) or attribute (g_vat) address of row R2, column R3.
;      Clobbers A.
g_vch:  LDI  A,#0
        BRA  g_va
g_vat:  LDI  A,#hi(V_ATTR)
g_va:   ST   [IO:G_T1]
        TRA  R2
        AND  A,#3
        SWAP A
        SHL
        SHL                         ; (row & 3) << 6
        OR   A,R3
        VW
        ST   [IO:P_VADDR_L]
        TRA  R2
        SHR
        SHR                         ; row >> 2
        OR   A,[IO:G_T1]
        VW
        ST   [IO:P_VADDR_H]
        RET

; ---- g_attr: A = attribute of cell (R2, R3). Clobbers A.
g_attr: ST   [IO:G_T2]
        CALLR g_vat
        LD   [IO:G_T2]
        VD
        RET

; ---- g_cellc: A = character of cell (R2, R3), attribute G_ATTR. Clobbers A.
g_cellc:
        ST   [IO:G_T2]
        CALLR g_vch
        LD   [IO:G_T2]
        VD
        CALLR g_vat
        LD   [IO:G_ATTR]
        VD
        RET

; ---- g_putch: g_cellc, then R3 + 1. Clobbers A.
g_putch:
        CALLR g_cellc
        INCR R3
        RET

; ---- g_puts: the 0-terminated string at Y from cell (R2, R3), attribute G_ATTR; R3 and Y end after it.
;      Clobbers A.
g_puts: LD   [Y+]
        BEQ  .x
        CALLR g_putch
        BRA  g_puts
.x:     RET

; ---- g_texts: the records at Y (row, column, attribute, 0-terminated string) up to a row of 0xFF.
;      Clobbers A, R2, R3, Y.
g_texts:
        LD   [Y+]
        CMP  A,#0xFF
        BEQ  .x
        TAR  R2
        LD   R3,[Y+]
        LD   [Y+]
        ST   [IO:G_ATTR]
        CALLR g_puts
        BRA  g_texts
.x:     RET

; ---- g_hline: attribute G_ATTR in R0 cells from (R2, R3) to the right. Clobbers A, R0.
g_hline:
        CALLR g_vat
.lp:    LD   [IO:G_ATTR]
        VD
        DECR R0
        BNE  .lp
        RET

; ---- g_pdig: R0 digits (values 0-9) from Y (a fast-page address G_FAST + k) as characters from (R2, R3),
;      attribute G_ATTR. Clobbers A, R0, Y; R3 ends after the digits.
g_pdig: LD   [Y+]
        ADD  A,#'0'
        CALLR g_putch
        DECR R0
        BNE  g_pdig
        RET

; ---- g_zdig: R0 bytes from Y = 0. Clobbers A, R0, R1, Y.
g_zdig: LDI  R1,#0
.lp:    ST   R1,[Y+]
        DECR R0
        BNE  .lp
        RET

; ---- g_addd: add A (0-9) to a decimal number in the fast page: R0 = k of its last digit, R1 = k of its
;      first digit; carries run to the left, out of the first digit it wraps. Clobbers A, R0, X.
g_addd: ST   [IO:G_T0]
        LDI  XH,#hi(G_FAST)
.lp:    TRA  R0
        TAR  XL
        LD   [X]
        ADD  A,[IO:G_T0]
        CMP  A,#10
        BLO  .st
        SUB  A,#10
        ST   [X]
        LDI  A,#1
        ST   [IO:G_T0]
        TRA  R0
        CMP  A,R1
        BEQ  .x
        SUB  A,#1
        TAR  R0
        BRA  .lp
.st:    ST   [X]
.x:     RET

; ---- g_hiupd: G_HI = G_SCORE if the score is higher. Clobbers A, R0, X, Y.
g_hiupd:
        LDP  Y,#G_FAST + G_SCORE
        LDP  X,#G_FAST + G_HI
        LDI  R0,#6
.cmp:   LD   [Y+]
        CMP  A,[X+]
        BNE  .diff
        DECR R0
        BNE  .cmp
        RET                         ; equal
.diff:  BCC  .x                     ; the first different digit is lower: keep G_HI
        LDP  Y,#G_FAST + G_SCORE
        LDP  X,#G_FAST + G_HI
        LDI  R0,#6
.cp:    LD   [Y+]
        ST   [X+]
        DECR R0
        BNE  .cp
.x:     RET

; ---- g_tone: A = TONE reload value N (f = 15625 / (2 (256 - N)) Hz, DL-020), R0 = frames; TONE is
;      written before the tone is switched on (SOUND b1, DL-032); g_frame switches it off. Clobbers A.
g_tone: ST   [IO:P_TONE]
        TRA  R0
        ST   [IO:G_SNDT]
        LDI  A,#2
        ST   [IO:P_SOUND]
        RET

; ---- g_blink: "PRESS FIRE TO PLAY" at (R2, R3), shown 32 frames and hidden 32 (attract mode).
;      Clobbers A, R3, Y.
g_blink:
        LD   [IO:G_FRAME]
        AND  A,#31
        BNE  .x
        LDI  A,#A_MSG
        ST   [IO:G_ATTR]
        LD   [IO:G_FRAME]
        AND  A,#32
        BNE  .on
        LDI  A,#0                   ; black on black: hidden
        ST   [IO:G_ATTR]
.on:    LDP  Y,#G_S_FIRE
        JMPF g_puts
.x:     RET

; ---- g_over: "GAME OVER" at (R2, R3), then wait: 4 s, or until fire is pressed after the first second
;      (a button held at the crash does not skip it). A = 1 (Z = 0) if fire ended it, else 0.
;      Clobbers A, R3, Y.
g_over: LDI  A,#A_WARN
        ST   [IO:G_ATTR]
        LDP  Y,#G_S_OVER
        CALLR g_puts
        LDI  A,#0
        ST   [IO:G_CNT]
.w:     CALLR g_frame
        LD   [IO:G_CNT]
        ADD  A,#1
        ST   [IO:G_CNT]
        CMP  A,#240
        BEQ  .t
        CMP  A,#60
        BLO  .w
        LD   [IO:G_JOYP]
        AND  A,#J_FIRE
        BEQ  .w
        LDI  A,#1
        RET
.t:     LDI  A,#0
        RET

; ---- data
G_S_FIRE:  DB "PRESS FIRE TO PLAY", 0
G_S_OVER:  DB "GAME OVER", 0
G_GLYPHS:                           ; font rows, bit 7 = left pixel (DL-022); 1 = foreground
        DB 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0xFF   ; 1: block with a shadow on the right and bottom
        DB 0x00, 0x3C, 0x7E, 0x7E, 0x7E, 0x7E, 0x3C, 0x00   ; 2: ball
G_GLYPHS_END:
        ALIGN 2
