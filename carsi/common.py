# Shared helpers for the shops beside the NEXUS cafe.
# Every shop has a local frame: x 0..16 (east), z 0..20 (south, front wall at z=0), y 0 = floor (world 138).
# The viewer stands north of the street looking south, so +x is on the viewer's LEFT.
import json, math, urllib.request

URL = "http://127.0.0.1:25590/mcp"
CAFE_X, OY, OZ = -7139255, 138, 28663480


def rpc(name, args, timeout=600):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read().decode())
    return o.get("error") or o["result"]["content"][0].get("text", "")


def num(v):
    s = ("%.3f" % v).rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return s + "f"


DIR = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


class Shop:
    def __init__(self, tag, dx):
        self.tag, self.ox = tag, CAFE_X + dx
        self.dx = dx
        self.G, self.LATE = {}, {}
        self.CMDS, self.BOXES, self.TEXTS, self.AFTER = [], [], [], []

    # ---------------- blocks ----------------
    def put(self, x, y, z, s):
        self.LATE.pop((x, y, z), None)
        self.G[(x, y, z)] = "minecraft:" + s

    def late(self, x, y, z, s):
        """blocks that need a neighbour: sent in the second pass"""
        self.G.pop((x, y, z), None)
        self.LATE[(x, y, z)] = "minecraft:" + s

    def box(self, x0, x1, y0, y1, z0, z1, s, late=False):
        f = self.late if late else self.put
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for z in range(z0, z1 + 1):
                    f(x, y, z, s() if callable(s) else s)

    def clear(self, x, y, z):
        self.G.pop((x, y, z), None)
        self.LATE.pop((x, y, z), None)

    def get(self, x, y, z):
        return self.G.get((x, y, z)) or self.LATE.get((x, y, z))

    def stair(self, x, y, z, m, facing, half="bottom"):
        self.late(x, y, z, "%s_stairs[facing=%s,half=%s]" % (m, facing, half))

    def door(self, x, z, kind, facing="south", hinge="left", y=1):
        for k, half in enumerate(("lower", "upper")):
            self.late(x, y + k, z, "%s_door[facing=%s,half=%s,hinge=%s]" % (kind, facing, half, hinge))

    # ---------------- display entities ----------------
    def _pos(self, cx, y, cz):
        return "%.2f %.2f %.2f" % (self.ox + cx, OY + y, OZ + cz)

    def disp(self, state, cx, y, cz, sx, sy, sz, ry=0, glow=False):
        """box centred on (cx,cz), bottom at y; ry = yaw rotation in degrees"""
        a = math.radians(ry)
        c, s = math.cos(a), math.sin(a)
        tx = -(c * sx + s * sz) / 2
        tz = -(-s * sx + c * sz) / 2
        m = [c * sx, 0, s * sz, tx, 0, sy, 0, 0, -s * sx, 0, c * sz, tz, 0, 0, 0, 1]
        self.CMDS.append('minecraft:summon block_display %s {Tags:["%s"],%sblock_state:"%s",transformation:[%s]}'
                         % (self._pos(cx, y, cz), self.tag,
                            "brightness:{sky:15,block:15}," if glow else "", state,
                            ",".join(num(v) for v in m)))
        ex = abs(c) * sx + abs(s) * sz
        ez = abs(s) * sx + abs(c) * sz
        self.BOXES.append((state, cx - ex / 2, y, cz - ez / 2, cx + ex / 2, y + sy, cz + ez / 2))

    def rel(self, state, cx, y, cz, face, u, v, yy, w, h, d, glow=False):
        """box relative to something that looks toward `face`:
        u = sideways, v = toward the front, w = width, d = depth"""
        fx, fz = DIR[face]
        if fz:
            self.disp(state, cx + u, y + yy, cz + v * fz, w, h, d, glow=glow)
        else:
            self.disp(state, cx + v * fx, y + yy, cz + u, d, h, w, glow=glow)

    def item(self, name, x, y, z, s=0.5, flat=True, ry=0):
        a = math.radians(ry)
        c, sn = math.cos(a), math.sin(a)
        if flat:     # lie on a surface
            m = [c * s, sn * s, 0, 0, 0, 0, -s, 0, -sn * s, c * s, 0, 0, 0, 0, 0, 1]
        else:        # stand upright
            m = [c * s, 0, sn * s, 0, 0, s, 0, 0, -sn * s, 0, c * s, 0, 0, 0, 0, 1]
        self.CMDS.append('minecraft:summon item_display %s {Tags:["%s"],item:{id:"%s"},transformation:[%s]}'
                         % (self._pos(x, y, z), self.tag, name, ",".join(num(v) for v in m)))
        h = 0.04 if flat else s * 0.8
        self.BOXES.append(("item:" + name, x - s * .3, y if flat else y - s * .4, z - s * .3,
                           x + s * .3, (y + h) if flat else y + s * .4, z + s * .3))

    def text(self, msg, cx, y, cz, scale, color, face="north", bg=0, width=600):
        assert '"' not in msg and "\\" not in msg, msg
        yaw = {"north": 180, "south": 0, "west": 90, "east": -90}[face]
        f = num(scale)
        head = 'minecraft:summon text_display %s {Tags:["%s"],Rotation:[%df,0f],background:%d,' % (
            self._pos(cx, y, cz), self.tag, yaw, bg)
        tail = 'text:{text:"%s",color:"%s",bold:true},transformation:[%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,1f]}' % (
            msg, color, f, f, f)
        long_cmd = head + "line_width:%d," % width + tail
        if len(long_cmd) <= 256:
            self.CMDS.append(long_cmd)
        else:
            self.CMDS.append(head + tail)
            self.AFTER.append("minecraft:data merge entity @e[tag=%s,type=text_display,x=%.2f,y=%.2f,z=%.2f,"
                              "distance=..0.05,limit=1] {line_width:%d}"
                              % (self.tag, self.ox + cx, OY + y, OZ + cz, width))
        self.TEXTS.append((msg, cx, y, cz, scale, color, face))

    # ---------------- people made of display boxes ----------------
    def person(self, cx, cz, face, shirt, pants="black_concrete", skin="terracotta", hair="black_concrete",
               apron=None, hat=None, glasses=False, y=1.0):
        r = lambda m, u, v, yy, w, h, d: self.rel(m, cx, y, cz, face, u, v, yy, w, h, d)
        for u in (-0.13, 0.13):
            r(pants, u, 0, 0, .22, .72, .22)
            r("brown_concrete", u, .04, 0, .23, .09, .3)
        r(shirt, 0, 0, .72, .54, .7, .28)
        for u in (-0.37, 0.37):
            r(shirt, u, 0, .92, .18, .48, .2)
            r(skin, u, 0, .76, .15, .17, .17)
        r(skin, 0, 0, 1.42, .44, .44, .42)
        for u in (-0.1, 0.1):
            r("white_concrete", u, .215, 1.66, .09, .055, .012)
            r("black_concrete", u, .224, 1.66, .04, .055, .008)
        r("brown_terracotta", 0, .218, 1.52, .16, .03, .01)
        r(hair, 0, -.02, 1.82, .48, .09, .46)
        r(hair, 0, -.215, 1.56, .46, .28, .05)
        if apron:
            r(apron, 0, .155, .45, .46, .78, .03)
        if hat:
            r(hat, 0, 0, 1.9, .4, .2, .38)
            r(hat, 0, 0, 2.08, .5, .2, .46)
        if glasses:
            for u in (-0.1, 0.1):
                r("black_concrete", u, .226, 1.725, .14, .018, .012)
                r("black_concrete", u, .226, 1.63, .14, .018, .012)
            r("black_concrete", 0, .226, 1.69, .06, .018, .012)


def send_commands(cmds, ok_words, label, say=print):
    """send in small guarded batches; stop on the first failure or if the player leaves the overworld"""
    from concurrent.futures import ThreadPoolExecutor
    for c in cmds:
        assert c.isprintable() and "§" not in c and len(c) <= 256, "forbidden command: %r" % c
    ok = lambda r: any(w in str(r) for w in ok_words)
    done = 0
    with ThreadPoolExecutor(6) as ex:
        for i in range(0, len(cmds), 24):
            info = json.loads(rpc("get_player_info", {}))
            if info.get("dimension") != "minecraft:overworld":
                say("STOPPED %s: player is in %s" % (label, info.get("dimension")))
                return done, False
            batch = cmds[i:i + 24]
            res = list(ex.map(lambda c: rpc("run_command", {"command": c}), batch))
            done += sum(map(ok, res))
            bad = [(c, r) for c, r in zip(batch, res) if not ok(r)]
            if bad:
                say("STOPPED %s: %s => %s" % (label, bad[0][0][:150], str(bad[0][1])[:300]))
                return done, False
    return done, True


# ---------------- offline preview ----------------
COLORS = [
    ("white", (232, 234, 235)), ("light_gray", (155, 155, 148)), ("gray", (70, 74, 78)), ("black", (22, 23, 27)),
    ("light_blue", (60, 170, 215)), ("cyan", (22, 135, 145)), ("blue", (48, 52, 150)), ("lime", (112, 190, 30)),
    ("green", (80, 105, 35)), ("yellow", (242, 195, 40)), ("orange", (232, 105, 8)), ("magenta", (180, 62, 170)),
    ("purple", (115, 36, 165)), ("pink", (232, 135, 165)), ("red_nether", (75, 12, 14)), ("red", (150, 36, 36)),
    ("brown_terracotta", (80, 52, 37)), ("brown", (105, 65, 33)), ("quartz", (236, 232, 224)),
    ("calcite", (220, 222, 215)), ("sea_lantern", (200, 230, 220)), ("shroomlight", (245, 165, 80)),
    ("froglight", (225, 245, 215)), ("glass", (165, 210, 225)), ("dark_oak", (66, 43, 20)),
    ("spruce", (115, 85, 50)), ("birch", (195, 180, 125)), ("oak", (165, 132, 80)), ("jungle", (160, 115, 80)),
    ("bookshelf", (150, 105, 65)), ("book", (140, 80, 40)), ("barrel", (130, 95, 55)), ("brick", (150, 90, 75)),
    ("sandstone", (218, 205, 160)), ("terracotta", (152, 94, 68)), ("deepslate", (60, 60, 65)),
    ("andesite", (132, 135, 134)), ("granite", (150, 103, 86)), ("stone", (122, 122, 122)),
    ("iron", (215, 215, 215)), ("gold", (245, 208, 70)), ("leaves", (60, 110, 40)), ("moss", (90, 110, 45)),
    ("grass", (110, 150, 65)), ("snow", (245, 250, 250)), ("honey", (225, 150, 35)), ("bone", (225, 220, 195)),
    ("crimson", (110, 50, 75)), ("warped", (40, 110, 105)), ("magma", (160, 70, 25)), ("mud", (60, 55, 60)),
    ("prismarine", (55, 100, 85)), ("lantern", (230, 180, 90)), ("candle", (230, 200, 140)),
    ("cauldron", (72, 72, 74)), ("furnace", (110, 110, 110)), ("smoker", (95, 85, 70)), ("azalea", (95, 130, 45)),
]


def colour(state):
    n = state.replace("minecraft:", "").split("[")[0]
    for k, c in COLORS:
        if k in n:
            return c
    return (170, 120, 170)


def block_boxes(shop):
    out = []
    for d in (shop.G, shop.LATE):
        for (x, y, z), s in d.items():
            n = s.split("[")[0]
            if n.endswith(":air"):
                continue
            x0, y0, z0, x1, y1, z1 = x, y, z, x + 1, y + 1, z + 1
            if "slab" in n:
                if "type=top" in s:
                    y0 += .5
                elif "type=double" not in s:
                    y1 -= .5
            elif "stairs" in n:
                out.append((s, x0, y, z0, x1, y + .5, z1))
                fx, fz = DIR[s.split("facing=")[1].split(",")[0].rstrip("]")]
                out.append((s, x + (.5 if fx > 0 else 0), y + .5, z + (.5 if fz > 0 else 0),
                            x + (.5 if fx < 0 else 1), y + 1, z + (.5 if fz < 0 else 1)))
                continue
            elif "carpet" in n or "pressure_plate" in n:
                y1 = y + .08
            elif n.endswith("_pane") or "iron_bars" in n or "fence" in n or n.endswith("_wall") or "rod" in n:
                x0, x1, z0, z1 = x + .4, x + .6, z + .4, z + .6
                if "pane" in n or "bars" in n:
                    row = any(shop.get(x + i, y, z) for i in (-1, 1))
                    if row:
                        x0, x1 = x, x + 1
                    else:
                        z0, z1 = z, z + 1
            elif any(k in n for k in ("lantern", "candle", "potted", "flower_pot", "brewing", "chain")) and \
                    not any(k in n for k in ("sea_lantern", "jack")):
                x0, x1, z0, z1, y1 = x + .3, x + .7, z + .3, z + .7, y + .6
            out.append((s, x0, y0, z0, x1, y1, z1))
    return out


def render(boxes, path, scale=34, angle=48, cut=None):
    """view from the north, tilted down by `angle`; cut(box) -> False drops a box"""
    from PIL import Image, ImageDraw
    if cut:
        boxes = [b for b in boxes if cut(b)]
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    sx = lambda x: -x * scale
    sy = lambda y, z: -(y * ca + z * sa) * scale
    xs = [sx(b[1]) for b in boxes] + [sx(b[4]) for b in boxes]
    ys = [sy(b[5], b[6]) for b in boxes] + [sy(b[2], b[3]) for b in boxes]
    mx, my = min(xs) - 10, min(ys) - 10
    img = Image.new("RGB", (int(max(xs) - mx + 10), int(max(ys) - my + 10)), (135, 180, 230))
    dr = ImageDraw.Draw(img, "RGBA")
    # split long faces into the painter order: far first, low first
    for s, x0, y0, z0, x1, y1, z1 in sorted(boxes, key=lambda b: -((b[3] + b[6]) / 2 * ca - (b[2] + b[5]) / 2 * sa)):
        r, g, b = colour(s)
        a = 90 if "glass" in s else 255
        top = [sx(x1) - mx, sy(y1, z1) - my, sx(x0) - mx, sy(y1, z0) - my]
        front = [sx(x1) - mx, sy(y1, z0) - my, sx(x0) - mx, sy(y0, z0) - my]
        dr.rectangle(front, fill=(int(r * .75), int(g * .75), int(b * .75), a), outline=(0, 0, 0, 45))
        dr.rectangle(top, fill=(r, g, b, a), outline=(0, 0, 0, 45))
    img.save(path)
    return img.size
