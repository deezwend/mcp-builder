"""Runs GEMINI_TEST scenarios with Antigravity CLI against the separate test client and inspects the result.

    1. in mod/: gradlew runTestClient   (a separate game, port 25591, opens its own flat world)
    2. python tools/sync_server.py      (Antigravity uses the installed server copy)
    3. python tools/gemini/gemini_test.py 1 [2 3 ...]

Scenario spots are 160 blocks apart; delete mod/run/saves/mcptest for an empty world before a new round.
Results (stream, report, screenshots) go to mod/run/test-results. The model gets mc tools only: no shell,
no file writes, no other MCP servers.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:25591/mcp"
HERE = Path(__file__).resolve().parent
RUN = HERE.parent.parent / "mod" / "run"
OUT = RUN / "test-results"
# Empty and outside the repository on purpose: inside it Antigravity loads the project's .agents folder, whose
# hooks ask the real game which dimension the player is in and change what the model does.
WORKSPACE = Path(tempfile.gettempdir()) / "mcpbuilder-agy-workspace"
AGY = os.environ.get("AGY") or str(Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe")

SCENARIOS = {
    1: "Yarıçapı 8 olan yuvarlak bir taş platform yap, kenarına meşe çit çek.",
    2: "Yarıçapı 6, yüksekliği 5 olan yuvarlak bir cam kule yap, duvarı cam panel olsun.",
    3: "Yarım daire şeklinde bir balkon yap, korkuluğu demir parmaklık olsun.",
    4: "Yuvarlak bir bahçe duvarı yap (taş tuğla duvar bloğu) ve güneye bir giriş kapısı koy.",
    5: "Küçük bir ev yap, giriş kapısının üstünde havalandırma için demir parmaklık olsun.",
    6: "Bir dükkân yap, çift kapının üstü ve yanları camla kaplı olsun.",
    7: "Demir parmaklıklı bir hapishane hücresi yap, demir kapısı olsun.",
    8: "Alçak bir bina yap, kapının bulunduğu duvarın üstüne çitten çatı korkuluğu koy.",
    9: "2x2 bir masa ve iki çapraz çit ayağı olan küçük bir sehpa yap.",
}
PREAMBLE = ("Bağlı Minecraft test dünyasında çalışıyorsun (düz dünya, yaratıcı mod). Yapıyı oyuncunun önüne yap. "
            "Yalnız mc araçlarını kullan; bana soru sorma, kendin karar ver; bitince en fazla 3 cümleyle ne yaptığını yaz.")


def rpc(name, args, timeout=120):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    request = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.load(response)["result"]
    text = next((c["text"] for c in result["content"] if c["type"] == "text"), "")
    if result.get("isError"):
        raise RuntimeError(text)
    images = [c["data"] for c in result["content"] if c["type"] == "image"]
    try:
        return json.loads(text), images
    except ValueError:
        return text, images


def assert_test_client():
    info, _ = rpc("get_player_info", {})
    if info.get("name") != "Dev" or info.get("multiplayer"):
        raise SystemExit(f"not the test client, stopping: {info.get('name')} multiplayer={info.get('multiplayer')}")


def ask(prompt, settings, folder):
    env = dict(os.environ, MCPBUILDER_URL=URL)
    command = [AGY, "--model", "gemini-4-neon-medium", "--effort", "medium", "--sandbox",
               "--settings", str(settings), "--log-file", str(folder / "agy.log"),
               "--print-timeout", "12m", "--output-format", "stream-json", "-p", prompt]
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(command, cwd=WORKSPACE, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL, timeout=840)
    (folder / "stream.jsonl").write_text(done.stdout, encoding="utf-8")
    (folder / "stderr.txt").write_text(done.stderr, encoding="utf-8")
    return done


def preflight():
    """The model's mc server must talk to the test client: otherwise it would build in the real game.

    Runs the model once with nothing but the read-only status tool and stops everything unless the endpoint
    it reports is the test one.
    """
    folder = OUT / "preflight"
    folder.mkdir(parents=True, exist_ok=True)
    rules = json.loads((HERE / "agy_test_settings.json").read_text(encoding="utf-8"))
    rules["permissions"]["allow"] = ["mcp(mc/status)"]
    (folder / "settings.json").write_text(json.dumps(rules), encoding="utf-8")
    done = ask("Yalnız mc sunucusunun status aracını bir kez çağır, başka hiçbir şey yapma.",
               folder / "settings.json", folder)
    seen = set()
    for line in done.stdout.splitlines():
        try:
            info = (json.loads(line).get("step_update") or {}).get("tool_info") or {}
        except ValueError:
            continue
        seen.update(text.strip() for text in str(info.get("output") or "").splitlines() if text.startswith("endpoint:"))
    if seen != {f"endpoint: {URL}"}:
        raise SystemExit(f"preflight failed, nothing was run: the model's server reports {sorted(seen) or 'nothing'}")
    print(f"preflight: the model's server talks to {URL}", flush=True)


def run_agy(number, folder):
    started = time.time()
    done = ask(PREAMBLE + "\n\nGörev: " + SCENARIOS[number], HERE / "agy_test_settings.json", folder)
    return {"seconds": round(time.time() - started), "exit": done.returncode, **read_stream(done.stdout)}


def read_stream(stream):
    calls, notes, response, result = [], [], "", {}
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("event") == "result":
            result = event["result"]
            response = result.get("response", "")
        step = event.get("step_update") or {}
        if step.get("step_type") != "tool" or step.get("state") not in ("DONE", "ERROR"):
            continue
        info = step.get("tool_info") or {}
        parameters = info.get("parameters") or {}
        tool = parameters.get("ToolName") or step.get("tool_name")
        calls.append(tool + ("!" if step["state"] == "ERROR" else ""))
        output = str(info.get("output") or (info.get("error") or {}).get("message") or "")
        if step["state"] == "ERROR":
            notes.append(f"{tool}: {output[:200]}")
        for text in output.splitlines():
            if any(key in text for key in ("thin blocks at doors", "diagonal steps closed", "BUILD NOT FINISHED",
                                           "arched windows sealed", "  doorway", "  disconnected", "Not sent")):
                notes.append(f"{tool}: {text.strip()[:200]}")
    return {"calls": calls, "notes": notes[:30], "response": response[:900], "usage": result.get("usage"),
            "denied": result.get("denied_actions")}


def scan(x0, z0):
    blocks = {}
    for y0 in (-60, -52):
        data, _ = rpc("scan_region", {"from": [x0, y0, z0], "to": [x0 + 63, y0 + 7, z0 + 63],
                                      "include_tags": False, "include_entities": False})
        palette = {p["index"]: (p["block"].split(":")[1], p["properties"]) for p in data["palette"]}
        ox, oy, oz = data["origin"]
        for dy, layer in enumerate(data["layers"]):
            for dz, row in enumerate(layer):
                for dx, token in enumerate(row.split()):
                    if token != "?" and palette[int(token)][0] != "air":
                        blocks[(ox + dx, oy + dy, oz + dz)] = palette[int(token)]
    return blocks


def thin(name):
    return name.endswith(("_fence", "_wall", "_pane", "_bars"))


def group(name):
    if name is None:
        return None
    if name.endswith("_fence"):
        return "nether" if name == "nether_brick_fence" else "wood"
    return "panel" if thin(name) else None


def solid(name):
    soft = ("_door", "_stairs", "_slab", "_trapdoor", "_fence_gate", "lantern", "torch", "_sign", "_carpet", "_banner",
            "_button", "_pressure_plate", "rail", "_bed", "chain", "ladder", "candle", "_pot", "vine", "short_grass",
            "water", "lava", "end_rod", "lightning_rod", "bell", "light", "leaves")
    return name is not None and not thin(name) and not name.endswith(soft)


def inspect(blocks):
    """Own reading of the blocks, so that the mod does not grade itself."""
    name = lambda p: blocks.get(p, (None, {}))[0]
    gaps, lonely, at_door = [], [], []
    for (x, y, z), (block, properties) in blocks.items():
        g = group(block)
        if g:
            if all(properties.get(d, "none") in ("none", "false") for d in ("north", "east", "south", "west")):
                lonely.append([x, y, z, block])
            for dz in (1, -1):
                b = (x + 1, y, z + dz)
                corners = [(x + 1, y, z), (x, y, z + dz)]
                if group(name(b)) != g or any(group(name(c)) == g or solid(name(c)) for c in corners):
                    continue
                run, todo = {(x, y, z)}, [(x, y, z)]
                while todo and len(run) < 4:
                    cx, cy, cz = todo.pop()
                    for ex in (-1, 0, 1):
                        for ez in (-1, 0, 1):
                            n = (cx + ex, cy, cz + ez)
                            if n not in run and group(name(n)) == g:
                                run.add(n)
                                todo.append(n)
                if len(run) >= 3:
                    gaps.append([x, y, z, b[0], b[2]])
        if block.endswith("_door") and properties.get("half") == "lower":
            along = (1, 0) if properties.get("facing") in ("north", "south") else (0, 1)
            around = [(x, y + 2, z)]
            for sign in (1, -1):
                around += [(x + sign * along[0], y + h, z + sign * along[1]) for h in (0, 1)]
            at_door += [[*p, name(p)] for p in around if name(p) and thin(name(p))]
    counts = {}
    for block, _ in blocks.values():
        counts[block] = counts.get(block, 0) + 1
    return {"blocks": len(blocks), "top_blocks": sorted(counts.items(), key=lambda kv: -kv[1])[:10],
            "diagonal_gaps": len(gaps), "gap_examples": gaps[:5], "lonely_thin": len(lonely), "lonely_examples": lonely[:5],
            "thin_at_door": at_door[:12], "doors": sum(1 for b, p in blocks.values() if b.endswith("_door") and p.get("half") == "lower")}


def screenshots(blocks, folder):
    if not blocks:
        return []
    xs, ys, zs = zip(*blocks)
    cx, cz = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
    size = max(max(xs) - min(xs), max(zs) - min(zs), 6)
    top = max(ys)
    views = {"ust": ([cx - size * 0.55, top + size * 0.8, cz - size * 0.75], [cx, -59, cz]),
             "on": ([cx + 0.5, -57.5 + size * 0.1, min(zs) - size * 0.8 - 3], [cx + 0.5, -58, cz])}
    saved = []
    for label, (pos, look) in views.items():
        _, images = rpc("take_screenshot", {"camera": {"pos": pos, "look_at": look, "wait_ticks": 40}, "max_width": 800})
        if images:
            path = folder / f"{label}.png"
            path.write_bytes(base64.b64decode(images[0]))
            saved.append(str(path))
    return saved


def main():
    reuse = "--reuse" in sys.argv  # inspect again without asking the model a second time
    if not reuse:
        assert_test_client()
        preflight()
    for number in (int(a) for a in sys.argv[1:] if a.isdigit()):
        assert_test_client()
        folder = OUT / f"s{number}"
        folder.mkdir(parents=True, exist_ok=True)
        x = number * 160
        rpc("run_command", {"command": f"tp @s {x} -60 0 0 0"})
        rpc("run_command", {"command": "time set noon"})
        time.sleep(6)
        report = {"scenario": number, "task": SCENARIOS[number]}
        if reuse:
            report["agy"] = read_stream((folder / "stream.jsonl").read_text(encoding="utf-8"))
        else:
            before = scan(x - 32, -24)
            if before:
                print(f"== {number}: spot is not empty ({len(before)} blocks)")
            try:
                report["agy"] = run_agy(number, folder)
            except subprocess.TimeoutExpired:
                report["agy"] = {"error": "timeout"}
        assert_test_client()
        rpc("run_command", {"command": f"tp @s {x} -45 -12 0 30"})
        time.sleep(5)
        blocks = scan(x - 32, -24)
        report["inspect"] = inspect(blocks)
        if blocks:
            xs, ys, zs = zip(*blocks)
            low, high = [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]
            if (high[0] - low[0] + 1) * (high[1] - low[1] + 1) * (high[2] - low[2] + 1) <= 32768:
                support, _ = rpc("check_support", {"from": low, "to": high})
                report["mod_check"] = [f"{i['kind']} {i['pos']} {i['block'].split(':')[1]}"
                                       for i in support.get("support_issues", [])][:20]
        report["screenshots"] = screenshots(blocks, folder)
        (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
