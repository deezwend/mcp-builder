"""Read-only verification of a finished build: full block states, block-entity NBT and entities.

Every result carries status PASS, FAIL or INCOMPLETE. PASS needs every requested fact to have been read
and to match; anything that could not be read turns a would-be PASS into INCOMPLETE. FAIL is reported as
soon as one readable fact differs, unless the world itself changed during the run.
"""
from __future__ import annotations

import fnmatch
import json
import math
import re


MAX_BOX_CELLS = 4_000_000
MAX_NBT_QUERIES = 256
MAX_DEFAULT_LOOKUPS = 512


def tools(server):
    checker = FullVerify(server)
    xyz = server.XYZ
    common = {
        "blueprint_file": {"type": "string", "description": "Saved blueprint. Give this or blueprint."},
        "blueprint": {"type": "object", "description": "Inline {palette, layers, block_entities?, origin?}."},
        "from": {**xyz, "description": "Build origin, the same as for build. Defaults to the blueprint's origin."},
        "rotation": server.ROT,
        "strict_empty": {"type": "boolean", "default": False,
                         "description": "Blank cells inside the blueprint bounds, short rows included, must be air."},
        "unspecified": {"type": "string", "enum": ["ignore", "report", "default"], "default": "report",
                        "description": "Properties the palette does not name: ignore them, report the ones that are "
                                       "not at the block's default, or require the default."},
        "max_examples": {"type": "integer", "minimum": 1, "maximum": 200, "default": 30},
    }
    complete = {
        **common,
        "block_entities": {"type": "array", "items": {"type": "object"}, "description":
                           "Extra [{pos:[dx,dy,dz], snbt:'{...}' or nbt:{...}, match:'subset'|'exact'}], added to the "
                           "blueprint's own. pos is unrotated and relative to from. A top-level Items list is always "
                           "compared exactly, slot by slot; Items:[] means the container must be empty."},
        "entities": {"type": "array", "items": {"type": "object"}, "description":
                     "[{type, at:[dx,dy,dz], tolerance?, count?, yaw?, yaw_tolerance?, custom_name?, display?:{...}, "
                     "nbt?:{...}|snbt, tags?:[...]}]. at and yaw are unrotated and relative to from. display is "
                     "compared with client data; nbt and tags need a server NBT query."},
        "exclusive_entities": {"type": "array", "items": {"type": "string"}, "description":
                               "Entity type patterns (e.g. 'minecraft:*_display'): any tracked entity of these types "
                               "inside the blueprint bounds that no expectation accounts for is a failure."},
        "tracking_radius": {"type": "number", "minimum": 1, "default": 48, "description":
                            "Entities farther than this from the player are not assumed to be tracked, so their "
                            "absence is INCOMPLETE and not FAIL."},
    }

    def register(name, description, props):
        def handle(args):
            server.settle()
            unknown = sorted(set(args) - set(props))
            if unknown:
                raise server.ToolInput(f"Unknown argument(s): {', '.join(unknown)}")
            try:
                result = getattr(checker, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        return dict(name=name, description=description, handler=handle, inputSchema=server._schema(props))

    return [
        register("verify_block_states",
                 "Read-only. Compare every specified cell of a blueprint with the world: block id, every named "
                 "property, and optionally the unnamed properties against the block's defaults. Sends no fixes. "
                 "Returns PASS, FAIL or INCOMPLETE; INCOMPLETE is not success.", common),
        register("verify_complete",
                 "Read-only. verify_block_states plus block-entity NBT (signs, inventories) and entity/display "
                 "expectations in one report with a status per section. Sends no fixes. INCOMPLETE is not success.",
                 complete),
    ]


# --------------------------------------------------------------------------- #
# SNBT: the mod reports NBT as JSON, blueprints store it as SNBT
# --------------------------------------------------------------------------- #
_NUMBER = re.compile(r"""[+-]?(?:
    (?P<float>(?:\d+\.\d*|\.\d+)(?:e[+-]?\d+)?[fd]?|\d+e[+-]?\d+[fd]?|\d+[fd])
   |(?P<int>\d+)(?:[su]?[bsil])?
)""", re.I | re.X)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "s": " "}


def parse_snbt(text):
    """SNBT to the shape NbtOps -> JsonOps produces: no number types, booleans are 1 and 0."""
    value, end = _snbt_value(text, _skip(text, 0), 0)
    if _skip(text, end) != len(text):
        raise ValueError(f"Unexpected SNBT text at {end}: {text[end:end + 30]!r}")
    return value


def _skip(text, i):
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def _expect(text, i, ch):
    if i >= len(text) or text[i] != ch:
        raise ValueError(f"Expected {ch!r} at {i} in SNBT")
    return _skip(text, i + 1)


def _snbt_string(text, i):
    quote, out = text[i], []
    i += 1
    while i < len(text):
        ch = text[i]
        if ch == quote:
            return "".join(out), i + 1
        if ch == "\\":
            i += 1
            if i >= len(text):
                break
            code = text[i]
            width = {"x": 2, "u": 4, "U": 8}.get(code)
            if width:
                digits = text[i + 1:i + 1 + width]
                if len(digits) != width:
                    break
                out.append(chr(int(digits, 16)))
                i += width
            else:
                out.append(_ESCAPES.get(code, code))
        else:
            out.append(ch)
        i += 1
    raise ValueError("Unterminated SNBT string")


def _snbt_value(text, i, depth):
    if depth > 128:
        raise ValueError("SNBT nested too deeply")
    if i >= len(text):
        raise ValueError("SNBT ended where a value was expected")
    ch = text[i]
    if ch in "\"'":
        return _snbt_string(text, i)
    if ch == "{":
        out = {}
        i = _skip(text, i + 1)
        while i < len(text) and text[i] != "}":
            if text[i] in "\"'":
                key, i = _snbt_string(text, i)
            else:
                start = i
                while i < len(text) and (text[i].isalnum() or text[i] in "_.+-"):
                    i += 1
                key = text[start:i]
                if not key:
                    raise ValueError(f"Expected an SNBT key at {i}")
            i = _expect(text, _skip(text, i), ":")
            out[key], i = _snbt_value(text, i, depth + 1)
            i = _skip(text, i)
            if i < len(text) and text[i] == ",":
                i = _skip(text, i + 1)
            elif i < len(text) and text[i] != "}":
                raise ValueError(f"Expected ',' or '}}' at {i} in SNBT")
        _expect(text, i, "}")
        return out, i + 1
    if ch == "[":
        out = []
        i = _skip(text, i + 1)
        if text[i:i + 2] in ("B;", "I;", "L;"):
            i = _skip(text, i + 2)
        while i < len(text) and text[i] != "]":
            value, i = _snbt_value(text, i, depth + 1)
            out.append(value)
            i = _skip(text, i)
            if i < len(text) and text[i] == ",":
                i = _skip(text, i + 1)
            elif i < len(text) and text[i] != "]":
                raise ValueError(f"Expected ',' or ']' at {i} in SNBT")
        _expect(text, i, "]")
        return out, i + 1
    start = i
    while i < len(text) and (text[i].isalnum() or text[i] in "_.+-"):
        i += 1
    word = text[start:i]
    if not word:
        raise ValueError(f"Unexpected {ch!r} at {i} in SNBT")
    if word in ("true", "false"):
        return int(word == "true"), i
    match = _NUMBER.fullmatch(word)
    if match:
        if match.group("float"):
            return float(word.rstrip("fFdD")), i
        return int(word.rstrip("bBsSiIlLuU")), i
    return word, i


def nbt_differences(expected, actual, exact=False, path=""):
    """Paths at which actual does not satisfy expected. Without exact, extra compound keys are allowed."""
    where = path or "<root>"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            # A text component without styling may be serialized as its bare string.
            if set(expected) == {"text"} and expected["text"] == actual:
                return []
            return [f"{where}: expected {_short(expected)}, found {_short(actual)}"]
        out = []
        for key, value in expected.items():
            sub = f"{path}.{key}" if path else key
            if key not in actual:
                out.append(f"{sub}: expected {_short(value)}, found nothing")
            else:
                out += nbt_differences(value, actual[key], exact, sub)
        if exact:
            out += [f"{path + '.' if path else ''}{key}: unexpected {_short(actual[key])}"
                    for key in actual.keys() - expected.keys()]
        return out
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return [f"{where}: expected {_short(expected)}, found {_short(actual)}"]
        out = []
        for n, (e, a) in enumerate(zip(expected, actual)):
            out += nbt_differences(e, a, exact, f"{path}[{n}]")
        return out
    if isinstance(expected, str):
        if expected == actual or actual == {"text": expected}:
            return []
    elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if isinstance(expected, int) and isinstance(actual, int):
            if expected == actual:
                return []
        elif math.isclose(expected, actual, rel_tol=1e-6, abs_tol=1e-6):
            return []
    elif expected is None and actual is None:
        return []
    return [f"{where}: expected {_short(expected)}, found {_short(actual)}"]


def inventory_differences(expected, actual):
    """Slot-by-slot exact comparison of two Items lists."""
    def slots(items, side):
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError(f"{side} Items is not a list of item compounds")
        out = {}
        for item in items:
            slot = int(item.get("Slot", 0))
            if slot in out:
                raise ValueError(f"{side} Items names slot {slot} twice")
            value = {k: v for k, v in item.items() if k not in ("Slot", "Count")}
            value["count"] = item.get("count", item.get("Count", 1))
            out[slot] = value
        return out

    want, have = slots(expected, "expected"), slots(actual, "actual")
    out = []
    for slot in sorted(want.keys() | have.keys()):
        name = f"Items[slot {slot}]"
        if slot not in have:
            out.append(f"{name}: expected {_short(want[slot])}, found empty")
        elif slot not in want:
            out.append(f"{name}: expected empty, found {_short(have[slot])}")
        else:
            out += nbt_differences(want[slot], have[slot], True, name)
    return out


def _short(value):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    return text if len(text) <= 160 else text[:157] + "..."


# --------------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------------- #
def rotate_point(x, z, rotation):
    """Continuous local x/z to the rotated frame, consistent with rotating whole cells [n, n+1)."""
    if rotation == "clockwise_90":
        return 1 - z, x
    if rotation == "clockwise_180":
        return 1 - x, 1 - z
    if rotation == "counterclockwise_90":
        return z, 1 - x
    return x, z


YAW_TURN = {"none": 0, "clockwise_90": 90, "clockwise_180": 180, "counterclockwise_90": -90}


def _maximum_matching(edges, count):
    """edges[i] lists the entity keys that may satisfy expectation i; returns {key: i}."""
    owner = {}

    def assign(i, seen):
        for key in edges[i]:
            if key in seen:
                continue
            seen.add(key)
            if key not in owner or assign(owner[key], seen):
                owner[key] = i
                return True
        return False

    for i in range(count):
        assign(i, set())
    return owner


class _Findings:
    """Counts with a bounded number of examples."""

    def __init__(self, limit):
        self.limit = limit
        self.counts = {}
        self.examples = []

    def add(self, kind, **detail):
        self.counts[kind] = self.counts.get(kind, 0) + 1
        if len(self.examples) < self.limit:
            self.examples.append({"kind": kind, **detail})

    @property
    def total(self):
        return sum(self.counts.values())


def _status(failures, reasons):
    return "FAIL" if failures else "INCOMPLETE" if reasons else "PASS"


class FullVerify:
    def __init__(self, server):
        self.s = server

    def call(self, name, args):
        return self.s.mod_tool(name, args, timeout=90)

    # ----------------------------------------------------------------- input
    def blueprint(self, args, required):
        if args.get("blueprint_file") and args.get("blueprint") is not None:
            raise ValueError("Give blueprint_file or blueprint, not both")
        if args.get("blueprint_file"):
            return self.s.load_blueprint(str(args["blueprint_file"]))
        bp = args.get("blueprint")
        if bp is None:
            if required:
                raise ValueError("blueprint_file or blueprint is required")
            return None
        if not isinstance(bp, dict) or "palette" not in bp or "layers" not in bp:
            raise ValueError("blueprint needs palette and layers")
        return bp

    def expected_cells(self, bp, origin, rotation, strict_empty):
        """{world pos: state string}, number of skipped blanks, number of cells the blueprint itself does not know."""
        layers, palette = bp["layers"], bp["palette"]
        if not isinstance(layers, list) or not layers or not all(
                isinstance(layer, list) and layer and all(isinstance(row, str) for row in layer) for layer in layers):
            raise ValueError("Expected nonempty layers of string rows")
        if not isinstance(palette, dict):
            raise ValueError("Expected a palette object")
        _, sx, sy, sz = self.s.blueprint_stats(bp)
        if not sx:
            raise ValueError("Blueprint has no cells")
        if bp.get("size", [sx, sy, sz]) != [sx, sy, sz]:
            raise ValueError("Stored blueprint size disagrees with layers")
        if sx * sy * sz > MAX_BOX_CELLS:
            raise ValueError(f"Blueprint bounds hold {sx * sy * sz} cells; verify pieces of at most {MAX_BOX_CELLS}")
        used = {ch for layer in layers for row in layer for ch in row if ch != " "}
        unknown_chars = {"?"} - palette.keys()
        states = {}
        for ch in used - unknown_chars:
            value = palette.get(ch)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Undefined palette character {ch!r}")
            if "{" in value:
                raise ValueError(f"Palette entry {ch!r} contains NBT; put it in block_entities")
            states[ch] = value.strip()
        if rotation != "none" and states:
            turned = self.call("rotate_palette", {"rotation": rotation, "palette": states})
            if not isinstance(turned, dict) or turned.keys() != states.keys():
                raise ValueError("The mod did not return a rotated state for every palette entry")
            states = turned
        cells, skipped, unknown = {}, 0, 0
        for y in range(sy):
            layer = layers[y]
            for z in range(sz):
                row = layer[z] if z < len(layer) else ""
                for x in range(sx):
                    ch = row[x] if x < len(row) else " "
                    if ch == " ":
                        if not strict_empty:
                            skipped += 1
                            continue
                        state = "minecraft:air"
                    elif ch in unknown_chars:
                        unknown += 1
                        continue
                    else:
                        state = states[ch]
                    dx, dy, dz = self.s._rotate_offset(x, y, z, rotation)
                    cells[origin[0] + dx, origin[1] + dy, origin[2] + dz] = state
        a = origin
        b = [origin[i] + v for i, v in enumerate(self.s._rotate_offset(sx - 1, sy - 1, sz - 1, rotation))]
        bounds = [list(map(min, a, b)), list(map(max, a, b))]
        return cells, bounds, skipped, unknown

    def origin(self, args, bp):
        return self.s.pos_arg(args, "from", bp.get("origin") if bp else None)

    @staticmethod
    def rotation(args):
        rotation = args.get("rotation", "none")
        if rotation not in YAW_TURN:
            raise ValueError("Invalid rotation")
        return rotation

    @staticmethod
    def limit(args):
        value = args.get("max_examples", 30)
        if type(value) is not int or not 1 <= value <= 200:
            raise ValueError("max_examples must be an integer in 1..200")
        return value

    # ----------------------------------------------------------- world reads
    def scan_limit(self):
        return int(self.s.load_mod_config().get("maxScanVolume") or 32768)

    def scan(self, low, high, worlds, entities=False):
        scan = self.call("scan_region", {"from": low, "to": high, "include_tags": False,
                                         "include_entities": entities, "display_data": entities})
        worlds.add((scan.get("world_id"), scan.get("dimension")))
        return scan

    def read_states(self, cells, worlds):
        lo = [min(p[i] for p in cells) for i in range(3)]
        hi = [max(p[i] for p in cells) for i in range(3)]
        actual = {}
        for low, high in self.s.scan_slices(lo, hi, self.scan_limit()):
            box_cells = math.prod(high[i] - low[i] + 1 for i in range(3))
            # Sparse blueprints leave whole slices without a single cell to compare.
            if len(cells) < box_cells and not any(
                    all(low[i] <= p[i] <= high[i] for i in range(3)) for p in cells):
                continue
            for x, y, z, state in self.s.scan_cells(self.scan(low, high, worlds)):
                if state and (x, y, z) in cells:
                    actual[x, y, z] = state
        return actual

    def state_parts(self, state):
        ident, props = self.s.parse_state(state)
        if ":" not in ident:
            ident = "minecraft:" + ident
        return ident, props

    def describe(self, ident, cache):
        if ident not in cache:
            info = None
            if len(cache) < MAX_DEFAULT_LOOKUPS:
                try:
                    info = self.call("describe_block_type", {"block": ident})
                except self.s.ModUnavailable:
                    raise
                except self.s.ModError:
                    info = None
            cache[ident] = info if isinstance(info, dict) and "default_state" in info else None
        return cache[ident]

    def environment_reasons(self, worlds):
        """Reasons that make every comparison of this run unreliable."""
        if len(worlds) > 1:
            return ["the world or dimension changed during verification; repeat it"]
        if any(not world or not dimension for world, dimension in worlds):
            return ["the mod did not report world identity (mod 0.7.0 or newer is required)"]
        return []

    def running_job(self):
        try:
            status = self.call("build_status", {"wait_seconds": 0})
        except self.s.ModUnavailable:
            raise
        except self.s.ModError:
            return ["build job state could not be read"]
        if isinstance(status, dict) and (status.get("current") or status.get("queued_jobs")):
            return ["a build job is still running or queued; verify after it finishes"]
        return []

    # ---------------------------------------------------------------- blocks
    def check_blocks(self, args, cells, skipped, unknown, worlds):
        mode = args.get("unspecified", "report")
        if mode not in ("ignore", "report", "default"):
            raise ValueError("unspecified must be ignore, report or default")
        failures, info = _Findings(self.limit(args)), _Findings(self.limit(args))
        actual = self.read_states(cells, worlds) if cells else {}
        cache, no_defaults = {}, set()
        parsed = {}
        for pos, expected in cells.items():
            found = actual.get(pos)
            if found is None:
                continue
            key = expected, found
            if key not in parsed:
                parsed[key] = self.compare_state(expected, found, mode, cache, no_defaults)
            kind, detail, loose = parsed[key]
            if kind:
                failures.add(kind, pos=list(pos), **detail)
            if loose:
                info.add("unspecified_nondefault", pos=list(pos), block=self.state_parts(found)[0], properties=loose)
        reasons = []
        unreadable = len(cells) - len(actual)
        if unreadable:
            sample = [list(p) for p in cells if p not in actual][:5]
            reasons.append(f"{unreadable} cell(s) not readable (chunk not loaded or outside the world), e.g. {sample}")
        if unknown:
            reasons.append(f"{unknown} cell(s) are '?' in the blueprint: they were unloaded when it was saved")
        if not cells and not unknown:
            reasons.append("the blueprint specifies no cells to compare")
        if no_defaults:
            message = f"default state unavailable for {', '.join(sorted(no_defaults)[:8])}"
            if mode == "default":
                reasons.append(message)
        out = dict(status=_status(failures.total, reasons),
                   coverage=dict(specified=len(cells) + unknown, compared=len(actual), unreadable=unreadable,
                                 unknown_in_blueprint=unknown, skipped_blank=skipped),
                   mismatches=failures.counts, examples=failures.examples, incomplete=reasons)
        if mode == "report":
            out["unspecified_nondefault"] = dict(count=info.total, examples=info.examples)
            if no_defaults:
                out["unspecified_nondefault"]["defaults_unavailable"] = sorted(no_defaults)[:20]
        return out, actual

    def compare_state(self, expected, found, mode, cache, no_defaults):
        """(failure kind or None, failure detail, unnamed properties that are not at their default)."""
        want_id, want = self.state_parts(expected)
        have_id, have = self.state_parts(found)
        detail = dict(expected=expected, actual=found)
        want_air, have_air = want_id in self.s.AIR_IDS, have_id in self.s.AIR_IDS
        if want_air or have_air:
            if want_air and have_air:
                return None, {}, {}
            return ("extra" if want_air else "missing"), detail, {}
        if want_id != have_id:
            return "wrong_block", detail, {}
        wrong = {k: [v, have.get(k)] for k, v in want.items() if have.get(k) != v}
        loose = {}
        unnamed = have.keys() - want.keys()
        if unnamed and mode != "ignore":
            info = self.describe(have_id, cache)
            if info is None:
                no_defaults.add(have_id)
            else:
                defaults = self.state_parts(info["default_state"])[1]
                loose = {k: [defaults.get(k), have[k]] for k in sorted(unnamed) if have[k] != defaults.get(k)}
        if mode == "default":
            wrong.update(loose)
            loose = {}
        if wrong:
            return "wrong_state", {**detail, "properties": wrong}, loose
        return None, {}, loose

    # ------------------------------------------------------------ block data
    def block_data_expectations(self, args, bp, origin, rotation):
        entries = list((bp or {}).get("block_entities") or []) + list(args.get("block_entities") or [])
        out = {}
        for n, entry in enumerate(entries):
            if not isinstance(entry, dict) or ("snbt" in entry) == ("nbt" in entry):
                raise ValueError(f"block_entities[{n}] needs pos and exactly one of snbt, nbt")
            local = entry.get("pos")
            if not isinstance(local, list) or len(local) != 3 or any(type(v) is not int for v in local):
                raise ValueError(f"block_entities[{n}].pos must be [dx, dy, dz] integers")
            nbt = parse_snbt(entry["snbt"]) if "snbt" in entry else entry["nbt"]
            if not isinstance(nbt, dict):
                raise ValueError(f"block_entities[{n}]: NBT must be a compound")
            match = entry.get("match", "subset")
            if match not in ("subset", "exact"):
                raise ValueError(f"block_entities[{n}].match must be subset or exact")
            offset = self.s._rotate_offset(*local, rotation)
            pos = tuple(origin[i] + offset[i] for i in range(3))
            if pos in out:
                raise ValueError(f"Two block-entity expectations for {local}")
            out[pos] = ({k: v for k, v in nbt.items() if k not in ("x", "y", "z", "keepPacked")}, match == "exact")
        return out

    def check_block_data(self, expectations, limit, worlds):
        failures = _Findings(limit)
        verified, unreadable, unloaded = 0, [], []
        queries, silent = 0, None
        for pos, (expected, exact) in expectations.items():
            scan = self.scan(list(pos), list(pos), worlds)
            state = next((cell[3] for cell in self.s.scan_cells(scan)), None)
            if state is None:
                unloaded.append(list(pos))
                continue
            if self.s.is_air(state):
                failures.add("missing_block_entity", pos=list(pos), actual=state)
                continue
            if silent or queries >= MAX_NBT_QUERIES:
                unreadable.append(list(pos))
                continue
            queries += 1
            try:
                reply = self.call("inspect_nbt", {"pos": list(pos)})
            except self.s.ModUnavailable:
                raise
            except self.s.ModError as exc:
                unreadable.append(list(pos))
                # Without permission every query waits for its timeout; one is enough to know.
                if "No NBT reply" in str(exc):
                    silent = str(exc)
                continue
            actual = reply.get("nbt") if isinstance(reply, dict) else None
            if not isinstance(actual, dict):
                unreadable.append(list(pos))
                continue
            actual = {k: v for k, v in actual.items() if k not in ("x", "y", "z", "keepPacked")}
            differences = []
            rest = dict(expected)
            if "Items" in rest:
                differences += inventory_differences(rest.pop("Items"), actual.get("Items", []))
                if "LootTable" in actual:
                    differences.append(f"LootTable: contents are not generated yet ({_short(actual['LootTable'])})")
            compared = {k: v for k, v in actual.items() if k != "Items" or "Items" not in expected}
            if exact and "id" not in rest:
                compared.pop("id", None)
            differences += nbt_differences(rest, compared, exact)
            if differences:
                failures.add("block_data", pos=list(pos), block=self.state_parts(state)[0], differences=differences[:12])
            else:
                verified += 1
        reasons = []
        if unloaded:
            reasons.append(f"{len(unloaded)} block-entity position(s) not loaded, e.g. {unloaded[:5]}")
        if unreadable:
            why = silent or (f"query limit of {MAX_NBT_QUERIES} or no usable reply")
            reasons.append(f"server NBT unavailable for {len(unreadable)} position(s), e.g. {unreadable[:5]}: {why}")
        return dict(status=_status(failures.total, reasons), expected=len(expectations), verified=verified,
                    mismatches=failures.counts, examples=failures.examples, incomplete=reasons)

    # -------------------------------------------------------------- entities
    def entity_expectations(self, args, origin, rotation):
        out = []
        allowed = {"type", "at", "tolerance", "count", "yaw", "yaw_tolerance", "custom_name", "display", "nbt", "tags"}
        for n, entry in enumerate(args.get("entities") or []):
            label = f"entities[{n}]"
            if not isinstance(entry, dict):
                raise ValueError(f"{label} must be an object")
            if entry.keys() - allowed:
                raise ValueError(f"{label} has unknown field(s): {', '.join(sorted(entry.keys() - allowed))}")
            kind, at = entry.get("type"), entry.get("at")
            if not isinstance(kind, str) or not kind:
                raise ValueError(f"{label}.type is required")
            if not isinstance(at, list) or len(at) != 3 or not all(
                    type(v) in (int, float) and math.isfinite(v) for v in at):
                raise ValueError(f"{label}.at must be [dx, dy, dz] numbers")
            count = entry.get("count", 1)
            if type(count) is not int or not 1 <= count <= 512:
                raise ValueError(f"{label}.count must be an integer in 1..512")
            tolerance = float(entry.get("tolerance", 0.1))
            if not 0 <= tolerance <= 16:
                raise ValueError(f"{label}.tolerance must be 0..16")
            x, z = rotate_point(at[0], at[2], rotation)
            spec = dict(entry, index=n, count=count, tolerance=tolerance,
                        type=kind if ":" in kind else "minecraft:" + kind,
                        pos=(origin[0] + x, origin[1] + at[1], origin[2] + z))
            if "yaw" in entry:
                spec["yaw"] = float(entry["yaw"]) + YAW_TURN[rotation]
            if isinstance(entry.get("nbt"), str):
                spec["nbt"] = parse_snbt(entry["nbt"])
            for key in ("nbt", "display"):
                if key in entry and not isinstance(spec[key], dict):
                    raise ValueError(f"{label}.{key} must be a compound")
            if rotation != "none" and "Rotation" in (entry.get("display") or {}):
                raise ValueError(f"{label}: use yaw instead of display.Rotation when the build is rotated")
            tags = entry.get("tags", [])
            if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
                raise ValueError(f"{label}.tags must be a list of strings")
            out.append(spec)
        if sum(spec["count"] for spec in out) > 512:
            raise ValueError("At most 512 expected entities per call")
        return out

    @staticmethod
    def client_match(spec, entity):
        """True, False, or None when a needed client fact is absent from the scan."""
        if entity.get("type") != spec["type"] or math.dist(entity["pos"], spec["pos"]) > spec["tolerance"] + 1e-9:
            return False
        if "yaw" in spec:
            if "yaw" not in entity:
                return None
            delta = (entity["yaw"] - spec["yaw"] + 180) % 360 - 180
            if abs(delta) > float(spec.get("yaw_tolerance", 1)):
                return False
        if "custom_name" in spec and entity.get("custom_name") != spec["custom_name"]:
            return False
        if "display" in spec:
            data = entity.get("display")
            if not isinstance(data, dict):
                return None
            if nbt_differences(spec["display"], data):
                return False
        return True

    def check_entities(self, args, specs, patterns, bounds, origin, worlds):
        limit = self.limit(args)
        radius = float(args.get("tracking_radius", 48))
        if not radius >= 1:
            raise ValueError("tracking_radius must be at least 1")
        lo = list(bounds[0]) if bounds else [math.floor(v) for v in specs[0]["pos"]]
        hi = list(bounds[1]) if bounds else list(lo)
        for spec in specs:
            margin = spec["tolerance"] + 1
            for i in range(3):
                lo[i] = min(lo[i], math.floor(spec["pos"][i] - margin))
                hi[i] = max(hi[i], math.floor(spec["pos"][i] + margin))
        if math.prod(hi[i] - lo[i] + 1 for i in range(3)) > MAX_BOX_CELLS:
            raise ValueError("Entity search box is too large; verify pieces separately")
        tracked, unreadable = {}, 0
        for low, high in self.s.scan_slices(lo, hi, self.scan_limit()):
            scan = self.scan(low, high, worlds, entities=True)
            unreadable += sum(cell[3] is None for cell in self.s.scan_cells(scan))
            for entity in scan.get("entities") or []:
                tracked[entity["uuid"]] = entity
        player = self.call("get_player_info", {})
        eye = player.get("pos") if isinstance(player, dict) else None

        def in_range(point):
            return eye is not None and math.dist(eye, point) <= radius

        server_nbt, state = {}, {"queries": 0, "silent": None}

        def query(uuid):
            if uuid not in server_nbt:
                server_nbt[uuid] = None
                if not state["silent"] and state["queries"] < MAX_NBT_QUERIES:
                    state["queries"] += 1
                    try:
                        reply = self.call("inspect_nbt", {"uuid": uuid})
                        if isinstance(reply, dict) and isinstance(reply.get("nbt"), dict):
                            server_nbt[uuid] = reply["nbt"]
                    except self.s.ModUnavailable:
                        raise
                    except self.s.ModError as exc:
                        if "No NBT reply" in str(exc):
                            state["silent"] = str(exc)
            return server_nbt[uuid]

        def match(spec, entity):
            result = self.client_match(spec, entity)
            if result is False or not ("nbt" in spec or spec.get("tags")):
                return result
            data = query(entity["uuid"])
            if data is None:
                return None
            if "nbt" in spec and nbt_differences(spec["nbt"], data):
                return False
            if not set(spec.get("tags") or ()) <= set(data.get("Tags") or ()):
                return False
            return result

        wanted, sure, possible = [], [], []
        for spec in specs:
            verdicts = {uuid: match(spec, entity) for uuid, entity in sorted(tracked.items())}
            for _ in range(spec["count"]):
                wanted.append(spec)
                sure.append([u for u, v in verdicts.items() if v is True])
                possible.append([u for u, v in verdicts.items() if v is not False])
        certain = _maximum_matching(sure, len(wanted))
        best = _maximum_matching(possible, len(wanted))
        matched = set(best.values())

        failures = _Findings(limit)
        reasons = []
        for i, spec in enumerate(wanted):
            if i in matched:
                continue
            place = [round(v, 3) for v in spec["pos"]]
            if unreadable or not in_range(spec["pos"]):
                reasons.append(f"entities[{spec['index']}] {spec['type']} at {place} not found, but that place is "
                               "unloaded or beyond tracking_radius of the player")
            else:
                near = [dict(uuid=u, pos=e["pos"]) for u, e in tracked.items() if e.get("type") == spec["type"]
                        and math.dist(e["pos"], spec["pos"]) <= spec["tolerance"] + 2][:4]
                failures.add("missing_entity", expectation=spec["index"], type=spec["type"], at=place,
                             same_type_nearby=near)
        if len(certain) < len(best):
            why = state["silent"] or "client data or server NBT was unavailable"
            reasons.append(f"{len(best) - len(certain)} expected entity(ies) are present by type and position, but "
                           f"their other properties could not be verified: {why}")

        extras = 0
        if patterns:
            for uuid, entity in sorted(tracked.items()):
                p = entity["pos"]
                inside = all(bounds[0][i] <= p[i] < bounds[1][i] + 1 for i in range(3))
                if inside and uuid not in best and any(fnmatch.fnmatchcase(entity["type"], q) for q in patterns):
                    extras += 1
                    failures.add("unexpected_entity", uuid=uuid, type=entity["type"], pos=p)
            corners = [(x, y, z) for x in (bounds[0][0], bounds[1][0] + 1) for y in (bounds[0][1], bounds[1][1] + 1)
                       for z in (bounds[0][2], bounds[1][2] + 1)]
            if not extras and (unreadable or not all(in_range(c) for c in corners)):
                reasons.append("absence of unexpected entities is unproven: part of the bounds is unloaded or "
                               "beyond tracking_radius of the player")
        return dict(status=_status(failures.total, reasons), expected=len(wanted), verified=len(certain),
                    mismatches=failures.counts, examples=failures.examples, incomplete=reasons[:20])

    # ----------------------------------------------------------------- tools
    def verify_block_states(self, args):
        bp = self.blueprint(args, required=True)
        rotation = self.rotation(args)
        origin = self.origin(args, bp)
        cells, bounds, skipped, unknown = self.expected_cells(bp, origin, rotation, self.strict_empty(args))
        worlds = set()
        reasons = self.running_job()
        out, _ = self.check_blocks(args, cells, skipped, unknown, worlds)
        unreliable = self.environment_reasons(worlds) if worlds else []
        out["incomplete"] = unreliable + reasons + out["incomplete"]
        out["status"] = "INCOMPLETE" if unreliable or reasons else out["status"]
        return {**out, "origin": origin, "rotation": rotation, "bounds": bounds,
                "scope": "Client-visible block states at the time of the scan. Block-entity data and entities are "
                         "not included; use verify_complete."}

    @staticmethod
    def strict_empty(args):
        value = args.get("strict_empty", False)
        if type(value) is not bool:
            raise ValueError("strict_empty must be boolean")
        return value

    def verify_complete(self, args):
        bp = self.blueprint(args, required=False)
        rotation = self.rotation(args)
        origin = self.origin(args, bp)
        limit = self.limit(args)
        strict = self.strict_empty(args)
        patterns = args.get("exclusive_entities") or []
        if not isinstance(patterns, list) or not all(isinstance(p, str) and p for p in patterns):
            raise ValueError("exclusive_entities must be a list of type patterns")
        patterns = [p if ":" in p else "minecraft:" + p for p in patterns]
        if patterns and bp is None:
            raise ValueError("exclusive_entities needs a blueprint to define its bounds")
        if strict and bp is None:
            raise ValueError("strict_empty needs a blueprint")
        # Validate every expectation before the first world read.
        data = self.block_data_expectations(args, bp, origin, rotation)
        specs = self.entity_expectations(args, origin, rotation)
        if bp is None and not data and not specs:
            raise ValueError("Nothing to verify: give a blueprint, block_entities or entities")
        cells = bounds = None
        if bp is not None:
            cells, bounds, skipped, unknown = self.expected_cells(bp, origin, rotation, strict)

        worlds = set()
        reasons = self.running_job()
        idle = dict(status="NOT_REQUESTED")
        sections = dict(blocks=idle, block_data=idle, entities=idle)
        if bp is not None:
            sections["blocks"], _ = self.check_blocks(args, cells, skipped, unknown, worlds)
        if data:
            sections["block_data"] = self.check_block_data(data, limit, worlds)
        if specs or patterns:
            sections["entities"] = self.check_entities(args, specs, patterns, bounds, origin, worlds)
        if data or specs or patterns:
            # NBT replies carry no world id; bracket them with one more identified read.
            self.scan(list(origin), list(origin), worlds)

        unreliable = self.environment_reasons(worlds)
        statuses = {s["status"] for s in sections.values()} - {"NOT_REQUESTED"}
        if unreliable or reasons:
            status = "INCOMPLETE"
        elif "FAIL" in statuses:
            status = "FAIL"
        elif statuses == {"PASS"}:
            status = "PASS"
        else:
            status = "INCOMPLETE"
        return dict(status=status, incomplete=unreliable + reasons, sections=sections, origin=origin,
                    rotation=rotation, not_requested=[k for k, s in sections.items() if s["status"] == "NOT_REQUESTED"],
                    scope="Only the listed expectations. A block entity or entity with no expectation was not "
                          "examined, and sections marked NOT_REQUESTED say nothing about the world.")
