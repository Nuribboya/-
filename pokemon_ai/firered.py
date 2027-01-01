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
from dataclasses import dataclass, field
from typing import Protocol

from . import sevii
from .gamedata import ABILITIES
from .maps import map_name
from .pathing import is_rom, warp_kind
from .rom import R

# ---- 전역 변수 주소 (rom.py) ------------------------------------
G_SAVE_BLOCK1_PTR = R.SAVE_BLOCK1_PTR
G_SAVE_BLOCK2_PTR = R.SAVE_BLOCK2_PTR
# pret load_save.c COMMON_DATA: gSaveBlock1Ptr, gSaveBlock2Ptr, gPokemonStoragePtr 순서 (4바이트씩).
# pokemon_storage_system.h struct PokemonStorage: currentBox (u8), boxes[14][30] BoxPokemon(80) - boxNames 가 0x8344
# 이므로 boxes 는 정렬 때문에 +4 에서 시작 (4 + 14*30*80 = 0x8344)
G_POKEMON_STORAGE_PTR = R.POKEMON_STORAGE_PTR
BOXES, IN_BOX, BOX_MON_SIZE = 14, 30, 80
G_MAIN = R.MAIN
G_MAIN_IN_BATTLE_BYTE = G_MAIN + 0x439  # bit1 = inBattle
G_PLAYER_PARTY_COUNT = R.PLAYER_PARTY_COUNT
G_PLAYER_PARTY = R.PLAYER_PARTY
G_ENEMY_PARTY = R.ENEMY_PARTY
G_BATTLE_TYPE_FLAGS = R.BATTLE_TYPE_FLAGS
G_BATTLE_MONS = R.BATTLE_MONS
G_BATTLE_WEATHER = R.BATTLE_WEATHER
G_SIDE_STATUSES = R.SIDE_STATUSES
G_TRAINER_OPPONENT = R.TRAINER_OPPONENT
G_SPECIES_NAMES = R.SPECIES_NAMES
G_MOVE_NAMES = R.MOVE_NAMES
G_TYPE_NAMES = R.TYPE_NAMES
G_BATTLE_MOVES = R.BATTLE_MOVES

# 맵 위 사람/물건과 출구 (pokefirered.sym, include/global.fieldmap.h)
G_MAP_HEADER = R.MAP_HEADER
G_OBJECT_EVENTS = R.OBJECT_EVENTS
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
if R.name == "emerald":
    from .story_emerald import GFX_NAMES  # noqa: F811


# pret include/constants/event_object_movement.h: NONE, LOOK_AROUND, FACE_UP..FACE_RIGHT, FACE_* 조합, ROTATE_*
STATIC_MOVEMENT = {0, 1, 7, 8, 9, 10} | set(range(13, 27))


def gfx_name(gfx: int) -> str:
    if gfx in GFX_NAMES:
        return GFX_NAMES[gfx]
    if R.name == "emerald":
        return "your rival" if gfx >= 240 else "person"     # 240~: 판마다 다른 그림 (VAR_0 = 라이벌)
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
SB1_MONEY = R.SB1_MONEY
SB1_OBJ_TEMPLATES = R.SB1_OBJ_TEMPLATES
SB1_FLAGS = R.SB1_FLAGS
SB1_LAST_HEAL = 0x1C
SB1_VARS = R.SB1_VARS
BAG_POCKETS = R.BAG_POCKETS
# SaveBlock2 오프셋
SB2_NAME = 0x000
SB2_ENCRYPTION_KEY = R.SB2_ENCRYPTION_KEY
SB2_PLAY_TIME = 0x00E     # pret global.h SaveBlock2: u16 playTimeHours, u8 Minutes, u8 Seconds (play_time.c, 999:59:59 에서 멈춤)
SB2_DEX_OWNED = 0x028     # pret global.h: SaveBlock2 0x018 struct Pokedex, +0x10 owned[52] (전국도감 번호 - 1 비트)

FLAG_BADGE01_GET = R.FLAG_BADGE01_GET
FLAG_SYS_GAME_CLEAR = R.FLAG_SYS_GAME_CLEAR
FLAGS_BYTES = R.FLAGS_BYTES
BADGE_BYTE = min(FLAG_BADGE01_GET, FLAG_SYS_GAME_CLEAR) // 8


def badge_flags(raw: bytes) -> tuple[list, bool]:
    """BADGE_BYTE 부터 3바이트 -> (배지 이름들, 챔피언이 됐는지). 화면(에메랄드 네 판): 배지가 없는데 2개로 나왔다.
    파이어레드는 배지 8개가 한 바이트에 딱 맞지만 에메랄드는 바이트 끝(0x867)에서 시작해, 포켓몬과 도감을 받은 표시가 배지로 읽혔다"""
    bits = int.from_bytes(raw, "little")
    on = lambda flag: bool(bits >> (flag - 8 * BADGE_BYTE) & 1)
    return [BADGE_NAMES[i] for i in range(8) if on(FLAG_BADGE01_GET + i)], on(FLAG_SYS_GAME_CLEAR)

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
    "got_eevee": 0x263,         # FLAG_GOT_EEVEE (무지개시티 저택 옥상 방)
    "thunder_stone": 0x19D,     # FLAG_HIDE_POWER_PLANT_THUNDER_STONE: 무인발전소 (45,4)
    "moon_stone": 0x15E,        # FLAG_HIDE_MT_MOON_1F_MOON_STONE: 달맞이산 1층 (3,2) 의 달의돌을 주우면 설정
    "tea": 0x2A6,               # FLAG_GOT_TEA
    "silph_freed": 0x053,       # FLAG_HIDE_SILPH_ROCKETS: 실프 11층 지오반니를 이기면 사라짐
    "secret_key": 0x1A8,        # FLAG_HIDE_POKEMON_MANSION_B1F_SECRET_KEY: 열쇠를 주우면 설정
    "snorlax12": 0x054,         # FLAG_HIDE_ROUTE_12_SNORLAX
    "snorlax16": 0x080,         # FLAG_HIDE_ROUTE_16_SNORLAX
    "silph_scope": 0x037,       # FLAG_HIDE_SILPH_SCOPE: 아지트 B4F 의 실프스코프 볼을 주우면 설정
    "lapras": 0x246,            # FLAG_GOT_LAPRAS_FROM_SILPH (실프 7층 직원)
    # 사천왕: 이기면 설정, 지면 (overworld.c 화이트아웃 -> EventScript_ResetEliteFour) 모두 지워진다
    "e4_lorelei": 0x4B8, "e4_bruno": 0x4B9, "e4_agatha": 0x4BA, "e4_lance": 0x4BB, "e4_champ": 0x4BC,
}
BADGE_NAMES = ["Boulder", "Cascade", "Thunder", "Rainbow", "Soul", "Marsh", "Volcano", "Earth"]
if R.name == "emerald":
    from .story_emerald import BADGE_NAMES, STORY_FLAGS  # noqa: F811

SURF_ID = 57                   # MOVE_SURF
SURF_GFX = R.SURF_GFX

BATTLE_TYPE_DOUBLE = 1 << 0
BATTLE_TYPE_TRAINER = 1 << 3
FAKE_OUT = 252                          # 속여때리기
BATTLE_TYPE_PARTNER = 1 << 22   # BATTLE_TYPE_INGAME_PARTNER: 옆자리는 우리 편 트레이너 (성호) 의 포켓몬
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
# 위력이 매번 달라 기술 표에는 1 로 적힌 기술의 평균 위력 (pret battle_script_commands.c): MAGNITUDE 10~150 -> 71,
# LOW KICK 은 상대 무게로 20~120 -> 60, PRESENT 40/80/120/회복 -> 52. 1 로 두면 GEODUDE 가 MAGNITUDE 를 절대 안 쓴다
AVERAGE_POWER = {222: 71, 67: 60, 217: 52}


def _friend_power(moves: list, friendship: int) -> list:
    """pret battle_script_commands.c Cmd_friendshiptodamagecalculation: RETURN 위력 = 친밀도 * 10 / 25,
    FRUSTRATION = (255 - 친밀도) * 10 / 25 (0 이면 1). 기술 표에는 위력 1 로만 적혀 있다"""
    for mv in moves:
        if mv.id == MOVE_RETURN:
            mv.power = max(1, friendship * 10 // 25)
        elif mv.id == MOVE_FRUSTRATION:
            mv.power = max(1, (255 - friendship) * 10 // 25)
        elif mv.power == 1:
            mv.power = AVERAGE_POWER.get(mv.id, 1)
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


def open_box(raw: bytes) -> bytes:
    """BoxPokemon 의 잠긴 48바이트를 푼 것. 게임이 경험치나 HP 를 적는 사이 (pret DecryptBoxMon ~ EncryptBoxMon) 에 읽으면 이미 풀려 있거나
    앞부분만 풀려 있다 -> 저장된 합 (CalculateBoxMonChecksum) 이 맞는 쪽을 고른다. 맞는 것이 없으면 보통 때처럼 푼다
    피드백 12/29 20:18 (game4): 레벨이 오르는 순간의 대짱이가 '#20099' 로 읽혀, 키우는 포켓몬이 팀에 없다고 적혔다"""
    personality, ot_id = struct.unpack_from("<II", raw, 0)
    enc = struct.unpack_from("<12I", raw, 0x20)
    dec = tuple(w ^ personality ^ ot_id for w in enc)
    want = struct.unpack_from("<H", raw, 0x1C)[0]
    for k in range(13):                                         # k = 0 의 첫째가 보통 때
        for words in (enc[:k] + dec[k:], dec[:k] + enc[k:]):
            if sum((w & 0xFFFF) + (w >> 16) for w in words) & 0xFFFF == want:
                return struct.pack("<12I", *words)
    return struct.pack("<12I", *dec)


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
    barred: str = ""      # 배틀 중 이번 턴에 고를 수 없는 까닭 (TORMENT 등). 그동안 pp 는 0 으로 적는다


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
    # 데미지 계산용 (advisor._before_roll): 지닌 도구 번호, 우리 배지, 날씨 (gBattleWeather), 이쪽의 리플렉터(1)/빛의장막(2)
    item: int = 0
    badges: tuple = ()
    weather: int = 0
    screens: int = 0
    attracted: bool = False  # 배틀 중에만: STATUS2_INFATUATION (16~19번 비트). 턴마다 절반은 움직이지 못한다
    held: bool = False       # 배틀 중에만: STATUS2_WRAPPED (13~15번) 나 STATUS2_ESCAPE_PREVENTION (26번): 교체도 도망도 못 한다
    confused: bool = False   # 배틀 중에만: pret STATUS2_CONFUSION (BattlePokemon +0x50, 아래 3비트)
    uid: int = 0             # 파티에서만: personality. 진화해도 바뀌지 않아 같은 포켓몬인지 알 수 있다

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

    def u16(self, a: int) -> int:
        return int.from_bytes(self.r.read(a, 2), "little")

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
        dec = open_box(raw)
        pos = SUBSTRUCT_POSITIONS[personality % 24]
        growth = dec[pos[0] * 12: pos[0] * 12 + 12]
        attacks = dec[pos[1] * 12: pos[1] * 12 + 12]
        species = struct.unpack_from("<H", growth, 0)[0]
        if species == 0:
            return None
        second = struct.unpack_from("<I", dec, pos[3] * 12 + 4)[0] >> 31          # pret PokemonSubstruct3 abilityNum
        kinds = ABILITIES.get(species, (0, 0))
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
            shiny=is_shiny(personality, ot_id), uid=personality,
            pstats=struct.unpack_from("<5H", raw, 0x5A) if len(raw) >= 0x64 else (),
            ability=kinds[second] or kinds[0], item=struct.unpack_from("<H", growth, 2)[0],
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
            confused=bool(raw[0x50] & 7), attracted=bool(raw[0x52] & 0x0F),
            held=bool(raw[0x51] & 0xE0 or raw[0x53] & 0x04), item=struct.unpack_from("<H", raw, 0x2E)[0],
        )

    def var(self, sb1: int, var_id: int) -> int:
        return struct.unpack("<H", self.r.read(sb1 + SB1_VARS + 2 * (var_id - 0x4000), 2))[0]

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
        if not is_rom(events):
            return []
        ev = self.r.read(events, 8)
        count, ptr = ev[0], struct.unpack_from("<I", ev, 4)[0]
        if not (0 < count <= 64 and is_rom(ptr)):
            return []
        raw = self.r.read(ptr, 0x18 * count)
        sb1 = self.u32(G_SAVE_BLOCK1_PTR)
        flags = self.r.read(sb1 + SB1_FLAGS, FLAGS_BYTES)
        # 피드백(game3): 상록 체육관 (16,11) 에서 'DOWN 1, UP 1' 만 반복. (10,2) 의 격투가가 (10,4) 까지 걸어 나와 길을 막았는데,
        # 한 칸 내려가 화면 밖이 되면 ROM 의 처음 자리로 읽어 길이 다시 열린 줄 알았다. 게임은 걸어 나온 자리를 세이브
        # 블록에 적어 둔다 (pret trainer_see.c OverrideTemplateCoordsForObjectEvent) -> 그 자리를 쓴다
        try:
            saved = self.r.read(sb1 + SB1_OBJ_TEMPLATES, 0x18 * count)
        except Exception:
            saved = b""
        out = []
        for j in range(count):
            t = raw[j * 0x18:(j + 1) * 0x18]
            local_id, gfx, kind = t[0], t[1], t[2]
            now = saved[j * 0x18:(j + 1) * 0x18]
            same = len(now) == 0x18 and now[0] == local_id and now[2] == kind      # 이 맵의 명단이 맞을 때만
            x, y = struct.unpack_from("<hh", now if same else t, 4)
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

    def template_spots(self) -> frozenset:
        """이 맵에 있는 사람과 물건 모두의 지금 자리 (세이브의 objectEventTemplates: 장치가 움직인 자리도 여기 남는다)"""
        events, sb1 = self.u32(G_MAP_HEADER + 4), self.u32(G_SAVE_BLOCK1_PTR)
        count = self.u8(events) if is_rom(events) else 0
        raw = self.r.read(sb1 + SB1_OBJ_TEMPLATES, 0x18 * min(count, 64)) if count else b""
        return frozenset(struct.unpack_from("<hh", raw, j + 4) for j in range(0, len(raw), 0x18))

    def _step_warp_tiles(self, grid) -> set:
        events = self.u32(G_MAP_HEADER + 4)
        if not is_rom(events):
            return set()
        ev = self.r.read(events, 0x14)
        count, ptr = ev[1], struct.unpack_from("<I", ev, 8)[0]
        if not (0 < count <= 64 and is_rom(ptr)):
            return set()
        raw = self.r.read(ptr, 8 * count)
        out = set()
        for j in range(count):
            wx, wy = struct.unpack_from("<hh", raw, j * 8)
            if grid.inside(wx, wy) and warp_kind(grid.behavior(wx, wy)) == "step":
                out.add((wx, wy))
        return out

    def surroundings(self, group: int, num: int, px: int, py: int, radius: int = 14, limit: int = 10):
        """(보는 쪽, 주변 목록 문장들). 길은 self.routes / self.reach, 바위는 self.boulders 에 남는다 (nearby.py)"""
        from .nearby import Nearby
        return Nearby(self, group, num, px, py, radius).look(limit)

    # --- 전체 상태 ---
    MISREAD_RETRIES = 3  # 오프닝/이상한 위치로 읽히면 몇 번 더 읽어 보나

    def snapshot(self) -> GameState:
        """방송 화면용 (show.py): 지금 메모리 그대로 한 번만. 길 찾기, 가방, 조언처럼 무거운 부분은 건너뛴다"""
        return self._read_state(light=True)

    def state(self) -> GameState:
        """게임은 에뮬레이터에서 계속 돌아가고, 문을 지나 맵이 바뀌는 순간에는 세이브 블록이 다른 메모리로
        옮겨진다. 그 순간에 읽으면 'Unknown(-1,-1) (772,0)' 같은 엉터리가 나온다 (피드백 game1/game4).
        그래서 포인터가 읽는 동안 바뀌었거나 게임 밖처럼 읽히면 몇 프레임 기다렸다 다시 읽는다."""
        st, calm = None, getattr(self.r, "calm", None)
        for i in range(self.MISREAD_RETRIES + 1):
            if i:
                wait = getattr(self.r, "wait", None)
                if wait is not None:
                    try:
                        wait(8)
                    except Exception:
                        pass
            if calm is not None:
                calm()               # 방금 버튼을 눌렀으면 글과 화면이 넘어갈 틈을 준 뒤에 본다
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
        badges, game_clear = badge_flags(self.r.read(sb1 + SB1_FLAGS + BADGE_BYTE, 3))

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
            self._read_records(st, sb1, sb2)
        if R.name == "emerald":
            from . import story_emerald, trainers_emerald
            story_emerald.read(self, st, sb1)
            if all_flags and not in_intro:
                st.story["vr_left"] = trainers_emerald.south(all_flags)
                st.story["roads_left"] = trainers_emerald.left(all_flags)
            if all_flags and (st.map_name in trainers_emerald.TRAINERS or st.map_name in trainers_emerald.ROADS):
                st.puzzle["trainers"] = trainers_emerald.unbeaten(st.map_name, all_flags)
        else:
            from . import map_puzzles
            map_puzzles.read(self, st, sb1, all_flags)
        if not in_intro and not in_battle and not light:
            try:
                # pret field_control_avatar.c / fldeff: 파도타기는 SURF 를 아는 포켓몬 + 핑크배지(Soul) 가 있어야 한다
                self.can_surf = BADGE_NAMES[4] in badges and any(mv.id == SURF_ID for m in party for mv in m.moves)
                if R.name == "emerald":
                    self.can_clear = story_emerald.clearable(st)
                    self.caps = story_emerald.caps(st)
                st.facing, st.nearby = self.surroundings(group, num, x, y)
                if R.name == "emerald":
                    st.puzzle["edges"] = set(getattr(self, "edge_spots", ()))
                    st.puzzle["sea"] = story_emerald.sea_spots(st.map_name, getattr(self, "reach", None), (x, y))
                    st.puzzle["strength"] = story_emerald.strength_on(self, sb1)
                if R.name == "emerald" and st.map_name == "FortreeCity_Gym":
                    st.puzzle["gates_shut"] = not {(15, 3), (14, 2), (16, 2)} & {(x, y), *(getattr(self, "reach", None) or {})}
            except Exception:  # 맵 정보를 못 읽어도 나머지 상태는 쓸 수 있게
                pass
        if not in_intro and not light:
            try:
                st.bag = self.bag(sb1, self.u32(sb2 + SB2_ENCRYPTION_KEY))
            except Exception:
                pass
        if in_battle and not in_intro:
            self._read_battle(st, light)
        if not in_intro and not light:
            from .advisor import tips
            st.advice = tips(st)
        return st

    def _read_records(self, st: GameState, sb1: int, sb2: int) -> None:
        """세이브에 적힌 기록: 게임 시간, 전멸하면 돌아갈 센터, 잡은 포켓몬. 하나를 못 읽어도 나머지는 읽는다"""
        try:
            h, mi, se = struct.unpack("<HBB", self.r.read(sb2 + SB2_PLAY_TIME, 4))
            if mi < 60 and se < 60:
                st.play_time = f"{h}:{mi:02d}:{se:02d}"
        except Exception:
            pass
        # pret include/global.h SaveBlock1 /*0x1C*/ struct WarpData lastHealLocation (s8 mapGroup, s8 mapNum)
        # 피드백(game3): 갈색시티 센터를 안 들러서 상트앤호에서 전멸하면 꽃님시티로 돌아감
        try:
            hg, hn = struct.unpack("<bb", self.r.read(sb1 + SB1_LAST_HEAL, 2))
            st.heal_map = map_name(hg, hn)
        except Exception:
            pass
        try:
            st.dex_owned = bytes(self.r.read(sb2 + SB2_DEX_OWNED, 52))
        except Exception:
            pass

    def _read_field(self, st: GameState) -> None:
        """데미지에 걸리는 바깥 조건 (pret CalculateBaseDamage): 우리 배지, 날씨, 양쪽의 리플렉터/빛의장막"""
        try:
            weather = struct.unpack("<H", self.r.read(G_BATTLE_WEATHER, 2))[0]
            ours, theirs = struct.unpack("<HH", self.r.read(G_SIDE_STATUSES, 4))
        except Exception:
            weather = ours = theirs = 0
        for m in (st.battle_player, st.battle_partner, *st.party):
            if m:
                m.badges, m.weather, m.screens = tuple(st.badges), weather, ours & 3
        for m in (st.battle_enemy, st.battle_enemy2):
            if m:
                m.weather, m.screens = weather, theirs & 3

    def _read_battle(self, st: GameState, light: bool) -> None:
        """배틀 중에만 읽는 것: 종류, 나와 상대 (2:2 면 넷), 상대 트레이너 번호. light (방송 화면) 면 상대 남은 수까지"""
        flags = self.u32(G_BATTLE_TYPE_FLAGS)
        st.battle_kind = (("trainer" if flags & BATTLE_TYPE_TRAINER else "wild")
                          + (", double" if flags & BATTLE_TYPE_DOUBLE else "")
                          + (", partner" if flags & BATTLE_TYPE_PARTNER else "")
                          + (", safari" if flags & BATTLE_TYPE_SAFARI else ""))
        if flags & BATTLE_TYPE_DOUBLE:
            try:
                more = self.r.read(G_BATTLE_MONS + BATTLE_MON_SIZE * 2, BATTLE_MON_SIZE * 2)
                st.battle_partner = self._bar_moves(self.decode_battle_mon(more[:BATTLE_MON_SIZE]), 2, more)
                st.battle_enemy2 = self.decode_battle_mon(more[BATTLE_MON_SIZE:])
            except Exception:
                pass
        mons = self.r.read(G_BATTLE_MONS, BATTLE_MON_SIZE * 2)
        st.battle_player = self._bar_moves(self.decode_battle_mon(mons[:BATTLE_MON_SIZE]), 0, mons)
        st.battle_enemy = self.decode_battle_mon(mons[BATTLE_MON_SIZE:])
        if not light:
            self._read_field(st)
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

    def _bar_moves(self, mon, battler: int, raw: bytes):
        """게임이 '쓸 수 없다' 며 되돌려 보낼 기술 (pret battle_util.c CheckMoveLimitations): 사슬묶기, 트집, 도발, 앙코르.
        이번 턴에는 PP 0 처럼 다룬다. 피드백 12/29 19:36 (game4 STUCK, 혁진): 다탱구의 트집에 걸린 대짱이가 방금 쓴 돌진만 100번을 골랐다"""
        try:
            d = self.r.read(R.DISABLE_STRUCTS + 0x1C * battler, 0x1C)
            last = struct.unpack("<H", self.r.read(R.LAST_MOVES + 2 * battler, 2))[0]
        except Exception:
            return mon
        disabled, encored = struct.unpack_from("<HH", d, 4)
        torment, encore, taunt = raw[0x53] & 0x80, d[0x0E] & 15, d[0x13] & 15          # STATUS2_TORMENT = 1 << 31
        for mv in mon.moves if mon else ():
            mv.barred = ("DISABLE" if mv.id == disabled else "TORMENT" if torment and mv.id == last
                         else "TAUNT" if taunt and not mv.power else "ENCORE" if encore and mv.id != encored
                         # 피드백 21:32 (game1, 2:2): 하리뭉이 둘째 턴에도 속여때리기를 골랐다. 나온 첫 턴에만 된다 (isFirstTurn 이 0 이면 실패)
                         else "FIRST TURN ONLY" if mv.id == FAKE_OUT and not d[0x16] else "")
            if mv.barred:
                mv.pp = 0
        return mon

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
