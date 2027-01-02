"""앞을 내다보고 싸우기 (에메랄드의 사천왕전, 관장전, 라이벌전 같은 센 배틀. 세 마리 팀의 1:1): 지금 장면을 메모리에서 읽어 duel 에 옮기고, 남은 배틀을 여러 번 끝까지 쳐 봐서
가장 자주 이기는 행동을 누른다. 기술, 약, 기력의조각, 능력을 올리는 도구, 교체, 쓰러진 자리에 내보낼 포켓몬까지 모두 여기서 고른다.

모의전 (12/29, 게임2, 레벨 53/53/56, 약 48개와 조각 17개): 다섯 방을 이어서 이긴 비율이 정해 둔 규칙으로는 6%, 이렇게 고르면 65%.
장면을 못 읽거나 계산이 실패하면 예전 규칙 (agent_boost, agent_items) 으로 싸운다.
"""

from __future__ import annotations

from . import entry_plan
from .agent_common import *  # noqa: F401,F403
from .chatplay import ODDS, put_json
from .firered import BATTLE_MON_SIZE, G_BATTLE_MONS, G_ENEMY_PARTY, POKEMON_SIZE

HOLDS = {142: "SITRUS", 141: "LUM", 134: "CHESTO", 200: "LEFTOVERS", 139: "ORAN"}          # 배틀에서 스스로 쓰는 지닌 도구
STRONG = 120                          # 이만큼은 채워야 배틀에서 쓸 약으로 센다 (고급상처약은 200)
WEAK = 20                             # 사천왕이 아닌 곳에서는 상처약부터 센다
FOE_HEALS = {13: 20, 22: 50, 21: 200, 20: 9999, 19: 9999}      # 상대 트레이너의 약: 도구 번호 -> 채우는 HP
CURE = "FULL HEAL"
WISH_WEATHER = 0x28                   # pret struct WishFutureKnock.weatherDuration
SCREENS = ((1, 0, "SIDE_STATUS_REFLECT"), (2, 2, "SIDE_STATUS_LIGHTSCREEN"), (0x20, 6, "SIDE_STATUS_SAFEGUARD"))     # 비트, SideTimer 의 자리


class AheadMixin:
    AHEAD_SECONDS = 1.5               # 한 번 고르는 데 쓸 시간. AI 모델의 답은 6~10초 걸린다
    AHEAD_REST, AHEAD_PAUSE = 600, 20 # 계산이 세 번 이어서 실패하면, 한 번 실패했거나 눌러도 안 되면 이만큼 (초) 예전 규칙으로

    def _looks_ahead(self, st) -> bool:
        """앞을 내다보고 고를 배틀인지"""
        kind = getattr(st, "battle_kind", "") or ""
        return ((self._league_three(st) or self._big_battle(st)) and bool(getattr(st, "in_battle", False)) and "trainer" in kind and "double" not in kind
                and time.monotonic() >= self.__dict__.get("_ahead_off", 0))

    @staticmethod
    def _big_battle(st) -> bool:
        """사천왕 말고도 내다볼 배틀: 관장, 라이벌, 마적과 아강, 레벨이 비슷한 다른 트레이너. 모의전: 같은 레벨에서 110번도로 라이벌 22 -> 87%,
        은송 20 -> 80%, 민지 (늪짱이 팀) 60 -> 91%"""
        who = getattr(st, "foe_trainer", 0)
        # 피드백 21:42 (game4): 종길의 제자 (쟝고 26, 칼춤과 베어가르기) 에게 전멸해 $9258 을 잃었다. 규칙 43%, 내다보기 100%
        # -> 가장 센 포켓몬보다 8레벨 넘게 낮지 않은 제자면 내다본다 (약한 제자는 키우는 포켓몬이 싸우게 둔다)
        foe, where = getattr(st, "battle_enemy", None), str(getattr(st, "map_name", ""))
        # 피드백 23:44 (game3): 119번도로의 버섯모 27 한 마리에게 대짱이 36 팀이 전멸해 $11273 을 잃었다. 규칙 72%, 내다보기 100%
        # -> 길의 트레이너도 12레벨 안이면 내다본다 (규칙의 답이 첫 32판을 다 이기면 그대로 하니, 쉬운 배틀은 전과 같다)
        top = max((m.level for m in st.party), default=100)
        pupil = getattr(foe, "level", 0) >= top - (8 if in_gym(where) else 12)
        return R.name == "emerald" and entry_plan.small() and (who in STRONG_TRAINERS or 265 <= who <= 272 or pupil) and not in_league(where)

    # ---- 장면을 옮기기 ----
    def _ahead_duel(self, st):
        """메모리의 배틀 -> duel.Duel (pret include/battle.h 의 구조체들)"""
        import random

        from . import duel as D
        from .advisor import HEAL_HP
        read = self.mem.r.read
        num = lambda at, n=2: int.from_bytes(read(at, n), "little")
        raw, box = read(G_BATTLE_MONS, 2 * BATTLE_MON_SIZE), read(G_ENEMY_PARTY, 6 * POKEMON_SIZE)
        seats = struct.unpack("<2H", read(R.BATTLER_PARTY, 4))
        foes = [m for m in (self.mem.decode_party_mon(box[i:i + POKEMON_SIZE]) for i in range(0, len(box), POKEMON_SIZE)) if m]
        out = (st.battle_player, st.battle_enemy)
        # 피드백 22:05 (game2, 사천왕): 자리 (4, 4) 가 파티와 안 맞아 10분 동안 꺼졌다. 배틀 중 포켓몬 화면이 열려 있는 동안에는 게임이 파티를
        # 화면 순서로 바꿔 놓는다 (pret UpdatePartyToBattleOrder: 싸우는 포켓몬이 첫 칸) -> 적힌 자리부터 보고, 아니면 같은 포켓몬을 찾는다
        same = lambda m, x: (m.species_id, m.level) == (x.species_id, x.level)
        found = [next((i for i in (s, *range(len(mons))) if i < len(mons) and same(mons[i], x)), None) for s, mons, x in zip(seats, (st.party, foes), out)]
        if None in found:
            raise ValueError(f"party places {seats} do not match the battle: {out[0].species} and {out[1].species}")
        seats = tuple(found)
        history = self.mem.u32(self.mem.u32(R.BATTLE_RESOURCES) + 0x18)
        sides = []
        for k, mons in enumerate((st.party, foes)):
            team = [D.Fighter(out[k] if i == seats[k] else m, m.moves) for i, m in enumerate(mons)]
            for i, (f, m) in enumerate(zip(team, mons)):
                f.hold = HOLDS.get(out[k].item if i == seats[k] else m.item, "")
            self._ahead_state(team[seats[k]], raw[k * BATTLE_MON_SIZE:], k, history)
            sides.append(team)
        bag, foe = dict(st.bag.get("Items", ())), out[1]
        fails, stuck = self.__dict__.get("_use_fails", {}), (foe.species_id, foe.max_hp) in self.__dict__.get("_bag_failed", set())
        saved = self._saving(st)
        league = self._league_three(st)
        heals = [(HEAL_HP[n], q) for n, q in bag.items() if HEAL_HP.get(n, 0) >= (STRONG if league else WEAK) and q > 0]
        pots = 0 if saved or stuck else sum(q for _, q in heals)
        revives = 0 if saved or not league else bag.get("REVIVE", 0) + bag.get("MAX REVIVE", 0)
        boosts = {} if saved or not league else {n: bag[n] for n in ("X ATTACK", "X SPECIAL") if bag.get(n) and fails.get(("raise", n, foe.species_id, foe.max_hp), 0) < 2}
        plan = (self._room_plan(st.map_name) or ("", {}))[1]
        plan = {i: plan[line] for i, m in enumerate(st.party) if (line := entry_plan.line_of(m.species_id)) in plan}
        bits = self.mem.u32(R.TRAINERS + 40 * st.foe_trainer + 0x1C)               # struct Trainer.aiFlags
        flags = tuple(n for i, n in enumerate(D.FLAG_BITS) if n and bits >> i & 1) or D.FLAGS
        items = struct.unpack("<4H", read(history + 0x48, 8))
        b = D.Duel(*sides, pots, revives, boosts, sum(map(bool, items)), flags=flags, plan=plan, rng=random.Random(), cures=0 if saved or stuck else bag.get(CURE, 0))
        if not league:                                # 여러 가지 약은 평균으로 친다. 상대도 약한 약을 쓴다
            b.HEAL = sum(h * q for h, q in heals) // max(pots, 1) or b.HEAL
            b.foe_heal = max((FOE_HEALS.get(i, 0) for i in items), default=0) or 9999
        (b.iu, b.jf), b.turn = seats, num(R.BATTLE_RESULTS + 0x13, 1)
        b.foe_max = max(b.foe_items, num(history + 0x50, 1))
        sky = num(R.BATTLE_WEATHER)
        b.sky = "rain" if sky & 7 else "sand" if sky & 0x18 else "sun" if sky & 0x60 else "hail" if sky & 0x80 else ""
        b.sky_left = 0 if not sky or sky & 0x54 else max(1, num(R.WISH_FUTURE + WISH_WEATHER, 1))         # 0x54 = 특성으로 끝나지 않는 날씨
        for k in (0, 1):
            on, left = num(R.SIDE_STATUSES + 2 * k), read(R.SIDE_TIMERS + 12 * k, 8)
            b.screen.update({(k == 0, name): max(1, left[at]) for bit, at, name in SCREENS if on & bit})
        return b

    def _ahead_state(self, f, raw: bytes, k: int, history: int) -> None:
        """나와 있는 포켓몬의 상태 (k = 배틀 자리: 0 우리, 1 상대, 2:2 의 오른쪽은 2 와 3): 잠든 턴, 맹독, 혼란, 앙코르, 트집, 마지막 기술 ..."""
        one, two = struct.unpack_from("<II", raw, 0x4C)
        three = self.mem.u32(R.STATUSES3 + 4 * k)
        d = self.mem.r.read(R.DISABLE_STRUCTS + 0x1C * k, 0x1C)
        num = lambda at: int.from_bytes(self.mem.r.read(at, 2), "little")
        slot = {s.id: i for i, s in enumerate(f.c.skills)}
        barred, encored = struct.unpack_from("<HH", d, 4)
        if one & 7:
            f.status, f.slp = "SLP", one & 7
        if one & 0x80:
            f.status, f.tox = "PSN", (one >> 8 & 15) + 1
        last, used = slot.get(num(R.LAST_MOVES + 2 * k)), struct.unpack("<4H", self.mem.r.read(history + 16 * k, 8))
        v = {"conf": two & 7, "love": two >> 16 & 15, "focus": two >> 20 & 1, "recharge": two >> 22 & 1, "trap": two & 0x0400E000, "curse": two >> 28 & 1,
             "torment": two >> 31, "seed": three >> 2 & 1, "yawn": three >> 11 & 3, "taunt": d[0x13] & 15, "prot": d[8], "first": int(d[0x16] > 0),
             "acted": int(d[0x16] == 1), "lazy": d[0x18] & 1, "trait_seen": self.mem.u8(history + 0x40 + k)}
        f.v = {n: x for n, x in v.items() if x}
        if last is not None:
            f.v["last"] = last
            if three & 0x400C0:                       # 땅속, 하늘, 물속
                f.v["under"] = last + 1
        landed = slot.get(num(R.LAST_LANDED + 2 * (k ^ 1)))
        if landed is not None:
            f.v["landed"] = landed
        if d[0x0B] & 15 and barred in slot:
            f.v["disable"] = [slot[barred], d[0x0B] & 15]
        if d[0x0E] & 15 and encored in slot:
            f.v["encore"] = [slot[encored], d[0x0E] & 15]
        f.v["seen"] = {slot[m] for m in used if m in slot}

    # ---- 고르기 ----
    def _scene(self, st) -> tuple:
        """지금 장면 (그대로면 다시 계산하지 않는다). 턴 수가 있어서, 서로 헛친 턴과 버튼이 안 먹힌 것을 가린다"""
        try:
            turn = self.mem.u8(R.BATTLE_RESULTS + 0x13)
        except Exception:
            turn = 0
        return (st.foe_trainer, turn, len(self.__dict__.get("_bag_failed", ())), sum(self.__dict__.get("_use_fails", {}).values()),
                tuple((m.species_id, m.level, m.hp, m.status, tuple(mv.pp for mv in m.moves)) for m in st.party),
                tuple((m.species_id, m.max_hp, m.hp, m.status, m.stages) for m in (st.battle_player, st.battle_enemy) if m),
                sum(q for _, q in st.bag.get("Items", ())))

    def _think(self, st, kind: str = "", j=None, allowed=None):
        """duel.think 의 답 (Thought). 못 구하면 None 이고, 한동안 예전 규칙으로 싸운다"""
        from . import duel as D
        scene = (self._scene(st), kind, j)
        if self.__dict__.get("_ahead_scene") == scene:
            return self._ahead_thought
        n = self.__dict__.setdefault("_ahead_count", {"turns": 0, "games": 0, "changed": 0})
        how = {"seconds": self.AHEAD_SECONDS, "last": str(st.map_name).endswith("ChampionsRoom") or not self._league_three(st)}
        try:
            b = self._ahead_duel(st)
            t = D.think_send(b, kind, j, allowed, **how) if kind else D.think(b, **how)
            n["turns"], n["games"], n["changed"] = n["turns"] + 1, n["games"] + t.games, n["changed"] + (t.move != t.base)
            self._ahead_fails = 0
        except Exception as e:                        # 장면이 바뀌는 순간일 수 있으니 잠깐 뒤에 다시. 세 번 이어서 안 되면 오래 쉰다
            self._ahead_fails = self.__dict__.get("_ahead_fails", 0) + 1
            t, self._ahead_off = None, time.monotonic() + (self.AHEAD_REST if self._ahead_fails >= 3 else self.AHEAD_PAUSE)
            n["failed"] = f"{type(e).__name__}: {e}"[:160]
        if t and t.games and getattr(self, "workdir", None):      # 방송 화면이 "WIN CHANCE 61%" 로 보여 준다 (show_story.Track.status)
            put_json(self.workdir / ODDS, {"t": time.time(), "trainer": st.foe_trainer, "win": round(t.wins, 3)})
        self._ahead_scene, self._ahead_thought = scene, t
        return t

    @staticmethod
    def _ahead_name(st, move) -> str:
        """행동을 말로"""
        kind, *rest = move
        if kind == "move":
            return st.battle_player.moves[rest[0]].name if rest[0] is not None else "STRUGGLE"
        if kind in ("potion", "cure"):
            return "a potion" if kind == "potion" else CURE
        if kind == "boost":
            return rest[0]
        if rest[0] is None:
            return "staying in"
        return {"revive": "reviving ", "switch": "switching to ", "send": "sending out ", "next": "changing to "}[kind] + st.party[rest[0]].species

    def _ahead_note(self, st, t) -> str:
        """시청자와 AI 모델이 읽을 까닭"""
        if not t.games:
            return ""
        note = f"Played the rest of this battle {t.games} times ahead: {self._ahead_name(st, t.move)} wins {t.wins:.0%}"
        return note + (f", {self._ahead_name(st, t.base)} {t.base_wins:.0%}. " if t.base != t.move else ". ")

    def _odds_note(self) -> str:
        """진 배틀의 기록용: 그 턴에 내다본 승률. 내다보기가 쉬는 동안에는 [rule]"""
        t = self.__dict__.get("_ahead_thought")
        if t is None or not t.games:
            return ""
        return " [rule]" if time.monotonic() < self.__dict__.get("_ahead_off", 0) else f" [{t.wins:.0%}]"

    def _ahead_report(self) -> str:
        """보고서용: 몇 번 내다봤고, 규칙과 다른 답이 몇 번이었는지, 실패한 까닭"""
        n = self.__dict__.get("_ahead_count")
        return "" if not n else (f" | look-ahead: {n['turns']} choices, {n['games']} battles, {n['changed']} times not what the rule says"
                                 + (f", last failure {n['failed']}" if n.get("failed") else ""))

    # ---- 하기 ----
    def _ahead_act(self, st):
        """내다본 행동을 한다. None = 예전 규칙으로, '' = 기술을 고르면 된다 (_raise_slot 에 남겨 두었다), 그 밖에는 한 일"""
        for old in ("_raise_slot", "_raise_note"):
            self.__dict__.pop(old, None)
        me, foe = st.battle_player, st.battle_enemy
        if not self._looks_ahead(st) or not me or not foe or me.hp == 0 or foe.hp == 0:
            return None
        t = self._think(st)
        if t is None or t.move[0] == "move" and t.move[1] is None:
            return None
        same = (self._ahead_scene, t.move)
        self._ahead_again = self.__dict__.get("_ahead_again", 0) + 1 if self.__dict__.get("_ahead_did") == same else 0
        self._ahead_did = same
        if self._ahead_again >= 3:                    # 눌러도 장면이 그대로다: 막혔을 때의 규칙에 맡긴다
            return self._ahead_pause()
        kind, *rest = t.move
        note = self._ahead_note(st, t)
        if kind == "move":
            self._raise_slot, self._raise_note = rest[0], f" ({note.strip(' .')})" if note else ""
            return ""
        if kind in ("potion", "cure"):
            self._drink_now = True
            return note + self.do_heal(CURE if kind == "cure" else self._ahead_potion(st))
        if kind == "revive":
            done = self._league_revive(st, rest[0])
        elif kind == "boost":
            done = self._use_raiser(st, rest[0], 0)
        else:
            done = self._send_out(st, rest[0])
        return note + done if done else self._ahead_pause()

    def _ahead_pause(self) -> None:
        """잠깐 예전 규칙으로 (그동안은 heal 과 switch 도 여기로 돌아오지 않는다)"""
        self._ahead_off = time.monotonic() + self.AHEAD_PAUSE

    @classmethod
    def _ahead_potion(cls, st) -> str:
        """배틀에서 마실 약: 모자란 HP 를 채우는 것 중 가장 약한 것. 다 못 채우면 가장 센 것"""
        from .advisor import HEAL_HP
        me, least = st.battle_player, STRONG if cls._league_three(st) else WEAK
        return min((n for n, q in st.bag.get("Items", ()) if q > 0 and HEAL_HP.get(n, 0) >= least),
                   key=lambda n: (short := HEAL_HP[n] < me.max_hp - me.hp, -HEAL_HP[n] if short else HEAL_HP[n], n == "FULL RESTORE"))

    def _ahead_send(self, st, alive: list):
        """쓰러진 자리에 내보낼 (칸, 포켓몬), 까닭. 내다볼 장면이 아니면 None"""
        me, foe = st.battle_player, st.battle_enemy
        if len(alive) < 2 or not self._looks_ahead(st) or not me or me.hp or not foe or foe.hp == 0:
            return None
        t = self._think(st, "send", None, {i for i, _ in alive})
        return t and ((t.move[1], st.party[t.move[1]]), self._ahead_note(st, t))

    def _ahead_next(self, st):
        """다음 상대가 나오기 전의 공짜 교체: (칸 또는 None = 그대로,). 내다볼 장면이 아니면 None"""
        me = st.battle_player
        if not self._looks_ahead(st) or not me or me.hp == 0:
            return None
        try:
            j = self.mem.u8(self.mem.u32(self.G_BATTLE_STRUCT) + 0x5D)
        except Exception:
            return None
        t = self._think(st, "next", j, {i for i, m in enumerate(st.party) if not self._viewer_benched(m)}) if j < 6 else None
        return t and (t.move[1],)

    def _ahead_tip(self, st) -> None:
        """AI 모델에게 줄 조언을 내다본 답으로 바꾼다: 모델이 하는 말과 실제로 하는 행동이 맞게"""
        me, foe = st.battle_player, st.battle_enemy
        if not self._looks_ahead(st) or not me or not foe or me.hp == 0 or foe.hp == 0 or self._ctrl_screen(0) in ("busy", None):
            return
        t = self._think(st)
        if t is None or not t.games:
            return
        kind, name = t.move[0], self._ahead_name(st, t.move)
        do = {"move": f"use {name}", "potion": "drink a potion", "cure": f"use {CURE}", "boost": f"use {name}"}.get(kind, name)
        st.advice = [a for a in st.advice if a.startswith(("Your moves vs", "Do NOT use"))] + [
            f"BEST ACTION: {do}. Your program just played the rest of this battle {t.games} times ahead, and this wins {t.wins:.0%} of them"
            + (f" ({self._ahead_name(st, t.base)}: {t.base_wins:.0%})" if t.base != t.move else "")
            + f". Call the fight tool with {name if kind == 'move' else 'BEST'}: it does exactly this."]
