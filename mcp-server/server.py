#!/usr/bin/env python3
"""
mcpbuilder-hermes — a stdio MCP server for the "MCP Builder" Minecraft mod.

The mod (com.mcpbuilder, NeoForge 26.3) already exposes a JSON-RPC MCP endpoint
on http://127.0.0.1:25590/mcp. This bridge exists because a raw HTTP MCP entry in
Hermes only works while the game is running and joining a world, and because the
mod's raw output (palette indices, 30+ tags per block) is hostile to an LLM.

What this server adds on top of the mod:
  * always-on tool surface (tools exist even when Minecraft is closed)
  * endpoint auto-discovery from the mod's own config (port, bind, token)
  * compact 1-char-per-block layer maps with a legend, brief summaries
  * blueprint round-trip: scan -> file -> build (with rotation), offline-safe
  * chunked builds for structures bigger than maxBlocksPerCall
  * verification (state-subset matching, so auto_connect differences pass)
  * block knowledge cache, usable while the game is closed
  * friendly, actionable errors instead of stack traces

Python 3.9+. Only the optional preview_scene PNG renderer needs Pillow.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

import aging
import design
import views
import diagnostics
import display_geometry
import room_tools
import full_verify
import camera_tools
import farm_tools
import fluid_tools
import traversal_tools
import telemetry_tools
import displays_intent
import shapes_tool
import surface
import circulation
import organic

SERVER_NAME = "mcpbuilder-hermes"
SERVER_VERSION = "2.2.0"
PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
DEFAULT_PORT = 25590

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
STATE_DIR = BASE_DIR / "state"
BLUEPRINT_DIR = BASE_DIR / "blueprints"
for _d in (CACHE_DIR, STATE_DIR, BLUEPRINT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# 1 char per block when the palette is small enough; base36 tokens otherwise.
CHARS = ".:;#*+=%@$&~^ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz0123456789"
AIR_IDS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}

INSTRUCTIONS = """\
Connected to the player's Minecraft client through the MCP Builder mod (NeoForge).
Design every build yourself from blocks; there are no ready-made templates.
Workflow: status -> scene (where am I, what does the ground look like) ->
blocks (verify ids/states; describe explains what facing means for that block) ->
preview (draws compass maps + vertical cross-sections and lists mistakes, no game needed) ->
build / stairs / roof / fence / fill / place -> check (lints + cross-sections) -> screenshot -> verify.

Use check_chunks for coverage. Never accept INCOMPLETE as success. For verify, use the same
origin (from) and rotation as build. Only specified cells and properties are compared.
snapshot and diff compare blocks and tracked entities, not container contents. Use inspect_nbt for those.
test_interaction is read-only by default. Only execute when the requested action permits actual interaction.
Client-side measurements cannot certify server-side simulation.

Use simulate_build for non-mutating plans. Reuse its scene_id with analyze_rooms, analyze_structure,
check_interior, analyze_terrain, simulate_redstone or audit_build. Inspect room targets, chair backs,
headroom, doorways and stair landings before delivery. Confirm warnings visually.
Prefer the intent tools for tricky geometry, texture, symmetry, landscape and autonomous display details:
- stairs / spiral_stairs: straight flights (`stairs`) or helical tower spirals and L/U-turn landing stairs (`spiral_stairs`).
- roof / dome / arch / curve: pitched roofs (`roof`), 2x2x2 stair/slab-smoothed domes/onion domes/vaults/cones (`dome`),
  single arches or multi-bay colonnade arcades (`arch`), and 3D splines/catenary cables/curved bridge decks (`curve`).
- fence / window / detail / fixture: curves & gates (`fence`), leak-free arched windows (`window`), trapdoor trim (`detail`),
  and multi-block error-free elements (`fixture`: double_chest, bed, floor-to-ceiling end_rod_column, hanging_light, rafli_chair, doorway, fireplace).
- surface: shape-preserving wall/roof texturing (`mode=mix`), dithering colour transitions (`mode=gradient`), and moss/ruin/snow/copper weathering (`mode=weather`). Never leave large facades as flat single-block slabs when texture fits the style.
- transform / move: mirror wings across X/Z (`transform action=mirror`), rotate 90/180/270 (`rotate`), repeat floors/bays (`linear_array`), or complete 4-way symmetric buildings (`radial_array`), carrying blocks, chest items, signs and display entities together.
- terrain / tree / path: sculpt hills, floating islands, ponds, smoothed slopes and terraces (`terrain`), custom organic trees with persistent leaves (`tree`), and terrain-following curved paths, roads, boardwalks or railways (`path`).
- illuminate: room-aware invisible `minecraft:light[level=15]` grid inside enclosed rooms.
- AUTONOMOUS DISPLAY PASS (`signage`, `prop`, `display` — balanced / Dengeli density, WITHOUT waiting for the user to ask!):
  Whenever you build a shop, cafe, restaurant, office, stadium, workshop, street facade, vehicle, or furnished interior,
  proactively add balanced micro-details where 1x1x1 blocks are too coarse:
  * `signage`: put a 3D framed `shop_sign` or `hanging_sign` (with optional `icon` item emblem) on commercial/named facades,
    `menu_board` behind counters, `scoreboard` in arenas, or `plaque` on doors/monuments.
  * `prop`: use `angled_beam` for diagonal roof trusses/struts, `awning` over shop windows, `wheel` on vehicles, and
    `shelf_goods`, `table_setting`, `wall_rack`, or `desk_setup` on bare shelves, counters and seated tables.
  * Check `check_interior` / `audit_build` `enrichment_opportunities` before delivery and fulfil relevant hints while keeping
    entity counts balanced and FPS-friendly. Never write raw summon NBT by hand.
- views: look at a finished build from all sides, or at a room from its four corners, in one call.

The player can pause, cancel and undo builds with keys in the game (mod 0.14.0). "PAUSED BY THE PLAYER" is neither a hang
nor an error: do not cancel, resend or start other builds; tell the user and wait. After "stopped by the player" ask what
they want before building on. In a build of several calls `announce` tells the players in the game what is happening:
progress with a stage name at each step, 100 when everything is done, a message only at real milestones.

A finished build is compared with the world (mod 0.10.0): "NOT FINISHED: n blocks are not as planned" means the
build is not done, whatever the command count says.

Blocks use command syntax: minecraft:oak_stairs[facing=north,half=bottom].
Only specify the properties you care about; auto_connect computes fence/wall/pane connections,
stair corner shapes, and fence gate in_wall flags against both planned and existing neighbours.
Thin blocks (fences, walls, panes, iron bars):
- they never connect diagonally. Along a curve every step must share a side (mod 0.6.0 adds the missing
  corner blocks and lists them in corner_fixes);
- never put them over or beside a door: the door stands at the edge of its cell, they stand in the middle, and
  a gap shows. Use a full wall block or full glass (mod 0.6.0 swaps them and lists doorway_fixes).

Blueprints are top-down compass maps: layers[0] is the lowest y; in each layer
row 0 is the NORTH edge and later rows go south (+z); character 0 is the WEST
edge and characters go east (+x). facing=north points up the map, south down,
east right, west left. ' ' means "leave unchanged". Design on this map and pass
the rotation from status; it turns positions and facings toward the player
(who stands north of the build looking south when rotation is none).
build(auto_fix=true) automatically repairs common stair/gate/torch/slab mistakes before sending.

Facing cheat sheet (more in blocks describe):
- stairs: facing = the direction you walk UP. Staircase climbing south = a
  diagonal of stairs[facing=south]. Roof: north slope facing=south, south slope
  facing=north. half=top = upside-down.
- doors / fence gates: facing = the direction you walk through (perpendicular to fence line).
- slabs: use type=top or double under fences, doors, torches, beds, or furniture (type=bottom leaves a 0.5 gap).
- windows & arches: NEVER place arch stairs or slabs in the same 1-block wall layer as glass (neither panes
  nor full glass seal a stair cutout) and never mix glass_pane with full glass. Use `window`, put full glass
  1 block behind the arch, or move decorative arch/rosette stairs 1 block outward as exterior trim.
- wall torches, ladders, wall signs: facing points AWAY from the supporting wall.
- chests, furnaces, barrels: facing = where the front looks. Beds: foot -> head.
Lighting: monsters spawn only where block light is 0. Never aim for a higher level or place lamps on
a grid. Base light is hidden (flush froglight/glowstone, light under carpet); visible lanterns and
torches are sparse decoration, at most about one per 60 floor blocks. check reports the real light.
Only loaded chunks work.

Connections and passages (mod 0.4.0+):
- Before building anything with rooms or stairs, write down the places that must be reachable.
- dry_run=true on any build tool changes nothing: it returns the final block states,
  protected-passage violations and, with walk={start, targets}, whether a player gets there.
- After building, run check and walk (check_walkability). A build with an unreachable target or any
  'breaks', 'see-through', 'glazing', 'doorway' or 'disconnected' issue is NOT finished. Fix the design; never
  delete a blocking block without knowing what it is for.
- A stair step needs two free cells above it and the lowest 0.8 of a third one. A top slab
  in that third cell still blocks. stairs keeps its headroom protected; use protect for
  doorways and corridors.
"""


# --------------------------------------------------------------------------- #
# errors
# --------------------------------------------------------------------------- #
class ModError(Exception):
    """The mod answered with an error."""


class ModUnavailable(ModError):
    """The game is not running / endpoint unreachable."""


# --------------------------------------------------------------------------- #
# endpoint discovery
# --------------------------------------------------------------------------- #
def _candidate_minecraft_dirs():
    env = os.environ.get("MCPBUILDER_MC_DIR")
    if env:
        yield Path(env)
    home = Path.home()
    appdata = os.environ.get("APPDATA")
    candidates = []
    if appdata:
        candidates.append(Path(appdata) / ".minecraft")
    candidates += [
        home / "AppData" / "Roaming" / ".minecraft",
        home / ".minecraft",
        home / "Library" / "Application Support" / "minecraft",
        home / ".var" / "app" / "com.mojang.Minecraft" / ".minecraft",
    ]
    seen = set()
    for c in candidates:
        key = str(c).lower()
        if key in seen:
            continue
        seen.add(key)
        if c.is_dir():
            yield c


def _config_candidates():
    """Yield (path, mtime) for every mcpbuilder config we can find."""
    env = os.environ.get("MCPBUILDER_CONFIG")
    if env and Path(env).is_file():
        p = Path(env)
        yield p, p.stat().st_mtime
    for mc in _candidate_minecraft_dirs():
        direct = list((mc / "config").glob("*mcpbuilder*.toml")) if (mc / "config").is_dir() else []
        for p in direct:
            yield p, p.stat().st_mtime
        versions = mc / "versions"
        if versions.is_dir():
            for p in versions.glob("*/config/*mcpbuilder*.toml"):
                try:
                    yield p, p.stat().st_mtime
                except OSError:
                    continue


def _parse_simple_toml(text: str) -> dict:
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("[") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.split(" #", 1)[0].strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            out[key] = val[1:-1]
        elif val.lower() in ("true", "false"):
            out[key] = val.lower() == "true"
        else:
            try:
                out[key] = int(val)
            except ValueError:
                try:
                    out[key] = float(val)
                except ValueError:
                    out[key] = val
    return out


_config_cache = {"key": None, "value": None}


def load_mod_config(force: bool = False) -> dict:
    """Newest mcpbuilder config + the endpoint derived from it."""
    env_url = os.environ.get("MCPBUILDER_URL", "").strip()
    env_token = os.environ.get("MCPBUILDER_TOKEN", "").strip()
    best = None
    for path, mtime in _config_candidates():
        if best is None or mtime > best[1]:
            best = (path, mtime)
    key = (str(best[0]) if best else None, best[1] if best else None, env_url, env_token)
    if not force and _config_cache["key"] == key:
        return _config_cache["value"]

    cfg = {
        "config_path": str(best[0]) if best else None,
        "bindAddress": "127.0.0.1",
        "port": DEFAULT_PORT,
        "authToken": "",
        "maxBlocksPerCall": 100000,
        "maxScanVolume": 32768,
        "undoHistory": 30,
        "allowCommands": True,
        "commandsPerTick": 2,
    }
    if best:
        try:
            cfg.update(_parse_simple_toml(best[0].read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    if env_url:
        cfg["url"] = env_url
    else:
        host = str(cfg.get("bindAddress") or "127.0.0.1")
        if host in ("0.0.0.0", "::", "[::]"):
            host = "127.0.0.1"
        cfg["url"] = f"http://{host}:{int(cfg.get('port') or DEFAULT_PORT)}/mcp"
    if env_token:
        cfg["authToken"] = env_token
    _config_cache.update(key=key, value=cfg)
    return cfg


# --------------------------------------------------------------------------- #
# JSON-RPC over HTTP to the mod
# --------------------------------------------------------------------------- #
_rpc_id = 0
_rpc_lock = threading.Lock()


def http_rpc(method: str, params: dict | None = None, timeout: float = 120.0) -> dict:
    global _rpc_id
    cfg = load_mod_config()
    url = cfg["url"]
    with _rpc_lock:
        _rpc_id += 1
        rid = _rpc_id
    payload = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": f"{SERVER_NAME}/{SERVER_VERSION}",
    }
    token = str(cfg.get("authToken") or "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code == 401:
            raise ModError(
                "MCP Builder rejected the request (401): the mod has an authToken set "
                f"in {cfg.get('config_path') or 'its config'}; set MCPBUILDER_TOKEN to the same value."
            ) from exc
        raise ModError(f"MCP Builder HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ConnectionRefusedError) or "refused" in str(reason).lower():
            raise ModUnavailable(
                f"Minecraft is not reachable at {url}. Start Minecraft (NeoForge 26.3), "
                "join a world, and make sure the mcpbuilder mod loaded. "
                f"Config: {cfg.get('config_path') or 'not found (using default 25590)'}"
            ) from exc
        raise ModUnavailable(f"Cannot reach MCP Builder at {url}: {reason}") from exc
    except TimeoutError as exc:
        raise ModError(f"MCP Builder did not answer within {timeout:.0f}s.") from exc

    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ModError(f"MCP Builder returned non-JSON: {body[:300]}") from exc
    if "error" in data:
        err = data["error"]
        raise ModError(f"MCP error {err.get('code')}: {err.get('message')}")
    return data.get("result") or {}


def mod_tool_raw(name: str, args: dict | None = None, timeout: float = 120.0) -> dict:
    """Call a mod tool and return the raw MCP result object (supports text + image content)."""
    result = http_rpc("tools/call", {"name": name, "arguments": args or {}}, timeout=timeout)
    blocks = result.get("content") or []
    if result.get("isError"):
        text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        raise ModError(text.strip() or f"{name} failed")
    return result


def mod_tool(name: str, args: dict | None = None, timeout: float = 120.0):
    """Call a mod tool; return parsed JSON when possible, else raw text."""
    result = mod_tool_raw(name, args, timeout=timeout)
    blocks = result.get("content") or []
    text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text


def _rotate_offset(dx: int, dy: int, dz: int, rotation: str) -> tuple[int, int, int]:
    """Rotate a local offset identically to Minecraft's BlockPos.rotate(Rotation)."""
    r = (rotation or "none").strip().lower()
    if r in ("clockwise_90", "90"):
        return (-dz, dy, dx)
    if r in ("clockwise_180", "180"):
        return (-dx, dy, -dz)
    if r in ("counterclockwise_90", "270", "-90"):
        return (dz, dy, -dx)
    return (dx, dy, dz)


def is_available() -> tuple[bool, str]:
    try:
        http_rpc("ping", {}, timeout=5)
        return True, "ok"
    except ModError as exc:
        return False, str(exc)


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def base36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, 36)
        out.append(digits[r])
    return "".join(reversed(out))


def parse_state(state: str) -> tuple[str, dict]:
    state = (state or "").strip()
    if "[" not in state:
        return state, {}
    ident, _, rest = state.partition("[")
    props = {}
    for part in rest.rstrip("]").split(","):
        if not part.strip():
            continue
        k, _, v = part.partition("=")
        props[k.strip()] = v.strip()
    return ident.strip(), props


def state_matches(expected: str, actual: str) -> bool:
    """Expected may omit properties; compare id + every property it names."""
    eid, eprops = parse_state(expected)
    aid, aprops = parse_state(actual)
    if eid != aid:
        return False
    return all(aprops.get(k) == v for k, v in eprops.items())


def is_air(state: str) -> bool:
    return parse_state(state)[0] in AIR_IDS


def pos_arg(args: dict, key: str, default=None):
    value = args.get(key, default)
    if value is None:
        raise ToolInput(f"'{key}' is required, e.g. [123, 64, -45].")
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ToolInput(f"'{key}' must be [x, y, z].")
    try:
        return [int(value[0]), int(value[1]), int(value[2])]
    except (TypeError, ValueError) as exc:
        raise ToolInput(f"'{key}' must contain integers.") from exc


class ToolInput(Exception):
    """Bad arguments supplied by the caller."""


def int_arg(args, key, default, lo=None, hi=None):
    value = args.get(key, default)
    if value is None:
        value = default
    try:
        value = int(value)
    except (TypeError, ValueError) as exc:
        raise ToolInput(f"'{key}' must be an integer.") from exc
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def bool_arg(args, key, default=False):
    value = args.get(key, default)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def strip_tags(obj, keep: bool):
    if keep or not isinstance(obj, dict):
        return obj
    for key in ("block_tags", "fluid_tags", "entity_type_tags"):
        obj.pop(key, None)
    return obj


def jdump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# palette <-> characters
# --------------------------------------------------------------------------- #
def palette_tokens(palette: list[dict]) -> tuple[dict[int, str], dict[str, dict], int]:
    """Return index->token, token->palette entry, token width."""
    entries = sorted(palette, key=lambda p: p.get("index", 0))
    width = 1 if len(entries) <= len(CHARS) else len(base36(max(0, len(entries) - 1)))
    idx_to_tok, tok_to_entry = {}, {}
    for n, entry in enumerate(entries):
        idx = int(entry.get("index", n))
        tok = CHARS[n] if width == 1 else base36(n).rjust(width, "0")
        idx_to_tok[idx] = tok
        tok_to_entry[tok] = entry
    return idx_to_tok, tok_to_entry, width


def _row_tokens(row: str) -> list[str]:
    return row.split(" ") if row else []


def scan_index_map(scan: dict) -> dict:
    return {int(p.get("index", i)): p for i, p in enumerate(scan.get("palette") or [])}


def scan_cells(scan: dict):
    """Yield (x, y, z, state or None) for every cell in a scan."""
    ox, oy, oz = scan["origin"]
    sx, sy, sz = scan["size"]
    by_index = scan_index_map(scan)
    for y, rows in enumerate(scan.get("layers") or []):
        for z, row in enumerate(rows):
            for x, tok in enumerate(_row_tokens(row)):
                if tok == "?":
                    yield ox + x, oy + y, oz + z, None
                else:
                    entry = by_index.get(int(tok))
                    state = (entry or {}).get("state")
                    yield ox + x, oy + y, oz + z, None if state == "minecraft:void_air" else state


def render_layers(scan: dict, max_chars: int = 20000) -> str:
    ox, oy, oz = scan["origin"]
    sx, sy, sz = scan["size"]
    idx_to_tok, tok_to_entry, width = palette_tokens(scan.get("palette") or [])
    lines = [
        f"region origin={scan['origin']} size={scan['size']} (x →, rows = z, one cell per block)",
    ]
    used = set()
    for y, rows in enumerate(scan.get("layers") or []):
        lines.append(f"y={oy + y}")
        for z, row in enumerate(rows):
            out = []
            for tok in _row_tokens(row):
                if tok == "?":
                    out.append("?" * max(1, width))
                    used.add("?")
                else:
                    t = idx_to_tok.get(int(tok), "?")
                    out.append(t)
                    used.add(t)
            lines.append(f"{oz + z:>7} |{''.join(out)}")
        if sum(len(x) + 1 for x in lines) > max_chars:
            lines.append("... truncated (call with a smaller region or format='brief')")
            break
    lines.append("legend:")
    for tok, entry in tok_to_entry.items():
        if tok in used:
            lines.append(f"  {tok:<2} {entry.get('state')}")
    if "?" in used:
        lines.append("  ?  chunk not loaded")
    return "\n".join(lines)


def summarize_scan(scan: dict, keep_tags: bool, max_entities: int = 12) -> str:
    palette = scan.get("palette") or []
    counts: dict[int, int] = {}
    unloaded = 0
    for rows in scan.get("layers") or []:
        for row in rows:
            for tok in _row_tokens(row):
                if tok == "?":
                    unloaded += 1
                else:
                    counts[int(tok)] = counts.get(int(tok), 0) + 1
    total = sum(counts.values())
    by_index = scan_index_map(scan)
    lines = [
        f"region origin={scan['origin']} size={scan['size']} cells={total}"
        + (f" unloaded={unloaded}" if unloaded else ""),
    ]
    top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:12]
    lines.append("blocks:")
    for idx, n in top:
        entry = by_index.get(idx, {})
        pct = 100.0 * n / total if total else 0
        lines.append(f"  {n:>7}  {pct:5.1f}%  {entry.get('state')}")
    if len(counts) > len(top):
        lines.append(f"  ... {len(counts) - len(top)} more states")
    if keep_tags:
        lines.append("tagged palette:")
        for entry in palette[:20]:
            lines.append(f"  {entry.get('state')}: {', '.join(entry.get('block_tags') or [])}")
    entities = scan.get("entities") or []
    if entities:
        if max_entities <= 0:
            lines.append(f"entities: {len(entities)} (not listed)")
        else:
            lines.append(f"entities ({len(entities)}):")
            for e in entities[:max_entities]:
                lines.append(
                    f"  {e.get('type')} at {e.get('block_pos')}"
                    + (f" name={e.get('name')}" if e.get("name") else "")
                )
            if len(entities) > max_entities:
                lines.append(f"  ... {len(entities) - max_entities} more")
    if scan.get("warning"):
        lines.append(f"warning: {scan['warning']}")
    return "\n".join(lines)


def render_map(scan: dict) -> str:
    """Top-down map: topmost non-air block per column."""
    ox, oy, oz = scan["origin"]
    sx, sy, sz = scan["size"]
    by_index = scan_index_map(scan)
    top: dict[tuple[int, int], tuple[int, int]] = {}
    for y, rows in enumerate(scan.get("layers") or []):
        for z, row in enumerate(rows):
            for x, tok in enumerate(_row_tokens(row)):
                if tok == "?":
                    continue
                entry = by_index.get(int(tok), {})
                if is_air(entry.get("state", "")):
                    continue
                key = (x, z)
                if key not in top or y > top[key][0]:
                    top[key] = (y, int(tok))
    present = sorted({v[1] for v in top.values()})
    tok_by_idx = {}
    width = 1 if len(present) <= len(CHARS) else len(base36(max(0, len(present) - 1)))
    for n, idx in enumerate(present):
        tok_by_idx[idx] = CHARS[n] if width == 1 else base36(n).rjust(width, "0")
    lines = [f"top-down map of {scan['origin']} size {scan['size']} (x →, rows = z)"]
    for z in range(sz):
        row = []
        for x in range(sx):
            hit = top.get((x, z))
            row.append("?" if hit is None else tok_by_idx.get(hit[1], "?"))
        lines.append(f"{oz + z:>7} |{''.join(row)}")
    lines.append("legend:")
    seen = set()
    for (_, _), (y, idx) in top.items():
        if idx in seen:
            continue
        seen.add(idx)
        lines.append(f"  {tok_by_idx.get(idx)}  {by_index.get(idx, {}).get('state')}  (top y={oy + y})")
    return "\n".join(lines)


def render_terrain(terrain: dict, show_heights: bool = False) -> str:
    pal = {int(p.get("index", i)): p for i, p in enumerate(terrain.get("palette") or [])}
    surface = terrain.get("surface") or []
    top = terrain.get("top") or []
    present = set()
    for row in top:
        for tok in _row_tokens(row):
            if tok != "?":
                present.add(int(tok))
    present = sorted(present)
    width = 1 if len(present) <= len(CHARS) else len(base36(max(0, len(present) - 1)))
    tok_by_idx = {
        idx: (CHARS[n] if width == 1 else base36(n).rjust(width, "0"))
        for n, idx in enumerate(present)
    }
    (fx, fz), (tx, tz) = terrain["from"], terrain["to"]
    heights = []
    for row in surface:
        for tok in _row_tokens(row):
            if tok != "?":
                heights.append(int(tok))
    lines = [
        f"terrain x {fx}..{tx}, z {fz}..{tz} (x →, rows = z)"
        + (f" | ground y {min(heights)}..{max(heights)} avg {sum(heights) / len(heights):.1f}" if heights else ""),
    ]
    for zi, row in enumerate(top):
        toks = _row_tokens(row)
        cells = []
        for tok in toks:
            cells.append("?" * max(1, width) if tok == "?" else tok_by_idx[int(tok)])
        lines.append(f"{fz + zi:>7} |{''.join(cells)}")
    if show_heights and surface:
        lines.append("heights:")
        for zi, row in enumerate(surface):
            lines.append(f"{fz + zi:>7} |{row}")
    lines.append("legend:")
    for idx in present:
        lines.append(f"  {tok_by_idx[idx]}  {pal.get(idx, {}).get('state')}")
    if "?" in "".join(top):
        lines.append("  ?  chunk not loaded")
    return "\n".join(lines)


def format_placed(check: dict) -> list[str]:
    """What the mod found when it compared the world with the plan after the build (mod 0.10.0+)."""
    checked, wrong, unloaded = (int(check.get(k) or 0) for k in ("checked", "wrong", "unloaded"))
    lines = []
    if wrong:
        lines.append(f"  NOT FINISHED: {wrong} of {checked} blocks are not in the world as planned. Look at why before "
                     "going on (protection plugin, falling block, missing support, somebody building here):")
        lines += [f"    {line}" for line in (check.get("examples") or [])[:12]]
        if wrong > 12:
            lines.append(f"    ... and {wrong - min(12, len(check.get('examples') or []))} more")
    elif checked and not (check.get("state_differences") or check.get("liquid_differences")):
        lines.append(f"  checked in the world: all {checked} blocks are as planned")
    for kind in ("state", "liquid"):
        count = check.get(kind + "_differences")
        if count:
            lines.append(f"  REVIEW: {count} {kind} differences in {checked} checked cells. Verify before repair.")
            lines.extend(f"    {example}" for example in (check.get(kind + "_examples") or [])[:12])
    if unloaded:
        lines.append(f"  {unloaded} block(s) could not be checked: their chunks are not loaded")
    return lines


PAUSED_TEXT = (
    "PAUSED BY THE PLAYER in the game. This is not a hang, a timeout or an error, and nothing is lost. Do not cancel it, "
    "send it again or start other builds. Tell the user the build is paused and that F8 or /mcpbuilder resume continues "
    "it; when they have resumed, call job to wait for it."
)
STOPPED_BY_PLAYER = "stopped by the player"


def is_paused(obj) -> bool:
    """Whether a job or a build_status answer says that the player holds the builds back (mod 0.14.0+)."""
    return isinstance(obj, dict) and bool(obj.get("paused") or (obj.get("current") or {}).get("paused"))


def waiting_hint(obj, otherwise: str) -> str:
    """What to say about a build that is still running: the player's pause, or the usual advice."""
    return PAUSED_TEXT if is_paused(obj) else otherwise


def summarize_job(obj: dict) -> str:
    if not isinstance(obj, dict):
        return str(obj)
    state = obj.get("state", "?")
    bits = [
        f"state={state}",
        f"job={obj.get('job_id')}",
        f"commands {obj.get('commands_sent', 0)}/{obj.get('commands_total', obj.get('commands', 0))}",
        f"succeeded={obj.get('succeeded', 0)}",
        f"failed={obj.get('failed', 0)}",
    ]
    if obj.get("no_change"):
        bits.append(f"no_change={obj['no_change']}")
    if obj.get("seconds") is not None:
        bits.append(f"{obj['seconds']}s")
    lines = [" ".join(bits)]
    if is_paused(obj):
        lines.append(f"  {PAUSED_TEXT}")
    if STOPPED_BY_PLAYER in str(state):
        lines.append("  The player stopped this build on purpose. Blocks already sent stay. Do not send it again; ask the "
                     "user what they want instead.")
    for key in ("blocks_to_change", "commands", "cinematic", "already_correct",
                "skipped_by_replace_filter", "skipped_unloaded_or_out_of_world",
                "auto_added_parts", "neighbour_updates", "protected_zone", "undo_id",
                "kept_changed_blocks", "removing_entities"):
        if key in obj:
            lines.append(f"  {key}: {obj[key]}")
    if obj.get("placed_check"):
        lines += format_placed(obj["placed_check"])
    if obj.get("skipped"):
        lines.append("  block data that could not be written:")
        lines += [f"    - {line}" for line in obj["skipped"][:15]]
    if obj.get("errors"):
        lines.append("  errors:")
        for err in obj["errors"][:10]:
            lines.append(f"    - {err}")
    if obj.get("door_fixes"):
        lines.append(format_door_fixes(obj))
    if obj.get("gap_fixes"):
        lines.append(format_gap_fixes(obj))
    if obj.get("glazing_fixes"):
        lines.append(format_glazing_fixes(obj))
    lines += format_thin_fixes(obj)
    lines += format_checks(obj)
    if obj.get("support_issues"):
        lines.append(format_issues(obj["support_issues"]))
    if obj.get("note"):
        lines.append(f"  note: {obj['note']}")
    if obj.get("hint") and not is_paused(obj):
        lines.append(f"  hint: {obj['hint']}")
    return "\n".join(lines)


def job_finished(obj: dict) -> bool:
    return isinstance(obj, dict) and obj.get("state") in ("done", "cancelled") and obj.get("current") is None


def job_outcome(st: dict, job_id):
    """What became of this one job. The newest finished job may be another one, e.g. the player's undo of ours."""
    current, last = st.get("current"), st.get("last_finished")
    if job_id is None:  # nothing to tell jobs apart by
        return current or last or st
    for job in (st.get("job"), current, last):
        if isinstance(job, dict) and job.get("job_id") == job_id:
            return job
    if isinstance(current, dict) and int(current.get("job_id") or 0) < int(job_id):
        return {**current, "state": "running", "job_id": job_id}  # ours still waits behind it
    return {"state": "unknown: another job ran after it, so how this one ended cannot be told", "job_id": job_id}


def job_stopped(state) -> bool:
    """The job did not reach its end, or nobody knows: nothing may be built on top of it."""
    return str(state or "").startswith(("cancelled", "unknown"))


def undo_problem(job: dict) -> str:
    """Why an undo job cannot be called undone, or an empty string when the world was checked and is right."""
    state = str(job.get("state") or "?")
    if state != "done":
        return "paused by the player" if is_paused(job) else state
    check = job.get("placed_check") or {}
    if check.get("wrong"):
        return f"{check['wrong']} block(s) are not back as they were"
    if check.get("unloaded"):
        return f"{check['unloaded']} block(s) could not be checked, their chunks are not loaded"
    if not check and job.get("failed"):
        return f"{job['failed']} command(s) failed"
    return ""


def wait_job(wait_seconds: int, cancel: bool = False, job_id=None) -> dict:
    args = {"wait_seconds": max(0, min(int(wait_seconds), 100))}
    if job_id is not None:
        args["job_id"] = job_id  # older mods ignore it
    if cancel:
        args["cancel"] = True
    return mod_tool("build_status", args, timeout=max(30, args["wait_seconds"] + 30))


def format_walk(report: dict) -> str:
    results = report.get("results") or []
    ok = report.get("all_reached")
    lines = [
        ("walk: every target reachable" if ok else "walk: NOT PASSABLE - the build is not finished")
        + (" (jumping allowed)" if report.get("jumping_allowed") else "")
    ]
    for r in results:
        head = f"  {r.get('target')} [{r.get('direction')}] {r.get('from')} -> {r.get('to')}: "
        if r.get("reached"):
            extra = "".join(
                f", {label} {r[key]}" for key, label in (("jumps", "jumps"), ("biggest_drop", "drop")) if key in r
            )
            lines.append(head + "ok" + extra)
            continue
        lines.append(head + f"BLOCKED: {r.get('problem')}; got as far as {r.get('closest_reached')}")
        for blocker in r.get("blockers") or []:
            lines.append(f"      {blocker.get('pos')} {blocker.get('block')}: {blocker.get('reason')}")
    if report.get("open_drops"):
        lines.append("unguarded drops a player can reach from the start (holes, open edges); add a floor or railing "
                     "unless intended:")
        lines += [f"  stand at {d.get('edge')}: falls {d.get('depth')} blocks" for d in report["open_drops"]]
    return "\n".join(lines)


def format_issues(issues: list) -> str:
    if not issues:
        return "support: no problems found"
    critical = [i for i in issues if i.get("kind") in ("breaks", "see-through", "glazing", "doorway", "disconnected")]
    if critical:
        lines = [
            f"BUILD NOT FINISHED - {len(critical)} critical support/window/wall issue(s) found "
            "(fix all 'breaks', 'see-through', 'glazing', 'doorway' and 'disconnected' issues before finishing):"
        ]
    else:
        lines = ["support problems ('breaks' must be fixed; 'see-through' beside glass almost always; 'gap'/'floating' if unintended):"]
    lines += [f"  {i.get('kind'):<11} {i.get('pos')} {i.get('block')}: {i.get('message')}" for i in issues]
    return "\n".join(lines)


def format_gap_fixes(report: dict) -> str:
    total = report.get("gap_fix_count", len(report.get("gap_fixes") or []))
    lines = [f"gaps closed ({total} slab(s) made double; gap_fix=off keeps them):"]
    lines += [f"  {line}" for line in report.get("gap_fixes") or []]
    return "\n".join(lines)


def format_glazing_fixes(report: dict) -> str:
    total = report.get("glazing_fix_count", len(report.get("glazing_fixes") or []))
    lines = [f"arched windows sealed ({total}; glazing_fix=off keeps them):"]
    lines += [f"  {line}" for line in report.get("glazing_fixes") or []]
    return "\n".join(lines)


def format_thin_fixes(report: dict) -> list[str]:
    """Blocks the mod swapped at doors and corners it added to curved lines (mod 0.6.0+)."""
    lines = []
    if report.get("doorway_fixes"):
        total = report.get("doorway_fix_count", len(report["doorway_fixes"]))
        lines.append(f"thin blocks at doors replaced ({total}; a gap would show there. To have bars or panes above "
                     "a door, put a full block directly above the door and them above that):")
        lines += [f"  {line}" for line in report["doorway_fixes"]]
    if report.get("corner_fixes"):
        total = report.get("corner_fix_count", len(report["corner_fixes"]))
        lines.append(f"diagonal steps closed ({total} block(s) added; thin blocks never connect diagonally):")
        lines += [f"  {line}" for line in report["corner_fixes"]]
    return lines


def format_checks(report: dict) -> list[str]:
    """Half built doors, stairs the mod turned, and where each seat looks (mod 0.5.2+)."""
    lines = []
    if report.get("incomplete_parts"):
        lines.append("INCOMPLETE doors, tall plants or beds (only one half will exist):")
        lines += [f"  {line}" for line in report["incomplete_parts"]]
    if report.get("stair_fixes"):
        total = report.get("stair_fix_count", len(report["stair_fixes"]))
        lines.append(f"backwards stairs turned ({total}; stair_fix=off keeps them):")
        lines += [f"  {line}" for line in report["stair_fixes"]]
    if report.get("seats"):
        lines.append("seats: check each one looks where you meant (facing is the BACK REST side, so flip it if not):")
        lines += [f"  {line}" for line in report["seats"]]
        hidden = report.get("seat_row_count", 0) - len(report["seats"])
        if hidden > 0:
            lines.append(f"  ... {hidden} more row(s) not listed; dry_run the build in parts to see them")
    return lines


def format_door_fixes(report: dict) -> str:
    return "double door hinges paired:\n" + "\n".join(f"  {line}" for line in report.get("door_fixes") or [])


def format_dry_run(report: dict) -> str:
    lines = ["DRY RUN - nothing was changed"]
    for key in ("blocks_to_change", "neighbour_updates", "commands", "strict", "already_correct",
                "skipped_by_replace_filter", "skipped_unloaded_or_out_of_world", "auto_added_parts"):
        if key in report:
            lines.append(f"  {key}: {report[key]}")
    if report.get("door_fixes"):
        lines.append(format_door_fixes(report))
    if report.get("gap_fixes"):
        lines.append(format_gap_fixes(report))
    if report.get("glazing_fixes"):
        lines.append(format_glazing_fixes(report))
    lines += format_thin_fixes(report)
    lines += format_checks(report)
    if report.get("containers_replaced"):
        lines.append("  CONTAINERS THIS WOULD REPLACE (refused if they hold items):")
        lines += [f"    {v}" for v in report["containers_replaced"]]
    if report.get("protected_violations"):
        lines.append(f"  PROTECTED PASSAGE VIOLATIONS ({report.get('protected_violation_count')}):")
        lines += [f"    {v}" for v in report["protected_violations"]]
    changes = report.get("changes") or []
    if changes:
        lines.append("planned blocks (x y z state; 'neighbour' = existing block whose shape changes):")
        lines += ["  " + " ".join(str(part) for part in row) for row in changes]
        if report.get("changes_truncated"):
            lines.append(f"  ... {report['changes_truncated']} more (raise max_listed)")
    if report.get("support_issues"):
        lines.append(format_issues(report["support_issues"]))
    if report.get("walk"):
        lines.append(format_walk(report["walk"]))
    return "\n".join(lines)


def walk_after_build(args) -> str:
    """Run the walk request that came with a real build against the finished world."""
    request = dict(args.get("walk") or {})
    for key in ("origin", "rotation"):
        if args.get(key) not in (None, ""):
            request.setdefault(key, args[key])
    time.sleep(1.0)  # the client applies the server's block updates a moment later
    return format_walk(mod_tool("check_walkability", request, timeout=130))


def finish_build(initial, wait_seconds: int) -> str:
    """initial is a build tool result; wait if still running; return text."""
    if isinstance(initial, dict) and initial.get("dry_run"):
        return format_dry_run(initial)
    return build_text(finished_job(initial, wait_seconds))


def build_text(job) -> str:
    text = summarize_job(job)
    if isinstance(job, dict) and job.get("state") == "running":
        text += "\n  (still running, but paused)" if is_paused(job) else "\n  (still running; call job to wait more)"
    return text


# --------------------------------------------------------------------------- #
# block cache
# --------------------------------------------------------------------------- #
CACHE_FILE = CACHE_DIR / "blocks.json"
_cache_lock = threading.Lock()


def _cache_read() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _cache_write(data: dict) -> None:
    with _cache_lock:
        try:
            CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


def cached_call(cache_key: str, tool: str, args: dict, refresh: bool = False):
    data = _cache_read()
    if not refresh and cache_key in data:
        return data[cache_key], True
    try:
        value = mod_tool(tool, args, timeout=60)
    except ModUnavailable:
        if cache_key in data:
            return data[cache_key], True
        raise
    data[cache_key] = value
    _cache_write(data)
    return value, False


# --------------------------------------------------------------------------- #
# blueprint helpers
# --------------------------------------------------------------------------- #
def _blueprint_chars():
    """One character per palette entry: the usual set first, then accented and Greek letters."""
    yield from CHARS
    for code in range(0xC0, 0x3FF):
        ch = chr(code)
        if ch.isalpha() and ch.isprintable() and ch not in CHARS:
            yield ch


def blueprint_from_scan(scan: dict, name: str | None = None) -> dict:
    entries = scan.get("palette") or []
    states = {int(e.get("index", i)): e.get("state") for i, e in enumerate(entries)}
    pool = _blueprint_chars()
    char_of: dict[int, str] = {}
    layers = []
    for rows in scan.get("layers") or []:
        out_rows = []
        for row in rows:
            out = []
            for tok in _row_tokens(row):
                if tok == "?":
                    out.append("?")
                    continue
                idx = int(tok)
                if idx not in char_of:
                    ch = next(pool, None)
                    if ch is None:
                        raise ToolInput("Too many different block states for one blueprint; save a smaller region.")
                    char_of[idx] = ch
                out.append(char_of[idx])
            out_rows.append("".join(out))
        layers.append(out_rows)
    return {
        "format": "mcpbuilder-blueprint/1",
        "name": name or "blueprint",
        "origin": scan["origin"],
        "size": scan["size"],
        "palette": {ch: states.get(idx) for idx, ch in char_of.items()},
        "layers": layers,
    }


def load_blueprint(path: str) -> dict:
    p = Path(path)
    names = [path] if path.endswith(".json") else [path, path + ".json"]
    if not p.is_absolute():
        candidates = []
        for name in names:
            candidates += [BLUEPRINT_DIR / name, BASE_DIR / name, Path.cwd() / name]
        for c in candidates:
            if c.is_file():
                p = c
                break
    if not p.is_file():
        raise ToolInput(f"Blueprint file not found: {path}")
    try:
        bp = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolInput(f"Cannot read blueprint {p}: {exc}") from exc
    if not isinstance(bp, dict) or "palette" not in bp or "layers" not in bp:
        raise ToolInput(f"{p} is not a blueprint (needs palette + layers).")
    bp.setdefault("name", p.stem)
    return bp


def _mod_has(tool: str) -> bool:
    tools = http_rpc("tools/list", {}, timeout=15)
    return tool in {t.get("name") for t in (tools or {}).get("tools") or []}


def add_block_data(bp: dict, a, b) -> str:
    """Put sign text, banner patterns, heads and container items of the scanned box into the blueprint."""
    if not _mod_has("read_block_data"):
        return "block data (sign text, chest contents) not saved: needs MCP Builder mod 0.9.0 or newer"
    res = mod_tool("read_block_data", {"from": a, "to": b}, timeout=120)
    low = [min(a[i], b[i]) for i in range(3)]
    entries = [{"pos": [e["pos"][i] - low[i] for i in range(3)], "snbt": e["snbt"]}
               for e in res.get("entries") or []]
    lines = []
    if entries:
        bp["block_entities"] = entries
        lines.append(f"block data saved for {len(entries)} block(s) (signs, banners, heads, pots, containers with items)")
    unread = res.get("unreadable_containers") or []
    if unread:
        lines.append(f"contents of {len(unread)} container(s) could NOT be read (the server gave no NBT); "
                     "they will be empty in a copy")
    return "\n".join(lines)


DATA_LATER = ("When the cause is gone, build(resume=true) writes it (and puts back what is missing of the last tile). "
              "If the player stopped or undid the build, ask the user first.")


def write_blueprint_data(bp: dict, origin, rotation: str, world=None, args=None, player_stops=None) -> tuple[str, bool]:
    """Send the blueprint's block data behind the blocks.

    world and player_stops are those of the build: the data must not go to another world, nor onto blocks the
    player has stopped or undone since. Returns text to append to the build result, and whether the data still
    has to be written.
    """
    entries = bp.get("block_entities")
    if not entries:
        return "", False
    if args and args.get("replace_filter"):
        return ("\nblock data not written: with replace_filter some cells may still hold other blocks, and their "
                "chests or signs would be overwritten."), False
    if not _mod_has("write_block_data"):
        return "\nblock data (sign text, chest contents) not written: needs MCP Builder mod 0.9.0 or newer.", False
    payload = {"entries": entries, "origin": origin, "rotation": rotation}
    if world:
        payload["expect_world"] = world
    if player_stops is not None:
        payload["expect_player_stops"] = player_stops
    try:
        res = mod_tool("write_block_data", payload, timeout=130)
    except ModError as exc:
        # The blocks stand; their report must not be lost together with the data.
        return f"\nblock data (sign text, chest contents) NOT written: {exc}\n{DATA_LATER}", True
    text = f"\nblock data for {len(entries)} block(s):\n" + summarize_job(res)
    if isinstance(res, dict) and job_stopped(res.get("state")):
        return f"{text}\nblock data NOT complete. {DATA_LATER}", True
    return text, False


def blueprint_stats(bp: dict) -> tuple[int, int, int]:
    blocks = sum(1 for layer in bp["layers"] for row in layer for ch in row if ch != " ")
    sy = len(bp["layers"])
    sz = max((len(layer) for layer in bp["layers"]), default=0)
    sx = max((len(row) for layer in bp["layers"] for row in layer), default=0)
    return blocks, sx, sy, sz  # type: ignore[return-value]


def tile_blueprint(bp: dict, max_cells: int):
    """Split a blueprint into (dy, dz, sub-layers) tiles of <= max_cells non-space cells."""
    layers = bp["layers"]
    tiles = []
    cur, cur_y0, cur_cells = [], 0, 0

    def flush():
        nonlocal cur, cur_y0, cur_cells
        if cur:
            tiles.append((cur_y0, 0, cur))
        cur, cur_cells = [], 0

    for y, layer in enumerate(layers):
        cells = sum(1 for row in layer for ch in row if ch != " ")
        if cells == 0:
            if cur:
                cur.append(layer)
            continue
        if cur and cur_cells + cells > max_cells:
            flush()
            cur_y0 = y
        if not cur:
            cur_y0 = y
        if cells <= max_cells:
            cur.append(layer)
            cur_cells += cells
            continue
        # single layer too big: split its rows (z ranges)
        rows = layer
        z0, chunk, count = 0, [], 0
        for z, row in enumerate(rows):
            rc = sum(1 for ch in row if ch != " ")
            if chunk and count + rc > max_cells:
                tiles.append((y, z0, [chunk]))
                z0, chunk, count = z, [], 0
            chunk.append(row)
            count += rc
        if chunk:
            tiles.append((y, z0, [chunk]))
    flush()
    return tiles


def _blueprint_world_bounds(bp: dict, origin, rotation: str) -> tuple[list[int], list[int]]:
    _, sx, sy, sz = blueprint_stats(bp)
    ox, oy, oz = origin
    xs, ys, zs = [], [], []
    for dx in (0, max(0, sx - 1)):
        for dy in (0, max(0, sy - 1)):
            for dz in (0, max(0, sz - 1)):
                rx, ry, rz = _rotate_offset(dx, dy, dz, rotation)
                xs.append(ox + rx)
                ys.append(oy + ry)
                zs.append(oz + rz)
    return [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]


def _merge_tile_report(acc: dict, res: dict) -> None:
    if not isinstance(res, dict):
        return
    for key in ("gap_fixes", "glazing_fixes", "door_fixes", "stair_fixes", "seats", "incomplete_parts",
                "doorway_fixes", "corner_fixes"):
        acc[key].extend(res.get(key) or [])
    for issue in res.get("support_issues") or []:
        sig = (issue.get("kind"), tuple(issue.get("pos") or ()))
        if sig not in acc["issue_sigs"]:
            acc["issue_sigs"].add(sig)
            acc["support_issues"].append(issue)


def _format_tile_reports(acc: dict) -> list[str]:
    lines: list[str] = []
    if acc["door_fixes"]:
        lines.append(format_door_fixes({"door_fixes": acc["door_fixes"]}))
    if acc["gap_fixes"]:
        lines.append(format_gap_fixes({"gap_fixes": acc["gap_fixes"], "gap_fix_count": len(acc["gap_fixes"])}))
    if acc["glazing_fixes"]:
        lines.append(format_glazing_fixes({"glazing_fixes": acc["glazing_fixes"], "glazing_fix_count": len(acc["glazing_fixes"])}))
    lines += format_thin_fixes({"doorway_fixes": acc["doorway_fixes"], "corner_fixes": acc["corner_fixes"]})
    lines += format_checks({
        "incomplete_parts": acc["incomplete_parts"],
        "stair_fixes": acc["stair_fixes"],
        "stair_fix_count": len(acc["stair_fixes"]),
        "seats": acc["seats"],
        "seat_row_count": len(acc["seats"]),
    })
    if acc["support_issues"]:
        lines.append(format_issues(acc["support_issues"]))
    return lines


def _save_build_state(bp, origin, rotation, extra, tile: int, chunk: int, world, player_stops=None) -> None:
    """player_stops: given when the build was not stopped, so that resume notices a stop that comes later.

    After a stop it is left out: the agent was told to ask the user, and resuming is then their decision.
    """
    state = {"blueprint": bp, "origin": origin, "rotation": rotation, "extra_args": extra,
             "tile": tile, "chunk": chunk, "world": world, "player_stops": player_stops}
    (STATE_DIR / "last_build.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def stopped_text(tile: int, tiles: int, state: str) -> str:
    if STOPPED_BY_PLAYER in state:
        advice = ("The player did this on purpose: ask the user before you go on. They may also have undone a tile with F10; "
                  "build(resume=true) continues from this tile and does not put an undone one back.")
    elif state.startswith("unknown"):
        advice = "Look at the area with verify and ask the user before you go on; build(resume=true) sends this tile again."
    else:
        advice = "When the cause is gone, build(resume=true) continues from this tile."
    return f"STOPPED at tile {tile + 1}/{tiles}: {state}\nNo further tiles were sent. {advice}"


def build_tiles(bp: dict, origin, rotation: str, max_cells: int, wait_seconds: int, extra_args: dict | None = None,
                start: int = 0, world: str | None = None, player_stops: int | None = None):
    """Place a blueprint in tiles and write its block data; returns (summary text, done bool).

    player_stops is how often the player had pressed cancel or undo when the first tile was queued (mod 0.14.0+).

    A tile number only means something together with the chunk size it was cut with, so both are saved for
    resume, as is the world the build began in (mod 0.9.0+): later tiles must not go anywhere else.
    """
    tiles = tile_blueprint(bp, max_cells)
    ox, oy, oz = origin
    deadline = time.time() + wait_seconds
    total_cells = 0
    commands = succeeded = failed = 0
    errors = []
    placed = {"checked": 0, "wrong": 0, "unloaded": 0, "examples": []}
    acc = {
        "gap_fixes": [], "glazing_fixes": [], "door_fixes": [], "stair_fixes": [], "doorway_fixes": [], "corner_fixes": [],
        "seats": [], "incomplete_parts": [], "support_issues": [], "issue_sigs": set(),
    }
    extra = {k: v for k, v in (extra_args or {}).items() if k not in ("origin", "rotation", "expect_world")}
    for n in range(start, len(tiles)):
        dy, dz, layers = tiles[n]
        rdx, rdy, rdz = _rotate_offset(0, dy, dz, rotation)
        args = {
            "origin": [ox + rdx, oy + rdy, oz + rdz],
            "palette": bp["palette"],
            "layers": layers,
            "rotation": rotation,
        }
        args.update(extra)
        if world:
            args["expect_world"] = world
        if player_stops is not None:
            args["expect_player_stops"] = player_stops
        remaining = max(1, int(deadline - time.time()))
        try:
            res = mod_tool("place_blueprint", args, timeout=130)
        except ModError as exc:
            by_player = STOPPED_BY_PLAYER in str(exc)
            _save_build_state(bp, origin, rotation, extra, n, max_cells, world, None if by_player else player_stops)
            if by_player:
                return stopped_text(n, len(tiles), "stopped by the player between two tiles"), False
            raise ModError(f"{exc}\nStopped at tile {n + 1}/{len(tiles)}; the tiles before it were sent. "
                           "Fix the cause, then build(resume=true) continues from this tile.") from exc
        if isinstance(res, dict) and res.get("state") == "running":
            job_id = res.get("job_id")
            res = job_outcome(wait_job(min(remaining, 30), job_id=job_id), job_id)
        if isinstance(res, dict):
            world = world or res.get("world")
            total_cells += int(res.get("blocks_to_change") or 0)
            commands += int(res.get("commands") or 0)
            succeeded += int(res.get("succeeded") or 0)
            failed += int(res.get("failed") or 0)
            errors += (res.get("errors") or [])[:5]
            check = res.get("placed_check") or {}
            for key in ("checked", "wrong", "unloaded", "state_differences", "liquid_differences"):
                placed[key] = placed.get(key, 0) + int(check.get(key) or 0)
            for key in ("examples", "state_examples", "liquid_examples"):
                placed[key] = (placed.get(key, []) + (check.get(key) or []))[:12]
            _merge_tile_report(acc, res)
            state = str(res.get("state") or "")
            if player_stops is None:
                player_stops = res.get("player_stops")
            if job_stopped(state):
                _save_build_state(bp, origin, rotation, extra, n, max_cells, world)
                return stopped_text(n, len(tiles), state), False
            if state == "running":
                _save_build_state(bp, origin, rotation, extra, n, max_cells, world, player_stops)
                return (
                    f"partial: placed {n + 1}/{len(tiles)} tiles, ~{total_cells} blocks planned, "
                    f"commands sent {commands}, succeeded {succeeded}, failed {failed}\n"
                    + waiting_hint(res, "The build is still running. Call job to wait, then build(resume=true) "
                                        "to send the remaining tiles.")
                    + (" Then build(resume=true) sends the remaining tiles." if is_paused(res) else "")
                ), False
        if time.time() >= deadline and n + 1 < len(tiles):
            _save_build_state(bp, origin, rotation, extra, n + 1, max_cells, world, player_stops)
            return (
                f"partial: {n + 1}/{len(tiles)} tiles sent (~{total_cells} blocks, "
                f"{commands} commands). Time budget reached; call build(resume=true) to continue."
            ), False

    (STATE_DIR / "last_build.json").unlink(missing_ok=True)
    if len(tiles) > 1:
        b_from, b_to = _blueprint_world_bounds(bp, origin, rotation)
        post = real_support(b_from, b_to)
        if post:
            _merge_tile_report(acc, {"support_issues": post})

    sent = len(tiles) - start
    lines = [
        (f"resumed build finished: tiles {start + 1}..{len(tiles)} of {len(tiles)}" if start
         else f"built {len(tiles)} tile(s)")
        + f", ~{total_cells} blocks planned, {commands} commands, succeeded={succeeded} failed={failed}"
    ]
    if sent > 1:
        lines.append(f"undo entries created: {sent} (call undo with steps={sent} to revert them)")
    if errors:
        lines.append("errors:")
        lines += [f"  - {e}" for e in errors[:8]]
    lines += format_placed(placed)
    lines += _format_tile_reports(acc)
    data_text, data_missing = write_blueprint_data(bp, origin, rotation, world, extra, player_stops)
    if data_missing:
        _save_build_state(bp, origin, rotation, extra, len(tiles) - 1, max_cells, world)
    return "\n".join(lines) + data_text, True


# --------------------------------------------------------------------------- #
# tool implementations
# --------------------------------------------------------------------------- #
def t_status(args):
    cfg = load_mod_config(force=True)
    lines = [
        f"endpoint: {cfg['url']}",
        f"config: {cfg.get('config_path') or 'not found (defaults)'}",
        f"limits: maxBlocksPerCall={cfg.get('maxBlocksPerCall')} "
        f"maxScanVolume={cfg.get('maxScanVolume')} "
        f"commandsPerTick={cfg.get('commandsPerTick')} undoHistory={cfg.get('undoHistory')} "
        f"allowCommands={cfg.get('allowCommands')}",
    ]
    try:
        info = mod_tool("get_player_info", {}, timeout=20)
    except ModUnavailable as exc:
        lines.append(f"status: OFFLINE — {exc}")
        return "\n".join(lines)
    except ModError as exc:
        lines.append(f"status: reachable, but not usable — {exc}")
        return "\n".join(lines)
    lines.append(
        f"player: {info.get('name')} in {info.get('dimension')} at {info.get('block_pos')} "
        f"(yaw {info.get('yaw')}, pitch {info.get('pitch')}, facing {info.get('facing')})"
    )
    lines.append(
        f"build: origin {info.get('suggested_origin')} rotation={info.get('build_rotation')} "
        f"| /setblock={info.get('can_setblock')} /fill={info.get('can_fill')} "
        f"| multiplayer={info.get('multiplayer')} render={info.get('render_distance_chunks')} chunks "
        f"| world y {info.get('world_min_y')}..{info.get('world_max_y')}"
    )
    players = info.get("visible_players") or []
    lines.append(f"visible players: {len(players)}" + (f" ({', '.join(players[:8])}...)" if len(players) > 8 else f" ({', '.join(players)})" if players else ""))
    lines.append(f"note: {info.get('note')}")
    return "\n".join(lines)


def t_scene(args):
    radius = int_arg(args, "radius", 16, 2, 64)
    info = mod_tool("get_player_info", {}, timeout=20)
    px, _, pz = info["block_pos"]
    terrain = mod_tool(
        "get_terrain",
        {"from": [px - radius, pz - radius], "to": [px + radius, pz + radius]},
        timeout=40,
    )
    lines = [
        f"player {info.get('name')} @ {info.get('dimension')} block_pos={info.get('block_pos')} "
        f"facing={info.get('facing')} yaw={info.get('yaw')} pitch={info.get('pitch')}",
        f"build origin={info.get('suggested_origin')} rotation={info.get('build_rotation')} "
        f"setblock={info.get('can_setblock')} fill={info.get('can_fill')} multiplayer={info.get('multiplayer')}",
        render_terrain(terrain),
    ]
    if bool_arg(args, "include_look", True):
        try:
            look = mod_tool("get_look_target", {"range": 32}, timeout=20)
            lb = look.get("looking_at_block")
            le = look.get("looking_at_entity")
            if lb:
                lines.append(
                    f"look: block {lb.get('state')} at {lb.get('pos')} face={lb.get('face')} "
                    f"place_against={lb.get('place_against_pos')}"
                )
            else:
                lines.append("look: no block in range")
            if le:
                lines.append(f"look: entity {le.get('type')} at {le.get('block_pos')} distance={le.get('distance')}")
        except ModError as exc:
            lines.append(f"look: unavailable ({exc})")
    lines.append("hint: scan for exact block states, build to build, verify to check.")
    return "\n".join(lines)


def t_scan(args):
    settle()
    a = pos_arg(args, "from")
    b = pos_arg(args, "to")
    keep = bool_arg(args, "include_tags", False)
    cfg = load_mod_config()
    sx, sy, sz = (abs(b[i] - a[i]) + 1 for i in range(3))
    volume = sx * sy * sz
    limit = int(cfg.get("maxScanVolume") or 32768)
    if volume > limit:
        raise ToolInput(
            f"Region is {volume} blocks ({sx}x{sy}x{sz}); the mod limit is {limit}. "
            "Scan smaller pieces (or raise maxScanVolume in the mod config)."
        )
    scan = mod_tool(
        "scan_region",
        {
            "from": a,
            "to": b,
            "include_tags": keep,
            "include_entities": bool_arg(args, "include_entities", True),
        },
        timeout=90,
    )
    for entry in scan.get("palette") or []:
        strip_tags(entry, keep)

    fmt = str(args.get("format") or "brief").lower()
    save_as = args.get("save_blueprint")
    out_parts = []
    if save_as:
        name = str(args.get("name") or Path(str(save_as)).stem)
        bp = blueprint_from_scan(scan, name=name)
        data_note = add_block_data(bp, a, b)
        path = Path(str(save_as))
        if not path.is_absolute():
            path = BLUEPRINT_DIR / (str(save_as) if str(save_as).endswith(".json") else f"{save_as}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(jdump(bp), encoding="utf-8")
        out_parts.append(
            f"saved blueprint: {path} ({len(bp['palette'])} palette chars, "
            f"{len(bp['layers'])} layers, size {bp['size']})"
        )
        if data_note:
            out_parts.append(data_note)
        out_parts.append(summarize_scan(scan, keep))
        return "\n".join(out_parts)

    if fmt == "json":
        if not keep:
            scan.pop("layout", None)
        out_parts.append(jdump(scan))
    elif fmt == "layers":
        out_parts.append(summarize_scan(scan, keep, max_entities=0))
        out_parts.append(render_layers(scan, max_chars=int_arg(args, "max_chars", 20000, 2000, 60000)))
    elif fmt == "map":
        out_parts.append(render_map(scan))
        out_parts.append(summarize_scan(scan, keep, max_entities=6))
    elif fmt in ("cross_section_x", "cross_section_z"):
        axis = "x" if fmt.endswith("_x") else "z"
        origin = scan["origin"]
        grid = {}
        for x, y, z, state in scan_cells(scan):
            if state is not None:
                grid[(x - origin[0], y - origin[1], z - origin[2])] = state
        slice_idx = args.get("slice_index")
        if slice_idx is not None:
            slice_idx = int_arg(args, "slice_index", 0)
        out_parts.append(summarize_scan(scan, keep, max_entities=0))
        out_parts.append(
            design.render_cross_section(
                grid,
                axis=axis,
                slice_index=slice_idx,
                origin=tuple(origin),
                max_chars=int_arg(args, "max_chars", 16000, 2000, 60000),
            )
        )
    else:  # brief
        out_parts.append(summarize_scan(scan, keep))
    return "\n".join(out_parts)


def t_inspect(args):
    pos = pos_arg(args, "pos")
    keep = bool_arg(args, "include_tags", False)
    block = mod_tool("inspect_block", {"pos": pos}, timeout=30)
    strip_tags(block, keep)
    fluid = block.get("fluid")
    if isinstance(fluid, dict):
        strip_tags(fluid, keep)
    lines = [
        f"{block.get('state')} at {block.get('pos')}",
        f"properties: {block.get('properties') or {}}",
        f"light: sky={block.get('sky_light')} block={block.get('block_light')}",
        f"fluid: {fluid if fluid else 'none'}",
    ]
    if keep:
        lines.append(f"tags: {', '.join(block.get('block_tags') or [])}")
    ents = block.get("entities") or []
    if ents:
        lines.append("entities: " + ", ".join(f"{e.get('type')}@{e.get('block_pos')}" for e in ents[:8]))
    return "\n".join(lines)


def t_blocks(args):
    action = str(args.get("action") or "search").lower()
    refresh = bool_arg(args, "refresh", False)
    keep = bool_arg(args, "include_tags", False)
    if action == "describe":
        block = str(args.get("block") or "").strip()
        if not block:
            raise ToolInput("'block' is required for action=describe, e.g. minecraft:oak_stairs.")
        value, cached = cached_call(f"describe:{block}", "describe_block_type", {"block": block}, refresh)
        if isinstance(value, dict):
            value.pop("block_tags" if not keep else "_", None)
        text = jdump(value)
        note = design.orientation_note(block if ":" in block else f"minecraft:{block}")
        if note:
            text += f"\norientation: {note}"
        return f"{'[cached] ' if cached else ''}{text}"
    if action == "tags":
        query = str(args.get("query") or "")
        value, cached = cached_call(f"tags:{query}", "list_block_tags", {"query": query}, refresh)
        tags = (value or {}).get("tags") or []
        lines = [f"[cached] {len(tags)} tags" if cached else f"{len(tags)} tags"]
        lines += [f"  {t.get('tag')} ({t.get('blocks')} blocks)" for t in tags[: int_arg(args, 'limit', 80, 1, 500)]]
        if len(tags) > int_arg(args, "limit", 80, 1, 500):
            lines.append("  ...")
        return "\n".join(lines)
    query = str(args.get("query") or "")
    tag = str(args.get("tag") or "")
    limit = int_arg(args, "limit", 60, 1, 500)
    search_args = {"limit": limit}
    if query:
        search_args["query"] = query
    if tag:
        if not tag.startswith("#"):
            tag = "#" + tag
        search_args["tag"] = tag
    value, cached = cached_call(
        f"search:{query}|{tag}|{limit}", "search_blocks", search_args, refresh,
    )
    if not isinstance(value, dict):
        return str(value)
    lines = [f"[cached] total={value.get('total')}" if cached else f"total={value.get('total')}"]
    lines += [f"  {b}" for b in (value.get("blocks") or [])]
    return "\n".join(lines)


def require_new_mod(feature: str) -> None:
    """Refuse features an older mod would silently ignore (dry_run would build for real)."""
    tools = http_rpc("tools/list", {}, timeout=15)
    names = {t.get("name") for t in (tools or {}).get("tools") or []}
    if "check_walkability" not in names:
        raise ToolInput(
            f"{feature} needs MCP Builder mod 0.4.0 or newer, and the running game has an older one. "
            "Nothing was sent. Close the game, replace the jar in the mods folder and start it again."
        )


NEW_MOD_ARGS = ("dry_run", "walk", "ignore_protected", "strict", "max_listed", "protect", "gap_fix", "stair_fix", "glazing_fix",
                "doorway_fix", "corner_fix", "allow_container_loss")


def _build_common_args(args):
    if args.get("dry_run") or args.get("walk"):
        require_new_mod("dry_run / walk")
    out = {}
    for key in ("origin", "rotation"):
        if key in args and args[key] not in (None, ""):
            out[key] = args[key]
    for key in ("replace_filter", "auto_connect", "auto_waterlog") + NEW_MOD_ARGS:
        if key in args and args[key] is not None:
            out[key] = args[key]
    if "origin" in out:
        out["origin"] = pos_arg(args, "origin")
    return out


def run_build_tool(mod_name: str, payload: dict, args) -> str:
    """Send a build tool call; a walk request on a real build is checked after it finishes."""
    real_walk = bool(args.get("walk")) and not args.get("dry_run")
    if real_walk:
        payload.pop("walk", None)
    res = mod_tool(mod_name, payload, timeout=130)
    if not args.get("dry_run"):
        mark_mutation()
    text = finish_build(res, int_arg(args, "wait_seconds", 45, 0, 75))
    if real_walk:
        if "still running" in text:
            return text + "\nwalk not checked yet: wait with job, then call walk. The build is not finished."
        text += "\n" + walk_after_build(args)
    return text


def t_fill(args):
    payload = {
        "from": pos_arg(args, "from"),
        "to": pos_arg(args, "to"),
        "state": str(args.get("state") or ""),
        "mode": str(args.get("mode") or "replace"),
    }
    if not payload["state"]:
        raise ToolInput("'state' is required, e.g. minecraft:stone_bricks.")
    payload.update(_build_common_args(args))
    return run_build_tool("fill", payload, args)


def repair_blocks(blocks: list, args) -> tuple[list, list[str]]:
    """Double door hinges and half block gaps among the blocks of one place call, so both also work with an
    older mod. auto_connect=false keeps every property as written; gap_fix=off keeps the gaps, stair_fix=off the
    stairs."""
    doors = args.get("auto_connect") is not False
    gaps = args.get("gap_fix") != "off"
    grid, index = {}, {}
    for i, entry in enumerate(blocks):
        try:
            if isinstance(entry, dict):
                pos, state = tuple(int(v) for v in entry["pos"]), str(entry["state"])
            else:
                pos, state = tuple(int(v) for v in entry[:3]), str(entry[3])
        except (KeyError, TypeError, ValueError, IndexError):
            return blocks, []  # the mod reports the malformed entry
        grid[pos], index[pos] = state, i
    fixed, notes = dict(grid), []
    if doors:
        fixed, notes = design.pair_doors(fixed)
    if doors and args.get("stair_fix") != "off":
        for cells, wanted, certain, why in design.stair_findings(fixed):
            for p in cells if certain else []:
                ident, props = design.parse_state(fixed[p])
                notes.append(f"stairs at {list(p)}: flipped facing {props.get('facing', 'north')} -> {wanted} ({why})")
                fixed[p] = design.format_state(ident, {**props, "facing": wanted})
    if gaps:
        fixed, gap_notes = design.close_gaps(fixed)
        notes += gap_notes
    out = list(blocks)
    for pos, state in fixed.items():
        if state != grid[pos]:
            entry = out[index[pos]]
            out[index[pos]] = {**entry, "state": state} if isinstance(entry, dict) else [*entry[:3], state]
    return out, notes


def t_place(args):
    blocks = args.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise ToolInput("'blocks' must be a non-empty list of {pos,state} or [x,y,z,state].")
    blocks, notes = repair_blocks(blocks, args)
    payload = {"blocks": blocks}
    payload.update(_build_common_args(args))
    text = run_build_tool("place_blocks", payload, args)
    if notes:
        text += f"\nrepaired before sending ({len(notes)}):\n" + "\n".join(
            f"  - {n}" for n in notes[:15])
    return text


def _forward_build_tool(mod_name: str, args: dict, required_keys: tuple[str, ...]) -> str:
    payload = {}
    for k, v in args.items():
        if k in ("wait_seconds", "origin", "rotation", "replace_filter", "auto_connect", "auto_waterlog") + NEW_MOD_ARGS:
            continue
        if v is not None:
            payload[k] = v
    for req in required_keys:
        if req not in payload or payload[req] in ("", None):
            raise ToolInput(f"'{req}' is required.")
    payload.update(_build_common_args(args))
    return run_build_tool(mod_name, payload, args)


def t_stairs(args):
    return _forward_build_tool("build_stairs", args, ("start", "direction", "steps", "block"))


def t_roof(args):
    return _forward_build_tool("build_roof", args, ("from", "to", "style", "stair_block"))


def t_fence(args):
    if args.get("center") is not None or args.get("radius") is not None:
        if args.get("center") is None or args.get("radius") is None:
            raise ToolInput("A circle needs both 'center' and 'radius'.")
        tools = http_rpc("tools/list", {}, timeout=15)
        fence = next((t for t in (tools or {}).get("tools") or [] if t.get("name") == "build_fence"), None)
        if "radius" not in ((fence or {}).get("inputSchema") or {}).get("properties", {}):
            raise ToolInput(
                "Circles need MCP Builder mod 0.6.0 or newer, and the running game has an older one. Nothing was sent."
            )
    elif not args.get("points") and not (args.get("from") and args.get("to")):
        raise ToolInput("Provide 'from' + 'to', 'points', or 'center' + 'radius'.")
    return _forward_build_tool("build_fence", args, ("block",))


def t_walk(args):
    require_new_mod("walk")
    if not args.get("start") or not args.get("targets"):
        raise ToolInput("'start' [x,y,z] and 'targets' [[x,y,z] or {name,pos}, ...] are required.")
    settle()
    payload = {k: v for k, v in args.items() if v is not None}
    return format_walk(mod_tool("check_walkability", payload, timeout=130))


def t_protect(args):
    require_new_mod("protect")
    payload = {k: v for k, v in args.items() if v is not None}
    res = mod_tool("protect_area", payload, timeout=30)
    lines = [f"protected passages in {res.get('world')}:"]
    for key in ("added", "removed"):
        if key in res:
            lines.insert(0, f"{key}: {res[key]}")
    for zone in res.get("zones") or []:
        where = f"{zone.get('from')} .. {zone.get('to')}" if "from" in zone else f"around {zone.get('first_cell')}"
        lines.append(f"  {zone.get('name')} ({zone.get('cells')} cells) {where}")
    if not res.get("zones"):
        lines.append("  (none)")
    return "\n".join(lines)


def t_detail(args):
    require_new_mod("detail")
    for key in ("kind", "from", "to", "block"):
        if not args.get(key):
            raise ToolInput(f"'{key}' is required.")
    payload = {k: args[k] for k in ("kind", "from", "to", "facing", "block", "overwrite") if args.get(k) is not None}
    payload.update(_build_common_args(args))
    return run_build_tool("build_detail", payload, args)


def t_window(args):
    tools = http_rpc("tools/list", {}, timeout=15)
    names = {t.get("name") for t in (tools or {}).get("tools") or []}
    if "build_window" not in names:
        raise ToolInput(
            "window needs MCP Builder mod 0.5.3 or newer, and the running game has an older one. "
            "Nothing was sent. Close the game, replace the jar in the mods folder and start it again."
        )
    for key in ("from", "to", "facing"):
        if not args.get(key):
            raise ToolInput(f"'{key}' is required.")
    payload = {
        k: args[k]
        for k in ("from", "to", "facing", "style", "depth_mode", "glass", "frame_block", "sill_block", "shutters_block")
        if args.get(k) is not None
    }
    payload.update(_build_common_args(args))
    return run_build_tool("build_window", payload, args)


def t_support(args):
    require_new_mod("support")
    settle()
    res = mod_tool("check_support", {"from": pos_arg(args, "from"), "to": pos_arg(args, "to")}, timeout=90)
    text = format_issues(res.get("support_issues") or [])
    if res.get("unloaded_skipped"):
        text += f"\n  {res['unloaded_skipped']} unloaded positions were not checked"
    return text


def require_clean_screenshots() -> None:
    """Older mods capture the finished frame, which can hold other players' chat messages."""
    tools = http_rpc("tools/list", {}, timeout=15)
    for tool in (tools or {}).get("tools") or []:
        if tool.get("name") == "take_screenshot" and "include_gui" in ((tool.get("inputSchema") or {}).get("properties") or {}):
            return
    raise ToolInput(
        "No picture was taken: the running mod would capture the interface, including the chat. Install MCP Builder "
        "0.5.0 or newer. Only if the user explicitly accepts chat being in the picture, pass include_gui=true."
    )


def t_screenshot(args):
    payload = {}
    if bool_arg(args, "include_gui", False):
        payload["include_gui"] = True
    else:
        require_clean_screenshots()
    if args.get("max_width") is not None:
        payload["max_width"] = int_arg(args, "max_width", 1024, 128, 3840)
    if args.get("hide_gui") is not None:
        payload["hide_gui"] = bool_arg(args, "hide_gui", False)
    if args.get("save") is not None:
        payload["save"] = bool_arg(args, "save", False)
    if args.get("save_path"):
        payload["save_path"] = str(args["save_path"])
    if args.get("include_image") is not None:
        payload["include_image"] = bool_arg(args, "include_image", True)
    if args.get("camera"):
        # An older mod would ignore the camera and return the player's own view as if it were it.
        require_new_mod("camera")
        payload["camera"] = args["camera"]

    res = mod_tool_raw("take_screenshot", payload, timeout=30)
    content = list(res.get("content") or [])
    bridge_copy = None
    for item in content:
        if item.get("type") == "image" and item.get("data"):
            try:
                out_path = STATE_DIR / "last_screenshot.png"
                out_path.write_bytes(base64.b64decode(item["data"]))
                bridge_copy = str(out_path)
            except (OSError, ValueError):
                bridge_copy = None
            break

    if bridge_copy:
        for idx, item in enumerate(content):
            if item.get("type") == "text":
                try:
                    meta = json.loads(item.get("text") or "{}")
                    meta["bridge_copy"] = bridge_copy
                    content[idx] = {"type": "text", "text": json.dumps(meta, ensure_ascii=False)}
                except (json.JSONDecodeError, TypeError):
                    content[idx] = {"type": "text", "text": f"{item.get('text', '')}\nbridge_copy: {bridge_copy}"}
                break

    return {"content": content, "isError": False}


def t_display(args):
    if not _mod_has("build_display"):
        raise ToolInput("display needs MCP Builder mod 0.10.0 or newer, and the running game has an older one. Nothing was sent.")
    payload = {k: v for k, v in args.items() if k != "wait_seconds" and v is not None}
    res = mod_tool("build_display", payload, timeout=130)
    mark_mutation()
    lines = [summarize_job(res)]
    for item in res.get("displays") or []:
        size = ""
        if item.get("width") is not None:
            size = f", {item['width']} x {item['height']} blocks"
        lines.append(f"  {item.get('kind')} at {item.get('pos')}{size}  uuid {item.get('uuid')}")
    missing = res.get("not_seen") or []
    if missing:
        lines.append(f"  NOT FINISHED: {len(missing)} display(s) did not appear in the world:")
        lines += [f"    {line}" for line in missing[:12]]
    return "\n".join(lines)


def t_move(args):
    if not _mod_has("move_region"):
        raise ToolInput("move needs MCP Builder mod 0.10.0 or newer, and the running game has an older one. Nothing was sent.")
    payload = {"from": pos_arg(args, "from"), "to": pos_arg(args, "to")}
    if (args.get("dest") is None) == (args.get("offset") is None):
        raise ToolInput("Give either 'dest' (new lowest north-west corner) or 'offset' ([dx, dy, dz]).")
    for key in ("dest", "offset", "step"):
        if args.get(key) is not None:
            payload[key] = pos_arg(args, key)
    for key in ("mode", "dry_run", "entities", "allow_container_loss", "mirror", "rotate", "repeat"):
        if args.get(key) is not None:
            payload[key] = args[key]
    res = mod_tool("move_region", payload, timeout=170)
    if not payload.get("dry_run"):
        mark_mutation()
    if res.get("dry_run"):
        lines = ["DRY RUN - nothing was changed"]
    else:
        lines = [summarize_job(finished_job(res, int_arg(args, "wait_seconds", 60, 0, 75)))]
    for key in ("blocks_to_change", "block_data", "entities", "destination_blocks_replaced"):
        if res.get(key) is not None:
            lines.append(f"  {key}: {res[key]}")
    lines += [f"  note: {note}" for note in res.get("notes") or []]
    return "\n".join(lines)


def finished_job(res, wait_seconds: int):
    """The final status of a job that may still have been running when the mod answered."""
    if isinstance(res, dict) and res.get("state") == "running":
        return job_outcome(wait_job(wait_seconds, job_id=res.get("job_id")), res.get("job_id"))
    return res


def t_views(args):
    return views.take(sys.modules[__name__], args)


def t_build(args):
    wait_seconds = int_arg(args, "wait_seconds", 45, 0, 75)
    resume = bool_arg(args, "resume", False)
    if resume:
        path = STATE_DIR / "last_build.json"
        if not path.is_file():
            raise ToolInput("No resumable build found.")
        state = json.loads(path.read_text(encoding="utf-8"))
        st = wait_job(min(wait_seconds, 30))
        if st.get("current") is not None or st.get("queued_jobs"):
            return waiting_hint(st, "the previous tile is still being sent; call job to wait for it, then build(resume=true).")
        bp = state["blueprint"]
        # State files from before 1.8.0 have no chunk size; they were cut with the default one.
        chunk = int(state.get("chunk") or min(int(load_mod_config().get("maxBlocksPerCall") or 100000), 6000))
        start = int(state.get("tile", 0))
        total = len(tile_blueprint(bp, chunk))
        if start >= total:
            raise ToolInput(f"The saved build says tile {start + 1}, but the blueprint has {total}. Nothing was sent. "
                            f"Verify the build and delete {path} if it is finished.")
        text, done = build_tiles(bp, state["origin"], state.get("rotation", "none"), chunk, wait_seconds,
                                 extra_args=state.get("extra_args"), start=start, world=state.get("world"),
                                 player_stops=state.get("player_stops"))
        mark_mutation()
        return text

    bp = blueprint_from_args(args)
    origin = pos_arg(args, "origin", bp.get("origin"))
    if not origin:
        raise ToolInput("'origin' is required (world position of local [0,0,0]).")
    rotation = str(args.get("rotation") or "none")

    fixes: list[str] = []
    if bool_arg(args, "auto_fix", True):
        try:
            grid = design.blueprint_grid(bp["palette"], bp["layers"])
            fixed_grid, fixes = design.auto_fix(grid, gaps=args.get("gap_fix") != "off",
                                                stairs=args.get("stair_fix") != "off")
            if fixes:
                bp = design.grid_to_blueprint(fixed_grid, bp)
        except ValueError:
            fixes = []

    blocks, sx, sy, sz = blueprint_stats(bp)
    if blocks == 0:
        raise ToolInput("Blueprint contains no blocks (all spaces).")
    max_cells = int(load_mod_config().get("maxBlocksPerCall") or 100000)
    chunk_limit = int(args.get("chunk_blocks") or min(max_cells, 6000))
    fix_note = ""
    if fixes:
        fix_note = f"\nauto_fix applied ({len(fixes)}):\n" + "\n".join(f"  - {f}" for f in fixes[:15])
        if len(fixes) > 15:
            fix_note += f"\n  ... {len(fixes) - 15} more"

    common = {
        k: v for k, v in _build_common_args(args).items() if k not in ("origin", "rotation", "walk")
    }
    if args.get("dry_run"):
        # One call, so connections are planned across the whole blueprint.
        if blocks > max_cells:
            raise ToolInput(f"dry_run takes at most {max_cells} blocks at once; preview the build in parts.")
        payload = {"origin": origin, "palette": bp["palette"], "layers": bp["layers"], "rotation": rotation}
        payload.update(common)
        if args.get("walk"):
            payload["walk"] = args["walk"]
        text = format_dry_run(mod_tool("place_blueprint", payload, timeout=130))
        return f"blueprint {sx}x{sy}x{sz} ({blocks} blocks)\n{text}{fix_note}{blueprint_lint_text(bp, 8)}"
    if blocks <= max_cells and blocks <= chunk_limit:
        payload = {
            "origin": origin, "palette": bp["palette"], "layers": bp["layers"],
            "rotation": rotation,
        }
        payload.update(common)
        res = mod_tool("place_blueprint", payload, timeout=130)
        job = finished_job(res, wait_seconds)
        job = job if isinstance(job, dict) else {}
        text = build_text(job or res)
        mark_mutation()
        running = job.get("state") == "running"
        world, player_stops = job.get("world"), job.get("player_stops")
        if running and is_paused(job) and bp.get("block_entities"):
            _save_build_state(bp, origin, rotation, common, 0, chunk_limit, world, player_stops)
            text += ("\nblock data (sign text, chest contents) not written yet: the build is paused. "
                     "When the player has resumed it and it is done, build(resume=true) writes it.")
        elif not job_stopped(job.get("state")):
            data_text, data_missing = write_blueprint_data(bp, origin, rotation, world, args, player_stops)
            text += data_text
            if data_missing:
                _save_build_state(bp, origin, rotation, common, 0, chunk_limit, world)
        if args.get("walk"):
            text += ("\nwalk not checked yet: the build is still running." if running
                     else "\n" + walk_after_build({**args, "origin": origin}))
        return f"blueprint {sx}x{sy}x{sz} ({blocks} blocks)\n{text}{fix_note}{blueprint_lint_text(bp, 8)}"
    text, done = build_tiles(bp, origin, rotation, chunk_limit, wait_seconds, extra_args=common)
    mark_mutation()
    if args.get("walk"):
        text += "\n" + (walk_after_build({**args, "origin": origin}) if done else "walk not checked yet: finish the build, then call walk.")
    return (f"blueprint {sx}x{sy}x{sz} ({blocks} blocks, chunked at {chunk_limit})\n{text}"
            f"{fix_note}{blueprint_lint_text(bp, 8)}")


def unquote_palette(palette: dict) -> dict:
    """Some clients (Antigravity) send palette keys in an extra pair of quotes, '"."' for '.'."""
    out = {}
    for key, state in palette.items():
        if isinstance(key, str) and len(key) == 3 and key[0] == key[2] and key[0] in "\"'":
            key = key[1]
        if key in out and out[key] != state:
            raise ToolInput(f"Palette defines {key!r} twice with different blocks.")
        out[key] = state
    return out


def blueprint_from_args(args) -> dict:
    bp_path = args.get("blueprint_file")
    if bp_path:
        return load_blueprint(str(bp_path))
    palette = args.get("palette")
    layers = args.get("layers")
    if not isinstance(palette, dict) or not isinstance(layers, list):
        raise ToolInput("Provide 'blueprint_file' or both 'palette' (char->state) and 'layers'.")
    palette = unquote_palette(palette)
    for ch, st in palette.items():
        if not isinstance(ch, str) or len(ch) != 1:
            raise ToolInput(f"Palette keys must be single characters, got {ch!r}.")
        if not isinstance(st, str):
            raise ToolInput(f"Palette value for {ch!r} must be a block state string.")
    for y, layer in enumerate(layers):
        if not isinstance(layer, list) or not all(isinstance(r, str) for r in layer):
            raise ToolInput(f"layers[{y}] must be a list of row strings.")
        for z, row in enumerate(layer):
            for x, ch in enumerate(row):
                if ch != " " and ch not in palette:
                    raise ToolInput(f"Character {ch!r} at layer {y}, row {z}, column {x} is not in the palette.")
    return {"format": "mcpbuilder-blueprint/1", "name": "inline", "palette": palette, "layers": layers}


def blueprint_lint_text(bp: dict, limit: int) -> str:
    """Lint warnings for a blueprint in local coordinates, as an appendix to tool output."""
    try:
        grid = design.blueprint_grid(bp["palette"], bp["layers"])
        problems = design.lint(grid, assume_air=True, max_items=limit)
        later = aging.text(grid, planned=True)
    except Exception as exc:  # noqa: BLE001 - lint must never break a build
        return f"\n(lint skipped: {type(exc).__name__}: {exc})"
    lines = []
    if problems:
        lines += ["", "design warnings (local blueprint coords [x, y, z]; run preview for the full picture):"]
        lines += [f"  - {p}" for p in problems]
    if later:
        lines += ["", later]
    return "\n".join(lines)


def surface_biomes(a, b) -> set:
    """Biome ids on top of the box's columns, or nothing when the mod cannot tell."""
    try:
        scan = mod_tool("scan_region", {"from": a, "to": b, "include_tags": False, "include_entities": False,
                                        "surface_biomes": True}, timeout=90)
    except ModError:
        return set()
    return {row[3] for row in (scan or {}).get("surface_biomes") or []}


def _render_view_sections(grid: dict, view: str, slice_idx: int | None, origin=(0, 0, 0),
                          max_chars: int = 16000, palette: dict | None = None) -> list[str]:
    out = []
    if view in ("layers", "both"):
        out.append(design.render(grid, origin=origin, max_chars=max_chars, palette=palette))
    if view in ("cross_section_z", "both"):
        budget = max_chars // 2 if view == "both" else max_chars
        out.append(design.render_cross_section(grid, axis="z", slice_index=slice_idx, origin=origin, max_chars=budget))
    if view in ("cross_section_x", "both"):
        budget = max_chars // 2 if view == "both" else max_chars
        out.append(design.render_cross_section(grid, axis="x", slice_index=slice_idx, origin=origin, max_chars=budget))
    return out


def t_preview(args):
    bp = blueprint_from_args(args)
    grid = design.blueprint_grid(bp["palette"], bp["layers"])
    if not grid:
        raise ToolInput("Blueprint contains no blocks (all spaces).")
    blocks, sx, sy, sz = blueprint_stats(bp)
    lines = [f"blueprint {sx}x{sy}x{sz} ({blocks} cells), local coords; no game needed"]
    palette = bp["palette"]

    if bool_arg(args, "auto_fix", False):
        grid, fixes = design.auto_fix(grid)
        if fixes:
            lines.append(f"auto_fix applied ({len(fixes)}):")
            lines += [f"  - {f}" for f in fixes[:20]]
            if len(fixes) > 20:
                lines.append(f"  ... {len(fixes) - 20} more")
            try:
                palette = design.grid_to_blueprint(grid, bp)["palette"]
            except ValueError:
                pass
        else:
            lines.append("auto_fix: no changes needed")

    problems = design.lint(grid, assume_air=True, max_items=int_arg(args, "max_warnings", 30, 1, 100))
    if problems:
        lines.append(f"warnings ({len(problems)}):")
        lines += [f"  - {p}" for p in problems]
    else:
        lines.append("warnings: none found (stairs, slabs, fences, gates, doors, beds, supports, lighting checked)")
    later = aging.text(grid, planned=True)
    if later:
        lines.append(later)

    view = str(args.get("view") or "layers").strip().lower()
    if view not in ("layers", "cross_section_x", "cross_section_z", "both"):
        raise ToolInput(f"Unknown view '{view}'. Use layers, cross_section_x, cross_section_z, or both.")
    slice_idx = args.get("slice_index")
    if slice_idx is not None:
        slice_idx = int_arg(args, "slice_index", 0)
    max_chars = int_arg(args, "max_chars", 16000, 2000, 60000)

    if bool_arg(args, "render", True) or view != "layers":
        lines.extend(_render_view_sections(grid, view, slice_idx, max_chars=max_chars, palette=palette))
        if view == "layers" and any(k in w.lower() for w in problems for k in ("stair", "slab", "fence", "gate")):
            lines.append("tip: run preview with view='both' or view='cross_section_z' to inspect vertical stair/slab alignment.")
    return "\n".join(lines)


def suggest_hidden_lights(dark: list, limit: int = 12) -> list:
    """Few spots that together reach every dark cell: repeatedly the cell with the most dark cells close by.
    Distance ignores walls, so check again after placing."""
    remaining = {tuple(c) for c in dark}
    spots = []
    while remaining and len(spots) < limit:
        pool = sorted(remaining)
        step = max(1, len(pool) // 200)

        def near(c):
            return {o for o in remaining if abs(o[0] - c[0]) + abs(o[2] - c[2]) <= 9 and abs(o[1] - c[1]) <= 2}

        best = max(pool[::step], key=lambda c: len(near(c)))
        spots.append((list(best), len(near(best))))
        remaining -= near(best)
    return spots


def format_light(report: dict) -> str:
    floor = report.get("roofed_floor_cells", 0)
    dark = report.get("dark_roofed_count", 0)
    lamps = report.get("visible_lamps", 0)
    lines = [f"light (read from the game): {dark} of {floor} roofed floor cells have block light 0 (spawnable); "
             f"{report.get('dark_open_count', 0)} more are under open sky; {lamps} lanterns/torches in sight"]
    if dark:
        lines.append("  hide a light-15 source (flush in floor or ceiling, or under carpet) near these floor cells:")
        lines += [f"    {pos} (covers about {count} dark cells)" for pos, count in
                  suggest_hidden_lights(report.get("dark_roofed") or [])]
    allowed = design.lamp_budget(report.get("floor_cells", floor))
    if lamps > allowed:
        lines.append(f"  too many visible lamps: {lamps}, decoration budget about {allowed}. Remove the extras and "
                     "keep the base light hidden.")
    return "\n".join(lines)


def real_light(a, b) -> str | None:
    """The game's own light for a region, or None when the running mod cannot tell."""
    tools = http_rpc("tools/list", {}, timeout=15)
    if "check_light" not in {t.get("name") for t in (tools or {}).get("tools") or []}:
        return None
    return format_light(mod_tool("check_light", {"from": a, "to": b}, timeout=90))


def real_support(a, b) -> list | None:
    """The game's own support/glazing check for a region, or None when the running mod cannot tell."""
    tools = http_rpc("tools/list", {}, timeout=15)
    if "check_support" not in {t.get("name") for t in (tools or {}).get("tools") or []}:
        return None
    limit = int(load_mod_config().get("maxScanVolume") or 32768)
    issues = []
    seen = set()
    for n, (low, high) in enumerate(scan_slices(a, b, limit)):
        if n >= 8:
            break
        res = mod_tool("check_support", {"from": low, "to": high}, timeout=90)
        for issue in (res or {}).get("support_issues") or []:
            sig = (issue.get("kind"), tuple(issue.get("pos") or ()))
            if sig not in seen:
                seen.add(sig)
                issues.append(issue)
    return issues


def t_check(args):
    settle()
    a = pos_arg(args, "from")
    b = pos_arg(args, "to")
    limit = int(load_mod_config().get("maxScanVolume") or 32768)
    volume = 1
    for i in range(3):
        volume *= abs(b[i] - a[i]) + 1
    if volume > limit:
        raise ToolInput(f"Region is {volume} blocks; the mod limit is {limit}. Check smaller pieces.")
    scan = mod_tool("scan_region", {"from": a, "to": b, "include_tags": False, "include_entities": False},
                    timeout=90)
    origin = scan["origin"]
    grid = {}
    for x, y, z, state in scan_cells(scan):
        if state is not None:
            grid[(x - origin[0], y - origin[1], z - origin[2])] = state
    if len(grid) != volume:
        return f"INCOMPLETE: read {len(grid)}/{volume} cells. Load the entire region and retry."
    measured = real_light(a, b)
    support_issues = real_support(a, b)
    problems = design.lint(grid, origin=tuple(origin), max_items=int_arg(args, "max_warnings", 30, 1, 100),
                           lighting=measured is None)
    lines = [f"check region origin={origin} size={scan['size']} (world coords)"]
    if problems:
        lines.append(f"warnings ({len(problems)}):")
        lines += [f"  - {p}" for p in problems]
    elif not support_issues:
        lines.append("no problems found (stairs, slabs, fences, gates, doors, beds, windows, supports"
                     + (", lighting estimated)" if measured is None else ")"))
    if support_issues:
        lines.append(format_issues(support_issues))
    lines.insert(0, "FAIL: warnings" if problems or support_issues else
                 "INCOMPLETE: missing native checks" if measured is None or support_issues is None else
                 "PASS: structural checks (see separate lighting measurements)")
    if measured:
        lines.append(measured)
    water = any(state.startswith("minecraft:water") for state in grid.values())
    later = aging.text(grid, origin=tuple(origin), biomes=surface_biomes(a, b) if water else ())
    if later:
        lines.append(later)

    view = str(args.get("view") or "layers").strip().lower()
    if view not in ("layers", "cross_section_x", "cross_section_z", "both"):
        raise ToolInput(f"Unknown view '{view}'. Use layers, cross_section_x, cross_section_z, or both.")
    slice_idx = args.get("slice_index")
    if slice_idx is not None:
        slice_idx = int_arg(args, "slice_index", 0)
    max_chars = int_arg(args, "max_chars", 16000, 2000, 60000)

    if bool_arg(args, "render", False) or view != "layers":
        lines.extend(_render_view_sections(grid, view, slice_idx, origin=tuple(origin), max_chars=max_chars))
    return "\n".join(lines)


def scan_slices(a, b, limit: int):
    """Boxes of at most `limit` blocks that together cover a..b."""
    low = [min(a[i], b[i]) for i in range(3)]
    high = [max(a[i], b[i]) for i in range(3)]
    dx = min(high[0] - low[0] + 1, limit)
    dz = min(high[2] - low[2] + 1, max(1, limit // dx))
    dy = max(1, limit // (dx * dz))
    for y in range(low[1], high[1] + 1, dy):
        for z in range(low[2], high[2] + 1, dz):
            for x in range(low[0], high[0] + 1, dx):
                yield [x, y, z], [min(x + dx - 1, high[0]), min(y + dy - 1, high[1]), min(z + dz - 1, high[2])]


def t_verify(args):
    settle()
    bp = load_blueprint(str(args["blueprint_file"])) if args.get("blueprint_file") else None
    if bp is None:
        raise ToolInput("'blueprint_file' is required (use scan with save_blueprint first).")
    bp_origin = bp.get("origin")
    from_arg = pos_arg(args, "from", bp_origin)
    layers = bp["layers"]
    if not isinstance(layers, list) or not layers or not all(
        isinstance(layer, list) and layer and all(isinstance(row, str) and row for row in layer)
        for layer in layers
    ):
        raise ToolInput("Expected nonempty layers of string rows")
    size = list(blueprint_stats(bp)[1:])
    if bp.get("size", size) != size:
        raise ToolInput("Stored blueprint size disagrees with layers")
    rotation = args.get("rotation", "none")
    if rotation not in ROT["enum"]:
        raise ToolInput("Invalid rotation")
    palette = bp["palette"]
    if not isinstance(palette, dict):
        raise ToolInput("Expected a palette object")
    used = {ch for layer in layers for row in layer for ch in row if ch != " "}
    for ch in used:
        if not isinstance(palette.get(ch), str) or not palette[ch].strip():
            raise ToolInput(f"Undefined palette character {ch!r}")
    if rotation != "none":
        palette = mod_tool("rotate_palette", {"rotation": rotation, "palette": {k: palette[k] for k in used}})
    end = _rotate_offset(*(n - 1 for n in size), rotation)
    to_arg = pos_arg(args, "to", [from_arg[i] + end[i] for i in range(3)])
    if any(abs(to_arg[i] - from_arg[i]) > abs(end[i]) for i in range(3)):
        raise ToolInput("Scan exceeds the rotated blueprint bounds")
    limit = int(load_mod_config().get("maxScanVolume") or 32768)
    actual = {}
    worlds = set()
    for low, high in scan_slices(from_arg, to_arg, limit):
        scan = mod_tool("scan_region", {"from": low, "to": high, "include_tags": False, "include_entities": False},
                        timeout=90)
        worlds.add((scan.get("world_id"), scan.get("dimension")))
        for x, y, z, state in scan_cells(scan):
            actual[(x, y, z)] = state
    if len(worlds) != 1:
        raise ToolInput("World changed during verification")
    origin = from_arg
    empty_is_air = bool_arg(args, "strict_empty", False)
    mismatches = []
    missing = different = extra = unloaded = skipped = 0
    for y, layer in enumerate(bp["layers"]):
        for z, row in enumerate(layer):
            for x, ch in enumerate(row):
                if ch == " " and not empty_is_air:
                    skipped += 1
                    continue
                expected = "minecraft:air" if ch == " " else palette[ch]
                offset = _rotate_offset(x, y, z, rotation)
                pos = tuple(origin[i] + offset[i] for i in range(3))
                got = actual.get(pos)
                if got is None:
                    unloaded += 1
                    continue
                if is_air(expected):
                    if not is_air(got):
                        extra += 1
                        mismatches.append((pos, expected, got, "extra"))
                    continue
                if is_air(got):
                    missing += 1
                    mismatches.append((pos, expected, got, "missing"))
                elif not state_matches(expected, got):
                    different += 1
                    mismatches.append((pos, expected, got, "different"))
    checked = missing + different + extra
    lines = [
        f"verify {bp.get('name')} at {origin} size {size}",
        f"mismatches: {checked} (missing={missing} different={different} extra={extra}) "
        f"unloaded={unloaded} skipped={skipped}",
    ]
    for pos, exp, got, kind in mismatches[:25]:
        lines.append(f"  {kind:<9} {list(pos)} expected={exp} actual={got}")
    if len(mismatches) > 25:
        lines.append(f"  ... {len(mismatches) - 25} more")
    total = sum(len(row) for layer in layers for row in layer) - skipped
    lines.append(f"coverage={total-unloaded}/{total} specified cells, rotation={rotation}")
    if unloaded or not total:
        lines.append("INCOMPLETE: unreadable cells or no requested cells. No fixes sent.")
        return "\n".join(lines)
    if checked == 0:
        lines.append("PASS OK: region matches the blueprint (specified cells and properties only).")
    else:
        lines.append("FAIL: mismatched cells")
    if checked and bool_arg(args, "fix", False):
        cfg = load_mod_config()
        max_cells = int(cfg.get("maxBlocksPerCall") or 100000)
        chunk = int_arg(args, "chunk_blocks", min(max_cells, 4000), 1, max_cells)
        fixes = [
            {"pos": list(pos), "state": exp}
            for pos, exp, got, kind in mismatches
            if not is_air(exp) or kind == "extra"
        ]
        fixed = 0
        player_stops = None
        deadline = time.time() + int_arg(args, "wait_seconds", 30, 0, 75)
        for i in range(0, len(fixes), chunk):
            batch = fixes[i:i + chunk]
            payload = {"blocks": batch}
            if player_stops is not None:
                payload["expect_player_stops"] = player_stops
            try:
                res = mod_tool("place_blocks", payload, timeout=130)
            except ModError as exc:
                if STOPPED_BY_PLAYER not in str(exc):
                    raise
                res = {"state": "cancelled: stopped by the player"}
            res = res if isinstance(res, dict) else {}
            if res.get("state") == "running":
                job_id = res.get("job_id")
                res = job_outcome(wait_job(min(25, max(1, int(deadline - time.time()))), job_id=job_id), job_id)
            if player_stops is None:
                player_stops = res.get("player_stops")
            if job_stopped(res.get("state")):
                lines.append(f"fix: STOPPED after {fixed}/{len(fixes)} blocks: {res['state']}. Ask the user before you go on.")
                break
            fixed += len(batch)
            if res.get("state") == "running":
                lines.append(f"fix: {fixed}/{len(fixes)} blocks sent, " + waiting_hint(res, "build still running (job)."))
                break
            if time.time() >= deadline:
                lines.append(f"fix: {fixed}/{len(fixes)} blocks sent (time budget).")
                break
        else:
            lines.append(f"fix: sent {fixed} block changes; run verify again to confirm.")
    return "\n".join(lines)


def t_undo(args):
    if bool_arg(args, "list", False):
        res = mod_tool("undo", {"list": True}, timeout=30)
        hist = (res or {}).get("history") or []
        lines = [f"undo history: {len(hist)} entries, newest first"]
        for e in hist[:40]:
            extra = "".join(f" {k}={e[k]}" for k in ("entities", "when", "at") if e.get(k))
            lines.append(
                f"  undo_id={e.get('undo_id')} {e.get('label')} blocks={e.get('blocks')} "
                f"dimension={e.get('dimension')}{extra}"
            )
        return "\n".join(lines)
    payload = {"steps": int_arg(args, "steps", 1, 1, 50)}
    if args.get("id") is not None:
        if not _mod_has("move_region"):
            raise ToolInput("Undoing one entry by id needs MCP Builder mod 0.10.0 or newer. Nothing was undone.")
        payload = {"id": int_arg(args, "id", 0, 1)}
    for key in ("changed", "allow_container_loss"):
        if args.get(key) is not None:
            payload[key] = args[key]
    res = mod_tool("undo", payload, timeout=130)
    mark_mutation()
    undone = (res or {}).get("undone") or []
    problems = [undo_problem(u) for u in undone]
    lines = [f"undone: {problems.count('')} operation(s)"]
    if any(problems):
        lines.append(f"NOT completely undone: {len(undone) - problems.count('')} operation(s)")
    for u, problem in zip(undone, problems):
        lines.append("  " + (f"NOT COMPLETE, {problem}: " if problem else "") + summarize_job(u).replace("\n", "\n  "))
    hist = (res or {}).get("remaining_history") or []
    lines.append(f"remaining history: {len(hist)}")
    return "\n".join(lines)


DANGEROUS = {"stop", "ban", "ban-ip", "pardon", "pardon-ip", "kick", "op", "deop",
             "whitelist", "save-off", "save-all", "reload", "restart"}


def t_command(args):
    command = str(args.get("command") or "").strip()
    if not command:
        raise ToolInput("'command' is required, e.g. /time set day.")
    head = command.lstrip("/").split()[0].lower()
    if head in DANGEROUS and not bool_arg(args, "allow_dangerous", False):
        raise ToolInput(
            f"Refusing '{head}' (administrative/destructive). Pass allow_dangerous=true if you really mean it."
        )
    payload = {"command": command}
    if bool_arg(args, "allow_container_loss", False):
        payload["allow_container_loss"] = True
    res = mod_tool("run_command", payload, timeout=60)
    mark_mutation()
    lines = [f"command: {res.get('command')}"]
    feedback = res.get("chat_feedback") or []
    lines += [f"  {line}" for line in feedback[:20]] or ["  (no chat feedback)"]
    if res.get("undo_id") is not None:
        lines.append(f"  undo_id: {res['undo_id']} (undo removes the summoned entity)")
    if res.get("undo_note"):
        lines.append(f"  note: {res['undo_note']}")
    return "\n".join(lines)


def t_job(args):
    cancel = bool_arg(args, "cancel", False)
    st = wait_job(int_arg(args, "wait_seconds", 20, 0, 100), cancel=cancel)
    if cancel:
        return f"cancelled {st.get('cancelled_jobs', 0)} job(s)\n{st.get('note', '')}".strip()
    cur = st.get("current")
    if cur:
        return ("paused:\n" if is_paused(st) else "running:\n") + summarize_job(cur) + "\n(queued: %s)" % st.get("queued_jobs", 0)
    last = st.get("last_finished")
    if last:
        return "idle; last finished:\n" + summarize_job(last)
    return "idle; no build has run yet."


def t_announce(args):
    if not _mod_has("broadcast_status"):
        raise ToolInput("announce needs MCP Builder mod 0.14.0 or newer, and the running game has an older one. "
                        "Nothing was shown.")
    payload = {}
    for key in ("message", "stage", "speaker", "tone"):
        if args.get(key) not in (None, ""):
            payload[key] = str(args[key])
    if args.get("progress") is not None:
        payload["progress"] = int_arg(args, "progress", 0, 0, 100)
    for key in ("clear", "bossbar", "sound"):
        if args.get(key) is not None:
            payload[key] = bool_arg(args, key, False)
    if not (payload.keys() & {"message", "stage", "progress", "bossbar"} or payload.get("clear") or payload.get("sound")):
        raise ToolInput("Give message, progress, stage, bossbar, sound or clear.")
    res = mod_tool("broadcast_status", payload, timeout=30)
    if not isinstance(res, dict):
        return str(res)
    text = "announced; seen by " + str(res.pop("seen_by", "?"))
    return "\n".join([text] + [f"  {key}: {value}" for key, value in res.items()])


# --------------------------------------------------------------------------- #
# tool schemas
# --------------------------------------------------------------------------- #
def _schema(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


XYZ = {"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 3,
       "description": "[x, y, z]"}
XZ = {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2,
      "description": "[x, z]"}
ROT = {"type": "string", "enum": ["none", "clockwise_90", "clockwise_180", "counterclockwise_90"],
       "description": "Rotation of the local frame (also rotates block states)."}

TOOLS = [
    {
        "name": "status",
        "description": "Connection + player + world status: endpoint, mod limits, player position/facing, suggested build origin and rotation, whether /setblock and /fill are allowed. Call this first; it also explains how to fix an offline game.",
        "inputSchema": _schema({}),
        "handler": t_status,
    },
    {
        "name": "scene",
        "description": "One-call briefing: player info plus a compact top-down terrain map (one character per column, legend) around the player and what they are looking at. Best first look before designing a build.",
        "inputSchema": _schema({
            "radius": {"type": "integer", "minimum": 2, "maximum": 64, "default": 16,
                       "description": "Half-size of the square area around the player."},
            "include_look": {"type": "boolean", "default": True},
        }),
        "handler": t_scene,
    },
    {
        "name": "scan",
        "description": "Read a box of blocks. format=brief (default) gives block counts + entities, format=layers gives an exact per-y character grid with legend, format=map gives a top-down surface map, format=cross_section_x|cross_section_z renders vertical elevation slices, format=json is raw. save_blueprint writes the region to a reusable blueprint file, including sign text, banner patterns, heads and (where the server allows NBT reads) chest contents.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "format": {"type": "string", "enum": ["brief", "layers", "map", "cross_section_x", "cross_section_z", "json"], "default": "brief"},
            "slice_index": {"type": "integer", "description": "Optional world or local slice coordinate for cross_section_*."},
            "include_tags": {"type": "boolean", "default": False},
            "include_entities": {"type": "boolean", "default": True},
            "save_blueprint": {"type": "string", "description": "File name/path to save as a blueprint (e.g. 'castle')."},
            "name": {"type": "string", "description": "Blueprint name when saving."},
            "max_chars": {"type": "integer", "default": 20000},
        }, ["from", "to"]),
        "handler": t_scan,
    },
    {
        "name": "inspect",
        "description": "Full details for one block position: exact state + properties, fluid, light levels, entities inside, optional tags.",
        "inputSchema": _schema({
            "pos": XYZ,
            "include_tags": {"type": "boolean", "default": False},
        }, ["pos"]),
        "handler": t_inspect,
    },
    {
        "name": "blocks",
        "description": "Block knowledge with disk cache (works while the game is closed if the block was seen before): action=search finds ids by substring/tag, action=describe lists every state property and valid value plus what facing/half/axis mean for that block (stairs, doors, trapdoors, beds, wall torches, chests ...), action=tags lists block tags.",
        "inputSchema": _schema({
            "action": {"type": "string", "enum": ["search", "describe", "tags"], "default": "search"},
            "query": {"type": "string", "description": "Substring for search/tags, e.g. 'deepslate' or 'stairs'."},
            "tag": {"type": "string", "description": "Block tag for search, e.g. '#minecraft:logs'."},
            "block": {"type": "string", "description": "Block id for describe, e.g. minecraft:oak_stairs."},
            "limit": {"type": "integer", "default": 60},
            "include_tags": {"type": "boolean", "default": False},
            "refresh": {"type": "boolean", "default": False, "description": "Bypass the cache."},
        }),
        "handler": t_blocks,
    },
    {
        "name": "fill",
        "description": "Fill a box (inclusive corners) with one block state. mode=replace|hollow|outline|keep. Optional local origin/rotation frame, replace_filter (e.g. [\"#minecraft:replaceable\"] to never destroy builds), auto_connect, auto_waterlog. Returns build progress; if it says running, call job.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "state": {"type": "string", "description": "Block state, e.g. minecraft:stone_bricks."},
            "mode": {"type": "string", "enum": ["replace", "hollow", "outline", "keep"], "default": "replace"},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["from", "to", "state"]),
        "handler": t_fill,
    },
    {
        "name": "place",
        "description": "Place individual blocks (surgical edits, repairs). blocks is a list of {\"pos\":[x,y,z],\"state\":\"minecraft:lantern[hanging=true]\"} or [x,y,z,\"state\"]; positions are local when origin is given.",
        "inputSchema": _schema({
            "blocks": {"type": "array", "items": {}, "description": "Block list."},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["blocks"]),
        "handler": t_place,
    },
    {
        "name": "stairs",
        "description": "Build a complete staircase from intent (auto-handles stair facing, optional inverted-stair/solid underside support, side railings, top landing, and headroom clearance).",
        "inputSchema": _schema({
            "start": XYZ,
            "direction": {"type": "string", "enum": ["north", "south", "east", "west"],
                          "description": "Direction you walk UP the staircase."},
            "steps": {"type": "integer", "minimum": 1, "maximum": 64, "description": "Number of steps."},
            "width": {"type": "integer", "minimum": 1, "maximum": 32, "default": 1,
                      "description": "Grows to the RIGHT of the climbing direction (north->east, east->south, "
                                     "south->west, west->north); start is the left-hand column."},
            "block": {"type": "string", "description": "Stair block id, e.g. minecraft:oak_stairs."},
            "support": {"type": "string", "enum": ["none", "solid", "inverted_stairs"], "default": "inverted_stairs"},
            "support_block": {"type": "string", "description": "Optional block for solid support/landing/curbs (auto-inferred if omitted)."},
            "railing_block": {"type": "string", "description": "Optional fence/wall/pane railing block along the sides."},
            "railing_sides": {"type": "string", "enum": ["both", "left", "right"], "default": "both"},
            "landing": {"type": "integer", "minimum": 0, "maximum": 8, "default": 0},
            "clear_headroom": {"type": "integer", "minimum": 0, "maximum": 6, "default": 3},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["start", "direction", "steps", "block"]),
        "handler": t_stairs,
    },
    {
        "name": "roof",
        "description": "Build a gable, hip, pyramid, or shed roof over a [from..to] wall footprint with overhang, pitch (normal/shallow/steep), ridge slab, optional gable infill, and eave trim.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "style": {"type": "string", "enum": ["gable", "hip", "pyramid", "shed"]},
            "stair_block": {"type": "string", "description": "Stair block id, e.g. minecraft:dark_oak_stairs."},
            "overhang": {"type": "integer", "minimum": 0, "maximum": 3, "default": 1},
            "ridge_axis": {"type": "string", "enum": ["auto", "x", "z"], "default": "auto"},
            "slope_direction": {"type": "string", "enum": ["north", "south", "east", "west"], "default": "south"},
            "pitch": {"type": "string", "enum": ["normal", "shallow", "steep"], "default": "normal"},
            "ridge_block": {"type": "string", "description": "Optional ridge cap block/slab (auto-inferred slab if omitted)."},
            "gable_block": {"type": "string", "description": "Optional wall material to fill gable/shed end triangles."},
            "eave_trim": {"type": "boolean", "default": True},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["from", "to", "style", "stair_block"]),
        "handler": t_roof,
    },
    {
        "name": "fence",
        "description": "Build a connected fence, wall, pane or iron-bar line, perimeter, polyline, circle or arc with optional corner/interval posts, post caps, terrain following, and automatically oriented fence gates. For round shapes always pass center + radius: never compute a circle by hand.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "points": {"type": "array", "items": XYZ, "description": "Polyline vertices [[x,y,z],...] (alternative to from/to)."},
            "closed": {"type": "boolean", "default": False},
            "center": {**XYZ, "description": "Centre of a circle (with radius), instead of from/to/points."},
            "radius": {"type": "integer", "minimum": 2, "maximum": 128, "description": "Circle radius in blocks."},
            "start_angle": {"type": "number", "description": "Arc start as a compass bearing: 0 north, 90 east. Needs end_angle."},
            "end_angle": {"type": "number", "description": "Arc end, clockwise from start_angle."},
            "block": {"type": "string", "description": "Fence, wall, pane or bars id, e.g. minecraft:oak_fence."},
            "height": {"type": "integer", "minimum": 1, "maximum": 16, "default": 1},
            "post_block": {"type": "string", "description": "Optional post block at corners/intervals."},
            "post_height": {"type": "integer", "minimum": 1, "maximum": 16},
            "post_interval": {"type": "integer", "minimum": 0, "maximum": 64, "default": 0},
            "post_cap": {"type": "string", "description": "Optional cap block (e.g. lantern or slab) on top of posts."},
            "gates": {"type": "array", "items": {}, "description": "Gate placements: [x,z], [x,y,z], or {pos,block?,width?,open?}; on a circle also {angle,...}."},
            "gate_block": {"type": "string", "description": "Optional default fence gate id (auto-inferred if omitted)."},
            "follow_terrain": {"type": "boolean", "default": False},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["block"]),
        "handler": t_fence,
    },
    {
        "name": "build",
        "description": "Build a structure from a character blueprint or a blueprint file saved by scan. Each layer is a top-down compass map: layers[0] = lowest y, row 0 = north edge (rows go south, +z), char 0 = west edge (chars go east, +x); facing=north points up the map. ' ' = leave unchanged. Pass the rotation from status to face the player. auto_fix (default true) automatically repairs common backwards stairs, misaligned fence gates, inverted wall torches, mismatched lanterns, and bottom-slab supports before building. Automatically chunks big structures; resume=true continues.",
        "inputSchema": _schema({
            "palette": {"type": "object", "description": "char -> block state, e.g. {\"#\":\"minecraft:stone_bricks\"}."},
            "layers": {"type": "array", "items": {"type": "array", "items": {"type": "string"}},
                       "description": "Layers bottom to top; each layer is a list of row strings."},
            "blueprint_file": {"type": "string", "description": "Load a .json blueprint saved by scan."},
            "origin": XYZ, "rotation": ROT,
            "auto_fix": {"type": "boolean", "default": True, "description": "Automatically repair safe orientation/slab mistakes before sending."},
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
            "chunk_blocks": {"type": "integer", "description": "Max blocks per chunk when chunking (default min(limit,6000))."},
            "resume": {"type": "boolean", "default": False, "description": "Continue the last chunked build."},
        }),
        "handler": t_build,
    },
    {
        "name": "preview",
        "description": "Dry run for a blueprint (same palette/layers/blueprint_file as build), works without the game. Checks backwards stairs, stair headroom, misaligned fence gates, floor blocks floating on bottom slabs, doors, beds, wall torches/ladders, lanterns, and interior lighting. Supports top-down layer maps and vertical cross-sections (view='both', 'cross_section_x', 'cross_section_z') plus auto_fix=true.",
        "inputSchema": _schema({
            "palette": {"type": "object", "description": "char -> block state."},
            "layers": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
            "blueprint_file": {"type": "string"},
            "render": {"type": "boolean", "default": True, "description": "Include the visual map(s)."},
            "view": {"type": "string", "enum": ["layers", "cross_section_x", "cross_section_z", "both"], "default": "layers"},
            "slice_index": {"type": "integer", "description": "Optional slice coordinate for cross-section views."},
            "auto_fix": {"type": "boolean", "default": False, "description": "Preview with automatic repairs applied."},
            "max_chars": {"type": "integer", "default": 16000},
            "max_warnings": {"type": "integer", "default": 30},
        }),
        "handler": t_preview,
    },
    {
        "name": "check",
        "description": "Lint a built region in the world (world coords): checks stairs, slabs, fence gates, floating fences/walls, doors, beds, wall/floor supports, and dark interior floors. Supports render=true and view='layers'|'cross_section_x'|'cross_section_z'|'both'.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "render": {"type": "boolean", "default": False},
            "view": {"type": "string", "enum": ["layers", "cross_section_x", "cross_section_z", "both"], "default": "layers"},
            "slice_index": {"type": "integer", "description": "Optional slice coordinate for cross-section views."},
            "max_chars": {"type": "integer", "default": 16000},
            "max_warnings": {"type": "integer", "default": 30},
        }, ["from", "to"]),
        "handler": t_check,
    },
    {
        "name": "screenshot",
        "description": "Capture the player's view as a PNG, or with camera={pos:[x,y,z], look_at:[x,y,z]} look from any point (the player does not move): use it to compare a build with a reference photo from the same angle. Shows only the world, never chat or menus (mod 0.5.0+).",
        "inputSchema": _schema({
            "include_gui": {"type": "boolean", "default": False, "description": "Include the interface and therefore the chat. Only when the user asks."},
            "camera": {"type": "object", "description": "{pos:[x,y,z], look_at:[x,y,z] or yaw+pitch, wait_ticks?}. mod 0.4.0+"},
            "max_width": {"type": "integer", "minimum": 128, "maximum": 3840, "default": 1024},
            "hide_gui": {"type": "boolean", "default": False, "description": "Temporarily hide the HUD while capturing."},
            "save": {"type": "boolean", "default": False, "description": "Also save into Minecraft's screenshots folder."},
            "save_path": {"type": "string", "description": "Optional custom PNG output path."},
            "include_image": {"type": "boolean", "default": True},
        }),
        "handler": t_screenshot,
    },
    {
        "name": "verify",
        "description": "Compare a blueprint at from=build origin with the same rotation. Omit to for full coverage. INCOMPLETE blocks fixes. fix=true sends corrections. Uses state-subset matching, so blocks whose connections the server computed (fences, stairs, walls) still pass.",
        "inputSchema": _schema({
            "blueprint_file": {"type": "string"},
            "from": XYZ, "to": XYZ, "rotation": ROT,
            "fix": {"type": "boolean", "default": False},
            "strict_empty": {"type": "boolean", "default": False,
                             "description": "Treat blank cells as air, so blocks added there are reported too."},
            "wait_seconds": {"type": "integer", "default": 30, "maximum": 75},
            "chunk_blocks": {"type": "integer", "default": 4000},
        }, ["blueprint_file"]),
        "handler": t_verify,
    },
    {
        "name": "undo",
        "description": "Undo the most recent build operations and summons. The history survives a restart of the game. If somebody changed the built blocks since, nothing is undone and the blocks are listed: ask the user, then pass changed=keep or changed=overwrite. list=true shows the undo history.",
        "inputSchema": _schema({
            "steps": {"type": "integer", "default": 1, "maximum": 50},
            "list": {"type": "boolean", "default": False},
            "changed": {"type": "string", "enum": ["refuse", "keep", "overwrite"], "default": "refuse",
                        "description": "Blocks that are no longer what the build placed: keep them and undo the rest, or overwrite them."},
            "allow_container_loss": {"type": "boolean", "default": False,
                                     "description": "Undo even if it removes a container that has items in it now."},
            "id": {"type": "integer", "description": "Undo this one entry from the list instead of the newest ones. Refused while a newer entry touches the same blocks."},
        }),
        "handler": t_undo,
    },
    {
        "name": "command",
        "description": "Send a Minecraft command as the player (e.g. /time set day, /summon armor_stand, /tp) and return the chat feedback. Administrative/destructive commands are refused unless allow_dangerous=true. Prefer the build tools for blocks.",
        "inputSchema": _schema({
            "command": {"type": "string"},
            "allow_dangerous": {"type": "boolean", "default": False},
            "allow_container_loss": {"type": "boolean", "default": False,
                                     "description": "Send a setblock/fill even though it replaces containers with items. Only if the user says the items may go."},
        }, ["command"]),
        "handler": t_command,
    },
    {
        "name": "job",
        "description": "Progress of the running build (or the last finished one): commands sent/succeeded/failed, server errors. wait_seconds waits for completion; cancel=true cancels running and queued builds.",
        "inputSchema": _schema({
            "wait_seconds": {"type": "integer", "default": 20, "maximum": 100},
            "cancel": {"type": "boolean", "default": False},
        }),
        "handler": t_job,
    },
]

WALK_PROPS = {
    "start": XYZ,
    "targets": {"type": "array", "items": {}, "description": "Feet positions that must be reachable: [x,y,z] or {name,pos}."},
    "allow_jump": {"type": "boolean", "default": False, "description": "Normal passages should work without jumping."},
    "both_ways": {"type": "boolean", "default": True},
    "max_fall": {"type": "number", "default": 1, "description": "Largest drop a route may use."},
    "margin": {"type": "integer", "default": 6, "description": "Blocks searched around start and targets."},
}

TOOLS += [
    {
        "name": "walk",
        "description": "Can a player really get there? A virtual player (real collision shapes, doors and gates opened by hand) walks from start to every target and back. Reports the blocking blocks with positions and reasons. Run it after every build that has rooms or stairs.",
        "inputSchema": _schema({**WALK_PROPS, "from": XYZ, "to": XYZ, "origin": XYZ, "rotation": ROT}, ["start", "targets"]),
        "handler": t_walk,
    },
    {
        "name": "protect",
        "description": "Keep passage space free (doorway, corridor): later builds that would put a solid block there are refused. action=add (name, from, to), remove (name), list, clear. stairs protects its own headroom automatically.",
        "inputSchema": _schema({
            "action": {"type": "string", "enum": ["add", "remove", "list", "clear"], "default": "list"},
            "name": {"type": "string"}, "from": XYZ, "to": XYZ, "origin": XYZ, "rotation": ROT,
        }),
        "handler": t_protect,
    },
]

TOOLS += [
    {
        "name": "detail",
        "description": "Trapdoor decorations by purpose; facing/half/open are computed. window_shutters (from/to = the window opening, facing = outward), window_sill, cornice, apron (from/to = a run flat in the wall, facing = outward), planter_edge (from/to = the soil bed), tabletop (from/to = table cells).",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": ["window_shutters", "planter_edge", "tabletop", "cornice", "apron", "window_sill"]},
            "from": XYZ, "to": XYZ,
            "facing": {"type": "string", "enum": ["north", "south", "east", "west"], "description": "Direction the outside of the wall faces."},
            "block": {"type": "string", "description": "Trapdoor id, e.g. minecraft:spruce_trapdoor."},
            "overwrite": {"type": "boolean", "default": False},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["kind", "from", "to", "block"]),
        "handler": t_detail,
    },
    {
        "name": "window",
        "description": "Build a window (flat, arched, pointed_arch, round, or transom) without see-through slits. In recessed mode (default) the arch trim sits in the wall and a full sealed glass layer sits 1 block inward; in protruding mode full glazing stays in the wall plane and the arch trim sits 1 block outward.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "facing": {"type": "string", "enum": ["north", "south", "east", "west"], "description": "Direction the outside of the wall faces."},
            "style": {"type": "string", "enum": ["flat", "arched", "pointed_arch", "round", "transom"], "default": "arched"},
            "depth_mode": {"type": "string", "enum": ["recessed", "protruding"], "default": "recessed"},
            "glass": {"type": "string", "default": "minecraft:glass_pane", "description": "Glass pane or full glass block id."},
            "frame_block": {"type": "string", "default": "minecraft:stone_brick_stairs", "description": "Stair (or matching full block) for arch trim."},
            "sill_block": {"type": "string", "description": "Optional sill block (stair, slab, or trapdoor) placed 1 block below and outward."},
            "shutters_block": {"type": "string", "description": "Optional trapdoor id for shutters flanking the opening."},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "auto_waterlog": {"type": "boolean", "default": True},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["from", "to", "facing"]),
        "handler": t_window,
    },
    {
        "name": "support",
        "description": "Check a built box with the game's own rules and block shapes: blocks that cannot stay (breaks), see-through window/arch/wall holes, thin blocks over or beside doors (doorway), fences/walls/panes that only touch at a corner (disconnected), mixed glass/pane windows, swapped double doors, backwards stairs, fences/walls/torches hovering over bottom slabs, and loose floating groups.",
        "inputSchema": _schema({"from": XYZ, "to": XYZ}, ["from", "to"]),
        "handler": t_support,
    },
]

BUILD_CHECK_PROPS = {
    "dry_run": {"type": "boolean", "default": False, "description": "Change nothing; return the final block states and checks."},
    "walk": {"type": "object", "description": "{start:[x,y,z], targets:[...], allow_jump?}: checked on the plan (dry_run) or on the finished build. Coordinates use the same origin/rotation as the build."},
    "ignore_protected": {"type": "boolean", "default": False},
    "strict": {"type": "boolean", "default": True, "description": "Send connected shapes with the strict command mode."},
    "stair_fix": {"type": "string", "enum": ["auto", "off"], "default": "auto",
                  "description": "Turn stairs that can only be backwards (a flight or deep step facing downhill, a chair "
                                 "with its back to a post table). off keeps them; auto_connect=false also turns it off."},
    "gap_fix": {"type": "string", "enum": ["planned", "all", "off"], "default": "planned",
                "description": "Close half block slits by making slabs double: planned = this build, all = also slabs already in the world, off = slits are intended."},
    "glazing_fix": {"type": "string", "enum": ["auto", "off"], "default": "auto",
                    "description": "Seal arched-window holes by placing a backing glass layer when the interior side is clear and free: auto (default) or off."},
    "max_listed": {"type": "integer", "default": 300, "description": "dry_run: how many planned blocks to list."},
    "allow_container_loss": {"type": "boolean", "default": False,
                             "description": "Replace containers that hold items (their items are deleted). Only if the user says the items may go."},
}
for _tool in TOOLS:
    if _tool["name"] in ("fill", "place", "stairs", "roof", "fence", "build", "detail", "window"):
        _tool["inputSchema"]["properties"].update(BUILD_CHECK_PROPS)
    if _tool["name"] == "stairs":
        _tool["inputSchema"]["properties"]["protect"] = {
            "type": "boolean", "default": True, "description": "Keep the headroom free in later builds."}

TOOLS.append({
    "name": "views",
    "description": "Look at a build from several sides in one call and one picture. from/to = the box of the build or "
                   "room. mode=outside: the four sides, from above and one diagonal. mode=inside: from the four upper "
                   "corners of the room (give the inner air space). Use it before handing over a build.",
    "inputSchema": _schema({
        "from": XYZ, "to": XYZ,
        "mode": {"type": "string", "enum": ["outside", "inside"], "default": "outside"},
        "tile_width": {"type": "integer", "minimum": 256, "maximum": 960, "default": 512},
        "wait_ticks": {"type": "integer", "minimum": 5, "maximum": 200, "default": 30},
    }, ["from", "to"]),
    "handler": t_views,
})

_NUMBERS = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
TOOLS += [
    {
        "name": "display",
        "description": "Text, block and item display entities without writing summon NBT: position, scale, facing and "
                       "command splitting are done for you, and the result is checked in the world. Each entry of "
                       "displays has kind=text|block|item. Text on a wall: {kind:'text', text:'GS 5-2', wall:[x,y,z], "
                       "face:'south', height:3} puts 3-block-tall letters centred on that face of that wall block. "
                       "Free placement: at:[x,y,z] (decimals) with face or billboard:true. Block: {kind:'block', "
                       "block:'minecraft:gold_block', at:[x,y,z] (centre of its bottom), size:[0.3,0.2,0.3]}. Item: "
                       "{kind:'item', item:'minecraft:apple', at:[x,y,z], size:0.5}. Give a tag to remove them later "
                       "with remove_tag. Undo removes what one call created.",
        "inputSchema": _schema({
            "displays": {"type": "array", "maxItems": 512, "items": _schema({
                "kind": {"type": "string", "enum": ["text", "block", "item"]},
                "text": {"type": "string", "description": "Text; line breaks allowed."},
                "block": {"type": "string"}, "item": {"type": "string"},
                "wall": {**XYZ, "description": "The wall block the display sits on; needs face."},
                "face": {"type": "string", "enum": ["north", "south", "east", "west"],
                         "description": "The side it is read from."},
                "at": {**_NUMBERS, "description": "Exact position instead of wall."},
                "from": {**_NUMBERS, "description": "block beam start [x,y,z] (use with 'to' for angled beams/struts)."},
                "to": {**_NUMBERS, "description": "block beam end [x,y,z] (aligns & scales block automatically)."},
                "thickness": {"description": "block beam cross-section: number or [width, depth] (default 0.25)."},
                "roll": {"type": "number", "description": "block beam twist angle in degrees around its axis."},
                "rotation": {**_NUMBERS, "description": "3D [pitch, yaw, roll] in degrees for tilted blocks/flat items."},
                "pivot": {"type": "string", "enum": ["bottom", "center"], "description": "block rotation pivot."},
                "item_display": {"type": "string", "enum": ["fixed", "ground", "gui", "head", "none", "thirdperson_righthand"],
                                 "description": "item: rendering transform mode (e.g. 'fixed' for flat plates/wall racks)."},
                "alignment": {"type": "string", "enum": ["center", "left", "right"], "description": "text alignment."},
                "shadow": {"type": "boolean", "description": "text drop shadow."},
                "see_through": {"type": "boolean", "description": "text visible through blocks."},
                "brightness": {"description": "0..15 or [block, sky] light override (prevents dark embedded beams)."},
                "offset": {**_NUMBERS, "description": "Fine shift [right, up, out] in blocks, as seen by the reader."},
                "height": {"type": "number", "description": "text: height of a capital letter in blocks (default 0.5)."},
                "max_width": {"type": "number", "description": "text: shrink until the longest line fits this many blocks."},
                "size": {"description": "block: [width, height, depth] in blocks. item: one number."},
                "color": {"type": "string", "description": "text: colour name or #rrggbb."},
                "bold": {"type": "boolean"},
                "background": {"type": "string", "description": "text: none or #aarrggbb / #rrggbb."},
                "glow": {"type": "boolean", "description": "Full brightness, readable in the dark."},
                "billboard": {"type": "boolean", "description": "Always turn toward the viewer."},
            }, ["kind"])},
            "tag": {"type": "string", "description": "Scoreboard tag for all of them: letters, digits, _ - ."},
            "remove_tag": {"type": "string", "description": "Instead of creating: remove all display entities with this tag."},
        }),
        "handler": t_display,
    },
    {
        "name": "move",
        "description": "Move or copy a built box somewhere else in one step: blocks, sign text, banners, heads, chest "
                       "contents and display entities. from/to = the box; dest = new lowest north-west corner, or "
                       "offset = [dx,dy,dz]. mode=move clears the old place, mode=copy leaves it. Everything inside the "
                       "destination box is replaced, air included, so dry_run first. One undo brings it all back.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ, "dest": XYZ, "offset": XYZ, "step": XYZ,
            "repeat": {"type": "integer", "minimum": 1, "maximum": 32},
            "mirror": {"type": "string", "enum": ["none", "x", "z", "xz"], "default": "none"},
            "rotate": {"type": "string", "enum": ["none", "cw_90", "180", "ccw_90"], "default": "none"},
            "mode": {"type": "string", "enum": ["move", "copy"], "default": "move"},
            "entities": {"type": "boolean", "default": True, "description": "Take display entities along."},
            "dry_run": {"type": "boolean", "default": False},
            "allow_container_loss": {"type": "boolean", "default": False,
                                     "description": "Go on although containers with items are overwritten or cannot be read. Only if the user says so."},
            "wait_seconds": {"type": "integer", "default": 60, "maximum": 75},
        }, ["from", "to"]),
        "handler": t_move,
    },
]

_COMMON_BUILD_SUBSET = {
    "origin": XYZ, "rotation": ROT,
    "replace_filter": {"type": "array", "items": {"type": "string"}},
    "auto_connect": {"type": "boolean", "default": True},
    "auto_waterlog": {"type": "boolean", "default": True},
    "dry_run": {"type": "boolean", "default": False},
    "walk": BUILD_CHECK_PROPS["walk"],
    "ignore_protected": {"type": "boolean", "default": False},
    "strict": {"type": "boolean", "default": True},
    "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
}

TOOLS += [
    {
        "name": "signage",
        "description": "Build 3D architectural signs, shop fascias, hanging street signs, cafe/shop menu boards, arena "
                       "scoreboards, door plaques or glowing 3D titles by combining block_display frames, auto-fitted "
                       "text_display lettering and optional item_display icons. Use proactively on named/commercial builds.",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": ["shop_sign", "hanging_sign", "menu_board", "scoreboard", "plaque", "neon_title"],
                     "default": "shop_sign"},
            "text": {"type": "string", "description": "Main title or menu body lines."},
            "subtitle": {"type": "string", "description": "Optional secondary line below main title."},
            "title": {"type": "string", "description": "menu_board header (default 'MENÜ')."},
            "home": {"type": "string"}, "away": {"type": "string"}, "score": {"type": "string"},
            "icon": {"type": "string", "description": "Optional item id emblem (e.g. minecraft:bread, minecraft:anvil)."},
            "icon_sides": {"type": "string", "enum": ["left", "both"], "default": "left"},
            "wall": {**XYZ, "description": "Center wall block behind the sign."},
            "from": {**XYZ, "description": "Wall fascia start corner (alternative to wall + width/height)."},
            "to": {**XYZ, "description": "Wall fascia end corner."},
            "at": {**_NUMBERS, "description": "Exact [x,y,z] anchor instead of wall."},
            "face": {"type": "string", "enum": ["north", "south", "east", "west"],
                     "description": "Outward direction the sign faces (or projects along for hanging_sign)."},
            "width": {"type": "number"}, "height": {"type": "number"},
            "board_block": {"type": "string", "default": "minecraft:dark_oak_planks"},
            "frame_block": {"type": "string", "default": "minecraft:stripped_spruce_log"},
            "color": {"type": "string", "default": "gold"},
            "subtitle_color": {"type": "string", "default": "white"},
            "glow": {"type": "boolean", "default": True},
            "tag": {"type": "string"},
            "remove_tag": {"type": "string", "description": "Remove an existing signage group by tag."},
            "origin": XYZ, "rotation": ROT,
            "dry_run": {"type": "boolean", "default": False},
        }),
        "handler": lambda args: displays_intent.run_signage(sys.modules[__name__], args),
    },
    {
        "name": "prop",
        "description": "Add sub-block architectural details and interior props using block_display and item_display "
                       "where full 1x1x1 blocks are too coarse: angled_beam (diagonal roof trusses/struts between two "
                       "points), awning (sloped striped shop awning), molding (thin relief trim or window_cross mullions), "
                       "wheel (round vehicle wheel), shelf_goods (themed items neatly arranged on shelves/counters), "
                       "table_setting (plate, meal/tea/study book), wall_rack (hung tools/weapons/utensils), desk_setup "
                       "(tilted monitor, keyboard, mouse). Use proactively in balanced (Dengeli) density.",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": [
                "angled_beam", "awning", "molding", "wheel",
                "shelf_goods", "table_setting", "wall_rack", "desk_setup",
            ]},
            "theme": {"type": "string", "description": "shelf_goods: bakery|cafe|market|blacksmith|alchemy|library|hardware|butcher|florist|electronics; table_setting: meal|tea|study; wall_rack: tools|weapons|kitchen|fishing."},
            "from": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "to": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "pairs": {"type": "array", "description": "angled_beam: list of [[x1,y1,z1],[x2,y2,z2]] beam pairs."},
            "wall": XYZ,
            "at": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "face": {"type": "string", "enum": ["north", "south", "east", "west"]},
            "block": {"type": "string"},
            "rim_block": {"type": "string"},
            "frame_block": {"type": "string"},
            "plate_block": {"type": "string"},
            "stripe_blocks": {"type": "array", "items": {"type": "string"}},
            "items": {"type": "array", "items": {"type": "string"}},
            "item": {"type": "string"},
            "items_per_block": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2},
            "flat": {"type": "boolean"},
            "thickness": {"type": "number"},
            "radius": {"type": "number"},
            "axis": {"type": "string", "enum": ["x", "z"]},
            "projection": {"type": "number"}, "drop": {"type": "number"},
            "style": {"type": "string", "enum": ["strip", "window_cross"]},
            "collar": {"type": "boolean", "default": False},
            "collar_block": {"type": "string"},
            "surface_offset": {"type": "number"},
            "tag": {"type": "string"},
            "remove_tag": {"type": "string"},
            "origin": XYZ, "rotation": ROT,
            "dry_run": {"type": "boolean", "default": False},
        }),
        "handler": lambda args: displays_intent.run_prop(sys.modules[__name__], args),
    },
    {
        "name": "dome",
        "description": "Build a 2x2x2 stair/slab-smoothed dome, onion dome, pointed dome, conical spire, barrel_vault, "
                       "groin_vault, or half-dome apsis, with optional cylindrical drum, cardinal ribs, skylight oculus "
                       "and apex finial.",
        "inputSchema": _schema({
            "style": {"type": "string", "enum": ["hemisphere", "onion", "pointed", "cone", "barrel_vault", "groin_vault", "apsis"],
                      "default": "hemisphere"},
            "center": {**XYZ, "description": "Base center [x, base_y, z] (use with radius)."},
            "radius": {"type": "number", "description": "Horizontal radius in blocks (1.5..96)."},
            "from": {**XYZ, "description": "Alternative footprint corner [x0, base_y, z0]."},
            "to": {**XYZ, "description": "Opposite footprint/top corner."},
            "height": {"type": "number", "description": "Vertical rise of the dome above its drum."},
            "thickness": {"type": "number", "default": 1.35, "description": "Shell thickness in blocks (solid=true for filled)."},
            "solid": {"type": "boolean", "default": False},
            "drum_height": {"type": "integer", "default": 0, "minimum": 0, "maximum": 48},
            "drum_material": {"type": "string"},
            "material": {"type": "string", "default": "stone_brick",
                         "description": "Family/block id or weighted mix ('stone_bricks:7,andesite:2')."},
            "rib_material": {"type": "string", "description": "Optional contrasting material for 4 cardinal ribs."},
            "oculus_radius": {"type": "number", "default": 0},
            "finial": {"type": "boolean", "default": False},
            "finial_block": {"type": "string"},
            "axis": {"type": "string", "enum": ["x", "z"], "description": "barrel_vault axis."},
            "facing": {"type": "string", "enum": ["north", "south", "east", "west"], "description": "apsis outward direction."},
            "preview_only": {"type": "boolean", "default": False, "description": "Offline ASCII cross-section without game."},
            **_COMMON_BUILD_SUBSET,
        }),
        "handler": lambda args: shapes_tool.run_dome(sys.modules[__name__], args),
    },
    {
        "name": "arch",
        "description": "Build a single arch or multi-bay colonnade/aqueduct arcade (round, pointed/Gothic, segmental or "
                       "horseshoe) with piers, spandrel masonry, optional pillar_block/keystone_block, or mode='carve' to "
                       "open an archway through an existing wall.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "style": {"type": "string", "enum": ["round", "pointed", "segmental", "horseshoe"], "default": "round"},
            "mode": {"type": "string", "enum": ["standing", "carve"], "default": "standing"},
            "axis": {"type": "string", "enum": ["x", "z"], "description": "Horizontal axis the arch/arcade spans along."},
            "bays": {"type": "integer", "default": 1, "minimum": 1, "maximum": 32},
            "pillar_width": {"type": "integer", "default": 1, "minimum": 1, "maximum": 8},
            "spring_height": {"type": "number", "description": "Height above from.y where the arch curve begins."},
            "material": {"type": "string", "default": "stone_brick"},
            "pillar_block": {"type": "string"},
            "keystone_block": {"type": "string"},
            "protect_passage": {"type": "boolean", "default": False},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }, ["from", "to"]),
        "handler": lambda args: shapes_tool.run_arch(sys.modules[__name__], args),
    },
    {
        "name": "curve",
        "description": "Sweep a 3D spline or catenary curve through 2..24 control points: profile='ribbon' builds a curved "
                       "bridge deck/ramp (with slabs and optional railings), profile='tube' builds a 3D pipe/rib/hull beam, "
                       "profile='line' builds a gap-free 6-connected cable/chain. With 2 points, 'sag' (>0 hanging, <0 arch) "
                       "creates an exact parabolic catenary.",
        "inputSchema": _schema({
            "points": {"type": "array", "minItems": 2, "maxItems": 24, "items": XYZ},
            "profile": {"type": "string", "enum": ["ribbon", "tube", "line"], "default": "ribbon"},
            "sag": {"type": "number", "default": 0, "description": "Vertical sag (blocks) at midpoint for 2-point curves."},
            "width": {"type": "number", "default": 3.0, "description": "ribbon deck width."},
            "thickness": {"type": "number", "default": 1.0},
            "radius": {"type": "number", "default": 1.5, "description": "tube radius."},
            "hollow": {"type": "boolean", "default": False},
            "material": {"type": "string", "default": "stone_brick"},
            "railing_block": {"type": "string", "description": "Optional edge railing on ribbon decks."},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }, ["points"]),
        "handler": lambda args: shapes_tool.run_curve(sys.modules[__name__], args),
    },
    {
        "name": "surface",
        "description": "Paint existing walls, towers, roofs or floors while preserving exact stair/slab/wall shapes and "
                       "connections: mode='mix' blends a weighted palette in natural noise patches, mode='gradient' "
                       "transitions ordered stops along y/x/z/radial with dithering, mode='weather' applies moss, ruin "
                       "cracks, snow layers or copper oxidation.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "mode": {"type": "string", "enum": ["mix", "gradient", "weather"], "default": "mix"},
            "palette": {"description": "Weighted mix ('stone_bricks:6,cracked_stone_bricks:2,andesite:2') or ordered gradient list."},
            "axis": {"type": "string", "enum": ["y", "x", "z", "radial"], "default": "y"},
            "dither": {"type": "number", "default": 0.35, "minimum": 0, "maximum": 1},
            "preset": {"type": "string", "enum": ["moss", "ruin", "snow", "oxidize"], "default": "moss"},
            "intensity": {"type": "number", "default": 0.35, "minimum": 0.05, "maximum": 1.0},
            "overlays": {"type": "boolean", "default": True, "description": "weather: allow moss_carpet / snow / glow_lichen overlays."},
            "only": {"description": "Optional block id(s) or family name(s) to restrict painting to."},
            "scale": {"type": "number", "default": 2.6, "description": "Noise patch size in blocks."},
            "seed": {"type": "integer", "default": 101},
            "origin": XYZ, "rotation": ROT,
            "replace_filter": {"type": "array", "items": {"type": "string"}},
            "auto_connect": {"type": "boolean", "default": True},
            "strict": {"type": "boolean", "default": True},
            "dry_run": {"type": "boolean", "default": False},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["from", "to"]),
        "handler": lambda args: surface.run_surface(sys.modules[__name__], args),
    },
    {
        "name": "transform",
        "description": "Mirror, rotate, linear_array or 4-way radial_array an already-built box in the world — automatically "
                       "flipping/rotating stairs (including corner shapes), double chests, door hinges, banners, skulls, "
                       "container items, sign text, and display entities in one undoable step.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "action": {"type": "string", "enum": ["mirror", "rotate", "linear_array", "radial_array"], "default": "mirror"},
            "axis": {"type": "string", "enum": ["x", "z", "xz"], "description": "mirror axis."},
            "plane": {"type": "number", "description": "mirror symmetry coordinate (computes dest automatically!)."},
            "angle": {"type": "string", "enum": ["cw_90", "180", "ccw_90"], "description": "rotate angle."},
            "pivot": {**_NUMBERS, "description": "Center [x,y,z] for rotate or radial_array."},
            "count": {"type": "integer", "minimum": 1, "maximum": 32, "description": "linear_array (1..32) or radial_array (2 or 4)."},
            "step": {**XYZ, "description": "linear_array step [dx, dy, dz] between copies."},
            "dest": XYZ, "offset": XYZ,
            "mode": {"type": "string", "enum": ["copy", "move"], "default": "copy"},
            "entities": {"type": "boolean", "default": True},
            "dry_run": {"type": "boolean", "default": False},
            "allow_container_loss": {"type": "boolean", "default": False},
            "wait_seconds": {"type": "integer", "default": 60, "maximum": 75},
        }, ["from", "to"]),
        "handler": lambda args: circulation.run_transform(sys.modules[__name__], args),
    },
    {
        "name": "spiral_stairs",
        "description": "Build walkable helical tower/minaret spiral stairs (style='spiral' around center+radius+height) or "
                       "90° L-turn / 180° U-turn stairs with landings (style='l_turn'|'u_turn'), headroom clearance and protection.",
        "inputSchema": _schema({
            "style": {"type": "string", "enum": ["spiral", "l_turn", "u_turn"], "default": "spiral"},
            "center": {**XYZ, "description": "spiral: base center column [x, base_y, z]."},
            "radius": {"type": "integer", "default": 2, "minimum": 1, "maximum": 8, "description": "spiral outer radius."},
            "height": {"type": "integer", "default": 6, "minimum": 2, "maximum": 64, "description": "spiral vertical rise."},
            "handedness": {"type": "string", "enum": ["cw", "ccw"], "default": "cw"},
            "enclosure_block": {"type": "string", "description": "Optional cylindrical/square tower shell around spiral."},
            "start": {**XYZ, "description": "l_turn / u_turn: first step position."},
            "direction": {"type": "string", "enum": ["north", "south", "east", "west"]},
            "turn": {"type": "string", "enum": ["right", "left"], "default": "right"},
            "steps_first": {"type": "integer", "default": 4, "minimum": 1, "maximum": 32},
            "steps_second": {"type": "integer", "default": 4, "minimum": 1, "maximum": 32},
            "width": {"type": "integer", "default": 2, "minimum": 1, "maximum": 6},
            "well_gap": {"type": "integer", "default": 1, "minimum": 0, "maximum": 4},
            "block": {"type": "string", "default": "minecraft:spruce_stairs"},
            "pillar_block": {"type": "string"},
            "support_block": {"type": "string"},
            "railing_block": {"type": "string"},
            "clear_headroom": {"type": "integer", "default": 3, "minimum": 3, "maximum": 6},
            "protect": {"type": "boolean", "default": True},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }),
        "handler": lambda args: circulation.run_spiral_stairs(sys.modules[__name__], args),
    },
    {
        "name": "fixture",
        "description": "Place error-free multi-block architectural and interior fixtures in one step: double_chest (correct "
                       "left/right latching), bed (foot+head), end_rod_column (auto-measured floor-to-ceiling without gaps), "
                       "hanging_light (lantern + unbroken iron_chain up to ceiling), rafli_chair (slab + outward shelves + "
                       "flush 2-block door backrest), doorway (framed 1- or 2-wide door + cleared & protected approach), or fireplace.",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": [
                "double_chest", "bed", "end_rod_column", "hanging_light", "rafli_chair", "doorway", "fireplace",
            ]},
            "at": XYZ,
            "facing": {"type": "string", "enum": ["north", "south", "east", "west"], "default": "south"},
            "block": {"type": "string"},
            "frame_block": {"type": "string"},
            "chain_block": {"type": "string", "default": "minecraft:iron_chain"},
            "wood": {"type": "string", "default": "spruce", "description": "rafli_chair wood family."},
            "color": {"type": "string", "default": "red", "description": "bed colour."},
            "width": {"type": "integer", "enum": [1, 2], "default": 1, "description": "doorway width (1 or 2)."},
            "height": {"type": "integer", "description": "end_rod_column explicit height (omit to auto-scan ceiling)."},
            "chain_length": {"type": "integer", "description": "hanging_light explicit chain count (omit to auto-scan ceiling)."},
            "chimney_height": {"type": "integer", "default": 5},
            "protect": {"type": "boolean", "default": True},
            **_COMMON_BUILD_SUBSET,
        }, ["kind", "at"]),
        "handler": lambda args: circulation.run_fixture(sys.modules[__name__], args),
    },
    {
        "name": "illuminate",
        "description": "Detect enclosed rooms inside [from..to] and place an invisible minecraft:light[level=15] grid ONLY "
                       "into air cells above walkable floors so large interiors are evenly lit without lantern spam.",
        "inputSchema": _schema({
            "from": XYZ, "to": XYZ,
            "spacing": {"type": "integer", "default": 3, "minimum": 2, "maximum": 8},
            "height_above_floor": {"type": "integer", "default": 3, "minimum": 1, "maximum": 8},
            "level": {"type": "integer", "default": 15, "minimum": 1, "maximum": 15},
            "include_open": {"type": "boolean", "default": False, "description": "Also place lights over unroofed floors."},
            "origin": XYZ, "rotation": ROT,
            "dry_run": {"type": "boolean", "default": False},
            "wait_seconds": {"type": "integer", "default": 45, "maximum": 75},
        }, ["from", "to"]),
        "handler": lambda args: circulation.run_illuminate(sys.modules[__name__], args),
    },
    {
        "name": "terrain",
        "description": "Sculpt organic terrain: mound (layered grass/soil/rock hill), floating_island (rolling deck + "
                       "jagged rock stalactite underside), basin (natural shore + water/lava pond), smooth (blur jagged "
                       "ground in from..to), or terrace (contour steps with optional retaining wall).",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": ["mound", "floating_island", "basin", "smooth", "terrace"], "default": "mound"},
            "center": {**XYZ, "description": "mound/floating_island/basin center [x, y, z]."},
            "radius": {"description": "Horizontal radius: number or [rx, rz] (2..64)."},
            "height": {"type": "number", "description": "mound height."},
            "depth": {"type": "number", "description": "floating_island underside depth or basin depth."},
            "from": {**XYZ, "description": "smooth/terrace region corner."},
            "to": {**XYZ, "description": "smooth/terrace opposite corner."},
            "top_block": {"type": "string", "default": "minecraft:grass_block"},
            "soil_block": {"type": "string", "default": "minecraft:dirt"},
            "rock_mix": {"type": "string", "default": "stone:6,andesite:3,tuff:1"},
            "bed_mix": {"type": "string", "default": "sand:4,gravel:3,clay:2"},
            "fluid": {"type": "string", "default": "minecraft:water"},
            "roughness": {"type": "number", "default": 0.25},
            "passes": {"type": "integer", "default": 2, "minimum": 1, "maximum": 5},
            "step_height": {"type": "integer", "default": 2, "minimum": 1, "maximum": 4},
            "retaining_block": {"type": "string"},
            "seed": {"type": "integer", "default": 77},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }),
        "handler": lambda args: organic.run_terrain(sys.modules[__name__], args),
    },
    {
        "name": "tree",
        "description": "Grow a parametric custom organic tree, giant_mushroom or bush at [x,y,z] with root flares, leaning "
                       "branches and non-decaying persistent=true leaf clouds (oak, sakura/cherry, willow, spruce, pine, "
                       "palm, birch, giant_mushroom, bush).",
        "inputSchema": _schema({
            "species": {"type": "string", "enum": [
                "oak", "sakura", "cherry", "willow", "spruce", "pine", "palm", "birch", "giant_mushroom", "bush",
            ], "default": "oak"},
            "at": {**XYZ, "description": "Trunk base cell on top of the ground."},
            "height": {"type": "integer", "minimum": 2, "maximum": 36},
            "canopy_radius": {"type": "number", "minimum": 1.2, "maximum": 14.0},
            "trunk_block": {"type": "string"},
            "leaf_block": {"type": "string"},
            "lean": {"type": "number"},
            "seed": {"type": "integer"},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }, ["at"]),
        "handler": lambda args: organic.run_tree(sys.modules[__name__], args),
    },
    {
        "name": "path",
        "description": "Build a smooth curved garden_path, paved_road (with curbs), wooden_boardwalk or railway (with "
                       "auto-clamped 1:1 slope and powered_rails on straight segments) through 2..32 waypoints, optionally "
                       "conforming automatically to scanned live terrain height.",
        "inputSchema": _schema({
            "points": {"type": "array", "minItems": 2, "maxItems": 32,
                       "items": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 3}},
            "style": {"type": "string", "enum": ["garden_path", "paved_road", "wooden_boardwalk", "railway"],
                      "default": "garden_path"},
            "width": {"type": "number", "default": 3.0, "minimum": 1.0, "maximum": 15.0},
            "follow_terrain": {"type": "boolean"},
            "material": {"type": "string", "description": "Block id or weighted mix override."},
            "curb_block": {"type": "string"},
            "slab_block": {"type": "string"},
            "railing_block": {"type": "string"},
            "powered_interval": {"type": "integer", "default": 8, "minimum": 4, "maximum": 24},
            "clear_headroom": {"type": "integer", "default": 3, "minimum": 0, "maximum": 5},
            "seed": {"type": "integer", "default": 55},
            "preview_only": {"type": "boolean", "default": False},
            **_COMMON_BUILD_SUBSET,
        }, ["points"]),
        "handler": lambda args: organic.run_path(sys.modules[__name__], args),
    },
]

TOOLS.append({
    "name": "announce",
    "description": "Tell the players in the game about the build: a chat message to everybody, and progress (0-100) with a "
                   "stage name on the action bar. Write in the players' language. Several build calls in a row count as one "
                   "build: report progress at each step and 100 when all of it is done, which ends the session and posts "
                   "one summary with block count and duration. Never announce success before the build was verified. "
                   "Announcements share the build's command rate, so use few messages. Only the player sees them when "
                   "broadcasting is off or not permitted.",
    "inputSchema": _schema({
        "message": {"type": "string", "description": "Chat line for all players; long texts are split, at most 4 lines."},
        "progress": {"type": "integer", "minimum": 0, "maximum": 100, "description": "How far the whole build is."},
        "stage": {"type": "string", "description": "What is being done now, e.g. 'Çatı örülüyor'."},
        "tone": {"type": "string", "enum": ["info", "success", "warning", "error"], "default": "info"},
        "speaker": {"type": "string", "description": "Name in front of the message, e.g. your own. Default: the player's setting."},
        "clear": {"type": "boolean", "description": "Take progress and boss bar off the screen."},
        "bossbar": {"type": "boolean", "description": "Show or hide a boss bar for this build. Only when the user asks for one."},
        "sound": {"type": "boolean", "default": False, "description": "Play a sound that fits the tone."},
    }),
    "handler": t_announce,
})
TOOLS.extend(diagnostics.tools(sys.modules[__name__]))
for _module in (display_geometry, room_tools, full_verify, camera_tools, farm_tools, fluid_tools,
                traversal_tools, telemetry_tools):
    TOOLS.extend(_module.tools(sys.modules[__name__]))
TOOL_MAP = {t["name"]: t for t in TOOLS}
if len(TOOL_MAP) != len(TOOLS):
    raise RuntimeError("Duplicate MCP tool name")

# The mod accepts these from scripts. A model is not offered them and cannot pass them through: when its design
# leaves a gap it is the design that has to change.
SCRIPT_ONLY_ARGS = ("doorway_fix", "corner_fix")


def model_args(args: dict) -> dict:
    return {k: v for k, v in args.items() if k not in SCRIPT_ONLY_ARGS}


# --------------------------------------------------------------------------- #
# MCP stdio protocol
# --------------------------------------------------------------------------- #
_out_lock = threading.Lock()
_server_info = {"name": SERVER_NAME, "version": SERVER_VERSION}
_last_mutation = 0.0


def mark_mutation() -> None:
    """Remember when we last changed the world (client chunk updates lag)."""
    global _last_mutation
    _last_mutation = time.time()


def settle() -> None:
    """Wait briefly so a following scan sees the server's block updates."""
    if _last_mutation and time.time() - _last_mutation < 3.0:
        time.sleep(0.35)


def send(obj: dict) -> None:
    line = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    with _out_lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def send_result(rid, result):
    send({"jsonrpc": "2.0", "id": rid, "result": result})


def send_error(rid, code, message):
    send({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def tool_text(text: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": bool(is_error)}


def handle(msg):
    if not isinstance(msg, dict):
        return send_error(None, -32600, "Invalid request")
    method = msg.get("method")
    rid = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if method is None:
        return  # response to something we never send
    if rid is None:
        return  # notification: initialized/cancelled/etc.
    if method == "initialize":
        requested = str(params.get("protocolVersion") or "")
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[1]
        return send_result(rid, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": _server_info,
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return send_result(rid, {})
    if method == "tools/list":
        return send_result(rid, {"tools": [
            {"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
            for t in TOOLS
        ]})
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = model_args(params.get("arguments") if isinstance(params.get("arguments"), dict) else {})
        tool = TOOL_MAP.get(name)
        if not tool:
            return send_result(rid, tool_text(f"Unknown tool: {name}", True))
        try:
            out = tool["handler"](args)
            if isinstance(out, dict) and "content" in out:
                return send_result(rid, out)
            return send_result(rid, tool_text(str(out)))
        except (ToolInput, ModError) as exc:
            return send_result(rid, tool_text(str(exc), True))
        except Exception as exc:  # noqa: BLE001 - surface a readable error, not a hang
            traceback.print_exc(file=sys.stderr)
            return send_result(rid, tool_text(f"{type(exc).__name__}: {exc}", True))
    if method in ("resources/list",):
        return send_result(rid, {"resources": []})
    if method in ("resources/templates/list",):
        return send_result(rid, {"resourceTemplates": []})
    if method == "prompts/list":
        return send_result(rid, {"prompts": []})
    if method == "logging/setLevel":
        return send_result(rid, {})
    return send_error(rid, -32601, f"Method not found: {method}")


def main() -> int:
    if "--selftest" in sys.argv:
        print(t_status({}))
        return 0
    if "--list-tools" in sys.argv:
        print(jdump([{k: t[k] for k in ("name", "description")} for t in TOOLS]))
        return 0
    # Windows defaults to cp1252, which crashes on arrows and other symbols in tool text.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            send_error(None, -32700, "Parse error")
            continue
        if isinstance(payload, list):
            for item in payload:
                handle(item)
        else:
            handle(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
