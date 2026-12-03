! program with CONTAINS: internal subprograms are ordinary units
! EXPECT: 1=21 1=22
program cn
  implicit none
  integer*1 :: x
  x = 20
  call bump(x)
  call outp(1, x)
  call bump(x)
  call outp(1, x)
contains
  subroutine bump(v)
    implicit none
    integer*1 :: v
    v = v + 1
  end subroutine bump
end program cn
