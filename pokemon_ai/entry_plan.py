"""스타팅별 추천 엔트리 (사용자: '3회차에 추천 엔트리 넣기').

공략 사이트 (Game8 등) 의 추천을 파이어레드에서 통신교환 없이 구할 수 있는 것으로 맞춘 목록이다. 스타팅을 받기 전부터
지켜본 판에서만 켜진다 (begin): 이미 진행 중인 판은 전과 똑같이 한다. AI 하나가 프로세스 하나라 guide.STARTER 처럼
모듈 전역으로 둔다. 좌표와 길은 pret map.json + map.bin 의 BFS 로 확인했다.
"""

from __future__ import annotations

import re
from pathlib import Path

NIDORAN, SNORLAX, LAPRAS, EEVEE, PARAS, DODUO, PIKACHU = 32, 143, 131, 133, 46, 84, 25
# 진화 계열의 첫 번호 -> 같은 계열로 치는 번호들
LINES = {1: (1, 2, 3), 4: (4, 5, 6), 7: (7, 8, 9), NIDORAN: (32, 33, 34), SNORLAX: (143,), LAPRAS: (131,),
         EEVEE: (133, 136), PARAS: (46, 47), DODUO: (84, 85), PIKACHU: (25, 26)}
NAMES = {1: "VENUSAUR", 4: "CHARIZARD", 7: "BLASTOISE", NIDORAN: "NIDOKING", SNORLAX: "SNORLAX", LAPRAS: "LAPRAS",
         EEVEE: "FLAREON", PARAS: "PARASECT", DODUO: "DODRIO", PIKACHU: "RAICHU"}
# 사용자: '썬더 필수였던걸 빼자, 추천하는 파티만 데려가고' -> Game8 의 팀 그대로. 이상해꽃 팀의 망나뇽만 라프라스로 바꿨다
# (미뇽은 사파리존 낚시로만 나오고 Lv55 에야 망나뇽이 된다). 앞의 3마리 = 센 3마리만 키우는 판 (team core): 사천왕
# 모의전에서 추천 목록의 두 마리 조합 가운데 가장 멀리 간 것. 6마리 모두 = 균등하게 키우는 판 (team even)
PLANS = {"BULBASAUR": (1, LAPRAS, SNORLAX, NIDORAN, EEVEE, PARAS),
         "CHARMANDER": (4, LAPRAS, PIKACHU, NIDORAN, SNORLAX, PARAS),
         "SQUIRTLE": (7, SNORLAX, DODUO, NIDORAN, PIKACHU, PARAS)}
# 돌을 써야 하는 포켓몬
STONES = {33: "MOON STONE", 133: "FIRE STONE", 25: "THUNDER STONE"}
MARK = "entry_plan.on"
# 풀숲에서 기다리는 곳: 맵 -> (계열, 단계들, 걸을 줄, 이만큼 돌아도 없으면 그만둠, 안내에 쓸 이름). pret wild_encounters:
# 피카츄 5%, 니드런♂ 14%, 두두 35%. 줄은 pret map.bin 의 풀숲 (들어온 쪽에서 가까운 곳)
SPOTS = {"ViridianForest": (PIKACHU, ("brock",), [(x, 56) for x in range(31, 42)], 60, "PIKACHU"),
         "Route3": (NIDORAN, ("misty",), [(x, 13) for x in range(34, 46)], 40, "NIDORAN♂"),
         "Route16": (DODUO, ("hideout", "tower"), [(x, 6) for x in range(33, 42)], 40, "DODUO")}
STORE = "CeladonCity_DepartmentStore_"
MANSION = "CeladonCity_Condominiums_"
STONE_PRICE = 2100

WANT: tuple = ()           # 이 판이 모을 계열 (비어 있으면 꺼짐)
BOXED: set = set()         # PC 박스에 있는 포켓몬 번호 (agent 가 채운다)
HUNTS: dict = {}          # 맵 -> 풀숲을 돈 횟수


def begin(workdir: Path, starter: str, team: str, st=None) -> None:
    """스타팅을 받기 전의 판이면 표시를 남기고 켠다. 표시가 있는 판은 다시 켜도 이어서 켜진다"""
    global WANT
    if WANT or starter not in PLANS:
        return
    mark = Path(workdir) / MARK
    story = getattr(st, "story", None) or {}
    fresh = st is not None and bool(story) and not story.get("starter") and not st.party and not st.in_battle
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


def hunting(st, spot: str = "") -> bool:
    """이 맵 (또는 spot) 의 풀숲에서 추천 포켓몬을 기다릴지"""
    from .guide import cut_catch_hp_ok
    spot = spot or st.map_name
    if spot not in SPOTS or not WANT:
        return False
    return (SPOTS[spot][0] in missing(st) and HUNTS.get(spot, 0) < SPOTS[spot][3] and _balls(st) > 0
            and cut_catch_hp_ok(st))


def _will_hunt(st, spot: str) -> bool:
    return SPOTS[spot][0] in missing(st) and HUNTS.get(spot, 0) < SPOTS[spot][3]


def balls_to_buy(st, mart: str) -> tuple | None:
    """추천 포켓몬을 잡으러 가기 전에 살 공"""
    money = getattr(st, "money", 0)
    snorlax = SNORLAX in missing(st) and not st.story.get("snorlax12")
    if mart == "ViridianCity_Mart" and _will_hunt(st, "ViridianForest"):
        item, price, goal, keep = "POKE BALL", 200, 6, 300
    elif mart == "PewterCity_Mart" and _will_hunt(st, "Route3"):
        item, price, goal, keep = "POKE BALL", 200, 8, 600
    elif mart == "LavenderTown_Mart" and (snorlax or _will_hunt(st, "Route16")):
        # 잠만보는 포획률 25 라 넉넉히. 처음 지날 때 (민화 단계) 는 두두 몫만
        item, price, goal, keep = "GREAT BALL", 600, 12 if snorlax and st.story.get("poke_flute") else 6, 1500
    else:
        return None
    n = min(goal - _balls(st), (money - keep) // price)
    return (item, n) if n >= 2 else None


def _stone_to_buy(st) -> str:
    """백화점 4층에서 살 진화의돌 ('' = 없음)"""
    owned = {m.species_id for m in st.party} | BOXED
    if getattr(st, "money", 0) < STONE_PRICE:
        return ""
    return next((STONES[s] for s in (133, 25) if s in owned and line_of(s) in WANT and not _bag(st).get(STONES[s])
                 and not owned & set(LINES[line_of(s)][1:])), "")


def stone_for(mon) -> str:
    """지금 써도 되는 진화의돌. 라이츄는 기술을 더 배우지 않으니 피카츄가 10만볼트 (Lv26) 를 배운 뒤에"""
    if not line_of(mon.species_id):
        return ""
    if mon.species_id == 25 and mon.level < 30 and not any(mv.id == 85 for mv in mon.moves):
        return ""
    return STONES.get(mon.species_id, "")


def _mart_line(st, town: str) -> str:
    plan = balls_to_buy(st, f"{town}_Mart")
    if not plan:
        return ""
    if st.map_name == town:
        return f"go_to {town}_Mart first and use buy with item {plan[0]} and quantity {plan[1]}."
    return f"use buy with item {plan[0]} and quantity {plan[1]}, then leave with go_to {town}."


def _celadon(st, stage: str) -> str:
    """무지개시티: 저택 뒷문 -> 옥상 방의 이브이, 백화점 4층의 불꽃의돌. 저택 앞문의 계단은 옥상 방으로 이어지지 않는다"""
    from .guide import _celadon_sw_closed, _exit_open, _hurt, _knows_cut, _potion_plan
    here = st.map_name
    eevee = EEVEE in missing(st) and not st.story.get("got_eevee")
    stone = _stone_to_buy(st)
    if here == "CeladonCity":
        if stage not in ("hideout", "tower") or _hurt(st) or _celadon_sw_closed(st):
            return ""
        if eevee:
            return (f"get EEVEE first (a gift, it becomes FLAREON): go_to {MANSION}1F at x=30, y=4 (the BACK door of "
                    "the big mansion).")
        if stone:
            return f"buy a {stone} first: go_to {STORE}1F at x=11, y=14 (the big store)."
        return ("catch a DODUO first (it becomes DODRIO): go_to WEST (Route 16)." if hunting(st, "Route16") and _knows_cut(st)
                else "")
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
            return f"go_to {STORE}3F at x=9, y=2 (the stairs up): the {stone} is sold on 4F."
        if floor == "3F":
            return (f"go_to {STORE}4F at x=3, y=2 (the stairs up)." if stone
                    else f"go_to {STORE}2F at x=9, y=2 (the stairs down).")
        if floor == "4F":
            return (f"use buy with item {stone} and quantity 1." if stone
                    else f"go_to {STORE}3F at x=3, y=2 (the stairs down).")
        if stage == "tower" and floor in ("1F", "2F"):
            return "go_to CeladonCity (the door at the bottom)." if floor == "1F" else f"go_to {STORE}1F at x=3, y=2 (the stairs down)."
    return ""


def line(stage: str, st) -> str:
    """RIGHT NOW 안내를 대신할 한 줄 ('' = 원래 공략대로)"""
    if not WANT:
        return ""
    from .guide import _exit_open, _flute_first, _hurt, _knows_cut, cut_catch_hp_ok
    here = st.map_name
    if stage == "brock":
        if here in ("ViridianForest", "Route2_ViridianForest_SouthEntrance", "Route2") and _will_hunt(st, "ViridianForest") \
                and _balls(st) and not cut_catch_hp_ok(st) and (here != "Route2" or st.y > 40):
            # 피카츄를 기다리다 다치면 바로 아래 상록시티로 (숲을 지나 회색시티까지는 멀다)
            return ("your Pokemon are hurt: go_to " + {"ViridianForest": "Route2_ViridianForest_SouthEntrance",
                    "Route2": "SOUTH"}.get(here, "Route2") + ", back to the Viridian City Pokemon Center.")
        if here == "ViridianCity" and _will_hunt(st, "ViridianForest") and _hurt(st):
            return "your Pokemon are hurt: go_to ViridianCity_PokemonCenter_1F and talk to the Nurse first."
        if here in ("ViridianCity", "ViridianCity_Mart"):
            return _mart_line(st, "ViridianCity")
    spot = SPOTS.get(here)
    if spot and stage in spot[1]:
        grass, name = spot[2], spot[4]
        if hunting(st) and (here != "Route16" or st.y <= 10):
            return (f"catch a {name} here (it becomes {NAMES[spot[0]]}): walk in the tall grass (x={grass[0][0]}.."
                    f"{grass[-1][0]}, y={grass[0][1]}) and use catch when one appears.")
        if here == "Route16":
            tree = "go_to small tree (needs CUT) at x=41, y=11, press A and answer YES to cut it"
            if hunting(st) and _knows_cut(st):
                return f"DODUO live in the grass on the north side: {tree}, then go_to Route16 at x=41, y=8."
            return (f"go back: go_to EAST (Celadon City). If the small tree is in the way, {tree} first.")
    if stage == "misty":
        if here in ("PewterCity", "PewterCity_Mart") and not (here == "PewterCity" and _hurt(st)):
            return _mart_line(st, "PewterCity")
        if here == "MtMoon_1F" and NIDORAN in WANT and not st.story.get("moon_stone"):
            return "pick up the MOON STONE first (it makes NIDOKING): go_to Poke Ball at x=3, y=2 and press A."
    if (stage in ("erika", "koga") and here in ("LavenderTown", "LavenderTown_Mart") and not _hurt(st)
            and not (stage == "koga" and _flute_first(st))):
        return _mart_line(st, "LavenderTown")
    if here.startswith("CeladonCity") and not re.search(r"_(?:Gym|GameCorner|PokemonCenter_1F)$", here):
        return _celadon(st, stage)
    return ""
