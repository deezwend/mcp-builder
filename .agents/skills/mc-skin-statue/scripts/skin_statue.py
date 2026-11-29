#!/usr/bin/env python3
"""Minecraft skin -> giant 3D block statue (blocks JSON + preview PNG).

Usage examples:
  python skin_statue.py --skin https://minesk.in/<uuid> --center 145 112 --ground 137 --facing west --scale 3 --out statue.json
  python skin_statue.py --skin Notch --center 0 0 --ground 64 --facing south
  python skin_statue.py --skin path/to/skin.png --center 10 20 --ground 70 --facing east --pedestal 0

--skin accepts: local .png path, direct .png URL, minesk.in / mineskin.org link or uuid, or a player name.
Output JSON: [{"pos":[x,y,z],"state":"minecraft:..."}...], ready for send_blocks.py (place_blocks).
Also writes <out>.preview.png (front + side view) - LOOK AT IT before sending.
Needs Pillow (pip install pillow).
"""
import argparse, base64, json, os, re, sys, tempfile, urllib.request
from collections import Counter
from PIL import Image

UA = {"User-Agent": "skin-statue-builder"}

# ---------------------------------------------------------------- skin download
def http_get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def fetch_skin(spec, workdir):
    """Return (png_path, variant or None)."""
    if os.path.isfile(spec):
        return spec, None
    variant = None
    m = re.search(r"([0-9a-f]{32})", spec.replace("-", ""))
    if spec.lower().endswith(".png") and spec.startswith("http"):
        url = spec
    elif "minesk" in spec or (m and not spec.startswith("http") and len(spec.replace("-", "")) == 32):
        uuid = m.group(1)
        meta = json.loads(http_get(f"https://api.mineskin.org/v2/skins/{uuid}"))
        sk = meta["skin"]
        url = sk["texture"]["url"]["skin"]
        variant = sk.get("variant")
    elif re.fullmatch(r"[A-Za-z0-9_]{2,16}", spec):
        prof = json.loads(http_get(f"https://api.mojang.com/users/profiles/minecraft/{spec}"))
        sess = json.loads(http_get(f"https://sessionserver.mojang.com/session/minecraft/profile/{prof['id']}"))
        tex = json.loads(base64.b64decode(sess["properties"][0]["value"]))["textures"]["SKIN"]
        url = tex["url"]
        variant = "slim" if tex.get("metadata", {}).get("model") == "slim" else "classic"
    else:
        sys.exit(f"Cannot understand --skin {spec!r}")
    path = os.path.join(workdir, "skin.png")
    with open(path, "wb") as f:
        f.write(http_get(url.replace("http://", "https://")))
    return path, variant

# ---------------------------------------------------------------- colour matching
PAL = {
 "white_concrete":(207,213,214),"orange_concrete":(224,97,1),"magenta_concrete":(169,48,159),
 "light_blue_concrete":(36,137,199),"yellow_concrete":(241,175,21),"lime_concrete":(94,169,24),
 "pink_concrete":(214,101,143),"gray_concrete":(55,58,62),"light_gray_concrete":(125,125,115),
 "cyan_concrete":(21,119,136),"purple_concrete":(100,32,156),"blue_concrete":(45,47,143),
 "brown_concrete":(96,60,32),"green_concrete":(73,91,36),"red_concrete":(142,33,33),"black_concrete":(8,10,15),
 "white_wool":(234,236,237),"orange_wool":(241,118,20),"magenta_wool":(190,69,180),"light_blue_wool":(58,175,217),
 "yellow_wool":(249,198,40),"lime_wool":(112,185,26),"pink_wool":(238,141,172),"gray_wool":(63,68,72),
 "light_gray_wool":(142,142,135),"cyan_wool":(21,138,145),"purple_wool":(122,42,173),"blue_wool":(53,57,157),
 "brown_wool":(114,72,41),"green_wool":(85,110,28),"red_wool":(161,39,35),"black_wool":(21,21,26),
 "terracotta":(152,94,68),"white_terracotta":(210,178,161),"orange_terracotta":(162,84,38),
 "magenta_terracotta":(150,88,109),"light_blue_terracotta":(113,109,138),"yellow_terracotta":(186,133,35),
 "lime_terracotta":(104,118,53),"pink_terracotta":(162,78,79),"gray_terracotta":(58,42,36),
 "light_gray_terracotta":(135,107,98),"cyan_terracotta":(87,91,91),"purple_terracotta":(118,70,86),
 "blue_terracotta":(74,60,91),"brown_terracotta":(77,51,36),"green_terracotta":(76,83,42),
 "red_terracotta":(143,61,47),"black_terracotta":(37,23,16),
 "smooth_stone":(159,159,159),"stone":(126,126,126),"andesite":(136,136,137),"diorite":(189,188,189),
 "granite":(149,103,86),"calcite":(223,224,220),"quartz_block":(236,230,223),"smooth_sandstone":(224,214,170),
 "birch_planks":(192,175,121),"oak_planks":(162,131,79),"spruce_planks":(115,85,49),"dark_oak_planks":(67,43,20),
 "mud_bricks":(137,104,79),"packed_mud":(142,107,80),"dripstone_block":(134,108,92),
 "polished_deepslate":(72,72,73),"polished_blackstone":(53,49,57),"coal_block":(16,16,16),
 "mushroom_stem":(203,196,185),"bone_block":(229,226,208),"snow_block":(249,254,254),"tuff":(108,109,103),
 "prismarine":(99,156,151),"dark_prismarine":(51,91,75),"lapis_block":(31,67,140),"gold_block":(246,208,61),
}
EXTRA_PREVIEW = {"stone_bricks":(122,121,122),"polished_andesite":(132,135,134),
                 "chiseled_stone_bricks":(119,118,119),"lantern[hanging=false]":(255,200,80)}

def lab(c):
    def f(u):
        u /= 255; return ((u + .055) / 1.055) ** 2.4 if u > .04045 else u / 12.92
    r, g, b = map(f, c)
    x = (r*.4124 + g*.3576 + b*.1805) / .95047; y = r*.2126 + g*.7152 + b*.0722; z = (r*.0193 + g*.1192 + b*.9505) / 1.08883
    g3 = lambda t: t ** (1/3) if t > .008856 else 7.787*t + 16/116
    fx, fy, fz = g3(x), g3(y), g3(z)
    return (116*fy - 16, 500*(fx - fy), 200*(fy - fz))

class Matcher:
    def __init__(self, exclude=()):
        self.plab = {k: lab(v) for k, v in PAL.items() if k not in exclude}
        self.cache = {}
    def __call__(self, rgb):
        if rgb not in self.cache:
            L = lab(rgb)
            self.cache[rgb] = "minecraft:" + min(self.plab, key=lambda k: sum((a-b)**2 for a, b in zip(self.plab[k], L)))
        return self.cache[rgb]

# ---------------------------------------------------------------- skin geometry
# model frame (pixels): a = across, 0 = figure's RIGHT side; b = up, 0 = soles; c = depth, 0 = front (face)
def parts(slim, legacy):
    aw = 3 if slim else 4
    p = [
     # name, a0, b0, c0, w, h, d, inner uv, outer uv (None = no overlay), skip bottom shell
     ("head", 4, 24, 0, 8, 8, 8, (0, 0), (32, 0), False),
     ("body", 4, 12, 2, 8, 12, 4, (16, 16), None if legacy else (16, 32), True),
     ("rarm", 4 - aw, 12, 2, aw, 12, 4, (40, 16), None if legacy else (40, 32), False),
     ("rleg", 4, 0, 2, 4, 12, 4, (0, 16), None if legacy else (0, 32), True),
    ]
    if legacy:   # 64x32 skins: left limbs mirror the right ones
        p += [("larm", 12, 12, 2, aw, 12, 4, (40, 16), None, False, True),
              ("lleg", 8, 0, 2, 4, 12, 4, (0, 16), None, True, True)]
    else:
        p += [("larm", 12, 12, 2, aw, 12, 4, (32, 48), (48, 48), False),
              ("lleg", 8, 0, 2, 4, 12, 4, (16, 48), (0, 48), True)]
    return [x if len(x) == 11 else x + (False,) for x in p]

ORDER = ["front", "back", "right", "left", "top", "bottom"]

def face_uv(uv, w, h, d, face, i, j, mirror):
    u, v = uv
    if mirror:  # legacy left limb: mirror across, swap side faces
        if face in ("front", "back", "top", "bottom"): i = w - 1 - i
        face = {"right": "left", "left": "right"}.get(face, face)
        if face in ("right", "left"): i = d - 1 - i
    if face == "front":  return u+d+i,           v+d+(h-1-j)   # i: right->left
    if face == "back":   return u+2*d+w+(w-1-i), v+d+(h-1-j)
    if face == "right":  return u+(d-1-i),       v+d+(h-1-j)   # i: front->back
    if face == "left":   return u+d+w+i,         v+d+(h-1-j)
    if face == "top":    return u+d+i,           v+(d-1-j)     # j: front->back
    return u+d+w+i, v+j                                        # bottom

def faces_of(x, y, z, lo, hi):
    fs = []
    if z == lo[2]: fs.append("front")
    if z == hi[2]: fs.append("back")
    if x == lo[0]: fs.append("right")
    if x == hi[0]: fs.append("left")
    if y == hi[1]: fs.append("top")
    if y == lo[1]: fs.append("bottom")
    return fs

def build_model(im, S, slim, legacy, match, core, hollow):
    """Return {(a,b,c): state} in block units of the model frame."""
    model = {}
    def pix(uv, w, h, d, W, H, D, x, y, z, face, mirror):
        cx, cy, cz = min(max(x, 0), W-1), min(max(y, 0), H-1), min(max(z, 0), D-1)
        if face in ("front", "back"): i, j = cx//S, cy//S
        elif face in ("right", "left"): i, j = cz//S, cy//S
        else: i, j = cx//S, cz//S
        return im.getpixel(face_uv(uv, w, h, d, face, i, j, mirror))
    P = parts(slim, legacy)
    # overlay shells first, inner boxes overwrite them where they touch
    for name, a0, b0, c0, w, h, d, iuv, ouv, skipb, mirror in P:
        if ouv is None: continue
        W, H, D = w*S, h*S, d*S
        for x in range(-1, W+1):
            for y in range(-1, H+1):
                for z in range(-1, D+1):
                    if 0 <= x < W and 0 <= y < H and 0 <= z < D: continue
                    if skipb and y == -1: continue
                    fs = sorted(faces_of(x, y, z, (-1, -1, -1), (W, H, D)), key=ORDER.index)
                    p = pix(ouv, w, h, d, W, H, D, x, y, z, fs[0], mirror)
                    if p[3] < 128: continue
                    model[(a0*S + x, b0*S + y, c0*S + z)] = match(p[:3])
    for name, a0, b0, c0, w, h, d, iuv, ouv, skipb, mirror in P:
        W, H, D = w*S, h*S, d*S
        for x in range(W):
            for y in range(H):
                for z in range(D):
                    fs = faces_of(x, y, z, (0, 0, 0), (W-1, H-1, D-1))
                    key = (a0*S + x, b0*S + y, c0*S + z)
                    if not fs:
                        if not hollow: model[key] = "minecraft:" + core
                        continue
                    fs.sort(key=ORDER.index)
                    p = pix(iuv, w, h, d, W, H, D, x, y, z, fs[0], mirror)
                    model[key] = match(p[:3]) if p[3] >= 128 else "minecraft:" + core
    return model

# ---------------------------------------------------------------- placement
FACING = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}

def to_world(model, S, center, ground, facing, pedestal):
    fx, fz = FACING[facing]
    rx, rz = -fz, fx                     # figure's right-hand direction
    feet_y = ground + 1 + pedestal
    a_mid, c_mid = (16*S - 1) // 2, (8*S - 1) // 2
    world = {}
    for (a, b, c), st in model.items():
        da, dc = a - a_mid, c - c_mid
        # +a goes to the figure's left (-r), +c goes backwards (-f)
        x = center[0] - da*rx - dc*fx
        z = center[1] - da*rz - dc*fz
        world[(x, feet_y + b, z)] = st
    return world

def add_pedestal(world, ground, height, margin=3):
    if height <= 0: return {}
    xs = [k[0] for k in world]; zs = [k[2] for k in world]
    x0, x1, z0, z1 = min(xs) - margin, max(xs) + margin, min(zs) - margin, max(zs) + margin
    ped = {}
    for x in range(x0 - 1, x1 + 2):
        for z in range(z0 - 1, z1 + 2):
            ped[(x, ground + 1, z)] = "minecraft:stone_bricks"
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            for y in range(ground + 2, ground + height):
                ped[(x, y, z)] = "minecraft:polished_andesite"
            rim = x in (x0, x1) or z in (z0, z1)
            ped[(x, ground + height, z)] = "minecraft:chiseled_stone_bricks" if rim else "minecraft:smooth_stone"
    for x, z in [(x0, z0), (x0, z1), (x1, z0), (x1, z1)]:
        ped[(x, ground + height + 1, z)] = "minecraft:lantern[hanging=false]"
    return ped

# ---------------------------------------------------------------- preview
def render_preview(model, S, path):
    """Front view (as seen by someone standing in front) + right-side view, from the model frame."""
    col = {**{"minecraft:" + k: v for k, v in PAL.items()}, **{"minecraft:" + k: v for k, v in EXTRA_PREVIEW.items()}}
    A = [k[0] for k in model]; B = [k[1] for k in model]; C = [k[2] for k in model]
    amin, amax, bmin, bmax, cmin, cmax = min(A), max(A), min(B), max(B), min(C), max(C)
    Wf, H, Ws = amax - amin + 1, bmax - bmin + 1, cmax - cmin + 1
    front, side = {}, {}
    for (a, b, c), st in model.items():
        if (a, b) not in front or c < front[(a, b)][0]: front[(a, b)] = (c, st)
        if (c, b) not in side or a < side[(c, b)][0]: side[(c, b)] = (a, st)
    sky = (200, 230, 255)
    img = Image.new("RGB", (Wf + Ws + 4, H), (255, 255, 255))
    f = Image.new("RGB", (Wf, H), sky); s = Image.new("RGB", (Ws, H), sky)
    for (a, b), (_, st) in front.items():   # viewer faces the figure: figure's right appears on viewer's LEFT
        f.putpixel((a - amin, bmax - b), col.get(st, (255, 0, 255)))
    for (c, b), (_, st) in side.items():    # looking at figure's right side: front on the RIGHT of image
        s.putpixel((cmax - c, bmax - b), col.get(st, (255, 0, 255)))
    img.paste(f, (0, 0)); img.paste(s, (Wf + 4, 0))
    k = max(1, 600 // H)
    img.resize((img.width * k, img.height * k), Image.NEAREST).save(path)

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skin", required=True)
    ap.add_argument("--center", nargs=2, type=int, required=True, metavar=("X", "Z"), help="statue centre column")
    ap.add_argument("--ground", type=int, required=True, help="y of the ground surface block")
    ap.add_argument("--facing", choices=list(FACING), required=True, help="direction the statue's face looks")
    ap.add_argument("--scale", type=int, default=3)
    ap.add_argument("--pedestal", type=int, default=4, help="pedestal height in blocks, 0 = none")
    ap.add_argument("--slim", choices=["auto", "yes", "no"], default="auto", help="3px (Alex) arms")
    ap.add_argument("--core", default="stone", help="hidden interior block")
    ap.add_argument("--hollow", action="store_true", help="leave the interior empty (fewer blocks)")
    ap.add_argument("--exclude", default="", help="comma list of palette blocks to never use")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    workdir = tempfile.mkdtemp(prefix="skin_")
    png, variant = fetch_skin(a.skin, workdir)
    im = Image.open(png).convert("RGBA")
    if im.size not in ((64, 64), (64, 32)):
        sys.exit(f"Unexpected skin size {im.size}; only 64x64 / 64x32 supported (HD skins: downscale first).")
    legacy = im.size == (64, 32)
    if a.slim == "auto":
        slim = variant == "slim" if variant else (not legacy and im.getpixel((54, 20))[3] == 0)
    else:
        slim = a.slim == "yes"

    match = Matcher(exclude={e.strip() for e in a.exclude.split(",") if e.strip()})
    model = build_model(im, a.scale, slim, legacy, match, a.core, a.hollow)
    world = to_world(model, a.scale, a.center, a.ground, a.facing, a.pedestal)
    out = add_pedestal(world, a.ground, a.pedestal)
    out.update(world)

    blocks = [{"pos": list(k), "state": v} for k, v in sorted(out.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))]
    with open(a.out, "w") as f:
        json.dump(blocks, f, separators=(",", ":"))
    prev = os.path.splitext(a.out)[0] + ".preview.png"
    render_preview(model, a.scale, prev)

    xs = [k[0] for k in out]; ys = [k[1] for k in out]; zs = [k[2] for k in out]
    print(f"skin: {png}  size={im.size} slim={slim} legacy={legacy}")
    print(f"blocks: {len(blocks)}  bbox X {min(xs)}..{max(xs)}  Y {min(ys)}..{max(ys)}  Z {min(zs)}..{max(zs)}")
    print(f"facing {a.facing}, scale {a.scale}, height {max(ys) - a.ground} above ground")
    print("colour map:", {"#%02x%02x%02x" % k: v.replace("minecraft:", "") for k, v in match.cache.items()})
    print("top blocks:", Counter(world.values()).most_common(8))
    print("preview:", prev)
    print("out:", a.out)

if __name__ == "__main__":
    main()
