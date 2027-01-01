"""2:2 배틀의 계산: 둘이서 누구를 무슨 기술로 때릴지, 쓰러진 자리에 누구를 낼지.

점검 12/29 (사용자: 상성 관련해서 오류가 많았던 것 같다): 전에는 둘 다 늘 왼쪽 상대를 보고 기술을 골라 왼쪽만 때렸다. 오른쪽 상대에게 4배인
기술이 있어도, 파도타기가 둘 다 맞아도, 지진이 옆의 우리 포켓몬까지 때려도 몰랐다.

세는 것은 하나뿐이다: 상대를 다 쓰러뜨릴 때까지 우리가 잃는 HP 의 몫 (작을수록 좋다). 그래서 아픈 상대와 금방 쓰러지는 상대를 먼저 함께 때린다.
"""

from __future__ import annotations

from itertools import product

from . import advisor as A
from .gamedata import MOVES

# pret battle_moves.h .target (두 게임이 같다)
BOTH = A.HITS_BOTH                             # 상대 둘 다. 둘이 서 있으면 데미지는 절반
ALL = frozenset((89, 120, 153, 222))           # 지진, 자폭, 대폭발, 매그니튜드: 옆의 우리 편도 맞는다. 절반이 되지 않는다
RANDOM = frozenset((37, 80, 200, 253))         # 난동부리기, 꽃잎댄스, 역린, 소란피기: 상대를 고를 수 없다
RECOIL, ROCK_HEAD = {"RECOIL": 1 / 4, "DOUBLE_EDGE": 1 / 3}, 69       # 준 데미지의 이만큼을 우리도 잃는다 (돌머리는 빼고)
SLOW = 8.0                                     # 턴: 이보다 오래 걸리면 못 쓰러뜨리는 것과 같다
STANDING = 0.5                                 # 쓰러뜨리지 못한 상대는 이번에도 때린다 (평균 반 턴)


def standing(state) -> tuple:
    """(우리가 기술을 고를 포켓몬들, 살아 있는 상대들 (왼쪽, 오른쪽 차례), 스스로 싸우는 우리 편). 자리 번호: 우리 0, 2 / 상대 1, 3"""
    both = "partner" in (getattr(state, "battle_kind", "") or "")            # 옆은 성호의 포켓몬
    mate = getattr(state, "battle_partner", None)
    up = lambda m: m is not None and m.hp > 0
    mine = [(b, m) for b, m in ((0, state.battle_player), (2, None if both else mate)) if up(m)]
    foes = [(b, f) for b, f in ((1, state.battle_enemy), (3, getattr(state, "battle_enemy2", None))) if up(f)]
    return mine, foes, mate if both and up(mate) else None


def _pace(mv) -> float:
    """두 턴에 한 번 때리는 기술은 턴마다 절반"""
    return 0.5 if mv.name.upper() in A.TWO_TURN or mv.name.upper() in A.HIDE_FIRST else 1.0


def _attacks(mon) -> list:
    return [(i, mv) for i, mv in enumerate(mon.moves or []) if mv.pp > 0 and mv.power and mv.type and not A._self_ko(mv)]


def _best(user, target) -> float:
    """이 상대 하나에게 한 턴에 주는 평균 데미지"""
    return max((full[1] * full[3] * _pace(mv) for _, mv in _attacks(user) if (full := A._damage(user, target, mv))), default=0.0) * _idle(user)


def _idle(mon) -> float:
    """이 포켓몬이 한 턴에 실제로 움직이는 몫"""
    move = {"SLP": 0.4, "FRZ": 0.4, "PAR": 0.75}.get((mon.status or "")[:3], 1.0)
    return move * (0.5 if getattr(mon, "attracted", False) else 1.0) * (0.5 if getattr(mon, "confused", False) else 1.0)


def _threat(foe, ours) -> float:
    """상대 하나가 한 턴에 우리에게서 깎는 HP 의 몫: 가장 아픈 기술로. 둘 다 맞는 기술은 더한다"""
    worst, top = 0.0, max(m.level for m in ours)
    for _, mv in _attacks(foe):
        part = [min(1.0, full[1] * full[3] * _pace(mv) / max(m.hp, 1)) * (m.level / top) ** 2
                for m in ours if (full := A._damage(foe, m, mv, len(ours) == 2))]
        worst = max(worst, sum(part) if mv.id in BOTH or mv.id in ALL else max(part, default=0.0))
    return max(worst, 0.05) * _idle(foe)


def _ahead(left, rates, threats) -> float:
    """상대들의 HP 가 left 만큼 남았을 때 앞으로 잃을 몫: 두 상대를 차례로 함께 때린다고 보고, 나은 차례로"""
    alive = [k for k, h in enumerate(left) if h > 0]
    best = 0.0 if not alive else None
    for order in {tuple(alive), tuple(reversed(alive))} if alive else ():
        t = cost = 0.0
        for k in order:
            t += min(left[k] / max(rates[k], 0.5), SLOW)
            cost += threats[k] * (t + STANDING)
        best = cost if best is None else min(best, cost)
    return best


def _speed(mon) -> float:
    stats = A.real_stats(mon)
    return A._stage(stats[2], (mon.stages or (6,) * 8)[3]) * (0.25 if "PAR" in (mon.status or "") else 1)


def _land(pick, left) -> list:
    """기술 하나를 쓴 뒤의 [(확률, 상대들의 남은 HP)]. 맞을지와 데미지의 폭 (최소, 평균, 최대) 을 나눠 본다"""
    if pick is None:
        return [(1.0, left)]
    _slot, aim, mv, blows = pick
    out = []
    aims = [aim] if aim is not None else list(range(len(left)))
    wide = mv.id in BOTH or mv.id in ALL
    for group in [aims] if wide else [[k] for k in aims]:                  # 고를 수 없는 기술은 어느 쪽에 맞을지 모른다
        share = 1.0 if wide else 1 / len(aims)
        if not wide and left[group[0]] <= 0:                               # 고른 상대가 먼저 쓰러졌으면 옆의 상대에게 간다
            group = [k for k in range(len(left)) if left[k] > 0] or group
        again = 2 if mv.id in BOTH and len(left) == 2 and min(left) <= 0 else 1      # 하나만 남았으면 절반이 되지 않는다
        hit = max(blows[k][3] for k in group)
        out.append((share * (1 - hit), left))
        for r in range(3):
            new = list(left)
            for k in group:
                if new[k] > 0:
                    lost = blows[k][r] * again
                    new[k] = max(0, new[k] - lost) if _pace(mv) == 1 else max(1, new[k] - lost / 2)
            out.append((share * hit / 3, new))
    return [(p, h) for p, h in out if p > 0]


def plan(state, only=None) -> list | None:
    """이번 턴에 쓸 [(자리, 포켓몬, 기술 칸 또는 None, 때릴 상대의 자리 또는 None)]. 능력치를 못 읽으면 None.
    상대의 자리가 None 이면 고를 것이 없는 기술 (둘 다 맞거나 상대가 하나). only: 이번에 기술을 고르는 자리들 (옆이 약을 썼으면 하나)"""
    mine, foes, ally = standing(state)
    if not mine or not foes or any(not A.real_stats(m) for _, m in mine + foes):
        return None
    ours = [m for _, m in mine] + ([ally] if ally else [])
    enemies = [f for _, f in foes]
    threats = [_threat(f, ours) for f in enemies]
    rates = [sum(_best(m, f) * (0.5 if m is ally else 1) for m in ours) for f in enemies]
    options = []
    for b, m in mine:
        own, moves = [], _idle(m)
        for i, mv in _attacks(m) if only is None or b in only else ():
            blows = [A._damage(m, f, mv, len(enemies) == 2) for f in enemies]
            if any(x is None for x in blows):
                return None
            blows = [(*x[:3], x[3] * moves) for x in blows]
            if mv.id in BOTH or mv.id in ALL or mv.id in RANDOM or len(enemies) == 1:
                own += [(i, None, mv, blows)] if any(x[1] for x in blows) else []
            else:
                own += [(i, k, mv, blows) for k in range(2) if blows[k][1]]
        options.append(own or [None])
    turn = sorted(range(len(mine)), key=lambda k: -_speed(mine[k][1]))
    top = max(m.level for m in ours)

    def side(k, pick) -> float:
        """옆의 우리 편이 맞는 몫, 반동, PP 가 얼마 안 남은 기술을 아끼는 몫"""
        if pick is None:
            return 0.0
        mv, user = pick[2], mine[k][1]
        back = 0 if user.ability == ROCK_HEAD else RECOIL.get(MOVES.get(mv.id, ("",) * 6)[5], 0)
        lost = back * max(x[1] * x[3] for x in pick[3]) / max(user.hp, 1)
        for m in ours if mv.id in ALL else ():
            if m is not user:
                full = A._damage(user, m, mv)
                part = full[1] * full[3] / max(m.hp, 1) if full else 0.0
                lost += (min(1.0, part) + (0.5 if part >= 1 else 0)) * (m.level / top) ** 2
        return lost + 0.02 * max(0, 8 - mv.pp) / 8

    def cost(picks) -> float:
        cases = [(1.0, [f.hp for f in enemies])]
        for k in turn:
            cases = [(p * q, h) for p, left in cases for q, h in _land(picks[k], left)]
        return sum(p * _ahead(h, rates, threats) for p, h in cases) + sum(side(k, x) for k, x in enumerate(picks))
    best = min(product(*options), key=cost)
    return [(b, m, x[0] if x else None, foes[x[1]][0] if x and x[1] is not None else None) for (b, m), x in zip(mine, best)]


def reserve_cost(mon, foes, mate=None) -> tuple:
    """쓰러진 자리에 낼 포켓몬의 순서 (작을수록 먼저): 두 상대를 쓰러뜨리는 데 걸리는 턴 / 둘에게 맞으며 버티는 턴"""
    if not foes or not A.real_stats(mon) or any(not A.real_stats(f) for f in foes):
        return 1, 0.0, -mon.level, -mon.hp
    turns = sum(min(f.hp / max(_best(mon, f), 0.5), SLOW) for f in foes)
    pair = mate is not None and mate.hp > 0
    take = sum(max((full[1] * full[3] * _pace(mv) for _, mv in _attacks(f) if (full := A._damage(f, mon, mv, pair))), default=0.0) * _idle(f)
               for f in foes)
    return 0, turns / (mon.hp / max(take, 0.5)), -mon.level, -mon.hp


def tips(state) -> list[str]:
    """모델에게 주는 조언: 실제로 나갈 기술과 상대를 그대로 적는다"""
    chosen = [x for x in plan(state) or [] if x[2] is not None]
    if not chosen:
        return []
    foes = dict(standing(state)[1])
    out = [f"DOUBLE BATTLE: {' and '.join(m.species for _, m, _, _ in chosen)} fight together against "
           + " and ".join(f"{f.species} <{'/'.join(A.types_of(f))}> HP {f.hp}/{f.max_hp}" for f in foes.values()) + "."]
    for _, m, slot, aim in chosen:
        mv = m.moves[slot]
        hit = [foes[aim]] if aim else list(foes.values())
        out.append(f"PLAN: {m.species} uses {mv.name} (" + ", ".join(f"{A.word(A.times(mv, f))} on {f.species}" for f in hit) + ").")
    return out + [f"Use the fight tool with {chosen[0][1].moves[chosen[0][2]].name}: both moves and their targets are chosen for you."]
