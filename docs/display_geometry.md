# Display geometry checks

Code: `mcp-server/display_geometry.py`. Tests (offline): `python tools/test_display_geometry.py`.

All three tools are read-only. They only call the mod's `scan_region` (with `display_data: true` when entities are
needed), so no mod change is required beyond a mod version that already returns display NBT.

## How a display is placed

```
world = pos + Orientation(yaw, pitch) * Translate(t) * L * Scale(s) * R * model_point
```

`L` and `R` are `left_rotation` and `right_rotation`. Quaternion, axis-angle and row-major 4x4 forms of
`transformation` are accepted. Each model part is kept as a parallelepiped, so overlap tests use the rotated and
scaled box itself and not its world AABB. `min`/`max` in the output are the world AABB, for reading.

## `check_display_geometry`

| Argument | Default | Meaning |
|---|---|---|
| `from`, `to` | required | Box of display anchors, at most 32768 cells |
| `tag` | none | Only displays with this scoreboard tag |
| `tolerance` | `0.01` | Distance or depth still counted as touching (0..0.25) |
| `zfight_epsilon` | `0.002` | Max offset of same-facing overlapping faces (0..0.05) |
| `gap_max` | `0.25` | Largest separation reported as a gap (0..2) |

Returns `displays`, `kinds`, `bounds`, `penetrations`, `contacts`, `gaps`, `z_fighting`, `visibility_risks`,
`model_limits`, `scope`, and `incomplete` when more than 256 displays matched. Lists are
`{"count": n, "examples": [...]}`; every pair finding carries `confidence`.

Visibility risks: empty block/item/text, zero or tiny scale, negative determinant, non-unit quaternion,
`view_range <= 0`, fully dark brightness override, `text_opacity` below the render cutoff, `see_through`,
non-fixed billboard, culling box smaller than the model, invalid/non-finite transform, missing display data.

## `check_visual_contact`

Same arguments plus `pad` (integer 0..8, default 2): blocks are read from the box grown by `pad`. The grown box must
also fit in 32768 cells.

Each display gets one `status`:

| Status | Meaning |
|---|---|
| `buried` | Every sample point is inside opaque blocks with an exactly known model |
| `possibly_buried` | Same, but at least partly inside blocks whose model is assumed |
| `penetrating` | Overlaps a block model by more than `tolerance` (`depth`) |
| `touching` | Within `tolerance` of a block model |
| `gap` | Nearest block model is farther than `tolerance`, within `gap_max` (`distance`) |
| `touching_display` | No block within `gap_max`, but it touches another display |
| `floating` | No block within `gap_max`, no touching display, neighbourhood fully read |
| `orientation_dependent` | Non-fixed billboard, not tested |
| `unknown` | No display data, invalid transform, too large, or neighbourhood not fully read |

`z_fighting` on a row names the block whose exposed face is coplanar with a face of the display. Faces covered by a
neighbouring opaque full cube are ignored. `display_z_fighting` holds display-to-display hits.

A status is a measurement, not a verdict: embedded trim penetrates on purpose and wall text has a deliberate
0.03 clearance.

## `check_geometry` additions

Arguments and the four existing fields (`mirror_differences`, `isolated_in_box`, `possible_single_gaps`, `scope`) are
unchanged. New fields:

- `state_mirror_differences`: pairs with the same block ID whose properties are not each other's reflection. Gives
  `expected`, `actual` and `properties: {name: [expected, actual]}`.
- `center_plane_asymmetries`: blocks on the middle plane (odd width) that are not their own reflection.
- `display_mirror`: `{plane, tracked, matched, unmatched, unknown}`. A match needs the same kind, content and
  billboard mode, reflected corners within 0.03 (plus one font pixel for text) and, for text, the reflected front.
- `state_scope`: what was compared.

Reflection rules (`axis=x` swaps east/west, `axis=z` swaps north/south):

| Property | Rule |
|---|---|
| `facing`, `horizontal_facing`, `orientation` | direction words swapped |
| `north`/`south`/`east`/`west` | keys swapped (fences, panes, walls, redstone) |
| stair `shape` | `inner_left` <-> `inner_right`, `outer_left` <-> `outer_right` |
| rail `shape` | direction words swapped, then canonicalised |
| `hinge`, `side_chain`, chest `type` | `left` <-> `right` |
| `rotation` | x: `16 - r`, z: `8 - r` (mod 16) |
| `axis`, `half`, slab `type`, `face` | invariant |

`age`, `distance`, `lit`, `moisture`, `occupied`, `power`, `powered`, `stage`, `triggered` are ignored.

## Model limits

- **exact**: known full cubes, slabs, straight stairs, trapdoors, carpets, pressure plates, snow layers. Resource packs
  and transparent texels inside a face are not modelled. Name-based: a modded `*_block` that is not a cube would be
  misread as one.
- **assumed**: all other block models are the unit cube, including fences, panes, walls, lanterns and corner stairs.
- **estimated**: items use a conservative box per `item_display` context (the baked item model is unavailable); text
  uses approximate default-font glyph widths and word wrapping.
- Non-fixed billboards get an envelope only and are excluded from pair and contact tests.
- Gap distances are separating-axis lower bounds and can read short near edges and corners.
- Burial is sampled (5x5x5 per box part, 5x5 on text).
- Only displays whose anchor the client tracks inside the box are seen. A large display anchored outside and reaching
  in is missed, and so is anything beyond entity tracking range.
- Texture orientation is not compared by `display_mirror`. Properties whose reflection has no block state (for example
  the quadrant layout of `pink_petals`) can be reported or missed.
- Interpolation, shaders, depth-buffer precision and camera occlusion are not simulated. Confirm with a screenshot.
