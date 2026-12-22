"""포켓몬스터 파이어레드(영문판 v1.0, 게임코드 BPRE) 메모리 해석.

주소와 구조체 오프셋 출처: pret/pokefirered 디컴파일 저장소
  - symbols 브랜치 pokefirered.sym (전역 변수 주소)
  - include/global.h (SaveBlock1/2), include/pokemon.h (Pokemon, BattlePokemon),
    include/main.h (gMain.inBattle), src/pokemon.c (서브구조체 순서표)
v1.1 롬이나 다른 언어판은 주소가 달라서 이 값으로는 맞지 않는다.
"""

from __future__ import annotations

import re

import struct
import time
from dataclasses import dataclass, field
from typing import Protocol

from .maps import map_name
from .pathing import MapGrid, compress, edge_tiles, neighbours, read_connections, route_to, warp_kind

# ---- 전역 변수 주소 (pokefirered.sym) ------------------------------------
G_SAVE_BLOCK1_PTR = 0x03005008
G_SAVE_BLOCK2_PTR = 0x0300500C
# pret load_save.c COMMON_DATA: gSaveBlock1Ptr, gSaveBlock2Ptr, gPokemonStoragePtr 순서 (4바이트씩).
# pokemon_storage_system.h struct PokemonStorage: currentBox (u8), boxes[14][30] BoxPokemon(80) - boxNames 가 0x8344
# 이므로 boxes 는 정렬 때문에 +4 에서 시작 (4 + 14*30*80 = 0x8344)
G_POKEMON_STORAGE_PTR = 0x03005010
BOXES, IN_BOX, BOX_MON_SIZE = 14, 30, 80
G_MAIN = 0x030030F0
G_MAIN_IN_BATTLE_BYTE = G_MAIN + 0x439  # bit1 = inBattle
G_PLAYER_PARTY_COUNT = 0x02024029
G_PLAYER_PARTY = 0x02024284
G_ENEMY_PARTY = 0x0202402C
G_BATTLE_TYPE_FLAGS = 0x02022B4C
G_BATTLE_MONS = 0x02023BE4
G_TRAINER_OPPONENT = 0x020386AE   # gTrainerBattleOpponent_A (u16): opponents.h 트레이너 번호
G_SPECIES_NAMES = 0x08245EE0  # 11바이트씩
G_MOVE_NAMES = 0x08247094     # 13바이트씩
G_TYPE_NAMES = 0x0824F1A0     # 7바이트씩
G_BATTLE_MOVES = 0x08250C04   # 12바이트씩 (effect, power, type, accuracy, pp, ...)

# 맵 위 사람/물건과 출구 (pokefirered.sym, include/global.fieldmap.h)
G_MAP_HEADER = 0x02036DFC      # struct MapHeader: +0x04 = const struct MapEvents *events
G_OBJECT_EVENTS = 0x02036E38   # struct ObjectEvent[16], 0x24 바이트씩
OBJECT_EVENT_SIZE = 0x24
OBJECT_EVENT_COUNT = 16
MB_COUNTER = 0x80              # pret metatile_behaviors.h: 계산대 너머로 말 걸기
MAP_OFFSET = 7                 # ObjectEvent 좌표는 맵 좌표 + 7
DIR_NAMES = {1: "DOWN", 2: "UP", 3: "LEFT", 4: "RIGHT"}

# include/constants/event_objects.h 의 OBJ_EVENT_GFX_* -> 쉬운 이름
GFX_NAMES = {
    71: "Professor Oak", 72: "your rival", 73: "Bill", 78: "Mr. Fuji", 88: "Mom", 64: "Nurse (heals your Pokemon)",
    68: "shop clerk", 91: "Gym guide", 92: "Poke Ball (item, or a starter in Oak's lab)", 94: "Pokedex",
    95: "small tree (needs CUT)", 96: "cracked rock (needs ROCK SMASH)", 97: "boulder (needs STRENGTH)",
    102: "gym sign", 103: "sign", 104: "trainer tips sign", 105: "clipboard", 109: "Snorlax",
    74: "Lance", 75: "Agatha", 77: "Lorelei", 79: "Bruno", 80: "Brock", 81: "Misty", 82: "Lt. Surge", 83: "Erika",
    84: "Koga", 85: "Sabrina", 86: "Blaine", 87: "Giovanni", 49: "Team Rocket member", 50: "Team Rocket member",
    63: "ship Captain", 98: "Fossil",
    136: "Zapdos", 137: "Moltres", 138: "Articuno", 139: "Mewtwo",   # 전설: 말을 걸면 배틀 (Lv50, 쓰러뜨리면 사라짐)
}


# pret include/constants/event_object_movement.h: NONE, LOOK_AROUND, FACE_UP..FACE_RIGHT, FACE_* 조합, ROTATE_*
STATIC_MOVEMENT = {0, 1, 7, 8, 9, 10} | set(range(13, 27))


def gfx_name(gfx: int) -> str:
    if gfx in GFX_NAMES:
        return GFX_NAMES[gfx]
    if 109 <= gfx <= 150:
        return "Pokemon"
    return "person"


def relative(dx: int, dy: int) -> str:
    """(+3, -2) -> '3 RIGHT, 2 UP'"""
    parts = []
    if dx:
        parts.append(f"{abs(dx)} {'RIGHT' if dx > 0 else 'LEFT'}")
    if dy:
        parts.append(f"{abs(dy)} {'DOWN' if dy > 0 else 'UP'}")
    return ", ".join(parts) or "right here"


POKEMON_SIZE = 100
BATTLE_MON_SIZE = 0x58

# SaveBlock1 오프셋
SB1_POS = 0x0000
SB1_LOCATION = 0x0004
SB1_MONEY = 0x0290
SB1_FLAGS = 0x0EE0
SB1_LAST_HEAL = 0x1C
SB1_VARS = 0x1000   # pret include/global.h SaveBlock1 /*0x1000*/ u16 vars[] (VAR_0x4000 부터)
BAG_POCKETS = (("Items", 0x310, 42), ("Key Items", 0x3B8, 30), ("Poke Balls", 0x430, 13),
               ("TMs & HMs", 0x464, 58), ("Berries", 0x54C, 43))
# SaveBlock2 오프셋
SB2_NAME = 0x000
SB2_ENCRYPTION_KEY = 0xF20
SB2_PLAY_TIME = 0x00E     # pret global.h SaveBlock2: u16 playTimeHours, u8 Minutes, u8 Seconds (play_time.c, 999:59:59 에서 멈춤)
SB2_DEX_OWNED = 0x028     # pret global.h: SaveBlock2 0x018 struct Pokedex, +0x10 owned[52] (전국도감 번호 - 1 비트)

FLAG_BADGE01_GET = 0x820
FLAG_SYS_GAME_CLEAR = 0x82C
FLAGS_BYTES = 0x120  # 플래그 0x000~0x8FF

# 줄거리 진행 플래그 (pret/pokefirered include/constants/flags.h, 맵 스크립트에서 확인)
STORY_FLAGS = {
    "starter": 0x828,           # FLAG_SYS_POKEMON_GET
    "pokedex": 0x829,           # FLAG_SYS_POKEDEX_GET (Oak's Parcel 전달)
    "ss_ticket": 0x234,         # FLAG_GOT_SS_TICKET
    "hm01": 0x237,              # FLAG_GOT_HM01 (Cut)
    # pret flags.h FLAG_FOUGHT_*: 잡거나 쓰러뜨리면 켜짐 (도망치면 안 켜짐). 다시 끄는 스크립트는 없다
    "master_ball": 0x250,
    "tm27": 0x25B,              # FLAG_GOT_TM27 (12번도로 북쪽 관문 2층 소녀: RETURN)       # FLAG_GOT_MASTER_BALL_FROM_SILPH (실프 11층 사장)
    "fought_mewtwo": 0x2BC, "fought_moltres": 0x2BD, "fought_articuno": 0x2BE, "fought_zapdos": 0x2BF,
    # pret flags.h FLAG_HIDE_*: 배틀에서 도망치면 EventScript_MonFlewAway 의 removeobject 로 켜짐 (같은 층에 머무는 동안
    # 새가 안 보임). 층에 다시 들어오면 OnTransition 이 FOUGHT 가 아닐 때 다시 끈다
    "hide_articuno": 0x082, "hide_zapdos": 0x05D, "hide_moltres": 0x052,
    # pret flags.h FLAG_HIDE_*_TM: 아이템 볼을 주우면 켜짐. FRLG 에서 번개/눈보라는 상점에 없다 (줍기만 가능)
    "tm25": 0x19C,              # FLAG_HIDE_POWER_PLANT_TM25 (번개, 무인발전소 (46,37))
    "tm14": 0x1A4,              # FLAG_HIDE_POKEMON_MANSION_B1F_TM14 (눈보라, 포켓몬 저택 B1F (23,4))
    "hm02": 0x238,              # FLAG_GOT_HM02 (공중날기, 16번도로 집의 소녀)
    # pret flags.h FLAG_WORLD_MAP_* (SYS_FLAGS 0x800 + 0x90~): 가 본 마을 = 공중날기로 갈 수 있는 곳
    "map_PalletTown": 0x890, "map_ViridianCity": 0x891, "map_PewterCity": 0x892, "map_CeruleanCity": 0x893,
    "map_LavenderTown": 0x894, "map_VermilionCity": 0x895, "map_CeladonCity": 0x896, "map_FuchsiaCity": 0x897,
    "map_CinnabarIsland": 0x898, "map_IndigoPlateau": 0x899, "map_SaffronCity": 0x89A,
    "hm03": 0x239,              # FLAG_GOT_HM03 (Surf)
    "hm04": 0x23A,              # FLAG_GOT_HM04 (Strength)
    "hideout_giovanni": 0x038,  # FLAG_HIDE_HIDEOUT_GIOVANNI: 로켓 아지트 지오반니를 이기면 사라짐
    "fuji": 0x23C,              # FLAG_RESCUED_MR_FUJI
    "poke_flute": 0x23D,        # FLAG_GOT_POKE_FLUTE
    "tea": 0x2A6,               # FLAG_GOT_TEA
    "silph_freed": 0x053,       # FLAG_HIDE_SILPH_ROCKETS: 실프 11층 지오반니를 이기면 사라짐
    "secret_key": 0x1A8,        # FLAG_HIDE_POKEMON_MANSION_B1F_SECRET_KEY: 열쇠를 주우면 설정
    "snorlax12": 0x054,         # FLAG_HIDE_ROUTE_12_SNORLAX
    "silph_scope": 0x037,       # FLAG_HIDE_SILPH_SCOPE: 아지트 B4F 의 실프스코프 볼을 주우면 설정
    "lapras": 0x246,            # FLAG_GOT_LAPRAS_FROM_SILPH (실프 7층 직원)
    # 사천왕: 이기면 설정, 지면 (overworld.c 화이트아웃 -> EventScript_ResetEliteFour) 모두 지워진다
    "e4_lorelei": 0x4B8, "e4_bruno": 0x4B9, "e4_agatha": 0x4BA, "e4_lance": 0x4BB, "e4_champ": 0x4BC,
}
BADGE_NAMES = ["Boulder", "Cascade", "Thunder", "Rainbow", "Soul", "Marsh", "Volcano", "Earth"]

SURF_ID = 57                   # MOVE_SURF
SURF_GFX = (2, 9)

BATTLE_TYPE_DOUBLE = 1 << 0
BATTLE_TYPE_TRAINER = 1 << 3
BATTLE_TYPE_SAFARI = 1 << 7    # pret include/constants/battle.h

# src/pokemon.c GetSubstruct: personality % 24 -> 서브구조체 0~3 이 놓인 슬롯 위치
SUBSTRUCT_POSITIONS = [
    (0, 1, 2, 3), (0, 1, 3, 2), (0, 2, 1, 3), (0, 3, 1, 2), (0, 2, 3, 1), (0, 3, 2, 1),
    (1, 0, 2, 3), (1, 0, 3, 2), (2, 0, 1, 3), (3, 0, 1, 2), (2, 0, 3, 1), (3, 0, 2, 1),
    (1, 2, 0, 3), (1, 3, 0, 2), (2, 1, 0, 3), (3, 1, 0, 2), (2, 3, 0, 1), (3, 2, 0, 1),
    (1, 2, 3, 0), (1, 3, 2, 0), (2, 1, 3, 0), (3, 1, 2, 0), (2, 3, 1, 0), (3, 2, 1, 0),
]


# ---- Gen3 문자 인코딩 (영문판) -------------------------------------------
def _build_charmap() -> dict[int, str]:
    m = {0x00: " ", 0xFE: "\n", 0xAB: "!", 0xAC: "?", 0xAD: ".", 0xAE: "-", 0xB0: "…",
         0xB1: '"', 0xB2: '"', 0xB3: "'", 0xB4: "'", 0xB5: "♂", 0xB6: "♀", 0xB8: ",",
         0xBA: "/", 0xF0: ":", 0x1B: "é", 0x5C: "(", 0x5D: ")", 0x2D: "&", 0x34: "Lv"}
    for i in range(10):
        m[0xA1 + i] = str(i)
    for i in range(26):
        m[0xBB + i] = chr(ord("A") + i)
        m[0xD5 + i] = chr(ord("a") + i)
    return m


CHARMAP = _build_charmap()


def decode_text(data: bytes) -> str:
    out = []
    for b in data:
        if b == 0xFF:
            break
        out.append(CHARMAP.get(b, "?"))
    return "".join(out).strip()


MOVE_RETURN, MOVE_FRUSTRATION = 216, 218


def _friend_power(moves: list, friendship: int) -> list:
    """pret battle_script_commands.c Cmd_friendshiptodamagecalculation: RETURN 위력 = 친밀도 * 10 / 25,
    FRUSTRATION = (255 - 친밀도) * 10 / 25 (0 이면 1). 기술 표에는 위력 1 로만 적혀 있다"""
    for mv in moves:
        if mv.id == MOVE_RETURN:
            mv.power = max(1, friendship * 10 // 25)
        elif mv.id == MOVE_FRUSTRATION:
            mv.power = max(1, (255 - friendship) * 10 // 25)
    return moves


def status_text(status: int) -> str:
    if status & 0x7:
        return "SLP"
    if status & (1 << 3) or status & (1 << 7):
        return "PSN"
    if status & (1 << 4):
        return "BRN"
    if status & (1 << 5):
        return "FRZ"
    if status & (1 << 6):
        return "PAR"
    return ""


class Reader(Protocol):
    def read(self, addr: int, length: int) -> bytes: ...


def _species_types(sid: int) -> tuple:
    from .gamedata import SPECIES
    s = SPECIES.get(sid)
    return s[1] if s else ()


def is_shiny(personality: int, ot_id: int) -> bool:
    """pret include/pokemon.h GET_SHINY_VALUE: (otId 상위^하위) ^ (personality 상위^하위) < 8 이면 이로치"""
    return ((ot_id >> 16) ^ (ot_id & 0xFFFF) ^ (personality >> 16) ^ (personality & 0xFFFF)) < 8


@dataclass
class Move:
    id: int
    name: str
    pp: int
    power: int = 0
    type: str = ""
    accuracy: int = 100   # 0 = 반드시 맞음 (pret gBattleMoves.accuracy)


@dataclass
class Mon:
    species_id: int
    species: str
    nickname: str
    level: int
    hp: int
    max_hp: int
    status: str
    moves: list[Move] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    # 전투 중에만: 실제 능력치 (atk, def, spe, spa, spd), 능력 변화 단계 (0~12, 6=보통), 특성 번호
    stats: tuple = ()
    stages: tuple = ()
    shiny: bool = False   # pret GET_SHINY_VALUE(otId, personality) < SHINY_ODDS(8)
    ability: int = 0
    # 파티 능력치 (배틀 밖에서도): pret struct Pokemon 0x5A~ atk, def, spe, spa, spd (기술 배치 계산용)
    pstats: tuple = ()

    def line(self) -> str:
        st = f" [{self.status}]" if self.status else ""
        mv = ", ".join(f"{m.name}({m.pp}pp" + (f",{m.type},pow{m.power}" if m.type else "") + ")"
                       for m in self.moves)
        tp = f" <{'/'.join(self.types)}>" if self.types else ""
        name = self.species if self.nickname in ("", self.species.upper(), self.species) else f"{self.nickname}({self.species})"
        return f"{name}{tp} Lv{self.level} HP {self.hp}/{self.max_hp}{st} | {mv}"


INTRO_HINT = ("You are NOT walking around yet: this is the title screen, the opening talk or a menu. "
              "Use press_buttons only. Press A to advance text (START or A on the title screen). Avoid B (it goes back). "
              "On the title menu choose CONTINUE if it is there (it loads your saved game: NEVER pick NEW GAME then, "
              "that starts over). Only when there is no CONTINUE, choose NEW GAME. When asked boy or girl, press A. When a list of names appears (NEW NAME, RED, ...), "
              "press DOWN once and then A to take the ready-made name; do the same for the rival's name. "
              "The opening ends when you stand in your bedroom.")


_PLACE_WORDS = {
    "PlayersHouse": "your house", "RivalsHouse": "your rival's house", "ProfessorOaksLab": "Professor Oak's lab",
    "PokemonCenter": "Pokemon Center", "Mart": "Poke Mart", "Gym": "Gym",
}


def _words(part: str) -> str:
    if part in _PLACE_WORDS:
        return _PLACE_WORDS[part]
    return re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z])", " ", part)


def friendly_location(name: str) -> str:
    """'PalletTown_PlayersHouse_2F' -> 'your bedroom: upstairs (2F) of your house, in Pallet Town'.
    작은 모델이 내부 맵 이름을 잘못 읽어서 (2층인데 1층이라고 함) 쉬운 영어로 풀어 준다."""
    if name == "PalletTown_PlayersHouse_2F":
        return "your bedroom: upstairs (2F) of your house, in Pallet Town. Take the stairs DOWN to reach 1F"
    if name == "PalletTown_PlayersHouse_1F":
        return "the ground floor (1F) of your house, in Pallet Town. Mom is here; the exit door is at the bottom"
    parts = name.split("_")
    floor = ""
    rest = []
    for part in parts[1:]:
        m = re.fullmatch(r"(B?)(\d+)F", part)
        if m:
            n = int(m.group(2))
            floor = (f"basement level {n} ({part})" if m.group(1) else
                     "ground floor (1F)" if n == 1 else "upstairs (2F)" if n == 2 else f"floor {n} ({part})")
        else:
            rest.append(_words(part))
    place = _words(parts[0])
    if not rest and not floor:
        return place
    inside = ", ".join(x for x in [" ".join(rest), floor] if x)
    return f"{inside}, in {place}"


@dataclass
class GameState:
    player_name: str
    map_group: int
    map_num: int
    map_name: str
    x: int
    y: int
    money: int
    badges: list[str]
    game_clear: bool
    party: list[Mon]
    in_battle: bool
    battle_kind: str = ""
    battle_player: Mon | None = None
    battle_enemy: Mon | None = None
    # 2:2 배틀 (pret gBattleMons: 0 우리 왼쪽, 1 상대 왼쪽, 2 우리 오른쪽, 3 상대 오른쪽)
    battle_partner: Mon | None = None
    battle_enemy2: Mon | None = None
    foe_trainer: int = 0    # 트레이너 배틀 상대 번호 (pret opponents.h, 0 = 야생)
    foe_left: tuple = ()    # snapshot() 만: 트레이너 상대의 (남은 마리 수, 전체 마리 수)
    foe_shiny: bool = False  # snapshot() 만: 야생 상대가 이로치인지
    in_intro: bool = False  # 아직 게임 세계에 들어가기 전 (타이틀 / 오프닝 / 메뉴)
    intro_why: str = ""     # 왜 오프닝으로 봤는지 (피드백 진단용)
    story: dict = field(default_factory=dict)  # STORY_FLAGS 이름 -> 설정 여부
    facing: str = ""                            # 플레이어가 보고 있는 방향
    nearby: list = field(default_factory=list)  # 주변 사람/물건/출구 설명 (가까운 순)
    bag: dict = field(default_factory=dict)     # 주머니 이름 -> [(도구 이름, 개수)]
    advice: list = field(default_factory=list)  # advisor 가 계산한 상성/도구/포획 조언
    dex_owned: bytes = b""                      # 도감 '잡음' 비트 (전국도감 번호 - 1)
    puzzle: dict = field(default_factory=dict)  # 맵 퍼즐 상태 (예: 갈색 체육관 쓰레기통 스위치)
    play_time: str = ""                         # 게임 안 플레이 시간 H:MM:SS (사용자 요청: 롬별 타이머)
    heal_map: str = ""                          # 전멸하면 깨어나는 곳 (SaveBlock1 lastHealLocation 의 맵 이름)

    def owns(self, dex_no: int) -> bool:
        """도감에 '잡음'으로 올라 있는지 (파티가 꽉 차서 PC 로 간 경우도)"""
        i = dex_no - 1
        return 0 <= i < len(self.dex_owned) * 8 and bool(self.dex_owned[i // 8] >> (i % 8) & 1)

    def summary(self) -> str:
        if self.in_intro:
            return "Location: not in the game world yet (title screen, opening talk or menus).\n" + INTRO_HINT
        lines = [
            f"Player: {self.player_name} | Money: ${self.money}",
            f"Location: {friendly_location(self.map_name)} [map {self.map_name}] | Position x={self.x}, y={self.y}",
            f"Badges ({len(self.badges)}/8): {', '.join(self.badges) or 'none'}",
            "Party:",
        ]
        lines += [f"  {i + 1}. {m.line()}" for i, m in enumerate(self.party)] or ["  (empty)"]
        if self.in_battle:
            lines.append(f"IN BATTLE ({self.battle_kind})")
            if self.battle_player:
                lines.append(f"  Your active: {self.battle_player.line()}")
            if self.battle_enemy:
                lines.append(f"  Enemy: {self.battle_enemy.line()}")
        else:
            lines.append("Not in battle (overworld or menu)." + (f" You are facing {self.facing}." if self.facing else ""))
            if self.nearby:
                lines.append("Nearby (from your position; to talk or pick up: stand next to it, face it, press A):")
                lines += [f"  - {n}" for n in self.nearby]
        if self.advice:
            lines.append("Advice (computed from the game's own type chart and your bag):")
            lines += [f"  * {a}" for a in self.advice]
        if self.game_clear:
            lines.append("GAME CLEARED (Hall of Fame flag set)")
        return "\n".join(lines)


class FireRedMemory:
    def __init__(self, reader: Reader):
        self.r = reader
        self._species_cache: dict[int, str] = {}
        self._move_cache: dict[int, tuple[str, int, int, int]] = {}
        self._acc_cache: dict[int, int] = {}
        self._grid_cache: dict = {}
        self.bad_tiles: dict = {}  # (group, num) -> 지도상 비었는데 실제로 못 들어간 칸들 (go_to 가 채움)
        self.routes: dict = {}  # go_to 목표 이름(소문자) -> (종류, 방향 목록). surroundings() 가 채움
        self._type_cache: dict[int, str] = {}

    # --- 저수준 ---
    def u8(self, a: int) -> int:
        return self.r.read(a, 1)[0]

    def u32(self, a: int) -> int:
        return struct.unpack("<I", self.r.read(a, 4))[0]

    # --- ROM 테이블 ---
    def species_name(self, sid: int) -> str:
        if sid not in self._species_cache:
            self._species_cache[sid] = decode_text(self.r.read(G_SPECIES_NAMES + 11 * sid, 11)) if 0 < sid < 412 else f"#{sid}"
        return self._species_cache[sid]

    def type_name(self, tid: int) -> str:
        if tid not in self._type_cache:
            self._type_cache[tid] = decode_text(self.r.read(G_TYPE_NAMES + 7 * tid, 7)) if tid < 18 else f"type{tid}"
        return self._type_cache[tid]

    def move_info(self, mid: int) -> tuple[str, int, int, int]:
        """(이름, 위력, 타입번호, 최대PP)"""
        if mid not in self._move_cache:
            if not 0 < mid < 355:
                self._move_cache[mid] = (f"move{mid}", 0, 0, 0)
            else:
                name = decode_text(self.r.read(G_MOVE_NAMES + 13 * mid, 13))
                d = self.r.read(G_BATTLE_MOVES + 12 * mid, 12)
                self._move_cache[mid] = (name, d[1], d[2], d[4])
                self._acc_cache[mid] = d[3]
        return self._move_cache[mid]

    def _move(self, mid: int, pp: int) -> Move:
        name, power, tid, _ = self.move_info(mid)
        return Move(mid, name, pp, power, self.type_name(tid), getattr(self, "_acc_cache", {}).get(mid, 100))

    # --- 포켓몬 ---
    @staticmethod
    def box_species(raw: bytes) -> int:
        """BoxPokemon(80바이트) 의 종 번호 (0 = 빈 칸). 성장 서브구조의 첫 u16"""
        personality, ot_id = struct.unpack_from("<II", raw, 0)
        if personality == 0 and ot_id == 0:
            return 0
        key = personality ^ ot_id
        g = SUBSTRUCT_POSITIONS[personality % 24][0] * 12
        return (struct.unpack_from("<I", raw, 0x20 + g)[0] ^ key) & 0xFFFF

    def read_boxes(self) -> tuple[int, list]:
        """(지금 박스 번호, [(박스, 칸, 종 번호)]) - 빈 칸은 뺀다"""
        base = self.u32(G_POKEMON_STORAGE_PTR)
        if not (0x02000000 <= base < 0x02040000):
            return 0, []
        raw = self.r.read(base, 4 + BOXES * IN_BOX * BOX_MON_SIZE)
        out = []
        for b in range(BOXES):
            for i in range(IN_BOX):
                off = 4 + (b * IN_BOX + i) * BOX_MON_SIZE
                sp = self.box_species(raw[off:off + BOX_MON_SIZE])
                if 0 < sp < 440:
                    out.append((b, i, sp))
        return raw[0], out

    def decode_party_mon(self, raw: bytes) -> Mon | None:
        personality, ot_id = struct.unpack_from("<II", raw, 0)
        if personality == 0 and ot_id == 0:
            return None
        key = personality ^ ot_id
        enc = raw[0x20:0x50]
        dec = b"".join(struct.pack("<I", struct.unpack_from("<I", enc, i)[0] ^ key) for i in range(0, 48, 4))
        pos = SUBSTRUCT_POSITIONS[personality % 24]
        growth = dec[pos[0] * 12: pos[0] * 12 + 12]
        attacks = dec[pos[1] * 12: pos[1] * 12 + 12]
        species = struct.unpack_from("<H", growth, 0)[0]
        if species == 0:
            return None
        moves_ids = struct.unpack_from("<4H", attacks, 0)
        pps = attacks[8:12]
        status, level = struct.unpack_from("<IB", raw, 0x50)
        hp, max_hp = struct.unpack_from("<HH", raw, 0x56)
        return Mon(
            species_id=species,
            species=self.species_name(species),
            nickname=decode_text(raw[0x08:0x12]),
            level=level, hp=hp, max_hp=max_hp, status=status_text(status),
            moves=_friend_power([self._move(m, p) for m, p in zip(moves_ids, pps) if m], growth[9]),
            types=list(_species_types(species)),
            shiny=is_shiny(personality, ot_id),
            pstats=struct.unpack_from("<5H", raw, 0x5A) if len(raw) >= 0x64 else (),
        )

    def decode_battle_mon(self, raw: bytes) -> Mon | None:
        species = struct.unpack_from("<H", raw, 0x00)[0]
        if species == 0:
            return None
        moves_ids = struct.unpack_from("<4H", raw, 0x0C)
        pps = raw[0x24:0x28]
        hp, level, _friend, max_hp = struct.unpack_from("<HBBH", raw, 0x28)
        status = struct.unpack_from("<I", raw, 0x4C)[0]
        types = [self.type_name(raw[0x21])]
        if raw[0x22] != raw[0x21]:
            types.append(self.type_name(raw[0x22]))
        return Mon(
            species_id=species, species=self.species_name(species),
            nickname=decode_text(raw[0x30:0x3B]), level=level, hp=hp, max_hp=max_hp,
            status=status_text(status),
            moves=_friend_power([self._move(m, p) for m, p in zip(moves_ids, pps) if m], _friend),
            types=types,
            # pret struct BattlePokemon: +0x02 attack, defense, speed, spAttack, spDefense / +0x18 statStages[8] / +0x20 ability
            stats=struct.unpack_from("<5H", raw, 0x02), stages=tuple(raw[0x18:0x20]), ability=raw[0x20],
        )

    def flag(self, sb1: int, flag_id: int) -> bool:
        return bool(self.u8(sb1 + SB1_FLAGS + flag_id // 8) >> (flag_id % 8) & 1)

    # --- 주변: 사람/물건 (gObjectEvents) 과 출구 (현재 맵 헤더의 warp 이벤트) ---
    def player_facing(self) -> str:
        """플레이어가 보는 방향 (UP/DOWN/LEFT/RIGHT). 못 읽으면 ''."""
        try:
            raw = self.r.read(G_OBJECT_EVENTS, OBJECT_EVENT_SIZE * OBJECT_EVENT_COUNT)
        except Exception:
            return ""
        for i in range(OBJECT_EVENT_COUNT):
            o = raw[i * OBJECT_EVENT_SIZE:(i + 1) * OBJECT_EVENT_SIZE]
            if o[0] & 1 and o[2] & 1:
                return DIR_NAMES.get(o[0x18] & 0xF, "")
        return ""

    def _offscreen_people(self, px: int, py: int, radius: int, live_ids: set[int]) -> list:
        """pret struct MapEvents / ObjectEventTemplate (0x18 바이트): localId, gfx, kind, x(+4), y(+6), flagId(+0x14)"""
        events = self.u32(G_MAP_HEADER + 4)
        if not 0x08000000 <= events < 0x0A000000:
            return []
        ev = self.r.read(events, 8)
        count, ptr = ev[0], struct.unpack_from("<I", ev, 4)[0]
        if not (0 < count <= 64 and 0x08000000 <= ptr < 0x0A000000):
            return []
        raw = self.r.read(ptr, 0x18 * count)
        sb1 = self.u32(G_SAVE_BLOCK1_PTR)
        flags = self.r.read(sb1 + SB1_FLAGS, FLAGS_BYTES)
        out = []
        for j in range(count):
            t = raw[j * 0x18:(j + 1) * 0x18]
            local_id, gfx, kind = t[0], t[1], t[2]
            x, y = struct.unpack_from("<hh", t, 4)
            flag = struct.unpack_from("<H", t, 0x14)[0]
            if kind != 0 or local_id in live_ids:
                continue
            if flag and flag // 8 < len(flags) and flags[flag // 8] >> (flag % 8) & 1:
                continue  # 숨김 플래그가 켜져 있음 = 지금은 없는 사람/물건
            dist = abs(x - px) + abs(y - py)
            # 피드백(스크린샷): 달맞이산 B2F 동쪽 (40,13) 에서 화석(13,7)이 14칸 밖이라 막힘으로 안 쳐서 (5,10) 사다리가
            # '열림' 으로 보임 -> 그쪽으로 가다 화석이 보이면 길이 사라지고 가까운 사다리로 올라가 맴돎. 제자리에 서 있는
            # 사람/물건(움직이지 않는 movementType)은 멀어도 길 계산에 넣는다
            if dist <= radius or t[9] in STATIC_MOVEMENT:
                out.append((x, y, dist, gfx_name(gfx)))
        return out

    def _step_warp_tiles(self, grid) -> set:
        events = self.u32(G_MAP_HEADER + 4)
        if not 0x08000000 <= events < 0x0A000000:
            return set()
        ev = self.r.read(events, 0x14)
        count, ptr = ev[1], struct.unpack_from("<I", ev, 8)[0]
        if not (0 < count <= 64 and 0x08000000 <= ptr < 0x0A000000):
            return set()
        raw = self.r.read(ptr, 8 * count)
        out = set()
        for j in range(count):
            wx, wy = struct.unpack_from("<hh", raw, j * 8)
            if grid.inside(wx, wy) and warp_kind(grid.behavior(wx, wy)) == "step":
                out.add((wx, wy))
        return out

    def surroundings(self, group: int, num: int, px: int, py: int, radius: int = 14, limit: int = 10):
        found: list[tuple[int, str]] = []
        objs: list[tuple[int, int, int, str]] = []
        far_live: list[tuple[int, int, int, str]] = []
        edges: list[str] = []
        facing = ""
        player_z = None
        live_ids: set[int] = set()
        boulders: set[tuple[int, int]] = set()
        self.boulders = boulders
        raw = self.r.read(G_OBJECT_EVENTS, OBJECT_EVENT_SIZE * OBJECT_EVENT_COUNT)
        for i in range(OBJECT_EVENT_COUNT):
            o = raw[i * OBJECT_EVENT_SIZE:(i + 1) * OBJECT_EVENT_SIZE]
            if not o[0] & 1:          # active
                continue
            if o[2] & 1:              # isPlayer
                facing = DIR_NAMES.get(o[0x18] & 0xF, "")
                self.surfing = o[5] in SURF_GFX  # event_objects.h OBJ_EVENT_GFX_RED_SURF 2 / GREEN_SURF 9
                player_z = o[0x0B] & 0xF  # currentElevation (pret struct ObjectEvent +0x0B, 낮은 4비트)
                continue
            if o[9] != num or o[10] != group:
                continue
            live_ids.add(o[8])        # 게임이 이미 띄운 사람 (보이지 않게 해 둔 사람도)
            if o[1] >> 5 & 1:         # invisible
                continue
            ox, oy = struct.unpack_from("<hh", o, 0x10)
            ox, oy = ox - MAP_OFFSET, oy - MAP_OFFSET
            if o[5] == 97:            # OBJ_EVENT_GFX_PUSHABLE_BOULDER: 챔피언로드 바위 밀기 (boulders.py)
                boulders.add((ox, oy))
            dist = abs(ox - px) + abs(oy - py)
            if dist > radius:
                # 목록엔 안 넣지만 길 계산/go_to 에는 쓴다. 피드백(game2): 갈색 체육관 입구 (5,19) 에서 17칸 위 서지
                # (5,2) 가 빠져 공략의 'go_to Lt. Surge' 가 no route
                far_live.append((ox, oy, dist, gfx_name(o[5])))
                continue
            objs.append((ox, oy, dist, gfx_name(o[5])))
        # 화면 밖 인물은 게임이 메모리에서 지운다 (피드백: 연구소 (11,11) 에서 8칸 위 오크가 목록에 없어
        # 'go_to Professor Oak' -> no route). 맵 데이터(ROM)의 인물 배치를 읽어 숨김 플래그가 꺼진 사람을 더한다
        try:
            objs += self._offscreen_people(px, py, radius, live_ids)
        except Exception:
            pass

        # 실제로 걸어갈 수 있는 길 (맵 충돌 정보). 못 읽으면 예전처럼 방향만 알려 준다
        grid = reach = None
        try:
            grid = MapGrid.read(self.r, G_MAP_HEADER, self._grid_cache)
            if grid is not None:
                grid.can_surf = bool(getattr(self, "can_surf", False))
                now = time.time()
                bad = getattr(self, "bad_tiles", {}).get((group, num), {})
                blocked = {(o[0], o[1]) for o in objs + far_live} | {t for t, until in bad.items() if until > now}
                # 피드백(game2): 1F 에서 (5,6) 사다리로 가는 경로가 중간의 다른 사다리 (19,14) 를 밟고 지나가
                # B1F 로 떨어짐 -> 다시 올라와 또 떨어지는 순환. 밟으면 이동하는 칸(사다리/구멍)은 목적지일 때만 밟는다
                blocked |= self._step_warp_tiles(grid) - {(px, py)}
                reach = grid.routes(px, py, blocked, start_z=player_z)
                tmp_bad = {t for t, until in bad.items() if until > now}
                if tmp_bad:
                    # 피드백(game4): 블루시티 체육관 이슬 앞 (8,8) 에서 출구가 'no walkable path'. 원작 맵으로는 길이 있음
                    # (7번 줄 -> 오른쪽 기둥 -> 아래). 트레이너가 다가오며 막았던 칸을 잠깐 '못 가는 칸'으로 기억해 하나뿐인
                    # 통로가 끊긴 것. 잠깐 피하는 칸 때문에 아예 못 가게 되진 않게, 그 칸을 빼고 다시 찾은 길로 채운다
                    free = grid.routes(px, py, blocked - tmp_bad, start_z=player_z)
                    for xy, path in free.items():
                        if xy not in tmp_bad:
                            reach.setdefault(xy, path)
                self.reach, self.reach_from = reach, (px, py)
        except Exception:
            grid = reach = None

        last: list = [None]  # way() 가 마지막으로 찾은 경로 (go_to 용)
        self.routes = {}

        def remember(kind, *names):
            if last[0] is not None:
                for n in names:
                    self.routes.setdefault(n.lower(), (kind, last[0]))
            last[0] = None

        def way(targets, final=None, near=False, finals=None):
            """경로 설명. near: 목표 옆 칸까지 가서 바라보기"""
            if reach is None:
                return ""
            if near:
                best = None
                for (t, face) in targets:
                    p = reach.get(t)
                    if p is not None and (best is None or len(p) < len(best[0])):
                        best = (p, face)
                if best is None:
                    return "; no walkable path from here"
                last[0] = best[0] + [best[1]]  # 마지막 한 걸음 = 그쪽을 바라봄
                return f"; to talk: {compress(best[0]) + ', ' if best[0] else ''}then face {best[1]} and press A"
            path = None
            if finals:  # 화살표 출구: 그 칸까지 가서 화살표 방향으로 한 걸음 더
                for t in targets:
                    p = reach.get(t)
                    if p is None:
                        continue
                    f = finals.get(t)
                    p = p + ([f] if f in ("UP", "DOWN", "LEFT", "RIGHT") else [])
                    if p and (path is None or len(p) < len(path)):
                        path = p
            else:
                path = route_to(reach, targets, final)
            if path is None:  # 목표 칸 자체가 막힌 칸(문)일 수 있음: 옆 칸에서 들어간다
                for (tx, ty) in targets:
                    for (nb, face) in neighbours(tx, ty):
                        p = reach.get(nb)
                        if p is not None and (path is None or len(p) + 1 < len(path)):
                            path = p + [face]
            if path is None:
                return "; no walkable path from here"
            last[0] = path
            return f"; walk: {compress(path)}"

        STEP = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}

        def talk_spots(ox, oy):
            """옆 칸 + 계산대 너머 칸. pret field_control_avatar.c: 바라본 칸이 MB_COUNTER(0x80) 면 한 칸 더 너머의
            사람과 말한다 (피드백: 포켓몬센터 간호사 'no walkable path' -> 'go_to Nurse' 40번)"""
            spots = neighbours(ox, oy)
            if grid is not None:
                for (nx, ny), face in list(spots):
                    try:
                        counter = grid.inside(nx, ny) and grid.behavior(nx, ny) == MB_COUNTER
                    except Exception:
                        counter = False
                    if counter:
                        dx, dy = STEP[face]
                        spots.append(((nx - dx, ny - dy), face))
            return spots

        for ox, oy, dist, name in objs:
            found.append((dist, f"{name} at x={ox}, y={oy} ({relative(ox - px, oy - py)}"
                                f"{way(talk_spots(ox, oy), near=True)})"))
            remember("talk", name, f"{name} at x={ox}, y={oy}")
        for ox, oy, dist, name in far_live:
            way(talk_spots(ox, oy), near=True)
            remember("talk", name, f"{name} at x={ox}, y={oy}")
        # 표지판/PC/기계 (pret BgEvent, 12바이트: x, y, elevation, kind). 피드백(game3): 빌의 집에서 '기계(PC)를
        # 쓰라' 는데 PC 가 목록에 없어 위아래만 왕복 -> 가까운 것은 말 걸 수 있는 목표로 넣는다
        try:
            events = self.u32(G_MAP_HEADER + 4)
            if 0x08000000 <= events < 0x0A000000:
                ev = self.r.read(events, 0x14)
                bg_count, bg_ptr = ev[3], struct.unpack_from("<I", ev, 0x10)[0]
                if 0 < bg_count <= 64 and 0x08000000 <= bg_ptr < 0x0A000000:
                    braw = self.r.read(bg_ptr, 12 * bg_count)
                    for j in range(bg_count):
                        bx, by, _bz, bkind = struct.unpack_from("<hhBB", braw, j * 12)
                        dist = abs(bx - px) + abs(by - py)
                        if bkind > 4:   # 5 이상 = 숨은 도구/비밀기지
                            continue
                        # kind 1~4 = 그 방향을 보고 있을 때만 반응 (pret BG_EVENT_PLAYER_FACING_NORTH/SOUTH/EAST/WEST).
                        # 피드백(game3/4): 저택 1F 석상 (5,5) 는 NORTH 전용인데 위쪽 (5,4) 에서 아래를 보고 A 만 반복
                        need = {1: "UP", 2: "DOWN", 3: "RIGHT", 4: "LEFT"}.get(bkind)
                        spots = [t for t in talk_spots(bx, by) if need is None or t[1] == need]
                        desc = (f"sign or machine at x={bx}, y={by} ({relative(bx - px, by - py)}"
                                f"{way(spots, near=True)})")
                        if dist <= 8:
                            found.append((dist, desc))
                        # 먼 것도 go_to 경로는 남긴다. 피드백(game1~4): 갈색 체육관 스위치 쓰레기통이 9칸 이상
                        # 떨어져 있어 공략의 'go_to sign or machine at x=9, y=12' 가 no route -> 입구에서 맴돔
                        remember("talk", f"sign or machine at x={bx}, y={by}", f"sign at x={bx}, y={by}")
        except Exception:
            pass

        events = self.u32(G_MAP_HEADER + 4)
        if 0x08000000 <= events < 0x0A000000:
            ev = self.r.read(events, 0x14)
            warp_count = ev[1]
            warps_ptr = struct.unpack_from("<I", ev, 8)[0]
            if 0 < warp_count <= 64 and 0x08000000 <= warps_ptr < 0x0A000000:
                wraw = self.r.read(warps_ptr, 8 * warp_count)
                groups: dict[tuple, list[tuple[int, int]]] = {}
                for j in range(warp_count):
                    wx, wy, _elev, _wid, wnum, wgroup = struct.unpack_from("<hhBBBB", wraw, j * 8)
                    dest = "the previous area" if (wnum, wgroup) == (0x7F, 0x7F) else map_name(wgroup, wnum)
                    groups.setdefault((dest, wy), []).append((wx, wy))
                # 피드백(game1/4): 15번도로 관문 서쪽 문 (1,6) 과 동쪽 문 (11,6) 이 같은 줄, 같은 목적지라 한 출구로 묶임 ->
                # 동쪽 문 위에서 'Route15 at x=1, y=6' 이 'RIGHT 1' (들어온 문) 이 됨. 붙어 있지 않은 칸은 다른 출구로 나눈다
                split: dict[tuple, list[tuple[int, int]]] = {}
                for (dest, wy), tiles in groups.items():
                    run = 0
                    for t in sorted(set(tiles)):
                        key = (dest, wy, run)
                        if split.get(key) and t[0] - split[key][-1][0] > 1:
                            run += 1
                            key = (dest, wy, run)
                        split.setdefault(key, []).append(t)
                groups = {k: v for k, v in split.items()}
                # 출구 칸의 실제 동작 (메타타일 behavior). 이벤트에 출구로 적혀 있어도 작동하지 않는 칸이 있다
                # (피드백: 집 1층 매트 (4,8)(5,8) 중 (4,8) 만 SOUTH_ARROW_WARP -> (5,8) 에서 DOWN 만 반복)
                kinds = {}
                if grid is not None:
                    for tiles in groups.values():
                        for (tx, ty) in tiles:
                            if grid.inside(tx, ty):
                                kinds[(tx, ty)] = warp_kind(grid.behavior(tx, ty))
                trust = any(k is not None for k in kinds.values())  # 하나도 안 보이면 behavior 를 못 읽은 것
                for (dest, wy, _run), tiles in groups.items():
                    if trust:
                        tiles = [t for t in tiles if kinds.get(t) is not None]
                        if not tiles:
                            continue
                    xs = sorted(t[0] for t in tiles)
                    # 가장 가까운 칸 기준으로 방향을 알려 준다
                    nx = min(xs, key=lambda v: abs(v - px))
                    dist = abs(nx - px) + abs(wy - py)
                    where = f"x={xs[0]}" if len(xs) == 1 else f"x={xs[0]}..{xs[-1]}"
                    here = kinds.get((px, py)) if (px, py) in tiles else None
                    if dist == 0 and here == "step" and reach:
                        # 피드백(스크린샷): 달맞이산 B1F 사다리 (17,5)(22,18) 위에 도착한 채로 go_to -> 'DOWN 0' 반복.
                        # 사다리/구멍처럼 밟으면 이동하는 칸은 위에 서 있어서는 작동하지 않는다: 내려섰다가 다시 밟는다
                        back = {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT"}
                        off = next((d for d, dx, dy in (("DOWN", 0, 1), ("UP", 0, -1), ("LEFT", -1, 0), ("RIGHT", 1, 0))
                                    if reach.get((px + dx, py + dy)) == [d]), None)
                        if off:
                            found.append((-1, f"You are standing ON the EXIT to {dest} (a ladder/hole works only when you "
                                              f"step onto it): walk {off} 1, then {back[off]} 1 to use it"))
                            last[0] = [off, back[off]]
                            remember("exit", dest, *(f"{dest} at x={tx}, y={wy}" for tx in xs))
                            continue
                    if dist == 0 and (not trust or here):  # 출구 매트: 올라선 뒤 화살표 방향으로 한 번 더
                        d = here if here in ("UP", "DOWN", "LEFT", "RIGHT") else "DOWN"
                        found.append((-1, f"You are standing ON the EXIT to {dest}: walk {d} 1 more step to go through it"
                                          + ("" if trust else " (an exit on a top or side wall needs UP/LEFT/RIGHT instead)")))
                        last[0] = [d]
                        # 피드백(game3/4): 아지트 B3F 계단 (18,2) 위에서 공략의 'RocketHideout_B2F at x=18, y=2' 가 이름이
                        # 기록되지 않아 no route 반복 -> 좌표 이름도 같은 길로 기록
                        remember("exit", dest, *(f"{dest} at x={tx}, y={wy}" for tx in xs))
                        continue
                    finals = {t: kinds.get(t) for t in tiles}
                    found.append((dist, f"EXIT (door/stairs/mat) at {where}, y={wy} -> {dest} "
                                        f"({relative(nx - px, wy - py)}{way(tiles, finals=finals)})"))
                    # 같은 곳으로 가는 출구가 여럿 (달맞이산 사다리): 'MtMoon_B1F at x=5, y=6' 처럼 집어서 갈 수 있게
                    remember("exit", dest, *(f"{dest} at x={tx}, y={wy}" for tx in xs))
        if grid is not None and reach is not None:  # 맵 끝으로 이어지는 길 (Route 1 등)
            try:
                conns = read_connections(self.r, G_MAP_HEADER)
            except Exception:
                conns = []
            for direction, cg, cn in conns:
                tiles, final = edge_tiles(grid, direction)
                path = route_to(reach, tiles, final)
                dest = map_name(cg, cn)
                if path is None:
                    edges.append(f"MAP EDGE {direction} -> {dest}: no walkable path from here")
                else:
                    edges.append(f"MAP EDGE {direction} -> {dest}; walk: {compress(path)}")
                    last[0] = path
                    remember("exit", direction, f"MAP EDGE {direction}", dest)
        found.sort(key=lambda t: t[0])
        # 출구는 멀어도 전부 남긴다. 피드백(스크린샷): 달맞이산 B2F (31,13) 에서 진짜 길인 (5,10) 사다리가 26칸 떨어져
        # 가까운 사람/아이템 10개에 밀려 목록에서 빠짐 -> 공략이 '목록에서 사다리를 찾아라' 로 바뀌고, 가장 가까운
        # (방금 내려온) 사다리로 올라가 B1F (17,5) <-> B2F (31,11) 를 4판이 같이 맴돎
        exits = [t for t in found if t[1].startswith(("EXIT", "You are standing ON"))]
        others = [t for t in found if t not in exits][:max(limit - len(exits), 4)]
        return facing, [t[1] for t in sorted(exits + others, key=lambda t: t[0])] + edges

    # --- 전체 상태 ---
    MISREAD_RETRIES = 3  # 오프닝/이상한 위치로 읽히면 몇 번 더 읽어 보나

    def snapshot(self) -> GameState:
        """방송 화면용 (show.py): 지금 메모리 그대로 한 번만. 길 찾기, 가방, 조언처럼 무거운 부분은 건너뛴다"""
        return self._read_state(light=True)

    def state(self) -> GameState:
        """게임은 에뮬레이터에서 계속 돌아가고, 문을 지나 맵이 바뀌는 순간에는 세이브 블록이 다른 메모리로
        옮겨진다. 그 순간에 읽으면 'Unknown(-1,-1) (772,0)' 같은 엉터리가 나온다 (피드백 game1/game4).
        그래서 포인터가 읽는 동안 바뀌었거나 게임 밖처럼 읽히면 몇 프레임 기다렸다 다시 읽는다."""
        st = None
        for i in range(self.MISREAD_RETRIES + 1):
            if i:
                wait = getattr(self.r, "wait", None)
                if wait is not None:
                    try:
                        wait(8)
                    except Exception:
                        pass
            ptrs = (self.u32(G_SAVE_BLOCK1_PTR), self.u32(G_SAVE_BLOCK2_PTR))
            st = self._read_state()
            if ptrs == (self.u32(G_SAVE_BLOCK1_PTR), self.u32(G_SAVE_BLOCK2_PTR)) and not st.in_intro:
                return st
        return st

    def _read_state(self, light: bool = False) -> GameState:
        sb1 = self.u32(G_SAVE_BLOCK1_PTR)
        sb2 = self.u32(G_SAVE_BLOCK2_PTR)
        x, y = struct.unpack("<hh", self.r.read(sb1 + SB1_POS, 4))
        group, num = struct.unpack("<bb", self.r.read(sb1 + SB1_LOCATION, 2))
        money = self.u32(sb1 + SB1_MONEY) ^ self.u32(sb2 + SB2_ENCRYPTION_KEY)
        try:
            all_flags = self.r.read(sb1 + SB1_FLAGS, FLAGS_BYTES)
        except Exception:
            all_flags = b""
        flag_bytes = self.r.read(sb1 + SB1_FLAGS + FLAG_BADGE01_GET // 8, 2)
        badges = [BADGE_NAMES[i] for i in range(8) if flag_bytes[0] >> i & 1]
        game_clear = bool(flag_bytes[(FLAG_SYS_GAME_CLEAR - FLAG_BADGE01_GET) // 8] >> (FLAG_SYS_GAME_CLEAR % 8) & 1)

        count = min(self.u8(G_PLAYER_PARTY_COUNT), 6)
        party_raw = self.r.read(G_PLAYER_PARTY, POKEMON_SIZE * max(count, 1))
        party = [m for i in range(count)
                 if (m := self.decode_party_mon(party_raw[i * POKEMON_SIZE:(i + 1) * POKEMON_SIZE]))]

        in_battle = bool(self.u8(G_MAIN_IN_BATTLE_BYTE) >> 1 & 1)
        # 새 게임 전/오프닝 중에는 세이브 블록이 비어 있어서 0번 맵(BattleColosseum_2P), 좌표 (0,0) 으로 읽힌다
        player_name = decode_text(self.r.read(sb2 + SB2_NAME, 8)) if 0x02000000 <= sb2 < 0x02040000 else ""
        intro_why = ("save data not loaded" if not 0x02000000 <= sb1 < 0x02040000 else
                     "map 0 at (0,0)" if (group == 0 and num == 0 and x == 0 and y == 0) else
                     # 피드백: game1 이 'Unknown(-1,-1) (772,0)' 으로 읽힘 -> 게임 세계에서는 나올 수 없는 위치
                     "location unreadable" if (group < 0 or num < 0 or not -8 <= x <= 512 or not -8 <= y <= 512) else
                     "player name empty" if not player_name else "")
        in_intro = bool(intro_why)
        st = GameState(
            player_name=player_name,
            map_group=group, map_num=num, map_name="Intro" if in_intro else map_name(group, num), x=x, y=y,
            money=money, badges=badges, game_clear=game_clear, party=party, in_battle=in_battle and not in_intro,
            in_intro=in_intro, intro_why=intro_why,
            story={} if in_intro or not all_flags else
            {k: bool(all_flags[f // 8] >> (f % 8) & 1) for k, f in STORY_FLAGS.items()},
        )
        if not in_intro:
            try:
                h, mi, se = struct.unpack("<HBB", self.r.read(sb2 + SB2_PLAY_TIME, 4))
                if mi < 60 and se < 60:
                    st.play_time = f"{h}:{mi:02d}:{se:02d}"
            except Exception:
                pass
        if not in_intro:
            # pret include/global.h SaveBlock1 /*0x1C*/ struct WarpData lastHealLocation (s8 mapGroup, s8 mapNum)
            # 피드백(game3): 갈색시티 센터를 안 들러서 상트앤호에서 전멸하면 꽃님시티로 돌아감
            try:
                hg, hn = struct.unpack("<bb", self.r.read(sb1 + SB1_LAST_HEAL, 2))
                st.heal_map = map_name(hg, hn)
            except Exception:
                pass
        if not in_intro:
            try:
                st.dex_owned = bytes(self.r.read(sb2 + SB2_DEX_OWNED, 52))
            except Exception:
                pass
        if st.map_name == "VermilionCity_Gym" and all_flags:
            # pret data/maps/VermilionCity_Gym/scripts.inc: 스위치 번호는 VAR_TEMP_0/1 (SaveBlock1 vars[0], vars[1],
            # include/global.h /*0x1000*/), 첫 스위치를 찾으면 FLAG_TEMP_1, 둘 다 찾으면 FLAG 0x264.
            # 쓰레기통 번호 1..15 의 위치는 bg_events: x = 1,3,5,7,9 / y = 10,12,14 (번호 순서대로 줄마다 5개)
            try:
                sw1, sw2 = struct.unpack("<HH", self.r.read(sb1 + SB1_VARS, 4))
                st.puzzle = {"switch1": sw1, "switch2": sw2,
                             "found_first": bool(all_flags[0] >> 1 & 1),
                             "found_both": bool(all_flags[0x264 // 8] >> (0x264 % 8) & 1)}
            except Exception:
                pass
        if st.map_name == "Route25" and all_flags:
            # 피드백(game2/4): 이미 이긴 트레이너들만 차례로 찾아다녀 게임 시간 5시간 동안 레벨이 그대로
            from .guide import ROUTE25_TRAINERS
            st.puzzle = {"beaten": {xy for xy, t in ROUTE25_TRAINERS.items()
                                    if all_flags[(0x500 + t) // 8] >> ((0x500 + t) % 8) & 1}}
        if st.map_name in ("VermilionCity", "Route11") and all_flags:
            from .guide import ROUTE11_TRAINERS
            st.puzzle = {"r11_beaten": {xy for xy, t in ROUTE11_TRAINERS.items()
                                        if all_flags[(0x500 + t) // 8] >> ((0x500 + t) % 8) & 1}}
        if st.map_name == "RocketHideout_B4F" and all_flags:
            # pret RocketHideout_B4F/scripts.inc: 문 앞 단원 GRUNT_16 (16,14) / GRUNT_17 (19,14) 둘 다 이겨야 바리케이드
            # (17~18, 12~13) 가 열린다. 트레이너 플래그 = TRAINER_FLAGS_START 0x500 + 트레이너 번호 (opponents.h)
            beaten = lambda f: bool(all_flags[f // 8] >> (f % 8) & 1)
            st.puzzle = {"door_grunt_16_14": beaten(0x500 + 366), "door_grunt_19_14": beaten(0x500 + 367),
                         "giovanni": beaten(0x500 + 348)}
        if st.map_name in ("SilphCo_3F", "SilphCo_5F", "SilphCo_11F") and all_flags:
            # pret data/scripts/silphco_doors.inc: 층마다 OnLoad 에서 FLAG_SILPH_*_DOOR 가 없으면 문을 setmetatile 로 닫는다.
            # 카드키로 연 문 = flags.h FLAG_SILPH_3F_DOOR_2 0x27D, 5F_DOOR_2 0x281, 11F_DOOR 0x28D
            f = {"SilphCo_3F": 0x27D, "SilphCo_5F": 0x281, "SilphCo_11F": 0x28D}[st.map_name]
            st.puzzle = {"door_open": bool(all_flags[f // 8] >> (f % 8) & 1)}
        if st.map_name.startswith("PokemonMansion_") and all_flags:
            # pret data/scripts/pokemon_mansion.inc: 석상 스위치 하나 (FLAG_POKEMON_MANSION_SWITCH_STATE 0x26C) 가 모든 층의
            # 벽을 바꾼다 (OnLoad PressSwitch_<층>)
            f = 0x26C
            st.puzzle = {"switch": bool(all_flags[f // 8] >> (f % 8) & 1)}
        if st.map_name == "CinnabarIsland_Gym" and all_flags:
            # pret CinnabarIsland_Gym OnLoad: FLAG_CINNABAR_GYM_QUIZ_1..6 (0x265, 0x267..0x26B) 가 켜진 문만 열린다
            st.puzzle = {"quiz": [bool(all_flags[f // 8] >> (f % 8) & 1)
                                  for f in (0x265, 0x267, 0x268, 0x269, 0x26A, 0x26B)]}
        if st.map_name == "RocketHideout_B1F" and all_flags:
            # pret RocketHideout_B1F OnLoad: GRUNT_12 (21,27) 을 이기기 전까지 엘리베이터 쪽과 계단 쪽 사이 바리케이드
            f = 0x500 + 362
            st.puzzle = {"grunt_21_27": bool(all_flags[f // 8] >> (f % 8) & 1)}
        if st.map_name.startswith("SSAnne_") and not in_intro:
            # pret SSAnne_2F_Corridor/scripts.inc: 라이벌을 이기면 VAR_MAP_SCENE_S_S_ANNE_2F_CORRIDOR (0x405B) = 1
            try:
                v = struct.unpack("<H", self.r.read(sb1 + SB1_VARS + 2 * (0x405B - 0x4000), 2))[0]
                st.puzzle = {"rival_beaten": v >= 1}
            except Exception:
                pass
        if st.map_name == "PalletTown_ProfessorOaksLab":
            # 피드백(game1/game4): 볼 앞에서 A 만 수십 번, 파티는 그대로. pret PalletTown_ProfessorOaksLab
            # EventScript_*Ball: VAR_MAP_SCENE_PALLET_TOWN_PROFESSOR_OAKS_LAB (0x4055) 가 2 가 아니면 'Those are POKe BALLS'
            # 만 나온다. 2 는 오박사가 마을 북쪽에서 붙잡아 데려온 장면(ChooseStarterScene)이 끝나야 된다
            try:
                st.puzzle = {"lab_scene": struct.unpack("<H", self.r.read(sb1 + SB1_VARS + 2 * (0x4055 - 0x4000), 2))[0]}
            except Exception:
                pass
        if st.map_name.startswith("VictoryRoad_") and all_flags:
            # pret VictoryRoad_*F/scripts.inc: 바위가 스위치에 서면 VAR_MAP_SCENE_VICTORY_ROAD_* = 100 (boulders.py)
            try:
                from .boulders import FLAG_3F_BOULDER_GONE, FLAG_USE_STRENGTH, VR_VARS
                bit = lambda f: bool(all_flags[f // 8] >> (f % 8) & 1)
                pz = {k: struct.unpack("<H", self.r.read(sb1 + SB1_VARS + 2 * (v - 0x4000), 2))[0] == 100
                      for k, v in VR_VARS.items()}
                pz.update(fell=bit(FLAG_3F_BOULDER_GONE), strength=bit(FLAG_USE_STRENGTH))
                st.puzzle = pz
            except Exception:
                pass
        if st.map_name.startswith("SeafoamIslands_") and all_flags:
            # pret SeafoamIslands_B3F/B4F scripts.inc (boulders.py SEAFOAM_B3F): 구멍에 떨어진 바위는 아래층 숨김 플래그를 끈다
            try:
                from .boulders import (FLAG_HIDE_B4F_BOULDER_1, FLAG_HIDE_B4F_BOULDER_2, FLAG_STOPPED_B4F_CURRENT,
                                       FLAG_USE_STRENGTH)
                bit = lambda f: bool(all_flags[f // 8] >> (f % 8) & 1)
                fell6, fell3 = not bit(FLAG_HIDE_B4F_BOULDER_1), not bit(FLAG_HIDE_B4F_BOULDER_2)
                stopped = bit(FLAG_STOPPED_B4F_CURRENT)
                st.puzzle = {"fell3": fell3 or stopped, "fell6": fell6 or stopped,
                             "b3f_done": stopped or (fell3 and fell6), "stopped4": stopped,
                             "strength": bit(FLAG_USE_STRENGTH)}
            except Exception:
                pass
        if st.map_name.endswith("_Elevator") and not in_intro:
            # pret include/global.h: SaveBlock1 /*0x14*/ dynamicWarp (mapGroup, mapNum, ...). 엘리베이터 문은 MAP_DYNAMIC
            # 이라, 탄 층(field_control_avatar.c SetupWarp) 또는 고른 층(setdynamicwarp)이 여기 남는다 -> 내리면 갈 곳
            try:
                g, n = struct.unpack("<bb", self.r.read(sb1 + 0x14, 2))
                st.puzzle = dict(st.puzzle or {}, elevator_to=map_name(g, n))
            except Exception:
                pass
        if not in_intro and not in_battle and not light:
            try:
                # pret field_control_avatar.c / fldeff: 파도타기는 SURF 를 아는 포켓몬 + 핑크배지(Soul) 가 있어야 한다
                self.can_surf = "Soul" in badges and any(mv.id == SURF_ID for m in party for mv in m.moves)
                st.facing, st.nearby = self.surroundings(group, num, x, y)
            except Exception:  # 맵 정보를 못 읽어도 나머지 상태는 쓸 수 있게
                pass
        if not in_intro and not light:
            try:
                st.bag = self.bag(sb1, self.u32(sb2 + SB2_ENCRYPTION_KEY))
            except Exception:
                pass
        if in_battle and not in_intro:
            flags = self.u32(G_BATTLE_TYPE_FLAGS)
            st.battle_kind = (("trainer" if flags & BATTLE_TYPE_TRAINER else "wild")
                              + (", double" if flags & BATTLE_TYPE_DOUBLE else "")
                              + (", safari" if flags & BATTLE_TYPE_SAFARI else ""))
            if flags & BATTLE_TYPE_DOUBLE:
                try:
                    more = self.r.read(G_BATTLE_MONS + BATTLE_MON_SIZE * 2, BATTLE_MON_SIZE * 2)
                    st.battle_partner = self.decode_battle_mon(more[:BATTLE_MON_SIZE])
                    st.battle_enemy2 = self.decode_battle_mon(more[BATTLE_MON_SIZE:])
                except Exception:
                    pass
            mons = self.r.read(G_BATTLE_MONS, BATTLE_MON_SIZE * 2)
            st.battle_player = self.decode_battle_mon(mons[:BATTLE_MON_SIZE])
            st.battle_enemy = self.decode_battle_mon(mons[BATTLE_MON_SIZE:])
            if flags & BATTLE_TYPE_TRAINER:
                try:
                    st.foe_trainer = struct.unpack("<H", self.r.read(G_TRAINER_OPPONENT, 2))[0]
                except Exception:
                    pass
            if light:
                # pret struct Pokemon: 0x00 personality, 0x04 otId, 0x56 hp, 0x58 maxHP (이 칸들은 암호화되지 않는다)
                raw = self.r.read(G_ENEMY_PARTY, POKEMON_SIZE * 6)
                foes = [struct.unpack_from("<HH", raw, i + 0x56) for i in range(0, POKEMON_SIZE * 6, POKEMON_SIZE)
                        if any(raw[i:i + 8])]
                foes = [f for f in foes if f[1]]
                if flags & BATTLE_TYPE_TRAINER:
                    st.foe_left = (sum(hp > 0 for hp, _ in foes), len(foes))
                elif foes:
                    st.foe_shiny = is_shiny(*struct.unpack_from("<II", raw, 0))
        if not in_intro and not light:
            from .advisor import tips
            st.advice = tips(st)
        return st

    def bag(self, sb1: int, key: int) -> dict[str, list[tuple[str, int]]]:
        """가방 (pret include/global.h SaveBlock1: 주머니별 ItemSlot{u16 itemId, u16 quantity^encryptionKey})"""
        from .gamedata import ITEM_NAMES
        out = {}
        for name, off, count in BAG_POCKETS:
            raw = self.r.read(sb1 + off, 4 * count)
            items = []
            for i in range(count):
                iid, q = struct.unpack_from("<HH", raw, 4 * i)
                if iid == 0:
                    continue
                q ^= key & 0xFFFF
                if iid in ITEM_NAMES and 0 < q <= 999:
                    items.append((ITEM_NAMES[iid], q))
            if items:
                out[name] = items
        return out
