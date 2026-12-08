#!/usr/bin/env python3
"""isaac_newtoast microcode: control-signal spec, ROM image generator, and a
micro-step simulator that is checked in lockstep against the instruction-level
emulator (isaac_newtoast.py).

Hardware model (rev 4, R2-B1 / R2-B2):
  - one 8-bit data bus, one source per step (BUS field), one bus destination
    per step (DEST field)
  - A loads only from the bus. ALU result reaches the bus through a 74HC245.
  - B latch (74HC574) loads from the bus THROUGH the 74HC86 inverter, so the
    inv control must be valid in the step that loads B.
  - fetch: step 0 opcode, step 1 operand, execute from step 2
  - DL-017: in step 1 a hardware decode of IR_H (enabled by control bit S1) finishes
    branches (2 steps) and loads B for ALU A,#imm (3 steps)
  - interrupt entry uses the ROM rows with the IRQ address bit set (no fetch)
  - microcode ROM: SST39SF010A (128K x 8, 17 address bits); control word width
    must fit the number of microcode ROM chips (assumed 4 -> 32 bits)

Outputs (build/): microcode_table.csv (per opcode, per step, signals),
flags_table.csv, microcode_rom{0..3}.bin. Run: python3 microcode.py
"""
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

ROM_CHIPS = 4  # DECIDED 2026-12-02: 4 x SST39SF010A microcode + 1 boot ROM = 5 flash in use

# ------------------------------------------------------------ fields
BUS = ["NONE", "MEM", "REG", "A", "ALU", "IMM", "PCL", "PCH", "F", "SHR", "ROR", "SWAP", "VEC"]
DEST = ["NONE", "IR_H", "IR_L", "A", "REG", "B", "PCL", "PCH", "F", "SPL", "SPH", "MEM_W"]
ADDR = ["PC", "PTR", "SP", "IO"]
RD = ["OPLO", "OPMID", "PTRL", "PTRH"]
WR = ["OPLO", "OPC", "PTRL", "PTRH"]
COUNT = ["NONE", "PC+", "PTR+", "SP+", "SP-"]
PCHC = ["NONE", "PAGE00", "PAGECALL"]          # PCH loads a constant page
FLAG = ["NONE", "EI", "DI", "CLC", "SEC", "ALU_NZC", "SHIFT_NZC", "NZ"]
SEQ = ["NONE", "END", "HALT", "WAIT"]

FIELDS = [  # name, width, value list (None = raw bits)
    ("BUS", 4, BUS), ("DEST", 4, DEST), ("ADDR", 2, ADDR), ("RD", 2, RD), ("WR", 2, WR),
    ("ALU", 4, None),        # ss(2) inv(1) cuse(1), microcode form
    ("ALU_OP", 1, None),     # 1: ALU control from operand bits (0x20)
    ("COUNT", 3, COUNT), ("PCHC", 2, PCHC), ("FLAG", 3, FLAG),
    ("PUSH_B", 1, None), ("COND", 1, None), ("SEQ", 2, SEQ),
    ("S1", 1, None),         # DL-017: set only in the fetch step-1 word (operand fetch) of every row
]
# ISTART (instruction boundary, DL-006 step button) is NOT a ROM bit (R3-S5):
# it is the DEST decoder line DEST=IR_H, which is active only in fetch step 0.
# Bit 31 = S1 (DL-017, was spare). S1 enables the step-1 decode of IR_H (hardware, not ROM rows):
#   0x10-0x16 (branches): PCL <- operand if the condition holds, and the sequencer ends the
#                         instruction (END) after step 1: 2 steps.
#   0x28-0x2F (ALU A,#imm): B latch <- operand through the 74HC86, inverted for SUB, SBC, CMP;
#                         the ROM row's step 2 is the ALU -> A step: 3 steps.
# The step-1 word itself is identical in every row (it is prefetched with the OLD opcode).
S1_BRANCH = range(0x10, 0x17)      # 0x17 (reserved) is excluded by the decode and still halts
S1_ALU_IMM = range(0x28, 0x30)
S1_INV = (2, 3, 7)                 # IR_H b2-b0 of SUB, SBC, CMP #imm: B is inverted
WIDTH = sum(w for _, w, _ in FIELDS)

ALU_CTL = {  # name -> (ss, inv, cuse)
    "ADD": (0, 0, 0), "ADC": (0, 0, 1), "SUB": (0, 1, 0), "SBC": (0, 1, 1),
    "AND": (1, 0, 0), "BIC": (1, 1, 0), "OR": (2, 0, 0), "XOR": (3, 0, 0),
}
ALU_I_ORDER = ["ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "SUB"]  # CMP = SUB, no write


def S(**kw):
    return kw


FETCH = [S(ADDR="PC", BUS="MEM", DEST="IR_H", COUNT="PC+"),
         S(ADDR="PC", BUS="MEM", DEST="IR_L", COUNT="PC+", S1=1)]
HLT_SEQ = FETCH + [S(SEQ="HALT")]


def alu_bits(name):
    ss, inv, c = ALU_CTL[name]
    return (ss << 2) | (inv << 1) | c


def push(src, **kw):
    return S(ADDR="SP", BUS=src, DEST="MEM_W", COUNT="SP-", **kw)


def add_write_hold(seq):
    """tWR fix (owner decision 2026-12-03, option 1): every write step is followed
    by a hold step that keeps ADDR and BUS with no WE, so the address and data
    stay valid for a full step after WE ends. Counting (SP-, PTR+) and SEQ move
    to the hold step, because a count changes the address at the step edge."""
    out = []
    for st in seq:
        if st.get("DEST") == "MEM_W":
            w = {k: v for k, v in st.items() if k not in ("COUNT", "SEQ")}
            h = {k: v for k, v in st.items() if k in ("ADDR", "BUS", "RD", "PUSH_B", "COUNT", "SEQ")}
            out += [w, h]
        else:
            out.append(st)
    return out


def program(op):
    seq = _program_raw(op)
    return add_write_hold(seq) if seq else seq


def _program_raw(op):
    """Micro-step list for an opcode (fetch included). None = unused."""
    e = lambda *steps: FETCH + list(steps[:-1]) + [dict(steps[-1], SEQ=steps[-1].get("SEQ", "END"))]  # noqa: E731
    if op == 0x00: return e(S())
    if 0x01 <= op <= 0x04: return e(S(FLAG=["EI", "DI", "CLC", "SEC"][op - 1]))
    if op == 0x05:  # RET
        return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="PCL", COUNT="SP+"),
                 S(ADDR="SP", BUS="MEM", DEST="PCH"))
    if op == 0x06:  # RTI
        return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="F", COUNT="SP+"),
                 S(ADDR="SP", BUS="MEM", DEST="PCL", COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="PCH"))
    if op == 0x07: return e(S(SEQ="WAIT"))
    if 0x08 <= op <= 0x0F: return e(S(BUS="IMM", DEST="REG", WR="OPC"))
    # DL-017: the step-1 decode loads PCL (condition true) and ends the instruction; no ROM step of its own
    if op in S1_BRANCH: return list(FETCH)
    if op == 0x18: return e(S(BUS="REG", RD="PTRL", DEST="PCL"), S(BUS="REG", RD="PTRH", DEST="PCH"))
    if op == 0x19: return e(push("PCH"), push("PCL"),
                            S(BUS="REG", RD="PTRL", DEST="PCL"), S(BUS="REG", RD="PTRH", DEST="PCH"))
    if op == 0x1A: return e(push("PCH"), push("PCL"), S(BUS="IMM", DEST="PCL", PCHC="PAGECALL"))
    if op == 0x1B: return e(S(BUS="REG", RD="PTRL", DEST="SPL"), S(BUS="REG", RD="PTRH", DEST="SPH"))
    if op == 0x20:  # ALU A,r operand-direct; inv must be valid while B loads
        return e(S(BUS="REG", RD="OPLO", DEST="B", ALU_OP=1),
                 S(BUS="ALU", DEST="A", ALU_OP=1, FLAG="ALU_NZC"))
    if op in (0x22, 0x23):  # DL-011 ALU A,[p] / [p+]: address-setup step first (RAM -> 86 -> B timing)
        return e(S(ADDR="PTR"),
                 S(ADDR="PTR", BUS="MEM", DEST="B", ALU_OP=1, **({"COUNT": "PTR+"} if op == 0x23 else {})),
                 S(BUS="ALU", DEST="A", ALU_OP=1, FLAG="ALU_NZC"))
    if op == 0x21:  # TST #imm
        return e(S(BUS="IMM", DEST="B", ALU=alu_bits("AND")),
                 S(BUS="ALU", DEST="NONE", ALU=alu_bits("AND"), FLAG="ALU_NZC"))
    if op in S1_ALU_IMM:   # DL-017: B <- operand in step 1 (step-1 decode), so only the ALU -> A step is left
        n = ALU_I_ORDER[op & 7]
        dest = "NONE" if (op & 7) == 7 else "A"
        return e(S(BUS="ALU", DEST=dest, ALU=alu_bits(n), FLAG="ALU_NZC"))
    if 0x70 <= op <= 0x77:  # DL-012 ALU A,[IO:k]: function from the opcode, address-setup step first (R3-B1)
        n = ALU_I_ORDER[op & 7]
        dest = "NONE" if (op & 7) == 7 else "A"
        return e(S(ADDR="IO"),
                 S(ADDR="IO", BUS="MEM", DEST="B", ALU=alu_bits(n)),
                 S(BUS="ALU", DEST=dest, ALU=alu_bits(n), FLAG="ALU_NZC"))
    if 0x30 <= op <= 0x37:
        n = ALU_I_ORDER[op & 7]
        dest = "NONE" if (op & 7) == 7 else "A"
        return e(S(BUS="REG", RD="OPMID", DEST="A"),
                 S(BUS="REG", RD="OPLO", DEST="B", ALU=alu_bits(n)),
                 S(BUS="ALU", DEST=dest, ALU=alu_bits(n), FLAG="ALU_NZC"))
    if op in (0x38, 0x3A):  # SHL = ADD A,A ; ROL = ADC A,A
        n = "ADD" if op == 0x38 else "ADC"
        return e(S(BUS="A", DEST="B", ALU=alu_bits(n)),
                 S(BUS="ALU", DEST="A", ALU=alu_bits(n), FLAG="ALU_NZC"))
    if op == 0x39: return e(S(BUS="SHR", DEST="A", FLAG="SHIFT_NZC"))
    if op == 0x3B: return e(S(BUS="ROR", DEST="A", FLAG="SHIFT_NZC"))
    if op == 0x3C: return e(S(BUS="SWAP", DEST="A", FLAG="NZ"))
    # DL-010 register forms: A <- r (flags kept), then the A-form step. No new signals.
    if op == 0x3D: return e(S(BUS="REG", RD="OPLO", DEST="A"), S(BUS="SHR", DEST="A", FLAG="SHIFT_NZC"))
    if op == 0x3E: return e(S(BUS="REG", RD="OPLO", DEST="A"), S(BUS="ROR", DEST="A", FLAG="SHIFT_NZC"))
    if op == 0x3F: return e(S(BUS="REG", RD="OPLO", DEST="A"), S(BUS="SWAP", DEST="A", FLAG="NZ"))
    if op == 0x40: return e(S(BUS="REG", RD="OPLO", DEST="A", FLAG="NZ"))
    if op == 0x41: return e(S(BUS="A", DEST="REG", WR="OPLO"))
    if op == 0x42: return e(S(BUS="REG", RD="OPMID", DEST="REG", WR="OPLO"))
    if op == 0x43: return e(S(BUS="IMM", DEST="A", FLAG="NZ"))
    if op == 0x44: return e(S(BUS="F", DEST="A", FLAG="NZ"))   # DL-011 TFA
    if op == 0x45: return e(S(BUS="A", DEST="F"))              # DL-011 TAF (loads Z C N and I)
    # DL-012: flags byte to / from the I/O page. DL-016: no address-setup step (port select from IRL)
    if op == 0x46: return e(S(ADDR="IO", BUS="F", DEST="MEM_W"))
    if op == 0x47: return e(S(ADDR="IO", BUS="MEM", DEST="F"))
    # DL-014: TSTV [IO:k]: Z N from the byte, nothing written
    if op == 0x48: return e(S(ADDR="IO", BUS="MEM", FLAG="NZ"))
    # LD A,[p] / [p+]: DL-016 removes the DL-014 option (a) setup step: a pointer never reaches a port and the
    # RAM /OE gating no longer waits for an address-bus I/O-hole decode.
    if op == 0x50: return e(S(ADDR="PTR", BUS="MEM", DEST="A", FLAG="NZ"))
    if op == 0x51: return e(S(ADDR="PTR", BUS="MEM", DEST="A", FLAG="NZ", COUNT="PTR+"))
    if op == 0x52: return e(S(ADDR="PTR", BUS="A", DEST="MEM_W"))
    if op == 0x53: return e(S(ADDR="PTR", BUS="A", DEST="MEM_W", COUNT="PTR+"))
    if op == 0x54: return e(S(ADDR="IO", BUS="MEM", DEST="A", FLAG="NZ"))   # DL-016: no setup step
    if op == 0x55: return e(S(ADDR="IO", BUS="A", DEST="MEM_W"))            # DL-016: no setup step
    if op == 0x56: return e(S(COUNT="PTR+"))
    # DL-011: ST r,[p] / [p+]: ADDR (pointer counters) and RD (register-file read select) are separate fields
    if op == 0x58: return e(S(ADDR="PTR", BUS="REG", RD="OPMID", DEST="MEM_W"))
    if op == 0x59: return e(S(ADDR="PTR", BUS="REG", RD="OPMID", DEST="MEM_W", COUNT="PTR+"))
    if op == 0x60: return e(push("REG", RD="OPLO"))
    if op == 0x61: return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="REG", WR="OPLO"))
    if op == 0x62: return e(push("A"))
    if op == 0x63: return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="A", FLAG="NZ"))
    if op == 0x64: return e(push("F"))
    if op == 0x65: return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="F"))
    # DL-014: LD r,[p] / [p+]: r in the opcode (WR=OPC) like LD r,[IO:k]; pointer = operand b0.
    # DL-016: no address-setup step (same read path as POP r).
    if 0x78 <= op <= 0x7F: return e(S(ADDR="PTR", BUS="MEM", DEST="REG", WR="OPC"))
    if 0x80 <= op <= 0x87: return e(S(ADDR="PTR", BUS="MEM", DEST="REG", WR="OPC", COUNT="PTR+"))
    if 0x68 <= op <= 0x6F:   # DL-011 LD r,[IO:k]: r in the opcode like LDI r; DL-016: no setup step
        return e(S(ADDR="IO", BUS="MEM", DEST="REG", WR="OPC"))
    if op == 0x66: return e(push("REG", RD="PTRH"), push("REG", RD="PTRL"))
    if op == 0x67: return e(S(COUNT="SP+"), S(ADDR="SP", BUS="MEM", DEST="REG", WR="PTRL", COUNT="SP+"),
                            S(ADDR="SP", BUS="MEM", DEST="REG", WR="PTRH"))
    if op == 0xFE:  # BRK
        return e(push("PCH"), push("PCL"), push("F", PUSH_B=1),
                 S(BUS="VEC", DEST="PCL", PCHC="PAGE00", FLAG="DI"))
    if op == 0xFF: return HLT_SEQ
    return None


INT_ENTRY = add_write_hold([push("PCH"), push("PCL"), push("F"),
                            S(BUS="VEC", DEST="PCL", PCHC="PAGE00", FLAG="DI", SEQ="END")])


def encode(step):
    w, sh = 0, 0
    for name, width, vals in FIELDS:
        v = step.get(name, vals[0] if vals else 0)
        if vals:
            v = vals.index(v)
        assert 0 <= v < (1 << width), (name, v)
        w |= v << sh
        sh += width
    return w


# ------------------------------------------------------------ micro sim
class MicroCPU:
    def __init__(self):
        self.mem = bytearray(65536)
        self.R = [0] * 8
        self.A = self.Bl = self.IRH = self.IRL = 0
        self.pc, self.SP = d.VEC_RESET, d.DEFAULT_SP
        self.Z = self.C = self.N = self.I = 0
        self.halted = self.waiting = False
        self.cycles = 0
        self.irq_sources = 0
        self.irq_sync = False
        self.nmi_req = False
        self.port_read = lambda k: 0
        self.port_write = lambda k, v: None

    # R2-S2: IRQ sources are a bitmask (bit n = source n, bit 0 = VBLANK).
    # The CPU sees the wired-OR level. A write of v to IRQ_ACK clears the sources set in v.
    @property
    def irq_line(self):
        return bool(self.irq_sources)

    @irq_line.setter
    def irq_line(self, level):
        self.irq_sources = (self.irq_sources | 1) if level else 0

    def F(self):
        return self.Z | self.C << 1 | self.N << 2 | self.I << 3

    def ptr_idx(self, hi):
        return 4 + 2 * (self.IRL & 1) + hi

    def rd(self, sel):
        return {"OPLO": self.IRL & 7, "OPMID": (self.IRL >> 3) & 7,
                "PTRL": self.ptr_idx(0), "PTRH": self.ptr_idx(1)}[sel]

    def wr(self, sel):
        return {"OPLO": self.IRL & 7, "OPC": self.IRH & 7,
                "PTRL": self.ptr_idx(0), "PTRH": self.ptr_idx(1)}[sel]

    def mread(self, a, io):
        # DL-016: ports are selected from IRL in a step with ADDR=IO (k < 0x20); every other access,
        # 0xFF00-0xFF1F included, is memory.
        if io and a - 0xFF00 < d.IO_PORT_COUNT:
            return self.port_read(a - 0xFF00) & 0xFF
        return self.mem[a]

    def mwrite(self, a, v, io):
        # DL-015 / DL-016: only a step with ADDR=IO and k < 0x20 strobes a port (RAM /WE is off then);
        # a store through any other address source writes RAM, 0xFF00-0xFF1F included.
        if io and a - 0xFF00 < d.IO_PORT_COUNT:
            if a - 0xFF00 == d.IRQ_ACK_PORT:
                self.irq_sources &= ~v & 0xFF
            self.port_write(a - 0xFF00, v)
        elif a > d.ROM_TOP:   # the program ROM ignores stores (flash /WE tied high, RAM /WE gated by A15)
            self.mem[a] = v

    def alu_ctl(self, st):
        if st.get("ALU_OP"):
            o = self.IRL
            return o >> 6, (o >> 5) & 1, (o >> 4) & 1, (o >> 3) & 1
        b = st.get("ALU", 0)
        return b >> 2, (b >> 1) & 1, b & 1, 0

    def alu(self, st):
        ss, inv, cuse, nw = self.alu_ctl(st)
        a, b = self.A, self.Bl          # B already inverted when latched
        if ss == 0:
            full = a + b + (self.C if cuse else inv)
            return full & 0xFF, full >> 8, nw
        r = a & b if ss == 1 else (a | b if ss == 2 else a ^ b)
        return r, 0, nw

    def do_step(self, st, vector=None):
        p = self.R[5] << 8 | self.R[4] if (self.IRL & 1) == 0 else self.R[7] << 8 | self.R[6]
        addr = {"PC": self.pc, "PTR": p, "SP": self.SP,
                "IO": 0xFF00 | self.IRL}[st.get("ADDR", "PC")]
        src = st.get("BUS", "NONE")
        alu_c = alu_nw = None
        if src == "NONE": bus = None
        elif src == "MEM": bus = self.mread(addr, st.get("ADDR", "PC") == "IO")
        elif src == "REG": bus = self.R[self.rd(st.get("RD", "OPLO"))]
        elif src == "A": bus = self.A
        elif src == "ALU": bus, alu_c, alu_nw = self.alu(st)
        elif src == "IMM": bus = self.IRL
        elif src == "PCL": bus = self.pc & 0xFF
        elif src == "PCH": bus = self.pc >> 8
        elif src == "F": bus = self.F() | (0x10 if st.get("PUSH_B") else 0)
        elif src == "SHR": bus = self.A >> 1
        elif src == "ROR": bus = (self.A >> 1) | (self.C << 7)
        elif src == "SWAP": bus = ((self.A << 4) | (self.A >> 4)) & 0xFF
        elif src == "VEC": bus = vector if vector is not None else d.VEC_IRQ
        dst = st.get("DEST", "NONE")
        if dst != "NONE" and bus is None:
            raise AssertionError(f"DEST {dst} with floating bus")
        # flags (computed from the bus value; Z via result latch, R2-B2)
        fl = st.get("FLAG", "NONE")
        a0 = self.A & 1
        if fl == "EI": self.I = 1
        elif fl == "DI": self.I = 0
        elif fl == "CLC": self.C = 0
        elif fl == "SEC": self.C = 1
        elif fl in ("ALU_NZC", "SHIFT_NZC", "NZ"):
            self.Z, self.N = int(bus == 0), bus >> 7
            if fl == "ALU_NZC": self.C = alu_c
            if fl == "SHIFT_NZC": self.C = a0
        # bus destination
        if dst == "IR_H": self.IRH = bus
        elif dst == "IR_L": self.IRL = bus
        elif dst == "A":
            if not (src == "ALU" and alu_nw):     # operand w bit gates the A load
                self.A = bus
        elif dst == "REG": self.R[self.wr(st.get("WR", "OPLO"))] = bus
        elif dst == "B":
            _, inv, _, _ = self.alu_ctl(st)
            self.Bl = bus ^ (0xFF if inv else 0)
        elif dst == "PCL":
            take = True
            if st.get("COND"):
                c = self.IRH & 7
                take = [True, self.Z, not self.Z, self.C, not self.C, self.N, not self.N][c]
            if take: self.pc = (self.pc & 0xFF00) | bus
        elif dst == "PCH": self.pc = (bus << 8) | (self.pc & 0xFF)
        elif dst == "F":
            self.Z, self.C, self.N, self.I = bus & 1, (bus >> 1) & 1, (bus >> 2) & 1, (bus >> 3) & 1
        elif dst == "SPL": self.SP = (self.SP & 0xFF00) | bus
        elif dst == "SPH": self.SP = (bus << 8) | (self.SP & 0xFF)
        elif dst == "MEM_W": self.mwrite(addr, bus, st.get("ADDR", "PC") == "IO")
        pc_page = st.get("PCHC", "NONE")
        if pc_page != "NONE":
            self.pc = ({"PAGE00": 0x00, "PAGECALL": d.DEFAULT_CALL_PAGE}[pc_page] << 8) | (self.pc & 0xFF)
        cnt = st.get("COUNT", "NONE")
        if cnt == "PC+": self.pc = (self.pc + 1) & 0xFFFF
        elif cnt == "PTR+":
            v = (p + 1) & 0xFFFF
            i = 4 + 2 * (self.IRL & 1)
            self.R[i], self.R[i + 1] = v & 0xFF, v >> 8
        elif cnt == "SP+": self.SP = (self.SP + 1) & 0xFFFF
        elif cnt == "SP-": self.SP = (self.SP - 1) & 0xFFFF
        self.cycles += 1
        if st.get("S1"):
            return self.step1_decode(bus, st.get("SEQ", "NONE"))
        return st.get("SEQ", "NONE")

    def step1_decode(self, bus, seq):
        """DL-017 step-1 decode: S1 AND IR_H group (74HC138 on IR_H b7-b3). IR_H holds the new
        opcode (loaded at the end of step 0); the bus carries the operand byte (IR_L loads it too)."""
        op = self.IRH
        if op in S1_ALU_IMM:
            # B latch clock = DEST=B OR IMM1; 86 invert = microcode inv XOR the 153 lookup of IR_H b2-b0
            self.Bl = bus ^ (0xFF if (op & 7) in S1_INV else 0)
        elif op in S1_BRANCH:
            # PCL /LOAD (operand) overrides the PC+ count of this step; PCH has already taken the PCL carry,
            # so the target page is the page of the next instruction, as before. 151 select = IR_H b2-b0.
            take = [True, self.Z, not self.Z, self.C, not self.C, self.N, not self.N][op & 7]
            if take:
                self.pc = (self.pc & 0xFF00) | bus
            return "END"            # END_EFF = SEQ=END OR BR1: next step 0, interrupt boundary sampled
        return seq

    def run_seq(self, seq, vector=None):
        for st in seq:
            r = self.do_step(st, vector)
            if r == "HALT": self.halted = True
            if r == "WAIT": self.waiting = True
            if r in ("END", "HALT", "WAIT"):
                return
        raise AssertionError("sequence without END")

    def instruction(self):
        """One instruction boundary, same sampling rules as isaac_newtoast.CPU.step."""
        irq_s = self.irq_sync
        self.irq_sync = self.irq_line
        if self.halted:
            if not self.nmi_req:
                return
            self.halted = False
        if self.waiting:
            if self.nmi_req or irq_s:
                self.waiting = False
            else:
                self.cycles += 1
                return
        if self.nmi_req:
            self.nmi_req = False
            self.run_seq(INT_ENTRY, d.VEC_NMI)
            return
        if irq_s and self.I:
            self.run_seq(INT_ENTRY, d.VEC_IRQ)
            return
        self.do_step(FETCH[0])            # opcode comes from the bus, like the hardware
        seq = program(self.IRH) or HLT_SEQ
        self.run_seq(seq[1:])


# ------------------------------------------------------------ checks
def state(c):
    return (c.A, tuple(c.R), c.pc, c.SP, c.Z, c.C, c.N, c.I, c.halted)


def lockstep(mem, n, setup=None, irq_at=None, nmi_at=None):
    e, m = d.CPU(), MicroCPU()
    for c in (e, m):
        c.mem[:] = mem
        c.port_read = lambda k: (k * 37 + 11) & 0xFF
        if setup: setup(c)
    e.sp_init = True
    for i in range(n):
        if irq_at is not None and i == irq_at: e.irq_line = m.irq_line = True
        if nmi_at is not None and i == nmi_at: e.nmi_req = m.nmi_req = True
        pc = e.pc
        e.step(); m.instruction()
        if state(e) != state(m) or e.cycles != m.cycles:
            return f"diverged at instruction {i} pc={pc:04X} op={mem[pc]:02X}{mem[(pc + 1) & 0xFFFF]:02X}: emu={state(e)} cyc={e.cycles} micro={state(m)} cyc={m.cycles}"
        if e.halted:
            break
    if e.mem != m.mem:
        diff = next(a for a in range(65536) if e.mem[a] != m.mem[a])
        return f"memory differs at {diff:04X}"
    return None



# ------------------------------------------------------------ pipeline model (R3-B2)
def decode_word(w):
    st, sh = {}, 0
    for name, width, vals in FIELDS:
        v = (w >> sh) & ((1 << width) - 1)
        sh += width
        if vals:
            v = vals[v]
            if v != vals[0]:
                st[name] = v
        elif v:
            st[name] = v
    return st


class PipeCPU(MicroCPU):
    """Runs from the ROM images through a pipeline register.

    During step k the pipeline register holds word k; the ROM is addressed with
    the NEXT step: {irq_row, IR_H as it was at the start of step k, next_step}.
    next_step = 0 if word k has SEQ=END, else k+1. HALT/WAIT freeze counter and
    register. Reset loads FETCH0 (pipeline /OE held off during reset)."""

    def __init__(self, words):
        super().__init__()
        self.words = words
        self.pipe = decode_word(words[0])   # reset: irq 0, opcode 0, step 0 = FETCH0
        self.step_no = 0
        self.irq_row = 0
        self.vec = d.VEC_IRQ

    def boundary(self):
        irq_s = self.irq_sync
        self.irq_sync = self.irq_line
        if self.nmi_req:
            self.nmi_req = False
            self.irq_row, self.vec = 1, d.VEC_NMI
        elif irq_s and self.I:
            self.irq_row, self.vec = 1, d.VEC_IRQ
        else:
            self.irq_row = 0

    def clock(self):
        if self.halted:
            if not self.nmi_req:
                return False
            self.halted = False
            self.boundary()
            self.step_no = 0
            self.pipe = decode_word(self.words[self.irq_row << 12 | self.IRH << 4])
            return True
        if self.waiting:
            # same sampling as MicroCPU.instruction(): one idle step per check
            irq_s = self.irq_sync
            self.irq_sync = self.irq_line
            if not (self.nmi_req or irq_s):
                self.cycles += 1
                return True
            self.waiting = False
            if self.nmi_req:
                self.nmi_req = False
                self.irq_row, self.vec = 1, d.VEC_NMI
            elif irq_s and self.I:
                self.irq_row, self.vec = 1, d.VEC_IRQ
            else:
                self.irq_row = 0
            self.step_no = 0
            self.pipe = decode_word(self.words[self.irq_row << 12 | self.IRH << 4])
            return True
        ir_before = self.IRH
        seq = self.do_step(self.pipe, self.vec if self.irq_row else None)
        if seq == "HALT":
            self.halted = True
            return True
        if seq == "WAIT":
            self.waiting = True     # counter and pipeline register frozen
            return True
        if seq == "END":
            self.boundary()
            nxt = 0
        else:
            nxt = self.step_no + 1
            if nxt > 15:
                raise AssertionError("step counter overflow")
        self.step_no = nxt
        self.pipe = decode_word(self.words[self.irq_row << 12 | ir_before << 4 | nxt])
        return True


def load_words(out):
    roms = [(out / f"microcode_rom{c}.bin").read_bytes() for c in range(ROM_CHIPS)]
    return [sum(roms[c][a] << (8 * c) for c in range(ROM_CHIPS)) for a in range(1 << 13)]


def pipeline_check(words, rng, problems):
    def compare(mem, n_instr, setup=None, nmi_at=None):
        m, p = MicroCPU(), PipeCPU(words)
        for c in (m, p):
            c.mem[:] = mem
            c.port_read = lambda k: (k * 37 + 11) & 0xFF
            if setup: setup(c)
        for i in range(n_instr):
            if nmi_at is not None and i == nmi_at:
                m.nmi_req = True
            m.instruction()
            if m.halted and not m.nmi_req:
                break
        target = m.cycles
        guard = 0
        while p.cycles < target and guard < target * 2 + 100:
            guard += 1
            if not p.clock():
                break
        if state(m) != state(p) or m.cycles != p.cycles or m.mem != p.mem:
            return f"pipeline diverged: micro={state(m)} cyc={m.cycles} pipe={state(p)} cyc={p.cycles}"
        return None

    ops = sorted({op for op in range(256) if program(op) is not None} - {0x07, 0xFF})
    n = 0
    for trial in range(150):
        mem = bytearray(65536)
        for a in range(0, 0x200, 2):
            o = rng.choice(ops)
            mem[a], mem[a + 1] = o, rng.randrange(256) & (0xFE if 0x10 <= o <= 0x16 else 0xFF)

        def setup(c):
            c.R[5], c.R[7] = 0x80, 0x90
        err = compare(mem, 2000, setup)
        n += 1
        if err:
            problems.append(f"pipeline random program {trial}: {err}")
            break
    for path in ("tests/sample_loop.asm", "tests/bench/alu_stress.asm"):
        mem, _, _ = d.assemble((ROOT / path).read_text(encoding="utf-8"))
        img = bytearray(65536)
        for k, v in mem.items(): img[k] = v
        err = compare(img, 400000)
        if err: problems.append(f"pipeline {path}: {err}")
    # unused opcode and HLT from the ROM: must halt
    img = bytearray(65536); img[0] = 0x98
    err = compare(img, 5)
    if err: problems.append(f"pipeline unused opcode: {err}")
    print(f"pipeline lockstep (from ROM images): {n} random programs + 2 samples + unused-opcode halt")


def main():
    problems = []
    print(f"control word: {WIDTH} bits, budget {ROM_CHIPS * 8} ({ROM_CHIPS} ROM chips)")
    if WIDTH > ROM_CHIPS * 8:
        problems.append(f"control word {WIDTH} > {ROM_CHIPS * 8} bits")

    # step counts vs ISA steps=
    for op in range(256):
        seq = program(op)
        if seq is None:
            continue
        n = len(seq)
        isa = d.steps_for_word(op << 8)
        if op == 0x20:
            isa = d.steps_for_word(0x2000)
        if n != isa:
            problems.append(f"opcode {op:02X}: microcode {n} steps, ISA steps={isa}")
        if n > 16:
            problems.append(f"opcode {op:02X}: {n} steps > 16 (4-bit step counter)")
    # ISTART = DEST==IR_H: must be true in step 0 and nowhere else
    for op in range(256):
        seq = program(op) or HLT_SEQ
        if seq[0].get("DEST") != "IR_H" or any(st.get("DEST") == "IR_H" for st in seq[1:]):
            problems.append(f"opcode {op:02X}: DEST=IR_H not exclusive to step 0 (ISTART)")
    if any(st.get("DEST") == "IR_H" for st in INT_ENTRY):
        problems.append("interrupt entry uses DEST=IR_H (would fire ISTART)")
    # Pipeline rule: steps 0 and 1 are prefetched with the OLD opcode, so they must be the same word in every row.
    # DL-017: S1 is set in step 1 only; the step-1 decode (IR_H groups) must never see S1 anywhere else.
    for op in range(256):
        seq = program(op) or HLT_SEQ
        if [encode(st) for st in seq[:2]] != [encode(st) for st in FETCH]:
            problems.append(f"opcode {op:02X}: steps 0-1 differ from FETCH (prefetched with the old opcode)")
        if any(st.get("S1") for st in seq[2:]):
            problems.append(f"opcode {op:02X}: S1 outside step 1")
        if (op in S1_BRANCH) != (len(seq) == 2):
            problems.append(f"opcode {op:02X}: only the step-1 decode branches may end at step 1")
    if any(st.get("S1") for st in INT_ENTRY):
        problems.append("interrupt entry sets S1 (step-1 decode would act on a stale IR_H)")
    if len(INT_ENTRY) != d.INT_ENTRY_STEPS:
        problems.append(f"interrupt entry: microcode {len(INT_ENTRY)}, emulator INT_ENTRY_STEPS={d.INT_ENTRY_STEPS}")
    used = [op for op in range(256) if program(op) is not None]
    isa_ops = set()
    for i in d.INSTRS:
        mh, mt = (i.mask >> 8) & 0xFF, (i.match >> 8) & 0xFF
        isa_ops |= {v for v in range(256) if v & mh == mt}
    missing = sorted(isa_ops - set(used))
    extra = sorted(set(used) - isa_ops)
    if missing: problems.append("ISA opcodes without microcode: " + " ".join(f"{x:02X}" for x in missing))
    if extra: problems.append("microcode for non-ISA opcodes: " + " ".join(f"{x:02X}" for x in extra))
    print(f"microcoded opcodes: {len(used)}; ISA opcodes: {len(isa_ops)}")

    # lockstep: every opcode with random operands and register state
    rng = random.Random(7)
    n_runs = 0
    for op in sorted(isa_ops) + [0x98, 0x24]:
        for k in range(60):
            mem = bytearray(65536)
            mem[0x0200] = op
            mem[0x0201] = rng.randrange(256)
            if 0x10 <= op <= 0x16: mem[0x0201] &= 0xFE
            for a in range(0x0202, 0x0300, 2):
                mem[a], mem[a + 1] = 0xFF, 0x00
            for a in range(0x8000, 0x8100): mem[a] = rng.randrange(256)
            regs = [rng.randrange(256) for _ in range(8)]
            regs[5], regs[7] = 0x80, 0x80        # pointers into RAM
            flags = rng.randrange(16)
            a = rng.randrange(256)

            def setup(c, regs=regs, flags=flags, a=a):
                c.R = list(regs); c.A = a; c.pc = 0x0200
                c.Z, c.C, c.N, c.I = flags & 1, flags >> 1 & 1, flags >> 2 & 1, flags >> 3 & 1
            err = lockstep(mem, 4, setup)
            n_runs += 1
            if err and op not in (0x07,):
                problems.append(f"op {op:02X}: {err}")
                break
    print(f"lockstep single-opcode runs: {n_runs}")

    # lockstep: random programs, with IRQ and NMI
    for trial in range(200):
        mem = bytearray(65536)
        ops = [o for o in sorted(isa_ops) if o not in (0x07, 0xFF)]
        for a in range(0, 0x200, 2):
            o = rng.choice(ops)
            mem[a], mem[a + 1] = o, rng.randrange(256) & (0xFE if 0x10 <= o <= 0x16 else 0xFF)
        mem[0x0008], mem[0x0009] = 0x43, 0x01      # IRQ handler: LDI A,#1
        mem[0x000A], mem[0x000B] = 0x55, 0x0F      # ST [IO:0x0F] (ack source 0)
        mem[0x000C], mem[0x000D] = 0x06, 0x00      # RTI

        def setup(c):
            c.R[5], c.R[7] = 0x80, 0x90
        err = lockstep(mem, 3000, setup, irq_at=rng.randrange(50, 500), nmi_at=rng.randrange(500, 900))
        if err:
            problems.append(f"random program {trial}: {err}")
            if sum(p.startswith("random") for p in problems) >= 5:
                break
    print("lockstep random programs: 200 (IRQ + NMI injected)")

    # example programs
    for path, setup in [("tests/sample_loop.asm", None),
                        ("tests/bench/alu_stress.asm", lambda c: (c.R.__setitem__(4, 0xFF), c.R.__setitem__(5, 0xFE)))]:
        mem, _, _ = d.assemble((ROOT / path).read_text(encoding="utf-8"))
        img = bytearray(65536)
        for k, v in mem.items(): img[k] = v
        err = lockstep(img, 100000, setup)
        print(f"lockstep {path}: {'OK' if not err else err}")
        if err: problems.append(f"{path}: {err}")

    # outputs
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    names = [f for f, _, _ in FIELDS]
    with open(out / "microcode_table.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["opcode", "mnemonic", "step"] + names + ["word_hex"])
        for op in range(256):
            seq = program(op)
            label = d.decode(op, 0)[0] if seq else "UNUSED->HLT"
            for i, st in enumerate(seq or HLT_SEQ):
                w.writerow([f"{op:02X}", label, i] + [st.get(n, "") for n in names] + [f"{encode(st):08X}"])
        for i, st in enumerate(INT_ENTRY):
            w.writerow(["INT", "ENTRY", i] + [st.get(n, "") for n in names] + [f"{encode(st):08X}"])
    with open(out / "flags_table.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["opcode", "mnemonic", "Z", "N", "C", "I", "note"])
        for op in sorted(isa_ops):
            fl = [st.get("FLAG", "NONE") for st in program(op)]
            dst = [st.get("DEST", "NONE") for st in program(op)]
            z = n = "-"; c = "-"; i = "-"
            if "ALU_NZC" in fl: z = n = c = "*"
            if "SHIFT_NZC" in fl: z = n = "*"; c = "A0"
            if "NZ" in fl: z = n = "*"
            if "CLC" in fl: c = "0"
            if "SEC" in fl: c = "1"
            if "EI" in fl: i = "1"
            if "DI" in fl: i = "0"
            if "F" in dst: z = n = c = i = "bus"
            note = ""
            if op in (0x38, 0x3A): c, note = "A7", "C = old A7 (adder carry of A+A)"
            if op == 0x44: note = "A <- F; Z = (F == 0), N = 0"
            if op == 0x45: note = "loads Z C N and I from A b0-b3"
            if op == 0x46: note = "[IO:k] <- F (b4-b7 = 0); flags unchanged"
            if op == 0x47: note = "loads Z C N and I from the byte read (like POPF)"
            if op == 0x48: note = "Z N from the byte read; C, I and A unchanged (DL-014)"
            if op in (0x3D, 0x3E): c, note = "r0", "C = old r0 (A <- r in step 2)"
            if op == 0xFE: note = "pushes F with B (bit 4) = 1"
            if op == 0x06: note = "I restored from stacked F"
            w.writerow([f"{op:02X}", d.decode(op, 0)[0], z, n, c, i, note])
    # ROM image: address = irq(1) | opcode(8) | step(4)  -> 13 of 17 bits
    rom = [bytearray(1 << 17) for _ in range(ROM_CHIPS)]
    for irq in (0, 1):
        for op in range(256):
            seq = INT_ENTRY if irq else (program(op) or HLT_SEQ)
            for s in range(16):
                word = encode(seq[s]) if s < len(seq) else encode(S(SEQ="HALT"))
                addr = irq << 12 | op << 4 | s
                for c in range(ROM_CHIPS):
                    rom[c][addr] = (word >> (8 * c)) & 0xFF
    for c in range(ROM_CHIPS):
        (out / f"microcode_rom{c}.bin").write_bytes(bytes(rom[c]))
    print(f"wrote build/microcode_table.csv, flags_table.csv, microcode_rom0..{ROM_CHIPS - 1}.bin")
    pipeline_check(load_words(out), rng, problems)

    print(f"\nPROBLEMS: {len(problems)}")
    for p in problems[:30]:
        print("  - " + p)
    return min(len(problems), 100)


if __name__ == "__main__":
    sys.exit(main())
