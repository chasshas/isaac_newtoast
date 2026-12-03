! MIN, MAX, ABS, INT1, INT2 and mixed-type conversions
! EXPECT: 1=3 1=9 1=7 1=5 1=200 1=3 1=44 2=1 1=249 2=255 1=200 2=255
program mm
  implicit none
  integer*1 :: a, b
  byte :: u
  integer*2 :: w
  a = -7
  b = 3
  w = 300
  u = 200
  call outp(1, min(a, b) + 10)
  call outp(1, max(5, 9, b))
  call outp(1, abs(a))
  call outp(1, abs(-5))
  call outp(1, max(u, 100))
  call outp(1, min(b, 7))
  call outp(1, int1(w))
  call outp(2, ishft(int2(w), -8))
  call outp(1, int2(a))
  call outp(2, ishft(int2(a), -8))
  call outp(1, int1(u))
  call outp(2, ishft(int2(int1(u)), -8))
end program mm
