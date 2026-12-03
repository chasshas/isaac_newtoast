# DOOM8 v3 — make it look and play much more like real Doom (1993)

Workdir: /home/ubuntu/isaac_newtoast. Read first: ASSEMBLER.md, isaac_newtoast.isa (header notes), lib/stdlib.asm,
games/doom8/{doom8.asm,gen_tables.py,run_doom8.py} (v2, working: bot kills 4 imps, reaches exit, 0 problems).
All code, comments, docs, file names in ENGLISH. Final reply (REPORT) in Korean.

## Hard rules (never break)
- ISA is frozen: 16-bit fixed instructions (8-bit opcode + 8-bit operand). Do NOT change the ISA, encodings,
  isaac_newtoast.py CPU semantics or microcode.py. Assembler bug fixes are allowed (add a regression test in tests/test_cpu.py).
  Pseudo-ops/macros in the assembler are allowed. Never propose multi-word/variable-length instructions.
- No hardware timing work. Server: Oracle ARM 2 OCPU / 11 GB. If MemAvailable < 2 GB, stop heavy runs.
- Keep v2 working until v3 passes: put v3 in games/doom8v3/ (copy, then evolve). Do not delete v2.
- Report only measured numbers; label assumptions "ASSUMED".
- Branches are in-page (256 B); use ALIGN 256 / BxxF macros as v2 does. Call page 0x8000-0x80FF is shared with stdlib (check cp_end <= 0x8100).

## Video card model (ASSUMED, DL-006 not final) — document it at top of doom8.asm and in the emulator device
Existing ports (IO page 0xFF00+k): VADDR_L 0x00, VADDR_H 0x01, VDATA 0x02, VCTRL 0x03 (b0 display enable),
JOY 0x05 (b0 fwd b1 back b2 left b3 right b4 fire; add b5 strafe/use, b6 weapon switch), STATUS 0x07 (b7 BUSY).
Decision log says: font RAM loaded by the CPU, 256 glyphs x 8 bytes, 1bpp, 8x8 pixels per glyph.
ASSUME: writing VCTRL b3=1 selects font RAM, then VADDR_H:VADDR_L = glyph*8 + row and VDATA writes one 8-px row
(no auto-increment, same as VRAM). Text screen 64 x 19 cells -> 512 x 152 px. ASSUME per-cell 4-colour palette is NOT
available: monochrome glyphs; the PC renderer may tint by glyph class (wall/imp/gun/HUD) only for display, and must say so.
TONE port 0x0C (ASSUMED): write a period byte (0 = silence); emulator logs (frame, value) for sound events.

## Work items, in this order (each stage: run, verify, then continue)
1. Custom font tile graphics: gen script outputs a font (asm DB) the CPU uploads at boot. Design glyphs for:
   brick/tech wall textures at several distance shades (x-side and y-side darker), floor/ceiling dither,
   imp sprite built from 8x8 tiles at 3-4 scales and all v2 states (walk A/B, attack raise/throw, pain, die 1/2, corpse)
   modeled on the Doom imp (brown spiky body, white spikes, glowing eyes, clawed hands), fireball tiles,
   pistol + shotgun first-person hand/gun tiles (idle, flash, recoil/pump), Doomguy face tiles (look L/C/R, ouch, grin, dead,
   and health-based bloodiness 3 levels), big red status-bar digits, item tiles (medkit, stimpack, ammo clip, shells, keycard),
   door tiles. Walls must look textured: column texture coordinate selects which wall glyph column is used (the ray
   templates can carry a texture-u per entry).
2. Free movement + smooth turning: position in 8.8 or 4.4 fixed point inside the 16x16 map, 32 or 64 facing angles,
   DDA ray cast with precomputed per-angle tables (per-angle-per-column ray direction, delta-dist), wall height from
   perpendicular distance via table. Strafe. Collision with walls. Keep the frame rate measured (target >= 10 fps CPU-bound at 4 MHz;
   report the measured value). If full DDA is too slow, use a cheaper scheme and say what was traded.
3. Gameplay: imp fireballs are real projectiles (move each frame, can be dodged, explode on wall/player), imp pathing
   toward the player, shotgun (spread, 7 pellets scaled, pump animation) and weapon switch, medkit/stimpack/ammo/shells pickups,
   doors that open (use key), a blue keycard + locked door, 2 maps (E1M1-like small level then a second) with level-complete screen
   (KILLS %, ITEMS %, TIME like Doom's intermission), death screen, sound events via TONE port (pistol, shotgun, imp sight, fireball,
   pain, door, pickup).
4. Emulator harness games/doom8v3/run_doom8v3.py: device model (font RAM + VRAM + TONE), bot that plays through both maps
   (reads RAM like v2's bot), renders frames to PNG using the UPLOADED font RAM bytes (true pixels, 512x152 scaled x2,
   tinted by class), side minimap debug, --video -> build/doom8v3_play.mp4 (ffmpeg present; 8 fps; hold first/last frames),
   build/doom8v3_screens.png contact sheet (start, textured corridor, imp close-up, shotgun flash, fireball incoming,
   pickup, door opening, intermission). Microcode lockstep for the first 60,000 instructions (import microcode; mc.lockstep(img, 60000)).
   Exit code = number of problems. Add stage `doom8v3` to tools/loop.sh; whole loop must pass; tests/test_cpu.py must pass.
5. Use the vision/image check yourself if available, otherwise inspect pixel statistics, to make sure frames are not garbage.
6. Append a short "DOOM8 v3" section to isaac_newtoast_isa_rev3_decisions.md (no ISA change; list the ASSUMED video/tone ports).

## Deliverables
games/doom8v3/ (asm, gen script, run script), build/doom8v3_play.mp4, build/doom8v3_screens.png,
games/doom8v3/REPORT.md in Korean: what was done per item, measured fps (CPU-bound and port-write-bound at an ASSUMED
30,000 writes/s), bot result (both maps), lockstep result, loop result, and what is still not like Doom.
Write progress notes to games/doom8v3/WORKLOG.md as you go. If you run out of turns, leave WORKLOG.md with done / remaining.
