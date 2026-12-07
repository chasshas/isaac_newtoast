# DOOM8 v3 보고서

ISA·마이크로코드·CPU 의미론은 변경하지 않았고, 어셈블러도 수정하지 않았다. v2(`games/doom8`)는 그대로 두었다. 모든 수치는 실제 측정값이며, 가정한 값에는 "ASSUMED"라고 표시했다.

## 산출물
- `games/doom8v3/`: `doom8v3.asm`, `engine*.inc`, 생성 스크립트(`art_v3.py`, `glyphs_v3.py`, `gen_v3.py`), 장치 모델 `dev_v3.py`, 실행 스크립트 `run_doom8v3.py`
- `build/doom8v3_play.mp4`: 봇이 두 맵을 모두 클리어하는 영상(8 fps, 160.6초, 첫/마지막 프레임 유지)
- `build/doom8v3_screens.png`: 시작, 텍스처 복도, 임프 근접, 샷건 발사, 날아오는 파이어볼, 아이템 획득, 문 열림, 인터미션
- `tools/loop.sh`에 `doom8v3` 단계를 추가했다.
- `isaac_newtoast_isa_rev3_decisions.md`에 "DOOM8 v3" 절을 추가했다(ISA 변경 없음, ASSUMED 포트 목록 포함).

## 항목별 작업 내용
1. **커스텀 폰트 타일**: 모든 그림은 1bpp 8x8 글리프를 Python으로 절차적 생성한 것이다.
   - 벽: 벽돌, 테크, 출구 스위치, 문, 청색 잠금문, 열리는 문 2단계. 4단계 거리 음영이고, x면과 y면의 밝기가 다르다.
   - 바닥/천장 디더, 임프(8상태 × 3스케일), 파이어볼/폭발, 권총·샷건(대기/발사/반동·펌프), 둠가이 얼굴 12종(좌/중/우 × 출혈 3단계 + 아파함/히죽/사망), 큰 붉은 숫자, 아이템 6종(메디킷, 스팀팩, 탄창, 샷건 탄, 키카드, 샷건).
   - 텍스처 좌표(u)와 행 패리티로 글리프를 고른다. 글리프 사용량은 B 영역 205/206, 벽 세트 46/45(한도 48), 텍스트 세트 43(한도 48)이다.
2. **자유 이동·회전**: 위치는 8.8 고정소수, 각도는 64단계다. 32개 열에 대해 각도·열별 광선 방향/델타 거리 표(8 KB)로 DDA를 수행하고, 카메라 평면 방식이라 어안 왜곡이 없다. 곱셈은 콜 페이지의 4분제곱표 루틴 `qmul`을 쓴다. 스트레이프, 벽 슬라이딩 충돌, 회전을 지원한다.
   - 어셈블리 DDA는 Python 참조 구현(`gen_v3.refcast`)과 32열 모두 일치했다(불일치 0).
3. **게임플레이**
   - 임프: 시야 판정, 플레이어 쪽 탐욕 추적(벽 슬라이드), 상태기계(걷기/공격/고통/죽음/시체).
   - 파이어볼: 실제 투사체. 매 프레임 이동하고, 벽이나 플레이어에서 폭발하며, 옆으로 비켜서 피할 수 있다. 봇이 이를 실제로 회피한다.
   - 무기: 권총(펠릿 1개)과 샷건(7펠릿 분산, 펌프 애니메이션), 무기 전환(b6).
   - 아이템·문: 메디킷, 스팀팩, 탄창, 샷건 탄 줍기. 문은 사용(b5)으로 열린다. (2026-12-07, English: walking into a door or the exit switch uses it too; see the update under 측정 결과.) 청색 키카드와 잠금문이 있다.
   - 맵과 화면: 맵 2개(E1M1, E1M2), 인터미션(KILLS %, ITEMS %, TIME), 사망 화면.
   - 효과음: TONE 포트 이벤트(권총, 샷건, 임프 시야, 파이어볼, 고통, 문, 줍기, 임프 사망).
   - 임프 HP 12(둠 60), 권총 1~3, 샷건 펠릿 2~4로 축소했다.
4. **하네스**: `run_doom8v3.py`가 장치 모델(폰트 RAM + VRAM + TONE), 봇, 업로드된 폰트 RAM 바이트에서 그린 실제 픽셀 렌더(512x152 ×2, 글리프 클래스별 틴트), 옆 미니맵, 영상, 콘택트 시트, 마이크로코드 락스텝을 맡는다. 종료 코드는 문제 수다.
5. **시각 확인**: 콘택트 시트 이미지를 직접 확인했고, 각 프레임의 점등 픽셀 비율과 색 수도 검사했다. 인터미션 텍스트가 한 번 깨졌는데(문자열 포인터 X가 CALLR에 덮어써짐) 수정한 뒤 재확인했다.
6. **결정 문서**: 위에 적은 대로 추가했다.

## 측정 결과
- **Update 2026-12-08 (English), `waitkey`:** the intermission and death screens go on only after fire (panel 1) or
  use (panel 2 fire) is pressed after both were seen up and then released (0.5 s minimum, 8 s limit as before);
  panel 2 left / right no longer counts, and a panel-2 button held across a level start is not a new press. A
  visitor who dies holding fire keeps the death screen until a new press, and the new game does not fire in its
  first frame (`run_doom8v3.py --waitkey-check`). Full bot run (`run_doom8v3.py`, 2026-12-08, Linux): PROBLEMS 0,
  1,456 frames, 44.7 fps at 4 MHz (89,507 clock steps average, max 159,384), 0 contract violations, ray caster equal
  in 2,820 columns, both new games equal to power-on, lockstep from RESET and three snapshots OK.
- **Update 2026-12-07 (English), owner review of DL-029 items 3 and 5:** walking forward into a door or the exit
  switch uses it (a door opens, the exit switch ends the level; a locked door still needs the blue key and gives the
  locked sound once per contact), so panel 1 alone finishes a map; the panel-2 use button works as before. After the
  death screen and after the last map the game jumps to its RESET code instead of HLT and starts a new game at E1M1.
  Bot run (`run_doom8v3.py`, PROBLEMS 0, 1,442 frames): E1M1 with panel 1 only (4 doors and the exit switch walked
  into, 5/5 kills, 4/5 items), E1M2 with the use button (4 doors and the exit switch, 5/5 kills, 3/5 items), HP 100;
  restart after the last map (frame 1,314); a second game with HP set to 1 by the runner ends in the death screen and
  restarts (frame 1,411); both new games start with the game variables, map, things, doors, characters and
  attributes of the first frame after power-on. Locked-door test (player placed in front of the E1M2 blue door): no
  key, shut and 2 locked sounds for 2 contacts; with the key, opens. 0 contract violations, ray caster equal to the
  reference in 2,820 columns, lockstep OK. Gameplay 89,507 clock steps avg (max 159,379), 44.7 fps at 4 MHz (slowest
  25.1); the bot's route changed, the engine cost did not. Code + tables still end at 0x7C00.
- **Update 2026-12-07 (English), tone on/off (DL-032):** SOUND b1 switches the tone generator on; the game sets it only in a frame with a sound event and clears it otherwise and before the intermission / death screens, so there is no 30.5 Hz idle tone. Bot run: PROBLEMS 0, tone on in 120 of 1,578 gameplay frames, 44.4 fps at 4 MHz (unchanged).
- **Update 2026-12-06/07 (English), hardware contract (DL-029):** 20 ray columns on 40 x 19 cells of the 40 x 30 screen, font at 0x8000 with auto-increment, palette and attributes, JOY / JOY2 active low, TONE reload values, 32 KB ROM image with the call page copied to RAM. Bot run on the contract model (card write timing included): 1,584 frames, both maps 5/5 kills and 5/5 items, HP 80; gameplay 90,024 clock steps avg (max 159,379), 44.4 fps at 4 MHz (slowest 25.1); 271 port writes per frame (was 685). 0 contract violations, ray caster equal to the reference, lockstep OK. The figures below are for the 64-column version.
- **Update 2026-12-04 (English), loop counters:** blit and fill end their rows on the pointer low byte (`AND A,#63`)
  instead of an R1 counter (`INCR R1` / `DECR R1`); blit takes VADDR_L straight from YL. Default run, DL-017 microcode:
  gameplay frames 117,872 -> 107,169 clock steps avg (-9.08 %), max 165,852 -> 151,614; 33.9 -> 37.3 fps average at
  4 MHz. Port-write trace identical (766,949 writes).
- **Update 2026-12-04 (English):** the code now uses `LD r,[m]` (DL-011, DL-014) for 113 former `LD [m]` + `TAR r`
  pairs and `CMP A,[Y]` (DL-011) in the blit loop. Full bot run, current microcode (DL-016): gameplay frames
  139,135 -> 128,785 clock steps avg (-7.44 %), max 191,417 -> 180,306; 28.7 -> 31.1 fps average, slowest frame
  20.9 -> 22.2 fps at 4 MHz. Same 1254 frames, kills, items, sounds and 766,949 port writes. Call page now ends at
  0x80E4. The Korean figures below predate DL-016 and this change.
- **프레임 속도**: 게임플레이 1090프레임에서 평균 144,904 clock step(최대 202,189).
  - CPU 한계(4 MHz): 평균 27.6 fps, 가장 느린 프레임 19.8 fps. 목표 10 fps 이상을 충족한다.
  - 포트 쓰기 한계(ASSUMED 30,000 writes/s): 프레임당 평균 685회 쓰기 → 43.8 fps. 최대 2,452회 쓰기 프레임은 약 12 fps다.
  - 레벨 로드/텍스트 화면 164프레임은 최대 357,416 step, 5,035회 쓰기(폰트 업로드 포함)다.
- **봇(두 맵 모두)**: 총 1254프레임에서 두 맵을 클리어했다. HP는 100으로 끝났고, 최종 상태는 level 2 / state 3(승리)이다.
  - E1M1: 킬 5/5, 아이템 3/5(프레임 473에서 종료)
  - E1M2: 킬 5/5, 아이템 4/5(프레임 1174에서 종료)
  - 모든 사운드 이벤트가 발생했다(권총 20, 샷건 10, 임프 시야 6, 파이어볼 8, 고통 3, 문 8, 줍기 7, 임프 사망 10). 에뮬레이터 실행 시간은 약 375초다.
- **락스텝**: 부팅 + 폰트 업로드 60,000 명령과, 게임 중 스냅샷 3곳(초반 플레이, 파이어볼 비행 중, 인터미션)에서 시작한 60,000 명령씩 모두 마이크로코드와 일치했다.
- **루프**: 11단계 전부 PASS(`doom8v3` 포함, 실패 단계 0). `tests/test_cpu.py`도 통과했다.
- **크기**: 코드+표가 0x7AF0에서 끝나 ROM 한계(0x8000) 안이다. 콜 페이지는 0x80EC에서 끝나 0x8100 이하다. 어셈블러 경고는 0이다.

## ASSUMED (DL-006 미확정)
- **Superseded 2026-12-06 (English) by DL-029:** the game now follows the exhibition-1 hardware contract; the assumptions below describe the version before the port (see the update under 측정 결과 and `claude/decision-log.md` DL-029).
- VCTRL b3=1이면 폰트 RAM을 선택한다. 주소는 글리프*8+행이고, VDATA는 8픽셀 행 하나를 쓴다. 비트 7이 맨 왼쪽 픽셀이며 자동 증가는 없다.
- 텍스트 화면은 64x19이고 글리프는 단색이다(셀별 팔레트 없음). 영상의 색은 글리프 클래스별 표시용 틴트일 뿐이다.
- JOY b5 = 스트레이프 보조/사용, b6 = 무기 전환. TONE 포트 0x0C는 주기 바이트를 쓰며 0이면 무음이다. 프레임당 한 번 쓴다.
- 인터미션 TIME은 초당 10프레임을 가정한다.

## 아직 둠과 다른 점
- 스프라이트 타일이 불투명이라 임프와 총 주변에 검은 사각 후광이 보인다. 하드웨어에 투명 비트가 없다.
- 벽 높이가 정수 행 단위이고 텍스처는 8px 타일 단위라 해상도가 거칠다. 32열을 2셀씩 쓴다.
- 임프 경로 탐색은 BFS가 아니라 탐욕 추적이라 모서리에 걸릴 수 있다. 근접(발톱) 공격은 없다.
- 문은 올라가며 열리지 않고 텍스처만 바뀌며, 다시 닫히지 않는다. 열리는 중에는 문 너머가 보이지 않는다.
- 임프는 한 종류이고 무기는 2종뿐이다. 전기톱·로켓·방어구가 없다. (2026-12-07, English: after the death screen and after the last map the game restarts at E1M1; see the update under 측정 결과.)
- 효과음은 단일 톤 이벤트일 뿐 실제 음색이 아니다.
- 벽 텍스처 u는 1비트(반 셀 단위 2위상)이고, 광원 보간·밝기 변화·조명이 없다.
