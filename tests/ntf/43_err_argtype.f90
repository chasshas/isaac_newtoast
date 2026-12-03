! ERROR: does not match
subroutine s(x)
  implicit none
  integer*1 :: x
  x = 1
end subroutine s
program e4
  implicit none
  integer*2 :: w
  call s(w)
end program e4
