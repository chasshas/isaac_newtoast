! stdlib routines: puthex, mul8, rand, gotoxy/putc/vwait
! EXPECT: 5=0xE1 6=0x00 5=0x34
! SCREEN: 3,2 "A5"
program stl
  implicit none
  integer*2 :: p
  integer*1 :: seed
  call gotoxy(2, 3)
  call puthex(0xA5)
  p = mul8(15, 15)
  call outp(5, p)
  call outp(6, ishft(p, -8))
  call vwait
  call outp(5, 0x34)
end program stl
