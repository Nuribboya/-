"""VOICE_SETUP.bat: AI 목소리(무료, 이 PC 에서만 돌아감)를 한 번 설치한다. pokemon_ai_run/voice 안에만 깔고 다른 파이썬은 건드리지 않는다.

Kokoro-82M (Apache 2.0) 을 kokoro-onnx 로 CPU 에서 돌린다. 그래픽카드는 게임 AI 가 쓰고 있어서 쓰지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from .rom import home as shared

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {   # 저장할 이름: (받을 이름, sha256)
    "kokoro.onnx": ("kokoro-v1.0.int8.onnx", "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"),
    "voices.bin": ("voices-v1.0.bin", "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
PACKAGES = ["kokoro-onnx==0.6.1", "onnxruntime==1.32.0", "soundfile==0.14.0"]
GOOD = ((3, 11), (3, 12), (3, 13))         # 이 묶음이 돌아가는 파이썬
THREADS = 2                                # 방송과 에뮬레이터가 쓸 CPU 를 남긴다
LOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
VC = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def home(root: Path) -> Path:
    return shared(root) / "voice"


def python_of(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def command(root: Path, out: str = "out") -> list[str]:
    h = home(root).resolve()
    return [str(python_of(h / "env")), "-u", str(Path(__file__).with_name("voice_worker.py")), str(h / "model"), str(h / out),
            str(THREADS)]


def installed(root: Path) -> bool:
    """다 깔려 있는지. 목소리 파일은 프로그램 다음에 받고, 확인이 끝나야 제 이름이 된다: 둘 다 있으면 빠진 것이 없다.

    마지막 '말해 보기' 만 실패한 설치도 쓴다. 정말 안 되면 show_voice 가 이유를 상황표에 적고 5분마다 다시 해 본다"""
    h = home(root)
    return python_of(h / "env").exists() and all((h / "model" / name).exists() for name in FILES)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def fetch(url: str, to: Path, want: str) -> None:
    if to.exists() and digest(to) == want:
        print(f"  {to.name}: 이미 있습니다")
        return
    tmp = to.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "pokemon-ai-updater"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        size, got, told = int(r.headers.get("Content-Length") or 0), 0, -1
        while part := r.read(1 << 18):
            f.write(part)
            got += len(part)
            if size and got * 10 // size != told:
                told = got * 10 // size
                print(f"  {to.name}: {got >> 20} / {size >> 20} MB", flush=True)
    if digest(tmp) != want:
        tmp.unlink()
        raise RuntimeError(f"{to.name} 을 제대로 받지 못했습니다. 다시 실행해 주세요")
    tmp.replace(to)


def _works(cmd: list[str]) -> bool:
    try:
        r = subprocess.run([*cmd, "-c", "import sys;print(*sys.version_info[:2])"], capture_output=True, text=True, timeout=30)
        return tuple(int(x) for x in r.stdout.split()) in GOOD
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _has_packages(env: Path) -> bool:
    try:
        return subprocess.run([str(python_of(env)), "-c", "import kokoro_onnx, soundfile"], capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def make_env(h: Path) -> None:
    """맞는 파이썬으로 따로 쓰는 환경을 만들고 꾸러미를 깐다. 맞는 파이썬이 없으면 그것도 이 폴더 안에만 받는다"""
    env = h / "env"
    if _has_packages(env):                 # 다시 실행했을 때. 방송이 쓰고 있는 것을 지우지 않는다
        print("  이미 있습니다")
        return
    shutil.rmtree(env, ignore_errors=True)
    found = next((c for c in ([sys.executable], ["py", "-3.13"], ["py", "-3.12"], ["py", "-3.11"]) if _works(c)), None)
    if found:
        subprocess.run([*found, "-m", "venv", str(env)], check=True)
        subprocess.run([str(python_of(env)), "-m", "pip", "install", "--disable-pip-version-check", *PACKAGES], check=True)
        return
    print("  이 PC 의 파이썬은 목소리 프로그램과 맞지 않아, 맞는 파이썬을 이 폴더 안에만 따로 받습니다")
    tool = h / "tool"
    subprocess.run([sys.executable, "-m", "venv", str(tool)], check=True)
    subprocess.run([str(python_of(tool)), "-m", "pip", "install", "--disable-pip-version-check", "uv==0.9.18"], check=True)
    uv = [str(python_of(tool)), "-m", "uv"]
    own = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(h / "python"), UV_CACHE_DIR=str(h / "cache"))
    subprocess.run([*uv, "venv", "--managed-python", "--python", "3.13", str(env)], check=True, env=own)
    subprocess.run([*uv, "pip", "install", "--python", str(python_of(env)), *PACKAGES], check=True, env=own)


def try_out(root: Path) -> dict:
    """한마디 만들어 본다: 되는지, 얼마나 빠른지"""
    jobs = [{"id": i, "text": t, "voice": v, "speed": 1.1, "effect": e} for i, (t, v, e) in enumerate((
        ("Hello! I am Scout, and I am going to be the champion.", "am_puck", ""),
        ("Patience. The race is long, and I have a plan.", "bm_george", ""),
        ("I pressed every button and one of them was correct!", "af_bella", "robot")))]
    r = subprocess.run(command(root, "try"), input="".join(json.dumps(j) + "\n" for j in jobs), capture_output=True, text=True,
                       timeout=300, creationflags=LOW)
    got = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    bad = next((g["error"] for g in got if "error" in g), None)
    said = [g for g in got if "path" in g]
    if bad or len(said) != len(jobs):
        raise RuntimeError(bad or r.stderr[-400:] or "목소리가 만들어지지 않았습니다")
    return {"speed": round(sum(g["seconds"] for g in said) / max(sum(g["took"] for g in said), 0.01), 1), "sample": said[0]["path"]}


def setup(root: Path) -> int:
    h = home(root).resolve()
    (h / "model").mkdir(parents=True, exist_ok=True)
    try:
        print("1/3 목소리 프로그램을 설치합니다 (몇 분 걸립니다)", flush=True)
        make_env(h)
        print("2/3 목소리를 받습니다 (약 120 MB)", flush=True)
        for name, (src, want) in FILES.items():
            fetch(BASE + src, h / "model" / name, want)
        print("3/3 말해 보는 중입니다", flush=True)
        d = try_out(root)
    except Exception as e:
        print(f"\n설치하지 못했습니다: {e}")
        if "DLL load failed" in str(e):
            print(f"마이크로소프트의 공식 실행 파일이 필요합니다. 이것을 설치하고 다시 실행해 주세요: {VC}")
        elif installed(root):
            print("필요한 것은 다 받았습니다. START_ALL.bat 이 켜져 있으면 5분마다 저절로 다시 해 봅니다")
        return 1
    print(f"\n다 됐습니다. 이 PC 는 말하는 속도의 {d['speed']}배로 목소리를 만듭니다."
          + (" 조금 느려서 AI 가 덜 자주 말할 수 있습니다." if d["speed"] < 1.3 else ""))
    print("들어 보려면:", d["sample"])
    return 0
