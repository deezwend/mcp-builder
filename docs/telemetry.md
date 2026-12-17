# Server telemetry and redstone recording

Two read-only MCP tools:

| Tool | What it returns |
| --- | --- |
| `server_telemetry` | TPS, MSPT, loaded chunks, scheduled tick and block event queues, natural spawn counts and caps, per dimension |
| `record_redstone` | Tick-by-tick changes at up to 64 positions: block state, received signal, moving-piston contents and progress, piston extend/retract events |

## Where the measurements come from

| You are | `server_telemetry` | `record_redstone` (`source=auto`) | Needs |
| --- | --- | --- | --- |
| Singleplayer, or hosting a LAN world | yes | integrated server | the mod |
| On a NeoForge server with the mod, allowed | yes | remote server | the mod on the server, `allowRemote=true`, operator or permission |
| On a NeoForge server with the mod, not allowed | refused | client samples, with `fallback_reason` | |
| On vanilla, Paper, Spigot, or NeoForge without the mod | unavailable | client samples, with `fallback_reason` | |

`source=server` never falls back. `source=client` never asks the server.

## Setting up a dedicated server

The same `mcpbuilder` jar is the server component. On a dedicated server only `com.mcpbuilder.telemetry` runs; the builder
tools and their HTTP endpoint are client-only.

1. Put the jar in the server's `mods/` folder and start it once.
2. Set `allowRemote = true` in `config/mcpbuilder-telemetry-server.toml`. It is `false` by default.
3. The player needs operator level 2 (gamemaster), or the NeoForge permission node `mcpbuilder.telemetry` from a permission mod.

`maxRecordDistance` (default 256) limits how far in X and Z from the requesting player a recorded position may be.

## Security

- No new socket, port or token. Remote requests are two optional custom payloads on the game connection the player
  has already authenticated. Clients and servers without the mod can still connect to each other.
- Every remote request is checked on the server: rate limit (10 per second per player), `allowRemote`, then permission.
- A remote player records only in their own dimension, within `maxRecordDistance`, and can read only their own recordings.
- Positions in unloaded chunks are refused. Telemetry never loads a chunk and never changes the world.
- The singleplayer host is not subject to `allowRemote`: it reads its own integrated server in-process.

## Using record_redstone

Record what a running clock does:

```json
{"positions": [[10, 64, 20], [12, 64, 20]], "ticks": 100}
```

Record something you trigger yourself:

1. `{"positions": [[10, 64, 20]], "ticks": 60, "wait_seconds": 0}` returns a `recording_id` immediately.
2. Flip the lever (`test_interaction`, a command, or by hand).
3. `{"recording_id": "integrated:...", "wait_seconds": 15}` waits for the result.

`{"recording_id": "...", "cancel": true}` stops early and returns what was seen. A finished result is delivered once.

### Reading the result

Changes are grouped by position. Each change has `t` and `phase`:

- `t` = N: seen during, or at the end of, the Nth recorded tick. `initial` is the state before tick 1.
- `phase: end` = state at the end of a level tick.
- `phase: update` = state when that cell sent a neighbour notification, in the middle of a tick.
- `phase: piston` = state right after a piston within 13 blocks started to extend or retract.
- `phase: frozen` = a change while `/tick freeze` was on. Frozen ticks do not count toward `ticks`.

`signal` is the strongest signal the position receives from its neighbours (`getBestNeighborSignal`), or `-1` if that could not be
read without touching an unloaded chunk. A dust line's own power level is in its `state` (`power=...`).
`signal_on_at` lists the ticks where `signal` went from 0 to on; `period_ticks` appears after three or more evenly spaced ones.

## Using server_telemetry

No arguments. Main fields:

- `tick.tps_measured`: tick rate over the last 100 ticks or fewer (`tps_window_ticks`, `tps_window_s`); `tick.target_tps` is what `/tick rate` asks for.
- `tick.mspt`: `avg`, `p50`, `p95`, `max` in milliseconds over the server's own history of up to 100 ticks.
- `dimensions[].chunks`: `loaded`, `block_ticking`, `forced`.
- `dimensions[].tick_queues`: `block_ticks`, `fluid_ticks`, `block_events` currently queued.
- `dimensions[].mob_spawning.categories.<category>`: `count` and `global_cap` as of the last natural spawn pass.

`warnings` is added for a paused or frozen game, low TPS, a p95 over the tick budget, and categories at their global cap.

## Limits

- 64 positions, 1200 ticks, one running recording per player, 8 unread recordings per side, unread results expire after 10 minutes.
- 4000 events per recording (1500 remote). Beyond that `dropped_events` counts what was left out.
- One call waits at most 45 seconds. A longer or lagging recording returns `status: running` and a `recording_id`.
- `status: incomplete` means it was cancelled, the client left the world, or a position was unloaded while recording.

## What this cannot tell you

- **Not a complete intra-tick trace.** Between end-of-tick samples, a change is seen only if the cell fires NeoForge's
  neighbour-notify event or a nearby piston fires its event. Shape-only updates and updates that bypass that event
  (some vanilla paths call the neighbour updater directly) can hide a same-tick state. No update-order or cause information is recorded.
- **Client samples are weak evidence.** The client sees what the server chose to send, merged per client tick. Short pulses can
  be missing entirely and timings are not server timings.
- **A paused game does not tick.** In singleplayer, opening the pause menu (or losing window focus with pause-on-lost-focus on)
  stops a recording from advancing. Right after a pause, `tps_measured` includes the paused time.
- **Spawn caps are the global ones.** The per-player local cap, caps changed by other mods' spawn logic, and whether a particular
  mob can spawn at a particular spot are not reported. Counts are from the last spawn pass, not live.
- **`block_events` is read by reflection** from a private field. On a Minecraft version where that field changes, the value is
  replaced by `block_events_unsupported`.
- **No profiling.** MSPT says that ticks are slow, not which block, entity or mod makes them slow.
- **NeoForge 26.3 only.** There is no Paper or Spigot plugin.

## Tests

`python tools/test_telemetry_tools.py` runs offline: argument validation, result grouping, signal summaries, warnings, and
source checks (remote off by default, no listener classes, no client imports in the common package).

## Code

- `mod/src/main/java/com/mcpbuilder/telemetry/`: side-neutral recorder, server measurements, payloads, config, second `@Mod` entry point.
- `mod/src/main/java/com/mcpbuilder/tools/TelemetryTools.java`: the two mod tools and client-side sampling.
- `mcp-server/telemetry_tools.py`: the two tools as the MCP server exposes them.
