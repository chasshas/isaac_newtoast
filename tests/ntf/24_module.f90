! MODULE variables used from several units
! EXPECT: 1=4 1=14 1=3
module state
  implicit none
  integer*1 :: cnt
  integer*2 :: big
  integer*1 :: tbl(3)
end module state

subroutine tick
  use state
  implicit none
  cnt = cnt + 1
  big = big + 10
end subroutine tick

program mdl
  use state
  implicit none
  cnt = 3
  big = 4
  tbl(3) = 3
  call tick
  call outp(1, cnt)
  call outp(1, big)
  call outp(1, tbl(3))
end program mdl
