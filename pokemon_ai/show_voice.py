"""AI 들의 목소리: 큰 화면의 AI 가 자기 생각을 소리 내어 말하고, 큰일이 생기면 다른 AI 가 끼어든다.

- 소리는 voice_worker.py (Kokoro, 무료, CPU) 가 따로 만들고 에뮬레이터가 낸다. 말하는 동안 음악은 저절로 작아진다.
  VOICE_SETUP.bat 을 한 번 실행해야 켜지고, 에뮬레이터 창에서 T = 목소리 끄기/켜기.
- 말하는 것은 AI 가 실제로 한 말(말풍선)과 아래에 적어 둔 대사뿐이다. 시청자의 채팅, 부탁, 이름은 읽지 않는다.
"""

from __future__ import annotations

import json
import queue
import random
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from . import voice_setup
from .show_story import Event, Track, nice_name

# 게임마다: 목소리, 빠르기, 효과 (순서 = SCOUT, TURBO, SAGE, GLITCH)
CAST = (("am_puck", 1.12, ""), ("am_fenrir", 1.28, ""), ("bm_george", 0.98, ""), ("af_bella", 1.18, "robot"))
QUIET, BOSS_QUIET = (20.0, 38.0), (7.0, 14.0)     # 초: 말이 끝나고 다음 생각을 말할 때까지
SMALL_GAP = 25.0                                  # 초: 작은 사건(진화, 포획, 전멸)으로 말한 뒤 쉬는 시간
STALE = 12.0                                      # 초: 이보다 오래된 말은 하지 않는다 (사건은 3배)
CHECK, AGAIN = 15.0, 300.0                        # 초: 설치됐는지 보는 간격, 고장 난 뒤 다시 해 보는 간격
SLOW = 60.0                                       # 초: 한마디에 이보다 오래 걸리면 고장으로 본다
LONG = 120                                        # 글자: 한 번에 말하는 길이

BIG = {"badge", "beat", "champion", "loss", "boss", "shiny"}
KIND = {"badge": "win", "beat": "win"}
# 자기 게임에서 일이 생겼을 때 하는 말. {foe} = 상대, {mon} = 포켓몬
OWN = (
    {"boss": ("{foe}! I have been waiting for this!", "Okay team, this is {foe}. Eyes open!", "It is {foe}! Everybody ready?"),
     "win": ("We did it! Goodbye, {foe}!", "{foe} is down! Did everyone see that?", "Yes! What a team! Where do we go next?"),
     "loss": ("Ouch. {foe} is really strong!", "Okay, now I know what {foe} can do.", "We lost, but I saw everything. Again!"),
     "wipeout": ("Oh no. Everybody fainted!", "Well, that road was not safe.", "Back to the Pokémon Center we go!"),
     "evolution": ("Look at that! Hello, {mon}!", "Wow, a {mon}! You look amazing!"),
     "catch": ("Welcome to the team, {mon}!", "A new friend! Hi, {mon}!"),
     "shiny": ("Wait. It is shining! It is shining!",),
     "champion": ("I am the Champion! Thank you, team!",)},
    {"boss": ("{foe}. Finally. Let's make this quick.", "Two minutes, {foe}. That is all you get.", "Move, {foe}. I have a record to break."),
     "win": ("Too easy. Next!", "Bye, {foe}. Somebody save that time!", "{foe}? Done. Why is everyone so slow?"),
     "loss": ("What? No! That did not count!", "{foe} got lucky. Again. Right now.", "Fine. I was just warming up."),
     "wipeout": ("No, no, no! That costs me minutes!", "Great. Now I have to walk back.", "Nobody saw that. Keep moving."),
     "evolution": ("{mon}! Now we hit even harder.", "About time. Let's go, {mon}!"),
     "catch": ("Got {mon}. Okay, keep moving.", "{mon}, you are on the team. Run!"),
     "shiny": ("Shiny? Okay. For this, I will stop.",),
     "champion": ("Champion! And I was in a hurry!",)},
    {"boss": ("{foe}. Stay calm, everyone. We have a plan.", "Slowly now. {foe} will make a mistake.", "We prepared for {foe}. Trust the plan."),
     "win": ("Patience wins. Well done, everyone.", "{foe} fought well. We fought better.", "Exactly as planned. Now, we heal."),
     "loss": ("Hmm. We were not ready for {foe}.", "A defeat is only a lesson. We train.", "I should have healed one turn earlier."),
     "wipeout": ("My fault. I pushed the team too far.", "Rest now. We will try again, slowly.", "This is why we carry potions."),
     "evolution": ("You have grown, {mon}. I am proud.", "Good things take time. Welcome, {mon}."),
     "catch": ("Welcome, {mon}. We will take care of you.", "Gently now. Good. {mon} is with us."),
     "shiny": ("Oh my. In all my years. A shiny one.",),
     "champion": ("Champion. You see? No need to hurry.",)},
    {"boss": ("{foe}? I had a dream about you. We danced.", "Hello, {foe}! I have no plan. Do you?", "Is this {foe}, or the bathroom?"),
     "win": ("I won? I pressed the wrong button!", "{foe} lost to me. Me! Call the news!", "My plan worked! I did not have a plan!"),
     "loss": ("Ha ha! We exploded! Let's do it again!", "{foe} won. Or did I lose on purpose?", "Error! Error! Too much {foe}!"),
     "wipeout": ("Everybody is sleeping. Is it bedtime?", "Oops. I think I broke the team.", "Beep. Restarting my friends."),
     "evolution": ("Who are you? Oh, {mon}! You got big!", "My Pokémon changed shape! Is that legal?"),
     "catch": ("I threw a ball and got a {mon}!", "{mon} lives in my pocket now."),
     "shiny": ("Is it my screen, or is it a new color?",),
     "champion": ("Champion? Me? Somebody check the code!",)},
)
# 다른 AI 에게 일이 생겼을 때 끼어드는 말. {who} = 그 AI
REACT = (
    {"win": ("Nice one, {who}! Teach me that!", "Great job, {who}! I am coming too!", "Wow, {who}! That looked fun!"),
     "loss": ("Oh no, {who}! You can do it!", "Next time, {who}! I believe in you!", "{who}, maybe try a new friend?"),
     "champion": ("{who} did it! That was amazing!",), "shiny": ("{who} found a shiny? I want to see!",)},
    {"win": ("Not bad, {who}. I would be faster.", "Finally, {who}! I was falling asleep.", "Okay, {who}. Now try to keep up."),
     "loss": ("Ha! Thanks for the free time, {who}!", "See you later, {who}. Much later.", "{who}, was that a speedrun of losing?"),
     "champion": ("What? {who} first? Check the clock!",), "shiny": ("{who}, does shiny mean faster? No? Bye.",)},
    {"win": ("Well played, {who}. Very well played.", "Good work, {who}. Now heal your team.", "I am impressed, {who}. Truly."),
     "loss": ("Slow down, {who}. Potions exist.", "I did say heal first, {who}.", "It happens, {who}. Train, then return."),
     "champion": ("Congratulations, {who}. You earned it.",), "shiny": ("Careful, {who}. Do not knock it out.",)},
    {"win": ("{who} won? Did {who} press my buttons?", "Good job, {who}! I clapped at a wall!", "Congratulations, {who}! I am so confused!"),
     "loss": ("{who}, welcome to my club! We have snacks!", "I also lose, {who}! It is my hobby!", "Did {who} lose? I was looking at a tree."),
     "champion": ("{who} is Champion? Is the game over? Hello?",), "shiny": ("{who}, trade it for my best rock!",)},
)

_WORDS = ((r"\bHP\b", "health"), (r"\bPP\b", "P P"), (r"\bLv\.?\s*(\d+)", r"level \1"), (r"\bvs\.?(?=\s)", "versus"),
          (r"(?i)\bMt\.", "Mount"), (r"(?i)\bLt\.", "Lieutenant"), (r"(?i)\bDept\.", "Department"), (r"(?i)\bCo\.", "Company"), (r"\bS\.S\.", "S S"),
          (r"\bB(\d)F\b", r"basement \1"), (r"\b(\d+)F\b", r"floor \1"), (r"(\d)\s*%", r"\1 percent"), (r"\bPok[eé]mon\b", "Pokémon"),
          (r"\bEXP\b", "experience"), (r"\bTM(\d+)\b", r"T M \1"), (r"\bHM(\d+)\b", r"H M \1"), (r"[_/]", " "), (r"&", " and "))


def spoken(text: str) -> str:
    """말풍선의 글을 소리 내어 읽을 말로. 첫머리 문장만, 길면 쉼표에서 끊는다. 읽을 수 없는 글이면 빈 글"""
    s = " ".join(str(text).split())
    if not re.search(r"[A-Za-z]{2}", s) or re.search(r"[^\x00-\x7fé–—’‘“”…]", s) or re.search(r"https?:|www\.|[{}<>|\\]", s):
        return ""
    s = s.replace("’", "'").replace("‘", "'").replace("…", "...").replace("“", "").replace("”", "").replace('"', "")
    s = re.sub(r"\s*[–—]\s*|\s+->?\s+", ", ", s)
    for a, b in _WORDS:
        s = re.sub(a, b, s)
    s = re.sub(r"\b[A-Z][A-Z']{3,}\b", lambda m: m.group(0).capitalize(), s)      # 전부 대문자인 이름은 한 자씩 읽을 수 있다
    s = " ".join(re.sub(r"[()\[\]*#~^`=+]", " ", s).split())
    out = ""
    for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", s):
        if out and len(out) + len(part) + 1 > LONG:
            break
        out = f"{out} {part}".strip()
    if len(out) > LONG:
        cut = max(out.rfind(c, 30, LONG) for c in ",;:")
        out = (out[:cut] if cut > 0 else out[:LONG].rsplit(" ", 1)[0]) + "."
    return out


@dataclass
class Line:
    game: int
    text: str
    born: float
    big: bool = False            # 사건에 대한 말 (화면에도 글로 보여 준다)
    path: str = ""
    seconds: float = 0.0
    id: int = 0


class Maker:
    """voice_worker.py 와 주고받는다. 답은 다른 스레드가 읽어 줄에 넣으므로 방송 화면은 기다리지 않는다"""

    def __init__(self, root: Path):
        self.p = subprocess.Popen(voice_setup.command(root), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, encoding="utf-8", creationflags=voice_setup.LOW)
        self.got: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.p.stdout:
            try:
                self.got.put(json.loads(line))
            except ValueError:
                pass
        self.got.put({"gone": True})

    def ask(self, line: Line) -> None:
        voice, speed, effect = CAST[line.game % len(CAST)]
        self.p.stdin.write(json.dumps({"id": line.id, "text": line.text, "voice": voice, "speed": speed, "effect": effect}) + "\n")
        self.p.stdin.flush()

    def close(self) -> None:
        for f in (self.p.stdin.close, self.p.kill, self.p.wait):
            try:
                f()
            except OSError:
                pass


class Voice:
    def __init__(self, link, root: Path, maker=Maker, rng: random.Random | None = None):
        self.link, self.root, self._maker, self.rng = link, Path(root), maker, rng or random.Random()
        self.maker = None
        self.ready = False                        # 목소리 프로그램이 준비됐는지
        self.lines: list[Line] = []               # 할 말 (앞에서부터)
        self.making: Line | None = None
        self.made: Line | None = None
        self.asked_at = self.started = 0.0
        self.now: Line | None = None              # 지금 (또는 마지막으로) 하고 있는 말
        self.until = 0.0                          # 지금 말이 끝나는 시각
        self.next_at: float | None = None         # 다음 생각을 말할 시각
        self.small_at = -1e9
        self.said: dict[int, str] = {}            # 게임마다 마지막으로 말한 생각
        self.heard: dict[int, tuple[str, float]] = {}   # 게임마다 지금 말풍선과 그것이 나온 시각
        self.used: dict[tuple, list] = {}
        self.butt_in = -1                         # 마지막으로 끼어든 AI
        self.wait, self.trouble, self.setup = -1e9, "", True
        self.count = 0
        self.ids = 0

    # ---- 할 말 고르기 ----
    def _pick(self, key: tuple, lines) -> str:
        """같은 말을 되풀이하지 않게: 다 쓸 때까지 안 쓴 것 중에서"""
        left = self.used.get(key) or []
        if not left:
            left = list(lines)
            self.rng.shuffle(left)
        self.used[key] = left
        return left.pop()

    def _say(self, game: int, text: str, t: float, **names) -> None:
        self.lines.append(Line(game, spoken(text.format(**names)), t, True))

    def _event(self, e: Event, hero: Track, tracks: list[Track], t: float) -> None:
        kind = KIND.get(e.kind, e.kind)
        own = OWN[e.game % len(OWN)]
        if kind not in own or not e.title or tracks[e.game].paused:
            return
        if e.kind not in BIG:
            if t - self.small_at < SMALL_GAP or (hero.boss and e.game != hero.i):      # 보스전 중에 다른 게임의 작은 일로 끼어들지 않는다
                return
            self.small_at = t
        m = re.search(r"^(.+) WINS!$|BEAT (.+)!$|vs (.+)$|^GOT (.+)!$", e.title)
        name = nice_name(next((g for g in m.groups() if g), "") if m else e.title.rstrip("!"))
        name = {"The Rival": "my rival", "The Champion": "the Champion"}.get(name, name)
        text = self._pick((e.game, kind), own[kind]).format(foe=name, mon=name)
        self._say(e.game, text[0].upper() + text[1:], t)
        others = [k.i for k in tracks if k.i != e.game and k.on and not k.paused]
        fresh = [i for i in others if i != self.butt_in] or others
        if not fresh or kind not in REACT[0]:
            return
        for i in self.rng.sample(fresh, min(len(fresh), 2 if kind == "champion" else 1)):
            self.butt_in = i
            self._say(i, self._pick((i, "to", kind), REACT[i % len(REACT)][kind]), t, who=nice_name(tracks[e.game].name))

    def _thought(self, hero: Track, t: float) -> None:
        """큰 화면의 AI 가 방금 떠올린 생각"""
        if not hero.on or hero.paused or hero.say == hero.asked:
            return
        say, since = self.heard.get(hero.i, ("", t))
        if say and say != self.said.get(hero.i) and t - since <= STALE:
            self.said[hero.i] = say
            text = spoken(say)
            if text:
                self.lines.append(Line(hero.i, text, t))

    # ---- 0.35초마다 ----
    def tick(self, hero: Track, tracks: list[Track], events: list[Event], sound: dict | None, t: float) -> None:
        for k in tracks:
            if self.heard.get(k.i, ("",))[0] != k.say:
                self.heard[k.i] = (k.say, t)
        if sound is None or "voice" not in sound:
            return
        if not sound["voice"]:                                # T 키로 껐다
            self.lines, self.making, self.made, self.until = [], None, None, 0.0
            return
        if not self._alive(t):
            return
        for e in sorted(events, key=lambda e: -e.rank):
            self._event(e, hero, tracks, t)
        self.lines = [x for x in self.lines if t - x.born <= STALE * (3 if x.big else 1)][:4]
        if self.next_at is None:
            self.next_at = t + 5
        if not self.lines and not self.making and not self.made and t >= max(self.next_at, self.until):
            self._thought(hero, t)
        if self.lines and not self.making and not self.made:
            self.making, self.asked_at = self.lines.pop(0), t
            self.ids += 1
            self.making.id = self.ids
            try:
                self.maker.ask(self.making)
            except OSError:
                self._broken("the voice program stopped", t)
                return
        if self.made and t >= self.until + 0.4:
            self._speak(hero, t)

    def _speak(self, hero: Track, t: float) -> None:
        line, self.made = self.made, None
        if t - line.born > STALE * (3 if line.big else 1) or (not line.big and line.game != hero.i):
            self.next_at = t + 1                              # 늦었거나 그새 화면이 바뀌었다
            return
        reply = self.link.batch([f"SAY {line.path}\n".encode("utf-8")])[0]
        if not reply.startswith("OK"):
            self.trouble, self.wait = reply[4:], t + 10
            return
        self.trouble = ""
        self.now, self.until = line, t + line.seconds
        self.count += 1
        low, high = BOSS_QUIET if hero.boss else QUIET
        self.next_at = self.until + self.rng.uniform(low, high)

    def _alive(self, t: float) -> bool:
        """목소리 프로그램을 켜 두고 답을 받는다"""
        if t < self.wait:
            return False
        if self.maker is None:
            self.setup = voice_setup.installed(self.root) is not None
            if not self.setup:
                self.wait = t + CHECK
                return False
            try:
                self.maker, self.ready, self.started = self._maker(self.root), False, t
            except OSError as e:
                self._broken(f"{type(e).__name__}: {e}", t)
                return False
        while not self.maker.got.empty():
            d = self.maker.got.get()
            if d.get("ready"):
                self.ready, self.trouble = True, ""
            elif d.get("gone") or (d.get("error") and not self.ready):
                self._broken(d.get("error") or self.trouble or "the voice program stopped", t)
                return False
            elif self.making and d.get("id") == self.making.id:
                line, self.making = self.making, None
                if "path" in d:
                    line.path, line.seconds = d["path"], d["seconds"]
                    self.made = line
                else:
                    self.trouble = str(d.get("error"))        # 이 한마디만 못 만들었다
        if not self.ready:
            if t - self.started > 2 * SLOW:
                self._broken("the voice program did not start", t)
            return False
        if self.making and t - self.asked_at > SLOW:
            self._broken("the voice program is too slow", t)
            return False
        return True

    def _broken(self, why: str, t: float) -> None:
        self.trouble, self.wait = why, t + AGAIN
        self.close()

    def close(self) -> None:
        if self.maker:
            self.maker.close()
        self.maker, self.ready, self.making, self.made, self.lines = None, False, None, None, []

    # ---- 화면과 상황표 ----
    def caption(self, t: float) -> Line | None:
        """지금 하고 있는, 말풍선에는 없는 말"""
        return self.now if self.now and self.now.big and t < self.until + 0.8 else None

    def report(self, sound: dict | None) -> str:
        if sound is None or "voice" not in sound:
            return "off (old gbaemu.exe)"
        if not sound["voice"]:
            return "off (T key)"
        if not self.setup:
            return "off (run VOICE_SETUP.bat)"
        if self.trouble:
            return f"trouble: {self.trouble[:120]}"
        return f"on, {self.count} lines" if self.ready else "starting"
