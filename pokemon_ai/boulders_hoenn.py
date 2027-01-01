"""에메랄드의 괴력 바위: 지금 화면의 바위 자리에서 목표까지 길이 열리는 가장 짧은 밀기 순서를 그때그때 찾는다.

pret field_player_avatar.c TryPushBoulder: 괴력을 쓴 뒤 바위 쪽으로 걸으면 바위만 한 칸 가고 플레이어는 제자리. 바위는 벽, 다른 바위,
사람, 문이 있는 칸으로는 안 간다. 맵을 나갔다 오면 바위도 괴력도 처음으로 돌아간다 (그래서 막히면 나갔다 오면 된다)."""
from __future__ import annotations

from heapq import heappop, heappush

from .pathing import STEP, WATER, MapGrid

LIMIT = 20000       # 살펴볼 바위 배치의 수. 해저동굴 마지막 방 (바위 12개) 은 9번 밀면 되는데 만 가지 넘게 봐야 한다 (2초)
_PLANS: dict = {}   # (방, 목표, 바위들) -> 남은 밀기: 한 번 푼 방은 밀 때마다 다시 풀지 않는다. 한 번 쓰면 버려서, 안 밀렸으면 새로 푼다


class _Room:
    """바위를 모두 치웠을 때 걸어 다닐 수 있는 칸들과, 바위가 굴러갈 수 있는 칸들"""
    def __init__(self, grid: MapGrid, me: tuple, blocked: set, goals):
        self.grid, self.blocked, self.goals, self.near, self._rolls = grid, blocked, set(goals), {}, {}
        todo = [me]
        while todo:
            n = todo.pop()
            if n not in self.near:
                self.near[n] = [t for d in STEP.values() if (t := grid.step(*n, *d, blocked))]
                todo += self.near[n]

    def rolls(self, rock: tuple, d: str) -> tuple | None:
        """그쪽으로 밀린 바위가 갈 칸 (다른 바위는 따로 본다)"""
        if (rock, d) not in self._rolls:
            dx, dy = STEP[d]
            to = (rock[0] + dx, rock[1] + dy)
            fits = self.grid.inside(*to) and self.grid.behavior(*to) not in WATER and to not in self.grid.walls
            went = fits and self.grid.step(*rock, self.grid.elevation(*rock), dx, dy, self.blocked)
            self._rolls[rock, d] = to if went and went[:2] == to else None
        return self._rolls[rock, d]

    def look(self, rocks: frozenset, me: tuple) -> tuple[dict, int | None]:
        """(지금 닿는 칸들, 목표까지 적어도 몇 개의 바위를 치워야 하는지). 바위 너머까지 다 봐도 목표가 없으면 None"""
        here, edge, seen, crossed = {}, [me], {me}, 0
        while edge:
            todo, edge = edge, []
            while todo:
                n = todo.pop()
                if not crossed:
                    here[n[:2]] = n
                if n[:2] in self.goals:
                    return here, crossed
                for t in self.near[n]:
                    if t not in seen:
                        seen.add(t)
                        (edge if t[:2] in rocks else todo).append(t)
            crossed += 1
        return here, None


def solve(grid: MapGrid, at: tuple, boulders, goals, blocked: set, start_z: int | None = None) -> list | None:
    """[(설 칸, 방향), ...]: 순서대로 밀면 goals 중 하나에 닿는다. 이미 닿으면 [], 못 찾으면 None.
    A*: 지금까지 민 횟수 + 길을 막은 바위의 수가 가장 작은 배치부터 본다"""
    first = frozenset(boulders)
    blocked = set(blocked) - first
    z = grid.elevation(*at)
    if z in (0, 15):                                # MapGrid.routes 와 같은 규칙
        z = 0 if start_z == 0 and z == 0 else start_z if start_z not in (None, 0, 15) else 3
    room, name = _Room(grid, (*at, z), blocked, goals), (grid.w, grid.h, frozenset(goals))
    here, need = room.look(first, (*at, z))
    if need == 0:
        return []
    known = _PLANS.pop((name, first), None)
    if known and known[0][0] in here:
        return known
    queue, seen, count = [(0, 0, 0, first, (*at, z), ())], set(), 0
    while queue and len(seen) < LIMIT:
        least, pushed, _n, rocks, me, done = heappop(queue)
        here, need = room.look(rocks, me)
        if need is None:
            continue
        if need == 0:
            return _remember(name, first, list(done))
        count += 1
        if pushed + need > least:                   # 생각보다 멀다: 제 차례에 다시
            heappush(queue, (pushed + need, pushed, count, rocks, me, done))
            continue
        key = (rocks, min(here))
        if key in seen:
            continue
        seen.add(key)
        for rock in rocks:
            for d, (dx, dy) in STEP.items():
                stand = here.get((rock[0] - dx, rock[1] - dy))
                to = stand and room.rolls(rock, d)
                if to and to not in rocks:
                    count += 1
                    heappush(queue, (pushed + need, pushed + 1, count, (rocks - {rock}) | {to}, stand, (*done, (stand[:2], d))))
    return None


def _remember(name: tuple, rocks: frozenset, plan: list) -> list:
    """밀고 난 배치마다 남은 순서를 적어 둔다"""
    _PLANS.clear()
    for i, ((x, y), d) in enumerate(plan[:-1]):
        dx, dy = STEP[d]
        rocks = (rocks - {(x + dx, y + dy)}) | {(x + 2 * dx, y + 2 * dy)}
        _PLANS[name, rocks] = plan[i + 1:]
    return plan
