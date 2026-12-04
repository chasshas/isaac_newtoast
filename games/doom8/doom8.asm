; =====================================================================
; DOOM8 v2 - Doom-style first-person shooter for Isaac Newtoast (ISA rev 4)
; Per frame the CPU: casts 32 wall rays through the map, fills a 64x16
; character frame buffer (walls by distance/side, floor gradient), projects
; the imps (billboard sprites, 4 sizes, depth-tested per column against the
; walls, drawn far to near), overlays the pistol (idle / muzzle flash /
; recoil, walking bob), copies only the changed characters to the video
; card, and draws a Doom-style status bar with the face.
; Imps follow Doom's TROO states: walk A/B, attack (raise, throw fireball),
; pain, death (2 frames) and corpse. They chase in a straight line and
; their fireballs do 3-10 damage. Pistol: 1-2 damage per shot, imp 3 HP
; (Doom: 5-15 vs 60 HP, scaled). 50 bullets, 100% health.
; Controls (JOY 0x05): b0 forward, b1 back, b2 turn left, b3 turn right,
; b4 fire. Assumption (DL-006 not final): VADDR_L/H latches, no auto-inc.
; =====================================================================
        INCLUDE "../../lib/stdlib.asm"

STATUS  EQU 0x07
VADDR_L EQU 0x00
VADDR_H EQU 0x01
VDATA   EQU 0x02
JOY     EQU 0x05
BUFPG   EQU 0x82            ; COLHC: (h, char) per ray at 0x8200 + 2*ray
OBJ     EQU 0x8280          ; 4 imps x 8: cell, state, timer, hp, frame, vis, f, sx
MAPPG   EQU 0x83
TAB     EQU 0x9000
FB      EQU 0xA000          ; frame buffer 64 x 16
SHADOW  EQU 0xA400          ; what the video card shows (dirty check)

POS     EQU 0x30
FACING  EQU 0x31
HP      EQU 0x32
AMMO    EQU 0x33
KILLS   EQU 0x34
STATE   EQU 0x35            ; 0 playing, 1 exit, 2 dead
INP     EQU 0x36
FILL    EQU 0x37
T1      EQU 0x38
T2      EQU 0x39
FRAME   EQU 0x3A
WEAPT   EQU 0x3B            ; 0 idle, 1 flash, 2-3 recoil
TARGET  EQU 0x3C            ; alive imp under the crosshair (0xFF none)
FACET   EQU 0x3D            ; pain face timer
GRINT   EQU 0x3E            ; grin timer (after a kill)
MOVED   EQU 0x3F
CURIMP  EQU 0x40
SPX     EQU 0x41
SPY     EQU 0x42
SPW     EQU 0x43
SPH     EQU 0x44
SPZ     EQU 0x45
ROWC    EQU 0x46
COLC    EQU 0x47
PX      EQU 0x48
PY      EQU 0x49
FPASS   EQU 0x4B
OBJL    EQU 0x4C
DRAWN   EQU 0x4D
BOB     EQU 0x4E
O_CELL  EQU 0x58            ; current imp, copied by objload / objsave
O_ST    EQU 0x59
O_T     EQU 0x5A
O_HP    EQU 0x5B
O_FR    EQU 0x5C
O_VIS   EQU 0x5D
O_F     EQU 0x5E
O_SX    EQU 0x5F

MACRO WAITB
.wb\@:  LD   [IO:STATUS]
        BMI  .wb\@
ENDM

        ORG 0x0000
reset:  LDP  X,#0xFEFF
        MOV  SP,X
        JMPF main

; ---- call page helpers: copy imp OBJL <-> O_* (clobber A, Y) ----------
        ORG sl_end
objload:
        LDI  YH,#BUFPG
        LD   [IO:OBJL]
        TAR  YL
        LD   [Y+]
        ST   [IO:O_CELL]
        LD   [Y+]
        ST   [IO:O_ST]
        LD   [Y+]
        ST   [IO:O_T]
        LD   [Y+]
        ST   [IO:O_HP]
        LD   [Y+]
        ST   [IO:O_FR]
        LD   [Y+]
        ST   [IO:O_VIS]
        LD   [Y+]
        ST   [IO:O_F]
        LD   [Y+]
        ST   [IO:O_SX]
        RET
objsave:
        LDI  YH,#BUFPG
        LD   [IO:OBJL]
        TAR  YL
        LD   [IO:O_CELL]
        ST   [Y+]
        LD   [IO:O_ST]
        ST   [Y+]
        LD   [IO:O_T]
        ST   [Y+]
        LD   [IO:O_HP]
        ST   [Y+]
        LD   [IO:O_FR]
        ST   [Y+]
        LD   [IO:O_VIS]
        ST   [Y+]
        LD   [IO:O_F]
        ST   [Y+]
        LD   [IO:O_SX]
        ST   [Y+]
        RET
cp_end:

        INCLUDE "map.inc"

; ---- main -------------------------------------------------------------
        ORG 0x8400
main:
        CALLP sl_init
        LDI  A,#START_POS
        ST   [IO:POS]
        LDI  A,#2
        ST   [IO:FACING]
        LDI  A,#100
        ST   [IO:HP]
        LDI  A,#50
        ST   [IO:AMMO]
        LDI  A,#0
        ST   [IO:KILLS]
        ST   [IO:STATE]
        ST   [IO:FRAME]
        ST   [IO:WEAPT]
        ST   [IO:FACET]
        ST   [IO:GRINT]
        ST   [IO:BOB]
        LDI  A,#0xFF
        ST   [IO:TARGET]
        LDP  X,#SHADOW       ; shadow = 0 so the first frame is copied in full
        LDI  R0,#0
        LDI  R1,#4
.clr:   LDI  A,#0
        ST   [X+]
        DECR R0
        BNE  .clr
        DECR R1
        BNE  .clr
        LDI  R0,#0
        LDI  R1,#18
        CALLP gotoxy
        LDP  X,#s_title
        CALLP puts
.frame:
        LDP  X,#render
        CALL X
        LDP  X,#fill
        CALL X
        LDP  X,#project
        CALL X
        LDP  X,#sprites
        CALL X
        LDP  X,#blit
        CALL X
        LDP  X,#hud
        CALL X
        LD   [IO:STATE]
        BNE  .over
        LDP  X,#logic
        CALL X
        LDP  X,#imps
        CALL X
        BRA  .frame
.over:  HLT

; ---- player: input, move, fire, timers --------------------------------
        ALIGN 256
logic:
        LD   [IO:WEAPT]        ; pistol animation 1 (flash) -> 2 -> 3 (recoil) -> 0, before a new shot
        BEQ  .wa
        ADD  A,#1
        AND  A,#3
        ST   [IO:WEAPT]
.wa:    LD   [IO:JOY]
        ST   [IO:INP]
        LDI  A,#0
        ST   [IO:MOVED]
        LD   [IO:INP]
        AND  A,#4
        BEQ  .nl
        LD   [IO:FACING]
        SUB  A,#1
        AND  A,#3
        ST   [IO:FACING]
.nl:    LD   [IO:INP]
        AND  A,#8
        BEQ  .nr
        LD   [IO:FACING]
        ADD  A,#1
        AND  A,#3
        ST   [IO:FACING]
.nr:    LD   [IO:INP]
        AND  A,#1
        BEQ  .nf
        LD   [IO:FACING]
        LDP  X,#trymove
        CALL X
.nf:    LD   [IO:INP]
        AND  A,#2
        BEQ  .nb
        LD   [IO:FACING]
        ADD  A,#2
        AND  A,#3
        LDP  X,#trymove
        CALL X
.nb:    LD   [IO:INP]
        AND  A,#16
        BEQ  .nofire
        LD   [IO:WEAPT]
        BNE  .nofire
        LD   [IO:AMMO]
        BEQ  .nofire
        SUB  A,#1
        ST   [IO:AMMO]
        LDI  A,#1
        ST   [IO:WEAPT]
        LD   [IO:TARGET]
        CMP  A,#0xFF
        BEQ  .nofire
        SHL  A
        SHL  A
        SHL  A
        ADD  A,#lo(OBJ)
        ST   [IO:OBJL]
        CALLP objload
        CALLP rand
        AND  A,#1
        ADD  A,#1
        TAR  R0
        LD   [IO:O_HP]
        SUB  A,R0
        BEQ  .kill
        BCC  .kill
        ST   [IO:O_HP]
        LDI  A,#3              ; pain
        ST   [IO:O_ST]
        BRA  .hitd
.kill:  LDI  A,#0
        ST   [IO:O_HP]
        LDI  A,#4              ; dying
        ST   [IO:O_ST]
        LD   [IO:KILLS]
        ADD  A,#1
        ST   [IO:KILLS]
        LDI  A,#10
        ST   [IO:GRINT]
.hitd:  LDI  A,#0
        ST   [IO:O_T]
        CALLP objsave
.nofire:
        LD   [IO:FACET]
        BEQ  .t1
        SUB  A,#1
        ST   [IO:FACET]
.t1:    LD   [IO:GRINT]
        BEQ  .t2
        SUB  A,#1
        ST   [IO:GRINT]
.t2:    LD   [IO:MOVED]
        BEQ  .nobob
        LD   [IO:BOB]
        XOR  A,#1
        ST   [IO:BOB]
.nobob: LD   [IO:FRAME]
        ADD  A,#1
        ST   [IO:FRAME]
        LD   [IO:HP]
        BNE  .alive
        LDI  A,#2
        ST   [IO:STATE]
.alive: RET

; ---- trymove: A = direction; blocked by walls and live imps ------------
        ALIGN 256
trymove:
        LDI  XH,#hi(fwdt)
        ADD  A,#lo(fwdt)
        TAR  XL
        LD   [X]
        TAR  R0
        LD   [IO:POS]
        ADD  A,R0
        TAR  R1
        LDI  XH,#BUFPG
        LDI  XL,#lo(OBJ)
        LDI  R2,#4
.ck:    LD   [X+]
        CMP  A,R1
        BNE  .nx
        LD   [X]
        SUB  A,#1
        CMP  A,#3
        BCC  .no               ; states 1-3 block
.nx:    TRA  XL
        ADD  A,#7
        TAR  XL
        DECR R2
        BNE  .ck
        LDI  XH,#MAPPG
        TRA  R1
        TAR  XL
        LD   [X]
        BEQ  .go
        CMP  A,#3
        BNE  .no
        LDI  A,#1
        ST   [IO:STATE]
.go:    TRA  R1
        ST   [IO:POS]
        LDI  A,#1
        ST   [IO:MOVED]
.no:    RET

; ---- imps: Doom-style state machine -----------------------------------
        ALIGN 256
imps:
        LDI  A,#lo(OBJ)
        ST   [IO:OBJL]
.loop:  CALLP objload
        LD   [IO:O_ST]
        BEQ  .next
        CMP  A,#1
        BNE  .s2
        LD   [IO:FRAME]        ; walk A/B
        SHR  A
        SHR  A
        AND  A,#1
        ST   [IO:O_FR]
        LD   [IO:O_VIS]
        BEQ  .save
        LD   [IO:O_F]
        CMP  A,#6
        BCS  .save
        LD   [IO:O_T]
        ADD  A,#1
        ST   [IO:O_T]
        CMP  A,#8
        BCC  .chase
        LDI  A,#2              ; start the attack
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_T]
        BRA  .save
.chase: LD   [IO:O_F]
        CMP  A,#2
        BCC  .save
        LD   [IO:FRAME]
        AND  A,#7
        BNE  .save
        LD   [IO:O_SX]
        SUB  A,#28
        CMP  A,#9
        BCS  .save
        LDI  XH,#hi(fwdt)      ; step one cell toward the player
        LD   [IO:FACING]
        ADD  A,#lo(fwdt)
        TAR  XL
        LD   [X]
        TAR  R0
        LD   [IO:O_CELL]
        SUB  A,R0
        TAR  R1
        LDI  XH,#MAPPG
        TAR  XL
        LD   [X]
        BNE  .save
        TRA  R1
        ST   [IO:O_CELL]
        BRA  .save
.s2:    CMP  A,#2
        BNE  .s3
        LD   [IO:O_T]
        ADD  A,#1
        ST   [IO:O_T]
        CMP  A,#4
        BCS  .a2
        LDI  A,#2              ; raise arm, fireball in hand
        ST   [IO:O_FR]
        BRA  .save
.a2:    LDI  A,#3              ; throw
        ST   [IO:O_FR]
        LD   [IO:O_T]
        CMP  A,#7
        BCC  .save
        CALLP rand             ; fireball hits: 3-10
        AND  A,#7
        ADD  A,#3
        TAR  R0
        LD   [IO:HP]
        SUB  A,R0
        BCS  .hp
        LDI  A,#0
.hp:    ST   [IO:HP]
        LDI  A,#6
        ST   [IO:FACET]
        LDI  A,#1
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_T]
        BRA  .save
.s3:    CMP  A,#3
        BNE  .s4
        LDI  A,#4              ; pain frame
        ST   [IO:O_FR]
        LD   [IO:O_T]
        ADD  A,#1
        ST   [IO:O_T]
        CMP  A,#3
        BCC  .save
        LDI  A,#1
        ST   [IO:O_ST]
        LDI  A,#0
        ST   [IO:O_T]
        BRA  .save
.s4:    CMP  A,#4
        BNE  .s5
        LD   [IO:O_T]
        ADD  A,#1
        ST   [IO:O_T]
        CMP  A,#3
        BCS  .d2
        LDI  A,#5
        ST   [IO:O_FR]
        BRA  .save
.d2:    CMP  A,#6
        BCS  .d3
        LDI  A,#6
        ST   [IO:O_FR]
        BRA  .save
.d3:    LDI  A,#5
        ST   [IO:O_ST]
.s5:    LDI  A,#7
        ST   [IO:O_FR]
.save:  CALLP objsave
.next:  LD   [IO:OBJL]
        ADD  A,#8
        ST   [IO:OBJL]
        CMP  A,#lo(OBJ) + 32
        BNE  .loop
        RET

; ---- render: 32 wall rays -> COLHC -------------------------------------
        ALIGN 256
render:
        LD   [IO:FACING]
        SHL  A
        SHL  A
        ADD  A,#hi(TAB)
        TAR  YH
        LDI  A,#0
        TAR  YL
        LD   [IO:POS]
        TAR  R2
        LDI  A,#0
        TAR  R0
.col:   LDI  A,#8
        TAR  R1
.ent:   LD   [Y+]
        ADD  A,R2
        TAR  XL
        LDI  XH,#MAPPG
        LD   [X]
        BNE  .hit
        LD   [Y+]
        LD   [Y+]
        DECR R1
        BNE  .ent
        LDI  XH,#BUFPG
        TRA  R0
        SHL  A
        TAR  XL
        LDI  A,#0
        ST   [X]
        BRA  .next
.hit:   TAR  R3
        LDI  XH,#BUFPG
        TRA  R0
        SHL  A
        TAR  XL
        LD   [Y+]
        ST   [X+]
        LD   [Y+]
        ST   [X]
        TRA  R3
        CMP  A,#3
        BNE  .sk
        LDI  A,#'E'
        ST   [X]
.sk:    TRA  R1
        SUB  A,#1
        TAR  R3
        SHL  A
        ADD  A,R3
        ADDP Y
.next:  INCR R0
        CMP  A,#32
        BNE  .col
        RET

; ---- fill: walls + floor into the frame buffer -------------------------
fill:
        LDP  X,#FB
        LDI  A,#0
        TAR  R0
.row:   LDI  YH,#hi(drow)
        TRA  R0
        ADD  A,#lo(drow)
        TAR  YL
        LD   [Y]
        TAR  R2
        TRA  YL
        ADD  A,#16
        TAR  YL
        LD   [Y]
        ST   [IO:FILL]
        LDI  YH,#BUFPG
        LDI  A,#0
        TAR  YL
.c:     LD   [Y+]
        CMP  A,R2
        BHI  .w
        LD   [Y+]
        LD   [IO:FILL]
        BRA  .put
.w:     LD   [Y+]
.put:   ST   [X+]
        ST   [X+]
        TRA  XL                  ; FB is 256-aligned, 64-byte rows: end of row when XL & 63 = 0
        AND  A,#63
        BNE  .c
        INCR R0
        CMP  A,#16
        BNE  .row
        RET

; ---- project: imp position -> distance f and screen x ------------------
        ALIGN 256
project:
        LD   [IO:POS]
        AND  A,#15
        ST   [IO:PX]
        LD   [IO:POS]
        SWAP A
        AND  A,#15
        ST   [IO:PY]
        LDI  A,#lo(OBJ)
        ST   [IO:OBJL]
.pj:    CALLP objload
        LDI  A,#0
        ST   [IO:O_VIS]
        ST   [IO:O_F]
        LD   [IO:O_ST]
        BEQ  .pjs
        LD   [IO:PX]
        TAR  R0
        LD   [IO:O_CELL]
        AND  A,#15
        SUB  A,R0
        TAR  R0                ; mx
        LD   [IO:PY]
        TAR  R1
        LD   [IO:O_CELL]
        SWAP A
        AND  A,#15
        SUB  A,R1
        TAR  R1                ; my
        LD   [IO:FACING]
        BEQ  .fN
        CMP  A,#1
        BEQ  .fE
        CMP  A,#2
        BEQ  .fS
        LDI  A,#0              ; W: f = -mx, l = -my
        SUB  A,R0
        TAR  R2
        LDI  A,#0
        SUB  A,R1
        TAR  R3
        BRA  .fl
.fN:    LDI  A,#0              ; N: f = -my, l = mx
        SUB  A,R1
        TAR  R2
        TRA  R0
        TAR  R3
        BRA  .fl
.fE:    TRA  R0                ; E: f = mx, l = my
        TAR  R2
        TRA  R1
        TAR  R3
        BRA  .fl
.fS:    TRA  R1                ; S: f = my, l = -mx
        TAR  R2
        LDI  A,#0
        SUB  A,R0
        TAR  R3
.fl:    TRA  R2
        SUB  A,#1
        CMP  A,#7
        BCS  .pjs              ; f outside 1..7
        TRA  R3
        ADD  A,#8
        CMP  A,#16
        BCS  .pjs
        TAR  R3
        TRA  R2
        SWAP A
        OR   A,R3
        TAR  XL
        LDI  XH,#hi(PROJ)
        LD   [X]
        CMP  A,#0xFF
        BEQ  .pjs              ; outside the 90 degree view
        ST   [IO:O_SX]
        TRA  R2
        ST   [IO:O_F]
.pjs:   CALLP objsave
        LD   [IO:OBJL]
        ADD  A,#8
        ST   [IO:OBJL]
        CMP  A,#lo(OBJ) + 32
        BNE  .pj
        RET

; ---- sprites: imps far to near, then the pistol ------------------------
        ALIGN 256
sprites:
        LDI  A,#0xFF
        ST   [IO:TARGET]
        LDI  A,#7
        ST   [IO:FPASS]
.fp:    LDI  A,#lo(OBJ)
        ST   [IO:OBJL]
.di:    CALLP objload
        LD   [IO:O_F]
        BEQ  .dn
        TAR  R0
        LD   [IO:FPASS]
        CMP  A,R0
        BNE  .dn
        LD   [IO:O_ST]         ; only live imps can be targeted
        SUB  A,#1
        CMP  A,#3
        LDI  A,#0xFF
        BCS  .ci
        LD   [IO:OBJL]
        SUB  A,#lo(OBJ)
        SHR  A
        SHR  A
        SHR  A
.ci:    ST   [IO:CURIMP]
        LDI  XH,#hi(SCL)
        LD   [IO:O_F]
        ADD  A,#lo(HZ)
        TAR  XL
        LD   [X]
        ST   [IO:SPZ]
        LD   [IO:O_F]
        ADD  A,#lo(BOT)
        TAR  XL
        LD   [X]
        ST   [IO:T1]
        LD   [IO:O_F]
        ADD  A,#lo(SCL)
        TAR  XL
        LD   [X]
        TAR  R0
        LD   [IO:O_FR]         ; SPRT[(frame*4 + scale)]
        SHL  A
        SHL  A
        ADD  A,R0
        SHL  A
        ADD  A,#lo(SPRT)
        TAR  XL
        LDI  A,#hi(SPRT)
        ADC  A,#0
        TAR  XH
        LD   [X+]
        TAR  YL
        LD   [X]
        TAR  YH
        LD   [Y+]
        ST   [IO:SPW]
        LD   [Y+]
        ST   [IO:SPH]
        LD   [Y+]
        TAR  R0
        LD   [IO:O_SX]
        SUB  A,R0
        ST   [IO:SPX]
        LD   [IO:SPH]
        TAR  R0
        LD   [IO:T1]
        SUB  A,R0
        ADD  A,#1
        ST   [IO:SPY]
        LDI  A,#0
        ST   [IO:DRAWN]
        LDP  X,#drawspr
        CALL X
        LD   [IO:DRAWN]
        ST   [IO:O_VIS]
        CALLP objsave
.dn:    LD   [IO:OBJL]
        ADD  A,#8
        ST   [IO:OBJL]
        CMP  A,#lo(OBJ) + 32
        BNE  .di
        LD   [IO:FPASS]
        SUB  A,#1
        ST   [IO:FPASS]
        BNE  .fp
        LD   [IO:WEAPT]        ; pistol frame
        SHL  A
        ADD  A,#lo(GUNT)
        TAR  XL
        LDI  A,#hi(GUNT)
        ADC  A,#0
        TAR  XH
        LD   [X+]
        TAR  YL
        LD   [X]
        TAR  YH
        LD   [Y+]
        ST   [IO:SPW]
        LD   [Y+]
        ST   [IO:SPH]
        LD   [Y+]
        TAR  R0
        LDI  A,#32
        SUB  A,R0
        TAR  R0
        LD   [IO:BOB]
        ADD  A,R0
        ST   [IO:SPX]
        LD   [IO:SPH]
        TAR  R0
        LDI  A,#16
        SUB  A,R0
        ST   [IO:SPY]
        LDI  A,#0xFF
        ST   [IO:SPZ]
        ST   [IO:CURIMP]
        LDP  X,#drawspr
        CALL X
        RET

; ---- drawspr: Y = sprite rows; SPX SPY SPW SPH SPZ CURIMP --------------
        ALIGN 256
drawspr:
        LD   [IO:SPZ]
        TAR  R0
        LD   [IO:SPY]
        TAR  R2
        LD   [IO:SPH]
        ST   [IO:ROWC]
.row:   LD   [IO:SPX]
        TAR  R1
        LD   [IO:SPW]
        ST   [IO:COLC]
.px:    LD   [Y+]
        BEQ  .sk               ; transparent
        TAR  R3
        TRA  R2
        CMP  A,#16
        BCS  .sk               ; row off screen (negative wraps high)
        TRA  R1
        CMP  A,#64
        BCS  .sk
        LDI  XH,#BUFPG         ; depth test against this column's wall
        TRA  R1
        AND  A,#0xFE
        TAR  XL
        LD   [X]
        CMP  A,R0
        BHI  .sk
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
        LDI  A,#1
        ST   [IO:DRAWN]
        TRA  R1
        CMP  A,#31
        BEQ  .cen
        CMP  A,#32
        BNE  .sk
.cen:   LD   [IO:CURIMP]
        CMP  A,#0xFF
        BEQ  .sk
        ST   [IO:TARGET]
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

; ---- blit: copy changed characters to the video card -------------------
        ALIGN 256
blit:
        LDP  X,#FB
        LDP  Y,#SHADOW
        LDI  A,#0
        TAR  R0
.row:   WAITB
        TRA  R0
        SHR  A
        SHR  A
        ST   [IO:VADDR_H]
.c:     LD   [X+]
        TAR  R2
        LD   [Y]
        CMP  A,R2
        BEQ  .same
        TRA  R2
        ST   [Y]
        WAITB
        TRA  YL                  ; SHADOW is 256-aligned, 64-cell rows: YL = (row & 3) << 6 | column
        ST   [IO:VADDR_L]
        WAITB
        TRA  R2
        ST   [IO:VDATA]
.same:  INC  Y
        TRA  YL
        AND  A,#63               ; end of the 64-cell row (replaces the R1 column counter)
        BNE  .c
        INCR R0
        CMP  A,#16
        BNE  .row
        RET

; ---- hud: Doom status bar ------------------------------------------------
        ALIGN 256
hud:
        LDI  R0,#0
        LDI  R1,#16
        CALLP gotoxy
        LDP  X,#s_bar
        CALLP puts
        LDI  R0,#0
        LDI  R1,#17
        CALLP gotoxy
        LDI  A,#' '
        CALLP putc
        LD   [IO:AMMO]
        LDP  X,#putdec
        CALL X
        LDP  X,#s_sp
        CALLP puts
        LD   [IO:HP]
        LDP  X,#putdec
        CALL X
        LDP  X,#s_arms
        CALLP puts
        LD   [IO:HP]
        BNE  .fa
        LDI  A,#5              ; dead
        BRA  .fc
.fa:    LD   [IO:FACET]
        BEQ  .fb
        LDI  A,#3              ; ouch
        BRA  .fc
.fb:    LD   [IO:GRINT]
        BEQ  .fd
        LDI  A,#4              ; evil grin
        BRA  .fc
.fd:    LD   [IO:FRAME]        ; look around
        SHR  A
        SHR  A
        SHR  A
        AND  A,#3
        LDI  XH,#hi(look)
        ADD  A,#lo(look)
        TAR  XL
        LD   [X]
.fc:    TAR  R0
        SHL  A
        ADD  A,R0
        SHL  A
        ADD  A,#lo(faces)
        TAR  XL
        LDI  XH,#hi(faces)
        CALLP puts
        LDP  X,#s_armor
        CALLP puts
        LD   [IO:KILLS]
        LDP  X,#putdec
        CALL X
        LD   [IO:STATE]
        BEQ  .r
        LDI  R0,#0
        LDI  R1,#18
        CALLP gotoxy
        LD   [IO:STATE]
        CMP  A,#1
        BNE  .dead
        LDP  X,#s_win
        CALLP puts
        RET
.dead:  LDP  X,#s_dead
        CALLP puts
.r:     RET

putdec:                      ; A = 0..255 -> three digits; clobbers A R0 R1
        TAR  R1
        LDI  R0,#'0'
.h:     TRA  R1
        CMP  A,#100
        BLO  .hd
        SUB  A,#100
        TAR  R1
        INCR R0
        BRA  .h
.hd:    TRA  R0
        CALLP putc
        LDI  R0,#'0'
.t:     TRA  R1
        CMP  A,#10
        BLO  .td
        SUB  A,#10
        TAR  R1
        INCR R0
        BRA  .t
.td:    TRA  R0
        CALLP putc
        TRA  R1
        ADD  A,#'0'
        CALLP putc
        RET

; ---- data -----------------------------------------------------------------
        ALIGN 256
fwdt:   DB 0xF0, 0x01, 0x10, 0xFF          ; N E S W
look:   DB 0, 1, 0, 2
        ALIGN 16
drow:   DB 7,6,5,4,3,2,1,0,0,1,2,3,4,5,6,7  ; distance from the horizon
filt:   DB ' ',' ',' ',' ',' ',' ',' ',' ','.','.',',',',',',',';',';',';'
        ALIGN 64
faces:  DB "[o_o]",0,"[<_<]",0,"[>_>]",0,"[O_O]",0,"[^_^]",0,"[x_x]",0
s_title: DB "DOOM8 / ISAAC NEWTOAST - 8-BIT RAYCAST + SPRITES",0
s_bar:  DB "AMMO   HEALTH   ARMS    FACE    ARMOR   KILLS",0
s_sp:   DB "    ",0
s_arms: DB "%   2 . .   ",0
s_armor: DB "   000%   ",0
s_win:  DB "*** EXIT REACHED - LEVEL COMPLETE ***            ",0
s_dead: DB "*** YOU DIED ***                                 ",0

        INCLUDE "tables.inc"
        ORG 0xB000
        INCLUDE "sprites.inc"
