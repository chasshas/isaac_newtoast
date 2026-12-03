! functions returning 8 and 16 bit values, nested calls, LOGICAL function
! EXPECT: 1=0x2C 2=0x01 1=11 1=1 1=0 1=6
integer*2 function dbl(x)
  implicit none
  integer*2 :: x
  dbl = x + x
end function dbl

integer*1 function inc1(x)
  implicit none
  integer*1 :: x
  inc1 = x + 1
end function inc1

logical function pos(x)
  implicit none
  integer*2 :: x
  pos = x > 0
end function pos

program fn
  implicit none
  integer*2 :: w
  integer*1 :: b
  w = 150
  call outp(1, dbl(w) + 44 - 44 + 0 )
  w = dbl(w)
  call outp(2, ishft(w, -8))
  b = 5
  call outp(1, inc1(inc1(b)) + 4)
  if (pos(w)) call outp(1, 1)
  if (pos(-w)) then
    call outp(1, 5)
  else
    call outp(1, 0)
  end if
  call outp(1, dbl(inc1(2)))
end program fn
