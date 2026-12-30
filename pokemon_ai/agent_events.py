"""Agent 의 맵 이벤트: PC 맡기기/전설 조우/포켓몬 저택/퀴즈 (agent.py 에서 나눔: 동작은 그대로)."""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403
from .rom import R
from .agent_common import _where, _version  # noqa: F401


class EventsMixin:

    # ---- 포켓몬센터 PC: 서핑 포켓몬을 박스에서 꺼낸다 (사용자 승인) ------------------------------------------------
    # 피드백(game3): 파티 6마리 중 SURF 를 배울 포켓몬이 없어 무인발전소/홍련섬에 못 감. 실프 7층 LAPRAS 는 파티가
    # 꽉 차 PC 로 갔다. pret: pc.inc (booted up -> Which PC? -> someone's PC -> Storage opened), pss_menu.c
    # (WITHDRAW, DEPOSIT, MOVE, ITEMS, SEE YA; 처음 커서 = 지난번 고른 것), pss_data.c (맡기기: 파티 칸 0 부터 DOWN,
    # 메뉴 첫 줄 STORE / 꺼내기: 박스 칸 0 부터 6열, 메뉴 첫 줄 WITHDRAW, 제목에서 LEFT/RIGHT = 박스 넘김, DOWN = 칸 2),
    # pss_tasks.c (B -> 'Continue Box operations?' YES/NO, B = 나가기)
    PC_SPOT = (11, 2)            # LAYOUT_POKEMON_CENTER_1F: PC (11,1) (MB_PC 0x83) 바로 아래에서 위를 보고 A
    if R.name == "emerald":
        PC_SPOT = (10, 2)        # pret 의 map.bin: 에메랄드의 센터는 PC 가 (10,1) 로 한 칸 왼쪽이다

    def _needs_surfer(self, st) -> bool:
        if not st.party or st.in_battle:
            return False
        # HM03 이 가방에 있는지는 보지 않는다 (피드백: game3 이 센터에서 PC 를 한 번도 안 쓰고 간호사만 반복 -
        # 조용히 건너뛸 조건을 줄이고, 꺼낸 뒤 가르치기가 안 되면 그 이유를 결과로 남긴다)
        return not any(m.species_id in self.SURF_SPECIES or any(mv.id == self.SURF_ID for mv in m.moves)
                       for m in st.party)

    def _surfer_first(self, st) -> bool:
        """센터의 PC 를 서핑 포켓몬에게 먼저 쓸지. 추천 엔트리를 모으는 판은 라프라스를 받기 전에도 박스를 쓴다"""
        from .guide import _s
        return self._needs_surfer(st) and not (entry_plan.WANT and not _s(st, "lapras"))

    PC_RETRY_AFTER = 1200   # 3번 실패 뒤 20분 지나면 다시 시도

    LEGENDS = (145, 144, 146, 150)    # ZAPDOS, ARTICUNO, MOLTRES, MEWTWO

    def _boxed_legend(self, st):
        """(박스, 칸, 종 번호) = 박스에 있고 파티에 없는 전설 포켓몬, 없으면 None. 박스의 포켓몬 수도 함께"""
        if sevii.town(st.map_name):
            return None, 0                             # 심부름 동안 PC 보관이 꺼져 있다 (FLAG_SYS_PC_STORAGE_DISABLED)
        _cur, mons = self.mem.read_boxes()
        have = {m.species_id for m in st.party}
        viewer = self.__dict__.get("_viewer")
        entry_plan.BOXED = {sp for _b, _i, sp in mons}
        team = {entry_plan.line_of(sp) for sp in have}
        # 추천 엔트리 (3회차): 파티가 꽉 차 박스로 간 포켓몬도 전설처럼 꺼낸다
        want = [*(() if entry_plan.WANT else self.LEGENDS), *(sp for f in entry_plan.WANT if f not in team for sp in entry_plan.LINES[f]),
                *(sp for f in [entry_plan.flyer(st)] if f and not have & set(entry_plan.LINES[f]) for sp in entry_plan.LINES[f])]
        return next(((b, i, sp) for w in want for b, i, sp in mons if sp == w and sp not in have
                     and not (viewer and viewer.benched(sp))), None), len(mons)

    def _legend_watch(self, st) -> None:
        """10분마다 박스를 보고, 전설 포켓몬이 기다리면 공략이 다음 마을의 센터에 들르게 한다"""
        from . import guide
        now = time.time()
        if st.in_battle or not st.party or now < max(getattr(self, "_legend_watch_at", 0),
                                                     getattr(self, "_legend_quiet_until", 0)):
            return
        self._legend_watch_at = now + 600
        try:
            # 서핑 포켓몬이 없으면 센터의 PC 는 그쪽을 먼저 꺼낸다 (_pc_hook)
            room = not self._surfer_first(st) and (len(st.party) < 6 or self._deposit_slot(st) is not None)
            pick = self._boxed_legend(st)[0] if room else None
            guide.PC_WAITING = self.mem.species_name(pick[2]) if pick else ""
        except Exception:
            guide.PC_WAITING = ""

    def _legend_hook(self, st) -> str:
        """사용자 피드백: game3 이 썬더를 잡았는데 파티가 꽉 차 PC 로 가서 엔트리에 없음 (Lv50 이 놀고 있음).
        센터 안에서 PC 박스에 전설 포켓몬이 있고 파티에 없으면 가장 약한 포켓몬과 바꾼다. 없으면 10분 동안 다시 안 본다"""
        from . import guide
        guide.PC_WAITING = ""                      # 아래에서 꺼내거나, 못 꺼내면 다시 넣는다
        if time.time() < getattr(self, "_legend_quiet_until", 0):
            return ""
        if len(st.party) >= 6 and self._deposit_slot(st) is None:
            return ""
        try:
            pick, count = self._boxed_legend(st)
        except Exception as e:
            self._legend_quiet_until = time.time() + 600
            self._pc_note = f"could not read the boxes ({type(e).__name__})"
            return ""
        if pick is None:
            self._legend_quiet_until = time.time() + 600
            self._pc_note = f"no legendary Pokemon waiting ({count} in the boxes)"
            return ""
        name = self.mem.species_name(pick[2])
        flyer = R.name == "emerald" and not entry_plan.line_of(pick[2])
        planned = flyer or entry_plan.line_of(pick[2]) and pick[2] not in self.LEGENDS
        out = self.do_pc_swap(pick, teach=False) if planned else self.do_pc_swap(pick)
        if any(m.species_id == pick[2] for m in self.mem.state().party):
            self._legend_fails, self._pc_note = 0, f"took {name} out"
            why = "it will carry the team with FLY" if flyer else "it is on the wanted team" if entry_plan.line_of(pick[2]) else "it is much stronger than the others"
            return f"(Took {name} out of the PC box into the party: {why}.) " + out
        self._legend_fails = getattr(self, "_legend_fails", 0) + 1
        self._pc_note = f"{name} is in box {pick[0] + 1}, try {self._legend_fails} failed: {out.strip('() ')}"
        if self._legend_fails >= 2:
            # 피드백(game1): 썬더가 박스에 있는데 두 번 실패하면 다시 켤 때까지 안 꺼냈다 -> 10분 뒤 센터에서 다시
            self._legend_fails, self._legend_quiet_until = 0, time.time() + 600
        else:
            guide.PC_WAITING = name
        return f"(PC: tried to take {name} out of the box, but it did not work: {out.strip('() ')}) "

    def _pc_hook(self, st) -> str:
        """센터 안이고 파티에 서핑 포켓몬이 없으면 PC 에서 꺼낸다. 피드백(사용자): game3 이 센터에서 무한 반복 ->
        실패 이유를 행동 결과로 남기고 (피드백 표에 보임), 3번 실패하면 공략이 센터로 보내지 않게 한다"""
        from . import guide
        try:
            if guide.PC_GAVE_UP and time.time() - getattr(self, "_pc_gave_up_at", 0) > self.PC_RETRY_AFTER:
                guide.PC_GAVE_UP, self._pc_fails = False, 0          # 포기는 영원하지 않게: 시간이 지나면 다시 시도
            if (not getattr(st, "in_battle", True) and str(getattr(st, "map_name", "")).endswith("_PokemonCenter_1F")
                    and not self._surfer_first(st)):
                return self._legend_hook(st)
            if (getattr(st, "in_battle", True) or not str(getattr(st, "map_name", "")).endswith("_PokemonCenter_1F")
                    or not self._needs_surfer(st) or guide.PC_GAVE_UP or not guide._s(st, "lapras")):
                # 피드백(game1/game2): 아직 LAPRAS 를 안 받았는데 센터마다 PC 를 열어 행동을 버림 -> 받은 뒤에만
                return ""
            self._pc_fails = getattr(self, "_pc_fails", 0)
            try:
                cur, mons = self.mem.read_boxes()
            except Exception as e:
                cur, mons, why = 0, [], f"could not read the PC boxes ({type(e).__name__})"
            else:
                why = ""
            pick = next(((b, i, sp) for b, i, sp in mons if sp in self.SURF_SPECIES), None)
            if pick is None:
                why = why or (f"no Pokemon that can SURF is in the PC boxes ({len(mons)} Pokemon in the boxes, "
                              f"box {cur + 1} open)")
                out = ""
            else:
                out = self.do_pc_swap(pick)
                if any(m.species_id == pick[2] for m in self.mem.state().party):
                    self._pc_fails = 0
                    return out
                why = out.strip("() ") or "the PC menus did not go as expected"
            self._pc_fails += 1
            guide.PC_WHY = why
            if self._pc_fails >= 3:
                guide.PC_GAVE_UP, self._pc_gave_up_at = True, time.time()
                return f"(PC: {why}. Gave up on the PC after 3 tries; follow the plan.) "
            return f"(PC try {self._pc_fails}/3: {why}.) "
        except Exception as e:
            return f"(PC error: {type(e).__name__}: {e}) "

    def _deposit_slot(self, st):
        """맡길 포켓몬: HM 기술이 없고 가장 레벨이 낮은 포켓몬 (가장 센 포켓몬은 빼고). 같으면 뒤쪽"""
        top = max(m.level for m in st.party)
        if entry_plan.WANT:
            return self._deposit_unplanned(st)
        cands = [(m.level, -i, i) for i, m in enumerate(st.party)
                 if not any(mv.id in self.HM_MOVE_IDS for mv in m.moves) and m.level < top]
        return min(cands)[2] if cands else None

    def _deposit_unplanned(self, st):
        """추천 엔트리를 모으는 판: 목록에 없는 포켓몬만 맡긴다. 비전기술을 아는 포켓몬은 남은 포켓몬이 그 기술을 알거나
        배울 수 있을 때만 (그러면 _hm_to_teach 가 다시 가르친다)"""
        teach = {self.HMS[k][1]: v for k, v in self.TEACH_SPECIES.items() if k in self.HMS}
        out = []
        for i, m in enumerate(st.party):
            if entry_plan.line_of(m.species_id):
                continue
            rest = [o for k, o in enumerate(st.party) if k != i]
            hms = [mv.id for mv in m.moves if mv.id in self.HM_MOVE_IDS]
            if all(any(o.species_id in teach.get(h, ()) or any(mv.id == h for mv in o.moves) for o in rest) for h in hms):
                out.append((bool(hms), m.level, -i, i))
        return min(out)[3] if out else None

    def do_pc_swap(self, pick, drop: int | None = None, teach: bool = True) -> str:
        """pick 을 꺼낸다 (파티가 꽉 찼으면 한 마리 맡기고). pick=None 이면 drop 칸만 맡긴다 (시청자 부탁)"""
        st = self.mem.state()
        if sevii.town(st.map_name):
            return "(the PC storage does not work on the islands until the errand for Celio is done)"
        box, pos, species = pick or (0, 0, 0)
        name = self.mem.species_name(species) if pick else ""
        if pick is not None and len(st.party) >= 6:
            drop = self._deposit_slot(st)
            if drop is None:
                return "(no Pokemon can be left in the PC: every one knows an HM move)"
        why = self._walk_to_pc(st)
        if why:
            return why
        self._pc_press("UP", 12, 3)
        ow = self.mem.overworld_cb2 = self.mem.u32(G_MAIN_CB2)
        log = []
        if not self._storage_open(advance=True):
            self._escape_menus()
            return f"(tried the PC{f' to get {name}' if pick else ''}, but the storage menu did not open)"
        if drop is not None:
            dropped = st.party[drop]
            if not self._pc_deposit(drop, ow):
                self._escape_menus()
                return "(the PC did not open the box to leave a Pokemon)"
            log.append(f"put {dropped.species} Lv{dropped.level} in the PC box")
            _, mons = self.mem.read_boxes()
            box, pos = next(((b, i) for b, i, sp in mons if sp == species), (box, pos))
        if pick is None:
            for w in (90, 90, 30, 30):                    # 저장 메뉴 -> 'Which PC?' -> 끄기
                self._pc_press("B", w)
            self._escape_menus()
            gone = len(self.mem.state().party) < len(st.party)
            return f"(At the PC: {log[0]}.) " if gone else f"(PC: {dropped.species} is still in the party, will try again.) "
        if not self._storage_choose(0, ow):               # WITHDRAW
            self._escape_menus()
            return f"(PC: {', '.join(log) or 'nothing done'}; the box did not open to take out {name})"
        self._pc_withdraw(box, pos)
        after = self.mem.state()
        if not any(m.species_id == species for m in after.party):
            return f"(PC: {', '.join(log) or 'nothing done'}; {name} is not in the party yet, will try again.)"
        log.append(f"took {name} out of the box")
        out = f"(At the PC: {', '.join(log)}.) "
        if teach and not any(mv.id == self.SURF_ID for m in after.party for mv in m.moves):
            try:
                out += self.do_teach_hm("SURF", name)
            except Exception as e:
                out += f"Teach SURF with the learn tool next ({e})."
        return out

    def _pc_press(self, button: str, wait: int, hold: int = 6) -> None:
        self.bridge.press(button, hold=hold, wait=wait)

    def _walk_to_pc(self, st) -> str:
        """PC 앞 (11,2) 까지 걷는다. 센터 안 사람이 좌우로 걸어 다녀 길을 막으면 다시 길을 찾는다. 못 가면 그 이유"""
        for attempt in range(4):
            if tuple(self._position()[2:]) == self.PC_SPOT:
                break
            if attempt:
                st = self.mem.state()
            path = (getattr(self.mem, "reach", {}) or {}).get(self.PC_SPOT)
            if path is None:
                if attempt:
                    self.bridge.wait(60)
                    continue
                return f"(no path to the PC spot x=11, y=2 from x={st.x}, y={st.y})"
            for d, same in itertools.groupby(path):
                if "moved 0/" in str(self.do_walk(d, len(list(same)))):
                    break
        here = tuple(self._position()[2:])
        return "" if here == self.PC_SPOT else f"(walked toward the PC but stopped at {here})"

    def _storage_open(self, advance: bool = False) -> bool:
        """저장 메뉴가 떴나. advance 면 뜰 때까지 A: 'booted up the PC.' -> 'Which PC?' (SOMEONE'S PC) -> 'Accessed
        someone's PC.' -> 'Storage System opened.' 피드백(game4): 'try 2 failed: the storage menu did not open'. A 를 4번
        누르고 기다리는 식이라 글이 조금만 늦거나 빨라도 한 칸씩 밀렸다 -> 메뉴가 정말 떴는지 메모리로 본다"""
        for _ in range(40):
            row = self._storage_row()
            if row is not None and row >= 0:
                return True
            self._pc_press("A", 40) if advance and row is None else self.bridge.wait(20)
        return False

    def _storage_choose(self, want: int, ow: int) -> bool:
        """저장 메뉴의 줄 (0 꺼내기, 1 맡기기, ... 다섯 줄이 돈다) 을 커서를 읽으며 맞추고 고른다. True = 박스 화면이 열렸다"""
        for _ in range(8):
            if self._storage_row() == want:
                break
            self._pc_press("UP", 20)
        else:
            return False
        self._pc_press("A", 180)
        for _ in range(10):
            if self.mem.u32(G_MAIN_CB2) != ow:
                return True
            self.bridge.wait(30)
        return False

    def _leave_box(self) -> None:
        self._pc_press("B", 60)                           # 'Continue Box operations?'
        self._pc_press("B", 180)                          # NO -> 저장 메뉴로
        self._storage_open()                              # 화면이 다시 밝아져 메뉴가 뜰 때까지

    def _pc_deposit(self, slot: int, ow: int) -> bool:
        """파티의 slot 칸을 지금 박스에 맡기고 저장 메뉴로 돌아온다"""
        if not self._storage_choose(1, ow):               # DEPOSIT
            return False
        self.bridge.wait(60)
        for _ in range(slot):
            self._pc_press("DOWN", 14)
        self._pc_press("A", 40)                           # STORE / SUMMARY / MARK / RELEASE / CANCEL
        self._pc_press("A", 90)                           # STORE -> 'Deposit in which BOX?'
        self._pc_press("A", 150)                          # 지금 박스
        self._leave_box()
        return True

    def _pc_withdraw(self, box: int, pos: int) -> None:
        """열린 박스 화면에서 box 번 박스의 pos 칸을 꺼내고 PC 를 끈다"""
        press = self._pc_press
        self.bridge.wait(60)
        cur, _ = self.mem.read_boxes()
        start = 0
        if cur != box:
            press("UP", 20)                               # 칸 0 -> 박스 제목
            for _ in range(14):                           # 한 번에 한 박스씩 넘기고 메모리로 확인
                cur, _ = self.mem.read_boxes()
                if cur == box:
                    break
                press("RIGHT" if (box - cur) % 14 <= 7 else "LEFT", 70, 4)
            press("DOWN", 20)                             # 제목 -> 칸 2
            start = 2
        for _ in range(pos // 6):
            press("DOWN", 14)
        col = pos % 6 - start % 6
        for _ in range(abs(col)):
            press("RIGHT" if col > 0 else "LEFT", 14)
        press("A", 40)                                    # WITHDRAW / SUMMARY / MARK / RELEASE / CANCEL
        press("A", 150)                                   # WITHDRAW
        self._leave_box()
        press("B", 90)                                    # 저장 메뉴 -> 'Which PC?'
        press("B", 90)                                    # PC 끄기
        for _ in range(2):
            press("B", 30)
        self._escape_menus()

    def _mansion_statue_target(self, target: str) -> str:
        """피드백(game4): 저택 B1F 에서 공략은 '(24,29) 석상' 인데 가까운 (27,5) 만 눌러 켰다 껐다 30번.
        저택에서 다른 석상을 고르면 공략의 석상으로 바꿔 간다 (석상마다 하는 일이 달라 엉뚱한 것은 길을 다시 막는다)"""
        if "sign or machine at" not in target.lower():
            return target
        try:
            st = self.mem.state()
            if not (str(st.map_name).startswith("PokemonMansion") or st.map_name == "CinnabarIsland_Gym"):
                return target
            from .guide import goal_text
            now = next((ln for ln in goal_text(st).splitlines() if ln.startswith("RIGHT NOW")), "")
        except Exception:
            return target
        m = re.search(r"go_to (sign or machine at x=\d+, y=\d+)", now)
        if m and m.group(1).lower() != target.strip().lower():
            return m.group(1)
        return target

    def _refuse_bill(self, st) -> str:
        """피드백(game1): 강연을 이기고 나오자 이수재를 따라 1의섬으로 감. 2의섬/3의섬 심부름을 끝내야 돌아올 수 있다.
        B 는 글을 넘기고 YES/NO 에는 NO 로 답한다 (pret menu.c Task_YesNoMenu_HandleInput)"""
        if st.in_battle or not (getattr(st, "puzzle", None) or {}).get("bill_asks"):
            return ""
        asks = lambda: (self.mem.state().puzzle or {}).get("bill_asks")
        for _ in range(40):
            self.bridge.press("B", hold=6, wait=60)
            if not asks():
                self.bridge.wait(240)                       # 이수재가 센터로 돌아간다
                return "(Bill asked you to sail to One Island: answered NO, that trip is not needed.) "
        return ""

    # ---- 1~3의섬 심부름 (sevii.py) ----
    def _press_until(self, button: str, done, times: int) -> bool:
        for _ in range(times):
            if done():
                return True
            self.bridge.press(button, hold=6, wait=60)
        return bool(done())

    def _hall_of_fame(self, st) -> str:
        """피드백(3회차 game3 STUCK): 챔피언을 이기고 전당에 들어왔는데 오박사의 글이 열린 채로 go_to 와 learn 만 40번 -> 클리어가
        기록되지 않았다. 이 방은 처음부터 끝까지 저절로 흐르는 장면이니 (pret PokemonLeague_HallOfFame) 클리어가 될 때까지 B 로 넘긴다.
        호연도 같다: 윤진을 이기면 라이벌과 털보박사가 들어오고, 윤진이 전당으로 데려간다 (pret EverGrandeCity_HallOfFame)"""
        if not st.map_name.endswith("_HallOfFame") or st.game_clear:
            return ""
        done = self._press_until("B", lambda: self.mem.state().game_clear, 90)
        who = "Wallace" if R.name == "emerald" else "Professor Oak"
        return f"(Read {who}'s text: the Hall of Fame!) " if done else f"(Still reading {who}'s text.) "

    def _island_scene(self, st) -> str:
        """피드백(game3 STUCK): 2의섬 게임코너에서 들어가자마자 시작되는 긴 대화를 A 한 번씩 12턴. 저절로 시작되는 장면은
        끝날 때까지 B 로 넘긴다 (이 장면들에는 YES/NO 가 없다). 장면이 안 끝나면 두 번까지만 하고 모델에게 맡긴다"""
        p = getattr(st, "puzzle", None) or {}
        if st.in_battle or "gang" not in p:
            return ""
        pos = self._position()
        now = lambda k: (self.mem.state().puzzle or {}).get(k)
        if st.map_name == "ThreeIsland" and p["gang"] == 3 and pos[3] <= 27:
            return self._fight_bikers(sevii.GANG)          # 4연전 사이의 글: 다음 배틀까지
        if st.map_name == "OneIsland_PokemonCenter_1F" and p["celio"] == 0:
            key, done = "celio", lambda: now("celio") != 0
        elif st.map_name == "OneIsland_PokemonCenter_1F" and p["celio"] == 2 and pos[2] >= 12:
            key, done = "home", lambda: self._position()[:2] != pos[:2]
        elif st.map_name == "TwoIsland_JoyfulGameCorner" and p["corner"] in (0, 2):
            key, done = "corner", lambda: now("corner") != p["corner"]
        else:
            return ""
        tries = self.__dict__.setdefault("_scene_tries", {})
        tries[key, p.get(key)] = n = tries.get((key, p.get(key)), 0) + 1
        if n > 2:
            return ""
        return "(Read the whole scene.) " if self._press_until("B", done, 90) else "(Still reading the scene.) "

    def _storage_row(self) -> int | None:
        """포켓몬 보관 메뉴 (꺼내기/맡기기/...) 의 커서 줄. 아직 뜨는 중이면 -1, 메뉴가 없으면 None.
        pret pokemon_storage_system_menu.c Task_PCMainMenu: data[0] 상태 (2 = 입력을 받음), data[1] 고른 줄"""
        tasks = self.bridge.read(R.TASKS, 0x280)
        for i in range(0, 0x280, 0x28):
            if tasks[i + 4] and struct.unpack_from("<I", tasks, i)[0] & ~1 == R.TASK_PC_MENU:
                state, row = struct.unpack_from("<hh", tasks, i + 8)
                return row if state == 2 else -1
        return None

    def _menu_row(self) -> int | None:
        """스크립트의 고르기 메뉴 (multichoice) 가 열려 있으면 커서 줄, 아니면 None.
        pret: gTasks (0x28 바이트 x 16: func +0, isActive +4) 에 Task_MultichoiceMenu_HandleInput,
        menu.c sMenu (cursorPos +2)"""
        tasks = self.bridge.read(R.TASKS, 0x280)
        if not any(tasks[i + 4] and struct.unpack_from("<I", tasks, i)[0] & ~1 == R.TASK_MULTICHOICE for i in range(0, 0x280, 0x28)):
            return None
        return self.bridge.read(R.MENU + 2, 1)[0]

    def _fight_bikers(self, target: str) -> str:
        """3의섬 폭주족: (9,27) 을 밟으면 말다툼, (9,26) 을 밟으면 'WANNA MAKE SOMETHING OF IT?' YES/NO -> 4연전.
        보통 걷기는 글이 열리면 B 를 눌러 NO 가 된다 -> 마지막 두 걸음은 방향키와 A 만 쓴다. 걸 싸움이 없으면 ''"""
        if target.strip().lower() != sevii.GANG:
            return ""
        st = self.mem.state()
        gang = lambda: (self.mem.state().puzzle or {}).get("gang", 0)
        if st.map_name != "ThreeIsland" or st.in_battle or not 2 <= gang() < 4:
            return ""
        spot = (sevii.GANG_X, sevii.GANG_STOP_Y)
        if self._position()[3] > sevii.GANG_STOP_Y - 1 and tuple(self._position()[2:]) != spot:
            path = (getattr(self.mem, "reach", {}) or {}).get(spot)
            if path is None:
                return ""
            for d, run in itertools.groupby(path):
                self.do_walk(d, len(list(run)))
            if tuple(self._position()[2:]) != spot:
                return f"(walking to the biker gang, now at {tuple(self._position()[2:])}: go_to {sevii.GANG} again)"
        for _ in range(2):
            y = self._position()[3]
            for _turn in range(3):                         # 첫 번째는 돌아보기만 할 수 있다
                if 26 < y == self._position()[3]:
                    self.bridge.press("UP", hold=16, wait=30)
            self._press_until("A", lambda: self._in_battle() or gang() == 4
                              or self._position()[3] == 27 and gang() == 3, 40)
            if self._in_battle():
                return "Told the biker gang YES: the BATTLE started (4 in a row), use fight."
            self.bridge.wait(40)
        if gang() == 4:
            return "The biker gang is gone."
        self.do_walk("DOWN", 3)                            # 밟아야 시작하는 칸 위에 이미 서 있었다: 물러났다가 다시
        return f"(stepped back from the biker gang: go_to {sevii.GANG} again)"

    def _island_talk(self, target: str) -> str:
        """섬에서 말을 건 뒤: 배를 타고, 딸을 찾고, 운석을 전할 때까지 글을 넘긴다 (B 는 글만 넘기고 다시 말을 걸지 않는다)"""
        t = target.strip().lower()
        if t not in (sevii.SAILOR, sevii.LOSTELLE, sevii.FATHER):
            return ""
        st = self.mem.state()
        here, p = sevii.town(st.map_name), st.puzzle or {}
        if not here or st.in_battle or "gang" not in p:
            return ""
        var = lambda k: (self.mem.state().puzzle or {}).get(k)
        if st.map_name.endswith("_Harbor") and t == sevii.SAILOR:
            to = sevii.goal(p)
            if to == here:
                return ""
            row, seen = sevii.ferry_row(here, to, p), None
            for _ in range(40):                            # 'Where do you want to sail?' 가 다 나오고 메뉴가 뜰 때까지
                self.bridge.wait(20)
                seen = self._menu_row()
                if seen is not None:
                    break
            if seen is None:
                return " (the sailor's menu did not open: talk to him again)"
            for _ in range(8):
                if (seen := self._menu_row()) in (row, None):
                    break
                self.bridge.press("DOWN" if seen < row else "UP", hold=6, wait=16)
            if seen != row:
                self._press_until("B", lambda: self._menu_row() is None, 4)
                return " (could not pick the island in the sailor's menu: talk to him again)"
            self.bridge.press("A", hold=6, wait=60)
            sailed = self._press_until("B", lambda: self.mem.state().map_name != st.map_name, 40)
            self.bridge.wait(200 if sailed else 0)
            return f" Took the ferry to {to}." if sailed else f" (the ferry to {to} did not leave yet)"
        if st.map_name == "ThreeIsland_BerryForest" and t == sevii.LOSTELLE:
            if self._press_until("B", self._in_battle, 40):
                return " Lostelle needs help: a wild HYPNO attacks, the BATTLE started, use fight."
        if st.map_name == "TwoIsland_JoyfulGameCorner" and t == sevii.FATHER and p["corner"] == 3:
            if self._press_until("B", lambda: var("celio") == 2, 40):
                self._press_until("B", lambda: False, 12)
                return " Gave the METEORITE to Lostelle's father. Next: the ferry back to One Island."
        return ""

    def _cinnabar_quiz(self, target: str) -> str:
        """피드백(game3/4): 홍련 체육관에서 퀴즈 기계에 말을 건 뒤 규칙 글 5장 + YES/NO 를 못 넘김.
        pret CinnabarIsland_Gym: 규칙 msgbox 5장 -> 질문 MSGBOX_YESNO (커서 YES) -> 맞으면 문이 열리고 FLAG_CINNABAR_GYM_QUIZ_n,
        틀리면 트레이너 배틀 (그 뒤에도 문이 열림). 느린 글자 속도에서도 한 장이 다 나오게 기다린다"""
        st0 = self.mem.state()
        if st0.map_name != "CinnabarIsland_Gym" or st0.in_battle:
            return ""
        m = re.search(r"x=(\d+), y=(\d+)", target)
        if not m:
            return ""
        from .guide import CINNABAR_QUIZ
        x, y = int(m.group(1)), int(m.group(2))
        idx = next((i for i, ((qx, qy), _a) in enumerate(CINNABAR_QUIZ) if qy == y and x in (qx, qx + 1)), None)
        if idx is None:
            return ""
        ans = CINNABAR_QUIZ[idx][1]
        done = lambda: bool(((self.mem.state().puzzle or {}).get("quiz") or [False] * 6)[idx])
        if done():
            return ""
        self.bridge.wait(400)
        for _ in range(5):                                  # 규칙 글 5장
            self.bridge.press("A", hold=6, wait=400)
        if ans == "NO":
            self.bridge.press("DOWN", hold=4, wait=30)
        self.bridge.press("A", hold=6, wait=300)
        for _ in range(4):                                  # 'Correct! Go on through.' 등 닫기 (B 는 다시 말을 걸지 않음)
            st = self.mem.state()
            if st.in_battle or done():
                break
            self.bridge.press("B", hold=6, wait=150)
        st = self.mem.state()
        if st.in_battle:
            return f" Answered {ans} to quiz {idx + 1}: it was judged wrong, a trainer battle started (the door opens after it)."
        return (f" Answered {ans} to quiz {idx + 1}: the door opened." if done()
                else f" Tried to answer {ans} to quiz {idx + 1}, but the door did not open yet.")

    # (맵, 사람 좌표) -> 받으면 켜지는 story 플래그
    GIFT_MONS = {("SilphCo_7F", 0, 7): ("lapras", "LAPRAS"),
                 ("CeladonCity_Condominiums_RoofRoom", 7, 3): ("got_eevee", "EEVEE")}

    def _gift_mon_text(self, target: str) -> str:
        """선물 포켓몬: pret SilphCo_7F LaprasGuy 는 givemon 뒤 'Give a nickname?' YES/NO (기본 YES) 를 묻고 마지막에야
        FLAG_GOT_LAPRAS_FROM_SILPH 를 켠다. 피드백(game1): A 만 눌러 이름 짓는 화면에 들어가 (0,8) 에서 go_to 3번+.
        B 는 글을 넘기고 YES/NO 에는 NO 로 답한다. 이미 이름 화면이면 START (OK 로) -> A 로 기본 이름으로 끝낸다"""
        m = re.search(r"x=(\d+), y=(\d+)", target)
        xy = (int(m.group(1)), int(m.group(2))) if m else None
        if xy is None or not any(k[1:] == xy for k in self.GIFT_MONS):
            return ""
        st = self.mem.state()
        gift = self.GIFT_MONS.get((st.map_name, *xy))
        if not gift or st.story.get(gift[0]):
            return ""
        flag, name = gift
        got = lambda: bool(self.mem.state().story.get(flag))
        for i in range(14):
            if i == 8:
                self.bridge.press("START", hold=6, wait=30)   # 이름 화면: 커서를 OK 로
                self.bridge.press("A", hold=6, wait=90)
                continue
            self.bridge.wait(40)
            if got():
                break
            self.bridge.press("B", hold=6, wait=40)
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=30)
        if got():
            return f" Got {name} (answered NO to the nickname question); it is in your party or the PC."
        return f" Pressed B through the text, but {name} is not confirmed yet: press A on him again."

    def _mansion_switch_yes(self) -> str:
        """피드백(game3/4): 저택 석상 앞에서 go_to 만 반복 - A 한 번이면 'A secret switch! Press it?' YES/NO 가 뜨고,
        다음 go_to 의 방향키가 커서를 NO 로 옮겨 매번 '안 누름'. 글이 다 나오면 YES(기본 커서) 를 A 로 고르고,
        'Who wouldn't?' 는 B 로 닫는다 (A 를 또 누르면 석상에 다시 말을 걸어 스위치가 되돌아감)"""
        st0 = self.mem.state()
        if not str(st0.map_name).startswith("PokemonMansion") or st0.in_battle:
            return ""
        # 피드백(game4): game3 은 됐는데 game4 는 '안 바뀜' 반복 - 게임마다 글자 속도 설정이 달라, 느린 글은 120 프레임에
        # 다 안 나옴 -> A 는 글만 빨리 끝내고 뒤이은 B 가 YES/NO 에서 NO 를 고름. 느림 (8 프레임/글자) 기준으로 기다린다.
        # 스위치 깃발은 'Who wouldn't?' 를 닫은 뒤에 바뀐다 -> B 로 닫고 (A 는 석상에 다시 말을 걺) 바뀔 때까지 확인
        # 피드백(game4): 위 방법도 '안 바뀜' 반복 -> 대화가 어느 단계에 있든 통하게, A 를 한 번씩 누르고 깃발을 확인한다.
        # (글 넘기기 -> YES -> 'Who wouldn't?' 닫기 순서. 깃발이 바뀌는 즉시 멈춰 석상에 다시 말을 걸지 않는다)
        # 한 번 누를 때마다 확인하므로 길게 기다릴 까닭이 없다 (전에는 1000프레임 넘게 서 있었다): 글이 찍히는 동안의 A 는
        # 글만 재촉하고, YES/NO 창에서는 기본 커서인 YES, 깃발은 'Who wouldn't?' 를 닫는 순간 바뀐다 (pret pokemon_mansion.inc)
        before = bool((st0.puzzle or {}).get("switch"))
        after, presses = before, 0
        for presses in range(1, 46):
            self.bridge.press("A", hold=6, wait=34)
            after = bool((self.mem.state().puzzle or {}).get("switch"))
            if after != before:
                break
        self.bridge.press("B", hold=6, wait=60)
        return (f" Answered YES: the secret switch is now {'ON' if after else 'OFF'} (walls changed, A x{presses})."
                if after != before else f" Tried to answer YES (A x{presses}), but the switch did not change.")
