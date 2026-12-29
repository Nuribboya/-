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


def unbeaten(here: str, flags: bytes) -> list:
    """이 맵에서 아직 안 이긴 트레이너의 자리 (flags: 저장 블록의 플래그 바이트)"""
    done = lambda n: flags[(FLAGS + n) // 8] >> (n % 8) & 1
    return [spot for spot, (n, _) in TRAINERS.get(here, {}).items() if not done(n)]


NORTH = (79, 324, 325)    # 1층의 이 셋은 리그 쪽에서도 걸어가 만난다. 나머지 열셋은 남쪽 길에만 있다
AGAIN = 5                 # 남쪽 길에 이만큼 남았으면 날아가서 한 번 더 지나올 만하다


def south(flags: bytes) -> int:
    """챔피언로드의 남쪽 길에서 아직 안 이긴 트레이너 수"""
    return sum(not flags[(FLAGS + n) // 8] >> (n % 8) & 1 for floor in TRAINERS.values() for n, _ in floor.values() if n not in NORTH)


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
    return len(well) >= 2 and max(ours, key=lambda m: m.level) in well
