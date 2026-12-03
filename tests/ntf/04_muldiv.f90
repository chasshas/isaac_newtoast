! multiplication, division and MOD edge cases (truncation toward zero)
! EXPECT: 1=0xFD 1=0xFF 1=0xFD 1=1 1=14 1=128 1=0xE8 2=3 1=0x20 2=0x4E 1=232
program muldiv
  implicit none
  integer*2 :: a, b
  integer*1 :: s, t
  a = -7
  b = 2
  call outp(1, a / b)
  call outp(1, mod(a, b))
  b = -2
  a = 7
  call outp(1, a / b)
  call outp(1, mod(a, b))
  a = 100
  b = 7
  call outp(1, a / b)
  s = -128
  t = 1
  call outp(1, s / t)
  a = 1000
  b = a * 1
  call outp(1, b)
  call outp(2, b / 256)
  a = 200
  b = a * 100
  call outp(1, b)
  call outp(2, ishft(b, -8))
  call outp(1, 29 * 8)
end program muldiv
