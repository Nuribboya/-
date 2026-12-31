"""Agent 의 비전머신/기술머신/기술 배우기/날기 (agent.py 에서 나눔: 동작은 그대로)."""

from __future__ import annotations

from .agent_common import *  # noqa: F401,F403
from .rom import R
from .agent_common import _where, _version  # noqa: F401


class MovesMixin:

    # pret src/data/pokemon/tmhm_learnsets.h 에서 TMHM(HM01_CUT) 이 있는 종 (내부 번호)
    CUT_SPECIES = frozenset([1, 2, 3, 4, 5, 6, 15, 19, 20, 27, 28, 29, 30, 31, 32, 33, 34, 43, 44, 45, 46, 47, 50, 51,
                             52, 53, 69, 70, 71, 72, 73, 83, 98, 99, 108, 112, 114, 115, 123, 127, 141, 149, 151, 152,
                             153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 182, 190, 191, 192, 196, 197, 207, 208,
                             212, 214, 215, 216, 217, 227, 243, 244, 245, 248, 251])
    CUT_ID = 15
    START_MENU_CURSOR = R.START_MENU_CURSOR

    def _cut_to_teach(self, st) -> bool:
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        knows = any(mv.id == self.CUT_ID for m in st.party for mv in m.moves)
        if "HM01" not in tms:
            return False
        if not knows and any(m.species_id in self.CUT_SPECIES for m in st.party):
            return True
        return self._cut_for_lead(st) is not None

    @classmethod
    def _cut_for_lead(cls, st):
        """공격기가 하나뿐인 가장 센 포켓몬 (CUT 을 배울 수 있고 아직 모름). 피드백(game1): VENUSAUR 가 VINE WHIP 하나로
        싸우다 PP 가 바닥나 GROWL 만 씀. HM 은 써도 없어지지 않으니 (pret) 다른 포켓몬이 CUT 을 알아도 가르칠 수 있다"""
        alive = list(enumerate(st.party))
        if not alive:
            return None
        top = max(m.level for _, m in alive)
        for i, m in alive:
            if (m.level == top and m.species_id in cls.CUT_SPECIES
                    and not any(mv.id == cls.CUT_ID for mv in m.moves)
                    and sum(1 for mv in m.moves if mv.power) <= 1):
                return i, m
        return None

    # pret src/data/pokemon/tmhm_learnsets.h TMHM(HM03_SURF) / TMHM(HM04_STRENGTH) 가 있는 종 (내부 번호)
    SURF_SPECIES = frozenset([7, 8, 9, 31, 34, 54, 55, 60, 61, 62, 72, 73, 79, 80, 86, 87, 90, 91, 98, 99, 108, 112,
                              115, 116, 117, 118, 119, 120, 121, 128, 130, 131, 134, 138, 139, 140, 141, 143, 147, 148,
                              149, 151, 158, 159, 160, 161, 162, 170, 171, 183, 184, 186, 194, 195, 199, 211, 215, 222,
                              223, 224, 226, 230, 241, 245, 248, 249])
    STRENGTH_SPECIES = frozenset([1, 2, 3, 4, 5, 6, 7, 8, 9, 20, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
                                  36, 39, 40, 54, 55, 56, 57, 58, 59, 61, 62, 66, 67, 68, 74, 75, 76, 77, 78, 79, 80,
                                  89, 94, 95, 98, 99, 102, 103, 104, 105, 106, 107, 108, 111, 112, 113, 115, 125, 126,
                                  127, 128, 130, 131, 142, 143, 149, 150, 151, 153, 154, 156, 157, 159, 160, 162, 180,
                                  181, 183, 184, 185, 186, 190, 195, 199, 203, 204, 205, 206, 207, 208, 209, 210, 212,
                                  213, 214, 215, 216, 217, 219, 220, 221, 222, 229, 231, 232, 236, 237, 241, 242, 243,
                                  244, 248, 249, 250])
    SURF_ID = 57
    HMS = {"CUT": ("HM01", 15), "SURF": ("HM03", 57), "STRENGTH": ("HM04", 70), "FLY": ("HM02", 19)}
    # 사용자 요청: 비행 포켓몬이 있으면 공중날기. pret tmhm_learnsets.h TMHM(HM02_FLY) 인 1~2세대 종 (ZUBAT/GOLBAT 은 못 배움)
    FLY_SPECIES = frozenset([6, 16, 17, 18, 21, 22, 83, 84, 85, 142, 144, 145, 146, 149, 151, 163, 164, 169, 176, 178,
                             198, 225, 227, 249, 250])
    FLY_ID = 19
    # pret src/data/region_map/region_map_layout_kanto.h: 마을 칸 (x, y). 지도는 22 x 15 칸, 커서는 한 번에 한 칸
    FLY_CELLS = {"IndigoPlateau": (2, 3), "CeruleanCity": (14, 3), "PewterCity": (4, 4), "CeladonCity": (11, 6),
                 "SaffronCity": (14, 6), "LavenderTown": (18, 6), "ViridianCity": (4, 8), "VermilionCity": (14, 9),
                 "PalletTown": (4, 11), "FuchsiaCity": (12, 12), "CinnabarIsland": (4, 14)}
    FLY_LANDS = {"IndigoPlateau": "IndigoPlateau_Exterior"}
    FLY_MAP = (22, 15)          # 칸 수 (가로, 세로)
    if R.name == "emerald":     # pret pokeemerald region_map_layout.h (28 x 15 칸, MAPCURSOR_X_MIN 1 / Y_MIN 2 가 (0, 0))
        FLY_CELLS = {"LittlerootTown": (4, 11), "OldaleTown": (4, 9), "DewfordTown": (2, 14), "LavaridgeTown": (5, 3), "FallarborTown": (3, 0),
                     "VerdanturfTown": (4, 6), "PacifidlogTown": (17, 10), "PetalburgCity": (1, 9), "SlateportCity": (8, 10),
                     "MauvilleCity": (8, 6), "RustboroCity": (0, 5), "FortreeCity": (12, 0), "LilycoveCity": (18, 3), "MossdeepCity": (24, 5),
                     "SootopolisCity": (21, 7), "EverGrandeCity": (27, 9)}
        FLY_LANDS, FLY_MAP = {}, (28, 15)

    @classmethod
    def _fly_town(cls, target: str) -> str:
        """go_to 목표가 가리키는 마을 (공중날기로 갈 수 있는 곳) 또는 ''"""
        base = re.split(r"[_ ]", target.strip())[0]
        return next((t for t in cls.FLY_CELLS if plain(t) == plain(base)), "")

    def _can_fly(self, st) -> int | None:
        """FLY 를 아는 포켓몬 칸 (배틀 밖, 밖에 있을 때만 쓸 수 있다)"""
        if R.name == "emerald" and "Feather" not in getattr(st, "badges", ()):
            return None
        return next((i for i, m in enumerate(st.party) if any(mv.id == self.FLY_ID for mv in m.moves)), None)

    def _fly_ready(self, target: str, st) -> bool:
        """go_to target 이면 공중날기로 갈 수 있는지 (가르쳤는지는 안 봄: go_to 가 먼저 가르친다)"""
        town = self._fly_town(target)
        here = getattr(st, "map_name", "")
        return bool(town and not st.in_battle and self._fly_town(here) != town and not sevii.town(here)
                    and not ("_" in here and not here.endswith("_Exterior"))
                    and st.story.get(f"map_{town}")
                    and any(m.species_id in self.FLY_SPECIES for m in st.party))

    def _fly_for(self, target: str, st) -> str:
        town = self._fly_town(target)
        if not town or st.in_battle or sevii.town(st.map_name):
            return ""                                   # 섬에서 여는 지도에는 관동이 없다 (pret region_map.c)
        here = st.map_name
        inside = "_" in here and not here.endswith("_Exterior")
        if inside and self._fly_town(here) and self._fly_town(here) != town and self._can_fly(st) is not None \
                and st.story.get(f"map_{town}") and not getattr(self, "_fly_exiting", False):
            # 피드백(game2): 노랑시티 상점 안에서 'go_to IndigoPlateau_Exterior' -> 건물 안이라 날지 못하고 걸어서
            # 상록시티 -> 22/23번도로 -> 챔피언로드로. 날 수 있는 마을의 건물 안이면 먼저 밖으로 나가서 난다
            self._fly_exiting = True
            try:
                out = self.do_go_to(self._fly_town(here))
            finally:
                self._fly_exiting = False
            st2 = self.mem.state()
            if st2.map_name == self._fly_town(here):
                return f"(went outside first to fly) {out} " + self._fly_for(target, st2)
            return out
        if self._fly_town(here) == town or inside:
            return ""                                   # 이미 그 마을 / 건물 안 (날 수 없음)
        if not st.story.get(f"map_{town}") or self._can_fly(st) is None:
            return ""
        try:
            from .firered import G_MAP_HEADER
            from .pathing import read_connections
            near = {map_name(g, n) for _, g, n in read_connections(self.mem.r, G_MAP_HEADER)}
        except Exception:
            near = set()
        if any(self._fly_town(n) == town for n in near):
            return ""                                   # 바로 옆 마을은 걸어간다
        fails = self.__dict__.setdefault("_fly_fails", {})
        if fails.get((here, town), 0) >= 2:
            return ""
        try:
            out = self.do_fly(town)
        except Exception as e:                          # 피드백(game1): 실패 이유가 안 보였다 -> 실패로 센다
            out = f"FLY to {town} stopped with {type(e).__name__}: {e}"[:160]
        if not out.startswith("Flew"):
            # 두 번 실패하면 걸어서 간다 (공략이 걸어가는 길을 알려 줌)
            fails[(here, town)] = fails.get((here, town), 0) + 1
            if fails[(here, town)] >= 2:
                from . import guide
                guide.FLY_GAVE_UP = True
                return out + " FLY failed twice here, so walk instead: follow the guide's walking route."
            return out + " Try go_to again once more; if FLY fails again, you will walk."
        if self._fly_town(target) and target.strip() not in (town, self.FLY_LANDS.get(town, town)):
            return out + " Then: " + self.do_go_to(target)
        return out

    def do_fly(self, town: str, south: bool = False) -> str:
        """START -> POKeMON -> FLY 를 아는 포켓몬 -> FLY (하위 메뉴: SUMMARY, 필드 기술(기술 순서), SWITCH, ...) ->
        지도. pret region_map.c HandleRegionMapInput: 방향키 한 번에 한 칸, 가장자리에서 멈춤 -> 왼쪽 위 (0,0) 로 보낸 뒤
        마을 칸까지 센다. 가 본 마을(FLAG_WORLD_MAP_*)에서 A 를 누르면 날아간다"""
        from .story_emerald import LEAGUE_SOUTH
        st = self.mem.state()
        slot = self._can_fly(st)
        if slot is None or town not in self.FLY_CELLS:
            raise ValueError("nobody knows FLY")
        mon = st.party[slot]
        field = [mv for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS]
        fly_pos = next(k for k, mv in enumerate(field) if mv.id == self.FLY_ID)
        here = st.map_name
        press = lambda b, w, h=6: self.bridge.press(b, hold=h, wait=w)
        self._open_party_slot(st, slot)
        press("A", 40)                                      # SUMMARY, 필드 기술...
        for _ in range(1 + fly_pos):
            press("DOWN", 8)
        menu_cb = self.mem.u32(G_MAIN_CB2)
        press("A", 200)                                     # FLY -> 지도 (화면 전환)
        map_open = self.mem.u32(G_MAIN_CB2) != menu_cb      # 실패하면 피드백에 어느 단계인지 남긴다
        for _ in range(self.FLY_MAP[1]):
            press("UP", 8, 3)
        for _ in range(self.FLY_MAP[0]):
            press("LEFT", 8, 3)
        x, y = self.FLY_CELLS[town]
        # 그랜드시티는 두 칸이다. 리그에 가 봤으면 위 칸은 리그 건물 앞, 아래 칸은 챔피언로드 남쪽의 센터 (pret CB_HandleFlyMapInput posWithinMapSec)
        y -= R.name == "emerald" and town == "EverGrandeCity" and bool(st.story.get("league_seen")) and not south
        for _ in range(x):
            press("RIGHT", 8, 3)
        for _ in range(y):
            press("DOWN", 8, 3)
        press("A", 60)
        land = self.FLY_LANDS.get(town, town)
        now = here
        for _ in range(15):                                 # 날아가는 연출 + 화면 전환
            self.bridge.wait(40)
            st = self.mem.state()
            now = st.map_name
            if now == land and (not south or st.y >= LEAGUE_SOUTH):
                return f"Flew to {town} with {mon.species}'s FLY."
        for _ in range(3):
            press("B", 30)
        return (f"FLY to {town} did not work (still in {now}; {mon.species} slot {slot}, field move {fly_pos + 1}, "
                f"{'map opened' if map_open else 'the FLY map did not open'}).")

    @staticmethod
    def _start_menu_row(st, row: int) -> int:
        """START 메뉴의 줄 (POKeDEX 0, POKeMON 1, BAG 2). 피드백(game3): 사파리존에서 SURF 를 가르치다 가방 대신 포켓몬 목록이
        열림. pret start_menu.c SetUpStartMenu_SafariZone: 사파리존은 맨 위에 RETIRE 가 있어 한 칸씩 밀린다"""
        return row + str(getattr(st, "map_name", "")).startswith("SafariZone_")

    def _hm_fighter(self, st, move: str):
        """비전기술을 공격기로 배울 싸우는 포켓몬의 칸 (에메랄드 entry_emerald.HM_POWER), 없으면 None. 도우미가 먼저 배운다"""
        jobs = self.HM_JOBS.get(move, ())
        mid = self.HMS[move][1]
        knows = lambda m: any(x.id == mid for x in m.moves)
        if any(m.species_id in jobs for m in st.party) and not any(knows(m) for m in st.party):
            return None
        return next((i for i, m in enumerate(st.party) if m.species_id in self.HM_POWER.get(move, ()) and not knows(m)), None)

    def _hm_to_teach(self, st) -> str:
        """가방에 있는데 아무도 모르는 SURF / STRENGTH (배울 수 있는 포켓몬이 있을 때). 13단계 이후 파도타기/괴력이 길에
        필요하다 (pret: 홍련섬은 물길, 챔피언로드는 바위 밀기)"""
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        if R.name == "emerald":
            return next((mv for mv, (hm, mid) in self.HMS.items() if hm in tms and mv in self.HM_JOBS
                         and not any(x.id == mid for m in st.party for x in m.moves)
                         and any(m.species_id in self.HM_JOBS[mv] for m in st.party)), "") \
                or next((mv for mv, who in self.HM_POWER.items() if self.HMS[mv][0] in tms and self._hm_fighter(st, mv) is not None), "")
        for move, (hm, mid), species in (("SURF", self.HMS["SURF"], self.SURF_SPECIES),
                                         ("STRENGTH", self.HMS["STRENGTH"], self.STRENGTH_SPECIES),
                                         ("FLY", self.HMS["FLY"], self.FLY_SPECIES),
                                         # 추천 엔트리를 모으며 CUT 담당을 박스에 맡겼을 때
                                         *([("CUT", self.HMS["CUT"], self.CUT_SPECIES)] if entry_plan.WANT else [])):
            if (hm in tms and not any(mv.id == mid for m in st.party for mv in m.moves)
                    and any(m.species_id in species for m in st.party)):
                return move
        return ""

    # 피드백(game1/2): 독수 (pret trainer_parties.h: 또가스/질뻐기/또도가스, 연막/작아지기/녹기/자폭) 에게 VENUSAUR 가
    # 물리기 CUT 으로만 싸우다 짐. 가방에 엘리카의 TM19 GIGA DRAIN (특수 60, 체력 흡수) 이 있는데 안 가르쳤다.
    # 또가스 특방 45 / 방어 95 라 CUT 보다 두 배 넘게 세다. 종 목록: pret tmhm_learnsets.h TMHM(TM19_GIGA_DRAIN)
    GIGA_DRAIN_SPECIES = frozenset([1, 2, 3, 12, 15, 23, 24, 41, 42, 43, 44, 45, 46, 47, 48, 49, 69, 70, 71, 72, 73,
                                    88, 89, 92, 93, 94, 102, 103, 114, 140, 141, 151, 152, 153, 154, 165, 166, 167,
                                    168, 169, 177, 178, 182, 187, 188, 189, 191, 192, 193, 204, 205, 249, 250, 251])
    # pret tmhm_learnsets.h TM27_RETURN: 251 번까지 거의 전부 (캐터피/뿔충이 계열, 잉어킹, 메타몽, 안농, 마자용, 루브도 빼고)
    RETURN_SPECIES = frozenset(set(range(1, 252)) - {10, 11, 13, 14, 129, 132, 201, 202, 235})
    TMS = {"GIGA DRAIN": ("TM19", 202), "RETURN": ("TM27", 216), "SECRET POWER": ("TM43", 290),
           "THUNDERBOLT": ("TM24", 85), "THUNDER": ("TM25", 87), "ICE BEAM": ("TM13", 58), "BLIZZARD": ("TM14", 59)}
    # 사용자 요청: 썬더에 전기 공격기가 없으면 번개, 라프라스에 얼음 공격기가 없으면 눈보라 (목호전).
    # pret: 썬더는 Lv85 THUNDER 전에는 THUNDERSHOCK 뿐 (야생 Lv50 은 이미 잊음), 라프라스는 Lv31 ICE BEAM
    TYPE_TMS = (("THUNDERBOLT", 145, "ELECTR"), ("THUNDER", 145, "ELECTR"),
                ("ICE BEAM", 131, "ICE"), ("BLIZZARD", 131, "ICE"), ("BLIZZARD", 9, "ICE"))
    HM_MOVE_IDS = frozenset({15, 19, 57, 70, 127, 148, 249, 291})  # 게임이 지우지 못하게 하는 HM 기술

    def _league_return(self, st):
        """피드백(3회차 game3): 거북왕이 목호전을 HP 235/235 로 시작하고도 PP 가 바닥나 졌다. 지진 (PP 10) 은 목호의 비행 포켓몬에게
        안 통하는데 가방에 TM27 이 남아 있었다. 사천왕만 남았으면 눈보라를 아는 거북왕의 지진을 은혜갚기 (PP 20) 로 바꾼다.
        모의 (Lv82, 300판): 목호까지 61% -> 77%, 챔피언까지 0% -> 10%"""
        from .advisor import next_gym
        tm, mid = self.TMS["RETURN"]
        if (tm, mid) in self.__dict__.get("_tm_banned", ()) or not any(n == tm and q > 0 for n, q in st.bag.get("TMs & HMs", [])):
            return None
        slot = max(range(len(st.party)), key=lambda i: st.party[i].level)
        ids = [mv.id for mv in st.party[slot].moves]
        if st.party[slot].species_id != 9 or not {57, 59, 89} <= set(ids) or mid in ids \
                or (next_gym(st) or ("league",))[0] != "league":
            return None
        return 0, tm, mid, slot, ids.index(89), "RETURN for BLASTOISE (more PP for the Elite Four, replaces EARTHQUAKE)"

    def _table_tm(self, st, table: tuple, why: str = "the Elite Four"):
        """entry_emerald.TM_PLAN 에서 지금 가르칠 것 (advisor.plan_tm 과 같은 모양). 지울 기술이 벌써 없으면 가장 약한 칸"""
        from .advisor import _forget_choice
        from .gamedata import ITEM_NAMES, MOVES, TM_MOVE
        bag, banned = {n for n, q in st.bag.get("TMs & HMs", []) if q > 0}, self.__dict__.get("_tm_banned", ())
        for tm, fam, old in table:
            mid = next(TM_MOVE[k] for k, n in ITEM_NAMES.items() if n == tm)
            slot, mon = next(((i, m) for i, m in enumerate(st.party) if entry_plan.line_of(m.species_id) == fam), (0, None))
            if tm not in bag or (tm, mid) in banned or mon is None or any(mv.id == mid for mv in mon.moves):
                continue
            drop = next((k for k, mv in enumerate(mon.moves) if mv.name == old), None)
            if drop is None and len(mon.moves) >= 4:
                if (pick := _forget_choice(mon, mid, None)) is None:
                    continue
                drop = pick[1]
            lost = f" (for {why}, replaces {mon.moves[drop].name})" if drop is not None else ""
            return 100.0, tm, mid, slot, drop if len(mon.moves) >= 4 else None, f"{MOVES[mid][0]} for {mon.species}{lost}"
        return None

    def _tm_to_teach(self, st) -> str:
        """가방의 좋은 TM 을 가장 센 포켓몬에게 (지금은 GIGA DRAIN)."""
        tms = [n for n, q in st.bag.get("TMs & HMs", []) if q > 0]
        if not st.party:
            return ""
        if (table := entry_plan.tm_table(st)) is not None:
            self._tm_choice = self._table_tm(st, table)
            return MOVES_NAME(self._tm_choice[2]) if self._tm_choice else ""
        if choice := self._table_tm(st, entry_plan.gym_tms(st), "the next Gym"):
            self._tm_choice = choice
            return MOVES_NAME(choice[2])
        top = max(st.party, key=lambda m: m.level)
        for move, sid, mtype in self.TYPE_TMS:
            tm = self.TMS[move][0]
            if tm in tms and any(m.species_id == sid and not any(mv.power and mv.type == mtype for mv in m.moves)
                                 for m in st.party):
                return move
        # 사용자 요청: 가장 효율적인 기술 배치 -> 가방의 모든 TM 을 앞으로의 상대 (다음 체육관 / 사천왕+챔피언) 기준으로
        # 누구에게 무엇을 지우고 가르칠지 계산 (advisor.plan_tm). 실패한 TM 은 다시 고르지 않는다
        from .advisor import cover_tm_plan, plan_tm, spare_tm_plan, stab_tm_plan
        banned = self.__dict__.setdefault("_tm_banned", set())
        try:
            # 사용자(2회차): 리자몽/거북왕 포함 모든 포켓몬이 자속 공격기를 갖게 (없으면 먼저), 그다음 팀 전체 최적 배치
            plan = (self._league_return(st) or stab_tm_plan(st, banned=banned) or cover_tm_plan(st, banned=banned) or plan_tm(st, banned=banned)
                    or spare_tm_plan(st, banned=banned) or plan_tm(st, banned=banned, spend=True))
        except Exception:
            plan = None
        if plan:
            self._tm_choice = plan
            return MOVES_NAME(plan[2])
        self._tm_choice = None
        for move, species in (("GIGA DRAIN", self.GIGA_DRAIN_SPECIES), ("RETURN", self.RETURN_SPECIES),
                              ("SECRET POWER", self.RETURN_SPECIES)):   # pret: TM43 도 TM27 과 같은 종이 배움
            tm, mid = self.TMS[move]
            if move == "SECRET POWER" and any(mv.id == self.TMS["RETURN"][1] for mv in top.moves):
                continue                                   # 둘 다 노말: RETURN 이 있으면 필요 없음
            if move == "RETURN" and entry_plan.WANT and any(mv.type == "NORMAL" and mv.power >= 70 for mv in top.moves):
                continue        # 피드백(3회차 game2): STRENGTH 와 SLASH 가 있는 리자몽이 AERIAL ACE 를 지우고 RETURN 까지 배움
            if tm in tms and top.species_id in species and not any(mv.id == mid for mv in top.moves):
                return move
        return ""

    def do_teach_cut(self, forget: str = "BEST") -> str:
        return self.do_teach_hm("CUT", forget)

    CB2_SUMMARY = R.CB2_SUMMARY            # pret CB2_RunPokemonSummaryScreen
    SUMMARY_MOVE_CURSOR = R.SUMMARY_MOVE_CURSOR    # pret sMoveSelectionCursorPos

    def do_teach_hm(self, move: str = "CUT", forget: str = "BEST") -> str:
        """HM01 CUT / HM03 SURF / HM04 STRENGTH 를 가방(TM CASE)에서 가르친다. 메뉴 순서는 pret pokefirered 기준:
        start_menu.c (POKeDEX, POKeMON, BAG ... / 커서는 sStartMenuCursorPos 에 남고 끝에서 돌아감),
        item_menu.c (Key Items 의 메뉴: USE, REGISTER, CANCEL), tm_case.c (HM 이 맨 위, 메뉴: USE, GIVE, EXIT),
        party_menu.c (기술 4개면 'Delete an older move?' YES -> 요약 화면에서 지울 기술 선택 -> 그때 RAM 에 기술이 써짐)."""
        st = self.mem.state()
        hm, move_id, slot, drop = self._teach_plan(st, move, forget)
        mon = st.party[slot]
        if not self._open_teach_list(st, hm):
            self._escape_menus()
            for _ in range(5):
                self._tap("B", 40)
            return (f"Tried to teach {move} from the bag but the Pokemon list did not open. Press B until the map "
                    "shows, then try again.")
        list_cb = self.mem.u32(G_MAIN_CB2)
        for _ in range(slot):
            self._tap("DOWN", 12)
        self.bridge.wait(30)
        self._party_cursor_fix(slot)
        try:
            at = self.mem.u8(self.G_PARTY_MENU + 9)
            diag = [f"cursor {at}/{slot}"]
            wrong = at != slot and self._party_open()
        except Exception:
            diag, wrong = [], False
        if wrong:                                           # 다른 포켓몬에게 가르치느니 그만둔다 (TM 은 한 번뿐)
            for _ in range(8):                              # B 로 먼저 닫는다: _escape_menus 에는 A 도 있다
                self._tap("B", 60)
            self._escape_menus()
            self._teach_log = f"{move} -> {mon.species}: stopped before using it ({diag[0]})"
            return (f"Did not use {move}: the cursor was not on {mon.species} ({diag[0]}). Press B until the map shows, "
                    "then try learn again.")
        self._tap("A", 60)                                  # 이 포켓몬에게
        if drop is not None:
            diag += self._teach_forget(drop, list_cb)

        def learned() -> bool:
            return any(mv.id == move_id for mv in self.mem.state().party[slot].moves)
        for _ in range(6):
            if learned():
                break
            self._tap("A", 60)
        ok = learned()
        for _ in range(5):
            self._tap("B", 40)                              # 대사 / TM CASE / 가방 / 메뉴 닫기
        self._escape_menus()                                # 아직 메뉴 안이면 (YES/NO 가 서로 부르는 곳) 빠져나온다
        self._teach_log = (f"{move} -> {mon.species}: " + ("taught" if ok else "not confirmed (" + "; ".join(diag) + ")"))[:160]
        if ok:
            gone = f" (forgot {mon.moves[drop].name})" if drop is not None else ""
            return f"Taught {move} to {mon.species}{gone}. {self.TEACH_NOTES.get(move, '')}"
        try:
            now_moves = "/".join(mv.name for mv in self.mem.state().party[slot].moves)
            diag.append(f"{mon.species} now: {now_moves}")
        except Exception:
            pass
        return (f"Tried to teach {move} to {mon.species} but it is not confirmed ({'; '.join(diag)}). Press B until "
                "the map shows, then try "
                "learn again.")

    TEACH_NOTES = {"CUT": "To cut a small tree: face it and press A, then choose YES.",
                   "SURF": "go_to now crosses water by itself (it starts SURF at the shore).",
                   "STRENGTH": "To push a boulder: face it, press A, choose YES, then walk into it.",
                   "GIGA DRAIN": "It is a strong special Grass move that also heals you.",
                   "RETURN": "It is a strong Normal move (stronger the more your Pokemon likes you): Poison types "
                             "do not resist it.",
                   "SECRET POWER": "It is a Normal move (power 70) that Poison types do not resist.",
                   "FLY": "go_to a town you have visited (far away) now flies there by itself."}
    # 기술마다 배울 수 있는 종 (여기 없는 TM 은 advisor.plan_tm 이 포켓몬까지 정해 준다)
    TEACH_SPECIES = {"CUT": CUT_SPECIES, "SURF": SURF_SPECIES, "STRENGTH": STRENGTH_SPECIES, "FLY": FLY_SPECIES,
                     "GIGA DRAIN": GIGA_DRAIN_SPECIES, "RETURN": RETURN_SPECIES, "SECRET POWER": RETURN_SPECIES,
                     "THUNDERBOLT": {145}, "THUNDER": {145}, "ICE BEAM": {131}, "BLIZZARD": {131, 9}}
    if R.name == "emerald":
        # 비전기술은 도우미에게만 (entry_emerald.HELPERS): 싸우는 3마리의 기술 칸을 아낀다
        from .entry_emerald import HM_JOBS, HM_POWER
        HMS = {"CUT": ("HM01", 15), "ROCK SMASH": ("HM06", 249), "SURF": ("HM03", 57), "STRENGTH": ("HM04", 70),
               "DIVE": ("HM08", 291), "WATERFALL": ("HM07", 127), "FLY": ("HM02", 19)}
        TEACH_SPECIES = {**TEACH_SPECIES, **HM_JOBS}

    def _teach_plan(self, st, move: str, forget: str) -> tuple:
        """누구에게 무엇을 지우고 가르칠지: (HM/TM 이름, 기술 번호, 파티 칸, 지울 기술 칸 또는 None)"""
        choice = getattr(self, "_tm_choice", None)
        planned = (choice is not None and MOVES_NAME(choice[2]) == move and move not in self.HMS
                   and choice[3] < len(st.party))
        if planned:
            # advisor.plan_tm 이 고른 포켓몬과 지울 기술. 두 번 시도하면 그 TM 은 계획에서 뺀다 (반복 방지)
            _, hm, move_id, slot, drop, _why = choice
            n = self.__dict__.setdefault("_tm_tries", {})
            n[hm] = n.get(hm, 0) + 1
            if n[hm] >= 2:
                self.__dict__.setdefault("_tm_banned", set()).add((hm, move_id))
        else:
            hm, move_id = self.HMS.get(move) or self.TMS[move]
        if st.in_battle:
            raise ValueError(f"teach {move} outside of battle")
        if not planned:
            slot, drop = self._teach_who(st, move, forget), None
        mon = st.party[slot]
        if len(mon.moves) < 4:
            drop = None
        elif drop is None:
            drop = self._teach_drop(st, mon, move_id, forget)
        if R.name == "firered" and "TM CASE" not in [n for n, q in st.bag.get("Key Items", [])]:
            raise ValueError("the TM CASE is not in the Key Items pocket")
        return hm, move_id, slot, drop

    @classmethod
    def _weak_normal(cls, mon, below: int = 70):
        """STRENGTH (노말 80) 로 바꾸면 좋은 약한 노말 공격기의 칸 (below 이상인 노말 기술이 이미 있으면 None)"""
        normal = [(mv.power, k) for k, mv in enumerate(mon.moves) if mv.power and mv.type == "NORMAL" and mv.id not in (15, 252)]        # CUT, FAKE OUT 은 둔다
        if not normal or max(normal)[0] >= below:
            return None
        return min(normal)[1]

    def _teach_who(self, st, move: str, forget: str) -> int:
        """배울 포켓몬의 파티 칸. forget 에 포켓몬 이름을 적었으면 그 포켓몬"""
        if R.name == "emerald" and move in self.HM_POWER and (slot := self._hm_fighter(st, move)) is not None:
            return slot
        cands = [(i, m) for i, m in enumerate(st.party) if m.species_id in self.TEACH_SPECIES[move]]
        if not cands:
            raise ValueError(f"none of your Pokemon can learn {move}")
        named = [i for i, m in cands if plain(forget) in (plain(m.species), plain(m.nickname))]
        if named:
            return named[0]
        lead = self._cut_for_lead(st) if move == "CUT" else None
        if lead is not None:
            return lead[0]
        if move in self.TMS:     # TM 은 한 번 쓰면 없어진다: 가장 센 포켓몬에게
            return max(cands, key=lambda im: im[1].level)[0]
        top = max(cands, key=lambda im: im[1].level)
        if move == "STRENGTH" and self._weak_normal(top[1]) is not None:
            return top[0]          # 피드백(3회차 game1): 이상해꽃 Lv41 이 TACKLE (35) 로 싸운다 -> 망키가 아니라 이쪽에
        # 기술이 4개 미만인 포켓몬이 가장 쉽다 (지울 기술 고르기 없음). 그다음 CUT 은 레벨이 높은 쪽,
        # SURF(90)/STRENGTH(80) 은 약한 포켓몬에게 오히려 좋은 공격기라 레벨이 낮은 쪽
        sign = -1 if move == "CUT" else 1
        return min(cands, key=lambda im: (len(im[1].moves) >= 4, sign * im[1].level))[0]

    def _teach_drop(self, st, mon, move_id: int, forget: str) -> int:
        """기술 4개인 mon 이 지울 칸. forget 에 기술 이름을 적었으면 그 기술"""
        want = next((k for k, mv in enumerate(mon.moves) if plain(mv.name) == plain(forget)), None)
        if want is not None:
            return want
        if move_id == self.HMS["STRENGTH"][1]:
            # 피드백(3회차 game2): 리자몽이 SLASH (노말 70) 를 두고 DIG 를 지워 땅 공격을 잃음 -> 같은 노말끼리 바꾼다.
            # SLASH 처럼 쓸 만한 것은 버릴 변화기가 없을 때만
            idle = any(not mv.power and mv.id not in self.HM_MOVE_IDS for mv in mon.moves)
            weak = self._weak_normal(mon, 70 if idle else 80)
            if weak is not None:
                return weak
        if R.name == "emerald" and move_id == self.FLY_ID:
            # 피드백 03:42 (game2): 플라이곤이 깨물어부수기와 속여때리기 (둘 다 악) 를 두고 하나뿐인 자속 드래곤 기술을 공중날기로 바꿨다
            # -> 같은 타입의 더 센 기술이 있는 쪽부터
            spare = [k for k, mv in enumerate(mon.moves) if mv.power and mv.id not in self.HM_MOVE_IDS
                     and any(o.type == mv.type and o.power > mv.power for o in mon.moves)]
            if spare:
                return min(spare, key=lambda k: mon.moves[k].power)
        # 사용자 요청: 자속 공격기는 하나 남기고, 같은 자속 타입의 약한 기술이 있으면 그걸 지운다 (advisor 와 같은 규칙)
        from .advisor import _forget_choice, next_gym
        from .gamedata import MOVES
        # 파도타기가 있는데 PP 5 인 하이드로펌프도 있으면 그 자리에 (모의, 거북왕 Lv77 + 눈보라: 은혜갚기를 지우면 목호까지
        # 64%, 하이드로펌프를 지우면 82%)
        for k, mv in enumerate(mon.moves):
            if mv.id not in self.HM_MOVE_IDS and mv.power and MOVES.get(mv.id, (0,) * 5)[4] <= 5 and any(
                    o.id != mv.id and o.type == mv.type and o.power >= 80 for o in mon.moves):
                return k
        try:
            pick = _forget_choice(mon, move_id, next_gym(st))
        except Exception:
            pick = None
        if pick is not None and mon.moves[pick[1]].id not in self.HM_MOVE_IDS:
            return pick[1]
        # 위력이 가장 낮은 기술 (변화기 먼저). CUT(위력 50) 보다 약한 기술이 지워진다
        free = [k for k, mv in enumerate(mon.moves) if mv.id not in self.HM_MOVE_IDS] or list(range(len(mon.moves)))
        types = self._types(mon)
        new_stab = move_id in MOVES and bool(MOVES[move_id][2]) and MOVES[move_id][1] in types
        keep = [k for k in free if new_stab or any(mv.power and mv.type in types
                                                   for j, mv in enumerate(mon.moves) if j != k)]
        return min(keep or free, key=lambda k: (mon.moves[k].power, k))

    def _tap(self, button: str, wait: int) -> None:
        self.bridge.press(button, hold=6, wait=wait)

    TEXT_LOOKS = 90          # 한 번 볼 때 24프레임: 간호사가 회복시켜 주는 동안도 기다린다

    def _free_hands(self) -> bool:
        """글이나 연출이 조작을 막고 있으면 (간호사, 점원, 전멸한 뒤) 풀릴 때까지 B 로 넘긴다. 풀려 있으면 True.
        피드백(4게임, 석영고원): 전멸한 뒤의 글이 남은 채로 START 를 눌러 메뉴가 안 열렸다 (pret overworld.c DoCB1_Overworld:
        잠겨 있으면 버튼을 안 본다). 그렇게 세 번이면 쉬느라, 썬더 대신 이상해꽃이 맨 앞인 채로 칸나에게 가서 졌다"""
        for _ in range(self.TEXT_LOOKS):
            if not self.mem.u8(self.FIELD_LOCKED):
                return True
            self.bridge.press("B", hold=20, wait=4)
        return False

    def _open_start_menu(self, st, row: int) -> None:
        """열린 창을 닫고 START 메뉴의 row 번째를 고른다 (POKeDEX 0, POKeMON 1, BAG 2). 화면이 바뀔 때까지 기다린다"""
        for _ in range(2):
            self._tap("B", 20)
        self._free_hands()
        cur = self.mem.u8(self.START_MENU_CURSOR)
        self._tap("START", 40)
        row = self._start_menu_row(st, row)
        for _ in range(abs(row - cur)):
            self._tap("UP" if cur > row else "DOWN", 10)
        self._tap("A", 150)

    def _open_party_slot(self, st, slot: int) -> None:
        """START -> POKeMON 화면에서 slot 번째 포켓몬에 커서를 둔다"""
        self._open_start_menu(st, 1)
        self._tap("LEFT", 12)                               # 첫 칸
        for _ in range(slot):
            self._tap("DOWN", 12)
        self._party_cursor_fix(slot)

    def _open_teach_list(self, st, hm: str) -> bool:
        """가방 -> TM CASE -> hm -> USE -> 'Teach to a POKeMON?' YES -> 포켓몬 목록. 목록이 열렸으면 True"""
        keys = [n for n, q in st.bag.get("Key Items", [])]
        tms = [n for n, q in st.bag.get("TMs & HMs", [])]
        self._open_start_menu(st, 2)                        # 가방
        if R.name == "emerald":
            return self._aim_teach_list(hm)
        for _ in range(3):
            self._tap("LEFT", 12)                           # 주머니는 끝에서 돌지 않음 -> Items
        self._tap("RIGHT", 20)                              # Key Items
        for _ in range(len(keys) + 1):
            self._tap("UP", 6)
        for _ in range(keys.index("TM CASE")):
            self._tap("DOWN", 8)
        self._tap("A", 30)                                  # USE / REGISTER / CANCEL
        self._tap("A", 150)                                 # USE -> TM CASE
        for _ in range(len(tms) + 1):
            self._tap("UP", 6)                              # HM 이 맨 위
        # pret item_menu.c SortPocketAndPlaceHMsFirst: HM 이 번호 순서로 먼저, 그다음 TM
        order = sorted(n for n in tms if n.startswith("HM")) + sorted(n for n in tms if n.startswith("TM"))
        for _ in range(order.index(hm) if hm in order else 0):
            self._tap("DOWN", 8)
        self._tap("A", 30)                                  # USE / GIVE / EXIT
        case_cb = self.mem.u32(G_MAIN_CB2)                  # TM CASE 화면
        self._tap("A", 60)                                  # USE -> 'Booted up an HM.'
        return self._wait_teach_list(case_cb)

    def _aim_teach_list(self, hm: str) -> bool:
        """에메랄드: TM/HM 은 케이스 없이 가방의 셋째 주머니에 있다. 가방을 열 때 번호순 (TM 먼저, HM 나중) 으로 정렬되므로
        (item_menu.c SortBerriesOrTMHMs) 연 뒤에 다시 읽은 순서로 고른다"""
        for _ in range(8):
            if self._bag_open():
                break
            self.bridge.wait(20)
        names = [n for n, q in self.mem.state().bag.get("TMs & HMs", []) if q > 0]
        if not self._bag_open() or hm not in names or not self._aim_bag(self.BAG_POCKET_INDEX["TMs & HMs"], names.index(hm)):
            return False
        case_cb = self.mem.u32(G_MAIN_CB2)
        self._tap("A", 30)                                  # USE / GIVE / CANCEL
        self._tap("A", 60)                                  # USE -> 'Booted up an HM.'
        return self._wait_teach_list(case_cb)

    def _wait_teach_list(self, case_cb: int) -> bool:
        """'Teach it to a POKeMON?' YES 를 지나 파티 화면이 열릴 때까지"""
        # 대사 -> 'Teach CUT to a POKeMON?' YES -> 파티 화면. 피드백(game2): A 4번을 정해 놓고 누르면 파티 화면이 먼저
        # 열렸을 때 마지막 A 가 맨 앞 포켓몬 (훈련용 MACHOP Lv22) 을 골라 TM27 RETURN 이 그쪽으로 감.
        # 화면(gMain.callback2)이 바뀌면 바로 멈춘다
        # 피드백(game1/game2): STRENGTH 가 두 번 연속 'not confirmed'. 'Booted up an HM. / It contained STRENGTH. /
        # Teach STRENGTH to a POKeMON?' 글이 느리게 찍히면 A 4번으론 파티 화면까지 못 가고, 그 뒤 DOWN(지울 기술)
        # 과 A 가 파티 화면의 다른 포켓몬을 고름 -> 'Delete a move?' 에 갇힘. 화면이 바뀔 때까지 (최대 10번) 누른다
        for _ in range(10):
            if self.mem.u32(G_MAIN_CB2) != case_cb:
                break
            self._tap("A", 70)
        self.bridge.wait(40)
        return not case_cb or self.mem.u32(G_MAIN_CB2) != case_cb    # 0 = 못 읽음 (그때는 열렸다고 보고 계속)

    def _teach_forget(self, drop: int, list_cb: int) -> list[str]:
        """'wants to learn CUT ... Delete an older move?' 대사 -> YES -> 'Which move should be forgotten?' -> 요약 화면 ->
        drop 번째 기술. 화면(gMain.callback2)이 list_cb 에서 바뀔 때까지만 A 를 누른다 (요약 화면에서 A 를 잘못 누르면
        첫 기술이 지워짐). 무슨 일이 있었는지 적은 말들을 돌려준다"""
        for _ in range(14):
            if self.mem.u32(G_MAIN_CB2) != list_cb:
                break
            self._tap("A", 60)
        self.bridge.wait(90)
        if self.mem.u32(G_MAIN_CB2) == list_cb:
            return ["summary did not open"]
        diag = [f"summary opened, forget #{drop + 1}"]
        # 피드백(game1): 'summary opened, forget #3' 인데 CUT 이 그대로. pret pokemon_summary_screen.c
        # Task_InputHandler_SelectOrForgetMove: 화면이 밝아지는 동안 (state 0/1) 버튼은 무시 -> DOWN 이 묻혀
        # 커서가 0 (HM CUT) 에 남고 A = 'HM moves can't be forgotten'. 요약 화면이 다 뜰 때까지 기다리고,
        # sMoveSelectionCursorPos 를 읽어 맞을 때까지 DOWN
        for _ in range(10):
            if self.mem.u32(G_MAIN_CB2) & ~1 == self.CB2_SUMMARY:
                break
            self.bridge.wait(20)
        self.bridge.wait(40)
        cur = None
        for _ in range(12):
            try:
                via = R.VIA.get("SUMMARY_MOVE_CURSOR", 0)
                cur = self.mem.u8(self.mem.u32(self.SUMMARY_MOVE_CURSOR) + via if via else self.SUMMARY_MOVE_CURSOR)
            except Exception:
                cur = None
            if cur is None or cur == drop or cur > 4:
                break
            self._tap("DOWN" if cur < drop or cur == 4 else "UP", 20)
        if cur is None or cur > 4:
            for _ in range(drop):
                self._tap("DOWN", 12)
        elif cur != drop:
            diag.append(f"move cursor {cur}")
        self._tap("A", 120)
        return diag

    ON_PLAN = "go on with the plan"         # 고른 행동이 지금 할 수 없는 것이라 계획대로 갈 때 방송에 보일 말

    def _as_planned(self) -> None:
        self._idle_pick = True
        self._doing = (self.ON_PLAN, time.time())

    # pret data/battle_scripts_1.s BattleScript_AskToLearnMove (US 1.0 주소): 글 두 장 (A) -> 'Delete a move?' YES/NO ->
    # NO 면 'Stop learning?' YES/NO -> NO 면 처음으로. 글을 찍는 동안 포인터는 벌써 다음 명령에 가 있다
    G_SCRIPT, G_MOVE_TO_LEARN, G_BATTLE_STRUCT = R.BATTLE_SCRIPT, R.MOVE_TO_LEARN, R.BATTLE_STRUCT
    ASK_LEARN, ASK_TEXT, ASK_DELETE, ASK_STOP, ASK_END = R.ASK_LEARN, R.ASK_TEXT, R.ASK_DELETE, R.ASK_STOP, R.ASK_END

    def _script_at(self) -> int:
        """배틀 스크립트가 지금 있는 자리 (못 읽으면 0)"""
        try:
            return self.mem.u32(self.G_SCRIPT)
        except Exception:
            return 0

    def _asked_to_learn(self):
        """배틀이 지금 '기술을 지우고 새 기술을 배울까?' 를 묻고 있으면 (포켓몬, 새 기술 번호). 레벨로 짐작하지 않고
        게임이 실행 중인 배틀 스크립트를 읽는다"""
        try:
            if not self.ASK_LEARN <= self._script_at() < self.ASK_END:
                return None
            who = self.mem.u8(self.mem.u32(self.G_BATTLE_STRUCT) + 0x10)        # expGetterMonId
            return self.mem.state().party[who], self.mem.u32(self.G_MOVE_TO_LEARN) & 0xFFFF
        except Exception:
            return None

    def _answer_learn(self, mon, mid: int) -> str:
        """YES/NO 가 뜰 때까지만 글을 넘기고, 조언대로 답한다"""
        from .advisor import _forget_choice, next_gym
        from .gamedata import MOVES
        st = self.mem.state()
        keep = _forget_choice(mon, mid, next_gym(st)) is None          # 지금 기술들이 더 낫다 -> 배우지 않는다
        for _ in range(40):
            at = self._script_at()
            if not self.ASK_LEARN <= at < self.ASK_END:
                break
            if at <= self.ASK_TEXT:
                self._tap("A", 30)
            elif at > self.ASK_STOP:
                # 피드백 15:24 (game3 STUCK): 'did not learn' 글은 버튼을 기다리는데 (pret sText_DidNotLearnMove 의 \\p) 보고만 있어서
                # 2:2 배틀에서 같은 대답을 여섯 번 되풀이했다
                self._tap("B", 30)
            elif at not in (self.ASK_DELETE, self.ASK_STOP):
                self.bridge.wait(20)
            else:
                self.bridge.wait(8)                 # 포인터는 창보다 한 프레임 먼저 온다: 창이 뜬 뒤에 누른다
                if at == self.ASK_DELETE and not keep:
                    return self._learn(mon, mid, "BEST", st)
                # 안 배울 때: 'Delete a move?' 에 NO, 'Stop learning?' 에 YES. 배울 때 'Stop?' 이면 NO -> 처음 질문으로
                self._tap("A" if at == self.ASK_STOP and keep else "B", 20)
        if not keep:
            return f"read the text about {mon.species}. Press A to continue."
        self._learn_answered.add((mon.species_id, mon.level, mid))
        return f"{mon.species} did not learn {MOVES[mid][0]} (its current moves are better)."

    def do_learn(self, forget: str) -> str:
        st = self.mem.state()
        if st.in_battle and (down := self._foe_down(st)):       # 배우겠냐는 질문은 상대가 쓰러진 뒤의 글에 나온다
            return down
        mon, mid = (None, None) if st.in_battle else self._pending_move(st)
        if mon is None:
            if not st.in_battle and self._cut_to_teach(st):
                # 피드백(game4): HM01 을 받은 뒤 'learn forget CUT' -> 가르칠 도구가 없어 반복. 가방에서 대신 가르친다
                return self.do_teach_cut(forget)
            self._teach_retry_window()
            hm = "" if st.in_battle else (self._hm_to_teach(st) or self._tm_to_teach(st))
            tries = self.__dict__.setdefault("_teach_tries", {})
            # 피드백(game1 STUCK): 관문 안에서 'learn forget STRENGTH' -> 'not confirmed' 6번. go_to 처럼 두 번까지만
            if hm and tries.get(hm, 0) < 2:
                tries[hm] = tries.get(hm, 0) + 1
                return self.do_teach_hm(hm, forget)
            if hm == "FLY":
                from . import guide
                guide.FLY_GAVE_UP = True        # 피드백(game1 STUCK): 못 가르치면 공략이 걸어가는 길을 알려 준다
            # 피드백(game3): 배울 게 없어 다음 목표로 갔는데 방송에는 'forget SURF for a new move' 로 남음
            self._as_planned()
            if not st.in_battle:
                # 피드백(game4): HM01 을 받았는데 'learn' 이 'no Pokemon is waiting' -> 왜 안 되는지 피드백에 남긴다
                tms = [n for n, q in st.bag.get("TMs & HMs", [])]
                knows = [m.species for m in st.party if any(mv.id == self.CUT_ID for mv in m.moves)]
                can = [m.species for m in st.party if m.species_id in self.CUT_SPECIES]
                why = (f"nothing to learn right now (bag TMs/HMs: {', '.join(tms) or 'none'}; knows CUT: "
                       f"{', '.join(knows) or 'nobody'}; can learn CUT: {', '.join(can) or 'nobody'})")
                # 피드백(game1): PARAS 가 이미 CUT 을 아는데 쓰레기통 체육관에서 'learn forget CUT' 만 6번 반복.
                # 배울 게 없으면 공략의 RIGHT NOW 목표로 대신 간다 (막힌 walk 와 같은 방식)
                # 피드백(game3): 3F 에선 공략 문장의 예시 'go_to VictoryRoad_2F' 로 내려가고, 2F 에선 바위 밀기가 3F 로
                # 올려 보내 사다리만 오르내림 -> 챔피언로드에선 바위/훈련 계획을 먼저
                road = self._victory_road_hook() if kanto_road(st.map_name) else ""
                if road:
                    return f"(nothing to learn, so went on with the Victory Road plan) {road} ({why})"
                guided = self._guided_now()
                if guided:
                    # 피드백(game1 STUCK): 앞의 긴 'nothing to learn (가방 목록...)' 때문에 피드백 120자에 go_to 결과가 안 보임
                    # -> 결과를 앞에, 이유를 뒤에
                    return f"Nothing to learn, so went to {guided} as the plan says: " + self.go_and_act(guided) + f" ({why})"
                # 피드백(game4 STUCK): 챔피언로드 1F 에서 'learn forget STRENGTH' 54번. 사다리는 퍼즐 뒤라 경로가 없어
                # 공략 목표를 못 찾음 -> 바위 밀기를 대신 돌린다
                road = self._victory_road_hook()
                if road:
                    return "(nothing to learn: STRENGTH is already known, so went on pushing the boulders) " + road
                raise ValueError(f"nothing to learn [{getattr(self, '_guided_dbg', '')}] " + why[len("nothing to learn"):]
                                 + ". Only HM01 CUT can be taught with this tool.")
            if st.in_battle and st.battle_player and st.battle_enemy:
                # 피드백(game3 STUCK, 시바 방): GRAVELER 로 바뀐 뒤 'learn forget MUD SPORT' 만 6번 -> 배울 게 없으면 최선 기술로 싸운다
                from .advisor import _move_scores, types_of
                scores = _move_scores(st.battle_player, types_of(st.battle_enemy), st.battle_enemy)
                usable = [x for x in scores if x[0] > 0]
                if usable:
                    best = max(usable)[2]
                    return f"(no Pokemon is waiting to learn a move, so fought with the best move {best}) " + self.do_fight(best)
            raise ValueError("no Pokemon is waiting to learn a new move right now. Press A to read the text.")
        return self._learn(mon, mid, forget, st)

    def _learn(self, mon, mid: int, forget: str, st) -> str:
        """'기술을 지우고 배울까?' 에 답한다. forget = 지울 기술, BEST (조언이 고름), NONE (안 배움)"""
        from .advisor import _forget_choice, next_gym
        from .gamedata import MOVES
        # 피드백(game2): IVYSAUR Lv29 가 SWEET SCENT 를 거절한 뒤에도 레벨이 그대로라 계속 '배우려는 중' 으로 보여
        # 상대를 쓰러뜨릴 때마다 learn 버튼을 누름 -> 한 번 답한 (종, 레벨, 기술) 은 다시 묻지 않는다
        self._learn_answered.add((mon.species_id, mon.level, mid))
        new = MOVES[mid][0]
        want = plain(forget)
        if want in ("NONE", "NO", "KEEP", "SKIP"):
            choice = None
        elif want in ("BEST", "AUTO", "YES", ""):
            choice = _forget_choice(mon, mid, next_gym(st))
        else:
            slot = next((i for i, mv in enumerate(mon.moves) if plain(mv.name) == want), None)
            if slot is None:
                names = ", ".join(mv.name for mv in mon.moves)
                raise ValueError(f"'{forget}' is not one of {mon.species}'s moves ({names}). Use one of them, "
                                 "BEST (let the advice choose) or NONE (do not learn).")
            choice = (mon.moves[slot].name, slot)
        if choice is None:
            # pret battle_script_commands.c Cmd_yesnoboxlearnmove / Cmd_yesnoboxstoplearningmove: 두 질문 모두 커서가
            # YES 에서 시작하고 B = NO 라 서로를 부른다. 피드백(game4): 예전 'DOWN, A, A, A' 는 다음 질문의 글이 찍히는
            # 동안 A 가 묻혀 'Delete?' <-> 'Stop?' 를 오가며 SYNTHESIS 에서 6번 반복. B(=NO) 다음 충분히 기다려 A(=YES):
            # 'Delete?' 에서 시작하면 'Stop? YES' 로 끝, 'Delete?' 에 YES 가 눌려 기술 고르는 화면이 열리면 B 로 닫고
            # (= 고르지 않음 -> 'Stop?') A
            cb = self.mem.u32(G_MAIN_CB2)
            self.bridge.press("B", hold=6, wait=150)
            self.bridge.press("A", hold=6, wait=150)
            if self.mem.u32(G_MAIN_CB2) != cb:
                self.bridge.press("B", hold=6, wait=180)
                self.bridge.press("A", hold=6, wait=150)
            return f"{mon.species} did not learn {new} (its current moves are better). Press A to continue."
        name, slot = choice
        # 피드백(game1): BULBASAUR 가 GROWL 대신 TACKLE 을 잊음 (POISON POWDER). YES 뒤 화면이 바뀌는(페이드) 동안
        # DOWN 이 묻혀 커서가 첫 칸에 남았음 -> 기술 화면(콜백)이 바뀐 걸 보고 조금 더 기다린 뒤 커서를 움직인다
        cb = self.mem.u32(G_MAIN_CB2)
        self.bridge.press("A", hold=6, wait=60)          # YES -> 기술 고르는 화면
        for _ in range(8):
            if self.mem.u32(G_MAIN_CB2) != cb:
                break
            self.bridge.wait(20)
        self.bridge.wait(45)
        for _ in range(slot):
            self.bridge.press("DOWN", hold=4, wait=16)
        self.bridge.press("A", hold=6, wait=60)
        for _ in range(3):                               # '1, 2, and... Poof!' 글
            self.bridge.press("A", hold=6, wait=40)
        after = self.mem.state()
        mons = ([after.battle_player] if after.battle_player else []) + list(after.party)
        if any(m.species_id == mon.species_id and mid in {mv.id for mv in m.moves} for m in mons):
            return f"{mon.species} forgot {name} and learned {new}."
        return (f"Tried to make {mon.species} forget {name} for {new}, but it is not confirmed yet. If the move "
                "list is still open press B; press A to read the text.")
