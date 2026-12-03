! Case-insensitive source, '&' continuation lines, ! comments and mixed-case keywords
! EXPECT: 1=21 1=7
PROGRAM CaseTest
  IMPLICIT NONE
  Integer*1 :: Alpha, beta   ! trailing comment
  alpha = 3
  BETA = 4
  Call OutP(1, (ALPHA + beta) * &
            3)
  If (alpha .Lt. beta .And. &
      beta .GT. 0) Then
    CALL outp(1, 7)
  End If
End Program CaseTest
