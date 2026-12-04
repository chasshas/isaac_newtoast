# isaac_newtoast 명령 체계 — 8비트 연산자 / 8비트 연산대상

Status: designer proposal (rev 3 + WAI). Encodings in `isaac_newtoast.isa` are the source of truth.

## 1. 기본 구조

- 명령어 = 16비트 = 연산자(opcode, 상위 8비트) | 연산대상(operand, 하위 8비트)
- 마이크로코드 ROM은 opcode만 본다 (H5). 따라서 같은 opcode 안에서 동작이 달라지면 operand는 direct 와이어로 ALU/레지스터 디코더에 직접 들어가야 한다.
- 상위 니블 = 그룹, 고정 비트는 위쪽, 가변 비트는 아래쪽 (블록 정렬).

## 2. 원칙 (무엇을 opcode에 넣나)

| 넣는 곳 | 기준 | 예 |
|---|---|---|
| opcode | 기능 자체가 다름, 마이크로코드 분기 필요 | JMP, CALL, LD, ST, PUSH, SHL |
| operand | 레지스터/조건/주소 페이지 번호 | ALU A,r 의 r, MOV d,s, BR의 조건 |
| opcode (예외) | 레지스터가 즉시값과 함께 와야 함 (Q2) | LDI r,#imm (8 opcode) |

근거: 레지스터 3비트를 opcode에 넣으면 opcode 8개 소모. operand에 넣으면 0개 (§5 규칙).

## 3. 현재 opcode 맵 (rev 3 + WAI)

- 사용 68 / 256, 남음 188 / 256
- 연산자 8비트 중 상위 니블 0x0 (제어), 0x1 (분기/점프), 0x2 (ALU), 0x3 (ALU r,r / 시프트), 0x4 (전송), 0x5 (메모리/IO), 0x6 (스택), 0xF (HLT)

| 범위 | 내용 | 비고 |
|---|---|---|
| 0x00–0x07 | NOP EI DI CLC SEC RET RTI **WAI** | 0x07 = WAI (Q15 추가) |
| 0x08–0x0F | LDI r,#imm (r=opcode b2–b0) | Q2 유지 |
| 0x10–0x16 | BRA BEQ BNE BCS BCC BMI BPL | 조건 3비트 = opcode 하위 |
| 0x17 | 예약 (조건 슬롯 7) | V 플래그 없음 (Q3) |
| 0x18–0x1B | JMP CALL CALLP MOV SP,p | |
| 0x1C–0x1F | 빈칸 | 분기/점프 계열 확장용 |
| 0x20 | ALU A,r (operand-direct) | ss i c w rrr |
| 0x21 | TST #imm | |
| 0x22–0x23 | ALU A,[p] / A,[p+] | 0x20과 같은 operand 비트, b0 = 포인터 (DL-011) |
| 0x24–0x27 | 빈칸 | ALU 확장용 |
| 0x28–0x2F | ALU A,#imm (함수는 opcode 하위 3비트) | |
| 0x30–0x37 | ALU d,s → A | A 파괴 (Q13) |
| 0x38–0x3C | SHL SHR ROL ROR SWAP | A |
| 0x3D–0x3F | SHR r, ROR r, SWAP r | A ← op(r), r 유지 (DL-010) |
| 0x40–0x43 | TRA TAR MOV d,s LDI A,#imm | |
| 0x44–0x45 | TFA, TAF | A ← F, F ← A (TAF는 I도 적재) (DL-011) |
| 0x46–0x47 | ST F,[IO:k] / LD F,[IO:k] | 플래그 바이트 ↔ I/O 페이지, operand = k (DL-012) |
| 0x48–0x4F | 빈칸 | 전송 확장용 |
| 0x50–0x56 | LD/ST [p], [p+], [IO:k], INC p | |
| 0x57 | 빈칸 (예약) | DEC p 자리 — 아래 참고 |
| 0x58–0x59 | ST r,[p] / ST r,[p+] | operand b5-b3 = r, b0 = 포인터 (DL-011) |
| 0x5A–0x5F | 빈칸 | 메모리 확장용 |
| 0x60–0x65 | PUSH/POP r, A, F | |
| 0x66–0x67 | PUSH p, POP p | |
| 0x68–0x6F | LD r,[IO:k] | r = opcode b2-b0, operand = k (DL-011) |
| 0x70–0x77 | ALU A,[IO:k] | 함수는 opcode 하위 3비트 (0x28–0x2F와 같은 순서), operand = k (DL-012) |
| 0x78–0xFD | 빈칸 | 확장 페이지용으로 남김 |
| 0xFF | HLT | erased flash 대비 (checker 규칙) |

## 4. 뺀 것 (안 함) — 이유

| 항목 | 결정 | 이유 |
|---|---|---|
| MUL, DIV | 안 함 | 규칙상 제외 (§5), 하드웨어 큼 |
| IN, OUT | 안 함 | LD/ST [IO:k]로 대체 (§5) |
| DEC p, INC r, DEC r | 안 함 | 161 count-up만 사용 (Q8). DEC X는 193 필요 |
| INC A, DEC A, NOT, NEG | 어셈블러 매크로 | ADD #1, XOR #FF 등으로 치환 (Q7) |
| BVS/BVC, V 플래그 | 안 함 | 선택 항목, 슬롯 0x17 예약 (Q3) |
| 상대 분기 | 안 함 | 가산기 4×283 필요 (H6) |
| LD A,[X+imm8] | 안 함 | 가산기 필요 |
| 3주소 형식 | 안 함 | 규칙상 제외 |
| BRK | 안 함 | WAI와 0x07 중복 불가, 필요시 0xFE 확장 |

## 5. 연산대상 8비트 — 사용 방법

| 형식 | operand 비트 | 비고 |
|---|---|---|
| ALU A,r | b7–b6 ss, b5 inv, b4 c, b3 w, b2–b0 r | 10개 기능 × 레지스터 8 = 80값. 나머지 조합은 무해 (마이크로코드가 게이트) |
| ALU A,#imm / LDI / TST #imm | b7–b0 즉시값 | 전체 8비트 사용 |
| MOV d,s / ALU d,s | b5–b3 d, b2–b0 s | |
| BR 계열 | b7–b0 목표 페이지 내 주소 | 페이지 = 다음 명령 페이지 (Q1) |
| JMP/CALL p | b0 = 포인터(X=0,Y=1), b7–b1 **0 (미사용)** | 나머지 7비트 낭비. 0으로 고정 |
| CALLP | b7–b0 = 엔트리 (호출 페이지 0x01 안) | 최대 128 엔트리 (짝수 정렬) |
| LD/ST [p] | b0 = 포인터, 나머지 미사용 | |
| LD/ST [IO:k] | b7–b0 = IO 오프셋 k | IO_BASE 0xFF00 |
| PUSH/POP r | b2–b0 = 레지스터 | |

미사용 비트는 어셈블러가 0을 넣는다. 나중에 필드를 넓힐 때 0 상태가 호환을 유지한다.

## 6. 추가 제안 (선택, 아직 미구현)

- 0xFE: 확장 접두 (다음 바이트를 두 번째 opcode 페이지로). 지금은 예약만. (rev 4 후보)
- 0x1C–0x1F: 조건 확장 (예: BHI = C & !Z) 용도. 필요해질 때 결정.
- 0x57: DEC p 자리. 게임 루프에서 DEC X가 필요해지면 193 칩 추가와 함께 채움.

## 7. 이번 변경

- 0x07 = WAI (Q15). IRQ/NMI 요청이 올 때까지 대기. IRQ는 I=1일 때만 진입, I=0이면 요청 버림 후 다음 명령. NMI는 항상 깨움.
- 테스트: `python3 tests/test_cpu.py` → 21/21 통과.
- 명령 수: 70줄 / 니모닉 45개.

## 8. 확인 필요 (ISA 팀)

1. WAI가 I=0일 때 IRQ 요청을 버리는 것이 맞는지 (대안: 요청을 유지하고 나중에 I=1이 되면 진입)
2. 0xFE를 확장 접두로 예약할지
3. 0x1C–0x1F, 0x22–0x27, 0x44–0x4F를 무엇에 쓸지 (지금은 비움)

## Rev 4 update
- Added 0x66 PUSH p, 0x67 POP p, 0xFE BRK. Macros INC A, DEC A, NOT A.
- DEC p (0x57) dropped: needs X/Y as 74HC193, no extra order. Q8 stands.

## Parts policy (revised 2026-12-02, replaces "no additional parts orders")

- Prefer the 12-01 order (12-01 수정 주문안, 462,671 KRW incl. VAT) and its spare stock.
- A few additional parts MAY be bought when they clearly help (flexible, owner decides per case).
- Every proposal that adds an IC states: count, unit price, source, and the stock-only alternative.
- Earlier rejections made under the strict rule (e.g. DEC p, needs 74HC193 x6) can be reopened.

## Reserved opcodes (2026-12-02)
- 0x57: reserved for DEC p (phase 2). Runs HLT until then.

## Assembler macros (no opcodes)
- INC A, DEC A, NOT A; JMPF t (clobbers X); BEQF/BNEF/BCSF/BCCF/BMIF/BPLF/BRAF t (long branch, clobbers X); INCR r, DECR r (clobber A); ADDP X|Y (p += A, clobbers A).

## DL-010 update (2026-12-03)
- 0x3D SHR r, 0x3E ROR r, 0x3F SWAP r: register field in operand b2-b0 (direct), A <- op(r), r unchanged. SHL r / ROL r = assembler aliases of ADD r,r / ADC r,r.
- ISA change policy: the ISA may change after the freeze, with review, a new revision number and a decision-log entry.

## DL-011 update (2026-12-03)
- 0x22 ALU A,[p], 0x23 ALU A,[p+] (ADD ADC SUB SBC CMP AND TST BIC OR XOR; operand = ALU_R bits with b2-b1 = 0, b0 = pointer; 5 steps with an address-setup step, DL-011 amended 2026-12-03); 0x44 TFA, 0x45 TAF (TAF loads Z C N and I); 0x58 ST r,[p], 0x59 ST r,[p+]; 0x68-0x6F LD r,[IO:k]. Only new microcode ROM rows; no hardware change.
- Counts then: 101 lines, 48 mnemonics, 88 opcodes. Reserved opcodes 0x17, 0x1C-0x1E, 0x57 are untouched.

## DL-012 update (2026-12-03)
- 0x70-0x77 ADD ADC SUB SBC AND OR XOR CMP A,[IO:k] (5 steps, flags as ALU A,#imm); 0x46 ST F,[IO:k], 0x47 LD F,[IO:k] (LD F loads Z C N and I). Only new microcode ROM rows; no hardware change. Reserved opcodes 0x17, 0x1C-0x1E, 0x57 are untouched.
- Counts then: 111 lines, 50 mnemonics, 98 opcodes.

## DL-014 (2026-12-03, accepted by the owner 2026-12-04)
- 0x78-0x7F LD r,[p], 0x80-0x87 LD r,[p+] (r in opcode b2-b0, operand b0 = pointer, flags unchanged); 0x48 TSTV [IO:k] (Z N from the byte). 3 steps each since DL-016 (4 with the address-setup step before). Only new microcode ROM rows; no hardware change. Reserved opcodes 0x17, 0x1C-0x1E, 0x57 are untouched.
- Owner decision 2026-12-03 (option a): LD A,[p] / [p+] (0x50/0x51) get an address-setup step, 3 -> 4 steps, semantics unchanged. Reversed by DL-016 (2026-12-04): 3 steps again.
- DL-016 (2026-12-04): ports only through [IO:k] (port select from IRL); no address-setup step on LD A,[p], LD r,[p], LD/ST [IO:k], LD r,[IO:k], LD F / ST F [IO:k], TSTV. No opcode or encoding change.
- DL-017 (2026-12-04, accepted by the owner): step-1 decode in the control unit. Branches 0x10-0x16 3 -> 2 steps, ALU A,#imm 0x28-0x2F 4 -> 3 steps. No opcode or encoding change; 0x17 stays reserved (HLT).
- Counts: 114 instruction lines, 51 mnemonics, 115/256 opcodes.
