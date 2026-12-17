"""Bounded, read-only world measurements except for explicit test_interaction.execute."""
from __future__ import annotations

import json
import math
import time
import uuid
import planning
from collections import Counter, OrderedDict
from itertools import product


def tools(server):
    d = Diagnostics(server)
    server.PLAN_SCENES = d.scenes
    xyz = server.XYZ
    box = {"from": xyz, "to": xyz}
    string = {"type": "string"}
    boolean = {"type": "boolean", "default": False}
    pos = {"pos": xyz}
    duration = {"type": "number", "minimum": 0.1, "maximum": 60, "default": 5}
    definitions = []

    def register(name, help_text, props, required=None):
        def handle(args):
            server.settle()
            for key in required if required is not None else props:
                if key not in args:
                    raise server.ToolInput(f"Missing {key}")
            try:
                result = getattr(d, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            if name == "preview_scene":
                return result
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema(props, list(props) if required is None else required)))

    register("check_chunks", "Check actual readable cells and missing chunks, including world height.", box)
    register("inspect_nbt", "Permission-checked server NBT. Specify pos OR tracked entity uuid. Optional top-level fields.",
             {**pos, "uuid": string, "fields": {"type": "array", "items": string}}, [])
    register("snapshot", "Remember blocks and tracked entities in this process (last 8). Excludes inventories.", box)
    register("diff", "Compare a saved snapshot to the same world box now.", {"snapshot_id": string})
    register("check_accessibility", "From current player eyes, raycast to target block centers and measure reach.",
             {"targets": {"type": "array", "items": xyz, "minItems": 1, "maxItems": 128}})
    planning.register(register, d, xyz, box)
    register("check_fluid", "Fluid sources, flow vectors, boundary outflow and optional drift estimate from start.",
             {**box, "start": xyz}, list(box))
    register("check_display", "Inspect tracked display payloads, scale, distance and obvious invisibility risks.",
             {**box, "expected_count": {"type": "integer", "minimum": 0}}, list(box))
    register("check_stability", "Compare repeated block scans against baseline over seconds (sampled).",
             {**box, "seconds": duration}, list(box))
    register("check_geometry", "Mirror block IDs about box midpoint and flag gaps and isolated blocks.",
             {**box, "axis": {"type": "string", "enum": ["x", "z"]}}, list(box))
    register("trace_redstone", "Client tick signal and block state changes at pos. Server pulses may be missed.",
             {**pos, "ticks": {"type": "integer", "minimum": 1, "maximum": 400}}, ["pos"])
    register("test_interaction", "Check actual aim. execute=true sends one empty-hand use and observes block changes.",
             {**pos, "execute": boolean}, ["pos"])
    register("check_spawn", "Screen ground spawn cells using entity dimensions, floor, collision and light. Not full spawn rules.",
             {**box, "mob": string})
    register("test_farm", "Measure net inventory change at output container pos. Optional item id. Needs server NBT.",
             {**pos, "item": string, "seconds": duration}, ["pos"])
    register("check_performance", "Sample client FPS, ping and tracked entity density. Does not measure server TPS.",
             {**box, "seconds": duration}, list(box))
    return definitions


def offset(p, dx=0, dy=0, dz=0):
    return p[0] + dx, p[1] + dy, p[2] + dz


def sample(values, limit=30):
    return {"count": len(values), "examples": values[:limit]}


class Diagnostics(planning.Planning):
    def __init__(self, server):
        self.s = server
        self.saved = OrderedDict()
        self.init_plans()

    def call(self, name, args):
        return self.s.mod_tool(name, args, timeout=45)

    def bounds(self, args, cap=32768):
        a, b = (self.s.pos_arg(args, k) for k in ("from", "to"))
        lo = tuple(map(min, a, b))
        hi = tuple(map(max, a, b))
        n = math.prod(y-x+1 for x, y in zip(lo, hi))
        if n > cap:
            raise ValueError(f"{n} cells, split into boxes of at most {cap}")
        return lo, hi, n

    def read(self, args, entities=False, partial=False):
        lo, hi, n = self.bounds(args)
        scan = self.call("scan_region", {"from": lo, "to": hi, "include_tags": False,
                                         "include_entities": entities, "display_data": entities})
        grid = {(x, y, z): state for x, y, z, state in self.s.scan_cells(scan) if state}
        if not partial and len(grid) != n:
            raise ValueError(f"INCOMPLETE: {len(grid)}/{n} cells readable")
        world = (scan.get("world_id"), scan.get("dimension"))
        tracked = {e["uuid"]: e for e in scan.get("entities", [])}
        return grid, tracked, world

    def check_chunks(self, args):
        lo, hi, n = self.bounds(args)
        grid, _, world = self.read(args, partial=True)
        counts = Counter((x//16, z//16) for x, y, z in grid)
        missing = []
        for x in range(lo[0]//16, hi[0]//16+1):
            for z in range(lo[2]//16, hi[2]//16+1):
                wanted = (hi[1]-lo[1]+1) * math.prod(
                    min(hi[i], c*16+15)-max(lo[i], c*16)+1 for i, c in [(0, x), (2, z)])
                if counts[x, z] != wanted:
                    missing.append([x, z, wanted-counts[x, z]])
        return dict(status="INCOMPLETE" if n != len(grid) else "PASS", world=world, total=n,
                    readable=len(grid), missing_by_chunk_x_z_count=sample(missing))

    def inspect_nbt(self, args):
        target = {k: args[k] for k in ("pos", "uuid") if k in args}
        if len(target) != 1:
            raise ValueError("Specify pos or uuid")
        tag = self.call("inspect_nbt", target)["nbt"]
        if "fields" in args:
            tag = {k: tag[k] for k in args["fields"] if k in tag}
        if len(json.dumps(tag)) > 120000:
            raise ValueError("Select fewer fields")
        return {"nbt": tag, "source": "server debug query"}

    def snapshot(self, args):
        data = self.read(args, True)
        if not all(data[2]):
            raise ValueError("INCOMPLETE: mod 0.7.0 required for world identity")
        key = uuid.uuid4().hex
        self.saved[key] = (dict(args), data)
        while len(self.saved) > 8:
            self.saved.popitem(last=False)
        return dict(snapshot_id=key, cells=len(data[0]), tracked_entities=len(data[1]), world=data[2])

    @staticmethod
    def changes(before, after):
        if before[2] != after[2] or before[0].keys() != after[0].keys():
            raise ValueError("INCOMPLETE: world or region changed")
        old, new = before[0], after[0]
        a, b = before[1], after[1]
        return dict(blocks=sample([[p, old[p], new[p]] for p in old if old[p] != new[p]]),
                    appeared=sample(sorted(b.keys()-a.keys())), disappeared=sample(sorted(a.keys()-b.keys())),
                    changed_entities=sample(sorted(k for k in a.keys() & b.keys() if a[k] != b[k])))

    def diff(self, args):
        if args["snapshot_id"] not in self.saved:
            raise ValueError("Snapshot expired or unknown")
        box, before = self.saved[args["snapshot_id"]]
        return self.changes(before, self.read(box, True))

    def cells(self, points, mob=None):
        if not 1 <= len(points) <= 1024:
            raise ValueError("Use 1..1024 survey positions")
        data = {"positions": points}
        if mob:
            data["mob"] = mob
        rows = self.call("survey_cells", data)
        if len(rows) != len(points) or any("state" not in r for r in rows):
            raise ValueError("INCOMPLETE: unreadable survey position")
        return {tuple(r["pos"]): r for r in rows}

    def survey(self, args, mob=None):
        lo, hi, _ = self.bounds(args, 1024)
        return self.cells(list(product(*(range(x, y+1) for x, y in zip(lo, hi)))), mob)

    def check_accessibility(self, args):
        if len(args["targets"]) > 128:
            raise ValueError("Max 128 targets")
        rows = self.cells(args["targets"])
        return {"targets": [dict(pos=p, state=r["state"], visible_in_reach=r["visible_in_reach"])
                            for p, r in rows.items()], "scope": "current eyes to block center, no interaction"}

    def check_fluid(self, args):
        cells = self.survey(args)
        fluids = {p: r for p, r in cells.items() if "fluid" in r}
        exits, vectors = [], []
        for p, r in fluids.items():
            v = r["flow"]
            vectors.append([p, r["fluid"]["fluid"], r["fluid"]["amount"], v])
            for i in range(3):
                if abs(v[i]) > 0.01:
                    q = list(p)
                    q[i] += 1 if v[i] > 0 else -1
                    if tuple(q) not in cells:
                        exits.append([p, q])
        path = []
        if "start" in args:
            p = tuple(args["start"])
            if p not in fluids:
                raise ValueError("start must be a fluid cell in the survey")
            seen = set()
            while p in fluids and p not in seen:
                seen.add(p)
                path.append(p)
                v = fluids[p]["flow"]
                i = max(range(3), key=lambda j: abs(v[j]))
                if abs(v[i]) < 0.01:
                    break
                q = list(p)
                q[i] += 1 if v[i] > 0 else -1
                p = tuple(q)
        return dict(sources=sum(r["fluid"]["source"] for r in fluids.values()), vectors=sample(vectors),
                    possible_outflow=sample(exits), estimated_drift=sample(path),
                    scope="Instantaneous fluid vectors. No player physics or future updates.")

    def check_display(self, args):
        _, entities, _ = self.read(args, True)
        eye = self.call("get_player_info", {})["pos"]
        found, risks, unknown = [], [], []
        for key, e in entities.items():
            if not e["type"].endswith("_display"):
                continue
            d = e.get("display")
            found.append(dict(uuid=key, type=e["type"], pos=e["pos"],
                              player_distance=round(math.dist(eye, e["pos"]), 2), data=d))
            if d is None:
                unknown.append(key)
                continue
            block = d.get("block_state")
            if isinstance(block, dict):
                block = block.get("Name")
            if block in self.s.AIR_IDS or (e["type"].endswith("block_display") and not block):
                risks.append([key, "empty block"])
            if e["type"].endswith("item_display") and not d.get("item"):
                risks.append([key, "empty item"])
            if e["type"].endswith("text_display") and d.get("text") in ("", None, {}, {"text": ""}):
                risks.append([key, "empty text"])
            transform = d.get("transformation")
            if isinstance(transform, dict) and 0 in transform.get("scale", []):
                risks.append([key, "zero scale"])
            if d.get("view_range", 1) <= 0:
                risks.append([key, "nonpositive view range"])
        if args.get("expected_count", len(found)) != len(found):
            risks.append(["count", len(found), args["expected_count"]])
        return dict(tracked=sample(found, 12), risks=sample(risks), missing_data=sample(unknown),
                    scope="Tracked client displays only. Occlusion and render result require screenshots.")

    def check_geometry(self, args):
        import display_geometry
        lo, hi, _ = self.bounds(args)
        grid, entities, _ = self.read(args, True)
        axis = {"x": 0, "z": 2}[args.get("axis", "x")]
        ids = {p: self.s.parse_state(s)[0] for p, s in grid.items() if not self.s.is_air(s)}
        gaps, isolated, asymmetric = [], [], []
        for p in grid:
            q = list(p)
            q[axis] = lo[axis]+hi[axis]-p[axis]
            q = tuple(q)
            if p < q and ids.get(p) != ids.get(q):
                asymmetric.append([p, q])
            adjacent = 0
            for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                left = ids.get(offset(p, *v))
                right = ids.get(offset(p, *(-i for i in v)))
                adjacent += int(bool(left)) + int(bool(right))
                if p not in ids and left and left == right:
                    gaps.append(p)
                    break
            if p in ids and not adjacent:
                isolated.append(p)
        return dict(mirror_differences=sample(asymmetric), isolated_in_box=sample(isolated),
                    possible_single_gaps=sample(gaps), scope="ID comparison. Openings and asymmetry can be intentional.",
                    **display_geometry.mirror_report(self.s, grid, entities, lo, hi, "xz"[axis // 2]))

    @staticmethod
    def duration(args):
        seconds = float(args.get("seconds", 5))
        if not 0.1 <= seconds <= 60:
            raise ValueError("seconds must be 0.1..60")
        return seconds

    def check_stability(self, args):
        seconds = self.duration(args)
        baseline = self.read(args)
        start = time.monotonic()
        samples, changed = 1, []
        while True:
            time.sleep(min(seconds/5, max(0, seconds-(time.monotonic()-start))))
            diff = self.changes(baseline, self.read(args))["blocks"]
            samples += 1
            if diff["count"]:
                changed.append([round(time.monotonic()-start, 3), diff])
            if time.monotonic()-start >= seconds:
                break
        return dict(samples=samples, changed_samples=changed, elapsed=time.monotonic()-start,
                    scope="Sampled block states only, transient changes between samples may be missed")

    def trace_redstone(self, args):
        rows = self.call("trace_redstone", args)
        transitions = [r for i, r in enumerate(rows) if not i or
                       any(r[k] != rows[i-1][k] for k in ("state", "signal"))]
        return dict(client_ticks=len(rows), transitions=transitions, scope="Client samples, not server tick history")

    def test_interaction(self, args):
        target = {"pos": args["pos"]}
        execute = args.get("execute", False)
        if type(execute) is not bool:
            raise ValueError("execute must be boolean")
        before = self.call("inspect_block", target)["state"]
        result = self.call("test_interaction", {**target, "execute": execute})
        if result["executed"]:
            self.s.mark_mutation()
            time.sleep(0.45)
            result["before"] = before
            result["after"] = self.call("inspect_block", target)["state"]
            result["scope"] = "Client observation only. An unchanged block may have opened a GUI."
        return result

    def check_spawn(self, args):
        mob = args["mob"]
        if not mob:
            raise ValueError("mob is required")
        rows = self.survey(args, mob)
        possible = [[p, r["light"], r["sky"]] for p, r in rows.items()
                    if r["floor"] and r["space"] and "fluid" not in r]
        return dict(mob=mob, ground_candidates_pos_block_sky=sample(possible),
                    dark_candidates=sum(light == 0 for _, light, sky in possible),
                    scope="Ground space and light only. Excludes biome, spawn caps, player distance and server rules.")

    def test_farm(self, args):
        seconds = self.duration(args)
        box = {"from": args["pos"], "to": args["pos"]}

        def measure():
            grid, _, world = self.read(box)
            tag = self.call("inspect_nbt", {"pos": args["pos"]})["nbt"]
            items = tag.get("Items", tag.get("items"))
            if not isinstance(items, list):
                raise ValueError("INCOMPLETE: no readable Items list")
            count = Counter()
            for item in items:
                if "item" not in args or item["id"] == args["item"]:
                    count[item["id"]] += int(item.get("count", item.get("Count", 1)))
            return (world, self.s.parse_state(next(iter(grid.values())))[0]), count

        identity, before = measure()
        start = time.monotonic()
        time.sleep(seconds)
        current, after = measure()
        elapsed = time.monotonic()-start
        if current != identity:
            raise ValueError("INCOMPLETE: container type or world changed")
        delta = {k: after[k]-before[k] for k in before.keys() | after.keys()}
        return dict(seconds=elapsed, before=before, after=after, net=delta,
                    net_per_hour={k: round(v*3600/elapsed, 2) for k, v in delta.items()},
                    scope="Net change at one container, includes external additions/removals")

    def check_performance(self, args):
        seconds = self.duration(args)
        grid, entities, _ = self.read(args, True)
        start = time.monotonic()
        metrics = [self.call("client_metrics", {})]
        while time.monotonic()-start < seconds:
            time.sleep(min(seconds/5, max(0, seconds-(time.monotonic()-start))))
            metrics.append(self.call("client_metrics", {}))
        return dict(tracked=len(entities), entities_per_1000_blocks=round(len(entities)*1000/len(grid), 3),
                    types=Counter(e["type"] for e in entities.values()), samples=metrics,
                    scope="Client FPS and latency. Server TPS and MSPT unavailable.")

