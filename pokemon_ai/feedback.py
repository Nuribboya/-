"""실시간 피드백: 돌아가는 AI 가 막히거나 오류가 나면 그 상황을 GitHub 의 피드백 스레드(PR/이슈)에 댓글로 올린다.
Claude Code 세션이 그 스레드를 지켜보다가 고쳐서 올리면, 자동 업데이트(updater)로 방송 PC 에 바로 반영된다.

흐름
  AI 창들  --(기록)-->  pokemon_ai_run/feedback/queue.jsonl, status_gameN.json
  Feedback 창 (python -m pokemon_ai feedback) --(10분마다 모아서, 오류는 바로)--> GitHub 댓글

준비 (한 번만): FEEDBACK_SETUP.bat 또는  python -m pokemon_ai feedback --setup
  GitHub -> Settings -> Developer settings -> Fine-grained tokens 에서 이 저장소만, 권한
  'Issues: Read and write' + 'Pull requests: Read and write' 로 토큰을 만들어 붙여 넣는다.
  토큰은 pokemon_ai_run/github_token.txt 에만 저장된다 (저장소에 올라가지 않음).

주의: 저장소가 공개라서 댓글도 공개다. 그래서 게임 정보만 올리고, 오류 메시지 안의 PC 경로(사용자 이름)는 지운다.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
import traceback
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .learning import file_lock
from .rom import R, home

REPO = "Nuribboya/-"
THREAD = 8               # 피드백을 올릴 PR 번호 (Nuribboya/-#8, 병합하지 않는 피드백 채널)
API = "https://api.github.com"
POST_EVERY = 600         # 초: 평소엔 10분마다 모아서 한 번
STATUS_EVERY = 1800      # 초: 30분마다 전체 상황표 (사용자 요청: 한도 절약. 막힘/크래시 알림은 따로 빨리 옴)
REST_STATUS = 6 * 3600.0 # 초: 네 판이 모두 클리어하고 쉬는 동안에는 바뀌는 것이 없으니 드물게
MAX_COMMENT = 60000
STUCK_REPEAT = 3600      # 같은 자리 막힘은 1시간에 한 번만


def fdir(root: Path) -> Path:
    d = Path(root) / "feedback"
    d.mkdir(parents=True, exist_ok=True)
    return d


def token_path(root: Path) -> Path:
    return home(root) / "github_token.txt"


def load_token(root: Path) -> str:
    env = os.environ.get("POKEMON_AI_GITHUB_TOKEN", "").strip()
    if env:
        return env
    try:
        return token_path(root).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def thread_number(root: Path) -> int:
    try:
        return int(json.loads((fdir(root) / "config.json").read_text(encoding="utf-8"))["thread"])
    except (OSError, ValueError, KeyError):
        return THREAD


_HOME = [str(Path.home()), os.environ.get("USERPROFILE", ""), os.environ.get("OneDrive", "")]


def scrub(text: str) -> str:
    """공개 댓글에 PC 사용자 이름/경로가 나가지 않게 지운다."""
    for h in sorted({h for h in _HOME if h and len(h) > 3}, key=len, reverse=True):
        text = text.replace(h, "~").replace(h.replace("\\", "/"), "~")
    text = re.sub(r"(?i)[a-z]:\\\\?users\\\\?[^\\\\/\s]+", "~", text)
    text = re.sub(r"/(home|Users)/[^/\s]+", "~", text)
    return re.sub(r"(gh[pousr]_|github_pat_)[A-Za-z0-9_]{10,}", "[token]", text)


# ---- AI 쪽: 기록만 한다 (인터넷 안 씀) ------------------------------------------
def record(root: Path, kind: str, game: str, **data) -> None:
    try:
        line = json.dumps({"t": time.time(), "kind": kind, "game": game, **data}, ensure_ascii=False)
        q = fdir(root) / "queue.jsonl"
        with file_lock(q):
            with open(q, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        pass  # 피드백 기록 실패로 플레이가 멈추면 안 된다


EMU_DOWN_AGAIN = 6 * 3600.0  # 초: 계속 꺼져 있으면 이만큼 지나서 한 번 더 알린다


def first_emulator_down(root: Path) -> bool:
    """피드백: 에뮬레이터가 꺼진 2시간 동안 네 게임이 같은 연결 오류를 10분마다 올림 -> 꺼질 때마다 한 번만.
    네 프로세스가 같이 쓰는 표시 파일을 먼저 만든 쪽만 True."""
    try:
        p = fdir(root) / "emulator_down"
        if p.exists() and time.time() - p.stat().st_mtime > EMU_DOWN_AGAIN:
            p.unlink(missing_ok=True)
        open(p, "x").close()
        return True
    except FileExistsError:
        return False
    except OSError:
        return True  # 표시를 못 만들면 알리는 쪽이 안전


def emulator_back(root: Path) -> None:
    """다시 연결됨: 다음에 꺼지면 또 알린다"""
    try:
        (fdir(root) / "emulator_down").unlink(missing_ok=True)
    except OSError:
        pass


def write_beat(root: Path, game: str, **data) -> None:
    """AI 프로세스의 심장 박동: 본 작업이 멈춰도 30초마다 '무엇을 하는 중' 인지 기록"""
    try:
        p = fdir(root) / f"beat_{game}.json"
        p.write_text(json.dumps({"t": time.time(), "pid": os.getpid(), **data}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


HUNG_AFTER, HUNG_SEEN, HUNG_AGAIN = 600.0, 120.0, 1800.0      # 초


def _our_ai(pid: int, game: str) -> bool:
    """이 번호의 프로세스가 정말 이 판의 AI 인지 (끝난 프로세스의 번호는 다른 프로그램이 다시 쓴다). 그 프로세스의 명령 줄만 본다"""
    if os.name != "nt":
        return False
    try:
        line = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                              capture_output=True, text=True, errors="replace", timeout=40, creationflags=0x08000000).stdout or ""
    except Exception:
        return False
    return "pokemon_ai" in line and " play " in line and game in line


class Medic:
    """피드백 15:44 (에메랄드 game1): 프로세스는 살아 있는데 행동 하나에서 16분 넘게 멈췄다. 스스로는 업데이트도 못 받는다
    -> 피드백 프로그램이 끝내면 START_ALL 창 (autostart.OneWindow) 이 60초 뒤 새 코드로 다시 켠다"""

    def __init__(self, root: Path, kill=None, ours=None) -> None:
        self.root, self.seen, self.done = Path(root), {}, {}
        self.kill = kill or (lambda pid: os.kill(pid, signal.SIGTERM))
        self.ours = ours or _our_ai

    def look(self, now: float | None = None) -> list[str]:
        now, helped = now or time.time(), []
        for p in sorted(fdir(self.root).glob("beat_game*.json")):
            game = p.stem[len("beat_"):]
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if b.get("cleared") and "version" not in b and b.get("pid") and game not in self.done:
                # 2f4778d 까지는 클리어한 판의 AI 가 새 버전을 보지 않고 쉬었다 -> 한 번 다시 켠다 (박동이 없으니 우리 프로세스인지 확인하고)
                self.done[game] = now
                if self.ours(b["pid"], game):
                    self.kill(b["pid"])
                    record(self.root, "hang", game, minutes=0, doing="resting after the clear", did="restarted with the new version")
                    helped.append(game)
                continue
            since, doing = b.get("since", now), str(b.get("doing", ""))
            # 박동이 끊긴 프로세스 (pid 가 남의 것이 됐을 수 있다), 에뮬레이터를 기다리는 중, 로컬 모델을 기다리는 중은 건드리지 않는다
            if (now - b.get("t", 0) > 90 or b.get("trouble") or b.get("cleared") or not b.get("pid")
                    or now - since < HUNG_AFTER or "local model" in doing or "viewers" in doing):
                self.seen.pop(game, None)
                continue
            old = self.seen.get(game)
            if not old or old[0] != since or now - old[2] > 60:      # PC 가 잠들었다 깬 직후일 수 있으니 2분은 더 지켜본다
                self.seen[game] = (since, now, now)
                continue
            self.seen[game] = (since, old[1], now)
            if now - old[1] < HUNG_SEEN or now - self.done.get(game, 0) < HUNG_AGAIN:
                continue
            self.done[game] = now
            try:
                self.kill(b["pid"])
                did = "restarted"
            except OSError as e:
                did = f"could not be stopped: {type(e).__name__}"
            record(self.root, "hang", game, minutes=round((now - since) / 60), doing=doing[:80], where=scrub(b.get("where", "")), did=did)
            helped.append(game)
        return helped


def _stale_note(root: Path, game: str) -> str:
    """상태가 10분 넘게 안 바뀐 판: 프로세스가 살아서 무엇에 걸려 있는지, 꺼졌는지"""
    try:
        b = json.loads((fdir(root) / f"beat_{game}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return " **(no update for 10+ min)**"
    if b.get("cleared"):
        how = f": {scrub(str(b.get('doing', '')))[:120]} (v {str(b['version'])[:7]})" if "version" in b else ""
        return f" **(GAME CLEAR: this game is paused and its AI rests{how})**"
    if time.time() - b.get("t", 0) > 120:
        return f" **(no update for 10+ min; AI process stopped at {_fmt_time(b.get('t', 0))}: closed or crashed)**"
    mins = (time.time() - b.get("since", time.time())) / 60
    extra = f"; {b['trouble']}" if b.get("trouble") else ""
    at = f"; at {scrub(b['where'])[:300]}" if b.get("where") else ""
    return f" **(stuck for {mins:.0f} min while: {scrub(str(b.get('doing', '?')))[:80]}{scrub(extra)[:120]}{at})**"


def _screen_note(root: Path) -> str:
    """방송 화면 프로그램(show.py)이 붙어서 도는지 한 줄. 한 번도 안 켰으면 빈 글"""
    try:
        b = json.loads((fdir(root) / "beat_screen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    doing = scrub(str(b.get("doing", "?")))[:200]
    return doing if time.time() - b.get("t", 0) < 300 else f"stopped at {_fmt_time(b.get('t', 0))} (last: {doing})"


def write_status(root: Path, game: str, **data) -> None:
    try:
        p = fdir(root) / f"status_{game}.json"
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"t": time.time(), **data}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass


# ---- Feedback 창: 모아서 GitHub 에 올린다 -----------------------------------------
def _fmt_time(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def render(items: list[dict], statuses: dict[str, dict], with_status: bool, root: Path | None = None) -> str:
    lines = ["### Automated feedback from the stream PC (pokemon_ai)", ""]
    crashes = [x for x in items if x["kind"] == "crash"]
    stucks = [x for x in items if x["kind"] == "stuck"]
    others = [x for x in items if x["kind"] not in ("crash", "stuck")]
    for x in crashes:
        lines += [f"**CRASH** {x['game']} at {_fmt_time(x['t'])} (version {x.get('version', '?')[:7]})",
                  "```", scrub(x.get("error", ""))[-6000:], "```", ""]
    for x in stucks:
        lines += [f"**STUCK** {x['game']} ({x.get('persona', '')}) at {_fmt_time(x['t'])}: "
                  f"{x.get('location', '')} x={x.get('x')} y={x.get('y')}, {x.get('since', '?')} actions without progress",
                  f"- goal: {x.get('goal', '')}"]
        if x.get("battle"):
            lines.append("- battle: " + scrub(str(x["battle"])))
        if x.get("nearby"):
            lines.append("- nearby: " + "; ".join(x["nearby"]))
        if x.get("tried"):
            lines.append("- tried here: " + "; ".join(x["tried"]))
        lines += ["- recent actions:"] + [f"  - {scrub(a)}" for a in x.get("recent", [])] + [""]
    for x in others:
        rest = {k: v for k, v in x.items() if k not in ("t", "kind", "game")}
        lines.append(f"- {x['kind']} {x['game']} at {_fmt_time(x['t'])}: {scrub(json.dumps(rest, ensure_ascii=False))[:500]}")
    if with_status and statuses:
        lines += ["", "| game | style | goal | game time | where | party | actions | stuck alerts | local reply | last action |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for g, s in sorted(statuses.items()):
            age = time.time() - s.get("t", 0)
            where = f"{s.get('location', '?')} ({s.get('x')},{s.get('y')})" + ((_stale_note(root, g) if root else " **(no update for 10+ min)**") if age > 600 else "")
            lines.append(f"| {g} | {s.get('persona', '')} | {s.get('goal', '')} | {s.get('time', '')} | {where} | "
                         f"{scrub(str(s.get('party', ''))).replace('|', '/')[:80]} | {s.get('actions', '')} | "
                         f"{s.get('stuck_alerts', '')} | {s.get('reply_s', '')}s | "
                         f"{'(battle) ' if s.get('battle') else ''}{scrub(str(s.get('last', ''))).replace('|', '/')[:60]} |")
        screen = _screen_note(root) if root else ""
        if screen:
            lines += ["", f"Broadcast screen: {screen}"]
        nows = [(g, s.get("now")) for g, s in sorted(statuses.items()) if s.get("now")]
        if nows:
            lines += ["", "<details><summary>guide RIGHT NOW per game</summary>", ""]
            lines += [f"- {g}: {scrub(str(n))[:200]}" for g, n in nows]
            lines += ["", "</details>"]
        mv = [(g, s.get("moves")) for g, s in sorted(statuses.items()) if s.get("moves")]
        if mv:
            lines += ["", "<details><summary>party moves per game</summary>", ""]
            lines += [f"- {g}: {scrub(str(m))[:1000]}" for g, m in mv]
            lines += ["", "</details>"]
        talk = [(g, s.get("talk")) for g, s in sorted(statuses.items()) if s.get("talk")]
        if talk:
            lines += ["", "<details><summary>wrong type talk fixed before the broadcast</summary>", ""]
            lines += [f"- {g}: {scrub(str(t))[:400]}" for g, t in talk]
            lines += ["", "</details>"]
        lost = [(g, s.get("gym_loss")) for g, s in sorted(statuses.items()) if s.get("gym_loss")]
        if lost:
            lines += ["", "<details><summary>last lost gym battle per game</summary>", ""]
            lines += [f"- {g}: {scrub(str(m))[-6500:]}" for g, m in lost]
            lines += ["", "</details>"]
        detail = [(g, s.get("recent"), s.get("version", "")) for g, s in sorted(statuses.items()) if s.get("recent")]
        if detail:
            lines += ["", "<details><summary>last 3 actions per game</summary>", ""]
            for g, rec, ver in detail:   # 버전: 업데이트를 아직 안 받은 판을 구별
                lines.append(f"- {g}" + (f" (v {str(ver)[:7]})" if ver else "") + ": "
                             + " / ".join(scrub(str(r)) for r in rec[-3:]))
            lines += ["", "</details>"]
    text = "\n".join(lines)
    return text[:MAX_COMMENT]


def post_comment(root: Path, body: str) -> None:
    token, n = load_token(root), thread_number(root)
    if not token or not n:
        raise RuntimeError("GitHub 토큰이나 피드백 스레드 번호가 없습니다 (feedback --setup)")
    req = urllib.request.Request(
        f"{API}/repos/{REPO}/issues/{n}/comments", data=json.dumps({"body": body}).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "pokemon-ai-feedback", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


OWNER_STALE = 90.0  # 초


class Poster:
    def __init__(self, root: Path, post=post_comment, every: float = POST_EVERY, status_every: float = STATUS_EVERY):
        self.root = Path(root)
        self.post = post
        self.every = every
        self.status_every = status_every
        self.state_path = fdir(self.root) / "poster_state.json"
        self.owner_path = fdir(self.root) / "poster_owner.json"
        self.me = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.paused = False
        self._load_state()

    def _load_state(self) -> None:
        try:
            st = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        # 파일 저장이 한 번 실패해도(윈도우에서 다른 프로그램이 파일을 잡고 있음) 메모리 값으로 되돌아가지 않게
        # 큰 쪽을 쓴다. 피드백: 저장 실패 -> 15초마다 같은 내용을 다시 올림 (07:05~07:06 빈 댓글 4개)
        self.offset = max(st.get("offset", 0), getattr(self, "offset", 0))
        self.last_post = max(st.get("last_post", 0.0), getattr(self, "last_post", 0.0))
        self.last_status = max(st.get("last_status", 0.0), getattr(self, "last_status", 0.0))
        self.seen_stuck = {**st.get("seen_stuck", {}), **getattr(self, "seen_stuck", {})}

    def _claim(self, now: float) -> bool:
        """피드백 창이 여러 개 떠 있어도 한 창만 올린다 (피드백이 두 번씩 올라간 문제).
        다른 창이 최근(OWNER_STALE 초 안)에 올리고 있으면 이 창은 쉰다. 그 창이 꺼지면 이어받는다."""
        try:
            cur = json.loads(self.owner_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = {}
        if cur.get("id") not in (None, self.me) and now - cur.get("t", 0) < OWNER_STALE:
            self.paused = True
            return False
        self.paused = False
        try:
            self.owner_path.write_text(json.dumps({"id": self.me, "t": now}), encoding="utf-8")
        except OSError:
            pass
        return True

    def _save(self) -> None:
        data = json.dumps({"offset": self.offset, "last_post": self.last_post,
                           "last_status": self.last_status, "seen_stuck": self.seen_stuck})
        for attempt in range(3):
            try:
                tmp = self.state_path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(data, encoding="utf-8")
                tmp.replace(self.state_path)
                return
            except OSError:
                time.sleep(0.5 * (attempt + 1))
        print("  [피드백] 상태 파일 저장 실패 (다른 프로그램이 파일을 잡고 있음). 다음에 다시 저장합니다.")

    def _pending(self) -> tuple[list[dict], int]:
        q = fdir(self.root) / "queue.jsonl"
        try:
            with file_lock(q):
                with open(q, "rb") as f:
                    f.seek(self.offset)
                    data = f.read()
        except FileNotFoundError:
            return [], self.offset
        items = []
        for raw in data.split(b"\n"):
            try:
                items.append(json.loads(raw))
            except ValueError:
                pass
        return items, self.offset + len(data)

    def _statuses(self) -> dict[str, dict]:
        out = {}
        for p in fdir(self.root).glob("status_*.json"):
            for attempt in range(3):  # AI 가 같은 순간에 파일을 바꾸고 있으면 잠깐 뒤 다시
                try:
                    out[p.stem[7:]] = json.loads(p.read_text(encoding="utf-8"))
                    break
                except (OSError, ValueError):
                    time.sleep(0.2)
        return out

    def _all_rest(self) -> bool:
        """모든 판이 클리어하고 쉬는지. 새 회차를 시작하면 AI 의 박동이 새로 적혀서 저절로 풀린다"""
        rest = []
        for p in fdir(self.root).glob("beat_game*.json"):
            try:
                rest.append(bool(json.loads(p.read_text(encoding="utf-8")).get("cleared")))
            except (OSError, ValueError, AttributeError):
                rest.append(False)
        return bool(rest) and all(rest)

    def tick(self, now: float | None = None) -> bool:
        """올릴 게 있고 때가 됐으면 올린다. 올렸으면 True."""
        now = now or time.time()
        with file_lock(self.state_path, timeout=60):
            if not self._claim(now):
                return False
            self._load_state()  # 다른 창이 올린 것까지 반영
            return self._tick(now)

    def _tick(self, now: float) -> bool:
        items, new_offset = self._pending()
        keep, seen = [], dict(self.seen_stuck)      # 올린 뒤에만 self 에 적는다 (피드백 14:43: 10분을 기다리는 동안 막힘 6건을 '이미 올림' 으로 버렸다)
        for x in items:  # 같은 자리 막힘은 한 시간에 한 번만
            if x.get("kind") == "stuck":
                # 같은 자리라도 새 버전에서 또 막히면 다시 올린다 (고친 게 통했는지 봐야 하므로)
                key = f"{x['game']}|{x.get('location')}|{x.get('x')},{x.get('y')}|{x.get('version', '')}"
                if now - seen.get(key, 0) < STUCK_REPEAT:
                    continue
                seen[key] = now
            keep.append(x)
        urgent = any(x.get("kind") == "crash" for x in keep)
        status_due = now - self.last_status >= (max(REST_STATUS, self.status_every) if self._all_rest() else self.status_every)
        if not urgent and now - self.last_post < self.every:
            return False
        if not keep and not status_due:
            self.offset = new_offset
            self._save()
            return False
        statuses = self._statuses()
        if not keep and not statuses:
            # 올릴 내용이 하나도 없음 (상황표 파일도 못 읽음): 제목만 있는 빈 댓글을 올리지 않는다
            self.offset = new_offset
            self._save()
            return False
        body = render(keep, statuses, with_status=status_due or bool(keep), root=self.root)
        self.post(self.root, body)
        self.seen_stuck = seen
        self.offset = new_offset
        self.last_post = now
        if status_due or keep:
            self.last_status = now
        self._save()
        return True


RESTART = 75  # 새 버전이 올라와서 다시 시작해야 함


def run_poster(root: Path, stop_after: float | None = None, watcher=None) -> int:
    if not load_token(root) or not thread_number(root):
        print("피드백 설정이 없습니다. FEEDBACK_SETUP.bat 을 먼저 실행하세요.")
        return 1
    poster, medic = Poster(root), Medic(root)
    print(f"피드백 창: 막힘/오류를 모아서 GitHub {REPO} #{thread_number(root)} 에 올립니다 (평소 10분마다, 오류는 바로).")
    start = time.time()
    while stop_after is None or time.time() - start < stop_after:
        try:
            was_paused = poster.paused
            if poster.tick():
                print(f"  [{_fmt_time(time.time())}] 피드백을 올렸습니다.")
            if poster.paused and not was_paused:
                print("  [피드백] 다른 피드백 창이 이미 올리고 있어서 이 창은 쉽니다 (이 창은 닫아도 됩니다).")
        except Exception as e:
            hint = ""
            if "401" in str(e):
                hint = " -> 토큰이 잘못됐습니다. FEEDBACK_SETUP.bat 을 다시 실행하세요 (이 창은 그대로 두면 됩니다)"
            elif "403" in str(e) or "404" in str(e):
                hint = " -> 토큰 권한 부족: Issues / Pull requests 를 Read and write 로, 저장소 Nuribboya/- 선택"
            print(f"  [피드백] 올리기 실패, 다음에 다시: {scrub(str(e))}{hint}")
        if not poster.paused:
            for game in medic.look():
                print(f"  [피드백] {game} 이 오래 멈춰 있어서 다시 켭니다.")
        if watcher is not None and watcher.due() and watcher.newer():
            print("  [업데이트] 새 버전이 있어 피드백 창도 새 코드로 다시 시작합니다...")
            return RESTART
        time.sleep(15)
    return 0


def clean_token(raw: str) -> str:
    """붙여 넣을 때 섞여 들어오는 공백/따옴표/제어 문자(윈도우에서 Ctrl+V 가 ^V 로 들어가는 경우 등)를 뺀다."""
    return "".join(ch for ch in raw.strip().strip('"').strip("'") if ch.isprintable() and not ch.isspace())


def check_token(token: str) -> tuple[bool, str]:
    """토큰으로 이 저장소를 읽어 본다. (되는지, 설명)"""
    req = urllib.request.Request(f"{API}/repos/{REPO}", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "pokemon-ai-feedback"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True, "OK"
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "GitHub 가 이 토큰을 모릅니다 (401). 복사가 덜 됐거나, 만료됐거나, 지워진 토큰입니다."
        if e.code in (403, 404):
            return False, (f"토큰은 맞지만 이 저장소({REPO})에 권한이 없습니다 ({e.code}). Repository access 에 {REPO} 를 "
                           "고르고, Issues / Pull requests 를 Read and write 로 주세요.")
        return False, f"GitHub 오류 {e.code}"
    except OSError as e:
        return False, f"인터넷 연결 확인 실패: {e}"


def setup(root: Path, token: str = "", thread: int = 0, check: bool = True) -> bool:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if not token:
        print("GitHub 토큰을 붙여 넣고 Enter 를 누르세요 (마우스 오른쪽 클릭 또는 Ctrl+V).")
        print("방송 화면에 이 창이 보이지 않게 하세요.")
        token = input("> ")
    token = clean_token(token)
    if not token:
        print("입력이 없어서 저장하지 않았습니다.")
        return False
    if not token.startswith(("github_pat_", "ghp_")):
        print(f"주의: GitHub 토큰은 보통 github_pat_ 로 시작합니다 (입력: {token[:6]}..., {len(token)}글자).")
    if check:
        ok, why = check_token(token)
        if not ok:
            print(f"저장하지 않았습니다: {why}")
            return False
        print("토큰 확인 완료: 저장소에 접근됩니다.")
    token_path(root).write_text(token, encoding="utf-8")
    print(f"토큰 저장: {token_path(root)}")
    if thread:
        (fdir(root) / "config.json").write_text(json.dumps({"thread": thread}), encoding="utf-8")
    return True


def crash_text(exc: BaseException) -> str:
    return scrub("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
