! block IF / ELSE IF / ELSE chains and logical IF with CALL
! EXPECT: 1=1 1=2 1=3 1=4
program ifc
  implicit none
  integer*1 :: k
  do k = 1, 4
    if (k == 1) then
      call outp(1, 1)
    else if (k == 2) then
      call outp(1, 2)
    else if (k == 3) then
      call outp(1, 3)
    else
      call outp(1, 4)
    end if
  end do
end program ifc
