"""경험 학습 계층: 플레이하면서 배운 것을 파일에 쌓고, 다음 판단에 다시 넣어준다.

- LessonBook   : "상황 -> 교훈" 기록 (lessons.json). 모델이 record_lesson 도구로 남기고,
                 현재 맵/상황과 관련된 것을 골라 매 에피소드·맵 이동 때 보여준다.
- MapMemory    : 맵별로 가본 칸, 막힌 방향, 다른 맵으로 이어지는 출구를 자동 기록 (maps.json).
                 현재 위치 주변 미니맵과 알려진 출구 목록을 만들어 준다.
- ProgressTracker : 진척(새 칸/새 맵/배지/레벨)이 없는 행동 수를 세서 '막힘'을 감지한다.
- RunLog       : 판(run)마다 마일스톤(배지, 첫 방문 맵)을 몇 번째 행동에서 달성했는지 기록 (runs.json).
                 판끼리 비교해서 실제로 나아지는지 확인하는 용도.

lessons.json / maps.json 은 판이 바뀌어도 계속 쌓인다. 이것이 '학습'되는 부분이다.

여러 판을 같이 돌리면(game1, game2 ...) 교훈과 지도는 <상위폴더>/shared/ 에 모아서 서로 나눠 쓴다.
한 AI 가 알아낸 길·교훈을 나머지도 바로 본다. 파일 잠금(.lock)으로 동시에 써도 깨지지 않게 한다.
로컬 모델은 record_lesson 을 잘 못 쓰므로, 막힘이 풀렸을 때 / 전멸 / 배지 획득 때 교훈을 자동으로 남긴다.
"""

from __future__ import annotations

import json
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .firered import GameState
from .pathing import STEP


def _load(path: Path, default):
    """없거나 깨진 파일은 default. 윈도우에서 다른 프로세스가 잠깐 잡고 있으면(접근 거부) 몇 번 다시 시도하고,
    그래도 안 되면 OSError 를 낸다 (빈 값으로 덮어써서 기록을 날리지 않도록)."""
    for attempt in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return default
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)
    return default


def _save(path: Path, data) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")  # 프로세스마다 다른 임시 파일
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(20):  # 윈도우: 다른 프로세스가 읽는 중이면 잠깐 실패할 수 있다
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


def _mtime(path: Path) -> tuple:
    """파일이 바뀌었는지 보는 표시 (시간이 같아도 크기가 다르면 바뀐 것)"""
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


@contextmanager
def file_lock(path: Path, timeout: float = 5.0):
    """여러 AI 프로세스가 같은 파일을 고칠 때 쓰는 간단한 잠금. 10초 넘은 잠금은 버려진 것으로 본다."""
    lock = path.with_name(path.name + ".lock")
    fd = None
    end = time.time() + timeout
    while fd is None:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except (FileExistsError, PermissionError):
            # 윈도우: 다른 AI 가 막 지우는 중인 잠금 파일은 '접근 거부'(PermissionError)로 나온다 -> 기다렸다 다시
            try:
                if time.time() - lock.stat().st_mtime > 10:
                    lock.unlink()
                    continue
            except OSError:
                continue
            if time.time() > end:
                break  # 잠금을 못 얻어도 멈추지는 않는다
            time.sleep(0.02)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
            try:
                lock.unlink()
            except OSError:
                pass


def ai_label(who: str) -> str:
    """'game2' -> 'AI #2'"""
    m = re.fullmatch(r"game(\d+)", who or "")
    return f"AI #{m.group(1)}" if m else (who or "?")


# ---------------------------------------------------------------------------
class LessonBook:
    MAX_LESSONS = 300

    def __init__(self, path: Path, who: str = "", shared: bool = False):
        self.path = path
        self.who = who          # 이 교훈책을 쓰는 AI (game1 ...). 교훈마다 누가 남겼는지 기록
        self.shared = shared    # 여러 AI 가 같이 쓰는 파일이면 True
        self._mtime: tuple = (0, 0)
        self.lessons: list[dict] = []
        self.refresh(force=True)

    def refresh(self, force: bool = False) -> None:
        """다른 AI 가 파일을 고쳤으면 다시 읽는다."""
        mt = _mtime(self.path)
        if not force and mt == self._mtime:
            return
        try:
            if self.shared:
                with file_lock(self.path):
                    self.lessons = _load(self.path, [])
            else:
                self.lessons = _load(self.path, [])
        except OSError as e:  # 다음에 다시 읽는다. 게임은 멈추지 않는다
            print(f"  [교훈 파일] 읽기 실패, 다음에 다시 시도: {e}")
            return
        self._mtime = mt

    def _write(self) -> None:
        _save(self.path, self.lessons)
        self._mtime = _mtime(self.path)

    def add(self, lesson: str, situation: str, map_name: str, context: str, replace_id: int = 0,
            auto: str = "") -> int:
        lesson, situation = lesson.strip(), situation.strip()
        if not lesson:
            raise ValueError("lesson is empty")
        if self.shared:
            with file_lock(self.path):
                self.lessons = _load(self.path, [])  # 잠근 상태에서 최신 내용 위에 더한다
                return self._add(lesson, situation, map_name, context, replace_id, auto)
        return self._add(lesson, situation, map_name, context, replace_id, auto)

    def add_auto(self, kind: str, lesson: str, situation: str, map_name: str, context: str) -> int:
        """자동 교훈: 같은 장소·같은 상황의 자동 교훈이 있으면 새 내용으로 바꾼다 (쌓여서 넘치지 않게)."""
        if self.shared:
            with file_lock(self.path):
                self.lessons = _load(self.path, [])
                rid = self._find_auto(kind, situation, map_name)
                return self._add(lesson, situation, map_name, context, rid, kind)
        return self._add(lesson, situation, map_name, context, self._find_auto(kind, situation, map_name), kind)

    def _find_auto(self, kind: str, situation: str, map_name: str) -> int:
        for x in self.lessons:
            if x.get("auto") == kind and x["map"] == map_name and x["situation"] == situation:
                return x["id"]
        return 0

    def _add(self, lesson: str, situation: str, map_name: str, context: str, replace_id: int, auto: str) -> int:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if replace_id:
            for item in self.lessons:
                if item["id"] == replace_id:
                    item.update(lesson=lesson, situation=situation, updated=now)
                    if self.who:
                        item["by"] = self.who
                    self._write()
                    return replace_id
            raise ValueError(f"no lesson with id {replace_id}")
        new_id = max((x["id"] for x in self.lessons), default=0) + 1
        item = {"id": new_id, "map": map_name, "context": context, "situation": situation,
                "lesson": lesson, "created": now, "updated": now, "shown": 0}
        if self.who:
            item["by"] = self.who
        if auto:
            item["auto"] = auto
        self.lessons.append(item)
        if len(self.lessons) > self.MAX_LESSONS:  # 가장 오래되고 덜 쓰인 것부터 정리
            self.lessons.sort(key=lambda x: (x["shown"], x["updated"]))
            self.lessons = self.lessons[len(self.lessons) - self.MAX_LESSONS:]
            self.lessons.sort(key=lambda x: x["id"])
        self._write()
        return new_id

    def relevant(self, map_name: str, context: str, limit: int = 6) -> list[dict]:
        self.refresh()
        def score(item):
            s = 0
            if item["map"] == map_name:
                s += 3
            elif not item["map"]:
                s += 1
            if item["context"] == context:
                s += 2
            return (s, item["updated"])

        picked = [x for x in sorted(self.lessons, key=score, reverse=True) if score(x)[0] >= 2][:limit]
        if picked:
            for x in picked:
                x["shown"] += 1
            if not self.shared:  # 같이 쓰는 파일은 볼 때마다 쓰지 않는다 (다음에 교훈을 더할 때 같이 저장)
                try:
                    self._write()
                except OSError:
                    pass
        return picked

    def from_others(self, items: list[dict]) -> list[dict]:
        return [x for x in items if x.get("by") and x.get("by") != self.who]

    @staticmethod
    def format(items: list[dict], me: str = "") -> str:
        if not items:
            return "(no relevant lessons yet)"

        def src(x):
            by = x.get("by")
            return f" (learned by {ai_label(by)})" if by and by != me else ""
        return "\n".join(f"- #{x['id']} [{x['map'] or 'general'}/{x['context']}] {x['situation']} -> {x['lesson']}{src(x)}"
                          for x in items)


# ---------------------------------------------------------------------------
class MapMemory:
    """맵 이름 -> {"visited": [[x,y],...], "blocked": {"x,y,DIR": n}, "exits": {"x,y,DIR": "Map (x,y)"}}"""

    def __init__(self, path: Path, shared: bool = False):
        self.path = path
        self.shared = shared
        self.maps: dict[str, dict] = {}
        self._cleared: set[tuple[str, str]] = set()  # 이번에 '막힘'에서 지운 칸 (합칠 때 되살아나지 않게)
        self._added: set[tuple[str, str]] = set()    # 아직 파일에 안 쓴 새 '막힘' 기록
        self._dirty = False
        self._mtime: tuple = (0, 0)
        self.merge(_load(path, {}))
        self._mtime = _mtime(path)

    def merge(self, raw: dict, authoritative: bool = False) -> None:
        """파일(또는 다른 AI)의 지도 기록을 내 기억에 합친다.
        authoritative: 같이 쓰는 파일에서 읽은 경우. 파일에서 사라진 '막힘'(다른 AI 가 지나간 벽)은 나도 지운다."""
        if authoritative:
            for name, mine in self.maps.items():
                disk = raw.get(name, {}).get("blocked", {})
                for k in [k for k in mine["blocked"] if k not in disk and (name, k) not in self._added]:
                    del mine["blocked"][k]
                    mine["by"].pop(k, None)
        for name, m in raw.items():
            mine = self._m(name)
            mine["visited"].update(tuple(p) for p in m.get("visited", []))
            for k, n in m.get("blocked", {}).items():
                if (name, k) not in self._cleared:
                    mine["blocked"][k] = max(mine["blocked"].get(k, 0), n)
            for k, v in m.get("exits", {}).items():
                mine["exits"].setdefault(k, v)
            for k, v in m.get("by", {}).items():
                mine["by"].setdefault(k, v)

    def refresh(self) -> None:
        """같이 쓰는 지도를 다른 AI 가 고쳤으면 합쳐 온다."""
        if not self.shared:
            return
        mt = _mtime(self.path)
        if mt == self._mtime:
            return
        try:
            with file_lock(self.path):
                self.merge(_load(self.path, {}), authoritative=True)
        except OSError as e:
            print(f"  [지도 파일] 읽기 실패, 다음에 다시 시도: {e}")
            return
        self._mtime = mt

    def _m(self, name: str) -> dict:
        return self.maps.setdefault(name, {"visited": set(), "blocked": {}, "exits": {}, "by": {}})

    def known(self, name: str) -> bool:
        return name in self.maps

    def visit(self, name: str, x: int, y: int) -> bool:
        """새로 가본 칸이면 True"""
        m = self._m(name)
        if (x, y) in m["visited"]:
            return False
        m["visited"].add((x, y))
        self._dirty = True
        return True

    def step(self, direction: str, before: tuple, after: tuple, who: str = "") -> None:
        """walk 한 걸음의 결과. before/after = (map_name, x, y). who = 알아낸 AI (game1 ...)"""
        name, x, y = before
        key = f"{x},{y},{direction}"
        m = self._m(name)
        if after == before:
            m["blocked"][key] = m["blocked"].get(key, 0) + 1
            if who:
                m["by"].setdefault(key, who)
            self._cleared.discard((name, key))
            self._added.add((name, key))
        else:
            self._added.discard((name, key))
            m["by"].pop(key, None)
            if m["blocked"].pop(key, None) is not None:
                self._cleared.add((name, key))
            if who and after[0] != name:
                m["by"].setdefault(key, who)
            if after[0] != name:
                m["exits"][key] = f"{after[0]} ({after[1]},{after[2]})"
                self.visit(after[0], after[1], after[2])
            else:
                self.visit(name, after[1], after[2])
        self._dirty = True

    def flush(self) -> None:
        if not self._dirty:
            return
        try:
            if self.shared:
                with file_lock(self.path):
                    self.merge(_load(self.path, {}), authoritative=True)  # 다른 AI 가 그동안 쓴 것까지 합쳐서 저장
                    self._write()
            else:
                self._write()
        except OSError as e:  # 기억은 그대로 두고 다음 행동 때 다시 저장한다
            print(f"  [지도 파일] 저장 실패, 다음에 다시 시도: {e}")
            return
        self._cleared.clear()
        self._added.clear()
        self._dirty = False

    def _write(self) -> None:
        _save(self.path, {n: {"visited": sorted(m["visited"]), "blocked": m["blocked"], "exits": m["exits"],
                              "by": m["by"]} for n, m in self.maps.items()})
        self._mtime = _mtime(self.path)

    def tile_notes(self, name: str, x: int, y: int, me: str = "") -> str:
        """지금 서 있는 칸에서 이미 해 본 것: 어느 방향이 막혔고 어느 방향이 어디로 이어지는지.
        작은 모델은 미니맵을 잘 못 읽어서, 같은 벽에 계속 부딪히지 않게 글로 직접 알려 준다."""
        m = self.maps.get(name)
        if not m:
            return ""
        lines = []
        for d in ("UP", "DOWN", "LEFT", "RIGHT"):
            key = f"{x},{y},{d}"
            by = m["by"].get(key, "")
            src = f" (found by {ai_label(by)})" if by and by != me else ""
            if key in m["exits"]:
                lines.append(f"- walking {d} from here leads to {m['exits'][key]}{src}")
            elif key in m["blocked"]:
                lines.append(f"- walking {d} from here is BLOCKED{src}. Do not try it again.")
        if not lines:
            return ""
        return "[Already tried from this exact tile]\n" + "\n".join(lines)

    def describe(self, name: str, px: int, py: int, rx: int = 7, ry: int = 5) -> str:
        m = self.maps.get(name)
        if not m:
            return f"[Map memory: {name}] never been here before."
        blocked_tiles = set()
        for key in m["blocked"]:
            x, y, d = key.split(",")
            dx, dy = STEP[d]
            blocked_tiles.add((int(x) + dx, int(y) + dy))
        exit_tiles = {(int(k.split(",")[0]), int(k.split(",")[1])) for k in m["exits"]}
        rows = []
        for y in range(py - ry, py + ry + 1):
            row = ""
            for x in range(px - rx, px + rx + 1):
                if (x, y) == (px, py):
                    row += "@"
                elif (x, y) in exit_tiles:
                    row += "E"
                elif (x, y) in m["visited"]:
                    row += "."
                elif (x, y) in blocked_tiles:
                    row += "#"
                else:
                    row += " "
            rows.append(f"y={y:>3} |{row}|")
        exits = [f"  from ({k.split(',')[0]},{k.split(',')[1]}) going {k.split(',')[2]} -> {v}" for k, v in sorted(m["exits"].items())]
        xs = [p[0] for p in m["visited"]] or [px]
        ys = [p[1] for p in m["visited"]] or [py]
        return "\n".join(
            [f"[Map memory: {name}] {len(m['visited'])} tiles explored (x {min(xs)}..{max(xs)}, y {min(ys)}..{max(ys)}).",
             f"Mini-map around you (x {px - rx}..{px + rx}): @=you .=walked #=blocked E=exit, blank=unexplored"]
            + rows
            + (["Known exits:"] + exits if exits else ["Known exits: none recorded yet"]))


# ---------------------------------------------------------------------------
@dataclass
class ProgressTracker:
    threshold: int = 40
    since_progress: int = 0
    best_levels: int = 0
    badges: int = 0
    recent: list[str] = field(default_factory=list)
    hops: list = field(default_factory=list)
    HOPS = 16

    def pacing(self, here: str, new_tile: bool, new_map: bool, levels: int, in_battle: bool) -> bool:
        """피드백(에메랄드 game2/4): 두 맵 사이를 한 시간 넘게 오갔는데 맵이 바뀔 때마다 '진행' 으로 세어 막힘 알림이 없었다 ->
        배틀도 레벨업도 처음 밟는 칸도 없이 같은 두 맵만 HOPS 번 바뀌면 막힘"""
        if new_tile or in_battle or levels > self.best_levels:
            self.hops = []
        elif new_map:
            self.hops = [m for m in self.hops if m in (here, self.hops[-1])] + [here]
            if len(self.hops) >= self.HOPS:
                self.since_progress, self.hops = len(self.hops), []
                return True
        return False

    def update(self, state: GameState, new_tile: bool, new_map: bool, action: str) -> bool:
        """행동 하나 뒤 호출. 막힘 경고를 띄울 시점이면 True."""
        self.recent = (self.recent + [action])[-12:]
        levels = sum(m.level for m in state.party)
        pacing = self.pacing(state.map_name, new_tile, new_map, levels, state.in_battle)
        progressed = new_tile or new_map or len(state.badges) > self.badges or levels > self.best_levels
        self.badges = max(self.badges, len(state.badges))
        self.best_levels = max(self.best_levels, levels)
        if pacing:
            return True
        if progressed or state.in_battle:  # 배틀 중 행동은 막힘으로 치지 않는다
            if progressed:
                self.since_progress = 0
            return False
        self.since_progress += 1
        return self.since_progress % self.threshold == 0


# ---------------------------------------------------------------------------
class RunLog:
    def __init__(self, path: Path, model: str):
        self.path = path
        self.runs: list[dict] = _load(path, [])
        self.run = {"id": len(self.runs) + 1, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "model": model, "actions": 0, "milestones": [], "whiteouts": 0, "stuck_alerts": 0}
        self.runs.append(self.run)
        self._seen = set()

    def milestone(self, event: str, actions: int) -> bool:
        if event in self._seen:
            return False
        self._seen.add(event)
        self.run["milestones"].append({"action": actions, "event": event})
        self.save()
        return True

    def bump(self, key: str) -> None:
        self.run[key] += 1
        self.save()

    def save(self) -> None:
        try:
            _save(self.path, self.runs)
        except OSError as e:
            print(f"  [판 기록] 저장 실패, 다음에 다시 시도: {e}")

    @staticmethod
    def report(path: Path) -> str:
        runs = _load(path, [])
        if not runs:
            return "기록된 판이 없습니다."
        lines = []
        for r in runs:
            badges = [f"{m['event'][6:]}@{m['action']}" for m in r["milestones"] if m["event"].startswith("badge:")]
            maps = sum(1 for m in r["milestones"] if m["event"].startswith("map:"))
            lines.append(f"#{r['id']} {r['started']} {r['model']} | 행동 {r['actions']} | 새 맵 {maps}개 | "
                         f"전멸 {r['whiteouts']} | 막힘 경고 {r['stuck_alerts']} | 배지: {', '.join(badges) or '없음'}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
class Learner:
    """에이전트가 쓰는 창구. 행동마다 after_action 을 부르면 알림 문구를 돌려준다."""

    def __init__(self, workdir: Path, model: str, stuck_threshold: int = 40, shared_dir: Path | None = None,
                 who: str = "", auto_lessons: bool = True):
        self.workdir = workdir
        self.who = who
        self.shared_dir = shared_dir
        home = workdir
        if shared_dir is not None:
            shared_dir.mkdir(parents=True, exist_ok=True)
            home = shared_dir
        self.lessons = LessonBook(home / "lessons.json", who=who, shared=shared_dir is not None)
        self.maps = MapMemory(home / "maps.json", shared=shared_dir is not None)
        if shared_dir is not None:
            self._import_own_history()
        self.progress = ProgressTracker(threshold=stuck_threshold)
        self.runlog = RunLog(workdir / "runs.json", model)
        self.auto_lessons = auto_lessons
        self.last_map: str | None = None
        self.fainted = False
        self.badges_seen: set[str] | None = None
        self.stuck_at: tuple[str, int, int] | None = None
        self.new_lessons: list[dict] = []   # 이번 행동에서 자동으로 남긴 교훈 (자막용)
        self.tips_used: list[dict] = []     # 이번 행동에서 다른 AI 에게 받은 교훈 (자막용)

    def _import_own_history(self) -> None:
        """공유를 켜기 전에 이 AI 가 혼자 쌓은 교훈/지도를 공유 폴더로 한 번 옮겨 담는다."""
        marker = self.workdir / ".shared_imported"
        if marker.exists():
            return
        old_lessons = _load(self.workdir / "lessons.json", [])
        for x in old_lessons:
            try:
                self.lessons.add(x["lesson"], x.get("situation", ""), x.get("map", ""), x.get("context", "overworld"))
            except (KeyError, ValueError):
                pass
        old_maps = _load(self.workdir / "maps.json", {})
        if old_maps:
            self.maps.merge(old_maps)
            self.maps._added |= {(n, k) for n, m in old_maps.items() for k in m.get("blocked", {})}
            self.maps._dirty = True
            self.maps.flush()
        self.workdir.mkdir(parents=True, exist_ok=True)
        marker.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")

    @staticmethod
    def context(state: GameState) -> str:
        return "battle" if state.in_battle else "overworld"

    def briefing(self, state: GameState) -> str:
        if getattr(state, "in_intro", False):
            from .journal import previous_advice
            advice = previous_advice(self.workdir)
            return (f"[Advice from your previous run]\n{advice}\n\n" if advice else "") + state.summary()
        self.maps.refresh()
        lessons = self.lessons.relevant(state.map_name, self.context(state))
        from .journal import previous_advice
        advice = previous_advice(self.workdir)
        head = f"[Advice from your previous run]\n{advice}\n\n" if advice else ""
        shared = " (shared by all AIs playing in parallel)" if self.shared_dir is not None else ""
        return (head + f"[Lessons learned from past play{shared}]\n{LessonBook.format(lessons, self.who)}\n\n"
                f"{self.maps.describe(state.map_name, state.x, state.y)}")

    def record_step(self, direction: str, before: tuple, after: tuple) -> None:
        self.maps.step(direction, before, after, self.who)

    def tile_notes(self, state: GameState) -> str:
        if state.in_intro or state.in_battle:
            return ""
        self.maps.refresh()
        return self.maps.tile_notes(state.map_name, state.x, state.y, self.who)

    def after_action(self, state: GameState, action: str, actions: int, wiped: GameState | None = None) -> tuple[list[str], dict]:
        """wiped = 이 행동 안에서 전멸한 순간 (그 뒤의 글까지 읽고 돌아와 state 는 이미 센터에서 회복된 뒤일 때).
        반환: (모델에게 보여줄 알림들, 이벤트 플래그 {"checkpoint": bool, "whiteout": bool})"""
        notices: list[str] = []
        events = {"checkpoint": False, "whiteout": False, "stuck": False, "first_visit": False, "badge": False}
        self.new_lessons, self.tips_used = [], []
        self.runlog.run["actions"] = actions
        if getattr(state, "in_intro", False):  # 오프닝/메뉴: 지도 기억, 마일스톤, 막힘 경고에서 제외
            self.progress.recent = (self.progress.recent + [action])[-12:]
            return notices, events

        self.maps.refresh()
        first_ever = not self.maps.known(state.map_name)
        new_tile = self.maps.visit(state.map_name, state.x, state.y)
        new_map = state.map_name != self.last_map
        if new_map and self.last_map is not None:
            if self.runlog.milestone(f"map:{state.map_name}", actions) and first_ever:
                events["checkpoint"] = True
            events["first_visit"] = first_ever
            lessons = self.lessons.relevant(state.map_name, self.context(state), limit=4)
            self.tips_used = self.lessons.from_others(lessons)
            notices.append(f"Entered {state.map_name}." + (" First time ever here." if first_ever else "")
                           + (f"\nLessons for this place:\n{LessonBook.format(lessons, self.who)}" if lessons else ""))
        self.last_map = state.map_name

        if self.badges_seen is None:
            self.badges_seen = set(state.badges)
        for b in state.badges:
            if b not in self.badges_seen:
                self.badges_seen.add(b)
                self.runlog.milestone(f"badge:{b}", actions)
                events["checkpoint"] = True
                events["badge"] = True
                notices.append(f"NEW BADGE: {b}! Consider recording a lesson about what worked for this gym.")
                self._auto("badge", f"won the {b} at {state.map_name}",
                           f"It worked with this party: {self._party(state)}. Aim for similar levels before this gym.",
                           state.map_name, "battle")

        all_fainted = bool(state.party) and all(m.hp == 0 for m in state.party)
        lost = state if all_fainted else wiped
        if lost is not None and not self.fainted:
            events["whiteout"] = True
            self.runlog.bump("whiteouts")
            notices.append("WHITEOUT: all your Pokémon fainted. Reflect on why (levels, type matchups, not healing) "
                           "and call record_lesson so it doesn't happen again.")
            foe = lost.battle_enemy
            self._auto("whiteout", "all Pokémon fainted here" + (f" (against {foe.species} Lv{foe.level})" if foe else ""),
                       f"The party was {self._party(lost)}. Heal at a Pokémon Center and train to higher levels "
                       "before coming back; use moves the enemy is weak to.", lost.map_name, "battle")
        self.fainted = all_fainted

        was_stuck = self.progress.since_progress >= self.progress.threshold
        stuck_for = self.progress.since_progress
        if was_stuck and self.stuck_at and (new_tile or new_map) and not state.in_battle:
            m, sx, sy = self.stuck_at
            what = "; ".join(a[:70] for a in (self.progress.recent + [action])[-3:])
            self._auto("unstuck", f"stuck near ({sx},{sy}) for {stuck_for} actions",
                       f"What finally made progress: {what}"
                       + (f" (it led to {state.map_name})" if state.map_name != m else ""), m, "overworld")
            self.stuck_at = None
        if self.progress.update(state, new_tile, new_map, action):
            events["stuck"] = True
            self.stuck_at = (state.map_name, state.x, state.y)
            self.runlog.bump("stuck_alerts")
            recent = "\n".join(f"  - {a}" for a in self.progress.recent)
            notices.append(
                f"STUCK ALERT: no progress (no new tile, map, badge or level) for {self.progress.since_progress} actions.\n"
                f"Recent actions:\n{recent}\n"
                "Stop repeating. Look at the mini-map for unexplored directions and known exits, re-read the screen, "
                "consider talking to NPCs or checking the menu. Record a lesson about what did NOT work.")
        self.maps.flush()
        return notices, events

    @staticmethod
    def _party(state: GameState) -> str:
        return ", ".join(f"{m.species} Lv{m.level}" for m in state.party) or "(empty)"

    def _auto(self, kind: str, situation: str, lesson: str, map_name: str, context: str) -> None:
        """막힘이 풀렸을 때 / 전멸 / 배지 때 자동으로 교훈을 남긴다 (로컬 모델은 record_lesson 을 거의 안 쓴다)."""
        if not self.auto_lessons:
            return
        try:
            lid = self.lessons.add_auto(kind, lesson, situation, map_name, context)
        except (OSError, ValueError):
            return
        self.new_lessons.append({"id": lid, "kind": kind, "situation": situation, "lesson": lesson, "map": map_name})
