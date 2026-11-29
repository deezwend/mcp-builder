import json, random, sys, urllib.request
from PIL import Image
tex = Image.open('jar/normal.png').convert('RGBA')
S, N = 8, 14*8
X0, Y0, Z0 = -7139303, 139, 28663573          # body NW bottom corner; front looks north

def shade(c, x, y, z):
    r, g, b = c
    if max(c) - min(c) <= 6 and r > 100:       # lock metal
        return 'white_concrete' if r > 180 else 'light_gray_wool' if r > 140 else 'light_gray_concrete'
    if r >= 155: return 'yellow_terracotta'
    if r >= 138:                              # middle wood tone: 2x2 mix
        k = (x + z + (y*3) % 5) // 5
        return 'yellow_terracotta' if random.Random(k*1000003 + y*9176).random() < .55 else 'stripped_spruce_log'   # short grain streaks
    if r >= 110: return 'stripped_spruce_log'
    if r >= 80:  return 'brown_concrete'
    if r >= 62 and r - b >= 35: return 'stripped_dark_oak_log'
    if r >= 34:  return 'gray_terracotta'
    return 'black_terracotta'

def side(u0, u, py):                           # strips are stored upside down
    return tex.getpixel((u0 + u, (33 + py) if py < 9 else (14 + py - 9)))[:3]

G = {}
def put(x, y, z, c):
    s = shade(c, x, y, z)
    axis = '[axis=y]' if 'log' in s else ''
    G[(X0+x, Y0+y, Z0+z)] = 'minecraft:' + s + axis

L = N - 1
for a in range(N):
    for y in range(N):
        pa, py = a//S, y//S
        put(0, y, a, side(0, pa, py))          # west
        put(L, y, a, side(28, 13-pa, py))      # east
        put(a, y, L, side(14, pa, py))         # back (south)
        put(a, y, 0, side(42, 13-pa, py))      # front (north), viewer's left = +x
for x in range(N):
    for z in range(N):
        put(x, L, z, tex.getpixel((28 + x//S, z//S))[:3])          # lid top
        lamp = x % 10 == 5 and z % 10 == 5     # hidden floor lights so mobs cannot spawn inside
        G[(X0+x, Y0, Z0+z)] = 'minecraft:shroomlight' if lamp else (
            G[(X0+x, Y0, Z0+z)] if x in (0, L) or z in (0, L) else 'minecraft:spruce_planks')

# lock: 2 x 4 x 1 pixels, sticking out 8 blocks in front, covering model rows 7..10
W, H = 2*S, 4*S
for lx in range(W):
    for ly in range(H):
        for lz in range(-S, 0):
            x, y = 6*S + lx, 7*S + ly
            fx, fy, fz = lx in (0, W-1), ly in (0, H-1), lz == -S
            if not (fx or fy or fz): continue
            if fz:   p = (1 + (W-1-lx)//S, 1 + ly//S)
            elif fx: p = (0 if lx == 0 else 3, 1 + ly//S)
            else:    p = (1 + lx//S + (2 if ly == 0 else 0), 0)
            put(x, y, lz, tex.getpixel(p)[:3])

print('blocks', len(G))
# offline front preview
COL = dict(yellow_terracotta=(186,133,35), stripped_spruce_log=(115,89,52), brown_concrete=(96,59,31),
 stripped_dark_oak_log=(72,56,36), gray_terracotta=(57,42,35), black_terracotta=(37,22,16),
 white_concrete=(207,213,214), light_gray_wool=(142,142,134), light_gray_concrete=(125,125,115))
im = Image.new('RGB', (N, N))
for x in range(N):
    for y in range(N):
        z = -S if (X0+x, Y0+y, Z0-S) in G else 0
        n = G[(X0+x, Y0+y, Z0+z)].split(':')[1].split('[')[0]
        im.putpixel((N-1-x, N-1-y), COL.get(n, (200,0,200)))
im.resize((N*5, N*5), 0).save('front.png')

if 'send' in sys.argv:
    def rpc(name, args):
        d = json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}}).encode()
        with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:25590/mcp', data=d, headers={'Content-Type':'application/json'}), timeout=900) as r:
            o = json.loads(r.read())
        return o.get('error') or o['result']['content'][0].get('text', '')
    info = json.loads(rpc('get_player_info', {}))
    assert info.get('dimension') == 'minecraft:overworld', info
    blocks = [[*p, s] for p, s in sorted(G.items(), key=lambda k: (k[0][1], k[0][2], k[0][0]))]
    assert len(blocks) < 100000
    print(rpc('place_blocks', {'blocks': blocks, 'replace_filter': ['#minecraft:replaceable', 'minecraft:air'], 'auto_connect': False})[:1500])
