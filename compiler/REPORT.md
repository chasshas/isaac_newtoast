# NTF 보고서: Isaac Newtoast용 Fortran 부분집합 컴파일러

작성일 2026-12-03. 모든 수치는 이 서버에서 실제로 측정한 값이다. ISA(`isaac_newtoast.isa`), CPU 의미, `microcode.py`, 어셈블러는 **변경하지 않았다**
(루프 카운트: 명령어 줄 73, 니모닉 46, 오피코드 71/256, 인코딩 18000/65536 — 작업 전과 동일).

## 1. 결과 요약
| 항목 | 결과 |
|---|---|
| 컴파일러 | `compiler/ntf.py` (렉서, 파서, 의미 검사, 코드 생성, 피프홀, 분기 완화, CLI `--run`), 런타임 `lib/ntf_rt.asm` |
| 테스트 | `tests/ntf/*.f90` 48개 + `examples/*.f90` 2개 = 50개 프로그램 (그중 컴파일 오류 기대 11개), 전부 통과 |
| 난수 검증 | 정수식 600개 + 비교식 450개를 Python 기준 모델과 비교, 불일치 0 |
| 실전 증명 | `examples/snake.f90`의 VRAM/포트 쓰기 27개가 `tests/game_sim.asm`과 동일 |
| 마이크로코드 락스텝 | 컴파일된 프로그램 7개에서 `microcode.lockstep(img, 400000)` 통과 |
| `tools/loop.sh` | `ntf` 단계 추가, 12개 단계 모두 PASS (`failing_stages=0`); `tests/test_cpu.py`는 `unit_tests` 단계에서 PASS |
| 문서 | `FORTRAN.md`(영문 레퍼런스), `isaac_newtoast_isa_rev3_decisions.md` 끝에 "NTF Fortran compiler" 절 추가 |

## 2. 만든 것
- `compiler/ntf.py`: Fortran 90 자유형식, F77 의미. 타입 INTEGER*1/BYTE/INTEGER*2/LOGICAL, 1·2차원 배열(열 우선, 임의 하한), PARAMETER, DATA, COMMON, MODULE/USE,
  PROGRAM/SUBROUTINE/FUNCTION/CONTAINS, IF/ELSE IF/ELSE, 논리 IF, DO(음수·가변 step, 라벨형, DO WHILE, 무한 DO), EXIT/CYCLE, GOTO, SELECT CASE, 연산자·내장함수 일체.
  확장: Cray 포인터(`POINTER (p, buf)`), PEEK/POKE, INP/OUTP, `PORT(k)` 변수, `FAST`/`AT(addr)`, 인라인 `ASM`, stdlib 호출, `PRINT *`.
  오류는 `파일:줄:열: error: 메시지`. REAL/DOUBLE/COMPLEX/CHARACTER 변수, 실수 리터럴, `**`, 재귀(호출 순환 표시), 미선언 변수, IMPLICIT NONE 누락, 인자 형식·개수 불일치는 모두 컴파일 오류.
- 분기 완화: 분기를 기호 형태로 내고, 어셈블러가 "crosses page"를 보고하면 그 분기만 `BxxF`로 바꿔 다시 어셈블한다(반복). 긴 분기 자체가 페이지 경계에 걸리면 `ALIGN 256`으로 옮긴다.
  긴 분기는 X를 망가뜨리므로 컴파일러는 분기 사이에 X를 살려 두지 않는다. 실제로 `ntf_copy`(X를 쓰는 루틴)에서 이 문제가 한 번 났고, 루틴을 `ALIGN 32`로 한 페이지 안에 두어 고쳤다.
  `tests/ntf/37_long_branch.f90`은 256바이트를 넘는 IF 본문으로 완화 2건을 실제로 일으킨다.
- 코드 생성: 8비트 값은 A, 16비트 값은 R3:A. 모든 변수·인자 슬롯·임시값은 정적 배치(스택에는 복귀 주소와 식 스필만). 1차 생성에서 변수 사용 횟수(루프 깊이 가중)를 세고 2차 생성에서
  자주 쓰는 스칼라를 빠른 페이지(0xFF20-0xFFE7)에 둔다. 인자는 참조 전달(슬롯에 주소 저장). 모든 호출 지점이 같은 주소를 넘기는 인자는 슬롯을 시작 코드에서 한 번만 쓴다.
  피프홀(인접 TRA/TAR, ST/LD, PUSH/POP, 다음 줄 분기, 중복 TST), 2의 거듭제곱 곱셈은 시프트(BYTE 확장 후 곱은 SWAP/AND), `if (c) exit/cycle/goto`는 직접 분기, DO WHILE은 하단 검사.
- 포인터 루프: 본문이 1바이트 스칼라 pointee를 한 번만 만지고 `p = p + 1`로 끝나는 DO 루프는 p를 Y에 두고 `LD [Y+]`/`ST [Y+]`로 컴파일한다(`tests/ntf/35_pointer_walk.f90`가 확인). 다른 포인터 형태(배열 pointee, 보폭 ≠ 1, 루프 안 EXIT 등)는 X 계산 방식으로 일반 컴파일되며 자동 최적화하지 않는다.
- 런타임(`lib/ntf_rt.asm`, 크기는 어셈블 결과 측정): `ntf_mul16` 68B, `ntf_divs16` 190B, `ntf_divmod10` 50B, `ntf_putdec` 54B, `ntf_newline` 16B, `ntf_ishft` 66B, `ntf_copy`(ALIGN 포함) 26B. 사용한 것만 출력에 복사한다.
  실측 클럭 스텝(피연산자 적재·저장 포함): 16비트 `+` 55, `*` 1667, `/` 1665, `MOD` 1671, `PRINT *, a`(4자리) 4181, 변수 `ISHFT` 368.

## 3. 검증 상세
- `tests/ntf_check.py`(루프 단계 `ntf`): 프로그램별 머리말 주석(`EXPECT`, `IN`, `SCREEN`, `ERROR`, `MAXSTEPS`)으로 포트 쓰기·화면 문자·오류 메시지를 자동 비교한다.
  범위: 8/16비트 산술(랩 포함), 부호 있는/없는 비교, 곱·몫·나머지 경계(−7/2, MOD(−7,2), 7/−2 등), 1·2차원 배열, 음수 step DO, 중첩 루프 EXIT/CYCLE, SELECT CASE, 참조 인자 함수·서브루틴,
  배열 인자, 포인터, PEEK/POKE, 포트, FAST/AT, 인라인 ASM, PRINT(화면 읽기), DATA, 논리 단락, GOTO/라벨, 비트 내장함수, MIN/MAX/ABS, COMMON, MODULE, 큰 루프(16비트 카운터), 가변 시프트, 긴 분기.
  오류 프로그램 11개: REAL, 재귀, 미선언, 인자 형식, 구문, 실수 리터럴, LOGICAL 혼용, IMPLICIT NONE 누락, DOUBLE, 인자 개수, `**`.
- 난수 검증이 실제로 버그를 하나 잡았다: 상수 시프트 8 이상(16비트)에서 A를 0으로 되돌리지 않던 오류. 수정 후 600/450개 모두 일치.
  (기준 모델은 FORTRAN.md 3절의 타입 규칙을 Python으로 독립 구현한 것이다. 같은 사람이 규칙과 양쪽을 썼다는 한계는 있다.)
- 테스트 기대값을 손으로 적다 틀린 경우가 여러 번 있었고(예: 8비트 랩, 루프 종료값), 모두 컴파일러가 아니라 기대값 쪽이 틀렸음을 Python으로 다시 계산해 확인한 뒤 고쳤다.

## 4. 실전 증명: 스네이크 (`examples/snake.f90` vs `tests/game_sim.asm`)
같은 장치 스텁(STATUS는 읽기 3번에 1번 BUSY, JOY는 오른쪽 4회 후 아래)에서 VRAM/포트 쓰기 27개가 완전히 같고, 최종 HEADX/HEADY/FRAMES(0xFF20/21/23)도 같다.
컴파일 중 발견한 사실: 처음 쓴 `y * 64 + x`(BYTE)는 8비트 곱이라 랩되어 VRAM 주소가 틀렸다(문서화한 타입 규칙대로의 동작). 예제는 `INT2(y) * 64 + x`로 고쳤다.

| 항목 | 손 어셈블리 | Fortran(NTF) |
|---|---|---|
| 게임 로직 코드 크기 | 150 B (init~finish 구간 + CALLP 페이지의 draw_head) | 264 B (`ntf_start`부터 끝까지) |
| 이미지 전체 | 276 B (ROM 208 + 호출 페이지 68) | 276 B (전부 ROM, 런타임·stdlib 없음) |
| 정상 프레임(2~8번째 평균), STATUS 3번에 1번 BUSY | 103.3 명령 / 363.9 클럭 스텝 | 76.4 명령 / 284.3 클럭 스텝 (스텝 0.78배) |
| 정상 프레임, BUSY 없음 | 101.3 명령 / 356.9 스텝 | 73.4 명령 / 273.3 스텝 (0.77배) |
주의: 손 어셈블리판은 통합 테스트용이라 최적화되지 않았다(y*64를 6회 시프트 루프로 계산하고 자체 점검·BRK 처리를 포함). 그래서 프레임당 스텝은 Fortran판이 적지만
코드 크기는 Fortran판이 더 크다(로직 264 B 대 150 B). 숙련자가 최적화한 어셈블리와의 비교가 아니다. DOOM8 v2 로직은 옮기지 않았다(선택 항목).

## 5. ISA 제안 A–D 빈도 (구현하지 않음, `tools/profile_ntf.py`, `build/profile_ntf.txt`)
측정 대상: 컴파일된 `snake`(1184 명령, 4356 스텝)와 `bench`(소수 체 + 버블 정렬, 72082 명령, 257033 스텝, 결과 53/1/204 확인). 동적 실행 횟수.
| 제안 | 패턴 | snake | bench |
|---|---|---|---|
| A `ALU A,[X]/[Y]` | `LD [ptr]; TAR Rn … ALU A,Rn` | 0회 | 368회 = 명령 0.51%, 절감 2명령/회 → 1.02% (제거되는 LD+TAR이 쓰는 스텝 0.86%) |
| C `ALU A,[IO:k]` | `LD [IO:k]; TAR Rn … ALU A,Rn` | 0회 | 305회 = 0.42%, 절감 0.85% (스텝 0.83%) |
| B `INC/DEC r` | `TRA Rn; ADD/SUB A,#1; TAR Rn` | 0회 | 96회 = 0.13%, 절감 0.27% (스텝 0.37%) |
| D CALLP 페이지 래치 | `LDI XH; LDI XL; CALL X`(CALLF) | 9회 = 0.76%, 절감 2명령/회 → 1.52%, 호출당 14→7스텝 가정 시 63스텝(1.4%) | 18회 = 0.02%, 절감 0.05% |
결론(측정 범위 한정): 네 제안 모두 컴파일된 코드에서 이 두 프로그램 기준 1% 안팎이다. bench 기준 순위는 A > C > B > D, 호출이 프레임마다 있는 snake에서는 D만 의미가 있다.
오히려 큰 비용은 제안에 없는 패턴이다: bench에서 `TAR r → TRA r` 인접쌍이 12.0%, `TAR r → MOV r,r` 3.8%(16비트 반올림·상위 바이트 이동), 메모리 카운터 `LD [IO:k]; ADD/SUB A,#1; ST [IO:k]` 1492회(명령의 2.1%, INC r로는 해결되지 않음).
A/C의 스텝 절감은 메모리 피연산자 ALU의 스텝 수를 모르므로 "제거되는 LD+TAR의 스텝"(상한)으로만 적었다. 이 결과만으로 ISA 변경을 권하지는 않는다(프로그램 2개, 컴파일러 코드 생성 방식에 따라 달라짐).

## 6. 한계와 미완
- 실제 하드웨어에서는 실행하지 않았다(에뮬레이터와 마이크로코드 모델만). stdlib는 이미지에 0x8000으로 들어 있고, 부트 시 RAM에 복사하는 일은 로더/모니터 몫이다(시작 코드는 복사하지 않는다).
- IRQ/NMI 벡터는 `RTI`뿐이다(핸들러 없음). 인자를 레지스터로 넘기는 최적화는 하지 않았다(참조 슬롯만). 더미 스칼라 접근은 명령 4–5개.
- 포인터 루프 최적화는 위 한 가지 형태만. 16비트 곱·나눗셈은 소프트웨어(각 약 1,670 스텝).
- 타입 규칙(같은 8비트끼리는 8비트로 랩)은 의도된 동작이지만 놓치기 쉽다. 0으로 나누기는 검사하지 않는다. 배열 범위 검사 없음.
- 8비트 부호 비교는 V 플래그가 없어 부호 비트를 뒤집어 비교한다(2명령 추가).
- 이 서버의 `tools/loop.sh` 전체는 doom8v3 단계 때문에 수 분 걸린다.

## 7. 파일
`compiler/ntf.py`, `compiler/WORKLOG.md`, `compiler/REPORT.md`, `lib/ntf_rt.asm`, `FORTRAN.md`, `examples/snake.f90`, `examples/bench.f90`,
`tests/ntf/*.f90`, `tests/ntf_check.py`, `tests/ntf_snake.py`, `tools/profile_ntf.py`, `tools/loop.sh`(ntf 단계 추가), `isaac_newtoast_isa_rev3_decisions.md`(절 추가), `build/profile_ntf.txt`.
