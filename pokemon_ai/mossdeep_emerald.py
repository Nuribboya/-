"""해안시티 체육관: 색 스위치를 밟으면 같은 색 화살표 위의 석상과 트레이너가 화살표 쪽으로 한 칸씩 움직인다.

pret rotating_tile_puzzle.c: 화살표 칸은 metatile 0x250 + 색 * 8 + (0 오른쪽, 1 아래, 2 왼쪽, 3 위), 색은 노랑, 파랑, 초록, 보라, 빨강.
움직인 자리는 세이브의 objectEventTemplates 에 남고, 체육관을 나갔다 오면 처음 자리로 돌아간다. 지금 자리에서 너비 우선으로 푼다."""
from __future__ import annotations

from collections import deque

from .pathing import MapGrid

GYM = "MossdeepCity_Gym"
ARROWS, MOVE = 0x250, ((1, 0), (0, 1), (-1, 0), (0, -1))
# 스위치 자리 -> 색 (map.json coord_events). (21,6) 은 입구로 돌려보내는 발판
SWITCHES = {(2, 21): 0, (3, 30): 0, (8, 10): 1, (6, 7): 1, (15, 34): 2, (23, 24): 3, (23, 21): 3, (8, 6): 4}
OUT = (21, 6)
PADS = {(3, 28): (1, 23), (7, 18): (8, 12), (9, 18): (23, 20), (1, 33): (20, 24), (11, 3): (11, 35), (13, 32): (21, 10)}
PADS |= {b: a for a, b in PADS.items()}
LEADERS, DOORS = ((23, 8), (24, 8)), ((6, 35), (7, 35))
SPECIAL = {*SWITCHES, *PADS, OUT}
LIMIT = 20000


def turned(grid: MapGrid, things: frozenset, color: int) -> frozenset:
    """그 색 스위치를 밟은 뒤의 석상과 사람 자리"""
    out = set()
    for x, y in things:
        k = (grid.block(x, y) & 0x3FF) - ARROWS
        dx, dy = MOVE[k % 8] if k >= 0 and k // 8 == color and k % 8 < 4 else (0, 0)
        out.add((x + dx, y + dy))
    return frozenset(out)


def solve(grid: MapGrid, at: tuple, things, goals) -> list | None:
    """지나갈 스위치, 발판, 목적지의 자리들 (같은 스위치가 이어지면 한 걸음 물러났다가 다시 밟는다). 못 가면 None"""
    # 높이는 모두 3 과 0 이라 길을 막지 않는다: 벽만 보고 빠르게 채운다
    floor = frozenset((x, y) for x in range(grid.w) for y in range(grid.h) if not grid.solid(x, y))
    queue, seen, goals = deque([(at, frozenset(things), ())]), set(), set(goals)
    while queue and len(seen) < LIMIT:
        me, there, done = queue.popleft()
        reach, edge = flood(floor - there, me, SPECIAL - goals)
        key = (there, min(reach), me if me in SPECIAL else None)
        if key in seen:
            continue
        seen.add(key)
        if me in goals:
            return list(done)
        if hit := goals & reach:
            return [*done, min(hit)]
        for spot in sorted(edge - {OUT}):
            if spot != me or (spot in SWITCHES and len(reach) > 1):
                queue.append((PADS.get(spot, spot), turned(grid, there, SWITCHES[spot]) if spot in SWITCHES else there, (*done, spot)))
    return None


def flood(floor, me: tuple, stops) -> tuple[set, set]:
    """(걸어서 닿는 칸들, 그 둘레에서 밟을 수 있는 스위치와 발판들)"""
    reach, edge, todo = {me}, {me} & stops, [me]
    while todo:
        x, y = todo.pop()
        for dx, dy in MOVE:
            n = (x + dx, y + dy)
            if n in stops and n in floor:
                edge.add(n)
            elif n in floor and n not in reach:
                reach.add(n)
                todo.append(n)
    return reach, edge


def leg(grid: MapGrid, at: tuple, things, spot: tuple, goals, z: int | None = None) -> list | None:
    """다음 자리까지 실제로 걸을 방향들. 다른 스위치와 발판은 밟지 않는다"""
    paths = grid.routes(*at, (set(things) | (SPECIAL - set(goals))) - {at, spot}, start_z=z)
    if spot != at:
        return paths.get(spot)
    out = next((path for path in paths.values() if len(path) == 1), None)
    return [*out, {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT"}[out[0]]] if out else None
