"""Claude 가 화면(스크린샷)과 RAM 정보를 보고 버튼을 눌러 파이어레드를 진행하는 에이전트 루프."""

from __future__ import annotations

import base64
import io
import os
import json
import re
import struct
import tempfile
import time
from pathlib import Path

import anthropic
from PIL import Image

from .bridge import MGBABridge
from .firered import FireRedMemory, GameState, G_MAIN, G_MAIN_IN_BATTLE_BYTE, G_SAVE_BLOCK1_PTR
G_MAIN_CB2 = G_MAIN + 4


def MOVES_NAME(mid: int) -> str:
    from .gamedata import MOVES
    return MOVES[mid][0] if mid in MOVES else ""   # pret include/main.h struct Main: callback1, callback2
from . import journal
from .costs import Ledger, call_cost
from .learning import Learner
from .maps import map_name

DEFAULT_MODEL = "claude-opus-5-5"
# 서버 측 거절(refusal) 대체 모델 기능을 지원하는 모델들
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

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


class Agent:
    def __init__(
        self,
        bridge: MGBABridge,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
        episode_turns: int = 30,
        save_every: int = 50,
        save_slot: int = 1,
        workdir: str | Path = "pokemon_ai_run",
        stuck_threshold: int = 40,
        checkpoint_slot: int = 2,
        rewind_on_whiteout: bool = False,
        share: bool = True,
        persona: str = "auto",
    ):
        self.bridge = bridge
        self.mem = FireRedMemory(bridge)
        try:
            self.client = anthropic.Anthropic()
        except Exception:  # API 키 없이 --local-only 로 쓰는 경우
            self.client = None
        self.model = model
        self.effort = effort
        self.episode_turns = episode_turns
        self.save_every = save_every
        self.save_slot = save_slot
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.notes_path = self.workdir / "notes.md"
        self.log_path = self.workdir / "log.jsonl"
        # AI 마다 다른 파일 (여러 판을 동시에 돌리면 같은 파일을 서로 덮어써서 깨진 그림을 읽었다)
        self.shot_path = Path(tempfile.gettempdir()) / f"pokemon_ai_screen_{os.getpid()}.png"
        self.actions = 0
        self.usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        # 여러 판(game1, game2 ...)을 같이 돌리면 교훈/지도를 <상위폴더>/shared 에 모아 서로 나눠 쓴다
        parallel = re.fullmatch(r"game\d+", self.workdir.name) is not None
        self.learn = Learner(self.workdir, model, stuck_threshold=stuck_threshold,
                             shared_dir=self.workdir.parent / "shared" if share and parallel else None,
                             who=self.workdir.name if parallel else "")
        # 사용자 요청: 사천왕 배틀 기록으로 선두/교체 순서를 배운다 (4판이 함께 쓰는 공유 폴더가 있으면 거기에)
        from .bossbook import BossBook
        self.bossbook = BossBook((self.learn.shared_dir or self.workdir) / "boss_record.json")
        self.checkpoint_slot = checkpoint_slot
        self.rewind_on_whiteout = rewind_on_whiteout
        self.has_checkpoint = False
        self.claude_calls = 0
        # 판마다 다른 플레이 성격 (game1=Explorer, game2=Speedrunner ...). 4판이 똑같이 움직이지 않게
        from .personas import pick
        self.persona = pick(persona, self.workdir.name)
        self.caption_label = f"Claude {model.replace('claude-', '')}"
        # 방송 비용 계기판: 이 AI 가 쓴 API 비용을 날짜별로 기록 (pokemon_ai_run/costs/)
        self.ledger = Ledger(self.workdir.parent, self.workdir.name)
        self.run_cost = 0.0
        self._meter_at = 0.0

    # ---- 관찰 -------------------------------------------------------------
    @property
    def notes(self) -> str:
        return self.notes_path.read_text(encoding="utf-8") if self.notes_path.exists() else "(no notes yet)"

    def screenshot_b64(self) -> str:
        for attempt in range(3):  # 혹시 덜 써진 파일을 읽으면 다시 찍는다
            self.bridge.screenshot(str(self.shot_path.resolve()))
            try:
                img = Image.open(self.shot_path).convert("RGB")
                break
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(0.2)
        img = img.resize((img.width * 2, img.height * 2), Image.NEAREST)  # 240x160 -> 480x320
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.standard_b64encode(buf.getvalue()).decode()

    def observation(self, state: GameState | None = None, notices: list[str] | None = None) -> list[dict]:
        state = state or self.mem.state()
        text = f"[Game state]\n{state.summary()}"
        if not state.in_battle and not state.in_intro:
            tried = self.learn.tile_notes(state)
            text += ("\n\n" + tried if tried else "") + "\n\n" + self.learn.maps.describe(state.map_name, state.x, state.y)
        if notices:
            text = "\n\n".join(f"*** {n}" for n in notices) + "\n\n" + text
        return [
            {"type": "text", "text": text},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": self.screenshot_b64()}},
        ]

    def _position(self) -> tuple[int, int, int, int]:
        sb1 = self.bridge.u32(G_SAVE_BLOCK1_PTR)
        x, y, group, num = struct.unpack("<hhbb", self.bridge.read(sb1, 6))
        return group, num, x, y

    @staticmethod
    def _named(pos: tuple[int, int, int, int]) -> tuple[str, int, int]:
        return map_name(pos[0], pos[1]), pos[2], pos[3]

    def _in_battle(self) -> bool:
        return bool(self.bridge.u8(G_MAIN_IN_BATTLE_BYTE) >> 1 & 1)

    def style_block(self) -> str:
        if not self.persona:
            return ""
        return f"[Your play style: {self.persona.title}]\n{self.persona.style}\n\n"

    def goal_block(self) -> str:
        from .guide import goal_text
        goal = goal_text(self.mem.state())
        return f"[STORY GOAL - chosen automatically from the game's progress]\n{goal}\n\n" if goal else ""

    def check_stage(self, state: GameState, notices: list[str]) -> None:
        """진행 단계가 바뀌면 알림 + 자막 + 판 기록"""
        if state.in_intro:
            return
        from .guide import current
        idx, stage = current(state)
        prev = getattr(self, "stage_idx", None)
        self.stage_idx = idx
        if prev is None or idx == prev:
            return
        title = stage.title if stage else "Game finished"
        self.learn.runlog.milestone(f"stage:{stage.key if stage else 'done'}", self.actions)
        self.log(event="stage", actions=self.actions, stage=idx + 1, title=title)
        print(f"  [공략] 다음 단계 {idx + 1}: {title}")
        from . import feedback
        feedback.record(self.workdir.parent, "stage", self.workdir.name, step=idx + 1, title=title, actions=self.actions,
                        time=getattr(state, "play_time", ""))
        if stage:
            notices.append(f"NEW STORY GOAL (step {idx + 1}): {stage.title}. {stage.goal}")
            self.caption("say", f"New goal: {stage.title}")

    # ---- 실시간 피드백 (feedback.py 가 모아서 GitHub 에 올림) -------------------------
    _status_at = 0.0
    _doing = ("starting", 0.0)
    _beat = None
    _beat_owner: dict = {}      # 게임 이름 -> 박동을 기록할 (가장 최근) Agent

    def set_doing(self, what: str) -> None:
        """지금 하는 일 (멈췄을 때 어디서 멈췄는지 피드백으로 알 수 있게)"""
        self._doing = (what, time.time())
        if self._beat is None:
            self._start_heartbeat()

    def _start_heartbeat(self) -> None:
        """본 작업이 멈춰도 30초마다 '지금 무엇을 하는 중인지' 를 따로 기록한다."""
        import threading
        from . import feedback
        root, game = self.workdir.parent, self.workdir.name

        # 피드백(game3): 'stuck for 249 min while: go to PokemonTower_4F' - 판이 새로 시작될 때마다 (새 Agent) 박동 스레드가
        # 하나 더 생기고, 예전 Agent 의 스레드가 옛날 '하는 일' 로 같은 파일을 계속 덮어씀 -> 게임마다 최신 Agent 하나만
        Agent._beat_owner[game] = self

        def beat():
            while Agent._beat_owner.get(game) is self:
                what, since = self._doing
                note = getattr(self.bridge, "trouble", "") or ""
                feedback.write_beat(root, game, doing=what, since=since, actions=self.actions, trouble=note)
                time.sleep(30)
        self._beat = threading.Thread(target=beat, name="heartbeat", daemon=True)
        self._beat.start()
    last_reply_s = None

    def report_stuck(self, state: GameState) -> None:
        from . import feedback
        from .guide import current
        _, stage = current(state)
        tried = self.learn.tile_notes(state).splitlines()[1:]
        recent = list(getattr(self, "recent", None) or self.learn.progress.recent)[-8:]
        feedback.record(self.workdir.parent, "stuck", self.workdir.name,
                        persona=self.persona.title if self.persona else "", location=state.map_name, x=state.x,
                        y=state.y, since=self.learn.progress.since_progress, goal=stage.title if stage else "",
                        nearby=state.nearby, tried=[t.lstrip("- ") for t in tried], recent=recent,
                        battle=(f"{state.battle_kind}: {state.battle_player.line() if state.battle_player else '?'} vs "
                                f"{state.battle_enemy.line() if state.battle_enemy else '?'}; party HP "
                                + ", ".join(f"{m.species} {m.hp}/{m.max_hp}" for m in state.party)
                                if state.in_battle else ""),
                        version=_version())

    def report_status(self, state: GameState, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._status_at < 30:
            return
        self._status_at = now
        # 사용자 요청: 롬별 타이머 -> 화면 자막 이름 칸에 게임 안 플레이 시간 (30초마다, 시:분)
        pt = getattr(state, "play_time", "")
        if pt and pt.rsplit(":", 1)[0] != getattr(self, "_shown_time", ""):
            self._shown_time = pt.rsplit(":", 1)[0]
            self.caption("who", self._who_text())
        from . import feedback
        from .guide import current
        idx, stage = current(state)
        try:   # 피드백 진단: 그 판이 지금 받은 공략 한 줄 (모델이 왜 그 행동을 했는지)
            from .guide import goal_text
            now_line = next((ln for ln in goal_text(state).splitlines() if ln.startswith("RIGHT NOW")), "")
        except Exception:
            now_line = ""
        feedback.write_status(self.workdir.parent, self.workdir.name,
                              persona=self.persona.title if self.persona else "",
                              goal=f"{idx + 1}. {stage.title}" if stage else "done",
                              location=state.map_name + (f" [{state.intro_why}; map {state.map_group}.{state.map_num}]"
                                                         if state.in_intro else ""),
                              x=state.x, y=state.y, actions=self.actions,
                              stuck_alerts=self.learn.runlog.run.get("stuck_alerts", 0),
                              reply_s=round(self.last_reply_s, 1) if self.last_reply_s else "",
                              battle=state.in_battle, last=self._doing[0][:60], version=_version(),
                              time=getattr(state, "play_time", ""),
                              now=now_line[:200],
                              # 사용자 요청: 잡아서 키우는지 보이게 (종류+레벨, 기절은 x)
                              party=" ".join(f"{m.species.title()}{m.level}" + ("*SHINY*" if getattr(m, "shiny", False) else "")
                                             + ("x" if m.hp == 0 else "")
                                             for m in state.party),
                              # 사용자 요청: 라프라스가 ICE BEAM 을 배웠는지 같은 기술 배치를 피드백에서 확인
                              moves="; ".join(f"{m.species.title()}{m.level}: " + "/".join(mv.name.title() for mv in m.moves)
                                              for m in state.party)
                              + (f" | last teach: {self._teach_log}" if getattr(self, "_teach_log", "") else "")
                              # 사용자 요청 (사천왕 도전): 돈을 기력의조각/회복약에 나눠 샀는지 피드백에서 확인
                              + f" | ${getattr(state, 'money', 0)} " + self._league_bag_note(state)
                              + (f" | last league shop: {self._shop_log}" if getattr(self, "_shop_log", "") else "")
                              + self._count_league_trip(state)
                              + (f" | learned leads: {self.bossbook.summary()}"
                                 if getattr(self, "bossbook", None) and self.bossbook.summary() else ""),
                              # 피드백 진단: 상태표만으로는 같은 구간을 맴도는 이유(go_to 가 어디서 멈추는지)가 안 보임
                              recent=[str(r)[:300] for r in list(getattr(self, "recent_full", None) or getattr(self, "recent", None)
                                                                  or self.learn.progress.recent)[-3:]])

    def _count_league_trip(self, state) -> str:
        """사천왕 방에 들어갈 때마다 1 씩 (석영고원 상점 포기를 다음 방문에 풀려고)"""
        inside = str(getattr(state, "map_name", "")).startswith("PokemonLeague_")
        if inside and not getattr(self, "_in_league", False):
            self._league_trips = getattr(self, "_league_trips", 0) + 1
        self._in_league = inside
        return ""

    @staticmethod
    def _league_bag_note(state) -> str:
        try:
            from .advisor import bag_count
            names = ("REVIVE", "MAX REVIVE", "HYPER POTION", "MAX POTION", "FULL RESTORE")
            return "bag: " + ", ".join(f"{n.title()} {bag_count(state, (n,))}" for n in names)
        except Exception:
            return ""

    def _who_text(self) -> str:
        """자막 이름 칸: [게임 시간] 성격 | 모델 (에뮬레이터가 40자까지만 보여서 시간을 맨 앞에)"""
        t = getattr(self, "_shown_time", "")
        return (f"[{t}] " if t else "") + self.who_label(getattr(self, "_who_base", "") or "AI")

    def who_label(self, base: str) -> str:
        return f"{self.persona.title} | {base}" if self.persona else base

    # ---- 방송 자막 ----------------------------------------------------------
    def caption(self, kind: str, *args) -> None:
        """에뮬레이터 화면 아래 자막에 표시 (who / think / say / act). 지원하지 않으면 조용히 무시."""
        fn = getattr(self.bridge, kind, None)
        if callable(fn):
            try:
                fn(*args)
            except Exception:
                pass

    @staticmethod
    def describe(name: str, args: dict) -> str:
        if name == "walk":
            return f"walk {args.get('direction', '?')} x{args.get('steps', '?')}"
        if name == "press_buttons":
            return "press " + " ".join(str(b) for b in args.get("buttons", []))
        if name == "go_to":
            return f"go to {args.get('target', '?')}"
        if name == "fight":
            return f"use {args.get('move', '?')}"
        if name == "run_away":
            return "run away"
        if name == "catch":
            return "throw a Poke Ball"
        if name == "heal":
            return f"use {args.get('item', 'a Potion')}"
        if name == "switch":
            return f"switch to {args.get('pokemon', '?')}"
        if name == "learn":
            f = str(args.get("forget", "BEST"))
            return "keep old moves" if f.upper() in ("NONE", "NO") else f"forget {f} for a new move"
        if name == "buy":
            return f"buy {args.get('quantity', 5)} {args.get('item') or 'Poke Balls'}"
        if name == "record_lesson":
            return "lesson saved: " + str(args.get("lesson", ""))[:60]
        if name == "update_notes":
            return "updated the plan"
        return name

    @staticmethod
    def short_result(out: str) -> str:
        m = re.search(r"moved (\d+/\d+)", out)
        if m:
            return f"moved {m.group(1)}" + (" (blocked)" if "blocked" in out else "")
        return out.split(":")[0][:40]

    def action_summary(self, name: str, args: dict, out: str) -> str:
        return f"{self.describe(name, args)} -> {self.short_result(out)}"

    # ---- 행동 -------------------------------------------------------------
    def _press_idle_redirect(self, buttons: list) -> str:
        """피드백(game2 STUCK, 챔피언로드 2F (20,20)): 배틀이 끝난 뒤 배틀 밖에서 'press A' 만 6번+ ->
        위치/맵/HP 가 그대로인 채 A/B 만 5번 연속이면 대사가 없는 것이므로 공략대로 go_to 한다"""
        try:
            st = self.mem.state()
        except Exception:
            return ""
        if st.in_battle or not buttons or any(b not in ("A", "B") for b in buttons):
            self._press_idle = (None, 0)
            return ""
        sig = (st.map_name, st.x, st.y, tuple(getattr(m, "hp", 0) for m in st.party))
        last, n = self.__dict__.get("_press_idle", (None, 0))
        n = n + 1 if last == sig else 1
        self._press_idle = (sig, n)
        if n < 5:
            return ""
        self._press_idle = (None, 0)
        why = f"pressing {' '.join(buttons)} {n} times outside battle changed nothing"
        try:
            road = self._victory_road_hook() if str(st.map_name).startswith("VictoryRoad_") else ""
        except Exception:
            road = ""
        if road:
            return f"({why}) " + road
        guided = self._guided_now()
        if guided:
            return f"({why}, so went to {guided} as the plan says) " + self.do_go_to(guided)
        return ""

    def do_press(self, buttons: list[str]) -> str:
        buttons = buttons[:20]
        for b in buttons:
            if b == "WAIT":
                self.bridge.wait(30)
            else:
                self.bridge.press(b, hold=6, wait=24)
        return f"Pressed {len(buttons)} button(s): {' '.join(buttons)}"

    # 화살표 바닥(MB_SPIN_*)이 있는 맵 (pret: RocketHideout_B2F/B3F, ViridianCity_Gym). 밟으면 여러 칸 미끄러진다
    SPIN_MAPS = frozenset({"RocketHideout_B2F", "RocketHideout_B3F", "ViridianCity_Gym"})

    def _spin_map(self) -> bool:
        try:
            return self.mem.state().map_name in self.SPIN_MAPS
        except Exception:
            return False

    def _settle(self, pos):
        """미끄러지는 중이면 멈출 때까지 기다린 뒤의 위치"""
        for _ in range(40):
            self.bridge.wait(8)
            now = self._position()
            if now == pos:
                return now
            pos = now
        return pos

    # pret RocketHideout_Elevator/scripts.inc: 메뉴 B1F, B2F, B4F, EXIT (4개라 커서가 돈다, script_menu.c count>3),
    # 커서는 지금 층에서 시작 (multichoicedefault 0/1/2). 문은 (1,5)/(2,5) 의 MAP_DYNAMIC, (2,5) 가 화살표 출구
    ELEVATOR_FLOORS = ["RocketHideout_B1F", "RocketHideout_B2F", "RocketHideout_B4F", "EXIT"]

    def _ride_hideout_elevator(self) -> str:
        self._riding = True
        try:
            from .guide import _badly_hurt, current
            done = []
            st = self.mem.state()
            try:
                after_giovanni = current(st)[1].key == "tower"
            except Exception:
                after_giovanni = False
            # 많이 다쳤거나 비주기를 이겼으면 B1F 로 (아니면 B4F 에서 '치료하러 가라' -> 엘리베이터 -> 다시 B4F 반복)
            from .guide import _scope
            if after_giovanni and not _scope(st):
                after_giovanni = False   # 스코프를 안 주웠으면 B4F 로 (지오반니 자리 (20,5))
            want = "RocketHideout_B1F" if after_giovanni or _badly_hurt(st) else "RocketHideout_B4F"
            to = (getattr(st, "puzzle", {}) or {}).get("elevator_to", "")
            if to != want:
                cur = self.ELEVATOR_FLOORS.index(to) if to in self.ELEVATOR_FLOORS else 1
                downs = (self.ELEVATOR_FLOORS.index(want) - cur) % 4
                for attempt in range(2):
                    out = self.do_go_to("sign or machine at x=0, y=2")  # 도착하면 위를 보고 A -> "Which floor?"
                    if "arrived" not in out:
                        return "elevator: could not reach the floor panel: " + out
                    # 피드백(game1, B1F 에서 탐): 메뉴가 뜨기 전에 DOWN 이 눌려 몸이 (0,5) 로 내려감 -> 넉넉히 기다리고,
                    # DOWN 에 몸이 움직이면 메뉴가 안 열린 것 -> 다시 패널로
                    self.bridge.wait(180 + 180 * attempt)
                    p0 = self._position()
                    opened = True
                    for _ in range(downs):
                        self.bridge.press("DOWN", hold=6, wait=20)
                        if self._position() != p0:
                            opened = False
                            break
                    if not opened:
                        done.append("the floor menu was not open yet (moved instead)")
                        continue
                    self.bridge.press("A", hold=6, wait=30)
                    self.bridge.wait(240)  # 엘리베이터 흔들림
                    to = (getattr(self.mem.state(), "puzzle", {}) or {}).get("elevator_to", "")
                    done.append(f"rode the elevator (DOWN x{downs}, A) -> door now leads to {to or '?'}")
                    if to == want:
                        break
                if to != want:
                    return "elevator: " + "; ".join(done) + f". The floor did not change to {want[-3:]}: try again."
            x, y = self._position()[2:4]
            if x != 2:
                self.do_walk("RIGHT" if x < 2 else "LEFT", abs(2 - x))
            x, y = self._position()[2:4]
            self.do_walk("DOWN", max(1, 5 - y) + 1)  # (2,5) 에서 한 번 더 DOWN 이면 문으로 나간다
            here = self.mem.state().map_name
            done.append(f"walked out of the door -> now in {here}")
            return "elevator: " + "; ".join(done) + "."
        finally:
            self._riding = False

    def do_walk(self, direction: str, steps: int) -> str:
        steps = max(1, min(int(steps), 15))
        moved = 0
        start = self._position()
        reason = "done"
        dialog_closed = False
        spin = self._spin_map()
        for _ in range(steps):
            before = self._position()
            self.bridge.press(direction, hold=16, wait=2)
            after = self._position()
            if spin:
                after = self._settle(after)
            if after == before:  # 방향만 바뀌었을 수 있으니 한 번 더
                self.bridge.press(direction, hold=16, wait=2)
                after = self._position()
            if after == before and self._blocked_by_text(direction):
                # 대화창/컷신 중이라 방향키가 먹지 않음 (피드백: Pallet Town 북쪽 출구의 표지판 아주머니).
                # 벽으로 기록하면 다른 AI 들까지 "위로 못 감"으로 배운다 -> 기록하지 않고 A 로 닫아 본다
                # B: 글상자를 넘기고, 실수로 연 메뉴(START)도 닫는다. A 는 메뉴 안에서 엉뚱한 걸 고를 수 있음
                for _ in range(3):
                    self.bridge.press("B", hold=6, wait=24)
                    self.bridge.press(direction, hold=16, wait=2)
                    after = self._position()
                    if after != before or not self._blocked_by_text(direction):
                        break
                known = isinstance(getattr(self.mem, "overworld_cb2", None), int)
                again = getattr(self, "_ignored_at", None) == before
                if after == before and self._blocked_by_text(direction) and (known or again) and self._escape_menus():
                    self.bridge.press(direction, hold=16, wait=2)
                    after = self._position()
                if after == before and self._blocked_by_text(direction):
                    self._ignored_at = before                   # 같은 자리에서 또 막히면 메뉴 탈출을 시도
                    reason = ("your input was IGNORED: a text box or cutscene is open (not a wall). "
                              "Press A (or B) until the text is gone, then walk again")
                    break
                dialog_closed = True
            self.learn.record_step(direction, self._named(before), self._named(after))
            if after == before:
                reason = "blocked (wall/NPC/ledge, or a dialog is open)"
                break
            moved += 1
            try:
                self.mem.overworld_cb2 = self.mem.u32(G_MAIN_CB2)   # 걸어졌다 = 필드 화면 (_escape_menus 기준)
            except Exception:
                pass
            if after[:2] != before[:2]:
                reason = "map changed"
                break
            if self._in_battle():
                reason = "battle started"
                break
        end = self._position()
        note = " (a text box or menu was open; pressed B to close it)" if dialog_closed else ""
        return (f"walk {direction}: moved {moved}/{steps} tiles, stopped: {reason}{note}. "
                f"Position ({start[2]},{start[3]}) -> ({end[2]},{end[3]})")

    # 피드백: 달맞이산 B2F (31,13) -> (5,10) 사다리는 113걸음. 80 에서 끊기면 다음 턴에 모델이 다른 곳으로 감
    GO_TO_MAX_STEPS = 200
    BAD_TILE_SECONDS = 120
    # (맵, x, y, 방향) -> 대신 갈 목표. 나오자마자 그 방향으로 걸으면 방금 나온 문으로 되돌아가는 자리 (pret 워프 좌표)
    BACK_DOORS = {("CeruleanCity", 31, 8, "DOWN"): "SOUTH"}

    def _walk_into_exit_off_plan(self, st, direction: str, steps: int) -> str:
        """피드백(game2): 무인발전소에 들어오자마자 'walk DOWN 3' 으로 입구 매트를 밟고 다시 10번도로로 나감 ->
        'go_to PowerPlant' -> 또 'walk DOWN 3' 을 몇 시간 반복 (공략은 'go_to Zapdos'). 걷는 길 위에 출구가 있고
        그 출구의 맵이 공략의 RIGHT NOW 에 없으면 공략 목표로 대신 간다"""
        dx, dy = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}[direction]
        path = {(st.x + dx * i, st.y + dy * i) for i in range(1, max(1, min(int(steps), 15)) + 1)}
        dest = None
        for n in getattr(st, "nearby", []) or []:
            m = re.match(r"EXIT .*?at x=(\d+)(?:\.\.(\d+))?, y=(\d+) -> (\w+)", n)
            if not m:
                continue
            x0, x1, y = int(m.group(1)), int(m.group(2) or m.group(1)), int(m.group(3))
            if any(x0 <= px <= x1 and py == y for px, py in path):
                dest = m.group(4)
                break
        if not dest:
            # 피드백(game1/2): 무인발전소 입구 매트 (5,38) 위에 도착 -> 'walk DOWN 1' 로 다시 10번도로 -> 반복.
            # 걷는 길엔 지금 칸이 없어서 위 검사가 못 잡음: 'standing ON the EXIT to X: walk D' 와 같은 방향이면 나감
            for n in getattr(st, "nearby", []) or []:
                m = re.match(r"You are standing ON the EXIT to (\w+): walk (\w+) 1", n)
                if m and m.group(2) == direction:
                    dest = m.group(1)
                    break
        if not dest:
            # 피드백(game2): 6번도로 맨 아래 (12,39) 에서 'walk DOWN 1' -> 갈색시티 -> 'go_to Route6' -> 반복.
            # 걷는 방향 그대로 몇 칸이면 맵 끝을 넘는 길 (MAP EDGE ...; walk: DOWN 1) 도 출구로 본다
            for n in getattr(st, "nearby", []) or []:
                m = re.match(r"MAP EDGE \w+ -> (\w+); walk: (\w+) (\d+)$", n)
                if m and m.group(2) == direction and int(m.group(3)) <= int(steps):
                    dest = m.group(1)
                    break
        if not dest:
            return ""
        try:
            from .guide import goal_text
            now = next((ln for ln in goal_text(st).splitlines() if ln.startswith("RIGHT NOW")), "")
        except Exception:
            return ""
        body = self._now_body(now)
        if "go_to" not in body or dest.lower() in body.lower():
            return ""
        guided = self._guided_now()
        if not guided or guided.lower() == dest.lower():
            return ""
        return (f"(walking {direction} here goes out through the exit to {dest}, but the plan says go_to {guided}, "
                f"so went there instead) " + self.do_go_to(guided))

    def _walk_out_wrong_door(self, st) -> str:
        """피드백(game1): 15번도로 관문 동쪽 문 (11,6) 에 도착 -> Nearby 의 '출구 위에 서 있음: RIGHT 1 더' 를 보고
        walk RIGHT -> 방금 들어온 문으로 나감 -> 다시 들어옴 반복 (공략은 서쪽 문 x=1, y=6). 출구 칸 위에서 걷는데
        공략의 RIGHT NOW 목표가 다른 칸의 출구면 그 목표로 간다"""
        try:
            routes = getattr(self.mem, "routes", {}) or {}
            here = f" at x={st.x}, y={st.y}"
            on_exit = any(k.endswith(here) and kind == "exit" for k, (kind, _) in routes.items())
            if not on_exit:
                return ""
            guided = self._guided_now()
            if not guided or " at x=" not in guided or guided.lower().endswith(here):
                return ""
            return (f"(you are standing on the door you came in by; walking would go back out, so went to {guided} "
                    f"as the plan says) " + self.do_go_to(guided))
        except Exception:
            return ""

    def _enter_safari(self) -> str:
        """피드백(game3): 사파리존 입구 (4,4) 에서 'go_to SafariZone_Center' -> no walkable path 반복. pret
        FuchsiaCity_SafariZone_Entrance: y=3 줄을 밟으면 '$500 에 할래?' YES/NO -> go_to 가 글을 B 로 닫아 NO ->
        한 칸 뒤로 밀림 (ForcePlayerBack) -> 그 칸들을 '못 가는 칸'으로 기억해 길이 끊김. 직접 걸어 올라가 A 로 YES."""
        st = self.mem.state()
        if st.money < 500:
            return (f"The Safari Zone costs $500 and you have ${st.money}. Win trainer battles first (or sell items), "
                    "then come back.")
        bad = getattr(self.mem, "bad_tiles", None)
        if isinstance(bad, dict):
            bad.pop((st.map_group, st.map_num), None)    # 밀려나며 기억한 '못 가는 칸' 을 지운다
        if st.y > 4:
            out = self.do_walk("UP", st.y - 4)
            if "moved" not in out:
                return out
        st = self.mem.state()
        if st.x not in (3, 4, 5):
            self.do_walk("LEFT" if st.x > 4 else "RIGHT", abs(st.x - 4))
        self.bridge.press("UP", hold=8, wait=40)         # 트리거 줄 (x 3~5, y 3)
        for _ in range(14):                              # 글 -> YES (기본 커서) -> 사파리볼 받음 -> 안으로
            self.bridge.press("A", hold=6, wait=50)
            if self.mem.state().map_name != "FuchsiaCity_SafariZone_Entrance":
                break
        after = self.mem.state()
        if after.map_name != "FuchsiaCity_SafariZone_Entrance":
            return (f"Paid $500 and entered the Safari Zone ({after.map_name}). You have limited steps: follow the "
                    "plan straight to the goal.")
        return (f"Tried to enter the Safari Zone (pressed A to answer YES) but you are still at the entrance "
                f"({after.x},{after.y}). Money ${after.money}. Press A if text is showing.")

    def _victory_road_hook(self) -> str:
        try:
            st = self.mem.state()
            if st.map_name == "SeafoamIslands_B3F" and not st.in_battle:
                from .guide import current
                stage = current(st)[1]
                if stage is not None and stage.key == "articuno" and not (st.puzzle or {}).get("b3f_done"):
                    return self._seafoam_b3f()
                return ""
            if st.map_name == "Route23" and not st.in_battle:
                from .guide import current
                if current(st)[1] is not None and current(st)[1].key == "league":
                    return self._route23_train(st)
                return ""
            if not st.map_name.startswith("VictoryRoad_"):
                return ""
            from .guide import current, prep_ready
            if current(st)[1] is None or current(st)[1].key != "league":
                return ""
            if (st.map_name == "VictoryRoad_1F" and not st.in_battle and not prep_ready(st)
                    and not (st.puzzle or {}).get("vr1")):
                # 사용자 요청: 챔피언로드 전에 키운다 -> 입구로 나가 23번도로 풀숲에서
                return "(train before Victory Road) " + self.do_go_to("Route23")
            return self._victory_road(st)
        except Exception as e:  # 바위 밀기가 실패해도 보통 go_to/walk 는 된다
            self._guided_dbg = f"victory road error {type(e).__name__}: {e}"[:80]
            return ""

    def _route23_train(self, st) -> str:
        """사용자 요청: 챔피언로드 전에 23번도로 풀숲 (pret Lv32~44) 에서 키운다. 풀숲 줄 (13..16, 42) 까지 걸어가
        좌우로 왔다 갔다 한다. 배틀이 나면 멈추고 (약한 포켓몬이 먼저 나와 경험치를 나눔), 많이 다쳤으면 하지 않는다"""
        from .guide import ROUTE23_GRASS, _badly_hurt, prep_ready, _prep_note
        if prep_ready(st) or _badly_hurt(st) or self._trainee_down(st):
            return ""
        xs = [x for x, _ in ROUTE23_GRASS]
        try:
            lead = self._ensure_trainee_lead()
        except Exception:
            lead = ""
        log = [lead.strip()] if lead else []
        if (st.x, st.y) not in ROUTE23_GRASS:
            reach = getattr(self.mem, "reach", None) or {}
            path = reach.get(ROUTE23_GRASS[0])
            if path is None:
                return ""                     # 물 건너 남쪽: 공략대로 go_to (파도타기) 하면 입구 쪽 땅에 닿는다
            why = self._walk_path(path)
            if why:
                return f"Training on Route 23: walking to the tall grass stopped ({why})."
            log.append("walked to the tall grass")
        for i in range(8):
            st = self.mem.state()
            if st.in_battle:
                return (f"Training on Route 23 ({_prep_note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if (st.x, st.y) not in ROUTE23_GRASS:
                break
            d, n = ("RIGHT", max(xs) - st.x) if st.x < max(xs) else ("LEFT", st.x - min(xs))
            self.do_walk(d, n)
            log.append(f"{d} {n}")
        return f"Training on Route 23 ({_prep_note(self.mem.state())}): {', '.join(log)} in the tall grass."

    def _league_trainee(self, st):
        """사천왕 준비 중 키울 포켓몬 (칸, 포켓몬): Lv50 아래에서 가장 높은 (데미지 기술 있는) 포켓몬. 기절해도 포함"""
        try:
            from .guide import LEAGUE_LEVEL
        except Exception:
            return None
        party = st.party or []
        below = [(i, m) for i, m in enumerate(party) if m.level < LEAGUE_LEVEL and any(mv.power for mv in m.moves)]
        return max(below, key=lambda im: (im[1].level, -im[0])) if below else None

    def _trainee_down(self, st) -> bool:
        """키울 포켓몬이 기절했거나 HP 30% 아래 -> 훈련 말고 회복 (석영고원 센터)"""
        best = self._league_trainee(st)
        return best is not None and best[1].hp < best[1].max_hp * 0.3

    VR2_TRAIN_Y, VR2_TRAIN_X = 11, (40, 47)

    def _vr2_train(self, st) -> str:
        """피드백(game4): 2F 출구 쪽에서 '왼쪽 4, 오른쪽 4 걸으며 훈련' 안내 대신 출구 (48,12) 와 23번도로를 30분 오감.
        pret 지도: 출구 바로 위 줄 y=11 은 x=36..48 이 동굴 바닥 -> 그 줄에서 x=40..47 을 왔다 갔다 한다.
        많이 다쳤으면 하지 않는다 (공략이 석영고원 센터로 보냄)"""
        from .guide import _badly_hurt, _prep_note
        if _badly_hurt(st):
            return ""
        if self._trainee_down(st):
            return ("Training stopped: the Pokemon being trained is fainted or very low, so went to heal at Indigo "
                    "Plateau first: " + self.do_go_to("Route23 at x=48, y=12"))
        lo, hi = self.VR2_TRAIN_X
        # 피드백(game4): 훈련 중인데 선두가 ZAPDOS Lv56 -> 라프라스 Lv36 이 1시간째 그대로. 바위/훈련 hook 은 go_to 의
        # '키울 포켓몬을 맨 앞으로' 보다 먼저 돌아서 선두를 안 바꿨다
        try:
            lead = self._ensure_trainee_lead()
        except Exception:
            lead = ""
        log = [lead.strip()] if lead else []
        if lead:
            st = self.mem.state()
            if st.in_battle or st.map_name != "VictoryRoad_2F":
                return lead
        rows = (self.VR2_TRAIN_Y - 1, self.VR2_TRAIN_Y)          # y=10, 11 둘 다 바닥
        if st.y not in rows:
            if st.y < self.VR2_TRAIN_Y or not lo <= st.x <= hi + 1:
                return ""
            self.do_walk("UP", st.y - self.VR2_TRAIN_Y)
            log.append("UP to the cave floor")
        for _ in range(8):
            st = self.mem.state()
            if st.in_battle:
                return (f"Training in Victory Road 2F ({_prep_note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if st.y not in rows or not lo - 1 <= st.x <= hi + 1:
                break
            d, n = ("LEFT", st.x - lo) if st.x > (lo + hi) // 2 else ("RIGHT", hi - st.x)
            if n <= 0:
                d, n = ("LEFT", 1) if d == "RIGHT" else ("RIGHT", 1)
            self.do_walk(d, n)
            log.append(f"{d} {n}")
        return f"Training in Victory Road 2F ({_prep_note(self.mem.state())}): {', '.join(log)} in the cave."

    def _walk_path(self, path) -> str:
        """reach 경로(방향 목록)를 같은 방향끼리 묶어 걷는다. 다 걸으면 '', 막히면 그 이유"""
        i = 0
        while i < len(path):
            n = 1
            while i + n < len(path) and path[i + n] == path[i]:
                n += 1
            out = self.do_walk(path[i], n)
            if f"moved {n}/" not in out:
                return out.split("stopped: ")[-1].split(".")[0] if "stopped: " in out else "blocked"
            i += n
        return ""

    # pret field_moves.inc EventScript_StrengthBoulder: 'It's a big boulder...\p Would you like to use STRENGTH?' (A, A=YES)
    # -> 힘 애니메이션 -> '{MON} used STRENGTH!\p ...move boulders around!' (2쪽). 피드백(game3/4): 애니메이션이 길면 B 하나가
    # 먹혀 글이 남고 첫 밀기가 실패 ('did not move DOWN from (7,17)'). 넉넉히 기다리고 B 를 한 번 더 (맵에서 B 는 무해)
    STRENGTH_KEYS = (("A", 60), ("A", 60), ("A", 200), ("B", 50), ("B", 50), ("B", 50))

    def _use_strength(self, d: str, force: bool = False) -> bool:
        """바위를 보고 STRENGTH 를 켠다. 피드백(game4): 정해 둔 A,A,A,B,B,B 는 글이 느리게 찍히면 B 가 YES/NO 창에서
        NO 가 되어 (pret EventScript_DontUseStrength) 힘이 안 켜짐 -> 'used STRENGTH again' 뒤에도 밀기 실패.
        A 를 하나씩 누르며 게임 플래그 FLAG_SYS_USE_STRENGTH (0x805) 가 켜질 때까지 보고, 켜진 뒤에만 B 로 글을 닫는다"""
        self.bridge.press(d, hold=6, wait=12)
        on = False
        for _ in range(8):
            self.bridge.press("A", hold=6, wait=70)
            try:
                on = bool((self.mem.state().puzzle or {}).get("strength"))
            except Exception:
                on = False
            if on and not (force and _ < 4):
                break                                   # force: 플래그를 믿을 수 없으니 A 를 5번 (YES 기본, 남는 A 는 무해)
        self.bridge.wait(90) if hasattr(self.bridge, "wait") else None
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=50)      # '{MON} used STRENGTH!' 두 쪽 (맵에서 B 는 무해)
        return on

    def _push_once(self, d: str, strength_on: bool) -> None:
        """바위 쪽을 보고 방향키. STRENGTH 를 아직 안 썼으면 A -> YES 로 켠다 (맵을 옮기면 꺼짐)"""
        if not strength_on:
            self._use_strength(d)
        self.bridge.press(d, hold=8, wait=48)

    def _seafoam_b3f(self) -> str:
        """쌍둥이섬 B3F: 바위 둘 (12,16)/(6,17) 을 구멍에 밀어 B4F 물살을 멈춘다 (boulders.SEAFOAM_B3F, Sokoban BFS).
        배틀로 끊겨도 바위 위치와 게임 플래그로 어디까지 했는지 다시 알아내 이어 간다."""
        from .boulders import SEAFOAM_B3F, next_push, positions
        log, pushes = [], 0
        for _ in range(60):
            st = self.mem.state()
            if st.in_battle or st.map_name != "SeafoamIslands_B3F":
                break
            pz = st.puzzle or {}
            if pz.get("b3f_done"):
                head = f"Seafoam B3F: pushed {pushes} boulder(s) into the holes, the current below is stopped. "
                return head + self.do_go_to("SeafoamIslands_B4F at x=12, y=9")
            boulders = set(getattr(self.mem, "boulders", set()) or set())
            step = None
            for name, chain in SEAFOAM_B3F:
                if (name == "6" and pz.get("fell6")) or (name in ("3", "4", "5") and pz.get("fell3")):
                    continue
                k = next_push(chain, boulders, (st.x, st.y))
                if k is None:
                    return ("Seafoam B3F: a boulder is out of place (pushed by hand?). Leave this floor (go_to "
                            "SeafoamIslands_B2F at x=8, y=14) and come back to reset the boulders. "
                            f"({', '.join(log) or 'no push yet'})")
                if k >= len(chain):
                    continue
                step = (name, chain, k)
                break
            if step is None:
                break
            name, chain, k = step
            px, py, d = chain[k]
            if (st.x, st.y) != (px, py):
                reach = getattr(self.mem, "reach", None) or {}
                path = reach.get((px, py))
                if path is None:
                    return (f"Seafoam B3F: cannot reach the spot ({px},{py}) to push the boulder from here. "
                            f"({', '.join(log) or 'no push yet'})")
                why = self._walk_path(path)
                if why:
                    log.append(why)
                    if self.mem.state().in_battle:
                        break
                continue
            target = positions(chain)[k + 1]
            last = k + 1 == len(chain) and name in ("3", "6")
            self._push_once(d, bool(pz.get("strength")))
            if not pz.get("strength"):
                log.append("used STRENGTH")
            st = self.mem.state()
            moved = target in (getattr(self.mem, "boulders", set()) or set())
            if last:
                moved = bool((st.puzzle or {}).get("fell3" if name == "3" else "fell6"))
            if not moved:
                self.bridge.press(d, hold=8, wait=48)       # 처음 한 번은 몸만 돌 수 있다
                st = self.mem.state()
                moved = (bool((st.puzzle or {}).get("fell3" if name == "3" else "fell6")) if last
                         else target in (getattr(self.mem, "boulders", set()) or set()))
            if moved:
                pushes += 1
                if last:
                    log.append(f"boulder fell into the hole at {target}")
                continue
            log.append(f"the boulder did not move {d} from ({px},{py})")
            break
        st = self.mem.state()
        tail = " A battle started: fight it, then use go_to again to keep pushing." if st.in_battle else ""
        return (f"Seafoam B3F: pushed {pushes} boulder(s), now at {st.map_name} ({st.x},{st.y}).{tail} "
                f"({', '.join(log) or 'ok'})")

    def _vr_strong_lead(self, st) -> bool:
        """사용자 요청: 챔피언로드를 지나는 동안은 센 포켓몬을 맨 앞에 (game1/game2 가 약한 훈련 포켓몬을 앞세웠다가
        계속 전멸). 2F 출구 쪽 훈련 자리에서만 예전처럼 키울 포켓몬을 앞에 세운다"""
        name = str(getattr(st, "map_name", "") or "")
        if not name.startswith("VictoryRoad_"):
            return False
        try:
            from .boulders import in_2f_exit_area
            from .guide import league_ready
            if name == "VictoryRoad_2F" and in_2f_exit_area(st.x, st.y) and not league_ready(st):
                return False
        except Exception:
            pass
        return True

    def _victory_road(self, st) -> str:
        """챔피언로드: 공략이 BFS 로 구한 순서대로 바위를 밀고 (STRENGTH), 다 밀면 다음 출구로 간다 (boulders.py).
        야생/트레이너 배틀로 끊겨도 게임 변수와 바위 위치로 어디까지 했는지 다시 알아내 이어 간다.
        2F 출구 쪽에서 아직 E4 준비가 안 됐으면 ('' 을 돌려줘) 모델이 걸으며 훈련한다."""
        from .boulders import CHAINS, in_2f_exit_area, next_push, plan, positions
        from .guide import league_ready
        floor = st.map_name[len("VictoryRoad_"):]
        if floor not in ("1F", "2F", "3F") or st.in_battle:
            return ""
        if floor == "2F" and in_2f_exit_area(st.x, st.y) and not league_ready(st):
            return self._vr2_train(st)
        log, pushes = [], 0
        # 피드백(game1): 챔피언로드를 지나는 동안 선두가 VENONAT Lv29 (예전 훈련 선두) 그대로 -> 사천왕 준비로 키울
        # 포켓몬 (Lv50 아래 가장 높은 쪽, 예: 라프라스) 을 맨 앞으로. 바위 밀기 hook 은 go_to 의 선두 정리보다 먼저 돈다
        try:
            lead = self._ensure_trainee_lead(strongest=self._vr_strong_lead(st))
        except Exception:
            lead = ""
        if lead:
            log.append(lead.strip()[:80])
            st = self.mem.state()
            if st.in_battle or not st.map_name.endswith(floor):
                return lead
        self._vr_restrength = False      # 한 번 부를 때마다 STRENGTH 다시 켜기는 한 번까지
        for _ in range(120):
            st = self.mem.state()
            if st.in_battle or not st.map_name.endswith(floor):
                break
            reach = getattr(self.mem, "reach", None)
            reach = {} if reach is None else reach
            chain_name, exit_name = plan(floor, st.puzzle or {}, st.x, st.y, lambda xy: xy in reach)
            if chain_name is None:
                head = f"Victory Road: pushed {pushes} boulder(s). " if pushes else ""
                return head + self.do_go_to(exit_name)
            chain = CHAINS[chain_name]
            boulders = set(getattr(self.mem, "boulders", set()) or set())
            k = next_push(chain, boulders, (st.x, st.y))
            if k is None:
                # 피드백(game1 STUCK 40번): '바위가 제자리가 아님: 층을 나갔다 오라' 는 말만 반복하고 AI 는 안 나감.
                # pret: 지도를 다시 읽으면 바위는 처음 자리로 (스위치 변수는 남음) -> 가장 가까운 다른 층 사다리로 직접 나간다
                resets = self.__dict__.setdefault("_vr_resets", {})
                if resets.get(floor, 0) < 3:
                    routes = getattr(self.mem, "routes", {}) or {}
                    exits = [(len(v[1] or []), key) for key, v in routes.items()
                             if v[0] == "exit" and key.startswith("victoryroad_") and v[1] is not None]
                    if exits:
                        resets[floor] = resets.get(floor, 0) + 1
                        key = min(exits)[1]
                        return ("Victory Road: a boulder is out of place, so left this floor to reset the boulders "
                                f"(go_to again from the next floor comes back): " + self.do_go_to(key))
                return (f"Victory Road: a boulder is out of place (pushed by hand?). Leave this floor and come back "
                        f"to reset the boulders. ({', '.join(log)})")
            if k >= len(chain):   # 바위는 스위치 위인데 변수가 아직: 한 번 더 상태를 읽는다
                break
            px, py, d = chain[k]
            if (st.x, st.y) != (px, py):
                path = reach.get((px, py))
                if path is None:
                    return (f"Victory Road: cannot reach the spot ({px},{py}) to push the boulder from here. "
                            f"({', '.join(log)})")
                walked_ok = True
                i = 0
                while i < len(path):
                    n = 1
                    while i + n < len(path) and path[i + n] == path[i]:
                        n += 1
                    out = self.do_walk(path[i], n)
                    if f"moved {n}/" not in out:
                        walked_ok = False
                        log.append(out.split("stopped: ")[-1].split(".")[0] if "stopped: " in out else "blocked")
                        break
                    i += n
                if not walked_ok:
                    if self.mem.state().in_battle:
                        break
                    continue
                continue
            # 밀기: 바위 쪽을 보고 방향키. STRENGTH 를 아직 안 썼으면 A -> YES 로 켠다
            target = positions(chain)[k + 1]
            if not (st.puzzle or {}).get("strength"):
                log.append("used STRENGTH" if self._use_strength(d) else "STRENGTH did not turn on")
            self.bridge.press(d, hold=8, wait=48)
            self.mem.state()
            if target in (getattr(self.mem, "boulders", set()) or set()) or chain_name == "3D":
                pushes += 1
                self._vr_restrength = False
                continue
            self.bridge.press(d, hold=8, wait=48)   # 처음 한 번은 몸만 돌 수 있다
            self.mem.state()
            if target in (getattr(self.mem, "boulders", set()) or set()):
                pushes += 1
                continue
            # 피드백(game3): 2F (6,16) 에서 'did not move' 반복 - 힘 플래그를 켜진 걸로 읽어 STRENGTH 를 다시 안 씀.
            # 실패하면 한 번은 바위를 보고 A -> YES 로 다시 켠다 (이미 켜져 있으면 '...possible to move' 한 쪽만 뜸)
            if not getattr(self, "_vr_restrength", False):
                self._vr_restrength = True
                self._use_strength(d, force=True)
                log.append("used STRENGTH again")
                continue
            log.append(f"the boulder did not move {d} from ({px},{py})")
            break
        st = self.mem.state()
        where = f"now at {st.map_name} ({st.x},{st.y})"
        tail = " A battle started: fight it, then use go_to again to keep pushing." if st.in_battle else ""
        return f"Victory Road: pushed {pushes} boulder(s), {where}.{tail} ({', '.join(log) or 'ok'})"

    def _guided_now(self) -> str:
        """공략의 RIGHT NOW 줄이 짚는 go_to 목표 (없으면 '')."""
        try:
            from .guide import goal_text
            now = next((ln for ln in goal_text(self.mem.state()).splitlines()
                        if ln.startswith("RIGHT NOW")), "")
        except Exception as e:
            now, self._guided_dbg = "", f"guide error {type(e).__name__}: {e}"[:80]
            return ""
        got = self._guide_target(now) if now else ""
        if not got:   # 피드백에 왜 못 찾았는지 남긴다
            self._guided_dbg = (f"no plan target (routes {len(getattr(self.mem, 'routes', {}) or {})}; "
                                f"plan: {now[:70] or 'none'})")
        return got

    # ---- 사용자 요청: 한 마리로는 못 민다. 야생에서 잡고, 약한 포켓몬도 키운다 ------------------------------------
    TEAM_TARGET = 4          # 이 수보다 적으면 처음 보는 종류는 잡는다
    TWO_TURN_MOVES = frozenset({"SOLARBEAM", "SKYATTACK", "RAZORWIND", "SKULLBASH", "FLY", "DIG", "DIVE", "BOUNCE"})
    LEAGUE_GAP = 12          # 사천왕 방: 효과가 굉장한 기술이 있으면 이만큼 낮아도 선두 후보
    TRAIN_GAP = 6            # 가장 센 포켓몬보다 이만큼 이상 낮으면 '키울 포켓몬'
    # 사용자 요청: 프리저 대신 LAPRAS 를 키워서 리그를 민다 (pret Lapras: Lv31 ICE BEAM -> 목호의 드래곤 4배/2배)
    FOCUS_TRAINEE = 131      # LAPRAS: 키울 포켓몬이 여럿이면 이 종을 먼저

    @staticmethod
    def _ghost_marowak(st) -> bool:
        """pret PokemonTower_6F_EventScript_MarowakGhost: 계단 앞 유령 마로왁. 잡을 수 없고(공을 피함), 도망치면 위로
        밀려나 다시 막힌다 -> 반드시 싸워서 이긴다"""
        foe = getattr(st, "battle_enemy", None)
        return (getattr(st, "map_name", "") == "PokemonTower_6F" and foe is not None
                and str(getattr(foe, "species", "")).upper() == "MAROWAK")

    def _want_catch(self, st) -> bool:
        from .advisor import BALLS, WEAK_BST, bag_count, catch_value
        from .gamedata import SPECIES
        foe = st.battle_enemy
        if self._ghost_marowak(st) or "safari" in (getattr(st, "battle_kind", "") or ""):
            return False
        if not st.in_battle or "wild" not in st.battle_kind or not foe or foe.hp == 0:
            return False
        if len(st.party) >= 6 or not bag_count(st, BALLS):
            return False
        if foe.species_id in {m.species_id for m in st.party}:
            return False
        if SPECIES.get(foe.species_id, (None, None, None, 0))[3] < WEAK_BST and len(st.party) >= 2:
            return False
        me = st.battle_player
        if me and me.max_hp and me.hp < me.max_hp * 0.25:
            return False   # 내 포켓몬이 위험하면 잡기보다 살기
        return len(st.party) < self.TEAM_TARGET or catch_value(st, foe.species_id)[0] >= 1

    def _trainees(self, st, foe) -> list:
        """경험치를 먹일 약한 포켓몬 (살아 있고, 체력 절반 이상, 데미지 기술 있음, 상대가 너무 세지 않음)"""
        if not st.party:
            return []
        top = max(m.level for m in st.party)
        me = st.battle_player
        out = []
        for m in st.party:
            if me and m.species_id == me.species_id and m.level == me.level:
                continue
            if m.hp < m.max_hp * 0.5 or m.level > top - self.TRAIN_GAP:
                continue
            if not any(mv.power and mv.pp > 0 for mv in m.moves):
                continue
            if foe and foe.level > m.level + 4:
                continue
            out.append(m)
        # 피드백(game1): 사천왕 준비 중인데 배틀 안 훈련은 가장 낮은 VENONAT Lv29 를 내보냄 -> Lv50 4마리째가 될
        # 포켓몬 (Lv50 아래 가장 높은 쪽) 을 먼저
        lt = None
        try:
            from .guide import current, league_ready
            stage = current(st)[1]
            if stage is not None and stage.key == "league" and not league_ready(st):
                lt = self._league_trainee(st)
        except Exception:
            lt = None
        pick = (lt[1].species_id, lt[1].level) if lt else None
        if lt:
            # 피드백(game1): 라프라스 HP 가 낮자 이미 Lv57 인 ZAPDOS 를 '뒤처졌다'며 훈련 -> Lv50 이상은 리그 준비에 안 보탬
            # 피드백(game1): 라프라스가 쓰러지자 챔피언로드에서 PARASECT Lv27 을 훈련으로 내보냄 -> 리그 준비 중엔
            # 리그용으로 키우는 그 포켓몬만 (사용자: 라프라스를 키워서 밀기)
            out = [m for m in out if (m.species_id, m.level) == pick]
        return sorted(out, key=lambda m: ((m.species_id, m.level) != pick, m.species_id != self.FOCUS_TRAINEE, m.level))

    # pret src/data/party_menu.h sFieldMoves: 파티 화면 하위 메뉴는 SUMMARY, (기술 순서대로) 필드 기술, SWITCH, ITEM, CANCEL
    FIELD_MOVE_IDS = frozenset({148, 15, 19, 70, 57, 249, 127, 100, 91, 208, 135, 230})

    def _trainee_slot(self, st):
        """맨 앞에 세울 키울 포켓몬 칸. 배틀이 시작되면 바로 센 포켓몬과 바꿔서, 맞지 않고 경험치만 나눠 받는다
        (3세대: 상대와 마주한 포켓몬은 모두 경험치를 나눠 받음). 피드백: VENUSAUR Lv45 혼자, 나머지 Lv10~20 에서 멈춤"""
        party = st.party or []
        if len(party) < 2:
            return None
        top = max(m.level for m in party)
        cands = [(i, m) for i, m in enumerate(party) if m.hp > 0 and m.level <= top - self.TRAIN_GAP]
        try:
            from .guide import LEAGUE_LEVEL, current, league_ready
            league = current(st)[1] is not None and current(st)[1].key == "league" and not league_ready(st)
        except Exception:
            league = False
        if league:
            # 피드백(game4): 라프라스 Lv39 가 기절하자 ZUBAT Lv17 을 선두로 -> 금방 쓰러짐. 키울 포켓몬이 기절했으면
            # 다른 약한 포켓몬으로 바꾸지 않는다 (회복하러 감: _trainee_down)
            best = self._league_trainee(st)
            if best is not None and best[1].hp == 0:
                return None
            # 피드백(game4): 사천왕 준비 (Lv50 4마리) 인데 ZAPDOS Lv56 (이미 50 넘음) 을 선두로 세워 라프라스 Lv36 이
            # 1시간째 그대로. 50 아래에서 가장 높은 (데미지 기술이 있는) 포켓몬을 키운다 = 4마리째에 가장 빨리 닿는다
            below = [(i, m) for i, m in cands if m.level < LEAGUE_LEVEL and any(mv.power for mv in m.moves)]
            if below:
                return max(below, key=lambda im: (im[1].level, -im[0]))[0]
        if not cands:
            return None
        try:
            from .advisor import mult, next_gym, types_of
            gym = next_gym(st)
            gtypes = gym[2] if gym else ()
        except Exception:
            gtypes = ()

        def score(im):
            m = im[1]
            good = 0
            try:
                good = int(bool(gtypes) and max(mult(t, gtypes) for t in types_of(m)) >= 2)
            except Exception:
                pass
            return (m.species_id == self.FOCUS_TRAINEE, good, any(mv.power for mv in m.moves), m.level)
        return max(cands, key=score)[0]

    @staticmethod
    def _types(mon):
        try:
            from .advisor import types_of
            return tuple(types_of(mon))
        except Exception:
            return ()

    @classmethod
    def _matchup(cls, m, ftypes) -> float:
        """상대 타입에 대한 상성 점수: 가장 센 공격기 배율 - 상대 타입에게 맞는 가장 큰 배율 (높을수록 좋음)"""
        if not ftypes:
            return 0.0
        from .advisor import mult
        mine = cls._types(m)
        off = max((mult(mv.type, ftypes) for mv in m.moves if mv.power and mv.pp > 0 and mv.type), default=0.0)
        dfn = max((mult(t, mine) for t in ftypes), default=1.0) if mine else 1.0
        return off - dfn

    def _swap_out_trainee(self, st):
        """배틀 중 맨 앞의 약한 포켓몬이 센 상대와 마주하면 한 번 센 포켓몬으로 바꾼다 (교체는 공격보다 먼저 일어남)"""
        me, foe = getattr(st, "battle_player", None), getattr(st, "battle_enemy", None)
        if not me or not foe or me.hp == 0 or not st.party or foe.hp == 0:
            return None
        top = max(m.level for m in st.party)
        if me.level > top - self.TRAIN_GAP or foe.level <= me.level + 4:
            return None
        key = (foe.species_id, foe.level, foe.max_hp)
        if getattr(self, "_swap_key", None) == key or self._just_switched_in(st):
            return None
        # 피드백(game3): 강연(불꽃) 전에 레벨만 보고 VENUSAUR 를 내보내 쓰러짐 (ZAPDOS Lv50 이 있었는데).
        # 센 포켓몬들 중 상성(때리는 쪽 + 맞는 쪽)이 좋은 쪽을 고른다
        ftypes = self._types(foe)
        strong = max((m for m in st.party if m.hp > m.max_hp * 0.4 and m.level > top - self.TRAIN_GAP),
                     key=lambda m: (self._matchup(m, ftypes), m.level, m.hp), default=None)
        if strong is None:
            return None
        self._swap_key = key
        return (f"Training: {me.species} Lv{me.level} came out first to share the EXP, now the strong "
                f"{strong.species} takes over: " + self.do_switch(f"{strong.species} Lv{strong.level}"))

    def _just_switched_in(self, st) -> bool:
        """사용자: 3번을 냈다가 바로 4번을 내는 짓 왜 하냐 -> 교체해서(또는 쓰러져서) 들어온 포켓몬은 같은 상대 앞에서
        다시 바꾸지 않는다 (들어오자마자 또 바꾸면 한 턴을 버리고 공짜로 한 대 맞는다)"""
        me, foe = getattr(st, "battle_player", None), getattr(st, "battle_enemy", None)
        if not me or not foe:
            return False
        if getattr(self, "_switch_lock", None) != (me.species_id, me.level, foe.species_id, foe.max_hp):
            return False
        # 피드백(game4 STUCK, 국화 방): VENUSAUR (CUT 만 PP 남음: 고스트에 0) 가 GENGAR 앞에 들어온 뒤 'switch ZUBAT'
        # 를 6번 막음. 데미지를 줄 기술이 없으면 막지 않는다
        from .advisor import _move_scores, types_of
        try:
            return max((x[0] for x in _move_scores(me, types_of(foe), foe)), default=0) > 0
        except Exception:
            return True

    def _matchup_swap(self, st):
        """사용자: 썬더 vs 롱스톤처럼 누가 봐도 불리한 대면이면 교체해야지 -> 트레이너 배틀에서 상대마다 한 번,
        훨씬 적게 다치며 이길 포켓몬이 있으면 싸우기 전에 바꾼다"""
        if "trainer" not in (getattr(st, "battle_kind", "") or "") or "double" in (st.battle_kind or ""):
            return None
        me, foe = st.battle_player, st.battle_enemy
        if not me or not foe or me.hp == 0 or str(me.status or "").startswith(("SLP", "FRZ")):
            return None
        if self._just_switched_in(st):
            return None
        from .advisor import better_switch
        key = (foe.species_id, foe.level, foe.max_hp)
        done = self.__dict__.setdefault("_matchup_swaps", set())
        if key in done:
            return None
        better = better_switch(st)
        if not better:
            return None
        done.add(key)
        m, c_me, c_m = better
        return (f"Bad matchup: {me.species} would lose about {min(c_me, 1) * 100:.0f}% of its HP"
                + (" (it would faint first)" if c_me >= 1 else "") + f" against {foe.species}; {m.species} only "
                f"about {c_m * 100:.0f}%, so it comes in: " + self.do_switch(f"{m.species} Lv{m.level}"))

    def _ensure_trainee_lead(self, strongest: bool = False, toward: str = "") -> str:
        """길을 걷기 전에 키울 포켓몬을 맨 앞으로 (START -> POKeMON -> 그 포켓몬 -> SWITCH -> 첫 칸).
        strongest: 관장/사천왕에게 갈 때는 가장 센 포켓몬을 맨 앞으로 (피드백(game4): 독수전에 GEODUDE Lv23 이 선두)"""
        st = self.mem.state()
        if st.in_battle or st.map_name.startswith("SafariZone") or not st.party:
            return ""
        if strongest:
            # 피드백(game3): 강연전에 VENUSAUR(풀) 가 선두 -> 센 포켓몬들(최고 레벨 - TRAIN_GAP 이내) 중 관장 타입 상성이 좋은 쪽
            try:
                from .advisor import next_gym
                gym = next_gym(st)
                gtypes = tuple(gym[2]) if gym else ()
            except Exception:
                gtypes = ()
            if self._vr_strong_lead(st):
                gtypes = ()      # 챔피언로드 야생/트레이너는 관장 타입과 무관 -> 가장 높은 레벨
            from .bossbook import LEAGUE_TYPES
            # 피드백(game3): 시바 방에서 국화 방으로 가며 시바(격투/바위) 상성으로 LAPRAS 를 선두로 -> 국화전에 LAPRAS 선두.
            # 다음 사천왕 방으로 가는 길이면 그 방의 타입으로 고른다
            room = toward if toward in LEAGUE_TYPES else st.map_name if st.map_name in LEAGUE_TYPES else (
                "PokemonLeague_LoreleisRoom" if st.map_name == "IndigoPlateau_PokemonCenter_1F" else "")
            if room:
                gtypes = LEAGUE_TYPES[room]   # 피드백: 시바/국화 방에서도 칸나(얼음/물) 상성으로 선두를 골랐음
            book = getattr(self, "bossbook", None)
            learned = (lambda m: book.room_bonus(room, m.species)) if room and book else (lambda m: 0.0)
            alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0]
            top = max((m.level for _, m in alive), default=0)
            # 피드백(game3, 목호 방): ZAPDOS Lv70 이 선두, LAPRAS Lv60 (냉동빔: 드래곤/비행에 4배) 은 레벨 차 6 이상이라
            # 후보에서 빠졌다. 사천왕 방에서는 방 타입에 효과가 굉장한 공격기가 있으면 레벨 차 LEAGUE_GAP 까지 후보
            from .advisor import mult
            def super_eff(m):
                return bool(gtypes) and any(mv.power and mv.pp > 0 and mv.type and mult(mv.type, gtypes) >= 2
                                            for mv in m.moves)
            strong = [(i, m) for i, m in alive if m.level > top - self.TRAIN_GAP
                      or (room and m.level > top - self.LEAGUE_GAP and super_eff(m))]
            # 사용자: 상성만 보고 피가 적은 포켓몬을 앞에 세우지 않게 -> 남은 HP 비율이 낮으면 감점 (반 피면 -1)
            hpf = lambda m: 2 * (m.hp / max(m.max_hp, 1)) - 2
            slot = max(strong, key=lambda im: (self._matchup(im[1], gtypes) + learned(im[1]) + hpf(im[1]),
                                               im[1].level, -im[0]))[0] if strong else None
        else:
            slot = self._trainee_slot(st)
        if not slot:      # None 이거나 이미 맨 앞(0)
            return ""
        if self.actions < getattr(self, "_lead_retry_at", 0):
            return ""
        mon = st.party[slot]
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
        for _ in range(2):
            press("B", 20)
        cur = self.mem.u8(self.START_MENU_CURSOR)
        press("START", 40)
        for _ in range(abs(1 - cur)):                       # POKeDEX, POKeMON, BAG ...
            press("UP" if cur > 1 else "DOWN", 10)
        press("A", 150)                                     # 파티 화면 (화면 전환)
        press("LEFT", 12)                                   # 첫 칸
        for _ in range(slot):
            press("DOWN", 12)
        self._party_cursor_fix(slot)
        press("A", 40)                                      # SUMMARY, 필드 기술..., SWITCH, ITEM, CANCEL
        n_field = sum(1 for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS)
        for _ in range(1 + n_field):
            press("DOWN", 8)
        press("A", 40)                                      # SWITCH -> 바꿀 칸 고르기
        press("LEFT", 12)                                   # 첫 칸
        press("A", 120)                                     # 맞바꾸기
        for _ in range(4):
            press("B", 40)
        after = self.mem.state().party
        ok = bool(after) and after[0].species_id == mon.species_id and after[0].level == mon.level
        if not ok:
            self._lead_retry_at = self.actions + 50
            return ""
        why = "for the leader battle" if strongest else "to share battle EXP"
        return f"({mon.species} Lv{mon.level} was put first in the party {why}) "

    def _wild_plan(self, st, scores, moves):
        """야생 배틀에서 잡기/키우기. (응답 문자열 또는 None, 쓸 기술 칸 또는 None)"""
        foe, me = st.battle_enemy, st.battle_player
        if not foe or not me:
            return None, None
        if foe.species_id in LEGEND_FLAGS:
            return self._legend_plan(st, scores, moves)
        key = (foe.species_id, foe.level, foe.max_hp)
        fails = getattr(self, "_catch_fails", {})
        self._catch_fails = fails
        # 피드백(game2): MEOWTH 에 'POKE BALL was NOT thrown' 만 20분 넘게 반복 (재시도해도 같음). 같은 상대에게 두 번
        # 안 던져지면 이 배틀은 잡기를 그만두고 싸운다
        if self._want_catch(st) and fails.get(key, 0) < 2:
            # 체력이 절반 이하이거나, 쓰러뜨리지 않고 깎을 기술이 없으면 바로 던진다
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and self._max_damage(me, foe, moves[x[1]]) < foe.hp]
            if foe.hp <= foe.max_hp * 0.5 or not safe:
                out = self.do_catch()
                if "NOT thrown" in out:
                    fails[key] = fails.get(key, 0) + 1
                    if fails[key] >= 2:
                        out += " The ball did not go twice, so this battle you fight instead."
                return f"Your team needs more Pokemon, so you try to CATCH this {foe.species}: " + out, None
            best_safe = max(safe)
            return None, (best_safe[1], f" (weakening {foe.species} without knocking it out, to catch it next)")
        top = max(m.level for m in st.party)
        if me.level <= top - self.TRAIN_GAP and me.hp < me.max_hp * 0.35:
            strong = next((m for m in st.party if m.level == top and m.hp > 0), None)
            if strong and getattr(self, "_train_back", None) != key:
                self._train_back = key
                return (f"{me.species} is training but its HP is low, so the strong {strong.species} comes back: "
                        + self.do_switch(f"{strong.species} Lv{strong.level}")), None
        if me.level >= top - 2 and getattr(self, "_train_key", None) != key and not self._vr_strong_lead(st):
            t = self._trainees(st, foe)
            if t:
                self._train_key = key
                return (f"Training: {t[0].species} Lv{t[0].level} is far behind, so it fights this wild "
                        f"{foe.species} to get EXP: " + self.do_switch(f"{t[0].species} Lv{t[0].level}")), None
        return None, None

    LEGEND_SLEEP_TRIES = 4
    BOSS_SLEEP_TRIES = 2

    def _boss_sleep(self, st, moves):
        """피드백(game2/4): 독수에게 VENUSAUR 51 혼자 계속 짐. 풀/독 기술은 독 타입에 반감이라 오래 끌다 TOXIC,
        SMOKESCREEN, SELFDESTRUCT (pret trainer_parties.h 독수) 에 당함. 체육관/사천왕 방에서는 상대가 멀쩡하면
        SLEEP POWDER 같은 재우기 기술을 먼저 (잠든 상대는 아무것도 못 함). 상대마다 2번까지"""
        foe = st.battle_enemy
        boss_room = st.map_name.endswith("_Gym") or st.map_name.startswith("PokemonLeague_")
        if not foe or not boss_room or foe.status or foe.hp <= foe.max_hp * 0.5:
            return None
        slot = next((i for i, m in enumerate(moves) if m.id in LEGEND_SLEEP and m.pp > 0), None)
        if slot is None:
            return None
        tries = self.__dict__.setdefault("_boss_sleep_tries", {})
        key = (foe.species_id, foe.level, foe.max_hp)
        if tries.get(key, 0) >= self.BOSS_SLEEP_TRIES:
            return None
        tries[key] = tries.get(key, 0) + 1
        return slot, (f" (a strong trainer: {moves[slot].name} first so {foe.species} falls asleep and cannot "
                      "attack, then hit it)")

    def _legend_plan(self, st, scores, moves):
        """전설의 새 (Lv50, 포획률 3, 쓰러뜨리면 다시 안 나옴: pret FLAG_FOUGHT_*).
        마스터볼 -> 재우기/마비 -> 급소가 터져도 안 쓰러질 기술로 20% 까지 깎기 -> 하이퍼볼"""
        from .advisor import BALLS, bag_count
        foe, me = st.battle_enemy, st.battle_player
        name = foe.species
        try:
            from .guide import SKIP_ARTICUNO
        except Exception:
            SKIP_ARTICUNO = False
        if SKIP_ARTICUNO and name.upper() == "ARTICUNO":
            # 사용자 요청: 프리저는 잡지 않는다 (도망치면 FOUGHT 플래그가 안 켜져 새는 그대로 남음)
            return "Not catching ARTICUNO (the plan skips it and goes to Victory Road), so RUN: " + self.do_run(), None
        balls = dict(st.bag.get("Poke Balls", []))
        if balls.get("MASTER BALL", 0) > 0:
            return f"Legendary {name}! Throwing the MASTER BALL (it never misses): " + self._legend_throw(), None
        if not bag_count(st, BALLS):
            from .guide import BALL_MONEY
            # 프리저는 연분홍 상점의 하이퍼볼 (1200) 로 다녀온다 (guide._art_ball_trip 과 같은 기준)
            need = 1200 if name.upper() == "ARTICUNO" else BALL_MONEY
            if getattr(st, "money", 0) < need:
                # 피드백(game2): 공도 돈도 없으면 도망만 반복 -> 쓰러뜨리고 지나간다 (FLAG_FOUGHT_* 가 켜짐)
                return None, None
            return (f"No Poke Balls left for the legendary {name}, so RUN (it stays here and you can come back "
                    "with Poke Balls from the Mart): " + self.do_run()), None
        tries = self.__dict__.setdefault("_legend_status_tries", {})
        key = (foe.species_id, foe.max_hp)
        if not foe.status and tries.get(key, 0) < self.LEGEND_SLEEP_TRIES:
            for want in (LEGEND_SLEEP, LEGEND_PARA):
                slot = next((i for i, m in enumerate(moves) if m.id in want and m.pp > 0), None)
                if slot is not None:
                    tries[key] = tries.get(key, 0) + 1
                    what = "put it to sleep" if want is LEGEND_SLEEP else "paralyze it"
                    return None, (slot, f" (legendary {name}: {what} first, it is much easier to catch)")
            # 피드백(game4): 프리저 HP 32/160 에서 LAPRAS 로 울트라볼만 수십 번 (포획 확률 약 2%). 나와 있는 포켓몬에게
            # 재우기/마비 기술이 없으면 그 기술이 있는 동료로 한 번 바꾼다 (잠 2배, 마비 1.5배: pret CalcCatchRate)
            swaps = self.__dict__.setdefault("_legend_status_swaps", {})
            if swaps.get(key, 0) < 2:
                for want in (LEGEND_SLEEP, LEGEND_PARA):
                    mate = next((m for m in st.party if m.hp > m.max_hp // 3 and m is not me
                                 and not (me and m.species_id == me.species_id and m.hp == me.hp)
                                 and any(mv.id in want and mv.pp > 0 for mv in m.moves)), None)
                    if mate:
                        swaps[key] = swaps.get(key, 0) + 1
                        what = "put it to sleep" if want is LEGEND_SLEEP else "paralyze it"
                        return (f"Legendary {name}: {mate.species} can {what} (much easier to catch), so it comes "
                                "in: " + self.do_switch(f"{mate.species} Lv{mate.level}")), None
        if foe.hp > foe.max_hp * 0.2:
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and 2 * self._max_damage(me, foe, moves[x[1]]) < foe.hp]   # 급소(2배)여도 안 쓰러짐
            if safe:
                best = max(safe)
                return None, (best[1], f" (legendary {name}: weakening it gently, even a critical hit cannot "
                                       "knock it out)")
        return (f"Legendary {name} (HP {foe.hp}/{foe.max_hp}" + (f", {foe.status}" if foe.status else "")
                + "): throwing a ball: " + self._legend_throw()), None

    def _legend_throw(self) -> str:
        self._legend_throwing = True
        try:
            return self.do_catch()
        finally:
            self._legend_throwing = False

    @staticmethod
    def _max_damage(me, foe, mv) -> int:
        from .advisor import damage
        try:
            return damage(me, foe, mv)[1]
        except Exception:
            return 10 ** 6

    @property
    def _learn_answered(self) -> set:
        return self.__dict__.setdefault("_learn_answered_set", set())   # 게임(에이전트)마다 따로

    def _find_route(self, target: str):
        self.mem.state()  # surroundings() 가 경로를 다시 계산
        routes = getattr(self.mem, "routes", {}) or {}
        t = target.strip().lower().replace("map edge ", "")
        if t in routes:
            return t, routes[t]
        simple = lambda v: "".join(ch for ch in v if ch.isalnum())
        # 피드백(game3): 'sign or machine at x=11, y=1' (포스터) 가 글자 포함 비교로 'x=11, y=10' (슬롯머신) 에 걸림.
        # 좌표가 있으면 좌표가 똑같은 것만
        xy = re.search(r"x=(\d+), *y=(\d+)", t)
        if xy:
            same = lambda k: (m := re.search(r"x=(\d+), *y=(\d+)", k)) and m.groups() == xy.groups()
            name = simple(t[:xy.start()].replace(" at ", " "))
            for k, v in routes.items():
                if same(k) and (not name or name in simple(k) or simple(k[:k.find("x=")]) in name):
                    return k, v
            for k, v in routes.items():
                if same(k):
                    return k, v
            # 피드백(스크린샷 AI3/AI4): 계단 위에 서 있어 'rockethideout_b2f' 만 기록됨 -> 좌표 없는 같은 출구로
            plain = t[:xy.start()].strip()
            plain = plain[:-3].strip() if plain.endswith(" at") else plain
            if plain in routes and routes[plain][0] == "exit":
                return plain, routes[plain]
            # 피드백(game1): 12번도로 관문 소녀는 돌아다님 (pret WANDER_AROUND) -> 'person at x=7, y=5' 가 (8,4) 로 옮겨
            # no route 반복. 사람이면 좌표가 달라도 같은 이름의 사람 (주변 목록 순서 = 가까운 순) 으로
            if plain == "person" or plain.startswith("person "):
                for k, v in routes.items():
                    if k.startswith("person at ") and v[0] != "exit":
                        return k, v
            return None, None
        for k, v in routes.items():  # 'viridian city' -> 'viridiancity', 'oak' -> 'professor oak'
            # 피드백(game3): 사브리나 체육관에서 'go_to SaffronCity' 가 'saffroncity_gym' 순간이동 바닥에 걸려
            # (20,12) <-> (20,4) 를 40번 오감. 다른 맵 (이름 뒤에 _ 가 더 붙은 맵) 의 출구는 고르지 않는다
            if k.split(" at ")[0].startswith(t.replace(" ", "") + "_"):
                continue
            if simple(t) and (simple(t) in simple(k) or simple(k) in simple(t)):
                return k, v
        return None, None

    def _guide_exit(self, target: str) -> str:
        """공략이 'go_to MtMoon_B1F at x=5, y=10' 처럼 특정 사다리를 짚었는데 모델이 'MtMoon_B1F' 만 보내면,
        가장 가까운 사다리(방금 올라온 사다리)로 가서 두 층 사이를 맴돈다 (피드백 스크린샷: B1F (17,5) <-> B2F (31,11)).
        이름만 온 경우 공략이 짚은 칸으로 바꾼다."""
        if " at x=" in target:
            return target
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return target
        m = re.search(r"go_to (" + re.escape(target.strip()) + r" at x=\d+, y=\d+)", text, re.I)
        return m.group(1) if m else target

    BOSSES = ("brock", "misty", "surge", "erika", "koga", "sabrina", "blaine", "giovanni", "lorelei", "bruno",
              "agatha", "lance", "rival", "champion")

    OFF_PLAN_ALLOW = 6  # 공략과 다른 출구를 이만큼 연달아 고집하면 보내 준다 (공략이 틀렸을 수도 있으니)

    @staticmethod
    def _now_body(now: str) -> str:
        """'RIGHT NOW (맵이름): ...' 에서 맵 이름표를 뺀 본문"""
        m = re.match(r"RIGHT NOW(?: \([^)]*\))?:\s*", now)
        return now[m.end():] if m else now

    def _off_plan_exit(self, target: str, key: str, kind: str) -> str:
        """공략의 RIGHT NOW 줄이 있는데 거기 나오지 않는 출구(맵 이름)로 가려 하면 막는다.
        피드백: 달맞이산 B2F 에서 공략은 '화석을 가져가라' 인데 모델이 'go_to MtMoon_B1F' -> 가장 가까운 사다리로
        올라갔다 내려오기를 반복. Route4 에서 공략은 '달맞이산 입구로' 인데 'go_to Route3' 로 되돌아간 것도 같은 문제."""
        if kind != "exit" or " at x=" in target:
            self._off_plan = None
            return ""
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return ""
        now = next((ln for ln in text.splitlines() if ln.startswith("RIGHT NOW")), "")
        if not now:
            return ""
        simple = lambda v: "".join(ch for ch in v.lower() if ch.isalnum())
        names = {simple(key), simple(target)}
        st = self.mem.state()
        if "pokemoncenter" in simple(key) and any(m.hp < m.max_hp * 0.5 for m in st.party):
            # 피드백(game3): 5마리 기절인데 센터로 가려던 go_to 를 '공략과 다르다' 며 서쪽으로 돌림 -> 회복은 막지 않는다
            self._off_plan = None
            return ""
        # 피드백(game2): 체육관 안 'RIGHT NOW (ViridianCity_Gym): go_to Giovanni' 의 맵 이름표에 'viridiancity' 가 들어
        # 있어 'go_to ViridianCity' (밖으로) 를 공략대로라고 봄 -> 체육관 문 들락날락 3시간. 이름표는 빼고 본다
        body = self._now_body(now)
        if any(n and n in simple(body) for n in names) or "goto" not in simple(body):
            self._off_plan = None
            return ""
        last, count = getattr(self, "_off_plan", None) or (None, 0)
        count = count + 1 if last == simple(key) else 1
        self._off_plan = (simple(key), count)
        if count >= self.OFF_PLAN_ALLOW:
            self._off_plan = None
            return ""
        return f"go_to {target}: that is NOT the next step, it leads away from the goal. Do this instead -> {now}"

    def _guide_alias(self, word: str) -> str:
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return ""
        now = next((ln for ln in text.splitlines() if ln.startswith("RIGHT NOW")), "")
        w = word.strip().lower()
        i = now.lower().find(w) if len(w) >= 3 else -1
        if i < 0:
            return ""
        best = ""
        for m in re.finditer(r"go_to ((?:[A-Za-z][\w.']*(?: [A-Za-z][\w.']*)*) at x=\d+, y=\d+|[A-Za-z][\w.']*)", now):
            if m.start() > i:
                break
            if self._find_route(m.group(1))[1] is not None:
                best = m.group(1)
        return best

    def _guide_target(self, text: str) -> str:
        """공략 문장의 첫 번째 'go_to X' 중 지금 경로가 있는 것"""
        for m in re.finditer(r"go_to ((?:[A-Za-z][\w.']*(?: [A-Za-z][\w.']*)*) at x=\d+, y=\d+|[A-Za-z][\w.']*)", text):
            t = m.group(1)
            if self._find_route(t)[1] is not None:
                return t
            try:
                # 피드백(game1): 16번도로에서 공략 'go_to ViridianCity: FLY' 인데 이 맵에 없는 곳이라 목표 없음 ->
                # 'learn' 오류만 반복. 날아갈 수 있는 마을이면 그대로 목표로 (go_to 가 FLY 를 가르치고 난다)
                if self._fly_ready(t, self.mem.state()):
                    return t
            except Exception:
                pass
        return ""

    GO_TO_MAX_LOOPS = 40

    def _teach_pending(self) -> tuple[str, str]:
        """(가르칠 HM/TM 기술, 가르친 결과 또는 ''). 가방의 HM/TM (기술 배치 계획 포함) 을 먼저 가르친다.
        메뉴가 어긋나 못 가르치면 기술마다 두 번까지만 (go_to 마다 메뉴만 여는 순환 방지)"""
        self._teach_retry_window()
        try:
            st_hm = self.mem.state()
            hm = "" if st_hm.in_battle else (self._hm_to_teach(st_hm) or self._tm_to_teach(st_hm))
        except Exception:
            hm = ""
        tries = self.__dict__.setdefault("_teach_tries", {})
        if hm and tries.get(hm, 0) < 2:
            tries[hm] = tries.get(hm, 0) + 1
            try:
                kind = "HM" if hm in self.HMS else "TM"
                return hm, f"({kind} {hm} first) " + self.do_teach_hm(hm)
            except (ValueError, KeyError, IndexError) as e:
                self._teach_log = f"{hm}: error {e}"[:160]
        return hm, ""

    TEACH_RETRY_S = 1200

    def _teach_retry_window(self) -> None:
        """피드백(game3): SHOCK WAVE 를 두 번 못 가르친 뒤 썬더가 계속 전기기술 없이 'nothing to learn'.
        두 번 실패 제한은 메뉴만 여는 순환을 막으려는 것 -> 20분 지나면 다시 해 본다"""
        now = time.monotonic()
        last = self.__dict__.get("_teach_reset_at")
        if last is None:
            self._teach_reset_at = now
        elif now - last > self.TEACH_RETRY_S:
            self._teach_reset_at = now
            for k in ("_teach_tries", "_tm_tries", "_tm_banned"):
                self.__dict__.pop(k, None)

    def _league_shop_first(self, target: str) -> str:
        """피드백(사천왕 도전): 돈이 있는데 기력의조각/회복약 0개로 칸나 방에 감 -> 사천왕 쪽으로 가려 하면 먼저 산다.
        사용자: 풀회복약(2500) 말고 고급상처약(1200) -> 날 수 있으면 노랑시티 상점에서 산다 (석영고원엔 고급상처약이 없음)"""
        t = target.lower()
        league = any(k in t for k in ("lorelei", "pokemonleague", "elite"))
        # 노랑시티 상점에서 나가려 할 때 (go_to SaffronCity / IndigoPlateau ...) 도 먼저 산다
        if not league and not any(k in t for k in ("saffroncity", "indigo")):
            return ""
        try:
            st = self.mem.state()
            if st.in_battle:
                return ""
            from . import guide
            here = st.map_name
            if here == "SaffronCity_Mart":
                # 노랑시티 상점 안에서는 어디로 가든 먼저 살 것부터 (사천왕 단계일 때만)
                if guide.current(st)[1] is None or guide.current(st)[1].key != "league":
                    return ""
                plan = guide.league_shop(st, here)
                if not plan:
                    return ""
                return (f"(for the Elite Four, bought at Saffron first: {plan[1]} {plan[0]}) "
                        + self.do_buy(plan[1], plan[0]))
            if not league or here != "IndigoPlateau_PokemonCenter_1F":
                return ""
            trip = getattr(self, "_league_trips", 0)
            if trip != getattr(self, "_shop_trip", None):
                # 상점 포기는 이번 방문에서만: 졌다가 다시 오면 다시 산다 (한 번 포기가 끝까지 남아 0개로 도전하지 않게)
                self._shop_trip = trip
                for mart in guide.LEAGUE_MARTS:
                    guide.MART_GAVE_UP.discard(mart)
                    self.__dict__.setdefault("_buy_fails", {}).pop(mart, None)
            if guide.saffron_trip(st):
                return ("(HYPER POTION is $1200 at Saffron, MAX POTION here is $2500, so you shop at Saffron first) "
                        + self.do_go_to("IndigoPlateau_Exterior"))
            plan = guide.league_shop(st) if guide.league_ready(st) else None
        except Exception:
            return ""
        if not plan:
            return ""
        try:
            out = self.do_buy(plan[1], plan[0])       # 결과는 do_buy 가 _shop_log 에 남긴다
        except Exception as e:
            out = f"failed: {e}"
        return f"(before the Elite Four, bought items with the money first: {plan[1]} {plan[0]}) " + out

    def do_go_to(self, target: str) -> str:
        """Nearby 목록의 목표까지 계산된 경로를 끝까지 걷는다 (작은 모델이 여러 단계 경로를 못 따라가서).
        사람/NPC 가 길을 막으면 경로를 다시 계산한다."""
        if "tree" in target.lower():
            st = self.mem.state()
            if not st.in_battle and self._cut_to_teach(st):
                # 피드백(game4): 풀베기를 아무도 모르는데 'go_to small tree' + A 만 반복 (공략의 'learn 도구' 안내 무시).
                # 나무 앞에선 CUT 이 있어야 하니 먼저 가방에서 가르친다
                return "Nobody knows CUT yet, so CUT was taught first: " + self.do_teach_cut("BEST")
        shop = self._league_shop_first(target)
        if shop:
            return shop
        hm, taught = self._teach_pending()
        if taught:
            return taught
        if hm == "FLY":
            # 피드백(game1 STUCK, Route16): FLY 를 두 번 못 가르침 -> 걸어서 간다
            from . import guide
            guide.FLY_GAVE_UP = True
        try:
            flown = self._fly_for(target, self.mem.state())
        except (ValueError, AttributeError, IndexError, KeyError, StopIteration):
            flown = ""
        if flown:
            return flown
        try:
            st_f = self.mem.state()
            if self._fly_ready(target, st_f) and self._find_route(target)[1] is None:
                # 피드백(game1 STUCK): 날아갈 마을인데 날지도 걷지도 못한 채 반복 -> 세 번이면 걸어가는 길로
                n = self.__dict__.setdefault("_fly_skips", {})
                n[target] = n.get(target, 0) + 1
                if n[target] >= 3:
                    from . import guide
                    guide.FLY_GAVE_UP = True
        except Exception:
            pass
        try:
            patch = self._field_patch_up(self.mem.state())
        except (ValueError, AttributeError, IndexError):
            patch = ""
        if patch:
            return patch
        try:
            detour = self._item_detour(target)
        except Exception:
            detour = ""
        if detour:
            return detour
        self._battle_heals = 0   # 배틀 밖에서 걸으면 다음 배틀의 회복약 횟수를 새로 센다
        self._bag_failed, self._bag_fails = set(), {}
        target = self._guide_exit(target)
        lead_note = ""
        try:
            # 피드백(game1/2/4): 독수 앞에서 'switch VENUSAUR' (배틀 밖이라 에러) 반복, game2 는 독수에게 짐. 훈련용으로
            # 약한 포켓몬을 맨 앞에 세운 채 관장에게 가면 첫 턴을 교체에 쓰고 센 포켓몬이 공짜로 맞는다
            boss = any(b in target.lower() for b in self.BOSSES)
            lead_note = self._ensure_trainee_lead(strongest=boss or self._vr_strong_lead(self.mem.state()),
                                                  toward=target)
        except Exception:
            lead_note = ""
        if lead_note:
            return lead_note + self.do_go_to(target)
        here = self.mem.state().map_name
        if here == "FuchsiaCity_SafariZone_Entrance" and "safari" in target.lower():
            return self._enter_safari()
        if here == "RocketHideout_Elevator" and not getattr(self, "_riding", False):
            # 피드백(4게임 모두): 패널에서 A 뒤 층 메뉴를 못 다뤄 'go_to EXIT' -> 다시 패널 반복. 타기/내리기를 대신 한다
            from .guide import _key, current
            st0 = self.mem.state()
            try:
                stage = current(st0)[1]
            except Exception:
                stage = None
            # 비주기 전(hideout 단계)에만: 그 뒤엔 B4F 가 아니라 위층으로 나가야 한다
            if _key(st0, "LIFT KEY") and (stage is None or stage.key in ("hideout", "tower")):
                return self._ride_hideout_elevator()
        simple = lambda v: "".join(ch for ch in v.lower() if ch.isalnum())
        if simple(target) and simple(target) == simple(here):
            # 피드백(game2/3/4): 체육관 안에서 'go_to VermilionCity_Gym' -> 이름이 비슷한 출구 VermilionCity 로 나감
            # -> 다시 들어옴 반복. 이미 그 맵이면 공략의 RIGHT NOW 목표로 간다
            guided = self._guided_now()
            if guided and simple(guided) != simple(here):
                return f"(you are already in {here}, so went to {guided} as the plan says) " + self.do_go_to(guided)
            raise ValueError(f"you are already in {here}. Pick a target from the Nearby list.")
        key, route = self._find_route(target)
        fallback = ""
        if route is None:
            # 피드백(game2 STUCK): 공략은 'go_to person at x=13, y=11 (the scientist...)' 인데 모델이 'go_to scientist'
            # -> 목록 이름은 'person' 이라 no route 40번. 공략 문장에 그 낱말이 나오면 바로 앞의 go_to 목표로 간다
            alias = self._guide_alias(target)
            if not alias:
                # 피드백(game1 STUCK): 'go_to EXIT' / 'go_to PokeMart' 가 없는 목표라 40번 반복. 목표가 지도에 없으면
                # 공략의 RIGHT NOW 가 짚은 (경로가 있는) 목표로 간다
                try:
                    from .guide import goal_text
                    now = next((ln for ln in goal_text(self.mem.state()).splitlines()
                                if ln.startswith("RIGHT NOW")), "")
                except Exception:
                    now = ""
                alias = self._guide_target(now) if now else ""
            if alias:
                fallback = f"('{target}' is not on this map, so went to {alias} as the plan says) "
                target = alias
                key, route = self._find_route(target)
        if route is None:
            routes = getattr(self.mem, "routes", {}) or {}
            names = ", ".join(sorted(routes)[:12])
            # 피드백: 체육관 안에서 'go_to PokemonCenter' 40번. 다른 맵에 있는 곳이면 먼저 이 건물을 나가야 한다
            exits = sorted({k for k, (kind, _) in routes.items() if kind == "exit" and " at x=" not in k})
            hint = (f" '{target}' is not on this map: first leave through an exit (go_to {exits[0]}), then try "
                    f"again from there." if exits else "")
            # 피드백(game3): 지도 계산으로는 갈 수 있는 B1F 엘리베이터에 'no route'. 그 출구가 목록에서 어떻게 보이는지
            # 앞부분에 남긴다 (피드백 표는 앞 100자만 보임)
            seen = ""
            try:
                dest = target.split(" at x=")[0].strip().lower()
                line = next((n for n in self.mem.state().nearby if f"-> {dest}" in n.lower()), None)
                seen = (f" [exit seen: {line.rsplit(';', 1)[-1].strip()[:60]} | {line[:40]}]" if line
                        else " [exit not in Nearby]")
            except Exception:
                pass
            return f"go_to: no route{seen} to '{target}' from here.{hint} Known targets: {names or 'none'}"
        kind, path = route
        off_plan = self._off_plan_exit(target, key, kind)
        if off_plan:
            # 피드백(스크린샷): 막아도 작은 모델이 같은 출구를 계속 고집 -> 공략의 RIGHT NOW 가 짚은 목표로 대신 간다
            # 거절 문장 앞부분에는 모델이 고른 출구('go_to MtMoon_B1F: that is NOT...') 가 있다 -> 공략 부분만 본다
            # (피드백 game1: 거절한 출구로 그대로 가 버림 - 'went to MtMoon_B1F instead')
            guided = self._guide_target(off_plan.split("Do this instead ->", 1)[-1])
            if not guided:
                return off_plan
            target = guided
            key2, route = self._find_route(target)
            if route is None:
                # 피드백(game3): 노랑시티에서 'go_to Route8_WestEntrance' -> 공략 목표 IndigoPlateau_Exterior 는 날아갈
                # 곳이라 걸어갈 경로가 없음 -> 'cannot unpack NoneType' 로 멈춤. 그 목표로 go_to 를 다시 (날아간다)
                return f"({key} would lead away from the goal, so went to {guided} as the plan says) " + self.do_go_to(guided)
            kind, path = route
            prefix = f"({key} would lead away from the goal, so went to {guided} instead, as the plan says) "
            key = key2
        else:
            prefix = fallback
        start = self._position()
        walked, replans, log = 0, 0, []
        spin = self._spin_map()
        loops = 0
        while path and walked < self.GO_TO_MAX_STEPS:
            # 피드백(game3/4): 실프 5층 (10,20) 에서 몇 시간 멈춤 - 아래 'continue' 중 걸음이 0 이면 walked 가 안 늘어
            # 같은 길을 끝없이 다시 계산했다. 반복 횟수 자체에 한도를 둔다
            loops += 1
            if loops > self.GO_TO_MAX_LOOPS:
                log.append("gave up (too many retries)")
                break
            d = path[0]
            n = 1
            while n < len(path) and path[n] == d and not spin:
                n += 1
            if kind == "talk" and n == len(path):  # 마지막 칸 = 바라보기만
                if n > 1:
                    # 피드백(game2): 센터 간호사까지 'UP 3' 인데 마지막 바라보기만 하고 앞 두 칸을 안 걸어서,
                    # go_to Nurse 한 번에 한 칸씩만 다가감 (같은 방향만 남으면 n-1 칸 걷고 바라본다)
                    out = self.do_walk(d, n - 1)
                    moved = int(re.search(r"moved (\d+)/", out).group(1))
                    walked += moved
                    log.append(f"{d} {moved}")
                    if moved < n - 1:
                        if "battle started" in out or "map changed" in out:
                            path = []
                            break
                        replans += 1                  # 트레이너 대사 등으로 0 칸: 몇 번만 다시 계산
                        if replans > 3:
                            break
                        _, route = self._find_route(key)
                        if route is None:
                            break
                        kind, path = route
                        continue
                self.bridge.press(d, hold=6, wait=10)
                self.bridge.press("A", hold=6, wait=24)
                log.append(f"faced {d} and pressed A")
                path = []
                break
            if d.startswith("SURF_"):
                # 땅 -> 물: 물을 바라보고 A -> 'Would you like to SURF?' YES (pret EventScript_UseSurf). 올라타면 한 칸 이동
                log.append(self._start_surf(d[5:]))
                if not getattr(self.mem, "surfing", False):
                    break
                _, route = self._find_route(key)
                if route is None:
                    break
                kind, path = route
                continue
            before = self._position()
            out = self.do_walk(d, min(n, 15))
            moved = int(re.search(r"moved (\d+)/", out).group(1))
            walked += moved
            log.append(f"{d} {moved}")
            if "map changed" in out or "battle started" in out:
                path = []
                log.append(out.split("stopped: ")[1].split(".")[0])
                break
            if spin and moved:
                # 화살표 바닥: 한 걸음마다 미끄러진 곳에서 길을 다시 구한다 (예상과 다르게 멈출 수 있음)
                _, route = self._find_route(key)
                if route is None:
                    break
                kind, path = route
                continue
            if "IGNORED" in out:
                # 피드백: 달맞이산 B2F 에서 같은 go_to 가 'text box is open' 으로 40번 멈춤. B 로 안 닫히면 A 로도 넘겨
                # 보고, 그래도 그 칸에 못 들어가면 '지도엔 비었지만 못 가는 칸'으로 기억하고 다른 길을 찾는다
                for _ in range(2):
                    self.bridge.press("A", hold=6, wait=24)
                out = self.do_walk(d, 1)
                if "moved 1/" in out:
                    walked += 1
                    log.append(f"pressed A, {d} 1")
                    _, route = self._find_route(key)
                    if route is None:
                        break
                    kind, path = route
                    continue
                # 피드백(game1): 노랑시티 (33,31) 에서 실프 문 (33,30) 으로 UP 이 3번 무시됨 (계단 도착 칸에서도 같은 일).
                # 한 칸 물러났다가 다시 들어가 본다
                back = {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT"}[d]
                if "moved 1/" in self.do_walk(back, 1):
                    out = self.do_walk(d, 2)
                    if "map changed" in out or "moved 2/" in out:
                        log.append(f"stepped {back} and back, {d}")
                        if "map changed" in out:
                            path = []
                            break
                        _, route = self._find_route(key)
                        if route is None:
                            break
                        kind, path = route
                        continue
                st = self.mem.state()
                dx, dy = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}[d]
                try:
                    ow = getattr(self.mem, "overworld_cb2", None)
                    log.append(f"dbg facing={self.mem.player_facing() or '?'} field="
                               f"{'?' if not isinstance(ow, int) else int(self.mem.u32(G_MAIN_CB2) == ow)}")
                except Exception:
                    pass
                bad = getattr(self.mem, "bad_tiles", None)
                if isinstance(bad, dict) and not st.in_battle:
                    # 잠깐만 피한다 (BAD_TILE_SECONDS). 피드백: 트레이너가 말을 걸어 입력이 막힌 칸까지 영구히 '못 가는 칸'
                    # 으로 기억해서, 달맞이산 B2F 의 좁은 통로가 막혀 (5,10) 사다리가 '길 없음'이 됨
                    bad.setdefault((st.map_group, st.map_num), {})[(st.x + dx, st.y + dy)] = time.time() + self.BAD_TILE_SECONDS
                replans += 1
                _, route = self._find_route(key) if replans <= 3 else (None, None)
                if route is None:
                    return (f"go_to {key}: the tile {d} of you looks open but you cannot step on it (no text box "
                            f"closed with A/B). Pick a DIFFERENT exit or target from Nearby. ({', '.join(log)})")
                kind, path = route
                continue
            if moved < min(n, 15):  # 막힘 (움직이는 사람 등) -> 다시 계산
                replans += 1
                if replans > 3:
                    break
                st = self.mem.state()
                bad = getattr(self.mem, "bad_tiles", None)
                if isinstance(bad, dict) and not st.in_battle and self._position()[:2] == before[:2]:
                    # 피드백(game1/2/4): 9번도로 (11,10) 아래 턱 (11,11) 에서 'DOWN 0' 만 반복 (지도엔 넘을 수 있는 턱인데
                    # 게임은 안 넘어감). 같은 길로 다시 계산하지 않게 막힌 칸을 잠깐 피하고 다른 길을 찾는다
                    dx, dy = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}[d]
                    bad.setdefault((st.map_group, st.map_num), {})[(st.x + dx, st.y + dy)] = \
                        time.time() + self.BAD_TILE_SECONDS
                _, route = self._find_route(key)
                if route is None:
                    break
                kind, path = route
                continue
            path = path[moved:] if self._position()[:2] == before[:2] else []
        end = self._position()
        done = "arrived" if not path else "stopped before the end"
        return prefix + (f"go_to {key}: {done} ({', '.join(log)}). "
                f"Position ({start[2]},{start[3]}) -> ({end[2]},{end[3]})" + (" [map changed]" if end[:2] != start[:2] else ""))

    # 피드백(스크린샷): 커서가 BAG 에 있는데 'FIGHT 에서 A' 라고 생각하고 A -> 가방이 열림. 작은 모델은 커서
    # 위치를 못 맞춘다. 메뉴는 2x2 라서 UP+LEFT 를 누르면 어디서든 왼쪽 위(FIGHT / 첫 기술)로 간다.
    def _safari_run(self, st) -> str:
        """사파리존 배틀은 메뉴가 BALL / BAIT / ROCK / RUN (pret battle_controller_safari.c, RUN 은 오른쪽 아래). 기술,
        교체, 회복이 없다 -> 걸음 수(600) 안에 비전머신을 가져오는 게 목표라 바로 도망친다"""
        if not st.in_battle or "safari" not in (st.battle_kind or ""):
            return ""
        self._battle_menu_reset()
        self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("RIGHT", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        return ("Safari Zone battle (menu: BALL, BAIT, ROCK, RUN): RUN was chosen to save steps for the HMs. "
                "Press A to read the text.")

    def _start_surf(self, face: str) -> str:
        self.bridge.press(face, hold=6, wait=12)
        self.bridge.press("A", hold=6, wait=90)
        for _ in range(4):
            self.mem.state()                       # surroundings() 가 surfing 을 새로 읽는다
            if getattr(self.mem, "surfing", False):
                return f"started SURF facing {face}"
            self.bridge.press("A", hold=6, wait=90)
        self.mem.state()
        return f"SURF {face}: " + ("started" if getattr(self.mem, "surfing", False) else "did not start")

    def _is_double(self) -> bool:
        try:
            from .firered import BATTLE_TYPE_DOUBLE, G_BATTLE_TYPE_FLAGS
            return bool(self.mem.u32(G_BATTLE_TYPE_FLAGS) & BATTLE_TYPE_DOUBLE)
        except Exception:
            return False

    def _battle_menu_reset(self) -> None:
        # 피드백(4게임 STUCK, 16번도로 커플 레아와 제드 2:2): 두 번째 포켓몬의 행동 메뉴에서 B 는 첫 포켓몬의 선택을
        # 취소한다 -> 턴이 영영 안 넘어감. 2:2 에서는 B 를 누르지 않는다
        if not self._is_double():
            self.bridge.press("B", hold=6, wait=20)   # 기술 목록/가방이 열려 있으면 행동 메뉴로
        self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("LEFT", hold=4, wait=8)

    def _foe_down(self, st):
        """피드백(game2): 상대 ZUBAT HP 0 (쓰러짐) 인데 'heal BEST' 만 6번+. 게임은 경험치 대사나 트레이너전의
        'Will you change POKeMON?' 질문 -> 기술/가방이 아니라 대사 넘기기. B 는 대사를 넘기고 질문엔 NO"""
        foe, me = st.battle_enemy, st.battle_player
        if st.in_battle and me and me.hp == 0 and st.party and not any(m.hp > 0 for m in st.party):
            # 피드백(game2): 파티 전멸인데 'switch ZUBAT' / 'heal' 만 반복 -> 대사만 넘기면 포켓몬센터에서 깨어남
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)
            return ("All your Pokemon fainted: pressed A through the text. You wake up at the last Pokemon Center; "
                    "heal there, then go back.")
        if not (st.in_battle and foe and foe.hp == 0 and me and me.hp > 0):
            return None
        foe2 = getattr(st, "battle_enemy2", None)
        if "double" in (getattr(st, "battle_kind", "") or "") and foe2 is not None and foe2.hp > 0:
            return None             # 2:2: 상대 오른쪽이 아직 싸운다 (B 는 우리 선택을 취소)
        if self._pending_move(st)[0] is not None:
            # 피드백(game2): 'use the learn tool' 안내를 무시하고 fight 만 반복 -> 바로 learn BEST 로 답한다
            return "The foe fainted and your Pokemon wants to learn a new move: " + self.do_learn("BEST")
        # 피드백(game2 STUCK, 챔피언로드 1F): '상대 쓰러짐 -> B/A 로 대사 넘기기' 를 6번 넘게 해도 그대로.
        # 배틀 컨트롤러가 행동/기술/파티 메뉴를 기다리면 대사가 아니다 (상대 HP 0 이 남은 칸) -> 평소처럼 싸우게 둔다
        scr = self._ctrl_screen(0)
        if scr in ("action", "move", "party", "bag"):
            return None
        sig = (st.map_name, st.x, st.y, me.species_id, me.hp, foe.species_id, tuple(m.hp for m in st.party))
        again = getattr(self, "_foe_down_sig", None) == sig
        self._foe_down_sig = sig
        if again:
            # 피드백(game1): B x3 를 6번 해도 그대로. 배우기 질문에서 B 는 'Delete a move?' -> NO -> 'Stop learning?' ->
            # NO -> 처음 질문 ... 로 돈다 (한 번 답했다고 기억해 둔 기술이 아직 화면에 있을 수 있음). 기억을 지우고
            # 배울 기술이 있으면 learn BEST, 없으면 A 로 질문에 YES 를 한 번 답한다
            for key in [k for k in self._learn_answered if k[0] == me.species_id and k[1] == me.level]:
                self._learn_answered.discard(key)
            if self._pending_move(st)[0] is not None:
                return "The foe fainted and your Pokemon wants to learn a new move: " + self.do_learn("BEST")
            self.bridge.press("A", hold=6, wait=40)
            for _ in range(2):
                self.bridge.press("B", hold=6, wait=40)
            return (f"The foe fainted and the text did not move with B, so pressed A once (YES), then B [screen {scr}]. "
                    "Press A to read the text.")
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=40)
        return ("The foe fainted, so there is nothing to attack: pressed B to read the text (and answered NO "
                "to 'change POKeMON?'). The next foe comes out, or the battle ends.")

    BATTLE_HEAL_AT, BATTLE_HEAL_MAX = 0.35, 6

    def _battle_heal(self, st) -> str:
        """피드백(4게임 모두): 독수전에서 VENUSAUR 가 HP 20/154 인데 'fight CUT' 만 하다 쓰러짐 (회복약은 heal 도구로만 씀).
        트레이너 배틀에서 가장 센 포켓몬의 HP 가 35% 아래이고 상대가 곧 쓰러질 상태가 아니면 회복약을 먼저 쓴다
        (한 번 길을 걷기 전까지 6번까지: 끝없이 회복만 하지 않게)"""
        from .advisor import HEAL_HP, bag_count
        me, foe = st.battle_player, st.battle_enemy
        legend = foe is not None and foe.species_id in LEGEND_FLAGS
        if not me or not foe or not ("trainer" in (st.battle_kind or "") or legend) or not me.max_hp or me.hp == 0:
            return ""
        if me.hp >= me.max_hp * self.BATTLE_HEAL_AT or foe.hp <= foe.max_hp * 0.25:
            return ""
        if me.level < max(m.level for m in st.party) or not bag_count(st, tuple(HEAL_HP)):
            return ""
        if self.__dict__.pop("_skip_battle_heal", False):
            return ""
        if foe and (foe.species_id, foe.max_hp) in self.__dict__.get("_bag_failed", set()):
            return ""             # 이 상대 앞에서 가방이 두 번 안 열림 -> 이 상대와는 그냥 싸운다
        used = getattr(self, "_battle_heals", 0)
        if used >= self.BATTLE_HEAL_MAX:
            return ""
        self._battle_heals = used + 1
        return f"Your {me.species} HP is low ({me.hp}/{me.max_hp}), so a potion was used first: " + self.do_heal("BEST")

    def do_fight(self, move: str) -> str:
        # 피드백(game1): 'switch PARAS' 가 매번 '방금 바꿨으니 싸운다'로 바뀌어 교체가 영영 안 됨 (지난 '요청'만 보고 막음).
        # 실제로 교체한 직후만 막도록, 싸우면 표시를 지운다
        self._did_switch = False
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            # 피드백(game1 STUCK, 챔피언로드 1F): 바위 옆에서 'fight STRENGTH' 14번 -> 배틀 밖 필드 기술은 go_to 가 쓴다
            field = move.strip().upper() in ("STRENGTH", "CUT", "SURF", "FLY", "ROCK SMASH", "FLASH", "WATERFALL")
            n = self.__dict__.get("_fight_outside", 0) + 1
            self._fight_outside = n
            if field or n >= 3:
                self._fight_outside = 0
                why = (f"{move.strip().upper()} outside battle is used by go_to by itself" if field else
                       "there is no battle (fight was pressed 3 times outside battle)")
                try:
                    road = self._victory_road_hook()
                except Exception:
                    road = ""
                if road:
                    return f"({why}) " + road
                guided = self._guided_now()
                if guided:
                    return f"({why}, so went to {guided} as the plan says) " + self.do_go_to(guided)
            # 피드백(game3 STUCK): 웅에게 말을 건 뒤 배틀 전 대사 중에 'fight' 만 반복 -> 대사를 넘겨 배틀로
            self.bridge.press("A", hold=6, wait=30)
            return ("The battle has not started yet (text is showing), so A was pressed to advance the text. "
                    "Keep pressing A until the battle starts, then use fight.")
        self._fight_outside = 0
        swap = self._swap_out_trainee(st) or self._matchup_swap(st)
        if swap:
            return swap
        revive = self._league_revive(st) or self._league_pp(st)
        if revive:
            return revive
        me = st.battle_player
        partner = getattr(st, "battle_partner", None)
        if "double" in (getattr(st, "battle_kind", "") or ""):
            rep = self._double_replace(st)
            if rep:
                return rep
        if "double" in (getattr(st, "battle_kind", "") or "") and partner is not None and partner.hp > 0 and me and me.hp == 0:
            return self._fight_double(st)          # 2:2: 남은 한 마리로 싸운다
        if me and me.hp == 0 and any(m.hp > 0 for m in st.party):
            # 피드백(game4 STUCK): 싸우던 포켓몬이 기절(HP 0) -> 게임은 '다음 포켓몬 고르기' 화면인데 'fight LEECH LIFE'
            # 만 수십 번. 기술은 고를 수 없으니 살아 있는 포켓몬으로 바꾼다
            return "Your Pokemon fainted, so a move cannot be used: " + self.do_switch("BEST")
        heal = self._battle_heal(st)
        if heal:
            return heal
        if "double" in (st.battle_kind or ""):
            return self._fight_double(st)
        moves = me.moves if me else []
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        slot = next((i for i, m in enumerate(moves) if simple(m.name) == simple(move)), None)
        # 피드백: 배틀 중 'Yes/No' 질문(기술 배우기, 포켓몬 바꾸기)에 'fight Yes' 로 답함 -> 버튼으로 바꿔 준다
        if slot is None and simple(move) in ("YES", "NO"):
            key = "A" if simple(move) == "YES" else "B"
            self.bridge.press(key, hold=6, wait=30)
            return f"answered {move.upper()} (pressed {key})."
        if slot is None and simple(move) not in ("BEST", ""):
            names = ", ".join(m.name for m in moves) or "?"
            raise ValueError(f"'{move}' is not one of your moves ({names}). Use one of them or BEST. For other "
                             "questions or text use press_buttons (A = yes/next, B = no).")
        from .advisor import _move_scores, types_of
        scores = _move_scores(me, types_of(st.battle_enemy), st.battle_enemy) if me and st.battle_enemy else []
        best = max(scores) if scores else None
        note = ""
        if slot is None:  # BEST: 조언의 최선 기술
            slot = best[1] if best and best[0] > 0 else 0
        elif best and best[0] > 0:
            # 사용자 요청: 지금 포켓몬이 상대에게 낼 수 있는 최대 데미지를 쓰게. 고른 기술이 최선보다 확실히 약하면
            # (기대 데미지 70% 미만, 또는 최선은 쓰러뜨리는데 이건 못 함) 최선으로 바꾼다
            mine = next((x for x in scores if x[1] == slot), None)
            if mine is None or mine[0] < best[0] * 0.7:
                note = f" ({moves[slot].name} was weaker here, so the strongest move {best[2]} was used instead)"
                slot = best[1]
        if "trainer" in st.battle_kind:
            pick = self._boss_sleep(st, moves)
            if pick:
                slot, note = pick
        if "wild" in st.battle_kind and not getattr(self, "_no_dmg_switching", False):
            done, pick = self._wild_plan(st, scores, moves)
            if done:
                return done
            if pick:
                slot, note = pick
        if best is not None and best[0] <= 0 and not getattr(self, "_no_dmg_switching", False):
            # 피드백(game1): VENUSAUR 의 공격기 PP 가 다 떨어져 BEST = SWEET SCENT/GROWL 만 반복 (데미지 0).
            # 데미지를 줄 수 있는 다른 포켓몬이 있으면 바꾼다
            ft = types_of(st.battle_enemy)
            others = [m for m in st.party if m.hp > 0 and not (me and m.species_id == me.species_id
                                                              and m.level == me.level)]
            fkey = (st.battle_enemy.species_id, st.battle_enemy.max_hp) if st.battle_enemy else None
            # 피드백(game2): 'You just switched ... no move that does damage ... sent out' 가 6번 -> 교체가 안 나가거나
            # 나온 포켓몬도 못 침. 같은 상대에게 이 자동 교체는 한 번만 하고, 그다음은 도망(야생)이나 아래 처리로
            if fkey != getattr(self, "_no_dmg_key", None) and \
                    any(max((x[0] for x in _move_scores(m, ft)), default=0) > 0 for m in others):
                self._no_dmg_key = fkey
                self._no_dmg_switching = True
                try:
                    return ("Your Pokemon has no move that does damage here (no PP left or status moves only), "
                            "so a Pokemon that can attack was sent out: " + self.do_switch("BEST"))
                finally:
                    self._no_dmg_switching = False
            if "wild" in st.battle_kind and not self._ghost_marowak(st):
                # 피드백(game1): 혼자 남은 VENUSAUR 가 공격기 PP 0 으로 SWEET SCENT 만 씀 -> 야생이면 도망쳐 회복하러
                self._battle_menu_reset()
                self.bridge.press("DOWN", hold=4, wait=8)
                self.bridge.press("RIGHT", hold=4, wait=8)
                self.bridge.press("A", hold=6, wait=60)
                return ("Your Pokemon has no move that does damage (no PP left) and no other Pokemon can attack, so "
                        "RUN was chosen. Heal at a Pokemon Center (it restores PP). Press A to read the text.")
        if best is not None and best[0] <= 0 and moves and simple(move) in ("BEST", ""):
            # 피드백(game1): 트레이너 배틀에서 VENUSAUR 공격기 PP 0 -> GROWL 만 씀. 도망칠 수 없으니 시간이 지나며 데미지를
            # 주는 기술(LEECH SEED: 풀 타입엔 안 통함, POISONPOWDER/TOXIC: 독/강철엔 안 통함)을 먼저 쓰고, 없으면 PP 가
            # 가장 적은 기술로 PP 를 빨리 다 써서 STRUGGLE(모든 PP 0 이면 나오는 공격)이 나오게 한다
            ft = types_of(st.battle_enemy) if st.battle_enemy else ()
            def ok(m):
                n = simple(m.name)
                if n == "LEECHSEED":
                    return "Grass" not in ft
                if n in ("POISONPOWDER", "TOXIC", "POISONGAS"):
                    return "Poison" not in ft and "Steel" not in ft
                return False
            live = [i for i, m in enumerate(moves) if m.pp > 0]
            dot = [i for i in live if ok(moves[i])]
            tried = getattr(self, "_dot_used", None)
            key = (st.battle_enemy.species_id, st.battle_enemy.max_hp) if st.battle_enemy else None
            if dot and tried != key:
                self._dot_used = key
                slot = dot[0]
                note = f" (no attacking move has PP left, so {moves[slot].name} was used: it hurts the foe every turn)"
            elif live:
                slot = min(live, key=lambda i: moves[i].pp)
                note = (f" (no attacking move has PP left, so {moves[slot].name} was used to run out of PP: when every "
                        "move is at 0 PP your Pokemon uses STRUGGLE, which does damage)")
        if moves and moves[slot].pp == 0:
            # 피드백(game1): VINE WHIP 의 PP 가 0 -> 첫 칸 SWEET SCENT(데미지 0)로 바뀜. PP 남은 것 중 가장 센 기술로
            left = [x for x in scores if moves[x[1]].pp > 0]
            usable = [i for i, m in enumerate(moves) if m.pp > 0]
            if usable:
                old, slot = moves[slot].name, (max(left)[1] if left and max(left)[0] > 0 else usable[0])
                note = f" ({old} has no PP left, so {moves[slot].name} was used instead)"
        ban = getattr(self, "_fight_ban", None)
        if ban and moves and slot < len(moves) and moves[slot].name == ban[0]:
            # 피드백(game3 STUCK): HAUNTER 가 PP 0 인 DREAM EATER 를 6번 (결과도 HP 도 그대로). 아무 일도 안 일어난
            # 기술은 이 상대에게 다시 고르지 않고, PP 가 남은 다른 기술 중 가장 센 것으로
            left = [x for x in scores if x[1] != slot and moves[x[1]].pp > 0 and x[0] > 0]
            alt = [i for i, m in enumerate(moves) if i != slot and m.pp > 0]
            if left or (alt and moves[slot].pp == 0):
                old_name = moves[slot].name
                slot = max(left)[1] if left else alt[0]
                note = f" ({old_name} did nothing the last times, so {moves[slot].name} was used instead)"
        sig = (me.species_id if me else 0, me.hp if me else 0, tuple(m.pp for m in moves),
               st.battle_enemy.hp if st.battle_enemy else 0)
        scr0 = self._ctrl_screen(0) if getattr(self, "_fight_sig", None) == sig else None
        self._fight_wait = self.__dict__.get("_fight_wait", 0) + 1 if scr0 in ("busy", "party", "bag") else 0
        skipped = self.__dict__.pop("_fight_skipped", False)
        if scr0 in ("party", "bag") and self._fight_wait <= 2:
            for _ in range(2):
                self.bridge.press("B", hold=6, wait=40)
            self._fight_skipped = True
            return f"A {scr0} screen was open, so B closed it. Use fight again when the FIGHT menu shows."
        if scr0 == "busy" and self._fight_wait <= 2:
            # 피드백(game1/game2): ONIX 92/92 에 SURF 를 고른 뒤 같은 상태 -> 'SURF did not work (DISABLED?)'
            # 로 BODY SLAM, ZAPDOS 는 DRILL PECK 대신 FLY. 실제로는 아직 대사/애니메이션 중 (pret gBattlerControllerFuncs
            # 가 메뉴가 아님) 이라 턴이 안 돌았을 뿐 -> 기술을 바꾸지 않고 A 로 대사만 넘긴다
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)
            self._fight_skipped = True
            return (f"The battle text is still running (no menu open: {scr0}), so A was pressed to advance it. "
                    f"Your {moves[slot].name if moves and slot < len(moves) else 'move'} choice stays; use fight again "
                    "when the FIGHT menu shows.")
        if getattr(self, "_fight_sig", None) == sig and me and str(me.status or "").startswith("SLP"):
            # 피드백(game3 STUCK, 칸나 방): 라프라스가 YAWN 으로 잠든 채 'fight ICE BEAM' 6번+ (상대 SLOWBRO 10/176).
            # 잠든 채 상태가 그대로면 깨어 있는 다른 포켓몬 (데미지 기술 있고 가장 높은 레벨) 으로 바꾼다
            alt = [m for m in st.party if m.hp > 0 and not str(m.status or "").startswith("SLP")
                   and not (m.species_id == me.species_id and m.level == me.level)
                   and any(mv.power and mv.pp > 0 for mv in m.moves)]
            key = (me.species_id, me.level, st.battle_enemy.species_id if st.battle_enemy else 0)
            if alt and getattr(self, "_sleep_swap", None) != key:
                self._sleep_swap = key
                best = max(alt, key=lambda m: (m.level, m.hp))
                return (f"{me.species} is asleep and nothing changed, so the awake {best.species} takes over: "
                        + self.do_switch(f"{best.species} Lv{best.level}"))
        if getattr(self, "_fight_sig", None) == sig:
            # 피드백(game1): ZUBAT 24/24, LEECH LIFE PP 10 그대로 'fight LEECH LIFE' 6번 -> 기술이 안 나가고 있음.
            # 파티 화면이나 질문 창이 열려 있으면 FIGHT 를 못 누름 -> B 로 닫고 기다린 뒤 다시
            for _ in range(4):
                self.bridge.press("B", hold=6, wait=40)
            # 피드백(game3): 상대 KADABRA 의 DISABLE 로 VINE WHIP 이 묶여 'is disabled!' -> 기술 화면으로 되돌아감.
            # 묶인 기술은 gBattleMons 에 안 나오니, 같은 상태가 되풀이되면 방금 고른 기술 말고 다른 기술을 쓴다
            last = getattr(self, "_fight_slot", None)
            others = [x for x in scores if x[1] != last and moves[x[1]].pp > 0]
            alt = [i for i, m in enumerate(moves) if i != last and m.pp > 0]
            # 피드백(game3): ZAPDOS 가 DRILL PECK 대신 THUNDER WAVE (데미지 0) 로 바뀜 -> 데미지를 주는 다른 기술만 고른다.
            # 없으면 같은 기술을 다시 (B 로 창은 닫았다)
            hit = [x for x in others if x[0] > 0]
            # 피드백(game1): 파티 화면을 B 로 닫은 직후 'DRILL PECK did not work' 로 SHOCK WAVE -> 지난번엔 기술을
            # 고르지도 않았으니 바꾸지 않는다
            # 피드백(game1): SOLARBEAM 은 첫 턴에 빛을 모으기만 해서 상대 HP 가 그대로 -> 'did not work' 로 VINE WHIP.
            # 2턴 기술은 같은 상태가 한 번 더 되풀이될 때만 바꾼다
            two = bool(moves) and slot < len(moves) and moves[slot].name.upper().replace(" ", "") in self.TWO_TURN_MOVES
            charge = two and self.__dict__.get("_charge_wait", 0) < 1
            self._charge_wait = self.__dict__.get("_charge_wait", 0) + 1 if charge else 0
            if last == slot and not skipped and not charge and (hit or (alt and not any(x[0] > 0 for x in scores))):
                old = moves[slot].name
                slot = max(hit)[1] if hit else alt[0]
                note = f" ({old} did not work last time (maybe DISABLED), so {moves[slot].name} was used instead)"
        self._fight_sig = sig
        self._fight_slot = slot
        self._battle_menu_reset()
        self.bridge.press("A", hold=6, wait=30)            # FIGHT
        self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("LEFT", hold=4, wait=8)
        if slot % 2:
            self.bridge.press("RIGHT", hold=4, wait=8)
        if slot >= 2:
            self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        name = moves[slot].name if slot < len(moves) else f"move {slot + 1}"
        # 피드백(game1): 'fight VINE WHIP' 결과 문장이 매번 똑같아 배틀이 진행 중인데도 '같은 결과 6번' 으로 멈춤 신고
        # + A x3. HP/PP 를 붙여 진행되면 결과가 달라지게 한다
        now = ""
        try:
            after = self.mem.state()
            a_me, a_foe = after.battle_player, after.battle_enemy
            if after.in_battle and a_me and a_foe:
                pp = a_me.moves[slot].pp if slot < len(a_me.moves) else "?"
                now = (f" Now: your {a_me.species} HP {a_me.hp}/{a_me.max_hp} ({name} PP {pp}), "
                       f"foe {a_foe.species} HP {a_foe.hp}/{a_foe.max_hp}.")
        except Exception:
            pass
        rep = (name, now)
        self._fight_rep = (rep, getattr(self, "_fight_rep", (None, 0))[1] + 1) \
            if getattr(self, "_fight_rep", (None, 0))[0] == rep else (rep, 1)
        if now and self._fight_rep[1] >= 2:
            self._fight_ban = (name,)
        elif getattr(self, "_fight_ban", None) and self._fight_ban[0] != name:
            self._fight_ban = None
        return f"FIGHT -> {name} (move {slot + 1}){note}. Press A to read the battle text.{now}"

    # pret battle_moves.h: .target 이 MOVE_TARGET_SELECTED 가 아닌 기술 (2:2 에서 대상 고르기 화면이 안 뜸:
    # 둘 다 / 자신 / 무작위 / 상대 필드). battle_controller_player.c HandleInputChooseMove
    NO_TARGET_MOVES = frozenset([13, 14, 37, 39, 43, 45, 51, 54, 57, 59, 68, 74, 75, 80, 81, 89, 96, 97, 100, 104, 105,
                                 106, 107, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 129, 133, 135, 145,
                                 150, 151, 153, 156, 157, 159, 160, 164, 176, 181, 182, 187, 191, 194, 195, 196, 197,
                                 200, 201, 203, 208, 214, 215, 219, 222, 226, 230, 234, 235, 236, 239, 240, 241, 243,
                                 253, 254, 256, 257, 258, 266, 267, 268, 270, 273, 274, 275, 277, 278, 284, 286, 287,
                                 288, 289, 293, 294, 298, 300, 303, 304, 312, 314, 322, 323, 330, 334, 336, 339, 346,
                                 347, 349])

    def _double_replace(self, st) -> str:
        """피드백(game3): 2:2 에서 ZUBAT 이 쓰러진 뒤 'LAPRAS -> SURF' 만 반복 -> 게임은 '다음 포켓몬 고르기' 파티 화면.
        pret party_menu.c 2:2 배틀 파티 화면: 왼쪽 두 칸 = 지금 싸우는 둘 (0, 1), 오른쪽 네 칸 = 나머지 (2~5, 원래 순서).
        RIGHT 로 오른쪽 첫 칸, DOWN 으로 내려가 A -> SHIFT(A). 강제 교체 화면의 B 는 하위 메뉴만 닫는다"""
        actives = [m for m in (st.battle_player, getattr(st, "battle_partner", None)) if m is not None]
        if not any(m.hp == 0 for m in actives):
            return ""
        used = set()
        rest = []
        for i, m in enumerate(st.party):
            k = next((j for j, a in enumerate(actives) if j not in used and a.species_id == m.species_id
                      and a.level == m.level), None)
            if k is not None:
                used.add(k)
                continue
            rest.append(m)
        alive = [(k, m) for k, m in enumerate(rest) if m.hp > 0]
        if not alive:
            return ""
        key = (tuple(m.hp for m in st.party), getattr(st.battle_enemy, "hp", None))
        if getattr(self, "_double_rep_key", None) == key:
            return ""                      # 같은 상태에서 이미 해 봤으면 기술 고르기로
        self._double_rep_key = key
        alive.sort(key=lambda km: (-km[1].level, -km[1].hp))
        k, mon = alive[(self.__dict__.get("_double_rep_try", 1) - 1) % len(alive)] if self.__dict__.get(
            "_double_rep_try") else alive[0]
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
        for _ in range(2):
            press("B", 30)
        try:
            menu_open = bool(self.mem.u32(self.G_PARTY_MENU + 4))
        except Exception:
            menu_open = False
        # 피드백(game3 진단): '[screen party/busy, menu 0, cursor 0 -> 1]' - 배틀 컨트롤러는 파티 고르기
        # (WaitForMonSelection) 인데 gPartyMenu.task 는 0 으로 읽힘 -> 커서(slotId)는 움직이니 화면 쪽을 믿는다
        party_screen = "party" in (self._ctrl_screen(0), self._ctrl_screen(2))
        menu_open = menu_open or party_screen
        if menu_open:
            # 피드백(game3, 2:2 128번 'ZAPDOS was sent out' 인데 안 나옴): pret UpdatePartySelectionDoubleLayout 에서
            # 0 칸의 UP 은 CANCEL, CANCEL 의 UP 은 마지막 칸(5) -> 예전 'LEFT, UP, UP, RIGHT' 는 5 칸에서 시작해
            # DOWN 이 CANCEL 로 감. gPartyMenu.slotId 를 읽어 오른쪽 칸 (2 + k) 에 맞춘다 (DOWN/UP 은 한 칸씩)
            self.bridge.wait(20)
            target = 2 + k
            try:
                # 파티 화면이 열려 있는 동안 gPlayerParty 는 배틀 순서 (pret UpdatePartyToBattleOrder) -> 그대로 읽어 고른다
                bp = self.mem.state().party
                slots = sorted((i for i in range(2, len(bp)) if bp[i].hp > 0), key=lambda i: (-bp[i].level, i))
                if slots:
                    target = slots[(max(self.__dict__.get("_double_rep_try", 1), 1) - 1) % len(slots)]
                    mon = bp[target]
            except Exception:
                pass
            self._party_cursor_fix(target, force=party_screen)
        else:
            for b in ("LEFT", "UP", "UP", "RIGHT"):
                press(b, 12)
            for _ in range(k):
                press("DOWN", 12)
        try:
            diag = (f" [screen {self._ctrl_screen(0)}/{self._ctrl_screen(2)}, menu {int(menu_open)}, cursor "
                    f"{self.mem.u8(self.G_PARTY_MENU + 9)}]")
        except Exception:
            diag = ""
        press("A", 40)                     # SHIFT / SUMMARY / CANCEL
        press("A", 150)
        try:
            after = self.mem.state()
            now = [m for m in (after.battle_player, getattr(after, "battle_partner", None)) if m is not None]
            if after.in_battle and any(m.hp == 0 for m in now):
                diag += f" (not seen in battle yet; screen after {self._ctrl_screen(0)}/{self._ctrl_screen(2)})"
        except Exception:
            pass
        return (f"Double battle: one of your Pokemon fainted, so {mon.species} Lv{mon.level} was sent out{diag}. "
                "Press A to read the text.")

    G_CTRL_FUNCS = 0x03004FE0
    CTRL_SCREENS = {0x0802E438: "action", 0x08032BD4: "action", 0x08032B94: "action",
                    0x0802EA10: "move", 0x08032C4C: "move", 0x0802EF58: "move",
                    0x0802E674: "target", 0x08030628: "party", 0x08030684: "party",
                    0x08030700: "bag", 0x0803073C: "bag", 0x0802E3B4: "busy"}

    def _ctrl_screen(self, battler: int):
        """pret: gBattlerControllerFuncs[battler] (플레이어 컨트롤러 함수) -> 화면 이름. 못 읽으면 None"""
        try:
            f = self.mem.u32(self.G_CTRL_FUNCS + 4 * battler) & ~1
        except Exception:
            return None
        if not f:
            return None
        return self.CTRL_SCREENS.get(f, "busy" if 0x08000000 <= f < 0x0A000000 else None)

    def _fight_double(self, st) -> str:
        """2:2 배틀: 한 번에 우리 두 포켓몬의 기술을 차례로 고른다 (왼쪽 먼저). 대상이 필요한 기술은 A 로 기본 대상
        (상대 왼쪽, 쓰러졌으면 오른쪽). B 는 앞 포켓몬의 선택을 취소하므로 누르지 않는다"""
        from .advisor import _move_scores, types_of
        foes = [f for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None and f.hp > 0]
        foe = foes[0] if foes else st.battle_enemy
        pairs = [(b, m) for b, m in ((0, st.battle_player), (2, getattr(st, "battle_partner", None)))
                 if m is not None and m.hp > 0]
        # 피드백(game4 STUCK 24분, 챔피언로드 3F 2:2): 썬더 기절 + 니드퀸 기절, 데구리만 남음 -> 같은 버튼만 반복.
        # pret battle_controller_player.c: gBattlerControllerFuncs[배틀러] 로 지금 화면을 읽고 그에 맞게 누른다
        scr = {b: self._ctrl_screen(b) for b in (0, 2)}
        sig = (tuple(m.hp for m in st.party), tuple(getattr(f, "hp", -1) for f in
               (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None), tuple(scr.values()))
        self._dbl_same = self.__dict__.get("_dbl_same", 0) + 1 if self.__dict__.get("_dbl_sig") == sig else 0
        self._dbl_sig = sig
        press = lambda b, w=30: self.bridge.press(b, hold=6, wait=w)
        if any(v is not None for v in scr.values()):
            vals = set(scr.values())
            if "party" not in vals:
                self._double_rep_try = 0
            if "target" in vals:
                press("A", 40)
                return "Double battle: the target screen was open, so A chose the default target. Press A to read the text."
            if "move" in vals:
                press("B", 20)                 # 기술 화면 -> 행동 화면 (선택 취소 아님)
            elif "party" in vals:
                # 피드백(game3, 챔피언로드 3F 2:2 148번): 파티 화면(강제 교체)이 열려 있는데 '같은 상태에서 이미 해 봄'
                # 이라 교체를 안 하고 B 만 (강제 교체 화면은 B 로 안 닫힘). 화면이 파티면 항상 다시, 후보를 바꿔 가며
                self._double_rep_key = None
                self._double_rep_try = self.__dict__.get("_double_rep_try", 0) + 1
                rep = self._double_replace(st)
                if rep:
                    return rep
                press("B", 20)
            elif "action" not in vals:
                for _ in range(2 + min(self._dbl_same, 3)):
                    press("A", 40)
                return (f"Double battle: no menu is open yet (battle text or animation: {scr[0]}/{scr[2]}), "
                        "so A was pressed to advance the text.")
            ready = {b for b, v in scr.items() if v in ("action", "move")}
            pairs = [(b, m) for b, m in pairs if b in ready] or pairs
        elif self._dbl_same >= 2:
            # 화면을 못 읽고 같은 상태가 반복: A 로 대사 넘기기 / B 로 하위 메뉴 닫기를 번갈아 해 본다
            if self._dbl_same % 2 == 0:
                for _ in range(3):
                    press("A", 40)
                return "Double battle did not change, so A was pressed 3 times to advance the text."
            press("B", 20)
        mine = [m for _, m in pairs]
        used = []
        for me in mine:
            moves = me.moves
            if not moves:
                continue
            scores = _move_scores(me, types_of(foe), foe) if foe else []
            live = [x for x in scores if moves[x[1]].pp > 0]
            if live and max(live)[0] > 0:
                slot = max(live)[1]
            else:
                slot = next((i for i, mv in enumerate(moves) if mv.pp > 0), 0)
            self.bridge.press("UP", hold=4, wait=8)
            self.bridge.press("LEFT", hold=4, wait=8)
            self.bridge.press("A", hold=6, wait=30)       # FIGHT
            self.bridge.press("UP", hold=4, wait=8)
            self.bridge.press("LEFT", hold=4, wait=8)
            if slot % 2:
                self.bridge.press("RIGHT", hold=4, wait=8)
            if slot >= 2:
                self.bridge.press("DOWN", hold=4, wait=8)
            self.bridge.press("A", hold=6, wait=40)
            # pret: 대상 화면은 '지금 포켓몬 말고 살아 있는 배틀 포켓몬 (우리 편 포함)' 이 2 이상일 때만
            if moves[slot].id not in self.NO_TARGET_MOVES and len(foes) + len(mine) - 1 >= 2:
                self.bridge.press("A", hold=6, wait=40)   # 대상 고르기: 기본 대상
            used.append(f"{me.species} -> {moves[slot].name}")
        return ("Double battle (two of your Pokemon fight at once): " + "; ".join(used or ["no move chosen"])
                + ". Press A to read the battle text.")

    def do_run(self) -> str:
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            raise ValueError("not in a battle")
        if st.battle_kind.startswith("trainer"):
            raise ValueError("you cannot run from a TRAINER battle: use fight")
        if self._ghost_marowak(st):
            return "Not running: this ghost MAROWAK blocks the stairs and must be beaten. " + self.do_fight("BEST")
        if self._want_catch(st):
            # 사용자 요청: 잡아서 키워야 한다. 처음 보는 포켓몬이면 도망 대신 잡는다
            return "Not running: this Pokemon is worth catching. " + self.do_fight("BEST")
        foe = getattr(st, "battle_enemy", None)
        key = (foe.species_id, foe.level, foe.max_hp, foe.hp) if foe else None
        if foe is not None and foe.species_id == 143:
            # 피드백(game2): 12번도로 잠만보 (피리로 깨운 특별 야생 배틀) 에서 run_away 100번 넘게 반복, 배틀이 안 끝남.
            # 공략대로 싸운다 (잠만보 Lv30, 우리 대표는 40 중반)
            return "Not running: fight the SNORLAX (it blocks the road until the battle ends). " + self.do_fight("BEST")
        runs = getattr(self, "_run_tries", {}).get(key, 0) if key == getattr(self, "_run_key", None) else 0
        self._run_key, self._run_tries = key, {key: runs + 1}
        if runs >= 3:
            # 같은 상대 (HP 도 그대로) 에게 도망을 3번 골랐는데 배틀이 그대로 -> 도망이 안 되는 배틀로 보고 싸운다
            return (f"RUN did not end this battle after {runs} tries, so fighting instead. " + self.do_fight("BEST"))
        self._battle_menu_reset()
        self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("RIGHT", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        return "RUN chosen. Press A to read the text."

    # ---- 가방/교체/기술/상점 (사용자 요청: 작은 모델이 메뉴 커서를 못 맞추니 버튼 순서를 코드가 정한다) ----------
    # FRLG 가방 주머니 순서: Items, Key Items, Poke Balls (pret item_menu.c). 주머니는 끝에서 돌지 않으므로
    # LEFT 를 여러 번 누르면 어디서 시작하든 Items 로 간다. 목록도 UP 을 많이 누르면 맨 위.
    BAG_POCKET_INDEX = {"Items": 0, "Key Items": 1, "Poke Balls": 2}

    def _open_bag_item(self, pocket: str, index: int, count: int) -> None:
        self._battle_menu_reset()
        self.bridge.press("RIGHT", hold=4, wait=8)       # BAG (오른쪽 위)
        self.bridge.press("A", hold=6, wait=60)
        for _ in range(5):
            self.bridge.press("LEFT", hold=4, wait=10)
        for _ in range(self.BAG_POCKET_INDEX[pocket]):
            self.bridge.press("RIGHT", hold=4, wait=10)
        for _ in range(count + 1):
            self.bridge.press("UP", hold=4, wait=6)
        for _ in range(index):
            self.bridge.press("DOWN", hold=4, wait=6)
        self.bridge.press("A", hold=6, wait=20)          # 도구 선택 -> USE / CANCEL
        self.bridge.press("A", hold=6, wait=40)          # USE

    def _back_out(self) -> None:
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=20)

    def do_catch(self) -> str:
        from .advisor import BALLS
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            raise ValueError("catch works only in a WILD battle. Walk in tall grass or caves to meet wild Pokemon.")
        if st.battle_kind.startswith("trainer"):
            raise ValueError("you cannot catch a TRAINER's Pokemon: use fight")
        if self._ghost_marowak(st):
            return "Not catching: this ghost MAROWAK cannot be caught, it must be beaten. " + self.do_fight("BEST")
        legend = st.battle_enemy is not None and st.battle_enemy.species_id in LEGEND_FLAGS
        if legend and not getattr(self, "_legend_throwing", False):
            return "Legendary battle: " + self.do_fight("BEST")     # _legend_plan 이 깎을지 던질지 정한다
        swap = None if legend else self._swap_out_trainee(st)
        if swap:
            return swap
        if len(st.party) >= 6:
            note = " (your party is full: it goes to the PC box)"
        else:
            note = ""
        balls = st.bag.get("Poke Balls", [])
        usable = [(i, n, q) for i, (n, q) in enumerate(balls) if n in BALLS and q > 0]
        if not usable:
            raise ValueError("you have no Poke Balls. Fight or run, then buy balls at a Poke Mart (buy tool).")
        # 마스터볼은 아껴 둔다 (다른 볼이 있으면)
        i, name, before = next((u for u in usable if u[1] != "MASTER BALL"), usable[0])
        if legend:
            rank = ("MASTER BALL", "ULTRA BALL", "GREAT BALL", "POKE BALL")
            i, name, before = min(usable, key=lambda u: rank.index(u[1]) if u[1] in rank else 9)
        foe = st.battle_enemy
        for attempt in range(2):
            # 피드백(game2): 배틀 시작 대사('Wild MEOWTH appeared!')가 남아 있을 때 던지면 메뉴 입력이 대사에 먹혀
            # 'NOT thrown'. 한 번 물러났다가 대사가 끝난 뒤 다시 시도한다
            self._open_bag_item("Poke Balls", i, len(balls))
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Poke Balls", []) if n == name), 0)
            if not (after.in_battle and left >= before):
                break
            self._back_out()
            if attempt == 0:
                self.bridge.wait(90)
        if after.in_battle and left >= before:
            return (f"catch: the {name} was NOT thrown (the bag menu did not go as expected). Pressed B to go "
                    "back. Use fight or run_away instead, or try catch once more.")
        hp = f" Its HP was {foe.hp}/{foe.max_hp}." if foe else ""
        # pret battle_scripts_2.s BattleScript_SuccessBallThrow: 'Gotcha' -> (새 종류면 도감 화면) -> '별명을 붙일까요?'
        # YES/NO. A 로 넘기면 이름 입력 화면이 열리므로 B 로 넘긴다 (B = 아니오). 실패하면 배틀 메뉴로 돌아오고, 그때
        # B 는 아무 일도 안 한다. 내 포켓몬이 쓰러지면 (야생 'Use next?' 에서 B = 도망) 멈춘다
        self.bridge.wait(240)
        before_ids = {m.species_id for m in st.party}
        for _ in range(10):
            s2 = self.mem.state()
            if not s2.in_battle:
                break
            if s2.battle_player and s2.battle_player.hp == 0:
                break
            self.bridge.press("B", hold=6, wait=45)
        s3 = self.mem.state()
        if foe and not s3.in_battle and (foe.species_id in {m.species_id for m in s3.party} - before_ids
                                         or len(s3.party) == len(st.party) == 6):
            if foe.species_id in LEGEND_FLAGS:
                self.caption("say", f"The legendary {foe.species} was CAUGHT!")
            return f"Threw a {name}{note}: {foe.species} was CAUGHT! ({left} balls left)"
        if s3.in_battle:
            return (f"Threw a {name}{note} ({left} left).{hp} It broke free: keep weakening it (fight) or throw "
                    "again (catch).")
        return f"Threw a {name}{note} ({left} left).{hp} The battle is over."

    def do_heal(self, item: str) -> str:
        from .advisor import HEAL_HP, CURES
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            patch = self._field_patch_up(st)
            if patch:
                return patch
            # 피드백(game2 STUCK): 아지트 B3F 에서 배틀 밖 'heal' 만 반복 -> 거절 대신 공략이 짚은 곳으로 간다
            guided = self._guided_now()
            if guided:
                return ("heal works only in battle (outside battle, the Nurse at a Pokemon Center heals for free), "
                        f"so went on with the plan: " + self.do_go_to(guided))
            raise ValueError("heal works in battle. Outside battle, heal for free at a Pokemon Center (talk to the nurse).")
        revive = self._league_revive(st) or self._league_pp(st)
        if revive:
            return revive
        me0 = st.battle_player
        if me0 is not None and me0.hp == 0 and any(m.hp > 0 for m in st.party):
            # 피드백(game2 STUCK): 라이벌전에서 ZAPDOS 가 쓰러진 채 'heal POTION' 6번 (기절한 포켓몬엔 못 씀)
            return "Your Pokemon fainted, so it cannot be healed now: " + self.do_switch("BEST")
        items = st.bag.get("Items", [])
        cures = {c for pair in CURES.values() for c in pair}
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        healers = [(i, n, q) for i, (n, q) in enumerate(items) if (n in HEAL_HP or n in cures) and q > 0]
        if not healers:
            # 피드백(game1/2): 거절 메시지 뒤에도 heal/switch 만 반복 -> 그 턴은 바로 싸운다
            return "You have no healing items, so you fight this turn: " + self.do_fight("BEST")
        foe = st.battle_enemy
        if (me0 is not None and foe is not None and me0.hp > 0 and foe.level * 3 <= me0.level
                and not (me0.status or "")):
            # 피드백(game2 STUCK): ZAPDOS Lv51 이 야생 MANKEY Lv3 앞에서 POTION 만 시도 -> 한 방이면 끝난다
            return (f"The foe {foe.species} is only Lv{foe.level}, so you attack instead of healing: "
                    + self.do_fight("BEST"))
        foe_key = (foe.species_id, foe.max_hp) if foe else None
        if foe_key in self.__dict__.get("_bag_failed", set()):
            return ("The bag did not open right twice against this foe, so you fight this turn: "
                    + self.do_fight("BEST"))
        last = getattr(self, "_last_heal", None)
        if me0 is not None and last == (foe_key, me0.species_id, me0.hp):
            # 피드백(game2 STUCK): 같은 HP 에서 'heal POTION' 6번 -> HP 가 그대로면 회복약이 안 들어간 것. 그 턴은 싸운다
            self._last_heal = None
            # 피드백(game3 STUCK, 목호 방): 여기서 부른 fight 가 _battle_heal 로 다시 heal 을 불러 가방만 열고 닫기를 6번.
            # 이 턴은 정말로 싸운다
            self._skip_battle_heal = True
            return "The last potion did not raise HP, so you fight this turn: " + self.do_fight("BEST")
        self._last_heal = (foe_key, me0.species_id, me0.hp) if me0 is not None else None
        want = simple(item)
        pick = next((h for h in healers if simple(h[1]) == want), None)
        if pick is None:
            me = st.battle_player
            status = (me.status or "")[:3] if me else ""
            # BEST: 상태이상이면 그 치료약, 아니면 체력약 중 남은 체력을 가장 알맞게 채우는 것
            fix = [h for h in healers if status in CURES and h[1] in CURES[status]]
            pots = [h for h in healers if h[1] in HEAL_HP]
            if fix and (not me or me.hp / max(me.max_hp, 1) >= 0.3 or not pots):
                pick = fix[0]
            elif pots:
                miss = (me.max_hp - me.hp) if me else 20
                pick = min(pots, key=lambda h: (HEAL_HP[h[1]] < miss, abs(HEAL_HP[h[1]] - miss)))
            else:
                pick = healers[0]
        i, name, before = pick
        me = st.battle_player
        hp0 = me.hp if me else 0
        self._open_bag_item("Items", i, len(items))
        self.bridge.press("A", hold=6, wait=60)          # 파티 화면: 첫 칸 = 지금 싸우는 포켓몬
        # 피드백(game2 STUCK): FRLG 는 파티 화면을 닫고 '아이템 사용 연출' 뒤에야 HP/가방이 바뀐다
        #   (pret party_menu.c Task_DoUseItemAnim -> CB2_UseItem -> ItemUseCB_MedicineStep)
        #   -> 30프레임 만에 확인하면 '안 씀' 으로 보고 B 를 눌러 버렸다. 몇 번 더 기다리며 확인한다.
        # 피드백(game2 STUCK): 파티 칸으로 HP 를 읽었더니 'Used POTION (26 -> 89)' 인데 실제론 그대로. pret party_menu.c:
        # 배틀 중 파티 화면은 열릴 때만 배틀 순서 (UpdatePartyToBattleOrder), 닫히면 원래 순서라 다른 포켓몬 (ZAPDOS 89) 을
        # 읽음 -> 가방 개수와 배틀 중 포켓몬 HP 만 본다
        for _ in range(10):
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == name), 0)
            hp1 = after.battle_player.hp if after.battle_player else hp0
            if left < before or hp1 > hp0:
                break
        if left >= before and hp1 <= hp0:
            self._back_out()
            fails = self.__dict__.setdefault("_bag_fails", {})
            fails[foe_key] = fails.get(foe_key, 0) + 1
            if fails[foe_key] >= 2:
                self.__dict__.setdefault("_bag_failed", set()).add(foe_key)
            return f"heal: {name} was NOT used (the bag menu did not go as expected). Pressed B to go back."
        who = me.species if me else "your Pokemon"
        return f"Used {name} on {who} (HP {hp0} -> {hp1}). Press A to read the text."

    # 사용자 요청: 기력의조각/고급상처약 쓰는 법. 배틀 밖: START -> BAG -> Items -> 도구 -> USE (pret item_menu.c 필드 메뉴
    # USE / GIVE / TOSS / CANCEL) -> 파티 화면 (커서 첫 칸) -> 포켓몬 -> 연출 뒤 HP 가 바뀜 (party_menu.c ItemUseCB_Medicine)
    def do_use_item(self, item: str, slot: int, move_idx: int | None = None) -> str:
        st = self.mem.state()
        if st.in_battle:
            raise ValueError("use_item is for outside battle; in battle use heal")
        items = st.bag.get("Items", [])
        idx = next((i for i, (n, q) in enumerate(items) if n == item and q > 0), None)
        if idx is None:
            raise ValueError(f"no {item} in the bag")
        mon = st.party[slot]
        before = items[idx][1]
        hp0 = mon.hp
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
        for _ in range(2):
            press("B", 20)
        cur = self.mem.u8(self.START_MENU_CURSOR)
        press("START", 40)
        for _ in range(abs(2 - cur)):                       # POKeDEX, POKeMON, BAG
            press("UP" if cur > 2 else "DOWN", 10)
        press("A", 150)                                     # 가방 (화면 전환)
        for _ in range(3):
            press("LEFT", 12)                               # Items 주머니 (끝에서 돌지 않음)
        for _ in range(len(items) + 1):
            press("UP", 6)
        for _ in range(idx):
            press("DOWN", 8)
        press("A", 30)                                      # USE / GIVE / TOSS / CANCEL
        press("A", 150)                                     # USE -> 파티 화면
        press("LEFT", 12)                                   # 첫 칸
        for _ in range(slot):
            press("DOWN", 12)
        self._party_cursor_fix(slot)
        press("A", 60)
        if move_idx is not None:                            # ETHER: 'Restore which move?' (pret ShowMoveSelectWindow, 커서 0)
            for _ in range(move_idx):
                press("DOWN", 10)
            press("A", 60)
        left, hp1 = before, hp0
        for _ in range(10):                                 # 사용 연출이 끝나야 HP/가방이 바뀐다
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == item), 0)
            if slot < len(after.party):
                hp1 = after.party[slot].hp
            if left < before or hp1 > hp0:
                break
        for _ in range(2):
            press("A", 40)                                  # 'HP was restored' 글
        for _ in range(4):
            press("B", 30)                                  # 가방, 시작 메뉴 닫기
        if left < before or hp1 > hp0:
            if move_idx is not None or "ELIXIR" in item:
                return f"Used {item} on {mon.species} (PP restored)."
            return f"Used {item} on {mon.species} (HP {hp0} -> {hp1})."
        fails = self.__dict__.setdefault("_use_fails", {})
        fails[(item, slot)] = fails.get((item, slot), 0) + 1
        return f"{item} was NOT used on {mon.species} (the bag menu did not go as expected)."

    # 사용자 요청: 배틀 중 기력의조각은 포켓몬리그 (사천왕/챔피언 방) 에서만. 레벨 상위 두 마리 중 기절한 포켓몬이 있고,
    # 지금 싸우는 포켓몬이 HP 절반 이상 (한 턴 버틸 수 있음) 일 때 한 턴을 써서 살린다.
    # pret: 배틀 가방 -> Items -> 도구 -> USE -> 파티 화면 (배틀 순서: 싸우는 포켓몬이 첫 칸) -> 기절한 포켓몬
    LEAGUE_REVIVE_HP = 0.5

    def _league_revive(self, st) -> str:
        if not (getattr(st, "in_battle", False) and str(getattr(st, "map_name", "")).startswith("PokemonLeague_")):
            return ""
        if "double" in (getattr(st, "battle_kind", "") or ""):
            return ""
        me = st.battle_player
        if me is None or me.hp < me.max_hp * self.LEAGUE_REVIVE_HP:
            return ""
        items = st.bag.get("Items", [])
        revs = [(i, n, q) for i, (n, q) in enumerate(items) if n in ("MAX REVIVE", "REVIVE") and q > 0]
        if not revs or len(st.party) < 2:
            return ""
        top = sorted((m.level for m in st.party), reverse=True)[:2]
        same = [i for i, m in enumerate(st.party) if m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        fails = self.__dict__.setdefault("_use_fails", {})
        down = [(i, m) for i, m in enumerate(st.party)
                if i != active and m.hp == 0 and m.level >= top[-1] and fails.get(("battle revive", i), 0) < 2]
        if not down:
            return ""
        idx, mon = max(down, key=lambda im: im[1].level)
        i, name, before = revs[-1] if revs[-1][1] == "MAX REVIVE" else revs[0]
        order = list(range(len(st.party)))
        order[0], order[active] = order[active], order[0]
        pos = order.index(idx)
        self._open_bag_item("Items", i, len(items))
        self.bridge.press("LEFT", hold=4, wait=12)          # 파티 화면 첫 칸
        for _ in range(pos):
            self.bridge.press("DOWN", hold=4, wait=12)
        self._party_cursor_fix(pos)
        self.bridge.press("A", hold=6, wait=60)
        left = before
        for _ in range(10):                                 # 사용 연출이 끝나야 가방/HP 가 바뀐다
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == name), 0)
            if left < before:
                break
        if left >= before:
            fails[("battle revive", idx)] = fails.get(("battle revive", idx), 0) + 1
            self._back_out()
            return f"Tried {name} on the fainted {mon.species} but it was NOT used. Pressed B to go back."
        return (f"League battle: {mon.species} Lv{mon.level} had fainted, so {name} brought it back "
                f"(your {me.species} has {me.hp}/{me.max_hp} HP). Press A to read the text.")

    # 사용자 요청: 지나가다 도구(바닥의 몬스터볼 모양 아이템)가 보이면 줍는다. 가까운 것 (걸어서 ITEM_DETOUR 걸음 안)
    # 만, 맵의 한 자리당 한 번만 시도한다. 오박사 연구소의 몬스터볼은 스타팅이라 제외
    ITEM_DETOUR = 10

    def _item_detour(self, target: str) -> str:
        if getattr(self, "_in_detour", False):
            return ""
        st = self.mem.state()
        if st.in_battle or st.map_name.startswith("PalletTown_ProfessorOaksLab") or "poke ball" in target.lower():
            return ""
        self.mem.state()                                    # surroundings() 가 경로를 채운다
        routes = getattr(self.mem, "routes", {}) or {}
        tried = self.__dict__.setdefault("_items_tried", set())
        near = sorted(((len(v[1]), k) for k, v in routes.items()
                       if k.startswith("poke ball") and isinstance(v[1], list) and 0 < len(v[1]) <= self.ITEM_DETOUR
                       and (st.map_name, k) not in tried), key=lambda t: t[0])
        if not near:
            return ""
        steps, key = near[0]
        tried.add((st.map_name, key))
        before = sum(q for items in st.bag.values() for _, q in items)
        self._in_detour = True
        try:
            got = self.do_go_to(key)
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)     # 'found ITEM!' / 'put it in the pocket' 글
            after = sum(q for items in self.mem.state().bag.values() for _, q in items)
        finally:
            self._in_detour = False
        what = "picked it up" if after > before else "it was not picked up"
        return (f"An item was {steps} steps away, so went to get it first ({what}): {got}. Then: "
                + self.do_go_to(target))

    # 피드백(game3/4): TM 이 엉뚱한 포켓몬에게 감 (EARTHQUAKE 가 데구리 대신 이상해꽃에게, SOLAR BEAM 이 지워짐).
    # 파티 화면이 열리는 페이드 중에 누른 DOWN 이 사라짐 -> pret gPartyMenu.slotId (0x0203B0A0 + 9) 로 커서를 확인하고 맞춘다.
    # gPartyMenu.task (+4) 가 0 이면 파티 화면이 아니거나 못 읽음 -> 그대로 둔다
    G_PARTY_MENU = 0x0203B0A0

    def _party_cursor_fix(self, slot: int, force: bool = False) -> None:
        try:
            if not force and not self.mem.u32(self.G_PARTY_MENU + 4):
                return
            for _ in range(8):
                cur = self.mem.u8(self.G_PARTY_MENU + 9)
                cur = cur - 256 if cur > 127 else cur
                if cur == slot or not 0 <= cur <= 7:
                    return
                if slot == 0:
                    btn = "LEFT"
                elif cur == 0:
                    btn = "RIGHT"
                else:
                    btn = "DOWN" if cur < slot else "UP"
                self.bridge.press(btn, hold=4, wait=14)
        except Exception:
            return

    def _field_patch_up(self, st) -> str:
        """사천왕 방 사이 (센터 없음): 기절한 포켓몬은 REVIVE, HP 가 깎였으면 회복약. 하나 쓰고 돌아간다"""
        from .advisor import HEAL_HP
        if getattr(st, "in_battle", False) or not str(getattr(st, "map_name", "")).startswith("PokemonLeague_"):
            return ""
        bag = {n: q for n, q in st.bag.get("Items", []) if q > 0}
        fails = self.__dict__.setdefault("_use_fails", {})
        party = list(enumerate(st.party))
        for rev in ("MAX REVIVE", "REVIVE"):
            if bag.get(rev):
                for i, m in sorted(party, key=lambda im: -im[1].level):
                    if m.hp == 0 and fails.get((rev, i), 0) < 2:
                        return (f"Before the next battle: {m.species} has fainted, so {rev} was used: "
                                + self.do_use_item(rev, i))
        pots = sorted((n for n in bag if n in HEAL_HP and n not in ("ORAN BERRY", "BERRY JUICE")), key=HEAL_HP.get)
        # 사용자 요청: 사천왕 방이 끝날 때마다 가능한 한 모두 풀피로 (전엔 절반 아래만). 레벨 높은 포켓몬부터, 깎인 만큼을
        # 채우는 가장 작은 약 (없으면 가장 센 약). 한 번에 하나 쓰고, go_to 마다 다시 불려 다 찰 때까지 반복
        for i, m in sorted(party, key=lambda im: -im[1].level):
            if 0 < m.hp < m.max_hp:
                miss = m.max_hp - m.hp
                ok = [n for n in pots if fails.get((n, i), 0) < 2]
                if not ok:
                    continue
                pick = next((n for n in ok if HEAL_HP[n] >= miss), ok[-1])
                return (f"Before the next battle: {m.species} HP {m.hp}/{m.max_hp}, so {pick} was used to fill it up: "
                        + self.do_use_item(pick, i))
        # 사용자 요청: 포켓몬리그에서 기술 PP 가 떨어지면 PP 회복약 (ETHER/MAX ETHER/ELIXIR/MAX ELIXIR)
        top4 = {i for i, _ in sorted(party, key=lambda im: -im[1].level)[:4]}
        for i, m in sorted(party, key=lambda im: -im[1].level):
            if i not in top4 or m.hp == 0:
                continue
            need = self._pp_need(m, low=True)
            if not need:
                continue
            item, k = self._pp_item(bag, need)
            if item and fails.get((item, i), 0) < 2:
                what = m.moves[k].name if k is not None else "all moves"
                return (f"Before the next battle: {m.species} is low on PP ({what}), so {item} was used: "
                        + self.do_use_item(item, i, k))
        return ""

    PP_SINGLE = ("MAX ETHER", "ETHER")
    PP_ALL = ("MAX ELIXIR", "ELIXIR")

    @staticmethod
    def _pp_need(mon, low: bool) -> list[int]:
        """PP 를 채워야 할 공격기 칸 (센 순서). low: 기본 PP 의 1/4 이하 (방 사이), 아니면 0 (배틀 중)"""
        from .gamedata import MOVES
        hits = [(k, mv) for k, mv in enumerate(mon.moves) if mv.power]
        if not hits:
            return []
        strong = [(k, mv) for k, mv in hits if mv.power >= 60] or hits
        base = lambda mv: (MOVES.get(mv.id, (0, 0, 0, 0, 10))[4] or 10)
        empty = (lambda mv: mv.pp <= max(1, base(mv) // 4)) if low else (lambda mv: mv.pp == 0)
        if low:
            out = [k for k, mv in strong if empty(mv)]
        else:
            out = [k for k, mv in strong if empty(mv)] if all(empty(mv) for _, mv in strong) else []
        types = set(getattr(mon, "types", []) or [])
        return sorted(out, key=lambda k: (-(mon.moves[k].type in types), -mon.moves[k].power))

    def _pp_item(self, bag: dict, need: list[int]):
        """(쓸 PP 회복약, 기술 칸 또는 None(전체)) 또는 (None, None)"""
        if len(need) >= 2:
            item = next((n for n in self.PP_ALL if bag.get(n)), None)
            if item:
                return item, None
        item = next((n for n in self.PP_SINGLE if bag.get(n)), None)
        if item:
            return item, need[0]
        item = next((n for n in self.PP_ALL if bag.get(n)), None)
        return (item, None) if item else (None, None)

    def _league_pp(self, st) -> str:
        """포켓몬리그 배틀 중: 지금 싸우는 포켓몬의 센 공격기 PP 가 다 떨어지면 PP 회복약 (한 턴 사용)"""
        if not (getattr(st, "in_battle", False) and str(getattr(st, "map_name", "")).startswith("PokemonLeague_")):
            return ""
        if "double" in (getattr(st, "battle_kind", "") or ""):
            return ""
        me = st.battle_player
        if me is None or me.hp == 0:
            return ""
        need = self._pp_need(me, low=False)
        if not need:
            return ""
        items = st.bag.get("Items", [])
        bag = {n: q for n, q in items if q > 0}
        item, k = self._pp_item(bag, need)
        fails = self.__dict__.setdefault("_use_fails", {})
        if not item or fails.get(("battle pp", item), 0) >= 2:
            return ""
        i, before = next((j, q) for j, (n, q) in enumerate(items) if n == item)
        self._open_bag_item("Items", i, len(items))
        self.bridge.press("LEFT", hold=4, wait=12)          # 파티 화면 첫 칸 = 지금 싸우는 포켓몬
        self.bridge.press("A", hold=6, wait=60)
        if k is not None:
            for _ in range(k):
                self.bridge.press("DOWN", hold=4, wait=10)
            self.bridge.press("A", hold=6, wait=60)
        left = before
        for _ in range(10):
            self.bridge.wait(30)
            left = next((q for n, q in self.mem.state().bag.get("Items", []) if n == item), 0)
            if left < before:
                break
        if left >= before:
            fails[("battle pp", item)] = fails.get(("battle pp", item), 0) + 1
            self._back_out()
            return f"Tried {item} on {me.species} but it was NOT used. Pressed B to go back."
        what = me.moves[k].name if k is not None else "all its moves"
        return f"League battle: {me.species} ran out of PP, so {item} restored {what}. Press A to read the text."

    def do_switch(self, pokemon: str, by_model: bool = False) -> str:
        st = self.mem.state()
        if by_model:
            # 사용자: 이길 수 있는 싸움에서 왜 교체하냐 -> 모델이 고른 교체라도, 지금 포켓몬이 먼저 쓰러뜨리는 싸움이면 싸운다
            from .advisor import better_switch, winning
            me = getattr(st, "battle_player", None)
            if (st.in_battle and me and me.hp > 0 and self._just_switched_in(st)
                    and not str(me.status or "").startswith(("SLP", "FRZ"))):
                return (f"Not switching: {me.species} just came in against {st.battle_enemy.species}; switching "
                        "again would waste the turn and take a free hit, so it fights: " + self.do_fight("BEST"))
            better = better_switch(st) if st.in_battle else None
            simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
            if better and simple(better[0].species) not in simple(pokemon):
                pokemon = f"{better[0].species} Lv{better[0].level}"   # 더 나은 쪽이 있으면 그쪽으로
            elif (not better and st.in_battle and me and me.hp > 0
                    and not str(me.status or "").startswith(("SLP", "FRZ")) and winning(me, st.battle_enemy)):
                return (f"Not switching: {me.species} knocks {st.battle_enemy.species} out before it falls, so it "
                        "keeps fighting: " + self.do_fight("BEST"))
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            raise ValueError("switch works only in battle")
        if "double" in (getattr(st, "battle_kind", "") or ""):
            # 피드백(game4 STUCK, 챔피언로드 3F 2:2): 썬더가 쓰러지고 남은 건 이미 나와 있는 데구리뿐인데 'switch GRAVELER'
            # 6번. 2:2 는 교체 대신 빈 자리를 채우거나 (_double_replace) 남은 포켓몬으로 싸운다
            rep = self._double_replace(st)
            if rep:
                return rep
            return "In a double battle you do not switch; your Pokemon fight: " + self._fight_double(st)
        me = st.battle_player
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        same = [i for i, m in enumerate(st.party) if me and m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0 and not (same and i == active)]
        if not alive:
            if me and me.hp > 0:
                return "No other Pokemon can fight, so you fight this turn: " + self.do_fight("BEST")
            raise ValueError("you have no other Pokemon that can fight")
        # 피드백(game2/game4): 'ZUBAT Lv11' 처럼 레벨까지 붙여 보냄 -> 이름만 비교하고, 같은 종이 여럿이면 레벨로 고른다
        lv = re.search(r"\bL[Vv]\.?\s*(\d+)", pokemon)
        want = simple(re.sub(r"\bL[Vv]\.?\s*\d+", "", pokemon))
        named = [(i, m) for i, m in alive if want in (simple(m.species), simple(m.nickname))]
        pick = next(((i, m) for i, m in named if lv and m.level == int(lv.group(1))), named[0] if named else None)
        from .advisor import _move_scores, damage, mult, types_of
        foe = st.battle_enemy
        ft = types_of(foe) if foe else ()
        def rough(im):
            m = im[1]
            off = max((s[0] for s in _move_scores(m, ft)), default=0)
            risk = max((mult(t, types_of(m)) for t in ft), default=1.0)
            frac = m.hp / max(m.max_hp, 1)
            # 사용자: 피통을 봐야 함 -> 상성 점수에 남은 HP 비율을 곱한다 (피가 1/4 이면 점수도 1/4)
            return (off * frac if off > 0 else off) - risk * 20 * (2 - frac)
        def avg(user, target, moves):
            hits = [damage(user, target, mv) for mv in moves if mv.power and mv.pp != 0]
            if any(h is None for h in hits):
                return None
            return max(((lo + hi) / 2 * hit for lo, hi, hit in hits), default=0.0)
        def score(im):
            # 피드백(game3): 사브리나 체육관 KADABRA Lv38 상대로 CUBONE Lv18 을 골라 (위력x상성만 보고 레벨을 안 봄)
            # 바로 쓰러짐. 능력치를 읽을 수 있으면 '상대를 쓰러뜨리는 데 걸리는 턴' 대비 '버티는 턴' 으로 고른다
            m = im[1]
            if foe is not None and foe.moves:
                deal, take = avg(m, foe, m.moves), avg(foe, m, foe.moves)
                if deal is not None and take is not None:
                    to_ko = foe.hp / max(deal, 0.5)
                    to_die = m.hp / max(take, 0.5)
                    return (1, min(to_die / max(to_ko, 0.05), 20.0) * learned(m), m.level)
            return (0, rough(im) * learned(m) if rough(im) > 0 else rough(im) / learned(m), m.level)
        # 사용자 요청(학습): 사천왕 기록에서 이 상대를 자주 쓰러뜨린 포켓몬은 높게, 자주 쓰러진 포켓몬은 낮게
        book = getattr(self, "bossbook", None)
        in_league = str(st.map_name).startswith("PokemonLeague_")
        learned = (lambda m: book.foe_factor(foe.species, m.species)) if book and foe and in_league else (lambda m: 1.0)
        note = ""
        if pick is None:
            if want not in ("BEST", ""):
                # 피드백(game2): 쓰러진 VENUSAUR 로 'switch' 6번 (오류에 고를 수 있는 이름이 나와도 같은 요청) -> 막힘.
                # 내보낼 수 없는 포켓몬이면 가장 나은 포켓몬을 대신 고른다
                names = ", ".join(m.species for _, m in alive)
                note = f"'{pokemon}' cannot be sent out (fainted or not in the party), so the best of {names} was chosen: "
            # 사용자: 3번 냈다가 4번 -> 쓰러져서 고를 때도 키우는 중인 약한 포켓몬 (최고 레벨 - TRAIN_GAP 이하) 은
            # 센 포켓몬이 남아 있으면 고르지 않는다 (들어오자마자 _swap_out_trainee 가 다시 바꿈)
            top = max(m.level for _, m in alive)
            strong = [im for im in alive if im[1].level > top - self.TRAIN_GAP]
            pick = max(strong or alive, key=score)
        elif foe is not None:
            # 사용자: 상성만 보고 피가 거의 없는 포켓몬을 내보냄 -> 한 방에 쓰러질 포켓몬이면 다른 길로
            def turns_left(m):
                take = avg(foe, m, foe.moves) if foe.moves else None
                return m.hp / max(take, 0.5) if take else None
            t = turns_left(pick[1])
            fainted_now = bool(me and me.hp == 0)
            # 스스로 바꾸면 들어오면서 한 대 맞으니 두 대는 버텨야 하고, 쓰러져서 내보낼 때는 한 대 이상
            if t is not None and t < (1.2 if fainted_now else 2.0):
                best = max(alive, key=score)
                tb = turns_left(best[1])
                if not fainted_now:
                    return (f"{pick[1].species} has only {pick[1].hp}/{pick[1].max_hp} HP and would faint to one hit "
                            f"from {foe.species}, so it stays in the back and you fight: " + self.do_fight("BEST"))
                if best[0] != pick[0] and tb is not None and tb >= 2:
                    note = (f"{pick[1].species} has only {pick[1].hp}/{pick[1].max_hp} HP and would faint to one hit, "
                            f"so {best[1].species} ({best[1].hp}/{best[1].max_hp} HP) goes instead: ")
                    pick = best
        idx, mon = pick
        # 배틀 중 파티 화면은 지금 싸우는 포켓몬이 첫 칸 (나머지는 그 자리와 맞바꾼 순서)
        order = list(range(len(st.party)))
        order[0], order[active] = order[active], order[0]
        pos = order.index(idx)
        fainted = bool(me and me.hp == 0)
        # 피드백(game1): switch IVYSAUR -> PARAS -> IVYSAUR ... 교체만 반복하며 턴을 버림. 방금 바꿨으면 싸운다
        last = (list(getattr(self, "recent", None) or self.learn.progress.recent)[-1:] or [""])[0]
        if not fainted and str(last).startswith("switch") and getattr(self, "_did_switch", False):
            # 피드백(game1): 거절 메시지를 무시하고 'switch IVYSAUR' 만 반복 (상대 EKANS HP 1). 거절 대신 바로 싸운다
            return "You just switched, so this turn you fight instead: " + self.do_fight("BEST")
        self._did_switch = True
        if foe is not None:
            self._switch_lock = (mon.species_id, mon.level, foe.species_id, foe.max_hp)
        sig = (getattr(st.battle_enemy, "species_id", None), getattr(st.battle_enemy, "hp", None),
               tuple(m.hp for m in st.party))
        again = fainted and getattr(self, "_faint_switch_sig", None) == sig
        self._faint_switch_sig = sig if fainted and not again else None   # A 길과 B 길을 번갈아 쓴다
        if fainted:
            if "wild" in st.battle_kind and not again:    # 'Use next POKeMON?' -> YES
                # 피드백(game2 STUCK): 같은 자리에서 'Chose ZUBAT' 6번. 이미 파티 화면이면 이 A 가 기절한 칸의 하위
                # 메뉴를 열어 아래 커서 이동이 그 안에서 움직임 -> 두 번째부터는 A 없이 B 로 하위 메뉴만 닫는다
                self.bridge.press("A", hold=6, wait=90)
            else:
                # 피드백(game2/4): 기절 후 교체 화면에서 반복 감지의 A x3 가 0번 칸(기절) 하위 메뉴를 열어 둔 채라
                # DOWN 이 하위 메뉴 안에서 움직임. 강제 교체 화면에서 B 는 취소가 안 되고(pret: SE_FAILURE) 하위 메뉴만 닫음
                for _ in range(2):
                    self.bridge.press("B", hold=6, wait=30)
            # 커서가 어디 있든 0번 칸으로 (pret UpdatePartySelectionSingleLayout: LEFT -> 0, CANCEL 에선 DOWN -> 0)
            for b in ("LEFT", "DOWN", "LEFT"):
                self.bridge.press(b, hold=4, wait=12)
        else:
            self._battle_menu_reset()
            self.bridge.press("DOWN", hold=4, wait=8)    # POKeMON (왼쪽 아래)
            # 피드백(game1): 'Chose IVYSAUR' 만 반복되고 교체가 안 됨. 파티 화면이 열리는 페이드가 1초보다 길어
            # 그동안 누른 DOWN 이 사라졌을 가능성 -> 충분히 기다린다
            self.bridge.press("A", hold=6, wait=120)
        # 피드백(game1): 한 배틀에서 여러 번 바꾸면 파티 화면 순서가 '0번과 맞바꾼 순서' 가 아니게 됨 (pret
        # UpdatePartyToBattleOrder: 파티 화면이 열려 있는 동안 gPlayerParty 자체가 배틀 순서로 바뀜). 열린 화면의 순서를
        # 그대로 읽어 칸을 찾는다
        try:
            shown = self.mem.state().party
            key = (mon.species_id, mon.level, mon.hp, mon.max_hp)
            hit = [i for i, m in enumerate(shown) if (m.species_id, m.level, m.hp, m.max_hp) == key]
            if len(hit) == 1:
                pos = hit[0]
        except Exception:
            pass
        for _ in range(pos):
            self.bridge.press("DOWN", hold=4, wait=12)
        self.bridge.press("A", hold=6, wait=40)          # 포켓몬 선택 -> SHIFT / SUMMARY / CANCEL
        self.bridge.press("A", hold=6, wait=150)         # SHIFT
        after = self.mem.state()
        now = after.battle_player
        if now and now.species_id == mon.species_id and now.hp > 0 and (
                not me or now.species_id != me.species_id or (now.level, now.hp) != (me.level, me.hp)):
            return note + f"Switched to {mon.species} Lv{mon.level}. Press A to read the text."
        return note + (f"Chose {mon.species} in the POKeMON menu. It comes out when the turn runs: press A to read the "
                "text. If a menu is still open, press B.")

    def _pending_move(self, st):
        """지금 배우려는 기술: (포켓몬, 새 기술 id). 레벨업 시점 기술 중 아직 모르는 것 (4개가 찬 경우)."""
        from .gamedata import LEARNSET, MOVES
        mons = list(st.party)
        if st.battle_player:
            mons.insert(0, st.battle_player)
        for mon in mons:
            known = {mv.id for mv in mon.moves}
            for lv, mid in LEARNSET.get(mon.species_id, []):
                if (mon.species_id, lv, mid) in self._learn_answered:
                    continue
                if lv == mon.level and mid not in known and mid in MOVES and len(mon.moves) >= 4:
                    return mon, mid
        return None, None

    # pret src/data/pokemon/tmhm_learnsets.h 에서 TMHM(HM01_CUT) 이 있는 종 (내부 번호)
    CUT_SPECIES = frozenset([1, 2, 3, 4, 5, 6, 15, 19, 20, 27, 28, 29, 30, 31, 32, 33, 34, 43, 44, 45, 46, 47, 50, 51,
                             52, 53, 69, 70, 71, 72, 73, 83, 98, 99, 108, 112, 114, 115, 123, 127, 141, 149, 151, 152,
                             153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 182, 190, 191, 192, 196, 197, 207, 208,
                             212, 214, 215, 216, 217, 227, 243, 244, 245, 248, 251])
    CUT_ID = 15
    START_MENU_CURSOR = 0x020370F4   # sStartMenuCursorPos (FireRed US 1.0 심볼표, gBattleMons/gPlayerParty 와 같은 판)

    def _cut_to_teach(self, st) -> bool:
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        knows = any(mv.id == self.CUT_ID for m in st.party for mv in m.moves)
        if "HM01" not in tms:
            return False
        if not knows and any(m.species_id in self.CUT_SPECIES for m in st.party):
            return True
        return self._cut_for_lead(st) is not None

    @classmethod
    def _cut_for_lead(cls, st):
        """공격기가 하나뿐인 가장 센 포켓몬 (CUT 을 배울 수 있고 아직 모름). 피드백(game1): VENUSAUR 가 VINE WHIP 하나로
        싸우다 PP 가 바닥나 GROWL 만 씀. HM 은 써도 없어지지 않으니 (pret) 다른 포켓몬이 CUT 을 알아도 가르칠 수 있다"""
        alive = list(enumerate(st.party))
        if not alive:
            return None
        top = max(m.level for _, m in alive)
        for i, m in alive:
            if (m.level == top and m.species_id in cls.CUT_SPECIES
                    and not any(mv.id == cls.CUT_ID for mv in m.moves)
                    and sum(1 for mv in m.moves if mv.power) <= 1):
                return i, m
        return None

    # pret src/data/pokemon/tmhm_learnsets.h TMHM(HM03_SURF) / TMHM(HM04_STRENGTH) 가 있는 종 (내부 번호)
    SURF_SPECIES = frozenset([7, 8, 9, 31, 34, 54, 55, 60, 61, 62, 72, 73, 79, 80, 86, 87, 90, 91, 98, 99, 108, 112,
                              115, 116, 117, 118, 119, 120, 121, 128, 130, 131, 134, 138, 139, 140, 141, 143, 147, 148,
                              149, 151, 158, 159, 160, 161, 162, 170, 171, 183, 184, 186, 194, 195, 199, 211, 215, 222,
                              223, 224, 226, 230, 241, 245, 248, 249])
    STRENGTH_SPECIES = frozenset([1, 2, 3, 4, 5, 6, 7, 8, 9, 20, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
                                  36, 39, 40, 54, 55, 56, 57, 58, 59, 61, 62, 66, 67, 68, 74, 75, 76, 77, 78, 79, 80,
                                  89, 94, 95, 98, 99, 102, 103, 104, 105, 106, 107, 108, 111, 112, 113, 115, 125, 126,
                                  127, 128, 130, 131, 142, 143, 149, 150, 151, 153, 154, 156, 157, 159, 160, 162, 180,
                                  181, 183, 184, 185, 186, 190, 195, 199, 203, 204, 205, 206, 207, 208, 209, 210, 212,
                                  213, 214, 215, 216, 217, 219, 220, 221, 222, 229, 231, 232, 236, 237, 241, 242, 243,
                                  244, 248, 249, 250])
    SURF_ID, STRENGTH_ID = 57, 70
    HMS = {"CUT": ("HM01", 15), "SURF": ("HM03", 57), "STRENGTH": ("HM04", 70), "FLY": ("HM02", 19)}
    # 사용자 요청: 비행 포켓몬이 있으면 공중날기. pret tmhm_learnsets.h TMHM(HM02_FLY) 인 1~2세대 종 (ZUBAT/GOLBAT 은 못 배움)
    FLY_SPECIES = frozenset([6, 16, 17, 18, 21, 22, 83, 84, 85, 142, 144, 145, 146, 149, 151, 163, 164, 169, 176, 178,
                             198, 225, 227, 249, 250])
    FLY_ID = 19
    # pret src/data/region_map/region_map_layout_kanto.h: 마을 칸 (x, y). 지도는 22 x 15 칸, 커서는 한 번에 한 칸
    FLY_CELLS = {"IndigoPlateau": (2, 3), "CeruleanCity": (14, 3), "PewterCity": (4, 4), "CeladonCity": (11, 6),
                 "SaffronCity": (14, 6), "LavenderTown": (18, 6), "ViridianCity": (4, 8), "VermilionCity": (14, 9),
                 "PalletTown": (4, 11), "FuchsiaCity": (12, 12), "CinnabarIsland": (4, 14)}
    FLY_LANDS = {"IndigoPlateau": "IndigoPlateau_Exterior"}

    @classmethod
    def _fly_town(cls, target: str) -> str:
        """go_to 목표가 가리키는 마을 (공중날기로 갈 수 있는 곳) 또는 ''"""
        base = re.split(r"[_ ]", target.strip())[0]
        simple = lambda v: "".join(ch for ch in v.lower() if ch.isalnum())
        return next((t for t in cls.FLY_CELLS if simple(t) == simple(base)), "")

    def _can_fly(self, st) -> int | None:
        """FLY 를 아는 포켓몬 칸 (배틀 밖, 밖에 있을 때만 쓸 수 있다)"""
        return next((i for i, m in enumerate(st.party) if any(mv.id == self.FLY_ID for mv in m.moves)), None)

    def _fly_ready(self, target: str, st) -> bool:
        """go_to target 이면 공중날기로 갈 수 있는지 (가르쳤는지는 안 봄: go_to 가 먼저 가르친다)"""
        town = self._fly_town(target)
        here = getattr(st, "map_name", "")
        return bool(town and not st.in_battle and self._fly_town(here) != town
                    and not ("_" in here and not here.endswith("_Exterior"))
                    and st.story.get(f"map_{town}")
                    and any(m.species_id in self.FLY_SPECIES for m in st.party))

    def _fly_for(self, target: str, st) -> str:
        town = self._fly_town(target)
        if not town or st.in_battle:
            return ""
        here = st.map_name
        inside = "_" in here and not here.endswith("_Exterior")
        if inside and self._fly_town(here) and self._fly_town(here) != town and self._can_fly(st) is not None \
                and st.story.get(f"map_{town}") and not getattr(self, "_fly_exiting", False):
            # 피드백(game2): 노랑시티 상점 안에서 'go_to IndigoPlateau_Exterior' -> 건물 안이라 날지 못하고 걸어서
            # 상록시티 -> 22/23번도로 -> 챔피언로드로. 날 수 있는 마을의 건물 안이면 먼저 밖으로 나가서 난다
            self._fly_exiting = True
            try:
                out = self.do_go_to(self._fly_town(here))
            finally:
                self._fly_exiting = False
            st2 = self.mem.state()
            if st2.map_name == self._fly_town(here):
                return f"(went outside first to fly) {out} " + self._fly_for(target, st2)
            return out
        if self._fly_town(here) == town or inside:
            return ""                                   # 이미 그 마을 / 건물 안 (날 수 없음)
        if not st.story.get(f"map_{town}") or self._can_fly(st) is None:
            return ""
        try:
            from .firered import G_MAP_HEADER
            from .pathing import read_connections
            near = {map_name(g, n) for _, g, n in read_connections(self.mem.r, G_MAP_HEADER)}
        except Exception:
            near = set()
        if any(self._fly_town(n) == town for n in near):
            return ""                                   # 바로 옆 마을은 걸어간다
        fails = self.__dict__.setdefault("_fly_fails", {})
        if fails.get((here, town), 0) >= 2:
            return ""
        try:
            out = self.do_fly(town)
        except Exception as e:                          # 피드백(game1): 실패 이유가 안 보였다 -> 실패로 센다
            out = f"FLY to {town} stopped with {type(e).__name__}: {e}"[:160]
        if not out.startswith("Flew"):
            # 두 번 실패하면 걸어서 간다 (공략이 걸어가는 길을 알려 줌)
            fails[(here, town)] = fails.get((here, town), 0) + 1
            if fails[(here, town)] >= 2:
                from . import guide
                guide.FLY_GAVE_UP = True
                return out + " FLY failed twice here, so walk instead: follow the guide's walking route."
            return out + " Try go_to again once more; if FLY fails again, you will walk."
        if self._fly_town(target) and target.strip() not in (town, self.FLY_LANDS.get(town, town)):
            return out + " Then: " + self.do_go_to(target)
        return out

    def do_fly(self, town: str) -> str:
        """START -> POKeMON -> FLY 를 아는 포켓몬 -> FLY (하위 메뉴: SUMMARY, 필드 기술(기술 순서), SWITCH, ...) ->
        지도. pret region_map.c HandleRegionMapInput: 방향키 한 번에 한 칸, 가장자리에서 멈춤 -> 왼쪽 위 (0,0) 로 보낸 뒤
        마을 칸까지 센다. 가 본 마을(FLAG_WORLD_MAP_*)에서 A 를 누르면 날아간다"""
        st = self.mem.state()
        slot = self._can_fly(st)
        if slot is None or town not in self.FLY_CELLS:
            raise ValueError("nobody knows FLY")
        mon = st.party[slot]
        field = [mv for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS]
        fly_pos = next(k for k, mv in enumerate(field) if mv.id == self.FLY_ID)
        here = st.map_name
        press = lambda b, w, h=6: self.bridge.press(b, hold=h, wait=w)
        for _ in range(2):
            press("B", 20)
        cur = self.mem.u8(self.START_MENU_CURSOR)
        press("START", 40)
        for _ in range(abs(1 - cur)):                       # POKeDEX, POKeMON, BAG ...
            press("UP" if cur > 1 else "DOWN", 10)
        press("A", 150)                                     # 파티 화면
        press("LEFT", 12)
        for _ in range(slot):
            press("DOWN", 12)
        self._party_cursor_fix(slot)
        press("A", 40)                                      # SUMMARY, 필드 기술...
        for _ in range(1 + fly_pos):
            press("DOWN", 8)
        menu_cb = self.mem.u32(G_MAIN_CB2)
        press("A", 200)                                     # FLY -> 지도 (화면 전환)
        map_open = self.mem.u32(G_MAIN_CB2) != menu_cb      # 실패하면 피드백에 어느 단계인지 남긴다
        for _ in range(15):
            press("UP", 8, 3)
        for _ in range(22):
            press("LEFT", 8, 3)
        x, y = self.FLY_CELLS[town]
        for _ in range(x):
            press("RIGHT", 8, 3)
        for _ in range(y):
            press("DOWN", 8, 3)
        press("A", 60)
        land = self.FLY_LANDS.get(town, town)
        now = here
        for _ in range(12):                                 # 날아가는 연출 + 화면 전환
            self.bridge.wait(40)
            now = self.mem.state().map_name
            if now == land:
                return f"Flew to {town} with {mon.species}'s FLY."
        for _ in range(3):
            press("B", 30)
        return (f"FLY to {town} did not work (still in {now}; {mon.species} slot {slot}, field move {fly_pos + 1}, "
                f"{'map opened' if map_open else 'the FLY map did not open'}).")

    def _hm_to_teach(self, st) -> str:
        """가방에 있는데 아무도 모르는 SURF / STRENGTH (배울 수 있는 포켓몬이 있을 때). 13단계 이후 파도타기/괴력이 길에
        필요하다 (pret: 홍련섬은 물길, 챔피언로드는 바위 밀기)"""
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        for move, (hm, mid), species in (("SURF", self.HMS["SURF"], self.SURF_SPECIES),
                                         ("STRENGTH", self.HMS["STRENGTH"], self.STRENGTH_SPECIES),
                                         ("FLY", self.HMS["FLY"], self.FLY_SPECIES)):
            if (hm in tms and not any(mv.id == mid for m in st.party for mv in m.moves)
                    and any(m.species_id in species for m in st.party)):
                return move
        return ""

    # 피드백(game1/2): 독수 (pret trainer_parties.h: 또가스/질뻐기/또도가스, 연막/작아지기/녹기/자폭) 에게 VENUSAUR 가
    # 물리기 CUT 으로만 싸우다 짐. 가방에 엘리카의 TM19 GIGA DRAIN (특수 60, 체력 흡수) 이 있는데 안 가르쳤다.
    # 또가스 특방 45 / 방어 95 라 CUT 보다 두 배 넘게 세다. 종 목록: pret tmhm_learnsets.h TMHM(TM19_GIGA_DRAIN)
    GIGA_DRAIN_SPECIES = frozenset([1, 2, 3, 12, 15, 23, 24, 41, 42, 43, 44, 45, 46, 47, 48, 49, 69, 70, 71, 72, 73,
                                    88, 89, 92, 93, 94, 102, 103, 114, 140, 141, 151, 152, 153, 154, 165, 166, 167,
                                    168, 169, 177, 178, 182, 187, 188, 189, 191, 192, 193, 204, 205, 249, 250, 251])
    # pret tmhm_learnsets.h TM27_RETURN: 251 번까지 거의 전부 (캐터피/뿔충이 계열, 잉어킹, 메타몽, 안농, 마자용, 루브도 빼고)
    RETURN_SPECIES = frozenset(set(range(1, 252)) - {10, 11, 13, 14, 129, 132, 201, 202, 235})
    TMS = {"GIGA DRAIN": ("TM19", 202), "RETURN": ("TM27", 216), "SECRET POWER": ("TM43", 290),
           "THUNDERBOLT": ("TM24", 85), "THUNDER": ("TM25", 87), "ICE BEAM": ("TM13", 58), "BLIZZARD": ("TM14", 59)}
    # 사용자 요청: 썬더에 전기 공격기가 없으면 번개, 라프라스에 얼음 공격기가 없으면 눈보라 (목호전).
    # pret: 썬더는 Lv85 THUNDER 전에는 THUNDERSHOCK 뿐 (야생 Lv50 은 이미 잊음), 라프라스는 Lv31 ICE BEAM
    TYPE_TMS = (("THUNDERBOLT", 145, "ELECTR"), ("THUNDER", 145, "ELECTR"),
                ("ICE BEAM", 131, "ICE"), ("BLIZZARD", 131, "ICE"))
    HM_MOVE_IDS = frozenset({15, 19, 57, 70, 127, 148, 249, 291})  # 게임이 지우지 못하게 하는 HM 기술

    def _tm_to_teach(self, st) -> str:
        """가방의 좋은 TM 을 가장 센 포켓몬에게 (지금은 GIGA DRAIN)."""
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        if not st.party:
            return ""
        top = max(st.party, key=lambda m: m.level)
        for move, sid, mtype in self.TYPE_TMS:
            tm = self.TMS[move][0]
            if tm in tms and any(m.species_id == sid and not any(mv.power and mv.type == mtype for mv in m.moves)
                                 for m in st.party):
                return move
        # 사용자 요청: 가장 효율적인 기술 배치 -> 가방의 모든 TM 을 앞으로의 상대 (다음 체육관 / 사천왕+챔피언) 기준으로
        # 누구에게 무엇을 지우고 가르칠지 계산 (advisor.plan_tm). 실패한 TM 은 다시 고르지 않는다
        from .advisor import plan_tm
        try:
            plan = plan_tm(st, banned=self.__dict__.setdefault("_tm_banned", set()))
        except Exception:
            plan = None
        if plan:
            self._tm_choice = plan
            return MOVES_NAME(plan[2])
        self._tm_choice = None
        for move, species in (("GIGA DRAIN", self.GIGA_DRAIN_SPECIES), ("RETURN", self.RETURN_SPECIES),
                              ("SECRET POWER", self.RETURN_SPECIES)):   # pret: TM43 도 TM27 과 같은 종이 배움
            tm, mid = self.TMS[move]
            if move == "SECRET POWER" and any(mv.id == self.TMS["RETURN"][1] for mv in top.moves):
                continue                                   # 둘 다 노말: RETURN 이 있으면 필요 없음
            if tm in tms and top.species_id in species and not any(mv.id == mid for mv in top.moves):
                return move
        return ""

    def do_teach_cut(self, forget: str = "BEST") -> str:
        return self.do_teach_hm("CUT", forget)

    CB2_SUMMARY = 0x08137EE8            # pret CB2_RunPokemonSummaryScreen
    SUMMARY_MOVE_CURSOR = 0x0203B16D    # pret sMoveSelectionCursorPos

    def do_teach_hm(self, move: str = "CUT", forget: str = "BEST") -> str:
        """HM01 CUT / HM03 SURF / HM04 STRENGTH 를 가방(TM CASE)에서 가르친다. 메뉴 순서는 pret pokefirered 기준:
        start_menu.c (POKeDEX, POKeMON, BAG ... / 커서는 sStartMenuCursorPos 에 남고 끝에서 돌아감),
        item_menu.c (Key Items 의 메뉴: USE, REGISTER, CANCEL), tm_case.c (HM 이 맨 위, 메뉴: USE, GIVE, EXIT),
        party_menu.c (기술 4개면 'Delete an older move?' YES -> 요약 화면에서 지울 기술 선택 -> 그때 RAM 에 기술이 써짐)."""
        st = self.mem.state()
        choice = getattr(self, "_tm_choice", None)
        planned = (choice is not None and MOVES_NAME(choice[2]) == move and move not in self.HMS)
        if planned and choice[3] < len(st.party):
            # advisor.plan_tm 이 고른 포켓몬과 지울 기술. 두 번 시도하면 그 TM 은 계획에서 뺀다 (반복 방지)
            _, hm, move_id, p_slot, p_drop, _why = choice
            n = self.__dict__.setdefault("_tm_tries", {})
            n[hm] = n.get(hm, 0) + 1
            if n[hm] >= 2:
                self.__dict__.setdefault("_tm_banned", set()).add((hm, move_id))
        else:
            planned = False
            hm, move_id = self.HMS.get(move) or self.TMS[move]
        species = ({st.party[choice[3]].species_id} if planned else {"CUT": self.CUT_SPECIES, "SURF": self.SURF_SPECIES, "STRENGTH": self.STRENGTH_SPECIES,
                   "FLY": self.FLY_SPECIES,
                   "GIGA DRAIN": self.GIGA_DRAIN_SPECIES, "RETURN": self.RETURN_SPECIES,
                   "SECRET POWER": self.RETURN_SPECIES, "THUNDERBOLT": {145}, "THUNDER": {145},
                   "ICE BEAM": {131}, "BLIZZARD": {131}}[move])
        if st.in_battle:
            raise ValueError(f"teach {move} outside of battle")
        cands = [(i, m) for i, m in enumerate(st.party) if m.species_id in species]
        if not cands:
            raise ValueError(f"none of your Pokemon can learn {move}")
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        named = [(i, m) for i, m in cands if simple(m.species) == simple(forget) or simple(m.nickname) == simple(forget)]
        # 기술이 4개 미만인 포켓몬이 가장 쉽다 (지울 기술 고르기 없음). 아니면 레벨이 가장 높은 포켓몬
        lead = self._cut_for_lead(st) if move == "CUT" else None
        if planned:
            slot, mon = choice[3], st.party[choice[3]]
        elif named:
            slot, mon = named[0]
        elif lead is not None:
            slot, mon = lead
        elif move in self.TMS:   # TM 은 한 번 쓰면 없어진다: 가장 센 포켓몬에게
            slot, mon = max(cands, key=lambda im: im[1].level)
        elif move != "CUT":
            # SURF(90)/STRENGTH(80) 은 약한 포켓몬에게 오히려 좋은 공격기: 빈 칸이 있는 쪽, 그다음 레벨이 낮은 쪽
            slot, mon = sorted(cands, key=lambda im: (len(im[1].moves) >= 4, im[1].level))[0]
        else:
            slot, mon = sorted(cands, key=lambda im: (len(im[1].moves) >= 4, -im[1].level))[0]
        drop = None
        if len(mon.moves) >= 4:
            want = next((k for k, mv in enumerate(mon.moves) if simple(mv.name) == simple(forget)), None)
            # 위력이 가장 낮은 기술 (변화기 먼저). CUT(위력 50) 보다 약한 기술이 지워진다
            free = [k for k, mv in enumerate(mon.moves) if mv.id not in self.HM_MOVE_IDS] or list(range(len(mon.moves)))
            # 사용자 요청: 자속 공격기는 하나 남기고, 같은 자속 타입의 약한 기술이 있으면 그걸 지운다 (advisor 와 같은 규칙)
            from .advisor import _forget_choice, next_gym
            from .gamedata import MOVES
            try:
                pick = _forget_choice(mon, move_id, next_gym(st))
            except Exception:
                pick = None
            if planned and choice[4] is not None:
                drop = choice[4]
            elif want is not None:
                drop = want
            elif pick is not None and mon.moves[pick[1]].id not in self.HM_MOVE_IDS:
                drop = pick[1]
            else:
                types = self._types(mon)
                mt = MOVES[move_id][1] if move_id in MOVES else ""
                new_stab = bool(MOVES.get(move_id, (0, 0, 0))[2]) and mt in types
                keep = [k for k in free if new_stab or any(mv.power and mv.type in types
                                                           for j, mv in enumerate(mon.moves) if j != k)]
                drop = min(keep or free, key=lambda k: (mon.moves[k].power, k))
        keys = [n for n, q in st.bag.get("Key Items", [])]
        if "TM CASE" not in keys:
            raise ValueError("the TM CASE is not in the Key Items pocket")
        case_idx = keys.index("TM CASE")
        n_tms = len(st.bag.get("TMs & HMs", []))
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
        for _ in range(2):
            press("B", 20)
        cur = self.mem.u8(self.START_MENU_CURSOR)
        press("START", 40)
        bag_pos = 2                                         # POKeDEX, POKeMON, BAG
        for _ in range(abs(bag_pos - cur)):
            press("UP" if cur > bag_pos else "DOWN", 10)
        press("A", 150)                                     # 가방 (화면 전환)
        for _ in range(3):
            press("LEFT", 12)                               # 주머니는 끝에서 돌지 않음 -> Items
        press("RIGHT", 20)                                  # Key Items
        for _ in range(len(keys) + 1):
            press("UP", 6)
        for _ in range(case_idx):
            press("DOWN", 8)
        press("A", 30)                                      # USE / REGISTER / CANCEL
        press("A", 150)                                     # USE -> TM CASE
        for _ in range(n_tms + 1):
            press("UP", 6)                                  # HM 이 맨 위
        # pret item_menu.c SortPocketAndPlaceHMsFirst: HM 이 번호 순서로 먼저, 그다음 TM
        hms = sorted(n for n, q in st.bag.get("TMs & HMs", []) if n.startswith("HM"))
        tms_sorted = sorted(n for n, q in st.bag.get("TMs & HMs", []) if n.startswith("TM"))
        index = hms.index(hm) if hm in hms else (len(hms) + tms_sorted.index(hm) if hm in tms_sorted else 0)
        for _ in range(index):
            press("DOWN", 8)
        press("A", 30)                                      # USE / GIVE / EXIT
        case_cb = self.mem.u32(G_MAIN_CB2)                  # TM CASE 화면
        press("A", 60)                                      # USE -> 'Booted up an HM.'
        # 대사 -> 'Teach CUT to a POKeMON?' YES -> 파티 화면. 피드백(game2): A 4번을 정해 놓고 누르면 파티 화면이 먼저
        # 열렸을 때 마지막 A 가 맨 앞 포켓몬 (훈련용 MACHOP Lv22) 을 골라 TM27 RETURN 이 그쪽으로 감.
        # 화면(gMain.callback2)이 바뀌면 바로 멈춘다
        # 피드백(game1/game2): STRENGTH 가 두 번 연속 'not confirmed'. 'Booted up an HM. / It contained STRENGTH. /
        # Teach STRENGTH to a POKeMON?' 글이 느리게 찍히면 A 4번으론 파티 화면까지 못 가고, 그 뒤 DOWN(지울 기술)
        # 과 A 가 파티 화면의 다른 포켓몬을 고름 -> 'Delete a move?' 에 갇힘. 화면이 바뀔 때까지 (최대 10번) 누른다
        for _ in range(10):
            if self.mem.u32(G_MAIN_CB2) != case_cb:
                break
            press("A", 70)
        self.bridge.wait(40)
        before_cb = self.mem.u32(G_MAIN_CB2)
        if before_cb == case_cb and case_cb:                # 0 = 못 읽음 (그때는 예전처럼 계속)
            self._escape_menus()
            for _ in range(5):
                press("B", 40)
            return (f"Tried to teach {move} from the bag but the Pokemon list did not open. Press B until the map "
                    "shows, then try again.")
        for _ in range(slot):
            press("DOWN", 12)
        self.bridge.wait(30)
        self._party_cursor_fix(slot)
        try:
            diag = [f"cursor {self.mem.u8(self.G_PARTY_MENU + 9)}/{slot}"]
        except Exception:
            diag = []
        press("A", 60)                                      # 이 포켓몬에게
        learned = lambda: any(mv.id == move_id for mv in self.mem.state().party[slot].moves)
        if drop is not None:
            # 'wants to learn CUT ... Delete an older move?' 대사 -> YES -> 'Which move should be forgotten?' -> 요약 화면.
            # 화면(gMain.callback2)이 바뀔 때까지만 A 를 누른다 (요약 화면에서 A 를 잘못 누르면 첫 기술이 지워짐)
            for _ in range(14):
                if self.mem.u32(G_MAIN_CB2) != before_cb:
                    break
                press("A", 60)
            self.bridge.wait(90)
            if self.mem.u32(G_MAIN_CB2) != before_cb:
                diag.append(f"summary opened, forget #{drop + 1}")
                # 피드백(game1): 'summary opened, forget #3' 인데 CUT 이 그대로. pret pokemon_summary_screen.c
                # Task_InputHandler_SelectOrForgetMove: 화면이 밝아지는 동안 (state 0/1) 버튼은 무시 -> DOWN 이 묻혀
                # 커서가 0 (HM CUT) 에 남고 A = 'HM moves can't be forgotten'. 요약 화면이 다 뜰 때까지 기다리고,
                # sMoveSelectionCursorPos 를 읽어 맞을 때까지 DOWN
                for _ in range(10):
                    if self.mem.u32(G_MAIN_CB2) & ~1 == self.CB2_SUMMARY:
                        break
                    self.bridge.wait(20)
                self.bridge.wait(40)
                cur = None
                for _ in range(12):
                    try:
                        cur = self.mem.u8(self.SUMMARY_MOVE_CURSOR)
                    except Exception:
                        cur = None
                    if cur is None or cur == drop or cur > 4:
                        break
                    press("DOWN" if cur < drop or cur == 4 else "UP", 20)
                if cur is None or cur > 4:
                    for _ in range(drop):
                        press("DOWN", 12)
                elif cur != drop:
                    diag.append(f"move cursor {cur}")
                press("A", 120)
            else:
                diag.append("summary did not open")
        for _ in range(6):
            if learned():
                break
            press("A", 60)
        ok = learned()
        for _ in range(5):
            press("B", 40)                                  # 대사 / TM CASE / 가방 / 메뉴 닫기
        self._escape_menus()                                # 아직 메뉴 안이면 (YES/NO 가 서로 부르는 곳) 빠져나온다
        self._teach_log = (f"{move} -> {mon.species}: " + ("taught" if ok else "not confirmed (" + "; ".join(diag) + ")"))[:160]
        if ok:
            gone = f" (forgot {mon.moves[drop].name})" if drop is not None else ""
            use = {"CUT": "To cut a small tree: face it and press A, then choose YES.",
                   "SURF": "go_to now crosses water by itself (it starts SURF at the shore).",
                   "STRENGTH": "To push a boulder: face it, press A, choose YES, then walk into it.",
                   "GIGA DRAIN": "It is a strong special Grass move that also heals you.",
                   "RETURN": "It is a strong Normal move (stronger the more your Pokemon likes you): Poison types "
                             "do not resist it.",
                   "SECRET POWER": "It is a Normal move (power 70) that Poison types do not resist.",
                   "FLY": "go_to a town you have visited (far away) now flies there by itself."}.get(move, "")
            return f"Taught {move} to {mon.species}{gone}. {use}"
        try:
            now_moves = "/".join(mv.name for mv in self.mem.state().party[slot].moves)
            diag.append(f"{mon.species} now: {now_moves}")
        except Exception:
            pass
        return (f"Tried to teach {move} to {mon.species} but it is not confirmed ({'; '.join(diag)}). Press B until "
                "the map shows, then try "
                "learn again.")

    def do_learn(self, forget: str) -> str:
        from .advisor import _forget_choice, next_gym
        from .gamedata import MOVES
        st = self.mem.state()
        mon, mid = self._pending_move(st)
        if mon is not None:
            # 피드백(game2): IVYSAUR Lv29 가 SWEET SCENT 를 거절한 뒤에도 레벨이 그대로라 계속 '배우려는 중' 으로 보여
            # 상대를 쓰러뜨릴 때마다 learn 버튼을 누름 -> 한 번 답한 (종, 레벨, 기술) 은 다시 묻지 않는다
            self._learn_answered.add((mon.species_id, mon.level, mid))
        if mon is None:
            if not st.in_battle and self._cut_to_teach(st):
                # 피드백(game4): HM01 을 받은 뒤 'learn forget CUT' -> 가르칠 도구가 없어 반복. 가방에서 대신 가르친다
                return self.do_teach_cut(forget)
            self._teach_retry_window()
            hm = "" if st.in_battle else (self._hm_to_teach(st) or self._tm_to_teach(st))
            tries = self.__dict__.setdefault("_teach_tries", {})
            # 피드백(game1 STUCK): 관문 안에서 'learn forget STRENGTH' -> 'not confirmed' 6번. go_to 처럼 두 번까지만
            if hm and tries.get(hm, 0) < 2:
                tries[hm] = tries.get(hm, 0) + 1
                return self.do_teach_hm(hm, forget)
            if hm == "FLY":
                from . import guide
                guide.FLY_GAVE_UP = True        # 피드백(game1 STUCK): 못 가르치면 공략이 걸어가는 길을 알려 준다
            if not st.in_battle:
                # 피드백(game4): HM01 을 받았는데 'learn' 이 'no Pokemon is waiting' -> 왜 안 되는지 피드백에 남긴다
                tms = [n for n, q in st.bag.get("TMs & HMs", [])]
                knows = [m.species for m in st.party if any(mv.id == self.CUT_ID for mv in m.moves)]
                can = [m.species for m in st.party if m.species_id in self.CUT_SPECIES]
                why = (f"nothing to learn right now (bag TMs/HMs: {', '.join(tms) or 'none'}; knows CUT: "
                       f"{', '.join(knows) or 'nobody'}; can learn CUT: {', '.join(can) or 'nobody'})")
                # 피드백(game1): PARAS 가 이미 CUT 을 아는데 쓰레기통 체육관에서 'learn forget CUT' 만 6번 반복.
                # 배울 게 없으면 공략의 RIGHT NOW 목표로 대신 간다 (막힌 walk 와 같은 방식)
                # 피드백(game3): 3F 에선 공략 문장의 예시 'go_to VictoryRoad_2F' 로 내려가고, 2F 에선 바위 밀기가 3F 로
                # 올려 보내 사다리만 오르내림 -> 챔피언로드에선 바위/훈련 계획을 먼저
                road = self._victory_road_hook() if str(st.map_name).startswith("VictoryRoad_") else ""
                if road:
                    return f"(nothing to learn, so went on with the Victory Road plan) {road} ({why})"
                guided = self._guided_now()
                if guided:
                    # 피드백(game1 STUCK): 앞의 긴 'nothing to learn (가방 목록...)' 때문에 피드백 120자에 go_to 결과가 안 보임
                    # -> 결과를 앞에, 이유를 뒤에
                    return f"Nothing to learn, so went to {guided} as the plan says: " + self.do_go_to(guided) + f" ({why})"
                # 피드백(game4 STUCK): 챔피언로드 1F 에서 'learn forget STRENGTH' 54번. 사다리는 퍼즐 뒤라 경로가 없어
                # 공략 목표를 못 찾음 -> 바위 밀기를 대신 돌린다
                road = self._victory_road_hook()
                if road:
                    return "(nothing to learn: STRENGTH is already known, so went on pushing the boulders) " + road
                raise ValueError(f"nothing to learn [{getattr(self, '_guided_dbg', '')}] " + why[len("nothing to learn"):]
                                 + ". Only HM01 CUT can be taught with this tool.")
            # 피드백(game1): 상대가 쓰러진 뒤 'learn forget SYNTHESIS' 만 6번 -> 오류 대신 대사를 넘긴다
            if st.in_battle and (down := self._foe_down(st)):
                return "(no Pokemon is waiting to learn a move) " + down
            if st.in_battle and st.battle_player and st.battle_enemy:
                # 피드백(game3 STUCK, 시바 방): GRAVELER 로 바뀐 뒤 'learn forget MUD SPORT' 만 6번 -> 배울 게 없으면 최선 기술로 싸운다
                from .advisor import _move_scores, types_of
                scores = _move_scores(st.battle_player, types_of(st.battle_enemy), st.battle_enemy)
                usable = [x for x in scores if x[0] > 0]
                if usable:
                    best = max(usable)[2]
                    return f"(no Pokemon is waiting to learn a move, so fought with the best move {best}) " + self.do_fight(best)
            raise ValueError("no Pokemon is waiting to learn a new move right now. Press A to read the text.")
        new = MOVES[mid][0]
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        want = simple(forget)
        if want in ("NONE", "NO", "KEEP", "SKIP"):
            choice = None
        elif want in ("BEST", "AUTO", "YES", ""):
            choice = _forget_choice(mon, mid, next_gym(st))
        else:
            slot = next((i for i, mv in enumerate(mon.moves) if simple(mv.name) == want), None)
            if slot is None:
                names = ", ".join(mv.name for mv in mon.moves)
                raise ValueError(f"'{forget}' is not one of {mon.species}'s moves ({names}). Use one of them, "
                                 "BEST (let the advice choose) or NONE (do not learn).")
            choice = (mon.moves[slot].name, slot)
        if choice is None:
            # pret battle_script_commands.c Cmd_yesnoboxlearnmove / Cmd_yesnoboxstoplearningmove: 두 질문 모두 커서가
            # YES 에서 시작하고 B = NO 라 서로를 부른다. 피드백(game4): 예전 'DOWN, A, A, A' 는 다음 질문의 글이 찍히는
            # 동안 A 가 묻혀 'Delete?' <-> 'Stop?' 를 오가며 SYNTHESIS 에서 6번 반복. B(=NO) 다음 충분히 기다려 A(=YES):
            # 'Delete?' 에서 시작하면 'Stop? YES' 로 끝, 'Delete?' 에 YES 가 눌려 기술 고르는 화면이 열리면 B 로 닫고
            # (= 고르지 않음 -> 'Stop?') A
            cb = self.mem.u32(G_MAIN_CB2)
            self.bridge.press("B", hold=6, wait=150)
            self.bridge.press("A", hold=6, wait=150)
            if self.mem.u32(G_MAIN_CB2) != cb:
                self.bridge.press("B", hold=6, wait=180)
                self.bridge.press("A", hold=6, wait=150)
            return f"{mon.species} did not learn {new} (its current moves are better). Press A to continue."
        name, slot = choice
        self.bridge.press("A", hold=6, wait=90)          # YES -> 기술 고르는 화면
        for _ in range(slot):
            self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        for _ in range(3):                               # '1, 2, and... Poof!' 글
            self.bridge.press("A", hold=6, wait=40)
        after = self.mem.state()
        mons = ([after.battle_player] if after.battle_player else []) + list(after.party)
        if any(m.species_id == mon.species_id and mid in {mv.id for mv in m.moves} for m in mons):
            return f"{mon.species} forgot {name} and learned {new}."
        return (f"Tried to make {mon.species} forget {name} for {new}, but it is not confirmed yet. If the move "
                "list is still open press B; press A to read the text.")

    # pret shop.c sShopData (fr.sym 0x02039934): +0x0C selectedRow, +0x0E scrollOffset (u16)
    SHOP_ROW = 0x02039940

    def _shop_row(self):
        try:
            v = self.mem.u32(self.SHOP_ROW)
            return (v & 0xFFFF) + (v >> 16)
        except Exception:
            return None

    def _shop_cursor_to(self, index: int) -> bool:
        """상점 BUY 목록 커서를 index 칸으로. 메모리의 실제 커서를 읽으며 누른다 (못 읽으면 예전처럼 맨 위에서 세기)"""
        row = self._shop_row()
        if row is None:
            for _ in range(10):                          # 목록 맨 위 (끝에서 돌지 않음, 상점 목록은 9개 이하)
                self.bridge.press("UP", hold=4, wait=6)
            for _ in range(index):
                self.bridge.press("DOWN", hold=4, wait=8)
            return True
        for _ in range(40):
            row = self._shop_row()
            if row == index:
                self.bridge.wait(10)
                return self._shop_row() == index
            self.bridge.press("DOWN" if row < index else "UP", hold=4, wait=12)
        return self._shop_row() == index

    def _open_buy_list(self) -> None:
        """점원 메뉴에서 BUY 를 고르고 목록 화면(gMain.callback2 가 바뀜)이 열릴 때까지 기다린다.
        pret shop.c: BUY -> 화면이 어두워진 뒤 SetMainCallback2(CB2_InitBuyMenu). 안 바뀌었으면 A 가 글에 묻힌 것"""
        try:
            cb = self.mem.u32(G_MAIN_CB2)
        except Exception:
            cb = None
        self.bridge.wait(90 if cb is not None else 60)   # 'May I help you?' 글이 다 나오고 메뉴가 뜰 때까지
        self.bridge.press("A", hold=6, wait=60)          # BUY
        ow = getattr(self.mem, "overworld_cb2", None)
        if cb is None or not isinstance(ow, int) or cb != ow:
            return                                       # 필드 화면 값을 모르면 예전처럼 A 한 번만
        for _ in range(3):
            self.bridge.wait(40)
            try:
                if self.mem.u32(G_MAIN_CB2) != cb:
                    self.bridge.wait(30)                 # 목록이 밝아질 때까지 (페이드 중 입력은 버려짐)
                    return
            except Exception:
                return
            self.bridge.press("A", hold=6, wait=40)      # 아직 필드 화면: 글을 넘기고 BUY

    def do_buy(self, quantity: int, item: str = "") -> str:
        # 피드백(game1): 석영고원에서 돈이 $5540 -> $160 이 됐는데 'last league shop' 기록이 없음 (모델이 buy 를 직접 씀)
        # -> 석영고원 상점은 누가 불렀든 결과를 피드백에 남긴다
        try:
            out = self._do_buy(quantity, item)
        except Exception as e:
            out = f"failed: {e}"
            raise
        finally:
            if str(getattr(self.mem.state(), "map_name", "")) in ("IndigoPlateau_PokemonCenter_1F", "SaffronCity_Mart"):
                self._shop_log = f"{quantity} {item} -> {out}"[:160]
        return out

    def _do_buy(self, quantity: int, item: str = "") -> str:
        from .advisor import BALLS, MART_CLERK, MART_ITEMS, PRICES, bag_count
        st = self.mem.state()
        if st.in_battle or not (st.map_name.endswith("_Mart") or st.map_name in MART_ITEMS):
            raise ValueError("buy works inside a Poke Mart (a map ending in _Mart). go_to the town's Mart first.")
        stock = MART_ITEMS.get(st.map_name, ["POKE BALL"])
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        want = simple(item) if item else ""
        if not want:
            # 피드백(게임4): 안내가 SUPER POTION 을 사라고 했는데 모델이 item 을 빼먹어 ULTRA BALL 을 골랐다.
            # item 이 없으면 안내의 회복약 계획을 먼저 따른다
            from . import guide
            _i, stage = guide.current(st)
            line = guide.now_line(stage.key, st) if stage else ""
            plan = None
            if stage and stage.key == "league" and st.map_name in guide.LEAGUE_MARTS:
                # 피드백(game2): 노랑시티 상점에서 item 없이 buy -> 사천왕 계획 대신 가장 싼 공 (GREAT BALL 2개) 을 삼
                plan = guide.league_shop(st, st.map_name)
                if plan is None:
                    raise ValueError("nothing more to buy for the Elite Four here (not enough money). Leave the Mart.")
            if plan is None and "buy with item" in line:
                plan = guide._potion_plan(st, st.map_name)
            if plan:
                want, quantity = simple(plan[0]), plan[1]
        if not want or want in ("BALL", "BALLS", "POKEBALLS"):
            # 피드백: 연분홍 상점 목록 맨 위는 ULTRA BALL (1200). 공은 이 상점에서 가장 싼 공으로
            name = next((n for n in stock if n in BALLS), stock[0])
        else:
            name = next((n for n in stock if simple(n) == want or simple(n) == want.rstrip("S")), None)
            if name is None:
                raise ValueError(f"this Mart does not sell '{item}'. It sells: {', '.join(stock)}.")
        index = stock.index(name)
        price = PRICES.get(name, 200)
        if st.money < price:
            raise ValueError(f"you have only ${st.money}: a {name} costs {price}. Win trainer battles first.")
        quantity = max(1, min(int(quantity or 5), st.money // price, 20))
        before = bag_count(st, (name,))
        out = self.do_go_to(MART_CLERK.get(st.map_name, "shop clerk"))   # 점원에게 가서 A -> BUY / SELL / SEE YA
        if "pressed A" not in out:
            return "buy: could not reach the shop clerk: " + out
        ok = False
        for attempt in range(2):
            if attempt:
                # 피드백(game1, 노랑시티): 'cursor did not reach HYPER POTION (row 0)' 가 두 번. BUY 의 A 가
                # 'May I help you?' 글에 묻히면 목록이 안 열리고 DOWN 은 BUY/SELL/SEE YA 커서만 움직인다
                # (row 는 지난번 값 0 그대로). 닫고 점원에게 한 번 더 말 건다
                for _ in range(4):
                    self.bridge.press("B", hold=6, wait=40)
                self._back_out()
                out = self.do_go_to(MART_CLERK.get(st.map_name, "shop clerk"))
                if "pressed A" not in out:
                    break
            self._open_buy_list()
            if self._shop_cursor_to(index):
                ok = True
                break
        if not ok:
            # 피드백(game4, 석영고원): REVIVE (4번째) 를 사려다 커서가 안 움직여 ULTRA BALL 2개 ($2400) 를 삼.
            # 목록이 페이드 인 중이면 입력을 버린다 (pret shop.c Task_BuyMenu: !gPaletteFade.active 일 때만).
            # 커서를 못 맞추면 사지 않고 닫는다
            for _ in range(4):
                self.bridge.press("B", hold=6, wait=40)
            self._back_out()
            fails = self.__dict__.setdefault("_buy_fails", {})
            fails[st.map_name] = fails.get(st.map_name, 0) + 1
            if fails[st.map_name] >= 3:
                from . import guide
                guide.MART_GAVE_UP.add(st.map_name)
            return f"buy: the shop list cursor did not reach {name} (row {self._shop_row()}), so nothing was bought."
        # 피드백(game1, 석영고원): REVIVE 3개를 사려다 1개만 삼. 'REVIVE? Certainly. How many would you like?' 가
        # 다 찍혀야 개수 창이 뜨고 (pret shop.c BuyMenuDisplayMessage -> Task_BuyHowManyDialogueInit), 그 전의 UP 은
        # 버려진다. 글 속도 보통이면 한 글자 4프레임이라 60프레임으론 모자람 -> 충분히 기다린다
        self.bridge.press("A", hold=6, wait=200)         # 'How many?' (1 부터)
        for _ in range(quantity - 1):
            self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=200)         # 'That will be $X. OK?' 가 다 찍히고 YES/NO 가 뜰 때까지
        self.bridge.press("A", hold=6, wait=60)          # YES
        for _ in range(2):                               # 'Here you go!' (+ 10개면 프리미어볼 글)
            self.bridge.press("A", hold=6, wait=40)
        self._back_out()
        after = self.mem.state()
        got = bag_count(after, (name,)) - before
        if got > 0:
            return f"Bought {got} {name.title()}s (${st.money} -> ${after.money}). Now leave the Mart."
        # 피드백(game3): 노랑시티 상점에서 HYPER POTION 'buy' 가 6번 연속 실패 (원인 미확인). 진단값을 남기고,
        # 같은 상점에서 두 번 실패하면 더 사지 말고 상점을 나간다 (안내가 계속 'buy' 를 시켜도 멈추지 않게)
        fails = getattr(self, "_buy_fails", {})
        self._buy_fails = fails
        fails[st.map_name] = fails.get(st.map_name, 0) + 1
        diag = f"(money ${st.money} -> ${after.money}, tried {quantity} x ${price}, list index {index})"
        if fails[st.map_name] >= 2:
            from . import guide
            guide.MART_GAVE_UP.add(st.map_name)
            town = st.map_name.split("_")[0]
            return (f"buy: no {name} was added again {diag}, so gave up buying here and left: "
                    + self.do_go_to(town))
        return (f"buy: no {name} was added {diag}. The clerk may not sell it yet (Poke Balls need the Pokedex "
                "first), or the menu went differently. Press B to close menus.")

    # B 와 A 를 번갈아 (A 두 번 연속은 없음). pret party_menu.c: 'Delete a move?' 와 'Stop learning X?' 는 둘 다 B = NO
    # 라 서로를 다시 부른다 -> B 만 누르면 영원히 못 나옴. B 다음 A 면 어느 쪽에서 시작해도 'Stop learning? YES' 로 끝난다
    ESCAPE_KEYS = ("B", "A", "B", "A", "B", "B", "B", "A", "B", "B", "B", "B")

    def _escape_menus(self) -> bool:
        """피드백(game1): 13번 목표 중 STRENGTH 가르치기가 실패한 뒤 파티 메뉴의 YES/NO 가 열린 채 남아 8번도로 (8,10)
        에서 'LEFT 칸이 비었는데 못 감' 만 반복. 필드 화면(gMain.callback2, 걸어졌을 때 기억)이 아니면 빠져나온다"""
        ow = getattr(self.mem, "overworld_cb2", None)
        if not isinstance(ow, int):
            # 피드백(game1, 89d1fac): 갇힌 뒤 새 버전이 떠서 한 칸도 못 걸음 -> 필드 화면 값을 모름. 그때는 키마다
            # 몸 돌리기로 필드인지 확인한다 (메뉴 안의 UP/DOWN 은 커서만 움직이고, 다음 키는 늘 B 라 해가 없음)
            if self._probe_overworld():
                return False
            for key in self.ESCAPE_KEYS:
                self.bridge.press(key, hold=6, wait=40)
                if self._probe_overworld():
                    for _ in range(2):
                        self.bridge.press("B", hold=6, wait=24)
                    return True
            return False
        try:
            if self.mem.u32(G_MAIN_CB2) == ow:
                return False
            for key in self.ESCAPE_KEYS:
                self.bridge.press(key, hold=6, wait=40)
                if self.mem.u32(G_MAIN_CB2) == ow:
                    for _ in range(2):
                        self.bridge.press("B", hold=6, wait=24)   # 다시 열린 START 메뉴 / 남은 글상자
                    return True
        except Exception:
            return False
        return False

    def _probe_overworld(self) -> bool:
        """지금 보지 않는 방향을 살짝 누른다: 몸이 돌면(또는 한 칸 가면) 필드 화면 -> 그 callback2 를 기억"""
        try:
            facing = self.mem.player_facing()
            if not facing:
                return False
            d = "DOWN" if facing == "UP" else "UP"
            before = self._position()
            self.bridge.press(d, hold=3, wait=8)
            if self.mem.player_facing() == d or self._position() != before:
                self.mem.overworld_cb2 = self.mem.u32(G_MAIN_CB2)
                return True
        except Exception:
            pass
        return False

    def _blocked_by_text(self, direction: str) -> bool:
        """못 움직였는데 벽 때문이 아닌 경우: 몸이 안 돌았거나(대화창), 지도상 그 칸이 비어 있는데도 못 감.
        피드백: 상록숲 (6,22) 트레이너 옆에서 이미 UP 을 보고 있어서 몸 돌림으로는 대화창을 못 알아챔 ->
        'UP 0' 을 벽으로 기록하고 40번 반복."""
        return self._input_ignored(direction) or self._free_ahead(direction)

    def _free_ahead(self, direction: str) -> bool:
        try:
            st = self.mem.state()
            reach = getattr(self.mem, "reach", None)
            if not reach or getattr(self.mem, "reach_from", None) != (st.x, st.y) or st.in_battle:
                return False
            dx, dy = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}[direction]
            return reach.get((st.x + dx, st.y + dy)) == [direction]
        except Exception:
            return False

    def _input_ignored(self, direction: str) -> bool:
        """막혔을 때 벽이면 그쪽으로 몸은 돌아간다. 몸도 안 돌았으면 대화창/컷신이 입력을 막고 있는 것."""
        try:
            facing = self.mem.player_facing()
        except Exception:
            return False
        return bool(facing) and facing != direction

    def do_update_notes(self, notes: str) -> str:
        try:
            self.notes_path.write_text(notes, encoding="utf-8")
        except OSError as e:          # 다른 프로그램이 파일을 잡고 있어도 AI 가 멈추지 않게
            return f"Notes not saved this time ({type(e).__name__}); try again later."
        return "Notes saved."

    # ---- 포켓몬센터 PC: 서핑 포켓몬을 박스에서 꺼낸다 (사용자 승인) ------------------------------------------------
    # 피드백(game3): 파티 6마리 중 SURF 를 배울 포켓몬이 없어 무인발전소/홍련섬에 못 감. 실프 7층 LAPRAS 는 파티가
    # 꽉 차 PC 로 갔다. pret: pc.inc (booted up -> Which PC? -> someone's PC -> Storage opened), pss_menu.c
    # (WITHDRAW, DEPOSIT, MOVE, ITEMS, SEE YA; 처음 커서 = 지난번 고른 것), pss_data.c (맡기기: 파티 칸 0 부터 DOWN,
    # 메뉴 첫 줄 STORE / 꺼내기: 박스 칸 0 부터 6열, 메뉴 첫 줄 WITHDRAW, 제목에서 LEFT/RIGHT = 박스 넘김, DOWN = 칸 2),
    # pss_tasks.c (B -> 'Continue Box operations?' YES/NO, B = 나가기)
    PC_SPOT = (11, 2)            # LAYOUT_POKEMON_CENTER_1F: PC (11,1) (MB_PC 0x83) 바로 아래에서 위를 보고 A
    PC_TRIES = 2

    def _needs_surfer(self, st) -> bool:
        if not st.party or st.in_battle:
            return False
        # HM03 이 가방에 있는지는 보지 않는다 (피드백: game3 이 센터에서 PC 를 한 번도 안 쓰고 간호사만 반복 -
        # 조용히 건너뛸 조건을 줄이고, 꺼낸 뒤 가르치기가 안 되면 그 이유를 결과로 남긴다)
        return not any(m.species_id in self.SURF_SPECIES or any(mv.id == self.SURF_ID for mv in m.moves)
                       for m in st.party)

    PC_RETRY_AFTER = 1200   # 3번 실패 뒤 20분 지나면 다시 시도

    LEGENDS = (145, 144, 146, 150)    # ZAPDOS, ARTICUNO, MOLTRES, MEWTWO

    def _legend_hook(self, st) -> str:
        """사용자 피드백: game3 이 썬더를 잡았는데 파티가 꽉 차 PC 로 가서 엔트리에 없음 (Lv50 이 놀고 있음).
        센터 안에서 PC 박스에 전설 포켓몬이 있고 파티에 없으면 가장 약한 포켓몬과 바꾼다. 없으면 10분 동안 다시 안 본다"""
        if time.time() < getattr(self, "_legend_quiet_until", 0) or getattr(self, "_legend_fails", 0) >= 2:
            return ""
        if len(st.party) >= 6 and self._deposit_slot(st) is None:
            return ""
        try:
            _cur, mons = self.mem.read_boxes()
        except Exception:
            self._legend_quiet_until = time.time() + 600
            return ""
        have = {m.species_id for m in st.party}
        pick = next(((b, i, sp) for want in self.LEGENDS for b, i, sp in mons if sp == want and sp not in have), None)
        if pick is None:
            self._legend_quiet_until = time.time() + 600
            return ""
        name = self.mem.species_name(pick[2])
        out = self.do_pc_swap(pick)
        if any(m.species_id == pick[2] for m in self.mem.state().party):
            return f"(Took {name} out of the PC box into the party: it is much stronger than the others.) " + out
        self._legend_fails = getattr(self, "_legend_fails", 0) + 1
        return f"(PC: tried to take {name} out of the box, but it did not work: {out.strip('() ')}) "

    def _pc_hook(self, st) -> str:
        """센터 안이고 파티에 서핑 포켓몬이 없으면 PC 에서 꺼낸다. 피드백(사용자): game3 이 센터에서 무한 반복 ->
        실패 이유를 행동 결과로 남기고 (피드백 표에 보임), 3번 실패하면 공략이 센터로 보내지 않게 한다"""
        from . import guide
        try:
            if guide.PC_GAVE_UP and time.time() - getattr(self, "_pc_gave_up_at", 0) > self.PC_RETRY_AFTER:
                guide.PC_GAVE_UP, self._pc_fails = False, 0          # 포기는 영원하지 않게: 시간이 지나면 다시 시도
            if (not getattr(st, "in_battle", True) and str(getattr(st, "map_name", "")).endswith("_PokemonCenter_1F")
                    and not self._needs_surfer(st)):
                return self._legend_hook(st)
            if (getattr(st, "in_battle", True) or not str(getattr(st, "map_name", "")).endswith("_PokemonCenter_1F")
                    or not self._needs_surfer(st) or guide.PC_GAVE_UP or not guide._s(st, "lapras")):
                # 피드백(game1/game2): 아직 LAPRAS 를 안 받았는데 센터마다 PC 를 열어 행동을 버림 -> 받은 뒤에만
                return ""
            self._pc_fails = getattr(self, "_pc_fails", 0)
            try:
                cur, mons = self.mem.read_boxes()
            except Exception as e:
                cur, mons, why = 0, [], f"could not read the PC boxes ({type(e).__name__})"
            else:
                why = ""
            pick = next(((b, i, sp) for b, i, sp in mons if sp in self.SURF_SPECIES), None)
            if pick is None:
                why = why or (f"no Pokemon that can SURF is in the PC boxes ({len(mons)} Pokemon in the boxes, "
                              f"box {cur + 1} open)")
                out = ""
            else:
                out = self.do_pc_swap(pick)
                if any(m.species_id == pick[2] for m in self.mem.state().party):
                    self._pc_fails = 0
                    return out
                why = out.strip("() ") or "the PC menus did not go as expected"
            self._pc_fails += 1
            guide.PC_WHY = why
            if self._pc_fails >= 3:
                guide.PC_GAVE_UP, self._pc_gave_up_at = True, time.time()
                return f"(PC: {why}. Gave up on the PC after 3 tries; follow the plan.) "
            return f"(PC try {self._pc_fails}/3: {why}.) "
        except Exception as e:
            return f"(PC error: {type(e).__name__}: {e}) "

    def _deposit_slot(self, st):
        """맡길 포켓몬: HM 기술이 없고 가장 레벨이 낮은 포켓몬 (가장 센 포켓몬은 빼고). 같으면 뒤쪽"""
        top = max(m.level for m in st.party)
        cands = [(m.level, -i, i) for i, m in enumerate(st.party)
                 if not any(mv.id in self.HM_MOVE_IDS for mv in m.moves) and m.level < top]
        return min(cands)[2] if cands else None

    def do_pc_swap(self, pick) -> str:
        st = self.mem.state()
        box, pos, species = pick
        press = lambda b, w, h=6: self.bridge.press(b, hold=h, wait=w)
        name = self.mem.species_name(species)
        need_room = len(st.party) >= 6
        drop = self._deposit_slot(st) if need_room else None
        if need_room and drop is None:
            return "(no Pokemon can be left in the PC: every one knows an HM move)"
        # 1. PC 앞 (11,2) 까지 걷고 위를 본다. 센터 안 사람이 좌우로 걸어 다녀 길을 막으면 다시 길을 찾는다
        for _attempt in range(4):
            if tuple(self._position()[2:]) == self.PC_SPOT:
                break
            if _attempt:
                st = self.mem.state()
            path = (getattr(self.mem, "reach", {}) or {}).get(self.PC_SPOT)
            if path is None:
                if _attempt:
                    self.bridge.wait(60)
                    continue
                return f"(no path to the PC spot x=11, y=2 from x={st.x}, y={st.y})"
            runs = []
            for d in path:
                if runs and runs[-1][0] == d:
                    runs[-1][1] += 1
                else:
                    runs.append([d, 1])
            for d, n in runs:
                if "moved 0/" in str(self.do_walk(d, n)):
                    break
        if tuple(self._position()[2:]) != self.PC_SPOT:
            return f"(walked toward the PC but stopped at {tuple(self._position()[2:])})"
        press("UP", 12, 3)
        ow = self.mem.u32(G_MAIN_CB2)
        self.mem.overworld_cb2 = ow
        # 2. 'booted up the PC.' -> 'Which PC?' (SOMEONE'S PC) -> 'Accessed someone's PC.' -> 'Storage System opened.'
        # 글이 다 나오기 전에 A 를 누르면 글만 빨리 끝나고 다음으로 안 넘어가 한 칸씩 밀린다 (피드백 game3: 'storage menu
        # did not open'). 글자 속도 보통이면 'POKéMON Storage System opened.' 가 130 프레임쯤 -> 넉넉히 기다린다
        for _ in range(4):
            press("A", 260)
        # PC 를 새로 켜면 저장 메뉴 커서는 항상 WITHDRAW (pss_menu.c ShowPokemonStorageSystemPC: tSelectedOption = 0).
        # 박스에서 돌아올 때만 방금 고른 메뉴에 커서가 있다. 예전엔 지난번 값을 기억해 두 번째 시도부터 메뉴가 어긋났다
        option = 0

        def enter(want: int) -> bool:
            nonlocal option
            for _ in range((option - want) % 5):
                press("UP", 20)
            press("A", 180)
            option = want
            return self.mem.u32(G_MAIN_CB2) != ow

        def leave_box():
            press("B", 60)                                # 'Continue Box operations?'
            press("B", 180)                               # NO -> 저장 메뉴로

        log = []
        if drop is not None:
            dropped = st.party[drop]
            if not enter(1):                              # DEPOSIT
                self._escape_menus()
                return "(tried the PC to get a Pokemon that can SURF, but the storage menu did not open)"
            self.bridge.wait(60)
            for _ in range(drop):
                press("DOWN", 14)
            press("A", 40)                                # STORE / SUMMARY / MARK / RELEASE / CANCEL
            press("A", 90)                                # STORE -> 'Deposit in which BOX?'
            press("A", 150)                               # 지금 박스
            leave_box()
            log.append(f"put {dropped.species} Lv{dropped.level} in the PC box")
            cur, mons = self.mem.read_boxes()
            again = next(((b, i, sp) for b, i, sp in mons if sp == species), None)
            if again:
                box, pos = again[0], again[1]
        if not enter(0):                                  # WITHDRAW
            self._escape_menus()
            return f"(PC: {', '.join(log) or 'nothing done'}; the box did not open to take out {name})"
        self.bridge.wait(60)
        cur, _ = self.mem.read_boxes()
        start = 0
        if cur != box:
            press("UP", 20)                               # 칸 0 -> 박스 제목
            for _ in range(14):                           # 한 번에 한 박스씩 넘기고 메모리로 확인
                cur, _ = self.mem.read_boxes()
                if cur == box:
                    break
                press("RIGHT" if (box - cur) % 14 <= 7 else "LEFT", 70, 4)
            press("DOWN", 20)                             # 제목 -> 칸 2
            start = 2
        for _ in range(pos // 6):
            press("DOWN", 14)
        col = pos % 6 - start % 6
        for _ in range(abs(col)):
            press("RIGHT" if col > 0 else "LEFT", 14)
        press("A", 40)                                    # WITHDRAW / SUMMARY / MARK / RELEASE / CANCEL
        press("A", 150)                                   # WITHDRAW
        leave_box()
        press("B", 90)                                    # 저장 메뉴 -> 'Which PC?'
        press("B", 90)                                    # PC 끄기
        for _ in range(2):
            press("B", 30)
        self._escape_menus()
        after = self.mem.state()
        if any(m.species_id == species for m in after.party):
            log.append(f"took {name} out of the box")
            out = f"(At the PC: {', '.join(log)}.) "
            if not any(mv.id == self.SURF_ID for m in after.party for mv in m.moves):
                try:
                    out += self.do_teach_hm("SURF", name)
                except Exception as e:
                    out += f"Teach SURF with the learn tool next ({e})."
            return out
        return f"(PC: {', '.join(log) or 'nothing done'}; {name} is not in the party yet, will try again.)"

    def _mansion_statue_target(self, target: str) -> str:
        """피드백(game4): 저택 B1F 에서 공략은 '(24,29) 석상' 인데 가까운 (27,5) 만 눌러 켰다 껐다 30번.
        저택에서 다른 석상을 고르면 공략의 석상으로 바꿔 간다 (석상마다 하는 일이 달라 엉뚱한 것은 길을 다시 막는다)"""
        if "sign or machine at" not in target.lower():
            return target
        try:
            st = self.mem.state()
            if not (str(st.map_name).startswith("PokemonMansion") or st.map_name == "CinnabarIsland_Gym"):
                return target
            from .guide import goal_text
            now = next((ln for ln in goal_text(st).splitlines() if ln.startswith("RIGHT NOW")), "")
        except Exception:
            return target
        m = re.search(r"go_to (sign or machine at x=\d+, y=\d+)", now)
        if m and m.group(1).lower() != target.strip().lower():
            return m.group(1)
        return target

    def _cinnabar_quiz(self, target: str) -> str:
        """피드백(game3/4): 홍련 체육관에서 퀴즈 기계에 말을 건 뒤 규칙 글 5장 + YES/NO 를 못 넘김.
        pret CinnabarIsland_Gym: 규칙 msgbox 5장 -> 질문 MSGBOX_YESNO (커서 YES) -> 맞으면 문이 열리고 FLAG_CINNABAR_GYM_QUIZ_n,
        틀리면 트레이너 배틀 (그 뒤에도 문이 열림). 느린 글자 속도에서도 한 장이 다 나오게 기다린다"""
        st0 = self.mem.state()
        if st0.map_name != "CinnabarIsland_Gym" or st0.in_battle:
            return ""
        m = re.search(r"x=(\d+), y=(\d+)", target)
        if not m:
            return ""
        from .guide import CINNABAR_QUIZ
        x, y = int(m.group(1)), int(m.group(2))
        idx = next((i for i, ((qx, qy), _a) in enumerate(CINNABAR_QUIZ) if qy == y and x in (qx, qx + 1)), None)
        if idx is None:
            return ""
        ans = CINNABAR_QUIZ[idx][1]
        done = lambda: bool(((self.mem.state().puzzle or {}).get("quiz") or [False] * 6)[idx])
        if done():
            return ""
        self.bridge.wait(400)
        for _ in range(5):                                  # 규칙 글 5장
            self.bridge.press("A", hold=6, wait=400)
        if ans == "NO":
            self.bridge.press("DOWN", hold=4, wait=30)
        self.bridge.press("A", hold=6, wait=300)
        for _ in range(4):                                  # 'Correct! Go on through.' 등 닫기 (B 는 다시 말을 걸지 않음)
            st = self.mem.state()
            if st.in_battle or done():
                break
            self.bridge.press("B", hold=6, wait=150)
        st = self.mem.state()
        if st.in_battle:
            return f" Answered {ans} to quiz {idx + 1}: it was judged wrong, a trainer battle started (the door opens after it)."
        return (f" Answered {ans} to quiz {idx + 1}: the door opened." if done()
                else f" Tried to answer {ans} to quiz {idx + 1}, but the door did not open yet.")

    # (맵, 사람 좌표) -> 받으면 켜지는 story 플래그
    GIFT_MONS = {("SilphCo_7F", 0, 7): ("lapras", "LAPRAS")}

    def _gift_mon_text(self, target: str) -> str:
        """선물 포켓몬: pret SilphCo_7F LaprasGuy 는 givemon 뒤 'Give a nickname?' YES/NO (기본 YES) 를 묻고 마지막에야
        FLAG_GOT_LAPRAS_FROM_SILPH 를 켠다. 피드백(game1): A 만 눌러 이름 짓는 화면에 들어가 (0,8) 에서 go_to 3번+.
        B 는 글을 넘기고 YES/NO 에는 NO 로 답한다. 이미 이름 화면이면 START (OK 로) -> A 로 기본 이름으로 끝낸다"""
        m = re.search(r"x=(\d+), y=(\d+)", target)
        xy = (int(m.group(1)), int(m.group(2))) if m else None
        if xy is None or not any(k[1:] == xy for k in self.GIFT_MONS):
            return ""
        st = self.mem.state()
        gift = self.GIFT_MONS.get((st.map_name, *xy))
        if not gift or st.story.get(gift[0]):
            return ""
        flag, name = gift
        got = lambda: bool(self.mem.state().story.get(flag))
        for i in range(14):
            if i == 8:
                self.bridge.press("START", hold=6, wait=30)   # 이름 화면: 커서를 OK 로
                self.bridge.press("A", hold=6, wait=90)
                continue
            self.bridge.wait(40)
            if got():
                break
            self.bridge.press("B", hold=6, wait=40)
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=30)
        if got():
            return f" Got {name} (answered NO to the nickname question); it is in your party or the PC."
        return f" Pressed B through the text, but {name} is not confirmed yet: press A on him again."

    def _mansion_switch_yes(self) -> str:
        """피드백(game3/4): 저택 석상 앞에서 go_to 만 반복 - A 한 번이면 'A secret switch! Press it?' YES/NO 가 뜨고,
        다음 go_to 의 방향키가 커서를 NO 로 옮겨 매번 '안 누름'. 글이 다 나오면 YES(기본 커서) 를 A 로 고르고,
        'Who wouldn't?' 는 B 로 닫는다 (A 를 또 누르면 석상에 다시 말을 걸어 스위치가 되돌아감)"""
        st0 = self.mem.state()
        if not str(st0.map_name).startswith("PokemonMansion") or st0.in_battle:
            return ""
        # 피드백(game4): game3 은 됐는데 game4 는 '안 바뀜' 반복 - 게임마다 글자 속도 설정이 달라, 느린 글은 120 프레임에
        # 다 안 나옴 -> A 는 글만 빨리 끝내고 뒤이은 B 가 YES/NO 에서 NO 를 고름. 느림 (8 프레임/글자) 기준으로 기다린다.
        # 스위치 깃발은 'Who wouldn't?' 를 닫은 뒤에 바뀐다 -> B 로 닫고 (A 는 석상에 다시 말을 걺) 바뀔 때까지 확인
        # 피드백(game4): 위 방법도 '안 바뀜' 반복 -> 대화가 어느 단계에 있든 통하게, A 를 한 번씩 누르고 깃발을 확인한다.
        # (글 넘기기 -> YES -> 'Who wouldn't?' 닫기 순서. 깃발이 바뀌는 즉시 멈춰 석상에 다시 말을 걸지 않는다)
        before = bool((st0.puzzle or {}).get("switch"))
        self.bridge.wait(300)
        after, presses = before, 0
        for presses in range(1, 7):
            self.bridge.press("A", hold=6, wait=250)
            after = bool((self.mem.state().puzzle or {}).get("switch"))
            if after != before:
                break
        self.bridge.press("B", hold=6, wait=60)
        return (f" Answered YES: the secret switch is now {'ON' if after else 'OFF'} (walls changed, A x{presses})."
                if after != before else f" Tried to answer YES (A x{presses}), but the switch did not change.")

    def execute(self, name: str, args: dict) -> str:
        self.set_doing(self.describe(name, args))
        last = getattr(self, "_last_state", None)
        if last is not None and name not in ("fight", "catch", "run_away", "switch", "heal", "learn"):
            self._last_state = None
            pc = self._pc_hook(last)
            if pc:
                return pc
        if name == "press_buttons":
            buttons = args.get("buttons")
            if not isinstance(buttons, list) or not all(b in BUTTONS for b in buttons):
                raise ValueError("buttons must be a list of valid button names")
            stuck = self._press_idle_redirect(buttons)
            if stuck:
                return stuck
            return self.do_press(buttons)
        if name == "walk":
            if args.get("direction") not in DIRECTIONS or not isinstance(args.get("steps"), int):
                raise ValueError("walk needs direction (UP/DOWN/LEFT/RIGHT) and integer steps")
            st = self.mem.state()
            back = self.BACK_DOORS.get((st.map_name, st.x, st.y, args["direction"]))
            if back and self._find_route(back)[1] is not None:
                # 피드백(game1/2): 블루시티 경찰 집 뒷문 (31,8) 에서 'walk DOWN' -> 다시 집 안 -> 'go_to CeruleanCity' 왕복
                return (f"(walking {args['direction']} here goes back through the door you just came out of, so "
                        f"went to {back} as the plan says) " + self.do_go_to(back))
            redirect = (self._victory_road_hook() or self._walk_out_wrong_door(st)
                        or self._walk_into_exit_off_plan(st, args["direction"], args["steps"]))
            if redirect:
                return redirect
            out = self.do_walk(args["direction"], args["steps"])
            if " moved 0/" in out:
                # 피드백(game3): 6번도로 (19,29) 에서 막힌 'walk DOWN 9' 만 6번+ (공략은 go_to SOUTH, 경로도 있음).
                # 같은 자리에서 같은 방향이 두 번 막히면 공략의 RIGHT NOW 가 짚은 목표로 대신 간다
                here = (self._position(), args["direction"])
                if getattr(self, "_walk_blocked", None) == here:
                    guided = self._guided_now()
                    if guided:
                        self._walk_blocked = None
                        return (f"(walking {args['direction']} is blocked here, so went to {guided} as the plan "
                                f"says) " + self.do_go_to(guided))
                self._walk_blocked = here
            else:
                self._walk_blocked = None
            return out
        if name == "go_to":
            if not isinstance(args.get("target"), str) or not args["target"].strip():
                raise ValueError("go_to needs a target name from the Nearby list")
            if self.mem.state().in_battle:  # 피드백: 배틀 중 'go to PalletTown' -> 방향키가 배틀 메뉴 커서만 움직임
                raise ValueError("you are in a BATTLE: go_to does not work here. Use fight (move BEST) or, in a "
                                 "wild battle, run_away")
            # 피드백(4게임): 챔피언로드 안에선 바위 퍼즐이 먼저라 가방의 TM (썬더 SHOCK WAVE) 을 100번 넘게 못 가르침
            _, taught = self._teach_pending()
            if taught:
                return taught
            vr = self._victory_road_hook()
            if vr:
                return vr
            target = self._mansion_statue_target(args["target"])
            out = self.do_go_to(target)
            if target != args["target"]:
                out = f"(the plan's statue is {target[len('sign or machine at '):]}, so went there instead) " + out
            if "small tree" in out.lower() and "pressed A" in out:
                # 피드백(game2/3): 나무 앞에서 A 를 누른 뒤 'Would you like to CUT it?' YES/NO 에서 멈추고 'fight CUT' 등을
                # 반복. YES 가 기본 커서라 A 로 답하고 자르는 장면을 넘긴다 (나무 밖에서 A 는 아무 일도 안 함)
                st = self.mem.state()
                if any(mv.id == self.CUT_ID for m in st.party for mv in m.moves):
                    for _ in range(3):
                        self.bridge.press("A", hold=6, wait=60)
                    out += " Answered YES to CUT the tree (pressed A x3)."
            if "pressed A" in out:
                out += self._gift_mon_text(target)
            if "sign or machine" in target.lower() and "pressed A" in out:
                out += self._mansion_switch_yes() + self._cinnabar_quiz(target)
            if any(b in args["target"].lower() for b in self.BOSSES) and "pressed A" in out:
                # 피드백(game1/2/4): 독수에게 말을 건 뒤 대사가 여러 장이라 'go_to Koga' (A 한 번) 를 6번 되풀이 -> 막힘 신고.
                # 배틀이 시작될 때까지 A 로 대사를 넘긴다
                for i in range(10):
                    if self.mem.state().in_battle:
                        out += f" Pressed A through the leader's text ({i}x): the BATTLE started, use fight."
                        break
                    self.bridge.press("A", hold=6, wait=50)
            return out
        if name == "fight":
            return self.do_fight(str(args.get("move", "BEST")))
        if name == "run_away":
            return self.do_run()
        if name == "catch":
            return self.do_catch()
        if name == "heal":
            return self.do_heal(str(args.get("item", "BEST")))
        if name == "switch":
            return self.do_switch(str(args.get("pokemon", "BEST")), by_model=True)
        if name == "learn":
            return self.do_learn(str(args.get("forget", "BEST")))
        if name == "buy":
            try:
                qty = int(args.get("quantity", 5))
            except (TypeError, ValueError):
                qty = 5
            return self.do_buy(qty, str(args.get("item") or ""))
        if name == "record_lesson":
            if not isinstance(args.get("lesson"), str) or not isinstance(args.get("situation"), str):
                raise ValueError("record_lesson needs situation and lesson strings")
            state = self.mem.state()
            lid = self.learn.lessons.add(args["lesson"], args["situation"], state.map_name,
                                         self.learn.context(state), int(args.get("replace_id") or 0))
            return f"Lesson #{lid} saved."
        if name == "update_notes":
            if not isinstance(args.get("notes"), str):
                raise ValueError("notes must be a string")
            return self.do_update_notes(args["notes"])
        raise ValueError(f"unknown tool {name}")

    # ---- Claude 호출 ------------------------------------------------------
    def call_claude(self, messages: list) -> anthropic.types.beta.BetaMessage:
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            cache_control={"type": "ephemeral"},
            output_config={"effort": self.effort},
        )
        if self.model in FALLBACK_MODELS:
            kwargs.update(betas=[FALLBACK_BETA], fallbacks="default")
        if self.client is None:
            raise RuntimeError("Claude API 키가 없습니다. ANTHROPIC_API_KEY 를 설정하거나 --local-only 로 실행하세요.")
        for attempt in range(6):
            try:
                resp = self.client.beta.messages.create(**kwargs)
                u = resp.usage
                self.usage["input"] += u.input_tokens
                self.usage["output"] += u.output_tokens
                self.usage["cache_read"] += u.cache_read_input_tokens or 0
                self.usage["cache_write"] += u.cache_creation_input_tokens or 0
                served = getattr(resp, "model", None) or self.model
                usd = call_cost(served if isinstance(served, str) else self.model, u)
                self.run_cost += usd
                self.ledger.add(usd, served if isinstance(served, str) else self.model)
                self.push_meter()
                return resp
            except anthropic.RateLimitError as e:
                wait = int(e.response.headers.get("retry-after", "30"))
                print(f"  [rate limit] {wait}초 대기")
                time.sleep(wait)
            except anthropic.APIConnectionError:
                print("  [network] 10초 후 재시도")
                time.sleep(10)
            except anthropic.APIStatusError as e:
                if e.status_code >= 500:
                    print(f"  [server {e.status_code}] 20초 후 재시도")
                    time.sleep(20)
                else:
                    raise
        raise RuntimeError("Claude API 호출이 계속 실패했습니다")

    def log(self, **entry) -> None:
        entry["t"] = time.strftime("%Y-%m-%d %H:%M:%S")
        entry["run"] = self.learn.runlog.run["id"]
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        # 피드백(game1 CRASH): Windows 에서 다른 프로그램(백신, 동기화, 피드백 수집)이 log.jsonl 을 잠깐 잡고 있으면
        # PermissionError 로 AI 가 통째로 멈춤 -> 몇 번 다시 해 보고, 그래도 안 되면 이 한 줄만 버리고 계속 진행
        for i in range(5):
            try:
                with self.log_path.open("a", encoding="utf-8") as f:
                    f.write(line)
                return
            except OSError:
                time.sleep(0.2 * (i + 1))

    # ---- 메인 루프 --------------------------------------------------------
    def push_meter(self, force: bool = False) -> None:
        """에뮬레이터 상단 계기판(오늘/이달 AI 비용과 후원)을 갱신. 너무 자주 보내지 않게 3초 간격."""
        now = time.time()
        if not force and now - self._meter_at < 3:
            return
        self._meter_at = now
        try:
            self.caption("meter", self.ledger.meter_line())
        except Exception:
            pass

    def after_action(self, summary: str) -> tuple[GameState, list[str], dict]:
        """행동 뒤 공통 처리: 학습 기록, 체크포인트, 전멸 시 되감기. (상태, 알림, 이벤트) 반환"""
        state = self.mem.state()
        # 맵을 옮기는 순간에는 세이브 블록 위치가 바뀌어 잠깐 '오프닝'처럼 읽힐 수 있다:
        # 몇 번 연속으로 오프닝일 때만 되살린다 (한 번 잘못 읽고 옛 진행으로 되감는 일 방지)
        self._intro_streak = getattr(self, "_intro_streak", 0) + 1 if state.in_intro else 0
        if self._intro_streak >= self.INTRO_CONFIRM and self.recover_from_intro():
            state = self.mem.state()
            summary += ("\n[system] The game had fallen back to the title/intro screen, so your saved progress "
                        "was reloaded. You are back in the game world.")
        try:
            notices, events = self.learn.after_action(state, summary, self.actions)
        except Exception as e:  # 학습 기록(파일) 문제로 플레이 전체가 멈추면 안 된다
            print(f"  [learn] 기록 중 오류, 이번 행동은 건너뜀: {type(e).__name__}: {e}")
            self.learn.new_lessons, self.learn.tips_used = [], []
            notices, events = [], {"checkpoint": False, "whiteout": False, "stuck": False,
                                   "first_visit": False, "badge": False}
        try:
            learned = self.bossbook.observe(getattr(self, "_boss_prev", None), state)
            if learned:
                print("  [bossbook] " + "; ".join(learned))
                self.log(event="bossbook", actions=self.actions, learned=learned)
        except Exception as e:
            print(f"  [bossbook] 기록 중 오류: {type(e).__name__}: {e}")
        self._boss_prev = state
        if not state.in_battle:
            self._matchup_swaps = set()       # 상대마다 한 번 교체는 배틀마다 새로 (다음 도전의 같은 상대도 다시 본다)
        self.push_meter()
        party = [f"{m.species} Lv{m.level}" for m in state.party]
        self.log(event="state", actions=self.actions, map=state.map_name, x=state.x, y=state.y,
                 badges=len(state.badges), party=party, in_battle=state.in_battle)
        if events.get("stuck"):
            self.log(event="stuck", actions=self.actions, map=state.map_name, x=state.x, y=state.y,
                     recent=list(self.learn.progress.recent))
            self.report_stuck(state)
        self.report_status(state)
        if not state.in_intro:
            self._seen_world = True
        state = self._legend_guard(state, notices)
        self._last_state = state
        if events["checkpoint"] and not state.in_intro:
            self.bridge.save_state(self.checkpoint_slot)
            self.has_checkpoint = True
            print(f"  [checkpoint] 슬롯 {self.checkpoint_slot}에 저장")
        if events["whiteout"]:
            print("  [whiteout] 전멸 감지")
            self.log(event="whiteout", actions=self.actions, map=state.map_name, party=party)
            if self.rewind_on_whiteout and self.has_checkpoint:
                self.bridge.load_state(self.checkpoint_slot)
                state = self.mem.state()
                notices.append("The game was REWOUND to the last checkpoint (before the whiteout). "
                               "Record a lesson first, then prepare better (heal, train, change team).")
                print("  [rewind] 체크포인트로 되돌림")
        for n in notices:
            print(f"  [learn] {n.splitlines()[0]}")
        self.share_captions()
        self.check_stage(state, notices)
        return state, notices, events

    LEGEND_SLOT = 8      # 전설 배틀 직전 상태 (쓰러뜨리면 여기로 되감아 다시 도전)
    LEGEND_RETRIES = 8

    def _legend_guard(self, st, notices: list):
        """사용자 결정: 전설의 새를 쓰러뜨리면 (pret: FLAG_FOUGHT_* 가 켜지고 다시 안 나옴) 배틀 직전으로 되감아 재도전.
        그 맵에서 아직 안 싸웠고 배틀 밖이면 매 행동마다 LEGEND_SLOT 에 저장한다. 잡았는지는 도감 '잡음' 비트로 본다
        (파티가 꽉 차 PC 로 가도 알 수 있게)"""
        species = LEGEND_MAPS.get(st.map_name)
        if species is None or st.in_intro or st.in_battle:
            return st
        if not st.story.get(LEGEND_FLAGS[species]):
            self.bridge.save_state(self.LEGEND_SLOT)
            self._legend_saved = st.map_name
            return st
        if st.owns(species) or getattr(self, "_legend_saved", None) != st.map_name:
            return st
        n = self.__dict__.setdefault("_legend_retries", {}).get(species, 0)
        if n >= self.LEGEND_RETRIES:
            return st
        self._legend_retries[species] = n + 1
        self.bridge.load_state(self.LEGEND_SLOT)
        name = LEGEND_NAMES[species]
        print(f"  [legend] {name} 를 쓰러뜨려서 배틀 직전으로 되감음 ({n + 1}/{self.LEGEND_RETRIES})")
        self.log(event="legend_retry", species=name, retry=n + 1)
        self.caption("say", f"RETRY: {name} fainted, so the game went back to just before the battle "
                            f"({n + 1}/{self.LEGEND_RETRIES}).")
        notices.append(f"[system] The legendary {name} was knocked out, so the game was REWOUND to just before the "
                       f"battle (retry {n + 1} of {self.LEGEND_RETRIES}). Talk to it again: the fight tool now puts "
                       "it to sleep and weakens it gently, and catch throws the best ball.")
        return self.mem.state()

    def share_captions(self) -> None:
        """다른 AI 에게 배운 교훈을 쓰거나, 모두에게 교훈을 남기면 방송 자막에 띄운다."""
        from .learning import ai_label
        for x in self.learn.new_lessons:
            print(f"  [교훈 저장] {x['situation']} -> {x['lesson']}")
            self.log(event="auto_lesson", **x)
            if self.learn.shared_dir is not None:
                self.caption("say", f"New lesson shared with all AIs: {x['situation']} -> {x['lesson']}")
        for x in self.learn.tips_used[:1]:
            print(f"  [공유 교훈] {ai_label(x.get('by', ''))} 의 교훈 사용: {x['lesson']}")
            self.caption("say", f"Using a tip from {ai_label(x.get('by', ''))}: {x['lesson']}")

    update_watcher = None  # --auto-update 일 때 updater.Watcher

    def count_action(self) -> None:
        self.actions += 1
        self.check_update()
        if self.actions % self.save_every == 0 and self.safe_save(self.save_slot):
            print(f"  [save state] 슬롯 {self.save_slot}에 저장")

    def check_update(self) -> None:
        w = self.update_watcher
        if w is not None and w.due() and w.newer():
            from .updater import UpdateAvailable
            print("\n[업데이트] 새 버전이 있어서 이번 판을 정리하고 새 코드로 다시 시작합니다.")
            self.safe_save(self.save_slot)
            raise UpdateAvailable()

    def safe_save(self, slot: int) -> bool:
        """타이틀/오프닝 화면일 때는 저장하지 않는다: 이어하기 저장을 '처음 화면'으로 덮어쓰면 진행이 날아간다."""
        try:
            st = self.mem.state()
            if st.in_intro:
                print(f"  [save state] 지금은 타이틀/오프닝 화면({st.intro_why})이라 저장하지 않음 (이어하기 보호)")
                return False
            self._seen_world = True
        except Exception:
            pass
        self.bridge.save_state(slot)
        return True

    INTRO_CONFIRM = 3    # 연속 몇 번 오프닝으로 읽혀야 되살리기를 시도하나
    RECOVER_EVERY = 30   # 되살리기 실패 후 다시 시도하기까지 행동 수
    BACKUP_SLOT = 9      # 되살리기 전에 지금 화면을 잠깐 보관하는 슬롯

    def recover_from_intro(self) -> bool:
        """타이틀/오프닝으로 떨어졌으면 저장 슬롯(이어하기 -> 체크포인트)에서 게임 세계를 되살린다.
        진짜 새 게임(슬롯이 없거나 슬롯도 오프닝)이면 원래 화면으로 돌려놓고 False."""
        last = getattr(self, "_recover_tried_at", None)
        if last is not None and self.actions - last < self.RECOVER_EVERY:
            return False
        self._recover_tried_at = self.actions
        for _ in range(3):   # 잠깐 기다렸다 다시 읽어도 오프닝인지 확인
            try:
                self.bridge.wait(30)
                if not self.mem.state().in_intro:
                    return False
            except Exception:
                return False
        try:
            self.bridge.save_state(self.BACKUP_SLOT)
        except Exception:
            return False
        for slot in (self.save_slot, self.checkpoint_slot):
            try:
                self.bridge.load_state(slot)
                st = self.mem.state()
            except Exception:
                continue
            if not st.in_intro:
                print(f"  [되살리기] 타이틀/오프닝으로 떨어져서 슬롯 {slot} 의 진행을 불러왔습니다: "
                      f"{st.map_name} ({st.x},{st.y})")
                self.log(event="intro_recovered", slot=slot, map=st.map_name, x=st.x, y=st.y)
                self._seen_world = True
                return True
        try:
            self.bridge.load_state(self.BACKUP_SLOT)
        except Exception:
            pass
        return False

    def claude_episode(self, max_actions: int, max_turns: int, intro: str = "") -> str:
        """Claude 가 최대 max_turns 턴 플레이. 끝나면 노트를 갱신한다.
        반환: "clear"(게임 클리어) / "refused" / "done" """
        messages: list = [{
            "role": "user",
            "content": [{"type": "text", "text": f"{self.style_block()}{self.goal_block()}[Your notes from earlier]\n{self.notes}\n\n"
                                                 f"{self.learn.briefing(self.mem.state())}"
                                                 + (f"\n\n{intro}" if intro else "")}]
                       + self.observation()
                       + [{"type": "text", "text": "Decide your next action."}],
        }]
        for _ in range(max_turns):
            if self.actions >= max_actions:
                break
            self._who_base = self.caption_label
            self.caption("who", self._who_text())
            self.caption("think")
            resp = self.call_claude(messages)
            self.claude_calls += 1
            messages.append({"role": "assistant", "content": resp.content})
            text = " ".join(b.text for b in resp.content if b.type == "text").strip()
            if text:
                print(f"[Claude] {text}")
                self.caption("say", text)

            if resp.stop_reason == "refusal":
                print("  [refusal] 요청이 거절되어 에피소드를 새로 시작합니다")
                self.log(event="refusal", details=str(resp.stop_details))
                return "refused"
            if resp.stop_reason == "max_tokens":
                messages.append({"role": "user", "content": "Your reply was cut off. Keep reasoning short and call one tool."})
                continue

            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                messages.append({"role": "user", "content": "Call a tool (walk / press_buttons / update_notes) to continue playing."})
                continue

            results, summaries = [], []
            for tu in tool_uses:
                try:
                    out = self.execute(tu.name, tu.input)
                    is_error = False
                except Exception as e:  # 잘못된 입력은 모델에게 에러로 돌려준다
                    out, is_error = f"Error: {e}{_where(e)}", True
                print(f"  -> {tu.name}({json.dumps(tu.input, ensure_ascii=False)[:120]}): {out}")
                self.caption("act", self.describe(tu.name, tu.input if isinstance(tu.input, dict) else {}))
                self.log(event="action", by="claude", tool=tu.name, input=tu.input, result=out, thought=text[:2000])
                results.append({"type": "tool_result", "tool_use_id": tu.id,
                                "content": [{"type": "text", "text": out}], "is_error": is_error})
                summaries.append(self.action_summary(tu.name, tu.input if isinstance(tu.input, dict) else {}, out))
                if tu.name not in ("update_notes", "record_lesson"):
                    self.count_action()
            state, notices, _ = self.after_action("; ".join(summaries))
            results[-1]["content"] += self.observation(state, notices)
            messages.append({"role": "user", "content": results})

            if state.game_clear:
                print("\n*** 전당 등록 완료! 게임 클리어 ***")
                self.log(event="game_clear", actions=self.actions)
                self.bridge.save_state(self.save_slot)
                return "clear"
        self._refresh_notes(messages)
        return "done"

    def run(self, max_actions: int = 1000) -> None:
        episode = 0
        while self.actions < max_actions:
            episode += 1
            print(f"\n=== 에피소드 {episode} 시작 (누적 행동 {self.actions}) ===")
            status = self.claude_episode(max_actions, self.episode_turns)
            print(f"  [usage] {self.usage}")
            if status == "clear":
                return
        print(f"\n최대 행동 수({max_actions})에 도달해 종료합니다. 진행 상황은 {self.workdir}/ 에 있습니다.")

    # ---- 판이 끝날 때: 일지 쓰기 ------------------------------------------
    def finish_run(self) -> None:
        """이번 판 보고서를 journal/ 에 쓰고, 다음 판에 보여 줄 조언을 남긴다."""
        run = self.learn.runlog.run
        run["actions"] = self.actions
        run["cost_usd"] = round(self.run_cost, 4)
        self.push_meter(force=True)
        self.learn.runlog.save()
        entries = journal.load_entries(self.workdir, run["id"])
        if not entries:
            return
        facts = journal.collect_facts(self.workdir, run, entries)
        summary_ko, advice = "", []
        if self.client is not None and not getattr(self, "local_only", False) and self.actions > 0:
            try:
                draft = journal.render_report(facts, "", [])
                resp = self.call_claude([{"role": "user", "content": journal.REFLECT_PROMPT + draft}])
                text = "\n".join(b.text for b in resp.content if b.type == "text")
                summary_ko, advice = journal.parse_reflection(text)
            except Exception as e:  # 회고 실패해도 기록은 남긴다
                print(f"  [일지] Claude 회고 실패, 기록만으로 작성합니다: {e}")
        if not advice:
            advice = journal.auto_advice(facts)
        path = journal.write_journal(self.workdir, facts, summary_ko, advice)
        print(f"\n[일지] 이번 판 보고서: {path}\n[일지] 누적 일지: {self.workdir / 'JOURNAL.md'}")

    def _refresh_notes(self, messages: list) -> None:
        """대화를 리셋하기 전에 모델에게 노트를 갱신하게 한다."""
        messages.append({
            "role": "user",
            "content": "Your context is about to be reset. Call update_notes now with everything you need to "
                       "continue: current objective, progress, location knowledge, obstacles, team plan.",
        })
        resp = self.call_claude(messages)
        for b in resp.content:
            if b.type == "tool_use" and b.name == "update_notes" and isinstance(b.input.get("notes"), str):
                self.do_update_notes(b.input["notes"])
                print("  [notes 갱신]")
                self.log(event="notes", notes=b.input["notes"])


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
