"""암페어의 부탁 (에메랄드, 10만볼트): 보라시티의 암페어에게 지하실열쇠를 받고, 110번도로 자전거도로 밑의 뉴보라에서 발전기를 끄고, 돌아와 TM24 를 받는다.

왜: 썬더볼트가 스스로 배우는 큰 전기 기술은 번개 (명중 70, PP 10) 뿐이다. 다섯 방을 이어서 이긴 비율 (모의전, Lv56): 게임2 5 -> 60%, 게임3 12 -> 78%.
자리와 번호는 pret data/maps/{MauvilleCity,NewMauville_Entrance,NewMauville_Inside}/ 의 map.json 과 scripts.inc. 걷는 것은 agent_errand.
"""

from __future__ import annotations

import copy
from collections import deque

from . import entry_plan
from . import lessons_emerald as L
from .pathing import STEP

CITY, WATTSON = "MauvilleCity", (29, 9)          # 종길을 이긴 뒤로는 체육관 밖에 서 있다
DOOR, LOCK = "NewMauville_Entrance", (4, 2)      # 밟으면 "문이 잠겨 있다 / 지하실열쇠를 쓰겠습니까?"
PLANT, SWITCH, FOOT = "NewMauville_Inside", (33, 6), (32, 34)      # 빨간 단추, 들어온 계단 아래
NEAR = (CITY, "Route110", "NewMauville")
NAME = "bolt"                                    # 안 되면 lessons_emerald.GAVE_UP 에 적는 이름
# 하늘을 못 나는 팀이 돌아가도 되는 걸음. 하늘기둥에서는 서쪽 물살을 타면 되어 983걸음이고, 루네시티에서는 1686걸음이다.
# 언젠가는 다녀와야 하니 루네시티에 들어가기 전이면 지금 가고, 들어갔으면 아단 뒤에 (거기서 리그로 가면 되어 1557걸음)
WHEN = {"waterfall": 1500, "league": 9000}

# 단추를 밟으면 그 색 칸막이가 모두 열리고 다른 색은 닫힌다. 칸막이는 네 칸 높이이고, 열리면 아래 두 칸이 바닥이 된다 (맨 위 칸을 적었다)
WALLS = {"blue": ((23, 34), (10, 16), (10, 0)), "green": ((37, 33), (28, 22), (10, 24), (21, 2))}
BUTTONS = {**dict.fromkeys(((30, 38), (4, 26), (16, 22), (6, 11), (13, 10)), "blue"),
           **dict.fromkeys(((18, 36), (25, 18), (2, 11), (17, 10)), "green")}
GRAB = frozenset({(16, 22), (17, 10)})           # 단추 위에 놓인 진짜 도구 (동굴탈출로프, 만병통치제)
VOLTORB = frozenset({(25, 18), (6, 11), (13, 10)})           # 도구인 척하는 찌리리공: 로프가 없을 때 돌아가는 길에만 싸운다


def due(st) -> bool:
    """지금 이 부탁을 하러 갈 (하는 중일) 때인지"""
    from . import world
    from .story_emerald import OUTDOORS, caps, current, flies, shut_now
    table, here = entry_plan.tm_table(st), st.map_name
    if not table or all(tm != "TM24" for tm, *_ in table) or st.story.get("tm_bolt") or NAME in L.GAVE_UP:
        return False
    if here.startswith(NEAR):
        return True
    stage = current(st)[1]
    if stage and flies(st):
        return "_" not in here or here in OUTDOORS                # 어디서든 날아갔다가 날아서 돌아온다
    if stage is None or stage.key not in WHEN:
        return False
    have, shut, goal = caps(st), shut_now(st), set(stage.at)
    steps = lambda a, to: (world.trip(a, to, have, shut=shut) or (99999,))[0]
    return steps(here, {CITY}) + steps(CITY, goal) - steps(here, goal) <= WHEN[stage.key]


def has_rope(st) -> bool:
    return any(n == "ESCAPE ROPE" and q > 0 for n, q in (st.bag or {}).get("Items", []))


def line(st, way) -> str:
    """안내 한 줄. way = story_emerald.way"""
    if not due(st):
        return ""
    here, state = st.map_name, st.story.get("new_mauville") or 0
    if st.story.get("plant_key") and state < 2:
        if here == PLANT:
            return "step on the colored buttons on the floor until the red one stops the generator."
        if here == DOOR and not state:
            return f"the door is locked: walk to x={LOCK[0]}, y={LOCK[1]}, press A and use the BASEMENT KEY."
        why, road = "turn off the generator of New Mauville, then Wattson gives THUNDERBOLT", way(st, {PLANT})
    else:
        if here == PLANT:
            return "use the ESCAPE ROPE to leave New Mauville." if has_rope(st) else way(st, {CITY})
        if here == CITY:
            return f"go_to person at x={WATTSON[0]}, y={WATTSON[1]} and press A: it is Wattson, and he {'gives TM24 THUNDERBOLT' if state >= 2 else 'needs a favor'}."
        why, road = "Wattson in Mauville City has THUNDERBOLT for you", way(st, {CITY})
    return f"{why}: {road}" if road and " needs " not in road else ""


def _open_wall(grid) -> str:
    """지금 열려 있는 칸막이의 색 (들어온 직후에는 둘 다 닫혀 있다)"""
    return next((c for c, tops in WALLS.items() if not grid.solid(tops[0][0], tops[0][1] + 2)), "")


def plant_way(grid, at: tuple, z: int, blocked, goal: tuple = SWITCH, grab=GRAB) -> list[tuple] | None:
    """goal 까지의 걸음 [(방향, 칸)]. 단추를 밟을 때마다 칸막이가 바뀌는 것까지 내다본다. grab: 물건이 놓여 있어도 치우고 지나갈 수 있는 칸"""
    grids = {}
    for color in ("", *WALLS):
        g = grids[color] = copy.copy(grid)
        g.blocks = list(grid.blocks)
        for c, tops in WALLS.items():
            for x, top in tops:
                for y in range(max(top, 0), top + 4):
                    k = y * g.w + x
                    g.blocks[k] = g.blocks[k] & ~0xC00 | (0 if c == color and y - top >= 2 else 0xC00)
    walls, start = set(blocked) - grab - {at}, (*at, z if z not in (0, 15) else 3, _open_wall(grid))
    seen, q = {start: None}, deque([start])
    while q:
        cur = q.popleft()
        if cur[:2] == goal:
            path = []
            while seen[cur]:
                cur, d, tile = seen[cur]
                path.append((d, tile))
            return path[::-1]
        for d, (dx, dy) in STEP.items():
            to = grids[cur[3]].step(*cur[:3], dx, dy, walls)
            if to and (nxt := (*to, BUTTONS.get(to[:2], cur[3]))) not in seen:
                seen[nxt] = (cur, d, to[:2])
                q.append(nxt)
    return None
