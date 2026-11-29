# Rooftop sign "[logo] Claude Sonnet 5.6" on the meat restaurant, traced from a reference photo.
# Block displays tagged cs56, plane faces EAST. Remove: minecraft:kill @e[tag=cs56]
#   python claude_sign_gen.py photo.png preview out.png | send
import math, sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw
import numpy as np
from et_lokantasi_gen import rpc, fm

SRC = sys.argv[1]
S = 25.0 / 662            # blocks per source pixel (sign is as wide as the roof)
VOX = 0.1                 # letter voxel, blocks
AX, AY, AZ = 80.5, 149.0, -139.5      # shared entity anchor
PANEL_BOTTOM = 149.3
IMG_W, IMG_H = 739, 415
Z_LEFT, U0, V0 = -127.0, 32, 250
Y_BOTTOM = PANEL_BOTTOM + (IMG_H - V0) * S

def wz(u): return Z_LEFT - (u - U0) * S
def wy(v): return Y_BOTTOM + (V0 - v) * S

# ---- letters: trace the dark pixels right of the logo ----
TU0, TU1, TV0, TV1 = 112, 698, 178, 248
gray = Image.open(SRC).convert("L").crop((TU0, TV0, TU1, TV1))
gray = gray.resize((gray.width * 6, gray.height * 6), Image.BICUBIC)
mask = Image.fromarray(((np.array(gray) < 120) * 255).astype(np.uint8))
nw, nh = round((TU1 - TU0) * S / VOX), round((TV1 - TV0) * S / VOX)
grid = np.array(mask.resize((nw, nh), Image.BOX)) > 112
pu, pv = (TU1 - TU0) / nw, (TV1 - TV0) / nh   # source px per voxel

def rects(g):
    """greedy cover with maximal rectangles"""
    g = g.copy(); out = []
    H, W = g.shape
    for y in range(H):
        for x in range(W):
            if not g[y, x]: continue
            best = None
            w = W - x
            for yy in range(y, H):
                run = 0
                while run < w and g[yy, x + run]: run += 1
                w = run
                if not w: break
                a = w * (yy - y + 1)
                if best is None or a > best[0]: best = (a, w, yy - y + 1)
            _, w, h = best
            g[y:y + h, x:x + w] = False
            out.append((x, y, w, h))
    return out

CMDS = []
def disp(block, m):
    CMDS.append('minecraft:summon block_display %s %s %s {Tags:["cs56"],view_range:4f,brightness:{sky:15,block:15},'
                'block_state:"minecraft:%s",transformation:[%s]}'
                % (AX, AY, AZ, block, ",".join(fm(v) for v in m)))

def flat(block, depth, y0, y1, z0, z1, xoff=0):
    disp(block, [depth, 0, 0, xoff - depth / 2, 0, y1 - y0, 0, y0 - AY, 0, 0, z1 - z0, z0 - AZ, 0, 0, 0, 1])

R = rects(grid)
for x, y, w, h in R:
    flat("black_concrete", 0.2, wy(TV0 + (y + h) * pv), wy(TV0 + y * pv),
         wz(TU0 + (x + w) * pu), wz(TU0 + x * pu))

# ---- logo: rotated bars, angles / lengths measured from the photo ----
LU, LV = 67.5, 213.5
RAYS = [(9, 36), (47, 36), (81, 36), (113, 39), (145, 36), (178, 36),
        (212, 34), (238, 36), (267, 37), (298, 35), (319, 37), (347, 36)]
_logo = Image.open(SRC).convert("RGB").getpixel((int(LU), int(LV)))
LOGO_ARGB = (0xFF << 24 | _logo[0] << 16 | _logo[1] << 8 | _logo[2]) - (1 << 32)
def bar(i, ang, r0, r1, width):
    """unshaded orange strip: a rotated text_display background, local x = image right, y = up"""
    c, s_ = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    L, w, a0 = (r1 - r0) * S, width * S, r0 * S
    ox, oy = 0.4 * L + a0, -w / 2
    m = [c * 8 * L, -s_ * 4 * w, 0, c * ox - s_ * oy, s_ * 8 * L, c * 4 * w, 0, s_ * ox + c * oy,
         0, 0, 1, 0, 0, 0, 0, 1]
    CMDS.append('minecraft:summon text_display %.2f %.3f %.3f {Tags:["cs56"],view_range:4f,brightness:{sky:15,block:15},'
                'Rotation:[-90f,0f],text:" ",background:%d,transformation:[%s]}'
                % (80.40 + i * 0.001, wy(LV), wz(LU), LOGO_ARGB, ",".join(fm(v) for v in m)))
for i, (a, L) in enumerate(RAYS):
    bar(i, a, 0, L * 0.62, 5.2)
    bar(i, a, L * 0.58, L - 1.5, 7.4)
    bar(i, a, L - 2.0, L, 5.0)         # rounded tip
for i, a in enumerate((0, 45)):
    bar(12 + i, a, -9, 9, 18)

# ---- cream backdrop (same proportions as the photo) and four posts down to the sign parapet ----
flat("smooth_quartz", 0.06, PANEL_BOTTOM, PANEL_BOTTOM + IMG_H * S, wz(IMG_W), wz(0), xoff=-0.19)
# front face: a text_display background is unshaded, so it keeps the photo's exact cream colour
r_, g_, b_ = Image.open(SRC).convert("RGB").getpixel((12, 12))
argb = (0xFF << 24 | r_ << 16 | g_ << 8 | b_) - (1 << 32)
W_, H_ = IMG_W * S, IMG_H * S
CMDS.append('minecraft:summon text_display 80.36 %s %.2f {Tags:["cs56"],view_range:4f,brightness:{sky:15,block:15},'
            'Rotation:[-90f,0f],text:" ",background:%d,transformation:[%s]}'
            % (PANEL_BOTTOM, (wz(0) + wz(IMG_W)) / 2, argb, ",".join(fm(v) for v in
               [8 * W_, 0, 0, -0.1 * W_, 0, 4 * H_, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1])))
for z in (-145.5, -141.5, -137.5, -133.5):
    flat("polished_blackstone", 0.14, 148.0, PANEL_BOTTOM, z - 0.07, z + 0.07, xoff=-0.17)

if __name__ == "__main__":
    print(len(R), "letter rects,", len(CMDS), "entities, longest", max(map(len, CMDS)), "grid", grid.shape)
    if sys.argv[2] == "preview":
        k = 8
        img = Image.new("RGB", (nw * k, nh * k), (150, 185, 240))
        d = ImageDraw.Draw(img)
        for x, y, w, h in R:
            d.rectangle([x * k, y * k, (x + w) * k - 1, (y + h) * k - 1], fill=(10, 12, 16))
        img.save(sys.argv[3])
    elif sys.argv[2] == "send":
        assert max(map(len, CMDS)) < 256
        run = lambda c: str(rpc("run_command", {"command": c}))
        print(run(CMDS[0])[-200:])
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(run, CMDS[1:]))
        print("errors:", [r[:300] for r in res if "rror" in r][:5])
        print(run("minecraft:execute if entity @e[tag=cs56]")[-200:])
