"""에메랄드에서 정해진 순서로만 넘어가는 장면 (새 게임 시작, 트럭, 방 시계, 스타팅 고르기). 모델에게 맡기면 막히는 곳이라 코드가 누른다.

화면을 그림으로 보지 않고 이야기 변수와 화면 함수(gMain.callback2, gTasks)로 어디까지 왔는지 읽는다.
순서의 출처: pret/pokeemerald data/maps/{InsideOfTruck,LittlerootTown*,Route101}/scripts.inc, data/scripts/players_house.inc,
src/{wallclock,starter_choose,main_menu,naming_screen}.c
"""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403
from .agent_hoenn_rooms import RoomsMixin
from .agent_tutor import TutorMixin
from .rom import R

CB2_STARTER, TASK_STARTER = R.CB2_STARTER, R.TASK_STARTER
BALLS = ("TREECKO", "TORCHIC", "MUDKIP")
BAG_SPOTS = (((8, 14), "LEFT"), ((7, 15), "UP"))      # 가방 (7,14) 옆. 위 (7,13) 를 밟으면 밀려난다 (PreventExitNorth)
TRUCK = "InsideOfTruck"


OPTION = 6                       # pret start_menu.c MENU_ACTION_OPTION


class HoennMixin(RoomsMixin, TutorMixin):
    def _story_var(self, name: str) -> int:
        from .story_emerald import VARS
        return self.mem.var(self.mem.u32(R.SAVE_BLOCK1_PTR), VARS[name])

    def _new_hoenn_game(self) -> bool:
        """타이틀에서 새 게임을 시작해 트럭까지. 이름 칸에서는 START 가 OK 로 간다: 비워 두면 게임이 고른 이름이 된다"""
        def done() -> bool:
            sb1 = self.mem.u32(R.SAVE_BLOCK1_PTR)
            return 0x02000000 <= sb1 < 0x02040000 and (self._here() == TRUCK or not self.mem.state().in_intro)
        return self._press_while_not(done, ("A", "START", "START"), 1200, 24)

    # 도감을 받은 뒤의 장면들. 위에서부터 물어보고, 처음으로 무언가 한 것에서 멈춘다: 나는 것과 배는 맨 뒤 (이 맵에서 할 일이 먼저)
    # 다이빙은 나는 것 다음이다. 피드백 16:55 (game2): 루네시티에서 백화점까지 날면 63걸음인데 잠수해서 304걸음 길로 갔다
    SCENES = ("_petalburg_door", "_rest_in_bed", "_rest_at_the_old_lady", "_show_kecleon", "_meet_stern", "_take_share", "_hold_share", "_visit_mom", "_hold_coin", "_plan_challenge", "_mossdeep_gym", "_ice_floor",
              "_steven_scene", "_tell_wallace", "_free_wallace", "_wattson_favor", "_tutor_stop", "_rope_out", "_step_on", "_push_boulders",
              "_fly_ahead", "_dive_through", "_drop_through", "_ride")

    def _hoenn_scene(self, st) -> str:
        """지금 장면이 정해진 순서로만 넘어가는 곳이면 끝까지 넘긴다. 한 일 (없으면 '')"""
        if R.name != "emerald" or st.in_intro:
            return ""
        gym = st.story.get("petalburg_gym")
        # 민진의 포획 장면 (체육관 -> 102번도로 배틀 -> 체육관): 배틀도 정해진 대로만 흘러가니 A 만 누른다. 1 = 하는 중, 2 = 끝
        if gym == 1 or (gym == 0 and st.map_name == "PetalburgCity_Gym" and self._held()):
            ok = self._press_while_not(lambda: self._story_var("petalburg_gym") >= 2 and not self._locked(), ("A",), 500)
            return "met Dad and helped Wally catch a Ralts" if ok else ""
        if st.in_battle:
            return ""
        if fast := self._fast_text(st):
            return fast
        if scene := self._battle_scene(st):
            return scene
        if st.map_name == "LittlerootTown_ProfessorBirchsLab" and st.story.get("lab") != 2 and self._held():
            # 피드백(game1/4): 도감과 몬스터볼을 받는 긴 대사를 한 번에 A 하나씩 (한 번 생각에 14초) 넘겼다
            ok = self._read_on(120)
            return "listened to everyone in the lab" if ok else ""
        if st.map_name == "RustboroCity" and st.story.get("rustboro") == 6:
            return self._pokenav_lesson()
        if st.map_name == "RustboroCity_DevonCorp_3F" and self._held():
            # 피드백(game1/3): 사장에게 데려가는 연출 중에 '길이 막혔다'며 걷기만 되풀이했다
            ok = self._read_on(150)
            return "listened to Mr. Stone" if ok else ""
        if st.story.get("pokedex"):
            return next((done for scene in self.SCENES if (done := getattr(self, scene)(st))), "")
        return self._opening_scene(st)

    def _opening_scene(self, st) -> str:
        """도감을 받기 전: 트럭, 엄마, 방 시계, 스타팅"""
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

    def _text_speed(self) -> int:
        """글자 속도 0 느림, 1 보통, 2 빠름 (pret struct SaveBlock2 +0x14 의 아래 3비트)"""
        return self.mem.u8(self.mem.u32(R.SAVE_BLOCK2_PTR) + 0x14) & 7

    def _scene_off(self) -> bool:
        """배틀 연출이 꺼져 있는지 (optionsBattleSceneOff: 글자 속도 3, 창 무늬 5, 소리 1, 배틀 방식 1 비트 다음)"""
        return bool(self.mem.u8(self.mem.u32(R.SAVE_BLOCK2_PTR) + 0x15) & 4)

    def _option_data(self) -> tuple:
        """설정 화면의 (고른 줄, 글자 속도, 배틀 연출 끔). 화면이 아니면 (). gTasks 의 data[0..2]"""
        raw = self.mem.r.read(R.TASKS, 0x28 * 16)
        return next((tuple(int.from_bytes(raw[k + n:k + n + 2], "little") for n in (8, 10, 12)) for k in range(0, len(raw), 0x28)
                     if raw[k + 4] and int.from_bytes(raw[k:k + 4], "little") & ~1 == R.TASK_OPTIONS), ())

    def _set_option(self, line: int, want: int) -> None:
        """START -> OPTION 에서 line 번째 줄 (0 글자 속도, 1 배틀 연출) 을 want 로 맞추고 나온다"""
        self._tap("START", 40)
        menu = self.mem.r.read(R.START_MENU_LIST, 10)
        row = menu[1:1 + menu[0]].find(OPTION) if menu[0] <= 9 else -1
        for _ in range(12):
            if row < 0 or (at := self.mem.u8(self.START_MENU_CURSOR)) == row:
                break
            self._tap("DOWN" if at < row else "UP", 10)
        if row >= 0:
            self._tap("A", 60)
        for _ in range(12):
            if not (now := self._option_data()):
                self.bridge.wait(20)
            elif now[line + 1] == want:
                break
            else:
                self._tap("RIGHT" if now[0] == line else "DOWN" if now[0] < line else "UP", 12)
        self._press_while_not(lambda: not self._locked() and not self._option_data(), ("B",), 8, 60)      # B = 저장하고 나간다

    def _fast_text(self, st) -> str:
        """새 게임이면 글자 속도를 '빠름' 으로 (START -> OPTION -> TEXT SPEED). 사용자: 2회차"""
        if st.map_name == TRUCK or st.story.get("intro", 0) < 4 or self._locked() or self._text_speed() == 2 or self._spent("text speed", 3):
            return ""
        self._count("text speed")
        self._set_option(0, 2)
        return "set the TEXT SPEED to FAST" if self._text_speed() == 2 else ""

    def _battle_scene(self, st) -> str:
        """사용자 (3회차): 레벨 노가다를 할 때만 배틀 연출을 끈다. 훈련 자리에 서면 끄고, 그 훈련이 끝나면 (보스에게 가기 전에) 다시 켠다.
        사천왕 방처럼 되돌아갈 수 없는 곳에서는 늘 켠다"""
        from . import entry_plan
        from .bossbook import in_league
        try:
            if not entry_plan.small() or self._locked() or self._spent("battle scene", 3):
                return ""
            spot = entry_plan.drill(st, self._stage_key(st))
            off, here = self._scene_off(), bool(spot) and st.map_name == spot[0]
            want = off if spot and not here and not in_league(st.map_name) else here
            if off == want:
                return ""
            self._set_option(1, int(want))
            if self._scene_off() != want:
                self._count("battle scene")
                return ""
            return f"turned the battle animations {'OFF for the training' if want else 'ON again'}"
        except Exception:
            return ""

    def _pokenav_key(self) -> str:
        """포켓내비 수업에서 지금 누를 키. 대사는 A"""
        mem = self.mem
        if self._cb2() == R.CB2_POKENAV:
            nav = mem.u32(R.POKENAV)
            if not 0x02000000 <= nav < 0x02040000:
                return "A"
            called = mem.u16(nav + 8) == 2                 # POKENAV_MODE_FORCE_CALL_EXIT: 전화했으니 B 로 나간다
            if called:
                return "B"
            if mem.u32(nav + 4) in (0, 1, 4):              # 첫 화면. 11 = MATCH CALL 목록 (맨 위 사장 -> CALL: A 두 번)
                menu = mem.u32(nav + 0x14)
                if 0x02000000 <= menu < 0x02040000 and mem.u16(menu + 2) != 2:
                    return "DOWN"
            return "A"
        return self._choice_key(3)

    def _pokenav_lesson(self) -> str:
        """금탄시티 데봉 앞: 연구원이 MATCH CALL 을 넣어 주고 POKeNAV 를 열어 사장에게 전화하라고 한다.
        피드백(game1/4): 메뉴 커서가 POKeDEX 에서 시작해 A 도 B 도 '포켓내비를 골라 줘' 로 끝없이 되돌아갔다 (POKeNAV 는 4번째)"""
        for _ in range(250):
            if self._story_var("rustboro") != 6 and not self._locked():
                return "learned to use Match Call and phoned Mr. Stone"
            self.bridge.press(self._pokenav_key(), hold=6, wait=30)
        return ""

    def _ride(self, st) -> str:
        """안내가 배(브리니)나 케이블카를 타라고 할 때 탄다. pret multichoicedefault: 행선지 메뉴는 커서가 '그만둔다' 에서 시작해
        A 만 누르면 거절한다 -> 커서를 읽어 고른다. 예/아니오는 예에서 시작한다"""
        rides = self._exits_by(st, "ride: talk")
        if not rides:
            return ""
        if self.__dict__.setdefault("_ride_fails", 0) >= 3:            # 세 번 안 되면 몇 번 모델에게 맡겼다가 다시 해 본다
            self._ride_fails = self._ride_fails + 1 if self._ride_fails < 10 else 0
            return ""
        to = self._told(st, rides)       # 회복, 쇼핑, 이 섬의 훈련이 먼저면 줄에 배가 없다
        # 피드백(game4 STUCK, 무로마을): 'train ARON Lv21 before this Gym: go_to person ... MR. BRINEY' 처럼 앞에 이유가 붙으면 배를 못 탔다
        if to is None:
            return ""
        # 무로마을 메뉴는 등화 / 잿빛 / 그만, 다른 곳은 무로 / 그만. 편지를 전하기 전에는 '등화로 돌아갈래?' (예) 만 묻는다.
        # 피드백 14:46 (game3/4): UP 과 A 를 정해진 차례로 눌러, 메뉴가 뜬 때에 따라 등화 대신 잿빛을 골랐다. 내린 뒤에도 A 를 눌러
        # 두 마을 사이를 계속 오갔다 -> 커서를 읽어 고르고, 어디든 내리면 멈춘다
        want = 1 if st.map_name == "DewfordTown" and to.to == "Route109" else 0
        docks = {st.map_name, *(e.to for e in rides)}
        locked = self._locked
        for _ in range(3):
            if not locked():
                self.do_go_to(f"person at x={to.x}, y={to.y}")
            if not locked() and not self._catch_walker():
                continue
            # 거절되면 잠금이 풀린 채 제자리: 다시 말 건다. 타면 지나는 길마다 맵이 바뀌고 내려서야 풀린다
            for _k in range(400):
                if self._here() in docks and not locked():
                    break
                self.bridge.press(self._choice_key(want), hold=6, wait=30)
            if self._here() != st.map_name and self._here() != to.to:
                break                                          # 다른 부두: 다음 차례에 그곳의 안내대로
            if self._here() == to.to:
                self._ride_fails = 0
                return f"rode to {to.to}"
        self._ride_fails += 1
        return ""

    def _catch_walker(self) -> bool:
        """돌아다니는 사람이 옆에 오면 그쪽을 보고 말을 건다. 말이 걸리면 True.
        피드백(game4): 브리니가 집 안을 네모나게 돌아 (pret WALK_SEQUENCE) 도착해서 누른 A 가 허공에 눌렸다. 우리가 길에 서 있으면 앞에서 멈춘다"""
        from .firered import G_OBJECT_EVENTS, MAP_OFFSET, OBJECT_EVENT_COUNT, OBJECT_EVENT_SIZE as SIZE, gfx_name
        for _ in range(45):
            if self._locked():
                return True
            x, y = self._position()[2:]
            raw, face = self.mem.r.read(G_OBJECT_EVENTS, SIZE * OBJECT_EVENT_COUNT), ""
            for o in (raw[k:k + SIZE] for k in range(0, len(raw), SIZE)):
                if o[0] & 1 and not o[2] & 1 and not o[1] >> 5 & 1 and gfx_name(o[5]) == "person":
                    ox, oy = (v - MAP_OFFSET for v in struct.unpack_from("<hh", o, 0x10))
                    face = next((d for d, (dx, dy) in STEP.items() if (x + dx, y + dy) == (ox, oy)), "") or face
            if not face:
                self.bridge.wait(8)
                continue
            if self._facing() != face:
                self.bridge.press(face, hold=4, wait=4)
            self.bridge.press("A", hold=4, wait=16)
        return self._locked()

    def _set_clock(self, here: str) -> str:
        """벽시계. '이 시간이 맞나요?' 의 커서가 NO 에서 시작해 (wallclock.c CreateYesNoMenu(.., 1)) A 만 누르면 끝없이 되돌아간다"""
        if not self._walk_reach((3 if "Mays" in here else 5, 2)):
            return ""
        self.bridge.press("UP", hold=6, wait=20)
        done = lambda: self._story_var("intro") >= 6
        if not self._press_while_not(done, ("A", "UP"), 120):
            return ""
        self._read_on(30)      # 엄마가 올라와서 하는 말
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
        if not opened() and not self._locked():      # 피드백(game1): go_to 가 이미 가방에 A 를 눌러 화면이 열리는 중이었다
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
