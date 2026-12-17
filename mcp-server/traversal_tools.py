"""Controlled player traversal (dry unless execute=true) and read-only undo inspection.

The mod does the work; this validates arguments before anything is sent and forwards them.
"""
from __future__ import annotations

import json
import math


def tools(server):
    t = Traversal(server)
    boolean = {"type": "boolean", "default": False}
    changed = {"type": "string", "enum": ["refuse", "keep", "overwrite"], "default": "refuse"}
    select = {
        "steps": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 1},
        "id": {"type": "integer"},
        "changed": changed,
        "max_listed": {"type": "integer", "minimum": 0, "maximum": 200, "default": 20},
    }
    definitions = []

    def register(name, help_text, props, required):
        def handle(args):
            try:
                result = getattr(t, name)(args)
            except server.ModError as exc:
                if "Unknown tool" in str(exc):
                    raise server.ModError(
                        f"The running mod has no {name}. Install a mod build that registers TraversalTools and restart the game."
                    ) from exc
                raise
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema(props, required)))

    register(
        "test_traversal",
        "Check whether the player can walk straight from where they stand along waypoints (feet positions). "
        "Default is a dry run that moves nothing and returns per-leg problems and execute_blockers. "
        "execute=true walks the REAL player and needs the user's permission; it stops on any key, mouse movement, "
        "risk (drop, lava, fluid, pressure plate, hostile mob, damage), block or world change, being stuck or a timeout, "
        "and reports where. It does not find detours or open doors: put a waypoint at every corner.",
        {
            "waypoints": {"type": "array", "items": server.XYZ, "minItems": 1, "maxItems": 32},
            "execute": boolean,
            "allow_jump": boolean,
            "max_drop": {"type": "number", "minimum": 0, "maximum": 3, "default": 1},
            "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 60},
            "stuck_seconds": {"type": "integer", "minimum": 1, "maximum": 10, "default": 2},
            "hostile_radius": {"type": "number", "minimum": 0, "maximum": 32, "default": 6},
        },
        ["waypoints"],
    )
    register(
        "preview_undo",
        "Read-only. What undo would do right now (same steps / id / changed arguments): blocks it would set or leave, "
        "entities it would remove or send back, and why it would refuse. Changes nothing.",
        select, [],
    )
    register(
        "undo_conflict_report",
        "Read-only. Risks of running undo right now, worst first: blocks changed by others, the same block in another state, "
        "sign and container data that would be lost, entities that would be killed, buried or lose their wall. "
        "Call it before undoing anything the user may have touched since. Changes nothing.",
        {**select, "server_nbt": {"type": "boolean", "default": True}}, [],
    )
    return definitions


class Traversal:
    def __init__(self, server):
        self.s = server

    def test_traversal(self, args):
        out = {"waypoints": self.waypoints(args.get("waypoints"))}
        for key in ("execute", "allow_jump"):
            out[key] = self.boolean(args, key, False)
        for key, low, high in (("max_drop", 0, 3), ("hostile_radius", 0, 32)):
            if args.get(key) is not None:
                out[key] = self.number(args, key, low, high)
        for key, low, high in (("timeout_seconds", 1, 60), ("stuck_seconds", 1, 10)):
            if args.get(key) is not None:
                out[key] = self.integer(args, key, low, high)

        self.s.settle()
        if not out["execute"]:
            return self.s.mod_tool("test_traversal", out, timeout=45)
        try:
            # The mod answers when the run is over; its own limit is the run timeout plus 12 seconds.
            return self.s.mod_tool("test_traversal", out, timeout=out.get("timeout_seconds", 60) + 60)
        finally:
            # Also after an error: the player may have moved, and walking can change blocks.
            self.s.mark_mutation()

    def preview_undo(self, args):
        out = self.selection(args)
        self.s.settle()
        return self.s.mod_tool("preview_undo", out, timeout=60)

    def undo_conflict_report(self, args):
        out = self.selection(args)
        out["server_nbt"] = self.boolean(args, "server_nbt", True)
        self.s.settle()
        return self.s.mod_tool("undo_conflict_report", out, timeout=120)

    def selection(self, args):
        out = {}
        if args.get("id") is not None and args.get("steps") is not None:
            raise self.s.ToolInput("Give id or steps, not both")
        if args.get("id") is not None:
            out["id"] = self.integer(args, "id", 1, 2**31 - 1)
        elif args.get("steps") is not None:
            out["steps"] = self.integer(args, "steps", 1, 1000)
        if args.get("max_listed") is not None:
            out["max_listed"] = self.integer(args, "max_listed", 0, 200)
        out["changed"] = args.get("changed") or "refuse"
        if out["changed"] not in ("refuse", "keep", "overwrite"):
            raise self.s.ToolInput("changed must be refuse, keep or overwrite")
        return out

    def waypoints(self, value):
        if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= 32:
            raise self.s.ToolInput("waypoints needs 1..32 feet positions [x,y,z]")
        out = []
        for point in value:
            if not isinstance(point, (list, tuple)) or len(point) != 3 or any(type(v) is not int for v in point):
                raise self.s.ToolInput("every waypoint must be [x, y, z] with whole numbers")
            out.append(list(point))
        return out

    def boolean(self, args, key, default):
        value = args.get(key, default)
        # No coercion: the string "false" must never be read as permission to move the player.
        if type(value) is not bool:
            raise self.s.ToolInput(f"{key} must be a boolean")
        return value

    def integer(self, args, key, low, high):
        value = args[key]
        if type(value) is not int or not low <= value <= high:
            raise self.s.ToolInput(f"{key} must be an integer from {low} to {high}")
        return value

    def number(self, args, key, low, high):
        value = args[key]
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise self.s.ToolInput(f"{key} must be a number from {low} to {high}")
        return value
