! LOGICAL operators with short circuit evaluation
! EXPECT: 1=1 1=0 1=1 1=0 1=1 1=1 1=2
integer function bump(c)
  implicit none
  integer*1 :: c
  call outp(3, 1)
  bump = 0
end function bump

program lg
  implicit none
  logical :: p, q
  integer*1 :: k
  p = .true.
  q = .false.
  call outp(1, 0 + 1)
  if (p .and. q) then
    call outp(1, 5)
  else
    call outp(1, 0)
  end if
  if (p .or. q) call outp(1, 1)
  if (.not. p .or. q) then
    call outp(1, 4)
  else
    call outp(1, 0)
  end if
  if (p .eqv. q) call outp(1, 7)
  if (p .neqv. q) call outp(1, 1)
  k = 1
  if ((k == 1) .or. (bump(k) == 0)) call outp(1, 1)
  call outp(1, 2)
end program lg
