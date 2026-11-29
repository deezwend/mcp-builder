import json, collections
W = {}
for n in ("solid", "detail", "water"):
    for b in json.load(open("rebel_base_%s.json" % n)): W[tuple(b["pos"])] = b["state"][10:]
def kind(p):
    s = W.get(p)
    if s is None: return "solid" if p[1] <= 137 else "air"
    n = s.split("[")[0]
    if n in ("air","light","lantern","iron_chain","water","ladder") or n.endswith(("_door","_carpet","_button")): return "air"
    if n.endswith(("_fence","_wall","iron_bars","_pane")): return "tall"
    return "solid"
def free(x,y,z): return kind((x,y,z))=="air" and kind((x,y+1,z))=="air"
def stand(x,y,z): return free(x,y,z) and kind((x,y-1,z))=="solid"
CX,CZ,Y0=1006,210,100
w=lambda x,y,z:(CX-z,Y0+y,CZ+x)
start=w(0,38,90); seen={start}; q=collections.deque([start])
while q:
    x,y,z=q.popleft()
    for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
        for dy in (1,0,-1,-2):
            n=(x+dx,y+dy,z+dz)
            if n in seen or not (910<n[0]<1085 and 150<n[2]<275 and 90<n[1]<145): continue
            if dy==1 and kind((x,y+2,z))!="air": continue
            if stand(*n): seen.add(n); q.append(n); break
for name,p in {"guard room":(0,1,40),"platform":(0,1,15),"monument top":(0,7,0),"command":(8,1,-37),"range":(22,1,-47),"armory":(37,1,-15),"barracks":(45,1,12),"infirmary":(-40,1,-15),"generator":(-37,1,13),"tunnel":(-22,0,-55)}.items():
    c=w(*p)
    ok=any((c[0]+i,c[1]+j,c[2]+k) in seen for i in range(-2,3) for j in (-1,0,1) for k in range(-2,3))
    print(name, "OK" if ok else "UNREACHABLE", c)
inv={(z-CZ, y-Y0, CX-x) for x,y,z in seen}
for z in range(-37,31):
    row=""
    for x in range(-33,34):
        p=w(x,1,z)
        row+= "+" if (x,1,z) in inv else {"air":".","tall":"|","solid":"#"}[kind(p)]
    print("%4d %s"%(z,row))
