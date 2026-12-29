"""자동 공략: 게임 진행도(RAM 의 이벤트 플래그·배지)를 보고 '지금 할 일' 을 고른다.

무료(로컬 전용) 모드에서는 계획을 고쳐 줄 Claude 코치가 없어서, 처음 넣어 준 오프닝 계획이 끝나면
작은 모델이 목표 없이 헤맨다. 그래서 배지 8개 + 챔피언까지 단계별 공략을 넣고, 진행도에 맞는 단계를 보여 준다.

플래그 번호는 pret/pokefirered 의 include/constants/flags.h 와 맵 스크립트에서 확인한 값이다 (firered.STORY_FLAGS).
"""

from __future__ import annotations

import re

from dataclasses import dataclass
from typing import Callable

from . import entry_plan, sevii
from .firered import GameState
from .rom import R


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    done: Callable[[GameState], bool]
    goal: str
    level: int = 0   # 이 단계 상대의 최고 레벨 (FireRed 기준). 우리 팀이 많이 낮으면 훈련하라고 알려 준다


def _s(state: GameState, name: str) -> bool:
    return bool(state.story.get(name))


def _past_route23(state) -> bool:
    """챔피언로드 / 석영고원에 이미 들어갔으면 (23번도로 북쪽 포함) 프리저 여행을 건너뛴다"""
    name = getattr(state, "map_name", "") or ""
    if name.startswith(("VictoryRoad_", "IndigoPlateau_", "PokemonLeague_")):
        return True
    return name == "Route23" and getattr(state, "y", 99) <= 27


# pret tmhm_learnsets.h TMHM(HM02_FLY) 1~2세대 (agent.FLY_SPECIES 와 같음)
FLY_SPECIES = frozenset([6, 16, 17, 18, 21, 22, 83, 84, 85, 142, 144, 145, 146, 149, 151, 163, 164, 169, 176, 178,
                         198, 225, 227, 249, 250])


def _has_flyer(st) -> bool:
    return any(m.species_id in FLY_SPECIES for m in getattr(st, "party", []) or [])


def _has_cutter(st) -> bool:
    """16번도로 북쪽 길의 나무 (41,11) 를 벨 수 있는지"""
    from .agent import Agent
    return any(m.species_id in Agent.CUT_SPECIES or any(getattr(mv, "id", 0) == 15 for mv in getattr(m, "moves", []))
               for m in getattr(st, "party", []) or [])


# 디그다굴을 북쪽으로 나온 뒤 (2번도로부터 남쪽 바다까지). 원작 지도로 재면 굴 가운데 (33,29) 에서 반반이고, 나온 뒤에는
# 되돌아가는 쪽이 더 길다
_NEAR_CINNABAR = ("Route2_", "ViridianCity", "PalletTown", "Route21_")


def _hm02_done(st) -> bool:
    """받았거나, 받아도 쓸 수 없거나, 홍련섬에 이미 갔거나 다 와서 되돌아가면 손해일 때"""
    here = str(getattr(st, "map_name", "") or "")
    return bool(_s(st, "hm02") or _s(st, "map_CinnabarIsland") or _past_route23(st)
                or here in ("Route1", "Route2") or here.startswith(_NEAR_CINNABAR)
                or not _has_flyer(st) or not _has_cutter(st))


def _badge(name: str) -> Callable[[GameState], bool]:
    return lambda st: name in st.badges


SKIP_ARTICUNO = True

STAGES: list[Stage] = [
    Stage("starter", "Get your first Pokemon",
          lambda st: _s(st, "starter") or bool(st.party),
          "Leave the house (go_to PalletTown_PlayersHouse_1F for the stairs, then go_to PalletTown for the door "
          "at the bottom of 1F). In Pallet Town walk NORTH to the top "
          "edge, toward Route 1. Professor Oak stops you and takes you to his lab: press A through the talk. "
          "In the lab the three Poke Balls are on the table right of Oak (x=8..10, y=4): stand on the tile just BELOW "
          "one (y=5), face UP, press A, then choose YES (Bulbasaur x=8, Squirtle x=9, Charmander x=10: take the one "
          "your play style names). Then walk toward the exit at the bottom: your rival battles you, choose FIGHT and an attack."),
    Stage("parcel", "Deliver Oak's Parcel",
          lambda st: _s(st, "pokedex"),
          "If you are still in Oak's lab, leave through the EXIT at the bottom (x=5..7, y=12). Go NORTH through Route 1 to Viridian City (follow the 'MAP EDGE NORTH -> Route1' route in the Nearby list; walk around fences). Enter the Poke Mart (blue roof) and talk to the clerk to get "
          "OAK'S PARCEL. Walk back SOUTH to Pallet Town and talk to Professor Oak in his lab. He gives you a Pokedex."),
    Stage("brock", "Beat Brock (Pewter City)", _badge("Boulder"),
          "From Viridian City go NORTH: Route 2, then Viridian Forest (a maze of trees, keep heading north), then "
          "Pewter City. Heal at the Pokemon Center (red roof). Brock uses Rock types: Water or Grass moves are strong "
          "against him. The gym is in the middle of the city.", 14),
    Stage("misty", "Beat Misty (Cerulean City)", _badge("Cascade"),
          "From Pewter City go EAST on Route 3 to Mt. Moon (Pokemon Center at the entrance). Go through the caves "
          "(use the ladders); near the end take one fossil. Exit to Route 4 and go EAST to Cerulean City. "
          "Misty uses Water types: Grass or Electric moves are strong.", 21),
    Stage("bill", "Get the S.S. Ticket from Bill",
          lambda st: _s(st, "ss_ticket"),
          "From Cerulean City go NORTH over the bridge (Route 24: trainers and your rival), then EAST along Route 25 "
          "to Bill's Sea Cottage at the end. Talk to Bill and help him (use the machine/PC when he asks), then talk to "
          "him again to get the S.S. TICKET."),
    Stage("ssanne", "Get HM01 Cut on the S.S. Anne",
          lambda st: _s(st, "hm01"),
          "From Cerulean City go SOUTH to Route 5, enter the Underground Path building and walk through the tunnel to "
          "Route 6, then SOUTH to Vermilion City. Go to the harbor at the south, show the ticket and board the "
          "S.S. Anne. Find the Captain's room upstairs at the far end and talk to him to get HM01 CUT."),
    Stage("surge", "Beat Lt. Surge (Vermilion City)", _badge("Thunder"),
          "Teach CUT: use the learn tool (outside battle it teaches HM01 CUT for you). A small tree blocks the gym: "
          "go_to the small tree, press A and answer YES to cut it. Lt. Surge uses Electric types: Ground types (Diglett, from Diglett's Cave east "
          "of Vermilion) are immune. In the gym, search the trash cans with A to find two hidden switches.", 24),
    Stage("erika", "Beat Erika (Celadon City)", _badge("Rainbow"),
          "Go back to Cerulean City and go EAST onto Route 9 (cut the small tree). Follow Route 10 SOUTH to Rock "
          "Tunnel (Pokemon Center outside); the tunnel is dark, keep going south. Exit to Lavender Town, go WEST on "
          "Route 8 into the Underground Path, through it to Route 7, then WEST to Celadon City. Erika uses Grass "
          "types: Fire, Flying, Ice and Poison moves are strong. Cut the tree in front of the gym.", 29),
    Stage("hideout", "Defeat Team Rocket under the Game Corner",
          lambda st: _s(st, "hideout_giovanni"),
          "In Celadon City enter the Game Corner. A Rocket guards a poster at the back: beat him, then press A on the "
          "poster to open the stairs. Go down to the bottom floor (some floors have arrow tiles that slide you). "
          "A Rocket there drops the LIFT KEY; use the elevator to reach Giovanni. Beat him and pick up the SILPH "
          "SCOPE he drops. Also: in Celadon Mansion (big building) 1F the old lady gives you TEA, needed later.", 29),
    Stage("tower", "Rescue Mr. Fuji (Pokemon Tower, Lavender Town)",
          lambda st: _s(st, "fuji"),
          "Have the SILPH SCOPE in your bag. In Lavender Town climb the Pokemon Tower to the top (7F). On 6F a ghost "
          "blocks the stairs: the Silph Scope shows it is a Marowak, beat it. Beat the Rockets on 7F and talk to "
          "Mr. Fuji. He then gives you the POKE FLUTE in his house in Lavender Town.", 30),
    Stage("koga", "Beat Koga (Fuchsia City)", _badge("Soul"),
          "If you do not have the POKE FLUTE, talk to Mr. Fuji in his house in Lavender Town. From Lavender go SOUTH "
          "on Route 12. A sleeping Snorlax blocks the road: face it, press A, use the Poke Flute, then win or catch it. "
          "Keep going along Routes 12, 13, 14 and 15 to Fuchsia City. Koga uses Poison types: Psychic and Ground moves "
          "are strong. The gym has invisible walls.", 43),
    Stage("safari", "Get HM03 Surf and HM04 Strength (Fuchsia City)",
          lambda st: _s(st, "hm03") and _s(st, "hm04"),
          "Enter the Safari Zone (north side of Fuchsia City, $500, limited steps). Reach the far area and enter the "
          "Secret House to get HM03 SURF. Find the GOLD TEETH on the ground in the west area. Give the Gold Teeth to "
          "the Warden (house in Fuchsia City) to get HM04 STRENGTH. Teach both to your Pokemon."),
    Stage("silph", "Free Silph Co. (Saffron City)",
          lambda st: _s(st, "silph_freed"),
          "You need the TEA (Celadon Mansion 1F, the old lady). Walk into any gate house around Saffron City and the "
          "guard takes the tea and lets you in. Enter Silph Co. (the tallest building). Find the CARD KEY on 5F to "
          "open locked doors; use the warp tiles. Beat your rival on 7F and Giovanni on 11F.", 41),
    Stage("sabrina", "Beat Sabrina (Saffron City)", _badge("Marsh"),
          "Saffron Gym is a maze of warp tiles: step on them to move between rooms. Sabrina uses Psychic types: Bug "
          "and Ghost moves help, Dark types are safe.", 43),
    Stage("zapdos", "Catch ZAPDOS (Power Plant, Route 10)", 
          lambda st: not entry_plan.plant_trip(st) if entry_plan.WANT else _s(st, "fought_zapdos"),
          "A side trip for the legendary bird ZAPDOS (Lv50). From Saffron go NORTH through the gate to Route 5 and "
          "Cerulean City, then EAST on Route 9 to Route 10. Surf down the river south of the Pokemon Center to the "
          "Power Plant. Inside, walk to ZAPDOS (far west side) and press A. Throw the MASTER BALL (from the Silph "
          "President) right away. If it gets knocked out, the game rewinds to just before the battle.", 50),
    # 사용자 요청: 비행 포켓몬이 있으면 공중날기 (비전머신02 는 16번도로 집의 여자, pret Route16_House, FLAG_GOT_HM02).
    # 비주기 뒤에 받으러 가면 상록 -> 디그다굴 -> 갈색 -> 무지개를 왕복한다 -> 노랑시티 옆을 지나는 강연 전에 받고
    # 태초마을까지 날아간다 (pret 지도 BFS: 1,479 -> 460 걸음). 홍련섬에 이미 간 게임은 되돌아가지 않고 리그로 간다
    Stage("hm02", "Get HM02 FLY (Route 16, west of Celadon City)", lambda st: _hm02_done(st),
          "A short side trip for HM02 FLY (then your flying Pokemon can fly you to any town you visited). From Saffron "
          "City go WEST through the gate to Route 7 and Celadon City, then WEST to Route 16. Cut the small tree on the "
          "north side, walk through the gate building, and talk to the woman in the house: she gives HM02. Then FLY to "
          "Pallet Town, on the way to Cinnabar Island.", 45),
    Stage("blaine", "Beat Blaine (Cinnabar Island)", _badge("Volcano"),
          "Teach SURF. From Pallet Town go SOUTH to the water, face it, press A and Surf down Route 21 to Cinnabar "
          "Island. The gym is locked: get the SECRET KEY on B1F of the Pokemon Mansion (burned building). Blaine uses "
          "Fire types: Water and Ground moves are strong. If Bill asks you to sail to One Island, answer NO: it is "
          "not needed to finish the game.", 47),
    Stage("giovanni", "Beat Giovanni (Viridian City)", _badge("Earth"),
          "The Viridian City Gym opens once you have 7 badges. Go to Viridian City (Surf back north to Pallet Town, "
          "then Route 1 north). Giovanni uses Ground types: Water, Grass and Ice moves are strong.", 50),
    # 사용자 요청: 목호 (드래곤) 대비로 프리저 (얼음, 냉동빔 Lv49) 를 잡고 챔피언로드로. 쌍둥이섬은 서쪽 (홍련섬) 에서
    # 들어가면 B3F 물살에 막혀 바위 퍼즐에 못 닿는다 (pret 지도 BFS) -> 연분홍시티 남쪽 19/20번 수로의 동쪽 입구 (60,8).
    # 이미 챔피언로드/석영고원에 들어간 게임은 되돌리지 않는다
    Stage("articuno", "Catch ARTICUNO (Seafoam Islands)",
          # 사용자 요청: 프리저는 잡지 않고 바로 챔피언로드로 (LAPRAS 를 키워서 민다). 되돌리려면 SKIP_ARTICUNO = False
          lambda st: SKIP_ARTICUNO or _s(st, "fought_articuno") or _past_route23(st),
          "A side trip for the legendary bird ARTICUNO (Lv50, Ice: its ICE BEAM beats Lance's dragons). From "
          "Viridian City go NORTH to Route 2, through Diglett's Cave to Route 11, EAST through the gate to Route 12, "
          "then SOUTH along Routes 12-15 to Fuchsia City (buy ULTRA BALLs there). Surf SOUTH on Route 19 and WEST on "
          "Route 20 to the Seafoam Islands cave on the east side. Go down the ladders to B3F, push two boulders into "
          "the holes with STRENGTH (go_to does it), then take the ladder to B4F and surf to ARTICUNO.", 50),
    Stage("league", "Become Champion (Indigo Plateau)",
          lambda st: st.game_clear,
          "From Viridian City go WEST on Route 22, then NORTH on Route 23 (guards check your badges). Victory Road needs "
          "STRENGTH: push boulders onto the floor switches. At Indigo Plateau heal and buy Full Restores and Revives. "
          "Beat Lorelei (Ice), Bruno (Fighting), Agatha (Ghost/Poison), Lance (Dragon) and the Champion, your rival.", 63),
]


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


# 다른 단계도 같은 문제 (스크린샷: Brock 단계에서 연구소 앞 'head north' -> walk UP -> 연구소로 다시 들어감)
STARTER = ""   # 사용자(2회차): 판마다 다른 스타팅. Agent 가 personas.starter_for 로 채운다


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
    if not STARTER or STARTER not in STARTER_BALL_X:
        return None
    others = ", ".join(f"{n} x={x}" for n, x in STARTER_BALL_X.items() if n != STARTER)
    return (f"take {STARTER}: go_to Poke Ball at x={STARTER_BALL_X[STARTER]}, y=4, then choose YES. "
            f"(The other balls are {others}: if the game names a different Pokemon, choose NO.)")


STAGE_NOW = {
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
}


def _exit_open(state: GameState, x: int, y: int) -> bool:
    """Nearby 목록에서 그 출구(x, y)까지 걸어갈 길이 있는지"""
    if (getattr(state, "x", None), getattr(state, "y", None)) == (x, y):
        # 피드백(game3): 저택 B1F 계단 (34,29) 위에 서 있으면 목록엔 'You are standing ON the EXIT' 뿐이라 '길 없음'으로
        # 보고, 갈 수 없는 열쇠 (5,7) 로 안내 -> 6번 no route
        return True
    for n in getattr(state, "nearby", []) or []:
        if n.startswith("EXIT") and f"y={y} " in n and "walk:" in n:
            m = re.search(r"at x=(\d+)(?:\.\.(\d+))?,", n)
            if m and int(m.group(1)) <= x <= int(m.group(2) or m.group(1)):
                return True
    return False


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


def _hurt(st) -> bool:
    from .advisor import lead_low_attacks
    if lead_low_attacks(st):
        return True
    if not any(m.hp < m.max_hp * 0.7 for m in getattr(st, "party", []) or []):
        return False
    if R.name == "emerald":
        from .story_emerald import far_from_center, worn
        return worn(st) or not far_from_center(st)
    return True


# 피드백(4게임 모두): 독수에게 VENUSAUR 혼자 회복약 없이 싸우다 전멸 (연막/작아지기로 빗나가고 자폭에 맞음).
# 관장 전에 그 마을 상점에서 회복약을 산다 (pret 상점 목록: advisor.MART_ITEMS)
POTIONS_BEFORE_GYM, POTIONS_TO_BUY = 4, 5
POTIONS_AFTER_LOSS = 10
RICH, POTIONS_IF_RICH = 10000, 8      # 피드백(3회차 game2): 5개를 9번도로에서 다 쓰고 $14192 를 든 채 바위터널에서 다침


# 피드백(game3): 노랑시티 상점에서 buy 가 계속 실패 -> agent.do_buy 가 두 번 실패한 상점을 여기 넣고, 공략은 그 상점을
# 다시 안내하지 않는다 (상점 <-> 시내 왕복 방지)
MART_GAVE_UP: set = set()


def _potion_plan(st, mart: str):
    """(살 회복약 이름, 개수) 또는 None: 회복약이 적고 돈이 있을 때."""
    from .advisor import HEAL_HP, MART_ITEMS, MART_SECOND, PRICES, bag_count
    if mart in MART_GAVE_UP or not hasattr(st, "bag"):
        return None
    stock = MART_ITEMS.get(mart, []) + MART_SECOND.get(mart, ([], ""))[0]
    item = next((n for n in ("HYPER POTION", "SUPER POTION", "POTION") if n in stock), None)
    have = bag_count(st, tuple(HEAL_HP))
    money = getattr(st, "money", 0)
    lost = money >= RICH and GYM_LOSSES.get(mart.replace("_Mart", "_Gym"), 0)
    if not item or have >= (POTIONS_IF_RICH if lost else POTIONS_BEFORE_GYM):
        return None
    n = POTIONS_IF_RICH if money >= RICH and item == "SUPER POTION" else POTIONS_TO_BUY
    if lost:        # 피드백(3회차 game1): $14300 를 들고 상처약 4개로 독수에게 다시 갔다 -> 한 번 졌으면 10개까지 채운다
        n = POTIONS_AFTER_LOSS - have
    n = min(n, money // PRICES[item])
    return (item, n) if n >= 2 else None


def _not_ready(st) -> bool:
    """관장 전에 센터에 들를지: 다쳤거나, 가장 센 포켓몬의 공격기 하나라도 PP 0. 피드백(3회차 game1): 이상해풀이 덩굴채찍 PP 0
    인 채로 웅의 체육관에 들어가 몸통박치기로만 싸움 (PP 합계로는 넉넉해 보였다)"""
    party = [m for m in getattr(st, "party", []) or [] if m.hp > 0]
    top = max(party, key=lambda m: m.level, default=None)
    return _hurt(st) or top is not None and any(mv.power and mv.pp == 0 for mv in getattr(top, "moves", None) or [])


def _town_with_gym(center: str, gym: str, mart: str | None = None):
    def now(st):
        if _not_ready(st):
            return f"your Pokemon are hurt: go_to {center} and talk to the Nurse first."
        plan = _potion_plan(st, mart) if mart else None
        if plan:
            return (f"buy potions first: go_to {mart} and use buy with item {plan[0]} and quantity {plan[1]}. "
                    "In the leader battle, use the heal tool when your strongest Pokemon's HP is low.")
        return f"go_to {gym} and battle the leader."
    return now


def _mart_before_gym(town: str):
    def now(st):
        plan = _potion_plan(st, st.map_name)
        if plan:
            return f"use buy with item {plan[0]} and quantity {plan[1]}, then leave with go_to {town}."
        return f"you have potions: leave with go_to {town}, then go to the gym."
    return now


def _gym(town: str, leader: str):
    return lambda st: (f"your Pokemon are hurt: leave (go_to {town}) and heal at the Pokemon Center first."
                       if _not_ready(st) else f"go_to {leader} and battle (use fight with the BEST MOVE). Beat the trainers in the way.")


def _center(town: str):
    return lambda st: ("go_to Nurse and press A through her text to heal." if _not_ready(st)
                       else f"you are healed: leave with go_to {town}.")


# 피드백: 체육관 안(웅 바로 앞)에서 'go_to PokemonCenter' 40번 -> 지금 맵 기준으로 할 일 하나
STAGE_NOW["brock"].update({
    "PewterCity": _town_with_gym("PewterCity_PokemonCenter_1F", "PewterCity_Gym", "PewterCity_Mart"),
    "PewterCity_Mart": _mart_before_gym("PewterCity"),
    "PewterCity_Gym": _gym("PewterCity", "Brock"),
    "PewterCity_PokemonCenter_1F": _center("PewterCity"),
})

# 피드백(game2/4): 이슬에게 계속 전멸 -> 진 체육관은 먼저 훈련. agent 가 전멸할 때 기록 (workdir/gym_losses.json)
GYM_LOSSES: dict = {}
# pret FRLG 관장 마지막 포켓몬 레벨
GYM_ACE = {"PewterCity_Gym": 14, "CeruleanCity_Gym": 21, "VermilionCity_Gym": 24, "CeladonCity_Gym": 29,
           "FuchsiaCity_Gym": 43, "SaffronCity_Gym": 43, "CinnabarIsland_Gym": 47, "ViridianCity_Gym": 50}


_LOSS_TOWNS = {"SilphCo": "SaffronCity", "SSAnne": "VermilionCity", "PokemonTower": "LavenderTown",
               "RocketHideout": "CeladonCity", "PokemonLeague": "IndigoPlateau"}


def drop_old_losses(st) -> list:
    """피드백(3회차 game2/4): 웅을 이기자 이슬을 건너뛰고 배표 단계로 가서 회색시티에 갇힘. gym_losses.json 에 2회차의 이슬
    패배가 남아 _misty_later 가 켜졌다 -> 이번 판에서 아직 가 보지 않은 도시의 기록은 지난 판 것이니 지운다. 지운 맵들"""
    if not _s(st, "starter"):
        return []                 # 스타팅도 없으면 새 판이거나 잘못 읽은 상태: 스타팅을 받은 뒤에 본다
    old = []
    for where in GYM_LOSSES:
        town = _LOSS_TOWNS.get(where.split("_")[0], where.split("_")[0])
        if f"map_{town}" in (st.story or {}) and not _s(st, f"map_{town}"):
            old.append(where)
    for where in old:
        del GYM_LOSSES[where]
    return old


def loss_level(st, gym: str) -> int:
    """진 적 있는 체육관이면 가장 센 포켓몬이 도달해야 할 레벨 (0 = 진 적 없거나 이미 도달)"""
    lost = GYM_LOSSES.get(gym, 0)
    if not lost or gym not in GYM_ACE:
        return 0
    need = GYM_ACE[gym] + 2 + 2 * lost
    ace = max(getattr(st, "party", []) or [], key=lambda m: m.level, default=None)
    if gym == "CeruleanCity_Gym" and _s(st, "hm01") and ace is not None and ace.species_id in (4, 5):
        # 피드백(3회차 game2): 리자드 Lv29 가 스타미를 2/56 까지 깎고 짐. 불 타입은 이슬에게 불리하니, 풀베기를 받고 갈색시티에
        # 온 김에 바로 옆 11번도로 트레이너들로 더 키우고 간다 (트레이너가 끝나면 레벨이 모자라도 도전)
        need = max(need, 32)
    if gym == "VermilionCity_Gym":
        need = min(need, 32)
    top = ace.level if ace is not None else 0
    return need if top < need else 0


def gym_train_level(st, gym: str) -> int:
    """24/25번도로에서 이 레벨까지 훈련 (0 = 필요 없음). 피드백(game2/4): 거기 야생은 약해 몇 시간을 해도 그대로 ->
    HM01 을 받고 돌아온 뒤에는 훈련하지 않고 바로 이슬에게 도전한다 (훈련은 11번도로 트레이너, 도전 자체도 경험치)"""
    if gym == "CeruleanCity_Gym" and _s(st, "hm01"):
        return 0
    return loss_level(st, gym)


# pret data/maps/Route11/map.json 에서 제자리에 서 있는 트레이너 (Lv17~21), 값은 opponents.h 번호.
# 걸어 다니는 DAVE (28,10) / YASU (50,14) 는 자리가 바뀌어 뺐다 (지나가다 눈에 띄면 배틀)
ROUTE11_TRAINERS = {(19, 8): 97, (16, 17): 258, (31, 8): 98, (32, 18): 222, (38, 15): 259, (42, 8): 221,
                    (50, 4): 261, (57, 16): 260}
ROUTE11_SKIP: set = set()      # 여러 번 가도 배틀이 안 된 트레이너 (agent_walk 가 넣음)


def route11_level(st) -> int:
    """11번도로에서 키울 목표 레벨 (0 = 필요 없음): 이슬에게 진 팀, 그리고 마티스에게 일곱 번 넘게 진 팀
    (3회차 game3 의 다섯 번은 다친 채 상처약 없이 진 것이라, 먼저 준비하고 다시 붙는다)"""
    if "Cascade" not in (getattr(st, "badges", None) or []):
        return loss_level(st, "CeruleanCity_Gym")
    return loss_level(st, "VermilionCity_Gym") if GYM_LOSSES.get("VermilionCity_Gym", 0) >= 7 else 0


def route11_left(st) -> list:
    """11번도로에서 더 싸울 트레이너 (레벨이 됐거나 플래그를 못 읽으면 없음)"""
    beaten = (getattr(st, "puzzle", None) or {}).get("r11_beaten")
    team = "Cascade" in (getattr(st, "badges", None) or []) and entry_plan.low(st, "surge")
    if beaten is None or not (route11_level(st) or team):
        return []
    return [xy for xy in ROUTE11_TRAINERS if xy not in beaten and xy not in ROUTE11_SKIP]


def misty_grind(st) -> int:
    """피드백(game2): 11번도로 트레이너를 다 이기고 Lv31~32 로 가도 6번째 패배 (스타미를 15/56 까지 깎았는데 이슬이 회복).
    풀/전기 공격기가 없는 팀이 5번 넘게 졌으면 더 키운다. 리자드는 Lv36 에 리자몽 + 날개치기 (pret LEARNSET).
    돌려주는 값 = 목표 레벨 (0 = 필요 없음)"""
    party = getattr(st, "party", []) or []
    lost = GYM_LOSSES.get("CeruleanCity_Gym", 0)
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


def _edge_open(st, direction: str) -> bool:
    return any(n.startswith(f"MAP EDGE {direction}") and "walk:" in n for n in getattr(st, "nearby", []) or [])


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


def _exit_walkable(st, coords: str, dest: str) -> bool:
    """Nearby 에 'x=.., y=.. -> dest (... walk: ...)' 출구가 걸어갈 수 있게 나와 있는지"""
    return any(f"{coords} -> {dest} " in n and "walk:" in n for n in getattr(st, "nearby", []) or [])


def _rock_tunnel(floor: str):
    """pret RockTunnel_1F/B1F map.json warp_events + map.bin 충돌로 구한 순서 (막히지 않은 칸끼리 이어진 덩어리):
    1F (17,2) 입구 -> 1F (45,2) -> B1F (38,28) ~ (33,3) -> 1F (4,2) ~ (20,13) -> B1F (27,12) ~ (2,3)
    -> 1F (45,21) ~ (18,37) 출구 -> Route10 (8,57). 지금 갈 수 있는 출구 중 가장 앞선 것을 고른다."""
    order = ([("x=18, y=37", "Route10", "the exit at the bottom"),
              ("x=20, y=13", "RockTunnel_B1F", "the ladder in the middle"),
              ("x=45, y=2", "RockTunnel_B1F", "the ladder at the top right")] if floor == "1F" else
             [("x=2, y=3", "RockTunnel_1F", "the ladder at the top left"),
              ("x=33, y=3", "RockTunnel_1F", "the ladder at the top")])

    def now(st):
        if floor == "1F" and _badly_hurt(st) and _exit_walkable(st, "x=17, y=2", "Route10"):
            # 피드백(3회차 game2): 상처약 없이 리자드 31/95, 슬리프 기절인데 터널 안으로 계속. 입구 바로 앞이 센터다
            return ("your Pokemon are badly hurt and the Pokemon Center is right outside: go_to Route10 at x=17, y=2 (the "
                    "entrance you came in), heal there, then come back.")
        for coords, dest, what in order:
            if _exit_walkable(st, coords, dest):
                return (f"go_to {dest} at {coords} ({what}). The tunnel is dark; trainers may stop you. "
                        "Rock Tunnel order: 1F top right ladder -> B1F top ladder -> 1F middle ladder -> B1F top "
                        "left ladder -> 1F exit at the bottom.")
        coords, dest, what = order[-1]
        return f"go_to {dest} at {coords} ({what})."
    return now


def _supplies_stop(st, town: str, why: str = "Rock Tunnel is long and has no Pokemon Center inside") -> str:
    """피드백(game1): 서지를 이긴 뒤 2마리 기절, 상처약도 안 사고 ($16496) 바위터널 쪽으로 감 -> 마을에서 회복/상처약부터"""
    if _hurt(st):
        return f"your Pokemon are hurt: go_to {town}_PokemonCenter_1F and talk to the Nurse first."
    plan = _potion_plan(st, f"{town}_Mart")
    if plan:
        return (f"{why}: go_to {town}_Mart and use buy with item "
                f"{plan[0]} and quantity {plan[1]} first.")
    return ""


def _mart_supplies(town: str):
    def now(st):
        plan = _potion_plan(st, st.map_name)
        return ((f"use buy with item {plan[0]} and quantity {plan[1]}, then " if plan else "you have potions: ")
                + f"leave with go_to {town}.")
    return now


def _cerulean_east(st):
    # pret CeruleanCity: 남쪽 Cut 나무 (26,32), 동쪽 9번도로 입구 나무 (Route9 (2,8))
    if getattr(st, "y", 0) < 30 and not _behind_house(st):
        stop = _supplies_stop(st, "CeruleanCity")
        if stop:
            return stop
    if _edge_open(st, "EAST"):
        return "go_to EAST (Route 9). If a small tree blocks the way, go_to it, press A and answer YES to cut it."
    if getattr(st, "y", 0) >= 30:
        return ("you are south of the small tree: go_to small tree (needs CUT) at x=26, y=32, press A and answer "
                "YES to cut it, then go north into the city and go_to EAST (Route 9).")
    if _hurt(st):
        return "your Pokemon are hurt: go_to CeruleanCity_PokemonCenter_1F and talk to the Nurse first."
    return ("the way EAST (Route 9) is blocked by a small tree at the east side of the city: go_to small tree, "
            "press A and answer YES to cut it, then go_to EAST.")


def _vermilion_north(st):
    # 피드백(game3): 체육관 앞 (14,27) 은 Cut 나무 (19,24) 로 막힌 구역. 맵에 다시 들어오면 나무가 다시 생긴다 (pret)
    if _edge_open(st, "NORTH"):
        return _supplies_stop(st, "VermilionCity") or "go_to NORTH (Route 6)."
    return ("the small tree at x=19, y=24 closes this area again: go_to small tree, press A and answer YES to cut "
            "it, then go_to NORTH (Route 6).")


def _lavender_west(st):
    """피드백(game1/3): 바위터널에서 여럿 기절, 상처약 0~1개. 보라타운에서 회복하지 않고 지나가면 다음 전멸 때 10번도로
    센터로 돌아가 터널을 처음부터 다시 지나야 한다 -> 여기 센터를 먼저 들러 깨어나는 곳을 옮기고 상처약을 산다"""
    heal = getattr(st, "heal_map", "")
    if heal and not heal.startswith("Lavender"):
        return ("go_to LavenderTown_PokemonCenter_1F and talk to the Nurse first: if you lose later you wake up here "
                "instead of on the other side of Rock Tunnel.")
    return _supplies_stop(st, "LavenderTown", "more trainers are ahead") or "go_to WEST (Route 8)."


def _lavender_center(st):
    if not (getattr(st, "heal_map", "") or "Lavender").startswith("Lavender"):   # 못 읽었으면 평소처럼
        return "go_to Nurse and press A through her text to heal (this also moves your wake-up point here)."
    return _center("LavenderTown")(st)


def _celadon_sw_closed(st) -> bool:
    """체육관 앞 남서쪽 구역 안에 있고 센터로 가는 길이 닫힘 (나무 (40,35) 가 다시 생김). 피드백(game3/4): 여기서
    '센터부터' 안내 -> 'go_to CeladonCity_PokemonCenter_1F' no route 30번"""
    return st.y >= 30 and st.x <= 41 and not _exit_walkable(st, "x=48, y=11", "CeladonCity_PokemonCenter_1F")


def _celadon(st):
    # pret CeladonCity map.json + map.bin: 체육관 문 (11,30) 이 있는 남서쪽 구역은 Cut 나무 (40,35) 로만 이어짐
    # (센터 (48,11) 에서 걸어서 닿는 칸을 구해 보면 나무 없이 체육관 앞 (11,31) 에 못 감). 나무는 (40,34) 에서 아래를 보고 자른다
    if _celadon_sw_closed(st):
        if _hurt(st):
            return ("you are in the closed south-west corner: go_to small tree (needs CUT) at x=40, y=35, press A and "
                    "answer YES to cut it, then go_to CeladonCity_PokemonCenter_1F to heal.")
        if _exit_walkable(st, "x=11, y=30", "CeladonCity_Gym"):
            return "go_to CeladonCity_Gym (the door at x=11, y=30) and battle Erika."
    if _hurt(st):
        return "your Pokemon are hurt: go_to CeladonCity_PokemonCenter_1F and talk to the Nurse first."
    plan = _potion_plan(st, CELADON_STORE) if not _celadon_sw_closed(st) else None
    if plan:
        # 피드백(3회차 game1): 민화에게 진 뒤 상처약 2개, $7556 인데 그대로 다시 도전
        return (f"buy {plan[1]} {plan[0]} for the battle with Erika first: go_to CeladonCity_DepartmentStore_1F at "
                "x=11, y=14 (the big store).")
    if _exit_walkable(st, "x=11, y=30", "CeladonCity_Gym"):
        return "go_to CeladonCity_Gym (the door at x=11, y=30) and battle Erika."
    return ("the gym (door at x=11, y=30, south-west) is behind a small tree: go_to small tree (needs CUT) at "
            "x=40, y=35, press A and answer YES to cut it, then go_to CeladonCity_Gym.")


def _celadon_gym(st):
    # pret CeladonCity_Gym: 에리카 (6,4) 구역은 Cut 나무 (6,8)(3,5)(9,6) 로 막힘 (피드백 game3: 'go_to Erika' no route).
    # 입구에서 바로 닿는 것은 (6,8): (6,9) 에서 위를 보고 자른다
    if _hurt(st):
        return "your Pokemon are hurt: leave (go_to CeladonCity) and heal at the Pokemon Center first."
    if any(n.startswith("Erika at") and ("walk:" in n or "to talk:" in n) for n in getattr(st, "nearby", []) or []):
        return "go_to Erika and battle (use fight with the BEST MOVE). Beat the trainers in the way."
    return ("Erika is behind small trees: go_to small tree (needs CUT) at x=6, y=8, press A and answer YES to cut "
            "it, then go_to Erika.")


def _route11_back(st):
    # pret Route11: 관문 Route11_EastEntrance_1F 문 (58,10)(65,10). 관문 동쪽에서는 서쪽 가장자리로 바로 못 간다
    # (피드백 game4: (66,10) 에서 'go_to VermilionCity' no route 반복)
    if _edge_open(st, "WEST"):
        return "this is the wrong way: go_to WEST (Vermilion City), then NORTH to Route 6."
    return ("this is the wrong way: go_to Route11_EastEntrance_1F (the gate building), walk through it and leave "
            "by its west door, then go_to WEST (Vermilion City).")


def _route9(st):
    # pret Route9 object_events: Cut 나무 (2,8) 가 블루시티 쪽 입구를 막는다 (피드백 game2/3: (1,8)(1,9) 에서 맴돎)
    if _edge_open(st, "EAST"):
        return "go_to EAST (Route 10). Trainers here will battle you."
    return ("the small tree at x=2, y=8 blocks the way: go_to small tree, press A and answer YES to cut it, then "
            "go_to EAST (Route 10).")


def _route10(st):
    if getattr(st, "y", 0) >= 45:   # 바위터널을 나온 남쪽 (출구 (8,57))
        return "you are through Rock Tunnel: go_to SOUTH (Lavender Town)."
    # 피드백(사용자): game3 이 센터 <-> 발전소를 왔다갔다만. 70% 기준 (_hurt) 이면 강을 타고 내려가는 길의 야생/트레이너
    # 한 번에 누군가 70% 아래가 되어 다시 센터로 감 -> 가장 센 포켓몬이 많이 다쳤을 때만 되돌아간다
    if _badly_hurt(st):
        return "heal first: go_to Route10_PokemonCenter_1F (x=13, y=20) and talk to the Nurse."
    if not (getattr(st, "heal_map", "") or "Route10").startswith("Route10"):
        # 피드백(3회차 game2): 여기서 회복하지 않고 터널에 들어갔다가 전멸 -> 갈색시티에서 깨어나 25분을 다시 걸어왔다
        return ("go_to Route10_PokemonCenter_1F (x=13, y=20) and talk to the Nurse first: if you lose in Rock Tunnel you "
                "wake up here instead of far away.")
    return "go_to RockTunnel_1F at x=8, y=19 (the cave entrance next to the Pokemon Center)."


def _route10_center(st):
    if not (getattr(st, "heal_map", "") or "Route10").startswith("Route10"):
        return "go_to Nurse and press A through her text to heal (this also moves your wake-up point here)."
    return _center("Route10")(st)


# pret map.json 좌표 (warp_events). 갈색시티 -> 지하통로 -> 블루시티 -> 9/10번도로 -> 바위터널 -> 보라타운 ->
# 8번도로 지하통로 -> 7번도로 -> 무지개시티. 피드백(game3/4): 서지를 이긴 뒤 8단계 안내가 지도별로 없었다
STAGE_NOW.setdefault("erika", {}).update({
    "VermilionCity_Gym": "you have the Thunder Badge: leave with go_to VermilionCity.",
    "VermilionCity": _vermilion_north,
    "VermilionCity_Mart": _mart_supplies("VermilionCity"),
    "VermilionCity_PokemonCenter_1F": _center("VermilionCity"),
    "CeruleanCity_Mart": _mart_supplies("CeruleanCity"),
    "CeruleanCity_PokemonCenter_1F": _center("CeruleanCity"),
    "Route6": "go_to UndergroundPath_SouthEntrance (the small building at x=19, y=13). The gate north is closed.",
    "UndergroundPath_SouthEntrance": "go_to UndergroundPath_NorthSouthTunnel (the stairs at x=7, y=4: stand on "
                                     "them and walk LEFT).",
    "UndergroundPath_NorthSouthTunnel": "go_to UndergroundPath_NorthEntrance (the stairs at the far north end, "
                                        "x=4, y=3). It is one long tunnel: keep going up.",
    "UndergroundPath_NorthEntrance": "go_to Route5 (the door at the bottom, y=8).",
    "Route5": "go_to NORTH (Cerulean City).",
    "CeruleanCity": _cerulean_east,
    "CeruleanCity_House2": "go_to CeruleanCity at x=4, y=1 (the hole in the back wall, at the top of the room).",
    "Route9": _route9,
    "Route10": _route10,
    "Route10_PokemonCenter_1F": _route10_center,
    "RockTunnel_1F": _rock_tunnel("1F"),
    "RockTunnel_B1F": _rock_tunnel("B1F"),
    "LavenderTown": _lavender_west,
    "LavenderTown_Mart": _mart_supplies("LavenderTown"),
    "LavenderTown_PokemonCenter_1F": _lavender_center,
    "Route8": "go_to UndergroundPath_EastEntrance (the small building at x=13, y=4). The gate west is closed.",
    "UndergroundPath_EastEntrance": "go_to UndergroundPath_EastWestTunnel (the stairs at x=7, y=4: stand on them "
                                    "and walk LEFT).",
    "UndergroundPath_EastWestTunnel": "go_to UndergroundPath_WestEntrance (the stairs at the far west end, x=3, "
                                      "y=4). It is one long tunnel: keep going left.",
    "UndergroundPath_WestEntrance": "go_to Route7 (the door at the bottom, y=8).",
    "Route7": "go_to WEST (Celadon City).",
    "CeladonCity": lambda st: _celadon(st),
    "CeladonCity_Gym": lambda st: _celadon_gym(st),
    # 피드백(game4): 갈색시티 동쪽 11번도로 관문 2층 (10,9) 계단에서 1층<->2층 왕복. 이 길은 무지개시티로 안 간다
    "Route11": _route11_back,
    "Route11_EastEntrance_1F": "this gate is the wrong way: go_to Route11 at x=1, y=6 (the west door), then WEST.",
    "Route11_EastEntrance_2F": "go_to Route11_EastEntrance_1F (the stairs), then leave by the west door.",
    "DiglettsCave_SouthEntrance": "this cave is the wrong way: go_to Route11, then WEST to Vermilion City.",
})


def _cerulean_back_to_misty(st):
    """갈색시티에서 돌아온 팀 (이슬 배지 전이라 Cut 나무 (26,32) 를 못 자름). pret CeruleanCity map.bin: 남쪽 줄 y=33 ->
    동쪽 x=39~40 -> 뒷마당 -> House2 뒷문 (31,8) 이 걸어서 이어진다"""
    if misty_grind(st) and (_behind_house(st) or getattr(st, "y", 0) >= 33 or not _hurt(st)):
        return (f"train on Route 6 until your strongest Pokemon is Lv{misty_grind(st)} before Misty again: "
                + _cerulean_south(st))
    if _behind_house(st) or getattr(st, "y", 0) >= 33:
        return ("go_to CeruleanCity_House2 at x=31, y=8 (up the east side of the city, to the hole in the back wall of "
                "the house) and walk through the house into the city.")
    return _cerulean_misty(st)


# 이슬을 미루고 배표/HM01 을 먼저 한 게임 (_misty_later): 배에서 블루시티까지 돌아가는 길 안내
for _k in ("SSAnne_CaptainsOffice", "SSAnne_2F_Corridor", "SSAnne_1F_Corridor", "SSAnne_Exterior"):
    STAGE_NOW["misty"][_k] = STAGE_NOW["surge"][_k]
for _k in ("VermilionCity", "VermilionCity_Mart", "VermilionCity_PokemonCenter_1F", "Route6",
           "UndergroundPath_SouthEntrance", "UndergroundPath_NorthSouthTunnel", "UndergroundPath_NorthEntrance", "Route5"):
    STAGE_NOW["misty"][_k] = STAGE_NOW["erika"][_k]
STAGE_NOW["misty"].update({
    "VermilionCity": _vermilion_misty,
    "Route11": _route11_misty,
    "CeruleanCity": _cerulean_back_to_misty,
    "CeruleanCity_Gym": lambda st: (
        f"not yet: train on Route 6 until your strongest Pokemon is Lv{misty_grind(st)}. Leave: go_to CeruleanCity."
        if misty_grind(st) else _gym("CeruleanCity", "Misty")(st)),
    "Route6": lambda st: (
        STAGE_NOW["erika"]["Route6"] if not misty_grind(st) else
        "your team is badly hurt: go_to SOUTH (Vermilion City) and heal at the Pokemon Center." if _badly_hurt(st) else
        f"train here: battle wild Pokemon in the tall grass (x=10..17, y=17) until your strongest Pokemon is "
        f"Lv{misty_grind(st)}: walk LEFT and RIGHT in it."),
    "CeruleanCity_House2": lambda st: (STAGE_NOW["ssanne"]["CeruleanCity_House2"] if misty_grind(st) else
                                       "go_to CeruleanCity at x=3, y=7 (the front door at the bottom)."),
})
# 더 키워야 하면 남쪽 (6번도로), 아니면 북쪽 (이슬) 으로
for _k in ("Route5", "UndergroundPath_NorthEntrance", "UndergroundPath_NorthSouthTunnel", "UndergroundPath_SouthEntrance"):
    STAGE_NOW["misty"][_k] = lambda st, k=_k: STAGE_NOW["ssanne" if misty_grind(st) else "erika"][k]
for _k in ("bill", "ssanne"):
    STAGE_NOW[_k].setdefault("CeruleanCity_Mart", _mart_supplies("CeruleanCity"))
    STAGE_NOW[_k].setdefault("CeruleanCity_PokemonCenter_1F", _center("CeruleanCity"))


def _celadon_to(st, coords: str, dest: str, label: str) -> str:
    """셀라돈 남서쪽(체육관 앞)은 Cut 나무 (40,35) 로만 이어짐. 체육관에서 나오면 맵을 다시 읽어 나무가 다시 생긴다
    (피드백 game3: 에리카를 이긴 뒤 (11,32) 에서 'go_to CeladonCity_GameCorner' no route 반복)"""
    if _celadon_sw_closed(st) and not _exit_walkable(st, coords, dest):
        then = "CeladonCity_PokemonCenter_1F to heal" if _hurt(st) else f"{dest} ({label})"
        return ("this south-west corner is closed by a small tree: go_to small tree (needs CUT) at x=40, y=35, "
                f"press A and answer YES to cut it, then go_to {then}.")
    if _hurt(st):
        return "your Pokemon are hurt: go_to CeladonCity_PokemonCenter_1F and talk to the Nurse first."
    if _exit_walkable(st, coords, dest):
        return f"go_to {dest} ({label})."
    if st.y >= 30 and st.x <= 41:
        return ("this south-west corner is closed by a small tree: go_to small tree (needs CUT) at x=40, y=35, "
                f"press A and answer YES to cut it, then go_to {dest} ({label}).")
    return f"go_to {dest} ({label}, door at {coords})."


def _game_corner(st):
    # pret CeladonCity_GameCorner: 로켓단원 (11,2) 이 포스터 (11,1) 앞을 막음. 이기면 사라지고, 포스터를 A 로 보면
    # 계단 (15,2) -> RocketHideout_B1F 가 열린다
    if _badly_hurt(st):
        # 피드백(game2): 아지트는 '올라가서 회복', 게임코너는 '아지트로' -> 계단을 오르내리기만 반복
        return "your Pokemon are badly hurt: leave (go_to CeladonCity) and heal at the Celadon Pokemon Center first."
    if _exit_walkable(st, "x=15, y=2", "RocketHideout_B1F"):
        return "go_to RocketHideout_B1F (the stairs at the back, x=15, y=2) and beat the Rockets."
    if any(n.endswith("at x=11, y=2") or " at x=11, y=2 (" in n for n in getattr(st, "nearby", []) or []
           if not n.startswith("EXIT")):
        return ("a Team Rocket member stands at x=11, y=2: go_to Team Rocket member, press A and beat "
                "him. Then go_to sign or machine at x=11, y=1 (the poster) and press A.")
    # 사람이 많아 Nearby 목록에서 로켓단원이 빠질 수 있다 (피드백 game3) -> 둘 다 적는다
    return ("if a Team Rocket member stands at x=11, y=2, go_to Team Rocket member, press A and beat him first. "
            "Then go_to sign or machine at x=11, y=1 (the poster at the back wall) and press A: the stairs at "
            "x=15, y=2 open. Then go_to RocketHideout_B1F.")


def _key(st, name: str) -> bool:
    return any(n == name for n, q in (getattr(st, "bag", {}) or {}).get("Key Items", []))


def _scope(st) -> bool:
    """가방 또는 줍기 플래그 (FLAG_HIDE_SILPH_SCOPE). 피드백(game3/4): 보라타운에서 '스코프 없음' -> 서쪽 <-> 8번도로
    '동쪽' 왕복. 가방 읽기만 믿지 않고 플래그도 본다"""
    return _key(st, "SILPH SCOPE") or _s(st, "silph_scope")


# pret RocketHideout_B1F..B4F map.json + map.bin (화살표 바닥 MB_SPIN 포함 BFS 로 확인):
#   B1F (17,2) -> B2F (28,2) ... B2F (21,2) -> B3F (18,2) ... B3F (15,18) -> B4F (11,15)
#   B4F 계단 쪽: 로켓단원 (4,2) 을 이기면 LIFT KEY (3,2). 비주기 (19,4) 구역은 엘리베이터 문 (20,23) 쪽에서만 닿음
#   엘리베이터: B1F (24,25), B2F (28,16). 안의 패널 (0,2) 메뉴 순서 B1F, B2F, B4F, EXIT (커서는 지금 층)
def _badly_hurt(st) -> bool:
    """던전 깊은 곳에서는 70% 기준이면 계속 되돌아감 (피드백 game2: 아지트 B3F 에서 'heal' 만 반복).
    가장 센 포켓몬의 HP 가 40% 아래이거나 공격기 PP 가 바닥일 때만"""
    from .advisor import lead_low_attacks
    full = getattr(st, "party", []) or []
    party = [m for m in full if m.hp > 0]
    if not party or len(party) * 2 <= len(full) and len(full) > 1:
        return True     # 피드백(game3): 6마리 중 5마리 기절인데 남은 한 마리가 멀쩡하다고 계속 감
    top = max(party, key=lambda m: m.level)
    return top.hp < top.max_hp * 0.4 or lead_low_attacks(st)


def _b1f_out(st, why: str, then: str) -> str:
    """B1F 에서 게임 코너로 나가는 길. 엘리베이터 쪽에 있으면 (21,27) 단원을 이겨야 바리케이드가 열린다
    (피드백 game3/4: 다쳐서 엘리베이터로 B1F 에 올라왔는데 게임 코너 출구 no route)"""
    pz = getattr(st, "puzzle", {}) or {}
    if not _exit_walkable(st, "x=12, y=2", "CeladonCity_GameCorner") and pz.get("grunt_21_27") is False:
        return (f"{why} a barrier blocks the way from the elevator to the stairs until you beat the Team Rocket "
                f"member at x=21, y=27: go_to Team Rocket member at x=21, y=27 and press A.")
    return f"{why} go_to CeladonCity_GameCorner at x=12, y=2 (the stairs up), {then}"


def _hideout(floor: str):
    def now(st):
        if _badly_hurt(st) and floor != "B4F":
            if floor == "B1F":
                return _b1f_out(st, "your Pokemon are hurt:", "then heal at the Celadon Pokemon Center first.")
            return "your Pokemon are hurt: go back up toward B1F and heal first."
        key = _key(st, "LIFT KEY")
        # pret: B1F 엘리베이터 통로 (20~21, 19~20) 는 바리케이드 (OnLoad SetBarrier, 엘리베이터 쪽 단원 (21,27) 을 이기기
        # 전까지). B2F 엘리베이터 (28,16) 는 화살표 길 끝의 아이템 볼 (2,5) 이 막고 있어, 볼을 (2,4) 에서 아래를 보고
        # 주우면 닿는다 (아이템 볼까지 넣은 BFS 로 확인). 피드백 game2/3/4: B1F/B2F 에서 엘리베이터 no route
        if floor == "B1F":
            if not key:
                return "go_to RocketHideout_B2F at x=17, y=2 (the stairs at the top)."
            if _exit_walkable(st, "x=24, y=25", "RocketHideout_Elevator"):
                return "you have the LIFT KEY: go_to RocketHideout_Elevator at x=24, y=25 and ride it to B4F."
            return ("you have the LIFT KEY, but a barrier closes the way to this floor's elevator. go_to "
                    "RocketHideout_B2F at x=17, y=2 and take the elevator on B2F (x=28, y=16).")
        if floor == "B2F":
            if not key:
                return "go_to RocketHideout_B3F at x=21, y=2. The arrow tiles slide you: go_to plans the slides."
            if _exit_walkable(st, "x=28, y=16", "RocketHideout_Elevator"):
                return "you have the LIFT KEY: go_to RocketHideout_Elevator at x=28, y=16 and ride it to B4F."
            return ("you have the LIFT KEY. An item (Poke Ball at x=2, y=5) blocks the arrow path to the elevator: "
                    "go_to Poke Ball at x=2, y=5 and press A to pick it up (stand above it at x=2, y=4, face DOWN). "
                    "Then go_to RocketHideout_Elevator at x=28, y=16.")
        if floor == "B3F":
            return ("you have the LIFT KEY: go back up with go_to RocketHideout_B2F at x=18, y=2 and take the "
                    "elevator on B2F." if key else "go_to RocketHideout_B4F at x=15, y=18 (the stairs down).")
        # B4F
        if _exit_walkable(st, "x=11, y=15", "RocketHideout_B3F") and not _exit_walkable(st, "x=20, y=23",
                                                                                        "RocketHideout_Elevator"):
            if key:
                return ("you have the LIFT KEY. Giovanni's room is reached only by the elevator: go_to "
                        "RocketHideout_B3F at x=11, y=15, go up to B2F and take the elevator there (x=28, y=16) "
                        "to B4F.")
            # pret RocketHideout_B4F_EventScript_DefeatedGrunt1: 이겨도 단원은 그 자리에 남고, LIFT KEY 볼 (3,2) 이 생긴다
            # (피드백 game3/4: 이긴 단원에게 'go_to Team Rocket member' 만 반복)
            if any(n.startswith("Poke Ball") and " at x=3, y=2 " in n for n in getattr(st, "nearby", []) or []):
                return ("you beat this Rocket and the LIFT KEY lies next to him: go_to Poke Ball at x=3, y=2 "
                        "(stand below it at x=3, y=3, face UP) and press A to pick it up.")
            return ("beat the Team Rocket member at x=4, y=2 (go_to Team Rocket member at x=4, y=2 and press A). "
                    "He stays there after the battle, but a Poke Ball (the LIFT KEY) appears at x=3, y=2: pick it "
                    "up with go_to Poke Ball at x=3, y=2 and press A.")
        if _badly_hurt(st):
            return ("your Pokemon are badly hurt: go_to RocketHideout_Elevator at x=20, y=23 (it takes you up to "
                    "B1F for you), then heal at the Celadon Pokemon Center.")
        pz = getattr(st, "puzzle", {}) or {}
        for spot in ("16_14", "19_14"):
            if pz.get(f"door_grunt_{spot}") is False:
                x, y = spot.split("_")
                return (f"a barrier blocks the way to Giovanni until both Rockets at the door are beaten: beat the "
                        f"Team Rocket member at x={x}, y={y} (go_to Team Rocket member at x={x}, y={y} and press A).")
        return ("go_to Giovanni (x=19, y=4) and beat him (fight with the BEST MOVE). Beat the Rockets in the way. "
                "Then pick up the SILPH SCOPE: go_to Poke Ball at x=20, y=5.")
    return now


def _hideout_elevator(st):
    if not _key(st, "LIFT KEY"):
        return "the elevator needs the LIFT KEY (from a Rocket on B4F, by the stairs): leave and take the stairs."
    to = (getattr(st, "puzzle", {}) or {}).get("elevator_to", "")
    if _badly_hurt(st):
        return ("your Pokemon are badly hurt: go_to sign or machine at x=0, y=2 (the floor panel): the ride up to "
                "B1F and walking out are done for you. Then heal at the Celadon Pokemon Center.")
    if to == "RocketHideout_B4F":
        return ("the elevator is set to B4F: go_to sign or machine at x=0, y=2 (this walks you out of the door "
                "to B4F for you).")
    return ("go_to sign or machine at x=0, y=2 (the floor panel): the ride to B4F and walking out of the door "
            "are done for you. Do not press buttons in the elevator.")


CELADON_STORE = "CeladonCity_DepartmentStore_2F"


def _celadon_hideout(st):
    """피드백(game3): 민화를 이긴 뒤 상처약 0개 ($19172). 아지트는 네 층이고 센터가 없다 -> 백화점 2층에서 먼저 산다"""
    plan = _potion_plan(st, CELADON_STORE)
    if plan and not _hurt(st) and not _celadon_sw_closed(st):
        return (f"the Rocket Hideout has no Pokemon Center inside, buy {plan[1]} {plan[0]} first: go_to "
                "CeladonCity_DepartmentStore_1F at x=11, y=14 (the big store).")
    return _celadon_to(st, "x=34, y=21", "CeladonCity_GameCorner", "the Game Corner")


def _celadon_store(st):
    plan = _potion_plan(st, CELADON_STORE)
    if plan:
        return f"use buy with item {plan[0]} and quantity {plan[1]} (the clerk at x=1, y=8 sells items)."
    return "go_to CeladonCity_DepartmentStore_1F at x=3, y=2 (the stairs down), then leave the store."


STAGE_NOW["erika"].update({
    "CeladonCity_DepartmentStore_1F": lambda st: (
        "go_to CeladonCity_DepartmentStore_2F at x=4, y=2 (the stairs up)." if _potion_plan(st, CELADON_STORE) else
        "go_to CeladonCity (the door at the bottom)."),
    "CeladonCity_DepartmentStore_2F": _celadon_store,
})
STAGE_NOW["hideout"] = {
    "CeladonCity_Gym": "you have the Rainbow Badge: leave with go_to CeladonCity.",
    "CeladonCity": _celadon_hideout,
    "CeladonCity_PokemonCenter_1F": _center("CeladonCity"),
    "CeladonCity_DepartmentStore_1F": lambda st: (
        "go_to CeladonCity_DepartmentStore_2F at x=4, y=2 (the stairs up)." if _potion_plan(st, CELADON_STORE) else
        "go_to CeladonCity (the door at the bottom)."),
    "CeladonCity_DepartmentStore_2F": _celadon_store,
    "CeladonCity_GameCorner": _game_corner,
    "RocketHideout_B1F": _hideout("B1F"),
    "RocketHideout_B2F": _hideout("B2F"),
    "RocketHideout_B3F": _hideout("B3F"),
    "RocketHideout_B4F": _hideout("B4F"),
    "RocketHideout_Elevator": _hideout_elevator,
}
# 비주기를 이기면 바로 다음 단계(tower). 실프스코프를 아직 안 주웠으면 줍는다
STAGE_NOW.setdefault("tower", {})["RocketHideout_B4F"] = lambda st: (
    "you beat Giovanni: pick up the SILPH SCOPE first (go_to Poke Ball at x=20, y=5 and press A)."
    if not _scope(st) else "you have the SILPH SCOPE: leave the hideout. go_to RocketHideout_Elevator "
    "at x=20, y=23 (the ride up to B1F is done for you), then go to Lavender Town.")
# 피드백(game2): 비주기 뒤 B4F 에서 'go_to RocketHideout_Elevator' 가 '목표에서 멀어짐' 으로 막힘 -> 나가는 길 안내
STAGE_NOW["tower"]["RocketHideout_Elevator"] = (
    "go_to sign or machine at x=0, y=2 (the floor panel): the ride up to B1F and walking out are done for you.")
STAGE_NOW["tower"]["RocketHideout_B1F"] = lambda st: _b1f_out(st, "you have the SILPH SCOPE:",
                                                               "then leave the Game Corner and go to Lavender Town.")
STAGE_NOW["tower"]["RocketHideout_B2F"] = "go up: go_to RocketHideout_B1F at x=28, y=2."
STAGE_NOW["tower"]["RocketHideout_B3F"] = "go up: go_to RocketHideout_B2F at x=18, y=2."
STAGE_NOW["tower"]["CeladonCity_GameCorner"] = "go_to CeladonCity, then head EAST to Route 7 and Lavender Town."


def _celadon_east(st):
    if _celadon_sw_closed(st):
        return ("this south-west corner is closed by a small tree: go_to small tree (needs CUT) at x=40, y=35, "
                "press A and answer YES to cut it, then go_to EAST (Route 7).")
    if _hurt(st):
        return "your Pokemon are hurt: go_to CeladonCity_PokemonCenter_1F and talk to the Nurse first."
    if not _s(st, "tea"):
        # pret CeladonCity_Condominiums_1F_EventScript_TeaWoman: 노랑시티 관문 경비원에게 줄 TEA. 13단계에 필요하니
        # 셀라돈을 지날 때 미리 받는다 (나중엔 연분홍에서 한참 돌아와야 함)
        return ("first get the TEA (the Saffron City gate guards need it later): go_to CeladonCity_Condominiums_1F "
                "at x=30, y=11 (the big mansion), then go_to person at x=2, y=9 (the old woman) and press A.")
    return "go_to EAST (Route 7), on the way to Lavender Town."


def _tower(floor: int):
    """pret PokemonTower_1F..7F map.json: 층마다 계단 두 개 (올라가는 쪽 좌표). 스크립트 바리케이드 없음"""
    up = {1: "PokemonTower_2F at x=18, y=9", 2: "PokemonTower_3F at x=4, y=10", 3: "PokemonTower_4F at x=18, y=10",
          4: "PokemonTower_5F at x=4, y=10", 5: "PokemonTower_6F at x=18, y=10", 6: "PokemonTower_7F at x=11, y=16"}
    down = {2: "PokemonTower_1F", 3: "PokemonTower_2F", 4: "PokemonTower_3F", 5: "PokemonTower_4F",
            6: "PokemonTower_5F", 7: "PokemonTower_6F"}

    def now(st):
        if not _scope(st):
            return ("you need the SILPH SCOPE (from Giovanni under the Celadon Game Corner) to see the ghosts: "
                    "go back to Celadon City first.")
        if _badly_hurt(st):
            if floor == 5:
                # pret PokemonTower_5F coord_events (10~12, 8~10): 정화된 자리, 밟으면 모두 회복
                return ("your Pokemon are hurt: step into the purified zone in the middle (walk onto x=11, y=10); "
                        "it heals your whole team. Then go on.")
            if floor == 6:
                return ("your Pokemon are badly hurt: go_to PokemonTower_5F (the stairs down): the purified zone in the "
                        "middle of 5F heals your whole team.")
            if floor <= 4:
                return f"your Pokemon are hurt: go back down (go_to {down.get(floor, 'LavenderTown')}) and heal " \
                       f"at the Lavender Pokemon Center."
        if floor == 6:
            return ("go_to PokemonTower_7F at x=11, y=16 (the stairs at the bottom). A ghost MAROWAK blocks them: "
                    "fight it with the BEST MOVE (it cannot be caught and you cannot run). Beat the Channelers in "
                    "the way.")
        if floor == 7:
            return ("beat the Team Rocket members (go_to Team Rocket member and press A), then go_to person at "
                    "x=11, y=4 (Mr. Fuji, at the top) and press A to talk to him.")
        extra = " Your rival may stop you here: fight him." if floor == 2 else ""
        return f"go_to {up[floor]} (the stairs up). Beat the Channelers in the way.{extra}"
    return now


def _lavender_tower(st):
    if not _scope(st):
        # 피드백(game3/4): 타워에 들어갔다 바로 나와 상점으로 감. 스코프가 없으면 어디로 갈지 적는다
        return ("you do NOT have the SILPH SCOPE, so the tower ghosts cannot be beaten. Go back for it: go_to WEST "
                "(Route 8), through the Underground Path to Celadon City, then the Game Corner stairs down to the "
                "hideout B4F (it lies where Giovanni stood, x=20, y=5). Do not enter the tower now.")
    if _hurt(st):
        return "heal first: go_to LavenderTown_PokemonCenter_1F (x=6, y=5) and talk to the Nurse."
    # 피드백(3회차 game2): 상처약 없이 $15620 을 든 채 타워 6층, 리자몽 HP 20/127
    return (_supplies_stop(st, "LavenderTown", "the tower has many trainers")
            or "go_to PokemonTower_1F (the tall tower at x=18, y=6) and climb it to the top.")


# 피드백(game1/2): 비주기 뒤 셀라돈에서 Route7 갔다 돌아옴 / 백화점 엘리베이터 왕복 -> 10단계 길 안내가 없었다.
# 셀라돈 -> 7번도로 -> 지하통로 (서->동) -> 8번도로 -> 보라타운 (pret map.json warp 좌표)
STAGE_NOW["tower"].update({
    "CeladonCity": _celadon_east,
    # 피드백(game2/3): 센터 안 안내가 '나가라' 고정이라 다친 채 나감 -> 셀라돈은 '다쳤으면 센터' -> 왕복
    "CeladonCity_PokemonCenter_1F": _center("CeladonCity"),
    # 피드백(game1): 7번도로 동쪽 관문 (노랑시티 쪽). 경비원이 막아 못 지나간다 -> 서쪽 문으로 나가 지하통로로
    "Route7_EastEntrance": "this gate to Saffron City is closed (the guard stops you): go_to Route7 at x=1, y=5 "
                           "(the west door), then go_to UndergroundPath_WestEntrance.",
    "Route8_WestEntrance": "this gate to Saffron City is closed: go_to Route8 at x=11, y=5 (the east door), then "
                           "EAST to Lavender Town.",
    "Route7": "go_to UndergroundPath_WestEntrance (the small building at x=7, y=14). The gate east is closed.",
    "CeladonCity_Condominiums_1F": lambda st: (
        "go_to person at x=2, y=9 (the old woman) and press A: she gives you TEA." if not _s(st, "tea")
        else "you have the TEA: leave with go_to CeladonCity at x=12, y=18 (the front door)."),
    "UndergroundPath_WestEntrance": "go_to UndergroundPath_EastWestTunnel at x=7, y=4 (the stairs).",
    "UndergroundPath_EastWestTunnel": "go_to UndergroundPath_EastEntrance (the stairs at the far east end, x=76, "
                                      "y=3). It is one long tunnel: keep going right.",
    "UndergroundPath_EastEntrance": "go_to Route8 (the door at the bottom, y=8).",
    "Route8": "go_to EAST (Lavender Town). The gate west is closed.",
    "LavenderTown": _lavender_tower,
    **{f"PokemonTower_{i}F": _tower(i) for i in range(1, 8)},
})
STAGE_NOW["tower"]["LavenderTown_Mart"] = STAGE_NOW["erika"]["LavenderTown_Mart"]
STAGE_NOW["tower"]["CeladonCity_DepartmentStore_1F"] = "go_to CeladonCity (the door at the bottom), then EAST."
for _n in range(2, 6):
    STAGE_NOW["tower"][f"CeladonCity_DepartmentStore_{_n}F"] = (
        f"go_to CeladonCity_DepartmentStore_{_n - 1}F (the stairs down; do not take the elevator), then leave the "
        f"store and go EAST.")
STAGE_NOW["tower"]["CeladonCity_DepartmentStore_Roof"] = "go_to CeladonCity_DepartmentStore_5F (the stairs down)."
STAGE_NOW["tower"]["CeladonCity_DepartmentStore_Elevator"] = (
    "walk DOWN out of the elevator door (walk DOWN 2), take the stairs down and leave the store.")


# 피드백(game3): 파티 6마리 중 SURF 를 쓸 포켓몬이 없는데 'go_to PowerPlant (surf down the river)' -> no route 46번.
# 실프 7층 LAPRAS (파티가 꽉 차면 PC 로 감) 를 포켓몬센터 PC 에서 꺼낸다 (agent._pc_hook 이 센터 안에서 자동으로)
SURF_STAGES = ("zapdos", "blaine", "articuno")
CENTER_TOWNS = ("PalletTown", "ViridianCity", "PewterCity", "CeruleanCity", "VermilionCity", "LavenderTown",
                "CeladonCity", "FuchsiaCity", "SaffronCity", "CinnabarIsland", "Route4", "Route10")


def _no_surfer(st) -> bool:
    from .agent import Agent
    if not getattr(st, "party", None):
        return False
    return not any(m.species_id in Agent.SURF_SPECIES or any(mv.id == Agent.SURF_ID for mv in m.moves)
                   for m in st.party)


AFTER_SURF = ("CinnabarIsland", "PokemonMansion", "Route21", "Route20", "Route19", "SeafoamIslands", "PowerPlant")


PC_GAVE_UP = False      # agent._pc_hook 이 3번 실패하면 True: 센터로 다시 보내지 않는다 (무한 반복 방지)
PC_WHY = ""             # 마지막 PC 실패 이유. 피드백(game3): 포기한 뒤 서핑 없이 발전소로만 가서 멈춤, 이유는 안 보임


def _surfer_line(st) -> str | None:
    if st.map_name.startswith(AFTER_SURF) or not _no_surfer(st):
        return None
    if PC_GAVE_UP:
        if not _s(st, "lapras"):
            return None
        return (f"none of your Pokemon can SURF and the PC could not take LAPRAS out ({PC_WHY or 'unknown'}). "
                "Train your Pokemon on the grass nearby for now; the PC is tried again later in a Pokemon Center.")
    if not _s(st, "lapras"):
        return ("none of your Pokemon can SURF. Get LAPRAS first: go back to Silph Co. in Saffron City, take the "
                "warp tiles to 7F and talk to the worker at x=0, y=7 (the far left).")
    if st.map_name.endswith("_PokemonCenter_1F"):
        return ("none of your Pokemon in the party can SURF, but LAPRAS is in the PC box. Stay in this Pokemon "
                "Center (talk to the Nurse): after your next action the PC takes LAPRAS out of the box by itself.")
    town = next((t for t in CENTER_TOWNS if st.map_name == t), None)
    if town:
        return (f"none of your Pokemon in the party can SURF, but LAPRAS is in the PC box: go_to "
                f"{town}_PokemonCenter_1F; at its PC LAPRAS is taken out of the box by itself.")
    return ("none of your Pokemon in the party can SURF, but LAPRAS is in the PC box: walk to the nearest "
            "Pokemon Center (go_to the nearest town); at its PC LAPRAS is taken out of the box by itself.")


# 피드백(game1): 파티가 꽉 차 썬더 Lv50 이 PC 로 갔는데, 센터는 다쳤을 때만 들르니 풀피로 홍련섬까지 그냥 감.
# agent._legend_watch 가 박스에서 보면 이름을 넣고, 꺼내거나 두 번 실패하면 비운다
PC_WAITING = ""
PC_TOWNS = tuple(t for t in CENTER_TOWNS if t != "PalletTown" and not t.startswith("Route"))


def _boxed_legend_line(state) -> str:
    town = state.map_name
    if not PC_WAITING or town not in PC_TOWNS or not any(
            f"{town}_PokemonCenter_1F" in n and "no walkable" not in n for n in getattr(state, "nearby", []) or []):
        return ""
    why = "is on your wanted team" if PC_WAITING in entry_plan.names() else "is much stronger than your weakest Pokemon"
    return (f"{PC_WAITING} is waiting in the PC box and {why}: go_to "
            f"{town}_PokemonCenter_1F. The PC is used by itself in there.")


def now_line(stage_key: str, state: GameState) -> str:
    if not getattr(state, "in_battle", False) and (trip := sevii.line(state)):
        return f"RIGHT NOW ({state.map_name}): {trip}"      # 섬에서는 어느 단계든 심부름을 끝내야 관동으로 돌아간다
    if not getattr(state, "in_battle", False) and (boxed := _boxed_legend_line(state)):
        return f"RIGHT NOW ({state.map_name}): {boxed}"
    if not getattr(state, "in_battle", False) and (side := entry_plan.line(stage_key, state)):
        return f"RIGHT NOW ({state.map_name}): {side}"
    if stage_key in SURF_STAGES and not getattr(state, "in_battle", False):
        surf = _surfer_line(state)
        if surf:
            return f"RIGHT NOW ({state.map_name}): {surf}"
    now = STAGE_NOW.get(stage_key, {}).get(state.map_name)
    if callable(now):
        now = now(state)
    if now and stage_key == "zapdos" and entry_plan.WANT:
        now = now.replace("the legendary ZAPDOS", "PIKACHU").replace("ZAPDOS", "PIKACHU")
    if now is None and state.map_name.endswith("_PokemonCenter_1F"):
        # 피드백(game3): 배표 단계에서 블루시티 센터 안 안내가 없어 들어갔다 나왔다 반복 -> 어느 단계든 센터 안 할 일
        now = _center(state.map_name[:-len("_PokemonCenter_1F")])(state)
    if now is None and state.map_name.endswith("_Gym"):
        # 피드백(game4 STUCK): 배표를 먼저 하느라 이슬 다음이 마티스 단계 -> 블루 체육관 안 안내가 없어 'learn CUT' 만 반복
        now = f"nothing more to do in this gym: leave with go_to {state.map_name[:-len('_Gym')]}."
    if now is None and state.map_name.endswith("_Mart"):
        now = f"when you are done shopping, leave with go_to {state.map_name[:-len('_Mart')]}."
    if now is None and state.map_name.startswith("PalletTown_") and stage_key == "brock":
        now = "leave this building: go_to PalletTown."
    return f"RIGHT NOW ({state.map_name}): {now}" if now else ""


BATTLE_NOW = ("RIGHT NOW: you are in a BATTLE. go_to and walk do not work here. When the menu shows FIGHT/BAG/"
              "POKEMON/RUN, use the fight tool with the BEST MOVE from the Advice (it moves the cursor for you), or "
              "the run tool in a wild battle if your Pokemon is weak. When battle text is showing, press A. "
              "After the battle, continue the plan below.")


def parcel_goal(state: GameState, has: bool) -> str:
    table, text = (PARCEL_DELIVER_NOW, PARCEL_DELIVER) if has else (PARCEL_GET_NOW, PARCEL_GET)
    if state.in_battle:
        return f"{BATTLE_NOW}\nWhole plan: {text}"
    now = table.get(state.map_name)
    if now is None and state.map_name.startswith("PalletTown_"):  # 집 안 등
        now = "leave this building: go_to PalletTown."
    return f"RIGHT NOW ({state.map_name}): {now}\nWhole plan: {text}" if now else text


# 추천 엔트리 판에서는 썬더 대신 같은 곳의 피카츄 (entry_plan.plant_trip). 길이 같아서 같은 단계 이름을 쓴다
_PLANT_STAGE = Stage("zapdos", "Catch PIKACHU (Power Plant, Route 10)", lambda st: not entry_plan.plant_trip(st),
                     "A side trip for PIKACHU (it becomes RAICHU). From Saffron go NORTH through the gate to Route 5 and "
                     "Cerulean City, then EAST on Route 9 to Route 10. Surf down the river south of the Pokemon Center to "
                     "the Power Plant. PIKACHU appear on the floor near the entrance. Then take the THUNDERSTONE.", 26)


def current(state: GameState) -> tuple[int, Stage | None]:
    """아직 안 끝난 첫 단계. 다 끝났으면 (len, None)"""
    for i, stage in enumerate(STAGES):
        if stage.key == "misty" and _misty_later(state):
            continue
        if not stage.done(state):
            if stage.key == "koga" and _surf_before_koga(state):
                return i, next(s for s in STAGES if s.key == "safari")
            if stage.key == "zapdos" and entry_plan.WANT:
                return i, _PLANT_STAGE
            return i, stage
    return len(STAGES), None


def _surf_before_koga(st) -> bool:
    """피드백(game3): 독수에게 두 번 전멸. BLASTOISE Lv43 의 물 기술이 WATER GUN (위력 40) 뿐이었다. 같은 연분홍시티 사파리존의
    HM03 SURF (95) 는 배지 없이 받고 가르칠 수 있다 (pret SafariZone_SecretHouse; 핑크배지는 물 위를 갈 때만) -> 먼저 다녀온다"""
    here = str(getattr(st, "map_name", ""))
    if here.startswith("SafariZone_") or here in ("FuchsiaCity_SafariZone_Entrance", "FuchsiaCity_WardensHouse"):
        return True                                        # 안에 들어왔으면 나올 때까지 사파리 안내
    if not here.startswith("FuchsiaCity") or not getattr(st, "party", None):
        return False
    if _s(st, "hm03"):
        return _key(st, "GOLD TEETH") and not _s(st, "hm04")
    if entry_plan.WANT and getattr(st, "money", 0) >= SAFARI_PRICE:
        # 피드백(3회차 game3): 물의파동 (60) 뿐인 거북왕 Lv39 가 독수에게 연달아 밀림. 사파리는 어차피 바로 다음 단계라 순서만
        # 바꾸면 되고, 파도타기 (95) 와 괴력 (80, 풀 타입인 이상해꽃에게도) 을 들고 독수에게 간다
        return True
    from .advisor import types_of
    from .agent import Agent
    top = max(st.party, key=lambda m: m.level)
    return (getattr(st, "money", 0) >= 500 and top.species_id in Agent.SURF_SPECIES and "WATER" in types_of(top)
            and not any(mv.type == "WATER" and mv.power >= 60 for mv in top.moves))


def _misty_later(st) -> bool:
    """피드백(game2/4): 이슬에게 진 뒤 25번도로 야생 (Lv8~14) 으로는 몇 시간을 해도 레벨이 그대로. 배표와 HM01 은
    이슬 배지 없이 갈 수 있고 어차피 해야 하며, 가는 길 트레이너가 경험치를 더 준다 -> 먼저 하고 돌아와 이슬에게 도전"""
    return bool(GYM_LOSSES.get("CeruleanCity_Gym")) and "Cascade" not in (getattr(st, "badges", None) or []) \
        and not _s(st, "hm01")


def goal_text(state: GameState) -> str:
    if getattr(state, "in_intro", False):
        return ""
    i, stage = current(state)
    if stage is None:
        return "The game is finished (you are the Champion)."
    goal = stage.goal
    if stage.key == "parcel":  # 소포를 받았는지는 가방(중요한 물건)으로 안다. 받은 뒤엔 '받으러 가라'를 빼야 맴돌지 않음
        has = any(n == "OAK'S PARCEL" for n, _ in getattr(state, "bag", {}).get("Key Items", []))
        goal = parcel_goal(state, has)
    elif state.in_battle:  # 피드백: 배틀 중에도 'go_to ...' 안내가 보여서 배틀에서 go_to 만 반복
        goal = f"{BATTLE_NOW}\nWhole plan: {goal}"
    elif (now := now_line(stage.key, state)):
        goal = f"{now}\nWhole plan: {goal}"
    lines = [f"Step {i + 1}/{len(STAGES)}: {stage.title}", goal]
    if stage.level and state.party:
        best = max(m.level for m in state.party)
        target = stage.level + 1
        if best < target - 3:
            lines.append(f"Your strongest Pokemon is Lv{best}, but this needs about Lv{target}. Train first: battle "
                         "wild Pokemon in tall grass near a Pokemon Center and heal there when HP is low.")
        else:
            lines.append(f"Level check: your strongest is Lv{best}, the strongest enemy here is about Lv{stage.level}.")
    return "\n".join(lines)


# ---- 11단계 (독수) : pret map.json + map.bin + 오브젝트까지 넣은 BFS 로 확인한 길 ----------------------------------
# 보라타운 남쪽 -> Route12: 북쪽 관문 건물 (14,15) 로 들어가 아래 문 (14,21) 로 나옴 -> 잠만보 (14,70) 가 유일한 길을
# 막음 (위 (14,69) 에서 아래를 보고 A, 포켓몬 피리 YES). CUT 나무 (11,100)(12,111) 는 없어도 아래 끝 (14,119) 에 닿음.
# Route13 (위 x=62) -> 서쪽 끝 -> Route14 -> 서쪽 끝 (y 47~59) -> Route15 -> 서쪽 관문 건물 (16,11) 을 지나 (9,11) ->
# 서쪽 끝 -> 연분홍시티. 체육관의 '보이지 않는 벽' 은 충돌 데이터라 go_to 가 피해 간다 (문 (7,20) 에서 독수 앞까지 닿음)
def _flute_first(st):
    return not _s(st, "poke_flute")


def _lavender_koga(st):
    if _flute_first(st):
        return ("get the POKE FLUTE from Mr. Fuji first: go_to LavenderTown_VolunteerPokemonHouse (the house at x=10, "
                "y=11), then go_to Mr. Fuji and press A.")
    if _hurt(st):
        return "heal first: go_to LavenderTown_PokemonCenter_1F (x=6, y=5) and talk to the Nurse."
    # 피드백(3회차 game2): $17988 인데 회복약 없이 12~15번도로로 떠남
    return (_supplies_stop(st, "LavenderTown", "the road to Fuchsia City is long and has many trainers")
            or "go_to SOUTH (Route 12), on the way to Fuchsia City.")


def _route12(st):
    if _flute_first(st):
        return "you need the POKE FLUTE from Mr. Fuji in Lavender Town first: go_to NORTH (Lavender Town)."
    if st.y <= 15:
        return ("go_to Route12_NorthEntrance_1F at x=14, y=15 (the gate building on the road) and walk through it: "
                "you come out below it.")
    if not _s(st, "snorlax12") and st.y < 70:
        return ("a sleeping Snorlax blocks the road at x=14, y=70: go_to Snorlax, press A and answer YES (press A) "
                "to play the POKE FLUTE. Then battle it (catching it is great: it is strong).")
    return "go_to SOUTH (Route 13)."


# pret data/maps/Route15/map.json 에서 제자리에 서 있는 트레이너 (Lv25~29), 값은 opponents.h 번호
ROUTE15_TRAINERS = {(31, 12): 305, (37, 14): 306, (50, 12): 274, (59, 12): 198, (63, 13): 197}
ROUTE15_SKIP: set = set()
SAFARI_PRICE = 500
POTION_MONEY = 3500       # 상처약 5개


def _money_needed(st) -> int:
    """15번도로에서 벌 때까지의 돈. 피드백(3회차 game3): 파도타기로 또도가스까지 갔지만 상처약 0개, $0 으로 10번째 패배"""
    from .advisor import HEAL_HP, bag_count
    if not entry_plan.WANT:
        return 0
    if not _s(st, "hm03"):
        return SAFARI_PRICE
    broke = GYM_LOSSES.get("FuchsiaCity_Gym", 0) >= 3 and not bag_count(st, tuple(HEAL_HP))
    return POTION_MONEY if broke and "Soul" not in (getattr(st, "badges", None) or []) else 0


def route15_left(st) -> list:
    """피드백(3회차 game3): 독수에게 세 번 지고 상처약까지 사서 $1424 (질 때마다 -1872). 사파리존 입장료도 없으면 파도타기를 못
    받는다 -> 15번도로 트레이너에게서 번다. 싸울 트레이너 (돈이 있거나 플래그를 못 읽으면 없음)"""
    beaten = (getattr(st, "puzzle", None) or {}).get("r15_beaten")
    team = "Soul" not in (getattr(st, "badges", None) or []) and entry_plan.low(st, "koga")
    if beaten is None or getattr(st, "money", 0) >= _money_needed(st) and not team:
        return []
    return [xy for xy in ROUTE15_TRAINERS if xy not in beaten and xy not in ROUTE15_SKIP]


def _fuchsia_koga(st):
    if route15_left(st) and not _hurt(st) and getattr(st, "money", 0) >= _money_needed(st):
        return f"train before Koga until you have {entry_plan.low_text(st, 'koga')}: go_to EAST (Route 15) and beat the trainers there."
    if route15_left(st) and not _hurt(st):
        why = "potions for Koga" if _s(st, "hm03") else "the Safari Zone (SURF beats Koga)"
        return f"you need ${_money_needed(st)} for {why}: go_to EAST (Route 15) and beat the trainers there."
    return _town_with_gym("FuchsiaCity_PokemonCenter_1F", "FuchsiaCity_Gym", "FuchsiaCity_Mart")(st)


def _gate15_koga(st):
    if route15_left(st) and not _hurt(st):
        return "go_to Route15 at x=11, y=6 (the east door): the trainers there give the money and EXP you need."
    return "go_to Route15 at x=1, y=6 (the west door), then WEST to Fuchsia City."


def _route15(st):
    if (left := route15_left(st)) and not _badly_hurt(st):
        if st.x < 16:
            return "go_to Route15_WestEntrance_1F at x=9, y=11 (the gate building), then leave by its east door."
        return (f"earn money and EXP first: go_to person at x={left[0][0]}, y={left[0][1]} and battle "
                "(it walks to the next trainer).")
    if st.x >= 16:
        return ("go_to Route15_WestEntrance_1F at x=16, y=11 (the gate building) and walk through it, then leave by "
                "its west door.")
    return "go_to WEST (Fuchsia City)."


STAGE_NOW["koga"] = {
    "PokemonTower_7F": "go_to PokemonTower_6F (the stairs), then go down and leave the tower.",
    "LavenderTown_VolunteerPokemonHouse": lambda st: (
        "go_to Mr. Fuji and press A: he gives you the POKE FLUTE." if _flute_first(st)
        else "you have the POKE FLUTE: leave with go_to LavenderTown."),
    "LavenderTown": _lavender_koga,
    "LavenderTown_Mart": STAGE_NOW["erika"]["LavenderTown_Mart"],
    "LavenderTown_PokemonCenter_1F": _center("LavenderTown"),
    "Route12": _route12,
    "Route12_NorthEntrance_1F": "go_to Route12 at x=5, y=11 (the door at the bottom).",
    "Route13": "go_to WEST (Route 14). Trainers here will battle you.",
    "Route14": "go_to WEST (Route 15).",
    "Route15": _route15,
    "Route15_WestEntrance_1F": _gate15_koga,
    "FuchsiaCity": _fuchsia_koga,
    "FuchsiaCity_Mart": _mart_before_gym("FuchsiaCity"),
    "FuchsiaCity_PokemonCenter_1F": _center("FuchsiaCity"),
    "FuchsiaCity_Gym": lambda st: (
        _gym("FuchsiaCity", "Koga")(st) + " The gym has invisible walls: go_to finds the way around them."),
}
# ---- 독수 전에 TM27 RETURN (피드백 game2: VENUSAUR 기술 CUT/GROWTH/LEECH SEED/VINE WHIP 뿐 -> 독 타입이 풀을 반감해 계속 짐)
# pret Route12_NorthEntrance_2F: 소녀 (7,5) 가 FLAG_GOT_TM27 0x25B 없으면 TM27 을 준다 (조건 없음). 관문 1F 계단 (8,10),
# 2F 계단 (10,9). Route12 관문 아래 문 (14,21). 연분홍 -> 15번 (관문 동쪽 문) -> 14 -> 13 -> 12 북쪽
NO_RETURN = {10, 11, 13, 14, 129, 132, 201, 202, 235}     # pret tmhm_learnsets.h 에 TM27 이 없는 종 (251 번까지)
POISON_RESISTS = {"GRASS", "POISON", "BUG", "FIGHT", "FIGHTING"}   # 이 코드의 타입 이름은 FIGHT


def _weak_vs_poison(st) -> bool:
    """가장 센 포켓몬에게 독 타입이 반감하지 않는 위력 60+ 기술이 없음 (TM27/TM43 을 배울 수 있는 종만)"""
    if not st.party:
        return False
    top = max(st.party, key=lambda m: m.level)
    if top.species_id in NO_RETURN:
        return False
    return not any(m.power >= 60 and (m.type or "").upper() not in POISON_RESISTS for m in top.moves)


def _needs_return(st) -> bool:
    """TM27 을 아직 안 받았고 약하면 (12번도로 관문)"""
    return not _s(st, "tm27") and _weak_vs_poison(st)


TM43_PRICE = 3000


def _needs_tm43(st) -> bool:
    """피드백(game2): TM27 이 엉뚱한 포켓몬 (맨 앞 MACHOP) 에게 감 -> 여전히 약함. 무지개 백화점 2층에서 TM43
    SECRET POWER (pret: 노말 70, 3000원, TM27 과 같은 종이 배움) 를 사 온다. 가방에 이미 있으면 가르치기만"""
    from .advisor import bag_count
    return (_s(st, "tm27") and _weak_vs_poison(st) and not bag_count(st, ("TM43",))
            and getattr(st, "money", 0) >= TM43_PRICE)


def _gate12_2f(st):
    if not _s(st, "tm27"):
        # 피드백(game1): pret 상 이 소녀는 MOVEMENT_TYPE_WANDER_AROUND (반경 1) 라 (8,4) 등으로 움직임 -> 좌표 없이
        return ("go_to person (the girl walking around in this room; she moves, so do not use x/y) and press A "
                "through her text: she gives you TM27 RETURN for free.")
    return "you have TM27: go_to Route12_NorthEntrance_1F at x=10, y=9 (the stairs down)."


def _gate12_1f_up(rest: str):
    def now(st):
        if not _s(st, "tm27"):
            return ("first go_to Route12_NorthEntrance_2F at x=8, y=10 (the stairs up): a girl upstairs gives TM27 "
                    "RETURN for free.")
        return rest
    return now


def _route12_to_gate(st):
    if not _s(st, "snorlax12"):
        return _route12(st)                        # 잠자는 잠만보부터 (보라타운에서 내려오는 중)
    if st.y >= 21:
        return "go_to Route12_NorthEntrance_1F at x=14, y=21 (the gate building on the road, bottom door)."
    return "go_to Route12_NorthEntrance_1F at x=14, y=15 (the gate building, top door)."


RETURN_TRIP = {
    "FuchsiaCity": lambda st: (
        "your Pokemon are hurt: go_to FuchsiaCity_PokemonCenter_1F and talk to the Nurse first." if _hurt(st) else
        "Koga's Poison types resist your strongest Pokemon's moves. A girl on Route 12 (the gate building, 2nd "
        "floor) gives TM27 RETURN for free (a strong Normal move): go_to EAST (Route 15), then Routes 14 and 13 "
        "north to Route 12."),
    "FuchsiaCity_Gym": ("Koga's Poison types resist your strongest Pokemon's moves: leave with go_to FuchsiaCity "
                        "and get TM27 RETURN on Route 12 first (free, from a girl in the gate building)."),
    "Route15": lambda st: _route15_east(st),   # 아래에서 정의
    "Route15_WestEntrance_1F": "go_to Route15 at x=11, y=6 (the east door), then EAST.",
    "Route14": "go_to EAST (Route 13).",
    "Route13": "go_to NORTH (Route 12).",
    "Route12": _route12_to_gate,
    "Route12_NorthEntrance_1F": "go_to Route12_NorthEntrance_2F at x=8, y=10 (the stairs up).",
    "Route12_NorthEntrance_2F": _gate12_2f,
}


# 무지개시티 백화점까지: 연분홍 -> 15, 14, 13, 12번도로 (관문 위 문) -> 보라타운 -> 8번도로 지하통로 -> 7번도로 -> 무지개.
# pret: 백화점 문 CeladonCity (11,14), 1F 계단 (4,2) -> 2F, 2F TM 점원 (1,6). 자전거길 (17번도로) 은 자전거가 있어야 해서 안 씀
TM43_TRIP = dict(RETURN_TRIP)
TM43_TRIP.update({
    "FuchsiaCity": lambda st: (
        "your Pokemon are hurt: go_to FuchsiaCity_PokemonCenter_1F and talk to the Nurse first." if _hurt(st) else
        "Koga's Poison types resist your strongest Pokemon's moves. The Celadon Dept. Store (2nd floor) sells TM43 "
        "SECRET POWER (a Normal move, $3000): go_to EAST (Route 15), then north on Routes 14, 13 and 12 to Lavender "
        "Town, then west to Celadon City."),
    "FuchsiaCity_Gym": ("Koga's Poison types resist your strongest Pokemon's moves: leave with go_to FuchsiaCity "
                        "and buy TM43 SECRET POWER at the Celadon Dept. Store first."),
    "Route12": lambda st: _route12_north(st),
    "Route12_NorthEntrance_1F": "go_to Route12 at x=5, y=1 (the door at the top), then NORTH to Lavender Town.",
    "Route12_NorthEntrance_2F": "go_to Route12_NorthEntrance_1F at x=10, y=9 (the stairs down).",
    "LavenderTown": "go_to WEST (Route 8).",
    "LavenderTown_PokemonCenter_1F": _center("LavenderTown"),
    "Route8": "go_to UndergroundPath_EastEntrance (the small building at x=13, y=4). The gate west is closed.",
    "UndergroundPath_EastEntrance": "go_to UndergroundPath_EastWestTunnel (the stairs at x=7, y=4: stand on them "
                                    "and walk LEFT).",
    "UndergroundPath_EastWestTunnel": "go_to UndergroundPath_WestEntrance (the stairs at the far west end, x=3, "
                                      "y=4). It is one long tunnel: keep going left.",
    "UndergroundPath_WestEntrance": "go_to Route7 (the door at the bottom, y=8).",
    "Route7": "go_to WEST (Celadon City).",
    "CeladonCity": "go_to CeladonCity_DepartmentStore_1F at x=11, y=14 (the big store).",
    "CeladonCity_DepartmentStore_1F": "go_to CeladonCity_DepartmentStore_2F at x=4, y=2 (the stairs up).",
    "CeladonCity_DepartmentStore_2F": ("use buy with item TM43 and quantity 1 (the clerk at x=1, y=6 sells TMs). "
                                       "Then go_to any place: TM43 is taught by itself."),
})
# TM43 을 산 뒤 독수에게 돌아가는 길 (koga 단계 평소 안내): 무지개 -> 7번 -> 지하통로 -> 8번 -> 보라타운 (아래로)
STAGE_NOW["koga"].update({
    "CeladonCity_DepartmentStore_2F": "go_to CeladonCity_DepartmentStore_1F at x=3, y=2 (the stairs down).",
    "CeladonCity_DepartmentStore_1F": "go_to CeladonCity (the door at the bottom), then EAST.",
    "CeladonCity": "go_to EAST (Route 7), toward Lavender Town.",
    "Route7": "go_to UndergroundPath_WestEntrance (the small building at x=7, y=14). The gate east is closed.",
    "UndergroundPath_WestEntrance": "go_to UndergroundPath_EastWestTunnel (the stairs at x=7, y=4: stand on them "
                                    "and walk LEFT).",
    "UndergroundPath_EastWestTunnel": "go_to UndergroundPath_EastEntrance (the stairs at the far east end, x=76, "
                                      "y=3). It is one long tunnel: keep going right.",
    "UndergroundPath_EastEntrance": "go_to Route8 (the door at the bottom, y=8).",
    "Route8": "go_to EAST (Lavender Town).",
})


def _detour(key: str, normal):
    def now(st):
        trip = RETURN_TRIP if _needs_return(st) else TM43_TRIP if _needs_tm43(st) else None
        if trip is not None and key in trip:
            v = trip[key]
            return v(st) if callable(v) else v
        return normal(st) if callable(normal) else normal
    return now


STAGE_NOW["koga"]["Route12_NorthEntrance_2F"] = _gate12_2f
for _k in set(RETURN_TRIP) | set(TM43_TRIP):
    STAGE_NOW["koga"][_k] = _detour(_k, STAGE_NOW["koga"].get(_k, ""))
for _n in range(1, 7):
    STAGE_NOW["koga"][f"PokemonTower_{_n}F"] = (f"go_to PokemonTower_{_n - 1}F (the stairs down) and leave the tower."
                                                if _n > 1 else "go_to LavenderTown (the door at the bottom).")


# ---- 12단계 (사파리존: HM03 파도타기 + HM04 괴력) -------------------------------------------------------------
# pret map.json + map.bin + 오브젝트 BFS (바위 계단 = 높이 0 칸 규칙 포함). 600걸음 안에 가야 하는 길:
#   입구 -> 센터 (26,30) -> 동쪽 문 (43,16) 28걸음 -> 동쪽 구역 (8,26) -> 북쪽 문 (8,10) 107걸음 -> 북쪽 구역 (48,32)
#   -> 서쪽 문 A (11,34) 120걸음 (B (21,34) 쪽 서쪽 구역은 비밀의 집과 이어지지 않음) -> 서쪽 구역 (31,5):
#   금이빨 볼 (28,14) 8걸음, 비밀의 집 (12,7) 23걸음 -> HM03. 돌아오는 길은 북 -> 동 -> 센터 아래 (약 280걸음).
#   걸음이 다 떨어지면 입구로 자동으로 돌아간다 (pret ExitWarpIn). 금이빨을 원장(관리인)에게 주면 HM04 (WardensHouse)
def _safari_have(st):
    return _s(st, "hm03"), _key(st, "GOLD TEETH") or _s(st, "hm04")


def _safari_fuchsia(st):
    surf, teeth = _safari_have(st)
    if _s(st, "hm03") and _key(st, "GOLD TEETH"):
        return ("give the GOLD TEETH to the Safari Zone Warden: go_to FuchsiaCity_WardensHouse (x=33, y=31), then "
                "go_to person (the old man at x=3, y=5) and press A. He gives you HM04 STRENGTH.")
    if not surf or not teeth:
        if st.money < 500:
            return "the Safari Zone costs $500: beat trainers on Route 15 for money first."
        return ("go_to FuchsiaCity_SafariZone_Entrance (the building at the top, x=24, y=5). Walk up to the counter, "
                "press A through the text and answer YES to pay $500.")
    return "you have HM03 and HM04."


def _safari_center(st):
    surf, teeth = _safari_have(st)
    if surf and teeth:
        if st.y < 14:
            return "this top part does not lead to the exit: go_to SafariZone_North (the gate at the top)."
        return "you have both: go_to FuchsiaCity_SafariZone_Entrance (the gate at the bottom) to leave."
    if st.y < 14:
        return "go_to SafariZone_North (the gate at the top), then the LEFT gate at the bottom-left of that area."
    return ("go_to SafariZone_East (the gate on the right side, x=43, y=16). Steps are limited: do not wander. In "
            "battles here you RUN.")


def _safari_east(st):
    surf, teeth = _safari_have(st)
    if surf and teeth:
        return "you have both: go_to SafariZone_Center at x=8, y=27 (the lower gate on the left) to go back."
    return "go_to SafariZone_North at x=8, y=10 (the upper gate on the left side)."


def _safari_north(st):
    surf, teeth = _safari_have(st)
    if surf and teeth:
        return "you have both: go_to SafariZone_East at x=48, y=32 (the gate on the right side) to go back."
    return ("go_to SafariZone_West at x=11, y=34 (the LEFT one of the two gates at the bottom, not the one at "
            "x=21).")


def _safari_west(st):
    surf, teeth = _safari_have(st)
    if not _exit_walkable(st, "x=12, y=7", "SafariZone_SecretHouse") and st.x >= 33:
        return ("this part of the West area does not reach the Secret House: go_to SafariZone_North at x=38, y=5, "
                "then come back through the gate at x=11, y=34 of that area.")
    if not teeth:
        return ("go_to Poke Ball at x=28, y=14 and press A: it is the GOLD TEETH (the Warden in Fuchsia wants "
                "them).")
    if not surf:
        return "go_to SafariZone_SecretHouse (the small house at x=12, y=7) and talk to the man inside: HM03 SURF."
    return ("you have both: go back with go_to SafariZone_North at x=31, y=5. If the steps run out you are taken "
            "back to the gate, that is fine.")


STAGE_NOW["safari"] = {
    "FuchsiaCity": _safari_fuchsia,
    "FuchsiaCity_PokemonCenter_1F": _center("FuchsiaCity"),
    "FuchsiaCity_Gym": lambda st: ("you have the Soul Badge: leave with go_to FuchsiaCity." if "Soul" in st.badges else
                                   "your strongest Pokemon needs SURF (a strong Water move) before Koga: leave with "
                                   "go_to FuchsiaCity and get it in the Safari Zone first."),
    "FuchsiaCity_SafariZone_Entrance": lambda st: (
        "you have both: leave with go_to FuchsiaCity (the door at the bottom)." if all(_safari_have(st))
        else "go_to SafariZone_Center (walk up to the counter), press A through the text and answer YES."),
    "SafariZone_Center": _safari_center,
    "SafariZone_East": _safari_east,
    "SafariZone_North": _safari_north,
    "SafariZone_West": _safari_west,
    "SafariZone_SecretHouse": lambda st: (
        "you have HM03 SURF: leave with go_to SafariZone_West." if _s(st, "hm03")
        else "go_to person (the man at x=6, y=5) and press A through the text: he gives you HM03 SURF."),
    "FuchsiaCity_WardensHouse": lambda st: (
        "go_to person (the old man at x=3, y=5) and press A: give him the GOLD TEETH for HM04 STRENGTH."
        if _key(st, "GOLD TEETH") else "leave with go_to FuchsiaCity."),
}
for _r in ("Center", "East", "North", "West"):
    STAGE_NOW["safari"][f"SafariZone_{_r}_RestHouse"] = f"leave with go_to SafariZone_{_r}."


# ---- 13단계 (실프주식회사) : pret SilphCo_1F..11F map.json + map.bin + silphco_doors.inc 로 BFS 확인 ---------------
# 연분홍 -> Route15 (서쪽 관문 (9,11) -> 동쪽 문) -> Route14 동쪽 -> Route13 북쪽 -> Route12 관문 아래 문 (14,21) -> 위 문
# -> 보라타운 -> Route8 관문 (7,10): 홍차가 있으면 경비가 마시고 통과 (Route8_WestEntrance GuardTrigger) -> 노랑시티.
# 실프: 1F (31,2) -> 2F (28,2) -> 3F (30,2) -> 4F (28,2) -> 5F. 5F 카드키 (22,21) 복도는 위쪽에서 걸어서 못 감
# (로켓단원 (9,21)(35,7) 이 막음): 5F 워프 (10,20) -> 9F (22,18) 에서 한 칸 비켰다 다시 밟으면 5F (10,20) 에 '도착'
# 해서 복도로 내려선다. 카드키 뒤: 5F (15,7) -> 3F (4,6) -> 3F 문2 (20~21, 11~13, 오른쪽 (22,13) 에서 A) ->
# 3F 워프 (13,14) -> 7F (5,4) -> 7F 워프 (5,8) -> 11F (2,5) -> 11F 문 (5~6, 16~17, 아래 (5,18) 에서 A) -> 지오반니
def _card(st) -> bool:
    return _key(st, "CARD KEY")


def _ace_down(st) -> bool:
    """가장 센 포켓몬이 쓰러졌고 남은 포켓몬은 훨씬 약하다"""
    party = getattr(st, "party", []) or []
    top = max(party, key=lambda m: m.level, default=None)
    return top is not None and top.hp == 0 and max((m.level for m in party if m.hp > 0), default=0) <= top.level - 6


# 층마다 나가는 길 (pret map.json 워프). 7F/11F 는 라이벌과 비주기 쪽이라 계단이 아니라 워프로 3F 로 돌아간다
SILPH_DOWN = {"2F": "go_to SilphCo_1F at x=30, y=2 (the stairs down)", "3F": "go_to SilphCo_2F at x=28, y=2 (the stairs down)",
              "4F": "go_to SilphCo_3F at x=30, y=2 (the stairs down)", "5F": "go_to SilphCo_4F at x=28, y=2 (the stairs down)",
              "7F": "go_to SilphCo_3F at x=5, y=4 (the warp tile at the top left)",
              "11F": "go_to SilphCo_7F at x=2, y=5 (the warp tile at the top left)"}


def _boss_ready(st) -> bool:
    """피드백(3회차 game2): 라이벌을 이긴 리자몽 46 이 HP 80/145 로 바로 비주기에게 가서 졌다. 기준은 센터 안내
    (_not_ready) 보다 넓지 않아야 층과 센터를 오가지 않는다"""
    top = max((m for m in getattr(st, "party", []) or [] if m.hp > 0), key=lambda m: m.level, default=None)
    return top is None or top.hp >= top.max_hp * 0.7 and not any(mv.power and mv.pp == 0 for mv in top.moves)


def _silph_hurt(st, floor: str) -> str:
    """피드백(game3): 라이벌전에서 BLASTOISE 47 이 쓰러졌는데 GOLBAT/GLOOM 만으로 바로 비주기에게 감 -> 먼저 회복.
    예전 글에는 go_to 목표가 없어서 (계단 좌표만) 돌아가는 길을 코드가 못 잡았다"""
    boss = floor in ("7F", "3F", "2F") and _card(st) and not _boss_ready(st)
    if not (boss or _badly_hurt(st) or _ace_down(st)):
        return ""
    if floor == "5F" and ((st.y >= 20 and st.x >= 10) or (st.x == 35 and st.y >= 8)):
        return ""                 # 카드키 복도에는 계단이 없다: 원래 안내 (카드키 -> 9F 워프) 대로 나온다
    return (f"your Pokemon are badly hurt: {SILPH_DOWN[floor]}, then on down to 1F and heal at the Saffron City Pokemon "
            "Center. Come back after that.") if floor in SILPH_DOWN else ""


def _door_open(st) -> bool:
    return bool((getattr(st, "puzzle", {}) or {}).get("door_open"))


def _silph(floor: str):
    def now(st):
        if floor == "7F" and st.x <= 5 and not _s(st, "lapras") and (
                entry_plan.LAPRAS in entry_plan.WANT or entry_plan.small() and _no_surfer(st)):
            # pret SilphCo_7F LaprasGuy: 비주기를 이기기 전에도 준다. 져도 라프라스는 남는다
            return ("go_to person at x=0, y=7 (the Silph worker on the far left) and press A through his text: he gives "
                    "you LAPRAS.")
        if hurt := _silph_hurt(st, floor):
            return hurt
        card = _card(st)
        if floor == "1F":
            if _badly_hurt(st) or _ace_down(st) or card and not _boss_ready(st):
                return "your Pokemon are badly hurt: go_to SaffronCity (the door at the bottom) and heal first."
            return "go_to SilphCo_2F (the stairs at the top right, x=31, y=2). Beat the Team Rocket members on the way."
        if floor == "2F":
            return "go_to SilphCo_3F at x=28, y=2 (the stairs up)."
        if floor == "3F":
            if not card:
                return "go_to SilphCo_4F at x=30, y=2 (the stairs up). The CARD KEY is on 5F."
            if _door_open(st) or _exit_walkable(st, "x=13, y=14", "SilphCo_7F"):
                return "go_to SilphCo_7F at x=13, y=14 (the warp tile in the middle room): it takes you to 7F."
            return ("a locked door blocks the middle room. go_to sign or machine at x=21, y=13 and press A: the "
                    "CARD KEY opens the door. Then go_to SilphCo_7F at x=13, y=14 (warp tile).")
        if floor == "4F":
            if card:
                return "you have the CARD KEY: go_to SilphCo_3F at x=30, y=2 (the stairs down)."
            return "go_to SilphCo_5F at x=28, y=2 (the stairs up). The CARD KEY is on 5F."
        if floor == "5F":
            corridor = (st.y >= 20 and st.x >= 10) or (st.x == 35 and st.y >= 8)
            if not card:
                if corridor:
                    return ("go_to Poke Ball at x=22, y=21 and press A: it is the CARD KEY (it opens locked doors).")
                return ("the CARD KEY lies in the bottom hallway, but Team Rocket blocks the way down. go_to SilphCo_9F "
                        "at x=10, y=20 (the warp tile at the bottom of the left hallway). On 9F step off the warp tile "
                        "and back on: you come back here INTO the bottom hallway.")
            if corridor and (st.x, st.y) != (10, 20):
                return ("you have the CARD KEY. go_to SilphCo_9F at x=10, y=20 (the warp tile), then on 9F step off "
                        "it and back on: you come back here on the warp tile, outside the hallway.")
            return ("you have the CARD KEY: go_to SilphCo_3F at x=15, y=7 (the warp tile near the top middle) to reach "
                    "3F.")
        if floor == "9F":
            if (st.x, st.y) == (22, 18):
                return ("you arrived on the warp tile: walk LEFT 1 step, then go_to SilphCo_5F at x=22, y=18 to step "
                        "back on it.")
            return "go_to SilphCo_5F at x=22, y=18 (the warp tile)."
        if floor == "7F":
            return ("go_to SilphCo_11F at x=5, y=8 (the warp tile just below you): it takes you to Giovanni's floor. "
                    "If your rival stops you, battle him.")
        if floor == "11F":
            if not _door_open(st):
                return ("a locked door blocks the way to Giovanni. go_to sign or machine at x=5, y=17 (the door, from "
                        "below) and press A: the CARD KEY opens it. Then go_to Giovanni.")
            return "go_to Giovanni (walk up through the open door) and battle him. Then talk to the President."
        if not card:
            return f"this floor ({floor}) is not on the way: go back with the stairs and go up to 5F for the CARD KEY."
        return f"this floor ({floor}) is not on the way: go to 3F and the warp tile at x=13, y=14 there."
    return now


def _saffron(st):
    if _badly_hurt(st) or _not_ready(st):
        return "your Pokemon are hurt: go_to SaffronCity_PokemonCenter_1F (x=24, y=38) and talk to the Nurse."
    if getattr(st, "heal_map", "") not in ("", "SaffronCity"):
        # 피드백(3회차 game2/4): 비주기나 라이벌에게 지면 마지막에 들른 센터 (연분홍시티, 보라타운) 로 돌아가 다시 걸어온다.
        # pret setrespawn: 센터에 들어가기만 하면 바뀐다
        return ("go_to SaffronCity_PokemonCenter_1F (x=24, y=38) first: if you lose in Silph Co., you come back to the "
                "last Pokemon Center you visited.")
    # 피드백(game1/3): 돈이 $46000/$36000 인데 회복약 0개로 들어가 7층 라이벌에게 둘 다 전멸
    return (_supplies_stop(st, "SaffronCity", "Silph Co. is long and your rival waits on 7F")
            or "go_to SilphCo_1F (the tall building in the middle, door at x=33, y=30).")


def _route12_north(st):
    if st.y >= 21:
        return ("go_to Route12_NorthEntrance_1F at x=14, y=21 (the gate building on the road) and walk through it: "
                "leave by its top door.")
    return "go_to NORTH (Lavender Town)."


def _route15_east(st):
    if st.x < 16:
        return ("go_to Route15_WestEntrance_1F at x=9, y=11 (the gate building) and walk through it, then leave by "
                "its east door.")
    return "go_to EAST (Route 14)."


def _lavender_silph(st):
    if _hurt(st):
        return "heal first: go_to LavenderTown_PokemonCenter_1F (x=6, y=5) and talk to the Nurse."
    return "go_to WEST (Route 8), then the gate building into Saffron City."


STAGE_NOW["silph"] = {
    "FuchsiaCity": lambda st: ("your Pokemon are hurt: go_to FuchsiaCity_PokemonCenter_1F and talk to the Nurse."
                               if _hurt(st) else "go_to EAST (Route 15), on the way back north to Saffron City."),
    "FuchsiaCity_PokemonCenter_1F": _center("FuchsiaCity"),
    "FuchsiaCity_WardensHouse": "leave with go_to FuchsiaCity.",
    "FuchsiaCity_SafariZone_Entrance": "leave with go_to FuchsiaCity (the door at the bottom).",
    "FuchsiaCity_Gym": "leave with go_to FuchsiaCity.",
    "Route15": _route15_east,
    "Route15_WestEntrance_1F": "go_to Route15 at x=11, y=6 (the east door), then EAST.",
    "Route14": "go_to EAST (Route 13).",
    "Route13": "go_to NORTH (Route 12).",
    "Route12": _route12_north,
    # 지나가는 길에 TM27 RETURN 도 (공짜)
    "Route12_NorthEntrance_1F": _gate12_1f_up("go_to Route12 at x=5, y=1 (the door at the top), then NORTH to "
                                              "Lavender Town."),
    "Route12_NorthEntrance_2F": _gate12_2f,
    "LavenderTown": _lavender_silph,
    "LavenderTown_PokemonCenter_1F": _center("LavenderTown"),
    "Route8": "go_to Route8_WestEntrance (the gate building at x=7, y=10).",
    "Route8_WestEntrance": lambda st: (
        "go_to SaffronCity at x=1, y=4 (the west door). The guard stops you and takes your TEA, then lets you pass."
        if _s(st, "tea") else
        "the guard only lets you in if you bring TEA (the old lady in Celadon Mansion 1F): go_to Route8 and go WEST "
        "to Celadon City through the Underground Path."),
    "Route7_EastEntrance": "go_to SaffronCity at x=11, y=5 (the east door). The guard takes your TEA.",
    "SaffronCity": _saffron,
    "SaffronCity_Mart": _mart_supplies("SaffronCity"),
    "SaffronCity_PokemonCenter_1F": _center("SaffronCity"),
}
for _f in ("1F", "2F", "3F", "4F", "5F", "6F", "7F", "8F", "9F", "10F", "11F"):
    STAGE_NOW["silph"][f"SilphCo_{_f}"] = _silph(_f)


# 피드백(game1/game2): TEA 없이 8번도로 관문에 도착 -> 관문 안 '8번도로로 나가 서쪽' / 8번도로 '관문으로' 를 오감.
# TEA 가 없으면 지하통로로 셀라돈 맨션 1층 (pret CeladonCity_Condominiums_1F 할머니 (2,9)) 에 다녀온다. 받은 뒤엔
# 7번도로 동쪽 관문 (Route7 (15,10) -> Route7_EastEntrance -> SaffronCity) 이 가장 가깝다
def _tea(has: str, need: str):
    return lambda st: has if _s(st, "tea") else need


STAGE_NOW["silph"].update({
    "Route8": _tea("go_to Route8_WestEntrance (the gate building at x=7, y=10).",
                   "you need the TEA for the gate guard first: go_to UndergroundPath_EastEntrance (the small building "
                   "at x=13, y=4) and go WEST under the ground to Celadon City."),
    "UndergroundPath_EastEntrance": _tea("go_to Route8 (the door at the bottom, y=8), then the gate building west.",
                                         "go_to UndergroundPath_EastWestTunnel (the stairs at x=7, y=4: stand on them "
                                         "and walk LEFT)."),
    "UndergroundPath_EastWestTunnel": _tea("go_to UndergroundPath_EastEntrance (the stairs at the far east end, x=76, "
                                           "y=3). It is one long tunnel: keep going right.",
                                           "go_to UndergroundPath_WestEntrance (the stairs at the far west end, x=3, "
                                           "y=4). It is one long tunnel: keep going left."),
    "UndergroundPath_WestEntrance": "go_to Route7 (the door at the bottom, y=8).",
    "Route7": _tea("go_to Route7_EastEntrance at x=15, y=10 (the gate building east): the guard takes your TEA.",
                   "go_to WEST (Celadon City) and get the TEA in the big mansion."),
    "CeladonCity": lambda st: (
        "your Pokemon are hurt: go_to CeladonCity_PokemonCenter_1F and talk to the Nurse first." if _hurt(st) else
        "you have the TEA: go_to EAST (Route 7), then the gate building into Saffron City." if _s(st, "tea") else
        "go_to CeladonCity_Condominiums_1F at x=30, y=11 (the big mansion), then go_to person at x=2, y=9 "
        "(the old woman) and press A: she gives you TEA."),
    "CeladonCity_PokemonCenter_1F": _center("CeladonCity"),
    "CeladonCity_Condominiums_1F": STAGE_NOW["tower"]["CeladonCity_Condominiums_1F"],
})


# ---- 14단계 (사브리나) : pret SaffronCity_Gym map.json + map.bin, 방 9개 사이 워프 BFS -------------------------------
# 입구방 (14,22) -> (18,20) -> 오른쪽 아래방 (28,23) -> (28,20) -> 오른쪽 가운데 (28,12) -> (28,15) -> 왼쪽 가운데 (0,12)
# -> (0,15) -> 왼쪽 위 (8,7) -> (0,7) -> 가운데 방 (18,15) = 사브리나 (14,11). 방마다 가장 짧은 다음 워프:
# 방 = (x // 10, y // 8). 실프에서 나오는 길: 11F (2,5) -> 7F (5,4) -> 3F (28,2) -> 2F (30,2) -> 1F
SABRINA_PADS = {(0, 0): (0, 7), (0, 1): (0, 15), (0, 2): (0, 20), (1, 0): (12, 4), (1, 2): (18, 20),
                (2, 0): (20, 7), (2, 1): (20, 12), (2, 2): (20, 20)}


# 출구 쪽 (입구방 (1,2), 문 (14,23)) 으로 가는 워프: pret warp_events 로 방 그래프를 거꾸로 BFS.
# 피드백(game3): 다쳤을 때 'leave (go_to SaffronCity)' -> 출구는 입구방에만 있어 'saffroncity_gym' 바닥 두 개를 40번 오감
EXIT_PADS = {(0, 0): (0, 4), (0, 1): (0, 12), (0, 2): (8, 20), (1, 0): (12, 4), (1, 1): (18, 15),
             (2, 0): (28, 4), (2, 1): (28, 12), (2, 2): (28, 23)}


def _leave_saffron_gym(st, why: str) -> str:
    """피드백(game3): 사브리나를 이긴 뒤 가운데 방에서 'go_to SaffronCity at x=14, y=23' -> 길 없음 반복.
    출구는 입구방에만 있다: 방마다 입구 쪽 워프 (EXIT_PADS)"""
    room = (st.x // 10, st.y // 8)
    if room == (1, 2):
        return f"{why}: leave with go_to SaffronCity at x=14, y=23 (the door at the bottom)."
    pad = EXIT_PADS.get(room)
    if pad is None:
        return f"{why}: leave the gym (the door is in the entrance room at the bottom)."
    return (f"{why}: walk back to the entrance through the warp tiles. go_to SaffronCity_Gym at x={pad[0]}, "
            f"y={pad[1]} (the warp tile toward the entrance room at the bottom).")


def _saffron_gym(st):
    room = (st.x // 10, st.y // 8)
    if _hurt(st):
        return _leave_saffron_gym(st, "your Pokemon are hurt, heal at the Pokemon Center first")
    if room == (1, 1):
        return "go_to Sabrina and battle (use fight with the BEST MOVE)."
    pad = SABRINA_PADS.get(room)
    if pad is None:
        return "go_to Sabrina: step on the warp tiles to move between rooms."
    return (f"the gym is a maze of warp tiles. go_to SaffronCity_Gym at x={pad[0]}, y={pad[1]} (the warp tile that "
            "leads toward Sabrina's room in the middle). Do not step on other warp tiles.")


def _silph_11f(st):
    # pret SilphCo_11F President (9,9): FLAG_GOT_MASTER_BALL_FROM_SILPH 0x250 이 없으면 MASTER BALL 을 준다
    if not _s(st, "master_ball"):
        return ("go_to person at x=9, y=9 (the Silph President) and press A through his text: he gives you the "
                "MASTER BALL.")
    return "Silph Co. is free. go_to SilphCo_7F at x=2, y=5 (the warp tile at the top left) to go down."


STAGE_NOW["sabrina"] = {
    "SilphCo_11F": _silph_11f,
    # pret SilphCo_7F LaprasGuy (0,7): givemon LAPRAS Lv25. 우리 팀에는 SURF 를 배울 포켓몬이 없다 (이상해꽃/주뱃/
    # 꼬마돌/알통몬/파라스는 tmhm_learnsets 에 HM03 이 없음) -> 홍련섬 가는 물길에 필요
    "SilphCo_7F": lambda st: (
        "go_to person at x=0, y=7 (the Silph worker on the far left) and press A through his text: he gives you "
        "LAPRAS, which can learn SURF (needed later to reach Cinnabar Island)." if not _s(st, "lapras") else
        "go_to SilphCo_3F at x=5, y=4 (the warp tile at the top left)."),
    "SilphCo_3F": "go_to SilphCo_2F at x=28, y=2 (the stairs down at the top right).",
    "SilphCo_2F": "go_to SilphCo_1F at x=30, y=2 (the stairs down).",
    "SilphCo_1F": "go_to SaffronCity (the door at the bottom), then the gym.",
    "SilphCo_4F": "go_to SilphCo_3F at x=30, y=2 (the stairs down).",
    "SilphCo_5F": "go_to SilphCo_4F at x=28, y=2 (the stairs down at the top).",
    "SilphCo_9F": "go_to SilphCo_5F at x=22, y=18 (the warp tile), then the stairs down.",
    "SaffronCity": _town_with_gym("SaffronCity_PokemonCenter_1F", "SaffronCity_Gym", "SaffronCity_Mart"),
    "SaffronCity_Mart": _mart_before_gym("SaffronCity"),
    "SaffronCity_PokemonCenter_1F": _center("SaffronCity"),
    "SaffronCity_Gym": _saffron_gym,
}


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


# 사용자 요청: 챔피언로드는 먼저 뚫어 두고 석영고원과 오가며 키운다. pret VictoryRoad_1F/2F/3F: 바위가 스위치에 올라가면
# VAR_MAP_SCENE_VICTORY_ROAD_* = 100 이 저장되어 바위벽이 영구히 열린다 (전멸해도 다시 안 막힘). 그래서 23번도로 풀숲
# 훈련 (PREP) 은 끄고 바로 들어간다. 키우기는 석영고원 센터에서 회복하며 챔피언로드 2F 출구 쪽 (야생 Lv34~48) 에서
TRAIN_BEFORE_VR = False


def prep_ready(st) -> bool:
    if not TRAIN_BEFORE_VR:
        return True
    lv = sorted((m.level for m in getattr(st, "party", []) or []), reverse=True)
    return len(lv) >= PREP_COUNT and lv[PREP_COUNT - 1] >= PREP_LEVEL


def _prep_note(st) -> str:
    n = sum(1 for m in getattr(st, "party", []) or [] if m.level >= PREP_LEVEL)
    return (f"Your team is too weak for Victory Road: only {n} of your Pokemon are Lv{PREP_LEVEL}+, you need "
            f"{PREP_COUNT}.")


# 사용자 요청 (12/17): 레벨 기준 없이 모든 게임이 지금 바로 사천왕에 도전. 지면 석영고원 센터로 돌아와 남은 돈으로
# 기력의조각/회복약을 다시 사서 또 도전한다. False 로 두면 예전처럼 Lv50 4마리까지 키운 뒤 도전
CHALLENGE_NOW = True


# 사용자 요청 (3회차, 'Lv45 훈련 넣기'): 추천 엔트리를 모으는 판은 파티에 있는 추천 포켓몬이 모두 이 레벨이 되면 도전한다.
# 챔피언로드를 먼저 뚫고 2F 출구 쪽 (야생 Lv34~48) 에서 석영고원 센터를 오가며, 가장 낮은 포켓몬부터 키운다
TEAM_LEVEL = 45
# 사용자 (3회차): '걍 사천왕 박으면서 레벨올리는게 나을듯'. game4 의 훈련은 게임 시간 1시간 46분에 7레벨이라 19시간쯤 남았는데,
# 사천왕의 포켓몬은 한 마리에 야생의 두 배쯤 준다. True 로 두면 예전처럼 모두 Lv45 가 될 때까지 챔피언로드에서 키운다
TEAM_TRAIN_FIRST = False


def to_train(st) -> list:
    """사천왕 전에 더 키울 추천 엔트리 [(칸, 포켓몬)]. 공격기가 하나도 없는 포켓몬은 기다리지 않는다"""
    return [(i, m) for i, m in enumerate(getattr(st, "party", []) or [])
            if entry_plan.line_of(m.species_id) and m.level < TEAM_LEVEL and any(mv.power for mv in m.moves)]


def league_ready(st) -> bool:
    if entry_plan.WANT and TEAM_TRAIN_FIRST:
        return not to_train(st)
    if CHALLENGE_NOW:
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
STRONG_POTIONS = ("HYPER POTION", "MAX POTION", "FULL RESTORE")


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
    if mart in MART_GAVE_UP or getattr(st, "bag", None) is None:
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
# 피드백(game1 STUCK, Route16): FLY 를 못 가르치거나 날기가 실패하면 'go_to ViridianCity' 는 길이 없어 learn 만 반복.
# 에이전트가 날기를 포기하면 (FLY_GAVE_UP) 걸어서 돌아가는 길 (비전머신02 여행의 반대: pret data/maps warp)
FLY_GAVE_UP = False


def _fly_indigo(st) -> bool:
    return bool((getattr(st, "story", None) or {}).get("map_IndigoPlateau")) and _flies(st)


def _flies(st) -> bool:
    if FLY_GAVE_UP:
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
    if (not _s(st, "route22_rival") or not GYM_LOSSES.get("Route22") or "CinnabarIsland_Mart" in MART_GAVE_UP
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


# ---- 다른 게임: 단계와 '지금 할 일' 을 그 게임의 이야기 파일이 정한다 --------------------------------------------------------
if R.name == "emerald":
    from .story_emerald import STAGES, current, goal_text, now_line  # noqa: F811
