"""Spec probes: small programs whose expected results are derived by hand from
the text of isaac_newtoast.isa (not from the emulator code). Any mismatch is
either an emulator bug or an ambiguity in the spec.
Usage: python3 tests/spec_probe.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isaac_newtoast as d  # noqa: E402

R = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "XL": 4, "XH": 5, "YL": 6, "YH": 7}
fails = []
count = 0


def run(src, max_steps=10000, setup=None):
    mem, lab, _ = d.assemble(src)
    c = d.CPU()
    c.load(mem)
    writes = []
    c.port_write = lambda k, v: writes.append((k, v))
    c.port_read = lambda k: 0
    if setup:
        setup(c)
    n = 0
    while not c.halted and n < max_steps:
        c.step()
        n += 1
    return c, lab, writes


def check(name, src, expect, setup=None):
    """expect: dict of 'A', 'R0'.., 'SP', 'Z','C','N','I', 'PC', ('M', addr), 'W' (port writes list)."""
    global count
    count += 1
    try:
        c, lab, w = run(src, setup=setup)
    except Exception as e:  # noqa: BLE001
        fails.append(f"{name}: crash {type(e).__name__}: {e}")
        return
    got = {}
    for k, v in expect.items():
        if k == "A":
            g = c.A
        elif k in R:
            g = c.R[R[k]]
        elif k in ("Z", "C", "N", "I"):
            g = getattr(c, k)
        elif k == "SP":
            g = c.SP
        elif k == "PC":
            g = c.pc
        elif k == "W":
            g = w
        elif isinstance(k, tuple):
            g = c.mem[k[1]]
        else:
            raise KeyError(k)
        if g != v:
            got[k] = (g, v)
    if got:
        fails.append(f"{name}: " + ", ".join(f"{k}: got {g!r} want {v!r}" for k, (g, v) in got.items()))


H = "        ORG 0\n        LDP X,#0xFEFF\n        MOV SP,X\n"

# --- flags (freeze note 4)
check("SUB borrow: C = no borrow", H + "LDI A,#5\nSUB A,#6\nHLT", {"A": 0xFF, "C": 0, "N": 1, "Z": 0})
check("SUB no borrow", H + "LDI A,#6\nSUB A,#6\nHLT", {"A": 0, "C": 1, "Z": 1, "N": 0})
check("CMP keeps A", H + "LDI A,#3\nCMP A,#9\nHLT", {"A": 3, "C": 0, "N": 1})
check("SBC uses C as no-borrow", H + "LDI A,#10\nCLC\nSBC A,#3\nHLT", {"A": 6, "C": 1})
check("SBC with C=1", H + "LDI A,#10\nSEC\nSBC A,#3\nHLT", {"A": 7, "C": 1})
check("ADC carry chain", H + "LDI A,#0xFF\nADD A,#1\nLDI A,#0\nADC A,#0\nHLT", {"A": 1, "C": 0, "Z": 0})
check("LDI A sets Z (F1)", H + "LDI A,#0\nHLT", {"Z": 1, "N": 0})
check("LDI r leaves flags", H + "LDI A,#0x80\nLDI R0,#0\nHLT", {"Z": 0, "N": 1})
check("TRA sets Z N, C kept", H + "SEC\nLDI R1,#0x80\nTRA R1\nHLT", {"A": 0x80, "N": 1, "Z": 0, "C": 1})
check("TAR leaves flags", H + "LDI A,#0\nLDI A,#0\nLDI R0,#5\nLDI A,#1\nTAR R2\nHLT", {"R2": 1, "Z": 0})
check("logic op clears C", H + "SEC\nLDI A,#0xF0\nAND A,#0x0F\nHLT", {"A": 0, "Z": 1, "C": 0})
check("TST #imm keeps A, clears C", H + "SEC\nLDI A,#0x81\nTST #0x80\nHLT", {"A": 0x81, "N": 1, "Z": 0, "C": 0})
check("TST A,r", H + "SEC\nLDI R0,#0x0F\nLDI A,#0xF0\nTST A,R0\nHLT", {"A": 0xF0, "Z": 1, "C": 0})
check("BIC", H + "LDI R0,#0x0F\nLDI A,#0xFF\nBIC A,R0\nHLT", {"A": 0xF0})
check("SHL C = A7", H + "LDI A,#0x81\nSHL\nHLT", {"A": 0x02, "C": 1})
check("SHR C = A0 logical", H + "LDI A,#0x81\nSHR\nHLT", {"A": 0x40, "C": 1, "N": 0})
check("ROL through carry", H + "SEC\nLDI A,#0x00\nROL\nHLT", {"A": 0x01, "C": 0})
check("ROR through carry", H + "SEC\nLDI A,#0x01\nROR\nHLT", {"A": 0x80, "C": 1, "N": 1})
check("SWAP", H + "LDI A,#0x1E\nSWAP\nHLT", {"A": 0xE1, "N": 1})
check("ALU_RR SUB d-s", H + "LDI R0,#3\nLDI R1,#5\nSUB R0,R1\nHLT", {"A": 0xFE, "C": 0})
check("ALU_RR CMP: A <- d, flags d-s", H + "LDI R2,#7\nLDI R3,#7\nLDI A,#0x55\nCMP R2,R3\nHLT", {"A": 7, "Z": 1, "C": 1})
check("MOV r,r leaves flags", H + "LDI A,#0\nLDI R0,#0x80\nMOV R1,R0\nHLT", {"R1": 0x80, "Z": 1, "N": 0})
check("INC p leaves flags", H + "LDI A,#0\nLDP Y,#0x80FF\nINC Y\nHLT", {"YL": 0x00, "YH": 0x81, "Z": 1})

# --- pointers (notes 9, 11)
check("INC p carries into high byte", H + "LDP X,#0x81FF\nINC X\nHLT", {"XL": 0, "XH": 0x82})
check("[X+] carries", H + "LDP X,#0x81FF\nLDI A,#0x42\nST [X+]\nHLT", {"XL": 0, "XH": 0x82, ("M", 0x81FF): 0x42})
check("INC p at 0xFFFF wraps to 0", H + "LDP Y,#0xFFFF\nINC Y\nHLT", {"YL": 0, "YH": 0})
check("LD [Y+] sets Z/N", H + "LDP Y,#0x8200\nLD [Y+]\nHLT", {"Z": 1, "YL": 1})

# --- I/O page
check("fast page k>=0x20 is RAM", H + "LDI A,#0x99\nST [IO:0x30]\nLDI A,#0\nLD [IO:0x30]\nHLT", {"A": 0x99, ("M", 0xFF30): 0x99})
check("port k<0x20 goes to device", H + "LDI A,#0x12\nST [IO:0x02]\nHLT", {"W": [(2, 0x12)]})

# --- branches (note: page of the next instruction)
check("branch at last word of a page targets next page",
      "        ORG 0\n        JMPF go\n        ORG 0x01FE\ngo:     BRA tgt\n        ORG 0x0210\ntgt:    LDI A,#0x5A\n        HLT", {"A": 0x5A})
check("BEQ not taken falls through", H + "LDI A,#1\nBEQ skp\nLDI R0,#9\nskp: HLT", {"R0": 9})
check("BPL/BMI", H + "LDI A,#0x80\nBPL skp\nLDI R0,#1\nskp: HLT", {"R0": 1})

# --- stack, calls (Q9: SP = next free, grows down)
check("PUSH A: SP-1, byte at old SP", H + "LDI A,#0x77\nPUSH A\nHLT", {"SP": 0xFEFE, ("M", 0xFEFF): 0x77})
check("POP A sets Z (F1)", H + "LDI A,#0\nPUSH A\nLDI A,#5\nPOP A\nHLT", {"A": 0, "Z": 1, "SP": 0xFEFF})
check("POP r leaves flags", H + "LDI A,#0\nPUSH A\nLDI A,#5\nPOP R0\nHLT", {"R0": 0, "Z": 0})
check("PUSH p high then low; POP p restores",
      H + "LDP Y,#0x1234\nPUSH Y\nLDP Y,#0\nPOP Y\nHLT", {"YL": 0x34, "YH": 0x12, ("M", 0xFEFF): 0x12, ("M", 0xFEFE): 0x34, "SP": 0xFEFF})
check("CALL/RET round trip",
      H + "LDP X,#sub\nCALL X\nLDI R1,#2\nHLT\nsub: LDI R0,#1\nRET", {"R0": 1, "R1": 2, "SP": 0xFEFF})
check("CALL pushes return address high then low",
      H + "LDP X,#sub\nCALL X\nret_here: HLT\nsub: HLT", {("M", 0xFEFF): 0x00, ("M", 0xFEFE): 0x0C, "SP": 0xFEFD})
check("CALLP enters call page 0x80",
      H + "        CALLP 0x8010\n        HLT\n        ORG 0x8010\n        LDI R3,#0x33\n        RET", {"R3": 0x33, "SP": 0xFEFF})
check("PUSHF layout Z b0 C b1 N b2 I b3, b4-7 = 0",
      H + "SEC\nLDI A,#0x80\nEI\nPUSHF\nHLT", {("M", 0xFEFF): 0b1110})
check("POPF restores flags", H + "LDI A,#0x0F\nPUSH A\nPOPF\nHLT", {"Z": 1, "C": 1, "N": 1, "I": 1})
check("BRK pushes F with b4, k readable at ret-1",
      "        ORG 0\n        JMPF main\n        ORG 8\n        HLT\n        ORG 0x40\nmain:   LDP X,#0xFEFF\n        MOV SP,X\n        BRK #0x5C\n        HLT",
      {("M", 0xFEFD) : None} if False else {"SP": 0xFEFC, "I": 0})
# DL-012, expectations from the .isa text: ALU A,[IO:k] (0x70-0x77) function order as 0x28-0x2F, flags as ALU A,#imm;
# ST F,[IO:k] stores the flag byte (Z b0 C b1 N b2 I b3, b4-7 = 0), flags unchanged; LD F,[IO:k] loads Z C N I.
check("ADD A,[IO:k] fast RAM", H + "LDI A,#0x20\nST [IO:0x40]\nLDI A,#0xF0\nADD A,[IO:0x40]\nHLT", {"A": 0x10, "C": 1, "Z": 0, "N": 0})
check("CMP A,[IO:k] keeps A", H + "LDI A,#0x33\nST [IO:0x41]\nCMP A,[IO:0x41]\nHLT", {"A": 0x33, "Z": 1, "C": 1})
check("AND A,[IO:k] clears C", H + "LDI A,#0x0F\nST [IO:0x42]\nSEC\nLDI A,#0xFF\nAND A,[IO:0x42]\nHLT", {"A": 0x0F, "C": 0})
check("ADC A,[IO:k] port read", H + "SEC\nLDI A,#1\nSEC\nADC A,[IO:0x07]\nHLT", {"A": 0x0A}, setup=lambda c: setattr(c, "port_read", lambda k: 8 if k == 7 else 0))
check("ST F,[IO:k] byte layout, flags kept", H + "SEC\nLDI A,#0x80\nEI\nST F,[IO:0x50]\nHLT", {("M", 0xFF50): 0b1110, "C": 1, "N": 1, "I": 1})
check("LD F,[IO:k] loads Z C N I", H + "LDI A,#0x0F\nST [IO:0x51]\nLDI A,#1\nLD F,[IO:0x51]\nHLT", {"Z": 1, "C": 1, "N": 1, "I": 1, "A": 1})
check("unused opcode halts", H + "DB 0x78,0x00\nLDI R0,#1\nHLT", {"R0": 0})


def brk_detail():
    c, lab, _ = run("        ORG 0\n        JMPF main\n        ORG 8\n        HLT\n        ORG 0x40\nmain:   LDP X,#0xFEFF\n"
                    "        MOV SP,X\n        SEC\n        BRK #0x5C\n        HLT")
    ret = c.mem[0xFEFF] << 8 | c.mem[0xFEFE]
    f = c.mem[0xFEFD]
    k = c.mem[ret - 1]
    errs = []
    if f & 0x10 == 0:
        errs.append(f"stacked F {f:02X} lacks b4")
    if k != 0x5C:
        errs.append(f"byte at return-1 = {k:02X}, want 5C (return {ret:04X})")
    return errs


global_errs = brk_detail()
count += 1
fails += [f"BRK detail: {e}" for e in global_errs]

print(f"spec probes: {count}, failing {len(fails)}")
for f in fails:
    print("  -", f)
sys.exit(len(fails))
