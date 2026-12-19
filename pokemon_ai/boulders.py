"""챔피언로드 (Victory Road) STRENGTH 바위 퍼즐: pret pokefirered 지도 (map.json / map.bin / metatile 속성,
scripts.inc 의 setmetatile 바위벽, field_player_avatar.c TryPushBoulder, field_control_avatar.c 스위치/구멍) 로
Sokoban BFS 를 돌려 구한 밀기 순서.

- 바위는 STRENGTH 를 쓴 뒤에만 밀린다 (FLAG_SYS_USE_STRENGTH 0x805, 맵을 옮기면 꺼짐).
- 밀면 바위만 한 칸 가고 플레이어는 제자리.
- 바위가 MB_STRENGTH_BUTTON 칸에 서면 그 층 스위치 스크립트가 바위벽을 연다.
  1F (20,16) -> (12,14-15), 2F (2,19) -> (13,10-11), 2F (14,19) -> (33,16-17), 3F (7,7) -> (12,12-13).
- 3F 구멍 (34,18) 에 바위를 밀어 넣으면 2F (33,19) 에 나타난다 (FLAG_HIDE_VICTORY_ROAD_3F_BOULDER 0x059 설정).
- 진행 여부는 VAR_MAP_SCENE_VICTORY_ROAD_1F/2F_BOULDER1/2F_BOULDER2/3F (0x4064..0x4067) 가 100 인지로 안다.
  Route23 에 들어가면 (OnTransition) 모두 처음으로 돌아간다.

길: 1F (Route23 문 (11,20) 도착) 밀기 19번 -> 2F 사다리 (3,2).
    2F (1,9) 도착: 밀기 6번 -> 3F (34,9).
    3F (34,9) 도착: 밀기 33번 (스위치) + 구멍에 1번 -> 구멍 (34,18) 로 내려감 -> 2F (34,19).
    2F (34,19): 떨어진 바위를 왼쪽으로 19번 -> 3F (36,17) -> 3F (39,17) 도착 -> 2F (37,10) 사다리 -> 2F (38,9) 도착 ->
    Route23 출구 (48,12) -> 북쪽 석영고원.
"""
from __future__ import annotations

STEP = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}

# (플레이어가 설 칸 x, y, 미는 방향)
CHAINS = {
    "1F": [(7, 17, "DOWN"), (6, 19, "RIGHT"), (7, 19, "RIGHT"), (8, 19, "RIGHT"), (9, 19, "RIGHT"), (11, 20, "UP"),
           (10, 18, "RIGHT"), (12, 19, "UP"), (11, 17, "RIGHT"), (12, 17, "RIGHT"), (13, 17, "RIGHT"),
           (14, 17, "RIGHT"), (15, 17, "RIGHT"), (16, 17, "RIGHT"), (17, 17, "RIGHT"), (19, 18, "UP"), (19, 17, "UP"),
           (18, 15, "RIGHT"), (20, 14, "DOWN")],
    "2A": [(6, 16, "DOWN"), (7, 18, "LEFT"), (6, 18, "LEFT"), (4, 17, "DOWN"), (5, 19, "LEFT"), (4, 19, "LEFT")],
    "3C": [(33, 5, "LEFT"), (32, 5, "LEFT"), (31, 5, "LEFT"), (29, 6, "UP"), (29, 5, "UP"), (30, 3, "LEFT"),
           (29, 3, "LEFT"), (28, 3, "LEFT"), (27, 3, "LEFT"), (26, 3, "LEFT"), (25, 3, "LEFT"), (24, 3, "LEFT"),
           (23, 3, "LEFT"), (22, 3, "LEFT"), (21, 3, "LEFT"), (20, 3, "LEFT"), (19, 3, "LEFT"), (18, 3, "LEFT"),
           (17, 3, "LEFT"), (16, 3, "LEFT"), (15, 3, "LEFT"), (14, 3, "LEFT"), (13, 3, "LEFT"), (12, 3, "LEFT"),
           (10, 2, "DOWN"), (11, 4, "LEFT"), (10, 4, "LEFT"), (9, 4, "LEFT"), (8, 4, "LEFT"), (6, 3, "DOWN"),
           (6, 4, "DOWN"), (6, 5, "DOWN"), (5, 7, "RIGHT")],
    "3D": [(32, 18, "RIGHT")],
    "2B": [(34, 19, "LEFT"), (33, 19, "LEFT"), (32, 19, "LEFT"), (31, 19, "LEFT"), (30, 19, "LEFT"), (29, 19, "LEFT"),
           (28, 19, "LEFT"), (27, 19, "LEFT"), (26, 19, "LEFT"), (25, 19, "LEFT"), (24, 19, "LEFT"), (23, 19, "LEFT"),
           (22, 19, "LEFT"), (21, 19, "LEFT"), (20, 19, "LEFT"), (19, 19, "LEFT"), (18, 19, "LEFT"), (17, 19, "LEFT"),
           (16, 19, "LEFT")],
}

VR_VARS = {"vr1": 0x4064, "vr2a": 0x4065, "vr2b": 0x4066, "vr3": 0x4067}
FLAG_USE_STRENGTH = 0x805
FLAG_3F_BOULDER_GONE = 0x059   # FLAG_HIDE_VICTORY_ROAD_3F_BOULDER: 구멍에 떨어뜨리면 설정 (Route23 에 가면 다시 꺼짐)
BOULDER_GFX = 97               # OBJ_EVENT_GFX_PUSHABLE_BOULDER

# 2F 출구 쪽 (3F (37,10) 에서 내려온 곳): 바위 없이 Route23 출구 (47~49, 12~13) 와 이어진 칸 (x 36~49, y 8~12)
def in_2f_exit_area(x: int, y: int) -> bool:
    return x >= 36 and y <= 12


def positions(chain) -> list[tuple[int, int]]:
    """바위가 차례로 서는 칸 P0..Pn (밀기 i 는 Pi -> Pi+1)."""
    out = []
    for px, py, d in chain:
        dx, dy = STEP[d]
        if not out:
            out.append((px + dx, py + dy))
        out.append((px + 2 * dx, py + 2 * dy))
    return out


def next_push(chain, boulders: set, player: tuple[int, int]):
    """다음 밀기 번호. 바위가 이 길 위에 안 보이면: 시작 칸이 화면 밖이면 0 (가까이 가면 보임), 화면 안인데 없으면 None."""
    pos = positions(chain)
    for k in range(len(pos) - 1, -1, -1):
        if pos[k] in boulders:
            return k
    px, py = player
    sx, sy = pos[0]
    if abs(sx - px) > 7 or abs(sy - py) > 5:
        return 0
    return None


def plan(floor: str, puzzle: dict, x: int, y: int, reachable) -> tuple[str | None, str | None]:
    """(이 층에서 밀 사슬 이름 또는 None, 그 다음 갈 출구 이름). reachable(xy) -> 지금 걸어서 닿는지."""
    if floor == "1F":
        return (None if puzzle.get("vr1") else "1F"), "VictoryRoad_2F at x=3, y=2"
    if floor == "2F":
        if in_2f_exit_area(x, y):
            return None, "Route23 at x=48, y=12"
        if not puzzle.get("vr2a"):
            return "2A", "VictoryRoad_3F at x=34, y=9"
        if not puzzle.get("fell"):
            return None, "VictoryRoad_3F at x=34, y=9"
        return (None if puzzle.get("vr2b") else "2B"), "VictoryRoad_3F at x=36, y=17"
    if floor == "3F":
        if reachable((37, 10)):
            return None, "VictoryRoad_2F at x=37, y=10"
        if not puzzle.get("vr3"):
            return "3C", "VictoryRoad_2F at x=34, y=18"
        return (None if puzzle.get("fell") else "3D"), "VictoryRoad_2F at x=34, y=18"
    return None, None


# ---- 쌍둥이섬 (Seafoam Islands) B3F: 프리저 가는 길 --------------------------------------------------------------------
# pret SeafoamIslands_B4F/scripts.inc: B4F 바위 둘 (FLAG_HIDE_SEAFOAM_B4F_BOULDER_1/2 0x04C/0x04D 이 꺼짐) 이 보이면
# 들어올 때 FLAG_STOPPED_SEAFOAM_B4F_CURRENT 0x2D3 -> 물살이 멈춘 지도 (프리저 (9,2) 까지 파도타기로 감).
# B3F 바위 (object_events 의 trainer_type = 아래층에 나타날 바위의 숨김 플래그, field_control_avatar.c
# HandleBoulderFallThroughHole): (12,16) -> B4F_BOULDER_2, (6,17) -> B4F_BOULDER_1. 구멍 (MB_FALL_WARP) (6,18), (9,18).
# Route20 에 들어가면 (OnTransition) B4F 물살이 안 멈췄을 때 모두 처음으로 돌아간다.
# Sokoban BFS (pret 지도, 물살 칸은 막힘) 로 구한 9번 밀기. 사슬은 이 순서대로 (5, 4 가 3 의 길을 비킨다)
SEAFOAM_B3F = [
    ("5", [(8, 16, "RIGHT")]),
    ("4", [(13, 17, "UP"), (13, 16, "UP")]),
    ("3", [(12, 15, "DOWN"), (13, 17, "LEFT"), (12, 17, "LEFT"), (11, 17, "LEFT"), (9, 16, "DOWN")]),
    ("6", [(6, 16, "DOWN")]),
]
FLAG_HIDE_B4F_BOULDER_1, FLAG_HIDE_B4F_BOULDER_2 = 0x04C, 0x04D
FLAG_STOPPED_B3F_CURRENT, FLAG_STOPPED_B4F_CURRENT = 0x2D2, 0x2D3
