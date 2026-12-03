! Cray pointers: scalar and array pointees, LOC, pointer arithmetic
! EXPECT: 1=7 1=9 1=3 1=20 1=21 1=22 1=38
program ptr
  implicit none
  integer*1 :: x, y, buf(4), tgt
  integer*1 :: cur(4)
  integer*2 :: p, q
  pointer (p, tgt)
  pointer (q, cur)
  x = 7
  y = 9
  p = loc(x)
  call outp(1, tgt)
  p = loc(y)
  call outp(1, tgt)
  tgt = 3
  call outp(1, y)
  buf(1) = 20
  buf(2) = 21
  buf(3) = 22
  buf(4) = 30
  q = loc(buf(1))
  call outp(1, cur(1))
  call outp(1, cur(2))
  q = q + 2
  call outp(1, cur(1))
  call outp(1, cur(2) + 8)
end program ptr
