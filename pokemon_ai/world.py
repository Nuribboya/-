"""세계 지도 길 안내: 지금 맵에서 목표 맵까지 어느 출구로 나가야 하는지 계산한다.

world_<게임>.json (tools/build_world.py 가 만든다) 에는 맵마다 출구와, 들어온 자리에서 각 출구까지의 걸음 수와 필요한 비전머신이
적혀 있다. 파이어레드는 맵마다 '다음에 어디로' 를 손으로 적었는데 (guide.STAGE_NOW), 새 게임은 단계마다 목표 맵만 정하면 된다.
"""

from __future__ import annotations

import heapq
import json
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .rom import R

CAPS = ("cut", "smash", "strength", "surf", "waterfall", "dive")
ALL = (1 << len(CAPS)) - 1
WARP_COST = 6          # 문을 지날 때 화면이 바뀌는 시간


class Exit(NamedTuple):
    to: str
    x: int
    y: int
    land_x: int
    land_y: int
    how: str           # 'step', 화살표 방향, 'edge UP', 'dive', 'emerge', 'ride: ...', 'hole'


@lru_cache(maxsize=None)
def world(game: str = "") -> dict:
    f = Path(__file__).with_name(f"world_{game or R.name}.json")
    if not f.is_file():
        return {}
    return {m: ([Exit(*e) for e in v["exits"]],
                {tuple(int(n) for n in k.split(",")): {int(i): w for i, w in ways.items()} for k, ways in v["from"].items()})
            for m, v in json.loads(f.read_text(encoding="utf-8"))["maps"].items()}


def mask(caps) -> int:
    return sum(1 << CAPS.index(c) for c in set(caps))


def _ways(rows: dict, spot: tuple, have: int):
    """들어온 자리 -> [(출구 번호, 걸음)] (가진 비전머신으로 갈 수 있는 것만)"""
    for i, ways in rows.get(spot, {}).items():
        if fit := [d for need, d in ways if need & have == need]:
            yield i, min(fit)


def route(here: str, dest, caps=(), open_exits=None, avoid=(), game: str = "", shut=lambda e: False) -> list[Exit] | None:
    """here 에서 dest (맵 이름, 또는 여러 개 중 아무거나) 까지 지나갈 출구들. 이미 있으면 [], 길이 없으면 None.
    open_exits: 지금 걸어서 닿는 출구 자리 {(x, y): 걸음 수}. 모르면 (None) 이 맵의 모든 출구를 닿는 것으로 본다.
    shut: 지금 이야기에서는 아직 못 쓰는 출구인지"""
    w, goals, have = world(game), {dest} if isinstance(dest, str) else set(dest), mask(caps)
    if here in goals:
        return []
    if here not in w:
        return None
    heap, best, n = [], {}, 0
    for i, e in enumerate(w[here][0]):
        d = 0 if open_exits is None else open_exits.get((e.x, e.y))
        if d is not None and e.to not in avoid and not shut(e):
            if e.how in ("dive", "emerge") and not have & mask(["dive"]):
                continue
            heapq.heappush(heap, (d + WARP_COST, n, e, (e,)))
            n += 1
    while heap:
        cost, _, e, path = heapq.heappop(heap)
        if e.to in goals:
            return list(path)
        spot = (e.to, e.land_x, e.land_y)
        if spot in best or e.to not in w:
            continue
        best[spot] = cost
        exits, rows = w[e.to]
        for i, d in _ways(rows, spot[1:], have):
            if exits[i].to not in avoid and not shut(exits[i]):
                n += 1
                heapq.heappush(heap, (cost + d + WARP_COST, n, exits[i], path + (exits[i],)))
    return None


def line(e: Exit) -> str:
    """길 안내 한 줄 (go_to 도구가 알아듣는 말)"""
    if e.how.startswith("edge"):
        return f"go_to {e.to} (the {({'UP': 'NORTH', 'DOWN': 'SOUTH', 'LEFT': 'WEST', 'RIGHT': 'EAST'})[e.how[5:]]} edge of this map)."
    if e.how == "dive":
        return f"go to the dark deep water at x={e.x}, y={e.y} and use DIVE."
    if e.how == "emerge":
        return f"go to x={e.x}, y={e.y} and press B to come up to the surface."
    if e.how.startswith("ride: "):
        return f"go_to person at x={e.x}, y={e.y}, {e.how[6:]}."
    if e.how == "hole":
        return f"go to x={e.x}, y={e.y}: the cracked floor breaks and you fall to {e.to}, which is the way."
    return f"go_to {e.to} at x={e.x}, y={e.y}."
