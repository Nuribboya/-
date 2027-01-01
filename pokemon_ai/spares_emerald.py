"""에메랄드: 리그 상점에서 팔아 약값으로 바꾸는 물건. 사천왕전은 그 돈으로 산 약이 가른다. 모의전 (12/29, 사천왕에게 진 뒤의 레벨과 가방으로):
기술머신 여덟 개 ($12000) 를 팔면 게임3 이 깨기까지 5.2시간 -> 3.9시간, 게임4 는 여덟 번 안에 깨는 것이 12판 중 10판 -> 12판.
고르는 규칙만 있고, 점원에게 파는 것은 agent_items._sell_spare."""

from __future__ import annotations

from . import entry_plan

# 마지막 단계에서 더 쓸 데가 없는 도구와 파는 값 (pret items.h 의 절반). 지니게 하는 것 (학습장치, 부적금화, 목탄 ...) 과 이상한사탕은 팔지 않는다
TREASURE = {"NUGGET": 5000, "STAR PIECE": 4900, "BIG PEARL": 3750, "PEARL": 700, "STARDUST": 1000, "BIG MUSHROOM": 2500, "TINYMUSHROOM": 250,
            "HP UP": 4900, "PROTEIN": 4900, "IRON": 4900, "CARBOS": 4900, "CALCIUM": 4900, "ZINC": 4900, "PP UP": 4900, "PP MAX": 4900,
            "SUN STONE": 1050, "MOON STONE": 0, "FIRE STONE": 1050, "THUNDERSTONE": 1050, "WATER STONE": 1050, "LEAF STONE": 1050,
            "DRAGON SCALE": 1050, "UP-GRADE": 1050, "SEA INCENSE": 4800, "LAX INCENSE": 4800, "MACHO BRACE": 1500,
            "RED SHARD": 100, "BLUE SHARD": 100, "YELLOW SHARD": 100, "GREEN SHARD": 100}
BALLS = {"ULTRA BALL": 600, "GREAT BALL": 300, "POKE BALL": 100, "NET BALL": 500, "DIVE BALL": 500, "NEST BALL": 500, "REPEAT BALL": 500,
         "TIMER BALL": 500, "LUXURY BALL": 500, "PREMIER BALL": 100}
TM_PRICE = 1500                      # 거의 모든 기술머신이 $3000 짜리다
tries = {"failed": 0}                # 두 번 안 되면 그만둔다 (프로그램을 다시 켜면 다시 해 본다)


def gym_sale(st) -> bool:
    """관장에게 지고 돈이 떨어졌는지 (그 관장의 마을에서). 피드백 00:44 (game1): 은송에게 두 번 지고 $1066 과 HYPER POTION 1개인데 안 쓰는 기술머신
    네 개와 별의모래 ($7000 = 약 6개) 를 들고 있었다. 모의전 (36/36/35): 약 0개 38%, 1개 52%, 3개 83%"""
    from .story_emerald import current
    stage = current(st)[1] if getattr(st, "party", None) and st.money < 4000 else None
    return bool(stage and stage.key in entry_plan.FLOORS and stage.key != "league" and stage.at[0].split("_")[0] == st.map_name.split("_")[0]
                and entry_plan._losses(stage.key))


def _for_later() -> set:
    """이 팀이 앞으로 가르칠 기술머신"""
    from .entry_emerald import GYM_TMS, TM_FOR, TM_PLAN
    team = entry_plan.team_no()
    rows = [*TM_PLAN.get(team, ()), *(row for (n, _, _), table in GYM_TMS.items() if n == team for row in table)]
    return {tm for tm, _fam, _old in rows} | {tm for tm, (fam, *_) in TM_FOR.items() if fam in entry_plan.WANT}


def spare(st) -> list:
    """팔 물건 [(주머니, 이름, 개수), ...]. 앞으로 가르칠 기술머신 (entry_emerald.TM_PLAN) 과 비전머신은 남긴다"""
    from .gamedata import ITEM_NAMES, TM_MOVE
    if tries["failed"] >= 2 or getattr(st, "bag", None) is None:
        return []
    knows = lambda fam, tm: any(entry_plan.line_of(m.species_id) == fam and any(ITEM_NAMES[k] == tm and mv.id == mid for mv in m.moves for k, mid in TM_MOVE.items())
                                for m in st.party)
    keep = {tm for tm, fam, _old in entry_plan.tm_table(st) or () if not knows(fam, tm)}
    if gym := gym_sale(st):
        keep |= _for_later()
    out = [("TMs & HMs", n, q) for n, q in st.bag.get("TMs & HMs", []) if q > 0 and n.startswith("TM") and n not in keep]
    out += [("Items", n, q) for n, q in st.bag.get("Items", []) if q > 0 and TREASURE.get(n)]
    if not gym and not entry_plan.missing(st):   # 잡을 포켓몬이 더 없다
        out += [("Poke Balls", n, q) for n, q in st.bag.get("Poke Balls", []) if q > 0 and n in BALLS]
    return out


def worth(st) -> int:
    """다 팔면 받을 돈 (어림)"""
    return sum(q * (TREASURE.get(n) or BALLS.get(n) or TM_PRICE) for _pocket, n, q in spare(st))
