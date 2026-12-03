! inline ASM: one-liner and block with variable addresses
! EXPECT: 1=1 1=43 1=0x2B
program inl
  implicit none
  integer*1 :: v
  integer*1, fast :: f
  v = 42
  f = 42
  asm 'LDI A,#1'
  asm 'ST [IO:1]'
  asm
    LD  [IO:{f.io}]
    ADD A,#1
    ST  [IO:{f.io}]
  end asm
  call outp(1, f)
  asm
    LDI XH,#hi({v})
    LDI XL,#lo({v})
    LD  A,[X]
    ADD A,#1
    ST  [X]
  end asm
  call outp(1, v)
end program inl
