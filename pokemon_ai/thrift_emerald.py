"""사천왕전에서 다 키우고도 진 팀의 살림 (에메랄드): 부적금화, 용암마을의 한방약, 약을 아끼는 도전.

피드백 19:53 (game1): Lv54 셋이 윤진에게 지고 돈의 절반을 잃었다. 남은 돈으로는 약 여섯 개뿐이고, 모의전 (Lv54, 약 6개) 은 열두 판 모두 진다.
질 때마다 약을 다 쓰고 다시 가면 여덟 번 중 일곱 번은 게임 시간 14시간이 지나도 못 깬다. 모의전 (여덟 번씩, 클리어까지의 게임 시간):
  부적금화만 + 약 30개와 Lv56 이 될 때까지 아끼기     7.4~15시간, 한 번은 못 깸
  거기에 센 약을 ENERGY ROOT (HP 200 에 $800, HYPER POTION 은 $1200) 로   6.4~11시간, 모두 깸
아끼는 도전도 헛일이 아니다: 이긴 방마다 상금과 경험치가 남고, 경험치는 챔피언로드의 야생과 비슷한 빠르기로 쌓인다.
"""

from __future__ import annotations

from . import entry_plan
from . import lessons_emerald as L

READY, LEVEL = 30, 56                         # 센 약이 이만큼, 셋 다 이 레벨이면 다 쓰고 이긴다
LATE = 12                                     # 아끼던 도전이라도 챔피언 앞까지 왔고 약이 이만큼 있으면 쓴다
SAVING = "league thrift"                      # entry_plan.HUNTS 의 칸: 1 = 이번 도전은 약을 아낀다 (리그 건물을 나설 때의 답)
HERBS, ROOT, TRIP = "LavaridgeTown_HerbShop", "ENERGY ROOT", 5        # 다섯 개는 사야 다녀온다
COIN, COIN_ID = "AMULET COIN", 189
MOM = {False: ("LittlerootTown_BrendansHouse_1F", (2, 6)), True: ("LittlerootTown_MaysHouse_1F", (8, 6))}        # 주인공이 여자인지 -> (집, 엄마)


def on(st) -> bool:
    """기준 레벨을 채우고 도전했다가 진 적이 있는 팀인지"""
    from .guide import GYM_LOSSES
    from .story_emerald import current
    stage = current(st)[1]
    return bool(stage and stage.key == "league" and entry_plan.small() and GYM_LOSSES.get(entry_plan.TRAINED_LOSS))


def potions(st) -> int:
    from .advisor import bag_count
    from .guide_late import STRONG_POTIONS
    return bag_count(st, STRONG_POTIONS)


def ready(st, more: int = 0) -> bool:
    """이번에 다 쓰고 이길 만한지. more = 가진 돈으로 더 살 약"""
    team = [m for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT]
    return potions(st) + more >= READY and all(m.level >= LEVEL for m in team)


def saving(st) -> bool:
    """사천왕의 방에서 약과 조각을 쓰지 않고 싸울지"""
    return bool(entry_plan.HUNTS.get(SAVING)) and not (st.story.get("e4_drake") and potions(st) >= LATE)


def decide(st, workdir) -> None:
    """리그 건물에 있는 동안 이번 도전의 답을 적어 둔다 (도중에 약이 줄었다고 답이 바뀌면 안 된다)"""
    now = int(on(st) and not ready(st))
    if entry_plan.HUNTS.get(SAVING, 0) != now:
        entry_plan.HUNTS[SAVING] = now
        entry_plan._save_hunts(workdir)


def raisers_wait(st) -> bool:
    """X 도구는 다 쓰고 이기러 갈 때만 산다. 피드백 21:23 (game1): 기력의조각과 X 도구 값을 빼지 않고 세어, $3000 어치를 먼저 사고 약이 모자라
    다시 아끼는 도전이 됐다 -> X 도구에 쓸 몫 (raisers_emerald: 돈의 다섯에 둘까지) 을 빼고도 약이 찰 때만"""
    return on(st) and not ready(st, _affords(st, int(st.money * 0.6) - 300))


def roots(st) -> int:
    """한방약 가게에서 살 ENERGY ROOT 의 수. 약 셋에 기력의조각 하나 (guide_late.league_shop) 와 X 도구 값은 남긴다"""
    from . import raisers_emerald
    from .advisor import PRICES
    return _affords(st, st.money - 300 - sum(PRICES[k] * n for k, n in raisers_emerald.wanted(st).items()))


def _affords(st, money: int) -> int:
    """이 돈으로 약 셋에 기력의조각 하나씩 맞춰 살 때의 ENERGY ROOT 수"""
    from .advisor import PRICES, bag_count
    revs, pots, n = bag_count(st, ("REVIVE", "MAX REVIVE")), potions(st), 0
    while money >= PRICES[ROOT]:
        if revs * 3 <= pots + n and money >= PRICES["REVIVE"]:
            revs, money = revs + 1, money - PRICES["REVIVE"]
        else:
            n, money = n + 1, money - PRICES[ROOT]
    return n


def herb_trip(st) -> bool:
    from .guide import MART_GAVE_UP
    from .story_emerald import flies
    return on(st) and HERBS not in MART_GAVE_UP and (flies(st) or st.map_name == HERBS) and roots(st) >= (1 if st.map_name == HERBS else TRIP)


def home(st) -> tuple:
    return MOM[bool(st.story.get("girl"))]


def coin_due(st) -> bool:
    """엄마에게 부적금화를 받으러 갈 때인지: 종길을 이긴 뒤면 준다 (pret PlayersHouse_1F_EventScript_TryGiveAmuletCoin).
    사천왕에게 진, 나는 팀만: 이야기 도중에 집까지 다녀오면 하던 일의 순서가 꼬인다"""
    from .story_emerald import LEAGUE_HALL, OUTDOORS, flies
    here = st.map_name
    return bool(on(st) and "Balance" in (st.badges or ()) and not st.story.get("coin") and COIN not in L.GAVE_UP
                and (here == home(st)[0] or flies(st) and ("_" not in here or here in OUTDOORS or here == LEAGUE_HALL)))


def line(st, way) -> str:
    """안내 한 줄. way = story_emerald.way"""
    from .bossbook import in_league
    from .story_emerald import LEAGUE_HALL, OUTDOORS
    here = st.map_name
    if coin_due(st):
        house, (x, y) = home(st)
        if here == house:
            return f"go_to Mom at x={x}, y={y} and press A: she has an AMULET COIN for you."
        if (road := way(st, {house})) and " needs " not in road:
            return f"Mom has an AMULET COIN for you (it doubles the prize money): {road}"
    if herb_trip(st) and here != HERBS and (here == LEAGUE_HALL or not in_league(here)) and ("_" not in here or here in (*OUTDOORS, LEAGUE_HALL)):
        if (road := way(st, {HERBS})) and " needs " not in road:
            return f"buy cheap strong medicine for the Elite Four: {road}"
    return ""


def coin_slot(st) -> int | None:
    """부적금화를 지닐 칸: 학습장치를 지니지 않은 주력 가운데 사천왕의 방에서 가장 자주 맨 앞에 서는 쪽, 그다음 레벨이 높은 쪽.
    배틀에 한 번이라도 나가야 상금이 두 배가 된다"""
    from .entry_emerald import LEAGUE_PLAN
    leads = [first for (team, _room), (first, _plan) in LEAGUE_PLAN.items() if team == entry_plan.team_no()]
    able = [(leads.count(line), m.level, -i) for i, m in enumerate(st.party)
            if (line := entry_plan.line_of(m.species_id)) in entry_plan.WANT and getattr(m, "item", 0) != entry_plan.EXP_SHARE]
    return -max(able)[2] if able else None


def holder(st) -> int:
    """정해 둔 선두가 없는 방 (혁진) 의 맨 앞: 부적금화를 지닌 계열. 한 번 진 팀만 (없으면 0)"""
    return next((entry_plan.line_of(m.species_id) or 0 for m in st.party if getattr(m, "item", 0) == COIN_ID), 0) if on(st) else 0


def note(st) -> str:
    """피드백용"""
    holder = next((m.species for m in st.party if getattr(m, "item", 0) == COIN_ID), "")
    return (f", AMULET COIN: {holder}" if holder else "") + (", saving potions in the Elite Four" if entry_plan.HUNTS.get(SAVING) else "")
