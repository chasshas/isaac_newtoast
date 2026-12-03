! variable shift counts
! EXPECT: 1=0x08 1=0x20 1=0x02 2=0x00 1=0x00 2=0x80 1=0x40
program shf
  implicit none
  integer*2 :: w
  integer*1 :: n
  byte :: b
  b = 1
  n = 3
  call outp(1, ishft(b, n))
  n = 5
  call outp(1, ishft(b, n))
  w = 0x200
  n = -8
  call outp(1, ishft(w, n))
  call outp(2, ishft(w, n) / 256)
  w = 1
  n = 15
  w = ishft(w, n)
  call outp(1, w)
  call outp(2, ishft(w, -8))
  b = 0x80
  n = -1
  call outp(1, ishft(b, n))
end program shf
