"""Full disassembler check: every one of the 65,536 16-bit instruction words
disassembles to text that assembles back to the same word. Exit code = failures."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import isaac_newtoast as d  # noqa: E402
import disasm as D  # noqa: E402

fail, kinds = 0, {"instr": 0, "data": 0}
for w in range(65536):
    pc = 0x1000
    txt = D.disasm_word(w, pc)
    mem, _, _ = d.assemble(f"ORG 0x{pc:04X}\n{txt}\n")
    if mem[pc] << 8 | mem[pc + 1] != w:
        fail += 1
        if fail <= 5:
            print(f"FAIL {w:04X}: {txt}")
    kinds["data" if txt.startswith("DB") else "instr"] += 1
print(f"disasm round trip: 65536 words, {kinds['instr']} as instructions, {kinds['data']} as DB data, {fail} failures")
sys.exit(fail)
