# Room tools

Four read-only tools in `mcp-server/room_tools.py`. They read one complete block scan (or a `simulate_build` scene) and never place, break or interact with anything. The only mod call they make is `scan_region`.

## Integration

`server.py`, next to the diagnostics registration and before `TOOL_MAP` is built:

```python
import room_tools
...
TOOLS.extend(diagnostics.tools(sys.modules[__name__]))
TOOLS.extend(room_tools.tools(sys.modules[__name__]))
TOOL_MAP = {t["name"]: t for t in TOOLS}
```

For `scene_id` support, one line in `diagnostics.tools()` directly after `d = Diagnostics(server)`:

```python
    server.PLAN_SCENES = d.scenes
```

Without that line the tools work with `from`/`to` and reject `scene_id` with a clear error. A mapping can also be passed directly: `room_tools.tools(server, scenes=mapping)`.

## Input common to all four

Either `from` + `to` (world `[x,y,z]` corners, at most 131072 cells) or `scene_id` from `simulate_build`, not both. Include the floor, the roof and at least one or two cells of exterior on every side: room detection treats a floor region touching the x/z edge of the box as outdoors. A scan with unreadable cells is rejected as `INCOMPLETE` before any check runs.

## Output common to all four

JSON with `status`, three finding groups and tool-specific fields.

| Group | Meaning |
|---|---|
| `hard_failures` | The scanned block states break a game mechanic, or a check the caller marked as required failed. |
| `advisories` | Design heuristics, and shapes that block names cannot settle. Never makes the status `FAIL`. |
| `unverified` | The answer needs cells outside the scan, or information a scan does not carry. |

Each group is `{count, by_code, examples}`; `examples` holds up to 40 rows of `{code, pos, message, ...}`.

`status`: `FAIL` if there is any hard failure, else `INCOMPLETE` if anything is unverified, else `WARN` if there is any advisory, else `PASS`.

## `check_functionality`

Arguments: `start` (feet cell to walk from), `targets` (only check these cells; a cell without a usable block fails), `kinds` (subset of `chest`, `ender_chest`, `barrel`, `shulker`, `bed`, `door`, `fence_gate`, `enchanting`, `station`), `min_enchant_power` (0..15), `reach` (default 4.5).

| Object | Hard | Advisory |
|---|---|---|
| Chest, trapped, copper, ender | `chest_lid_blocked`: full opaque block above either half | `chest_half_unpaired` |
| Barrel | access only; a block above is fine | |
| Shulker box | `shulker_lid_blocked`: full block, stairs or the near-side slab in the opening direction | `shulker_lid_uncertain` for other partial shapes |
| Bed | `bed_incomplete`, `bed_obstructed` (suffocating block above either half), `bed_explodes` (Nether, End) | `bed_no_wakeup_space` |
| Door | `door_incomplete`, `door_unsupported`, `passage_blocked` | `passage_partial`, `passage_step_up`, `iron_door_no_activator` |
| Fence gate | `passage_blocked` | `passage_partial` |
| Stations | `note_block_muted`, `anvil_will_fall` | `campfire_unlit`, `hopper_disabled` |
| Enchanting table | `enchanting_power_below_required`, only with `min_enchant_power` | `enchanting_power_low`, `bookshelf_blocked` |
| All of the above | `no_use_position`: no standing cell sees it within reach; `unreachable`: use positions exist but none is walkable from `start` | |

Without `start` the result says `route: "not checked; pass start"`. A missing route is only a hard failure if it cannot leave and re-enter the scan; otherwise it is `route_clipped`, or `route_needs_redstone` when there is an iron door.

## `analyze_room_layout`

No extra arguments. Returns `rooms` with bounds, free cells, doors, adjacent rooms, exterior doors, beds, furniture share and chokepoint count.

- Hard: `sealed_area` (4 or more roofed floor cells, no door and no walkable way out), `passage_blocked`.
- Advisory: `dead_pocket`, `circulation_chokepoint` (articulation cells of the room's free floor), `room_crowded` (>45% furniture), `room_unfurnished`, `privacy_through_room` (a bedroom linking two or more rooms), `privacy_exterior_door`.
- Unverified: `no_rooms_detected`, `room_exit_unscanned`.

## `check_sightlines`

Arguments:

- `checks`: up to 128 of `{eye, target, expect, required, name}`. `eye` is the viewer's feet cell (eyes at +1.62), `target` a block cell, `expect` is `visible` (default) or `hidden`, `required` defaults to `true`.
- `windows` (default on): for each glazed cell that borders a detected room, the outward view depth up to `view_depth` (default 6).
- `privacy` (default on): whether each bed head is visible through its own room's glazing from points 1..4 cells outside.

Findings: a mismatched check is `sightline_expectation`, hard if `required` and advisory otherwise. A ray that only crosses partial blocks (slabs, stairs, doors, leaves, furniture) is `sightline_partial`, always advisory. Also `window_view_blocked` and `privacy_bed_visible` (advisory), `sightline_unscanned` and `window_view_clipped` (unverified).

## `analyze_furniture`

Arguments: `focus` (cell the seats should look at), `max_run` (longest acceptable line of one furniture type, default 4).

Seats are recognised as: bottom slab with a door back and shelf arms or a cushion, bottom slab with a cushion, and bottom stairs with a cushion or a table within two cells. Tables are scaffolding, or a fence/wall topped with carpet, a pressure plate or a slab.

- Hard: `furniture_blocks_door` (a solid piece in the cell in front of or behind a door).
- Advisory: `chair_back_orientation`, `chair_faces_wall`, `chair_faces_away_from_table`, `chair_no_standing_space`, `front_blocked`, `bed_head_floating`, `circulation_squeeze`, `furniture_blocks_window`, `repetitive_run`, `repetitive_room`, `focus_blocked`, `focus_behind_seat`, `focus_no_seats`.
- Unverified: `front_unscanned`, `chair_access_unscanned`, `focus_unscanned`.

Bookshelves are exempt from the repetition findings.

## Limits

- Classification is by block id and state. Real collision and outline shapes are not read; unrecognised blocks count as solid for walking and opaque for sight. Modded blocks can therefore be misjudged in either direction.
- Walking is a voxel model: level steps, one-block jumps, drops of up to three, ladders, scaffolding and hand-openable doors. No crawling, swimming, parkour, trapdoor tricks or elytra. A one-way drop into an area from outside the scan is not considered. Use `walk` to confirm a route in game.
- Sight is one ray per aim point through block cells. No sub-block geometry, entities, display entities, light level or fog. A ray through an exact edge or corner passes between diagonal blocks.
- Entities are used only to find cushions. A cat on a chest, item frames, armour stands and `block_display` furniture are not evaluated.
- Plugins, land protection, container locks and container contents are invisible to a block scan.
- Rooms are roofed floor regions split at doors and at furniture. A doorless archway merges two rooms into one; a gap behind furniture becomes its own region.
- Access is tested for the first 512 usable objects (`access_limit` beyond that). On a 128k-cell scan with 256 barrels and `start`, `check_functionality` took about 13 s and the other three 1-2 s each on the development machine.

## Tests

```
python tools/test_room_tools.py
```

98 offline tests, about 3 s. No game or network needed; the handler tests fail if a tool makes any mod call other than `scan_region`.
