"""방송 PC 에 손대지 않고 새 회차로: 사용자가 부탁하면 ORDER 를 적어 올린다. 새 버전을 받아 다시 켜진 AI 가 자기 판에서 한 번만 한다.

사용자: 너가 알아서 재시작해주면 안되냐 (2회차가 넷 다 아차모로 시작한 뒤). 게임에 있는 리셋 (A+B+START+SELECT, pret main.c DoSoftReset) 을 누른다.
먼저 지금 장면을 슬롯 7 에 남기고, 새 게임 화면이 확인되지 않거나 기록 폴더를 못 옮기면 그 장면으로 돌아가 이어서 한다. 지우는 것은 없다"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .rom import R

# id: 한 번만 하도록 적어 두는 이름, until: 이 뒤에 켜면 하지 않는다 (UTC 초), 플레이 시간과 배지가 이 범위인 판만 (사용자가 먼저 새로 시작한 판은 두게)
ORDER = {"id": "run2_torchic", "until": 1798639200, "hours": (1, 12), "badges": 2}      # 2026-12-30 14:00 UTC 까지
KEEP_SLOT = 7                  # 돌아갈 장면
STALE_SLOTS = (1, 2, 8)        # 이어하기, 체크포인트, 전설: 옛 판이 남아 있으면 오프닝에서 되살리기 (agent.recover_from_intro) 가 불러온다


def _clock(bridge) -> tuple | None:
    """플레이 시간 (시, 분, 초). 게임이 아직 메모리를 준비하지 않았으면 None"""
    at = bridge.u32(R.SAVE_BLOCK2_PTR)
    if not 0x02000000 <= at < 0x02040000:
        return None
    raw = bridge.read(at + 0x0E, 4)
    return int.from_bytes(raw[:2], "little"), raw[2], raw[3]


def _wanted(st, order: dict, now: float) -> str:
    """하지 않을 까닭 ('' 이면 한다)"""
    if now > order["until"]:
        return "the order is too old"
    if st.in_intro:
        return "a new game is starting already"
    hours = int((st.play_time or "0").split(":")[0])
    if not order["hours"][0] <= hours < order["hours"][1] or len(st.badges) > order["badges"] or st.game_clear:
        return f"this is another run ({st.play_time}, {len(st.badges)} badges)"
    return ""


def _reset(bridge, tries: int = 40) -> bool:
    """리셋을 누르고, 저장된 게임이 없는 처음 화면 (플레이 시간 0) 이 될 때까지 본다"""
    bridge.press("A+B+SELECT+START", hold=6, wait=60)
    for _ in range(tries):
        if _clock(bridge) == (0, 0, 0):
            return True
        bridge.wait(30)
    return False


def _put_away(workdir: Path, box: Path, nap, tries: int = 20) -> None:
    box.mkdir(parents=True, exist_ok=True)
    for k in range(tries):                 # 방송 화면이나 피드백이 막 읽는 중이면 윈도우는 옮기지 못하게 한다
        try:
            if workdir.is_dir():
                shutil.move(str(workdir), str(box / workdir.name))
            break
        except OSError:
            if k == tries - 1:
                raise
            nap(0.5)
    for p in (workdir.parent / "feedback").glob(f"*_{workdir.name}.json"):
        if p.name.startswith(("beat_", "status_")):
            try:
                shutil.move(str(p), str(box / p.name))
            except OSError:
                pass                       # 새 판이 곧 덮어쓴다


def run(bridge, mem, workdir: Path, order: dict | None = None, now: float | None = None, nap=time.sleep) -> str:
    """이 판의 AI 를 만들기 전에 부른다. 한 일을 돌려준다 ('' = 할 일이 없었다)"""
    order = ORDER if order is None else order
    workdir = Path(workdir).resolve()
    home = workdir.parent
    mark = home / f"restart_{order.get('id')}_{workdir.name}.json"
    if R.name != "emerald" or not order or mark.exists():
        return ""
    try:
        why = _wanted(mem.state(), order, now or time.time())
        if not why:
            bridge.save_state(KEEP_SLOT)
    except Exception as e:
        return _tell(home, workdir.name, f"not restarted: {type(e).__name__}: {e}")
    if why:
        mark.write_text(json.dumps({"skipped": why}), encoding="utf-8")
        return ""
    try:
        if not _reset(bridge):
            raise RuntimeError(f"no fresh title screen after the reset (clock {_clock(bridge)})")
        _put_away(workdir, home / "old_runs" / order["id"], nap)
    except Exception as e:
        bridge.load_state(KEEP_SLOT)
        return _tell(home, workdir.name, f"not restarted, went back to the old run: {type(e).__name__}: {e}")
    mark.write_text(json.dumps({"t": time.time()}), encoding="utf-8")
    for slot in STALE_SLOTS:
        bridge.save_state(slot)
    workdir.mkdir(parents=True, exist_ok=True)
    return _tell(home, workdir.name, f"new game started, the old run is in old_runs/{order['id']}")


def _tell(home: Path, game: str, text: str) -> str:
    from . import feedback
    feedback.record(home, "restart", game, note=text)
    print(f"[새 회차] {game}: {text}", flush=True)
    return text
