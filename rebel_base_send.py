import json, sys, time, collections, urllib.request
def rpc(name, args, timeout=300):
    d = json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}}).encode()
    o = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:25590/mcp", d, {"Content-Type":"application/json"}), timeout=timeout).read())
    t = o.get("result", {}).get("content", [{}])[0].get("text", "") if "result" in o else json.dumps(o)
    if "error" in o or o["result"].get("isError"): raise SystemExit("ERROR " + t[:600])
    try: return json.loads(t)
    except Exception: return t
if sys.argv[1] == "survey":
    total = collections.Counter(); calls = 0
    for x in range(916, 1080, 41):
        for z in range(158, 267, 28):
            for y0, y1 in ((90,116),(117,143)):
                r = rpc("scan_region", {"from":[x,y0,z], "to":[min(x+40,1079),y1,min(z+27,266)], "include_entities":False})
                names = [p["state"] for p in r["palette"]]
                def walk(v):
                    if isinstance(v, list):
                        for e in v: walk(e)
                    elif isinstance(v, str):
                        for t in v.replace(",", " ").split(): total[names[int(t)]] += 1
                    else: total[names[v]] += 1
                try: walk(r["layers"])
                except Exception as e: print("layer sample", str(r["layers"])[:300]); raise
    print(total.most_common())
else:
    for name in sys.argv[1:]:
        blocks = json.load(open("rebel_base_%s.json" % name))
        for i in range(0, len(blocks), 90000):
            t0 = time.time()
            r = rpc("place_blocks", {"blocks": blocks[i:i+90000], "auto_connect": True})
            print(name, "undo_id", r.get("undo_id") if isinstance(r, dict) else str(r)[:300], flush=True)
            while True:
                s = rpc("build_status", {"wait_seconds": 90}, 150)
                if isinstance(s, dict) and not s.get("running") and not s.get("queued_jobs"):
                    print(" done %.0fs" % (time.time()-t0), json.dumps(s.get("last_finished", {}), ensure_ascii=False)[:500], flush=True); break
