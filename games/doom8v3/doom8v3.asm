; =====================================================================
; DOOM8 v3 - textured Doom-style shooter for Isaac Newtoast (ISA rev 4, no ISA change)
;
; VIDEO CARD MODEL (ASSUMED, DL-006 not final; also documented in run_doom8v3.py):
;   ports (IO page 0xFF00+k): VADDR_L 0x00, VADDR_H 0x01, VDATA 0x02, VCTRL 0x03, JOY 0x05, STATUS 0x07, TONE 0x0C
;   VCTRL b0 = display enable, b3 = select FONT RAM instead of text VRAM for VADDR/VDATA.
;   Text VRAM: 64 x 19 cells, address = y*64 + x, one glyph number (0..255) per cell, no auto-increment.
;   Font RAM: 256 glyphs x 8 bytes, 1 bpp, 8x8 px; address = glyph*8 + row; bit 7 = leftmost pixel.
;     The CPU uploads it (gen_v3.py data) at boot and when the wall set / text set changes. Monochrome: no per-cell colour.
;   JOY: b0 forward b1 back b2 left b3 right b4 fire b5 strafe-modifier/use b6 weapon switch.
;   TONE (ASSUMED port 0x0C): write a period byte, 0 = silence; one write per frame.
; Screen: 64 x 16 view cells (32 ray columns, 2 cells each) + 3 status-bar rows. Glyph 0 = blank, 255 unused.
; Player: position 8.8 fixed point per axis (high byte = map cell), 64 facing angles (0 = east, +1 = turn right).
; Walls: DDA ray cast per column with per-angle-per-column tables (ray dir, delta dist), perpendicular distance
;   in 1/8 cell (camera-plane method, no fisheye), wall glyph = texture(cell type, u, v, shade).
; =====================================================================
        INCLUDE "../../lib/stdlib.asm"

        INCLUDE "glyphs.inc"
STATUS  EQU 0x07
VADDR_L EQU 0x00
VADDR_H EQU 0x01
VDATA   EQU 0x02
VCTRL   EQU 0x03
JOY     EQU 0x05
TONE    EQU 0x0C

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
SOUND_PISTOL EQU 40
SOUND_SHOTGUN EQU 90
SOUND_SIGHT EQU 150
SOUND_FIRE EQU 25
SOUND_PAIN EQU 120
SOUND_DOOR EQU 200
SOUND_PICKUP EQU 60
SOUND_DENY EQU 230
SOUND_DEATH EQU 170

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
.nc:    LD   [X]
        TAR  R2
        TRA  XH
        ADD  A,#2
        TAR  XH
        LD   [X]
        TAR  R3
        TRA  R0
        SUB  A,R1
        BCS  .pos
        XOR  A,#0xFF
        ADD  A,#1
.pos:   TAR  XL
        LDI  XH,#hi(SQLO)
        LD   [X]
        TAR  R0
        LDI  XH,#hi(SQLO) + 2
        LD   [X]
        TAR  R1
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
        CALLP sl_init
        LDI  A,#1
        ST   [IO:VCTRL]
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
.won:   LDI  A,#3
        ST   [IO:STATE]
        HLT
.dead:  LD   [IO:DTIME]          ; keep rendering the dead face for a moment, then the death screen
        ADD  A,#1
        ST   [IO:DTIME]
        CMP  A,#14
        BCCF .frame
        CALLR deathscreen
        HLT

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
rom_end:
