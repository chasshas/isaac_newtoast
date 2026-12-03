! bit intrinsics
! EXPECT: 1=0x0F 1=0xFF 1=0xF0 1=0xF0 1=0x33 1=0xF0 1=1 1=0x84 1=0x04 1=0x12 1=0x34 1=0xFC
program bits
  implicit none
  byte :: a, b
  integer*2 :: w
  a = 0x3F
  b = 0xCF
  call outp(1, iand(a, 0x0F))
  call outp(1, ior(a, b))
  call outp(1, ieor(a, 0xCF))
  call outp(1, not(0x0F))
  call outp(1, ishft(b, -2))
  call outp(1, ishft(a, 4))
  if (btest(a, 5)) call outp(1, 1)
  if (btest(a, 7)) call outp(1, 2)
  call outp(1, ibset(0x04, 7))
  call outp(1, ibclr(0x84, 7))
  w = ishftc(0x1234, 8, 16)
  call outp(1, w)
  call outp(1, ishft(w, -8))
  call outp(1, ishftc(a, 2))
end program bits
