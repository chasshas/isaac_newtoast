! byte -> word multiply by powers of two and constant shifts of 8 or more
! EXPECT: 1=0 2=50 1=0 2=200 1=0 2=80 1=200 1=0 1=52 1=18 1=128 1=1
program zs
  implicit none
  byte :: y
  integer*2 :: w
  y = 200
  w = int2(y) * 64
  call outp(1, w)
  call outp(2, ishft(w, -8))
  w = int2(y) * 256
  call outp(1, w)
  call outp(2, ishft(w, -8))
  y = 5
  w = int2(y) * 4096
  call outp(1, w)
  call outp(2, ishft(w, -8))
  w = 0x34C8
  call outp(1, ishft(w, -8) + 0 - 0x34 + 0xC8)
  call outp(1, ishft(w, 8) + 0)
  w = 0x1234
  call outp(1, w)
  call outp(1, ishft(w, -8))
  y = 3
  w = int2(y) * 128
  call outp(1, w + 0)
  call outp(1, ishft(w, -8))
end program zs
