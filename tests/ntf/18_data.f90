! DATA initialisation: scalars, arrays, repeat counts, character strings
! EXPECT: 1=7 1=3 1=3 1=0 1=1 1=2 1=72 1=105 1=200 2=1
program dat
  implicit none
  integer*1 :: a, tab(5)
  byte :: msg(2)
  integer*2 :: w
  data a /7/
  data tab /3, 3, 0, 1, 2/
  data msg /'Hi'/
  data w /456/
  call outp(1, a)
  call outp(1, tab(1))
  call outp(1, tab(2))
  call outp(1, tab(3))
  call outp(1, tab(4))
  call outp(1, tab(5))
  call outp(1, msg(1))
  call outp(1, msg(2))
  call outp(1, w)
  call outp(2, ishft(w, -8))
end program dat
