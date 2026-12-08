! Division by zero is not trapped: quotient -1, remainder = dividend, for either sign of the dividend
! (ntf_divs16 gave +1 for a negative dividend before 2026-12-08)
! EXPECT: 1=0xFF 1=0xFF 1=0xFF 1=0xFF 1=0xFF 1=0xFF 1=0xF9 1=0xFF 1=0x07 1=0x00 1=0xFF 1=0xFF 1=0x00 1=0x80
program divzero
  implicit none
  integer :: v, z, r
  integer*1 :: w, z8
  z = 0
  z8 = 0
  v = -7
  r = v / z
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  v = 7
  r = v / z
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  w = -7
  r = w / z8
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  v = -7
  r = mod(v, z)
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  v = 7
  r = mod(v, z)
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  v = -32768
  r = v / z
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
  r = mod(v, z)
  call outp(1, iand(r, 255))
  call outp(1, iand(ishft(r, -8), 255))
end program divzero
