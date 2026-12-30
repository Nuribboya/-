"""에메랄드 장면들이 같이 쓰는 손: 글 넘기기, 칸까지 걷기, 옆 칸에서 말 걸기, 몇 번 해 봤는지 세기"""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403
from .rom import R


class HoennHands:
    def _locked(self) -> bool:
        """대사나 연출이 조작을 막고 있는지"""
        return bool(self.mem.u8(R.FIELD_LOCKED))

    def _read_on(self, pages: int) -> bool:
        """다시 걸을 수 있을 때까지 A 로 글을 넘긴다"""
        return self._press_while_not(lambda: not self._locked(), ("A",), pages)

    def _spent(self, what: str, limit: int) -> bool:
        """이 일을 이미 limit 번 실패했는지: 그 뒤로는 모델에게 맡긴다"""
        return self.__dict__.setdefault("_step_tries", {}).get(what, 0) >= limit

    def _count(self, what: str, n: int = 1) -> None:
        tries = self.__dict__.setdefault("_step_tries", {})
        tries[what] = tries.get(what, 0) + n

    @staticmethod
    def _exits_by(st, *how: str) -> list:
        """이 맵에서 걸어서 나가지 않는 길 (배, 다이빙, 금 간 바닥)"""
        from . import world
        return [e for e in world.world().get(st.map_name, ([], {}))[0] if e.how.startswith(how)]

    @staticmethod
    def _told(st, exits: list):
        """그중 지금 안내가 가리키는 길 (없으면 None)"""
        from . import guide, world
        stage = guide.current(st)[1]
        line = guide.now_line(stage.key, st) if stage else ""
        return next((e for e in exits if world.line(e) in line), None)

    def _press_while_not(self, done, keys: tuple, limit: int, wait: int = 30) -> bool:
        for i in range(limit):
            if done():
                return True
            self.bridge.press(keys[i % len(keys)], hold=6, wait=wait)
        return done()

    def _held(self) -> bool:
        """대사나 연출이 붙잡고 있는지. 문을 지나는 짧은 잠김은 아니다 (0.7초 사이를 두고 세 번 본다)"""
        for k in range(3):
            if not self._locked():
                return False
            if k < 2:
                self.bridge.wait(20)
        return True

    def _here(self) -> str:
        return map_name(*self._position()[:2])

    def _choice_key(self, want: int) -> str:
        """고르는 메뉴가 떠 있으면 want 번째로 가는 키 (거기 있으면 A), 아니면 대사를 넘기는 A"""
        tasks = self.mem.r.read(R.TASKS, 0x28 * 16)
        if any(tasks[k + 4] and int.from_bytes(tasks[k:k + 4], "little") & ~1 == R.TASK_MULTICHOICE for k in range(0, len(tasks), 0x28)):
            at = self.mem.u8(R.MENU + 2)
            return "A" if at == want else "DOWN" if at < want else "UP"
        return "A"

    def _walk_reach(self, spot: tuple) -> bool:
        """이 칸까지 걷는다 (mem.state 가 계산해 둔 길)"""
        for _ in range(3):
            if tuple(self._position()[2:]) == spot:
                return True
            self.mem.state()
            path = (getattr(self.mem, "reach", None) or {}).get(spot)
            if path is None:
                return False
            self._walk_path(path)
        return tuple(self._position()[2:]) == spot

    def _talk_through(self, spot: tuple) -> bool:
        """이 자리의 사람에게 말을 걸고 대사가 끝날 때까지 넘긴다"""
        locked = self._locked
        self.do_go_to(f"person at x={spot[0]}, y={spot[1]}")
        self.bridge.wait(20)
        if not locked():
            self.bridge.press("A", hold=6, wait=30)
        return self._read_on(60)

    def _beside(self, spot: tuple) -> list[tuple]:
        """spot 의 옆 칸 중 걸어갈 수 있는 곳 [(걸음, 칸, 바라볼 쪽, spot)]"""
        reach = getattr(self.mem, "reach", None) or {}
        return [(len(reach[near]), near, face, spot) for face, (dx, dy) in STEP.items()
                if reach.get(near := (spot[0] - dx, spot[1] - dy)) is not None]

    def _touch(self, spot: tuple, pages: int = 30) -> bool:
        """가까운 옆 칸에 서서 spot 을 보고 A, 나오는 글을 끝까지 넘긴다. 옆 칸에 서지 못했으면 False"""
        ways = self._beside(spot)
        if not ways or not self._walk_reach((way := min(ways))[1]):
            return False
        for _ in range(3):
            if self._facing() == way[2]:
                break
            self.bridge.press(way[2], hold=4, wait=12)         # 짧게: 빈 칸 쪽이라 길게 누르면 걸어가 버린다
        self.bridge.press("A", hold=6, wait=40)
        self._read_on(pages)
        return True
