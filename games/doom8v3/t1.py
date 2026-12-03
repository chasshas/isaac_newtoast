import sys, time
sys.path.insert(0, '/home/ubuntu/isaac_newtoast'); sys.path.insert(0, '/home/ubuntu/isaac_newtoast/games/doom8v3')
import isaac_newtoast as d
import gen_v3, glyphs_v3, dev_v3
from pathlib import Path
H = Path('/home/ubuntu/isaac_newtoast/games/doom8v3')
gen_v3.main()
mem, lab, _ = d.assemble((H/'doom8v3.asm').read_text(), base_dir=H)
cpu = d.CPU(); cpu.load(mem)
card = dev_v3.Card(joy_cb=lambda f: INPUTS.get(f, 0))
cpu.port_read, cpu.port_write = card.rd, card.wr
INPUTS = {}
import os, json
POKE = os.environ.get('POKE')
def hook(f):
    if POKE and f == 1:
        for kv in POKE.split(','):
            k, v = kv.split('='); cpu.mem[0xFF00 + d.SYMS[k]] = int(v)
card.frame_hook = hook
if os.environ.get('INP'):
    spec = json.loads(os.environ['INP'])  # list of [start, end, value]
    card.joy_cb = lambda f: next((v for a, b, v in spec if a <= f <= b), 0)
NF = int(sys.argv[1]) if len(sys.argv) > 1 else 3
t = time.time(); c0 = 0; per = []
while not cpu.halted and card.frame < NF:
    f0 = card.frame
    cpu.step()
    if card.frame != f0:
        per.append(cpu.cycles - c0); c0 = cpu.cycles
print("frames", card.frame, "cycles per frame", per, "pc", hex(cpu.pc), "time", round(time.time()-t, 1), "illegal", cpu.illegal, "odd", cpu.odd_fetch)
S = d.SYMS
io = lambda n: cpu.mem[0xFF00 + S[n]]
print("pos", io('PXH'), io('PXL'), io('PYH'), io('PYL'), "ang", io('ANG'), "things", list(cpu.mem[0x8400:0x8420]))
cls = {}
gA = glyphs_v3.level_wall_set(1)[1].classes(); gB = glyphs_v3.build()["B"].classes()
cl = lambda g: gB.get(g) or gA.get(g) or ('blank' if g == 0 else 'text')
img = dev_v3.render(bytes(card.vram), bytes(card.font), cl)
img.save('/tmp/t1.png')
# compare columns with the python reference
cells = list(cpu.mem[0x8300:0x8400])
bad = 0
px = (io('PXH') << 8) | io('PXL'); py = (io('PYH') << 8) | io('PYL')
for c in range(32):
    hh, ga, gb, tt, side, cell, u = gen_v3.refcast(px, py, io('ANG'), cells, 1, c)
    e = (cpu.mem[0x8200+2*c], cpu.mem[0x8201+2*c], cpu.mem[0x8240+2*c], cpu.mem[0x8241+2*c], cpu.mem[0x8280+c])
    if e != (hh, ga, hh, gb, tt):
        bad += 1
        if bad < 6: print("col", c, "asm", e, "ref", (hh, ga, hh, gb, tt), side, cell, u)
print("column mismatches:", bad, "of 32")
import glyphs_v3 as G2
gt, reg = G2.level_wall_set(1)
exp = bytes(8) + reg.blob()
got = bytes(card.font[:len(exp)])
badg = [g for g in range(49) if exp[g*8:g*8+8] != got[g*8:g*8+8]]
print("font A mismatching glyphs:", badg)
B = G2.build()["B"]
expb = B.blob(); gotb = bytes(card.font[49*8:49*8+len(expb)])
print("font B mismatching glyphs:", [g+49 for g in range(206) if expb[g*8:g*8+8] != gotb[g*8:g*8+8]][:20])
print("vram sample", list(card.vram[0:70]))
print("got", list(got[:24])); print("exp", list(exp[:24]))
print("exp@8..", list(exp[8:24]))
import re
print([ (i, got[i:i+8]==exp[8:16]) for i in range(0,64)  if got[i:i+8]==exp[8:16]])
