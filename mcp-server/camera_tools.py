"""Pictures from client-only camera positions: single shots, orbits, rooms and close-ups.

This module only decides where the camera goes. The mod's camera_session tool moves the view, checks each
candidate position against the loaded world, takes the pictures and gives the view back.
"""
from __future__ import annotations

import base64
import json
import math

import architecture as arch
import diagnostics
import views

MOD_TOOL = "camera_session"
SESSION_SHOTS = 12          # the mod's limit for one session
EYE = 1.62
TIMES = ("sunrise", "morning", "day", "noon", "sunset", "night", "midnight")
COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
# Outward normal of each face as (azimuth, elevation); azimuth 0 is north (-Z), 90 is east (+X).
FACES = {"north": (0, 0), "east": (90, 0), "south": (180, 0), "west": (270, 0), "up": (180, 90)}


def tools(server):
    xyz = server.XYZ
    point = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    number = lambda lo, hi, **more: {"type": "number", "minimum": lo, "maximum": hi, **more}
    integer = lambda lo, hi, **more: {"type": "integer", "minimum": lo, "maximum": hi, **more}
    boolean = {"type": "boolean"}
    time_value = {"anyOf": [{"type": "string", "enum": list(TIMES)}, integer(0, 23999)],
                  "description": "Time of day for the picture only, changed on this client and put back. Overworld only."}
    common = {
        "time": time_value,
        "times": {"type": "array", "items": time_value, "minItems": 1, "maxItems": 4,
                  "description": "Take every view once per time, e.g. [\"day\", \"night\"]. Instead of time."},
        "fov": number(10, 110, description="Vertical field of view in degrees."),
        "wait_ticks": integer(10, 200, description="Client ticks to let a view settle, default 30."),
    }
    note = " The player does not move, nothing is sent to the server, and HUD and chat are not in the picture. Chunks must be loaded."
    definitions = []

    def register(name, help_text, props, required, plan):
        def handle(args):
            try:
                shots, width, columns = plan(server, args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return run(server, name, shots, width, columns)

        definitions.append(dict(name=name, description=help_text + note, handler=handle,
                                inputSchema=server._schema(props, required)))

    register(
        "camera_capture",
        "Photograph from one free camera position: give pos and either look_at or yaw/pitch (yaw 0 south, 90 west; "
        "positive pitch looks down). eye_level=true puts the camera 1.62 above the floor below pos. "
        "times=[\"day\",\"night\"] gives a lighting comparison.",
        {"pos": point, "look_at": point, "yaw": number(-360, 360), "pitch": number(-90, 90), "eye_level": boolean,
         **common, "max_width": integer(128, 1920, description="Width of each picture, default 1024.")},
        ["pos"], plan_capture)
    register(
        "capture_orbit",
        "Photograph a build (block box from..to) from several sides on one contact sheet. Distance is fitted to the box; "
        "a view blocked by terrain tries higher and closer positions. eye_level=true shoots from standing height "
        "on the ground around the box instead. top=true adds a view from above.",
        {"from": xyz, "to": xyz, "views": integer(2, 12, description="Positions around the box, default 6."),
         "start_deg": number(0, 360, description="Compass bearing of the first camera: 0 north, 90 east. Default 0."),
         "elevation_deg": number(-10, 85, description="Camera height as an angle above the box centre, default 25."),
         "distance": number(2, 512, description="Blocks from the box centre. Default: fitted."),
         "eye_level": boolean, "top": boolean, **common,
         "tile_width": integer(256, 960, description="Width of each picture, default 512.")},
        ["from", "to"], plan_orbit)
    register(
        "capture_rooms",
        "Photograph rooms from the inside at standing height. Give from/to around a building to detect its rooms "
        "(walls, floor and roof included), or rooms=[{name, from, to}] with the interior air box of each room, "
        "from.y being the first air layer above the floor. A corner that is inside furniture moves towards the middle.",
        {"from": xyz, "to": xyz,
         "rooms": {"type": "array", "minItems": 1, "maxItems": 12, "items": server._schema(
             {"name": {"type": "string"}, "from": xyz, "to": xyz}, ["from", "to"])},
         "views_per_room": integer(1, 4, description="Corners per room, opposite corners first. Default 2."),
         "max_rooms": integer(1, 12, description="Largest detected rooms first, default 6."), **common,
         "tile_width": integer(256, 960, description="Width of each picture, default 512.")},
        [], plan_rooms)
    register(
        "capture_detail",
        "Close-up of one block (pos) or a small box (from..to). faces picks the sides to look at; without it the four "
        "diagonals are tried. Views whose sight line is blocked are skipped unless allow_occluded=true.",
        {"pos": xyz, "from": xyz, "to": xyz,
         "faces": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string", "enum": list(FACES)}},
         "allow_occluded": boolean, **common,
         "tile_width": integer(256, 1280, description="Width of each picture, default 640.")},
        [], plan_detail)
    return definitions


# --------------------------------------------------------------------------- #
# arguments
# --------------------------------------------------------------------------- #
def number_arg(args, key, default, lo, hi):
    value = args.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise ValueError(f"'{key}' must be a number from {lo} to {hi}")
    return value


def whole_arg(args, key, default, lo, hi):
    value = number_arg(args, key, default, lo, hi)
    if value != int(value):
        raise ValueError(f"'{key}' must be a whole number")
    return int(value)


def flag(args, key):
    value = args.get(key, False)
    if value is None:
        return False
    if type(value) is not bool:
        raise ValueError(f"'{key}' must be true or false")
    return value


def point_arg(args, key):
    value = args.get(key)
    if (not isinstance(value, (list, tuple)) or len(value) != 3 or
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value)):
        raise ValueError(f"'{key}' must be [x, y, z]")
    return [float(v) for v in value]


def box_arg(server, args):
    """Block corners as a continuous box: the far side of the last block is included."""
    a, b = server.pos_arg(args, "from"), server.pos_arg(args, "to")
    return [float(min(a[i], b[i])) for i in range(3)], [float(max(a[i], b[i]) + 1) for i in range(3)]


def time_args(args):
    """The times to photograph; [None] means leave the time alone."""
    if args.get("time") is not None and args.get("times") is not None:
        raise ValueError("Give time or times, not both")
    values = args.get("times") if args.get("times") is not None else [args.get("time")]
    if not isinstance(values, list) or not 1 <= len(values) <= 4:
        raise ValueError("'times' must list 1 to 4 times")
    for value in values:
        if value is None and args.get("times") is None:
            continue
        named = isinstance(value, str) and value in TIMES
        ticks = type(value) is int and 0 <= value <= 23999
        if not named and not ticks:
            raise ValueError(f"A time must be 0..23999 or one of {', '.join(TIMES)}")
    return values


def finish_shots(args, shots, default_fov=None):
    """Apply fov, wait and times. Times vary slowest, so the clock changes as rarely as possible."""
    fov = number_arg(args, "fov", default_fov, 10, 110)
    wait = whole_arg(args, "wait_ticks", 30, 10, 200)
    out = []
    for time in time_args(args):
        for shot in shots:
            item = {**shot, "wait_ticks": wait}
            if fov is not None:
                item["fov"] = fov
            if time is not None:
                item["time"] = time
                item["label"] += f" @ {time}"
            out.append(item)
    if out:
        # The first view may look at chunk sections that have never been drawn.
        out[0]["wait_ticks"] = min(200, wait * 2)
    return out


def rounded(p):
    return [round(v, 2) for v in p]


def around(centre, azimuth, elevation, distance):
    a, e = math.radians(azimuth), math.radians(elevation)
    flat = math.cos(e) * distance
    return rounded([centre[0] + math.sin(a) * flat, centre[1] + math.sin(e) * distance, centre[2] - math.cos(a) * flat])


def fit_distance(lo, hi, fov, margin=1.08):
    radius = math.dist(lo, hi) / 2
    return max(3.0, radius * margin / math.sin(math.radians(fov) / 2))


def inflated(lo, hi, by):
    return [rounded([v - by for v in lo]), rounded([v + by for v in hi])]


# --------------------------------------------------------------------------- #
# the four plans: each returns (shots, picture width, sheet columns)
# --------------------------------------------------------------------------- #
def plan_capture(server, args):
    pos = point_arg(args, "pos")
    has_look = args.get("look_at") is not None
    has_angle = args.get("yaw") is not None or args.get("pitch") is not None
    if has_look == has_angle:
        raise ValueError("Give either look_at or yaw/pitch")
    shot = {"label": "camera", "pos": rounded(pos)}
    if has_look:
        shot["look_at"] = rounded(point_arg(args, "look_at"))
    else:
        shot["yaw"] = number_arg(args, "yaw", 0, -360, 360)
        shot["pitch"] = number_arg(args, "pitch", 0, -90, 90)
    if flag(args, "eye_level"):
        shot["label"] = "eye level"
        shot["eye_level"] = True
    shots = finish_shots(args, [shot])
    return shots, whole_arg(args, "max_width", 1024, 128, 1920), min(2, len(shots))


def plan_orbit(server, args):
    lo, hi = box_arg(server, args)
    count = whole_arg(args, "views", 6, 2, 12)
    start = number_arg(args, "start_deg", 0, 0, 360)
    elevation = number_arg(args, "elevation_deg", 25, -10, 85)
    fov = number_arg(args, "fov", 60, 10, 110)
    eye_level = flag(args, "eye_level")
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    distance = number_arg(args, "distance", fit_distance(lo, hi, fov), 2, 512)
    target = inflated(lo, hi, 0.5)
    shots = []
    for n in range(count):
        azimuth = (start + n * 360 / count) % 360
        label = f"{COMPASS[round(azimuth / 45) % 8]} {round(azimuth)}"
        if eye_level:
            # Stand outside the footprint. The mod drops each candidate onto the floor below it.
            flat = max(distance * 0.8, math.hypot(hi[0] - lo[0], hi[2] - lo[2]) / 2 + 2)
            look = rounded([centre[0], lo[1] + min(hi[1] - lo[1], 6) / 2, centre[2]])
            candidates = []
            for scale, drop_from in ((1, 6), (0.8, 6), (1.25, 6), (1, 20)):
                p = around(centre, azimuth, 0, flat * scale)
                candidates.append([p[0], lo[1] + drop_from, p[2]])
            shots.append({"label": f"{label}, eye level", "candidates": candidates, "look_at": look,
                          "target": target, "eye_level": True})
        else:
            ladder = [(elevation, 1), (elevation, 0.8), (elevation + 15, 1), (elevation + 30, 0.9), (elevation + 50, 0.85)]
            shots.append({"label": label, "look_at": rounded(centre), "target": target,
                          "candidates": [around(centre, azimuth, min(e, 88), distance * k) for e, k in ladder]})
    if flag(args, "top"):
        above = max(distance, hi[1] - centre[1] + 4)
        shots.append({"label": "from above, north up", "look_at": rounded([centre[0], lo[1], centre[2]]),
                      "pos": rounded([centre[0], centre[1] + above, centre[2] + 0.05])})
    shots = finish_shots({**args, "fov": fov}, shots)
    check_total(shots)
    return shots, whole_arg(args, "tile_width", 512, 256, 960), columns_for(len(shots))


def plan_rooms(server, args):
    given = args.get("rooms")
    boxed = args.get("from") is not None or args.get("to") is not None
    if (given is not None) == boxed:
        raise ValueError("Give either rooms or from/to")
    per_room = whole_arg(args, "views_per_room", 2, 1, 4)
    limit = whole_arg(args, "max_rooms", 6, 1, 12)
    if given is not None:
        if not isinstance(given, list) or not 1 <= len(given) <= 12:
            raise ValueError("'rooms' must list 1 to 12 rooms")
        rooms = []
        for n, room in enumerate(given):
            if not isinstance(room, dict):
                raise ValueError("Each room must be {name, from, to}")
            lo, hi = box_arg(server, room)
            rooms.append((str(room.get("name") or f"room {n + 1}"), lo, hi))
    else:
        rooms = detect_rooms(server, args)[:limit]
    check_total_count(len(rooms) * per_room * len(time_args(args)))
    shots = [shot for room in rooms for shot in room_shots(*room, per_room)]
    shots = finish_shots(args, shots, default_fov=80)
    return shots, whole_arg(args, "tile_width", 512, 256, 960), columns_for(len(shots), per_room)


def detect_rooms(server, args):
    server.settle()
    source = diagnostics.Diagnostics(server).region({"from": args.get("from"), "to": args.get("to")})
    found = arch.interior(source["grid"], source["entities"], {})["rooms"]["examples"]
    if not found:
        raise ValueError("No enclosed room was detected in this box. Include the walls, floor and roof, or pass rooms=[{from, to}].")
    rooms = []
    for room in sorted(found, key=lambda r: (-r["free_cells"], r["id"])):
        first, last = room["bounds"]
        heights = room.get("ceiling_heights") or {}
        height = int(max(heights, key=lambda h: (heights[h], int(h)))) if heights else 3
        lo = [float(first[0]), float(room["feet_y"]), float(first[2])]
        hi = [float(last[0] + 1), float(room["feet_y"] + max(2, height)), float(last[2] + 1)]
        rooms.append((f"room {room['id']}", lo, hi))
    return rooms


def room_shots(name, lo, hi, count):
    height = hi[1] - lo[1]
    eye = lo[1] + min(EYE, height - 0.3)
    mid = [(lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2]
    look = rounded([mid[0], lo[1] + min(1.1, height / 2), mid[1]])
    inset_x, inset_z = min(0.5, (hi[0] - lo[0]) / 4), min(0.5, (hi[2] - lo[2]) / 4)
    west, east, north, south = lo[0] + inset_x, hi[0] - inset_x, lo[2] + inset_z, hi[2] - inset_z
    corners = [("north-west", west, north), ("south-east", east, south), ("north-east", east, north), ("south-west", west, south)]
    shots = []
    for corner, x, z in corners[:count]:
        candidates = [rounded([x + (mid[0] - x) * t, eye, z + (mid[1] - z) * t]) for t in (0, 0.2, 0.4, 0.6, 0.8)]
        shots.append({"label": f"{name}, from {corner}", "candidates": candidates, "look_at": look,
                      "target": inflated(lo, hi, 0.1)})
    return shots


def plan_detail(server, args):
    single = args.get("pos") is not None
    if single == (args.get("from") is not None or args.get("to") is not None):
        raise ValueError("Give either pos or from/to")
    if single:
        p = server.pos_arg(args, "pos")
        lo, hi = [float(v) for v in p], [float(v + 1) for v in p]
    else:
        lo, hi = box_arg(server, args)
    if max(b - a for a, b in zip(lo, hi)) > 32:
        raise ValueError("A detail box is at most 32 blocks on a side. Use capture_orbit for a whole build.")
    fov = number_arg(args, "fov", 50, 10, 110)
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    distance = fit_distance(lo, hi, fov, margin=1.35)
    faces = args.get("faces")
    if faces is None:
        directions = [(COMPASS[a // 45], a, 30) for a in (45, 135, 225, 315)]
    else:
        if not isinstance(faces, list) or not faces or len(set(faces)) != len(faces) or any(f not in FACES for f in faces):
            raise ValueError(f"'faces' must list distinct sides out of {', '.join(FACES)}")
        directions = [(f"{f} face", *FACES[f]) for f in faces]
    target = inflated(lo, hi, 0.35)
    shots = []
    for label, azimuth, elevation in directions:
        if elevation == 90:
            ladder = [(0, 89, 1), (0, 89, 0.75), (0, 70, 1), (0, 70, 0.7)]
        else:
            ladder = [(0, elevation + 12, 1), (0, elevation, 0.75), (25, elevation + 25, 0.9),
                      (-25, elevation + 25, 0.9), (0, elevation + 45, 0.7), (0, elevation, 1.3)]
        shot = {"label": label, "look_at": rounded(centre), "target": target,
                "candidates": [around(centre, azimuth + turn, e, distance * k) for turn, e, k in ladder]}
        if not flag(args, "allow_occluded"):
            shot["require_clear"] = True
        shots.append(shot)
    shots = finish_shots({**args, "fov": fov}, shots)
    check_total(shots)
    return shots, whole_arg(args, "tile_width", 640, 256, 1280), columns_for(len(shots))


def check_total_count(count):
    if count > 2 * SESSION_SHOTS:
        raise ValueError(f"That is {count} pictures and one call takes at most {2 * SESSION_SHOTS}. Ask for fewer views, rooms or times.")


def check_total(shots):
    check_total_count(len(shots))


def columns_for(count, preferred=0):
    if preferred in (2, 3, 4):
        return preferred
    return 1 if count == 1 else 2 if count <= 4 else 3


# --------------------------------------------------------------------------- #
# talking to the mod
# --------------------------------------------------------------------------- #
def run(server, name, shots, width, columns):
    if not server._mod_has(MOD_TOOL):
        raise server.ToolInput(f"{name} needs an MCP Builder mod with the {MOD_TOOL} tool, and the running game has an older one. No picture was taken.")
    server.settle()
    rows, pictures, aborted, restored, moved = [], [], None, True, None
    for offset in range(0, len(shots), SESSION_SHOTS):
        chunk = shots[offset:offset + SESSION_SHOTS]
        seconds = min(170, 10 + sum(s["wait_ticks"] / 20 + 8 for s in chunk))
        try:
            res = server.mod_tool_raw(MOD_TOOL, {"shots": chunk, "max_width": width}, timeout=seconds + 30)
        except server.ModError as exc:
            if not pictures:
                raise
            aborted = str(exc)
            break
        meta, images = parse(res)
        if meta is None:
            raise server.ModError(f"{MOD_TOOL} answered without its report")
        for row in meta.get("shots") or []:
            row = dict(row)
            index = row.pop("image", None)
            if row.get("status") == "ok":
                if type(index) is int and 0 <= index < len(images):
                    pictures.append((str(row.get("label") or "view"), images[index]))
                else:
                    row["status"], row["reason"] = "failed", "the picture was missing from the answer"
            rows.append(row)
        restored = restored and meta.get("restored") is not False
        if meta.get("player_moved") is not None:
            moved = max(moved or 0, meta["player_moved"])
        if meta.get("aborted"):
            aborted = meta["aborted"]
            break

    summary = {"requested": len(shots), "captured": len(pictures), "shots": rows, "restored": restored}
    if moved is not None:
        summary["player_moved"] = moved
    if aborted:
        summary["aborted"] = aborted
    if not restored:
        summary["warning"] = "The game reported that it could not fully restore the view or the client time. Look at the game."
    if not pictures:
        reasons = sorted({r["reason"] for r in rows if r.get("reason")})
        why = aborted or "; ".join(reasons) or "no picture came back"
        raise server.ToolInput(f"No picture was taken: {why}\n" + json.dumps(summary, ensure_ascii=False))

    images = [data for _, data in pictures]
    if len(pictures) > 1:
        try:
            images = [views.sheet(pictures, columns)]
        except ImportError:
            summary["note"] = "Pillow is not installed, so the views come as separate pictures"
    content = [{"type": "text", "text": json.dumps(summary, ensure_ascii=False)}]
    content += [{"type": "image", "mimeType": "image/png", "data": base64.b64encode(p).decode()} for p in images]
    return {"content": content, "isError": False}


def parse(res):
    meta, images = None, []
    for item in res.get("content") or []:
        if item.get("type") == "text" and meta is None:
            try:
                meta = json.loads(item.get("text") or "")
            except json.JSONDecodeError:
                continue
        elif item.get("type") == "image" and item.get("data"):
            images.append(base64.b64decode(item["data"]))
    return (meta if isinstance(meta, dict) else None), images
