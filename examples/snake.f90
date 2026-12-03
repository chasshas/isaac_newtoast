! Snake frame loop in NTF Fortran: same game as tests/game_sim.asm.
! Reads the joystick once per frame (1 = right, 2 = down, 0 = none), moves the head,
! draws '*' at VRAM address y*64 + x through VADDR_L / VADDR_H / VDATA, waits on STATUS.BUSY.
! The head position and frame counter live at the same fast-page addresses as in the asm version.
subroutine draw_head(x, y)
  implicit none
  byte :: x, y
  byte, port(0x07) :: status
  byte, port(0x00) :: vaddr_l
  byte, port(0x01) :: vaddr_h
  byte, port(0x02) :: vdata
  integer*2 :: addr
  addr = int2(y) * 64 + x
  do while (btest(status, 7))
  end do
  vaddr_l = addr
  vaddr_h = ishft(addr, -8)
  do while (btest(status, 7))
  end do
  vdata = 42
end subroutine draw_head

program snake
  implicit none
  byte, port(0x05) :: joy
  byte, at(0xFF20) :: headx
  byte, at(0xFF21) :: heady
  byte, at(0xFF22) :: slen
  byte, at(0xFF23) :: frames
  byte, at(0x8100) :: body(16)
  byte :: j
  integer :: i

  headx = 10
  heady = 5
  slen = 3
  frames = 0
  do i = 1, 16
    body(i) = 0
  end do

  do
    j = joy
    if (j /= 0) then
      if (j == 1) then
        headx = headx + 1
      else
        heady = heady + 1
      end if
    end if
    call draw_head(headx, heady)
    frames = frames + 1
    if (frames > 8) exit
  end do
end program snake
