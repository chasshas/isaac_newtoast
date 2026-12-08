import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import isaac_newtoast as cpu  # noqa: E402


def test_isa_parse_counts():
    assert len(cpu.INSTRS) == 114, len(cpu.INSTRS)   # +3 SHR/ROR/SWAP r (DL-010); +25 DL-011; +10 DL-012; +3 DL-014
    names = {i.name for i in cpu.INSTRS}
    assert len(names) == 51, len(names)   # DL-011: +TFA, TAF; DL-012: +STF, LDF (ST F / LD F); DL-014: +TSTV


def test_no_overlaps():
    ins = cpu.INSTRS
    for i in range(len(ins)):
        for j in range(i + 1, len(ins)):
            a, b = ins[i], ins[j]
            common = a.mask & b.mask
            assert (a.match & common) != (b.match & common), (a, b)


def test_add_immediate():
    c, _, _ = cpu.run_source("""
        LDI A,#7
        ADD A,#1
        HLT
    """)
    assert c.A == 8 and c.halted


def test_loop_and_branch():
    c, labels, _ = cpu.run_source("""
        LDI R0,#3
    loop:
        TRA R0
        SUB A,#1
        TAR R0
        BNE loop
        HLT
    """)
    assert c.R[0] == 0 and c.Z == 1 and c.halted


def test_io_store():
    # port 0 (0xFF00) is a device port now (option A): goes to the port hook
    mem, _, _ = cpu.assemble("LDI A,#0x5A\nST [IO:0]\nHLT\n")
    seen = []
    c = cpu.CPU(); c.load(mem)
    c.port_write = lambda k, v: seen.append((k, v))
    c.run()
    assert seen == [(0, 0x5A)] and c.halted


def test_subroutine_call_ret():
    # CALLP target = {call page, c}; use page 0 so the label is in range
    c, labels, _ = cpu.run_source("""
        CALLP sub
        HLT
    sub:
        LDI A,#9
        RET
    """, call_page=0)
    assert c.A == 9 and c.halted


def test_irq_entry_and_rti():
    src = """
        EI
        NOP
        NOP
        HLT
        ORG 0x0008
        LDI A,#1
        ST [IO:0x0F]
        LDI R0,#0x55
        RTI
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU()
    c.load(mem)
    c.irq_line = True
    c.run()
    assert c.R[0] == 0x55 and c.halted and c.I == 1


def test_nmi_entry_ignores_I():
    src = """
        HLT
        ORG 0x0010
        LDI A,#0x77
        HLT
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU()
    c.load(mem)
    c.nmi_req = True
    c.run()
    assert c.A == 0x77
    assert c.SP == cpu.DEFAULT_SP - 3  # PCH, PCL, F pushed


def test_cmp_sets_carry_no_borrow():
    # Q5: C = 1 means no borrow after CMP/SUB
    c, _, _ = cpu.run_source("""
        LDI A,#5
        CMP A,#3
        HLT
    """)
    assert c.A == 5 and c.C == 1 and c.Z == 0
    c, _, _ = cpu.run_source("""
        LDI A,#3
        CMP A,#5
        HLT
    """)
    assert c.A == 3 and c.C == 0 and c.N == 1


def test_logic_op_clears_carry():
    # Q11: AND/OR/XOR clear C
    c, _, _ = cpu.run_source("""
        SEC
        LDI A,#0xF0
        AND A,#0x0F
        HLT
    """)
    assert c.A == 0 and c.C == 0 and c.Z == 1


def test_shl_sets_carry():
    c, _, _ = cpu.run_source("""
        LDI A,#0x81
        SHL
        HLT
    """)
    assert c.A == 0x02 and c.C == 1


def test_store_indirect_via_X():
    # ST [X] writes A to the address held in XL/XH
    src = """
        ORG 0x0100
        LDI A,#0x33
        ST [X]
        HLT
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU()
    c.load(mem)
    c.pc = 0x0100
    c.R[4], c.R[5] = 0x00, 0x82   # XL, XH = 0x8200 (RAM)
    c.run()
    assert c.mem[0x8200] == 0x33


def test_store_to_rom_is_dropped():
    # memory map (DL-007) and CPU board (DL-018): the flash /WE is tied high and RAM /WE needs A15, so a store
    # to 0x0000-0x7FFF changes nothing; the emulator and the microcode model must not write it either
    src = """
        LDI XL,#0x00
        LDI XH,#0x02
        LDI A,#0x33
        ST [X]
        LD A,[X]
        ST R1,[X]
        HLT
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU()
    c.load(mem)
    c.mem[0x0200] = 0x5A
    c.run()
    assert c.mem[0x0200] == 0x5A and c.A == 0x5A
    assert c.rom_write == (0x0006, 0x0200)
    import microcode as mc
    img = bytearray(65536)
    for a, v in mem.items():
        img[a] = v
    img[0x0200] = 0x5A
    assert mc.lockstep(img, 20) is None   # same instructions on the microcode model: registers and memory match


def test_wai_wakes_on_irq_with_I():
    mem, _, _ = cpu.assemble("""
        EI
        WAI
        HLT
        ORG 0x0008
        LDI A,#1
        ST [IO:0x0F]
        LDI R0,#0x33
        RTI
    """)
    c = cpu.CPU()
    c.load(mem)
    while not c.waiting:
        c.step()
    assert c.pc == 0x0004  # after WAI
    c.irq_line = True
    c.run()
    assert c.R[0] == 0x33 and c.halted and c.I == 1


def test_wai_irq_masked_continues():
    mem, _, _ = cpu.assemble("""
        WAI
        LDI A,#5
        HLT
    """)
    c = cpu.CPU()
    c.load(mem)
    while not c.waiting:
        c.step()
    c.irq_line = True  # I = 0: WAI ends, level stays pending (no ack)
    c.run()
    assert c.A == 5 and c.irq_line is True and c.halted


def test_push_pop_pointer_roundtrip():
    mem, _, _ = cpu.assemble("PUSH X\nLDI XL,#0\nLDI XH,#0\nPOP X\nHLT\n")
    c = cpu.CPU(); c.load(mem)
    c.R[4], c.R[5] = 0x34, 0x12   # X = 0x1234
    c.run()
    assert c.ptr(0) == 0x1234 and c.SP == cpu.DEFAULT_SP


def test_brk_enters_irq_vector():
    mem, _, _ = cpu.assemble("""
        BRK
        HLT
        ORG 0x0008
        LDI A,#1
        ST [IO:0x0F]
        LDI R0,#0x44
        RTI
    """)
    c = cpu.CPU(); c.load(mem)
    c.run()
    assert c.R[0] == 0x44 and c.halted and c.I == 0   # I restored from stacked F (B1)


def test_inc_dec_not_macros():
    c, _, _ = cpu.run_source("LDI A,#5\nINC A\nDEC A\nHLT\n")
    assert c.A == 5
    c, _, _ = cpu.run_source("LDI A,#0x0F\nNOT A\nHLT\n")
    assert c.A == 0xF0


def test_nmi_releases_hlt():
    mem, _, _ = cpu.assemble("HLT\nHLT\nORG 0x0010\nLDI A,#0x21\nHLT\n")
    c = cpu.CPU(); c.load(mem)
    c.run()
    assert c.halted and c.A == 0
    c.nmi_req = True
    c.step()                 # NMI releases HLT and enters vector
    assert not c.halted and c.pc == 0x0010
    c.run()
    assert c.A == 0x21 and c.halted


def test_alu_or_not_and_xnor_raw():
    # ALU_R raw: 0x20, operand ss i c w rrr. ss=10 i=1 -> A OR NOT R0
    mem = {0: 0x20, 1: 0xA0}
    c = cpu.CPU(); c.load(mem); c.pc = 0
    c.A = 0x0F; c.R[0] = 0x0F; c.mem[2] = 0x76
    c.step()
    assert c.A == 0xFF
    # ss=11 i=1 -> A XOR NOT R0 (XNOR)
    c = cpu.CPU(); c.load({0: 0x20, 1: 0xE0}); c.pc = 0
    c.A = 0x0F; c.R[0] = 0x3C
    c.step()
    assert c.A == 0x0F ^ 0xC3


def test_assembler_rejects_odd_targets():
    for src in ["ORG 0x0101\nHLT\n",         "BRA odd\nHLT\nDB 0\nodd: HLT\n", "CALLP odd\nHLT\nDB 0\nodd: HLT\n"]:
        try:
            cpu.assemble(src, call_page=0)
            raise AssertionError("no error for: " + src)
        except cpu.AsmError:
            pass


def test_nmi_inside_di_keeps_I_clear():
    mem, _, _ = cpu.assemble("""
        DI
        HLT
        ORG 0x0010
        RET
    """)
    # handler returns via RTI: stacked F has I=0, so I must stay 0
    mem2, _, _ = cpu.assemble("""
        DI
        NOP
        HLT
        ORG 0x0010
        RTI
    """)
    c = cpu.CPU(); c.load(mem2)
    c.step()                     # DI
    c.nmi_req = True
    c.step()                     # NMI entry, pushes F with I=0
    c.run()                      # RTI
    assert c.I == 0


def test_cycle_count_from_steps():
    # LDI A,#1 (3 steps) ; ADD A,#1 (3 steps, DL-017) ; HLT (3 steps) -> 9 clock steps
    c, _, _ = cpu.run_source("LDI A,#1\nADD A,#1\nHLT\n")
    assert c.steps == 3 and c.cycles == 3 + 3 + 3


def test_label_named_like_register_rejected():
    for name in ["x", "Y", "R0", "sp"]:
        try:
            cpu.assemble(name + ": HLT\n")
            raise AssertionError("accepted " + name)
        except cpu.AsmError:
            pass


def test_io_window_ports_vs_variables():
    seen = []
    mem, _, _ = cpu.assemble("""
        LDI A,#0x5A
        ST [IO:0x05]        ; port 0x05 -> device hook
        ST [IO:0x20]        ; fast variable at 0xFF20 (RAM)
        LD [IO:0x20]
        HLT
    """)
    c = cpu.CPU(); c.load(mem)
    c.port_write = lambda k, v: seen.append((k, v))
    c.run()
    assert seen == [(0x05, 0x5A)]
    assert c.mem[0xFF20] == 0x5A and c.A == 0x5A
    assert c.R[4] == 0 and c.R[5] == 0      # X not clobbered


def test_io_offset_range_rejected():
    try:
        cpu.assemble("ST [IO:0x100]\n")
        raise AssertionError("accepted 0x100")
    except cpu.AsmError:
        pass


def test_irq_level_without_ack_reenters():
    mem, _, _ = cpu.assemble("""
        EI
        NOP
        NOP
        HLT
        ORG 0x0008
        LDI R0,#1
        RTI
    """)
    c = cpu.CPU(); c.load(mem)
    c.irq_line = True
    try:
        c.run(max_steps=500)
        raise AssertionError("expected re-entry loop")
    except RuntimeError:
        pass
    assert c.R[0] == 1   # entered the handler repeatedly, never halted


def test_irq_ack_port_clears_level_once():
    mem, _, _ = cpu.assemble("""
        EI
        NOP
        NOP
        HLT
        ORG 0x0008
        LDI A,#1
        ST [IO:0x0F]
        LDI R0,#0x55
        RTI
    """)
    seen = []
    c = cpu.CPU(); c.load(mem)
    c.port_write = lambda k, v: seen.append(k)
    c.irq_line = True
    c.run()
    assert c.R[0] == 0x55 and c.halted and c.irq_line is False
    assert seen == [0x0F]


def test_irq_synchronizer_one_boundary_delay():
    mem, _, _ = cpu.assemble("EI\nNOP\nNOP\nHLT\nORG 0x0008\nLDI A,#0\nST [IO:0x0F]\nRTI\n")
    c = cpu.CPU(); c.load(mem)
    c.step()                 # EI
    c.irq_line = True
    c.step()                 # NOP at 0x0002: synchronizer still sees old level
    assert c.pc == 0x0004 and c.irq_sync is True and c.steps == 2
    c.step()                 # NOP at 0x0004: synchronized level taken
    assert c.pc == 0x0008


def test_memory_map_constants():
    assert cpu.VEC_RESET == 0x0000 and cpu.VEC_IRQ == 0x0008 and cpu.VEC_NMI == 0x0010
    assert cpu.ROM_TOP == 0x7FFF and cpu.RAM_LO == 0x8000 and cpu.RAM_HI == 0xFEFF
    assert cpu.DEFAULT_IO_BASE == 0xFF00 and cpu.FAST_VAR_LO == 0xFF20
    assert cpu.DEFAULT_SP == cpu.RAM_HI and cpu.IRQ_ACK_PORT == 0x0F


def test_mov_register_operand_order():
    # U1: MOV R1,R2 -> d=R1 in b2-b0, s=R2 in b5-b3 ; R1 <- R2
    mem, _, _ = cpu.assemble("MOV R1,R2\nHLT\n")
    assert mem[0] == 0x42 and mem[1] == (0x02 << 3) | 0x01
    c = cpu.CPU(); c.load(mem)
    c.R[2] = 0x9C
    c.run()
    assert c.R[1] == 0x9C and c.R[2] == 0x9C


def test_uninit_sp_detected():
    # S5: a CALL before any MOV SP,X is counted
    c, _, _ = cpu.run_source("CALLP sub\nHLT\nsub: RET\n", call_page=0)
    assert c.uninit_sp_uses >= 1
    c, _, _ = cpu.run_source("LDI XL,#0xFF\nLDI XH,#0xFE\nMOV SP,X\nCALLP sub\nHLT\nsub: RET\n", call_page=0)
    assert c.uninit_sp_uses == 0 and c.rom_write is None


def test_irq_stub_callp_dispatch():
    # U2: vector stub = CALLP irq_dispatch / RTI ; dispatcher in call page
    src = """
        EI
        NOP
        NOP
        HLT
        ORG 0x0008
        CALLP disp
        RTI
        ORG 0x8000
    disp:
        LDI A,#1
        ST [IO:0x0F]
        LDI R0,#0x77
        RET
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU(); c.load(mem)
    c.irq_line = True
    c.run()
    assert c.R[0] == 0x77 and c.halted and c.irq_line is False


def test_brk_pushes_break_flag():
    mem, _, _ = cpu.assemble("BRK\nHLT\nORG 0x0008\nRTI\n")
    c = cpu.CPU(); c.load(mem)
    c.step()  # BRK -> vector
    assert c.mem[c.SP + 1] & 0x10          # stacked F has bit 4 (break)
    assert c.pc == 0x0008


def test_shift_step_counts_r2b1():
    steps = {i.name: i.steps for i in cpu.INSTRS
             if i.name in ("SHL", "ROL", "SHR", "ROR", "SWAP") and not i.free}
    assert steps == {"SHL": 4, "ROL": 4, "SHR": 3, "ROR": 3, "SWAP": 3}, steps
    reg = {i.name: i.steps for i in cpu.INSTRS
           if i.name in ("SHR", "ROR", "SWAP") and i.free}     # DL-010 register forms
    assert reg == {"SHR": 4, "ROR": 4, "SWAP": 4}, reg


def test_register_shifts_dl010():
    # DL-010: SHR/ROR/SWAP r = 0x3D-0x3F, A <- op(r), r unchanged, flags as the A form on r
    mem, _, _ = cpu.assemble("SHR R1\nROR XH\nSWAP YL\nSHL R2\nROL R3\nSHR\nHLT\n")
    words = [mem[a] << 8 | mem[a + 1] for a in range(0, 12, 2)]
    assert words == [0x3D01, 0x3E05, 0x3F06, 0x3012, 0x311B, 0x3900], [f"{w:04X}" for w in words]
    c, _, _ = cpu.run_source("LDI R1,#0x81\nCLC\nSHR R1\nHLT\n")
    assert (c.A, c.C, c.Z, c.N, c.R[1]) == (0x40, 1, 0, 0, 0x81)
    c, _, _ = cpu.run_source("LDI R0,#0x02\nSEC\nROR R0\nHLT\n")
    assert (c.A, c.C, c.N, c.R[0]) == (0x81, 0, 1, 0x02)
    c, _, _ = cpu.run_source("LDI R2,#0x00\nLDI A,#0x77\nSWAP R2\nHLT\n")
    assert (c.A, c.Z, c.R[2]) == (0x00, 1, 0x00)
    c, _, _ = cpu.run_source("LDI R2,#0xC1\nSHL R2\nHLT\n")      # = ADD R2,R2
    assert (c.A, c.C, c.R[2]) == (0x82, 1, 0xC1)
    c, _, _ = cpu.run_source("LDI R3,#0x40\nSEC\nROL R3\nHLT\n")  # = ADC R3,R3
    assert (c.A, c.C, c.N) == (0x81, 0, 1)
    # 16-bit R1:R0 >>= 1 with the register forms
    c, _, _ = cpu.run_source("LDI R1,#0x81\nLDI R0,#0x03\nSHR R1\nTAR R1\nROR R0\nTAR R0\nHLT\n")
    assert (c.R[1], c.R[0], c.C) == (0x40, 0x81, 1)


def test_bic_register_form_runs():
    # found by tests/simulate.py: BIC A,r crashed the emulator ("unhandled BIC")
    c, _, _ = cpu.run_source("LDI A,#0xFF\nLDI R1,#0x0F\nBIC A,R1\nHLT\n")
    assert c.A == 0xF0 and c.C == 0


def test_unused_opcode_halts():
    c = cpu.CPU(); c.load({0: 0x98, 1: 0x00})
    c.run()
    assert c.halted and c.illegal == (0, 0x98, 0)


def test_stack_access_in_io_window_reads_ram():
    # DL-016 (replaces an earlier sim finding): ports are selected from IRL, so a pop from 0xFF00 reads RAM,
    # not port 0, and the emulator records the access
    c = cpu.CPU()
    c.load({0: 0x63, 1: 0x00, 2: 0xFF, 3: 0x00})   # POP A ; HLT
    c.SP = 0xFEFF; c.sp_init = True; c.mem[0xFF00] = 0x27
    c.port_read = lambda k: 0x5C if k == 0 else 0
    c.run()
    assert c.A == 0x27 and c.SP == 0xFF00 and c.port_range_ptr == (0, 0xFF00)


def test_steps_per_opcode_not_per_word():
    # undocumented ALU_R word must cost the same steps as documented ones
    assert cpu.steps_for_word(0x201C) == cpu.steps_for_word(0x2000) == 4


def test_irq_ack_clears_only_selected_sources():
    # R2-S2: two sources pending; ack bit 0 leaves source 1 asserted
    c = cpu.CPU()
    c.irq_sources = 0b11
    c.load({0: 0x43, 1: 0x01, 2: 0x55, 3: 0x0F, 4: 0xFF, 5: 0x00})  # LDI A,#1 ; ST [IO:0x0F] ; HLT
    c.run()
    assert c.irq_sources == 0b10 and c.irq_line


def test_irq_ack_zero_clears_nothing():
    c = cpu.CPU(); c.irq_sources = 1
    c.load({0: 0x43, 1: 0x00, 2: 0x55, 3: 0x0F, 4: 0xFF, 5: 0x00})
    c.run()
    assert c.irq_line


def test_dec_p_opcode_stays_reserved():
    # decision 2026-12-02: DEC p not in exhibition 1; 0x57 reserved, runs HLT
    assert cpu.decode(0x57, 0)[0] == "ILLEGAL"
    c = cpu.CPU(); c.load({0: 0x57, 1: 0x00}); c.run()
    assert c.halted and c.illegal == (0, 0x57, 0)


def test_every_write_has_hold_step():
    # tWR fix: a MEM_W step never counts or ends, and the next step keeps ADDR and BUS without WE
    import microcode as mc
    seqs = [mc.program(op) for op in range(256) if mc.program(op)] + [mc.INT_ENTRY]
    n = 0
    for seq in seqs:
        for i, st in enumerate(seq):
            if st.get("DEST") == "MEM_W":
                n += 1
                nxt = seq[i + 1]
                assert "COUNT" not in st and "SEQ" not in st
                assert nxt.get("DEST", "NONE") == "NONE"
                assert nxt.get("ADDR", "PC") == st.get("ADDR", "PC") and nxt.get("BUS") == st.get("BUS")
    assert n > 0


def test_assembler_never_crashes_on_bad_input():
    # fuzz findings: "MOV X,SP" raised ValueError, "ORG #hi(lab)," recursed forever
    import random
    rng = random.Random(5)
    mn = sorted({i.name for i in cpu.INSTRS}) + ["JMPF", "DB", "ORG", "EQU", "INC", "FOO"]
    ops = ["A", "R0", "XL", "X", "Y", "SP", "#0", "#0x1FF", "#lab", "#hi(lab)", "[X]", "[Y+]",
           "[X+R0]", "[IO:0x0F]", "[IO:]", "lab", "0x11", "", ",", "#", "[", "hi(", "lo(lab"]
    for _ in range(3000):
        line = (rng.choice(mn) + " " + ",".join(rng.choice(ops) for _ in range(rng.randrange(4)))).strip()
        try:
            cpu.assemble("lab: NOP\n" + line + "\nHLT\n")
        except cpu.AsmError:
            pass
    for bad in ("MOV X,SP", "ORG #hi(lab),"):
        try:
            cpu.assemble("lab: NOP\n" + bad + "\nHLT\n")
        except cpu.AsmError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_long_branch_macros():
    src = """
        LDI A,#0
        CMP A,#0
        BEQF far        ; taken, crosses pages
        LDI R0,#0xEE
        HLT
        ORG 0x0300
    far:
        LDI R0,#0x11
        CMP A,#1
        BEQF never      ; not taken
        LDI R1,#0x22
        HLT
    never:
        LDI R1,#0xEE
        HLT
    """
    c, _, _ = cpu.run_source(src)
    assert c.R[0] == 0x11 and c.R[1] == 0x22


def test_incr_decr_addp_macros():
    src = """
        LDI R0,#3
        LDI XH,#0x80
        LDI XL,#0xF0
    l:  DECR R0
        BNE l
        INCR R1
        LDI A,#0x20
        ADDP X          ; 0x80F0 + 0x20 = 0x8110
        HLT
    """
    c, _, _ = cpu.run_source(src)
    assert c.R[0] == 0 and c.R[1] == 1 and (c.R[5] << 8 | c.R[4]) == 0x8110


def test_f1_loads_and_transfers_set_zn():
    # review F1: TRA XL as a loop counter used to hang (BNE read stale Z)
    src = """
        LDI XH,#0x80
        LDI XL,#0xFC
        LDI YH,#0x90
        LDI YL,#0x00
    l:  LD [X+]
        ST [Y+]
        TRA XL
        BNE l
        HLT
    """
    c, _, _ = cpu.run_source(src)
    assert c.halted and c.R[4] == 0x00 and c.R[6] == 0x04
    c, _, _ = cpu.run_source("SEC\nLDI A,#0x80\nHLT\n")
    assert c.N == 1 and c.Z == 0 and c.C == 1        # C unchanged
    c, _, _ = cpu.run_source("LDI A,#1\nLDI R0,#0\nHLT\n")
    assert c.Z == 0                                  # LDI r leaves flags


def test_assembler_aliases_align_ldp_and_warnings():
    mem, lab, _ = cpu.assemble("LDP Y,#0x8123\nALIGN 256\nt: BHS t2\nt2: HLT\nWAI\n")
    c = cpu.CPU(); c.load(mem); c.step(); c.step()
    assert (c.R[7] << 8 | c.R[6]) == 0x8123 and lab["t"] == 0x0100
    assert mem[0x100] == 0x13                       # BHS = BCS
    assert any("WAI" in w for w in cpu.WARNINGS)
    assert any("BCS reads flags" in w for w in cpu.WARNINGS)
    cpu.assemble("LDI A,#1\nl: DECR R0\nBNE l\nHLT\n")
    assert not cpu.WARNINGS


def test_status_b7_busy_wait_loop():
    # STATUS b7 = BUSY: LD sets N (F1), BMI loops while busy
    mem, _, _ = cpu.assemble("w: LD [IO:0x07]\nBMI w\nHLT\n")
    c = cpu.CPU(); c.load(mem)
    seq = iter([0x80, 0x91, 0x80, 0x11])          # busy, busy, busy, free (other bits set)
    c.port_read = lambda k: next(seq)
    c.run(100)
    assert c.halted and c.steps == 9              # 4 x (LD, BMI) + HLT


def test_brk_service_code_readable_by_handler():
    src = """
        LDI XH,#0xFE
        LDI XL,#0xFF
        MOV SP,X
        BRK #0x2A           ; at 0x0006; returns to 0x0008, which is the handler's HLT below
        ORG 0x0008
        ; handler: return address = [SP+2] (PCL) / [SP+3] (PCH); code at return - 1
        HLT
    """
    mem, _, _ = cpu.assemble(src)
    c = cpu.CPU(); c.load(mem); c.sp_init = True
    for _ in range(4): c.step()
    ret = c.mem[c.SP + 2] | c.mem[c.SP + 3] << 8
    assert c.mem[ret - 1] == 0x2A and c.pc == 0x0008
    assert cpu.assemble("BRK\n")[0][1] == 0x00


def test_bhi_bls_unsigned_macros():
    for a, x, hi in ((5, 3, 1), (3, 3, 0), (2, 3, 0), (0xFF, 0x01, 1)):
        src = f"LDI A,#{a}\nCMP A,#{x}\nBHI h\nLDI R0,#0\nHLT\nh: LDI R0,#1\nHLT\n"
        c, _, _ = cpu.run_source(src)
        assert c.R[0] == hi, (a, x)
        src = f"LDI A,#{a}\nCMP A,#{x}\nBLS l\nLDI R0,#0\nHLT\nl: LDI R0,#1\nHLT\n"
        c, _, _ = cpu.run_source(src)
        assert c.R[0] == 1 - hi, (a, x)


def test_callp_reaches_ram_call_page():
    c, _, _ = cpu.run_source("LDI XH,#0xFE\nLDI XL,#0xFF\nMOV SP,X\nCALLP fn\nHLT\nORG 0x8000\nfn: LDI R0,#9\nRET\n")
    assert c.R[0] == 9 and c.halted


def test_odd_jump_target_is_reported():
    mem, _, _ = cpu.assemble("LDI XH,#0x00\nLDI XL,#0x09\nJMP X\nORG 0x08\nHLT\nHLT\n")
    c = cpu.CPU(); c.load(mem)
    for _ in range(4):
        c.step()
    assert c.odd_fetch == 0x0009


def test_asm_expressions_chars_strings_data():
    src = """
    W    EQU 64
    ROWB EQU W*2 + (3 << 1)       ; 134
    END_ EQU tab_end - tab        ; uses labels: resolved after pass 1
        LDI A,#ROWB
        LDI R0,#'*'
        LDI R1,#lo(tab) + 1
        LDI R2,#END_
        LDI R3,#~0x0F & 0xFF
        HLT
    tab: DB "HI;",0,'!'
         DW tab, 0x1234, $
    buf: DS 3
         DS 2, 0xEE
    tab_end:
    """
    mem, lab, _ = cpu.assemble(src)
    c = cpu.CPU(); c.load(mem); c.run(10)
    assert c.A == 134 and c.R[0] == 0x2A and c.R[1] == (lab["tab"] & 0xFF) + 1 and c.R[3] == 0xF0
    t = lab["tab"]
    assert [mem[t + k] for k in range(5)] == [ord("H"), ord("I"), ord(";"), 0, ord("!")]
    assert mem[t + 5] | mem[t + 6] << 8 == t and mem[t + 7] == 0x34 and mem[t + 8] == 0x12
    assert mem[t + 9] | mem[t + 10] << 8 == t + 5                 # $ = address of the DW line
    assert lab["buf"] == t + 11 and (t + 11) not in mem          # DS without fill emits nothing
    assert mem[t + 14] == mem[t + 15] == 0xEE and lab["tab_end"] == t + 16
    assert c.R[2] == 16
    # regressions found while writing DOOM8: "x + 0" crashed (eager division), ORG could not use a label above
    m2, l2, _ = cpu.assemble("a1: NOP\nORG a1 + 0\nORG a1 + 0x10\nb1: HLT\n")
    assert l2["b1"] == 0x10 and cpu._eval_expr("7 - 0") == 7


def test_asm_macros_and_local_labels():
    src = r"""
    MACRO WAITBUSY
    .w\@: LD [IO:0x07]
         BMI .w\@
    ENDM
    MACRO ADDI r, k
         TRA r
         ADD A,#k
         TAR r
    ENDM
    first:
         ADDI R0, 5
         ADDI R0, 'A'
         WAITBUSY
         WAITBUSY
    .done: BRA .done2
    .done2: HLT
    second:
    .done: HLT
    """
    mem, lab, _ = cpu.assemble(src)
    assert "first.done" in lab and "second.done" in lab and lab["first.done"] != lab["second.done"]
    c = cpu.CPU(); c.load(mem); c.port_read = lambda k: 0; c.run(100)
    assert c.R[0] == 5 + 65 and c.halted


def test_asm_include_and_errors(tmp_path=None):
    import tempfile, os
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "lib.asm"), "w") as f:
        f.write("MACRO NOP2\nNOP\nNOP\nENDM\nlibfn: RET\n")
    mem, lab, _ = cpu.assemble('INCLUDE "lib.asm"\nstart: NOP2\nHLT\n', base_dir=d)
    assert lab["libfn"] == 0 and lab["start"] == 2 and mem[6] == 0xFF
    for bad, msg in (("f: NOP", "register name"), ("LDI A,#nope", "undefined symbol"),
                     ("LDI A,#(1+2", "missing )"), ("MACRO M a\nNOP\nENDM\nM", "argument"),
                     ('INCLUDE "missing.asm"', "not found"), (".x: NOP", "local label before")):
        try:
            cpu.assemble(bad + "\n", base_dir=d)
        except cpu.AsmError as e:
            assert msg in str(e), (bad, str(e))
            continue
        raise AssertionError(f"accepted {bad!r}")


def _stdlib_run(body, setup=None, max_steps=200000):
    import os
    lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
    src = 'INCLUDE "stdlib.asm"\n        ORG 0x0000\n        LDP X,#0xFEFF\n        MOV SP,X\n        CALLP sl_init\n' + body + "\n        HLT\n"
    mem, lab, _ = cpu.assemble(src, base_dir=lib)
    c = cpu.CPU(); c.load(mem)
    vram, va, polls = {}, [0], [0]
    def rd(k):
        if k == 0x07:
            polls[0] += 1
            return 0x80 if polls[0] % 2 else 0x00       # busy every other poll
        return 0
    def wr(k, v):
        if k == 0: va[0] = (va[0] & 0xFF00) | v
        elif k == 1: va[0] = (va[0] & 0xFF) | v << 8
        elif k == 2: vram[va[0]] = v
    c.port_read, c.port_write = rd, wr
    if setup: setup(c)
    c.run(max_steps)
    assert c.halted and c.odd_fetch is None and c.illegal is None and not c.uninit_sp_uses
    return c, vram, lab


def test_stdlib_text_output():
    c, vram, lab = _stdlib_run("""
        LDI R0,#3
        LDI R1,#2
        CALLP gotoxy
        LDP X,#msg
        CALLP puts
        LDI A,#0x3C
        CALLP puthex
        LDI R0,#63
        LDI R1,#63
        CALLP gotoxy
        LDI A,#'Z'
        CALLP putc
        HLT
msg:    DB "HI!",0
""")
    base = 2 * 64 + 3
    assert [vram.get(base + k) for k in range(5)] == [ord(ch) for ch in "HI!3C"]
    assert vram[63 * 64 + 63] == ord("Z") and len(vram) == 6
    assert lab["sl_end"] <= 0x8100                      # whole library inside call page 0x80


def test_stdlib_mul8_and_rand():
    import random
    rng = random.Random(3)
    for a, b in [(0, 0), (1, 255), (255, 255), (16, 16), (200, 3)] + [(rng.randrange(256), rng.randrange(256)) for _ in range(20)]:
        c, _, _ = _stdlib_run(f"LDI R0,#{a}\nLDI R1,#{b}\nCALLP mul8")
        assert c.R[3] << 8 | c.R[2] == a * b, (a, b)
    seen = []
    body = "LDP Y,#0x9000\nLDI R0,#255\nl: CALLP rand\nST [Y+]\nDECR R0\nBNE l"
    c, _, _ = _stdlib_run(body, max_steps=20000)
    seen = [c.mem[0x9000 + k] for k in range(255)]
    assert len(set(seen)) == 255 and 0 not in seen     # full period, never 0


def _disasm():
    import importlib, os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
    return importlib.import_module("disasm")


def test_disasm_roundtrip_byte_exact():
    D = _disasm()
    for w in list(range(0, 65536, 7)) + [0x5002, 0x2050, 0x1001, 0xFE42, 0x9800]:
        pc = 0x1000
        mem, _, _ = cpu.assemble(f"ORG 0x{pc:04X}\n{D.disasm_word(w, pc)}\n")
        assert mem[pc] << 8 | mem[pc + 1] == w, (hex(w), D.disasm_word(w, pc))
    assert D.disasm_word(0x9800).startswith("DB") and "reserved" in D.disasm_word(0x5002)
    # whole program with labels: disassemble, reassemble, same bytes
    import os
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "game_sim.asm")).read()
    mem, lab, _ = cpu.assemble(src)
    img = bytearray(65536)
    for k, v in mem.items():
        img[k] = v
    code = [a for a in sorted(mem) if a % 2 == 0 and a < 0x0400 or 0x8000 <= a < 0x8100 and a % 2 == 0]
    for a in code:
        w = img[a] << 8 | img[a + 1]
        txt = D.disasm_word(w, a, lab)
        m2, _, _ = cpu.assemble("".join(f"{k} EQU 0x{v:04X}\n" for k, v in lab.items() if "." not in k and not k.startswith("__"))
                                + f"ORG 0x{a:04X}\n{txt}\n")
        assert m2[a] << 8 | m2[a + 1] == w, (hex(a), txt)


def test_debugger_script():
    import os, io, contextlib
    D = _disasm()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "game_sim.asm")
    dbg = D.Debugger(path)
    dbg.cpu.port_read = lambda k: 1 if k == 5 else 0
    with contextlib.redirect_stdout(io.StringIO()):
        for line in ["b draw_head", "c", "d draw_head 2", "w 0xFF23", "c", "m 0xFF20 5", "s 3", "q"]:
            if not dbg.command(line):
                break
    out = "\n".join(dbg.out)
    assert f"break at {lab_of(path, 'draw_head'):04X}" in out
    assert "draw_head:" in out and "PUSH Y" in out
    assert "watch FF23 <- 01" in out          # FRAMES 0 -> 1
    assert "FF20: 0B 05 03 01 00" in out      # HEADX 11 after one move right


def lab_of(path, name):
    return cpu.assemble(open(path).read())[1][name]


def test_io_base_not_stack():
    assert cpu.DEFAULT_SP < cpu.DEFAULT_IO_BASE


def _words(src):
    mem, _, _ = cpu.assemble(src)
    return [mem[a] << 8 | mem[a + 1] for a in range(0, max(mem) + 1, 2)]


def test_dl011_alu_memory_forms():
    # 0x22 ALU A,[p], 0x23 ALU A,[p+]: operand = ALU_R bits with b2-b1 = 0, b0 = pointer
    w = _words("ADD A,[X]\nADC A,[Y+]\nSUB A,[X+]\nSBC A,[Y]\nCMP A,[X]\nAND A,[Y]\nTST A,[X+]\n"
               "BIC A,[Y]\nOR A,[X]\nXOR A,[Y+]\nHLT\n")
    assert w == [0x2200, 0x2311, 0x2320, 0x2231, 0x2228, 0x2241, 0x2348, 0x2261, 0x2280, 0x23C1, 0xFF00], \
        [f"{x:04X}" for x in w]
    for bad in ("ADD A,X", "ADD X", "ADD A,[X],[Y]"):
        try:
            cpu.assemble(bad + "\n")
            raise AssertionError(bad)
        except cpu.AsmError:
            pass
    # semantics per function, X and Y, post-increment, flags
    def run(src, x=0xF5, y=0x80, a=0x10, c0=0):
        m, _, _ = cpu.assemble("LDP X,#0x8000\nLDP Y,#0x8001\n" + ("SEC\n" if c0 else "CLC\n") + f"LDI A,#{a}\nCLC\n"
                               + ("SEC\n" if c0 else "") + src + "\nHLT\n")
        k = cpu.CPU(); k.load(m); k.mem[0x8000] = x; k.mem[0x8001] = y; k.run()
        return k
    k = run("ADD A,[X]")
    assert (k.A, k.C, k.Z, k.N) == (0x05, 1, 0, 0) and k.R[4:6] == [0, 0x80]
    k = run("ADD A,[Y]")
    assert (k.A, k.C, k.N) == (0x90, 0, 1)
    k = run("ADC A,[Y]", c0=1)
    assert k.A == 0x91
    k = run("SUB A,[Y]", a=0x80)
    assert (k.A, k.C, k.Z) == (0x00, 1, 1)
    k = run("SBC A,[Y]", a=0x80, c0=0)
    assert (k.A, k.C) == (0xFF, 0)
    k = run("CMP A,[Y]", a=0x80)
    assert (k.A, k.Z, k.C) == (0x80, 1, 1)
    k = run("AND A,[X]", a=0x1F)
    assert (k.A, k.C) == (0x15, 0)
    k = run("TST A,[X]", a=0x0A)
    assert (k.A, k.Z) == (0x0A, 1)
    k = run("BIC A,[X]", a=0xFF)
    assert k.A == 0x0A
    k = run("OR A,[Y]", a=0x01)
    assert k.A == 0x81 and k.N == 1
    k = run("XOR A,[X]", a=0xF5)
    assert (k.A, k.Z) == (0, 1)
    # post-increment: pointer +1 after the read, flags like the [p] form, C from the ALU
    k = run("ADD A,[X+]")
    assert (k.A, k.R[4], k.R[5]) == (0x05, 0x01, 0x80)
    k = run("SUB A,[Y+]", a=0x90)
    assert (k.A, k.R[6], k.R[7]) == (0x10, 0x02, 0x80)
    # carry from the low byte into the high byte
    m, _, _ = cpu.assemble("LDP X,#0x80FF\nXOR A,[X+]\nHLT\n")
    k = cpu.CPU(); k.load(m); k.run()
    assert (k.R[4], k.R[5]) == (0x00, 0x81)
    # cycle count: 5 steps each (address-setup step, DL-011 amended 2026-12-03); ISA steps = 5
    m, _, _ = cpu.assemble("ADD A,[X]\nADC A,[Y+]\nHLT\n")
    k = cpu.CPU(); k.load(m); k.run()
    assert k.cycles == 5 + 5 + 3
    # reserved bits: b2-b1 set -> the disassembler keeps it as DB data
    import tools.disasm as dis
    assert dis.disasm_word(0x2204).startswith("DB")
    assert dis.disasm_word(0x2200) == "ADD A,[X]" and dis.disasm_word(0x2331) == "SBC A,[Y+]"


def test_dl011_tfa_taf():
    assert _words("TFA\nTAF\nHLT\n") == [0x4400, 0x4500, 0xFF00]
    # TFA: A <- F, Z N from the value, C kept. F byte: Z b0, C b1, N b2, I b3
    c, _, _ = cpu.run_source("LDI A,#0\nSEC\nTFA\nHLT\n")      # LDI A sets Z=1; SEC: C=1, N=0
    assert (c.A, c.Z, c.N, c.C, c.I) == (0x03, 0, 0, 1, 0)
    c, _, _ = cpu.run_source("LDI A,#0xFF\nCLC\nEI\nTFA\nHLT\n")  # N=1 Z=0 C=0 I=1
    assert (c.A, c.Z, c.N, c.C, c.I) == (0x0C, 0, 0, 0, 1)
    c = cpu.CPU(); c.load(cpu.assemble("TFA\nHLT\n")[0]); c.run()  # all flags 0 -> A = 0 -> Z = 1
    assert (c.A, c.Z, c.N, c.C) == (0, 1, 0, 0)
    # TAF: F <- A, all four flags incl. I; upper bits ignored
    c, _, _ = cpu.run_source("LDI A,#0xFD\nTAF\nHLT\n")       # b0 Z=1, b1 C=0, b2 N=1, b3 I=1
    assert (c.Z, c.C, c.N, c.I) == (1, 0, 1, 1) and c.A == 0xFD
    c, _, _ = cpu.run_source("EI\nLDI A,#0xF0\nTAF\nHLT\n")   # clears every flag, I included
    assert (c.Z, c.C, c.N, c.I) == (0, 0, 0, 0)
    # round trip: TFA then TAF restores the flags
    c, _, _ = cpu.run_source("SEC\nEI\nTFA\nCLC\nDI\nTAF\nHLT\n")
    assert (c.C, c.I) == (1, 1)
    c, _, _ = cpu.run_source("TFA\nTAF\nHLT\n")
    assert c.cycles == 3 + 3 + 3
    import tools.disasm as dis
    assert dis.disasm_word(0x4400) == "TFA" and dis.disasm_word(0x4500) == "TAF"


def test_dl011_st_register_through_pointer():
    w = _words("ST R1,[X]\nST R2,[Y+]\nST XL,[X+]\nST YH,[Y]\nHLT\n")
    assert w == [0x5808, 0x5911, 0x5920, 0x5839, 0xFF00], [f"{x:04X}" for x in w]
    # flags unchanged, memory only, A unchanged
    c, _, _ = cpu.run_source("LDP X,#0x8000\nLDP Y,#0x9000\nLDI R1,#0x00\nLDI R2,#0x5A\nLDI A,#0x33\nSEC\nEI\n"
                             "LDI R0,#0\nST R1,[X]\nST R2,[Y]\nHLT\n")
    assert c.mem[0x8000] == 0x00 and c.mem[0x9000] == 0x5A and c.A == 0x33
    assert (c.Z, c.C, c.N, c.I) == (0, 1, 0, 1)
    c, _, _ = cpu.run_source("ST R1,[X]\nHLT\n")
    assert c.cycles == 4 + 3
    # post-increment
    c, _, _ = cpu.run_source("LDP X,#0x80FF\nLDI R3,#0xC3\nST R3,[X+]\nST R3,[X+]\nHLT\n")
    assert (c.mem[0x80FF], c.mem[0x8100], c.R[4], c.R[5]) == (0xC3, 0xC3, 0x01, 0x81)
    # the stored register is the pointer byte itself: value BEFORE the increment
    c, _, _ = cpu.run_source("LDP X,#0x8010\nST XL,[X+]\nHLT\n")
    assert c.mem[0x8010] == 0x10 and c.R[4] == 0x11
    c, _, _ = cpu.run_source("LDP X,#0x80FF\nST XL,[X+]\nST XH,[X+]\nHLT\n")
    assert c.mem[0x80FF] == 0xFF and c.mem[0x8100] == 0x81 and (c.R[4], c.R[5]) == (0x01, 0x81)
    c, _, _ = cpu.run_source("LDP Y,#0x8020\nST YH,[Y+]\nHLT\n")
    assert c.mem[0x8020] == 0x80 and c.R[6] == 0x21
    # register of the other pointer
    c, _, _ = cpu.run_source("LDP X,#0x8030\nLDP Y,#0x8040\nST XH,[Y]\nST YL,[X]\nHLT\n")
    assert c.mem[0x8040] == 0x80 and c.mem[0x8030] == 0x40
    import tools.disasm as dis
    assert dis.disasm_word(0x5839) == "ST YH,[Y]" and dis.disasm_word(0x5920) == "ST XL,[X+]"


def test_dl011_ld_register_from_io():
    assert _words("LD R0,[IO:0x07]\nLD YH,[IO:0x30]\nLD A,[IO:0x07]\nHLT\n") == [0x6807, 0x6F30, 0x5407, 0xFF00]
    c = cpu.CPU()
    c.load(cpu.assemble("LDI A,#0x11\nSEC\nEI\nLD R2,[IO:0x05]\nLD XL,[IO:0x06]\nHLT\n")[0])
    c.port_read = lambda k: {5: 0x00, 6: 0x9C}.get(k, 0)
    c.run()
    # flags unchanged (a zero value does not set Z, a high value not N), A unchanged
    assert (c.R[2], c.R[4], c.A) == (0x00, 0x9C, 0x11)
    assert (c.Z, c.C, c.N, c.I) == (0, 1, 0, 1)
    assert c.cycles == 3 + 3 + 3 + 3 + 3 + 3   # DL-016: no address-setup step
    # fast RAM k >= 0x20
    c, _, _ = cpu.run_source("LDI A,#0x5C\nST [IO:0x40]\nLD R3,[IO:0x40]\nHLT\n")
    assert c.R[3] == 0x5C
    # all eight registers
    for r, nm in enumerate(["R0", "R1", "R2", "R3", "XL", "XH", "YL", "YH"]):
        c = cpu.CPU(); c.load(cpu.assemble(f"LD {nm},[IO:0x0A]\nHLT\n")[0]); c.port_read = lambda k: 0x40 + k
        c.run()
        assert c.R[r] == 0x4A and sum(1 for v in c.R if v) == 1, (nm, c.R)
    import tools.disasm as dis
    assert dis.disasm_word(0x6B21) == "LD R3,[IO:0x21]"


def test_dl011_microcode_rows_and_lockstep():
    import microcode as mc
    # microcode rows: step lists and no new signals
    assert [len(mc.program(op)) for op in (0x22, 0x23, 0x44, 0x45, 0x58, 0x59, 0x68, 0x6F)] == [5, 5, 3, 3, 4, 4, 3, 3]
    # ALU A,[p]: step 2 = address setup only (no bus source, no count), PTR+ in the read step 3
    for op in (0x22, 0x23):
        assert mc.program(op)[2] == {"ADDR": "PTR"}, hex(op)
        assert mc.program(op)[3].get("BUS") == "MEM" and mc.program(op)[3].get("DEST") == "B", hex(op)
    assert mc.program(0x23)[3].get("COUNT") == "PTR+" and "COUNT" not in mc.program(0x22)[3]
    # ST r,[p+]: the count is on the hold step, never on the write step
    seq = mc.program(0x59)
    assert seq[2].get("DEST") == "MEM_W" and "COUNT" not in seq[2] and seq[3].get("COUNT") == "PTR+"
    # unit-level steps= equals microcode length (microcode.main checks it too)
    for op in (0x22, 0x23, 0x44, 0x45, 0x58, 0x59, 0x68, 0x6F):
        assert cpu.steps_for_word(op << 8) == len(mc.program(op)), hex(op)
    # lockstep emulator vs micro sim and the ROM pipeline on a DL-011 program
    src = ("LDP X,#0x8000\nLDP Y,#0x8100\nLDI R1,#0x7E\nLDI A,#0x33\nST R1,[X+]\nST XL,[X+]\nST YH,[Y]\n"
           "ADD A,[X]\nADC A,[Y+]\nSUB A,[X+]\nCMP A,[Y]\nXOR A,[X]\nTFA\nTAF\nLD R2,[IO:0x05]\nLD XH,[IO:0x21]\n"
           "TST A,[Y+]\nBIC A,[X+]\nHLT\n")
    mem, _, _ = cpu.assemble(src)
    img = bytearray(65536)
    for k, v in mem.items(): img[k] = v
    for a in range(0x8000, 0x8200): img[a] = (a * 7 + 3) & 0xFF
    assert mc.lockstep(img, 100) is None
    assert mc.lockstep(img, 100, lambda c: setattr(c, "C", 1)) is None


def test_dl012_alu_a_io():
    import tools.disasm as dis
    names = ["ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "CMP"]
    w = _words("".join(f"{n} A,[IO:0x{0x10 + i:02X}]\n" for i, n in enumerate(names)) + "HLT\n")
    assert w[:8] == [(0x70 + i) << 8 | (0x10 + i) for i in range(8)]
    for n, word in zip(names, w):
        assert dis.disasm_word(word) == f"{n} A,[IO:0x{word & 0xFF:02X}]"
    # port k < 0x20 (device read) and fast RAM k >= 0x20; cycles: 3 (LDI) + 5
    for k, ram in ((0x07, False), (0x45, True)):
        for n in names:
            for a, b, cin in ((0x20, 0xF0, 0), (0x80, 0x80, 1), (0x00, 0x00, 0), (0x5A, 0x5A, 1)):
                src = f"{'SEC' if cin else 'CLC'}\nLDI A,#{a}\n{n} A,[IO:{k}]\nHLT\n"
                c = cpu.CPU(); c.load(cpu.assemble(src)[0])
                if ram: c.mem[0xFF00 | k] = b
                else: c.port_read = lambda kk, b=b, k=k: b if kk == k else 0
                c.run()
                # reference: the same function with an immediate operand (ALU A,#imm)
                r = cpu.CPU(); r.load(cpu.assemble(f"{'SEC' if cin else 'CLC'}\nLDI A,#{a}\n{n} A,#{b}\nHLT\n")[0]); r.run()
                assert (c.A, c.Z, c.C, c.N) == (r.A, r.Z, r.C, r.N), (n, k, a, b, cin)
                # ALU_K: address-setup step and B <- [IO:k] step; ALU_I loads B in the operand fetch (DL-017)
                assert c.cycles == r.cycles + 2, (n, c.cycles, r.cycles)
    # CMP keeps A, ADD writes A
    c, _, _ = cpu.run_source("LDI A,#5\nST [IO:0x30]\nCMP A,[IO:0x30]\nHLT\n")
    assert c.A == 5 and c.Z == 1 and c.C == 1
    c, _, _ = cpu.run_source("LDI A,#5\nST [IO:0x30]\nADD A,[IO:0x30]\nHLT\n")
    assert c.A == 10 and c.Z == 0
    c = cpu.CPU(); c.load(cpu.assemble("LDI A,#1\nADD A,[IO:0x07]\nHLT\n")[0]); c.run()
    assert c.cycles == 3 + 5 + 3


def test_dl012_st_ld_flags_io():
    import tools.disasm as dis
    assert _words("ST F,[IO:0x21]\nLD F,[IO:0x22]\nHLT\n")[:2] == [0x4621, 0x4722]
    assert dis.disasm_word(0x4621) == "ST F,[IO:0x21]" and dis.disasm_word(0x4722) == "LD F,[IO:0x22]"
    # ST F: Z b0, C b1, N b2, I b3, upper nibble 0, flags unchanged; port write and fast RAM
    c = cpu.CPU(); writes = []
    c.port_write = lambda k, v: writes.append((k, v))
    c.load(cpu.assemble("SEC\nLDI A,#0x80\nEI\nST F,[IO:0x05]\nST F,[IO:0x40]\nHLT\n")[0]); c.run()
    assert writes == [(5, 0b1110)] and c.mem[0xFF40] == 0b1110
    assert (c.Z, c.C, c.N, c.I, c.A) == (0, 1, 1, 1, 0x80)
    assert c.cycles == 3 + 3 + 3 + 4 + 4 + 3   # DL-016: no address-setup step
    # LD F loads Z C N I (like POPF), A unchanged; from a port and from fast RAM
    c = cpu.CPU(); c.port_read = lambda k: 0xF5 if k == 3 else 0
    c.load(cpu.assemble("LDI A,#9\nLD F,[IO:0x03]\nHLT\n")[0]); c.run()
    assert (c.Z, c.C, c.N, c.I, c.A) == (1, 0, 1, 0, 9)   # 0xF5: b0 = 1, b1 = 0, b2 = 1, b3 = 0; b4-b7 ignored
    c, _, _ = cpu.run_source("LDI A,#0x0A\nST [IO:0x60]\nLDI A,#0\nLD F,[IO:0x60]\nHLT\n")
    assert (c.Z, c.C, c.N, c.I) == (0, 1, 0, 1)
    c = cpu.CPU(); c.load(cpu.assemble("LD F,[IO:0x60]\nHLT\n")[0]); c.run()
    assert c.cycles == 3 + 3
    # save / restore flags round trip through fast RAM, including I
    c, _, _ = cpu.run_source("SEC\nEI\nLDI A,#0\nST F,[IO:0x61]\nCLC\nDI\nLD F,[IO:0x61]\nHLT\n")
    assert (c.Z, c.C, c.N, c.I) == (1, 1, 0, 1)   # LDI A,#0 set Z before the save


def test_dl012_microcode_rows_and_lockstep():
    import microcode as mc
    ops = [0x46, 0x47] + list(range(0x70, 0x78))
    assert [len(mc.program(op)) for op in ops] == [4, 3] + [5] * 8   # fetch (2) + (setup) + access (+ hold / ALU)
    # DL-016: ST F / LD F access in the first execute step; ALU A,[IO:k] keeps its setup step (B latch timing)
    assert mc.program(0x46)[2].get("DEST") == "MEM_W" and mc.program(0x47)[2].get("BUS") == "MEM"
    for op in ops[2:]:
        seq = mc.program(op)
        first_exec = [st for st in seq if st.get("ADDR") == "IO"][0]
        assert first_exec.get("BUS", "NONE") in ("NONE", None) and first_exec.get("DEST", "NONE") in ("NONE", None), hex(op)
    # write step, then the hold step (tWR wrapper)
    assert mc.program(0x46)[-2].get("DEST") == "MEM_W" and mc.program(0x46)[-2].get("BUS") == "F"
    assert mc.program(0x46)[-1].get("DEST") is None and mc.program(0x46)[-1].get("SEQ") == "END"
    assert mc.program(0x47)[-1].get("DEST") == "F" and mc.program(0x47)[-1].get("BUS") == "MEM"
    assert mc.program(0x77)[-1].get("DEST") == "NONE" and mc.program(0x70)[-1].get("DEST") == "A"
    for op in ops:
        assert cpu.steps_for_word(op << 8) == len(mc.program(op)), hex(op)
    src = ("LDI A,#0x21\nST [IO:0x40]\nST [IO:0x41]\nADD A,[IO:0x40]\nADC A,[IO:0x41]\nSUB A,[IO:0x40]\nSBC A,[IO:0x41]\n"
           "AND A,[IO:0x40]\nOR A,[IO:0x41]\nXOR A,[IO:0x40]\nCMP A,[IO:0x41]\nCMP A,[IO:0x05]\nADD A,[IO:0x06]\n"
           "ST F,[IO:0x42]\nLD F,[IO:0x43]\nLD F,[IO:0x42]\nST F,[IO:0x07]\nHLT\n")
    mem, _, _ = cpu.assemble(src)
    img = bytearray(65536)
    for k, v in mem.items(): img[k] = v
    for a in range(0xFF20, 0x10000): img[a] = (a * 5 + 1) & 0xFF
    assert mc.lockstep(img, 100) is None
    assert mc.lockstep(img, 100, lambda c: setattr(c, "C", 1)) is None



def test_dl014_ld_register_through_pointer():
    # DL-014: 0x78-0x7F LD r,[p], 0x80-0x87 LD r,[p+]; r = opcode b2-b0, operand b0 = pointer
    assert _words("LD R0,[X]\nLD R3,[Y]\nLD XH,[Y]\nLD R1,[X+]\nLD YH,[X+]\nLD XL,[Y+]\nHLT\n") == \
        [0x7800, 0x7B01, 0x7D01, 0x8100, 0x8700, 0x8401, 0xFF00]
    for bad in ("LD R0,X", "LD R1,Y+", "LD XL,[X+]", "LD XH,[X+]", "LD YL,[Y+]", "LD YH,[Y+]"):
        try:
            cpu.assemble(bad + "\n")
            raise AssertionError(bad)
        except cpu.AsmError:
            pass
    # flags and A unchanged; post-increment after the read; pointer-pair load (LD XL,[Y+] / LD XH,[Y])
    c, _, _ = cpu.run_source("LDP Y,#0x8100\nLDI A,#0x7E\nST [Y+]\nLDI A,#0x91\nST [Y]\nLDP Y,#0x8100\n"
                             "SEC\nLDI A,#0\nLD XL,[Y+]\nLD XH,[Y]\nLD R2,[X]\nHLT\n")
    assert (c.R[4], c.R[5], c.R[6], c.R[7]) == (0x7E, 0x91, 0x01, 0x81)
    assert (c.A, c.Z, c.C, c.N) == (0, 1, 1, 0)
    # LD XH,[X]: the load lands after the read (same edge as any register load)
    c, _, _ = cpu.run_source("LDP X,#0x8200\nLDI A,#0x33\nST [X]\nLD XH,[X]\nHLT\n")
    assert (c.R[4], c.R[5]) == (0x00, 0x33)
    # DL-016: a pointer into 0xFF00-0xFF1F reads RAM, not the port
    m, _, _ = cpu.assemble("LDP X,#0xFF05\nLD R1,[X]\nHLT\n")
    k = cpu.CPU(); k.load(m); k.mem[0xFF05] = 0x3C; k.port_read = lambda p: 0xA5 if p == 5 else 0; k.run()
    assert k.R[1] == 0x3C and k.port_range_ptr == (4, 0xFF05)
    # cycle count: 3 steps each (DL-016)
    m, _, _ = cpu.assemble("LD R0,[X]\nLD R1,[Y+]\nHLT\n")
    k = cpu.CPU(); k.load(m); k.run()
    assert k.cycles == 3 + 3 + 3
    import tools.disasm as dis
    assert dis.disasm_word(0x8100) == "LD R1,[X+]" and dis.disasm_word(0x8400).startswith("DB")
    assert "undefined" in dis.disasm_word(0x8701) and "undefined" not in dis.disasm_word(0x2204)
    # undefined encodings (freeze note 5): recorded in CPU.undefined, execution continues (count wins, as the microcode model)
    m, _, _ = cpu.assemble("LDP X,#0x8100\nDB 0x84,0x00\nHLT\n")
    k = cpu.CPU(); k.load(m); k.run()
    assert k.undefined == (4, 0x84, 0x00) and (k.R[5] << 8 | k.R[4]) == 0x8101 and k.halted
    c, _, _ = cpu.run_source("LDP X,#0x8100\nLD YL,[X+]\nHLT\n")
    assert c.undefined is None


def test_dl014_tstv_io():
    # DL-014: 0x48 TSTV [IO:k]: Z N from the byte, A C I unchanged, nothing written
    assert _words("TSTV [IO:0x05]\nTSTV [IO:0x40]\nHLT\n") == [0x4805, 0x4840, 0xFF00]
    def run(v, pre=""):
        m, _, _ = cpu.assemble(pre + "TSTV [IO:0x05]\nHLT\n")
        k = cpu.CPU(); k.load(m); k.port_read = lambda p: v if p == 5 else 0; k.run()
        return k
    k = run(0x80, "SEC\nEI\nLDI A,#0x00\n")
    assert (k.N, k.Z, k.C, k.I, k.A) == (1, 0, 1, 1, 0x00)
    k = run(0x00, "CLC\nLDI A,#0x55\n")
    assert (k.N, k.Z, k.C, k.A) == (0, 1, 0, 0x55)
    # fast RAM byte (k >= 0x20) and the busy-wait idiom with BMI
    c, _, _ = cpu.run_source("LDI A,#0x7F\nST [IO:0x40]\nLDI A,#0\nTSTV [IO:0x40]\nHLT\n")
    assert (c.Z, c.N, c.A) == (0, 0, 0)
    polls = iter([0x80, 0x80, 0x00])
    m, _, _ = cpu.assemble("w: TSTV [IO:0x05]\nBMI w\nHLT\n")
    k = cpu.CPU(); k.load(m); k.port_read = lambda p: next(polls) if p == 5 else 0; k.run()
    assert k.halted and k.cycles == 3 * (3 + 2) + 3     # TSTV 3 + BMI 2 (DL-017), three polls, HLT
    import tools.disasm as dis
    assert dis.disasm_word(0x4805) == "TSTV [IO:0x05]"


def test_dl014_microcode_rows_and_lockstep():
    import microcode as mc
    ops = [0x48] + list(range(0x78, 0x88))
    assert [len(mc.program(op)) for op in ops] == [3] * 17
    for op in ops:   # DL-016: the read is the first execute step (no address-setup step)
        assert mc.program(op)[2].get("BUS") == "MEM" and mc.program(op)[2].get("ADDR") in ("IO", "PTR"), hex(op)
        assert cpu.steps_for_word(op << 8) == len(mc.program(op)), hex(op)
    assert mc.program(0x48)[2] == {"ADDR": "IO", "BUS": "MEM", "FLAG": "NZ", "SEQ": "END"}
    # LD A,[p] / [p+]: DL-016 removes the DL-014 option (a) setup step; PTR+ in the read step
    for op in (0x50, 0x51):
        assert len(mc.program(op)) == 3 and mc.program(op)[2].get("ADDR") == "PTR", hex(op)
        assert mc.program(op)[2].get("DEST") == "A" and mc.program(op)[2].get("FLAG") == "NZ", hex(op)
        assert cpu.steps_for_word(op << 8) == 3, hex(op)
    assert mc.program(0x51)[2].get("COUNT") == "PTR+" and "COUNT" not in mc.program(0x50)[2]
    m, _, _ = cpu.assemble("LD [X]\nLD [Y+]\nHLT\n")
    k = cpu.CPU(); k.load(m); k.run()
    assert k.cycles == 3 + 3 + 3
    assert mc.program(0x7A)[2].get("WR") == "OPC" and "COUNT" not in mc.program(0x7A)[2]
    assert mc.program(0x82)[2].get("COUNT") == "PTR+" and mc.program(0x82)[2].get("DEST") == "REG"
    src = ("LDP X,#0x8000\nLDP Y,#0x8100\nLD R0,[X]\nLD R1,[X+]\nLD R2,[Y+]\nLD R3,[Y]\nLD YL,[X+]\nLD YH,[X]\n"
           "LD XL,[Y+]\nLD XH,[Y]\nTSTV [IO:0x40]\nTSTV [IO:0x05]\nLD R1,[X+]\nHLT\n")
    mem, _, _ = cpu.assemble(src)
    img = bytearray(65536)
    for k, v in mem.items(): img[k] = v
    for a in range(0x8000, 0x10000): img[a] = (a * 7 + 3) & 0xFF
    assert mc.lockstep(img, 100) is None
    assert mc.lockstep(img, 100, lambda c: setattr(c, "C", 1)) is None


def test_dl016_ports_only_through_io():
    # DL-016: ports are selected from IRL (ADDR=IO and k < 0x20), for reads and writes. Pointer and stack
    # accesses to 0xFF00-0xFF1F are ordinary RAM; [IO:k] with k < 0x20 never touches that RAM.
    src = ("LDP X,#0xFF02\nLDI A,#0x41\nST [X]\nST [X+]\nLDI R1,#0x42\nST R1,[X]\nST R1,[X+]\n"
           "LDP Y,#0xFF20\nST [Y]\nST [IO:0x02]\nSTF [IO:0x03]\n"
           "LDP X,#0xFF04\nMOV SP,X\nPUSH A\nPUSHF\n"
           "LDP X,#0xFF02\nLD R2,[X]\nLD R3,[IO:0x02]\nHLT\n")
    mem, labels, _ = cpu.assemble(src)
    k = cpu.CPU(); k.load(mem); log = []
    k.port_write = lambda p, v: log.append((p, v)); k.port_read = lambda p: 0x90 + p; k.run()
    assert log == [(0x02, 0x41), (0x03, k.flags_byte())], log
    assert k.port_range_ptr == (6, 0xFF02), k.port_range_ptr
    assert (k.mem[0xFF02], k.mem[0xFF03], k.mem[0xFF04], k.mem[0xFF20]) == (0x41, k.flags_byte(), 0x41, 0x41)
    assert k.SP == 0xFF02 and (k.R[2], k.R[3]) == (0x41, 0x92)
    c, _, _ = cpu.run_source("LDI A,#1\nST [IO:0x02]\nLD A,[IO:0x02]\nLDP X,#0xFF20\nST [X]\nHLT\n")
    assert c.port_range_ptr is None and c.mem[0xFF02] == 0
    import microcode as mc
    img = bytearray(65536)
    for a, v in mem.items(): img[a] = v
    logs = {}
    def setup(c):
        logs[type(c).__name__] = lg = []
        c.port_write = lambda p, v: lg.append((p, v))
        c.port_read = lambda p: 0x90 + p
    assert mc.lockstep(img, 100, setup) is None
    assert logs["CPU"] == logs["MicroCPU"] == log, logs


def test_dl017_step1_decode():
    # DL-017: in the operand fetch (step 1, control bit S1) the hardware decodes IR_H. Branches load PCL and
    # end after step 1 (2 steps); ALU A,#imm loads B there (3 steps). Semantics unchanged.
    import microcode as mc
    for op in range(0x10, 0x17):
        assert mc.program(op) == mc.FETCH and cpu.steps_for_word(op << 8) == 2, hex(op)
    for op in range(0x28, 0x30):
        seq = mc.program(op)
        assert len(seq) == 3 and cpu.steps_for_word(op << 8) == 3, hex(op)
        assert seq[2]["BUS"] == "ALU" and seq[2]["SEQ"] == "END" and "DEST" in seq[2], hex(op)
    assert mc.FETCH[1].get("S1") == 1 and not mc.FETCH[0].get("S1")
    assert all(not st.get("S1") for st in mc.INT_ENTRY)
    assert mc.program(0x21)[2].get("DEST") == "B"            # TST #imm keeps its B step (not decoded)
    # taken branch whose operand byte is the last byte of a page: target is in the page of the next instruction
    mem, _, _ = cpu.assemble("JMP Y\n")
    img = bytearray(65536)
    for a, v in mem.items(): img[a] = v
    img[0x80FE], img[0x80FF] = 0x10, 0x10       # BRA -> 0x8110
    img[0x8110], img[0x8111] = 0xFF, 0x00       # HLT
    def setup(c):
        c.R[6], c.R[7] = 0xFE, 0x80             # Y = 0x80FE
    assert mc.lockstep(img, 50, setup) is None
    k = cpu.CPU(); k.mem[:] = img; setup(k); k.run()
    assert k.halted and k.pc == 0x8112, hex(k.pc)   # halted after the HLT at 0x8110
    # SUB, SBC and CMP #imm get the inverted operand in step 1; flags and A as before
    for n, a, b, cin, want in (("SUB", 5, 3, 1, (2, 0, 1)), ("SBC", 5, 3, 0, (1, 0, 1)),
                               ("CMP", 3, 5, 1, (3, 0, 0)), ("ADD", 0xFF, 1, 0, (0, 1, 1))):
        c, _, _ = cpu.run_source(f"{'SEC' if cin else 'CLC'}\nLDI A,#{a}\n{n} A,#{b}\nHLT\n")
        assert (c.A, c.Z, c.C) == want, (n, c.A, c.Z, c.C)
    # reserved 0x17 is excluded from the decode and still halts (emulator, micro-step and ROM pipeline)
    words = mc.load_words(mc.ROOT / "build")
    p = mc.PipeCPU(words); p.mem[0], p.mem[1] = 0x17, 0x40
    for _ in range(8): p.clock()
    k = cpu.CPU(); k.mem[0], k.mem[1] = 0x17, 0x40; k.run()
    assert p.halted and k.halted and p.pc == k.pc == 2


# ---------------------------------------------------------------- assembler strictness (asm/strict-operands)
def _asm_word(src, at=0):
    mem, _, _ = cpu.assemble(src)
    return mem[at] << 8 | mem[at + 1]


def _asm_rejects(src, *needles):
    try:
        cpu.assemble(src)
    except cpu.AsmError as e:
        for n in needles:
            assert n in str(e), (src, str(e))
        return str(e)
    raise AssertionError(f"accepted: {src!r}")


def test_asm_a_only_where_the_syntax_has_it():
    # A was dropped from any position: SUB R0,A assembled as SUB A,R0 and CMP R1,A as CMP A,R1
    for src in ("SUB R0,A", "CMP R1,A", "ADD R0,A", "LD [X],A", "ST [X],A", "JMP A", "ADD A,R0,R1", "PUSH A,X",
                "ADD A,A", "LDI R0,A"):
        _asm_rejects(src + "\n")
    assert _asm_word("SUB A,R0\n") == 0x2020 and _asm_word("CMP A,R1\n") == 0x2029
    assert _asm_word("SUB R0,R1\n") == 0x3201 and _asm_word("CMP R1,R0\n") == 0x3708     # ALU_RR, A <- d op s
    assert _asm_word("LDI A,#5\n") == 0x4305 and _asm_word("TST A,#3\n") == _asm_word("TST #3\n") == 0x2103
    assert _asm_word("PUSH A\n") == 0x6200 and _asm_word("POP A\n") == 0x6300 and _asm_word("SHL A\n") == 0x3800
    assert _asm_word("LD A,[X]\n") == _asm_word("LD [X]\n") == 0x5000
    assert _asm_word("ST A,[IO:5]\n") == _asm_word("ST [IO:5]\n") == 0x5505
    assert _asm_word("MOV A,R2\n") == 0x4002 and _asm_word("MOV R2,A\n") == 0x4102


def test_asm_pointer_brackets_follow_the_isa_text():
    # memory forms need [X] / [Y] / [X+] / [Y+]; LD A,X used to load, LD [X],A was a load too, ST A,X a store
    for src in ("LD A,X", "LD X", "ST A,X", "ST X", "ST R0,Y", "LD R0,X", "ADD A,X", "CMP A,Y+", "ST A,X+"):
        _asm_rejects(src + "\n", "[X]")
    # register forms take the bare register: JMP X, CALL Y, MOV SP,X, INC X, PUSH X, POP Y
    for src in ("JMP [Y]", "CALL [X]", "MOV SP,[X]", "INC [X]", "PUSH [X]", "POP [Y+]", "JMP [X+]"):
        _asm_rejects(src + "\n", "without brackets")
    assert [_asm_word(s + "\n") for s in ("JMP Y", "CALL X", "MOV SP,Y", "INC Y", "PUSH Y", "POP X")] == \
        [0x1801, 0x1900, 0x1B01, 0x5601, 0x6601, 0x6700]
    assert [_asm_word(s + "\n") for s in ("LD [Y]", "LD [X+]", "ST [Y]", "ST [Y+]", "ST R1,[Y+]", "LD R2,[X]",
                                          "ADD A,[Y]", "XOR A,[X+]")] == \
        [0x5001, 0x5100, 0x5201, 0x5301, 0x5909, 0x7A00, 0x2201, 0x23C0]


def test_asm_local_label_rewrite_skips_strings():
    mem, lab, _ = cpu.assemble('msg: DB "Hi .ok",0\n.end: DB \'.\', ".x"\n')
    assert bytes(mem[a] for a in range(10)) == b"Hi .ok\x00..x" and lab["msg.end"] == 7


def test_asm_address_range_and_overlap():
    _asm_rejects("NOP\nORG 0\nHLT\n", "already written by line 1")
    _asm_rejects("ORG 0x10\nDB 1,2\nORG 0x11\nDB 3\n", "0011")
    _asm_rejects("ORG 0xFFFE\nNOP\nNOP\n", "outside 0x0000-0xFFFF")      # used to wrap into 0x0000
    _asm_rejects("ORG 0xFFFF\nDW 0x1234\n", "outside 0x0000-0xFFFF")
    _asm_rejects("ORG -4\nNOP\n", "ORG address")
    _asm_rejects("ORG 0x10000\n", "ORG address")
    _asm_rejects("ORG 0xFFF0\nDS 0x20\n", "DS runs past")
    mem, lab, _ = cpu.assemble("ORG 0xFFFE\nHLT\nend:\n")       # last word of memory; a label after it is fine
    assert mem[0xFFFE] == 0xFF and lab["end"] == 0x10000
    mem, _, _ = cpu.assemble("ORG 0x10\nDS 4\nORG 0x10\nDB 7\n")  # DS without fill writes nothing
    assert mem == {0x10: 7}


def test_asm_duplicate_symbols_rejected():
    _asm_rejects("FOO EQU 0x1234\nFOO: HLT\n", "already an EQU name")
    _asm_rejects("FOO: HLT\nFOO EQU 0x1234\n", "already an EQU name")
    _asm_rejects("K EQU 1\nK EQU 2\nHLT\n", "defined twice")
    _asm_rejects("K EQU 1\nK EQU 1\nHLT\n", "defined twice")
    _asm_rejects("L: NOP\nL: HLT\n", "defined twice")
    _asm_rejects("g:\n.a: NOP\n.a: HLT\n", "defined twice")


def test_disasm_names_dotted_local_labels():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import disasm as D
    mem, lab, _ = cpu.assemble("draw: NOP\n.loop: NOP\n BNE .loop\n HLT\n")
    w = mem[4] << 8 | mem[5]
    assert D.disasm_word(w, 4, lab) == "BNE draw.loop", D.disasm_word(w, 4, lab)
    mem2, _, _ = cpu.assemble("draw.loop EQU 0x0040\nORG 0x0040\nBNE draw.loop\n")   # dotted EQU names
    assert mem2[0x40] << 8 | mem2[0x41] == 0x1240


def test_asm_dollar_in_instruction_operands():
    assert _asm_word("ORG 0x0120\nBRA $\n", 0x120) == 0x1020
    assert _asm_word("ORG 0x0134\nLDI A,#lo($)\n", 0x134) == 0x4334
    assert _asm_word("ORG 0x0134\nLDI R1,#hi($+0x100)\n", 0x134) == 0x0902
    mem, _, _ = cpu.assemble("ORG 0x0200\nNOP\nHERE EQU $\nLDI A,#lo(HERE)\n")
    assert mem[0x202] << 8 | mem[0x203] == 0x4302
    mem, _, _ = cpu.assemble("ORG 0x0300\nJMPF $\n")      # macro: $ = address of the source line
    assert [mem[0x300 + i] for i in range(6)] == [0x0D, 0x03, 0x0C, 0x00, 0x18, 0x00]
    assert _asm_word("ORG 0x0300\nST [IO:lo($)]\n", 0x300) == 0x5500


def test_asm_immediate_range_like_db():
    assert _asm_word("ADD A,#-1\n") == 0x28FF and _asm_word("LDI R0,#~0x0F\n") == 0x08F0
    assert _asm_word("SUB A,#-128\n") == 0x2A80 and _asm_word("TST #255\n") == 0x21FF and _asm_word("BRK #-2\n") == 0xFEFE
    _asm_rejects("ADD A,#-129\n", "does not fit")
    _asm_rejects("LDI A,#256\n", "does not fit")
    _asm_rejects("LDI A,#1<<-1\n", "cannot evaluate")         # was a Python ValueError
    _asm_rejects("X1 EQU 1>>-3\nHLT\n", "cannot evaluate")
    _asm_rejects("DB 1<<-1\n", "cannot evaluate")
    # a huge shift count is refused before shifting (1<<100000000000 tried to build a 12.5 GB integer)
    _asm_rejects("DW 1<<100000000000\n", "cannot evaluate", "shift count 100000000000 is not 0-63")
    _asm_rejects("X2 EQU 1<<64\nHLT\n", "shift count 64 is not 0-63")
    _asm_rejects("DB 5>>100000000000\n", "shift count")
    mem, _, _ = cpu.assemble("DW (1<<63)>>56 | 0x1200\n")                  # 63 is the largest count
    assert mem[0] == 0x80 and mem[1] == 0x12



def test_bad_input_is_an_error_not_a_crash():
    # 2026-12-08 probing and fuzzing: these raised IndexError, IsADirectoryError or RecursionError
    for src, needle in (("INCR\n", "INCR needs a register"), ("DECR \n", "DECR needs a register"),
                        ("BHI\n", "BHI needs a target"), ("BLS \n", "BLS needs a target"), ("DS\n", "DS needs a size"),
                        ("INCLUDE\n", "INCLUDE needs a file name"), ('INCLUDE ""\n', "INCLUDE needs a file name"),
                        ("INCLUDE tests\n", "INCLUDE file not found")):
        _asm_rejects(src, needle)
    _asm_rejects("DB " + "(" * 300 + "1" + ")" * 300 + "\n", "nested too deeply")
    _asm_rejects("DB " + "-" * 2000 + "1\n", "nested too deeply")
    mem, _, _ = cpu.assemble("DB " + "(" * 40 + "0x12" + ")" * 40 + "\n")     # ordinary nesting still works
    assert mem[0] == 0x12
    # debugger: a bad command is reported and the session goes on; addresses wrap at 0xFFFF like the PC
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import disasm as D
    dbg = D.Debugger(str(Path(__file__).resolve().parent / "sample_loop.asm"))
    import contextlib, io
    for line, msg in (("b nosuch", "not a number or label: nosuch"), ("m", "m needs an argument"),
                      ("w 0x12345", "outside 0x0000-0xFFFF")):
        with contextlib.redirect_stdout(io.StringIO()):
            ok = dbg.command(line) is True
        assert ok and msg in dbg.out[-1], (line, dbg.out[-1:])
    assert [s[:4] for s in D.disasm_range(dbg.cpu.mem, 0xFFFE, 2)] == ["FFFE", "0000"]
    assert dbg.command("q") is False


def test_asm_macro_page_cross_names_the_macro():
    e = _asm_rejects("ORG 0x00FC\nBHI 0x0104\n", "BHI macro", "'BHI 0x0104'", "branch BHI crosses page (from 00FC to 0100)")
    assert "__hs" not in e, e
    e = _asm_rejects("ORG 0x01FC\nBEQF far\nORG 0x0300\nfar: HLT\n", "BEQF macro", "'BEQF far'")
    assert "__lb" not in e and e.startswith("line 2: branch BEQF crosses page (from 01FC to 0204)"), e
    _asm_rejects("ORG 0x00FC\nCMP A,#3\nBHI 0x0010\n", "branch 0x0010 crosses page")   # user target: named as written


def test_asm_macro_address_range_and_even_target():
    # LDP / JMPF / long branches used hi() / lo() of their operand, which wrapped silently: JMPF 0x18000 jumped
    # to 0x8000, LDP X,#-1 loaded 0xFFFF; and JMPF / BRAF / BxxF took an odd target (odd fetch at run time)
    _asm_rejects("LDP X,#0x12345\n", "address 0x12345 outside 0x0000-0xFFFF")
    _asm_rejects("LDP Y,#-1\n", "outside 0x0000-0xFFFF")
    _asm_rejects("JMPF 0x18000\n", "outside 0x0000-0xFFFF")
    _asm_rejects("BEQF 0x10000\n", "outside 0x0000-0xFFFF")
    _asm_rejects("JMPF 0x1001\n", "jump target 0x1001 is odd")
    _asm_rejects("BRAF 3\n", "jump target 0x0003 is odd")
    _asm_rejects("BNEF 0x0101\n", "is odd")
    assert cpu.assemble("LDP Y,#0x1001\n")[0] == {0: 0x0F, 1: 0x10, 2: 0x0E, 3: 0x01}   # a data address may be odd
    assert cpu.assemble("JMPF 0xFFFE\n")[0] == {0: 0x0D, 1: 0xFF, 2: 0x0C, 3: 0xFE, 4: 0x18, 5: 0x00}


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if fails else 0)
