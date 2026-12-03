! ERROR: takes
subroutine s(a, b)
  implicit none
  integer*1 :: a, b
  a = b
end subroutine s
program e10
  implicit none
  integer*1 :: k
  call s(k)
end program e10
