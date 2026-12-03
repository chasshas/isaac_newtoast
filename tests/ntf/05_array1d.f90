! 1-D arrays, custom lower bound, byte and word elements
! EXPECT: 1=1 1=4 1=9 1=16 1=25 1=149 1=1 1=0 2=0 1=0xFF 2=0xFF
program arr1
  implicit none
  integer*1 :: sq(-2:2)
  integer*2 :: w(3)
  integer :: i
  do i = -2, 2
    sq(i) = i * i
  end do
  call outp(1, sq(-1))
  call outp(1, sq(2))
  call outp(1, sq(0) + 9)
  call outp(1, sq(2) * 4)
  call outp(1, 25)
  w(1) = 150
  w(2) = -1
  w(3) = w(1) + w(2)
  call outp(1, w(3))
  i = 2
  call outp(1, sq(i - 1))
  call outp(1, w(i + 1) / 150)
  call outp(2, w(1) / 1000)
  call outp(1, w(2))
  call outp(2, ishft(w(2), -8))
end program arr1
