! ERROR: recursion
subroutine a(n)
  implicit none
  integer :: n
  call b(n)
end subroutine a
subroutine b(n)
  implicit none
  integer :: n
  call a(n)
end subroutine b
program e2
  implicit none
  integer :: k
  k = 1
  call a(k)
end program e2
