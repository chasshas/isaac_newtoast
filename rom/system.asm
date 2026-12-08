; =====================================================================================================
; System ROM for the first machine (boot code + monitor/loader), exhibition 1.  PROPOSED, DL-026.
; Isaac Newtoast rev 4. ROM 0x0000-0x7FFF. Build: python3 rom/build.py -> build/rom/system_rom.bin
; Checked without hardware by tests/rom/test_system_rom.py (emulator + a model of the video card,
; keyboard matrix and ESP32 link per DL-013 / DL-020 / DL-022).
;
; Boot (RESET, 0x0000):
;   SP = 0xFEFF; VCTRL = 0 (display off, bank mode); ROWOFF = COLOFF = FONTPAGE = PALBANK = 0;
;   palette bank 0 = 16 colours (RGB332); font page 0 = rom/font.inc (0x00-0x7F) and its inverse
;   (0x80-0xFF); characters = space, attributes = ATTR; only then VCTRL = 1 (DL-013: font and palette
;   before display enable); banner; monitor.
; Every write to ports 0-3 waits for STATUS b7 (BUSY) = 0 first (DL-013).
;
; Monitor: prompt '*', one line per command (keyboard or ESP32 DDATA), hex numbers, case ignored.
;   D aaaa            dump 64 bytes from aaaa (8 lines: address, 8 bytes, 8 characters)
;   M aaaa bb bb ..   store bytes from aaaa (aaaa >= 8000; ERR, nothing stored, if a byte would land in
;                     the monitor's own memory, the port range FF00-FF1F or past FFFF: see protect)
;   G aaaa            CALL aaaa; a RET comes back to the monitor
;   C                 video set-up again: palette, font, registers, empty screen
;   :llaaaatt..cc     Intel HEX record: type 00 data (into RAM >= 8000 outside the monitor's own memory
;                     and the port range FF00-FF1F; checksum and every address checked first),
;                     type 01 end of file (prints OK). Other types: ERR
;   errors print '?' (unknown command or bad number) or ERR (Intel HEX, M into protected memory).
; Input: the keyboard (8x8 matrix, DL-020: KROW one row low, KCOL active low) through KEYMAP below, or
; bytes from the ESP32 (STATUS b1 RXRDY, port 6 DDATA). CR or LF ends a line; empty lines are ignored.
; BRK (vector 0x0008) and NMI (0x0010) print "BRK pppp A=aa" / "NMI pppp A=aa" (pppp = return address)
; and re-enter the monitor. After G returns and at every entry to the monitor, resync makes its state sane
; (programs may use the whole fast page; NTF does).
;
; Entry table for programs (PROPOSED interface, DL-026): LDP X,#entry / CALL X.
;   0x0020 putc   A = character (CR = new line, BS = back one column)   clobbers A, X, R0-R3
;   0x0028 getc   -> A = character (keyboard or ESP32), waits             clobbers A, X, R0-R3
;   0x0030 puthex A = byte, two hex digits                              clobbers A, X, R0-R3
;   0x0038 warm   re-enter the monitor (SP reset), does not return
;   Y is kept by all of them. The ROM uses fast page 0xFFDC-0xFFEF ([IO:0xDC-0xEF]), RAM 0xFC00-0xFC4F
;   and the stack page 0xFE00-0xFEFF; M and Intel HEX refuse to write them (protect), and the port range
;   0xFF00-0xFF1F (only [IO:k] reaches a port; a store from M would land in 32 bytes of RAM, DL-016).
;   stdlib.asm (0xF0-0xFF, call page 0x8000) is not touched.
; SOUND (DL-032: b0 beeper, b1 tone on) is written 0 at every entry to the monitor (resync), so a program
; that returns or stops with the beeper or the tone on does not keep sounding.
; Screen: 40 x 30 visible cells; the monitor scrolls with ROWOFF (DL-013), so screen row r is at
; character address ((ROWOFF + r) mod 32) * 64 + column.
; =====================================================================================================

; ---- ports (DL-007 / DL-013)
P_VADDR_L EQU 0x00
P_VADDR_H EQU 0x01
P_VDATA   EQU 0x02
P_VCTRL   EQU 0x03
P_DDATA   EQU 0x06
P_STATUS  EQU 0x07
P_KROW    EQU 0x08
P_KCOL    EQU 0x09
P_SOUND   EQU 0x0B          ; b0 beeper, b1 tone on (DL-032), b2-b7 reserved (write 0)
ST_RXRDY  EQU 0x02

; ---- video addresses (DL-013)
V_ATTR    EQU 0x0800
V_REGS    EQU 0x1000          ; ROWOFF, COLOFF, FONTPAGE, PALBANK
V_PAL     EQU 0x2000
V_FONT    EQU 0x8000

; ---- screen and look (PROPOSED)
COLS      EQU 40
ROWS      EQU 30
ATTR      EQU 0x0F            ; foreground 15 (white) on background 0 (black); b3-0 FG, b7-4 BG (DL-022)
CURSOR    EQU 0xA0            ; inverse space = solid block
LINEMAX   EQU 79              ; input line length (Intel HEX records of 16 bytes are 43 characters)
DEBOUNCE  EQU 24              ; equal keyboard scans before a key counts (one getc pass is about 170 us at 4 MHz: ~4 ms)
SHIFTKEY  EQU 56              ; matrix position of Shift (row 7, column 0)

; ---- RAM: fast page [IO:0xDC-0xEF] = 0xFFDC-0xFFEF, line buffer
V_COL     EQU 0xE0
V_ROW     EQU 0xE1
V_ROWOFF  EQU 0xE2
V_LEN     EQU 0xE3
V_KST     EQU 0xE4            ; 0 = waiting for all keys up, 1 = armed
V_KCNT    EQU 0xE5
V_KLAST   EQU 0xE6
V_KCUR    EQU 0xE7
V_KSHIFT  EQU 0xE8
V_T0      EQU 0xE9            ; putcell
V_T1      EQU 0xEA            ; getline, getbyte
V_T2      EQU 0xEB            ; puthex
V_N       EQU 0xEC            ; counters (dump, hex record)
V_ADL     EQU 0xED            ; address (dump, modify, hex record, trap)
V_ADH     EQU 0xEE
V_CHK     EQU 0xEF            ; Intel HEX checksum
V_SAVEA   EQU 0xDF            ; trap: A at the BRK / NMI
V_HERR    EQU 0xDE            ; Intel HEX: 1 = bad digit
V_N2      EQU 0xDD            ; dump line counter
V_TYPE    EQU 0xDC            ; Intel HEX record type
LINEBUF   EQU 0xFC00          ; LINEMAX + 1 bytes
STACK     EQU 0xFEFF

; ---- macros
MACRO CALLR t                 ; call a ROM routine (clobbers X)
        LDP  X,#t
        CALL X
ENDM

MACRO VW                      ; wait for STATUS b7 = 0; A kept
.w\@:   TSTV [IO:P_STATUS]
        BMI  .w\@
ENDM

MACRO VD                      ; A -> VDATA (address + 1); A kept
        VW
        ST   [IO:P_VDATA]
ENDM

MACRO VA                      ; VADDR = R1:R0; clobbers A
        VW
        TRA  R0
        ST   [IO:P_VADDR_L]
        VW
        TRA  R1
        ST   [IO:P_VADDR_H]
ENDM

; =====================================================================================================
        ORG  0x0000
        JMPF reset
        ORG  0x0008
        JMPF trap_brk
        ORG  0x0010
        JMPF trap_nmi
        ORG  0x0020
        JMPF putc
        ORG  0x0028
        JMPF getc
        ORG  0x0030
        JMPF puthex
        ORG  0x0038
        JMPF warm

        ORG  0x0040
; ---- boot
reset:  DI
        LDP  X,#STACK
        MOV  SP,X
        CALLR vinit
        LDP  Y,#BANNER
        CALLR puts_y
; ---- monitor (also the entry after G, BRK, NMI and the warm entry)
warm:   LDP  X,#STACK
        MOV  SP,X
        CALLR resync
.cmd:   LDI  A,#'*'
        CALLR putc
        CALLR getline
        CALLR docmd
        JMPF .cmd

        ALIGN 256                   ; boot loops without page padding
; ---- vinit: the whole video set-up (boot and C): display off, registers, palette, font, empty screen,
;      display on; cursor home. Clobbers A, R0-R3, Y.
vinit:  LDI  A,#0
        VW
        ST   [IO:P_VCTRL]          ; display off, bank mode (RESET clears it too, DL-022)
        LDI  R0,#lo(V_REGS)
        LDI  R1,#hi(V_REGS)
        VA
        LDI  A,#0
        VD                          ; ROWOFF
        VD                          ; COLOFF
        VD                          ; FONTPAGE
        VD                          ; PALBANK
        LDI  R0,#lo(V_PAL)
        LDI  R1,#hi(V_PAL)
        VA
        LDP  Y,#PALETTE
        LDI  R2,#16
.pal:   LD   [Y+]
        VD
        DECR R2
        BNE  .pal
        LDI  R0,#lo(V_FONT)
        LDI  R1,#hi(V_FONT)
        VA
        LDI  R3,#0                  ; pass 1: glyphs 0x00-0x7F as they are
.fpass: LDP  Y,#FONT
.fbyte: LD   [Y+]
        XOR  A,R3
        VD
        TRA  YL
        CMP  A,#lo(FONT_END)
        BNE  .fbyte
        TRA  YH
        CMP  A,#hi(FONT_END)
        BNE  .fbyte
        TRA  R3                     ; pass 2: 0x80-0xFF = inverse
        XOR  A,#0xFF
        TAR  R3
        BNE  .fpass
        LDI  R0,#0
        LDI  R1,#0
        VA
        LDI  A,#' '
        CALLR fill2k                ; characters 0x0000-0x07FF
        LDI  A,#ATTR
        CALLR fill2k                ; attributes 0x0800-0x0FFF (VADDR runs on)
        LDI  A,#1
        VW
        ST   [IO:P_VCTRL]          ; display on, palette bank mode
        LDI  A,#0
        ST   [IO:V_COL]
        ST   [IO:V_ROW]
        ST   [IO:V_ROWOFF]
        RET

; ---- resync: make the monitor's state sane again after a program ran (programs may use the whole fast
;      page, NTF does): keyboard scanner reset, cursor clamped to the screen, ROWOFF from its variable,
;      COLOFF = FONTPAGE = PALBANK = 0, display on, beeper and tone off (SOUND = 0, DL-032), then a new
;      line if the cursor is not at column 0.
;      Font, palette and screen contents are not reloaded (command C does that). Clobbers A, R0-R3, X.
resync: LDI  A,#0
        ST   [IO:P_SOUND]          ; a program may have left the beeper or the tone on
        ST   [IO:V_KST]
        ST   [IO:V_KCNT]
        LDI  A,#0xFF
        ST   [IO:V_KLAST]
        ST   [IO:P_KROW]           ; all rows open
        LD   [IO:V_ROWOFF]
        AND  A,#31
        ST   [IO:V_ROWOFF]
        LD   [IO:V_ROW]
        CMP  A,#ROWS
        BLO  .rowok
        LDI  A,#ROWS - 1
        ST   [IO:V_ROW]
.rowok: LD   [IO:V_COL]
        CMP  A,#COLS
        BLO  .colok
        LDI  A,#0
        ST   [IO:V_COL]
.colok: LDI  R0,#lo(V_REGS)
        LDI  R1,#hi(V_REGS)
        VA
        LD   [IO:V_ROWOFF]
        VD                          ; ROWOFF
        LDI  A,#0
        VD                          ; COLOFF
        VD                          ; FONTPAGE
        VD                          ; PALBANK
        LDI  A,#1
        VW
        ST   [IO:P_VCTRL]          ; display on, palette bank mode
        LD   [IO:V_COL]
        BEQ  .col0
        LDI  A,#0x0D                ; new line (clears it)
        JMPF putc
.col0:  JMPF clrrow                 ; the prompt's row may hold old text

; ---- fill2k: A -> VDATA 2048 times. Clobbers A, R1-R3.
fill2k: TAR  R1
        LDI  R3,#8
.outer: LDI  R2,#0
.inner: TRA  R1
        VD
        DECR R2
        BNE  .inner
        DECR R3
        BNE  .outer
        RET

; ---- puts_y: print the 0-terminated string at Y; Y ends after the 0.
puts_y: LD   [Y+]
        BEQ  .done
        CALLR putc
        BRA  puts_y
.done:  RET

; ---- putcell: A = character at (V_ROW, V_COL), cursor not moved. Clobbers A, R0-R2.
putcell:
        ST   [IO:V_T0]
        LD   [IO:V_ROWOFF]
        ADD  A,[IO:V_ROW]
        AND  A,#31                  ; physical row p
        TAR  R2
        AND  A,#3
        SWAP A
        SHL  A
        SHL  A                      ; (p & 3) << 6
        OR   A,[IO:V_COL]
        TAR  R0
        TRA  R2
        SHR  A
        SHR  A                      ; p >> 2 (characters start at 0x0000)
        TAR  R1
        VA
        LD   [IO:V_T0]
        VD
        RET

; ---- putc: A = character. CR new line (cleared; scrolls at the bottom), BS back one column (erases).
putc:   CMP  A,#0x0D
        BEQ  .nl
        CMP  A,#0x08
        BEQ  .bs
        CALLR putcell
        LD   [IO:V_COL]
        ADD  A,#1
        ST   [IO:V_COL]
        CMP  A,#COLS
        BEQ  .nl
        RET
.bs:    LD   [IO:V_COL]
        BEQ  .bsx
        SUB  A,#1
        ST   [IO:V_COL]
        LDI  A,#' '
        CALLR putcell
.bsx:   RET
.nl:    LDI  A,#0
        ST   [IO:V_COL]
        LD   [IO:V_ROW]
        ADD  A,#1
        ST   [IO:V_ROW]
        CMP  A,#ROWS
        BNE  clrrow
        LDI  A,#ROWS - 1            ; bottom: scroll
        ST   [IO:V_ROW]
        LD   [IO:V_ROWOFF]
        ADD  A,#1
        AND  A,#31
        ST   [IO:V_ROWOFF]
        LDI  R0,#lo(V_REGS)
        LDI  R1,#hi(V_REGS)
        VA
        LD   [IO:V_ROWOFF]
        VD                          ; ROWOFF register: the screen moves up one row
; ---- clrrow: clear the cursor's row (V_COL must be 0), so a new line never shows old text. Clobbers A, R0-R2.
clrrow: LDI  A,#' '
        CALLR putcell               ; sets VADDR to (row, column 0)
        LDI  R2,#COLS - 1           ; columns 1-39 (VADDR runs on)
.clr:   LDI  A,#' '
        VD
        DECR R2
        BNE  .clr
        RET

; ---- puthex: A = byte as two hex digits.
puthex: ST   [IO:V_T2]
        SWAP A
        CALLR .dig
        LD   [IO:V_T2]
.dig:   AND  A,#0x0F
        CMP  A,#10
        BLO  .num
        ADD  A,#'A' - '0' - 10
.num:   ADD  A,#'0'
        JMPF putc

        ALIGN 256                   ; getc and its keyboard state machine in one page
; ---- getc: A = next character from the ESP32 (DDATA) or the keyboard. Waits.
getc:   LD   [IO:P_STATUS]
        AND  A,#ST_RXRDY
        BEQ  .kb
        LD   [IO:P_DDATA]
        RET
.kb:    CALLR kscan
        LD   [IO:V_KST]
        BNE  .armed
        LD   [IO:V_KCUR]            ; waiting for every key up
        CMP  A,#0xFF
        BNE  .held
        LD   [IO:V_KCNT]
        ADD  A,#1
        ST   [IO:V_KCNT]
        CMP  A,#DEBOUNCE
        BNE  getc
        LDI  A,#1
        ST   [IO:V_KST]
        LDI  A,#0xFF
        ST   [IO:V_KLAST]
.held:  LDI  A,#0
        ST   [IO:V_KCNT]
        JMPF getc
.armed: LD   [IO:V_KCUR]
        CMP  A,#0xFF
        BEQ  .held
        CMP  A,[IO:V_KLAST]
        BEQ  .same
        ST   [IO:V_KLAST]
        JMPF .held
.same:  LD   [IO:V_KCNT]
        ADD  A,#1
        ST   [IO:V_KCNT]
        CMP  A,#DEBOUNCE
        BNE  .again
        LDI  A,#0
        ST   [IO:V_KST]
        ST   [IO:V_KCNT]
        PUSH Y
        LDP  Y,#KEYMAP
        LD   [IO:V_KSHIFT]
        BEQ  .plain
        LDP  Y,#KEYMAP_S
.plain: LD   [IO:V_KLAST]
        ADDP Y
        LD   [Y]
        POP  Y
        TST  A,#0xFF
        BEQ  .again                 ; no character on this key
        RET
.again: JMPF getc

        ALIGN 256                   ; kscan's loops in one page (no padding inside them)
; ---- kscan: V_KCUR = matrix position (row * 8 + column) of a key that is down, 0xFF if none;
;      V_KSHIFT = 1 if Shift is down. Clobbers A, R0-R3.
kscan:  LDI  A,#0xFF
        ST   [IO:V_KCUR]
        LDI  A,#0
        ST   [IO:V_KSHIFT]
        LDI  R2,#0                  ; row
        LDI  R3,#0xFE               ; row select, active low
.row:   TRA  R3
        ST   [IO:P_KROW]
        NOP                         ; columns settle (10k pull-ups; bench item)
        NOP
        NOP
        NOP
        LD   [IO:P_KCOL]
        XOR  A,#0xFF                ; 1 = key down
        BEQ  .next
        TAR  R1
        LDI  R0,#0                  ; column
.col:   SHR  R1
        TAR  R1
        BCC  .nk
        TRA  R2
        SHL  A
        SHL  A
        SHL  A
        OR   A,R0
        CMP  A,#SHIFTKEY
        BNE  .key
        LDI  A,#1
        ST   [IO:V_KSHIFT]
        BRA  .nk
.key:   ST   [IO:V_KCUR]
.nk:    INCR R0
        TRA  R1
        BNE  .col
.next:  INCR R2
        TRA  R3
        SHL  A
        OR   A,#1
        TAR  R3
        TRA  R2
        CMP  A,#8
        BNE  .row
        LDI  A,#0xFF
        ST   [IO:P_KROW]
        RET

; ---- getline: read a line into LINEBUF (0-terminated, V_LEN characters) with echo and a block cursor.
getline:
        LDI  A,#0
        ST   [IO:V_LEN]
.lp:    LDI  A,#CURSOR
        CALLR putcell
        CALLR getc
        ST   [IO:V_T1]
        CMP  A,#0x0D
        BEQ  .end
        CMP  A,#0x0A
        BEQ  .end
        CMP  A,#0x08
        BEQ  .bs
        CMP  A,#0x20
        BLO  .lp
        CMP  A,#0x7F
        BHS  .lp
        LD   [IO:V_LEN]
        CMP  A,#LINEMAX
        BHS  .lp
        PUSH Y
        LDP  Y,#LINEBUF
        ADDP Y
        LD   [IO:V_T1]
        ST   [Y]
        POP  Y
        LD   [IO:V_LEN]
        ADD  A,#1
        ST   [IO:V_LEN]
        LD   [IO:V_T1]
        CALLR putc
        JMPF .lp
.bs:    LD   [IO:V_LEN]
        BEQ  .lp
        SUB  A,#1
        ST   [IO:V_LEN]
        LDI  A,#' '
        CALLR putcell
        LD   [IO:V_COL]
        BNE  .bsc
        LD   [IO:V_ROW]             ; column 0 of a wrapped line: back to the last column of the row above
        SUB  A,#1                   ; (it holds the line's start, so it is on the screen; putc's BS stops at
        ST   [IO:V_ROW]             ; column 0)
        LDI  A,#COLS
        ST   [IO:V_COL]
.bsc:   LDI  A,#0x08
        CALLR putc
        JMPF .lp
.end:   LD   [IO:V_LEN]
        BEQ  .lp                    ; empty line: ignored (CR LF gives one line)
        LDI  A,#' '
        CALLR putcell               ; remove the cursor
        PUSH Y
        LDP  Y,#LINEBUF
        LD   [IO:V_LEN]
        ADDP Y
        LDI  A,#0
        ST   [Y]
        POP  Y
        LDI  A,#0x0D
        JMPF putc

; ---- hexval: A = character -> A = 0-15, or 0xFF if it is not a hex digit (either case).
hexval: CMP  A,#'0'
        BLO  .bad
        CMP  A,#'9' + 1
        BLO  .dig
        OR   A,#0x20                ; lower case
        CMP  A,#'a'
        BLO  .bad
        CMP  A,#'f' + 1
        BHS  .bad
        SUB  A,#'a' - 10
        RET
.dig:   SUB  A,#'0'
        RET
.bad:   LDI  A,#0xFF
        RET

; ---- skipsp: Y past spaces. Clobbers A.
skipsp: LD   [Y]
        CMP  A,#' '
        BNE  .done
        INC  Y
        BRA  skipsp
.done:  RET

; ---- gethex: skip spaces, read hex digits at Y into R1:R0 (last four count); R2 = number of digits.
gethex: CALLR skipsp
        LDI  R0,#0
        LDI  R1,#0
        LDI  R2,#0
.lp:    LD   [Y]
        CALLR hexval
        CMP  A,#16
        BHS  .done
        ST   [IO:V_T1]
        LDI  R3,#4
.sh:    SHL  R0
        TAR  R0
        ROL  R1
        TAR  R1
        DECR R3
        BNE  .sh
        LD   [IO:V_T1]
        OR   A,R0
        TAR  R0
        INC  Y
        INCR R2
        BRA  .lp
.done:  RET

; ---- docmd: run the command in LINEBUF.
docmd:  LDP  Y,#LINEBUF
        CALLR skipsp
        LD   [Y+]
        CMP  A,#':'
        BNE  .c1
        JMPF hexrec
.c1:    OR   A,#0x20                ; lower case
        CMP  A,#'d'
        BNE  .c2
        JMPF dump
.c2:    CMP  A,#'m'
        BNE  .c3
        JMPF modify
.c3:    CMP  A,#'g'
        BNE  .c4
        JMPF go
.c4:    CMP  A,#'c'
        BNE  .c5
        JMPF cls
.c5:    JMPF what

what:   LDP  Y,#MSG_WHAT
        JMPF puts_y

; ---- end of line check: Z = 1 if only spaces are left at Y.
eol:    CALLR skipsp
        LD   [Y]
        RET

; ---- D aaaa
dump:   CALLR gethex
        TRA  R2
        BNE  .ok
        JMPF what
.ok:    CALLR eol
        BEQ  .go
        JMPF what
.go:    MOV  YL,R0
        MOV  YH,R1
        LDI  A,#8
        ST   [IO:V_N2]
.line:  TRA  YH
        CALLR puthex
        TRA  YL
        CALLR puthex
        LDI  A,#8
        ST   [IO:V_N]
.byte:  LDI  A,#' '
        CALLR putc
        LD   [Y+]
        CALLR puthex
        LD   [IO:V_N]
        SUB  A,#1
        ST   [IO:V_N]
        BNE  .byte
        TRA  YL                     ; back 8 for the characters
        SUB  A,#8
        TAR  YL
        TRA  YH
        SBC  A,#0
        TAR  YH
        LDI  A,#' '
        CALLR putc
        LDI  A,#8
        ST   [IO:V_N]
.chr:   LD   [Y+]
        CMP  A,#0x20
        BLO  .dot
        CMP  A,#0x7F
        BLO  .pr
.dot:   LDI  A,#'.'
.pr:    CALLR putc
        LD   [IO:V_N]
        SUB  A,#1
        ST   [IO:V_N]
        BNE  .chr
        LDI  A,#0x0D
        CALLR putc
        LD   [IO:V_N2]
        SUB  A,#1
        ST   [IO:V_N2]
        BNE  .line
        RET

; ---- M aaaa bb bb ...  pass 1 checks every number and every address (protect), pass 2 stores; nothing
;      is stored if a byte would land in the monitor's own memory or past 0xFFFF (ERR) or a number is bad (?).
;      V_N / V_N2 hold the start address during pass 1.
modify: CALLR gethex
        TRA  R2
        BEQ  .bad
        TRA  R1
        CMP  A,#0x80
        BLO  .bad                   ; ROM
        TRA  R0
        ST   [IO:V_ADL]
        ST   [IO:V_N]
        TRA  R1
        ST   [IO:V_ADH]
        ST   [IO:V_N2]
        PUSH Y
.chk:   CALLR gethex                ; pass 1
        TRA  R2
        BEQ  .cend
        CMP  A,#3
        BHS  .badp
        CALLR protect
        TST  A,#0xFF
        BNE  .errp
        CALLR nextad
        BRA  .chk
.cend:  LD   [Y]                    ; stopped on something that is not a digit
        BNE  .badp
        POP  Y
        LD   [IO:V_N]
        ST   [IO:V_ADL]
        LD   [IO:V_N2]
        ST   [IO:V_ADH]
.next:  CALLR gethex                ; pass 2
        TRA  R2
        BEQ  .end
        LD   XL,[IO:V_ADL]
        LD   XH,[IO:V_ADH]
        ST   R0,[X+]
        TRA  XL
        ST   [IO:V_ADL]
        TRA  XH
        ST   [IO:V_ADH]
        BRA  .next
.end:   RET
.badp:  POP  Y
.bad:   JMPF what
.errp:  POP  Y
        LDP  Y,#MSG_ERR
        JMPF puts_y

; ---- protect: A = 1 if a store from M or Intel HEX may not write address V_ADH:V_ADL, else 0: the ROM
;      (< 0x8000, also after a wrap past 0xFFFF), the line buffer 0xFC00-0xFC4F, the stack page
;      0xFE00-0xFEFF (the monitor's return addresses), the port range 0xFF00-0xFF1F (a store there is
;      RAM, not a port: DL-016) and its variables 0xFFDC-0xFFEF. Clobbers A.
protect:
        LD   [IO:V_ADH]
        CMP  A,#0x80
        BLO  .yes
        CMP  A,#hi(LINEBUF)
        BEQ  .lbuf
        CMP  A,#hi(STACK)
        BEQ  .yes
        CMP  A,#0xFF
        BNE  .no
        LD   [IO:V_ADL]
        CMP  A,#0x20
        BLO  .yes                   ; 0xFF00-0xFF1F: RAM to a pointer store, never a port (DL-016)
        CMP  A,#0xDC
        BLO  .no
        CMP  A,#0xF0
        BLO  .yes
.no:    LDI  A,#0
        RET
.lbuf:  LD   [IO:V_ADL]
        CMP  A,#lo(LINEBUF) + LINEMAX + 1
        BHS  .no
.yes:   LDI  A,#1
        RET

; ---- nextad: V_ADH:V_ADL + 1 (wraps past 0xFFFF to 0x0000). Clobbers X.
nextad: LD   XL,[IO:V_ADL]
        LD   XH,[IO:V_ADH]
        INC  X
        TRA  XL
        ST   [IO:V_ADL]
        TRA  XH
        ST   [IO:V_ADH]
        RET

; ---- G aaaa
go:     CALLR gethex
        TRA  R2
        BEQ  .bad
        CALLR eol
        BNE  .bad
        MOV  XL,R0
        MOV  XH,R1
        CALL X
        JMPF warm                   ; SP and monitor state made sane again
.bad:   JMPF what

; ---- C: the boot's video set-up again (repairs font, palette, registers after a program)
cls:    JMPF vinit

; ---- getbyte: two hex digits at Y -> A; adds to V_CHK; V_HERR = 1 on a bad digit.
getbyte:
        LD   [Y+]
        CALLR hexval
        CMP  A,#16
        BHS  .bad
        SWAP A
        ST   [IO:V_T1]
        LD   [Y+]
        CALLR hexval
        CMP  A,#16
        BHS  .bad
        OR   A,[IO:V_T1]
        ST   [IO:V_T1]
        ADD  A,[IO:V_CHK]
        ST   [IO:V_CHK]
        LD   [IO:V_T1]
        RET
.bad:   LDI  A,#1
        ST   [IO:V_HERR]
        LDI  A,#0
        RET

; ---- :llaaaatt[dd..]cc  (Y is after the ':')
hexrec: LDI  A,#0
        ST   [IO:V_CHK]
        ST   [IO:V_HERR]
        CALLR getbyte
        ST   [IO:V_N]               ; length
        CALLR getbyte
        ST   [IO:V_ADH]
        CALLR getbyte
        ST   [IO:V_ADL]
        CALLR getbyte
        ST   [IO:V_TYPE]
        PUSH Y                      ; pass 1: digits, checksum, end of line
        LD   [IO:V_N]
        ADD  A,#1                   ; data + checksum
        TAR  R3
.p1:    PUSH R3
        CALLR getbyte
        POP  R3
        DECR R3
        BNE  .p1
        POP  Y
        LD   [IO:V_HERR]
        BNE  .err
        LD   [IO:V_CHK]
        BNE  .err
        PUSH Y                      ; the line must end after the checksum
        LD   [IO:V_N]
        SHL  A                      ; 2 characters per data byte; C = 1 if N >= 128 (checked by the length)
        ADD  A,#2
        ADDP Y
        CALLR eol
        POP  Y
        BNE  .err
        LD   [IO:V_TYPE]
        CMP  A,#1
        BEQ  .eof
        TST  A,#0xFF
        BNE  .err
        LD   [IO:V_N]
        BEQ  .done
        LD   R2,[IO:V_ADL]          ; every address of the record (protect), the start kept in R2 / R3
        LD   R3,[IO:V_ADH]
        LD   R1,[IO:V_N]
.pa:    PUSH R1
        CALLR protect
        POP  R1
        TST  A,#0xFF
        BNE  .err
        CALLR nextad
        DECR R1
        BNE  .pa
        TRA  R2
        ST   [IO:V_ADL]
        TRA  R3
        ST   [IO:V_ADH]
.p2:    CALLR getbyte               ; pass 2: store
        LD   XL,[IO:V_ADL]
        LD   XH,[IO:V_ADH]
        ST   [X+]
        TRA  XL
        ST   [IO:V_ADL]
        TRA  XH
        ST   [IO:V_ADH]
        LD   [IO:V_N]
        SUB  A,#1
        ST   [IO:V_N]
        BNE  .p2
.done:  RET
.eof:   LDP  Y,#MSG_OK
        JMPF puts_y
.err:   LDP  Y,#MSG_ERR
        JMPF puts_y

; ---- traps: BRK / IRQ (0x0008) and NMI (0x0010). Stack on entry: F, PCL, PCH (as RTI pops them).
trap_brk:
        ST   [IO:V_SAVEA]
        LDP  Y,#MSG_BRK
        BRA  trap
trap_nmi:
        ST   [IO:V_SAVEA]
        LDP  Y,#MSG_NMI
trap:   POP  A                      ; F
        POP  A
        ST   [IO:V_ADL]
        POP  A
        ST   [IO:V_ADH]
        LDP  X,#STACK
        MOV  SP,X
        PUSH Y
        CALLR resync
        POP  Y
        CALLR puts_y
        LD   [IO:V_ADH]
        CALLR puthex
        LD   [IO:V_ADL]
        CALLR puthex
        LDP  Y,#MSG_A
        CALLR puts_y
        LD   [IO:V_SAVEA]
        CALLR puthex
        LDI  A,#0x0D
        CALLR putc
        JMPF warm

; =====================================================================================================
; Data
PALETTE:                            ; bank 0, RGB332 (b7-5 R, b4-2 G, b1-0 B), PC text colours (PROPOSED)
        DB 0x00, 0x02, 0x14, 0x16, 0xA0, 0xA2, 0xA8, 0xB6   ; black blue green cyan red magenta brown grey
        DB 0x49, 0x4B, 0x5D, 0x5F, 0xE9, 0xEB, 0xFD, 0xFF   ; dark grey, light blue .. yellow, white
BANNER: DB "ISAAC NEWTOAST REV 4  SYSTEM ROM", 0x0D
        DB "D aaaa  M aaaa bb..  G aaaa  C  :hex", 0x0D
        DB "GAMES: G 1000 SNAKE  G 1008 BLOCKS", 0x0D, 0
MSG_WHAT: DB "?", 0x0D, 0
MSG_OK:   DB "OK", 0x0D, 0
MSG_ERR:  DB "ERR", 0x0D, 0
MSG_BRK:  DB "BRK ", 0
MSG_NMI:  DB "NMI ", 0
MSG_A:    DB " A=", 0

; Keyboard map (PROPOSED placeholder: the key legends and their matrix positions are the owner's
; design). Index = row * 8 + column (KROW bit = row, KCOL bit = column). 0 = no character.
; Row 7 column 0 is Shift (SHIFTKEY); with Shift down KEYMAP_S is used.
KEYMAP:
        DB '1', '2', '3', '4', '5', '6', '7', '8'
        DB '9', '0', 'A', 'B', 'C', 'D', 'E', 'F'
        DB 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N'
        DB 'O', 'P', 'Q', 'R', 'S', 'T', 'U', 'V'
        DB 'W', 'X', 'Y', 'Z', ' ', '.', ',', ':'
        DB '-', '+', '*', '/', '=', '?', '!', 0x22
        DB '(', ')', '<', '>', '#', '$', 0x27, ';'
        DB 0, 0x08, 0x0D, 0x1B, '@', '_', '%', '&'
KEYMAP_S:
        DB '!', '@', '#', '$', '%', '^', '&', '*'
        DB '(', ')', 'a', 'b', 'c', 'd', 'e', 'f'
        DB 'g', 'h', 'i', 'j', 'k', 'l', 'm', 'n'
        DB 'o', 'p', 'q', 'r', 's', 't', 'u', 'v'
        DB 'w', 'x', 'y', 'z', ' ', '>', '<', ';'
        DB '_', '=', '*', 0x5C, '+', '?', '|', 0x27
        DB '[', ']', '{', '}', '~', 0x60, 0x22, ':'
        DB 0, 0x08, 0x0D, 0x1B, '@', '_', '%', '&'

        ALIGN 256
        INCLUDE "font.inc"

; =====================================================================================================
; Games (PROPOSED, DL-037), started from the monitor: G 1000 = snake, G 1008 = falling blocks. They do
; not return: Esc on the keyboard re-enters the monitor (g_quit: video set-up, then warm).
        ORG  0x1000
GAMES:  JMPF sn_start               ; 0x1000
        ORG  0x1008
        JMPF bk_start               ; 0x1008
        ORG  0x1010
        INCLUDE "../games/lib/gamelib.inc"
        INCLUDE "../games/snake/snake.inc"
        INCLUDE "../games/blocks/blocks.inc"
