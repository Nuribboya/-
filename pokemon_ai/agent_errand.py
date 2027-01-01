"""암페어의 부탁을 실제로 한다 (에메랄드): 말 걸기, 잠긴 문, 색 단추, 동굴탈출로프. 어디로 언제 갈지는 errand_emerald"""

from __future__ import annotations

from . import errand_emerald as E
from . import lessons_emerald as L
from .rom import R


class ErrandMixin:
    def _wattson_favor(self, st) -> str:
        if not st.map_name.startswith(E.NEAR) or not E.due(st):
            return ""
        here, state, keep_on = st.map_name, st.story.get("new_mauville") or 0, lambda: self.mem.state().story
        said, met = "", lambda: self.mem.state().in_battle
        if here == E.CITY:
            want = "tm_bolt" if state >= 2 else "plant_key"
            if st.story.get(want):
                return ""
            if self._touch(E.WATTSON, 90) and keep_on().get(want):
                said = "Wattson gave TM24 THUNDERBOLT for turning off the generator" if state >= 2 \
                    else "Wattson gave the BASEMENT KEY: the generator of New Mauville has to be turned off"
        elif here == E.DOOR and not state and st.story.get("plant_key"):
            if tuple(self._position()[2:]) == E.LOCK:          # 발을 들일 때만 묻는다: 한 칸 물러났다가 다시
                self._walk_path(["DOWN"])
                self.mem.state()
            if self._walk_reach(E.LOCK):
                self.bridge.wait(30)
                self._read_on(60)
            if keep_on().get("new_mauville"):
                said = "opened the locked door of New Mauville with the BASEMENT KEY"
        elif here == E.PLANT and state < 2:
            self._plant_walk(E.SWITCH, E.GRAB)
            if (keep_on().get("new_mauville") or 0) >= 2:
                said = "stepped on the buttons of New Mauville and turned off the generator"
        elif here == E.PLANT:
            if self._use_rope(st):
                return "used the ESCAPE ROPE and left New Mauville"
            foot = lambda: tuple(self._position()[2:]) == E.FOOT
            if foot():
                return ""                                      # 이제 go_to 로 나간다
            self._plant_walk(E.FOOT, E.GRAB | E.VOLTORB)       # 로프가 없으면 찌리리공을 치우고 걸어서
            if foot():
                return "walked back to the stairs of New Mauville"
        else:
            return ""
        if not said and not met():                             # 야생을 만난 것은 실패로 세지 않는다
            fails = self.__dict__.setdefault("_tutor_fails", {})
            fails[E.NAME] = fails.get(E.NAME, 0) + 1
            if fails[E.NAME] >= 5 and here != E.PLANT:         # 안에서는 그만둘 수 없다: 칸막이가 닫혀 있다
                L.GAVE_UP.add(E.NAME)
        return said

    def _plant_walk(self, goal: tuple, grab) -> None:
        """단추 하나를 밟을 때마다 칸막이가 바뀐다: 그 단추까지만 걷고, 지금 바닥을 다시 읽어 다시 푼다"""
        locked, last, still = lambda: bool(self.mem.u8(R.FIELD_LOCKED)), None, 0
        for _ in range(80):
            st, at = self.mem.state(), tuple(self._position()[2:])
            still = still + 1 if at == last else 0
            if st.in_battle or st.map_name != E.PLANT or at == goal or still >= 4:
                return
            last, (grid, blocked, _rocks, z) = at, self.mem.floor
            way = E.plant_way(grid, at, z, blocked, goal, grab)
            if not way:
                return
            leg = []
            for d, tile in way:
                if tile in blocked:                            # 단추 위에 놓인 물건: 옆에서 보고 A
                    break
                leg.append(d)
                if tile in E.BUTTONS:
                    break
            if leg:
                self._walk_path(leg)
            else:
                self.bridge.press(way[0][0], hold=4, wait=12)
                self.bridge.press("A", hold=6, wait=40)
            self.bridge.wait(12)
            self._press_while_not(lambda: not locked() or self._in_battle(), ("A",), 60)

    def _rope_out(self, st) -> str:
        """마적을 이긴 뒤에는 동굴탈출로프로 아지트 입구 앞까지 바로 나간다 (pret map.json: 이 아지트는 allow_escaping).
        피드백 01:40 (game2): 로프가 두 개 있는데 네 층을 걸어 내려오며 야생에게서 달아나고 있었다"""
        if not st.map_name.startswith("MagmaHideout") or not st.story.get("groudon") or self._spent("rope out", 2):
            return ""
        if self._use_rope(st):
            return "used the ESCAPE ROPE and left the Magma Hideout"
        self._count("rope out")
        return ""

    def _use_rope(self, st) -> bool:
        """가방의 동굴탈출로프를 쓴다 (pret item_use.c: 고르면 바로 글이 나오고 들어온 문 앞으로 나간다)"""
        row = next((i for i, (n, q) in enumerate(st.bag.get("Items", [])) if n == "ESCAPE ROPE" and q > 0), None)
        if row is None:
            return False
        out = lambda: self._here() != st.map_name
        self._open_start_menu(st, 2)                           # 가방
        if self._aim_bag(self.BAG_POCKET_INDEX["Items"], row):
            self._tap("A", 30)                                 # USE / GIVE / TOSS / CANCEL
            self._tap("A", 60)
            for _ in range(24):
                if out():
                    self.bridge.wait(90)                       # 내려서는 연출
                    return True
                self.bridge.wait(30)
        self._close_field_menus()
        return False
