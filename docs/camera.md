# Camera tools

Screenshots from camera positions that have nothing to do with where the player stands.

## How it works

The mod attaches the game's view to a `Marker` entity that is never added to the world, waits for the view to
draw, reads back the frame after the level pass (before hand, HUD, chat and menus) and attaches the view to the
player again. The player is not teleported. Minecraft only sends movement packets while the camera entity is the
player, so nothing about the camera reaches the server.

| File | Role |
| --- | --- |
| `mod/.../client/CameraSession.java` | Client state machine: candidate choice, settling, capture, restore |
| `mod/.../tools/CameraTools.java` | Mod tool `camera_session`: argument parsing and the MCP answer |
| `mcp-server/camera_tools.py` | The four model-facing tools: camera placement and contact sheets |
| `tools/test_camera_tools.py` | Offline tests |

## Integration

1. `BuilderTools.create()`, next to `Diagnostics.register(tools);`:

   ```java
   CameraTools.register(tools);
   ```

   This also installs the event listeners. `McpBuilder` needs no change.

2. `mcp-server/server.py`, next to the diagnostics line and before `TOOL_MAP` is built:

   ```python
   import camera_tools
   TOOLS.extend(camera_tools.tools(sys.modules[__name__]))
   ```

`tools/sync_server.py` already copies every `.py` in `mcp-server/`.

## Tools

All four accept `time` or `times`, `fov` (vertical degrees, 10..110) and `wait_ticks` (10..200, default 30).
`time` is `sunrise`, `morning`, `day`, `noon`, `sunset`, `night`, `midnight` or ticks 0..23999. `times` takes up to
four and photographs every view once per time. One call takes at most 24 pictures.

Several pictures come back as one labelled contact sheet (separate images if Pillow is missing), preceded by a JSON
report with one row per requested picture.

### camera_capture

```json
{"pos": [120.5, 80, -44.5], "look_at": [140, 70, -20], "times": ["day", "night"]}
```

`pos` plus either `look_at` or `yaw`/`pitch`. `eye_level: true` moves the camera to 1.62 above the first floor found
within 48 blocks below `pos`. `max_width` defaults to 1024.

### capture_orbit

```json
{"from": [100, 64, -60], "to": [140, 95, -20], "views": 6, "top": true}
```

Cameras around the box at `elevation_deg` (default 25), starting at compass bearing `start_deg` (0 = north). The
distance fits the box's bounding sphere unless `distance` is given. A blocked view falls back to closer or higher
positions. With `eye_level: true` the cameras stand on the ground around the box; `from.y` should be about ground level.

### capture_rooms

```json
{"from": [100, 64, -60], "to": [130, 75, -30], "views_per_room": 2}
{"rooms": [{"name": "kitchen", "from": [104, 65, -52], "to": [111, 68, -45]}]}
```

Either a box around the building, in which rooms are detected with the same code as `analyze_rooms` (box of at most
131072 cells, largest `max_rooms` rooms), or the interior air box of each room. Cameras start in opposite corners and
move towards the middle if the corner is inside furniture.

### capture_detail

```json
{"pos": [112, 66, -48], "faces": ["north", "up"]}
```

One block or a box up to 32 blocks on a side. Without `faces` the four diagonals are tried. A view with no clear sight
line is skipped, unless `allow_occluded: true`.

## Mod tool: camera_session

The primitive underneath. One call is one detach and one restore.

```json
{"max_width": 640, "shots": [{
  "label": "front",
  "candidates": [[10.5, 80, 3.5], [10.5, 92, 8.5]],
  "look_at": [10, 70, 30],
  "target": [[0, 64, 20], [20, 80, 40]],
  "require_clear": false,
  "eye_level": false,
  "fov": 60,
  "time": "sunset",
  "wait_ticks": 30
}]}
```

* 1..12 shots. Each has `pos` or 1..24 `candidates`, and `look_at` or `yaw`/`pitch`.
* The first candidate that is loaded, not inside a collision shape and (if `target` is given) sees the target is used.
  With `require_clear` a shot without such a candidate is skipped; otherwise the best remaining one is used with a warning.
* `max_width` 128..1920, default 640.

Answer: one text block with JSON, then one PNG per successful shot.

```json
{"restored": true, "dimension": "minecraft:overworld", "player_pos": [...], "player_moved": 0.0,
 "requested": 2, "captured": 1,
 "shots": [
   {"label": "front", "status": "ok", "image": 0, "pos": [...], "yaw": 0.0, "pitch": 14.3, "candidate": 1, "width": 640, "height": 360},
   {"label": "back", "status": "skipped", "reason": "no candidate position has a clear view of the target"}
 ]}
```

`status` is `ok`, `skipped`, `failed` or `aborted`. `aborted` at the top level holds the reason a session ended early.
`player_moved` is measured, so water, gravity or a server teleport during the capture show up in it.

Possible `warnings` on a shot: `camera_inside_block`, `target_occluded`, `camera_position_off`,
`sections_still_compiling`, `time_unsupported_in_dimension`, `weather_active`.

## Safety

* One session at a time. A second call is refused.
* Refused if the player is dead or the view is already on another entity (spectating, or a running
  `take_screenshot` with a free camera).
* Ends at once, keeping the pictures already taken, when the player takes damage or dies, the world, dimension or
  player object changes, the player disconnects, something else takes the camera, or the deadline passes
  (10 s plus `wait_ticks`/20 + 8 s per shot, capped at 170 s).
* A caller that stops waiting ends its session too.
* Every ending restores the camera entity, the perspective (F5 state) and the client clock. A client tick listener
  takes the view back if it is ever found on a session marker with no session running.
* Attack, use and pick-block are cancelled while a session runs, because the crosshair moves with the camera.

## Day/night

Only this client's copy of the overworld clock is changed, and only while a shot with `time` is being taken. A time
packet from the server during the capture is recorded as the new real time and the override is applied again; the real
clock is put back afterwards. Weather is not changed.

## Limits

* Only chunks the server has sent to this client can appear. The server sends them around the **player**, so a camera
  far from the player sees void or gets skipped as unloaded. Entities outside the client's tracking range are missing.
* The picture has the game window's aspect ratio and at most its resolution. A minimised window renders nothing and
  the session times out.
* The view is away for at least `wait_ticks` per shot (default 30 ticks = 1.5 s, doubled for the first shot) plus up to
  5 s while chunk sections compile. The player cannot walk or interact during that time, and the user sees the camera
  moving on their screen.
* While a session runs, other view-based tools (`take_screenshot` without a camera, `look_target`, `test_interaction`)
  see the camera's view.
* The line-of-sight test is one ray to `look_at`. It does not know about entities, leaves in front of part of a build,
  or anything off the centre line. `eye_level` takes the first surface below the start point, which can be a tree canopy.
* `time` has no effect outside dimensions that use the overworld clock. Night pictures show what the client would
  render, including the user's brightness setting and any shaders.
* Room detection has the limits of `analyze_rooms`: an estimate from walkable floor and walls.
