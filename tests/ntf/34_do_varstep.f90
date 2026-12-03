! DO with a variable step (positive and negative) and bounds that change inside the loop
! EXPECT: 1=3 1=8 1=13 1=18 1=20 1=20 1=14 1=8 1=2 1=4 1=0 1=7 1=2
program vs
  implicit none
  integer :: i, k, n
  k = 5
  do i = 3, 20, k
    call outp(1, i)
  end do
  call outp(1, 20)
  k = -6
  do i = 20, 1, k
    call outp(1, i)
  end do
  n = 3
  do i = 1, n
    n = 10
    if (i == 1) call outp(1, 4)
  end do
  call outp(1, 0)
  call outp(1, i + 3)
  call outp(1, k + 8)
end program vs
