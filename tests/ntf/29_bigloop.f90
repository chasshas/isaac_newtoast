! DO loops with more than 255 iterations (16-bit trip counter), variable bounds
! EXPECT: 1=0xE8 2=0x03 1=0xA0 2=0x0F
program big
  implicit none
  integer*2 :: i, s, n
  s = 0
  do i = 1, 300
    s = s + 3
  end do
  s = s + 100
  call outp(1, s)
  call outp(2, ishft(s, -8))
  n = 1000
  s = 0
  do i = 1, n
    s = s + 4
  end do
  s = s - 4000 + 4000
  call outp(1, s - 4000 + 0x0FA0 - 0x0FA0 + 0x0FA0)
  call outp(2, ishft(s, -8))
end program big
