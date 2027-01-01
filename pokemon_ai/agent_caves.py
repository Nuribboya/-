"""Agent 의 맵마다 먼저 할 일: 챔피언로드/쌍둥이섬 바위 퍼즐, 풀숲 훈련, 엔트리 포켓몬 찾기 (agent_walk.py 에서 나눔)."""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403


class CavesMixin:

    # 이 맵에서는 모델이 고른 go_to/walk 보다 먼저 할 일이 있다 (할 일이 없으면 '' 을 돌려줘 보통대로 간다)
    MAP_JOBS = {"SeafoamIslands_B3F": "_seafoam_job", "Route23": "_route23_job", "Route6": "_route6_job",
                "Route25": "_route25_job", "Route11": "_route11_job", "Route15": "_route15_job"}

    def _victory_road_hook(self) -> str:
        """지금 맵에서 먼저 할 일 (바위 퍼즐, 풀숲 훈련, 엔트리 포켓몬 찾기) 을 하고 그 결과. 없으면 '' """
        try:
            st = self.mem.state()
            here = st.map_name
            if st.in_battle:
                return ""
            if entry_plan.WANT and here in entry_plan.SPOTS and here not in ("Route6", "Route23"):
                out = self._hunt_job(st)
                if out:                       # 찾을 것이 없는 단계면 아래의 원래 할 일 (11번도로의 이슬전 훈련) 로
                    return out
            if out := self._cooltrainers(st) or self._drill_job(st):
                return out
            if here in self.MAP_JOBS:
                return getattr(self, self.MAP_JOBS[here])(st)
            return self._cave_job(st) if kanto_road(here) else ""
        except Exception as e:  # 바위 밀기가 실패해도 보통 go_to/walk 는 된다
            self._guided_dbg = f"victory road error {type(e).__name__}: {e}"[:80]
            return ""

    @staticmethod
    def _stage_key(st) -> str:
        """공략의 지금 단계 이름 (다 끝났으면 '')"""
        from .guide import current
        return getattr(current(st)[1], "key", "")

    def _seafoam_job(self, st) -> str:
        if self._stage_key(st) == "articuno" and not (st.puzzle or {}).get("b3f_done"):
            return self._seafoam_b3f()
        return ""

    def _route23_job(self, st) -> str:
        return self._route23_train(st) if self._stage_key(st) == "league" else ""

    def _route6_job(self, st) -> str:
        from .guide import ROUTE6_GRASS, _badly_hurt, cut_catch_hp_ok, misty_grind, need_cut_catch
        key = self._stage_key(st)
        if key == "misty" and misty_grind(st) and not _badly_hurt(st):
            lead = (self._ensure_trainee_lead(strongest=True) or "").strip()
            out = self._grass_train(st, ROUTE6_GRASS, "Route 6", lambda s: not misty_grind(s) or _badly_hurt(s),
                                    lambda s: f"until your strongest Pokemon is Lv{misty_grind(s) or 'ready'}",
                                    trainee=False)
            return f"{lead} {out}".strip() if out else ""
        # 피드백(game3 STUCK): 주뱃 기절 = 2마리 중 1마리 -> _badly_hurt 가 참이라 또 안 걸음. 야생은 Lv10~16 이라
        # 가장 센 포켓몬 (어니부기 Lv31) HP 만 본다 (공략과 같은 기준)
        self._guided_dbg = f"route6 hook stage={key or None} need={need_cut_catch(st)} hp_ok={cut_catch_hp_ok(st)}"
        if key == "surge" and need_cut_catch(st) and cut_catch_hp_ok(st):
            return self._grass_train(st, ROUTE6_GRASS, "Route 6", lambda s: not need_cut_catch(s),
                                     lambda s: "looking for an ODDISH or MEOWTH to learn CUT: use catch on one, "
                                               "fight anything else", trainee=False)
        return ""

    def _drill_job(self, st) -> str:
        """훈련 한 바퀴. 뻔한 야생 배틀은 모델에게 턴마다 묻지 않고 이어서 하고, 이기면 한 바퀴 더 (두 판까지).
        피드백 13:19: 배틀 한 번에 게임 시간 2분 40초, 그중 절반 가까이가 답을 기다리는 시간이었다"""
        out = self._drill_lap(st)
        for i in range(2):
            if not entry_plan.small() or "wild Pokemon appeared" not in out[-90:]:
                break
            fought = self._drill_battle()
            if fought:
                out = out.removesuffix(" fight it, then go_to again.") + fought
            st = self.mem.state()
            if i or st.in_battle or not fought:
                break
            self.bridge.wait(60)
            self._finish_evolution()                    # 배틀 바로 뒤에 시작하는 진화를 걷기로 건드리지 않는다
            st = self.mem.state()
            again = self._drill_lap(st)
            if not again:
                break
            out += " " + again
        return out

    def _drill_battle(self) -> str:
        """훈련 배틀을 끝까지 (여섯 턴까지). 야생이 아니거나, 앞의 포켓몬이 절반 아래거나, 바뀌었으면 모델에게 돌려준다"""
        said, first = [], None
        for _ in range(6):
            st = self.mem.state()
            if not st.in_battle:
                break
            me = st.battle_player
            if "wild" not in (st.battle_kind or "") or not me or me.hp < me.max_hp * 0.5 or first not in (None, me.species_id):
                break
            first = me.species_id
            said.append(self.do_fight("BEST"))
        return " " + " ".join(said) if said else ""

    def _drill_lap(self, st) -> str:
        """관장 전 훈련 (entry_plan.DRILLS). 피드백(에메랄드 game2): 아차모 Lv13 으로 바로 원규에게 가고 있었다"""
        from .guide import _hurt
        from .story_emerald import cross_again
        from .trainers_emerald import trip
        stage = self._stage_key(st)
        spot = entry_plan.drill(st, stage)
        if not spot or st.map_name != spot[0] or _hurt(st) or stage == "league" and not (getattr(st, "story", None) or {}).get("league_seen"):
            return ""
        if stage == "league" and cross_again(st):
            return ""                                       # 남쪽 길의 트레이너들이 먼저다
        if to := trip(st, stage):
            if stage != "rival110" or self.__dict__.get("_to_beach"):
                return ""                                   # 다른 길의 트레이너들이 먼저다
            self._to_beach = True                           # 북쪽으로 가라고 해도 라이벌이 아니라 해변으로 (다시 여기로 들어오지 않게 표시)
            try:
                return f"(train against the trainers on {to} first) " + self.do_go_to("SlateportCity")
            finally:
                self._to_beach = False
        out = self._grass_train(st, spot[1], spot[0], lambda s: not entry_plan.drill(s, stage),
                                lambda s: f"until {entry_plan.low_text(s, stage)}" if entry_plan.low(s, stage) else "done")
        # 풀숲에 못 닿아도 센다: 끝없이 돌아오지 않게. 배틀이 없던 바퀴는 세 번에 한 번만
        # (피드백 12:49 game1: 트레이너에게 막혀 제자리에 있던 27바퀴가 다 훈련으로 세어졌다)
        self._dry_laps = 0 if "wild Pokemon appeared" in out else getattr(self, "_dry_laps", 0) + 1
        if not self._dry_laps or self._dry_laps % 3 == 1:
            entry_plan.hunted(self.workdir, f"drill {stage}")
        return out

    def _hunt_job(self, st) -> str:
        """추천 엔트리의 포켓몬이 나오는 풀숲 (entry_plan.SPOTS)"""
        here = st.map_name
        _fams, stages, grass, _tries = entry_plan.SPOTS[here]
        stage = self._stage_key(st)
        if here == entry_plan.DRILL and stage == "erika" and not entry_plan.hunting(st) and entry_plan.drilling(st):
            out = self._grass_train(st, grass, here, lambda s: s.map_name != here or not entry_plan.drilling(s),
                                    lambda s: f"until {entry_plan.low_text(s, 'erika')}" if entry_plan.low(s, "erika") else "done")
            entry_plan.hunted(self.workdir, "drill")       # 풀숲에 못 닿아도 센다: 끝없이 돌아오지 않게
            return out
        if stage not in stages or not entry_plan.hunting(st):
            return ""
        # 피드백(3회차 game4): 볼이 두 번 안 나간 디그다와 레벨, HP 가 같은 다른 디그다를 잡지 않고 쓰러뜨렸다
        self._catch_fails = {}
        out = self._grass_train(st, grass, here, lambda s: s.map_name != here or not entry_plan.hunting(s),
                                entry_plan.hunt_note, trainee=False)
        if out:
            entry_plan.hunted(self.workdir, here)
        return out

    def _route25_job(self, st) -> str:
        from .guide import ROUTE25_GRASS, _hurt, gym_train_level, route25_next_trainer
        want = lambda s: gym_train_level(s, "CeruleanCity_Gym")
        if self._stage_key(st) != "misty" or not want(st) or _hurt(st) or route25_next_trainer(st):
            return ""
        return self._grass_train(st, ROUTE25_GRASS, "Route 25", lambda s: not want(s) or _hurt(s),
                                 lambda s: f"until your strongest Pokemon is Lv{want(s) or 'ready'}")

    def _route11_job(self, st) -> str:
        from .guide import _badly_hurt
        return self._route11_train(st) if self._stage_key(st) in ("misty", "surge") and not _badly_hurt(st) else ""

    def _route15_job(self, st) -> str:
        from .guide import ROUTE15_SKIP, _badly_hurt, route15_left
        if self._stage_key(st) != "koga" or st.x < 16 or _badly_hurt(st):
            return ""
        return self._trainer_walk(st, route15_left(st), ROUTE15_SKIP, "Earning money and EXP on Route 15")

    def _cooltrainers(self, st) -> str:
        """에메랄드 챔피언로드: 출구나 훈련 줄보다 아직 안 이긴 가까운 트레이너부터"""
        from . import trainers_emerald as T
        from .guide import _hurt
        from .story_emerald import cave_line
        if st.map_name in T.ROADS and (stage := self._stage_key(st)) in T.BY_STAGE:
            return self._road_trainers(st, stage)
        if not (st.puzzle or {}).get("trainers") or self._stage_key(st) != "league" or _hurt(st) or not T.fit(st) or cave_line(st):
            return ""
        left = T.next_one(st, getattr(self.mem, "reach", None) or {})
        return self._trainer_walk(st, left, T.SKIP, "Earning money and EXP for the Elite Four", T.BESIDE)

    def _road_trainers(self, st, stage: str) -> str:
        """풍과 란 전 훈련 (라이벌 전에는 109번도로): 121번도로와 그 둘레 길 (T.TRIPS) 의 트레이너부터. 그 길에서 더 만날 사람이 없으면 다 돈 것으로 적는다"""
        from . import trainers_emerald as T
        from .guide import _hurt
        reach = getattr(self.mem, "reach", None) or {}
        if st.in_battle or _hurt(st) or not entry_plan.drill(st, stage) or not T.fit(st) or not reach:
            return ""
        if left := T.nearest(st, reach):
            return self._trainer_walk(st, left, T.SKIP, f"Training against trainers before {T.WHO[stage]}")
        # 피드백 03:18 (game2): 125번수로에 여덟 명이 있는데 거치지 않고 127번수로에 가 있었다 -> 맵에 막 들어와 길 정보가 옛것일 때 '다 돌았다' 고
        # 적지 않게, 그 자리에서 다시 보고 세 번째에도 없을 때만 적는다
        none = self.__dict__.setdefault("_road_none", {})
        if st.map_name in T.BY_STAGE[stage] and not entry_plan.HUNTS.get(T.note(st.map_name)):
            none[st.map_name] = none.get(st.map_name, 0) + 1
            if none[st.map_name] < 3:
                self.bridge.wait(30)
                return "Looked around for more trainers on this road. go_to again."
            entry_plan.hunted(self.workdir, T.note(st.map_name))
        return ""

    def _cave_job(self, st) -> str:
        from .guide import prep_ready
        if self._stage_key(st) != "league":
            return ""
        if st.map_name == "VictoryRoad_1F" and not prep_ready(st) and not (st.puzzle or {}).get("vr1"):
            # 사용자 요청: 챔피언로드 전에 키운다 -> 입구로 나가 23번도로 풀숲에서
            return "(train before Victory Road) " + self.do_go_to("Route23")
        return self._victory_road(st)

    def _route11_train(self, st) -> str:
        """이슬 (또는 마티스) 에게 진 팀: 11번도로에서 안 이긴 가장 가까운 트레이너에게 걸어가 말을 건다. 사람은 화면 근처에 있어야
        목록에 나오므로 옆 칸까지 먼저 걷는다. 3번 가도 배틀이 안 되면 그 트레이너는 건너뛴다"""
        from .guide import ROUTE11_SKIP, route11_left
        return self._trainer_walk(st, route11_left(st), ROUTE11_SKIP, "Training on Route 11 before the gym")

    def _trainer_walk(self, st, left: list, skip: set, what: str, beside: dict | None = None) -> str:
        """left 의 트레이너 중 가장 가까운 쪽으로. beside: 트레이너마다 말을 걸 수 있는 옆 칸 (없으면 상하좌우)"""
        reach = getattr(self.mem, "reach", None) or {}
        best = None
        for x, y in left:
            for spot in (beside or {}).get((x, y)) or ((x, y + 1), (x - 1, y), (x + 1, y), (x, y - 1)):
                path = [] if spot == (st.x, st.y) else reach.get(spot)
                if path is not None and (best is None or len(path) < len(best[1])):
                    best = ((x, y), path)
        if best is None:
            return ""
        (x, y), path = best
        lead = (self._ensure_trainee_lead() or "").strip()
        label = f"{what} (trainer at x={x}, y={y})" + (f" {lead}" if lead else "")
        why = self._walk_path(path) if path else ""
        if self.mem.state().in_battle:
            return f"{label}: a battle started, fight it."
        # 가는 길 풀숲에서 야생을 만난 것은 세지 않는다
        tries = self.__dict__.setdefault("_r11_tries", {})
        tries[(x, y)] = tries.get((x, y), 0) + 1
        if tries[(x, y)] >= 3:
            skip.add((x, y))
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
        note = note or _prep_note
        # 피드백(game3 STUCK, 6번도로): 포획하러 왔는데 키울 포켓몬 (주뱃) 이 기절해 있어 아무것도 안 함 -> 벽에 RIGHT 만 38번
        if done(st) or (trainee and self._trainee_down(st)):
            return ""
        reach = getattr(self.mem, "reach", None) or {}
        row = st.y if (st.x, st.y) in grass else next((g[1] for g in grass if g in reach), None)
        grass = [g for g in grass if g[1] == row] or grass         # 줄이 여럿이면 지금 닿는 한 줄만
        xs = [x for x, _ in grass]
        turf = "wild Pokemon's cave" if st.map_name.startswith(("MagmaHideout", "SkyPillar", "VictoryRoad")) else "tall grass"
        try:
            lead = self._ensure_trainee_lead() if trainee else ""
        except Exception:
            lead = ""
        log = [lead.strip()] if lead else []
        if (st.x, st.y) not in grass:
            reach = getattr(self.mem, "reach", None) or {}
            path = next((reach[g] for g in grass if g in reach), None)
            if path is None:
                return ""                     # 물 건너 남쪽: 공략대로 go_to (파도타기) 하면 입구 쪽 땅에 닿는다
            why = self._walk_path(path)
            # 피드백 15:03 (game4): 117번도로에서 같은 줄을 뛰어다니는 트레이너와 부딪혀 멈출 때마다 AI 를 다시 불렀다
            # -> 비켜날 틈을 주고, 지금 자리에서 다시 찾은 길로 두 번까지 이어 걷는다
            for _ in range(2):
                if "blocked" not in why:
                    break
                self.bridge.wait(40)
                now = self.mem.state()
                reach = getattr(self.mem, "reach", None) or {}
                path = [] if (now.x, now.y) in grass else next((reach[g] for g in grass if g in reach), None)
                if now.in_battle or path is None:
                    break
                why = self._walk_path(path)
            if why:
                return f"Training on {label}: walking to the {turf} stopped ({why})."
            log.append(f"walked to the {turf}")
        d, stops = "RIGHT", 0
        for i in range(8):
            st = self.mem.state()
            if st.in_battle:
                return (f"Training on {label} ({note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if (st.x, st.y) not in grass:
                break
            if st.x >= max(xs) or st.x <= min(xs):
                d = "RIGHT" if st.x < max(xs) else "LEFT"
            if stops:
                # 피드백 12:39 (game1): 121번도로의 트레이너가 옆 칸까지 걸어와 싸운 뒤 그대로 서 있어 LEFT 5 만 24번 밀었다
                # -> 막히면 반대로, 양쪽이 다 막혔으면 위아래로 비켜난다 (다음 go_to 가 트인 쪽 풀숲으로 간다)
                d = {"RIGHT": "LEFT", "LEFT": "RIGHT"}[d] if stops == 1 else "DOWN" if stops == 2 else "UP"
            n = {"RIGHT": max(xs) - st.x, "LEFT": st.x - min(xs)}.get(d, 1)
            x, y = st.x, st.y
            if n > 0:
                self.do_walk(d, n)
                log.append(f"{d} {n}")
            now = self.mem.state()
            moved = (now.x, now.y) != (x, y)
            stops = 0 if moved else stops + 1
            if moved and n > abs(now.x - x) + abs(now.y - y) and not now.in_battle:
                d = {"RIGHT": "LEFT", "LEFT": "RIGHT"}.get(d, d)        # 가다가 막혔다: 여기서 돌아선다
            if stops > 3:
                break
        return f"Training on {label} ({note(self.mem.state())}): {', '.join(log)} in the {turf}."

    def _league_trainee(self, st):
        """사천왕 준비 중 키울 포켓몬 (칸, 포켓몬): Lv50 아래에서 가장 높은 (데미지 기술 있는) 포켓몬. 기절해도 포함.
        추천 엔트리를 모으는 판은 모두 Lv45 까지라 가장 낮은 쪽부터, 싸울 수 있는 포켓몬이 남아 있으면 그중에서"""
        if entry_plan.WANT:
            from .guide import to_train
            low = to_train(st)
            low = [im for im in low if im[1].hp >= im[1].max_hp * 0.3] or low
            return min(low, key=lambda im: im[1].level, default=None)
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
        from .guide import _badly_hurt, _prep_note, _train_note
        note = _train_note if entry_plan.WANT else _prep_note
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
                return (f"Training in Victory Road 2F ({note(st)}): {', '.join(log)}. A wild Pokemon appeared: "
                        "fight it, then go_to again.")
            if st.y not in rows or not lo - 1 <= st.x <= hi + 1:
                break
            d, n = ("LEFT", st.x - lo) if st.x > (lo + hi) // 2 else ("RIGHT", hi - st.x)
            if n <= 0:
                d, n = ("LEFT", 1) if d == "RIGHT" else ("RIGHT", 1)
            self.do_walk(d, n)
            log.append(f"{d} {n}")
        return f"Training in Victory Road 2F ({note(self.mem.state())}): {', '.join(log)} in the cave."

    def _walk_path(self, path) -> str:
        """reach 경로(방향 목록)를 같은 방향끼리 묶어 걷는다. 다 걸으면 '', 막히면 그 이유"""
        i = 0
        while i < len(path):
            n = 1
            while i + n < len(path) and path[i + n] == path[i]:
                n += 1
            if path[i].startswith("SURF_"):                 # 피드백 16:49 (game3 CRASH): 'SURF_UP' 을 버튼으로 눌렀다
                self._start_surf(path[i][5:])
                if not getattr(self.mem, "surfing", False):
                    return "could not start SURF"
                i += 1                                      # 올라타면서 한 칸 움직인다
                continue
            if path[i].startswith("FALLS_"):
                if not self._ride_falls(path[i][6:]):
                    return "could not ride the waterfall"
                i += 1
                continue
            if path[i].startswith("CLEAR_"):
                if not self._clear_tile(path[i][6:]):
                    return "blocked"
                path = [path[i][6:], *path[i + 1:]]         # 치운 칸으로는 보통 걸음
                i = 0
                continue
            out = self.do_walk(path[i], n)
            if f"moved {n}/" not in out:
                return out.split("stopped: ")[-1].split(".")[0] if "stopped: " in out else "blocked"
            i += n
        return ""

    def _use_strength(self, d: str, force: bool = False) -> bool:
        """바위를 보고 STRENGTH 를 켠다 (pret field_moves.inc EventScript_StrengthBoulder). 피드백(game4): 정해 둔 A,A,A,B,B,B 는 글이 느리게 찍히면 B 가 YES/NO 창에서
        NO 가 되어 (pret EventScript_DontUseStrength) 힘이 안 켜짐 -> 'used STRENGTH again' 뒤에도 밀기 실패.
        A 를 하나씩 누르며 게임 플래그 FLAG_SYS_USE_STRENGTH (0x805) 가 켜질 때까지 보고, 켜진 뒤에만 B 로 글을 닫는다"""
        self.bridge.press(d, hold=6, wait=12)
        on = False
        for i in range(8):
            self.bridge.press("A", hold=6, wait=70)
            try:
                on = bool((self.mem.state().puzzle or {}).get("strength"))
            except Exception:
                on = False
            if on and not (force and i < 4):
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
        if name == "Route23":        # 처음 올라가는 길. 석영고원에 가 본 뒤에는 훈련 자리와 센터 사이의 짧은 길일 뿐이다
            return not (getattr(st, "story", None) or {}).get("map_IndigoPlateau")
        if not name.startswith("VictoryRoad_"):
            return False
        if R.name == "emerald":      # 리그 건물에 한 번 들어갈 때까지. 그 뒤에는 바로 옆의 간호사에게 다니며 훈련하는 곳이다
            low = entry_plan.low(st, "league")
            # 가장 센 쪽이 이미 기준까지 컸으면 뒤처진 쪽을 앞에 (트레이너의 큰 경험치를 다 큰 포켓몬에게 주지 않는다)
            grown = low and max((m for m in st.party if entry_plan.line_of(m.species_id)), key=lambda m: m.level) not in low
            return not (getattr(st, "story", None) or {}).get("league_seen") and not grown
        try:
            from .boulders import in_2f_exit_area
            from .guide import league_ready
            if name == "VictoryRoad_2F" and in_2f_exit_area(st.x, st.y) and not league_ready(st):
                return False
        except Exception:
            pass
        return True

    def _vr_reset(self, floor: str, log: list) -> str:
        """바위가 제자리가 아니다: 가장 가까운 다른 층으로 나가 바위를 처음 자리로 돌린다 (층마다 세 번까지)"""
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
                return self._vr_reset(floor, log)
            if k >= len(chain):   # 바위는 스위치 위인데 변수가 아직: 한 번 더 상태를 읽는다
                break
            px, py, d = chain[k]
            if (st.x, st.y) != (px, py):
                path = reach.get((px, py))
                if path is None:
                    return (f"Victory Road: cannot reach the spot ({px},{py}) to push the boulder from here. "
                            f"({', '.join(log)})")
                why = self._walk_path(path)
                if why:
                    log.append(why)
                    if self.mem.state().in_battle:
                        break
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
