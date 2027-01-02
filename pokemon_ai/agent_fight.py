"""Agent 의 배틀 한 턴: 기술 고르기(do_fight), 교체(do_switch), 2:2 (agent_battle.py 에서 나눔)."""

from __future__ import annotations

import copy

from .advisor import HITS_BOTH
from .agent_common import *  # noqa: F401,F403
from .pairs import plan, reserve_cost
from .rom import R


def _lost_turn(me) -> bool:
    """상태 때문에 턴을 쉴 수 있는지 (기술 탓이 아니다). 피드백 16:19 (game1, 이연): 그라에나의 SWAGGER 로 혼란이 온 하리뭉이 두 턴을
    헛보냈다. 혼란과 헤롱헤롱은 status 에 없어서, 2배로 통하는 받아던지기를 '안 통한 기술' 로 쉬게 할 수 있었다"""
    return has_status(me, "SLP", "PAR", "FRZ") or bool(getattr(me, "confused", False) or getattr(me, "attracted", False))


class FightMixin:
    RESIDUAL_MOVES = ("LEECHSEED", "TOXIC", "POISONPOWDER", "POISONGAS", "WILLOWISP")   # 먼저 쓸 순서 (명중 높은 순)

    def do_fight(self, move: str) -> str:
        # 피드백(game1): 'switch PARAS' 가 매번 '방금 바꿨으니 싸운다'로 바뀌어 교체가 영영 안 됨 (지난 '요청'만 보고 막음).
        # 실제로 교체한 직후만 막도록, 싸우면 표시를 지운다
        self._did_switch = False
        st = self._settled()
        done = self._foe_down(st) or self._safari_run(st)
        if done:
            return done
        if not st.in_battle:
            return self._fight_outside_battle(move)
        self._fight_outside = 0
        done = self._before_move(st)
        if done:
            return done
        me, foe = st.battle_player, st.battle_enemy
        moves = me.moves if me else []
        slot = next((i for i, m in enumerate(moves) if plain(m.name) == plain(move)), None)
        # 피드백: 배틀 중 'Yes/No' 질문(기술 배우기, 포켓몬 바꾸기)에 'fight Yes' 로 답함 -> 버튼으로 바꿔 준다
        if slot is None and plain(move) in ("YES", "NO"):
            key = "A" if plain(move) == "YES" else "B"
            self.bridge.press(key, hold=6, wait=30)
            return f"answered {move.upper()} (pressed {key})."
        any_move = plain(move) in ("BEST", "")
        if slot is None and not any_move:
            names = ", ".join(m.name for m in moves) or "?"
            raise ValueError(f"'{move}' is not one of your moves ({names}). Use one of them or BEST. For other "
                             "questions or text use press_buttons (A = yes/next, B = no).")
        from .advisor import _move_scores, types_of
        scores = _move_scores(me, types_of(foe), foe) if me and foe else []
        raising = self.__dict__.pop("_raise_slot", None)
        why = self.__dict__.pop("_raise_note", None)
        done, slot, note = (self._pick_move(st, moves, scores, slot, any_move) if raising is None
                            else ("", raising, " (raising its power before it attacks)" if why is None else why))
        if done:
            return done
        slot, note = self._usable_move(moves, scores, slot, note)
        sig = (me.species_id if me else 0, me.hp if me else 0, tuple(m.pp for m in moves),
               foe.hp if foe else 0, foe.species_id if foe else 0, foe.level if foe else 0)
        same = getattr(self, "_fight_sig", None) == sig          # 지난번 fight 뒤로 아무것도 안 달라졌다
        done, skipped = self._fight_text_first(same, moves[slot].name if moves and slot < len(moves) else "move")
        if done:
            return done
        if same and why is None:                 # 앞을 내다본 답은 잠듦, 묶인 기술, 맞을 확률까지 이미 셈했다
            done = self._asleep_swap(st)
            if done:
                return done
            slot, note = self._after_no_change(me, moves, scores, slot, note, skipped)
        else:
            self._fail_streak = 0
        self._fight_sig, self._fight_slot = sig, slot
        self._battle_menu_reset()
        name = self._real_move = moves[slot].name if slot < len(moves) else f"move {slot + 1}"
        self._press_move(slot, 20)
        st = self._watch_move(st, slot)
        over = st.battle_enemy and st.battle_enemy.hp == 0 or st.party and not any(m.hp > 0 for m in st.party)
        down = self._foe_down(st) if st.in_battle and over else None
        if down:
            if "wild" in (st.battle_kind or "") or not st.in_battle:
                self._log_catch(foe, f"fainted from {name}")
            return f"FIGHT -> {name} (move {slot + 1}){note}. {down}"
        now = self._after_move(name, slot)
        self._note_repeats(me, name, now)
        return f"FIGHT -> {name} (move {slot + 1}){note}. Press A to read the battle text.{now}"

    def _fight_outside_battle(self, move: str) -> str:
        """배틀이 아닌데 fight 를 골랐다"""
        # 피드백(game1 STUCK, 챔피언로드 1F): 바위 옆에서 'fight STRENGTH' 14번 -> 배틀 밖 필드 기술은 go_to 가 쓴다
        name = move.strip().upper()
        field = name in ("STRENGTH", "CUT", "SURF", "FLY", "ROCK SMASH", "FLASH", "WATERFALL")
        n = self.__dict__.get("_fight_outside", 0) + 1
        self._fight_outside = n
        if field or n >= 3:
            self._fight_outside = 0
            why = (f"{name} outside battle is used by go_to by itself" if field else
                   "there is no battle (fight was pressed 3 times outside battle)")
            try:
                road = self._victory_road_hook()
            except Exception:
                road = ""
            if road:
                return f"({why}) " + road
            guided = self._guided_now()
            if guided:
                return f"({why}, so went to {guided} as the plan says) " + self.go_and_act(guided)
        # 피드백(game3 STUCK): 웅에게 말을 건 뒤 배틀 전 대사 중에 'fight' 만 반복 -> 대사를 넘겨 배틀로
        self.bridge.press("A", hold=6, wait=30)
        return ("The battle has not started yet (text is showing), so A was pressed to advance the text. "
                "Keep pressing A until the battle starts, then use fight.")

    def _before_move(self, st) -> str:
        """기술을 고르기 전에 할 일: 교체, 기력의조각, 쓰러진 자리 채우기, 회복, 2:2. 했으면 그 결과"""
        done = self._double_wait(st)
        if done:
            return done
        done = self._ahead_act(st)               # 사천왕전: 남은 배틀을 여러 번 쳐 보고 고른 행동
        if done is not None:
            return done
        if self._league_three(st):               # 내다보지 못할 때. 모의전과 같은 차례: 살리기 -> 능력 올리기 -> 나머지
            done = self._league_revive(st) or ("" if self._saving(st) else self._power_up(st))
            if done or self.__dict__.get("_raise_slot") is not None:
                return done
        done = self._switch_plan(st) or self._league_revive(st) or self._league_pp(st)
        if done:
            return done
        me, partner = st.battle_player, getattr(st, "battle_partner", None)
        double = "double" in (getattr(st, "battle_kind", "") or "")
        if double:
            done = self._double_replace(st)
            if done:
                return done
            if self._double_busy():
                return self._fight_double(st)      # 글이 나오는 중: 가방을 열지 않고 넘긴다
            done = self._pair_act(st)              # 풍과 란: 남은 배틀을 여러 번 쳐 보고 고른 약이나 기술
            if done is not None:
                return done or self._fight_double(st)
            if partner is not None and partner.hp > 0 and me and me.hp == 0:
                return self._fight_double(st)      # 2:2: 남은 한 마리로 싸운다
        if me and me.hp == 0 and any(m.hp > 0 for m in st.party):
            # 피드백(game4 STUCK): 싸우던 포켓몬이 기절(HP 0) -> 게임은 '다음 포켓몬 고르기' 화면인데 'fight LEECH LIFE'
            # 만 수십 번. 기술은 고를 수 없으니 살아 있는 포켓몬으로 바꾼다
            return "Your Pokemon fainted, so a move cannot be used: " + self.do_switch("BEST")
        return self._battle_heal(self._patient(st)[0]) or (self._fight_double(st) if double else "")

    # ---- 기술 고르기: (끝난 일, 기술 칸, 덧붙일 말) ----
    def _pick_move(self, st, moves, scores, slot, any_move: bool) -> tuple:
        """scores = advisor._move_scores (점수, 칸, 이름). slot = 모델이 고른 칸 (BEST 면 None)"""
        best, note = max(scores, default=None), ""
        if slot is None:  # BEST: 조언의 최선 기술
            slot = best[1] if best and best[0] > 0 else 0
        elif best and best[0] > 0:
            # 사용자 요청: 지금 포켓몬이 상대에게 낼 수 있는 최대 데미지를 쓰게. 고른 기술이 최선보다 확실히 약하면
            # (기대 데미지 70% 미만, 또는 최선은 쓰러뜨리는데 이건 못 함) 최선으로 바꾼다
            mine = next((x for x in scores if x[1] == slot), None)
            if mine is None or mine[0] < best[0] * 0.7:
                note = f" ({moves[slot].name} was weaker here, so the strongest move {best[2]} was used instead)"
                slot = best[1]
        if best and best[0] > 0 and in_league(getattr(st, "map_name", "")):
            from .advisor import spare_slot
            k = spare_slot(st.battle_player, st.battle_enemy)
            if k is not None and k != slot and moves[k].pp > moves[slot].pp:
                slot, note = k, f" ({moves[k].name} needs about as many turns and has more PP left, which nothing refills here)"
        if "trainer" in st.battle_kind:
            slot, note = self._boss_sleep(st, moves) or (slot, note)
        switching = getattr(self, "_no_dmg_switching", False)
        if "wild" in st.battle_kind and not switching:
            done, pick = self._wild_plan(st, scores, moves)
            if done:
                return done, slot, note
            slot, note = pick or (slot, note)
        if best is not None and best[0] <= 0:
            done = "" if switching else self._no_damage_left(st)
            if done:
                return done, slot, note
            if moves and any_move:
                slot, note = self._wear_down(st, moves) or (slot, note)
        return "", slot, note

    def _no_damage_left(self, st) -> str:
        """지금 포켓몬에게 데미지를 줄 기술이 없다 -> 교체나 도망"""
        # 피드백(game1): VENUSAUR 의 공격기 PP 가 다 떨어져 BEST = SWEET SCENT/GROWL 만 반복 (데미지 0).
        # 데미지를 줄 수 있는 다른 포켓몬이 있으면 바꾼다
        from .advisor import _move_scores, types_of
        me, foe = st.battle_player, st.battle_enemy
        ft, key = types_of(foe), (foe.species_id, foe.max_hp)
        others = [m for m in st.party if m.hp > 0 and not (m.species_id == me.species_id and m.level == me.level)]
        # 피드백(game2): 'You just switched ... no move that does damage ... sent out' 가 6번 -> 교체가 안 나가거나
        # 나온 포켓몬도 못 침. 같은 상대에게 이 자동 교체는 한 번만 하고, 그다음은 도망(야생)이나 _wear_down 으로
        if key != getattr(self, "_no_dmg_key", None) and not self._trapped(st) and \
                any(max((x[0] for x in _move_scores(m, ft)), default=0) > 0 for m in others):
            self._no_dmg_key = key
            self._no_dmg_switching = True
            try:
                return ("Your Pokemon has no move that does damage here (no PP left or status moves only), "
                        "so a Pokemon that can attack was sent out: " + self.do_switch("BEST"))
            finally:
                self._no_dmg_switching = False
        if "wild" in st.battle_kind and not self._ghost_marowak(st):
            # 피드백(game1): 혼자 남은 VENUSAUR 가 공격기 PP 0 으로 SWEET SCENT 만 씀 -> 야생이면 도망쳐 회복하러
            # 피드백(3회차 game2, 챔피언로드): PP 0 인 CHARIZARD 가 GOLBAT Lv44 앞에서 RUN 만 되풀이, HP 는 140 그대로.
            # pret: Lv42 에 배우는 MEAN LOOK 에 걸리면 도망도 교체도 턴 없이 막힌다 -> 안 되면 FIGHT (PP 가 모두 0 이면 STRUGGLE)
            if self._run_from(foe) is None:
                return ""
            return ("Your Pokemon has no move that does damage (no PP left) and no other Pokemon can attack, so "
                    "RUN was chosen. Heal at a Pokemon Center (it restores PP). Press A to read the text.")
        return ""

    def _wear_down(self, st, moves) -> tuple | None:
        """피드백(game1): 트레이너 배틀에서 VENUSAUR 공격기 PP 0 -> GROWL 만 씀. 도망칠 수 없으니 시간이 지나며 데미지를
        주는 기술(LEECH SEED: 풀 타입엔 안 통함, POISONPOWDER/TOXIC: 독/강철엔 안 통함)을 먼저 쓰고, 없으면 PP 가
        가장 적은 기술로 PP 를 빨리 다 써서 STRUGGLE(모든 PP 0 이면 나오는 공격)이 나오게 한다"""
        from .advisor import types_of
        foe = st.battle_enemy
        ft, key = types_of(foe), (foe.species_id, foe.max_hp)

        def hurts(m) -> bool:
            n = plain(m.name)
            return (n == "LEECHSEED" and "Grass" not in ft
                    or n in ("POISONPOWDER", "TOXIC", "POISONGAS") and "Poison" not in ft and "Steel" not in ft)
        live = [i for i, m in enumerate(moves) if m.pp > 0]
        slow = [i for i in live if hurts(moves[i])]
        if slow and getattr(self, "_dot_used", None) != key:
            self._dot_used = key
            return slow[0], (f" (no attacking move has PP left, so {moves[slow[0]].name} was used: it hurts the foe "
                             "every turn)")
        if live:
            slot = min(live, key=lambda i: moves[i].pp)
            return slot, (f" (no attacking move has PP left, so {moves[slot].name} was used to run out of PP: when every "
                          "move is at 0 PP your Pokemon uses STRUGGLE, which does damage)")
        return None

    def _usable_move(self, moves, scores, slot: int, note: str) -> tuple[int, str]:
        """고른 기술이 PP 0 이거나 이 상대에게 아무 일도 못 했던 기술이면 다른 기술로"""
        if moves and moves[slot].pp == 0:
            # 피드백(game1): VINE WHIP 의 PP 가 0 -> 첫 칸 SWEET SCENT(데미지 0)로 바뀜. PP 남은 것 중 가장 센 기술로
            left = [x for x in scores if moves[x[1]].pp > 0]
            usable = [i for i, m in enumerate(moves) if m.pp > 0]
            if usable:
                old, slot = moves[slot], (max(left)[1] if left and max(left)[0] > 0 else usable[0])
                why = f"cannot be used right now ({old.barred})" if getattr(old, "barred", "") else "has no PP left"
                note = f" ({old.name} {why}, so {moves[slot].name} was used instead)"
        ban = getattr(self, "_fight_ban", None)
        if ban and moves and slot < len(moves) and moves[slot].name == ban[0]:
            # 피드백(game3 STUCK): HAUNTER 가 PP 0 인 DREAM EATER 를 6번 (결과도 HP 도 그대로). 아무 일도 안 일어난
            # 기술은 이 상대에게 다시 고르지 않고, PP 가 남은 다른 기술 중 가장 센 것으로
            left = [x for x in scores if x[1] != slot and moves[x[1]].pp > 0 and x[0] > 0]
            alt = [i for i, m in enumerate(moves) if i != slot and m.pp > 0]
            if left or (alt and moves[slot].pp == 0):
                old, slot = moves[slot].name, max(left)[1] if left else alt[0]
                note = f" ({old} did nothing the last times, so {moves[slot].name} was used instead)"
        return slot, note

    # ---- 지난번과 똑같을 때 ----
    def _fight_text_first(self, same: bool, name: str) -> tuple[str, bool]:
        """메뉴가 아닌 화면이면 기술을 고르지 않고 먼저 치운다. (한 일, 지난번에도 이렇게 넘어갔는지)"""
        scr = self._ctrl_screen(0) if same else None
        self._fight_wait = self.__dict__.get("_fight_wait", 0) + 1 if scr in ("busy", "party", "bag") else 0
        skipped = self.__dict__.pop("_fight_skipped", False)
        if self._fight_wait > 2 or scr not in ("busy", "party", "bag"):
            return "", skipped
        self._fight_skipped = True
        if scr != "busy":
            for _ in range(2):
                self.bridge.press("B", hold=6, wait=40)
            return f"A {scr} screen was open, so B closed it. Use fight again when the FIGHT menu shows.", skipped
        # 피드백(game1/game2): ONIX 92/92 에 SURF 를 고른 뒤 같은 상태 -> 'SURF did not work (DISABLED?)'
        # 로 BODY SLAM, ZAPDOS 는 DRILL PECK 대신 FLY. 실제로는 아직 대사/애니메이션 중 (pret gBattlerControllerFuncs
        # 가 메뉴가 아님) 이라 턴이 안 돌았을 뿐 -> 기술을 바꾸지 않고 A 로 대사만 넘긴다
        for _ in range(3):
            self.bridge.press("A", hold=6, wait=40)
        return (f"The battle text is still running (no menu open: {scr}), so A was pressed to advance it. "
                f"Your {name} choice stays; use fight again when the FIGHT menu shows."), skipped

    def _asleep_swap(self, st) -> str:
        """피드백(game3 STUCK, 칸나 방): 라프라스가 YAWN 으로 잠든 채 'fight ICE BEAM' 6번+ (상대 SLOWBRO 10/176).
        잠든 채 상태가 그대로면 깨어 있는 다른 포켓몬 (데미지 기술 있고 가장 높은 레벨) 으로 바꾼다"""
        me = st.battle_player
        if not has_status(me, "SLP") or self._trapped(st):
            return ""
        awake = [m for m in st.party if m.hp > 0 and not has_status(m, "SLP")
                 and not (m.species_id == me.species_id and m.level == me.level)
                 and any(mv.power and mv.pp > 0 for mv in m.moves)]
        key = (me.species_id, me.level, st.battle_enemy.species_id if st.battle_enemy else 0)
        if not awake or getattr(self, "_sleep_swap", None) == key:
            return ""
        self._sleep_swap = key
        mon = max(awake, key=lambda m: (m.level, m.hp))
        return (f"{me.species} is asleep and nothing changed, so the awake {mon.species} takes over: "
                + self.do_switch(f"{mon.species} Lv{mon.level}"))

    def _after_no_change(self, me, moves, scores, slot: int, note: str, skipped: bool) -> tuple[int, str]:
        """지난번 fight 뒤로 HP 도 PP 도 그대로다: 열린 창을 닫고, 그 기술 탓이 분명하면 다른 기술로"""
        # 피드백(game1): ZUBAT 24/24, LEECH LIFE PP 10 그대로 'fight LEECH LIFE' 6번 -> 기술이 안 나가고 있음.
        # 파티 화면이나 질문 창이 열려 있으면 FIGHT 를 못 누름 -> B 로 닫고 기다린 뒤 다시
        for _ in range(4):
            self.bridge.press("B", hold=6, wait=40)
        # 피드백(game3): 상대 KADABRA 의 DISABLE 로 VINE WHIP 이 묶여 'is disabled!' -> 기술 화면으로 되돌아감.
        # 묶인 기술은 gBattleMons 에 안 나오니, 같은 상태가 되풀이되면 방금 고른 기술 말고 다른 기술을 쓴다
        last = getattr(self, "_fight_slot", None)
        alt = [i for i, m in enumerate(moves) if i != last and m.pp > 0]
        # 피드백(game3): ZAPDOS 가 DRILL PECK 대신 THUNDER WAVE (데미지 0) 로 바뀜 -> 데미지를 주는 다른 기술만 고른다.
        # 없으면 같은 기술을 다시 (B 로 창은 닫았다)
        hit = [x for x in scores if x[1] != last and moves[x[1]].pp > 0 and x[0] > 0]
        # 피드백(game1): SOLARBEAM 은 첫 턴에 빛을 모으기만 해서 상대 HP 가 그대로 -> 'did not work' 로 VINE WHIP.
        # 2턴 기술은 같은 상태가 한 번 더 되풀이될 때만 바꾼다
        two = bool(moves) and slot < len(moves) and plain(moves[slot].name) in self.TWO_TURN_MOVES
        charge = two and self.__dict__.get("_charge_wait", 0) < 1
        self._charge_wait = self.__dict__.get("_charge_wait", 0) + 1 if charge else 0
        # 피드백(game1): GEODUDE 의 ROCK TOMB (명중 80) 이 한 번 빗나가 상태가 같았을 뿐인데 'did not work' 로 TACKLE.
        # 한 번 빗나가는 건 흔하다 -> 같은 상태가 두 번 이어질 때만 기술 탓으로 본다 (DISABLE 은 몇 턴 간다)
        self._fail_streak = self.__dict__.get("_fail_streak", 0) + 1
        # 기술 탓이 아닌 경우. skipped = 지난번엔 기술을 고르지도 않았다 (피드백 game1: 파티 화면을 B 로 닫은 직후
        # 'DRILL PECK did not work' 로 SHOCK WAVE). 상태 이상 (피드백 game2: 마비로 쉰 턴에 EMBER 를 METAL CLAW 로)
        # 정말로 턴을 쉬었으면 두세 번 안에 HP 나 PP 가 달라진다. 넷이나 똑같으면 게임이 그 기술을 받아 주지 않는 것이다
        # (피드백 19:36 game4 STUCK: 혼란 상태라 100번 넘게 '턴을 쉰 것' 으로 봤다)
        if last != slot or skipped or charge or _lost_turn(me) and self._fail_streak < 4:
            return slot, note
        old = moves[slot].name if slot < len(moves) else ""
        if self._fail_streak >= 2 and (hit or (alt and not any(x[0] > 0 for x in scores))):
            slot = max(hit)[1] if hit else alt[0]
            note = f" ({old} did not work last time (maybe DISABLED), so {moves[slot].name} was used instead)"
        elif self._fail_streak >= 3 and alt and not hit:
            # 피드백(game1 STUCK): DROWZEE 1/47 의 DISABLE 로 RAZOR LEAF 가 묶였는데 나머지가 전부 변화기라 6번 반복.
            # 데미지가 쌓이는 변화기 (씨뿌리기/독) 를 먼저, 없으면 다른 기술
            rank = {n: k for k, n in enumerate(self.RESIDUAL_MOVES)}
            slot = min(alt, key=lambda i: rank.get(plain(moves[i].name), len(rank)))
            note = f" ({old} did not work 3 times (maybe DISABLED), so {moves[slot].name} was used instead)"
        return slot, note

    # ---- 버튼과 결과 ----
    def _press_run(self) -> None:
        self._battle_menu_reset()
        self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("RIGHT", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)

    def _press_move(self, slot: int, wait: int) -> None:
        """행동 메뉴의 왼쪽 위에서: FIGHT -> 2x2 기술 칸의 slot 번째"""
        self.bridge.press("A", hold=6, wait=30)            # FIGHT
        self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("LEFT", hold=4, wait=8)
        if slot % 2:
            self.bridge.press("RIGHT", hold=4, wait=8)
        if slot >= 2:
            self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=wait)

    def _after_move(self, name: str, slot: int) -> str:
        """피드백(game1): 'fight VINE WHIP' 결과 문장이 매번 똑같아 배틀이 진행 중인데도 '같은 결과 6번' 으로 멈춤 신고
        + A x3. HP/PP 를 붙여 진행되면 결과가 달라지게 한다"""
        try:
            after = self.mem.state()
            me, foe = after.battle_player, after.battle_enemy
            if after.in_battle and me and foe:
                pp = me.moves[slot].pp if slot < len(me.moves) else "?"
                # 피드백(3회차 game4, 챔피언로드): BLASTOISE 가 SURF PP 10 그대로 세 번 맞기만 했는데 까닭을 알 수 없었다
                bad = f", {me.status}" if getattr(me, "status", "") else ""
                return (f" Now: your {me.species} HP {me.hp}/{me.max_hp}{bad} ({name} PP {pp}), "
                        f"foe {foe.species} HP {foe.hp}/{foe.max_hp}{self._why_unhurt(foe)}.")
        except Exception:
            pass
        return ""

    def _why_unhurt(self, foe) -> str:
        """피드백 11:15 (game2/3/4): 코터스에게 두 번을 써도 HP 가 그대로인 까닭을 알 수 없었다 -> 그대로면 상대가 마지막에 쓴 기술도 적는다"""
        from .gamedata import MOVES
        if (getattr(self, "_fight_sig", None) or (0,) * 4)[3] != foe.hp:
            return ""
        last = int.from_bytes(self.mem.r.read(R.LAST_MOVES + 2, 2), "little")
        return f" (it used {MOVES[last][0]})" if last in MOVES else ""

    def _note_repeats(self, me, name: str, now: str) -> None:
        """같은 기술에 같은 결과가 두 번이면 이 상대에게는 그 기술을 쉬게 한다 (_usable_move 가 읽는다)"""
        rep, n = getattr(self, "_fight_rep", (None, 0))
        n = n + 1 if rep == (name, now) else 1
        self._fight_rep = ((name, now), n)
        # 마비/잠듦으로 턴을 쉰 건 기술 탓이 아니다
        # 피드백 17:01 (game1, 은송전): FACADE PP 16 그대로 두 번 -> 'did nothing' 으로 더 약한 SMELLINGSALT. 상대가 먼저 움직이는 동안
        # 읽었을 뿐, 그 뒤에 나갔다 (PP 15). PP 가 그대로면 아직 안 나간 것이니 세 번 이어질 때만 (PP 0 은 두 번)
        if now and n >= (2 if "PP 0)" in now else 3) and not _lost_turn(me):
            self._fight_ban = (name,)
        elif getattr(self, "_fight_ban", None) and self._fight_ban[0] != name:
            self._fight_ban = None

    # pret battle_moves.h: .target 이 MOVE_TARGET_SELECTED 가 아닌 기술 (2:2 에서 대상 고르기 화면이 안 뜸:
    # 둘 다 / 자신 / 무작위 / 상대 필드). battle_controller_player.c HandleInputChooseMove
    NO_TARGET_MOVES = frozenset([13, 14, 37, 39, 43, 45, 51, 54, 57, 59, 68, 74, 75, 80, 81, 89, 96, 97, 100, 104, 105,
                                 106, 107, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 129, 133, 135, 145,
                                 150, 151, 153, 156, 157, 159, 160, 164, 176, 181, 182, 187, 191, 194, 195, 196, 197,
                                 200, 201, 203, 208, 214, 215, 219, 222, 226, 230, 234, 235, 236, 239, 240, 241, 243,
                                 253, 254, 256, 257, 258, 266, 267, 268, 270, 273, 274, 275, 277, 278, 284, 286, 287,
                                 288, 289, 293, 294, 298, 300, 303, 304, 312, 314, 322, 323, 330, 334, 336, 339, 346,
                                 347, 349])

    DOUBLE_LOOKS = 120          # 한 번 볼 때 24프레임: 네 마리의 기술과 글, 쓰러진 뒤의 경험치와 다음 상대까지 (게임 시간 48초)

    def _double_wait(self, st) -> str:
        """2:2: 글과 연출이 나오는 중이면 끝날 때까지 넘기고, 메뉴가 열리면 새로 읽은 상태로 이어서 고른다. 할 일이 없으면 ''.
        전에는 글을 넘길 때마다 AI 를 불러 한 턴에 서너 번씩 생각했다 (점검 12/29, 풍과 란전: 왼쪽 기술, 오른쪽 기술, 글, 글)"""
        if "double" not in (getattr(st, "battle_kind", "") or "") or self.__dict__.get("_dbl_waiting"):
            return ""
        seen, still = None, 0
        for looks in range(self.DOUBLE_LOOKS):
            scr = {self._ctrl_screen(b) for b in (0, 2)}
            ours = st.party[:3] if "partner" in st.battle_kind else st.party        # 성호와 함께면 우리 셋이 쓰러지면 진다
            if scr - {"busy", None} or scr == {None} or self._asked_to_learn() or ours and not any(m.hp > 0 for m in ours):
                break
            now = (self._script_at(), tuple(m.hp for m in st.party))
            seen, still = now, still + 1 if now == seen else 0
            if still % 10 == 9:                      # B 로 안 넘어가는 글
                self.bridge.press("A", hold=6, wait=18)
                st = self._glimpse()
            else:
                st = self._skim()
            if not st.in_battle:
                return "The double battle is over."
        else:
            return ""                                # 메뉴가 끝내 안 열렸다: 어디서 멈췄는지 적고 돌아간다 (_double_text)
        if not looks:
            return ""
        self._dbl_waiting = True
        try:
            return self.do_fight("BEST")
        finally:
            self._dbl_waiting = False

    def _double_busy(self) -> bool:
        """2:2 에서 행동이나 기술을 고르는 메뉴가 아직 없는지. 피드백 09:12 (game3, 123번도로): 글이 나오는 중에 가방을 열려다 실패했다"""
        scr = {self._ctrl_screen(b) for b in (0, 2)}
        return scr != {None} and not scr & {"action", "move"}

    def _patient(self, st, want: int | None = None) -> tuple:
        """약을 줄 쪽이 앞에 온 (상태, 파티 화면의 칸). 2:2 에서 오른쪽 포켓몬이 더 다쳤으면 둘을 바꿔 본다: 전에는 왼쪽만 고쳤다.
        파티 화면의 앞 두 칸은 왼쪽, 오른쪽 차례 (pret party_menu.c BufferBattlePartyOrderBySide). want = 이미 고른 칸"""
        me, partner = st.battle_player, getattr(st, "battle_partner", None)
        foe, foe2 = st.battle_enemy, getattr(st, "battle_enemy2", None)
        if "double" in (getattr(st, "battle_kind", "") or "") and foe and foe2 and foe.hp <= foe.max_hp * 0.25 < foe2.hp:
            st = copy.copy(st)                  # 왼쪽 상대가 쓰러졌거나 거의 쓰러졌으면 남은 쪽을 보고 정한다
            st.battle_enemy, st.battle_enemy2 = foe2, foe
        if want == 0 or want is None and (
                "double" not in (getattr(st, "battle_kind", "") or "") or "partner" in st.battle_kind or not me or partner is None or partner.hp <= 0
                or 0 < me.hp and me.hp * partner.max_hp <= partner.hp * me.max_hp):
            return st, 0
        st = copy.copy(st)
        st.battle_player, st.battle_partner = partner, me
        return st, 1

    def _double_replace(self, st) -> str:
        """피드백(game3): 2:2 에서 ZUBAT 이 쓰러진 뒤 'LAPRAS -> SURF' 만 반복 -> 게임은 '다음 포켓몬 고르기' 파티 화면.
        pret party_menu.c 2:2 배틀 파티 화면: 왼쪽 두 칸 = 지금 싸우는 둘 (0, 1), 오른쪽 네 칸 = 나머지 (2~5, 원래 순서).
        RIGHT 로 오른쪽 첫 칸, DOWN 으로 내려가 A -> SHIFT(A). 강제 교체 화면의 B 는 하위 메뉴만 닫는다"""
        ally = "partner" in (st.battle_kind or "")          # 옆은 성호의 포켓몬 (파티 뒤의 세 칸): 우리 셋만 본다
        actives = [m for m in (st.battle_player, None if ally else getattr(st, "battle_partner", None)) if m is not None]
        if not any(m.hp == 0 for m in actives):
            return ""
        used = set()
        rest = []
        for i, m in enumerate(st.party[:3] if ally else st.party):
            k = next((j for j, a in enumerate(actives) if j not in used and a.species_id == m.species_id
                      and a.level == m.level), None)
            if k is not None:
                used.add(k)
                continue
            rest.append(m)
        alive = [(k, m) for k, m in enumerate(rest) if m.hp > 0]
        if not alive:
            return ""
        key = (tuple(m.hp for m in st.party), getattr(st.battle_enemy, "hp", None))
        if getattr(self, "_double_rep_key", None) == key:
            return ""                      # 같은 상태에서 이미 해 봤으면 기술 고르기로
        self._double_rep_key = key
        # 점검 12/29: 레벨만 보고 냈다 -> 남은 두 상대와의 상성과 남은 HP 를 본다 (못 읽으면 레벨)
        foes = [f for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None and f.hp > 0]
        beside = next((m for m in (st.battle_player, getattr(st, "battle_partner", None)) if m is not None and m.hp > 0), None)
        rank = lambda m: reserve_cost(m, foes, beside)
        alive.sort(key=lambda km: rank(km[1]))
        k, mon = alive[(self.__dict__.get("_double_rep_try", 1) - 1) % len(alive)] if self.__dict__.get(
            "_double_rep_try") else alive[0]
        press = self._tap
        for _ in range(2):
            press("B", 30)
        try:
            menu_open = bool(self.mem.u32(self.G_PARTY_MENU + 4))
        except Exception:
            menu_open = False
        # 피드백(game3 진단): '[screen party/busy, menu 0, cursor 0 -> 1]' - 배틀 컨트롤러는 파티 고르기
        # (WaitForMonSelection) 인데 gPartyMenu.task 는 0 으로 읽힘 -> 커서(slotId)는 움직이니 화면 쪽을 믿는다
        party_screen = "party" in (self._ctrl_screen(0), self._ctrl_screen(2))
        menu_open = menu_open or party_screen
        if menu_open:
            # 피드백(game3, 2:2 128번 'ZAPDOS was sent out' 인데 안 나옴): pret UpdatePartySelectionDoubleLayout 에서
            # 0 칸의 UP 은 CANCEL, CANCEL 의 UP 은 마지막 칸(5) -> 예전 'LEFT, UP, UP, RIGHT' 는 5 칸에서 시작해
            # DOWN 이 CANCEL 로 감. gPartyMenu.slotId 를 읽어 오른쪽 칸 (2 + k) 에 맞춘다 (DOWN/UP 은 한 칸씩)
            self.bridge.wait(20)
            target = 2 + k
            try:
                # 파티 화면이 열려 있는 동안 gPlayerParty 는 배틀 순서 (pret UpdatePartyToBattleOrder) -> 그대로 읽어 고른다
                bp = self.mem.state().party
                # 함께 싸우는 배틀의 차례: 나온 우리 것, 성호 것, 우리 둘, 성호 둘 (pret BufferBattlePartyOrder)
                slots = sorted((i for i in range(2, 4 if ally else len(bp)) if bp[i].hp > 0), key=lambda i: (*rank(bp[i])[:3], i))
                if slots:
                    target = slots[(max(self.__dict__.get("_double_rep_try", 1), 1) - 1) % len(slots)]
                    mon = bp[target]
            except Exception:
                pass
            self._party_cursor_fix(target, force=party_screen)
        else:
            for b in ("LEFT", "UP", "UP", "RIGHT"):
                press(b, 12)
            for _ in range(k):
                press("DOWN", 12)
        try:
            diag = (f" [screen {self._ctrl_screen(0)}/{self._ctrl_screen(2)}, menu {int(menu_open)}, cursor "
                    f"{self.mem.u8(self.G_PARTY_MENU + 9)}]")
        except Exception:
            diag = ""
        press("A", 40)                     # SHIFT / SUMMARY / CANCEL
        press("A", 150)
        try:
            after = self.mem.state()
            now = [m for m in (after.battle_player, getattr(after, "battle_partner", None)) if m is not None]
            if after.in_battle and any(m.hp == 0 for m in now):
                diag += f" (not seen in battle yet; screen after {self._ctrl_screen(0)}/{self._ctrl_screen(2)})"
        except Exception:
            pass
        return (f"Double battle: one of your Pokemon fainted, so {mon.species} Lv{mon.level} was sent out{diag}. "
                "Press A to read the text.")

    G_CTRL_FUNCS, CTRL_SCREENS = R.CONTROLLER_FUNCS, R.CONTROLLER_SCREENS

    def _ctrl_screen(self, battler: int):
        """pret: gBattlerControllerFuncs[battler] (플레이어 컨트롤러 함수) -> 화면 이름. 못 읽으면 None"""
        try:
            f = self.mem.u32(self.G_CTRL_FUNCS + 4 * battler) & ~1
        except Exception:
            return None
        if not f:
            return None
        return self.CTRL_SCREENS.get(f, "busy" if 0x08000000 <= f < 0x0A000000 else None)

    WATCH, WATCH_KO, WATCH_HIT = 8, 40, 18         # 한 번 볼 때 24프레임

    def _watch_move(self, st, slot: int):
        """고른 기술이 나가는 것을 지켜본다. 보통은 HP 가 처음 바뀔 때까지만: 나머지 연출이 도는 동안 AI 가 다음 수를 생각한다.
        이번에 쓰러질 것 같은 상대면 (데미지 계산으로 넷에 하나 넘게) 우리 기술이 맞을 때까지 본다: 쓰러지면 바로 그 뒤의 글을 읽어서,
        글만 넘기는 턴이 따로 생기지 않는다"""
        from .advisor import damage
        me, foe = st.battle_player, st.battle_enemy
        if not me or not foe or slot >= len(me.moves):
            return st
        hit = damage(me, foe, me.moves[slot])
        ko = hit is not None and foe.hp <= 0.25 * hit[0] + 0.75 * hit[1]
        left, hp, foe_hp, pp = self.WATCH_KO if ko else self.WATCH, me.hp, foe.hp, me.moves[slot].pp
        while left > 0 and self._ctrl_screen(0) == "busy":
            st, left = self._skim(), left - 1
            me, foe = st.battle_player, st.battle_enemy
            if not st.in_battle or not me or not foe or me.hp == 0 or foe.hp != foe_hp or (me.hp != hp and not ko):
                break
            if slot < len(me.moves) and me.moves[slot].pp < pp:
                left = min(left, self.WATCH_HIT)         # 우리 기술이 나갔다: 맞든 빗나가든 곧 끝난다
        return st

    TURN_WAITS = 96          # 한 번 볼 때 24프레임: 길어도 게임 시간 40초쯤 (양쪽 기술 + 화상/독 + 도구)

    def _settled(self):
        """지난 턴이 다 끝난 뒤의 상태. 피드백(game1, 실프 라이벌): VENUSAUR HP 3/136 에 고급상처약이 남았는데 못 쓰고 짐.
        상대 기술만 끝나고 우리 기술은 아직일 때 가방을 열기 시작해서, 중간에 열린 메뉴를 잘못 누른 것으로 보인다.
        둘 다 살아 있고 컨트롤러가 메뉴를 기다리지 않으면 (busy) 행동 메뉴가 뜰 때까지 B 로 대사만 넘긴다"""
        st = self.mem.state()
        for _ in range(self.TURN_WAITS):
            me, foe = st.battle_player, st.battle_enemy
            if (not st.in_battle or not me or not foe or me.hp == 0 or foe.hp == 0
                    or "double" in (st.battle_kind or "") or self._ctrl_screen(0) != "busy"):
                break                 # 쓰러진 뒤에는 기술 배우기/교체 질문이 나온다: B 로 답하지 않는다
            st = self._skim()
        return st

    def _double_text(self, scr: dict) -> str:
        """2:2 에서 메뉴가 없을 때 (글, 연출) A 로 넘긴다. 누를 때마다 화면을 다시 읽는다: 메뉴가 열렸는데 A 를 더 누르면 첫 기술이
        나가고, '기술을 지우고 배울까?' 에 A 만 누르면 첫 기술 (라프라스의 ICE BEAM) 이 지워지거나, 그게 비전머신이면 끝없이 돈다.
        피드백(game2 STUCK, 챔피언로드 3F): 같은 문장 6번으로 신고됐는데 무엇을 기다리는지 안 보임 -> 배틀 스크립트 위치를 적는다
        (진행되면 문장이 달라져 막힘으로 세지 않고, 진짜 막히면 어디인지 보인다)"""
        for i in range(2 + min(self._dbl_same, 3)):
            asked = self._asked_to_learn()
            if asked:
                return "Double battle: " + self._answer_learn(*asked)
            if i and not {self._ctrl_screen(b) for b in (0, 2)} <= {"busy", None}:
                break
            other = "bag" in scr.values() or (self._dbl_same >= 5 and i % 2)     # A 로 안 넘어가는 화면
            self._tap("B" if other else "A", 40)
        try:
            at = f", script {self.mem.u32(self.G_SCRIPT):08X}"
        except Exception:
            at = ""
        return (f"Double battle: no menu is open yet (battle text or animation: {scr[0]}/{scr[2]}{at}), "
                "so A was pressed to advance the text.")

    def _aim(self, b: int, aim, turn: bool) -> None:
        """대상 고르기 (pret HandleInputChooseTarget): 커서는 왼쪽 상대에서 시작하고 (쓰러졌으면 오른쪽), LEFT 는 오른쪽 상대, 우리 오른쪽,
        우리 왼쪽, 왼쪽 상대 차례로 돈다. 커서를 읽으며 맞춘다. 화면을 못 읽으면 (turn) 한 번만 돌린다"""
        def at():
            screen = self._ctrl_screen(b)
            try:
                return self.mem.u8(R.TARGET_CURSOR) if screen == "target" else screen
            except Exception:
                return None
        for i in range(3 if aim is not None else 0):
            now = at()
            if now == aim or now is None and (i or not turn) or isinstance(now, str):      # 다른 화면이면 A 만 (전과 같다)
                break
            self.bridge.press("LEFT", hold=4, wait=12)
        self.bridge.press("A", hold=6, wait=40)

    def _menu_opens(self, b: int) -> bool:
        """오른쪽 포켓몬의 행동 메뉴가 열릴 때까지 (길어야 2초쯤). 구멍파기 두 번째 턴처럼 메뉴가 안 열리는 때도 있다"""
        for _ in range(12):
            if self._ctrl_screen(b) in ("action", "move"):
                return True
            self.bridge.wait(8)
        return False

    def _fight_double(self, st) -> str:
        """2:2 배틀: 한 번에 우리 두 포켓몬의 기술을 차례로 고른다 (왼쪽 먼저). 누구를 무엇으로 때릴지는 둘을 함께 보고 정한다
        (pairs.plan). 점검 12/29: 전에는 둘 다 왼쪽 상대만 보고 골라 왼쪽만 때렸다. B 는 앞 포켓몬의 선택을 취소하므로 누르지 않는다"""
        from .advisor import _move_scores, types_of
        foes = [f for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None and f.hp > 0]
        foe = foes[0] if foes else st.battle_enemy
        mate = getattr(st, "battle_partner", None)
        ally = mate if "partner" in (st.battle_kind or "") else None                 # 성호의 포켓몬은 스스로 싸운다
        others = len(foes) - 1 + sum(m is not None and m.hp > 0 for m in (st.battle_player, mate))
        pairs = [(b, m) for b, m in ((0, st.battle_player), (2, None if ally else mate)) if m is not None and m.hp > 0]
        # 피드백(game4 STUCK 24분, 챔피언로드 3F 2:2): 썬더 기절 + 니드퀸 기절, 데구리만 남음 -> 같은 버튼만 반복.
        # pret battle_controller_player.c: gBattlerControllerFuncs[배틀러] 로 지금 화면을 읽고 그에 맞게 누른다
        scr = {b: self._ctrl_screen(b) for b in (0, 2)}
        sig = (tuple(m.hp for m in st.party), tuple(getattr(f, "hp", -1) for f in
               (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None), tuple(scr.values()))
        self._dbl_same = self.__dict__.get("_dbl_same", 0) + 1 if self.__dict__.get("_dbl_sig") == sig else 0
        self._dbl_sig = sig
        press = lambda b, w=30: self.bridge.press(b, hold=6, wait=w)
        if any(v is not None for v in scr.values()):
            vals = set(scr.values())
            if "party" not in vals:
                self._double_rep_try = 0
            if "target" in vals:
                b = next(b for b, v in scr.items() if v == "target")
                aim = self._pair_moves(st).get(b, (0, None))[1] or next((x[3] for x in plan(st) or () if x[0] == b), None)
                self._aim(b, aim, False)
                return "Double battle: the target screen was open, so the target was chosen. Press A to read the text."
            if "move" in vals:
                press("B", 20)                 # 기술 화면 -> 행동 화면 (선택 취소 아님)
            elif "party" in vals:
                # 피드백(game3, 챔피언로드 3F 2:2 148번): 파티 화면(강제 교체)이 열려 있는데 '같은 상태에서 이미 해 봄'
                # 이라 교체를 안 하고 B 만 (강제 교체 화면은 B 로 안 닫힘). 화면이 파티면 항상 다시, 후보를 바꿔 가며
                self._double_rep_key = None
                self._double_rep_try = self.__dict__.get("_double_rep_try", 0) + 1
                rep = self._double_replace(st)
                if rep:
                    return rep
                press("B", 20)
            elif "action" not in vals:
                return self._double_text(scr)
            ready = {b for b, v in scr.items() if v in ("action", "move")}
            pairs = [(b, m) for b, m in pairs if b in ready] or pairs
        elif self._dbl_same >= 2:
            # 화면을 못 읽고 같은 상태가 반복: A 로 대사 넘기기 / B 로 하위 메뉴 닫기를 번갈아 해 본다
            if self._dbl_same % 2 == 0:
                for _ in range(3):
                    press("A", 40)
                return "Double battle did not change, so A was pressed 3 times to advance the text."
            press("B", 20)
        used, two = [], len(foes) == 2
        # 왼쪽이 기술을 고른 뒤에야 오른쪽 메뉴가 열린다 (pret HandleTurnActionSelectionState). 전에는 그때마다 AI 를 한 번 더 불렀다 -> 이어서 고른다
        now = (*sig[:2], tuple(mv.pp for m in (st.battle_player, mate) if m for mv in m.moves))
        first, late = pairs[0][0] == 0 if pairs else False, []
        if [b for b, _ in pairs] == [0] and scr[0] is not None and ally is None and mate is not None and mate.hp > 0:
            late = [(2, mate)]
        # 둘을 함께 정한다. 왼쪽이 공격 말고 약을 쓴 턴이면 오른쪽만
        joint = first or self.__dict__.get("_dbl_left") == now
        self._dbl_left = now if first else None
        best = {b: (slot, aim) for b, _, slot, aim in plan(st, None if joint else {b for b, _ in pairs}) or ()}
        best.update(self._pair_moves(st))                       # 풍과 란: 내다보고 고른 것
        for b, me in pairs + late:
            if (b, me) in late and not self._menu_opens(b):
                break
            moves = me.moves
            if not moves:
                continue
            slot, aim = best.get(b, (None, None))
            if slot is None:                                     # 능력치를 못 읽었거나 통하는 기술이 없다
                scores = _move_scores(me, types_of(foe), foe) if foe else []
                live = [x for x in scores if moves[x[1]].pp > 0]
                slot = max(live)[1] if live and max(live)[0] > 0 else next((i for i, mv in enumerate(moves) if mv.pp > 0), 0)
            self.bridge.press("UP", hold=4, wait=8)
            self.bridge.press("LEFT", hold=4, wait=8)
            self._press_move(slot, 40)
            # pret: 대상 화면은 '지금 포켓몬 말고 살아 있는 배틀 포켓몬 (우리 편 포함)' 이 2 이상일 때만
            if moves[slot].id not in self.NO_TARGET_MOVES and others >= 2:
                self._aim(b, aim, two and aim == 3)
            used.append(f"{me.species} -> {moves[slot].name}"
                        + (f" on {foes[aim == 3].species}" if two and aim else " on both foes" if two and moves[slot].id in HITS_BOTH else ""))
        self._real_move = " + ".join(x.split(" -> ")[1] for x in used)
        shown = lambda *mons: " and ".join(f"{m.species} {m.hp}/{m.max_hp}" for m in mons if m is not None and m.hp > 0)       # 턴마다 달라지게
        return ("Double battle (two of your Pokemon fight at once): " + "; ".join(used or ["no move chosen"])
                + f" [{shown(st.battle_player, mate)} against {shown(*foes)}]. "
                + (self._pair_note(self.__dict__.get("_pair_choice")) if self._looks_pair(st) else "") + "Press A to read the battle text.")

    def do_switch(self, pokemon: str, by_model: bool = False) -> str:
        st = self._settled()
        if by_model:
            if (self._looks_ahead(st) or self._looks_pair(st)) and st.battle_player and st.battle_player.hp > 0:
                return self.do_fight("BEST")     # 바꿀지 말지도 내다보고 고른다
            done, pokemon = self._second_guess_switch(st, pokemon)
            if done:
                return done
        done = self._foe_down(st) or self._safari_run(st)
        if done:
            return done
        if not st.in_battle:
            return self._switch_outside_battle()
        if "double" in (getattr(st, "battle_kind", "") or ""):
            # 피드백(game4 STUCK, 챔피언로드 3F 2:2): 썬더가 쓰러지고 남은 건 이미 나와 있는 데구리뿐인데 'switch GRAVELER'
            # 6번. 2:2 는 교체 대신 빈 자리를 채우거나 (_double_replace) 남은 포켓몬으로 싸운다
            return self._double_wait(st) or self._double_replace(st) or (
                "In a double battle you do not switch; your Pokemon fight: " + self._fight_double(st))
        me, foe = st.battle_player, st.battle_enemy
        if self._trapped(st):
            return f"{foe.species} keeps {me.species} from switching out, so it fights: " + self.do_fight("BEST")
        same = [i for i, m in enumerate(st.party) if me and m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0 and not (same and i == active)]
        alive = [im for im in alive if not self._viewer_benched(im[1])] or alive      # 시청자가 빼 달라고 함
        if not alive:
            if me and me.hp > 0:
                return "No other Pokemon can fight, so you fight this turn: " + self.do_fight("BEST")
            raise ValueError("you have no other Pokemon that can fight")
        ahead = self._ahead_send(st, alive)
        done, pick, note = ("", *ahead) if ahead else self._choose_fighter(st, alive, pokemon)
        if done:
            return done
        idx, mon = pick
        fainted = bool(me and me.hp == 0)
        # 피드백(game1): switch IVYSAUR -> PARAS -> IVYSAUR ... 교체만 반복하며 턴을 버림. 방금 바꿨으면 싸운다
        last = (list(getattr(self, "recent", None) or self.learn.progress.recent)[-1:] or [""])[0]
        if not fainted and str(last).startswith("switch") and getattr(self, "_did_switch", False):
            # 피드백(game1): 거절 메시지를 무시하고 'switch IVYSAUR' 만 반복 (상대 EKANS HP 1). 거절 대신 바로 싸운다
            return "You just switched, so this turn you fight instead: " + self.do_fight("BEST")
        self._did_switch = True
        if foe is not None:
            self._switch_lock = (mon.species_id, mon.level, foe.species_id, foe.max_hp)
        return note + self._send_out(st, idx)

    def _send_out(self, st, idx: int) -> str:
        """파티의 idx 번 포켓몬을 내보낸다 (바꾸거나, 쓰러진 자리에)"""
        me, mon = st.battle_player, st.party[idx]
        fainted = bool(me and me.hp == 0)
        same = [i for i, m in enumerate(st.party) if me and m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        if not self._open_battle_party(st, fainted):
            self._did_switch = False
            return (f"The text after {me.species} fainted is still running, so {mon.species} is not out yet: use switch "
                    "again.")
        # 배틀 중 파티 화면은 지금 싸우는 포켓몬이 첫 칸 (나머지는 그 자리와 맞바꾼 순서)
        order = list(range(len(st.party)))
        order[0], order[active] = order[active], order[0]
        for _ in range(self._shown_slot(mon, order.index(idx))):
            self.bridge.press("DOWN", hold=4, wait=12)
        self.bridge.press("A", hold=6, wait=40)          # 포켓몬 선택 -> SHIFT / SUMMARY / CANCEL
        self.bridge.press("A", hold=6, wait=150)         # SHIFT
        now = self.mem.state().battle_player
        if now and now.species_id == mon.species_id and now.hp > 0 and (
                not me or now.species_id != me.species_id or (now.level, now.hp) != (me.level, me.hp)):
            return f"Switched to {mon.species} Lv{mon.level}. Press A to read the text."
        return (f"Chose {mon.species} in the POKeMON menu. It comes out when the turn runs: press A to read the "
                "text. If a menu is still open, press B.")

    def _second_guess_switch(self, st, pokemon: str) -> tuple[str, str]:
        """사용자: 이길 수 있는 싸움에서 왜 교체하냐 -> 모델이 고른 교체라도, 지금 포켓몬이 먼저 쓰러뜨리는 싸움이면 싸운다.
        (한 일, 내보낼 포켓몬)"""
        from .advisor import better_switch, winning
        me, foe = getattr(st, "battle_player", None), st.battle_enemy
        able = st.in_battle and me and me.hp > 0 and not has_status(me, "SLP", "FRZ")
        if able and self._just_switched_in(st):
            return (f"Not switching: {me.species} just came in against {foe.species}; switching "
                    "again would waste the turn and take a free hit, so it fights: " + self.do_fight("BEST")), pokemon
        if able and self._helper_stays(st):
            return (f"Not switching: {me.species} was trained for this Gym and hits {foe.species} super effectively, so it "
                    "keeps fighting: " + self.do_fight("BEST")), pokemon
        if able and self._keeps_power(st):
            return (f"Not switching: {me.species} has raised its power and would lose it, so it keeps fighting: "
                    + self.do_fight("BEST")), pokemon
        better = better_switch(st, self._learned_factor(st)) if st.in_battle else None
        if better:
            if plain(better[0].species) not in plain(pokemon):
                pokemon = f"{better[0].species} Lv{better[0].level}"   # 더 나은 쪽이 있으면 그쪽으로
        elif able and winning(me, foe):
            return (f"Not switching: {me.species} knocks {foe.species} out before it falls, so it "
                    "keeps fighting: " + self.do_fight("BEST")), pokemon
        return "", pokemon

    def _switch_outside_battle(self) -> str:
        """피드백(game3 STUCK): 갈색 체육관 입구에서 'switch WARTORTLE' 6번 (배틀 밖). 선두를 바꾸고 싶은 것 ->
        관장 상성으로 가장 좋은 포켓몬을 맨 앞에 두고 공략이 짚은 곳으로 간다"""
        self._as_planned()
        guided = self._guided_now()
        lead = ""
        if not guided:
            # 피드백(game3, 홍련 체육관): 여기서 BLASTOISE 를 앞에 세우자마자 go_to 가 GOLBAT 을 앞에 세워 매번 두 번 바꿈
            # -> 갈 곳이 있으면 go_to 가 맨 앞을 고른다 (관장 앞이면 가장 강한 포켓몬)
            try:
                lead = self._ensure_trainee_lead(strongest=True)
            except Exception:
                lead = ""
        msg = ("switch works only in battle; outside battle the best Pokemon for the next fight is put first "
               f"for you{(' (' + lead.strip() + ')') if lead else ''}")
        if guided:
            return f"{msg}, so went on with the plan: " + self.go_and_act(guided)
        raise ValueError(msg + ". Follow the plan's RIGHT NOW step.")

    def _choose_fighter(self, st, alive: list, pokemon: str) -> tuple:
        """alive = [(파티 칸, 포켓몬)]. (끝난 일, 고른 (칸, 포켓몬), 앞에 붙일 말)"""
        me, foe = st.battle_player, st.battle_enemy
        # 피드백(game2/game4): 'ZUBAT Lv11' 처럼 레벨까지 붙여 보냄 -> 이름만 비교하고, 같은 종이 여럿이면 레벨로 고른다
        lv = re.search(r"\bL[Vv]\.?\s*(\d+)", pokemon)
        want = plain(re.sub(r"\bL[Vv]\.?\s*\d+", "", pokemon))
        named = [(i, m) for i, m in alive if want in (plain(m.species), plain(m.nickname))]
        pick = next(((i, m) for i, m in named if lv and m.level == int(lv.group(1))), named[0] if named else None)
        score = self._fighter_score(st)
        if pick is None:
            note = ""
            if want not in ("BEST", ""):
                # 피드백(game2): 쓰러진 VENUSAUR 로 'switch' 6번 (오류에 고를 수 있는 이름이 나와도 같은 요청) -> 막힘.
                # 내보낼 수 없는 포켓몬이면 가장 나은 포켓몬을 대신 고른다
                names = ", ".join(m.species for _, m in alive)
                note = f"'{pokemon}' cannot be sent out (fainted or not in the party), so the best of {names} was chosen: "
            # 사용자: 3번 냈다가 4번 -> 쓰러져서 고를 때도 키우는 중인 약한 포켓몬 (최고 레벨 - TRAIN_GAP 이하) 은
            # 센 포켓몬이 남아 있으면 고르지 않는다 (들어오자마자 _switch_plan 이 다시 바꿈)
            top = max(m.level for _, m in alive)
            strong = [im for im in alive if im[1].level > top - self.STRONG_GAP]
            return "", max(strong or alive, key=score), note
        if foe is None:
            return "", pick, ""
        # 사용자: 상성만 보고 피가 거의 없는 포켓몬을 내보냄 -> 한 방에 쓰러질 포켓몬이면 다른 길로.
        # 스스로 바꾸면 들어오면서 한 대 맞으니 두 대는 버텨야 하고, 쓰러져서 내보낼 때는 한 대 이상
        fainted = bool(me and me.hp == 0)
        turns = self._turns_left(pick[1], foe)
        if turns is None or turns >= (1.2 if fainted else 2.0):
            return "", pick, ""
        frail = f"{pick[1].species} has only {pick[1].hp}/{pick[1].max_hp} HP and would faint to one hit"
        if not fainted:
            return (f"{frail} from {foe.species}, so it stays in the back and you fight: "
                    + self.do_fight("BEST")), None, ""
        best = max(alive, key=score)
        lasts = self._turns_left(best[1], foe)
        if best[0] != pick[0] and lasts is not None and lasts >= 2:
            return "", best, f"{frail}, so {best[1].species} ({best[1].hp}/{best[1].max_hp} HP) goes instead: "
        return "", pick, ""

    @staticmethod
    def _turns_left(mon, foe) -> float | None:
        """mon 이 foe 의 가장 센 기술을 평균 몇 대 버티는지. 계산할 수 없으면 None"""
        from .advisor import expected
        hits = [expected(foe, mon, mv) for mv in foe.moves or [] if mv.power and mv.pp != 0]
        if any(h is None for h in hits):
            return None
        take = max(hits, default=0.0)
        return mon.hp / max(take, 0.5) if take else None

    def _fighter_score(self, st):
        """내보낼 포켓몬을 고르는 점수 함수 ((칸, 포켓몬) -> 클수록 좋음)"""
        from .advisor import _move_scores, switch_cost, taken, types_of
        me, foe = st.battle_player, st.battle_enemy
        ft = types_of(foe) if foe else ()
        entering = not (me and me.hp == 0)
        # 사용자 요청(학습): 사천왕 기록에서 이 상대를 자주 쓰러뜨린 포켓몬은 높게, 자주 쓰러진 포켓몬은 낮게
        learned = self._learned_factor(st)

        def rough(m) -> float:
            """능력치를 못 읽을 때: 기술 점수와 상성만으로"""
            off = max((s[0] for s in _move_scores(m, ft)), default=0)
            risk = max((taken(t, m) for t in ft), default=1.0)
            frac = m.hp / max(m.max_hp, 1)
            # 사용자: 피통을 봐야 함 -> 상성 점수에 남은 HP 비율을 곱한다 (피가 1/4 이면 점수도 1/4)
            v = (off * frac if off > 0 else off) - risk * 20 * (2 - frac)
            return v * learned(m) if v > 0 else v / learned(m)

        def score(im) -> tuple:
            # 피드백(game3): 사브리나 체육관 KADABRA Lv38 상대로 CUBONE Lv18 을 골라 (위력x상성만 보고 레벨을 안 봄)
            # 바로 쓰러짐. 능력치를 읽을 수 있으면 스스로 바꿀 때와 같은 기준 (advisor.switch_cost) 으로 고른다
            m = im[1]
            c = switch_cost(m, foe, entering=entering, factor=learned(m)) if foe is not None and foe.moves else None
            return (1, -c, m.level) if c is not None else (0, rough(m), m.level)
        return score

    def _open_battle_party(self, st, fainted: bool) -> bool:
        """배틀의 파티 화면을 열고 커서를 첫 칸에 (안 열렸으면 False). fainted = 쓰러져서 게임이 고르라고 하는 중"""
        if not fainted:
            self._battle_menu_reset()
            self.bridge.press("DOWN", hold=4, wait=8)    # POKeMON (왼쪽 아래)
            # 피드백(game1): 'Chose IVYSAUR' 만 반복되고 교체가 안 됨. 파티 화면이 열리는 페이드가 1초보다 길어
            # 그동안 누른 DOWN 이 사라졌을 가능성 -> 충분히 기다린다
            self.bridge.press("A", hold=6, wait=120)
            return True
        if not self._faint_party("wild" in st.battle_kind):
            return False
        # 피드백(game2/4): 기절 후 교체 화면에서 반복 감지의 A x3 가 0번 칸(기절) 하위 메뉴를 열어 둔 채라
        # DOWN 이 하위 메뉴 안에서 움직임. 강제 교체 화면에서 B 는 취소가 안 되고(pret: SE_FAILURE) 하위 메뉴만 닫음
        for _ in range(2):
            self.bridge.press("B", hold=6, wait=30)
        # 커서가 어디 있든 0번 칸으로 (pret UpdatePartySelectionSingleLayout: LEFT -> 0, CANCEL 에선 DOWN -> 0)
        for b in ("LEFT", "DOWN", "LEFT"):
            self.bridge.press(b, hold=4, wait=12)
        return True

    FAINT_LOOKS = 20

    def _faint_party(self, wild: bool) -> bool:
        """쓰러진 뒤의 글을 넘겨 강제 교체 화면이 정말 뜰 때까지 기다린다. 피드백(3회차 game3/4): 야생 잠만보 앞에서 쓰러지자 A 한
        번에 'Use next POKeMON?' 이 끝났다고 보고 커서용 DOWN 을 눌렀다. 아직 글이 나오던 중이면 그 DOWN 이 NO (도망) 를 고르고,
        도망쳐도 잠만보는 사라진다 (pret Route12 FoughtSnorlax). B 도 NO 다 (pret Cmd_yesnobox) -> 야생은 UP (YES) 과 A 만 누른다"""
        for _ in range(self.FAINT_LOOKS):
            try:
                if self._party_open():
                    self.bridge.wait(30)            # 화면이 밝아지는 동안 누른 버튼은 사라진다
                    return True
                if not self.mem.state().in_battle:
                    return False
            except Exception:
                return False
            if wild:
                self.bridge.press("UP", hold=4, wait=6)
            self.bridge.press("A" if wild else "B", hold=6, wait=40)
        return False

    def _shown_slot(self, mon, guess: int) -> int:
        """열린 파티 화면에서 mon 의 칸. 피드백(game1): 한 배틀에서 여러 번 바꾸면 파티 화면 순서가 '0번과 맞바꾼 순서' 가
        아니게 됨 (pret UpdatePartyToBattleOrder: 파티 화면이 열려 있는 동안 gPlayerParty 자체가 배틀 순서로 바뀜).
        열린 화면의 순서를 그대로 읽어 칸을 찾고, 못 찾으면 guess"""
        try:
            key = (mon.species_id, mon.level, mon.hp, mon.max_hp)
            hit = [i for i, m in enumerate(self.mem.state().party) if (m.species_id, m.level, m.hp, m.max_hp) == key]
        except Exception:
            return guess
        return hit[0] if len(hit) == 1 else guess
