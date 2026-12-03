! COMMON blocks shared between program units
! EXPECT: 1=9 1=12 1=7 1=5
subroutine setup
  implicit none
  integer*1 :: k, m
  integer*2 :: tot
  common /blk/ k, m, tot
  k = 9
  m = 3
  tot = 12
end subroutine setup

subroutine show
  implicit none
  integer*1 :: x, y
  integer*2 :: t
  common /blk/ x, y, t
  call outp(1, x)
  call outp(1, t)
  y = y + 4
end subroutine show

program cm
  implicit none
  integer*1 :: k, m
  integer*2 :: tot
  common /blk/ k, m, tot
  call setup
  call show
  call outp(1, m)
  m = 5
  call outp(1, m)
end program cm
