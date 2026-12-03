! 8-bit wrap-around arithmetic
! EXPECT: 1=200 1=44 1=100 1=156 1=5 1=241 1=120
program arith8
  implicit none
  integer*1 :: a, b
  byte :: u, v
  a = 100
  b = 100
  call outp(1, a + b)
  u = 200
  v = 100
  call outp(1, u + v)
  call outp(1, u - v)
  call outp(1, v - u)
  a = -5
  call outp(1, -a)
  call outp(1, a * 3)
  call outp(1, u - 80)
end program arith8
