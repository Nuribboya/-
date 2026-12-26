"""플레이 일지: 판(run)이 끝나면 "AI 가 이런 행동을 해서 이런 결과가 나왔다" 를 문서로 남기고,
다음 판 시작 때 그 조언을 AI 에게 다시 보여 준다.

만드는 파일 (<workdir> 아래)
  journal/run_<번호>_<날짜>.md   판 하나의 보고서 (사람이 읽는 문서)
  JOURNAL.md                    판마다 요약이 아래로 쌓이는 누적 일지
  next_run_advice.md            다음 판 AI 에게 보여 줄 조언 (영문)

자료는 log.jsonl (행동/상태 기록), runs.json (마일스톤), lessons.json (교훈) 에서 모은다.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path


def load_entries(workdir: Path, run_id: int) -> list[dict]:
    path = workdir / "log.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("run") == run_id:
            out.append(e)
    return out


def collect_facts(workdir: Path, run: dict, entries: list[dict]) -> dict:
    states = [e for e in entries if e.get("event") == "state"]
    actions = [e for e in entries if e.get("event") == "action"]
    map_counts = Counter(s.get("map", "?") for s in states)
    blocked = sum(1 for a in actions if "blocked" in str(a.get("result", "")))
    lessons_all = []
    try:
        lessons_all = json.loads((workdir / "lessons.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    started = run.get("started", "")
    new_lessons = [l for l in lessons_all if l.get("created", "") >= started]
    last = states[-1] if states else {}
    return {
        "run_id": run.get("id"),
        "started": started,
        "ended": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": run.get("model", "?"),
        "cost_usd": run.get("cost_usd", 0.0),
        "actions": run.get("actions", len(actions)),
        "by": Counter(a.get("by", "claude") for a in actions),
        "milestones": run.get("milestones", []),
        "map_counts": map_counts.most_common(6),
        "stuck": [e for e in entries if e.get("event") == "stuck"],
        "whiteouts": [e for e in entries if e.get("event") == "whiteout"],
        "blocked": blocked,
        "new_lessons": new_lessons,
        "end_map": last.get("map", "?"),
        "end_badges": last.get("badges", 0),
        "end_party": last.get("party", []),
        "game_clear": any(e.get("event") == "game_clear" for e in entries),
    }


def compress(actions: list[str]) -> str:
    """연속으로 같은 행동은 '×N' 으로 묶는다."""
    out, prev, n = [], None, 0
    for a in actions + [None]:
        if a == prev:
            n += 1
            continue
        if prev is not None:
            out.append(prev + (f" x{n}" if n > 1 else ""))
        prev, n = a, 1
    return "; ".join(out)


def auto_advice(f: dict) -> list[str]:
    """LLM 없이 기록만으로 만드는 조언 (영문)."""
    tips = []
    for s in f["stuck"][-3:]:
        rec = compress(s.get("recent", [])[-8:])
        tips.append(f"Last run you got stuck in {s.get('map', '?')} near ({s.get('x')},{s.get('y')}) "
                    f"repeating: {rec[:200]}. Try a different route or talk to people there.")
    for w in f["whiteouts"][-2:]:
        tips.append(f"Your team fainted in {w.get('map', '?')} (party: {', '.join(w.get('party', []))}). "
                    "Train and heal before going back there.")
    if f["blocked"] > max(20, f["actions"] // 5):
        tips.append(f"{f['blocked']} walks were blocked last run. Check the mini-map for exits before walking.")
    if f["map_counts"]:
        top, n = f["map_counts"][0]
        if n > max(80, f["actions"] // 3):
            tips.append(f"You spent {n} actions in {top}. If that area has no new goal, leave it sooner.")
    if not tips:
        tips.append(f"Last run ended in {f['end_map']} with {f['end_badges']} badge(s). Continue from there.")
    return tips


def parse_reflection(text: str) -> tuple[str, list[str]]:
    """Claude 회고에서 (한국어 요약, 영어 조언 목록) 추출."""
    ko, en = "", []
    m = re.search(r"#+\s*SUMMARY_KO\s*(.*?)(?=#+\s*ADVICE_EN|\Z)", text, re.S | re.I)
    if m:
        ko = m.group(1).strip()
    m = re.search(r"#+\s*ADVICE_EN\s*(.*)", text, re.S | re.I)
    if m:
        for line in m.group(1).splitlines():
            line = line.strip().lstrip("-*0123456789. )").strip()
            if line:
                en.append(line)
    return ko, en[:7]


def render_report(f: dict, summary_ko: str, advice: list[str]) -> str:
    by = ", ".join(f"{k} {v}" for k, v in f["by"].items()) or "-"
    lines = [
        f"# {f['run_id']}번째 판 보고서",
        "",
        f"- 기간: {f['started']} ~ {f['ended']}",
        f"- 모델: {f['model']} / 행동 {f['actions']}번 (누가: {by}) / API 비용 약 ${f.get('cost_usd', 0):.2f}",
        f"- 끝난 위치: {f['end_map']} / 배지 {f['end_badges']}개" + (" / **게임 클리어!**" if f["game_clear"] else ""),
        f"- 마지막 파티: {', '.join(f['end_party']) or '-'}",
        "",
    ]
    if summary_ko:
        lines += ["## 요약", "", summary_ko, ""]
    lines += ["## 진행 기록 (몇 번째 행동에서)", ""]
    if f["milestones"]:
        for m in f["milestones"]:
            ev = m["event"]
            label = f"배지 획득: {ev[6:]}" if ev.startswith("badge:") else f"처음 들어감: {ev[4:]}"
            lines.append(f"- {m['action']}번째: {label}")
    else:
        lines.append("- (새로 간 곳 없음)")
    lines += ["", "## 오래 머문 곳 (행동 수)", ""]
    lines += [f"- {name}: {n}" for name, n in f["map_counts"]] or ["- -"]
    lines += ["", "## 문제가 있었던 순간", ""]
    if not f["stuck"] and not f["whiteouts"]:
        lines.append("- 막힘/전멸 없음")
    for s in f["stuck"]:
        lines.append(f"- {s.get('actions')}번째 행동: **막힘** — {s.get('map')} ({s.get('x')},{s.get('y')}), "
                     f"반복한 행동: {compress(s.get('recent', [])[-8:])[:240]}")
    for w in f["whiteouts"]:
        lines.append(f"- {w.get('actions')}번째 행동: **전멸** — {w.get('map')} (파티: {', '.join(w.get('party', []))})")
    lines.append(f"- 막혀서 못 간 걸음: {f['blocked']}번")
    lines += ["", "## 이번 판에 새로 배운 교훈", ""]
    lines += [f"- #{l['id']} [{l.get('map') or 'general'}] {l.get('situation', '')} → {l.get('lesson', '')}"
              for l in f["new_lessons"]] or ["- (없음)"]
    lines += ["", "## 다음 판 AI 에게 줄 조언 (영문, 다음 판 시작 때 자동으로 보여 줌)", ""]
    lines += [f"- {a}" for a in advice]
    return "\n".join(lines) + "\n"


def write_journal(workdir: Path, f: dict, summary_ko: str, advice: list[str]) -> Path:
    jdir = workdir / "journal"
    jdir.mkdir(parents=True, exist_ok=True)
    stamp = f["started"].replace(":", "").replace(" ", "_").replace("-", "")
    path = jdir / f"run_{f['run_id']:03d}_{stamp}.md"
    path.write_text(render_report(f, summary_ko, advice), encoding="utf-8")

    entry = [f"## {f['run_id']}번째 판 ({f['started']})", "",
             f"행동 {f['actions']}번, {f['end_map']} 에서 끝, 배지 {f['end_badges']}개, "
             f"막힘 {len(f['stuck'])}번, 전멸 {len(f['whiteouts'])}번. 자세히: journal/{path.name}", ""]
    if summary_ko:
        entry += [summary_ko, ""]
    entry += ["다음 판 조언:"] + [f"- {a}" for a in advice] + [""]
    jpath = workdir / "JOURNAL.md"
    head = "" if jpath.exists() else "# 플레이 일지\n\n판이 끝날 때마다 아래에 기록이 쌓입니다.\n\n"
    with jpath.open("a", encoding="utf-8") as fp:
        fp.write(head + "\n".join(entry) + "\n")

    (workdir / "next_run_advice.md").write_text(
        f"(from run {f['run_id']}, ended in {f['end_map']} with {f['end_badges']} badge(s))\n"
        + "\n".join(f"- {a}" for a in advice) + "\n", encoding="utf-8")
    return path


def previous_advice(workdir: Path, limit: int = 1200) -> str:
    path = workdir / "next_run_advice.md"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")[:limit].strip()


REFLECT_PROMPT = """The play session is over. Below is the report of what you did in this run of Pokemon FireRed.
Write a short retrospective with exactly these two sections and nothing else. Do not call any tools.

### SUMMARY_KO
3-5 sentences IN KOREAN for the streamer: what happened, what went well, what went wrong.

### ADVICE_EN
3-7 bullet points IN ENGLISH for the AI playing the NEXT run: concrete, actionable advice
(where to go next, what to avoid, how to handle the problems seen in this run).

REPORT:
"""
