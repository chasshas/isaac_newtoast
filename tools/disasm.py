"""Disassembler and scriptable debugger for Isaac Newtoast.

Disassembler:
    python3 tools/disasm.py FILE.bin [--org 0x0000] [--asm SOURCE.asm]
    (--asm: assemble SOURCE.asm instead of reading a .bin, and use its labels)
disasm_word(word, pc, labels=None) -> text that the assembler turns back into
the same word (checked for all 65,536 words in tests/test_cpu.py).

Debugger (commands from stdin, or from -x SCRIPT, one per line):
    python3 tools/disasm.py debug SOURCE.asm [-x SCRIPT]
    b ADDR|LABEL   breakpoint          d [ADDR] [N]  disassemble
    s [N]          step N instructions  c             continue to break/HLT
    r              registers            m ADDR [N]    memory dump
    w ADDR         stop when ADDR is written         q   quit
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

REG = ["R0", "R1", "R2", "R3", "XL", "XH", "YL", "YH"]
PTR = ["X", "Y"]


def _addr(v, labels):
    if labels:
        for k, a in labels.items():
            if a == v and not k.startswith("__"):
                return k
    return f"0x{v:04X}"


def disasm_word(word, pc=0, labels=None):
    """One 16-bit instruction -> assembler text that assembles back to the
    same word. Unused opcodes, undocumented ALU_R combinations and words with
    reserved bits set (odd branch target, nonzero '-' bits, logic op with
    c = 1) come back as DB data with the nearest instruction in a comment."""
    txt = _disasm_raw(word, pc, labels)
    if txt.startswith("DB"):
        return txt
    try:
        mem, _, _ = d.assemble(f"ORG 0x{pc & 0xFFFE:04X}\n{txt}\n" if not labels else
                               "".join(f"{k} EQU 0x{v:04X}\n" for k, v in labels.items()
                                       if not k.startswith("__") and re.fullmatch(r"[A-Za-z_][\w.]*", k))
                               + f"ORG 0x{pc & 0xFFFE:04X}\n{txt}\n")
        same = (mem[pc & 0xFFFE] << 8 | mem[(pc & 0xFFFE) + 1]) == word
    except d.AsmError:
        same = False
    if same:
        return txt
    op, o = word >> 8, word & 0xFF
    if 0x84 <= op <= 0x87 and (op >> 1) & 1 == o & 1:   # DL-014: LD XL/XH,[X+], LD YL/YH,[Y+]
        why = "undefined: the pointer byte would load and count in the same step"
    else:
        why = "reserved bits set"
    return f"DB 0x{op:02X},0x{o:02X}      ; {why} (~ {txt})"


def _disasm_raw(word, pc=0, labels=None):
    op, o = word >> 8, word & 0xFF
    mn, a = d.decode(op, o)
    data = f"DB 0x{op:02X},0x{o:02X}"
    if mn == "ILLEGAL" or mn == "ALU_R":
        return f"{data:<18}; {'unused opcode (runs HLT)' if mn == 'ILLEGAL' else 'undocumented ALU_R'}"
    if mn in ("SHR", "ROR", "SWAP") and "r" in a:   # DL-010 register forms 0x3D-0x3F
        return f"{mn} {REG[a['r']]}"
    if not a or mn in ("SHL", "SHR", "ROL", "ROR", "SWAP"):
        if mn == "BRK":
            return f"BRK #0x{o:02X}"
        return mn
    if mn == "LDI":
        return f"LDI {'A' if a.get('A') else REG[a['r']]},#0x{a['imm']:02X}"
    if mn in d.BRANCHES:
        return f"{mn} {_addr(((pc + 2) & 0xFF00) | a['t'], labels)}"
    if mn in ("JMP", "CALL"):
        return f"{mn} {PTR[a['p']]}"
    if mn == "CALLP":
        return f"CALLP {_addr(d.DEFAULT_CALL_PAGE << 8 | a['c'], labels)}"
    if mn == "MOV" and "sp_p" in a:
        return f"MOV SP,{PTR[a['sp_p']]}"
    if mn == "MOV":
        return f"MOV {REG[a['d']]},{REG[a['s']]}"
    if mn in ("TRA", "TAR"):
        return f"{mn} {REG[a['r']]}"
    if mn in ("STF", "LDF"):    # DL-012
        return f"{mn[:2]} F,[IO:0x{a['k']:02X}]"
    if a.get("kind") == "K":    # DL-012 ALU A,[IO:k]
        return f"{mn} A,[IO:0x{a['k']:02X}]"
    if mn == "TSTV":    # DL-014
        return f"TSTV [IO:0x{a['k']:02X}]"
    if mn == "LD" and a.get("mode") in ("RP", "RQ"):    # DL-014
        return f"LD {REG[a['r']]},[{PTR[a['p']]}{'+' if a['mode'] == 'RQ' else ''}]"
    if mn == "LD" and a.get("mode") == "IOR":    # DL-011
        return f"LD {REG[a['r']]},[IO:0x{a['k']:02X}]"
    if mn == "ST" and a.get("mode") in ("RP", "RQ"):    # DL-011
        return f"ST {REG[a['r']]},[{PTR[a['p']]}{'+' if a['mode'] == 'RQ' else ''}]"
    if mn in ("LD", "ST", "INC"):
        if a["mode"] == "IO":
            return f"{mn} [IO:0x{a['k']:02X}]"
        p = PTR[a["p"]]
        return {"P": f"{mn} [{p}]", "Q": f"{mn} [{p}+]"}[a["mode"]] if mn != "INC" else f"INC {p}"
    if mn in ("PUSH", "POP"):
        if a.get("A"):
            return f"{mn} A"
        if "ptr" in a:
            return f"{mn} {PTR[a['ptr']]}"
        return f"{mn} {REG[a['r']]}"
    if a.get("kind") == "R":
        return f"{mn} A,{REG[a['r']]}"
    if a.get("kind") == "M":    # DL-011 ALU A,[p] / A,[p+]
        return f"{mn} A,[{PTR[a['p']]}{'+' if a['post'] else ''}]"
    if a.get("kind") == "I":
        return f"TST #0x{a['imm']:02X}" if mn == "TST" else f"{mn} A,#0x{a['imm']:02X}"
    if a.get("kind") == "RR":
        return f"{mn} {REG[a['d']]},{REG[a['s']]}"
    return f"{data:<18}; ? {mn} {a}"


def disasm_range(mem, start, n, labels=None):
    out = []
    names = {v: k for k, v in (labels or {}).items() if not k.startswith("__")}
    for pc in (a & 0xFFFF for a in range(start, start + 2 * n, 2)):
        w = mem[pc] << 8 | mem[(pc + 1) & 0xFFFF]
        lab = f"{names[pc]}:" if pc in names else ""
        out.append(f"{pc:04X}  {w:04X}  {lab:<14}{disasm_word(w, pc, labels)}")
    return out


# ------------------------------------------------------------------ debugger
class Debugger:
    def __init__(self, src_path):
        src = Path(src_path).read_text(encoding="utf-8")
        mem, self.labels, _ = d.assemble(src, base_dir=Path(src_path).parent)
        self.cpu = d.CPU()
        self.cpu.load(mem)
        self.breaks, self.watch = set(), set()
        self.out = []
        cpu, dbg = self.cpu, self
        self.hit = None
        orig_wr = cpu.wr

        def wr(addr, v, io=False):
            orig_wr(addr, v, io)
            if addr in dbg.watch:
                dbg.hit = f"watch {addr:04X} <- {v:02X} (pc {cpu.pc - 2:04X})"
        cpu.wr = wr

    def val(self, tok):
        if tok in self.labels:
            return self.labels[tok]
        try:
            v = int(tok, 0)
        except ValueError:
            raise ValueError(f"not a number or label: {tok}") from None
        if not 0 <= v <= 0xFFFF:
            raise ValueError(f"address {tok} outside 0x0000-0xFFFF")
        return v

    def p(self, s):
        self.out.append(s)
        print(s)

    def regs(self):
        c = self.cpu
        self.p(f"PC={c.pc:04X} A={c.A:02X} R0={c.R[0]:02X} R1={c.R[1]:02X} R2={c.R[2]:02X} R3={c.R[3]:02X} "
               f"X={c.R[5] << 8 | c.R[4]:04X} Y={c.R[7] << 8 | c.R[6]:04X} SP={c.SP:04X} "
               f"Z={c.Z} C={c.C} N={c.N} I={c.I} steps={c.cycles}{' HALTED' if c.halted else ''}")

    def run(self, n=None):
        c, k = self.cpu, 0
        self.hit = None
        while not c.halted:
            c.step()
            k += 1
            if self.hit:
                self.p(self.hit)
                break
            if c.pc in self.breaks:
                self.p(f"break at {c.pc:04X}")
                break
            if n is not None and k >= n:
                break
            if k > 2_000_000:
                self.p("stopped after 2,000,000 instructions")
                break
        self.regs()

    def command(self, line):
        """Run one command; False on q. A bad command prints an error and the session goes on."""
        try:
            return self._command(line)
        except IndexError:
            self.p(f"error: {line.split()[0]} needs an argument")
        except ValueError as e:
            self.p(f"error: {e}")
        return True

    def _command(self, line):
        parts = line.split()
        if not parts:
            return True
        cmd, args = parts[0].lower(), parts[1:]
        if cmd == "q":
            return False
        if cmd == "b":
            self.breaks.add(self.val(args[0])); self.p(f"breakpoint {self.val(args[0]):04X}")
        elif cmd == "w":
            self.watch.add(self.val(args[0])); self.p(f"watch {self.val(args[0]):04X}")
        elif cmd == "s":
            self.run(int(args[0]) if args else 1)
        elif cmd == "c":
            self.run()
        elif cmd == "r":
            self.regs()
        elif cmd == "m":
            a, n = self.val(args[0]), int(args[1], 0) if len(args) > 1 else 16
            for row in range(a, a + n, 16):
                self.p(f"{row:04X}: " + " ".join(f"{self.cpu.mem[x & 0xFFFF]:02X}" for x in range(row, min(row + 16, a + n))))
        elif cmd == "d":
            a = self.val(args[0]) if args else self.cpu.pc
            for s in disasm_range(self.cpu.mem, a, int(args[1], 0) if len(args) > 1 else 8, self.labels):
                self.p(s)
        else:
            self.p(f"unknown command {cmd!r}")
        return True


def main(argv):
    if len(argv) >= 3 and argv[1] == "debug":
        dbg = Debugger(argv[2])
        lines = Path(argv[argv.index("-x") + 1]).read_text().splitlines() if "-x" in argv else sys.stdin
        for line in lines:
            if not dbg.command(line.strip()):
                break
        return 0
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2 if len(argv) < 2 else 0
    try:
        org = int(argv[argv.index("--org") + 1], 0) if "--org" in argv else 0
    except (IndexError, ValueError):
        print("error: --org needs an address, e.g. --org 0x8000", file=sys.stderr)
        return 2
    if not 0 <= org <= 0xFFFF:
        print(f"error: --org {org:#x} outside 0x0000-0xFFFF", file=sys.stderr)
        return 2
    labels = None
    if "--asm" in argv:
        sp = Path(argv[argv.index("--asm") + 1])
        mem_d, labels, _ = d.assemble(sp.read_text(encoding="utf-8"), base_dir=sp.parent)
        mem = bytearray(65536)
        for k, v in mem_d.items():
            mem[k] = v
        lo, hi = min(mem_d), max(mem_d)
        for s in disasm_range(mem, lo & ~1, (hi - (lo & ~1)) // 2 + 1, labels):
            print(s)
        return 0
    data = Path(argv[1]).read_bytes()
    if org + len(data) > 0x10000:
        print(f"error: {argv[1]}: {len(data)} bytes from {org:#06x} run past 0xFFFF (64 KB address space)",
              file=sys.stderr)
        return 1
    mem = bytearray(65536)
    mem[org:org + len(data)] = data
    for s in disasm_range(mem, org, (len(data) + 1) // 2):
        print(s)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (OSError, d.AsmError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
