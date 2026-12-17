"""Optional deep checks for audit_build.

Other modules implement the checks. They are looked up in server.TOOLS when a check runs, so this module
imports none of them and works whether or not they are registered. Only the names in CHECKS can be called,
and while a check runs the connection to the mod accepts read-only calls only.
"""
import json
import time
from contextlib import contextmanager

import architecture as arch

# Check name -> tool names that may implement it, first registered one wins.
CHECKS = {
    "verify_complete": ("verify_complete",),
    "check_display_geometry": ("check_display_geometry",),
    "check_visual_contact": ("check_visual_contact",),
    "check_geometry": ("check_geometry",),
    "check_functionality": ("check_functionality",),
    "check_watertight": ("check_watertight",),
    "analyze_room_layout": ("analyze_room_layout",),
    "analyze_furniture": ("analyze_furniture",),
    "check_sightlines": ("check_sightlines",),
    "check_hopper_network": ("check_hopper_network",),
    "check_farm_conditions": ("check_farm_conditions",),
    "server_telemetry": ("server_telemetry", "server_metrics", "telemetry"),
}
ALL = "all"
# Tools whose "from" is a blueprint origin and not a corner of a box. It is filled from audit_build's origin.
ORIGIN_AS_FROM = {"verify_complete"}
# Tools that need at least one of these arguments without marking any single one required in their schema.
ONE_OF = {"verify_complete": ("blueprint_file", "blueprint", "block_entities", "entities")}

# Mod calls a deep check may make. Anything not listed is refused before it leaves this process.
READ_ONLY_MOD_TOOLS = {
    "build_status", "check_light", "check_support", "check_walkability", "client_metrics", "describe_block_type",
    "get_look_target", "get_player_info", "get_status", "get_terrain", "inspect_block", "inspect_nbt",
    "list_block_tags", "read_block_data", "rotate_palette", "scan_region", "search_blocks", "survey_cells",
    "trace_redstone", "record_redstone", "server_telemetry", "server_metrics",
}
CONDITIONAL_MOD_TOOLS = {
    "place_blueprint": lambda a: a.get("dry_run") is True,
    "test_interaction": lambda a: a.get("execute", False) is False,
    "undo": lambda a: a.get("list") is True,
    "protect_area": lambda a: a.get("action") == "list",
}

# Options that would turn a check into an action. Callers may not enable them; if the tool has them they are pinned.
PINNED = {"execute": False, "fix": False, "apply": False, "write": False, "commit": False, "dry_run": True}
READ_ACTIONS = {"check", "get", "inspect", "list", "read", "report", "status"}

DEFAULT_BUDGET = 120
MAX_RESULT_CHARS = 4000
MAX_TOTAL_RESULT_CHARS = 24000
MAX_FINDINGS = 8

PASS, WARN, FAIL, UNKNOWN = "pass", "warn", "fail", "unknown"
STATUS_WORDS = {
    "pass": PASS, "passed": PASS, "ok": PASS, "clean": PASS, "tight": PASS,
    "warn": WARN, "warning": WARN, "warnings": WARN, "advisory": WARN,
    "fail": FAIL, "failed": FAIL, "failure": FAIL, "error": FAIL, "blocked": FAIL, "leaks": FAIL,
    "incomplete": UNKNOWN, "unknown": UNKNOWN, "unverified": UNKNOWN, "inconclusive": UNKNOWN,
    "unsupported": UNKNOWN, "unavailable": UNKNOWN, "partial": UNKNOWN, "not_checked": UNKNOWN,
}
FINDING_KEYS = {
    FAIL: ("failed", "failures", "fails", "hard_failures", "hard", "errors", "critical", "blocking", "leak_faces"),
    WARN: ("warnings", "advisories", "advisory", "risks"),
    UNKNOWN: ("unknown", "unknowns", "unverified", "incomplete", "inconclusive_because", "not_checked", "missing_data"),
}
# Tools that report measurements and no verdict. When all the required counts are present, non-empty counts
# (required or optional) are advisory and empty ones are a pass. Paths are dotted.
ADVISORY_COUNTS = {
    "check_geometry": (("mirror_differences", "isolated_in_box", "possible_single_gaps"),
                       ("state_mirror_differences", "center_plane_asymmetries", "display_mirror.unmatched")),
    "check_display_geometry": (("penetrations", "z_fighting", "visibility_risks"), ()),
    "check_visual_contact": (("display_z_fighting",),
                             tuple("statuses." + s for s in ("buried", "possibly_buried", "floating", "penetrating", "gap"))),
}
UNKNOWN_COUNTS = {
    "check_geometry": ("display_mirror.unknown",),
    "check_visual_contact": ("statuses.unknown", "statuses.orientation_dependent"),
}


def schema_properties():
    return {
        "checks": {"type": "array", "uniqueItems": True, "maxItems": len(CHECKS),
                   "items": {"type": "string", "enum": [*CHECKS, ALL]},
                   "description": "Optional deep checks to run in addition to the standard audit. [\"all\"] runs every one."},
        "check_options": {"type": "object",
                          "description": "Arguments per requested check, e.g. {\"check_geometry\":{\"axis\":\"z\"}}. "
                                         "from/to, scene_id, start, blueprint_file, origin and rotation are inherited."},
        "check_budget_seconds": {"type": "number", "minimum": 1, "maximum": 600, "default": DEFAULT_BUDGET,
                                 "description": "Deep checks not started within this time are reported as unknown."},
    }


def find_tool(server, check):
    for name in CHECKS[check]:
        for tool in server.TOOLS:
            if tool.get("name") == name:
                return tool
    return None


def box_of(args):
    a, b = args["from"], args["to"]
    return [min(a[i], b[i]) for i in range(3)], [max(a[i], b[i]) for i in range(3)]


def validate_value(value, schema, where):
    kind = schema.get("type")
    ok = {
        "string": lambda v: isinstance(v, str),
        "boolean": lambda v: type(v) is bool,
        "integer": lambda v: type(v) is int,
        "number": lambda v: type(v) in (int, float) and v == v and abs(v) != float("inf"),
        "array": lambda v: isinstance(v, (list, tuple)),
        "object": lambda v: isinstance(v, dict),
    }.get(kind) if isinstance(kind, str) else None
    if ok and not ok(value):
        raise ValueError(f"{where} must be {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{where} must be one of {schema['enum']}")
    if type(value) in (int, float):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"{where} must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"{where} must be at most {schema['maximum']}")
    if isinstance(value, (list, tuple)):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            raise ValueError(f"{where} has {len(value)} items, outside the allowed count")
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                validate_value(item, schema["items"], f"{where}[{i}]")
    if isinstance(value, dict) and isinstance(schema.get("properties"), dict):
        for key, item in value.items():
            if key in schema["properties"]:
                validate_value(item, schema["properties"][key], f"{where}.{key}")


def reject_actions(value, where):
    """Action switches are refused at any depth of the options."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in PINNED and item is not PINNED[key]:
                raise ValueError(f"{where}.{key}: audit_build is read-only, only {json.dumps(PINNED[key])} is allowed")
            if key == "action" and (not isinstance(item, str) or item not in READ_ACTIONS):
                raise ValueError(f"{where}.action: audit_build is read-only, allowed: {sorted(READ_ACTIONS)}")
            reject_actions(item, f"{where}.{key}")
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_actions(item, where)


def prepare(server, args):
    """Validate everything that can be validated before the world is read. Returns (names, options, budget) or None."""
    if "checks" not in args:
        for key in ("check_options", "check_budget_seconds"):
            if key in args:
                raise ValueError(f"{key} requires checks")
        return None
    requested = args["checks"]
    if not isinstance(requested, list) or not all(isinstance(n, str) for n in requested):
        raise ValueError("checks must be an array of check names")
    unknown = sorted(set(requested) - set(CHECKS) - {ALL})
    if unknown:
        raise ValueError(f"Unknown checks {unknown[:8]}. Available: {[*CHECKS, ALL]}")
    if len(set(requested)) != len(requested):
        raise ValueError("checks contains duplicates")
    names = list(CHECKS) if ALL in requested else list(requested)
    options = args.get("check_options", {})
    if not isinstance(options, dict):
        raise ValueError("check_options must be an object keyed by check name")
    stray = sorted(set(options) - set(names))
    if stray:
        raise ValueError(f"check_options for checks that were not requested: {stray[:8]}")
    budget = args.get("check_budget_seconds", DEFAULT_BUDGET)
    validate_value(budget, {"type": "number", "minimum": 1, "maximum": 600}, "check_budget_seconds")
    virtual = "scene_id" in args
    for name, given in options.items():
        where = f"check_options.{name}"
        if not isinstance(given, dict):
            raise ValueError(f"{where} must be an object")
        if "scene_id" in given:
            raise ValueError(f"{where}.scene_id: set scene_id on audit_build itself")
        reject_actions(given, where)
        tool = find_tool(server, name)
        schema = (tool or {}).get("inputSchema", {})
        props = schema.get("properties")
        if isinstance(props, dict):
            extra = sorted(set(given) - set(props))
            if extra:
                raise ValueError(f"{where} has unknown fields {extra[:8]}. Accepted: {sorted(props)}")
            validate_value(given, schema, where)
        if name in ORIGIN_AS_FROM:
            continue
        if ("from" in given) != ("to" in given):
            raise ValueError(f"{where}: supply both from and to or neither")
        if "from" in given:
            if virtual or "from" not in args or "to" not in args:
                raise ValueError(f"{where}.from/to needs a live audit box")
            for key in ("from", "to"):
                validate_value(given[key], {"type": "array", "minItems": 3, "maxItems": 3,
                                            "items": {"type": "integer"}}, f"{where}.{key}")
            (lo, hi), (a, b) = box_of(args), box_of(given)
            if any(a[i] < lo[i] or b[i] > hi[i] for i in range(3)):
                raise ValueError(f"{where}: from/to must stay inside the audited box")
    return names, options, budget


def build_args(tool, args, given):
    """Inherited audit arguments that the tool declares, overridden by its own options, with action switches pinned."""
    props = tool.get("inputSchema", {}).get("properties") or {}
    out = {}
    if "scene_id" in args:
        out["scene_id"] = args["scene_id"]
    elif tool["name"] in ORIGIN_AS_FROM:
        if "origin" in args:
            out["from"] = args["origin"]
    elif "from" in props and "to" in props:
        out["from"], out["to"] = box_of(args)
    for key in ("headroom", "start", "blueprint_file", "origin", "rotation", "strict_empty", "ticks"):
        if key in props and key in args:
            out[key] = args[key]
    out.update(given)
    for key, value in PINNED.items():
        if key in props:
            out[key] = value
    return out


@contextmanager
def read_only(server, refused):
    original = server.http_rpc

    def guarded(method, params=None, *rest, **kwargs):
        if method == "tools/call":
            name = (params or {}).get("name")
            call_args = (params or {}).get("arguments") or {}
            allowed = name in READ_ONLY_MOD_TOOLS or (
                name in CONDITIONAL_MOD_TOOLS and CONDITIONAL_MOD_TOOLS[name](call_args))
            if not allowed:
                refused.append(str(name)[:80])
                raise server.ModError(f"Refused: {name} is not a read-only call and audit_build is read-only")
        elif method not in ("tools/list", "initialize", "ping"):
            refused.append(str(method)[:80])
            raise server.ModError(f"Refused: {method} is not allowed during audit_build")
        return original(method, params, *rest, **kwargs)

    server.http_rpc = guarded
    try:
        yield
    finally:
        server.http_rpc = original


def decode(raw):
    if isinstance(raw, dict) and isinstance(raw.get("content"), list):
        text = "\n".join(b.get("text", "") for b in raw["content"]
                         if isinstance(b, dict) and b.get("type") == "text")
        if raw.get("isError"):
            raise ValueError(text.strip() or "tool returned isError")
        raw = text
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    return raw


def describe(key, value):
    """Findings held under one result key, as short strings. Empty values give none."""
    if value is None or value is False or value == 0 or value == "":
        return []
    if value is True:
        return [key]
    if isinstance(value, (int, float)):
        return [f"{key}: {value}"]
    if isinstance(value, str):
        return [f"{key}: {value[:240]}"]
    if isinstance(value, dict):
        if type(value.get("count")) in (int, float):
            if not value["count"]:
                return []
            first = value.get("examples") or []
            example = ": " + compact_json(first[0])[:200] if first else ""
            return [f"{key}: {value['count']}{example}"]
        return [f"{key}: {compact_json(value)[:240]}"] if value else []
    if isinstance(value, (list, tuple)):
        rows = [f"{key}: {(v if isinstance(v, str) else compact_json(v))[:240]}" for v in value[:MAX_FINDINGS]]
        if len(value) > MAX_FINDINGS:
            rows.append(f"{key}: {len(value) - MAX_FINDINGS} more")
        return rows
    return []


def lookup(data, path):
    for key in path.split("."):
        data = data.get(key) if isinstance(data, dict) else None
    return data


def nested_findings(data, found):
    """Verdicts of sub-checks: a list under checks, or named blocks under sections."""
    rows = []
    if isinstance(data.get("checks"), list):
        rows += [(r.get("check", "check"), r.get("status"), r.get("detail")) for r in data["checks"] if isinstance(r, dict)]
    if isinstance(data.get("sections"), dict):
        rows += [(k, r.get("status"), None) for k, r in data["sections"].items() if isinstance(r, dict)]
    for label, status, detail in rows:
        level = STATUS_WORDS.get(status.strip().lower()) if isinstance(status, str) else None
        if level in found:
            found[level].append(f"{label}: {detail or status}"[:240])


def classify(check, data):
    """Return (outcome, {fail: [...], warn: [...], unknown: [...]}). A result without a verdict is never a pass."""
    found = {FAIL: [], WARN: [], UNKNOWN: []}
    if isinstance(data, str):
        head = data.strip()
        first = head.split(None, 1)[0].strip(":.,").lower() if head else ""
        verdict = STATUS_WORDS.get(first)
        upper = head.upper()
        if "INCOMPLETE:" in upper or "NOT FINISHED" in upper:
            found[UNKNOWN].append(head[:240])
        if "FAIL:" in upper or verdict == FAIL:
            found[FAIL].append(head[:240])
        elif verdict == WARN:
            found[WARN].append(head[:240])
        elif verdict == UNKNOWN and not found[UNKNOWN]:
            found[UNKNOWN].append(head[:240])
        elif verdict is None and not found[UNKNOWN]:
            found[UNKNOWN].append("no_verdict: tool returned text without a recognised status")
    elif isinstance(data, dict):
        for level, keys in FINDING_KEYS.items():
            for key in keys:
                if key in data:
                    found[level].extend(describe(key, data[key]))
        nested_findings(data, found)
        for path in UNKNOWN_COUNTS.get(check, ()):
            found[UNKNOWN].extend(describe(path, lookup(data, path)))
        raw_status = data.get("status", data.get("verdict"))
        verdict = STATUS_WORDS.get(raw_status.strip().lower()) if isinstance(raw_status, str) else None
        if verdict is None and type(data.get("ok")) is bool:
            verdict = PASS if data["ok"] else FAIL
        for key in ("complete", "coverage_complete"):
            if data.get(key) is False:
                found[UNKNOWN].append(f"{key}: false")
        if data.get("truncated") is True:
            found[UNKNOWN].append("truncated")
        if verdict in found and not found[verdict]:
            found[verdict].append(f"status: {raw_status if raw_status is not None else 'ok=false'}")
        if verdict is None and not found[FAIL]:
            required, optional = ADVISORY_COUNTS.get(check, ((), ()))
            if required and all(isinstance(data.get(k), dict) and "count" in data[k] for k in required):
                for path in (*required, *optional):
                    found[WARN].extend(describe(path, lookup(data, path)))
            elif not found[WARN] and not found[UNKNOWN]:
                found[UNKNOWN].append("no_verdict: tool result has no recognised status or findings")
    else:
        found[UNKNOWN].append(f"no_verdict: tool returned {type(data).__name__}")
    outcome = FAIL if found[FAIL] else UNKNOWN if found[UNKNOWN] else WARN if found[WARN] else PASS
    return outcome, found


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def prune(value, depth=6):
    if isinstance(value, str):
        return value if len(value) <= 300 else value[:300] + f"... (+{len(value) - 300} chars)"
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else str(value)
    if value is None or isinstance(value, (bool, int)):
        return value
    if depth == 0:
        return "..."
    if isinstance(value, dict):
        out = {str(k): prune(v, depth - 1) for k, v in list(value.items())[:40]}
        if len(value) > 40:
            out["..."] = f"+{len(value) - 40} keys"
        return out
    if isinstance(value, (list, tuple)):
        out = [prune(v, depth - 1) for v in value[:12]]
        if len(value) > 12:
            out.append(f"... +{len(value) - 12} items")
        return out
    return str(value)[:300]


def bounded(value, room):
    pruned = prune(value)
    text = compact_json(pruned)
    limit = min(MAX_RESULT_CHARS, room)
    if len(text) <= limit:
        return pruned, len(text)
    if limit < 400:
        return {"omitted": "output budget used up. Run this check by itself for details."}, 0
    preview = text[:limit // 2]
    return {"truncated_chars": len(text), "preview": preview}, len(preview)


def run(server, plan, args, clock=time.monotonic):
    names, options, budget = plan
    results, room, start = {}, MAX_TOTAL_RESULT_CHARS, clock()
    for check in names:
        entry = dict(outcome=UNKNOWN, fails=[], warnings=[], unknowns=[])
        results[check] = entry
        tool = find_tool(server, check)
        if tool is None:
            entry["unknowns"].append("tool_unavailable: not registered in this server")
            continue
        entry["tool"] = tool["name"]
        schema = tool.get("inputSchema", {})
        if "scene_id" in args and "scene_id" not in (schema.get("properties") or {}):
            entry["unknowns"].append("live_only: this check does not read virtual scenes")
            continue
        call_args = build_args(tool, args, options.get(check, {}))
        missing = sorted(k for k in schema.get("required", []) if k not in call_args)
        if missing:
            entry["unknowns"].append(f"missing_options: {missing}. Supply them in check_options.{check}")
            continue
        one_of = ONE_OF.get(tool["name"])
        if one_of and not any(call_args.get(k) for k in one_of):
            entry["unknowns"].append(f"missing_options: one of {list(one_of)}. Supply it in check_options.{check}")
            continue
        if clock() - start >= budget:
            entry["unknowns"].append(f"budget_exceeded: not started within {budget}s")
            continue
        refused, began = [], clock()
        data = None
        try:
            with read_only(server, refused):
                data = decode(tool["handler"](call_args))
        except Exception as exc:  # noqa: BLE001 - one broken check must not hide the other results
            entry["unknowns"].append(f"error: {type(exc).__name__}: {str(exc)[:300]}")
        else:
            entry["outcome"], found = classify(check, data)
            for key, level in (("fails", FAIL), ("warnings", WARN), ("unknowns", UNKNOWN)):
                entry[key] = [str(f)[:300] for f in found[level][:MAX_FINDINGS + 1]]
            entry["result"], used = bounded(data, room)
            room -= used
            if isinstance(data, dict) and "world" in data:
                entry["_world"] = data["world"]
        entry["seconds"] = round(clock() - began, 2)
        if refused:
            entry["unknowns"].append(f"refused_non_read_only_calls: {refused[:MAX_FINDINGS]}")
            if entry["outcome"] != FAIL:
                entry["outcome"] = UNKNOWN
    return results


def consistency(reader, args, scene):
    """Read the audited box again: results from different moments or worlds cannot be combined into a pass."""
    if "plan" in scene:
        return dict(status="virtual", scope="Projected scene. Nothing was compared with the live world.")
    before = scene["grid"]
    lo, hi = box_of(args)
    try:
        now = reader.region({"from": lo, "to": hi})
    except Exception as exc:  # noqa: BLE001 - an unreadable world is a finding
        return dict(status="unreadable", reason=f"{type(exc).__name__}: {str(exc)[:240]}")
    if now.get("world") != scene.get("world"):
        return dict(status="world_changed", before=scene.get("world"), after=now.get("world"))
    after = now["grid"]
    changed = [[list(p), before.get(p), after.get(p)] for p in sorted(before.keys() | after.keys())
               if before.get(p) != after.get(p)]
    ids = [{e.get("uuid") for e in s.get("entities", [])} for s in (scene, now)]
    appeared, gone = len(ids[1] - ids[0]), len(ids[0] - ids[1])
    if changed or appeared or gone:
        return dict(status="changed", blocks=arch.summary(changed), entities_appeared=appeared,
                    entities_disappeared=gone)
    return dict(status="stable", scope="Block states and tracked entity ids matched before and after the checks.")


def merge(output, results, state, scene):
    failed, warnings, unknown = output["failed"], output["warnings"], output["unverified"]
    world = scene.get("world")
    for check, entry in results.items():
        reported = entry.pop("_world", None)
        if (world and all(world) and isinstance(reported, (list, tuple)) and len(reported) == 2
                and all(reported) and list(reported) != list(world)):
            entry["unknowns"].append("different_world: the check read another world or dimension")
            if entry["outcome"] != FAIL:
                entry["outcome"] = UNKNOWN
        label = "check:" + check
        if entry["outcome"] == FAIL:
            failed.append(label)
        if entry["warnings"]:
            warnings.append(label)
        if entry["unknowns"]:
            unknown.append(f"{label}: {entry['unknowns'][0][:200]}")
    if state["status"] not in ("stable", "virtual"):
        unknown.append("world_consistency: " + state["status"])
    by = {k: [n for n, e in results.items() if e["outcome"] == k] for k in (PASS, WARN, FAIL, UNKNOWN)}
    output["deep"] = dict(checks=results, outcomes=by, world_consistency=state,
                          not_requested=[n for n in CHECKS if n not in results])
    output["status"] = "FAIL" if failed else "INCOMPLETE" if unknown else "WARN" if warnings else "PASS"
    return output
