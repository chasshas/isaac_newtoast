# Parts order for Exhibition 1

> **Status (DL-027, owner 2026-12-06): the 12-01 order was never placed; no parts are on hand.** The 12/6 arrival
> deadline is void; new order, build and exhibition dates are not set. "Ordered" below means "on the 12-01 list".
> One order (DL-027's proposal, **accepted by DL-031**, owner 2026-12-07): the 12-01 list and the 12-06 top-up as
> one DeviceMart order: 451,960 KRW excl. VAT, **497,156 KRW incl. VAT** at the recorded prices (2,844 KRW under
> budget), no delivery fee above 66,000 KRW. Read prices and stock again before ordering (the 12-01 prices date from
> 2026-12-01).
>
> **DL-030 (owner 2026-12-07):** the order cannot be placed before the school gives the budget, and when that
> happens is not known. No order, build or exhibition date exists until then.
>
> **DL-031 (owner 2026-12-07): one combined order.** The owner has put all 25 top-up lines and the 3 spare
> SST39SF010A on the order sheet; they go out with the 12-01 list when the budget comes. The 74HC245 x10 of
> 2026-12-03 are already in the 12-01 list's 35, so the top-up's 74HC245 x2 stays. The spare flash price is not in
> the repo and is not in the 497,156 KRW figure; at DeviceMart's recorded price it would take the order over budget
> (the owner pays any excess, DL-008).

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
  owner buys privately. ~~Everything, including private purchases, must arrive by **2026-12-06**.~~ Void: no order,
  build or exhibition date exists (DL-027, DL-030).
- **Owner to confirm: shop rule.** DL-024 records the owner's current list as DeviceMart only (11st and PartsParts not
  on it), and the top-up and DL-033 lines are DeviceMart only; the three-shop rule above predates that. Not decided here.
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

## Spare flash (on the school order sheet since DL-031)

| Item | Qty | Note |
|---|---|---|
| Spare SST39SF010A (or 020A / 040), PLCC32 or DIP32, 55/70 ns | 3 | **On the owner's order sheet (DL-031)**, no longer a private purchase; shop, part number and price are on the sheet, not recorded here yet. Domestic DeviceMart stock was 7 chips (all on the 12-01 list, 5 used, 1 video timing flash). A DIP32 part needs no adapter. Earlier candidates: element14 Korea SST39SF010A-70-4C-NHE; RS Korea (ships from Hong Kong, 5-9 business days). ~~Must arrive by 12/6~~ (void, DL-027) |

## Private purchases (owner, not in the order)

| Item | Qty | Note |
|---|---|---|
| 25.175 MHz 5 V oscillator | 1-2 | Optional; 25 MHz is the fallback |
| Fast (55 ns) DIP SRAM, e.g. AS6C62256-55PCN | - | Not needed for the phase-1 text card (70 ns is enough, DL-004). Only for the future 4 bpp tile card (DL-001) |

## Top-up order 2026-12-06 (PLANNED, DL-024)

`order-2026-12-06-topup.csv` (this folder): what the four board netlists and the power distribution need beyond the
12-01 order, plus one spare of each logic type left at 0. DeviceMart only (the only shop on the owner's current
list); product numbers and prices read from the product pages on 2026-12-06 (stock not shown). **Not placed yet**:
on the owner's order sheet with the 12-01 list as one order (DL-031), waiting for the school budget (DL-030).

| Item | Value |
|---|---|
| Lines | 25 (7 required, 18 spares) |
| Required | 23,400 KRW excl. VAT (25,740 incl.): 74HC157 x2, 74HC245 x2 (needed: the 10 decided on 2026-12-03 are in the 12-01 list's 35, DL-031), 0.1 uF x60, MB-102 x3, BR-500C 2P x2, 0.6 mm solid wire 15 m, UL1007 18 AWG green 10 m (earth) |
| Spares | 7,950 KRW excl. VAT (8,745 incl.): one each of 74HC574, 74, 125, 138, 139, 14, 11, 21, 273, 10, SN74HC08N, 00, 04, 32, 02, 86, 151, 153 |
| Total incl. VAT | **34,485 KRW** (required + spares). ~~+ 2,700 KRW delivery (below 66,000 KRW) = 37,185 KRW~~: superseded, no own delivery fee in the combined order (DL-027, DL-031) |
| Budget left after it | ~~144 KRW (order sheet total) or 246 KRW (school form total)~~: superseded (two-order figures); combined order 497,156 KRW incl. VAT, 2,844 KRW under budget before the spare flash (DL-031) |
| PROPOSED crowbar lines (DL-033) | 3 more lines with kind `proposed`: TYN610 x1, KIA431A x10, 2N3906 x10, 4,000 KRW excl. VAT (**4,400 incl.**). Not on the owner's order sheet until DL-033 is accepted; they would take the combined order to 501,556 KRW incl. VAT, 1,556 KRW over budget before the spare flash (option B of DL-033: 1,870 KRW, 974 KRW under) |
| Delivery | ~~Cannot meet the 2026-12-06 deadline: paid before 15:00 on Monday 2026-12-07, shipped that day. Build the CPU board, clock module and I/O board first; the video card and the power distribution board when it arrives~~ No deadline since DL-027; goes out with the 12-01 list as one order (DL-031) |

## Still to verify before or during the build

- RV knob 15 mm fits the RV24 6 mm shaft.
- LRS-50-5 terminal screw size versus the 4.3 mm fork terminals.
- Fuse rating (2 A slow-blow): against the input current checked by DL-023 (LRS-50-5 0.56 A typ at 230 VAC and full load, `tests/datasheets/lrs-50.pdf`); against the 45 A typ cold-start inrush still a bench item (fuse I2t not saved).
- CS18LV02565 write pulse against the roughly 80 ns WE pulse of the video card; 74HC161 maximum clock at 4.5 V.
- ~~After the netlist is complete: a top-up order (DL-008 suggests 74HC574 +2, 74HC245 +3, 74HC02 +2, 74HC00 +1; the
  round-3 review expects more 74HC245 and 74HC138). A netlist-versus-order BOM comparison script is a Claude Code task.~~
  Done: `hardware/report.py` writes `build/hw/parts_summary.md`; the top-up is planned below (DL-024).
- ~~Outcome of the order itself (out-of-stock or short items) is not recorded yet; the owner reports it.~~ Never
  placed (DL-027). Record out-of-stock or short items once the order goes in.
