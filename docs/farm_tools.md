# Farm and item-flow tools

Five MCP tools for inspecting farms and hopper systems. They use existing mod calls only (`scan_region`,
`survey_cells`, `inspect_nbt`, `client_metrics`, `get_player_info`), so no mod update is needed. None of them
changes the world; `measure_production` writes session files on disk.

| File | Contents |
| --- | --- |
| `mcp-server/farm_tools.py` | `tools(server)`: tool definitions, scans, farm checks |
| `mcp-server/farm_flow.py` | Pure transport graph built from block states |
| `mcp-server/farm_measure.py` | Server-NBT inventory reads, persisted measurement sessions |
| `tools/test_farm_tools.py` | Offline tests: `py -3 tools/test_farm_tools.py` |

## Integration

In `mcp-server/server.py`, next to the diagnostics registration and before `TOOL_MAP` is built:

```python
import farm_tools
TOOLS.extend(farm_tools.tools(sys.modules[__name__]))
```

It uses these server attributes: `XYZ`, `_schema`, `settle`, `pos_arg`, `mod_tool`, `scan_cells`, `scan_slices`,
`load_mod_config`, `STATE_DIR`, `ModError`, `ToolInput`.

## Tools

All results are compact JSON. Lists that can grow are returned as `{"count": n, "examples": [...]}`.
Boxes (`from`, `to`) are inclusive, at most 131072 cells, and must be fully loaded; otherwise the call fails with `INCOMPLETE`.

### `trace_item_flow`

`{from, to, start, direction?}`; `direction` is `downstream` (default) or `upstream`.

Returns `status` (`TRACED`, or `INCOMPLETE` if a chain leaves the box), `destinations` or `sources` with the path
to each, `locked_links`, `loops`, `item_exits` and `leaves_box`. A path's `quality` is that of its worst link:

| Quality | Meaning |
| --- | --- |
| `open` | Hopper push or pull that is enabled at scan time |
| `conditional` | Dropper or crafter into a container; needs a redstone pulse |
| `estimate` | Ejected item assumed to fall straight down onto a hopper |
| `locked` | Passes a hopper with `enabled=false` (it still accepts pushed items, but neither pushes nor pulls) |

### `check_hopper_network`

`{from, to, seconds?, inventories?}`

Reports `locked` hoppers with adjacent power candidates, `dead_ends` (output faces a non-container, side push into a
composter), `loops`, `collecting_hoppers` (nothing feeds them), `storage_sinks`, `item_exits`, `leaves_box`.
`seconds` (0..30) samples lock state about twice a second. `inventories: true` adds slot use for up to 64 hoppers.
Status: `INCOMPLETE` (links leave the box or requested NBT unreadable), `WARN`, `PASS`.

### `check_farm_conditions`

`{from, to, kind, afk?, output?, mob?, platform?}`

Returns `checks: [{check, status, detail, ...}]` with status `pass`, `warn`, `fail` or `unknown`; the overall status is
`FAIL` > `INCOMPLETE` > `WARN` > `PASS`.

| `kind` | Checks |
| --- | --- |
| `iron` | villager count (3 scare / 5 gossip), beds, scare mob in detection range and its persistence, `last_slept` within 24000 ticks (server NBT), golems within 16 blocks, golem spawn cells within 8/6/8 of each villager and, with `platform`, cells outside the collection floor, villager distance from AFK |
| `hostile` | valid spawn cells for `mob`, block light 0 (overworld), daytime sky light, spawn cells by distance from AFK: <=24, 24-32, 32-128, >128 |
| `collection` | only the two checks below |

Every kind also checks locked hoppers and, with `output`, whether hoppers in the box have a path into that container.
`afk` defaults to the player's position.

### `observe_inventory`

`{positions}` (1..64). Per-position items, `slots_used`, `slots`, `all_slots_occupied`, plus `totals`.
The other half of a double chest is added once. A container that cannot be read has `error` and no counts.

### `measure_production`

`{action, id?, positions?, item?, label?, note?}`

| Action | Effect |
| --- | --- |
| `start` | Baseline reading at `positions`, returns a 12-character `id` |
| `sample` | Appends a reading and returns the report |
| `pause` | Blocks further samples until `resume` |
| `resume` | New baseline in a new segment. The time and changes since the last sample are not counted. Use after emptying chests or being away |
| `status`, `list`, `delete` | Report without reading the world, list sessions, remove one |

Sessions are stored in `<STATE_DIR>/farm_measurements/<id>.json` (atomic replace), survive restarts and hold up to
5000 samples. A sample is recorded only if every container was read, in the same world and dimension, with the same
container blocks; otherwise nothing is written. Rates are computed over intervals inside one segment, per game hour
(72000 ticks of client-observed `game_time`) and per wall-clock hour. Intervals where `game_time` went backwards are excluded.

## Limitations

- **Snapshot of the client's view.** Block states and tracked entities at call time. Server simulation distance,
  mob caps, difficulty, gamerules, Paper/Spigot settings and plugins are not visible. `PASS` does not mean the farm produces.
- **Inventories need the server's debug-query permission** (normally operator). Without it, inventory reads,
  `measure_production` and the villager sleep check report unreadable or unknown.
- **The flow graph is structural.** It does not evaluate item filters, slot fullness, comparator logic or timing, and
  does not model water or ice streams, item velocity, or minecart/hopper-minecart carriers. A farm that delivers by
  water can show "no hopper path" at the water stage.
- **Lock causes are candidates.** Only the six neighbouring blocks are inspected; power through a solid block or
  quasi-connected sources is not traced.
- **Scare range is distance only.** Line of sight is not checked. Entities outside `from`/`to` or not tracked by the
  client are not seen. Beds are counted, not matched to villagers or tested for reachability.
- **Spawn cells are a screen.** Floor validity and collision space come from the client; biome, spawn caps, structure
  rules and spawnable space outside the box are not included. More than 16384 candidate cells returns `unknown`.
- **Vanilla constants are hard-coded** (villager, golem and despawn ranges in `farm_tools.py`) and have been checked
  against offline tests only, not measured in game on this version.
- **No background sampling.** Something must call `sample`. Items that enter and leave between two samples are
  invisible, a full container caps the measured rate, and nested shulker/bundle contents are not counted.
