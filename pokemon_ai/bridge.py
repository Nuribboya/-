"""mGBA 에서 돌아가는 mgba_bridge.lua 와 TCP 로 통신하는 클라이언트."""

from __future__ import annotations

import re
import socket
import struct
import unicodedata

VALID_KEYS = ("A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L")


class BridgeError(RuntimeError):
    pass


def ascii_text(text: str) -> str:
    """방송 자막용: 영문 ASCII 한 줄로 정리 (악센트는 떼고, 그 외 비ASCII 는 버림)."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2014", "-").replace("\u2013", "-").replace("\u2026", "...").replace("\u00e9", "e")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[*_`#]+", "", text)  # 마크다운 기호
    return re.sub(r"\s+", " ", text).strip()


class MGBABridge:
    def __init__(self, host: str = "127.0.0.1", port: int = 8888, timeout: float = 30.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._buf = b""
        self.captions = True  # 자막 명령을 지원하는 에뮬레이터인지 (mGBA 브리지는 미지원)

    def close(self) -> None:
        self.sock.close()

    def _cmd(self, line: str) -> str:
        self.sock.sendall(line.encode() + b"\n")
        while b"\n" not in self._buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise BridgeError("mGBA 연결이 끊겼습니다")
            self._buf += chunk
        resp, self._buf = self._buf.split(b"\n", 1)
        text = resp.decode().strip()
        if text.startswith("ERR"):
            raise BridgeError(f"{line!r} -> {text}")
        return text

    # --- 기본 명령 ---------------------------------------------------------
    def ping(self) -> bool:
        return self._cmd("PING") == "PONG"

    def game_code(self) -> str:
        return self._cmd("CODE")[3:].strip()

    def read(self, addr: int, length: int) -> bytes:
        return bytes.fromhex(self._cmd(f"READ {addr:x} {length}")[3:])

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

    # --- 편의 함수 ---------------------------------------------------------
    def u8(self, addr: int) -> int:
        return self.read(addr, 1)[0]

    def u16(self, addr: int) -> int:
        return struct.unpack("<H", self.read(addr, 2))[0]

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]
