# Parts order for Exhibition 1

Source of truth for quantities is the order list `order-2026-12-01.csv` (this folder), a snapshot of the sheet tab
"12-01 revised order" (revision 23 of the owner's order spreadsheet, prices checked on DeviceMart 2026-12-01).
Prices are **excluding VAT**.

| Item | Value |
|---|---|
| Lines | 76 |
| Total excl. VAT | 420,610 KRW |
| Total incl. VAT (x1.1, rounded) | **462,671 KRW** |
| Budget | 500,000 KRW (37,329 KRW left). Anything above is paid by the owner; supplementary orders are allowed (DL-008) |
| School submission form | 462,569 KRW (per-unit VAT rounding gives a 102 KRW difference) |

`qty_used_in_design` is the count the design needed when the order was made; `qty_ordered` adds spares and
rounds up to pack sizes (resistors 30, capacitors 10). The order went in before the schematics were final (DL-006),
so the used counts will change once the netlist is complete.

## Rules for buying

- Allowed shops: DeviceMart, 11st (11번가), PartsParts (파츠파츠); Korean delivery only. What they do not stock, the
  owner buys privately. Everything, including private purchases, must arrive by **2026-12-06**.
- DeviceMart search tips: open `goods/search?keyword=X&search_text=X`, wait 2-3 s, read the `.pr_list_v` entries
  and `[data-seq]` (product number). Stock quantity is not shown; check it at checkout.

## Known substitutions (not sold domestically)

| Wanted | Bought instead |
|---|---|
| 74HC257 (tri-state mux) in DIP | 74HC157 plus 74HC245 buffer on the output |
| 1.6 kohm resistor | 1.5 kohm (DAC full scale about 0.705 V instead of 0.72 V) |
| 7x9 cm double-sided protoboard | 6x8 cm |
| 25 V 10 uF leaded capacitor | 50 V |
| 25.175 MHz oscillator | 25 MHz (0.7 % low; most monitors accept it) |
| Plain 74HC08 DIP | SN74HC08N |

## Private purchases (owner, not in the order)

| Item | Qty | Note |
|---|---|---|
| Spare SST39SF010A (or 020A / 040), PLCC32 or DIP32, 55/70 ns | 3 | Domestic stock was 7 chips (all ordered, 5 used). Must arrive by 12/6. A DIP32 part needs no adapter. Candidate: element14 Korea SST39SF010A-70-4C-NHE (delivery date to be checked); RS Korea ships from Hong Kong in 5-9 business days, too late |
| 25.175 MHz 5 V oscillator | 1-2 | Optional; 25 MHz is the fallback |
| Fast (55 ns) DIP SRAM, e.g. AS6C62256-55PCN | - | Not needed for the phase-1 text card (70 ns is enough, DL-004). Only for the future 4 bpp tile card (DL-001) |

## Still to verify before or during the build

- RV knob 15 mm fits the RV24 6 mm shaft.
- LRS-50-5 terminal screw size versus the 4.3 mm fork terminals.
- Fuse rating (2 A slow-blow): against the input current checked by DL-023 (LRS-50-5 0.56 A typ at 230 VAC and full load, `tests/datasheets/lrs-50.pdf`); against the 45 A typ cold-start inrush still a bench item (fuse I2t not saved).
- CS18LV02565 write pulse against the roughly 80 ns WE pulse of the video card; 74HC161 maximum clock at 4.5 V.
- After the netlist is complete: a top-up order (DL-008 suggests 74HC574 +2, 74HC245 +3, 74HC02 +2, 74HC00 +1; the
  round-3 review expects more 74HC245 and 74HC138). A netlist-versus-order BOM comparison script is a Claude Code task.
- Outcome of the order itself (out-of-stock or short items) is not recorded yet; the owner reports it.
