"""agent 모듈들이 같이 쓰는 import / 상수 / 도구 정의 (agent.py 에서 나눔)."""

from __future__ import annotations

import base64
import io
import itertools
import os
import json
import re
import struct
import tempfile
import time
from pathlib import Path

import anthropic
from PIL import Image

from . import entry_plan, journal, sevii
from .advisor import map_key as plain
from .bridge import MGBABridge
from .rom import R
from .firered import FireRedMemory, GameState, G_MAIN, G_MAIN_IN_BATTLE_BYTE, G_SAVE_BLOCK1_PTR
from .costs import Ledger, call_cost
from .bossbook import in_league  # noqa: F401
from .learning import Learner
from .maps import map_name
from .pathing import OPPOSITE, STEP

DEFAULT_MODEL = "claude-opus-5-5"
# 서버 측 거절(refusal) 대체 모델 기능을 지원하는 모델들
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

G_MAIN_CB2 = G_MAIN + 4                            # pret include/main.h struct Main: callback1, callback2


def MOVES_NAME(mid: int) -> str:
    from .gamedata import MOVES
    return MOVES[mid][0] if mid in MOVES else ""


def can_attack(mon, pp: int = 5) -> bool:
    """공격기 PP 가 더해서 pp 이상 남았는지 (피드백(3회차 game2): OVERHEAT PP 1 만 남은 CHARIZARD 로 챔피언로드를 걸음)"""
    return sum(mv.pp for mv in getattr(mon, "moves", None) or [] if mv.power) >= pp


def has_status(mon, *kinds: str) -> bool:
    """상태 이상이 kinds 중 하나인지 (SLP, PAR, FRZ, PSN, BRN)"""
    return mon is not None and str(mon.status or "").upper()[:3] in kinds


BUTTONS = ["A", "B", "START", "SELECT", "UP", "DOWN", "LEFT", "RIGHT", "L", "R", "WAIT"]
DIRECTIONS = ["UP", "DOWN", "LEFT", "RIGHT"]

SYSTEM_PROMPT = """You are an autonomous agent playing Pokémon FireRed (English, Game Boy Advance) in the mGBA emulator.
Your long-term goal is to beat the game: collect all 8 Kanto gym badges, defeat the Elite Four and the Champion.

Each turn you receive a screenshot of the current screen plus game state read directly from RAM
(location, position, party, battle info). The RAM data is reliable; trust it over your reading of the pixels.

How to act:
- Use `walk` to move in the overworld. Coordinates: x grows to the RIGHT, y grows DOWNWARD.
  `walk` reports how many tiles you actually moved; if you moved 0, something blocks you (wall, NPC, ledge, closed door, or a dialog is open).
- Use `press_buttons` for everything else: advancing dialog (A), menus (START, arrows, A/B), battles.
  "WAIT" waits about half a second without pressing anything.
- In battle: the main menu is FIGHT / BAG / POKéMON / RUN in a 2x2 grid (FIGHT top-left).
  The FIGHT submenu lists 4 moves in a 2x2 grid. Use type matchups and the move power/type info provided.
- Use `update_notes` to keep a concise long-term memory: current objective, where you've been, obstacles,
  what you tried that failed, team plan. Your conversation is periodically reset; only the notes survive.

Strategy tips:
- Heal at Pokémon Centers (talk to the nurse) when HP is low. Avoid losing all Pokémon.
- Train your team to a level comparable to the next gym leader before challenging the gym.
- Catch a few Pokémon early to cover type weaknesses (e.g. against Brock, use Water/Grass types).
- If you are stuck in the same place for many turns, change approach: try other exits, talk to NPCs, check notes.
- The "Advice" lines are computed from the real type chart, your bag and the wild Pokemon of this area: trust them for move choice, switching, healing and catching.
- The "Nearby" list gives real walking routes ("walk: ...") around walls, and "MAP EDGE" routes out of town. Use the go_to tool with one of those targets instead of guessing directions.
- Story order: Pallet → Viridian (parcel to Oak) → Pewter (Brock) → Mt. Moon → Cerulean (Misty) → Vermilion (Lt. Surge, S.S. Anne for Cut)
  → Rock Tunnel → Lavender → Celadon (Erika, Rocket Hideout) → Pokémon Tower (Silph Scope) → Fuchsia (Koga, Safari Zone for Surf/Strength)
  → Saffron (Silph Co., Sabrina) → Cinnabar (Blaine) → Sevii Islands errand → Viridian (Giovanni) → Victory Road → Indigo Plateau.

Learning from experience:
- You are given "Lessons learned from past play": lessons you (or earlier runs of you) recorded. Follow them.
- Call `record_lesson` whenever you learn something reusable: how you got unstuck, why a battle was lost,
  where a needed item/person/exit is, what did NOT work. Write it so a future you, with no memory of today,
  can act on it. To correct an existing lesson, pass its #id as replace_id (otherwise 0).
- A map memory (mini-map of tiles you have walked, blocked spots, and known exits) is provided. It persists
  across runs. Use it to head toward unexplored areas instead of re-walking the same tiles.
- "STUCK ALERT" means you have repeated yourself without progress: change your approach.

Before each action, write one or two short sentences IN ENGLISH about what you see and why the action helps.
That text is shown live to stream viewers under the game screen, so keep it plain, friendly and concise
(no markdown). Prefer small, verifiable steps."""

if R.name == "emerald":
    SYSTEM_PROMPT = SYSTEM_PROMPT.replace("FireRed", "Emerald").replace("8 Kanto", "8 Hoenn").replace(
        "(e.g. against Brock, use Water/Grass types)", "(e.g. against Roxanne, use Water/Grass types)")
    SYSTEM_PROMPT = re.sub(r"- Story order: .*?Indigo Plateau\.\n", "- Story order: follow the STORY GOAL. It is chosen from the game's own progress.\n",
                           SYSTEM_PROMPT, flags=re.S)

TOOLS = [
    {
        "name": "press_buttons",
        "description": "Press a sequence of GBA buttons one after another (each tap ~0.1s, then ~0.4s pause). "
                       "Use for dialogs, menus and battles. Up to 20 buttons per call.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "buttons": {"type": "array", "items": {"type": "string", "enum": BUTTONS},
                            "description": "Buttons in order, e.g. [\"A\", \"A\", \"DOWN\", \"A\"]."},
            },
            "required": ["buttons"],
            "additionalProperties": False,
        },
    },
    {
        "name": "walk",
        "description": "Walk a number of tiles in one direction in the overworld. Stops early when blocked, "
                       "when the map changes, or when a battle starts. Returns the tiles actually moved.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": DIRECTIONS},
                "steps": {"type": "integer", "description": "Number of tiles, 1-15."},
            },
            "required": ["direction", "steps"],
            "additionalProperties": False,
        },
    },
    {
        "name": "go_to",
        "description": "Walk the whole computed route to something in the Nearby list: a map edge (NORTH/SOUTH/"
                       "EAST/WEST), an exit's destination map (e.g. ViridianCity, PalletTown_ProfessorOaksLab) or a "
                       "person (e.g. Mom, Professor Oak; you will face them and press A). Goes around walls for you.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "A name from the Nearby list, e.g. NORTH or ViridianCity."},
            },
            "required": ["target"],
            "additionalProperties": False,
        },
    },
    {
        "name": "fight",
        "description": "In a battle: use one of your moves. Opens FIGHT and picks the move for you, wherever the "
                       "menu cursor is. Use the BEST MOVE from the Advice.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"move": {"type": "string", "description": "Move name, e.g. TACKLE, or BEST for the Advice's best move."}},
            "required": ["move"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_away",
        "description": "In a WILD battle: choose RUN, wherever the menu cursor is.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "catch",
        "description": "In a WILD battle: throw a Poke Ball (opens BAG -> POKE BALLS for you). Weaken the Pokemon first "
                       "(HP below half) without knocking it out. Catch what the Advice says, or what your style says.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "heal",
        "description": "In battle: use a Potion or a status cure from the bag on your active Pokemon (the menu is "
                       "handled for you). Use when the Advice says your HP is low.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"item": {"type": "string", "description": "Item name, e.g. POTION, or BEST."}},
            "required": ["item"],
            "additionalProperties": False,
        },
    },
    {
        "name": "switch",
        "description": "In battle: send out another Pokemon from your party (the POKEMON menu is handled for you). "
                       "Use when the Advice says Danger or suggests switching, or after your Pokemon fainted.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"pokemon": {"type": "string", "description": "Species name from your party, or BEST."}},
            "required": ["pokemon"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learn",
        "description": "When the game asks 'Delete a move to make room for X?': answers it for you. forget = the move "
                       "to delete, BEST (the Advice decides) or NONE (keep the old moves, do not learn). Outside "
                       "battle with HM01 in the bag: teaches CUT to a Pokemon for you.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"forget": {"type": "string", "description": "Move name, BEST or NONE."}},
            "required": ["forget"],
            "additionalProperties": False,
        },
    },
    {
        "name": "buy",
        "description": "Inside a Poke Mart: walk to the clerk and buy an item (Poke Balls by default, or potions "
                       "such as SUPER POTION before a hard gym leader).",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"quantity": {"type": "integer", "description": "How many, 1-20 (5 is a good default)."},
                           "item": {"type": "string",
                                    "description": "Item name, e.g. POKE BALL, GREAT BALL, SUPER POTION, HYPER POTION."}},
            "required": ["quantity"],
            "additionalProperties": False,
        },
    },
    {
        "name": "record_lesson",
        "description": "Save a reusable lesson to the long-term lesson book (survives across runs). "
                       "Tied to the current map and to battle/overworld context automatically.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "situation": {"type": "string", "description": "When does this apply? e.g. 'Mt. Moon B1F, looking for the exit'"},
                "lesson": {"type": "string", "description": "What to do (or avoid) next time, concretely."},
                "replace_id": {"type": "integer", "description": "Id of an existing lesson to overwrite, or 0 for a new one."},
            },
            "required": ["situation", "lesson", "replace_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "update_notes",
        "description": "Replace your long-term notes (they survive context resets). Keep them under ~400 words.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"notes": {"type": "string"}},
            "required": ["notes"],
            "additionalProperties": False,
        },
    },
]


# 전설: 내부 번호 = 전국도감 번호 (1세대). pret flags.h FLAG_FOUGHT_* / 각 맵 scripts.inc setwildbattle Lv50
LEGEND_FLAGS = {144: "fought_articuno", 145: "fought_zapdos", 146: "fought_moltres", 150: "fought_mewtwo"}
LEGEND_NAMES = {144: "ARTICUNO", 145: "ZAPDOS", 146: "MOLTRES", 150: "MEWTWO"}
LEGEND_MAPS = {"SeafoamIslands_B4F": 144, "PowerPlant": 145, "MtEmber_Summit": 146, "CeruleanCave_B1F": 150}
# 재우는 기술: SING, SLEEP POWDER, HYPNOSIS, LOVELY KISS, SPORE, GRASSWHISTLE / 마비: STUN SPORE, THUNDER WAVE, GLARE
LEGEND_SLEEP = frozenset({47, 79, 95, 142, 147, 320})
LEGEND_PARA = frozenset({78, 86, 137})
# pret opponents.h: 체육관 밖에서 만나는 센 트레이너. 라이벌 (연구소, 22번도로, 블루시티, 상트앙느호, 포켓몬타워, 실프) 과
# 비주기 (로켓단 아지트 348, 실프 349), 사천왕 (410~413), 챔피언 (438~440). 피드백(3회차 game4): 그린에게 세 번 졌는데
# 보고서에는 며칠 전 22번도로 기록만 나와, 어떻게 졌는지 알 수 없었다
STRONG_TRAINERS = frozenset((*range(326, 335), *range(410, 414), *range(426, 441), 348, 349))
if R.name == "emerald":
    # 라이벌 (103, 110, 119번도로, 금탄시티, 해안시티), 민진, 마그마단과 아쿠아단의 간부와 두목, 사천왕과 윤진, 성호
    STRONG_TRAINERS = frozenset((*range(520, 538), 592, 593, 599, 600, 768, 769, *range(661, 667), 519, *range(656, 661),
                                 30, 32, 33, 34, 514, 597, 601, 602, 732, 734, *range(261, 265), 335, 804))


def kanto_road(name) -> bool:
    """관동의 챔피언로드 (바위 순서가 정해져 있다). 호연에도 같은 이름의 맵이 있지만 전혀 다른 동굴이다"""
    return R.name != "emerald" and str(name or "").startswith("VictoryRoad_")


def in_gym(name) -> bool:
    """피드백 17:30 (game2): 민지의 체육관은 LavaridgeTown_Gym_1F 라 '_Gym' 으로 끝나지 않는다 -> 두 번 지고도 관장에게 진 것으로 세지
    않아 더 키우지 않았고, 관장전의 회복 기준도 쓰지 않았다 (루네시티도 _Gym_1F)"""
    return bool(re.search(r"_Gym(_B?1F)?$", str(name)))


def boss_battle(st) -> bool:
    """진 과정을 남길 배틀: 체육관과 센 트레이너"""
    return in_gym(st.map_name) or getattr(st, "foe_trainer", 0) in STRONG_TRAINERS


def _where(e: Exception) -> str:
    """피드백(game2): 'Error: cannot unpack non-iterable NoneType object' 만 보여 어디서 났는지 모름 ->
    코드 오류(ValueError 처럼 일부러 낸 안내 말고)는 마지막 줄 위치를 붙인다 (경로는 파일 이름만)"""
    if isinstance(e, ValueError) and type(e) is ValueError:
        return ""
    import traceback
    tb = traceback.extract_tb(e.__traceback__)
    if not tb:
        return ""
    f = tb[-1]
    return f" [{type(e).__name__} at {f.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{f.lineno} {f.name}]"


_STARTED_VERSION: str | None = None


def _version() -> str:
    """이 프로세스가 '시작할 때' 의 버전. VERSION 파일은 다른 AI 가 업데이트를 받으면 바로 바뀌어서, 아직 옛 코드로
    돌고 있는 AI 도 새 버전으로 보고했다 (피드백 판단을 헷갈리게 함)"""
    global _STARTED_VERSION
    if _STARTED_VERSION is None:
        try:
            from .updater import local_version
            _STARTED_VERSION = (local_version() or "")[:7]
        except Exception:
            _STARTED_VERSION = ""
    return _STARTED_VERSION


_version()
