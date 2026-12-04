"""로컬 모델(내 그래픽 카드, Ollama) + Claude 코치 혼합 에이전트.

- 평소에는 로컬 비전 모델이 화면과 상태를 보고 walk / press_buttons 를 고른다 (API 요금 0원).
- 다음 순간에만 Claude 를 '코치'로 불러 몇 턴 직접 플레이하고, 교훈을 남기고, 로컬 모델이 따라갈 계획(노트)을 써 준다.
    막힘 경고, 전멸, 새 배지, 처음 가 보는 맵, 로컬 모델이 계속 엉뚱한 출력을 낼 때, 그리고 일정 행동마다 점검.
- --local-only 면 Claude 를 아예 부르지 않는다 (완전 무료, 대신 막히는 구간이 길어질 수 있음).

Ollama 설치 후:  ollama pull qwen3-vl:8b   (8GB 그래픽 카드면 8b, 빠듯하면 4b)
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections import deque

from .agent import Agent, BUTTONS, DIRECTIONS
from .journal import previous_advice

LOCAL_SYSTEM = """You are playing Pokémon FireRed (English, Game Boy Advance). Each turn you get a screenshot
and game state read from RAM. Call exactly ONE tool per turn.

- walk(direction, steps): move in the overworld. x grows to the RIGHT, y grows DOWNWARD. Moving 0 tiles means blocked.
- press_buttons(buttons): A = talk / confirm / advance text, B = cancel, START = menu, arrows move menu cursors.
  In battle, the menu is FIGHT (top-left) / BAG / POKéMON / RUN. Press A on FIGHT, then pick a move.
Follow the COACH PLAN. If a dialog box is open, press A to advance it. Do not repeat an action that just failed;
try a different direction instead. Before the tool call, write ONE short sentence IN ENGLISH saying what you
are doing and why (stream viewers read it)."""

LOCAL_TOOLS = [
    {"type": "function", "function": {
        "name": "walk",
        "description": "Walk 1-15 tiles in one direction in the overworld.",
        "parameters": {"type": "object", "properties": {
            "direction": {"type": "string", "enum": DIRECTIONS},
            "steps": {"type": "integer"}}, "required": ["direction", "steps"]}}},
    {"type": "function", "function": {
        "name": "press_buttons",
        "description": "Press GBA buttons in order (max 10). WAIT pauses half a second.",
        "parameters": {"type": "object", "properties": {
            "buttons": {"type": "array", "items": {"type": "string", "enum": BUTTONS}}},
            "required": ["buttons"]}}},
]

COACH_INTRO = """[You are the COACH this time]
A small local model running on the player's GPU plays most of the game by following your notes.
You were called because: {reason}
Recent actions by the local model (oldest first):
{recent}

Take over for a few turns if needed. Record lessons for anything reusable (record_lesson). Before you leave,
make sure your notes (update_notes) contain a SHORT, CONCRETE plan the small model can follow step by step:
where to go (direction, coordinates, exits from the map memory), what to press, what to avoid."""


class LocalModelError(RuntimeError):
    pass


class OllamaModel:
    """Ollama 의 /api/chat 호출 (이미지 + 도구 호출). 표준 라이브러리만 사용."""

    def __init__(self, model: str, url: str = "http://127.0.0.1:11434", timeout: float = 300, think: bool | None = None,
                 num_ctx: int = 4096):
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.think = think
        self.num_ctx = num_ctx  # 문맥 크기: 작을수록 그래픽 메모리를 덜 씀 (한 턴 프롬프트는 보통 2~3천 토큰)

    def chat(self, system: str, user_text: str, image_b64: str | None) -> dict:
        user = {"role": "user", "content": user_text}
        if image_b64:
            user["images"] = [image_b64]
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, user],
            "tools": LOCAL_TOOLS,
            "stream": False,
            "options": {"temperature": 0.3, "num_ctx": self.num_ctx},
        }
        if self.think is not None:
            body["think"] = self.think
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise LocalModelError(f"Ollama 오류 {e.code}: {e.read().decode(errors='replace')[:300]}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LocalModelError(f"Ollama({self.url})에 연결할 수 없습니다: {e}. `ollama serve` 가 켜져 있는지, "
                                  f"`ollama pull {self.model}` 을 했는지 확인하세요.") from e


def parse_action(resp: dict) -> tuple[str, tuple[str, dict] | None]:
    """Ollama 응답에서 (설명 텍스트, (도구 이름, 인자)) 추출. 도구 호출이 없으면 본문의 JSON 도 시도한다."""
    msg = resp.get("message") or {}
    text = (msg.get("content") or "").strip()
    for call in msg.get("tool_calls") or []:
        fn = call.get("function") or {}
        name, args = fn.get("name"), fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                continue
        if name in ("walk", "press_buttons") and isinstance(args, dict):
            return text, (name, args)
    # 작은 모델은 도구 호출 대신 JSON 을 글로 쓰는 경우가 있다
    candidates = re.findall(r"\{[^{}]*\}", text)  # 평평한 {...}
    if "{" in text and "}" in text:
        candidates.insert(0, text[text.index("{"): text.rindex("}") + 1])  # 중첩된 전체 {...}
    for c in candidates:
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        name = obj.get("name") or obj.get("tool")
        args = obj.get("arguments") or obj.get("parameters") or obj.get("args")
        if name in ("walk", "press_buttons") and isinstance(args, dict):
            return text, (name, args)
        if "direction" in obj:
            return text, ("walk", {"direction": obj["direction"], "steps": obj.get("steps", 1)})
        if "buttons" in obj:
            return text, ("press_buttons", {"buttons": obj["buttons"]})
    return text, None


def clean_args(name: str, args: dict) -> dict:
    """작은 모델이 낸 인자를 실행 가능한 형태로 다듬는다 (대소문자, 숫자 문자열, 개수 제한)."""
    if name == "walk":
        d = str(args.get("direction", "")).upper()
        try:
            steps = int(args.get("steps", 1))
        except (TypeError, ValueError):
            steps = 1
        return {"direction": d, "steps": max(1, min(steps, 15))}
    buttons = args.get("buttons", [])
    if isinstance(buttons, str):
        buttons = re.split(r"[\s,+]+", buttons)
    return {"buttons": [str(b).upper() for b in buttons if str(b).strip()][:10]}


class HybridAgent(Agent):
    def __init__(self, bridge, local: OllamaModel, claude_every: int = 100, coach_turns: int = 8,
                 local_only: bool = False, **kwargs):
        super().__init__(bridge, **kwargs)
        self.local = local
        self.claude_every = claude_every
        self.coach_turns = coach_turns
        self.local_only = local_only
        self.local_calls = 0
        self.recent: deque[str] = deque(maxlen=10)

    def _local_prompt(self, notices: list[str]) -> tuple[str, str]:
        state = self.mem.state()
        lessons = self.learn.lessons.relevant(state.map_name, self.learn.context(state), limit=3)
        from .learning import LessonBook
        parts = [
            f"[COACH PLAN]\n{self.notes}",
            f"[Advice from previous run]\n{previous_advice(self.workdir, 500) or '(none)'}",
            f"[Lessons]\n{LessonBook.format(lessons)}",
            "[Your recent actions]\n" + ("\n".join(f"- {r}" for r in self.recent) or "(none)"),
        ]
        if notices:
            parts.append("\n".join(f"*** {n}" for n in notices))
        parts.append(f"[Game state]\n{state.summary()}")
        if not state.in_battle:
            parts.append(self.learn.maps.describe(state.map_name, state.x, state.y, rx=5, ry=4))
        parts.append("Call exactly one tool now.")
        return "\n\n".join(parts), self.screenshot_b64()

    def _coach(self, max_actions: int, reason: str, turns: int) -> str:
        print(f"\n=== Claude 코치 호출: {reason} (최대 {turns}턴) ===")
        self.caption_label = f"Claude coach ({self.model.replace('claude-', '')})"
        recent = "\n".join(f"- {r}" for r in self.recent) or "(none yet)"
        status = self.claude_episode(max_actions, turns, intro=COACH_INTRO.format(reason=reason, recent=recent))
        print(f"  [usage] Claude 호출 {self.claude_calls}회, 로컬 호출 {self.local_calls}회, 토큰 {self.usage}")
        return status

    def run(self, max_actions: int = 1000) -> None:
        reason, turns = None, self.coach_turns
        if not self.local_only and not self.notes_path.exists():
            reason, turns = "start of the run: there is no plan yet. Look around and write the first plan.", 4
        since_claude, fails = 0, 0
        notices: list[str] = []

        while self.actions < max_actions:
            if reason and not self.local_only:
                if self._coach(max_actions, reason, turns) == "clear":
                    return
                reason, since_claude, fails, notices = None, 0, 0, []
                continue
            reason = None

            # ---- 로컬 모델 한 턴 ----
            user_text, image = self._local_prompt(notices)
            self.caption("who", f"Local {self.local.model}")
            self.caption("think")
            try:
                t0 = time.time()
                resp = self.local.chat(LOCAL_SYSTEM, user_text, image)
                print(f"  [로컬] 응답 {time.time() - t0:.1f}초")
            except Exception as e:
                print(f"  [로컬 오류] {e}")
                raise
            self.local_calls += 1
            text, action = parse_action(resp)
            if text:
                print(f"[로컬] {text[:200]}")
                self.caption("say", text)
            if action is None:
                fails += 1
                print(f"  [로컬] 올바른 행동을 내지 못함 ({fails}회 연속)")
                if fails >= 3:
                    reason, turns = "the local model failed to produce a valid action 3 times in a row", 4
                    fails = 0
                continue
            name, args = action[0], clean_args(*action)
            try:
                out = self.execute(name, args)
                fails = 0
            except Exception as e:
                out = f"Error: {e}"
                fails += 1
                if fails >= 3:
                    reason, turns = f"the local model keeps making invalid actions (last: {name} {args})", 4
                    fails = 0
            print(f"  -> [로컬] {name}({json.dumps(args, ensure_ascii=False)}): {out}")
            self.caption("act", self.describe(name, args))
            self.log(event="action", by="local", tool=name, input=args, result=out, thought=text[:500])
            self.recent.append(f"{name} {json.dumps(args)} -> {out[:100]}")
            if not out.startswith("Error"):
                self.count_action()
            since_claude += 1

            state, notices, events = self.after_action(self.action_summary(name, args, out))
            if state.game_clear:
                print("\n*** 전당 등록 완료! 게임 클리어 ***")
                self.log(event="game_clear", actions=self.actions)
                self.bridge.save_state(self.save_slot)
                return
            if self.local_only:
                continue
            if events["stuck"]:
                reason, turns = "STUCK ALERT: no progress for a while. Diagnose why and give a new concrete plan.", self.coach_turns
            elif events["whiteout"]:
                reason, turns = "WHITEOUT: all Pokémon fainted. Record why, then plan training/healing.", 4
            elif events["badge"]:
                reason, turns = "a new gym badge was just earned. Record what worked and plan the next objective.", 3
            elif events["first_visit"]:
                reason, turns = f"entered {state.map_name} for the first time. Plan how to get through it.", 3
            elif since_claude >= self.claude_every:
                reason, turns = f"periodic check after {since_claude} local actions. Verify progress and update the plan.", 3

        print(f"\n최대 행동 수({max_actions})에 도달해 종료합니다. Claude 호출 {self.claude_calls}회, "
              f"로컬 호출 {self.local_calls}회. 진행 상황은 {self.workdir}/ 에 있습니다.")
