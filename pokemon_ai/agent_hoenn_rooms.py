"""에메랄드에서 걷는 것만으로는 못 지나는 방: 체육관의 문, 색 스위치와 얼음, 괴력 바위, 금탄터널, 다이빙, 금 간 바닥"""

from __future__ import annotations

from types import SimpleNamespace

from .agent_common import *  # noqa: F401,F403
from .agent_hoenn_hands import HoennHands
from .firered import G_MAP_HEADER
from .rom import R


class RoomsMixin(HoennHands):
    def _mossdeep_gym(self, st) -> str:
        """해안시티 체육관의 색 스위치 (mossdeep_emerald). 다치거나 배지를 받았으면 나가는 길로"""
        from . import guide
        from . import mossdeep_emerald as M
        from .pathing import MapGrid
        if st.map_name != M.GYM or st.in_battle or self._spent("moss", 6):
            return ""
        leave = bool(guide._hurt(st)) or "Mind" in st.badges
        goals = {*M.DOORS, M.OUT} if leave else set(M.LEADERS)
        if not leave:                                           # 스위치를 밟기 시작하면 go_to 를 거치지 않으니 여기서 앞의 두 마리를 세운다
            # 피드백 14:26 (game1): 체육관 이름만 넘겨 관장전인 줄 몰랐고, 나무킹이 다섯째 칸에서 마지막에야 나왔다
            self._lead_for("Tate and Liza")
            self._second_seat(self.mem.state())
        plan, want, legs, still = None, None, 0, 0
        while legs < 60 and still < 4 and not st.in_battle and st.map_name == M.GYM:
            grid = MapGrid.read(self.mem.r, G_MAP_HEADER, self.mem._grid_cache)
            now = ((st.x, st.y), self.mem.template_spots())
            still = still + 1 if now == want else 0
            if now[0] in goals:
                break
            if not plan or plan[0] != now:                      # 배틀로 끊겼거나 어긋났으면 지금 자리에서 다시 푼다
                spots = M.solve(grid, *now, goals)
                if not spots:
                    break
                plan = (now, spots)
            spot, rest = plan[1][0], plan[1][1:]
            if not (path := M.leg(grid, *now, spot, goals)):
                break
            want = now
            self._walk_path(path)
            self.bridge.wait(40)
            for _ in range(30):                                 # 석상이 움직이는 동안, 발판이 옮겨 주는 동안
                if not self._locked() or self.mem.state().in_battle:
                    break
                self.bridge.wait(20)
            st, legs = self.mem.state(), legs + 1
            after = M.turned(grid, now[1], M.SWITCHES[spot]) if spot in M.SWITCHES else now[1]
            plan = ((M.PADS.get(spot, spot), after), rest) if rest else None
        there = not st.in_battle and (st.x, st.y) in goals
        if there and not leave:
            self.bridge.press("UP", hold=6, wait=20)
            self._press_while_not(lambda: self.mem.state().in_battle, ("A",), 40)
        if not there and not st.in_battle and st.map_name == M.GYM:
            self._count("moss")
        if not legs and not there:
            return ""
        return f"stepped through the colored switches and warp pads of the Gym ({legs} moves)" + (" and reached Tate and Liza" if there and not leave else "")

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

    def _push_boulders(self, st) -> str:
        """괴력 바위가 막은 방: 길이 열릴 때까지 민다. 한 번 밀 때마다 바위 자리를 다시 읽고 다시 푼다"""
        from .story_emerald import boulder_way
        floor = getattr(self.mem, "floor", None)
        here, pushed, stuck = st.map_name, 0, 0
        if not floor or not floor[2] or self._spent("rocks " + here, 5):
            return ""
        while pushed < 60 and stuck < 3 and not st.in_battle and st.map_name == here:
            before = set(self.mem.floor[2])
            if not (plan := boulder_way(st, self.mem.floor, (st.x, st.y))):
                break
            spot, d = plan[0]
            if not self._walk_reach(spot):
                stuck += 1
            else:
                self._push_once(d, bool((st.puzzle or {}).get("strength")) and not stuck)
            st = self.mem.state()
            moved = not st.in_battle and set(self.mem.floor[2]) != before
            pushed, stuck = pushed + moved, 0 if moved else stuck + 1
        if stuck and not st.in_battle:
            self._count("rocks " + here)
        return f"pushed {pushed} boulder(s) with STRENGTH to open the way" if pushed else ""

    def _ice_floor(self, st) -> str:
        """루네시티 체육관: 방마다 얇은 얼음을 한 번씩 모두 밟는다 (puzzles_emerald.ice_way). 한 걸음마다 자리를 보고, 어긋났으면 다시 푼다"""
        from . import guide
        from . import puzzles_emerald as P
        if st.map_name != P.ICE_GYM or st.in_battle or "Rain" in st.badges or self._spent("ice", 8) or guide._hurt(st):
            return ""
        spot, steps, fell, way = lambda: tuple(self._position()[2:]), 0, False, []
        for _ in range(40):
            self.mem.state()                                    # 밟은 칸은 금이 가 있다: 지금 바닥을 다시 읽는다
            grid, blocked = (getattr(self.mem, "floor", None) or (None, None))[:2]
            way = P.ice_way(grid, at := spot(), blocked) if grid else []
            if way is None:                                     # 다 밟을 수 없게 됐으면 금 간 칸을 밟고 떨어져 처음부터 (다시 들어오면 새 얼음)
                way = [d for d, (dx, dy) in STEP.items() if grid.inside(at[0] + dx, at[1] + dy)
                       and grid.behavior(at[0] + dx, at[1] + dy) == P.CRACKED_ICE][:1]
            if not way:
                break
            for d in way:
                at = (at[0] + STEP[d][0], at[1] + STEP[d][1])
                if not self._ice_step(d, at):
                    break
                steps += 1
            for _k in range(12):                                # 마지막 칸을 밟으면 계단이 나타난다. 떨어지면 맵이 바뀐다
                self.bridge.wait(10)
                fell = self._here() != P.ICE_GYM
                if fell or not self._locked() and _k > 4:
                    break
            if fell:
                break
        if fell or way and not steps:                           # 밟을 것이 없을 때는 세지 않는다 (지고 다시 왔을 때도 풀어야 하니)
            self._count("ice")
        if not steps:
            return ""
        return "fell through the ice of the Gym: go back up and try again" if fell else "stepped on every ice tile of the Gym once and opened the stairs to Juan"

    def _ice_step(self, d: str, want: tuple) -> bool:
        """꼭 한 칸만 걷는다: 먼저 그쪽을 보고 (짧게 누르면 돌아보기만 한다), 걷는 동안 손을 뗀다. want 칸에 섰는지"""
        spot = lambda: tuple(self._position()[2:])
        before = spot()
        for _ in range(4):
            if self._facing() != d:
                self.bridge.press(d, hold=2, wait=14)
            self.bridge.press(d, hold=6, wait=18)
            if spot() != before:
                break
            self.bridge.wait(20)
        return spot() == want

    # 금탄터널의 연인 사이의 바위: 설 칸 -> 바위 쪽 (pret RusturfTunnel map.json: 바위 (24,4) 와 (24,5), 남자 (23,5), 여자 (25,4))
    TUNNEL_ROCKS = {(23, 4): "RIGHT", (25, 5): "LEFT"}

    def _open_tunnel(self) -> str:
        """괴력은 사람에게 말을 걸어서가 아니라, 바위를 깨면 시작되는 장면에서 받는다"""
        reach = getattr(self.mem, "reach", None) or {}
        spots = [(len(reach[t]), t) for t in self.TUNNEL_ROCKS if t in reach and not any(d.startswith("CLEAR_") for d in reach[t])]
        if not spots or self._spent("tunnel", 5) or not self._walk_reach(spot := min(spots)[1]):
            return ""
        self._count("tunnel")
        in_battle = lambda: self.mem.state().in_battle
        if not self._clear_tile(self.TUNNEL_ROCKS[spot]) and not in_battle():
            return ""
        if not in_battle():
            self.bridge.wait(60)
            self._press_while_not(lambda: not self._locked() or in_battle(), ("A",), 200)
        return "broke the rock between the two people" + (", and a wild Pokemon was under it" if in_battle() else "")

    def _dive_through(self, st) -> str:
        """안내의 다음 길이 깊은 바다면 그 칸까지 가서 다이빙한다. 바닷속에서는 B 로 올라온다.
        pret field_control_avatar.c: 깊은 물 위에서 A -> EventScript_UseDive, 바닷속에서 B -> EventScript_UseDiveUnderwater (둘 다 예에서 시작)"""
        spots = self._exits_by(st, "dive", "emerge")
        if st.in_battle or not spots or self._spent("dive " + st.map_name, 5) or not any(mv.id == 291 for m in st.party for mv in m.moves):
            return ""
        spot = self._told(st, spots)
        if spot is None:
            return ""
        there = (st.x, st.y) == (spot.x, spot.y) or self._walk_reach((spot.x, spot.y))
        if not there:
            if not self.mem.state().in_battle:              # 야생을 만난 것은 실패로 세지 않는다
                self._count("dive " + st.map_name)
            return ""
        self.bridge.press("A" if spot.how == "dive" else "B", hold=6, wait=60)
        moved = lambda: self._here() != st.map_name
        self._press_while_not(lambda: moved() or not self._locked(), ("A",), 40)
        for _ in range(20):
            if moved():
                self.bridge.wait(60)
                return f"used DIVE to {'go down into the sea' if spot.how == 'dive' else 'come up to the surface'}: {self._here()}"
            self.bridge.wait(20)
        self._count("dive " + st.map_name)
        return ""

    def _drop_through(self, st) -> str:
        """안내의 다음 길이 금 간 바닥이면 그 칸을 밟아 아래층으로 떨어진다 (하늘기둥 4층: 한 번 떨어져야 가운데 계단에 닿는다)"""
        holes = self._exits_by(st, "hole")
        if st.in_battle or not holes or self._spent("hole " + st.map_name, 5):
            return ""
        spot = self._told(st, holes)
        if spot is None:
            return ""
        self._walk_reach((spot.x, spot.y))
        for _ in range(20):
            if self._here() != st.map_name:
                self.bridge.wait(60)
                return f"stepped on the cracked floor and fell to {self._here()}"
            if self.mem.state().in_battle:                  # 가는 길에 야생을 만난 것은 실패로 세지 않는다
                return ""
            self.bridge.wait(20)
        self._count("hole " + st.map_name)
        return ""
