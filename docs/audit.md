# `audit_build` deep checks

`audit_build` runs its standard audit (interior, physics, lint, routes, support, light, optional blueprint and
stability checks). With `checks` it also runs other read-only verification tools and combines their results into
one report. Without `checks` the call and its output are unchanged.

Code: `mcp-server/audit_checks.py`, hooked into `mcp-server/planning.py`. Tests: `tools/test_extended_audit.py`.

## Arguments

| Argument | Type | Meaning |
|---|---|---|
| `checks` | array of check names | Checks to run, in the given order. `["all"]` runs every check. |
| `check_options` | object | Arguments per requested check: `{"check_geometry": {"axis": "z"}}`. |
| `check_budget_seconds` | number, 1..600, default 120 | Checks not started within this time are reported as unknown. A running check is not interrupted. |

## Checks

| Check | Tool looked up in `server.TOOLS` | Usually needs in `check_options` |
|---|---|---|
| `verify_complete` | `verify_complete` | nothing if `blueprint_file` is on the audit call; otherwise `blueprint`, `block_entities` or `entities` |
| `check_display_geometry` | `check_display_geometry` | |
| `check_visual_contact` | `check_visual_contact` | |
| `check_geometry` | `check_geometry` | `axis` if not x |
| `check_functionality` | `check_functionality` | |
| `check_watertight` | `check_watertight` | whatever the fluid tool marks as required |
| `analyze_room_layout` | `analyze_room_layout` | |
| `analyze_furniture` | `analyze_furniture` | `focus` to test the view from seats |
| `check_sightlines` | `check_sightlines` | `checks` for explicit eye/target expectations |
| `check_hopper_network` | `check_hopper_network` | |
| `check_farm_conditions` | `check_farm_conditions` | `kind` (required) |
| `server_telemetry` | first of `server_telemetry`, `server_metrics`, `telemetry` | |

Tools are resolved when the check runs. A tool that is not registered makes that check `unknown`
(`tool_unavailable`); it is not an error and it is never a pass.

## Inherited arguments

- `from`/`to` of the audit are passed to tools that declare both. A check may narrow them in its options, but not
  leave the audited box.
- `scene_id` is passed to tools that declare it. Other tools are reported as `live_only` and not called.
- `headroom`, `start`, `blueprint_file`, `origin`, `rotation`, `strict_empty`, `ticks` are passed when the tool
  declares a property with that name.
- `verify_complete` uses `from` as the blueprint origin. It receives the audit's `origin`, never the box corner.
  Without `origin` the blueprint's own origin applies.
- Options win over inherited values. They are validated against the tool's `inputSchema` (unknown fields, types,
  enums, ranges, item counts) before the world is read.

## Read-only

Three layers:

1. Only the names in the table can be requested. `audit_build`, build tools and action tools cannot, and
   `audit_build` refuses to re-enter itself from inside a check.
2. `execute`, `fix`, `apply`, `write`, `commit` must be false and `dry_run` must be true wherever they appear in
   `check_options`; `action` accepts only `check`, `get`, `inspect`, `list`, `read`, `report`, `status`. Tools that
   declare these switches get them pinned.
3. While a check runs, `server.http_rpc` only forwards mod calls in `READ_ONLY_MOD_TOOLS` (plus `place_blueprint`
   with `dry_run`, `test_interaction` without `execute`, `undo` with `list`, `protect_area` with `action=list`).
   Anything else is refused before it is sent, and the check becomes `unknown` even if the tool caught the error.

A new check that needs a new read-only mod tool must add that tool's name to `READ_ONLY_MOD_TOOLS`.

## Output

The standard fields stay. Deep results are merged into them and detailed under `deep`:

```json
{
  "status": "FAIL",
  "failed": ["check:check_watertight"],
  "warnings": ["check:analyze_furniture"],
  "unverified": ["check:check_sightlines: unverified: ...", "world_consistency: changed"],
  "deep": {
    "checks": {
      "check_watertight": {
        "outcome": "fail",
        "tool": "check_watertight",
        "fails": ["leak_faces: 2: ..."],
        "warnings": [],
        "unknowns": [],
        "result": {"verdict": "LEAKS"},
        "seconds": 0.41
      }
    },
    "outcomes": {"pass": [], "warn": [], "fail": ["check_watertight"], "unknown": []},
    "world_consistency": {"status": "stable"},
    "not_requested": ["verify_complete"]
  }
}
```

`status` is the worst of the standard audit and the deep checks: `FAIL`, then `INCOMPLETE`, then `WARN`, then `PASS`.
Fails, warnings and unknowns are kept separately per check, so a failing check still lists what it could not verify.

## How a result is read

- `status` or `verdict` (`PASS`, `WARN`, `FAIL`, `INCOMPLETE`, `TIGHT`, `LEAKS`, `INCONCLUSIVE`, ...), or boolean `ok`.
- Non-empty `hard_failures`, `failures`, `errors`, `leak_faces` etc. are fails; `advisories`, `warnings`, `risks` are
  warnings; `unverified`, `unknowns`, `incomplete`, `inconclusive_because` etc. are unknowns. Findings override a
  reported `PASS`. `complete: false` and `truncated: true` are unknowns.
- Sub-results in `checks[].status` and `sections.*.status` are read the same way.
- `check_geometry`, `check_display_geometry` and `check_visual_contact` return measurements and no verdict. Their
  relevant counts are warnings (see `ADVISORY_COUNTS`), unreadable displays are unknowns (`UNKNOWN_COUNTS`).
- A result with no recognised verdict, an exception, or a tool error is `unknown`. A new tool should therefore
  return a top-level `status`.

## Output bounds

Each check keeps at most 8 findings per kind (plus a "more" row), 300 characters per finding and about 4,000
characters of `result`. All `result` fields together are capped at about 24,000 characters; later checks then carry
a note to run them alone. Verdicts are computed before anything is cut.

## World consistency

After the last check the audited box is read again and compared with the first read:

| `world_consistency.status` | Meaning | Effect |
|---|---|---|
| `stable` | Same world, block states and tracked entity ids | none |
| `changed` | Blocks changed or entities appeared/disappeared | `INCOMPLETE` |
| `world_changed` | Different world id or dimension | `INCOMPLETE` |
| `unreadable` | The second read failed, e.g. chunks unloaded | `INCOMPLETE` |
| `virtual` | `scene_id` audit, nothing live to compare | none |

A check whose result carries a `world` different from the audited one is also `unknown` (`different_world`).
`FAIL` still takes precedence over all of these.

The comparison covers the audited box at two points in time. It cannot see a change that was reverted in between,
entity movement, NBT changes, or cells a check read outside the box (for example a blueprint that
`verify_complete` compares elsewhere). Mobs walking in or out of the box count as `changed`.

## Examples

```json
{"from": [100, 63, 200], "to": [120, 75, 220],
 "checks": ["check_functionality", "analyze_room_layout", "analyze_furniture"]}
```

```json
{"from": [100, 63, 200], "to": [120, 75, 220], "blueprint_file": "house", "origin": [101, 64, 201],
 "checks": ["verify_complete", "check_geometry"], "check_options": {"check_geometry": {"axis": "z"}}}
```

```json
{"from": [0, 60, 0], "to": [20, 80, 20],
 "checks": ["check_hopper_network", "check_farm_conditions"],
 "check_options": {"check_farm_conditions": {"kind": "iron", "output": [10, 61, 10]}}}
```
