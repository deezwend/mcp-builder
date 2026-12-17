"""Read-only geometry checks for display entities, plus state-aware mirror comparison.

`tools(server)` exposes check_display_geometry and check_visual_contact in the same shape as
`diagnostics.tools(server)`. `mirror_report` backs the additional fields of check_geometry.

World placement of a display follows the client renderer:

    world = pos + Orientation(yaw, pitch) * Translate(t) * L * Scale(s) * R * model_point

Every model part is an affine image of an axis-aligned box (a parallelepiped), so non-uniform
scale, both quaternions, shear and reflection are all exact. What is *not* exact is the model
box itself for many blocks, all items and all text; see MODEL_LIMITS and `confidence`.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from itertools import product

EXACT, ASSUMED, ESTIMATED = "exact", "assumed", "estimated"

MODEL_LIMITS = [
    "exact: known full cubes, slabs, straight stairs, trapdoors, carpets, pressure plates, snow layers "
    "(resource packs and texture transparency inside a face are not modelled).",
    "assumed: every other block model is treated as the unit cube (fences, panes, walls, lanterns, "
    "corner stairs, plants, modded blocks...), so contacts and penetrations are only 'possible'.",
    "estimated: item models use a conservative box per item_display context; text uses approximate "
    "default-font widths and word wrapping (non-ASCII glyphs, custom fonts, translations differ).",
    "Non-fixed billboards depend on the camera: they get a conservative envelope and are excluded "
    "from penetration, gap, contact and z-fighting tests.",
    "gap distances are separating-axis lower bounds (exact face to face, can be short near edges/corners).",
    "Interpolation in progress, shaders, fog and actual depth-buffer precision are not simulated.",
]

# Properties that change while a build just runs; they are not symmetry mistakes.
VOLATILE = {"age", "distance", "lit", "moisture", "occupied", "power", "powered", "stage", "triggered"}

MAX_DISPLAYS = 256
MAX_CELLS = 32768
MAX_CONTACT_CELLS = 4096


# --------------------------------------------------------------------------- #
# small vector math
# --------------------------------------------------------------------------- #
def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return _mul(a, 1 / n) if n > 1e-12 else None


def _quat_matrix(q):
    """JOML's quaternion-to-matrix formula. A non-unit quaternion scales by |q|^2, as in the game."""
    x, y, z, w = q
    xx, yy, zz, ww = x * x, y * y, z * z, w * w
    return (
        (ww + xx - yy - zz, 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), ww - xx + yy - zz, 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), ww - xx - yy + zz),
    )


def _apply(m, v):
    return tuple(_dot(row, v) for row in m)


def _matmul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _det(m):
    return _dot(m[0], _cross(m[1], m[2]))


def _numbers(value, n, default):
    if value is None:
        return tuple(default)
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise ValueError(f"expected {n} numbers, got {value!r}")
    out = tuple(float(v) for v in value)
    if not all(math.isfinite(v) for v in out):
        raise ValueError("non-finite transform value")
    return out


def _quaternion(value):
    if isinstance(value, dict):  # axis-angle form of the codec, angle in radians
        angle = float(value.get("angle", 0))
        axis = _unit(_numbers(value.get("axis"), 3, (0, 1, 0)))
        if axis is None or not math.isfinite(angle):
            raise ValueError("invalid axis-angle rotation")
        s = math.sin(angle / 2)
        return (axis[0] * s, axis[1] * s, axis[2] * s, math.cos(angle / 2))
    return _numbers(value, 4, (0, 0, 0, 1))


def _affine(transformation):
    """(linear 3x3, translation, quaternions) of a saved `transformation` value."""
    if transformation is None:
        return ((1, 0, 0), (0, 1, 0), (0, 0, 1)), (0, 0, 0), []
    if isinstance(transformation, (list, tuple)):  # row-major 4x4 form
        m = _numbers(transformation, 16, ())
        w = m[15] or 1.0
        rows = tuple(tuple(m[r * 4 + c] / w for c in range(3)) for r in range(3))
        return rows, (m[3] / w, m[7] / w, m[11] / w), []
    left = _quaternion(transformation.get("left_rotation"))
    right = _quaternion(transformation.get("right_rotation"))
    s = _numbers(transformation.get("scale"), 3, (1, 1, 1))
    t = _numbers(transformation.get("translation"), 3, (0, 0, 0))
    scale = ((s[0], 0, 0), (0, s[1], 0), (0, 0, s[2]))
    return _matmul(_matmul(_quat_matrix(left), scale), _quat_matrix(right)), t, [left, right]


def _orientation(yaw, pitch):
    """rotationYXZ(-yaw, pitch, 0), what the renderer uses for billboard=fixed."""
    a, b = math.radians(-yaw), math.radians(pitch)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    return _matmul(((ca, 0, sa), (0, 1, 0), (-sa, 0, ca)), ((1, 0, 0), (0, cb, -sb), (0, sb, cb)))


# --------------------------------------------------------------------------- #
# parallelepipeds: (origin, edge1, edge2, edge3)
# --------------------------------------------------------------------------- #
def _corners(part):
    o, a, b, c = part
    return [_add(o, _add(_mul(a, i), _add(_mul(b, j), _mul(c, k)))) for i, j, k in product((0, 1), repeat=3)]


def _aabb(points):
    return tuple(min(p[i] for p in points) for i in range(3)), tuple(max(p[i] for p in points) for i in range(3))


def _axis_part(lo, hi):
    return (tuple(map(float, lo)), (hi[0] - lo[0], 0, 0), (0, hi[1] - lo[1], 0), (0, 0, hi[2] - lo[2]))


def _face_normals(part):
    _, a, b, c = part
    normals = [n for n in (_unit(_cross(a, b)), _unit(_cross(b, c)), _unit(_cross(c, a))) if n]
    if len(normals) == 1:  # flat part: add the in-plane edge normals
        n = normals[0]
        normals += [u for u in (_unit(_cross(n, e)) for e in (a, b, c)) if u]
    return normals


def separation(p, q):
    """Signed separating-axis measure: > 0 is a gap (lower bound), < 0 is -(minimum push-out depth)."""
    cp, cq = _corners(p), _corners(q)
    axes = _face_normals(p) + _face_normals(q)
    axes += [u for u in (_unit(_cross(e, f)) for e in p[1:] for f in q[1:]) if u]
    gap, depth = -math.inf, math.inf
    for axis in axes:
        a = [_dot(axis, v) for v in cp]
        b = [_dot(axis, v) for v in cq]
        gap = max(gap, min(b) - max(a), min(a) - max(b))
        depth = min(depth, max(a) - min(b), max(b) - min(a))
    if not axes:
        return math.inf
    return gap if gap > 0 else -max(depth, 0.0)


def _faces(part, front_only=False):
    """Outward (normal, quad) pairs. front_only: the single drawn side of a flat text quad."""
    o, a, b, c = part
    if front_only:
        n = _unit(_cross(a, b))
        return [(n, [o, _add(o, a), _add(o, _add(a, b)), _add(o, b)])] if n else []
    out = []
    centre = _add(o, _mul(_add(a, _add(b, c)), 0.5))
    for u, v, w in ((a, b, c), (b, c, a), (c, a, b)):
        n = _unit(_cross(u, v))
        if n is None:
            continue
        for base in (o, _add(o, w)):
            quad = [base, _add(base, u), _add(base, _add(u, v)), _add(base, v)]
            outward = n if _dot(n, _sub(base, centre)) + _dot(n, _mul(_add(u, v), 0.5)) >= 0 else _mul(n, -1)
            out.append((outward, quad))
    return out


def _clip_area(n, first, second):
    """Area of the overlap of two convex quads after projecting both onto the plane with normal n."""
    u = _unit(_sub(first[1], first[0]))
    if u is None:
        return 0.0
    v = _cross(n, u)

    def flat(quad):
        pts = [(_dot(p, u) - _dot(first[0], u), _dot(p, v) - _dot(first[0], v)) for p in quad]
        area = sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))
        return pts if area >= 0 else pts[::-1]

    subject, clipper = flat(first), flat(second)
    for i in range(len(clipper)):
        (ax, ay), (bx, by) = clipper[i - 1], clipper[i]

        def side(p):
            return (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)

        source, subject = subject, []
        for j in range(len(source)):
            p, q = source[j - 1], source[j]
            sp, sq = side(p), side(q)
            if (sp >= 0) != (sq >= 0):
                k = sp / (sp - sq)
                subject.append((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k))
            if sq >= 0:
                subject.append(q)
        if not subject:
            return 0.0
    return abs(sum(subject[i - 1][0] * subject[i][1] - subject[i][0] * subject[i - 1][1]
                   for i in range(len(subject)))) / 2


def coplanar_overlap(faces_a, faces_b, epsilon, min_area=1e-4):
    """Best same-facing, nearly coplanar, overlapping face pair or None."""
    best = None
    for na, qa in faces_a:
        for nb, qb in faces_b:
            if _dot(na, nb) < 0.99996:  # ~0.5 degrees, same direction only
                continue
            offset = abs(sum(_dot(na, _sub(p, qa[0])) for p in qb) / 4)
            if offset > epsilon or any(abs(_dot(na, _sub(p, qa[0]))) > 3 * epsilon + 1e-6 for p in qb):
                continue
            area = _clip_area(na, qa, qb)
            if area > min_area and (best is None or area > best["overlap_area"]):
                best = {"offset": round(offset, 5), "overlap_area": round(area, 4),
                        "normal": [round(x, 3) + 0.0 for x in na]}
    return best


# --------------------------------------------------------------------------- #
# model boxes
# --------------------------------------------------------------------------- #
_CUBE = ((0, 0, 0), (1, 1, 1))
_INVISIBLE = {"air", "cave_air", "void_air", "light", "structure_void", "barrier", "water", "lava", "bubble_column"}
_PARTIAL_SUFFIXES = ("_fence", "_fence_gate", "_wall", "_pane", "_door", "_sign", "_banner", "_button", "_torch",
                     "_bed", "_candle", "_head", "_skull", "_rail", "_shelf", "_bars", "_chain", "_rod", "_cake")
_FULL_SUFFIXES = ("_planks", "_concrete", "_concrete_powder", "_wool", "_terracotta", "_log", "_wood", "_hyphae",
                  "_ore", "_bricks", "_tiles", "_block", "_froglight", "_copper", "_sandstone")
_FULL_NAMES = {"stone", "cobblestone", "mossy_cobblestone", "dirt", "coarse_dirt", "sand", "red_sand", "gravel",
               "bricks", "deepslate", "cobbled_deepslate", "andesite", "diorite", "granite", "polished_andesite",
               "polished_diorite", "polished_granite", "polished_deepslate", "polished_blackstone",
               "polished_basalt", "polished_tuff", "smooth_stone", "smooth_quartz", "smooth_basalt", "sandstone",
               "red_sandstone", "bookshelf", "obsidian", "crying_obsidian", "glowstone", "sea_lantern", "netherrack",
               "basalt", "blackstone", "tuff", "calcite", "clay", "end_stone", "prismarine", "dark_prismarine",
               "packed_mud", "mud_bricks", "bedrock", "blue_ice", "packed_ice", "podzol", "mycelium"}


def _name(ident):
    return str(ident).split(":", 1)[-1]


def block_boxes(ident, props):
    """(local boxes in 0..1 block space, confidence, opaque)."""
    name = _name(ident)
    if name in _INVISIBLE:
        return [], EXACT, False
    if name.endswith("_slab"):
        kind = props.get("type", "bottom")
        box = {"bottom": ((0, 0, 0), (1, .5, 1)), "top": ((0, .5, 0), (1, 1, 1))}.get(kind, _CUBE)
        return [box], EXACT, True
    if name.endswith("_stairs"):
        if props.get("shape", "straight") != "straight":
            return [_CUBE], ASSUMED, False
        top = props.get("half") == "top"
        base = ((0, .5, 0), (1, 1, 1)) if top else ((0, 0, 0), (1, .5, 1))
        y0, y1 = (0, .5) if top else (.5, 1)
        step = {"north": ((0, y0, 0), (1, y1, .5)), "south": ((0, y0, .5), (1, y1, 1)),
                "west": ((0, y0, 0), (.5, y1, 1)), "east": ((.5, y0, 0), (1, y1, 1))}[props.get("facing", "north")]
        return [base, step], EXACT, True
    if name.endswith("_trapdoor"):
        t = 3 / 16
        if props.get("open") == "true":
            box = {"north": ((0, 0, 1 - t), (1, 1, 1)), "south": ((0, 0, 0), (1, 1, t)),
                   "west": ((1 - t, 0, 0), (1, 1, 1)), "east": ((0, 0, 0), (t, 1, 1))}[props.get("facing", "north")]
        elif props.get("half") == "top":
            box = ((0, 1 - t, 0), (1, 1, 1))
        else:
            box = ((0, 0, 0), (1, t, 1))
        return [box], EXACT, False
    if name.endswith("_carpet") and name != "pale_moss_carpet":
        return [((0, 0, 0), (1, 1 / 16, 1))], EXACT, True
    if name.endswith("_pressure_plate"):
        return [((1 / 16, 0, 1 / 16), (15 / 16, 1 / 16, 15 / 16))], EXACT, False
    if name == "snow":
        return [((0, 0, 0), (1, int(props.get("layers", 1)) / 8, 1))], EXACT, True
    if name in ("glass", "tinted_glass", "ice", "slime_block", "honey_block") or name.endswith(("_glass", "_leaves")):
        return [_CUBE], EXACT, name == "tinted_glass"
    if not name.endswith(_PARTIAL_SUFFIXES) and (name in _FULL_NAMES or name.endswith(_FULL_SUFFIXES)):
        return [_CUBE], EXACT, True
    return [_CUBE], ASSUMED, False


def _plain_text(component):
    if component is None:
        return ""
    if isinstance(component, str):
        stripped = component.strip()
        if stripped[:1] in "{[\"":
            try:
                return _plain_text(json.loads(stripped))
            except ValueError:
                pass
        return component
    if isinstance(component, list):
        return "".join(_plain_text(c) for c in component)
    if isinstance(component, dict):
        own = component.get("text", component.get("", component.get("translate", "")))
        return _plain_text_leaf(own) + "".join(_plain_text(c) for c in component.get("extra", []))
    return str(component)


def _plain_text_leaf(value):
    return value if isinstance(value, str) else _plain_text(value)


def _is_bold(component):
    if isinstance(component, str) and component.strip()[:1] in "{[":
        try:
            component = json.loads(component)
        except ValueError:
            return False
    if isinstance(component, dict):
        return bool(component.get("bold")) or any(_is_bold(c) for c in component.get("extra", []))
    if isinstance(component, list):
        return any(_is_bold(c) for c in component)
    return False


_GLYPHS = {**{c: 2 for c in "i!.,:;'|"}, "l": 3, "`": 3, **{c: 4 for c in " It[]"},
           **{c: 5 for c in "fk\"*()<>{}"}, "@": 7, "~": 7}


def text_pixels(text, bold, line_width):
    """Estimated (width px, line count) with the default font and greedy word wrapping."""
    def width(s):
        return sum(_GLYPHS.get(c, 6) + (1 if bold else 0) for c in s)

    lines = []
    for paragraph in text.split("\n"):
        current = ""
        for word in paragraph.split(" "):
            candidate = word if not current else current + " " + word
            if current and width(candidate) > line_width:
                lines.append(current)
                current = word
            else:
                current = candidate
            while width(current) > line_width and len(current) > 1:
                cut = len(current) - 1
                while cut > 1 and width(current[:cut]) > line_width:
                    cut -= 1
                lines.append(current[:cut])
                current = current[cut:]
        lines.append(current)
    return max(map(width, lines)), len(lines)


def _item_box(context):
    if context == "fixed":
        return ((-.5, -.5, -.25), (.5, .5, .25))
    return ((-.5, -.5, -.5), (.5, .5, .5))


# --------------------------------------------------------------------------- #
# displays
# --------------------------------------------------------------------------- #
def block_state_of(value, server):
    """block_state NBT in either compound or string form -> (id, props) or (None, {})."""
    if isinstance(value, dict):
        name = value.get("Name") or value.get("id")
        return name, {k: str(v) for k, v in (value.get("Properties") or {}).items()}
    if isinstance(value, str) and value:
        ident, props = server.parse_state(value)
        return (ident if ":" in ident else "minecraft:" + ident), props
    return None, {}


def describe_display(entity, server):
    """Resolve one scanned display entity into world-space parts plus intrinsic risks."""
    kind = _name(entity["type"]).removesuffix("_display")
    data = entity.get("display")
    out = {"uuid": entity.get("uuid"), "kind": kind, "pos": tuple(map(float, entity["pos"])), "parts": [],
           "confidence": EXACT, "risks": [], "content": None, "front_only": kind == "text",
           "billboard": "fixed", "opaque": False, "slack": 0.0, "tags": entity.get("scoreboard_tags") or []}
    if not isinstance(data, dict):
        out["risks"].append("no display data (old mod or untracked)")
        out["confidence"] = None
        return out
    out["tags"] = data.get("Tags") or out["tags"]
    risks = out["risks"]

    local = []
    if kind == "block":
        ident, props = block_state_of(data.get("block_state"), server)
        out["content"] = ident
        if not ident or _name(ident) in ("air", "cave_air", "void_air"):
            risks.append("empty block")
            local = [_CUBE]
        else:
            local, out["confidence"], out["opaque"] = block_boxes(ident, props)
            if not local:
                risks.append(f"block {ident} has no rendered cube model")
    elif kind == "item":
        item = data.get("item") or {}
        out["content"] = item.get("id") if isinstance(item, dict) else str(item)
        if not out["content"] or _name(out["content"]) == "air":
            risks.append("empty item")
        context = data.get("item_display", "none")
        local = [_item_box(context)]
        out["confidence"] = ESTIMATED
    elif kind == "text":
        text = _plain_text(data.get("text"))
        out["content"] = text
        if not text.strip():
            risks.append("empty text")
        px, lines = text_pixels(text, _is_bold(data.get("text")), int(data.get("line_width", 200)))
        height = lines * 10
        local = [((-px / 2 * .025, 0, 0), ((px / 2 + 1) * .025, (height + 1) * .025, 0))]
        out["confidence"] = ESTIMATED
        opacity = int(data.get("text_opacity", -1)) & 0xFF
        if opacity < 26:
            risks.append(f"text_opacity {opacity}/255 is below the render cutoff")
        if data.get("see_through"):
            risks.append("see_through text is drawn through walls")
    else:
        risks.append(f"unsupported display type {entity['type']}")
        out["confidence"] = None
        return out

    try:
        linear, translation, quats = _affine(data.get("transformation"))
    except (ValueError, TypeError) as exc:
        risks.append(f"invalid transformation: {exc}")
        out["confidence"] = None
        return out

    for q in quats:
        norm = math.sqrt(sum(v * v for v in q))
        if abs(norm - 1) > 0.02:
            risks.append(f"non-unit quaternion (|q|={norm:.3f}) rescales the model by |q|^2")
    columns = [tuple(linear[r][c] for r in range(3)) for c in range(3)]
    relevant = columns[:2] if kind == "text" else columns
    lengths = [math.sqrt(_dot(c, c)) for c in relevant]
    if kind == "text":  # the drawn quad is one font pixel wider on its right side
        out["slack"] = 0.025 * lengths[0]
    if min(lengths) < 1e-6:
        risks.append("zero scale on a visible axis")
    elif max(lengths) < 0.01:
        risks.append("model scaled below 0.01 blocks")
    if _det(linear) < -1e-12:
        risks.append("negative determinant: reflected model, faces may render inside-out or text mirrored")
    if float(data.get("view_range", 1)) <= 0:
        risks.append("nonpositive view_range")
    light = data.get("brightness")
    if isinstance(light, dict) and not light.get("block") and not light.get("sky"):
        risks.append("brightness override is fully dark")

    yaw, pitch = entity.get("yaw"), entity.get("pitch")
    rotation = data.get("Rotation")
    if isinstance(rotation, list) and len(rotation) == 2:
        yaw, pitch = rotation
    orient = _orientation(float(yaw or 0), float(pitch or 0))
    out["billboard"] = str(data.get("billboard", "fixed")).lower()
    pos = out["pos"]

    for lo, hi in local:
        origin = _add(_apply(linear, lo), translation)
        edges = [_mul(columns[i], hi[i] - lo[i]) for i in range(3)]
        out["parts"].append((origin, *edges))

    if out["billboard"] == "fixed":
        out["parts"] = [(_add(pos, _apply(orient, o)), *(_apply(orient, e) for e in edges))
                        for o, *edges in out["parts"]]
        points = [c for part in out["parts"] for c in _corners(part)]
        out["bounds"] = _aabb(points) if points else (pos, pos)
    else:
        points = [c for part in out["parts"] for c in _corners(part)]
        radius = max((math.sqrt(_dot(c, c)) for c in points), default=0)
        out["bounds"] = (_sub(pos, (radius,) * 3), _add(pos, (radius,) * 3))
        out["parts"] = []
        risks.append(f"billboard={out['billboard']}: bounds are a camera-independent envelope")

    width, height = float(data.get("width", 0)), float(data.get("height", 0))
    if width > 0 and height > 0 and points:
        lo, hi = out["bounds"]
        cull_lo = (pos[0] - width / 2, pos[1], pos[2] - width / 2)
        cull_hi = (pos[0] + width / 2, pos[1] + height, pos[2] + width / 2)
        if any(lo[i] < cull_lo[i] - 0.01 or hi[i] > cull_hi[i] + 0.01 for i in range(3)):
            risks.append("culling box (width/height) is smaller than the transformed model; may vanish at screen edges")
    return out


def _weaker(*levels):
    order = [EXACT, ASSUMED, ESTIMATED]
    return max(levels, key=order.index)


def _short(display):
    out = {"uuid": display["uuid"], "kind": display["kind"], "content": display["content"],
           "confidence": display["confidence"]}
    if "bounds" in display:
        lo, hi = display["bounds"]
        out["min"] = [round(v, 3) + 0.0 for v in lo]
        out["max"] = [round(v, 3) + 0.0 for v in hi]
    if display["billboard"] != "fixed":
        out["billboard"] = display["billboard"]
    return out


def _sample(values, limit=30):
    return {"count": len(values), "examples": values[:limit]}


def _aabb_gap(a, b):
    return max(max(a[0][i] - b[1][i], b[0][i] - a[1][i]) for i in range(3))


def analyze_displays(displays, tolerance=0.01, zfight_epsilon=0.002, gap_max=0.25):
    """Pairwise display-display contacts, penetrations, gaps and z-fighting."""
    penetrations, contacts, gaps, zfights = [], [], [], []
    usable = sorted((d for d in displays if d["parts"] and d["confidence"]), key=lambda d: d["bounds"][0][0])
    for i, a in enumerate(usable):
        for b in usable[i + 1:]:
            if b["bounds"][0][0] > a["bounds"][1][0] + gap_max:
                break
            if _aabb_gap(a["bounds"], b["bounds"]) > gap_max:
                continue
            signed = min(separation(p, q) for p in a["parts"] for q in b["parts"])
            row = {"pair": [a["uuid"], b["uuid"]], "confidence": _weaker(a["confidence"], b["confidence"])}
            if signed < -tolerance:
                penetrations.append({**row, "depth": round(-signed, 4)})
            elif signed <= tolerance:
                contacts.append({**row, "distance": round(max(signed, 0), 4)})
            elif signed <= gap_max:
                gaps.append({**row, "distance": round(signed, 4)})
            if signed <= zfight_epsilon:
                fa = [f for p in a["parts"] for f in _faces(p, a["front_only"])]
                fb = [f for p in b["parts"] for f in _faces(p, b["front_only"])]
                hit = coplanar_overlap(fa, fb, zfight_epsilon)
                if hit:
                    zfights.append({**row, **hit})
    penetrations.sort(key=lambda r: -r["depth"])
    gaps.sort(key=lambda r: r["distance"])
    zfights.sort(key=lambda r: -r["overlap_area"])
    return dict(penetrations=_sample(penetrations), contacts=_sample(contacts), gaps=_sample(gaps),
                z_fighting=_sample(zfights))


# --------------------------------------------------------------------------- #
# display vs world blocks
# --------------------------------------------------------------------------- #
def _samples(part, flat):
    o, a, b, c = part
    steps = [(i + 0.5) / 5 for i in range(5)]
    depth = [0.0] if flat else steps
    return [_add(o, _add(_mul(a, i), _add(_mul(b, j), _mul(c, k)))) for i, j, k in product(steps, steps, depth)]


def contact_with_blocks(display, grid, region, server, tolerance, zfight_epsilon, gap_max):
    """Classify one display against the scanned block grid. `region` is the (lo, hi) cell box that was read."""
    row = _short(display)
    row["risks"] = list(display["risks"])
    if not display["confidence"]:
        return {**row, "status": "unknown"}
    if display["billboard"] != "fixed":
        return {**row, "status": "orientation_dependent"}
    if not display["parts"]:
        return {**row, "status": "unknown"}
    lo, hi = display["bounds"]
    reach = gap_max + tolerance
    cell_lo = [math.floor(lo[i] - reach) for i in range(3)]
    cell_hi = [math.floor(hi[i] + reach) for i in range(3)]
    complete = all(cell_lo[i] >= region[0][i] and cell_hi[i] <= region[1][i] for i in range(3))
    cell_lo = [max(cell_lo[i], region[0][i]) for i in range(3)]
    cell_hi = [min(cell_hi[i], region[1][i]) for i in range(3)]
    cells = math.prod(max(0, cell_hi[i] - cell_lo[i] + 1) for i in range(3))
    if cells > MAX_CONTACT_CELLS:
        return {**row, "status": "unknown", "reason": f"display spans {cells} cells, limit {MAX_CONTACT_CELLS}"}

    nearest, nearest_conf, nearest_pos = math.inf, None, None
    zfight = None
    solids = {}
    unreadable = 0
    own_faces = [f for p in display["parts"] for f in _faces(p, display["front_only"])]
    for cell in product(*(range(cell_lo[i], cell_hi[i] + 1) for i in range(3))):
        state = grid.get(cell)
        if state is None:
            unreadable += 1
            continue
        boxes, conf, opaque = block_boxes(*server.parse_state(state))
        if not boxes:
            continue
        solids[cell] = (boxes, conf, opaque)
        for blo, bhi in boxes:
            part = _axis_part(_add(cell, blo), _add(cell, bhi))
            signed = min(separation(p, part) for p in display["parts"])
            better_conf = conf == EXACT and nearest_conf != EXACT
            if signed < nearest - 1e-9 or (abs(signed - nearest) <= 1e-9 and better_conf):
                nearest, nearest_conf, nearest_pos = signed, conf, cell
            if signed <= zfight_epsilon:
                exposed = []
                for n, quad in _faces(part):
                    axis = max(range(3), key=lambda k: abs(n[k]))
                    face_on_cell_edge = abs(quad[0][axis] - (cell[axis] + (n[axis] > 0))) < 1e-9
                    neighbour = tuple(cell[k] + (round(n[k]) if face_on_cell_edge else 0) for k in range(3))
                    other = grid.get(neighbour) if face_on_cell_edge else None
                    if other is not None:
                        nboxes, nconf, nopaque = block_boxes(*server.parse_state(other))
                        if nopaque and nconf == EXACT and nboxes == [_CUBE]:
                            continue  # hidden face, cannot flicker
                    exposed.append((n, quad))
                hit = coplanar_overlap(own_faces, exposed, zfight_epsilon)
                if hit and (zfight is None or hit["overlap_area"] > zfight["overlap_area"]):
                    zfight = {**hit, "block": list(cell), "state": state,
                              "confidence": _weaker(display["confidence"], conf)}

    points = [p for part in display["parts"] for p in _samples(part, display["front_only"])]

    def inside(point, exact_only):
        for delta in product((-1e-6, 1e-6), repeat=3):
            probe = _add(point, delta)
            cell = tuple(math.floor(v) for v in probe)
            found = solids.get(cell)
            if not found:
                return False
            boxes, conf, opaque = found
            if exact_only and not (conf == EXACT and opaque):
                return False
            if conf == EXACT and not opaque:
                return False
            if not any(all(blo[k] <= probe[k] - cell[k] <= bhi[k] for k in range(3)) for blo, bhi in boxes):
                return False
        return True

    buried = sum(inside(p, True) for p in points) / len(points)
    maybe = sum(inside(p, False) for p in points) / len(points)
    row["buried_fraction"] = round(buried, 3)
    if maybe > buried:
        row["possibly_buried_fraction"] = round(maybe, 3)
    if nearest_pos is not None:
        row["nearest_block"] = {"pos": list(nearest_pos), "state": grid[nearest_pos],
                                "confidence": _weaker(display["confidence"], nearest_conf)}
    if zfight:
        row["z_fighting"] = zfight
    if not complete or unreadable:
        row["coverage"] = "partial"

    if buried >= 0.999:
        status = "buried"
    elif maybe >= 0.999:
        status = "possibly_buried"
    elif nearest < -tolerance:
        status = "penetrating"
        row["depth"] = round(-nearest, 4)
    elif nearest <= tolerance:
        status = "touching"
        row["distance"] = round(max(nearest, 0), 4)
    elif nearest <= gap_max:
        status = "gap"
        row["distance"] = round(nearest, 4)
    elif not complete or unreadable:
        status = "unknown"
        row["reason"] = "blocks around the display were not all read"
    else:
        status = "floating"
    return {**row, "status": status}


# --------------------------------------------------------------------------- #
# state-aware mirror
# --------------------------------------------------------------------------- #
def _flip_direction(word, axis):
    pair = ("east", "west") if axis == "x" else ("north", "south")
    if word == pair[0]:
        return pair[1]
    if word == pair[1]:
        return pair[0]
    return word


_LEFT_RIGHT = {"left": "right", "right": "left", "inner_left": "inner_right", "inner_right": "inner_left",
               "outer_left": "outer_right", "outer_right": "outer_left"}


def _mirror_rail(value, axis):
    words = [_flip_direction(w, axis) for w in value.split("_")]
    if words[0] == "ascending":
        return "_".join(words)
    for straight in ("north_south", "east_west"):
        if set(words) == set(straight.split("_")):
            return straight
    order = {"north": 0, "south": 0, "east": 1, "west": 1}
    return "_".join(sorted(words, key=lambda w: order.get(w, 2)))


def mirror_props(ident, props, axis):
    """Block properties after reflecting east<->west (axis x) or north<->south (axis z)."""
    name = _name(ident)
    out = {}
    for key, value in props.items():
        new_key = _flip_direction(key, axis)
        new = value
        if key in ("facing", "horizontal_facing"):
            new = _flip_direction(value, axis)
        elif key == "orientation":
            new = "_".join(_flip_direction(w, axis) for w in value.split("_"))
        elif key == "shape" and name.endswith("rail"):
            new = _mirror_rail(value, axis)
        elif key in ("shape", "hinge", "side_chain") or (key == "type" and name.endswith("chest")):
            new = _LEFT_RIGHT.get(value, value)
        elif key == "rotation" and str(value).isdigit():
            new = str(((16 if axis == "x" else 8) - int(value)) % 16)
        out[new_key] = new
    return out


def _state_text(ident, props):
    if not props:
        return ident
    return ident + "[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]"


def _match_displays(displays, axis, plane, tolerance=0.03):
    index = 0 if axis == "x" else 2

    def reflect(p):
        q = list(p)
        q[index] = 2 * plane - q[index]
        return tuple(q)

    def same(a, b):
        if a["kind"] != b["kind"] or a["content"] != b["content"] or a["billboard"] != b["billboard"]:
            return False
        if a["billboard"] != "fixed":
            return math.dist(reflect(a["pos"]), b["pos"]) <= tolerance
        ca = [reflect(c) for part in a["parts"] for c in _corners(part)]
        cb = [c for part in b["parts"] for c in _corners(part)]
        if not ca or not cb:
            return math.dist(reflect(a["pos"]), b["pos"]) <= tolerance
        allowed = tolerance + max(a["slack"], b["slack"])
        if any(min(math.dist(p, q) for q in cb) > allowed for p in ca):
            return False
        if any(min(math.dist(p, q) for q in ca) > allowed for p in cb):
            return False
        if a["front_only"]:
            fa, fb = _faces(a["parts"][0], True), _faces(b["parts"][0], True)
            if fa and fb:
                # A readable copy keeps det > 0, so its front normal is the reflected normal.
                expected = list(fa[0][0])
                expected[index] *= -1
                return _dot(expected, fb[0][0]) > 0.99
        return True

    usable = [d for d in displays if d["confidence"]]
    unknown = [d["uuid"] for d in displays if not d["confidence"]]
    free = list(range(len(usable)))
    matched, unmatched = 0, []
    while free:
        i = free.pop(0)
        a = usable[i]
        if same(a, a):
            matched += 1
            continue
        partner = next((j for j in free if same(a, usable[j]) and same(usable[j], a)), None)
        if partner is None:
            unmatched.append(_short(a))
        else:
            free.remove(partner)
            matched += 2
    return dict(tracked=len(displays), matched=matched, unmatched=_sample(unmatched), unknown=_sample(unknown))


def mirror_report(server, grid, entities, lo, hi, axis):
    """Additional check_geometry fields: oriented block-state and display symmetry."""
    index = 0 if axis == "x" else 2
    differences, centre = [], []
    for p, state in grid.items():
        q = list(p)
        q[index] = lo[index] + hi[index] - p[index]
        q = tuple(q)
        if p > q or server.is_air(state):
            continue
        ident, props = server.parse_state(state)
        other, actual = server.parse_state(grid[q])
        if ident != other:
            continue
        expected = mirror_props(ident, props, axis)
        wrong = {k: [expected.get(k), actual.get(k)] for k in sorted(expected.keys() | actual.keys())
                 if k not in VOLATILE and expected.get(k) != actual.get(k)}
        if not wrong:
            continue
        if p == q:
            centre.append(dict(pos=list(p), actual=state, mirrored=_state_text(ident, expected), properties=wrong))
        else:
            differences.append(dict(pair=[list(p), list(q)], expected=_state_text(ident, expected),
                                    actual=grid[q], properties=wrong))
    displays = [describe_display(e, server) for e in entities.values() if e["type"].endswith("_display")]
    plane = (lo[index] + hi[index] + 1) / 2
    return dict(
        state_mirror_differences=_sample(differences),
        center_plane_asymmetries=_sample(centre),
        display_mirror=dict(plane=plane, **_match_displays(displays, axis, plane)),
        state_scope=("Properties are reflected before comparison (facing, stair shape, rail shape, door hinge, chest "
                     "halves, side connections, sign rotation; axis is invariant). Ignored: " + ", ".join(sorted(VOLATILE))
                     + ". Displays match on kind, content and transformed bounds within 0.03; texture orientation "
                     "and displays anchored outside the box are not compared."),
    )


# --------------------------------------------------------------------------- #
# tools
# --------------------------------------------------------------------------- #
def tools(server):
    g = DisplayGeometry(server)
    xyz = server.XYZ
    props = {
        "from": xyz, "to": xyz,
        "tag": {"type": "string", "description": "Only displays carrying this scoreboard tag."},
        "tolerance": {"type": "number", "minimum": 0, "maximum": 0.25, "default": 0.01,
                      "description": "Distance/depth in blocks still counted as touching."},
        "zfight_epsilon": {"type": "number", "minimum": 0, "maximum": 0.05, "default": 0.002,
                           "description": "Max offset between same-facing overlapping faces to report z-fighting."},
        "gap_max": {"type": "number", "minimum": 0, "maximum": 2, "default": 0.25,
                    "description": "Separations up to this are reported as gaps."},
    }
    definitions = []

    def register(name, help_text, extra):
        def handle(args):
            server.settle()
            for key in ("from", "to"):
                if key not in args:
                    raise server.ToolInput(f"Missing {key}")
            try:
                result = getattr(g, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema({**props, **extra}, ["from", "to"])))

    register("check_display_geometry",
             "Read-only. Real transformed bounds of display entities anchored in the box (position, yaw/pitch, "
             "translation, both quaternions, non-uniform scale) and display-to-display penetrations, contacts, gaps, "
             "z-fighting and visibility risks. Each finding carries confidence exact/assumed/estimated.", {})
    register("check_visual_contact",
             "Read-only. Classify each display anchored in the box against the world blocks around it: buried, "
             "penetrating, touching, gap, floating, touching_display or unknown, plus z-fighting with exposed block "
             "faces. Confirm assumed/estimated findings with a screenshot.",
             {"pad": {"type": "integer", "minimum": 0, "maximum": 8, "default": 2,
                      "description": "Extra blocks read around the box for support and obstruction."}})
    return definitions


class DisplayGeometry:
    def __init__(self, server):
        self.s = server

    def options(self, args):
        out = {}
        for key, default, top in (("tolerance", 0.01, 0.25), ("zfight_epsilon", 0.002, 0.05), ("gap_max", 0.25, 2.0)):
            value = args.get(key, default)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= top:
                raise ValueError(f"{key} must be a number in 0..{top}")
            out[key] = float(value)
        return out

    def box(self, args, pad=0):
        a, b = (self.s.pos_arg(args, k) for k in ("from", "to"))
        lo = tuple(min(x, y) - pad for x, y in zip(a, b))
        hi = tuple(max(x, y) + pad for x, y in zip(a, b))
        n = math.prod(y - x + 1 for x, y in zip(lo, hi))
        if n > MAX_CELLS:
            what = f" including pad={pad}" if pad else ""
            raise ValueError(f"{n} cells{what}, split into boxes of at most {MAX_CELLS}")
        return lo, hi

    def displays(self, lo, hi, tag):
        scan = self.s.mod_tool("scan_region", {"from": lo, "to": hi, "include_tags": False,
                                               "include_entities": True, "display_data": True}, timeout=45)
        found = [describe_display(e, self.s) for e in scan.get("entities", []) if e["type"].endswith("_display")]
        if tag:
            found = [d for d in found if tag in d["tags"]]
        found.sort(key=lambda d: str(d["uuid"]))
        return scan, found

    def check_display_geometry(self, args):
        options = self.options(args)
        lo, hi = self.box(args)
        _, found = self.displays(lo, hi, args.get("tag"))
        checked = found[:MAX_DISPLAYS]
        risks = [dict(uuid=d["uuid"], kind=d["kind"], risk=r) for d in checked for r in d["risks"]]
        result = dict(
            displays=len(found), kinds=dict(Counter(d["kind"] for d in found)),
            bounds=_sample([_short(d) for d in checked]),
            **analyze_displays(checked, **options),
            visibility_risks=_sample(risks),
            model_limits=MODEL_LIMITS,
            scope="Displays whose anchor is tracked by the client inside the box. Display-to-display only; "
                  "use check_visual_contact for blocks.",
        )
        if len(found) > MAX_DISPLAYS:
            result["incomplete"] = f"only {MAX_DISPLAYS}/{len(found)} displays analysed, shrink the box or pass tag"
        return result

    def check_visual_contact(self, args):
        options = self.options(args)
        pad = args.get("pad", 2)
        if type(pad) is not int or not 0 <= pad <= 8:
            raise ValueError("pad must be an integer in 0..8")
        lo, hi = self.box(args)
        region = self.box(args, pad)
        _, found = self.displays(lo, hi, args.get("tag"))
        checked = found[:MAX_DISPLAYS]
        scan = self.s.mod_tool("scan_region", {"from": region[0], "to": region[1], "include_tags": False,
                                               "include_entities": False}, timeout=45)
        grid = {(x, y, z): state for x, y, z, state in self.s.scan_cells(scan) if state}
        rows = [contact_with_blocks(d, grid, region, self.s, **options) for d in checked]

        # A part of a composite prop is not floating when it rests on a sibling display.
        pairs = analyze_displays(checked, **options)
        by_id = {d["uuid"]: d for d in checked}
        for row in rows:
            if row["status"] not in ("floating", "gap"):
                continue
            me = by_id[row["uuid"]]
            touching = [o["uuid"] for o in checked if o is not me and o["parts"] and o["confidence"]
                        and _aabb_gap(me["bounds"], o["bounds"]) <= options["tolerance"]
                        and min(separation(p, q) for p in me["parts"] for q in o["parts"]) <= options["tolerance"]]
            if touching:
                row["touches_displays"] = touching[:10]
                if row["status"] == "floating":
                    row["status"] = "touching_display"

        order = ["buried", "possibly_buried", "floating", "penetrating", "gap", "unknown", "orientation_dependent",
                 "touching_display", "touching"]
        rows.sort(key=lambda r: ("z_fighting" not in r, order.index(r["status"])))
        result = dict(
            displays=len(found), statuses=dict(Counter(r["status"] for r in rows)),
            results=_sample(rows, 40),
            display_z_fighting=pairs["z_fighting"],
            model_limits=MODEL_LIMITS,
            scope=f"Displays anchored in the box against blocks read with pad={pad}. Statuses are geometric: "
                  "penetrating or gap can be intended (embedded trim, wall clearance). No occlusion from a camera "
                  "is computed; confirm with a screenshot.",
        )
        if len(found) > MAX_DISPLAYS:
            result["incomplete"] = f"only {MAX_DISPLAYS}/{len(found)} displays analysed, shrink the box or pass tag"
        return result
