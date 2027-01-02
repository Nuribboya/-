"""에메랄드의 이야기 순서. 단계마다 '끝났는지' (이벤트 플래그) 와 '어느 맵으로' 만 적고, 가는 길은 world.route 가 계산한다.

플래그 번호와 어디서 켜지는지는 pret/pokeemerald include/constants/flags.h, vars.h 와 data/maps/*/scripts.inc 에서 확인했다.
상대 레벨은 src/data/trainer_parties.h.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable, NamedTuple

from . import entry_plan, lessons_emerald, puzzles_emerald, raisers_emerald, spares_emerald, thrift_emerald, trainers_emerald, world
from .pathing import STEP
from .rom import R

BADGE_NAMES = ["Stone", "Knuckle", "Dynamo", "Heat", "Balance", "Feather", "Mind", "Rain"]
STORY_FLAGS = {
    # 등화도시 체육관 방마다 있는 트레이너 (TRAINER_FLAGS_START 0x500 + opponents.h 번호)
    "gym_randall": 0x547, "gym_parker": 0x548, "gym_george": 0x549, "gym_berke": 0x54A, "gym_mary": 0x559, "gym_alexia": 0x55A,
    "gym_jody": 0x55B,
    "starter": 0x860, "petalburg_mart": 0x128, "pokedex": 0x861, "rival103": 0x082, "goods_found": 0x08F, "goods_back": 0x090, "pokenav": 0x0BC, "letter": 0x0BD,
    "shipyard": 0x094, "goods_given": 0x095, "wally": 0x0BE, "hm_cut": 0x089, "hm_smash": 0x06B, "hm_strength": 0x06A, "hm_surf": 0x07A, "hm_fly": 0x06E,
    "hm_dive": 0x07B, "hm_waterfall": 0x138, "meteor": 0x0CF, "chimney": 0x08B, "goggles": 0x0DD, "castform": 0x097, "scope": 0x11D, "kecleon_fled": 0x127,
    "orb": 0x0D4, "exp_share": 0x110, "groudon": 0x06F, "harbor": 0x061, "submarine": 0x070, "space": 0x075, "kyogre": 0x081,
    # 리그 건물: 문지기가 비켜 섰다 (FLAG_ENTERED_ELITE_FOUR), 한 번 들어와 봤다 (FLAG_LANDMARK_POKEMON_LEAGUE)
    "e4_open": 0x107, "league_seen": 0x8B4,
    "store_rival": 0x3CB,             # 바닷가 도시 백화점 문 앞의 라이벌이 떠났다 (FLAG_HIDE_LILYCOVE_CITY_RIVAL)
    "stairs_free": 0xBF, "to_cave": 0x133, "met_archie": 0x134, "met_maxie": 0x135, "teams_left": 0x9E,
    **lessons_emerald.STORY_FLAGS, "e4_sidney": 0x4FB, "e4_phoebe": 0x4FC, "e4_glacia": 0x4FD, "e4_drake": 0x4FE,
    # SYSTEM_FLAGS 0x860 + 0xF~: 가 본 마을 = 공중날기로 갈 수 있는 곳
    **{f"map_{town}": 0x86F + i for i, town in enumerate((
        "LittlerootTown", "OldaleTown", "DewfordTown", "LavaridgeTown", "FallarborTown", "VerdanturfTown", "PacifidlogTown", "PetalburgCity",
        "SlateportCity", "MauvilleCity", "RustboroCity", "FortreeCity", "LilycoveCity", "MossdeepCity", "SootopolisCity", "EverGrandeCity"))},
}
# 플래그가 아니라 숫자로 남는 것 (vars.h)
VARS = {"petalburg_gym": 0x4085, "sootopolis": 0x405E, "elite4": 0x409C, "rustboro": 0x405A, "route110": 0x4069, "jagged": 0x40C8, "slateport": 0x4058, "space_center": 0x409F, "mossdeep": 0x405D,
        "new_mauville": 0x40BA,                   # 1 = 문이 열렸다, 2 = 발전기를 껐다
        # 오프닝: 집 (트럭 1~2, 엄마 3, 시계 4~5, 텔레비전 6, 끝 7), 라이벌 (만남 3), 101번도로 (구해 줘 2), 연구소 (볼 고름 2)
        "intro": 0x4092, "town": 0x4050, "met_rival": 0x408D, "route101": 0x4060, "lab": 0x4084}

# pret include/constants/event_objects.h OBJ_EVENT_GFX_* -> 화면 글과 go_to 에서 부르는 이름
GFX_NAMES = {
    58: "Nurse (heals your Pokemon)", 83: "shop clerk", 59: "Poke Ball (item)", 97: "Professor Birch's bag", 64: "Professor Birch",
    82: "small tree (needs CUT)", 86: "cracked rock (needs ROCK SMASH)", 87: "boulder (needs STRENGTH)", 88: "Mr. Briney's boat",
    60: "berry tree", 61: "berry tree", 62: "berry tree", 215: "Mom", 100: "your rival", 105: "your rival", 116: "Devon employee",
    117: "Team Aqua member", 118: "Team Aqua member", 119: "Team Magma member", 120: "Team Magma member", 195: "Archie", 196: "Maxie",
    121: "Sidney", 122: "Phoebe", 123: "Glacia", 124: "Drake", 133: "Wallace", 134: "Steven", 135: "Wally", 219: "Scott",
    125: "Roxanne", 126: "Brawly", 127: "Wattson", 128: "Flannery", 129: "Norman", 130: "Winona", 131: "Liza", 132: "Tate", 218: "Juan",
    207: "Rayquaza", 41: "Rayquaza", 197: "Kyogre", 205: "Kyogre", 198: "Groudon", 206: "Groudon", 199: "Fossil", 204: "Kecleon",
    200: "Regirock", 201: "Regice", 202: "Registeel", 98: "Pokemon", 208: "Pokemon", 211: "Pokemon", 220: "Pokemon",
}
# 상점 물건 (pret data/maps/*/scripts.inc pokemart). 이야기에 따라 늘어나는 상점은 늘어난 뒤의 목록: 줄은 살 때 실제 목록에서 읽는다
MART_ITEMS = {
    "EverGrandeCity_PokemonLeague_1F": ["ULTRA BALL", "HYPER POTION", "MAX POTION", "FULL RESTORE", "FULL HEAL", "REVIVE",
        "MAX REPEL"],
    "FallarborTown_Mart": ["GREAT BALL", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "ESCAPE ROPE", "SUPER REPEL", "X SPECIAL",
        "X SPEED", "X ATTACK", "X DEFEND", "DIRE HIT", "GUARD SPEC."],
    "FortreeCity_Mart": ["GREAT BALL", "ULTRA BALL", "SUPER POTION", "HYPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING",
        "REVIVE", "SUPER REPEL", "WOOD MAIL"],
    "LavaridgeTown_HerbShop": ["ENERGYPOWDER", "ENERGY ROOT", "HEAL POWDER", "REVIVAL HERB"],
    "LavaridgeTown_Mart": ["GREAT BALL", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "BURN HEAL", "REVIVE",
        "SUPER REPEL", "X SPEED"],
    "LilycoveCity_DepartmentStore_2F": ["POKE BALL", "GREAT BALL", "ULTRA BALL", "ESCAPE ROPE", "FULL HEAL", "ANTIDOTE",
        "PARLYZ HEAL", "BURN HEAL", "ICE HEAL", "AWAKENING", "FLUFFY TAIL"],
    "LilycoveCity_DepartmentStore_3F": ["X SPEED", "X SPECIAL", "X ATTACK", "X DEFEND", "DIRE HIT", "GUARD SPEC.", "X ACCURACY"],
    "LilycoveCity_DepartmentStore_4F": ["TM38", "TM25", "TM14", "TM15"],
    "MauvilleCity_Mart": ["POKE BALL", "GREAT BALL", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "X SPEED", "X ATTACK",
        "X DEFEND", "GUARD SPEC.", "DIRE HIT", "X ACCURACY"],
    "MossdeepCity_Mart": ["ULTRA BALL", "NET BALL", "DIVE BALL", "HYPER POTION", "FULL HEAL", "REVIVE", "MAX REPEL", "X ATTACK",
        "X DEFEND"],
    "OldaleTown_Mart": ["POKE BALL", "POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING"],
    "PetalburgCity_Mart": ["POKE BALL", "GREAT BALL", "POTION", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING",
        "ESCAPE ROPE", "REPEL", "X SPEED", "X ATTACK", "X DEFEND", "ORANGE MAIL"],
    "RustboroCity_Mart": ["POKE BALL", "TIMER BALL", "REPEAT BALL", "POTION", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL",
        "ESCAPE ROPE", "REPEL", "X SPEED", "X ATTACK", "X DEFEND"],
    "SlateportCity_Mart": ["POKE BALL", "GREAT BALL", "POTION", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "ESCAPE ROPE", "REPEL",
        "HARBOR MAIL"],
    "SootopolisCity_Mart": ["ULTRA BALL", "HYPER POTION", "MAX POTION", "FULL HEAL", "REVIVE", "MAX REPEL", "X ATTACK", "X DEFEND",
        "SHADOW MAIL"],
    "VerdanturfTown_Mart": ["GREAT BALL", "NEST BALL", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "BURN HEAL",
        "ICE HEAL", "REPEL", "X SPECIAL", "FLUFFY TAIL"],
}
# 이야기가 나아가기 전에는 없는 물건 (상점 -> 플래그, 그 플래그가 서기 전에 없는 것). 피드백 1/1 23:02 (game2): 등화도시에서 아직 안 파는
# SUPER POTION 을 두 번 사려다 못 사고, 약 없이 등화숲으로 들어갈 참이었다
RESTOCKED = {"PetalburgCity_Mart": ("petalburg_mart", ("GREAT BALL", "SUPER POTION"))}


def mart_items(st, mart: str) -> list[str]:
    flag, later = RESTOCKED.get(mart, ("", ()))
    return [n for n in MART_ITEMS.get(mart, []) if n not in later or st.story.get(flag)]


# 점원이 'shop clerk' 그림이 아닌 상점: 자리로 부른다 (pret map.json)
MART_CLERK = {"LilycoveCity_DepartmentStore_2F": "person at x=7, y=6", "LilycoveCity_DepartmentStore_4F": "person at x=7, y=6",
              "LilycoveCity_DepartmentStore_3F": "person at x=10, y=2",
              "LavaridgeTown_HerbShop": "person at x=3, y=2"}
MART_SECOND = {"LilycoveCity_DepartmentStore_2F": (
    ["POTION", "SUPER POTION", "HYPER POTION", "MAX POTION", "REVIVE", "REPEL", "SUPER REPEL", "MAX REPEL"], "person at x=10, y=6")}


def read(mem, st, sb1: int) -> None:
    """VARS 를 st.story 에 적는다"""
    entry_plan.supporting(st.badges, st.story)
    if not st.in_intro:
        for name, var in VARS.items():
            st.story[name] = mem.var(sb1, var)
        st.story["girl"] = mem.u8(mem.u32(R.SAVE_BLOCK2_PTR) + 8) == 1      # 어느 집이 우리 집인지


class Stage(NamedTuple):
    key: str
    title: str
    done: Callable
    at: tuple            # 가야 하는 맵 (여러 개면 순서대로 가까운 것)
    here: str            # 그 맵에 도착하면 할 일
    level: int = 0       # 이 단계 상대의 최고 레벨

    @property
    def goal(self) -> str:
        """guide.Stage 와 같은 이름 (피드백 CRASH game2: 단계가 바뀔 때마다 'Stage' object has no attribute 'goal')"""
        return self.here


def _space_done(st) -> bool:
    """우주센터를 지켰나. 피드백 15:37 (game3): 이긴 뒤 야외에서 250걸음을 걸으면 라이벌의 전화가 오고, 그 장면이 플래그 0x75 를 지운다
    (pret RivalRayquazaCall). 그러면 끝낸 단계로 되돌아갔다. 지워지지 않는 숫자 (우주센터 3) 로 함께 본다"""
    return bool(st.story.get("space")) or st.story.get("space_center", 0) >= 3


def _f(name: str) -> Callable:
    return lambda st: bool(st.story.get(name))


def _v(name: str, n: int) -> Callable:
    return lambda st: int(st.story.get(name) or 0) >= n


def _badge(name: str) -> Callable:
    return lambda st: name in st.badges


STAGES: list[Stage] = [
    Stage("starter", "Get your first Pokemon", lambda st: bool(st.party),   # 플래그는 고르기 전에 켜진다 (BirchsBag)
          ("Route101",),
          "Professor Birch is in trouble: go_to his bag on the ground, press A and choose your first Pokemon, then win the battle."),
    Stage("rival103", "Beat your rival on Route 103", _f("rival103"), ("Route103",), "go_to your rival and press A to battle.", 5),
    Stage("pokedex", "Get the Pokedex", _f("pokedex"), ("LittlerootTown_ProfessorBirchsLab",), "go_to Professor Birch and press A."),
    Stage("dad", "Meet your father in Petalburg City", _v("petalburg_gym", 2), ("PetalburgCity_Gym",),
          "go_to Norman, your father, and press A. Then help Wally catch a Pokemon."),
    Stage("roxanne", "Beat Roxanne (Rustboro City)", _badge("Stone"), ("RustboroCity_Gym",),
          "go_to Roxanne and press A. She uses Rock types: Water, Grass and Fighting moves are strong.", 15),
    Stage("cut", "Get HM01 Cut", _f("hm_cut"), ("RustboroCity_CuttersHouse",), "go_to person at x=7, y=5 and press A to get HM01 CUT."),
    Stage("goods", "Take the Devon Goods back", _f("goods_found"), ("RusturfTunnel",),
          "go_to Team Aqua member at x=13, y=5 and press A to battle.", 11),
    Stage("goods_back", "Return the Devon Goods", _f("goods_back"), ("RustboroCity",), "go_to person at x=30, y=10 (the Devon employee) and press A."),
    Stage("pokenav", "Meet the president of Devon", _f("pokenav"), ("RustboroCity_DevonCorp_3F",), "go_to person at x=17, y=5 (Mr. Stone, the president) and press A."),
    Stage("letter", "Bring the letter to Steven", _f("letter"), ("GraniteCave_StevensRoom",), "go_to Steven and press A."),
    Stage("shipyard", "Bring the Devon Goods to the shipyard", _f("shipyard"), ("SlateportCity_SternsShipyard_1F",), "go_to person at x=5, y=5 (Dock) and press A."),
    Stage("goods_given", "Give the goods to Captain Stern", _f("goods_given"), ("SlateportCity_OceanicMuseum_2F",),
          "go_to person at x=13, y=6 (Captain Stern) and press A, then beat the two Team Aqua grunts.", 15),
    # 피드백 12:35: 110번도로 라이벌에게 세 판이 다섯 번쯤 졌다 (보라시티로 가려면 꼭 싸운다) -> 따로 준비하는 단계로
    Stage("rival110", "Beat your rival on Route 110", lambda st: _v("route110", 1)(st) or "Dynamo" in st.badges, ("Route110",),
          "go_to MauvilleCity (the NORTH edge of this map). Your rival stops you on the way and battles you.", 20),
    # 피드백 13:45 (game4): 민진이 체육관 문 (8,5) 바로 앞에 서 있어 길이 없자 117번도로를 드나들기만 했다. 이겨야 비킨다
    Stage("wally", "Battle Wally in Mauville City", lambda st: _f("wally")(st) or "Dynamo" in st.badges, ("MauvilleCity",),
          "go_to Wally (in front of the Gym door), press A and choose YES to battle him. He blocks the door until you win.", 16),
    Stage("wattson", "Beat Wattson (Mauville City)", _badge("Dynamo"), ("MauvilleCity_Gym",),
          "go_to Wattson and press A. The path walks over the floor switches that open the electric gates. He uses Electric types: Ground moves are strong.", 24),
    Stage("smash", "Get HM06 Rock Smash", _f("hm_smash"), ("MauvilleCity_House1",), "go_to person at x=4, y=4 and press A to get HM06 ROCK SMASH."),
    Stage("meteor", "Follow Team Magma to Meteor Falls", _f("meteor"), ("MeteorFalls_1F_1R",), "walk toward the bridge and watch the scene."),
    Stage("chimney", "Stop Team Magma on Mt. Chimney", _f("chimney"), ("MtChimney",), "go_to Maxie and press A to battle.", 25),
    Stage("flannery", "Beat Flannery (Lavaridge Town)", _badge("Heat"), ("LavaridgeTown_Gym_1F",),
          "go_to Flannery and press A. She uses Fire types: Water, Ground and Rock moves are strong.", 29),
    # 철구는 네 번째 배지 뒤에: 두 번째 배지로 열리는 길은 없고 (pret FLAG_BADGE02_GET 는 그 체육관에서만 쓴다), 용암마을에서 등화도시로
    # 가는 가장 짧은 길이 무로마을을 지난다. 모의전 (늪짱이 혼자): Lv21 2%, Lv26 90%, Lv28 100%. 피드백(game3): Lv21 로 가서 졌다
    Stage("brawly", "Beat Brawly (Dewford Town)", _badge("Knuckle"), ("DewfordTown_Gym",),
          "go_to Brawly and press A. He uses Fighting types: Flying and Psychic moves are strong.", 19),
    Stage("norman", "Beat your father Norman (Petalburg City)", _badge("Balance"), ("PetalburgCity_Gym",),
          "go_to Norman and press A. He uses Normal types: Fighting moves are strong.", 31),
    Stage("surf", "Get HM03 Surf", _f("hm_surf"), ("PetalburgCity_WallysHouse",), "go_to person at x=3, y=4 (Wally's father) and press A to get HM03 SURF."),
    Stage("strength", "Get HM04 Strength", _f("hm_strength"), ("RusturfTunnel",),
          "break the rocks between the two people with ROCK SMASH and go_to person at x=23, y=5 to get HM04 STRENGTH."),
    Stage("weather", "Free the Weather Institute", _f("castform"), ("Route119_WeatherInstitute_2F",),
          "beat the Team Aqua members (Shelly is at x=4, y=6), then go_to person at x=18, y=6 (the scientist).", 28),
    Stage("fly", "Get HM02 Fly from your rival (Route 119)", _f("hm_fly"), ("Route119",),
          "walk north over the bridge past the Weather Institute: your rival battles you and gives HM02 FLY.", 31),
    Stage("scope", "Get the Devon Scope from Steven (Route 120)", _f("scope"), ("Route120",),
          "go_to Steven on the bridge and press A, then battle the hidden Kecleon.", 30),
    Stage("winona", "Beat Winona (Fortree City)", _badge("Feather"), ("FortreeCity_Gym",),
          "go_to Winona and press A (go_to turns the gates in the right order). She uses Flying types: Electric, Ice and Rock moves are strong.", 33),
    Stage("orb", "Climb Mt. Pyre", _f("orb"), ("MtPyre_Summit",), "beat the Team Aqua members, then go_to person at x=23, y=5 (the old lady).", 32),
    # 성호에게 편지를 전하고 돌아가면 데봉 사장이 학습장치를 준다. 세 마리를 45 가까이 키우는 동안 (entry_emerald.DRILLS) 경험치 절반이 뒤의
    # 한 마리에게 그냥 간다. 피드백 10:02 (game4): 한 시간 반 훈련에 대짱이만 1레벨 오르고 가보리와 파비코는 그대로였다
    Stage("expshare", "Get the Exp. Share from Mr. Stone (Rustboro City)", _f("exp_share"), ("RustboroCity_DevonCorp_3F",),
          "go_to person at x=17, y=5 (Mr. Stone, the president) and press A to get the EXP. SHARE."),
    Stage("groudon", "Stop Maxie in the Magma Hideout", _f("groudon"), ("MagmaHideout_4F",), "go_to Maxie and beat him.", 39),
    Stage("harbor", "Meet Captain Stern in Slateport Harbor", _f("harbor"), ("SlateportCity_Harbor",),
          "go in from the city after the interview scene in front of the harbor and watch Team Aqua steal the submarine."),
    Stage("submarine", "Chase Team Aqua (Aqua Hideout, Lilycove City)", _f("submarine"), ("AquaHideout_B2F",), "go_to Team Aqua member at x=23, y=19 (Matt) and press A to battle.", 34),
    Stage("tate", "Beat Tate and Liza (Mossdeep City)", _badge("Mind"), ("MossdeepCity_Gym",),
          "ride the arrow panels to Tate and Liza. It is a double battle against Psychic types: Water, Dark, Ghost and Grass moves are strong.", 42),
    Stage("space", "Defend the Space Center", _space_done, ("MossdeepCity_SpaceCenter_2F",), "beat the three Team Magma members (answer YES), then go_to Steven and press A to battle at his side.", 44),
    Stage("dive", "Get HM08 Dive from Steven", _f("hm_dive"), ("MossdeepCity_StevensHouse",), "go_to Steven and press A to get HM08 DIVE."),
    Stage("kyogre", "Stop Archie in the Seafloor Cavern", _f("kyogre"), ("SeafloorCavern_Room9",), "go_to Archie and beat him.", 43),
    Stage("origin", "Find Wallace in the Cave of Origin", _v("sootopolis", 3), ("CaveOfOrigin_B1F",), "go_to Wallace, press A and answer SKY PILLAR."),
    Stage("rayquaza", "Wake Rayquaza at the top of the Sky Pillar", _v("sootopolis", 5), ("SkyPillar_Top",), "walk up to Rayquaza."),
    Stage("waterfall", "Get HM07 Waterfall from Wallace (Sootopolis City)", _f("hm_waterfall"), ("SootopolisCity",), "go_to Wallace and press A."),
    Stage("juan", "Beat Juan (Sootopolis City)", _badge("Rain"), ("SootopolisCity_Gym_1F",),
          "step on every ice tile once to open the stairs, then go_to Juan. He uses Water types: Electric and Grass moves are strong.", 46),
    Stage("league", "Beat the Elite Four and Champion Wallace", lambda st: bool(getattr(st, "game_clear", False)),
          ("EverGrandeCity_ChampionsRoom",), "go_to Wallace and press A for the last battle.", 58),
]

# 비전머신: 기술 번호와 밖에서 쓸 때 필요한 배지 (pret party_menu.c / field_effect scripts)
HM = {"cut": (15, "Stone"), "smash": (249, "Dynamo"), "strength": (70, "Heat"), "surf": (57, "Balance"), "dive": (291, "Mind"),
      "waterfall": (127, "Rain")}


def caps(st) -> list[str]:
    known = {mv.id for m in st.party for mv in m.moves}
    return [c for c, (move, badge) in HM.items() if move in known and badge in st.badges] + ["goggles"] * bool((getattr(st, "story", None) or {}).get("goggles"))


def clearable(st) -> tuple:
    """지금 치울 수 있는 것의 이름 (GFX_NAMES)"""
    have = caps(st)
    return tuple(GFX_NAMES[g] for cap, g in (("cut", 82), ("smash", 86)) if cap in have)


def current(st) -> tuple[int, Stage | None]:
    """아직 안 끝난 첫 단계. 다 끝났으면 (len, None). 두 번 진 관장 (나무돌이 팀은 처음부터) 은 LATER 의 단계들 뒤로 미룬다"""
    i, stage = next(((i, s) for i, s in enumerate(STAGES) if not s.done(st)), (len(STAGES), None))
    if stage is not None and stage.key in LATER and (_lost(stage) >= 2 or _put_off()):
        return next(((k, s) for k, s in enumerate(STAGES) if s.key in LATER[stage.key] and not s.done(st)), (i, stage))
    return i, stage


# 피드백 01:20 (game1): 은송에게 세 번 져 약도 돈도 떨어졌다 (약 없이 36/36/35 면 38%). 여섯째 배지는 항구까지의 이야기에 쓰지 않으니 (pret 의 스크립트에서
# FLAG_BADGE06_GET 을 막는 데 쓰는 곳이 없다) 송화산과 아지트를 먼저 하며 레벨과 돈을 번다. 항구에서 바닷가 도시로 걸어가는 길이 검방울시티를 지난다
LATER = {"winona": ("orb", "expshare", "groudon", "harbor")}


def _put_off() -> bool:
    """처음부터 미루는 팀: 나무돌이 팀. 피드백 1/2 16:14 (game1): 2회차에는 비행 타입에게 약한 이 팀이 은송 앞에서 5시간 (20:21 ~ 25:35) 을 훈련하고 지다가
    결국 미뤘다. 실제처럼 오래 내다본 모의전: 30 + 33 + 30 25%, 키우는 기준 (32 + 34 + 34) 50%, 아지트를 다녀온 36 + 37 + 37 88%"""
    return entry_plan.small() and entry_plan.team_no() == 1


def _lost(stage: Stage) -> int:
    """이 관장에게 진 횟수 (제자에게 진 것은 빼고)"""
    from .guide import GYM_LOSSES
    return GYM_LOSSES.get(stage.at[0], 0) - GYM_LOSSES.get(stage.at[0] + entry_plan.PUPIL_LOSS, 0)


_HAND = ("dive", "emerge", "ride", "hole")          # Nearby 목록의 출구가 아닌 것


_SPOTS = ("dive", "emerge", "hole")


def sea_spots(here: str, reach, at: tuple = ()) -> set | None:
    """다이빙하거나 올라올 수 있는 자리, 밟으면 떨어지는 금 간 바닥 중 지금 닿는 곳 (다른 금 간 바닥을 밟고 가야 하는 것은 뺀다).
    피드백 15:17 (game3 STUCK, 127번수로 바닷속): 골짜기가 벽으로 갈라져 있는데 모두 닿는 것으로 보고, 갈 수 없는 자리에서 올라오라고 했다"""
    if reach is None:
        return None
    exits = [e for e in world.world().get(here, ([], {}))[0] if e.how in _SPOTS and (e.x, e.y) in reach]
    holes = {(e.x, e.y) for e in exits if e.how == "hole"}

    def clean(xy: tuple) -> bool:
        x, y = at or xy
        for d in reach[xy][:-1]:
            dx, dy = STEP.get(d.rpartition("_")[2], (0, 0))
            x, y = x + dx, y + dy
            if (x, y) in holes:
                return False
        return True
    return {(e.x, e.y) for e in exits if e.how != "hole" or clean((e.x, e.y))}


def _open_exits(st) -> dict | None:
    """지금 걸어서 닿는 출구들. 하나도 안 보이면 (사람이 막았거나 목록을 못 읽음) None = 모두 가능하다고 본다"""
    from .guide import _edge_open, _exit_open
    exits = world.world().get(st.map_name, ([], {}))[0]
    names = {"UP": "NORTH", "DOWN": "SOUTH", "LEFT": "WEST", "RIGHT": "EAST"}
    out = {(e.x, e.y): 0 for e in exits if not e.how.startswith(("edge", *_HAND)) and _exit_open(st, e.x, e.y)
           or e.how.startswith("edge") and _edge_open(st, names[e.how[5:]])}
    if (spots := getattr(st, "puzzle", {}).get("edges")) is not None:      # 여러 갈래 가장자리는 실제로 닿는 칸만
        out = {xy: d for xy, d in out.items() if xy in spots or xy not in {(e.x, e.y) for e in world.forked(st.map_name)}}
    sea = getattr(st, "puzzle", {}).get("sea")
    if not out and not sea:
        return None
    return {**out, **{(e.x, e.y): 0 for e in exits if e.how.startswith(_HAND)
                      and (sea is None or e.how not in _SPOTS or (e.x, e.y) in sea)}}


# 배와 케이블카는 이야기가 거기까지 가야 탈 수 있다 (pret: 브리니는 데봉 사장을 만난 뒤에야 집에 있고, 잿빛시티 행은 편지를 전한 뒤,
# 케이블카 길은 유성폭포 장면 뒤에 마그마단이 비켜 준다)
RIDE_NEEDS = {"DEWFORD": "pokenav", "PETALBURG": "pokenav", "SLATEPORT": "letter", "CABLE CAR": "meteor"}


# 불꽃샛길을 나와 113번도로로 가는 길 (111번도로 북쪽, 문 26,18) 의 할머니: YES 면 공짜로 모두 회복한다 (pret scripts.inc: 조건 없음)
REST = "Route111_OldLadysRestStop"
BED = "Route119_WeatherInstitute_1F"      # 침대 (0~1, 2~3) 를 조사하면 공짜로 모두 회복한다 (pret scripts.inc: 조건 없음)


# 사람이 문 바로 앞을 막은 출구: (지금 맵, 갈 맵) -> (비켜 선 플래그, 할 일). 피드백 18:37~19:56 (game1/2 STUCK): X 도구를 사러 간 두 판이
# 백화점 문 (27,6) 앞에 선 라이벌에게 막혀 90분 동안 같은 go_to 만 했다 (pret LilycoveCity_EventScript_Rival: 이겨야 날아간다)
GUARDED = {("LilycoveCity", "LilycoveCity_DepartmentStore_1F"):
           ("store_rival", "your rival stands in front of the door: go_to your rival at x=27, y=7 and press A, say YES and win the battle.")}


def way(st, goals, rides: bool = True, skip=lambda e: False) -> str:
    """목표 맵으로 가는 다음 한 걸음. 기술이 없어서 못 가면 무엇이 필요한지. rides=False: 배는 타지 않는다"""
    shut = shut_now(st, rides, skip)
    have, seen = caps(st), _open_exits(st)
    for exits in (seen, None) if seen is not None else (None,):
        r = world.route(st.map_name, goals, have, exits, shut=shut)
        if r:
            gone, what = GUARDED.get((st.map_name, r[0].to), ("", ""))
            if gone and st.story.get(gone) is False:
                return what
            return world.line(r[0], st.map_name) + (f" (on the way to {r[-1].to})" if len(r) > 1 else "")
    if world.route(st.map_name, goals, world.CAPS, shut=shut):
        need = next((c for c in HM if c not in have and world.route(st.map_name, goals, [*have, c], shut=shut)), "")
        return f"the way to {next(iter(goals))} needs {need.upper() or 'more HM moves'}: teach it with the learn tool first."
    return ""


# 벽으로 나뉜 맵에서 보스가 있는 방: 그 방에만 있는 출구. 피드백 12:08 (game1/4 STUCK): 아지트 지하 2층은 방이 다섯이고 이동 바닥으로만
# 이어지는데, 첫 방에서 '간부에게 가라' 고만 해서 40번을 불렀다
ROOM = {"submarine": ("AquaHideout_B2F", (32, 20))}


def _room_way(st, stage) -> str:
    """그 방까지 가는 다음 한 걸음. 이미 그 방이면 할 일"""
    name, spot = ROOM[stage.key]
    last = next(e for e in world.world()[name][0] if (e.x, e.y) == spot)
    seen = _open_exits(st)
    for exits in (seen,) if st.map_name == name else (seen, None):
        if r := world.trip(st.map_name, name, caps(st), exits, shut=shut_now(st), last=last):
            path = r[1]
            if path[0] == last:
                return stage.here
            return world.line(path[0], st.map_name) + f" (on the way to {name})"
    return ""


def shut_now(st, rides: bool = True, skip=lambda e: False) -> Callable:
    """지금 이야기에서는 아직 못 쓰는 출구인지 묻는 함수"""
    def shut(e) -> bool:
        if skip(e):
            return True
        # 피드백 15:24 (game2 STUCK): 굴뚝산에서 다치자 울퉁불퉁 산길로 내려가라고 했는데, 마그마단이 떠날 때까지는 아쿠아단과 마그마단이
        # (19~22,39) 한 줄을 막고 서 있다 (pret map.json) -> 그동안은 케이블카로만 오르내린다
        if (e.to, e.land_y) in (("JaggedPass", 5), ("MtChimney", 41)):
            return not st.story.get("chimney")
        # 피드백 15:59 (game1/4 STUCK): 다치자 검방울시티 센터로 가라고 했는데, 날씨연구소를 되찾기 전에는 아쿠아단이 그 앞 다리
        # (13,33) (13,34) 를 막고 서 있다 (pret map.json) -> 연구소 문만 드나들었다
        if e.to == "FortreeCity" and not st.story.get("castform"):
            return True
        need = next((f for k, f in RIDE_NEEDS.items() if e.how.startswith("ride: talk") and k in e.how), "")
        down = "CABLE CAR" in e.how and (not st.story.get("chimney") or st.map_name.startswith("MtChimney"))      # 회복하러 내려갈 때
        return bool(need) and not ((rides or down) and st.story.get(need))
    return shut


FLY_SAVES = 80           # 날면 이만큼 (걸음) 넘게 줄어들 때만 난다: 메뉴와 지도를 여닫는 시간


def heading(st) -> set:
    """지금 안내가 끝내 가려는 맵들. 이 자리에서 싸우거나 잡는 중이면 비어 있다"""
    stage = current(st)[1]
    line = now_line(stage.key, st) if stage else ""
    if "Use go_to" in line:                       # entry_plan 의 사냥과 훈련: 이 풀숲을 도는 중
        return set()
    if line.startswith("your team is hurt"):
        return set(_centers()) - {BED, REST}
    found = re.search(r"on the way to (\w+)\)", line) or re.search(r"go_to (\w+)", line)
    return {found[1]} if found and found[1] in world.world() else set()


# 이름에 '_' 가 있어도 하늘이 보여서 날 수 있는 곳 (pret map.json MAP_TYPE_ROUTE)
OUTDOORS = ("SkyPillar_Top", "SkyPillar_Outside")


def flies(st) -> bool:
    """공중날기를 쓸 수 있는 팀인지"""
    return "Feather" in st.badges and any(mv.id == 19 for m in st.party for mv in m.moves)


def fly_to(st) -> str:
    """걸어가는 것보다 훨씬 빠른, 가 본 마을. 없으면 ''. 피드백 08:21 (game4): 공중날기를 아는 파비코가 있는데 송화산에서 굴뚝산까지 걸어갔다.
    내리는 곳은 포켓몬센터 앞이라, 센터 문에서 나온 것과 같은 자리에서 길을 잰다"""
    if "_" in st.map_name and st.map_name not in OUTDOORS or "Feather" not in st.badges or not (goals := heading(st)):
        return ""
    have, shut = caps(st), shut_now(st)
    steps = lambda here, to, exits=None: (world.trip(here, to, have, exits, shut=shut) or (9999,))[0]
    towns = [k[4:] for k, seen in st.story.items() if k.startswith("map_") and seen and f"{k[4:]}_PokemonCenter_1F" in world.world()]
    stage = current(st)[1]
    # 회복하러 갈 때는 어느 센터든 같으니, 다음 목적지에 가까운 마을로
    lands = lambda t: LEAGUE_HALL if t == "EverGrandeCity" and st.story.get("league_seen") else f"{t}_PokemonCenter_1F"
    ways = [(steps(c := lands(t), goals), steps(c, set(stage.at)), t) for t in towns]
    best = min(ways, default=(9999, 0, ""))
    return best[2] if best[0] + FLY_SAVES < steps(st.map_name, goals, _open_exits(st)) and best[2] != st.map_name else ""


CROSSED = "victory road again"          # entry_plan.HUNTS 의 칸: 남쪽으로 다시 날아간 횟수


def cross_again(st) -> bool:
    """리그 쪽에 있는 덜 큰 팀이 챔피언로드의 남쪽으로 날아가 한 번 더 지나올지. 트레이너 한 명에 상금 $2050 과 야생 다섯 마리 몫의 경험치인데,
    리그 쪽에서는 걸어서 만날 수 없다. 피드백 20:35 (game4): 트레이너를 찾아가기 전 버전으로 지나와 열셋이 그대로 남았고, 약값이 모자라 권수에게 졌다"""
    here = st.map_name
    if not st.story.get("league_seen") or st.story.get("vr_left", 0) < trainers_emerald.AGAIN or entry_plan.HUNTS.get(CROSSED, 0) >= 2:
        return False
    if here == "VictoryRoad_1F":
        exits = _open_exits(st) or {}
        side = (39, 5) in exits and (15, 40) not in exits
    else:
        side = here == LEAGUE_HALL or here == "EverGrandeCity" and st.y < LEAGUE_SOUTH
    return side and flies(st) and bool(entry_plan.low(st, "league"))


def boulder_way(st, floor: tuple, at: tuple) -> list | None:
    """괴력 바위를 밀어야 열리는 길이 더 가까우면 그 밀기 순서 [(설 칸, 방향), ...]. 밀 것이 없으면 None.
    마그마단 아지트 1층: 바위 세 개가 입구를 막아, 걸어서 닿는 출구는 들어온 문뿐이라 밖으로 나가라고 안내했다"""
    from .boulders_hoenn import solve
    grid, blocked, boulders, z = floor
    goals = heading(st)
    if not boulders or not goals or "strength" not in caps(st) or st.map_name in goals:
        return None
    have, shut, seen = caps(st), shut_now(st), _open_exits(st) or {}
    steps = lambda exits: (world.trip(st.map_name, goals, have, exits, shut=shut) or (9999,))[0]
    # 지금 닿는 출구로 나갔다가 이 맵으로 되돌아오는 길은 길이 아니다
    walk = world.trip(st.map_name, goals, have, seen, shut=shut)
    now = walk[0] if walk and all(e.to != st.map_name for e in walk[1]) else 9999
    closed = [(steps({(e.x, e.y): 0}), (e.x, e.y)) for e in world.world()[st.map_name][0] if (e.x, e.y) not in seen]
    for cost, door in sorted(closed):
        if cost + 20 >= now:
            break
        if pushes := solve(grid, at, boulders, {door}, blocked - {door}, z):
            return pushes
    return None


HEALS = ("HYPER POTION", "SUPER POTION", "POTION")          # 센 것부터 (값에 비해 많이 차는 것만)


LEAGUE_SOUTH = 38          # 그랜드시티에서 이보다 위는 리그 건물 앞, 아래는 챔피언로드 남쪽의 센터 (둘은 동굴로만 이어진다)
LEAGUE_HALL = "EverGrandeCity_PokemonLeague_1F"          # 간호사와 상점이 있고, 여기서 시작하면 이기거나 질 때까지 못 나온다
# 방 -> (이름, 이긴 플래그, 도움말). 마지막 방은 들어서면 저절로 시작한다 (pret EverGrandeCity_ChampionsRoom OnFrame)
LEAGUE_ROOMS = {
    "EverGrandeCity_SidneysRoom": ("Sidney", "e4_sidney", "He uses Dark types: Fighting moves are strong."),
    "EverGrandeCity_PhoebesRoom": ("Phoebe", "e4_phoebe", "She uses Ghost types: Dark moves are strong, Normal and Fighting moves do nothing."),
    "EverGrandeCity_GlaciasRoom": ("Glacia", "e4_glacia", "She uses Ice types: Fire, Fighting, Rock and Steel moves are strong."),
    "EverGrandeCity_DrakesRoom": ("Drake", "e4_drake", "He uses Dragon types: Ice and Dragon moves are strong."),
}


def _league_line(st) -> str:
    """리그 건물과 사천왕의 방에서 할 일. 가는 길이면 ''"""
    here = st.map_name
    if here in LEAGUE_ROOMS and not st.story.get(LEAGUE_ROOMS[here][1]):
        who, _flag, tip = LEAGUE_ROOMS[here]
        return f"go_to {who} and press A to battle. {tip}"
    if here != LEAGUE_HALL:
        return ""
    ours = [m for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT] or st.party
    from .gamedata import MOVES
    if any(m.hp < m.max_hp or m.status or any(mv.power and mv.pp < MOVES[mv.id][4] for mv in m.moves if mv.id in MOVES) for m in ours):
        return "go_to Nurse, press A and heal: there is no Pokemon Center between the five battles ahead."
    if line := _shop_line(st):
        return line
    if not st.story.get("e4_open") and not entry_plan.drill(st, "league"):              # 처음에는 문 앞 (9,2) (10,2) 에 서 있다가, 말을 걸면 비킨다
        return "go_to person at x=9, y=2 (the guard at the door) and press A: he checks your eight badges and lets you in."
    return ""


def shop(st) -> tuple[str, int] | None:
    """이 마을 상점에서 살 (물건, 개수). 엔트리를 잡을 공 먼저, 그다음 회복약. 돈 $300 은 남긴다"""
    from .advisor import BALLS, PRICES, bag_count
    from .guide import MART_GAVE_UP
    here = st.map_name
    mart = here if here in MART_ITEMS else f"{here}_Mart"
    if mart not in MART_ITEMS or mart in MART_GAVE_UP or not _f("pokedex")(st):
        return None
    if mart == LEAGUE_HALL:                      # 가진 돈을 기력의조각과 고급상처약에 나눈다 (지면 돈의 절반을 잃으니 남기지 않는다)
        from .guide import league_shop
        return None if raisers_emerald.line(st, way) or thrift_emerald.herb_trip(st) else league_shop(st, mart)          # 다른 마을에서 살 것이 있으면 그 돈은 남긴다
    if thrift_emerald.on(st):                    # 돈은 ENERGY ROOT 와 X 도구에만 쓴다 (나머지는 리그 건물에서)
        if mart == thrift_emerald.HERBS:
            return (thrift_emerald.ROOT, n) if (n := thrift_emerald.roots(st)) else None
        return next(((item, n) for item, n in raisers_emerald.wanted(st).items() if item in MART_ITEMS[mart]), None)
    stock, money = [*mart_items(st, mart), *MART_SECOND.get(mart, ([], ""))[0]], st.money - 300
    if spares_emerald.gym_sale(st):              # 같은 점원에게 먼저 판다 (agent_items._sell_spare)
        money += spares_emerald.worth(st)
    left = len([f for f in (*entry_plan.missing(st), *entry_plan.helpers_missing(st))])
    want = []
    if entry_plan.WANT and left and (n := bag_count(st, BALLS)) < 2 * left:
        want.append((next((b for b in ("POKE BALL", "GREAT BALL") if b in stock), ""), 4 * left - n))
    # 피드백(game4, 110번도로 라이벌): 고급상처약 3개를 다 쓰고 지면서 $7242 의 절반을 잃었다 -> 돈이 있으면 약으로 바꿔 둔다
    goal = 5 if st.money < 4000 else 8
    # 관장이 있는 마을에서는 가득 채운다. 모의전 (종길, 늪짱이 Lv35 팀): 약 3개 79%, 6개 98%
    stage = current(st)[1]
    boss_town = stage is not None and stage.key in entry_plan.FLOORS and stage.at[0].split("_")[0] == here.split("_")[0]
    if boss_town and stage.key in ("flannery", "norman") and st.money >= 4000:               # 모의전: 민지 (game1) 8개 90%, 12개 97%. 종길 (game3) 91%, 97%
        goal = 12
    # 마그마단 아지트의 훈련: 한 번 다녀오는 데 게임 시간 30분이라 약을 넉넉히 들고 간다 (agent_items._far_drill)
    if stage is not None and stage.key == "groudon" and here.startswith("LavaridgeTown") and st.money >= 20000 and entry_plan.drill(st, "groudon"):
        goal = 20
    if stage is not None and stage.key == "tate" and st.money >= 20000 and entry_plan.drill(st, "tate"):         # 트레이너들을 찾아다니는 훈련 (_stock_line)
        goal = min(20, st.money // 2000)
    # 아단부터는 우리 HP 가 150 안팎, 한 대가 70~100: 50씩 차는 약은 한 턴도 못 번다 (모의전: SUPER 5개 58%, HYPER 8개 82%) -> 센 약만 센다.
    # 개수는 16개: 하늘기둥에서 다섯 레벨을 더 키우는 것보다 많이 이기고 (entry_emerald.FLOORS_FOR), 남는 것은 사천왕에게 쓴다
    if stage is not None and stage.key == "juan" and st.money >= 20000:
        goal = min(16, st.money // 2000)
    if mart in RESTOCKED and "SUPER POTION" not in stock:        # POTION 뿐이면 숲을 지날 만큼만: 나머지 돈은 금탄시티의 SUPER POTION 에 쓴다
        goal = 2
    # 챔피언로드: 리그 상점에서 살 약을 들어가기 전에 산다 (cave_line)
    if before_cave(st) and st.money >= CAVE_MONEY:
        goal = min(CAVE_HEALS, st.money // 1500)
    # 은송: 센 약을 세어 산다. 모의전: 게임1 고급상처약 12개 14%, HYPER 10개 62%. 게임3 고급상처약 8개 84%, HYPER 10개 93%
    strong = boss_town and stage.key == "winona" and st.money >= 12000
    if strong:
        goal = min(16 if entry_plan.team_no() == 1 else 10, st.money // 1500)
    heals = HEALS[:1] if strong or stage is not None and stage.key in ("juan", "league") and HEALS[0] in stock and st.money >= 12000 else HEALS
    rival = stage is not None and stage.key == "rival110" and here.startswith("SlateportCity")      # 20 씩 차는 POTION 은 세지 않는다
    if rival:
        heals = tuple(h for h in HEALS if h != "POTION")
    if (n := bag_count(st, heals)) < goal * (1 if boss_town or rival else 0.6):
        want.append((next((h for h in heals if h in stock and PRICES[h] * 2 <= money), ""), goal - n))
    want += [(item, n) for item, n in raisers_emerald.wanted(st).items() if item in stock]
    for item, n in want:
        if item and (n := min(n, money // PRICES[item])) > 0:
            return item, n
    return None


def _stock_line(st) -> str:
    """풍과 란 전 훈련: 약이 떨어졌으면 바닷가 도시의 백화점 2층부터. 피드백 02:35 (game4): $42017 을 들고 약은 0개라, 배틀 두세 번마다 센터로 돌아갔다"""
    from .advisor import bag_count
    from .guide import MART_GAVE_UP
    stage, store = current(st)[1], "LilycoveCity_DepartmentStore_2F"
    if (stage is None or stage.key != "tate" or not st.map_name.startswith("LilycoveCity") or st.map_name == store or store in MART_GAVE_UP
            or st.money < 20000 or bag_count(st, HEALS[:2]) >= 6 or not entry_plan.drill(st, "tate")):
        return ""
    road = way(st, {store})
    return "" if not road or " needs " in road else f"buy potions for the training: {road}"


CAVE_HEALS, CAVE_LOW, CAVE_MONEY = 30, 8, 15000


def before_cave(st) -> bool:
    """배지 여덟 개를 모았고 리그 건물에는 아직 못 가 본 팀인지"""
    stage = current(st)[1]
    return stage is not None and stage.key == "league" and not st.story.get("league_seen")


def cave_line(st) -> str:
    """챔피언로드를 지나기 전에 센 약을 채우러 가는 길. 피드백 17:46 (game1, game3): 돈 $87618 을 든 채 약이 떨어져 전멸해 절반을 잃었고, 약 11개로
    민진에게 가서 졌다. game4 는 HP 7 로 빠져나왔다. 리그 상점에서 쓸 돈이니 먼저 사도 손해가 없다. 걸으면 멀어서 나는 팀만"""
    from .advisor import bag_count
    from .guide import MART_GAVE_UP
    here = st.map_name
    if (not before_cave(st) or not flies(st) or st.money < CAVE_MONEY or bag_count(st, HEALS[:1]) >= CAVE_LOW
            or here.startswith("VictoryRoad_B")):
        return ""
    if here in ("VictoryRoad_1F", "EverGrandeCity"):           # 리그 쪽으로 이미 빠져나왔으면 리그 상점이 더 가깝다
        road = world.trip(here, LEAGUE_HALL, caps(st), _open_exits(st), shut=shut_now(st))
        if road and not any(e.to == "VictoryRoad_B1F" for e in road[1]):
            return ""
    marts = {m for m in ("SootopolisCity_Mart", "MossdeepCity_Mart", "LilycoveCity_DepartmentStore_2F")} - MART_GAVE_UP
    road = way(st, marts) if marts else ""
    return f"buy strong potions before Victory Road: {road}" if road and " needs " not in road else ""


def _shop_line(st) -> str:
    if not (plan := shop(st)):
        return ""
    buy = f"use buy with item {plan[0]} and quantity {plan[1]}"
    return f"{buy}, then go on." if st.map_name in MART_ITEMS else f"go_to {st.map_name}_Mart first and {buy}."


def opening(st) -> str:
    """스타팅을 받기 전, 집과 옆집에서 할 일 (pret LittlerootTown/scripts.inc 의 상태 설명). 다 했으면 ''"""
    s, here = st.story, st.map_name
    ours, theirs, ball = ("Mays", "Brendans", 3) if s.get("girl") else ("Brendans", "Mays", 5)
    home, next_door, intro = f"LittlerootTown_{ours}House", f"LittlerootTown_{theirs}House_2F", s.get("intro", 0)
    if here == "InsideOfTruck":
        return "walk RIGHT 3 steps to get out of the truck."
    if intro in (1, 2, 3):
        return "press A to listen to Mom."
    if intro in (4, 5):
        return "set the clock on the wall of your room." if here.endswith("2F") else "your clock has to be set: " + way(st, {f"{home}_2F"})
    if intro == 6:
        return "press A to watch TV with Mom." if here.endswith("1F") else "Mom is calling: " + way(st, {f"{home}_1F"})
    if intro >= 7 and s.get("met_rival", 0) < 3 and not s.get("town"):
        return (f"go_to Poke Ball at x={ball}, y=4 and press A: your rival comes in." if here == next_door
                else "meet your rival next door: " + way(st, {next_door}))
    return ""


# 관장 앞으로 보는 맵 (그 마을 말고도). 문밖에서도 같은 답이어야 회복하러 나왔다가 바로 되돌아가지 않는다
# 피드백 18:50 (game2 STUCK): 영치코의 두번치기 3 으로 110번도로에서는 '회복하러', 잿빛시티에 들어서면 '도로로' 가 나와 16번 오갔다
AROUND = {"groudon": ("JaggedPass", "Route112", "LavaridgeTown"), "rival110": ("SlateportCity",), "rayquaza": ("Route131", "PacifidlogTown")}


def tired(st, stage) -> bool:
    """관장 앞인데 가장 센 포켓몬의 주력기들 PP 가 1/3 아래. 피드백 09:18 (game2): 불꽃세례 0 으로 노우즈패스를 쪼기 (1씩) 로만 때렸다
    피드백 10:58 (game2 STUCK): 오버히트 0 이면 불꽃펀치가 10 남아도 아지트 안에서만 '회복하러' 가 켜져, 문을 16번 드나들었다
    -> 자기 타입이고 절반 넘게 센 기술의 PP 를 합쳐서 보고, 문밖 (AROUND) 에서도 똑같이 본다"""
    from .advisor import types_of
    from .gamedata import MOVES
    places = (stage.at[0].split("_")[0], *AROUND.get(stage.key, ()))
    if stage.key not in entry_plan.FLOORS or stage.key == "league" or st.map_name.split("_")[0] not in places:
        return False
    if stage.key == "rayquaza" and not entry_plan.drill(st, stage.key):          # 다 키웠으면 꼭대기까지 야생을 피해 올라간다
        return False
    top = max((m for m in st.party if m.hp > 0), key=lambda m: m.level, default=None)
    hits = [mv for mv in (top.moves if top else []) if mv.power and mv.id in MOVES]
    force = lambda mv: mv.power * (1.5 if mv.type in types_of(top) else 1)
    best = max(hits, key=force, default=None)
    main = [mv for mv in hits if mv is best or mv.type in types_of(top) and force(mv) * 2 >= force(best)]
    return best is not None and sum(mv.pp for mv in main) * 3 < sum(MOVES[mv.id][4] for mv in main)


def scratched(st, stage) -> bool:
    """관장이 있는 마을에서는 키우는 포켓몬을 가득 채우고 들어간다. 피드백(game3): 57/67 과 32/45 로 철구에게 갔다가 졌다"""
    from .gamedata import MOVES
    if stage.key == "rival110":            # 여기서 훈련하니 조금 다칠 때마다 돌아가지 않는다
        # 피드백 19:02 (game3): 훈련이 끝나자마자 가보리의 공격 기술 PP 가 거의 0 인 채로 라이벌에게 갔다 -> 훈련을 마치면 바로 아래의
        # 센터부터 (y 85 위로 올라간 뒤에는 돌아가지 않는다)
        near = st.map_name.startswith("SlateportCity") or st.map_name == "Route110" and st.y >= 85
        # 피드백 1/2 01:05 (game1): 가는 길의 트레이너에게 나무돌이와 마크탕이 둘 다 마비된 채로 라이벌에게 가서 97% 가 24% 가 됐다
        # -> 그 위에서도 라이벌 (y 56) 전이면 상태 이상이거나 HP 가 60% 아래일 때는 돌아가 낫는다 (이긴 트레이너는 다시 안 싸운다)
        if st.map_name == "Route110" and 56 < st.y < 85:
            return any(m.hp < m.max_hp * 0.6 or m.status for m in st.party
                       if entry_plan.floor_of(m, "rival110") and entry_plan.line_of(m.species_id) in entry_plan.WANT)
        return near and not entry_plan.drill(st, "rival110") and any(
            m.hp < m.max_hp * 0.8 or m.status or sum(mv.pp for mv in hits) * 2 < sum(MOVES[mv.id][4] for mv in hits)
            for m in st.party if entry_plan.floor_of(m, "rival110") and entry_plan.line_of(m.species_id) in entry_plan.WANT
            for hits in [[mv for mv in m.moves if mv.power and mv.id in MOVES]])
    if stage.key == "rival103":            # 피드백 17:20: 게임1, 2 가 HP 16/21 로 첫 라이벌에게 갔다가 상대 HP 2 를 남기고 졌다 (한 번 지면 $1500 과 게임 시간 5분)
        least = {"Route103": 0.8, "OldaleTown": 0.95, "OldaleTown_PokemonCenter_1F": 0.95}.get(st.map_name, 0)
        return any(m.hp < m.max_hp * least for m in st.party)
    # 피드백 20:39 (game1): 하리뭉 83/111 과 나무돌이가 둘 다 마비된 채 보라시티를 떠나, 가보리 1/55 가 되도록 폭풍마을까지 걸었다
    # -> 센터가 있는 마을을 지날 때, 키우는 포켓몬이 상태이상이거나 80% 아래면 들렀다 간다 (들판에서는 돌아가지 않는다)
    if f"{st.map_name.split('_')[0]}_PokemonCenter_1F" in _centers() and st.map_name.split("_", 1)[1:] in ([], ["PokemonCenter_1F"]) and any(
            m.status or m.hp < m.max_hp * 0.8 for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT):
        return True
    town, inside = stage.at[0].split("_")[0], st.map_name == stage.at[0] and stage.key in ("roxanne", "brawly", "wattson")
    return (stage.key in entry_plan.FLOORS and stage.key != "league" and (inside or st.map_name in (town, f"{town}_PokemonCenter_1F"))      # 센터 안도: 피드백(game2) 들어가면 안 다친 것이 돼 드나들기만 했다
            and any(m.hp < m.max_hp * 0.9 for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT))


@lru_cache(maxsize=256)
def _center_steps(here: str, have: tuple) -> int:
    """포켓몬센터까지 지나갈 출구 수 (배와 케이블카는 빼고). 길이 없으면 99"""
    r = world.route(here, _centers(), have, None, shut=lambda e: e.how.startswith("ride: talk"))
    return 99 if r is None else len(r)


@lru_cache(maxsize=1)
def _centers() -> frozenset:
    """공짜로 모두 회복하는 곳"""
    return frozenset({BED, REST, LEAGUE_HALL} | {m for m in world.world() if m.endswith("_PokemonCenter_1F")})


NEAR_STEPS = 40


def far_from_center(st) -> bool:
    """피드백(game4): 성호에게 가다가 바위동굴 깊은 곳에서 가보리가 28/41 이라고 밖으로 나가기를 두 번 했다 (늪짱이는 63/63).
    센터가 출구 셋 이상 떨어져 있으면 조금 다친 것으로는 돌아가지 않고, 상처약을 쓰며 간다"""
    if puzzles_emerald.in_springs(st) or _center_steps(st.map_name, have := tuple(caps(st))) > 2:
        return True
    # 사천왕 전의 훈련 줄은 리그 간호사까지 36~45걸음이라, 줄의 어느 쪽 끝에 서 있느냐로 갈렸다 -> 많이 다쳤을 때 (worn) 만 다녀온다
    if st.map_name.startswith("VictoryRoad") and _drilling(st):
        return True
    # 피드백 16:07 (game1): 127번수로 서쪽 끝에서 하리뭉이 121/182 라고, 하늘기둥으로 가다 말고 센터까지 되돌아갔다 (출구는 둘뿐이지만
    # 120걸음) -> 지금 자리에서 걸음 수로도 본다
    doors = _open_exits(st) or {(e.x, e.y): 0 for e in world.world().get(st.map_name, ([], {}))[0]}
    here = {xy: abs(xy[0] - getattr(st, "x", 0)) + abs(xy[1] - getattr(st, "y", 0)) for xy in doors}
    trip = world.trip(st.map_name, _centers(), have, here, shut=lambda e: e.how.startswith("ride: talk"))
    return trip is not None and trip[0] > NEAR_STEPS


def _drilling(st) -> bool:
    stage = current(st)[1]
    return stage is not None and bool(entry_plan.drill(st, stage.key))


def worn(st) -> bool:
    """멀어도 돌아갈 만큼 다쳤는지: 키우는 포켓몬이 35% 아래, 또는 가장 센 포켓몬이 절반 아래. 길 여는 도우미는 보지 않는다"""
    ours = [m for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT] or st.party
    top = max(st.party, key=lambda m: m.level)
    weak = sum(m.hp < m.max_hp * 0.35 for m in ours)
    # 피드백 11:38 (game2/3): 마적까지 네 층인데 뒤의 한 마리가 쓰러질 때마다 마을로 되돌아가 세 번을 다시 올라왔다
    # -> 훈련이 끝난 뒤 아지트 안에서는 가장 센 포켓몬이 멀쩡하면 한 마리쯤 쓰러져도 간다
    # 해저동굴과 하늘기둥도: 센터까지 출구가 열 개 안팎이다
    spare = 1 if st.map_name.startswith(("MagmaHideout", "SeafloorCavern", "SkyPillar")) and not _drilling(st) else 0
    # 피드백 19:53 (game4): 막 잡은 파비코 18 이 쓰러졌다고 굴뚝산으로 가다 말고 폭풍마을까지 되돌아갔다 (늪짱이 29 와 가보리 23 은 멀쩡)
    # -> 가장 센 포켓몬이 70% 넘고 하나 더 싸울 수 있으면, 아홉 레벨 넘게 뒤처진 한 마리는 쓰러져도 간다. 관장이 있는 마을에서는 scratched 가 채운다
    if top.hp >= top.max_hp * 0.7 and sum(m.hp >= m.max_hp * 0.5 for m in ours) >= 2 \
            and all(m.level <= top.level - 9 for m in ours if m.hp < m.max_hp * 0.35) and not _drilling(st) and not st.map_name.startswith(("VictoryRoad", "EverGrande")):
        spare = 1
    return top.hp < top.max_hp * 0.5 or weak > spare


# 밟아야 장면이 시작되는 칸 (pret map.json coord_events): 단계 -> (맵, 칸들). go_to 로 부를 이름이 없어서 agent_tutor 가 걸어간다
def strength_on(mem, sb1: int) -> bool:
    """괴력을 이미 썼는지 (FLAG_SYS_USE_STRENGTH = SYSTEM_FLAGS 0x860 + 0x29). 맵을 옮기면 꺼진다"""
    return mem.flag(sb1, 0x889)


STEP_ON = {"groudon": ("JaggedPass", ((13, 15), (14, 15), (21, 15), (21, 20), (22, 20))),       # 마그마단 표식에 바위가 흔들려 입구가 열린다
           "meteor": ("MeteorFalls_1F_1R", ((14, 18),)), "fly": ("Route119", ((25, 31), (26, 31))),
           # 피드백 14:36 (game1 STUCK): 배지를 받으면 마그마단 다섯이 (44,23~26) (45,25) 를 막는다. 가까이 가야 우주센터로 들어간다
           "space": ("MossdeepCity", ((42, 21), (41, 22), (41, 23), (41, 24), (40, 25), (40, 26))),
           # 피드백 20:18 (game4): 굴뚝산 입구에서는 마적이 화면 밖이라 목록에 없다 -> 모델이 눈앞의 마그마단원에게만 말을 걸었다. 마적 앞까지 걷는다
           "chimney": ("MtChimney", ((13, 7),)),
           "harbor": ("SlateportCity_Harbor", ((8, 13), (8, 12))), "rayquaza": ("SkyPillar_Top", ((14, 9),)),
           "kyogre": ("SeafloorCavern_Room9", ((17, 42),))}         # 가이오가 앞: 아강이 뒤에서 나타난다 (그 전에는 목록에 없다)


def drop_errand(st) -> str:
    """오래 막혔을 때: 지금 안내가 꼭 필요하지는 않은 심부름 (기술머신, X 도구) 이면 켜져 있는 동안 그만두고 이야기로 돌아간다. 그만둔 이름"""
    stage, off = current(st)[1], lessons_emerald.GAVE_UP
    if stage is None or st.in_battle:
        return ""
    line = now_line(stage.key, st)
    for name in ("bolt", raisers_emerald.NAME, lessons_emerald.TUTOR, *(house for house, *_ in lessons_emerald.GIFTS.values())):
        if name not in off:
            off.add(name)
            if now_line(stage.key, st) != line:
                return name
            off.discard(name)
    return ""


def _near_town(st, centers) -> str:
    """바로 옆 마을들 가운데 지금 자리에서 걸음 수로 가까운 쪽의 센터. 피드백 19:23 (game3): way 는 이 맵 안에서의 거리를 0 으로 봐서,
    110번도로 가운데 (18,41) 에서 다치자 보라시티를 두고 58칸 아래 잿빛시티로 되돌아갔다"""
    if st.map_name == "Route110" and not st.story.get("route110"):
        return ""                        # 북쪽으로 가면 다친 채로 라이벌을 만난다
    seen = _open_exits(st)
    doors = seen if seen is not None else {(e.x, e.y): 0 for e in world.world().get(st.map_name, ([], {}))[0]}
    x, y = getattr(st, "x", None), getattr(st, "y", None)
    if x is None or y is None:
        return ""
    here = {(a, b): abs(a - x) + abs(b - y) for a, b in doors}
    r = world.route(st.map_name, centers, caps(st), here, shut=shut_now(st, False))
    if not r or len(r) != 2 or not r[0].how.startswith("edge") or GUARDED.get((st.map_name, r[0].to)):
        return ""
    return world.line(r[0], st.map_name) + f" (on the way to {r[-1].to})"


def _heal_line(st) -> str:
    """다친 팀이 회복하러 갈 곳"""
    here = st.map_name
    if here == REST:                     # 실제로 쉬는 것은 agent_tutor._rest_at_the_old_lady
        return "your team is hurt: go_to the old lady (x=6, y=3), press A and answer YES once. She heals everyone for free."
    if here != BED and here in _centers():
        return "your team is hurt: go_to Nurse, press A and heal."
    if here == BED:                      # 실제로 눕는 것은 agent_tutor._rest_in_bed
        return "your team is hurt: go_to bed (top left corner of this room) and press A. It heals everyone for free."
    centers = set(_centers())
    # 피드백 08:22 (game2/3): 104번도로에서 다치자 아직 없는 배로 무로마을 센터에 가라고 해 빈 브리니 집을 드나들었다
    # 피드백 16:20 (game2): 마적을 이긴 뒤 영치코가 기절한 채 산길로 내려가다 트레이너에게 전멸했다 ($7300 의 절반을 잃음)
    # -> 많이 다쳤으면 굴뚝산에서는 트레이너가 없는 케이블카로 내려간다
    # 피드백 1/2 02:18 (game3): 늪짱이 69/85 인데 기절한 썬더라이 때문에 케이블카로 내려가 불꽃샛길 너머의 쉼터로 돌아가려 했다. 민지의 마을은
    # 산길 바로 아래다 -> 가장 센 포켓몬이 절반 넘게 남았으면 산길로
    ace = max(st.party, key=lambda m: m.level, default=None)
    top = here.startswith("MtChimney") and (ace is None or ace.hp * 2 < ace.max_hp)
    if near := _near_town(st, centers):
        return "your team is hurt, heal first: " + near
    if back := way(st, centers, rides=False, skip=lambda e: top and e.to == "JaggedPass"):
        return "your team is hurt, heal first: " + back
    return ""


def unrested(st) -> bool:
    """할머니의 쉼터에서 쉴 만한지. 피드백 1/2 01:36 (game3): 쉼터를 지나쳐 113번도로의 트레이너들에게 가서 전멸했다 ($5305 의 절반과 게임 시간 20분)"""
    from .gamedata import MOVES
    if st.map_name != REST and not (st.map_name == "Route111" and st.y < 45):
        return False
    ours = [m for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT] or st.party
    return any(m.hp < m.max_hp * 0.85 or m.status or sum(mv.pp for mv in hits) * 2 < sum(MOVES[mv.id][4] for mv in hits)
               for m in ours for hits in [[mv for mv in m.moves if mv.power and mv.id in MOVES]])


def _wake_line(st, stage) -> str:
    """지면 깨어나는 곳이 가까운 마을이 되도록 센터에 한 번 들어가기"""
    here = st.map_name
    # 피드백(game4): 잿빛시티 센터에 안 들러서, 라이벌에게 지고 무로마을에서 깨어나 배를 다시 탔다. 들어가기만 하면 깨어나는 곳이 바뀐다
    # 피드백 14:16 (game4): 보라시티 센터도 안 들러서, 암페어에게 지고 잿빛시티에서 깨어났다 -> 관장이 있는 마을마다
    town = "SlateportCity" if stage.key == "rival110" else stage.at[0].split("_")[0] if stage.key == "wally" or stage.key in entry_plan.FLOORS else ""
    if here == town and getattr(st, "heal_map", "") not in ("", here) and f"{town}_PokemonCenter_1F" in world.world():
        return f"go_to {town}_PokemonCenter_1F: if you lose, you come back to this town."
    # 피드백 15:59 (game3): 119번도로에서 전멸하자 한참 전에 들른 등화도시에서 깨어났다 -> 지나가는 마을마다 센터에 한 번 들어간다
    if stage.key != "league" and getattr(st, "heal_map", "") not in ("", here) and (center := f"{here}_PokemonCenter_1F") in world.world() \
            and (road := way(st, {center}, rides=False)) and " needs " not in road and "on the way" not in road:
        return f"{road} If you lose, you come back to this town."
    return ""


def _train_line(st, stage) -> str:
    """잡을 포켓몬이 있거나 보스 전에 더 키워야 할 때"""
    from .bossbook import in_league
    here = st.map_name
    if entry_plan.hunting(st) and stage.key in entry_plan.SPOTS[here][1]:
        # 실제로 줄을 걷는 것은 agent_caves._hunt_job: go_to 를 부르면 먼저 풀숲을 돈다
        return f"{entry_plan.hunt_note(st)}. Use go_to {way(st, set(stage.at)).partition('go_to ')[2] or 'the next exit'}"
    if (spot := entry_plan.drill(st, stage.key)) and not in_league(here):          # 사천왕 방에서는 돌아갈 수 없다: 끝까지 싸운다
        what = {"rival110": "your rival on this road", "groudon": "this boss", "rayquaza": "Juan's Gym", "league": "the Elite Four"}.get(stage.key, "this Gym")
        need = f"train {entry_plan.low_text(st, stage.key)} before {what}"
        first = stage.key == "league" and not st.story.get("league_seen")          # 리그에 한 번 들러야 져도 거기서 깨어나고, 돈도 약으로 바꿔 둔다
        if (to := trainers_emerald.trip(st, stage.key)) and here != to and (road := way(st, {to}, skip=trainers_emerald.pocket)):
            return f"{need} against the trainers {"in the Seashore House" if "House" in to else f"on Route {to[5:]}"}: {road}"
        if here == spot[0] and not first:         # 줄을 걷는 것은 agent_caves._drill_job
            return f"{need}: fight what appears. Use go_to {way(st, set(stage.at)).partition('go_to ')[2] or 'the next exit'}"
        # 산길의 풀숲은 턱 위라 아래쪽 (용암마을 쪽) 입구로 들어가면 못 닿는다: 케이블카로 올라가 위에서 내려온다
        # 사천왕 전의 줄은 챔피언로드의 리그 쪽 끝이다. 남쪽에서 오는 길에 그 맵 이름만 보면 1층과 지하 1층을 끝없이 오간다 -> 리그까지 먼저 간다
        far = stage.key == "league" and here != LEAGUE_HALL and (first or not (here == "EverGrandeCity" and st.y < LEAGUE_SOUTH))
        if road := way(st, {LEAGUE_HALL if far else spot[0]}, skip=lambda e: e.to == "JaggedPass" and e.land_y == 40):
            return f"{need}: {road}"
    return ""


def _scene_line(st, stage) -> str:
    """이야기의 상태에 따라 할 일이 달라지는 자리"""
    here = st.map_name
    if stage.key == "weather" and here in stage.at and any("at x=4, y=6 " in n for n in getattr(st, "nearby", None) or ()):
        # 피드백 16:24 (game2 STUCK): 'Shelly' 와 'scientist' 는 목록에 없는 이름이라 40번 동안 제자리였다 (안내의 첫 go_to 는 아직 없는 사람)
        return "go_to Team Aqua member at x=4, y=6 (Shelly, their leader) and press A to battle. Then the scientist thanks you."
    # 우주센터 1층: 단원이 계단 (13,1) 바로 앞에 서 있고, 이기면 비켜 선다 (pret MossdeepCity_SpaceCenter_1F Grunt2)
    if stage.key == "space" and here == "MossdeepCity_SpaceCenter_1F" and not st.story.get("stairs_free"):
        return "a Team Magma member blocks the stairs: go_to Team Magma member at x=13, y=2, press A and battle."
    # 루네시티: 성호에게 말을 걸어야 각성의 사당 앞을 막은 노인이 비켜 선다
    if stage.key == "origin" and here == "SootopolisCity" and not st.story.get("to_cave"):
        return "go_to Steven at x=20, y=36 and press A: he leads you to the Cave of Origin."
    # 레쿠쟈가 다녀간 뒤: 마적과 아강이 둘 다 떠나야 윤진이 폭포오르기를 준다 (pret SootopolisCity_EventScript_MaxieArchieLeave)
    if stage.key == "waterfall" and here == "SootopolisCity" and not st.story.get("teams_left"):
        who = "Archie" if st.story.get("met_maxie") else "Maxie"
        return f"go_to {who} (in front of the Gym) and press A: he has something to say. Then Wallace gives you HM07."
    if stage.key == "juan" and here == puzzles_emerald.ICE_GYM:          # 얼음은 agent_tutor._ice_floor 가 건넌다
        return "go_to Juan and press A. He uses Water types: Electric and Grass moves are strong."
    if stage.key == "space" and st.map_name in stage.at and st.story.get("space_center", 0) >= 2:
        return "the three Team Magma members are beaten: go_to Steven and press A to battle Maxie at his side."
    return ""


def now_line(stage_key: str, st) -> str:
    """guide.now_line 과 같은 입력 (피드백 07:51, 네 판 모두: buy 가 'str' object has no attribute 'key' 로 실패)"""
    from .bossbook import in_league
    from .guide import _hurt
    stage = next(s for s in STAGES if s.key == stage_key)
    here = st.map_name
    # 사천왕의 방에서는 뒤의 문이 닫혀 돌아갈 수 없다: 방 사이의 회복은 agent_items._field_patch_up
    hurt = not in_league(here) and (bool(_hurt(st)) or tired(st, stage) or scratched(st, stage) or stage.key == "flannery" and puzzles_emerald.burned(st))
    # 피드백 02:55 (game2): 123번도로에서 다쳐 싸울 만하지 않자 121번도로의 풀숲으로 돌아가려고 118, 119, 120번도로를 빙 둘러 걸었다 (서쪽은 내리막
    # 턱이라 되돌아가지 못한다). 나으면 또 123번도로로 돌아설 참이었다 -> 회복부터 하고 이어서 돈다
    hurt = hurt or bool(trainers_emerald.ahead(st, stage.key)) and not trainers_emerald.fit(st)
    if stage.key in ("norman", "flannery", "winona") and (line := puzzles_emerald.line(
            st, stage.key, hurt or stage.key == "flannery" and bool(entry_plan.drill(st, stage.key)))):       # 더 키워야 하면 미로에서도 나온다
        return line
    hurt = hurt or unrested(st)
    if hurt and (line := _heal_line(st)):
        return line
    if line := _wake_line(st, stage):
        return line
    if line := thrift_emerald.line(st, way) or _shop_line(st) or _stock_line(st) or cave_line(st):
        return line
    if line := lessons_emerald.line(st, way) or raisers_emerald.line(st, way):
        return line
    if stage.key == "league" and (line := _league_line(st)):
        return line
    if stage.key == "league" and cross_again(st):          # 나는 것은 agent_tutor._fly_ahead
        there = "FLY to the south side of the city" if here == "EverGrandeCity" else way(st, {"EverGrandeCity"})
        return f"beat the trainers in the south of Victory Road for money and EXP: {there}"
    if stage.key == "starter" and (line := opening(st)):
        return line
    if stage.key == "starter" and here in stage.at:
        from .entry_emerald import STARTER_KEYS
        from .guide import STARTER
        if keys := STARTER_KEYS.get(STARTER):
            return f"go_to Professor Birch's bag on the ground and press A. Take {STARTER}: {keys}, then YES. Then win the battle."
    if line := _train_line(st, stage) or _scene_line(st, stage):
        return line
    if stage.key in ROOM and (line := _room_way(st, stage)):
        return line
    if here in stage.at:
        return stage.here
    return way(st, set(stage.at))


def goal_text(st) -> str:
    if getattr(st, "in_intro", False):
        return ""
    i, stage = current(st)
    if stage is None:
        return "The game is finished (you are the Champion)."
    from .guide import BATTLE_NOW
    now = BATTLE_NOW if st.in_battle else f"RIGHT NOW ({st.map_name}): {n}" if (n := now_line(stage.key, st)) else ""
    lines = [f"Step {i + 1}/{len(STAGES)}: {stage.title}", *([now] if now else []), f"At {stage.at[-1]}: {stage.here}"]
    if stage.level and st.party:
        best = max(m.level for m in st.party)
        lines.append(f"Train before this fight: {entry_plan.low_text(st, stage.key)}." if entry_plan.low(st, stage.key) else f"Your strongest Pokemon is Lv{best}, but this needs about Lv{stage.level + 1}. Train first in tall grass near a Pokemon "
                     "Center." if best < stage.level - 2 else f"Level check: your strongest is Lv{best}, the strongest enemy here is about Lv{stage.level}.")
    return "\n".join(lines)
