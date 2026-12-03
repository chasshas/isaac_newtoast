! by-reference arguments: swap, accumulate, function results, expression args
! EXPECT: 1=2 1=1 1=42 1=9 1=49
subroutine swap(a, b)
  implicit none
  integer*1 :: a, b
  integer*1 :: t
  t = a
  a = b
  b = t
end subroutine swap

subroutine addto(acc, x)
  implicit none
  integer*2 :: acc, x
  acc = acc + x
end subroutine addto

integer*2 function sq(n)
  implicit none
  integer*2 :: n
  sq = n * n
end function sq

program byref
  implicit none
  integer*1 :: p, q
  integer*2 :: s, k
  p = 1
  q = 2
  call swap(p, q)
  call outp(1, p)
  call outp(1, q)
  s = 40
  k = 2
  call addto(s, k)
  call outp(1, s)
  call outp(1, sq(3))
  call outp(1, sq(3) + sq(2) * 10 + sq(1) * 0 )
end program byref
