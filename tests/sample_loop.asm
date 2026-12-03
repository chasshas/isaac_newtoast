; sample: count R0 down from 3 to 0, then store 0x42 to IO:0
        LDI R0,#3
loop:   TRA R0
        SUB A,#1
        TAR R0
        BNE loop
        LDI A,#0x42
        ST [IO:0]
        HLT
