! DL-011 ST r,[X]: values parked in R1/R3 while the address is built, then stored without going through A
! EXPECT: 1=201 1=200 1=99 1=93 2=2 1=233 2=3
! ASM: ST R1,[X]
! ASM: ST R1,[X+]
! ASM: ST R3,[X]
subroutine put16(a, b)
  implicit none
  integer*2 :: a, b
  a = b * 2 + 1
end subroutine put16

program stor
  implicit none
  byte :: tab(8)
  byte, fast :: f
  integer*2, fast :: i, k
  integer*2 :: w, pw
  integer*2 :: wide
  pointer (pw, wide)
  i = 2
  f = 200
  tab(i) = f + 1
  tab(i + 1) = f
  tab(i + 2) = 99
  call outp(1, tab(2))
  call outp(1, tab(3))
  call outp(1, tab(4))
  pw = loc(w)
  wide = i * 300 + 5
  call outp(1, w)
  call outp(2, ishft(w, -8))
  call put16(k, i * 250)
  call outp(1, k)
  call outp(2, ishft(k, -8))
end program stor
