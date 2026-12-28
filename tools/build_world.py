"""pret 디컴파일 저장소의 맵 데이터로 '어느 맵에서 어느 출구로 갈 수 있는지' 를 미리 계산한다 -> pokemon_ai/world_<게임>.json

  POKEMON_GAME=emerald python tools/build_world.py <pokeemerald 폴더> pokemon_ai/world_emerald.json

길 찾기는 게임할 때와 같은 pathing.MapGrid 를 쓴다. 담는 것은 맵 이름, 출구 자리, 걸음 수, 필요한 비전머신뿐이다.
"""
import json
import re
import struct
import sys
from collections import deque
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pokemon_ai.pathing import STEPS, WATER, MapGrid, warp_kind          # noqa: E402
from pokemon_ai.rom import R                                             # noqa: E402
from pokemon_ai.world import CAPS, GATES                                 # noqa: E402

GATED = GATES.get(R.name, {})
BIT = {c: 1 << i for i, c in enumerate(CAPS)}
OBJECTS = {"OBJ_EVENT_GFX_CUTTABLE_TREE": "cut", "OBJ_EVENT_GFX_BREAKABLE_ROCK": "smash", "OBJ_EVENT_GFX_PUSHABLE_BOULDER": "strength"}
MB_WATERFALL, MB_NO_SURFACING, DIVEABLE = 0x13, {0x19, 0x2A}, {0x11, 0x12, 0x14}     # pret metatile_behavior.c
BIKE_ONLY = set(range(0xD0, 0xD8))       # 진흙 비탈, 울퉁불퉁한 비탈, 난간: 자전거가 있어야 한다
SIDES = {"up": ("UP", 0, -1), "down": ("DOWN", 0, 1), "left": ("LEFT", -1, 0), "right": ("RIGHT", 1, 0)}

# 문이 아니라 스크립트로 옮겨 가는 곳 (pret data/maps/*/scripts.inc 의 warp, setdivewarp, field_specials.c CableCarWarp).
# (맵, 설 자리, 도착 맵, 도착 자리, 방법)
RIDES = {"emerald": [
    ("Route112_CableCarStation", (6, 7), "MtChimney_CableCarStation", (6, 4), "talk to the attendant and ride the CABLE CAR"),
    ("MtChimney_CableCarStation", (6, 7), "Route112_CableCarStation", (6, 4), "talk to the attendant and ride the CABLE CAR"),
    ("Route104_MrBrineysHouse", (5, 4), "DewfordTown", (12, 9), "talk to MR. BRINEY and sail to DEWFORD"),
    ("DewfordTown", (12, 9), "Route104_MrBrineysHouse", (5, 4), "talk to MR. BRINEY and sail to PETALBURG"),
    ("DewfordTown", (12, 9), "Route109", (21, 23), "talk to MR. BRINEY and sail to SLATEPORT"),
    ("Route109", (21, 24), "DewfordTown", (12, 9), "talk to MR. BRINEY and sail to DEWFORD"),
    ("SeafloorCavern_Room9", (17, 42), "Route128", (38, 22), "finish the scene here")]}
# setdivewarp: 이 맵에서 잠수하거나 떠오르면 정해진 자리로 간다
DIVES = {"emerald": [
    ("SootopolisCity", "dive", "Underwater_SootopolisCity", (9, 6)), ("Underwater_SootopolisCity", "emerge", "SootopolisCity", (29, 53)),
    ("SeafloorCavern_Entrance", "dive", "Underwater_SeafloorCavern", (6, 5)),
    ("Underwater_SeafloorCavern", "emerge", "SeafloorCavern_Entrance", (10, 17))]}
# 처음에는 닫혀 있다가 이야기 중에 열리는 문
DOORS = {"emerald": {"EverGrandeCity_SidneysRoom", "EverGrandeCity_PhoebesRoom", "EverGrandeCity_GlaciasRoom", "EverGrandeCity_DrakesRoom",
                     "EverGrandeCity_ChampionsRoom", "JaggedPass", "SootopolisCity", "SkyPillar_Outside"}}
# 금 간 바닥 (걸어가면 떨어진다): setholewarp 의 아래층. 하늘기둥은 4층에서 한 번 떨어져야 3층 가운데 계단에 닿는다
MB_CRACKED_FLOOR = 0xD2
HOLES = {"emerald": {"SkyPillar_4F": "SkyPillar_3F"}}
LAYOUTS = {"emerald": {"Route131": "LAYOUT_ROUTE131_SKY_PILLAR",
                       **{f"SkyPillar_{f}": f"LAYOUT_SKY_PILLAR_{f.upper()}_CLEAN" for f in ("1F", "2F", "3F", "4F", "5F", "Top")}}}          # 줄거리가 필요한 때의 지도


class World:
    def __init__(self, root: Path):
        self.root, self.maps, self.grids, self.ids = root, {}, {}, {}
        attrs = {n: root / p for n, p in re.findall(r'(gMetatileAttributes_\w+)\[\] = INCBIN_U16\("([^"]+)"\)',
                                                   (root / "src/data/tilesets/metatiles.h").read_text())}
        self.attr = {n: attrs[a].read_bytes() for n, a in re.findall(
            r"const struct Tileset (gTileset_\w+) =.*?\.metatileAttributes = (\w+)", (root / "src/data/tilesets/headers.h").read_text(), re.S)
            if a in attrs}
        self.layouts = {x["id"]: x for x in json.loads((root / "data/layouts/layouts.json").read_text())["layouts"] if x}
        for f in sorted((root / "data/maps").glob("*/map.json")):
            m = json.loads(f.read_text())
            self.maps[m["name"]], self.ids[m["id"]] = m, m["name"]

    def grid(self, name: str) -> MapGrid:
        if name not in self.grids:
            lay = self.layouts[LAYOUTS.get(R.name, {}).get(name) or self.maps[name]["layout"]]
            raw = (self.root / lay["blockdata_filepath"]).read_bytes()
            blocks = list(struct.unpack(f"<{len(raw) // 2}H", raw))
            beh = {}
            for ts, base in ((lay["primary_tileset"], 0), (lay["secondary_tileset"], R.METATILES_IN_PRIMARY)):
                a = self.attr.get(ts, b"")
                beh.update({base + i: v & R.TILE_ATTRS[2] for i, v in enumerate(struct.unpack(f"<{len(a) // 2}H", a))})
            g = MapGrid(lay["width"], lay["height"], blocks, beh)
            g.can_surf = True
            self.grids[name] = g
        return self.grids[name]

    def exits(self, name: str) -> list[dict]:
        """이 맵에서 나가는 곳: 문/계단(warp), 가장자리(edge), 잠수(dive)"""
        g, m, out = self.grid(name), self.maps[name], []
        for w in m.get("warp_events") or []:
            dest = self.ids.get(w["dest_map"])
            if not dest or not g.inside(w["x"], w["y"]):
                continue
            kind = warp_kind(g.behavior(w["x"], w["y"])) or ("step" if name in DOORS.get(R.name, ()) else None)
            if not kind:
                continue
            back = self.maps[dest].get("warp_events") or []
            i = str(w["dest_warp_id"])
            if i.isdigit() and int(i) < len(back):
                out.append({"to": dest, "at": (w["x"], w["y"]), "land": (back[int(i)]["x"], back[int(i)]["y"]), "how": kind})
        if below := HOLES.get(R.name, {}).get(name):
            out += [{"to": below, "at": (x, y), "land": (x, y), "how": "hole"} for y in range(g.h) for x in range(g.w)
                    if g.behavior(x, y) == MB_CRACKED_FLOOR and not self.grid(below).solid(x, y)]
        for src, at, dest, spot, how in RIDES.get(R.name, []):
            if src == name:
                out.append({"to": dest, "at": at, "land": spot, "how": "ride: " + how, "tiles": self.near(at)})
        for src, way, dest, spot in DIVES.get(R.name, []):
            if src == name:
                spots = [(x, y) for y in range(g.h) for x in range(g.w) if not g.solid(x, y) and (
                    g.behavior(x, y) in DIVEABLE if way == "dive" else g.behavior(x, y) not in MB_NO_SURFACING)]
                out += [{"to": dest, "at": run[len(run) // 2], "land": spot, "how": way, "tiles": run} for run in self.lumps(spots)]
        for c in m.get("connections") or []:
            dest, way = self.ids[c["map"]], c["direction"]
            d = self.grid(dest)
            if way in ("dive", "emerge"):
                spots = [(x, y) for y in range(g.h) for x in range(g.w) if d.inside(x, y) and not d.solid(x, y) and not g.solid(x, y) and (
                    g.behavior(x, y) in DIVEABLE if way == "dive" else g.behavior(x, y) not in MB_NO_SURFACING and d.behavior(x, y) in DIVEABLE)]
                for run in self.lumps(spots):
                    out.append({"to": dest, "at": run[len(run) // 2], "land": run[len(run) // 2], "how": way, "tiles": run})
                continue
            side, dx, dy = SIDES[way]
            off, run = c["offset"], []
            line = range(g.w) if dy else range(g.h)
            for k in [*line, None]:
                ok = False
                if k is not None:
                    a = (k, 0 if dy < 0 else g.h - 1) if dy else (0 if dx < 0 else g.w - 1, k)
                    b = (k - off, d.h - 1 if dy < 0 else 0) if dy else (d.w - 1 if dx < 0 else 0, k - off)
                    ok = not g.solid(*a) and d.inside(*b) and not d.solid(*b) \
                        and (g.behavior(*a) in WATER) == (d.behavior(*b) in WATER)
                    if ok and run and (g.behavior(*a) in WATER) != (g.behavior(*run[-1][0]) in WATER):
                        out.append(self.edge(dest, side, run))
                        run = []
                if ok:
                    run.append((a, b))
                elif run:
                    out.append(self.edge(dest, side, run))
                    run = []
        return out

    @staticmethod
    def near(at: tuple) -> list[tuple]:
        """말 걸 자리: 그 사람의 둘레 (계산대 너머까지)"""
        x, y = at
        return [(x + a, y + b) for a in range(-2, 3) for b in range(-2, 3) if abs(a) + abs(b) <= 2]

    @staticmethod
    def edge(dest: str, side: str, run: list) -> dict:
        a, b = run[len(run) // 2]
        return {"to": dest, "at": a, "land": b, "how": "edge " + side, "tiles": [x for x, _ in run]}

    @staticmethod
    def lumps(spots: list) -> list[list]:
        left, out = set(spots), []
        while left:
            q, seen = deque([min(left)]), []
            left.discard(q[0])
            while q:
                x, y = q.popleft()
                seen.append((x, y))
                for _, dx, dy in STEPS:
                    if (n := (x + dx, y + dy)) in left:
                        left.discard(n)
                        q.append(n)
            out.append(seen)
        return out

    def distances(self, name: str, start: tuple, caps: int, exits: list) -> dict:
        g = self.grid(name)
        g.can_surf = bool(caps & BIT["surf"])
        blocked = {(o["x"], o["y"]) for o in self.maps[name].get("object_events") or []
                   if (need := OBJECTS.get(o.get("graphics_id"))) and not caps & BIT[need]}
        blocked |= {tuple(e["at"]) for e in exits if e["how"] in ("step", "hole")}
        blocked |= {(x, y) for y in range(g.h) for x in range(g.w) if (b := g.behavior(x, y)) in BIKE_ONLY
                    or b == MB_WATERFALL and not caps & BIT["waterfall"]}
        if name in GATED and not caps & BIT[GATED[name][0]]:
            blocked |= GATED[name][1]
        x, y = start
        if not g.inside(x, y):
            return {}
        if g.solid(x, y):                # 문으로 들어오면 바로 아래 칸에 선다
            y += 1
            if not g.inside(x, y) or g.solid(x, y):
                return {}
        z = g.elevation(x, y)
        dist = {(x, y, 1 if g.behavior(x, y) in WATER else 3 if z == 15 else z): 0}
        if g.behavior(x, y) in WATER and not g.can_surf and "Underwater" not in name:
            return {}
        q = deque(dist)
        while q:
            cur = q.popleft()
            for _, dx, dy in STEPS:
                n = g.step(*cur, dx, dy, blocked)
                if n and n not in dist:
                    dist[n] = dist[cur] + 1
                    q.append(n)
        flat: dict = {}
        for (a, b, _), d in dist.items():
            flat[(a, b)] = min(d, flat.get((a, b), 1 << 30))
        out = {}
        for i, e in enumerate(exits):
            if e["how"] in ("dive", "emerge") and not caps & BIT["dive"]:
                continue
            if e["how"] in ("step", "hole"):
                ex, ey = e["at"]
                near = [flat[t] + 1 for t in ((ex, ey + 1), (ex, ey - 1), (ex - 1, ey), (ex + 1, ey)) if t in flat
                        and (not g.solid(ex, ey) or t == (ex, ey + 1))]
            else:
                near = [flat[t] + 1 for t in e.get("tiles", [e["at"]]) if t in flat]
            if near:
                out[i] = min(near)
        return out


def useful(w: World, name: str) -> list[str]:
    g, gfx = w.grid(name), {o.get("graphics_id") for o in w.maps[name].get("object_events") or []}
    has = [need for k, need in OBJECTS.items() if k in gfx]
    beh = {g.behavior(x, y) for y in range(g.h) for x in range(g.w)}
    has += [GATED[name][0]] if name in GATED else []
    has += ["surf"] if beh & WATER else []
    has += ["waterfall"] if MB_WATERFALL in beh else []
    has += ["dive"] if any(c["direction"] in ("dive", "emerge") for c in w.maps[name].get("connections") or []) \
        or name in {d[0] for d in DIVES.get(R.name, [])} else []
    return has


def build(root: Path, start: str) -> dict:
    w = World(root)
    out, todo, seen = {}, deque([start]), {start}
    exits: dict = {}
    land: dict = {}
    while todo:
        m = todo.popleft()
        exits[m] = w.exits(m)
        for e in exits[m]:
            land.setdefault(e["to"], set()).add(tuple(e["land"]))
            if e["to"] not in seen:
                seen.add(e["to"])
                todo.append(e["to"])
    for m, ex in exits.items():
        caps, rows = useful(w, m), {}
        subsets = [c for n in range(len(caps) + 1) for c in combinations(caps, n)]
        for spot in sorted(land.get(m, ())):
            best: dict = {}
            for sub in subsets:
                mask = sum(BIT[c] for c in sub)
                for i, d in w.distances(m, spot, mask, ex).items():
                    if not any(a & mask == a and bd <= d for a, bd in best.get(i, [])):
                        best.setdefault(i, []).append((mask, d))
            rows[f"{spot[0]},{spot[1]}"] = {str(i): v for i, v in best.items()}
        out[m] = {"exits": [[e["to"], *e["at"], *e["land"], e["how"]] for e in ex], "from": rows}
    return {"caps": list(CAPS), "maps": out}


if __name__ == "__main__":
    data = build(Path(sys.argv[1]), {"emerald": "LittlerootTown", "firered": "PalletTown"}[R.name])
    Path(sys.argv[2]).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(len(data["maps"]), "maps,", sum(len(m["exits"]) for m in data["maps"].values()), "exits,", Path(sys.argv[2]).stat().st_size, "bytes")
