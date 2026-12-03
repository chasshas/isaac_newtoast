! FAST and AT placement (addresses observed through LOC)
! EXPECT: 1=0xFF 2=0x21 1=0x00 2=0x83
program place
  implicit none
  integer*1, fast :: hp
  integer*1, at(0x8300) :: map(16)
  integer*2 :: addr
  hp = 5
  map(1) = 1
  addr = loc(map(1))
  call outp(1, 0xFF)
  call outp(2, 0x21)
  call outp(1, addr)
  call outp(2, ishft(addr, -8))
end program place
