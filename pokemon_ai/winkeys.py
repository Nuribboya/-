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

from .rom import R

GBAEMU_TITLE = "나만의 GBA"
BASE_PORT = 9088 if R.name == "emerald" else 8888          # autostart: 판 i 는 포트 BASE_PORT + i - 1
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


def post_key(hwnd: int, vk: int) -> None:
    """창 메시지 큐에 키를 직접 넣는다 (창을 앞으로 가져올 필요 없음. SDL 은 lParam 의 스캔코드로 키를 안다)"""
    import ctypes
    user32 = ctypes.windll.user32
    WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
    sc = user32.MapVirtualKeyW(vk, 0) & 0xFF
    user32.PostMessageW(hwnd, WM_KEYDOWN, vk, 1 | (sc << 16))
    time.sleep(0.05)
    user32.PostMessageW(hwnd, WM_KEYUP, vk, 1 | (sc << 16) | (1 << 30) | (1 << 31))
    time.sleep(0.6)


def send_key(hwnd: int, vk: int) -> None:
    """창을 앞으로 가져와 진짜 키 입력 (다른 프로세스는 보통 앞으로 못 가져옴 -> 앞 창의 입력 스레드에 붙어서)"""
    import ctypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    VK_MENU, UP = 0x12, 0x0002
    user32.ShowWindow(hwnd, 9)
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    me = kernel32.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True))
    try:
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, UP, 0)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg_thread, False)
    time.sleep(0.4)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, UP, 0)
    time.sleep(0.6)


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


def unpause_gbaemu(port: int, hwnd: int, title=window_title, presses=None) -> str:
    """제목을 보고 멈춘 경우에만 누른다 (먼저 메시지로, 안 먹으면 창을 앞으로 가져와서). 한 일을 한 줄로 돌려준다"""
    presses = presses or [("post", post_key), ("focus", send_key)]
    idx = port - BASE_PORT
    with key_lock():
        t = title(hwnd)
        if "전체 정지" in t:
            for how, press in presses:
                press(hwnd, VK_F3)
                if "전체 정지" not in title(hwnd):
                    return f"all games were paused: pressed F3 ({how})"
            return f"all games are paused but F3 did not reach the window: {t[:90]}"
        if not 0 <= idx < 9:
            return f"no 'pause all', and port {port} is not a game slot: {t[:90]}"
        for how, press in presses:
            if f"조작: {idx + 1}번" not in title(hwnd):
                press(hwnd, 0x31 + idx)        # 숫자 키로 이 판을 고른다
            t = title(hwnd)
            if f"조작: {idx + 1}번" not in t:
                continue
            if "(정지)" not in t:
                return f"no pause shown in the window title: {t[:90]}"
            press(hwnd, VK_P)
            if "(정지)" not in title(hwnd):
                return f"game {idx + 1} was paused: pressed P ({how})"
        return f"keys did not reach the window: {title(hwnd)[:90]}"


def pause_gbaemu(port: int, hwnd: int, title=window_title, presses=None) -> str:
    """사용자: 클리어한 판은 일시정지 -> 이 판을 숫자 키로 고르고 P (이미 '(정지)' 면 그대로). 한 일을 한 줄로"""
    presses = presses or [("post", post_key), ("focus", send_key)]
    idx = port - BASE_PORT
    if not 0 <= idx < 9:
        return f"port {port} is not a game slot"
    with key_lock():
        for how, press in presses:
            if f"조작: {idx + 1}번" not in title(hwnd):
                press(hwnd, 0x31 + idx)
            t = title(hwnd)
            if f"조작: {idx + 1}번" not in t:
                continue
            if "(정지)" in t:
                return f"game {idx + 1} is already paused"
            press(hwnd, VK_P)
            if "(정지)" in title(hwnd):
                return f"game {idx + 1} paused: pressed P ({how})"
        return f"keys did not reach the window: {title(hwnd)[:90]}"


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
