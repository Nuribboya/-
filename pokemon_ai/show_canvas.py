"""가로 화면(에뮬레이터 창, show.py)과 세로 화면(웹 페이지, show_tall.py)이 같이 쓰는 것: 그림판과 알림 차례."""

from __future__ import annotations

from . import show_art as art, show_panels as panels
from .show_story import Event

BANNER_SECONDS = {"boss": 5.5, "badge": 9, "champion": 14, "loss": 7.5, "shiny": 9, "catch": 5, "evolution": 6, "tip": 9,
                  "request": 6}
BANNER_WAIT = {"badge": 60, "champion": 120, "tip": 120, "request": 40}    # 초: 차례가 이보다 늦어진 알림은 버린다


class Canvas:
    """화면 하나에 이미 보낸 것을 기억해서, 바뀐 것만 보낸다. 보내는 모양은 emit() 이 정한다 (여기서는 에뮬레이터의 한 줄 명령)"""

    def __init__(self, screen: int = 0):
        self.s, self.queue = screen, []
        self.have: dict = {}
        self.spot: dict = {}

    def emit(self, op: str, *args, picture=None) -> None:
        blob = b"" if picture is None else picture.tobytes("raw", "BGRA")
        size = [] if picture is None else [len(blob)]
        self.queue.append(" ".join(map(str, (op, self.s, *args, *size))).encode() + b"\n" + blob)

    def begin(self, w: int, h: int) -> None:
        self.have, self.spot, self.queue = {}, {}, []
        self.emit("DROP", "*", 0)
        self.emit("CANVAS", w, h, art.NAVY[1:])

    def image(self, name: str, key, make, x: int, y: int, z: int, ms: int = 0) -> None:
        if self.have.get(name) == key:
            return
        im = make().convert("RGBA")
        self.emit("IMAGE", name, x, y, im.width, im.height, z, ms, picture=im)
        self.have[name], self.spot[name] = key, (x, y, im.width, im.height)

    def move(self, name: str, x: int, y: int, w: int, h: int, ms: int) -> None:
        if name in self.have and self.spot.get(name) != (x, y, w, h):
            self.emit("MOVE", name, x, y, w, h, ms)
            self.spot[name] = (x, y, w, h)

    def view(self, game: int, x: int, y: int, w: int, h: int, z: int, ms: int, lines: int = 160) -> None:
        """lines: 게임 화면 160줄 중 위에서부터 이만큼만 보여 준다"""
        if self.have.get(("view", game)) != (x, y, w, h, z):
            self.emit("VIEW", game, x, y, w, h, z, ms, 0, 0, 240, lines)
            self.have[("view", game)] = (x, y, w, h, z)

    def drop(self, name: str, ms: int = 0) -> None:
        if self.have.pop(name, None) is not None:
            self.emit("DROP", name, ms)

    def flush(self, link) -> None:
        q, self.queue = self.queue, []
        link.orders(q)


class Alerts:
    """띄울 차례를 기다리는 알림. 큰 게임의 일은 게임을 가로지르는 큰 띠로, 작은 게임의 일은 그 게임 위의 작은 띠로"""

    def __init__(self):
        self.waiting: list[tuple[Event, float]] = []         # 알림과 생긴 시각
        self.banner: tuple[Event, float] | None = None       # (사건, 내릴 시각)
        self.flash: dict[int, float] = {}

    @staticmethod
    def _late(e: Event, at: float, t: float) -> bool:
        return t - at > BANNER_WAIT.get(e.kind, 20)

    def add(self, e: Event, t: float) -> None:
        self.waiting = [w for w in self.waiting if not self._late(*w, t)] + [(e, t)]

    def over(self, game: int) -> None:
        """싸움이 끝났다: 아직 못 띄운 '시작' 알림은 버린다"""
        self.waiting = [w for w in self.waiting if w[0].game != game or w[0].kind != "boss"]

    def reset(self) -> None:
        """화면을 처음부터 다시 그릴 때"""
        self.banner, self.flash = None, {}

    def clear_small(self, c: Canvas) -> None:
        for i in self.flash:
            c.drop(f"flash{i}")
        self.flash = {}

    def draw(self, c: Canvas, hero: int, slots: list[int], t: float, picture, big: tuple, small) -> None:
        """picture(사건) -> 그림 또는 None, big = 큰 띠 자리 (x, y, w, h), small(작은 게임의 순서) -> 작은 띠 자리"""
        if self.banner and (t >= self.banner[1] or self.banner[0].game != hero and self.banner[0].kind != "tip"):
            c.drop("banner", 250)
            self.banner = None
        for i, until in list(self.flash.items()):
            if t >= until or i not in slots:
                c.drop(f"flash{i}", 250)
                del self.flash[i]
        keep = []
        for e, at in sorted(self.waiting, key=lambda w: -w[0].rank):
            until = t + BANNER_SECONDS.get(e.kind, 6.5)
            if self._late(e, at, t):
                continue
            if e.game == hero or e.kind == "tip":
                if self.banner is not None:
                    keep.append((e, at))
                    continue
                x, y, w, h = big
                c.image("banner", (e.title, e.sub, t),
                        lambda: panels.banner(e.game, e.title, e.sub, e.face, picture(e), w, h, e.gold), x, y, 9)
                c.move("banner", x, y + h // 2 - 5, w, 10, 0)                # 가운데 선에서 펼쳐진다
                c.move("banner", x, y, w, h, 260)
                self.banner = (e, until)
            elif e.game in slots:
                if e.game in self.flash:
                    keep.append((e, at))
                    continue
                x, y, w, h = small(slots.index(e.game))
                c.image(f"flash{e.game}", (e.title, t), lambda: panels.banner(e.game, e.title, e.sub, e.face, None, w, h, e.gold),
                        x, y, 9, 250)
                self.flash[e.game] = until
        self.waiting = keep[:6]
