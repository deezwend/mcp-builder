"""Offline pictures of a compiled model, for comparing with reference photos before building.

Isometric views from the four diagonals; stairs and slabs show their real half-size shapes. Colours are
texture averages, so this checks silhouette, proportion and colour balance, not texture or lighting.
Fences, walls and panes are drawn as posts.
"""
from __future__ import annotations

from . import materials

THIN = {"_fence": 0.25, "_wall": 0.5, "_pane": 0.15, "_bars": 0.15, "chain": 0.15, "torch": 0.15,
        "lantern": 0.4, "_trapdoor": 0.9, "_door": 0.9}


def _cubes(model):
    """(x, y, z, size_x, size_y, size_z, colour) boxes."""
    states = model.states()
    for cell, block in model.blocks.items():
        if cell in model.thin:
            continue
        color = materials.color_of(states[cell])
        x, y, z = cell
        mask = block.mask()
        if mask == 0xFF:
            yield x, y, z, 1, 1, 1, color
            continue
        for i in range(8):
            if mask >> i & 1:
                yield x + 0.5 * (i & 1), y + 0.5 * (i >> 2 & 1), z + 0.5 * (i >> 1 & 1), 0.5, 0.5, 0.5, color
    for (x, y, z), state in model.thin.items():
        name = state.split("[")[0]
        width = next((w for key, w in THIN.items() if key in name), 1.0)
        color = (190, 220, 235) if "glass" in name else materials.color_of(state)
        gap = (1 - width) / 2
        yield x + gap, y, z + gap, width, 1, width, color


def render(model, path, view="south_east", scale=None):
    """Writes a PNG seen from the named corner (south_east, south_west, north_east, north_west)."""
    from PIL import Image, ImageDraw

    sign_x = 1 if view.endswith("east") else -1
    sign_z = 1 if view.startswith("south") else -1
    quarter_turn = sign_x != sign_z
    boxes = []
    for x, y, z, w, h, d, color in _cubes(model):
        # Turn the model so the viewer's corner is always +x, +z.
        x0, x1 = sorted((x * sign_x, (x + w) * sign_x))
        z0, z1 = sorted((z * sign_z, (z + d) * sign_z))
        if quarter_turn:
            x0, x1, z0, z1 = z0, z1, x0, x1
        boxes.append((x0, y, z0, x1, y + h, z1, color))
    if not boxes:
        raise ValueError("nothing to draw")

    def project(x, y, z):
        return (x - z) * 0.866, (x + z) * 0.5 - y

    corners = [project(*c) for b in boxes for c in ((b[0], b[1], b[5]), (b[3], b[4], b[2]), (b[0], b[4], b[2]), (b[3], b[1], b[5]))]
    min_u, max_u = min(c[0] for c in corners), max(c[0] for c in corners)
    min_v, max_v = min(c[1] for c in corners), max(c[1] for c in corners)
    scale = scale or max(2.0, min(24.0, 1200 / max(max_u - min_u, max_v - min_v, 1)))
    margin = 20
    image = Image.new("RGB", (int((max_u - min_u) * scale) + 2 * margin, int((max_v - min_v) * scale) + 2 * margin), (170, 200, 235))
    draw = ImageDraw.Draw(image)

    def screen(point):
        u, v = project(*point)
        return (u - min_u) * scale + margin, (v - min_v) * scale + margin

    # Far to near; half-size boxes make the centre-sum order reliable enough for a preview.
    boxes.sort(key=lambda b: (b[0] + b[3]) + (b[2] + b[5]) + (b[1] + b[4]))
    for x0, y0, z0, x1, y1, z1, color in boxes:
        faces = (
            (((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)), 1.08),
            (((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)), 0.68),
            (((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), 0.86),
        )
        for points, light in faces:
            fill = tuple(min(255, int(c * light)) for c in color)
            edge = tuple(int(c * 0.88) for c in fill)
            draw.polygon([screen(p) for p in points], fill=fill, outline=edge if scale >= 6 else None)
    image.save(path)
    return path
