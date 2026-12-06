"""Part library for the netlists in this folder: pinouts and logic models.

Every pinout below was checked against the manufacturer's datasheet in tests/datasheets/ (2026-12-05):
TI SN74HC00/02/04/08/10/32/74/86/138/139/151/153/157/161/193/245/574, TI CD74HC283, Microchip SST39SF010A
(32-pin PDIP, Figure 4), Chiplus CS18LV02565 (28L PDIP, page 2); 2026-12-06: TI SN74HC21 (SCLS087F),
SN74HC125 (SCLS104F), SN74HC273 (SCLS136F), SN74HCT245 (SCLS020H); TI SN74HC11 (SCLS084E), SN74HC14
(SCLS085L), SN74HC165 (SCLS116H) for the video card (DL-022). Pin names follow the datasheet, with
0-based bit names (D0..D7) where the datasheet counts 1D..8D; the comment on each part gives the mapping.

The SST39SF010A on the order is the PLCC32 part on a PLCC32-to-DIP32 adapter (CONNFLY). The pin numbers
here are the 32-pin PDIP numbers, i.e. the adapter's DIP side. That the adapter follows the JEDEC PDIP
pinout is an assumption: check one adapter with a continuity tester before wiring.

Logic values: 0, 1, Z (high impedance) = 2, X (unknown) = 3.
"""

Z, X = 2, 3

# ------------------------------------------------------------------ multi-unit packages (gates)
# unit = tuple of pin numbers in the order (inputs..., output) or as noted.
QUAD2 = [(1, 2, 3), (4, 5, 6), (9, 10, 8), (12, 13, 11)]           # 00, 08, 32, 86: A, B, Y
QUAD2_02 = [(2, 3, 1), (5, 6, 4), (8, 9, 10), (11, 12, 13)]         # 02: A, B, Y
HEX1 = [(1, 2), (3, 4), (5, 6), (9, 8), (11, 10), (13, 12)]          # 04: A, Y
TRI3 = [(1, 2, 13, 12), (3, 4, 5, 6), (9, 10, 11, 8)]               # 10: A, B, C, Y (SCLS083E pin table)
DUAL4 = [(1, 2, 4, 5, 6), (9, 10, 12, 13, 8)]                       # 21: A, B, C, D, Y (SCLS087F; 3, 11 NC)
QUAD125 = [(1, 2, 3), (4, 5, 6), (10, 9, 8), (13, 12, 11)]          # 125: /OE, A, Y (SCLS104F)

PARTS = {
    # name: dict(pins={num: pin_name}, vcc=, gnd=, desc=, ds=datasheet file)
    "74HC00": dict(npins=14, vcc=14, gnd=7, units=QUAD2, fn="nand", desc="quad 2-input NAND", ds="sn74hc00"),
    "74HC02": dict(npins=14, vcc=14, gnd=7, units=QUAD2_02, fn="nor", desc="quad 2-input NOR", ds="sn74hc02"),
    "74HC04": dict(npins=14, vcc=14, gnd=7, units=HEX1, fn="inv", desc="hex inverter", ds="sn74hc04"),
    "74HC10": dict(npins=14, vcc=14, gnd=7, units=TRI3, fn="nand3", desc="triple 3-input NAND", ds="sn74hc10"),
    "74HC11": dict(npins=14, vcc=14, gnd=7, units=TRI3, fn="and3", desc="triple 3-input AND (SN74HC11N)", ds="sn74hc11"),
    "74HC14": dict(npins=14, vcc=14, gnd=7, units=HEX1, fn="inv", desc="hex Schmitt-trigger inverter", ds="sn74hc14"),
    "74HC08": dict(npins=14, vcc=14, gnd=7, units=QUAD2, fn="and", desc="quad 2-input AND (SN74HC08N)", ds="sn74hc08"),
    "74HC21": dict(npins=14, vcc=14, gnd=7, units=DUAL4, fn="and4", desc="dual 4-input AND (SN74HC21N)", ds="sn74hc21"),
    "74HC125": dict(npins=14, vcc=14, gnd=7, units=QUAD125, desc="quad buffer, 3-state, /OE per gate",
                    ds="sn74hc125"),
    "74HC32": dict(npins=14, vcc=14, gnd=7, units=QUAD2, fn="or", desc="quad 2-input OR", ds="sn74hc32"),
    "74HC86": dict(npins=14, vcc=14, gnd=7, units=QUAD2, fn="xor", desc="quad 2-input XOR", ds="sn74hc86"),
    # 74: unit = (CLR, D, CLK, PRE, Q, nQ)
    "74HC74": dict(npins=14, vcc=14, gnd=7, units=[(1, 2, 3, 4, 5, 6), (13, 12, 11, 10, 9, 8)],
                   desc="dual D flip-flop, preset and clear", ds="sn74hc74"),
    # 139: unit = (G, A, B, Y0, Y1, Y2, Y3)
    "74HC139": dict(npins=16, vcc=16, gnd=8, units=[(1, 2, 3, 4, 5, 6, 7), (15, 14, 13, 12, 11, 10, 9)],
                    desc="dual 2-to-4 decoder", ds="sn74hc139"),
    # 153: shared select A (14, LSB) and B (2); unit = (G, C0, C1, C2, C3, Y)
    "74HC153": dict(npins=16, vcc=16, gnd=8, shared=(14, 2), units=[(1, 6, 5, 4, 3, 7), (15, 10, 11, 12, 13, 9)],
                    desc="dual 4-to-1 multiplexer", ds="sn74hc153"),
    # 157: shared select A/B (1, low = A) and G (15); unit = (A, B, Y)
    "74HC157": dict(npins=16, vcc=16, gnd=8, shared=(1, 15), units=[(2, 3, 4), (5, 6, 7), (11, 10, 9), (14, 13, 12)],
                    desc="quad 2-to-1 multiplexer", ds="sn74hc157"),
    # single-unit parts: pins by name
    "74HC138": dict(npins=16, vcc=16, gnd=8, desc="3-to-8 decoder", ds="sn74hc138",
                    pins={"A": 1, "B": 2, "C": 3, "G2A": 4, "G2B": 5, "G1": 6, "Y7": 7, "Y6": 9, "Y5": 10,
                          "Y4": 11, "Y3": 12, "Y2": 13, "Y1": 14, "Y0": 15}),
    "74HC151": dict(npins=16, vcc=16, gnd=8, desc="8-to-1 multiplexer", ds="sn74hc151",
                    pins={"D3": 1, "D2": 2, "D1": 3, "D0": 4, "Y": 5, "W": 6, "G": 7, "C": 9, "B": 10, "A": 11,
                          "D7": 12, "D6": 13, "D5": 14, "D4": 15}),
    # 165: A..H -> P0..P7 (H = P7 is the first bit out on QH after a load); QH pin 9, /QH pin 7
    "74HC165": dict(npins=16, vcc=16, gnd=8, desc="8-bit parallel-load shift register (async load)", ds="sn74hc165",
                    pins={"SHLD": 1, "CLK": 2, "P4": 3, "P5": 4, "P6": 5, "P7": 6, "nQH": 7, "QH": 9, "SER": 10,
                          "P0": 11, "P1": 12, "P2": 13, "P3": 14, "CLKINH": 15}),
    # 161: QA..QD -> Q0..Q3, A..D -> D0..D3
    "74HC161": dict(npins=16, vcc=16, gnd=8, desc="4-bit synchronous counter (async clear)", ds="sn74hc161",
                    pins={"CLR": 1, "CLK": 2, "D0": 3, "D1": 4, "D2": 5, "D3": 6, "ENP": 7, "LOAD": 9, "ENT": 10,
                          "Q3": 11, "Q2": 12, "Q1": 13, "Q0": 14, "RCO": 15}),
    # 193: QA..QD -> Q0..Q3, A..D -> D0..D3. CLR is active HIGH. LOAD is asynchronous.
    "74HC193": dict(npins=16, vcc=16, gnd=8, desc="4-bit up/down counter (async load, active-high clear)",
                    ds="sn74hc193",
                    pins={"D1": 1, "Q1": 2, "Q0": 3, "DOWN": 4, "UP": 5, "Q2": 6, "Q3": 7, "D3": 9, "D2": 10,
                          "LOAD": 11, "CO": 12, "BO": 13, "CLR": 14, "D0": 15}),
    # 283 (CD74HC283 naming A0..A3, B0..B3, S0..S3)
    "74HC283": dict(npins=16, vcc=16, gnd=8, desc="4-bit binary full adder (CD74HC283)", ds="cd74hc283",
                    pins={"S1": 1, "B1": 2, "A1": 3, "S0": 4, "A0": 5, "B0": 6, "CIN": 7, "COUT": 9, "S3": 10,
                          "B3": 11, "A3": 12, "S2": 13, "A2": 14, "B2": 15}),
    # 574: 1D..8D -> D0..D7, 1Q..8Q -> Q0..Q7
    "74HC574": dict(npins=20, vcc=20, gnd=10, desc="octal D flip-flop, 3-state", ds="sn74hc574",
                    pins=dict({"OE": 1, "CLK": 11}, **{f"D{i}": 2 + i for i in range(8)},
                              **{f"Q{i}": 19 - i for i in range(8)})),
    # 245: A1..A8 -> A0..A7, B1..B8 -> B0..B7; DIR high = A to B
    "74HC245": dict(npins=20, vcc=20, gnd=10, desc="octal bus transceiver, 3-state", ds="sn74hc245",
                    pins=dict({"DIR": 1, "OE": 19}, **{f"A{i}": 2 + i for i in range(8)},
                              **{f"B{i}": 18 - i for i in range(8)})),
    "SST39SF010A": dict(npins=32, vcc=32, gnd=16, desc="128K x 8 flash, 55 ns (PLCC32 on DIP32 adapter)",
                        ds="sst39sf010a",
                        pins=dict({"A16": 2, "A15": 3, "A12": 4, "A7": 5, "A6": 6, "A5": 7, "A4": 8, "A3": 9,
                                   "A2": 10, "A1": 11, "A0": 12, "DQ0": 13, "DQ1": 14, "DQ2": 15, "DQ3": 17,
                                   "DQ4": 18, "DQ5": 19, "DQ6": 20, "DQ7": 21, "CE": 22, "A10": 23, "OE": 24,
                                   "A11": 25, "A9": 26, "A8": 27, "A13": 28, "A14": 29, "WE": 31},
                                  NC1=1, NC30=30)),
    # 273: 1D..8D -> D0..D7, 1Q..8Q -> Q0..Q7, CLR active low (no output enable)
    "74HC273": dict(npins=20, vcc=20, gnd=10, desc="octal D flip-flop with clear", ds="sn74hc273",
                    pins={"CLR": 1, "Q0": 2, "D0": 3, "D1": 4, "Q1": 5, "Q2": 6, "D2": 7, "D3": 8, "Q3": 9,
                          "CLK": 11, "Q4": 12, "D4": 13, "D5": 14, "Q5": 15, "Q6": 16, "D6": 17, "D7": 18, "Q7": 19}),
    # SN74HCT245D (SO20) on the SOP20 adapter of the order; pin numbers = SO20 pins (that the adapter's header
    # keeps the SO numbering is an assumption: check one adapter with a continuity tester before wiring)
    "74HCT245": dict(npins=20, vcc=20, gnd=10, desc="octal bus transceiver, TTL-level inputs (SO20 on adapter)",
                     ds="sn74hct245",
                     pins=dict({"DIR": 1, "OE": 19}, **{f"A{i}": 2 + i for i in range(8)},
                               **{f"B{i}": 18 - i for i in range(8)})),
    "CS18LV02565": dict(npins=28, vcc=28, gnd=14, desc="32K x 8 SRAM, 70 ns", ds="cs18lv02565",
                        pins={"A14": 1, "A12": 2, "A7": 3, "A6": 4, "A5": 5, "A4": 6, "A3": 7, "A2": 8, "A1": 9,
                              "A0": 10, "DQ0": 11, "DQ1": 12, "DQ2": 13, "DQ3": 15, "DQ4": 16, "DQ5": 17,
                              "DQ6": 18, "DQ7": 19, "CE": 20, "A10": 21, "OE": 22, "A11": 23, "A9": 24, "A8": 25,
                              "A13": 26, "WE": 27}),
    # passives (no model): bussed SIP 9 pins, pin 1 = common
    "SIP9_10K": dict(npins=9, desc="SIP 9x103J 10k bussed (pin 1 common)", passive=True),
    "SIP9_1K": dict(npins=9, desc="SIP 9x102J 1k bussed (pin 1 common)", passive=True),
    "R10K": dict(npins=2, desc="resistor 10k 1/4 W", passive=True),
    "R1K": dict(npins=2, desc="resistor 1k 1/4 W", passive=True),
    "R1K5": dict(npins=2, desc="resistor 1.5k 1/4 W", passive=True),
    "R3K3": dict(npins=2, desc="resistor 3.3k 1/4 W", passive=True),
    "R820": dict(npins=2, desc="resistor 820R 1/4 W", passive=True),
    "R680": dict(npins=2, desc="resistor 680R 1/4 W", passive=True),
    "R1K3": dict(npins=2, desc="resistor 1.3k 1/4 W", passive=True),
    "TOGGLE": dict(npins=3, desc="toggle switch MTS-102 (SPDT, pin 2 common)", passive=True),
    "HDR": dict(npins=0, desc="connector to an off-board module (pins named by signal)", passive=True),
    "LED3_R": dict(npins=2, desc="LED 3 mm red (pin 1 anode, pin 2 cathode)", passive=True),
    "LED3_G": dict(npins=2, desc="LED 3 mm green (pin 1 anode, pin 2 cathode)", passive=True),
    "LED3_Y": dict(npins=2, desc="LED 3 mm yellow (pin 1 anode, pin 2 cathode)", passive=True),
}

# input / output / tri-state classification per pin name, for the static checks
OUTPUTS_3STATE = {"74HC574": {f"Q{i}" for i in range(8)}, "74HC245": {f"B{i}" for i in range(8)},
                  "74HCT245": {f"B{i}" for i in range(8)},
                  "SST39SF010A": {f"DQ{i}" for i in range(8)}, "CS18LV02565": {f"DQ{i}" for i in range(8)}}
OUTPUTS = {"74HC138": {f"Y{i}" for i in range(8)}, "74HC151": {"Y", "W"},
           "74HC161": {"Q0", "Q1", "Q2", "Q3", "RCO"}, "74HC193": {"Q0", "Q1", "Q2", "Q3", "CO", "BO"},
           "74HC283": {"S0", "S1", "S2", "S3", "COUT"},
           "74HC165": {"QH", "nQH"}, "74HC273": {f"Q{i}" for i in range(8)}}
NO_CONNECT = {"SST39SF010A": {"NC1", "NC30"}, "74HC21": {"NC3", "NC11"}}


def unit_roles(ptype):
    """Role names of the pins of one unit, in the unit tuple order."""
    fn = PARTS[ptype].get("fn")
    if fn in ("nand", "nor", "and", "or", "xor"):
        return ("A", "B", "Y")
    if fn == "inv":
        return ("A", "Y")
    if fn in ("nand3", "and3"):
        return ("A", "B", "C", "Y")
    if fn == "and4":
        return ("A", "B", "C", "D", "Y")
    return {"74HC74": ("CLR", "D", "CLK", "PRE", "Q", "nQ"),
            "74HC139": ("G", "A", "B", "Y0", "Y1", "Y2", "Y3"),
            "74HC153": ("G", "C0", "C1", "C2", "C3", "Y"),
            "74HC157": ("A", "B", "Y"),
            "74HC125": ("OE", "A", "Y")}[ptype]


UNIT_OUTPUT_ROLES = {"Y", "Q", "nQ", "Y0", "Y1", "Y2", "Y3"}


def pin_names(ptype):
    """{pin number: pin name} for the whole package (unit pins named u<k>.<role>)."""
    p = PARTS[ptype]
    out = {}
    if "units" in p:
        roles = unit_roles(ptype)
        for k, u in enumerate(p["units"]):
            for r, n in zip(roles, u):
                out[n] = f"u{k}.{r}"
        if ptype == "74HC21":
            out.update({3: "NC3", 11: "NC11"})
        if "shared" in p:
            names = {"74HC153": ("A", "B"), "74HC157": ("S", "G")}[ptype]
            for nm, n in zip(names, p["shared"]):
                out[n] = nm
    elif "pins" in p:
        out = {v: k for k, v in p["pins"].items()}
    if "vcc" in p:
        out[p["vcc"]] = "VCC"
        out[p["gnd"]] = "GND"
    return out


def is_output(ptype, name):
    if name.startswith("u") and "." in name:
        return name.split(".", 1)[1] in UNIT_OUTPUT_ROLES
    return name in OUTPUTS_3STATE.get(ptype, ()) or name in OUTPUTS.get(ptype, ())


def is_3state(ptype, name):
    return name in OUTPUTS_3STATE.get(ptype, ()) or (ptype == "74HC125" and name.endswith(".Y"))
