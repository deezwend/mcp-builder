"""Finite game-tick model for small circuits. Never dispatches game actions."""
from collections import defaultdict, deque
from architecture import ALL, H, DIR, AIR, add, name, empty, summary
from design import parse_state

PISTONS = {"piston", "sticky_piston"}
GLUE = {"slime_block", "honey_block"}
DIODES = {"comparator", "repeater"}
TORCH = {"redstone_torch", "redstone_wall_torch"}
FIXED = {"obsidian", "crying_obsidian", "bedrock", "reinforced_deepslate", "end_portal_frame",
         "barrier", "chest", "barrel", "furnace", "spawner", "piston_head", "moving_piston"}
WIRE = "redstone_wire"


def kind(n):
    if n.endswith(("_button", "_pressure_plate", "_door", "_trapdoor", "_fence_gate")):
        return True
    return n in PISTONS | DIODES | TORCH | {WIRE, "redstone_block", "lever", "observer", "redstone_lamp"}


def move(grid, pos, direction, pull):
    """Collect the full push set before writing, including lateral adhesion."""
    d = tuple(-v for v in direction) if pull else direction
    start = add(pos, direction, 2 if pull else 1)
    moving, queue = set(), [start]
    while queue:
        p = queue.pop()
        if p in moving or p == pos:
            continue
        if p not in grid:
            return "outside_scan", []
        s = grid[p]
        if empty(s):
            continue
        n = name(s)
        if n in FIXED or n.endswith(("shulker_box", "sign", "_bed")) or parse_state(s)[1].get("extended") == "true":
            return "immovable", []
        if kind(n) and n not in PISTONS and n not in ("redstone_block", "redstone_lamp", "observer"):
            return "unsupported_fragile_block", []
        moving.add(p)
        if len(moving) > 12:
            return "push_limit", []
        dest = add(p, d)
        if dest == pos:
            return "hits_base", []
        queue.append(dest)
        if n in GLUE:
            for v in ALL:
                q = add(p, v)
                if q == pos or q not in grid:
                    continue
                other = name(grid[q])
                if other not in ("glazed_terracotta", "piston_head") and not other.endswith("_glazed_terracotta") and not (
                        other in GLUE and n != other):
                    queue.append(q)
    moved = {add(p, d): grid[p] for p in moving}
    grid.update(dict.fromkeys(moving, AIR))
    grid.update(moved)
    return "ok", sorted(moved)


def simulate(grid, args):
    grid = dict(grid)
    ticks = int(args.get("ticks", 40))
    if not 1 <= ticks <= 400:
        raise ValueError("ticks must be 1..400")
    parts = {p for p, s in grid.items() if kind(name(s))}
    if len(parts) > 512:
        raise ValueError("Max 512 circuit components")
    events = defaultdict(list)
    if len(args.get("inputs", [])) > 512:
        raise ValueError("Max 512 input changes")
    for event in args.get("inputs", []):
        p, t, value = tuple(event["pos"]), int(event["tick"]), int(event["power"])
        if p not in grid or not 0 <= t < ticks or not 0 <= value <= 15:
            raise ValueError("Input outside scan, tick range or power 0..15")
        events[t].append((p, value))
    forced, power, pending, previous, seen = {}, {}, {}, {}, {}
    transitions, motion, warnings = [], [], set()
    state = {p: parse_state(grid[p])[1] for p in parts}
    names = {p: name(grid[p]) for p in parts}
    for p in parts:
        n, prop = names[p], state[p]
        active = prop.get("powered") == "true" or prop.get("lit") == "true" or prop.get("extended") == "true"
        power[p] = int(prop.get("power", 15 if active or n == "redstone_block" else 0))
        if n == "comparator":
            warnings.add("Container analog input must be specified as a power event")
    initial = dict(power)
    for p, n in names.items():
        if n == "observer":
            q = add(p, DIR[state[p].get("facing", "north")])
            previous[p] = grid.get(q), power.get(q)

    def emitted(q, dest):
        n = names.get(q)
        if q in forced:
            return forced[q]
        if n in DIODES or n == "observer":
            if add(q, DIR[state[q].get("facing", "north")], -1) != dest:
                return 0
        elif n not in TORCH and n not in (WIRE, "redstone_block", "lever") and not (
                n and n.endswith(("_button", "_pressure_plate"))):
            return 0
        return power.get(q, 0)

    def schedule(p, when, value):
        if value == power[p]:
            pending.pop(p, None)
        elif p not in pending or pending[p][1] != value:
            pending[p] = when, value

    cycle = None
    for t in range(ticks):
        before = dict(power)
        for p, value in events.get(t, ()):
            power[p] = forced[p] = value
        for p, (due, value) in list(pending.items()):
            if t < due:
                continue
            del pending[p]
            if p in forced:
                continue
            n = names[p]
            if n in PISTONS:
                v = DIR[state[p].get("facing", "north")]
                front = add(p, v)
                if front not in grid:
                    warnings.add("Piston head outside scan")
                    continue
                if not value:
                    if name(grid[front]) == "piston_head":
                        grid[front] = AIR
                    result, moved = move(grid, p, v, True) if n == "sticky_piston" else ("ok", [])
                else:
                    result, moved = move(grid, p, v, False)
                    if result == "ok":
                        grid[front] = "minecraft:piston_head"
                motion.append(dict(tick=t, pos=p, action="extend" if value else "retract", result=result, moved_to=moved))
                if any(kind(name(grid[q])) for q in moved):
                    warnings.add("Moving circuitry requires a new simulation")
                if result != "ok" and value:
                    warnings.add("Blocked piston")
                    continue
            power[p] = value
            if n == "observer" and value:
                pending[p] = t+2, 0

        # Recompute dust from sources, so a disconnected loop cannot sustain itself.
        wires = {p for p in parts if names[p] == WIRE and p not in forced}
        queue = deque()
        for p in wires:
            power[p] = max((emitted(q, p) for q in (add(p, v) for v in ALL) if q not in wires), default=0)
            if power[p]:
                queue.append(p)
        while queue:
            p = queue.popleft()
            for v in H:
                q = add(p, v)
                if q in wires and power[p]-1 > power[q]:
                    power[q] = power[p]-1
                    queue.append(q)
        for p in sorted(parts-forced.keys()):
            n, prop = names[p], state[p]
            v = DIR[prop.get("facing", "north")]
            if n in DIODES:
                back = emitted(add(p, v), p)
                side = max((emitted(add(p, d), p) for d in H if d[0]*v[0]+d[2]*v[2] == 0
                            and (n == "comparator" or names.get(add(p, d)) in DIODES)), default=0)
                if n == "repeater":
                    if side:
                        pending.pop(p, None)
                    else:
                        schedule(p, t+2*int(prop.get("delay", 1)), 15 if back else 0)
                else:
                    result = max(0, back-side) if prop.get("mode") == "subtract" else (back if back >= side else 0)
                    schedule(p, t+2, result)
            elif n == "observer":
                front = add(p, v)
                current = grid.get(front), power.get(front)
                if current != previous.get(p, current) and p not in pending:
                    schedule(p, t+2, 15)
                previous[p] = current
            elif n in TORCH:
                support = add(p, v, -1) if n.endswith("wall_torch") else add(p, DIR["down"])
                powered = emitted(support, p) or any(emitted(q, support) for q in
                    (add(support, d) for d in ALL) if q != p)
                schedule(p, t+2, 0 if powered else 15)
            elif n in PISTONS or n == "redstone_lamp" or n.endswith(("_door", "_trapdoor", "_fence_gate")):
                powered = any(emitted(add(p, d), p) for d in ALL if n not in PISTONS or d != v)
                delay = 4 if n == "redstone_lamp" and not powered else 1
                schedule(p, t+delay, 15 if powered else 0)
        for p in sorted(power):
            if before.get(p, 0) != power[p]:
                transitions.append([t, p, power[p]])
        if t >= max(events, default=0) and pending and cycle is None:
            key = (tuple(sorted(power.items())), tuple(sorted((p, due-t, level) for p, (due, level) in pending.items())),
                   tuple(sorted(previous.items())))
            if key in seen and not motion:
                cycle = t-seen[key]
            seen[key] = t
        if t >= max(events, default=0) and not pending and before == power:
            break
    return dict(ticks_run=t+1, components=len(parts), transitions=summary(transitions, 160),
                state_pos_initial_final=summary([[p, initial.get(p, 0), power[p]] for p in sorted(power)], 128),
                pistons=summary(motion), possible_period_ticks=cycle, pending=len(pending), warnings=sorted(warnings),
                scope="Approximate game ticks. Horizontal dust, direct inputs, static wiring. No quasi-connectivity, "
                      "vertical dust, block update order, burnout, plugin physics or moving circuit recomputation.")

