! arrays passed to subroutines (assumed size) and array elements as arguments
! EXPECT: 1=15 1=4 1=0 1=2 1=13
subroutine fill(a, n)
  implicit none
  integer*1 :: a(*)
  integer*1 :: n
  integer :: i
  do i = 1, n
    a(i) = i
  end do
end subroutine fill

integer*2 function total(a, n)
  implicit none
  integer*1 :: a(*)
  integer*1 :: n
  integer :: i
  total = 0
  do i = 1, n
    total = total + a(i)
  end do
end function total

subroutine inc(x)
  implicit none
  integer*1 :: x
  x = x + 1
end subroutine inc

program arrarg
  implicit none
  integer*1 :: v(8)
  integer*1 :: five
  five = 5
  call fill(v, five)
  call outp(1, total(v, five))
  call outp(1, v(4))
  v(1) = 0
  call outp(1, v(1))
  call inc(v(1))
  call inc(v(1))
  call outp(1, v(1))
  call inc(v(five))
  call inc(v(five))
  call inc(v(five))
  call inc(v(five))
  call outp(1, v(5) + 4)
end program arrarg
