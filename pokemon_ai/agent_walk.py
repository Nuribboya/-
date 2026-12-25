"""Agent 의 걷기/길찾기/go_to/챔피언로드/공략 길 안내 (agent.py 에서 나눔)."""

from __future__ import annotations

from dataclasses import dataclass, field

from .agent_common import *  # noqa: F401,F403
from .agent_common import _where, _version  # noqa: F401


@dataclass
class Trip:
    """go_to 한 번: 어디로, 남은 길, 지금까지 한 일"""
    key: str                     # 경로 이름 (길을 다시 구할 때 쓴다)
    kind: str                    # exit = 그 칸으로 들어가기, talk = 옆에 서서 바라보고 A
    path: list
    walked: int = 0
    replans: int = 0
    log: list = field(default_factory=list)
    refusal: str = ""            # 못 가는 칸이라 그만둘 때의 답


class WalkMixin:

    # ---- 행동 -------------------------------------------------------------
    def _press_idle_redirect(self, buttons: list) -> str:
        """피드백(game2 STUCK, 챔피언로드 2F (20,20)): 배틀이 끝난 뒤 배틀 밖에서 'press A' 만 6번+ ->
        위치/맵/HP 가 그대로인 채 A/B 만 5번 연속이면 대사가 없는 것이므로 공략대로 go_to 한다"""
        try:
            st = self.mem.state()
        except Exception:
            return ""
        if st.in_battle or not buttons or any(b not in ("A", "B") for b in buttons):
            self._press_idle = (None, 0)
            return ""
        sig = (st.map_name, st.x, st.y, tuple(getattr(m, "hp", 0) for m in st.party))
        last, n = self.__dict__.get("_press_idle", (None, 0))
        n = n + 1 if last == sig else 1
        self._press_idle = (sig, n)
        if n < 5:
            return ""
        self._press_idle = (None, 0)
        why = f"pressing {' '.join(buttons)} {n} times outside battle changed nothing"
        try:
            road = self._victory_road_hook() if str(st.map_name).startswith("VictoryRoad_") else ""
        except Exception:
            road = ""
        if road:
            return f"({why}) " + road
        guided = self._guided_now()
        if guided:
            return f"({why}, so went to {guided} as the plan says) " + self.go_and_act(guided)
        return ""

    def do_press(self, buttons: list[str]) -> str:
        buttons = buttons[:20]
        for b in buttons:
            if b == "WAIT":
                self.bridge.wait(30)
            else:
                self.bridge.press(b, hold=6, wait=24)
        return f"Pressed {len(buttons)} button(s): {' '.join(buttons)}"

    # 화살표 바닥(MB_SPIN_*)이 있는 맵 (pret: RocketHideout_B2F/B3F, ViridianCity_Gym). 밟으면 여러 칸 미끄러진다
    SPIN_MAPS = frozenset({"RocketHideout_B2F", "RocketHideout_B3F", "ViridianCity_Gym"})

    def _spin_map(self) -> bool:
        try:
            return self._named(self._position())[0] in self.SPIN_MAPS
        except Exception:
            return False

    def _settle(self, pos):
        """미끄러지는 중이면 멈출 때까지 기다린 뒤의 위치"""
        for _ in range(40):
            self.bridge.wait(12)
            now = self._position()
            if now == pos:
                return now
            pos = now
        return pos

    # pret RocketHideout_Elevator/scripts.inc: 메뉴 B1F, B2F, B4F, EXIT (4개라 커서가 돈다, script_menu.c count>3),
    # 커서는 지금 층에서 시작 (multichoicedefault 0/1/2). 문은 (1,5)/(2,5) 의 MAP_DYNAMIC, (2,5) 가 화살표 출구
    ELEVATOR_FLOORS = ["RocketHideout_B1F", "RocketHideout_B2F", "RocketHideout_B4F", "EXIT"]

    def _ride_hideout_elevator(self) -> str:
        self._riding = True
        try:
            from .guide import _badly_hurt, current
            done = []
            st = self.mem.state()
            try:
                after_giovanni = current(st)[1].key == "tower"
            except Exception:
                after_giovanni = False
            # 많이 다쳤거나 비주기를 이겼으면 B1F 로 (아니면 B4F 에서 '치료하러 가라' -> 엘리베이터 -> 다시 B4F 반복)
            from .guide import _scope
            if after_giovanni and not _scope(st):
                after_giovanni = False   # 스코프를 안 주웠으면 B4F 로 (지오반니 자리 (20,5))
            want = "RocketHideout_B1F" if after_giovanni or _badly_hurt(st) else "RocketHideout_B4F"
            to = (getattr(st, "puzzle", {}) or {}).get("elevator_to", "")
            if to != want:
                cur = self.ELEVATOR_FLOORS.index(to) if to in self.ELEVATOR_FLOORS else 1
                downs = (self.ELEVATOR_FLOORS.index(want) - cur) % 4
                for attempt in range(2):
                    out = self.do_go_to("sign or machine at x=0, y=2")  # 도착하면 위를 보고 A -> "Which floor?"
                    if "arrived" not in out:
                        return "elevator: could not reach the floor panel: " + out
                    # 피드백(game1, B1F 에서 탐): 메뉴가 뜨기 전에 DOWN 이 눌려 몸이 (0,5) 로 내려감 -> 넉넉히 기다리고,
                    # DOWN 에 몸이 움직이면 메뉴가 안 열린 것 -> 다시 패널로
                    self.bridge.wait(180 + 180 * attempt)
                    p0 = self._position()
                    opened = True
                    for _ in range(downs):
                        self.bridge.press("DOWN", hold=6, wait=20)
                        if self._position() != p0:
                            opened = False
                            break
                    if not opened:
                        done.append("the floor menu was not open yet (moved instead)")
                        continue
                    self.bridge.press("A", hold=6, wait=30)
                    self.bridge.wait(240)  # 엘리베이터 흔들림
                    to = (getattr(self.mem.state(), "puzzle", {}) or {}).get("elevator_to", "")
                    done.append(f"rode the elevator (DOWN x{downs}, A) -> door now leads to {to or '?'}")
                    if to == want:
                        break
                if to != want:
                    return "elevator: " + "; ".join(done) + f". The floor did not change to {want[-3:]}: try again."
            x, y = self._position()[2:4]
            if x != 2:
                self.do_walk("RIGHT" if x < 2 else "LEFT", abs(2 - x))
            x, y = self._position()[2:4]
            self.do_walk("DOWN", max(1, 5 - y) + 1)  # (2,5) 에서 한 번 더 DOWN 이면 문으로 나간다
            here = self.mem.state().map_name
            done.append(f"walked out of the door -> now in {here}")
            return "elevator: " + "; ".join(done) + "."
        finally:
            self._riding = False

    def do_walk(self, direction: str, steps: int) -> str:
        steps = max(1, min(int(steps), 15))
        moved = 0
        start = self._position()
        reason = "done"
        dialog_closed = False
        spin = self._spin_map()
        # 피드백(game2): 홍련섬 센터로 'DOWN 6, RIGHT 10, UP 1' 인데 실제로는 (8,5) -> (23,15) 바다. 물 위에서는 한 칸이 8 프레임
        # (pret field_player_avatar.c: SURFING 이면 PlayerWalkFast) 이라 16 프레임 누르면 두 칸을 간다 -> 짧게 누르고 실제 칸을 센다
        surf = bool(getattr(self.mem, "surfing", False)) and not spin
        # 턱을 뛰어넘으면 두 칸째 자리는 열일곱 프레임쯤에 바뀐다 (pret field_camera.c CameraUpdate) -> 그 뒤에 본다
        hold, rest = (8, 4) if surf else (16, 4)
        while moved < steps:
            before = self._position()
            self.bridge.press(direction, hold=hold, wait=rest)
            after = self._position()
            if spin:
                after = self._settle(after)
            if after == before:  # 방향만 바뀌었을 수 있으니 한 번 더
                if surf:
                    self.bridge.wait(12)                   # 물에서 땅으로 뛰어내리는 동안은 입력이 안 먹는다
                self.bridge.press(direction, hold=hold, wait=rest)
                after = self._position()
            if after == before and self._in_battle():
                # 피드백(game1/3, 실프 라이벌): 라이벌이 말을 걸어 배틀이 시작됐는데 '입력 무시' 로 보고 A 를 계속 누름 ->
                # 첫 번째 기술 (VENUSAUR 는 CUT) 로 3~4턴을 싸워, 재우기도 회복도 없이 HP 136 -> 22 에서 시작했다
                reason = "battle started"
                break
            if after == before and self._blocked_by_text(direction):
                # 대화창/컷신 중이라 방향키가 먹지 않음 (피드백: Pallet Town 북쪽 출구의 표지판 아주머니).
                # 벽으로 기록하면 다른 AI 들까지 "위로 못 감"으로 배운다 -> 기록하지 않고 A 로 닫아 본다
                # B: 글상자를 넘기고, 실수로 연 메뉴(START)도 닫는다. A 는 메뉴 안에서 엉뚱한 걸 고를 수 있음
                for _ in range(3):
                    self.bridge.press("B", hold=6, wait=24)
                    self.bridge.press(direction, hold=16, wait=2)
                    after = self._position()
                    if after != before or self._in_battle() or not self._blocked_by_text(direction):
                        break
                if after == before and self._in_battle():
                    reason = "battle started"
                    break
                known = isinstance(getattr(self.mem, "overworld_cb2", None), int)
                again = getattr(self, "_ignored_at", None) == before
                if after == before and self._blocked_by_text(direction) and (known or again) and self._escape_menus():
                    self.bridge.press(direction, hold=16, wait=2)
                    after = self._position()
                if after == before and self._in_battle():
                    reason = "battle started"
                    break
                if after == before and self._blocked_by_text(direction):
                    self._ignored_at = before                   # 같은 자리에서 또 막히면 메뉴 탈출을 시도
                    reason = ("your input was IGNORED: a text box or cutscene is open (not a wall). "
                              "Press A (or B) until the text is gone, then walk again")
                    break
                dialog_closed = True
            if after == before and self._in_battle():          # 글상자인지 보는 동안 배틀이 시작됐다 (벽이 아니다)
                reason = "battle started"
                break
            self.learn.record_step(direction, self._named(before), self._named(after))
            if after == before:
                reason = "blocked (wall/NPC/ledge, or a dialog is open)"
                break
            far = abs(after[2] - before[2]) + abs(after[3] - before[3])
            moved = min(steps, moved + (far if surf and after[:2] == before[:2] else 1))
            try:
                self.mem.overworld_cb2 = self.mem.u32(G_MAIN_CB2)   # 걸어졌다 = 필드 화면 (_escape_menus 기준)
            except Exception:
                pass
            if after[:2] != before[:2]:
                reason = "map changed"
                break
            if self._in_battle():
                reason = "battle started"
                break
        end = self._position()
        note = " (a text box or menu was open; pressed B to close it)" if dialog_closed else ""
        return (f"walk {direction}: moved {moved}/{steps} tiles, stopped: {reason}{note}. "
                f"Position ({start[2]},{start[3]}) -> ({end[2]},{end[3]})")

    # 피드백: 달맞이산 B2F (31,13) -> (5,10) 사다리는 113걸음. 80 에서 끊기면 다음 턴에 모델이 다른 곳으로 감
    GO_TO_MAX_STEPS = 200
    BAD_TILE_SECONDS = 120
    # (맵, x, y, 방향) -> 대신 갈 목표. 나오자마자 그 방향으로 걸으면 방금 나온 문으로 되돌아가는 자리 (pret 워프 좌표)
    BACK_DOORS = {("CeruleanCity", 31, 8, "DOWN"): "SOUTH"}

    def _walk_into_exit_off_plan(self, st, direction: str, steps: int) -> str:
        """피드백(game2): 무인발전소에 들어오자마자 'walk DOWN 3' 으로 입구 매트를 밟고 다시 10번도로로 나감 ->
        'go_to PowerPlant' -> 또 'walk DOWN 3' 을 몇 시간 반복 (공략은 'go_to Zapdos'). 걷는 길 위에 출구가 있고
        그 출구의 맵이 공략의 RIGHT NOW 에 없으면 공략 목표로 대신 간다"""
        dx, dy = STEP[direction]
        path = {(st.x + dx * i, st.y + dy * i) for i in range(1, max(1, min(int(steps), 15)) + 1)}
        dest = None
        for n in getattr(st, "nearby", []) or []:
            m = re.match(r"EXIT .*?at x=(\d+)(?:\.\.(\d+))?, y=(\d+) -> (\w+)", n)
            if not m:
                continue
            x0, x1, y = int(m.group(1)), int(m.group(2) or m.group(1)), int(m.group(3))
            if any(x0 <= px <= x1 and py == y for px, py in path):
                dest = m.group(4)
                break
        if not dest:
            # 피드백(game1/2): 무인발전소 입구 매트 (5,38) 위에 도착 -> 'walk DOWN 1' 로 다시 10번도로 -> 반복.
            # 걷는 길엔 지금 칸이 없어서 위 검사가 못 잡음: 'standing ON the EXIT to X: walk D' 와 같은 방향이면 나감
            for n in getattr(st, "nearby", []) or []:
                m = re.match(r"You are standing ON the EXIT to (\w+): walk (\w+) 1", n)
                if m and m.group(2) == direction:
                    dest = m.group(1)
                    break
        if not dest:
            # 피드백(game2): 6번도로 맨 아래 (12,39) 에서 'walk DOWN 1' -> 갈색시티 -> 'go_to Route6' -> 반복.
            # 걷는 방향 그대로 몇 칸이면 맵 끝을 넘는 길 (MAP EDGE ...; walk: DOWN 1) 도 출구로 본다
            for n in getattr(st, "nearby", []) or []:
                m = re.match(r"MAP EDGE \w+ -> (\w+); walk: (\w+) (\d+)$", n)
                if m and m.group(2) == direction and int(m.group(3)) <= int(steps):
                    dest = m.group(1)
                    break
        if not dest:
            return ""
        try:
            from .guide import goal_text
            now = next((ln for ln in goal_text(st).splitlines() if ln.startswith("RIGHT NOW")), "")
        except Exception:
            return ""
        body = self._now_body(now)
        if "go_to" not in body or dest.lower() in body.lower():
            return ""
        guided = self._guided_now()
        if not guided or guided.lower() == dest.lower():
            return ""
        return (f"(walking {direction} here goes out through the exit to {dest}, but the plan says go_to {guided}, "
                f"so went there instead) " + self.go_and_act(guided))

    def _walk_out_wrong_door(self, st) -> str:
        """피드백(game1): 15번도로 관문 동쪽 문 (11,6) 에 도착 -> Nearby 의 '출구 위에 서 있음: RIGHT 1 더' 를 보고
        walk RIGHT -> 방금 들어온 문으로 나감 -> 다시 들어옴 반복 (공략은 서쪽 문 x=1, y=6). 출구 칸 위에서 걷는데
        공략의 RIGHT NOW 목표가 다른 칸의 출구면 그 목표로 간다"""
        try:
            routes = getattr(self.mem, "routes", {}) or {}
            here = f" at x={st.x}, y={st.y}"
            on_exit = any(k.endswith(here) and kind == "exit" for k, (kind, _) in routes.items())
            if not on_exit:
                return ""
            guided = self._guided_now()
            if not guided or " at x=" not in guided or guided.lower().endswith(here):
                return ""
            return (f"(you are standing on the door you came in by; walking would go back out, so went to {guided} "
                    f"as the plan says) " + self.go_and_act(guided))
        except Exception:
            return ""

    def _enter_safari(self) -> str:
        """피드백(game3): 사파리존 입구 (4,4) 에서 'go_to SafariZone_Center' -> no walkable path 반복. pret
        FuchsiaCity_SafariZone_Entrance: y=3 줄을 밟으면 '$500 에 할래?' YES/NO -> go_to 가 글을 B 로 닫아 NO ->
        한 칸 뒤로 밀림 (ForcePlayerBack) -> 그 칸들을 '못 가는 칸'으로 기억해 길이 끊김. 직접 걸어 올라가 A 로 YES."""
        st = self.mem.state()
        if st.money < 500:
            return (f"The Safari Zone costs $500 and you have ${st.money}. Win trainer battles first (or sell items), "
                    "then come back.")
        bad = getattr(self.mem, "bad_tiles", None)
        if isinstance(bad, dict):
            bad.pop((st.map_group, st.map_num), None)    # 밀려나며 기억한 '못 가는 칸' 을 지운다
        if st.y > 4:
            out = self.do_walk("UP", st.y - 4)
            if "moved" not in out:
                return out
        st = self.mem.state()
        if st.x not in (3, 4, 5):
            self.do_walk("LEFT" if st.x > 4 else "RIGHT", abs(st.x - 4))
        self.bridge.press("UP", hold=8, wait=40)         # 트리거 줄 (x 3~5, y 3)
        for _ in range(17):                              # 글 -> YES (기본 커서) -> 사파리볼 받음 -> 안으로
            self.bridge.press("A", hold=6, wait=50)
            if self.mem.state().map_name != "FuchsiaCity_SafariZone_Entrance":
                break
        after = self.mem.state()
        if after.map_name != "FuchsiaCity_SafariZone_Entrance":
            return (f"Paid $500 and entered the Safari Zone ({after.map_name}). You have limited steps: follow the "
                    "plan straight to the goal.")
        return (f"Tried to enter the Safari Zone (pressed A to answer YES) but you are still at the entrance "
                f"({after.x},{after.y}). Money ${after.money}. Press A if text is showing.")

    def _victory_road_hook(self) -> str:
        try:
            st = self.mem.state()
            if st.map_name == "SeafoamIslands_B3F" and not st.in_battle:
                from .guide import current
                stage = current(st)[1]
                if stage is not None and stage.key == "articuno" and not (st.puzzle or {}).get("b3f_done"):
                    return self._seafoam_b3f()
                return ""
            if st.map_name == "Route23" and not st.in_battle:
                from .guide import current
                if current(st)[1] is not None and current(st)[1].key == "league":
                    return self._route23_train(st)
                return ""
            if st.map_name == "Route6" and not st.in_battle:
                from .guide import (current, need_cut_catch, ROUTE6_GRASS, cut_catch_hp_ok, misty_grind, _badly_hurt)
                if (current(st)[1] is not None and current(st)[1].key == "misty" and misty_grind(st)
                        and not _badly_hurt(st)):
                    lead = (self._ensure_trainee_lead(strongest=True) or "").strip()
                    out = self._grass_train(st, ROUTE6_GRASS, "Route 6", lambda s: not misty_grind(s) or _badly_hurt(s),
                                            lambda s: f"until your strongest Pokemon is Lv{misty_grind(s) or 'ready'}",
                                            trainee=False)
                    return f"{lead} {out}".strip() if out else ""
                # 피드백(game3 STUCK): 주뱃 기절 = 2마리 중 1마리 -> _badly_hurt 가 참이라 또 안 걸음. 야생은 Lv10~16 이라
                # 가장 센 포켓몬 (어니부기 Lv31) HP 만 본다 (공략과 같은 기준)
                stage = current(st)[1]
                self._guided_dbg = (f"route6 hook stage={getattr(stage, 'key', None)} need={need_cut_catch(st)} "
                                    f"hp_ok={cut_catch_hp_ok(st)}")
                if stage is not None and stage.key == "surge" and need_cut_catch(st) and cut_catch_hp_ok(st):
                    return self._grass_train(st, ROUTE6_GRASS, "Route 6", lambda s: not need_cut_catch(s),
                                             lambda s: "looking for an ODDISH or MEOWTH to learn CUT: use catch on "
                                                       "one, fight anything else", trainee=False)
                return ""
            if entry_plan.WANT and st.map_name in entry_plan.SPOTS and not st.in_battle:
                from .guide import current
                here = st.map_name
                _fam, stages, grass, _tries, name = entry_plan.SPOTS[here]
                if getattr(current(st)[1], "key", "") not in stages or not entry_plan.hunting(st):
                    return ""
                out = self._grass_train(st, grass, here, lambda s: s.map_name != here or not entry_plan.hunting(s),
                                        lambda s: f"looking for a {name}: use catch on it, fight anything else",
                                        trainee=False)
                entry_plan.HUNTS[here] = entry_plan.HUNTS.get(here, 0) + bool(out)
                return out
            if st.map_name == "Route25" and not st.in_battle:
                from .guide import (current, gym_train_level, _hurt, route25_next_trainer, ROUTE25_GRASS)
                if (current(st)[1] is not None and current(st)[1].key == "misty"
                        and gym_train_level(st, "CeruleanCity_Gym") and not _hurt(st)
                        and not route25_next_trainer(st)):
                    return self._grass_train(st, ROUTE25_GRASS, "Route 25",
                                             lambda s: not gym_train_level(s, "CeruleanCity_Gym") or _hurt(s),
                                             lambda s: f"until your strongest Pokemon is Lv"
                                                       f"{gym_train_level(s, 'CeruleanCity_Gym') or 'ready'}")
                return ""
            if st.map_name == "Route11" and not st.in_battle:
                from .guide import current, _badly_hurt
                if current(st)[1] is not None and current(st)[1].key == "misty" and not _badly_hurt(st):
                    return self._route11_train(st)
                return ""
            if not st.map_name.startswith("VictoryRoad_"):
                return ""
            from .guide import current, prep_ready
            if current(st)[1] is None or current(st)[1].key != "league":
                return ""
            if (st.map_name == "VictoryRoad_1F" and not st.in_battle and not prep_ready(st)
                    and not (st.puzzle or {}).get("vr1")):
                # 사용자 요청: 챔피언로드 전에 키운다 -> 입구로 나가 23번도로 풀숲에서
                return "(train before Victory Road) " + self.do_go_to("Route23")
            return self._victory_road(st)
        except Exception as e:  # 바위 밀기가 실패해도 보통 go_to/walk 는 된다
            self._guided_dbg = f"victory road error {type(e).__name__}: {e}"[:80]
            return ""

    def _route11_train(self, st) -> str:
        """이슬에게 진 팀: 11번도로에서 안 이긴 가장 가까운 트레이너에게 걸어가 말을 건다. 사람은 화면 근처에 있어야
        목록에 나오므로 옆 칸까지 먼저 걷는다. 3번 가도 배틀이 안 되면 그 트레이너는 건너뛴다"""
        from .guide import ROUTE11_SKIP, route11_left
        reach = getattr(self.mem, "reach", None) or {}
        best = None
        for x, y in route11_left(st):
            for spot in ((x, y + 1), (x - 1, y), (x + 1, y), (x, y - 1)):
                path = [] if spot == (st.x, st.y) else reach.get(spot)
                if path is not None and (best is None or len(path) < len(best[1])):
                    best = ((x, y), path)
        if best is None:
            return ""
        (x, y), path = best
        lead = (self._ensure_trainee_lead() or "").strip()
        label = f"Training on Route 11 before Misty (trainer at x={x}, y={y})" + (f" {lead}" if lead else "")
        why = self._walk_path(path) if path else ""
        if self.mem.state().in_battle:
            return f"{label}: a battle started, fight it."
        # 가는 길 풀숲에서 야생을 만난 것은 세지 않는다
        tries = self.__dict__.setdefault("_r11_tries", {})
        tries[(x, y)] = tries.get((x, y), 0) + 1
        if tries[(x, y)] >= 3:
            ROUTE11_SKIP.add((x, y))
        if why:
            return f"{label}: stopped on the way ({why}). go_to again."
        return f"{label}: " + self.do_go_to(f"person at x={x}, y={y}")

    def _route23_train(self, st) -> str:
        """사용자 요청: 챔피언로드 전에 23번도로 풀숲 (pret Lv32~44) 에서 키운다. 풀숲 줄 (13..16, 42) 까지 걸어가
        좌우로 왔다 갔다 한다. 배틀이 나면 멈추고 (약한 포켓몬이 먼저 나와 경험치를 나눔), 많이 다쳤으면 하지 않는다"""
        from .guide import ROUTE23_GRASS, _badly_hurt, prep_ready
        return self._grass_train(st, ROUTE23_GRASS, "Route 23", lambda s: prep_ready(s) or _badly_hurt(s))

    def _grass_train(self, st, grass, label, done, note=None, trainee=True) -> str:
        """풀숲 한 줄까지 걸어가 좌우로 왔다 갔다 (배틀이 나면 멈춤). done(st) 이면 하지 않는다"""
        from .guide import _prep_note
        _prep_note = note or _prep_note
        ROUTE23_GRASS = grass
        # 피드백(game3 STUCK, 6번도로): 포획하러 왔는데 키울 포켓몬 (주뱃) 이 기절해 있어 아무것도 안 함 -> 벽에 RIGHT 만 38번
        if done(st) or (trainee and self._trainee_down(st)):
            return ""
        xs = [x for x, _ in ROUTE23_GRASS]
        try:
            lead = self._ensure_trainee_lead() if trainee else ""
        except Exception:
            lead = ""
        log = [lead.strip()] if lead else []
        if (st.x, st.y) not in ROUTE23_GRASS:
            reach = getattr(self.mem, "reach", None) or {}
            path = next((reach[g] for g in ROUTE23_GRASS if g in reach), None)
            if path is None:
                return ""                     # 물 건너 남쪽: 공략대로 go_to (파도타기) 하면 입구 쪽 땅에 닿는다
            why = self._walk_path(path)
            if why:
                return f"Training on {label}: walking to the tall grass stopped ({why})."
            log.append("walked to the tall grass")
        for i in range(8):
            st = self.mem.state()
            if st.in_battle:
                return (f"Training on {label} ({_prep_note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if (st.x, st.y) not in ROUTE23_GRASS:
                break
            d, n = ("RIGHT", max(xs) - st.x) if st.x < max(xs) else ("LEFT", st.x - min(xs))
            self.do_walk(d, n)
            log.append(f"{d} {n}")
        return f"Training on {label} ({_prep_note(self.mem.state())}): {', '.join(log)} in the tall grass."

    def _league_trainee(self, st):
        """사천왕 준비 중 키울 포켓몬 (칸, 포켓몬): Lv50 아래에서 가장 높은 (데미지 기술 있는) 포켓몬. 기절해도 포함"""
        try:
            from .guide import LEAGUE_LEVEL
        except Exception:
            return None
        party = st.party or []
        below = [(i, m) for i, m in enumerate(party) if m.level < LEAGUE_LEVEL and any(mv.power for mv in m.moves)]
        return max(below, key=lambda im: (im[1].level, -im[0])) if below else None

    def _trainee_down(self, st) -> bool:
        """키울 포켓몬이 기절했거나 HP 30% 아래 -> 훈련 말고 회복 (석영고원 센터)"""
        best = self._league_trainee(st)
        return best is not None and best[1].hp < best[1].max_hp * 0.3

    VR2_TRAIN_Y, VR2_TRAIN_X = 11, (40, 47)

    def _vr2_train(self, st) -> str:
        """피드백(game4): 2F 출구 쪽에서 '왼쪽 4, 오른쪽 4 걸으며 훈련' 안내 대신 출구 (48,12) 와 23번도로를 30분 오감.
        pret 지도: 출구 바로 위 줄 y=11 은 x=36..48 이 동굴 바닥 -> 그 줄에서 x=40..47 을 왔다 갔다 한다.
        많이 다쳤으면 하지 않는다 (공략이 석영고원 센터로 보냄)"""
        from .guide import _badly_hurt, _prep_note
        if _badly_hurt(st):
            return ""
        if self._trainee_down(st):
            return ("Training stopped: the Pokemon being trained is fainted or very low, so went to heal at Indigo "
                    "Plateau first: " + self.do_go_to("Route23 at x=48, y=12"))
        lo, hi = self.VR2_TRAIN_X
        # 피드백(game4): 훈련 중인데 선두가 ZAPDOS Lv56 -> 라프라스 Lv36 이 1시간째 그대로. 바위/훈련 hook 은 go_to 의
        # '키울 포켓몬을 맨 앞으로' 보다 먼저 돌아서 선두를 안 바꿨다
        try:
            lead = self._ensure_trainee_lead()
        except Exception:
            lead = ""
        log = [lead.strip()] if lead else []
        if lead:
            st = self.mem.state()
            if st.in_battle or st.map_name != "VictoryRoad_2F":
                return lead
        rows = (self.VR2_TRAIN_Y - 1, self.VR2_TRAIN_Y)          # y=10, 11 둘 다 바닥
        if st.y not in rows:
            if st.y < self.VR2_TRAIN_Y or not lo <= st.x <= hi + 1:
                return ""
            self.do_walk("UP", st.y - self.VR2_TRAIN_Y)
            log.append("UP to the cave floor")
        for _ in range(8):
            st = self.mem.state()
            if st.in_battle:
                return (f"Training in Victory Road 2F ({_prep_note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if st.y not in rows or not lo - 1 <= st.x <= hi + 1:
                break
            d, n = ("LEFT", st.x - lo) if st.x > (lo + hi) // 2 else ("RIGHT", hi - st.x)
            if n <= 0:
                d, n = ("LEFT", 1) if d == "RIGHT" else ("RIGHT", 1)
            self.do_walk(d, n)
            log.append(f"{d} {n}")
        return f"Training in Victory Road 2F ({_prep_note(self.mem.state())}): {', '.join(log)} in the cave."

    def _walk_path(self, path) -> str:
        """reach 경로(방향 목록)를 같은 방향끼리 묶어 걷는다. 다 걸으면 '', 막히면 그 이유"""
        i = 0
        while i < len(path):
            n = 1
            while i + n < len(path) and path[i + n] == path[i]:
                n += 1
            out = self.do_walk(path[i], n)
            if f"moved {n}/" not in out:
                return out.split("stopped: ")[-1].split(".")[0] if "stopped: " in out else "blocked"
            i += n
        return ""

    # pret field_moves.inc EventScript_StrengthBoulder: 'It's a big boulder...\p Would you like to use STRENGTH?' (A, A=YES)
    # -> 힘 애니메이션 -> '{MON} used STRENGTH!\p ...move boulders around!' (2쪽). 피드백(game3/4): 애니메이션이 길면 B 하나가
    # 먹혀 글이 남고 첫 밀기가 실패 ('did not move DOWN from (7,17)'). 넉넉히 기다리고 B 를 한 번 더 (맵에서 B 는 무해)
    STRENGTH_KEYS = (("A", 60), ("A", 60), ("A", 200), ("B", 50), ("B", 50), ("B", 50))

    def _use_strength(self, d: str, force: bool = False) -> bool:
        """바위를 보고 STRENGTH 를 켠다. 피드백(game4): 정해 둔 A,A,A,B,B,B 는 글이 느리게 찍히면 B 가 YES/NO 창에서
        NO 가 되어 (pret EventScript_DontUseStrength) 힘이 안 켜짐 -> 'used STRENGTH again' 뒤에도 밀기 실패.
        A 를 하나씩 누르며 게임 플래그 FLAG_SYS_USE_STRENGTH (0x805) 가 켜질 때까지 보고, 켜진 뒤에만 B 로 글을 닫는다"""
        self.bridge.press(d, hold=6, wait=12)
        on = False
        for _ in range(8):
            self.bridge.press("A", hold=6, wait=70)
            try:
                on = bool((self.mem.state().puzzle or {}).get("strength"))
            except Exception:
                on = False
            if on and not (force and _ < 4):
                break                                   # force: 플래그를 믿을 수 없으니 A 를 5번 (YES 기본, 남는 A 는 무해)
        self.bridge.wait(90) if hasattr(self.bridge, "wait") else None
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=50)      # '{MON} used STRENGTH!' 두 쪽 (맵에서 B 는 무해)
        return on

    def _push_once(self, d: str, strength_on: bool) -> None:
        """바위 쪽을 보고 방향키. STRENGTH 를 아직 안 썼으면 A -> YES 로 켠다 (맵을 옮기면 꺼짐)"""
        if not strength_on:
            self._use_strength(d)
        self.bridge.press(d, hold=8, wait=48)

    def _seafoam_b3f(self) -> str:
        """쌍둥이섬 B3F: 바위 둘 (12,16)/(6,17) 을 구멍에 밀어 B4F 물살을 멈춘다 (boulders.SEAFOAM_B3F, Sokoban BFS).
        배틀로 끊겨도 바위 위치와 게임 플래그로 어디까지 했는지 다시 알아내 이어 간다."""
        from .boulders import SEAFOAM_B3F, next_push, positions
        log, pushes = [], 0
        for _ in range(60):
            st = self.mem.state()
            if st.in_battle or st.map_name != "SeafoamIslands_B3F":
                break
            pz = st.puzzle or {}
            if pz.get("b3f_done"):
                head = f"Seafoam B3F: pushed {pushes} boulder(s) into the holes, the current below is stopped. "
                return head + self.do_go_to("SeafoamIslands_B4F at x=12, y=9")
            boulders = set(getattr(self.mem, "boulders", set()) or set())
            step = None
            for name, chain in SEAFOAM_B3F:
                if (name == "6" and pz.get("fell6")) or (name in ("3", "4", "5") and pz.get("fell3")):
                    continue
                k = next_push(chain, boulders, (st.x, st.y))
                if k is None:
                    return ("Seafoam B3F: a boulder is out of place (pushed by hand?). Leave this floor (go_to "
                            "SeafoamIslands_B2F at x=8, y=14) and come back to reset the boulders. "
                            f"({', '.join(log) or 'no push yet'})")
                if k >= len(chain):
                    continue
                step = (name, chain, k)
                break
            if step is None:
                break
            name, chain, k = step
            px, py, d = chain[k]
            if (st.x, st.y) != (px, py):
                reach = getattr(self.mem, "reach", None) or {}
                path = reach.get((px, py))
                if path is None:
                    return (f"Seafoam B3F: cannot reach the spot ({px},{py}) to push the boulder from here. "
                            f"({', '.join(log) or 'no push yet'})")
                why = self._walk_path(path)
                if why:
                    log.append(why)
                    if self.mem.state().in_battle:
                        break
                continue
            target = positions(chain)[k + 1]
            last = k + 1 == len(chain) and name in ("3", "6")
            self._push_once(d, bool(pz.get("strength")))
            if not pz.get("strength"):
                log.append("used STRENGTH")
            st = self.mem.state()
            moved = target in (getattr(self.mem, "boulders", set()) or set())
            if last:
                moved = bool((st.puzzle or {}).get("fell3" if name == "3" else "fell6"))
            if not moved:
                self.bridge.press(d, hold=8, wait=48)       # 처음 한 번은 몸만 돌 수 있다
                st = self.mem.state()
                moved = (bool((st.puzzle or {}).get("fell3" if name == "3" else "fell6")) if last
                         else target in (getattr(self.mem, "boulders", set()) or set()))
            if moved:
                pushes += 1
                if last:
                    log.append(f"boulder fell into the hole at {target}")
                continue
            log.append(f"the boulder did not move {d} from ({px},{py})")
            break
        st = self.mem.state()
        tail = " A battle started: fight it, then use go_to again to keep pushing." if st.in_battle else ""
        return (f"Seafoam B3F: pushed {pushes} boulder(s), now at {st.map_name} ({st.x},{st.y}).{tail} "
                f"({', '.join(log) or 'ok'})")

    def _vr_strong_lead(self, st) -> bool:
        """사용자 요청: 챔피언로드를 지나는 동안은 센 포켓몬을 맨 앞에 (game1/game2 가 약한 훈련 포켓몬을 앞세웠다가
        계속 전멸). 2F 출구 쪽 훈련 자리에서만 예전처럼 키울 포켓몬을 앞에 세운다"""
        name = str(getattr(st, "map_name", "") or "")
        if not name.startswith("VictoryRoad_"):
            return False
        try:
            from .boulders import in_2f_exit_area
            from .guide import league_ready
            if name == "VictoryRoad_2F" and in_2f_exit_area(st.x, st.y) and not league_ready(st):
                return False
        except Exception:
            pass
        return True

    def _victory_road(self, st) -> str:
        """챔피언로드: 공략이 BFS 로 구한 순서대로 바위를 밀고 (STRENGTH), 다 밀면 다음 출구로 간다 (boulders.py).
        야생/트레이너 배틀로 끊겨도 게임 변수와 바위 위치로 어디까지 했는지 다시 알아내 이어 간다.
        2F 출구 쪽에서 아직 E4 준비가 안 됐으면 ('' 을 돌려줘) 모델이 걸으며 훈련한다."""
        from .boulders import CHAINS, in_2f_exit_area, next_push, plan, positions
        from .guide import league_ready
        floor = st.map_name[len("VictoryRoad_"):]
        if floor not in ("1F", "2F", "3F") or st.in_battle:
            return ""
        if floor == "2F" and in_2f_exit_area(st.x, st.y) and not league_ready(st):
            return self._vr2_train(st)
        # 바위 밀기는 go_to 의 회복 (_go_to_errands) 보다 먼저 돌아서, 여기서 부르지 않으면 챔피언로드에선 약을 안 쓴다
        try:
            patch = self._field_patch_up(st)
        except (ValueError, AttributeError, IndexError):
            patch = ""
        if patch:
            return patch
        self._battle_heals = 0
        log, pushes = [], 0
        # 피드백(game1): 챔피언로드를 지나는 동안 선두가 VENONAT Lv29 (예전 훈련 선두) 그대로 -> 사천왕 준비로 키울
        # 포켓몬 (Lv50 아래 가장 높은 쪽, 예: 라프라스) 을 맨 앞으로. 바위 밀기 hook 은 go_to 의 선두 정리보다 먼저 돈다
        try:
            lead = self._ensure_trainee_lead(strongest=self._vr_strong_lead(st))
        except Exception:
            lead = ""
        if lead:
            log.append(lead.strip()[:80])
            st = self.mem.state()
            if st.in_battle or not st.map_name.endswith(floor):
                return lead
        self._vr_restrength = False      # 한 번 부를 때마다 STRENGTH 다시 켜기는 한 번까지
        for _ in range(120):
            st = self.mem.state()
            if st.in_battle or not st.map_name.endswith(floor):
                break
            reach = getattr(self.mem, "reach", None)
            reach = {} if reach is None else reach
            chain_name, exit_name = plan(floor, st.puzzle or {}, st.x, st.y, lambda xy: xy in reach)
            if chain_name is None:
                head = f"Victory Road: pushed {pushes} boulder(s). " if pushes else ""
                return head + self.do_go_to(exit_name)
            chain = CHAINS[chain_name]
            boulders = set(getattr(self.mem, "boulders", set()) or set())
            k = next_push(chain, boulders, (st.x, st.y))
            if k is None:
                # 피드백(game1 STUCK 40번): '바위가 제자리가 아님: 층을 나갔다 오라' 는 말만 반복하고 AI 는 안 나감.
                # pret: 지도를 다시 읽으면 바위는 처음 자리로 (스위치 변수는 남음) -> 가장 가까운 다른 층 사다리로 직접 나간다
                resets = self.__dict__.setdefault("_vr_resets", {})
                if resets.get(floor, 0) < 3:
                    routes = getattr(self.mem, "routes", {}) or {}
                    exits = [(len(v[1] or []), key) for key, v in routes.items()
                             if v[0] == "exit" and key.startswith("victoryroad_") and v[1] is not None]
                    if exits:
                        resets[floor] = resets.get(floor, 0) + 1
                        key = min(exits)[1]
                        return ("Victory Road: a boulder is out of place, so left this floor to reset the boulders "
                                "(go_to again from the next floor comes back): " + self.do_go_to(key))
                return (f"Victory Road: a boulder is out of place (pushed by hand?). Leave this floor and come back "
                        f"to reset the boulders. ({', '.join(log)})")
            if k >= len(chain):   # 바위는 스위치 위인데 변수가 아직: 한 번 더 상태를 읽는다
                break
            px, py, d = chain[k]
            if (st.x, st.y) != (px, py):
                path = reach.get((px, py))
                if path is None:
                    return (f"Victory Road: cannot reach the spot ({px},{py}) to push the boulder from here. "
                            f"({', '.join(log)})")
                walked_ok = True
                i = 0
                while i < len(path):
                    n = 1
                    while i + n < len(path) and path[i + n] == path[i]:
                        n += 1
                    out = self.do_walk(path[i], n)
                    if f"moved {n}/" not in out:
                        walked_ok = False
                        log.append(out.split("stopped: ")[-1].split(".")[0] if "stopped: " in out else "blocked")
                        break
                    i += n
                if not walked_ok:
                    if self.mem.state().in_battle:
                        break
                    continue
                continue
            # 밀기: 바위 쪽을 보고 방향키. STRENGTH 를 아직 안 썼으면 A -> YES 로 켠다
            target = positions(chain)[k + 1]
            if not (st.puzzle or {}).get("strength"):
                log.append("used STRENGTH" if self._use_strength(d) else "STRENGTH did not turn on")
            self.bridge.press(d, hold=8, wait=48)
            self.mem.state()
            if target in (getattr(self.mem, "boulders", set()) or set()) or chain_name == "3D":
                pushes += 1
                self._vr_restrength = False
                continue
            self.bridge.press(d, hold=8, wait=48)   # 처음 한 번은 몸만 돌 수 있다
            self.mem.state()
            if target in (getattr(self.mem, "boulders", set()) or set()):
                pushes += 1
                continue
            # 피드백(game3): 2F (6,16) 에서 'did not move' 반복 - 힘 플래그를 켜진 걸로 읽어 STRENGTH 를 다시 안 씀.
            # 실패하면 한 번은 바위를 보고 A -> YES 로 다시 켠다 (이미 켜져 있으면 '...possible to move' 한 쪽만 뜸)
            if not getattr(self, "_vr_restrength", False):
                self._vr_restrength = True
                self._use_strength(d, force=True)
                log.append("used STRENGTH again")
                continue
            log.append(f"the boulder did not move {d} from ({px},{py})")
            break
        st = self.mem.state()
        where = f"now at {st.map_name} ({st.x},{st.y})"
        tail = " A battle started: fight it, then use go_to again to keep pushing." if st.in_battle else ""
        return f"Victory Road: pushed {pushes} boulder(s), {where}.{tail} ({', '.join(log) or 'ok'})"

    def _guided_now(self) -> str:
        """공략의 RIGHT NOW 줄이 짚는 go_to 목표 (없으면 '')."""
        try:
            from .guide import goal_text
            now = next((ln for ln in goal_text(self.mem.state()).splitlines()
                        if ln.startswith("RIGHT NOW")), "")
        except Exception as e:
            now, self._guided_dbg = "", f"guide error {type(e).__name__}: {e}"[:80]
            return ""
        got = self._guide_target(now) if now else ""
        if not got:   # 피드백에 왜 못 찾았는지 남긴다
            self._guided_dbg = (f"no plan target (routes {len(getattr(self.mem, 'routes', {}) or {})}; "
                                f"plan: {now[:70] or 'none'})")
        return got

    # ---- 사용자 요청: 한 마리로는 못 민다. 야생에서 잡고, 약한 포켓몬도 키운다 ------------------------------------
    # 사용자(2회차): 다양하게 잡고, 잡은 포켓몬도 스타팅 포켓몬과 레벨을 최대한 가깝게 맞춰 간다
    TEAM_TARGET = 6          # 이 수보다 적으면 팀에 없는 타입을 더하는 종류는 잡는다
    CATCH_GAP = 10           # 팀이 3마리 이상이면, 가장 센 포켓몬보다 이만큼 넘게 낮은 야생은 (관장 대비가 아니면) 안 잡는다
    TWO_TURN_MOVES = frozenset({"SOLARBEAM", "SKYATTACK", "RAZORWIND", "SKULLBASH", "FLY", "DIG", "DIVE", "BOUNCE"})
    LEAGUE_GAP = 12          # 사천왕 방: 효과가 굉장한 기술이 있으면 이만큼 낮아도 선두 후보
    TRAIN_GAP = 3            # 가장 센 포켓몬보다 이만큼 이상 낮으면 '키울 포켓몬' (사용자: 레벨을 최대한 가깝게, 6 -> 3)
    STRONG_GAP = 6           # 가장 센 포켓몬과 이만큼 안쪽이면 강한 상대를 맡길 '센 포켓몬' (교체/선두 고르기)

    def _find_route(self, target: str):
        self.mem.state()  # surroundings() 가 경로를 다시 계산
        routes = getattr(self.mem, "routes", {}) or {}
        t = target.strip().lower().replace("map edge ", "")
        if t in routes:
            return t, routes[t]
        # 피드백(game3): 'sign or machine at x=11, y=1' (포스터) 가 글자 포함 비교로 'x=11, y=10' (슬롯머신) 에 걸림.
        # 좌표가 있으면 좌표가 똑같은 것만
        xy = re.search(r"x=(\d+), *y=(\d+)", t)
        if xy:
            same = lambda k: (m := re.search(r"x=(\d+), *y=(\d+)", k)) and m.groups() == xy.groups()
            name = plain(t[:xy.start()].replace(" at ", " "))
            for k, v in routes.items():
                if same(k) and (not name or name in plain(k) or plain(k[:k.find("x=")]) in name):
                    return k, v
            for k, v in routes.items():
                if same(k):
                    return k, v
            # 피드백(스크린샷 AI3/AI4): 계단 위에 서 있어 'rockethideout_b2f' 만 기록됨 -> 좌표 없는 같은 출구로
            label = t[:xy.start()].strip()
            label = label[:-3].strip() if label.endswith(" at") else label
            if label in routes and routes[label][0] == "exit":
                return label, routes[label]
            # 피드백(game1): 12번도로 관문 소녀는 돌아다님 (pret WANDER_AROUND) -> 'person at x=7, y=5' 가 (8,4) 로 옮겨
            # no route 반복. 사람이면 좌표가 달라도 같은 이름의 사람 (주변 목록 순서 = 가까운 순) 으로
            if label == "person" or label.startswith("person "):
                for k, v in routes.items():
                    if k.startswith("person at ") and v[0] != "exit":
                        return k, v
            return None, None
        # 피드백(game2, 14:09): 'PalletTown_ProfessorOaksLab_PokeBall' 이 글자 포함 비교로 'professor oak' 에 걸려 오박사와만
        # 6번 말함. 볼을 찾으면 볼로, 연구소에서 정해진 스타팅(guide.STARTER)이 있으면 그 볼로
        if "POKEBALL" in plain(t):
            balls = [(k, v) for k, v in routes.items() if plain(k).startswith("POKEBALL") and v[0] != "exit"]
            from . import guide as _g
            from .personas import STARTER_BALL_X
            x = STARTER_BALL_X.get(getattr(_g, "STARTER", ""))
            mine = [kv for kv in balls if x is not None and re.search(rf"x={x}, *y=4\b", kv[0])]
            if mine or balls:
                return (mine or balls)[0]
        for k, v in routes.items():  # 'viridian city' -> 'viridiancity', 'oak' -> 'professor oak'
            # 피드백(game3): 사브리나 체육관에서 'go_to SaffronCity' 가 'saffroncity_gym' 순간이동 바닥에 걸려
            # (20,12) <-> (20,4) 를 40번 오감. 다른 맵 (이름 뒤에 _ 가 더 붙은 맵) 의 출구는 고르지 않는다
            if k.split(" at ")[0].startswith(t.replace(" ", "") + "_"):
                continue
            if plain(t) and (plain(t) in plain(k) or plain(k) in plain(t)):
                return k, v
        return None, None

    def _guide_exit(self, target: str) -> str:
        """공략이 'go_to MtMoon_B1F at x=5, y=10' 처럼 특정 사다리를 짚었는데 모델이 'MtMoon_B1F' 만 보내면,
        가장 가까운 사다리(방금 올라온 사다리)로 가서 두 층 사이를 맴돈다 (피드백 스크린샷: B1F (17,5) <-> B2F (31,11)).
        이름만 온 경우 공략이 짚은 칸으로 바꾼다."""
        if " at x=" in target:
            return target
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return target
        m = re.search(r"go_to (" + re.escape(target.strip()) + r" at x=\d+, y=\d+)", text, re.I)
        return m.group(1) if m else target

    BOSSES = ("brock", "misty", "surge", "erika", "koga", "sabrina", "blaine", "giovanni", "lorelei", "bruno",
              "agatha", "lance", "rival", "champion")

    OFF_PLAN_ALLOW = 6  # 공략과 다른 출구를 이만큼 연달아 고집하면 보내 준다 (공략이 틀렸을 수도 있으니)

    @staticmethod
    def _now_body(now: str) -> str:
        """'RIGHT NOW (맵이름): ...' 에서 맵 이름표를 뺀 본문"""
        m = re.match(r"RIGHT NOW(?: \([^)]*\))?:\s*", now)
        return now[m.end():] if m else now

    def _off_plan_exit(self, target: str, key: str, kind: str) -> str:
        """공략의 RIGHT NOW 줄이 있는데 거기 나오지 않는 출구(맵 이름)로 가려 하면 막는다.
        피드백: 달맞이산 B2F 에서 공략은 '화석을 가져가라' 인데 모델이 'go_to MtMoon_B1F' -> 가장 가까운 사다리로
        올라갔다 내려오기를 반복. Route4 에서 공략은 '달맞이산 입구로' 인데 'go_to Route3' 로 되돌아간 것도 같은 문제."""
        if kind != "exit" or " at x=" in target:
            self._off_plan = None
            return ""
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return ""
        now = next((ln for ln in text.splitlines() if ln.startswith("RIGHT NOW")), "")
        if not now:
            return ""
        names = {plain(key), plain(target)}
        st = self.mem.state()
        if "POKEMONCENTER" in plain(key) and any(m.hp < m.max_hp * 0.5 for m in st.party):
            # 피드백(game3): 5마리 기절인데 센터로 가려던 go_to 를 '공략과 다르다' 며 서쪽으로 돌림 -> 회복은 막지 않는다
            self._off_plan = None
            return ""
        # 피드백(game2): 체육관 안 'RIGHT NOW (ViridianCity_Gym): go_to Giovanni' 의 맵 이름표에 'viridiancity' 가 들어
        # 있어 'go_to ViridianCity' (밖으로) 를 공략대로라고 봄 -> 체육관 문 들락날락 3시간. 이름표는 빼고 본다
        body = self._now_body(now)
        if any(n and n in plain(body) for n in names) or "GOTO" not in plain(body):
            self._off_plan = None
            return ""
        last, count = getattr(self, "_off_plan", None) or (None, 0)
        count = count + 1 if last == plain(key) else 1
        self._off_plan = (plain(key), count)
        if count >= self.OFF_PLAN_ALLOW:
            self._off_plan = None
            return ""
        return f"go_to {target}: that is NOT the next step, it leads away from the goal. Do this instead -> {now}"

    def _guide_alias(self, word: str) -> str:
        try:
            from .guide import goal_text
            text = goal_text(self.mem.state())
        except Exception:
            return ""
        now = next((ln for ln in text.splitlines() if ln.startswith("RIGHT NOW")), "")
        w = word.strip().lower()
        i = now.lower().find(w) if len(w) >= 3 else -1
        if i < 0:
            return ""
        best = ""
        for m in re.finditer(r"go_to ((?:[A-Za-z][\w.']*(?: [A-Za-z][\w.']*)*) at x=\d+, y=\d+|[A-Za-z][\w.']*)", now):
            if m.start() > i:
                break
            if self._find_route(m.group(1))[1] is not None:
                best = m.group(1)
        return best

    def _guide_target(self, text: str) -> str:
        """공략 문장의 첫 번째 'go_to X' 중 지금 경로가 있는 것"""
        for m in re.finditer(r"go_to ((?:[A-Za-z][\w.']*(?: [A-Za-z][\w.']*)*) at x=\d+, y=\d+|[A-Za-z][\w.']*)", text):
            t = m.group(1)
            if self._find_route(t)[1] is not None:
                return t
            try:
                # 피드백(game1): 16번도로에서 공략 'go_to ViridianCity: FLY' 인데 이 맵에 없는 곳이라 목표 없음 ->
                # 'learn' 오류만 반복. 날아갈 수 있는 마을이면 그대로 목표로 (go_to 가 FLY 를 가르치고 난다)
                if self._fly_ready(t, self.mem.state()):
                    return t
            except Exception:
                pass
        return ""

    GO_TO_MAX_LOOPS = 40

    def _teach_pending(self) -> tuple[str, str]:
        """(가르칠 HM/TM 기술, 가르친 결과 또는 ''). 가방의 HM/TM (기술 배치 계획 포함) 을 먼저 가르친다.
        메뉴가 어긋나 못 가르치면 기술마다 두 번까지만 (go_to 마다 메뉴만 여는 순환 방지)"""
        self._teach_retry_window()
        try:
            st_hm = self.mem.state()
            hm = "" if st_hm.in_battle else (self._hm_to_teach(st_hm) or self._tm_to_teach(st_hm))
        except Exception:
            hm = ""
        tries = self.__dict__.setdefault("_teach_tries", {})
        if hm and tries.get(hm, 0) < 2:
            tries[hm] = tries.get(hm, 0) + 1
            try:
                kind = "HM" if hm in self.HMS else "TM"
                return hm, f"({kind} {hm} first) " + self.do_teach_hm(hm)
            except (ValueError, KeyError, IndexError) as e:
                self._teach_log = f"{hm}: error {e}"[:160]
        return hm, ""

    TEACH_RETRY_S = 1200

    def _teach_retry_window(self) -> None:
        """피드백(game3): SHOCK WAVE 를 두 번 못 가르친 뒤 썬더가 계속 전기기술 없이 'nothing to learn'.
        두 번 실패 제한은 메뉴만 여는 순환을 막으려는 것 -> 20분 지나면 다시 해 본다"""
        now = time.monotonic()
        last = self.__dict__.get("_teach_reset_at")
        if last is None:
            self._teach_reset_at = now
        elif now - last > self.TEACH_RETRY_S:
            self._teach_reset_at = now
            for k in ("_teach_tries", "_tm_tries", "_tm_banned"):
                self.__dict__.pop(k, None)

    def _league_shop_first(self, target: str) -> str:
        """피드백(사천왕 도전): 돈이 있는데 기력의조각/회복약 0개로 칸나 방에 감 -> 사천왕 쪽으로 가려 하면 먼저 산다.
        사용자: 풀회복약(2500) 말고 고급상처약(1200) -> 날 수 있으면 노랑시티 상점에서 산다 (석영고원엔 고급상처약이 없음)"""
        t = target.lower()
        league = any(k in t for k in ("lorelei", "pokemonleague", "elite"))
        # 노랑시티 상점에서 나가려 할 때 (go_to SaffronCity / IndigoPlateau ...) 도 먼저 산다
        if not league and not any(k in t for k in ("saffroncity", "indigo")):
            return ""
        try:
            st = self.mem.state()
            if st.in_battle:
                return ""
            from . import guide
            here = st.map_name
            if here == "SaffronCity_Mart":
                # 노랑시티 상점 안에서는 어디로 가든 먼저 살 것부터 (사천왕 단계일 때만)
                if guide.current(st)[1] is None or guide.current(st)[1].key != "league":
                    return ""
                plan = guide.league_shop(st, here)
                if not plan:
                    return ""
                return (f"(for the Elite Four, bought at Saffron first: {plan[1]} {plan[0]}) "
                        + self.do_buy(plan[1], plan[0]))
            if not league or here != "IndigoPlateau_PokemonCenter_1F":
                return ""
            trip = getattr(self, "_league_trips", 0)
            if trip != getattr(self, "_shop_trip", None):
                # 상점 포기는 이번 방문에서만: 졌다가 다시 오면 다시 산다 (한 번 포기가 끝까지 남아 0개로 도전하지 않게)
                self._shop_trip = trip
                for mart in guide.LEAGUE_MARTS:
                    guide.MART_GAVE_UP.discard(mart)
                    self.__dict__.setdefault("_buy_fails", {}).pop(mart, None)
            if guide.saffron_trip(st):
                return ("(HYPER POTION is $1200 at Saffron, MAX POTION here is $2500, so you shop at Saffron first) "
                        + self.do_go_to("IndigoPlateau_Exterior"))
            plan = guide.league_shop(st) if guide.league_ready(st) else None
        except Exception:
            return ""
        if not plan:
            return ""
        try:
            out = self.do_buy(plan[1], plan[0])       # 결과는 do_buy 가 _shop_log 에 남긴다
        except Exception as e:
            out = f"failed: {e}"
        return f"(before the Elite Four, bought items with the money first: {plan[1]} {plan[0]}) " + out

    def _planned_tree(self, target: str) -> str:
        """피드백(game3): 공략은 무지개 체육관 앞 'small tree (needs CUT) at x=40, y=35' 인데 'go_to small tree' 라 가까운
        다른 나무 (52,22) 를 자름 -> 좌표가 없으면 공략의 나무로. 나무는 화면 근처에 있어야 목록에 나오니 옆 칸까지 걷는다"""
        if re.search(r"x=\d+", target):
            return target
        try:
            from .guide import goal_text
            now = next((ln for ln in goal_text(self.mem.state()).splitlines() if ln.startswith("RIGHT NOW")), "")
            m = re.search(r"small tree(?: \(needs CUT\))? at x=(\d+), y=(\d+)", now)
            if not m:
                return target
            x, y = int(m.group(1)), int(m.group(2))
            exact = f"small tree at x={x}, y={y}"
            if self._find_route(exact)[1] is not None:
                return exact
            reach = getattr(self.mem, "reach", None) or {}
            path = min((reach[t] for t in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)) if t in reach),
                       key=len, default=None)
            if path and not self._walk_path(path) and self._find_route(exact)[1] is not None:
                return exact
        except Exception:
            pass
        return target

    def do_go_to(self, target: str) -> str:
        """Nearby 목록의 목표까지 계산된 경로를 끝까지 걷는다 (작은 모델이 여러 단계 경로를 못 따라가서).
        사람/NPC 가 길을 막으면 경로를 다시 계산한다."""
        done, target = self._go_to_errands(target)
        if done:
            return done
        done = self._go_to_from_here(target, self.mem.state().map_name)
        if done:
            return done
        target, key, route, note = self._go_to_route(target)
        if route is None:
            return self._no_route(target)
        self._went = target
        off_plan = self._off_plan_exit(target, key, route[0])
        if off_plan:
            # 피드백(스크린샷): 막아도 작은 모델이 같은 출구를 계속 고집 -> 공략의 RIGHT NOW 가 짚은 목표로 대신 간다
            # 거절 문장 앞부분에는 모델이 고른 출구('go_to MtMoon_B1F: that is NOT...') 가 있다 -> 공략 부분만 본다
            # (피드백 game1: 거절한 출구로 그대로 가 버림 - 'went to MtMoon_B1F instead')
            guided = self._guide_target(off_plan.split("Do this instead ->", 1)[-1])
            if not guided:
                return off_plan
            away, (key, route) = key, self._find_route(guided)
            if route is None:
                # 피드백(game3): 노랑시티에서 'go_to Route8_WestEntrance' -> 공략 목표 IndigoPlateau_Exterior 는 날아갈
                # 곳이라 걸어갈 경로가 없음 -> 'cannot unpack NoneType' 로 멈춤. 그 목표로 go_to 를 다시 (날아간다)
                return f"({away} would lead away from the goal, so went to {guided} as the plan says) " + self.go_and_act(guided)
            note = f"({away} would lead away from the goal, so went to {guided} instead, as the plan says) "
            self._went = guided
        spot = self._position()
        lead = self._lead_for(self._went)
        if lead or self._position() != spot:                # 메뉴를 여닫은 뒤의 자리에서 길을 다시 찾는다
            note, (key, route) = lead + note, self._find_route(self._went)
            if route is None:
                return note + self._no_route(self._went)
        gang = self._fight_bikers(self._went)
        if gang:
            return note + gang
        start = self._position()
        trip = Trip(key, *route)
        self._walk_trip(trip)
        if trip.refusal:
            return trip.refusal
        end = self._position()
        done = "arrived" if not trip.path else "stopped before the end"
        return (f"{note}go_to {key}: {done} ({', '.join(trip.log)}). Position ({start[2]},{start[3]}) -> ({end[2]},{end[3]})"
                + (" [map changed]" if end[:2] != start[:2] else ""))

    # ---- go_to: 떠나기 전에 ----
    def _go_to_errands(self, target: str) -> tuple[str, str]:
        """걷기 전에 먼저 할 일 (가르치기, 장보기, 날아가기, 회복, 줍기). (한 일, 목표): 한 일이 있으면 그걸로 끝"""
        if "tree" in target.lower():
            st = self.mem.state()
            if not st.in_battle and self._cut_to_teach(st):
                # 피드백(game4): 풀베기를 아무도 모르는데 'go_to small tree' + A 만 반복 (공략의 'learn 도구' 안내 무시).
                # 나무 앞에선 CUT 이 있어야 하니 먼저 가방에서 가르친다
                return "Nobody knows CUT yet, so CUT was taught first: " + self.do_teach_cut("BEST"), target
            target = self._planned_tree(target)
        target = self._viewer_center(target)
        shop = self._league_shop_first(target)
        if shop:
            return shop, target
        hm, taught = self._teach_pending()
        if taught:
            return taught, target
        flown = self._go_to_by_air(target, hm)
        if flown:
            return flown, target
        try:
            patch = (self._use_stone(self.mem.state()) if entry_plan.WANT else "") or self._field_patch_up(self.mem.state())
        except (ValueError, AttributeError, IndexError):
            patch = ""
        if patch:
            return patch, target
        try:
            detour = self._item_detour(target)
        except Exception:
            detour = ""
        if detour:
            return detour, target
        self._battle_heals = 0   # 배틀 밖에서 걸으면 다음 배틀의 회복약 횟수를 새로 센다
        self._bag_failed, self._bag_fails = set(), {}
        return "", self._guide_exit(target)

    def _lead_for(self, dest: str) -> str:
        """걷기 직전, 정말로 갈 곳에 맞는 포켓몬을 맨 앞에 세운다.
        피드백(game1/2/4): 독수 앞에서 'switch VENUSAUR' (배틀 밖이라 에러) 반복, game2 는 독수에게 짐. 훈련용으로 약한
        포켓몬을 맨 앞에 세운 채 관장에게 가면 첫 턴을 교체에 쓰고 센 포켓몬이 공짜로 맞는다.
        피드백(game1, 칸나 방): 'go_to PokeMart' 를 공략대로 칸나 방으로 보내면서 선두는 모델이 말한 이름 (상점) 으로 골라
        키우는 중인 LAPRAS Lv37 이 앞에 섬 -> 바뀐 목적지로 고르고, 사천왕 방 안에서는 어디로 가든 가장 센 포켓몬"""
        from .bossbook import LEAGUE_TYPES
        try:
            now = self.mem.state()
            boss = (any(b in dest.lower() for b in self.BOSSES) or now.map_name in LEAGUE_TYPES
                    or self._rival_near(now) or self._vr_strong_lead(now))
            for _ in range(2 if boss else 1):
                fails = self.__dict__.get("_lead_fails", 0)
                lead = self._ensure_trainee_lead(strongest=boss, toward=dest)
                if lead or self.__dict__.get("_lead_fails", 0) == fails:
                    return lead                             # 바꿨거나 바꿀 필요가 없다. 실패했으면 한 번 더
        except Exception:
            pass
        return ""

    @staticmethod
    def _rival_near(st) -> bool:
        """피드백(game1): 실프 7층은 워프에서 세 걸음이면 (2,4)/(2,5) 에서 라이벌이 말을 건다 (pret SilphCo_7F coord_events).
        훈련용 약한 포켓몬 (GASTLY Lv21) 이 맨 앞이면 첫 턴을 교체에 쓰고, 들어온 VENUSAUR 가 한 대를 공짜로 맞는다"""
        from .guide import current
        stage = current(st)[1]
        return st.map_name == "SilphCo_7F" and stage is not None and stage.key == "silph"

    def _go_to_by_air(self, target: str, hm: str) -> str:
        """날아갈 수 있으면 날아간다. hm = 아직 못 가르친 HM. 못 날면 ''"""
        from . import guide
        if hm == "FLY":
            # 피드백(game1 STUCK, Route16): FLY 를 두 번 못 가르침 -> 걸어서 간다
            guide.FLY_GAVE_UP = True
        try:
            flown = self._fly_for(target, self.mem.state())
        except (ValueError, AttributeError, IndexError, KeyError, StopIteration):
            flown = ""
        if flown:
            return flown
        try:
            if self._fly_ready(target, self.mem.state()) and self._find_route(target)[1] is None:
                # 피드백(game1 STUCK): 날아갈 마을인데 날지도 걷지도 못한 채 반복 -> 세 번이면 걸어가는 길로
                n = self.__dict__.setdefault("_fly_skips", {})
                n[target] = n.get(target, 0) + 1
                if n[target] >= 3:
                    guide.FLY_GAVE_UP = True
        except Exception:
            pass
        return ""

    def _go_to_from_here(self, target: str, here: str) -> str:
        """지금 있는 맵이라서 따로 해야 하는 일: 사파리 입장, 아지트 엘리베이터, 이미 그 맵일 때"""
        if here == "FuchsiaCity_SafariZone_Entrance" and "safari" in target.lower():
            return self._enter_safari()
        if here == "RocketHideout_Elevator" and not getattr(self, "_riding", False):
            # 피드백(4게임 모두): 패널에서 A 뒤 층 메뉴를 못 다뤄 'go_to EXIT' -> 다시 패널 반복. 타기/내리기를 대신 한다
            from .guide import _key, current
            st = self.mem.state()
            try:
                stage = current(st)[1]
            except Exception:
                stage = None
            # 비주기 전(hideout 단계)에만: 그 뒤엔 B4F 가 아니라 위층으로 나가야 한다
            if _key(st, "LIFT KEY") and (stage is None or stage.key in ("hideout", "tower")):
                return self._ride_hideout_elevator()
        if plain(target) and plain(target) == plain(here):
            # 피드백(game2/3/4): 체육관 안에서 'go_to VermilionCity_Gym' -> 이름이 비슷한 출구 VermilionCity 로 나감
            # -> 다시 들어옴 반복. 이미 그 맵이면 공략의 RIGHT NOW 목표로 간다
            guided = self._guided_now()
            if guided and plain(guided) != plain(here):
                return f"(you are already in {here}, so went to {guided} as the plan says) " + self.go_and_act(guided)
            raise ValueError(f"you are already in {here}. Pick a target from the Nearby list.")
        return ""

    # ---- go_to: 길 찾기 ----
    def _go_to_route(self, target: str) -> tuple:
        """(목표, 경로 이름, 경로 또는 None, 앞에 붙일 말). 지도에 없는 이름이면 공략이 말하는 목표로 바꿔 본다"""
        key, route = self._find_route(target)
        if route is not None:
            return target, key, route, ""
        # 피드백(game2 STUCK): 공략은 'go_to person at x=13, y=11 (the scientist...)' 인데 모델이 'go_to scientist'
        # -> 목록 이름은 'person' 이라 no route 40번. 공략 문장에 그 낱말이 나오면 바로 앞의 go_to 목표로 간다
        alias = self._guide_alias(target)
        if not alias:
            # 피드백(game1 STUCK): 'go_to EXIT' / 'go_to PokeMart' 가 없는 목표라 40번 반복. 목표가 지도에 없으면
            # 공략의 RIGHT NOW 가 짚은 (경로가 있는) 목표로 간다
            try:
                from .guide import goal_text
                now = next((ln for ln in goal_text(self.mem.state()).splitlines() if ln.startswith("RIGHT NOW")), "")
            except Exception:
                now = ""
            alias = self._guide_target(now) if now else ""
        if not alias:
            return target, key, None, ""
        return (alias, *self._find_route(alias), f"('{target}' is not on this map, so went to {alias} as the plan says) ")

    def _no_route(self, target: str) -> str:
        """길이 없을 때의 답: 어떤 목표가 있는지, 먼저 어디로 나가야 하는지"""
        routes = getattr(self.mem, "routes", {}) or {}
        names = ", ".join(sorted(routes)[:12])
        # 피드백: 체육관 안에서 'go_to PokemonCenter' 40번. 다른 맵에 있는 곳이면 먼저 이 건물을 나가야 한다
        exits = sorted({k for k, (kind, _) in routes.items() if kind == "exit" and " at x=" not in k})
        hint = (f" '{target}' is not on this map: first leave through an exit (go_to {exits[0]}), then try "
                f"again from there." if exits else "")
        # 피드백(game3): 지도 계산으로는 갈 수 있는 B1F 엘리베이터에 'no route'. 그 출구가 목록에서 어떻게 보이는지
        # 앞부분에 남긴다 (피드백 표는 앞 100자만 보임)
        seen = ""
        try:
            dest = target.split(" at x=")[0].strip().lower()
            line = next((n for n in self.mem.state().nearby if f"-> {dest}" in n.lower()), None)
            seen = (f" [exit seen: {line.rsplit(';', 1)[-1].strip()[:60]} | {line[:40]}]" if line
                    else " [exit not in Nearby]")
        except Exception:
            pass
        return f"go_to: no route{seen} to '{target}' from here.{hint} Known targets: {names or 'none'}"

    # ---- go_to: 걷기 ----
    FIELD_LOCKED = 0x03000F9C        # pret script.c sLockFieldControls: 문, 계단, 배틀 시작 연출, 대사 중이면 1

    def _step_in(self, start: tuple) -> None:
        """걸음을 마친 칸에서 시작된 일 (문 열고 들어가기, 계단, 풀숲의 배틀) 이 다음 화면으로 넘어갈 때까지 기다린다.
        두 걸음쯤 걸리는데, 그 전에 보면 다음 판단이 들어가기 전 맵이나 배틀 전 풀숲을 보고 이뤄진다"""
        for _ in range(15):
            if not self.mem.u8(self.FIELD_LOCKED) or self._position()[:2] != start[:2] or self._in_battle():
                return
            self.bridge.wait(12)

    def _walk_trip(self, trip: Trip) -> None:
        start = self._position()
        self._walk_all(trip)
        if trip.kind != "talk" and not trip.path and not trip.refusal:
            self._step_in(start)

    def _walk_all(self, trip: Trip) -> None:
        spin = self._spin_map()
        # 피드백(game3/4): 실프 5층 (10,20) 에서 몇 시간 멈춤 - 걸음이 0 이면 walked 가 안 늘어 같은 길을 끝없이 다시
        # 계산했다. 반복 횟수 자체에 한도를 둔다
        for _ in range(self.GO_TO_MAX_LOOPS):
            if not trip.path or trip.walked >= self.GO_TO_MAX_STEPS or not self._trip_step(trip, spin):
                return
        if trip.path and trip.walked < self.GO_TO_MAX_STEPS:
            trip.log.append("gave up (too many retries)")

    def _replan(self, trip: Trip) -> bool:
        """지금 자리에서 같은 목표까지 다시. 길이 없으면 False"""
        route = self._find_route(trip.key)[1]
        if route is None:
            return False
        trip.kind, trip.path = route
        return True

    def _trip_step(self, trip: Trip, spin: bool) -> bool:
        """같은 방향으로 이어진 만큼 걷는다. 계속 갈 수 있으면 True"""
        d, n = trip.path[0], 1
        while n < len(trip.path) and trip.path[n] == d and not spin:
            n += 1
        if trip.kind == "talk" and n == len(trip.path):
            return self._trip_talk(trip, d, n)
        if d.startswith("SURF_"):
            # 땅 -> 물: 물을 바라보고 A -> 'Would you like to SURF?' YES (pret EventScript_UseSurf). 올라타면 한 칸 이동
            trip.log.append(self._start_surf(d[5:]))
            return bool(getattr(self.mem, "surfing", False)) and self._replan(trip)
        n = min(n, 15)
        before = self._position()
        out, moved = self._trip_walk(trip, d, n)
        if "map changed" in out or "battle started" in out:
            trip.path = []
            trip.log.append(out.split("stopped: ")[1].split(".")[0])
            return False
        if spin and moved:
            # 화살표 바닥: 한 걸음마다 미끄러진 곳에서 길을 다시 구한다 (예상과 다르게 멈출 수 있음)
            return self._replan(trip)
        if "IGNORED" in out:
            return self._trip_ignored(trip, d)
        if moved < n:
            return self._trip_blocked(trip, d, before)
        if getattr(self.mem, "surfing", False) and self._position()[:2] == before[:2]:
            return self._replan(trip)                      # 물 위: 지나쳤을 수 있으니 지금 자리에서 다시
        trip.path = trip.path[moved:] if self._position()[:2] == before[:2] else []
        return True

    def _trip_walk(self, trip: Trip, d: str, n: int) -> tuple[str, int]:
        out = self.do_walk(d, n)
        moved = int(re.search(r"moved (\d+)/", out).group(1))
        trip.walked += moved
        trip.log.append(f"{d} {moved}")
        return out, moved

    def _trip_talk(self, trip: Trip, d: str, n: int) -> bool:
        """말 걸 상대까지 남은 n 걸음. 마지막 한 걸음 = 그쪽을 바라보고 A"""
        if n > 1:
            # 피드백(game2): 센터 간호사까지 'UP 3' 인데 마지막 바라보기만 하고 앞 두 칸을 안 걸어서,
            # go_to Nurse 한 번에 한 칸씩만 다가감 (같은 방향만 남으면 n-1 칸 걷고 바라본다)
            out, moved = self._trip_walk(trip, d, n - 1)
            if moved < n - 1:
                if "battle started" in out or "map changed" in out:
                    trip.path = []
                    return False
                trip.replans += 1                     # 트레이너 대사 등으로 0 칸: 몇 번만 다시 계산
                return trip.replans <= 3 and self._replan(trip)
        # 피드백(game2 STUCK, 12번도로 잠만보): 'Want to use the POKe FLUTE?' 창이 열린 채 다시 go_to -> DOWN 이 커서를 NO 로
        # 옮기고 A 로 거절, 을 반복. 이미 그쪽을 보고 있으면 방향키는 누르지 않는다
        if self._facing() != d:
            self.bridge.press(d, hold=6, wait=10)
        self.bridge.press("A", hold=6, wait=24)
        trip.log.append(f"faced {d} and pressed A")
        trip.path = []
        return False

    def _facing(self) -> str:
        try:
            return self.mem.player_facing() or ""
        except Exception:
            return ""

    def _wake_snorlax(self) -> str:
        """잠만보에게 말을 건 뒤 (pret Route12_EventScript_Snorlax): 피리 질문에 YES (기본 커서) -> 연주 -> 배틀"""
        if not self.mem.state().story.get("poke_flute"):
            return ""
        for _ in range(40):
            if self._in_battle():
                return " Answered YES and played the POKE FLUTE: SNORLAX woke up and the BATTLE started, use fight."
            self.bridge.press("A", hold=6, wait=50)
        return " Pressed A through the text."

    def _battle_stops(self, trip: Trip) -> bool:
        """말을 건 트레이너와 배틀이 시작됐으면 여기서 걷기를 끝낸다 (배틀에서 A 는 '첫 번째 기술로 공격' 이다)"""
        if not self._in_battle():
            return False
        trip.path = []
        trip.log.append("battle started")
        return True

    def _trip_ignored(self, trip: Trip, d: str) -> bool:
        """입력이 무시됐다. 피드백: 달맞이산 B2F 에서 같은 go_to 가 'text box is open' 으로 40번 멈춤. B 로 안 닫히면 A 로도
        넘겨 보고, 그래도 그 칸에 못 들어가면 '지도엔 비었지만 못 가는 칸'으로 기억하고 다른 길을 찾는다"""
        for _ in range(2):
            if self._battle_stops(trip):
                return False
            self.bridge.press("A", hold=6, wait=24)
        out = self.do_walk(d, 1)
        if self._battle_stops(trip):
            return False
        if "moved 1/" in out:
            trip.walked += 1
            trip.log.append(f"pressed A, {d} 1")
            return self._replan(trip)
        # 피드백(game1): 노랑시티 (33,31) 에서 실프 문 (33,30) 으로 UP 이 3번 무시됨 (계단 도착 칸에서도 같은 일).
        # 한 칸 물러났다가 다시 들어가 본다
        back = OPPOSITE[d]
        if "moved 1/" in self.do_walk(back, 1):
            out = self.do_walk(d, 2)
            if "map changed" in out or "moved 2/" in out:
                trip.log.append(f"stepped {back} and back, {d}")
                if "map changed" in out:
                    trip.path = []
                    return False
                return self._replan(trip)
        if self._battle_stops(trip):
            return False
        st = self.mem.state()
        try:
            ow = getattr(self.mem, "overworld_cb2", None)
            trip.log.append(f"dbg facing={self.mem.player_facing() or '?'} field="
                            f"{'?' if not isinstance(ow, int) else int(self.mem.u32(G_MAIN_CB2) == ow)}")
        except Exception:
            pass
        if not st.in_battle:
            self._avoid_tile(st, d)
        trip.replans += 1
        if trip.replans <= 3 and self._replan(trip):
            return True
        trip.refusal = (f"go_to {trip.key}: the tile {d} of you looks open but you cannot step on it (no text box "
                        f"closed with A/B). Pick a DIFFERENT exit or target from Nearby. ({', '.join(trip.log)})")
        return False

    def _trip_blocked(self, trip: Trip, d: str, before: tuple) -> bool:
        """걷다가 막힘 (움직이는 사람 등) -> 다시 계산"""
        if self._battle_stops(trip):
            return False
        trip.replans += 1
        if trip.replans > 3:
            return False
        st = self.mem.state()
        if not st.in_battle and self._position()[:2] == before[:2]:
            # 피드백(game1/2/4): 9번도로 (11,10) 아래 턱 (11,11) 에서 'DOWN 0' 만 반복 (지도엔 넘을 수 있는 턱인데
            # 게임은 안 넘어감). 같은 길로 다시 계산하지 않게 막힌 칸을 잠깐 피하고 다른 길을 찾는다
            self._avoid_tile(st, d)
            if trip.replans > 1:
                # 피드백(game4): 13번도로 다리에서 돌아다니는 트레이너 옆 'UP 0' 을 1초 안에 네 번 -> 비킬 때까지 잠깐 기다린다
                self.bridge.press("B", hold=2, wait=48)
        return self._replan(trip)

    def _avoid_tile(self, st, d: str) -> None:
        """d 쪽 칸을 잠깐만 피한다 (BAD_TILE_SECONDS). 피드백: 트레이너가 말을 걸어 입력이 막힌 칸까지 영구히 '못 가는 칸'
        으로 기억해서, 달맞이산 B2F 의 좁은 통로가 막혀 (5,10) 사다리가 '길 없음'이 됨"""
        bad = getattr(self.mem, "bad_tiles", None)
        if isinstance(bad, dict):
            dx, dy = STEP[d]
            bad.setdefault((st.map_group, st.map_num), {})[(st.x + dx, st.y + dy)] = time.time() + self.BAD_TILE_SECONDS
