"""자동 업데이트: GitHub 의 작업 브랜치에 새 버전이 올라오면 pokemon_ai 폴더를 스스로 바꾼다.

- START_ALL.bat 이 시작할 때 `py -m pokemon_ai update` 로 한 번 확인한다.
- 돌아가는 AI(--auto-update)는 10분마다 확인하고, 새 버전이 있으면 그 판의 일지를 쓰고
  새 코드로 스스로 다시 시작한다. 게임(에뮬레이터)은 그대로 계속된다.
- 4개 AI 가 동시에 받지 않도록 잠금 파일을 쓰고, 한 AI 가 받으면 나머지는 VERSION 파일이 바뀐 걸 보고 다시 시작한다.
- windows\\START_ALL.bat 은 사용자가 고친 설정이 들어 있고 실행 중일 수 있어서 덮어쓰지 않는다.
- 에뮬레이터(gbaemu.exe)는 START_ALL 을 켤 때만 바꾼다 (autostart.refresh_emulator). 돌아가는 중에는 건드리지 않는다.
"""

from __future__ import annotations

import io
import json
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

from .learning import file_lock

REPO = "Nuribboya/-"
BRANCH = "claude/ecstatic-sagan-trax0c"
API_URL = f"https://api.github.com/repos/{REPO}/commits/{BRANCH}"
ZIP_URL = "https://codeload.github.com/" + REPO + "/zip/{sha}"
PKG = Path(__file__).resolve().parent          # ...\pokemon_ai
VERSION_FILE = PKG / "VERSION"
CACHE_FILE = PKG.parent / "pokemon_ai_run" / "update_check.json"
CHECK_EVERY = 600        # 초. GitHub 무료 조회 한도(시간당 60회)를 넉넉히 지킨다
KEEP = {"windows/START_ALL.bat"}  # 덮어쓰지 않는 파일 (사용자 설정)


class UpdateAvailable(BaseException):
    """돌아가는 AI 에게 '새 버전이 있으니 판을 정리하고 다시 시작하라' 고 알리는 신호.
    일반 오류 처리(except Exception)에 잡히지 않도록 BaseException 을 쓴다."""


def local_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _get(url: str, accept: str = "", timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "pokemon-ai-updater",
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def remote_version(use_cache: bool = True) -> str:
    """브랜치 최신 커밋 번호. 최근에 확인했으면 저장해 둔 값을 쓴다 (AI 4개가 따로 묻지 않게)."""
    if use_cache:
        try:
            c = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if time.time() - c["at"] < CHECK_EVERY - 30 and c.get("sha"):
                return c["sha"]
        except (OSError, ValueError, KeyError):
            pass
    sha = _get(API_URL, "application/vnd.github.sha").decode().strip()
    if len(sha) != 40:
        raise ValueError(f"unexpected answer from GitHub: {sha[:60]}")
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps({"at": time.time(), "sha": sha}), encoding="utf-8")
    except OSError:
        pass
    return sha


def install(sha: str) -> int:
    """해당 커밋의 pokemon_ai 폴더를 받아 덮어쓴다. 바뀐 파일 수를 돌려준다."""
    data = _get(ZIP_URL.format(sha=sha), timeout=120)
    changed = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if "/pokemon_ai/" in n and not n.endswith("/")]
        if not names:
            raise ValueError("pokemon_ai folder not found in the download")
        for n in names:
            rel = n.split("/pokemon_ai/", 1)[1]
            if not rel or rel in KEEP or "__pycache__" in rel or ".." in Path(rel).parts:
                continue
            target = PKG / rel
            new = z.read(n)
            try:
                if target.exists() and target.read_bytes() == new:
                    continue
            except OSError:
                pass
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".updtmp")
            tmp.write_bytes(new)
            for attempt in range(20):
                try:
                    tmp.replace(target)
                    break
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.1)
            changed += 1
    VERSION_FILE.write_text(sha + "\n", encoding="utf-8")
    shutil.rmtree(PKG / "__pycache__", ignore_errors=True)  # 옛 코드 캐시가 남지 않게
    return changed


def update(verbose: bool = True) -> bool:
    """새 버전이 있으면 받아서 적용. 적용했으면 True. 인터넷이 안 되면 조용히 False."""
    try:
        sha = remote_version(use_cache=False)
    except Exception as e:
        if verbose:
            print(f"[업데이트] 확인 실패 (지금 버전으로 계속): {e}")
        return False
    with file_lock(PKG / "update.json"):
        if local_version() == sha:  # 다른 AI 가 방금 받았을 수도 있다
            if verbose:
                print(f"[업데이트] 최신 버전입니다 ({sha[:7]})")
            return False
        try:
            n = install(sha)
        except Exception as e:
            if verbose:
                print(f"[업데이트] 받기 실패 (지금 버전으로 계속): {e}")
            return False
    if verbose:
        print(f"[업데이트] 새 버전 {sha[:7]} 적용 (파일 {n}개 바뀜)")
    return True


class Watcher:
    """돌아가는 AI 안에서 주기적으로 새 버전을 확인한다."""

    def __init__(self, every: float = CHECK_EVERY):
        self.started_with = local_version()
        self.every = every
        self.last = time.time()

    def due(self) -> bool:
        return time.time() - self.last >= self.every

    def newer(self) -> bool:
        """새 버전이 있거나 다른 AI 가 이미 받아 놨으면 True"""
        self.last = time.time()
        if local_version() != self.started_with:
            return True
        try:
            return remote_version() != self.started_with
        except Exception:
            return False
