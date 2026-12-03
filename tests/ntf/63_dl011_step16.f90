! DL-011: 16-bit v = v +/- constant on a fast-page variable is LD/ADD/ST per byte (carry rides through LD/ST)
! EXPECT: 1=4 2=1 1=216 2=0 1=0 2=1 1=255 2=0 1=4 2=1 1=249 2=255 1=200 2=0 1=20
! ASM: ADD A,#0x0A ; ST [IO:
! ASM: SBC A,#0x00 ; ST [IO:
! NOASM: ADD A,#0x0A ; TAR R0
program step16
  implicit none
  integer*2, fast :: v
  integer*2, fast :: s, n
  v = 250
  v = v + 10
  call outp(1, v)
  call outp(2, ishft(v, -8))
  v = v - 44
  call outp(1, v)
  call outp(2, ishft(v, -8))
  v = 255
  v = 1 + v
  call outp(1, v)
  call outp(2, ishft(v, -8))
  v = v - 1
  call outp(1, v)
  call outp(2, ishft(v, -8))
  v = v + 5
  call outp(1, v)
  call outp(2, ishft(v, -8))
  v = v - 267
  call outp(1, v)
  call outp(2, ishft(v, -8))
  s = 0
  n = 0
  do v = 1, 200
    s = s + 1
    n = n + 1
  end do
  call outp(1, s)
  call outp(2, ishft(s, -8))
  call outp(1, v - 181)
end program step16
