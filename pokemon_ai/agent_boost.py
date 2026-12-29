"""사천왕과 챔피언 앞에서 능력을 올리고 싸우기 (에메랄드). 누가 무엇을 몇 번 올리는지는 entry_emerald.LEAGUE_PLAN.

차례는 모의전 (상대의 기술 선택까지 pret 그대로) 에서 쓴 것과 같다: 쓰러진 포켓몬을 살리고, 정해 둔 능력을 올리고, 나머지는 여느 배틀처럼.
올린 능력은 교체하면 사라진다 -> 그 힘으로 세 번 안에 쓰러뜨릴 상대 앞에서는 바꾸지 않는다.
"""

from __future__ import annotations

from . import entry_plan
from .agent_common import *  # noqa: F401,F403

# 올릴 것 -> (pret statStages 의 칸, 자막에 쓸 이름). 6 이 보통, 한 번에 하나씩 오른다
RAISES = {"X ATTACK": (1, "Attack"), "X SPECIAL": (4, "Special Attack"), "DRAGON DANCE": (1, "Attack and Speed")}
NEUTRAL = (6,) * 8


def hits(foe, me) -> tuple[float, float]:
    """상대가 우리를 한 번 때릴 때의 (기대 데미지, 가장 셀 때의 데미지)"""
    from .advisor import _damage
    got = [d for d in (_damage(foe, me, mv) for mv in foe.moves or () if mv.power and mv.pp > 0) if d and d[2]]
    return max((d[1] * d[3] for d in got), default=0), max((d[2] for d in got), default=0)


class BoostMixin:
    QUICK = 3.2              # 이만큼 안에 쓰러뜨리면 올린 능력을 버리고 바꾸지 않는다
    DANCE_SAFE = 0.5         # 용의춤은 가장 센 한 대도 HP 의 반이 안 되는 상대 앞에서만
    LEAGUE_HEALS = 30        # 방 하나에서 쓸 회복약 (보통 배틀은 BATTLE_HEAL_MAX)

    @staticmethod
    def _room_plan(room) -> tuple:
        """이 방의 (맨 앞에 설 계열, {계열: (올릴 것, 몇 번)}). 정해 둔 것이 없으면 ()"""
        team = next((k for k, v in entry_plan.SMALL.items() if v == entry_plan.WANT), 0)
        return entry_plan.LEAGUE_PLAN.get((team, str(room or "").split("_")[-1]), ())

    @staticmethod
    def _league_three(st) -> bool:
        """에메랄드의 사천왕전에서 세 마리 팀으로 싸우는 중인지 (모의전으로 정한 규칙은 여기서만)"""
        return bool(entry_plan.LEAGUE_PLAN) and entry_plan.small() and in_league(getattr(st, "map_name", ""))

    def _keeps_power(self, st, foe=None) -> bool:
        """능력을 올려 둔 포켓몬이 그 힘으로 (다음) 상대를 세 번 안에 쓰러뜨릴 수 있는지"""
        from .advisor import exchange
        me = getattr(st, "battle_player", None)
        if not self._league_three(st) or me is None or not any((me.stages or NEUTRAL)[k] > 6 for k in (1, 3, 4)):
            return False
        ex = exchange(me, foe or st.battle_enemy)
        return bool(ex) and ex[0] <= self.QUICK

    def _dancer(self, st, foe):
        """다음 상대가 약하게 때리면 용의춤을 출 포켓몬. 이미 누가 능력을 올려 두었으면 None"""
        me, plan = st.battle_player, self._room_plan(st.map_name)
        if not plan or any((me.stages or NEUTRAL)[k] > 6 for k in (1, 4)):
            return None
        mon = next((m for m in st.party if m.hp > m.max_hp * 0.6 and plan[1].get(entry_plan.line_of(m.species_id), ("",))[0] == "DRAGON DANCE"
                    and any(plain(mv.name) == "DRAGONDANCE" and mv.pp > 0 for mv in m.moves)), None)
        return mon if mon and hits(foe, mon)[1] < mon.max_hp * self.DANCE_SAFE else None

    def _foes_left(self) -> int:
        """상대에게 남은 포켓몬 수 (pret struct Pokemon: 0x56 hp 는 암호화되지 않는다). 못 읽으면 6"""
        from .firered import G_ENEMY_PARTY, POKEMON_SIZE
        try:
            raw = self.bridge.read(G_ENEMY_PARTY, POKEMON_SIZE * 6)
            return sum(bool(raw[i + 0x56] | raw[i + 0x57] << 8) for i in range(0, POKEMON_SIZE * 6, POKEMON_SIZE))
        except Exception:
            return 6

    def _power_up(self, st) -> str:
        """이 방에서 능력을 올리기로 한 포켓몬이면 올린다. 도구는 여기서 쓰고, 기술이면 _raise_slot 에 그 칸을 남긴다 (do_fight 가 누른다)"""
        self._raise_slot = None
        me, foe, plan = st.battle_player, st.battle_enemy, self._room_plan(st.map_name)
        if not plan or not me or not foe or me.hp == 0 or foe.hp == 0 or "double" in (st.battle_kind or ""):
            return ""
        what, times = plan[1].get(entry_plan.line_of(me.species_id), ("", 0))
        if not what or (me.stages or NEUTRAL)[RAISES[what][0]] >= 6 + times:
            return ""
        from .advisor import HEAL_HP, _damage
        avg, worst = hits(foe, me)
        potion = max((HEAL_HP[n] for n, q in st.bag.get("Items", []) if n in HEAL_HP and q), default=0)
        healed = min(me.max_hp, me.hp + potion)
        helps = me.hp <= worst < healed and me.hp < me.max_hp          # 지금은 한 대에 쓰러질 수 있지만 약을 쓰면 버틴다
        if what == "DRAGON DANCE":
            slot = next((i for i, mv in enumerate(me.moves) if plain(mv.name) == "DRAGONDANCE" and mv.pp > 0), None)
            if slot is None or worst >= me.max_hp * self.DANCE_SAFE or has_status(me, "SLP", "FRZ"):
                return ""
            if me.hp > worst:
                self._raise_slot = slot
                return ""
            return self._drink(st) if helps else ""
        if not any(n == what and q > 0 for n, q in st.bag.get("Items", [])):
            return ""
        sure = any(d and d[0] >= foe.hp and d[3] >= 0.95 for d in (_damage(me, foe, mv) for mv in me.moves if mv.power and mv.pp > 0))
        if sure and self._foes_left() == 1:
            return ""                                                  # 마지막 상대를 이번에 쓰러뜨린다
        if me.hp > worst:
            return self._use_raiser(st, what, times)
        return self._drink(st) if helps and avg < me.max_hp * 0.75 else ""

    def _drink(self, st) -> str:
        """능력을 올리기 전에 버틸 HP 를 채운다"""
        foe, me = st.battle_enemy, st.battle_player
        used = self.__dict__.get("_battle_heals", 0)
        if used >= self.LEAGUE_HEALS or (foe.species_id, foe.max_hp) in self.__dict__.get("_bag_failed", set()) or self.__dict__.pop("_skip_battle_heal", False):
            return ""
        self._battle_heals, self._drink_now = used + 1, True
        return f"Your {me.species} (HP {me.hp}/{me.max_hp}) must survive the next hit to raise its power, so a potion was used first: " + self.do_heal("BEST")

    def _use_raiser(self, st, what: str, times: int) -> str:
        """배틀 가방에서 X 도구를 쓴다 (한 턴). pret ItemUseInBattle_StatIncrease: 고르면 바로 오르고 개수가 준 뒤, 글을 A 나 B 로 닫으면 가방이 닫힌다"""
        me, foe, items = st.battle_player, st.battle_enemy, st.bag.get("Items", [])
        fails, key = self.__dict__.setdefault("_use_fails", {}), ("raise", what, foe.species_id, foe.max_hp)
        if fails.get(key, 0) >= 2:
            return ""                                                  # 이 상대 앞에서 두 번 안 됐다: 그냥 싸운다
        index, before = next((i, q) for i, (n, q) in enumerate(items) if n == what)
        left = before
        try:
            self._open_bag_item("Items", index, len(items))
            for _ in range(12):
                self.bridge.wait(20)
                left = next((q for n, q in self.mem.state().bag.get("Items", []) if n == what), 0)
                if left < before:
                    break
        except ValueError:
            pass                                                       # 커서가 그 도구에 못 갔다 (가방은 이미 닫았다)
        if left >= before:
            fails[key] = fails.get(key, 0) + 1
            self._back_out()
            return ""
        for _ in range(8):
            if self._bag_open() is not True:
                break
            self.bridge.press("B", hold=6, wait=40)
        k, stat = RAISES[what]
        self._count_switch("raised", f"{me.species.title()}{me.level} {what} vs {foe.species.title()}{foe.level}")
        return (f"League battle: {what} raised your {me.species}'s {stat} ({(me.stages or NEUTRAL)[k] - 5} of {times}) before it attacks "
                f"{foe.species}. Press A to read the text.")
