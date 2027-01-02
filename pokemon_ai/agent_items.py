"""Agent 의 가방/잡기/회복/도구 쓰기/사천왕 사이 회복/상점 (agent.py 에서 나눔: 동작은 그대로)."""

from __future__ import annotations

from . import thrift_emerald
from .agent_common import *  # noqa: F401,F403
from .rom import R
from .agent_common import _where, _version  # noqa: F401


class ItemsMixin:

    # pret item_menu.c (심볼표): 가방 화면의 callback2 와 gBagMenuState (pocket +6, itemsAbove[3] +8, cursorPos[3] +14)
    CB2_BAG, BAG_STATE = R.CB2_BAG, R.BAG_STATE

    def _bag_open(self) -> bool | None:
        """가방 화면이 떠 있는지 (못 읽으면 None)"""
        try:
            cb = self._cb2()
        except Exception:
            return None
        return cb == self.CB2_BAG if cb else None

    def _bag_at(self) -> tuple[int, int]:
        """(주머니 0~2, 그 주머니에서 커서가 있는 줄)"""
        where, size, cursor, scroll, pockets = R.BAG_LAYOUT
        raw = self.mem.r.read(self.BAG_STATE, 28)
        at = lambda k, n=2: int.from_bytes(raw[k:k + n], "little")
        pocket = at(where, size)
        return pocket, at(cursor + 2 * pocket) + at(scroll + 2 * pocket) if pocket < pockets else -1

    def _aim_bag(self, pocket: int, index: int) -> bool:
        """누른 버튼이 연출에 먹혔어도 주머니와 줄이 맞을 때까지 고친다. 끝내 안 맞으면 False"""
        for _ in range(8):
            here = self._bag_at()[0]
            if here == pocket:
                break
            # 에메랄드는 주머니가 미끄러져 바뀐 뒤에야 번호가 바뀐다 (item_menu.c Task_SwitchBagPocket)
            self.bridge.press("RIGHT" if here < pocket else "LEFT", hold=4, wait=16 if R.name == "firered" else 40)
        for _ in range(max(30, 2 * index + 10)):
            here, row = self._bag_at()
            if here != pocket or row == index:
                break
            self.bridge.press("DOWN" if row < index else "UP", hold=4, wait=8)
        return self._bag_at() == (pocket, index)

    def _open_battle_bag(self) -> bool:
        """배틀 메뉴에서 BAG 을 누르고 열릴 때까지 기다린다. False = 안 열렸다"""
        self._battle_menu_reset()
        self.bridge.press("RIGHT", hold=4, wait=8)       # BAG (오른쪽 위)
        self.bridge.press("A", hold=6, wait=60)
        for _ in range(8):
            if self._bag_open() is not False:
                return True
            self.bridge.wait(20)
        return self._bag_open() is not False

    def _open_bag_item(self, pocket: str, index: int, count: int) -> bool:
        """False = 볼을 고르지 못해 A 를 누르지 않았다 (배틀 메뉴에서 누르면 FIGHT 와 기술이 골라져 잡을 상대를 때린다)"""
        opened = self._open_battle_bag()
        if not opened and R.name == "emerald":           # 피드백 22:35 (game3, 윤진): 안 열린 가방의 옛 커서 (0, 8) 를 보고 눌렀다 -> 한 번 더 연다
            self._back_out()
            self.bridge.wait(90)
            opened = self._open_battle_bag()
        if not opened and (pocket == "Poke Balls" or R.name == "emerald"):
            self._bag_why = f"the bag did not open, screen {self._cb2():#x}, {self._ctrl_screen(0)}"
            if pocket == "Poke Balls":
                return False
            raise ValueError(f"{self._bag_why}; try again")
        if R.name == "emerald":                          # 주머니가 끝에서 돌아서 눌러 세는 것은 안 통한다: 읽으며 맞춘다
            if not self._aim_bag(self.BAG_POCKET_INDEX[pocket], index):
                self._bag_why = f"bag cursor at {self._bag_at()}, wanted {(self.BAG_POCKET_INDEX[pocket], index)}, {self._ctrl_screen(0)}"
                if pocket == "Poke Balls":
                    return False
                self._back_out()
                raise ValueError(f"the bag did not reach that item ({self._bag_why}); try again")
            self.bridge.press("A", hold=6, wait=20)
            self.bridge.press("A", hold=6, wait=40)
            self._bag_why = ""
            return True
        for _ in range(5):
            self.bridge.press("LEFT", hold=4, wait=10)
        for _ in range(self.BAG_POCKET_INDEX[pocket]):
            self.bridge.press("RIGHT", hold=4, wait=10)
        for _ in range(count + 1):
            self.bridge.press("UP", hold=4, wait=6)
        for _ in range(index):
            self.bridge.press("DOWN", hold=4, wait=6)
        if self._bag_open() and not self._aim_bag(self.BAG_POCKET_INDEX[pocket], index) and pocket == "Poke Balls":
            self._bag_why = f"bag cursor at {self._bag_at()}, wanted {(self.BAG_POCKET_INDEX[pocket], index)}"
            return False
        self.bridge.press("A", hold=6, wait=20)          # 도구 선택 -> USE / CANCEL
        self.bridge.press("A", hold=6, wait=40)          # USE
        self._bag_why = ""
        return True

    def _log_catch(self, foe, what: str) -> None:
        """보고서용: 추천 포켓몬을 만났을 때 무슨 일이 있었는지 (마지막 네 번)"""
        if foe is None or not entry_plan.WANT or entry_plan.line_of(foe.species_id) not in entry_plan.WANT:
            return
        log = self.__dict__.setdefault("_catch_log", [])
        log.append(f"{foe.species.title()}{foe.level} {foe.hp}/{foe.max_hp} {what}")
        del log[:-4]

    def _back_out(self) -> None:
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=20)

    def do_catch(self) -> str:
        from .advisor import BALLS
        st = self._settled()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            raise ValueError("catch works only in a WILD battle. Walk in tall grass or caves to meet wild Pokemon.")
        if st.battle_kind.startswith("trainer"):
            raise ValueError("you cannot catch a TRAINER's Pokemon: use fight")
        if self._ghost_marowak(st):
            return "Not catching: this ghost MAROWAK cannot be caught, it must be beaten. " + self.do_fight("BEST")
        legend = st.battle_enemy is not None and st.battle_enemy.species_id in LEGEND_FLAGS
        if legend and not getattr(self, "_legend_throwing", False):
            return "Legendary battle: " + self.do_fight("BEST")     # _legend_plan 이 깎을지 던질지 정한다
        planned = st.battle_enemy is not None and entry_plan.wants(st, st.battle_enemy.species_id)
        if entry_plan.WANT and not (legend or planned or self._want_catch(st)):
            return "Not catching: it is not on your wanted team, so the Poke Balls are saved. " + self.do_fight("BEST")
        if not (legend or planned) and getattr(self, "team", "") == "core" and len(st.party) >= self.TEAM_TARGET:
            return (f"Not catching: this game keeps {self.TEAM_TARGET} strong Pokemon only, so it fights for EXP instead. "
                    + self.do_fight("BEST"))
        swap = None if legend or planned else self._switch_plan(st, ("trainee",))
        if swap:
            return swap
        note = " (your party is full: it goes to the PC box)" if len(st.party) >= 6 else ""
        balls = st.bag.get("Poke Balls", [])
        usable = [(i, n, q) for i, (n, q) in enumerate(balls) if n in BALLS and q > 0]
        foe = st.battle_enemy
        if not usable:
            raise ValueError("you have no Poke Balls. Fight or run, then buy balls at a Poke Mart (buy tool).")
        if planned and foe.species_id == entry_plan.SNORLAX:     # 포획률 25: 좋은 볼부터, 마스터볼은 아낀다
            rank = ("ULTRA BALL", "GREAT BALL", "POKE BALL", "MASTER BALL")
            i, name, before = min(usable, key=lambda u: rank.index(u[1]) if u[1] in rank else 2)
        elif legend:
            rank = ("MASTER BALL", "ULTRA BALL", "GREAT BALL", "POKE BALL")
            i, name, before = min(usable, key=lambda u: rank.index(u[1]) if u[1] in rank else 9)
        else:                                            # 마스터볼은 아껴 둔다 (다른 볼이 있으면)
            i, name, before = next((u for u in usable if u[1] != "MASTER BALL"), usable[0])
        for attempt in range(2):
            # 피드백(game2): 배틀 시작 대사('Wild MEOWTH appeared!')가 남아 있을 때 던지면 메뉴 입력이 대사에 먹혀
            # 'NOT thrown'. 한 번 물러났다가 대사가 끝난 뒤 다시 시도한다
            self._open_bag_item("Poke Balls", i, len(balls))
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Poke Balls", []) if n == name), 0)
            if not (after.in_battle and left >= before):
                break
            self._back_out()
            if attempt == 0:
                self.bridge.wait(90)
        if after.in_battle and left >= before:
            why = getattr(self, "_bag_why", "") or f"no ball used, screen {self._menu_shown()}, {self._ctrl_screen(0)}"
            self._log_catch(foe, f"{name} NOT thrown ({why})")
            return (f"catch: the {name} was NOT thrown (the bag menu did not go as expected). Pressed B to go "
                    "back. Use fight or run_away instead, or try catch once more.")
        self._log_catch(foe, f"{name} thrown")
        return self._after_throw(st, foe, f"Threw a {name}{note}", left)

    def _after_throw(self, st, foe, threw: str, left: int) -> str:
        """볼을 던진 뒤: 잡혔는지 보고, 잡았으면 도감과 별명 질문을 넘긴다. st 는 던지기 전 상태"""
        hp = f" Its HP was {foe.hp}/{foe.max_hp}." if foe else ""
        # pret battle_scripts_2.s BattleScript_SuccessBallThrow: 'Gotcha' -> (새 종류면 도감 화면) -> '별명을 붙일까요?'
        # YES/NO. A 로 넘기면 이름 입력 화면이 열리므로 B 로 넘긴다 (B = 아니오). 실패하면 배틀 메뉴로 돌아오고, 그때
        # B 는 아무 일도 안 한다. 내 포켓몬이 쓰러지면 (야생 'Use next?' 에서 B = 도망) 멈춘다
        self.bridge.wait(240)
        before_ids = {m.species_id for m in st.party}
        for _ in range(12):
            s2 = self.mem.state()
            if not s2.in_battle:
                break
            if s2.battle_player and s2.battle_player.hp == 0:
                break
            self.bridge.press("B", hold=6, wait=45)
        s3 = self.mem.state()
        if foe and not s3.in_battle and (foe.species_id in {m.species_id for m in s3.party} - before_ids
                                         or len(s3.party) == len(st.party) == 6):
            if entry_plan.line_of(foe.species_id) or entry_plan.wants(st, foe.species_id):
                entry_plan.BOXED.add(foe.species_id)            # 파티가 꽉 찼으면 박스로 갔다: 곧바로 꺼내러 가게
                self._legend_watch_at = self._legend_quiet_until = 0
            if foe.species_id in LEGEND_FLAGS:
                self.caption("say", f"The legendary {foe.species} was CAUGHT!")
            return f"{threw}: {foe.species} was CAUGHT! ({left} balls left)"
        if s3.in_battle:
            return (f"{threw} ({left} left).{hp} It broke free: keep weakening it (fight) or throw "
                    "again (catch).")
        return f"{threw} ({left} left).{hp} The battle is over."

    def do_heal(self, item: str) -> str:
        from .advisor import HEAL_HP, CURES
        st = self._settled()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            patch = self._field_patch_up(st)
            if patch:
                return patch
            # 피드백(game2 STUCK): 아지트 B3F 에서 배틀 밖 'heal' 만 반복 -> 거절 대신 공략이 짚은 곳으로 간다
            guided = self._guided_now()
            if guided:
                return ("heal works only in battle (outside battle, the Nurse at a Pokemon Center heals for free), "
                        "so went on with the plan: " + self.go_and_act(guided))
            raise ValueError("heal works in battle. Outside battle, heal for free at a Pokemon Center (talk to the nurse).")
        drink = self.__dict__.pop("_drink_now", False)       # 약을 쓰기로 이미 정했다 (능력을 올리기 전, 앞을 내다본 답)
        if not drink and (self._looks_ahead(st) and st.battle_player and st.battle_player.hp > 0 or self._looks_pair(st)):
            return self.do_fight("BEST")         # 약을 쓸지 말지도 내다보고 고른다
        if self._saving(st):
            return "The potions are saved until the team is trained, so you fight: " + self.do_fight("BEST")
        revive = "" if drink else self._league_revive(st) or self._league_pp(st)
        if revive:
            return revive
        double = "double" in (getattr(st, "battle_kind", "") or "")
        if double and self._double_busy():
            return self._double_wait(st) or self._fight_double(st)
        st, seat = self._patient(st, self.__dict__.pop("_pair_seat", None))
        me = st.battle_player
        # 사천왕전의 약은 모의전처럼 반 아래로 떨어졌거나 다음 한 대에 쓰러질 때만 (방 다섯을 이 가방 하나로 이겨야 한다)
        if (not drink and self._league_three(st) and me is not None and me.hp >= me.max_hp * 0.6 and not me.status
                and not self._next_hit_kills(st)):
            self._skip_battle_heal = True
            return f"Your {me.species} still has {me.hp}/{me.max_hp} HP, so the potion is saved and you fight: " + self.do_fight("BEST")
        if me is not None and me.hp == 0 and any(m.hp > 0 for m in st.party):
            # 피드백(game2 STUCK): 라이벌전에서 ZAPDOS 가 쓰러진 채 'heal POTION' 6번 (기절한 포켓몬엔 못 씀)
            return "Your Pokemon fainted, so it cannot be healed now: " + self.do_switch("BEST")
        items = st.bag.get("Items", [])
        cures = {c for pair in CURES.values() for c in pair}
        healers = [(i, n, q) for i, (n, q) in enumerate(items) if (n in HEAL_HP or n in cures) and q > 0]
        if not healers:
            # 피드백(game1/2): 거절 메시지 뒤에도 heal/switch 만 반복 -> 그 턴은 바로 싸운다
            return "You have no healing items, so you fight this turn: " + self.do_fight("BEST")
        foe = st.battle_enemy
        if (me is not None and foe is not None and me.hp > 0 and foe.level * 3 <= me.level
                and not (me.status or "")):
            # 피드백(game2 STUCK): ZAPDOS Lv51 이 야생 MANKEY Lv3 앞에서 POTION 만 시도 -> 한 방이면 끝난다
            return (f"The foe {foe.species} is only Lv{foe.level}, so you attack instead of healing: "
                    + self.do_fight("BEST"))
        if me is not None and me.hp > 0:
            # 피드백(3회차 game3): 잠들지 않았는데 'heal AWAKENING' -> 파티 화면에서 효과가 없어 한 턴 동안 가방만 여닫았다
            fixes = CURES.get((me.status or "")[:3], ())
            wrong = {n for n in cures if n not in fixes}
            healers = [h for h in healers if h[1] not in wrong and (h[1] in fixes or me.hp < me.max_hp)]
            asked = next((n for n in wrong if plain(n) == plain(item)), "")
            if asked:
                item = "BEST"
            if not healers or asked and not fixes and me.hp > me.max_hp * 0.5:
                self._skip_battle_heal = True      # 피드백(에메랄드 game4): fight 가 다시 heal 을 불러 여덟 번 되돌았다
                return f"{asked or 'A healing item'} would do nothing now, so you fight this turn: " + self.do_fight("BEST")
        if not drink and me is not None and foe is not None and me.hp > 0 and not (me.status or "") and self._potion_wasted(st):
            self._skip_battle_heal = True          # 피드백 17:01 (game1, 은송전): 한 대에 91 을 맞는 하리뭉을 1 -> 51 로 고쳤다
            return (f"A potion would not save your {me.species} from {foe.species}'s next hit, so it is kept and you fight: "
                    + self.do_fight("BEST"))
        foe_key = (foe.species_id, foe.max_hp) if foe else None
        if foe_key in self.__dict__.get("_bag_failed", set()):
            return ("The bag did not open right twice against this foe, so you fight this turn: "
                    + self.do_fight("BEST"))
        last = getattr(self, "_last_heal", None)
        if not drink and me is not None and last == (foe_key, me.species_id, me.hp):
            # 피드백(game2 STUCK): 같은 HP 에서 'heal POTION' 6번 -> HP 가 그대로면 회복약이 안 들어간 것. 그 턴은 싸운다
            self._last_heal = None
            # 피드백(game3 STUCK, 목호 방): 여기서 부른 fight 가 _battle_heal 로 다시 heal 을 불러 가방만 열고 닫기를 6번.
            # 이 턴은 정말로 싸운다
            self._skip_battle_heal = True
            return "The last potion did not raise HP, so you fight this turn: " + self.do_fight("BEST")
        self._last_heal = (foe_key, me.species_id, me.hp) if me is not None else None
        if double and "move" in (self._ctrl_screen(0), self._ctrl_screen(2)):
            self.bridge.press("B", hold=6, wait=20)      # 기술 목록 -> 행동 메뉴 (2:2 의 _battle_menu_reset 은 B 를 안 누른다)
        return self._use_healer(st, self._pick_healer(healers, item, me), seat, foe_key)

    def _use_healer(self, st, healer: tuple, seat: int, foe_key) -> str:
        """배틀 가방에서 약을 골라 seat 자리 (0 = 첫 칸, 지금 싸우는 포켓몬) 에 쓰고, 정말 들어갔는지 본다"""
        i, name, before = healer
        me = st.battle_player
        hp0 = me.hp if me else 0
        self._open_bag_item("Items", i, len(st.bag.get("Items", [])))
        # 피드백(game3, 독수): 'heal BEST' 세 번에 SUPER POTION 이 하나도 안 줄고 전멸. 가방에서 연 파티 화면은 커서를 지난번
        # 자리에 남겨서 (keepCursorPos) 체력이 가득하거나 쓰러진 다른 포켓몬에게 씀 -> 첫 칸으로 맞춘 뒤 고른다
        self._party_open(wait=True)
        self._party_cursor_fix(seat)
        self.bridge.press("A", hold=6, wait=60)          # 파티 화면: 첫 칸 = 지금 싸우는 포켓몬
        # 피드백(game2 STUCK): FRLG 는 파티 화면을 닫고 '아이템 사용 연출' 뒤에야 HP/가방이 바뀐다
        #   (pret party_menu.c Task_DoUseItemAnim -> CB2_UseItem -> ItemUseCB_MedicineStep)
        #   -> 30프레임 만에 확인하면 '안 씀' 으로 보고 B 를 눌러 버렸다. 몇 번 더 기다리며 확인한다.
        # 피드백(game2 STUCK): 파티 칸으로 HP 를 읽었더니 'Used POTION (26 -> 89)' 인데 실제론 그대로. pret party_menu.c:
        # 배틀 중 파티 화면은 열릴 때만 배틀 순서 (UpdatePartyToBattleOrder), 닫히면 원래 순서라 다른 포켓몬 (ZAPDOS 89) 을
        # 읽음 -> 가방 개수와 배틀 중 포켓몬 HP 만 본다
        for _ in range(12):
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == name), 0)
            now = after.battle_partner if seat else after.battle_player
            hp1 = now.hp if now else hp0
            if left < before or hp1 > hp0:
                break
        if left >= before and hp1 <= hp0:
            # 진단: 어느 화면에서 멈췄는지 (gMain.callback2, pret 심볼로 찾아본다)
            try:
                scr = f" [screen {self._cb2():#x}]"
            except Exception:
                scr = ""
            self._back_out()
            fails = self.__dict__.setdefault("_bag_fails", {})
            fails[foe_key] = fails.get(foe_key, 0) + 1
            if fails[foe_key] >= 2:
                self.__dict__.setdefault("_bag_failed", set()).add(foe_key)
            return f"heal: {name} was NOT used (the bag menu did not go as expected){scr}. Pressed B to go back."
        who = me.species if me else "your Pokemon"
        self._real_move = name                    # 피드백 1/2 02:06: 기술 대신 약을 마신 턴이 기록에는 기술로 적혀 왜 졌는지 알 수 없었다
        return f"Used {name} on {who} (HP {hp0} -> {hp1}). Press A to read the text."

    @staticmethod
    def _pick_healer(healers: list, item: str, me) -> tuple:
        """healers = [(가방 칸, 이름, 개수)]. 이름을 적었으면 그것, BEST 면 상태이상 치료약 또는 체력을 가장 알맞게 채우는 약"""
        from .advisor import CURES, HEAL_HP
        named = next((h for h in healers if plain(h[1]) == plain(item)), None)
        if named:
            return named
        status = (me.status or "")[:3] if me else ""
        fix = [h for h in healers if status in CURES and h[1] in CURES[status]]
        pots = [h for h in healers if h[1] in HEAL_HP]
        if fix and (not me or me.hp / max(me.max_hp, 1) >= 0.3 or not pots):
            return fix[0]
        miss = (me.max_hp - me.hp) if me else 20
        return min(pots, key=lambda h: (HEAL_HP[h[1]] < miss, abs(HEAL_HP[h[1]] - miss))) if pots else healers[0]

    # 사용자 요청: 기력의조각/고급상처약 쓰는 법. 배틀 밖: START -> BAG -> Items -> 도구 -> USE (pret item_menu.c 필드 메뉴
    # USE / GIVE / TOSS / CANCEL) -> 파티 화면 (커서 첫 칸) -> 포켓몬 -> 연출 뒤 HP 가 바뀜 (party_menu.c ItemUseCB_Medicine)
    def do_use_item(self, item: str, slot: int, move_idx: int | None = None) -> str:
        st = self.mem.state()
        if st.in_battle:
            raise ValueError("use_item is for outside battle; in battle use heal")
        items = st.bag.get("Items", [])
        idx = next((i for i, (n, q) in enumerate(items) if n == item and q > 0), None)
        if idx is None:
            raise ValueError(f"no {item} in the bag")
        mon = st.party[slot]
        before = items[idx][1]
        hp0 = mon.hp
        press = self._tap
        self._open_start_menu(st, 2)                        # 가방
        if R.name == "emerald":
            if not self._aim_bag(self.BAG_POCKET_INDEX["Items"], idx):
                self._close_field_menus()
                return f"{item} was NOT used on {mon.species} (the bag menu did not go as expected)."
        else:
            for _ in range(3):
                press("LEFT", 12)                           # Items 주머니 (끝에서 돌지 않음)
            for _ in range(len(items) + 1):
                press("UP", 6)
            for _ in range(idx):
                press("DOWN", 8)
        press("A", 30)                                      # USE / GIVE / TOSS / CANCEL
        press("A", 150)                                     # USE -> 파티 화면
        press("LEFT", 12)                                   # 첫 칸
        for _ in range(slot):
            press("DOWN", 12)
        self._party_cursor_fix(slot)
        press("A", 60)
        if move_idx is not None:                            # ETHER: 'Restore which move?' (pret ShowMoveSelectWindow, 커서 0)
            for _ in range(move_idx):
                press("DOWN", 10)
            press("A", 60)
        left, hp1 = before, hp0
        for _ in range(17):
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == item), 0)
            if slot < len(after.party):
                hp1 = after.party[slot].hp
            if left < before or hp1 > hp0:
                break
            # 피드백(game3, 발전소): HP 53 -> 107 로 찼는데 'NOT used'. 배틀 밖에서는 파티 화면을 닫고 연출을 보여준 뒤 A/B 를
            # 기다렸다가 (pret pokemon_special_anim.c Task_UseItem_Normal case 12) 약을 쓴다. 안 누르고 기다리기만 해서
            # 기록에 남은 19번이 모두 실패로 나왔고, 같은 칸에 두 번이면 회복을 그만뒀다. B 는 연출을 넘기기만 한다
            press("B", 10)
        self._close_field_menus()
        if left < before or hp1 > hp0:
            self.__dict__.setdefault("_use_fails", {}).pop((item, slot), None)
            if move_idx is not None or "ELIXIR" in item:
                return f"Used {item} on {mon.species} (PP restored)."
            return f"Used {item} on {mon.species} (HP {hp0} -> {hp1})."
        fails = self.__dict__.setdefault("_use_fails", {})
        fails[(item, slot)] = fails.get((item, slot), 0) + 1
        return f"{item} was NOT used on {mon.species} (the bag menu did not go as expected)."

    def _use_stone(self, st) -> str:
        """추천 엔트리: 가방의 달의돌/불꽃의돌을 그 포켓몬에게 쓴다. 진화 화면에서는 B 가 막혀 있다 (_guard_evolution)"""
        bag = dict(st.bag.get("Items", []))
        fails = self.__dict__.setdefault("_use_fails", {})
        for i, m in enumerate(st.party):
            stone = entry_plan.stone_for(m)
            if (st.in_battle or not stone or not bag.get(stone)
                    or fails.get((stone, i), 0) >= 3):
                continue
            out = self.do_use_item(stone, i)
            if self._finish_evolution():
                self._close_field_menus()                       # 진화가 끝나면 가방 화면으로 돌아온다
            now = self.mem.state()
            if i < len(now.party) and now.party[i].species_id != m.species_id:
                return f"Used the {stone}: {m.species} evolved into {now.party[i].species}!"
            return out
        return ""

    def _close_field_menus(self) -> None:
        """'HP was restored' 글 (HP 막대가 다 찬 뒤 A/B 를 기다림) -> 가방 -> 시작 메뉴를 B 로 닫는다. A 는 가방에서 다시
        도구를 고를 수 있어 안 쓴다. 필드 화면이 보이면 시작 메뉴까지 닫고 끝"""
        ow = getattr(self.mem, "overworld_cb2", None)
        for _ in range(14):
            self._tap("B", 30)
            try:
                if isinstance(ow, int) and self.mem.u32(G_MAIN_CB2) == ow:
                    break
            except Exception:
                pass
        for _ in range(2):
            self._tap("B", 24)

    # 사용자 요청: 배틀 중 기력의조각은 포켓몬리그 (사천왕/챔피언 방) 에서만. 레벨 상위 두 마리 중 기절한 포켓몬이 있고,
    # 지금 싸우는 포켓몬이 HP 절반 이상 (한 턴 버틸 수 있음) 일 때 한 턴을 써서 살린다.
    # pret: 배틀 가방 -> Items -> 도구 -> USE -> 파티 화면 (배틀 순서: 싸우는 포켓몬이 첫 칸) -> 기절한 포켓몬
    LEAGUE_REVIVE_HP = 0.5
    # 피드백(3회차 game4, 칸나 방): 거북왕 Lv80 이 싸우는데 한 턴과 기력의조각을 잠만보 Lv38 에게 썼다. 이기는 건 제일 센 포켓몬이니
    # 그보다 LEAGUE_WEAK 넘게 낮은 포켓몬에게는 배틀 중에 안 쓰고, 방 사이에도 LEAGUE_KEEP 개씩은 센 포켓몬 몫으로 남긴다
    LEAGUE_WEAK, LEAGUE_KEEP = 15, 3

    @staticmethod
    def _saving(st) -> bool:
        """에메랄드: 기준 레벨 (entry_emerald.LEAGUE_FLOORS) 이 안 된 채로 이미 사천왕 방에 들어와 있다 -> 약과 조각을 쓰지 않고 싸운다.
        12/29 의 레벨로는 다 써도 한 번에 이길 확률이 0~10%. 져도 가방은 그대로라, 키운 뒤의 도전에 쓴다 (모의전, 클리어까지 게임3:
        지금 다 쓰면 6.4시간, 아끼면 4.4시간. 게임4: 15시간과 6시간)"""
        return R.name == "emerald" and in_league(getattr(st, "map_name", "")) and (bool(entry_plan.drill(st, "league")) or thrift_emerald.saving(st))

    @classmethod
    def _league_weak(cls, st, mon) -> bool:
        return mon.level < max(m.level for m in st.party) - cls.LEAGUE_WEAK

    def _league_revive(self, st, want: int | None = None) -> str:
        """쓰러진 포켓몬을 살린다. want = 살릴 파티 칸 (앞을 내다보고 고른 것: 레벨과 HP 를 다시 따지지 않는다)"""
        if not (getattr(st, "in_battle", False) and in_league(getattr(st, "map_name", ""))) or self._saving(st):
            return ""
        if "double" in (getattr(st, "battle_kind", "") or ""):
            return ""
        me = st.battle_player
        if me is None or me.hp == 0 or want is None and me.hp < me.max_hp * self.LEAGUE_REVIVE_HP:
            return ""
        items = st.bag.get("Items", [])
        revs = [(i, n, q) for i, (n, q) in enumerate(items) if n in ("MAX REVIVE", "REVIVE") and q > 0]
        if not revs or len(st.party) < 2:
            return ""
        # 에메랄드의 세 마리 팀은 셋 다 살린다 (모의전도 그랬다)
        top = sorted((m.level for m in st.party), reverse=True)[:3 if self._league_three(st) else 2]
        same = [i for i, m in enumerate(st.party) if m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        fails, foe = self.__dict__.setdefault("_use_fails", {}), getattr(st.battle_enemy, "species_id", 0)
        key = lambda i: ("battle revive", i, foe)           # 두 번 안 되면 이 상대에게만 그만둔다
        down = [(i, m) for i, m in enumerate(st.party)
                if i != active and m.hp == 0 and (i == want if want is not None else m.level >= top[-1] and not self._league_weak(st, m))
                and fails.get(key(i), 0) < 2]
        if not down:
            return ""
        idx, mon = max(down, key=lambda im: im[1].level)
        i, name, before = revs[-1] if revs[-1][1] == "MAX REVIVE" else revs[0]
        order = list(range(len(st.party)))
        order[0], order[active] = order[active], order[0]
        self._open_bag_item("Items", i, len(items))
        self._party_open(wait=True)
        # 피드백(game2, 칸나 방): REVIVE 16개를 두고 넷이 쓰러진 채 싸움. 교체할 때마다 두 칸이 맞바뀌어 (pret
        # UpdatePartyOwnerOnSwitch_NonMulti) 두 번째 교체부터는 짐작한 칸이 다른 포켓몬 -> 열린 화면의 순서를 읽는다
        pos = self._shown_slot(mon, order.index(idx))
        self.bridge.press("LEFT", hold=4, wait=12)          # 파티 화면 첫 칸
        for _ in range(pos):
            self.bridge.press("DOWN", hold=4, wait=12)
        self._party_cursor_fix(pos)
        self.bridge.press("A", hold=6, wait=60)
        left = before
        for _ in range(12):                                 # 사용 연출이 끝나야 가방/HP 가 바뀐다
            self.bridge.wait(30)
            after = self.mem.state()
            left = next((q for n, q in after.bag.get("Items", []) if n == name), 0)
            if left < before:
                break
        if left >= before:
            fails[key(idx)] = fails.get(key(idx), 0) + 1
            seen = f"{self._menu_shown()}, cursor {self.mem.u8(self.G_PARTY_MENU + 9)}, wanted {pos}"        # 피드백 20:35 (game4): 원인을 알 수 있게
            self._back_out()
            return f"Tried {name} on the fainted {mon.species} but it was NOT used [{seen}]. Pressed B to go back."
        return (f"League battle: {mon.species} Lv{mon.level} had fainted, so {name} brought it back "
                f"(your {me.species} has {me.hp}/{me.max_hp} HP). Press A to read the text.")

    # 사용자 요청: 지나가다 도구(바닥의 몬스터볼 모양 아이템)가 보이면 줍는다. 가까운 것 (걸어서 ITEM_DETOUR 걸음 안)
    # 만, 맵의 한 자리당 한 번만 시도한다. 오박사 연구소의 몬스터볼은 스타팅이라 제외
    ITEM_DETOUR = 10

    def _item_detour(self, target: str) -> str:
        if getattr(self, "_in_detour", False):
            return ""
        st = self.mem.state()
        if st.in_battle or st.map_name.startswith(
                ("PalletTown_ProfessorOaksLab", "CeladonCity_Condominiums_RoofRoom", "LittlerootTown_")) or "poke ball" in target.lower():
            return ""
        self.mem.state()                                    # surroundings() 가 경로를 채운다
        routes = getattr(self.mem, "routes", {}) or {}
        tried = self.__dict__.setdefault("_items_tried", set())
        near = sorted(((len(v[1]), k) for k, v in routes.items()
                       if k.startswith("poke ball") and isinstance(v[1], list) and 0 < len(v[1]) <= self.ITEM_DETOUR
                       and (st.map_name, k) not in tried), key=lambda t: t[0])
        if not near:
            return ""
        steps, key = near[0]
        tried.add((st.map_name, key))
        before = sum(q for items in st.bag.values() for _, q in items)
        self._in_detour = True
        try:
            got = self.do_go_to(key)
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)     # 'found ITEM!' / 'put it in the pocket' 글
            after = sum(q for items in self.mem.state().bag.values() for _, q in items)
        finally:
            self._in_detour = False
        what = "picked it up" if after > before else "it was not picked up"
        return (f"An item was {steps} steps away, so went to get it first ({what}): {got}. Then: "
                + self.do_go_to(target))

    # 피드백(game3/4): TM 이 엉뚱한 포켓몬에게 감 (EARTHQUAKE 가 데구리 대신 이상해꽃에게, SOLAR BEAM 이 지워짐).
    # 파티 화면이 열리는 페이드 중에 누른 DOWN 이 사라짐 -> pret gPartyMenu.slotId (+9) 로 커서를 확인하고 맞춘다.
    # 피드백(game4): AERIAL ACE 가 맨 앞 ZUBAT 대신 CHARMELEON 에게 감 (cursor 3/0). 가방에서 연 파티 화면은 커서를 지난번
    # 자리에 남긴다 (keepCursorPos). gPartyMenu.task (+4) 는 멀티 배틀 고르기에서만 채워져서 (pret party_menu.c) 이 보정이
    # 평소에 한 번도 돌지 않았다 -> 파티 화면이 떠 있는지는 gMain.callback2 로 본다
    G_PARTY_MENU = R.PARTY_MENU
    CB2_PARTY = (R.CB2_PARTY, R.CB2_PARTY_INIT)             # CB2_UpdatePartyMenu, CB2_InitPartyMenu (여는 중)

    def _party_open(self, wait: bool = False) -> bool:
        """파티 화면이 떠 있는지. 여는 중이면 다 열릴 때까지 기다린다. wait = 앞 화면이 아직 닫히는 중일 때도 기다린다"""
        for _ in range(10):
            cb = self.mem.u32(G_MAIN_CB2) & ~1
            if cb == self.CB2_PARTY[0]:
                # 피드백(game4, 국화 방): 커서가 이미 첫 칸이라 곧바로 누른 A 가 화면이 밝아지는 동안 (16프레임) 사라져
                # 'HYPER POTION was NOT used [screen 파티 화면]' -> 밝아진 뒤에 누르게 한다
                if wait:
                    self.bridge.wait(30)
                return True
            if cb != self.CB2_PARTY[1] and not wait:
                return False
            self.bridge.wait(20)
        return False

    def _party_cursor_fix(self, slot: int, force: bool = False) -> None:
        try:
            if not force and not self.mem.u32(self.G_PARTY_MENU + 4) and not self._party_open():
                return
            for _ in range(14):                             # 화면이 밝아지는 동안 누른 것은 사라지므로 넉넉히
                cur = self.mem.u8(self.G_PARTY_MENU + 9)
                cur = cur - 256 if cur > 127 else cur
                if cur == slot or not 0 <= cur <= 7:
                    return
                if slot == 0:
                    btn = "DOWN" if cur == 7 else "LEFT"    # CANCEL 에서는 LEFT 가 안 먹고 DOWN 이 맨 앞으로 돈다
                elif cur == 0:
                    btn = "RIGHT"
                else:
                    btn = "DOWN" if cur < slot else "UP"
                self.bridge.press(btn, hold=4, wait=14)
        except Exception:
            return

    # 피드백(game4): 돌산터널에서 SUPER POTION 7개와 REVIVE 를 든 채 두 번 전멸 (배틀 밖 회복이 사천왕 방에서만 켜져 있었다).
    # 센터가 먼 던전에서는 제일 센 둘만, 절반 아래일 때 쓴다. 챔피언로드도: 전엔 사천왕전 몫이라 뺐는데 세 게임이 거기서
    # 전멸해 $5000 안팎씩 잃고 상록시티부터 다시 걸었다 (고급상처약 4개 값)
    DUNGEONS = ("MtMoon_", "RockTunnel_", "PokemonTower_", "RocketHideout_", "SilphCo_", "PokemonMansion_", "SeafoamIslands_",
                "VictoryRoad_",
                "PowerPlant",    # 피드백(game1): VENUSAUR 8/145 인데 HYPER POTION 6개를 든 채 발전소 안을 걸음
                # 피드백(game1): 14번도로에서 VENUSAUR 2/122 인데 SUPER POTION 6개를 그대로 둠 -> 센터가 먼 긴 도로도
                "Route9", "Route12", "Route13", "Route14", "Route15", "Route17", "Route18", "Route19", "Route20", "Route21")
    DUNGEON_HEAL_AT = 0.5

    def _dungeon_patch_up(self, st) -> str:
        from .advisor import CURES, HEAL_HP
        bag = {n: q for n, q in st.bag.get("Items", []) if q > 0}
        fails = self.__dict__.setdefault("_use_fails", {})
        # 피드백(3회차 game2, 챔피언로드 3F): CHARIZARD 의 PP 가 모두 0, LAPRAS 는 기절인데 기력의조각 14개를 든 채 걸음
        # -> 공격할 수 있는 포켓몬을 먼저 살린다
        best = sorted(enumerate(st.party), key=lambda im: (not can_attack(im[1]), -im[1].level, -im[1].max_hp))[:2]
        pots = sorted((n for n in bag if n in HEAL_HP and n not in ("ORAN BERRY", "BERRY JUICE")), key=HEAL_HP.get)
        for i, m in best:
            # 피드백(3회차 game4/game2, 챔피언로드): 마비된 채 턴을 계속 쉬며 160 -> 7 까지 맞았다
            cure = next((c for c in CURES.get((m.status or "")[:3], ()) if bag.get(c) and fails.get((c, i), 0) < 2), "")
            if m.hp and cure:
                return f"{m.species} has a status problem ({m.status}), so {cure} was used: " + self.do_use_item(cure, i)
        # 민지 체육관 안쪽: 다시 나와 회복하면 미로를 또 지나야 하니, 약으로 넉넉히 채우고 간다
        from .puzzles_emerald import in_springs
        heal_at = 0.75 if in_springs(st) else self.DUNGEON_HEAL_AT
        if in_springs(st):       # 피드백 14:36 (game1): 앞장설 마릴리가 47/64 인 채 민지에게 갔다 (레벨이 높은 둘만 채웠다)
            best += [im for im in enumerate(st.party) if im not in best and entry_plan.line_of(im[1].species_id) in entry_plan.SUPPORT_NOW]
        # 피드백 00:04 (game2): 아지트에서 배틀 세 번마다 앞장선 톱치가 다쳐 마을까지 (게임 시간 30분) 다녀왔다. $48458 과 약 7개를 든 채였다
        # -> 센터가 먼 훈련 자리에서는 키우는 포켓몬에게도 약을 쓴다
        if spot := self._far_drill(st):
            best += [im for im in enumerate(st.party) if im not in best and im[1] in entry_plan.low(st, spot)]
        for k, (i, m) in enumerate(best):
            if m.hp == 0 and k == 0:                        # 기력의조각은 제일 센 포켓몬에게만
                item = next((n for n in ("REVIVE", "MAX REVIVE") if bag.get(n) and fails.get((n, i), 0) < 2), None)
                if item:
                    return f"No Pokemon Center near here: {m.species} has fainted, so {item} was used: " + self.do_use_item(item, i)
            elif 0 < m.hp < m.max_hp * heal_at:
                ok = [n for n in pots if fails.get((n, i), 0) < 2]
                if ok:
                    item = next((n for n in ok if HEAL_HP[n] >= m.max_hp - m.hp), ok[-1])
                    return (f"No Pokemon Center near here: {m.species} HP {m.hp}/{m.max_hp}, so {item} was used: "
                            + self.do_use_item(item, i))
        return ""

    def _far_drill(self, st) -> str:
        """지금 서 있는 곳이 훈련 자리면 그 단계 이름"""
        stage = self._stage_key(st) if R.name == "emerald" and entry_plan.small() else ""
        spot = stage and entry_plan.drill(st, stage)
        return stage if spot and spot[0] == st.map_name else ""

    @staticmethod
    def _no_center_near(st) -> bool:
        from .story_emerald import far_from_center
        return not in_league(st.map_name) and far_from_center(st)

    def _nurse_near_row(self, st) -> bool:
        """챔피언로드의 훈련 줄에 닿는 쪽: 리그 건물의 간호사가 가까우니 사천왕전에 쓸 약을 쓰지 않는다"""
        # 피드백 1/2 16:41 (game4): 검방울시티 바로 옆 풀숲에서 은송전에 쓸 HYPER POTION 을 다섯 개 모두 썼다
        if R.name == "emerald" and st.map_name == "Route120" and entry_plan.small() and self._far_drill(st) == "winona":
            return True
        spot = entry_plan.drill(st, "league") if R.name == "emerald" and str(getattr(st, "map_name", "")).startswith("VictoryRoad") else ()
        if not spot or st.map_name != spot[0]:
            return False
        reach = getattr(self.mem, "reach", None) or {}
        return (st.x, st.y) in spot[1] or any(t in reach for t in spot[1])

    TWO_HEAL_AT = 0.8

    def _ready_for_two(self, st) -> str:
        """챔피언로드 1층의 두 트레이너 (trainers_emerald.PAIR) 앞: 키우는 셋을 모두 채운다. 간호사보다 이 둘을 먼저 만난다"""
        from . import trainers_emerald as T
        from .advisor import HEAL_HP
        if R.name != "emerald" or st.map_name != "VictoryRoad_1F" or not entry_plan.small() or not T.pair_ahead(st, getattr(self.mem, "reach", None) or {}):
            return ""
        bag = {n: q for n, q in st.bag.get("Items", []) if q > 0}
        fails = self.__dict__.setdefault("_use_fails", {})
        pots = sorted((n for n in bag if n in HEAL_HP and n not in ("ORAN BERRY", "BERRY JUICE")), key=HEAL_HP.get)
        for i, m in enumerate(st.party):
            if entry_plan.line_of(m.species_id) not in entry_plan.WANT or m.hp >= m.max_hp * self.TWO_HEAL_AT:
                continue
            ok = [n for n in (pots if m.hp else ("REVIVE", "REVIVAL HERB", "MAX REVIVE")) if bag.get(n) and fails.get((n, i), 0) < 2]
            if ok:
                item = next((n for n in ok if HEAL_HP[n] >= m.max_hp - m.hp), ok[-1]) if m.hp else ok[0]
                return f"Two trainers battle you at once just ahead: {m.species} HP {m.hp}/{m.max_hp}, so {item} was used: " + self.do_use_item(item, i)
        # 피드백 21:53 (game4): 대짱이가 파도타기, 탁류, 구멍파기의 PP 가 모두 0 인 채 들어가 돌진만 하다 졌다 ($28953). PP 가 찬 다음 번에는 이겼다
        for i, m in enumerate(st.party):
            need = self._pp_need(m, low=True) if m.hp and entry_plan.line_of(m.species_id) in entry_plan.WANT else ()
            item, k = self._pp_item(bag, need) if len(need) >= 2 else (None, None)
            if item and fails.get((item, i), 0) < 2:
                return f"Two trainers battle you at once just ahead: {m.species} is low on PP, so {item} was used: " + self.do_use_item(item, i, k)
        return ""

    def _field_patch_up(self, st) -> str:
        """사천왕 방 사이 (센터 없음): 기절한 포켓몬은 REVIVE, HP 가 깎였으면 회복약. 하나 쓰고 돌아간다"""
        from .advisor import CURES, HEAL_HP
        here = str(getattr(st, "map_name", ""))
        if getattr(st, "in_battle", False) or self._saving(st):
            return ""
        if out := self._ready_for_two(st):
            return out
        if self._nurse_near_row(st):
            return ""
        if here.startswith(self.DUNGEONS) or R.name == "emerald" and self._no_center_near(st):
            return self._dungeon_patch_up(st)
        if not in_league(here):
            return ""
        bag = {n: q for n, q in st.bag.get("Items", []) if q > 0}
        fails = self.__dict__.setdefault("_use_fails", {})
        # 에메랄드의 세 마리 팀: 길 여는 도우미에게는 쓰지 않고, HP 가 90% 아래일 때만 채운다 (모의전: 이때가 가장 많이 깬다. 다 채우면 약이 모자란다)
        three = self._league_three(st)
        party = [(i, m) for i, m in enumerate(st.party) if not three or entry_plan.line_of(m.species_id) in entry_plan.WANT]
        revs = bag.get("MAX REVIVE", 0) + bag.get("REVIVE", 0)
        alone = sum(m.hp > 0 for m in st.party) < 2          # 센 포켓몬이 쓰러졌을 때 대신 나가 줄 한 마리는 있어야 살릴 수 있다
        for rev in ("MAX REVIVE", "REVIVE"):
            if bag.get(rev):
                for i, m in sorted(party, key=lambda im: -im[1].level):
                    if m.hp == 0 and self._league_weak(st, m) and revs <= self.LEAGUE_KEEP and not (alone and revs > 1):
                        continue
                    if m.hp == 0 and fails.get((rev, i), 0) < 2:
                        return (f"Before the next battle: {m.species} has fainted, so {rev} was used: "
                                + self.do_use_item(rev, i))
        # 피드백(3회차 game4): 거북왕이 마비된 채 시바에게 감 -> 상태 이상은 제일 센 포켓몬만 고친다 (약이 두 개뿐이라)
        for i, m in sorted(party, key=lambda im: -im[1].level)[:3 if three else 1]:
            cure = next((c for c in CURES.get((m.status or "")[:3], ()) if bag.get(c) and fails.get((c, i), 0) < 2), "")
            if cure and m.hp:
                return f"Before the next battle: {m.species} has a status problem ({m.status}), so {cure} was used: " + self.do_use_item(cure, i)
        pots = sorted((n for n in bag if n in HEAL_HP and n not in ("ORAN BERRY", "BERRY JUICE")), key=HEAL_HP.get)
        # 사용자 요청: 사천왕 방이 끝날 때마다 가능한 한 모두 풀피로 (전엔 절반 아래만). 레벨 높은 포켓몬부터, 깎인 만큼을
        # 채우는 가장 작은 약 (없으면 가장 센 약). 한 번에 하나 쓰고, go_to 마다 다시 불려 다 찰 때까지 반복
        strong = sum(q for n, q in bag.items() if HEAL_HP.get(n, 0) >= 200)
        for i, m in sorted(party, key=lambda im: -im[1].level):
            if 0 < m.hp < m.max_hp * (0.9 if three else 1):
                if self._league_weak(st, m) and strong <= self.LEAGUE_KEEP:
                    continue
                miss = m.max_hp - m.hp
                ok = [n for n in pots if fails.get((n, i), 0) < 2]
                if not ok:
                    continue
                pick = next((n for n in ok if HEAL_HP[n] >= miss), ok[-1])
                return (f"Before the next battle: {m.species} HP {m.hp}/{m.max_hp}, so {pick} was used to fill it up: "
                        + self.do_use_item(pick, i))
        # 사용자 요청: 포켓몬리그에서 기술 PP 가 떨어지면 PP 회복약 (ETHER/MAX ETHER/ELIXIR/MAX ELIXIR)
        top4 = {i for i, _ in sorted(party, key=lambda im: -im[1].level)[:4]}
        for i, m in sorted(party, key=lambda im: -im[1].level):
            if i not in top4 or m.hp == 0:
                continue
            need = self._pp_need(m, low=True)
            if not need:
                continue
            item, k = self._pp_item(bag, need)
            if item and fails.get((item, i), 0) < 2:
                what = m.moves[k].name if k is not None else "all moves"
                return (f"Before the next battle: {m.species} is low on PP ({what}), so {item} was used: "
                        + self.do_use_item(item, i, k))
        return ""

    PP_SINGLE = ("MAX ETHER", "ETHER")
    PP_ALL = ("MAX ELIXIR", "ELIXIR")

    @staticmethod
    def _pp_need(mon, low: bool) -> list[int]:
        """PP 를 채워야 할 공격기 칸 (센 순서). low: 기본 PP 의 1/4 이하 (방 사이), 아니면 0 (배틀 중)"""
        from .gamedata import MOVES
        hits = [(k, mv) for k, mv in enumerate(mon.moves) if mv.power]
        if not hits:
            return []
        strong = [(k, mv) for k, mv in hits if mv.power >= 60] or hits
        base = lambda mv: (MOVES.get(mv.id, (0, 0, 0, 0, 10))[4] or 10)
        empty = (lambda mv: mv.pp <= max(1, base(mv) // 4)) if low else (lambda mv: mv.pp == 0)
        if low:
            out = [k for k, mv in strong if empty(mv)]
        else:
            out = [k for k, mv in strong if empty(mv)] if all(empty(mv) for _, mv in strong) else []
        types = set(getattr(mon, "types", []) or [])
        return sorted(out, key=lambda k: (-(mon.moves[k].type in types), -mon.moves[k].power))

    def _pp_item(self, bag: dict, need: list[int]):
        """(쓸 PP 회복약, 기술 칸 또는 None(전체)) 또는 (None, None)"""
        if len(need) >= 2:
            item = next((n for n in self.PP_ALL if bag.get(n)), None)
            if item:
                return item, None
        item = next((n for n in self.PP_SINGLE if bag.get(n)), None)
        if item:
            return item, need[0]
        item = next((n for n in self.PP_ALL if bag.get(n)), None)
        return (item, None) if item else (None, None)

    def _league_pp(self, st) -> str:
        """포켓몬리그 배틀 중: 지금 싸우는 포켓몬의 센 공격기 PP 가 다 떨어지면 PP 회복약 (한 턴 사용)"""
        if not (getattr(st, "in_battle", False) and in_league(getattr(st, "map_name", ""))) or self._saving(st):
            return ""
        if "double" in (getattr(st, "battle_kind", "") or ""):
            return ""
        me = st.battle_player
        if me is None or me.hp == 0 or any(getattr(mv, "barred", "") not in ("", "FIRST TURN ONLY") for mv in me.moves):      # 묶여서 0 으로 적힌 것은 약으로 안 풀린다
            return ""
        need = self._pp_need(me, low=False)
        if not need:
            return ""
        items = st.bag.get("Items", [])
        bag = {n: q for n, q in items if q > 0}
        item, k = self._pp_item(bag, need)
        fails = self.__dict__.setdefault("_use_fails", {})
        if not item or fails.get(("battle pp", item), 0) >= 2:
            return ""
        i, before = next((j, q) for j, (n, q) in enumerate(items) if n == item)
        self._open_bag_item("Items", i, len(items))
        self.bridge.press("LEFT", hold=4, wait=12)          # 파티 화면 첫 칸 = 지금 싸우는 포켓몬
        self.bridge.press("A", hold=6, wait=60)
        if k is not None:
            for _ in range(k):
                self.bridge.press("DOWN", hold=4, wait=10)
            self.bridge.press("A", hold=6, wait=60)
        left = before
        for _ in range(12):
            self.bridge.wait(30)
            left = next((q for n, q in self.mem.state().bag.get("Items", []) if n == item), 0)
            if left < before:
                break
        if left >= before:
            fails[("battle pp", item)] = fails.get(("battle pp", item), 0) + 1
            self._back_out()
            return f"Tried {item} on {me.species} but it was NOT used. Pressed B to go back."
        what = me.moves[k].name if k is not None else "all its moves"
        return f"League battle: {me.species} ran out of PP, so {item} restored {what}. Press A to read the text."

    # pret shop.c sShopData: +0x0C selectedRow, +0x0E scrollOffset (u16)
    SHOP_ROW = R.SHOP_ROW

    def _shop_row(self):
        try:
            at = self.SHOP_ROW
            if via := R.VIA.get("SHOP_ROW"):
                if not (at := self.mem.u32(at)):
                    return None                          # 목록 화면이 아직 안 떴다
                at += via
            v = int.from_bytes(self.mem.r.read(at, 4), "little") if via else self.mem.u32(at)
            return (v & 0xFFFF) + (v >> 16)
        except Exception:
            return None

    def _live_stock(self) -> list:
        """지금 말을 건 점원이 파는 물건 번호들 (에메랄드: 같은 상점도 이야기에 따라 목록이 바뀐다)"""
        if not R.SHOP_STOCK:
            return []
        raw = self.mem.r.read(R.SHOP_STOCK, 6)
        at, n = int.from_bytes(raw[:4], "little"), int.from_bytes(raw[4:], "little")
        if not 0x08000000 <= at < 0x0A000000 or not 0 < n <= 20:
            return []
        items = self.mem.r.read(at, 2 * n)
        return [int.from_bytes(items[k:k + 2], "little") for k in range(0, 2 * n, 2)]

    def _live_row(self, name: str, index: int) -> int:
        """name 이 실제 목록의 몇째 줄인지. 목록을 못 읽으면 적어 둔 index, 읽었는데 없으면 -1"""
        from .gamedata import ITEM_NAMES
        live = self._live_stock()
        return next((k for k, i in enumerate(live) if ITEM_NAMES.get(i) == name), -1) if live else index

    def _shop_cursor_to(self, index: int) -> bool:
        """상점 BUY 목록 커서를 index 칸으로. 메모리의 실제 커서를 읽으며 누른다 (못 읽으면 예전처럼 맨 위에서 세기)"""
        row = self._shop_row()
        if row is None:
            for _ in range(10):                          # 목록 맨 위 (끝에서 돌지 않음, 상점 목록은 9개 이하)
                self.bridge.press("UP", hold=4, wait=6)
            for _ in range(index):
                self.bridge.press("DOWN", hold=4, wait=8)
            return True
        for _ in range(40):
            row = self._shop_row()
            if row == index:
                self.bridge.wait(10)
                return self._shop_row() == index
            self.bridge.press("DOWN" if row < index else "UP", hold=4, wait=12)
        return self._shop_row() == index

    def _open_buy_list(self) -> None:
        """점원 메뉴에서 BUY 를 고르고 목록 화면(gMain.callback2 가 바뀜)이 열릴 때까지 기다린다.
        pret shop.c: BUY -> 화면이 어두워진 뒤 SetMainCallback2(CB2_InitBuyMenu). 안 바뀌었으면 A 가 글에 묻힌 것"""
        try:
            cb = self.mem.u32(G_MAIN_CB2)
        except Exception:
            cb = None
        self.bridge.wait(90 if cb is not None else 60)   # 'May I help you?' 글이 다 나오고 메뉴가 뜰 때까지
        self.bridge.press("A", hold=6, wait=60)          # BUY
        ow = getattr(self.mem, "overworld_cb2", None)
        if cb is None or not isinstance(ow, int) or cb != ow:
            return                                       # 필드 화면 값을 모르면 예전처럼 A 한 번만
        for _ in range(3):
            self.bridge.wait(40)
            try:
                if self.mem.u32(G_MAIN_CB2) != cb:
                    self.bridge.wait(30)                 # 목록이 밝아질 때까지 (페이드 중 입력은 버려짐)
                    return
            except Exception:
                return
            self.bridge.press("A", hold=6, wait=40)      # 아직 필드 화면: 글을 넘기고 BUY

    def do_buy(self, quantity: int, item: str = "") -> str:
        # 피드백(game1): 석영고원에서 돈이 $5540 -> $160 이 됐는데 'last league shop' 기록이 없음 (모델이 buy 를 직접 씀)
        # -> 석영고원 상점은 누가 불렀든 결과를 피드백에 남긴다
        try:
            out = self._do_buy(quantity, item)
        except Exception as e:
            out = f"failed: {e}"
            if not isinstance(e, ValueError):       # 우리 코드의 오류 (07:51 네 판이 상점에 묶임): 세 번이면 안 사고 지나간다
                self._buy_failed(str(getattr(self.mem.state(), "map_name", "")), give_up_at=3)
            raise
        finally:
            if str(getattr(self.mem.state(), "map_name", "")) in ("IndigoPlateau_PokemonCenter_1F", "SaffronCity_Mart"):
                self._shop_log = f"{quantity} {item} -> {out}"[:160]
        return out

    def _not_now(self, st) -> str:
        """에메랄드: 살 때가 아닌데 'buy' 만 고르면 할 일을 대신 한다. 피드백 14:06: 민진을 이긴 장면의 글이 열린 채로 상점 밖에서
        buy 만 6번 (game3), 살 것이 없는데 몬스터볼을 더 사서 $834 -> $34 (game4)"""
        from .story_emerald import MART_ITEMS
        shop = st.map_name in MART_ITEMS
        if shop and self._planned_buy(st):
            return ""
        if not shop and (heard := self._hear_scene()):
            return "(a scene was still going on)" + heard
        guided = self._guided_now()
        if not guided:
            return ""
        return ("(nothing you need is sold here, so you keep the money and go on) " if shop else
                "(buy works inside a Poke Mart, so went on with the plan) ") + self.go_and_act(guided)

    def _do_buy(self, quantity: int, item: str = "") -> str:
        from .advisor import BALLS, MART_CLERK, MART_ITEMS, MART_SECOND, PRICES, bag_count
        st = self.mem.state()
        if R.name == "emerald" and not st.in_battle:
            if on := self._not_now(st):
                return on
            if sold := self._sell_spare(st):
                return sold
            if plan := self._planned_buy(st):
                item, quantity = plan[0], plan[1]
        if st.in_battle or not (st.map_name.endswith("_Mart") or st.map_name in MART_ITEMS):
            raise ValueError("buy works inside a Poke Mart (a map ending in _Mart). go_to the town's Mart first.")
        if st.map_name == "IndigoPlateau_PokemonCenter_1F":
            # 피드백(3회차 game4): 모델이 여기서 buy 를 직접 써서 $5000 로 풀회복약 2개를 샀다. 사용자: 고급상처약을 사라 (노랑시티)
            from . import guide
            if guide.saffron_trip(st):
                return ("(HYPER POTION is $1200 at Saffron, MAX POTION here is $2500, so you shop at Saffron) "
                        + self.do_go_to("IndigoPlateau_Exterior"))
        stock = MART_ITEMS.get(st.map_name, ["POKE BALL"])
        if R.name == "emerald":
            from .story_emerald import mart_items
            stock = mart_items(st, st.map_name) or stock
        want = plain(item) if item else ""
        if not want:
            plan = self._planned_buy(st)
            if plan:
                want, quantity = plain(plan[0]), plan[1]
        clerk = MART_CLERK.get(st.map_name, "shop clerk")
        stock2, clerk2 = MART_SECOND.get(st.map_name, ([], ""))
        if want and (want in ("BALL", "BALLS", "POKEBALLS") or any(plain(n) in (want, want.rstrip("S")) for n in stock2)):
            stock, clerk = stock2 or stock, clerk2 or clerk      # 무지개 백화점 2층: 도구 점원은 TM 점원과 따로
        if not want or want in ("BALL", "BALLS", "POKEBALLS"):
            # 피드백: 연분홍 상점 목록 맨 위는 ULTRA BALL (1200). 공은 이 상점에서 가장 싼 공으로
            name = next((n for n in stock if n in BALLS), None)
            if name is None:
                raise ValueError(f"this shop sells no Poke Balls, so nothing was bought. It sells: {', '.join(stock)}.")
        else:
            name = next((n for n in stock if plain(n) == want or plain(n) == want.rstrip("S")), None)
            if name is None:
                raise ValueError(f"this Mart does not sell '{item}'. It sells: {', '.join(stock)}.")
        index = stock.index(name)
        price = PRICES.get(name, 200)
        if st.money < price:
            raise ValueError(f"you have only ${st.money}: a {name} costs {price}. Win trainer battles first.")
        quantity = max(1, min(int(quantity or 5), st.money // price, 20))
        before = bag_count(st, (name,))
        out = self.do_go_to(clerk)   # 점원에게 가서 A -> BUY / SELL / SEE YA
        if "pressed A" not in out:
            return "buy: could not reach the shop clerk: " + out
        if not self._open_shop_at(clerk, index, name):
            # 피드백(game4, 석영고원): REVIVE (4번째) 를 사려다 커서가 안 움직여 ULTRA BALL 2개 ($2400) 를 삼.
            # 목록이 페이드 인 중이면 입력을 버린다 (pret shop.c Task_BuyMenu: !gPaletteFade.active 일 때만).
            # 커서를 못 맞추면 사지 않고 닫는다
            seen = self._menu_shown()                        # 다음에 원인을 찾을 수 있게 남긴다
            self._close_shop()
            again = self._shop_again(st.map_name) if self._buy_failed(st.map_name, give_up_at=3) else ""
            return f"buy: the shop list cursor did not reach {name} (row {self._shop_row()}, {seen}), so nothing was bought. {again}".strip()
        # 피드백(game1, 석영고원): REVIVE 3개를 사려다 1개만 삼. 'REVIVE? Certainly. How many would you like?' 가
        # 다 찍혀야 개수 창이 뜨고 (pret shop.c BuyMenuDisplayMessage -> Task_BuyHowManyDialogueInit), 그 전의 UP 은
        # 버려진다. 글 속도 보통이면 한 글자 4프레임이라 60프레임으론 모자람 -> 충분히 기다린다
        self.bridge.press("A", hold=6, wait=200)         # 'How many?' (1 부터)
        for _ in range(quantity - 1):
            self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=200)         # 'That will be $X. OK?' 가 다 찍히고 YES/NO 가 뜰 때까지
        self.bridge.press("A", hold=6, wait=60)          # YES
        for _ in range(2):                               # 'Here you go!' (+ 10개면 프리미어볼 글)
            self.bridge.press("A", hold=6, wait=40)
        self._back_out()
        after = self.mem.state()
        got = bag_count(after, (name,)) - before
        if got > 0:
            return f"Bought {got} {name.title()}s (${st.money} -> ${after.money}). Now leave the Mart."
        if after.money < st.money:
            # 피드백(3회차 game2): 돈은 $2100 나갔는데 가방에서 이름을 못 찾아 '못 샀다' -> 천둥의돌을 두 번 삼. 돈이 줄었으면 산 것
            return f"Paid for {name.title()} (${st.money} -> ${after.money}), so do not buy it again. Now leave the Mart."
        # 피드백(game3): 노랑시티 상점에서 HYPER POTION 'buy' 가 6번 연속 실패 (원인 미확인). 진단값을 남기고,
        # 같은 상점에서 두 번 실패하면 더 사지 말고 상점을 나간다 (안내가 계속 'buy' 를 시켜도 멈추지 않게)
        diag = f"(money ${st.money} -> ${after.money}, tried {quantity} x ${price}, list index {index})"
        if self._buy_failed(st.map_name, give_up_at=2):
            town = st.map_name.split("_")[0]
            return (f"buy: no {name} was added again {diag}, so gave up buying here and left: "
                    + self.do_go_to(town))
        return (f"buy: no {name} was added {diag}. The clerk may not sell it yet (Poke Balls need the Pokedex "
                "first), or the menu went differently. Press B to close menus.")

    @staticmethod
    def _planned_buy(st) -> tuple | None:
        """item 없이 buy 했을 때 공략이 사라는 (도구, 개수) 또는 None (공을 산다). 피드백(게임4): 안내가 SUPER POTION 을
        사라고 했는데 모델이 item 을 빼먹어 ULTRA BALL 을 골랐다"""
        from . import guide
        _i, stage = guide.current(st)
        if not stage:
            return None
        plan, mart = None, st.map_name
        if stage.key == "league" and mart == "CinnabarIsland_Mart":
            plan = guide.cinnabar_shop(st)
        elif stage.key == "league" and mart in guide.LEAGUE_MARTS:
            # 피드백(game2): 노랑시티 상점에서 item 없이 buy -> 사천왕 계획 대신 가장 싼 공 (GREAT BALL 2개) 을 삼
            plan = guide.league_shop(st, mart)
            if plan is None and R.name == "emerald":     # 피드백 22:41 (game4 STUCK): 살 것이 없다는 오류만 8번 -> _not_now 가 다음 할 일을 대신 한다
                return None
            if plan is None:
                raise ValueError("nothing more to buy for the Elite Four here (not enough money). Leave the Mart.")
        if plan is None:
            # 피드백(3회차 game3): 백화점 4층 안내는 'buy with item FIRE STONE' 인데 모델이 item 을 빼먹어 목록 맨 위의
            # POKE DOLL 5개 ($5000) 를 사고 불꽃의돌 값이 모자라게 됨 -> 안내에 적힌 도구와 개수 그대로
            now = guide.now_line(stage.key, st)
            m = re.search(r"buy with item ([A-Z0-9' ]+?) and quantity (\d+)", now)
            plan = (m.group(1), int(m.group(2))) if m else guide._potion_plan(st, mart) if "buy with item" in now else None
        return plan

    def _on_task(self, func: int) -> bool:
        """이 화면 함수가 돌고 있는지 (pret gTasks: 0x28 바이트 x 16, func +0, isActive +4)"""
        raw = self.mem.r.read(R.TASKS, 0x28 * 16)
        return any(raw[k + 4] and int.from_bytes(raw[k:k + 4], "little") & ~1 == func for k in range(0, len(raw), 0x28))

    def _sell_spare(self, st) -> str:
        """리그 상점 (과 관장에게 지고 돈이 떨어진 마을): 쓸 데 없는 기술머신, 볼, 보물을 판다 (spares_emerald). 되돌릴 수 없으니 거기 적힌 것만. 팔 것이 없으면 ''"""
        from . import spares_emerald as spares
        from .story_emerald import LEAGUE_HALL, MART_CLERK
        todo = spares.spare(st) if st.map_name == LEAGUE_HALL or st.map_name.endswith("_Mart") and spares.gym_sale(st) else []
        if not todo or "pressed A" not in self.do_go_to(MART_CLERK.get(st.map_name, "shop clerk")):
            return ""
        sold, why = [], "" if self._open_sell_bag() else "the SELL list did not open"
        for pocket, name, n in todo if not why else ():
            if why := self._sell_all(pocket, name):
                break
            sold.append((name if name.startswith("TM") else name.title()) + (f" x{n}" if n > 1 else ""))
        spares.tries["failed"] += bool(why)
        why = f" Stopped: {why} [{self._menu_shown()}]." if why else ""
        self._press_while_not(lambda: not self.mem.u8(R.FIELD_LOCKED) and not self._bag_open(), ("B",), 20, wait=40)          # 가방 -> 점원 -> 바깥
        after = self.mem.state()
        self._shop_log = f"sold {', '.join(sold) or 'nothing'} (${st.money} -> ${after.money}){why}"[:300]
        return f"Sold what nobody on the team needs to pay for potions: {', '.join(sold) or 'nothing'} (${st.money} -> ${after.money}).{why}"

    def _open_sell_bag(self) -> bool:
        """말을 건 점원의 BUY / SELL / QUIT 에서 SELL 을 골라 가방을 연다. BUY 가 열린 채 A 를 누르면 맨 위의 것을 사 버리니 B 로만 닫는다"""
        field = self._cb2()
        for _ in range(40):
            if self._bag_open():                             # 3 = ITEMMENULOCATION_SHOP: 파는 가방이 맞는지
                return self._until(lambda: self._on_task(R.TASK_BAG_LIST)) and self.mem.u8(self.BAG_STATE + 4) == 3
            if self._on_task(R.TASK_SHOP_MENU):
                row = self.mem.u8(R.MENU + 2)
                self.bridge.press("A" if row == 1 else "DOWN" if row < 1 else "UP", hold=6 if row == 1 else 4, wait=90 if row == 1 else 12)
            else:                                            # 필드 화면이면 점원의 글을 넘기고, 다른 화면 (BUY 목록) 이면 닫는다
                self.bridge.press("A" if self._cb2() == field else "B", hold=6, wait=40)
        return False

    def _until(self, done, tries: int = 12) -> bool:
        """아무것도 누르지 않고 기다린다"""
        for _ in range(tries):
            if done():
                return True
            self.bridge.wait(20)
        return done()

    def _sell_all(self, pocket: str, name: str) -> str:
        """SELL 로 연 가방에서 이 물건을 모두 판다. 됐으면 '', 아니면 이유. pret item_menu.c Task_ItemContext_Sell: 하나뿐이면 곧바로 값을 말하고,
        여럿이면 몇 개인지 먼저 묻는다 (1 에서 아래를 누르면 가진 만큼)"""
        shelf = lambda: {n: q for n, q in self.mem.state().bag.get(pocket, []) if q > 0}
        listed = lambda: self._on_task(R.TASK_BAG_LIST)
        have = shelf()
        if name not in have or not self._until(listed) or not self._aim_bag(self.BAG_POCKET_INDEX[pocket], list(have).index(name)):
            return f"the cursor did not reach {name} ({self._bag_at()})"
        self.bridge.press("A", hold=6, wait=30)
        if have[name] > 1:
            if not self._until(lambda: self._on_task(R.TASK_SELL_COUNT), 20):
                return f"{name}: it did not ask how many"
            self.bridge.press("DOWN", hold=4, wait=12)
            self.bridge.press("A", hold=6, wait=30)
        gone = lambda: shelf().get(name, 0) < have[name]
        for _ in range(4):                                   # 'I can pay $1500. Would that be okay?' 가 다 찍히면 YES 가 뜬다
            self.bridge.wait(150)
            self.bridge.press("A", hold=6, wait=30)
            if self._until(gone, 15):                        # 'Turned over the TM03 ...' 까지 찍혀야 가방에서 빠진다
                break
        else:
            return f"{name} was not sold"
        return "" if self._press_while_not(listed, ("A",), 8) else f"the list did not come back after {name}"

    def _close_shop(self) -> None:
        for _ in range(4):
            self.bridge.press("B", hold=6, wait=40)
        self._back_out()

    def _open_shop_at(self, clerk: str, index: int, name: str = "") -> bool:
        """말을 건 점원의 BUY 목록을 열고 커서를 index 줄에. 피드백(game1, 노랑시티): 'cursor did not reach HYPER POTION
        (row 0)' 가 두 번. BUY 의 A 가 'May I help you?' 글에 묻히면 목록이 안 열리고 DOWN 은 BUY/SELL/SEE YA 커서만
        움직인다 (row 는 지난번 값 0 그대로) -> 닫고 점원에게 한 번 더 말 건다"""
        for attempt in range(2):
            if attempt:
                self._close_shop()
                if "pressed A" not in self.do_go_to(clerk):
                    return False
            self._open_buy_list()
            row = self._live_row(name, index)
            if row < 0:
                return False                             # 이 상점은 아직 이 물건을 안 판다
            if self._shop_cursor_to(row):
                return True
        return False

    def _shop_again(self, mart: str) -> str:
        """리그 상점을 포기하게 되면 밖에 나갔다 와서 다시 산다 (세 번까지). 피드백 12/29 (game4): 약 20개를 산 뒤 목록이 세 번 안 열려
        $37239 을 든 채 혁진에게 갔다 (지면 절반을 잃는다)"""
        from . import guide
        from .story_emerald import LEAGUE_HALL
        rounds = self.__dict__.setdefault("_step_tries", {})
        if R.name != "emerald" or mart != LEAGUE_HALL or rounds.get("shop again", 0) >= 3:
            return ""
        rounds["shop again"] = rounds.get("shop again", 0) + 1
        guide.MART_GAVE_UP.discard(mart)
        self._buy_fails.pop(mart, None)
        return "Went outside to try again: " + self.do_go_to("EverGrandeCity")

    def _buy_failed(self, mart: str, give_up_at: int) -> bool:
        """이 상점에서 못 산 횟수를 센다. give_up_at 번째면 공략이 더 보내지 않게 하고 True"""
        from . import guide
        fails = self.__dict__.setdefault("_buy_fails", {})
        fails[mart] = fails.get(mart, 0) + 1
        if fails[mart] < give_up_at:
            return False
        guide.MART_GAVE_UP.add(mart)
        return True

    # B 와 A 를 번갈아 (A 두 번 연속은 없음). pret party_menu.c: 'Delete a move?' 와 'Stop learning X?' 는 둘 다 B = NO
    # 라 서로를 다시 부른다 -> B 만 누르면 영원히 못 나옴. B 다음 A 면 어느 쪽에서 시작해도 'Stop learning? YES' 로 끝난다
    ESCAPE_KEYS = ("B", "A", "B", "A", "B", "B", "B", "A", "B", "B", "B", "B")
