"""파이어레드 길 안내 2: 무지개시티부터 노랑시티 체육관까지 (로켓단 아지트, 포켓몬타워, 사파리존, 실프주식회사)"""

from __future__ import annotations

from . import entry_plan, guide
from .guide import (
    STAGE_NOW, _badly_hurt, _center, _edge_open, _gym, _hurt, _key, _mart_before_gym, _mart_supplies, _no_surfer, _not_ready, _potion_plan,
    _s, _supplies_stop, _town_with_gym)
from .guide_early import misty_grind, _behind_house, _cerulean_misty, _cerulean_south, _route11_misty, _vermilion_misty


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


def _scope(st) -> bool:
    """가방 또는 줍기 플래그 (FLAG_HIDE_SILPH_SCOPE). 피드백(game3/4): 보라타운에서 '스코프 없음' -> 서쪽 <-> 8번도로
    '동쪽' 왕복. 가방 읽기만 믿지 않고 플래그도 본다"""
    return _key(st, "SILPH SCOPE") or _s(st, "silph_scope")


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
SAFARI_PRICE = 500
POTION_MONEY = 3500       # 상처약 5개


def _money_needed(st) -> int:
    """15번도로에서 벌 때까지의 돈. 피드백(3회차 game3): 파도타기로 또도가스까지 갔지만 상처약 0개, $0 으로 10번째 패배"""
    from .advisor import HEAL_HP, bag_count
    if not entry_plan.WANT:
        return 0
    if not _s(st, "hm03"):
        return SAFARI_PRICE
    broke = guide.GYM_LOSSES.get("FuchsiaCity_Gym", 0) >= 3 and not bag_count(st, tuple(HEAL_HP))
    return POTION_MONEY if broke and "Soul" not in (getattr(st, "badges", None) or []) else 0


def route15_left(st) -> list:
    """피드백(3회차 game3): 독수에게 세 번 지고 상처약까지 사서 $1424 (질 때마다 -1872). 사파리존 입장료도 없으면 파도타기를 못
    받는다 -> 15번도로 트레이너에게서 번다. 싸울 트레이너 (돈이 있거나 플래그를 못 읽으면 없음)"""
    beaten = (getattr(st, "puzzle", None) or {}).get("r15_beaten")
    team = "Soul" not in (getattr(st, "badges", None) or []) and entry_plan.low(st, "koga")
    if beaten is None or getattr(st, "money", 0) >= _money_needed(st) and not team:
        return []
    return [xy for xy in ROUTE15_TRAINERS if xy not in beaten and xy not in guide.ROUTE15_SKIP]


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
