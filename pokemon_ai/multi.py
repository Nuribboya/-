"""여러 판을 동시에: 직접 만든 에뮬레이터(gba_emu/gbaemu-sdl)에 같은 ROM 을 N 개 띄우고,
게임마다 AI 를 하나씩 붙인다. 방송용.

  python -m pokemon_ai multi --rom firered.gba --count 4 -- --max-actions 300

`--` 뒤는 각 AI 의 play 옵션으로 그대로 전달된다. 각 AI 의 노트/교훈/로그는 <workdir>/game1, game2 ... 에 따로 쌓인다.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

from .bridge import MGBABridge

REPO = Path(__file__).resolve().parent.parent


def _default_emu() -> Path:
    names = ["gbaemu.exe", "gbaemu-sdl.exe"] if sys.platform == "win32" else ["gbaemu-sdl"]
    for n in names:
        if (REPO / "gba_emu" / n).exists():
            return REPO / "gba_emu" / n
    return REPO / "gba_emu" / names[0]


DEFAULT_EMU = _default_emu()


def _pipe(prefix: str, stream) -> None:
    for line in iter(stream.readline, ""):
        sys.stdout.write(f"{prefix} {line}")
        sys.stdout.flush()


def _wait_ports(base: int, count: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    for i in range(count):
        while True:
            try:
                b = MGBABridge("127.0.0.1", base + i, timeout=2)
                ok = b.ping()
                b.close()
                if ok:
                    break
            except OSError:
                pass
            if time.time() > deadline:
                return False
            time.sleep(0.3)
    return True


def run_multi(emu: str, rom: str, count: int, base_port: int, workdir: str, emu_args: str, play_args: list[str]) -> int:
    emu_path = Path(emu)
    if not emu_path.exists():
        print(f"에뮬레이터 실행 파일이 없습니다: {emu_path}\n먼저 gba_emu 폴더에서 `make gbaemu-sdl` 로 빌드하세요.")
        return 1
    if not Path(rom).exists():
        print(f"ROM 파일이 없습니다: {rom}")
        return 1

    cmd = [str(emu_path)] + [rom] * count + ["--ai", "--ai-port", str(base_port)] + shlex.split(emu_args)
    print("에뮬레이터 실행:", " ".join(shlex.quote(c) for c in cmd))
    emu_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    threading.Thread(target=_pipe, args=("[에뮬]", emu_proc.stdout), daemon=True).start()

    if not _wait_ports(base_port, count):
        print("에뮬레이터의 AI 포트에 접속하지 못했습니다.")
        emu_proc.terminate()
        return 1

    root = Path(workdir).resolve()
    agents = []
    for i in range(count):
        wd = root / f"game{i + 1}"
        acmd = [sys.executable, "-m", "pokemon_ai", "--port", str(base_port + i), "play", "--workdir", str(wd)] + play_args
        p = subprocess.Popen(acmd, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=_pipe, args=(f"[AI{i + 1}]", p.stdout), daemon=True).start()
        agents.append(p)
        print(f"AI {i + 1} 시작 (포트 {base_port + i}, 기록: {wd})")

    try:
        for p in agents:
            p.wait()
        print("모든 AI 가 끝났습니다. 에뮬레이터 창은 직접 닫으세요 (Esc).")
        emu_proc.wait()
    except KeyboardInterrupt:
        print("\n중단 요청: AI 와 에뮬레이터를 정리합니다...")
        for p in agents:
            try:
                p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                p.terminate()
        try:
            emu_proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            emu_proc.terminate()
    return 0
