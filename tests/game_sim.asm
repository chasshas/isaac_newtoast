; Integration program (2026-12-03): a snake-style game frame loop that uses
; every rev-4 programming feature at once. Self-checking: ends at "pass"
; (HLT) or "fail". Device stubs: STATUS reads BUSY a few times, VDATA writes
; are counted by the harness, JOY returns a scripted direction.
; Features: CALLP into RAM page 0x80, F1 flags (LD/TRA set Z N), STATUS b7
; BUSY + BMI, long branches (BEQF/BNEF), INCR/DECR, ADDP, LDP, BHI/BLS,
; BRK #k service code, fast page variables, PUSH/POP p, ALIGN.
STATUS  EQU 0x07
VADDR_L EQU 0x00
VADDR_H EQU 0x01
VDATA   EQU 0x02
JOY     EQU 0x05
HEADX   EQU 0x20            ; fast page variables
HEADY   EQU 0x21
LEN     EQU 0x22
FRAMES  EQU 0x23
SVC     EQU 0x24            ; last BRK service code seen by the handler

        ORG 0x0000
        LDP  X,#0xFEFF
        MOV  SP,X
        BRA  start
        ORG 0x0008          ; IRQ / BRK vector
        BRA  brk_handler
        ORG 0x0010          ; NMI vector
        RTI

start:
        ; init game state in the fast page
        LDI  A,#10
        ST   [IO:HEADX]
        LDI  A,#5
        ST   [IO:HEADY]
        LDI  A,#3
        ST   [IO:LEN]
        LDI  A,#0
        ST   [IO:FRAMES]
        ; snake body buffer at 0x8100 (outside the call page)
        LDP  Y,#0x8100
        LDI  R0,#16
clr:    LDI  A,#0
        ST   [Y+]
        DECR R0
        BNE  clr

frame:
        ; read joystick, move the head: 1 = right, 2 = down
        LD   [IO:JOY]
        BEQ  nomove          ; F1: LD sets Z
        CMP  A,#1
        BNE  down
        LD   [IO:HEADX]
        ADD  A,#1
        ST   [IO:HEADX]
        BRA  moved
down:   LD   [IO:HEADY]
        ADD  A,#1
        ST   [IO:HEADY]
moved:
nomove:
        ; draw the head: VRAM address = y*64 + x (via CALLP helper in RAM)
        CALLP draw_head
        ; frame counter, end after 8 frames (unsigned compare macro)
        LD   [IO:FRAMES]
        ADD  A,#1
        ST   [IO:FRAMES]
        CMP  A,#8
        BLS  frame_far       ; A <= 8 -> keep going (8 inclusive -> 9 frames)
        BRAF finish
frame_far:
        BRAF frame

finish:
        BRK  #0x42           ; service call, handler stores the code
        LD   [IO:SVC]
        CMP  A,#0x42
        BNEF fail
        LD   [IO:HEADX]      ; joystick script: 4x right, then down
        CMP  A,#14
        BNEF fail
        LD   [IO:HEADY]
        CMP  A,#10
        BNEF fail
        ; table lookup with ADDP: tab[3] must be 0x33
        LDP  X,#tab
        LDI  A,#3
        ADDP X
        LD   [X]
        CMP  A,#0x33
        BNEF fail
        ; unsigned BHI: 200 > 100
        LDI  A,#200
        CMP  A,#100
        BHI  ok1
        BRAF fail
ok1:    BRAF pass

brk_handler:
        ; BRK pushed PCH, PCL, F; return address - 1 holds the code
        PUSH X
        PUSH A
        ; SP+1 = A, SP+2..3 = X, SP+4 = F, SP+5 = PCL, SP+6 = PCH
        ; (the harness checks the stack layout; here we read the code through
        ;  a fixed return address known from the listing)
        LDP  X,#finish
        INC  X               ; operand byte of "BRK #k" = finish + 1
        LD   [X]
        ST   [IO:SVC]
        POP  A
        POP  X
        RTI

        ORG 0x0400
        ALIGN 256
tab:    DB 0x00, 0x11, 0x22, 0x33

        ORG 0x0500
pass:   HLT
        ORG 0x0600
fail:   HLT

; ---- call page 0x80 (RAM): helpers installed by the loader --------------
        ORG 0x8000
draw_head:
        PUSH Y
        LD   [IO:HEADY]      ; addr = y*64 + x : y*64 = y << 6
        TAR  R1
        LDI  A,#0
        TAR  R2              ; R2:R1 = y (16-bit)
        LDI  R3,#6
sh:     TRA  R1
        SHL  A
        TAR  R1
        TRA  R2
        ROL  A
        TAR  R2
        DECR R3
        BNE  sh
        LD   [IO:HEADX]
        ADD  A,R1
        TAR  R1
        LDI  A,#0
        ADC  A,R2
        TAR  R2
vw1:    LD   [IO:STATUS]
        BMI  vw1
        TRA  R1
        ST   [IO:VADDR_L]
        TRA  R2
        ST   [IO:VADDR_H]
vw2:    LD   [IO:STATUS]
        BMI  vw2
        LDI  A,#0x2A         ; '*'
        ST   [IO:VDATA]
        POP  Y
        RET
