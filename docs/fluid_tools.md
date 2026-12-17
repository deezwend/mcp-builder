# Fluid and hazard forecast tools

Three read-only MCP tools. Nothing is placed, broken or ticked in the game: the only mod calls are `scan_region` and,
with `mod_protected: true`, `protect_area` with `action: "list"`.

| File | Role |
| --- | --- |
| `mcp-server/fluid_tools.py` | `tools(server)`: schemas, argument checks, scanning, result assembly |
| `mcp-server/fluid_model.py` | Pure model: block classification, scheduled fluid ticks, watertight check |
| `mcp-server/hazard_model.py` | Pure model: gravity chains, support loss, fire reach, growth envelopes |
| `tools/test_fluid_tools.py` | Offline tests: `py -3 -B tools/test_fluid_tools.py` |

## Common input

All three tools take the same region description.

| Field | Meaning |
| --- | --- |
| `from`, `to` | Required. World box, at most 131072 cells. |
| `base` | `world` (default) scans the box. `air` starts from an empty box and needs no game. |
| `palette` + `layers` or `blueprint_file`, `origin` | Optional blueprint laid over the base, unrotated. Must fit in the box. |
| `edits` | `[{pos, state}]`, applied after the blueprint. Use `minecraft:air` to test breaking a block. Max 4096. |
| `protected` | `[{name?, from, to}]`, boxes to report on when a forecast reaches them. Names must be unique. |
| `mod_protected` | Also use zones from the `protect` tool. Only box-shaped zones can be checked; the others are listed in `region.protected_zones_not_checked`. |

Positions are world coordinates. A cell that is unreadable or outside the box is **unknown**, never air.

Choose the box generously. Fluid that reaches unknown space is reported as a leak, so a box that stops at the pool
floor or right at the outer wall gives `INCONCLUSIVE` or edge leaks.

## `check_watertight`

Extra fields: `fluid` (`water` default, or `lava`), `fill` (`[{from, to}]`), `ticks`.

With `fill`, the boxes are treated as filled with source blocks. Without it, the body is the source blocks already
present (plus waterlogged blocks, for water). Every face of the body is checked downward and sideways; the top is open
by design.

`verdict`:

- `TIGHT`: every checked face is sealed by a known block.
- `LEAKS`: at least one face opens onto air, a washable block or flowing fluid of the same kind. See `leak_faces` and `holes`.
- `INCONCLUSIVE`: no certain leak, but `inconclusive_because` is non-empty (unknown faces, uncertain blocks, a wall
  block that may waterlog, water/lava contact, or no fluid body at all).

Also returned: `dry_pockets` (waterloggable blocks inside the fill that need `waterlogged=true`),
`destroyed_by_filling`, `waterlogged_in_contact`, `reactions`, `open_surface_cells`.

If there are protected boxes and a certain or possible leak, `if_it_leaks` holds a flow simulation of the fill for
`ticks` game ticks, with default overworld rules unless the scan says otherwise.

## `simulate_fluid_spread`

Extra fields:

| Field | Default | Meaning |
| --- | --- | --- |
| `sources` | `[]` | `[{pos, fluid}]` hypothetical source blocks at tick 0. A water source in a waterloggable block waterlogs it. |
| `ticks` | 1200 | Horizon in game ticks, 1..72000. |
| `probe` | `[]` | Up to 64 positions whose final level, amount, direction, arrival tick and path are returned. |
| `dimension` | `auto` | `overworld`, `nether`, `end`. `auto` reads the scanned dimension (overworld for `base: air`). |
| `water_source_conversion` | `true` | The infinite-water gamerule. |
| `lava_source_conversion` | `false` | The infinite-lava gamerule. |

Model:

| | Water | Lava, overworld/end | Lava, nether |
| --- | --- | --- | --- |
| Tick delay | 5 | 30 | 10 |
| Level loss per block | 1 | 2 | 1 |
| Reach on a flat floor | 7 | 3 | 7 |
| Search distance for a drop | 4 | 2 | 4 |

Falling fluid spreads sideways at full strength when it lands. Lava touched by water from a side or from above becomes
obsidian (source) or cobblestone (flowing); lava falling into water becomes stone. Flowing water does not enter a dry
waterloggable block. Waterlogged slabs, straight stairs and trapdoors do not emit through the face their shape closes;
waterlogged leaves do not emit at all.

Result:

- `status`: `settled`, `horizon_reached`, `event_limit` (400k ticks processed) or `time_limit` (15 s per run). Only
  `settled` means nothing further would happen inside the box.
- `fluid.<water|lava>`: final `cells`, `sources`, `by_level` (the `level` block state: 0 source, 1..7 flowing, 8 falling), `added`, `drained`.
- `first_new_cells`: the flow front in arrival order, with tick and direction of travel.
- `leaks`: `from`, `outside`, `direction`, `tick`, `path`, and any `protected` box containing the outside cell.
- `protected`: per box, `cells`, `first_tick`, `first_pos`, `fluid`, `path`.
- `destroyed`, `waterlogged`, `hardened`.
- `uncertainty` and `confidence` (below).

A `path` is a list of waypoints: the start, every turn, and the end.

### Confidence

| `confidence` | When |
| --- | --- |
| `high` | None of the notes below applied. It is still a model result. |
| `medium` | `box_edge` (fluid reached unknown space), `boundary_fed` (edge flow assumed fed from outside), `dynamic_blocks` (pistons, sponges, ice ...), or `horizon_reached`. |
| `low` | `uncertain_blocks`, `unreadable_cells`, `event_limit` or `time_limit`. |

Blocks whose reaction to fluid cannot be told from their state (carpets, cobwebs, end rods, flower pots, skulls,
modded blocks) are blocking in the main result. When the flow meets one, the model runs a second time with them open
and returns the difference in `if_uncertain_blocks_pass`, including `additional_leaks` and `additional_protected`.

## `forecast_hazards`

Extra fields: `categories` (subset of `gravity`, `fire`, `growth`, `instability`; default all), `ignite`
(hypothetical flame positions, air or flammable), `fire_generations` (1..128, default 32).

- **gravity**: every falling block that is or becomes unsupported. `cause` is `edit`, `chain` (with `after`, the id of
  the event it follows), `placed_unsupported`, `already_unsupported` or `unknown`. `outcome` is `lands`, `hardens`
  (concrete powder reaching water), `drops_as_item`, `stalactite_falls`, `falls_below_box`, `falls_into_unknown` or
  `unknown_support`.
- **instability**: blocks that pop on their next update (torches, rails, lanterns, signs, doors, beds, plants ...),
  evaluated after the gravity result and followed through dependents (`generation`). `existing` is true when the same
  block already fails in the unedited scan. `distance_based` lists leaves and scaffolding at distance 7.
- **fire**: flammable blocks reachable from existing fire, lava and `ignite`, with BFS `generation`, TNT in reach and
  the path to each protected box. An upper bound, with no time estimate.
- **growth**: where saplings, cane, cactus, bamboo, kelp, hanging and twisting vines, stems, grass, vines, budding
  amethyst and chorus could put new blocks, plus farmland with no water in range. Envelopes, with no time estimate.

## Limits

- This reimplements vanilla Java behaviour from block state strings. It has not been compared against a live server in
  this task, and Bedrock is out of scope.
- Block behaviour is classified by id and properties. Unknown vanilla ids default to solid; a new non-solid block will
  read as a wall until it is added to `fluid_model.WASH_NAMES` or a neighbouring set.
- Collision shapes are approximated. Corner stairs, and partial shapes other than slabs, stairs, trapdoors and leaves,
  are not sealed per face.
- Same-tick update ordering, bubble columns, basalt generation, entities, plugins, region protection, pistons,
  dispensers and sponges are not simulated.
- Fire ignores rain, `doFireTick` and burn probabilities. Growth ignores light, soil rules and `randomTickSpeed`.
- Support rules cover common vanilla blocks and only fire when the support cell is known to be air or fluid, so an
  empty `pops` list is not proof that nothing will break.
- Blueprints are overlaid unrotated, and `scene_id` from `simulate_build` is not accepted.
