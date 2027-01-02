"""Claude 가 화면(스크린샷)과 RAM 정보를 보고 버튼을 눌러 파이어레드를 진행하는 에이전트 루프.

기능별 코드는 agent_walk / agent_caves / agent_fight / agent_battle / agent_items / agent_moves / agent_events 에 있고, Agent 가 모두 물려받는다.
상수와 import 는 agent_common."""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403
from .rom import R
from .agent_common import _where, _version  # noqa: F401
from .agent_walk import WalkMixin
from .agent_caves import CavesMixin
from .agent_battle import BattleMixin
from .agent_fight import FightMixin
from .agent_items import ItemsMixin
from .agent_moves import MovesMixin
from .agent_events import EventsMixin
from .viewer_requests import ViewerMixin
from .agent_hoenn import HoennMixin
from .agent_ahead import AheadMixin
from .agent_pair import PairMixin
from .agent_boost import BoostMixin
from .agent_errand import ErrandMixin


class Agent(WalkMixin, CavesMixin, FightMixin, BattleMixin, ItemsMixin, MovesMixin, EventsMixin, ViewerMixin, HoennMixin, BoostMixin, AheadMixin, PairMixin, ErrandMixin):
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
        team: str = "auto",
    ):
        self.bridge = bridge
        self.mem = FireRedMemory(bridge)
        self._guard_evolution(bridge)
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
        try:      # 피드백(game2/4): 체육관에서 진 횟수 (업데이트로 다시 켜져도 유지)
            import json as _json
            from . import guide as _g
            _g.GYM_LOSSES.update(_json.loads((self.workdir / "gym_losses.json").read_text(encoding="utf-8")))
        except Exception:
            pass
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
        from .personas import team_plan
        self.team = team_plan(team, self.workdir.name)
        if self.team == "core":
            self.TEAM_TARGET = 3    # 인스턴스 값이 클래스 기본(6)을 가린다
        from . import guide as _guide
        from .personas import starter_for
        self.starter = starter_for(self.workdir.name)
        _guide.STARTER = self.starter   # AI 하나가 프로세스 하나라 공략 쪽 전역으로 넘긴다
        self._begin_plan()              # 추천 엔트리를 모으던 판이면 이어서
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

    def _glimpse(self) -> GameState:
        """지금 상태를 쉬지 않고 바로. mem.state() 는 버튼을 누른 뒤면 글과 화면이 넘어갈 틈을 주고 보는데 (bridge.calm),
        걷는 도중이나 배틀을 지켜볼 때처럼 되풀이해서 보는 곳에는 그 틈이 필요 없다"""
        hurry = getattr(self.bridge, "hurry", None)
        if hurry is not None:
            hurry()
        return self.mem.state()

    def _skim(self) -> GameState:
        """배틀 글을 B 로 넘기며 지금 상태를 본다. 누르고 있는 동안은 글이 한 프레임에 한 글자씩 찍힌다 (pret text.c)"""
        self.bridge.press("B", hold=20, wait=4)
        return self._glimpse()

    def _position(self) -> tuple[int, int, int, int]:
        sb1 = self.bridge.u32(G_SAVE_BLOCK1_PTR)
        x, y, group, num = struct.unpack("<hhbb", self.bridge.read(sb1, 6))
        return group, num, x, y

    @staticmethod
    def _named(pos: tuple[int, int, int, int]) -> tuple[str, int, int]:
        return map_name(pos[0], pos[1]), pos[2], pos[3]

    def _in_battle(self) -> bool:
        return bool(self.bridge.u8(G_MAIN_IN_BATTLE_BYTE) >> 1 & 1)

    def _begin_plan(self, st=None) -> None:
        """추천 엔트리가 켜지면 스타팅과 키울 마리 수도 그 목록을 따른다 (진행 중이던 판은 personas 그대로)"""
        if entry_plan.begin(self.workdir, st):
            from . import guide
            from .gamedata import SPECIES
            self.team, self.TEAM_TARGET = "core", len(entry_plan.WANT)
            self.starter = guide.STARTER = SPECIES[entry_plan.WANT[0]][0]

    def style_block(self) -> str:
        from .personas import TEAM_TEXT
        team = entry_plan.text() or TEAM_TEXT.get(getattr(self, "team", ""), "")
        if getattr(self, "starter", ""):
            team += (f"\nStarter: take {self.starter}" + (" in Oak's lab" if R.name == "firered" else "") + " (not the others).")
        if not self.persona:
            return f"{team}\n\n" if team else ""
        voice = (f"\nStream viewers know you as {self.persona.name}. Say each thought in that character's voice "
                 f"({self.persona.voice}), but still name the real reason for your action. "
                 "The voice changes only your words, never what you choose." if self.persona.voice else "")
        return f"[Your play style: {self.persona.title}]\n{self.persona.style}{voice}\n{team}\n\n"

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
        import sys
        import threading
        from . import feedback
        root, game = self.workdir.parent, self.workdir.name

        # 피드백(game3): 'stuck for 249 min while: go to PokemonTower_4F' - 판이 새로 시작될 때마다 (새 Agent) 박동 스레드가
        # 하나 더 생기고, 예전 Agent 의 스레드가 옛날 '하는 일' 로 같은 파일을 계속 덮어씀 -> 게임마다 최신 Agent 하나만
        Agent._beat_owner[game] = self

        main = threading.get_ident()

        def where(since) -> str:
            """3분 넘게 같은 일이면 본 작업이 지금 서 있는 줄 (피드백 15:44 game1: 16분째 멈췄는데 어디인지 알 수 없었다)"""
            try:
                frame = sys._current_frames().get(main) if time.time() - since > 180 else None
            except Exception:
                frame = None                  # 자리를 못 읽어도 박동은 이어진다
            lines = []
            while frame is not None and len(lines) < 12:
                lines.append(f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno} {frame.f_code.co_name}")
                frame = frame.f_back
            return " < ".join(lines)

        def beat():
            while Agent._beat_owner.get(game) is self:
                what, since = self._doing
                note = getattr(self.bridge, "trouble", "") or ""
                feedback.write_beat(root, game, doing=what, since=since, actions=self.actions, trouble=note,
                                    where=where(since))
                time.sleep(30)
        self._beat = threading.Thread(target=beat, name="heartbeat", daemon=True)
        self._beat.start()
    last_reply_s = None
    think_s = 0.0               # AI 가 생각하는 데 쓴 시간의 합

    def _pace_note(self) -> str:
        """빨라졌는지 피드백에서 숫자로 확인: 지난 10분쯤 동안 행동 하나에 걸린 시간, 그중 AI 가 생각한 시간, 에뮬레이터에 물은 횟수"""
        seen = self.__dict__.setdefault("_pace", [])
        seen.append((time.time(), self.actions, self.think_s, getattr(self.bridge, "asks", 0)))
        del seen[:-20]
        took, n, think, asks = (b - a for a, b in zip(seen[0], seen[-1]))
        return f" | pace: {took / n:.1f}s per action (AI {think / n:.1f}s, {asks / n:.0f} asks)" if n else ""

    @staticmethod
    def _battle_line(state: GameState) -> str:
        """막힘 신고에 적는 배틀 상황 (2:2 면 양쪽 두 마리 다)"""
        side = lambda *mons: " + ".join(m.line() for m in mons if m) or "?"
        return (f"{state.battle_kind}: {side(state.battle_player, state.battle_partner)} vs "
                f"{side(state.battle_enemy, state.battle_enemy2)}; party HP "
                + ", ".join(f"{m.species} {m.hp}/{m.max_hp}" for m in state.party))

    def report_stuck(self, state: GameState) -> None:
        from . import feedback
        from .guide import current
        _, stage = current(state)
        self._drop_errand()                          # 꼭 필요하지 않은 심부름을 하다 막혔으면 그만둔다
        tried = self.learn.tile_notes(state).splitlines()[1:]
        recent = list(getattr(self, "recent", None) or self.learn.progress.recent)[-8:]
        feedback.record(self.workdir.parent, "stuck", self.workdir.name,
                        persona=self.persona.title if self.persona else "", location=state.map_name, x=state.x,
                        y=state.y, since=self.learn.progress.since_progress, goal=stage.title if stage else "",
                        nearby=state.nearby, tried=[t.lstrip("- ") for t in tried], recent=recent,
                        battle=self._battle_line(state) if state.in_battle else "",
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
                              + self._pp_note(state) + self._speed_note()
                              + (f" | last teach: {self._teach_log}" if getattr(self, "_teach_log", "") else "")
                              # 피드백 진단: 박스에 간 전설 포켓몬을 왜 못 꺼냈는지 (game1 의 썬더)
                              + (f" | pc: {self._pc_note[:200]}" if getattr(self, "_pc_note", "") else "")
                              + (f" | lead: {self._lead_note}" if getattr(self, "_lead_note", "") else "")
                              + self._evolution_note(state) + entry_plan.note(state) + self._money_note(state)
                              + (f" | catch log: {'; '.join(self._catch_log)}" if getattr(self, "_catch_log", None) else "")
                              # 사용자 요청 (사천왕 도전): 돈을 기력의조각/회복약에 나눠 샀는지 피드백에서 확인
                              + f" | ${getattr(state, 'money', 0)} " + self._league_bag_note(state)
                              + (f" | last league shop: {self._shop_log}" if getattr(self, "_shop_log", "") else "")
                              + self._count_league_trip(state) + self._switch_note() + self._ahead_report() + self._pace_note()
                              + (self.local.time_note() if hasattr(getattr(self, "local", None), "time_note") else "")
                              + (f" | learned leads: {self.bossbook.summary()}"
                                 if getattr(self, "bossbook", None) and self.bossbook.summary() else ""),
                              gym_loss=(self._gym_loss_text(state) + self._wipe_text()).strip(" |"),     # 피드백 23:44: 맨 뒤에 두니 잘려 안 보였다
                              talk="{1} fixed, last: {0}".format(*self._mended) if self._mended else "",
                              # 피드백 진단: 상태표만으로는 같은 구간을 맴도는 이유(go_to 가 어디서 멈추는지)가 안 보임
                              recent=[str(r)[:300] for r in list(getattr(self, "recent_full", None) or getattr(self, "recent", None)
                                                                  or self.learn.progress.recent)[-3:]])

    @staticmethod
    def _pp_note(st) -> str:
        """피드백용: 레벨 상위 두 마리의 공격기 PP 와 가방의 TM (사천왕 뒤쪽에서 PP 가 바닥나는지 보려고)"""
        top = sorted(st.party, key=lambda m: -m.level)[:2]
        pp = ", ".join(f"{m.species.title()} " + "/".join(str(mv.pp) for mv in m.moves if mv.power) for m in top)
        tms = " ".join(n for n, q in st.bag.get("TMs & HMs", []) if q > 0 and n.startswith("TM"))
        return f" | attack PP: {pp}; TMs: {tms or 'none'}"

    def _speed_note(self) -> str:
        """피드백용: 글자 속도 (에메랄드는 2 = 빠름 으로 맞춘다: agent_hoenn._fast_text)"""
        try:
            return f" | text speed {self._text_speed()}, battle scene {'off' if self._scene_off() else 'on'}" if R.name == "emerald" else ""
        except Exception:
            return ""

    _chat_checked = 0.0

    def _viewer_chat(self) -> int:
        """시청자가 채팅을 치면 그대로 움직이는 게임 (chatplay.py). 기본은 꺼짐: 사용자 결정으로 평소엔 AI 가 하고
        부탁만 들어준다 (viewer_requests.py). config.json 에 "direct": true 인 경우에만"""
        from . import chatplay
        num = re.fullmatch(r"game(\d+)", self.workdir.name)
        if self._viewer is None and num:
            from .viewer_requests import Requests
            self._viewer = Requests(self.workdir, chatplay.folder(self.workdir.parent) / "requests.jsonl", int(num.group(1)))
        try:
            pilot = self.__dict__.get("_chat_pilot")
            if time.time() - self._chat_checked > 30:      # 켜 둔 채로 설정을 바꿔도 반영되게
                self._chat_checked = time.time()
                root = self.workdir.parent
                mine = chatplay.load_config(root).get("direct") is True \
                    and self.workdir.name == f"game{chatplay.load_config(root)['game']}"
                if not mine:
                    pilot = self._chat_pilot = None
                elif pilot is None:
                    pilot = self._chat_pilot = chatplay.ChatPilot(root)
            return chatplay.session(self, pilot) if pilot else 0
        except (OSError, ValueError) as e:
            print(f"  [채팅] 건너뜀: {type(e).__name__}: {e}")
            return 0

    def _highlight(self, st) -> None:
        """사용자 요청: 하이라이트 자동 제작 -> 배지/전멸/포획/진화 순간의 화면을 저장 (highlights.py)"""
        rec = self.__dict__.get("_recorder")
        if rec is None:
            if not hasattr(self.bridge, "clip"):
                return
            from .highlights import Recorder
            rec = self._recorder = Recorder(self.bridge, self.workdir)
        rec.observe(st)

    def _note_gym_turn(self, st) -> None:
        """피드백(game2): 이슬에게 5번 졌는데 어떻게 졌는지 기록이 없음 -> 체육관 배틀의 턴마다 한 줄, 지면 파일로 남긴다"""
        try:
            log = self.__dict__.setdefault("_gym_turns", [])
            if not st.in_battle:
                log.clear()
                return
            me, foe = st.battle_player, st.battle_enemy
            if me and foe:
                # 피드백(3회차 game1): 모델이 말한 RETURN 만 적혀, 라프라스 HP 가 왜 안 줄었는지 (수면가루?) 알 수 없었다
                real = self.__dict__.get("_real_move")
                show = lambda *mons: " & ".join(f"{m.species.title()}{m.level} {m.hp}/{m.max_hp}" for m in mons if m is not None)
                line = (f"{f'use {real}' if real else self._doing[0][:24]}: {show(me, getattr(st, 'battle_partner', None))} vs "
                        f"{show(foe, getattr(st, 'battle_enemy2', None))}")
                if not log or log[-1].split(" [")[0] != line:
                    log.append(line + self._odds_note())
                del log[:-90]        # 피드백(game4): 30줄이면 라이벌전 앞쪽 (가장 센 포켓몬이 쓰러진 때) 이 안 보임
        except Exception:
            pass

    # 피드백(game1 STUCK): 비밀의 집 남자의 대사가 11장인데 'go_to person' (A 한 번) 을 6번 되풀이 -> 막힘 신고.
    # 꼭 받아야 하는 물건을 주는 사람은 플래그가 켜질 때까지 A 로 대사를 넘긴다
    GIFT_TALKS = {"SafariZone_SecretHouse": ("hm03", "HM03 SURF"), "FuchsiaCity_WardensHouse": ("hm04", "HM04 STRENGTH"),
                  "SSAnne_CaptainsOffice": ("hm01", "HM01 CUT"),
                  "LavenderTown_VolunteerPokemonHouse": ("poke_flute", "the POKE FLUTE")}

    def _gift_talk(self) -> str:
        st = self.mem.state()
        flag, what = self.GIFT_TALKS.get(st.map_name, ("", ""))
        if not flag or st.in_battle or st.story.get(flag):
            return ""
        if flag == "hm04" and not any(n == "GOLD TEETH" for n, _ in st.bag.get("Key Items", [])):
            return ""                                      # 금이빨이 없으면 대사만 되풀이된다
        for _ in range(24):
            self.bridge.press("A", hold=6, wait=60)
            if self.mem.state().story.get(flag):
                for _ in range(4):
                    self.bridge.press("B", hold=6, wait=40)
                return f" Pressed A through the text: you got {what}!"
        return " Pressed A through the text."

    def _gym_loss_text(self, st) -> str:
        """진 체육관의 배지를 아직 못 땄으면 마지막으로 진 배틀 과정"""
        try:
            from . import guide
            gym, text = (self.workdir / "gym_last_loss.txt").read_text(encoding="utf-8").split("\n", 1)
            here = guide.current(st)[1]
            town = getattr(here, "title", "")
            # 피드백(game2): 22번도로에서 두 번 전멸했는데 누구에게 어떻게 졌는지 안 보였다 -> 리그 단계는 길 위의 라이벌도
            late = here is not None and here.key == "league" and not in_gym(gym)
            late = late or gym in getattr(here, "at", ())         # 에메랄드: 110번도로 라이벌
            return text if late or gym.replace("_Gym", "")[:7] in town.replace(" ", "") else ""
        except Exception:
            return ""

    def _count_league_trip(self, state) -> str:
        """사천왕 방에 들어갈 때마다 1 씩 (석영고원 상점 포기를 다음 방문에 풀려고)"""
        inside = in_league(getattr(state, "map_name", ""))
        if inside and not getattr(self, "_in_league", False):
            self._league_trips = getattr(self, "_league_trips", 0) + 1
        self._in_league = inside
        return ""

    @staticmethod
    def _league_bag_note(state) -> str:
        try:
            from .advisor import BALLS, HEAL_HP, bag_count
            # 피드백: 상처약/볼 개수와 HP 가 안 나와 전멸/막힘 원인을 추측만 했다 -> 가진 것만, HP 와 함께
            names = ("REVIVE", "MAX REVIVE", "FULL HEAL") + tuple(n for n in HEAL_HP if n != "FULL HEAL")
            have = [f"{n.title()} {c}" for n in names for c in (bag_count(state, (n,)),) if c]
            rest = [f"{n.title()} {q}" for n, q in state.bag.get("Items", []) if q and n not in names]       # 팔거나 쓸 것이 남았는지
            return ("bag: " + (", ".join(have) or "no healing items") + f", balls {bag_count(state, BALLS)}"
                    + (f", also {', '.join(rest)}" if rest else "")
                    + " | HP " + " ".join(f"{m.hp}/{m.max_hp}{getattr(m, 'status', '') or ''}" for m in state.party))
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

    _mended = None            # (마지막으로 고친 말, 고친 횟수): 피드백에 보인다

    def say_thought(self, text: str, action: tuple | None = None, state: GameState | None = None) -> str:
        """AI 의 생각을 방송에 내보낸다 (화면과 목소리). 사용자 요청: 틀린 타입 상성은 고쳐서 내보낸다 (typetalk.py)"""
        from .typetalk import honest
        try:
            shown = honest(text, state or self.mem.state(), action, self.actions)
        except Exception as e:                            # 말을 확인하다가 게임이 멈추면 안 된다
            print(f"  [말 확인] 건너뜀: {type(e).__name__}: {e}")
            shown = text
        if shown != text:
            print(f"  [말 확인] 방송에는 이렇게: {shown}")
            self._mended = (f"{text[:150]} => {shown[:150]}", (self._mended or ("", 0))[1] + 1)
        self.caption("say", shown)
        return shown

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

    def _escape_menus(self) -> bool:
        """피드백(game1): 13번 목표 중 STRENGTH 가르치기가 실패한 뒤 파티 메뉴의 YES/NO 가 열린 채 남아 8번도로 (8,10)
        에서 'LEFT 칸이 비었는데 못 감' 만 반복. 필드 화면(gMain.callback2, 걸어졌을 때 기억)이 아니면 빠져나온다"""
        # 피드백(game1, 89d1fac): 갇힌 뒤 새 버전이 떠서 한 칸도 못 걸음 -> 필드 화면 값을 모름. 그때는 키마다 몸 돌리기로
        # 필드인지 확인한다 (메뉴 안의 UP/DOWN 은 커서만 움직이고, 다음 키는 늘 B 라 해가 없음)
        ow = getattr(self.mem, "overworld_cb2", None)
        if not isinstance(ow, int):
            return self._press_out_of_menus(self._probe_overworld)
        try:
            return self._press_out_of_menus(lambda: self.mem.u32(G_MAIN_CB2) == ow)
        except Exception:
            return False

    def _press_out_of_menus(self, on_field) -> bool:
        """필드 화면이 될 때까지 ESCAPE_KEYS 를 누른다. True = 메뉴에서 빠져나왔다 (이미 필드면 False)"""
        if on_field():
            return False
        for key in self.ESCAPE_KEYS:
            if self._in_battle():
                return False            # 배틀 화면은 빠져나올 메뉴가 아니다
            self.bridge.press(key, hold=6, wait=40)
            if on_field():
                for _ in range(2):
                    self.bridge.press("B", hold=6, wait=24)   # 다시 열린 START 메뉴 / 남은 글상자
                return True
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
            dx, dy = STEP[direction]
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

    # pret pokefirered (v1.0) symbols: 진화 화면의 gMain.callback2
    EVOLUTION_CB2 = frozenset([R.CB2_EVOLUTION_BEGIN, R.CB2_EVOLUTION_LOAD, R.CB2_EVOLUTION])   # Begin / LoadGraphics / Update

    def _wipe_text(self) -> str:
        """관장전이 아닌 곳에서 마지막으로 전멸한 과정. 피드백 15:34 (game4): 업데이트로 다시 켜지자 지워져 보고서에 안 나왔다 -> 파일로"""
        if "_wipe_note" not in self.__dict__:
            try:
                self._wipe_note = (self.workdir / "last_wipe.txt").read_text(encoding="utf-8")
            except Exception:
                self._wipe_note = ""
        return self._wipe_note

    def _money_note(self, st) -> str:
        """피드백(3회차 game1): 14분 사이 돈이 $2588 -> $0 이 됐는데 왜인지 보고서에 없었다. 줄어든 때와 그때 하던 일을 남긴다"""
        money, log = getattr(st, "money", 0), self.__dict__.setdefault("_money_log", [])
        was, self._money_was = self.__dict__.get("_money_was", money), money
        if money < was:
            log.append(f"-{was - money} at {st.map_name} ({self._doing[0][:40]})")
            del log[:-5]
        return f" | money spent or lost: {'; '.join(log)}" if log else ""

    def _cb2(self) -> int:
        """지금 화면의 gMain.callback2 (Thumb 끝 비트 지움)"""
        return int.from_bytes(self.mem.r.read(G_MAIN_CB2, 4), "little") & ~1

    def _evolving(self) -> bool:
        try:
            # mem.u32 를 거치지 않고 바로 읽는다 (화면 전환을 u32 로 지켜보는 다른 코드의 읽기 순서를 흐트리지 않게)
            # 피드백(꼬부기 Lv25 또 진화 안 함): GBA 함수 포인터는 Thumb 표시로 끝 비트가 1 (0x080CE711) ->
            # 심볼 주소 (0x080CE710) 와 비교하려면 끝 비트를 지운다. 예전엔 한 번도 맞지 않았다
            return (int.from_bytes(self.mem.r.read(G_MAIN_CB2, 4), "little") & ~1) in self.EVOLUTION_CB2
        except Exception:
            return False

    def _guard_evolution(self, bridge) -> None:
        """사용자 지적: 꼬부기 Lv22, 이상해씨 Lv16 인데 진화를 안 함. 진화 화면에서 B 를 누르면 진화가 취소된다
        (pret evolution_scene.c: B -> 'Huh? X stopped evolving!'). 배틀 뒤 대사 넘기기 / 메뉴 빠져나오기의 B 가
        진화 화면에 눌렸음 -> 진화 화면에선 B 를 누르지 않고 기다린다"""
        self._evo_seen = {}
        orig = getattr(bridge.press, "plain", bridge.press)     # 다시 시작할 때마다 겹겹이 싸이지 않게 (피드백 16:50 의 오류 기록에 세 겹)

        def press(keys, hold=6, wait=20, _orig=orig):
            # 사용자 요청: 진화할 땐 아무것도 누르지 않게. pret evolution_scene.c 에서 진화를 멈추는 건 B 뿐이고
            # A 는 진화 뒤 기술 배우기 질문에 필요해서 A 만 남긴다
            if keys != "A" and not self.__dict__.get("_evo_asked") and self._evolving():
                self._evo_seen["b_held"] = self._evo_seen.get("b_held", 0) + 1
                bridge.wait(hold + wait)
                return None
            return _orig(keys, hold=hold, wait=wait)
        press.plain = orig
        try:
            bridge.press = press
        except Exception:
            pass

    G_EVOLUTION_TABLE = R.EVOLUTION_TABLE
    EVO_LEVEL = 4

    def _evolution_note(self, state) -> str:
        """사용자 지적 (진화 안 함): 진화 화면을 봤는지, B 를 몇 번 막았는지, 진화 레벨을 넘긴 포켓몬을 피드백에 남긴다"""
        late = []
        try:
            for m in state.party:
                raw = self.mem.r.read(self.G_EVOLUTION_TABLE + m.species_id * 40, 40)
                for i in range(5):
                    method, param = int.from_bytes(raw[i * 8:i * 8 + 2], "little"), int.from_bytes(raw[i * 8 + 2:i * 8 + 4], "little")
                    if method == self.EVO_LEVEL and 0 < param <= m.level:
                        late.append(f"{m.species.title()}{m.level}(evolves at {param})")
                        break
        except Exception:
            pass
        seen = getattr(self, "_evo_seen", {})
        if not late and not seen:
            return ""
        return (f" | evolution: screens {seen.get('scenes', 0)}, B held {seen.get('b_held', 0)}"
                + (f", overdue {', '.join(late)}" if late else ""))

    def _finish_evolution(self) -> str:
        """진화 화면이면 끝날 때까지 기다리고, 진화하며 배우는 기술을 묻으면 조언대로 답한다"""
        if not self._evolving():
            return ""
        self._evo_seen["scenes"] = self._evo_seen.get("scenes", 0) + 1
        learned = []
        for i in range(60):
            self.bridge.wait(60)
            if not self._evolving():
                break
            task = self._evolution_task()
            if task and task[0] == self.EVO_REPLACE_MOVE:
                learned.append(self._answer_evolution(task))
            elif task and task[0] in self.EVO_TEXTS:
                self.bridge.press("A", hold=6, wait=30)
            elif i >= 12 and task is None:      # 단계를 못 읽을 때만: 애니메이션 (약 10초) 뒤에 A
                self.bridge.press("A", hold=6, wait=30)
        return ("A Pokemon was evolving: waited without pressing anything until it finished (B would cancel it). "
                + "".join(f"{x} " for x in learned if x))

    # pret evolution_scene.c (두 게임이 같다): tState 22 = 기술 바꾸기, 그 안의 4 = 예/아니오가 떠 있음. 예를 고르면 갈 곳이
    # 5 (기술 고르기) 면 '지울까?', 아니면 '그만 배울까?'
    EVO_REPLACE_MOVE, EVO_YES_NO, EVO_PICK_MOVE = 22, 4, 5
    # 앞 글이 버튼을 기다리는 단계 (글이 모두 \\p 로 끝난다): 'Congratulations!' (15), 'X learned Y!' (20, 21), 기술 바꾸기 안에서는
    # 'is trying to learn' 부터 두 글 (0~2) 과 'Poof! ... And' (7~9, 12). 예/아니오 앞의 글 (3) 에서는 누르지 않는다.
    # 피드백 16:09 (에메랄드 game1/2 가 33분, 12분 멈춤): 저절로 넘어가는 줄 알고 기다리기만 했다. B 와 달리 A 는 진화를 멈추지 않는다
    EVO_TEXTS, EVO_MOVE_TEXTS = (15, 20, 21), (0, 1, 2, 7, 8, 9, 12)

    def _evolution_task(self) -> list | None:
        """Task_EvolutionScene 의 data[0..15]. 못 찾으면 None"""
        try:
            raw = self.mem.r.read(R.TASKS, 0x28 * 16)
            for k in range(0, 0x28 * 16, 0x28):
                if raw[k + 4] and int.from_bytes(raw[k:k + 4], "little") & ~1 == R.TASK_EVOLUTION:
                    return [int.from_bytes(raw[k + 8 + 2 * i:k + 10 + 2 * i], "little") for i in range(16)]
        except Exception:
            pass
        return None

    def _answer_evolution(self, task: list) -> str:
        """피드백(에메랄드 game2/3/4): 진화 뒤의 'Delete a move?' 에 A 만 눌러 기술 고르는 화면이 열렸고, 그 화면은 진화 화면이
        아니라서 다음 코드가 B 로 닫았다 -> 영치코는 두번치기, 늪짱이는 머드숏을 못 배웠다"""
        from .advisor import _forget_choice, next_gym
        from .gamedata import MOVES
        if task[6] in self.EVO_MOVE_TEXTS:
            self.bridge.press("A", hold=6, wait=30)
        if task[6] != self.EVO_YES_NO:
            return ""
        st, mid = self.mem.state(), self.mem.u32(R.MOVE_TO_LEARN) & 0xFFFF
        mon = st.party[task[10]]
        choice = _forget_choice(mon, mid, next_gym(st))
        self._evo_asked = True
        try:
            if task[7] != self.EVO_PICK_MOVE:           # 'Stop learning?': 안 배울 거면 예, 배울 거면 아니오 (처음 질문으로)
                self.bridge.press("B" if choice else "A", hold=6, wait=40)
                return "" if choice else f"{mon.species} did not learn {MOVES[mid][0]} (its current moves are better)."
            if choice is None:
                self.bridge.press("B", hold=6, wait=40)
                return ""
            self._teach_forget(choice[1], self.mem.u32(G_MAIN_CB2))
            for _ in range(20):                         # 기술 화면이 닫히고 진화 화면으로 돌아올 때까지
                if self._evolving():
                    break
                self.bridge.wait(20)
        finally:
            self._evo_asked = False
        if any(mv.id == mid for mv in self.mem.state().party[task[10]].moves):
            return f"{mon.species} forgot {choice[0]} and learned {MOVES[mid][0]}."
        return ""

    def _gym_training_redirect(self, target: str) -> str:
        """피드백(game2/4): 이슬에게 진 뒤 24번도로 <-> 꽃님시티 경계에서 'go_to CeruleanCity' / 'go_to Route24' 만
        30분 반복 (훈련 레벨 미달, 다치지도 않음). 훈련이 끝나기 전엔 마을로 돌아가지 않고 다리 위로 (트레이너)"""
        from . import guide
        t = plain(target)
        if t in ("ROUTE3", "EAST", "MTMOON1F", "ROUTE4"):
            # 피드백(game1): 달맞이산에서 전멸 -> 회색시티로 돌아와 상처약 없이 ($2620) 바로 'go_to Route3'.
            # 동굴 앞에선 공략대로 상점부터
            st = self.mem.state()
            badges = getattr(st, "badges", ()) or ()
            if (st.map_name == "PewterCity" and "Boulder" in badges and "Cascade" not in badges
                    and not guide._hurt(st) and guide._potion_plan(st, "PewterCity_Mart")):
                item, n = guide._potion_plan(st, "PewterCity_Mart")
                return (f"(Mt. Moon has no Pokemon Center inside, so went to the Poke Mart first: buy {n} {item} there) "
                        + self.do_go_to("PewterCity_Mart"))
            return ""
        if t not in ("CERULEANCITY", "SOUTH", "CERULEANCITYGYM", "MISTY") or not guide.GYM_LOSSES.get("CeruleanCity_Gym"):
            return ""
        st = self.mem.state()
        if st.map_name != "Route24" or guide._misty_later(st) or not guide.gym_train_level(st, "CeruleanCity_Gym") or guide._hurt(st):
            return ""
        need = guide.gym_train_level(st, "CeruleanCity_Gym")
        return (f"(not back to Cerulean yet: train until your strongest Pokemon is Lv{need}, so went up the bridge "
                "toward Route 25, where trainers battle you) " + self.do_go_to("Route25"))

    def go_and_act(self, target: str) -> str:
        """do_go_to 로 간 뒤 거기서 할 일까지: 나무 자르기, 퀴즈/동상 답하기, 물건 받기, 관장에게 말 걸기.
        피드백(game3): 홍련 체육관 퀴즈 앞에서 'learn forget SURF' -> 공략대로 기계까지 갔지만 답은 execute 의 go_to 에만
        있어서 퀴즈 글만 열고 끝, 두 번 반복. 공략대로 대신 가는 길 (do_go_to 안쪽 포함) 도 모두 이 함수를 쓴다"""
        self._acted, self._went = False, ""
        # 피드백 09:32 (에메랄드 game3 STUCK): 훈련할 곳에서 'learn' 을 고르면 공략의 다음 출구로 나가, 아지트 문만 드나들었다
        if entry_plan.DRILLS:
            st = self.mem.state()
            if out := self._cooltrainers(st) or self._drill_job(st) or self._push_boulders(st):
                self._acted = True
                return out
        out = self.do_go_to(target)
        if self._acted:                 # do_go_to 가 안에서 다른 곳으로 돌렸고 거기서 이미 했다
            return out
        self._acted = True
        target = self._went or target   # 'go_to PokeMart' 가 이 맵에 없어 공략의 사람/기계로 갔으면 거기서 할 일
        if "small tree" in out.lower() and "pressed A" in out:
            # 피드백(game2/3): 나무 앞에서 A 를 누른 뒤 'Would you like to CUT it?' YES/NO 에서 멈추고 'fight CUT' 등을
            # 반복. YES 가 기본 커서라 A 로 답하고 자르는 장면을 넘긴다 (나무 밖에서 A 는 아무 일도 안 함)
            st = self.mem.state()
            if any(mv.id == self.CUT_ID for m in st.party for mv in m.moves):
                for _ in range(3):
                    self.bridge.press("A", hold=6, wait=60)
                out += " Answered YES to CUT the tree (pressed A x3)."
        if "pressed A" in out:
            out += self._gift_mon_text(target) + self._island_talk(target) + self._hear_scene()
        if "sign or machine" in target.lower() and "pressed A" in out:
            out += self._mansion_switch_yes() + self._cinnabar_quiz(target)
        if "person" in target.lower() and "pressed A" in out:
            out += self._gift_talk()
        if "snorlax" in target.lower() and "pressed A" in out:
            out += self._wake_snorlax()
        if any(b in target.lower() for b in self.BOSSES) and "pressed A" in out:
            # 피드백(game1/2/4): 독수에게 말을 건 뒤 대사가 여러 장이라 'go_to Koga' (A 한 번) 를 6번 되풀이 -> 막힘 신고.
            # 배틀이 시작될 때까지 A 로 대사를 넘긴다
            for i in range(20):
                if self.mem.state().in_battle:
                    out += f" Pressed A through the leader's text ({i}x): the BATTLE started, use fight."
                    break
                self.bridge.press("A", hold=6, wait=50)
        return out

    def execute(self, name: str, args: dict) -> str:
        self._idle_pick, self._real_move = False, ""
        self.set_doing(self.describe(name, args))
        evo = self._finish_evolution()
        if evo:
            return evo + "Continue with your plan."
        if name != "go_to":
            self._nav_in_battle = False
        last = getattr(self, "_last_state", None)
        scene = (self._refuse_bill(last) or self._hall_of_fame(last) or self._island_scene(last)) if last is not None else ""
        if scene:
            return scene + "Continue with your plan."
        if last is not None and name not in ("fight", "catch", "run_away", "switch", "heal", "learn"):
            self._last_state = None
            self._begin_plan(last)
            pc = self._viewer_pc(last) or self._pc_hook(last)
            if pc:
                return pc
            self._legend_watch(last)
        if name not in self.TOOL_METHODS:
            raise ValueError(f"unknown tool {name}")
        return getattr(self, self.TOOL_METHODS[name])(args)

    # 도구 이름 -> 할 일. 인자를 확인하고 do_... 를 부른다
    TOOL_METHODS = {n: f"_tool_{n}" for n in ("press_buttons", "walk", "go_to", "fight", "run_away", "catch", "heal", "switch",
                                              "learn", "buy", "record_lesson", "update_notes")}

    def _tool_press_buttons(self, args: dict) -> str:
        buttons = args.get("buttons")
        if not isinstance(buttons, list) or not all(b in BUTTONS for b in buttons):
            raise ValueError("buttons must be a list of valid button names")
        stuck = self._press_idle_redirect(buttons)
        if stuck:
            return stuck
        st = self.mem.state()
        if (st.in_battle and "wild" in (st.battle_kind or "") and st.battle_player and st.battle_player.hp == 0
                and any(m.hp > 0 for m in st.party) and self._want_catch(st)):
            return "Your Pokemon fainted and B would run away from the one you want: " + self.do_switch("BEST")
        return self.do_press(buttons)

    def _tool_walk(self, args: dict) -> str:
        if args.get("direction") not in DIRECTIONS or not isinstance(args.get("steps"), int):
            raise ValueError("walk needs direction (UP/DOWN/LEFT/RIGHT) and integer steps")
        st = self.mem.state()
        if st.in_battle:
            # 피드백(3회차 game1 STUCK): 야생 배틀 중에 'walk UP' 만 6번 ('battle started' 만 되풀이) -> 이 턴을 싸운다
            return "walk does not work in a BATTLE, so you fight this turn first: " + self.do_fight("BEST")
        back = self.BACK_DOORS.get((st.map_name, st.x, st.y, args["direction"]))
        if back and self._find_route(back)[1] is not None:
            # 피드백(game1/2): 블루시티 경찰 집 뒷문 (31,8) 에서 'walk DOWN' -> 다시 집 안 -> 'go_to CeruleanCity' 왕복
            return (f"(walking {args['direction']} here goes back through the door you just came out of, so "
                    f"went to {back} as the plan says) " + self.do_go_to(back))
        redirect = (self._victory_road_hook() or self._walk_out_wrong_door(st)
                    or self._walk_into_exit_off_plan(st, args["direction"], args["steps"]))
        if redirect:
            return redirect
        start = self._position()
        out = self.do_walk(args["direction"], args["steps"])
        self._step_in(start)
        dbg = str(self.__dict__.get("_guided_dbg", ""))
        if " moved 0/" in out and dbg.startswith(("route6 hook", "victory road error")):
            out += f" [{dbg}]"            # 진단: 왜 풀숲 걷기가 안 켜졌는지 피드백에 남긴다
        return self._walk_blocked_twice(args["direction"], blocked=" moved 0/" in out) or out

    def _walk_blocked_twice(self, direction: str, blocked: bool) -> str:
        """피드백(game3): 6번도로 (19,29) 에서 막힌 'walk DOWN 9' 만 6번+ (공략은 go_to SOUTH, 경로도 있음).
        같은 자리에서 같은 방향이 두 번 막히면 공략의 RIGHT NOW 가 짚은 목표로 대신 간다"""
        here = (self._position(), direction) if blocked else None
        if here and getattr(self, "_walk_blocked", None) == here:
            guided = self._guided_now()
            if guided:
                self._walk_blocked = None
                return f"(walking {direction} is blocked here, so went to {guided} as the plan says) " + self.go_and_act(guided)
        self._walk_blocked = here
        return ""

    def _tool_go_to(self, args: dict) -> str:
        if not isinstance(args.get("target"), str) or not args["target"].strip():
            raise ValueError("go_to needs a target name from the Nearby list")
        if self.mem.state().in_battle:  # 피드백: 배틀 중 'go to PalletTown' -> 방향키가 배틀 메뉴 커서만 움직임
            # 피드백(game4 STUCK): 야생 ABRA 앞에서 'go_to PokeMart' 6번 (오류만 반복) -> 두 번째부터는 이 턴을 싸운다
            if self.__dict__.get("_nav_in_battle"):
                return ("go_to does not work in a BATTLE, so you fight this turn first (go there after it): "
                        + self.do_fight("BEST"))
            self._nav_in_battle = True
            raise ValueError("you are in a BATTLE: go_to does not work here. Use fight (move BEST) or, in a "
                             "wild battle, run_away")
        self._nav_in_battle = False
        # 피드백(4게임): 챔피언로드 안에선 바위 퍼즐이 먼저라 가방의 TM (썬더 SHOCK WAVE) 을 100번 넘게 못 가르침
        _, taught = self._teach_pending()
        if taught:
            return taught
        vr = self._victory_road_hook()
        if vr:
            return vr
        train = self._gym_training_redirect(args["target"])
        if train:
            return train
        target = self._mansion_statue_target(args["target"])
        out = self.go_and_act(target)
        if target != args["target"]:
            out = f"(the plan's statue is {target[len('sign or machine at '):]}, so went there instead) " + out
        return out

    def _tool_fight(self, args: dict) -> str:
        return self.do_fight(str(args.get("move", "BEST")))

    def _tool_run_away(self, args: dict) -> str:
        return self.do_run()

    def _tool_catch(self, args: dict) -> str:
        return self.do_catch()

    def _tool_heal(self, args: dict) -> str:
        return self.do_heal(str(args.get("item", "BEST")))

    def _tool_switch(self, args: dict) -> str:
        return self.do_switch(str(args.get("pokemon", "BEST")), by_model=True)

    def _tool_learn(self, args: dict) -> str:
        return self.do_learn(str(args.get("forget", "BEST")))

    def _tool_buy(self, args: dict) -> str:
        try:
            qty = int(args.get("quantity", 5))
        except (TypeError, ValueError):
            qty = 5
        return self.do_buy(qty, str(args.get("item") or ""))

    def _tool_record_lesson(self, args: dict) -> str:
        if not isinstance(args.get("lesson"), str) or not isinstance(args.get("situation"), str):
            raise ValueError("record_lesson needs situation and lesson strings")
        state = self.mem.state()
        lid = self.learn.lessons.add(args["lesson"], args["situation"], state.map_name,
                                     self.learn.context(state), int(args.get("replace_id") or 0))
        return f"Lesson #{lid} saved."

    def _tool_update_notes(self, args: dict) -> str:
        if not isinstance(args.get("notes"), str):
            raise ValueError("notes must be a string")
        return self.do_update_notes(args["notes"])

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

    def _witness(self, state: GameState) -> None:
        """사천왕 공책 (누가 누구를 쓰러뜨렸나) 과 체육관 턴 기록에 지금 순간을 남긴다. 행동이 끝날 때마다, 그리고 한 행동 안에서
        상대가 쓰러지고 다음 상대가 나올 때는 쓰러진 순간에도: 같은 종, 같은 레벨 두 마리면 나중에 보아서는 모른다"""
        try:
            learned = self.bossbook.observe(getattr(self, "_boss_prev", None), state)
            if learned:
                print("  [bossbook] " + "; ".join(learned))
                self.log(event="bossbook", actions=self.actions, learned=learned)
        except Exception as e:
            print(f"  [bossbook] 기록 중 오류: {type(e).__name__}: {e}")
        self._boss_prev = state
        self._note_gym_turn(state)

    def _forget_old_losses(self, state) -> None:
        """지난 판에서 진 기록이 새 판의 순서를 바꾸지 않게 (guide.drop_old_losses). 파일에서도 지운다"""
        from . import guide
        if state.in_battle or state.in_intro or not guide.drop_old_losses(state):
            return
        try:
            (self.workdir / "gym_losses.json").write_text(json.dumps(guide.GYM_LOSSES), encoding="utf-8")
        except OSError:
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
        elif R.name == "emerald" and self._intro_streak >= self.INTRO_CONFIRM and self._new_hoenn_game():
            state = self.mem.state()
            summary += "\n[system] A new game was started."
        try:
            notices, events = self.learn.after_action(state, summary, self.actions, self.__dict__.pop("_wiped", None))
        except Exception as e:  # 학습 기록(파일) 문제로 플레이 전체가 멈추면 안 된다
            print(f"  [learn] 기록 중 오류, 이번 행동은 건너뜀: {type(e).__name__}: {e}")
            self.learn.new_lessons, self.learn.tips_used = [], []
            notices, events = [], {"checkpoint": False, "whiteout": False, "stuck": False,
                                   "first_visit": False, "badge": False}
        self._witness(state)
        if not state.in_battle:
            self._sleep_seen = None
            self._matchup_swaps = set()       # 상대마다 한 번 교체는 배틀마다 새로 (다음 도전의 같은 상대도 다시 본다)
            self._switch_lock = None          # 방금 바꿔 넣은 포켓몬 기억: 남아 있으면 다음 도전의 같은 대면에서 교체를 막는다
            self._boss_sleep_tries = {}       # 재우기도: 안 지우면 한 번 진 상대에게는 다시 쓰지 않았다
        self._forget_old_losses(state)
        self.push_meter()
        party = [f"{m.species} Lv{m.level}" for m in state.party]
        self.log(event="state", actions=self.actions, map=state.map_name, x=state.x, y=state.y,
                 badges=len(state.badges), party=party, in_battle=state.in_battle)
        if events.get("stuck"):
            self.log(event="stuck", actions=self.actions, map=state.map_name, x=state.x, y=state.y,
                     recent=list(self.learn.progress.recent))
            self.report_stuck(state)
        self._highlight(state)
        self.report_status(state)
        state = self._legend_guard(state, notices)
        for _ in range(4):                       # 장면이 이어진다 (트럭 -> 엄마, 볼 고르기 -> 배틀)
            if not (scene := self._hoenn_scene(state)):
                break
            print(f"  [장면] {scene}")
            self.log(event="scene", actions=self.actions, what=scene)
            notices.append(f"[system] The scripted scene was played for you: {scene}.")
            state = self.mem.state()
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
                self.say_thought(text, next(((b.name, b.input) for b in resp.content if b.type == "tool_use"
                                             and isinstance(b.input, dict)), None))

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
                resp = self.call_claude([{"role": "user", "content": journal.REFLECT_PROMPT.replace("{game}", R.title) + draft}])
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
