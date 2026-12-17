"""Server-NBT inventory observation and resumable production measurement sessions.

Sessions are JSON files under <STATE_DIR>/farm_measurements, so they survive MCP server restarts.
Nothing here changes the world.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections import Counter

import farm_flow as flow

SLOTS = {"chest": 27, "trapped_chest": 27, "barrel": 27, "hopper": 5, "dropper": 9, "dispenser": 9,
         "furnace": 3, "blast_furnace": 3, "smoker": 3, "brewing_stand": 5, "crafter": 9,
         "chiseled_bookshelf": 6}
MAX_POSITIONS = 64
MAX_SAMPLES = 5000


def capacity(name):
    if name.endswith(("shulker_box", "copper_chest")):
        return 27
    return SLOTS.get(name)


def count_items(tag):
    """(Counter of item id -> count, occupied slots) or None when the tag has no inventory list."""
    items = tag.get("Items", tag.get("items"))
    if not isinstance(items, list):
        return None
    counts, used = Counter(), 0
    for item in items:
        if not isinstance(item, dict) or "id" not in item:
            raise ValueError("Unrecognised item entry in server NBT")
        amount = int(item.get("count", item.get("Count", 1)))
        if amount <= 0 or item["id"] == "minecraft:air":
            continue
        counts[item["id"]] += amount
        used += 1
    return counts, used


def block_at(server, p):
    scan = server.mod_tool("scan_region", {"from": list(p), "to": list(p), "include_tags": False,
                                           "include_entities": False}, timeout=45)
    state = next((s for *_xyz, s in server.scan_cells(scan)), None)
    return state, [scan.get("world_id"), scan.get("dimension")]


def observe(server, positions):
    """Read every position (double-chest partners added once). Failures are rows, never zero counts."""
    if not 1 <= len(positions) <= MAX_POSITIONS:
        raise ValueError(f"Use 1..{MAX_POSITIONS} positions")
    queue = []
    for raw in positions:
        p = tuple(server.pos_arg({"pos": raw}, "pos"))
        if p not in queue:
            queue.append(p)
    rows, worlds, nbt_error = [], [], None
    i = 0
    while i < len(queue):
        p = queue[i]
        i += 1
        row = dict(pos=list(p))
        rows.append(row)
        try:
            state, world = block_at(server, p)
        except server.ModError as exc:
            row["error"] = str(exc)[:250]
            continue
        if state is None:
            row["error"] = "chunk not loaded"
            continue
        worlds.append(world)
        name, _props = flow.parse(state)
        row["block"] = "minecraft:" + name
        partner = flow.chest_partner(p, state)
        if partner:
            row["double_with"] = list(partner)
            if partner not in queue:
                queue.append(partner)
        if not flow.is_container(name) or name == "composter":
            row["error"] = "not a block entity inventory"
            continue
        if nbt_error:
            row["error"] = nbt_error
            continue
        try:
            tag = server.mod_tool("inspect_nbt", {"pos": list(p)}, timeout=45)["nbt"]
        except server.ModError as exc:
            row["error"] = str(exc)[:250]
            if "permission" in row["error"].lower():
                nbt_error = row["error"]  # every further query would wait for the same 3 s timeout
            continue
        counted = count_items(tag)
        if counted is None:
            row["error"] = ("unopened loot table, contents not generated" if "LootTable" in tag
                            else "server NBT has no Items list")
            continue
        counts, used = counted
        row["items"] = dict(sorted(counts.items()))
        row["slots_used"] = used
        if capacity(name):
            row["slots"] = capacity(name)
            row["all_slots_occupied"] = used >= capacity(name)
        for key in ("TransferCooldown",):
            if key in tag:
                row["transfer_cooldown"] = tag[key]
    totals = Counter()
    for row in rows:
        totals.update(row.get("items", {}))
    unique = []
    for w in worlds:
        if w not in unique:
            unique.append(w)
    return dict(rows=rows, totals=dict(sorted(totals.items())),
                complete=all("error" not in r for r in rows) and len(unique) == 1,
                worlds=unique)


class Measurements:
    def __init__(self, server):
        self.s = server

    @property
    def folder(self):
        return self.s.STATE_DIR / "farm_measurements"

    def path(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{12}", key):
            raise ValueError("id must be the 12-character id returned by action=start")
        return self.folder / f"{key}.json"

    def load(self, key):
        path = self.path(key)
        if not path.is_file():
            raise ValueError(f"Unknown measurement {key}; use action=list")
        return json.loads(path.read_text(encoding="utf-8"))

    def save(self, session):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.path(session["id"])
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(session, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, path)

    def take(self, positions):
        """One complete sample, or ValueError. A partial read would look like production or loss."""
        seen = observe(self.s, positions)
        bad = [r for r in seen["rows"] if "error" in r]
        if bad:
            raise ValueError(f"INCOMPLETE: {bad[0]['pos']}: {bad[0]['error']} ({len(bad)} unreadable); nothing recorded")
        if len(seen["worlds"]) != 1 or not all(seen["worlds"][0]):
            raise ValueError("INCOMPLETE: world identity missing or changed during the read; nothing recorded")
        metrics = self.s.mod_tool("client_metrics", {}, timeout=45)
        tick = metrics.get("game_time") if isinstance(metrics, dict) else None
        if not isinstance(tick, int):
            raise ValueError("INCOMPLETE: no game_time from client_metrics; nothing recorded")
        return dict(world=seen["worlds"][0],
                    blocks=sorted([r["pos"], r["block"]] for r in seen["rows"]),
                    wall=round(time.time(), 3), tick=tick, items=seen["totals"],
                    full=sorted(r["pos"] for r in seen["rows"] if r.get("all_slots_occupied")))

    def run(self, args):
        action = args.get("action", "status")
        if action == "list":
            return self.list()
        if action == "start":
            return self.start(args)
        if action not in ("sample", "pause", "resume", "status", "delete"):
            raise ValueError("action must be start, sample, pause, resume, status, list or delete")
        session = self.load(args.get("id"))
        if action == "delete":
            self.path(session["id"]).unlink()
            return dict(id=session["id"], deleted=True)
        if action == "pause":
            session["state"] = "paused"
            self.save(session)
        elif action in ("sample", "resume"):
            if action == "sample" and session["state"] != "running":
                raise ValueError("Measurement is paused; use action=resume to take a new baseline")
            if len(session["samples"]) >= MAX_SAMPLES:
                raise ValueError(f"Measurement holds {MAX_SAMPLES} samples; start a new one")
            sample = self.take(session["positions"])
            if sample["world"] != session["world"]:
                raise ValueError("INCOMPLETE: player is in another world or dimension; nothing recorded")
            if sample["blocks"] != session["blocks"]:
                raise ValueError("INCOMPLETE: measured containers were replaced, split or merged; start a new measurement")
            sample.pop("world")
            sample.pop("blocks")
            if action == "resume":
                session["segment"] += 1
                session["state"] = "running"
            sample["segment"] = session["segment"]
            if args.get("note"):
                sample["note"] = str(args["note"])[:300]
            session["samples"].append(sample)
            self.save(session)
        return report(session)

    def start(self, args):
        positions = args.get("positions")
        if not isinstance(positions, list):
            raise ValueError("positions is required for action=start")
        sample = self.take(positions)
        session = dict(version=1, id=uuid.uuid4().hex[:12], label=str(args.get("label", ""))[:120],
                       item=args.get("item"), state="running", segment=0,
                       positions=[pos for pos, _ in sample["blocks"]],
                       world=sample.pop("world"), blocks=sample.pop("blocks"),
                       samples=[dict(sample, segment=0)])
        self.save(session)
        return report(session)

    def list(self):
        rows = []
        if self.folder.is_dir():
            for path in sorted(self.folder.glob("*.json")):
                try:
                    d = json.loads(path.read_text(encoding="utf-8"))
                    rows.append(dict(id=d["id"], label=d.get("label", ""), state=d["state"],
                                     samples=len(d["samples"]), positions=len(d["positions"])))
                except (ValueError, KeyError, TypeError):
                    rows.append(dict(file=path.name, error="unreadable session file"))
        return dict(measurements=rows)


def report(session):
    samples = session["samples"]
    item = session.get("item")
    gained, lost = Counter(), Counter()
    ticks, wall = 0, 0.0
    intervals = saturated = rewound = 0
    for a, b in zip(samples, samples[1:]):
        if a["segment"] != b["segment"]:
            continue
        if b["tick"] < a["tick"]:
            rewound += 1
            continue
        intervals += 1
        ticks += b["tick"] - a["tick"]
        wall += max(0.0, b["wall"] - a["wall"])
        saturated += bool(a["full"] or b["full"])
        for key in a["items"].keys() | b["items"].keys():
            if item and key != item:
                continue
            delta = b["items"].get(key, 0) - a["items"].get(key, 0)
            (gained if delta > 0 else lost)[key] += abs(delta)
    hours = ticks / 72000
    net = {k: gained[k] - lost[k] for k in sorted(gained.keys() | lost.keys())}

    def rate(values, h):
        return {k: round(v / h, 2) for k, v in sorted(values.items())} if h > 0 else None

    warnings = []
    if not intervals:
        warnings.append("no completed interval yet: call action=sample later")
    elif hours < 1 / 6:
        warnings.append("under 10 minutes of game time measured: rates are noisy")
    if saturated:
        warnings.append(f"{saturated} interval(s) had a container with every slot occupied: real output may be higher")
    if lost:
        warnings.append("counts fell between samples (items removed or moved out): gains are a lower bound")
    if rewound:
        warnings.append(f"{rewound} interval(s) excluded because game_time went backwards")
    if ticks and wall > 5 and ticks / wall < 17:
        warnings.append("game_time advanced slower than 17 ticks/s: lag, a pause or a frozen world")
    last = samples[-1]
    return dict(id=session["id"], label=session.get("label", ""), state=session["state"], item=item,
                positions=session["positions"], samples=len(samples), segments=session["segment"] + 1,
                intervals=intervals, game_hours=round(hours, 4), wall_hours=round(wall / 3600, 4),
                approx_ticks_per_second=round(ticks / wall, 2) if wall > 0 else None,
                gained=dict(sorted(gained.items())), lost=dict(sorted(lost.items())), net=net,
                gained_per_game_hour=rate(gained, hours), net_per_game_hour=rate(net, hours),
                gained_per_wall_hour=rate(gained, wall / 3600),
                current=last["items"], currently_full=last["full"], warnings=warnings,
                scope="Net differences between samples at the listed containers only. Items added and removed "
                      "between two samples are invisible. A game hour is 72000 client-observed game_time ticks. "
                      "Nothing samples in the background: call action=sample. Nested shulker/bundle contents are not counted.")
