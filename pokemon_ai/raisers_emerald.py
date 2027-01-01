"""사천왕전에서 쓸 X 도구를 미리 사 둔다 (에메랄드). 리그 상점에는 없다.

몇 개나: entry_emerald.RAISERS (모의전에서 한 번 도전하는 동안 쓴 개수). 어디서: 지나가는 마을의 상점에 있으면 사고 (story_emerald.shop),
아단을 이긴 뒤에는 파는 곳까지 찾아간다 (line). 약값이 더 급하다 (게임1 모의전: 리그 상점에서 $20000 쓰면 4%, $40000 18%, $65000 43%) -> 쓸 만큼만.
"""

from __future__ import annotations

from . import entry_plan
from . import lessons_emerald as L
from . import thrift_emerald

NAME = "raisers"                                # 못 사러 가면 L.GAVE_UP 에 적는 이름
STORE = "LilycoveCity_DepartmentStore_3F"       # 둘 다 파는 곳
JUAN_HEALS = 16                                 # 아단에게 쓸 고급상처약 값은 남긴다


def wanted(st) -> dict[str, int]:
    """{도구: 더 살 개수}. 한 번 도전할 만큼도 없을 때만 채운다. 걷는 팀은 챔피언로드를 되돌아와야 하니 두 번 도전할 만큼"""
    from .advisor import PRICES, bag_count
    from .story_emerald import current, flies
    need = entry_plan.RAISERS.get(entry_plan.team_no()) if entry_plan.tm_table(st) is not None else None
    stage = current(st)[1]
    if not need or stage is None or thrift_emerald.raisers_wait(st):
        return {}
    # 약값도 있어야 한다: 아단 앞에서는 고급상처약을 먼저, 리그 앞에서는 가진 돈의 다섯에 둘까지만
    spare = int(st.money * 0.4) if stage.key == "league" else st.money - PRICES["HYPER POTION"] * max(0, JUAN_HEALS - bag_count(st, ("HYPER POTION",)))
    out, tries = {}, 1 if flies(st) else 2
    for item, (usual, most) in need.items():
        have = bag_count(st, (item,))
        n = min(most + usual * (tries - 1) - have, spare // PRICES[item])
        if have < most and n * 2 >= usual:
            out[item], spare = n, spare - n * PRICES[item]
    return out


def line(st, way) -> str:
    """파는 곳까지 가는 안내. 그 상점이 있는 마을에서는 story_emerald.shop 이 사라고 한다"""
    from .bossbook import in_league
    from .guide import MART_GAVE_UP
    from .story_emerald import MART_ITEMS, current, flies
    here, stage = st.map_name, current(st)[1]
    near = here == "LilycoveCity" or here.startswith("LilycoveCity_Dep")          # 걸어서 지나가는 길이면 단계를 가리지 않고
    if stage is None or NAME in L.GAVE_UP or in_league(here) or not near and (stage.key != "league" or st.story.get("league_seen") and not flies(st)):
        return ""
    for item in wanted(st):
        marts = {m for m, stock in MART_ITEMS.items() if item in stock} - MART_GAVE_UP
        road = way(st, {STORE} & marts if near else marts) if marts else ""
        if road and " needs " not in road:
            return f"get {item} for the Elite Four (it raises a stat in battle): {road}"
    return ""
