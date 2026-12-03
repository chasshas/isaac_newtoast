! PORT declarations, INP and OUTP; scripted joystick reads
! EXPECT: 2=65 2=66 5=1 3=10 3=20
! IN: 4=10,4=20,5=65
program prt
  implicit none
  integer*1, port(0x02) :: vdata
  integer*1, port(0x05) :: jy
  integer*1 :: a
  vdata = 65
  vdata = jy + 1
  jy = 1
  a = inp(4)
  call outp(3, a)
  call outp(3, inp(4))
end program prt
