# DOOM8 v3 worklog
Task: games/doom8/TASK_V3.md. v2 untouched in games/doom8. (Run 2 started 2026-12-03 after API-limit stop; nothing from run 1 existed.)
## Design decisions (fixed)
- Memory: code/tables < 0x8000 (ROM region), RAM variables fast page 0x20-0xEF, call page 0x8000 (stdlib + helpers), column/FB/objects in 0x82xx-0xAxxx.
- Player pos 8.8 per axis (cell, frac); 64 angles (0=E, y down, +1 = turn right); things pos = 1/8-cell bytes.
- Ray tables per (angle, column): rayDir x/y (int8, scale 80), deltaDist x/y (units 1/8 cell, 640/|rd|, clamp 255); DDA in asm; t = perpendicular dist in 1/8 cell (camera-plane method, no fisheye).
- Glyph 0 blank; region A glyphs 1..48 = per-level wall set (also overlaid with text font on intermission/death); region B = game common; 255 reserved.
- Wall glyph = GTAB[(cell<<5)|(u<<4)|(v<<3)|shade]; cell type = texture id (1 brick 2 tech 3 exit 4 door 5 blue door 6/7 door ajar).
- Sprites opaque 8x8 tiles (no per-pixel transparency: blank tile = skipped), id buffer per column for shotgun/pistol hitscan.
## Plan (stages)
1 font/art generator (gen_v3.py)                [ ]
2 free movement + DDA ray cast                   [ ]
3 gameplay                                       [ ]
4 harness run_doom8v3.py + loop stage + lockstep [ ]
5 visual check                                   [ ]
6 decisions doc section, REPORT.md               [ ]
## Log
- 2026-12-03 run 2: stage 1 DONE (art_v3.py, glyphs_v3.py, gen_v3.py -> font/glyphs/sprites/tables/levels .inc; region B 205/206 glyphs, walls 46/45 of 48, text 43 of 48).
- stage 2 DONE: DDA ray cast bit-exact against gen_v3.refcast (32/32 columns), 64 angles, strafe, wall sliding; ~27 fps CPU-bound measured.
- stage 3 mostly DONE: imps (state machine, LOS, greedy chase), fireballs, shotgun/pistol pellets via id buffer, items, doors, blue key, 2 maps, intermission, death screen, TONE.
- stage 4 in progress: run_doom8v3.py (device, bot, renders, contact sheet, video, lockstep); loop.sh stage added.
- remaining: full bot run through both maps, video, lockstep, decisions doc, REPORT.md (Korean), loop + tests/test_cpu.py.
- Bot completes both maps (1254 frames, HP 100, 10/10 kills, all sounds); contact sheet + video + 4 lockstep runs OK on run 2. Fixed intermission text (string pointer in Y). Remaining: confirm final run, loop.sh, tests, REPORT.md.
- DONE: final run PROBLEMS 0, loop 11/11 PASS, REPORT.md written.
- 2026-12-04: use DL-011/DL-014 forms. 113 `LD [m]; TAR r` pairs -> `LD r,[m]`, each checked by a forward liveness walk
  (A and Z/N written before read on every path, calls followed); 4 pairs left (label on TAR, A read after, blit).
  blit: `TAR R2; LD [Y]; CMP A,R2` -> `CMP A,[Y]`, `TAR R2` moved to the changed-cell path. Port-write trace identical
  (400 scripted frames, 189,963 writes; full bot run 766,949 writes); gameplay steps avg -7.44 %. loop 15/15 PASS.
- 2026-12-04: merged as PR #8; approved by the owner.
- 2026-12-04: loop counters from pointer low bytes. blit: VADDR_L = YL (SHADOW 256-aligned, 64-cell rows), row end
  `TRA YL; AND A,#63; BNE` instead of the R1 column counter; R1/R3 row setup removed. fill: row end `TRA XL; AND A,#63;
  BNE` instead of `DECR R1` (FB 256-aligned). The two loops held 85 % of the INCR/DECR steps (15 % of all steps).
  Port-write trace identical (full run, 766,949 writes); gameplay steps avg 117,872 -> 107,169 (-9.08 %).
- 2026-12-06: ported to the exhibition-1 hardware contract (DL-029). 20 ray columns on 40 x 19 cells (ROWOFF 27),
  font page 0 at 0x8000 with auto-increment, `vinit` (registers, palette, characters, attributes), JOY / JOY2 active
  low through `readjoy` (panel 2: strafe, use, weapon switch), TONE reload values, `waitkey` on VBLANK, TIME =
  frames / 44, call page copied from ROM (`build_v3.py`, `CP_IMG`). `dev_v3.py` rewritten as a model of the contract
  (card write timing, random RAM / VRAM, violation checks); `run_doom8v3.py` runs the ROM image; `t1.py` removed
  (its column check is in the runner). Boot checked on the CPU board netlist (`tests/rom/test_pack.py`).
- 2026-12-07: SOUND b1 = tone on (DL-032). The frame loop writes TONE and SOUND 0x02 only in a frame with a sound
  event, else SOUND 0; `waitkey` writes SOUND 0 first. `TONE_IDLE` removed; `dev_v3.py` models SOUND (b0, b1, reserved
  bits, tone on before TONE written). Bot run: PROBLEMS 0, tone on in 120 frames (one per sound event), 44.4 fps.
- 2026-12-07: owner review of DL-029, items 3 and 5. (3) `trymove` keeps the map cell that blocked a move in BUMPC;
  `logic` clears it before the forward move and calls `bump` when that move was blocked: the cell is used as with
  the use button (`useact`, split out of `douse`): a door opens, the exit switch ends the level, a locked door
  without the key gives the locked sound once per contact (BUMPP = last frame's cell). Only forward moves bump
  (backing or strafing into the exit switch does nothing). (5) After the death screen and after the last map's
  intermission `JMPF reset` instead of HLT: the RESET path (stack, call page copy, fast page clear, `sl_init`,
  `vinit`, E1M1) makes a new game. ROM end unchanged (0x7C00, 1,024 bytes free). Runner: E1M1 played with panel 1
  only (walk into doors and the exit switch), E1M2 with the use button; second game with HP poked to 1 (test hook)
  until death; checks: restart after the last map and after death, fast page / map / things / doors / characters
  and attributes at each new game's first frame equal to power-on, doors opened by walking and by use, E1M1 exit by
  walking, a scripted locked-door test (no key: shut, 2 sounds for 2 contacts; key: opens). Fixed in the runner:
  the ray-caster check skipped frames whose previous frame was another level (column buffers still held the old
  render); door / exit classification uses JOY2 as the game read it (readjoy reads JOY2 before JOY, so the model's
  panel 2 holds the previous frame's keys). Bot run: PROBLEMS 0, 1,442 frames, 44.7 fps.
- 2026-12-08: `waitkey` waits for the release. It took fire / use while still held from the game (death screen 0.5 s
  for a visitor who died holding fire, then a shot in the new game's first frame) and INP b5, which panel 2 left /
  right also set. Now it reads b4 of JOY and JOY2 and needs up, press, release (0.5 s minimum and 8 s limit kept);
  `loadlevel` sets INPP = 0xFF, so a panel-2 button held across a level start is not a new press. Runner: `--help`
  prints the usage and exits; `--waitkey-check` (scripted death holding fire, also part of the full run); the bot
  presses and releases fire on text screens. Bot run: PROBLEMS 0, 1,456 frames, 44.7 fps.
