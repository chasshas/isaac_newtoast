# MACROHARD Component Registry

Format: **PROPOSED** (registry format is still an open item). One summary table, then one section per component. Aliases and codes are assigned by the owner only; "—" under Code is normal and is not an omission. Revisions are written `<alias> rev <n>`.

| Alias | Code | Function | Revision | Status | Machines |
|---|---|---|---|---|---|
| Isaac Newtoast | — | Instruction set architecture of the first machine | rev 4 (+ DL-010 register shifts, DL-011 and DL-012 instructions) | design (freeze candidate) | first machine (alias TBD) |

---

## Isaac Newtoast

| Field | Value |
|---|---|
| Alias | Isaac Newtoast |
| Code | — |
| Function | Instruction set architecture (ISA) of the first machine: 16-bit fixed-length instructions (8-bit opcode + 8-bit operand), 8-bit data, 16-bit addresses, accumulator A + R0–R3, pointers X/Y, 16-bit SP, flags Z C N I |
| Revision | rev 4 — freeze candidate 2026-12-03, owner sign-off pending (DL-007 written at sign-off). Includes SHR/ROR/SWAP r (0x3D–0x3F), added before sign-off (DL-010). Also includes ALU A,[p] / [p+] (0x22–0x23), TFA / TAF (0x44–0x45), ST r,[p] / [p+] (0x58–0x59), LD r,[IO:k] (0x68–0x6F), added before sign-off (DL-011). Also includes ALU A,[IO:k] (0x70–0x77), ST F,[IO:k] / LD F,[IO:k] (0x46–0x47), added before sign-off (DL-012) |
| Status | design |
| Machines | first machine (alias TBD), exhibition 1 |
| Interfaces (contracts) | Instruction encoding and semantics (`isaac_newtoast.isa`, freeze notes 1–12); memory map ROM 0x0000–0x7FFF, RAM 0x8000–0xFEFF, I/O ports 0xFF00–0xFF1F, fast page 0xFF20–0xFFFF; vectors RESET 0x0000 / IRQ 0x0008 / NMI 0x0010; CALLP page 0x80; BRK #k service codes; flag byte layout; X caller-saved / Y callee-saved; STATUS b7 BUSY |
| Dependencies | DL-001 (CPU baseline), DL-002 (port interface, I/O map), DL-008 (polling only), DL-009 (alias, shared ownership), DL-010 (change policy, register shifts), DL-011 (new ROM rows only), DL-012 (I/O-page instructions); microcode image (alias TBD); CPU datapath (B latch, A loads from bus only, delayed Z) |
| Used by | microcode generator `microcode.py`, assembler/emulator `isaac_newtoast.py`, NTF compiler `compiler/ntf.py`, stdlib `lib/stdlib.asm`, games |
| Compatibility | The ISA may change after the freeze, incompatibly too (DL-010): each change gets a review, a DL entry and a new revision number; an incompatible change lists every affected program, tool and component and updates them in the same change. DL-010's register shifts and the instructions of DL-011 and DL-012 are additive (their opcodes used to run HLT), so existing programs are unaffected. Reserved for planned features: 0x17, 0x1C–0x1E, 0x57 |
| Notes | Earlier working name "daeseong" (a nickname, never an alias). Reviews: `claude/isa-review-daeseong-*.md`, `claude/isa-analysis-rev4-2026-12-03.md`, `claude/ntf-review-2026-12-03.md` (not in the repository as of 2026-12-03; ask the owner). Doc fixes done 2026-12-03: freeze notes 7 and 11–12 are in order in `isaac_newtoast.isa`; the memory-map table in `isaac_newtoast_isa_rev3_decisions.md` now says CALLP page 0x80. DL-010 (2026-12-03): SHR/ROR/SWAP r at 0x3D–0x3F, SHL r / ROL r = assembler aliases of ADD r,r / ADC r,r. DL-011 (2026-12-03): ALU A,[p] / [p+] at 0x22–0x23, TFA / TAF at 0x44–0x45 (TAF loads I too), ST r,[p] / [p+] at 0x58–0x59, LD r,[IO:k] at 0x68–0x6F; ROM rows only. DL-012 (2026-12-03): ALU A,[IO:k] at 0x70–0x77, ST F,[IO:k] / LD F,[IO:k] at 0x46–0x47 (LD F loads I too); ROM rows only |
