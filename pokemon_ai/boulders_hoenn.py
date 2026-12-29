"""에메랄드의 괴력 바위: 지금 화면의 바위 자리에서 목표까지 길이 열리는 가장 짧은 밀기 순서를 그때그때 찾는다.

pret field_player_avatar.c TryPushBoulder: 괴력을 쓴 뒤 바위 쪽으로 걸으면 바위만 한 칸 가고 플레이어는 제자리. 바위는 벽, 다른 바위,
사람, 문이 있는 칸으로는 안 간다. 맵을 나갔다 오면 바위도 괴력도 처음으로 돌아간다 (그래서 막히면 나갔다 오면 된다)."""
from __future__ import annotations

from collections import deque

from .pathing import STEP, WATER, MapGrid

LIMIT = 4000        # 살펴볼 바위 배치의 수


def _pushes(grid: MapGrid, reach: dict, boulders: frozenset, blocked: set):
    """지금 닿는 칸에서 할 수 있는 밀기: (설 칸, 방향, 밀린 뒤의 바위들)"""
    for bx, by in boulders:
        for d, (dx, dy) in STEP.items():
            stand, to = (bx - dx, by - dy), (bx + dx, by + dy)
            if stand not in reach or not grid.inside(*to) or grid.behavior(*to) in WATER or to in grid.walls:
                continue
            went = grid.step(bx, by, grid.elevation(bx, by), dx, dy, blocked | (boulders - {(bx, by)}))
            if went is None or went[:2] != to:
                continue
            yield stand, d, (boulders - {(bx, by)}) | {to}


def solve(grid: MapGrid, at: tuple, boulders, goals, blocked: set, start_z: int | None = None) -> list | None:
    """[(설 칸, 방향), ...]: 순서대로 밀면 goals 중 하나에 닿는다. 이미 닿으면 [], 못 찾으면 None"""
    first = frozenset(boulders)
    blocked = set(blocked) - first
    queue, seen, looked = deque([(first, at, start_z, ())]), set(), 0
    while queue and looked < LIMIT:
        rocks, me, z, done = queue.popleft()
        reach = grid.routes(*me, blocked | rocks, start_z=z)
        key = (rocks, min(reach, default=me))
        if key in seen:
            continue
        seen.add(key)
        looked += 1
        if any(g in reach for g in goals):
            return list(done)
        for stand, d, after in _pushes(grid, reach, rocks, blocked):
            queue.append((after, stand, z, (*done, (stand, d))))
    return None
