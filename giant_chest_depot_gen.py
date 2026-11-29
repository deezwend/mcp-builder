# Warehouse inside the giant chest. Modes: (none) = checks + preview, blocks, deco.
# Local frame = chest frame: interior x/z 1..110, y 0..110; world = (X0+x, Y0+y, Z0+z).
import json, sys, urllib.request
from collections import deque, Counter

X0, Y0, Z0 = -7139303, 139, 28663573
TAG = 'dsdepo'
SOLID, SOFT, LAMP, SCAF = {}, {}, {}, []   # pass 1, pass 2 (fence/carpet/chain), pass 3 (lanterns)
CMDS = []


def put(d, x, y, z, s):
    assert 1 <= x <= 110 and 1 <= z <= 110 and 0 <= y <= 110, (x, y, z)
    for o in (SOLID, SOFT, LAMP):
        o.pop((x, y, z), None)
    d[(x, y, z)] = 'minecraft:' + s


def box(x0, x1, y0, y1, z0, z1, s, d=SOLID):
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                put(d, x, y, z, s)


LEVELS = [14 * k for k in range(8)]
A0, A1 = 39, 72                                   # open atrium
SC = [(x, z) for x in (36, 37, 74, 75) for z in (36, 37, 74, 75)]   # four 2x2 scaffolding lifts
RACK_Z = [14, 30, 46, 64, 80, 96]
GRID = [5, 14, 23, 33, 43, 51, 60, 68, 78, 88, 97, 106]
LOG = 'stripped_dark_oak_log[axis=y]'
GLOW = 'ochre_froglight[axis=y]'

FLOORS = [   # title, colour, text colour, 12 x label:icon
    ('YAPI BLOKLARI', 'light_gray', '#E0E0E0', 'Taş:stone Kırıktaş:cobblestone Arduvaz:cobbled_deepslate Tuğla:bricks Kum:sand Toprak:dirt Cam:glass Beton:white_concrete Terakota:terracotta Yün:white_wool Kuvars:quartz_block Mercan:prismarine'),
    ('AHŞAP VE DOĞA', 'green', '#7CE05A', 'Meşe:oak_log Ladin:spruce_log Huş:birch_log Orman:jungle_log Akasya:acacia_log Koyu_Meşe:dark_oak_log Kiraz:cherry_log Mangrov:mangrove_log Fidan:oak_sapling Çiçek:poppy Bambu:bamboo Yaprak:oak_leaves'),
    ('MADENLER', 'cyan', '#55E6E6', 'Kömür:coal Demir:iron_ingot Bakır:copper_ingot Altın:gold_ingot Elmas:diamond Zümrüt:emerald Lapis:lapis_lazuli Netherit:netherite_ingot Kuvars:quartz Ametist:amethyst_shard Cevher:raw_iron Obsidyen:obsidian'),
    ('TARIM VE YEMEK', 'yellow', '#FFE24A', 'Buğday:wheat Ekmek:bread Havuç:carrot Patates:potato Et:cooked_beef Balık:cooked_cod Elma:apple Tohum:wheat_seeds Karpuz:melon_slice Balkabağı:pumpkin Şeker:sugar_cane Yumurta:egg'),
    ('REDSTONE', 'red', '#FF5A4A', 'Redstone:redstone Meşale:redstone_torch Yineleyici:repeater Kıyaslayıcı:comparator Piston:piston Gözlemci:observer Huni:hopper Ray:rail Vagon:minecart Fırlatıcı:dispenser Lamba:redstone_lamp TNT:tnt'),
    ('SİLAH VE ALET', 'blue', '#6E9BFF', 'Kılıç:diamond_sword Kazma:diamond_pickaxe Balta:iron_axe Kürek:iron_shovel Çapa:iron_hoe Yay:bow Ok:arrow Zırh:iron_chestplate Miğfer:diamond_helmet Kalkan:shield Olta:fishing_rod Elytra:elytra'),
    ('BÜYÜ VE İKSİR', 'purple', '#C77DFF', 'Kitap:enchanted_book İksir:potion Şişe:glass_bottle Blaze:blaze_rod İnci:ender_pearl Gözyaşı:ghast_tear Siğil:nether_wart Barut:gunpowder Balçık:slime_ball Kemik:bone İplik:string Tecrübe:experience_bottle'),
    ('HAZİNE', 'orange', '#FFAA22', 'Totem:totem_of_undying Yıldız:nether_star Plak:music_disc_cat Kafa:dragon_head Ejderha:dragon_egg Mızrak:trident Kalp:heart_of_the_sea Kabuk:shulker_shell Tablo:painting Eyer:saddle İsimlik:name_tag Nadir:enchanted_golden_apple'),
]


def num(v):
    return ('%.3f' % v).rstrip('0').rstrip('.') + 'f'


def at(x, y, z):
    return '%.2f %.2f %.2f' % (X0 + x, Y0 + y, Z0 + z)


YAW = dict(north=180, south=0, west=90, east=-90)


def text(msg, x, y, z, sc, col, face):
    f = num(sc)
    c = ('minecraft:summon text_display %s {Tags:["%s"],Rotation:[%df,0f],background:0,line_width:600,'
         'text:{text:"%s",color:"%s",bold:true},transformation:[%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,1f]}') % (
        at(x, y, z), TAG, YAW[face], msg, col, f, f, f)
    if len(c) > 256:
        c = c.replace('line_width:600,', '')
    CMDS.append(c)


def icon(item, x, y, z, sc, face):
    f = num(sc)
    CMDS.append('minecraft:summon item_display %s {Tags:["%s"],Rotation:[%df,0f],item:{id:"%s"},'
                'transformation:[%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,.1f,0f,0f,0f,0f,1f]}'
                % (at(x, y, z), TAG, YAW[face], item, f, f))


for k, L in enumerate(LEVELS):
    title, colr, tcol, racks = FLOORS[k]
    # floor plate
    for x in range(1, 111):
        for z in range(1, 111):
            if k and A0 <= x <= A1 and A0 <= z <= A1:
                continue
            if k and (x, z) in SC:
                continue
            m = 'spruce_planks'
            if 34 <= x <= 77 and 34 <= z <= 77:
                m = 'dark_oak_planks'
            if x in (1, 110) or z in (1, 110):
                m = 'dark_oak_planks'
            if (x in (33, 78) and 33 <= z <= 78) or (z in (33, 78) and 33 <= x <= 78):
                m = colr + '_concrete'
            if x in GRID and z in GRID:
                m = GLOW
            put(SOLID, x, L, z, m)
    # coloured walkway carpet around the atrium
    for x in range(34, 78):
        for z in range(34, 78):
            if max(abs(x - 55.5), abs(z - 55.5)) == 20.5 and (x, z) not in SC:
                put(SOFT, x, L + 1, z, colr + '_carpet')
    # atrium railing
    if k:
        for i in range(38, 74):
            for x, z in ((i, 38), (i, 73), (38, i), (73, i)):
                put(SOFT, x, L + 1, z, 'dark_oak_fence')
    # free-standing racks, 6 on each side
    for side, (xa, end, face) in enumerate(((8, 31, 'east'), (80, 80, 'west'))):
        for j, z in enumerate(RACK_Z):
            posts = (0, 8, 15, 23)
            for i in range(24):
                x = xa + i
                for dz, f in ((0, 'north'), (1, 'south')):
                    for h in (1, 2, 3):
                        put(SOLID, x, L + h, z + dz, LOG if i in posts else 'barrel[facing=%s]' % f)
                    put(SOLID, x, L + 4, z + dz, LOG if i in posts else 'dark_oak_slab[type=bottom]')
                    if i in posts:
                        put(LAMP, x, L + 5, z + dz, 'lantern[hanging=false]')
            # end panel toward the atrium: label + icon
            name, it = racks.split()[side * 6 + j].split(':')
            out = 1 if face == 'east' else -1
            px = end + 1.03 if face == 'east' else end - 0.03
            text(name.replace('_', ' '), px, L + 3.35, z + 1, .9, tcol, face)
            icon(it, px + .05 * out, L + 2.1, z + 1, 1.15, face)
    # double chests along the north and south walls, barrels on a shelf above
    for xa in (6, 79):
        for n in range(9):
            x = xa + 3 * n
            for z, f, kinds in ((1, 'south', ('right', 'left')), (110, 'north', ('left', 'right'))):
                for i in (0, 1):
                    put(SOLID, x + i, L + 1, z, 'chest[facing=%s,type=%s]' % (f, kinds[i]))
                    put(SOLID, x + i, L + 2, z, 'dark_oak_slab[type=top]')
                    put(SOLID, x + i, L + 3, z, 'barrel[facing=%s]' % f)
                for h in (1, 2, 3):
                    put(SOLID, x + 2, L + h, z, LOG)
        for z in (1, 110):
            for h in (1, 2, 3):
                put(SOLID, xa - 1, L + h, z, LOG)
    # floor name, readable from this floor and from across the atrium
    label = 'KAT %d - %s' % (k + 1, title)
    if k:
        for z, out, inn in ((38.5, 'north', 'south'), (73.5, 'south', 'north')):
            d = -.06 if out == 'north' else .06
            text(label, 56, L + 3.6, z + d, 4, tcol, out)
            text(label, 56, L + 3.6, z - d, 4, tcol, inn)
        for x, out, inn in ((38.5, 'west', 'east'), (73.5, 'east', 'west')):
            d = -.06 if out == 'west' else .06
            text(label, x + d, L + 3.6, 56, 4, tcol, out)
            text(label, x - d, L + 3.6, 56, 4, tcol, inn)
    else:
        text(label, 56, 7.5, 38.5, 4, tcol, 'north')
        text(label, 56, 7.5, 73.5, 4, tcol, 'south')

# wall pillars and atrium columns
for p in (1, 38, 73, 110):
    for y in range(1, 111):
        for q in (1, 110):
            put(SOLID, p, y, q, LOG)
for z in (22, 38, 56, 73, 89):
    for y in range(1, 111):
        for x in (1, 110):
            put(SOLID, x, y, z, LOG)
for x in (38, 73):
    for z in (38, 73):
        for y in range(1, 111):
            put(SOLID, x, y, z, GLOW if y % 14 == 5 else LOG)

# ground floor hub inside the atrium
for x in range(A0, A1 + 1):
    for z in range(A0, A1 + 1):
        r = max(abs(x - 55.5), abs(z - 55.5))
        m = {16.5: 'dark_oak_planks', 11.5: 'light_gray_concrete', 5.5: 'yellow_terracotta',
             4.5: 'black_concrete'}.get(r, 'polished_andesite')
        if x in GRID and z in GRID:
            m = GLOW
        put(SOLID, x, 0, z, m)
# central podium with the main chests
box(53, 58, 1, 1, 53, 58, 'polished_blackstone_slab[type=bottom]')
box(54, 57, 1, 1, 54, 57, 'polished_blackstone')
for x, t in ((55, 'right'), (56, 'left')):
    put(SOLID, x, 2, 55, 'chest[facing=north,type=%s]' % ('left' if x == 55 else 'right'))
    put(SOLID, x, 2, 56, 'chest[facing=south,type=%s]' % t)
for x in (54, 57):
    for z in (54, 57):
        put(LAMP, x, 2, z, 'lantern[hanging=false]')
text('ANA KASA', 56, 4.4, 55.9, 2, '#FFD24A', 'north')
text('ANA KASA', 56, 4.4, 56.1, 2, '#FFD24A', 'south')
# work stations
for z, f in ((43, 'south'), (68, 'north')):
    for x, s in ((44, 'crafting_table'), (45, 'crafting_table'), (46, 'stonecutter[facing=%s]' % f),
                 (47, 'smithing_table'), (48, 'cartography_table'), (49, 'loom[facing=%s]' % f), (50, 'fletching_table')):
        put(SOLID, x, 1, z, s)
    for x, m in zip(range(61, 68), ('furnace',) * 3 + ('blast_furnace',) * 2 + ('smoker',) * 2):
        put(SOLID, x, 1, z, '%s[facing=%s]' % (m, f))
for z in (51, 52, 59, 60):
    put(SOLID, 43, 1, z, 'ender_chest[facing=east]')
for z, s in ((50, 'anvil[facing=north]'), (52, 'grindstone[face=floor,facing=west]'), (54, 'brewing_stand'),
             (57, 'water_cauldron[level=3]'), (59, 'composter'), (61, 'lectern[facing=west]')):
    put(SOLID, 68, 1, z, s)
text('ATÖLYE', 47.5, 3.2, 43.5, 1.5, '#FFFFFF', 'south')
text('OCAKLAR', 64.5, 3.2, 43.5, 1.5, '#FF9040', 'south')

# three-tier chandelier hanging in the atrium
for y in range(46, 111):
    put(SOFT, 55, y, 55, 'iron_chain[axis=y]')
    put(SOFT, 56, y, 56, 'iron_chain[axis=y]')
for y, R in ((96, 9), (72, 7), (48, 5)):
    for x in range(55 - R, 57 + R):
        for z in range(55 - R, 57 + R):
            dist = ((x - 55.5) ** 2 + (z - 55.5) ** 2) ** .5
            if R - .6 < dist <= R + .4:
                put(SOLID, x, y, z, 'waxed_copper_block')
                put(LAMP, x, y - 1, z, 'lantern[hanging=true]')
                if (x + z) % 3 == 0:
                    put(SOLID, x, y + 1, z, GLOW)
    for i in range(55 - R + 1, 56 + R):
        for c in (55, 56):
            put(SOLID, i, y, c, 'waxed_cut_copper')
            put(SOLID, c, y, i, 'waxed_cut_copper')
    box(54, 57, y, y + 1, 54, 57, GLOW)

# treasure piles on the top floor
L = LEVELS[-1]
PILE = ('gold_block', 'raw_gold_block', 'gold_block', 'emerald_block', 'gold_block', 'diamond_block', 'raw_gold_block')
for cx, cz in ((55, 18), (56, 92), (55, 8), (56, 102)):
    for dx in range(-4, 5):
        for dz in range(-4, 5):
            h = 4 - int((dx * dx + dz * dz) ** .5 + ((dx * 7 + dz * 3) % 3) * .5)
            for y in range(1, h + 1):
                put(SOLID, cx + dx, L + y, cz + dz, PILE[(dx * 5 + dz * 11 + y * 3) % 7])

# lantern chains under every ceiling, over the aisles
for k, L in enumerate(LEVELS):
    top = L + 13 if k < 7 else 110
    for x in (19, 55, 92):
        for z in (8, 23, 38, 73, 88, 103):
            if x == 55 and z in (38, 73):
                continue
            for y in range(top - 3, top + 1):
                if (x, y, z) not in SOLID:
                    put(SOFT, x, y, z, 'iron_chain[axis=y]')
            put(LAMP, x, top - 4, z, 'lantern[hanging=true]')
    for x in (4, 107):
        for z in (30, 47, 64, 81):
            put(SOFT, x, top, z, 'iron_chain[axis=y]')
            put(LAMP, x, top - 1, z, 'lantern[hanging=true]')

for x, z in SC:
    for d in (SOLID, SOFT, LAMP):
        for y in range(1, 101):
            d.pop((x, y, z), None)
    SCAF.append((x, z))

# lanterns inside the hollow lock (local z<0), otherwise mobs could spawn in there
LOCK = {(x, 57, z): 'minecraft:lantern[hanging=false]' for x in (51, 55, 60) for z in (-6, -3)}


# ---------------- spawn-proof check ----------------
def short(s):
    return s.split(':')[1].split('[')[0]


def full(s):
    n = short(s)
    if n.endswith(('froglight',)):
        return True
    return not (n.endswith(('lantern', 'slab', 'fence', 'carpet', 'chain', 'chest', 'cauldron')) or
                n in ('anvil', 'lectern', 'stonecutter', 'grindstone', 'composter', 'brewing_stand'))


def light_check():
    cells = {**SOLID, **SOFT, **LAMP}
    light, q = {}, deque()
    for p, s in cells.items():
        if short(s).endswith(('lantern', 'froglight')):
            light[p] = 15
            q.append(p)
    while q:
        x, y, z = p = q.popleft()
        v = light[p] - 1
        if v <= 0:
            continue
        for a in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
            if 1 <= a[0] <= 110 and 1 <= a[2] <= 110 and 0 <= a[1] <= 110 and light.get(a, 0) < v:
                s = cells.get(a)
                if s is None or not full(s):
                    light[a] = v
                    q.append(a)
    return [(x, y + 1, z) for (x, y, z), s in cells.items()
            if full(s) and y <= 108 and (x, y + 1, z) not in cells and (x, y + 2, z) not in cells
            and light.get((x, y + 1, z), 0) == 0]


def render(path):
    """left: plan of floor 2, right: vertical cut through the middle looking south"""
    from PIL import Image, ImageDraw
    COL = dict(spruce_planks=(114, 84, 48), dark_oak_planks=(66, 43, 20), barrel=(165, 125, 70),
               stripped_dark_oak_log=(72, 56, 36), ochre_froglight=(250, 240, 180), chest=(200, 140, 30),
               lantern=(255, 150, 40), gold_block=(250, 215, 60), polished_andesite=(132, 134, 133),
               dark_oak_slab=(90, 62, 30), dark_oak_fence=(100, 70, 40), iron_chain=(90, 95, 110),
               waxed_copper_block=(195, 108, 80), waxed_cut_copper=(190, 106, 80), green_carpet=(80, 110, 30))
    cells = {**SOLID, **SOFT, **LAMP}
    col = lambda s: COL.get(short(s), (170, 160, 150))
    img = Image.new('RGB', (112 * 12 + 20, 112 * 6), (20, 20, 20))
    dr = ImageDraw.Draw(img)
    for x in range(1, 111):
        for z in range(1, 111):
            for y in range(19, 13, -1):
                if (x, y, z) in cells:
                    dr.rectangle([x * 6, z * 6, x * 6 + 5, z * 6 + 5], fill=col(cells[(x, y, z)]))
                    break
    ox = 112 * 6 + 20
    for x in range(1, 111):
        for y in range(111):
            for z in range(55, 111):
                if (x, y, z) in cells:
                    f = 1 - (z - 55) / 90
                    dr.rectangle([ox + (111 - x) * 6, (111 - y) * 6, ox + (111 - x) * 6 + 5, (111 - y) * 6 + 5],
                                 fill=tuple(int(v * f) for v in col(cells[(x, y, z)])))
                    break
    img.save(path)


# ---------------- extra chest rows that fill the empty floor area ----------------
def extra_chests(height=2):
    used = {**SOLID, **SOFT, **LAMP}
    out = {}

    def row_pair(L, z, posts, x0, x1):
        """two back-to-back rows of double chests from x0 to x1, with log posts"""
        for zz, face, kinds in ((z, 'north', ('left', 'right')), (z + 1, 'south', ('right', 'left'))):
            x = x0
            while x <= x1:
                if x in posts:
                    cells = [(x, 'minecraft:' + LOG)]
                else:
                    cells = [(x + i, 'minecraft:chest[facing=%s,type=%s]' % (face, kinds[i])) for i in (0, 1)]
                for h in range(1, height + 1):
                    group = [((cx, L + h, zz), s) for cx, s in cells]
                    if all(p not in used and (p[0], p[2]) not in SC for p, _ in group):   # never half a double chest
                        out.update(group)
                x += len(cells)

    side_z = [7, 19, 25, 35, 41, 51, 59, 69, 75, 85, 91, 103]
    for L in LEVELS:
        for z in side_z:
            for xa in (8, 80):
                row_pair(L, z, {xa, xa + 7, xa + 16, xa + 23}, xa, xa + 23)
        for z in (4, 10, 16, 22, 28):
            for zz in (z, 110 - z):
                row_pair(L, zz, {41, 48, 53}, 41, 53)
                row_pair(L, zz, {58, 63, 70}, 58, 70)
    return out


# ---------------- send ----------------
def rpc(name, args, timeout=900):
    d = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}).encode()
    req = urllib.request.Request('http://127.0.0.1:25590/mcp', data=d, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read())
    return o.get('error') or o['result']['content'][0].get('text', '')


def w(p):
    return [X0 + p[0], Y0 + p[1], Z0 + p[2]]


def guard():
    info = json.loads(rpc('get_player_info', {}))
    assert info.get('dimension') == 'minecraft:overworld', info


def send(d, label, filt, connect):
    items = sorted(d.items(), key=lambda k: (k[0][1], k[0][2], k[0][0]))
    for i in range(0, len(items), 40000):
        guard()
        a = {'blocks': [[*w(p), s] for p, s in items[i:i + 40000]], 'auto_connect': connect}
        if filt:
            a['replace_filter'] = filt
        r = rpc('place_blocks', a)
        print(label, str(r)[:300], flush=True)
        j = json.loads(r)
        while j.get('state') in ('running', 'queued'):
            j = json.loads(rpc('build_status', {'wait_seconds': 30}))
            print(' ..', str(j)[:200], flush=True)
        assert j.get('state') == 'done' and not j.get('failed'), j


if __name__ == '__main__':
    cnt = Counter(short(s) for s in SOLID.values())
    print('blocks', len(SOLID) + len(SOFT) + len(LAMP) + len(LOCK), 'barrels', cnt['barrel'], 'chest halves', cnt['chest'],
          'display commands', len(CMDS))
    dark = light_check()
    print('dark spawnable spots', len(dark), dark[:10])
    for c in CMDS:
        assert c.isprintable() and len(c) <= 256, c
    render('depot_preview.png')

    if 'blocks' in sys.argv:
        send({p: s for p, s in SOLID.items() if p[1] == 0}, 'ground', None, False)
        send({p: s for p, s in SOLID.items() if p[1] > 0}, 'solid', ['minecraft:air'], False)
        send({p: s for p, s in SOFT.items() if 'fence' not in s}, 'soft', ['minecraft:air'], False)
        send({p: s for p, s in SOFT.items() if 'fence' in s}, 'fence', ['minecraft:air'], True)
        send({**LAMP, **LOCK}, 'lamps', ['minecraft:air'], False)
        for x, z in SCAF:
            guard()
            print('scaffold', str(rpc('fill', {'from': w((x, 1, z)), 'to': w((x, 100, z)), 'mode': 'keep',
                                               'state': 'minecraft:scaffolding[distance=0,bottom=false]',
                                               'auto_connect': False}))[:200], flush=True)
    if 'chests' in sys.argv or 'chestsdry' in sys.argv:
        ex_c = extra_chests()
        halves = Counter(s for s in ex_c.values() if 'chest' in s)
        n = sum(halves.values())
        lefts = sum(v for s, v in halves.items() if 'type=left' in s)
        print('extra chests', n, 'left halves', lefts, 'other blocks', len(ex_c) - n)
        assert lefts * 2 == n
        if 'chests' in sys.argv:
            send(ex_c, 'chests', ['minecraft:air'], False)
    if 'deco1' in sys.argv:          # try one display command and show the reply
        guard()
        print(CMDS[0])
        print(rpc('run_command', {'command': CMDS[0]}))
    if 'deco' in sys.argv:           # the rest (CMDS[0] was sent by deco1)
        from concurrent.futures import ThreadPoolExecutor
        done, bad = 0, []
        with ThreadPoolExecutor(6) as ex:
            for i in range(1, len(CMDS), 24):
                guard()
                batch = CMDS[i:i + 24]
                for c, r in zip(batch, ex.map(lambda c: rpc('run_command', {'command': c}), batch)):
                    done += 1
                    if any(t in str(r) for t in ('rror', 'nknown', 'ncorrect', 'Expected')):
                        bad.append((c, str(r)[:200]))
                if len(bad) > 5:
                    break
        print(done, 'sent; suspect', len(bad), bad[:3])
