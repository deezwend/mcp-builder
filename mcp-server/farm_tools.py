"""Farm and item-transport diagnostics. Read-only for the world; measure_production writes local session files."""
from __future__ import annotations

import json
import math
import time
from itertools import product

import farm_flow as flow
import farm_measure


def tools(server):
    d = FarmTools(server)
    xyz = server.XYZ
    box = {"from": xyz, "to": xyz}
    boolean = {"type": "boolean", "default": False}
    string = {"type": "string"}
    positions = {"type": "array", "items": xyz, "minItems": 1, "maxItems": farm_measure.MAX_POSITIONS}
    definitions = []

    def register(name, help_text, props, required):
        def handle(args):
            server.settle()
            for key in required:
                if key not in args:
                    raise server.ToolInput(f"Missing {key}")
            try:
                result = getattr(d, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema(props, required)))

    register("trace_item_flow",
             "Follow where items can go from (downstream) or come from (upstream) a container, hopper, dropper or crafter, "
             "inside the box from/to. Each path is rated open, conditional (needs a redstone pulse), estimate (straight-down drop) "
             "or locked. Reports dead ends, ejections and paths leaving the box. Static: filters and water streams are not modelled.",
             {**box, "start": xyz, "direction": {"type": "string", "enum": ["downstream", "upstream"], "default": "downstream"}},
             ["from", "to", "start"])
    register("check_hopper_network",
             "Audit all hoppers, droppers and crafters in a box: locked hoppers with adjacent power candidates, outputs into nothing, "
             "loops, sources, sinks and links leaving the box. seconds>0 also samples for hoppers that toggle. "
             "inventories=true reads slot use from server NBT (needs debug query permission).",
             {**box, "seconds": {"type": "number", "minimum": 0, "maximum": 30, "default": 0}, "inventories": boolean},
             ["from", "to"])
    register("check_farm_conditions",
             "Check a farm against vanilla preconditions. kind=iron: villagers, beds, scare mob, sleep memory, nearby golems, golem "
             "spawn cells and cells outside platform. kind=hostile: dark spawn cells and their distance to the AFK spot. "
             "kind=collection: hopper side only. All kinds take output (the storage container) to verify a path into it. "
             "from/to is the farm box; afk defaults to the player position. Never proves that the farm produces; use measure_production.",
             {**box, "kind": {"type": "string", "enum": ["iron", "hostile", "collection"]}, "afk": xyz, "output": xyz,
              "mob": {"type": "string", "description": "kind=hostile: entity id to test spawn space for (default minecraft:zombie)"},
              "platform": server._schema({"from": xyz, "to": xyz}, ["from", "to"])},
             ["from", "to", "kind"])
    register("observe_inventory",
             "Read item totals and slot use of up to 64 containers from server NBT (needs debug query permission). "
             "The other half of a double chest is added automatically. Unreadable containers are errors, never zero.",
             {"positions": positions}, ["positions"])
    register("measure_production",
             "Long-term output measurement at storage containers, saved on disk and resumable across sessions and restarts. "
             "start (positions, optional item, label) takes the baseline; sample (id) adds a reading; pause, then resume after "
             "emptying chests or being away (new baseline, the gap is not counted); status, list, delete. No background sampling.",
             {"action": {"type": "string", "enum": ["start", "sample", "pause", "resume", "status", "list", "delete"]},
              "id": string, "positions": positions, "item": string, "label": string, "note": string},
             ["action"])
    return definitions


def sample(values, limit=30):
    values = list(values)
    return {"count": len(values), "examples": values[:limit]}


HOSTILE_SCARE_RANGE = {
    "zombie": 8, "husk": 8, "drowned": 8, "zombie_villager": 8, "vex": 8, "vindicator": 10, "zoglin": 10,
    "evoker": 12, "illusioner": 12, "ravager": 12, "pillager": 15,
}
GOLEM_RADIUS_XZ, GOLEM_RADIUS_Y = 8, 6
GOLEM_DETECT_RANGE = 16
SLEEP_WINDOW_TICKS = 24000
MIN_SPAWN_DISTANCE, RANDOM_DESPAWN_DISTANCE, MAX_SPAWN_DISTANCE = 24, 32, 128
MAX_CELLS = 131072
MAX_SURVEY = 16384


def short(identifier):
    return identifier.removeprefix("minecraft:")


class FarmTools:
    def __init__(self, server):
        self.s = server
        self.measurements = farm_measure.Measurements(server)

    def call(self, name, args):
        return self.s.mod_tool(name, args, timeout=45)

    def bounds(self, args):
        a, b = (self.s.pos_arg(args, k) for k in ("from", "to"))
        lo, hi = tuple(map(min, a, b)), tuple(map(max, a, b))
        n = math.prod(y - x + 1 for x, y in zip(lo, hi))
        if n > MAX_CELLS:
            raise ValueError(f"{n} cells, split into boxes of at most {MAX_CELLS}")
        return lo, hi, n

    def read(self, args, entities=False):
        lo, hi, total = self.bounds(args)
        limit = min(32768, int(self.s.load_mod_config().get("maxScanVolume") or 32768))
        grid, tracked, worlds = {}, {}, set()
        for a, b in self.s.scan_slices(lo, hi, limit):
            scan = self.call("scan_region", {"from": list(a), "to": list(b), "include_tags": False,
                                             "include_entities": entities})
            worlds.add((scan.get("world_id"), scan.get("dimension")))
            for x, y, z, state in self.s.scan_cells(scan):
                if state:
                    grid[x, y, z] = state
            tracked.update({e["uuid"]: e for e in scan.get("entities", [])})
        if len(worlds) != 1 or len(grid) != total:
            raise ValueError(f"INCOMPLETE: {len(grid)}/{total} readable cells or world changed")
        return grid, list(tracked.values()), worlds.pop()

    # ------------------------------------------------------------------ item flow

    def trace_item_flow(self, args):
        direction = args.get("direction", "downstream")
        if direction not in ("downstream", "upstream"):
            raise ValueError("direction must be downstream or upstream")
        reverse = direction == "upstream"
        start = tuple(self.s.pos_arg(args, "start"))
        grid, _, world = self.read(args)
        if start not in grid:
            raise ValueError("start must be inside from/to")
        graph = flow.Graph(grid)
        if start not in graph.nodes:
            raise ValueError(f"start is {grid[start]}, not a container or item transport block")
        reached = graph.reach(start, reverse)
        links = graph.into if reverse else graph.out
        terminals, ends, incomplete = [], [], []
        for p, (quality, path) in reached.items():
            onward = [e for e in links.get(p, ()) if e["via"] != "double_chest"]
            here = [dict(x, pos=list(p)) for x in graph.ends.get(p, ())]
            side = "input" if reverse else "output"
            for x in here:
                if x["kind"] == "leaves_box":
                    if x["side"] == side or not reverse and x["side"] == "drop":
                        incomplete.append(x)
                elif not reverse:
                    ends.append(x)
            if not onward:
                terminals.append(dict(pos=list(p), block=graph.nodes[p][0], quality=quality,
                                      steps=len(path), path=self.describe_path(graph, start, path, reverse)))
        terminals.sort(key=lambda t: (flow.RANK[t["quality"]], t["steps"], t["pos"]))
        members = set(reached)
        loops = [[list(p) for p in g] for g in graph.cycles() if members & set(g)]
        blocked = [dict(src=list(e["src"]), dst=list(e["dst"]), via=e["via"]) for e in graph.edges
                   if e["quality"] == "locked" and (e["dst"] if reverse else e["src"]) in members]
        return dict(status="INCOMPLETE" if incomplete else "TRACED", direction=direction, world=list(world),
                    start=list(start), reached=len(reached),
                    **{"sources" if reverse else "destinations": sample(terminals, 16)},
                    locked_links=sample(blocked), loops=sample(loops, 8), item_exits=sample(ends),
                    leaves_box=sample(incomplete),
                    scope="Block layout and hopper enabled state at scan time. Not modelled: item filters, redstone timing, "
                          "water or ice streams, minecart carriers, item velocity, plugins.")

    @staticmethod
    def describe_path(graph, start, path, reverse):
        out, p = [dict(pos=list(start), block=graph.nodes[start][0])], start
        for e in path:
            p = e["src"] if reverse else e["dst"]
            row = dict(pos=list(p), block=graph.nodes[p][0], via=e["via"], quality=e["quality"])
            if "note" in e:
                row["note"] = e["note"]
            out.append(row)
        if len(out) > 24:
            out = out[:12] + [dict(omitted=len(out) - 24)] + out[-12:]
        return out

    def check_hopper_network(self, args):
        seconds = float(args.get("seconds", 0))
        if not 0 <= seconds <= 30:
            raise ValueError("seconds must be 0..30")
        grid, _, world = self.read(args)
        graph = flow.Graph(grid)
        movers = {p: v for p, v in graph.nodes.items() if v[0] in flow.TRANSPORT}
        hoppers = sorted(p for p, (n, _) in movers.items() if n == "hopper")
        locked = [dict(pos=list(p), possible_power=flow.power_candidates(grid, p))
                  for p in hoppers if flow.locked(*graph.nodes[p])]
        dead, leaving, exits = [], [], []
        for p, rows in sorted(graph.ends.items()):
            for x in rows:
                row = dict(x, pos=list(p))
                if x["kind"] == "leaves_box":
                    leaving.append(row)
                elif x["kind"] in ("no_container_at_output", "composter_needs_top_input", "unknown_facing"):
                    dead.append(row)
                else:
                    exits.append(row)
        sources, sinks = [], []
        for p, (n, _props) in sorted(graph.nodes.items()):
            real_in = [e for e in graph.into.get(p, ()) if e["via"] != "double_chest"]
            real_out = [e for e in graph.out.get(p, ()) if e["via"] != "double_chest"]
            if n == "hopper" and not real_in:
                sources.append(dict(pos=list(p), above=grid.get(flow.add(p, (0, 1, 0)))))
            if real_in and not real_out and n not in ("hopper",):
                sinks.append(dict(pos=list(p), block=n, inputs=len(real_in)))
        loops = [[list(p) for p in g] for g in graph.cycles()]
        report = dict(world=list(world),
                      counts={n: sum(v[0] == n for v in movers.values()) for n in sorted(flow.TRANSPORT)},
                      locked=sample(locked), dead_ends=sample(dead), loops=sample(loops, 8),
                      collecting_hoppers=sample(sources), storage_sinks=sample(sinks),
                      item_exits=sample(exits), leaves_box=sample(leaving))
        if seconds:
            report["toggling"] = self.watch_locks(args, grid, hoppers, seconds)
        if args.get("inventories"):
            targets = hoppers[:farm_measure.MAX_POSITIONS]
            if targets:
                seen = farm_measure.observe(self.s, [list(p) for p in targets])
                rows = seen["rows"]
                report["inventories"] = dict(
                    read=sum("items" in r for r in rows), hoppers=len(hoppers),
                    full=sample([r["pos"] for r in rows if r.get("all_slots_occupied")]),
                    holding=sample([dict(pos=r["pos"], items=r["items"]) for r in rows if r.get("items")]),
                    unreadable=sample([dict(pos=r["pos"], error=r["error"]) for r in rows if "error" in r], 8),
                    skipped_over_limit=len(hoppers) - len(targets))
        unknown = bool(leaving) or bool(report.get("inventories", {}).get("unreadable", {}).get("count"))
        warn = locked or dead or loops or report.get("toggling", {}).get("hoppers", {}).get("count")
        report["status"] = "INCOMPLETE" if unknown else "WARN" if warn else "PASS"
        report["scope"] = ("Static layout plus hopper enabled state. A locked hopper can be intended (filters, clocks); "
                           "power candidates are adjacent blocks only, not a redstone solve. Minecart carriers, water and plugins are not modelled.")
        return report

    def watch_locks(self, args, first, hoppers, seconds):
        previous = {p: flow.locked(*flow.parse(first[p])) for p in hoppers}
        flips = {}
        start, samples = time.monotonic(), 1
        while True:
            left = seconds - (time.monotonic() - start)
            if left <= 0:
                break
            time.sleep(min(0.5, left))
            grid, _, _ = self.read(args)
            samples += 1
            for p in hoppers:
                now = flow.locked(*flow.parse(grid[p]))
                if now != previous[p]:
                    flips[p] = flips.get(p, 0) + 1
                    previous[p] = now
        return dict(samples=samples, seconds=round(time.monotonic() - start, 2),
                    hoppers=sample([dict(pos=list(p), observed_flips=n) for p, n in sorted(flips.items())]),
                    scope="Sampled about twice a second. Short pulses between samples are missed.")

    # ------------------------------------------------------------- observation

    def observe_inventory(self, args):
        result = farm_measure.observe(self.s, args["positions"])
        result["status"] = "PASS" if result.pop("complete") else "INCOMPLETE"
        result["scope"] = "Server NBT at read time. Nested shulker/bundle contents and entity inventories are not counted."
        return result

    def measure_production(self, args):
        return self.measurements.run(args)

    # ---------------------------------------------------------- farm conditions

    def check_farm_conditions(self, args):
        kind = args["kind"]
        if kind not in ("iron", "hostile", "collection"):
            raise ValueError("kind must be iron, hostile or collection")
        grid, entities, world = self.read(args, entities=True)
        checks = []

        def note(check, status, detail, **extra):
            checks.append(dict(check=check, status=status, detail=detail, **extra))

        afk = None
        if kind != "collection":
            afk = self.afk_position(args, world, note)
        if kind == "iron":
            self.iron(args, grid, entities, world, afk, note)
        elif kind == "hostile":
            self.hostile(args, grid, world, afk, note)
        self.collection(args, grid, note)
        found = {c["status"] for c in checks}
        status = next((v for k, v in (("fail", "FAIL"), ("unknown", "INCOMPLETE"), ("warn", "WARN")) if k in found), "PASS")
        return dict(status=status, kind=kind, world=list(world), checks=checks,
                    scope="Vanilla preconditions seen from the client at one moment. Server config, simulation distance, "
                          "mob caps, difficulty, gamerules, other players and plugins can still stop the farm. "
                          "Only measure_production shows actual output.")

    def afk_position(self, args, world, note):
        if "afk" in args:
            p = self.s.pos_arg(args, "afk")
            return (p[0] + .5, float(p[1]), p[2] + .5)
        info = self.call("get_player_info", {})
        if info.get("dimension") != world[1]:
            note("afk_position", "unknown", "player dimension differs from the scanned dimension; pass afk")
            return None
        return tuple(info["pos"])

    def collection(self, args, grid, note):
        graph = flow.Graph(grid)
        hoppers = [p for p, (n, _) in graph.nodes.items() if n == "hopper"]
        locked = sorted(list(p) for p in hoppers if flow.locked(*graph.nodes[p]))
        if not hoppers:
            note("hoppers", "warn", "no hoppers in the box")
        elif locked:
            note("locked_hoppers", "warn", f"{len(locked)} of {len(hoppers)} hoppers are locked (enabled=false)", positions=locked[:30])
        else:
            note("locked_hoppers", "pass", f"none of {len(hoppers)} hoppers is locked")
        if "output" not in args:
            note("output_path", "unknown" if args["kind"] == "collection" else "warn", "no output container given; path not checked")
            return
        out = tuple(self.s.pos_arg(args, "output"))
        if out not in grid:
            note("output_path", "unknown", "output is outside from/to; enlarge the box")
            return
        if out not in graph.nodes:
            note("output_path", "fail", f"output is {grid[out]}, not a container")
            return
        upstream = graph.reach(out, reverse=True)
        feeders = {}
        for p in hoppers:
            if p in upstream and p != out:
                feeders.setdefault(upstream[p][0], []).append(list(p))
        counts = {k: len(v) for k, v in feeders.items()}
        cut = sorted(list(p) for p in hoppers if p != out and p not in upstream)
        edge = any(x["kind"] == "leaves_box" and x["side"] == "input" for p in upstream for x in graph.ends.get(p, ()))
        if feeders.get("open"):
            note("output_path", "warn" if cut else "pass",
                 f"{counts['open']} hopper(s) have an open path to the output" + (f"; {len(cut)} have none" if cut else ""),
                 by_quality=counts, unconnected=cut[:30])
        elif feeders:
            note("output_path", "warn", "paths to the output exist but none is unconditional (locked, pulsed or a drop estimate)", by_quality=counts)
        elif edge:
            note("output_path", "unknown", "the chain into the output continues outside from/to; enlarge the box")
        else:
            note("output_path", "fail", "no hopper path into the output (water or minecart delivery is not modelled)", unconnected=cut[:30])

    def survey_spawn(self, grid, mob, keep=lambda p: True):
        """Surveyed cells where the mob has floor and space: [(pos, block_light, sky_light)], or None if too many."""
        candidates = []
        for p, s in grid.items():
            below = grid.get((p[0], p[1] - 1, p[2]))
            if below is None or flow.parse(below)[0] in flow.AIR | {"water", "lava"} or not keep(p):
                continue
            if flow.parse(s)[0] in ("water", "lava"):
                continue
            candidates.append(p)
        if len(candidates) > MAX_SURVEY:
            return None
        found = []
        for i in range(0, len(candidates), 1024):
            batch = candidates[i:i + 1024]
            rows = self.call("survey_cells", {"positions": [list(p) for p in batch], "mob": mob})
            if len(rows) != len(batch) or any("state" not in r for r in rows):
                raise ValueError("INCOMPLETE: unreadable survey position (spawn box touches unloaded chunks)")
            found += [(tuple(r["pos"]), r["light"], r["sky"]) for r in rows
                      if r.get("floor") and r.get("space") and "fluid" not in r]
        return found

    def hostile(self, args, grid, world, afk, note):
        mob = args.get("mob", "minecraft:zombie")
        cells = self.survey_spawn(grid, mob)
        if cells is None:
            note("spawn_cells", "unknown", f"more than {MAX_SURVEY} candidate cells; use a smaller box")
            return
        if not cells:
            note("spawn_cells", "fail", f"no cell in the box has valid floor and space for {mob}")
            return
        note("spawn_cells", "pass", f"{len(cells)} cells have valid floor and space for {mob}")
        usable = cells
        if world[1] == "minecraft:overworld":
            usable = [c for c in cells if c[1] == 0]
            lit = [list(c[0]) for c in cells if c[1] > 0]
            if not usable:
                note("darkness", "fail", "every spawn cell has block light above 0", lit=lit[:30])
                return
            note("darkness", "warn" if lit else "pass",
                 f"{len(usable)} cells at block light 0" + (f", {len(lit)} lit cells will not spawn overworld monsters" if lit else ""),
                 lit=lit[:30])
            sky = [list(c[0]) for c in usable if c[2] > 7]
            if sky:
                note("sky_light", "warn", f"{len(sky)} dark cells have sky light above 7: daytime suppresses spawning there", positions=sky[:30])
        else:
            note("darkness", "unknown", f"light rules for {world[1]} depend on dimension and mob; not evaluated")
        if afk is None:
            return
        bands = {"too_close": 0, "ideal": 0, "random_despawn": 0, "too_far": 0}
        for p, _block, _sky in usable:
            r = math.dist(afk, (p[0] + .5, p[1], p[2] + .5))
            key = ("too_close" if r <= MIN_SPAWN_DISTANCE else "ideal" if r <= RANDOM_DESPAWN_DISTANCE
                   else "random_despawn" if r <= MAX_SPAWN_DISTANCE else "too_far")
            bands[key] += 1
        spawning = bands["ideal"] + bands["random_despawn"]
        detail = (f"from AFK {[round(v, 1) for v in afk]}: {bands['too_close']} cells within 24 (no spawns), "
                  f"{bands['ideal']} at 24-32, {bands['random_despawn']} at 32-128 (mobs can randomly despawn), "
                  f"{bands['too_far']} beyond 128 (no spawns)")
        status = "fail" if not spawning else "warn" if bands["too_close"] or bands["too_far"] else "pass"
        note("afk_distance", status, detail, bands=bands)

    def iron(self, args, grid, entities, world, afk, note):
        villagers = [e for e in entities if e["type"] == "minecraft:villager"]
        n = len(villagers)
        if n >= 5:
            note("villagers", "pass", f"{n} villagers tracked in the box (3 for scare spawning, 5 for gossip spawning)")
        elif n >= 3:
            note("villagers", "pass", f"{n} villagers tracked in the box: enough for scare spawning, gossip spawning needs 5")
        else:
            note("villagers", "fail", f"{n} villagers tracked in the box; scare spawning needs 3, gossip spawning 5")
        beds = sum(1 for s in grid.values() if flow.parse(s)[0].endswith("_bed") and flow.parse(s)[1].get("part") == "head")
        if n:
            note("beds", "pass" if beds >= n else "fail", f"{beds} beds in the box for {n} villagers")

        scares = [e for e in entities if short(e["type"]) in HOSTILE_SCARE_RANGE]
        if n:
            if not scares:
                note("scare", "warn", "no zombie or illager tracked in the box; the farm can only use the slower gossip spawning")
            else:
                scared = [v["uuid"] for v in villagers
                          if any(math.dist(v["pos"], h["pos"]) <= HOSTILE_SCARE_RANGE[short(h["type"])] for h in scares)]
                note("scare", "pass" if len(scared) >= 3 else "fail",
                     f"{len(scared)} of {n} villagers are within detection range of a scare mob (line of sight not checked; 3 needed)")
                unnamed = [h["uuid"] for h in scares if "custom_name" not in h]
                if unnamed:
                    note("scare_persistence", "warn", f"{len(unnamed)} scare mob(s) have no custom name and may despawn unless otherwise persistent")

        if n:
            self.sleep_memory(villagers, note)

        golems = [e for e in entities if e["type"] == "minecraft:iron_golem"]
        near = [g["pos"] for g in golems
                if any(all(abs(g["pos"][i] - v["pos"][i]) <= GOLEM_DETECT_RANGE for i in range(3)) for v in villagers)]
        note("nearby_golems", "warn" if near else "pass",
             f"{len(near)} iron golem(s) within {GOLEM_DETECT_RANGE} blocks of a villager"
             + (": villagers will not request another until they are removed" if near else " among entities tracked in the box"),
             positions=near[:10])

        if n:
            self.golem_cells(args, villagers, world, note)
        if afk is not None and villagers:
            far = max(math.dist(afk, v["pos"]) for v in villagers)
            note("afk_distance", "pass" if far <= MAX_SPAWN_DISTANCE else "warn",
                 f"farthest villager is {far:.0f} blocks from the AFK spot; villagers must stay in entity-ticking chunks (simulation distance is not readable)")

    def sleep_memory(self, villagers, note):
        try:
            now = self.call("client_metrics", {})["game_time"]
        except (self.s.ModError, KeyError, TypeError):
            note("villagers_slept", "unknown", "game_time unavailable")
            return
        recent, stale, never, unread = 0, 0, 0, 0
        for v in villagers[:16]:
            try:
                tag = self.call("inspect_nbt", {"uuid": v["uuid"]})["nbt"]
            except self.s.ModError as exc:
                unread += 1
                if "permission" in str(exc).lower():
                    unread = len(villagers[:16])
                    break
                continue
            memory = ((tag.get("Brain") or {}).get("memories") or {}).get("minecraft:last_slept")
            value = memory.get("value") if isinstance(memory, dict) else memory
            if value is None:
                never += 1
            elif 0 <= now - int(value) < SLEEP_WINDOW_TICKS:
                recent += 1
            else:
                stale += 1
        detail = f"slept in the last 20 minutes: {recent}; longer ago: {stale}; no sleep memory: {never}; NBT unreadable: {unread}"
        if recent >= 3:
            note("villagers_slept", "pass", detail)
        elif unread:
            note("villagers_slept", "unknown", detail + " (needs server debug query permission)")
        else:
            note("villagers_slept", "fail", detail)

    def golem_cells(self, args, villagers, world, note):
        anchors = [tuple(math.floor(c) for c in v["pos"]) for v in villagers]

        def in_volume(p):
            return any(abs(p[0] - a[0]) <= GOLEM_RADIUS_XZ and abs(p[2] - a[2]) <= GOLEM_RADIUS_XZ
                       and abs(p[1] - a[1]) <= GOLEM_RADIUS_Y for a in anchors)

        reach = (GOLEM_RADIUS_XZ, GOLEM_RADIUS_Y, GOLEM_RADIUS_XZ)
        box = {"from": [min(a[i] for a in anchors) - reach[i] - (i == 1) for i in range(3)],
               "to": [max(a[i] for a in anchors) + reach[i] for i in range(3)]}
        try:
            grid, _, around = self.read(box)
        except ValueError as exc:
            note("golem_spawn_cells", "unknown", f"golem spawn volume {box['from']}..{box['to']} not fully readable: {exc}")
            return
        if around != world:
            note("golem_spawn_cells", "unknown", "world changed during the check")
            return
        cells = self.survey_spawn(grid, "minecraft:iron_golem", in_volume)
        if cells is None:
            note("golem_spawn_cells", "unknown", f"more than {MAX_SURVEY} candidate cells around the villagers")
            return
        points = sorted(c[0] for c in cells)
        if not points:
            note("golem_spawn_cells", "fail", "no cell within 8 horizontal / 6 vertical blocks of the villagers has floor and space for an iron golem")
            return
        if "platform" not in args:
            note("golem_spawn_cells", "warn", f"{len(points)} possible golem spawn cells; pass platform to find cells outside the collection floor",
                 examples=[list(p) for p in points[:30]])
            return
        lo, hi, _ = self.bounds(args["platform"])
        stray = [list(p) for p in points if not all(lo[i] <= p[i] <= hi[i] for i in range(3))]
        inside = len(points) - len(stray)
        status = "fail" if not inside else "warn" if stray else "pass"
        note("golem_spawn_cells", status, f"{inside} possible golem spawn cells inside platform, {len(stray)} outside it", stray=stray[:30])
