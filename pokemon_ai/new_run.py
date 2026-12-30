"""새 회차 (NEW_RUN_EMERALD.bat): 지난 회차의 세이브와 게임별 기록을 보관 폴더로 옮겨서, 다음에 켜면 네 판이 처음부터 시작한다.
아무것도 지우지 않는다. 네 AI 가 같이 쓰는 교훈과 지도 (shared), 목소리, 방송 기록은 그대로 둔다"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import autostart
from .rom import R

KEEP_IN = "old_runs"


def busy(home: Path, now: float | None = None) -> str:
    """아직 켜져 있는 것. 켜진 채로 옮기면 에뮬레이터는 끌 때 옛 장면을 다시 써 놓고, AI 는 새 판에 두 벌이 붙는다"""
    if autostart.port_open(autostart.EMERALD_PORT):
        return "게임 창이 아직 켜져 있습니다. 게임 창에서 Esc 를 눌러 꺼 주세요."
    now = now or time.time()
    for p in (home / "feedback").glob("beat_*.json"):
        try:
            if now - json.loads(p.read_text(encoding="utf-8")).get("t", 0) < 75:      # 켜져 있으면 1분마다 새로 적힌다
                return "START_ALL 검은 창이 아직 켜져 있거나 방금 꺼졌습니다. 그 창을 닫고 1분만 기다려 주세요."
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def pieces(home: Path) -> list[Path]:
    """이번 회차의 것: 에뮬레이터 폴더의 세이브와 이어하기, 게임별 기록 폴더와 상태 (클리어했다는 표시도 여기 있다: 남겨 두면
    막 시작한 새 회차를 끝난 회차로 알고 또 보관한다)"""
    emu = home / "emulator"
    return sorted([*emu.glob("*.sav"), *emu.glob("*.state")]) + sorted(p for p in home.glob("game*") if re.fullmatch(r"game\d+", p.name) and p.is_dir()) \
        + sorted(p for k in ("beat", "status") for p in (home / "feedback").glob(f"{k}_game*.json"))


def finished(home: Path) -> bool:
    """기록이 있는 판이 모두 클리어하고 쉬는 중인지 (__main__._cleared 가 적는 표시). 하나라도 모르면 아니라고 본다"""
    games = [p.name for p in home.glob("game*") if re.fullmatch(r"game\d+", p.name) and p.is_dir()]
    try:
        return bool(games) and all(json.loads((home / "feedback" / f"beat_{g}.json").read_text(encoding="utf-8"))["cleared"] is True for g in games)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _wait_closed(home: Path, nap) -> None:
    told = ""
    while why := busy(home):
        if why != told:
            print(why + " (꺼지면 저절로 이어집니다)", flush=True)
            told = why
        nap(2)


def auto(home: Path, nap=time.sleep) -> bool:
    """START_ALL 로 켰는데 지난 회차가 다 끝나 있으면 묻지 않고 보관해서, 이번에는 새 게임으로 시작하게 한다. 보관했으면 True"""
    if not finished(home):
        return False
    print("지난 회차의 모든 판이 클리어됐습니다. 보관하고 새 회차를 시작합니다. 옛 세이브는 지워지지 않습니다.", flush=True)
    _wait_closed(home, nap)
    try:
        box = archive(home)
    except OSError as e:
        print(f"보관하지 못해서 클리어한 판을 그대로 켭니다 ({type(e).__name__}).")
        return False
    print(f"보관했습니다: {box}")
    return True


def archive(home: Path) -> Path | None:
    """보관 폴더 (옮길 것이 없으면 None). 하나라도 못 옮기면 옮긴 것을 제자리로 돌려놓고 오류를 그대로 올린다"""
    todo = pieces(home)
    if not todo:
        return None
    done = [int(m[1]) for p in (home / KEEP_IN).glob("run*") if (m := re.fullmatch(r"run(\d+)", p.name))]
    box = home / KEEP_IN / f"run{max(done, default=0) + 1}"
    box.mkdir(parents=True)
    moved = []
    try:
        for p in todo:
            shutil.move(str(p), str(box / p.name))
            moved.append(p)
    except OSError:
        for p in moved:
            shutil.move(str(box / p.name), str(p))
        if not any(box.iterdir()):
            box.rmdir()
        raise
    return box


def run(root: Path, ask=input, nap=time.sleep) -> int:
    if R.name != "emerald":
        print("NEW_RUN_EMERALD.bat 으로 실행해 주세요.")
        return 1
    home = root / "emerald"
    if not pieces(home):
        print("보관할 판이 없습니다. 바로 처음부터 시작합니다.")
        return 0
    print("지금까지의 네 판을 보관하고, 새 게임 네 판을 처음부터 시작합니다. 옛 세이브는 지워지지 않습니다.")
    if ask("시작하려면 Y 를 누르고 Enter: ").strip().lower() not in ("y", "yes", "ㅛ"):
        print("그만두었습니다. 바뀐 것은 없습니다.")
        return 1
    _wait_closed(home, nap)
    try:
        box = archive(home)
    except OSError as e:
        print(f"옮기지 못해서 원래대로 돌려놓았습니다: {type(e).__name__}. 게임 창과 START_ALL 창을 모두 닫고 다시 실행해 주세요.")
        return 1
    print(f"보관했습니다: {box}\n교훈과 지도는 남겨 두었으니 새 회차에서도 그대로 씁니다.")
    return 0
