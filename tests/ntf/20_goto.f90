! numeric labels, GOTO, labelled DO with shared terminal statement
! EXPECT: 1=1 1=2 1=3 1=6 1=9
program gt
  implicit none
  integer :: i, j, n
  n = 0
10 n = n + 1
  call outp(1, n)
  if (n < 3) goto 10
  n = 0
  do 20 i = 1, 3
    do 20 j = 1, 2
      n = n + 1
20 continue
  call outp(1, n)
  goto 30
  call outp(1, 77)
30 continue
  call outp(1, 9)
end program gt
