"""스타팅별 추천 엔트리 (사용자: '3회차에 추천 엔트리 넣기').

공략 사이트 (Game8 등) 의 추천을 파이어레드에서 통신교환 없이 구할 수 있는 것으로 맞춘 목록이다. 스타팅을 받기 전부터
지켜본 판에서만 켜진다 (begin): 이미 진행 중인 판은 전과 똑같이 한다. AI 하나가 프로세스 하나라 guide.STARTER 처럼
모듈 전역으로 둔다. 좌표와 길은 pret map.json + map.bin 의 BFS 로 확인했다.
"""

from __future__ import annotations

import re
from pathlib import Path

NIDORAN, SNORLAX, ZAPDOS, LAPRAS, EEVEE, PARAS, GROWLITHE, DODUO = 32, 143, 145, 131, 133, 46, 58, 84
# 진화 계열의 첫 번호 -> 같은 계열로 치는 번호들
LINES = {1: (1, 2, 3), 4: (4, 5, 6), 7: (7, 8, 9), NIDORAN: (32, 33, 34), SNORLAX: (143,), ZAPDOS: (145,), LAPRAS: (131,),
         EEVEE: (133, 136), PARAS: (46, 47), GROWLITHE: (58, 59), DODUO: (84, 85)}
NAMES = {1: "VENUSAUR", 4: "CHARIZARD", 7: "BLASTOISE", NIDORAN: "NIDOKING", SNORLAX: "SNORLAX", ZAPDOS: "ZAPDOS",
         LAPRAS: "LAPRAS", EEVEE: "FLAREON", PARAS: "PARASECT", GROWLITHE: "ARCANINE", DODUO: "DODRIO"}
# 앞의 3마리 = 센 3마리만 키우는 판 (team core), 6마리 모두 = 균등하게 키우는 판 (team even)
PLANS = {"BULBASAUR": (1, ZAPDOS, LAPRAS, NIDORAN, SNORLAX, EEVEE),
         "CHARMANDER": (4, ZAPDOS, LAPRAS, NIDORAN, SNORLAX, PARAS),
         "SQUIRTLE": (7, ZAPDOS, NIDORAN, SNORLAX, DODUO, GROWLITHE)}
STONES = {33: "MOON STONE", 133: "FIRE STONE", 58: "FIRE STONE"}     # 돌을 써야 하는 포켓몬
MARK = "entry_plan.on"
HUNT_TRIES = 40            # 3번도로 풀숲을 이만큼 돌아도 니드런♂ (14%) 이 없으면 그만두고 간다
ROUTE3_GRASS = [(x, 13) for x in range(34, 46)]      # pret Route3: 트레이너들을 지난 풀숲의 한 줄
STORE = "CeladonCity_DepartmentStore_"
MANSION = "CeladonCity_Condominiums_"
STONE_PRICE = 2100

WANT: tuple = ()           # 이 판이 모을 계열 (비어 있으면 꺼짐)
BOXED: set = set()         # PC 박스에 있는 포켓몬 번호 (agent 가 채운다)
HUNTS = 0


def begin(workdir: Path, starter: str, team: str, st) -> None:
    """스타팅을 받기 전의 판이면 표시를 남기고 켠다. 표시가 있는 판은 다시 켜도 이어서 켜진다"""
    global WANT
    if WANT or starter not in PLANS:
        return
    mark = Path(workdir) / MARK
    story = getattr(st, "story", None) or {}
    fresh = bool(story) and not story.get("starter") and not st.party and not st.in_battle
    if fresh and not mark.exists():
        mark.write_text(starter, encoding="utf-8")
    if mark.exists():
        WANT = PLANS[starter][:3 if team == "core" else 6]


def line_of(species_id: int) -> int | None:
    """이 판이 모으는 계열이면 그 첫 번호"""
    return next((f for f in WANT if species_id in LINES[f]), None)


def names() -> set:
    from .gamedata import SPECIES
    return {SPECIES[s][0] for f in WANT for s in LINES[f]}


def missing(st) -> list:
    have = {m.species_id for m in st.party} | BOXED
    return [f for f in WANT if not have & set(LINES[f])]


def wants(st, species_id: int) -> bool:
    """추천 엔트리인데 아직 파티에도 박스에도 없다"""
    return line_of(species_id) in missing(st) if WANT and line_of(species_id) else False


def text() -> str:
    return f"\nWanted team: {', '.join(NAMES[f] for f in WANT)}. Catch these when the Advice says so." if WANT else ""


def note(st) -> str:
    """피드백용: 무엇이 모였고 무엇이 남았는지"""
    if not WANT:
        return ""
    left = missing(st)
    return (f" | wanted team: {len(WANT) - len(left)}/{len(WANT)}"
            + (f", missing {', '.join(NAMES[f] for f in left)}" if left else ""))


# ---- 공략: 추천 엔트리를 얻으러 잠깐 들르는 곳 --------------------------------------------------------------------
def _bag(st, pocket: str = "Items") -> dict:
    return dict((getattr(st, "bag", {}) or {}).get(pocket, []))


def _balls(st) -> int:
    from .advisor import BALLS
    return sum(q for n, q in _bag(st, "Poke Balls").items() if n in BALLS and n != "MASTER BALL")


def hunting(st) -> bool:
    """3번도로에서 니드런♂ 을 기다릴지"""
    from .guide import cut_catch_hp_ok
    return (NIDORAN in missing(st) and HUNTS < HUNT_TRIES and _balls(st) > 0 and len(st.party) < 6
            and cut_catch_hp_ok(st))


def balls_to_buy(st, mart: str) -> tuple | None:
    """니드런♂ (회색시티) / 잠만보 (보라타운) 를 잡으러 가기 전에 살 공"""
    left, money = missing(st), getattr(st, "money", 0)
    if mart == "PewterCity_Mart" and NIDORAN in left and HUNTS < HUNT_TRIES:
        item, price, goal, keep = "POKE BALL", 200, 8, 600
    elif mart == "LavenderTown_Mart" and SNORLAX in left and not st.story.get("snorlax12"):
        item, price, goal, keep = "GREAT BALL", 600, 12, 1500       # 포획률 25 라 넉넉히
    else:
        return None
    n = min(goal - _balls(st), (money - keep) // price)
    return (item, n) if n >= 2 else None


def _needs_fire_stone(st) -> bool:
    owned = {m.species_id for m in st.party} | BOXED
    return (any(s in owned and line_of(s) for s in (133, 58)) and not _bag(st).get("FIRE STONE")
            and getattr(st, "money", 0) >= STONE_PRICE)


def _mart_line(st, town: str) -> str:
    plan = balls_to_buy(st, f"{town}_Mart")
    if not plan:
        return ""
    if st.map_name == town:
        return f"go_to {town}_Mart first and use buy with item {plan[0]} and quantity {plan[1]}."
    return f"use buy with item {plan[0]} and quantity {plan[1]}, then leave with go_to {town}."


def _celadon(st, stage: str) -> str:
    """무지개시티: 저택 뒷문 -> 옥상 방의 이브이, 백화점 4층의 불꽃의돌. 저택 앞문의 계단은 옥상 방으로 이어지지 않는다"""
    from .guide import _celadon_sw_closed, _exit_open, _hurt, _potion_plan
    here = st.map_name
    eevee = EEVEE in missing(st) and not st.story.get("got_eevee")
    stone = _needs_fire_stone(st)
    if here == "CeladonCity":
        if stage not in ("hideout", "tower") or _hurt(st) or _celadon_sw_closed(st):
            return ""
        if eevee:
            return (f"get EEVEE first (a gift, it becomes FLAREON): go_to {MANSION}1F at x=30, y=4 (the BACK door of "
                    "the big mansion).")
        return f"buy a FIRE STONE first: go_to {STORE}1F at x=11, y=14 (the big store)." if stone else ""
    if here == MANSION + "1F":
        if not _exit_open(st, 4, 2):
            return ""                                  # 앞문 쪽: TEA 를 받는 곳 (원래 안내)
        return f"go_to {MANSION}2F at x=4, y=2 (the stairs)." if eevee else "go_to CeladonCity at x=2, y=1 (the back door)."
    if here == MANSION + "2F" and _exit_open(st, 4, 2):
        return f"go_to {MANSION}3F at x=2, y=2 (the stairs)." if eevee else f"go_to {MANSION}1F at x=4, y=2 (the stairs)."
    if here == MANSION + "3F" and _exit_open(st, 2, 2):
        return f"go_to {MANSION}Roof at x=4, y=2 (the stairs)." if eevee else f"go_to {MANSION}2F at x=2, y=2 (the stairs)."
    if here == MANSION + "Roof" and _exit_open(st, 4, 2):
        return (f"go_to {MANSION}RoofRoom at x=2, y=12 (the door)." if eevee
                else f"go_to {MANSION}3F at x=4, y=2 (the stairs).")
    if here == MANSION + "RoofRoom":
        return ("go_to Poke Ball at x=7, y=3 and press A: EEVEE is inside." if eevee
                else f"go_to {MANSION}Roof at x=4, y=7 (the door at the bottom).")
    if here.startswith(STORE):
        floor = here[len(STORE):]
        if floor == "1F" and stone:
            return f"go_to {STORE}2F at x=4, y=2 (the stairs up)."
        if floor == "2F" and stone and not _potion_plan(st, here):
            return f"go_to {STORE}3F at x=9, y=2 (the stairs up): the FIRE STONE is sold on 4F."
        if floor == "3F":
            return (f"go_to {STORE}4F at x=3, y=2 (the stairs up)." if stone
                    else f"go_to {STORE}2F at x=9, y=2 (the stairs down).")
        if floor == "4F":
            return ("use buy with item FIRE STONE and quantity 1." if stone
                    else f"go_to {STORE}3F at x=3, y=2 (the stairs down).")
        if stage == "tower" and floor in ("1F", "2F"):
            return "go_to CeladonCity (the door at the bottom)." if floor == "1F" else f"go_to {STORE}1F at x=3, y=2 (the stairs down)."
    return ""


def line(stage: str, st) -> str:
    """RIGHT NOW 안내를 대신할 한 줄 ('' = 원래 공략대로)"""
    if not WANT:
        return ""
    from .guide import _flute_first, _hurt
    here = st.map_name
    if stage == "misty":
        if here in ("PewterCity", "PewterCity_Mart") and not (here == "PewterCity" and _hurt(st)):
            return _mart_line(st, "PewterCity")
        if here == "Route3" and hunting(st):
            return ("catch a NIDORAN♂ here (it becomes NIDOKING): walk in the tall grass (x=34..45, y=13) and use catch "
                    "when one appears.")
        if here == "MtMoon_1F" and NIDORAN in WANT and not st.story.get("moon_stone"):
            return "pick up the MOON STONE first (it makes NIDOKING): go_to Poke Ball at x=3, y=2 and press A."
    if stage == "koga" and here in ("LavenderTown", "LavenderTown_Mart") and not _flute_first(st) and not _hurt(st):
        return _mart_line(st, "LavenderTown")
    if here.startswith("CeladonCity") and not re.search(r"_(?:Gym|GameCorner|PokemonCenter_1F)$", here):
        return _celadon(st, stage)
    return ""
