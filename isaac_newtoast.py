#!/usr/bin/env python3
"""Unit 1 CPU tools: .isa parser, assembler, emulator (ISA draft rev 4).

- Encodings come from isaac_newtoast.isa (parsed at import time).
- Decode/execute semantics are hand-written from the ISA draft comments.
  Open items (Q4 call page, Q6 IO base, flags for logic ops, byte order) are
  parameters or documented assumptions below, not decided.
"""
import operator
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ISA_PATH = HERE / "isaac_newtoast.isa"

# Rev 3 decisions (see isaac_newtoast_isa_rev3_decisions.md)
DEFAULT_IO_BASE = 0xFF00   # Q6: IO page, 256-byte aligned
DEFAULT_CALL_PAGE = 0x80   # Q4 rev (2026-12-03): call page = first RAM page 0x8000-0x80FF
IO_PORT_COUNT = 0x20       # option A: ports at 0xFF00-0xFF1F only
IRQ_ACK_PORT = 0x0F        # PROPOSED: write v clears IRQ sources whose bit is set in v (R2-S2)
DEFAULT_SP = 0xFEFF        # stack in RAM below the IO page (Q6)
RESERVED_NAMES = {"A", "X", "Y", "XL", "XH", "YL", "YH", "R0", "R1", "R2", "R3", "SP", "PC", "F"}
INT_ENTRY_STEPS = 7        # from microcode.py INT_ENTRY: 3 x (push + tWR hold step), vector
VEC_RESET = 0x0000         # Q9
ROM_TOP = 0x7FFF           # memory map (fixed rev 4)
RAM_LO, RAM_HI = 0x8000, 0xFEFF
FAST_VAR_LO = 0xFF20      # [IO:k] k>=0x20 is RAM here
VEC_IRQ = 0x0008           # Q9
VEC_NMI = 0x0010           # Q9

REG_SETS = {}     # set name (lower) -> list of names (upper)
FIELD_TYPE = {}   # letter -> set name or imm/addr/port/rel
FORMATS = {}      # format name (upper) -> 16-char pattern (no '|', no spaces)
INSTRS = []       # list of Instr
REG_NAMES = set()


class AsmError(Exception):
    pass


class Instr:
    def __init__(self, name, line, mask, match, free, steps):
        self.name = name
        self.line = line
        self.mask = mask
        self.match = match
        self.free = free          # [(letter, [index0..15 MSB-first])]
        self.sig = tuple(FIELD_TYPE[l] for l, _ in free)
        self.steps = steps

    def __repr__(self):
        return f"<{self.name} L{self.line} sig={self.sig} match={self.match:04X}>"


# ---------------------------------------------------------------- parsing
def _strip(line):
    """Remove a ; comment, but not inside '...' or "..." literals."""
    q = None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch == ";":
            return line[:i].strip()
    return line.strip()


def _split_ops(rest):
    """Split operands at commas outside quotes and parentheses."""
    out, cur, q, depth = [], "", None, 0
    for ch in rest:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
            continue
        cur += ch
    if cur.strip() or out:
        out.append(cur.strip())
    return out


SYMS = {}   # EQU constants + labels, filled by assemble()
WARNINGS = []   # assembler warnings of the last assemble() call (printed to stderr by the CLI)

MAX_SHIFT = 63   # largest shift count in an expression (<< and >>)

_TOK = re.compile(r"\s*(?:(0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)|('(?:\\.|[^'])')|([A-Za-z_.][\w.]*)|(<<|>>|[-+*/%&|^~()$]))")


class _Expr:
    """Integer expressions for operands, EQU, DB/DW/DS.
    Precedence (low -> high): |  ^  &  << >>  + -  * / %  unary - ~ +.
    Atoms: numbers (dec, 0x, 0b), 'c' characters, symbols, hi(e), lo(e),
    $ (address of the current line), parentheses."""

    def __init__(self, text, here=None):
        self.toks, pos, text = [], 0, text.strip()
        while pos < len(text):
            m = _TOK.match(text, pos)
            if not m or m.end() == pos:
                raise AsmError(f"cannot evaluate expression: {text!r}")
            self.toks.append(m.groups())
            pos = m.end()
            while pos < len(text) and text[pos].isspace():
                pos += 1
        self.i, self.text, self.here = 0, text, here

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None, None, None)

    def op(self, *ops):
        t = self.peek()
        if t[3] in ops:
            self.i += 1
            return t[3]
        return None

    def parse(self):
        if not self.toks:
            raise AsmError("empty expression")
        v = self.level(0)
        if self.i != len(self.toks):
            raise AsmError(f"cannot evaluate expression: {self.text!r}")
        return v

    LEVELS = [("|",), ("^",), ("&",), ("<<", ">>"), ("+", "-"), ("*", "/", "%")]
    BINOPS = {"|": operator.or_, "^": operator.xor, "&": operator.and_, "<<": operator.lshift,
              ">>": operator.rshift, "+": operator.add, "-": operator.sub, "*": operator.mul,
              "/": operator.floordiv, "%": operator.mod}

    def level(self, n):
        if n == len(self.LEVELS):
            return self.unary()
        v = self.level(n + 1)
        while True:
            o = self.op(*self.LEVELS[n])
            if not o:
                return v
            w = self.level(n + 1)
            if o in "/%" and w == 0:
                raise AsmError(f"division by zero in {self.text!r}")
            # checked before shifting: 1<<100000000000 would try to build a 12.5 GB integer
            if o in ("<<", ">>") and not 0 <= w <= MAX_SHIFT:
                raise AsmError(f"cannot evaluate expression {self.text!r}: shift count {w} is not 0-{MAX_SHIFT}")
            v = self.BINOPS[o](v, w)   # only the chosen operator runs (an eager dict crashed on "x + 0")

    def unary(self):
        o = self.op("-", "~", "+")
        if o:
            v = self.unary()
            return -v if o == "-" else (~v if o == "~" else v)
        return self.atom()

    def atom(self):
        num, ch, name, o = self.peek()
        self.i += 1
        if num:
            return int(num, 0) if num[:2].lower() in ("0x", "0b") else int(num, 10)
        if ch:
            body = ch[1:-1]
            body = {"\\n": "\n", "\\0": "\0", "\\'": "'", "\\\\": "\\"}.get(body, body)
            if len(body) != 1:
                raise AsmError(f"bad character literal {ch}")
            return ord(body)
        if o == "(":
            v = self.level(0)
            if not self.op(")"):
                raise AsmError(f"missing ) in {self.text!r}")
            return v
        if o == "$":
            if self.here is None:
                raise AsmError("$ is not allowed here")
            return self.here
        if name:
            if name.lower() in ("hi", "lo", "__a16", "__t16") and self.peek()[3] == "(":
                self.i += 1
                v = self.level(0)
                if not self.op(")"):
                    raise AsmError(f"missing ) in {self.text!r}")
                if name.lower() in ("__a16", "__t16"):
                    # macro operands (LDP, JMPF, long branches): a 16-bit address, not silently wrapped;
                    # a jump target must also be even (as BRA / CALL targets)
                    if not 0 <= v <= 0xFFFF:
                        raise AsmError(f"address {v:#x} outside 0x0000-0xFFFF")
                    if name.lower() == "__t16" and v % 2:
                        raise AsmError(f"jump target {v:#06x} is odd; targets must be even")
                    return v
                return (v >> 8) & 0xFF if name.lower() == "hi" else v & 0xFF
            if name in SYMS:
                return SYMS[name]
            raise AsmError(f"undefined symbol: {name!r}")
        raise AsmError(f"cannot evaluate expression: {self.text!r}")


def _eval_expr(s, here=None):
    try:
        return _Expr(s, here).parse()
    except (ValueError, OverflowError, MemoryError) as e:   # e.g. 1<<-1: an assembler error, not a crash
        raise AsmError(f"cannot evaluate expression {s.strip()!r}: {e}") from None
    except RecursionError:      # about 150 nested parentheses or 1000 unary signs
        raise AsmError(f"cannot evaluate expression {s.strip()[:40]!r}..: nested too deeply") from None


def _reg_index(names, raw):
    """Register name -> encoding, AsmError instead of a Python crash (fuzz finding)."""
    try:
        return names.index(raw.upper())
    except ValueError:
        raise AsmError(f"register {raw!r} not allowed here (allowed: {', '.join(names)})") from None


def parse_number(s, here=None):
    """Operand value: #imm or a plain expression (see _Expr)."""
    s = s.strip()
    if s.startswith("#"):
        s = s[1:]
    return _eval_expr(s, here)


# ---------------------------------------------------------------- preprocessor
def _preprocess(source, base_dir=None, depth=0):
    """INCLUDE, MACRO/ENDM and local labels. Returns [(line_no, text, origin)].
    - INCLUDE "file"   path relative to base_dir (default: current directory)
    - MACRO name [p1, p2, ...] ... ENDM; use: name a1, a2. Parameters are
      replaced as whole words; \\@ becomes a unique number per expansion.
    - .local labels belong to the last global label: ".loop" after "draw:"
      is the symbol draw.loop (usable from anywhere as draw.loop)."""
    if depth > 8:
        raise AsmError("INCLUDE / macro nesting deeper than 8")
    base_dir = Path(base_dir or ".")
    out = []
    lines = source.splitlines()
    macros = _preprocess.macros if depth else {}
    if not depth:
        _preprocess.macros = macros
        _preprocess.count = 0
    i = 0
    while i < len(lines):
        raw = lines[i]
        ln = i + 1
        i += 1
        line = _strip(raw)
        parts = line.split(None, 1)
        head = parts[0].upper() if parts else ""
        if head == "INCLUDE":
            name = parts[1].strip().strip('"') if len(parts) > 1 else ""
            if not name:
                raise AsmError(f"line {ln}: INCLUDE needs a file name")
            path = base_dir / name
            if not path.is_file():
                raise AsmError(f"line {ln}: INCLUDE file not found: {name}")
            for sub_ln, text, origin in _preprocess(path.read_text(encoding="utf-8"), path.parent, depth + 1):
                out.append((ln, text, f"{name}:{sub_ln}"))
            continue
        if head == "MACRO":
            spec = parts[1].split(None, 1) if len(parts) > 1 else []
            if not spec:
                raise AsmError(f"line {ln}: MACRO needs a name")
            mname = spec[0].upper()
            params = _split_ops(spec[1]) if len(spec) > 1 else []
            body = []
            while i < len(lines) and _strip(lines[i]).upper() != "ENDM":
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                raise AsmError(f"line {ln}: MACRO {mname} without ENDM")
            i += 1
            macros[mname] = (params, body, ln)
            continue
        m = re.match(r"^((?:[A-Za-z_.][\w.]*:\s*)?)(\S+)\s*(.*)$", line)
        if m and m.group(2).upper() in macros:
            params, body, mln = macros[m.group(2).upper()]
            args = _split_ops(m.group(3)) if m.group(3).strip() else []
            if len(args) != len(params):
                raise AsmError(f"line {ln}: macro {m.group(2)} takes {len(params)} argument(s), got {len(args)}")
            _preprocess.count += 1
            text_body = "\n".join(body).replace("\\@", str(_preprocess.count))
            for p, a in zip(params, args):
                text_body = re.sub(rf"(?<![\w.]){re.escape(p)}(?!\w)", lambda _m, a=a: a, text_body)
            if m.group(1):
                out.append((ln, m.group(1).strip(), None))
            for _, text, _o in _preprocess(text_body, base_dir, depth + 1):
                out.append((ln, text, f"macro {m.group(2)}"))
            continue
        out.append((ln, raw, None))
    if depth:
        return out
    # local labels: .name -> <global>.name (not inside "strings" or 'c' character literals)
    res, glob = [], None
    for ln, raw, origin in out:
        line = _strip(raw)
        g = re.match(r"^([A-Za-z_]\w*):", line)
        if g:
            glob = g.group(1)
        segs = _quote_segments(line)
        if any(not q and _LOCAL_REF.search(s) for s, q in segs):
            if glob is None:
                raise AsmError(f"line {ln}: local label before any global label")
            line = "".join(s if q else _LOCAL_REF.sub(lambda mm, glob=glob: f"{glob}.{mm.group(1)}", s) for s, q in segs)
            res.append((ln, line, origin, raw))
        else:
            res.append((ln, raw, origin, raw))
    return res


_LOCAL_REF = re.compile(r"(?<![\w.'\"])\.([A-Za-z_]\w*)")


def _quote_segments(line):
    """Split a line into [(text, quoted)]: "..." strings and '...' character literals
    (backslash escapes inside '...') are quoted segments, kept verbatim."""
    out, cur, i = [], "", 0
    while i < len(line):
        ch = line[i]
        if ch in "'\"":
            j = i + 1
            while j < len(line) and line[j] != ch:
                j += 2 if ch == "'" and line[j] == "\\" else 1
            if cur:
                out.append((cur, False))
                cur = ""
            out.append((line[i:j + 1], True))
            i = j + 1
            continue
        cur += ch
        i += 1
    if cur:
        out.append((cur, False))
    return out


def load_isa(path=ISA_PATH):
    INSTRS.clear()
    REG_SETS.clear(); FIELD_TYPE.clear(); FORMATS.clear(); REG_NAMES.clear()
    pending = []
    for ln, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = _strip(raw)
        if not line:
            continue
        m = re.match(r"(?i)reg\s+(\w+)\s*=\s*(.+)$", line)
        if m:
            names = [n.upper() for n in re.split(r"[\s,]+", m.group(2).strip()) if n]
            REG_SETS[m.group(1).lower()] = names
            REG_NAMES.update(names)
            continue
        m = re.match(r"(?i)field\s+(\w)\s*=\s*(\w+)\s*$", line)
        if m:
            FIELD_TYPE[m.group(1)] = m.group(2).lower()
            continue
        m = re.match(r"(?i)format\s+(\w+)\s+(?:direct\s+)?=\s*(.+)$", line)
        if m:
            FORMATS[m.group(1).upper()] = m.group(2).replace(" ", "")
            continue
        if re.match(r"(?i)clock\b", line):
            continue
        pending.append((ln, line))

    for ln, line in pending:
        steps_m = re.search(r"(?i)\bsteps\s*=\s*(\d+)", line)
        steps = int(steps_m.group(1)) if steps_m else None
        body = re.sub(r"(?i)\bsteps\s*=\s*\d+", "", line)
        body = re.sub(r"(?i)\breq\s*=\s*\S+", "", body)
        body = re.sub(r"(?i)\bdirect\b", "", body).strip()
        name = body.split()[0].upper()
        rest = body[len(name):].strip()
        if "|" in rest:
            pat = rest.replace(" ", "")
            assigns = {}
        else:
            toks = rest.split()
            fmt = toks[0].upper()
            if fmt not in FORMATS:
                raise AsmError(f"ISA line {ln}: unknown format {fmt}")
            pat = FORMATS[fmt]
            assigns = {}
            for t in toks[1:]:
                k, v = t.split("=", 1)
                assigns[k] = v
        if "|" not in pat or pat.count("|") != 1:
            raise AsmError(f"ISA line {ln}: bad pattern")
        a, b = pat.split("|")
        if len(a) != 8 or len(b) != 8:
            raise AsmError(f"ISA line {ln}: pattern sides not 8 bits")
        bits = a + b
        mask = match = 0
        letters = {}  # letter -> positions
        for i, ch in enumerate(bits):
            wt = 15 - i
            if ch in "01":
                mask |= 1 << wt
                match |= int(ch) << wt
            elif ch in "-.":
                pass
            elif ch.isalpha():
                letters.setdefault(ch, []).append(i)
        for letter, val in assigns.items():
            if letter not in letters:
                raise AsmError(f"ISA line {ln}: letter {letter} not in pattern")
            pos = letters.pop(letter)
            v = parse_number(val) if not re.fullmatch(r"[01]+", val) else int(val, 2)
            if v >= 2 ** len(pos):
                raise AsmError(f"ISA line {ln}: value {val} too big for {letter}")
            for j, i in enumerate(pos):
                wt = 15 - i
                mask |= 1 << wt
                match |= ((v >> (len(pos) - 1 - j)) & 1) << wt
        # remaining letters are operands, ordered by first appearance (MSB first)
        order = sorted(letters.items(), key=lambda kv: min(kv[1]))
        free = []
        for letter, pos in order:
            if letter not in FIELD_TYPE:
                raise AsmError(f"ISA line {ln}: field {letter} has no type")
            free.append((letter, pos))
        INSTRS.append(Instr(name, ln, mask, match, free, steps))
    return INSTRS


def steps_for_word(word):
    """Clock steps for a 16-bit word. Microcode is indexed by opcode only, so every
    word with the same opcode takes the same steps (sim finding: undocumented
    ALU_R words used to fall back to 3)."""
    op = word >> 8
    for ins in INSTRS:
        mh, mt = (ins.mask >> 8) & 0xFF, (ins.match >> 8) & 0xFF
        if op & mh == mt and ins.steps:
            return ins.steps
    return 3   # unused opcode: HLT sequence


def find_free_width(instr):
    return [len(p) for _, p in instr.free]


def encode(instr, values):
    w = instr.match
    for (letter, pos), v in zip(instr.free, values):
        n = len(pos)
        for j, i in enumerate(pos):
            w |= ((v >> (n - 1 - j)) & 1) << (15 - i)
    return w


# ---------------------------------------------------------------- assembler
BRANCHES = {"BRA", "BEQ", "BNE", "BCS", "BCC", "BMI", "BPL"}


def _operand_kind(tok):
    t = tok.strip()
    u = t.upper()
    m = re.fullmatch(r"\[\s*IO\s*:\s*(.+?)\s*\]", t, re.I)
    if m:
        return ("port", m.group(1))
    m = re.fullmatch(r"\[\s*([XY])\s*(\+?)\s*\]", u)
    if m:
        return ("ptrinc" if m.group(2) else "ptr", m.group(1))
    if u in ("X", "Y"):
        return ("pbare", u)      # bare pointer register: JMP X, CALL Y, MOV SP,X, INC X, PUSH X, POP Y
    if u in REG_SETS.get("rsel", []):
        return ("rsel", u)
    if t.startswith("#"):
        return ("imm", t)
    return ("addr", t)


_EQU_RE = re.compile(r"^([A-Za-z_][\w.]*)\s+EQU\s+(.+)$", re.I)   # dotted names as labels (draw.loop)
_EQU_SKIP = re.compile(r"^[A-Za-z_][\w.]*\s+EQU\b", re.I)


def assemble(source, origin=0, call_page=None, base_dir=None):
    global _ASM_CALL_PAGE
    _ASM_CALL_PAGE = DEFAULT_CALL_PAGE if call_page is None else call_page
    """Two-pass assembler. Returns (memory dict addr->byte, labels, listing)."""
    labels = {}
    items = []
    addr = origin
    SYMS.clear()
    WARNINGS.clear()
    lines = _preprocess(source, base_dir)
    # pass 0: EQU constants in order; ones that use labels or $ are resolved after pass 1
    late_equ = []
    equ_line = {}      # name -> line of its EQU (a name is defined once: EQU or label)
    equ_here = {}      # index in lines -> address of that EQU line ($)
    for idx, (ln, text, _o, _r) in enumerate(lines):
        m = _EQU_RE.match(_strip(text))
        if m:
            if m.group(1).upper() in RESERVED_NAMES:
                raise AsmError(f"line {ln}: EQU name {m.group(1)} is a register name")
            if m.group(1) in equ_line:
                raise AsmError(f"line {ln}: {m.group(1)} defined twice (EQU at line {equ_line[m.group(1)]})")
            equ_line[m.group(1)] = ln
            try:
                SYMS[m.group(1)] = _eval_expr(m.group(2))
            except AsmError:
                late_equ.append((idx, ln, m.group(1), m.group(2)))
    for idx, (ln, text, origin_, raw) in enumerate(lines):
        line = _strip(text)
        if not line:
            continue
        if _EQU_SKIP.match(line):
            equ_here[idx] = addr
            continue
        m = re.match(r"^([A-Za-z_][\w.]*):\s*(.*)$", line)
        if m and m.group(1).upper() in RESERVED_NAMES:
            raise AsmError(f"line {ln}: label {m.group(1)!r} is a register name; reserved names: "
                           "A F X Y SP PC R0-R3 XL XH YL YH (any case)")
        if m:
            if m.group(1) in labels:
                raise AsmError(f"line {ln}: label {m.group(1)} defined twice")
            if m.group(1) in equ_line:
                raise AsmError(f"line {ln}: label {m.group(1)} is already an EQU name (line {equ_line[m.group(1)]})")
            labels[m.group(1)] = addr
            SYMS[m.group(1)] = addr          # visible to later ORG/DS/ALIGN in pass 1
            line = m.group(2).strip()
            if not line:
                continue
        parts = line.split(None, 1)
        head = parts[0].upper()
        written = head          # mnemonic as written, named in errors from a macro expansion
        line_addr = addr        # $ in the operands of every instruction this line expands to
        rest = parts[1] if len(parts) > 1 else ""
        if head == "ORG":
            try:
                addr = parse_number(rest, addr)
            except AsmError as e:
                raise AsmError(f"line {ln}: ORG {e} (ORG may only use constants and labels defined above)") from None
            if not 0 <= addr <= 0xFFFF:
                raise AsmError(f"line {ln}: ORG address {addr} outside 0x0000-0xFFFF")
            continue
        if head == "DS":
            # DS n [,fill]: reserve n bytes; with fill they are also written
            a2 = _split_ops(rest)
            if not a2:
                raise AsmError(f"line {ln}: DS needs a size")
            n = parse_number(a2[0], addr)
            if not 0 <= n <= 0x10000:
                raise AsmError(f"line {ln}: DS size out of range")
            if len(a2) > 1:
                items.append(("db", addr, [a2[1]] * n, ln, raw))
            addr += n
            if addr > 0x10000:
                raise AsmError(f"line {ln}: DS runs past 0xFFFF (to {addr - 1:#06x})")
            continue
        if head == "DW":
            vals = _split_ops(rest)
            items.append(("dw", addr, vals, ln, raw))
            addr += 2 * len(vals)
            continue
        if head == "ALIGN":
            n = parse_number(rest)
            if n <= 0 or n & (n - 1):
                raise AsmError(f"line {ln}: ALIGN needs a power of two")
            addr = (addr + n - 1) // n * n
            continue
        head = {"BHS": "BCS", "BLO": "BCC", "BHSF": "BCSF", "BLOF": "BCCF"}.get(head, head)   # unsigned aliases
        if head == "BRK" and not rest.strip():
            rest = "#0"          # bare BRK = BRK #0 (service code)
        if head == "WAI":
            WARNINGS.append(f"line {ln}: WAI has no wake source in exhibition 1 (IRQ hardware deferred, DL-008)")
        if head in ("INC", "DEC", "NOT") and rest.strip().upper() == "A":
            head, rest = {"INC": ("ADD", "A,#1"), "DEC": ("SUB", "A,#1"), "NOT": ("XOR", "A,#0xFF")}[head]
        # ---- macros (rev 4, 2026-12-03): software answers to ISA gaps 1, 3, 4
        INV = {"BEQF": "BNE", "BNEF": "BEQ", "BCSF": "BCC", "BCCF": "BCS", "BMIF": "BPL", "BPLF": "BMI"}
        subs = None
        if head == "BRAF":
            head = "JMPF"
        if head in INV:
            # long branch: inverted short branch over a JMPF (8 bytes, clobbers X)
            skip = f"__lb{ln}_{addr:04X}"
            labels[skip] = addr + 8
            subs = [f"{INV[head]} {skip}", f"LDI XH,#hi(__t16({rest.strip()}))", f"LDI XL,#lo({rest.strip()})",
                    "JMP X"]
        elif head in ("BHI", "BLS"):
            # unsigned after CMP: BHI = C=1 and Z=0 (A > x), BLS = C=0 or Z=1 (A <= x). In-page targets.
            t = rest.strip()
            if not t:
                raise AsmError(f"line {ln}: {head} needs a target")
            skip = f"__hs{ln}_{addr:04X}"
            labels[skip] = addr + 4
            subs = ([f"BEQ {skip}", f"BCS {t}"] if head == "BHI" else [f"BEQ {t}", f"BCC {t}"])
        elif head == "LDP":
            # LDP p,#addr16 -> LDI pH,#hi / LDI pL,#lo
            parts2 = [x.strip() for x in rest.split(",", 1)]
            if len(parts2) != 2 or parts2[0].upper() not in ("X", "Y"):
                raise AsmError(f"line {ln}: LDP needs X or Y and #addr16")
            pp, val = parts2[0].upper(), parts2[1].lstrip("#")
            subs = [f"LDI {pp}H,#hi(__a16({val}))", f"LDI {pp}L,#lo({val})"]
        elif head in ("INCR", "DECR"):
            r = rest.strip()
            if not r:
                raise AsmError(f"line {ln}: {head} needs a register")
            subs = [f"TRA {r}", f"{'ADD' if head == 'INCR' else 'SUB'} A,#1", f"TAR {r}"]   # clobbers A, sets Z N C
        elif head == "ADDP":
            # p <- p + A (unsigned 8-bit offset), clobbers A
            p = rest.strip().upper()
            if p not in ("X", "Y"):
                raise AsmError(f"line {ln}: ADDP needs X or Y")
            subs = [f"ADD A,{p}L", f"TAR {p}L", "LDI A,#0", f"ADC A,{p}H", f"TAR {p}H"]
        if subs is not None:
            if addr % 2:
                raise AsmError(f"line {ln}: instruction at odd address {addr:04X}")
            for sub in subs:
                items.append(("ins", addr, sub.split()[0].upper(), sub.split(None, 1)[1] if " " in sub else "", ln, raw,
                              line_addr, written))
                addr += 2
            continue
        if head == "JMPF":
            # macro: LDI XH,#hi(t) / LDI XL,#lo(t) / JMP X  (6 bytes)
            tgt = rest.strip()
            for sub in (f"LDI XH,#hi(__t16({tgt}))", f"LDI XL,#lo({tgt})", "JMP X"):
                items.append(("ins", addr, sub.split()[0].upper(), sub.split(None, 1)[1] if " " in sub else "", ln, raw,
                              line_addr, written))
                addr += 2
            continue
        if head == "DB":
            vals = []
            for x in _split_ops(rest):
                if len(x) >= 2 and x[0] == x[-1] == '"':
                    vals += [str(ord(c)) for c in x[1:-1].replace("\\n", "\n").replace("\\0", "\0")]
                else:
                    vals.append(x)
            items.append(("db", addr, vals, ln, raw))
            addr += len(vals)
            continue
        if addr % 2:
            raise AsmError(f"line {ln}: instruction at odd address {addr:04X}")
        items.append(("ins", addr, head, rest, ln, raw, line_addr, None))
        addr += 2

    SYMS.update(labels)
    for idx, ln, name, expr in late_equ:
        try:
            SYMS[name] = _eval_expr(expr, equ_here.get(idx))
        except AsmError as e:
            raise AsmError(f"line {ln}: {e}") from None
    mem = {}
    owner = {}      # address -> line that emitted it (each byte once, all inside 0x0000-0xFFFF)
    listing = []

    def put(a, v, ln):
        if not 0 <= a <= 0xFFFF:
            raise AsmError(f"line {ln}: byte at address {a:#x} is outside 0x0000-0xFFFF")
        if a in owner:
            raise AsmError(f"line {ln}: address {a:04X} already written by line {owner[a]} (overlapping code or data)")
        owner[a] = ln
        mem[a] = v

    for it in items:
        if it[0] in ("db", "dw"):
            kind, a, exprs, ln, raw = it
            vals = []
            for x in exprs:
                try:
                    v = parse_number(x, a)
                except AsmError as e:
                    raise AsmError(f"line {ln}: {e}") from None
                if kind == "db":
                    if not -128 <= v <= 255:
                        raise AsmError(f"line {ln}: DB value {v} out of range")
                    vals.append(v & 0xFF)
                else:
                    if not -32768 <= v <= 0xFFFF:
                        raise AsmError(f"line {ln}: DW value {v} out of range")
                    vals += [v & 0xFF, (v >> 8) & 0xFF]    # little-endian: low byte first
            for k, v in enumerate(vals):
                put(a + k, v, ln)
            listing.append(f"{a:04X}  {' '.join(f'{v:02X}' for v in vals[:8]):<8}  {raw.strip()}")
            continue
        _, a, mnem, rest, ln, raw, here, macro = it
        ops = _split_ops(rest) if rest.strip() else []
        try:
            word, extra = _assemble_one(mnem, ops, a, labels, here=here,
                                        macro=(macro, raw.strip()) if macro else None)
        except AsmError as e:
            raise AsmError(f"line {ln}: {e}") from None
        put(a, word >> 8, ln)
        put(a + 1, word & 0xFF, ln)
        listing.append(f"{a:04X}  {word:04X}  {raw.strip()}")
    _flag_lint(items, labels)
    return mem, labels, listing


_FLAG_SETTERS = {"ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "BIC", "CMP", "TST",
                 "SHL", "SHR", "ROL", "ROR", "SWAP", "TRA", "LD", "POPF", "TFA", "TAF", "LDF", "TSTV"}
_COND = {"BEQ", "BNE", "BCS", "BCC", "BMI", "BPL"}


def _flag_lint(items, labels):
    """Warn when a conditional branch reads flags that nothing in the same
    straight-line block has set (block starts at a label or after JMP/RET)."""
    entry = set(labels.values())
    known = False
    for it in sorted((i for i in items if i[0] == "ins"), key=lambda i: i[1]):
        _, a, head, rest, ln, raw = it[:6]
        if a in entry:
            known = False
        r = rest.replace(" ", "").upper()
        if head in _COND and not known:
            WARNINGS.append(f"line {ln}: {head} reads flags not set in this block")
        if head == "LD" and r.split(",")[0] in REG_SETS.get("rsel", ()):
            pass   # DL-011 LD r,[IO:k] leaves the flags alone
        elif head in _FLAG_SETTERS or (head == "LDI" and r.startswith("A,")) or (head == "POP" and r == "A") \
                or head in ("CALL", "CALLP", "CLC", "SEC"):
            known = True
        if head in ("JMP", "RET", "RTI", "HLT", "BRA"):
            known = False


def _resolve_addr(tok, labels, here=None):
    if tok in labels:
        return labels[tok]
    return parse_number(tok, here)


# ISA lines whose pointer operand is the bare register (JMP X, CALL Y, MOV SP,X, INC X, PUSH X, POP Y);
# every other pointer operand is a memory operand and needs brackets ([X], [Y+]).
BARE_PTR_NAMES = {"JMP", "CALL", "MOV", "INC", "PUSH", "POP"}
# Where A may be written: as the only operand (PUSH A, POP A, SHL A ...) or as the first of two (ADD A,r,
# LDI A,#imm, LD A,[X], ST A,[IO:k], TST A,#imm). MOV A,r / MOV r,A are TRA r / TAR r.
A_SOLE = {"PUSH", "POP", "SHL", "SHR", "ROL", "ROR", "SWAP"}
A_FIRST = {"LDI", "LD", "ST", "ADD", "ADC", "SUB", "SBC", "CMP", "AND", "TST", "BIC", "OR", "XOR"}


def _syntax_sig(ins):
    """Operand kinds as written for an ISA line: 'ptr' is 'pbare' for the bare-register forms."""
    if ins.name in BARE_PTR_NAMES:
        return tuple("pbare" if k == "ptr" else k for k in ins.sig)
    return ins.sig


def _assemble_one(mnem, ops, addr, labels, here=None, macro=None):
    """here: value of $ (address of the source line, default addr); macro: (name, source text)
    when the instruction comes from a built-in macro expansion."""
    if here is None:
        here = addr
    # DL-010: SHL r / ROL r are ADD r,r / ADC r,r (A <- r shifted, C = old r7)
    if mnem in ("SHL", "ROL") and len(ops) == 1 and ops[0].strip().upper() in REG_SETS.get("rsel", ()):
        mnem, ops = ("ADD" if mnem == "SHL" else "ADC"), [ops[0], ops[0]]
    # DL-012: ST F,[IO:k] / LD F,[IO:k] are the ISA lines STF / LDF (0x46 / 0x47)
    if mnem in ("ST", "LD") and len(ops) == 2 and ops[0].strip().upper() == "F":
        mnem, ops = mnem + "F", [ops[1]]
    up = [o.strip().upper() for o in ops]
    if mnem == "MOV" and len(ops) == 2 and up[0] == "SP":
        cands_name = "MOV"
        kinds = [_operand_kind(ops[1])]
    elif mnem == "MOV" and len(ops) == 2 and up[0] == "A":
        cands_name = "TRA"                        # MOV A,r = TRA r
        kinds = [("rsel", up[1])]
    elif mnem == "MOV" and len(ops) == 2 and up[1] == "A":
        cands_name = "TAR"                        # MOV r,A = TAR r
        kinds = [("rsel", up[0])]
    elif mnem == "MOV" and len(ops) == 2:
        cands_name = "MOV"
        kinds = [("rsel", up[0]), ("rsel", up[1])]
    else:
        cands_name = mnem
        if up == ["A"] and mnem in A_SOLE:
            ops = []
        elif len(ops) == 2 and up[0] == "A" and mnem in A_FIRST:
            ops = ops[1:]
        if any(o.strip().upper() == "A" for o in ops):
            raise AsmError(f"{mnem} {','.join(up)}: A is not allowed in this operand position (A is only "
                           "the first operand, or the only operand of PUSH, POP and the shifts)")
        kinds = [_operand_kind(o) for o in ops]

    # DL-011 / DL-014: memory operands of LD, ST and the ALU need brackets ([X], [Y], [X+], [Y+])
    if cands_name in NAMED_ALU or cands_name in ("LD", "ST"):
        if any(k == "pbare" or v.replace(" ", "").upper() in ("X+", "Y+") for k, v in kinds):
            raise AsmError(f"{cands_name}: pointer operand must be written [X], [Y], [X+] or [Y+]")
    # DL-014: loading a byte of p while p counts is undefined
    if cands_name == "LD" and len(ops) == 2:
        dst, src = ops[0].strip().upper(), ops[1].replace(" ", "").upper()
        if src in ("[X+]", "[Y+]") and dst in (src[1] + "L", src[1] + "H"):
            raise AsmError(f"LD {dst},{src}: loading a byte of the pointer that counts in the same step is undefined")
    # JMP, CALL, MOV SP, INC, PUSH, POP name the pointer register itself: no brackets
    if cands_name in BARE_PTR_NAMES and any(k in ("ptr", "ptrinc") for k, _ in kinds):
        raise AsmError(f"{cands_name}: the pointer register is written without brackets "
                       f"({cands_name} {'SP,' if cands_name == 'MOV' else ''}X or Y)")
    # 'addr' operands are resolved after the instruction is chosen
    sig = tuple(k for k, _ in kinds)
    cands = [i for i in INSTRS if i.name == cands_name and _syntax_sig(i) == sig]
    if not cands:
        raise AsmError(f"no instruction {cands_name} with operands {ops}")
    if len(cands) > 1:
        raise AsmError(f"ambiguous {cands_name} {ops}: {cands}")
    ins = cands[0]
    widths = find_free_width(ins)
    values = []
    for (kind, raw), width in zip(kinds, widths):
        if kind in REG_SETS:
            names = REG_SETS[kind]
            v = _reg_index(names, raw)
        elif kind == "rsel":
            v = _reg_index(REG_SETS["rsel"], raw)
        elif kind in ("ptr", "ptrinc", "pbare"):
            v = _reg_index(REG_SETS["ptr"], raw)
        elif kind == "imm":
            v = parse_number(raw, here)
            # as DB / DW: -2^(n-1) .. 2^n - 1, stored as n bits (#-1 = #0xFF, #~0x0F = #0xF0)
            if -(1 << (width - 1)) <= v < 0:
                v &= (1 << width) - 1
        elif kind == "port":
            v = parse_number(raw, here)
            if not 0 <= v <= 0xFF:
                raise AsmError(f"[IO:{raw}] offset must be 0..255")
        elif kind == "addr":
            v = _resolve_addr(raw, labels, here)
            if cands_name in BRANCHES or cands_name == "CALLP":
                if v & 1:
                    raise AsmError(f"{cands_name} target {raw} ({v:04X}) is odd; targets must be even")
            if cands_name == "CALLP":
                # Q4: target must be in the call page; operand = low byte
                if (v >> 8) != _ASM_CALL_PAGE:
                    raise AsmError(f"CALLP target {raw} ({v:04X}) not in call page {_ASM_CALL_PAGE:02X}")
                v &= 0xFF
            if cands_name in BRANCHES:
                nxt = addr + 2
                if (v & 0xFF00) != (nxt & 0xFF00):
                    if macro and raw.startswith("__"):
                        # internal skip label of a built-in macro: name the macro and its source line
                        raise AsmError(f"branch {macro[0]} crosses page (from {addr:04X} to {v:04X}): internal "
                                       f"skip branch of the {macro[0]} macro in '{macro[1]}'")
                    raise AsmError(f"branch {raw} crosses page (from {addr:04X} to {v:04X})")
                v &= 0xFF
        else:
            raise AsmError(f"unknown kind {kind}")
        if not 0 <= v < 2 ** width:
            raise AsmError(f"value {v} does not fit {width} bits")
        values.append(v)
    # U1: MOV pattern is --sss ddd, so free letters come out as [s, d]; keep operand order
    if [l for l, _ in ins.free] == ["s", "d"]:
        values = values[::-1]
    return encode(ins, values), ins


# ---------------------------------------------------------------- decode
NAMED_ALU = {  # name -> (ss, inv, use_c, nowrite)
    "ADD": (0, 0, 0, 0), "ADC": (0, 0, 1, 0), "SUB": (0, 1, 0, 0),
    "SBC": (0, 1, 1, 0), "CMP": (0, 1, 0, 1), "AND": (1, 0, 0, 0),
    "TST": (1, 0, 0, 1), "BIC": (1, 1, 0, 0), "OR": (2, 0, 0, 0),
    "XOR": (3, 0, 0, 0),
}
ALU_NAMES = ["ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "CMP"]
BR_NAMES = ["BRA", "BEQ", "BNE", "BCS", "BCC", "BMI", "BPL"]
SHF_NAMES = ["SHL", "SHR", "ROL", "ROR", "SWAP"]
SHF_R_NAMES = ["SHR", "ROR", "SWAP"]   # 0x3D-0x3F: A <- op(r) (DL-010)
_BITS_TO_NAME = {v: k for k, v in NAMED_ALU.items()}


def decode(op, o):
    """Return (mnemonic, args). Mnemonic is the ISA mnemonic."""
    if op == 0x00: return "NOP", {}
    if op == 0x01: return "EI", {}
    if op == 0x02: return "DI", {}
    if op == 0x03: return "CLC", {}
    if op == 0x04: return "SEC", {}
    if op == 0x05: return "RET", {}
    if op == 0x06: return "RTI", {}
    if op == 0x07: return "WAI", {}
    if op == 0xFF: return "HLT", {}
    if 0x08 <= op <= 0x0F: return "LDI", {"r": op & 7, "imm": o}
    if 0x10 <= op <= 0x16: return BR_NAMES[op & 7], {"t": o}
    if op == 0x18: return "JMP", {"p": o & 1}
    if op == 0x19: return "CALL", {"p": o & 1}
    if op == 0x1A: return "CALLP", {"c": o}
    if op == 0x1B: return "MOV", {"sp_p": o & 1}
    if op == 0x20:
        ss, inv, c, nw, r = o >> 6, (o >> 5) & 1, (o >> 4) & 1, (o >> 3) & 1, o & 7
        key = (ss, inv, c if ss == 0 else 0, nw)
        name = _BITS_TO_NAME.get(key, "ALU_R")
        return name, {"kind": "R", "ss": ss, "inv": inv, "c": c, "nw": nw, "r": r}
    if op in (0x22, 0x23):   # DL-011 ALU A,[p] / A,[p+]: ALU_R operand bits, b0 = pointer
        ss, inv, c, nw = o >> 6, (o >> 5) & 1, (o >> 4) & 1, (o >> 3) & 1
        key = (ss, inv, c if ss == 0 else 0, nw)
        name = _BITS_TO_NAME.get(key, "ALU_R")
        return name, {"kind": "M", "ss": ss, "inv": inv, "c": c, "nw": nw, "p": o & 1, "post": op & 1}
    if op == 0x21: return "TST", {"kind": "I", "imm": o, "ss": 1, "inv": 0, "c": 0, "nw": 1}
    if 0x28 <= op <= 0x2F:
        return ALU_NAMES[op & 7], {"kind": "I", "imm": o, "ss": NAMED_ALU[ALU_NAMES[op & 7]][0],
                                   "inv": NAMED_ALU[ALU_NAMES[op & 7]][1],
                                   "c": NAMED_ALU[ALU_NAMES[op & 7]][2],
                                   "nw": NAMED_ALU[ALU_NAMES[op & 7]][3]}
    if 0x30 <= op <= 0x37:
        n = ALU_NAMES[op & 7]
        return n, {"kind": "RR", "d": (o >> 3) & 7, "s": o & 7, "ss": NAMED_ALU[n][0],
                   "inv": NAMED_ALU[n][1], "c": NAMED_ALU[n][2], "nw": NAMED_ALU[n][3]}
    if 0x38 <= op <= 0x3C: return SHF_NAMES[op & 7], {}
    if 0x3D <= op <= 0x3F: return SHF_R_NAMES[op - 0x3D], {"r": o & 7}   # DL-010
    if op == 0x40: return "TRA", {"r": o & 7}
    if op == 0x41: return "TAR", {"r": o & 7}
    if op == 0x42: return "MOV", {"d": o & 7, "s": (o >> 3) & 7}   # U1
    if op == 0x43: return "LDI", {"imm": o, "A": True}
    if op == 0x46: return "STF", {"k": o}                            # DL-012
    if op == 0x47: return "LDF", {"k": o}                            # DL-012
    if op == 0x44: return "TFA", {}                                  # DL-011
    if op == 0x45: return "TAF", {}                                  # DL-011
    if 0x50 <= op <= 0x56:
        table = {0x50: ("LD", "P"), 0x51: ("LD", "Q"), 0x52: ("ST", "P"),
                 0x53: ("ST", "Q"), 0x54: ("LD", "IO"), 0x55: ("ST", "IO"), 0x56: ("INC", "P")}
        mn, mode = table[op]
        return mn, {"mode": mode, "p": o & 1, "k": o}
    if op in (0x58, 0x59):   # DL-011 ST r,[p] / ST r,[p+]: r = operand b5-b3, p = b0
        return "ST", {"mode": "RQ" if op & 1 else "RP", "r": (o >> 3) & 7, "p": o & 1}
    if 0x68 <= op <= 0x6F: return "LD", {"mode": "IOR", "r": op & 7, "k": o}   # DL-011
    if 0x78 <= op <= 0x87:   # DL-014 LD r,[p] / [p+]: r = opcode b2-b0, p = operand b0
        return "LD", {"mode": "RQ" if op & 0x80 else "RP", "r": op & 7, "p": o & 1}
    if op == 0x48: return "TSTV", {"k": o}                           # DL-014
    if 0x70 <= op <= 0x77:   # DL-012 ALU A,[IO:k]: function from the opcode as 0x28-0x2F
        return ALU_NAMES[op & 7], {"kind": "K", "k": o, "ss": NAMED_ALU[ALU_NAMES[op & 7]][0],
                                   "inv": NAMED_ALU[ALU_NAMES[op & 7]][1]}
    if op == 0x60: return "PUSH", {"r": o & 7}
    if op == 0x61: return "POP", {"r": o & 7}
    if op == 0x62: return "PUSH", {"A": True}
    if op == 0x63: return "POP", {"A": True}
    if op == 0x64: return "PUSHF", {}
    if op == 0x65: return "POPF", {}
    if op == 0x66: return "PUSH", {"ptr": o & 1}
    if op == 0x67: return "POP", {"ptr": o & 1}
    if op == 0xFE: return "BRK", {}
    return "ILLEGAL", {"op": op, "o": o}


# ---------------------------------------------------------------- emulator
class CPU:
    COND = ["1", "Z", "!Z", "C", "!C", "N", "!N"]

    def __init__(self, io_base=DEFAULT_IO_BASE, call_page=DEFAULT_CALL_PAGE, sp=DEFAULT_SP):
        self.mem = bytearray(65536)
        self.R = [0] * 8  # R0 R1 R2 R3 XL XH YL YH
        self.A = 0
        self.pc = VEC_RESET
        self.SP = sp
        self.Z = self.C = self.N = self.I = 0
        self.io_base = io_base
        self.call_page = call_page
        self.halted = False
        self.steps = 0
        self.irq_sources = 0   # bitmask of asserted IRQ sources (R2-S2)
        self.irq_sync = False  # synchronized copy seen by the CPU
        self.nmi_req = False   # edge pulse, cleared when taken
        self.waiting = False   # set by WAI (Q15)
        self.illegal = None    # (pc, op, operand) of the last unused opcode hit
        self.odd_fetch = None  # first odd PC fetched (JMP/CALL p or RET to an odd address); hardware runs on misaligned
        self.undefined = None  # first (pc, op, operand) of an undefined encoding (DL-014: LD XL/XH,[X+], LD YL/YH,[Y+])
        self.port_range_ptr = None  # first (pc, addr) of a pointer or stack access to 0xFF00-0xFF1F (DL-016: RAM, not a port)
        self.rom_write = None  # first (pc, addr) of a store to the program ROM 0x0000-0x7FFF: dropped (flash /WE tied high)
        self.ipc = 0           # address of the instruction being executed
        self.sp_init = False   # S5: becomes True after MOV SP,X
        self.uninit_sp_uses = 0  # S5: stack ops done before any SP load
        self.cycles = 0        # clock steps, from steps= in the ISA
        self.port_read = lambda k: 0    # device hook for ports 0x00-0x1F
        self.port_write = lambda k, v: None

    def _enter_interrupt(self, vector, brk=False):
        # Q9: push PCH, PCL, F; clear I; jump to vector
        # R2-S3: BRK pushes F with bit 4 set so the dispatcher can skip the ack.
        if not brk:
            self.cycles += INT_ENTRY_STEPS   # BRK's steps= already includes entry
        self.push(self.pc >> 8)
        self.push(self.pc & 0xFF)
        self.push(self.flags_byte() | (0x10 if brk else 0))
        self.I = 0
        self.pc = vector

    # helpers
    def ptr(self, p):
        return (self.R[5] << 8 | self.R[4]) if p == 0 else (self.R[7] << 8 | self.R[6])

    def set_ptr(self, p, v):
        if p == 0:
            self.R[4], self.R[5] = v & 0xFF, (v >> 8) & 0xFF
        else:
            self.R[6], self.R[7] = v & 0xFF, (v >> 8) & 0xFF

    # R2-S2: IRQ sources are a bitmask (bit n = source n, bit 0 = VBLANK).
    # The CPU sees the wired-OR level. A write of v to IRQ_ACK clears the sources set in v.
    @property
    def irq_line(self):
        return bool(self.irq_sources)

    @irq_line.setter
    def irq_line(self, level):
        self.irq_sources = (self.irq_sources | 1) if level else 0

    # DL-016: io=True only for [IO:k] accesses (address source ADDR=IO). Ports are selected from IRL (k < 0x20)
    # in such a step; every other access is memory, 0xFF00-0xFF1F included (32 bytes of ordinary RAM).
    def _note_port_range(self, a):
        if self.io_base <= a < self.io_base + IO_PORT_COUNT and self.port_range_ptr is None:
            self.port_range_ptr = (self.ipc, a)   # debug aid: probably meant a port

    def rd(self, a, io=False):
        a &= 0xFFFF
        if io:
            if self.io_base <= a < self.io_base + IO_PORT_COUNT:
                return self.port_read(a - self.io_base) & 0xFF
        else:
            self._note_port_range(a)
        return self.mem[a]

    def wr(self, a, v, io=False):
        a &= 0xFFFF
        if io and self.io_base <= a < self.io_base + IO_PORT_COUNT:
            k = a - self.io_base
            if k == IRQ_ACK_PORT:
                self.irq_sources &= ~v & 0xFF   # R2-S2: clear selected sources
            self.port_write(k, v & 0xFF)
            return
        if not io:
            self._note_port_range(a)
            if a <= ROM_TOP:
                # memory map (DL-007): the program ROM is read-only; the CPU board ties the flash /WE high and
                # gates RAM /WE with A15 (DL-018), so the store changes nothing. Debug aid: record the first one.
                if self.rom_write is None:
                    self.rom_write = (self.ipc, a)
                return
        self.mem[a] = v & 0xFF

    def push(self, v):
        if not self.sp_init:
            self.uninit_sp_uses += 1
        self.wr(self.SP, v)
        self.SP = (self.SP - 1) & 0xFFFF

    def pop(self):
        if not self.sp_init:
            self.uninit_sp_uses += 1
        self.SP = (self.SP + 1) & 0xFFFF
        return self.rd(self.SP)

    def flags_byte(self):
        return self.Z | (self.C << 1) | (self.N << 2) | (self.I << 3)

    def set_flags_byte(self, b):
        self.Z, self.C, self.N, self.I = b & 1, (b >> 1) & 1, (b >> 2) & 1, (b >> 3) & 1

    def _zn(self, res):
        self.Z = int((res & 0xFF) == 0)
        self.N = (res >> 7) & 1

    def alu(self, ss, inv, use_c, a, b):
        """ALU core. Returns result (not written to A). Sets Z N C."""
        if ss == 0:
            bb = (~b & 0xFF) if inv else b
            cin = self.C if use_c else inv
            full = a + bb + cin
            res = full & 0xFF
            self.C = (full >> 8) & 1
        else:
            self.C = 0  # assumption: logic ops clear C
            bb = (~b & 0xFF) if inv else b   # inv applies to all logic functions
            if ss == 1:
                res = a & bb
            elif ss == 2:
                res = a | bb
            else:
                res = a ^ bb
        self._zn(res)
        return res

    def _alu_named(self, name, a, b, write_a=True):
        ss, inv, c, nw = NAMED_ALU[name]
        res = self.alu(ss, inv, c, a, b)
        if write_a and not nw:
            self.A = res
        return res

    def load(self, mem):
        for a, v in mem.items():
            self.mem[a & 0xFFFF] = v

    def step(self):
        # S2 model: IRQ is a level (irq_line) owned by the device. The CPU
        # samples it through a one-boundary synchronizer (irq_sync). The
        # device clears it by a write to port IRQ_ACK (0x0F). NMI is an edge
        # (nmi_req, one-shot).
        irq_s = self.irq_sync
        self.irq_sync = self.irq_line
        if self.halted:
            if not self.nmi_req:
                return
            self.halted = False   # NMI releases HLT
        if self.waiting:
            # WAI wakes on NMI or on a synchronized IRQ level, whatever I is.
            # I=0: execution continues after WAI and the level stays pending.
            if self.nmi_req or irq_s:
                self.waiting = False
            else:
                self.steps += 1
                self.cycles += 1
                return
        if self.nmi_req:
            self.nmi_req = False
            self._enter_interrupt(VEC_NMI)
            return
        if irq_s and self.I:
            self._enter_interrupt(VEC_IRQ)
            return
        pc = self.pc
        self.ipc = pc
        if pc & 1 and self.odd_fetch is None:
            self.odd_fetch = pc   # debug aid only: execution continues as the hardware would
        op, o = self.mem[pc], self.mem[(pc + 1) & 0xFFFF]   # fetch: always memory (DL-016)
        self.pc = (pc + 2) & 0xFFFF
        mn, a = decode(op, o)
        self.steps += 1
        self.cycles += steps_for_word((op << 8) | o)
        if mn == "ILLEGAL":
            # Spec (sim finding): unused opcodes run the HLT microcode. Record where.
            self.illegal = (pc, op, o)
            self.halted = True
            return
        if 0x3D <= op <= 0x3F:
            self.A = self.R[a["r"]]   # DL-010 register shift: step 2 A <- r (flags kept), then the A form
        if mn == "NOP": pass
        elif mn == "EI": self.I = 1
        elif mn == "DI": self.I = 0
        elif mn == "CLC": self.C = 0
        elif mn == "SEC": self.C = 1
        elif mn == "RET":
            lo = self.pop(); hi = self.pop()
            self.pc = (hi << 8) | lo
        elif mn == "RTI":
            self.set_flags_byte(self.pop())
            lo = self.pop(); hi = self.pop()
            self.pc = (hi << 8) | lo   # I comes from the popped F (B1)
        elif mn == "HLT": self.halted = True
        elif mn == "WAI": self.waiting = True
        elif mn == "LDI":
            if a.get("A"): self.A = a["imm"]; self._zn(self.A)   # F1
            else: self.R[a["r"]] = a["imm"]
        elif mn in BR_NAMES:
            cond = BR_NAMES.index(mn)
            taken = [True, self.Z, not self.Z, self.C, not self.C, self.N, not self.N][cond]
            if taken:
                self.pc = (self.pc & 0xFF00) | a["t"]
        elif mn == "JMP":
            self.pc = self.ptr(a["p"])
        elif mn == "CALL":
            self.push(self.pc >> 8); self.push(self.pc & 0xFF)
            self.pc = self.ptr(a["p"])
        elif mn == "CALLP":
            self.push(self.pc >> 8); self.push(self.pc & 0xFF)
            self.pc = (self.call_page << 8) | a["c"]
        elif mn == "MOV" and "sp_p" in a:
            self.SP = self.ptr(a["sp_p"])
            self.sp_init = True
        elif mn == "MOV" and "d" in a:
            self.R[a["d"]] = self.R[a["s"]]
        elif mn in ALU_NAMES or mn in ("TST", "BIC", "ALU_R"):
            if a.get("kind") == "R":
                self.alu_write(a["ss"], a["inv"], a["c"], a["nw"], self.A, self.R[a["r"]])
            elif a.get("kind") == "M":   # DL-011: B <- [p] (post-increment in the same step), A <- A op B
                addr = self.ptr(a["p"])
                b = self.rd(addr)
                if a["post"]: self.set_ptr(a["p"], addr + 1)
                self.alu_write(a["ss"], a["inv"], a["c"], a["nw"], self.A, b)
            elif a.get("kind") == "I":
                self._alu_named(mn, self.A, a["imm"]) if mn in NAMED_ALU else None
            elif a.get("kind") == "K":   # DL-012: B <- [IO:k], A <- A op B, flags as ALU A,#imm
                self._alu_named(mn, self.A, self.rd(self.io_base + a["k"], io=True))
            elif a.get("kind") == "RR":
                self.A = self.R[a["d"]]
                self._alu_named(mn, self.A, self.R[a["s"]])
        elif mn == "TFA":   # DL-011: A <- F, Z N from the value, C kept
            self.A = self.flags_byte(); self._zn(self.A)
        elif mn == "TAF":   # DL-011: F <- A, Z C N and I
            self.set_flags_byte(self.A)
        elif mn == "STF":   # DL-012: [IO:k] <- F (b4-b7 = 0), flags unchanged
            self.wr(self.io_base + a["k"], self.flags_byte(), io=True)
        elif mn == "LDF":   # DL-012: F <- [IO:k], loads Z C N and I
            self.set_flags_byte(self.rd(self.io_base + a["k"], io=True))
        elif mn == "TSTV":  # DL-014: Z N from [IO:k]; A, C, I unchanged
            self._zn(self.rd(self.io_base + a["k"], io=True))
        elif mn == "TRA": self.A = self.R[a["r"]]; self._zn(self.A)   # F1
        elif mn == "TAR": self.R[a["r"]] = self.A
        elif mn == "SHL":
            self.C = (self.A >> 7) & 1; self.A = (self.A << 1) & 0xFF; self._zn(self.A)
        elif mn == "SHR":
            self.C = self.A & 1; self.A = self.A >> 1; self._zn(self.A)
        elif mn == "ROL":
            c = self.C; self.C = (self.A >> 7) & 1
            self.A = ((self.A << 1) | c) & 0xFF; self._zn(self.A)
        elif mn == "ROR":
            c = self.C; self.C = self.A & 1
            self.A = (self.A >> 1) | (c << 7); self._zn(self.A)
        elif mn == "SWAP":
            self.A = ((self.A << 4) | (self.A >> 4)) & 0xFF; self._zn(self.A)
        elif mn == "LD":
            if a["mode"] == "IOR":   # DL-011: r <- [IO:k], flags unchanged
                self.R[a["r"]] = self.rd(self.io_base + a["k"], io=True)
                return
            if a["mode"] in ("RP", "RQ"):   # DL-014: r <- [p], flags unchanged; [p+] counts after the load
                addr = self.ptr(a["p"])
                if a["mode"] == "RQ" and a["r"] >> 1 == 2 + a["p"] and self.undefined is None:
                    # r is a byte of the counting pointer: undefined on the hardware (load and count on one edge).
                    # Debug aid only: execution continues like the microcode model (the count wins).
                    at = (self.pc - 2) & 0xFFFF
                    self.undefined = (at, self.mem[at], self.mem[(at + 1) & 0xFFFF])
                self.R[a["r"]] = self.rd(addr)
                if a["mode"] == "RQ": self.set_ptr(a["p"], addr + 1)
                return
            if a["mode"] == "IO":
                self.A = self.rd(self.io_base + a["k"], io=True)
            else:
                addr = self.ptr(a["p"])
                self.A = self.rd(addr)
                if a["mode"] == "Q": self.set_ptr(a["p"], addr + 1)
            self._zn(self.A)   # F1
        elif mn == "ST":
            if a["mode"] == "IO":
                self.wr(self.io_base + a["k"], self.A, io=True)
            elif a["mode"] in ("RP", "RQ"):   # DL-011: [p] <- r (value before any post-increment)
                addr = self.ptr(a["p"])
                self.wr(addr, self.R[a["r"]])
                if a["mode"] == "RQ": self.set_ptr(a["p"], addr + 1)
            else:
                addr = self.ptr(a["p"])
                self.wr(addr, self.A)
                if a["mode"] == "Q": self.set_ptr(a["p"], addr + 1)
        elif mn == "INC":
            self.set_ptr(a["p"], self.ptr(a["p"]) + 1)
        elif mn == "BRK":
            self._enter_interrupt(VEC_IRQ, brk=True)
        elif mn == "PUSH" and "ptr" in a:
            v = self.ptr(a["ptr"]); self.push(v >> 8); self.push(v & 0xFF)
        elif mn == "POP" and "ptr" in a:
            lo = self.pop(); hi = self.pop(); self.set_ptr(a["ptr"], (hi << 8) | lo)
        elif mn == "PUSH":
            if a.get("A"): self.push(self.A)
            else: self.push(self.R[a["r"]])
        elif mn == "POP":
            if a.get("A"): self.A = self.pop(); self._zn(self.A)   # F1
            else: self.R[a["r"]] = self.pop()
        elif mn == "PUSHF": self.push(self.flags_byte())
        elif mn == "POPF": self.set_flags_byte(self.pop())
        else:
            raise RuntimeError(f"unhandled {mn}")

    def alu_write(self, ss, inv, c, nw, a, b):
        res = self.alu(ss, inv, c, a, b)
        if not nw:
            self.A = res

    def run(self, max_steps=100000):
        while not self.halted:
            if self.steps >= max_steps:
                raise RuntimeError("step limit reached")
            self.step()
        return self.steps


def run_source(source, max_steps=100000, call_page=None, **kw):
    mem, labels, listing = assemble(source, call_page=call_page)
    kw["call_page"] = DEFAULT_CALL_PAGE if call_page is None else call_page
    cpu = CPU(**kw)
    cpu.load(mem)
    cpu.run(max_steps)
    return cpu, labels, listing


load_isa()


# ---------------------------------------------------------------- CLI
def main(argv):
    max_steps = 100000
    show_steps = "--steps" in argv
    argv = [x for x in argv if x != "--steps"]
    if "--max-steps" in argv:
        i = argv.index("--max-steps")
        try:
            max_steps = int(argv[i + 1], 0)
        except (IndexError, ValueError):
            print("--max-steps needs a number")
            return 2
        argv = argv[:i] + argv[i + 2:]
    if len(argv) < 3 or argv[1] not in ("asm", "run"):
        print("usage: isaac_newtoast.py asm FILE.asm [OUT.bin] [--steps] | isaac_newtoast.py run FILE.asm [--max-steps N]")
        return 2
    src = Path(argv[2]).read_text(encoding="utf-8")
    if argv[1] == "asm":
        mem, labels, listing = assemble(src, base_dir=Path(argv[2]).parent)
        for w in WARNINGS:
            print("warning:", w, file=sys.stderr)
        if show_steps:
            # listing with the clock steps of each instruction (today's microcode, not ISA)
            total = 0
            for line in listing:
                f = line[6:10]
                if re.fullmatch(r"[0-9A-F]{4}", f) and line[10:12] == "  ":
                    n = steps_for_word(int(f, 16))
                    total += n
                    print(f"{line[:12]}{n:>2} st  {line[12:]}")
                else:
                    print(f"{line[:12]}      {line[12:]}")
            print(f"; static sum of instruction steps: {total}")
        else:
            print("\n".join(listing))
        if len(argv) > 3:
            top = max(mem) + 1
            out = bytes(mem.get(i, 0) for i in range(top))
            Path(argv[3]).write_bytes(out)
            print(f"wrote {len(out)} bytes to {argv[3]}")
        return 0
    cpu, labels, listing = run_source(src, max_steps=max_steps)
    print(f"halted after {cpu.steps} instructions, {cpu.cycles} clock steps, PC={cpu.pc:04X}")
    print("A=%02X R0=%02X R1=%02X R2=%02X R3=%02X XL=%02X XH=%02X YL=%02X YH=%02X SP=%04X Z=%d C=%d N=%d" % (
        cpu.A, *cpu.R, cpu.SP, cpu.Z, cpu.C, cpu.N))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except AsmError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
