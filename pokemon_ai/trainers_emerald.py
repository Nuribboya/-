"""에메랄드 챔피언로드의 트레이너 열여섯 명 (Lv42~45): 한 판에 상금 약 $2050 과 야생 네다섯 마리 몫의 경험치. 모두 이기면 약 $32800 과
경험치 5만 5천이라, 사천왕의 약값과 훈련을 함께 번다 (모의전, 게임2: 클리어까지 5.9시간 -> 3.8시간). 고르는 규칙만 있고, 걸어가는 것은
agent_caves._cooltrainers."""

from __future__ import annotations

FLAGS = 0x500             # pret TRAINER_FLAGS_START
FAR = 80                  # 이만큼 (걸음) 보다 먼 사람은 찾아가지 않는다. 60걸음은 게임 시간 16초, 트레이너전은 2분
SKIP: set = set()         # 세 번 가도 배틀이 안 된 사람
# 맵 -> {자리: (트레이너 번호, 말을 걸 수 있는 옆 칸)}. pret map.json, opponents.h (민진은 전당등록 뒤에 나온다). 남쪽에서 리그로 가며 들르는
# 순서로 적었다. 옆 칸은 높이가 같은 곳만: 1층의 (29,17) 과 (32,17) 은 다리 아래에 서 있어, 남쪽에서 올라선 다리 위에서는 말을 걸 수 없다
TRAINERS = {
    "VictoryRoad_1F": {(27, 34): (80, ((27, 35), (28, 34), (27, 33))), (6, 15): (96, ((5, 15), (7, 15), (6, 14))),
                       (33, 22): (79, ((33, 23), (32, 22), (33, 21))), (29, 17): (325, ((29, 16),)), (32, 17): (324, ((32, 16),))},
    "VictoryRoad_B1F": {(26, 16): (97, ((26, 17), (27, 16), (26, 15))), (37, 12): (81, ((37, 13), (36, 12), (38, 12), (37, 11))),
                        (14, 16): (540, ((14, 17), (13, 16), (15, 16))), (14, 20): (546, ((14, 21), (15, 20), (14, 19))), (5, 21): (98, ((4, 21),))},
    "VictoryRoad_B2F": {(35, 22): (100, ((35, 23), (34, 22), (35, 21))), (43, 14): (83, ((43, 15), (42, 14), (44, 14), (43, 13))),
                        (25, 18): (417, ((25, 19), (24, 18), (26, 18))), (25, 21): (38, ((24, 21), (26, 21), (25, 20))),
                        (15, 6): (82, ((15, 7), (16, 6))), (2, 17): (99, ((2, 18), (1, 17), (2, 16)))},
}
BESIDE = {spot: cells for floor in TRAINERS.values() for spot, (_, cells) in floor.items()}


# 풍과 란 전 훈련 (entry_emerald.DRILLS["tate"], 121번도로): 자리 -> 트레이너 번호 (Lv25~32). 피드백 02:00 (game4): 야생만 잡으니 게임 시간 30분에
# 13바퀴를 돌고도 셋 다 레벨이 그대로였다. 121번도로 10명은 경험치 17800, 122번수로 바로 아래 123번도로 15명은 21200 으로 야생 약 105마리 몫이다
# 실제 지도: 122번수로에서 내려온 자리에서 209걸음에 열다섯 명을 차례로 만난다. (58,7) 은 턱 위라 못 간다
ROADS = {
    "Route121": {(65, 9): 11, (63, 5): 300, (59, 8): 765, (59, 13): 766, (55, 8): 254, (72, 9): 767, (39, 9): 286, (22, 5): 127, (11, 6): 764, (11, 11): 107},
    "Route123": {(138, 12): 238, (138, 14): 504, (138, 16): 505, (87, 17): 13, (87, 12): 106, (70, 12): 92, (66, 16): 195, (66, 19): 12,
                 (49, 16): 249, (49, 19): 29, (38, 13): 484, (18, 9): 39, (14, 12): 539, (14, 16): 503},
    # 피드백 02:25 (game2): 번치코 팀은 목표 레벨까지 11만 5천이 필요하다. 풍과 란의 도시 둘레 바닷길 네 곳에 4만 4천이 더 있다 (Lv31~35)
    "Route124": {(34, 25): 159, (61, 74): 160, (49, 45): 449, (7, 23): 450, (58, 58): 174, (18, 44): 687, (7, 29): 15, (69, 74): 595},
    "Route125": {(7, 31): 161, (45, 9): 162, (38, 24): 451, (30, 28): 452, (21, 30): 492, (17, 19): 678, (43, 19): 403, (48, 19): 506},
    "Route127": {(45, 42): 374, (18, 68): 384, (42, 21): 667, (64, 19): 669, (54, 14): 668, (15, 23): 674, (63, 63): 672, (12, 23): 577},
    "Route126": {(51, 65): 163, (56, 22): 164, (63, 43): 453, (15, 66): 459, (7, 66): 377, (64, 5): 383, (56, 5): 576},
    # 피드백 03:42 (game2): 위의 길을 다 돌고도 번치코 48, 썬더볼트 38 이라 121번도로의 야생으로 돌아갔다. 남쪽으로 이어지는 네 길에 3만이 더 있다
    # (Lv33~36, 끝까지 500걸음 남짓. 130번수로는 셋뿐이라 131번수로로 가는 길에 만난다)
    "Route128": {(35, 33): 376, (78, 24): 386, (63, 28): 673, (47, 9): 671, (24, 8): 670, (101, 29): 464, (101, 22): 578},
    "Route129": {(28, 16): 378, (10, 14): 387, (13, 22): 676, (35, 9): 675, (13, 27): 580},
    "Route130": {(70, 21): 165, (7, 21): 455, (7, 30): 168},
    # 피드백 1/2 00:23 (game1): 라이벌 전 훈련을 110번도로의 야생으로만 하니 게임 시간 33분에 경험치 1600 이었다. 바로 아래 해변의 트레이너 여섯과
    # 바닷가 집의 셋 (Lv11~13) 이 2700 에 상금까지 준다. 물 위의 여섯은 Lv24~27 이고 아직 갈 수 없다
    "Route109": {(19, 10): 64, (22, 7): 57, (27, 7): 698, (17, 13): 697, (24, 13): 491, (15, 17): 490},
    "Route109_SeashoreHouse": {(10, 5): 647, (14, 9): 65, (2, 3): 493},
    # 피드백 1/2 00:55 (game2): 암페어 앞에서 영치코를 25 -> 30 으로 키우려면 117번도로의 야생 75마리쯤이다 (모의전: 25 는 28%, 30 은 85%).
    # 같은 길과 118번도로 서쪽의 트레이너 (Lv11~17) 가 7천쯤 준다. 움직이는 셋 (364, 369, 755) 과 물 건너의 셋은 뺐다
    "Route117": {(43, 6): 287, (33, 11): 538, (21, 4): 757, (15, 4): 756, (17, 12): 227, (8, 10): 545},
    "Route118": {(7, 7): 715, (7, 12): 37, (17, 11): 196, (14, 14): 344},
    "Route131": {(41, 32): 166, (18, 19): 167, (10, 22): 456, (31, 25): 457, (9, 16): 686, (52, 20): 171, (52, 27): 385},
}
TRIPS = ("Route123", "Route124", "Route125", "Route127", "Route126", "Route128", "Route129", "Route131")      # 이 차례로 들른다
BY_STAGE = {"tate": TRIPS, "rival110": ("Route109", "Route109_SeashoreHouse"), "wattson": ("Route117", "Route118")}
WHO = {"tate": "Tate and Liza", "rival110": "your rival", "wattson": "Wattson"}
TRIP_FAR, WORTH = 160, {"tate": 4, "rival110": 2, "wattson": 2}


def unbeaten(here: str, flags: bytes) -> list:
    """이 맵에서 아직 안 이긴 트레이너의 자리 (flags: 저장 블록의 플래그 바이트)"""
    done = lambda n: flags[(FLAGS + n) // 8] >> (n % 8) & 1
    return [spot for spot, (n, _) in TRAINERS.get(here, {}).items() if not done(n)] + [spot for spot, n in ROADS.get(here, {}).items() if not done(n)]


def left(flags: bytes) -> dict:
    """길 -> 아직 안 이긴 트레이너 수"""
    return {road: len(unbeaten(road, flags)) for roads in BY_STAGE.values() for road in roads}


def note(road: str) -> str:
    return f"trainers {road}" if road == TRIPS[0] else f"sea {road}" + (" open" if road in OPEN_SEA else "")


# 피드백 03:35 (game2/4): 125번수로에 가고도 여덟 명을 아무도 못 만났다. 풍과 란의 도시 북쪽 끝에서 가까운 칸 (20,0) 은 바위로 막힌 두 칸짜리 물이고,
# 트레이너가 있는 바다는 (23..51, 0) 에서 이어진다 (실제 지도) -> 길 -> 내려설 칸
# 남쪽 바닷길도 여러 갈래라 트레이너에게 이어지는 칸만 (pret 의 지도에서 모두 재 본 것)
OPEN_SEA = {"Route125": ((37, 39),), "Route128": ((20, 0), (32, 0), (38, 39), (50, 39), (119, 30)), "Route129": ((38, 0), (0, 21), (0, 30)),
            "Route130": ((79, 21), (0, 17), (0, 24)), "Route131": ((59, 24), (0, 8), (0, 16), (0, 26))}


def pocket(e) -> bool:
    """트레이너에게 이어지지 않는 바다로 들어가는 맵 끝인지"""
    return e.how.startswith("edge") and e.to in OPEN_SEA and (e.land_x, e.land_y) not in OPEN_SEA[e.to]


def trip(st, stage: str = "tate") -> str:
    """풍과 란 (또는 110번도로의 라이벌) 전 훈련 중에 지금 트레이너들을 찾아갈 길. 없으면 ''"""
    return ahead(st, stage) if fit(st) else ""


def ahead(st, stage: str = "tate") -> str:
    """아직 돌 길 (다친 것은 보지 않는다). 한 번 끝까지 돌았거나 몇 명 안 남은 길은 뺀다"""
    from . import entry_plan
    roads = (getattr(st, "story", None) or {}).get("roads_left") or {}
    if not roads or stage not in BY_STAGE or not entry_plan.drill(st, stage):
        return ""
    return next((r for r in BY_STAGE[stage] if roads.get(r, 0) >= WORTH[stage] and not entry_plan.HUNTS.get(note(r))), "")


def nearest(st, reach: dict) -> list:
    """이 길에서 가장 가까운, 아직 안 이긴 트레이너 한 명"""
    at, best = (st.x, st.y), []
    for x, y in (getattr(st, "puzzle", None) or {}).get("trainers") or ():
        steps = [0 if c == at else len(reach[c]) for c in ((x, y + 1), (x - 1, y), (x + 1, y), (x, y - 1)) if c in reach or c == at]
        if (x, y) not in SKIP and steps and min(steps) <= TRIP_FAR:
            best.append((min(steps), (x, y)))
    return [min(best)[1]] if best else []


NORTH = (79, 324, 325)    # 1층의 이 셋은 리그 쪽에서도 걸어가 만난다. 나머지 열셋은 남쪽 길에만 있다
AGAIN = 5                 # 남쪽 길에 이만큼 남았으면 날아가서 한 번 더 지나올 만하다


def south(flags: bytes) -> int:
    """챔피언로드의 남쪽 길에서 아직 안 이긴 트레이너 수"""
    return sum(not flags[(FLAGS + n) // 8] >> (n % 8) & 1 for floor in TRAINERS.values() for n, _ in floor.values() if n not in NORTH)


# 챔피언로드 1층의 두 사람은 마주 보고 서 있다. 남쪽에서 처음 지나면 그 사이 (30..31, 17) 에서 둘이 한꺼번에 걸어 온다: 가디안, 게을킹 둘, 미라몽
# (Lv43) 과 쉬지 않고 더블배틀. 피드백 21:40 (game1): 보스로라 90/139, 나무킹 10/139 로 들어가 져서 $33559 를 잃었다 (2회차에도 여기서 졌다).
PAIR, BETWEEN, PAIR_NEAR = ((29, 17), (32, 17)), ((30, 17), (31, 17)), 40


def pair_ahead(st, reach: dict) -> bool:
    """둘 다 안 이긴 채 그 사이로 곧 지나갈 자리인지"""
    left = {tuple(t) for t in (getattr(st, "puzzle", None) or {}).get("trainers") or ()}
    return st.map_name == "VictoryRoad_1F" and left >= set(PAIR) and any(c in reach and len(reach[c]) <= PAIR_NEAR for c in BETWEEN)


def next_one(st, reach: dict) -> list:
    """지금 걸어서 갈 만한, 아직 안 이긴 트레이너 한 명 (들르는 순서대로). 없으면 빈 목록"""
    for spot in (getattr(st, "puzzle", None) or {}).get("trainers") or ():
        steps = [0 if c == (st.x, st.y) else len(reach[c]) for c in BESIDE.get(spot, ()) if c in reach or c == (st.x, st.y)]
        if spot not in SKIP and steps and min(steps) <= FAR:
            return [spot]
    return []


def fit(st) -> bool:
    """트레이너 한 명과 싸울 만한지: 키우는 포켓몬 둘 이상이 HP 를 절반 넘게 남겼고, 가장 센 쪽도 그렇다"""
    from . import entry_plan
    ours = [m for m in st.party if entry_plan.line_of(m.species_id) in entry_plan.WANT] or st.party
    well = [m for m in ours if m.hp * 2 > m.max_hp and any(mv.power and mv.pp > 0 for mv in m.moves)]
    return len(well) >= min(2, len(ours)) and max(ours, key=lambda m: m.level) in well
