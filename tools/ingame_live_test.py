# ALAN: 200 200 260 260
"""In-game checks of the player's controls and the broadcast (MCP Builder 0.14.0), against the development client.

    cd mod; ./gradlew runTestClient            # flat world "mcptest"; run/config sets port 25591
    python tools/ingame_live_test.py           # everything except the restart
    python tools/ingame_live_test.py restart   # after closing the test client and starting it again

Presses keys and types commands through run/test-input.txt (see TestInput). Talks to port 25591 only.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
RUN = pathlib.Path(__file__).resolve().parents[1] / "mod" / "run"
LOG = RUN / "logs" / "latest.log"
passed = failed = 0


def rpc(name, args):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode()
    request = urllib.request.Request("http://127.0.0.1:25591/mcp", data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(request, timeout=150) as answer:
        result = json.loads(answer.read())["result"]
    text = "\n".join(c.get("text", "") for c in result["content"])
    if result.get("isError"):
        raise RuntimeError(text)
    try:
        return json.loads(text)
    except ValueError:
        return text


def call(name, **args):
    return rpc(name, args)


def short(value):
    if isinstance(value, dict):
        return {k: short(v) for k, v in value.items() if k != "support_issues"}
    return value


def check(name, ok, detail=None):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or detail is None else f"  ->  {str(short(detail))[:900]}"), flush=True)


def press(*lines):
    """Does it as the player and gives the game a moment."""
    waiting = RUN / "test-input.tmp"
    waiting.write_text("\n".join(lines), encoding="utf-8")
    waiting.replace(RUN / "test-input.txt")
    while (RUN / "test-input.txt").exists():
        time.sleep(0.05)
    time.sleep(0.3)


class Chat:
    """What the player's chat showed since this was made."""
    def __init__(self):
        self.at = LOG.stat().st_size

    def lines(self):
        with LOG.open("rb") as f:
            f.seek(self.at)
            text = f.read().decode("utf-8", errors="replace")
        return [line.split("[CHAT] ", 1)[1].strip() for line in text.splitlines() if "[CHAT] " in line]

    def has(self, *words):
        return any(all(w in line for w in words) for line in self.lines())

    def wait(self, *words, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            if self.has(*words):
                return True
            time.sleep(0.2)
        return False


def pillars(x, y, z, n, block="minecraft:stone"):
    """Blocks that cannot be merged into one fill, so that they take n commands."""
    return [[x + 2 * (i % 20), y + 2 * (i // 400), z + 2 * (i // 20 % 20), block] for i in range(n)]


def fill(a, b, block):
    for y in range(a[1], b[1] + 1, 13):  # 50 x 13 x 50 is just under the limit of one fill
        call("run_command", command=f"fill {a[0]} {y} {a[2]} {b[0]} {min(y + 12, b[1])} {b[2]} {block}")


def start(blocks):
    """Sends them the way an agent does: the call only returns when the build has ended or needs attention."""
    before = call("build_status").get("queued_jobs", 0) + (call("build_status").get("current") is not None)
    answer = {}
    thread = threading.Thread(target=lambda: answer.update(call("place_blocks", blocks=blocks)), daemon=True)
    thread.start()
    for _ in range(100):
        status = call("build_status")
        if status.get("queued_jobs", 0) + (status.get("current") is not None) > before:
            return thread, answer
        time.sleep(0.05)
    raise RuntimeError(f"the build did not start: {answer}")


def idle(seconds=100):
    end = time.time() + seconds
    while time.time() < end:
        status = call("build_status", wait_seconds=5)
        if status.get("current") is None:
            return status
    raise RuntimeError("still running")


def state(x, y, z):
    return call("inspect_block", pos=[x, y, z])["state"]


def pausing():
    print("pause, cancel, undo")
    fill([201, 100, 201], [250, 122, 250], "minecraft:air")
    chat = Chat()
    press("key f8")
    check("F8 with nothing running says so", chat.has("nothing") or chat.has("yok"), chat.lines())
    check("and pauses nothing", not call("build_status").get("paused"))

    thread, answer = start(pillars(202, 100, 202, 200))
    time.sleep(0.5)
    press("key f8")
    thread.join(5)
    check("the waiting call returns and says that the player paused", answer.get("paused") and "PLAYER" in str(answer.get("hint")), answer)
    began = time.time()
    status = call("build_status", wait_seconds=60)
    check("a paused build is reported at once, not after the waiting time", status.get("paused") and time.time() - began < 15, status)
    sent = status["current"]["commands_sent"]
    time.sleep(2)
    again = call("build_status")
    check("nothing is sent while paused", again["current"]["commands_sent"] == sent, (sent, again["current"]["commands_sent"]))
    press("shot live_paused")
    press("key f8")
    done = idle()
    check("F8 again finishes it", done["last_finished"]["state"] == "done" and done["last_finished"]["placed_check"]["wrong"] == 0, done)

    chat = Chat()
    press("key f10")
    check("F10 asks first", chat.has("?"), chat.lines())
    check("one press undoes nothing", "stone" in state(202, 100, 202), state(202, 100, 202))
    press("key f10")
    check("the second one undoes, and reports only then", chat.wait("Undone and checked") or chat.wait("denetlendi", seconds=1), chat.lines())
    check("the block is gone", "air" in state(202, 100, 202), state(202, 100, 202))

    chat = Chat()
    start(pillars(202, 100, 202, 200, "minecraft:oak_planks"))
    start(pillars(202, 110, 202, 50, "minecraft:oak_planks"))
    time.sleep(0.6)
    press("key f8")
    press("key f9")
    status = idle(5)
    check("F9 cancels a paused build and all others", "stopped by the player" in status["last_finished"]["state"], status)
    check("the pause is gone with them", not status.get("paused"), status)
    check("placed blocks stay", "oak_planks" in state(202, 100, 202), state(202, 100, 202))
    after = call("place_blocks", blocks=[[250, 100, 250, "minecraft:stone"]])
    check("the next build is not frozen", after["state"] == "done", after)
    call("undo", count=1)

    chat = Chat()
    start(pillars(202, 120, 202, 200, "minecraft:glass"))
    time.sleep(0.6)
    press("key f10")
    check("F10 during a build asks", chat.has("5 s"), chat.lines())
    check("and the build goes on", call("build_status")["current"] is not None)
    press("key f8")
    press("key f10")
    check("confirmed while paused, it stops the build and undoes it",
          chat.wait("Undone and checked") or chat.wait("denetlendi", seconds=1), chat.lines())
    check("its blocks are gone", "air" in state(202, 120, 202), state(202, 120, 202))
    chat = Chat()
    press("key f9")
    check("F9 with nothing running says so", len(chat.lines()) == 1, chat.lines())


def confirmed():
    print("F10 takes exactly the build the player agreed to")
    fill([201, 100, 201], [250, 122, 250], "minecraft:air")
    a, b = [[202 + 2 * i, 100, 244, "minecraft:stone"] for i in range(5)], [[202 + 2 * i, 100, 248, "minecraft:glass"] for i in range(5)]
    call("place_blocks", blocks=a)
    press("key f10")
    call("place_blocks", blocks=b)
    chat = Chat()
    press("key f10")
    time.sleep(3)
    check("a build that arrived between the presses is asked about anew", chat.has("?", "5 s") and len(chat.lines()) == 1, chat.lines())
    check("and both stand", "stone" in state(202, 100, 244) and "glass" in state(202, 100, 248))

    thread, answer = start(pillars(202, 110, 202, 200, "minecraft:oak_planks"))
    job = call("build_status")["current"]
    time.sleep(0.5)
    chat = Chat()
    press("key f10")
    press("key f10")
    c = [[202 + 2 * i, 100, 246, "minecraft:gold_block"] for i in range(5)]
    call("place_blocks", blocks=c)
    check("the confirmed build is undone", chat.wait("Undone and checked") or chat.wait("denetlendi", seconds=1), chat.lines())
    check("its blocks are gone, those of the build sent meanwhile stand",
          "air" in state(202, 110, 202) and "gold" in state(202, 100, 246), (state(202, 110, 202), state(202, 100, 246)))
    status = call("build_status", job_id=job["job_id"], wait_seconds=5)
    check("the agent learns how its own job ended", "stopped by the player" in status["job"]["state"], status)

    first = call("place_blocks", blocks=[[250, 100, 244, "minecraft:stone"]])
    press("key f9")
    try:
        call("place_blocks", blocks=[[250, 100, 246, "minecraft:stone"]], expect_player_stops=first["player_stops"])
        check("F9 between two parts stops the next one", False)
    except RuntimeError as error:
        check("F9 between two parts stops the next one", "stopped by the player" in str(error), error)
    after = call("place_blocks", blocks=[[250, 100, 246, "minecraft:stone"]])
    check("a new build is not affected", after["state"] == "done", after)
    sign = [{"pos": [250, 100, 246], "snbt": '{id:"minecraft:chest"}'}]
    for what, guard, word in (("after a stop", {"expect_player_stops": first["player_stops"]}, "stopped by the player"),
                              ("in another world", {"expect_world": "elsewhere"}, "elsewhere")):
        try:
            call("write_block_data", entries=sign, **guard)
            check("block data is refused " + what, False)
        except RuntimeError as error:
            check("block data is refused " + what, word in str(error), error)


def memory():
    print("Ended jobs leave only their report behind")
    ids = [call("place_blocks", blocks=[[202, 100, 230, "minecraft:stone" if i % 2 else "minecraft:dirt"]])["job_id"] for i in range(20)]
    check("each can still be asked about", all(call("build_status", job_id=i).get("job", {}).get("job_id") == i for i in ids))
    listening = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
    pid = next(line.split()[-1] for line in listening.splitlines() if ":25591 " in line and "LISTEN" in line)
    time.sleep(3)
    jcmd = shutil.which("jcmd") or str(pathlib.Path(os.environ["JAVA_HOME"]) / "bin" / "jcmd")
    lines = subprocess.run([jcmd, pid, "GC.class_histogram"], capture_output=True, text=True).stdout.splitlines()
    alive = sum(int(line.split()[1]) for line in lines if "client.BuildQueue$Job " in line + " ")
    check("the jobs themselves are gone from memory", len(lines) > 100 and alive <= 2, f"{alive} of {len(ids)} alive")


def sessions():
    print("sessions and summaries")
    fill([201, 130, 201], [250, 165, 250], "minecraft:air")
    time.sleep(8)
    chat = Chat()
    for i in range(4):
        call("place_blocks", blocks=pillars(202, 130 + 2 * i, 202, 30))
    time.sleep(2)
    check("four jobs in a row post nothing yet", not chat.has("120 "), chat.lines())
    check("one summary for all of them", chat.wait("120 ", seconds=15), chat.lines())
    time.sleep(1)
    check("exactly one line in the chat, none of the server's replies", len(chat.lines()) == 1, chat.lines())

    chat = Chat()
    press("menu")
    call("place_blocks", blocks=pillars(202, 140, 202, 40))
    time.sleep(8)
    check("behind the game menu nothing is announced", not chat.has("40 "), chat.lines())
    press("close")
    check("afterwards the build is announced as complete", chat.wait("Build complete: 40 ", seconds=12), chat.lines())

    chat = Chat()
    # Sand over air falls: not all of the plan stands in the end.
    sand = [[202 + 2 * i, 160, 240, "minecraft:sand"] for i in range(15)]
    call("place_blocks", blocks=sand + [[202 + 2 * i, 162, 240, "minecraft:stone"] for i in range(15)])
    check("an incomplete build is called that, with the number", chat.wait("NOT", "15", seconds=15) or chat.wait("TAMAMLANMADI", "15", seconds=1), chat.lines())

    chat = Chat()
    result = call("broadcast_status", message="Çatı \"örülüyor\" " + "uzun " * 100, progress=40, stage="Çatı", speaker="Usta", tone="warning", bossbar=True)
    time.sleep(3)
    press("shot live_announce")
    check("the agent's words reach the chat", chat.has("[Usta]", "Çatı"), (result, chat.lines()))
    bars = call("run_command", command="bossbar list")
    check("the boss bar stands", "Usta" in json.dumps(bars, ensure_ascii=False), bars)
    call("broadcast_status", progress=100)
    time.sleep(3)
    bars = call("run_command", command="bossbar list")
    check("100 % takes it away", "Usta" not in json.dumps(bars, ensure_ascii=False), bars)
    chat = Chat()
    press("type /title @a actionbar \"hello\"", "type /playsound minecraft:entity.pig.ambient master @a")
    time.sleep(1)
    check("the player's own commands keep their replies", len(chat.lines()) == 2, chat.lines())


def box(a, b):
    return call("scan_region", **{"from": a, "to": b})


def cinematic():
    print("cinematic mode")
    house = []
    for y in range(6):
        for x in range(10):
            for z in range(10):
                if (x in (0, 9) or z in (0, 9) or y == 5) and not (z == 0 and x == 4 and y < 2):
                    house.append([x, y, z, "minecraft:oak_planks" if y == 5 else "minecraft:stone_bricks"])
    house += [[4, 0, 0, "minecraft:oak_door[half=lower,facing=north]"], [4, 1, 0, "minecraft:oak_door[half=upper,facing=north]"],
              [3, 4, 3, "minecraft:lantern[hanging=true]"], [6, 4, 3, "minecraft:iron_chain[axis=y]"], [6, 3, 3, "minecraft:lantern[hanging=true]"],
              [1, 2, 4, "minecraft:wall_torch[facing=east]"], [2, 0, 1, "minecraft:chest[facing=south]"], [3, 0, 1, "minecraft:chest[facing=south]"],
              [8, 2, 5, "minecraft:ladder[facing=west]"], [7, 0, 7, "minecraft:oak_fence"], [7, 0, 8, "minecraft:oak_fence"],
              [7, 1, 7, "minecraft:white_carpet"], [5, 4, 6, "minecraft:bell[attachment=ceiling]"]]
    fill([201, 169, 201], [235, 181, 215], "minecraft:air")
    fill([201, 169, 201], [235, 169, 215], "minecraft:smooth_stone")

    def build(x0):
        began = time.time()
        result = call("place_blocks", blocks=[[x0 + x, 170 + y, 203 + z, s] for x, y, z, s in house])
        if result["state"] == "running":
            result = idle()["last_finished"]
        return result, time.time() - began

    press("type /mcpbuilder cinematic off")
    fast, fast_time = build(202)
    press("type /mcpbuilder cinematic on")
    slow, slow_time = build(222)
    press("type /mcpbuilder cinematic off")
    check("it rises in steps", "rises" in str(slow.get("cinematic")), slow)
    check("slower than usual, but not endless", fast_time < slow_time < 60, (fast_time, slow_time))
    check("both are complete", fast["placed_check"]["wrong"] == slow["placed_check"]["wrong"] == 0, (fast, slow))
    a = [state(202 + x, 170 + y, 203 + z) for x in range(10) for y in range(6) for z in range(10)]
    b = [state(222 + x, 170 + y, 203 + z) for x in range(10) for y in range(6) for z in range(10)]
    check("and equal, block for block", a == b, [(p, q) for p, q in zip(a, b) if p != q][:5])


def looks():
    print("preview, status, settings")
    chat = Chat()
    press("type /mcpbuilder", "type /mcpbuilder speed 3", "type /mcpbuilder bossbar on", "type /mcpbuilder preview on")
    check("status lists the settings", len(chat.lines()) >= 9, chat.lines())
    press("type /tp @s 196 178 190 -40 20")
    time.sleep(2)
    planned = [[x, y, z, "minecraft:stone"] for x in (201, 230) for y in (170, 185) for z in (201, 230)]
    call("place_blocks", blocks=planned, dry_run=True)
    time.sleep(0.5)
    press("shot live_preview")
    chat = Chat()
    press("type /mcpbuilder preview clear")
    check("the frame can be cleared", len(chat.lines()) == 1, chat.lines())
    press("shot live_config_files", "config", "click Yapım, yayın", "click Builds, broadcast")
    time.sleep(1)
    press("shot live_config")
    press("close")
    toml = next((RUN / "config").glob("*mcpbuilder*.toml")).read_text(encoding="utf-8")
    check("settings are on disk at once", "commandsPerTick = 3" in toml and "bossbar = true" in toml, toml[-1500:])
    try:
        call("run_command", command="mcpbuilder resume")
        check("the agent cannot use the player's command", False)
    except RuntimeError as error:
        check("the agent cannot use the player's command", "player" in str(error), error)


def leaving():
    print("leaving the world with a paused build and a boss bar")
    press("type /mcpbuilder bossbar on")
    start(pillars(202, 190, 202, 200))
    time.sleep(3)
    press("key f8")
    press("leave")
    time.sleep(3)
    print("  now restart the test client and run: ingame_live_test.py restart")


def restart():
    print("after a restart")
    toml = next((RUN / "config").glob("*mcpbuilder*.toml")).read_text(encoding="utf-8")
    check("the settings are still there", "commandsPerTick = 3" in toml and "bossbar = true" in toml, None)
    check("nothing is paused", not call("build_status").get("paused"))
    time.sleep(4)
    bars = json.dumps(call("run_command", command="bossbar list"), ensure_ascii=False)
    check("the boss bar left behind is gone", "mcpbuilder" not in bars.lower() and "MCP Builder" not in bars, bars)
    result = call("place_blocks", blocks=[[250, 100, 252, "minecraft:stone"]])
    check("building works", result["state"] == "done", result)
    press("type /mcpbuilder speed 2", "type /mcpbuilder bossbar off")


if __name__ == "__main__":
    if sys.argv[1:] == ["restart"]:
        restart()
    else:
        call("run_command", command="forceload add 200 200 260 260")
        press("close")
        call("run_command", command="gamemode spectator")  # does not fall
        call("run_command", command="tp @s 220 180 196 0 30")
        time.sleep(3)
        parts = {"pausing": pausing, "confirmed": confirmed, "memory": memory, "sessions": sessions, "cinematic": cinematic, "looks": looks, "leaving": leaving}
        for part in sys.argv[1:] or parts:
            parts[part]()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(bool(failed))
