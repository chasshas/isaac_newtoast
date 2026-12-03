! DO with negative step, zero trip, variable bounds, loop var after exit
! EXPECT: 1=5 1=3 1=1 1=100 1=10 1=5 1=1 1=4 1=7 1=4 1=1 1=1 1=0 1=9
program doloops
  implicit none
  integer :: i, n, s
  do i = 5, 1, -2
    call outp(1, i)
  end do
  s = 0
  do i = 10, 1
    s = s + 1
  end do
  call outp(1, s + 100)
  n = 4
  do i = 1, n
    s = s + i
  end do
  call outp(1, s)
  call outp(1, i)
  do i = 1, 7, 3
    call outp(1, i)
  end do
  do i = n, 1, -3
    call outp(1, i)
  end do
  call outp(1, s - 10 + 1)
  n = 0
  do i = 1, n
    call outp(1, 99)
  end do
  call outp(1, 0)
  call outp(1, 9)
end program doloops
