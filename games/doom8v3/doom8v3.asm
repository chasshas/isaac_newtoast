; =====================================================================
; DOOM8 v3 - textured Doom-style shooter for Isaac Newtoast (ISA rev 4, no ISA change)
;
; HARDWARE CONTRACT (exhibition 1; ported 2026-12-06, DL-029): a 32 KB program ROM image (DL-028) that runs from
; RESET with RAM in any state.
;   Ports (IO page 0xFF00+k, DL-007): VADDR_L 0x00, VADDR_H 0x01, VDATA 0x02 (VADDR auto-increments after each write),
;   VCTRL 0x03 (b0 display enable, b2 palette mode, others written 0), STATUS 0x07 (b2 VBLANK, b7 BUSY: polled
;   before every write to ports 0-3, DL-013), JOY 0x0A and JOY2 0x0D (b0 up b1 down b2 left b3 right b4 fire,
;   active low, b5-b7 read 1), SOUND 0x0B (b1 = tone on, cleared by RESET, DL-032; b0 beeper not used), TONE 0x0C
;   (reload value N, f = 15625 / (2 (256 - N)) Hz). The tone is on only in a frame with a sound event (DL-032).
;   Video address layout (DL-013): characters row x 64 + col, attributes 0x0800 + row x 64 + col (b3-0 foreground,
;   b7-4 background, DL-022), ROWOFF 0x1000, COLOFF 0x1001, FONTPAGE 0x1002, PALBANK 0x1003, palette 0x2000
;   (RGB332), font 0x8000 + page x 2048 + char x 8 + line (bit 7 = leftmost pixel). The screen shows 40 x 30 cells.
;   The game uses VRAM rows 0-18, columns 0-39; ROWOFF = 27 puts them on screen rows 5-23. Font page 0 only.
;   Colours are fixed per screen region (attributes written once at boot): one colour for the view, the status bar
;   per cell (digits red, face skin, key blue). The view is monochrome, as before.
;   Input: panel 1 = move / turn / fire; panel 2 = strafe left / right, fire = use (doors; also the strafe
;   modifier for panel 1 left / right), up / down = weapon switch (`readjoy` maps both panels onto the INP bits).
;   Walking forward into a door or the exit switch uses it too (`bump`), so panel 1 alone finishes a map
;   (DL-029 owner review 2026-12-07, item 3).
; No HLT: after the death screen and after the last map's intermission the game restarts at RESET (`reset`: stack,
;   call page, variables, video set-up, E1M1 with a new game state), so no RESET is needed between visitors
;   (DL-029 owner review 2026-12-07, item 5).
; Screen: 40 x 16 view cells (20 ray columns, 2 cells each, 90 degree field of view) + 3 status-bar rows.
;   Glyph 0 = blank, 255 unused.
; Player: position 8.8 fixed point per axis (high byte = map cell), 64 facing angles (0 = east, +1 = turn right).
; Walls: DDA ray cast per column with per-angle-per-column tables (ray dir, delta dist), perpendicular distance
;   in 1/8 cell (camera-plane method, no fisheye), wall glyph = texture(cell type, u, v, shade).
; Memory: code and tables in ROM below 0x8000; the call page (stdlib + qmul, assembled at 0x8000) is kept in ROM at
;   CP_IMG (filled by build_v3.py) and copied to RAM at boot.
; =====================================================================
        INCLUDE "../../lib/stdlib.asm"

        INCLUDE "glyphs.inc"
STATUS  EQU 0x07
VADDR_L EQU 0x00
VADDR_H EQU 0x01
VDATA   EQU 0x02
VCTRL   EQU 0x03
JOY     EQU 0x0A
SOUND   EQU 0x0B
TONE    EQU 0x0C
JOY2    EQU 0x0D
NCOL    EQU 20                  ; ray columns (2 cells each): 40 visible cells
VIEWW   EQU 40                  ; visible width in cells
ROWOFF0 EQU 27                  ; ROWOFF: VRAM row 0 on screen row 5 (19 game rows centred on 30)
SOUND_ON EQU 2                  ; SOUND b1: tone on (DL-032); SOUND = 0 switches the tone off
TIMEFPS EQU 44                  ; intermission TIME: frames per second (average at 4 MHz, run_doom8v3.py)

; ---- memory map
RAYT_ORG EQU 0x4000         ; 64 angles x 128 B: per column (rdx, rdy, ddx, ddy)
SQ_ORG   EQU 0x6000         ; quarter squares: SQLO (512 B), SQHI (512 B)
MISC_ORG EQU 0x6400
COLE    EQU 0x8200          ; even rows: (hh, glyph) per ray
COLO    EQU 0x8240          ; odd rows
DEPTH   EQU 0x8280          ; wall distance per ray (1/8 cell)
IDB     EQU 0x82A0          ; thing id per screen column (0xFF none), 64 bytes
DOORS   EQU 0x82E0          ; 4 x (cell, timer)
MAPR    EQU 0x8300          ; current map 16 x 16 (0 floor, 1-7 wall/texture ids)
MAPHI   EQU 0x83
THG     EQU 0x8400          ; things: 24 x 16 bytes
NTHG    EQU 24
FB      EQU 0xA000          ; frame buffer 64 x 19
SHADOW  EQU 0xA500          ; what the card shows

; ---- fast page variables (IO:k, k >= 0x20; 0xF0-0xFF is the library's)
PXL     EQU 0x20
PXH     EQU 0x21
PYL     EQU 0x22
PYH     EQU 0x23
ANG     EQU 0x24
HP      EQU 0x25
AMMO    EQU 0x26
SHELLS  EQU 0x27
KEYS    EQU 0x28
WEAP    EQU 0x29            ; 0 pistol, 1 shotgun
HAVESG  EQU 0x2A
STATE   EQU 0x2B            ; 0 play, 1 exit pressed, 2 dead, 3 game won
LEVEL   EQU 0x2C
FRAMEL  EQU 0x2D            ; tic counter since level start (16 bit)
FRAMEH  EQU 0x2E
WEAPT   EQU 0x2F
INP     EQU 0x30
SND     EQU 0x31
KILLS   EQU 0x32
TKILLS  EQU 0x33
PICKED  EQU 0x34
TITEMS  EQU 0x35
FACET   EQU 0x36
GRINT   EQU 0x37
BOB     EQU 0x38
MOVED   EQU 0x39
GTABHI  EQU 0x3A
COLN    EQU 0x3B
RDX     EQU 0x3C
RDY     EQU 0x3D
DDX     EQU 0x3E
DDY     EQU 0x3F
STEPX   EQU 0x40
STEPY   EQU 0x41
SX      EQU 0x42
SY      EQU 0x43
TT      EQU 0x44
SIDE    EQU 0x45
CELL    EQU 0x46
BASE    EQU 0x47
SLQ     EQU 0x48
FILL    EQU 0x49
FONTSET EQU 0x4A            ; 1/2 = level wall set, 3 = text set (for the host's display tint only)
T1      EQU 0x50
T2      EQU 0x51
T3      EQU 0x52
T4      EQU 0x53
T5      EQU 0x54
T6      EQU 0x55
T7      EQU 0x56
T8      EQU 0x57
O_K     EQU 0x58            ; working copy of one thing record (objload / objsave)
O_X     EQU 0x59
O_Y     EQU 0x5A
O_ST    EQU 0x5B
O_TM    EQU 0x5C
O_HP    EQU 0x5D            ; imp hit points / fireball vx
O_VY    EQU 0x5E            ; imp cooldown / fireball vy
O_AUX   EQU 0x5F            ; imp: bit 0 awake
O_DEP   EQU 0x60
O_SX    EQU 0x61            ; screen x + 32 (0xFF = not visible)
O_SC    EQU 0x62
O_BOT   EQU 0x63
O_FR    EQU 0x64            ; animation frame to draw
O_15    EQU 0x65
O_16    EQU 0x66
O_17    EQU 0x67
CURL    EQU 0x68            ; address of the current thing record
CURH    EQU 0x69
PXW     EQU 0x6A            ; player position in 1/8 cell (0..127)
PYW     EQU 0x6B
CS      EQU 0x6C            ; cos / sin of the facing angle (x64)
SN      EQU 0x6D
NVIS    EQU 0x6E            ; number of visible things
SPXL    EQU 0x6F            ; sprite left column (signed)
SPYT    EQU 0x70            ; sprite top row (signed)
SPW     EQU 0x71
SPH     EQU 0x72
SPZ     EQU 0x73            ; depth for wall test (0xFF = no test)
CURID   EQU 0x74            ; thing id for the column id buffer (0xFF none)
ROWC    EQU 0x75
COLC    EQU 0x76
PASS    EQU 0x77
INPP    EQU 0x78            ; previous input (edge detection)
BUMPC   EQU 0x79            ; map cell that blocked this frame's forward move (0 = none)
BUMPP   EQU 0x7A            ; the same for the previous frame (locked-door sound once per contact)
HUDF    EQU 0x88            ; face index
MSG     EQU 0x89
DOORN   EQU 0x8A
TMP1    EQU 0x90
TMP2    EQU 0x91
TMP3    EQU 0x92
TMP4    EQU 0x93
FX      EQU 0x94
FY      EQU 0x95
DAMG    EQU 0x96
DTIME   EQU 0x97
NPEL    EQU 0x98
PBASE   EQU 0x99
WAITC   EQU 0x9A
TMP5    EQU 0x9B
TMP6    EQU 0x9C
TMP7    EQU 0x9D
TMP8    EQU 0x9E
HUDK0   EQU 0x80
HUDK1   EQU 0x81
HUDK2   EQU 0x82
HUDK3   EQU 0x83
HUDK4   EQU 0x84
HUDK5   EQU 0x85
VISL    EQU 0x8590          ; visible thing ids (RAM)
; sounds: TONE reload values N (f = 15625 / (2 (256 - N)) Hz); same pitch order as the earlier period bytes p,
; N = 256 - p / 4 (PROPOSED, DL-029). SND = 0 means no sound this frame (every N below is non-zero)
SOUND_PISTOL EQU 246            ; 781 Hz
SOUND_SHOTGUN EQU 234           ; 355 Hz
SOUND_SIGHT EQU 218             ; 206 Hz
SOUND_FIRE EQU 250              ; 1302 Hz
SOUND_PAIN EQU 226              ; 260 Hz
SOUND_DOOR EQU 206              ; 156 Hz
SOUND_PICKUP EQU 241            ; 521 Hz
SOUND_DENY EQU 198              ; 135 Hz
SOUND_DEATH EQU 214             ; 186 Hz

MACRO WAITB
.wb\@:  LD   [IO:STATUS]
        BMI  .wb\@
ENDM
MACRO CALLR t
        LDI  XH,#hi(t)
        LDI  XL,#lo(t)
        CALL X
ENDM

        ORG 0x0000
reset:  LDP  X,#0xFEFF
        MOV  SP,X
        JMPF main

; ---- call page helper: qmul  R3:R2 = R0 * R1 (unsigned), quarter-square tables. Clobbers A, X, R0, R1.
        ORG sl_end
qmul:   TRA  R0
        ADD  A,R1
        TAR  XL
        LDI  XH,#hi(SQLO)
        BCC  .nc
        LDI  XH,#hi(SQLO) + 1
.nc:    LD   R2,[X]
        TRA  XH
        ADD  A,#2
        TAR  XH
        LD   R3,[X]
        TRA  R0
        SUB  A,R1
        BCS  .pos
        XOR  A,#0xFF
        ADD  A,#1
.pos:   TAR  XL
        LDI  XH,#hi(SQLO)
        LD   R0,[X]
        LDI  XH,#hi(SQLO) + 2
        LD   R1,[X]
        TRA  R2
        SUB  A,R0
        TAR  R2
        TRA  R3
        SBC  A,R1
        TAR  R3
        RET
cp_end:

; ================================================================= main
        ORG 0x0100
main:
        LDP  X,#CP_IMG           ; call page: ROM copy -> RAM 0x8000-0x80FF (RAM is not initialised at power-on)
        LDP  Y,#0x8000
        LDI  R0,#0
.cp:    LD   [X+]
        ST   [Y+]
        DECR R0
        BNE  .cp
        LDP  Y,#0xFF20           ; fast page 0xFF20-0xFFEF = 0 (game variables)
        LDI  R0,#0xD0
.cl:    LDI  A,#0
        ST   [Y+]
        DECR R0
        BNE  .cl
        CALLP sl_init
        CALLR vinit              ; display off, registers, palette, characters and attributes
start_level_ldi:
        LDI  A,#1
        ST   [IO:LEVEL]
        LDI  A,#100
        ST   [IO:HP]
        LDI  A,#50
        ST   [IO:AMMO]
        LDI  A,#0
        ST   [IO:SHELLS]
        ST   [IO:HAVESG]
        ST   [IO:KEYS]
        ST   [IO:WEAP]
        ST   [IO:STATE]
        LDP  Y,#FONT_B
        LDI  R0,#B_FIRST
        LDI  R1,#B_GLYPHS
        CALLR upload_font
        CALLR loadlevel
        WAITB                    ; font and palette are loaded: display on (DL-013)
        LDI  A,#1
        ST   [IO:VCTRL]
.frame:
        CALLR frame
        LD   [IO:STATE]
        BEQF .frame
        CMP  A,#2
        BEQF .dead
        CALLR intermission       ; level complete (state 1)
        LD   [IO:LEVEL]
        CMP  A,#2
        BCSF .won
        ADD  A,#1
        ST   [IO:LEVEL]
        CALLR loadlevel
        JMPF .frame
.won:   JMPF reset               ; last map done: a new game at E1M1 (no HLT, owner review 2026-12-07)
.dead:  LD   [IO:DTIME]          ; keep rendering the dead face for a moment, then the death screen
        ADD  A,#1
        ST   [IO:DTIME]
        CMP  A,#14
        BCCF .frame
        CALLR deathscreen
        JMPF reset               ; a new game at E1M1, as after RESET (no HLT, owner review 2026-12-07)

        INCLUDE "engine.inc"
        INCLUDE "engine2.inc"
        INCLUDE "engine3.inc"
        INCLUDE "engine4.inc"
        INCLUDE "engine5.inc"
        INCLUDE "tables.inc"
        INCLUDE "sprites.inc"
        INCLUDE "levels.inc"
        ALIGN 8
        INCLUDE "font.inc"
        ALIGN 256
CP_IMG: DS 256                   ; ROM copy of the call page 0x8000-0x80FF, filled by build_v3.py
rom_end:
