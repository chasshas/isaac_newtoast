! pointer-walk loops: Cray pointer advanced with p = p + 1 (compiled onto Y with [Y+])
! EXPECT: 1=2 1=4 1=16 1=8 1=72
subroutine fillw(dst, n)
  implicit none
  integer*1 :: dst(*)
  integer*1 :: n
  integer*1 :: cur
  integer*2 :: p
  integer :: i
  pointer (p, cur)
  p = loc(dst(1))
  do i = 1, n
    cur = i * 2
    p = p + 1
  end do
end subroutine fillw

program pw
  implicit none
  integer*1 :: buf(8), cur, k, total
  integer*2 :: p
  integer :: i
  pointer (p, cur)
  call fillw(buf, 8)
  call outp(1, buf(1))
  call outp(1, buf(2))
  call outp(1, buf(8))
  p = loc(buf(1))
  total = 0
  do i = 1, 8
    total = total + cur
    p = p + 1
  end do
  call outp(1, p - loc(buf(1)))
  call outp(1, total)
end program pw
