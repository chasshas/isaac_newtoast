! PEEK / POKE on RAM and the fast page
! EXPECT: 1=0x5A 1=0x5B 1=0x77 1=0x78
program pk
  implicit none
  integer :: a
  a = 0x8400
  call poke(a, 0x5A)
  call poke(0x8401, 0x5B)
  call poke(0xFF80, 0x77)
  call outp(1, peek(0x8400))
  call outp(1, peek(a + 1))
  call outp(1, peek(0xFF80))
  call poke(0xFF81, peek(0xFF80) + 1)
  call outp(1, peek(0xFF81))
end program pk
