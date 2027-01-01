"""앞을 내다보는 배틀: 지금 장면에서 남은 배틀을 끝까지 여러 번 쳐 보고 (모의전) 가장 자주 이기는 행동을 고른다. 1:1 트레이너 배틀만.

왜: 약을 언제 쓰고 누구를 살릴지를 규칙으로 정해 두면 레벨이 하나만 달라져도 이기는 비율이 39% 와 93% 사이를 오간다 (12/29, 윤진전 160판씩).
같은 규칙이 어떤 장면에서는 약을 일곱 개 버리고, 어떤 장면에서는 약을 남긴 채 진다 -> 장면마다 직접 쳐 보고 정한다.

데미지는 advisor 의 계산식 (게임과 같은 순서와 버림), 상대의 기술 선택과 교체와 약은 원본의 트레이너 AI 그대로. 기술마다의 효과와 AI 스크립트는
duel.json 에 있고 tools/build_duel.py 가 만든다. 쓰는 쪽은 agent_ahead.
"""

from __future__ import annotations

import itertools
import json
import math
import random
import re
import time
from pathlib import Path
from types import SimpleNamespace

from . import advisor as A

_TABLE = json.loads((Path(__file__).parent / "duel.json").read_text(encoding="utf-8"))
SKILLS = {int(k): v for k, v in _TABLE["moves"].items()}             # 번호 -> [이름, 효과, 우선도, 부가 확률, 접촉]
TRAITS = {int(k): v for k, v in _TABLE["abilities"].items()}
BY_NAME = {v[0]: k for k, v in SKILLS.items()}
SKY = {"rain": 1, "sun": 0x20, "sand": 0x18, "hail": 0x80, "": 0}
FLAGS = ("AI_CheckBadMove", "AI_TryToFaint", "AI_CheckViability")
# gTrainers[].aiFlags 의 비트 -> 스크립트
FLAG_BITS = ("AI_CheckBadMove", "AI_TryToFaint", "AI_CheckViability", "AI_SetupFirstTurn", "AI_Risky", "AI_PreferPowerExtremes", "AI_PreferBatonPass",
             "", "AI_HPAware", "AI_TrySunnyDayStart")
BY_HP = {"FLAIL", "REVERSAL", "ERUPTION", "WATERSPOUT", "SUPERFANG"}  # HP 에 따라 달라지는 기술
CLEAR = ("CLEAR_BODY", "WHITE_SMOKE")
_serial = itertools.count(1)


class Skill:
    """기술 하나: 게임의 표에서 온, 배틀 동안 안 바뀌는 것"""
    def __init__(self, mv):
        self.mv, self.id, self.power, self.type = mv, mv.id, mv.power, mv.type
        self.key, self.effect, self.priority, self.chance, self.contact = SKILLS.get(mv.id, ["STRUGGLE", "HIT", 0, 0, 1])
        name = A._plain(mv.name)
        self.name, self.phys, self.by_hp = name, mv.type in A.PHYSICAL, name in BY_HP
        self.hits = A.HITS.get(name, 1)
        self.hides = self.effect == "SEMI_INVULNERABLE"
        self.slow = self.hides or name in {A._plain(n) for n in A.TWO_TURN}
        self.boom = name in A.SELF_KO


class Kind:
    """포켓몬 하나: 배틀 동안 안 바뀌는 것"""
    def __init__(self, mon, moves=None):
        self.n, self.species_id, self.species, self.level = next(_serial), mon.species_id, mon.species, mon.level
        self.types, self.ability, self.max_hp = A.types_of(mon), getattr(mon, "ability", 0), mon.max_hp
        self.trait = TRAITS.get(self.ability, "")
        self.stats, self.item, self.badges = A.real_stats(mon), getattr(mon, "item", 0), tuple(getattr(mon, "badges", ()) or ())
        self.skills = [Skill(mv) for mv in (mon.moves if moves is None else moves)]
        self.sex, self.ours = getattr(mon, "sex", None) or random.choice("MF"), True
        self.pace = self.stats[2] * (110 if "Dynamo" in self.badges else 100) // 100
        from .gamedata import ABILITIES
        self.maybe = ["ABILITY_" + TRAITS.get(a, "NONE") for a in ABILITIES.get(self.species_id, ()) if a] or ["ABILITY_" + self.trait]     # 겉보기로 짐작할 특성
        self.felt = {}                                # 받는 기술 번호 -> 배율


class Fighter:
    """배틀 중인 포켓몬: 바뀌는 것만. v = 나와 있는 동안의 상태 (교체하면 사라진다)"""
    __slots__ = ("c", "hp", "status", "tox", "slp", "pp", "stages", "v", "hold")

    def __init__(self, mon, moves=None):
        self.c = Kind(mon, moves)
        self.hp, self.status, self.tox, self.slp = mon.hp, (mon.status or "")[:3], 0, 0
        if self.status == "TOX" or "TOX" in (mon.status or ""):
            self.status, self.tox = "PSN", max(1, getattr(mon, "tox", 1))
        if self.status == "SLP":
            self.slp = getattr(mon, "slp", 0) or 2
        self.pp = [mv.pp for mv in (mon.moves if moves is None else moves)]
        self.stages, self.v, self.hold = list(getattr(mon, "stages", None) or (6,) * 8), {}, getattr(mon, "hold", "")

    def copy(self):
        o = object.__new__(Fighter)
        o.c, o.hp, o.status, o.tox, o.slp, o.hold = self.c, self.hp, self.status, self.tox, self.slp, self.hold
        o.pp, o.stages, o.v = self.pp[:], self.stages[:], dict(self.v)
        for k in ("encore", "disable"):
            if k in o.v:
                o.v[k] = list(o.v[k])
        if "seen" in o.v:
            o.v["seen"] = set(o.v["seen"])
        return o

    def heal(self, n):
        self.hp = min(self.c.max_hp, self.hp + n)

    def cure(self):
        self.status, self.tox, self.slp = "", 0, 0
        self.v.pop("conf", 0)


# ---- 상대 트레이너의 생각 (pret data/battle_ai_scripts.s, src/battle_ai_script_commands.c) ----
_STAT = dict(STAT_ATK=1, STAT_DEF=2, STAT_SPEED=3, STAT_SPATK=4, STAT_SPDEF=5, STAT_ACC=6, STAT_EVASION=7)
_LEVEL = {"DEFAULT_STAT_STAGE": 6, "MIN_STAT_STAGE": 0, "MAX_STAT_STAGE": 12, "DEFAULT_STAT_STAGE + 1": 7, "DEFAULT_STAT_STAGE + 2": 8}
_TIMES = {"AI_EFFECTIVENESS_x0": 0, "AI_EFFECTIVENESS_x0_25": .25, "AI_EFFECTIVENESS_x0_5": .5, "AI_EFFECTIVENESS_x1": 1, "AI_EFFECTIVENESS_x2": 2, "AI_EFFECTIVENESS_x4": 4}
_TYPE = {"ELECTR": "ELECTRIC", "PSYCHC": "PSYCHIC", "FIGHT": "FIGHTING"}
_type = lambda t: "TYPE_" + _TYPE.get(t, t)
_HAS = {"STATUS1_SLEEP": lambda m: m.status == "SLP", "STATUS1_ANY": lambda m: bool(m.status), "STATUS1_PARALYSIS": lambda m: m.status == "PAR",
        "STATUS1_BURN": lambda m: m.status == "BRN", "STATUS1_FREEZE": lambda m: m.status == "FRZ", "STATUS1_TOXIC_POISON": lambda m: m.tox > 0,
        "STATUS1_POISON": lambda m: m.status == "PSN" and not m.tox, "STATUS1_PSN_ANY": lambda m: m.status == "PSN",
        **{f"STATUS2_{k}": lambda m, w=w: bool(m.v.get(w)) for k, w in (("CONFUSION", "conf"), ("INFATUATION", "love"), ("CURSED", "curse"), ("ESCAPE_PREVENTION", "trap"),
                                                                       ("TORMENT", "torment"), ("RECHARGE", "recharge"), ("FOCUS_ENERGY", "focus"), ("MULTIPLETURNS", "under"))},
        **{f"STATUS3_{k}": lambda m, w=w: bool(m.v.get(w)) for k, w in (("LEECHSEED", "seed"), ("SEMI_INVULNERABLE", "under"), ("YAWN", "yawn"))}}
_NO_POWER = {"EXPLOSION", "DREAM_EATER", "RAZOR_WIND", "SKY_ATTACK", "RECHARGE", "SKULL_BASH", "SOLAR_BEAM", "SPIT_UP", "FOCUS_PUNCH", "SUPERPOWER", "ERUPTION", "OVERHEAT"}


def _equal(want, got) -> bool:
    if isinstance(want, int):
        return (0 if got in (None, "ABILITY_NONE", "MOVE_NONE") else got) == want if not isinstance(got, str) or want == 0 else False
    return got == want


def _value(a):
    return {"TRUE": 1, "FALSE": 0, "ITEM_NONE": 0}.get(a, a) if isinstance(a, str) else a


class Think:
    """상대 포켓몬 me 가 우리 foe 앞에서 고를 기술"""
    def __init__(self, b, me, foe):
        self.b, self.me, self.foe, self.total, self.res, self.powers = b, me, foe, 100, None, None
        r = b.rng.random
        self.luck = [100 - int(r() * 16) for _ in range(4)]

    def who(self, w):
        return self.me if w == "AI_USER" else self.foe

    def damage(self, i) -> int:
        d = self.b.look(self.me, self.foe, i)
        return 0 if d[2] == 0 else max(1, d[4]) * self.luck[i] // 100

    def rank(self, i):
        """get_how_powerful_move_is"""
        s = self.me.c.skills
        if s[i].power <= 1 or s[i].effect in _NO_POWER:
            return "MOVE_POWER_OTHER"
        d = self.powers
        if d is None:
            d = self.powers = [max(1, self.damage(k)) if m.power > 1 and m.effect not in _NO_POWER else 0 for k, m in enumerate(s)]
        return "MOVE_MOST_POWERFUL" if max(d) <= d[i] else "MOVE_NOT_MOST_POWERFUL"

    def trait(self, w):
        m = self.who(w)
        if m is self.me or m.v.get("trait_seen"):
            return "ABILITY_" + m.c.trait
        kinds = m.c.maybe
        return kinds[0] if len(kinds) == 1 else kinds[int(self.b.rng.random() * len(kinds))]

    def known(self, w):
        """이 포켓몬이 가진 것으로 아는 기술 (자기 것은 다, 우리 것은 쓴 것만)"""
        m = self.who(w)
        return m.c.skills if m is self.me else [m.c.skills[i] for i in m.v.get("seen", ())]

    def first(self, me, foe) -> bool:
        a, b = self.b.speed(me), self.b.speed(foe)
        return a > b or a == b and self.b.rng.random() < .5

    def score(self, i, flags) -> int:
        self.total, self.i, self.skill = 100, i, self.me.c.skills[i]
        code, eff = _CODE, self.skill.effect
        for f in flags:
            k = _START.get(f)
            while k is not None:
                fn, a, jump = code[k]
                if fn is None:
                    break
                k = (a.get(eff, jump) if fn == "effect" else a.get(self.res, jump) if fn == "equal" else jump if fn(self, a) else k + 1)
        return max(0, self.total)

    def pick(self, flags):
        use = [i for i, n in enumerate(self.me.pp) if n > 0 and not self.b.blocked(self.me, i)]
        if not use:
            return None
        if len(use) == 1:
            return use[0]
        got = [self.score(i, flags) for i in use]
        top = max(got)
        return self.b.rng.choice([i for i, n in zip(use, got) if n == top])


def _stat_test(op):
    return lambda T, a: op(T.who(a[0]).stages[a[1]], a[2])


def _set(value):
    """결과만 남기고 다음 줄로 가는 명령"""
    def f(T, a):
        T.res = value(T, a)
    return f


def times(s, kind) -> float:
    """기술 s 가 이 포켓몬에게 통하는 배율"""
    got = kind.felt.get(s.id)
    if got is None:
        got = kind.felt[s.id] = A.times(s.mv, kind) if s.power else A.mult(s.type, kind.types)
    return got


def _percent(m) -> int:
    return 100 * m.hp // m.c.max_hp


def _score(T, a):
    T.total += a[0]


_OPS = {
    "score": _score, "goto": lambda T, a: True, "if_not_double_battle": lambda T, a: True,
    "if_random_less_than": lambda T, a: int(T.b.rng.random() * 256) < a[0],
    "if_move": lambda T, a: a[0] == T.skill.id, "if_effect": lambda T, a: a[0] == T.skill.effect, "if_not_effect": lambda T, a: a[0] != T.skill.effect,
    "if_equal": lambda T, a: _equal(a[0], T.res), "if_equal_": lambda T, a: _equal(a[0], T.res), "if_not_equal": lambda T, a: not _equal(a[0], T.res),
    "if_less_than": lambda T, a: T.res < a[0], "if_more_than": lambda T, a: T.res > a[0],
    "if_hp_more_than": lambda T, a: _percent(T.who(a[0])) > a[1], "if_hp_less_than": lambda T, a: _percent(T.who(a[0])) < a[1],
    "if_hp_equal": lambda T, a: _percent(T.who(a[0])) == a[1], "if_hp_not_equal": lambda T, a: _percent(T.who(a[0])) != a[1],
    "if_stat_level_more_than": _stat_test(lambda x, y: x > y), "if_stat_level_less_than": _stat_test(lambda x, y: x < y),
    "if_stat_level_equal": _stat_test(lambda x, y: x == y),
    "if_type_effectiveness": lambda T, a: times(T.skill, T.foe.c) == a[0],
    "if_in_bytes": lambda T, a: T.res in a[0], "if_in_hwords": lambda T, a: T.res in a[0],
    "if_not_in_bytes": lambda T, a: T.res not in a[0], "if_not_in_hwords": lambda T, a: T.res not in a[0],
    "if_target_faster": lambda T, a: T.first(T.foe, T.me), "if_user_faster": lambda T, a: T.first(T.me, T.foe),
    **{f"if_{no}status{k}": lambda T, a, no=no: any(f(T.who(a[0])) for f in a[1]) != bool(no) for no in ("", "not_") for k in ("", "2", "3")},
    "get_ability": _set(lambda T, a: T.trait(a[0])), "if_ability": lambda T, a: T.trait(a[0]) == a[1],
    "get_last_used_bank_move": _set(lambda T, a: (lambda m: "MOVE_" + m.c.skills[m.v["last"]].key if m.v.get("last") is not None else None)(T.who(a[0]))),
    "get_target_type1": _set(lambda T, a: _type(T.foe.c.types[0])), "get_target_type2": _set(lambda T, a: _type(T.foe.c.types[-1])),
    "get_user_type1": _set(lambda T, a: _type(T.me.c.types[0])), "get_user_type2": _set(lambda T, a: _type(T.me.c.types[-1])),
    "get_curr_move_type": _set(lambda T, a: _type(T.skill.type)),
    "get_weather": _set(lambda T, a: {"rain": "AI_WEATHER_RAIN", "sun": "AI_WEATHER_SUN", "sand": "AI_WEATHER_SANDSTORM", "hail": "AI_WEATHER_HAIL"}.get(T.b.sky)),
    "if_side_affecting": lambda T, a: bool(T.b.screen.get((T.who(a[0]) is T.b.u, a[1]))),
    "if_has_move": lambda T, a: any(m.id == a[1] for m in T.known(a[0])),
    "if_has_move_with_effect": lambda T, a: any(m.effect == a[1] for m in T.known(a[0])),
    "if_doesnt_have_move_with_effect": lambda T, a: not any(m.effect == a[1] for m in T.known(a[0])),
    "is_first_turn_for": _set(lambda T, a: int(bool(T.who(a[0]).v.get("first")))),
    "get_move_power_from_result": _set(lambda T, a: A_power(T.res)), "get_move_effect_from_result": _set(lambda T, a: "EFFECT_" + _skill(T.res)[1]),
    "get_move_type_from_result": _set(lambda T, a: _type(_skill_type(T.res))), "get_considered_move_effect": _set(lambda T, a: "EFFECT_" + T.skill.effect),
    "if_target_not_taunted": lambda T, a: not T.foe.v.get("taunt"),
    "get_hold_effect": _set(lambda T, a: None), "get_used_held_item": _set(lambda T, a: 0),
    "count_usable_party_mons": _set(lambda T, a: T.b.bench(T.who(a[0]))), "get_stockpile_count": _set(lambda T, a: 0),
    "get_gender": _set(lambda T, a: {"M": "MON_MALE", "F": "MON_FEMALE"}.get(T.who(a[0]).c.sex)),
    "if_any_move_encored": lambda T, a: bool(T.who(a[0]).v.get("encore")),
    "get_turn_count": _set(lambda T, a: T.b.turn), "get_protect_count": _set(lambda T, a: T.who(a[0]).v.get("prot", 0)),
    "get_how_powerful_move_is": _set(lambda T, a: T.rank(T.i)),
    "if_can_faint": lambda T, a: T.skill.power > 1 and max(1, T.damage(T.i)) >= T.foe.hp,
    "if_user_has_no_attacking_moves": lambda T, a: not any(m.power for m in T.me.c.skills),
    "if_level_cond": lambda T, a: (T.me.c.level > T.foe.c.level, T.me.c.level < T.foe.c.level, T.me.c.level == T.foe.c.level)[a[0]],
}
_NEVER = {"if_target_is_ally", "if_any_move_disabled", "if_status_in_party", "if_flash_fired", "if_holds_item"}        # 1:1 의 리그에는 없는 것
_skill = lambda res: SKILLS.get(BY_NAME.get(str(res)[5:], 0), ["", "HIT", 0, 0, 0])


def A_power(res) -> int:
    from .gamedata import MOVES
    k = BY_NAME.get(str(res)[5:])
    return MOVES[k][2] if k in MOVES else 0


def _skill_type(res) -> str:
    from .gamedata import MOVES
    k = BY_NAME.get(str(res)[5:])
    return MOVES[k][1] if k in MOVES else "NORMAL"


def _compile() -> list:
    """[(함수, 인자, 뛸 곳)]: 이름표와 상수를 미리 바꿔 둔다"""
    out = []
    for op, *a in _TABLE["code"]:
        if op == "end":
            out.append((None, (), None))
            continue
        jump = int(a.pop()[1:]) if a and isinstance(a[-1], str) and a[-1].startswith("@") else None
        if op in ("if_move", "if_has_move"):
            a[-1] = BY_NAME.get(a[-1][5:], -1)
        elif op in ("if_effect", "if_not_effect", "if_has_move_with_effect", "if_doesnt_have_move_with_effect"):
            a[-1] = a[-1][7:]
        elif op.startswith("if_stat_level"):
            a[1], a[2] = _STAT[a[1]], _LEVEL.get(a[2], a[2])
        elif op == "if_type_effectiveness":
            a[0] = _TIMES[a[0]]
        elif op in ("if_in_bytes", "if_not_in_bytes", "if_in_hwords", "if_not_in_hwords"):
            a[0] = frozenset(_TABLE["lists"][a[0]])
        elif re.fullmatch(r"if_(not_)?status[23]?", op):
            a[1] = [_HAS[w.strip()] for w in str(a[1]).split("|") if w.strip() in _HAS]
        elif op in ("if_equal", "if_equal_", "if_not_equal"):
            a[0] = _value(a[0])
        out.append((_OPS[op] if op not in _NEVER else lambda T, a: False, tuple(a), jump))
    # '효과가 A 면 여기, B 면 저기 ...' 처럼 늘어선 줄은 표 하나로 (이 셈의 80% 가 그 줄들을 하나씩 지나는 데 들었다)
    plain, k = out[:], 0
    while k < len(plain):
        what = {_OPS["if_effect"]: "effect", _OPS["if_equal"]: "equal"}.get(plain[k][0])
        end = k
        while what and end < len(plain) and plain[end][0] is plain[k][0] and isinstance(plain[end][1][0], str):
            end += 1
        for n in range(k, end - 1):
            table = {}
            for _fn, a, jump in plain[n:end]:
                table.setdefault(a[0], jump)
            out[n] = (what, table, end)
        k = max(end, k + 1)
    return out


_CODE, _START = _compile(), _TABLE["start"]


class Duel:
    """배틀 한 판. team/foes = Fighter 목록, iu/jf = 나와 있는 칸. copy() 로 떠서 끝까지 쳐 본다"""
    HEAL = 200

    def __init__(self, team, foes, pots=0, revives=0, boosts=None, foe_items=0, foe_heal=9999, flags=FLAGS, plan=None, rng=None, cures=0):
        self.team, self.foes, self.pots, self.revives, self.cures = team, foes, pots, revives, cures
        self.boosts = dict(boosts or {})              # {"X ATTACK": 개수, "X SPECIAL": 개수}
        self.foe_items, self.foe_max, self.foe_heal, self.flags = foe_items, foe_items, foe_heal, flags
        self.plan = plan or {}                        # {우리 칸: ("X ATTACK" 따위, 몇 번)}: 끝까지 쳐 볼 때의 규칙
        self.iu = next(i for i, m in enumerate(team) if m.hp > 0)
        self.jf = next(i for i, m in enumerate(foes) if m.hp > 0)
        self.sky, self.sky_left, self.turn, self.screen, self.swapped = "", 0, 0, {}, set()
        self.rng, self.memo, self.mode, self.ask = rng or random.Random(), {}, 0, None        # ask = 모의전에서 내보낼 칸을 물어볼 함수

    def copy(self, rng=None):
        o = object.__new__(Duel)
        o.__dict__.update(self.__dict__)              # memo 는 같이 쓴다
        o.team, o.foes = [m.copy() for m in self.team], [m.copy() for m in self.foes]
        o.boosts, o.screen, o.swapped, o.rng, o.ask = dict(self.boosts), dict(self.screen), set(self.swapped), rng or self.rng, None
        return o

    @property
    def u(self):
        return self.team[self.iu]

    @property
    def f(self):
        return self.foes[self.jf]

    # ---- 재는 것 ----
    def bench(self, m) -> int:
        return sum(x.hp > 0 and x is not m for x in (self.team if m is self.u else self.foes))

    def speed(self, m) -> int:
        n, d = A.STAGE_RATIO[m.stages[3]]
        v = m.c.pace * n // d
        if m.c.trait == "SWIFT_SWIM" and self.sky == "rain" or m.c.trait == "CHLOROPHYLL" and self.sky == "sun":
            v *= 2
        return v // 4 if m.status == "PAR" else v

    def blocked(self, m, i) -> bool:
        v = m.v
        return bool(v and (v.get("encore") and v["encore"][0] != i or v.get("taunt") and not m.c.skills[i].power or v.get("torment") and v.get("last") == i
                           or v.get("disable") and v["disable"][0] == i))

    def _stand(self, m, screens):
        return SimpleNamespace(species_id=m.c.species_id, species=m.c.species, types=m.c.types, ability=m.c.ability, level=m.c.level, stats=m.c.stats, stages=m.stages,
                               hp=m.hp, max_hp=m.c.max_hp, status=m.status, item=m.c.item, badges=m.c.badges, weather=SKY[self.sky], screens=screens)

    def look(self, a, d, i) -> tuple:
        """a 의 i 번째 기술이 d 에게: (최소, 평균, 최대, 명중 확률, 난수 앞의 값). 같은 장면은 한 번만 계산한다"""
        s = a.c.skills[i]
        k, q = (1, 2) if s.phys else (4, 5)
        side = d is self.team[self.iu]
        screen = bool(self.screen and self.screen.get((side, "SIDE_STATUS_REFLECT" if s.phys else "SIDE_STATUS_LIGHTSCREEN")))
        key = (a.c.n, d.c.n, i, a.stages[k], d.stages[q], a.stages[6] - d.stages[7], self.sky, a.status, d.status, screen, a.hp * 3 <= a.c.max_hp,
               (a.hp, d.hp) if s.by_hp else 0)
        got = self.memo.get(key)
        if got is None:
            x, y = self._stand(a, 0), self._stand(d, (1 if s.phys else 2) if screen else 0)
            full = A._damage(x, y, s.mv) if s.power else None
            if not full:
                got = (0, 0, 0, A._hit_chance(x, y, s.mv), 0)
            elif full[0] == full[2]:
                got = (*full, full[1])
            else:
                got = (*full, A._before_roll(x, y, s.mv, A._powers(x, y, s.mv)[1]))
            self.memo[key] = got
        return got

    def hits(self, a, d) -> tuple:
        """a 가 d 를 한 번 때릴 때 (기대 데미지, 가장 셀 때)"""
        avg = top = 0
        for i, s in enumerate(a.c.skills):
            if s.power and a.pp[i] > 0:
                x = self.look(a, d, i)
                avg, top = max(avg, x[1] * x[3]), max(top, x[2])
        return avg, top

    def deal(self, a, d, ours: bool) -> float:
        """한 턴에 주는 기대 데미지. 우리의 두 턴짜리는 절반"""
        best = 0
        for i, s in enumerate(a.c.skills):
            if s.power and a.pp[i] and not s.boom:
                x = self.look(a, d, i)
                best = max(best, x[1] * x[3] / (2 if ours and s.slow and not s.hides else 1))
        return best

    def cost(self, m, f, entering) -> float:
        """advisor.switch_cost: 쓰러뜨릴 때까지 잃는 HP 의 비율 (1 이상이면 먼저 쓰러진다)"""
        to_ko, to_die = f.hp / max(self.deal(m, f, True), .5), m.hp / max(self.deal(f, m, False), .5)
        return max((to_ko + entering) / max(to_die, .01), to_ko / A.LONG_FIGHT)

    def best(self, u, f):
        """가장 센 기술의 칸 (없으면 None)"""
        top, slot = -1, None
        for i, s in enumerate(u.c.skills):
            if u.pp[i] <= 0 or self.blocked(u, i):
                continue
            if not s.power or s.boom and u.hp > u.c.max_hp * .3:
                n = 0 if not s.power else 1
            else:
                lo, mid, hi, acc = self.look(u, f, i)[:4]
                n = mid * acc / (2 if s.slow and not s.hides else 1)
                if lo >= f.hp:
                    n = (500 if s.slow else 1000) * acc + min(u.pp[i], 8) + min(hi, 999) / 1000
            if n > top:
                top, slot = n, i
        return slot

    # ---- 우리 차례: 끝까지 쳐 볼 때의 간단한 규칙 ----
    def act(self):
        """("move", 칸) ("potion",) ("revive", 칸) ("boost", 도구) ("switch", 칸). mode 0 = 약을 넉넉히, 1 = 공격을 한 번 더 벌어 줄 때만"""
        u, f = self.u, self.f
        v = u.v
        if v.get("under") or v.get("recharge"):
            return "move", v.get("under", 1) - 1
        avg, worst = self.hits(f, u)
        fast, most = self.speed(u) > self.speed(f), u.c.max_hp
        if self.revives and u.hp >= most * .5:
            down = [i for i, m in enumerate(self.team) if m.hp <= 0]
            if down:
                return "revive", max(down, key=lambda i: self.team[i].c.level)
        full = min(most, u.hp + self.HEAL)
        what, times = self.plan.get(self.iu, ("", 0))
        if what:
            stat = 4 if what == "X SPECIAL" else 1
            if u.stages[stat] < 6 + times:
                if what == "DRAGON DANCE":
                    slot = next((i for i, s in enumerate(u.c.skills) if s.effect == "DRAGON_DANCE" and u.pp[i] > 0 and not self.blocked(u, i)), None)
                    if slot is not None and worst < most * .5:
                        if u.hp > worst:
                            return "move", slot
                        if self.pots and full > worst:
                            return ("potion",)
                elif self.boosts.get(what):
                    if u.hp > worst:
                        return "boost", what
                    if self.pots and u.hp < most and full > worst and avg < most * .75:
                        return ("potion",)
        strong = any(u.stages[k] > 6 for k in (1, 3, 4)) and f.hp / max(self.deal(u, f, True), .5) <= 3.2
        if not strong and not pinned(u, f) and (self.jf, self.iu) not in self.swapped:
            now = self.cost(u, f, 0)
            if now >= .35:
                got = min(((self.cost(m, f, 1), i) for i, m in enumerate(self.team) if m.hp > 0 and i != self.iu), default=None)
                if got and got[0] < .9 and got[0] + .3 < now:
                    self.swapped.add((self.jf, got[1]))
                    return "switch", got[1]
        slot = self.best(u, f)
        if self.pots and u.hp < most:
            ko = slot is not None and u.c.skills[slot].power and self.look(u, f, slot)[0] >= f.hp and self.look(u, f, slot)[3] >= .9
            dying = worst >= u.hp and u.hp < most * .6 and not ko and full > worst
            if (dying or u.hp < most * .5 and f.hp > f.c.max_hp * .25) and full > avg and (self.mode == 0 or self._buys(u.hp, full, (avg + worst) / 2, fast)):
                return ("potion",)
        return "move", slot

    @staticmethod
    def _buys(hp, full, hit, fast) -> bool:
        """약 하나로 공격을 한 번이라도 더 하게 되는지"""
        blows = lambda left: (max(0, math.ceil(left / hit)) if fast else max(0, math.ceil(left / hit) - 1)) if hit > 0 else 99
        return full > hit and blows(full - hit) > blows(hp)

    def after_faint(self):
        """우리 포켓몬이 쓰러진 뒤 내보낼 칸"""
        return min((i for i, m in enumerate(self.team) if m.hp > 0), key=lambda i: self.cost(self.team[i], self.f, 0))

    def _free(self, n):
        """상대가 쓰러진 뒤 다음 상대 n 앞에 내보낼 칸 (그대로면 None). 한 대도 맞지 않는다"""
        u = self.u
        if any(u.stages[k] > 6 for k in (1, 3, 4)) and n.hp / max(self.deal(u, n, True), .5) <= 3.2:
            return None
        now = self.cost(u, n, 0)
        if now < .35:
            return None
        got = min(((self.cost(m, n, 0), i) for i, m in enumerate(self.team) if m.hp > 0 and i != self.iu), default=None)
        return got[1] if got and got[0] < .9 and got[0] + .15 < now else None

    # ---- 상대 차례 ----
    def reply(self):
        f, v = self.f, self.f.v
        if v.get("under") or v.get("recharge"):
            return "move", v.get("under", 1) - 1
        j = self._foe_switch()
        if j is not None:
            return "switch", j
        if self.foe_items and (f.hp < f.c.max_hp // 4 or f.c.max_hp - f.hp > self.foe_heal) and (self.foe_items == self.foe_max or sum(m.hp > 0 for m in self.foes) <= self.foe_items + 1):
            return ("item",)
        return "move", Think(self, f, self.u).pick(self.flags)

    def _foe_switch(self):
        """pret ShouldSwitch 중 자주 나오는 것: 우리 마지막 기술이 안 통하거나 (1/2) 별로인 (1/3) 벤치가 2배 기술을 가졌다"""
        f, u = self.f, self.u
        last = u.v.get("landed")
        if last is None or pinned(f, u):
            return None
        last, r = u.c.skills[last], self.rng.random
        if any(s.power and times(s, u.c) >= 2 for s in f.c.skills) and r() < .9:
            return None
        if sum(max(0, x - 6) for x in f.stages[1:]) > 3:
            return None
        for want, odds in (("none", 2), ("weak", 3)):
            for j, m in enumerate(self.foes):
                if j == self.jf or m.hp <= 0:
                    continue
                t = times(last, m.c)
                if (t == 0 if want == "none" else 0 < t < 1) and any(s.power and times(s, u.c) >= 2 for s in m.c.skills) and r() * odds < 1:
                    return j
        return None

    def next_foe(self) -> int:
        """pret GetMostSuitableMonToSwitchInto: 우리 타입에 가장 약한 (원본의 실수) 순서로 보면서 2배 기술이 있는 것, 없으면 가장 아픈 것"""
        u = self.u
        left, types, bad = [j for j, m in enumerate(self.foes) if m.hp > 0 and j != self.jf], (u.c.types[0], u.c.types[-1]), set()
        while True:
            top, who = 0, None
            for j in left:
                if j not in bad:
                    d = 10
                    for t in types:
                        d = int(d * A.mult(t, self.foes[j].c.types))
                    if d > top:
                        top, who = d, j
            if who is None:
                break
            if any(s.power and times(s, u.c) >= 2 for s in self.foes[who].c.skills):
                return who
            bad.add(who)
        return max(left, key=lambda j: (max((self.look(self.foes[j], u, i)[2] for i, s in enumerate(self.foes[j].c.skills) if s.power > 1), default=0) & 255, -j))

    # ---- 한 턴 ----
    def enter(self, ours: bool, i: int, late: bool = False):
        """late: 쓰러진 자리에 (턴 끝에) 나온다. 다음 턴이 첫 턴이고, 그다음부터는 아니다 (pret isFirstTurn 2 -> 1 -> 0)"""
        old = self.u if ours else self.f
        if old.c.trait == "NATURAL_CURE" and old.hp > 0:
            old.cure()
        if ours:
            self.iu = i
        else:
            self.jf = i
        m, o = (self.u, self.f) if ours else (self.f, self.u)
        m.stages, m.v = [6] * 8, {"first": 1, "acted": 1} if late else {"first": 1}
        if m.tox:
            m.tox = 1
        if m.c.trait == "INTIMIDATE" and o.hp > 0 and o.c.trait not in CLEAR + ("HYPER_CUTTER",):
            o.stages[1] = max(0, o.stages[1] - 1)

    def stat(self, m, k, n):
        m.stages[k] = max(0, min(12, m.stages[k] + n))

    def hurt(self, m, n):
        m.hp = max(0, m.hp - max(1, int(n)))

    def ail(self, m, what):
        t, ab = m.c.types, m.c.trait
        if (m.status or self.screen.get((m is self.u, "SIDE_STATUS_SAFEGUARD"))
                or what == "BRN" and ("FIRE" in t or ab == "WATER_VEIL") or what in ("PSN", "TOX") and ("POISON" in t or "STEEL" in t or ab == "IMMUNITY")
                or what == "FRZ" and ("ICE" in t or ab == "MAGMA_ARMOR" or self.sky == "sun") or what == "PAR" and ab == "LIMBER"
                or what == "SLP" and ab in ("INSOMNIA", "VITAL_SPIRIT")):
            return
        m.status, m.tox, m.slp = "PSN" if what == "TOX" else what, int(what == "TOX"), self.rng.randint(2, 5) if what == "SLP" else 0
        if m.hold == "LUM" or m.hold == "CHESTO" and what == "SLP":
            m.cure()
            m.hold = ""

    def move(self, u, i):
        t, r = (self.f if u is self.u else self.u), self.rng.random
        v = u.v
        if u.hp <= 0 or t.hp <= 0:
            return
        if v.pop("recharge", 0):
            v["last"] = None
            return
        if u.status == "SLP":
            u.slp -= 2 if u.c.trait == "EARLY_BIRD" else 1
            if u.slp > 0:
                return
            u.status = ""
        if u.status == "FRZ":
            if r() < .8 and not (i is not None and u.c.skills[i].effect == "THAW_HIT"):
                return
            u.status = ""
        if v.pop("flinch", 0) or u.c.trait == "TRUANT" and v.get("lazy"):
            v.pop("under", 0)
            v["lazy"] = 0
            return
        if u.c.trait == "TRUANT":
            v["lazy"] = 1
        if v.get("conf"):
            v["conf"] -= 1
            if v["conf"] and r() < .5:
                a, d = A._stage(u.c.stats[0], u.stages[1]), max(1, A._stage(u.c.stats[1], u.stages[2]))
                self.hurt(u, ((2 * u.c.level // 5 + 2) * 40 * a // d) // 50 + 2)
                v.pop("under", 0)
                return
        if u.status == "PAR" and r() < .25 or v.get("love") and r() < .5:
            v.pop("under", 0)
            return
        if i is None:                                              # 발버둥
            self.hurt(t, 25)
            self.hurt(u, u.c.max_hp // 4)
            return
        s, tv = u.c.skills[i], t.v
        eff = s.effect
        if not s.power and v.get("taunt"):
            return
        if s.hides and not v.get("under"):
            v["under"] = i + 1
            u.pp[i] = max(0, u.pp[i] - 1)
            return
        if not v.pop("under", 0):
            u.pp[i] = max(0, u.pp[i] - (2 if t.c.trait == "PRESSURE" else 1))
        v["last"] = i
        v.setdefault("seen", set()).add(i)
        v.pop("landed", 0)
        if eff == "PROTECT" or eff == "ENDURE":
            n = v.get("prot", 0)
            v["prot"] = n + 1
            if r() < 1 / (1 << min(n, 3)) and eff == "PROTECT":
                v["shield"] = 1
            return
        v["prot"] = 0
        if eff not in _SELF:
            if tv.get("shield") or eff == "FAKE_OUT" and not v.get("first"):
                return
            if not self.found(t, s):
                return
            if eff == "OHKO":
                if t.c.level <= u.c.level and r() <= (30 + u.c.level - t.c.level) / 100 and t.c.trait != "STURDY":
                    t.hp = 0
                return
            if r() > self.look(u, t, i)[3]:
                return
        if s.power:
            self._strike(u, t, i, s, eff)
        else:
            self._change(u, t, eff, s)

    # 숨는 기술 -> 그래도 맞는 기술과 배수 (pret battle_scripts_1.s HITMARKER_IGNORE_*). 피드백 20:38 (game4): 폭타의 매그니튜드가 땅속에
    # 안 닿는다고 보고 "구멍파기 100%" 를 골랐다가, 두 배로 맞은 늪짱이가 쓰러져 마적에게 졌다 (물대포가 네 배로 먹히는데도)
    SKY = {"GUST": 2, "TWISTER": 2, "THUNDER": 1, "SKYUPPERCUT": 1}
    FOUND = {"DIG": {"EARTHQUAKE": 2, "MAGNITUDE": 2}, "DIVE": {"SURF": 2, "WHIRLPOOL": 2}, "FLY": SKY, "BOUNCE": SKY}

    @classmethod
    def found(cls, t, s) -> int:
        """숨은 포켓몬 t 가 기술 s 를 몇 배로 맞는지 (0 = 안 맞는다). 숨지 않았으면 1"""
        under = t.v.get("under")
        return cls.FOUND.get(t.c.skills[under - 1].name, {}).get(s.name, 0) if under else 1

    def _strike(self, u, t, i, s, eff):
        lo, mid, hi, _acc, raw = self.look(u, t, i)
        r, trait = self.rng.random, t.c.trait
        if hi == 0:
            return
        u.v["landed"] = i
        if lo == hi:
            d = mid
        else:
            d, edge = 0, 1 / 8 if eff in ("HIGH_CRITICAL", "BLAZE_KICK", "POISON_TAIL") else 1 / 16
            for _ in range(1 if s.hits == 1 else 2 if s.hits == 2 else self.rng.choice((2, 2, 2, 3, 3, 3, 4, 5))):
                d += raw * (2 if r() < edge and trait not in ("BATTLE_ARMOR", "SHELL_ARMOR") else 1) * (85 + int(r() * 16)) // 100
        d = max(1, int(d)) * max(1, self.found(t, s))
        real = min(d, t.hp)
        if eff == "EXPLOSION":
            u.hp = 0
        elif eff == "BRICK_BREAK":
            for x in ("SIDE_STATUS_REFLECT", "SIDE_STATUS_LIGHTSCREEN"):
                self.screen.pop((t is self.u, x), 0)
        self.hurt(t, d)
        if eff in ("RECOIL", "DOUBLE_EDGE") and u.c.trait != "ROCK_HEAD":
            self.hurt(u, max(1, real // (4 if eff == "RECOIL" else 3)))
        elif eff == "ABSORB":
            u.heal(max(1, real // 2))
        elif eff == "RECHARGE":
            u.v["recharge"] = 1
        elif eff == "OVERHEAT":
            self.stat(u, 4, -2)
        elif eff == "SUPERPOWER":
            self.stat(u, 1, -1)
            self.stat(u, 2, -1)
        if s.contact:
            if trait == "ROUGH_SKIN":
                self.hurt(u, u.c.max_hp // 16)
            elif trait in ("STATIC", "FLAME_BODY", "POISON_POINT") and r() < 1 / 3:
                self.ail(u, {"STATIC": "PAR", "FLAME_BODY": "BRN", "POISON_POINT": "PSN"}[trait])
        if t.hp <= 0:
            return
        if t.status == "FRZ" and s.type == "FIRE":
            t.status = ""
        self._extra(u, t, eff, s)

    def _extra(self, u, t, eff, s):
        """맞힌 뒤의 부가 효과 (확률)"""
        trait = t.c.trait
        if not s.chance or trait == "SHIELD_DUST" or self.rng.random() * 100 >= s.chance * (2 if u.c.trait == "SERENE_GRACE" else 1):
            return
        what = _AIL.get(eff)
        if what:
            self.ail(t, what)
        elif eff == "CONFUSE_HIT":
            self._confuse(t)
        elif eff in ("FLINCH_HIT", "FLINCH_MINIMIZE_HIT", "TWISTER", "SKY_ATTACK"):
            if trait != "INNER_FOCUS":
                t.v["flinch"] = 1
        elif eff.endswith("_DOWN_HIT") and trait not in CLEAR:
            self.stat(t, _DOWN[eff[:-9]], -1)
        elif eff == "ALL_STATS_UP_HIT":
            for k in range(1, 6):
                self.stat(u, k, 1)
        elif eff == "ATTACK_UP_HIT":
            self.stat(u, 1, 1)

    def _confuse(self, t):
        if not t.v.get("conf") and t.c.trait != "OWN_TEMPO" and not self.screen.get((t is self.u, "SIDE_STATUS_SAFEGUARD")):
            t.v["conf"] = self.rng.randint(2, 5)

    def _change(self, u, t, eff, s):
        """데미지가 없는 기술. 모르는 효과는 아무 일도 없는 것으로 친다"""
        us = u is self.u
        if eff in _WEATHER:
            self.sky, self.sky_left = _WEATHER[eff], 5
        elif eff in _SCREEN:
            self.screen.setdefault((us, _SCREEN[eff]), 5)
        elif eff in _UP:
            for k, n in _UP[eff]:
                self.stat(u, k, n)
        elif eff == "REST":
            if u.hp < u.c.max_hp:
                u.hp, u.status, u.tox, u.slp = u.c.max_hp, "SLP", 0, 3
                if u.hold in ("CHESTO", "LUM"):
                    u.cure()
                    u.hold = ""
        elif eff in ("RESTORE_HP", "SOFTBOILED", "MOONLIGHT", "SYNTHESIS", "MORNING_SUN"):
            u.heal(u.c.max_hp // 2)
        elif eff == "ATTRACT":
            if {u.c.sex, t.c.sex} == {"M", "F"} and t.c.trait != "OBLIVIOUS":
                t.v["love"] = 1
        elif eff in ("CONFUSE", "TEETER_DANCE", "SWAGGER", "FLATTER"):
            if eff in ("SWAGGER", "FLATTER"):
                self.stat(t, 1 if eff == "SWAGGER" else 4, 2 if eff == "SWAGGER" else 1)
            self._confuse(t)
        elif eff in ("WILL_O_WISP", "TOXIC", "SLEEP", "POISON"):
            self.ail(t, {"WILL_O_WISP": "BRN", "TOXIC": "TOX", "SLEEP": "SLP", "POISON": "PSN"}[eff])
        elif eff == "PARALYZE":
            if A.mult(s.type, t.c.types):
                self.ail(t, "PAR")
        elif eff == "LEECH_SEED":
            if "GRASS" not in t.c.types:
                t.v["seed"] = 1
        elif eff in _LESS:
            if t.c.trait not in CLEAR:
                self.stat(t, *_LESS[eff])
        elif eff == "HAZE":
            u.stages, t.stages = [6] * 8, [6] * 8
        elif eff == "BELLY_DRUM":
            if u.hp > u.c.max_hp // 2:
                u.hp -= u.c.max_hp // 2
                u.stages[1] = 12
        elif eff == "CURSE":
            if "GHOST" in u.c.types:
                self.hurt(u, u.c.max_hp // 2)
                t.v["curse"] = 1
            else:
                self.stat(u, 3, -1)
                self.stat(u, 1, 1)
                self.stat(u, 2, 1)
        elif eff == "ROAR":
            side = self.foes if us else self.team
            others = [i for i, m in enumerate(side) if m.hp > 0 and m is not t]
            if others and t.c.trait != "SUCTION_CUPS":
                self.enter(not us, self.rng.choice(others))
        else:
            self._bind(t, eff)

    def _bind(self, t, eff):
        """나와 있는 동안 상대를 묶는 기술"""
        if eff == "TAUNT":
            t.v["taunt"] = 2
        elif eff == "TORMENT":
            t.v["torment"] = 1
        elif eff == "MEAN_LOOK":
            t.v["trap"] = 1
        elif eff == "YAWN":
            if not t.status:
                t.v["yawn"] = 2
        elif eff == "ENCORE":
            if t.v.get("last") is not None and not t.v.get("encore"):
                t.v["encore"] = [t.v["last"], self.rng.randint(3, 6)]

    def end(self):
        """턴의 끝: 날씨, 씨뿌리기, 독, 화상, 지닌 열매"""
        a, b = self.u, self.f
        for m, o in ((a, b), (b, a)) if self.speed(a) >= self.speed(b) else ((b, a), (a, b)):
            if m.hp <= 0:
                continue
            v, most, t = m.v, m.c.max_hp, m.c.types
            if self.sky == "hail" and "ICE" not in t or self.sky == "sand" and not {"ROCK", "GROUND", "STEEL"} & set(t):
                self.hurt(m, most // 16)
            if v.get("seed") and m.hp > 0 and o.hp > 0:
                n = min(m.hp, max(1, most // 8))
                self.hurt(m, n)
                o.heal(n)
            if m.hp > 0 and m.status == "PSN":
                self.hurt(m, most // 16 * m.tox if m.tox else most // 8)
                m.tox += bool(m.tox)
            if m.hp > 0 and m.status == "BRN":
                self.hurt(m, most // 8)
            if m.hp > 0 and v.get("curse"):
                self.hurt(m, most // 4)
            if m.hp > 0:
                if m.hold in ("SITRUS", "ORAN") and m.hp <= most // 2:
                    m.heal(30 if m.hold == "SITRUS" else 10)
                    m.hold = ""
                elif m.hold == "LEFTOVERS":
                    m.heal(max(1, most // 16))
                if m.c.trait == "SHED_SKIN" and m.status and self.rng.random() < 1 / 3:
                    m.status, m.tox = "", 0
                elif m.c.trait == "SPEED_BOOST" and not v.get("first"):
                    self.stat(m, 3, 1)
                elif m.c.trait == "RAIN_DISH" and self.sky == "rain":
                    m.heal(max(1, most // 16))
            self._tick(m)
        if self.sky_left:
            self.sky_left -= 1
            if not self.sky_left:
                self.sky = ""
        for k in list(self.screen):
            self.screen[k] -= 1
            if not self.screen[k]:
                self.screen.pop(k)

    def _tick(self, m):
        """턴이 끝날 때 줄어드는 것들"""
        v = m.v
        if v.get("yawn"):
            v["yawn"] -= 1
            if not v["yawn"]:
                self.ail(m, "SLP")
        if v.get("taunt"):
            v["taunt"] -= 1
        if v.get("disable"):
            v["disable"][1] -= 1
            if v["disable"][1] <= 0:
                v.pop("disable")
        if v.get("encore"):
            v["encore"][1] -= 1
            if v["encore"][1] <= 0 or m.pp[v["encore"][0]] <= 0:
                v.pop("encore")
        v.pop("shield", 0)
        v.pop("flinch", 0)
        if v.get("acted"):
            v.pop("first", 0)
        else:
            v["acted"] = 1

    def step(self, mine=None):
        """한 턴. mine = 우리 행동 (없으면 act). 끝났으면 1 (이김) 이나 0, 아니면 None"""
        a, b = mine or self.act(), self.reply()
        self.turn += 1
        u = self.u
        if a[0] == "switch":
            self.enter(True, a[1])
        elif a[0] == "potion":
            self.pots -= 1
            u.heal(self.HEAL)
        elif a[0] == "cure":
            self.cures -= 1
            u.cure()
        elif a[0] == "revive":
            m = self.team[a[1]]
            m.hp, self.revives = m.c.max_hp // 2, self.revives - 1
            m.cure()
        elif a[0] == "boost":
            self.boosts[a[1]] -= 1
            self.stat(u, 4 if a[1] == "X SPECIAL" else 3 if a[1] == "X SPEED" else 1, 1)
        if b[0] == "switch":
            self.enter(False, b[1])
        elif b[0] == "item":
            self.foe_items -= 1
            self.f.heal(self.foe_heal)
            self.f.cure()
        acts = []
        for m, x in ((self.u, a), (self.f, b)):
            if x[0] == "move":
                acts.append((m.c.skills[x[1]].priority if x[1] is not None else 0, self.speed(m) + self.rng.random(), m, x[1]))
        acts.sort(key=lambda x: (-x[0], -x[1]))
        for _p, _s, m, i in acts:
            if m is self.u or m is self.f:
                self.move(m, i)
        self.end()
        return self.settle()

    def settle(self):
        """쓰러진 자리를 채운다"""
        alive = any(m.hp > 0 for m in self.team)
        if self.f.hp <= 0 and not any(m.hp > 0 for m in self.foes):
            return int(alive)
        if not alive:
            return 0
        if self.f.hp <= 0:
            if self.u.hp <= 0:
                self.enter(True, max((i for i, m in enumerate(self.team) if m.hp > 0), key=lambda i: self.team[i].c.level), True)
            j = self.next_foe()
            i = self.ask("next", j) if self.ask else self._free(self.foes[j])
            if i is not None:
                self.enter(True, i, True)
            self.enter(False, j, True)
        elif self.u.hp <= 0:
            self.enter(True, self.ask("send", None) if self.ask else self.after_faint(), True)
        return None

    def finish(self, mine=None, limit: int = 160) -> int:
        """끝까지 쳐 본다: 이기면 1. 처음만 mine: 한 턴의 행동, 쓰러진 자리에 내보내기 ("send", 칸),
        다음 상대가 나오기 전의 공짜 교체 ("next", 우리 칸 또는 None, 상대 칸)"""
        if mine and mine[0] in ("send", "next"):
            if mine[1] is not None:
                self.enter(True, mine[1], True)
            if mine[0] == "next":
                self.enter(False, mine[2], True)
            mine = None
        got = self.step(mine)
        while got is None and self.turn < limit:
            got = self.step()
        return got or 0

    # ---- 고르기 ----
    def choices(self) -> list:
        """지금 할 수 있는 행동 전부"""
        u, f = self.u, self.f
        if u.v.get("under") or u.v.get("recharge"):
            return [("move", u.v.get("under", 1) - 1)]
        out = [("move", i) for i, s in enumerate(u.c.skills) if u.pp[i] > 0 and not self.blocked(u, i) and (s.power and self.look(u, f, i)[2] or s.effect == "DRAGON_DANCE")]
        out = out or [("move", next((i for i, n in enumerate(u.pp) if n > 0 and not self.blocked(u, i)), None))]
        if self.pots and u.hp < u.c.max_hp:
            out.append(("potion",))
        if self.cures and (u.status or u.v.get("conf")):
            out.append(("cure",))
        if self.revives:
            out += [("revive", i) for i, m in enumerate(self.team) if m.hp <= 0]
        out += [("boost", k) for k, n in self.boosts.items() if n > 0 and u.stages[4 if k == "X SPECIAL" else 1] < 10]
        if not pinned(u, f):
            out += [("switch", i) for i, m in enumerate(self.team) if m.hp > 0 and i != self.iu]
        return out


def pinned(u, f) -> bool:
    """u 가 f 앞에서 나갈 수 없는지 (advisor.trapped 와 같은 규칙). 피드백 16:11 (game4, 민진): 자력 레어코일 앞의 보스로라를 대짱이로 바꾸는 것이
    가장 낫다며, 게임이 막는 교체를 세 번까지 되풀이했다"""
    his, types = f.c.trait if f.hp > 0 else "", {str(t).upper() for t in u.c.types}
    return bool(u.v.get("trap") or his == "SHADOW_TAG" or his == "MAGNET_PULL" and "STEEL" in types
                or his == "ARENA_TRAP" and "FLYING" not in types and u.c.trait != "LEVITATE")


_AIL = {"BURN_HIT": "BRN", "THAW_HIT": "BRN", "BLAZE_KICK": "BRN", "PARALYZE_HIT": "PAR", "THUNDER": "PAR", "FREEZE_HIT": "FRZ", "BLIZZARD": "FRZ",
        "POISON_HIT": "PSN", "POISON_TAIL": "PSN", "POISON_FANG": "TOX"}
_DOWN = {"ATTACK": 1, "DEFENSE": 2, "SPEED": 3, "SPECIAL_ATTACK": 4, "SPECIAL_DEFENSE": 5, "ACCURACY": 6, "EVASION": 7}
_WEATHER = {"RAIN_DANCE": "rain", "HAIL": "hail", "SUNNY_DAY": "sun", "SANDSTORM": "sand"}
_SCREEN = {"LIGHT_SCREEN": "SIDE_STATUS_LIGHTSCREEN", "REFLECT": "SIDE_STATUS_REFLECT", "SAFEGUARD": "SIDE_STATUS_SAFEGUARD"}
_UP = {**{f"{k}_UP{two}": ((n, 2 if two else 1),) for k, n in _DOWN.items() for two in ("", "_2")}, "DRAGON_DANCE": ((1, 1), (3, 1)), "CALM_MIND": ((4, 1), (5, 1)),
       "BULK_UP": ((1, 1), (2, 1)), "COSMIC_POWER": ((2, 1), (5, 1)), "MINIMIZE": ((7, 1),), "DEFENSE_CURL": ((2, 1),)}
_LESS = {f"{k}_DOWN{two}": (n, -2 if two else -1) for k, n in _DOWN.items() for two in ("", "_2")}
_SELF = {*_WEATHER, *_SCREEN, *_UP, "REST", "RESTORE_HP", "SOFTBOILED", "MOONLIGHT", "SYNTHESIS", "MORNING_SUN", "HAZE", "BELLY_DRUM", "CURSE"}


SAVE = .012                           # 약값 $1000 을 아끼는 것의 값 (이긴 판 = .6)
LAST = .001                           # 마지막 방에서의 값 (이긴 판 = 1): 약 넷을 남기는 것과 이길 확률 0.5% 를 같게 친다


def stock(b: Duel) -> float:
    """다음 방에 가져갈 약과 조각에서, 다친 만큼 채울 약을 뺀 값 ($1000 단위)"""
    return 1.2 * b.pots + 1.5 * b.revives - sum(2.1 if m.hp <= 0 else 1.2 * (1 - m.hp / m.c.max_hp) for m in b.team)


def worth(b: Duel, won: int, last: bool, had: float = 0.0) -> float:
    """끝난 판의 값. 이긴 판은 지금 (had) 보다 약을 덜 썼을수록 (다음 방에서 쓴다), 진 판은 줄인 상대의 HP 만큼 조금 더 쳐 준다.
    약이 많을 때 '이만하면 충분하다' 고 잘라 버리면 앞의 네 방에서 마구 마시고 윤진에게 진다 (모의전 게임4 Lv52/55/53, 약 49개: 18% -> 75%).
    마지막 방도 남긴 약을 조금은 쳐 준다. 피드백 22:46 (game2, 윤진): 어느 쪽이든 '100% 이긴다' 면 넉넉히 쓰는 규칙을 골라, 11분 동안 약 여덟 개와
    조각 여섯 개를 쓰고도 로파파가 남았다. 셈이 조금 틀려도 이기려면 약이 남아 있어야 한다"""
    if not won:
        return .1 * sum(1 - m.hp / m.c.max_hp for m in b.foes) / len(b.foes)
    return 1 + LAST * (stock(b) - had) if last else max(.15, .6 + SAVE * (stock(b) - had))


class Thought:
    """고른 행동과, 규칙대로 했을 때와 견준 이길 확률"""
    def __init__(self, move, wins, base, base_wins, games, rows):
        self.move, self.wins, self.base, self.base_wins, self.games, self.rows = move, wins, base, base_wins, games, rows


FIRST, BATCH, SURE = 16, 8, 1.0       # 규칙 둘을 견주는 판 수, 한 번에 더 쳐 보는 판 수, 규칙을 뒤집을 만큼 확실한 차이 (표준오차의 배수)


def think_send(b: Duel, kind: str, j=None, allowed=None, **kw) -> Thought:
    """내보낼 포켓몬을 앞을 내다보고 고른다. "send" = 쓰러진 자리에, "next" = 곧 나올 상대 j 앞에 (공짜로 바꾸거나 그대로).
    .move[1] 이 우리 칸 (그대로면 None)"""
    ok = [i for i, m in enumerate(b.team) if m.hp > 0 and i != b.iu and (allowed is None or i in allowed)]
    if kind == "send":
        base = b.after_faint()
        return think(b, moves=[("send", i) for i in ok], base=("send", base if base in ok else ok[0]), **kw)
    base = b._free(b.foes[j])
    return think(b, moves=[("next", i, j) for i in [None, *ok]], base=("next", base if base in ok else None, j), **kw)


def think(b: Duel, seconds: float = 1.5, last: bool = True, seed=None, rounds: int = 0, clock=time.monotonic, moves=None, base=None) -> Thought:
    """앞을 내다보고 고른다. 먼저 두 규칙 (act 의 mode) 중 나은 쪽을 정하고, 다른 행동은 그 규칙보다 뚜렷하게 나을 때만 고른다:
    비슷비슷한 행동 중에서 우연히 잘 나온 것을 매 턴 고르면 규칙보다도 못하다 (윤진전 24판에서 20%, 규칙은 39% 와 65%).
    moves, base = 한 턴의 행동이 아닌 것 (내보낼 포켓몬) 을 고를 때의 후보와 규칙의 답"""
    rng, until, luck, games, had = random.Random(seed), clock() + seconds, [], 0, stock(b)

    def play(move, mode, k):
        nonlocal games
        while len(luck) <= k:
            luck.append(rng.getrandbits(48))
        o = b.copy(random.Random(luck[k]))
        o.mode, games = mode, games + 1
        won = o.finish(move, b.turn + 160)
        return worth(o, won, last, had), won

    rule = [base, base]
    if moves is None:
        moves = b.choices()
        for mode in (0, 1):
            o = b.copy(random.Random(1))
            o.mode = mode
            rule[mode] = o.act()
    if len(moves) == 1:
        return Thought(moves[0], 0, moves[0], 0, 0, [])
    runs = [[play(rule[m], m, k) for k in range(FIRST)] for m in (0, 1)]
    mode = max((0, 1), key=lambda m: sum(v for v, _ in runs[m]))
    base, mine = rule[mode], runs[mode]
    live = {m: [] for m in moves if m != base}
    if last and sum(w for _, w in mine) == FIRST and sum(v for v, _ in mine) >= (1 - 3 * LAST) * FIRST:     # 약도 거의 안 쓰고 다 이긴다
        live = {}
    done = {}
    while live and clock() < until and (not rounds or max(len(g) for g in live.values()) < rounds):
        n = max(len(g) for g in live.values()) + BATCH
        while len(mine) < n:
            mine.append(play(base, mode, len(mine)))
        for m, got in list(live.items()):
            while len(got) < n:
                got.append(play(m, mode, len(got)))
            d = [x[0] - y[0] for x, y in zip(got, mine)]
            avg = sum(d) / n
            err = math.sqrt(sum((x - avg) ** 2 for x in d) / n / n) + .5 / n
            done[m] = (avg, err, sum(w for _, w in got) / n, n)
            if avg + 1.3 * err < 0:
                del live[m]
    wins = sum(w for _, w in mine) / len(mine)
    rows = sorted(((a, e, w, m, n) for m, (a, e, w, n) in done.items()), key=lambda x: -x[0])
    good = [r for r in rows if r[0] > SURE * r[1] and r[3] in live]
    pick = max(good, key=lambda r: r[0] - SURE * r[1]) if good else None
    return Thought(pick[3] if pick else base, pick[2] if pick else wins, base, wins, games, rows)
