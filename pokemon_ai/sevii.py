"""1의섬/2의섬/3의섬 심부름 (이수재를 따라 배를 타면 끝낼 때까지 관동으로 못 돌아온다). pret data/maps/*Island*/scripts.inc.

순서: 1의섬 센터 (니시키가 운석과 TRI-PASS 를 줌) -> 배 -> 2의섬 게임코너 (아빠가 딸을 찾아 달라 함) -> 배 -> 3의섬 폭주족 4명
-> 인연다리 -> 열매숲의 딸 (슬리퍼 Lv30) -> 2의섬 게임코너로 저절로 이동 -> 아빠에게 운석 -> 배 -> 1의섬 센터의 이수재 -> 홍련섬"""

from __future__ import annotations

# st.puzzle 이름 -> 세이브 변수 번호 (pret include/constants/vars.h VAR_MAP_SCENE_*)
VARS = {"cinnabar": 0x4071, "celio": 0x4076, "corner": 0x4079, "gang": 0x407B}
TOWNS = ("OneIsland", "TwoIsland", "ThreeIsland")
KANTO = "VermilionCity"
SAILOR = "person at x=8, y=6"               # 세 섬의 배 타는 곳은 같은 지도 (LAYOUT_ISLAND_HARBOR)
GANG = "person at x=9, y=24"                # 앞줄 폭주족. (7..11,27) 을 밟으면 말다툼, (7..11,26) 을 밟으면 YES/NO 뒤 4연전
GANG_X, GANG_STOP_Y = 9, 28                 # 말다툼이 시작되기 바로 아래 칸
LOSTELLE = "person at x=4, y=8"
FATHER = "person at x=5, y=5"


def town(name: str) -> str:
    """이 맵이 있는 섬 (아니면 '')"""
    return next((t for t in TOWNS if name == t or name.startswith(t + "_")), "")


def goal(p: dict) -> str:
    """지금 가야 할 섬. 심부름이 끝났으면 갈색시티 (배 메뉴에 새로 생긴다)"""
    if p["cinnabar"] >= 4:
        return KANTO
    if p["celio"] != 1:                     # 0 = 니시키를 아직 안 만남, 2 = 운석을 전했으니 이수재에게
        return "OneIsland"
    return "ThreeIsland" if p["corner"] == 1 else "TwoIsland"


def ferry_row(here: str, to: str, p: dict) -> int:
    """배 메뉴에서 to 의 줄 (pret EventScript_ChooseDestFrom*: 지금 섬을 뺀 순서, 끝난 뒤엔 맨 위에 갈색시티)"""
    rows = ([KANTO] if p["cinnabar"] >= 4 else []) + [t for t in TOWNS if t != here]
    return rows.index(to)


def line(st) -> str:
    """이 섬에서 지금 할 일 (섬이 아니거나 변수를 못 읽었으면 '')"""
    here, p = town(st.map_name), getattr(st, "puzzle", None) or {}
    if not here or not all(k in p for k in VARS):
        return ""
    from .guide import _hurt
    to, room = goal(p), st.map_name[len(here) + 1:]
    why = " (The ferry goes back to Kanto only after this errand for Celio.)"
    if room == "Harbor":
        if to == here:
            return f"go_to {here}{'_Port' if here == 'ThreeIsland' else ''} (outside)."
        return f"go_to {SAILOR} (the sailor) and press A: he takes you to {to}.{why}"
    if room.startswith("PokemonCenter"):
        if room.endswith("2F"):
            return f"go_to {here}_PokemonCenter_1F (the stairs down)."
        if here == to == "OneIsland":
            return "go_to Bill at x=14, y=6 and press A through all the text" + (
                ": he takes you back to Cinnabar Island." if p["celio"] == 2 else ".")
        return "go_to Nurse and press A through her text to heal." if _hurt(st) else f"you are healed: leave with go_to {here}."
    if room == "JoyfulGameCorner" and to == here:
        if p["corner"] == 3:
            return (f"go_to {FATHER} (Lostelle's father) and press A through the text: he takes the METEORITE. "
                    "Then go back to One Island.")
        return "press A through the text."
    if room == "BerryForest" and to == here:
        return (f"go_to {LOSTELLE} (the lost girl Lostelle) and press A: a wild HYPNO Lv30 attacks, beat it. "
                "Then you both return to Two Island.")
    if room == "BondBridge" and to == here:
        return "go_to ThreeIsland_BerryForest at x=12, y=6 (the forest at the west end of the bridge). Lostelle is there."
    if room == "Port":
        return "go_to NORTH (Three Island)." if to == here else f"go_to ThreeIsland_Harbor (the ferry).{why}"
    if room:
        out = {"BerryForest": "ThreeIsland_BondBridge", "DunsparceTunnel": "ThreeIsland_Port"}.get(
            room, st.map_name.rsplit("_", 1)[0])
        return f"nothing to do in this area now: leave with go_to {out}."
    if to != here:
        return f"go_to {here}_{'Port' if here == 'ThreeIsland' else 'Harbor'} (the way to the ferry to {to}).{why}"
    if here == "OneIsland":
        return f"go_to OneIsland_PokemonCenter_1F: {'Bill waits there to take you home' if p['celio'] == 2 else 'meet Celio'}."
    if here == "TwoIsland":
        return f"go_to TwoIsland_JoyfulGameCorner at x=39, y=9 (the Game Corner in the east).{why}"
    if p["gang"] >= 4:
        return "go_to WEST (Bond Bridge). The lost girl Lostelle is in the Berry Forest at its west end."
    if _hurt(st):
        return "heal first: go_to ThreeIsland_PokemonCenter_1F at x=14, y=27. Four bikers in a row are waiting."
    return (f"go_to {GANG} (the biker gang that blocks the way) and press A: 4 battles in a row against Poison types "
            "(Lv37-39). Ground and Psychic moves are strong.")
