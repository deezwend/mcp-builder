# Traversal and undo inspection

Three tools:

| Tool | Changes anything? |
| --- | --- |
| `test_traversal` | Nothing by default. With `execute=true` it walks the real player. |
| `preview_undo` | Never. |
| `undo_conflict_report` | Never. |

## test_traversal

```json
{"waypoints": [[120, 64, -40], [120, 64, -32], [126, 65, -32]], "allow_jump": true}
```

Waypoints are feet positions. The player turns toward each one in order and holds W. There is no path finding, no
detour and no door opening: put a waypoint at every corner. Use `check_walkability` for "is there any way at all";
use this for "does this exact way work".

| Argument | Default | Range |
| --- | --- | --- |
| `waypoints` | required | 1..32 points, 24 blocks per leg, 128 in total, 64 from the player |
| `execute` | `false` | must be a JSON boolean |
| `allow_jump` | `false` | full-block steps up |
| `max_drop` | `1` | 0..3 blocks |
| `timeout_seconds` | path length / 3 + 5, at most 60 | 1..60 |
| `stuck_seconds` | `2` | 1..10 |
| `hostile_radius` | `6` | 0..32, 0 switches the check off |

### Dry run

Probes every leg against the loaded world with real collision shapes (a closed door is a wall) and returns:

- `path_ok`, and per leg `ok` or `problem {reason, block, pos, after_blocks}`
- `execute_blockers`: what would currently keep `execute=true` from starting (open screen, key held, player flying,
  hostile nearby, build job running, actions switched off, tick hook not wired)

Problem reasons: `blocked`, `needs_jump`, `drop`, `hazard`, `fluid`, `trigger` (pressure plate, tripwire, portal,
sculk sensor, turtle egg), `slippery`, `unloaded`, `wrong_level`.

### execute=true

`status` is `refused` (nothing was touched; see `legs` and `execute_blockers`), `completed` or `stopped`. A stopped
run has a `reason`, a `detail` and the position in `stuck_at` or `stopped_at`:

| `reason` | When |
| --- | --- |
| `user_input` | any movement key, attack, use, drop, swap, pick block, hotbar change, the view turning, any screen opening |
| `risk` | damage, fire, fluid, hostile in range, falling, teleport or knockback, pushed off the line, a drop or hazard within the next 0.9 blocks |
| `stuck` | an obstacle within the next 0.9 blocks, or no progress for `stuck_seconds`; `blocker` names the block when one is found |
| `wrong_level` | arrived at the waypoint's x/z on another floor |
| `world_changed` | dimension or server change, respawn, or any block the path check read has changed or unloaded |
| `timeout` | tick limit, wall clock limit, or the player was not ticked for 2 s |
| `error` | an exception in the controller |

A run is never retried or resumed.

How the controls work: for the length of the run `LocalPlayer.input` is a wrapper around the player's own
`KeyboardInput`. The wrapper reads the real keyboard first on every tick and only substitutes "forward" (and, when
allowed, "jump") if nothing is pressed. Key bindings are never pressed. On every exit the original input object is put
back (`controls_restored`), and the view is turned back to where it was unless the run ended because of user input
(`view_restored`).

Cancelling: the user touches any movement key or the mouse, or presses Esc. There is no cancel argument; the stdio
server handles one call at a time, so it could not arrive during a run.

Notes:

- The game window does not need focus, but an open screen stops the run. With "pause on lost focus" on (F3+P), Minecraft
  opens the pause menu as soon as the user switches to their terminal.
- Only the client's view is measured. Server anti-cheat, lag correction and unloaded entities can end a run that the
  dry run called fine.
- While a run is going, a block changing anywhere the path check looked ends it. Opening a door next to the path counts.

## preview_undo

Same selection arguments as `undo` (`steps` or `id`, `changed`), plus `max_listed`. Returns `would_refuse` and per entry
the blocks undo would change, the ones already as before, the ones it would leave, counts per finding, example cells
(`now`, `placed`, `changed_since`, `undo_sets`) and the number of entities it would remove or send back.

## undo_conflict_report

Same arguments plus `server_nbt` (default `true`: read-only debug query for up to 32 containers, needs operator
permission; without an answer they are reported as unknown). `risks` is sorted worst first, each with `kind`,
`severity`, `count` and `examples`.

| Severity | Kinds |
| --- | --- |
| `blocking` | `changed_by_others` (with `changed=refuse`), `container_with_items` |
| `data_loss` | `block_data_destroyed`, `block_data_overwritten`, `changed_by_others` (with `changed=overwrite`), `created_entity_in_use`, `attached_entity_may_drop`, `player_would_be_buried` |
| `overwrite` | `same_block_state_changed`, `previous_block_state_changed`, `same_material_changed`, `replaceable_since`, `entity_would_be_buried` |
| `unknown` | `unloaded`, `no_placed_record`, `container_contents_unknown`, `created_entity_not_tracked`, `moved_entity_not_tracked`, `moved_entity_target_unloaded` |
| `info` | `removed_since`, `block_data_restored`, `empty_container`, `container_as_placed`, `created_entity_removed`, `moved_entity_returns`, `merged_summons`, `changed_by_others` (with `changed=keep`) |

Undo checks containers before replaying stored data even when the block already has the original state. A state-only change can preserve items until a later step, so the first inventory reset at each position is checked.

Both reports describe loaded blocks and tracked entities at the moment of the call. An empty report is not a promise
about chunks or entities the client cannot see.

## Code and tests

- `mod/src/main/java/com/mcpbuilder/walk/StraightWalk.java`, `TraversalRun.java`: probe and stop rules, no game dependencies
- `mod/src/main/java/com/mcpbuilder/client/TraversalDriver.java`: input wrapper
- `mod/src/main/java/com/mcpbuilder/world/TraversalGrid.java`, `UndoInspector.java`
- `mod/src/main/java/com/mcpbuilder/tools/TraversalTools.java`: tool registration
- `mcp-server/traversal_tools.py`: stdio server tools
- Tests: `python tools/test_traversal_tools.py`; Java checks in `mod/src/harness/java/TraversalChecks.java` (`gradlew harness`)
