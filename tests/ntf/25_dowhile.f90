! DO WHILE and the infinite DO with EXIT
! EXPECT: 1=1 1=2 1=4 1=8 1=16 1=5
program dw
  implicit none
  integer*2 :: n, c
  n = 1
  do while (n < 20)
    call outp(1, n)
    n = n * 2
  end do
  c = 0
  do
    c = c + 1
    if (c >= 5) exit
  end do
  call outp(1, c)
end program dw
