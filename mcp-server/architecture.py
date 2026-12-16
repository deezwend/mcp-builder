"""Architectural measurements on a complete, bounded client scan or virtual overlay."""
from collections import Counter, defaultdict, deque
from itertools import product
import heapq
import math
import design

AIR = "minecraft:air"
DIR = design.DIRS
H = tuple(list(DIR.values())[:4])
ALL = tuple(DIR.values())
UP = DIR["up"]
DOWN = DIR["down"]


def add(p, d, k=1):
    return p[0]+k*d[0], p[1]+k*d[1], p[2]+k*d[2]


def name(s):
    return s.split("[", 1)[0].split(":")[-1]


def summary(items, limit=20):
    return {"count": len(items), "examples": items[:limit]}


def components(points, steps):
    left = set(points)
    while left:
        seed = left.pop()
        group = {seed}
        queue = [seed]
        while queue:
            p = queue.pop()
            for v in steps:
                q = add(p, v)
                if q in left:
                    left.remove(q)
                    group.add(q)
                    queue.append(q)
        yield group


def bounds(points):
    return [list(map(min, zip(*points))), list(map(max, zip(*points)))]


def empty(s):
    return design.is_air(s) or name(s) in ("light", "structure_void")


def clear(s):
    return s is not None and (empty(s) or name(s).endswith(("_carpet", "_pressure_plate", "_banner",
                                                          "_sign", "torch", "rail", "_button")))


def surface(s):
    return s is not None and not empty(s) and design._floor_top(s) and name(s) not in ("water", "lava")


def interior(grid, entities=(), options=None):
    """Segment by walkable floor level, cutting at door planes. Edge contact marks open areas."""
    opt = options or {}
    lo, hi = bounds(grid)
    ids = {p: name(s) for p, s in grid.items() if not empty(s)}
    get = lambda p: ids.get(p, "")
    props = lambda p: design.parse_state(grid.get(p, ""))[1]
    issues = []
    room_map = {}
    by_room = defaultdict(Counter)
    counts = Counter()
    critical = 0

    def flag(kind, p, severity="WARN", **extra):
        nonlocal critical
        critical += int(severity == "FAIL")
        local = {room_map[q] for q in [p]+[add(p, v) for v in ALL] if q in room_map}
        for rid in local:
            by_room[rid][kind] += 1
        counts[kind] += 1
        if counts[kind] <= 8:
            issues.append(dict(kind=kind, pos=p, severity=severity, rooms=sorted(local), **extra))

    ceilings = {}
    columns = defaultdict(list)
    for x, y, z in ids:
        columns[x, z].append(y)
    for key, ys in columns.items():
        last = None
        for y in range(hi[1], lo[1]-1, -1):
            p = key[0], y, key[1]
            if last is not None:
                ceilings[p] = last-y
            if p in ids and (surface(grid[p]) or get(p).endswith(("_slab", "_stairs", "glass"))):
                last = y

    cushions = {tuple(e["block_pos"]) for e in entities if e.get("type") == "minecraft:cushion" and "block_pos" in e}
    backs, seats = set(), []
    for p, n in ids.items():
        if p in cushions and n.endswith("_stairs"):
            flag("stair_instead_of_seat_slab", p)
        if not n.endswith("_slab") or props(p).get("type", "bottom") != "bottom":
            continue
        for facing, v in list(DIR.items())[:4]:
            back = add(p, v)
            if not get(back).endswith("_door"):
                continue
            sides = [d for d in H if not (d[0]*v[0]+d[2]*v[2])]
            if p not in cushions and not all(get(add(p, d)).endswith("_shelf") for d in sides):
                continue
            backs.add(back)
            seats.append({"seat": p, "faces": design.OPPOSITE[facing], "cushion_observed": p in cushions})
            if props(back).get("open") == "true" or props(back).get("facing") != facing or get(add(back, UP)) != get(back):
                flag("chair_back", back)
            for d in sides:
                arm = add(p, d)
                if not get(arm).endswith("_shelf") or DIR.get(props(arm).get("facing")) != d:
                    flag("chair_arm", arm)
            if entities and p not in cushions:
                flag("cushion_not_observed", p)
            break

    doors = {p for p, n in ids.items() if n.endswith("_door") and props(p).get("half", "lower") == "lower"} - backs
    floors, low, steps = set(), [], []
    headroom = int(opt.get("headroom", 2))
    if not 2 <= headroom <= 6:
        raise ValueError("headroom must be 2..6")
    for base, n in ids.items():
        p = add(base, UP)
        if n.endswith("_stairs") and props(base).get("half", "bottom") == "bottom":
            steps.append(base)
        if not surface(grid[base]) or not clear(grid.get(p)) or add(p, UP) not in grid:
            continue
        if not clear(grid[add(p, UP)]):
            low.append(p)
            if any(clear(grid.get(add(p, v))) for v in H):
                flag("low_headroom", p, obstruction=add(p, UP))
            continue
        if headroom > 2 and ceilings.get(p, headroom) < headroom:
            flag("below_requested_height", p)
        floors.add(p)

    room_map, rooms, groups, open_areas = {}, [], [], []
    narrow = []
    for area in sorted(components(floors, H), key=lambda g: min(g)):
        border = any(p[0] in (lo[0], hi[0]) or p[2] in (lo[2], hi[2]) for p in area)
        roof = sum(p in ceilings for p in area)
        perimeter = {add(p, d) for p in area for d in H if add(p, d) not in area}
        walls = {q for q in perimeter if q in ids and q not in doors}
        if border or (not roof and len(walls | (doors & perimeter)) < len(perimeter)*0.65):
            open_areas.append(dict(bounds=bounds(area), cells=len(area), touches_boundary=border))
            continue
        rid = len(rooms)+1
        room_map.update(dict.fromkeys(area, rid))
        groups.append(area)
        heights = Counter(ceilings[p] for p in area if p in ceilings)
        rooms.append(dict(id=rid, feet_y=min(area)[1], bounds=bounds(area), free_cells=len(area),
                          ceiling_heights=dict(heights), roofed_cells=roof, doors=[], adjacent=[],
                          target=min(area), wall_contacts=len(walls)))
    graph = defaultdict(set)
    entrances, blocked = [], []
    for p in sorted(doors):
        v = DIR.get(props(p).get("facing", "north"), H[0])
        sides = [add(p, v, i) for i in (-1, 1)]
        linked = {room_map[q] for q in sides if q in room_map}
        for rid in linked:
            rooms[rid-1]["doors"].append(p)
        obstacles = [q for q in sides if q in grid and q not in floors and q not in doors and not clear(grid.get(q))
                     and not get(q).endswith(("_stairs", "_slab"))]
        if any(clear(grid.get(q)) and clear(grid.get(add(q, DOWN))) for q in sides):
            flag("drop_at_door", p)
        if obstacles:
            blocked.append(p)
            flag("blocked_door", p, "FAIL", obstacles=obstacles)
            continue
        if any(q not in grid for q in sides):
            flag("door_at_scan_boundary", p)
        if len(linked) == 1 and any(q in floors and q not in room_map for q in sides):
            entrances.append(p)
        if props(p).get("open") != "true" and get(p).endswith("iron_door"):
            flag("requires_activation", p)
            continue
        for rid in linked:
            graph[rid].update(linked-{rid})
    for i, area in enumerate(groups):
        room = rooms[i]
        room["adjacent"] = sorted(graph[i+1])
        edge = {add(p, v) for p in area for v in H} - area
        if not room["doors"] and not any(get(p).endswith(("_stairs", "ladder", "scaffolding")) for p in edge):
            flag("no_detected_entry", min(area))
        furniture = [q for q in edge if get(q).endswith(("_bed", "chest", "barrel", "_shelf", "table",
                                                        "lectern", "_slab", "scaffolding", "furnace", "bookshelf"))]
        holes = [p for p in edge if clear(grid.get(p)) and clear(grid.get(add(p, DOWN)))
                 and sum(add(p, v) in area for v in H) >= 3]
        for p in holes:
            flag("floor_hole", p)
        room["floor_holes"] = summary(holes)
        room["fixtures"] = dict(Counter(get(p) for p in furniture))
        room["furniture_fraction"] = round(len(furniture)/(len(area)+len(furniture)), 3)
        if len(area) >= 20 and not furniture:
            flag("large_unfurnished_area", min(area), cells=len(area))
        if room["furniture_fraction"] > 0.45:
            flag("crowded_room", min(area))
        for p in sorted(area):
            if any(all(add(p, v, k) in ids and add(p, v, k) not in doors for k in (-1, 1))
                   for v in (H[0], H[2])):
                narrow.append(p)
        room["target"] = max(sorted(area), key=lambda p: sum(add(p, d) in area for d in H))
    for part in components(narrow, H):
        if len(part) >= 2:
            flag("one_wide_corridor", min(part), cells=len(part))

    windows, rods, lamps, clutter, covered, stairs_blocked = [], [], [], [], [], []
    bands = defaultdict(list)
    for p, n in ids.items():
        if n.endswith(("glass", "glass_pane")):
            windows.append(p)
            for d in H:
                near = add(p, d)
                if (get(near).endswith(("barrel", "bookshelf", "chest", "furnace", "_shelf"))
                        and add(p, d, 2) in room_map):
                    flag("window_obstructed", near, window=p)
            for d in H:
                if add(p, d) in room_map:
                    axis = 0 if d[0] else 2
                    if not get(add(p, DOWN)).endswith(("glass", "glass_pane")):
                        bands[axis, p[axis], room_map[add(p, d)]].append(p)
                    break
        if n == "end_rod" and props(p).get("facing", "up") in ("up", "down"):
            rods.append(p)
        if n == "candle" or n.endswith("_candle"):
            lamps.append(p)
            if int(props(p).get("candles", "1")) > 1:
                flag("candle_cluster", p)
        if n.endswith(("chest", "barrel", "furnace", "crafting_table", "brewing_stand", "lectern", "_bed")):
            if all(add(p, d) in ids and not clear(grid[add(p, d)]) for d in H):
                clutter.append(p)
                flag("enclosed_fixture", p)
            if n.endswith("chest") and surface(grid.get(add(p, UP))):
                covered.append(p)
                flag("chest_lid_risk", p)
        if n == "decorated_pot" and get(add(p, DOWN)) == "scaffolding":
            if not any(surface(grid.get(add(p, d))) for d in H):
                flag("pot_on_central_table", p)
        if n.endswith(("_wall_banner", "wall_torch", "wall_sign")):
            v = DIR.get(props(p).get("facing"))
            if v and clear(grid.get(add(p, v, -1))):
                flag("unsupported_wall_decor", p, "FAIL")
    if len(lamps) > 1:
        flag("multiple_candle_locations", min(lamps), locations=len(lamps))
    for ps in bands.values():
        if len(ps) >= 2:
            sill = Counter(p[1] for p in ps).most_common(1)[0][0]
            for p in ps:
                if p[1] != sill:
                    flag("window_sill_alignment", p, common_y=sill)
    for run in components(rods, (UP, DOWN)):
        top, bottom = add(max(run), UP), add(min(run), DOWN)
        if clear(grid.get(top)) or clear(grid.get(bottom)):
            flag("unfinished_end_rod", min(run), check_ends=[bottom, top])
        elif top not in grid or bottom not in grid:
            flag("column_at_boundary", min(run))
    for p in steps:
        v = DIR.get(props(p).get("facing"))
        if not v or not any(add(add(p, v, k), UP, k) in ids and
                            get(add(add(p, v, k), UP, k)).endswith("_stairs") for k in (-1, 1)):
            continue
        landing = add(add(p, v), UP)
        if landing in grid and not clear(grid[landing]) and not get(landing).endswith("_stairs") and landing not in doors:
            stairs_blocked.append(landing)
            flag("blocked_stair_landing", landing, "FAIL", block=get(landing))
    # A row of table surfaces should sit in front of the seat, not behind an arm.
    for chair in seats:
        seat = chair["seat"]
        forward = DIR[chair["faces"]]
        def table_at(p):
            return get(p) == "scaffolding" or (get(p).endswith(("_fence", "_wall"))
                    and get(add(p, UP)).endswith(("_carpet", "_pressure_plate", "_slab")))
        options = [d for d in H if any(table_at(add(seat, d, i)) for i in (1, 2))]
        if options and forward not in options:
            flag("chair_faces_away_from_table", seat)
        if not any(add(seat, d, i) in floors for d in H for i in (1, 2)):
            flag("chair_no_nearby_standing_space", seat)
    for room in rooms:
        room["findings"] = dict(by_room[room["id"]])

    # Proactive, non-failing enrichment hints for signage and micro-props (Dengeli density).
    display_pts = [
        tuple(e.get("pos") or e.get("block_pos"))
        for e in entities
        if str(e.get("type", "")).endswith("_display") and (e.get("pos") or e.get("block_pos"))
    ]

    def has_display_near(pt, radius=1.6):
        return any(
            abs(d[0] - pt[0]) <= radius and abs(d[1] - pt[1]) <= radius and abs(d[2] - pt[2]) <= radius
            for d in display_pts
        )

    chair_arms = {add(c["seat"], d) for c in seats for d in H}
    opportunities = []
    dir_names = list(DIR.items())[:4]

    for door_p in entrances[:4]:
        fascia = add(door_p, UP, 2)
        if fascia in ids and not get(fascia).endswith(("_door", "glass", "glass_pane")) and not has_display_near(fascia, 2.5):
            out_face = next(
                (fname for fname, vec in dir_names if add(door_p, vec) not in room_map and clear(grid.get(add(door_p, vec)))),
                None,
            )
            if out_face:
                opportunities.append({
                    "tool": "signage", "kind": "shop_sign",
                    "wall": list(fascia), "face": out_face,
                    "why": "exterior entrance fascia has no sign or title",
                })

    seen_tables = set()
    for chair in seats:
        tbl = add(chair["seat"], DIR[chair["faces"]])
        if tbl not in seen_tables and get(tbl) == "scaffolding" and empty(grid.get(add(tbl, UP), "")) and not has_display_near(add(tbl, UP), 0.9):
            seen_tables.add(tbl)
            if len([o for o in opportunities if o.get("kind") == "table_setting"]) < 6:
                opportunities.append({
                    "tool": "prop", "kind": "table_setting",
                    "at": list(tbl), "face": design.OPPOSITE[chair["faces"]],
                    "why": "seated table surface is bare (suitable for table_setting or desk_setup)",
                })

    bare_counters = []
    for p, n in ids.items():
        if p in chair_arms or not empty(grid.get(add(p, UP), "")) or has_display_near(add(p, UP), 1.0):
            continue
        is_shelf = n.endswith("_shelf")
        is_counter = (n in ("barrel", "bookshelf") or (n.endswith("_slab") and props(p).get("type") == "top"))
        if (is_shelf or is_counter) and any(add(p, v) in room_map for v in H):
            bare_counters.append(p)

    for run in sorted(components(bare_counters, H), key=lambda g: (-len(g), min(g))):
        if len(run) < 2:
            continue
        lo_p, hi_p = min(run), max(run)
        if lo_p[0] != hi_p[0] and lo_p[2] != hi_p[2]:
            continue  # only straight counter/shelf spans
        in_face = next((fname for fname, vec in dir_names if any(add(c, vec) in room_map for c in run)), "south")
        opportunities.append({
            "tool": "prop", "kind": "shelf_goods",
            "from": list(lo_p), "to": list(hi_p), "face": in_face,
            "why": f"bare {len(run)}-block shelf/counter span",
        })
        if len([o for o in opportunities if o.get("kind") == "shelf_goods"]) >= 5:
            break

    level_counts = Counter()
    for room in rooms:
        level_counts[room["feet_y"]] += room["free_cells"]
    segments = sorted(components(ids, ALL), key=len, reverse=True)
    levels = sorted(level_counts)
    return dict(rooms=summary(rooms, 40), levels=levels, free_area_by_y=dict(level_counts),
                open_or_clipped=summary(open_areas), entrances=summary(entrances), doors=summary(sorted(doors)),
                blocked_doors=summary(blocked), windows=summary(sorted(windows)), chairs=summary(seats),
                stairs=summary(steps), disconnected_parts=summary([bounds(g) for g in segments[1:]]),
                one_wide=summary(narrow), low_headroom=summary(low), chest_lid_risk=summary(covered),
                enclosed_fixtures=summary(clutter), blocked_landings=summary(stairs_blocked),
                enrichment_opportunities=summary(opportunities, 16),
                issues=summary(issues, 80), issue_counts=dict(counts), critical=critical,
                scope="Estimated horizontal floor regions. Include floor, roof and exterior margin. Confirm routes with walk.")


def structure(grid, report):
    """Separate open-air envelope candidates from partitions by a horizontal flood."""
    lo, hi = bounds(grid)
    solids = {p for p, s in grid.items() if not empty(s)}
    outside = set()
    for area in components(grid.keys()-solids, H):
        if any(p[0] in (lo[0], hi[0]) or p[2] in (lo[2], hi[2]) for p in area):
            outside.update(area)
    outer, inner, pillars, beams, roof, balconies = [], [], [], [], [], []
    skyline = {}
    for x, y, z in solids:
        skyline[x, z] = max(skyline.get((x, z), y), y)
    levels = report["levels"]
    for p in sorted(solids):
        n = name(grid[p])
        if n.endswith(("_log", "_stem", "_pillar", "_hyphae")) or n in ("chain", "iron_chain", "end_rod"):
            axis = design.parse_state(grid[p])[1].get("axis", "y")
            (pillars if axis == "y" else beams).append(p)
        if all(add(p, v) in solids for v in (UP, DOWN)):
            if any(add(p, v) in outside for v in H):
                outer.append(p)
            elif any(add(p, v) in grid and add(p, v) not in solids for v in H):
                inner.append(p)
        if levels and p[1] == skyline[p[0], p[2]] and p[1] >= max(levels)+2:
            roof.append(p)
        if p[1]+1 in levels[1:] and add(p, UP) in outside and any(
                name(grid.get(add(add(p, UP), v), "")).endswith(("_fence", "_wall", "_pane", "iron_bars")) for v in H):
            balconies.append(p)
    return dict(outer_wall_samples=summary(outer), inner_wall_samples=summary(inner),
                column_materials=summary(pillars), beam_materials=summary(beams),
                roof_candidates=summary(roof), balcony_candidates=summary(balconies),
                floor_to_floor=[b-a for a, b in zip(levels, levels[1:])],
                roof_profile=dict(Counter(p[1] for p in roof)))


def terrain(grid, args, biomes):
    lo, hi = bounds(grid)
    top = {}
    artificial = set()
    fluids = set()
    for (x, y, z), s in grid.items():
        if empty(s):
            continue
        k = x, z
        top[k] = max(top.get(k, y), y)
        n = name(s)
        if n.endswith(("_door", "_planks", "_stairs", "bricks", "glass", "_pane", "chest", "_concrete", "torch", "_slab")):
            artificial.add(k)
        if n in ("water", "lava"):
            fluids.add(k)
    if not top:
        raise ValueError("INCOMPLETE: no terrain surface in scan")
    slopes = {k: max([abs(y-top[q]) for q in neighbors(k) if q in top] or [0]) for k, y in top.items()}
    holes = {p for p, s in grid.items() if empty(s) and top.get((p[0], p[2]), lo[1]) > p[1]}
    caves = [dict(bounds=bounds(g), volume=len(g), clipped=any(any(
        p[i] in (lo[i], hi[i]) for i in range(3)) for p in g))
             for g in components(holes, ALL) if len(g) >= 3]
    over_void = {(x, z) for x, y, z in holes}
    w, h = (int(n) for n in args.get("footprint", [1, 1]))
    if w < 1 or h < 1 or w > hi[0]-lo[0]+1 or h > hi[2]-lo[2]+1:
        raise ValueError("footprint [width,depth] must fit inside scan")
    starts = [(x, z) for x, z in top if x+w-1 <= hi[0] and z+h-1 <= hi[2]]
    stride = max(1, math.ceil(len(starts)*w*h/1500000))
    candidates = []
    for x, z in sorted(starts)[::stride]:
        cells = {(i, j) for i in range(x, x+w) for j in range(z, z+h)}
        if not cells.issubset(top):
            continue
        heights = sorted(top[c] for c in cells)
        target = int(args.get("target_y", heights[len(heights)//2]))
        cut = sum(max(y-target, 0) for y in heights)
        fill = sum(max(target-y, 0) for y in heights)
        risk = len(cells & over_void)
        built = len(cells & artificial)
        wet = len(cells & fluids)
        cost = cut+fill+4*risk+20*built+10*wet
        candidates.append(dict(origin=[x, target+1, z], cut=cut, fill=fill, score=cost,
                               cavities_below=risk, built_columns=built, fluid_columns=wet,
                               relief=heights[-1]-heights[0]))
    candidates.sort(key=lambda c: c["score"])
    clipped = sum(y == hi[1] for y in top.values())
    out = dict(surface_columns=len(top), missing_columns=(hi[0]-lo[0]+1)*(hi[2]-lo[2]+1)-len(top),
               at_top_boundary=clipped, elevation=[min(top.values()), max(top.values())],
               adjacent_height_deltas=dict(Counter(slopes.values())),
               caves=summary(sorted(caves, key=lambda g: -g["volume"])), built_columns=summary(sorted(artificial)),
               biomes=dict(Counter(r[3] for r in biomes)) if biomes else "unavailable",
               sites=candidates[:5], sampled_stride=stride,
               scope="Highest non-air cells within box, including trees. Cut/fill in column blocks. Lower score preferred.")
    if candidates:
        x, y, z = candidates[0]["origin"]
        out["foundation"] = summary([[i, j, y-1-top[i, j]] for i in range(x, x+w)
                                     for j in range(z, z+h) if top[i, j] != y-1])
    if "road" in args:
        a, b = (tuple(q) for q in args["road"])
        if a not in top or b not in top:
            raise ValueError("road endpoints must be surveyed [x,z] columns")
        queue, costs, prev = [(0, a)], {a: 0}, {}
        while queue:
            cost, p = heapq.heappop(queue)
            if p == b:
                break
            if cost != costs[p]:
                continue
            for q in neighbors(p):
                if q not in top or abs(top[p]-top[q]) > 1 or q in fluids or q in artificial:
                    continue
                total = cost+1+3*abs(top[p]-top[q])
                if total < costs.get(q, math.inf):
                    costs[q] = total
                    prev[q] = p
                    heapq.heappush(queue, (total, q))
        path = []
        if b in costs:
            p = b
            while True:
                path.append([p[0], top[p]+1, p[1]])
                if p == a:
                    break
                p = prev[p]
        out["road"] = dict(found=bool(path), waypoints=summary(path[::-1], 512))
    return out


def neighbors(p):
    for x, _, z in H:
        yield p[0]+x, p[1]+z

