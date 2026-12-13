"""Small client-side axonometric cutaways of simulated block states."""
import base64
import io
import json
from pathlib import Path
import architecture as arch
import design


def palette():
    base = Path(__file__).resolve().parent
    for path in (base / "colors.json", base.parent / "mcshape" / "colors.json"):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def boxes(state, colors):
    n = arch.name(state)
    p = design.parse_state(state)[1]
    dims = [0, 0, 0, 1, 1, 1]
    key = n
    for suffix in ("_stairs", "_slab", "_wall", "_shelf", "_fence", "_door"):
        if n.endswith(suffix):
            key = n[:-len(suffix)]
            break
    color = colors.get(n) or colors.get(key) or colors.get(key+"_planks") or colors.get(key+"_bricks")
    if not color:
        color = (156, 208, 223) if "glass" in n else (54, 134, 197) if "water" in n else (164, 157, 144)
    if n.endswith("_slab") and p.get("type") != "double":
        dims[1 if p.get("type") == "top" else 4] = 0.5
    elif n.endswith("_stairs"):
        high = p.get("half") == "top"
        yield [0, 0.5 if high else 0, 0, 1, 1 if high else 0.5, 1], color
        dims[4 if high else 1] = 0.5
        dims[{"north": 5, "south": 2, "east": 0, "west": 3}[p.get("facing", "north")]] = 0.5
    elif n.endswith(("_fence", "_wall", "_pane", "iron_bars")):
        w = 0.125 if n.endswith("_fence") else 0.06 if n.endswith(("_pane", "iron_bars")) else 0.25
        dims = [0.5-w, 0, 0.5-w, 0.5+w, 1, 0.5+w]
        for k, i in (("north", 2), ("south", 5), ("west", 0), ("east", 3)):
            if p.get(k) in ("true", "low", "tall"):
                side = dims.copy()
                side[i] = int(i >= 3)
                yield side, color
    elif n.endswith("_door"):
        i = {"north": 2, "south": 5, "east": 3, "west": 0}[p.get("facing", "north")]
        dims[i] = 0.8125 if i < 3 else 0.1875
    elif n.endswith(("_carpet", "_pressure_plate")):
        dims[4] = 0.06
    elif n in ("end_rod", "lantern", "torch", "decorated_pot"):
        w = 0.08 if n in ("end_rod", "torch") else 0.28
        dims = [0.5-w, 0, 0.5-w, 0.5+w, 1, 0.5+w]
    yield dims, color


def preview(grid, args):
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValueError("PNG previews require Pillow. simulate_build(render=true) also provides text layers.") from exc
    colors = palette()
    lo, hi = arch.bounds(grid)
    view = args.get("view", "south_east")
    sx, sz = (1 if view.endswith("east") else -1), (1 if view.startswith("south") else -1)
    cut = int(args.get("cut_y", hi[1]))
    base = int(args.get("base_y", lo[1]))
    cubes = []
    for (x, y, z), state in grid.items():
        if not base <= y <= cut or arch.empty(state):
            continue
        for dims, color in boxes(state, colors):
            x0, x1 = sorted(sx*(x-lo[0]+dims[i]) for i in (0, 3))
            z0, z1 = sorted(sz*(z-lo[2]+dims[i]) for i in (2, 5))
            if sx != sz:
                x0, x1, z0, z1 = z0, z1, x0, x1
            cubes.append((x0, y+dims[1]-base, z0, x1, y+dims[4]-base, z1, color))
    if not cubes:
        raise ValueError("No visible blocks at selected heights")
    width = hi[0]-lo[0]+hi[2]-lo[2]+2
    height = width*0.5+min(hi[1], cut)-max(lo[1], base)+1
    scale = min(54, 1350/max(width*0.866, height, 1))
    def project(x, y, z):
        return (x-z)*0.866*scale, ((x+z)*0.5-y)*scale
    left = min(project(c[0], 0, c[5])[0] for c in cubes)
    top = min(project(c[0], c[4], c[2])[1] for c in cubes)
    right = max(project(c[3], 0, c[2])[0] for c in cubes)
    bottom = max(project(c[3], c[1], c[5])[1] for c in cubes)
    image = Image.new("RGB", (int(right-left)+48, int(bottom-top)+48), (231, 237, 242))
    draw = ImageDraw.Draw(image)
    def point(x, y, z):
        u, v = project(x, y, z)
        return round(u-left+24), round(v-top+24)
    for x, y, z, X, Y, Z, color in sorted(cubes, key=lambda c: sum(c[:6])):
        a, b, c, d = point(x, Y, z), point(X, Y, z), point(X, Y, Z), point(x, Y, Z)
        for face, shade in (([b, c, point(X, y, Z), point(X, y, z)], .68),
                            ([c, d, point(x, y, Z), point(X, y, Z)], .82), ([a, b, c, d], 1)):
            rgb = tuple(int(channel*shade) for channel in color[:3])
            draw.polygon(face, fill=rgb, outline=tuple(int(v*.89) for v in rgb) if scale > 9 else None)
    data = io.BytesIO()
    image.save(data, "PNG")
    return {"content": [{"type": "text", "text": f"{view}, world Y {base}..{cut}. Approximate shapes and colors, no entities."},
                        {"type": "image", "mimeType": "image/png", "data": base64.b64encode(data.getvalue()).decode()}]}
