"""에메랄드 체육관 장치. 길 계산(nearby)과 공략 글(story_emerald)이 부른다.

- 보라시티 (암페어): 바닥 스위치를 새로 밟을 때마다 전기문이 모두 뒤바뀐다 -> 스위치까지 넣어 길을 찾는다
- 용암마을 (민지): 온천 구멍이 1층과 지하를 오간다 -> 민지까지 남은 구멍 수를 거꾸로 계산해 둔 표에서 가까운 것을 고른다
- 검방울시티 (은송): 팔이 달린 회전문을 밀면 돈다. 벽에 걸리면 안 돈다 -> 문 여덟 개의 방향까지 넣어 길을 찾는다
- 등화도시 (종길): 방의 트레이너를 이기면 다음 문이 열린다 -> 왼쪽 길 (세 명) 로 간다
- 루네시티 (아단): 방의 얇은 얼음을 한 번씩 모두 밟아야 계단이 열리고, 두 번 밟으면 아래층으로 떨어진다 -> 한붓그리기로 푼다
출처: pret/pokeemerald data/maps/*_Gym*/{map.json,scripts.inc}, src/field_specials.c MauvilleGym*, src/rotating_gate.c
"""

from __future__ import annotations

from collections import deque

from . import entry_plan
from .pathing import MapGrid, STEPS
from .rom import R

SWITCH_UP = 0x205                                   # METATILE_MauvilleGym_RaisedSwitch
SWITCHES = {(0, 15): 1, (4, 12): 2, (3, 9): 3, (8, 9): 4}
# 스위치를 밟을 때마다 막힘과 뚫림이 뒤바뀌는 칸 (처음 막힌 칸, 처음 뚫린 칸)
BEAMS = {(4, 14), (5, 14), (1, 11), (2, 11), (6, 9), (6, 10), (4, 7), (5, 7), (3, 12), (3, 13), (4, 11), (5, 11), (7, 11), (8, 11)}


def mauville_routes(grid: MapGrid, sx: int, sy: int, blocked: set, start_z: int | None = None) -> dict:
    """MapGrid.routes 와 같은 답. 밟는 스위치마다 전기문이 바뀌는 것까지 따라간다. 방금 밟은 스위치는 다시 밟아도 그대로다"""
    up = {xy for xy in SWITCHES if grid.block(*xy) & 0x3FF == SWITCH_UP}
    if not up:                                      # 배지를 받으면 모두 꺼진 채로 남는다
        return grid.routes(sx, sy, blocked, start_z=start_z)
    flip = list(grid.blocks)
    for x, y in BEAMS:
        i = y * grid.w + x
        flip[i] = flip[i] & ~0xC00 if grid.solid(x, y) else flip[i] | 0x400
    grids = (grid, MapGrid(grid.w, grid.h, flip, grid.behavior_of))
    down = next((n for xy, n in SWITCHES.items() if xy not in up), 0) if len(up) == 3 else 0
    z = grid.elevation(sx, sy)
    z = z if z not in (0, 15) else start_z if start_z not in (None, 0, 15) else 3
    start = (sx, sy, z, 0, down)
    prev: dict = {start: None}
    out: dict = {}
    q = deque([start])
    while q:
        cur = q.popleft()
        x, y, z, k, last = cur
        if (x, y) not in out:
            path, n = [], cur
            while prev[n] is not None:
                n, name = prev[n]
                path.append(name)
            out[(x, y)] = path[::-1]
        for name, dx, dy in STEPS:
            if (to := grids[k].step(x, y, z, dx, dy, blocked)) is None:
                continue
            s = SWITCHES.get(to[:2], last)
            node = (*to, k ^ (s != last), s)
            if node not in prev:
                prev[node] = (cur, name)
                q.append(node)
    return out


# rotating_gate.c: (x, y, 방향 0 일 때 북/동/남/서 팔의 길이). 방향은 게임의 VAR_TEMP_0 부터 문마다 1바이트 (0~3, 시계 방향으로 90도씩)
_T1, _T2, _L4 = (1, 1, 1, 0), (2, 1, 1, 0), (2, 2, 0, 0)
GATES = ((6, 7, _T2), (9, 15, _T2), (3, 19, _T2), (2, 6, _T1), (9, 12, _T1), (6, 23, _T1), (12, 22, _T1), (6, 3, _L4))
VAR_TEMP_0 = 0x4000
# 문은 칸 네 개가 만나는 점에 있다. (걷는 방향, 들어설 칸 - 문) -> (밀리는 팔, 안쪽 0 / 끝 1, 시계 방향이면 1 아니면 -1)
PUSH = {("UP", -2, -1): (3, 1, 1), ("UP", -1, -1): (3, 0, 1), ("UP", 0, -1): (1, 0, -1), ("UP", 1, -1): (1, 1, -1),
        ("DOWN", -2, 0): (3, 1, -1), ("DOWN", -1, 0): (3, 0, -1), ("DOWN", 0, 0): (1, 0, 1), ("DOWN", 1, 0): (1, 1, 1),
        ("LEFT", -1, -2): (0, 1, -1), ("LEFT", -1, -1): (0, 0, -1), ("LEFT", -1, 0): (2, 0, 1), ("LEFT", -1, 1): (2, 1, 1),
        ("RIGHT", 0, -2): (0, 1, 1), ("RIGHT", 0, -1): (0, 0, 1), ("RIGHT", 0, 0): (2, 0, -1), ("RIGHT", 0, 1): (2, 1, -1)}
# 팔이 돌면서 쓸고 지나가는 칸 (북 안/끝, 동, 남, 서). 하나라도 벽이면 문이 안 돈다
SWEEP = {1: ((0, -1), (1, -2), (0, 0), (1, 0), (-1, 0), (-1, 1), (-1, -1), (-2, -1)),
         -1: ((-1, -1), (-1, -2), (0, -1), (1, -1), (0, 0), (0, 1), (-1, 0), (-2, 0))}


def _spins(grid: MapGrid) -> dict:
    """(문, 방향, 도는 쪽) -> 벽에 걸리지 않고 도는지"""
    solid = lambda x, y: not grid.inside(x, y) or grid.solid(x, y)
    return {(g, o, turn): not any(solid(x + dx, y + dy) for i, n in enumerate(arms) for dx, dy in SWEEP[turn][2 * ((o + i) % 4):][:n])
            for g, (x, y, arms) in enumerate(GATES) for o in range(4) for turn in (1, -1)}


def push(gates: tuple, name: str, x: int, y: int, spins: dict) -> tuple | None:
    """name 쪽으로 걸어 (x,y) 에 들어선 뒤의 문 방향들. 문이 안 돌아 못 들어가면 None"""
    for g, (gx, gy, arms) in enumerate(GATES):
        hit = PUSH.get((name, x - gx, y - gy))
        if hit and arms[(hit[0] - gates[g]) % 4] > hit[1]:
            return (*gates[:g], (gates[g] + hit[2]) % 4, *gates[g + 1:]) if spins[g, gates[g], hit[2]] else None
    return gates


_gate_memo: dict = {}


def fortree_routes(grid: MapGrid, sx: int, sy: int, blocked: set, start_z: int | None = None, gates: tuple | None = None) -> dict:
    """MapGrid.routes 와 같은 답. 지나가며 돌린 회전문까지 따라간다"""
    if not gates or len(gates) != len(GATES) or max(gates) > 3:
        return grid.routes(sx, sy, blocked, start_z=start_z)
    key = (sx, sy, start_z, gates, frozenset(blocked), len(grid.blocks))
    if key in _gate_memo:
        return dict(_gate_memo[key])
    z = grid.elevation(sx, sy)
    z = z if z not in (0, 15) else start_z if start_z not in (None, 0, 15) else 3
    spins, goal = _spins(grid), len(grid.routes(sx, sy, blocked, start_z=start_z))
    start = (sx, sy, z, gates)
    prev: dict = {start: None}
    first = {(sx, sy): start}
    q = deque([start])
    while q and len(first) < goal and len(prev) < GATE_LIMIT:
        cur = q.popleft()
        for name, dx, dy in STEPS:
            if (to := grid.step(*cur[:3], dx, dy, blocked)) is None:
                continue
            hop = abs(to[0] - cur[0]) + abs(to[1] - cur[1]) > 1          # 턱을 뛰어넘을 때는 문을 보지 않는다
            if (turned := cur[3] if hop else push(cur[3], name, *to[:2], spins)) is None:
                continue
            node = (*to, turned)
            if node not in prev:
                prev[node] = (cur, name)
                first.setdefault(to[:2], node)
                q.append(node)
    out = {}
    for xy, node in first.items():
        path = []
        while prev[node] is not None:
            node, name = prev[node]
            path.append(name)
        out[xy] = path[::-1]
    if len(_gate_memo) > 60:
        _gate_memo.clear()
    _gate_memo[key] = out
    return dict(out)


GATE_LIMIT = 60000


def read_gates(mem, name: str) -> tuple | None:
    if name != "FortreeCity_Gym":
        return None
    sb1 = mem.u32(R.SAVE_BLOCK1_PTR)
    two = [mem.var(sb1, VAR_TEMP_0 + k) for k in range(len(GATES) // 2)]
    return tuple(b for v in two for b in (v & 0xFF, v >> 8))


GFX_KECLEON = 204               # pret OBJ_EVENT_GFX_KECLEON: 데봉스코프로 볼 때까지 투명하다


def routes(name: str, grid: MapGrid, sx: int, sy: int, blocked: set, start_z: int | None = None, gates: tuple | None = None) -> dict:
    if name == "FortreeCity_Gym":
        return fortree_routes(grid, sx, sy, blocked, start_z, gates)
    walk = mauville_routes if name == "MauvilleCity_Gym" else MapGrid.routes
    return walk(grid, sx, sy, blocked, start_z=start_z)


# 피드백 1/2 03:58 (game4, 2회차의 game3 도): 119번도로 잭슨의 버섯모 27 (메가드레인, 씨뿌리기, 마하펀치, 회복약 1개) 에게 전멸해 $7850 을 잃었다. 물짱이
# 팀은 오래 내다보고 싸워도 모의전 40판에 68~78%. 아래로 3칸, 오른쪽으로 3칸만 보니 오른쪽 벽을 따라 지나갈 수 있다 (pret Route119/map.json)
GRIM = {"Route119": frozenset({(7, 75), (7, 76), (7, 77), (8, 74), (9, 74), (10, 74)})}


def grim_sight(name: str) -> frozenset:
    """이 팀이 피해 갈 트레이너가 보는 칸 (다른 길이 없으면 지나간다: nearby._find_paths 의 avoid)"""
    return GRIM.get(name, frozenset()) if entry_plan.small() and entry_plan.team_no() in (3, 4) else frozenset()


# pret metatile_behavior.c / field_tasks.c SootopolisGymIcePerStepCallback. 안 열린 계단은 미끄러져 내려오는 칸 (MB_SLIDE_SOUTH) 이다
ICE_GYM = "SootopolisCity_Gym_1F"
THIN_ICE, CRACKED_ICE, SHUT_STAIRS = 0x26, 0x27, 0x47


def ice_way(grid: MapGrid, at: tuple, blocked: frozenset | set = frozenset()) -> list | None:
    """다음 방의 (얼음 위면 이 방의 남은) 얇은 얼음을 한 번씩 모두 밟고 닫힌 계단 아래에서 끝나는 걸음들.
    더 밟을 얼음이 없으면 [], 한 번씩으로는 이제 다 밟을 수 없으면 None"""
    thin = {(x, y) for y in range(grid.h) for x in range(grid.w) if grid.behavior(x, y) == THIN_ICE and not grid.solid(x, y)}
    near = lambda xy: [(name, (xy[0] + dx, xy[1] + dy)) for name, dx, dy in STEPS if grid.inside(xy[0] + dx, xy[1] + dy)]
    kind = lambda xy: grid.behavior(*xy)

    def spread(start: tuple, ok) -> dict:
        seen, q = {start: []}, deque([start])
        while q:
            cur = q.popleft()
            for name, xy in near(cur):
                if xy not in seen and ok(xy):
                    seen[xy] = [*seen[cur], name]
                    q.append(xy)
        return seen
    # 마루와 열린 계단으로 얼음 바로 앞까지 (얼음 위에 서 있으면 그 자리도 앞이다)
    walk = spread(at, lambda xy: xy not in blocked and not grid.solid(*xy) and kind(xy) not in (THIN_ICE, CRACKED_ICE, SHUT_STAIRS))
    stuck = kind(at) == CRACKED_ICE and bool(set(spread(at, lambda xy: kind(xy) in (THIN_ICE, CRACKED_ICE))) & thin)
    for spot in ([at] if stuck else sorted(walk, key=lambda xy: len(walk[xy]))):
        for name, first in near(spot):
            if first not in thin:
                continue
            room = set(spread(first, lambda xy: xy in thin))
            last = next((xy for xy in room if grid.inside(xy[0], xy[1] - 1) and kind((xy[0], xy[1] - 1)) == SHUT_STAIRS), None)
            if last and (path := _one_stroke(room, first, last)) is not None:
                return [*walk[spot], name, *path]
            stuck = True
    return None if stuck else []


def _one_stroke(room: set, first: tuple, last: tuple) -> list | None:
    """room 의 모든 칸을 한 번씩 지나 last 에서 끝나는 걸음 (한붓그리기). 끊기거나 막다른 칸이 둘이면 바로 돌아선다"""
    links = {c: [(name, (c[0] + dx, c[1] + dy)) for name, dx, dy in STEPS if (c[0] + dx, c[1] + dy) in room] for c in room}
    left = [200000]

    def go(cur: tuple, rest: set) -> list | None:
        if not rest:
            return [] if cur == last else None
        left[0] -= 1
        if cur == last or left[0] < 0:
            return None
        seen, q = {cur}, [cur]
        while q:                                    # 남은 칸이 모두 이어져 있는지
            for _n, xy in links[q.pop()]:
                if xy in rest and xy not in seen:
                    seen.add(xy)
                    q.append(xy)
        if len(seen) <= len(rest):
            return None
        free = lambda c: sum(xy in rest or xy == cur for _n, xy in links[c])
        if any(free(c) < 2 for c in rest if c != last):
            return None
        for name, xy in sorted(((n, c) for n, c in links[cur] if c in rest), key=lambda nc: free(nc[1])):
            if (path := go(xy, rest - {xy})) is not None:
                return [name, *path]
        return None
    return go(first, room - {first})


# 민지에게 가까운 구멍부터 (남은 구멍 수). 바른 길: 1층 (8,9) (0,10) (2,3) (10,6), 지하 (0,17) (0,6) (7,2) (12,12)
HOLES = {
    "LavaridgeTown_Gym_1F": ((10, 6), (2, 3), (5, 2), (12, 3), (0, 10), (3, 10), (0, 6), (0, 17), (1, 14), (2, 15), (3, 14), (5, 6),
                             (5, 9), (5, 14), (8, 9), (7, 2), (12, 12), (14, 6)),
    "LavaridgeTown_Gym_B1F": ((12, 12), (7, 2), (0, 6), (3, 6), (0, 17), (1, 14), (4, 16), (4, 18), (5, 14), (0, 10), (2, 3), (10, 18),
                              (13, 17), (12, 3)),
}
# 다쳐서 나갈 때: 어느 구멍이든 지하로, 지하에서는 입구 방으로 올라가는 네 구멍부터 (지도 계산: 어디서든 네 번 안에 나간다)
WAY_OUT = {
    "LavaridgeTown_Gym_1F": ((0, 6), (0, 10), (0, 17), (1, 14), (2, 15), (3, 10), (3, 14), (5, 6), (5, 9), (5, 14), (10, 6), (12, 12),
                             (14, 6), (2, 3), (5, 2), (7, 2), (12, 3)),
    "LavaridgeTown_Gym_B1F": ((8, 9), (10, 18), (12, 12), (13, 17), (0, 6), (0, 10), (0, 17), (1, 14), (2, 3), (3, 6), (4, 16), (4, 18),
                              (5, 14), (7, 2), (12, 3)),
}
_OTHER = {"LavaridgeTown_Gym_1F": "LavaridgeTown_Gym_B1F", "LavaridgeTown_Gym_B1F": "LavaridgeTown_Gym_1F"}


def _by_flannery(st) -> bool:
    """피드백 17:41 (game2/4): 민지 앞까지 와서 다시 구멍으로 들어갔다. 사람은 'walk:' 이 아니라 'to talk: UP 2, then ...' 으로 적힌다"""
    return any(n.startswith("Flannery") and "to talk:" in n for n in st.nearby or [])


def in_springs(st) -> bool:
    """민지 체육관의 온천 미로 안쪽 (문까지 걸어갈 수 없거나 이미 민지 앞)"""
    from .guide import _exit_open
    return st.map_name in HOLES and (not _exit_open(st, 13, 18) or _by_flannery(st))


def burned(st) -> bool:
    """용암마을에서: 가장 센 포켓몬이 화상 (물리 데미지 절반) 인데 고칠 약이 없다. 피드백 14:36 (game1): 미로의 트레이너에게 화상을 입은
    하리뭉이 둔타 하나를 거의 못 이겼다. 이긴 트레이너는 다시 싸우지 않으니 나가서 회복하고 온다"""
    from .advisor import CURES, bag_count
    top = max((m for m in st.party if m.hp > 0), key=lambda m: m.level, default=None)
    return bool(st.map_name.startswith("LavaridgeTown") and top and (top.status or "").startswith("BRN") and not bag_count(st, CURES["BRN"]))


def _lavaridge(st, hurt: bool = False) -> str:
    """민지까지 걸어갈 수 있으면 '' (단계 설명이 민지에게 가라고 한다). hurt: 나가는 길, 문이 보이면 ''"""
    from .guide import _exit_open
    if hurt:
        # 피드백 17:20 (game3/4 STUCK): 1층에서는 센터로 가라며 아무 구멍이나, 지하에서는 민지 쪽 구멍을 알려 줘서 두 곳만 오갔다
        hole = next((xy for xy in WAY_OUT[st.map_name] if (st.x, st.y) != xy and _exit_open(st, *xy)), None)
        return "" if _exit_open(st, 13, 18) or not hole else (
            f"your team is not ready, leave the Gym: go_to {_OTHER[st.map_name]} at x={hole[0]}, y={hole[1]}, the hot spring on the way out.")
    if _by_flannery(st):
        return ""
    hole = next((xy for xy in HOLES[st.map_name] if (st.x, st.y) != xy and _exit_open(st, *xy)), None)
    return f"go_to {_OTHER[st.map_name]} at x={hole[0]}, y={hole[1]}: the right hot spring on the way to Flannery." if hole else ""


# 등화도시 체육관의 방: 위쪽 끝 y, 트레이너 자리와 이긴 표시, 다음 문, 뒤로 나가는 매트
ROOMS = ((0, None, "", None, (1, 7)), (13, (4, 16), "gym_jody", (7, 14), (1, 20)), (26, (4, 29), "gym_berke", (1, 27), (1, 33)),
         (39, (4, 42), "gym_parker", (7, 40), (7, 46)), (52, (4, 55), "gym_alexia", (1, 53), (1, 59)),
         (65, (4, 68), "gym_george", (1, 66), (1, 72)), (78, (4, 81), "gym_randall", (1, 79), (7, 85)),
         (91, (4, 94), "gym_mary", (1, 92), (1, 98)), (104, None, "", (1, 105), None))


def room(st) -> tuple:
    return next(r for r in reversed(ROOMS) if st.y >= r[0])


# 방의 위쪽 끝 y -> {문: 들어가는 방} (pret map.json 의 warp). 어느 길이든 세 방을 지나 종길의 방 (0)
DOORS = {104: {(1, 105): 78, (7, 105): 91}, 78: {(1, 79): 39, (7, 79): 52}, 91: {(1, 92): 52, (7, 92): 65}, 39: {(7, 40): 13},
         52: {(1, 53): 13, (7, 53): 26}, 65: {(1, 66): 26}, 13: {(7, 14): 0}, 26: {(1, 27): 0}}


def _lost_to_norman() -> bool:
    from .entry_plan import _losses
    return _losses("norman") > 0


def pupils_ahead(st, top: int) -> int:
    """이 방의 문들 너머에서 만날 수 있는, 아직 못 이긴 제자의 수 (가장 많은 길)"""
    left = {r[0]: bool(r[2]) and not st.story.get(r[2]) for r in ROOMS}
    return max((left[y] + pupils_ahead(st, y) for y in DOORS.get(top, {}).values()), default=0)


def restock(st) -> bool:
    """종길에게 진 뒤: 더 싸울 제자가 없고, 모은 상금으로 약을 채울 수 있으면 나갔다 온다"""
    from .advisor import bag_count
    from .guide import MART_GAVE_UP
    return _lost_to_norman() and st.money >= 4000 and "PetalburgCity_Mart" not in MART_GAVE_UP \
        and bag_count(st, ("SUPER POTION", "HYPER POTION")) <= 9 and room(st)[0] > 0 and not pupils_ahead(st, room(st)[0])


def petalburg_door(st) -> tuple | None:
    """지금 열고 들어갈 문. 이 방 트레이너를 아직 못 이겼거나 종길의 방이면 None"""
    top, _, beaten, door, _ = room(st)
    if beaten and not st.story.get(beaten) or restock(st):
        return None
    if _lost_to_norman() and DOORS.get(top):
        # 피드백 1/2 03:29 (game3): 게을킹을 잡고 링곰에게 졌다. 레벨을 올리러 사막까지 가지 않고, 남은 제자 (Lv26, 상금 $1248 씩) 부터 만난다
        gain = lambda d: (pupils_ahead(st, DOORS[top][d]) + any(r[0] == DOORS[top][d] and r[2] and not st.story.get(r[2]) for r in ROOMS), d == door)
        return max(DOORS[top], key=gain)
    return door


def _petalburg(st) -> str:
    _, man, beaten, door, _ = room(st)
    if petalburg_door(st):
        return f"go_to sign or machine at x={door[0]}, y={door[1]} (the next door), press A and choose YES."
    return f"go_to person at x={man[0]}, y={man[1]} and press A: win here to open the next door." if man else ""


def line(st, key: str, hurt: bool = False) -> str:
    """체육관 안에서 지금 할 일. 장치가 없는 곳이면 ''"""
    here = st.map_name
    if here == "PetalburgCity_Gym" and key == "norman":
        back = room(st)[4]
        if hurt:
            return f"your team is hurt: leave with go_to PetalburgCity_Gym at x={back[0]}, y={back[1]}." if back else ""
        if restock(st) and (not room(st)[2] or st.story.get(room(st)[2])):
            return "buy potions with the prize money first: " + (f"leave with go_to PetalburgCity_Gym at x={back[0]}, y={back[1]}." if back else "go_to PetalburgCity.")
        return _petalburg(st)
    if here == "FortreeCity_Gym" and key == "winona" and not hurt and (st.puzzle or {}).get("gates_shut"):
        # 어떻게 밀어도 나가는 길은 남는다 (갈 수 있는 상태 47,745 개를 모두 확인). 다시 들어오면 문이 처음대로 돌아온다
        return "the gates are turned the wrong way: go_to FortreeCity, then come back in and they are reset."
    return _lavaridge(st, hurt) if here in HOLES and key == "flannery" else ""
