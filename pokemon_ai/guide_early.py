"""파이어레드 길 안내 1: 태초마을에서 갈색시티 체육관까지 (guide.STAGE_NOW 를 채운다)"""

from __future__ import annotations

import re

from . import entry_plan, guide
from .guide import (
    GYM_ACE, gym_train_level, loss_level, STAGE_NOW, _badly_hurt, _center, _edge_open, _exit_open, _gym, _hurt, _mart_before_gym, _not_ready,
    _potion_plan, _s, _supplies_stop, _town_with_gym)


# pret data/maps/ViridianCity_Mart/scripts.inc: 상점에 처음 들어가면 점원이 먼저 불러서 소포를 자동으로 준다
PARCEL_GET = ("You do NOT have OAK'S PARCEL yet. If you are still in Oak's lab, leave through the EXIT at the bottom. "
              "Go NORTH: go_to NORTH in Pallet Town (Route 1), go_to NORTH again on Route 1 (Viridian City), then "
              "go_to ViridianCity_Mart (the Poke Mart, blue roof). Just walking in starts a scene: the clerk calls you "
              "and gives you the parcel. Press A through the text.")
PARCEL_DELIVER = ("You HAVE OAK'S PARCEL. Do not stay in the Mart. Take it back to Professor Oak: in the Mart go_to "
                  "ViridianCity (exit), in Viridian City go_to SOUTH (Route 1), on Route 1 go_to SOUTH (Pallet Town), "
                  "then go_to PalletTown_ProfessorOaksLab and go_to Professor Oak. He takes the parcel and gives you "
                  "a Pokedex.")


# 피드백(16:30): 소포 없이 연구소 앞에서 'Go NORTH' 를 보고 walk UP 1 -> 바로 위 연구소 문으로 다시 들어감,
# 연구소 안에서는 'leave' 를 보고 다시 나감 -> 몇 시간 동안 들락날락. 작은 모델에게는 지금 맵에서 할 일 하나만 준다.
PARCEL_GET_NOW = {
    "PalletTown_ProfessorOaksLab": "you are in Oak's lab, but you cannot deliver anything yet. Leave: go_to PalletTown.",
    "PalletTown": "use go_to NORTH (it walks around the buildings to Route 1). Do NOT walk UP into the lab door "
                  "or any house door: that just goes back inside.",
    "Route1": "use go_to NORTH (to Viridian City). Wild battles may start in the grass: win or RUN, then go_to NORTH again.",
    "ViridianCity": "use go_to ViridianCity_Mart (the Poke Mart). Walking in starts the parcel scene.",
    "ViridianCity_Mart": "press A through the clerk's text: he gives you the parcel.",
}
PARCEL_DELIVER_NOW = {
    "ViridianCity_Mart": "leave the Mart: go_to ViridianCity.",
    "ViridianCity": "use go_to SOUTH (to Route 1). Do NOT enter buildings here.",
    "Route1": "use go_to SOUTH (to Pallet Town).",
    "PalletTown": "use go_to PalletTown_ProfessorOaksLab (Oak's lab, the big building).",
    "PalletTown_ProfessorOaksLab": "use go_to Professor Oak, then press A through his text. Do NOT walk DOWN: "
                                   "the mat at the bottom takes you back outside.",
}


def _lab_starter(st) -> str | None:
    from .personas import STARTER_BALL_X
    scene = (getattr(st, "puzzle", None) or {}).get("lab_scene")
    if scene == 1:
        return "Professor Oak is talking: press A through his talk, then pick your starter."
    if scene is not None and scene < 2:
        # pret: 장면 변수가 2 가 되기 전엔 볼이 'Those are POKe BALLS' 만 말한다 -> 오박사가 데려오는 장면부터
        return ("the Poke Balls only say 'Those are POKe BALLS' until Professor Oak brings you here himself. "
                "Leave: go_to PalletTown, then go_to NORTH (the top edge of town). Oak stops you and walks you back "
                "to the lab; press A through his talk, then pick your starter.")
    if not guide.STARTER or guide.STARTER not in STARTER_BALL_X:
        return None
    others = ", ".join(f"{n} x={x}" for n, x in STARTER_BALL_X.items() if n != guide.STARTER)
    return (f"take {guide.STARTER}: go_to Poke Ball at x={STARTER_BALL_X[guide.STARTER]}, y=4, then choose YES. "
            f"(The other balls are {others}: if the game names a different Pokemon, choose NO.)")


STAGE_NOW.update({
    "starter": {
        "PalletTown_ProfessorOaksLab": _lab_starter,
        # 피드백(game3, 14:21): 1층 계단 (10,2) 에 선 채 LEFT -> 다시 2층, 2층에서 RIGHT -> 1층 ... 20분 반복.
        # pret PalletTown_PlayersHouse_1F/2F 계단은 둘 다 (10,2), 옆 계단이라 그 칸에서 좌우로 걸으면 바로 반대층으로
        "PalletTown_PlayersHouse_2F": "use go_to PalletTown_PlayersHouse_1F (the stairs at x=10, y=2).",
        "PalletTown_PlayersHouse_1F": lambda st: (
            "walk DOWN 1 first (walking LEFT or RIGHT on these stairs takes you back upstairs), then go_to PalletTown "
            "(the door at the bottom)." if (st.x, st.y) == (10, 2) else
            "use go_to PalletTown (the door at the bottom). Do not go back to the stairs."),
        "PalletTown": "use go_to NORTH (the top edge, toward Route 1): Professor Oak stops you and takes you to his lab.",
    },
    "brock": {
        "PalletTown": "use go_to NORTH (to Route 1). Do NOT walk UP into the lab door: that goes back inside.",
        "Route1": "use go_to NORTH (to Viridian City).",
        "ViridianCity": "use go_to NORTH (to Route 2). Heal first at the Pokemon Center if HP is low.",
        "Route2": "use go_to Route2_ViridianForest_SouthEntrance (the gate building to the north), then walk through it.",
        "Route2_ViridianForest_SouthEntrance": "use go_to ViridianForest (the exit at the top).",
        "ViridianForest": "keep going NORTH through the trees: use go_to Route2_ViridianForest_NorthEntrance.",
        "Route2_ViridianForest_NorthEntrance": "use go_to Route2 (the exit at the top), then go_to NORTH to Pewter City.",
    },
})


# 달맞이산: pret 맵 데이터로 사다리 연결과 각 층의 이어진 구역을 계산해 둔 길
# 1F (5,6) -> B1F (3,3) 구역 -> (22,18) -> B2F (25,21) 구역 -> (5,10) -> B1F (39,4) 구역 -> (45,4) Route4 동쪽
def _mt_moon_b1f(st):
    # pret 지도 + 타일 동작(한쪽 방향 막힘 포함)으로 다시 계산: B1F (17,5) 사다리는 B2F 동쪽 막다른 곳 (31,11) 로,
    # (26,36) 은 B2F (17,31) 막다른 곳으로 간다. 진짜 길은 1F (5,6) -> B1F (3,3) 구역의 (22,18) 뿐
    back = " to climb back to 1F, then go_to MtMoon_B1F at x=5, y=6 (the ladder in the top-left of 1F)."
    for (x, y, how) in ((45, 4, "go_to Route4 at x=45, y=4: the way OUT to Route 4 and Cerulean City."),
                        (22, 18, "go_to MtMoon_B2F at x=22, y=18 (ladder down; the right way to the fossils)."),
                        (25, 4, "this part only leads to a dead end below. go_to MtMoon_1F at x=25, y=4" + back),
                        (43, 21, "this part only leads to a dead end below. go_to MtMoon_1F at x=43, y=21" + back)):
        if _exit_open(st, x, y):
            return how
    return "find a ladder in the Nearby list and use go_to with it."


def _mt_moon_b2f(st):
    if _exit_open(st, 5, 10):
        return ("go_to MtMoon_B1F at x=5, y=10 (ladder on the far left; it leads to the exit). A Super Nerd guards "
                "two fossils on the way: beat him and take one fossil.")
    # 피드백(스크린샷): 동쪽 (31,11) 구역은 14번째 줄이 '북쪽에서 못 들어감' 이라 남쪽으로 못 내려간다 = 막다른 곳.
    # 화석 쪽은 B1F (22,18) 사다리로 내려온 (25,21) 구역에서만 갈 수 있다
    for (x, y) in ((31, 11), (17, 31)):
        if _exit_open(st, x, y) and not _exit_open(st, 25, 21):
            return (f"this part is a DEAD END (it does not connect to the fossils or the exit). go_to MtMoon_B1F at "
                    f"x={x}, y={y} to climb back, go up to 1F, take the top-left ladder (x=5, y=6) down to B1F and then "
                    "the ladder at x=22, y=18 down to here.")
    # 피드백(game3 STUCK, B2F (13,14)): 화석 두 개가 북쪽 통로 (13,7)(14,7) 를 막고 있다 (pret MtMoon_B2F).
    # 과학자(미구엘)를 이기고 화석 하나를 가져가야 길이 열린다
    if (getattr(st, "puzzle", None) or {}).get("nerd_beaten"):
        # 피드백(3회차 game3 STUCK): 이미 이긴 과학자에게 6번 말을 걸었다 ('skip if already beaten' 을 모델이 못 가림)
        return ("the scientist is beaten, do not talk to him again. go_to Fossil at x=13, y=7, press A and answer YES (A) "
                "to take it. That opens the path to the exit ladder (x=5, y=10).")
    return ("two FOSSILS block the only path to the exit. go_to person at x=13, y=11 (the scientist) and press A "
            "through his battle (skip if already beaten). Then go_to Fossil at x=13, y=7, press A and answer YES (A) "
            "to take it. Do NOT climb the ladder: the exit ladder (x=5, y=10) opens after you take a fossil.")


# 피드백: 체육관 안(웅 바로 앞)에서 'go_to PokemonCenter' 40번 -> 지금 맵 기준으로 할 일 하나
STAGE_NOW["brock"].update({
    "PewterCity": _town_with_gym("PewterCity_PokemonCenter_1F", "PewterCity_Gym", "PewterCity_Mart"),
    "PewterCity_Mart": _mart_before_gym("PewterCity"),
    "PewterCity_Gym": _gym("PewterCity", "Brock"),
    "PewterCity_PokemonCenter_1F": _center("PewterCity"),
})


# pret data/maps/Route11/map.json 에서 제자리에 서 있는 트레이너 (Lv17~21), 값은 opponents.h 번호.
# 걸어 다니는 DAVE (28,10) / YASU (50,14) 는 자리가 바뀌어 뺐다 (지나가다 눈에 띄면 배틀)
ROUTE11_TRAINERS = {(19, 8): 97, (16, 17): 258, (31, 8): 98, (32, 18): 222, (38, 15): 259, (42, 8): 221,
                    (50, 4): 261, (57, 16): 260}


def route11_level(st) -> int:
    """11번도로에서 키울 목표 레벨 (0 = 필요 없음): 이슬에게 진 팀, 그리고 마티스에게 일곱 번 넘게 진 팀
    (3회차 game3 의 다섯 번은 다친 채 상처약 없이 진 것이라, 먼저 준비하고 다시 붙는다)"""
    if "Cascade" not in (getattr(st, "badges", None) or []):
        return loss_level(st, "CeruleanCity_Gym")
    return loss_level(st, "VermilionCity_Gym") if guide.GYM_LOSSES.get("VermilionCity_Gym", 0) >= 7 else 0


def route11_left(st) -> list:
    """11번도로에서 더 싸울 트레이너 (레벨이 됐거나 플래그를 못 읽으면 없음)"""
    beaten = (getattr(st, "puzzle", None) or {}).get("r11_beaten")
    team = "Cascade" in (getattr(st, "badges", None) or []) and entry_plan.low(st, "surge")
    if beaten is None or not (route11_level(st) or team):
        return []
    return [xy for xy in ROUTE11_TRAINERS if xy not in beaten and xy not in guide.ROUTE11_SKIP]


def misty_grind(st) -> int:
    """피드백(game2): 11번도로 트레이너를 다 이기고 Lv31~32 로 가도 6번째 패배 (스타미를 15/56 까지 깎았는데 이슬이 회복).
    풀/전기 공격기가 없는 팀이 5번 넘게 졌으면 더 키운다. 리자드는 Lv36 에 리자몽 + 날개치기 (pret LEARNSET).
    돌려주는 값 = 목표 레벨 (0 = 필요 없음)"""
    party = getattr(st, "party", []) or []
    lost = guide.GYM_LOSSES.get("CeruleanCity_Gym", 0)
    if not party or lost < 5 or not _s(st, "hm01") or "Cascade" in (getattr(st, "badges", None) or []):
        return 0
    if any(mv.power and mv.type in ("GRASS", "ELECTR", "ELECTRIC") for m in party for mv in m.moves):
        return 0
    top = max(party, key=lambda m: m.level)
    need = 36 if top.species_id == 5 else min(36, GYM_ACE["CeruleanCity_Gym"] + 2 + 2 * lost)
    return need if top.level < need else 0


def _route11_goal(st) -> str:
    need = route11_level(st)
    return f"your strongest Pokemon is Lv{need}" if need else f"you have {entry_plan.low_text(st, 'surge')}"


def _route11_misty(st):
    """이슬 단계와 마티스 단계에서 같이 쓴다"""
    if route11_left(st) and not _badly_hurt(st):
        x, y = route11_left(st)[0]
        return (f"train here: battle the trainers on this road until {_route11_goal(st)}. go_to person at x={x}, y={y} (it walks to the next trainer).")
    return "go_to WEST (Vermilion City)."


def _vermilion_misty(st):
    stop = _supplies_stop(st, "VermilionCity", "Misty is next")
    if stop:
        return stop
    if route11_left(st):
        return ("train before Misty: go_to EAST (Route 11) and battle the trainers there until your strongest Pokemon "
                f"is Lv{loss_level(st, 'CeruleanCity_Gym')}.")
    if misty_grind(st):
        return (f"train before Misty: go_to NORTH (Route 6) and battle in the tall grass until your strongest Pokemon is "
                f"Lv{misty_grind(st)}.")
    return "go_to NORTH (Route 6), then back to Cerulean City to battle Misty."


def _cerulean_misty(st):
    need = gym_train_level(st, "CeruleanCity_Gym")
    if need and not _hurt(st):
        return (f"you lost to Misty before: train first. go_to NORTH (Route 24, the bridge) and beat its trainers "
                f"for EXP until your strongest Pokemon is Lv{need}. The last one gives a NUGGET (sell it for money).")
    return _town_with_gym("CeruleanCity_PokemonCenter_1F", "CeruleanCity_Gym", "CeruleanCity_Mart")(st)


def _route24_train(st):
    need = gym_train_level(st, "CeruleanCity_Gym")
    if need and _hurt(st):
        return "your Pokemon are hurt: go_to SOUTH (Cerulean City) and heal at the Pokemon Center, then come back."
    if need:
        # 피드백(game2/4): '다치면 SOUTH' 문장 때문에 안 다쳐도 마을로 돌아가 경계에서 왕복 -> 다쳤을 때만 말한다
        # 피드백(game4 STUCK): Route24 엔 북쪽 출구가 없다 (pret: 남 Cerulean, 동 Route25). 'go_to NORTH' no route 6번
        # -> 다리를 따라 위로 가서 오른쪽 끝의 Route25 를 목표로 (가는 길에 다리 트레이너 5명)
        return (f"train here: go_to Route25 (up over the bridge, then east at the top; trainers battle you on the way) "
                f"and keep battling until your strongest Pokemon is Lv{need}. Do not go back to Cerulean City before that.")
    return "go_to SOUTH (Cerulean City) and battle Misty in the gym."


# pret data/maps/Route25/map.json 트레이너 (TRAINER_TYPE_NORMAL) 자리, data/layouts/Route25/map.bin MB_TALL_GRASS
# 값은 opponents.h 트레이너 번호 (이긴 표시 = 플래그 0x500 + 번호)
ROUTE25_TRAINERS = {(11, 4): 182, (18, 2): 93, (17, 7): 184, (22, 4): 94, (22, 8): 153, (27, 9): 183,
                    (28, 4): 471, (36, 4): 95, (42, 5): 125}
ROUTE25_GRASS = [(x, 4) for x in range(1, 9)]


def route25_next_trainer(st) -> str:
    """동쪽에 남은 다음 트레이너 (주변 목록에 있는 것). 피드백(game2/4): 'go_to EAST' 는 25번도로에 동쪽 출구가 없어 no route"""
    beaten = (getattr(st, "puzzle", None) or {}).get("beaten")   # None = 못 읽음 -> 동쪽으로만
    best = None
    for n in getattr(st, "nearby", []) or []:
        m = re.match(r"person at x=(\d+), y=(\d+)", n)
        if not m:
            continue
        x, y = int(m.group(1)), int(m.group(2))
        fresh = x > st.x + 1 if beaten is None else (x, y) not in beaten
        if (x, y) in ROUTE25_TRAINERS and fresh and (best is None or x < best[0]):
            best = (x, y)
    return f"person at x={best[0]}, y={best[1]}" if best else ""


def _route25_train(st):
    need = gym_train_level(st, "CeruleanCity_Gym")
    if need and not _hurt(st):
        nxt = route25_next_trainer(st)
        if nxt:
            return (f"train here: go_to {nxt} (a trainer you have not beaten yet) and battle; go on trainer by "
                    f"trainer until your strongest Pokemon is Lv{need}.")
        return (f"train here: the trainers are done, so battle wild Pokemon in the tall grass at the west end "
                f"(x=1..8, y=3..4): walk LEFT and RIGHT in it until your strongest "
                f"Pokemon is Lv{need}.")
    return "go_to WEST (Route 24), then back south over the bridge to Cerulean City."


def _pewter_before_mt_moon(st):
    """피드백(game1): 달맞이산 B2F 에서 회복약 0개 ($5192), 이상해씨 하나 남고 기술 PP 도 0 -> 동굴은 길고 포켓몬센터가 멀다.
    들어가기 전에 회색시티 상점에서 상처약을 산다"""
    if _hurt(st):
        return "your Pokemon are hurt: go_to PewterCity_PokemonCenter_1F and talk to the Nurse first."
    plan = _potion_plan(st, "PewterCity_Mart")
    if plan:
        return (f"Mt. Moon is a long cave with no Pokemon Center inside: go_to PewterCity_Mart first and use buy with "
                f"item {plan[0]} and quantity {plan[1]}.")
    return "use go_to EAST (to Route 3)."


STAGE_NOW["misty"] = {
    "PewterCity": _pewter_before_mt_moon,
    "PewterCity_Mart": _mart_before_gym("PewterCity"),
    "Route3": "use go_to NORTH (to Route 4 and the Mt. Moon cave). Trainers here will battle you.",
    "Route4": lambda st: ("use go_to MtMoon_1F (the cave entrance). There is a Pokemon Center next to it."
                          if st.x < 26 else "use go_to EAST (to Cerulean City)."),
    "Route4_PokemonCenter_1F": "heal with the Nurse if needed, then leave: go_to Route4.",
    "MtMoon_1F": "use go_to MtMoon_B1F at x=5, y=6 (the ladder in the top-left of the cave).",
    "MtMoon_B1F": _mt_moon_b1f,
    "MtMoon_B2F": _mt_moon_b2f,
    # 피드백(game2/4): 회복약 없이 이슬에게 전멸 -> 웅/이슬 전에도 그 마을 상점에서 회복약을 산다
    "CeruleanCity": _cerulean_misty,
    "Route24": _route24_train,
    "Route25": _route25_train,
    "CeruleanCity_Mart": _mart_before_gym("CeruleanCity"),
    "CeruleanCity_Gym": _gym("CeruleanCity", "Misty"),
    "CeruleanCity_PokemonCenter_1F": _center("CeruleanCity"),
    "PewterCity_PokemonCenter_1F": _center("PewterCity"),
}


# pret data/maps/Route25_SeaCottage: 빌은 처음에 픽시(포켓몬 모습, (10,6))로 있다. 말 걸고 YES -> 빌이 전송기로 들어감
# -> PC (표지판 이벤트 (4,5), 위를 보고 A) 로 분리 실행 -> 사람 빌이 나옴 -> 다시 말 걸면 배표
def _sea_cottage(st):
    near = getattr(st, "nearby", []) or []
    if any(n.startswith("Pokemon at x=10, y=6") for n in near):
        return ("the Pokemon at x=10, y=6 IS Bill (he turned into a Pokemon). go_to Pokemon at x=10, y=6, press A "
                "through his talk and answer YES (A).")
    if any(n.startswith("Bill at") for n in near):
        return "go_to Bill and press A through his text: he gives you the S.S. TICKET."
    return ("Bill went into the machine. go_to sign at x=4, y=5 (Bill's PC on the left wall), press A and keep pressing "
            "A through the text to run the separation. Then talk to Bill when he comes out.")


STAGE_NOW.setdefault("bill", {})["Route25_SeaCottage"] = _sea_cottage
# 피드백(game2): 24번도로 (11,15) 에서 'go_to Route25' no route 반복. pret Route24: 다리 끝 (10..11,15) 을 밟으면 로켓단
# (12,15) 이 말을 걸고 배틀 (지면 다시 밟을 때 또). 다리 위에서 위로 y=9 까지 간 뒤 오른쪽 끝이 25번도로
def _bill_road(way_back: str, text: str, near_end: int = 99):
    """피드백(3회차 game2): 25번도로에서 리자드가 거의 쓰러질 HP 와 불꽃세례 PP 0 으로 다음 트레이너에게 가서 전멸 ($4436, 상처약
    0개). 많이 다쳤으면 블루시티 센터로 돌아간다 (이긴 트레이너는 다시 싸우지 않는다). 마지막 트레이너 (42,5) 를 지났으면 그냥 간다"""
    return lambda st: (f"your team is badly hurt: go_to {way_back} and heal at the Cerulean City Pokemon Center before "
                       "the next trainers." if getattr(st, "party", None) and _badly_hurt(st) and st.x < near_end else text)


STAGE_NOW["bill"].update({
    "CeruleanCity": lambda st: (_supplies_stop(st, "CeruleanCity", "many trainers are ahead")
                                or "go_to NORTH (Route 24, the bridge above the city)."),
    "CeruleanCity_Gym": "leave the gym for now: go_to CeruleanCity.",
    "Route24": _bill_road("SOUTH (Cerulean City)",
                          "walk north over the bridge (5 trainers). At the end a man (Team Rocket) talks to you: press A "
                          "through his text and beat him. Then go UP to the wide path (y=9) and go_to EAST (Route 25)."),
    "Route25": _bill_road("WEST (Route 24)", "go_to Route25_SeaCottage (Bill's house at the far east end of Route 25).", 43),
})


# pret data/maps/CeruleanCity: 남쪽 길(Route 5)은 (26,32) Cut 나무가 막고 있고, 도둑맞은 집(House2, 문 (30,11))을
# 지나 뒷문 (31,8) 로 나가 동쪽 가장자리(x=39~40)로 내려가야 이어진다. 피드백(game3): 'go_to Route5' no route 반복
def _behind_house(st) -> bool:
    """피드백(game3 STUCK): (28,2) 는 집들 위쪽 길이지 뒷마당이 아닌데 좌표만 보고 '집 뒤' 라고 해 'go_to Route5' 40번.
    뒷마당이면 뒷문 (31,8) 이 걸어서 닿는다 -> 주변 목록의 그 문으로 판단 (목록이 없을 때만 좌표)"""
    for n in getattr(st, "nearby", []) or []:
        if n.startswith("EXIT (door/stairs/mat) at x=31, y=8"):
            return "no walkable path" not in n
    return getattr(st, "y", 99) <= 8 and 29 <= getattr(st, "x", 0) <= 36


def _cerulean_south(st):
    if _behind_house(st):
        # 피드백(game1/2): 뒷문으로 나와 (31,8) 에서 'walk DOWN' -> 바로 아래 (31,9) 가 다시 집으로 들어가는 문이라 왕복
        if any(n.startswith("Team Rocket member at x=33, y=6") for n in getattr(st, "nearby", []) or []):
            # pret CeruleanCity: 로켓단 (33,6) 이 한 칸 길을 막고 (33,5)/(33,7) 을 밟으면 배틀
            return ("you are BEHIND the house. The Team Rocket member at x=33, y=6 blocks the path: go_to Team Rocket "
                    "member at x=33, y=6 and beat him. Then go_to SOUTH down the east side of the city.")
        return ("you are BEHIND the house. Do NOT walk DOWN (the door right below you leads back into the house). "
                "go_to SOUTH: the path goes RIGHT along the back of the house, then down the east side of the city.")
    if _edge_open(st, "SOUTH"):
        return "go_to SOUTH (Route 5), then keep going south to Route 5 and the Underground Path building."
    if _hurt(st):
        return "your Pokemon are hurt: go_to CeruleanCity_PokemonCenter_1F and talk to the Nurse first."
    return ("the direct way south is blocked by a small tree. go_to CeruleanCity_House2 at x=30, y=11 (the house "
            "with the police officer in front), walk through it and leave by the hole in its back wall (top). "
            "Behind the house, beat the Team Rocket member, then the way SOUTH is down the east side.")


def _vermilion_before_ship(st):
    """피드백(game3): 상트앤호 라이벌전에서 전멸 -> 마지막으로 회복한 꽃님시티로 돌아감 ($10116, 상처약 0개).
    배에 타기 전에 갈색시티 센터에서 회복 (다시 깨어나는 곳도 여기로) 하고 상점에서 좋은상처약을 산다"""
    if _hurt(st):
        return "your Pokemon are hurt: go_to VermilionCity_PokemonCenter_1F and talk to the Nurse first."
    heal = getattr(st, "heal_map", "")
    if heal and not heal.startswith("Vermilion"):
        return ("go_to VermilionCity_PokemonCenter_1F and talk to the Nurse first: if you lose on the ship you "
                f"wake up there instead of back in {heal.split('_')[0]}.")
    plan = _potion_plan(st, "VermilionCity_Mart")
    if plan:
        return (f"before the ship (your rival battles you on board): go_to VermilionCity_Mart and use buy with item "
                f"{plan[0]} and quantity {plan[1]}.")
    return ("go_to SSAnne_Exterior at x=23, y=34 (the harbor at the bottom; the sailor checks your S.S. TICKET, "
            "press A through the text).")


def _rival_beaten(st) -> bool:
    return bool((getattr(st, "puzzle", None) or {}).get("rival_beaten"))


def _ship_retreat(st) -> bool:
    return bool(getattr(st, "party", None)) and not _rival_beaten(st) and _badly_hurt(st)


def _ship_2f(st):
    """피드백(game2/4): 라이벌을 이기고 그 자리 (30,6) 에서 '다쳤으니 heal 부터' -> heal 은 배틀 밖에서 안 되고 센터는
    이 맵에 없어 제자리. 이겼으면 다쳤어도 선장실 (30,2) 로, 싸우기 전에 많이 다쳤을 때만 배에서 내려 회복한다"""
    if _ship_retreat(st):
        return ("your team is badly hurt and your rival battles you in this corridor: go_to SSAnne_1F_Corridor at x=2, "
                "y=2 (the stairs at the far left), then leave the ship and heal in Vermilion City.")
    return ("go_to SSAnne_CaptainsOffice at x=30, y=2 (the door at the far right end)."
            + ("" if _rival_beaten(st) else " Your rival may stop you for a battle first."))


STAGE_NOW.setdefault("ssanne", {}).update({
    "CeruleanCity": _cerulean_south,
    "CeruleanCity_House2": "go_to CeruleanCity at x=4, y=1 (the hole in the back wall, at the top of the room).",
    # 피드백(game2): 배표를 받고 25번도로 (51,6) 에서 'go_to EXIT' 만 반복 (배표 단계에 이 맵 안내가 없었음)
    "Route25_SeaCottage": "you have the S.S. TICKET: leave with go_to Route25.",
    "Route25": "go_to WEST (Route 24), then back south over the bridge to Cerulean City.",
    "Route24": "go_to SOUTH (Cerulean City).",
    # 피드백(game3): 지하통로 입구에서 위아래로 걷기만 함. 좌표는 pret data/maps/*/map.json 의 warp_events
    "Route5": "go_to UndergroundPath_NorthEntrance (the small building at x=31, y=31). The gate straight south is "
              "closed, so take the Underground Path.",
    "UndergroundPath_NorthEntrance": "go_to UndergroundPath_NorthSouthTunnel (the stairs at x=7, y=4: stand on them "
                                     "and walk LEFT).",
    "UndergroundPath_NorthSouthTunnel": "go_to UndergroundPath_SouthEntrance (the stairs at the far south end, "
                                        "x=3, y=60). It is one long tunnel: keep going down.",
    "UndergroundPath_SouthEntrance": "go_to Route6 (the door at the bottom, y=8).",
    "Route6": "go_to SOUTH (Vermilion City).",
    "VermilionCity": _vermilion_before_ship,
    "VermilionCity_Mart": _mart_before_gym("VermilionCity"),
    "VermilionCity_PokemonCenter_1F": _center("VermilionCity"),
    "SSAnne_Exterior": lambda st: ("your team is badly hurt: go_to VermilionCity and heal at the Pokemon Center first."
                                   if _ship_retreat(st) else "go_to SSAnne_1F_Corridor (the ship's door)."),
    "SSAnne_1F_Corridor": lambda st: (
        "your team is badly hurt and your rival battles you upstairs: go_to SSAnne_Exterior (the door at the top "
        "right), then heal in Vermilion City." if _ship_retreat(st) else
        "go_to SSAnne_2F_Corridor at x=3, y=8 (the stairs on the left)."),
    "SSAnne_2F_Corridor": _ship_2f,
    "SSAnne_CaptainsOffice": "go_to person at x=5, y=4 (the Captain) and press A through all the text: he gives "
                             "you HM01 CUT.",
})


# 피드백(game1): 체육관에서 지고 마지막 센터(블루시티)로 돌아감 -> 서지 단계에 블루시티 안내가 없어 'learn' 만 반복.
# 블루시티~갈색시티 길 안내는 배표 단계와 같다
for _k in ("CeruleanCity", "CeruleanCity_House2", "Route5", "UndergroundPath_NorthEntrance",
           "UndergroundPath_NorthSouthTunnel", "UndergroundPath_SouthEntrance", "Route6"):
    STAGE_NOW.setdefault("surge", {}).setdefault(_k, STAGE_NOW["ssanne"][_k])
STAGE_NOW["surge"].setdefault("Route11", _route11_misty)
STAGE_NOW["surge"].setdefault("Route24", "go_to SOUTH (Cerulean City), then south to Vermilion City.")
STAGE_NOW["surge"].setdefault("Route25", "go_to WEST (Route 24), then south to Cerulean City and Vermilion City.")


# pret Route6 wild (FireRed): ODDISH/MEOWTH Lv10~16, 둘 다 HM01 을 배운다. data/layouts/Route6/map.bin MB_TALL_GRASS 줄
ROUTE6_GRASS = [(x, 17) for x in range(10, 18)]


def _cut_learner(st) -> bool:
    """피드백(game3): 어니부기+주뱃만 있어 HM01 을 받고도 'learn' 만 반복 (아무도 CUT 을 못 배움)"""
    from .agent_moves import MovesMixin
    return any(m.species_id in MovesMixin.CUT_SPECIES for m in getattr(st, "party", []) or [])


def _has_balls(st) -> bool:
    from .advisor import BALLS
    return any(n in BALLS and q > 0 for n, q in (getattr(st, "bag", {}) or {}).get("Poke Balls", []))


def need_cut_catch(st) -> bool:
    """서지 단계인데 CUT 을 아는 포켓몬도, 배울 수 있는 포켓몬도 없다"""
    return not _knows_cut(st) and not _cut_learner(st)


def cut_catch_hp_ok(st) -> bool:
    """6번도로 야생은 Lv10~16 -> 가장 센 포켓몬 HP 만 본다 (40% 이상)"""
    alive = [m for m in getattr(st, "party", []) or [] if m.hp > 0]
    top = max(alive, key=lambda m: m.level) if alive else None
    return top is not None and top.hp >= top.max_hp * 0.4


def _route6_surge(st):
    if need_cut_catch(st):
        if not cut_catch_hp_ok(st):
            # 피드백(game3 STUCK x3): 어니부기 HP 가 낮아 풀숲 걷기가 꺼졌는데 공략은 '잡아라' 만 -> 벽에 RIGHT 반복
            return ("your strongest Pokemon is low on HP: go_to SOUTH (Vermilion City) and heal at "
                    "VermilionCity_PokemonCenter_1F first, then come back here to catch an ODDISH or MEOWTH.")
        return ("catch an ODDISH or MEOWTH here (they learn CUT): walk in the tall grass and use catch when one "
                "appears.")
    return "go_to SOUTH (Vermilion City)."


def _knows_cut(st) -> bool:
    return any(mv.id == 15 for m in getattr(st, "party", []) or [] for mv in m.moves)


def _surge_prep(st) -> str:
    """피드백(3회차 game3): 돈 $7344 를 들고도 상처약 없이, 다친 채로 마티스와 싸워 두 번 넘게 짐 (마지막 라이츄 14/62).
    체육관 문 쪽은 나무 (19,24) 로 막힌 구역이라, 나무가 다시 생겼으면 그것부터 자른다"""
    if _not_ready(st):
        todo = "go_to VermilionCity_PokemonCenter_1F and talk to the Nurse"
        what = f"your Pokemon are hurt: {todo} first."
    elif plan := _potion_plan(st, "VermilionCity_Mart"):
        todo = f"go_to VermilionCity_Mart and use buy with item {plan[0]} and quantity {plan[1]}"
        what = f"before Lt. Surge: {todo}."
    elif route11_left(st):
        todo = "go_to EAST (Route 11)"
        what = f"train before Lt. Surge: {todo} and battle the trainers there until {_route11_goal(st)}."
    else:
        return ""
    if _exit_open(st, 14, 25) and not _exit_open(st, 15, 6) and not _exit_open(st, 29, 17):
        return ("the small tree at x=19, y=24 closes this area again: go_to small tree, press A and answer YES to cut "
                f"it, then {todo}.")
    return what


def _vermilion_surge(st):
    prep = _surge_prep(st) if _knows_cut(st) or _cut_learner(st) else ""
    if prep:
        return prep
    # pret VermilionCity map.json: 체육관 문 (14,25), 풀베기 나무 (19,24)
    # 피드백(game4): 체육관 문까지 이미 길이 있는데 나무 앞에서 A 만 반복 -> 길이 있으면 체육관부터
    if any("-> VermilionCity_Gym" in n and "walk:" in n for n in getattr(st, "nearby", []) or []):
        return "go_to VermilionCity_Gym (the door at x=14, y=25). The way is open."
    if not _knows_cut(st) and not _cut_learner(st):
        if not _has_balls(st):
            return ("nobody in your party can learn CUT: go_to VermilionCity_Mart and use buy with item POKE BALL and "
                    "quantity 5, then catch an ODDISH or MEOWTH on Route 6.")
        if not cut_catch_hp_ok(st):
            return ("nobody in your party can learn CUT, and your strongest Pokemon is low on HP: go_to "
                    "VermilionCity_PokemonCenter_1F first, then catch an ODDISH or MEOWTH on Route 6 (NORTH).")
        return ("nobody in your party can learn CUT (WARTORTLE/ZUBAT cannot): go_to NORTH (Route 6) and catch an "
                "ODDISH or MEOWTH in the tall grass (both learn CUT and are easy to catch), then come back and use "
                "the learn tool.")
    if not _knows_cut(st):
        return ("none of your Pokemon knows CUT yet: use the learn tool now (outside battle it teaches HM01 CUT "
                "from your bag).")
    return ("go_to small tree (needs CUT) at x=19, y=24, press A and answer YES to cut it, then go_to "
            "VermilionCity_Gym (the door at x=14, y=25).")


def _trash_can_xy(n: int) -> tuple[int, int]:
    """pret VermilionCity_Gym map.json bg_events: TrashCan1..15 = (1,10),(3,10)..(9,10),(1,12)..(9,14)"""
    return 1 + 2 * ((n - 1) % 5), 10 + 2 * ((n - 1) // 5)


def _vermilion_gym(st):
    pz = getattr(st, "puzzle", {}) or {}
    if getattr(st, "party", None) and (_not_ready(st) if pz.get("found_both") else _badly_hurt(st)):      # 두 스위치를 다 찾으면 나갔다 와도 열려 있다 (pret)
        return "your Pokemon are hurt: leave (go_to VermilionCity) and heal at the Pokemon Center before Lt. Surge."
    if not pz:  # 스위치 정보를 못 읽음 (예전엔 '열렸다' 고 해서 입구에서 'go_to Lt. Surge' no route 반복)
        return ("(switch data unknown) check the trash cans (sign or machine) with A to find the two hidden "
                "switches: start with go_to sign or machine at x=1, y=10. Then go_to Lt. Surge at the top.")
    if pz.get("found_both"):
        return "the locks are open: go_to Lt. Surge (at the top of the gym) and beat him."
    key = "switch2" if pz.get("found_first") else "switch1"
    n = pz.get(key, 0)
    if not 1 <= n <= 15:
        return "search the trash cans (sign or machine) with A to find the hidden switches."
    x, y = _trash_can_xy(n)
    which = "second" if key == "switch2" else "first"
    return (f"the {which} hidden switch is in the trash can at x={x}, y={y}: go_to sign or machine at x={x}, y={y} and press "
            "A. (Checking a wrong can after the first switch resets the locks.)")


STAGE_NOW.setdefault("surge", {}).update({
    "VermilionCity_Gym": _vermilion_gym,
    "VermilionCity": _vermilion_surge,
    "VermilionCity_Mart": _mart_before_gym("VermilionCity"),
    "VermilionCity_PokemonCenter_1F": _center("VermilionCity"),
    "Route6": _route6_surge,
    "SSAnne_CaptainsOffice": "you have HM01: leave the ship (go_to SSAnne_2F_Corridor, then down to the exit).",
    "SSAnne_2F_Corridor": "go_to SSAnne_1F_Corridor at x=2, y=2 (the stairs at the far left).",
    "SSAnne_1F_Corridor": "go_to SSAnne_Exterior (the door at the top right) to leave the ship.",
    "SSAnne_Exterior": "go_to VermilionCity.",
})
