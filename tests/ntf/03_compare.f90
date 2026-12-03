! signed and unsigned compares, mixed widths
! EXPECT: 1=1 1=0 1=1 1=1 1=1 1=0 1=1 1=1 1=0 1=1 1=1
program cmp
  implicit none
  integer*1 :: a
  byte :: u
  integer*2 :: w, z
  logical :: l
  a = -3
  u = 200
  w = -1000
  z = 5
  if (a < 2) call outp(1, 1)
  if (a > 2) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (u > 100) call outp(1, 1)
  if (w < z) call outp(1, 1)
  if (w <= -1000) call outp(1, 1)
  if (w >= z) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (a < w + 1000 + 3 + 3) call outp(1, 1)
  if (u > a) call outp(1, 1)
  l = u < a
  if (l) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (a /= -4 .and. w == -1000) call outp(1, 1)
  if (z .ge. 5 .and. z .le. 5) call outp(1, 1)
end program cmp
