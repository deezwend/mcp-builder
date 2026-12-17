"""Server telemetry and multi-position redstone recording. Read-only: nothing here changes the world."""
from __future__ import annotations

import json

MAX_POSITIONS = 64
MAX_TICKS = 1200
MAX_WAIT = 45
MAX_CHANGES_PER_POSITION = 200
MAX_PISTON_EVENTS = 300

SCOPES = {
    "integrated": "Measured on the integrated server: end of every server tick, plus neighbour-update and piston hooks. "
                  "A state that appears and disappears inside one tick without either hook firing is not seen.",
    "remote": "Measured on the remote NeoForge server: end of every server tick, plus neighbour-update and piston hooks. "
              "A state that appears and disappears inside one tick without either hook firing is not seen.",
    "client": "Client samples only, once per client tick. Server ticks can be merged or missed, pulses can be lost "
              "and signal strength is the client's own estimate. Not evidence of server timing.",
}


def tools(server):
    telemetry = Telemetry(server)
    definitions = []

    def register(name, help_text, props):
        def handle(args):
            server.settle()
            try:
                result = getattr(telemetry, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema(props, [])))

    register("server_telemetry",
             "Server-side TPS, MSPT, loaded chunks, scheduled tick / block event queues and natural spawn caps per dimension. "
             "Works for the singleplayer host and for NeoForge servers that installed the mod and allow it; "
             "unavailable on vanilla and Paper. For FPS and ping use check_performance.", {})
    register("record_redstone",
             "Record what up to 64 positions do, tick by tick: block state, received signal, moving pistons, extend/retract events. "
             "Start with positions. To catch something you trigger yourself: wait_seconds=0, trigger it, then call again "
             "with the returned recording_id. source=auto uses the server when it can and says so when it cannot.",
             {"positions": {"type": "array", "minItems": 1, "maxItems": MAX_POSITIONS, "items": server.XYZ},
              "ticks": {"type": "integer", "minimum": 1, "maximum": MAX_TICKS, "default": 100},
              "source": {"type": "string", "enum": ["auto", "server", "client"], "default": "auto"},
              "wait_seconds": {"type": "number", "minimum": 0, "maximum": MAX_WAIT, "default": 15},
              "recording_id": {"type": "string", "description": "Id from an earlier call: wait for or fetch that recording."},
              "cancel": {"type": "boolean", "default": False, "description": "With recording_id: stop now, return what was seen."}})
    return definitions


def _is_int(value):
    return type(value) is int


def request(args):
    """Validate tool arguments and return what is forwarded to the mod."""
    unknown = set(args) - {"positions", "ticks", "source", "wait_seconds", "recording_id", "cancel"}
    if unknown:
        raise ValueError(f"Unknown argument(s): {', '.join(sorted(unknown))}")
    wait = args.get("wait_seconds", 15)
    if type(wait) not in (int, float) or not 0 <= wait <= MAX_WAIT:
        raise ValueError(f"wait_seconds must be 0..{MAX_WAIT}")
    cancel = args.get("cancel", False)
    if type(cancel) is not bool:
        raise ValueError("cancel must be boolean")
    out = {"wait_seconds": wait}
    if "recording_id" in args:
        if any(k in args for k in ("positions", "ticks", "source")):
            raise ValueError("recording_id cannot be combined with positions, ticks or source")
        if not isinstance(args["recording_id"], str) or not args["recording_id"]:
            raise ValueError("recording_id must be the id returned by an earlier call")
        out["recording_id"] = args["recording_id"]
        if cancel:
            out["cancel"] = True
        return out
    if cancel:
        raise ValueError("cancel needs a recording_id")
    positions = args.get("positions")
    if not isinstance(positions, list) or not 1 <= len(positions) <= MAX_POSITIONS:
        raise ValueError(f"positions must be a list of 1..{MAX_POSITIONS} [x,y,z]")
    for p in positions:
        if not isinstance(p, (list, tuple)) or len(p) != 3 or not all(map(_is_int, p)):
            raise ValueError(f"each position must be three integers [x,y,z], got {p!r}")
    ticks = args.get("ticks", 100)
    if not _is_int(ticks) or not 1 <= ticks <= MAX_TICKS:
        raise ValueError(f"ticks must be an integer 1..{MAX_TICKS}")
    source = args.get("source", "auto")
    if source not in ("auto", "server", "client"):
        raise ValueError("source must be auto, server or client")
    out.update(positions=[list(p) for p in positions], ticks=ticks, source=source)
    return out


def signal_summary(initial, changes):
    """Ticks at which the received signal went from 0 to on, and the period if it is steady.

    Uses only end-of-tick values, so several hook rows inside one tick count once.
    """
    per_tick = {}
    for row in changes:
        if row.get("signal", -1) >= 0:
            per_tick[row["t"]] = row["signal"]
    before = initial.get("signal", -1)
    if before < 0:
        return {}
    rising = []
    for t in sorted(per_tick):
        if before == 0 and per_tick[t] > 0:
            rising.append(t)
        before = per_tick[t]
    if not rising:
        return {}
    out = {"signal_on_at": rising[:32]}
    gaps = {b - a for a, b in zip(rising, rising[1:])}
    if len(rising) >= 3 and len(gaps) == 1:
        out["period_ticks"] = gaps.pop()
    return out


def report(raw):
    """Regroup the mod's flat event log by position."""
    out = {k: raw[k] for k in ("status", "reason", "source", "fallback_reason", "dimension",
                               "ticks_requested", "ticks_observed", "start_game_time", "end_game_time") if k in raw}
    source = raw.get("source")
    if source in SCOPES:
        out["scope"] = SCOPES[source]
    if raw.get("status") == "running":
        out["recording_id"] = raw["recording_id"]
        out["next"] = "Call record_redstone again with this recording_id to get the result, or add cancel=true."
        return out
    if "events" not in raw:
        return out
    positions, initial = raw["positions"], raw["initial"]
    changes = [[] for _ in positions]
    pistons = []
    for event in raw["events"]:
        row = {k: v for k, v in event.items() if k not in ("seq", "i")}
        if "i" in event:
            changes[event["i"]].append(row)
        else:
            row.pop("phase", None)
            pistons.append(row)
    cells = []
    for pos, start, rows in zip(positions, initial, changes):
        cell = {"pos": pos, "initial": start, "changes": rows[:MAX_CHANGES_PER_POSITION], **signal_summary(start, rows)}
        if len(rows) > MAX_CHANGES_PER_POSITION:
            cell["changes_omitted"] = len(rows) - MAX_CHANGES_PER_POSITION
        cells.append(cell)
    out["positions"] = cells
    out["piston_events"] = pistons[:MAX_PISTON_EVENTS]
    if len(pistons) > MAX_PISTON_EVENTS:
        out["piston_events_omitted"] = len(pistons) - MAX_PISTON_EVENTS
    if raw.get("dropped_events"):
        out["dropped_events"] = raw["dropped_events"]
        out["warning"] = "The event cap was reached: later changes are missing. Record fewer positions or fewer ticks."
    out["t"] = "t=N: seen during or at the end of the Nth recorded tick. phase end = end-of-tick state; update and piston = mid-tick hooks."
    return out


def warnings(data):
    out = []
    tick = data.get("tick", {})
    target = tick.get("target_tps") or 20
    steady = not (tick.get("paused") or tick.get("frozen") or tick.get("sprinting"))
    if tick.get("paused"):
        out.append("The game is paused: tick figures are from before the pause.")
    if tick.get("frozen"):
        out.append("Ticks are frozen (/tick freeze).")
    if tick.get("sprinting"):
        out.append("A tick sprint is running: TPS is not representative.")
    if steady:
        measured = tick.get("tps_measured")
        if measured is not None and tick.get("tps_window_ticks", 0) >= 20 and measured < target * 0.9:
            out.append(f"Measured {measured:g} TPS against a target of {target:g}.")
        p95 = tick.get("mspt", {}).get("p95")
        if p95 is not None and p95 > 1000 / target:
            out.append(f"95th percentile tick time {p95:g} ms is over the {1000 / target:g} ms budget.")
    for dimension in data.get("dimensions", []):
        spawning = dimension.get("mob_spawning", {})
        if not spawning.get("spawn_mobs_gamerule", True):
            continue
        for name, row in spawning.get("categories", {}).items():
            if 0 < row["global_cap"] <= row["count"]:
                out.append(f"{dimension['id']}: {name} is at its global natural spawn cap ({row['count']}/{row['global_cap']}).")
    return out


class Telemetry:
    def __init__(self, server):
        self.s = server

    def call(self, name, args, timeout):
        try:
            result = self.s.mod_tool(name, args, timeout=timeout)
        except self.s.ModError as exc:
            if str(exc).startswith(f"Unknown tool: {name}"):
                raise self.s.ModError(f"The running mod has no {name} tool. Update mcpbuilder to a build that includes telemetry.") from exc
            raise
        if not isinstance(result, dict):
            raise ValueError(f"Unexpected {name} response: {str(result)[:300]}")
        return result

    def server_telemetry(self, args):
        if args:
            raise ValueError("server_telemetry takes no arguments")
        data = self.call("server_telemetry", {}, timeout=30)
        notes = warnings(data)
        if notes:
            data["warnings"] = notes
        return data

    def record_redstone(self, args):
        forwarded = request(args)
        return report(self.call("record_redstone", forwarded, timeout=forwarded["wait_seconds"] + 45))
