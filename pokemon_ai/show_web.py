"""세로 방송 화면을 방송 프로그램에 넘겨주는 작은 웹 서버. Streamlabs 의 '브라우저 소스'가 http://127.0.0.1:8886/ 을 연다.

- 이 컴퓨터 안에서만 열린다. 다른 웹 사이트가 몰래 읽어 가려는 요청은 거절한다.
- 무엇을 어디에 놓을지는 show_tall.py 가 정하고, 페이지(show_assets/vertical.html)는 받은 대로 놓기만 한다.
- 게임 화면은 에뮬레이터(gba_emu/src/feed.c)에서 페이지로 바로 가고 이 프로그램을 거치지 않는다.
- 페이지가 하나도 열려 있지 않으면 아무 일도 하지 않는다 (세로 방송을 안 쓰면 PC 부담 0).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import queue
import socketserver
import struct
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from . import show_art as art
from .show_canvas import Canvas

PAGE = Path(__file__).resolve().parent / "show_assets" / "vertical.html"
MOST_PAGES = 3               # 방송 프로그램 + 미리 보기 창 두 개 (에뮬레이터의 그림 통로 수와 같게: feed.c 의 FEEDS)
MOST_WAITING = 60            # 이만큼 밀리면 멈춘 페이지로 보고 끊는다 (페이지가 알아서 다시 붙는다)
QUIET = 1.0                  # 초: 바뀐 게 없어도 이 간격으로 '방송 중' 신호를 보낸다

WORKER = """// START_ALL 보다 방송 프로그램을 먼저 켜도 페이지가 열리게, 마지막으로 본 페이지를 보관해 둔다
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.destination === 'document') e.respondWith(fetch(e.request.url).catch(() => caches.match('/')));
});
"""


def pack(commands: list, blob: bytes = b"") -> bytes:
    """묶음 하나 = 머리말 길이(4) + 그림 길이(4) + 명령 목록(JSON) + 그림(RGBA, IMAGE 명령 순서대로)"""
    head = json.dumps(commands, separators=(",", ":")).encode()
    return struct.pack("<II", len(head), len(blob)) + head + blob


def _robots() -> str:
    """쉬는 화면에 놓을 로봇 네 대 (data: 주소)"""
    row = Image.new("RGBA", (art.ROBOT_W * 4 + 12, art.ROBOT_H), (0, 0, 0, 0))
    for i in range(4):
        row.paste(art.robot(i, 1, "happy"), (i * (art.ROBOT_W + 4), 0))
    out = io.BytesIO()
    row.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def page(frames_port: int) -> tuple[bytes, str]:
    """(페이지, 판 번호). 판 번호가 달라지면 열려 있던 페이지가 스스로 새로 고친다"""
    html = PAGE.read_text(encoding="utf-8")
    version = hashlib.sha256(html.encode()).hexdigest()[:12]
    font = base64.b64encode(art.FONTS["head"].read_bytes()).decode()
    for key, value in (("__FRAMES__", str(frames_port)), ("__VERSION__", version), ("__ROBOTS__", _robots()), ("__FONT__", font)):
        html = html.replace(key, value)
    return html.encode(), version


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"     # 윈도우에서는 이 옵션이 남이 쓰는 번호까지 같이 열어 버린다

    def server_bind(self) -> None:            # HTTPServer 의 것은 여기서 컴퓨터 이름을 찾느라 몇 초 멈출 수 있다
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Web:
    """열려 있는 페이지들에게 똑같은 묶음을 보낸다"""

    def __init__(self, port: int, frames_port: int, now=time.monotonic):
        self.now = now
        self.html, self.version = page(frames_port)
        self.lines: list[queue.Queue] = []
        self.lock = threading.Lock()
        self.joined = 0                       # 페이지가 붙을 때마다 +1: 그리는 쪽이 처음부터 다시 보낸다
        self.sent_at = -1e9
        self.seen = ("", -1e9)                # 페이지가 알려 온 크기와 초당 장수, 그 시각
        self.server = _Server(("127.0.0.1", port), type("Handler", (_Handler,), {"web": self}))
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, name="vertical-page", daemon=True).start()

    @property
    def pages(self) -> int:
        return len(self.lines)

    def close(self) -> None:
        with self.lock:
            for q in self.lines:
                q.put(None)
            self.lines = []
        self.server.shutdown()
        self.server.server_close()

    def join(self) -> queue.Queue | None:
        with self.lock:
            if len(self.lines) >= MOST_PAGES:
                return None
            q: queue.Queue = queue.Queue()
            q.put(pack([["HELLO", self.version]]))
            self.lines.append(q)
            self.joined += 1
            return q

    def leave(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.lines:
                self.lines.remove(q)

    def push(self, commands: list, blob: bytes = b"") -> None:
        """바뀐 것이 있으면 보내고, 없어도 가끔 신호를 보낸다 (끊기면 페이지가 '곧 돌아옵니다' 화면으로 바뀐다)"""
        t = self.now()
        if not commands and t - self.sent_at < QUIET:
            return
        self.sent_at = t
        data = pack(commands, blob)
        with self.lock:
            for q in list(self.lines):
                if q.qsize() > MOST_WAITING:
                    q.put(None)
                    self.lines.remove(q)
                else:
                    q.put(data)

    def report(self) -> str:
        """피드백 상황표용 한마디"""
        if not self.pages:
            return "off"
        what, at = self.seen
        return what if what and self.now() - at < 90 else "page open"


class _Handler(BaseHTTPRequestHandler):
    web: Web
    server_version, sys_version = "vertical-page", ""
    timeout = 30
    disable_nagle_algorithm = True

    def log_message(self, *a) -> None:
        pass

    def _send(self, body: bytes, kind: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _ours(self, path: str) -> bool:
        """주소로 연 것이거나 우리 페이지가 부른 요청인지"""
        hosts = (f"127.0.0.1:{self.web.port}", f"localhost:{self.web.port}")
        origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site", "none")
        if self.headers.get("Host", "") not in hosts or origin not in (None, *[f"http://{h}" for h in hosts]):
            return False
        linked = path == "/" and self.headers.get("Sec-Fetch-Dest") == "document"       # 채팅이나 문서에 적힌 주소를 눌러서 연 것
        return linked or site in ("none", "same-origin")

    def do_GET(self) -> None:
        try:
            path, _, query = self.path.partition("?")
            if not self._ours(path):
                self._send(b"", "text/plain", 403)
            elif path == "/":
                self._send(self.web.html, "text/html; charset=utf-8")
            elif path == "/sw.js":
                self._send(WORKER.encode(), "text/javascript; charset=utf-8")
            elif path == "/beat":
                self._beat(query)
            elif path == "/stream":
                self._stream()
            else:
                self._send(b"", "text/plain", 404)
        except OSError:
            pass                              # 페이지가 먼저 닫힘

    def _beat(self, query: str) -> None:
        q = urllib.parse.parse_qs(query)
        try:
            w, h, fps = (max(0, min(9999, int(q[k][0]))) for k in ("w", "h", "fps"))
            self.web.seen = (f"{w}x{h} {fps} fps", self.web.now())
        except (KeyError, ValueError):
            pass
        self._send(b"", "text/plain", 204)

    def _stream(self) -> None:
        q = self.web.join()
        if q is None:
            return self._send(b"", "text/plain", 503)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while True:
                try:
                    data = q.get(timeout=5)
                except queue.Empty:
                    data = pack([["PING"]])   # 닫힌 페이지를 알아채려고 (방송 중 신호로는 치지 않는다)
                if data is None:
                    return
                self.wfile.write(data)
        finally:
            self.web.leave(q)


class PageCanvas(Canvas):
    """에뮬레이터 창 대신 세로 페이지로 보내는 그림판 (명령 이름과 뜻은 screen.h 와 같다)"""

    def __init__(self, web: Web):
        super().__init__()
        self.web, self.blobs = web, []

    def emit(self, op: str, *args, picture: Image.Image | None = None) -> None:
        self.queue.append([op, *args])
        if picture is not None:
            self.blobs.append(picture.tobytes())

    def begin(self, w: int, h: int) -> None:
        self.blobs = []
        super().begin(w, h)

    def flush(self, link=None) -> None:
        commands, blobs, self.queue, self.blobs = self.queue, self.blobs, [], []
        self.web.push(commands, b"".join(blobs))
