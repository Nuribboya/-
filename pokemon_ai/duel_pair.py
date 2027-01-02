"""앞을 내다보는 2:2 배틀 (풍과 란): 지금 장면에서 남은 배틀을 여러 번 끝까지 쳐 보고, 둘의 기술과 약을 함께 고른다. 1:1 은 duel.

왜: 규칙 (pairs.plan) 은 한 턴만 보고, 약은 HP 가 낮은 쪽에게 정해진 기준으로만 썼다. 모의전 (Lv46/38/42 대짱이 팀, 약 10개) 에서 규칙은 36% 를
이기고, 같은 레벨로 이렇게 고르면 90% 안팎이다. 레벨을 올리는 데 드는 게임 시간 (2회차: 팀마다 4~8시간) 을 판단으로 줄인다.

데미지와 상대의 기술 점수는 duel 그대로다. 2:2 에서 상대는 우리 둘 각각에게 점수를 매겨 가장 높은 쪽을 때린다 (pret ChooseMoveOrAction_Doubles).
변화 기술은 풍과 란의 넷이 쓰는 것만 옮겼다 -> 쓰는 쪽 (agent_pair) 이 다른 2:2 에서는 부르지 않는다.
"""

from __future__ import annotations

import copy
import itertools
import math
import random
import time
from types import SimpleNamespace

from . import duel as D
from . import pairs
from .advisor import _damage

OURS, THEIRS = (0, 2), (1, 3)          # 자리 번호 (왼쪽, 오른쪽)
WIDE = pairs.BOTH | pairs.ALL
SCREEN = (False, "SIDE_STATUS_LIGHTSCREEN")
LIMIT = 120


class Pair:
    """2:2 한 판. b = duel.Duel (팀, 상대, 날씨, 난수), on/off = 나와 있는 칸 (우리, 상대)"""
    def __init__(self, b, on, off, pots=0, heal_at=0.5):
        self.b, self.on, self.off, self.pots, self.heal_at = b, list(on), list(off), pots, heal_at
        self.items, self.light = b.foe_items, b.screen.get(SCREEN, 0)
        b.screen = {}
        self.turn = b.turn

    def copy(self, rng):
        o = object.__new__(Pair)
        o.__dict__.update(self.__dict__)
        o.b, o.on, o.off = self.b.copy(rng), self.on[:], self.off[:]
        return o

    def up(self, ours: bool) -> list:
        """[(자리, 파티 칸, 포켓몬)]: 나와 있고 살아 있는 쪽"""
        seats, team, at = (OURS, self.b.team, self.on) if ours else (THEIRS, self.b.foes, self.off)
        return [(s, i, team[i]) for s, i in zip(seats, at) if i is not None and team[i].hp > 0]

    def view(self, m, ours: bool):
        """pairs 가 읽는 모양"""
        v = self.b._stand(m, 2 if self.light and not ours else 0)
        v.moves = [copy.copy(s.mv) for s in m.c.skills]
        for mv, n in zip(v.moves, m.pp):
            mv.pp = n
        v.confused, v.attracted = bool(m.v.get("conf")), False
        return v

    def scene(self):
        seat = {s: self.view(m, s in OURS) for ours in (True, False) for s, _, m in self.up(ours)}
        return SimpleNamespace(battle_kind="trainer double", battle_player=seat.get(0), battle_partner=seat.get(2), battle_enemy=seat.get(1), battle_enemy2=seat.get(3))

    # ---- 규칙: 끝까지 쳐 볼 때 우리가 두는 수 (pairs.plan 과 _battle_heal) ----
    def rule(self, only=None) -> list:
        """[(자리, ("move", 칸, 상대의 파티 칸 또는 None) | ("potion", 파티 칸))]"""
        mine, st = self.up(True), self.scene()
        free = [s for s, _, m in mine if not m.v.get("dig") and (only is None or s in only)]
        out = [(s, ("move", *m.v["dig"])) for s, _, m in mine if m.v.get("dig")]
        foes = [v for v in (st.battle_enemy, st.battle_enemy2) if v]
        if self.pots and free and only is None:
            for s, i, m in sorted(mine, key=lambda x: x[2].hp / x[2].c.max_hp):
                me, top = st.battle_partner if s else st.battle_player, 0
                if m.v.get("dig") or m.hp > m.c.max_hp * 0.75 or m.c.level < self.least:
                    continue
                for f in foes:
                    top = max([top] + [(_damage(f, me, mv, len(mine) == 2) or (0, 0, 0))[2] for mv in f.moves if mv.power])
                if m.hp < m.c.max_hp * self.heal_at or m.hp <= top:
                    out.append((free.pop(0), ("potion", i)))
                    break
        if free:
            seat = {s: i for s, i, _ in self.up(False)}
            for s, _, slot, aim in pairs.plan(st, None if len(free) == len(mine) else set(free)) or ():
                if s in free and slot is not None:
                    out.append((s, ("move", slot, seat.get(aim))))
        return out

    @property
    def least(self) -> int:
        """약을 줄 만한 포켓몬: 가장 센 것보다 14레벨 넘게 낮지 않다 (도우미에게는 안 쓴다)"""
        return max(m.c.level for m in self.b.team) - 14

    def choices(self, only=None) -> list:
        """이번 턴에 해 볼 것들 (규칙의 답이 맨 앞)"""
        mine, foes, b = self.up(True), self.up(False), self.b
        healer = next((s for s, _, m in mine if not m.v.get("dig") and (only is None or s in only)), None)
        rows = []
        for s, _, m in mine:
            if m.v.get("dig"):
                rows.append([(s, ("move", *m.v["dig"]))])
                continue
            if only is not None and s not in only:
                continue
            best = {}
            for k, sk in enumerate(m.c.skills):
                if not sk.power or m.pp[k] <= 0 or sk.boom:
                    continue
                wide = sk.id in WIDE
                for aim, targets in [(None, foes)] if wide else [(i, [(x, i, f)]) for x, i, f in foes]:
                    worth = sum((d := b.look(m, f, k))[1] * d[3] / f.c.max_hp for _, _, f in targets) * (0.5 if sk.slow else 1) / (len(targets) if sk.id in pairs.BOTH else 1)
                    if worth > best.get(aim, (0,))[0]:
                        best[aim] = (worth, (s, ("move", k, aim)))
            row = [x for _, x in best.values()]
            if s == healer and self.pots:
                row += [(s, ("potion", i)) for _, i, u in mine if u.hp <= u.c.max_hp * 0.7 and not u.v.get("dig") and u.c.level >= self.least]
            rows.append(row or [(s, ("none",))])
        first = self.rule(only)
        return [first] + [c for c in map(list, itertools.product(*rows)) if sorted(c) != sorted(first)]

    # ---- 한 턴 ----
    def fill(self) -> None:
        """쓰러진 자리에 다음 포켓몬: 우리는 _double_replace 의 차례 (pairs.reserve_cost), 상대는 파티 차례"""
        b = self.b
        for k in (0, 1):
            if self.on[k] is not None and b.team[self.on[k]].hp <= 0:
                rest = [i for i, m in enumerate(b.team) if m.hp > 0 and i not in self.on]
                if rest:
                    foes = [self.view(f, False) for _, _, f in self.up(False)]
                    mate = next((self.view(m, True) for _, _, m in self.up(True)), None)
                    self.on[k] = min(rest, key=lambda i: pairs.reserve_cost(self.view(b.team[i], True), foes, mate)) if len(rest) > 1 else rest[0]
            if self.off[k] is not None and b.foes[self.off[k]].hp <= 0:
                self.off[k] = next((i for i, m in enumerate(b.foes) if m.hp > 0 and i not in self.off), self.off[k])

    def reply(self) -> list:
        """상대의 행동: [(포켓몬, 기술 칸, 우리 포켓몬)]. 약을 쓴 쪽은 빠진다"""
        b, out, pick = self.b, [], self.b.rng.choice
        mine = self.up(True)
        for _, j, f in self.up(False):
            if self.items and f.hp < f.c.max_hp // 4:
                self.items -= 1
                f.heal(b.foe_heal)
                continue
            rows = []
            b.jf, b.screen = j, {SCREEN: self.light} if self.light else {}
            for _, i, u in mine:
                b.iu = i
                mind = D.Think(b, f, u)
                score = [mind.score(k, b.flags) if f.pp[k] > 0 else -1 for k in range(len(f.c.skills))]
                top = max(score)
                rows.append((top, pick([k for k, n in enumerate(score) if n == top]), u))
            b.screen = {}
            top = max(x[0] for x in rows)
            _, k, u = pick([x for x in rows if x[0] == top])
            out.append((f, k, u))
        return out

    def step(self, acts=None) -> None:
        b, r = self.b, self.b.rng.random
        acts = self.rule() if acts is None else acts
        seat, order = {s: m for s, _, m in self.up(True)}, []
        foes = [f for _, _, f in self.up(False)]
        for s, (kind, *rest) in acts:
            if kind == "potion" and self.pots:
                self.pots -= 1
                b.team[rest[0]].heal(b.HEAL)
            elif kind == "move" and s in seat:
                order.append((seat[s], rest[0], foes[0] if rest[1] is None else b.foes[rest[1]], True))
        order += [(*x, False) for x in self.reply()]
        order.sort(key=lambda x: (-x[0].c.skills[x[1]].priority, -b.speed(x[0]), r()))
        for who, k, at, ours in order:
            if who.hp > 0:
                self.act(who, k, at, ours)
        self.light = max(0, self.light - 1)
        if b.sky_left:
            b.sky_left -= 1
            b.sky = b.sky if b.sky_left else ""
        for _, _, m in self.up(True) + self.up(False):
            if m.status in ("PSN", "BRN"):
                m.hp = max(0, m.hp - m.c.max_hp // 8)
        self.turn += 1

    def act(self, who, k: int, at, ours: bool) -> None:
        b, r, v = self.b, self.b.rng.random, who.v
        s = who.c.skills[k]
        if who.status == "SLP":
            who.slp -= 1
            if who.slp > 0:
                return
            who.status = ""
        if who.status == "FRZ" and r() > 0.2 or who.status == "PAR" and r() < 0.25:
            return
        if v.get("conf"):
            v["conf"] -= 1
            if v["conf"] > 0 and r() < 0.5:
                who.hp = max(0, who.hp - max(1, who.c.max_hp // 10))
                v.pop("dig", None)
                return
        if s.slow and ours and not v.get("dig"):
            v["dig"] = (k, next(i for i, f in enumerate(b.foes) if f is at))
            who.pp[k] -= 1
            return
        if not v.pop("dig", None):
            who.pp[k] = max(0, who.pp[k] - 1)
        targets = [m for _, _, m in self.up(not ours)]
        if not targets:
            return
        if not s.power:
            self.other(s.name, who, at)
            return
        two = len(targets) == 2
        if s.id not in WIDE:
            targets = [at if at.hp > 0 else targets[0]]
        elif s.id in pairs.ALL:
            targets = targets + [m for _, _, m in self.up(ours) if m is not who]
        for d in targets:
            if d.v.get("dig") and s.name != "EARTHQUAKE":
                continue
            low, _, high, hit = b.look(who, d, k)[:4]
            if not high or r() > hit:
                continue
            n = low + (high - low) * r()
            n *= (2 if r() < 1 / 16 else 1) * (0.5 if s.id in pairs.BOTH and two else 1) * (2 if d.v.get("dig") else 1)
            if ours and self.light and not s.phys and d in b.foes:
                n *= 2 / 3
            n = min(d.hp, max(1, int(n)))
            d.hp -= n
            if d.hold == "SITRUS" and 0 < d.hp <= d.c.max_hp // 2:
                d.hold = ""
                d.heal(30)
            if s.effect in ("RECOIL", "DOUBLE_EDGE"):
                who.hp = max(0, who.hp - n // (4 if s.effect == "RECOIL" else 3))
            if s.effect == "OVERHEAT":
                who.stages[4] = max(0, who.stages[4] - 2)

    def other(self, name: str, who, at) -> None:
        """풍과 란의 넷이 쓰는 변화 기술"""
        b, rng = self.b, self.b.rng
        if name == "LIGHTSCREEN":
            self.light = self.light or 5
        elif name == "SUNNYDAY":
            b.sky, b.sky_left = "sun", 5
        elif name == "CALMMIND":
            for k in (4, 5):
                who.stages[k] = min(12, who.stages[k] + 1)
        elif name == "CONFUSERAY" and at.hp > 0 and not at.v.get("conf"):
            at.v["conf"] = rng.randint(2, 5)
        elif name == "HYPNOSIS" and at.hp > 0 and not at.status and rng.random() < 0.6:
            at.status, at.slp = "SLP", rng.randint(2, 5)

    def finish(self, first=None) -> float:
        """끝까지 친 점수: 이기면 1. 비슷하면 상대를 더 깎고 우리가 더 남은 쪽"""
        end = self.turn + LIMIT
        acts = first
        while self.turn < end:
            self.fill()
            if not self.up(True) or not self.up(False):
                break
            self.step(acts)
            acts = None
        part = lambda team: sum(m.hp / m.c.max_hp for m in team) / len(team)
        won = not any(m.hp > 0 for m in self.b.foes)
        self.won = won
        return won - 0.25 * part(self.b.foes) + 0.1 * part(self.b.team)


class Choice:
    """고른 것. acts = [(자리, 행동)], wins/base_wins = 쳐 본 배틀에서 이긴 몫 (고른 것, 규칙의 답), games = 쳐 본 배틀 수"""
    def __init__(self, acts, base, wins, base_wins, games):
        self.acts, self.base, self.wins, self.base_wins, self.games = acts, base, wins, base_wins, games
        self.names = {}                       # 상대의 파티 칸 -> (종, 레벨)


def think(p: Pair, seconds: float = 3.0, rounds: int = 0, only=None, seed=None, clock=time.monotonic) -> Choice:
    """후보마다 끝까지 쳐 보고, 못한 절반을 버리며 남은 것을 더 쳐 본다. rounds: 시간 대신 단계마다 이만큼 (시험용)"""
    todo = p.choices(only)
    seed = random.randrange(1 << 30) if seed is None else seed
    score, wins, games, live = [0.0] * len(todo), [0] * len(todo), [0] * len(todo), list(range(len(todo)))
    phases, started, z = math.ceil(math.log2(len(todo))) + 1, clock(), 0
    for n in range(phases):
        done = 0
        while done < rounds if rounds else done < 2 or clock() - started < seconds * (n + 1) / phases:
            for c in live:
                q = p.copy(random.Random(seed + z))                  # 후보마다 같은 운으로 견준다
                score[c] += q.finish(todo[c])
                wins[c] += q.won
                games[c] += 1
            done, z = done + 1, z + 1
        live = sorted(live, key=lambda c: -score[c] / games[c])[:max(2, len(live) // 2)]
    top = live[0]
    got = Choice(todo[top], todo[0], wins[top] / games[top], wins[0] / games[0], sum(games))
    got.names = {i: (f.c.species_id, f.c.level) for i, f in enumerate(p.b.foes)}
    return got
