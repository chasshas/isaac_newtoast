# MACROHARD Component Registry

Format: **PROPOSED** (registry format is still an open item). One summary table, then one section per component. Aliases and codes are assigned by the owner only; "—" under Code is normal and is not an omission. Revisions are written `<alias> rev <n>`.

| Alias | Code | Function | Revision | Status | Machines |
|---|---|---|---|---|---|
| Isaac Newtoast | — | Instruction set architecture of the first machine | rev 4 | design (freeze candidate) | first machine (alias TBD) |

---

## Isaac Newtoast

| Field | Value |
|---|---|
| Alias | Isaac Newtoast |
| Code | — |
| Function | Instruction set architecture (ISA) of the first machine: 16-bit fixed-length instructions (8-bit opcode + 8-bit operand), 8-bit data, 16-bit addresses, accumulator A + R0–R3, pointers X/Y, 16-bit SP, flags Z C N I |
| Revision | rev 4 — freeze candidate 2026-12-03, owner sign-off pending (DL-007 written at sign-off) |
| Status | design |
| Machines | first machine (alias TBD), exhibition 1 |
| Interfaces (contracts) | Instruction encoding and semantics (`isaac_newtoast.isa`, freeze notes 1–12); memory map ROM 0x0000–0x7FFF, RAM 0x8000–0xFEFF, I/O ports 0xFF00–0xFF1F, fast page 0xFF20–0xFFFF; vectors RESET 0x0000 / IRQ 0x0008 / NMI 0x0010; CALLP page 0x80; BRK #k service codes; flag byte layout; X caller-saved / Y callee-saved; STATUS b7 BUSY |
| Dependencies | DL-001 (CPU baseline), DL-002 (port interface, I/O map), DL-008 (polling only), DL-009 (alias, shared ownership); microcode image (alias TBD); CPU datapath (B latch, A loads from bus only, delayed Z) |
| Used by | microcode generator `microcode.py`, assembler/emulator `isaac_newtoast.py`, NTF compiler `compiler/ntf.py`, stdlib `lib/stdlib.asm`, games |
| Compatibility | After freeze, changes go only into reserved opcodes (0x17, 0x1C–0x1E, 0x57, unused) or reserved bits, each with a new revision number and a DL entry; rev 4 programs keep working |
| Notes | Earlier working name "daeseong" (a nickname, never an alias). Reviews: `claude/isa-review-daeseong-*.md`, `claude/isa-analysis-rev4-2026-12-03.md`, `claude/ntf-review-2026-12-03.md`. Open doc fixes before sign-off: freeze notes 11–12 split note 7 in the header; decisions doc memory-map table still says CALLP page 0x01 |
