! A port read right after a write to the same port is kept: the read returns the port's input
! register, not the value written (peephole ST [IO:k] ; LD [IO:k] applies to fast RAM only)
! EXPECT: 5=7 2=41 2=4
! IN: 5=40
! ASM: ST [IO:0x05] ; LD [IO:0x05]
! NOASM: ST [IO:0x20] ; LD [IO:0x20]
program portkeep
  implicit none
  integer*1, port(0x05) :: jy
  integer*1, fast :: f
  integer*1 :: a, b
  jy = 7
  a = jy
  b = a + 1
  call outp(2, b)
  f = 3
  a = f
  b = a + 1
  call outp(2, b)
end program portkeep
