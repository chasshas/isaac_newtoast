! PRINT lowered to the text screen
! SCREEN: 0,0 "HELLO 123"
! SCREEN: 1,0 "-42 -1"
! SCREEN: 2,5 "X"
program prt
  implicit none
  integer*2 :: n
  integer*1 :: b
  n = 123
  print *, 'HELLO ', n
  b = -42
  print *, b, ' ', -1
  call gotoxy(5, 2)
  call putc(88)
end program prt
