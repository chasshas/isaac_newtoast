import sys
from PIL import Image
import art_v3 as A

def tiles(im):
    w, h = im.size[0] // 8, im.size[1] // 8
    px = im.load()
    res = []
    for ty in range(h):
        row = []
        for tx in range(w):
            row.append(bytes(sum(px[tx*8+x, ty*8+y] << (7 - x) for x in range(8)) for y in range(8)))
        res.append(row)
    return res

scales = [(4, 6), (3, 4), (2, 3), (1, 2)]
uniq = set()
per = {}
for sc in scales:
    n0 = len(uniq)
    for p in A.IMP_POSES:
        for row in tiles(A.imp_art(p, *sc)):
            for t in row:
                if any(t):
                    uniq.add(t)
    per[sc] = len(uniq) - n0
print("imp unique tiles cumulative", per, len(uniq))
# preview sheet
sheet = Image.new("RGB", (1000, 420), (0, 0, 0))
x0 = 4
for sc in scales[:3]:
    for p in A.IMP_POSES:
        im = A.imp_art(p, *sc).convert("L").point(lambda v: 255 if v else 0).resize((sc[0]*8*3, sc[1]*8*3), Image.NEAREST)
        if x0 + im.width > 1000: break
        sheet.paste(Image.merge("RGB", (im, im.point(lambda v: v*0.6), im.point(lambda v: v*0.3))), (x0, 4 if sc==scales[0] else (170 if sc==scales[1] else 290)))
        x0 += im.width + 4
    x0 = 4
sheet.save("/tmp/imp_preview.png")
