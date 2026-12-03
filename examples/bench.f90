! EXPECT: 1=53 2=1 3=204
! MAXSTEPS: 400000
! Benchmark: sieve of Eratosthenes (2..250) and a bubble sort of 24 pseudo-random bytes.
! Port 1 <- number of primes, port 2 <- 1 when sorted, port 3 <- low byte of the checksum of the sorted bytes.
program bench
  implicit none
  byte :: flag(250)
  byte :: v(24)
  integer :: i, j, n, t
  integer*2 :: total
  logical :: swapped

  do i = 1, 250
    flag(i) = 1
  end do
  do i = 2, 15
    if (flag(i) == 1) then
      do j = i * i, 250, i
        flag(j) = 0
      end do
    end if
  end do
  n = 0
  do i = 2, 250
    n = n + flag(i)
  end do
  call outp(1, n)

  do i = 1, 24
    v(i) = rand()
  end do
  do
    swapped = .false.
    do j = 1, 23
      if (v(j) > v(j + 1)) then
        t = v(j)
        v(j) = v(j + 1)
        v(j + 1) = t
        swapped = .true.
      end if
    end do
    if (.not. swapped) exit
  end do
  t = 1
  total = 0
  do i = 1, 23
    if (v(i) > v(i + 1)) t = 0
    total = total + v(i)
  end do
  total = total + v(24)
  call outp(2, t)
  call outp(3, total)
end program bench
