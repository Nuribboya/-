"""mGBA 에서 돌아가는 mgba_bridge.lua 와 TCP 로 통신하는 클라이언트."""

from __future__ import annotations

import re
import socket
import struct
import time
import unicodedata

VALID_KEYS = ("A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L")


class BridgeError(RuntimeError):
    pass


class EmulatorGone(BridgeError):
    """RECONNECT_FOR 동안 다시 붙지 못함: 에뮬레이터 창이 닫혔거나 꺼짐"""


def ascii_text(text: str) -> str:
    """방송 자막용: 영문 ASCII 한 줄로 정리 (악센트는 떼고, 그 외 비ASCII 는 버림)."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2014", "-").replace("\u2013", "-").replace("\u2026", "...").replace("\u00e9", "e")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[*_`#]+", "", text)  # 마크다운 기호
    return re.sub(r"\s+", " ", text).strip()


class MGBABridge:
    RECONNECT_FOR = 600.0  # 초: 에뮬레이터가 멈추거나 다시 켜지는 동안 이만큼 다시 붙어 본다

    def __init__(self, host: str = "127.0.0.1", port: int = 8888, timeout: float = 30.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._buf = b""
        self.trouble = ""  # 연결 문제가 있으면 설명 (피드백용)
        self.captions = True  # 자막 명령을 지원하는 에뮬레이터인지 (mGBA 브리지는 미지원)

    def close(self) -> None:
        self.sock.close()

    def _reconnect(self, why: Exception) -> None:
        """연결이 끊기거나 응답이 없을 때 (창을 끌거나, PC 가 잠깐 멈추거나, 에뮬레이터를 다시 켠 경우)
        바로 죽지 않고 다시 붙는다. 오래 안 되면 BridgeError."""
        print(f"  [연결] 에뮬레이터 응답 없음 ({type(why).__name__}: {why}). 다시 연결합니다...")
        try:
            self.sock.close()
        except OSError:
            pass
        self._buf = b""
        end = time.time() + self.RECONNECT_FOR
        wait = 2.0
        self.trouble = f"reconnecting to the emulator since {time.strftime('%H:%M:%S')} ({type(why).__name__})"
        while True:
            try:
                self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
                print("  [연결] 다시 연결됐습니다.")
                self.trouble = ""
                return
            except OSError as e:
                if time.time() + wait > end:
                    raise EmulatorGone(f"에뮬레이터(포트 {self.port})에 다시 연결하지 못했습니다: {e}") from e
                time.sleep(wait)
                wait = min(wait * 2, 30.0)

    def _cmd(self, line: str) -> str:
        for attempt in range(3):
            try:
                text = self._exchange(line)
                break
            except (OSError, BridgeError) as e:  # socket.timeout, 연결 끊김 등
                if attempt == 2:
                    note = f" [unpause: {self.unpause_log}]" if getattr(self, "unpause_log", "") else ""
                    raise BridgeError(f"에뮬레이터와 통신 실패: {e}{note}") from e
                self._reconnect(e)
                if isinstance(e, socket.timeout) and line.split(" ", 1)[0] in ("PRESS", "WAIT"):
                    self._maybe_unpause()
        if text.startswith("ERR"):
            raise BridgeError(f"{line!r} -> {text}")
        return text

    # 피드백(사용자, 4게임 동시): 방송 PC 에서 키를 잘못 눌러 mGBA 가 일시정지 -> READ 는 바로 답하지만 (lua 소켓
    # 콜백) PRESS/WAIT 는 frame 콜백에서만 끝나서 30분 넘게 '통신 실패: timed out'. 사용자가 집에 없어 직접 못 풂.
    # 게임 화면이 정말 멈췄는지 (pret gMain.vblankCounter2, 매 프레임 +1) 확인하고, 멈췄으면 그 포트의 mGBA 창에
    # 일시정지 단축키 (Ctrl+P) 를 보낸다. 풀리지 않으면 한 번 더 눌러 원래대로 돌려 놓고 10분간 다시 안 한다
    VBLANK_COUNTER = 0x03003114
    UNPAUSE_EVERY = 600.0

    def _frames_moving(self) -> bool | None:
        try:
            a = self._exchange(f"READ {self.VBLANK_COUNTER:x} 4")
            time.sleep(1.5)
            b = self._exchange(f"READ {self.VBLANK_COUNTER:x} 4")
        except (OSError, BridgeError):
            return None
        if not (a.startswith("OK") and b.startswith("OK")):
            return None
        return a != b

    def pause_game(self) -> str:
        """사용자: 클리어한 판은 일시정지해서 나머지를 빨리 -> 에뮬레이터 창에서 이 판만 멈춘다 (윈도우 전용)"""
        import os
        if os.name != "nt":
            return "not Windows: pause it by hand (game number key, then P)"
        try:
            from . import winkeys
            hwnd = winkeys.gbaemu_window_for_port(self.port)
            if not hwnd:
                return "emulator window not found: pause it by hand (game number key, then P)"
            return winkeys.pause_gbaemu(self.port, hwnd)
        except Exception as e:
            return f"pause failed: {type(e).__name__}: {e}"

    def _maybe_unpause(self) -> None:
        import os
        if os.name != "nt" or time.time() - getattr(self, "_unpause_at", 0.0) < self.UNPAUSE_EVERY:
            return
        moving = self._frames_moving()
        if moving is not False:
            # 피드백: 고친 뒤에도 4판이 그대로 멈춤 -> 무엇을 봤는지 오류 문장에 남겨 피드백에서 보이게
            self.unpause_log = "frames could not be read" if moving is None else "frames are moving (not paused)"
            return
        self._unpause_at = time.time()
        try:
            from . import winkeys
            hwnd = winkeys.gbaemu_window_for_port(self.port)
            if hwnd:
                # 피드백: 방송은 gbaemu 한 창에 4판 -> F3 (전체 정지) 로 4판이 같이 멈춤. 제목을 보고 푼다
                did = winkeys.unpause_gbaemu(self.port, hwnd)
                print(f"  [연결] 에뮬레이터(포트 {self.port}) 화면이 멈춰 있음: {did}")
                moving = self._frames_moving()
                self.unpause_log = f"{did}; frames {'moving' if moving else 'still stopped'}"
                self.trouble = "" if moving else f"the emulator is still frozen ({did}): check the window"
                return
            hwnd = winkeys.mgba_window_for_port(self.port)
            if not hwnd:
                print(f"  [연결] 에뮬레이터(포트 {self.port})가 멈춘 것 같은데 창을 찾지 못했습니다.")
                self.unpause_log = "frames stopped, but no emulator window was found"
                return
            print(f"  [연결] 에뮬레이터(포트 {self.port}) 화면이 멈춰 있어 일시정지를 풉니다 (Ctrl+P).")
            winkeys.send_ctrl_key(hwnd, "P")
            if self._frames_moving() is False:
                winkeys.send_ctrl_key(hwnd, "P")   # 일시정지가 아니었다 -> 원래대로
                print("  [연결] 풀리지 않아 원래대로 돌려 놓았습니다. 에뮬레이터 창을 직접 확인해 주세요.")
                self.trouble = "the emulator looks frozen (not a pause): check the emulator window"
            else:
                print("  [연결] 다시 움직입니다.")
                self.trouble = ""
        except Exception as e:  # 창 조작이 안 되는 환경이어도 AI 는 계속 돈다
            print(f"  [연결] 일시정지 풀기 실패: {type(e).__name__}: {e}")
            self.unpause_log = f"failed: {type(e).__name__}: {str(e)[:80]}"

    def _exchange(self, line: str) -> str:
        self.sock.sendall(line.encode() + b"\n")
        while b"\n" not in self._buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise BridgeError("에뮬레이터 연결이 끊겼습니다")
            self._buf += chunk
        resp, self._buf = self._buf.split(b"\n", 1)
        return resp.decode().strip()

    # --- 기본 명령 ---------------------------------------------------------
    def ping(self) -> bool:
        return self._cmd("PING") == "PONG"

    def game_code(self) -> str:
        return self._cmd("CODE")[3:].strip()

    READ_CHUNK = 1024  # 에뮬레이터는 응답을 한 번에 보내려다 소켓 버퍼가 차면 잘라 버린다 -> 큰 읽기는 나눠서

    def read(self, addr: int, length: int) -> bytes:
        out = bytearray()
        while length > 0:
            n = min(length, self.READ_CHUNK)
            data = bytes.fromhex(self._cmd(f"READ {addr:x} {n}")[3:])
            if len(data) != n:
                raise BridgeError(f"READ {addr:x} {n}: got {len(data)} bytes")
            out += data
            addr += n
            length -= n
        return bytes(out)

    def screenshot(self, path: str) -> None:
        self._cmd(f"SHOT {path}")

    def press(self, keys: str, hold: int = 6, wait: int = 20) -> None:
        for k in keys.split("+"):
            if k.upper() not in VALID_KEYS:
                raise ValueError(f"알 수 없는 버튼: {k}")
        self._cmd(f"PRESS {keys.upper()} {hold} {wait}")

    def wait(self, frames: int) -> None:
        self._cmd(f"WAIT {frames}")

    # --- 방송 자막 (직접 만든 에뮬레이터 gba_emu 에서만 표시) ---
    def _caption(self, line: str) -> None:
        if not self.captions:
            return
        try:
            self._cmd(line)
        except BridgeError:
            self.captions = False

    def who(self, name: str) -> None:
        self._caption(f"WHO {ascii_text(name)[:40]}")

    def think(self) -> None:
        self._caption("THINK")

    def say(self, text: str) -> None:
        t = ascii_text(text)
        if t:
            self._caption(f"SAY {t[:390]}")

    def meter(self, line: str) -> None:
        self._caption(f"METER {ascii_text(line)[:300]}")

    def act(self, text: str) -> None:
        self._caption(f"ACT {ascii_text(text)[:90]}")

    def save_state(self, slot: int = 1) -> None:
        self._cmd(f"SAVE {slot}")

    def load_state(self, slot: int = 1) -> None:
        self._cmd(f"LOAD {slot}")

    def clip(self, seconds: int, path: str) -> None:
        """지나간 seconds 초의 화면을 path 에 저장 (gba_emu 전용)"""
        self._cmd(f"CLIP {seconds} {path}")

    # --- 편의 함수 ---------------------------------------------------------
    def u8(self, addr: int) -> int:
        return self.read(addr, 1)[0]

    def u16(self, addr: int) -> int:
        return struct.unpack("<H", self.read(addr, 2))[0]

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]
