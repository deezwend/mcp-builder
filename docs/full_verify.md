# verify_block_states and verify_complete

Read-only checks of a finished build against what was planned. Neither tool sends fixes, commands or block changes.
Implementation: `mcp-server/full_verify.py`. Tests: `python -m unittest discover -s tools -p test_full_verify.py`.

## Registering

`full_verify.tools(server)` returns tool definitions in the same shape as `diagnostics.tools(server)`. In `server.py`,
next to the diagnostics registration and before `TOOL_MAP` is built:

```python
import full_verify
TOOLS.extend(full_verify.tools(sys.modules[__name__]))
```

## Status

| status | meaning |
|---|---|
| `PASS` | every requested fact was read and matches |
| `FAIL` | at least one readable fact differs (there may also be unread ones, listed under `incomplete`) |
| `INCOMPLETE` | no verdict: something needed could not be read. Not success. |

A world or dimension change during the run, a running or queued build job, or a mod that does not report world
identity make the whole result `INCOMPLETE`, whatever the comparisons said.

## verify_block_states

```json
{"blueprint_file": "kafe", "from": [100, 64, -20], "rotation": "clockwise_90",
 "strict_empty": true, "unspecified": "default"}
```

| argument | default | |
|---|---|---|
| `blueprint_file` or `blueprint` | required | saved file, or inline `{palette, layers, origin?}` |
| `from` | blueprint `origin` | build origin, as given to `build` |
| `rotation` | `none` | as given to `build`; positions turn locally, palette states through the mod's `rotate_palette` |
| `strict_empty` | `false` | blank cells in the bounding box, including the missing tail of short rows, must be air |
| `unspecified` | `report` | properties the palette does not name (see below) |
| `max_examples` | 30 | cap on listed examples; counts are always complete |

Every property the palette names must be equal. A named property the block does not have is a mismatch.
`unspecified` decides the rest, using the block's default state from `describe_block_type`:

- `ignore`: not looked at.
- `report`: values that are not the default are listed in `unspecified_nondefault` and do not affect the status.
  Connected fences, stair corners and opened doors appear here.
- `default`: a value that is not the default is a `wrong_state` failure. If a default cannot be read, `INCOMPLETE`.

Mismatch kinds: `missing`, `extra`, `wrong_block`, `wrong_state`. `air`, `cave_air` are equal. Block ids are compared
exactly: grass that replaced planned dirt is `wrong_block`.

Result: `status`, `coverage`, `mismatches` (counts by kind), `examples`, `incomplete`, `bounds`, and
`unspecified_nondefault` in report mode. A `?` cell from a blueprint saved over unloaded chunks counts as unknown and
prevents `PASS`.

## verify_complete

All arguments of `verify_block_states`, plus the following. A blueprint is optional if `block_entities` or `entities`
is given (then `from` is required).

```json
{
  "blueprint_file": "dukkan",
  "block_entities": [
    {"pos": [2, 1, 3], "snbt": "{Items:[{Slot:0b,id:\"minecraft:bread\",count:12}]}"},
    {"pos": [4, 1, 3], "nbt": {"Items": []}},
    {"pos": [3, 2, 0], "nbt": {"front_text": {"messages": ["Fırın", "", "", ""]}}, "match": "subset"}
  ],
  "entities": [
    {"type": "block_display", "at": [2.5, 2.0, 0.5], "tolerance": 0.1,
     "display": {"block_state": {"Name": "minecraft:gold_block"}}},
    {"type": "text_display", "at": [3.5, 3.0, -0.2], "count": 1, "tags": ["dukkan"]}
  ],
  "exclusive_entities": ["minecraft:*_display"],
  "tracking_radius": 48
}
```

### Block-entity data

- The blueprint's own `block_entities` are always included; the argument adds more. One expectation per position.
- `pos` is relative to `from` and unrotated, like a blueprint cell.
- Give `snbt` (blueprint format) or `nbt` (JSON). Number types are not compared: `1b`, `1` and `true` are equal.
- `match: "subset"` (default) allows extra keys in the world. `"exact"` does not; `x`, `y`, `z`, `keepPacked` are
  always ignored and `id` is compared only if given.
- A top-level `Items` list is exact in both modes, slot by slot, components included. `count` defaults to 1.
  `Items: []` asserts an empty container. An ungenerated `LootTable` fails an `Items` expectation.

### Entities and displays

- `at` is relative to `from`, unrotated, in continuous coordinates (`0.5` is the middle of cell 0). `yaw` is unrotated
  too and turns with `rotation`.
- `display` is a subset match against the display data the client has. It is compared literally, in the form
  `check_display` shows it; `display.Rotation` is refused on a rotated build (use `yaw`).
- `nbt` (object or SNBT) and `tags` are compared with server NBT. Scoreboard tags are not synced to clients, so they
  cannot be checked any other way.
- `count: n` needs `n` distinct entities. Expectations are assigned to entities by maximum matching, so overlapping
  tolerances do not produce false failures.
- `exclusive_entities`: type patterns. A tracked entity of such a type, positioned inside the blueprint bounds and not
  used by any expectation, is `unexpected_entity`.
- An expected entity that is not found is `missing_entity` only if the area is loaded and within `tracking_radius`
  of the player. Otherwise it is `INCOMPLETE`. Proving that there are no extras needs the whole bounds in range.

### Result

`status`, `incomplete` (run-wide reasons), and `sections.blocks`, `sections.block_data`, `sections.entities`, each with
its own `status` (`PASS`, `FAIL`, `INCOMPLETE` or `NOT_REQUESTED`), counts and examples. `not_requested` names the
sections that say nothing about the world.

## Limits and cost

- Mod calls used: `scan_region`, `rotate_palette`, `describe_block_type`, `build_status`, `inspect_nbt`,
  `get_player_info`. No new mod endpoint is needed.
- Blueprint bounds and the entity search box: at most 4,000,000 cells per call.
- At most 256 NBT queries for block data and 256 for entities, and 512 expected entities. Positions beyond the query
  cap are `INCOMPLETE`. After the first "No NBT reply" (no debug-query permission) no further queries are sent in
  that section.
- Each block-entity expectation costs one single-cell scan and one NBT query.
- Block states and entities come from the client's copy of the world at scan time. Scans are not atomic.
- Nothing without an expectation is examined: `verify_complete` does not discover containers or entities by itself,
  except entities matching `exclusive_entities`.

## PlacementCheck (mod)

The post-build comparison behind `placed_check` keeps its meaning of `checked`, `wrong`, `unloaded` and `examples`, and
the build job still waits only on `wrong`. Among cells that landed it now also reports, only when non-zero:

- `state_differences`, `state_examples`: non-fluid properties that are not the planned state, or a same-material block
  (grass for dirt, oxidized copper).
- `liquid_differences`, `liquid_examples`: the fluid is not the planned one (water in dug-out air, waterlogging lost or
  gained, another level).

A cell can count in both. These are informational: the planned state there includes properties the caller never named.
`server.format_placed` does not print them yet.
