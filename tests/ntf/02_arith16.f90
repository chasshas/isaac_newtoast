! 16-bit arithmetic through a by-reference helper
! EXPECT: 1=0x10 2=0x27 1=200 2=175 1=88 2=158 1=64 2=1
subroutine out16(x)
  implicit none
  integer*2 :: x
  call outp(1, x)
  call outp(2, ishft(x, -8))
end subroutine out16

program arith16
  implicit none
  integer*2 :: a, b, c
  a = 10000
  b = 20000
  call out16(a)
  c = a + b + 15000
  call out16(c)
  c = a - b - 15000
  call out16(c)
  c = a * 3 + 8 * 40
  c = 300 + 20
  call out16(c)
end program arith16
