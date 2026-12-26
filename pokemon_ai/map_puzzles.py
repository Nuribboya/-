"""맵마다 다른 장치의 상태를 읽는다 (GameState.puzzle): 체육관 스위치, 바리케이드, 바위, 석상, 엘리베이터 ...
(firered.py 에서 나눔). 맵 이름으로 읽을 함수를 고른다. 각 함수는 (mem, st, sb1, bit) 를 받아 puzzle 을 돌려주고,
bit(번호) 는 세이브의 플래그 하나다. 플래그와 변수 번호는 pret pokefirered 기준."""

from __future__ import annotations

import struct

from . import sevii
from .maps import map_name

TRAINER_FLAGS = 0x500      # 트레이너 플래그 = TRAINER_FLAGS_START + 트레이너 번호 (opponents.h)


def _beaten(trainers: dict, bit) -> set:
    return {xy for xy, t in trainers.items() if bit(TRAINER_FLAGS + t)}


def _vermilion_gym(mem, st, sb1, bit):
    # pret data/maps/VermilionCity_Gym/scripts.inc: 스위치 번호는 VAR_TEMP_0/1, 첫 스위치를 찾으면 FLAG_TEMP_1, 둘 다 찾으면
    # FLAG 0x264. 쓰레기통 번호 1..15 의 위치는 bg_events: x = 1,3,5,7,9 / y = 10,12,14 (번호 순서대로 줄마다 5개)
    return {"switch1": mem.var(sb1, 0x4000), "switch2": mem.var(sb1, 0x4001), "found_first": bit(1),
            "found_both": bit(0x264)}


def _route25(mem, st, sb1, bit):
    # 피드백(game2/4): 이미 이긴 트레이너들만 차례로 찾아다녀 게임 시간 5시간 동안 레벨이 그대로
    from .guide import ROUTE25_TRAINERS
    return {"beaten": _beaten(ROUTE25_TRAINERS, bit)}


def _route11(mem, st, sb1, bit):
    from .guide import ROUTE11_TRAINERS
    return {"r11_beaten": _beaten(ROUTE11_TRAINERS, bit)}


def _route15(mem, st, sb1, bit):
    from .guide import ROUTE15_TRAINERS
    return {"r15_beaten": _beaten(ROUTE15_TRAINERS, bit)}


def _mt_moon_b2f(mem, st, sb1, bit):
    # pret MtMoon_B2F/scripts.inc: 괴짜 미구엘 (TRAINER_SUPER_NERD_MIGUEL 170) 을 이긴 뒤 화석 하나를 가져가야 길이 열린다
    return {"nerd_beaten": bit(TRAINER_FLAGS + 170)}


def _hideout_b1f(mem, st, sb1, bit):
    # pret RocketHideout_B1F OnLoad: GRUNT_12 (21,27) 을 이기기 전까지 엘리베이터 쪽과 계단 쪽 사이 바리케이드
    return {"grunt_21_27": bit(TRAINER_FLAGS + 362)}


def _hideout_b4f(mem, st, sb1, bit):
    # pret RocketHideout_B4F/scripts.inc: 문 앞 단원 GRUNT_16 (16,14) / GRUNT_17 (19,14) 둘 다 이겨야 바리케이드
    # (17~18, 12~13) 가 열린다
    return {"door_grunt_16_14": bit(TRAINER_FLAGS + 366), "door_grunt_19_14": bit(TRAINER_FLAGS + 367),
            "giovanni": bit(TRAINER_FLAGS + 348)}


# pret data/scripts/silphco_doors.inc: 층마다 OnLoad 에서 FLAG_SILPH_*_DOOR 가 없으면 문을 setmetatile 로 닫는다.
# 카드키로 연 문 = flags.h FLAG_SILPH_3F_DOOR_2, 5F_DOOR_2, 11F_DOOR
SILPH_DOORS = {"SilphCo_3F": 0x27D, "SilphCo_5F": 0x281, "SilphCo_11F": 0x28D}


def _silph(mem, st, sb1, bit):
    return {"door_open": bit(SILPH_DOORS[st.map_name])}


def _mansion(mem, st, sb1, bit):
    # pret data/scripts/pokemon_mansion.inc: 석상 스위치 하나 (FLAG_POKEMON_MANSION_SWITCH_STATE) 가 모든 층의 벽을
    # 바꾼다 (OnLoad PressSwitch_<층>)
    return {"switch": bit(0x26C)}


def _cinnabar_gym(mem, st, sb1, bit):
    # pret CinnabarIsland_Gym OnLoad: FLAG_CINNABAR_GYM_QUIZ_1..6 가 켜진 문만 열린다
    return {"quiz": [bit(f) for f in (0x265, 0x267, 0x268, 0x269, 0x26A, 0x26B)]}


def _cinnabar(mem, st, sb1, bit):
    # pret CinnabarIsland/scripts.inc: 강연을 이기고 나오면 VAR_MAP_SCENE_CINNABAR_ISLAND (0x4071) = 1 이고 이수재가
    # 'Come with me to One Island?' YES/NO 를 묻는다. 답하면 2
    return {"bill_asks": mem.var(sb1, 0x4071) == 1}


def _ss_anne(mem, st, sb1, bit):
    # pret SSAnne_2F_Corridor/scripts.inc: 라이벌을 이기면 VAR_MAP_SCENE_S_S_ANNE_2F_CORRIDOR (0x405B) = 1
    return {"rival_beaten": mem.var(sb1, 0x405B) >= 1}


def _oaks_lab(mem, st, sb1, bit):
    # 피드백(game1/game4): 볼 앞에서 A 만 수십 번, 파티는 그대로. pret PalletTown_ProfessorOaksLab EventScript_*Ball:
    # VAR_MAP_SCENE_PALLET_TOWN_PROFESSOR_OAKS_LAB (0x4055) 가 2 가 아니면 'Those are POKe BALLS' 만 나온다. 2 는 오박사가
    # 마을 북쪽에서 붙잡아 데려온 장면(ChooseStarterScene)이 끝나야 된다
    return {"lab_scene": mem.var(sb1, 0x4055)}


def _victory_road(mem, st, sb1, bit):
    # pret VictoryRoad_*F/scripts.inc: 바위가 스위치에 서면 VAR_MAP_SCENE_VICTORY_ROAD_* = 100 (boulders.py)
    from .boulders import FLAG_3F_BOULDER_GONE, FLAG_USE_STRENGTH, VR_VARS
    out = {k: mem.var(sb1, v) == 100 for k, v in VR_VARS.items()}
    out.update(fell=bit(FLAG_3F_BOULDER_GONE), strength=bit(FLAG_USE_STRENGTH))
    return out


def _seafoam(mem, st, sb1, bit):
    # pret SeafoamIslands_B3F/B4F scripts.inc (boulders.py SEAFOAM_B3F): 구멍에 떨어진 바위는 아래층 숨김 플래그를 끈다
    from .boulders import (FLAG_HIDE_B4F_BOULDER_1, FLAG_HIDE_B4F_BOULDER_2, FLAG_STOPPED_B4F_CURRENT,
                           FLAG_USE_STRENGTH)
    fell6, fell3 = not bit(FLAG_HIDE_B4F_BOULDER_1), not bit(FLAG_HIDE_B4F_BOULDER_2)
    stopped = bit(FLAG_STOPPED_B4F_CURRENT)
    return {"fell3": fell3 or stopped, "fell6": fell6 or stopped, "b3f_done": stopped or (fell3 and fell6),
            "stopped4": stopped, "strength": bit(FLAG_USE_STRENGTH)}


def _islands(mem, st, sb1, bit):
    return {k: mem.var(sb1, v) for k, v in sevii.VARS.items()}


def _elevator(mem, st, sb1, bit):
    # pret include/global.h: SaveBlock1 /*0x14*/ dynamicWarp (mapGroup, mapNum, ...). 엘리베이터 문은 MAP_DYNAMIC 이라,
    # 탄 층(field_control_avatar.c SetupWarp) 또는 고른 층(setdynamicwarp)이 여기 남는다 -> 내리면 갈 곳
    g, n = struct.unpack("<bb", mem.r.read(sb1 + 0x14, 2))
    return {"elevator_to": map_name(g, n)}


BY_MAP = {"VermilionCity_Gym": _vermilion_gym, "Route25": _route25, "VermilionCity": _route11, "Route11": _route11,
          "Route15": _route15, "Route15_WestEntrance_1F": _route15, "FuchsiaCity": _route15,
          "MtMoon_B2F": _mt_moon_b2f, "RocketHideout_B1F": _hideout_b1f, "RocketHideout_B4F": _hideout_b4f, **dict.fromkeys(SILPH_DOORS, _silph),
          "CinnabarIsland_Gym": _cinnabar_gym, "CinnabarIsland": _cinnabar, "PalletTown_ProfessorOaksLab": _oaks_lab}
BY_START = {"PokemonMansion_": _mansion, "SSAnne_": _ss_anne, "VictoryRoad_": _victory_road, "SeafoamIslands_": _seafoam}
NO_FLAGS = (_ss_anne, _oaks_lab, _elevator)      # 플래그를 못 읽었어도 읽을 수 있는 것


def _reader(name: str):
    if name in BY_MAP:
        return BY_MAP[name]
    if name.endswith("_Elevator"):
        return _elevator
    if sevii.town(name):
        return _islands
    return next((f for start, f in BY_START.items() if name.startswith(start)), None)


def read(mem, st, sb1: int, flags: bytes) -> None:
    """지금 맵의 장치를 st.puzzle 에, 22번도로 라이벌이 기다리는지를 st.story 에 적는다. 장치를 못 읽으면 비워 둔다"""
    if st.in_intro:
        return
    if flags:
        # pret Route22/map.json: 배지 8개 뒤 VAR_MAP_SCENE_ROUTE22 (0x4054) = 3 이면 (33,4..6) 에서 라이벌이 기다린다 (이기면 4)
        rival = mem.var(sb1, 0x4054)
        st.story["route22_rival"], st.story["route22_rival_beaten"] = rival == 3, rival >= 4
    reader = _reader(st.map_name)
    if reader is None or not (flags or reader in NO_FLAGS):
        return
    try:
        st.puzzle = reader(mem, st, sb1, lambda f: bool(flags[f // 8] >> (f % 8) & 1))
    except Exception:
        pass
