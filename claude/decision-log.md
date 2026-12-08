# MACROHARD Decision Log

Aliases assigned so far: **Isaac Newtoast** (ISA of the first machine, DL-009; change policy DL-010; instruction additions DL-011). Other components have no aliases yet and are referred to by function ("CPU board", "video board") until aliases are assigned. Registry: `claude/component-registry.md`.

---

## DL-001 — 2026-11-29 — First machine: baseline architecture

**Components:** first machine (alias TBD), CPU board (alias TBD), video board (alias TBD)

### Decided earlier (carried in as given)

**CPU**
- 8-bit data bus, 16-bit address space (memory-mapped ROM/RAM/IO; absolute addresses reached via address registers)
- 16-bit fixed-length instructions: 8-bit opcode + 8-bit operand
- 4 general-purpose 8-bit registers
- 2 address registers, 16-bit
- Flags, PC, SP: one each
- Interrupt support

**Video**
- Text mode and tile mode, 8x8 cells, user-definable glyphs/tiles
- Text mode is a special case of tile mode
- Character set: modified ASCII for TUI use
- Target: 320x240 color, VGA or parallel TFT output
- Clock independent of the CPU; dedicated VRAM

### Decided 2026-11-29

| Item | Decision |
|---|---|
| Register model | Accumulator A is separate from the 4 GPRs (5 x 8-bit data registers total) |
| SP width | 16-bit |
| Interrupts | Single maskable vector + NMI (rev 1) |
| Control unit | Microcoded |
| Clock | 4 MHz is the committed target; 8 MHz is a stretch goal |
| Font loading | CPU copies the font from system ROM into VRAM at boot (**phase-1 text card uses a font ROM instead, DL-004; restored by DL-006: font RAM loaded by the CPU**) |
| Color depth | Text: 1bpp + per-cell attribute (4-bit FG / 4-bit BG). Tile: 4bpp + 16-color palette. VRAM fetch-slot budget and VRAM split sized for 4bpp from rev 1, even if 4bpp is implemented later |
| TFT output | RGB-interface panel (HSYNC/VSYNC/DOTCLK/DE), sharing the raster pipeline with VGA. MCU/8080-interface panels rejected |

### Rationale
- **Separate A:** accumulator-style datapath (one ALU input fixed to A) keeps the datapath simple.
- **16-bit SP:** stack can live anywhere in RAM, with no page-boundary limit.
- **Single vector + NMI:** smallest interrupt controller. First interrupt client is expected to be video VBLANK.
- **Microcode at 4 MHz:** 250 ns cycle leaves comfortable margin for a 55/70 ns parallel flash (SST39SF010A grade) plus register and decode delays. Keep a microcode pipeline register in the design so 8 MHz (125 ns) stays reachable without a redesign.
- **CPU-loaded font:** fewer parts on the video board, and a fully custom font without hardware changes.
- **4bpp-sized slot budget:** at 320x240 (12.5875 MHz pixel clock), one 8-pixel tile = 635.6 ns. 4bpp + attribute = 6 video reads per tile, plus 2 CPU slots = 8 accesses, about 79 ns each. That is too tight for a single 55 ns SRAM with HC glue, so VRAM is split (map/attribute vs pattern) to read both in parallel. Sizing this now avoids breaking the interface contract later.
- **RGB-interface TFT:** same timing generator as VGA, so there is one raster pipeline.

### Rejected alternatives
- A as one of the 4 GPRs.
- 8-bit SP with a fixed stack page.
- Multi-vector interrupts (deferred, not ruled out for later revisions).
- Hardwired control.
- Font ROM on the video board (for the full card; accepted as a phase-1 limitation in DL-004).
- 1bpp/2bpp-only tile modes.
- MCU-interface (GRAM) TFT panels such as an ILI9341 in 8080 mode.

### Consequences / follow-ups
- Register-select field needs 3 bits (A, R0–R3, plus 3 spare codes).
- Boot sequence: the display stays blanked until the CPU has loaded the font and sets a display-enable bit. This needs a control register on the video board.
- System ROM must reserve 2 KB for the default 1bpp font (256 glyphs x 8 bytes).
- Reset, IRQ and NMI vector locations need to be fixed in the memory map.
- An RGB TFT panel probably needs 3.3 V logic, so level shifting is required. Panel candidates are still open.

---

## DL-002 — 2026-11-30 — First exhibition build (2026-12-07/08): scope, I/O coprocessor, port interface

**Components:** first machine (alias TBD), CPU board/modules (alias TBD), video board (alias TBD, deferred), I/O coprocessor (alias TBD, new), keyboard (alias TBD, new), clock module (alias TBD), power distribution board (alias TBD, new), PLCC ROM adapter (alias TBD, new), boot ROM/monitor (alias TBD)

### Context
Build window is two days (2026-12-07/08) after parts arrive, with about 88 person-hours, most builders new to soldering. Light prep is possible 2026-12-04/06. Fast (≤55 ns) DIP SRAM for VRAM and a 25.175 MHz oscillator are not available from the allowed domestic stores.

### Decided

| Item | Decision |
|---|---|
| Exhibition 1 scope | Discrete CPU + LED panel + I/O coprocessor (video + storage) + 64-key keyboard + variable clock |
| Build method | CPU modules on solderless breadboards (≈30 boards). Soldered on protoboard: PLCC ROM adapters (mandatory), power distribution board, keyboard base; LED panel optional |
| Discrete video board | Deferred to phase 2. DL-001 video decisions stand unchanged. **Superseded by DL-004: a reduced text-mode card is built for exhibition 1** |
| Interim video | ESP32-S3 (N16R8) + SPI TFT 240x320 rotated to 320x240, emulating the video board's CPU-facing interface. DL-001's rejection of MCU/GRAM panels still applies to the discrete video board. **Display output superseded by DL-003** |
| CPU-to-VRAM interface | **Port-based (resolves the DL-001 open item).** The same port interface is the contract for the future discrete video board |
| Storage | ESP32 internal flash used as block storage behind the same port interface. Boot ROM holds a loader/monitor; programs are loaded into and run from RAM. Programs are uploaded to the ESP32 from a PC (USB/Wi-Fi) |
| Bus-timing rule | The ESP32 is never in a bus-cycle critical path. CPU writes land in discrete latches (74HC574) with a busy flag (74HC74); CPU reads come from a 74HCT245 driven by the ESP32 plus discrete status flags. ESP32 side runs at its own pace |
| Level shifting | CPU→ESP32: latched 5 V outputs via resistor dividers. ESP32→CPU data: 74HCT245 (SO20 on adapter). ESP32→CPU single flags/IRQ: NPN transistor stage |
| Keyboard | 8x8 matrix built from four 4x4 membrane keypads, scanned by the CPU: output port (74HC574, one row low at a time, one diode per row) + input port (74HC245, 10 k pull-ups). 2-key rollover (Shift + key) supported |
| Clock | 4 MHz oscillator (fast) + NE555 variable clock (1 MΩ pot, two ranges: ≈0.7–480 Hz with 1 µF, ≈70 Hz–48 kHz with 10 nF; f ≈ 1.44/((R1+2R2)C), R1 = 1 kΩ) + single step. Glitch-free source switching with two 74HC74. **Note (2026-11-30):** the stated upper limits need R2 ≥ 1 kΩ, so a 1 kΩ resistor goes in series with the pot |
| Boot/microcode flash | SST39SF010A in PLCC32 (DIP -PHE variant is EOL). Only 7 available domestically: 5 used, 2 spare (**DL-004: 6 used, user buys spares; DL-006: back to 5 used, font ROM removed**) |
| Main RAM | CS18LV02565PCR70 (32K x 8, 70 ns DIP). Adequate at 4 MHz; not suitable for discrete VRAM (**for the 4bpp tile design; adequate for DL-004 text mode**) |

### PROPOSED I/O register map (offsets from IO_BASE; IO_BASE TBD in the memory map)

| Offset | Name | Dir | Owner | Function |
|---|---|---|---|---|
| +0x0 | VADDR_L | W | I/O coprocessor | VRAM address low |
| +0x1 | VADDR_H | W | I/O coprocessor | VRAM address high |
| +0x2 | VDATA | W | I/O coprocessor | VRAM data, address auto-increments |
| +0x3 | VCTRL | W | I/O coprocessor | b0 display enable, b1 text/tile mode, others reserved (**DL-006 proposes b2 palette mode**) |
| +0x4 | DCMD | W | I/O coprocessor | Storage command (read block, write block, list, …; codes TBD) |
| +0x5 | DARG | W | I/O coprocessor | Command argument bytes, written in sequence |
| +0x6 | DDATA | R/W | I/O coprocessor | Storage data byte stream |
| +0x7 | STATUS | R | discrete flags | b0 TXBUSY (last write not yet consumed), b1 RXRDY (byte waiting), b2 VBLANK, b3 ERR |
| +0x8 | KROW | W | keyboard | Row select, one row active-low |
| +0x9 | KCOL | R | keyboard | Column read, active-low |
| +0xA–0xF | — | — | — | Reserved (DL-005 proposes +0xA JOY, +0xB SOUND; DL-006 proposes +0xC TONE, +0xD JOY2) |

The CPU polls STATUS before each access to +0x0–0x6. A future discrete video board must implement +0x0–0x3 and the VBLANK bit identically. (DL-004 proposes adding b4 VBUSY.)

### Rationale
- **Breadboards:** about 40 h of labor vs about 56 h soldered (experienced rate), no soldering skill needed, and miswires are fixed in seconds during the two-day debug window. The exhibition runs at slow clocks, where breadboard contact quality is not a problem.
- **Interim ESP32 video:** removes about 43 ICs and the hardest timing-debug block, and removes the dependency on VRAM SRAM that must be imported. Keeping the same port contract means the CPU hardware and software do not change when the discrete video board arrives.
- **Port-based interface:** an MCU cannot answer within a memory-mapped bus cycle; a latch-and-flag port can be served at any pace.
- **ESP32 storage:** no extra parts, no reburning ROMs between demos, and it uses the read path the keyboard/terminal features need anyway.
- **Keypad matrix:** all 5 V discrete logic, two ICs, uses keypads already on hand, and enables English text input.
- **555 + pot clock:** fully discrete, visible to visitors, cheap; slow ranges make bus activity visible on the LED panel.
- **PLCC adapters:** PLCC32 through-hole sockets have a perimeter pin layout that shorts pins on a breadboard, so each ROM needs a soldered adapter to a 2-row header.

### Rejected alternatives
- Soldered protoboard build for exhibition 1 (time; novice soldering quality).
- Discrete video board in exhibition 1 (VRAM SRAM not domestic; timing-debug risk). (Revisited in DL-004 for a text-only card.)
- SST39SF flash written in-system as a disk (only 2 spare chips; still needs an external load path).
- Battery-backed SRAM as storage.
- DIP-switch input port (superseded by the keyboard).
- Encoder-driven clock generated by a microcontroller (deferred, not ruled out; would add a frequency readout).

### Consequences / follow-ups
- Fix IO_BASE, RAM/ROM ranges and the reset/IRQ/NMI vectors in the memory map; RAM must hold loaded programs.
- Verify how many free GPIOs the specific ESP32-S3 N16R8 board has (≈28 needed: 8 in, 8 out, 6–7 control, 6 SPI). If short, share the data lines bidirectionally. (DL-003 replaces the 6 TFT pins with a ≈4-pin link to the Pico 2 W.)
- Define the storage command set and block size.
- Partition the CPU into breadboard modules and fix the inter-module bus pinout before 2026-12-04.
- Verify each keypad's row/column pinout with a meter before wiring.
- Prep work 2026-12-04/06: PLCC adapters (≈4.5 h), Arduino ROM programmer, microcode burn, ESP32 firmware tested against an RPi Pico acting as a fake CPU bus, parts kitting, wire cutting.
- Candidate Claude Code tasks: netlist → per-module wire lists, ISA emulator + assembler, ESP32 coprocessor firmware, Arduino module tester, netlist-vs-order BOM diff on 2026-12-04.
- Order plan: "1차 예산안" tab of the order sheet (≈291,000 KRW incl. VAT). Phase-2 parts are bought later. (Updated by DL-003, DL-004, DL-006.)

---

## DL-003 — 2026-11-30 — Exhibition 1: HDMI display via Pico 2 W, full LED panel, more soldering

**Components:** I/O coprocessor (alias TBD), display renderer (alias TBD, new — RPi Pico 2 W), LED panel (alias TBD) and its LED stick boards (alias TBD, new), control panel (alias TBD, new), power supply (LRS-50-5, alias TBD)

### Context
The order has not been placed; it goes in on 2026-12-04 and the supplier says it will arrive before the build starts on 2026-12-07. More people can be recruited, 4–5 soldering irons can run at once, and the user wants more soldered parts and a stronger visitor experience. A larger TFT is not available, but an RPi Pico 2 W and HDMI monitors are. Visitor distance and unattended hours are unknown.

### Decided

| Item | Decision |
|---|---|
| Display output | RPi Pico 2 W renders 320x240 (doubled to 640x480) DVI on an HDMI monitor via RP2350 HSTX (GPIO12–19, ≈270 Ω series resistor per line, hand-made from a cut HDMI cable). **DL-004: now the spare/parallel display next to the discrete card** |
| Coprocessor split (option A) | ESP32-S3 stays the CPU-facing port device and storage. It forwards video commands to the Pico 2 W over SPI or UART (protocol TBD). The Pico never touches the 5 V bus |
| Port contract | Unchanged (DL-002 PROPOSED map, bus-timing rule, level shifting) |
| SPI TFT | Optional status display on the ESP32, no longer the main screen |
| LED panel | ~~Full size, ≈22 groups of 8, 5 mm~~ **Superseded by DL-004: LEDs placed directly in the circuit** |
| LED panel construction | ~~Soldered LED stick boards~~ **Superseded by DL-004** |
| LED current | 1 kΩ instead of 330 Ω: ≈2.9 mA per LED, ≈23 mA per 8 LEDs (abs max 70 mA through VCC/GND for SN74HC245 per TI SCLS131F). Still applies |
| Control panel | Soldered on the 120x180 protoboard: clock knob, toggle switches, step and reset buttons |
| Exhibition environment (assumed) | Visitors can touch it; long unattended runs. AC terminal cover on the LRS-50-5 is mandatory; acrylic over breadboards; only knob, step, keyboard and reset exposed; self-running demo program |
| Order | ~~rev 14: 363,853 KRW~~ see DL-004, DL-006 |

### Rationale
- **Option A over Pico-only:** HSTX takes 8 of the Pico 2 W's 26 GPIOs, leaving too few for the ≈22-pin port without sharing data lines bidirectionally. Keeping the ESP32 on the bus leaves the DL-002 design untouched and frees the ESP32's 6 TFT pins.
- **1 kΩ:** 330 Ω put 8 LEDs at ≈61 mA per 245, too close to the 70 mA absolute maximum.

### Rejected alternatives
- Pico 2 W replacing the ESP32 entirely (option B): GPIO shortage.
- Fully soldered CPU (DL-002 reasoning stands).

### Consequences / follow-ups
- Define the ESP32 → Pico 2 W link (SPI vs UART, command framing) and its pins on both boards.
- Build and test the HDMI cable against every candidate monitor before 2026-12-07 (needs no ordered parts).
- Pico 2 W silicon stepping unknown; irrelevant under option A (Pico is 3.3 V only), but do not wire it to 5 V signals.

---

## DL-004 — 2026-11-30 — Exhibition 1: discrete text-mode VGA card, LEDs in-circuit, Pico 2 W as spare

**Components:** video board (alias TBD) — phase-1 text card, display renderer (Pico 2 W, alias TBD), I/O coprocessor (alias TBD), CPU modules (alias TBD), font ROM image (alias TBD, new)

### Context
The full LED stick panel (DL-003) cost too much time and money for its value. The user would rather build a small discrete video card, will buy parts missing from the allowed stores, keeps the Pico 2 W HDMI board as a spare, and has monitors with VGA input.

### Decided

| Item | Decision |
|---|---|
| Video card scope (phase 1) | Discrete VGA, 640x480 timing, 320x240 pixels (doubled). Text mode only: 40x30 cells of 8x8, DL-001 attribute (4-bit FG / 4-bit BG, 16 colors, IRGB). Tile mode and 4bpp deferred. **DL-006: colors go through a palette (RGB332)** |
| Dot clock | OSC 25 MHz (DeviceMart) ÷2 = 12.5 MHz pixel clock; 25.175 MHz if the user finds one |
| VRAM | Two CS18LV02565PCR70 (70 ns) on a shared address: character plane + attribute plane. Address = row × 64 + column (11 bits, stride 64 avoids a multiplier) |
| Font | ~~8x8 font in one SST39SF010A (font ROM), addressed by {character code, scanline/2}. Phase-1 limitation vs DL-001 (no user-defined glyphs)~~ **Superseded by DL-006: font RAM loaded by the CPU** |
| CPU write path | Port latches (VADDR as loadable 74HC161 counters, auto-increment; VDATA 74HC574) + pending flag (74HC74). The card performs the VRAM write during blanking only, so display reads and CPU writes never share a slot. Latency ≤ one line (≈32 µs) |
| STATUS | PROPOSED new bit b4 VBUSY (video write pending), separate from the ESP32's TXBUSY |
| Pixel pipeline | char/attr latch (574) → font ROM → 74HC165 shift register; attribute delayed one cell (574); FG/BG select (74HC157); output register 574 whose OE blanks the outputs; ~~IRGB resistor DAC~~ (**DL-006: palette lookup per cell, 8-bit FG/BG select, RGB332 DAC**) |
| Timing decode | 74HC161 H/V counters with synchronous LOAD-to-zero; first-occurrence AND decode (74HC21/11/08) into 74HC74 flip-flops for sync and blank |
| Size / build | ≈34 ICs on ≈9 breadboards (**DL-006: ≈60 ICs on ≈13**) |
| Pico 2 W | Spare and parallel display: ESP32 snoops the same video port writes and forwards them, so VGA (discrete) and HDMI (Pico) show the same picture side by side. If the card fails, no CPU or software change |
| LEDs | Placed directly in the circuit next to the chips (3 mm, 1 kΩ bussed SIP to GND), ≈22 groups of 8. No LED sticks |
| LED placement rules | Only on always-driven outputs (register 574s with OE tied low, 161/193 counters, microcode pipeline 574s, flags, IR). Tri-state buses get one always-enabled 74HC245 buffer per 8 lines (data 1, address 2). No LEDs on clock lines or on the video card |
| Register outputs | A and R0–R3 574s have OE tied low and drive the bus through their own 74HC245 (+5 × 245), so their LEDs always show contents |
| Spare flash | User buys about 3 SST39SF010A/020A/040 (PLCC32 or DIP32, 55 or 70 ns) to arrive by 2026-12-06 |
| Order | ~~"1차 예산안" rev 16: 372,213 KRW incl. VAT~~ ~~submitted form 370,058 KRW~~ **Superseded by DL-006: 462,671 KRW incl. VAT** |

### Rationale
- **70 ns RAM is enough for text mode:** one parallel read of char + attribute per 8-pixel cell (≈640 ns), then one font ROM read. DL-001's 79 ns problem only applies to 4bpp tiles.
- **Writes only in blanking:** removes slot interleaving, the hardest part of a video card, for a small throughput cost.
- **Font ROM:** removes the font RAM and its address mux; uses a part already in the design. (Reversed by DL-006.)
- **74HC165 speed:** TI SCLS116 guarantees 25 MHz at 4.5 V over −40 to 85 °C; 12.5 MHz is needed.
- **LED load:** TI SN74HC161 VOH min 3.84 V at −4 mA, 4.5 V (−40 to 85 °C), above VIH 3.15 V; one LED at ≈2.9 mA keeps the output a valid high.
- **Pico alongside, not instead:** the exhibition does not depend on the riskiest block, and the side-by-side screens are a visitor story in themselves.

### Rejected alternatives
- Full LED stick panel (DL-003): cost and time for less visitor value.
- LEDs directly on tri-state bus lines: a floating bus with a pull-up and an LED load sits at an undefined level.
- Font RAM loaded by the CPU (deferred to the full card). (Adopted by DL-006.)
- Cycle-interleaved CPU access slots (deferred to the full card).
- 5 mm LEDs on breadboards: too large for in-circuit placement.

### Consequences / follow-ups
- Verify 74HC161 maximum clock at 4.5 V (not yet checked) and CS18LV02565 write-pulse timing against a one-pixel-clock (≈80 ns) WE pulse.
- Fix the H/V timing values (H total 400 at 12.5 MHz: 320 visible / 8 front porch / 48 sync / 24 back porch; V 525: 480 / 10 / 2 / 33) and the one-cell pipeline offset.
- Breadboard rules for the card: oscillator and ÷2 on the same board as the counters, shortest clock wiring, 0.1 µF on every chip.
- Add VBUSY to the STATUS register; ESP32 must snoop +0x0–0x3 writes.
- Font image generation and VRAM layout spec → Claude Code task.
- Labor about the same as DL-003 (card ≈18 h build + ≈8 h expert debug, LED stick work removed); recruiting about 3 more people still recommended. More of the load is on the two experienced builders.

---

## DL-005 — 2026-12-01 — Exhibition 1: TUI games as the headline visitor feature

**Components:** first machine (alias TBD), font ROM image (alias TBD), keyboard (alias TBD), joystick panel (alias TBD, new), beeper (alias TBD, new), boot ROM/monitor (alias TBD), I/O coprocessor (alias TBD), display renderer (alias TBD)

### Context
The user wants simple text-mode games as the most impressive feature for visitors, and will design a PETSCII/ATASCII-style character set for them. Big arcade-style buttons and a piezo are already on hand. The ISA is being written by the crew; Claude does not freeze or redesign it. (**Superseded by DL-009: no separate ISA team; everyone works on the ISA together.**)

### Decided

| Item | Decision |
|---|---|
| Games | Target list: Snake (first), falling-block puzzle, Breakout or a small invaders game. Turn-based extras (Minesweeper, 2048) optional. Programs loaded from ESP32 storage into RAM and picked from the monitor |
| Build order | Games are the last stage (after fetch on LEDs, register/ALU demo, RAM/stack/interrupts, video card). An LED demo program stays ready as the fallback |
| Character set | Designed by the user. Guidance: keep ASCII 0x20–0x7E so text, menus and the monitor work; graphics in 0x80–0xFF and 0x00–0x1F; no reverse-video glyphs (the attribute FG/BG swap does that); include the 16 quarter-block (2x2) glyphs for 80x60 semigraphics; 2-frame glyphs for animated sprites. Stored in the font ROM image (DL-004) (**DL-006: loaded into font RAM; 16 pages allow page-flip animation**) |
| Screen update rule | Games redraw only changed cells. Budget ≈ 30,000 VRAM writes/s (about one per scanline at 31.5 kHz), i.e. a few hundred changed cells per frame; a full redraw of characters + attributes (2,400 writes) takes ≈ 0.1 s |
| Game timing | 60 Hz tick from STATUS b2 VBLANK (polled; VBLANK IRQ possible later per DL-001) |
| Random numbers | Software generator (e.g. LFSR), seeded with the frame counter at the first key press |
| Input | Membrane keyboard (2-key combinations only; 3+ keys can ghost) plus a joystick panel: the user's big buttons (up, down, left, right, fire) on a 74HC245 input port, 10 kΩ pull-ups, active-low (**DL-006: second panel**) |
| Sound | 1-bit beeper: the user's piezo driven by an NPN transistor (on hand) from one latched output bit (74HC74), toggled in software (**DL-006 adds a tone generator**) |
| Attract mode | When idle, a game plays itself (e.g. a self-steering snake) so the screen stays alive during unattended hours |
| Clock knob | Games need 4 MHz; turning the knob down gives a visible "slow motion" mode, unplayable at the lowest settings |
| PROPOSED ports | +0xA JOY (R): b0 up, b1 down, b2 left, b3 right, b4 fire, active-low, b5–b7 read 1. +0xB SOUND (W): b0 speaker, others reserved |
| Parts | No new purchases. Joystick uses a spare 74HC245 (order 24, now 20 used); beeper uses a spare 74HC74 (order 14, now 12 used); pull-ups from the 10 kΩ resistors in the order; buttons, piezo and NPN are on hand (**DL-006 recounts all quantities**) |
| ISA | ~~Owned by the crew.~~ (**DL-009: shared by everyone; alias Isaac Newtoast.**) Game needs passed to them as input only: a tight port-write loop (VDATA auto-increment), STATUS polling, shift/rotate (for the random generator), compare and conditional branch, subroutine call/return |

### Rationale
- **Text-mode games fit the hardware:** cell-based games change few cells per frame, which suits the blanking-only write path (DL-004).
- **Joystick panel:** visitors handle big buttons far better than a membrane keypad, for one cheap chip.
- **Beeper:** sound draws people in, at almost no cost.
- **Attract mode:** an unattended exhibit that moves gets noticed.
- **Games written early:** the emulator lets non-soldering crew members write and test games before the hardware exists.

### Rejected alternatives
- Full-screen redraw every frame (exceeds the write budget).
- Hardware sprites or a sound chip (out of scope for phase 1).
- Buying joystick parts or a speaker (already on hand).

### Consequences / follow-ups
- ISA emulator + assembler (Claude Code) is needed early, as soon as the crew's ISA is stable, so games can be written before 12/7.
- ESP32 firmware must capture every video port write at ≥ 30,000 writes/s so the Pico HDMI mirror keeps up.
- Font ROM image built from the user's character set (Claude Code tool: glyph source → 2 KB binary).
- Joystick and beeper ports go into the address decode and the memory map; add to the module partition.
- Update the order sheet used counts (74HC245 20, 74HC74 12); no order change.

---

## DL-006 — 2026-12-01 — Exhibition 1: video card upgrade (palette, font RAM, scroll), add-ons, early order

**Components:** video board (alias TBD) — phase-1 card, font ROM image (alias TBD — retired for exhibition 1, replaced by a CPU-loaded font), boot ROM/monitor (alias TBD), display renderer (Pico 2 W, alias TBD), joystick panel (alias TBD, now two), tone generator (alias TBD, new), control panel (alias TBD), AC power input (alias TBD, new), power supply (LRS-50-5, alias TBD)

### Context
The order moves up to 2026-12-01 (was 2026-12-04), before the schematics are final. Labor grew: 110 person-hours on the build days 2026-12-07/08 plus 30–40 experienced hours freed because Claude generates most of the code; the 2026-12-04/06 prep days are extra. The user has 10 big buttons (two joystick panels), wants a color palette above all, and covers anything over the 500,000 KRW budget. 74HC257 (tri-state mux) is not sold in DIP at DeviceMart; a 1.6 kΩ resistor and a 7×9 cm double-sided protoboard are not sold either.

### Decided

| Item | Decision |
|---|---|
| Palette | Looked up **once per character cell (640 ns), not per pixel (80 ns)**, because a text cell has only two colors. 16 colors on screen from 256 (RGB332: b7–5 R, b4–2 G, b1–0 B). Palette RAM is a third CS18LV02565 (4K of 32K used), read twice per cell (BG, then FG, 2 pixel clocks each), into two 574 color latches; the per-pixel FG/BG select becomes 8 bits (2×74HC157) into the output 574 |
| Palette modes | 256 banks (bank register, 574) or one palette per scanline (240 lines × 16 entries). Mode = **PROPOSED VCTRL b2** (0 bank, 1 per-scanline). Address = {bank or scanline[7:0], color index[3:0]} |
| Palette address path | Display side: 74HC157s select bank/scanline and FG/BG nibble, then 2×74HC245 (tri-state) onto the RAM address bus; CPU side 2×245 address + 1×245 data. (74HC257 not available in DIP) |
| DAC | R, G: 820 Ω / 1.5 kΩ / 3.3 kΩ (MSB→LSB). B: 680 Ω / 1.3 kΩ. Full scale ≈ 0.705 V / 0.72 V into 75 Ω from 5 V; check on the monitor (real VOH is lower). Replaces the DL-004 IRGB DAC |
| Font RAM | Replaces the font ROM. CPU copies the font from system ROM at boot (back to the DL-001 decision). 16 font pages of 2 KB, page register (574). Display address {page[3:0], char[7:0], line[2:0]} from the char latch 574 (OE) + one 245; CPU side 2×245 address + 1×245 data. Frees one SST39SF010A and one PLCC adapter |
| Coarse scroll | Row and column counters (74HC161) loaded with ROWOFF at frame start and COLOFF at line start; wrap mod 32 rows / mod 64 columns of the existing VRAM. Change COLOFF in VBLANK to avoid tearing. Pixel-level scroll deferred |
| Video address layout (PROPOSED, via VADDR/VDATA) | 0x0000–0x07FF characters (row×64+col) · 0x0800–0x0FFF attributes · 0x1000 ROWOFF · 0x1001 COLOFF · 0x1002 FONTPAGE · 0x1003 PALBANK · 0x2000–0x2FFF palette · 0x8000–0xFFFF font (page×2048 + char×8 + line) |
| Port contract | +0x0–0x3 unchanged; only VCTRL b2 (reserved until now) is added. ESP32 snooping is unchanged; the Pico renderer implements palette, font RAM and scroll in software |
| Write decode | 74HC139 selects the written memory (characters, attributes, font, palette); 74HC161 adds VADDR bits 12–15 |
| Size / build | Card ≈ 34 → ≈ 60 ICs, ≈ 13 breadboards. Built on 2026-12-04/06 if parts arrive, tested with an Arduino Nano as a fake CPU writer. Bring-up order: timing → text → palette → font RAM → scroll; each stage bypassable with jumpers; Pico HDMI stays the fallback |
| Second joystick panel | Same as DL-005 on another 74HC245. **PROPOSED +0xD JOY2 (R)**, same bit layout as JOY |
| Tone generator | 4 MHz oscillator ÷256 (2×161) → 8-bit reload divider (2×161) loaded from a TONE latch (574) → ÷2 (74HC74) for 50% duty: f = 15625 / (2·(256−N)) ≈ 30.5 Hz – 7.8 kHz. Mixed with the DL-005 beeper into an LM386 module with speaker; mute toggle on the control panel. **PROPOSED +0xC TONE (W)** |
| Instruction-step button | One 74HC74 half gates the clock until the next instruction boundary. Needs an "instruction start" signal from the microcode — request to the ISA/microcode crew, not decided here |
| Logic analyzer | USB 24 MHz 8-channel unit already in the order; the Pico-based analyzer idea is dropped |
| AC input | AC inlet JR-101-1FR (switch + 5×20 fuse holder), 2 A time-lag fuse (rating to confirm against the LRS-50-5 datasheet), insulated fork terminals, 18AWG for the AC run and the 5 V/GND trunk. The ML-PWB020 cable is used unmodified |
| Spares | Ordering before the schematics are final, so the planned trim to +1 is cancelled: 574/245/161 +5, SRAM +2, flash +2 (all domestic stock), breadboards +3, second Arduino Nano |
| Order | Claude Sheet tab "12-01 수정 주문안": 462,671 KRW incl. VAT (school form `MACROHARD_주문목록_1201.xlsx`: 462,569 KRW, per-unit rounding), 37k under budget. Prices checked on DeviceMart 2026-12-01 |

### Rationale
- **Per-cell palette:** the only palette that 70 ns SRAM can serve at a 12.5 MHz pixel clock; the per-pixel path stays the proven 157 mux.
- **Per-scanline mode:** gradients and raster bars behind text for 240 writes, a strong exhibition effect for two extra 157s.
- **Font RAM:** user-editable character set without reburning, animation by page flip, and one fewer scarce flash chip.
- **Coarse scroll via loadable counters:** uses a part already stocked (161), no adder in the address path, scrolling costs 1–2 writes instead of 2,400.
- **Fallbacks:** every upgrade is a separable stage and the Pico HDMI mirror is independent of the discrete card.
- **AC inlet:** an exhibition machine needs a switch and a fuse; no cut mains cable.

### Rejected alternatives
- Per-pixel palette lookup (70 ns RAM too slow at 80 ns per pixel).
- RGB444 / 4096 colors (+≈5 ICs for little visible gain).
- 80 columns (74HC165 at 25 MHz has no margin), 4bpp tiles (needs ≤55 ns DIP SRAM), hardware sprites, pixel-level scroll — phase 2.
- 74HC257 tri-state muxes (no domestic DIP); adders (74HC283) for scroll offsets.
- Hex 7-segment bus readout (needs another parallel ROM), front-panel deposit switches (bus takeover risk).
- Cutting the AC cable and screwing bare ends to the SMPS.

### Consequences / follow-ups
- Supersedes DL-004 on: font ROM, fixed IRGB DAC, order total. DL-004's write-in-blanking rule still applies to every new memory and register.
- Boot ROM/monitor must load the 2 KB font and a default 16-color palette before setting VCTRL b0 (display enable).
- Still to verify: CS18LV02565 write pulse vs ≈80 ns WE (now 4 VRAM-side chips), 74HC161 fmax, 74HC574 total output current with the DAC (≈33 mA all-high), LRS-50-5 input current/inrush for the fuse, LRS-50-5 terminal screw vs fork terminal, RV24 knob fit.
- Register map: add VCTRL b2, +0xC TONE, +0xD JOY2 to the DL-002 map; address decode needs two more port selects.
- Claude Code: emulator + assembler model palette, font RAM, scroll, TONE, JOY2; font image generator emits RAM-load data; Pico renderer adds RGB332 palette, font pages, scroll; wire-list generator covers the ≈60-IC card.
- Labor: video upgrade ≈ 20 h (≈ 6–7 h expert debug), add-ons ≈ 10 h; most of it moved to the 2026-12-04/06 prep days.

---

## DL-007 — 2026-12-04 — Isaac Newtoast rev 4 frozen (owner sign-off); memory map, port map and CPU interface contract

**Components:** Isaac Newtoast (ISA), microcode image (alias TBD), CPU board/modules (alias TBD), boot ROM/monitor (alias TBD), I/O coprocessor (alias TBD), video board (function name, no alias), joystick panels (alias TBD), beeper (alias TBD), tone generator (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
The owner signed off Isaac Newtoast rev 4 on 2026-12-04 and confirmed the proposed joystick, sound and tone port addresses as they stand. The DL-007 draft of 2026-12-02 (`decision-log-with-dl007.md`, kept as history) listed rev 4 as PROPOSED; DL-010, DL-011, DL-012, DL-014, DL-015 and DL-016 were added to rev 4 before the sign-off. The freeze is an owner-approved baseline, not a lock: later changes follow DL-010 (review, DL entry, new revision number).

### Decided

| Item | Decision |
|---|---|
| ISA reference | `isaac_newtoast.isa` at this commit: rev 4, **frozen 2026-12-04**. 114 instruction lines, 51 mnemonics, 115 of 256 opcodes; freeze notes 1–12. Step counts describe today's microcode, not the ISA (note 1) |
| Instruction format | 16 bits = 8-bit opcode + 8-bit operand, fixed length, even-aligned (instructions, branch, CALLP and pointer-jump targets) |
| Registers | A (implicit), R0–R3, pointers X = XH:XL and Y = YH:YL (74HC161, count up only), SP 16-bit (74HC193). 3-bit register field R0 R1 R2 R3 XL XH YL YH |
| Flags | Z, C, N, I; no V. C = adder carry (SUB/CMP: 1 = no borrow), logic ops clear C. Flag byte: Z b0, C b1, N b2, I b3, b4 = 1 only in the copy BRK pushes |
| Instruction set | Draft forms (operand-direct ALU A,r 0x20, A,#imm, rd,rs, shifts, stack, branches, CALLP, BRK, WAI, HLT) plus DL-010 (SHR/ROR/SWAP r), DL-011 (ALU A,[p], TFA/TAF, ST r,[p], LD r,[IO:k]), DL-012 (ALU A,[IO:k], ST/LD F,[IO:k]), DL-014 (LD r,[p], TSTV [IO:k]). Unused opcodes run HLT; 0x57 reserved for DEC p (phase 2) |
| Memory map | ROM 0x0000–0x7FFF; RAM 0x8000–0xFEFF; **ports 0xFF00–0xFF1F**, reached only by `[IO:k]` with k < 0x20 (pointer, stack and fetch accesses there see 32 bytes of RAM, DL-016); fast page 0xFF20–0xFFFF (RAM, `[IO:k]` with k >= 0x20 or pointers). IO_BASE = 0xFF00 |
| Vectors, CALLP, stack | RESET 0x0000, IRQ (and BRK) 0x0008, NMI 0x0010. CALLP page 0x80 (RAM 0x8000–0x80FF). Stack grows down, SP = next free byte, software sets SP = 0xFEFF before use |
| Port map (offsets from IO_BASE) | +0x0 VADDR_L, +0x1 VADDR_H, +0x2 VDATA, +0x3 VCTRL (DL-002, DL-013); +0x4 DCMD, +0x5 DARG, +0x6 DDATA (DL-002; command codes still open); +0x7 STATUS; +0x8 KROW, +0x9 KCOL; **+0xA JOY (R), +0xB SOUND (W), +0xC TONE (W), +0xD JOY2 (R)**, as proposed in DL-005 and DL-006, confirmed by the owner 2026-12-04; +0xE reserved; +0x0F reserved for IRQ_ACK (phase 2: the address is held, the acknowledge format stays open, DL-008); +0x10–0x1F reserved |
| Port bits | JOY / JOY2: b0 up, b1 down, b2 left, b3 right, b4 fire, active low, b5–b7 read 1. SOUND: b0 speaker, others reserved (**amended by DL-032:** b1 tone on). TONE: reload value N, f = 15625 / (2·(256 − N)) Hz (DL-006). STATUS: b0 TXBUSY, b1 RXRDY, b2 VBLANK, b3 ERR, b4 VBUSY, b7 BUSY = TXBUSY OR VBUSY |
| Software conventions | X caller-saved, Y callee-saved. BRK #k: k is a software service code, read by the handler at [return address − 1] |
| Microcode and control unit | 4 × SST39SF010A, control word bit map in `SEQUENCER.md` §6 (31 of 32 bits, bit 31 spare); pipeline register, fetch = 2 steps, max 16 steps. **Burn images:** `build/microcode_rom0.bin` .. `rom3.bin` generated by `microcode.py` at this commit (DL-016 images) |
| Hardware rules carried by the ISA | Data-bus source enables full-step; write strobes, counter clocks and load clocks phase-qualified (R3-S3); tWR hold step after every write; PORT = `ADDR=IO` AND k < 0x20 for port selects and RAM gating (DL-016); fallback clock 3.125 MHz if the bench sweep fails at 4 MHz |
| Interrupts | Designed in the ISA, emulator and microcode (level IRQ + edge NMI, 4-step entry, RTI restores I from F); exhibition 1 polls only (DL-008) |

### Rationale
- Every rev 4 item has passed the software checks: `tools/loop.sh` 15/15 stages on 2026-12-04 (73 unit tests; decoder vs ISA over all 65,536 encodings; micro-step and ROM-image pipeline lockstep; doom8 and doom8v3 `PROBLEMS: 0`), and every required row in `tests/timing_b2.py` passes on datasheet figures.
- The build starts 2026-12-07: the microcode images and the CPU board wiring need a fixed target now.
- The four ports were already used by the games and the NTF `PORT` variables at these offsets, so confirming them changes no code.

### Not decided by this entry
- BRK service-code passing stays as specified (handler reads [return address − 1]); a cheaper form (for example SP to the data bus with `MOV p,SP`) would be a later DL-010 change.
- IRQ_ACK format and phase-2 interrupt sources (DL-008), DCMD storage command codes, all component aliases.
- Hardware verification: bench clock sweep, real netlist part count.

### Consequences / follow-ups
- Burn the four microcode ROMs from this commit.
- Updated: `isaac_newtoast.isa` (status, basis, notes 7 and 11), registry, README, hand-over, `isaac_newtoast_isa_rev3_decisions.md`, open items below (ISA, memory map and the JOY/SOUND/TONE/JOY2 item resolved).

---

## DL-008 — 2026-12-02 — Exhibition 1: no hardware interrupt sources (polling only); purchases beyond the order allowed

DL-007 was reserved for the ISA entry (Isaac Newtoast rev 4: register field, operand-direct ALU, interface items), written at the owner's freeze sign-off; written 2026-12-04 (above).

**Components:** first machine (alias TBD), Isaac Newtoast (ISA), CPU board/modules (alias TBD), I/O coprocessor (alias TBD), video board (alias TBD), inter-board bus/connector (alias TBD), boot ROM/monitor (alias TBD)

### Context
The rev 4 ISA draft adds a level-sensitive IRQ with a synchronizer, an acknowledge port (+0x0F) and an edge NMI. DL-005 already chose VBLANK polling for the game tick. The build window is two days with mostly novice builders, and the phase-1 video card is ≈ 60 ICs. The ISA draft also recorded a "no purchases beyond the 12-01 order" rule; the owner did not set that rule.

### Decided

| Item | Decision |
|---|---|
| Interrupt sources (exhibition 1) | None wired. The CPU's IRQ and NMI inputs are held inactive by pull-ups through a jumper on the CPU board. No IRQ synchronizer, NMI edge detector, VBLANK IRQ latch, IRQ line driver or acknowledge port is built |
| ISA and microcode | Unchanged. Interrupt entry, EI/DI, RTI, BRK and the I flag stay. BRK runs the entry sequence, so the mechanism is still exercised in hardware. The microcode ROM address bits for interrupts stay allocated (held at 0) |
| WAI | Has no wake source in exhibition 1. The assembler warns when WAI is used in an exhibition-1 build |
| Game tick | Poll STATUS (VBLANK, or b7 BUSY for port waits). For VBLANK, wait for it to go low, then high, so each frame is counted once |
| Reserved for phase 2 | IRQ and NMI pins on the inter-board bus; port +0x0F IRQ_ACK (PROPOSED: write data bit n clears source n, bit 0 = VBLANK) |
| Purchases | The owner covers any amount over the 500,000 KRW budget (as in DL-006). There is no "no further purchases" rule; supplementary orders are allowed |

### Rationale
- Polling was already the DL-005 plan, and interrupts add nothing a visitor can see.
- Asynchronous interrupt bugs are the hardest to find in a two-day bring-up; polling keeps every failure reproducible with the step buttons.
- Saves about 2 ICs and the IRQ wiring across boards (including an NPN stage from the ESP32), and keeps spare parts as breakage insurance.
- Keeping the instructions and reserving the pins means phase 2 adds interrupt sources without an ISA or bus-contract change.

### Rejected alternatives
- VBLANK IRQ in exhibition 1 (debug risk for no visible gain).
- Front-panel NMI "break" button (the reset button covers recovery; RAM is not cleared by reset).
- Removing interrupt instructions from the ISA (would change the contract for phase 2).

### Consequences / follow-ups
- ISA docs: the "no additional orders" constraint is removed (done in the 2026-12-03 bundle). DEC p stays rejected for exhibition 1 on control complexity (74HC193 count pulses), not budget; opcode 0x57 is reserved for it.
- Emulator: exhibition-1 profile with no IRQ/NMI sources and a WAI warning.
- Inter-board bus pinout: reserve IRQ and NMI. DL-002 port table: +0x0F reserved for IRQ_ACK.
- Top-up order after the netlist count: suggested 74HC574 +2, 74HC245 +3, 74HC02 +2, 74HC00 +1 (≈ 3,630 KRW incl. VAT at 12-01 prices, shipping extra). The round-3 review expects more 74HC245 and 74HC138 for the control unit.

---

## DL-009 — 2026-12-03 — Working model: one combined crew; ISA alias "Isaac Newtoast"

**Components:** Isaac Newtoast (ISA, alias new), microcode image (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
Crew membership and schedules changed. Until now the ISA was written by a separate ISA team and Claude only reviewed it (DL-005). That team chose "Isaac Newtoast" as the name of their ISA; earlier files used "daeseong", a person's nickname, which was never an alias.

### Decided

| Item | Decision |
|---|---|
| Working model | No separate teams. Everyone, Claude included, works on every part together: ISA, microcode, hardware, software, tools and docs. **Supersedes DL-005's "ISA owned by the crew; Claude does not freeze or redesign it"** |
| ISA changes | The ISA is a shared component like any other: changes go through review and a decision-log entry; the owner signs off freezes |
| Alias | **Isaac Newtoast** = alias of the first machine's ISA. No code. File prefix `isaac_newtoast` |
| Current revision | Isaac Newtoast rev 4: freeze candidate (2026-12-03), owner sign-off pending; DL-007 is written at sign-off |
| Registry | First registry entry in `claude/component-registry.md` (registry format PROPOSED) |

### Rationale
- With changing members and schedules, a fixed team split leaves work stuck behind whoever is absent.
- Claude already reviewed every ISA round in detail; letting anyone fix things directly shortens the loop.
- Naming the ISA lets docs, files and the registry refer to it consistently.

### Rejected alternatives
- Keeping the ISA team as owner (members and schedules no longer fit it).
- Keeping "daeseong" as a name (a nickname, not chosen as an alias).

### Consequences / follow-ups
- Review documents addressed to "the ISA team" (`claude/isa-review-*`, `claude/isa-analysis-rev4-2026-12-03.md`, `claude/ntf-review-2026-12-03.md`) are history; their open items become the shared backlog.
- Owner: sign off Isaac Newtoast rev 4 after the two doc fixes in `claude/ntf-review-2026-12-03.md` §1; then DL-007.
- Next shared work: NTF blockers (RAM-load target, port peephole), monitor and loader spec, round-3 hardware items (memory/I-O timing, sequencer hardware, bus loading, part count).

---

## DL-010 — 2026-12-03 — Isaac Newtoast: ISA may change after freeze; register forms of SHR/ROR/SWAP

**Components:** Isaac Newtoast (ISA), microcode image (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
DL-009 made the ISA a shared component. The `isaac_newtoast.isa` header and the registry still said that after the freeze, changes could only go into reserved opcodes or reserved bits. The owner decided that the ISA may be changed even after it is frozen. On the same day the owner proposed shifts that take a register operand ("SHL -----rrr", i.e. load A from a register, then shift), expecting no hardware change.

### Decided

| Item | Decision |
|---|---|
| ISA change policy | The ISA may change after the freeze, including incompatible changes. A freeze is the owner-signed baseline, not a lock. Each change gets a review, a DL entry and a new revision number (`Isaac Newtoast rev N`); an incompatible change lists every program, tool and component it affects and updates them in the same change. **Replaces "after freeze: reserved opcodes / reserved bits only"** (`isaac_newtoast.isa` header, registry) |
| Register shifts | New **SHR r 0x3D, ROR r 0x3E, SWAP r 0x3F**. Format `0011 1fff \| ---- -rrr`, register field direct (operand b2–b0, the same register read select as TRA). A ← op(r); r unchanged; A overwritten (ALU_RR convention). Flags as the A form computed on r: Z and N set; SHR/ROR C = old r0 (ROR shifts the old C into bit 7); SWAP leaves C |
| Microcode | 4 steps: 2 fetch, `BUS=REG RD=OPLO DEST=A` with flags kept, then the existing A-form step. No new control signal. ROM rows 0x3D–0x3F (were HLT) are filled; microcode ROM images rom0 and rom3 change, rom1 and rom2 do not |
| SHL r / ROL r | No opcode: assembler aliases of `ADD r,r` / `ADC r,r` (ALU_RR 0x30 / 0x31, 5 steps, C = old r7, A ← result) |
| Revision | Added to rev 4 before the owner's sign-off (rev 4 is still a freeze candidate). Existing programs are unaffected: none used 0x3D–0x3F, which ran HLT |
| Hardware | None. Step 2 is the TRA register → bus → A path and step 3 the existing SHR/ROR/SWAP path; both are already covered by the B2 timing analysis (`tests/timing_b2.py`) |

### Rationale
- **Change policy:** with a shared ISA and a changing crew, a hard freeze would block fixes found during bring-up and game work. The ISA, microcode, assembler, compiler and games live in one repo with lockstep tests, so a change can be checked end to end; review, revision numbers and DL entries keep programs and tools in sync.
- **Register shifts:** `SHR r` is 4 steps (1.0 µs at 4 MHz) and 2 bytes, against 6 steps (1.5 µs) and 4 bytes for `TRA r` + `SHR`. A 16-bit right shift of R1:R0 (`SHR R1 / TAR R1 / ROR R0 / TAR R0`) takes 4 instructions instead of 6. It works on the pointer bytes XL/XH/YL/YH too.
- **New opcodes, not operand bits:** the microcode ROM address is irq row | opcode | step, so it cannot see the operand; and operand 000 is R0, so every existing `SHL` would change meaning.
- **Result in A:** matches ALU_RR and the `ADD r,r` / `ADC r,r` aliases, and fits the three free opcodes of the shift group.

### Rejected alternatives
- Strict freeze (reserved opcodes and bits only).
- Register field in the operand of the existing 0x38–0x3C opcodes (see rationale).
- In-place forms r ← op(r): one more step, and five forms would need eight new opcodes outside the shift group.
- New opcodes for SHL r / ROL r (`ADD r,r` / `ADC r,r` already do exactly this).

### Consequences / follow-ups
- Reprogram the microcode flash from the new images if it was burned before this change (rom0 and rom3 differ).
- Updated: `isaac_newtoast.isa`, `isaac_newtoast.py` (decode, execute, aliases), `microcode.py`, `tools/disasm.py`, `tests/test_cpu.py` (new `test_register_shifts_dl010`), `ASSEMBLER.md`, `isaac_newtoast_opcode_plan.md`, `isaac_newtoast_isa_rev3_decisions.md`, `build/` microcode images and tables, `decision-log-with-dl007.md` (DL-007 draft shift row), registry, handover.
- Task briefs that say "ISA is frozen: do not change" (`compiler/TASK_FORTRAN.md`, `games/doom8/TASK_V3.md`) record the scope of those finished tasks only.
- Backlog: NTF may use `SHR r` / `ROR r` for 16-bit shifts.
- Verified (software): all `tools/loop.sh` stages pass (61 unit tests, microcode lockstep 4,560 single-opcode runs + 200 random programs, pipeline check from ROM images, decode vs ISA over all encodings, disassembler round trip, NTF 50 programs, doom8/doom8v3 with lockstep, bughunts), `tests/doccheck.py` pass. Counts: 76 instruction lines, 46 mnemonics, 74/256 opcodes.

---

## DL-011 — 2026-12-03 — Isaac Newtoast: zero-cost instructions from existing control signals

**Components:** Isaac Newtoast (ISA), microcode image (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

**Amended 2026-12-03 (design review):** ALU A,[p] / [p+] (0x22/0x23) get an address-setup step, 4 -> 5 steps, same pattern as R3-B1 for [IO:k]. Their read step was the first memory -> 74HC86 -> B latch path (246/250 ns, fails at 150 pF); see Rationale "Timing". No new control signals, fields or parts; semantics and flags unchanged. Amended in place rather than a new DL because nothing has been burned from the earlier DL-011 images. All four microcode ROM images change again.

### Context
DL-010 allowed ISA changes after the freeze. Compiled-code profiling (`tools/profile_ntf.py`, `compiler/REPORT.md`) had listed ISA proposals A (ALU A,[X]/[Y]) and C (ALU A,[IO:k]). The control word already has every signal needed for a group of new instructions: the ROM address is irq row | opcode | step, so each new instruction is only a new ROM row, with no new control field, no new bus source and no hardware change. A crew member asked for more operations with no hardware change; this entry adds exactly the instructions that fit that rule.

### Decided

| Item | Decision |
|---|---|
| ALU A,[p] / A,[p+] | **0x22 / 0x23**, operand-direct like 0x20: b7–b6 ss, b5 inv, b4 cuse, b3 inhibit A write, b2–b1 = 0 (reserved), b0 = pointer (0 = X, 1 = Y). Mnemonics ADD ADC SUB SBC CMP AND TST BIC OR XOR (same set as the 0x20 form), syntax `ADD A,[X]`, `ADC A,[Y+]`. Microcode: address-setup step `ADDR=PTR` (no bus source, no count), then `ADDR=PTR BUS=MEM DEST=B ALU_OP=1` (0x23 adds `COUNT=PTR+` in this read step, never in the setup step), then `BUS=ALU DEST=A ALU_OP=1 FLAG=ALU_NZC`. **5 steps** (4 before the 2026-12-03 amendment). Flags as ALU A,r (Z N C; logic ops clear C; CMP and TST keep A). The assembler rejects a bare pointer (`ADD A,X`) |
| TFA / TAF | **0x44 TFA**: A <- F (Z b0, C b1, N b2, I b3, upper bits 0); Z and N set from the value (N is always 0, Z = all four flags clear), C kept. Microcode `BUS=F DEST=A FLAG=NZ`. **0x45 TAF**: F <- A, microcode `BUS=A DEST=F`; **TAF loads all four flags Z C N and I** (bits 4–7 of A ignored), so it can enable or disable interrupts. 3 steps each |
| ST r,[p] / [p+] | **0x58 / 0x59**: r in operand b5–b3 (`RD=OPMID`), b0 = pointer, other bits reserved. Microcode `ADDR=PTR BUS=REG RD=OPMID DEST=MEM_W` (0x59: `COUNT=PTR+`) through the hold-step wrapper (the count moves to the hold step). 4 steps. Flags unchanged, A unchanged. `ST XL,[X+]` (r is the pointer byte itself) stores the value **before** the increment: the write step runs before the count |
| LD r,[IO:k] | **0x68–0x6F**: r = opcode b2–b0 (`WR=OPC`, like LDI r), operand = k. Microcode `ADDR=IO` (R3-B1 address-setup step), then `ADDR=IO BUS=MEM DEST=REG WR=OPC`. 4 steps. Flags unchanged. `LD A,[IO:k]` keeps 0x54 and sets Z N |
| Revision | Added to rev 4 before the owner's sign-off. Additive: 0x22–0x23, 0x44–0x45, 0x58–0x59 and 0x68–0x6F ran HLT before, no program used them. Reserved opcodes 0x17, 0x1C–0x1E, 0x57 untouched |
| Hardware | None. Counts: 101 instruction lines, 48 mnemonics (+TFA, TAF), 88/256 opcodes |

### Rationale
- **Pointer path vs register read:** `SEQUENCER.md` §6 gives ADDR (address-source select, decoded by its own 74HC139) and RD (register-file read select for the data bus) as separate fields. PUSH r already uses `RD` with `ADDR=SP`; ST r,[p] uses `RD` with `ADDR=PTR`. Both X and Y counters drive the address bus directly, so reading XL onto the data bus while X addresses memory does not conflict.
- **ALU A,[p]:** one instruction replaces `LD`-into-a-register plus ALU (3 + 4 steps and a scratch register) with 5 steps; it works on tables and buffers without spending a register.
- **TFA / TAF:** save, test and restore the flags (including I) without the stack; TAF is the only way to set I and C together.
- **ST r,[p] and LD r,[IO:k]:** remove the `TRA r` / `TAR r` round trip through A, which also destroyed A and set Z N.
- **Timing (ALU A,[p], amended 2026-12-03):** the read step of ALU A,[p] is the first instruction that reads memory into the B latch, and B loads through the 74HC86: the existing RAM read path plus one 86, right after the address source switches from PC to PTR. TI/Chiplus maxima, 4.5 V, −40..85 °C (SRAM 0..70 °C), from `tests/datasheets/`, in `tests/timing_b2.py`:

  | Path | 574 CLK->Q | 245 addr ten | 00 RAM /CE | CS18LV02565-70 tACE | 86 | 574 setup | Total / 250 |
  |---|---|---|---|---|---|---|---|
  | RAM read (existing `RAM_READ`) | 45 | 58 | 23 | 70 | – | 25 | 221 |
  | RAM -> 86 -> B latch, 4-step form | 45 | 58 | 23 | 70 | 25 | 25 | 246 (+4) |
  | same, address bus at 150 pF (245 ten 67) | 45 | 67 | 23 | 70 | 25 | 25 | 255 (FAIL −5) |

  With the setup step, address, RAM /CE (tACE, tAA) and the I/O-hole decode settle during the setup step, and the read step only sees the read-enable path: 574 CLK->Q 45 (pipeline BUS field) + 74HC138 A->Y 45 (BUS decode, /MEMRD) + 74HC02 23 + 74HC00 23 (RAM /OE = /MEMRD OR I/O hole, R3-B1 fix 2) + CS18LV02565-70 tOE 50 + 74HC86 25 + 574 setup 25 = **236 / 250 ns (+14)**, a required row in `tests/timing_b2.py`. Assumptions: the /OE gate is two levels because the 138 output is active low and only 74HC00/02 figures are saved (one OR level would give 213 ns; no 74HC32 datasheet is in `tests/datasheets/`, so that figure is not used); the I/O-hole signal settles within the setup step; the address bus is not in the read-step path, so its 150 pF load does not apply; tOE is quoted at the datasheet's AC test load and data-bus loading beyond it is not modelled. The same row covers DL-012 `ALU A,[IO:k]` on fast RAM (k >= 0x20), which already has a setup step; on a port (k < 0x20) that read step is 198/250 ns.

### Rejected alternatives
- **INC r / DEC r:** the ALU always takes A as its left input, so an in-place register form needs A as a scratch register (the existing INCR / DECR macros).
- **DEC p and [p-]:** the pointers count up only (74HC161); a down count needs 193 chips (see the DEC p decision in `isaac_newtoast_isa_rev3_decisions.md`).
- **LD p,SP:** there is no SP source on the data bus.
- **Conditional far jump and conditional RET:** COND gates PCL only; PCH would load unconditionally.
- **ST #imm,[p]:** the operand holds the immediate, so there is no bit for the pointer (b0 conflict).
- **ST r,[IO:k]:** the operand holds k, so there is no register field, and the opcode field already carries only the direction.
- **4-step form of ALU A,[p] without a setup step** (RAM -> 86 -> B = 246/250 ns, fails at 150 pF). Replaced by the 5-step form on 2026-12-03.

### Consequences / follow-ups
- Reprogram the microcode flash from the new images if it was burned earlier (rom0..rom3 change, and change again with the 2026-12-03 amendment).
- Updated: `isaac_newtoast.isa`, `isaac_newtoast.py` (decode, execute, bracket check, flag lint), `microcode.py`, `tools/disasm.py`, `tests/test_cpu.py` (new `test_dl011_*`), `ASSEMBLER.md`, `isaac_newtoast_opcode_plan.md`, `isaac_newtoast_isa_rev3_decisions.md`, `build/` microcode images and tables, registry.
- Backlog: NTF can use `ADD A,[X+]` style operands and `ST r,[p+]` in code generation. Done 2026-12-03 for `ALU A,[X]`, `ST r,[X]` / `[X+]` and `LD r,[IO:k]` (NTF `ntf-dl011` branch; `ALU A,[p+]`, `ST r,[p+]`, TFA/TAF have no use in generated code yet).
- Verified (software): all `tools/loop.sh` stages pass (66 unit tests incl. 5 new `test_dl011_*`, microcode lockstep 5,400 single-opcode runs + 200 random programs, pipeline check from ROM images, decode vs ISA over all encodings, disassembler round trip, NTF, doom8/doom8v3, bughunts), `tests/doccheck.py` pass. Counts: 101 instruction lines, 48 mnemonics, 88/256 opcodes, 22000/65536 encodings.

---

## DL-012 — 2026-12-03 — Isaac Newtoast: I/O-page ALU operand and flag transfers

**Components:** Isaac Newtoast (ISA), microcode image (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
DL-011 added `LD r,[IO:k]` and left two profiling proposals open: ALU with an I/O-page operand (proposal C, `ADD A,[IO:k]`) and a way to move the flag byte to and from the I/O page and fast RAM. `[IO:k]` is the address 0xFF00 | k: ports for k < 0x20, fast RAM for k >= 0x20 (the NTF variable area). Both fit the DL-011 rule: new microcode ROM rows only, no new control signal, no hardware change. The owner delegated the choice ("너가 알아서해"); the recommended option was adopted.

### Decided

| Item | Decision |
|---|---|
| ALU A,[IO:k] | **0x70-0x77** `ADD ADC SUB SBC AND OR XOR CMP A,[IO:k]`. Function from the opcode, same order as ALU A,#imm 0x28-0x2F (`ALU_I_ORDER`); operand = k. Microcode: `ADDR=IO` (R3-B1 address-setup step), `ADDR=IO BUS=MEM DEST=B ALU=n`, `BUS=ALU DEST=A ALU=n FLAG=ALU_NZC` (`DEST=NONE` for CMP). 5 steps. Flags as ALU A,#imm (Z N C; logic ops clear C; CMP keeps A). No TST/BIC form |
| ST F,[IO:k] | **0x46** (ISA line `STF`, assembler spelling `ST F,[IO:k]`): operand = k. Microcode `ADDR=IO`, then `ADDR=IO BUS=F DEST=MEM_W` through the hold-step wrapper. 5 steps. Writes the flags byte (Z b0, C b1, N b2, I b3, **b4-b7 = 0**); all flags unchanged |
| LD F,[IO:k] | **0x47** (ISA line `LDF`, `LD F,[IO:k]`): microcode `ADDR=IO`, then `ADDR=IO BUS=MEM DEST=F`. 4 steps. Loads Z C N **and I** from bits 0-3 of the byte read, like POPF (bits 4-7 ignored) |
| Revision | Added to rev 4 before the owner's sign-off. Additive: 0x46, 0x47, 0x70-0x77 were unused (ran HLT); reserved opcodes 0x17, 0x1C-0x1E, 0x57 untouched. The old spec probe that used 0x70 as its "unused opcode" now uses 0x78 |
| Hardware | None. Counts: 111 instruction lines, 50 mnemonics (+STF, LDF), 98/256 opcodes, 24,560/65,536 encodings |

### Rationale
- **ALU A,[IO:k]:** `LD A,[IO:k]` + ALU costs 4 + 4 steps and needs a scratch register or an A that is free; one instruction is 5 steps. Status bits, joystick bits and NTF fast-RAM variables are the typical operands (`AND A,[IO:STATUS]`, `ADD A,[IO:var]`).
- **ST F / LD F:** save and restore the flags (including I) in fast RAM without the stack and without A being destroyed. Together with TFA/TAF the flags can now reach memory directly.
- **Same wiring as the existing rows:** every [IO:k] access needs the R3-B1 address-setup step (as 0x54, 0x55, 0x68-0x6F); every memory write goes through the hold wrapper (as 0x55).

### Rejected alternatives
- **JPP [IO:k]:** niche, no program asks for it.
- **ST r,[IO:k] and ST #imm,[IO:k]:** the operand is k, so there is no field for the register or the immediate.
- **INC [IO:k]:** the ALU always takes A as its left input; a read-modify-write needs A anyway.
- **16-bit pointer load from [IO:k]:** there is no k+1 address path.

### Consequences / follow-ups
- Reprogram the microcode flash from the new images if it was burned earlier (rom0..rom3 change).
- Updated: `isaac_newtoast.isa`, `isaac_newtoast.py` (decode, execute, assembler `ST F` / `LD F`), `microcode.py`, `tools/disasm.py`, `tests/test_cpu.py` (new `test_dl012_*`), `tests/spec_probe.py`, `ASSEMBLER.md`, `isaac_newtoast_opcode_plan.md`, `isaac_newtoast_isa_rev3_decisions.md`, `build/` microcode images and tables, registry, README.
- Backlog: NTF can use `ADD A,[IO:k]` for fast-RAM variables.
- Verified (software): all `tools/loop.sh` stages pass (15/15; 69 unit tests incl. 3 new `test_dl012_*`, microcode lockstep 6,000 single-opcode runs + 200 random programs, pipeline check from ROM images, decode vs ISA over all encodings, disassembler round trip, NTF, doom8/doom8v3, bughunts, spec probes 50), `tests/doccheck.py` pass. A mutation of the 0x47 row (DEST=F changed to DEST=A) made `test_dl012_microcode_rows_and_lockstep` FAIL and the microcode lockstep diverge. Counts: 111 instruction lines, 50 mnemonics, 98/256 opcodes, 24560/65536 encodings.

---

## DL-013 — 2026-12-03 — Exhibition 1: video card port contract

**Components:** video board (discrete text-mode VGA card, alias TBD), I/O coprocessor (ESP32-S3, alias TBD), Pico 2 W display renderer (spare), assembler/emulator device models (alias TBD), first machine (alias TBD)

### Context
DL-002 (port map), DL-004 (write path, VBUSY) and DL-006 (palette, font RAM, scroll, address layout) left several video items PROPOSED, and the open-items list named "VBUSY bit and the DL-006 video address layout as interface contract" and "VCTRL b2" as undecided. Software (stdlib, games, NTF checks) already uses ports +0x0..+0x3 and polls STATUS. The owner delegated the choice ("너가 알아서해"); the recommended option was adopted. No ISA change.

### Decided: exhibition-1 video interface contract

| Item | Decision |
|---|---|
| Transfer method | **Single pending-write latch.** A CPU write to VDATA fills the latch and sets VBUSY; the card performs the VRAM write **during blanking only**, so display reads and CPU writes never share a slot. The CPU **polls STATUS b4 VBUSY before each write to +0x0..+0x3** (VADDR_L, VADDR_H, VDATA, VCTRL). Wait loop: `LD A,[IO:STATUS]` / `BMI wait`, using **b7 BUSY = TXBUSY OR VBUSY** (b7 BUSY is already used for port waits in DL-008); b0 TXBUSY and b4 VBUSY stay readable separately |
| Throughput | About one write per scan line: line time is about 32 µs (DL-004), 1 / 32 µs = 31,250, so **about 31,000 writes/s** with **up to about 32 µs latency** per write. Figure derived from the DL-004 line time, not from a datasheet |
| Ports | **+0x0 VADDR_L** (W), **+0x1 VADDR_H** (W), **+0x2 VDATA** (W, VADDR auto-increments after the write), **+0x3 VCTRL** (W): **b0 display enable, b1 text/tile mode, b2 palette mode (0 = bank register, 1 = per-scanline)**, b3-b7 reserved (write 0) |
| Video address layout (VADDR/VDATA, from DL-006) | 0x0000-0x07FF characters (row x 64 + col) · 0x0800-0x0FFF attributes · 0x1000 ROWOFF · 0x1001 COLOFF · 0x1002 FONTPAGE · 0x1003 PALBANK · 0x2000-0x2FFF palette (RGB332) · 0x8000-0xFFFF font (page x 2048 + char x 8 + line). Other addresses are reserved |
| Unchanged | **+0xC TONE, +0xD JOY2, +0xA JOY, +0xB SOUND stay as proposed in DL-005/DL-006 and remain PROPOSED**; this entry does not decide them |
| Scope | The contract is the interface of the discrete card and of the Pico/ESP32 interim display alike (ESP32 snoops +0x0..+0x3 as in DL-004). Exhibition 1 only; a later machine or card version may differ (separate configuration) |

### Rationale
- **Latch + blanking-only write:** the simplest write path that cannot corrupt the picture: one 74HC574 data latch and one 74HC74 pending flag, no arbitration, no extra RAM port. It needs no chips beyond those DL-004 already counts.
- **Throughput is enough for text mode:** a 40x30 screen is 1,200 character writes plus 1,200 attribute writes, about 80 ms of line slots; the games rewrite only changed cells.
- **Poll before each write, b7 BUSY:** one wait loop covers both the ESP32 link and the video card; F1 makes `LD A,[IO:STATUS]` set N, so `BMI` needs no extra instruction.

### Rejected alternatives
- **FIFO written once per H-blank:** more chips (FIFO memory, pointers, full/empty logic) on a card that is already about 60 ICs.
- **VBLANK-only burst:** software timing against VBLANK, and only the short blanking interval of each frame is available; game and screen-copy code would have to be scheduled around it.
- **Interleaved CPU/display VRAM slots:** needs a second phase and address-mux timing; the risk for the 2026-12-07/08 build is not acceptable.

### Consequences / follow-ups
- Registry: video board contract added (PROPOSED registry format, no alias assigned). Open items: the VBUSY / address-layout item and the VCTRL b2 item are **resolved by DL-013**; the JOY, SOUND, TONE, JOY2 address item stays open.
- Software that differs from this contract (found by grep, **not changed**, recorded in each file's own ASSUMED notes): `games/doom8` and `games/doom8v3` (and their device models) assume VADDR does not auto-increment; `games/doom8v3` uses **VCTRL b3 = font RAM select** and font address glyph x 8 + row, whereas the contract keeps b3 reserved and puts the font at 0x8000-0xFFFF (page x 2048 + char x 8 + line). Code that loads VADDR before every VDATA write behaves the same under auto-increment; the font upload in doom8v3 must be ported to the contract before it runs on the real card. `lib/stdlib.asm`, `tests/game_sim.asm`, `tests/examples_1isa.asm`, `tools/screenshot.py` use only +0x0..+0x2, STATUS b7 and the character plane, and match.
- Card firmware/boot code must load the font (0x8000..) and a palette (0x2000..) before setting VCTRL b0.
- Verified (software): the doc-only change touched no tool behaviour; `tools/loop.sh` and `tests/doccheck.py` results are in the commit report.

---

## DL-014 — 2026-12-03 — Isaac Newtoast: register loads through a pointer, I/O value test

**Status: accepted by the owner 2026-12-04** (DL-010), as proposed after two crew reviews (PR #1), including the mnemonic `TSTV` and its opcode 0x48. The option (a) setup step for 0x50/0x51 was decided on 2026-12-03 (below).

**Components:** Isaac Newtoast (ISA), microcode image (alias TBD), assembler/emulator (alias TBD), first machine (alias TBD)

### Context
After DL-011 and DL-012, a review listed what can still be added with new microcode ROM rows only. Two candidates replace frequent instruction pairs in existing code: `LD [p]` + `TAR r` (register load through a pointer) and `LD [IO:k]` + a branch (status polling that destroys A). Static counts over `lib/`, both games and `build/*.asm` (6,164 instruction lines): 36 `LD [p]; TAR r` pairs plus 4 two-byte pointer loads, and 74 `LD [IO:k]; Bcc` pairs.

### Decided

| Item | Decision |
|---|---|
| LD r,[p] / LD r,[p+] | **0x78–0x7F / 0x80–0x87**: r = opcode b2–b0 (register write select `WR=OPC`, as LD r,[IO:k]), operand b0 = pointer, other operand bits reserved. Microcode: address-setup step `ADDR=PTR`, then `ADDR=PTR BUS=MEM DEST=REG WR=OPC` (0x80–0x87 add `COUNT=PTR+` in the read step). 4 steps. Flags and A unchanged. `LD A,[p]` keeps 0x50/0x51 (sets Z N). The assembler rejects `LD XL,[X+]`, `LD XH,[X+]`, `LD YL,[Y+]`, `LD YH,[Y+]` (the pointer byte would load and count on the same edge) and a bare pointer (`LD R0,X`) |
| TSTV [IO:k] | **0x48** (mnemonic `TSTV`; `TST` already means "flags of A AND x" with C cleared): Z and N from the byte read; A, C and I unchanged; nothing written. Microcode: `ADDR=IO`, then `ADDR=IO BUS=MEM FLAG=NZ` with no bus destination (as CMP, the result latch captures the bus, R2-B2). 4 steps |
| Undefined encodings | `LD XL,[X+]` / `LD XH,[X+]` (0x84/0x85 with operand b0 = 0) and `LD YL,[Y+]` / `LD YH,[Y+]` (0x86/0x87 with b0 = 1) are listed as undefined in freeze note 5. The assembler rejects them, the disassembler shows them as `DB` marked undefined, and the emulator records the first one in `CPU.undefined` (checked by `tests/game_sim.py` and `tests/ntf_check.py`). The emulator and the microcode model let the count win; on the hardware the result is undefined |
| Hardware requirement | The result latch (R2-B2) and the N flip-flop must be clocked from the FLAG decode, independent of the DEST field. TSTV is the first row that sets flags from a memory read with no bus destination (`FLAG=NZ`, `DEST=NONE`). Flag rows with no destination already exist for ALU results (TST #imm 0x21, CMP #imm 0x2F, CMP r,r 0x37, CMP A,[IO:k] 0x77, all `FLAG=ALU_NZC`), so this is not new, but it becomes a written requirement for the schematics |
| Revision | Added to rev 4 before the owner's sign-off. Additive: 0x48 and 0x78–0x87 run HLT today; no program uses them. Reserved opcodes 0x17, 0x1C–0x1E, 0x57 untouched. `tests/spec_probe.py` "unused opcode" probe moves from 0x78 to 0x88 |
| Hardware | None. Counts: 114 instruction lines, 51 mnemonics (+TSTV), 115/256 opcodes, 28,912/65,536 encodings |

### Rationale
- **LD r,[p]:** one instruction instead of `LD [p]` + `TAR r` (4 + 3 steps with the option (a) setup step), keeps A and the flags, and loads a pointer from a table in two instructions (`LD YL,[X+]` / `LD YH,[X+]`). The register cannot go in operand b5–b3 as for ST r,[p]: the WR field has no operand-middle select, so r sits in the opcode (16 opcodes).
- **Setup step from the start:** a pointer into the I/O page reads a port. Without the setup step that read is the failing path found in the DL-011 amendment (294/250 ns with the modelled hole decode); with it, the read step is the existing 173 ns port read.
- **TSTV:** busy-waits and joystick tests (`w: TSTV [IO:STATUS]` / `BMI w`) without destroying A. It saves no steps against `LD [IO:k]` (both 4); the gain is the A reload it avoids.
- **Timing** (`tests/timing_b2.py`, required rows, address set up one step earlier, figures from `tests/datasheets/`): RAM -> register R0–R3 45 + 45 + 23 + 23 + 50 (CS18LV02565-70 tOE) + 25 (574 setup) = 211/250 ns; RAM -> pointer byte XL..YH 45 + 45 + 23 + 23 + 50 + 38 (SN74HC161 data setup before CLK) = 224 (+26); flash table -> pointer byte 45 + 45 + 23 + 23 + 35 (SST39SF010A TOE) + 38 = 209; fast RAM -> flags 211 (74HC74 setup 25); port -> flags 45 + 45 + 58 + 25 = 173. Same RAM /OE gating assumption as the DL-011 amendment (two gate levels). Flash /OE gating is not decided anywhere: the flash row assumes the same two gate levels (conservative, since flash needs no I/O-hole term). For XL..YH the destination is the pointer counter's parallel load: SN74HC161 (TI SCLS297D, saved in `tests/datasheets/`) at 4.5 V, −40..85 °C: data setup 38 ns, /LOAD setup 34 ns (decode path, not critical), hold 0 ns. The same figure applied to existing loads into the pointers: POP p (0x67, RAM read right after the address switch to SP) 45 + 58 + 23 + 70 + 38 = 234/250 (+16; 243, +7, with the address bus at 150 pF); LD XL..YH,[IO:k] from a port 45 + 45 + 58 + 38 = 186. All pass; rows added to `tests/timing_b2.py`.

### Owner decision 2026-12-03: setup step for LD A,[p] / [p+] (0x50/0x51), option (a)
**Reversed by DL-016 (2026-12-04):** ports are selected from IRL, a pointer never reads a port, and these setup steps (and those of LD r,[p] and the `[IO:k]` loads and stores) are removed.

**Decided by the owner** (the rest of this entry was accepted on 2026-12-04). `LD A,[p]` / `[p+]` get the address-setup step: `ADDR=PTR`, then `ADDR=PTR BUS=MEM DEST=A FLAG=NZ` (0x51 counts in the read step). 3 -> 4 steps; semantics and flags unchanged. After this, every read through a pointer or `[IO:k]` has a setup step (R3-B1 rule, no exceptions; stack reads through SP are not affected, the stack never lives in the I/O page).

Why: the old 3-step `LD A,[p]` reading the I/O page through a pointer fails timing with the modelled hole decode (294/250 ns; even a one-level hole decode gives 248, +2). With the setup step: port -> A 173/250 ns, RAM -> A 211/250 ns (required rows in `tests/timing_b2.py`). Measured on the emulator before the change (dynamic counts, main program, full runs):

| Run | Clock steps (3-step LD A,[p]) | 0x50/0x51 executed | +1 setup step | `LD [p]; TAR r` pairs | LD r,[p] saving (3 steps per pair after this change, upper bound) |
|---|---|---|---|---|---|
| doom8 | 12,205,586 | 422,807 | +3.46 % | 113,108 | −2.78 % |
| doom8v3 | 159,344,041 | 5,707,525 | +3.58 % | 2,108,724 | −3.97 % |
| game_sim (snake loop) | 3,799 | 2 | +0.05 % | 0 | 0 |

Rewriting the pairs to LD r,[p] (hand edits in the game sources, only where A and Z N are dead afterwards) nets doom8v3 about −0.4 % and doom8 about +0.7 % against the old totals. The same runs had **zero** pointer reads or writes into 0xFF00–0xFF1F, and no source sets a pointer to a port address, so no program changes behaviour; but `PEEK(addr)` with a variable address, NTF pointers and assembly routines can still produce such reads.

Verified after the change: doom8 12,628,393 clock steps (+422,807, exactly one per 0x50/0x51), doom8v3 165,051,566 (+5,707,525); same instruction counts, both games `PROBLEMS: 0`, microcode lockstep OK. Stdlib `puts`: 699 -> 705 steps for 5 characters (`ASSEMBLER.md`); the measured NTF figures in `FORTRAN.md` execute no `LD [p]` and are unchanged.

Rejected: (b) keep 3 steps with a rule "ports only through `[IO:k]`": cannot be checked at assembly or compile time, and a violation fails silently on the hardware (wrong byte, brief RAM/port driver overlap). (c) defer until the I/O-hole decode exists: even a one-level decode leaves +2 ns, so it would end in (a) or (b) after the ROMs are burned.

### Rejected alternatives
- **LD r,[p] without a setup step** (3 steps): fails on an I/O-page pointer, same as 0x50/0x51 today.
- **r in operand b5–b3** (one opcode pair): needs a new WR select value (a 2-bit field that is full), so a hardware change.
- **TST [IO:k] as the spelling:** reads as the existing A-AND test and clears C in that form.
- **TSTV r, TSTV [p], PUSH #imm, ALU A,POP, JMP [p+]:** possible with ROM rows only, but few or no uses in existing code (static hits: TSTV r 3, TSTV [p] 14, PUSH #imm 4, ALU A,POP 0; JMP [p+] not counted, jump tables are covered by LD r,[p+]). Not in this entry.

### Consequences / follow-ups
- Reprogram the microcode flash from the new images (rom0..rom3 change; the 0x50/0x51 rows change with option (a) too).
- Verified 2026-12-04: all 15 `tools/loop.sh` stages pass with DejaVu Sans Mono 2.35 mapped to the scripts' Linux font path; doom8v3 regenerated its assets byte-identical to the committed `.inc` files. Repeated independently 2026-12-04 on Linux with the system DejaVu Sans Mono (no font mapping): 15/15 stages pass.
- Pointer writes into the I/O page were reviewed with this entry and turned out to be a separate, existing issue (stores and pushes that switch the address source in the write step); moved to "Open items" below. It does not block this entry.
- Updated: `isaac_newtoast.isa`, `isaac_newtoast.py` (decode, execute, assembler checks, flag lint), `microcode.py`, `tools/disasm.py`, `tests/test_cpu.py` (3 new `test_dl014_*`), `tests/spec_probe.py`, `tests/timing_b2.py`, `ASSEMBLER.md`, `isaac_newtoast_opcode_plan.md`, `isaac_newtoast_isa_rev3_decisions.md`, registry, README, hand-over, `build/` images and tables.
- Backlog: NTF and the games can use LD r,[p] and TSTV (not done yet).
- Done 2026-12-03 (review item): TI SN74HC161 datasheet saved in `tests/datasheets/sn74hc161.txt`; the XL..YH load rows now use its 38 ns data setup (margin 26 ns, was a 25 ns placeholder).

---

## DL-015 — 2026-12-04 — Isaac Newtoast: only [IO:k] stores write a port (port write strobe qualified with ADDR=IO)

**Partly replaced by DL-016 (2026-12-04):** the `ADDR=IO` requirement stays (now inside PORT); pointer and stack accesses to 0xFF00–0xFF1F now reach RAM instead of having no effect, and pointer reads no longer read ports. `CPU.dropped_store` became `CPU.port_range_ptr`.

**Components:** Isaac Newtoast (ISA), CPU board (port write strobe logic, alias TBD), assembler/emulator (alias TBD), microcode model, NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
The DL-014 review found an existing issue (open item "Port write strobe vs address change", 2026-12-03). Some stores switch the address source in the write step itself: the pointer stores `ST [p]` / `[p+]`, `ST r,[p]` / `[p+]` (0x52, 0x53, 0x58, 0x59), and the SP pushes (0x19 CALL p, 0x1A CALLP, 0x60 PUSH r, 0x62 PUSH A, 0x64 PUSHF, 0x66 PUSH p, 0xFE BRK, interrupt entry). For these stores the port write select settles at 211 ns, but the second-half strobe starts at 125 ns (R3-S3). That causes two problems:
- A pointer store into 0xFF00–0xFF1F gets a late, short strobe.
- The I/O-hole decode can glitch during the address change of *any* such store, and a phase-qualified strobe passes the glitch to a port.

The owner chose option **w2** on 2026-12-04.

### Decided

| Item | Decision |
|---|---|
| Hardware requirement | Every port write strobe is the decoded port select AND the second half of the step AND the **`ADDR=IO` address-source enable**. The enable comes from the pre-decoded ADDR enables in the pipeline register (R3-B1). It is valid 45 ns after the edge, before the strobe starts at 125 ns (+80 ns; +35 ns if it were decoded after the register with one 74HC138), and it is stable for the whole step. Port read enables are unchanged |
| ISA behaviour | Only `[IO:k]` stores write a port: `ST [IO:k]`, `ST F,[IO:k]`. A store through a pointer or SP into 0xFF00–0xFF1F has **no effect**: no port strobe, and RAM is off in the I/O hole. Reads through a pointer still read the port (DL-014 setup step). Freeze note 11 says so |
| Emulator | `CPU.wr(a, v, io=False)`. Only the `[IO:k]` store paths pass `io=True`. Any other store into the port range is dropped and the first one is recorded in `CPU.dropped_store` (pc, address). `tests/game_sim.py` and `tests/ntf_check.py` fail on it. The microcode model writes a port only in a step with `ADDR=IO` |
| NTF | No change in code generation. Port variables, `OUTP` and `POKE` with a constant address already use `[IO:k]`, and `AT` cannot place an object in the port range. `POKE` with a variable address into 0xFF00–0xFF1F has no effect (`FORTRAN.md`) |
| Revision | Added to rev 4 before the owner's sign-off. Steps and encodings are unchanged, and so are the ROM images |

### Rationale
- **No step cost**, and it removes the glitch risk for pushes and interrupt entry too. w1 (an address-setup step for the four pointer stores) would cost +1.42 % clock steps in doom8 and +1.21 % in doom8v3, and still leave the push glitch.
- **One extra AND input per strobe**, on a signal the pipeline register already provides; there are no schematics yet, so nothing has to be reworked.
- **No program is affected:** no pointer or stack store into the port range in doom8, doom8v3, the snake loop or the NTF test programs (measured, see below).

### Rejected alternatives
- **w1** (setup step for the pointer stores, 4 -> 5 steps): costs steps and leaves the glitch risk on pushes and interrupt entry.
- **w3** (w1 and w2): w2 alone already blocks every non-`[IO:k]` store from a port, so the step cost of w1 buys nothing for the ports.

### Consequences / follow-ups
- Schematics: add the ADDR=IO term to the port write strobe gating (CPU board).
- Updated: `isaac_newtoast.isa` (freeze note 11), `isaac_newtoast.py`, `microcode.py` (model only; ROM images unchanged), `tools/disasm.py` (debugger write hook), `tests/test_cpu.py` (`test_dl015_port_writes_need_io_address`), `tests/game_sim.py`, `tests/ntf_check.py`, `tests/timing_b2.py` (required row "ADDR=IO enable", the 211 ns row is now informational), `ASSEMBLER.md`, `FORTRAN.md`, `SEQUENCER.md`, `isaac_newtoast_isa_rev3_decisions.md`, registry, README, hand-over.
- Verified (software, 2026-12-04, Linux): no pointer or stack store into the port range (`CPU.dropped_store` stays empty) in doom8 (2 CPU instances), doom8v3 (5, including the lockstep snapshots), `tests/game_sim.py` and every `tests/ntf_check.py` program; both games `PROBLEMS: 0`. `test_dl015_port_writes_need_io_address` fails if either the emulator or the microcode model lets a pointer store or push reach a port (checked by mutation). Full `tools/loop.sh`: 15/15 stages pass (73 unit tests), microcode ROM images unchanged.

---

## DL-016 — 2026-12-04 — Isaac Newtoast: ports only through [IO:k], port select from IRL (no I/O-hole decode)

**Components:** Isaac Newtoast (ISA), CPU board (port select and RAM gating, alias TBD), microcode image (alias TBD), assembler/emulator (alias TBD), NTF Fortran-subset compiler (working name, alias TBD), first machine (alias TBD)

### Context
Hardware review on 2026-12-04 (owner request: changes that add a part or two, or take some space, but simplify the circuit a lot). Ports were selected from the address bus: an I/O-hole decode of A15–A5 (0xFF00–0xFF1F) enabled the port 138s and gated RAM /OE and /WE. That decode was never designed; `tests/timing_b2.py` modelled it as 3 gate levels (69 ns). Because it sits after the address bus, every port access and every pointer read that could hit a port needed an address-setup step (R3-B1, DL-014 option (a)), and DL-015 had to block pointer stores from the port strobes.

`[IO:k]` instructions already carry k in IRL, the instruction's low byte, which is static from the fetch. The address-source decode already gives `ADDR=IO` from the pipeline (pre-decoded, R3-B1). Together they select a port without looking at the address bus.

The owner approved the change on 2026-12-04, including the partial reversal of DL-014 option (a) and DL-015 below.

### Decided

| Item | Decision |
|---|---|
| Port qualifier | **PORT = `ADDR=IO` AND k < 0x20.** One 74HC02 NOR2 per port 138 half: (pre-decoded `/ADDR_IO`, static IRL term "k >= 0x20", split by IRL b3). Valid 68 ns after the edge (574 45 + NOR2 23), stable for the step |
| Port read select | 74HC138: A–C = IRL b2–b0, G1 = PORT, /G2A = /MEMRD (BUS decode). Not phase-gated (R3-S3 rule for data-bus sources) |
| Port write strobe | 74HC138: A–C = IRL b2–b0, G1 = PORT, /G2A = /MEMW (DEST decode), /G2B = second-half phase. Includes the DL-015 `ADDR=IO` requirement |
| RAM gating | RAM /OE = /MEMRD OR PORT; RAM /WE gated with NOT PORT. RAM /CE unchanged (NOT A15). **No address-bus I/O-hole decode** |
| ISA behaviour | Only `[IO:k]` instructions with k < 0x20 reach a port, **reads and writes**. Every pointer, stack or fetch access to 0xFF00–0xFF1F is an ordinary RAM access (32 bytes of RAM). `[IO:k]` with k < 0x20 never touches that RAM. Freeze note 11 |
| Steps | Address-setup step removed: `LD A,[p]` / `[p+]` (0x50/0x51), `LD r,[p]` / `[p+]` (0x78–0x87), `LD A,[IO:k]` (0x54), `LD r,[IO:k]` (0x68–0x6F), `LD F,[IO:k]` (0x47), `TSTV [IO:k]` (0x48): 4 -> 3. `ST [IO:k]` (0x55), `ST F,[IO:k]` (0x46): 5 -> 4. `ALU A,[p]` (0x22/0x23) and `ALU A,[IO:k]` (0x70–0x77) keep theirs: the RAM -> 86 -> B latch path after an address change is 246/250 ns and fails at 150 pF (DL-011 amendment) |
| Emulator | `CPU.rd(a, io=False)` / `CPU.wr(a, v, io=False)`: only the `[IO:k]` paths pass `io=True` and reach `port_read` / `port_write`; everything else is memory. The first pointer or stack access to 0xFF00–0xFF1F is recorded in `CPU.port_range_ptr` (pc, address) as a debug aid (it is legal, but probably meant a port); replaces `CPU.dropped_store`. `tests/game_sim.py` and `tests/ntf_check.py` fail on it |
| Microcode | ROM rows of the opcodes above lose their `ADDR` setup step. **All four ROM images change** (re-burn if already programmed) |
| NTF | No code-generation change. Port variables, `INP`, `OUTP`, and `PEEK` / `POKE` with a constant address use `[IO:k]`. `PEEK` / `POKE` with a variable address go through a pointer and reach RAM, never a port (`FORTRAN.md`) |
| Revision | Folded into rev 4 before the owner's sign-off, as DL-014 and DL-015. No opcode or encoding change |

**Reverses in part:** DL-014 option (a) (setup step on 0x50/0x51, "a pointer into the I/O page reads a port") and the DL-015 wording ("a pointer or stack store into the port range has no effect; reads through a pointer still read the port"). The DL-015 hardware requirement (port write strobes need `ADDR=IO`) is kept; it is now part of PORT.

### Rationale
- **Fewer steps.** Measured on the emulator, main program, full runs, 2026-12-04: doom8 12,628,393 -> 11,736,471 clock steps (−891,922, **−7.06 %**), doom8v3 165,051,566 -> 152,955,939 (−12,095,627, **−7.33 %**); same instruction counts. NTF snake (opcode histogram on the old microcode) 14,750 -> −964 (**−6.54 %**). Stdlib routines, measured CALLP to return: puts (5 chars) 804 -> 723, putc 147 -> 132, puthex 363 -> 333, mul8 (255*255) 581 -> 564.
- **Simpler circuit (estimate, no netlist).** The hole decode needs an 11-input match on A15–A5 (about 10 two-input gates, 3 packages) wired to 11 address-bus lines. PORT needs the static IRL term (b7–b5, b3 split) and one NOR2 per port 138 half: about 6 gates, 2 packages, 5 IRL lines. Saves about 1–2 packages and the address-bus taps; no new part type (74HC00/02/138 only).
- **No bus overlap from a pointer.** The DL-014 rejection of a "ports only through `[IO:k]`" rule (option b) named two hardware faults: a wrong byte and a brief RAM/port driver overlap. With PORT the overlap cannot happen: a pointer access never enables a port driver, and an `[IO:k]` port access disables RAM /OE (PORT 68 ns, before /MEMRD at 90 ns). What remains of option (b)'s objection: a pointer access meant for a port cannot be found at assembly or compile time and reads or writes RAM instead. Measured: no program does it (below), and the emulator reports it at run time.
- **Freeze note 11 gets simpler:** a `[p+]` run past 0xFEFF reaches RAM, not a port, so the "no buffer may end at 0xFEFF" restriction is gone.

Timing (`tests/timing_b2.py`, required rows, TI SN74HC 4.5 V −40..85 °C maxima and CS18LV02565-70 / SST39SF010A-55 from `tests/datasheets/`):

| Path | Rows | Total / budget |
|---|---|---|
| PORT before the second-half strobe | 574 45 + 74HC02 23 | 68 / 125 |
| /MEMW at the port write 138 before the strobe | 574 45 + 138 45 | 90 / 125 |
| port -> A | 574 45 + 138 BUS decode 45 + 138 enable->Y 39 + device 245 ten 58 + 574 setup 25 | 212 / 250 |
| port -> N/Z flags (TSTV, LD F) | as above, 74HC74 setup 25 | 212 / 250 |
| port -> XL..YH | as above, SN74HC161 data setup 38 | 225 / 250 |
| port -> 86 -> B (ALU A,[IO:k], keeps its setup step) | 45 + 45 + 39 + 58 + 25 + 25 | 237 / 250 (246 at 150 pF) |
| RAM -> A / R0–R3 after the address change | 574 45 + 245 ten 58 + 74HC00 23 (RAM /CE) + tACE 70 + 574 setup 25 | 221 / 250 |
| RAM -> XL..YH after the address change (= POP p) | 45 + 58 + 23 + 70 + 38 | 234 / 250 (243 at 150 pF) |
| flash table -> XL..YH after the address change | 45 + 58 + TAA 55 + 38 | 196 / 250 |
| read-enable paths in the same step (/MEMRD -> RAM /OE -> tOE) | 45 + 45 + 23 + 23 + 50 + setup | 211–224 / 250 (flash 209) |

Assumptions: peripheral boards receive per-port strobes from the CPU board's port 138s (DL-002 latch-and-flag interface) and do not decode the address bus themselves; RAM /OE uses two gate levels (74HC02 + 74HC00, no 74HC32 datasheet saved); flash /OE gating is assumed equal to RAM /OE; breadboard wiring capacitance is not included. The bench clock sweep decides.

### Rejected alternatives
- **Keep the address-bus hole decode and the setup steps** (status quo): more gates on the address bus and 7 % more clock steps, for pointer access to ports that no program uses.
- **Faster hole decode instead** (one gate level): not buildable for 11 bits with 2-input gates, and even one level leaves the old 3-step pointer read at 248/250 ns (DL-014).
- **Also drop the setup step of ALU A,[p] / ALU A,[IO:k]:** RAM -> 86 -> B after the address change is 246/250 ns and fails at 150 pF (255).

### Consequences / follow-ups
- Schematics (CPU board): PORT gates as above; no hole decoder. Peripheral boards take port strobes only.
- Microcode ROM images: all four changed; burn these, or re-burn if the DL-015 images were already programmed.
- Updated: `isaac_newtoast.isa` (step counts, freeze note 11, header), `microcode.py`, `isaac_newtoast.py`, `tests/test_cpu.py` (`test_dl016_ports_only_through_io`, `test_stack_access_in_io_window_reads_ram`, step counts in the DL-011/012/014 tests), `tests/timing_b2.py`, `tests/game_sim.py`, `tests/ntf_check.py`, `ASSEMBLER.md` (DL-016 rule, step counts, stdlib table re-measured), `FORTRAN.md` (PEEK/POKE; measured runtime figures marked as pre-DL-016 upper bounds), `SEQUENCER.md` (PORT row), `isaac_newtoast_opcode_plan.md`, `isaac_newtoast_isa_rev3_decisions.md`, registry, README, hand-over, `build/` images and table.
- Verified (software, 2026-12-04, Linux): no pointer or stack access to 0xFF00–0xFF1F (`CPU.port_range_ptr` stays empty) in doom8 (2 CPU instances) and doom8v3 (5, including the lockstep snapshots); both `PROBLEMS: 0`, microcode lockstep OK; `tests/game_sim.py` and `tests/ntf_check.py` check it in `tools/loop.sh`.

---

## DL-017 — 2026-12-04 — Isaac Newtoast control unit: step-1 decode (branches 2 steps, ALU A,#imm 3 steps)

**Status: accepted by the owner 2026-12-04** (chosen in the 2026-12-04 working session, merged as PR #10, approved by the owner afterwards).

**Components:** CPU board (control unit, alias TBD), microcode image (alias TBD), Isaac Newtoast (step counts only), assembler/emulator (alias TBD), first machine (alias TBD)

### Context
Hardware review on 2026-12-04, second round of the owner request "changes that add a part or two, or take some space, but help a lot" (the first round was DL-016). A clock-step profile of doom8v3 (40 gameplay frames, 5,349,485 clock steps, emulator, DL-016 microcode) showed where the time goes:

| Step kind | Share |
|---|---|
| Fetch (step 0 opcode, step 1 operand; every instruction) | 58.5 % |
| Execute steps | 36.7 % |
| tWR hold steps after writes (memory 1.97 %, ports 1.86 %) | 3.8 % |
| Address-setup steps (ALU A,[p]) | 0.9 % |

So removing the hold or setup steps with extra parts gains at most about 4 %. The fetch is the large share, but its two steps are structural: the microcode ROM is read one step ahead, so the step-1 word is prefetched with the old opcode and must be the same in every row. During that step, though, IR_H already holds the new opcode and the data bus carries the operand byte. A small hardware decode of IR_H in step 1 can do the one step of work that branches and `ALU A,#imm` need after the fetch.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| S1 | Control bit 31 (was spare) is set in the step-1 word of every row. Pull-down at reset (pipeline /OE high). Never set in other steps or in the interrupt-entry rows (checked by `microcode.py`) |
| Group decode | 74HC138: A–C = IR_H b5–b3, G1 = S1, /G2A = IR_H b7, /G2B = IR_H b6. /Y2 = /BR1 (0x10–0x17), /Y5 = /IMM1 (0x28–0x2F). Valid 90 ns into step 1 |
| Branches 0x10–0x16 | PCL /LOAD = NOR2(L0, L1), L0 = the microcode PCL load term, L1 = NOR2(/BR1, W), W = complement output of the existing condition 74HC151 (select IR_H b2–b0). The load overrides the PC+ count of step 1 (74HC161 synchronous load); PCH still takes the PCL carry, so the target is in the page of the next instruction, as before. END_EFF = SEQ=END OR BR1_OK ends the instruction after step 1 (next step 0, interrupt sampling). **3 -> 2 steps** |
| Reserved 0x17 | Excluded: BR1_OK = NOR2(/BR1, EX17), EX17 = NOR2(NAND2(b2, b1), NOR2(b0, b0)); 151 D7 tied low. 0x17 still runs its HLT row |
| ALU A,#imm 0x28–0x2F | B load enable = NAND2(/DEST_B, /IMM1) (then the usual second-half qualification): B <- operand through the 74HC86 in step 1. Invert for SUB, SBC, CMP: 74HC153 half (select IR_H b2 b1; C0 = 0, C1 = 1, C2 = 0, C3 = IR_H b0; /G = /IMM1), merged with the microcode invert by one 74HC86 gate (never both 1). The ROM row keeps only the ALU -> A step. **4 -> 3 steps** |
| Unchanged | Encodings, semantics, flags, the step-1 word itself, every other row (TST #imm 0x21 keeps 4 steps, LDI keeps 3). Isaac Newtoast stays rev 4: step counts describe the microcode, not the ISA (freeze note 1). Whether this needs an ISA revision number under DL-010 is the owner's call |
| Parts (ESTIMATE, no netlist) | +1 74HC138, +1 74HC153 half, about 2 packages of 74HC00/74HC02 (2 NAND2, 6 NOR2), +1 74HC86 gate; the existing 74HC151 gets its W output used and D7 tied low |
| Microcode | All four ROM images change (bit 31 and the rows 0x10–0x16, 0x28–0x2F). **Burn the DL-017 images** (re-burn if DL-016 images were programmed) |

### Rationale
- **Measured, full runs, main program, emulator, 2026-12-04** (same instruction counts, PROBLEMS: 0): doom8 11,736,471 -> 10,661,429 clock steps (−1,075,042, **−9.16 %**); doom8v3 141,623,555 -> 129,627,575 (−11,995,980, **−8.47 %**). Gameplay frames: doom8 107,996 -> 98,090 steps avg (37.0 -> 40.8 fps CPU-bound at 4 MHz); doom8v3 128,785 steps avg (31.1 fps; max 180,306) -> 117,872 (33.9 fps; max 165,852), 1090 frames, same 685 port writes avg.
- Stdlib, CALLP to return (one busy poll per port wait, as in `tests/test_cpu.py`): gotoxy 51 -> 50, putc 132 -> 124, puts (5 chars) 723 -> 672, puthex 333 -> 308, mul8 (255*255) 564 -> 532, rand 29 -> 27.
- About 4 packages for 9 % — more than the "one or two parts" of the request, but no other candidate came close (rejected alternatives below), and no CPU board wiring exists yet to redo.

Timing (`tests/timing_b2.py`, DL-017 section; TI SN74HC 4.5 V −40..85 °C maxima, CS18LV02565-70, SST39SF010A-55; the 74HC151 datasheet was added to `tests/datasheets/` for this entry):

| Path | Total / budget |
|---|---|
| B load enable before the second-half clock (574 45 + 138 45 + 74HC00 23) | 113 / 125 |
| Step-1 invert -> 86 -> B (… + 153 G->Y 24 + 86 25 + 86 25 + setup 25) | 189 / 250 |
| Operand (RAM) -> 86 -> B in step 1 (161 51 + address 245 tpd 26 + tAA 70 + 86 25 + setup 25) | 197 / 250 (205 at 150 pF) |
| Operand (RAM) -> PCL load (… + 161 data setup 38) | 185 / 250 (193 at 150 pF) |
| Branch condition -> PCL /LOAD (IR_H 45 + 151 select->W 63 + 2 × NOR2 23 + 161 LOAD setup 34) | 188 / 250 |
| END after step 1 -> next-step address -> microcode flash -> pipeline (90 + 2 × NOR2 + one assumed next-step gate 23 + TAA 55 + setup 25) | 239 / 250 |
| END after step 1 -> step counter /LOAD | 170 / 250 |

The next-step logic is not designed yet; the 239 ns row allows it one gate level. With two levels, drop the 0x17 exclusion (−23 ns; 0x17 then runs as a 2-step no-op instead of HLT). Breadboard wiring capacitance is not included; the bench clock sweep decides, as for every row.

### Rejected alternatives
- **End the write strobe before the step edge** (WE in the third quarter from an 8 MHz phase clock) to drop the tWR hold steps: at most −3.8 % (doom8v3), needs an oscillator that is not in the order and a clock-module and step-button redesign, and register-source stores (`ST r,[p]`, `PUSH r`; write data at 186 ns) miss tDW 30 ns against a WE that ends near 210 ns.
- **Drop the ALU A,[p] address-setup step** with a faster RAM /CE path: −0.9 %, and the pointer-high-byte case through a select mux still misses 250 ns.
- **16-bit-wide instruction fetch** (two RAMs, two boot ROMs): with this pipelined sequencer step 1 still has to exist, so it gains nothing without a sequencer redesign.
- **Also LDI r / LDI A in step 1**: 0.5–1.2 % more, three more gates to force the register-write select and DEST=REG; left for later.
- **0x17 as a 2-step no-op** (no exclusion gates): kept only as the timing fallback above; it changes a reserved opcode's behaviour.

### Consequences / follow-ups
- Schematics (CPU board, control unit): the step-1 decode block above (`SEQUENCER.md` §9); 151 D7 tied low; S1 pull-down.
- Microcode ROM images: all four changed; burn these.
- Updated: `microcode.py` (S1 field, step-1 decode in the micro-step and pipeline models, branch and ALU #imm rows, fetch-word and S1 checks), `isaac_newtoast.isa` (steps 2 and 3, header), `tests/test_cpu.py` (`test_dl017_step1_decode`, three step counts), `tests/rules_check.py` (2 steps allowed for branches only), `tests/timing_b2.py` (DL-017 rows), `tests/datasheets/sn74hc151.*`, `SEQUENCER.md` (§3, §4, §6, §8, §9), `ASSEMBLER.md` (stdlib table re-measured; its header now states the busy-poll condition the figures were always measured with), `FORTRAN.md`, `isaac_newtoast_opcode_plan.md`, registry, README, hand-over, `build/` images and table.
- Verified (software, 2026-12-04, Linux): `microcode.py` PROBLEMS 0 (7,020 single-opcode lockstep runs, 200 random programs with IRQ and NMI, pipeline lockstep from the ROM images); a deliberately broken step-1 invert is caught by the lockstep (21 of 120 runs differ); `tools/loop.sh` 15/15 stages pass (74 unit tests, 114 instruction lines, 115/256 opcodes; doom8 and doom8v3 `PROBLEMS: 0`).

---

## DL-018 — 2026-12-05 — CPU board netlist (exhibition 1), simulated against the microcode model; revision 2 fits the 12-01 order

**Status: accepted by the owner 2026-12-07** (revision 2 as recorded here; see "Owner review 2026-12-07" at the end of this entry). Later CPU board changes have their own status: reset through the synchronizer's /PRE (DL-019, PROPOSED), program ROM image select jumpers (DL-028, details PROPOSED).

**Components:** CPU board (function name, alias TBD), microcode image (alias TBD, ROM images unchanged), first machine (alias TBD)

### Context
The owner moved the work from the ISA to the hardware on 2026-12-05 ("isa는 이쯤하고 하드웨어쪽 하자") and chose the CPU board netlist first, written as Python with generated outputs. The build is 2026-12-07/08; until then the repository had no schematic or netlist, only the block descriptions in `SEQUENCER.md`, DL-004, DL-016, DL-017 and the review notes, and part counts that were estimates.

Revision 1 of the netlist (139 ICs) was short against the 12-01 order for the CPU board alone (74HC32, 74HC02, 74HC138, 74HC153, 3 each). Writing netlist-accurate timing rows also showed five paths of revision 1 over the 250 ns step: N flag (279 ns), C flag (266 ns), the pre-decoded ADDR 139 after a step-1 branch end (283 ns), DEST=F flag loads from RAM after an address change (about 260 ns), and the X/Y address-enable OR on pointer-byte loads (259 ns). The owner then chose (2026-12-05) option (b): change the design to fit the CPU board to the stock, and buy extra parts only if they are strictly necessary or clearly worth it. Revision 2 (this entry) does that and fixes the five paths.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/cpu.py` is the CPU board wiring. Wire list, net list and parts count are generated from it (`hardware/report.py` -> `build/hw/`). A wiring change is made there and re-checked, never only in the generated files |
| Scope | CPU board: control store and sequencer, IR, A, B, R0-R3, ALU, flags, X, Y, PC, SP, program ROM, RAM, port decode, reset synchronizer, clock distribution, LEDs. Not included: clock module and control panel, I/O boards, video card, connectors |
| Clocking | Every clock edge is two gate levels after `CLK`: level 1 `CLKD1`, `CLKD2` (74HC08 AND with VCC) and `nCLKD1..3` (74HC04); level 2 a branch buffer (INV of `nCLKDn`), a gated clock `OR(/enable, CLKDn)` (74HC32) or `NAND(enable, nCLKDn)` (74HC00), or a decoder enabled by `CLKD2` (R0-R3 write clocks, N set/clear). Enables settle in the first half; write strobes are low in the second half only (R3-S3) |
| Sequencer | 74HC161 holds the next step; ROM A3-A0 = counter AND `/END_EFF` (one 74HC08 level); `END_EFF` = END OR reset OR `BR1_OK`; `EX17` = NOT NAND3(IR_H b2-b0) (74HC10) |
| Pre-decoded pipeline bits | Fifth pipeline 574: ADDR enables (74HC139 half with /G = `END_EFF`, PC bit forced on by an AND) and `/DEST3` (NAND with `/END_EFF`). At `END_EFF` the next word is FETCH0 in every row, so these bits are forced from `END_EFF` instead of waiting for the flash |
| Decoders | BUS: two 138s. DEST 0-7: one 138; DEST 8-11 (F, SPL, SPH, MEMW): a 139 half on the pre-decoded `/DEST3` (DEST 12-15 never encoded). COUNT: a 139 half, SP- = COUNT b2 (values 5-7 never encoded) |
| Register select | Read: three 153 halves (bus-read path is critical). Write: 157s, first level OPLO/OPC feeds the R0-R3 write-clock 138 (/G2B = `CLKD2`), second level adds the pointer modes for a 139 half that gives the four pointer-byte /LOAD levels |
| Pointers | PTR+ = ENP of all eight X/Y 161s; ENT of the low stage = IR_L b0 select (no increment gates). X/Y address enables = OR(`/ADDR_PTR`, IR_L b0 or its inverse) after the pipeline (IR_L b0 loads on the same edge as the step-2 word, so it cannot be pre-decoded) |
| Memory | RAM /CE tied low; RAM /OE = NAND3(MEMRD, NOT PORT, A15), RAM /WE = NAND3(write pulse, NOT PORT, A15) (74HC10). Flash /CE = A15, /OE = `/MEMRD` |
| Ports | Write strobes `nPW0-15` for ports 0x00-0x0F (two 138s). **Read strobes `nPR0-7` from one 138 that does not decode IR_L b3: `/PRk` serves ports k and k + 8.** The defined read ports land on distinct strobes (6 DDATA -> /PR6, 7 STATUS -> /PR7, 9 KCOL -> /PR1, A JOY -> /PR2, D JOY2 -> /PR5). A read of a write-only port aliases a read port: `[IO:0xE]` (reserved) reads /PR6 = DDATA and so pops the ESP32 read FIFO; `[IO:0]`-`[IO:5]`, `[IO:8]`, `[IO:0xB]`, `[IO:0xC]` read whatever device is on that strobe (undefined, as before). Ports 0x10-0x1F not decoded: reads give 0xFF from the bus pull-ups, writes do nothing, RAM still gated off |
| Flags after DEST=F (microarchitecture change) | DEST=F (POP F, RTI, LD F) loads the bus byte into the result latch (the R2-B2 Z latch); Z, C, N, I load from the latch in the **next** step (`F_LOAD_D` flip-flop). N takes it through /PRE or /CLR (a 74HC139 half enabled by `CLKD2`, second half of the step), because N's normal input is bus bit 7 directly with no mux. Z and I get one 157 input mux each, C comes from a 74HC151 (SEC 1, carry AND add-select, A0, CLC 0, latch b1) |
| Microcode rule (new) | The step after a DEST=F step has FLAG = NONE and does not use BUS=F, BUS=ROR, CUSE or S1. True for every word of the DL-017 images; `hardware/check_cpu.py` checks it statically |
| COND gate | Not built. Bit 28 (COND) is 0 in every word since DL-017; `hardware/check_cpu.py` fails if it is ever set. PCL /LOAD = AND(`/D_PCL`, NAND(BR1, COND_OK)) |
| LEDs | 192 LEDs in 25 groups (DL-004 rules), colours within the order: 96 red, 60 green, 36 yellow. The pre-decoded register has none (pipeline register 1 shows the ADDR field) |

### Deviations from earlier documents
- **SEQUENCER.md section 8 rule "74HC74 /PRE, /CLR: do not use"** (it was written for EI/DI/CLC/SEC from the FLAG field, which would glitch with the field). The N flag uses /CLR and /PRE only for the delayed DEST=F load: the select inputs are the result latch (loaded at the previous edge) and `F_LOAD_D` (a flip-flop), both settled by 89 ns, and the pulse is the second half of the step (125 ns, tw needed 25 ns, SN74HC74). EI/DI/CLC/SEC still go through D and the clock.
- **Flags after DEST=F one step late** (above). Visible only to the step right after DEST=F, which the microcode never uses for flags (rule above). Programs see no difference: the next instruction starts at least one step later. Phase 2 (interrupts, DL-008): the I flag after RTI/POP F/LD F lands one step later than in the model; interrupt sampling must not read I in that step.
- **Port read aliasing** (above): `isaac_newtoast_isa_rev3_decisions.md` / DL-016 leave reads of write-only and reserved ports undefined, so no ISA change; the reserved port E reading DDATA must be remembered when port E gets a function.

### Rationale
- **Verified by simulation** (`hardware/check_cpu.py`, 2026-12-05, Linux, revision 2): the netlist runs from the DL-017 microcode ROM images in lockstep with `microcode.PipeCPU` (port reads aliased like the board), comparing A, R0-R3, X, Y, PC, SP, Z C N I and IR_H after every clock step (Z C N I one step late after DEST=F), RAM and port writes at the end: 40 random programs (112,961 clock steps, 50 port writes), every `[IO:k]` form for k = 0x00-0x21 (32 port write strobes), `cpu_selftest` (4,587 steps, pass) and `apps` (104,817 steps, pass); no bus contention, no undefined value clocked into a register; microcode rules OK. Eight wiring faults injected into the revision-2 logic (N set/clear select, Z input mux, C source, pointer-byte select, COUNT decode, pre-decode PC force, pointer write select, R0-R3 write-clock enable) were all caught: three by the static checks, four by the lockstep in `cpu_selftest` or the port program, one (pointer write select, used by POP Y) only by the random programs.
- **Timing** (`tests/timing_b2.py`, datasheet maxima, new DL-018 rows, all PASS): C flag 242 ns, N flag 241 ns, step-1 END -> microcode -> pipeline 244 ns, pre-decoded bits 225 ns (normal) and 232 ns (forced at END_EFF), flag and result-latch enables 116/125 ns, A enable 115/125 ns, R0-R3 write select 83/125 ns, DEST=F from RAM and from a port into the result latch 202 and 212 ns, latch -> C 119 ns, latch -> N select 89/125 ns, X/Y pointer read -> pointer byte 240 ns (249 ns at 150 pF: margin 1 ns, the tightest row), RAM read via /OE gate 202 ns. **Not provable from the datasheets:** address setup (tAS = 0) for the four pointer stores that change the address in the write step (0x52, 0x53, 0x58, 0x59 step 2): the address is valid at 128 ns and RAM /WE falls four gate levels after 125 ns; TI gives no minimum delays. Bench item.
- **Pinouts from datasheets only:** every DIP pinout in `hardware/parts.py` was read from `tests/datasheets/` (TI SN74HC04, 08, 10, 32, 139, 193 added 2026-12-05; SN74HC10 SCLS083E). Assumption flagged there: the PLCC32-to-DIP32 adapter follows the JEDEC 32-pin PDIP pinout of the SST39SF010A (check one adapter with a meter).
- **LED load:** SN74HC574 VOH min 3.84 V at −6 mA (4.5 V, −40..85 °C), ±70 mA through VCC/GND; 8 LEDs at about 3 mA each (LED forward voltage not from a datasheet: UNVERIFIED) stay inside both.

### Parts (netlist count, CPU board only, revision 2)
131 ICs: 30 74HC245, 14 74HC574, 13 74HC161, 9 74HC138, 7 74HC157, 6 74HC153, 6 74HC32, 6 SN74HC08, 5 74HC00, 5 74HC86, 4 74HC04, 4 74HC74, 4 74HC193, 3 74HC02, 3 74HC139, 3 74HC151, 2 74HC283, 1 74HC10, 5 SST39SF010A, 1 CS18LV02565; 25 1k SIPs, 5 10k SIPs, 6 10k resistors, 192 LEDs; 32 breadboards in the proposed plan. **Within the 12-01 order for every part** (`build/hw/cpu_parts.md`). Left for the other boards: 74HC00 2, 74HC04 2, SN74HC08 2, 74HC10 2, 74HC32 2, 74HC86 1, 74HC138 1, 74HC139 1 (the video card's write-target select), 74HC157 5 (palette needs 4), 74HC161 23, 74HC574 18, 74HC74 12, 74HC193 2, 74HC283 2; **none** of 74HC02, 74HC151, 74HC153, 1k SIP, 10k SIP, yellow LEDs. **74HC245: 5 left, the order notes reserve 10 (video 9, joystick 2 1)**: short by 5 unless the 10 more the owner decided to buy on 2026-12-03 were bought (not recorded). The clock module, I/O boards and video card are not netlisted, so their glue logic is not counted.

### Rejected alternatives
- **KiCad schematic first:** no simulation from the schematic, and the build is two days away. A KiCad export from the Python netlist can come later.
- **Top-up order for the revision-1 shortages** (74HC32, 02, 138, 153 +3 each): the owner chose to fit the stock instead.
- **Mux-as-logic ALU (153 per bit as a 2-input function generator):** the two halves of a 74HC153 share their select lines, so it needs one package per bit (8), more than today's 4.
- **DEST=F loaded in the same step through input muxes (revision 1):** the mux in front of N and C put both flags over 250 ns and needed packages the order does not have.
- **Pre-decoding the X/Y address enables:** IR_L b0 is loaded on the same edge as the step-2 word that uses it, so it is not known one step early.

### Consequences / follow-ups
- **Owner decisions:** (1) review revision 2; (2) the delayed DEST=F flags and the new microcode rule; (3) COND gate dropped; (4) port read aliasing (port E reads DDATA); (5) the N flag /PRE, /CLR deviation; (6) 74HC245 for the whole machine (were the 10 bought?); (7) ports 0x10-0x1F undecoded (reads 0xFF); (8) keep the two address-bus LED buffers (DL-004) or drop them (−2 74HC245, −16 LEDs: this alone does not close the 245 gap).
- Next netlists: clock module and control panel, I/O boards on the port strobes (`nPR0-7`, `nPW0-15`), inter-board connector pinout, video card. They must fit what is left above.
- Bench items: address vs /WE for the pointer stores (tAS), clock sweep, hold margins (minimum delays are not in the datasheets), bus glitches with the logic analyzer.
- Updated: `hardware/` (new), `build/hw/` (generated), `tests/datasheets/` (SN74HC04, 08, 10, 32, 139, 193), `tests/timing_b2.py` (DL-018 rows, C path, RAM /OE gating, step-1 next-step logic as built), `tools/loop.sh` (stage `hw_cpu`), `tests/doccheck.py` (hardware datasheets present), `SEQUENCER.md` (section 8 and the new rule), registry, README, hand-over.

### Owner review 2026-12-07
**Accepted as proposed**, item by item (owner decisions above):

| # | Item | Owner decision |
|---|---|---|
| 1 | Revision 2 | Accepted |
| 2 | Z, C, N, I one step late after DEST=F; microcode rule "no flag use in the step after DEST=F" | Accepted. Phase 2 (DL-008): interrupt sampling must not read I in that step |
| 3 | COND gate | **Dropped** (not built; bit 28 stays 0 and spare, `hardware/check_cpu.py` keeps failing if it is set). Also closes the hand-over item "drop the COND gate or keep it" (found by the `tests/diag` fault run, 2026-12-04). Using COND later is a CPU board change |
| 4 | Port read aliasing (`/PRk` serves ports k and k + 8) | Accepted: no full read decode. A read of reserved port E reads DDATA (pops the ESP32 byte); remember it when port E gets a function |
| 5 | N flag through 74HC74 /PRE and /CLR (deviation from `SEQUENCER.md` section 8) | Accepted |
| 6 | 74HC245 for the whole machine | Closed by DL-031 (the 10 are in the 12-01 list; the top-up's x2 covers the rest) |
| 7 | Ports 0x10-0x1F not decoded (reads 0xFF, writes do nothing) | Accepted |
| 8 | Address-bus LED buffers (DL-004) | **Kept** (2 x 74HC245, 16 LEDs): the address on the LEDs is part of the exhibition. Machine-wide 74HC245: 37 used of 37 with the top-up, none spare |

No wiring or microcode change; `hardware/report.py` now labels the CPU wire list (`build/hw/cpu_wirelist.md`) as accepted. Updated with this review: registry, README, `hardware/README.md`, `hardware/cpu.py` docstring, `SEQUENCER.md` section 8 note, hand-over. Still bench items: address vs RAM /WE for the four pointer stores (tAS, not provable from the datasheets); one PLCC32-to-DIP32 adapter checked with a meter against the JEDEC pinout; clock sweep, hold margins, bus glitches.

---

## DL-019 — 2026-12-05 — Clock module and control panel netlist (exhibition 1); reset asserted through the synchronizer's /PRE

**Status: accepted by the owner 2026-12-07** (as recorded here, including the CPU board reset change; see "Owner review 2026-12-07" at the end of this entry). Whether the tone generator uses the offered divider is part of the DL-020 review.

**Components:** clock module (alias TBD), control panel (alias TBD), CPU board (function name, alias TBD: reset synchronizer changed), tone generator (alias TBD: optional prescaler offer)

### Context
After the CPU board netlist (DL-018) the owner asked to start the next netlist, the clock module and control panel (hand-over §6 "Next netlists": oscillator, 555, step, instruction step from `nD_IRH`, reset debounce). Earlier decisions fix the outline: DL-002 (4 MHz oscillator for FAST, NE555 with the knob in two ranges for SLOW, single step, glitch-free source switching with two 74HC74), DL-003 (panel on the 120 x 180 protoboard), DL-004 (no LEDs on clock lines), DL-006 (instruction-step button gating the clock until the next instruction boundary), R3-S5 (ISTART = the DEST=IR_H decoder line, active in fetch step 0), DL-008 (no interrupt hardware: the NMI and IRQ buttons of the order are not wired). After the CPU board, little glue logic is left (`build/hw/parts_summary.md`), and the owner wants to buy only what is really needed (DL-018). `tests/datasheets/` has no SN74HC14 and no NE555 datasheet, so neither a Schmitt-trigger debounce nor the 555 pinout can be checked here.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/clock.py` is the clock module wiring; `hardware/check_clock.py` simulates it driving the CPU board netlist; `hardware/report.py` writes `build/hw/clock_wirelist.md`, `clock_netlist.csv`, `clock_parts.md` and `parts_summary.md` (all netlisted boards vs the order) |
| Sources | FAST: the 4 MHz can oscillator (`OSC`). Jumper option: 2 MHz from divider bit 0 (exact 50 % duty) for the bench clock sweep. SLOW: NE555 astable, R1 1k, R2 = 1k + RV24 1M (wiper tied to one end), C = 10 nF fixed plus 1 uF switched in parallel by the RANGE toggle: about 72 Hz-48 kHz and 0.72-480 Hz (DL-002 formula). The capacitor is added in parallel instead of switched over, so the 555 never runs without a capacitor while the toggle is between its contacts |
| Source switch | Glitch-free 2:1 switch: per side two 74HC74 clocked on the falling edge of that side's own source; a side is enabled only when the other is off; `TB = NAND(NAND(OSC, FEN), NAND(CK555, SEN))`. FAST is used in the FAST position and **always in STEP mode** (a step press never waits for a slow 555 period); SLOW only in SLOW + RUN |
| Clock gate | `CLK = TB OR /EN`; EN (step pulse OR IRUN) comes from flip-flops on the rising edge of TB and settles while TB is still high. CLK has no short pulse, every run starts and ends on a whole step, and **a stopped CPU has CLK high** (first half of a step: no write strobe active; the LEDs show the state after the edge) |
| Panel (DL-003 protoboard) | Toggles: RUN/STEP, FAST/SLOW (SPDT, common to GND, both throws used, so no inverter), RANGE (1 uF on/off). Buttons: STEP, INSTRUCTION STEP, RESET (tact, to GND). Knob: RV24 1M. NMI and IRQ buttons: not wired (DL-008). Mute toggle: belongs to the tone generator |
| STEP | One clock period per press: the debounced level is edge-detected in the TB domain (two flip-flops); the pulse is one TB period long |
| INSTRUCTION STEP, RUN -> STEP | `IRUN` next = RUN position OR instruction-step pulse OR RESET OR (IRUN AND `/D_IRH` high). The clock module samples ISTART at the edge that ends the step, so the CPU **stops in fetch step 1** of the next instruction: IR_H holds the opcode about to run, the registers show the previous instruction's result. Switching RUN -> STEP finishes the current instruction the same way. Pressed in FETCH0 (only after single steps), it runs one step to fetch step 1 of the same instruction. A halted CPU never reaches FETCH0, so on HLT the clock keeps running until RESET (HLT ends only by reset in exhibition 1 anyway) |
| Debounce | Buttons are sampled by 74HC74s at `DCLK` = OSC / 65536 = 61 Hz (16.4 ms), from a 16-bit 74HC161 divider of the oscillator; a sample in the bounce reads either level, so each press gives one clean change if the bounce is shorter than 16.4 ms. No 74HC14 and no RC. Toggles are not sampled: their bounce only pauses or prolongs a run, and the switch and IRUN synchronize them |
| Panel lines | Switch to GND, **1k pull-up** on the clock breadboard (rising edge within the HC input transition limit, see Rationale), 5 mA per closed contact; the two SPDT toggles always have one throw closed (10 mA) |
| Reset (CPU board change) | The debounced button drives the CPU reset synchronizer's D (`RST_REQ`) **and its /PRE (`nRST_REQ`, new connector signal)**: RESET asserts at once, also with the clock stopped or at 0.7 Hz, and releases just after a clock edge (first step a full FETCH0, as before). RESET sets IRUN, so the clock runs out of reset by itself; in STEP mode the CPU then stops in fetch step 1 of the instruction at 0x0000. A reset during a write step can cut that write short and corrupt the byte; RAM is otherwise kept across reset |
| Power-on reset | None: press RESET after power-on (until then the CPU runs from random state and can write RAM and ports). A power-on reset needs a Schmitt input (74HC14, 3 on the order) plus an RC; it waits for the SN74HC14 datasheet in `tests/datasheets/` |
| Tone generator (offer) | `OSC` and `DIV_RCO1` (high for one oscillator period in 256) are brought out, so the tone board can clock its divider from OSC with `DIV_RCO1` as count enable instead of its own two 74HC161 (DL-006). PROPOSED to whoever designs the tone board |
| LEDs | None on the clock module (DL-004: none on clock lines; stock left: 0 yellow, 1 red, 2 green) |
| Connector to the CPU board | `CLK`, `RST_REQ`, `nRST_REQ` out; `nD_IRH` (ISTART), `RESET` in; GND. Place the clock breadboards next to CPU BB1 (clock distribution) with a short CLK wire |

### Deviations from earlier documents
- **CPU board reset synchronizer** (DL-018, `hardware/cpu.py`): /PRE was tied high; it now takes `nRST_REQ`. Asynchronous assertion, synchronous release. Affected and updated: `hardware/cpu.py`, `hardware/check_cpu.py` (drives `nRST_REQ`), `hardware/README.md`, `SEQUENCER.md` §4, the CPU wire list. Microcode, ISA and programs unaffected.
- **Debounce:** the CPU netlist comment and the order note ("74HC14: reset / debounce") assumed RC + 74HC14; the sampling debounce uses no 74HC14 (3 left unused).
- **DL-006 "one 74HC74 half gates the clock until the next instruction boundary":** the instruction step uses an IRUN flip-flop plus a two-flip-flop edge detector, and the boundary is fetch step 1 (the step after ISTART), because ISTART is only seen at the edge that ends fetch step 0.

### Rationale
- **Verified by simulation** (`hardware/check_clock.py`, 2026-12-05, macOS; combined netlist of the CPU board and the clock module, CPU in lockstep with `microcode.PipeCPU` from every reset release; time compressed: debounce clock divider bit 3, bounce 3 us, 555 at about 330 kHz): RUN FAST runs `cpu_selftest` to its pass halt (4,587 steps); STEP mode: reset ends in fetch step 1 at 0x0000 with one step, RESET asserts with the clock stopped, 25 bouncing STEP presses give one step each, 25 INSTRUCTION STEP presses each stop in fetch step 1; RUN -> STEP six times, each stopped in fetch step 1, then resumed, `cpu_selftest` passes; RUN at SLOW with three FAST/SLOW round trips (one with the toggle between its contacts for 20 us, several 555 periods) and a reset in the middle, `cpu_selftest` passes after it; one run with the real 61 Hz debounce clock and 5 ms of bounce: one step per press. In every run no CLK or TB pulse is shorter than half an oscillator period, no bus contention after reset. Fault injection (seven wiring faults): six caught by the simulation (IRUN clocked on the wrong edge, step pulse held to the next debounce sample, ISTART from the wrong decoder line, fast-side synchronizer on the rising edge, no RESET term in IRUN, CPU /PRE not connected); one not caught: removing the slow side's interlock, because the fast side drops out within two oscillator periods while the 555 is low, so the overlap never produces a short pulse. The interlock stays in the design.
- **Timing** (`tests/timing_b2.py`, DL-019 rows, datasheet maxima, all PASS): clock gate /EN settled while TB is high 94/125 ns; CPU edge -> ISTART -> IRUN D 234/250 ns; CPU edge -> RESET -> IRUN D 237/250 ns; switch enable settled while its source is low 68/125 ns; divider carry chain 195/250 ns. SN74HC74 and SN74HC161 fclock max 25 MHz at 4.5 V. Wiring delay between the boards is not included (16 ns margin on the ISTART path).
- **1k pull-ups:** SN74HC74 / SN74HC161 allow 500 ns input transition at 4.5 V. With 1k and an assumed panel-wire capacitance of at most 100 pF (UNVERIFIED), RC = 100 ns and the 10-90 % rise is about 220 ns; with 10k it would be about 2.2 us.
- **Sampling debounce:** uses parts with saved datasheets (74HC161, 74HC74) and stock that is left; no analog tuning; one divider serves all three buttons.
- **CLK high when stopped:** in the first half of a step no write strobe is active (they are second-half only, R3-S3), so a stopped CPU holds no RAM or port write.
- **STEP mode on the oscillator:** at 0.7 Hz a press shorter than a 555 period would be missed, and every step would wait up to 1.4 s.
- **Fetch step 1 as the stop point:** it uses the ISTART line decided in R3-S5 and needs no new CPU signal.

### Rejected alternatives
- **RC + 74HC14 debounce:** no SN74HC14 datasheet saved; RC values tuned by hand.
- **Stopping in FETCH0** by sampling `END_EFF` instead of ISTART: a new connector signal against the decided ISTART.
- **CLK low when stopped:** holds the second-half write strobes active for as long as the CPU is stopped.
- **Synchronous-only reset:** a press is missed when the clock is stopped, and at 0.7 Hz unless held for more than a period.
- **Switching the 555 between the two capacitors:** while the toggle is between its contacts the 555 has no capacitor and runs far above 48 kHz, into the CPU.
- **3.125 MHz (25 MHz / 8) as the fallback FAST clock:** needs the spare 25 MHz oscillator; the 2 MHz jumper covers the bench sweep for now.

### Parts (netlist count, clock module only)
15 ICs: 6 74HC74, 4 74HC161, one each of 74HC00, 74HC04, 74HC08, 74HC10, 74HC32; 7 1k pull-ups; 3 breadboards (BB33-BB35 in the plan). Not in the netlist: NE555, the 4 MHz oscillator, RV24 1M and knob, 2 x 1k (555), 10 nF, 1 uF, 3 tact switches, 3 toggles. **Within the 12-01 order.** Left after the CPU board and the clock module (`build/hw/parts_summary.md`): 74HC00 1, 74HC04 1, 74HC08 1, 74HC10 1, 74HC32 1, 74HC86 1, 74HC74 6, 74HC161 19, 74HC138 1, 74HC139 1, 74HC157 5, 74HC574 18, 74HC193 2, 74HC283 2; none of 74HC02, 74HC151, 74HC153. 74HC14 (3) unused.

### Consequences / follow-ups
- **Owner decisions:** (1) review DL-019; (2) the CPU board reset change (/PRE); (3) stop point fetch step 1; (4) STEP mode always on the oscillator; (5) no power-on reset for now, or save the SN74HC14 datasheet and add RC + 74HC14; (6) the prescaler offer to the tone generator.
- **Bench items:** oscillator duty cycle and output level (every half-step row assumes 125 ns); NE555 output high level against HC VIH 3.15 V and its edge rate (no NE555 datasheet saved; if low, a pull-up on the output); contact bounce shorter than 16.4 ms; panel-wire capacitance; CLK wire between the boards; the 555 range and knob end points.
- Next netlists: I/O boards on the port strobes, inter-board connector pinout (with the five clock signals above), video card, tone generator.
- Updated: `hardware/clock.py`, `hardware/check_clock.py` (new), `hardware/cpu.py`, `hardware/check_cpu.py`, `hardware/netlist.py` (1k pull-ups), `hardware/parts.py` (R1K), `hardware/sim.py` (net traces), `hardware/report.py` (per-board outputs, `parts_summary.md`), `build/hw/` (generated), `tests/timing_b2.py` (DL-019 rows), `tools/loop.sh` (stage `hw_clock`), `SEQUENCER.md` (§4 reset, §6 ISTART), `hardware/README.md`, registry, README, hand-over.

### Owner review 2026-12-07
**Accepted as proposed**, item by item (owner decisions above):

| # | Item | Owner decision |
|---|---|---|
| 1 | Clock module and control panel netlist | Accepted |
| 2 | CPU board reset synchronizer /PRE on `nRST_REQ` (asynchronous assertion, synchronous release) | Accepted. A reset during a write step can corrupt that byte |
| 3 | INSTRUCTION STEP and RUN -> STEP stop in fetch step 1 | Accepted |
| 4 | STEP mode always on the oscillator | Accepted |
| 5 | Power-on reset | **None for exhibition 1:** press RESET after power-on. Since this entry the SN74HC14 datasheet has been saved (`tests/datasheets/sn74hc14.txt`, with DL-022), but all three 74HC14 of the 12-01 list are used by the video card; an RC + 74HC14 power-on reset would take the top-up's only spare 74HC14 or another purchase. Possible later as a small add-on |
| 6 | `OSC` / `DIV_RCO1` offered to the tone generator | Accepted (the signals stay on the clock link); their use by the tone generator is DL-020 owner decision (2) |

No wiring change; `hardware/report.py` now labels the clock module wire list as accepted. Start-up step "press RESET after power-on" added to the bring-up list (`tests/diag/README.md`). Updated with this review: registry, README, `hardware/README.md`, `hardware/clock.py` and `hardware/cpu.py` docstrings, hand-over. Bench items unchanged (list above): oscillator duty and output level, NE555 output high level vs HC VIH and edge rate, bounce < 16.4 ms, panel-wire capacitance, CLK wire between the boards, 555 range and knob end points.

---

## DL-020 — 2026-12-06 — I/O board netlist (exhibition 1): ESP32 link, STATUS, keyboard, joysticks, beeper, tone generator

**Status: accepted by the owner 2026-12-07** (as recorded here, with the tone off switch of DL-032; see "Owner review 2026-12-07" at the end of this entry).

**Components:** I/O board (function name, alias TBD: new netlist), I/O coprocessor (alias TBD: hardware side of the ESP32 link), keyboard (alias TBD), joystick panels (alias TBD), beeper (alias TBD), tone generator (alias TBD: on the I/O board, uses the DL-019 prescaler offer), clock module (alias TBD: `OSC`, `DIV_RCO1` now used), CPU board (function name: no change)

### Context
After the clock module (DL-019) the hand-over's next netlist is the I/O boards on the CPU board's port strobes (`nPW0-15`, `nPR0-7`, DL-018). The port map and bits are fixed (DL-007, DL-013); DL-002 fixes the ESP32 interface style (latches and flags, the ESP32 never in a bus cycle, dividers out, 74HCT245 in), DL-005 / DL-006 the joysticks, beeper and tone generator. A first draft was written on 2026-12-05 before DL-019 was published (its own prescaler, row diodes, DDATA driven by the HCT245, STATUS sampled when the read starts); this entry replaces it. The SN74HC21, SN74HC125, SN74HC273 and SN74HCT245 datasheets were saved to `tests/datasheets/` for it.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/ioboard.py`; `hardware/check_io.py` simulates it (connector names against `cpu.py` and `clock.py`, the board alone, and with the CPU board netlist); `hardware/report.py` writes `build/hw/io_wirelist.md`, `io_netlist.csv`, `io_parts.md` and adds the board to `parts_summary.md` |
| TX latch (ports 0-6, W) | Every write to ports 0-6 (video 0-3 included, so the ESP32 mirrors the screen, DL-004 / DL-013) is latched on the rising strobe: `nTXW` = AND of `nPW0-6` (74HC21 + 74HC08); two 74HC273 hold the byte and the port number (`AB2-AB0`); a 74HC74 sets TXBUSY. The ESP32 reads them and pulses `nTXACK` low, which clears TXBUSY (RESET clears it too) |
| DDATA (port 6, R) | The ESP32 waits for RXRDY = 0, sets `RXD0-7`, then pulses `nRXSET` low: the falling edge latches the byte into a 74HC574 (`nRXSET` inverted to its clock), the low level sets RXRDY (74HC74 /PRE). The 574 drives the data bus on `nPR6`. RXRDY D = RXRDY AND `nPR6`, clocked by `CLK`: a DDATA read clears it at the end of that step (every port read is one microcode step, so once) |
| STATUS (port 7, R) | 74HC574 clocked by `CLK` at every step edge, /OE = `nPR7`: b0 TXBUSY, b1 RXRDY, b2 VBLANK, b3 ERR, b4 VBUSY, b5 = b6 = 0, b7 BUSY = TXBUSY OR VBUSY (74HC32). A read returns a sample taken at least one step earlier |
| Keyboard (ports 8 W, 9 R) | KROW 74HC574; each bit enables one 74HC125 gate whose input is tied low, so a selected row is driven low and the others are open. KCOL 74HC245 with 10k pull-ups. Two keys in one column never join a low row to a driven-high row, which the DL-002 row diodes were for |
| Joysticks (A, D R) | One 74HC245 each, 10k pull-ups, b5-b7 tied high (DL-007) |
| SOUND (B W) | 74HC74, D = DB0, clock `nPW11`, **cleared by RESET**; drives the piezo NPN stage (DL-005) and the audio mix |
| TONE (C W) | 74HC574 holds N. **Uses the DL-019 offer:** two 74HC161 clocked by `OSC` count on `DIV_RCO1` (ENP; OSC / 256 = 15625 ticks/s); the high stage's RCO is "counter = 255" (ALL1); /LOAD = NAND(ALL1, `DIV_RCO1`) (74HC00), so the counter runs N..255 and reloads N; a third 161 counts once per reload (ENT = ALL1, ENP = `DIV_RCO1`) and its bit 0 is the 50 % output. f = 15625 / (2 (256 - N)) Hz as DL-006 |
| Audio | SPK and TONE through 3.3k each into the LM386 module input; the MUTE toggle (SPDT, on the control panel) shorts that node to GND (DL-006) |
| ESP32 levels | Out (TXD0-7, TXID0-2, TXBUSY, RXRDY): 1k / 1.5k dividers, 3.0 V at VCC 5 V. In (RXD0-7, `nTXACK`, `nRXSET`, ERR): two always-enabled 74HCT245 (VIH 2.0 V). 3.3k resistors hold `nTXACK` low, `nRXSET` high, ERR and RXD0-7 low when the ESP32 is not plugged in: TXBUSY never sets, so the machine runs (BUSY = VBUSY) without the ESP32 |
| Connector inputs | From the CPU board: `DB0-7`, `AB0-AB2`, `RESET`, `nPW0-6`, `nPW8`, `nPW11`, `nPW12`, `nPR1`, `nPR2`, `nPR5`, `nPR6`, `nPR7`. From the clock module: `CLK`, `OSC`, `DIV_RCO1`. From the video card (not netlisted): `VBLANK`, `VBUSY`. The connector pinout is still open |
| ESP32 firmware rules (contract) | TX: on TXBUSY = 1 read TXID0-2 and TXD0-7, then pulse `nTXACK` low (>= 25 ns). RX: only when RXRDY = 0; set RXD0-7 at least 100 ns before pulling `nRXSET` low; low >= 25 ns; the data may change after the falling edge. ERR is STATUS b3 as driven |

### Deviations from earlier documents
- **DL-002 "CPU reads come from a 74HCT245 driven by the ESP32":** the HCT245 is now an always-enabled level shifter into a 74HC574 latch, which drives the bus. Reason: the heavy-bus row for `ALU A,[IO:6]` (port -> 86 -> B latch at 150 pF) is 253/250 ns with the HCT245 (ten 74 ns at 150 pF) and 238/250 with the 574 (ten 59 ns); the ESP32 also no longer has to hold its data lines.
- **DL-002 "ESP32 -> CPU single flags: NPN transistor stage":** the flags go through the second HCT245 (TTL input levels, no inversion, no extra parts); its five spare channels are tied low.
- **DL-002 "CPU writes land in discrete latches (74HC574)":** the TX latch uses the two spare 74HC273 of the order (no output enable needed: the outputs always feed the dividers).
- **DL-002 "one diode per row":** no diodes are on the 12-01 order; two 74HC125 (4 ordered, 1 planned for the video card) give the same open-row behaviour.
- **DL-006 tone generator** ("÷256 (2×161) ... ÷2 (74HC74)"): the prescaler is the clock module's divider (DL-019 offer, -2 74HC161), and the ÷2 is a 74HC161 bit instead of a 74HC74 (a flip-flop clocked by a 161 carry sees the RCO glitch, SN74HC161 datasheet application note). The reload no longer runs through the two-stage carry chain (that path is 259/250 ns at 4 MHz, `tests/timing_b2.py` REJECTED row).
- **SOUND cleared by RESET:** not in DL-005 / DL-007; the beeper is silent after reset. TONE has no reset (it keeps the last N).

### Rationale
- **Verified by simulation** (`hardware/check_io.py`, 2026-12-06, Linux): every connector input is a net of `cpu.py` or `clock.py`. CPU board + I/O board in one netlist, real microcode ROMs: a program scans the keyboard (three keys down, two in one column), reads JOY and JOY2, writes SOUND, TONE, DCMD, DARG, VDATA and DDATA (polling b7 BUSY), reads two DDATA bytes (polling b1 RXRDY) against an ESP32 stand-in that acks after 25 steps, sends the next byte as soon as RXRDY = 0 and changes its data lines right after each strobe; RAM results, the ESP32 log [(4, 0x42), (5, 0x17), (2, 0x99), (6, 0x66)], the latches and STATUS 0x04 at the end match, no bus contention in any settled half step, HLT after 238 steps. Board alone: ESP32 absent keeps TXBUSY clear; STATUS 0x90 with VBUSY, 0x04 with VBLANK, 0x87 after a TX write and an RX byte; RESET clears SOUND, TXBUSY, RXRDY; DDATA holds the byte after the ESP32's lines change; tone half periods exactly 256 (256 - N) oscillator periods for N = 255, 254, 240, 200, 0 (`--quick`: 255, 254, 240). Fault injection (nine wiring faults): all caught, two only by the static netlist check (an unused driven net) and one only because the miswired strobe left a connector input unconnected.
- **Timing** (`tests/timing_b2.py`, DL-020 rows, datasheet maxima, all PASS): STATUS / DDATA read 192/250 ns; 574 port -> 86 -> B latch at 150 pF 238/250; DDATA read -> RXRDY D 179/202 (the I/O board clocks on `CLK`, up to 48 ns before the CPU's edge, so its budget is 250 - 48); port write data -> latch setup 173/202 (hold: the hold step keeps `DB` and `AB` a full step; SN74HC273 th 0, SN74HC574 th 5, SN74HC74 th 0); tone reload `DIV_RCO1` -> NAND -> /LOAD 160/250, -> ENP 146/250. KCOL / JOY / JOY2 are covered by the existing 245 port rows. Wiring delay between the boards not included.
- **Loads and currents:** each divider draws up to 2 mA (13 dividers, 26 mA with every bit high); SN74HC273 allows 25 mA per output and 50 mA through VCC or GND (the data 273 carries 8 dividers, 16 mA). Divider output: 0.6 x VOH; SN74HC273 VOH min is 3.84 V at -4 mA and VCC 4.5 V, so the worst case at VCC 4.5 V is about 2.3 V (the divider draws only 2 mA, so this is pessimistic), about 3.0 V at 5 V. **The ESP32-S3 input threshold is not from a saved datasheet (UNVERIFIED);** if it is 0.75 x 3.3 V = 2.48 V, the low-VCC end does not meet it: 820R tops (28 left) give about 3.2 V at 5 V and 3.6 V at 5.5 V, which may exceed the ESP32 rating. Bench item.
- **Parts:** everything on the 12-01 order, mostly spares (74HC273, 74HC21, 74HC125, 74HCT245 + SOP20 adapters, 1.5k, 3.3k). STATUS sampled on `CLK` instead of on the read select: the read path loses the 574 clock-to-output (45 ns) and uses no inverter.

### Rejected alternatives
- **Own tone prescaler** (two more 74HC161, first draft): duplicates the clock module's divider; the same reload path failed timing.
- **DDATA straight from the 74HCT245 on the data bus** (DL-002 as written): fails the 150 pF `ALU A,[IO:6]` row by 3 ns and makes the ESP32 hold its lines until the read.
- **RX byte latched on the rising edge of `nRXSET`:** RXRDY is set while `nRXSET` is low, before such a latch would load; the falling edge latches first.
- **STATUS sampled when the read starts** (first draft): 223/250 ns at 50 pF, 244/250 at 150 pF.
- **Row diodes:** not on the order.
- **Bussed 10k SIPs for the pull-ups:** the CPU board takes all five; the I/O board uses 18 single 10k (6 left).

### Parts (netlist count, I/O board only)
23 ICs: 4 74HC574, 3 74HC245, 3 74HC161, 2 74HC273, 2 74HCT245 (SO20 on the SOP20 adapter), 2 74HC125, 2 74HC74, one each of 74HC21, 74HC00, 74HC04, 74HC08, 74HC32; 18 x 10k, 13 x 1k, 13 x 1.5k, 13 x 3.3k, MUTE toggle; 5 breadboards (BB36-BB40 in the plan). **Within the 12-01 order.** Left after the CPU board, the clock module and the I/O board (`build/hw/parts_summary.md`): **none of 74HC00, 74HC04, 74HC08, 74HC32** (nor 74HC02, 74HC151, 74HC153), 74HC245 2 (the video card plan needs about 9), 74HC10 1, 74HC86 1, 74HC138 1, 74HC139 1, 74HC157 5, 74HC161 16, 74HC574 14, 74HC74 4, 74HC125 2, 74HC21 3, 74HC273 2, 74HCT245 1.

### Consequences / follow-ups
- **Owner decisions:** (1) review DL-020; (2) the tone generator on the clock module's `OSC` / `DIV_RCO1` (takes up the DL-019 offer; the two boards then share a divider); (3) 74HC125 row drivers instead of diodes; (4) DDATA through a 574 latch and the flags through an HCT245 (DL-002 deviations); (5) SOUND cleared by RESET; (6) **the TONE contract has no "off" value** (DL-007: f = 15625 / (2 (256 - N)), so every N sounds; only MUTE silences it). `games/doom8v3` assumes 0 = silence (ASSUMED note in its source). Changing that is a port contract change (DL-010 process); (7) the glue gates are used up: the video card needs a top-up of 74HC00/04/08/32 and the 74HC245 gap (DL-018) remains.
- **Bench items:** ESP32-S3 input threshold vs the divider (and the 820R option); SO20 adapter numbering for the 74HCT245; keypad row/column pinout (DL-002); audio level into the LM386 module (3.3k mix values UNVERIFIED); piezo NPN stage on hand.
- **Firmware:** the ESP32 firmware must follow the handshake rules above; its GPIO assignment goes into the firmware and the connector pinout.
- Next netlists: video card (drives `VBLANK`, `VBUSY`), inter-board connector pinout (now with the I/O inputs above).
- Updated: `hardware/ioboard.py`, `hardware/check_io.py` (new), `hardware/parts.py` (74HC21, 74HC125, 74HC273, 74HCT245, 1.5k, 3.3k, toggle, connector), `hardware/netlist.py` (`and4`, `buf125`, `materialize_passives(sips=)`, SW / J references), `hardware/sim.py` (74HC21, 74HC125, 74HC273, 74HCT245 models), `hardware/report.py` (I/O board), `build/hw/` (generated), `tests/timing_b2.py` (DL-020 rows), `tools/loop.sh` (stage `hw_io`), `tests/datasheets/` (four TI datasheets), `hardware/README.md`, registry, README, hand-over.

### Owner review 2026-12-07
**Accepted**, item by item (owner decisions above):

| # | Item | Owner decision |
|---|---|---|
| 1 | I/O board netlist | Accepted |
| 2 | Tone generator on the clock module's `OSC` / `DIV_RCO1` (DL-019 offer) | Accepted (-2 74HC161; the two boards share the divider) |
| 3 | 74HC125 row drivers instead of row diodes | Accepted |
| 4 | DDATA through a 74HC574 latch, ESP32 flags through a 74HCT245 (DL-002 deviations) | Accepted |
| 5 | SOUND cleared by RESET | Accepted |
| 6 | TONE has no "off" value | **Option (b): a tone on/off bit, SOUND b1** (cleared by RESET), on the spare half of the SOUND 74HC74; port contract change recorded and implemented as **DL-032** |
| 7 | Glue gates used up / 74HC245 gap | Closed: the video card (DL-022) uses none of 74HC00/04/08/32, and DL-031 covers the 74HC245 |

Bench items unchanged (list above): ESP32-S3 input threshold vs the 1k / 1.5k dividers (UNVERIFIED), SO20 adapter numbering, keypad pinout, audio level into the LM386 module, piezo NPN stage.

---

## DL-021 — 2026-12-06 — Inter-board connector pinout (exhibition 1): clock link, clock-to-I/O link, I/O bus

**Status: accepted by the owner 2026-12-07** (as recorded here; the reserved pin names stay PROPOSED until phase 2; see "Owner review 2026-12-07" at the end of this entry).

**Components:** inter-board bus/connector (alias TBD: new), CPU board (function name: tap pins only, no wiring change), clock module and control panel (function names: no change), I/O board (function name: no change), video board (alias TBD: its pins on the I/O bus are reserved, not designed)

### Context
DL-002 asked to "fix the inter-module bus pinout", DL-008 to reserve IRQ and NMI pins on it, and DL-018, DL-019 and DL-020 each left their connector "pinout not yet fixed". The three netlisted boards so far met only by net name in the paired simulations (`check_clock.py`, `check_io.py`). The 12-01 order has no pin headers or ribbon cable for the boards: inter-board wiring is the jumper wire kits (OR0014) and the 0.6 mm solid wire. The owner asked to start this netlist on 2026-12-06 ("yes" to the proposed next step). No ISA, microcode, port map or board wiring change.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/connectors.py` (pin tables); `hardware/check_connectors.py` checks them against the board netlists (`tools/loop.sh` stage `hw_conn`); `hardware/report.py` writes `build/hw/connectors.md` (pinout and the tap pin of every wire on each board) |
| Connectors | Three, named by function (no aliases or codes): **clock link** (CPU board <-> clock module, 8 pins), **clock-to-I/O link** (clock module -> I/O board, 7 pins), **I/O bus** (CPU board -> I/O board and video card, 50 pins) |
| Clock link | 1 GND, 2 CLK, 3 GND, 4 RST_REQ, 5 nRST_REQ, 6 nD_IRH, 7 RESET, 8 GND. CLK, RST_REQ, nRST_REQ from the clock module; nD_IRH (ISTART), RESET from the CPU board (DL-019) |
| Clock-to-I/O link | 1 GND, 2 CLK, 3 GND, 4 OSC, 5 GND, 6 DIV_RCO1, 7 GND, all from the clock module. **CLK goes from the clock module straight to the I/O board**, not from the CPU board's distribution buffers: the DL-020 timing rows already assume the I/O board clocks up to 48 ns before the CPU's internal edge |
| I/O bus | 1 GND, 2-9 DB0-7, 10 GND, 11-13 AB0-2, 14 RESET, 15 GND, 16-19 nPW0-3, 20 GND, 21-24 nPW4-7, 25 GND, 26-29 nPW8-11, 30 GND, 31-34 nPW12-15, 35 GND, 36-39 nPR0-3, 40 GND, 41-44 nPR4-7, 45 GND, 46 VBLANK, 47 VBUSY, 48 nIRQ (reserved), 49 nNMI (reserved), 50 GND. Everything from the CPU board except VBLANK and VBUSY (video card -> I/O board, DL-013) and DB0-7 (three-state, read back from the port devices) |
| Unused strobes | All 16 write strobes and 8 read selects are on the bus, used or not (nPW7, 9, 10, 13, 14, 15 and nPR0, 3, 4 have no load on the I/O board), so a later port device, such as phase 2's +0x0F IRQ_ACK (nPW15), needs no new pin. Only AB0-AB2 are carried (port number for the ESP32 TX latch, DL-020) |
| IRQ, NMI | Pins 48 and 49 reserved for phase 2 (DL-008); names PROPOSED, level and polarity decided in phase 2; no net on any board in exhibition 1 |
| GND pins | At most 8 signals between two GND pins; the 4 MHz lines (CLK, OSC) have a GND pin on both sides; each group of four write strobes (edge-triggered: a rising edge clocks a latch) has its own GND pin |
| Build (exhibition 1) | Every pin is one jumper wire between the tap pins of the two boards (`build/hw/connectors.md`: on each board, the pin of that net on the breadboard nearest to the connector's place). A GND pin is a wire between the two boards' GND rails, bundled with the signals next to it. A pin with no load on the far board is not wired but keeps its number, so a later header or ribbon cable follows the same pinout. Wires: clock link 8, clock-to-I/O link 7, I/O bus 37 between the CPU board and the I/O board |
| Places | Clock link at CPU BB1 (clock distribution) and the clock module's gate (BB35); clock-to-I/O link at BB33 (divider) and the I/O board's STATUS breadboard (BB37); I/O bus at CPU BB30 (port decode) and the I/O board's BB36 (ESP32 latches). Breadboard numbers from the generated plan (`*_parts.md`) |
| Power | VCC and the GND trunk come from the power distribution board, not from these connectors |
| Video card | Its pins (DB0-7, nPW0-3, RESET and others it may need from the bus; VBLANK and VBUSY out) are fixed by this pinout; its taps are added when the card is netlisted |

### Deviations from earlier documents
- **`hardware/netlist.py`:** when several boards are built into one design, gates are packed only into packages of the same board (`Design.board`). The per-board netlists are unchanged (every chip has board `None`; `build/hw/*_netlist.csv` regenerated with identical content). The paired simulations `check_clock.py` and `check_io.py` still let a later board fill a partly used package of an earlier one (logic identical, package assignment differs from the built boards); not changed here.

### Rationale
- **Verified** (`hardware/check_connectors.py`, 2026-12-06, Linux): the CPU board, clock module and I/O board built into one netlist; 33 nets are on two or more boards and each is on a connector that joins those boards; every connector net is driven on its driver board only (DB0-7 three-state; OSC from the oscillator can, which is not in the netlist), no netlisted board drives VBLANK or VBUSY; the static check of the three-board netlist leaves only VBLANK and VBUSY (video card) without a driver. Five injected faults were caught: nRST_REQ and OSC left off their connectors, VBLANK given the CPU board as driver, an I/O net renamed to a clock-module net (false connection by name), the GND pin before CLK removed. The fault run also found a bug in the check itself (the GND test wrapped round to the last pin), fixed before this entry.
- **Direct wires instead of headers:** no headers or ribbon on the order, and a breadboard column takes a jumper wire as easily as a chip pin. Numbered pins keep a header possible later without a contract change.
- **CLK star from the clock module:** the I/O board is not behind the CPU board's distribution delay, as the DL-020 rows assume; the CPU board's CLK stays one short wire to BB1 (DL-019).
- **Not included: wiring capacitance and delay.** The data bus rows at 150 pF already have margins of +1 to +12 ns (`tests/timing_b2.py`: step N+1 249/250, register -> B 245/250, port -> 86 -> B 246/250, 574 port -> B 238/250), and the I/O bus adds a wire on each DB line to the I/O board (and later the video card). The ISTART path has +16 ns (DL-019) across the clock link. Jumper wire capacitance per metre is not from a datasheet (UNVERIFIED); keep the I/O board next to CPU BB30-BB31 and the clock module next to BB1, and run the bench clock sweep with all boards attached.
- **RESET tap:** the nearest CPU board pin of RESET to BB30 is on BB5 (pipeline register /OE): one long wire. On the I/O board RESET only drives asynchronous clears (SOUND, TXBUSY, RXRDY), held for whole steps while the button is down.

### Rejected alternatives
- **Pin headers and Dupont ribbon cables:** not on the order; can follow later with the same pin numbers.
- **CLK to the I/O board from the CPU board's distribution:** later edge, against the DL-020 timing assumption.
- **Only the strobes in use on the I/O bus:** a later port device would change the bus contract.
- **VBLANK and VBUSY on a separate video-to-I/O link:** one more connector; the I/O bus already runs past both boards.

### Consequences / follow-ups
- **Owner decisions:** (1) review DL-021; (2) direct jumper wires for exhibition 1 (or buy headers / ribbon); (3) the full strobe set on the I/O bus; (4) CLK to the I/O board straight from the clock module; (5) names of the reserved pins (nIRQ, nNMI).
- **Bench items:** data bus edges and levels with the I/O board attached (logic analyzer), the clock sweep with all boards attached, ground bounce on the write strobes.
- **Video card:** its netlist adds its taps on the I/O bus (and adds the video card to `hardware/check_connectors.py`).
- Next netlists: video card (drives `VBLANK`, `VBUSY`); power distribution.
- Updated: `hardware/connectors.py` (new), `hardware/check_connectors.py` (new), `hardware/netlist.py` (`Design.board`), `hardware/report.py` (`connectors.md`), `build/hw/connectors.md` (generated), `tools/loop.sh` (stage `hw_conn`), `hardware/README.md`, registry, README, hand-over.

### Owner review 2026-12-07
**Accepted as proposed**, item by item (owner decisions above):

| # | Item | Owner decision |
|---|---|---|
| 1 | Pinout of the clock link, clock-to-I/O link and I/O bus | Accepted |
| 2 | Direct jumper wires for exhibition 1 | Accepted: one jumper wire per pin, GND wires bundled with their signals; no headers or ribbon on the order (DL-031 order about at budget). The pin numbers stay, so headers can follow later without a contract change |
| 3 | Full strobe set on the I/O bus | Accepted (unused pins numbered, not wired) |
| 4 | CLK to the I/O board straight from the clock module | Accepted |
| 5 | Reserved pin names `nIRQ` (48), `nNMI` (49) | Accepted as working names; **still PROPOSED** with their level and polarity until phase 2 (DL-008). They are signal names, not aliases or codes |

No wiring change; `hardware/report.py` now labels `build/hw/connectors.md` as accepted. Bench items unchanged: wire length (keep the I/O board next to CPU BB30-BB31 and the clock module next to BB1; jumper wire capacitance UNVERIFIED), the clock sweep with all boards attached, data bus edges with the I/O board attached, ground bounce on the write strobes.

---

## DL-022 — 2026-12-06 — Video card netlist (exhibition 1): text-mode VGA, palette, font RAM, scroll

**Status: accepted by the owner 2026-12-07** (as recorded here, with the pixel-rate timing accepted at 25 C and checked on the bench; see "Owner review 2026-12-07" at the end of this entry).

**Components:** video board (function name, alias TBD: new netlist), timing flash image (alias TBD: new, `build/hw/video_timing_rom.bin`), inter-board connectors (function names: video card taps added, check rule for spare strobes), I/O board (function name: no change, now driven `VBLANK` / `VBUSY`), CPU board (function name: no change, two more loads per `DB` line)

### Context
The last board of exhibition 1. The owner will buy the missing parts and asked for a video card netlist that needs as few extra parts as possible ("부족한 부품들을 살거고 추가 부품이 최소화 되게 video card 넷리스트 만들어"). Spec: DL-004 (640x480 timing from 25 MHz / 2, 40x30 cells of 8x8, writes only in blanking), DL-006 (palette per cell RGB332, font RAM, coarse scroll, DAC), DL-013 (port contract and address layout), DL-021 (I/O bus pins). After the CPU board, clock module and I/O board, `build/hw/parts_summary.md` had no 74HC00/04/08/32 left, so the card's glue logic uses the order's other gate spares (74HC11, 74HC14, 74HC21, 74HC10). The SN74HC11, SN74HC14 and SN74HC165 datasheets were saved to `tests/datasheets/` for it.

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/video.py`; `hardware/check_video.py` simulates it (`tools/loop.sh` stage `hw_video`, `--quick`); `hardware/report.py` writes `build/hw/video_wirelist.md`, `video_netlist.csv`, `video_parts.md`, `video_timing_rom.bin` and adds the card to `parts_summary.md` and `connectors.md` |
| Pixel clock and phases | 74HC74 divides the 25 MHz can by 2: PCLK 12.5 MHz (DL-004). A 74HC161 on the falling edge of PCLK counts 9..15, 0 (/LOAD = its Q3, loads 9) and its RCO feeds a 74HC574 shift chain: eight one-hot phases P0-P7 (nets `PH0-PH7`) that change only at the falling edge of PCLK. Gated clocks Gk = AND3(PCLK, Pk) (74HC11) rise once per cell in the middle of their phase. Cell clock `CCLK` = G7; character and attribute latches G0, background pre-latch G3, column counter G5 |
| H/V timing | A 6-bit cell counter (0-49) and a 10-bit line counter (0-524), five 74HC161, address a **spare SST39SF010A** (A16 = display enable); a 74HC574 at `CCLK` registers its byte, the signals of the next cell: /HSYNC, /VSYNC, BLANK, VBLANK, end of line, end of frame (line and row counter reload), column load, write allowed (WOK). Line: 50 cells (visible 2-41, front porch 1 cell, sync 6, back porch 3 = 320 / 8 / 48 / 24 pixel clocks); frame: 480 visible, 10 / 2 / 33 lines. Unused addresses hold "end of line, end of frame", so counters that power up out of range reload. Image from `video.timing_rom()` |
| Text | Row counter (two 74HC161: ROWOFF at frame start, +1 every 16 lines) and column counter (two 74HC161: COLOFF at line start, +1 per cell); three 74HC157 put them or VADDR on the shared character / attribute RAM address (row x 64 + column, DL-004). ROWOFF and COLOFF are the two spare 74HC273 |
| Font | Font RAM address = character latch (74HC574, /OE) + FONTPAGE (74HC574, /OE) + glyph line V[3:1] (74HC125), or VADDR through two 74HC245. Its byte loads the 74HC165 directly (SH/LD = NAND3(PCLK, P7), low while PCLK is high in P7) |
| Palette | Read twice per cell: background index (attribute b7-4) then foreground index (b3-0) through one 74HC157 + four 74HC125. **The select is the phase counter's Q2** (1 in P4-P7): it changes only at phase starts, half a pixel clock away from every edge that samples what it selects; each read has 3.5 pixel clocks. High address: PALBANK (74HC574, /OE) or a scanline copy V[8:1] (74HC574, /OE) by VCTRL b2, or VADDR through two 74HC245. Background goes through a pre-latch (G3); both colour latches load at `CCLK` with the shift register |
| Output | Two 74HC157 select background or foreground colour per pixel from QH; their strobe = BLANK forces black. RGB332 DAC as DL-006 (R, G 820 / 1.5k / 3.3k; B 680 / 1.3k) to the VGA D-SUB (R, G, B, HSYNC, VSYNC, GND) |
| CPU interface | VADDR: four 74HC161, D straight from `DB0-7`, clocked by AND3(`nPW0` or `nPW1`, /INC), /LOAD = VBUSY: they load from the CPU while the card is idle and count +1 after each card write. VDATA: four 74HC574 (one per RAM data bus, /OE = the card's drive enable) clocked by `nPW2`, fed through the spare 74HCT245 (always enabled). VCTRL b0 (display enable) and b2 (palette mode) in a 74HC74, **cleared by RESET**. VBUSY: 74HC74 set by `nPW2`, cleared by the card or RESET; into the cell clock through two 74HC74 |
| Write sequencer | 74HC161 at `CCLK`, started when VBUSY (synchronized) and WOK are 1. States: 1 RAM outputs off; 2-5 VADDR and VDATA on the RAM buses; 3 /WE for one phase (P3) to the target (74HC138 on VADDR 14-12 with VADDR15 for the font: characters, attributes, palette, registers through a 74HC139 on VADDR 1-0); 4 VADDR + 1; 5 VBUSY cleared; 6-7 settle; 0 idle. RAM /OE and the drive enable are decoded from the state and **registered at G3** (74HC74). WOK = 1 when the eight cells after the next are blank, so writes never disturb the picture. One write per line during the visible part, about 31,000 writes/s, as DL-013; a write takes 8 cells (5.12 us) in vertical blanking |
| Contract details not fixed before (PROPOSED) | Attribute b3-0 = foreground index, b7-4 = background (PC text order). Font byte bit 7 = leftmost pixel (as `games/doom8v3`). VCTRL cleared by RESET (display off, bank mode). VCTRL b1 (tile mode) is not built (ignored). Registers decode VADDR bits 1-0 only: 0x1004-0x1FFF alias 0x1000-0x1003; writes to 0x3000-0x7FFF do nothing |
| Net names | Chosen to be unique across the four boards (the combined netlist joins equal names): `CCLK`, `PH0-7`, `FNA0-14` (font address), `nVRESET` |

### Deviations from earlier documents
- **DL-004 timing decode** (161 counters, first-occurrence AND decode into 74HC74): replaced by the timing flash and one 574. Reason: no 74HC08 left and the 74HC21 / 74HC11 spares are needed for the glue; the flash costs no extra order line (1 of the 2 spare SST39SF010A and 1 of the 2 spare PLCC sockets).
- **DL-004 / DL-006 output register** ("output register 574 whose OE blanks the outputs"): dropped. The 157 strobe blanks; no 574 is left (32 of 32 used), and a register would need its own clock edge half a pixel after the 165's (SN74HC574 tpd 45 ns at -40..85 C, more than half a pixel clock).
- **DL-006 palette read** ("BG, then FG, 2 pixel clocks each"): 3.5 pixel clocks each; 2 pixel clocks (160 ns) cannot hold 157 + 125 + SRAM tAA + setup (220 ns, -40..85 C).
- **DL-006 palette and font address paths** (157s then 2 x 245 onto the RAM address bus; 1 x 245 for the CPU data of each RAM): the display sources are the registers themselves (574 /OE) and 74HC125s; the CPU data comes from the VDATA 574s, one per RAM data bus. Uses 4 74HC245 instead of the order note's "+9 video".
- **DL-006 write decode** ("74HC139 selects the written memory; 74HC161 adds VADDR bits 12-15"): 74HC138 on VADDR 14-12 (+ VADDR15) and a 74HC139 for characters / attributes and the four registers; VADDR is four 74HC161.
- **DL-004 VDATA** ("VDATA 74HC574 + pending flag"): four VDATA 574s, one per RAM data bus (each drives its bus during the write).
- **Size** (DL-006 "≈60 ICs, ≈13 breadboards"): 68 ICs, 15 breadboards (BB41-BB55 in the plan).
- **DL-020** ("74HC125: 4 ordered, 1 planned for the video card"): the video card uses 2 (all 4 used). The order notes "74HC14: reset / debounce" and "74HC11 / 74HC21: video timing decode": all of them are glue on the video card.
- **DL-021 check:** `hardware/check_connectors.py` now builds all four boards; its closure is "every input driven", and a driven I/O bus pin with no load anywhere is allowed only for the spare port strobes and selects (`spare` in `connectors.py`). The pinout is unchanged.
- **CPU board data bus:** three loads per `DB` line from the video card (HCT245 input and the two VADDR counters).

### Rationale
- **Verified by simulation** (`hardware/check_video.py`, 2026-12-06, Linux, full run): static check clean; the I/O bus inputs are nets of `cpu.py`; the timing image gives 400 pixel clocks per line (320 visible, 8 / 48 / 24) and 525 lines (480 visible, 10 / 2 / 33). The card alone, driven edge by edge from its 25 MHz input: a bench CPU (strobes as the CPU board: data set, strobe low half a step, rising edge, data held one step) polls VBUSY before every port write and writes 59 bytes with the display off (font bytes in two pages across a 256-byte VADDR boundary, palette bank 5, characters and attributes across a row end, the four registers); all are in the RAMs, the registers on their nets, VADDR = 0x1004 after the last. With the display on it writes to hidden rows (and palette bank 9 in bank mode) from line 100 on, so the writes wait for horizontal blanking (all done by line 102, VBLANK = 0), while one whole frame is recorded: in bank mode and in per-scanline mode every one of the 210,000 pixel clocks (colour byte, /HSYNC, /VSYNC) equals a software model of the contract (ROWOFF 3, COLOFF 60 with wrap, FONTPAGE, PALBANK, attribute nibbles, font bit order). No bus contention in any write sequence or in sampled pixel clocks, no undefined value clocked into a register. Fault injection: 74HC165 bit order, palette nibble select and VADDR bit order miswired: each caught.
- **Timing** (`tests/timing_b2.py`, DL-022 rows, datasheet maxima, all required rows PASS). Pixel rate, **required at TA = 25 C**: phase change inside PCLK low (no second Gk edge) 36/40 ns; SH/LD high before the 165's next CLK 35/40. The same two paths at -40..85 C are 45/40 and 44/40 (printed, not required: owner decision). Phase counter RCO -> phase register 79/80 and phase shift 70/80 pass at -40..85 C; 74HC74 at 25 MHz: fclock max 25 MHz at -40..85 C (margin 0). Cell rate (-40..85 C): column counter -> text RAM -> latches 184/240; attribute -> palette -> background pre-latch 214/240; select -> palette -> colour latch 220/280; hold at every Gk edge 30/40 (AND3 25 + th 5 against half a pixel clock); character -> font RAM -> 165 140/560; timing flash 131/640; /WE one phase (80 ns >= tWP 50) with address and data set up a window earlier. CPU side (budget 250 - 48 as DL-020): VADDR load from `DB` 186/202, VDATA / VCTRL through the 74HCT245 201/202 (margin 1 ns), VBUSY set -> STATUS before the end of the hold step 183/250.
- **DAC drive and loads** (SN74HC157, SCLS113F): the two output 157s drive the resistors directly into the monitor's 75 ohm. All bits high from 5 V: R 820 / 1.5k / 3.3k draw (5 - 0.705) / R = 5.24 / 2.86 / 1.30 mA, B 680 / 1.3k (5 - 0.72) / R = 6.29 / 3.29 mA; per package 13.7 mA (B1, B0, G1, G0) and 14.6 mA (R2, R1, R0, G2), against 35 mA per output and 70 mA per VCC / GND pin (absolute maximum). VOH is specified at -6 mA: 3.7 V min (-40..85 C, VCC 4.5 V), 3.98 V at 25 C; full scale is VOH x 75 / (75 + 456.8) = 0.141 x VOH for R and G (0.705 V at 5 V, 0.52 V at 3.7 V) and 0.144 x VOH for B: worst-case colours are about 25 % dimmer than nominal (bench). The B MSB draws 6.29 mA, just past the -6 mA test point (UNVERIFIED VOH there). Other loads are CMOS inputs only: PCLK drives 7 inputs (165 CLK, four AND3, one NAND3, plus wiring), the phase lines 2-3 each; the 157s' 50 pF test load covers the RAM address lines (3 inputs each, Ci 10 pF max).
- **Why the select is a counter bit:** a select flip-flop set and cleared by gated pulses (the first version) needed 251 ns against 240 at -40..85 C and raced the colour latches; Q2 of the phase counter needs no parts and leaves 60 ns.
- **Why RAM /OE and the drive enable are registered:** the sequencer counter changes two bits at once (1 -> 2, 3 -> 4), so a decode can glitch and turn a RAM output on for a few ns against the VDATA latch; the G3 register (the 74HC74 freed by the counter-bit select) removes that. The cost is one more blank cell in the WOK look-ahead.
- **Why VADDR takes `DB` directly:** behind the 74HCT245 the 161 data setup is 214/202 ns (REJECTED row); straight from `DB` 186/202.
- **Parts minimized:** every chip is from the 12-01 order except one 74HC157 and two 74HC245 (below). The timing flash replaces the DL-004 decode gates and sync flip-flops; the phase chain and gated clocks replace pulse generators; the VDATA 574s double as RAM data drivers; registers with /OE (FONTPAGE, PALBANK, scanline copy, character latch) drive the RAM address buses themselves.

### Rejected alternatives
- **Output register after the 157s** (DL-006 as written) and **flip-flop-generated SH/LD pulses:** need a 574 / 74 clock-to-output inside half a pixel clock (45 / 44 ns vs 40 at -40..85 C), and no 574 is left.
- **One shared address bus with four 160 ns slots per cell:** 156 ns of path in a 140 ns window.
- **Palette in the attribute RAM:** same timing problem, and the CPU would have to compute per-attribute colours (breaks DL-013).
- **SEL flip-flop pulsed at G5 / G1** (first version): 251/240 ns at -40..85 C, hold race at the background pre-latch.
- **Palette index through two 74HC125 groups instead of the 157:** saves the missing 157 but needs a fifth 74HC125 and gates for the enables, and is slower (enable time through two gates).
- **Unregistered RAM /OE and drive enable:** decode glitches on two-bit counter steps (above).
- **All card inputs straight on `DB`:** seven loads per `DB` line.

### Parts (netlist count, video card only)
68 ICs: 15 74HC161, 14 74HC574, 6 74HC157, 4 74HC245, 4 CS18LV02565, 4 74HC11, 4 74HC74, 3 74HC14, 3 74HC21, 2 74HC125, 2 74HC273, one each of 74HC10, 74HC138, 74HC139, 74HC165, 74HC86, 74HCT245 (SO20 on a SOP20 adapter), SST39SF010A (PLCC socket); 2 x 820R, 2 x 1.5k, 2 x 3.3k, 680R, 1.3k; off the netlist: 25 MHz oscillator can, VGA D-SUB. 15 breadboards. Machine-wide after all four boards (`build/hw/parts_summary.md`): **74HC157 short by 1, 74HC245 short by 2, 0.1 uF decoupling short by 57, breadboards short by 3**; none left of 74HC10, 74HC11, 74HC125, 74HC138, 74HC139, 74HC14, 74HC21, 74HC273, 74HC574, 74HC74, 74HC86, 74HCT245; left: 74HC161 1, 74HC165 2, 74HC193 2, 74HC283 2, CS18LV02565 2, SST39SF010A 1, PLCC socket 1 (2 spare in the order note, 1 used here; not in the netlist).

**Buy list (to top up, PROPOSED):** 74HC157 (DIP) x 1; 74HC245 (DIP) x 2 (covered by the owner's 2026-12-03 decision to buy 10 more, if that was bought: not recorded); 0.1 uF ceramic x 57 (sold in tens: 60); MB-102 breadboard x 3. Nothing else for the video card.

### Consequences / follow-ups
- **Owner decisions:** (1) review DL-022; (2) **pixel-rate timing at 25 C** (two paths fail the -40..85 C maxima by 4-5 ns; fallback if the bench shows double clock edges or a bad first pixel: lower the dot clock, which changes the VGA timing); (3) the spare SST39SF010A and PLCC socket as the timing flash; (4) the buy list; (5) the contract details above (attribute nibble order, font bit order, VCTRL reset, aliases); (6) RAM data buses undriven for one and two cells in each write sequence (blanking only; no bus-hold parts); (7) three loads per `DB` line.
- **Bench items:** no double edges on the Gk clocks and SH/LD (scope at room temperature, then warm); PCLK duty cycle (74HC74 Q / /Q skew); /WE pulse width at the RAMs; a thin line at the left edge of each cell (colour latch vs first pixel skew); DAC levels and the monitor's sync (25 MHz / 2 is 0.7 % below the VGA 25.175 MHz); the floating data buses during writes.
- **Programmer:** burn `build/hw/video_timing_rom.bin` into the spare flash (128 KiB, regenerate with `python3 hardware/report.py`).
- **Software:** unchanged; programs that assume no auto-increment or a VCTRL b3 font select (`games/doom8*`, DL-013) still differ from the contract.
- Next netlist: power distribution.
- Updated: `hardware/video.py`, `hardware/check_video.py` (new), `hardware/parts.py` (74HC11, 74HC14, 74HC165, 820R, 680R, 1.3k), `hardware/netlist.py` (`and3`, `sinv`, `keepers`), `hardware/sim.py` (AND3, 74HC165, keeper nets), `hardware/report.py` (video card, timing image), `hardware/connectors.py` (video taps, `spare`), `hardware/check_connectors.py` (four boards), `build/hw/` (generated), `tests/timing_b2.py` (DL-022 rows), `tools/loop.sh` (stage `hw_video`), `tests/datasheets/` (three TI datasheets), `hardware/README.md`, registry, README, hand-over.

### Owner review 2026-12-07
**Accepted as proposed**, item by item (owner decisions above):

| # | Item | Owner decision |
|---|---|---|
| 1 | Video card netlist | Accepted |
| 2 | Pixel-rate timing required at TA = 25 C (36/40 and 35/40 ns; 45/40 and 44/40 at -40..85 C) | **Accepted at 25 C; bench check decides.** Scope the Gk clocks and SH/LD for double edges and look for a bad first pixel / cell-edge line at room temperature, then warmed. Only if that fails is a fix designed (options then: a lower dot clock, which changes the VGA timing, or faster parts on those two paths, which is a logic family decision) |
| 3 | Spare SST39SF010A and PLCC socket as the timing flash | Accepted (DL-031 puts three more spare flash chips on the order) |
| 4 | Buy list (74HC157 x1, 74HC245 x2, 0.1 uF x60, MB-102 x3) | Closed: all in the DL-024 top-up, on the combined order (DL-031) |
| 5 | Contract details: attribute b3-0 foreground / b7-4 background; font bit 7 = leftmost pixel; VCTRL cleared by RESET; VCTRL b1 (tile mode) not built; registers alias over 0x1004-0x1FFF; writes to 0x3000-0x7FFF do nothing | Accepted (`games/doom8v3` and the system ROM, DL-026, already use them) |
| 6 | RAM data buses undriven for one and two cells in each write sequence (blanking only) | Accepted; bench item |
| 7 | Three loads per `DB` line from the video card | Accepted (all `DB` rows pass at 150 pF; tightest VDATA / VCTRL through the 74HCT245, 201/202 ns) |

No wiring change; `hardware/report.py` now labels the video wire list as accepted, and `tests/timing_b2.py` no longer calls the 25 C requirement pending. Bench items unchanged (list above); burn `build/hw/video_timing_rom.bin` into the timing flash.

---

## DL-023 — 2026-12-06 — Power distribution (exhibition 1): LRS-50-5 set point, distribution board, branches, rail jumpers

**Status: accepted by the owner 2026-12-07** (as recorded here, with the Pico 2 W off the machine's supply and a supply crowbar still to be designed; see "Owner review 2026-12-07" at the end of this entry).

**Components:** power supply (LRS-50-5, alias TBD), AC power input (alias TBD), power distribution board (alias TBD); every board of exhibition 1 as a load (CPU board, clock module, I/O board, video card) and the off-board modules (ESP32-S3 board, Pico 2 W, LM386 module)

### Context
The last netlist of exhibition 1 ("Next netlist: power distribution", DL-022). Parts are fixed by DL-006 and the 12-01 order: Mean Well LRS-50-5 (5 V, 10 A), AC inlet JR-101-1FR with a 2 A time-lag 5x20 fuse, 18 AWG UL1007 red and black (10 m each), insulated fork terminals, BR-500C 2P terminal blocks ("power distribution", 6 used of 8 in the order plan), a 6x8 cm protoboard for the distribution board (DL-002), a 100 uF electrolytic per breadboard and a 0.1 uF per IC. DL-006 left "2 A fuse, rating to confirm against the LRS-50-5 datasheet" and "LRS-50-5 terminal screw vs fork terminal" open. The Mean Well LRS-50 specification was saved to `tests/datasheets/lrs-50.pdf` (file "LRS-50-SPEC 2025-04-07"; its notes block does not extract as text and is transcribed at the end of `lrs-50.txt`).

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `hardware/power.py` (topology, load model, network solve); `hardware/check_power.py` checks it against the four board netlists (`tools/loop.sh` stage `hw_power`); `hardware/report.py` writes `build/hw/power_wirelist.md`, `power_budget.md` and adds a power section to `parts_summary.md` |
| AC side | Unmodified ML-PWB020 cable (C13) into the inlet; inlet L (after switch and fuse) -> LRS-50-5 terminal 1 AC/L, N -> terminal 2 AC/N (18 AWG red / black with "AC" heat-shrink labels: the order has no brown or blue), inlet earth -> terminal 3 FG in **green-yellow** wire (to buy, 0.3 m). Fork terminals at the LRS; terminal cover on (DL-003). Inlet tabs identified with a continuity tester (no inlet datasheet saved); both AC wires treated as live (Korean sockets are not polarized). DC output floating (not tied to FG) |
| Set point | **5.25 V** across LRS-50-5 terminals 5 (+V) and 4 (-V), set with the ADJ trimmer while the whole machine runs. With +-2 % (datasheet tolerance: setup, line and load) and half the 80 mVp-p ripple: 5.395 V at most at a chip (CS18LV02565 and SST39SF010A: 5.5 V max), 5.105 V at least at the supply |
| Trunk | One red / black 18 AWG pair, 0.3 m: LRS-50-5 terminals 5 / 4 (fork terminals) -> distribution board T0. The distribution board sits next to the LRS-50-5 |
| Distribution board | 6x8 cm protoboard: nine BR-500C 2P blocks T0 (trunk in), T1-T7 (breadboard branches), T8 (modules); pole 1 VCC, pole 2 GND; a VCC bar and a GND bar (stripped 18 AWG or solder-filled tracks); 2 x 100 uF across the bars at T0 |
| Branches | One twisted red / black 18 AWG pair per block (about 1 m, measured at the build). T1 BB1-8, T2 BB9-16, T3 BB17-24, T4 BB25-32 (CPU board), T5 BB33-40 (clock module and I/O board), T6 BB41-48, T7 BB49-55 (video card); breadboard numbers as in the board wire lists. Each conductor ends in a splice to four 0.6 mm solid-wire pigtails into the upper and lower rail pair of the **two middle breadboards** of its run |
| Rail jumpers | The breadboards of a branch snapped together in a column, long sides touching. On every breadboard a bridge joins the upper and lower rail pair (VCC, GND) at both ends; between neighbours a link joins the lower pair of one to the upper pair of the next at both ends (four jumpers each). Split rails, if a board has them, bridged as well |
| Modules | ESP32-S3 board, Pico 2 W (if powered from the machine) and the LM386 module get their own pigtail pair from the T8 splice, never through a breadboard rail; the oscillator cans, the NE555 and the piezo stage take their supply from the rails next to them |
| Decoupling | 0.1 uF per IC at its VCC pin (as before), 100 uF per breadboard (on the feed breadboards next to the pigtails), 2 x 100 uF at T0 |
| Not on the connectors | Power never runs over the inter-board connectors (DL-021); their GND pins join the boards' GND rails and carry a share of the return current |

### Deviations from earlier documents
- **Order plan "Terminal block BR-500C 2P: 6 used, 8 ordered":** 9 used. Buy 1 (2 with a spare), or solder the trunk straight to the bars and keep 8.
- **Order plan "Insulated fork terminal: 6 used":** 5 (LRS-50-5 terminals 1-5).
- **DL-006 "18AWG for the AC run and the 5 V/GND trunk":** also the branches (about 7.6 m of each colour with the assumed lengths, of 10 m); earth in green-yellow (not on the order).
- **100 uF:** 55 on the breadboards + 2 at T0 = 57 of 60 ordered.

### Rationale
- **Verified** (`hardware/check_power.py`, 2026-12-06, Linux): every IC of the four netlists (131 + 15 + 23 + 68) sits on a breadboard of the plan, every breadboard BB1-BB55 is in exactly one branch, every branch is a run of neighbours with its feeds inside it. Load bound 4.54 A (CPU board 2.09, clock module 0.16, I/O board 0.41, video card 0.64, modules on T8 1.25): 45 % of the 10 A rating, inside the derating to 50 C. The tree solved as a resistor network (VCC a star; GND the same plus the connectors' GND jumpers) with the supply at its lowest and every load at its bound: **lowest chip supply 4.653 V** (BB8), modules 4.614 V and more; every assumed resistance may grow **x1.44** before a chip falls below 4.5 V. Noise margins on 2,837 driver -> receiver breadboard pairs (connector nets across boards included), with the rail offsets of both breadboards: high 0.586 V, low 0.905 V at the worst. Connector GND jumpers carry 21 mA at most. Four injected faults (a breadboard left out, a feed outside its run, set point 5.45 V, set point 4.9 V) are caught. All 22 `tools/loop.sh` stages pass (new stage `hw_power`).
- **Load bounds** (all upper bounds, sources in `build/hw/power_budget.md`): HC static ICC (largest figure in each saved TI datasheet: 40 uA gates and flip-flops, 160 uA MSI); dynamic Cpd (typical, TI gives no maximum) x 5.5 V x f per section plus 50 pF per output, with f = 4 MHz on clock nets and 2 MHz on others (CPU board, clock module, I/O board) and 25 / 12.5 / 6.25 / 1.5625 MHz on the video card, each chip at its fastest net; CS18LV02565 30 mA (ICC max) and SST39SF010A 25 mA (IDD read max) always; SN74HCT245 +2.9 mA (delta ICC) per input from the ESP32; LEDs 5.5 mA each (5.5 V / 1k with Vf = 0: no LED datasheet saved); resistors 5.5 V / R. Modules: ASSUMED allowances (ESP32-S3 board 0.5 A, Pico 2 W 0.25 A, LM386 module 0.5 A, oscillator cans 0.05 A, NE555 0.02 A, piezo stage 0.05 A).
- **Wiring resistances:** copper 1/58 ohm mm2/m (IEC 60028) x 1.2 for temperature and stranding; 18 AWG 0.823 mm2 (AWG definition); 0.6 mm solid 0.283 mm2 (diameter from the item name, UNVERIFIED). ASSUMED (no datasheets; bench measurement below): 50 mohm per breadboard contact, 10 mohm per screw clamp and fork terminal, 2 mohm per solder splice, 5 mohm per distribution bar, 30 mohm along a breadboard rail; lengths 0.3 m trunk, 1 m branches, 3 cm links, 7 cm bridges, 7 cm pigtails, 5 cm chip supply jumpers, 0.3 m connector jumpers.
- **Fuse:** the LRS-50-5 draws 0.56 A typ at 230 VAC and rated load (about 0.59 A at 220 VAC); 2 A is more than twice that at full load, and the machine needs 45 % of it. Inrush 45 A typ cold start: whether the fuse survives depends on its I2t, not saved (bench).
- **Why the modules have their own branch:** on the I/O board's rails (first version) the ESP32, Pico and LM386 allowances (1.25 A) crossed breadboard contacts and BB40 fell to 4.153 V. Their own pair also keeps the speaker amplifier's current pulses off the logic branches.
- **Why two feed breadboards per branch:** with one feed in the middle of eight the lowest chip had 4.567 V and the assumed resistances could grow only x1.16; two feeds give 4.653 V and x1.44 for four more pigtails per branch.
- **Why 5.25 V:** 5.20 V gives 4.604 V (x1.30); 5.30 V would put the highest chip at 5.446 V, too close to 5.5 V.
- **Why a short trunk:** the trunk carries everything; 0.5 m gives 4.607 V (x1.31), 0.3 m 4.653 V. It still costs 0.30 V of the budget (both conductors): the first fix if the bench shows less than expected is a second trunk pair.

### Rejected alternatives
- **Feeding each board from one end through the rail chain:** a 32-breadboard chain crosses dozens of contacts in series.
- **One branch per breadboard:** 55 pairs and terminal blocks.
- **Modules on the breadboard rails:** BB40 4.153 V (above).
- **A dummy load to keep the LRS-50-5 above 50 % (out of burst mode):** 5 W of heat per ampere of dummy load (the real load is below the 4.54 A bound, so likely 10 W or more), for a ripple the bench may show to be harmless.

### Parts
LRS-50-5, AC inlet, 2 A time-lag fuse, 5 fork terminals, 9 BR-500C 2P (8 ordered), 6x8 cm protoboard, 2 x 100 uF, about 7.6 m each of red and black 18 AWG, about 0.3 m green-yellow 18 AWG (not ordered), about 26 m of 0.6 mm solid wire for bridges, links and pigtails (estimate from the assumed lengths; the order has 50 m against 35 planned for signal wiring), heat-shrink.

**Buy list (PROPOSED, adds to DL-022's):** BR-500C 2P x 1 (2 with a spare); 18 AWG green-yellow wire, 1 m; 0.6 mm solid wire if the signal wiring uses the planned 35 m (about 11 m short with the power jumpers).

### Consequences / follow-ups
- **Owner decisions:** (1) review DL-023; (2) set point 5.25 V; (3) the buy list (or solder the trunk and keep 8 blocks); (4) **short-circuit protection:** none in this proposal: a short across a breadboard's rails gets up to 15 A (150 % OLP) until the LRS-50-5 hiccups, 7.5 A in each rail jumper (2.8 W in a 50 mohm contact); option: a fuse per branch (holders and ratings not chosen); (5) Pico 2 W powered from T8 or from its own USB; (6) **ESP32 board powered from T8 while its USB is plugged into a PC:** whether the two 5 V supplies back-feed depends on the board's 5 V path (no schematic saved): check the board, or unplug one; (7) supply fault: the LRS-50-5 OVP trips at 5.9-7.3 V, above the chips' 7 V absolute maximum at its upper end (no crowbar).
- **Bench items:** contact resistance of the MB-102 breadboards and whether their rails are split; each module's current with a meter (replace the allowances in `power.py`); with the self-test running, VCC to GND at the far breadboard of every branch (BB1, BB8, BB9, BB16, BB17, BB24, BB25, BB32, BB33, BB40, BB41, BB48, BB49, BB55): 4.6 V or more, else add the second trunk pair or another feed; ripple there with a scope (the LRS-50-5 is in burst mode below 50 % load, datasheet note 7); 20 cold starts on the 2 A fuse; plug earth pin to LRS case continuity; LRS-50-5 terminal screw vs the 4.3 mm fork terminals (terminal size not in the specification); LRS temperature after an hour at the exhibition load.
- After the build, put the measured lengths and resistances into `hardware/power.py` and run `python3 hardware/check_power.py`.
- Updated: `hardware/power.py`, `hardware/check_power.py` (new), `hardware/report.py`, `build/hw/` (generated), `tools/loop.sh` (stage `hw_power`), `tests/datasheets/lrs-50.pdf` / `.txt`, `hardware/README.md`, `docs/ORDER.md`, registry, README, hand-over.

### Owner review 2026-12-07
Owner decisions (1)-(7) above:

| # | Item | Owner decision |
|---|---|---|
| 1 | DL-023 | Accepted |
| 2 | Set point 5.25 V | Accepted |
| 3 | Buy list | Closed: BR-500C 2P x2, 0.6 mm solid wire 15 m and the earth wire are in the DL-024 top-up, on the combined order (DL-031) |
| 4 | Short-circuit protection | **No fuse per branch.** Build rule: before a branch pair is connected to its terminal block (and after any rail wiring change), measure VCC to GND of that branch with a meter; no short, then connect. The LRS-50-5 hiccup (OLP) is the only limit on a short |
| 5 | Pico 2 W supply | **Its own USB, never from the machine.** Its 0.25 A allowance is removed from T8 (`hardware/power.py`) |
| 6 | ESP32-S3 board with USB to a PC | **Never both:** unplug the T8 pigtail before the board's USB goes to a PC, and plug it back only after the USB is out. No board schematic is needed for this rule |
| 7 | OVP above the chips' absolute maximum | **Not accepted as a residual risk:** a crowbar (or equivalent overvoltage clamp) on the distribution board is to be designed: a DL-023 change with parts, datasheets and a top-up line. Not designed here. **Designed (PROPOSED) in DL-033.** |

Model change from (5): `python3 hardware/check_power.py` (2026-12-07, macOS): 0 problems; load bound 4.546 -> **4.30 A** (43 % of 10 A); lowest chip supply 4.653 -> **4.669 V** (BB8); modules 4.648 V; the assumed resistances may grow **x1.51** (was x1.44); noise margins high 0.597 V, low 0.916 V. `build/hw/power_*.md` regenerated and labelled accepted. Bench items unchanged.

---

## DL-024 — 2026-12-06 — Top-up order 2026-12-06 (exhibition 1): parts short after the four netlists and power distribution, spares

**Components:** CPU board, clock module, I/O board, video card, power distribution (parts only; no design change)

### Context
DL-022 and DL-023 each ended with a buy list: the four board netlists and the power distribution need more 74HC157, 74HC245, 0.1 uF capacitors, MB-102 breadboards, BR-500C 2P terminal blocks and 0.6 mm solid wire than the 12-01 order (`docs/order-2026-12-01.csv`), and an earth wire that is not on it. `build/hw/parts_summary.md` also showed that 18 logic types are used up exactly (no spare). The owner supplied the current order spreadsheet (2026-12-06): every line names DeviceMart as the shop, and purchases are limited to the shops named in it. Product numbers, names and prices were read from the DeviceMart product pages on 2026-12-06; stock quantity is not shown there.

### Decided (PROPOSED: not placed; the owner places the order)

| Item | Decision |
|---|---|
| Source of truth | `docs/order-2026-12-06-topup.csv` (25 lines, columns as the 12-01 list plus `kind` = required / spare). `hardware/report.py` reads it: `parts_summary.md` gains "top-up" and "with top-up" columns; `hardware/check_power.py` counts it in its parts notes. It is counted as PLANNED until the owner records the order as placed and delivered |
| Shop | DeviceMart only (the only shop on the owner's current list) |
| Required (7 lines) | 74HC157 x2 (1 short + 1 spare), 74HC245 x2, Mono cap 0.1 uF 50 V x60 (57 short, sold in tens), MB-102 breadboard x3, BR-500C 2P x2 (1 short + 1 spare), 0.6 mm solid wire x15 m, UL1007 18 AWG **green** 10 m (product 15961014) for the earth wire |
| Spares (18 lines, 1 each) | 74HC574, 74, 125, 138, 139, 14, 11, 21, 273, 10, SN74HC08N, 00, 04, 32, 02, 86, 151, 153: the types left at 0 after the four netlists |
| Cost | Required 23,400 KRW excl. VAT (25,740 incl.), spares 7,950 (8,745 incl.), together 34,485 KRW incl. VAT; below 66,000 KRW incl. VAT DeviceMart charges 2,700 KRW delivery (product page): **37,185 KRW**. Budget left after the 12-01 order: 37,329 KRW (order sheet total 462,671) or 37,431 KRW (school form, 462,569): 144 or 246 KRW left |
| Earth wire colour | DeviceMart's UL1007 18 AWG series has blue, black, yellow, green, red and white, no green-yellow. Proposed: green with yellow heat-shrink bands along its length and at both ends (`power_wirelist.md`); not the standard green-yellow colour: owner decision. Blue (15961011) for the AC neutral is optional and not on the list |

### Deviations from earlier documents
- **ORDER.md "everything must arrive by 2026-12-06":** this order cannot. Ordered before 15:00 on Monday 2026-12-07 it ships the same day (DeviceMart: in-stock items paid before 15:00 on a business day); delivery the day after at the earliest. Build order that fits: CPU board, clock module and I/O board first (they need 169 of the 180 ordered 0.1 uF), video card and power distribution board when the top-up arrives.
- **DL-022 buy list "74HC157 x1":** x2 (one spare). **DL-023 "18 AWG green-yellow, 1 m":** green, 10 m (sold per 10 m).
- **74HC245 x2** is unnecessary if the 10 more decided on 2026-12-03 were bought (still not recorded).

### Rationale
- Every quantity is the shortfall in `build/hw/parts_summary.md` (generated from the netlists) plus a pack size or one spare; with the top-up every line of the summary is 0 or more (regenerated 2026-12-06). `python3 hardware/check_power.py`: 0 problems; all 22 `tools/loop.sh` stages pass (2026-12-06, Linux).
- Spares: a beginner build where one damaged chip stops a board; 18 single chips cost 8,745 KRW incl. VAT. 74HCT245D (SO20) is also used up (3 of 3, with 3 adapter boards) and is not on the list: a spare needs an adapter board too (owner option).
- Solid wire: the power jumpers need about 26 m (DL-023, assumed lengths) and the signal wiring was planned at 35 m of the 50 m ordered.
- Product-page facts now used instead of assumptions: BR-500C 2P 5.0 mm pitch, 250 V 10 A (the trunk block T0 carries the whole load, 4.54 A bound); 0.6 mm solid wire has a 0.6 mm conductor, about 1.3 mm over the insulation (`hardware/power.py` A_SOLID; no datasheet, copper not stated).

### Rejected alternatives
- **Soldering the trunk to the bars to keep 8 terminal blocks (DL-023 option):** the block costs 440 KRW incl. VAT and keeps the distribution board as drawn.
- **Other shops (11st, PartsParts, element14):** not on the owner's current list.

### Consequences / follow-ups
- **Owner decisions:** (1) place the order (or drop the spares, or 74HC245 if the 12-03 ten were bought); (2) earth wire colour; (3) build order given the delivery date.
- Record the outcome (placed, delivered, out of stock) here or in `docs/ORDER.md`; then the "PLANNED" wording in `hardware/report.py` and `check_power.py` goes.
- The order in the owner's spreadsheet layout (school form: number, name, quantity, unit price and amount incl. VAT, link, note) was produced as `MACROHARD_부품주문_1206.xlsx` (not in the repo, like the 12-01 form).
- Updated: `docs/order-2026-12-06-topup.csv` (new), `docs/ORDER.md`, `hardware/report.py`, `hardware/check_power.py`, `hardware/power.py` (earth wire text, A_SOLID source), `build/hw/` (generated), registry, README, hand-over.

### Owner review 2026-12-07
(1) Order: closed by DL-031 (all 25 lines on the combined order, not placed yet, DL-030). (2) **Earth wire colour: green with yellow heat-shrink bands along it and at both ends, accepted.** (3) Build order: void, everything arrives together (DL-027, DL-031).

---

## DL-025 — 2026-12-06 — ROM programmer (exhibition 1): Arduino Nano + two 74HC595, firmware and PC program

**Status: accepted by the owner 2026-12-07** (as recorded here, with the DL-028 burn plan change; not built, not tried on a chip).

**Components:** ROM programmer (function name, no alias; DL-001 prep work "Arduino ROM programmer"); the flash chips it burns: microcode ROMs 0-3 and the program ROM (CPU board), the timing flash (video card)

### Context
Every SST39SF010A of exhibition 1 must be burned before the machine can run: the four microcode ROMs (`build/microcode_rom0-3.bin`), the program ROM and the video card's timing flash (`build/hw/video_timing_rom.bin`). DL-001 planned an Arduino ROM programmer and the 12-01 order holds its parts (Arduino Nano CH340 x2, 74HC595 x3 "ROM writer", one PLCC32 socket "ROM writer 1"), but there was no wiring, firmware or PC program. The TI SN74HC595 data sheet (SCLS041J) was added to `tests/datasheets/` (its 16-pin VCC number read from the pin drawing; Table 5-1 lists it as "-").

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Circuit | One breadboard: Nano, U1 = flash on its PLCC32-to-DIP32 adapter, U2 / U3 = 74HC595 for A0-A7 / A8-A15 (cascaded QH' -> SER, SRCLR# high, OE# low). Nano D2-D9 = DQ0-DQ7, D10 SER, D11 SRCLK, D12 RCLK, A0 = A16, A1 WE#, A2 OE#, A3 CE# (10 kohm pull-ups on the three), D13 LED busy. 5 V from USB. Single source: `WIRING` in `tools/romprog/romprog.py`; table in `tools/romprog/README.md` |
| Firmware | `tools/romprog/romprog.ino`: direct port access; command sequences of the data sheet (Table 4); end of program / erase by the toggle bit with two confirming reads; timeouts 1 ms per byte, 125 ms per sector, 500 ms per chip (5x the data sheet maxima TBP 20 us, TSE 25 ms, TSCE 100 ms); every pulse >= 1 us. Line protocol at 115200 baud with a 16-bit checksum on each 256-byte block; bytes FF are not programmed but verified |
| PC program | `tools/romprog/romprog.py` (pyserial, added to `requirements.txt`): `plan` (label -> image, board, ref, breadboard, CRC-32), `burn <label>`, `write`, `verify`, `read`, `blank`, `id`, `wiring` |
| Burn plan | microcode0-3 -> CPU board U22-U25; program -> CPU board U131 (a diagnostic image from `tests/diag/` until a system ROM exists); video_timing -> video card U14. Label and CRC-32 written on each chip |
| Check | `tests/romprog/test_romprog.py`, loop stage `romprog`: the firmware compiled for the host against a model of the Nano ports, the two 595s (TI function table) and the SST39SF010A (Microchip data sheet: latching edges, Table 4 sequences, program clears bits only, 4 KB sectors, ID BF/B5, DQ6 / DQ7 status while busy, busy writes ignored, OE# low inhibits writes), wired from `WIRING`, driven through a pseudo-terminal by the real PC program |

### Rationale
- **Verified** (2026-12-06, Linux): the firmware builds for `arduino:avr:nano` with arduino-cli 1.6.0 and Arduino AVR core 1.8.8 (3,830 bytes of flash, 620 bytes of RAM, no warning in the sketch). `tests/romprog/test_romprog.py`: 22 checks pass: wiring complete (61 pins), README table current, chip ID, 128 KB image erased / programmed / verified / read back, sector erase limited to its sector, a write over an unerased sector reported, command-line `verify` and `write`, no model violation (bus contention, floating bus, inhibited write); injected faults caught: DQ3 stuck at 0, an erase that never ends, A0/A1 swapped in the wiring, DQ6/DQ7 swapped in the wiring. All 23 `tools/loop.sh` stages pass (new stage `romprog`).
- Nano pin -> AVR port bits from the Arduino AVR core 1.8.8 (`variants/standard/pins_arduino.h`); flash pin numbers from the data sheet's 32-pin PDIP figure (the adapter's DIP side, same assumption as `hardware/parts.py`); 595 pins from TI SCLS041J.
- Two 595s instead of 17 Nano pins for the address: the Nano has 18 free I/O pins besides the serial pair; 8 data + 4 control + 3 shift lines + the busy LED (D13) leave A4 and A5 spare.
- Toggle bit instead of fixed delays: a fixed wait at the maxima would take 131072 x 20 us = 2.6 s per chip, but would not detect a chip that never finishes; the toggle bit detects both.
- Verify by reading every byte back after programming (in the firmware, per block) and again over the whole image (PC program).

### Rejected alternatives
- **A commercial programmer (XGecu T48 and similar):** not sold by the allowed shops with domestic delivery (owner's spreadsheet, "private purchases": 11st shows only overseas shipping).
- **Nano pins for all 17 address lines:** not enough pins with the data bus and controls.

### Consequences / follow-ups
- **Owner decisions:** review DL-025.
- **Bench:** adapter pinout with a continuity tester; `id` without a chip (must not give BF B5) and with one; burn and re-verify after a USB replug; time a full chip. No PLCC extraction tool is on the order.
- **Parts:** the programmer uses one breadboard and three 0.1 uF of the machine's count (with the 12-06 top-up 0 breadboards and 3 capacitors are spare): burn first, then reuse its breadboard. 74HC595 x2 of 3, 10 kohm x3 of the 6 left (`build/hw/parts_summary.md`).
- **Missing image:** the system ROM (boot code that loads the font into font RAM, palette, monitor / loader) does not exist; until then the program ROM holds a diagnostic image. (Done 2026-12-06: DL-026.)
- Updated: `tools/romprog/` (new), `tests/romprog/` (new), `tests/datasheets/sn74hc595.pdf` / `.txt`, `tools/loop.sh` (stage `romprog`), `requirements.txt`, registry, README, hand-over.

---

## DL-026 — 2026-12-06 — System ROM (exhibition 1): boot code, temporary font, monitor / loader

**Status: PROPOSED** (owner review pending).

**Components:** boot ROM / monitor (alias TBD; DL-001 / DL-002 "boot ROM/monitor"), font ROM image (alias TBD: a temporary font, loaded into font RAM), program ROM image (CPU board U131), ROM programmer burn plan (DL-025: new label `system`), keyboard (alias TBD: PROPOSED key map)

### Context
DL-025 left the program ROM without a system image: the video card has a font RAM and a palette RAM that power up random (DL-006, DL-022), so nothing readable reaches the screen until a program loads them, and there was no monitor to type into or load programs with. The owner chose this as the next prep item before the parts arrive (2026-12-06).

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Source of truth | `rom/system.asm` (vectors, entry table, boot, monitor, palette, key map), `rom/font.inc` (generated by `rom/gen_font.py`), `rom/build.py` -> `build/rom/system_rom.bin` (32 KB, FF fill; `build/rom/` is not committed, like `build/diag/`). Use and tables: `rom/README.md` |
| Boot | SP = 0xFEFF; VCTRL = 0; ROWOFF = COLOFF = FONTPAGE = PALBANK = 0; palette bank 0; font page 0; characters = space, attributes = 0x0F; then VCTRL = 1 (display on, bank mode), as DL-013 requires (font and palette before the display). Every write to ports 0-3 waits for STATUS b7 = 0 |
| Font (temporary) | 8x8 ASCII from font8x8 by Daniel Hepper (public domain; `rom/third_party/font8x8_basic.h`), rows bit-reversed for bit 7 = leftmost pixel (DL-022). 0x00-0x1F blank, 0x7F full block, 0x80-0xFF the inverse of 0x00-0x7F (cursor = 0xA0). The character set is the owner's design; this is a placeholder |
| Palette (PROPOSED default) | Bank 0 = 16 PC text colours in RGB332: 00 02 14 16 A0 A2 A8 B6 49 4B 5D 5F E9 EB FD FF |
| Monitor | Prompt `*`; one line per command from the keyboard or the ESP32 (DDATA with RXRDY; CR or LF ends a line, empty lines ignored): `D aaaa` dump 64 bytes, `M aaaa bb ..` store (>= 0x8000), `G aaaa` CALL (RET returns), `C` video set-up again, `:...` Intel HEX (type 00 checked completely before storing, >= 0x8000; type 01 prints OK). Errors `?` / `ERR`. 40 x 30 screen, scrolling with ROWOFF; every new line is cleared first |
| Traps | Vector 0x0008 (BRK, IRQ) prints `BRK pppp A=aa`, 0x0010 (NMI) `NMI pppp A=aa` (return address, accumulator), then the monitor. The BRK service code k is not used by the ROM |
| Entry table (new interface, PROPOSED) | 0x0020 putc (A), 0x0028 getc (-> A), 0x0030 puthex (A), 0x0038 warm; call with `LDP X,#entry` / `CALL X`; Y kept; A, X, R0-R3, flags clobbered |
| RAM used | Fast page 0xFFDC-0xFFEF, line buffer 0xFC00-0xFC4F, stack from 0xFEFF. Programs may use the whole fast page (NTF allocates 0x20-0xE7 and uses 0xE8-0xEF): after `G` returns and at every monitor entry, `resync` clamps the cursor, resets the keyboard scanner and rewrites ROWOFF, COLOFF = FONTPAGE = PALBANK = 0 and VCTRL = 1; `C` reloads palette and font. stdlib's 0xF0-0xFF and call page are not touched |
| Keyboard | Scan of the DL-020 matrix (KROW one bit low, four NOPs, KCOL); a key counts after 24 equal scans (about 4 ms at 4 MHz), the next one after 24 scans with no key; Shift at row 7 column 0 (2-key rollover, DL-001). **Key map PROPOSED placeholder** (legends and positions are the owner's: four 4x4 keypads); table in `rom/README.md`, checked against the ROM |
| Burn plan | `tools/romprog/romprog.py`: new label `system` -> `build/rom/system_rom.bin`, CPU board U131. The `program` label (diagnostics) stays for the first power-on; both go into U131 |
| Check | `tests/rom/test_system_rom.py`, loop stage `system_rom` |

### Rationale
- **Verified** (`tests/rom/test_system_rom.py`, 61 checks, 2026-12-06, Linux; all 24 `tools/loop.sh` stages pass), emulator against a model of the ports: video card per DL-013 / DL-022 (VADDR, VDATA auto-increment, register alias every 4 bytes, writes to 0x3000-0x7FFF ignored, BUSY for a random 5-130 steps after each VDATA write, video RAM random at power-up, a write to ports 0-3 while BUSY counted as a violation), keyboard matrix with 2 ms contact bounce on press and release, ESP32 bytes with RXRDY and optionally TXBUSY after every write to ports 0-6. Boot: font, palette and the four registers complete when VCTRL b0 goes to 1; afterwards all 2048 attributes 0x0F and every character not on the banner a space; 6,358 video writes, 487,740 steps (122 ms at 4 MHz). Session (typed and sent): M, m with Shift, D with a backspace, unknown command, M into the ROM area, 4 Intel HEX records with a 43-character echo, a record with a bad checksum (ERR, nothing stored), end of file (OK), G of a loaded program that calls putc / puthex through the entry table, BRK, 4 dumps that scroll ROWOFF, a program that overwrites 0xFFDC-0xFFEF and the video registers and palette entry 0 (the monitor works on; C restores everything): the screen as text equals a terminal model of the whole session at every check, no violation in any run. Boot and `D 0000` also on the microcode model (`microcode.PipeCPU` with `build/microcode_rom0-3.bin`), with the same results. Two faults are caught: no BUSY wait (5,422 violations) and a 1-scan debounce against bouncing keys.
- **Why the ESP32 path in the monitor:** DDATA with RXRDY needs no DCMD command codes (still open, DL-002), so the ESP32 (or a PC through it) can type lines and send Intel HEX now; the keyboard and the ESP32 are read by the same `getc`.
- **Why Intel HEX:** plain text (lines can be typed, echoed and checked by eye), checksum per record, and every assembler / linker can produce it; checking the whole record before storing keeps a bad line from changing RAM.
- **Why `resync` instead of reserved fast-page bytes:** NTF already allocates the whole fast page below 0xF0; reserving bytes would change the NTF allocator (`compiler/ntf.py` FAST_HI) and existing programs.
- **Size:** 3,177 bytes assembled, all below 0x0F00 of the 32 KB (code 0x0000-0x092D, palette, strings and key map from 0x092E, font 0x0B00-0x0EFF); branches stay in their page through 40 NOPs inserted by `rom/build.py` (on paths run once per line or command), with `ALIGN 256` before the video set-up, `getc` and `kscan` so none lands in a hot loop.

### Rejected alternatives
- **BRK #k service calls** for putc / getc: the handler would have to find the return address on the stack (no SP read instruction) and costs 9 steps per entry; a fixed entry table is plain CALLs.
- **Font in a second ROM / ROM-mapped font:** the card's font is RAM (DL-006); the CPU must load it anyway.
- **Copying stdlib routines into the ROM:** stdlib lives in the RAM call page (CALLP); the ROM cannot CALLP its own code.

### Consequences / follow-ups
- **Owner decisions:** review DL-026; the key map (legends and positions); the character set (the font is a placeholder); the default palette; whether the entry table (0x0020-0x0038) becomes a contract for programs.
- **Bench items:** keyboard column settle time (four NOPs, about 3 us at 4 MHz, with 10 kohm pull-ups: membrane and wire capacitance UNVERIFIED); membrane bounce time against the 24-scan debounce; the BUSY polling against the real card; the ESP32 must send Intel HEX lines no faster than the monitor echoes them (one byte per RXRDY handshake already enforces that).
- **Burn order:** `program` (cpu_selftest) for the first power-on, then `system`.
- Updated: `rom/` (new), `tests/rom/` (new), `tools/romprog/romprog.py` (label `system`, plan note), `tools/romprog/README.md`, `tools/loop.sh` (stage `system_rom`), `.gitignore` (`build/rom/`), registry, README, hand-over.

**Follow-up 2026-12-08 (monitor guards; ROM only, no ISA, contract or hardware change, no new DL):** `M` and Intel HEX checked only the start address, so `M FEF0 ..` overwrote the monitor's return address (on the emulator the old ROM then ran from 0xA5A5 and halted at 0xA5B3), and a write could reach the line buffer or the variables. Now both check every byte's address first (`protect`): ROM (< 0x8000, also after a wrap past 0xFFFF), line buffer 0xFC00-0xFC4F, the whole stack page 0xFE00-0xFEFF and the variables 0xFFDC-0xFFEF are refused with `ERR` and nothing is stored (`M` now parses the whole line before storing). The monitor never wrote SOUND (DL-032), so a program that returned or stopped at a BRK with the beeper or the tone on kept sounding; `resync` (every entry to the monitor) now writes SOUND = 0. **Verified** (2026-12-08, Linux, `tests/rom/test_system_rom.py` 74 checks, FAILURES 0; the old ROM fails the new SOUND checks and halts on `M FEF0`): writes into each protected area and past 0xFFFF refused with nothing stored, writes next to them still stored, the monitor works on; SOUND 0 after a return and after a BRK. Figures now: boot 6,358 video writes, 487,738 steps (was 487,740); code 0x0000-0x09E7 (was 0x092D), palette, strings and key map 0x09E8-0x0AD8, font unchanged at 0x0B00; 55 page-padding NOPs.

**Follow-up 2026-12-08 (port range; ROM only, no ISA, contract or hardware change, no new DL):** `M` and Intel HEX stored into 0xFF00-0xFF1F. Since DL-016 a pointer store there is an ordinary RAM access (32 bytes) and never reaches a port, so `M FF0C 03` looked like a port write but only changed hidden RAM. `protect` now also refuses 0xFF00-0xFF1F with `ERR`, nothing stored; 0xFF20 and up (fast page outside the monitor's variables) is still written. **Verified** (2026-12-08, Linux, `tests/rom/test_system_rom.py` 76 checks, FAILURES 0; the old ROM fails the new checks: `M FF00`, `M FF1F` and Intel HEX records at 0xFF10 and 0xFF18 were stored): `M` and Intel HEX into the port range refused with nothing stored, `M FF20` still stored, the monitor works on. Figures: boot 6,358 video writes, 487,738 steps, code 0x0000-0x09E7, palette, strings and key map 0x09E8-0x0AD8, font 0x0B00 (all unchanged); 53 page-padding NOPs (was 55).

---

## DL-027 — 2026-12-06 — Exhibition 1 schedule delayed: the 12-01 order was never placed, build days 12/7-12/8 dropped

**Status:** the facts below are the owner's (2026-12-06); the single combined order is **PROPOSED**.

**Components:** first machine (alias TBD) as a whole: parts and schedule only, no design or interface change

### Context
DL-006 moved the order up to 2026-12-01 (`docs/order-2026-12-01.csv`, 76 lines, 462,671 KRW incl. VAT) so that every part would arrive by 2026-12-06 for the build days 2026-12-07/08 (DL-002, DL-006). DL-024 planned a top-up (`docs/order-2026-12-06-topup.csv`) and a build order (CPU board, clock module and I/O board first) because the top-up could not arrive by then. The outcome of the 12-01 order was never recorded.

### Recorded (owner, 2026-12-06)

| Item | State |
|---|---|
| 12-01 order | **Never placed.** No part of it is on hand. The `qty_ordered` / "ordered" figures in `docs/order-2026-12-01.csv` and `build/hw/*_parts.md` mean "on the 12-01 order list", not bought |
| Top-up (DL-024) | Not placed (unchanged) |
| Schedule | Plan delayed. The build days 2026-12-07/08 no longer apply and the machine does not have to be done by 2026-12-09. **New order, build and exhibition dates: not set** (owner) |
| "Everything arrives by 12/6" (hand-over §2, `docs/ORDER.md`) | Void |

### Proposed
- **One order:** place the 12-01 list and the 12-06 top-up together as one DeviceMart order once the new dates are set. Both lists already name DeviceMart only. At the prices recorded (12-01 list: 420,610 KRW excl. VAT; top-up items: 31,350) the combined items come to 451,960 KRW excl. VAT, **497,156 KRW incl. VAT**, 2,844 KRW under the 500,000 KRW budget (DL-008: the owner pays any excess). Above 66,000 KRW incl. VAT DeviceMart charges no delivery (product-page rule recorded in DL-024), so the top-up's own 2,700 KRW delivery drops out. **Prices and stock must be read again before ordering:** the 12-01 prices date from 2026-12-01 and stock was never shown.
- **The DL-024 build order** (video card and power distribution board after the top-up arrives) is no longer needed once everything arrives together.

### Rationale
- Owner's statement, 2026-12-06. Nothing in the repo recorded the order as placed or delivered, so no tool output changes: `hardware/report.py` and `hardware/check_power.py` already count the 12-01 list as "ordered" and the top-up as PLANNED.
- The top-up was a separate order only because of the deadline (DL-024); with no deadline a second order only adds a delivery fee and a second check of what arrived.

### Rejected alternatives
- **Place the 12-01 list now, unchanged, and the top-up separately:** the 12-01 list is short of what the netlists need (DL-022 to DL-024), and two deliveries cost the 2,700 KRW fee again.

### Consequences / follow-ups
- **Owner decisions:** new order, build and exhibition dates; place one order or two; whether the 74HC245 x10 decided on 2026-12-03 was bought (if not, the top-up's x2 covers the netlists); the spare SST39SF010A x3 (private purchase, `docs/ORDER.md`; the video card's timing flash is one of the spares, DL-022): bought or not, now without the 12/6 deadline.
- **Time freed before the build:** decisions accepted under the deadline can be reopened by the owner, for example the video card's pixel-rate paths that pass at 25 C only (DL-022), no power-on reset (DL-019), the COND gate (DL-017 / DL-018). Nothing is reopened by this entry.
- **Labour plan** (hand-over §5) assumed the build days 2026-12-07/08 and the prep days 12/4-12/6: re-plan when the dates are set.
- **Outside the repo** (owner): the Korean working copy of the hand-over, the order spreadsheet and the school order forms (`MACROHARD_주문목록_1201.xlsx`, `MACROHARD_부품주문_1206.xlsx`).
- Optional: `hardware/report.py` could label the 12-01 column "on 12-01 list" instead of "ordered" (generated `build/hw/` would change); not done here.
- Updated: decision log, hand-over, README, `docs/ORDER.md`. Registry unchanged (no component changes).

---

## DL-028 — 2026-12-06 — Program ROM image select: jumpers on U131 A15 / A16 (four 32 KB images)

**Status:** jumpers chosen by the owner (2026-12-06, over swapping chips); **exhibition layout decided by the owner 2026-12-07** (0 `cpu_selftest`, 1 `memtest`, 2 `doom8v3`, 3 system ROM; "Owner decision 2026-12-07" at the end of this entry); pull-up direction, default image, bring-up layout and tool changes **PROPOSED** (owner review continues).

**Components:** CPU board (alias TBD): program ROM U131 and two new resistors R7 / R8; program ROM image (DL-026); ROM programmer burn plan (DL-025); diagnostic programs (`tests/diag/`)

### Context
The program ROM (CPU board U131, SST39SF010A, 128 KiB) had A15 and A16 tied to GND (DL-018), so it held one 32 KB image: the system ROM (DL-026) or a diagnostic or one game; doom8v3 needs code and tables below 0x8000 and cannot be loaded by the monitor (open item, 2026-12-06). Swapping chips needs a PLCC extraction tool that is not on the order (DL-025). Options were swapping chips or two switches / jumpers; the owner chose jumpers.

### Decided

| Item | Decision |
|---|---|
| Circuit | U131 A15 (pin 3) -> net `ROM_A15`, A16 (pin 2) -> net `ROM_A16`. Each has a 10k pull-up to VCC (single resistors R7, R8 on BB32, next to U131). A jumper wire from the net to the GND rail makes the bit 0; open = 1. **PROPOSED:** pull-up + jumper to GND rather than pull-down + jumper to 5 V, because a jumper end left loose then carries GND, not the supply |
| Images | The CPU still sees 0x0000-0x7FFF; image n = (A16, A15) is at chip address 0x8000 x n. No jumpers = **image 3** |
| When to move a jumper | With the power off, or with RESET held (clock module button), then release RESET. Moving it while the CPU runs changes the code under it |
| Bring-up layout (PROPOSED) | 0 `cpu_selftest` (both jumpers), 1 `memtest` (A16), 2 `apps` (A15), 3 system ROM (none): one burn for the whole bring-up, and with the jumpers removed the machine boots the monitor. The exhibition layout (which games go into images 0-2) waits for the games decision (open items) |
| Packing | `rom/pack.py` -> `build/rom/program_rom.bin` (128 KB) and `program_rom.txt` (layout, CRC-32 per image); images are built from source; `--image N=FILE` / `N=empty` |
| Burn plan | `tools/romprog/romprog.py`: label `program` = the packed 128 KB image; label `system` (DL-026) **removed** (the system ROM is image 3 of `program`). New `write FILE --image N` / `verify FILE --image N`: erases only that image's eight 4 KB sectors, writes the file padded to 32 KB, the other three images stay |
| Memory map, ISA, microcode, other boards | Unchanged |

### Rationale
- **Electrical** (SST39SF010A data sheet DS20005022C, Table 7, in `tests/datasheets/sst39sf010a.txt`): ILI <= 1 uA, so an open line sits at most 10 kohm x 1 uA = 10 mV below VCC (4.653 V lowest chip supply, `hardware/check_power.py`), far above VIH 2.0 V; a jumpered line is at the GND rail, below VIL 0.8 V. Current per jumpered line 5.25 V / 9.5 kohm (10k -5 %) = 0.55 mA; the power model counts 0.55 mA per resistor (bound at 5.5 V): CPU board 2.089 -> 2.090 A, total bound 4.544 -> 4.545 A, lowest chip supply unchanged 4.653 V. The lines are static: no timing path changes (they settle long before RESET is released; flash TPU-READ 100 us, Table 8). No unused input is left floating.
- **Parts:** two R10K singles (the data bus keeps its 10k SIP); machine-wide 26 of the 30 ordered 10k resistors are used (4 spare), jumper wires from the kits. **No order change.**
- **Verified** (2026-12-06, Windows): `hardware/check_cpu.py --quick` runs the random programs from images 0-3 in turn (jumper nets set as on the board, open lines left to their pull-ups), the `[IO:k]` program from image 0 and `cpu_selftest` from image 0, all in lockstep with the microcode model; the other three images hold a scrambled copy, and a run with the jumpers ignored is caught at the first fetch. `tests/rom/test_pack.py` (loop stage `rom_pack`): netlist contract (U131 pins, pull-ups, externals, jumper table), layout byte-equal to the source images, image 3 = system ROM, `--image`, size check, first fetch from each image on the board netlist. `tests/romprog/test_romprog.py`: `--image` against a Python flash model (erases sectors 0x10000-0x17000 only, other images unchanged). The firmware-model part of that test needs g++ and did not run on this machine. `tools/loop.sh` on Windows: 24 of 25 stages pass, `romprog` fails only for the missing g++ (as before this change); `hardware/check_cpu.py` without `--quick` also passes (`apps` from image 2).

### Rejected alternatives
- **Swap chips between programs:** needs a PLCC extraction tool (not on the order) and wears the adapter socket; one image at a time.
- **Pull-down + jumper to 5 V:** no jumpers would boot image 0, but a loose jumper end carries the supply.
- **Toggle switches on the panel:** the order has one spare MTS-102 (5 ordered, 4 used); two would need a top-up line and panel wiring. Jumpers can be replaced by switches later without a netlist change (same nets).

### Consequences / follow-ups
- **Owner decisions:** review DL-028; the exhibition layout once the games decision is made; whether the jumpers become panel switches.
- **Bench items:** the jumper wire from U131 pin 2 / 3 to the GND rail on BB32 (short, same breadboard); `romprog.py write --image` on a real chip.
- **Burn order** (replaces DL-026's `program` then `system`): `burn program` once; bring-up by moving jumpers (`tests/diag/README.md`).
- Updated: `hardware/cpu.py`, `hardware/check_cpu.py`, `hardware/check_clock.py` and `hardware/check_io.py` (their test programs now load into image 3, the image with the jumpers open), `build/hw/` (regenerated), `rom/pack.py` (new), `tools/romprog/romprog.py`, `tests/rom/test_pack.py` (new), `tests/romprog/test_romprog.py`, `tools/loop.sh` (stage `rom_pack`), `rom/README.md`, `tools/romprog/README.md`, `tests/diag/README.md`, registry, README, hand-over, open items.

### Owner decision 2026-12-07
**Exhibition layout:** image 0 `cpu_selftest` (both jumpers), 1 `memtest` (A16), **2 `doom8v3` (A15)**, 3 system ROM (no jumpers). `doom8v3` replaces `apps` once bring-up is done: `python3 rom/pack.py --image 2=doom8v3`. The bring-up layout (the `rom/pack.py` default) is unchanged. The rest of this entry stays PROPOSED while the owner reviews it; the jumpers stay jumpers (no panel switches decided).

---

## DL-029 — 2026-12-06 — DOOM8 v3 ported to the exhibition-1 hardware contract

**Status: accepted by the owner 2026-12-07**, with two game changes (doors also open when walked into; restart at E1M1 instead of HLT), both implemented 2026-12-07; see "Owner review 2026-12-07" at the end of this entry. `games/doom8` (v2) is not ported and is dropped for exhibition 1.

**Components:** `games/doom8v3` (game, device model, runner, new ROM image builder); program ROM image (DL-028: `rom/pack.py` source name `doom8v3`); video board, I/O board (no change: the game now uses their contract); joystick panels (the game uses the second panel); `tools/profile_mix.py` (uses the new model)

### Context
The open item of 2026-12-06 found that doom8v3 was written against its own ASSUMED device model (`dev_v3.py`), not the DL-007 / DL-013 / DL-020 / DL-022 contract: VCTRL b3 font select and glyph x 8 + row font addresses, JOY at port 5 (which reads JOY2 on the I/O board), active-high joystick bits, b5 / b6 buttons that do not exist, a 64 x 19 screen (40 x 30 shown), TONE 0 = silence. Further mismatches found while porting: the call page (stdlib + `qmul`) was assembled into RAM at 0x8000 and only existed because the emulator loaded it, so a ROM image would call into random RAM; the font upload wrote VCTRL without polling BUSY (DL-013 asks for it before every write to ports 0-3); the game never wrote attributes or the palette (random at power-on); `waitkey` and the intermission TIME counted JOY reads as frames of an assumed 10 fps, so on the hardware the intermission would end after about 0.4 ms. No ISA, microcode, hardware or contract change.

### Decided

| Item | Decision |
|---|---|
| Screen (PROPOSED) | **20 ray columns x 2 cells = 40 cells**, same 90 degree field of view (camera plane -1..1); view 40 x 16 cells + 3 status-bar rows, in VRAM rows 0-18, columns 0-39; **ROWOFF = 27** puts them on screen rows 5-23 of 30 (rows 19-31 hold glyph 0). Sprite x projection 640 / depth (was 1024 / depth: 20 cells instead of 32 per unit of lateral / depth); centre column 20; pistol column 20, shotgun pellets 17-23 (7 pellets as before; 1.6 x the old spread angle); gun at the centre. Status bar for 40 columns: ammo 1-4, health 8-12, arms 15-16, face 19-20, key 23. Text screens 12 columns further left. Ray tables keep 128 bytes per angle (80 used) |
| Video writes | Font page 0: VADDR = 0x8000 + glyph x 8 + line set once, then one VDATA write per byte (auto-increment). Blit: VADDR_H once per row, VADDR_L only where a run of changed cells starts. BUSY polled before every write to ports 0-3, VCTRL included. Text screens clear 40 x 19 cells with one VADDR per row |
| Set-up after RESET | `vinit`: VCTRL = 0; ROWOFF 27, COLOFF / FONTPAGE / PALBANK 0; palette bank 0 (16 entries); characters 0x0000-0x07FF = 0; attributes 0x0800-0x0FFF = 0x01, status bar rows from a table. Fonts uploaded, then VCTRL = 1 (DL-013: font and palette before the display) |
| Colours (PROPOSED) | Fixed per region, written once: view foreground 0xDA (light warm grey) on black; status bar grey 0xB6, digits and heart red 0xE4, face 0xF6, key blue 0x2B, top border 0x92 (RGB332). The view stays monochrome (one attribute) |
| Input (PROPOSED) | `readjoy` reads JOY (+0xA) and JOY2 (+0xD), active low, into the game's input bits. Panel 1: up forward, down back, left / right turn, fire. Panel 2: left / right strafe, fire = use (doors, exit switch) and strafe modifier with panel 1 left / right, up / down = weapon switch |
| Sound (PROPOSED) | TONE values are reload values N, f = 15625 / (2 (256 - N)): N = 256 - p / 4 from the old period bytes p keeps their pitch order, 135 Hz (locked door) to 1302 Hz (fireball). Between sounds the game writes N = 0 (30.5 Hz): the tone generator has no off value (DL-020), so a low tone sounds whenever MUTE is off |
| Timing | `waitkey` (intermission, death screen): at least 0.5 s, then fire or use on either panel, at most 8 s, counted in VBLANK starts (STATUS b2). Intermission TIME = frames / 44 (`TIMEFPS`, the average gameplay rate on the contract model at 4 MHz, 44.4 fps; the game is not tied to VBLANK, so TIME is approximate); minutes counted while dividing (no 255 s wrap) |
| Memory | `build_v3.py` assembles the game, copies the call page (0x8000-0x80E3) into the ROM block `CP_IMG` and refuses any other byte assembled at 0x8000 or above. At RESET the game copies `CP_IMG` to 0x8000-0x80FF and clears the fast page 0xFF20-0xFFEF |
| ROM image | `python3 games/doom8v3/build_v3.py` -> `build/rom/doom8v3.bin` (32 KB, FF fill); `python3 rom/pack.py --image N=doom8v3` builds it into image N. Which image it takes in the exhibition layout is the owner's decision (DL-028); the bring-up layout is unchanged |
| Device model | `dev_v3.py` is now a model of the contract: 64 KB video space with random contents, ROWOFF / COLOFF / FONTPAGE / PALBANK, palette, attributes, the write timing of DL-022 (one write per visible line, 21 steps in vertical blanking or with the display off), STATUS b2 / b4 / b7, JOY / JOY2 active low, TONE. It reports violations: a write to ports 0-3 while BUSY, VCTRL reserved bits, ports with no device, and anything shown that was never written (checked every frame) |

### Rationale
- **20 columns instead of showing the middle of 64:** the same field of view as before, and square projection: walls are 20 rows high per unit at distance 1 (half height 80 / t, t in 1/8 cell), and 40 cells across 2 units are 20 cells per unit; the 64-cell screen had 32 per unit (1.6 x wider than high). The engine also casts 20 rays instead of 32. Cropping the middle 40 cells (COLOFF 12) would keep the stretch and narrow the view to 64 degrees.
- **ROWOFF instead of moving the game rows:** one register write; the blit, HUD and text code keep row x 64 + column.
- **Auto-increment:** the font upload drops from 3 port writes per byte to 1 and the blit needs no VADDR_L inside a run.
- **Panel 2 for strafe / use / switch:** panel 1 has five buttons and all are used; the panels are side by side on the exhibition table (DL-006). b5-b7 of JOY read 1.
- **Verified** (2026-12-07, Windows, emulator + contract model `dev_v3.py`, `games/doom8v3/run_doom8v3.py` PROBLEMS 0): the bot finishes both maps through the two panels (1,584 frames; E1M1 5/5 kills, 5/5 items; E1M2 5/5, 5/5; HP 80); 0 contract violations and nothing shown that was never written (checked every frame); the ray caster equals `gen_v3.refcast` in all 3,160 columns checked; every sound plays; the ROM is never written; with other RAM and VRAM contents at power-on the first 150 frames write the same ports; microcode lockstep 60,000 instructions from RESET and from three snapshots. Gameplay frames 90,024 clock steps average (max 159,379): **44.4 fps at 4 MHz (slowest 25.1)** including the waits for the card, 271 port writes per frame (209 VDATA, 61 VADDR; the 64-column version wrote 685). On the CPU board netlist (`tests/rom/test_pack.py`): the image from program ROM image 2 with random RAM runs 12,000 clock steps in lockstep with the microcode model, copies its call page, runs `sl_init` from RAM and makes the first `vinit` writes. Not verified: the real card, panels and tone generator (not built); the ESP32 mirror (TXBUSY) only as `--esp32`, not in this run.

### Rejected alternatives
- **Crop to the middle 40 of 64 cells (COLOFF 12):** no projection change, but 64 degrees of view, the 1.6 x stretch stays and 12 of 32 rays are cast for nothing.
- **A taller view (24 rows):** new wall heights and sprite scales (art), not a port.
- **Colour per glyph class** (attributes written with the characters): about twice the writes for changed cells; a possible later step, not needed to run on the contract.
- **Changing the contract** (option (b): a TONE off value, more buttons, a wider screen): hardware changes; the owner asked for the port.

### Consequences / follow-ups
- **Owner decisions:** review DL-029; **TONE silence** (accept the 30.5 Hz idle tone, keep MUTE on, or a tone-off gate as a DL-010-style I/O board change); **doors need panel 2** (a visitor using only panel 1 cannot open doors; option: open doors by walking into them); which program ROM image holds the game; HLT after the death screen and after the last map (the machine then needs RESET; option: restart at E1M1).
- `games/doom8` still differs from the contract (open items).
- `build/doom8v3_play.mp4` still shows the 64-column version (no ffmpeg on the machine that made this change; regenerate with `run_doom8v3.py --video`). `build/profile_mix.txt` was not regenerated; `tools/profile_mix.py` now counts the waits for the video card too.
- Updated: `games/doom8v3/` (`doom8v3.asm`, `engine.inc`, `engine2.inc`, `engine4.inc`, `engine5.inc`, `gen_v3.py`, `tables.inc` regenerated, `dev_v3.py`, `run_doom8v3.py`, `build_v3.py` new, `t1.py` removed: a scratch script for the old model whose column check is now in the runner, `REPORT.md`, `WORKLOG.md`), `rom/pack.py`, `rom/README.md`, `tests/rom/test_pack.py`, `tools/profile_mix.py`, `isaac_newtoast_isa_rev3_decisions.md`, registry, hand-over, open items.

### Owner review 2026-12-07

| # | Item | Owner decision |
|---|---|---|
| 1 | DL-029: screen (20 rays x 2 cells, ROWOFF 27), colours, panel-2 buttons, sound pitches, TIME rate | Accepted |
| 2 | TONE silence | Closed by DL-032 (SOUND b1 = tone on) |
| 3 | Doors need panel 2 | **Doors also open when the player walks into them**, so panel 1 alone can finish a map; panel-2 use stays. To implement in `games/doom8v3` (locked doors still need their key). **Implemented 2026-12-07** (see below) |
| 4 | Which program ROM image | **Image 2** of the exhibition layout (DL-028 owner decision) |
| 5 | HLT after the death screen and after the last map | **Restart at E1M1** (new game state: health, ammo, weapons, keys, map) instead of HLT, so no RESET is needed between visitors. To implement. **Implemented 2026-12-07** (see below) |
| 6 | `games/doom8` (v2) | **Dropped for exhibition 1:** not ported, not shown; the source stays in the repo unchanged as history |

Items 3 and 5 change the game, not the contract: after them `games/doom8v3/run_doom8v3.py` must still report PROBLEMS 0 and the bot run, REPORT and WORKLOG are updated.

**Implemented 2026-12-07 (items 3 and 5; game only, no ISA, contract or hardware change):**
- **Item 3:** `trymove` keeps the map cell that blocked a move; when the **forward** move of a frame is blocked, `bump` uses that cell exactly as the use button does (`useact`, shared with `douse`): a door opens, a blue door opens only with the key, otherwise it gives the locked sound once per contact (not every frame while the stick is held). **The exit switch is included:** it is a wall cell that also needed the use button, so without it panel 1 alone could not finish a map, which is the stated aim of the decision. Backing or strafing into a cell does nothing. If the owner wants doors only, the exit switch is one compare in `bump`.
- **Item 5:** after the death screen and after the last map's intermission the game jumps to its RESET code (`JMPF reset`) instead of HLT: stack, call page copy, game variables cleared, `sl_init`, `vinit` (display off, registers, palette, characters, attributes), fonts, E1M1. The display is off for the `vinit` writes, as after power-on.
- **Verified** (2026-12-07, macOS, emulator + contract model `dev_v3.py`, `games/doom8v3/run_doom8v3.py` PROBLEMS 0, 1,442 frames): the bot plays E1M1 with panel 1 only (4 doors and the exit switch opened by walking into them, JOY2 untouched as read by the game; 5/5 kills, 4/5 items) and E1M2 with the panel-2 use button (4 doors and the exit switch; 5/5 kills, 3/5 items), HP 100; the game restarts after the last map (no HLT); a second game, with HP set to 1 by the runner, ends in the death screen and restarts; at the first frame of both new games the game variables (fast page), map, things, doors, characters and attributes equal those of the first frame after power-on (HP 100, ammo 50, no shotgun, no key, E1M1). Scripted locked-door test (player placed in front of the E1M2 blue door, no things): without the key the door stays shut and sounds twice for two contacts; with the key walking into it opens it. 0 contract violations, nothing shown that was never written, ray caster equal to `gen_v3.refcast` in 2,820 columns, every sound plays, lockstep from RESET and three snapshots OK; gameplay 89,507 clock steps average (max 159,379), 44.7 fps at 4 MHz (the bot's route changed, the engine cost did not); code + tables still end at 0x7C00. `tests/rom/test_pack.py`: FAILURES 0. Runner fixes found on the way: the ray-caster check now skips a frame whose column buffers still hold another level's render, and door classification uses JOY2 as the game read it (`readjoy` reads JOY2 before JOY, so in the model panel 2 lags the bot by one frame). Not verified: the real panels and card (not built).

**Follow-up 2026-12-08 (game only; no ISA, contract or hardware change, no new DL):** `waitkey` (intermission, death screen) accepted fire / use after 0.5 s while still **held** and never waited for its release: a visitor who died holding fire saw the death screen for 0.5 s and the new game fired in its first frame. It also took INP b5, which `readjoy` sets for panel 2 left / right (strafe) as well as for panel 2 fire, so strafe counted as "use" there, against the Timing row above (fire or use). Now `waitkey` reads the fire bit (b4) of JOY and JOY2 directly and goes on only after both were seen up, then pressed, then released; the 0.5 s minimum and the 8 s limit stay (a button held past 8 s still ends the screen). `loadlevel` sets INPP (previous input) to 0xFF, so a panel-2 button held across a level start (weapon switch, use) is not a new press. **Verified** (2026-12-08, Linux, `run_doom8v3.py --waitkey-check`, scripted, PROBLEMS 0; also part of the full run): the player dies holding fire; the death screen stays through 30 reads with fire held, then (after reads with nothing pressed) 10 with panel 2 left and 10 with a new fire (or use) press held, and ends at the first read after its release (read 65); the new game, with panel 2 up held across its start, neither fires nor switches weapon in frames 1-6 and switches on the next press. The old `waitkey` fails it (screen ends at read 0, a shot in frame 1), and so does the new one without the INPP line (switch on the held button). Full bot run: Full bot run (`run_doom8v3.py`, 2026-12-08, Linux): PROBLEMS 0, 1,456 frames, 44.7 fps at 4 MHz (89,507 clock steps average, max 159,384), 0 contract violations, ray caster equal in 2,820 columns, both new games equal to power-on, lockstep from RESET and three snapshots OK.

---

## DL-030 — 2026-12-07 — Exhibition 1 has no schedule: the parts order waits for the school budget

**Status:** facts from the owner (2026-12-07). Nothing is proposed or decided by this entry.

**Components:** first machine (alias TBD) as a whole: parts and schedule only, no design or interface change

### Context
DL-027 recorded that the 12-01 order was never placed and left the new order, build and exhibition dates "not set". This entry records why no dates can be set yet.

### Recorded (owner, 2026-12-07)

| Item | State |
|---|---|
| Plan | **There is no plan:** no order date, no build days, no exhibition date |
| What the order waits for | The budget from the school. The parts order cannot be placed before the school gives it |
| When the budget comes | **Not known** (owner). Nothing else about the schedule is known |
| Budget amount | Not changed by this entry (500,000 KRW, owner pays any excess: DL-008) |

### Rationale
- Owner's statement, 2026-12-07. No date, deadline or estimate is assumed in the repo until the owner gives one.

### Rejected alternatives
- None: nothing was decided.

### Consequences / follow-ups
- **Order sequence once the budget arrives:** read DeviceMart prices and stock again (the recorded prices date from 2026-12-01; the PROPOSED combined order of DL-027 is only 2,844 KRW under budget at those prices, so a small price rise can take it over), then place the order. Build days, the labour plan (hand-over §5) and the exhibition date follow from the order date, not before.
- **Owner decisions that do not wait for the budget** (from DL-027): one combined order or two; whether the 74HC245 x10 decided on 2026-12-03 was bought; whether the spare SST39SF010A x3 (private purchase) was bought.
- **Work that needs no parts continues:** the owner reviews of DL-018 to DL-029 and software. DL-027 already allows decisions accepted under the old deadline to be reopened; nothing is reopened here.
- **Outside the repo** (owner): the Korean working copy of the hand-over.
- Updated: decision log, hand-over, README, `docs/ORDER.md`. Registry unchanged (no component changes).

---

## DL-031 — 2026-12-07 — One combined order: the top-up and the spare flash go on the school order sheet

**Status:** decided by the owner (2026-12-07). Still not placed: the order waits for the school budget (DL-030).

**Components:** first machine (alias TBD) as a whole: parts only, no design or interface change. Order lists `docs/order-2026-12-01.csv`, `docs/order-2026-12-06-topup.csv`; private purchases in `docs/ORDER.md`

### Context
DL-027 PROPOSED placing the 12-01 list and the DL-024 top-up as one order, and left two questions open: whether the 74HC245 x10 decided on 2026-12-03 was bought (the top-up's 74HC245 x2 depended on it), and the spare SST39SF010A x3, planned as a private purchase (`docs/ORDER.md`; one of them is the video card's timing flash, DL-022).

### Decided (owner, 2026-12-07)

| Item | Decision |
|---|---|
| One order | The owner has put the additional parts on the order sheet: when the school gives the budget they are ordered together with the 12-01 list. DL-027's PROPOSED single order is **accepted** |
| Top-up | **All 25 lines** of `docs/order-2026-12-06-topup.csv` (7 required, 18 one-of-each spares) |
| 74HC245 x10 (2026-12-03) | **Already in the 12-01 list** (its 35 include them); they were not a separate purchase. The netlists need 37 (`build/hw/parts_summary.md`: 2 short against the 35), so the top-up's **74HC245 x2 stays** |
| Spare SST39SF010A x3 | **Moved from private purchase to the school order sheet.** Shop, part number and price are on the owner's sheet, not in the repo (DeviceMart's domestic stock was 7 chips, all on the 12-01 list, DL-006) |

### Rationale
- Owner's statement, 2026-12-07.
- 74HC245 count: 30 CPU board + 3 I/O board + 4 video card = 37 needed, 35 on the 12-01 list, 2 on the top-up (`hardware/report.py` output, unchanged by this entry).

### Rejected alternatives
- **Two orders (12-01 list now, top-up later):** rejected in DL-027 (a second delivery fee and a second check of what arrived); the owner chose one.

### Consequences / follow-ups
- **Budget:** at the recorded prices the 12-01 list and the top-up come to 497,156 KRW incl. VAT, 2,844 KRW under the 500,000 KRW budget (DL-027). The three spare flash chips are not in that figure; their price is not in the repo. At DeviceMart's recorded price for this chip (1,650 KRW excl. VAT, 12-01 list) three would cost 5,445 KRW incl. VAT and take the order **over budget**; another shop's price is not known. The owner pays any excess (DL-008). Prices and stock must still be read again before ordering (DL-030).
- `docs/ORDER.md`: the spare flash moves from "Private purchases" to the order; its shop and price can be added there when the owner gives them. Its "must arrive by 12/6" is void (DL-027).
- The top-up stays PLANNED in `hardware/report.py` / `check_power.py` until the order is placed and delivered (DL-024).
- Closes the DL-018 owner question "74HC245 for the whole machine (were the 10 bought?)", the DL-024 74HC245 question and the two DL-027 / DL-030 order questions.
- **Outside the repo** (owner): the order sheet itself; the Korean working copy of the hand-over.
- Updated: decision log, `docs/ORDER.md`, `docs/order-2026-12-06-topup.csv` (74HC245 note), hand-over, README. Registry unchanged (no component changes).

---

## DL-032 — 2026-12-07 — SOUND b1 = tone on: an off switch for the tone generator (port contract change)

**Status:** decided by the owner 2026-12-07 (option (b) of DL-020 owner decision 6, chosen in the DL-020 review). Implemented and checked in simulation (below); not built.

**Components:** I/O board (function name: SOUND 74HC74 U23 second half, tone output 74HC161 /CLR); port contract (DL-007 SOUND bits); `games/doom8v3` (sound code, contract model `dev_v3.py`, runner); `hardware/check_io.py`; `tests/timing_b2.py` (note only). **Not affected:** ISA, microcode, CPU board, clock module, video card, connectors (DB1 is already on the I/O bus), ESP32 link and firmware (SOUND is not mirrored: the TX latch takes ports 0-6 only), system ROM, `lib/stdlib.asm`, NTF, `games/doom8` (still on its own ASSUMED model, open items).

### Context
The tone generator (DL-006, DL-020) has no off value: f = 15625 / (2 (256 - N)) Hz gives 30.5 Hz to 7.8 kHz for every N, and only the MUTE toggle silences it. The TONE latch has no reset, so after power-on and RESET it sounds at a random pitch. `games/doom8v3` (DL-029) wrote N = 0 between sounds, a constant 30.5 Hz tone (DL-029 owner decision "TONE silence"). The DL-020 owner decision offered (a) accept, (b) a tone on/off bit; the owner chose (b).

### Decided

| Item | Decision |
|---|---|
| Port contract | **SOUND (+0xB, W): b0 beeper, b1 tone on, b2-b7 reserved (write 0). Both bits cleared by RESET.** TONE (+0xC, W) unchanged: reload value N, f = 15625 / (2 (256 - N)) Hz; the tone sounds only while SOUND b1 = 1. Amends DL-007 "SOUND: b0 speaker, others reserved" |
| Circuit | Second flip-flop of the SOUND 74HC74 (U23, until now unused): D = `DB1`, CLK = `nPW11`, /CLR = `nRST_IO`, Q = `TONE_EN` -> /CLR of the tone output 74HC161 (whose bit 0 is `TONE`). `TONE_EN` = 0 holds the output at 0 (the SN74HC161 clear is asynchronous, data sheet SCLS297); the reload divider keeps running |
| Software rules | Write TONE before setting SOUND b1 (the TONE latch is random at power-on). Change the pitch by writing TONE; b1 stays. SOUND is write-only: a program that uses both the beeper and the tone keeps a copy of both bits |
| doom8v3 | Each game frame: a sound event -> TONE = N, SOUND = 0x02; no event -> SOUND = 0. `waitkey` (intermission and death screens) writes SOUND = 0 first, so a sound of the last game frame does not run on. `TONE_IDLE` removed; SND = 0 means "no sound" (every sound N is non-zero) |

### Rationale
- **No new parts:** the spare half of U23; no new gate. **No new timed path:** b1 is latched like b0 (row "port write data -> latch setup", 173/202 ns, unchanged); `TONE_EN` drives an asynchronous clear. If its release falls inside the 161's CLR-inactive setup (31 ns, SN74HC161) the output starts one oscillator period later: audio only (note in `tests/timing_b2.py`).
- Silent after RESET (it was a random pitch), and doom8v3 has no idle tone.
- **Power** (`hardware/check_power.py`, 0 problems): the second U23 output adds one 50 pF load to the model: I/O board 0.410 -> 0.411 A, total bound 4.545 -> 4.546 A; the distribution summary (lowest supply, x1.44 margin) is unchanged.
- **Verified** (2026-12-07, Windows): `hardware/check_io.py` (full and `--quick`): SOUND 0x03 sets both bits; RESET clears b0, b1, TXBUSY, RXRDY; with b1 = 0 after RESET the tone output stays 0 for 66,000 oscillator periods at N = 255; with b1 = 1 the half periods are exact for N = 255, 254, 200, 0 (`--quick`: 255, 254, 240); clearing b1 stops the tone at once (TONE 0, no edge); CPU board + I/O board program writes SOUND 0x03 and both bits latch; 0 problems. A netlist with the tone counter's /CLR tied high instead is caught (static check: `TONE_EN` driven but unused). `games/doom8v3/run_doom8v3.py` against the updated contract model: PROBLEMS 0; the tone is on in 120 of 1,578 gameplay frames, one per sound event (pistol 45, fireball 16, pain 12, shotgun 12, imp death 10, pickup 10, door 8, imp sight 7; locked door not met in the bot run, as before), no idle tone; 44.4 fps at 4 MHz (slowest 25.1), 271 port writes per frame (unchanged). `tools/loop.sh`: 24 of 25 stages pass; `romprog` fails only for the missing g++ (as before).

### Rejected alternatives
- **(a) Accept the idle tone** (DL-020 as built): a 30.5 Hz tone whenever MUTE is off.
- **N = 0 decoded as off:** needs an 8-input NOR on the TONE latch (no spare gates, DL-020) and loses the 30.5 Hz pitch.
- **AND gate on the tone output with an enable bit:** no spare 74HC08 gate on the I/O board; the /CLR uses none.
- **Keep MUTE on and play effects on the beeper (SOUND b0):** loses the tone generator.
- *Erratum 2026-12-08:* "no spare 74HC08 gate on the I/O board" above is wrong. `hardware/ioboard.py` (`build/hw/io_netlist.csv`) leaves unused, inputs tied to GND: one AND in U2 (74HC08), three NAND in U18 (74HC00), three OR in U10 (74HC32) and four inverters in U1 (74HC04). So "no spare gates" under "N = 0 decoded as off" is also inexact; an 8-input zero decode still needs more gates than these. The chosen /CLR solution is unaffected (it needs no gate either way).

### Consequences / follow-ups
- Closes DL-020 owner decision 6 and the DL-029 owner decision "TONE silence"; the open-items games table row "TONE 0 = silence" is fixed for doom8v3 (doom8 is not ported).
- Any later program that uses the tone sets SOUND b1 (and writes TONE first).
- `build/doom8v3_play.mp4` and `build/profile_mix.txt` are still stale (DL-029).
- **Outside the repo** (owner): the Korean working copy of the hand-over.
- Updated: `hardware/ioboard.py`, `hardware/check_io.py`, `hardware/report.py` (I/O wire list status), `build/hw/` (regenerated: I/O wire list, netlist and parts, clock wire list text, power budget), `tests/timing_b2.py` (note), `games/doom8v3/` (`doom8v3.asm`, `engine.inc`, `engine5.inc`, `dev_v3.py`, `run_doom8v3.py`, `REPORT.md`, `WORKLOG.md`), `hardware/clock.py` (offer taken up), DL-007 annotation, open items, registry, README, `hardware/README.md`, `isaac_newtoast_isa_rev3_decisions.md` (doom8v3 note), hand-over.

---

## DL-033 — 2026-12-07 — Supply crowbar on the distribution board (exhibition 1): KIA431A + 2N3906 + TYN610 at T0 (change to DL-023)

**Status: PROPOSED** (owner review needed). Designed and checked in the power model (`hardware/check_power.py`); not built, not bench-tested; parts not on the owner's order sheet. **Revised 2026-12-08** (R3, R4 and the short-circuit current; see "Revision 2026-12-08" at the end of this entry).

**Components:** power distribution board (alias TBD; DL-023): a crowbar across the VCC and GND bars at T0; power supply (LRS-50-5, alias TBD) as the source it protects against; every board of exhibition 1 as the protected load. **Not affected:** board netlists, connectors, set point, branches, AC side.

### Context
DL-023 owner review 2026-12-07, item 7: the LRS-50-5 OVP shuts down at 5.9-7.3 V (`tests/datasheets/lrs-50.pdf`, LRS-50-5 column), so a regulation fault can take the supply past the chips' 7 V absolute maximum (SN74HC574, CS18LV02565; `hardware/power.py` `V_ABS_MAX`) before the OVP acts. The owner did not accept that as a residual risk and asked for a crowbar or an equivalent overvoltage clamp, as a DL-023 change with parts, datasheets and a top-up line. Limits from DL-023: set point 5.25 V, +-2 % and 80 mVp-p ripple, so **5.395 V** is the highest normal chip supply; chips operate to **5.5 V** (CS18LV02565, SST39SF010A); the ADJ trimmer reaches 5.5 V (**5.65 V** with +-2 % and ripple / 2). Load bound 4.30 A. Parts from DeviceMart only (`docs/ORDER.md`).

### Options

| | Circuit | Trip window (worst case) | Verdict |
|---|---|---|---|
| **A** | **Shunt reference KIA431A senses the bars through a 1.5k / 1k divider; when it conducts it turns on a 2N3906, which drives a TYN610 SCR gate; the SCR shorts the bars** | **5.73-6.79 V** (datasheet Vref, temperature and VKA terms, 5 % resistors, Iref) | **Recommended** |
| B | As A with a TI TL431ACD (SOIC-8, DeviceMart 1057919, 700 KRW, sold singly) instead of the KIA431A | to be recomputed from its datasheet (not saved) | Cheaper; SMD on a 2.54 mm protoboard (dead-bug wiring) |
| C | Zener diode from the bars into the SCR gate (no reference IC) | not bounded: a zener datasheet specifies VZ only at its test current, the SCR only a maximum VGT | Rejected |
| D | TVS or power zener across the bars, no SCR | clamp voltage at the OLP current needs a datasheet; must dissipate up to 15 A (ASSUMED) x its clamp voltage (about 100 W) for as long as the fault lasts | Rejected |
| E | Fuse in the trunk, blown by the crowbar | as A | Rejected: the LRS-50-5 OLP already limits the current (the owner accepted it as the only short limit, DL-023 item 4); a fuse adds trunk resistance (lowest chip 4.669 V) and its I2t is unknown (no fuse datasheet) |

The trip cannot sit between 5.395 V and 5.5 V: that 105 mV window is smaller than the reference tolerance alone (+-1 % of the 2.495 V reference, x2.5 = +-62 mV) plus resistor and temperature terms. A trip above 5.65 V also keeps the ADJ trimmer from firing it. Between 5.5 V and the trip the chips run outside their operating range but below their absolute maximum.

### Proposed (option A)

| Item | Decision |
|---|---|
| Place | Distribution board, next to T0, across the VCC and GND bars; SCR anode and cathode soldered straight to the bars (short loop to the two 100 uF at T0). Senses T0, so every chip (downstream of T0) is at or below the sensed voltage |
| Circuit | R1 1.5k VCC bar -> U1 REF; R2 1k REF -> GND bar. U1 KIA431A: anode GND bar, cathode -> R4 500 ohm (two 1k in parallel) -> Q1 base. Q1 2N3906: emitter VCC bar, R3 500 ohm (two 1k in parallel) base-emitter, collector -> R5 270 + R6 270 in parallel -> SCR gate. SCR1 TYN610: anode VCC bar, cathode GND bar, R7 1k gate-cathode. No capacitor on REF or the gate (a 10 nF REF filter adds 6 us of delay and raises the fault peak; see Rationale) |
| Trip | **5.73-6.79 V** at T0, nominal 6.24 V. Lowest: Vref 2.470 V - 30 mV (temperature) - 2.7 mV/V x 3.1 V (VKA), R1 -5 %, R2 +5 %; highest: 2.520 V + 30 mV, R1 +5 %, R2 -5 %, + 6.5 uA x R1 (KIA431A datasheet, `tests/datasheets/kia431a.txt`) |
| At trip | The SCR shorts the bars to about 1-1.5 V (Vto 0.9 V + 0.035 ohm x I, TYN610 Fig. 8); the machine browns out; the LRS-50-5 sees a short and **hiccups** (OLP, recovers automatically). In each hiccup pause the SCR current falls below IH (30 mA max) and the SCR turns off; if the fault persists it fires again at the next restart; if the fault has cleared, the supply comes back as after a power-on. **Rule: machine dark and the supply ticking -> switch off at the inlet** |
| Parts | SCR1 TYN610 (STMicroelectronics, TO-220AB, DeviceMart 14103, 600 KRW); U1 KIA431A (KEC, TO-92, 1057930, 300 KRW, sold in tens); Q1 2N3906 (JCET, TO-92, 1610, 40 KRW, sold in tens); R1 1.5k, R2, R3a/b, R4a/b, R7: six 1k, R5/R6 270 ohm from the 12-01 order (1k: 10 left after the netlists, 4 after the crowbar; 1.5k: 15 left, 270R: 30, none used) |
| Datasheets | Saved: `tests/datasheets/tyn610.pdf` / `.txt` (ST TYN210-TYN1010, Ed 1A, the file DeviceMart links), `kia431a.pdf` / `.txt` (KEC KIA431/F/A/AF rev 4, a scan: figures transcribed in the `.txt`; DeviceMart links it from the KIA431AF page, the KIA431A page links none), `2n3906.pdf` / `.txt` (Fairchild 2N3906, the file DeviceMart links; the JCET part's own datasheet is not saved: its pin order is UNVERIFIED, find E/B/C with a meter) |
| Top-up | 3 lines added to `docs/order-2026-12-06-topup.csv` as kind `proposed`: TYN610 x1, KIA431A x10, 2N3906 x10: **4,000 KRW excl. VAT, 4,400 KRW incl.** Not on the owner's order sheet until this entry is accepted |
| Source of truth | `hardware/power.py` (`CROWBAR`, `SCR`, `REF431`, `PNP`, trip / gate / transient / surge / hiccup functions); `hardware/check_power.py` section "supply crowbar" replaces the "no crowbar" note; `build/hw/power_wirelist.md` section "Supply crowbar at T0" (wiring, pins, bench test) |

### Rationale
- **Verified** (`python3 hardware/check_power.py`, 2026-12-07, macOS): 0 problems, 11 crowbar checks and 4 injected crowbar faults (R2 3.3k left in, R1 / R2 swapped, R1 3.3k, one 1k instead of the 270 pair) all caught. Re-run after the 2026-12-08 revision (Linux): 0 problems, 14 crowbar checks, 5 injected crowbar faults caught (new: R3 a single 1k). Trip 5.732-6.788 V: above 5.395 V and 5.650 V, below 7.0 V.
- **Fault transient** (model in `power.py`): the LRS-50-5 regulation fails and it pushes its OLP limit (150 % of 10 A = 15 A, taken as a current source: **ASSUMED**, the datasheet gives 110-150 % of rated output *power*; revision 2026-12-08) into T0 from 5.395 V with no load; 2 x 100 uF at T0 and 100 uF per breadboard (all 20 % low), lumped behind each branch's loop resistance (0.099 ohm), ESR and the LRS's own output capacitors taken as 0; the SCR conducts 10 us (ASSUMED bound; typical: KIA431 about 1 us, 2N3906 70 ns max, TYN610 tgt 2 us) after T0 reaches the highest trip. Result: fires after 363 us; **peak at T0 6.821 V** (bounds every chip), at the breadboard capacitors 6.639 V. With a 10 nF REF filter the T0 peak was 6.84 V with the full machine but 7.79 V (bring-up, one breadboard): no filter.
- **Bring-up** with a single breadboard on the supply: the same fault gives 7.42 V at T0 and 6.93 V at that breadboard's capacitor (less capacitance to slow the rise): a note, not a pass. The full machine passes.
- **Gate drive** at the lowest trip, worst case (Q1 VCE <= 1 V from its hFE >= 60 at 50 mA / VCE 1 V, VGT 1.5 V max, resistors at tolerance): 21.2 mA into the gate >= IGT 15 mA x 1.2 (10 C, Fig. 5) = 18.0 mA. U1 then sinks 2.38 mA (>= Imin 1.0 mA) with 3.53 V on its cathode (above Vref) (revision 2026-12-08; with R3 = R4 = 1k it was 1.38 mA, 3.33 V). Q1 collector at most 55 mA at 7 V (rating 200 mA).
- **Below the trip:** U1 off-state current <= 1 uA x R3 = 0.5 mV on Q1's base (1.1 mV with R3 = 1k); Q1 leakage <= 50 nA x R7 = 52 uV at the gate (VGD 0.2 V min). Divider current 2.4 mA at 5.65 V (not added to the 4.30 A bound).
- **Surge:** at firing the T0 capacitors and every branch's capacitors (39 mC in all) discharge through the SCR, and the LRS-50-5 adds 15 A (ASSUMED): I2t <= 16.5 A2s (paths added as norms) against 50 A2s (10 ms rating); hiccup peak 15 A <= ITSM 100 A. Sensitivity (revision 2026-12-08): if the LRS-50-5 holds its OLP power (150 % of 50 W = 75 W) into the SCR's Vto + Rt I, the current is 35.2 A: I2t 37.0 A2s <= 50 A2s, 35.2 A <= ITSM 100 A. The discharge lasts microseconds; the datasheet rates nothing below 1 ms, nor turn-on dI/dt (50 A/us) at our weaker gate drive (21-55 mA vs its 100 mA test): **UNVERIFIED**, bench item.
- **Hiccup heat:** 15 A (ASSUMED) x (0.9 V + 0.035 ohm x 15 A) = 21.4 W while the LRS-50-5 delivers; without a heatsink the TYN610 may average 1.42 W at 40 C (Rth(j-a) 60 C/W, Tj 125 C): a hiccup duty up to 6.6 % (sensitivity, 35.2 A: 75 W, duty up to 1.9 %). The LRS-50-5 datasheet gives no hiccup duty: bench item; add a TO-220 heatsink if the case runs hot.
- **AC fuse:** while the SCR holds, the LRS-50-5 delivers at most 21 W (below its 50 W rating), so its input current stays below the rated-load value and the 2 A fuse does not open. The crowbar relies on the OLP, not on the fuse. A fault on the mains side of the LRS-50-5 is outside its reach (the fuse's job).
- **Nuisance trips:** the ripple at T0 must stay below 0.75 Vp-p (2 x (5.732 - 5.355)); the LRS-50-5 runs in burst mode below 50 % load (datasheet note 7): measured with the DL-023 ripple bench item.
- **Why the 2N3906:** with U1's anode on the SCR gate instead (the two-part circuit), the trip adds the SCR's gate voltage, which the datasheet bounds only from above (1.5 V max): the window could not be guaranteed.
- **Why 5 % resistors:** the stock 1.5k and 1k give a window that meets both bounds; 1 % resistors would narrow it but are a new order line.

### Rejected alternatives
- Options B-E above. B stays open as a budget choice: with the TL431ACD the three lines cost 1,700 KRW excl. VAT (1,870 incl.) instead of 4,400; its datasheet would have to be saved and the trip recomputed.
- **KIA431B** (TO-92, DeviceMart 32093, 400 KRW, sold singly): the file DeviceMart links is only a marking specification; no electrical figures.
- **10 nF filter on REF:** slower trip (above).

### Cost and budget
The combined order (DL-027, DL-031) is 497,156 KRW incl. VAT at the recorded prices, 2,844 KRW under the 500,000 KRW budget before the 3 spare flash chips. Option A adds 4,400 KRW incl. VAT: **501,556 KRW, 1,556 KRW over budget** (before the spare flash, which already takes the order over); option B adds 1,870 KRW: 499,026 KRW, 974 KRW under (before the spare flash). The owner pays any excess (DL-008). Prices read on DeviceMart 2026-12-07; stock not shown.

### Consequences / follow-ups
- **Owner decisions:** (1) review this entry; (2) option A or B (B: SMD reference, cheaper); (3) the 3 top-up lines on the order sheet.
- **Bench items** (before the machine is first powered, distribution board alone on the LRS-50-5): fit R2 = 3.3k (trip about 3.6 V): the SCR fires at power-on and the LRS-50-5 ticks; **measure the SCR current during that firing** (peak and hiccup duty: the 15 A is ASSUMED, up to about 35 A in the power-limited reading; revision 2026-12-08); SCR case temperature after 5 minutes (hiccup heat); refit R2 = 1k: the bars show the set point (the SCR still blocks). Repeat the firing 10 times. Identify Q1's pins with a meter before soldering. Ripple at T0 with the ripple measurement of DL-023.
- Answers DL-023 owner review item 7.
- Updated: `hardware/power.py`, `hardware/check_power.py`, `hardware/report.py`, `build/hw/` (regenerated: power wire list, power budget, parts summary), `docs/order-2026-12-06-topup.csv` (3 PROPOSED lines), `docs/ORDER.md`, `tests/datasheets/` (tyn610, kia431a, 2n3906), `hardware/README.md`, DL-023 (pointer), registry, README, hand-over.

### Revision 2026-12-08 (still PROPOSED; from a review of the crowbar)
1. **Q1 turned on below U1's specified current.** Q1 starts to conduct when U1's cathode current through R3 reaches VBE: with R3 = 1k (+5 %), 0.65 V / 1.05 kohm = **0.62 mA**, below the KIA431A Imin of 1.0 mA max (`tests/datasheets/kia431a.txt`; 0.65 V = 2N3906 VBE(sat) min, `2n3906.txt`), where its Vref is not specified. **R3 and R4 are now two 1k in parallel each (500 ohm):** turn-on at 0.65 V / 525 ohm = **1.24 mA >= 1.0 mA**. Recomputed at the lowest trip 5.732 V (worst case, resistors at tolerance): gate 21.2 mA >= 18.0 mA (TYN610 IGT 15 mA x 1.2 at 10 C, `tyn610.txt`; unchanged: R3 / R4 do not enter it while Q1 saturates); Q1 base 0.38 mA; U1 2.38 mA (0.95 V / 475 ohm + base), cathode 3.53 V >= Vref max 2.52 V; Q1 collector <= 55 mA at 7 V (200 mA rating). Dissipation bounds at 7 V while U1 and Q1 are fully on (until the SCR shorts the bars): U1 <= 7^2 / (4 x 475) = 26 mW (PD 700 mW), U1 current <= 14.7 mA (100 mA), R4 pair <= 103 mW (52 mW per 1k), Q1 <= 7^2 / (4 x 128) = 96 mW (2N3906 PD 625 mW at 25 C, derated 5 mW/C: 550 mW at 40 C), R5 / R6 <= 191 mW each (1/4 W, order line). **Trip window unchanged: 5.73-6.79 V** (R3, R4 are not in it). The VBE at which a 2N3906 starts to conduct at microamps is lower than 0.65 V and not bounded by the datasheet (typical curve only); at 0.525 V the turn-on current would still be 1.0 mA. New check in `check_power.py` (turn-on current >= Imin) and a new injected fault (R3 a single 1k: caught).
2. **Short-circuit current ASSUMED.** `tests/datasheets/lrs-50.txt` gives OVER LOAD as 110-150 % of rated output **power**, hiccup mode; the 15 A (150 % of the rated current) is a reading, now marked ASSUMED in `hardware/power.py` (`I_OLP_ASSUMED`), `check_power.py` and above. Sensitivity row: 75 W held into the SCR's on-state voltage (Vto 0.9 V + Rt 0.035 ohm x I, maximum values) gives 35.2 A: I2t 37.0 A2s <= 50 A2s and 35.2 A <= ITSM 100 A pass; hiccup heat 75 W limits the duty to 1.9 % without a heatsink (6.6 % at 15 A); at 75 W out the input current is about 1.5 x its rated-load value (about 0.88 A typ at 220 VAC), still below the 2 A fuse. The fault transient keeps 15 A (in the rise from 5.4 V to the trip a 75 W limit gives at most about 14 A, so 15 A is not optimistic there). New bench item: measure the SCR current during the R2 = 3.3k firing.
3. **Parts:** six 1k instead of four (1k: 10 left after the netlists, 4 after the crowbar); no new part, no change to the three PROPOSED top-up lines (TYN610, KIA431A, 2N3906) or the cost.
- Updated: `hardware/power.py` (`CROWBAR` R3 / R4, `crowbar_turn_on_ik`, `i_olp_power`, `I_OLP_ASSUMED`), `hardware/check_power.py`, `hardware/report.py`, `build/hw/power_wirelist.md`, `parts_summary.md`, `hardware/README.md`.

---

## DL-034 — 2026-12-08 — ROM programmer: serial resync after a bad line, confirmed erase (change to DL-025)

**Status: PROPOSED** (owner review needed). Firmware and PC program changed and tested against the host model of the circuit and the flash; the new firmware is not yet built for the Nano, not tried on a chip.

**Components:** ROM programmer (function name, no alias; DL-025): firmware `tools/romprog/romprog.ino`, PC program `tools/romprog/romprog.py`, their serial protocol (an interface contract), `tools/romprog/README.md`, the test `tests/romprog/test_romprog.py` (its host model `tests/romprog/sim/` compiles `romprog.ino` itself, so it needed no change). **Not affected:** wiring, flash command sequences and timeouts, image files, burn plan, `write` / `verify --image N` (DL-028).

### Context
A review of the DL-025 firmware found that it never resynchronises after a bad line. If the newline of a `W` command is lost or corrupted on the wire, the line overflows its 40-byte buffer, the firmware answers `ERR line` and then parses the following image bytes as command lines. Reproduced in the host model: a 256-byte block holding `\nC\n` erased the whole chip (a byte programmed to 12 read FF afterwards; replies `ERR line`, `ERR command`, `OK`, then six more `ERR line`). `C` needed no argument, so any image containing the two bytes `\nC\n` (or `\nS <hex>\n`) could erase. Separately, the range check `a + n > FLASH_SIZE` wraps in 32-bit arithmetic (`R FFFFFFFF 2` passed with a + n = 1), and a number of more than 8 hex digits silently lost its high digits.

### Decision

| Item | Decision |
|---|---|
| Resync | On `ERR line`, `ERR command`, `ERR args`, `ERR confirm`, `ERR checksum` and `ERR data timeout` the firmware discards input until the line has been quiet for 50 ms (`QUIET_MS`), then replies. The PC program sends a command and its block in one write and waits for the reply, so the rest of a broken transfer is always discarded. Errors that leave the input in step (`ERR erase timeout`, `ERR timeout <addr>`, `ERR verify ...`) reply at once |
| Confirmed erase | New command `K` -> `OK <key>` (32-bit, xorshift seeded from `micros()`, new on every `K`). `C <key>` and `S <addr> <key>` erase only with the key of a `K` on the line just before; any other line clears it; otherwise `ERR confirm` (missing key: `ERR args`). A block of image bytes cannot know the key, which the firmware sends to the PC only |
| Ranges | `inChip(a, n)`: `a < FLASH_SIZE && n <= FLASH_SIZE - a` (no wrap) for `R`, `W` and `S`; hex numbers 1-8 digits; nothing may follow the last argument of any command; `W` sum at most FFFF |
| Revision | Firmware ID `ROMPROG 2` (was 1) on both sides: `romprog.py` refuses a board with the old firmware, and the old `romprog.py` refuses the new firmware. `romprog.py` sends `K` before each erase and asks `V` a second time if the first answer is an `ERR` (a board that did not reset may have held a partial line) |

### Rejected alternatives
- **A fixed confirmation word (for example `C ERASE`):** a ROM image with text in it can hold the word; with the resync it would only matter if a misaligned block got past the checks, but the per-command key costs one extra line and does not depend on the image content.
- **Resync on a sync byte or framing (length + CRC on every command):** a larger protocol change for the same effect; the quiet gap needs no new state on the PC side because the PC already waits for each reply.
- **Discard only on `ERR line`:** a short broken line (newline lost after `W 200 1`) gives `ERR args` with the block still coming; every error that can leave the input out of step must discard.

### Consequences / follow-ups
- **Owner decisions:** review DL-034 (a change to the accepted DL-025).
- **Bench:** build the new firmware for `arduino:avr:nano` and record flash / RAM use (the README keeps the DL-025 figures, 3,830 / 620 bytes, marked as protocol 1); on the Nano, check that a normal `burn` never hits a 50 ms gap inside a block (it would show as `ERR line` / `ERR data timeout`, not as damage). The 50 ms margin over CH340 USB packet gaps is assumed, not measured.
- A Nano flashed with the DL-025 firmware must be re-flashed before `romprog.py` talks to it (ID check).
- Updated: `tools/romprog/romprog.ino`, `tools/romprog/romprog.py`, `tools/romprog/README.md` (protocol section), `tests/romprog/test_romprog.py`, registry, hand-over, README.

### Verified
- `python3 tests/romprog/test_romprog.py` (2026-12-08, Linux, g++): 43 checks pass (26 before), `FAILURES: 0`. New checks: a `W` line without its newline whose block holds `C`, `S 0`, `S 1000`, `V` lines gives exactly one `ERR line` and leaves 8 KB of the chip unchanged; a `W` line cut short (`W 200 1` + block) gives one `ERR args`, chip unchanged; the next `V` answers; erase refused without a key, with a stale key, a wrong key, a key not from the line before, without `K`; a new key on every `K`; refused: `S 20000`, `R FFFFFFFF 2`, `R 100000000 1`, `R 1FFFF 2`, `R 0 1 0`, `W FFFFFFFF 2` (its block discarded); `K` then `S` erases; no model violation.
- The same new checks run against the DL-025 firmware fail (the broken `W` line erased the chip, `C` without a key erased it).
- The review's reproduction now prints `before: 12`, `replies: b'ERR line\n'`, `after: 12` (before the fix: `after: ff`).

---

## DL-035 — 2026-12-08 — I/O board: nRXSET pull-down and a maximum nTXACK width (change to DL-020, PROPOSED)

**Status: PROPOSED** (owner review needed). A change to the accepted DL-020 netlist (one resistor) and to its ESP32 firmware rules (contract); checked in the netlist tools, not built.

**Components:** I/O board (function name; DL-020 netlist: one 3.3k added on `nRXSET_3V`), I/O coprocessor (alias TBD: the ESP32 firmware rule for `nTXACK`; no firmware exists in the repo yet). **Not affected:** CPU board, clock module, video card, connectors (DL-021: `nRXSET` and `nTXACK` stay on the I/O board's ESP32 header), ISA, microcode, system ROM and programs (they already poll STATUS b7 BUSY before each write to ports 0-6, DL-013), timing rows.

### Context
A review of the I/O board found two problems in the accepted DL-020 netlist; both were re-checked here before this entry.
- **A. `nTXACK` clears TXBUSY by level.** `nTXACK` (through the flag 74HCT245 and the 74HC08 with `nRST_IO`) drives the TXBUSY 74HC74 /CLR (`hardware/ioboard.py`). While it is low, a CPU write to ports 0-6 cannot set TXBUSY: the byte is in the TX latch but the ESP32 never sees TXBUSY and the next write overwrites it. DL-020 gives only a minimum width (>= 25 ns). Reproduced with `check_io.py`'s program (it has an `LDI` between the poll and the store) and the ESP32 stand-in holding `nTXACK` low: 1-12 steps keep all four bytes, 13 steps or more lose DARG and DDATA (log `[(4, 0x42), (2, 0x99)]`).
- **B. `nRXSET_3V` pull-up to 5 V.** The ESP32's `nRXSET` output has a 3.3k pull-up to VCC: whenever the ESP32 pin is not driving (reset, boot, input mode) it is pulled towards VCC (up to 5.5 V) through 3.3k, above the ESP32's 3.3 V supply. Every other 5 V -> ESP32 path uses a divider (1k / 1.5k). The ESP32-S3 pin ratings are not in the repo (UNVERIFIED).

### Options

| | Change | Verdict |
|---|---|---|
| A1 | **Contract only: a maximum `nTXACK` low width, pulsed with interrupts masked** | **Proposed**: no hardware change |
| A2 | Edge-triggered clear (a second flip-flop or a pulse former on /CLR) | Rejected: a change to an accepted netlist and one more package; the I/O board has no spare 74HC74 half (both SOUND halves used since DL-032) |
| A3 | ESP32 re-checks for a missed write | Rejected: a write lost while /CLR is low leaves no trace (TXBUSY stays 0) |
| B1 | **3.3k from `nRXSET_3V` to GND as well (divider, idle VCC / 2)** | **Proposed**: one 3.3k from stock |
| B2 | Pull-up to a 3.3 V rail | Rejected: there is no 3.3 V rail on the I/O board (only the ESP32 board's regulator) |
| B3 | Pull-down only (idle low = active) | Rejected: with the ESP32 absent `nRXSET` would hold RXRDY set and DDATA would read stale bytes |

### Proposed

| Item | Decision |
|---|---|
| A: firmware rule (contract) | ESP32 `nTXACK`: low pulse **25 ns to 500 ns** at the ESP32 pin, sent with interrupts masked (no interrupt or task switch may stretch it). Replaces DL-020's ">= 25 ns" for exhibition 1 (CLK <= 4 MHz); the other DL-020 rules are unchanged |
| A: derivation | Fastest legal sequence after BUSY is seen clear: `TSTV [IO:7]` (3 steps) - `BMI` not taken (2) - `ST [IO:k]` (4). Simulation (`check_io.py` section 4, every phase of the 5-step loop): the write strobe rises **5 steps = 1250 ns after the STATUS sampling edge** that first sees TXBUSY = 0. The `nTXACK` fall can be just before that edge (the clear path HCT245 -> HC08 -> 74HC74 /CLR -> Q -> 574 setup has no specified minimum delay, so take 0). The /CLR release lags the `nTXACK` rise by at most 28 ns (SN74HCT245 tpd A->B, 4.5 V, -40..85 C) + 25 ns (SN74HC08 tpd) = 53 ns, and the 74HC74 needs /CLR inactive 6 ns before CLK (SN74HC74 tsu "PRE or CLR inactive", 4.5 V, -40..85 C). **Bound: width <= 1250 - 53 - 6 = 1191 ns.** The 500 ns maximum leaves 691 ns (x2.4). The minimum stays 25 ns (SN74HC74 tw PRE / CLR low, 4.5 V, -40..85 C). The bound scales with the step (5 steps - 59 ns): recompute for any faster machine or version |
| B: circuit | `nRXSET_3V`: 3.3k to VCC (as before) **and 3.3k to GND** (`hardware/ioboard.py`, marked PROPOSED in the netlist comment) |
| B: levels | ESP32 absent, 5 % resistors: idle **2.14 V** (VCC 4.5 V) to **2.89 V** (VCC 5.5 V) >= VIH 2.0 V (SN74HCT245, VCC 4.5-5.5 V, `tests/datasheets/sn74hct245.txt`) and <= 3.3 V; margin 0.14 V at 4.5 V (0.22 V at the lowest chip supply of the power model, 4.669 V). ESP32 driving low sinks <= 5.5 V / 3.135k = **1.75 mA** (as before); driving 3.3 V high it sources <= 3.3 / 3.135k - 2.2 / 3.465k = **0.42 mA** and no current flows into the pin (before: up to 2.2 V / 3.135k = 0.70 mA into it). ESP32-S3 pin ratings, VOL at 1.75 mA and the clamp current of an unpowered ESP32 (<= 2.89 V through 1.57k, 1.8 mA) are UNVERIFIED |
| B: side effects | Idle `nRXSET` sits between the TTL levels while the ESP32 is absent: up to 2.9 mA extra HCT245 supply current (SN74HCT245 dICC, 5.5 V); divider 0.8 mA. Power model: I/O board 0.411 -> 0.412 A, total bound 4.296 -> 4.297 A (still 4.30 A), lowest chip supply 4.669 V unchanged |
| Parts | +1 x 3.3k (I/O board 13 -> 14; after every netlist 15 -> 14 left of 30 ordered, `build/hw/parts_summary.md`). No top-up change |

### Rejected alternatives
A2, A3, B2, B3 above.

### Verified (2026-12-08, Linux)
- `python3 hardware/check_io.py` (full run): PROBLEMS 0. New sections: (4) `nTXACK` width against the fastest loop at all 10 phases: 500 ns and 1125 ns (the largest half-step width under the 1191 ns bound) lose nothing; 3500 ns loses bytes in 10 of 10 phases (finding A shown); (5) ESP32 lines into the HCT245s: `nRXSET_3V` idle 2.14-2.89 V passes; with the pull-down removed the same check fails (4.50-5.50 V > 3.3 V); (6) ten injected wiring faults (TXBUSY clock, TXBUSY clear without RESET, TX data bits swapped, TX port bit, RXRDY /PRE, DDATA clock, STATUS /OE, SOUND strobe, TONE strobe, DL-032 tone /CLR tied high), all caught, three by the static check. The swapped-bits fault was first missed: the board-alone TX byte 0x3C has b0 = b1; it is now 0x5A. These faults replace the unrecorded "nine wiring faults" of DL-020 and DL-032's "/CLR tied high is caught", which were run by hand.
- Same session, checker gaps from the review: `hardware/connectors.py` exempts only the DL-021 spare strobes (nPW7, 9, 10, 13, 14, 15; nPR0, 3, 4) from the "has a load" rule; `check_connectors.py` now injects SOUND on `nPW12` and catches it (the old `nPW*` / `nPR*` exemption passed it). `hardware/netlist.py` `finalize()` reports a control pin (/OE, /CE, /WE, DIR, /CLR, /PRE, /LOAD, G, clocks, enables) of a used unit left to the default tie as a problem; the four board netlists and the combined designs of the checkers produce none.
- All six `hardware/check_*.py` (PROBLEMS / FAILURES 0), `hardware/report.py`, `tests/timing_b2.py` (PASS) and `tests/doccheck.py` (PASS) re-run on this change.

### Consequences / follow-ups
- **Owner decisions:** (1) the `nTXACK` maximum (500 ns) and the masked-interrupt rule as part of the DL-020 contract; (2) the 3.3k pull-down on `nRXSET_3V`.
- **Bench items:** `nTXACK` pulse width at the ESP32 pin with the logic analyzer (firmware); `nRXSET` idle level with the ESP32 unplugged (expect about VCC / 2); ESP32-S3 pin ratings from its datasheet (not saved).
- **Bench / open item (data bus load, from the same review):** the heavy data-bus rows of `tests/timing_b2.py` assume 150 pF. Summed from the four-board netlist (new report-only block in `timing_b2.py`, verdicts unchanged): DB0-7 carry **49 IC pins each: 23 HC / HCT inputs x 10 pF (Ci max, SN74HC / SN74HCT datasheets) + 2 memory I/O pins (SST39SF010A CI/O 12 pF, CS18LV02565 CDQ 8 pF, 25 C) = 250 pF**, plus 24 transceiver / 3-state output pins with no datasheet figure (UNVERIFIED) and the wiring. The 150 pF rows (margins +1 to +12 ns) therefore do not bound the real bus: the 4 MHz clock sweep with all boards attached (DL-021 bench item) decides; a 245 or 574 table at a higher load is not in the saved datasheets.
- Updated: `hardware/ioboard.py`, `hardware/check_io.py`, `hardware/netlist.py`, `hardware/connectors.py`, `hardware/check_connectors.py`, `tests/timing_b2.py` (report only), `build/hw/` (regenerated: io netlist, wire list, parts, parts summary, power budget), `hardware/README.md`, registry (I/O board row).

---

## DL-036 — 2026-12-08 — Emulator and microcode model: a store to the program ROM is dropped, as on the CPU board

**Status: PROPOSED** (owner review needed). A fix to the software models so that they match the frozen memory map (DL-007) and the accepted CPU board netlist (DL-018). **No ISA, encoding, microcode ROM image or hardware change**; Isaac Newtoast stays rev 4.

**Components:** Isaac Newtoast tools: emulator `isaac_newtoast.py` (`CPU.wr`, new debug aid `CPU.rom_write`), microcode model `microcode.py` (`MicroCPU.mwrite`, inherited by `PipeCPU`); the checks that read the debug aids (`tests/game_sim.py`, `tests/ntf_check.py`, `games/doom8/run_doom8.py`, `games/doom8v3/run_doom8v3.py`, `tests/diag/run_diag.py`, `tests/rom/test_system_rom.py`); `tests/test_cpu.py`; the ISA example file `tests/examples_1isa.asm` and its listing; `ASSEMBLER.md`. **Not affected:** CPU board netlist and `hardware/check_cpu.py` (its `HWPipe` already dropped these stores), microcode ROM images (`python3 microcode.py` rewrites them byte-identical), system ROM, NTF output, games' code.

### Context
The memory map (DL-007) puts the program ROM at 0x0000-0x7FFF. On the CPU board (DL-018, `hardware/cpu.py`) the SST39SF010A /WE is tied to VCC and RAM /WE = write pulse AND A15 AND NOT PORT, so a store with A15 = 0 writes nothing. The emulator (`CPU.wr`) and the microcode model (`MicroCPU.mwrite`) wrote such a store into their memory array, so a program that keeps a variable in ROM, or runs its stack below 0x8000, worked in every software check and would fail on the board. Only `hardware/check_cpu.py` modelled the board (subclass `HWPipe`); `games/doom8v3/run_doom8v3.py` compared the ROM area after the run, no other check looked. Found by an emulator / microcode / netlist review on 2026-12-08: with the fix the ISA example `addscore` (`tests/examples_1isa.asm`, requirements document 6.3) keeps SCORE in the ROM data block at 0x0702 and leaves it at 246 instead of 256 (`tests/simulate.py` fails). Two unit tests also stored into ROM (`test_store_indirect_via_X` to 0x0200; `test_uninit_sp_detected` set SP = X = 0).

### Decision

| Item | Decision |
|---|---|
| Emulator | `CPU.wr` drops a memory store to 0x0000-0x7FFF (`ROM_TOP`); `[IO:k]` stores never reach it. The first one is recorded in `CPU.rom_write` = (pc of the instruction, address); execution continues as on the board (a later read returns the ROM byte) |
| Microcode model | `MicroCPU.mwrite` drops the same stores, so the emulator / microcode lockstep (`microcode.py`, `tools/bughunt_mc.py`, which uses random pointers and SP at 0x0000 / 0x7FFF) compares board behaviour |
| Checks | The software checks that already fail on `illegal` / `odd_fetch` / `port_range_ptr` now also fail on `rom_write`; `run_doom8v3.py` keeps its ROM comparison and adds `rom_write` (the comparison alone can no longer fail) |
| Example | `tests/examples_1isa.asm` 6.3: SCORE moves to RAM 0x8100 (initial value loaded with the program, like `vwait` at 0x8000); the change is marked in the file header |
| ISA text | Unchanged. PROPOSED for the owner: one sentence in freeze note 7, "a store to 0x0000-0x7FFF has no effect", which states what DL-007 and DL-018 already imply (a wording clarification, no new revision) |

### Rejected alternatives
- **Keep the emulator writable and only report the store:** software would still read back a value the board cannot hold, so the checks after the first such store would no longer show board behaviour.
- **Model it only in a hardware-flavoured subclass (as `HWPipe`):** every software check (games, NTF, system ROM, diag) uses the base classes; they are the ones that must match the board.

### Verified (2026-12-08, Linux)
- `python3 tests/test_cpu.py`: 85 unit tests pass (new `test_store_to_rom_is_dropped`: `ST [X]`, `ST r,[X]` to 0x0200 leave the ROM byte, `rom_write` = (0x0006, 0x0200), the microcode model matches in lockstep).
- `python3 microcode.py`: PROBLEMS 0, ROM images unchanged (`git status build/` clean). `python3 tools/bughunt_mc.py 3000 777`: 0 problems.
- `tools/loop.sh`: all 25 stages pass, failing_stages=0 (`game_sim`, `ntf`, `doom8`, `doom8v3`, diag and system ROM stages with `rom_write` empty).

### Consequences / follow-ups
- **Owner decisions:** review DL-036; the freeze-note sentence above.
- Programs: none of the games, NTF programs, system ROM or diagnostic programs stores into ROM (the checks above pass with `rom_write` empty).

---

## DL-037 — 2026-12-08 — Snake and a falling-block puzzle in the system ROM (exhibition 1)

**Status: PROPOSED** (owner review needed). The owner asked for more games on 2026-12-08 and chose, from the DL-005 target list, Snake and the falling-block puzzle ("tetris"), kept in system ROM image 3. The puzzle is an original falling-block game: no name, artwork or music of any existing game; its working title **"FALLING BLOCKS"** and the folder names are PROPOSED (names are the owner's). **No ISA, microcode, board, connector or port-contract change.**

**Amended 2026-12-08 (bug hunt after the merge, PR #47):** three faults fixed in place (nothing is burned and DL-037 is still PROPOSED). (1) `g_rand` clocked its LFSR once per byte, so each byte kept 7 bits of the one before: in the puzzle every piece had only two possible successors (after piece 6 always piece 3), in Snake a ball's column followed from its row (123 of the 988 cells could get a ball). `g_rand` now clocks 8 times per byte (counter `G_RCNT`, fast page 0x2B). (2) Falling blocks: with left held, pressing right moved the piece left (the move read G_JOY, where left wins); the button pressed last now moves and repeats (`BK_MDIR`, fast page 0x7C). (3) `rom/build.py`: an assembler error in an included file was reported as a line of the expanded source ("line 1714" for `snake.inc` line 233); it now names the file and line. New checks in `tests/rom/test_games.py` for all three; each fails on the source before the fix. Not changed (owner decisions, see Consequences): the snake dies on the cell its tail leaves in the same move, and only one turn is kept per move.

**Components:** system ROM (DL-026: new game table and banner line, `rom/build.py`), new game sources `games/lib/gamelib.inc`, `games/snake/snake.inc`, `games/blocks/blocks.inc`, new check `tests/rom/test_games.py` (loop stage `rom_games`), `tests/rom/test_system_rom.py` (banner), `tools/loop.sh`. **Not affected:** program ROM layout and jumpers (DL-028: image 3 is still the system ROM, it only grows), ROM programmer and burn plan (DL-025 / DL-034), `games/doom8v3` (image 2), NTF, stdlib.

### Context
DL-005 lists Snake (first), a falling-block puzzle and Breakout or invaders as the exhibition-1 games; only `games/doom8v3` was written for the hardware contract (DL-029), and "whether any other DL-005 game is added" was an open item. All four program ROM images are in use in the exhibition layout (DL-028: 0 `cpu_selftest`, 1 `memtest`, 2 `doom8v3`, 3 system ROM), but the system ROM used only 0x0000-0x0EFF of its 32 KB. The owner chose that free space (over loading the games into RAM through the monitor at each start, or replacing an image).

### Decided (PROPOSED)

| Item | Decision |
|---|---|
| Where | System ROM image 3, from 0x1000 (after the font). Game table: **0x1000 snake, 0x1008 falling blocks** (`JMPF`), started with the monitor's `G 1000` / `G 1008`; a third banner line names them: `GAMES: G 1000 SNAKE  G 1008 BLOCKS`. Code and data 0x1000-0x1EAF (3,760 bytes). One burn (`burn program`) holds everything |
| Source | `games/lib/gamelib.inc` (shared: frame tick, panels, Esc, cells and text, decimal digits, LFSR, tone), `games/snake/snake.inc`, `games/blocks/blocks.inc`, included at the end of `rom/system.asm`; one assembly with the monitor, so the games call `vinit`, `fill2k` and `warm` directly |
| Leaving a game | Esc on the keyboard (row 7, column 3 of the PROPOSED key map, DL-026; read every frame through KROW / KCOL as `kscan` does): sound off, `vinit` (restores font, palette, registers, empty screen), `warm`. A game never returns with RET |
| Contract use | STATUS b2 VBLANK as the 60 Hz tick (DL-005); STATUS b7 BUSY waited for before every write to ports 0-3 (DL-013); ROWOFF = COLOFF = 0, font page 0, palette bank 0 as `vinit` sets them; JOY and JOY2 read together (either panel plays; active low, DL-007); TONE written before SOUND b1 = 1 (DL-032), tone switched off by a frame counter; no beeper |
| Screen | 40 x 30. Two glyphs written into font page 0 at game start (0x01 a block with a one-pixel shadow on its right and bottom edge, 0x02 a ball; the ROM font leaves 0x01-0x1F blank); every character is glyph 1 and a block is drawn by its attribute alone (background = colour, foreground black = shadow). Colours from palette bank 0 (DL-026). `vinit` restores the font when the game ends |
| Snake | Playfield 38 x 26 inside a wall; ring of at most 255 body cells (RAM 0x8200-0x83FF), cell grid 0x8400-0x8BFF; +3 cells and +10 points a ball; 6 frames a move at the start, one less every 4 balls down to 3; turning straight back is ignored |
| Falling blocks | Well 10 x 20 (board RAM 0x8C00-0x8D3F); 7 pieces of 4 cells, 4 rotations each in a 4 x 4 box (table `BK_PIECES`), turning against a wall tries one column left, then one right; left / right auto-repeat after 12 frames, then every 4 (the button pressed last moves and repeats); down = a row every second frame; full rows removed: 1 / 2 / 3 / 4 rows = 100 / 300 / 500 / 800 points times the level; level + 1 every 10 rows (1-9), 30 down to 4 frames a row; next piece shown |
| Attract mode (DL-005) | Both games start in it and come back to it 4 s after GAME OVER (fire skips the wait and starts a new game): the snake steers itself to the ball (`sn_ai`), the puzzle places each piece where it lands deepest (`bk_ai`, from the column heights); "PRESS FIRE TO PLAY" blinks; **silent**; fire on either panel starts a game and seeds the random generator with the frame counter (DL-005) |
| Scores | Six digits, best score kept while the game runs (reset when it is started from the monitor; not stored when the power goes off) |
| Memory | Fast page 0xFF20-0xFF89 (`[IO:0x20-0x89]`) and RAM 0x8200-0x8D3F; the monitor's 0xFFDC-0xFFEF, line buffer and stack page are not used (the stack continues below the monitor's) |
| Build | `rom/build.py` now expands INCLUDE files into the source before its page-padding loop: the assembler reports an included line under the INCLUDE's line number, so a NOP could not be placed inside an included file; assembler errors name the included file and its line. 98 padding NOPs in the whole image (53 before); the build takes about 5 s on Linux |

### Rationale
- **System ROM space:** no jumper move, no PC or ESP32 needed at the exhibition, nothing to load at each power-on; the games are in the image that boots with no jumpers.
- **One assembly with the monitor:** the games reuse `vinit` (font and palette before the display, DL-013) and `warm` instead of copies; addresses are checked by the assembler.
- **Blocks drawn by attribute only:** one VDATA write per changed cell (three port writes with the address), well inside the blanking-only write budget (DL-005, about 31,000 writes/s).
- **Both panels together:** a visitor can play from either one; DL-005 two-player games are not part of this.

### Verified (2026-12-08, Linux)
- `python3 tests/rom/test_games.py`: FAILURES 0. The ROM is booted on the emulator against the contract model of `games/doom8v3/dev_v3.py` (video card with blanking-only writes and VBLANK, SOUND / TONE rules, display-enable rule) plus both panels, KROW / KCOL and the ESP32 receive path; the games are started by sending `G 1000` / `G 1008` to the monitor. Snake: attract mode eats balls and is silent; a breadth-first-search bot eats 8 balls (+10 each, +3 cells each, 4 frames a move after 8), then runs into the wall: GAME OVER, best score shown, attract mode again after 4 s, Esc back to the monitor (prompt, font page 0 as at boot, SOUND 0). Falling blocks: attract mode places 12 pieces, silent; with left held, pressing right moves the piece right and it repeats right; a bot places 30 pieces, 11 rows removed in the run (score 1,100, level 2); holding only down fills the well: GAME OVER, attract mode again, Esc back to the monitor. Every frame the screen is compared with the game state in RAM (snake: wall, ring, head, ball, grid, score; blocks: well, board, falling piece, next piece, score / rows / level); at every lock (51) the board against a Python model (pieces from the ROM table, full rows removed) and score, rows and level against the rules; the piece table's rotations are quarter turns. 0 contract violations, no store to the ROM, no pointer access to 0xFF00-0xFF1F, no odd fetch. Frame budget at 4 MHz in play: snake at most 7,028 steps (10 % of a frame), blocks at most 43,236 steps (64 %, rows removed and the well redrawn); no frame late in play (a new game's video set-up takes about 4 frames; the blocks attract mode missed 1 frame in 600 in a separate run). Microcode lockstep (`microcode.lockstep`), 40,000 instructions from a snapshot taken in each game: OK. Two mutated sources are caught: no BUSY wait before VADDR_L (24 violations) and no floor check in `bk_fits` (screen differs). Random numbers, run on the emulator: 2048 calls of `bk_rand7` give every piece 262-308 times and each piece is followed by all 7; 4096 pairs of `g_rand` bytes give 1,771 of the 2,048 row / column values `sn_ball` draws (2,048 (1 - e^-2) = 1,771 expected for random pairs; at most 128 before the fix). A mistyped instruction in a copy of `snake.inc` is reported as that file, line 233. The wait loop of `g_frame` is skipped in whole passes to save time; a 60-frame run with and without skipping gives the same RAM, video memory and write count.
- `python3 tests/rom/test_system_rom.py` (banner line added): FAILURES 0; boot now 6,432 video writes, 496,546 steps (124.1 ms at 4 MHz; was 6,358 and 487,738). `python3 tests/rom/test_pack.py`: FAILURES 0.
- `tools/loop.sh`: all 26 stages pass (new stage `rom_games`), failing_stages=0. `tools/disasm.py` reads the game area without unknown encodings.

### Rejected alternatives
- **Load the games into RAM through the monitor (Intel HEX):** needs a PC or the ESP32 at every power-on; DL-005's ESP32 storage commands are still open (DL-002).
- **Replace an image (e.g. `memtest` after bring-up):** changes the exhibition layout the owner decided (DL-028).
- **Separate assembly per game:** the games would need their own copies of the video set-up or a fixed table of monitor addresses.

### Consequences / follow-ups
- **Owner decisions:** review DL-037; the game titles shown on the screen ("SNAKE", "FALLING BLOCKS") and folder names; the Esc key position (follows the PROPOSED key map); whether the game table (0x1000 / 0x1008) becomes a contract; whether Breakout or invaders is added (DL-005, still open); a game menu at boot instead of `G 1000` / `G 1008`; Snake rules: may the head move onto the cell the tail leaves in the same move (now a crash), and should a second turn pressed within one move be kept for the next move (now only the last press counts, so a quick "up, left" from heading right loses the up).
- **Bench items:** the games' playability at the exhibition (speed, colours on the real VGA monitor); joystick bounce (the games take a press per frame without debounce: a bouncing switch can give two presses, at most a double turn or move).
- `games/doom8v3` is unchanged in image 2; the character set is still the owner's (the two game glyphs are written at game start).

---

## DL-038 — 2026-12-08 — Monitor: backspace over a wrapped input line; assembler: 16-bit macro operands range-checked

**Status: PROPOSED** (owner review needed). Two faults found in a bug hunt after DL-037, fixed in the system ROM monitor (change to DL-026) and in the assembler. **No ISA, encoding, microcode, board, connector or port-contract change**; Isaac Newtoast stays rev 4; every existing program assembles to the same bytes.

**Components:** system ROM `rom/system.asm` (`getline`), `tests/rom/test_system_rom.py` (terminal model and a new check); assembler `isaac_newtoast.py` (macros `LDP`, `JMPF`, `BRAF`, `BEQF BNEF BCSF BCCF BMIF BPLF`, `BHSF` / `BLOF`), `tests/test_cpu.py` (new `test_asm_macro_address_range_and_even_target`), `ASSEMBLER.md`. **Not affected:** the monitor's commands and entry table, `putc` (its BS still stops at column 0 for programs), program ROM layout, games.

### Context
- **Monitor:** an input line longer than 39 characters wraps to the next row. `getline` sent BS to `putc`, whose BS stops at column 0, but still removed a character from the line buffer: at column 0 of the wrapped row every BS shortened the buffer and left the screen as it was. Reproduced on the emulator: 45 characters, 8 BS, `1`: the screen showed `...KLM` then `1`, the buffer held `...K1`. The command that ran was not the one on the screen (with `M`, other bytes than those shown are stored).
- **Assembler:** the 16-bit macros expanded to `hi(t)` / `lo(t)`, which mask to 8 bits, so an operand outside 0x0000-0xFFFF wrapped without an error (`JMPF 0x18000` jumped to 0x8000, `LDP X,#-1` loaded 0xFFFF, `LDP X,#0x12345` loaded 0x2345), while `LDI`, `DB`, `DW`, `ORG` and `[IO:k]` reject such values. `JMPF`, `BRAF` and the long branches also took an odd target, which `BRA` / `CALL` reject (an odd fetch at run time).

### Decision

| Item | Decision |
|---|---|
| `getline` BS | At column 0 of a wrapped line (V_LEN > 0, V_COL = 0) the cursor goes to the last column of the row above before the BS: the row above holds the start of the line, so it is on the screen, also after the wrap scrolled the screen. `putc` is unchanged |
| Macro operands | `LDP`: the address must be 0x0000-0xFFFF (any value, odd allowed: data). `JMPF`, `BRAF`, `BxxF`: 0x0000-0xFFFF and even. Error text: `address 0x18000 outside 0x0000-0xFFFF`, `jump target 0x1001 is odd; targets must be even`. Implemented as internal checks `__a16(e)` / `__t16(e)` around the operand inside the expansion; listings show the source line as before |

### Rejected alternatives
- **Make `putc`'s BS go up a row:** `putc` is in the entry table (0x0020) for programs; its BS rule would change for them, and outside `getline` it does not know whether the row above belongs to the same line.
- **Range-check `hi()` / `lo()` themselves:** `hi(-1)`, `lo(V_FONT + n)` and similar 8-bit uses are legitimate; only the macros take a whole 16-bit address.

### Verified (2026-12-08, Linux)
- `python3 tests/rom/test_system_rom.py`: FAILURES 0; new check: on the bottom row (the wrap scrolls the screen), 45 characters, 9 BS, Enter: the screen equals the line buffer and `D 8100` runs; the check fails on the previous `getline`. Boot unchanged: 6,432 video writes, 496,546 steps (124.1 ms at 4 MHz).
- `python3 tests/test_cpu.py`: 86 unit tests pass. The system ROM source before this change assembles with the new assembler to the same image as before.
- `tools/loop.sh`: all 26 stages pass, failing_stages=0.

### Consequences / follow-ups
- **Owner decisions:** review DL-038.

---

## DL-039 — 2026-12-08 — NTF runtime: division by zero gives quotient -1 for a negative dividend too

**Status: PROPOSED** (owner review needed). A fix so that the NTF runtime does what `FORTRAN.md` section 3 already states. **No ISA, encoding, microcode, board, contract or language change.**

**Components:** NTF runtime `lib/ntf_rt.asm` (`ntf_divs16`), `tests/ntf_check.py` (fuzz model), new test program `tests/ntf/38_div_zero.f90`. **Not affected:** `compiler/ntf.py`, `lib/stdlib.asm`, `examples/snake.f90` and `build/snake.asm` (no division), the system ROM and games.

### Context
`FORTRAN.md`: "Division by zero is not trapped: quotient -1, remainder = dividend." `ntf_divs16` divides the magnitudes (a zero divisor gives a quotient of all ones, -1) and then negates the quotient when the signs of dividend and divisor differ; a zero divisor counts as positive, so a negative dividend gave **+1**. Found by a differential fuzz of operators the existing fuzz does not generate (bit intrinsics, conversions, variable shifts, division edges; 4,000 cases): `-7 / 0` = 1, `-32768 / 0` = 1; every other case matched. Constant, 8-bit and 16-bit zero divisors all go through this routine. The existing expression fuzz skipped a zero divisor (`return a`), so it never saw the case.

### Decision
`ntf_divs16` checks the divisor first: if it is 0 it returns quotient -1 (0xFFFF) and remainder = dividend at once (10 instructions, 20 bytes; the routine grows from 190 to 210 bytes). The fuzz model now applies the documented rule instead of skipping a zero divisor.

### Rejected alternatives
- **Change the documentation to "quotient -1 for n >= 0, +1 for n < 0":** an irregular rule only to keep the old result; no program relies on it (no NTF test, example or game divides by zero).
- **Trap (HLT) on a zero divisor:** a language change; F77 leaves it undefined and the NTF rule was chosen so a program never stops on it.

### Verified (2026-12-08, Linux)
- `python3 tests/ntf_check.py`: programs: 57, failures: 0 (new `38_div_zero.f90`: -7 / 0, 7 / 0, INTEGER*1 -7 / 0, MOD(-7, 0), MOD(7, 0), -32768 / 0, MOD(-32768, 0)). With the previous `ntf_divs16` the new program fails and the comparison fuzz (450 cases, which now includes zero divisors) reports one mismatch.
- The 4,000-case differential fuzz (seeds 5, 6, 8, 9): 0 mismatches. Also checked without finding a fault: `DO` loops ending at the type limits (trip counts for BYTE 250..255, INTEGER*1 120..127, INTEGER 32760..32767 and negative steps), `SELECT CASE` ranges at the type limits (1,080 cases), 1-D and 2-D arrays with negative lower bounds (50 programs).
- `tools/loop.sh`: all 26 stages pass, failing_stages=0.

### Consequences / follow-ups
- **Owner decisions:** review DL-039.
- Noted, not changed: the stdlib `rand` (8-bit Galois LFSR, one shift per call) gives a value that is the previous one shifted by one bit (or that XOR 0xB8), so two calls in a row are strongly related (the same fault as the games' `g_rand` before the DL-037 amendment; with 8 bits of state any next value follows from the last one). `RAND()` in NTF programs uses it. Changing it changes the output of NTF programs that call `RAND()`; owner decision.

---

## Open items (not yet decided)

- **Games vs the exhibition-1 hardware (found 2026-12-06, owner decision needed).** `games/doom8` and `games/doom8v3` were written against their own ASSUMED device models (`run_doom8.py`, `dev_v3.py`), not against the DL-007 / DL-013 / DL-020 / DL-022 contract and netlists. DL-013 lists the first two rows below; the others were not recorded before. Nothing was changed. **`games/doom8v3` is ported by DL-029 (2026-12-06);** the rows below still apply to `games/doom8` (its rows with "(doom8v3)" do not), and the TONE row to every program: still open for doom8, together with which games are shown.

  | Games assume | Contract / netlist | Effect on the real machine |
  |---|---|---|
  | VADDR does not auto-increment | VDATA auto-increments (DL-013) | None: both games load VADDR before every VDATA write |
  | VCTRL b3 selects font RAM, font address glyph x 8 + row (doom8v3) | b3 reserved; font at VADDR 0x8000-0xFFFF, page x 2048 + char x 8 + line (DL-006 / DL-013) | The font upload writes text RAM instead; the font must be ported |
  | JOY at port 0x05 | JOY at +0xA, JOY2 at +0xD (DL-007); port 5 has no read device, and read select `nPR5` serves ports 5 and 0xD (DL-018 / DL-020) | `LD [IO:5]` reads the **second** joystick |
  | JOY bits active high, idle 0 (both device models return 0 with no input; doom8v3 `waitkey` waits for `A AND 0x30` to be non-zero) | Active low, b5-b7 read 1 (DL-005 / DL-007) | Every input reads as pressed when no button is pressed |
  | JOY b5 strafe / use, b6 weapon switch (doom8v3) | Five buttons per joystick (DL-005); b5-b7 tied high (DL-020) | Strafe / use and weapon switch have no button |
  | Text screen 64 x 19 cells (64-cell rows: 64 x 16 view plus three status-bar rows) | 40 x 30 visible cells; VRAM rows are 64 cells wide (DL-006), so columns 40-63 exist but are not shown (COLOFF can pan) | The right 24 columns of the view and status bar are off-screen |
  | TONE 0 = silence (doom8v3) | Every TONE value sounds; only MUTE silences it (DL-020). **Since DL-032: SOUND b1 = tone on** | A constant tone between sounds (doom8v3 fixed by DL-032) |

  Options: (a) port both games (or only the one to be shown) to the contract: port numbers, button polarity, a 40-column layout, five buttons, font addressing; no hardware change, but software cannot silence TONE (every N gives 30.5 Hz to 7.8 kHz), so sound effects either stay on the beeper (SOUND b0) or leave the tone running; (b) change the contract or the hardware (a wider visible screen is a video card redesign; more joystick buttons or a TONE off value are DL-010-style interface changes listed against every affected board, tool and program). Also open: which games are shown at Exhibition 1 (DL-005).

  **Owner decisions 2026-12-07 (DL-029 owner review):** `games/doom8` is **dropped for exhibition 1** (not ported, not shown; the table above stays as its record). `games/doom8v3` is shown, from program ROM image 2 (DL-028). ~~The other DL-005 games (Snake, falling-block puzzle, Breakout / invaders) are not written; whether any of them is added for Exhibition 1 is still open.~~ **2026-12-08: Snake and a falling-block puzzle are added to the system ROM (DL-037, PROPOSED);** whether Breakout or invaders is added is still open.
- ~~**Program ROM holds one 32 KB image (found 2026-12-06, owner decision needed).** The program ROM (CPU board U131, SST39SF010A, 128 KiB) has A15 and A16 tied to GND (`hardware/cpu.py`), so it holds either the system ROM (DL-026) or one game image; doom8v3 needs code and tables below 0x8000 and cannot be loaded into RAM by the monitor. Options: swap chips between programs (no PLCC extraction tool on the order, DL-025), or bring A15 / A16 out to two switches or jumpers with pull-ups to select one of four 32 KB images at reset (a CPU board change: DL entry, netlist, parts count). Not proposed as a design here.~~ **Resolved by DL-028 (jumpers on A15 / A16, four images).**
- ~~Logic family policy (draft: 74HC baseline, HCT at TTL-level interfaces, AC only at the 25 MHz divider).~~ **Closed by the owner 2026-12-07 as settled by the accepted netlists (DL-018 to DL-022):** 74HC throughout; 74HCT245 only where an input must accept a lower high level (two on the I/O board, always enabled, for the ESP32-S3's 3.3 V outputs; one on the video card as its data bus buffer); no 74AC part: the 25 MHz divider is a 74HC74 (DL-022). Checked against `build/hw/parts_summary.md`. A faster family on the two 25 C video paths would be a new decision (DL-022 owner review, item 2).
- Palette entry format for the full card (phase-1 card: RGB332, DL-006).
- ~~**Port write strobe vs address change (found 2026-12-03, owner decision needed).** Stores that switch the address source in the write step: pointer stores `ST [p]` / `[p+]`, `ST r,[p]` / `[p+]` (0x52, 0x53, 0x58, 0x59) and SP pushes (0x19 CALL p, 0x1A CALLP, 0x60 PUSH r, 0x62 PUSH A, 0x64 PUSHF, 0x66 PUSH p, 0xFE BRK, interrupt entry). The second-half write strobe (R3-S3) needs the port write select settled by 125 ns; with the address valid at 103 ns, the modelled I/O-hole decode (3 gate levels, 69 ns) and the port 138 (39 ns) it settles at 211 ns (`tests/timing_b2.py`, report-only row, −86 ns). Two consequences: a pointer store into 0xFF00–0xFF1F gets a late, short strobe; and during the address change of *any* such store the hole decode can glitch (several address bits change at once, e.g. code at 0x7Fxx storing to 0xFF20), and a phase-qualified strobe passes the glitch, so a port (e.g. VDATA with auto-increment) could see a spurious write. `[IO:k]` stores have a setup step and pass (90/125 ns). Measured: no pointer store into the port range in doom8, doom8v3 or the snake loop. Options: (w1) address-setup step for the four pointer stores (4 -> 5 steps; +1.42 % clock steps in doom8, +1.21 % in doom8v3), which leaves the push glitch risk; (w2) hardware requirement: qualify port write strobes also with the pre-decoded `ADDR=IO` enable (valid 45 ns after the edge, stable for the step), so only `[IO:k]` stores can write a port; no step cost, removes the glitch risk for pushes too, but pointer stores into 0xFF00–0xFF1F no longer reach a port (spec change: freeze note 11, emulator, `ST [X]` behaviour); (w3) both. Not caused by DL-014.~~ **Resolved by DL-015 (option w2).**
- ~~ISA: Isaac Newtoast rev 4 is a freeze candidate (alignment, opcode map, addressing modes, instruction-start bit all specified; register shifts added by DL-010, memory ALU forms, TFA/TAF, ST r,[p], LD r,[IO:k] added by DL-011; ALU A,[IO:k], ST F / LD F added by DL-012; LD r,[p] / [p+], TSTV [IO:k] by DL-014; port writes only from [IO:k] by DL-015; ports only through [IO:k] with the port select from IRL and the pointer and [IO:k] setup steps removed by DL-016); owner sign-off and DL-007 pending (DL-009). Changes after the freeze follow DL-010.~~ **Resolved by DL-007 (rev 4 frozen 2026-12-04).**
- ~~Memory map, including vector locations and IO_BASE (proposed in Isaac Newtoast rev 4; logged with DL-007).~~ **Resolved by DL-007.**
- Interrupt sources and IRQ acknowledge format for phase 2 (DL-008; bus pins 48 nIRQ and 49 nNMI reserved by DL-021).
- Program delivery: monitor, loader and RAM program format (needed by NTF and the games; DL-002 storage commands).
- ~~ALU implementation (adder + logic recommended over ROM ALU; 74181 is obsolete).~~ **Closed by the owner 2026-12-07 as settled by DL-018:** adder + logic: two 74HC283 (add / subtract, B inverted through 74HC86), AND / OR / XOR per bit (74HC08, 74HC32, 74HC86), result selected by 74HC153 halves (`hardware/cpu.py`, module `alu`).
- Storage command set and block size (DL-002).
- ESP32 → Pico 2 W link protocol (DL-003).
- ~~VBUSY bit and the DL-006 video address layout as interface contract (DL-004, DL-006).~~ **Resolved by DL-013.**
- ~~JOY, SOUND, TONE, JOY2 port addresses (DL-005, DL-006).~~ **Resolved by DL-007** (+0xA JOY, +0xB SOUND, +0xC TONE, +0xD JOY2). ~~VCTRL b2~~ resolved by DL-013 (palette mode: 0 bank, 1 per-scanline).
- ~~Fuse rating and SMPS terminal hardware for the AC input (DL-006).~~ **Fuse vs input current checked by DL-023** (2 A >= 2 x 0.59 A); still open: fuse I2t against the 45 A inrush and the LRS-50-5 terminal screw size (bench, DL-023).
- Simulation/EDA tools (PROPOSED by DL-018: Python netlists and the delta-cycle simulator in `hardware/`), repo layout, registry format (first entry in `claude/component-registry.md`, format PROPOSED).
- Component aliases: machine, CPU board/modules, video board, I/O coprocessor, display renderer, keyboard, joystick panels, beeper, tone generator, control panel, AC power input, inter-board bus/connector, clock module, PSU, power distribution board, PLCC ROM adapter, microcode image, font image, boot ROM/monitor.
