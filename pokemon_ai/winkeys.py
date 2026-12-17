"""Windows 전용: 포트 번호로 그 포트를 연 mGBA 창을 찾아 단축키를 보낸다 (일시정지 풀기).

방송 PC 에 사람이 없을 때 mGBA 가 일시정지되면 (사용자가 키를 잘못 누름) AI 가 스스로 푼다.
"""

from __future__ import annotations

import subprocess
import time


def pid_for_port(port: int) -> int | None:
    """netstat -ano 에서 이 포트로 듣고 있는 (상대 주소 0.0.0.0:0) 프로세스 번호"""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15).stdout
    for line in out.splitlines():
        parts = line.split()
        if (len(parts) >= 5 and parts[0].upper() == "TCP" and parts[1].endswith(f":{port}")
                and parts[2] in ("0.0.0.0:0", "[::]:0", "*:*") and parts[-1].isdigit()):
            return int(parts[-1])
    return None


def windows_of_pid(pid: int) -> list[tuple[int, str]]:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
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
