"""mGBA 에서 돌아가는 mgba_bridge.lua 와 TCP 로 통신하는 클라이언트."""

from __future__ import annotations

import socket
import struct

VALID_KEYS = ("A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L")


class BridgeError(RuntimeError):
    pass


class MGBABridge:
    def __init__(self, host: str = "127.0.0.1", port: int = 8888, timeout: float = 30.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._buf = b""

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
