! DL-011 LD r,[IO:k]: fast-page / PORT operands go straight into R1/R2 (and X pointers), A stays intact
! EXPECT: 1=116 2=14 1=209 1=7 1=88 1=1 1=44 2=0
! IN: 5=9
! ASM: LD R1,[IO:
! ASM: LD R2,[IO:
! ASM: LD R3,[IO:
! ASM: LD XL,[IO:
! ASM: LD XH,[IO:
program regload
  implicit none
  integer*2, fast :: p, q, r
  byte, fast :: f
  integer*1, port(0x05) :: jy
  integer*1 :: tgt, cell(3)
  integer*2 :: ptr
  pointer (ptr, tgt)
  p = 1000
  q = 300
  f = 200
  r = (p * 4) - q
  call outp(1, r)
  call outp(2, ishft(r, -8))
  call outp(1, f + jy)
  cell(1) = 7
  cell(2) = 88
  cell(3) = 1
  ptr = loc(cell(1))
  call outp(1, tgt)
  ptr = ptr + 1
  call outp(1, tgt)
  ptr = ptr + 1
  call outp(1, tgt)
  r = 300
  r = r + (p * 4) - 4000 + q - 556
  call outp(1, r)
  call outp(2, ishft(r, -8))
end program regload
