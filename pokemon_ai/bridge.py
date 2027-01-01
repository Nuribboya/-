"""에뮬레이터 (gba_emu 의 gbaemu, 또는 mGBA 의 mgba_bridge.lua) 와 TCP 로 통신하는 클라이언트."""

from __future__ import annotations

import re
import socket
import struct
import time
import unicodedata

from .rom import R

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
        self._plan: dict[tuple[int, int], float] = {}     # (주소, 길이) -> 마지막으로 읽으려 한 때
        self._rom: dict[tuple[int, int], bytes] = {}
        self._wide: dict[tuple[int, int], tuple[float, bytes]] = {}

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
        return self._ok(line, self._tries([line])[0])

    @staticmethod
    def _ok(line: str, text: str) -> str:
        if text.startswith("ERR"):
            raise BridgeError(f"{line!r} -> {text}")
        return text

    def _tries(self, lines: list[str]) -> list[str]:
        """줄마다 답 하나. 답이 안 오면 다시 붙어서 세 번까지 묻는다. 묶음에 답이 안 왔으면 다음에는 한 줄씩 묻고,
        그런 일이 이어지면 (한 줄씩은 되는데 묶음은 안 되는 컴퓨터) 앞으로도 예전처럼 한 줄씩 묻는다"""
        late = False
        for attempt in range(3):
            try:
                if len(lines) > 1 and not late:
                    got, self._slips = self._ask(lines), 0
                    return got
                got = [self._exchange(line) for line in lines]
                if late:
                    self._slips += 1
                    self._ordered = self._slips < 2
                return got
            except (OSError, BridgeError) as e:  # socket.timeout, 연결 끊김 등
                late = isinstance(e, socket.timeout) and len(lines) > 1
                if attempt == 2:
                    note = f" [unpause: {self.unpause_log}]" if getattr(self, "unpause_log", "") else ""
                    raise BridgeError(f"에뮬레이터와 통신 실패: {e}{note}") from e
                self._reconnect(e)
                if isinstance(e, socket.timeout) and lines[0].split(" ", 1)[0] in ("PRESS", "WAIT"):
                    self._maybe_unpause()
        return []

    # 피드백(사용자, 4게임 동시): 방송 PC 에서 키를 잘못 눌러 mGBA 가 일시정지 -> READ 는 바로 답하지만 (lua 소켓
    # 콜백) PRESS/WAIT 는 frame 콜백에서만 끝나서 30분 넘게 '통신 실패: timed out'. 사용자가 집에 없어 직접 못 풂.
    # 게임 화면이 정말 멈췄는지 (pret gMain.vblankCounter2, 매 프레임 +1) 확인하고, 멈췄으면 그 포트의 mGBA 창에
    # 일시정지 단축키 (Ctrl+P) 를 보낸다. 풀리지 않으면 한 번 더 눌러 원래대로 돌려 놓고 10분간 다시 안 한다
    VBLANK_COUNTER = R.VBLANK_COUNTER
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

    def frames_moving(self) -> bool | None:
        """게임이 돌고 있는지. 일시정지면 False, 못 읽으면 None"""
        return self._frames_moving()

    def unpause(self) -> None:
        """이 판이 멈춰 있으면 푼다 (방금 한 번 시도했어도)"""
        self._unpause_at = 0.0
        self._maybe_unpause()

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
        return self._ask([line])[0]

    asks = 0                 # 지금까지 주고받은 횟수 (빨라졌는지 피드백에서 보려고)

    def _ask(self, lines: list[str]) -> list[str]:
        self.asks += 1
        self.sock.sendall("".join(line + "\n" for line in lines).encode())
        out = []
        while len(out) < len(lines):
            while b"\n" not in self._buf:
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise BridgeError("에뮬레이터 연결이 끊겼습니다")
                self._buf += chunk
            resp, self._buf = self._buf.split(b"\n", 1)
            out.append(resp.decode().strip())
        return out

    # --- 기본 명령 ---------------------------------------------------------
    def ping(self) -> bool:
        return self._cmd("PING") == "PONG"

    def game_code(self) -> str:
        return self._cmd("CODE")[3:].strip()

    READ_CHUNK = 1024  # 에뮬레이터는 응답을 한 번에 보내려다 소켓 버퍼가 차면 잘라 버린다 -> 큰 읽기는 나눠서

    # ---- 묶어 읽기 ----
    # 에뮬레이터는 게임을 한 번 돌릴 때마다 (1/60초) 밀린 줄에 답한다 (ai_link.c ai_link_poll). 상태 하나를 만드는 데 서른 곳
    # 넘게 하나씩 물으면 그만큼 기다려서, 행동 한 번 (16.6초) 에서 묻고 기다리는 시간이 AI 가 생각하는 시간보다 길었다.
    # -> 요즘 읽던 곳을 모두 한 번에 묻는다. 버튼을 보낼 때는 그 뒤에 붙여, 누르기가 끝난 순간의 값을 답과 함께 받는다
    FRESH = 0.05             # 초. 버튼을 새로 보내지 않았으면 이만큼은 방금 받은 값으로 답한다 (2배속에서 여섯 프레임)
    KEEP = 30.0              # 초. 이만큼 안 읽은 곳은 묶음에서 뺀다
    BATCH_BYTES = 3072       # 묶음 하나의 크기 (소켓 버퍼보다 훨씬 작게)
    BATCH_GAP = 32           # 이만큼 떨어진 곳까지는 한 줄로 합친다
    BATCH_PLACES = 150       # 묶음 하나의 줄 수 (에뮬레이터가 한 번에 받는 글은 8KB 까지)
    WIDE = 0.5               # 초. 1KB 가 넘는 읽기 (맵 전체) 는 버튼을 새로 보내기 전까지 이만큼 다시 쓴다
    CALM = 60                # 프레임. calm() 참고
    ROM = range(0x08000000, 0x0A000000)
    _ordered: bool | None = None
    _seen: list = []         # [(시작 주소, 바이트)] 방금 받은 값
    _seen_at = -1.0          # 받은 때 (time.perf_counter)
    _moved = False           # 마지막으로 상태를 본 뒤 게임을 움직였는지
    _slips = 0               # 묶음에는 답이 안 오고 한 줄씩은 온 횟수 (이어서)

    def _batches(self) -> bool:
        """여러 줄을 한꺼번에 보내도 순서대로 답하는 에뮬레이터 (우리 gbaemu) 인지. mGBA 의 lua 는 PRESS/WAIT 의 답만 늦게 온다.
        계기판 명령은 gbaemu 에만 있다. 숫자 없이 보내면 쓰는 법만 답하고, 게임이 일시정지 중이어도 바로 답한다"""
        if self._ordered is None:
            self._ordered = self._tries(["METER"])[0].startswith("ERR usage")
        return self._ordered

    def _spans(self) -> list[tuple[int, int]]:
        """요즘 읽던 곳. 최근 것부터 BATCH_BYTES 까지, 가까이 붙은 곳은 하나로"""
        old = time.perf_counter() - self.KEEP
        self._plan = {k: t for k, t in self._plan.items() if t > old}
        some, size = [], 0
        for a, n in sorted(self._plan, key=self._plan.__getitem__, reverse=True):
            size += n
            if size > self.BATCH_BYTES or len(some) >= self.BATCH_PLACES:
                break
            some.append((a, n))
        out: list[tuple[int, int]] = []
        for a, n in sorted(some):
            if out and a <= sum(out[-1]) + self.BATCH_GAP:
                a0, n0 = out[-1]
                out[-1] = (a0, max(n0, a + n - a0))
            else:
                out.append((a, n))
        return out

    def _look(self, first: str = "") -> None:
        """요즘 읽던 곳을 모두 한 번에 읽어 둔다. first = 그 앞에 함께 보낼 한 줄 (PRESS/WAIT)"""
        spans = self._spans()
        lines = ([first] if first else []) + [f"READ {a:x} {n}" for a, n in spans]
        got = self._tries(lines)
        if first:
            self._ok(first, got.pop(0))
        self._seen, self._seen_at = [], time.perf_counter()
        for (a, n), text in zip(spans, got):
            if text.startswith("OK") and len(text) == 3 + 2 * n:       # 잘린 답은 버린다 (필요하면 따로 읽는다)
                self._seen.append((a, bytes.fromhex(text[3:])))

    def _run(self, line: str) -> None:
        """게임을 움직이는 한 줄"""
        self._wide.clear()
        if self._batches():
            self._look(line)
        else:
            self._cmd(line)
        self._moved = True

    def calm(self) -> None:
        """버튼을 누른 뒤 상태 전체를 볼 때: 글이 넘어가고 화면이 바뀔 틈을 준다. 예전에는 서른 번 넘게 묻는 동안 저절로 이만큼
        지나갔고, 메뉴와 대화를 다루는 코드가 모두 거기에 맞춰져 있다"""
        moved, self._moved = self._moved, False
        if moved and self._batches():
            try:
                self._look(f"WAIT {self.CALM}")
            except EmulatorGone:
                raise
            except BridgeError:
                pass             # 일시정지 중: 읽기는 되니 예전처럼 지금 화면을 그대로 본다

    def hurry(self) -> None:
        """다음 calm() 을 건너뛴다 (같은 화면을 되풀이해서 지켜보는 곳)"""
        self._moved = False

    def read(self, addr: int, length: int) -> bytes:
        if length <= 0 or not self._batches():
            return self._read_alone(addr, length)
        if addr in self.ROM:                                # ROM 은 바뀌지 않는다
            if (addr, length) not in self._rom:
                self._rom[addr, length] = self._read_alone(addr, length)
            return self._rom[addr, length]
        now = time.perf_counter()
        if length > self.READ_CHUNK:                        # 맵 전체: go_to 한 번에 스무 번쯤 같은 것을 읽는다
            when, data = self._wide.get((addr, length), (-1.0, b""))
            if now - when > self.WIDE:
                data = self._read_alone(addr, length)
                self._wide[addr, length] = (now, data)
            return data
        self._plan[addr, length] = now
        if now - self._seen_at > self.FRESH:
            self._look()
        for base, data in self._seen:
            if base <= addr and addr + length <= base + len(data):
                return data[addr - base:addr - base + length]
        data = self._read_alone(addr, length)               # 요즘 안 읽던 곳
        self._seen.append((addr, data))
        return data

    def _read_alone(self, addr: int, length: int) -> bytes:
        parts = [(addr + i, min(self.READ_CHUNK, length - i)) for i in range(0, length, self.READ_CHUNK)]
        group = max(1, self.BATCH_BYTES // self.READ_CHUNK) if self._ordered else 1
        out = bytearray()
        for i in range(0, len(parts), group):
            lines = [f"READ {a:x} {n}" for a, n in parts[i:i + group]]
            got = [self._cmd(lines[0])] if len(lines) == 1 else [self._ok(x, y) for x, y in zip(lines, self._tries(lines))]
            for (a, n), text in zip(parts[i:i + group], got):
                data = bytes.fromhex(text[3:])
                if len(data) != n:
                    raise BridgeError(f"READ {a:x} {n}: got {len(data)} bytes")
                out += data
        return bytes(out)

    def screenshot(self, path: str) -> None:
        self._cmd(f"SHOT {path}")

    def press(self, keys: str, hold: int = 6, wait: int = 20) -> None:
        for k in keys.split("+"):
            if k.upper() not in VALID_KEYS:
                raise ValueError(f"알 수 없는 버튼: {k}")
        self._run(f"PRESS {keys.upper()} {hold} {wait}")

    def wait(self, frames: int) -> None:
        self._run(f"WAIT {frames}")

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
        self._wide.clear()
        self._seen_at, self._moved = -1.0, True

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
