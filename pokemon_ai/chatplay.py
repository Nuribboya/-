"""유튜브 채팅 읽기. 시청자가 할 수 있는 것 (전부 낱말 규칙으로만 알아듣는다):
- 카메라 고르기: '2', 'turbo', 'go sage' -> 방송 화면이 표가 많은 게임을 크게 보여 준다 (Ballot, show.py)
- 보스전 예상: 'yes' / 'no' -> 이길지 질지 투표
- 부탁: 'turbo leave out charmander', '게임1 파이리 빼고 가줘' (viewer_requests.py)

직접 조종 (config.json 의 "direct": true 일 때만, 기본 꺼짐): 유튜브 라이브 채팅에 'up', 'left 3', 'a' 같은 말을 치면 정해진 게임 하나가 그대로 움직인다.
채팅이 조용해지면 AI 가 이어서 한다.

- listen(): START_ALL 이 띄우는 별도 프로세스. 공식 YouTube Data API 로 공개 채팅을 읽어 명령만 commands.jsonl 에 적는다.
  (문서: liveChatMessages.streamList - 새 채팅을 서버가 밀어 준다. 공개 채팅은 API 키만으로 읽을 수 있다)
  가로와 세로를 같이 내보내면 유튜브에는 방송이 둘, 채팅도 둘이 된다: 둘 다 읽어 한 표로 모은다.
- ChatPilot: AI 프로세스 안. 명령이 있으면 몇 초씩 모아 가장 많이 나온 것을 누른다.
- 채팅 글과 시청자 이름은 저장하지도 화면에 띄우지도 않는다 (사람 구분은 되돌릴 수 없는 짧은 해시로만).
- API 키는 비밀번호와 같다: pokemon_ai_run/youtube_api_key.txt 에만 두고, 주소가 아니라 헤더로 보내 기록에 남지 않게 한다.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .rom import home

from .viewer_requests import NAMES, parse_request

API = "https://www.googleapis.com/youtube/v3/"
WORDS = {"up": "UP", "u": "UP", "down": "DOWN", "d": "DOWN", "left": "LEFT", "l": "LEFT", "right": "RIGHT", "r": "RIGHT",
         "a": "A", "b": "B", "start": "START"}      # SELECT 는 이 게임에서 쓸 일이 거의 없어 뺐다
MOVES = ("UP", "DOWN", "LEFT", "RIGHT")
MAX_STEPS = 5
FRESH = 25.0               # 초: 이보다 오래된 채팅은 무시 (다시 접속하면 지난 채팅이 한꺼번에 온다)
WINDOW = 2.5               # 초: 이만큼 모아서 투표
IDLE = 40.0                # 초: 채팅이 이만큼 조용하면 AI 가 이어받는다
DAILY_UNITS = 9000         # 유튜브 무료 한도 하루 10,000 중 이만큼만 쓴다
CONNECT_UNITS = 5          # 채팅에 한 번 접속하는 데 드는 한도
MOST_CHATS = 2             # 가로 방송 + 세로 방송
LOOK_SOON, LOOK = 60.0, 600.0   # 초: 다른 방송(세로)이 조금 늦게 켜질 수 있어 처음 몇 번은 자주, 그다음엔 가끔 찾아본다
_LOCK = threading.RLock()  # 채팅 둘을 함께 읽을 때 표, 부탁, 한도 파일을 한 번에 하나씩만 고치게
HELP = "CHAT IS PLAYING! Type: up, down, left, right, a, b, start (or up 3). Most votes wins."


def folder(root: Path) -> Path:
    return Path(root) / "chat"


def key_path(root: Path) -> Path:
    return home(root) / "youtube_api_key.txt"


def load_key(root: Path) -> str:
    try:
        return key_path(root).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def load_config(root: Path) -> dict:
    cfg = {"game": 4, "source": ""}
    try:
        cfg.update(json.loads((folder(home(root)) / "config.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(root: Path, **kw) -> dict:
    cfg = {**load_config(root), **{k: v for k, v in kw.items() if v not in (None, "")}}
    folder(root).mkdir(parents=True, exist_ok=True)
    (folder(root) / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return cfg


def parse_command(text: str) -> tuple[str, int] | None:
    """채팅 한 줄 전체가 명령일 때만: 'up', '!Left', 'up 3', 'r3', 'A'. 보통 대화('a nice game')는 무시"""
    m = re.fullmatch(r"\s*!?([a-zA-Z]+)\s*[x*]?\s*(\d{1,2})?\s*[!.]*\s*", str(text))
    if not m or m.group(1).lower() not in WORDS:
        return None
    n = max(1, min(MAX_STEPS, int(m.group(2) or 1)))
    return WORDS[m.group(1).lower()], n


def push(root: Path, key: str, n: int, who: str, at: float | None = None) -> None:
    folder(root).mkdir(parents=True, exist_ok=True)
    line = json.dumps({"t": at or time.time(), "key": key, "n": n, "who": hashlib.sha256(who.encode()).hexdigest()[:10]})
    path = folder(root) / "commands.jsonl"
    big = path.exists() and path.stat().st_size > 1_000_000      # 너무 커지면 새로 시작
    with open(path, "w" if big else "a", encoding="utf-8") as f:
        f.write(line + "\n")


def push_request(root: Path, game: int, act: str, species: int) -> None:
    folder(root).mkdir(parents=True, exist_ok=True)
    path = folder(root) / "requests.jsonl"
    big = path.exists() and path.stat().st_size > 200_000
    with open(path, "w" if big else "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "game": game, "act": act, "species": species}) + "\n")


VOTE_FOR = 60.0            # 초: 카메라 표 하나가 살아 있는 시간
_CAMERA = re.compile(r"\W*(?:(?:go|show|watch|cam|camera|game|ai|team|let'?s go|게임|겜)[\s#]*)*([1-4]|" + "|".join(NAMES)
                     + r")(?:\s*번)?\W*", re.I)
_YES = re.compile(r"\W*(?:y+e+s+|y+|yeah|yea|yep|yup|w|이긴다|이김)\W*", re.I)
_NO = re.compile(r"\W*(?:n+o+|n+|nope|nah|l|진다|짐)\W*", re.I)


def parse_vote(text: str) -> tuple[str, int] | None:
    """채팅 한 줄 전체가 표일 때만: ('camera', 게임 0부터) 또는 ('poll', 1/0)"""
    m = _CAMERA.fullmatch(str(text)[:60])
    if m:
        pick = m.group(1).lower()
        return "camera", int(pick) - 1 if pick.isdigit() else NAMES.index(pick)
    return ("poll", 1) if _YES.fullmatch(str(text)[:60]) else ("poll", 0) if _NO.fullmatch(str(text)[:60]) else None


class Ballot:
    """표를 모은다. 파일에는 합계만 적고, 누가 무엇을 골랐는지는 해시로 바꿔 메모리에만 둔다"""

    def __init__(self, root: Path):
        self.dir = folder(root)
        self.camera: dict[str, tuple[int, float]] = {}
        self.answers: dict[str, int] = {}
        self.poll = ""

    def hear(self, who: str, text: str, now: float) -> bool:
        vote = parse_vote(text)
        if vote is None:
            return False
        me = hashlib.sha256(who.encode()).hexdigest()[:16]
        if vote[0] == "camera":
            self.camera[me] = (vote[1], now)
            self.camera = {k: v for k, v in self.camera.items() if now - v[1] < VOTE_FOR}
        else:
            try:
                ask = json.loads((self.dir / "poll.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                ask = {}
            if ask.get("open") is not True:
                return False                       # 지금은 묻는 것이 없다
            if ask.get("id") != self.poll:
                self.poll, self.answers = str(ask.get("id")), {}
            self.answers[me] = vote[1]
        self.save(now)
        return True

    def save(self, now: float) -> None:
        count = [sum(v[0] == i for v in self.camera.values()) for i in range(4)]
        at = max((v[1] for v in self.camera.values()), default=0.0)
        yes = sum(self.answers.values())
        put_json(self.dir / "votes.json", {"t": at, "camera": count,
                                           "poll": {"id": self.poll, "yes": yes, "no": len(self.answers) - yes}})


ODDS = "odds.json"         # AI 가 방송 화면에 알리는 것: 지금 배틀을 이길 확률


def put_json(path: Path, data: dict) -> bool:
    """채팅 프로세스와 방송 화면이 주고받는 파일. 쓰다 만 것을 읽지 않게 바꿔치기로 쓴다"""
    for attempt in range(5):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(path)
            return True
        except OSError:                   # 윈도우: 저쪽이 막 읽는 중이면 잠깐 막힌다
            time.sleep(0.02)
    return False


ASK_EVERY = 60.0           # 초: 한 사람은 1분에 한 번만 부탁할 수 있다
_asked: dict[str, float] = {}


# ---- 게임 쪽 ---------------------------------------------------------------------
class ChatPilot:
    def __init__(self, root: Path):
        self.path = folder(root) / "commands.jsonl"
        self.pos = 0               # 켜기 전의 오래된 명령은 FRESH 로 걸러진다
        self.votes: list[dict] = []

    def poll(self) -> bool:
        """새 명령을 읽는다. 쓸 만한 명령이 있으면 True"""
        try:
            size = self.path.stat().st_size
        except OSError:
            return bool(self.votes)
        if size < self.pos:        # 파일이 새로 만들어짐
            self.pos = 0
        if size > self.pos:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
            data = data[:data.rfind(b"\n") + 1]        # 쓰다 만 줄은 다음에
            self.pos += len(data)
            for line in data.splitlines():
                try:
                    v = json.loads(line)
                    if v["key"] in WORDS.values() and 1 <= int(v["n"]) <= MAX_STEPS:
                        self.votes.append(v)
                except (ValueError, KeyError, TypeError):
                    continue
        now = time.time()
        self.votes = [v for v in self.votes if now - v["t"] < FRESH]
        return bool(self.votes)

    def winner(self) -> tuple[str, int, int]:
        """(버튼, 칸 수, 표 수). 한 사람은 마지막 한 표. 같은 표면 먼저 나온 것"""
        last = {v["who"]: v for v in self.votes}
        self.votes = []
        order = list(last.values())
        key, count = Counter(v["key"] for v in order).most_common(1)[0]
        steps = Counter(int(v["n"]) for v in order if v["key"] == key).most_common(1)[0][0]
        return key, steps, count


def press_for_chat(bridge, key: str, n: int, menu: bool) -> None:
    if key in MOVES and not menu:
        # 14 프레임: 이미 그쪽을 보고 있으면 한 칸, 다른 쪽을 보고 있으면 돌고(8프레임) 나서 한 칸. 한 칸 더마다 16
        bridge.press(key, hold=14 + 16 * (n - 1), wait=10)
        return
    for _ in range(n):
        bridge.press(key, hold=6, wait=14)


def session(agent, pilot: ChatPilot) -> int:
    """채팅이 이어지는 동안 채팅대로 누른다. 누른 횟수를 돌려준다 (0 = 채팅 없음)"""
    if not pilot.poll():
        return 0
    if agent.mem.state().in_intro:     # 타이틀 화면에서 NEW GAME 을 고르면 진행이 사라진다
        pilot.votes = []
        return 0
    presses, quiet, reported = 0, time.time(), 0.0
    print("  [채팅] 시청자가 조종합니다")
    agent.caption("who", "YOUTUBE CHAT")
    agent.caption("say", HELP)
    while time.time() - quiet < IDLE:
        agent.set_doing("viewers are playing through chat")
        agent.check_update()
        if agent._finish_evolution():      # 진화 중엔 시청자 버튼도 막는다 (B 를 누르면 진화가 취소된다)
            pilot.votes = []
            continue
        end = time.time() + WINDOW
        while time.time() < end:
            time.sleep(0.25)
            pilot.poll()
        if not pilot.votes:
            continue
        st = agent.mem.state()
        if st.in_intro:
            break
        key, n, votes = pilot.winner()
        press_for_chat(agent.bridge, key, n, menu=st.in_battle)
        presses += 1
        quiet = time.time()
        text = f"{key}{f' x{n}' if n > 1 else ''} ({votes} vote{'s' if votes != 1 else ''})"
        print(f"  [채팅] {text}")
        agent.caption("act", "chat: " + text)
        agent._highlight(agent.mem.state())
        if time.time() - reported > 60:
            reported = time.time()
            agent.report_status(agent.mem.state())
    print(f"  [채팅] 조용해져서 AI 가 이어서 합니다 ({presses}번 누름)")
    agent.caption("say", "Chat went quiet, so the AI is playing again. Type up, down, left, right, a or b to take over!")
    return presses


# ---- 유튜브 쪽 -------------------------------------------------------------------
class QuotaDone(Exception):
    pass


class ChatOver(Exception):
    """방송이 끝났거나 채팅이 꺼짐"""


class Api:
    def __init__(self, root: Path, key: str, opener=urllib.request.urlopen, now=time.time):
        self.path, self.key, self.opener, self.now = folder(root) / "quota.json", key, opener, now
        self.uploads: dict[str, str] = {}      # 채널 -> 올린 영상 목록 번호 (바뀌지 않으므로 한 번만 묻는다)

    def _today(self) -> tuple[str, int]:
        """(오늘 날짜, 오늘 쓴 한도). 한도는 태평양 시간 자정에 초기화"""
        day = time.strftime("%Y-%m-%d", time.gmtime(self.now() - 8 * 3600))
        try:
            q = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            q = {}
        return day, q.get("used", 0) if q.get("day") == day else 0

    def _spend(self, units: int) -> None:
        with _LOCK:
            day, used = self._today()
            if used + units > DAILY_UNITS:
                raise QuotaDone()
            put_json(self.path, {"day": day, "used": used + units})

    def pace(self, chats: int) -> float:
        """초: 남은 한도로 오늘을 끝까지 버티려면 접속 한 번이 이만큼은 가야 한다 (채팅 하나면 48초, 둘이면 96초쯤에서 시작)"""
        with _LOCK:
            left = DAILY_UNITS - self._today()[1]
        rest = 86400 - (self.now() - 8 * 3600) % 86400
        return rest * CONNECT_UNITS * chats / max(left, CONNECT_UNITS)

    def open(self, what: str, units: int, timeout: float = 20, **params):
        self._spend(units)
        req = urllib.request.Request(API + what + "?" + urllib.parse.urlencode(params),
                                     headers={"X-Goog-Api-Key": self.key, "User-Agent": "chat-plays-client"})
        try:
            return self.opener(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            reason, text = "", ""
            try:
                err = json.loads(e.read().decode("utf-8", "replace"))
                err = (err[0] if isinstance(err, list) else err)["error"]
                text = str(err.get("message", ""))
                reason = (err.get("errors") or [{}])[0].get("reason", "")
            except Exception:
                pass
            if reason in ("quotaExceeded", "dailyLimitExceeded"):
                raise QuotaDone() from None
            if reason in ("liveChatEnded", "liveChatDisabled", "liveChatNotFound"):
                raise ChatOver(reason) from None
            raise RuntimeError(f"YouTube {e.code} {reason or text}"[:200].replace(self.key, "[key]")) from None

    def get(self, what: str, units: int = 1, **params) -> dict:
        with self.open(what, units, **params) as r:
            return json.loads(r.read().decode("utf-8"))


def video_id(source: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/live/|/video/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", source)
    return m.group(1) if m else ""


def _uploads(api: Api, source: str) -> str:
    """방송 링크 또는 채널(@이름, UC... 번호)에서 그 채널이 올린 영상 목록의 번호"""
    if source in api.uploads:
        return api.uploads[source]
    ch = re.search(r"UC[A-Za-z0-9_-]{22}", source)
    handle = re.search(r"@[^/?\s]+", source)
    if video_id(source):          # 세로 방송은 링크가 따로다: 영상 하나가 아니라 그 채널에서 찾는다
        found = api.get("videos", part="snippet", id=video_id(source)).get("items") or []
        if not found:
            raise ValueError("방송 링크의 영상을 찾지 못했습니다. CHAT_SETUP.bat 에서 @이름을 넣어 주세요")
        who = {"id": found[0]["snippet"]["channelId"]}
    elif ch:
        who = {"id": ch.group(0)}
    elif handle:
        who = {"forHandle": urllib.parse.unquote(handle.group(0))}
    else:
        raise ValueError("채널(@이름) 또는 방송 링크를 알 수 없습니다. CHAT_SETUP.bat 을 다시 실행하세요")
    items = api.get("channels", part="contentDetails", **who).get("items") or []
    if not items:
        raise ValueError("채널을 찾지 못했습니다. CHAT_SETUP.bat 에서 @이름을 확인하세요")
    api.uploads[source] = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    return api.uploads[source]


def find_chats(api: Api, source: str) -> list[str]:
    """그 채널에서 지금 켜진 방송들의 채팅 번호 (가로와 세로를 같이 내보내면 둘)"""
    lst = api.get("playlistItems", part="contentDetails", playlistId=_uploads(api, source), maxResults=15)
    ids = [i["contentDetails"]["videoId"] for i in lst.get("items", [])]
    if video_id(source):          # 일부 공개 방송은 목록에 없지만 링크를 알면 읽을 수 있다
        ids.insert(0, video_id(source))
    if not ids:
        return []
    vids = api.get("videos", part="liveStreamingDetails", id=",".join(dict.fromkeys(ids)))
    chats = [(v.get("liveStreamingDetails") or {}).get("activeLiveChatId") for v in vids.get("items", [])]
    return list(dict.fromkeys(c for c in chats if c))[:MOST_CHATS]


def json_stream(chunks):
    """끊어져 오는 글자 조각에서 JSON 객체를 하나씩 ('[{..},{..}]' 이든 줄마다 하나든)"""
    buf, dec = "", json.JSONDecoder()
    for c in chunks:
        buf += c
        while True:
            start = buf.find("{")
            if start < 0:
                buf = ""
                break
            try:
                obj, end = dec.raw_decode(buf, start)
            except ValueError:
                buf = buf[start:]
                break
            buf = buf[end:]
            yield obj


def _chunks(resp):
    import codecs
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    while True:
        try:
            b = resp.read1(65536)
        except TimeoutError:
            return                  # 한동안 조용함: 이어서 다시 접속
        if not b:
            return
        yield dec.decode(b)


def handle_page(root: Path, page: dict, now: float, ahead: float = 0.0, ballot: Ballot | None = None, gap: float = 0.0) -> int:
    """채팅 묶음 하나에서 명령만 골라 적는다. 적은 개수. ahead: 유튜브 시계가 이 PC 보다 앞선 초. gap: 다시 접속하느라 못 받고 있던 초"""
    n = 0
    for it in page.get("items", []):
        sn = it.get("snippet") or {}
        if sn.get("type") != "textMessageEvent":
            continue
        try:
            at = datetime.fromisoformat(str(sn.get("publishedAt")).replace("Z", "+00:00"))
            at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            at = now + ahead
        text = sn.get("displayMessage") or ""
        who = (it.get("authorDetails") or {}).get("channelId") or it.get("id", "")
        if now + ahead - at >= FRESH + gap:
            continue
        ask = parse_request(text)
        if ask:
            if now - _asked.get(who, 0) >= ASK_EVERY:
                if len(_asked) > 5000:
                    _asked.clear()
                _asked[who] = now
                push_request(root, ask[0] or load_config(root)["game"], ask[1], ask[2])
                print(f"시청자 부탁: 게임{ask[0] or load_config(root)['game']} {ask[1]} #{ask[2]}", flush=True)
                n += 1
            continue
        cmd = parse_command(text) if load_config(root).get("direct") is True else None
        if cmd:
            push(root, *cmd, who=who, at=now)
            n += 1
        elif ballot is not None and ballot.hear(who, text, now):
            n += 1
    if page.get("offlineAt"):
        raise ChatOver("offline")
    return n


def follow(root: Path, api: Api, chat: str, sleep=time.sleep, ballot: Ballot | None = None, chats=lambda: 1) -> None:
    """방송이 끝날 때까지 채팅을 받는다. chats() = 지금 함께 읽는 채팅 수 (한도를 나눠 쓴다)"""
    token, wait, ballot, heard = "", 5.0, ballot or Ballot(root), 0.0
    alive = folder(root) / "alive.json"      # 방송 화면이 이걸 보고 '채팅으로 고르세요' 안내를 켠다
    while True:
        params = dict(part="snippet,authorDetails", liveChatId=chat, maxResults=500)
        if token:
            params["pageToken"] = token
        t0 = api.now()
        with api.open("liveChat/messages/stream", CONNECT_UNITS, timeout=120, **params) as r:
            try:        # PC 시계가 틀려도 새 채팅을 오래된 것으로 버리지 않게
                ahead = parsedate_to_datetime(r.headers["Date"]).timestamp() - t0
            except (TypeError, ValueError, KeyError, AttributeError):
                ahead = 0.0
            with _LOCK:
                put_json(alive, {"t": api.now()})
            gap = min(120.0, max(0.0, t0 - heard)) if token else 0.0       # 이어서 받을 때: 쉬는 동안 온 채팅도 살린다
            for page in json_stream(_chunks(r)):
                token = page.get("nextPageToken") or token
                with _LOCK:
                    put_json(alive, {"t": api.now()})
                    handle_page(root, page, api.now(), ahead, ballot, gap)
                gap = 0.0
        heard = api.now()
        # 접속마다 한도를 쓴다. 처음 몇 번은 바로 다시 붙고, 자꾸 금방 끊기면 하루를 버틸 만큼 간격을 벌린다
        need = max(5.0, api.pace(chats()) - (heard - t0))
        wait = min(need, wait * 1.5)
        sleep(wait)


class Listener:
    """지금 켜진 방송의 채팅을 모두 받는다"""

    def __init__(self, root: Path, api: Api, say=print, sleep=time.sleep):
        self.root, self.api, self.say, self.sleep = Path(root), api, say, sleep
        self.ballot = Ballot(root)               # 같은 사람이 두 방송에서 투표해도 한 표
        self.on: dict[str, threading.Thread] = {}

    def alive(self) -> int:
        return sum(t.is_alive() for t in list(self.on.values()))

    def _read(self, chat: str) -> None:
        bad = 0
        while bad < 5:                           # 잠깐 끊긴 것은 이어서. 계속 안 되면 방송부터 다시 찾는다
            t0 = self.api.now()
            try:
                follow(self.root, self.api, chat, self.sleep, self.ballot, lambda: max(1, self.alive()))
            except (ChatOver, QuotaDone):
                return
            except (OSError, ValueError, KeyError, RuntimeError, http.client.HTTPException) as e:
                bad = 1 if self.api.now() - t0 > 600 else bad + 1
                self.say(f"유튜브 채팅 오류: {str(e).replace(self.api.key, '[key]')[:200]}")
                self.sleep(60)

    def look(self, source: str) -> int:
        """켜진 방송을 찾아 아직 안 읽는 채팅을 읽기 시작한다. 지금 읽는 채팅 수를 돌려준다"""
        chats = find_chats(self.api, source)
        self.on = {c: t for c, t in self.on.items() if t.is_alive()}
        for chat in chats:
            if chat not in self.on and len(self.on) < MOST_CHATS:
                self.on[chat] = threading.Thread(target=self._read, args=(chat,), daemon=True)
                self.on[chat].start()
        return len(self.on)


def listen(root: Path) -> int:
    key = load_key(root)
    if not key:
        print("유튜브 API 키가 없습니다. windows\\CHAT_SETUP.bat 을 한 번 실행하세요.")
        return 1
    told = ""

    def say(msg: str) -> None:
        nonlocal told
        if msg != told:
            print(msg, flush=True)
        told = msg

    ear, looks = Listener(root, Api(root, key), say), 0
    while True:
        cfg = load_config(root)
        try:
            had, n = ear.alive(), ear.look(str(cfg["source"]))
            if n:
                looks = looks + 1 if n == had else 0
                say(f"채팅 {n}개 연결됨{' (가로와 세로 방송)' if n > 1 else ''}: 시청자 부탁을 받습니다 "
                    f"(예: game 1 leave out Charmander / 번호가 없으면 게임{cfg['game']})")
                until = time.monotonic() + (LOOK_SOON if looks < 5 else LOOK)
                while time.monotonic() < until and ear.alive() == n:
                    time.sleep(min(2.0, LOOK_SOON))
                if ear.alive() < n:
                    if not ear.alive():
                        say("방송이 끝났거나 채팅이 꺼져 있습니다. 다시 켜지면 이어집니다")
                    time.sleep(LOOK_SOON)
                continue
            looks = 0
            say("지금 켜진 라이브를 찾는 중입니다 (방송이 공개 상태여야 합니다)")
            time.sleep(2 * LOOK_SOON)
        except QuotaDone:
            say("유튜브 무료 한도를 오늘치 다 썼습니다. 한국 시간 오후 4~5시쯤 풀립니다")
            time.sleep(15 * LOOK_SOON)
        except (OSError, ValueError, KeyError, RuntimeError, http.client.HTTPException) as e:
            say(f"유튜브 채팅 오류: {str(e).replace(key, '[key]')[:200]}")
            time.sleep(LOOK_SOON)
