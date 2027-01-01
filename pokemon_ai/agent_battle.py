"""Agent 의 배틀: 싸우기/교체/선두/훈련/전설/2:2 (agent.py 에서 나눔: 동작은 그대로)."""

from __future__ import annotations

import json

from . import thrift_emerald
from .agent_common import *  # noqa: F401,F403
from .rom import R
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

    @staticmethod
    def _skip_legend(foe) -> bool:
        """잡지 않기로 한 전설의 새 (guide.SKIP_ARTICUNO)"""
        from . import guide
        return guide.SKIP_ARTICUNO and foe.species_id == 144

    def _want_catch(self, st) -> bool:
        from .advisor import BALLS, WEAK_BST, bag_count, catch_value
        from .gamedata import SPECIES
        foe = st.battle_enemy
        if self._ghost_marowak(st) or "safari" in (getattr(st, "battle_kind", "") or ""):
            return False
        if not st.in_battle or "wild" not in st.battle_kind or not foe or foe.hp == 0:
            return False
        if entry_plan.wants(st, foe.species_id):
            # 추천 엔트리 (3회차): 파티가 꽉 찼어도 (박스로 간다), 3마리만 키우는 판이어도 잡는다. 마스터볼은 안 쓴다
            me = st.battle_player
            if foe.species_id == entry_plan.SNORLAX:
                # 피드백(3회차 game4): 한 번뿐인 잠만보에게 볼 두 개를 던지고, 내 HP 가 25% 아래라 '그만 잡고 싸우기' 가 됐다
                # -> HP 와 상관없이 볼이 있으면 계속 던진다 (_battle_heal 이 먼저 회복한다)
                return entry_plan._balls(st) > 0
            return entry_plan._balls(st) > 0 and not (me and me.max_hp and me.hp < me.max_hp * 0.25)
        if len(st.party) >= 6 or not bag_count(st, BALLS) or self._skip_legend(foe):
            return False
        if foe.species_id in {m.species_id for m in st.party}:
            return False
        if self._viewer is not None and self._viewer.wants_catch(foe.species_id):
            me = st.battle_player
            return not (me and me.max_hp and me.hp < me.max_hp * 0.25)      # 시청자 부탁
        from .guide import need_cut_catch
        # 추천 엔트리를 모으는 판은 엔트리에 CUT 담당이 있다: 정말 막혀서 공략이 6번도로로 보냈을 때만
        if (foe.species_id in self.CUT_SPECIES and need_cut_catch(st)
                and (not entry_plan.WANT or st.map_name == "Route6" and self._stage_key(st) == "surge")):
            return True    # 피드백(game3): 파티에 CUT 을 배울 포켓몬이 없다 -> 6번도로 뚜벅쵸/나옹은 꼭 잡는다
        if entry_plan.WANT:
            return False   # 사용자(3회차): 꼬렛은 왜 잡은 거야 -> 추천 엔트리만 잡는다 (예비로도 안 잡고 볼을 아낀다)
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
        if entry_plan.WANT:
            # 피드백(3회차 game3/4): 엔트리가 다 모이기 전이라 빈자리에 RATTATA Lv3 이 들어가 맨 앞에서 경험치를 가져감
            return {(m.species_id, m.level) for m in st.party if entry_plan.line_of(m.species_id)}
        best = sorted(st.party, key=lambda m: (not entry_plan.line_of(m.species_id), -m.level))[:self.TEAM_TARGET]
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
        if entry_plan.DRILLS and entry_plan.drill(st, stage := self._stage_key(st)):
            # 피드백 12/29 (game2): 번치코가 되려면 영치코가 레벨을 올려야 하는데, 야생마다 마릴리와 썬더볼트로 바꿔 경험치를 나눴다
            low = [(m.species_id, m.level) for m in entry_plan.low(st, stage)]
            out = [m for m in out if (m.species_id, m.level) in low] if not me or (me.species_id, me.level) not in low else []
            out = [m for m in out if m not in entry_plan.rear(st, stage)]
        out = [m for m in out if entry_plan.line_of(m.species_id)] or out     # 추천 엔트리를 먼저 키운다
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
        focus = None if entry_plan.WANT else self.FOCUS_TRAINEE
        return sorted(out, key=lambda m: ((m.species_id, m.level) != pick, m.species_id != focus, m.level))

    # pret src/data/party_menu.h sFieldMoves: 파티 화면 하위 메뉴는 SUMMARY, (기술 순서대로) 필드 기술, SWITCH, ITEM, CANCEL
    FIELD_MOVE_IDS = frozenset({148, 15, 19, 70, 57, 249, 127, 100, 91, 208, 135, 230} | ({290, 291} if R.name == "emerald" else set()))      # 에메랄드: 비밀의힘, 다이빙도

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
        cands = [(i, m) for i, m in cands if entry_plan.line_of(m.species_id)] or cands
        if entry_plan.DRILLS and entry_plan.drill(st, stage := self._stage_key(st)):       # 관장 전 훈련: 기준에 못 미친 가장 낮은 포켓몬
            low = entry_plan.low(st, stage)
            # 학습장치를 지닌 쪽은 뒤에서도 절반을 받으니, 앞자리는 나머지 중 가장 낮은 포켓몬에게
            weak = entry_plan.BEHIND.get(entry_plan.DRILLS[stage][0], ())           # 이 자리의 야생에게 약한 계열은 맨 나중에
            best = min(((i, m) for i, m in enumerate(party) if m in low and m.hp > 0),
                       key=lambda im: (entry_plan.line_of(im[1].species_id) in weak, getattr(im[1], "item", 0) == entry_plan.EXP_SHARE, im[1].level), default=(None, None))
            # 피드백 01:05 (game2): 앞장선 톱치가 꼬마돌의 자폭에 쓰러질 때마다 마을까지 다녀와, 게임 시간 한 시간에 여덟 바퀴뿐이었다
            # -> 앞에 설 만한 것이 없으면 가장 센 포켓몬이 싸우고, 톱치는 학습장치로 절반을 받는다
            if best[1] in (behind := entry_plan.rear(st, stage)):
                return max(((i, m) for i, m in enumerate(party) if m.hp > 0 and m not in behind and can_attack(m)), key=lambda im: im[1].level, default=best)[0]
            return best[0]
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
            if entry_plan.WANT and best is not None:
                return best[0]           # 가장 센 포켓몬과 레벨 차가 작아도 Lv45 까지는 계속 키운다
            # 피드백(game4): 사천왕 준비 (Lv50 4마리) 인데 ZAPDOS Lv56 (이미 50 넘음) 을 선두로 세워 라프라스 Lv36 이
            # 1시간째 그대로. 50 아래에서 가장 높은 (데미지 기술이 있는) 포켓몬을 키운다 = 4마리째에 가장 빨리 닿는다
            below = [(i, m) for i, m in cands if m.level < LEAGUE_LEVEL and any(mv.power for mv in m.moves)]
            if below:
                return max(below, key=lambda im: (im[1].level, -im[0]))[0]
        if not cands:
            if entry_plan.WANT and not (entry_plan.line_of(party[0].species_id) and party[0].hp > 0):
                # 맨 앞이 엔트리가 아니면 (자리만 채우는 포켓몬) 엔트리 중 가장 센 포켓몬을 되돌려 놓는다
                return max(((i, m) for i, m in enumerate(party) if m.hp > 0 and entry_plan.line_of(m.species_id)),
                           key=lambda im: im[1].level, default=(None,))[0]
            return None
        bad = entry_plan.AVOID.get(st.map_name.split("_")[0], ()) if entry_plan.AVOID else ()
        if bad and all(entry_plan.line_of(m.species_id) in bad for _, m in cands):
            return max(((i, m) for i, m in enumerate(party) if m.hp > 0), key=lambda im: im[1].level, default=(None,))[0]
        if entry_plan.WANT:              # 추천 엔트리: 가장 뒤처진 포켓몬부터 (높은 쪽부터 키우면 나머지는 그대로 남는다)
            return min(cands, key=lambda im: (not any(mv.power for mv in im[1].moves), entry_plan.line_of(im[1].species_id) in bad,
                                              getattr(im[1], "item", 0) == entry_plan.EXP_SHARE, im[1].level))[0]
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
        from .advisor import mult, taken
        off = max((mult(mv.type, ftypes) for mv in m.moves if mv.power and mv.pp > 0 and mv.type), default=0.0)
        dfn = max((taken(t, m) for t in ftypes), default=1.0)
        return off - dfn

    @staticmethod
    def _trapped(st) -> bool:
        from .advisor import trapped
        return trapped(getattr(st, "battle_player", None), getattr(st, "battle_enemy", None))

    @staticmethod
    def _helper_stays(st) -> bool:
        """이 관장 때문에 키운 도우미는 효과가 굉장한 기술이 있는 동안 남는다. 피드백 14:36 (game1, 민지): 마릴리 Lv18 의 물대포는 둔타의 HP 를
        한 번에 3/4 깎는데, 첫 턴에 하리뭉으로 바꿔 구멍파기로 오래 끌었다. 모의전은 마릴리가 쓰러질 때까지 싸우는 것으로 78~90%"""
        from .advisor import times
        me, foe = getattr(st, "battle_player", None), getattr(st, "battle_enemy", None)
        return bool(me and foe and me.hp and entry_plan.line_of(me.species_id) in entry_plan.SUPPORT_NOW and boss_battle(st)
                    and any(mv.power and mv.pp > 0 and mv.type and times(mv, foe) >= 2 for mv in me.moves))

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
        if book and foe and in_league(getattr(st, "map_name", "")):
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
        if not me or not foe or me.hp == 0 or foe.hp == 0 or not st.party or "double" in kind or self._trapped(st) or self._helper_stays(st) or self._keeps_power(st):
            return None
        if "matchup" in kinds and "trainer" in kind:
            done = self._foe_asleep_swap(st, me, foe)
            if done:
                return done
        if self._just_switched_in(st):
            return None
        key = (foe.species_id, foe.level, foe.max_hp)
        seen = self.__dict__.setdefault("_matchup_swaps", set())
        if key in seen:
            return None
        from .advisor import better_switch, switch_cost
        factor = self._learned_factor(st)
        top = max(m.level for m in st.party)
        if ("trainee" in kinds and me.level <= top - self.STRONG_GAP and foe.level > me.level + 4
                and not self._trainee_wins(me, foe)):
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
                and not has_status(me, "SLP", "FRZ")):
            better = better_switch(st, factor)
            if better and not self._viewer_benched(better[0]):
                seen.add(key)
                m, c_me, c_m = better
                self._count_switch("matchup", f"{me.species.title()}{me.level} -> {m.species.title()}{m.level} vs {foe.species.title()}{foe.level}")
                return (f"Bad matchup: {me.species} would lose about {min(c_me, 1) * 100:.0f}% of its HP"
                        + (" (it would faint first)" if c_me >= 1 else "") + f" against {foe.species}; {m.species} "
                        f"only about {c_m * 100:.0f}%, so it comes in: " + self.do_switch(f"{m.species} Lv{m.level}"))
        return None

    def _foe_asleep_swap(self, st, me, foe) -> str:
        """상대가 막 잠들었을 때 한 번만 본다 (오래 잤으면 곧 깬다). 들어온 뒤에는 같은 상대 앞에서 다시 바꾸지 않는다"""
        from .advisor import sleep_switch
        key = (foe.species_id, foe.level, foe.max_hp)
        if not has_status(foe, "SLP"):
            self._sleep_seen = None
            return ""
        if self.__dict__.get("_sleep_seen") == key or has_status(me, "SLP", "FRZ"):
            return ""
        self._sleep_seen = key
        better = sleep_switch(st, self._learned_factor(st), self._viewer_benched)
        if not better:
            return ""
        m = better[0]
        self.__dict__.setdefault("_matchup_swaps", set()).add(key)
        self._count_switch("asleep", f"{me.species.title()}{me.level} -> {m.species.title()}{m.level} vs {foe.species.title()}{foe.level}")
        return (f"{foe.species} is asleep, so switching costs nothing, and {m.species} hits it much harder than {me.species}: "
                + self.do_switch(f"{m.species} Lv{m.level}"))

    ALONE = 0.5              # 상대를 쓰러뜨릴 때까지 잃을 HP 가 이만큼 아래면 약한 포켓몬이 직접 싸워 경험치를 다 가진다
    EASY_WIN = 0.4           # 체육관 (3마리 팀): 다시 들어올 센 포켓몬이 이만큼도 잃지 않을 상대에게만 경험치를 나눈다

    def _trainee_wins(self, me, foe) -> bool:
        """3마리 팀: 레벨이 밀려도 상성으로 이길 상대면 바꾸지 않는다 (바꾸면 경험치의 절반이 센 포켓몬에게 간다)"""
        from .advisor import switch_cost
        cost = switch_cost(me, foe, entering=False) if entry_plan.small() else None
        return cost is not None and cost <= self.ALONE

    def _easy_win(self, me, foe) -> bool:
        """센 포켓몬이 다시 들어오며 한 대 맞고도 넉넉히 이길 상대인지.
        피드백(3회차 사천왕): 칸나의 쥬레곤, 야도란, 라프라스는 이상해꽃/리자몽의 HP 를 그 한 대에 42~70% 깎는다"""
        from .advisor import switch_cost
        cost = switch_cost(me, foe, entering=True)
        return cost is not None and cost <= self.EASY_WIN

    def _count_switch(self, kind: str, what: str) -> None:
        n = self.__dict__.setdefault("_switch_counts", {})
        n[kind] = n.get(kind, 0) + 1
        self._switch_last = f"{kind} {what}"

    def _switch_note(self) -> str:
        """피드백: 상성 교체가 실제로 나오는지. 이 숫자가 없어서 한 번도 안 나오던 것을 몰랐다"""
        n = self.__dict__.get("_switch_counts") or {}
        return (" | switches: " + ", ".join(f"{k} {v}" for k, v in sorted(n.items()))
                + f", last: {self._switch_last}") if n else ""

    # pret battle_scripts_1.s BattleScript_FaintedMonTryChoose 의 yesnobox: 'Will you change POKeMON?'
    ASK_CHANGE = R.ASK_CHANGE

    def _next_foe(self):
        """곧 나올 상대 (pret gBattleStruct->monToSwitchIntoId[1], +0x5D: 질문이 뜨기 전에 이미 정해져 있다). 못 읽으면 None"""
        from .firered import G_ENEMY_PARTY, POKEMON_SIZE
        try:
            i = self.mem.u8(self.mem.u32(self.G_BATTLE_STRUCT) + 0x5D)
            foe = self.mem.decode_party_mon(self.bridge.read(G_ENEMY_PARTY + i * POKEMON_SIZE, POKEMON_SIZE)) if i < 6 else None
        except Exception:
            return None
        return foe if foe and foe.hp > 0 else None

    def _change_for_free(self, st):
        """'Will you change POKeMON?' 이 떠 있을 때: 다음 상대에게 훨씬 나은 포켓몬이 있으면 YES 를 누르고 바꾼다.
        그런 포켓몬이 없으면 키울 포켓몬 (_share_next). 바꾸러 갔으면 (포켓몬, 다음 상대, 까닭). 아니면 None (B = NO 로 넘긴다)"""
        from .advisor import free_switch
        me, foe = st.battle_player, self._next_foe()
        if not me or me.hp == 0 or foe is None:
            return None
        ahead = self._ahead_next(st)
        if ahead is None:
            dancer = self._dancer(st, foe)
            if dancer is None and self._keeps_power(st, foe) or dancer is not None and (dancer.species_id, dancer.level) == (me.species_id, me.level):
                return None
            book = getattr(self, "bossbook", None) if in_league(st.map_name) else None
            better = (dancer,) if dancer else free_switch(
                st.party, me, foe, (lambda m: book.foe_factor(foe.species, m.species)) if book else None, self._viewer_benched)
            mon, why = (better[0], "free") if better else (self._share_next(st, me, foe), "share")
        else:
            mon, why = st.party[ahead[0]] if ahead[0] is not None else None, "free"
        if mon is None:
            return None
        guess = [m for m in st.party if m is not next((x for x in st.party if x.species_id == me.species_id
                                                       and x.level == me.level), None)].index(mon) + 1
        self.bridge.press("A", hold=6, wait=40)             # YES
        if not self._party_open(wait=True):
            return None
        slot = self._shown_slot(mon, guess)
        self._party_cursor_fix(slot, force=True)
        if self.mem.u8(self.G_PARTY_MENU + 9) != slot:
            self.bridge.press("B", hold=6, wait=40)         # 커서를 못 맞췄으면 바꾸지 않고 나간다 (이 화면은 B 로 닫힌다)
            return None
        self.bridge.press("A", hold=6, wait=40)             # SHIFT / SUMMARY / CANCEL
        self.bridge.press("A", hold=6, wait=60)             # SHIFT
        return mon, foe, why

    SHARE_HP = 0.6           # 센 포켓몬이 다시 들어오며 한 대 맞으니, 이보다 HP 가 적으면 그냥 이어서 싸운다

    def _share_next(self, st, me, foe):
        """사용자: 레벨 분배가 잘 안 됨 (2회차 게임2: 리자몽 36 -> 55 동안 꼬렛은 14 -> 19). 경험치를 받을 명단은 상대가 한 마리
        나올 때마다 새로 만들어진다 (pret battle_util.c OpponentSwitchInResetSentPokesToOpponentValue: 그때 나와 있는 포켓몬만).
        그래서 키울 포켓몬이 맨 앞에 나왔다가 바뀌면 첫 상대의 경험치만 나눠 받았다 -> 보통 트레이너와 싸울 때는 다음 상대
        앞에도 공짜로 내보낸다. 상대가 세면 _switch_plan 이 바로 센 포켓몬과 바꾼다 (맞는 쪽은 센 포켓몬)"""
        top = max(m.level for m in st.party)
        # 사용자: '교체할때 왜 자꾸 턴낭비를 하는거같지' -> 사천왕전에서는 나누지 않는다. 센 포켓몬이 다시 들어오며 매번 한 대 맞는데
        # 그 HP 를 채울 곳이 없다 (모의, 3회차 game2: 국화까지 이긴 비율이 나누면 38%, 안 나누면 45%)
        # 3마리 팀은 체육관의 큰 경험치도 나눈다
        gym = entry_plan.small() and in_gym(st.map_name) and self._easy_win(me, foe)
        if ("trainer" not in (st.battle_kind or "") or "double" in st.battle_kind or boss_battle(st) and not gym
                or in_league(st.map_name) or me.level <= top - self.TRAIN_GAP
                or me.hp < me.max_hp * self.SHARE_HP):
            return None
        core = self._core(st)
        weak = [m for m in st.party if m.hp >= m.max_hp * 0.5 and m.level <= top - self.TRAIN_GAP
                and (core is None or (m.species_id, m.level) in core) and not self._viewer_benched(m)
                # 레벨 차가 작아 _switch_plan 이 바꿔 주지 않는 포켓몬은 스스로 싸울 만한 상대에게만
                and (foe.level <= m.level + 4 or m.level <= top - self.STRONG_GAP)
                and any(mv.power and mv.pp > 0 for mv in m.moves)]
        weak = [m for m in weak if entry_plan.line_of(m.species_id)] or weak
        return min(weak, key=lambda m: m.level, default=None)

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
            from .bossbook import FIRST_ROOM, LEAGUE_TYPES
            # 피드백(game3): 시바 방에서 국화 방으로 가며 시바(격투/바위) 상성으로 LAPRAS 를 선두로 -> 국화전에 LAPRAS 선두.
            # 다음 사천왕 방으로 가는 길이면 그 방의 타입으로 고른다
            # 공략의 목표에는 자리가 붙는다 ('PokemonLeague_AgathasRoom at x=6, y=2') -> 방 이름만 비교한다
            toward = toward.split(" at x=")[0]
            room = toward if toward in LEAGUE_TYPES else st.map_name if st.map_name in LEAGUE_TYPES else (
                FIRST_ROOM if st.map_name in ("IndigoPlateau_PokemonCenter_1F", "EverGrandeCity_PokemonLeague_1F") else "")
            if room:
                gtypes = LEAGUE_TYPES[room]   # 피드백: 시바/국화 방에서도 칸나(얼음/물) 상성으로 선두를 골랐음
            book = getattr(self, "bossbook", None)
            learned = (lambda m: book.room_bonus(room, m.species)) if room and book else (lambda m: 0.0)
            alive = [(i, m) for i, m in enumerate(st.party) if m.hp > 0]
            # 피드백(3회차 game2, 챔피언로드 3F): 공격 PP 가 모두 0 인 CHARIZARD Lv55 가 맨 앞 -> 때릴 수 있는 포켓몬 중에서
            alive = [im for im in alive if can_attack(im[1])] or alive
            top = max((m.level for _, m in alive), default=0)
            # 피드백(game3, 목호 방): ZAPDOS Lv70 이 선두, LAPRAS Lv60 (냉동빔: 드래곤/비행에 4배) 은 레벨 차 6 이상이라
            # 후보에서 빠졌다. 사천왕 방에서는 방 타입에 효과가 굉장한 공격기가 있으면 레벨 차 LEAGUE_GAP 까지 후보
            from .advisor import mult
            def super_eff(m):
                return bool(gtypes) and any(mv.power and mv.pp > 0 and mv.type and mult(mv.type, gtypes) >= 2
                                            for mv in m.moves)
            strong = [(i, m) for i, m in alive if m.level > top - self.STRONG_GAP
                      or (room and m.level > top - self.LEAGUE_GAP and super_eff(m))
                      or (entry_plan.line_of(m.species_id) in entry_plan.SUPPORT_NOW and super_eff(m))]
            # 사용자: 상성만 보고 피가 적은 포켓몬을 앞에 세우지 않게 -> 남은 HP 비율이 낮으면 감점 (반 피면 -1)
            hpf = lambda m: 2 * (m.hp / max(m.max_hp, 1)) - 2
            # 피드백 17:20 (game2, 민지): 영치코와 마릴리가 동점이라 레벨 높은 영치코가 먼저 나가 졌다. 모의전 (약 1개): 영치코 먼저 77%,
            # 마릴리 먼저 93% -> 이 관장 때문에 키운 도우미를 앞세운다
            helper = lambda m: 1.0 if entry_plan.line_of(m.species_id) in entry_plan.SUPPORT_NOW and super_eff(m) else 0.0
            seat = entry_plan.seat(st, self._stage_key(st), 0) if entry_plan.SEATS else None
            if room and entry_plan.LEAGUE_PLAN:             # 모의전에서 그 방의 맨 앞에 세운 포켓몬
                first = (self._room_plan(room) or (thrift_emerald.holder(st),))[0]
                seat = next((i for i, m in alive if entry_plan.line_of(m.species_id) == first), seat)
            slot = seat if seat is not None else max(strong, key=lambda im: (self._matchup(im[1], gtypes) + learned(im[1]) + hpf(im[1]) + helper(im[1]),
                                               im[1].level, -im[0]))[0] if strong else None
        else:
            slot = self._trainee_slot(st)
        planned = slot
        slot = self._viewer_lead(st, slot, strongest)
        if not slot:      # None 이거나 이미 맨 앞(0)
            return self._second_seat(st)
        if self.actions < getattr(self, "_lead_retry_at", 0):
            return ""
        mon = st.party[slot]
        self._open_party_slot(st, slot)
        press, shown = self._tap, self._menu_shown()
        if shown != "the map":                              # 메뉴가 안 열렸으면 A 를 누르지 않는다 (앞사람에게 말을 건다)
            press("A", 40)                                  # SUMMARY, 필드 기술..., SWITCH, ITEM, CANCEL
            n_field = sum(1 for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS)
            for _ in range(1 + n_field):
                press("DOWN", 8)
            press("A", 40)                                  # SWITCH -> 바꿀 칸 고르기
            press("LEFT", 12)                               # 첫 칸
            press("A", 120)                                 # 맞바꾸기
        for _ in range(4):
            press("B", 40)
        after = self.mem.state().party
        ok = bool(after) and after[0].species_id == mon.species_id and after[0].level == mon.level
        if not ok and shown == f"screen {self.CB2_BATTLE:#x}":
            # 피드백(3회차 game3, 마티스): 남은 대사를 넘기다 배틀이 시작됐다. 메뉴 실패가 아니니 다음번에 쉬지 않는다
            self._lead_note = f"battle began before {mon.species.title()}{mon.level} could go first at {st.map_name}"
            return ""
        if not ok:
            # 피드백(game2, 칸나 방): PARASECT Lv28 이 선두인 채 사천왕전. 한 번 실패하면 50번 행동 동안 다시 안 해서 배틀이
            # 시작돼 버린다 -> 관장/사천왕 앞에서는 바로 다시 하고, 세 번 이어서 안 되면 쉰다 (사천왕 길에서는 잠깐만)
            self._lead_fails = fails = self.__dict__.get("_lead_fails", 0) + 1
            self._lead_retry_at = self.actions + (50 if not strongest else 0 if fails % 3 else 5 if room else 50)
            self._lead_note = f"{fails}x {mon.species.title()}{mon.level} not put first at {st.map_name} ({shown})"
            return ""
        if self.__dict__.get("_lead_fails", 0):
            self._lead_note += ", then it worked"       # 보고서에 남은 실패가 지금도 그런지 보이게
        self._lead_fails = 0
        why = "as a viewer asked" if slot != planned else "for the leader battle" if strongest else "to share battle EXP"
        return f"({mon.species} Lv{mon.level} was put first in the party {why}) "

    CB2_BATTLE = R.CB2_BATTLE

    def _menu_shown(self) -> str:
        """포켓몬 목록을 연 뒤 실제로 떠 있는 화면 (피드백에 남긴다). START 가 안 먹었으면 'the map'."""
        try:
            if self._party_open():
                return "party screen"
            cb, ow = self._cb2(), getattr(self.mem, "overworld_cb2", None)
            return "the map" if cb and isinstance(ow, int) and cb == ow & ~1 else f"screen {cb:#x}"
        except Exception:
            return "screen unknown"

    def _wild_plan(self, st, scores, moves):
        """야생 배틀에서 잡기/키우기. (응답 문자열 또는 None, 쓸 기술 칸 또는 None)"""
        foe, me = st.battle_enemy, st.battle_player
        if not foe or not me:
            return None, None
        if foe.species_id in LEGEND_FLAGS or (foe.species_id == entry_plan.SNORLAX and self._want_catch(st)):
            return self._legend_plan(st, scores, moves)          # 잠만보도 한 번뿐이고 포획률 25: 재우고 깎아서 던진다
        key = (foe.species_id, foe.level, foe.max_hp)
        fails = getattr(self, "_catch_fails", {})
        self._catch_fails = fails
        # 피드백(game2): MEOWTH 에 'POKE BALL was NOT thrown' 만 20분 넘게 반복 (재시도해도 같음). 같은 상대에게 두 번
        # 안 던져지면 이 배틀은 잡기를 그만두고 싸운다
        if self._want_catch(st) and fails.get(key, 0) < 2:
            # 체력이 절반 이하이거나, 쓰러뜨리지 않고 깎을 기술이 없으면 바로 던진다
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and foe.max_hp * self.DENT <= self._max_damage(me, foe, moves[x[1]]) < foe.hp and moves[x[1]].id != 117]
            if foe.hp <= foe.max_hp * 0.5 or not safe:
                out = self.do_catch()
                if "NOT thrown" in out:
                    fails[key] = fails.get(key, 0) + 1
                    if fails[key] >= 2:
                        out += " The ball did not go twice, so this battle you fight instead."
                return f"Your team needs more Pokemon, so you try to CATCH this {foe.species}: " + out, None
            best_safe = max(safe)
            return None, (best_safe[1], f" (weakening {foe.species} without knocking it out, to catch it next)")
        if entry_plan.WANT and self._vr_strong_lead(st):
            # 피드백(3회차 game2/game4): 챔피언로드에서 야생과 다 싸우다 PP 와 HP 가 바닥나 두 게임 모두 두 번씩 전멸
            ran = self._run_from(foe)
            if ran:
                goal = "the Pokemon League" if R.name == "emerald" else "Indigo Plateau"
                return f"Saving HP and PP for the way through to {goal}, so away from this wild {foe.species}: " + ran, None
        climb = {"MagmaHideout": "Maxie", "SkyPillar": "the top of the tower"}.get(st.map_name.split("_")[0])
        if (climb and me.level == max(m.level for m in st.party) and not entry_plan.drill(st, self._stage_key(st))
                and not self._trapped(st) and getattr(self, "_hideout_ran", None) != key):
            # 피드백 12:08 (game2): 마적에게 가는 네 층의 야생과 다 싸우다 번치코의 오버히트와 불꽃펀치가 둘 다 0 이 돼 3층에서 되돌아갔다
            self._hideout_ran = key
            if ran := self._run_from(foe):
                if climb == "Maxie" and (getattr(st, "story", None) or {}).get("groudon"):
                    return f"Maxie is beaten, so away from this wild {foe.species}: " + ran, None
                return f"Saving PP for {climb}, so away from this wild {foe.species}: " + ran, None
        top = max(m.level for m in st.party)
        if me.level <= top - self.TRAIN_GAP and me.hp < me.max_hp * 0.35 and not self._trapped(st):
            strong = next((m for m in st.party if m.level == top and m.hp > 0), None)
            if strong and getattr(self, "_train_back", None) != key:
                self._train_back = key
                return (f"{me.species} is training but its HP is low, so the strong {strong.species} comes back: "
                        + self.do_switch(f"{strong.species} Lv{strong.level}")), None
        if me.level >= top - 2 and getattr(self, "_train_key", None) != key and not self._vr_strong_lead(st) \
                and not self._just_switched_in(st) and not self._trapped(st):      # 피드백(game3): 방금 들어온 SQUIRTLE 을 바로 RATTATA 로 또 바꿈
            t = self._trainees(st, foe)
            if t:
                self._train_key = key
                return (f"Training: {t[0].species} Lv{t[0].level} is far behind, so it fights this wild "
                        f"{foe.species} to get EXP: " + self.do_switch(f"{t[0].species} Lv{t[0].level}")), None
        if entry_plan.WANT and entry_plan.skip_wild(st):
            ran = self._run_from(foe)
            if ran:
                return f"{foe.species} Lv{foe.level} is not the Pokemon you are looking for and gives little EXP: " + ran, None
        return self._wild_escape(st, scores), None

    # 피드백 1/1 23:52 (game3): 몸통박치기가 가보리 HP 32 를 한 번에 1 씩만 깎는데 계속 때리다 참기 (117) 까지 썼다. 그사이 늪짱이만 54 -> 26
    # -> 한 번에 이만큼도 못 깎으면 깎지 않고 바로 던진다
    DENT = 0.12
    WILD_RUN_AT = 0.35

    def _wild_escape(self, st, scores) -> str | None:
        """피드백(game1, 무인발전소): 혼란에 걸린 VENUSAUR 가 야생 MAGNEMITE 에게 RAZOR LEAF 만 고르며 자기를 때려
        HP 41 -> 25 -> 8 (PP 23 그대로). 야생이면 질 이유가 없다: HP 가 낮고 이번 턴에 확실히 못 끝내면 도망친다"""
        foe, me = st.battle_enemy, st.battle_player
        if not me.max_hp or me.hp == 0 or me.hp > me.max_hp * self.WILD_RUN_AT:
            return None
        if foe.species_id == 143 or self._ghost_marowak(st):
            return None                      # 길을 막는 상대는 이겨야 지나간다
        shaky = me.confused or has_status(me, "SLP", "FRZ", "PAR")
        if not shaky and max((x[0] for x in scores), default=0) >= 900:     # advisor: 쓰러뜨리면 +1000 * 명중률
            return None
        ran = self._run_from(foe)
        why = "is confused and " if me.confused else ""
        return ran and f"{me.species} {why}has only {me.hp}/{me.max_hp} HP and this is a wild battle, so RUN: " + ran

    LEGEND_SLEEP_TRIES = 4
    BOSS_SLEEP_TRIES = 2

    def _boss_sleep(self, st, moves):
        """피드백(game2/4): 독수에게 VENUSAUR 51 혼자 계속 짐. 풀/독 기술은 독 타입에 반감이라 오래 끌다 TOXIC,
        SMOKESCREEN, SELFDESTRUCT (pret trainer_parties.h 독수) 에 당함. 체육관/사천왕 방에서는 상대가 멀쩡하면
        SLEEP POWDER 같은 재우기 기술을 먼저 (잠든 상대는 아무것도 못 함). 상대마다 한 배틀에 2번까지.
        피드백(game1): 실프 7층 라이벌에게 하루 3번 전멸 (VENUSAUR 45 는 SLEEP POWDER 가 있는데 체육관이 아니라 안 씀) -> 라이벌과 비주기에게도.
        모의 배틀에서 이길 확률이 5% -> 42%"""
        foe = st.battle_enemy
        boss_room = boss_battle(st) or in_league(st.map_name)
        if not foe or not boss_room or foe.status or foe.hp <= foe.max_hp * 0.5:
            return None
        slot = next((i for i, m in enumerate(moves) if m.id in LEGEND_SLEEP and m.pp > 0), None)
        if slot is None:
            return None
        # 사용자: 한 방에 보낼 수 있는 상대에게도 수면가루를 쓴다 -> 한 번에 쓰러뜨리거나, 두 번이면 되고 우리가 그 두 배를
        # 버티면 재우지 않고 바로 때린다 (재우기는 한 턴을 쓰고 빗나가기도 한다)
        from .advisor import exchange
        turns = exchange(st.battle_player, foe)
        if turns and (turns[0] <= 1 or turns[0] <= 2 and turns[1] >= 2 * turns[0]):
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
        what_is = "Legendary" if foe.species_id in LEGEND_FLAGS else "Wanted"
        if self._skip_legend(foe):
            # 사용자 요청: 프리저는 잡지 않는다 (도망치면 FOUGHT 플래그가 안 켜져 새는 그대로 남음)
            ran = self._run_from(foe)
            return (ran and "Not catching ARTICUNO (the plan skips it and goes to Victory Road), so RUN: " + ran), None
        balls = dict(st.bag.get("Poke Balls", []))
        if balls.get("MASTER BALL", 0) > 0 and foe.species_id in LEGEND_FLAGS:
            return f"{what_is} {name}! Throwing the MASTER BALL (it never misses): " + self._legend_throw(), None
        if not bag_count(st, BALLS):
            from .guide import BALL_MONEY
            # 프리저는 연분홍 상점의 하이퍼볼 (1200) 로 다녀온다 (guide._art_ball_trip 과 같은 기준)
            need = 1200 if name.upper() == "ARTICUNO" else BALL_MONEY
            if getattr(st, "money", 0) < need:
                # 피드백(game2): 공도 돈도 없으면 도망만 반복 -> 쓰러뜨리고 지나간다 (FLAG_FOUGHT_* 가 켜짐)
                return None, None
            ran = self._run_from(foe)
            return (ran and f"No Poke Balls left for the legendary {name}, so RUN (it stays here and you can come back "
                            "with Poke Balls from the Mart): " + ran), None
        tries = self.__dict__.setdefault("_legend_status_tries", {})
        key = (foe.species_id, foe.max_hp)
        if not foe.status and tries.get(key, 0) < self.LEGEND_SLEEP_TRIES:
            for want in (LEGEND_SLEEP, LEGEND_PARA):
                slot = next((i for i, m in enumerate(moves) if m.id in want and m.pp > 0), None)
                if slot is not None:
                    tries[key] = tries.get(key, 0) + 1
                    what = "put it to sleep" if want is LEGEND_SLEEP else "paralyze it"
                    return None, (slot, f" ({what_is} {name}: {what} first, it is much easier to catch)")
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
                        return (f"{what_is} {name}: {mate.species} can {what} (much easier to catch), so it comes "
                                "in: " + self.do_switch(f"{mate.species} Lv{mate.level}")), None
        if foe.hp > foe.max_hp * 0.2:
            safe = [x for x in scores if moves[x[1]].pp > 0 and moves[x[1]].power and x[0] > 0
                    and 2 * self._max_damage(me, foe, moves[x[1]]) < foe.hp]   # 급소(2배)여도 안 쓰러짐
            if safe:
                best = max(safe)
                return None, (best[1], f" ({what_is} {name}: weakening it gently, even a critical hit cannot "
                                       "knock it out)")
        return (f"{what_is} {name} (HP {foe.hp}/{foe.max_hp}" + (f", {foe.status}" if foe.status else "")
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
        ball = self._safari_ball(st)
        if ball:
            return ball
        self._press_run()
        return ("Safari Zone battle (menu: BALL, BAIT, ROCK, RUN): RUN was chosen to save steps for the HMs. "
                "Press A to read the text.")

    SAFARI_THROWS = 20                   # 30개를 다 던지면 비전머신을 받기 전에 사파리에서 나가게 된다

    def _safari_ball(self, st) -> str:
        """피드백(3회차 game1): 3번도로에서 니드런을 못 잡고 지나갔다. 사파리존에도 나온다 (네 구역 모두 니드런 20%, 니드리노 10%).
        볼은 공짜이고 배틀 중에는 걸음 수가 줄지 않는다. 커서는 왼쪽 위가 BALL"""
        foe, thrown = getattr(st, "battle_enemy", None), self.__dict__.get("_safari_thrown", 0)
        if foe is None or not entry_plan.wants(st, foe.species_id) or thrown >= self.SAFARI_THROWS:
            return ""
        self._safari_thrown = thrown + 1
        self._battle_menu_reset()
        self.bridge.press("A", hold=6, wait=240)
        self._log_catch(foe, "SAFARI BALL thrown")
        for _ in range(14):                                  # 잡았으면 도감과 별명 질문 (B = 아니오)
            now = self.mem.state()
            if not now.in_battle:
                got = foe.species_id in {m.species_id for m in now.party}
                return f"Threw a SAFARI BALL: {foe.species} " + ("was CAUGHT!" if got else "is gone (it ran away).")
            if self._ctrl_screen(0) == "action":
                return f"Threw a SAFARI BALL: {foe.species} broke free. Use fight again to throw another."
            self.bridge.press("B", hold=6, wait=45)
        return f"Threw a SAFARI BALL at {foe.species}. Press B to read the text."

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

    def _ride_falls(self, d: str) -> bool:
        """폭포 옆 칸에서 폭포 쪽으로. 아래에서는 위를 보고 A -> 'Would you like to use WATERFALL?' YES -> 물줄기가 끝나는 곳까지
        올라가고 (pret EventScript_UseWaterfall), 위나 옆에서는 발을 들이면 저절로 떠내려간다. 자리가 바뀌었으면 True"""
        start = self._position()
        if d != "UP":
            for _ in range(2):                         # 처음 것은 방향만 돌 수 있다
                self.bridge.press(d, hold=8, wait=12)
                if self._settle(self._position()) != start:
                    return True
            return False
        # 이미 위를 보고 있을 때 UP 을 누르면 폭포에 발을 들였다가 아래를 보고 밀려 나온다
        if self._facing() != "UP":
            self.bridge.press("UP", hold=6, wait=12)
        for _ in range(14):
            self.bridge.press("A", hold=6, wait=60)
            if self._position() != start:
                break
        else:
            self.bridge.press("B", hold=6, wait=40)
            return False
        for _ in range(60):                            # 한 칸에 32 프레임씩 천천히: 다 오를 때까지 조작이 잠겨 있다
            if not self.mem.u8(self.FIELD_LOCKED):
                break
            self.bridge.wait(12)
        return True

    def _clear_tile(self, face: str) -> bool:
        """바라본 나무/바위를 풀베기/바위깨기로 치운다. pret field_move_scripts.inc: A -> 'Would you like to...?' YES (기본 커서)
        -> '... used ...!' -> 사라짐. 바위에서는 야생 포켓몬이 나올 수 있다"""
        from .pathing import STEP
        (_g, _n, x, y), (dx, dy) = self._position(), STEP[face]
        # 피드백 22:35 (game4): 챔피언로드 지하 1층에서 바위를 민 뒤 옆의 금 간 바위를 못 깨 2분 동안 길이 없었다. 걸음이 끝나는 순간의
        # 방향키는 무시되니 그쪽을 볼 때까지 누르고, 글이 보통 속도면 사라지기까지 10초를 넘는다 (질문 270 프레임, 대사 100, 연출 200)
        for _ in range(4):
            self.bridge.press(face, hold=6, wait=12)
            if self._facing() in ("", face):
                break
        for _ in range(16):
            self.bridge.press("A", hold=6, wait=70)
            if self._in_battle():
                return False
            self.mem.state()
            if (x + dx, y + dy) not in getattr(self.mem, "walls", ()):
                self.bridge.wait(30)
                return True
        self.bridge.press("B", hold=6, wait=40)
        return False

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
        (전멸 대사 동안 이 함수가 여러 번 불려도 한 번만 센다). 라이벌과 비주기에게 진 것도 맵 이름으로 남긴다"""
        import time
        from . import guide
        if time.time() - self.__dict__.get("_loss_at", 0) < 120:
            return
        self._loss_at = time.time()
        if not boss_battle(st):
            # 피드백 15:03 (에메랄드 game3): 유성폭포로 가다가 전멸했는데 어디서 누구에게 졌는지 보고서에 없었다
            kind = getattr(st, "battle_kind", "") or "battle"
            self._wipe_note = (f" | last wipe outside a boss battle: {st.map_name} at {getattr(st, 'play_time', '')} ({kind}): "
                               + " > ".join((self.__dict__.get("_gym_turns") or [])[-16:]))
            try:
                (self.workdir / "last_wipe.txt").write_text(self._wipe_note, encoding="utf-8")
            except Exception:
                pass
            return
        where = st.map_name.replace("_Gym_B1F", "_Gym_1F")
        guide.GYM_LOSSES[where] = guide.GYM_LOSSES.get(where, 0) + 1
        # 피드백 21:52 (game4): 종길의 제자에게 한 번 지고 사막까지 되돌아가 두 레벨을 더 올렸다 -> 제자에게 진 것은 따로 세고 기준을 안 올린다
        if R.name == "emerald" and in_gym(where) and (who := getattr(st, "foe_trainer", 0)) and not 265 <= who <= 272:
            key = where + entry_plan.PUPIL_LOSS
            guide.GYM_LOSSES[key] = guide.GYM_LOSSES.get(key, 0) + 1
        if R.name == "emerald" and in_league(where) and entry_plan.small() and not entry_plan.low(st, "league"):
            guide.GYM_LOSSES[entry_plan.TRAINED_LOSS] = guide.GYM_LOSSES.get(entry_plan.TRAINED_LOSS, 0) + 1
        try:
            turns = self.__dict__.get("_gym_turns") or []
            (self.workdir / "gym_last_loss.txt").write_text(
                f"{where}\nloss {guide.GYM_LOSSES[where]}: " + " > ".join(turns), encoding="utf-8")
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
            return self._read_loss(st)
        if st.in_battle and me and (me.hp == 0 or "double" in (getattr(st, "battle_kind", "") or "")):
            asked = self._asked_to_learn()          # 2:2 의 레벨업, 학습장치로 뒤에서 오른 포켓몬
            if asked:
                return "A Pokemon wants to learn a new move: " + self._answer_learn(*asked)
        if not (st.in_battle and foe and foe.hp == 0 and me and me.hp > 0):
            return None
        foe2 = getattr(st, "battle_enemy2", None)
        if "double" in (getattr(st, "battle_kind", "") or "") and foe2 is not None and foe2.hp > 0:
            return None             # 2:2: 상대 오른쪽이 아직 싸운다 (B 는 우리 선택을 취소)
        # 피드백(game2 STUCK, 챔피언로드 1F): '상대 쓰러짐 -> B/A 로 대사 넘기기' 를 6번 넘게 해도 그대로.
        # 배틀 컨트롤러가 행동/기술/파티 메뉴를 기다리면 대사가 아니다 (상대 HP 0 이 남은 칸) -> 평소처럼 싸우게 둔다
        return None if self._menu_waits(st) else self._read_out(st)

    def _menu_waits(self, st) -> bool:
        """배틀이 우리의 선택 (행동, 기술, 대상, 파티, 가방) 을 기다리는지. 2:2 면 오른쪽 포켓몬의 메뉴도"""
        double = "double" in (getattr(st, "battle_kind", "") or "")
        return any(self._ctrl_screen(b) not in ("busy", None) for b in ((0, 2) if double else (0,)))

    READ_LOOKS, READ_STILL = 120, 40       # 한 번 볼 때 24프레임. 그대로면 열 번마다 A 를 한 번, 마흔 번이면 그만둔다

    def _read_out(self, st) -> str:
        """상대가 쓰러진 뒤의 글을 그 자리에서 끝까지 읽는다: 경험치, 레벨업, 기술 배우기, 진화, '포켓몬을 바꾸겠습니까?' (B = NO).
        예전에는 B 를 세 번 누르고 돌아와서, 글만 넘기는 데 AI 를 몇 번씩 불렀다 (행동 열 번 중 세 번). 다음 상대가 나오거나,
        배틀이 끝나거나, 메뉴가 열리면 멈춘다. 우리 포켓몬도 쓰러졌으면 바로 멈춘다: 야생 배틀의 '다음 포켓몬을 내보내겠습니까?' 에서
        B 는 도망이다"""
        self._witness(st)
        # 피드백(game2): 새 상대 첫 턴에 'EMBER did not work last time (maybe DISABLED)' 로 SCRATCH. 지난 상대와 비교했음 ->
        # 상대가 쓰러지면 지난 fight 기억을 지운다
        self._fight_sig = self._fight_slot = self._fight_ban = None
        down, before, said = st.battle_enemy.species, list(st.party), []
        seen, still, end, asked_change, swap, evolved = None, 0, "", False, None, 0
        for _ in range(self.READ_LOOKS):
            me, foes = st.battle_player, [f for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)) if f and f.hp > 0]
            asked = self._asked_to_learn() if len(said) < 6 else None
            if asked:
                said.append(self._answer_learn(*asked))
                st = self._glimpse()
                continue
            if self._finish_evolution():
                st, evolved = self._glimpse(), evolved + 1
                if evolved < 6:                 # 여섯 마리가 다 진화해도 이만큼. 끝나지 않으면 돌아가서 막힘으로 알린다
                    continue
                end = "An evolution is still on the screen."
                break
            if not st.in_battle:
                end = "The battle is over."
            elif foes:
                end = "Next foe: " + " and ".join(f"{f.species} Lv{f.level} HP {f.hp}/{f.max_hp}" for f in foes) + "."
            elif me is None or me.hp == 0:
                end = ("Your Pokemon fainted too: send out the next one." if any(m.hp > 0 for m in st.party)
                       else self._read_loss(st))
            elif self._menu_waits(st):
                end = "The battle menu is open."
            if end:
                break
            if not asked_change and self._script_at() == self.ASK_CHANGE:
                asked_change = True
                swap = self._change_for_free(st)
                if swap:
                    st = self._glimpse()
                    continue
            now = (self._script_at(), self._ctrl_screen(0), [(m.species_id, m.level) for m in st.party])
            still, seen = still + 1 if now == seen else 0, now
            if still >= self.READ_STILL:
                break
            if still % 10 == 9:                      # B 로 안 넘어가는 글
                self.bridge.press("A", hold=6, wait=18)
                st = self._glimpse()
            else:
                st = self._skim()
        if swap:
            mon, foe, why = swap
            me = st.battle_player
            if me and (me.species_id, me.level) == (mon.species_id, mon.level):
                if why == "free":        # 경험치를 나누러 나온 포켓몬은 센 포켓몬과 다시 바꿀 수 있어야 한다
                    self._switch_lock = (mon.species_id, mon.level, foe.species_id, foe.max_hp)
                    self.__dict__.setdefault("_matchup_swaps", set()).add((foe.species_id, foe.level, foe.max_hp))
                else:                    # 똑같은 상대가 이어서 나와도 (같은 종류, 레벨, HP) '이미 바꿨다' 로 갇히지 않게
                    self.__dict__.setdefault("_matchup_swaps", set()).discard((foe.species_id, foe.level, foe.max_hp))
                self._count_switch(why, f"{mon.species.title()}{mon.level} vs {foe.species.title()}{foe.level}")
                said.append(f"{mon.species} came in for free, before {foe.species} was sent out"
                            + (", to share the EXP." if why == "share" else "."))
            else:
                self._count_switch(f"{why} failed", f"{mon.species.title()}{mon.level} vs {foe.species.title()}{foe.level}")
        # 피드백 16:01 (game3): 성호와 함께 싸운 배틀이 끝나 빌린 포켓몬이 빠지자 'SWAMPERT evolved into AGGRON!' 따위가 다섯 줄 나왔다
        # -> 같은 칸에 같은 포켓몬이 있을 때만
        grew = [f"{b.species} grew to Lv{b.level}." if b.species_id == a.species_id else f"{a.species} evolved into {b.species}!"
                for a, b in zip(before, st.party) if (b.species_id, b.level) != (a.species_id, a.level) and a.uid == b.uid]
        if not end:         # 여섯 번 이어지면 막힘으로 신고된다: 어디서 멈췄는지 보이게
            end = f"The text after it did not end [screen {self._ctrl_screen(0)}, script {self._script_at():08X}]."
        return " ".join([f"{down} fainted.", *said, *grew, end])

    LOSS_LOOKS = 240         # 한 번 볼 때 24프레임: 진 글, 센터로 옮겨지는 글, 간호사의 회복까지 길어도 게임 시간 1분 반

    def _read_loss(self, st) -> str:
        """파티가 전멸한 뒤의 글을, 포켓몬센터에서 회복이 끝나 다시 걸을 수 있을 때까지 읽는다. 피드백(game3 STUCK, 목호전 뒤):
        A 를 세 번 누르고 돌아와서, 글을 넘기는 데만 AI 를 여섯 번 부르고 막힘으로 신고됐다.
        B 로 넘긴다: 회복이 끝난 자리는 간호사 앞이라 A 는 또 말을 건다 (pret EventScript_AfterWhiteOutHeal)"""
        self._witness(st)
        self._record_gym_loss(st)
        self._wiped = st            # 돌아갈 때는 이미 회복된 뒤라, 전멸한 순간을 after_action 에 넘긴다
        free = 0
        for _ in range(self.LOSS_LOOKS):
            st = self._skim()
            # 맵을 새로 읽는 몇 프레임 동안에도 잠금이 풀려 보인다 (pret CB2_WhiteOut) -> 세 번 이어서 풀려 있어야 끝
            up = not st.in_battle and any(m.hp > 0 for m in st.party) and not self.mem.u8(self.FIELD_LOCKED)
            free = free + 1 if up else 0
            if free >= 3:
                return (f"All your Pokemon fainted, so this battle is lost. Read the text to its end: you are now at "
                        f"{st.map_name} and your team is healed.")
        return ("All your Pokemon fainted, so this battle is lost. The text after it did not end "
                f"[screen {self._ctrl_screen(0)}, script {self._script_at():08X}].")

    # 피드백(에메랄드 game3, 철구): 늪짱이 25/67 (37%) 이 35% 에 안 걸려 고급상처약 4개를 남기고 졌다 -> 관장전은 반에서.
    # 모의전 승률 (철구 Lv21 / 암페어 영치코 Lv28): 35% 에서 79 / 76, 50% 에서 87 / 83, 60% 에서 70 / 81
    BOSS_HEAL_AT = 0.5
    BATTLE_HEAL_AT, BATTLE_HEAL_MAX = 0.35, 8      # 피드백(3회차 game4): 독수전에서 8개를 사 가서 6개만 쓰고 짐

    def _next_hit_kills(self, st) -> bool:
        """피드백(game2, 이슬): 리자드 HP 32/83 (39%) 이라 35% 기준에 안 걸려 공격 -> 물의파동 (최대 36) 에 쓰러짐, 상처약은 남음.
        상대의 가장 센 기술 한 번에 쓰러지고, 우리가 이번 턴에 끝내지 못하고, 회복하면 버틸 수 있을 때 참"""
        try:
            from .advisor import HEAL_HP, bag_count, damage
            me, foe = st.battle_player, st.battle_enemy
            hits = [d for d in (damage(foe, me, mv) for mv in foe.moves if mv.power) if d]
            worst = max((d[1] for d in hits), default=0)
            # 피드백(game3): 상대 VENUSAUR 6/121 인데 BLASTOISE 40/140 은 잠들어 못 끝내고 쓰러짐 -> 자는 동안은 회복이 먼저
            if not worst or worst < me.hp or me.hp >= me.max_hp * 0.6:
                return False
            mine = [d for d in (damage(me, foe, mv) for mv in me.moves if mv.power and mv.pp > 0) if d]
            if not has_status(me, "SLP", "FRZ") and any(d[0] >= foe.hp and d[2] >= 0.9 for d in mine):
                return False
            pots = [HEAL_HP[n] for n, q in st.bag.get("Items", []) if n in HEAL_HP and q]
            return bool(pots) and min(me.max_hp, me.hp + max(pots)) > worst
        except Exception:
            return False

    @staticmethod
    def _best_here(st) -> bool:
        """피드백(에메랄드 game3/4, 110번도로 라이벌): 나무돌이에게 유리한 가보리 Lv18 은 17/49 에서도 약을 못 받고 쓰러졌고, 4배로 맞는
        늪짱이 Lv21 이 '가장 센 포켓몬' 이라 약을 다 썼다 -> 센 상대 앞에서 다 채운 이 포켓몬이 더 높은 레벨의 누구보다 잘 싸우면 쓴다"""
        from .advisor import exchange
        me, foe = st.battle_player, st.battle_enemy
        if R.name != "emerald" or not boss_battle(st) or not (mine := exchange(me, foe)):
            return False
        rest = [exchange(m, foe) for m in st.party if m.hp > 0 and m.level > me.level]
        return None not in rest and all(mine[1] * me.max_hp / me.hp / mine[0] > live / kill for kill, live in rest)

    @staticmethod
    def _potion_wasted(st) -> bool:
        """피드백 15:59 (game3, 119번도로 로젤리아): 한 대에 37 씩 맞고 우리는 거의 못 때리는데 고급상처약을 세 개 쓰고도 졌다 ->
        약 하나가 상대의 한 대를 겨우 메우고 그걸로도 못 이기면, 보통 트레이너 앞에서는 쓰지 않는다"""
        from .advisor import HEAL_HP, exchange
        me, foe = st.battle_player, st.battle_enemy
        if R.name != "emerald" or not (ex := exchange(me, foe)):
            return False
        heal = min(max((HEAL_HP[n] for n, q in st.bag.get("Items", []) if n in HEAL_HP and q), default=0), me.max_hp - me.hp)
        hit = me.hp / ex[1]
        if boss_battle(st):
            # 피드백 16:49 (game3, 119번도로 라이벌): 한 대에 98 씩 맞는 대짱이를 38 -> 88 로 고치고 다음 대에 쓰러졌고, 나무돌이 HP 3 을 남기고 졌다
            return me.hp + heal <= hit
        return hit >= heal * 0.6 and ex[0] > (me.hp + heal) / hit

    def _battle_heal(self, st) -> str:
        """피드백(4게임 모두): 독수전에서 VENUSAUR 가 HP 20/154 인데 'fight CUT' 만 하다 쓰러짐 (회복약은 heal 도구로만 씀).
        트레이너 배틀에서 가장 센 포켓몬의 HP 가 35% 아래이고 상대가 곧 쓰러질 상태가 아니면 회복약을 먼저 쓴다
        (한 번 길을 걷기 전까지 6번까지: 끝없이 회복만 하지 않게)"""
        from .advisor import CURES, HEAL_HP, bag_count
        me, foe = st.battle_player, st.battle_enemy
        legend = foe is not None and (foe.species_id in LEGEND_FLAGS
                                      or foe.species_id == entry_plan.SNORLAX and self._want_catch(st))
        if not me or not foe or not ("trainer" in (st.battle_kind or "") or legend) or not me.max_hp or me.hp == 0 or self._saving(st):
            return ""
        # 피드백(3회차 game4, 챔피언로드): 마비된 BLASTOISE 가 턴을 계속 쉬며 MAROWAK 에게 72 -> 7
        fixes = CURES.get((me.status or "")[:3], ()) if has_status(me, "PAR", "SLP", "FRZ") else ()
        sick = bool(fixes and bag_count(st, fixes) and foe.hp > foe.max_hp * 0.25)
        at = self.BOSS_HEAL_AT if R.name == "emerald" and boss_battle(st) else self.BATTLE_HEAL_AT
        if not sick and not self._next_hit_kills(st) and (me.hp >= me.max_hp * at or foe.hp <= foe.max_hp * 0.25):
            return ""
        # 피드백(game3, 실프 라이벌): BLASTOISE 가 쓰러진 뒤 GLOOM/GOLBAT 이 '가장 센 포켓몬' 이 아니라서 고급상처약 3개를
        # 남기고, 상대 마지막 GROWLITHE 39/87 앞에서 짐 -> 살아 있는 포켓몬 중에서 가장 세면 쓴다
        # 피드백 14:26 (game1, 풍과 란): 뒤에 나무킹 Lv46 이 있어 앞의 하리뭉과 보스로라는 약 8개를 하나도 못 받고 쓰러졌다.
        # 2:2 관장전은 키우는 셋이 모두 버텨야 이긴다 (모의전: 약 없이 72%, 4개면 85%)
        # 1:1 관장과 사천왕도 셋이 함께 버텨야 이긴다 (모의전은 누구에게나, 가진 만큼 약을 썼다. 아단: 8개까지 35%, 16개까지 94%)
        three = R.name == "emerald" and entry_plan.small() and boss_battle(st)
        pair = "partner" in (st.battle_kind or "") or three and entry_plan.line_of(me.species_id) in entry_plan.WANT
        if me.level < max((m.level for m in st.party if m.hp > 0), default=0) and not pair and not self._best_here(st) or not (
                sick or any(n in HEAL_HP and q for n, q in st.bag.get("Items", []))):      # 열매 주머니의 ORAN BERRY 는 못 꺼낸다
            return ""
        if self.__dict__.pop("_skip_battle_heal", False) or not sick and self._potion_wasted(st):
            return ""
        # 피드백(3회차 game4): 꼬렛은 기절, 어니부기 공격기 PP 0 이라 TAIL WHIP 만 쓰면서 상처약까지 써 질 싸움이 길어졌다
        # (PP 가 전부 0 이면 STRUGGLE 로 때릴 수 있으니 그때는 회복한다)
        live = [mv for mv in me.moves if mv.pp > 0]
        if live and not any(mv.power or plain(mv.name) in ("LEECHSEED", "POISONPOWDER", "TOXIC") for mv in live):
            return ""
        if foe and (foe.species_id, foe.max_hp) in self.__dict__.get("_bag_failed", set()):
            return ""             # 이 상대 앞에서 가방이 두 번 안 열림 -> 이 상대와는 그냥 싸운다
        used = getattr(self, "_battle_heals", 0)
        if used >= (self.LEAGUE_HEALS if three else self.BATTLE_HEAL_MAX):
            return ""
        self._battle_heals = used + 1
        why = f"has a status problem ({me.status})" if sick else f"HP is low ({me.hp}/{me.max_hp})"
        return f"Your {me.species} {why}, so {'its cure' if sick else 'a potion'} was used first: " + self.do_heal("BEST")

    def do_run(self) -> str:
        st = self._settled()        # '야생의 ... 나타났다!' 가 끝나고 메뉴가 떠야 RUN 이 눌린다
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
        if foe is not None and foe.species_id == 143:
            # 피드백(game2): 12번도로 잠만보 (피리로 깨운 특별 야생 배틀) 에서 run_away 100번 넘게 반복, 배틀이 안 끝남.
            # 공략대로 싸운다 (잠만보 Lv30, 우리 대표는 40 중반)
            return "Not running: fight the SNORLAX (it blocks the road until the battle ends). " + self.do_fight("BEST")
        ran = self._run_from(foe)
        if ran:
            return ran
        return ("RUN cannot end this battle, so fighting instead. "
                + self.do_fight("BEST"))

    def _run_from(self, foe) -> str | None:
        """도망을 고른다. 같은 상대 (HP 도 그대로) 에게 이미 3번 골랐는데 배틀이 그대로면 None: 도망이 안 되는 배틀로 보고
        싸운다. do_fight 쪽 (전설의 새) 에서는 do_run 말고 이걸 부른다 (서로 부르며 끝없이 돌았음: RecursionError)"""
        if foe and self._trapped(self.mem.state()):
            return None
        key = (foe.species_id, foe.level, foe.max_hp, foe.hp) if foe else None
        runs = getattr(self, "_run_tries", {}).get(key, 0) if key == getattr(self, "_run_key", None) else 0
        self._run_key, self._run_tries = key, {key: runs + 1}
        if runs >= 3:
            self._run_stuck = key and key[:3]        # 때려서 HP 가 바뀌어도 이 상대에게는 다시 도망을 고르지 않는다
        if runs >= 3 or key and self.__dict__.get("_run_stuck") == key[:3]:
            return None
        self._press_run()
        return "RUN chosen. Press A to read the text."

    # ---- 가방/교체/기술/상점 (사용자 요청: 작은 모델이 메뉴 커서를 못 맞추니 버튼 순서를 코드가 정한다) ----------
    # FRLG 가방 주머니 순서: Items, Key Items, Poke Balls (pret item_menu.c). 주머니는 끝에서 돌지 않으므로
    # LEFT 를 여러 번 누르면 어디서 시작하든 Items 로 간다. 목록도 UP 을 많이 누르면 맨 위.
    BAG_POCKET_INDEX = R.BAG_POCKET_INDEX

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
