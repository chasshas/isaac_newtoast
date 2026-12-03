! PARAMETER constants in sizes, expressions and conditions
! EXPECT: 1=24 1=8 1=3 1=12
program prm
  implicit none
  integer, parameter :: n = 4
  integer*1, parameter :: w = n * 2
  integer*1 :: a(n * 2), i
  integer :: k
  parameter (k = 3)
  do i = 1, w
    a(i) = i * 3
  end do
  call outp(1, a(w))
  call outp(1, w)
  call outp(1, k)
  call outp(1, a(n))
end program prm
