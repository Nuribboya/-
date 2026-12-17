"""Windows 전용: 포트 번호로 그 포트를 연 에뮬레이터 창을 찾아 일시정지를 푼다.

방송 PC 에 사람이 없을 때 에뮬레이터가 일시정지되면 (사용자가 키를 잘못 누름) AI 가 스스로 푼다.
방송은 직접 만든 에뮬레이터 gbaemu (gba_emu/src/sdl_main.c) 한 창에 4판: F3 = 전체 정지 켜기/끄기,
숫자 1~9 = 조작할 판 고르기, P = 고른 판만 정지 켜기/끄기. 창 제목에 상태가 나온다
("| 전체 정지", "조작: N번 <이름>(정지)") -> 제목을 보고 정말 멈춰 있을 때만 누른다 (거꾸로 멈추게 하지 않게).
여러 AI 가 같은 창에 키를 보내므로 파일 잠금으로 한 번에 하나만 누른다.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from contextlib import contextmanager

GBAEMU_TITLE = "나만의 GBA"
BASE_PORT = 8888          # autostart: 판 i 는 포트 8888 + i - 1
VK_F3, VK_P = 0x72, 0x50


def pid_for_port(port: int) -> int | None:
    """netstat -ano 에서 이 포트로 듣고 있는 (상대 주소 0.0.0.0:0) 프로세스 번호"""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15).stdout
    for line in out.splitlines():
        parts = line.split()
        if (len(parts) >= 5 and parts[0].upper() == "TCP" and parts[1].endswith(f":{port}")
                and parts[2] in ("0.0.0.0:0", "[::]:0", "*:*") and parts[-1].isdigit()):
            return int(parts[-1])
    return None


def windows_of_pid(pid: int | None) -> list[tuple[int, str]]:
    """pid 의 보이는 창들 (pid 가 None 이면 모든 프로세스)"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if (pid is None or owner.value == pid) and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(proc(cb), 0)
    return found


def mgba_window_for_port(port: int) -> int | None:
    pid = pid_for_port(port)
    if pid is None:
        return None
    wins = windows_of_pid(pid)
    # 게임 창 (제목에 mGBA) 을 먼저, 스크립트 창 등은 뒤로
    wins.sort(key=lambda hw: ("mgba" not in hw[1].lower(), "script" in hw[1].lower()))
    return wins[0][0] if wins else None


def send_ctrl_key(hwnd: int, key: str) -> None:
    """창을 앞으로 가져와 Ctrl+<key> 를 누른다 (mGBA 기본 단축키: Ctrl+P = 일시정지 켜기/끄기)"""
    import ctypes
    user32 = ctypes.windll.user32
    VK_MENU, VK_CONTROL, UP = 0x12, 0x11, 0x0002
    user32.ShowWindow(hwnd, 9)                 # SW_RESTORE (최소화돼 있으면)
    user32.keybd_event(VK_MENU, 0, 0, 0)       # Alt 를 눌렀다 떼야 다른 프로세스 창을 앞으로 가져올 수 있다
    user32.keybd_event(VK_MENU, 0, UP, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    vk = ord(key.upper())
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, UP, 0)
    user32.keybd_event(VK_CONTROL, 0, UP, 0)
    time.sleep(0.5)


def window_title(hwnd: int) -> str:
    import ctypes
    user32 = ctypes.windll.user32
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def send_key(hwnd: int, vk: int) -> None:
    """창을 앞으로 가져와 키 하나 (SDL 은 앞에 있는 창의 키보드 입력만 받는다)"""
    import ctypes
    user32 = ctypes.windll.user32
    VK_MENU, UP = 0x12, 0x0002
    user32.ShowWindow(hwnd, 9)
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, UP, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, UP, 0)
    time.sleep(0.5)


@contextmanager
def key_lock(wait: float = 30.0):
    """여러 AI 프로세스가 같은 창에 동시에 키를 보내지 않게 (숫자 키 + P 사이에 끼어들면 다른 판을 건드림)"""
    path = os.path.join(tempfile.gettempdir(), "pokemon_ai_keys.lock")
    end = time.time() + wait
    fd = None
    while fd is None:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > 60:
                    os.remove(path)          # 죽은 프로세스가 남긴 잠금
                    continue
            except OSError:
                pass
            if time.time() > end:
                raise TimeoutError("another AI is pressing keys")
            time.sleep(0.5)
    try:
        yield
    finally:
        os.close(fd)
        try:
            os.remove(path)
        except OSError:
            pass


def unpause_gbaemu(port: int, hwnd: int, title=window_title, press=send_key) -> str:
    """제목을 보고 멈춘 경우에만 누른다. 무엇을 했는지 한 줄로 돌려준다"""
    with key_lock():
        t = title(hwnd)
        if "전체 정지" in t:
            press(hwnd, VK_F3)
            return "all games were paused (F3): pressed F3 to resume"
        idx = port - BASE_PORT
        if not 0 <= idx < 9:
            return f"not paused by F3, and port {port} is not a game slot: {t}"
        press(hwnd, 0x31 + idx)            # 숫자 키로 이 판을 고른다
        t = title(hwnd)
        if f"조작: {idx + 1}번" in t and "(정지)" in t:
            press(hwnd, VK_P)
            return f"game {idx + 1} was paused (P): pressed P to resume"
        return f"no pause shown in the window title: {t}"


def gbaemu_window_for_port(port: int) -> int | None:
    try:
        pid = pid_for_port(port)
    except Exception:
        pid = None
    for p in ([pid] if pid is not None else []) + [None]:     # 포트로 못 찾으면 제목으로
        h = next((h for h, t in windows_of_pid(p) if t.startswith(GBAEMU_TITLE)), None)
        if h:
            return h
    return None
