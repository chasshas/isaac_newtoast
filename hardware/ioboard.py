"""I/O board netlist for the first machine, exhibition 1 (DL-020, accepted 2026-12-07; DL-032): ESP32 link, STATUS, keyboard,
joysticks, beeper and tone generator.

Source of truth for the I/O board wiring. `python3 hardware/check_io.py` simulates it on its own and together
with the CPU board netlist (hardware/cpu.py); `python3 hardware/report.py` writes the wire list and parts count.

Spec followed: DL-002 (latch-and-flag ESP32 interface, keyboard matrix, level shifting), DL-005 (JOY, SOUND),
DL-006 (JOY2, tone generator, mute toggle), DL-007 (port map and bits), DL-013 (STATUS b4 VBUSY, b7 BUSY, the
ESP32 snoops the video ports), DL-016 / DL-018 (port strobes from the CPU board: write strobes nPW0-15 rise at
the step edge with the data valid and held through the hold step; read selects nPR0-7 serve ports k and k + 8),
DL-019 (CLK from the clock module; OSC and the OSC / 256 enable DIV_RCO1 offered to the tone generator),
DL-032 (SOUND b1 = tone on, cleared by RESET).

| Port | Dir | Strobe | Parts | Function |
|---|---|---|---|---|
| 0x0-0x6 | W | nPW0-6 | 74HC273 x2, 74HC21, 74HC08, 74HC74 | ESP32 TX latch: data byte + port number (AB2-AB0), sets TXBUSY |
| 0x6 DDATA | R | nPR6 | 74HCT245 + 74HC574 | ESP32 RX byte (latched when the ESP32 pulls nRXSET low); a read clears RXRDY at the end of the step |
| 0x7 STATUS | R | nPR7 | 74HC574 | b0 TXBUSY b1 RXRDY b2 VBLANK b3 ERR b4 VBUSY b5 b6 0 b7 BUSY, sampled at every step edge (CLK) |
| 0x8 KROW | W | nPW8 | 74HC574 + 74HC125 x2 | keyboard rows; a 0 bit pulls its row low, a 1 bit leaves it open (no row diodes) |
| 0x9 KCOL | R | nPR1 | 74HC245 | keyboard columns, 10k pull-ups, active low |
| 0xA JOY | R | nPR2 | 74HC245 | b0 up b1 down b2 left b3 right b4 fire, active low, b5-b7 read 1 |
| 0xB SOUND | W | nPW11 | 74HC74 (both halves) | b0 beeper, b1 tone on (DL-032); both cleared by RESET |
| 0xC TONE | W | nPW12 | 74HC574 + 74HC161 x3 + 74HC00 | f = 15625 / (2 (256 - N)) Hz, from OSC with the DIV_RCO1 enable; sounds only while SOUND b1 = 1 |
| 0xD JOY2 | R | nPR5 | 74HC245 | as JOY |

ESP32 link (DL-002 bus-timing rule: the ESP32 is never in a bus cycle):
- Every CPU write to ports 0-6 lands in the TX latch (byte + port number) and sets TXBUSY. That includes the
  video ports 0-3, so the ESP32 sees every video write for the Pico 2 W mirror (DL-004, DL-013); software already
  waits for b7 BUSY = TXBUSY OR VBUSY before each of those writes (DL-013). The ESP32 reads the latch and pulses
  nTXACK low, which clears TXBUSY.
- ESP32 -> CPU byte: the ESP32 waits for RXRDY = 0, puts the byte on RXD0-7, then pulses nRXSET low. The falling
  edge latches the byte into the DDATA 574 and the low level sets RXRDY (74HC74 /PRE). A CPU read of DDATA clears
  RXRDY at the end of that step (D input sampled with CLK, so a glitch of the read select cannot pop a byte; every
  port read is a single step in the microcode, so one read clears once).
- Levels: 5 V -> ESP32 through 1k / 1.5k dividers (3.0 V); ESP32 -> 5 V through two always-enabled 74HCT245s
  (TTL input levels: VIH 2.0 V at VCC 4.5 V, SN74HCT245 datasheet). The ESP32-S3 input and output levels are not
  from a saved datasheet: UNVERIFIED.
- ESP32 not plugged in: 3.3k resistors hold nTXACK low (TXBUSY never sets, so BUSY follows VBUSY and the machine
  runs without the ESP32), nRXSET high, ERR low and RXD0-7 low (no floating HCT inputs). nRXSET is held high by a
  3.3k / 3.3k divider (idle VCC / 2, above the HCT VIH), not a pull-up to 5 V alone, so no ESP32 pin is pulled
  above 3.3 V (DL-035, PROPOSED change to DL-020).
- ESP32 firmware, nTXACK (DL-035, PROPOSED change to DL-020): the low pulse is 25 ns to 500 ns at the ESP32 pin,
  sent with interrupts masked. TXBUSY is cleared by the level, so a CPU write while nTXACK is still low is lost; the
  fastest poll-and-write loop writes 1250 ns after the STATUS sample that saw BUSY clear (bound 1191 ns with the
  HCT245 / HC08 release delay and the 74HC74 /CLR setup; `hardware/check_io.py` section 4).

Not in this netlist: the ESP32-S3 board, the keypads and the joystick buttons, the LM386 module, the piezo and its
NPN stage; their nets are off-board (externals). Status: PROPOSED (not reviewed by the owner, not built).
"""
from netlist import Design

V, G = "VCC", "GND"
DB = [f"DB{i}" for i in range(8)]
MODULES = ["io_esp", "io_status", "io_keys", "io_sound"]

# I/O connector inputs: name -> board that drives it (checked by check_io.py against cpu.py and clock.py)
INPUTS = dict({n: "cpu" for n in DB + ["AB0", "AB1", "AB2", "RESET"]},
              **{f"nPW{k}": "cpu" for k in (0, 1, 2, 3, 4, 5, 6, 8, 11, 12)},
              **{f"nPR{k}": "cpu" for k in (1, 2, 5, 6, 7)},
              CLK="clock", OSC="clock", DIV_RCO1="clock", VBLANK="video", VBUSY="video")


def res(d, part, a, b, label):
    """A single resistor between nets a and b."""
    r = d.chip(part, label)
    d.connect(r, "1", a)
    d.connect(r, "2", b)
    return r


def build(d=None):
    """Add the I/O board to design `d` (a new Design if None)."""
    if d is None:
        d = Design("I/O board")
        d.order = list(MODULES)
    else:
        d.order = list(getattr(d, "order", [])) + MODULES

    # ================================================================ ESP32 link
    d.module = "io_esp"
    d.inv("RESET", out="nRST_IO", label="RESET inverted (flag clears)")
    d.and4("nPW0", "nPW1", "nPW2", "nPW3", out="nPW03", label="write to a video port (0-3)")
    d.and4("nPW4", "nPW5", "nPW6", V, out="nPW46", label="write to an ESP32 port (4-6)")
    d.and_("nPW03", "nPW46", out="nTXW", label="write to ports 0-6 (rising edge: data valid, held in the hold step)")
    txd = d.chip("74HC273", "ESP32 TX latch: data byte", CLR=V, CLK="nTXW")
    d.bus(txd, "D", DB)
    d.bus(txd, "Q", [f"TXD{i}" for i in range(8)])
    txi = d.chip("74HC273", "ESP32 TX latch: port number (AB2-AB0)", CLR=V, CLK="nTXW",
                 D0="AB0", D1="AB1", D2="AB2", Q0="TXID0", Q1="TXID1", Q2="TXID2")
    for i in range(3, 8):
        d.connect(txi, f"D{i}", G)
    d.and_("nTXACK", "nRST_IO", out="nTXBUSY_CLR", label="TXBUSY clear: ESP32 ack or reset")
    d.ff(V, "nTXW", q="TXBUSY", clr="nTXBUSY_CLR", label="TXBUSY (set by a write to ports 0-6)")
    # ESP32 -> 5 V: two always-enabled HCT245s (A = ESP32 side, B = 5 V side)
    rxs = d.chip("74HCT245", "ESP32 RX byte -> 5 V (always enabled)", DIR=V, OE=G)
    d.bus(rxs, "A", [f"RXD{i}" for i in range(8)])
    d.bus(rxs, "B", [f"RXB{i}" for i in range(8)])
    fls = d.chip("74HCT245", "ESP32 flags -> 5 V (always enabled)", DIR=V, OE=G,
                 A0="nTXACK_3V", A1="nRXSET_3V", A2="ERR_3V", B0="nTXACK", B1="nRXSET", B2="ERR")
    for i in range(3, 8):
        d.connect(fls, f"A{i}", G)
    d.inv("nRXSET", out="RXSET", label="RX byte latch clock (falling edge of nRXSET)")
    rx = d.chip("74HC574", "DDATA: ESP32 byte -> data bus", CLK="RXSET", OE="nPR6")
    d.bus(rx, "D", [f"RXB{i}" for i in range(8)])
    d.bus(rx, "Q", DB)
    d.and_("RXRDY", "nPR6", out="D_RXRDY", label="RXRDY stays unless DDATA is read in this step")
    d.ff("D_RXRDY", "CLK", q="RXRDY", pre="nRXSET", clr="nRST_IO",
         label="RXRDY (set by the ESP32, cleared at the end of a DDATA read step)")
    res(d, "R3K3", "nTXACK_3V", G, "nTXACK pull-down (ESP32 absent: TXBUSY held clear)")
    res(d, "R3K3", "nRXSET_3V", V, "nRXSET pull-up (ESP32 absent: inactive)")
    # DL-035 (PROPOSED change to DL-020): a 3.3k pull-down with the pull-up makes a divider, so the ESP32 pin is
    # never pulled above its 3.3 V supply; idle VCC / 2 (>= 2.14 V at VCC 4.5 V, 5 % resistors) is above the
    # 74HCT245 VIH of 2.0 V (SN74HCT245 datasheet), so nRXSET stays inactive with the ESP32 absent
    res(d, "R3K3", "nRXSET_3V", G, "nRXSET pull-down (divider with the pull-up: idle VCC / 2; DL-035, PROPOSED)")
    res(d, "R3K3", "ERR_3V", G, "ERR pull-down (ESP32 absent: no error)")
    for i in range(8):
        res(d, "R3K3", f"RXD{i}", G, f"RXD{i} pull-down (ESP32 absent: no floating HCT input)")
    esp = d.chip("HDR", "ESP32-S3 board (GPIO assignment in the firmware; board pinout UNVERIFIED)")
    for n in [f"TXD{i}" for i in range(8)] + ["TXID0", "TXID1", "TXID2", "TXBUSY", "RXRDY"]:
        e = f"{n}_ESP"
        res(d, "R1K", n, e, f"divider top: {n} -> ESP32")
        res(d, "R1K5", e, G, f"divider bottom: {n} -> ESP32")
        d.connect(esp, e, e)
        d.external(e, f"to an ESP32 GPIO input: {n} through the 1k / 1.5k divider (3.0 V high)")
    for n in [f"RXD{i}" for i in range(8)] + ["nTXACK_3V", "nRXSET_3V", "ERR_3V"]:
        d.connect(esp, n, n)
        d.external(n, "from an ESP32 GPIO output (3.3 V)")
    d.connect(esp, "GND", G)

    # ================================================================ STATUS
    d.module = "io_status"
    d.or_("TXBUSY", "VBUSY", out="BUSY", label="STATUS b7 BUSY = TXBUSY OR VBUSY (DL-013)")
    st = d.chip("74HC574", "STATUS (sampled at every step edge)", OE="nPR7", CLK="CLK",
                D0="TXBUSY", D1="RXRDY", D2="VBLANK", D3="ERR", D4="VBUSY", D5=G, D6=G, D7="BUSY")
    d.bus(st, "Q", DB)

    # ================================================================ keyboard and joysticks
    d.module = "io_keys"
    krow = d.chip("74HC574", "KROW (keyboard row latch)", OE=G, CLK="nPW8")
    d.bus(krow, "D", DB)
    d.bus(krow, "Q", [f"KRQ{i}" for i in range(8)])
    for i in range(8):
        # 125 gate with its input tied low: drives the row low while the latch bit is 0, open while it is 1,
        # so two keys in one column never connect a low row to a high one (DL-002 row diodes replaced)
        d.buf125(f"KRQ{i}", G, f"KROW{i}", label=f"keyboard row {i} driver (low or open)")
        d.external(f"KROW{i}", "keyboard matrix row (keypad pin)")
    kcol = d.chip("74HC245", "KCOL -> data bus", DIR=V, OE="nPR1")
    d.bus(kcol, "A", [f"KCOL{i}" for i in range(8)])
    d.bus(kcol, "B", DB)
    for i in range(8):
        d.pull(f"KCOL{i}", "up", "keyboard column pull-up")
        d.external(f"KCOL{i}", "keyboard matrix column (keypad pin; a pressed key joins it to a row)")
    for name, oe in (("JOY", "nPR2"), ("JOY2", "nPR5")):
        btn = [f"{name}_{b}" for b in ("UP", "DOWN", "LEFT", "RIGHT", "FIRE")]
        j = d.chip("74HC245", f"{name} -> data bus", DIR=V, OE=oe)
        d.bus(j, "A", btn + [V, V, V])
        d.bus(j, "B", DB)
        for n in btn:
            d.pull(n, "up", f"{name} button pull-up")
            d.external(n, f"{name} panel button (to GND when pressed)")

    # ================================================================ sound and tone
    d.module = "io_sound"
    d.ff("DB0", "nPW11", q="SPK", clr="nRST_IO", label="SOUND b0: beeper (cleared by RESET)")
    # SOUND b1 = tone on (DL-032), the second half of the SOUND 74HC74; cleared by RESET, so the machine is silent
    # after reset. It holds the tone output counter cleared (asynchronous /CLR), so TONE stays 0 while it is 0.
    d.ff("DB1", "nPW11", q="TONE_EN", clr="nRST_IO", label="SOUND b1: tone on (cleared by RESET, DL-032)")
    tone = d.chip("74HC574", "TONE latch (reload value N)", OE=G, CLK="nPW12")
    d.bus(tone, "D", DB)
    d.bus(tone, "Q", [f"TN{i}" for i in range(8)])
    # Reload divider, clocked by OSC, counting on DIV_RCO1 (clock module: high for one OSC period in 256, so
    # 15625 ticks/s). Both stages take the tick on ENP; ENT of the high stage is the low stage's all-ones RCO, so
    # ALL1 (the high stage's RCO) is "counter = 255" and settles long before the tick. The reload is
    # NAND(ALL1, tick): the counter runs N .. 255 and reloads N, one reload every 256 - N ticks. Only the tick is
    # on the timed path (DL-020 timing row), and RCO glitches are harmless: everything is sampled at OSC edges.
    lo = d.chip("74HC161", "tone divider bits 0-3", CLR=V, CLK="OSC", ENP="DIV_RCO1", ENT=V, LOAD="nRELOAD",
                RCO="LO_ALL1")
    hi = d.chip("74HC161", "tone divider bits 4-7", CLR=V, CLK="OSC", ENP="DIV_RCO1", ENT="LO_ALL1", LOAD="nRELOAD",
                RCO="ALL1")
    for i in range(4):
        d.connect(lo, f"D{i}", f"TN{i}")
        d.connect(hi, f"D{i}", f"TN{4 + i}")
    d.nand("ALL1", "DIV_RCO1", out="nRELOAD", label="tone reload: divider at 255 on a tick")
    # Tone output: bit 0 of a third 161 counts once per reload on the same OSC edge (50 % duty). A 74HC74 clocked
    # by the carry would see the RCO glitch (SN74HC161 datasheet, application information).
    d.chip("74HC161", "tone output (bit 0 toggles at each reload; held clear while SOUND b1 = 0)", CLR="TONE_EN",
           CLK="OSC", ENP="DIV_RCO1", ENT="ALL1",
           LOAD=V, D0=G, D1=G, D2=G, D3=G, Q0="TONE")
    # analog: beeper and tone mixed into the LM386 module input; the MUTE toggle shorts it (DL-006)
    res(d, "R3K3", "SPK", "AUDIO", "mix resistor: beeper (level into the LM386 module UNVERIFIED)")
    res(d, "R3K3", "TONE", "AUDIO", "mix resistor: tone (level into the LM386 module UNVERIFIED)")
    mute = d.chip("TOGGLE", "MUTE toggle, control panel (closed = mute)")
    d.connect(mute, "2", G)
    d.connect(mute, "1", "AUDIO")
    amp = d.chip("HDR", "LM386 amplifier module input (on the 12-01 order)")
    d.connect(amp, "IN", "AUDIO")
    d.connect(amp, "GND", G)
    d.external("AUDIO", "LM386 module input (analog mix of SPK and TONE)")
    pz = d.chip("HDR", "piezo beeper NPN stage (on hand, DL-005)")
    d.connect(pz, "IN", "SPK")
    d.connect(pz, "GND", G)
    d.external("SPK", "piezo beeper NPN stage (DL-005)")
    return d


def design():
    d = build()
    for n, src in INPUTS.items():
        d.external(n, {"cpu": "I/O connector, from the CPU board", "clock": "from the clock module (DL-019)",
                       "video": "from the video card (not netlisted yet)"}[src])
    d.materialize_passives(sips=False)       # the CPU board takes every 10k SIP of the order
    problems = d.finalize(MODULES)
    return d, problems


if __name__ == "__main__":
    d, problems = design()
    ics = [c for c in d.chips if not c.ptype.startswith(("LED", "SIP", "R", "TOGGLE", "HDR"))]
    print(f"{len(ics)} ICs, {len(d.chips) - len(ics)} passives and connectors, {len(d.nets)} nets")
    for p in problems:
        print("  -", p)
