! DL-011 ALU A,[X]: an 8-bit operand in memory is combined straight from [X] (no LD/TAR into a register)
! EXPECT: 1=230 1=160 1=8 1=222 1=214 1=0 1=1 1=1 1=0 1=207 1=194 1=70 1=30 1=50 1=1
! ASM: ADD A,[X]
! ASM: SUB A,[X]
! ASM: AND A,[X]
! ASM: OR A,[X]
! ASM: XOR A,[X]
! ASM: CMP A,[X]
program alumem
  implicit none
  byte :: tab(8)
  byte, fast :: f
  integer*2, fast :: i
  byte, at(0x8300) :: g
  data tab /10, 20, 30, 40, 50, 60, 70, 80/
  f = 200
  i = 3
  g = 7
  call outp(1, f + tab(i))
  call outp(1, f - tab(i + 1))
  call outp(1, iand(f, tab(i)))
  call outp(1, ior(f, tab(i)))
  call outp(1, ieor(f, tab(i)))
  if (f < tab(i)) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (f >= tab(i + 1)) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (f > tab(i)) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  if (f == tab(i)) then
    call outp(1, 1)
  else
    call outp(1, 0)
  end if
  call outp(1, f + g)
  call outp(1, (f + 1) - g)
  call outp(1, tab(i) + tab(i + 1))
  call outp(1, tab(i - 0) + 0)
  call outp(1, tab(i - 1) + tab(i - 2) + 20)
  if (tab(i) == 30) call outp(1, 1)
end program alumem
