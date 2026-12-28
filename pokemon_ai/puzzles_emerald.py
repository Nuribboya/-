"""에메랄드 체육관 장치. 길 계산(nearby)과 공략 글(story_emerald)이 부른다.

- 보라시티 (암페어): 바닥 스위치를 새로 밟을 때마다 전기문이 모두 뒤바뀐다 -> 스위치까지 넣어 길을 찾는다
- 용암마을 (민지): 온천 구멍이 1층과 지하를 오간다 -> 민지까지 남은 구멍 수를 거꾸로 계산해 둔 표에서 가까운 것을 고른다
- 등화도시 (종길): 방의 트레이너를 이기면 다음 문이 열린다 -> 왼쪽 길 (세 명) 로 간다
출처: pret/pokeemerald data/maps/*_Gym*/{map.json,scripts.inc}, src/field_specials.c MauvilleGym*
"""

from __future__ import annotations

from collections import deque

from .pathing import MapGrid, STEPS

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


def routes(name: str, grid: MapGrid, sx: int, sy: int, blocked: set, start_z: int | None = None) -> dict:
    walk = mauville_routes if name == "MauvilleCity_Gym" else MapGrid.routes
    return walk(grid, sx, sy, blocked, start_z=start_z)


# 민지에게 가까운 구멍부터 (남은 구멍 수). 바른 길: 1층 (8,9) (0,10) (2,3) (10,6), 지하 (0,17) (0,6) (7,2) (12,12)
HOLES = {
    "LavaridgeTown_Gym_1F": ((10, 6), (2, 3), (5, 2), (12, 3), (0, 10), (3, 10), (0, 6), (0, 17), (1, 14), (2, 15), (3, 14), (5, 6),
                             (5, 9), (5, 14), (8, 9), (7, 2), (12, 12), (14, 6)),
    "LavaridgeTown_Gym_B1F": ((12, 12), (7, 2), (0, 6), (3, 6), (0, 17), (1, 14), (4, 16), (4, 18), (5, 14), (0, 10), (2, 3), (10, 18),
                              (13, 17), (12, 3)),
}
_OTHER = {"LavaridgeTown_Gym_1F": "LavaridgeTown_Gym_B1F", "LavaridgeTown_Gym_B1F": "LavaridgeTown_Gym_1F"}


def _lavaridge(st) -> str:
    """민지까지 걸어갈 수 있으면 '' (단계 설명이 민지에게 가라고 한다)"""
    from .guide import _exit_open
    if any(n.startswith("Flannery") and "walk:" in n for n in st.nearby or []):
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


def petalburg_door(st) -> tuple | None:
    """지금 열고 들어갈 문. 이 방 트레이너를 아직 못 이겼거나 종길의 방이면 None"""
    _, _, beaten, door, _ = room(st)
    return door if not beaten or st.story.get(beaten) else None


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
        return _petalburg(st)
    return _lavaridge(st) if here in HOLES and key == "flannery" and not hurt else ""
