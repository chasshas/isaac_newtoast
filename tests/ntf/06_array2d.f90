! 2-D arrays are column-major; checked through raw memory at a fixed address
! EXPECT: 1=11 1=21 1=12 1=22 1=13 1=23 1=22 1=7
program arr2
  implicit none
  integer*1, at(0x8300) :: m(2, 3)
  integer :: i, j
  do j = 1, 3
    do i = 1, 2
      m(i, j) = i * 10 + j
    end do
  end do
  do i = 0, 5
    call outp(1, peek(0x8300 + i))
  end do
  call outp(1, m(2, 2))
  call outp(1, 7)
end program arr2
