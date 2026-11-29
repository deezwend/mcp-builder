# Old damp stone workshop with central fire. World frame, rotation none.
# Footprint x 213..229 (lx 0..16), z 25..37 (lz 0..12), floor y 137.
import json, random
random.seed(1118)

LX0, LX1 = -1, 17          # roof overhang
LZ0, LZ1 = -1, 13
H = 13                     # ly 0..12
OX, OY, OZ = 213, 137, 25

grid = {}  # (lx,ly,lz) -> state
def put(lx, ly, lz, s): grid[(lx, ly, lz)] = s

def wall_stone(ly):
    r = random.random()
    damp = 0.25 if ly <= 2 else 0.0
    if r < 0.22 + damp: return "minecraft:mossy_cobblestone"
    if r < 0.45 + damp: return "minecraft:cobblestone"
    if r < 0.60 + damp: return "minecraft:mossy_stone_bricks"
    if r < 0.75 + damp: return "minecraft:stone_bricks"
    if r < 0.88 + damp: return "minecraft:cracked_stone_bricks"
    if r < 0.95: return "minecraft:andesite"
    return "minecraft:tuff"

def floor_stone():
    r = random.random()
    if r < 0.25: return "minecraft:cobblestone"
    if r < 0.45: return "minecraft:mossy_cobblestone"
    if r < 0.58: return "minecraft:gravel"
    if r < 0.70: return "minecraft:packed_mud"
    if r < 0.80: return "minecraft:mud"
    if r < 0.90: return "minecraft:cracked_stone_bricks"
    return "minecraft:tuff"

# floor
for lx in range(0, 17):
    for lz in range(0, 13):
        put(lx, 0, lz, floor_stone())

# walls ly1..5
for ly in range(1, 6):
    for lx in range(0, 17):
        for lz in range(0, 13):
            if lx in (0, 16) or lz in (0, 12):
                corner = lx in (0, 16) and lz in (0, 12)
                put(lx, ly, lz, "minecraft:stone_bricks" if corner and random.random() < 0.6
                    else ("minecraft:mossy_stone_bricks" if corner else wall_stone(ly)))
            else:
                put(lx, ly, lz, "minecraft:air")

# gables ly6..11 and interior air under roof
for k in range(0, 6):
    ly = 6 + k
    for lz in range(k + 1, 12 - k):
        for lx in range(0, 17):
            put(lx, ly, lz, wall_stone(ly) if lx in (0, 16) else "minecraft:air")

# roof
def roof_stair(facing):
    m = random.choice(["cobblestone", "mossy_cobblestone", "mossy_cobblestone",
                       "stone_brick", "mossy_stone_brick"])
    return f"minecraft:{m}_stairs[facing={facing},half=bottom]"
for k in range(0, 6):
    ly = 6 + k
    for lx in range(LX0, LX1 + 1):
        put(lx, ly, k, roof_stair("south"))
        put(lx, ly, 12 - k, roof_stair("north"))
    # eaves: stone under the outer row at k=0 (drip edge)
for lx in range(LX0, LX1 + 1):
    put(lx, 12, 6, random.choice(["minecraft:mossy_cobblestone_slab[type=bottom]",
                                  "minecraft:cobblestone_slab[type=bottom]",
                                  "minecraft:mossy_stone_brick_slab[type=bottom]"]))
# smoke hole above fire
put(8, 12, 6, "minecraft:air")
put(8, 11, 5, "minecraft:air"); put(8, 11, 7, "minecraft:air")
# leaky gap in the roof above the cauldron (south side)
put(13, 7, 11, "minecraft:air")

# windows (iron bars)
for lx in (3, 13):
    for ly in (2, 3):
        put(lx, ly, 0, "minecraft:iron_bars"); put(lx, ly, 12, "minecraft:iron_bars")
for lz in (3, 9):
    for ly in (2, 3):
        put(16, ly, lz, "minecraft:iron_bars")
put(0, 8, 6, "minecraft:iron_bars"); put(16, 8, 6, "minecraft:iron_bars")
put(0, 3, 3, "minecraft:iron_bars"); put(0, 3, 9, "minecraft:iron_bars")

# door on west wall (player side), lintel
put(0, 1, 6, "minecraft:spruce_door[facing=east,half=lower,hinge=left]")
put(0, 2, 6, "minecraft:spruce_door[facing=east,half=upper,hinge=left]")
put(0, 3, 6, "minecraft:stripped_dark_oak_log[axis=z]")
put(-1, 0, 6, "minecraft:cobblestone_slab[type=top]")
put(-1, 0, 5, "minecraft:mossy_cobblestone")
put(-1, 0, 7, "minecraft:gravel")

# roof beams (dark oak) and hanging lanterns
for lx in (4, 12):
    for lz in range(1, 12):
        put(lx, 6, lz, "minecraft:dark_oak_log[axis=z]")
    put(lx, 5, 3, "minecraft:iron_chain[axis=y]"); put(lx, 4, 3, "minecraft:lantern[hanging=true]")
    put(lx, 5, 9, "minecraft:iron_chain[axis=y]"); put(lx, 4, 9, "minecraft:lantern[hanging=true]")
for lz in (1, 11):  # wall plates along long walls
    for lx in range(1, 16):
        if (lx, 6, lz) not in grid or grid[(lx, 6, lz)] == "minecraft:air":
            put(lx, 6, lz, "minecraft:dark_oak_log[axis=x]")

# central hearth: hay (signal smoke) under campfire, stone slab ring
put(8, 0, 6, "minecraft:hay_block")
put(8, 1, 6, "minecraft:campfire[lit=true,facing=east]")
for dx in (-1, 0, 1):
    for dz in (-1, 0, 1):
        if dx or dz:
            put(8 + dx, 0, 6 + dz, random.choice(["minecraft:stone_bricks", "minecraft:cracked_stone_bricks"]))
            put(8 + dx, 1, 6 + dz, random.choice(["minecraft:mossy_stone_brick_slab[type=bottom]",
                                                  "minecraft:stone_brick_slab[type=bottom]",
                                                  "minecraft:cobblestone_slab[type=bottom]"]))
put(10, 1, 4, "minecraft:spruce_stairs[facing=west]")  # stool facing fire
put(6, 1, 8, "minecraft:spruce_stairs[facing=east]")

# north wall props (lz=1)
props_n = {1: "minecraft:barrel[facing=up]", 2: "minecraft:barrel[facing=south]",
           5: "minecraft:smithing_table", 6: "minecraft:damaged_anvil[facing=east]",
           9: "minecraft:blast_furnace[facing=south]", 10: "minecraft:furnace[facing=south]",
           14: "minecraft:chest[facing=south]", 15: "minecraft:barrel[facing=up]"}
for lx, s in props_n.items(): put(lx, 1, 1, s)
put(1, 2, 1, "minecraft:barrel[facing=up]")
put(9, 2, 1, "minecraft:cobblestone_wall"); put(9, 3, 1, "minecraft:cobblestone_wall")  # flue
put(10, 2, 1, "minecraft:cobblestone_wall"); put(10, 3, 1, "minecraft:cobblestone_wall")

# south wall: workbench + tools (lz=11)
put(2, 1, 11, "minecraft:crafting_table")
for lx in (3, 4, 5, 6):
    put(lx, 1, 11, "minecraft:spruce_slab[type=top]")
put(3, 2, 11, "minecraft:flower_pot"); put(5, 2, 11, "minecraft:candle[candles=2,lit=false]")
put(9, 1, 11, "minecraft:grindstone[face=floor,facing=east]")
put(11, 1, 11, "minecraft:stonecutter[facing=north]")
put(13, 1, 11, "minecraft:water_cauldron[level=2]")  # catches the roof leak
put(15, 1, 11, "minecraft:lectern[facing=north]")

# east wall: log pile and supplies (lx=15)
for lz in (7, 8, 9):
    put(15, 1, lz, "minecraft:stripped_spruce_log[axis=z]")
    put(15, 2, lz, "minecraft:spruce_log[axis=z]") if lz != 9 else None
put(15, 1, 3, "minecraft:barrel[facing=up]"); put(15, 1, 4, "minecraft:barrel[facing=west]")
put(15, 2, 3, "minecraft:barrel[facing=up]")
put(15, 1, 5, "minecraft:bookshelf")

# west wall inside: scrap metal / chains
put(1, 1, 2, "minecraft:chipped_anvil[facing=north]")
put(1, 1, 10, "minecraft:composter")
put(4, 3, 6, "minecraft:iron_chain[axis=y]") if False else None

# cobwebs in upper corners
for (lx, lz) in ((1, 1), (15, 1), (1, 11), (15, 11), (2, 1), (14, 11)):
    put(lx, 5, lz, "minecraft:cobweb")
put(15, 7, 6, "minecraft:cobweb"); put(1, 8, 6, "minecraft:cobweb")

# damp floor: moss carpet patches on free floor cells
for lx in range(1, 16):
    for lz in range(1, 12):
        if grid.get((lx, 1, lz)) == "minecraft:air" and grid.get((lx, 0, lz)) not in ("minecraft:mud", "minecraft:gravel") \
           and abs(lx - 8) + abs(lz - 6) > 3 and random.random() < 0.18:
            put(lx, 1, lz, "minecraft:moss_carpet")
for (lx, lz) in ((14, 10), (14, 11), (12, 11), (14, 9)):
    put(lx, 0, lz, "minecraft:moss_block")

# outside: vines on the north & south walls, moss at the base
for lx in range(1, 16):
    if random.random() < 0.35:
        top = 5
        bottom = random.randint(1, 4)
        for ly in range(bottom, top + 1):
            if grid.get((lx, ly, 0), "").startswith("minecraft:iron_bars"): break
            put(lx, ly, -1, "minecraft:vine[south=true]")
    if random.random() < 0.35:
        bottom = random.randint(1, 4)
        for ly in range(bottom, 6):
            if grid.get((lx, ly, 12), "").startswith("minecraft:iron_bars"): break
            put(lx, ly, 13, "minecraft:vine[north=true]")
for lz in range(1, 12):
    if random.random() < 0.3 and lz not in (3, 9):
        for ly in range(random.randint(2, 4), 6):
            put(17, ly, lz, "minecraft:vine[west=true]")
for lx in range(-1, 18):
    for lz in (-1, 13):
        if random.random() < 0.3 and grid.get((lx, 1, lz)) is None:
            put(lx, 0, lz, "minecraft:moss_block")
            if random.random() < 0.4: put(lx, 1, lz, "minecraft:fern")

# lantern outside the door
put(-1, 1, 4, "minecraft:mossy_cobblestone_wall"); put(-1, 2, 4, "minecraft:lantern[hanging=false]")

# --- encode blueprint ---
states = sorted(set(grid.values()))
chars = [c for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#@$%&*+=-:;!?<>/|~^"]
pal = {chars[i]: s for i, s in enumerate(states)}
inv = {s: c for c, s in pal.items()}
layers = []
for ly in range(H):
    rows = []
    for lz in range(LZ0, LZ1 + 1):
        rows.append("".join(inv[grid[(lx, ly, lz)]] if (lx, ly, lz) in grid else " "
                            for lx in range(LX0, LX1 + 1)))
    layers.append(rows)
bp = {"format": "mcpbuilder-blueprint/1", "name": "damp_workshop",
      "origin": [OX + LX0, OY, OZ + LZ0],
      "size": [LX1 - LX0 + 1, H, LZ1 - LZ0 + 1], "palette": pal, "layers": layers}
out = r"C:\Users\remix\mcp-servers\mcpbuilder\blueprints\damp_workshop.json"
json.dump(bp, open(out, "w", encoding="utf-8"), indent=1)
print(len(grid), "cells,", len(states), "states ->", out, "origin", bp["origin"])
