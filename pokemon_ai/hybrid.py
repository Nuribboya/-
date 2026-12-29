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
import subprocess
import time
import urllib.error
import urllib.request
from collections import deque

from .agent import Agent, BUTTONS, DIRECTIONS
from .rom import R
from .journal import previous_advice

LOCAL_SYSTEM = """You are playing Pokemon FireRed (English, Game Boy Advance). Each turn you get a screenshot
and game state read from RAM. Choose exactly ONE action and answer ONLY with JSON in this form:
{"thought": "<one short sentence IN ENGLISH for stream viewers>", "tool": "go_to" or "walk" or "press_buttons" or "fight" or "run" or "catch" or "heal" or "switch" or "learn" or "buy",
 "target": a name from the Nearby list (for go_to), the move name or "BEST" (for fight), item (heal), Pokemon (switch),
   move to forget or "BEST"/"NONE" (learn), otherwise "",
 "direction": "UP"/"DOWN"/"LEFT"/"RIGHT" (for walk, otherwise "NONE"), "steps": 1-15 (for walk, otherwise 0),
 "buttons": ["A", ...] (for press_buttons, otherwise [])}
- go_to: BEST way to travel. Walks the whole route around walls to a Nearby target: a map edge ("NORTH",
  "SOUTH", "EAST", "WEST"), an exit's destination (e.g. "ViridianCity", "PalletTown_ProfessorOaksLab") or a
  person ("Mom", "Professor Oak": you will face them and press A). Use it instead of guessing directions.

- walk: move in the overworld. x grows to the RIGHT, y grows DOWNWARD. Moving 0 tiles means blocked.
- press_buttons: A = talk / confirm / advance text, B = cancel, START = menu, arrows move menu cursors.
- fight (IN BATTLE): use a move. target = the BEST MOVE name from the Advice (or "BEST"). The menu cursor is
  handled for you. Then press A to read the battle text.
- run (IN A WILD BATTLE): run away. Not possible against trainers.
- catch (IN A WILD BATTLE): throw a Poke Ball. Weaken it first (HP below half), do not knock it out.
- heal (IN BATTLE): target = POTION or "BEST": heals your active Pokemon. switch (IN BATTLE): target = a party
  Pokemon or "BEST". learn: when asked to delete a move, target = the move to forget, "BEST" or "NONE".
- buy (INSIDE A POKE MART): buys Poke Balls; steps = how many (5).
Follow the STORY GOAL. If a dialog box is open, press A to advance it. Do not repeat an action that just failed;
try a different direction instead. Use the "Nearby" list: it gives exact positions of people, items and EXITS.
When a Nearby entry says "walk: LEFT 4, UP 3", that is a route that goes AROUND walls and fences: use go_to
with that target and the whole route is walked for you. The "Advice" lines are computed from the game's real type chart and
your bag: in battle use the BEST MOVE it names, switch when it says Danger, heal when it says HP is low, and catch
the Pokemon it says to catch (weaken first, then throw a Poke Ball). When the game asks to delete a move for a new
one, or you have a TM/HM to teach, do exactly what the Advice says (which move to forget, or to stop learning).
In the thought, say "super effective" or "weak to" ONLY when the Advice marks that move SUPER EFFECTIVE: viewers know the types.
"MAP EDGE NORTH -> Route1" is how you leave a town toward the next route.
To leave a building, walk onto the EXIT tile (doors at the bottom: keep walking DOWN onto it).
To talk to someone or take a Poke Ball: walk next to it, walk 1 step toward it to face it, then press A."""

# Ollama 의 format(JSON 스키마)으로 답을 강제한다: 작은 모델도 항상 실행 가능한 형태로 답한다
ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        # 피드백: 생각이 길어 답 길이 제한(num_predict)에 잘림 -> '{"thought": "' 만 남고 행동이 없음
        "thought": {"type": "string", "maxLength": 200},
        "tool": {"type": "string", "enum": ["go_to", "walk", "press_buttons", "fight", "run", "catch", "heal", "switch",
                                             "learn", "buy"]},
        "target": {"type": "string"},
        "direction": {"type": "string", "enum": DIRECTIONS + ["NONE"]},
        "steps": {"type": "integer"},
        "buttons": {"type": "array", "items": {"type": "string", "enum": BUTTONS}},
    },
    # 피드백: target 이 필수가 아니라서 'go_to' 만 하고 목표를 빼먹음 -> 행동 없음이 몇 시간 반복
    "required": ["thought", "tool", "target", "direction", "steps", "buttons"],
}

# 노트가 없을 때(처음 시작) 쓰는 기본 계획. 무료 모드에선 코치가 없어서 이게 첫 목표가 된다
DEFAULT_PLAN = """Opening plan for Pokemon FireRed (follow in order, cross off what is done):
1. In your bedroom (PalletTown_PlayersHouse_2F) the stairs are in the top-right corner. Walk onto them to go down.
2. On the first floor, walk to the door at the bottom of the room to go outside.
3. In Pallet Town, walk NORTH to the top edge of town toward Route 1. Professor Oak will stop you; press A through his talk.
4. In Oak's lab, choose the starter Poke Ball your play style names (Bulbasaur x=8, Squirtle x=9, Charmander x=10), then press A through the rival battle.
5. Go north through Route 1 to Viridian City, visit the Poke Mart, and bring Oak's Parcel back to Oak in Pallet Town."""

if R.name == "emerald":
    LOCAL_SYSTEM = (LOCAL_SYSTEM.replace("FireRed", "Emerald").replace("PalletTown_ProfessorOaksLab", "LittlerootTown_ProfessorBirchsLab")
                    .replace("ViridianCity", "OldaleTown").replace("Professor Oak", "Professor Birch"))
    DEFAULT_PLAN = """Opening plan for Pokemon Emerald: follow the STORY GOAL.
1. Meet your rival next door, then help Professor Birch on Route 101 and take your first Pokemon.
2. Beat your rival on Route 103, get the Pokedex in Professor Birch's lab, then go west to Petalburg City."""

COACH_INTRO = """[You are the COACH this time]
A small local model running on the player's GPU plays most of the game by following your notes.
You were called because: {reason}
Recent actions by the local model (oldest first):
{recent}

The [STORY GOAL] in the briefing is chosen automatically from the game's progress flags; plan toward it.
Take over for a few turns if needed. Record lessons for anything reusable (record_lesson). Before you leave,
make sure your notes (update_notes) contain a SHORT, CONCRETE plan the small model can follow step by step:
where to go (direction, coordinates, exits from the map memory), what to press, what to avoid."""


class LocalModelError(RuntimeError):
    pass


LOCAL_RETRIES = 10  # 로컬 모델 오류 때 다시 시도하는 횟수 (최대 약 6분 기다림)


class OllamaModel:
    """Ollama 의 /api/chat 호출 (이미지 + 도구 호출). 표준 라이브러리만 사용."""

    def __init__(self, model: str, url: str = "http://127.0.0.1:11434", timeout: float = 300, think: bool | None = False,
                 num_ctx: int = 4096, num_predict: int = 400):
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.think = think
        self.num_ctx = num_ctx  # 문맥 크기: 작을수록 그래픽 메모리를 덜 씀 (한 턴 프롬프트는 보통 2~3천 토큰)
        # 답(JSON 한 줄)의 최대 길이. thinking 모델이 생각만 길게 하다 문맥을 다 쓰는 것도 막는다
        self.num_predict = num_predict
        self.answers: list[tuple] = []      # 최근 답들: (걸린 초, 불러오기, 읽기, 쓰기, 읽은 토큰, 쓴 토큰)
        self._gpu, self._gpu_at = "", 0.0

    def _note_time(self, took: float, resp: dict) -> None:
        sec = lambda k: (resp.get(k) or 0) / 1e9
        self.answers.append((took, sec("load_duration"), sec("prompt_eval_duration"), sec("eval_duration"),
                             resp.get("prompt_eval_count") or 0, resp.get("eval_count") or 0))
        del self.answers[:-40]

    def _gpu_share(self) -> str:
        """모델이 그래픽카드에 얼마나 올라가 있나 (100% 아래면 나머지는 CPU 가 해서 크게 느려진다). 10분에 한 번만 묻는다"""
        if not self._gpu_at or time.time() - self._gpu_at > 600:
            self._gpu, self._gpu_at = "", time.time()
            try:
                with urllib.request.urlopen(self.url + "/api/ps", timeout=2) as r:
                    m = next(m for m in json.loads(r.read())["models"] if m.get("name", "").startswith(self.model))
                self._gpu = f", GPU {m.get('size_vram', 0) / m['size']:.0%}"
            except (OSError, ValueError, LookupError, StopIteration, TypeError, AttributeError):
                pass
            self._gpu += self._card_note()
        return self._gpu

    @staticmethod
    def _card_note() -> str:
        """피드백(12-25): 모델은 100% 그래픽카드에 있는데 1초에 9토큰만 씀 (줄 서기는 2초뿐). 다른 프로그램이 카드를 쓰는지,
        뜨거워서 느려졌는지, 메모리가 꽉 찼는지 본다. NVIDIA 가 아니면 빈칸. 프로그램 이름은 적지 않는다 (공개되는 보고서)"""
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,clocks.sm,clocks.max.sm,temperature.gpu,"
                                  "memory.used,memory.total,power.draw,power.limit", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            busy, mhz, top, heat, used, total, watt, limit = [v.strip() for v in out.splitlines()[0].split(",")]
            return f" (card: busy {busy}%, {mhz}/{top} MHz, {heat} C, memory {used}/{total} MB, {watt}/{limit} W)"
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return ""

    def time_note(self) -> str:
        """피드백(12-25): 행동은 빨라졌는데 AI 답이 4.9초 -> 11초. 줄을 선 것인지 그래픽카드가 느려진 것인지 나눠 본다"""
        if not self.answers:
            return ""
        took, load, read, write, r_tok, w_tok = (sum(c) / len(self.answers) for c in zip(*self.answers))
        queue = max(took - load - read - write, 0)
        return (f" | model: {took:.1f}s per answer = queue {queue:.1f} + load {load:.1f} + read {read:.1f} ({r_tok:.0f} tokens)"
                f" + write {write:.1f} ({w_tok:.0f} tokens){self._gpu_share()}")

    temperature = 0.3  # 판마다 다르게 (성격별) 바뀐다

    max_chars: int | None = None  # 문맥 초과가 한 번 나면 그 뒤 프롬프트를 이 길이 안으로 줄인다

    # 줄여도 되는 순서 (앞쪽부터 뺀다). 게임 상태/목표/지시는 끝까지 남긴다
    DROPPABLE = ("[Advice from previous run]", "[Lessons]", "[COACH PLAN]",
                 "[Your recent actions]")

    @classmethod
    def shrink(cls, text: str, limit: int) -> str:
        """프롬프트를 limit 글자 안으로: 긴 줄 자르기 -> 덜 중요한 블록 빼기 -> 가운데 자르기."""
        if len(text) <= limit:
            return text
        text = "\n".join(ln if len(ln) <= 200 else ln[:197] + "..." for ln in text.split("\n"))
        blocks = text.split("\n\n")
        for head in cls.DROPPABLE:
            if len("\n\n".join(blocks)) <= limit:
                break
            blocks = [b for b in blocks if not b.lstrip().startswith(head)]
        text = "\n\n".join(blocks)
        if len(text) > limit:
            half = max(limit // 2 - 20, 0)
            text = text[:half] + "\n...(cut)...\n" + text[-half:]
        return text

    ANSWER_TOKENS = 180      # 생각 200자 + 행동 JSON 이 들어갈 만큼

    def _make_room(self, resp: dict, asked: int) -> None:
        """피드백(game2): 답이 273자에서 '..., "buttons' 로 잘림 (done_reason=length). 답 길이 제한 (400) 이 아니라 프롬프트가
        문맥 4096 을 거의 다 채운 것 -> 모자란 만큼 다음 질문을 줄인다. 같은 긴 질문이면 몇 번이고 잘린다"""
        if resp.get("done_reason") != "length":
            return
        wrote = resp.get("eval_count") or len((resp.get("message") or {}).get("content") or "") // 4
        if wrote < min(self.ANSWER_TOKENS, self.num_predict):
            self.max_chars = max(asked - (self.ANSWER_TOKENS - wrote) * 4, 800)
            print(f"  [로컬] 답할 자리가 모자라 잘림 ({wrote}토큰) -> 다음부터 질문을 {self.max_chars}자로")

    def chat(self, system: str, user_text: str, image_b64: str | None, _shrinks: int = 0) -> dict:
        if self.max_chars:
            user_text = self.shrink(user_text, self.max_chars)
        user = {"role": "user", "content": user_text}
        if image_b64:
            user["images"] = [image_b64]
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, user],
            "format": ACTION_SCHEMA,
            "stream": False,
            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx, "num_predict": self.num_predict},
        }
        if self.think is not None:
            body["think"] = self.think
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                resp = json.loads(r.read().decode())
            self._note_time(time.time() - t0, resp)
            self._make_room(resp, len(user_text))
            return resp
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if self.think is not None and "think" in detail.lower():
                # 생각 모드를 지원하지 않는 모델: think 설정 없이 다시
                print(f"  [로컬] 이 모델은 생각 모드 설정을 지원하지 않아 기본값으로 다시 요청합니다 ({detail[:80]})")
                self.think = None
                return self.chat(system, user_text, image_b64)
            m = re.search(r"request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)", detail)
            if m and _shrinks < 3:
                # 피드백(game2/game4 CRASH): 달맞이산처럼 출구 경로가 긴 곳에서 프롬프트가 4096 토큰을 넘어 AI 가 꺼짐.
                # 넘친 만큼(+여유) 글자를 줄여 다시 묻고, 그 길이를 기억해 다음 턴부터 미리 줄인다
                need, have = int(m.group(1)), int(m.group(2))
                cut = (need - have + 250) * 4
                self.max_chars = max(len(user_text) - cut, 800)
                print(f"  [로컬] 프롬프트가 문맥({have})보다 길어 {len(user_text)} -> {self.max_chars}자로 줄여 다시 요청")
                return self.chat(system, user_text, image_b64, _shrinks + 1)
            raise LocalModelError(f"Ollama 오류 {e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LocalModelError(f"Ollama({self.url})에 연결할 수 없습니다: {e}. `ollama serve` 가 켜져 있는지, "
                                  f"`ollama pull {self.model}` 을 했는지 확인하세요.") from e


_NL_WALK = re.compile(r"\b(?:walk|move|go|head|step)\w*\s+(up|down|left|right)\w*(?:\D{0,12}?(\d+))?", re.I)
_NL_PRESS = re.compile(r"\bpress\w*\s+((?:(?:A|B|START|SELECT|UP|DOWN|LEFT|RIGHT|L|R)\b(?:\s*(?:,|and|then))*\s*)+)", re.I)


COMPASS = {"UP": "NORTH", "DOWN": "SOUTH", "LEFT": "WEST", "RIGHT": "EAST"}


def _from_obj(obj: dict) -> tuple[str, dict] | None:
    tool = obj.get("tool") or obj.get("name")
    if tool == "fight":
        return "fight", {"move": str(obj.get("target") or obj.get("move") or "BEST").strip() or "BEST"}
    if tool in ("run", "run_away"):
        return "run_away", {}
    target = str(obj.get("target") or "").strip()
    if tool == "catch":
        return "catch", {}
    if tool == "heal":
        return "heal", {"item": target or str(obj.get("item") or "BEST")}
    if tool == "switch":
        return "switch", {"pokemon": target or str(obj.get("pokemon") or "BEST")}
    if tool == "learn":
        return "learn", {"forget": target or str(obj.get("forget") or "BEST")}
    if tool == "buy":
        return "buy", {"quantity": obj.get("steps") or obj.get("quantity") or 5}
    args = obj.get("arguments") or obj.get("parameters") or obj.get("args")
    if tool in ("walk", "press_buttons", "go_to") and isinstance(args, dict):
        return tool, args
    if tool == "go_to" and str(obj.get("target", "")).strip():
        return "go_to", {"target": str(obj["target"]).strip()}
    if tool == "go_to":  # 목표를 빼먹음: 생각 문장('I'll goto NORTH') 이나 방향에서 찾는다
        m = re.search(r"\bgo_?\s?to\s+(?:the\s+)?([A-Za-z][\w'.]*(?:\s+(?:Oak|City|Town|Mart|Lab|EDGE\s+\w+))?)",
                      str(obj.get("thought", "")), re.I)
        if m:
            return "go_to", {"target": m.group(1).rstrip(".,!'")}
        d = str(obj.get("direction", "")).upper()
        if d in COMPASS:
            return "go_to", {"target": COMPASS[d]}
    if tool == "walk" and str(obj.get("direction", "NONE")).upper() in DIRECTIONS:
        return "walk", {"direction": obj["direction"], "steps": obj.get("steps", 1) or 1}
    if tool == "press_buttons" and obj.get("buttons"):
        return "press_buttons", {"buttons": obj["buttons"]}
    if tool is None and "direction" in obj and str(obj["direction"]).upper() in DIRECTIONS:
        return "walk", {"direction": obj["direction"], "steps": obj.get("steps", 1) or 1}
    if tool is None and obj.get("buttons"):
        return "press_buttons", {"buttons": obj["buttons"]}
    return None


def parse_action(resp: dict) -> tuple[str, tuple[str, dict] | None]:
    """Ollama 응답에서 (시청자용 한 문장, (행동 이름, 인자)) 추출.
    순서: JSON 답(format 강제) -> 도구 호출 -> 글 속 JSON -> 글 속 영어 표현("press A", "walk down 3")."""
    msg = resp.get("message") or {}
    text = (msg.get("content") or "").strip()

    # 1) format 으로 강제한 JSON 답
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        obj = None
    if isinstance(obj, dict):
        thought = str(obj.get("thought", "")).strip()
        act = _from_obj(obj)
        if act:
            return thought, act
        text = thought or text
    elif text.startswith("{"):
        # 잘린 JSON: 자막에는 생각 문장만 남기고, 행동은 아래 단계에서 찾는다
        m = re.search(r'"thought"\s*:\s*"((?:[^"\\]|\\.)*)', text)
        raw = text
        if m:
            text = m.group(1).strip()
        for c in (raw + "}", raw + '"}', raw + '"]}'):  # 끝만 잘린 경우 닫아서 다시 시도
            try:
                o = json.loads(c)
            except json.JSONDecodeError:
                continue
            if isinstance(o, dict) and (act := _from_obj(o)):
                return text, act
        # 끝까지 쓴 칸만 모은다: '{..., "tool": "fight", "target": "STRENGTH", "direction": "NONE", "steps": 0, "buttons'
        after = raw[m.end():] if m else raw
        got = dict(re.findall(r'"(tool|target|direction)"\s*:\s*"([^"]*)"', after))
        if "target" in got or got.get("tool") in ("run", "catch"):
            steps = re.search(r'"steps"\s*:\s*(\d+)\s*,', after)
            if act := _from_obj({**got, "steps": int(steps.group(1)) if steps else 0, "thought": text}):
                return text, act
        mt = re.search(r'"tool"\s*:\s*"(walk|press_buttons)"', raw)
        md = re.search(r'"direction"\s*:\s*"(UP|DOWN|LEFT|RIGHT)"', raw)
        ms = re.search(r'"steps"\s*:\s*(\d+)', raw)
        mb = re.search(r'"buttons"\s*:\s*\[([^\]]*)', raw)
        if mt and mt.group(1) == "walk" and md:
            return text, ("walk", {"direction": md.group(1), "steps": int(ms.group(1)) if ms else 1})
        if mt and mt.group(1) == "press_buttons" and mb:
            buttons = re.findall(r'"([A-Z]+)"', mb.group(1))
            if buttons:
                return text, ("press_buttons", {"buttons": buttons})
        if _NL_PRESS.search(text) or _NL_WALK.search(text):
            raw_text = text  # 생각 문장 속 영어 표현으로 찾기
            text = raw_text

    # 2) 도구 호출
    for call in msg.get("tool_calls") or []:
        fn = call.get("function") or {}
        name, args = fn.get("name"), fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                continue
        if name in ("walk", "press_buttons", "go_to", "fight", "run_away", "catch", "heal", "switch", "learn",
                    "buy") and isinstance(args, dict):
            return text, (name, args)

    # 3) 글 속에 섞인 JSON
    candidates = re.findall(r"\{[^{}]*\}", text)
    if "{" in text and "}" in text:
        candidates.insert(0, text[text.index("{"): text.rindex("}") + 1])
    for c in candidates:
        try:
            o = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(o, dict) and (act := _from_obj(o)):
            return text, act

    # 4) 글로만 답한 경우: "Press A to ...", "walk down 3 tiles"
    m = _NL_PRESS.search(text)
    if m:
        buttons = re.findall(r"START|SELECT|UP|DOWN|LEFT|RIGHT|\bA\b|\bB\b|\bL\b|\bR\b", m.group(1), re.I)
        if buttons:
            return text, ("press_buttons", {"buttons": [b.upper() for b in buttons]})
    m = _NL_WALK.search(text)
    if m:
        return text, ("walk", {"direction": m.group(1).upper(), "steps": int(m.group(2) or 1)})
    return text, None


def clean_args(name: str, args: dict) -> dict:
    """작은 모델이 낸 인자를 실행 가능한 형태로 다듬는다 (대소문자, 숫자 문자열, 개수 제한)."""
    if name == "go_to":
        return {"target": str(args.get("target", "")).strip()[:60]}
    if name == "fight":
        return {"move": str(args.get("move", "BEST")).strip()[:20] or "BEST"}
    if name in ("run_away", "catch"):
        return {}
    if name == "heal":
        return {"item": str(args.get("item", "BEST")).strip()[:20] or "BEST"}
    if name == "switch":
        return {"pokemon": str(args.get("pokemon", "BEST")).strip()[:20] or "BEST"}
    if name == "learn":
        return {"forget": str(args.get("forget", "BEST")).strip()[:20] or "BEST"}
    if name == "buy":
        try:
            q = int(args.get("quantity", 5))
        except (TypeError, ValueError):
            q = 5
        return {"quantity": max(1, min(q, 20))}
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
    _same = 0
    def __init__(self, bridge, local: OllamaModel, claude_every: int = 100, coach_turns: int = 8,
                 local_only: bool = False, local_temp: float | None = None, **kwargs):
        super().__init__(bridge, **kwargs)
        self.local = local
        # 무작위성: 직접 준 값 > 성격별 값 > 기본 0.3. 같은 화면에서도 판마다 선택이 갈리게
        if local_temp is not None:
            local.temperature = local_temp
        elif self.persona:
            local.temperature = self.persona.temperature
        self.claude_every = claude_every
        self.coach_turns = coach_turns
        self.local_only = local_only
        self.local_calls = 0
        self.recent: deque[str] = deque(maxlen=10)

    def _local_prompt(self, notices: list[str]) -> tuple[str, str]:
        state = self._asked = self.mem.state()
        lessons = self.learn.lessons.relevant(state.map_name, self.learn.context(state), limit=3)
        from .learning import LessonBook
        from .guide import goal_text
        goal = goal_text(state)
        # 기본 오프닝 계획은 자동 공략과 겹치므로, 코치가 계획을 고쳐 쓴 경우에만 보여 준다
        coach_plan = self.notes if (not goal or self.notes.strip() != DEFAULT_PLAN.strip()) else ""
        parts = [
            self.style_block().strip(),
            f"[STORY GOAL - do this now]\n{goal}" if goal else "",
            f"[COACH PLAN]\n{coach_plan}" if coach_plan else "",
            f"[Advice from previous run]\n{previous_advice(self.workdir, 500) or '(none)'}",
            f"[Lessons]\n{LessonBook.format(lessons, self.learn.who)}",
            "[Your recent actions]\n" + ("\n".join(f"- {r}" for r in self.recent) or "(none)"),
        ]
        if notices:
            parts.append("\n".join(f"*** {n}" for n in notices))
        self._ahead_tip(state)
        parts.append(f"[Game state]\n{state.summary()}")
        if not state.in_battle and not state.in_intro:
            tried = self.learn.tile_notes(state)
            if tried:
                parts.append(tried)
            parts.append(self.learn.maps.describe(state.map_name, state.x, state.y, rx=5, ry=4))
        parts.append("Call exactly one tool now.")
        return "\n\n".join(x for x in parts if x), self.screenshot_b64()

    def _coach(self, max_actions: int, reason: str, turns: int) -> str:
        print(f"\n=== Claude 코치 호출: {reason} (최대 {turns}턴) ===")
        self.caption_label = f"Claude coach ({self.model.replace('claude-', '')})"
        recent = "\n".join(f"- {r}" for r in self.recent) or "(none yet)"
        status = self.claude_episode(max_actions, turns, intro=COACH_INTRO.format(reason=reason, recent=recent))
        print(f"  [usage] Claude 호출 {self.claude_calls}회, 로컬 호출 {self.local_calls}회, 토큰 {self.usage}")
        return status

    def _fighting(self) -> bool:
        try:
            return bool(self.mem.state().in_battle)
        except Exception:
            return False

    def _ask_local(self, user_text: str, image) -> dict:
        """로컬 모델에게 한 번 묻는다. Ollama 가 잠깐 죽거나(그래픽 메모리, 재시작, 업데이트) 늦으면 기다렸다 다시.
        AI 를 끄지 않는다"""
        for attempt in range(LOCAL_RETRIES):
            self.set_doing(f"waiting for the local model (try {attempt + 1})")
            try:
                t0 = time.time()
                resp = self.local.chat(LOCAL_SYSTEM, user_text, image)
                self.last_reply_s = time.time() - t0
                self.think_s += self.last_reply_s
                print(f"  [로컬] 응답 {self.last_reply_s:.1f}초")
                return resp
            except LocalModelError as e:
                if attempt == LOCAL_RETRIES - 1:
                    print(f"  [로컬 오류] {e}")
                    raise
                wait = min(10 * (attempt + 1), 60)
                print(f"  [로컬 오류] {str(e)[:160]} -> {wait}초 뒤 다시 ({attempt + 1}/{LOCAL_RETRIES - 1})")
                self.caption("say", "Waiting for the local model to come back...")
                time.sleep(wait)

    def _keep_full(self, line: str) -> None:
        """피드백에 싣는 긴 기록 (최근 8개)"""
        full = self.__dict__.setdefault("recent_full", [])
        full.append(line)
        del full[:-8]

    def _note_bad_reply(self, resp: dict, fails: int) -> None:
        """올바른 행동이 아닌 답을 화면, 상태, 피드백에 남긴다. 피드백: game2 가 몇 시간 동안 '로컬 모델 기다리는 중' 만
        반복 (상태 보고도 안 됨)"""
        msg = resp.get("message") or {}
        said, why = msg.get("content") or "", resp.get("done_reason", "?")
        if not said.strip():
            thinking = msg.get("thinking") or ""
            print(f"  [로컬] 빈 답 (종료 이유: {why}, 생각 {len(thinking)}자"
                  f"{', 생각만 하다 끝남 -> --local-think off 확인' if thinking else ''})")
        bad = said.strip().replace("\n", " ")[:120]
        print(f"  [로컬] 올바른 행동을 내지 못함 ({fails}회 연속): {bad}")
        self.set_doing(f"local model gave no valid action ({fails} in a row): {bad[:40]}")
        # 피드백(game3): 표에는 '{"thought": "' 까지만 보여 무엇이 틀렸는지 알 수 없었다 -> 끝부분을 남긴다
        whole = " ".join(said.split())
        self._keep_full(f"(no valid action, {len(whole)} characters, {why}) ...{whole[-200:]}")
        try:
            self.report_status(self.mem.state(), force=True)
        except Exception:
            pass

    def _break_repeat(self, name: str, args: dict, out: str) -> None:
        """피드백(game1/game4): 배틀 안에서 'switch IVYSAUR' / 'fight ASTONISH' 가 같은 결과로 수백 번 반복되고 위치도
        그대로인데, 배틀 행동이라 막힘 알림도 안 뜸. 같은 행동+결과가 계속되면 글/질문 창일 수 있으니 A 로 넘겨 보고,
        막힘으로 보고한다 (화면 확인용)"""
        # 피드백(game1 STUCK, 상록숲): METAPOD HP 11->8->6->4 로 진행 중인데 'fight TACKLE' 결과 앞 100자가
        # '...(TACKLE PP 2' 에서 잘려 6번 같다고 봄 -> 결과 전체를 비교한다
        sig = (name, json.dumps(args, sort_keys=True), out)
        self._same = (self._same + 1) if sig == getattr(self, "_same_sig", None) else 1
        self._same_sig = sig
        # 피드백(game4): 전설 포켓몬에 볼을 던지는 건 매번 볼이 줄어드는 진행인데 결과 앞 100자가 같아 A x3 이 눌림
        # (A 는 FIGHT -> 기술이라 HP 32 프리저를 쓰러뜨릴 수 있다). 볼을 던진 결과는 반복으로 세지 않는다
        # 피드백(새 게임 4개, 13:42): 오프닝 글(오박사 전 안내/대사)은 A 를 계속 누르는 게 정답인데 결과 문구가 같아
        # 4판 모두 STUCK 로 보고됨. 인트로에서 버튼 누르기는 반복으로 세지 않는다
        if "Threw a " in out or (name == "press_buttons" and getattr(self, "_in_intro", False)):
            self._same = 1
        if self._same not in (6, 30):
            return
        try:
            for key in ("A", "A", "A"):
                self.bridge.press(key, hold=6, wait=40)
            self.recent.append(f"(system) the same action gave the same result {self._same} times: pressed A x3")
            self.report_stuck(self.mem.state())
        except Exception:
            pass

    def _coach_reason(self, events: dict, state, since_claude: int) -> tuple:
        """Claude 코치를 부를 까닭과 몇 턴 맡길지. 부를 일이 없으면 (None, 기본 턴)"""
        if events["stuck"]:
            return "STUCK ALERT: no progress for a while. Diagnose why and give a new concrete plan.", self.coach_turns
        if events["whiteout"]:
            return "WHITEOUT: all Pokémon fainted. Record why, then plan training/healing.", 4
        if events["badge"]:
            return "a new gym badge was just earned. Record what worked and plan the next objective.", 3
        if events["first_visit"]:
            return f"entered {state.map_name} for the first time. Plan how to get through it.", 3
        if since_claude >= self.claude_every:
            return f"periodic check after {since_claude} local actions. Verify progress and update the plan.", 3
        return None, self.coach_turns

    def run(self, max_actions: int = 1000) -> None:
        reason, turns = None, self.coach_turns
        first_time = not self.notes_path.exists()
        if first_time:
            self.do_update_notes(DEFAULT_PLAN)  # 처음: 기본 계획으로 시작 (무료 모드에선 이게 첫 목표)
        if first_time and not self.local_only:
            reason, turns = ("start of the run: your notes hold a default opening plan. Look at the screen, "
                             "then correct and refine the plan for the small model."), 4
        since_claude, fails = 0, 0
        notices: list[str] = []

        while self.actions < max_actions:
            if reason and not self.local_only:
                if self._coach(max_actions, reason, turns) == "clear":
                    return
                reason, since_claude, fails, notices = None, 0, 0, []
                continue
            reason = None

            if self._viewer_chat():
                state, notices, _ = self.after_action("viewers played through the YouTube chat")
                notices.append("Viewers just played this game through the chat, so your position, menus or battle may "
                               "have changed. Look at the state below and continue your plan from here.")
                if state.game_clear:
                    self.bridge.save_state(self.save_slot)
                    return
            notices = list(notices) + self._viewer_tick()
            # ---- 로컬 모델 한 턴 ----
            user_text, image = self._local_prompt(notices)
            self._who_base = f"Local {self.local.model}"
            self.caption("who", self._who_text())
            self.caption("think")
            resp = self._ask_local(user_text, image)
            self.local_calls += 1
            text, action = parse_action(resp)
            if text:
                print(f"[로컬] {text[:200]}")
                self.say_thought(text, action, getattr(self, "_asked", None))
            if action is None:
                self.check_update()  # 행동을 못 해도 새 버전은 받는다 (피드백: game2 가 옛 코드에 갇힘)
                fails += 1
                self._note_bad_reply(resp, fails)
                notices = ["Your last reply was NOT a valid action, so nothing happened. Reply with ONLY one JSON "
                           "object exactly as the instructions show (tool + its fields), nothing else."]
                if fails >= 3 and self.local_only and self._fighting():
                    # 배틀에서는 B 로 풀리지 않는다 -> 가장 좋은 기술로 싸운다
                    action = ("fight", {"move": "BEST"})
                elif fails >= 3:
                    if self.local_only:  # 코치가 없으면: B 한 번 (열린 메뉴/대화창 닫기) 하고 다시
                        try:
                            self.bridge.press("B")
                            self.recent.append("(system) pressed B after 3 invalid replies")
                        except Exception:
                            pass
                    else:
                        reason, turns = "the local model failed to produce a valid action 3 times in a row", 4
                    fails = 0
                if action is None:
                    continue
            name, args = action[0], clean_args(*action)
            try:
                out = self.execute(name, args)
                fails = 0
            except Exception as e:
                from .agent import _where
                out = f"Error: {e}{_where(e)}"
                fails += 1
                if fails >= 3:
                    reason, turns = f"the local model keeps making invalid actions (last: {name} {args})", 4
                    fails = 0
            print(f"  -> [로컬] {name}({json.dumps(args, ensure_ascii=False)}): {out}")
            self.caption("act", self.ON_PLAN if getattr(self, "_idle_pick", False) else self.describe(name, args))
            self.log(event="action", by="local", tool=name, input=args, result=out, thought=text[:500])
            self.recent.append(f"{name} {json.dumps(args)} -> {out[:100]}")
            # 피드백용 긴 기록 (모델에게 주는 recent 는 짧게 둔다): 실패 이유가 100자에서 잘려 안 보였다
            self._keep_full(f"{name} {json.dumps(args)} -> {out[:300]}")
            if not out.startswith("Error"):
                self.count_action()
            else:
                # 피드백(game2): 'heal' 오류만 반복 -> 행동이 세어지지 않아 업데이트 확인도 안 돌아 몇 시간 옛 코드로 막힘.
                # 오류여도 새 버전은 확인한다
                self.check_update()
            self._break_repeat(name, args, out)
            since_claude += 1

            state, notices, events = self.after_action(self.action_summary(name, args, out))
            self._in_intro = bool(getattr(state, "in_intro", False))
            if state.game_clear:
                print("\n*** 전당 등록 완료! 게임 클리어 ***")
                self.log(event="game_clear", actions=self.actions)
                self.bridge.save_state(self.save_slot)
                return
            if self.local_only:
                continue
            # 잘못된 행동이 이어져 이미 부르기로 했으면 (reason) 그 까닭을 지우지 않는다
            why, n = self._coach_reason(events, state, since_claude)
            if why:
                reason, turns = why, n

        print(f"\n최대 행동 수({max_actions})에 도달해 종료합니다. Claude 호출 {self.claude_calls}회, "
              f"로컬 호출 {self.local_calls}회. 진행 상황은 {self.workdir}/ 에 있습니다.")
