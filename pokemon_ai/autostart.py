"""한 번에 시작: Ollama 확인 -> 에뮬레이터(방송 모드 + AI 연결) 실행 -> 떠 있는 게임 수만큼 AI 창 열기.

  python -m pokemon_ai autostart --mode free      (윈도우에선 windows\\START_ALL.bat 더블클릭)

- 에뮬레이터가 이미 켜져 있으면 다시 켜지 않고 AI 만 붙인다.
- 에뮬레이터(gbaemu.exe) 위치는 처음에 바탕 화면/다운로드 등에서 찾아서 pokemon_ai_run/autostart.json 에 기억한다.
- 게임 수는 에뮬레이터의 AI 포트(8888, 8889, ...)가 몇 개 열려 있는지로 센다.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from .rom import R

BASE = Path(__file__).resolve().parent.parent  # pokemon_ai 폴더가 들어 있는 폴더
CONFIG = BASE / "pokemon_ai_run" / "autostart.json"
EMU_NAMES = ["gbaemu.exe", "gbaemu-sdl.exe"] if sys.platform == "win32" else ["gbaemu-sdl", "gbaemu"]


# ---- 에뮬레이터 찾기 ---------------------------------------------------------
def _walk(root: Path, depth: int):
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for e in entries:
        if e.is_file() and e.name in EMU_NAMES:
            yield Path(e.path)
    if depth > 0:
        for e in entries:
            if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$")) and e.name not in (
                    "node_modules", "AppData", "pokemon_ai_run", "__pycache__"):
                yield from _walk(Path(e.path), depth - 1)


def _session_size(exe: Path) -> int:
    try:
        return (exe.parent / "gbaemu_session.txt").stat().st_size
    except OSError:
        return 0


def find_emulator(extra_roots: list[Path] | None = None) -> Path | None:
    """gbaemu.exe 찾기. 여러 개면 '지난번 게임 목록(gbaemu_session.txt)'이 있는 것 -> 최근에 바뀐 것 순으로 고른다."""
    home = Path.home()
    # roots 를 주면 그 폴더들만 찾는다 (테스트용). 기본은 이 프로그램 폴더, 바탕 화면, 다운로드 등
    roots = extra_roots or [BASE, BASE / "gba_emu", home / "OneDrive" / "Desktop", home / "Desktop",
                            home / "Downloads", home / "OneDrive", Path("C:/GBA")]
    seen, hits = set(), []
    for r in roots:
        if r in seen or not r.exists():
            continue
        seen.add(r)
        for hit in _walk(r, 3):
            if hit.resolve() not in {h.resolve() for h in hits}:
                hits.append(hit)
            if len(hits) >= 20:
                break
    if not hits:
        return None
    hits.sort(key=lambda h: (_session_size(h) > 0, h.stat().st_mtime), reverse=True)
    if len(hits) > 1:
        print("gbaemu.exe 가 여러 개 있습니다. 이걸 씁니다 (바꾸려면 START_ALL.bat 의 EMU 설정):")
        for i, h in enumerate(hits[:5]):
            print(f"  {'*' if i == 0 else ' '} {h}" + ("  [지난 게임 목록 있음]" if _session_size(h) else ""))
    return hits[0]


# ---- 에뮬레이터 새 버전 --------------------------------------------------------
EMU_INFO = Path(__file__).with_name("emulator.json")     # 새 gbaemu.exe 의 지문 {"sha256": ...}
EMU_ZIP = "https://raw.githubusercontent.com/{repo}/{ref}/gba_emu/dist/GBA_Emulator_Windows.zip"


def refresh_emulator(exe: Path, fetch=None) -> bool:
    """에뮬레이터가 꺼져 있는 동안 gbaemu.exe 를 새 버전으로 바꾼다. 받은 파일의 지문이 이 프로그램에 적힌 것과 같을 때만 쓰고,
    예전 것은 gbaemu_old.exe 로 남긴다. 무엇이든 안 되면 지금 exe 를 그대로 쓴다. 바꿨으면 True"""
    from .updater import BRANCH, REPO, _get, local_version
    if exe.name.lower() != "gbaemu.exe":
        return False
    try:
        want = json.loads(EMU_INFO.read_text(encoding="utf-8"))["sha256"]
        if hashlib.sha256(exe.read_bytes()).hexdigest() == want:
            return False
        print("[업데이트] 에뮬레이터 새 버전을 받는 중입니다...", flush=True)
        data = (fetch or _get)(EMU_ZIP.format(repo=REPO, ref=local_version() or BRANCH), timeout=60)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            new = z.read(next(n for n in z.namelist() if n.split("/")[-1] == "gbaemu.exe"))
        if hashlib.sha256(new).hexdigest() != want:
            raise ValueError("받은 파일이 기대한 것과 다릅니다")
        fresh, old = exe.with_name("gbaemu_new.exe"), exe.with_name("gbaemu_old.exe")
        fresh.write_bytes(new)
        _swap(exe, old)
        try:
            _swap(fresh, exe)
        except OSError:
            _swap(old, exe)
            raise
    except Exception as e:
        print(f"[업데이트] 에뮬레이터는 지금 버전으로 계속합니다: {e}")
        return False
    print("[업데이트] 에뮬레이터를 새 버전으로 바꿨습니다 (예전 것은 gbaemu_old.exe 로 남겨 둠)")
    return True


def _swap(a: Path, b: Path) -> None:
    for attempt in range(20):          # 백신이 새 파일을 검사하느라 잠깐 잡고 있을 수 있다
        try:
            a.replace(b)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.25)


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(cfg: dict) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


# ---- 포트/Ollama ------------------------------------------------------------
def port_open(port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def count_games(base_port: int, limit: int = 16) -> int:
    n = 0
    while n < limit and port_open(base_port + n):
        n += 1
    return n


def wait_port(port: int, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if port_open(port):
            return True
        time.sleep(0.5)
    return False


def ollama_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=2):
            return True
    except Exception:
        return False


def ensure_ollama(url: str, wait_existing: float = 30.0) -> bool:
    if ollama_up(url):
        return True
    # 피드백(사용자 스크린샷): 부팅 직후 Ollama 앱(트레이)이 뜨기 전에 여기서 'ollama serve' 를 따로 켜면, 앱의 서버가
    # 'bind: Only one usage of each socket address' 로 계속 실패하고 모델이 '100% CPU' 로 돌았다.
    # 앱이 실행 중이면 그 서버가 뜰 때까지 먼저 기다린다
    if _ollama_app_running():
        print("Ollama 앱이 켜지는 중입니다. 기다립니다...")
        end = time.time() + wait_existing
        while time.time() < end:
            if ollama_up(url):
                return True
            time.sleep(1)
    print("Ollama 가 꺼져 있어서 켭니다...")
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    except OSError:
        print("ollama 명령을 찾을 수 없습니다. https://ollama.com 에서 설치했는지 확인하세요.")
        return False
    for _ in range(20):
        time.sleep(0.5)
        if ollama_up(url):
            return True
    print("Ollama 가 응답하지 않습니다. 시작 메뉴에서 Ollama 를 직접 실행해 보세요.")
    return False


def _ollama_app_running() -> bool:
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ollama app.exe"], capture_output=True, text=True,
                             timeout=10).stdout
        return "ollama app.exe" in out.lower()
    except Exception:
        return False


def warn_if_cpu(url: str, model: str) -> None:
    """모델을 한 번 불러 본 뒤 /api/ps 의 size_vram 으로 GPU 에 올라갔는지 본다 (CPU 면 응답이 수십 배 느림)"""
    base = url.rstrip("/")
    print(f"AI 모델({model})을 불러오는 중입니다. 처음엔 1~3분 걸릴 수 있어요...", flush=True)
    try:
        req = urllib.request.Request(base + "/api/generate", method="POST",
                                     data=json.dumps({"model": model, "prompt": "hi", "stream": False,
                                                      "options": {"num_predict": 1}}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180):
            pass
        with urllib.request.urlopen(base + "/api/ps", timeout=10) as r:
            models = json.loads(r.read()).get("models", [])
    except Exception as e:
        print(f"(GPU 확인을 건너뜁니다: {e})")
        return
    m = next((m for m in models if m.get("name", "").startswith(model.split(":")[0])), None)
    if not m or not m.get("size"):
        return
    gpu = m.get("size_vram", 0) / m["size"]
    if gpu < 0.95:
        print("=" * 60)
        print(f"경고: 모델이 GPU 에 {gpu:.0%} 만 올라갔습니다 (나머지는 CPU). AI 응답이 매우 느려집니다.")
        print("  1) AI 창을 모두 닫고  2) 트레이의 Ollama 를 Quit  3) 작업관리자에서 ollama.exe 가 남아 있으면 끝내기")
        print("  4) Ollama 를 다시 실행한 뒤 START_ALL.bat 을 다시 실행하세요.")
        print("  그래도 같으면 그래픽 메모리를 쓰는 다른 프로그램을 닫거나 LOCAL_CTX 를 3072 로 줄이세요.")
        print("=" * 60)
    else:
        print(f"모델이 GPU 에 올라갔습니다 ({gpu:.0%}).")


# ---- 모드별 AI 옵션 -----------------------------------------------------------
def mode_args(mode: str, local_model: str, local_ctx: int, coach_model: str) -> list[str]:
    if mode == "free":
        return ["--local-model", local_model, "--local-ctx", str(local_ctx), "--local-only"]
    if mode == "hybrid":
        return ["--local-model", local_model, "--local-ctx", str(local_ctx), "--model", coach_model]
    if mode == "claude":
        return ["--model", coach_model]
    raise ValueError(f"알 수 없는 모드: {mode}")


def agent_command(port: int, game: int, workdir_root: str, max_actions: int, extra: list[str]) -> list[str]:
    return [sys.executable, "-m", "pokemon_ai", "--port", str(port), "play",
            "--workdir", str(Path(workdir_root) / f"game{game}"), "--max-actions", str(max_actions)] + extra


# ---- 창 하나로 (기본) ----------------------------------------------------------
# 피드백: "exe(창)가 너무 많다" -> AI 4개 + 피드백 + Streamlabs 를 START_ALL 창 하나에서 돌리고,
# 줄마다 [AI1] 같은 머리표를 붙인다. 이 창을 닫거나 Ctrl+C 하면 모두 같이 멈춘다 (진행은 저장됨).
RESTART_WAIT = 60  # 초: 하위 프로그램이 오류로 끝나면 이만큼 쉬고 다시 띄운다


class OneWindow:
    def __init__(self) -> None:
        import threading
        self.procs: list[list] = []      # [이름, 명령, Popen]
        self.lock = threading.Lock()
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass

    def _env(self) -> dict:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"   # 한글/기호가 파이프에서 깨지거나 오류 나지 않게
        env["PYTHONUNBUFFERED"] = "1"       # 줄이 바로바로 보이게
        return env

    def start(self, name: str, cmd: list[str]) -> None:
        import threading
        p = subprocess.Popen(cmd, cwd=BASE, env=self._env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL)
        entry = [name, cmd, p]
        self.procs.append(entry)
        threading.Thread(target=self._pipe, args=(entry, p), daemon=True).start()

    def _pipe(self, entry, p) -> None:
        tag = f"[{entry[0]}]"
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip()
            try:                         # 창에 못 써도 계속 읽는다: 읽기를 그만두면 파이프가 차서 그 AI 가 print 에서 영영 멈춘다
                with self.lock:
                    print(f"{tag} {line}", flush=True)
            except Exception:
                pass

    def wait_forever(self) -> int:
        """하위 프로그램을 지켜보다가 오류로 끝나면 잠시 뒤 다시 띄운다. Ctrl+C 면 모두 정리."""
        print("\n모든 AI 가 이 창 하나에서 돌아갑니다. 멈추려면 이 창에서 Ctrl+C (또는 창 닫기).\n", flush=True)
        dead: dict[int, float] = {}
        try:
            while True:
                time.sleep(2)
                for i, (name, cmd, p) in enumerate(self.procs):
                    rc = p.poll()
                    if rc is None:
                        continue
                    if i not in dead:
                        dead[i] = time.time()
                        with self.lock:
                            print(f"[{name}] 끝남 (코드 {rc}). {RESTART_WAIT}초 뒤 다시 시작합니다.", flush=True)
                    elif time.time() - dead[i] >= RESTART_WAIT:
                        del dead[i]
                        self.procs[i] = [name, cmd, None]
                        self.procs.pop(i)
                        self.start(name, cmd)
                        break
        except KeyboardInterrupt:
            print("\n멈추는 중: 각 AI 가 저장하고 끝날 때까지 기다립니다...", flush=True)
            for _, _, p in self.procs:
                try:
                    p.wait(timeout=20)
                except Exception:
                    p.terminate()
            return 0


def emerald_setup(root: Path, exe: Path, count: int) -> list[str] | None:
    """에메랄드 전용 폴더에 에뮬레이터와 롬을 복사해 두고 켤 명령을 만든다. 파이어레드의 게임 목록과 세이브는 건드리지 않는다.
    세이브와 이어하기도 이 폴더에 쌓인다"""
    from .emerald_check import SHA1, find_rom
    place = root / "emulator"
    place.mkdir(parents=True, exist_ok=True)
    rom, mine = place / "emerald.gba", place / exe.name
    good = lambda p: p.is_file() and hashlib.sha1(p.read_bytes()).hexdigest() == SHA1
    if not good(rom):
        home = Path.home()
        print("에메랄드 롬을 찾는 중입니다 (이 폴더, 바탕 화면, 다운로드)...")
        found = find_rom([BASE, home / "OneDrive" / "Desktop", home / "Desktop", home / "Downloads", Path("C:/GBA")])
        if not found or not good(found):
            print("에메랄드 영문판(미국) 롬을 찾지 못했습니다. 바탕 화면이나 다운로드 폴더에 .gba 파일을 두고 다시 실행해 주세요.")
            return None
        shutil.copyfile(found, rom)
    if not mine.is_file() or mine.read_bytes() != exe.read_bytes():
        shutil.copy2(exe, mine)
    sound = exe.with_name("gbaemu_sound.txt")
    if sound.is_file() and not (place / sound.name).exists():
        shutil.copyfile(sound, place / sound.name)
    return [str(mine), *[str(rom)] * (count or EMERALD_GAMES)]


EMERALD_GAMES = 4
FIRERED_PORT, EMERALD_PORT = 8888, 9088


def running_game(port: int) -> str:
    """켜져 있는 에뮬레이터의 게임 코드 ('BPRE' 파이어레드, 'BPEE' 에메랄드). 못 읽으면 ''"""
    from .bridge import MGBABridge
    try:
        b = MGBABridge("127.0.0.1", port, timeout=5)
        try:
            return b.game_code()
        finally:
            b.close()
    except Exception:
        return ""


def open_agent_window(cmd: list[str], title: str) -> subprocess.Popen:
    if sys.platform == "win32":
        # 새 콘솔 창: 오류가 나도 창이 남도록 cmd /k
        line = subprocess.list2cmdline(cmd)
        return subprocess.Popen(f'cmd /k "title {title} && {line}"', cwd=BASE,
                                creationflags=subprocess.CREATE_NEW_CONSOLE)
    return subprocess.Popen(cmd, cwd=BASE)


def run_autostart(mode: str = "free", count: int = 0, base_port: int = 8888, emu: str | None = None,
                  emu_args: str = "--stream --ai", local_model: str = "qwen3-vl:4b-instruct", local_ctx: int = 4096,
                  coach_model: str = "claude-haiku-5-5", max_actions: int = 1000, workdir_root: str = "pokemon_ai_run",
                  ollama_url: str = "http://127.0.0.1:11434", extra: list[str] | None = None,
                  one_window: bool = True) -> int:
    from . import new_run
    extra = extra or []
    if mode in ("hybrid", "claude") and not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"{mode} 모드는 Claude API 키가 필요합니다. setx ANTHROPIC_API_KEY \"키\" 후 창을 다시 여세요.\n"
              "키 없이 하려면 무료 모드(free)를 쓰세요.")
        return 1
    if mode in ("free", "hybrid") and not ensure_ollama(ollama_url):
        return 1

    print(f"=== 포켓몬 {'에메랄드' if R.name == 'emerald' else '파이어레드'}를 시작합니다 ===")
    # 1) 에뮬레이터
    if R.name == "emerald":                      # 기록, 세이브, 교훈을 파이어레드와 섞지 않는다
        home = Path(workdir_root) if Path(workdir_root).is_absolute() else BASE / workdir_root
        workdir_root = str(home / "emerald")
        if base_port == FIRERED_PORT:            # 닫지 않은 파이어레드 AI 창이 에메랄드에 다시 붙어 키를 누르지 않게 번호를 다르게 쓴다
            base_port = EMERALD_PORT
            emu_args = f"{emu_args} --ai-port {base_port}"
    other = FIRERED_PORT if base_port == EMERALD_PORT else EMERALD_PORT
    if base_port in (FIRERED_PORT, EMERALD_PORT) and port_open(other):
        print("먼저 켠 에뮬레이터가 아직 켜져 있습니다. 그 창을 Esc 로 끄고 다시 실행해 주세요.")
        return 1
    if port_open(base_port):
        code = running_game(base_port)
        if code and R.code not in code:
            print(f"지금 켜져 있는 에뮬레이터는 다른 게임입니다 ({code}). 에뮬레이터 창을 Esc 로 끄고 다시 실행해 주세요.")
            return 1
        print("에뮬레이터가 이미 AI 연결 모드로 켜져 있습니다.")
        if R.name == "emerald" and new_run.finished(Path(workdir_root)):
            print("모든 판이 클리어됐습니다. 새 회차를 시작하려면 게임 창을 Esc 로 끄고, 이 창도 닫은 뒤 다시 켜 주세요.")
    else:
        cfg = load_config()
        path = Path(emu) if emu else Path(cfg["emulator"]) if cfg.get("emulator") else None
        if not emu and (not path or not path.exists() or _session_size(path) == 0):
            print("에뮬레이터(gbaemu.exe)를 찾는 중...")
            found = find_emulator()
            path = found or path
        if not path:
            print("에뮬레이터를 찾지 못했습니다. --emu 로 gbaemu.exe 경로를 알려 주세요.")
            return 1
        path = path.resolve()  # 에뮬레이터 폴더에서 실행하므로 절대 경로로
        cfg["emulator"] = str(path)
        save_config(cfg)
        if "--auto-update" in extra:
            refresh_emulator(path)
        print(f"에뮬레이터 실행: {path}")
        front = [str(path)]
        if R.name == "emerald":
            new_run.auto(Path(workdir_root))
            front = emerald_setup(Path(workdir_root), path, count)
            if not front:
                return 1
            path = Path(front[0])
        emu_cmd = front + shlex.split(emu_args, posix=sys.platform != "win32")
        if one_window:  # 에뮬레이터는 게임 창만 (검은 콘솔 창 없이). 출력은 기록 파일로
            log_dir = BASE / "pokemon_ai_run"
            log_dir.mkdir(parents=True, exist_ok=True)
            log = open(log_dir / "emulator.log", "ab")
            subprocess.Popen(emu_cmd, cwd=str(path.parent), stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            subprocess.Popen(emu_cmd, cwd=str(path.parent), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        if not wait_port(base_port, 30):
            print("에뮬레이터가 AI 포트를 열지 않았습니다. 게임이 하나도 없으면(빈 창) ROM 을 끌어다 놓은 뒤 다시 실행하세요.")
            return 1
        time.sleep(1.0)  # 나머지 게임 포트도 열릴 시간

    # 피드백(스크린샷: '[업데이트] 최신 버전입니다' 한 줄만 뜨고 에뮬레이터 창이 안 뜸): GPU 확인이 모델을 불러오느라
    # 아무 말 없이 최대 3분 걸렸다. 에뮬레이터를 먼저 띄우고, 확인하는 동안 기다리라고 알린다
    if mode in ("free", "hybrid"):
        warn_if_cpu(ollama_url, local_model)

    # 2) 게임 수
    n = count or count_games(base_port)
    print(f"게임 {n}개에 AI 를 붙입니다 (모드: {mode}).")

    # 3) 게임마다 AI 창
    margs = mode_args(mode, local_model, local_ctx, coach_model) + extra
    box = OneWindow() if one_window else None
    launch = (lambda cmd, title: box.start(title.replace(" ", ""), cmd)) if box else open_agent_window
    launch([sys.executable, "-m", "pokemon_ai", "show", "--root", str(workdir_root), "--screen-port", str(base_port - 1)], "Screen")
    for i in range(n):
        cmd = agent_command(base_port + i, i + 1, workdir_root, max_actions, margs)
        launch(cmd, f"AI {i + 1}")
        time.sleep(0.5)
    # 4) Streamlabs 토큰이 있으면 후원 자동 반영 창도 연다
    from .streamlabs import load_token
    if load_token(Path(workdir_root) if Path(workdir_root).is_absolute() else BASE / workdir_root):
        launch([sys.executable, "-m", "pokemon_ai", "streamlabs", "--root", str(workdir_root)], "Streamlabs")
        print("Streamlabs 후원 자동 반영 창도 열었습니다.")
    # 5) GitHub 토큰이 있으면 실시간 피드백 창도 연다
    from . import feedback
    froot = Path(workdir_root) if Path(workdir_root).is_absolute() else BASE / workdir_root
    if feedback.load_token(froot) and feedback.thread_number(froot):
        launch([sys.executable, "-m", "pokemon_ai", "feedback", "--root", str(workdir_root)], "Feedback")
        print("실시간 피드백 창도 열었습니다.")
    # 유튜브 API 키가 있으면 시청자 채팅 조종도
    from . import chatplay
    if chatplay.load_key(froot):
        launch([sys.executable, "-m", "pokemon_ai", "chat", "--root", str(workdir_root)], "Chat")
    # 6) 하이라이트 영상 만들기 (장면은 AI 들이 저장하고, 이 프로세스가 하나씩 mp4 로)
    launch([sys.executable, "-m", "pokemon_ai", "highlights", "--root", str(workdir_root)], "Highlights")
    if box:
        return box.wait_forever()
    print("시작했습니다. AI 창을 닫으면 그 AI 만 멈춥니다 (진행과 일지는 저장됨).")
    return 0
