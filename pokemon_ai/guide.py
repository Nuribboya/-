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


# 다른 단계도 같은 문제 (스크린샷: Brock 단계에서 연구소 앞 'head north' -> walk UP -> 연구소로 다시 들어감)
STARTER = ""   # 사용자(2회차): 판마다 다른 스타팅. Agent 가 personas.starter_for 로 채운다

# 단계 -> {맵: 할 일 (글이나, 상태를 보고 글을 고르는 함수)}. guide_early/middle/late 가 채운다
STAGE_NOW: dict[str, dict] = {}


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
ROUTE11_SKIP: set = set()      # 여러 번 가도 배틀이 안 된 트레이너 (agent_walk 가 넣음)


def _edge_open(st, direction: str) -> bool:
    return any(n.startswith(f"MAP EDGE {direction}") and "walk:" in n for n in getattr(st, "nearby", []) or [])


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


def _key(st, name: str) -> bool:
    return any(n == name for n, q in (getattr(st, "bag", {}) or {}).get("Key Items", []))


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
ROUTE15_SKIP: set = set()


# 사용자 요청: 챔피언로드는 먼저 뚫어 두고 석영고원과 오가며 키운다. pret VictoryRoad_1F/2F/3F: 바위가 스위치에 올라가면
# VAR_MAP_SCENE_VICTORY_ROAD_* = 100 이 저장되어 바위벽이 영구히 열린다 (전멸해도 다시 안 막힘). 그래서 23번도로 풀숲
# 훈련 (PREP) 은 끄고 바로 들어간다. 키우기는 석영고원 센터에서 회복하며 챔피언로드 2F 출구 쪽 (야생 Lv34~48) 에서
TRAIN_BEFORE_VR = False


# 사용자 요청 (12/17): 레벨 기준 없이 모든 게임이 지금 바로 사천왕에 도전. 지면 석영고원 센터로 돌아와 남은 돈으로
# 기력의조각/회복약을 다시 사서 또 도전한다. False 로 두면 예전처럼 Lv50 4마리까지 키운 뒤 도전
CHALLENGE_NOW = True


# 사용자 요청 (3회차, 'Lv45 훈련 넣기'): 추천 엔트리를 모으는 판은 파티에 있는 추천 포켓몬이 모두 이 레벨이 되면 도전한다.
# 챔피언로드를 먼저 뚫고 2F 출구 쪽 (야생 Lv34~48) 에서 석영고원 센터를 오가며, 가장 낮은 포켓몬부터 키운다
TEAM_LEVEL = 45
# 사용자 (3회차): '걍 사천왕 박으면서 레벨올리는게 나을듯'. game4 의 훈련은 게임 시간 1시간 46분에 7레벨이라 19시간쯤 남았는데,
# 사천왕의 포켓몬은 한 마리에 야생의 두 배쯤 준다. True 로 두면 예전처럼 모두 Lv45 가 될 때까지 챔피언로드에서 키운다
TEAM_TRAIN_FIRST = False
# 피드백(game1 STUCK, Route16): FLY 를 못 가르치거나 날기가 실패하면 'go_to ViridianCity' 는 길이 없어 learn 만 반복.
# 에이전트가 날기를 포기하면 (FLY_GAVE_UP) 걸어서 돌아가는 길 (비전머신02 여행의 반대: pret data/maps warp)
FLY_GAVE_UP = False


# 단계마다의 길 안내가 위의 STAGE_NOW 를 채운다. 순서대로 읽어야 한다: 뒤의 것이 앞의 것을 고쳐 쓴다
from .guide_early import (  # noqa: E402,F401
    cut_catch_hp_ok, misty_grind, need_cut_catch, PARCEL_DELIVER, PARCEL_DELIVER_NOW, PARCEL_GET, PARCEL_GET_NOW, route11_left,
    ROUTE11_TRAINERS, ROUTE25_GRASS, route25_next_trainer, ROUTE25_TRAINERS, ROUTE6_GRASS, _knows_cut, _mt_moon_b1f, _mt_moon_b2f,
    _route11_misty)
from .guide_middle import (  # noqa: E402,F401
    route15_left, ROUTE15_TRAINERS, SAFARI_PRICE, _celadon_sw_closed, _flute_first, _fuchsia_koga, _needs_return, _needs_tm43, _saffron_gym,
    _scope, _silph)
from .guide_late import (  # noqa: E402,F401
    BALL_MONEY, CINNABAR_QUIZ, cinnabar_shop, ice_trip, LEAGUE_LEVEL, LEAGUE_MARTS, league_ready, league_shop, prep_ready, ROUTE23_GRASS,
    saffron_trip, to_train, _art_ball_trip, _ball_plan, _blaine_route9, _cinnabar_shop, _power_plant, _prep_note, _route2_south, _train_note,
    _VR_GO, _zapdos_route10)


# ---- 다른 게임: 단계와 '지금 할 일' 을 그 게임의 이야기 파일이 정한다 --------------------------------------------------------
if R.name == "emerald":
    from .story_emerald import STAGES, current, goal_text, now_line  # noqa: F811
