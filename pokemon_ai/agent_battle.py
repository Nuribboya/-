"""Agent 의 배틀: 싸우기/교체/선두/훈련/전설/2:2 (agent.py 에서 나눔: 동작은 그대로)."""

from __future__ import annotations

import json

from .agent_common import *  # noqa: F401,F403
from .agent_common import _where, _version  # noqa: F401


class BattleMixin:
    # 사용자 요청: 프리저 대신 LAPRAS 를 키워서 리그를 민다 (pret Lapras: Lv31 ICE BEAM -> 목호의 드래곤 4배/2배)
    FOCUS_TRAINEE = 131      # LAPRAS: 키울 포켓몬이 여럿이면 이 종을 먼저

    @staticmethod
    def _ghost_marowak(st) -> bool:
        """pret PokemonTower_6F_EventScript_MarowakGhost: 계단 앞 유령 마로왁. 잡을 수 없고(공을 피함), 도망치면 위로
        밀려나 다시 막힌다 -> 반드시 싸워서 이긴다"""
        foe = getattr(st, "battle_enemy", None)
        return (getattr(st, "map_name", "") == "PokemonTower_6F" and foe is not None
                and str(getattr(foe, "species", "")).upper() == "MAROWAK")

    def _want_catch(self, st) -> bool:
        from .advisor import BALLS, WEAK_BST, bag_count, catch_value
        from .gamedata import SPECIES
        foe = st.battle_enemy
        if self._ghost_marowak(st) or "safari" in (getattr(st, "battle_kind", "") or ""):
            return False
        if not st.in_battle or "wild" not in st.battle_kind or not foe or foe.hp == 0:
            return False
        if len(st.party) >= 6 or not bag_count(st, BALLS):
            return False
        if foe.species_id in {m.species_id for m in st.party}:
            return False
        if self._viewer is not None and self._viewer.wants_catch(foe.species_id):
            me = st.battle_player
            return not (me and me.max_hp and me.hp < me.max_hp * 0.25)      # 시청자 부탁
        from .guide import need_cut_catch
        if foe.species_id in self.CUT_SPECIES and need_cut_catch(st):
            return True    # 피드백(game3): 파티에 CUT 을 배울 포켓몬이 없다 -> 6번도로 뚜벅쵸/나옹은 꼭 잡는다
        if SPECIES.get(foe.species_id, (None, None, None, 0))[3] < WEAK_BST and len(st.party) >= 2:
            return False
        me = st.battle_player
        if me and me.max_hp and me.hp < me.max_hp * 0.25:
            return False   # 내 포켓몬이 위험하면 잡기보다 살기
        if getattr(self, "team", "") == "core" and len(st.party) >= self.TEAM_TARGET:
            return False   # 사용자: 센 3마리만 키우는 판
        value = catch_value(st, foe.species_id)[0]
        if len(st.party) >= 3 and value < 2:
            # 사용자(2회차): 다양하게 잡기 -> 팀에 이미 있는 타입뿐이면 굳이 안 잡고, 레벨도 스타팅 포켓몬과 가까운 쪽을 잡는다
            # (너무 낮으면 키우느라 오래 걸림). 관장 대비로 꼭 필요한 포켓몬(점수 2)은 예외
            from .advisor import types_of
            team_types = {t for m in st.party for t in types_of(m)}
            if not set(SPECIES.get(foe.species_id, (None, ()))[1]) - team_types:
                return False
            if foe.level < max(m.level for m in st.party) - self.CATCH_GAP:
                return False
        return len(st.party) < self.TEAM_TARGET or value >= 1

    def _core(self, st) -> set | None:
        """team=core: 키울 3마리 (레벨 높은 순 3마리). even 이면 None (모두 키움)"""
        if getattr(self, "team", "even") != "core" or not st.party:
            return None
        best = sorted(st.party, key=lambda m: -m.level)[:self.TEAM_TARGET]
        return {(m.species_id, m.level) for m in best}

    def _trainees(self, st, foe) -> list:
        """경험치를 먹일 약한 포켓몬 (살아 있고, 체력 절반 이상, 데미지 기술 있음, 상대가 너무 세지 않음)"""
        if not st.party:
            return []
        try:
            from .guide import misty_grind
            if st.map_name == "Route6" and misty_grind(st):
                return []             # 이슬 재도전 준비: 가장 센 포켓몬에게 경험치를 몰아준다
        except Exception:
            pass
        top = max(m.level for m in st.party)
        me = st.battle_player
        core = self._core(st)
        out = []
        for m in st.party:
            if me and m.species_id == me.species_id and m.level == me.level:
                continue
            if m.hp < m.max_hp * 0.5 or m.level > top - self.TRAIN_GAP:
                continue
            if not any(mv.power and mv.pp > 0 for mv in m.moves):
                continue
            if foe and foe.level > m.level + 4:
                continue
            if core is not None and (m.species_id, m.level) not in core:
                continue   # 사용자: 센 3마리만 키우는 판
            out.append(m)
        # 피드백(game1): 사천왕 준비 중인데 배틀 안 훈련은 가장 낮은 VENONAT Lv29 를 내보냄 -> Lv50 4마리째가 될
        # 포켓몬 (Lv50 아래 가장 높은 쪽) 을 먼저
        lt = None
        try:
            from .guide import current, league_ready
            stage = current(st)[1]
            if stage is not None and stage.key == "league" and not league_ready(st):
                lt = self._league_trainee(st)
        except Exception:
            lt = None
        pick = (lt[1].species_id, lt[1].level) if lt else None
        if lt:
            # 피드백(game1): 라프라스 HP 가 낮자 이미 Lv57 인 ZAPDOS 를 '뒤처졌다'며 훈련 -> Lv50 이상은 리그 준비에 안 보탬
            # 피드백(game1): 라프라스가 쓰러지자 챔피언로드에서 PARASECT Lv27 을 훈련으로 내보냄 -> 리그 준비 중엔
            # 리그용으로 키우는 그 포켓몬만 (사용자: 라프라스를 키워서 밀기)
            out = [m for m in out if (m.species_id, m.level) == pick]
        return sorted(out, key=lambda m: ((m.species_id, m.level) != pick, m.species_id != self.FOCUS_TRAINEE, m.level))

    # pret src/data/party_menu.h sFieldMoves: 파티 화면 하위 메뉴는 SUMMARY, (기술 순서대로) 필드 기술, SWITCH, ITEM, CANCEL
    FIELD_MOVE_IDS = frozenset({148, 15, 19, 70, 57, 249, 127, 100, 91, 208, 135, 230})

    def _trainee_slot(self, st):
        """맨 앞에 세울 키울 포켓몬 칸. 배틀이 시작되면 바로 센 포켓몬과 바꿔서, 맞지 않고 경험치만 나눠 받는다
        (3세대: 상대와 마주한 포켓몬은 모두 경험치를 나눠 받음). 피드백: VENUSAUR Lv45 혼자, 나머지 Lv10~20 에서 멈춤"""
        party = st.party or []
        if len(party) < 2:
            return None
        top = max(m.level for m in party)
        cands = [(i, m) for i, m in enumerate(party) if m.hp > 0 and m.level <= top - self.TRAIN_GAP]
        core = self._core(st)
        if core is not None:
            cands = [(i, m) for i, m in cands if (m.species_id, m.level) in core]
        try:
            from .guide import LEAGUE_LEVEL, current, league_ready
            league = current(st)[1] is not None and current(st)[1].key == "league" and not league_ready(st)
        except Exception:
            league = False
        if league:
            # 피드백(game4): 라프라스 Lv39 가 기절하자 ZUBAT Lv17 을 선두로 -> 금방 쓰러짐. 키울 포켓몬이 기절했으면
            # 다른 약한 포켓몬으로 바꾸지 않는다 (회복하러 감: _trainee_down)
            best = self._league_trainee(st)
            if best is not None and best[1].hp == 0:
                return None
            # 피드백(game4): 사천왕 준비 (Lv50 4마리) 인데 ZAPDOS Lv56 (이미 50 넘음) 을 선두로 세워 라프라스 Lv36 이
            # 1시간째 그대로. 50 아래에서 가장 높은 (데미지 기술이 있는) 포켓몬을 키운다 = 4마리째에 가장 빨리 닿는다
            below = [(i, m) for i, m in cands if m.level < LEAGUE_LEVEL and any(mv.power for mv in m.moves)]
            if below:
                return max(below, key=lambda im: (im[1].level, -im[0]))[0]
        if not cands:
            return None
        try:
            from .advisor import mult, next_gym, types_of
            gym = next_gym(st)
            gtypes = gym[2] if gym else ()
        except Exception:
            gtypes = ()

        def score(im):
            m = im[1]
            good = 0
            try:
                good = int(bool(gtypes) and max(mult(t, gtypes) for t in types_of(m)) >= 2)
            except Exception:
                pass
            return (m.species_id == self.FOCUS_TRAINEE, good, any(mv.power for mv in m.moves), m.level)
        return max(cands, key=score)[0]

    @staticmethod
    def _types(mon):
        try:
            from .advisor import types_of
            return tuple(types_of(mon))
        except Exception:
            return ()

    @classmethod
    def _matchup(cls, m, ftypes) -> float:
        """상대 타입에 대한 상성 점수: 가장 센 공격기 배율 - 상대 타입에게 맞는 가장 큰 배율 (높을수록 좋음)"""
        if not ftypes:
            return 0.0
        from .advisor import mult
        mine = cls._types(m)
        off = max((mult(mv.type, ftypes) for mv in m.moves if mv.power and mv.pp > 0 and mv.type), default=0.0)
        dfn = max((mult(t, mine) for t in ftypes), default=1.0) if mine else 1.0
        return off - dfn

    def _just_switched_in(self, st) -> bool:
        """사용자: 3번을 냈다가 바로 4번을 내는 짓 왜 하냐 -> 교체해서(또는 쓰러져서) 들어온 포켓몬은 같은 상대 앞에서
        다시 바꾸지 않는다 (들어오자마자 또 바꾸면 한 턴을 버리고 공짜로 한 대 맞는다)"""
        me, foe = getattr(st, "battle_player", None), getattr(st, "battle_enemy", None)
        if not me or not foe:
            return False
        if getattr(self, "_switch_lock", None) != (me.species_id, me.level, foe.species_id, foe.max_hp):
            return False
        # 피드백(game4 STUCK, 국화 방): VENUSAUR (CUT 만 PP 남음: 고스트에 0) 가 GENGAR 앞에 들어온 뒤 'switch ZUBAT'
        # 를 6번 막음. 데미지를 줄 기술이 없으면 막지 않는다
        from .advisor import _move_scores, types_of
        try:
            return max((x[0] for x in _move_scores(me, types_of(foe), foe)), default=0) > 0
        except Exception:
            return True

    def _learned_factor(self, st):
        """사용자 요청(학습): 사천왕 기록에서 이 상대를 자주 쓰러뜨린 포켓몬은 높게 (교체 비용을 나눈다)"""
        book, foe = getattr(self, "bossbook", None), getattr(st, "battle_enemy", None)
        if book and foe and str(getattr(st, "map_name", "")).startswith("PokemonLeague_"):
            return lambda m: book.foe_factor(foe.species, m.species)
        return lambda m: 1.0

    def _switch_plan(self, st, kinds=("trainee", "matchup")):
        """스스로 하는 교체는 모두 여기서 정한다 (사용자: 교체 규칙 합치기 / 3번 냈다가 4번 내는 짓 왜 하냐).
        비교 기준은 advisor.switch_cost 하나 (상대를 쓰러뜨릴 때까지 잃는 HP 비율, 들어오는 쪽은 한 대 더).
        - 방금 들어온 포켓몬은 다시 바꾸지 않는다 (_just_switched_in), 같은 상대에게는 한 번만
        - trainee: 경험치를 나눠 받으려고 먼저 나온 약한 포켓몬이 센 상대를 만나면 센 포켓몬 중 비용이 가장 낮은 쪽
        - matchup: 트레이너 배틀에서 누가 봐도 불리한 대면이면 (advisor.better_switch) 바꾼다"""
        me, foe = getattr(st, "battle_player", None), getattr(st, "battle_enemy", None)
        kind = getattr(st, "battle_kind", "") or ""
        if not me or not foe or me.hp == 0 or foe.hp == 0 or not st.party or "double" in kind:
            return None
        if self._just_switched_in(st):
            return None
        key = (foe.species_id, foe.level, foe.max_hp)
        seen = self.__dict__.setdefault("_matchup_swaps", set())
        if key in seen:
            return None
        from .advisor import better_switch, switch_cost
        factor = self._learned_factor(st)
        top = max(m.level for m in st.party)
        if "trainee" in kinds and me.level <= top - self.STRONG_GAP and foe.level > me.level + 4:
            strong = [m for m in st.party if m.hp > m.max_hp * 0.4 and m.level > top - self.STRONG_GAP
                      and not self._viewer_benched(m)]
            if strong:
                ftypes = self._types(foe)
                def rank(m):
                    c = switch_cost(m, foe, entering=True, factor=factor(m))
                    # 피드백(game3): 강연(불꽃) 전에 레벨만 보고 VENUSAUR -> 능력치를 못 읽으면 상성, 레벨, HP 순
                    return (0, c) if c is not None else (1, -self._matchup(m, ftypes), -m.level, -m.hp)
                pick = min(strong, key=rank)
                seen.add(key)
                return (f"Training: {me.species} Lv{me.level} came out first to share the EXP, now the strong "
                        f"{pick.species} takes over: " + self.do_switch(f"{pick.species} Lv{pick.level}"))
        if ("matchup" in kinds and "trainer" in kind
                and not str(me.status or "").startswith(("SLP", "FRZ"))):
            better = better_switch(st, factor)
            if better and not self._viewer_benched(better[0]):
                seen.add(key)
                m, c_me, c_m = better
                return (f"Bad matchup: {me.species} would lose about {min(c_me, 1) * 100:.0f}% of its HP"
                        + (" (it would faint first)" if c_me >= 1 else "") + f" against {foe.species}; {m.species} "
                        f"only about {c_m * 100:.0f}%, so it comes in: " + self.do_switch(f"{m.species} Lv{m.level}"))
        return None

    def _swap_out_trainee(self, st):
        return self._switch_plan(st, ("trainee",))

    def _matchup_swap(self, st):
        return self._switch_plan(st, ("matchup",))

    def _ensure_trainee_lead(self, strongest: bool = False, toward: str = "") -> str:
        """길을 걷기 전에 키울 포켓몬을 맨 앞으로 (START -> POKeMON -> 그 포켓몬 -> SWITCH -> 첫 칸).
        strongest: 관장/사천왕에게 갈 때는 가장 센 포켓몬을 맨 앞으로 (피드백(game4): 독수전에 GEODUDE Lv23 이 선두)"""
        st = self.mem.state()
        if st.in_battle or st.map_name.startswith("SafariZone") or not st.party:
            return ""
        if strongest:
            # 피드백(game3): 강연전에 VENUSAUR(풀) 가 선두 -> 센 포켓몬들(최고 레벨 - TRAIN_GAP 이내) 중 관장 타입 상성이 좋은 쪽
            try:
                from .advisor import next_gym
                gym = next_gym(st)
                gtypes = tuple(gym[2]) if gym else ()
            except Exception:
                gtypes = ()
            if self._vr_strong_lead(st):
                gtypes = ()      # 챔피언로드 야생/트레이너는 관장 타입과 무관 -> 가장 높은 레벨
            from .bossbook import LEAGUE_TYPES
            # 피드백(game3): 시바 방에서 국화 방으로 가며 시바(격투/바위) 상성으로 LAPRAS 를 선두로 -> 국화전에 LAPRAS 선두.
            # 다음 사천왕 방으로 가는 길이면 그 방의 타입으로 고른다
            room = toward if toward in LEAGUE_TYPES else st.map_name if st.map_name in LEAGUE_TYPES else (
                "PokemonLeague_LoreleisRoom" if st.map_name == "IndigoPlateau_PokemonCenter_1F" else "")
            if room:
                gtypes = LEAGUE_TYPES[room]   # 피드백: 시바/국화 방에서도 칸나(얼음/물) 상성으로 선두를 골랐음
            book = getattr(self, "bossbook", None)
            learned = (lambda m: book.room_bonus(room, m.species)) if room and book else (lambda m: 0.0)
            alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0]
            top = max((m.level for _, m in alive), default=0)
            # 피드백(game3, 목호 방): ZAPDOS Lv70 이 선두, LAPRAS Lv60 (냉동빔: 드래곤/비행에 4배) 은 레벨 차 6 이상이라
            # 후보에서 빠졌다. 사천왕 방에서는 방 타입에 효과가 굉장한 공격기가 있으면 레벨 차 LEAGUE_GAP 까지 후보
            from .advisor import mult
            def super_eff(m):
                return bool(gtypes) and any(mv.power and mv.pp > 0 and mv.type and mult(mv.type, gtypes) >= 2
                                            for mv in m.moves)
            strong = [(i, m) for i, m in alive if m.level > top - self.STRONG_GAP
                      or (room and m.level > top - self.LEAGUE_GAP and super_eff(m))]
            # 사용자: 상성만 보고 피가 적은 포켓몬을 앞에 세우지 않게 -> 남은 HP 비율이 낮으면 감점 (반 피면 -1)
            hpf = lambda m: 2 * (m.hp / max(m.max_hp, 1)) - 2
            slot = max(strong, key=lambda im: (self._matchup(im[1], gtypes) + learned(im[1]) + hpf(im[1]),
                                               im[1].level, -im[0]))[0] if strong else None
        else:
            slot = self._trainee_slot(st)
        planned = slot
        slot = self._viewer_lead(st, slot, strongest)
        if not slot:      # None 이거나 이미 맨 앞(0)
            return ""
        if self.actions < getattr(self, "_lead_retry_at", 0):
            return ""
        mon = st.party[slot]
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
        for _ in range(2):
            press("B", 20)
        cur = self.mem.u8(self.START_MENU_CURSOR)
        press("START", 40)
        row = self._start_menu_row(st, 1)                   # POKeDEX, POKeMON, BAG ...
        for _ in range(abs(row - cur)):
            press("UP" if cur > row else "DOWN", 10)
        press("A", 150)                                     # 파티 화면 (화면 전환)
        press("LEFT", 12)                                   # 첫 칸
        for _ in range(slot):
            press("DOWN", 12)
        self._party_cursor_fix(slot)
        press("A", 40)                                      # SUMMARY, 필드 기술..., SWITCH, ITEM, CANCEL
        n_field = sum(1 for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS)
        for _ in range(1 + n_field):
            press("DOWN", 8)
        press("A", 40)                                      # SWITCH -> 바꿀 칸 고르기
        press("LEFT", 12)                                   # 첫 칸
        press("A", 120)                                     # 맞바꾸기
        for _ in range(4):
            press("B", 40)
        after = self.mem.state().party
        ok = bool(after) and after[0].species_id == mon.species_id and after[0].level == mon.level
        if not ok:
            self._lead_retry_at = self.actions + 50
            return ""
        why = "as a viewer asked" if slot != planned else "for the leader battle" if strongest else "to share battle EXP"
        return f"({mon.species} Lv{mon.level} was put first in the party {why}) "

    def _wild_plan(self, st, scores, moves):
        """야생 배틀에서 잡기/키우기. (응답 문자열 또는 None, 쓸 기술 칸 또는 None)"""
        foe, me = st.battle_enemy, st.battle_player
        if not foe or not me:
            return None, None
        if foe.species_id in LEGEND_FLAGS:
            return self._legend_plan(st, scores, moves)
        key = (foe.species_id, foe.level, foe.max_hp)
        fails = getattr(self, "_catch_fails", {})
        self._catch_fails = fails
        # 피드백(game2): MEOWTH 에 'POKE BALL was NOT thrown' 만 20분 넘게 반복 (재시도해도 같음). 같은 상대에게 두 번
        # 안 던져지면 이 배틀은 잡기를 그만두고 싸운다
        if self._want_catch(st) and fails.get(key, 0) < 2:
            # 체력이 절반 이하이거나, 쓰러뜨리지 않고 깎을 기술이 없으면 바로 던진다
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and self._max_damage(me, foe, moves[x[1]]) < foe.hp]
            if foe.hp <= foe.max_hp * 0.5 or not safe:
                out = self.do_catch()
                if "NOT thrown" in out:
                    fails[key] = fails.get(key, 0) + 1
                    if fails[key] >= 2:
                        out += " The ball did not go twice, so this battle you fight instead."
                return f"Your team needs more Pokemon, so you try to CATCH this {foe.species}: " + out, None
            best_safe = max(safe)
            return None, (best_safe[1], f" (weakening {foe.species} without knocking it out, to catch it next)")
        top = max(m.level for m in st.party)
        if me.level <= top - self.TRAIN_GAP and me.hp < me.max_hp * 0.35:
            strong = next((m for m in st.party if m.level == top and m.hp > 0), None)
            if strong and getattr(self, "_train_back", None) != key:
                self._train_back = key
                return (f"{me.species} is training but its HP is low, so the strong {strong.species} comes back: "
                        + self.do_switch(f"{strong.species} Lv{strong.level}")), None
        if me.level >= top - 2 and getattr(self, "_train_key", None) != key and not self._vr_strong_lead(st):
            t = self._trainees(st, foe)
            if t:
                self._train_key = key
                return (f"Training: {t[0].species} Lv{t[0].level} is far behind, so it fights this wild "
                        f"{foe.species} to get EXP: " + self.do_switch(f"{t[0].species} Lv{t[0].level}")), None
        return None, None

    LEGEND_SLEEP_TRIES = 4
    BOSS_SLEEP_TRIES = 2

    def _boss_sleep(self, st, moves):
        """피드백(game2/4): 독수에게 VENUSAUR 51 혼자 계속 짐. 풀/독 기술은 독 타입에 반감이라 오래 끌다 TOXIC,
        SMOKESCREEN, SELFDESTRUCT (pret trainer_parties.h 독수) 에 당함. 체육관/사천왕 방에서는 상대가 멀쩡하면
        SLEEP POWDER 같은 재우기 기술을 먼저 (잠든 상대는 아무것도 못 함). 상대마다 2번까지"""
        foe = st.battle_enemy
        boss_room = st.map_name.endswith("_Gym") or st.map_name.startswith("PokemonLeague_")
        if not foe or not boss_room or foe.status or foe.hp <= foe.max_hp * 0.5:
            return None
        slot = next((i for i, m in enumerate(moves) if m.id in LEGEND_SLEEP and m.pp > 0), None)
        if slot is None:
            return None
        tries = self.__dict__.setdefault("_boss_sleep_tries", {})
        key = (foe.species_id, foe.level, foe.max_hp)
        if tries.get(key, 0) >= self.BOSS_SLEEP_TRIES:
            return None
        tries[key] = tries.get(key, 0) + 1
        return slot, (f" (a strong trainer: {moves[slot].name} first so {foe.species} falls asleep and cannot "
                      "attack, then hit it)")

    def _legend_plan(self, st, scores, moves):
        """전설의 새 (Lv50, 포획률 3, 쓰러뜨리면 다시 안 나옴: pret FLAG_FOUGHT_*).
        마스터볼 -> 재우기/마비 -> 급소가 터져도 안 쓰러질 기술로 20% 까지 깎기 -> 하이퍼볼"""
        from .advisor import BALLS, bag_count
        foe, me = st.battle_enemy, st.battle_player
        name = foe.species
        try:
            from .guide import SKIP_ARTICUNO
        except Exception:
            SKIP_ARTICUNO = False
        if SKIP_ARTICUNO and name.upper() == "ARTICUNO":
            # 사용자 요청: 프리저는 잡지 않는다 (도망치면 FOUGHT 플래그가 안 켜져 새는 그대로 남음)
            return "Not catching ARTICUNO (the plan skips it and goes to Victory Road), so RUN: " + self.do_run(), None
        balls = dict(st.bag.get("Poke Balls", []))
        if balls.get("MASTER BALL", 0) > 0:
            return f"Legendary {name}! Throwing the MASTER BALL (it never misses): " + self._legend_throw(), None
        if not bag_count(st, BALLS):
            from .guide import BALL_MONEY
            # 프리저는 연분홍 상점의 하이퍼볼 (1200) 로 다녀온다 (guide._art_ball_trip 과 같은 기준)
            need = 1200 if name.upper() == "ARTICUNO" else BALL_MONEY
            if getattr(st, "money", 0) < need:
                # 피드백(game2): 공도 돈도 없으면 도망만 반복 -> 쓰러뜨리고 지나간다 (FLAG_FOUGHT_* 가 켜짐)
                return None, None
            return (f"No Poke Balls left for the legendary {name}, so RUN (it stays here and you can come back "
                    "with Poke Balls from the Mart): " + self.do_run()), None
        tries = self.__dict__.setdefault("_legend_status_tries", {})
        key = (foe.species_id, foe.max_hp)
        if not foe.status and tries.get(key, 0) < self.LEGEND_SLEEP_TRIES:
            for want in (LEGEND_SLEEP, LEGEND_PARA):
                slot = next((i for i, m in enumerate(moves) if m.id in want and m.pp > 0), None)
                if slot is not None:
                    tries[key] = tries.get(key, 0) + 1
                    what = "put it to sleep" if want is LEGEND_SLEEP else "paralyze it"
                    return None, (slot, f" (legendary {name}: {what} first, it is much easier to catch)")
            # 피드백(game4): 프리저 HP 32/160 에서 LAPRAS 로 울트라볼만 수십 번 (포획 확률 약 2%). 나와 있는 포켓몬에게
            # 재우기/마비 기술이 없으면 그 기술이 있는 동료로 한 번 바꾼다 (잠 2배, 마비 1.5배: pret CalcCatchRate)
            swaps = self.__dict__.setdefault("_legend_status_swaps", {})
            if swaps.get(key, 0) < 2:
                for want in (LEGEND_SLEEP, LEGEND_PARA):
                    mate = next((m for m in st.party if m.hp > m.max_hp // 3 and m is not me
                                 and not (me and m.species_id == me.species_id and m.hp == me.hp)
                                 and any(mv.id in want and mv.pp > 0 for mv in m.moves)), None)
                    if mate:
                        swaps[key] = swaps.get(key, 0) + 1
                        what = "put it to sleep" if want is LEGEND_SLEEP else "paralyze it"
                        return (f"Legendary {name}: {mate.species} can {what} (much easier to catch), so it comes "
                                "in: " + self.do_switch(f"{mate.species} Lv{mate.level}")), None
        if foe.hp > foe.max_hp * 0.2:
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and 2 * self._max_damage(me, foe, moves[x[1]]) < foe.hp]   # 급소(2배)여도 안 쓰러짐
            if safe:
                best = max(safe)
                return None, (best[1], f" (legendary {name}: weakening it gently, even a critical hit cannot "
                                       "knock it out)")
        return (f"Legendary {name} (HP {foe.hp}/{foe.max_hp}" + (f", {foe.status}" if foe.status else "")
                + "): throwing a ball: " + self._legend_throw()), None

    def _legend_throw(self) -> str:
        self._legend_throwing = True
        try:
            return self.do_catch()
        finally:
            self._legend_throwing = False

    @staticmethod
    def _max_damage(me, foe, mv) -> int:
        from .advisor import damage
        try:
            return damage(me, foe, mv)[1]
        except Exception:
            return 10 ** 6

    @property
    def _learn_answered(self) -> set:
        return self.__dict__.setdefault("_learn_answered_set", set())   # 게임(에이전트)마다 따로

    # 피드백(스크린샷): 커서가 BAG 에 있는데 'FIGHT 에서 A' 라고 생각하고 A -> 가방이 열림. 작은 모델은 커서
    # 위치를 못 맞춘다. 메뉴는 2x2 라서 UP+LEFT 를 누르면 어디서든 왼쪽 위(FIGHT / 첫 기술)로 간다.
    def _safari_run(self, st) -> str:
        """사파리존 배틀은 메뉴가 BALL / BAIT / ROCK / RUN (pret battle_controller_safari.c, RUN 은 오른쪽 아래). 기술,
        교체, 회복이 없다 -> 걸음 수(600) 안에 비전머신을 가져오는 게 목표라 바로 도망친다"""
        if not st.in_battle or "safari" not in (st.battle_kind or ""):
            return ""
        self._battle_menu_reset()
        self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("RIGHT", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        return ("Safari Zone battle (menu: BALL, BAIT, ROCK, RUN): RUN was chosen to save steps for the HMs. "
                "Press A to read the text.")

    def _start_surf(self, face: str) -> str:
        self.bridge.press(face, hold=6, wait=12)
        self.bridge.press("A", hold=6, wait=90)
        for _ in range(4):
            self.mem.state()                       # surroundings() 가 surfing 을 새로 읽는다
            if getattr(self.mem, "surfing", False):
                return f"started SURF facing {face}"
            self.bridge.press("A", hold=6, wait=90)
        self.mem.state()
        return f"SURF {face}: " + ("started" if getattr(self.mem, "surfing", False) else "did not start")

    def _is_double(self) -> bool:
        try:
            from .firered import BATTLE_TYPE_DOUBLE, G_BATTLE_TYPE_FLAGS
            return bool(self.mem.u32(G_BATTLE_TYPE_FLAGS) & BATTLE_TYPE_DOUBLE)
        except Exception:
            return False

    def _battle_menu_reset(self) -> None:
        # 피드백(4게임 STUCK, 16번도로 커플 레아와 제드 2:2): 두 번째 포켓몬의 행동 메뉴에서 B 는 첫 포켓몬의 선택을
        # 취소한다 -> 턴이 영영 안 넘어감. 2:2 에서는 B 를 누르지 않는다
        if not self._is_double():
            self.bridge.press("B", hold=6, wait=20)   # 기술 목록/가방이 열려 있으면 행동 메뉴로
        self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("LEFT", hold=4, wait=8)

    def _record_gym_loss(self, st) -> None:
        """피드백(game2/4): 이슬에게 몇 번이고 전멸 (돈 $0). 체육관에서 진 횟수를 남겨 공략이 먼저 훈련시키게 한다
        (전멸 대사 동안 이 함수가 여러 번 불려도 한 번만 센다)"""
        import time
        from . import guide
        if not str(st.map_name).endswith("_Gym") or time.time() - self.__dict__.get("_loss_at", 0) < 120:
            return
        self._loss_at = time.time()
        guide.GYM_LOSSES[st.map_name] = guide.GYM_LOSSES.get(st.map_name, 0) + 1
        try:
            turns = self.__dict__.get("_gym_turns") or []
            (self.workdir / "gym_last_loss.txt").write_text(
                f"{st.map_name}\nloss {guide.GYM_LOSSES[st.map_name]}: " + " > ".join(turns), encoding="utf-8")
        except Exception:
            pass
        try:
            (self.workdir / "gym_losses.json").write_text(json.dumps(guide.GYM_LOSSES), encoding="utf-8")
        except Exception:
            pass

    def _foe_down(self, st):
        """피드백(game2): 상대 ZUBAT HP 0 (쓰러짐) 인데 'heal BEST' 만 6번+. 게임은 경험치 대사나 트레이너전의
        'Will you change POKeMON?' 질문 -> 기술/가방이 아니라 대사 넘기기. B 는 대사를 넘기고 질문엔 NO"""
        foe, me = st.battle_enemy, st.battle_player
        if st.in_battle and me and me.hp == 0 and st.party and not any(m.hp > 0 for m in st.party):
            # 피드백(game2): 파티 전멸인데 'switch ZUBAT' / 'heal' 만 반복 -> 대사만 넘기면 포켓몬센터에서 깨어남
            self._record_gym_loss(st)
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)
            return ("All your Pokemon fainted: pressed A through the text. You wake up at the last Pokemon Center; "
                    "heal there, then go back.")
        if not (st.in_battle and foe and foe.hp == 0 and me and me.hp > 0):
            return None
        foe2 = getattr(st, "battle_enemy2", None)
        if "double" in (getattr(st, "battle_kind", "") or "") and foe2 is not None and foe2.hp > 0:
            return None             # 2:2: 상대 오른쪽이 아직 싸운다 (B 는 우리 선택을 취소)
        if self._pending_move(st)[0] is not None:
            # 피드백(game2): 'use the learn tool' 안내를 무시하고 fight 만 반복 -> 바로 learn BEST 로 답한다
            return "The foe fainted and your Pokemon wants to learn a new move: " + self.do_learn("BEST")
        # 피드백(game2 STUCK, 챔피언로드 1F): '상대 쓰러짐 -> B/A 로 대사 넘기기' 를 6번 넘게 해도 그대로.
        # 배틀 컨트롤러가 행동/기술/파티 메뉴를 기다리면 대사가 아니다 (상대 HP 0 이 남은 칸) -> 평소처럼 싸우게 둔다
        scr = self._ctrl_screen(0)
        if scr in ("action", "move", "party", "bag"):
            return None
        sig = (st.map_name, st.x, st.y, me.species_id, me.hp, foe.species_id, tuple(m.hp for m in st.party))
        again = getattr(self, "_foe_down_sig", None) == sig
        self._foe_down_sig = sig
        if again:
            # 피드백(game1): B x3 를 6번 해도 그대로. 배우기 질문에서 B 는 'Delete a move?' -> NO -> 'Stop learning?' ->
            # NO -> 처음 질문 ... 로 돈다 (한 번 답했다고 기억해 둔 기술이 아직 화면에 있을 수 있음). 기억을 지우고
            # 배울 기술이 있으면 learn BEST, 없으면 A 로 질문에 YES 를 한 번 답한다
            for key in [k for k in self._learn_answered if k[0] == me.species_id and k[1] == me.level]:
                self._learn_answered.discard(key)
            if self._pending_move(st)[0] is not None:
                return "The foe fainted and your Pokemon wants to learn a new move: " + self.do_learn("BEST")
            self.bridge.press("A", hold=6, wait=40)
            for _ in range(2):
                self.bridge.press("B", hold=6, wait=40)
            return (f"The foe fainted and the text did not move with B, so pressed A once (YES), then B [screen {scr}]. "
                    "Press A to read the text.")
        # 피드백(game2): 새 상대 첫 턴에 'EMBER did not work last time (maybe DISABLED)' 로 SCRATCH. 지난 상대와 비교했음 ->
        # 상대가 쓰러지면 지난 fight 기억을 지운다
        self._fight_sig = self._fight_slot = None
        for _ in range(3):
            self.bridge.press("B", hold=6, wait=40)
        return ("The foe fainted, so there is nothing to attack: pressed B to read the text (and answered NO "
                "to 'change POKeMON?'). The next foe comes out, or the battle ends.")

    BATTLE_HEAL_AT, BATTLE_HEAL_MAX = 0.35, 6

    def _next_hit_kills(self, st) -> bool:
        """피드백(game2, 이슬): 리자드 HP 32/83 (39%) 이라 35% 기준에 안 걸려 공격 -> 물의파동 (최대 36) 에 쓰러짐, 상처약은 남음.
        상대의 가장 센 기술 한 번에 쓰러지고, 우리가 이번 턴에 끝내지 못하고, 회복하면 버틸 수 있을 때 참"""
        try:
            from .advisor import HEAL_HP, bag_count, damage
            me, foe = st.battle_player, st.battle_enemy
            hits = [d for d in (damage(foe, me, mv) for mv in foe.moves if mv.power) if d]
            worst = max((d[1] for d in hits), default=0)
            if not worst or worst < me.hp or me.hp >= me.max_hp * 0.6:
                return False
            mine = [d for d in (damage(me, foe, mv) for mv in me.moves if mv.power and mv.pp > 0) if d]
            if any(d[0] >= foe.hp and d[2] >= 0.9 for d in mine):
                return False
            pots = [v for n, v in HEAL_HP.items() if bag_count(st, (n,))]
            return bool(pots) and min(me.max_hp, me.hp + max(pots)) > worst
        except Exception:
            return False

    def _battle_heal(self, st) -> str:
        """피드백(4게임 모두): 독수전에서 VENUSAUR 가 HP 20/154 인데 'fight CUT' 만 하다 쓰러짐 (회복약은 heal 도구로만 씀).
        트레이너 배틀에서 가장 센 포켓몬의 HP 가 35% 아래이고 상대가 곧 쓰러질 상태가 아니면 회복약을 먼저 쓴다
        (한 번 길을 걷기 전까지 6번까지: 끝없이 회복만 하지 않게)"""
        from .advisor import HEAL_HP, bag_count
        me, foe = st.battle_player, st.battle_enemy
        legend = foe is not None and foe.species_id in LEGEND_FLAGS
        if not me or not foe or not ("trainer" in (st.battle_kind or "") or legend) or not me.max_hp or me.hp == 0:
            return ""
        if not self._next_hit_kills(st) and (me.hp >= me.max_hp * self.BATTLE_HEAL_AT or foe.hp <= foe.max_hp * 0.25):
            return ""
        if me.level < max(m.level for m in st.party) or not bag_count(st, tuple(HEAL_HP)):
            return ""
        if self.__dict__.pop("_skip_battle_heal", False):
            return ""
        if foe and (foe.species_id, foe.max_hp) in self.__dict__.get("_bag_failed", set()):
            return ""             # 이 상대 앞에서 가방이 두 번 안 열림 -> 이 상대와는 그냥 싸운다
        used = getattr(self, "_battle_heals", 0)
        if used >= self.BATTLE_HEAL_MAX:
            return ""
        self._battle_heals = used + 1
        return f"Your {me.species} HP is low ({me.hp}/{me.max_hp}), so a potion was used first: " + self.do_heal("BEST")

    def do_fight(self, move: str) -> str:
        # 피드백(game1): 'switch PARAS' 가 매번 '방금 바꿨으니 싸운다'로 바뀌어 교체가 영영 안 됨 (지난 '요청'만 보고 막음).
        # 실제로 교체한 직후만 막도록, 싸우면 표시를 지운다
        self._did_switch = False
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            # 피드백(game1 STUCK, 챔피언로드 1F): 바위 옆에서 'fight STRENGTH' 14번 -> 배틀 밖 필드 기술은 go_to 가 쓴다
            field = move.strip().upper() in ("STRENGTH", "CUT", "SURF", "FLY", "ROCK SMASH", "FLASH", "WATERFALL")
            n = self.__dict__.get("_fight_outside", 0) + 1
            self._fight_outside = n
            if field or n >= 3:
                self._fight_outside = 0
                why = (f"{move.strip().upper()} outside battle is used by go_to by itself" if field else
                       "there is no battle (fight was pressed 3 times outside battle)")
                try:
                    road = self._victory_road_hook()
                except Exception:
                    road = ""
                if road:
                    return f"({why}) " + road
                guided = self._guided_now()
                if guided:
                    return f"({why}, so went to {guided} as the plan says) " + self.do_go_to(guided)
            # 피드백(game3 STUCK): 웅에게 말을 건 뒤 배틀 전 대사 중에 'fight' 만 반복 -> 대사를 넘겨 배틀로
            self.bridge.press("A", hold=6, wait=30)
            return ("The battle has not started yet (text is showing), so A was pressed to advance the text. "
                    "Keep pressing A until the battle starts, then use fight.")
        self._fight_outside = 0
        swap = self._switch_plan(st)
        if swap:
            return swap
        revive = self._league_revive(st) or self._league_pp(st)
        if revive:
            return revive
        me = st.battle_player
        partner = getattr(st, "battle_partner", None)
        if "double" in (getattr(st, "battle_kind", "") or ""):
            rep = self._double_replace(st)
            if rep:
                return rep
        if "double" in (getattr(st, "battle_kind", "") or "") and partner is not None and partner.hp > 0 and me and me.hp == 0:
            return self._fight_double(st)          # 2:2: 남은 한 마리로 싸운다
        if me and me.hp == 0 and any(m.hp > 0 for m in st.party):
            # 피드백(game4 STUCK): 싸우던 포켓몬이 기절(HP 0) -> 게임은 '다음 포켓몬 고르기' 화면인데 'fight LEECH LIFE'
            # 만 수십 번. 기술은 고를 수 없으니 살아 있는 포켓몬으로 바꾼다
            return "Your Pokemon fainted, so a move cannot be used: " + self.do_switch("BEST")
        heal = self._battle_heal(st)
        if heal:
            return heal
        if "double" in (st.battle_kind or ""):
            return self._fight_double(st)
        moves = me.moves if me else []
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        slot = next((i for i, m in enumerate(moves) if simple(m.name) == simple(move)), None)
        # 피드백: 배틀 중 'Yes/No' 질문(기술 배우기, 포켓몬 바꾸기)에 'fight Yes' 로 답함 -> 버튼으로 바꿔 준다
        if slot is None and simple(move) in ("YES", "NO"):
            key = "A" if simple(move) == "YES" else "B"
            self.bridge.press(key, hold=6, wait=30)
            return f"answered {move.upper()} (pressed {key})."
        if slot is None and simple(move) not in ("BEST", ""):
            names = ", ".join(m.name for m in moves) or "?"
            raise ValueError(f"'{move}' is not one of your moves ({names}). Use one of them or BEST. For other "
                             "questions or text use press_buttons (A = yes/next, B = no).")
        from .advisor import _move_scores, types_of
        scores = _move_scores(me, types_of(st.battle_enemy), st.battle_enemy) if me and st.battle_enemy else []
        best = max(scores) if scores else None
        note = ""
        if slot is None:  # BEST: 조언의 최선 기술
            slot = best[1] if best and best[0] > 0 else 0
        elif best and best[0] > 0:
            # 사용자 요청: 지금 포켓몬이 상대에게 낼 수 있는 최대 데미지를 쓰게. 고른 기술이 최선보다 확실히 약하면
            # (기대 데미지 70% 미만, 또는 최선은 쓰러뜨리는데 이건 못 함) 최선으로 바꾼다
            mine = next((x for x in scores if x[1] == slot), None)
            if mine is None or mine[0] < best[0] * 0.7:
                note = f" ({moves[slot].name} was weaker here, so the strongest move {best[2]} was used instead)"
                slot = best[1]
        if "trainer" in st.battle_kind:
            pick = self._boss_sleep(st, moves)
            if pick:
                slot, note = pick
        if "wild" in st.battle_kind and not getattr(self, "_no_dmg_switching", False):
            done, pick = self._wild_plan(st, scores, moves)
            if done:
                return done
            if pick:
                slot, note = pick
        if best is not None and best[0] <= 0 and not getattr(self, "_no_dmg_switching", False):
            # 피드백(game1): VENUSAUR 의 공격기 PP 가 다 떨어져 BEST = SWEET SCENT/GROWL 만 반복 (데미지 0).
            # 데미지를 줄 수 있는 다른 포켓몬이 있으면 바꾼다
            ft = types_of(st.battle_enemy)
            others = [m for m in st.party if m.hp > 0 and not (me and m.species_id == me.species_id
                                                              and m.level == me.level)]
            fkey = (st.battle_enemy.species_id, st.battle_enemy.max_hp) if st.battle_enemy else None
            # 피드백(game2): 'You just switched ... no move that does damage ... sent out' 가 6번 -> 교체가 안 나가거나
            # 나온 포켓몬도 못 침. 같은 상대에게 이 자동 교체는 한 번만 하고, 그다음은 도망(야생)이나 아래 처리로
            if fkey != getattr(self, "_no_dmg_key", None) and \
                    any(max((x[0] for x in _move_scores(m, ft)), default=0) > 0 for m in others):
                self._no_dmg_key = fkey
                self._no_dmg_switching = True
                try:
                    return ("Your Pokemon has no move that does damage here (no PP left or status moves only), "
                            "so a Pokemon that can attack was sent out: " + self.do_switch("BEST"))
                finally:
                    self._no_dmg_switching = False
            if "wild" in st.battle_kind and not self._ghost_marowak(st):
                # 피드백(game1): 혼자 남은 VENUSAUR 가 공격기 PP 0 으로 SWEET SCENT 만 씀 -> 야생이면 도망쳐 회복하러
                self._battle_menu_reset()
                self.bridge.press("DOWN", hold=4, wait=8)
                self.bridge.press("RIGHT", hold=4, wait=8)
                self.bridge.press("A", hold=6, wait=60)
                return ("Your Pokemon has no move that does damage (no PP left) and no other Pokemon can attack, so "
                        "RUN was chosen. Heal at a Pokemon Center (it restores PP). Press A to read the text.")
        if best is not None and best[0] <= 0 and moves and simple(move) in ("BEST", ""):
            # 피드백(game1): 트레이너 배틀에서 VENUSAUR 공격기 PP 0 -> GROWL 만 씀. 도망칠 수 없으니 시간이 지나며 데미지를
            # 주는 기술(LEECH SEED: 풀 타입엔 안 통함, POISONPOWDER/TOXIC: 독/강철엔 안 통함)을 먼저 쓰고, 없으면 PP 가
            # 가장 적은 기술로 PP 를 빨리 다 써서 STRUGGLE(모든 PP 0 이면 나오는 공격)이 나오게 한다
            ft = types_of(st.battle_enemy) if st.battle_enemy else ()
            def ok(m):
                n = simple(m.name)
                if n == "LEECHSEED":
                    return "Grass" not in ft
                if n in ("POISONPOWDER", "TOXIC", "POISONGAS"):
                    return "Poison" not in ft and "Steel" not in ft
                return False
            live = [i for i, m in enumerate(moves) if m.pp > 0]
            dot = [i for i in live if ok(moves[i])]
            tried = getattr(self, "_dot_used", None)
            key = (st.battle_enemy.species_id, st.battle_enemy.max_hp) if st.battle_enemy else None
            if dot and tried != key:
                self._dot_used = key
                slot = dot[0]
                note = f" (no attacking move has PP left, so {moves[slot].name} was used: it hurts the foe every turn)"
            elif live:
                slot = min(live, key=lambda i: moves[i].pp)
                note = (f" (no attacking move has PP left, so {moves[slot].name} was used to run out of PP: when every "
                        "move is at 0 PP your Pokemon uses STRUGGLE, which does damage)")
        if moves and moves[slot].pp == 0:
            # 피드백(game1): VINE WHIP 의 PP 가 0 -> 첫 칸 SWEET SCENT(데미지 0)로 바뀜. PP 남은 것 중 가장 센 기술로
            left = [x for x in scores if moves[x[1]].pp > 0]
            usable = [i for i, m in enumerate(moves) if m.pp > 0]
            if usable:
                old, slot = moves[slot].name, (max(left)[1] if left and max(left)[0] > 0 else usable[0])
                note = f" ({old} has no PP left, so {moves[slot].name} was used instead)"
        ban = getattr(self, "_fight_ban", None)
        if ban and moves and slot < len(moves) and moves[slot].name == ban[0]:
            # 피드백(game3 STUCK): HAUNTER 가 PP 0 인 DREAM EATER 를 6번 (결과도 HP 도 그대로). 아무 일도 안 일어난
            # 기술은 이 상대에게 다시 고르지 않고, PP 가 남은 다른 기술 중 가장 센 것으로
            left = [x for x in scores if x[1] != slot and moves[x[1]].pp > 0 and x[0] > 0]
            alt = [i for i, m in enumerate(moves) if i != slot and m.pp > 0]
            if left or (alt and moves[slot].pp == 0):
                old_name = moves[slot].name
                slot = max(left)[1] if left else alt[0]
                note = f" ({old_name} did nothing the last times, so {moves[slot].name} was used instead)"
        foe0 = st.battle_enemy
        sig = (me.species_id if me else 0, me.hp if me else 0, tuple(m.pp for m in moves),
               foe0.hp if foe0 else 0, foe0.species_id if foe0 else 0, foe0.level if foe0 else 0)
        scr0 = self._ctrl_screen(0) if getattr(self, "_fight_sig", None) == sig else None
        self._fight_wait = self.__dict__.get("_fight_wait", 0) + 1 if scr0 in ("busy", "party", "bag") else 0
        skipped = self.__dict__.pop("_fight_skipped", False)
        if scr0 in ("party", "bag") and self._fight_wait <= 2:
            for _ in range(2):
                self.bridge.press("B", hold=6, wait=40)
            self._fight_skipped = True
            return f"A {scr0} screen was open, so B closed it. Use fight again when the FIGHT menu shows."
        if scr0 == "busy" and self._fight_wait <= 2:
            # 피드백(game1/game2): ONIX 92/92 에 SURF 를 고른 뒤 같은 상태 -> 'SURF did not work (DISABLED?)'
            # 로 BODY SLAM, ZAPDOS 는 DRILL PECK 대신 FLY. 실제로는 아직 대사/애니메이션 중 (pret gBattlerControllerFuncs
            # 가 메뉴가 아님) 이라 턴이 안 돌았을 뿐 -> 기술을 바꾸지 않고 A 로 대사만 넘긴다
            for _ in range(3):
                self.bridge.press("A", hold=6, wait=40)
            self._fight_skipped = True
            return (f"The battle text is still running (no menu open: {scr0}), so A was pressed to advance it. "
                    f"Your {moves[slot].name if moves and slot < len(moves) else 'move'} choice stays; use fight again "
                    "when the FIGHT menu shows.")
        if getattr(self, "_fight_sig", None) == sig and me and str(me.status or "").startswith("SLP"):
            # 피드백(game3 STUCK, 칸나 방): 라프라스가 YAWN 으로 잠든 채 'fight ICE BEAM' 6번+ (상대 SLOWBRO 10/176).
            # 잠든 채 상태가 그대로면 깨어 있는 다른 포켓몬 (데미지 기술 있고 가장 높은 레벨) 으로 바꾼다
            alt = [m for m in st.party if m.hp > 0 and not str(m.status or "").startswith("SLP")
                   and not (m.species_id == me.species_id and m.level == me.level)
                   and any(mv.power and mv.pp > 0 for mv in m.moves)]
            key = (me.species_id, me.level, st.battle_enemy.species_id if st.battle_enemy else 0)
            if alt and getattr(self, "_sleep_swap", None) != key:
                self._sleep_swap = key
                best = max(alt, key=lambda m: (m.level, m.hp))
                return (f"{me.species} is asleep and nothing changed, so the awake {best.species} takes over: "
                        + self.do_switch(f"{best.species} Lv{best.level}"))
        if getattr(self, "_fight_sig", None) == sig:
            # 피드백(game1): ZUBAT 24/24, LEECH LIFE PP 10 그대로 'fight LEECH LIFE' 6번 -> 기술이 안 나가고 있음.
            # 파티 화면이나 질문 창이 열려 있으면 FIGHT 를 못 누름 -> B 로 닫고 기다린 뒤 다시
            for _ in range(4):
                self.bridge.press("B", hold=6, wait=40)
            # 피드백(game3): 상대 KADABRA 의 DISABLE 로 VINE WHIP 이 묶여 'is disabled!' -> 기술 화면으로 되돌아감.
            # 묶인 기술은 gBattleMons 에 안 나오니, 같은 상태가 되풀이되면 방금 고른 기술 말고 다른 기술을 쓴다
            last = getattr(self, "_fight_slot", None)
            others = [x for x in scores if x[1] != last and moves[x[1]].pp > 0]
            alt = [i for i, m in enumerate(moves) if i != last and m.pp > 0]
            # 피드백(game3): ZAPDOS 가 DRILL PECK 대신 THUNDER WAVE (데미지 0) 로 바뀜 -> 데미지를 주는 다른 기술만 고른다.
            # 없으면 같은 기술을 다시 (B 로 창은 닫았다)
            hit = [x for x in others if x[0] > 0]
            # 피드백(game1): 파티 화면을 B 로 닫은 직후 'DRILL PECK did not work' 로 SHOCK WAVE -> 지난번엔 기술을
            # 고르지도 않았으니 바꾸지 않는다
            # 피드백(game1): SOLARBEAM 은 첫 턴에 빛을 모으기만 해서 상대 HP 가 그대로 -> 'did not work' 로 VINE WHIP.
            # 2턴 기술은 같은 상태가 한 번 더 되풀이될 때만 바꾼다
            two = bool(moves) and slot < len(moves) and moves[slot].name.upper().replace(" ", "") in self.TWO_TURN_MOVES
            charge = two and self.__dict__.get("_charge_wait", 0) < 1
            self._charge_wait = self.__dict__.get("_charge_wait", 0) + 1 if charge else 0
            # 피드백(game2): ODDISH 에 EMBER 가 먹힌 (30 -> 14) 다음 턴 'EMBER did not work' 로 METAL CLAW. 잠듦/마비/얼음이면
            # 턴을 쉬어 상태가 그대로일 수 있다 -> 상태 이상일 땐 기술 탓으로 보지 않는다
            held = me is not None and str(me.status or "").upper()[:3] in ("SLP", "PAR", "FRZ")
            # 피드백(game1): GEODUDE 의 ROCK TOMB (명중 80) 이 한 번 빗나가 상태가 같았을 뿐인데 'did not work' 로 TACKLE.
            # 한 번 빗나가는 건 흔하다 -> 같은 상태가 두 번 이어질 때만 기술 탓으로 본다 (DISABLE 은 몇 턴 간다)
            self._fail_streak = self.__dict__.get("_fail_streak", 0) + 1
            if last == slot and not skipped and not charge and not held and self._fail_streak >= 2 and (hit or (alt and not any(x[0] > 0 for x in scores))):
                old = moves[slot].name
                slot = max(hit)[1] if hit else alt[0]
                note = f" ({old} did not work last time (maybe DISABLED), so {moves[slot].name} was used instead)"
            elif (last == slot and not skipped and not charge and not held and self._fail_streak >= 3 and alt
                  and not hit):
                # 피드백(game1 STUCK): DROWZEE 1/47 의 DISABLE 로 RAZOR LEAF 가 묶였는데 나머지가 전부 변화기라 6번 반복.
                # 데미지가 쌓이는 변화기 (씨뿌리기/독) 를 먼저, 없으면 다른 기술
                rank = {n: k for k, n in enumerate(self.RESIDUAL_MOVES)}
                dot = sorted((i for i in alt if moves[i].name.upper().replace(" ", "") in rank),
                             key=lambda i: rank[moves[i].name.upper().replace(" ", "")])
                old = moves[slot].name
                slot = dot[0] if dot else alt[0]
                note = f" ({old} did not work 3 times (maybe DISABLED), so {moves[slot].name} was used instead)"
        if getattr(self, "_fight_sig", None) != sig:
            self._fail_streak = 0
        self._fight_sig = sig
        self._fight_slot = slot
        self._battle_menu_reset()
        self.bridge.press("A", hold=6, wait=30)            # FIGHT
        self.bridge.press("UP", hold=4, wait=8)
        self.bridge.press("LEFT", hold=4, wait=8)
        if slot % 2:
            self.bridge.press("RIGHT", hold=4, wait=8)
        if slot >= 2:
            self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        name = moves[slot].name if slot < len(moves) else f"move {slot + 1}"
        # 피드백(game1): 'fight VINE WHIP' 결과 문장이 매번 똑같아 배틀이 진행 중인데도 '같은 결과 6번' 으로 멈춤 신고
        # + A x3. HP/PP 를 붙여 진행되면 결과가 달라지게 한다
        now = ""
        try:
            after = self.mem.state()
            a_me, a_foe = after.battle_player, after.battle_enemy
            if after.in_battle and a_me and a_foe:
                pp = a_me.moves[slot].pp if slot < len(a_me.moves) else "?"
                now = (f" Now: your {a_me.species} HP {a_me.hp}/{a_me.max_hp} ({name} PP {pp}), "
                       f"foe {a_foe.species} HP {a_foe.hp}/{a_foe.max_hp}.")
        except Exception:
            pass
        rep = (name, now)
        self._fight_rep = (rep, getattr(self, "_fight_rep", (None, 0))[1] + 1) \
            if getattr(self, "_fight_rep", (None, 0))[0] == rep else (rep, 1)
        # 마비/잠듦으로 턴을 쉰 건 기술 탓이 아니다 (위의 'did not work' 와 같은 이유)
        rested = me is not None and str(me.status or "").upper()[:3] in ("SLP", "PAR", "FRZ")
        if now and self._fight_rep[1] >= 2 and not rested:
            self._fight_ban = (name,)
        elif getattr(self, "_fight_ban", None) and self._fight_ban[0] != name:
            self._fight_ban = None
        return f"FIGHT -> {name} (move {slot + 1}){note}. Press A to read the battle text.{now}"

    # pret battle_moves.h: .target 이 MOVE_TARGET_SELECTED 가 아닌 기술 (2:2 에서 대상 고르기 화면이 안 뜸:
    # 둘 다 / 자신 / 무작위 / 상대 필드). battle_controller_player.c HandleInputChooseMove
    NO_TARGET_MOVES = frozenset([13, 14, 37, 39, 43, 45, 51, 54, 57, 59, 68, 74, 75, 80, 81, 89, 96, 97, 100, 104, 105,
                                 106, 107, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 129, 133, 135, 145,
                                 150, 151, 153, 156, 157, 159, 160, 164, 176, 181, 182, 187, 191, 194, 195, 196, 197,
                                 200, 201, 203, 208, 214, 215, 219, 222, 226, 230, 234, 235, 236, 239, 240, 241, 243,
                                 253, 254, 256, 257, 258, 266, 267, 268, 270, 273, 274, 275, 277, 278, 284, 286, 287,
                                 288, 289, 293, 294, 298, 300, 303, 304, 312, 314, 322, 323, 330, 334, 336, 339, 346,
                                 347, 349])

    def _double_replace(self, st) -> str:
        """피드백(game3): 2:2 에서 ZUBAT 이 쓰러진 뒤 'LAPRAS -> SURF' 만 반복 -> 게임은 '다음 포켓몬 고르기' 파티 화면.
        pret party_menu.c 2:2 배틀 파티 화면: 왼쪽 두 칸 = 지금 싸우는 둘 (0, 1), 오른쪽 네 칸 = 나머지 (2~5, 원래 순서).
        RIGHT 로 오른쪽 첫 칸, DOWN 으로 내려가 A -> SHIFT(A). 강제 교체 화면의 B 는 하위 메뉴만 닫는다"""
        actives = [m for m in (st.battle_player, getattr(st, "battle_partner", None)) if m is not None]
        if not any(m.hp == 0 for m in actives):
            return ""
        used = set()
        rest = []
        for i, m in enumerate(st.party):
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
        alive.sort(key=lambda km: (-km[1].level, -km[1].hp))
        k, mon = alive[(self.__dict__.get("_double_rep_try", 1) - 1) % len(alive)] if self.__dict__.get(
            "_double_rep_try") else alive[0]
        press = lambda b, w: self.bridge.press(b, hold=6, wait=w)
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
                slots = sorted((i for i in range(2, len(bp)) if bp[i].hp > 0), key=lambda i: (-bp[i].level, i))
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

    G_CTRL_FUNCS = 0x03004FE0
    CTRL_SCREENS = {0x0802E438: "action", 0x08032BD4: "action", 0x08032B94: "action",
                    0x0802EA10: "move", 0x08032C4C: "move", 0x0802EF58: "move",
                    0x0802E674: "target", 0x08030628: "party", 0x08030684: "party",
                    0x08030700: "bag", 0x0803073C: "bag", 0x0802E3B4: "busy"}

    def _ctrl_screen(self, battler: int):
        """pret: gBattlerControllerFuncs[battler] (플레이어 컨트롤러 함수) -> 화면 이름. 못 읽으면 None"""
        try:
            f = self.mem.u32(self.G_CTRL_FUNCS + 4 * battler) & ~1
        except Exception:
            return None
        if not f:
            return None
        return self.CTRL_SCREENS.get(f, "busy" if 0x08000000 <= f < 0x0A000000 else None)

    def _fight_double(self, st) -> str:
        """2:2 배틀: 한 번에 우리 두 포켓몬의 기술을 차례로 고른다 (왼쪽 먼저). 대상이 필요한 기술은 A 로 기본 대상
        (상대 왼쪽, 쓰러졌으면 오른쪽). B 는 앞 포켓몬의 선택을 취소하므로 누르지 않는다"""
        from .advisor import _move_scores, types_of
        foes = [f for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f is not None and f.hp > 0]
        foe = foes[0] if foes else st.battle_enemy
        pairs = [(b, m) for b, m in ((0, st.battle_player), (2, getattr(st, "battle_partner", None)))
                 if m is not None and m.hp > 0]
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
                press("A", 40)
                return "Double battle: the target screen was open, so A chose the default target. Press A to read the text."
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
                for _ in range(2 + min(self._dbl_same, 3)):
                    press("A", 40)
                return (f"Double battle: no menu is open yet (battle text or animation: {scr[0]}/{scr[2]}), "
                        "so A was pressed to advance the text.")
            ready = {b for b, v in scr.items() if v in ("action", "move")}
            pairs = [(b, m) for b, m in pairs if b in ready] or pairs
        elif self._dbl_same >= 2:
            # 화면을 못 읽고 같은 상태가 반복: A 로 대사 넘기기 / B 로 하위 메뉴 닫기를 번갈아 해 본다
            if self._dbl_same % 2 == 0:
                for _ in range(3):
                    press("A", 40)
                return "Double battle did not change, so A was pressed 3 times to advance the text."
            press("B", 20)
        mine = [m for _, m in pairs]
        used = []
        for me in mine:
            moves = me.moves
            if not moves:
                continue
            scores = _move_scores(me, types_of(foe), foe) if foe else []
            live = [x for x in scores if moves[x[1]].pp > 0]
            if live and max(live)[0] > 0:
                slot = max(live)[1]
            else:
                slot = next((i for i, mv in enumerate(moves) if mv.pp > 0), 0)
            self.bridge.press("UP", hold=4, wait=8)
            self.bridge.press("LEFT", hold=4, wait=8)
            self.bridge.press("A", hold=6, wait=30)       # FIGHT
            self.bridge.press("UP", hold=4, wait=8)
            self.bridge.press("LEFT", hold=4, wait=8)
            if slot % 2:
                self.bridge.press("RIGHT", hold=4, wait=8)
            if slot >= 2:
                self.bridge.press("DOWN", hold=4, wait=8)
            self.bridge.press("A", hold=6, wait=40)
            # pret: 대상 화면은 '지금 포켓몬 말고 살아 있는 배틀 포켓몬 (우리 편 포함)' 이 2 이상일 때만
            if moves[slot].id not in self.NO_TARGET_MOVES and len(foes) + len(mine) - 1 >= 2:
                self.bridge.press("A", hold=6, wait=40)   # 대상 고르기: 기본 대상
            used.append(f"{me.species} -> {moves[slot].name}")
        return ("Double battle (two of your Pokemon fight at once): " + "; ".join(used or ["no move chosen"])
                + ". Press A to read the battle text.")

    def do_run(self) -> str:
        st = self.mem.state()
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            raise ValueError("not in a battle")
        if st.battle_kind.startswith("trainer"):
            raise ValueError("you cannot run from a TRAINER battle: use fight")
        if self._ghost_marowak(st):
            return "Not running: this ghost MAROWAK blocks the stairs and must be beaten. " + self.do_fight("BEST")
        if self._want_catch(st):
            # 사용자 요청: 잡아서 키워야 한다. 처음 보는 포켓몬이면 도망 대신 잡는다
            return "Not running: this Pokemon is worth catching. " + self.do_fight("BEST")
        foe = getattr(st, "battle_enemy", None)
        key = (foe.species_id, foe.level, foe.max_hp, foe.hp) if foe else None
        if foe is not None and foe.species_id == 143:
            # 피드백(game2): 12번도로 잠만보 (피리로 깨운 특별 야생 배틀) 에서 run_away 100번 넘게 반복, 배틀이 안 끝남.
            # 공략대로 싸운다 (잠만보 Lv30, 우리 대표는 40 중반)
            return "Not running: fight the SNORLAX (it blocks the road until the battle ends). " + self.do_fight("BEST")
        runs = getattr(self, "_run_tries", {}).get(key, 0) if key == getattr(self, "_run_key", None) else 0
        self._run_key, self._run_tries = key, {key: runs + 1}
        if runs >= 3:
            # 같은 상대 (HP 도 그대로) 에게 도망을 3번 골랐는데 배틀이 그대로 -> 도망이 안 되는 배틀로 보고 싸운다
            return (f"RUN did not end this battle after {runs} tries, so fighting instead. " + self.do_fight("BEST"))
        self._battle_menu_reset()
        self.bridge.press("DOWN", hold=4, wait=8)
        self.bridge.press("RIGHT", hold=4, wait=8)
        self.bridge.press("A", hold=6, wait=60)
        return "RUN chosen. Press A to read the text."

    # ---- 가방/교체/기술/상점 (사용자 요청: 작은 모델이 메뉴 커서를 못 맞추니 버튼 순서를 코드가 정한다) ----------
    # FRLG 가방 주머니 순서: Items, Key Items, Poke Balls (pret item_menu.c). 주머니는 끝에서 돌지 않으므로
    # LEFT 를 여러 번 누르면 어디서 시작하든 Items 로 간다. 목록도 UP 을 많이 누르면 맨 위.
    BAG_POCKET_INDEX = {"Items": 0, "Key Items": 1, "Poke Balls": 2}
    RESIDUAL_MOVES = ("LEECHSEED", "TOXIC", "POISONPOWDER", "POISONGAS", "WILLOWISP")   # 먼저 쓸 순서 (명중 높은 순)

    def do_switch(self, pokemon: str, by_model: bool = False) -> str:
        st = self.mem.state()
        if by_model:
            # 사용자: 이길 수 있는 싸움에서 왜 교체하냐 -> 모델이 고른 교체라도, 지금 포켓몬이 먼저 쓰러뜨리는 싸움이면 싸운다
            from .advisor import better_switch, winning
            me = getattr(st, "battle_player", None)
            if (st.in_battle and me and me.hp > 0 and self._just_switched_in(st)
                    and not str(me.status or "").startswith(("SLP", "FRZ"))):
                return (f"Not switching: {me.species} just came in against {st.battle_enemy.species}; switching "
                        "again would waste the turn and take a free hit, so it fights: " + self.do_fight("BEST"))
            better = better_switch(st, self._learned_factor(st)) if st.in_battle else None
            simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
            if better and simple(better[0].species) not in simple(pokemon):
                pokemon = f"{better[0].species} Lv{better[0].level}"   # 더 나은 쪽이 있으면 그쪽으로
            elif (not better and st.in_battle and me and me.hp > 0
                    and not str(me.status or "").startswith(("SLP", "FRZ")) and winning(me, st.battle_enemy)):
                return (f"Not switching: {me.species} knocks {st.battle_enemy.species} out before it falls, so it "
                        "keeps fighting: " + self.do_fight("BEST"))
        down = self._foe_down(st)
        if down:
            return down
        safari = self._safari_run(st)
        if safari:
            return safari
        if not st.in_battle:
            # 피드백(game3 STUCK): 갈색 체육관 입구에서 'switch WARTORTLE' 6번 (배틀 밖). 선두를 바꾸고 싶은 것 ->
            # 관장 상성으로 가장 좋은 포켓몬을 맨 앞에 두고 공략이 짚은 곳으로 간다
            try:
                lead = self._ensure_trainee_lead(strongest=True)
            except Exception:
                lead = ""
            guided = self._guided_now()
            msg = ("switch works only in battle; outside battle the best Pokemon for the next fight is put first "
                   f"for you{(' (' + lead.strip() + ')') if lead else ''}")
            if guided:
                return f"{msg}, so went on with the plan: " + self.do_go_to(guided)
            raise ValueError(msg + ". Follow the plan's RIGHT NOW step.")
        if "double" in (getattr(st, "battle_kind", "") or ""):
            # 피드백(game4 STUCK, 챔피언로드 3F 2:2): 썬더가 쓰러지고 남은 건 이미 나와 있는 데구리뿐인데 'switch GRAVELER'
            # 6번. 2:2 는 교체 대신 빈 자리를 채우거나 (_double_replace) 남은 포켓몬으로 싸운다
            rep = self._double_replace(st)
            if rep:
                return rep
            return "In a double battle you do not switch; your Pokemon fight: " + self._fight_double(st)
        me = st.battle_player
        simple = lambda v: "".join(ch for ch in v.upper() if ch.isalnum())
        same = [i for i, m in enumerate(st.party) if me and m.species_id == me.species_id and m.level == me.level]
        active = next((i for i in same if st.party[i].hp == me.hp), same[0] if same else 0)
        alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0 and not (same and i == active)]
        alive = [im for im in alive if not self._viewer_benched(im[1])] or alive      # 시청자가 빼 달라고 함
        if not alive:
            if me and me.hp > 0:
                return "No other Pokemon can fight, so you fight this turn: " + self.do_fight("BEST")
            raise ValueError("you have no other Pokemon that can fight")
        # 피드백(game2/game4): 'ZUBAT Lv11' 처럼 레벨까지 붙여 보냄 -> 이름만 비교하고, 같은 종이 여럿이면 레벨로 고른다
        lv = re.search(r"\bL[Vv]\.?\s*(\d+)", pokemon)
        want = simple(re.sub(r"\bL[Vv]\.?\s*\d+", "", pokemon))
        named = [(i, m) for i, m in alive if want in (simple(m.species), simple(m.nickname))]
        pick = next(((i, m) for i, m in named if lv and m.level == int(lv.group(1))), named[0] if named else None)
        from .advisor import _move_scores, damage, mult, types_of
        foe = st.battle_enemy
        ft = types_of(foe) if foe else ()
        def rough(im):
            m = im[1]
            off = max((s[0] for s in _move_scores(m, ft)), default=0)
            risk = max((mult(t, types_of(m)) for t in ft), default=1.0)
            frac = m.hp / max(m.max_hp, 1)
            # 사용자: 피통을 봐야 함 -> 상성 점수에 남은 HP 비율을 곱한다 (피가 1/4 이면 점수도 1/4)
            return (off * frac if off > 0 else off) - risk * 20 * (2 - frac)
        def avg(user, target, moves):
            hits = [damage(user, target, mv) for mv in moves if mv.power and mv.pp != 0]
            if any(h is None for h in hits):
                return None
            return max(((lo + hi) / 2 * hit for lo, hi, hit in hits), default=0.0)
        from .advisor import switch_cost
        entering = not (me and me.hp == 0)
        def score(im):
            # 피드백(game3): 사브리나 체육관 KADABRA Lv38 상대로 CUBONE Lv18 을 골라 (위력x상성만 보고 레벨을 안 봄)
            # 바로 쓰러짐. 능력치를 읽을 수 있으면 스스로 바꿀 때와 같은 기준 (advisor.switch_cost) 으로 고른다
            m = im[1]
            c = switch_cost(m, foe, entering=entering, factor=learned(m)) if foe is not None and foe.moves else None
            if c is not None:
                return (1, -c, m.level)
            return (0, rough(im) * learned(m) if rough(im) > 0 else rough(im) / learned(m), m.level)
        # 사용자 요청(학습): 사천왕 기록에서 이 상대를 자주 쓰러뜨린 포켓몬은 높게, 자주 쓰러진 포켓몬은 낮게
        learned = self._learned_factor(st)
        note = ""
        if pick is None:
            if want not in ("BEST", ""):
                # 피드백(game2): 쓰러진 VENUSAUR 로 'switch' 6번 (오류에 고를 수 있는 이름이 나와도 같은 요청) -> 막힘.
                # 내보낼 수 없는 포켓몬이면 가장 나은 포켓몬을 대신 고른다
                names = ", ".join(m.species for _, m in alive)
                note = f"'{pokemon}' cannot be sent out (fainted or not in the party), so the best of {names} was chosen: "
            # 사용자: 3번 냈다가 4번 -> 쓰러져서 고를 때도 키우는 중인 약한 포켓몬 (최고 레벨 - TRAIN_GAP 이하) 은
            # 센 포켓몬이 남아 있으면 고르지 않는다 (들어오자마자 _swap_out_trainee 가 다시 바꿈)
            top = max(m.level for _, m in alive)
            strong = [im for im in alive if im[1].level > top - self.STRONG_GAP]
            pick = max(strong or alive, key=score)
        elif foe is not None:
            # 사용자: 상성만 보고 피가 거의 없는 포켓몬을 내보냄 -> 한 방에 쓰러질 포켓몬이면 다른 길로
            def turns_left(m):
                take = avg(foe, m, foe.moves) if foe.moves else None
                return m.hp / max(take, 0.5) if take else None
            t = turns_left(pick[1])
            fainted_now = bool(me and me.hp == 0)
            # 스스로 바꾸면 들어오면서 한 대 맞으니 두 대는 버텨야 하고, 쓰러져서 내보낼 때는 한 대 이상
            if t is not None and t < (1.2 if fainted_now else 2.0):
                best = max(alive, key=score)
                tb = turns_left(best[1])
                if not fainted_now:
                    return (f"{pick[1].species} has only {pick[1].hp}/{pick[1].max_hp} HP and would faint to one hit "
                            f"from {foe.species}, so it stays in the back and you fight: " + self.do_fight("BEST"))
                if best[0] != pick[0] and tb is not None and tb >= 2:
                    note = (f"{pick[1].species} has only {pick[1].hp}/{pick[1].max_hp} HP and would faint to one hit, "
                            f"so {best[1].species} ({best[1].hp}/{best[1].max_hp} HP) goes instead: ")
                    pick = best
        idx, mon = pick
        # 배틀 중 파티 화면은 지금 싸우는 포켓몬이 첫 칸 (나머지는 그 자리와 맞바꾼 순서)
        order = list(range(len(st.party)))
        order[0], order[active] = order[active], order[0]
        pos = order.index(idx)
        fainted = bool(me and me.hp == 0)
        # 피드백(game1): switch IVYSAUR -> PARAS -> IVYSAUR ... 교체만 반복하며 턴을 버림. 방금 바꿨으면 싸운다
        last = (list(getattr(self, "recent", None) or self.learn.progress.recent)[-1:] or [""])[0]
        if not fainted and str(last).startswith("switch") and getattr(self, "_did_switch", False):
            # 피드백(game1): 거절 메시지를 무시하고 'switch IVYSAUR' 만 반복 (상대 EKANS HP 1). 거절 대신 바로 싸운다
            return "You just switched, so this turn you fight instead: " + self.do_fight("BEST")
        self._did_switch = True
        if foe is not None:
            self._switch_lock = (mon.species_id, mon.level, foe.species_id, foe.max_hp)
        sig = (getattr(st.battle_enemy, "species_id", None), getattr(st.battle_enemy, "hp", None),
               tuple(m.hp for m in st.party))
        again = fainted and getattr(self, "_faint_switch_sig", None) == sig
        self._faint_switch_sig = sig if fainted and not again else None   # A 길과 B 길을 번갈아 쓴다
        if fainted:
            if "wild" in st.battle_kind and not again:    # 'Use next POKeMON?' -> YES
                # 피드백(game2 STUCK): 같은 자리에서 'Chose ZUBAT' 6번. 이미 파티 화면이면 이 A 가 기절한 칸의 하위
                # 메뉴를 열어 아래 커서 이동이 그 안에서 움직임 -> 두 번째부터는 A 없이 B 로 하위 메뉴만 닫는다
                self.bridge.press("A", hold=6, wait=90)
            else:
                # 피드백(game2/4): 기절 후 교체 화면에서 반복 감지의 A x3 가 0번 칸(기절) 하위 메뉴를 열어 둔 채라
                # DOWN 이 하위 메뉴 안에서 움직임. 강제 교체 화면에서 B 는 취소가 안 되고(pret: SE_FAILURE) 하위 메뉴만 닫음
                for _ in range(2):
                    self.bridge.press("B", hold=6, wait=30)
            # 커서가 어디 있든 0번 칸으로 (pret UpdatePartySelectionSingleLayout: LEFT -> 0, CANCEL 에선 DOWN -> 0)
            for b in ("LEFT", "DOWN", "LEFT"):
                self.bridge.press(b, hold=4, wait=12)
        else:
            self._battle_menu_reset()
            self.bridge.press("DOWN", hold=4, wait=8)    # POKeMON (왼쪽 아래)
            # 피드백(game1): 'Chose IVYSAUR' 만 반복되고 교체가 안 됨. 파티 화면이 열리는 페이드가 1초보다 길어
            # 그동안 누른 DOWN 이 사라졌을 가능성 -> 충분히 기다린다
            self.bridge.press("A", hold=6, wait=120)
        # 피드백(game1): 한 배틀에서 여러 번 바꾸면 파티 화면 순서가 '0번과 맞바꾼 순서' 가 아니게 됨 (pret
        # UpdatePartyToBattleOrder: 파티 화면이 열려 있는 동안 gPlayerParty 자체가 배틀 순서로 바뀜). 열린 화면의 순서를
        # 그대로 읽어 칸을 찾는다
        try:
            shown = self.mem.state().party
            key = (mon.species_id, mon.level, mon.hp, mon.max_hp)
            hit = [i for i, m in enumerate(shown) if (m.species_id, m.level, m.hp, m.max_hp) == key]
            if len(hit) == 1:
                pos = hit[0]
        except Exception:
            pass
        for _ in range(pos):
            self.bridge.press("DOWN", hold=4, wait=12)
        self.bridge.press("A", hold=6, wait=40)          # 포켓몬 선택 -> SHIFT / SUMMARY / CANCEL
        self.bridge.press("A", hold=6, wait=150)         # SHIFT
        after = self.mem.state()
        now = after.battle_player
        if now and now.species_id == mon.species_id and now.hp > 0 and (
                not me or now.species_id != me.species_id or (now.level, now.hp) != (me.level, me.hp)):
            return note + f"Switched to {mon.species} Lv{mon.level}. Press A to read the text."
        return note + (f"Chose {mon.species} in the POKeMON menu. It comes out when the turn runs: press A to read the "
                "text. If a menu is still open, press B.")

    def _pending_move(self, st):
        """지금 배우려는 기술: (포켓몬, 새 기술 id). 레벨업 시점 기술 중 아직 모르는 것 (4개가 찬 경우)."""
        from .gamedata import LEARNSET, MOVES
        mons = list(st.party)
        if st.battle_player:
            mons.insert(0, st.battle_player)
        for mon in mons:
            known = {mv.id for mv in mon.moves}
            for lv, mid in LEARNSET.get(mon.species_id, []):
                if (mon.species_id, lv, mid) in self._learn_answered:
                    continue
                if lv == mon.level and mid not in known and mid in MOVES and len(mon.moves) >= 4:
                    return mon, mid
        return None, None
