! SELECT CASE with values, ranges, lists and DEFAULT
! EXPECT: 1=1 1=2 1=3 1=3 1=5 1=5
program sel
  implicit none
  integer :: k
  integer*1 :: b
  do k = 0, 12, 3
    select case (k)
    case (0)
      call outp(1, 1)
    case (1:4)
      call outp(1, 2)
    case (5, 6, 9)
      call outp(1, 3)
    case (:11)
      call outp(1, 4)
    case default
      call outp(1, 5)
    end select
  end do
  b = -5
  select case (b)
  case (-10:-1)
    call outp(1, 5)
  case default
    call outp(1, 6)
  end select
end program sel
