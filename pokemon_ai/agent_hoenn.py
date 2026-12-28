"""에메랄드에서 정해진 순서로만 넘어가는 장면 (새 게임 시작, 트럭, 방 시계, 스타팅 고르기). 모델에게 맡기면 막히는 곳이라 코드가 누른다.

화면을 그림으로 보지 않고 이야기 변수와 화면 함수(gMain.callback2, gTasks)로 어디까지 왔는지 읽는다.
순서의 출처: pret/pokeemerald data/maps/{InsideOfTruck,LittlerootTown*,Route101}/scripts.inc, data/scripts/players_house.inc,
src/{wallclock,starter_choose,main_menu,naming_screen}.c
"""

from __future__ import annotations

from types import SimpleNamespace

from .agent_common import *  # noqa: F401,F403
from .rom import R

CB2_STARTER, TASK_STARTER = R.CB2_STARTER, R.TASK_STARTER
BALLS = ("TREECKO", "TORCHIC", "MUDKIP")
BAG_SPOTS = (((8, 14), "LEFT"), ((7, 15), "UP"))      # 가방 (7,14) 옆. 위 (7,13) 를 밟으면 밀려난다 (PreventExitNorth)
TRUCK = "InsideOfTruck"


class HoennMixin:
    def _story_var(self, name: str) -> int:
        from .story_emerald import VARS
        return self.mem.var(self.mem.u32(R.SAVE_BLOCK1_PTR), VARS[name])

    def _press_while_not(self, done, keys: tuple, limit: int, wait: int = 30) -> bool:
        for i in range(limit):
            if done():
                return True
            self.bridge.press(keys[i % len(keys)], hold=6, wait=wait)
        return done()

    def _held(self) -> bool:
        """대사나 연출이 붙잡고 있는지. 문을 지나는 짧은 잠김은 아니다 (0.7초 사이를 두고 세 번 본다)"""
        for k in range(3):
            if not self.mem.u8(R.FIELD_LOCKED):
                return False
            if k < 2:
                self.bridge.wait(20)
        return True

    def _here(self) -> str:
        return map_name(*self._position()[:2])

    def _new_hoenn_game(self) -> bool:
        """타이틀에서 새 게임을 시작해 트럭까지. 이름 칸에서는 START 가 OK 로 간다: 비워 두면 게임이 고른 이름이 된다"""
        def done() -> bool:
            sb1 = self.mem.u32(R.SAVE_BLOCK1_PTR)
            return 0x02000000 <= sb1 < 0x02040000 and (self._here() == TRUCK or not self.mem.state().in_intro)
        return self._press_while_not(done, ("A", "START", "START"), 1200, 24)

    def _hoenn_scene(self, st) -> str:
        """지금 장면이 정해진 순서로만 넘어가는 곳이면 끝까지 넘긴다. 한 일 (없으면 '')"""
        if R.name != "emerald" or st.in_intro:
            return ""
        gym = st.story.get("petalburg_gym")
        # 민진의 포획 장면 (체육관 -> 102번도로 배틀 -> 체육관): 배틀도 정해진 대로만 흘러가니 A 만 누른다. 1 = 하는 중, 2 = 끝
        if gym == 1 or (gym == 0 and st.map_name == "PetalburgCity_Gym" and self._held()):
            ok = self._press_while_not(lambda: self._story_var("petalburg_gym") >= 2 and not self.mem.u8(R.FIELD_LOCKED), ("A",), 500)
            return "met Dad and helped Wally catch a Ralts" if ok else ""
        if st.in_battle:
            return ""
        if st.map_name == "LittlerootTown_ProfessorBirchsLab" and st.story.get("lab") != 2 and self._held():
            # 피드백(game1/4): 도감과 몬스터볼을 받는 긴 대사를 한 번에 A 하나씩 (한 번 생각에 14초) 넘겼다
            ok = self._press_while_not(lambda: not self.mem.u8(R.FIELD_LOCKED), ("A",), 120)
            return "listened to everyone in the lab" if ok else ""
        if st.story.get("pokedex"):
            return self._petalburg_door(st) or self._ride(st)
        here, s = st.map_name, st.story
        intro = s.get("intro", 0)
        if here == TRUCK:
            ok = self._press_while_not(lambda: self._here() != TRUCK, ("RIGHT",), 60)
            return "got off the moving truck" if ok else ""
        if intro in (1, 2, 3):
            ok = self._press_while_not(lambda: self._story_var("intro") >= 4, ("A",), 150)
            return "listened to Mom" if ok else ""
        if intro in (4, 5) and here.endswith("House_2F"):
            return self._set_clock(here)
        if intro == 6 and here.endswith("House_1F"):
            ok = self._press_while_not(lambda: self._story_var("intro") >= 7, ("A",), 150)
            return "watched the TV report with Mom" if ok else ""
        if here == "Route101" and s.get("route101") == 2 and not st.party:
            return self._take_starter()
        if here == "LittlerootTown_ProfessorBirchsLab" and s.get("lab") == 2:
            # 별명은 B (NO). 이어지는 '라이벌을 만나러 가겠니?' 는 NO 면 다시 묻기만 하니, 충분히 B 로 넘긴 뒤 A (YES)
            for _ in range(16):
                if self._story_var("lab") != 2:
                    break
                self.bridge.press("B", hold=6, wait=40)
            ok = self._press_while_not(lambda: self._story_var("lab") != 2, ("A",), 60)
            return "received the first Pokemon from Professor Birch" if ok else ""
        return ""

    def _ride(self, st) -> str:
        """안내가 배(브리니)나 케이블카를 타라고 할 때 탄다. pret multichoicedefault: 행선지 메뉴는 커서가 '그만둔다' 에서 시작해
        A 만 누르면 거절한다 (위로 갈 곳을 고른다. 항목이 3개 이하라 끝에서 돌지 않는다). 예/아니오는 예에서 시작해 UP 이 무해하다"""
        from . import guide, world
        rides = [e for e in world.world().get(st.map_name, ([], {}))[0] if e.how.startswith("ride: talk")]
        if not rides or self.__dict__.setdefault("_ride_fails", 0) >= 3:
            return ""
        _i, stage = guide.current(st)
        line = guide.now_line(stage.key, st) if stage else ""
        to = next((e for e in rides if line.startswith(world.line(e))), None)       # 회복, 쇼핑, 훈련이 먼저면 타지 않는다
        if to is None:
            return ""
        # 무로마을 메뉴는 등화 / 잿빛 / 그만 이고 커서는 그만: 잿빛은 꼭 한 칸 위. 편지를 전하기 전에는 '등화로 돌아갈래?' (예) 만 묻는다
        keys = ("UP", "UP", "UP", "A") if to.to.endswith("BrineysHouse") and st.story.get("letter") else ("UP", "A")
        for _ in range(3):
            if "pressed A" not in self.do_go_to(f"person at x={to.x}, y={to.y}"):
                break
            # 거절되면 잠금이 풀린 채 제자리: 순서를 한 칸 밀어 (메뉴가 뜨자마자 A 가 걸린 것) 다시 말 건다. 타면 지나는 길마다 맵이 바뀌고 내려서야 풀린다
            self._press_while_not(lambda: self._here() in (st.map_name, to.to) and not self.mem.u8(R.FIELD_LOCKED), keys, 400)
            keys = keys[1:] + keys[:1]
            if self._here() == to.to:
                self._ride_fails = 0
                return f"rode to {to.to}"
        self._ride_fails += 1
        return ""

    def _petalburg_door(self, st) -> str:
        """등화도시 체육관: 이긴 방의 다음 문을 연다 (문 앞에서 A, '들어가겠습니까?' 에 YES). 다쳤으면 먼저 나가서 회복한다"""
        from . import guide, puzzles_emerald
        if st.map_name != "PetalburgCity_Gym" or st.story.get("petalburg_gym") != 6 or guide._hurt(st):
            return ""
        door = puzzles_emerald.petalburg_door(st)
        if not door or not self._walk_reach((door[0], door[1] + 1)):
            return ""
        self.bridge.press("UP", hold=6, wait=20)
        room = puzzles_emerald.room(st)
        moved = lambda: puzzles_emerald.room(SimpleNamespace(y=self._position()[3])) != room
        return "went through the next door of the gym" if self._press_while_not(moved, ("A",), 14, 50) else ""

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

    def _set_clock(self, here: str) -> str:
        """벽시계. '이 시간이 맞나요?' 의 커서가 NO 에서 시작해 (wallclock.c CreateYesNoMenu(.., 1)) A 만 누르면 끝없이 되돌아간다"""
        if not self._walk_reach((3 if "Mays" in here else 5, 2)):
            return ""
        self.bridge.press("UP", hold=6, wait=20)
        done = lambda: self._story_var("intro") >= 6
        if not self._press_while_not(done, ("A", "UP"), 120):
            return ""
        self._press_while_not(lambda: not self.mem.u8(R.FIELD_LOCKED), ("A",), 30)      # 엄마가 올라와서 하는 말
        return "set the clock on the wall"

    def _starter_cursor(self) -> int | None:
        """스타팅 고르는 화면의 커서 (0 왼쪽, 1 가운데, 2 오른쪽). 고르는 중이 아니면 None"""
        raw = self.mem.r.read(R.TASKS, 0x28 * 16)
        for k in range(0, len(raw), 0x28):
            if raw[k + 4] and int.from_bytes(raw[k:k + 4], "little") & ~1 == TASK_STARTER:
                return int.from_bytes(raw[k + 8:k + 10], "little")
        return None

    def _take_starter(self) -> str:
        from . import guide
        self._begin_plan(self.mem.state())
        want = guide.STARTER if guide.STARTER in BALLS else "MUDKIP"
        opened = lambda: self._cb2() == CB2_STARTER
        if not opened() and not self.mem.u8(R.FIELD_LOCKED):      # 피드백(game1): go_to 가 이미 가방에 A 를 눌러 화면이 열리는 중이었다
            face = next((f for spot, f in BAG_SPOTS if self._walk_reach(spot)), "")
            if not face:
                return ""
            self.bridge.press(face, hold=6, wait=20)
            self.bridge.press("A", hold=6, wait=60)
        for _ in range(20):
            if opened():
                break
            self.bridge.wait(30)
        else:
            return ""
        goal, picked = BALLS.index(want), False
        for _ in range(80):
            if not opened():
                break
            if (at := self._starter_cursor()) is None:            # 열리는 중이거나 '이걸로 할래?' (YES). 우리가 고른 게 아니면 NO
                self.bridge.press("A" if picked else "B", hold=6, wait=40)
                continue
            picked = at == goal
            self.bridge.press("A" if picked else "RIGHT" if at < goal else "LEFT", hold=6, wait=40)
        else:
            return ""
        self.bridge.wait(120)
        return f"chose {want}"
