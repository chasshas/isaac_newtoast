! nested loops with EXIT and CYCLE
! EXPECT: 1=11 1=13 1=21 1=23 1=31 1=33 1=99
program excy
  implicit none
  integer :: i, j
  do i = 1, 5
    if (i == 4) exit
    do j = 1, 5
      if (j == 2) cycle
      if (j == 4) exit
      call outp(1, i * 10 + j)
    end do
  end do
  call outp(1, 99)
end program excy
