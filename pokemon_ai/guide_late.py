"""파이어레드 길 안내 3: 무인발전소, 홍련섬, 상록 체육관, 챔피언로드와 리그, 쌍둥이섬, 공중날기, 눈보라 가지러 가는 길"""

from __future__ import annotations

from . import entry_plan, guide
from .guide import (
    STAGE_NOW, TEAM_LEVEL, _badly_hurt, _center, _edge_open, _exit_open, _gym, _has_flyer, _hurt, _key, _mart_before_gym, _no_surfer,
    _potion_plan, _s, _town_with_gym)
from .guide_middle import _celadon_to, _cerulean_east, _game_corner, _leave_saffron_gym, _route15, _route15_east, _route9, _scope, _silph_11f
from .rom import R


# ---- 썬더 (사용자 요청: 전설의 새를 잡을 수 있으면 잡기) ------------------------------------------------------------
# pret Route10: 무인발전소 문 (7,40). 강 (x=19..21) 은 북쪽 y=1..3 물에서 남쪽 y=47..49 까지 이어지고, 문 앞 땅 (y=41..46)
# 은 x=17,18 (y=31..46) 로 강과 닿는다. 남쪽 (y>=56, 보라타운 쪽) 은 막혀 있어 북쪽 (9번도로 쪽) 에서 파도타기로만 간다.
# PowerPlant: 썬더 (5,11) Lv50, 입구 (4..6,39). 노랑시티 북쪽 관문 (34,5) -> Route5_SouthEntrance (4,1) -> 5번도로 -> 블루시티
def _zapdos_saffron(st):
    if _hurt(st):
        return "your Pokemon are hurt: go_to SaffronCity_PokemonCenter_1F and talk to the Nurse."
    return ("side trip for the legendary ZAPDOS: go_to Route5_SouthEntrance (the gate building at the top, "
            "x=34, y=5), then NORTH to Cerulean City.")


def _zapdos_route10(st):
    if getattr(st, "y", 0) >= 50:
        return ("this south part does not reach the Power Plant (walls in between). The way is from the north: "
                "Cerulean City -> Route 9 -> Route 10 north, then surf down the river.")
    # 피드백(사용자): game3 이 센터 <-> 발전소를 왔다갔다만. 70% 기준 (_hurt) 이면 강을 타고 내려가는 길의 야생/트레이너
    # 한 번에 누군가 70% 아래가 되어 다시 센터로 감 -> 가장 센 포켓몬이 많이 다쳤을 때만 되돌아간다
    if _badly_hurt(st):
        return "heal first: go_to Route10_PokemonCenter_1F (x=13, y=20) and talk to the Nurse."
    return ("go_to PowerPlant at x=7, y=40 (the door south of the river). go_to surfs down the river by itself "
            "(the river starts at the top, north of the Pokemon Center).")


def _power_plant(st):
    from .advisor import BALLS, bag_count
    if _badly_hurt(st):
        return "your Pokemon are hurt: leave (go_to Route10) and heal at the Route 10 Pokemon Center first."
    if not bag_count(st, BALLS):
        return "you have no Poke Balls: leave and buy ULTRA BALLs first (Fuchsia or Cinnabar Mart)."
    story = getattr(st, "story", {}) or {}
    if story.get("hide_zapdos") and not story.get("fought_zapdos"):
        return ("ZAPDOS flew away when you ran from the battle. It comes back when you enter the Power Plant again: "
                "go_to Route10, then come straight back in with go_to PowerPlant.")
    return ("go_to Zapdos (the bird at x=5, y=11, on the far west side) and press A. In the battle: catch throws "
            "the MASTER BALL if you have it; otherwise fight puts it to sleep and weakens it gently, then catch. "
            "Items that look like Poke Balls here may be ELECTRODE.")


STAGE_NOW["zapdos"] = {
    "SilphCo_11F": _silph_11f,
    "SaffronCity_Gym": lambda st: _leave_saffron_gym(st, "you have the Marsh Badge"),
    "SaffronCity": _zapdos_saffron,
    "SaffronCity_PokemonCenter_1F": _center("SaffronCity"),
    "Route5_SouthEntrance": "go_to Route5 at x=4, y=1 (the door at the top).",
    "Route5": "go_to NORTH (Cerulean City).",
    "CeruleanCity": _cerulean_east,
    "CeruleanCity_PokemonCenter_1F": _center("CeruleanCity"),
    "Route9": _route9,
    "Route10": _zapdos_route10,
    "Route10_PokemonCenter_1F": _center("Route10"),
    "PowerPlant": _power_plant,
}
# ---- 15단계 (블레인) : pret 지도 BFS ------------------------------------------------------------------------------
# 노랑시티 남쪽 관문 (34,46) -> Route6 -> 갈색시티 동쪽 -> Route11 디그다굴 (6,7) -> B1F (82,71)->(3,3) -> Route2 동쪽
# (17,11): CUT 나무 (18,26) -> 동쪽 건물 (18,41) 위 문 -> 아래 문 -> Route2 (18,46) -> CUT 나무 (16,62) -> 서쪽 길 남쪽 끝
# -> 상록시티 -> Route1 -> 태초마을 -> Route21 (파도타기, 북쪽 y=10 부터 물) -> 홍련섬.
# 포켓몬 저택: 석상 스위치 하나가 모든 층의 벽을 바꾼다 (상태 포함 4층 BFS). 1F 입구 구역: 스위치 꺼짐 -> 석상 (5,5),
# 켜짐 -> 계단 (10,13) -> 2F (27,17) [꺼짐이면 (9,3)] -> 3F 구멍 (18..20,18) -> 1F 동쪽 -> B1F (25,27) -> B1F: 꺼짐이면
# 석상 (27,5), 켜짐이면 석상 (24,29) -> 열쇠 (5,7). 나올 때: 열쇠 구역 석상 (27,5) -> 계단 구역 꺼짐이면 석상 (24,29) ->
# 켜짐에서 계단 (34,29) -> 1F 동쪽 출구 (34,33).
# 체육관: 퀴즈 1~6 이 차례로 문을 연다. 정답 YES, NO, NO, NO, YES, NO (pret CinnabarIsland_Gym/scripts.inc). 틀리면
# 트레이너와 싸우고 그래도 문이 열린다
CINNABAR_QUIZ = [((22, 10), "YES"), ((15, 2), "NO"), ((13, 10), "NO"), ((13, 17), "NO"), ((1, 18), "YES"),
                 ((1, 10), "NO")]


def _surfer(st) -> bool:
    from .agent import Agent
    return any(m.species_id in Agent.SURF_SPECIES or any(mv.id == 57 for mv in m.moves)
               for m in getattr(st, "party", []) or [])


def _route2_south(st):
    # 피드백(game2 STUCK): 회색시티 쪽에서 2번도로 북쪽 끝 (10,0) 으로 들어옴 -> 'SOUTH' 는 길이 없어 6번 no route.
    # pret Route2: 북서쪽 구역은 나무 (11,13) 를 베야 디그다굴 출구/동쪽 길 (13..21열) 로 이어진다
    if st.x < 13 and st.y <= 13 and not _exit_open(st, 17, 11):
        return ("a small tree blocks the way to the east path: go_to small tree at x=11, y=13, press A and answer YES "
                "to CUT it. Then go_to small tree at x=18, y=26 (CUT it too) and go_to Route2_EastBuilding at x=18, "
                "y=41.")
    # 피드백(game1 STUCK, (11,14)): 자른 나무 바로 아래 칸이 빠져 있어 'SOUTH' 만 반복. pret Route2: 41행 위는 모두 북쪽 구역이고
    # 남쪽으로는 동쪽 건물을 지나는 길뿐이다
    if st.y < 41:
        if _exit_open(st, 18, 41):
            return ("go_to Route2_EastBuilding at x=18, y=41 (the small building on this path) and walk through it "
                    "to its bottom door.")
        return ("a small tree blocks this path: go_to small tree at x=18, y=26, press A and answer YES to CUT it. "
                "Then go_to Route2_EastBuilding at x=18, y=41.")
    if st.x >= 16 and st.y >= 46:
        if _edge_open(st, "SOUTH"):
            return "go_to SOUTH (Viridian City)."
        return ("a small tree blocks the way west: go_to small tree at x=16, y=62, press A and answer YES to CUT "
                "it. Then go_to SOUTH (Viridian City).")
    return "go_to SOUTH (Viridian City)."


def _mansion(floor: str):
    def now(st):
        on = bool((getattr(st, "puzzle", {}) or {}).get("switch"))
        key = _key(st, "SECRET KEY") or _s(st, "secret_key")
        sw = lambda x, y: (f"go_to sign or machine at x={x}, y={y} (the statue), press A and answer YES: it is a "
                           "secret switch that opens other walls.")
        if floor == "1F":
            if key:
                if _exit_open(st, 34, 33):
                    return "you have the SECRET KEY: go_to CinnabarIsland at x=34, y=33 (the side door) and then the gym."
                if _exit_open(st, 25, 27):
                    return "go_to PokemonMansion_B1F at x=25, y=27 (stairs down) and press the switch there to get out."
                return "you have the SECRET KEY: go_to CinnabarIsland (the door at the bottom), then the gym."
            if _exit_open(st, 25, 27):
                return "go_to PokemonMansion_B1F at x=25, y=27 (the stairs down). The SECRET KEY is in the basement."
            if not on:
                return sw(5, 5)
            return "go_to PokemonMansion_2F at x=10, y=13 (the stairs up)."
        if floor == "2F":
            for x, y in ((27, 17), (34, 22), (9, 3)):
                if _exit_open(st, x, y):
                    return f"go_to PokemonMansion_3F at x={x}, y={y} (stairs up)."
            return sw(2, 16)
        if floor == "3F":
            for x in (18, 19, 20):
                if _exit_open(st, x, 18):
                    return (f"go_to PokemonMansion_1F at x={x}, y=18 (the hole in the floor): you fall to the part "
                            "of 1F with the stairs to the basement.")
            if _exit_open(st, 11, 11) and not _exit_open(st, 8, 3):
                return "this room is a dead end: go_to PokemonMansion_2F at x=11, y=11 (stairs down)."
            return sw(12, 5)
        if floor == "B1F":
            up = _exit_open(st, 34, 29)
            if not key:
                if not up:
                    return ("go_to Poke Ball at x=5, y=7 and press A: it is the SECRET KEY (it opens the Cinnabar Gym).")
                return sw(24, 29) if on else sw(27, 5)
            # pret 지도로 다시 계산 (석상은 모두 NORTH 전용): 열쇠 구역 -> (27,5) 로 끄기 -> 계단 구역 (24,29) 로 켜기 -> 계단
            # -> 1F (25,27) 은 켜짐일 때만 옆문 (34,33) 과 이어진다. 그래서 계단에 닿아도 꺼짐이면 먼저 (24,29) 를 켠다
            if not up:
                return sw(27, 5)
            if not on:
                return sw(24, 29) + " (NOT the statue at x=27, y=5: that one closes the way again.)"
            return "you have the SECRET KEY: go_to PokemonMansion_1F at x=34, y=29 (the stairs up)."
        return "go back down to 1F."
    return now


def _cinnabar_gym(st):
    if _hurt(st):
        return "your Pokemon are hurt: leave (go_to CinnabarIsland) and heal at the Pokemon Center first."
    quiz = (getattr(st, "puzzle", {}) or {}).get("quiz") or []
    for i, ((x, y), ans) in enumerate(CINNABAR_QUIZ):
        if i < len(quiz) and not quiz[i]:
            return (f"a quiz machine opens the next door: go_to sign or machine at x={x}, y={y}, press A and answer "
                    f"{ans} (quiz {i + 1} of 6). A wrong answer starts a trainer battle; the door opens after it.")
    return "go_to Blaine and battle (use fight with the BEST MOVE). Water and Ground moves are strong."


def _pallet_south(st):
    if not _surfer(st):
        return ("you need a Pokemon that can learn SURF to cross the sea to Cinnabar Island (Lapras from the Silph "
                "worker on Silph Co. 7F). Get it, then come back.")
    return "go_to SOUTH: it crosses the water by itself with SURF (Route 21) to Cinnabar Island."


def _cinnabar_shop(st) -> str:
    """피드백(game1): 회복약 0개, $44976 로 비주기에게 가는 중. 상록시티 상점에는 POTION (20) 뿐이고 홍련섬에는 HYPER POTION 이
    있다 (pret 상점 목록) -> 홍련섬을 떠나거나 강연에게 가기 전에 산다"""
    plan = _potion_plan(st, "CinnabarIsland_Mart")
    return (f"buy potions first: go_to CinnabarIsland_Mart (x=19, y=11) and use buy with item {plan[0]} and quantity "
            f"{plan[1]}. In the leader battle, use the heal tool when your strongest Pokemon's HP is low." if plan else "")


def _cinnabar(st):
    if _hurt(st):
        return "your Pokemon are hurt: go_to CinnabarIsland_PokemonCenter_1F (x=14, y=11) and talk to the Nurse."
    if not (_key(st, "SECRET KEY") or _s(st, "secret_key")):
        return ("the gym is locked. go_to PokemonMansion_1F (the burned house at x=8, y=3): the SECRET KEY is in its "
                "basement.")
    return _cinnabar_shop(st) or "go_to CinnabarIsland_Gym (x=20, y=4): the SECRET KEY opens it."


STAGE_NOW["blaine"] = {
    "SaffronCity": lambda st: ("your Pokemon are hurt: go_to SaffronCity_PokemonCenter_1F and talk to the Nurse."
                               if _hurt(st) else
                               "go_to Route6_NorthEntrance (the gate building at the bottom, x=34, y=46), then south."),
    "SaffronCity_PokemonCenter_1F": _center("SaffronCity"),
    "SaffronCity_Gym": lambda st: _leave_saffron_gym(st, "you have the Marsh Badge"),
    "Route6_NorthEntrance": "go_to Route6 (the door at the bottom), then SOUTH to Vermilion City.",
    "Route6": "go_to SOUTH (Vermilion City).",
    "VermilionCity": lambda st: ("your Pokemon are hurt: go_to VermilionCity_PokemonCenter_1F first." if _hurt(st)
                                 else "go_to EAST (Route 11) toward Diglett's Cave."),
    "VermilionCity_PokemonCenter_1F": _center("VermilionCity"),
    "Route11": "go_to DiglettsCave_SouthEntrance (the cave house at x=6, y=7).",
    "DiglettsCave_SouthEntrance": "go_to DiglettsCave_B1F (the ladder down).",
    "DiglettsCave_B1F": "go_to DiglettsCave_NorthEntrance (the ladder at the far top left, x=3, y=3).",
    "DiglettsCave_NorthEntrance": "go_to Route2 (the exit).",
    "Route2": _route2_south,
    "Route2_EastBuilding": "go_to Route2 at x=7, y=10 (the door at the bottom).",
    "ViridianCity": lambda st: ("your Pokemon are hurt: go_to ViridianCity_PokemonCenter_1F first." if _hurt(st)
                                else "go_to SOUTH (Route 1), toward Pallet Town and the sea."),
    "ViridianCity_PokemonCenter_1F": _center("ViridianCity"),
    "Route1": "go_to SOUTH (Pallet Town).",
    "PalletTown": _pallet_south,
    "Route21_North": "go_to SOUTH (keep surfing to Cinnabar Island).",
    "Route21_South": "go_to SOUTH (Cinnabar Island).",
    "CinnabarIsland": _cinnabar,
    "CinnabarIsland_Mart": _mart_before_gym("CinnabarIsland"),
    "CinnabarIsland_PokemonCenter_1F": _center("CinnabarIsland"),
    "CinnabarIsland_Gym": _cinnabar_gym,
}
for _f in ("1F", "2F", "3F", "B1F"):
    STAGE_NOW["blaine"][f"PokemonMansion_{_f}"] = _mansion(_f)

# 피드백(game3): 썬더 뒤 9번도로 동쪽 끝에서 5마리 기절한 채 'go_to CeruleanCity' no route 반복 -
# 서쪽 끝 Cut 나무 (2,8) 가 다시 자라 길이 막혔고, 바로 옆 10번도로 센터로 회복하러 가려던 것도 '공략과 다름' 으로 막힘
def _blaine_route10(st):
    if _badly_hurt(st):
        return "heal first: go_to Route10_PokemonCenter_1F (x=13, y=20) and talk to the Nurse."
    return "go_to WEST (Route 9). go_to surfs back up the river by itself."


def _cerulean_to_saffron(st):
    """피드백(game4): 블루시티 센터에서 나와 'go_to Route5' no route 만 반복. 남쪽 길의 Cut 나무 (26,32) 는 맵에 다시
    들어오면 또 자란다 (pret CeruleanCity object_events). 원작 지도로 나무만 치우면 남쪽 끝까지 이어진다"""
    if _edge_open(st, "SOUTH"):
        return "go_to SOUTH (Route 5), then the gate into Saffron City."
    return ("a small tree closes the way south: go_to small tree (needs CUT) at x=26, y=32, press A and answer YES to "
            "cut it, then go_to SOUTH (Route 5) and the gate into Saffron City.")


def _blaine_route9(st):
    if _badly_hurt(st):
        return ("your Pokemon are badly hurt: go_to EAST (Route 10) and heal at the Route 10 Pokemon Center "
                "(x=13, y=20) first.")
    if _edge_open(st, "WEST"):
        return "go_to WEST (Cerulean City)."
    return ("the small tree at x=2, y=8 blocks the way: go_to small tree, press A and answer YES to cut it, then "
            "go_to WEST (Cerulean City).")


# 썬더를 만난 뒤 홍련섬으로: 10번도로 -> 9번도로 -> 블루시티 -> 5번도로 -> 노랑시티 (블레인 안내로 이어짐)
STAGE_NOW["blaine"].update({
    "PowerPlant": lambda st: (
        "first pick up TM25 THUNDER (a strong Electric move that is not sold anywhere): "
        "go_to Poke Ball at x=46, y=37 and press A. Then go_to Route10."
        if not _s(st, "tm25") and not _badly_hurt(st) else "go_to Route10 (the exit at the bottom, x=5, y=39)."),
    "Route10": _blaine_route10,
    "Route10_PokemonCenter_1F": _center("Route10"),
    "Route9": _blaine_route9,
    "CeruleanCity": _cerulean_to_saffron,
    "CeruleanCity_PokemonCenter_1F": _center("CeruleanCity"),
    "Route5": "go_to Route5_SouthEntrance (the gate building at x=24, y=32), then Saffron City.",
    "Route5_SouthEntrance": "go_to SaffronCity (the door at the bottom).",
})


# ---- 16단계 (상록 체육관 지오반니) : 홍련섬 -> Route21 북쪽 (파도타기) -> 태초마을 -> Route1 -> 상록시티 체육관 (36,10).
# 체육관 바닥 화살표 (MB_SPIN) 포함 BFS 로 입구 (17,21) 에서 지오반니 (2,2) 옆까지 길이 있다 (go_to 가 한 칸마다 다시 계산)
STAGE_NOW["giovanni"] = {
    "CinnabarIsland_Gym": "you have the Volcano Badge: leave with go_to CinnabarIsland.",
    "CinnabarIsland": lambda st: ("your Pokemon are hurt: go_to CinnabarIsland_PokemonCenter_1F first." if _hurt(st)
                                  else _cinnabar_shop(st) or
                                  ("go_to ViridianCity: FLY takes you there." if _flies(st) else
                                   "go_to NORTH: it surfs up Route 21 to Pallet Town by itself.")),
    "CinnabarIsland_Mart": _mart_before_gym("CinnabarIsland"),
    "CinnabarIsland_PokemonCenter_1F": _center("CinnabarIsland"),
    "Route21_South": "go_to NORTH (keep surfing to Pallet Town).",
    "Route21_North": "go_to NORTH (Pallet Town).",
    "PalletTown": "go_to NORTH (Route 1), then Viridian City.",
    "Route1": "go_to NORTH (Viridian City).",
    "ViridianCity": _town_with_gym("ViridianCity_PokemonCenter_1F", "ViridianCity_Gym"),   # 상점엔 POTION (20) 뿐
    "ViridianCity_PokemonCenter_1F": _center("ViridianCity"),
    "ViridianCity_Gym": lambda st: (
        _gym("ViridianCity", "Giovanni")(st) + " The arrow tiles slide you: go_to finds the way around them."),
}
for _f in ("1F", "2F", "3F", "B1F"):
    STAGE_NOW["giovanni"][f"PokemonMansion_{_f}"] = "go_to the stairs down and leave the mansion: the gym is done."


# 피드백(game3/4): 스코프 없이 보라타운에 옴 -> 보라 '서쪽' / 8번도로 '동쪽' 왕복. 스코프가 없으면 아지트 B4F 로 되돌아가는 길
_BACK_FOR_SCOPE = {
    "LavenderTown": "go_to WEST (Route 8): you must go back to the Rocket Hideout for the SILPH SCOPE.",
    "Route8": "you do NOT have the SILPH SCOPE: go_to UndergroundPath_EastEntrance (the small building at x=13, y=4) "
              "and walk through the tunnel back to Celadon City.",
    "UndergroundPath_EastEntrance": "go_to UndergroundPath_EastWestTunnel (the stairs at x=7, y=4).",
    "UndergroundPath_EastWestTunnel": "go_to UndergroundPath_WestEntrance (the stairs at the far west end, x=3, y=4).",
    "UndergroundPath_WestEntrance": "go_to Route7 (the door at the bottom, y=8), then WEST to Celadon City.",
    "Route7": "go_to WEST (Celadon City), then the Game Corner: the SILPH SCOPE is in the hideout B4F.",
    "CeladonCity": lambda st: _celadon_to(st, "x=34, y=21", "CeladonCity_GameCorner",
                                          "the Game Corner, to go back down for the SILPH SCOPE"),
    "CeladonCity_GameCorner": _game_corner,
    "RocketHideout_B1F": STAGE_NOW["hideout"]["RocketHideout_B1F"],
    "RocketHideout_B2F": STAGE_NOW["hideout"]["RocketHideout_B2F"],
    "RocketHideout_B3F": STAGE_NOW["hideout"]["RocketHideout_B3F"],
    "RocketHideout_Elevator": STAGE_NOW["hideout"]["RocketHideout_Elevator"],
}


def _unless_scope(back, orig):
    def now(st):
        if not _scope(st):
            return back(st) if callable(back) else back
        return orig(st) if callable(orig) else (orig or "")
    return now


for _m, _b in _BACK_FOR_SCOPE.items():
    STAGE_NOW["tower"][_m] = _unless_scope(_b, STAGE_NOW["tower"].get(_m))


# ---- 17단계 (챔피언) : 상록시티 서쪽 Route22 -> 관문 -> Route23 (배지 검사, 파도타기) -> 챔피언로드 (바위 퍼즐은
# agent._victory_road 가 boulders.py 순서로 민다) -> 석영고원. 사천왕 전에 훈련: 3마리 Lv40+ (피드백: 이상해꽃 혼자 Lv49,
# 나머지 Lv11~23). 챔피언로드 2F 출구 쪽 (석영고원 센터에서 가까움, 야생 Lv34~48) 에서 약한 포켓몬을 앞에 세워 훈련
# 사용자 요청: 챔피언로드/라이벌 전에 키운다. 피드백(game1~4): 이상해꽃만 Lv60대, 나머지 Lv17~37 로 챔피언로드에서 전멸 반복
# -> 바위 퍼즐이 처음으로 돌아감. pret: 23번도로 풀숲 Lv32~44 (ARBOK/FEAROW/PRIMEAPE), 사천왕 Lv52~63
LEAGUE_LEVEL, LEAGUE_COUNT = 50, 4      # 사천왕 시작 (챔피언로드 2F 출구 쪽에서 키움)
PREP_LEVEL, PREP_COUNT = 45, 4          # 챔피언로드 들어가기 전 (23번도로 풀숲에서 키움)
ROUTE23_GRASS = [(13, 42), (14, 42), (15, 42), (16, 42)]   # pret Route23 MB_TALL_GRASS, 챔피언로드 입구 (5,29) 에서 걸어서 닿음


def prep_ready(st) -> bool:
    if not guide.TRAIN_BEFORE_VR:
        return True
    lv = sorted((m.level for m in getattr(st, "party", []) or []), reverse=True)
    return len(lv) >= PREP_COUNT and lv[PREP_COUNT - 1] >= PREP_LEVEL


def _prep_note(st) -> str:
    n = sum(1 for m in getattr(st, "party", []) or [] if m.level >= PREP_LEVEL)
    return (f"Your team is too weak for Victory Road: only {n} of your Pokemon are Lv{PREP_LEVEL}+, you need "
            f"{PREP_COUNT}.")


def to_train(st) -> list:
    """사천왕 전에 더 키울 추천 엔트리 [(칸, 포켓몬)]. 공격기가 하나도 없는 포켓몬은 기다리지 않는다"""
    return [(i, m) for i, m in enumerate(getattr(st, "party", []) or [])
            if entry_plan.line_of(m.species_id) and m.level < TEAM_LEVEL and any(mv.power for mv in m.moves)]


def league_ready(st) -> bool:
    if entry_plan.WANT and guide.TEAM_TRAIN_FIRST:
        return not to_train(st)
    if guide.CHALLENGE_NOW:
        return True
    lv = sorted((m.level for m in getattr(st, "party", []) or []), reverse=True)
    return len(lv) >= LEAGUE_COUNT and lv[LEAGUE_COUNT - 1] >= LEAGUE_LEVEL


def _train_note(st) -> str:
    if entry_plan.WANT:
        low = ", ".join(f"{m.species} Lv{m.level}" for _, m in to_train(st))
        return f"Your team is NOT ready for the Elite Four: every Pokemon must be Lv{TEAM_LEVEL}+, still below: {low or 'none'}."
    n = sum(1 for m in getattr(st, "party", []) or [] if m.level >= LEAGUE_LEVEL)
    return (f"Your team is NOT ready for the Elite Four: only {n} of your Pokemon are Lv{LEAGUE_LEVEL}+, you need "
            f"{LEAGUE_COUNT}. Train first.")


TRAIN_CAVE = "go_to VictoryRoad_2F at x=18, y=28 (the cave mouth just south) to train"


# 사용자 요청: 고급상처약/기력의조각을 사서 쓰게. pret: 석영고원 상점은 고급상처약 대신 MAX POTION(2500, 전부 회복),
# FULL RESTORE(3000), REVIVE(1500) 를 판다. 사천왕 방 사이엔 센터가 없어 agent._field_patch_up 이 방마다 이걸 쓴다
STRONG_POTIONS = ("HYPER POTION", "MAX POTION", "FULL RESTORE", "ENERGY ROOT")


LEAGUE_MARTS = {"IndigoPlateau_PokemonCenter_1F": "MAX POTION", "SaffronCity_Mart": "HYPER POTION",
                "CinnabarIsland_Mart": "HYPER POTION", "EverGrandeCity_PokemonLeague_1F": "HYPER POTION"}


# 피드백(3회차 game4): 거북왕이 칸나에게 마비된 채 시바 방에 두 번 들어감 (약은 있는데 만병통치제가 없었다)
LEAGUE_HEALS, LEAGUE_HEAL_MONEY = 2, 6000


def league_shop(st, mart: str = "IndigoPlateau_PokemonCenter_1F"):
    """(살 것, 개수) 또는 None. 사용자 요청: 가진 돈을 기력의조각과 회복약에 몰빵하되 고르게 나눈다
    (가방의 기력의조각 수와 센 회복약 수가 비슷해지게 번갈아 산다). 석영고원 상점엔 고급상처약이 없어서 (pret
    IndigoPlateau mart) 거기선 풀회복약(MAX POTION 2500). 사용자: 고급상처약(1200)을 사라 -> 노랑시티 상점
    (pret SaffronCity_Mart: HYPER POTION, REVIVE) 에서는 고급상처약. 가방에 있던 센 회복약도 같이 센다"""
    from .advisor import PRICES, bag_count
    if mart in guide.MART_GAVE_UP or getattr(st, "bag", None) is None:
        return None
    potion = LEAGUE_MARTS.get(mart, "MAX POTION")
    money = getattr(st, "money", 0)
    if R.name == "emerald":                             # 같은 점원에게 먼저 팔고 (agent_items._sell_spare) 산다
        from .spares_emerald import worth
        money += worth(st)
    sick = LEAGUE_HEALS - bag_count(st, ("FULL HEAL",))
    if sick > 0 and money >= LEAGUE_HEAL_MONEY:
        return "FULL HEAL", sick
    rp, pp = PRICES["REVIVE"], PRICES[potion]
    revs = bag_count(st, ("REVIVE", "MAX REVIVE"))
    pots = bag_count(st, STRONG_POTIONS)
    # 에메랄드의 세 마리 팀: 약 셋에 조각 하나. 모의전 (Lv56, 같은 돈으로 다섯 방): 1:1 이면 게임마다 15~48%, 3:1 이면 53~78%
    share = 3 if R.name == "emerald" and mart in LEAGUE_MARTS else 1
    buy_r = buy_p = 0
    while True:
        if (revs + buy_r) * share <= pots + buy_p and money >= rp:
            buy_r, money = buy_r + 1, money - rp
        elif money >= pp:
            buy_p, money = buy_p + 1, money - pp
        elif money >= rp:
            buy_r, money = buy_r + 1, money - rp
        else:
            break
    if buy_r:
        return "REVIVE", min(buy_r, 99)
    if buy_p:
        return potion, min(buy_p, 99)
    return None


def saffron_trip(st) -> bool:
    """사천왕 전에 노랑시티로 날아가 고급상처약/기력의조각을 살지: 살 돈이 있고, 노랑시티와 석영고원 둘 다
    날아갈 수 있을 때 (갔다가 돌아와야 하니)"""
    story = getattr(st, "story", None) or {}
    return bool(league_ready(st) and story.get("map_SaffronCity") and _fly_indigo(st)
                and league_shop(st, "SaffronCity_Mart"))


def _plateau_center(st):
    if _hurt(st):
        return "go_to Nurse and press A through her text to heal."
    if saffron_trip(st):
        return ("buy for the Elite Four first, at Saffron (HYPER POTION is $1200 there, MAX POTION here is $2500): "
                "go_to IndigoPlateau_Exterior, then go_to SaffronCity_Mart (FLY takes you to Saffron). Buy REVIVE and "
                "HYPER POTION, then FLY back here.")
    shop = league_shop(st) if league_ready(st) else None
    if shop:
        return (f"buy for the Elite Four first: use buy with item {shop[0]} and quantity {shop[1]} (the clerk on the "
                "left). REVIVE brings back a fainted Pokemon, MAX POTION heals all HP. Between the Elite Four rooms "
                "there is no Pokemon Center: the items are used for you before each battle.")
    if not league_ready(st):
        return f"{_train_note(st)} go_to IndigoPlateau_Exterior, then go_to SOUTH (Route 23) and {TRAIN_CAVE}."
    return ("you are ready: go_to PokemonLeague_LoreleisRoom at x=4, y=1 (the door at the top) to start the Elite "
            "Four. You cannot come back to heal between battles: use the heal tool with potions when HP is low.")


def _plateau_outside(st):
    if not _hurt(st) and saffron_trip(st):
        return "go_to SaffronCity_Mart: FLY takes you to Saffron City, where HYPER POTION is cheaper."
    if _hurt(st) or league_ready(st):
        return "go_to IndigoPlateau_PokemonCenter_1F (the big building)."
    return f"{_train_note(st)} go_to SOUTH (Route 23), then {TRAIN_CAVE}."


def _route22_heal(st) -> bool:
    """챔피언로드 전 (Route23 남쪽 기준과 같게): 많이 다쳤으면 상록시티로 돌아가 회복"""
    return _badly_hurt(st)


def _route23(st):
    north = st.y <= 27 or (st.y <= 32 and st.x >= 15)
    if north:
        if _hurt(st) or league_ready(st):
            return "go_to NORTH (Indigo Plateau) and heal at the Pokemon Center."
        return f"{_train_note(st)} {TRAIN_CAVE}."
    if not prep_ready(st):
        if _badly_hurt(st):
            return ("your Pokemon are hurt: go_to Route22_NorthEntrance at x=8, y=153 (the gate at the bottom), then "
                    "heal at the Viridian City Pokemon Center and come back to train.")
        return (f"{_prep_note(st)} TRAIN in the tall grass near the Victory Road entrance (x=13..16, y=42): use "
                "go_to with any target (for example go_to VictoryRoad_1F) and it walks there and back and forth in "
                "the grass. Your weakest Pokemon goes first and shares the EXP.")
    if _badly_hurt(st):
        return ("your Pokemon are hurt: go_to Route22_NorthEntrance at x=8, y=153 (the gate at the bottom), then "
                "heal at the Viridian City Pokemon Center and come back.")
    return ("go_to VictoryRoad_1F at x=5, y=28 (the cave). The guards only check your badges; go_to surfs across the "
            "water by itself. Open the way through Victory Road to Indigo Plateau first (the boulders stay on the "
            "switches for good), then train there.")


def _vr2f(st):
    from .boulders import in_2f_exit_area
    if in_2f_exit_area(st.x, st.y) and not league_ready(st):
        if _hurt(st):
            return "your Pokemon are hurt: go_to Route23 at x=48, y=12, then NORTH to heal at Indigo Plateau."
        return (f"{_train_note(st)} TRAIN HERE: walk LEFT 4, then walk RIGHT 4, again and again. Wild Pokemon appear "
                "in the cave; your weakest Pokemon goes first and shares the EXP. Heal at Indigo Plateau when hurt.")
    return _VR_GO


# 피드백(game3): 예시 'go_to Route23' 이 1F 에선 바로 뒤의 입구라, 바위 밀기가 안 돌면 밖으로 나가 퍼즐이 처음으로 돌아감
_VR_GO = ("use go_to with any target (for example go_to VictoryRoad_2F): it pushes the boulders onto the floor switches with "
          "STRENGTH in the right order and takes the right ladder. If a battle starts, fight it, then go_to again.")


def _e4_room(boss: str, flag: str, nxt: str):
    return lambda st: (f"you beat {boss}: go_to {nxt} (the door ahead)." if st.story.get(flag)
                       else f"go_to {boss} and battle (fight with the BEST MOVE). Heal with the heal tool if HP is low.")


STAGE_NOW["league"] = {
    "ViridianCity_Gym": "you have the Earth Badge: leave with go_to ViridianCity.",
    # 피드백(game3): 챔피언로드에서 기절 -> 상록시티로 돌아와 22/23번도로와 챔피언로드를 다시 걸어감.
    # 석영고원에 가 본 적이 있고 FLY 가 있으면 날아간다 (pret FLAG_WORLD_MAP_INDIGO_PLATEAU, 거기서 남쪽이 2F 출구)
    "ViridianCity": lambda st: ("your Pokemon are hurt: go_to ViridianCity_PokemonCenter_1F first." if _hurt(st)
                                else "go_to IndigoPlateau_Exterior: FLY takes you straight there (no need to walk "
                                     "Route 22, Route 23 and Victory Road again)."
                                if _fly_indigo(st) else "go_to WEST (Route 22), toward the Pokemon League."),
    "ViridianCity_PokemonCenter_1F": _center("ViridianCity"),
    # 피드백(game2/3 STUCK): Route23 남쪽은 '다쳤으니 관문으로 내려가 상록시티에서 회복' 인데, 관문 안은 다친 것과
    # 상관없이 '북쪽 문으로' -> 관문 <-> Route23 (8,153) 왕복. 다쳤으면 관문/22번도로도 상록시티 쪽으로
    "Route22": lambda st: ("your Pokemon are hurt: go_to EAST (Viridian City) and heal at the Pokemon Center."
                           if _route22_heal(st) else
                           "go_to Route22_NorthEntrance at x=8, y=5 (the gate building on the north side)."),
    "Route22_NorthEntrance": lambda st: (
        "your Pokemon are hurt: go_to Route22 at x=7, y=10 (the south door), then EAST to Viridian City to heal."
        if _route22_heal(st) else "go_to Route23 at x=7, y=1 (the north door). The guard only checks your badge."),
    "Route23": _route23,
    "VictoryRoad_1F": lambda st: (
        f"{_prep_note(st)} Train first: go_to Route23 (the cave entrance) and train in the tall grass outside."
        if not prep_ready(st) and not (getattr(st, "puzzle", {}) or {}).get("vr1") else _VR_GO),
    "VictoryRoad_2F": _vr2f,
    "VictoryRoad_3F": _VR_GO,
    "IndigoPlateau_Exterior": _plateau_outside,
    # 사용자: 고급상처약을 사라 -> 노랑시티에서 사고 석영고원으로 날아 돌아온다
    "SaffronCity": lambda st: ("go_to SaffronCity_Mart and buy REVIVE and HYPER POTION for the Elite Four."
                               if saffron_trip(st) else "go_to IndigoPlateau_Exterior: FLY takes you back to the "
                               "Pokemon League." if _fly_indigo(st) else _home("SaffronCity", _FLY_HOME)(st)),
    "SaffronCity_Mart": lambda st: (
        (lambda shop: f"use buy with item {shop[0]} and quantity {shop[1]} (the clerk at the counter)." if shop
         else "done shopping: go_to SaffronCity (outside), then go_to IndigoPlateau_Exterior (FLY).")(
            league_shop(st, "SaffronCity_Mart"))),
    "IndigoPlateau_PokemonCenter_1F": _plateau_center,
    "PokemonLeague_LoreleisRoom": _e4_room("Lorelei", "e4_lorelei", "PokemonLeague_BrunosRoom at x=6, y=2"),
    "PokemonLeague_BrunosRoom": _e4_room("Bruno", "e4_bruno", "PokemonLeague_AgathasRoom at x=6, y=2"),
    "PokemonLeague_AgathasRoom": _e4_room("Agatha", "e4_agatha", "PokemonLeague_LancesRoom at x=6, y=2"),
    "PokemonLeague_LancesRoom": _e4_room("Lance", "e4_lance", "PokemonLeague_ChampionsRoom at x=6, y=5"),
    "PokemonLeague_ChampionsRoom": lambda st: ("you are the Champion: follow Professor Oak (press A through the text)."
                                               if st.story.get("e4_champ")
                                               else "your rival is the Champion: go_to your rival and battle."),
}


# ---- 프리저 (쌍둥이섬) : pret 지도 BFS -----------------------------------------------------------------------------------
# 상록시티 -> Route2 (Cut 나무 (16,62) -> 동쪽 건물 아래 문 (18,46) -> 위 문 (18,41) -> Cut 나무 (18,26) -> 디그다굴 (17,11))
# -> DiglettsCave B1F (3,3) -> (82,71) -> Route11 (6,7) -> 관문 서쪽 문 (58,10) -> 관문 동쪽 문 (11,6) -> Route11 동쪽 끝
# -> Route12 (y 69..71) 남쪽 -> 13 -> 14 -> 15 (관문) -> 연분홍시티 남쪽 -> Route19 서쪽 (y 42..57) -> Route20 동쪽 -> (60,8)
# 쌍둥이섬 1F (6,21) -> 사다리 (10,6) -> B1F (17,9) -> B2F (7,17) -> B3F (8,14): 바위 퍼즐 (boulders.SEAFOAM_B3F) ->
# 사다리 (12,9) -> B4F (15,9) -> 바위 계단 (12,12) -> 파도타기 -> 바위 계단 (10,4) -> 프리저 (9,2) 아래 (9,3).
ARTICUNO_BALLS = 15


def _ball_plan(st):
    """마스터볼이 없고 공이 10개 미만이면 연분홍 상점에서 하이퍼볼 (1200)"""
    from .advisor import BALLS, bag_count
    balls = dict(st.bag.get("Poke Balls", []) if getattr(st, "bag", None) else [])
    if balls.get("MASTER BALL", 0) > 0 or bag_count(st, BALLS) >= 10:
        return 0
    n = min(ARTICUNO_BALLS, getattr(st, "money", 0) // 1200)
    if not bag_count(st, BALLS):
        return n          # 피드백(game3): 공이 하나도 없으면 1개라도 산다 (3개 미만이라 안 사면 프리저 앞에서 도망만 반복)
    return n if n >= 3 else 0


def _art_ball_trip(st) -> bool:
    """공이 없고 하이퍼볼 1개 값 (1200) 이 있으면 연분홍 상점에 다녀온다 (agent._legend_plan 은 그때 도망친다)"""
    from .advisor import BALLS, bag_count
    return not bag_count(st, BALLS) and getattr(st, "money", 0) >= 1200 and not _badly_hurt(st)


def _art_viridian(st):
    if _hurt(st):
        return "your Pokemon are hurt: go_to ViridianCity_PokemonCenter_1F first."
    return ("side trip for the legendary ARTICUNO (its ICE BEAM beats Lance's dragons): go_to NORTH (Route 2), "
            "toward Diglett's Cave.")


def _art_route2(st):
    if st.y <= 41 and st.x >= 13:
        if _exit_open(st, 17, 11):
            return "go_to DiglettsCave_NorthEntrance at x=17, y=11 (the cave house at the top right)."
        return ("a small tree blocks this path: go_to small tree at x=18, y=26, press A and answer YES to CUT it. "
                "Then go_to DiglettsCave_NorthEntrance at x=17, y=11.")
    if _exit_open(st, 18, 46):
        return ("go_to Route2_EastBuilding at x=18, y=46 (the small building on the east path) and walk through it "
                "to its top door.")
    return ("a small tree blocks the east path: go_to small tree at x=16, y=62, press A and answer YES to CUT it. "
            "Then go_to Route2_EastBuilding at x=18, y=46.")


def _art_route11(st):
    if _edge_open(st, "EAST"):
        return "go_to EAST (Route 12)."
    return ("go_to Route11_EastEntrance_1F at x=58, y=10 (the gate building) and walk through it: leave by its east "
            "door.")


def _art_route12(st):
    if st.y <= 21:
        return ("go_to Route12_NorthEntrance_1F at x=14, y=15 (the gate building on the road) and walk through it: "
                "you come out below it.")
    return "go_to SOUTH (Route 13)."


def _art_fuchsia(st):
    if _hurt(st):
        return "your Pokemon are hurt: go_to FuchsiaCity_PokemonCenter_1F and talk to the Nurse."
    n = _ball_plan(st)
    if n:
        return (f"buy Poke Balls for ARTICUNO first: go_to FuchsiaCity_Mart and use buy with item ULTRA BALL and "
                f"quantity {n}.")
    return "go_to SOUTH (Route 19, the beach), then surf south and west to the Seafoam Islands."


def _art_fuchsia_mart(st):
    n = _ball_plan(st)
    if n:
        return f"use buy with item ULTRA BALL and quantity {n}, then leave with go_to FuchsiaCity."
    return "you have Poke Balls: leave with go_to FuchsiaCity, then go SOUTH to Route 19."


def _art_route20(st):
    if st.x >= 52 and _art_ball_trip(st):
        return "you have no Poke Balls for ARTICUNO: go_to EAST (Route 19), then NORTH to the Fuchsia City Mart."
    if st.x >= 52 and _badly_hurt(st):
        return "your Pokemon are badly hurt: go_to EAST (Route 19), then NORTH to the Fuchsia City Pokemon Center."
    if st.x >= 52:
        return ("go_to SeafoamIslands_1F at x=60, y=8 (the cave on the island). go_to surfs there by itself; "
                "swimmers on the way will battle you.")
    return ("this west side of the Seafoam Islands does not reach ARTICUNO (strong currents inside). The way in is "
            "from Fuchsia City: go_to WEST (Cinnabar Island), go back NORTH to Pallet Town and Viridian City, then "
            "follow the plan (Route 2, Diglett's Cave, Route 11, Routes 12-15, Fuchsia City, Route 19).")


def _seafoam(floor: str):
    # 피드백(game3/4): B4F 는 '많이 다쳤으면 올라가라', B3F 는 '내려가라' -> 사다리 (12,9) 에서 왕복. 많이 다쳤으면 모든 층이
    # 같은 쪽 (밖으로, 연분홍시티 센터) 을 가리킨다. B4F 물살은 이미 멈춰 있어 20번도로를 지나도 퍼즐은 그대로다
    out = {"B4F": "SeafoamIslands_B3F at x=15, y=9", "B3F": "SeafoamIslands_B2F at x=8, y=14",
           "B2F": "SeafoamIslands_B1F at x=17, y=9", "B1F": "SeafoamIslands_1F at x=10, y=6",
           "1F": "Route20 at x=6, y=21"}[floor]

    def now(st):
        pz = getattr(st, "puzzle", {}) or {}
        if _art_ball_trip(st) and (floor != "B3F" or pz.get("b3f_done")):
            return (f"you have no Poke Balls for ARTICUNO: go_to {out} (the way out), then buy ULTRA BALLs at the "
                    "Fuchsia City Mart and come back.")
        if _badly_hurt(st) and (floor != "B3F" or pz.get("b3f_done")):
            return (f"your Pokemon are badly hurt: go_to {out} (the way out), then heal at the Fuchsia City "
                    "Pokemon Center and come back.")
        if floor == "1F":
            if _exit_open(st, 10, 6):
                return "go_to SeafoamIslands_B1F at x=10, y=6 (the ladder down)."
            return ("this part of the cave does not reach ARTICUNO: leave with go_to Route20, the way in is the east "
                    "cave entrance (Route 20 at x=60, y=8).")
        if floor == "B1F":
            if _exit_open(st, 17, 9):
                return "go_to SeafoamIslands_B2F at x=17, y=9 (the ladder down)."
            return "go_to SeafoamIslands_1F at x=10, y=6 (the ladder up), then the other ladders down."
        if floor == "B2F":
            if _exit_open(st, 7, 17):
                return "go_to SeafoamIslands_B3F at x=7, y=17 (the ladder down at the bottom left)."
            return "go_to SeafoamIslands_B1F at x=17, y=9 (the ladder up), then the other ladders down."
        if floor == "B3F":
            if pz.get("b3f_done"):
                return "the boulders are in the holes: go_to SeafoamIslands_B4F at x=12, y=9 (the ladder down)."
            return ("use go_to with any target (for example go_to SeafoamIslands_B4F): it pushes two boulders into "
                    "the holes with STRENGTH in the right order, which stops the current on B4F. If a battle "
                    "starts, fight it, then go_to again. Do NOT walk into the holes yourself.")
        # B4F
        story = getattr(st, "story", {}) or {}
        if pz.get("stopped4") and story.get("hide_articuno") and not story.get("fought_articuno"):
            # 피드백(game3): 프리저에게서 도망친 뒤 (9,1) 에서 'walk UP' 만 반복 -> 새는 이 층을 다시 들어와야 나타난다
            return ("ARTICUNO flew away when you ran from the battle. It comes back when you enter this floor again: "
                    "go_to SeafoamIslands_B3F at x=15, y=9 (the ladder up), then come straight back down with go_to "
                    "SeafoamIslands_B4F.")
        if pz.get("stopped4"):
            return ("go_to Articuno (the bird at x=9, y=2, top left). go_to surfs there by itself. In the battle: "
                    "catch throws the MASTER BALL if you have it; otherwise fight puts it to sleep and weakens it "
                    "gently, then catch.")
        return ("the water here still flows: go_to SeafoamIslands_B3F at x=15, y=9 (the ladder up) and push the "
                "boulders into the holes there first.")
    return now


STAGE_NOW["articuno"] = {
    # 23/22번도로에 있던 게임 (game4) 은 상록시티로 돌아온다
    "Route23": "go_to Route22_NorthEntrance at x=8, y=153 (the gate building at the bottom), then Viridian City.",
    "Route22_NorthEntrance": "go_to Route22 at x=7, y=10 (the door at the bottom).",
    "Route22": "go_to EAST (Viridian City).",
    "ViridianCity_Gym": "you have the Earth Badge: leave with go_to ViridianCity.",
    "ViridianCity": _art_viridian,
    "ViridianCity_PokemonCenter_1F": _center("ViridianCity"),
    "Route2": _art_route2,
    "Route2_EastBuilding": "go_to Route2 at x=7, y=1 (the door at the top).",
    "DiglettsCave_NorthEntrance": "go_to DiglettsCave_B1F (the ladder down).",
    "DiglettsCave_B1F": "go_to DiglettsCave_SouthEntrance at x=82, y=71 (the ladder at the far bottom right).",
    "DiglettsCave_SouthEntrance": "go_to Route11 (the exit).",
    "Route11": _art_route11,
    "Route11_EastEntrance_1F": "go_to Route11 at x=11, y=6 (the east door), then EAST.",
    "Route11_EastEntrance_2F": "go_to Route11_EastEntrance_1F (the stairs), then leave by the east door.",
    "Route12": _art_route12,
    "Route12_NorthEntrance_1F": "go_to Route12 at x=5, y=11 (the door at the bottom).",
    "Route13": "go_to WEST (Route 14).",
    "Route14": "go_to WEST (Route 15).",
    "Route15": _route15,
    "Route15_WestEntrance_1F": "go_to Route15 at x=1, y=6 (the west door), then WEST to Fuchsia City.",
    "FuchsiaCity": _art_fuchsia,
    "FuchsiaCity_Mart": _art_fuchsia_mart,
    "FuchsiaCity_PokemonCenter_1F": _center("FuchsiaCity"),
    "Route19": lambda st: ("you have no Poke Balls for ARTICUNO: go_to NORTH (Fuchsia City) and buy ULTRA BALLs."
                           if _art_ball_trip(st) else
                           "your Pokemon are badly hurt: go_to NORTH (Fuchsia City) and heal at the Pokemon Center."
                           if _badly_hurt(st) else
                           "go_to WEST (Route 20): it surfs south through the water by itself. Swimmers will battle "
                           "you."),
    "Route20": _art_route20,
    # 서쪽 (홍련섬) 으로 잘못 온 게임
    "CinnabarIsland": lambda st: ("your Pokemon are hurt: go_to CinnabarIsland_PokemonCenter_1F first." if _hurt(st)
                                  else "go_to NORTH: surf up Route 21 to Pallet Town, then Viridian City."),
    "CinnabarIsland_PokemonCenter_1F": _center("CinnabarIsland"),
    "Route21_South": "go_to NORTH (keep surfing to Pallet Town).",
    "Route21_North": "go_to NORTH (Pallet Town).",
    "PalletTown": "go_to NORTH (Route 1), then Viridian City.",
    "Route1": "go_to NORTH (Viridian City).",
}
for _f in ("1F", "B1F", "B2F", "B3F", "B4F"):
    STAGE_NOW["articuno"][f"SeafoamIslands_{_f}"] = _seafoam(_f)


# 프리저를 잡은 뒤 (league 단계): 쌍둥이섬 -> 20번 동쪽 -> 19번 -> 연분홍 -> 15..12 -> 11 -> 디그다굴 -> 2번 -> 상록시티
def _back_route12(st):
    if st.y <= 21:
        return ("go_to Route12_NorthEntrance_1F at x=14, y=15 (the gate building on the road) and walk through it: "
                "you come out below it.")
    return "go_to WEST (Route 11), toward Diglett's Cave and Viridian City."


def _back_route11(st):
    if _exit_open(st, 6, 7):
        return "go_to DiglettsCave_SouthEntrance at x=6, y=7 (the cave house), toward Viridian City."
    return ("go_to Route11_EastEntrance_1F at x=65, y=10 (the gate building) and walk through it: leave by its west "
            "door.")


STAGE_NOW["league"].update({
    "SeafoamIslands_B4F": "go_to SeafoamIslands_B3F at x=15, y=9 (the ladder up), toward the cave exit.",
    "SeafoamIslands_B3F": "go_to SeafoamIslands_B2F at x=8, y=14 (the ladder up).",
    "SeafoamIslands_B2F": "go_to SeafoamIslands_B1F at x=17, y=9 (the ladder up).",
    "SeafoamIslands_B1F": "go_to SeafoamIslands_1F at x=10, y=6 (the ladder up).",
    "SeafoamIslands_1F": "go_to Route20 (the cave exit at the bottom left).",
    "Route20": "go_to EAST (Route 19), then NORTH to Fuchsia City.",
    "Route19": "go_to NORTH (Fuchsia City).",
    "FuchsiaCity": lambda st: ("your Pokemon are hurt: go_to FuchsiaCity_PokemonCenter_1F first." if _hurt(st)
                               else "go_to EAST (Route 15), on the way back to Viridian City."),
    "FuchsiaCity_PokemonCenter_1F": _center("FuchsiaCity"),
    "Route15": _route15_east,
    "Route15_WestEntrance_1F": "go_to Route15 at x=11, y=6 (the east door), then EAST.",
    "Route14": "go_to EAST (Route 13).",
    "Route13": "go_to NORTH (Route 12).",
    "Route12": _back_route12,
    "Route12_NorthEntrance_1F": "go_to Route12 at x=5, y=11 (the door at the bottom).",
    "Route11": _back_route11,
    "Route11_EastEntrance_1F": "go_to Route11 at x=1, y=6 (the west door), then WEST.",
    "Route11_EastEntrance_2F": "go_to Route11_EastEntrance_1F (the stairs), then leave by the west door.",
    "DiglettsCave_SouthEntrance": "go_to DiglettsCave_B1F (the ladder down).",
    "DiglettsCave_B1F": "go_to DiglettsCave_NorthEntrance at x=3, y=3 (the ladder at the far top left).",
    "DiglettsCave_NorthEntrance": "go_to Route2 (the exit).",
    "Route2": _route2_south,
    "Route2_EastBuilding": "go_to Route2 at x=7, y=10 (the door at the bottom).",
})


# 피드백(game2): 공이 없는데 발전소 안은 '나가서 공을 사라', 10번도로는 '발전소로 가라' -> 입구에서 들락날락 반복.
# 공은 가장 가까운 블루시티 상점 (POKE BALL) 에서 산다 (10번도로 -> 강을 거슬러 9번도로 -> 블루시티). 돈이 모자라면
# 잡지 말고 쓰러뜨리고 지나간다 (FLAG_FOUGHT_ZAPDOS 가 켜져 다음 단계로)
BALL_MONEY = 1000


def _no_balls(st) -> bool:
    from .advisor import BALLS, bag_count
    try:
        return not bag_count(st, BALLS)
    except Exception:
        return False


def _ball_trip(st) -> bool:
    return _no_balls(st) and getattr(st, "money", 0) >= BALL_MONEY and not _badly_hurt(st)


def _zap_with_balls(orig, trip):
    def now(st):
        if _ball_trip(st):
            return trip(st) if callable(trip) else trip
        o = orig(st) if callable(orig) else orig
        return o
    return now


def _zap_plant(st):
    if _no_balls(st) and not _badly_hurt(st):
        if _ball_trip(st):
            return ("you have no Poke Balls for ZAPDOS: leave (go_to Route10) and buy POKE BALLs at the Cerulean City "
                    "Mart (Route 10 north -> Route 9 west -> Cerulean City).")
        return ("you have no Poke Balls and not enough money to buy them: go_to Zapdos (the bird at x=5, y=11) and "
                "press A, then just beat it with fight (it is not needed to finish the game).")
    return _power_plant(st)


def _zap_cerulean_mart(st):
    if _no_balls(st):
        n = max(1, min(20, getattr(st, "money", 0) // 200))
        return f"use buy with item POKE BALL and quantity {n}, then leave with go_to CeruleanCity."
    return "you have Poke Balls: leave with go_to CeruleanCity, then EAST to Route 9, Route 10 and the Power Plant."


_ZAP = STAGE_NOW["zapdos"]
_ZAP["PowerPlant"] = _zap_plant
_ZAP["Route10"] = _zap_with_balls(_ZAP["Route10"], "you have no Poke Balls for ZAPDOS: go_to WEST (Route 9) (go_to "
                                  "surfs back up the river by itself), then buy POKE BALLs in Cerulean City.")
_ZAP["Route9"] = _zap_with_balls(_ZAP["Route9"], _blaine_route9)
_ZAP["CeruleanCity"] = _zap_with_balls(_ZAP["CeruleanCity"], "you have no Poke Balls for ZAPDOS: go_to "
                                       "CeruleanCity_Mart (the Poke Mart, blue roof) and buy POKE BALLs.")
_ZAP["CeruleanCity_Mart"] = _zap_cerulean_mart


# ---- 비전머신02 (공중날기) 여행. 지도는 pret data/maps (map.json warp/connections) 로 확인
def _town_go(town: str, center: str, nxt: str):
    return lambda st: (f"your Pokemon are hurt: go_to {center} first." if _hurt(st) else nxt)


def _hm02_route16(st):
    if st.x <= 20:
        return "go_to Route16_House at x=10, y=5 (the small house): the woman inside gives HM02 FLY."
    if st.y <= 10:
        return ("go_to Route16_NorthEntrance_1F at x=27, y=6 (the gate building) and walk through it: leave by its "
                "west door.")
    if _exit_open(st, 27, 6):
        return "go_to Route16_NorthEntrance_1F at x=27, y=6 (the gate building on the north side)."
    return ("a small tree blocks the north path: go_to small tree (needs CUT) at x=41, y=11, press A and answer YES "
            "to cut it. Then go_to Route16_NorthEntrance_1F at x=27, y=6. (The south path is blocked by a sleeping "
            "SNORLAX: do not go there.)")


STAGE_NOW["hm02"] = {
    "Route23": "go_to Route22_NorthEntrance at x=8, y=153 (the gate building at the bottom), then Viridian City.",
    "Route22_NorthEntrance": "go_to Route22 at x=7, y=10 (the door at the bottom).",
    "Route22": "go_to EAST (Viridian City).",
    "ViridianCity_Gym": "leave with go_to ViridianCity.",
    "ViridianCity": _town_go("ViridianCity", "ViridianCity_PokemonCenter_1F",
                             "side trip for HM02 FLY: go_to NORTH (Route 2), toward Diglett's Cave."),
    "ViridianCity_PokemonCenter_1F": _center("ViridianCity"),
    "Route2": _art_route2,
    "Route2_EastBuilding": "go_to Route2 at x=7, y=1 (the door at the top).",
    "DiglettsCave_NorthEntrance": "go_to DiglettsCave_B1F (the ladder down).",
    "DiglettsCave_B1F": "go_to DiglettsCave_SouthEntrance at x=82, y=71 (the ladder at the far bottom right).",
    "DiglettsCave_SouthEntrance": "go_to Route11 (the exit).",
    "Route11": "go_to WEST (Vermilion City).",
    "VermilionCity": _town_go("VermilionCity", "VermilionCity_PokemonCenter_1F", "go_to NORTH (Route 6)."),
    "VermilionCity_PokemonCenter_1F": _center("VermilionCity"),
    "Route6": ("go_to Route6_NorthEntrance at x=12, y=5 (the gate building at the top) and walk through it to "
               "Saffron City."),
    "Route6_NorthEntrance": "go_to SaffronCity at x=4, y=1 (the north door).",
    "SaffronCity": _town_go("SaffronCity", "SaffronCity_PokemonCenter_1F",
                            "go_to Route7_EastEntrance at x=8, y=27 (the gate building on the west side) and walk "
                            "through it to Route 7."),
    "SaffronCity_PokemonCenter_1F": _center("SaffronCity"),
    "Route7_EastEntrance": "go_to Route7 at x=1, y=5 (the west door).",
    "Route7": "go_to WEST (Celadon City).",
    "CeladonCity": _town_go("CeladonCity", "CeladonCity_PokemonCenter_1F", "go_to WEST (Route 16)."),
    "CeladonCity_PokemonCenter_1F": _center("CeladonCity"),
    "Route16": _hm02_route16,
    "Route16_NorthEntrance_1F": "go_to Route16 at x=1, y=3 (the west door at the top).",
    "Route16_House": "go_to person at x=4, y=2 (the woman) and press A through her text: she gives HM02 FLY.",
}

# 비전머신02 를 받은 뒤 (리그 단계): 날아서 상록시티로 돌아가 23번도로에서 훈련
_FLY_HOME = "go_to ViridianCity: FLY takes you there (go_to teaches FLY first if nobody knows it)."


def _fly_indigo(st) -> bool:
    return bool((getattr(st, "story", None) or {}).get("map_IndigoPlateau")) and _flies(st)


def _flies(st) -> bool:
    if guide.FLY_GAVE_UP:
        return False
    knows = any(getattr(mv, "id", 0) == 19 for m in st.party for mv in getattr(m, "moves", []))
    return knows or (_has_flyer(st) and _s(st, "hm02"))         # 비전머신02 를 안 받은 게임은 걸어간다


def _walk_route16(st):
    if st.x <= 20:
        return ("walk back to Viridian City: go_to Route16_NorthEntrance_1F at x=20, y=6 (the gate building) and walk "
                "through it to its east door.")
    if _edge_open(st, "EAST"):
        return "walk back to Viridian City: go_to EAST (Celadon City)."
    return ("a small tree blocks the way east: go_to small tree at x=41, y=11, press A and answer YES to CUT it. "
            "Then go_to EAST (Celadon City).")


_WALK_HOME = {
    "Route16_House": "go_to Route16 (outside).",
    "Route16_NorthEntrance_1F": "go_to Route16 at x=11, y=3 (the east door at the top).",
    "Route16": _walk_route16,
    "CeladonCity": "walk back to Viridian City: go_to EAST (Route 7).",
    "Route7": "go_to Route7_EastEntrance at x=15, y=10 (the gate building east) and walk through it to Saffron City.",
    "Route7_EastEntrance": "go_to SaffronCity at x=11, y=5 (the east door).",
    "SaffronCity": "go_to Route6_NorthEntrance (the gate building at the bottom, x=34, y=46), then south.",
    "Route6_NorthEntrance": "go_to Route6 at x=4, y=9 (the door at the bottom), then SOUTH to Vermilion City.",
    "Route6": "go_to SOUTH (Vermilion City).",
    "VermilionCity": "go_to EAST (Route 11) toward Diglett's Cave.",
    "Route11": "go_to DiglettsCave_SouthEntrance (the cave house at x=6, y=7).",
    "DiglettsCave_SouthEntrance": "go_to DiglettsCave_B1F (the ladder down).",
    "DiglettsCave_B1F": "go_to DiglettsCave_NorthEntrance (the ladder at the far top left, x=3, y=3).",
    "DiglettsCave_NorthEntrance": "go_to Route2 (the exit).",
    "Route2": _route2_south,
    "Route2_EastBuilding": "go_to Route2 at x=7, y=10 (the door at the bottom).",
}


def _home(m: str, fly: str):
    walk = _WALK_HOME[m]
    def now(st):
        if m.endswith(("City", "Town")) and _hurt(st):
            return f"your Pokemon are hurt: go_to {m}_PokemonCenter_1F first."
        if _flies(st):
            return fly
        return walk(st) if callable(walk) else walk
    return now


for _m in ("Route16", "Route7", "CeladonCity", "SaffronCity", "Route6", "VermilionCity", "Route11", "Route2"):
    STAGE_NOW["league"].setdefault(_m, _home(_m, _FLY_HOME))
for _m, _door in (("Route16_House", "Route16"), ("Route16_NorthEntrance_1F", "Route16 at x=1, y=3"),
                  ("Route7_EastEntrance", "Route7 at x=1, y=5"), ("Route6_NorthEntrance", "SaffronCity at x=4, y=1"),
                  ("DiglettsCave_SouthEntrance", "Route11"), ("Route2_EastBuilding", "Route2 at x=7, y=1")):
    STAGE_NOW["league"].setdefault(_m, _home(_m, f"go_to {_door} (outside), then {_FLY_HOME}"))
for _m in ("DiglettsCave_B1F", "DiglettsCave_NorthEntrance"):
    STAGE_NOW["league"].setdefault(_m, _home(_m, f"go_to {'DiglettsCave_NorthEntrance' if _m.endswith('B1F') else 'Route2'} "
                                             "(outside), then " + _FLY_HOME))


# ---- 비전머신02 를 강연 전에: 썬더 (발전소/10번도로) 나 노랑시티에서 바로 간다. 노랑시티까지는 강연 단계와 같은 길
for _m in ("PowerPlant", "Route10", "Route10_PokemonCenter_1F", "Route9", "CeruleanCity", "CeruleanCity_PokemonCenter_1F",
           "Route5", "Route5_SouthEntrance", "SaffronCity_Gym"):
    STAGE_NOW["hm02"].setdefault(_m, STAGE_NOW["blaine"][_m])


def _fly_south(st) -> str:
    """받은 뒤: 홍련섬에 가 봤으면 바로 홍련섬, 아니면 태초마을 (남쪽 바다가 21번수로) 로 난다"""
    town = "CinnabarIsland" if _s(st, "map_CinnabarIsland") else "PalletTown"
    return f"go_to {town}: FLY takes you there (go_to teaches FLY first if nobody knows it), on the way to Blaine."


def _air_blaine(m: str, walk, door: str = ""):
    def now(st):
        if m.endswith("City") and _hurt(st):
            return f"your Pokemon are hurt: go_to {m}_PokemonCenter_1F first."
        if _flies(st):
            return (f"go_to {door} (outside), then " if door else "") + _fly_south(st)
        return walk(st) if callable(walk) else walk
    return now


for _m, _door in (("Route16", ""), ("CeladonCity", ""), ("Route7", ""), ("Route16_House", "Route16"),
                  ("Route16_NorthEntrance_1F", "Route16 at x=1, y=3"), ("Route7_EastEntrance", "Route7 at x=1, y=5")):
    STAGE_NOW["blaine"][_m] = _air_blaine(_m, _WALK_HOME[_m], _door)
for _m in ("SaffronCity", "Route6", "VermilionCity", "Route11", "Route2", "Route5", "CeruleanCity"):
    STAGE_NOW["blaine"][_m] = _air_blaine(_m, STAGE_NOW["blaine"][_m])


# ---- 22번도로 라이벌에게 졌고 센 회복약이 없으면 홍련섬에서 고급상처약을 산다. 피드백(game1): $38192 를 두고 회복약 0개로
# 두 번 전멸 (마지막 리자몽 16/161). 상록시티 상점은 POTION 뿐이고 (pret), 석영고원은 라이벌 뒤다. 남은 약은 사천왕전에 쓴다
RIVAL_POTIONS, RIVAL_BUY = 3, 20


def rival_shop(st) -> int:
    """살 고급상처약 개수 (0 = 안 간다)"""
    from .advisor import PRICES, bag_count
    if (not _s(st, "route22_rival") or not guide.GYM_LOSSES.get("Route22") or "CinnabarIsland_Mart" in guide.MART_GAVE_UP
            or getattr(st, "bag", None) is None or bag_count(st, STRONG_POTIONS) >= RIVAL_POTIONS or _no_surfer(st)):
        return 0
    n = min(RIVAL_BUY, getattr(st, "money", 0) // PRICES["HYPER POTION"])
    return n if n >= 5 else 0


FULL_HEALS = 3       # 피드백(3회차 game2/game4): 챔피언로드에서 마비된 채 싸우다 무너짐 (치료약 0개)


def cinnabar_shop(st):
    """홍련섬에서 (살 것, 개수) 또는 None. 회복약을 사러 갔으면 만병통치제부터 챙긴다"""
    from .advisor import bag_count
    plan = _cinnabar_potions(st)
    heals = FULL_HEALS - bag_count(st, ("FULL HEAL",)) if plan else 0
    return ("FULL HEAL", heals) if heals > 0 and getattr(st, "money", 0) >= CAVE_MONEY else plan


def _cinnabar_potions(st):
    """홍련섬에서 (살 것, 개수) 또는 None. 라이벌에게 졌거나, 라이벌은 넘었는데 석영고원에 못 가 본 채 센 회복약이 없을 때.
    피드백(세 게임): 회복약 0개, $30000~$60000 로 챔피언로드에서 전멸. 석영고원의 풀회복약은 2500, 여기 고급상처약은 1200"""
    from .advisor import bag_count
    n = rival_shop(st)
    if n:
        return "HYPER POTION", n
    if (not _s(st, "route22_rival_beaten") or _s(st, "map_IndigoPlateau") or getattr(st, "bag", None) is None
            or bag_count(st, STRONG_POTIONS) >= RIVAL_POTIONS or _no_surfer(st)):
        return None
    if getattr(st, "money", 0) < CAVE_MONEY and not bag_count(st, ("REVIVE",)):
        return None
    plan = league_shop(st, "CinnabarIsland_Mart")
    return plan and (plan[0], min(plan[1], RIVAL_BUY))


CAVE_MONEY = 10000
_TO_CINNABAR = {"Route22": "EAST (Viridian City)", "ViridianCity": "SOUTH (Route 1)", "Route1": "SOUTH (Pallet Town)",
                "PalletTown": "SOUTH (it surfs down Route 21)", "Route21_North": "SOUTH (keep surfing)",
                "Route21_South": "SOUTH (Cinnabar Island)"}
_WHY_SHOP = ("your rival on Route 22 and Victory Road are hard to beat without strong potions, so buy HYPER POTIONs on "
             "Cinnabar Island first: ")


def _rival_stop(m: str, orig):
    def now(st):
        shop = cinnabar_shop(st)
        if shop and not (m.endswith(("City", "Island")) and _hurt(st)):
            if m == "CinnabarIsland_Mart":
                return f"use buy with item {shop[0]} and quantity {shop[1]}, then leave with go_to CinnabarIsland."
            if m == "CinnabarIsland":
                return _WHY_SHOP + "go_to CinnabarIsland_Mart (x=19, y=11)."
            if _flies(st) and _s(st, "map_CinnabarIsland") and not m.startswith("Route21"):
                return _WHY_SHOP + "go_to CinnabarIsland: FLY takes you there."
            return _WHY_SHOP + f"go_to {_TO_CINNABAR[m]}."
        return orig(st) if callable(orig) else orig
    return now


def _cinnabar_counter(st):
    """피드백(3회차 game3): 돈 3060 -> 홍련섬은 '고급상처약 2개를 사라', 상점 안은 '다 샀으니 나가라' 라서 문만 들락거림"""
    return (_mart_before_gym("CinnabarIsland")(st) if _potion_plan(st, "CinnabarIsland_Mart")
            else "done shopping: leave with go_to CinnabarIsland.")


for _m in (*_TO_CINNABAR, "CinnabarIsland", "CinnabarIsland_Mart"):
    STAGE_NOW["league"][_m] = _rival_stop(_m, STAGE_NOW["league"].get(_m) or (
        _cinnabar_counter if _m == "CinnabarIsland_Mart" else STAGE_NOW["giovanni"][_m]))
STAGE_NOW["league"].setdefault("CinnabarIsland_PokemonCenter_1F", _center("CinnabarIsland"))


# ---- 눈보라 (TM14) 가지러 다녀오기 ------------------------------------------------------------------------------------
# 사용자 결정 (12/25, game4): 라프라스가 Lv31 에 배우는 ICE BEAM 을 놓쳐 얼음 공격기가 없다 (목호의 DRAGONITE 에게 4배,
# DRAGONAIR 와 AERODACTYL 에게 2배). 석영고원에 도착하면 홍련섬으로 날아가 포켓몬저택 지하 (23,4) 에서 가져오고, 가르치는
# 것은 go_to 가 스스로 한다 (agent._tm_to_teach).
# 열쇠를 가지러 갔을 때 안 주운 까닭: 석상 (27,5) 바로 옆방이지만 벽이 있어 27걸음을 돌아가야 해서 '지나가다 줍기' (10걸음) 밖
# 이었다. 길은 pret 지도 네 층 x 스위치 두 상태로 계산했다 (들어갈 때 234걸음, 나올 때 142걸음, 석상 세 번):
#   1F 계단 (10,13) -> 2F 계단 (9,3) [꺼짐일 때만 닿는다: 켜져 있으면 석상 (2,16)] -> 3F 석상 (12,5) 켜기 -> 구멍 (18,18) ->
#   1F 계단 (25,27) -> 지하 석상 (24,29) 끄기 -> TM14 -> 석상 (24,29) 켜기 -> 계단 (34,29) -> 1F 옆문 (34,33)
ICE_BEAM_LEVEL = 31      # pret level_up_learnsets.h: 그보다 낮은 라프라스는 곧 스스로 배운다
# 피드백(3회차 game4): 거북왕 Lv73~76 으로 목호까지 네 번 가서 네 번 다 졌다 (파도타기는 드래곤에게 반감). 모의: 풀피로 목호전만
# 할 때 하이드로펌프 -> 눈보라면 Lv77 65% -> 97%, 물기 -> 눈보라면 Lv68 7% -> 77%. 목호까지 갈 만한 레벨이 되면 가지러 간다
ICE_TURTLE = 70
_WHY_ICE = "your strong Water Pokemon has no Ice move, and Ice does 4x damage to Lance's DRAGONITE: TM14 BLIZZARD "


def ice_trip(st) -> bool:
    """눈보라를 가지러 가야 하는지 (석영고원에 가 봤고, 홍련섬까지 날아갔다 올 수 있을 때)"""
    return bool(league_ready(st) and _fly_indigo(st) and _s(st, "map_CinnabarIsland") and not _s(st, "tm14")
                and any((m.species_id == 131 and m.level >= ICE_BEAM_LEVEL or m.species_id == 9 and m.level >= ICE_TURTLE)
                        and not any(mv.power and mv.type == "ICE" for mv in m.moves) for m in st.party))


def _ice_first(line: str, orig):
    """눈보라를 가지러 갈 때는 line, 아니면 (다쳤을 때도) 원래 안내"""
    def now(st):
        if ice_trip(st) and not _hurt(st):
            return line
        return orig(st) if callable(orig) else orig
    return now


def _back_to_plateau(orig):
    """석영고원에 가 본 게임이 홍련섬에 있으면 상록시티를 거치지 않고 바로 날아간다"""
    def now(st):
        if _fly_indigo(st) and not _hurt(st):
            return "go_to IndigoPlateau_Exterior: FLY takes you back to the Pokemon League."
        return orig(st) if callable(orig) else orig
    return now


def _ice_mansion(floor: str):
    def now(st):
        on = bool((getattr(st, "puzzle", {}) or {}).get("switch"))
        leave = not ice_trip(st) or _badly_hurt(st)              # 많이 다쳤으면 나가서 회복하고 다시 온다
        opens = lambda x, y: _exit_open(st, x, y)
        statue = lambda x, y, why: (f"go_to sign or machine at x={x}, y={y} (the statue), press A and answer YES: its secret "
                                    f"switch {why}.")
        if floor == "1F":
            if leave and opens(34, 33):
                return "go_to CinnabarIsland at x=34, y=33 (the side door out of the mansion)."
            if opens(25, 27):
                return ("go_to PokemonMansion_B1F at x=25, y=27 (stairs down)" +
                        (" and press the switch there: it opens the side door." if leave else
                         ": TM14 BLIZZARD is in the basement."))
            if leave:
                return "go_to CinnabarIsland (the door at the bottom) and leave the mansion."
            return "go_to PokemonMansion_2F at x=10, y=13 (stairs up), on the way to TM14 BLIZZARD."
        if floor == "2F":
            if leave and opens(6, 14):
                return "go_to PokemonMansion_1F at x=6, y=14 (stairs down) and leave the mansion."
            for x, y in ((9, 3), (34, 22)):
                if opens(x, y):
                    return f"go_to PokemonMansion_3F at x={x}, y={y} (stairs up)."
            return statue(2, 16, "opens the way to the stairs at the top left")
        if floor == "3F":
            if opens(18, 18):
                return ("go_to PokemonMansion_1F at x=18, y=18 (the hole in the floor): you fall to the part of 1F with the "
                        "stairs to the basement.")
            if opens(11, 11):
                return "this room is a dead end: go_to PokemonMansion_2F at x=11, y=11 (stairs down)."
            if leave:
                return "go_to PokemonMansion_2F at x=8, y=3 (stairs down) and leave the mansion."
            return statue(12, 5, "opens the way to the holes in the floor")
        stairs = opens(34, 29)                                   # 지하: 켜져 있으면 계단 쪽과 TM14 쪽이 서로 막힌다
        if not leave and on == stairs:
            return statue(24, 29, "opens the way to TM14 BLIZZARD")
        if not leave:
            return "go_to Poke Ball at x=23, y=4 and press A: it is TM14 BLIZZARD."
        if not stairs:
            return statue(27, 5, "opens the way to the stairs")
        if not on:                                               # 1F 옆문은 켜져 있을 때만 이어진다
            return statue(24, 29, "opens the side door upstairs") + " (NOT the statue at x=27, y=5.)"
        return "go_to PokemonMansion_1F at x=34, y=29 (the stairs up) and leave the mansion."
    return now


STAGE_NOW["league"].update({
    "IndigoPlateau_PokemonCenter_1F": _ice_first(
        _WHY_ICE + "lies in the Pokemon Mansion on Cinnabar Island. Get it first: go_to IndigoPlateau_Exterior, then go_to "
        "CinnabarIsland (FLY takes you there).", _plateau_center),
    "IndigoPlateau_Exterior": _ice_first(
        "go_to CinnabarIsland: FLY takes you there. " + _WHY_ICE + "lies in the Pokemon Mansion.", _plateau_outside),
    "CinnabarIsland": _ice_first(
        "go_to PokemonMansion_1F (the burned house at x=8, y=3): " + _WHY_ICE + "lies in its basement.",
        _back_to_plateau(STAGE_NOW["league"]["CinnabarIsland"])),
    **{f"PokemonMansion_{_f}": _ice_mansion(_f) for _f in ("1F", "2F", "3F", "B1F")},
})
