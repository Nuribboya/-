"""기술을 더 얻으러 들르는 길 (에메랄드): 해변의 하트비늘 줍기, 놓친 기술 되찾기, 집에서 주는 기술머신 받기.

피드백(game2/3/4): 진화 때 놓친 두번치기와 머드숏. 기술 가르치기 화면은 pret move_relearner.c 의 상태 번호와 목록을 그대로 읽는다.
"""

from __future__ import annotations

from . import lessons_emerald as L
from . import thrift_emerald as thrift
from .agent_common import *  # noqa: F401,F403
from .agent_hoenn_hands import HoennHands
from .rom import R

LIST_READY = (4, 6)              # MENU_STATE_IDLE_BATTLE_MODE / IDLE_CONTEST_MODE: 기술 목록에서 고르는 중

NURSE = (7, 4)                   # 호연의 포켓몬센터는 모두 같은 모양: 카운터 앞, 위를 보고 말을 건다
NURSES = {"EverGrandeCity_PokemonLeague_1F": (3, 4)}         # 리그 건물의 간호사만 다른 자리


class TutorMixin(HoennHands):
    def _tutor_stop(self, st) -> str:
        """지금 맵에서 할 것이 있으면 하고, 한 일을 돌려준다 (없으면 '')"""
        from . import guide
        if (ball := L.BALLS.get(st.map_name)) and not st.story.get(ball[1]) and st.map_name not in L.GAVE_UP:
            return self._take_ball(*ball)
        if st.map_name not in ("Route109", L.TUTOR, *(g[0] for g in L.GIFTS.values())) or guide._hurt(st):
            return ""
        if st.map_name == "Route109":
            return self._dig_scale(st)
        if st.map_name == L.TUTOR and L.TUTOR not in L.GAVE_UP and L.scales(st) and (todo := L.lessons(st)):
            return self._relearn(st, *todo[0][1:])
        for house, spot, flag, what in L.GIFTS.values():
            if st.map_name == house and house not in L.GAVE_UP and not st.story.get(flag):
                self._talk_through(spot)
                if self.mem.state().story.get(flag):
                    return f"received {what}"
                self._tutor_fail(house)
        return ""

    OLD_LADY = {(5, 3): "RIGHT", (6, 4): "UP", (7, 3): "LEFT"}       # 할머니 (6,3) 옆
    BEDSIDE = {(2, 2): "LEFT", (2, 3): "LEFT"}

    def _rest_in_bed(self, st) -> str:
        """날씨연구소 1층의 침대: 센터가 먼 곳에서 공짜로 모두 회복한다. 조금만 다쳤어도 위층의 아쿠아단에게 가기 전에 눕는다"""
        from .story_emerald import BED
        whole = lambda s: all(m.hp >= m.max_hp * 0.9 for m in s.party)
        spot = next((t for t in self.BEDSIDE if t in (getattr(self.mem, "reach", None) or {})), None) if st.map_name == BED else None
        if spot is None or whole(st) or self._spent("bed", 3):
            return ""
        self._count("bed")
        if not self._walk_reach(spot):
            return "met someone on the way to the bed" if self.mem.state().in_battle else ""
        self.bridge.press(self.BEDSIDE[spot], hold=6, wait=20)
        self.bridge.press("A", hold=6, wait=40)
        self._read_on(60)
        if not whole(self.mem.state()):
            return ""
        self._step_tries.pop("bed", None)
        return "slept in the bed of the Weather Institute: the whole team is healed"

    def _rest_at_the_old_lady(self, st) -> str:
        """111번도로 북쪽의 쉼터. 회복한 뒤 '더 쉬겠냐' 는 물음에 A 를 누르면 끝없이 다시 쉬므로 B 로 나온다"""
        from .story_emerald import REST, unrested
        if st.map_name != REST or not unrested(st) or self._spent("rest", 3):
            return ""
        reach = getattr(self.mem, "reach", None) or {}
        spot = next((t for t in self.OLD_LADY if t in reach or t == (st.x, st.y)), None)
        if spot is None or not self._walk_reach(spot):
            return ""
        self._count("rest")
        self.bridge.press(self.OLD_LADY[spot], hold=6, wait=20)
        healed = self._press_while_not(lambda: not unrested(self.mem.state()), ("A",), 30)
        self._press_while_not(lambda: not self._locked(), ("B",), 30)
        if not healed:
            return ""
        self._step_tries.pop("rest", None)
        return "rested at the old lady's house: the whole team is healed for free"

    def _show_kecleon(self, st) -> str:
        """검방울시티 체육관 앞 다리 (25,8) 을 막은 투명한 켈리몬: 데봉스코프를 받은 뒤 위에서 말을 걸고 YES 면 달아난다
        (pret FortreeCity scripts.inc: 배틀은 없다)"""
        if st.map_name != "FortreeCity" or not st.story.get("scope") or st.story.get("kecleon_fled") or "Feather" in st.badges \
                or self._spent("kecleon", 5) or not self._walk_reach((25, 7)):
            return ""
        self._count("kecleon")
        self.bridge.press("DOWN", hold=6, wait=20)
        self.bridge.press("A", hold=6, wait=40)
        self._read_on(60)
        return "used the Devon Scope: the invisible Kecleon ran away and the bridge to the Gym is open" \
            if self.mem.state().story.get("kecleon_fled") else ""

    def _meet_stern(self, st) -> str:
        """잿빛시티 항구 문 (28,12) 앞에서 인터뷰 중인 스턴 선장 (28,13): 말을 걸면 함께 항구로 들어간다 (pret SlateportCity scripts.inc)"""
        if st.map_name != "SlateportCity" or st.story.get("slateport") != 1 or self._spent("stern", 5):
            return ""
        self._count("stern")
        self._talk_through((28, 13))
        inside = lambda: self._here() == "SlateportCity_Harbor"
        self._press_while_not(lambda: inside() or not self._locked(), ("A",), 200)
        self.bridge.wait(60)
        return "met Captain Stern and followed him into the harbor" if inside() else ""

    def _item_menu(self, st, slot: int) -> bool:
        """START -> POKeMON -> 그 포켓몬 -> ITEM: GIVE / TAKE / CANCEL 이 뜬다. 포켓몬 화면이 안 열렸으면 False"""
        self._open_party_slot(st, slot)
        if self._menu_shown() == "the map":
            return False
        self._tap("A", 40)
        for _ in range(2 + sum(1 for mv in st.party[slot].moves if mv.id in self.FIELD_MOVE_IDS)):      # SUMMARY, 필드 기술, SWITCH 다음이 ITEM
            self._tap("DOWN", 8)
        self._tap("A", 40)
        return True

    SHARE_GAP = 3

    def _take_share(self, st) -> str:
        """훈련 중에 학습장치를 지닌 포켓몬이 먼저 다 컸으면 떼어 낸다 (ITEM -> TAKE). 이어서 _hold_share 가 아직 못 큰 쪽에게 준다.
        훈련 중이 아니면 가장 낮은 포켓몬보다 SHARE_GAP 넘게 컸을 때. 피드백 1/2 18:20 (game1): 나무킹 39 가 계속 지녀 갱도라와 하리뭉은 36 에 머물렀다"""
        from . import entry_plan as p
        stage = self._stage_key(st)
        slot = next((i for i, m in enumerate(st.party) if getattr(m, "item", 0) == p.EXP_SHARE), None)
        if slot is None or not p.small() or self._spent("unshare", 4) or self._locked():
            return ""
        if p.drill(st, stage):
            done = st.party[slot] not in p.low(st, stage)
        else:
            to = p.share_slot(st, stage)
            done = to is not None and to != slot and st.party[slot].level - st.party[to].level >= self.SHARE_GAP
        if not done:
            return ""
        self._count("unshare")
        if self._item_menu(st, slot):
            self._tap("DOWN", 8)
            self._tap("A", 180)                                 # TAKE: 'Received the EXP. SHARE from ...'
        for _ in range(6):
            self._tap("B", 40)
        now = self.mem.state()
        if any(getattr(m, "item", 0) == p.EXP_SHARE for m in now.party):
            return ""
        self._step_tries.pop("share", None)
        self._step_tries.pop("unshare", None)                   # 실패만 센다
        return f"took the EXP. SHARE from {st.party[slot].species} (it is trained enough)" + (f"; {gave}" if (gave := self._hold_share(now)) else "")

    def _hold_share(self, st) -> str:
        """가방의 학습장치를 3마리 중 가장 낮은 포켓몬에게 지니게 한다 (START -> POKeMON -> 그 포켓몬 -> ITEM -> GIVE -> 가방)"""
        from . import entry_plan as p
        items = [n for n, q in (getattr(st, "bag", None) or {}).get("Items", []) if q]
        if "EXP. SHARE" not in items or not p.small() or self._spent("share", 3) or self._locked():
            return ""
        slot = p.share_slot(st, self._stage_key(st))
        if slot is None:
            return ""
        self._count("share")
        ok = self._give_item(st, slot, items.index("EXP. SHARE"), p.EXP_SHARE)
        return f"gave the EXP. SHARE to {st.party[slot].species}: it gets half of the EXP from every battle" if ok else ""

    def _give_item(self, st, slot: int, place: int, item: int) -> bool:
        """가방의 도구 칸 place 번째 것을 그 포켓몬에게 지니게 한다. item = 도구 번호 (지녔는지 확인)"""
        if self._item_menu(st, slot):
            self._tap("A", 60)                                  # GIVE
            for _ in range(10):
                if self._bag_open():
                    break
                self.bridge.wait(20)
            if self._bag_open() and self._aim_bag(self.BAG_POCKET_INDEX["Items"], place):
                self._tap("A", 180)                             # 파티 화면으로 돌아와 '... was given the EXP. SHARE to hold'
                self._tap("A", 60)                              # 다른 것을 지니고 있었으면 '바꿀까?' 에 YES
        for _ in range(6):
            self._tap("B", 40)
        now = self.mem.state().party
        return len(now) > slot and now[slot].item == item

    def _visit_mom(self, st) -> str:
        """엄마에게서 부적금화를 받는다. 첫 번째는 포켓내비에 번호를 적어 주고, 그다음에 준다 (pret players_house.inc)"""
        house, spot = thrift.home(st)
        if st.map_name != house or not thrift.coin_due(st) or self._locked():
            return ""
        for _ in range(3):
            self._touch(spot, 60)
            if self.mem.state().story.get("coin"):
                return "Mom gave the AMULET COIN: it doubles the prize money of its holder's battles"
        self._count("mom")
        if self._spent("mom", 3):
            L.GAVE_UP.add(thrift.COIN)
        return ""

    def _hold_coin(self, st) -> str:
        """가방의 부적금화를 가장 자주 앞에 서는 주력에게"""
        items = [n for n, q in (getattr(st, "bag", None) or {}).get("Items", []) if q]
        if thrift.COIN not in items or not entry_plan.small() or self._spent("coin", 4) or self._locked() or (slot := thrift.coin_slot(st)) is None:
            return ""
        self._count("coin")
        ok = self._give_item(st, slot, items.index(thrift.COIN), thrift.COIN_ID)
        return f"gave the AMULET COIN to {st.party[slot].species}: prize money is doubled when it battles" if ok else ""

    def _plan_challenge(self, st) -> str:
        """리그 건물: 이번 도전에서 약을 쓸지 아낄지 적어 둔다. 하는 일은 없다"""
        if st.map_name == "EverGrandeCity_PokemonLeague_1F":
            thrift.decide(st, self.workdir)
        return ""

    def _fly_ahead(self, st) -> str:
        """먼 목적지는 가까운 마을까지 난다 (story_emerald.fly_to). 같은 마을로는 10분에 한 번만"""
        from .story_emerald import CROSSED, cross_again, fly_to
        if self._can_fly(st) is None:
            return ""
        if st.map_name == "EverGrandeCity" and cross_again(st):
            entry_plan.hunted(self.workdir, CROSSED)
            return self.do_fly("EverGrandeCity", south=True)
        if not (town := fly_to(st)):
            return ""
        flown = self.__dict__.setdefault("_flown", {})
        if time.time() - flown.get(town, 0) < 600:
            return ""
        flown[town] = time.time()
        return self.do_fly(town)

    def _step_on(self, st) -> str:
        """밟아야 시작되는 장면 (story_emerald.STEP_ON): 그 칸까지 걷고 대사를 넘긴다. 다섯 번 해도 아무 일이 없으면 모델에게 맡긴다"""
        from . import guide
        from .story_emerald import STEP_ON, current
        stage = current(st)[1]
        if stage and stage.key == "strength" and st.map_name == "RusturfTunnel" and not guide._hurt(st):
            return self._open_tunnel()
        where, tiles = STEP_ON.get(stage.key if stage else "", ("", ()))
        reach = getattr(self.mem, "reach", None) or {}
        tile = next((t for t in tiles if t in reach), None)
        if where == "JaggedPass" and st.story.get("jagged") != 1:
            return ""                                       # 2 = 입구가 이미 열렸다
        if where == "MtChimney" and any(str(line).startswith("Maxie") for line in st.nearby):
            return ""                                       # 이미 보인다: go_to Maxie
        if where == "MossdeepCity" and st.story.get("mossdeep") != 1:
            return ""                                       # 2 = 마그마단이 우주센터로 들어갔다
        if st.map_name != where or tile is None or self._spent(where, 5) or guide._hurt(st):
            return ""
        self._count(where)
        there = self._walk_reach(tile)
        self.bridge.wait(30)
        in_battle = lambda: self.mem.state().in_battle
        locked = self._locked()
        if locked:
            self._press_while_not(lambda: not self._locked() or in_battle(), ("A",), 200)
        if not there and in_battle():
            self._count(where, -1)                             # 먼 길에서 야생이나 트레이너를 만난 것은 실패로 세지 않는다
        if not locked:
            return ""
        return "walked up and watched what happened" if there or in_battle() else "met someone on the way"

    def _tell_wallace(self, st) -> str:
        """각성의 사당: 윤진이 레쿠쟈가 있는 곳을 묻는다. 답은 셋째 (SKY PILLAR), 첫째와 둘째를 고르면 다시 묻기만 한다
        (pret CaveOfOrigin_B1F_EventScript_WheresRayquaza)"""
        told = lambda: self._story_var("sootopolis") >= 3
        if st.map_name != "CaveOfOrigin_B1F" or st.in_battle or told() or self._spent("wallace", 5):
            return ""
        locked = self._locked
        if not locked():
            self.do_go_to("Wallace")
            self.bridge.wait(20)
            if not locked():
                self.bridge.press("A", hold=6, wait=30)
        for _ in range(150):
            if told() and not locked():
                return "told Wallace where Rayquaza sleeps: the SKY PILLAR"
            if not locked():
                break
            self.bridge.press(self._choice_key(2), hold=6, wait=30)
        self._count("wallace")
        return ""

    def _free_wallace(self, st) -> str:
        """레쿠쟈가 다녀간 루네시티 (상태 5): 마적과 아강이 둘 다 떠나야 윤진이 폭포오르기를 준다. 피드백 17:56 (game4): 안내는 마적인데
        윤진에게만 세 번 말을 걸었다. 자리는 pret SootopolisCity_EventScript_SetBattleSpectators / SetOutsideGymObjPos"""
        story = lambda: self.mem.state().story
        if st.map_name != "SootopolisCity" or st.in_battle or st.story.get("sootopolis") != 5 or st.story.get("hm_waterfall") \
                or self._spent("teams", 5) or self._locked():
            return ""
        for flag, spot in (("met_maxie", (33, 35)), ("met_archie", (34, 35))):
            if not (story().get(flag) or story().get("teams_left")):
                self._touch(spot, 60)
        if story().get("teams_left"):
            self.bridge.wait(60)                                # 두 사람이 떠나며 화면이 바뀐다
            self.mem.state()
            self._touch((31, 33), 60)
        if story().get("hm_waterfall"):
            return "Maxie and Archie left, and Wallace gave HM07 WATERFALL"
        self._count("teams")
        return ""

    def _second_seat(self, st) -> str:
        """2:2 에는 앞의 두 마리가 나간다. 피드백(110번도로, 네 판 모두): 길 여는 지그제구리 Lv8 이 둘째 칸이라 거의 혼자 싸웠다 ->
        둘째 칸도 키우는 포켓몬으로 (START -> POKeMON -> 그 포켓몬 -> SWITCH -> 둘째 칸)"""
        from . import entry_plan as p
        ours = lambda m: p.line_of(m.species_id) in p.WANT and m.hp > 0
        best = p.seat(st, self._stage_key(st), 1) if p.SEATS and getattr(st, "story", None) and not p.drill(st, self._stage_key(st)) else None
        if R.name != "emerald" or not p.small() or len(st.party) < 3 or not ours(st.party[0]) \
                or (best in (0, 1) if best is not None else ours(st.party[1])) \
                or self.__dict__.get("_seat_fails", 0) >= 3:
            return ""
        slot, mon = max(((i, m) for i, m in enumerate(st.party) if i > 1 and ours(m)), key=lambda im: im[1].level, default=(0, None))
        if best is not None:
            slot, mon = best, st.party[best]
        if not slot:
            return ""
        self._open_party_slot(st, slot)
        if self._menu_shown() != "the map":
            self._tap("A", 40)
            for _ in range(1 + sum(1 for mv in mon.moves if mv.id in self.FIELD_MOVE_IDS)):
                self._tap("DOWN", 8)
            for key, wait in (("A", 40), ("LEFT", 12), ("DOWN", 12), ("A", 120)):
                self._tap(key, wait)
        for _ in range(4):
            self._tap("B", 40)
        after = self.mem.state().party
        ok = len(after) > 1 and (after[1].species_id, after[1].level) == (mon.species_id, mon.level)
        self._seat_fails = 0 if ok else self.__dict__.get("_seat_fails", 0) + 1
        return f"({mon.species} Lv{mon.level} was put second for double battles) " if ok else ""

    STEVEN = {"MossdeepCity_SpaceCenter_2F": ("space", "dive"), "MossdeepCity_StevensHouse": ("dive", "kyogre"),
              # 아강을 이긴 뒤부터 레쿠쟈가 다녀갈 때까지: 저절로 시작되는 긴 장면들 (pret data/maps/*/scripts.inc OnFrame)
              "SeafloorCavern_Room9": ("kyogre", "origin"), "Route128": ("origin",), "SkyPillar_Outside": ("rayquaza",),
              "SkyPillar_Top": ("rayquaza", "waterfall"), "SootopolisCity": ("origin", "rayquaza", "waterfall", "juan")}

    def _steven_scene(self, st) -> str:
        """우주센터 2층, 성호의 집, 128번수로, 하늘기둥, 루네시티: 들어가면 저절로 시작되고 배틀 셋을 거쳐 이어지는 장면. 배틀이 시작되거나 끝날 때까지 넘긴다"""
        from .story_emerald import current
        stage = current(st)[1]
        if st.in_battle or not stage or stage.key not in self.STEVEN.get(st.map_name, ()) or not (self._choosing() or self._held()):
            return ""
        locked = lambda: self._locked() or self._choosing()
        picked = ""
        for _ in range(250):
            if not locked() or self.mem.state().in_battle:
                break
            if self._choosing():
                picked = self._choose_three() or picked
            else:
                self.bridge.press("A", hold=6, wait=30)
        return ("went on with the scene" + (f" and chose {picked} to fight beside Steven" if picked else "")
                + (": the BATTLE started, use fight" if self.mem.state().in_battle else ""))

    def _choosing(self) -> bool:
        """함께 싸울 세 마리를 고르는 화면인지 (pret PARTY_MENU_TYPE_CHOOSE_HALF)"""
        try:
            return R.name == "emerald" and self.mem.u8(self.G_PARTY_MENU + 8) & 15 == 4 and self._party_open()
        except Exception:
            return False

    def _choose_three(self) -> str:
        """성호와 함께 싸울 세 마리: 레벨이 높은 차례로 A -> ENTER, 다 골랐으면 START (CONFIRM) -> A. 여기서 A 만 누르면
        같은 포켓몬을 넣었다 뺐다만 한다 (CursorCb_Enter / CursorCb_NoEntry)"""
        order = lambda: [self.mem.u8(R.CHOSEN_ORDER + i) for i in range(3)]
        party = self.mem.state().party
        want = sorted((i for i, m in enumerate(party) if m.hp > 0), key=lambda i: (-party[i].level, i))[:3]
        self.bridge.wait(30)
        for slot in want:
            for _ in range(3):
                if slot + 1 in order():
                    break
                self._party_cursor_fix(slot)
                self._tap("A", 30)
                self._tap("A", 40)
        self._tap("START", 20)
        self._tap("A", 120)
        return ", ".join(party[i].species for i in want)

    ASKS = ("origin",)          # 고를 답이 정해져 있는 장면은 (윤진: SKY PILLAR) A 만 눌러 넘기지 않는다

    HALL_CLERK = (16, 4)        # 리그 건물의 점원 앞

    def _hear_scene(self) -> str:
        """이야기가 지금 벌어지는 맵에서 말을 걸었으면 배틀이 시작되거나 다시 걸을 수 있을 때까지 글을 넘긴다.
        피드백(game1, 해양박물관): 'go_to Captain Stern' 한 번에 글 한 장씩, 장면 하나에 30분"""
        if R.name != "emerald" or not self._locked():
            return ""
        from .story_emerald import LEAGUE_HALL, LEAGUE_ROOMS, current
        st = self.mem.state()
        if st.map_name == "Route101" and not st.party:
            # 피드백 16:29 (2회차, 네 판 모두): 털보박사의 가방에 말을 건 뒤 A 로 넘기다가 가운데의 아차모를 골라 버렸다
            return f" {done}." if (done := self._take_starter()) else ""
        if (st.map_name.endswith("_PokemonCenter_1F") or st.map_name in NURSES) and not st.in_battle \
                and (st.x, st.y) == NURSES.get(st.map_name, NURSE):
            # 피드백 15:11 (game4): 회복 한 번에 'go_to Nurse' 를 세 번, 나가는 길에도 대사가 남아 있었다 (한 번 생각에 10초)
            self._read_on(60)
            whole = all(m.hp == m.max_hp for m in self.mem.state().party)
            return " The Nurse healed your whole team." if whole else ""
        stage = current(st)[1]
        if st.map_name == LEAGUE_HALL and (st.x, st.y) == self.HALL_CLERK and not st.in_battle:
            # 피드백 18:16 (game1): 점원에게 말을 건 것을 장면으로 보고 A 만 눌러, 목록 맨 위의 하이퍼볼을 45개 ($54000) 샀다
            self._press_while_not(lambda: not self._locked(), ("B",), 20, wait=40)
            plan = self._planned_buy(self.mem.state())
            return " " + self.do_buy(plan[1], plan[0]) if plan else " There is nothing more to buy, so the shop was closed."
        if st.map_name in self.STEVEN:
            return f" {done}." if (done := self._steven_scene(st)) else ""
        here = stage is not None and (st.map_name in stage.at or stage.key == "league" and st.map_name in (*LEAGUE_ROOMS, LEAGUE_HALL))
        hall = lambda now: now.map_name.endswith("_HallOfFame")          # 여기서 A 는 전당 화면을 닫는다 -> agent_events._hall_of_fame 이 B 로
        if st.in_battle or not here or stage.key in self.ASKS or hall(st):
            return ""
        in_battle = lambda: self.mem.state().in_battle
        self._press_while_not(lambda: not self._locked() or (now := self.mem.state()).in_battle or hall(now), ("A",), 200)
        return " Pressed A through the scene: " + ("the BATTLE started, use fight." if in_battle() else
                                                     "it still goes on." if self._locked() else "it is over.")

    def _tutor_fail(self, what) -> None:
        fails = self.__dict__.setdefault("_tutor_fails", {})
        fails[what] = fails.get(what, 0) + 1
        if fails[what] >= 3:
            L.GAVE_UP.add(what)

    def _dig_scale(self, st) -> str:
        """해변의 하트비늘: 되찾을 기술 수만큼만, 옆 칸에서 그쪽을 보고 A (숨은 도구는 밟는 것이 아니라 바라보는 것)"""
        if L.scales(st) >= len(L.lessons(st)):
            return ""
        sb1 = self.mem.u32(R.SAVE_BLOCK1_PTR)
        ways = [w for spot, flag in L.SCALES.items() if spot not in L.GAVE_UP and not self.mem.flag(sb1, flag) for w in self._beside(spot)]
        if not ways:
            return ""
        spot = min(ways)[3]
        if self._touch(spot) and self.mem.flag(sb1, L.SCALES[spot]):
            return "dug up a HEART SCALE hidden in the sand (a move tutor wants it)"
        if not self.mem.state().in_battle:                     # 트레이너에게 걸린 것은 실패로 치지 않는다
            self._tutor_fail(spot)
        return ""

    def _take_ball(self, spot: tuple, flag: str, what: str) -> str:
        if self._touch(spot) and self.mem.state().story.get(flag):
            return f"picked up {what}"
        if not self.mem.state().in_battle:
            self._tutor_fail(self._here())
        return ""

    def _relearn(self, st, slot: int, mid: int, drop: int) -> str:
        """기술 가르치기: 대사 -> 파티에서 slot -> 목록에서 mid -> 지울 칸 drop. 화면마다 지금 상태를 읽고 누른다"""
        from .gamedata import MOVES
        mon, old = st.party[slot], st.party[slot].moves[drop].name
        locked = self._locked
        tap = lambda key, wait=30: self.bridge.press(key, hold=6, wait=wait)
        self.do_go_to(f"person at x={L.TUTOR_AT[0]}, y={L.TUTOR_AT[1]}")
        self.bridge.wait(20)
        chose = asked = talked = False                         # 파티에서 골랐는지, 목록에서 골랐는지, 말이 걸렸는지
        for i in range(220):
            talked = talked or locked()
            cb = self._cb2()
            if cb in self.CB2_PARTY:
                if not self._party_open():
                    continue
                self.bridge.wait(30)                           # 밝아지는 동안 누른 것은 사라진다
                if chose:
                    tap("B", 60)                               # 두 번째로 묻는다 = 안 됐다. 아무도 안 고르고 나간다
                    continue
                self._party_cursor_fix(slot, force=True)
                if self.mem.u8(self.G_PARTY_MENU + 9) == slot:
                    tap("A", 60)
                    chose = self._cb2() not in self.CB2_PARTY
            elif cb == R.CB2_RELEARN:
                chose = True
                self._relearn_key(mid, asked, tap)
                asked = asked or self._relearn_state() in (8, 9)
            elif cb == self.CB2_SUMMARY:
                self._teach_forget(drop, 0)
            elif not locked() and (talked or i > 5):
                break
            else:
                tap("A")
        if any(mv.id == mid for mv in self.mem.state().party[slot].moves):
            return f"{mon.species} remembered {MOVES[mid][0]} and forgot {old} (move tutor, one HEART SCALE)"
        self._tutor_fail(L.TUTOR)
        return ""

    def _relearn_state(self) -> int:
        at = self.mem.u32(R.RELEARN)
        return self.mem.u8(at) if 0x02000000 <= at < 0x02040000 else -1

    def _relearn_key(self, mid: int, asked: bool, tap) -> None:
        """목록 화면에서 지금 누를 것. 목록 = sMoveRelearnerStruct 의 menuItems (+0x48, 8바이트씩, +4 가 기술 번호), 개수 +0x110"""
        if self._relearn_state() not in LIST_READY:
            tap("A")                                           # 물음은 모두 YES 에서 시작한다
            return
        at = self.mem.u32(R.RELEARN)
        ids = [self.mem.u32(at + 0x48 + 8 * k + 4) for k in range(min(25, self.mem.u8(at + 0x110)))]
        if asked or mid not in ids:
            tap("B")                                           # 한 번 골랐는데 다시 목록이면 그만둔다
            return
        cur = self.mem.u16(R.RELEARN_MENU) + self.mem.u16(R.RELEARN_MENU + 2)
        tap("A" if cur == ids.index(mid) else "DOWN" if cur < ids.index(mid) else "UP", 12)
