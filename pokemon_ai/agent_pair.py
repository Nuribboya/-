"""앞을 내다보는 2:2 (풍과 란): 메모리에서 지금 장면을 읽어 duel_pair 에 옮기고, 고른 대로 둘의 기술을 누르거나 약을 쓴다.

사용자 (1/2): 풍과 란 훈련 시간을 줄일 방법을 찾아라. 2회차에는 팀마다 게임 시간 4~8시간이 걸렸는데, 이기는 데 모자란 것은 레벨보다 판단이었다.
모의전 (도우미까지 여섯 마리): 대짱이 46 + 파비코리 38 + 보스로라 42 는 규칙 50%, 내다보기 91%. 나무킹 43 + 하리뭉 39 + 갱도라 39 는 83%.
"""

from __future__ import annotations

import copy

from . import entry_plan
from .agent_ahead import FOE_HEALS, HOLDS, WEAK
from .agent_common import *  # noqa: F401,F403
from .chatplay import ODDS, put_json
from .firered import BATTLE_MON_SIZE, G_BATTLE_MONS, G_ENEMY_PARTY, POKEMON_SIZE

TWINS = 271                       # pret TRAINER_TATE_AND_LIZA_1


class PairMixin:
    PAIR_SECONDS = 3.0            # 둘이 함께 쓰는 한 턴에 한 번

    def _looks_pair(self, st) -> bool:
        kind = getattr(st, "battle_kind", "") or ""
        return (R.name == "emerald" and entry_plan.small() and bool(getattr(st, "in_battle", False)) and "double" in kind and "partner" not in kind
                and getattr(st, "foe_trainer", 0) == TWINS and time.monotonic() >= self.__dict__.get("_ahead_off", 0) and not self._saving(st))

    def _pair_scene(self, st):
        """메모리의 배틀 -> duel_pair.Pair. 자리는 우리 왼쪽 0, 상대 왼쪽 1, 우리 오른쪽 2, 상대 오른쪽 3"""
        import random

        from . import duel as D
        from .advisor import HEAL_HP
        from .duel_pair import Pair
        read = self.mem.r.read
        raw, box = read(G_BATTLE_MONS, 4 * BATTLE_MON_SIZE), read(G_ENEMY_PARTY, 6 * POKEMON_SIZE)
        places = struct.unpack("<4H", read(R.BATTLER_PARTY, 8))
        foes = [m for m in (self.mem.decode_party_mon(box[i:i + POKEMON_SIZE]) for i in range(0, len(box), POKEMON_SIZE)) if m]
        history = self.mem.u32(self.mem.u32(R.BATTLE_RESOURCES) + 0x18)
        sides, seats = [], []
        for mons, out in ((st.party, ((0, st.battle_player), (2, st.battle_partner))), (foes, ((1, st.battle_enemy), (3, st.battle_enemy2)))):
            team, at = [D.Fighter(m, m.moves) for m in mons], []
            for m, f in zip(mons, team):
                f.hold = HOLDS.get(m.item, "")
            for k, x in out:
                i = next((i for i in (places[k], *range(len(mons))) if x is not None and i < len(mons) and i not in at
                          and (mons[i].species_id, mons[i].level) == (x.species_id, x.level)), None)
                at.append(i)
                if i is None or x.hp <= 0:
                    continue
                f = team[i] = D.Fighter(x, x.moves)
                f.hold = HOLDS.get(x.item, "")
                self._ahead_state(f, raw[k * BATTLE_MON_SIZE:], k, history)
            if all(i is None for i in at):
                raise ValueError(f"party places {places} do not match the double battle")
            sides.append(team)
            seats.append(at)
        for f in sides[0]:                                        # 땅속이나 하늘에 있다: 이번 턴은 이미 정해졌다
            if "under" in f.v:
                f.v["dig"] = (f.v.pop("under") - 1, next(i for i in seats[1] if i is not None))
        bag = dict(st.bag.get("Items", ()))
        stuck = self._pair_bag_stuck(st)
        heals = [(HEAL_HP[n], q) for n, q in bag.items() if HEAL_HP.get(n, 0) >= WEAK and q > 0]
        pots = 0 if stuck else sum(q for _, q in heals)
        items = struct.unpack("<4H", read(history + 0x48, 8))
        bits = self.mem.u32(R.TRAINERS + 40 * st.foe_trainer + 0x1C)
        flags = tuple(n for i, n in enumerate(D.FLAG_BITS) if n and bits >> i & 1) or D.FLAGS
        b = D.Duel(*sides, pots, foe_items=sum(map(bool, items)), foe_heal=max((FOE_HEALS.get(i, 0) for i in items), default=0) or 200, flags=flags, rng=random.Random())
        b.HEAL = sum(h * q for h, q in heals) // max(pots, 1) or b.HEAL
        b.turn = self._pair_turn()
        sky = int.from_bytes(read(R.BATTLE_WEATHER, 2), "little")
        b.sky = "rain" if sky & 7 else "sand" if sky & 0x18 else "sun" if sky & 0x60 else "hail" if sky & 0x80 else ""
        b.sky_left = 3 if b.sky else 0
        if int.from_bytes(read(R.SIDE_STATUSES + 2, 2), "little") & 2:
            b.screen[(False, "SIDE_STATUS_LIGHTSCREEN")] = max(1, read(R.SIDE_TIMERS + 12 + 2, 1)[0])
        return Pair(b, *seats, pots, self.BOSS_HEAL_AT)

    def _pair_turn(self) -> int:
        try:
            return self.mem.u8(R.BATTLE_RESULTS + 0x13)
        except Exception:
            return 0

    def _pair_bag_stuck(self, st) -> bool:
        """이 상대들 앞에서 가방이 두 번 안 열렸다"""
        bad = self.__dict__.get("_bag_failed", set())
        return any(f is not None and (f.species_id, f.max_hp) in bad for f in (st.battle_enemy, getattr(st, "battle_enemy2", None)))

    def _pair_think(self, st):
        """이번 턴의 답 (duel_pair.Choice). 못 구하면 None 이고, 한동안 예전 규칙 (pairs.plan) 으로 싸운다"""
        from .duel_pair import think
        scene = (self._pair_turn(), tuple((m.species_id, m.hp) for m in st.party), self._pair_bag_stuck(st),
                 tuple(f and (f.species_id, f.hp) for f in (st.battle_enemy, st.battle_enemy2)))
        if self.__dict__.get("_pair_seen") == scene:
            return self._pair_choice
        n = self.__dict__.setdefault("_ahead_count", {"turns": 0, "games": 0, "changed": 0})
        try:
            t = think(self._pair_scene(st), self.PAIR_SECONDS)
            n["turns"], n["games"], n["changed"] = n["turns"] + 1, n["games"] + t.games, n["changed"] + (t.acts != t.base)
            self._ahead_fails = 0
        except Exception as e:
            self._ahead_fails = self.__dict__.get("_ahead_fails", 0) + 1
            t, self._ahead_off = None, time.monotonic() + (self.AHEAD_REST if self._ahead_fails >= 3 else self.AHEAD_PAUSE)
            n["failed"] = f"{type(e).__name__}: {e}"[:160]
        if t and t.games and getattr(self, "workdir", None):
            put_json(self.workdir / ODDS, {"t": time.time(), "trainer": st.foe_trainer, "win": round(t.wins, 3)})
        self._pair_seen, self._pair_choice, self._ahead_scene, self._ahead_thought = scene, t, None, t
        return t

    def _pair_moves(self, st) -> dict:
        """{자리: (기술 칸, 때릴 상대의 자리 또는 None)}: 이번 턴에 둘이 쓸 기술. 내다본 것이 없으면 {}"""
        if not self._looks_pair(st):
            return {}
        spent = self.__dict__.get("_pair_spent")
        if spent and spent[0] == (st.foe_trainer, self._pair_turn()):         # 왼쪽이 약을 쓴 턴: 함께 정해 둔 오른쪽의 기술
            return spent[1]
        t = self._pair_think(st)
        return self._pair_keys(st, t) if t else {}

    @staticmethod
    def _pair_keys(st, t) -> dict:
        out, foes = {}, [(1, st.battle_enemy), (3, st.battle_enemy2)]
        up = [(seat, f) for seat, f in foes if f is not None and f.hp > 0]
        for seat, (kind, *rest) in t.acts:
            if kind == "move":
                aim = None if rest[1] is None or len(up) < 2 else next((s for s, f in up if t.names.get(rest[1]) == (f.species_id, f.level)), None)
                out[seat] = (rest[0], aim)
        return out

    def _pair_act(self, st):
        """약을 쓸 턴이면 쓴다. None = 내다보지 않는 배틀, '' = 기술을 고르면 된다"""
        if not self._looks_pair(st):
            return None
        now = (st.foe_trainer, self._pair_turn())
        if (self.__dict__.get("_pair_spent") or (None,))[0] == now:
            return ""
        t = self._pair_think(st)
        if t is None:
            return None
        drink = next((rest[0] for _, (kind, *rest) in t.acts if kind == "potion"), None)
        if drink is None:
            return ""
        who = st.party[drink]
        seat = next((k for k, m in enumerate((st.battle_player, st.battle_partner)) if m is not None and (m.species_id, m.level, m.hp) == (who.species_id, who.level, who.hp)), None)
        tried = self.__dict__.get("_pair_tried")
        self._pair_tried = (now, tried[1] + 1 if tried and tried[0] == now else 1)
        if seat is None or self._pair_tried[1] > 2:                 # 가방이 안 열리는 턴: 그냥 싸운다
            self._pair_spent = (now, self._pair_keys(st, t))
            return ""
        shown = copy.copy(st)
        if seat:
            shown.battle_player, shown.battle_partner = st.battle_partner, st.battle_player
        self._drink_now, self._pair_seat = True, seat
        said = self.do_heal(self._ahead_potion(shown))
        if said.startswith("Used"):
            self._pair_spent = (now, self._pair_keys(st, t))
        return self._pair_note(t) + said

    @staticmethod
    def _pair_note(t) -> str:
        return f"Played the rest of this battle {t.games} times ahead: this turn wins {t.wins:.0%}. " if t and t.games else ""

    def _pair_tip(self, st) -> None:
        """AI 모델에게 줄 조언도 내다본 답으로: 말과 행동이 맞게"""
        if not self._looks_pair(st) or self._double_busy() or not any(m is not None and m.hp > 0 for m in (st.battle_player, st.battle_partner)):
            return
        t = self._pair_think(st)
        if t is None or not t.games:
            return
        foes, said = {1: st.battle_enemy, 3: st.battle_enemy2}, []
        keys = self._pair_keys(st, t)
        for seat, (kind, *rest) in t.acts:
            m = st.battle_partner if seat else st.battle_player
            if kind == "potion":
                said.append(f"a potion for {st.party[rest[0]].species}")
            elif seat in keys and m is not None:
                slot, aim = keys[seat]
                said.append(f"{m.species} uses {m.moves[slot].name}" + (f" on {foes[aim].species}" if aim else ""))
        st.advice = [a for a in st.advice if not a.startswith(("PLAN:", "Use the fight tool with"))] + [
            f"PLAN: {'; '.join(said)}. Your program just played the rest of this battle {t.games} times ahead, and this wins {t.wins:.0%} of them. "
            "Call the fight tool with BEST: it does exactly this."]
