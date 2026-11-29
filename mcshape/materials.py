"""Block families and their colours.

A material is a family name ("stone_brick", "oak", "white_concrete"), a weighted mix for texture
variety ("stone_brick:8,mossy_stone_brick:1,andesite:1", all shapes taken from the same cell), or the
id of a single block without stairs and slab ("terracotta", "glass"), which is then only used whole.

    python -m mcshape.materials --extract     # refresh colors.json from the game's own textures
    python -m mcshape.materials 214 196 160   # families closest to a colour
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
FAMILIES = json.loads((HERE / "blockdata.json").read_text(encoding="utf-8"))["families"]
_COLORS_FILE = HERE / "colors.json"
COLORS = json.loads(_COLORS_FILE.read_text(encoding="utf-8")) if _COLORS_FILE.is_file() else {}

# full block id -> texture name, where they differ
TEXTURES = {
    "quartz_block": "quartz_block_side", "smooth_quartz": "quartz_block_bottom",
    "smooth_sandstone": "sandstone_top", "smooth_red_sandstone": "red_sandstone_top",
    "waxed_cut_copper": "cut_copper", "waxed_exposed_cut_copper": "exposed_cut_copper",
    "waxed_weathered_cut_copper": "weathered_cut_copper", "waxed_oxidized_cut_copper": "oxidized_cut_copper",
    "magma_block": "magma", "snow_block": "snow", "dried_kelp_block": "dried_kelp_side",
}
# whole blocks worth matching colours with although they have no stairs
EXTRA_FULL = [f"{c}_terracotta" for c in (
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray", "light_gray",
    "cyan", "purple", "blue", "brown", "green", "red", "black")] + [
    "terracotta", "calcite", "dripstone_block", "smooth_stone", "snow_block", "iron_block", "gold_block",
    "packed_mud", "deepslate", "smooth_basalt", "obsidian", "moss_block", "bone_block"]


def parse(material: str) -> dict:
    """The family of the first entry of a material; decides which shapes are available."""
    first = material.split(",")[0].split(":")[0].strip()
    if first in FAMILIES:
        return FAMILIES[first]
    if first in COLORS or first in EXTRA_FULL or first.startswith(("glass", "stripped_")) or first.endswith(("_glass", "_log", "_leaves")):
        return {"full": first}
    raise ValueError(f"unknown material '{first}': use a family such as stone_brick, oak or white_concrete")


def _mix(material: str):
    entries = []
    for part in material.split(","):
        name, _, weight = part.strip().partition(":")
        entries.append((parse(name), float(weight or 1)))
    return entries


def pick(family: dict, material: str, cell) -> dict:
    """The family used at one cell. The choice depends only on the position, so rebuilding repeats it."""
    if "," not in material:
        return family
    entries = _mix(material)
    x, y, z = cell
    value = (x * 374761393 + y * 668265263 + z * 2147483647) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    point = (value ^ (value >> 16)) / 0xFFFFFFFF * sum(w for _, w in entries)
    for candidate, weight in entries:
        point -= weight
        if point <= 0:
            # A variant lacking a shape (slab, stairs) falls back to the first family for that shape.
            return {**family, **candidate}
    return family


def _lab(rgb):
    def linear(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    xyz = ((r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047, r * 0.2126 + g * 0.7152 + b * 0.0722,
           (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883)
    fx, fy, fz = (v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in xyz)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def color_of(block: str):
    block = block.split("[")[0].removeprefix("minecraft:")
    if block in COLORS:
        return tuple(COLORS[block][:3])
    for suffix in ("_stairs", "_slab", "_wall", "_fence", "_trapdoor"):
        if block.endswith(suffix):
            family = FAMILIES.get(block[: -len(suffix)])
            if family and family["full"] in COLORS:
                return tuple(COLORS[family["full"]][:3])
    return (150, 150, 150)


def closest(rgb, count=5, need=("stairs", "slab"), exclude=("wool",)):
    """Families nearest to a colour (CIE Lab). Each comes with its distance and texture roughness,
    where a low roughness looks smooth and flat."""
    target = _lab(rgb)
    ranked = []
    names = list(FAMILIES) + ([] if need else EXTRA_FULL)
    for name in names:
        family = FAMILIES.get(name, {"full": name})
        if any(k not in family for k in need) or any(word in name for word in exclude):
            continue
        color = COLORS.get(family["full"])
        if not color:
            continue
        distance = sum((a - b) ** 2 for a, b in zip(_lab(color[:3]), target)) ** 0.5
        ranked.append((round(distance, 1), name, tuple(color[:3]), color[3]))
    return sorted(ranked)[:count]


def find_client_jar() -> Path | None:
    home = Path.home()
    candidates = sorted(home.glob(".gradle/caches/neoformruntime/artifacts/minecraft_*_client.jar"), reverse=True)
    candidates += sorted(home.glob("AppData/Roaming/.minecraft/versions/*/*.jar"), reverse=True)
    return candidates[0] if candidates else None


def extract(jar: Path) -> dict:
    from PIL import Image

    colors = {}
    wanted = [f["full"] for f in FAMILIES.values()] + EXTRA_FULL
    with zipfile.ZipFile(jar) as archive:
        names = set(archive.namelist())
        for block in wanted:
            options = [TEXTURES.get(block), block, block + "_side", block + "_top", block + "s",
                       block.removesuffix("_block"), block.removeprefix("waxed_")]
            for option in filter(None, options):
                path = f"assets/minecraft/textures/block/{option}.png"
                if path not in names:
                    continue
                image = Image.open(io.BytesIO(archive.read(path))).convert("RGBA")
                pixels = [p for p in image.crop((0, 0, 16, 16)).get_flattened_data() if p[3] > 128]
                mean = [sum(p[i] for p in pixels) / len(pixels) for i in range(3)]
                rough = (sum(sum((p[i] - mean[i]) ** 2 for i in range(3)) for p in pixels) / len(pixels)) ** 0.5
                colors[block] = [round(v) for v in mean] + [round(rough, 1)]
                break
    return colors


if __name__ == "__main__":
    if "--extract" in sys.argv:
        jar = find_client_jar()
        if jar is None:
            sys.exit("no Minecraft client jar found")
        colors = extract(jar)
        _COLORS_FILE.write_text(json.dumps(colors, indent=0, sort_keys=True) + "\n", encoding="utf-8")
        missing = sorted({f["full"] for f in FAMILIES.values()} - set(colors))
        print(f"{len(colors)} colours from {jar.name}; without a texture: {missing}")
    elif len(sys.argv) == 4:
        for row in closest(tuple(int(v) for v in sys.argv[1:4]), 8):
            print(f"{row[1]:<24} colour {row[2]}  distance {row[0]}  roughness {row[3]}")
    else:
        print(__doc__)
