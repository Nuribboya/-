"""AI 가 방송에서 하는 말 속의 타입 상성이 진짜인지 확인하고, 틀렸으면 고친다.

피드백(사용자 화면): SCOUT 가 'Hyper Fang against Charizard, which is super effective' 라고 말함 (실제로는 1배). 작은 모델은
Advice 에 배율이 적혀 있어도 말은 지어낸다. 말은 화면과 목소리로 그대로 나가므로, 내보내기 직전에 게임의 타입표로 확인한다.

honest(말, 상태, 행동):
1. 문장마다 상성 이야기 (super effective, weak to, resists, immune, type advantage, 'a Fire type' ...) 를 찾는다.
2. 말한 기술/타입/포켓몬으로 배율을 계산해 맞으면 그대로 둔다. 확인할 수 없는 상성 이야기는 틀린 것으로 본다.
3. 틀린 부분만 잘라 낸다. 잘라서 말이 안 되면 진짜 배율로 만든 짧은 문장으로 바꾼다.
행동은 바꾸지 않는다: 말만 고친다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .advisor import ABILITY_LEVITATE, ABILITY_WONDER_GUARD, GYMS, map_key, mult, types_of
from .gamedata import MOVES, SPECIES
from .personas import PERSONAS

TYPES = {"normal": "NORMAL", "fire": "FIRE", "water": "WATER", "grass": "GRASS", "electric": "ELECTR", "ice": "ICE",
         "fighting": "FIGHT", "poison": "POISON", "ground": "GROUND", "flying": "FLYING", "psychic": "PSYCHC", "bug": "BUG",
         "rock": "ROCK", "ghost": "GHOST", "dragon": "DRAGON", "dark": "DARK", "steel": "STEEL"}
# pret include/constants/abilities.h: 이 특성은 그 타입을 받지 않는다
ABSORB = {10: "ELECTR", 11: "WATER", 18: "FIRE", ABILITY_LEVITATE: "GROUND"}
# pret species_info.h: 특성이 LEVITATE 하나뿐인 종류 (배틀 밖에서는 특성을 읽지 않으므로)
FLOATS = {"GASTLY", "HAUNTER", "GENGAR", "KOFFING", "WEEZING", "MISDREAVUS", "UNOWN", "BALTOY", "CLAYDOL", "VIBRAVA", "FLYGON",
          "LUNATONE", "SOLROCK", "DUSKULL", "LATIAS", "LATIOS", "CHIMECHO"}
# 데미지가 타입 배율과 상관없는 기술: 안 통하는 상대만 있고 '효과가 굉장했다' 는 없다
FLAT = {"OHKO", "SONICBOOM", "COUNTER", "LEVEL_DAMAGE", "DRAGON_RAGE", "BIDE", "PSYWAVE", "SUPER_FANG", "MIRROR_COAT",
        "ENDEAVOR"}


@dataclass(frozen=True)
class Mon:
    name: str
    types: tuple
    ability: int = 0
    moves: tuple = ()          # 배틀 중인 포켓몬만: 위력 있는 기술의 Hit


@dataclass(frozen=True)
class Hit:
    """공격 하나: 기술이거나 타입 (name = '')"""
    type: str
    name: str = ""
    power: int = 1
    effect: str = ""


@dataclass
class Word:
    """문장 속의 이름 하나"""
    start: int
    end: int
    kind: str                  # hit(기술) / type / mon / foe('the enemy')
    value: object


@dataclass
class Scene:
    me: Mon | None = None
    foe: Mon | None = None
    beside: tuple = ()                             # 2:2: 우리 오른쪽, 상대 오른쪽
    party: dict = field(default_factory=dict)      # map_key(종류) -> Mon
    chosen: Hit | None = None                      # 이번에 고른 기술
    last: Mon | None = None                        # 앞 문장에서 말한 포켓몬


# ---- 배율 ------------------------------------------------------------------------------
def times(hit: Hit, target: Mon) -> float | None:
    """게임의 배율. 알 수 없으면 (변화기, 타입이 그때그때 다른 기술) None"""
    if not target.types or not hit.power or hit.effect == "HIDDEN_POWER":
        return None
    m = mult(hit.type, target.types)
    if ABSORB.get(target.ability) == hit.type or (target.ability == ABILITY_WONDER_GUARD and m < 2):
        return 0.0
    return min(m, 1.0) if m and hit.effect in FLAT else m


def _all_times(attack, target: Mon) -> list:
    """공격 하나의 배율. 포켓몬이면 그 타입들과 알려진 기술들"""
    if isinstance(attack, Mon):
        return [times(h, target) for h in [Hit(t) for t in attack.types] + list(attack.moves)]
    return [times(attack, target)]


# ---- 이름 찾기 ---------------------------------------------------------------------------
def _spell(name: str) -> str:
    """'SOLAR BEAM' 을 SolarBeam, Solar-Beam 으로 써도 찾는 정규식"""
    return r"[ \-'.]{0,2}".join(map_key(name))


def _hit(m: tuple) -> Hit:
    return Hit(m[1], m[0], m[2], m[5])


_HITS = {map_key(m[0]): _hit(m) for m in MOVES.values() if map_key(m[0])}
_NAMED = [k for k in _HITS if k.lower() not in TYPES]      # PSYCHIC 은 기술이면서 타입: 타입으로 읽어도 배율이 같다
_MONS = {map_key(s[0]): Mon(s[0].rstrip("♀♂"), s[1], ABILITY_LEVITATE if s[0] in FLOATS else 0)
         for s in SPECIES.values() if len(map_key(s[0])) > 1}
_LEADERS = {map_key(g[1]): Mon(g[1], g[2]) for g in GYMS if g[0] != "league"}
if "LTSURGE" in _LEADERS:
    _LEADERS["SURGE"] = _LEADERS["LTSURGE"]


def _one_of(names) -> str:
    return "|".join(_spell(n) for n in sorted(names, key=len, reverse=True))


_NAMES = re.compile(rf"\b(?:(?P<mon>{_one_of([*_MONS, *_LEADERS])})(?=s?\b)|(?P<hit>{_one_of(_NAMED)})\b"
                    r"|(?P<foe>(?:foe|enemy|opponent|opposing pokemon|wild pokemon)\b)"
                    rf"|(?P<type>(?:{'|'.join(TYPES)})(?:(?:\s*/\s*|-)(?:{'|'.join(TYPES)}))?)\b)", re.I)
_KIND = r"[- ]?(?:types?|typing)\b"
_VERB = r"\s+(?:the|this|that|an?|my|his|her|off|back|for|with|through|against|in|on|to|it|here|hard|until|spirit)\b"   # 'fighting for ...'
_ATTACKS = r"\s+(?:moves?|attacks?|power|coverage|STAB|hits?)\b"


_OF_MON = re.compile(rf"\s+(?:pokemon|{_one_of(_MONS)})\b", re.I)
_IS_MON = re.compile(rf"\b(?:foe|enemy|{_one_of(_MONS)}) is (?:an? )?(?:\w+ and )?$", re.I)
_OWN_TYPES = re.compile(rf"\b(?:foe|enemy|{_one_of(_MONS)})['’]s?\s+$", re.I)
_AS_ATTACK = re.compile(r"(?:\s+(?:combo|combination))?(?:\s+(?:is|are)(?:\s+(?:also|really|just))?(?:\s+(?:not|very|highly|super|doubly|extra|[24]x))*[ -]effective\b"
                        r"|\s+(?:against|versus|vs)\b)", re.I)


def _words(s: str, scene: Scene) -> list[Word]:
    known = {map_key(h.name) for m in (scene.me, scene.foe, *scene.beside) if m for h in m.moves}
    known |= {map_key(scene.chosen.name)} if scene.chosen else set()
    out = []
    for m in _NAMES.finditer(s):
        kind, text = m.lastgroup, m.group(0)
        rest = s[m.end():]
        if kind == "mon":
            key = map_key(text)
            mine = [x for x in (scene.foe, scene.me, *scene.beside) if x and map_key(x.name) == key]
            value = mine[0] if mine else scene.party.get(key) or _MONS.get(key) or _LEADERS[key]
        elif kind == "hit":
            key = map_key(text)
            if text.islower() and key not in known:       # cut, rest, return 같은 보통 말
                continue
            value = _HITS[key]
        elif kind == "type":
            value = tuple(TYPES[t] for t in re.findall(r"[a-z]+", text.lower()))
            low = text.lower()
            tagged = re.match(_KIND + "|" + _ATTACKS, rest)
            if not tagged and ((low == "normal" and re.match(r"\s+(?:damage|hit)", rest))
                               or (low == "fire" and re.match(r"\s+(?:off|away|up|at)\b", rest))
                               or (low == "fighting" and (_OF_MON.match(rest) or re.match(_VERB, rest)))
                               or (low in ("ground", "rock", "ice", "dark", "water", "grass", "fire")
                                   and re.search(r"\bthe\s+$", s[:m.start()], re.I)
                                   and not re.match(r"\s*/|\s+(?:and \w+ )?(?:weakness|advantage|resist)", rest))):
                continue                                  # 'the ground', 'fighting Charizard'
        else:
            value = scene.foe
        out.append(Word(m.start(), m.end(), kind, value))
    return out


def _attack(w: Word, s: str) -> list:
    """공격으로 쓴 이름이면 그 공격들. 'Fire-type Charizard', 'Water types' 는 포켓몬 이야기라 아니다"""
    if w.kind == "hit":
        return [w.value]
    if w.kind != "type":
        return []
    tag = re.match(_KIND, s[w.end:])
    rest = s[w.end + (tag.end() if tag else 0):]
    if tag and _AS_ATTACK.match(rest):
        return [Mon("", w.value)]                         # 두 타입 가운데 하나만 통해도 맞는 말이다
    if not tag and _OWN_TYPES.search(s[:w.start]) and not re.match(_ATTACKS, rest):
        return []                                         # "against ARON's Steel/Rock": 공격이 아니라 아론의 타입
    if tag and not re.match(_ATTACKS + r"|\s+(?:damage|(?:dis)?advantage)\b", rest):
        return []
    if _OF_MON.match(rest) or (not tag and _IS_MON.search(s[:w.start])):
        return []
    return [Hit(t) for t in w.value]


# ---- 상성 이야기 --------------------------------------------------------------------------
_CLAIM = re.compile(
    r"(?P<bad>\b(?:not|isn'?t|aren'?t|won'?t be|wasn'?t)(?:\s+(?:going to be|be))?\s+(?:very|too|that|so|really|particularly)\s+"
    r"effective\b|\bineffective\b|\bhalf(?: the)? damage\b)"
    r"|(?P<super>\b(?:[24]x\s+)?(?:super|ultra|doubly|extra)[- ]?effective(?:ness|ly)?\b"
    r"|\b(?:double|twice(?: the)?|quadruple|two times(?: the)?|four times(?: the)?|[24]x)(?: the)? damage\b)"
    r"|(?P<strong>\b(?:strong|great|perfect|ideal|excellent|deadly|devastating) (?:against|versus|vs\b\.?)"
    r"|\b(?:very|highly|extremely|really|incredibly|especially) effective\b)"
    r"|(?P<fine>\b(?:good|useful|effective) (?:against|versus|vs\b\.?))"
    r"|(?P<none>\bno effect\b|\b(?:doesn'?t|does not|won'?t|will not|can'?t|cannot) (?:even )?affect\b|\buseless against\b)"
    r"|(?P<immune>\bimmun(?:e|ity)\b)"
    r"|(?P<resist>\bresist(?:s|ed|ing|ant|ances?)?\b)"
    r"|(?P<weak>\b(?:[24]x |double |doubly |quad |four times )?(?:(?<!\btoo )weak(?:er)?(?= to\b)"
    r"|weak(?:er)?(?= (?:against|vs)\b)|vulnerable(?= to\b)"
    r"|weakness(?:es)?\b))"
    r"|(?P<edge>\b(?:type|typing|elemental) (?:dis)?advantage\b|\b(?:dis)?advantage (?=over\b|against\b)"
    r"|\b(?:good|great|perfect|favorable|ideal|bad|terrible|poor|awful) (?:type )?match-?up\b)"
    r"|(?P<uses>\btak(?:e|es|ing) advantage of (?=(?:its|his|her|their|my|our|the)\s+(?:"
    rf"{'|'.join(TYPES)})(?:(?:\s*/\s*|-)(?:{'|'.join(TYPES)}))?[- ]?(?:types?|typing)\b(?! weakness)))"
    r"|(?P<beats>\b(?:beats?|counters?|crush(?:es)?)\b)", re.I)
_NOT = re.compile(r"\b(?:not|no|never|without|isn't|isnt|aren't|doesn't|don't|won't|wasn't|lacks?)(?:\s+(?:a|an|any|have|the|be|have a|"
                  r"even|really|just|deal|do))*\s+$", re.I)
_SKIP = r"(?:\s*\b(?:the|my|your|our|his|her|their|its|this|that|these|those|a|an|any|all|both|other|foe'?s?|enemy|wild|rival'?s?|" \
        r"opposing|powerful|strong|same|own|big|level \d+|lv\.? ?\d+)\b)*\s*"
_TURN = re.compile(r"\b(?:because|since|but|so|while|although)\b|[;:]\s|\s-+\s", re.I)
_THAT_IS = re.compile(rf"{_KIND}(?:\s+(?:that|which|who)(?:['’]s|\s+is|\s+are)|,?\s+(?:is|are|and))?\s*", re.I)
_CALLED = re.compile(r"(?:['’]s| is|,)?(?: also| actually)?(?: an?| the)?\s+", re.I)
_LINK = re.compile(rf"(?:'s?)?s?(?:{_KIND})?(?:{_ATTACKS}|\s+pokemon\b)?(?:\s*(?:,|/|&)\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+)(?:both\s+)?", re.I)


def _list_at(words: list[Word], s: str, pos: int) -> list[Word]:
    """pos 바로 뒤에 늘어놓은 이름들: 'Rock, Water and Electric moves'"""
    out = []
    at = pos + re.match(_SKIP, s[pos:], re.I).end()
    while True:
        w = next((w for w in words if w.start == at or (w.kind == "foe" and pos <= w.start < at)), None)
        if w is None or w in out or (out and (w.kind == "type") != (out[-1].kind == "type")):
            return out                                    # 'Magnemite, an Electric type': 뒤는 늘어놓은 것이 아니라 설명
        after = next((x for x in words if x.start > w.start), None)
        if w.kind == "type" and after and after.kind in ("mon", "foe") and re.fullmatch(rf"(?:{_KIND})?\s+", s[w.end:after.start]):
            w = after                                     # 'the Fire type Charizard' 은 타입이 아니라 그 포켓몬
        out.append(w)
        link = _LINK.match(s, w.end)
        if not link:
            return out
        pos = link.end()
        at = pos + re.match(_SKIP, s[pos:], re.I).end()


def _targets(ws: list[Word]) -> list[Mon]:
    return [Mon("", w.value) if w.kind == "type" else w.value for w in ws if w.kind in ("mon", "foe", "type") and w.value]


class _Reader:
    """문장 하나의 상성 이야기들을 확인한다"""

    def __init__(self, s: str, scene: Scene):
        self.s, self.scene = s, scene
        self.words = _words(s, scene)
        self.hits = [(w, h) for w in self.words for h in _attack(w, s)]

    # ---- 누가 누구를 ----
    def _is_mine(self, m: Mon) -> bool:
        sc = self.scene
        return m is not sc.foe and (m is sc.me or any(m is x for x in sc.party.values()))

    def _attacks(self, start: int, end: int, but: list[Word]) -> list:
        """이야기의 주어인 공격: 앞에서 말한 기술 전부, 없으면 앞의 타입, 없으면 뒤의 공격, 없으면 이번에 고른 기술"""
        free = [(w, h) for w, h in self.hits if w not in but]
        before = [(w, h) for w, h in free if w.end <= start]
        turn = max((m.end() for m in _TURN.finditer(self.s, 0, start)), default=0)
        near = [(w, h) for w, h in before if w.start >= turn]                  # 'Sleep Powder first, because Fire moves are ...'
        for group in ([h for w, h in near if w.kind == "hit"], [h for _, h in near], [h for w, h in before if w.kind == "hit"],
                      [h for _, h in before], [h for w, h in free if w.start >= end]):
            if group:
                return group
        return [self.scene.chosen] if self.scene.chosen else []

    def _near(self, start: int, but: list[Word] = ()) -> Mon | None:
        """이야기의 주어인 포켓몬: 바로 앞에서 말한 것, 없으면 상대"""
        if self.scene.me and re.search(r"\b(?:I'?m|I am|we'?re|we are|my (?:pokemon|team|lead)(?: is|'s)?)\s*$", self.s[:start], re.I):
            return self.scene.me
        ws = [w for w in self.words if w.end <= start and w not in but and (w.kind != "type" or not _attack(w, self.s))]
        if ws and ws[-1].kind == "type" and _THAT_IS.fullmatch(self.s[ws[-1].end:start]):
            kind = ws[-1].value                           # 'he's fighting a WATER/FLYING type that's weak to ...': 앞의 이름이 아니라 그 타입
            named = [w.value for w in ws[-2:-1] if w.kind in ("mon", "foe") and w.value and _CALLED.fullmatch(self.s[w.end:ws[-1].start])]
            same = [m for m in (*named, self.scene.foe, *self.scene.beside) if m and set(kind) <= set(m.types)]
            return same[0] if same else Mon("", kind)
        mons = [w for w in ws if w.kind != "type"] or ws
        return _targets(mons[-1:])[0] if _targets(mons[-1:]) else self.scene.foe or self.scene.last

    def _against(self, start: int, end: int) -> list[Word]:
        """'... against X' 의 X"""
        m = re.search(r"(?<!due )(?<!thanks )\b(?:against|versus|vs\b\.?|on|to|affect|over)", self.s[start:], re.I)
        if not m or m.start() > end - start + 45:
            return []
        return [w for w in _list_at(self.words, self.s, start + m.end()) if w.kind != "hit"]

    def _defenders(self, start: int, end: int, given: list[Word]) -> list[Mon]:
        if given:
            foe = self.scene.foe                          # 'strong against Flying types': 지금 상대가 그 타입이면 상대에게도 맞아야
            here = foe and any(w.kind == "type" and set(w.value) & set(foe.types) for w in given)
            return _targets(given) + ([foe] if here else [])
        mons = [w.value for w in self.words if w.kind == "mon" and not self._is_mine(w.value)]
        fallback = self.scene.foe or self.scene.last
        return mons or ([fallback] if fallback else [])

    # ---- 확인 ----
    @staticmethod
    def _holds(attacks: list, targets: list, test, neg: bool) -> bool:
        """모든 공격과 상대에서 맞아야 한다. 하나라도 모르면 틀린 것으로 본다"""
        if not attacks or not targets:
            return False
        for a in attacks:
            for t in targets:
                got = [m for m in _all_times(a, t) if m is not None]
                if not got or (any(map(test, got)) if neg else not any(map(test, got))):
                    return False
        return True

    def _true(self, m: re.Match) -> bool | None:
        """맞으면 True, 틀리거나 모르면 False, 상성 이야기가 아니면 None"""
        s, kind, text = self.s, m.lastgroup, m.group(0).lower()
        start, end = m.start(), m.end()
        neg = bool(_NOT.search(s[:start]))
        four = bool(re.search(r"4x|four|quad", text))
        big = (lambda x: x >= 4) if four else (lambda x: x >= 2)
        if kind == "beats":                               # 'Water beats Fire' 만. 'beats Brock' 은 상성 이야기가 아니다
            a = [h for w, h in self.hits if w.kind == "type" and 0 <= start - w.end <= 7]
            d = [w for w in _list_at(self.words, s, end) if w.kind == "type"]
            return self._holds(a, _targets(d), big, neg) if a and d else None
        if kind in ("super", "bad", "strong", "fine", "none"):
            if kind == "none" and not self.words:
                return None                               # 'pressing A had no effect'
            named = re.match(r"\s+(?:(?:STAB|powerful|strong|same-type)\s+)*", s[end:])
            direct = [w for w in self.words if named and w.start == end + named.end() and _attack(w, s)] \
                if kind in ("super", "bad") else []       # 'a super effective Rock Throw'
            given = self._against(start if kind in ("strong", "fine", "none") else end, end)
            attacks = [h for w in direct for h in _attack(w, s)] or self._attacks(start, end, given)
            if kind in ("strong", "fine") and not [h for w, h in self.hits if w not in given]:
                who = self._near(start, given)            # 'Geodude is strong against Charizard'
                attacks = [who] if who and who is not self.scene.foe else attacks
            test = {"super": big, "strong": big, "fine": lambda x: x >= 1, "bad": lambda x: 0 < x < 1,
                    "none": lambda x: x == 0}[kind]
            return self._holds(attacks, self._defenders(start, end, given), test, neg)
        if kind == "edge":
            return self._edge(text, start, end, neg)
        if kind == "uses":                                # 'to take advantage of its Fire type against Psychic'
            own = _list_at(self.words, s, end)
            given = [w for w in self._against(end, end) if w not in own]
            return self._holds([Mon("", w.value) for w in own[:1]], self._defenders(start, end, given), big, neg)
        return self._defence(kind, m, neg, big)

    def _edge(self, text: str, start: int, end: int, neg: bool) -> bool:
        """유리하다/불리하다: 타입이나 가진 기술 하나라도 2배 이상"""
        given = _targets(self._against(end, end))
        before = [w for w in self.words if w.end <= start]
        hits = _attack(before[-1], self.s) if before else []
        who = self._near(start)
        if who is self.scene.foe and not [w for w in before if w.kind in ("mon", "foe")]:
            who = self.scene.me
        other = given or [x for x in ([self.scene.foe] if who and who is not self.scene.foe else [self.scene.me]) if x]
        if re.search(r"disadvantage|bad|terrible|poor|awful", text):
            return self._holds(other, [who] if who else [], lambda x: x >= 2, neg)
        return self._holds(hits or ([who] if who else []), other, lambda x: x >= 2, neg)

    def _defence(self, kind: str, m: re.Match, neg: bool, big) -> bool | None:
        """맞는 쪽이 주어인 이야기: weak to, weakness, resists, immune to"""
        s, start, end = self.s, m.start(), m.end()
        test = {"weak": big, "resist": lambda x: x < 1, "immune": lambda x: x == 0}[kind]
        if kind == "resist" and re.search(r"\b(?:can'?t|cannot|couldn'?t|hard to|impossible to|to)\s+$", s[:start], re.I) \
                and not self.words:
            return None                                   # 'I can't resist exploring'
        if kind == "resist" and re.match(r"\s+by\b", s[end:]):
            given = self._against(start, end) or _list_at(self.words, s, end + re.match(r"\s+by\b", s[end:]).end())
            return self._holds(self._attacks(start, end, given), _targets(given) or self._defenders(start, end, []), test, neg)
        lead = re.match(r"\s*(?:to|against|vs\b\.?|is|are|:|=)?\s*", s[end:])
        given = _list_at(self.words, s, end + lead.end())
        attacks = [x for w in given for x in ([Hit(t) for t in w.value] if w.kind == "type" else [w.value]) if x]
        if kind == "weak" and "weakness" in m.group(0).lower() and not attacks:
            tail = [w for w in self.words if w.end <= start and re.fullmatch(rf"(?:{_KIND})?\s*", s[w.end:start])]
            if tail and tail[0].kind == "type":           # 'the Fire/Flying type weakness'
                given, attacks = tail, [Hit(t) for t in tail[0].value]
                of = re.match(r"\s+of\s+", s[end:])
                named = _targets(_list_at(self.words, s, end + of.end())) if of else []
                return self._holds(attacks, named or [x for x in [self._near(start, given)] if x], test, neg)
            if not self.hits and not self.scene.foe:
                return None                               # 'cover my weaknesses': 어떤 타입인지 말하지 않았다
        subject = [w for w in self.words if w.end <= start]
        if kind == "weak" and (re.match(r"\s+(?:against|vs)", s[end:]) or subject and subject[-1].kind == "hit"
                               and re.fullmatch(r"\s+(?:is|are|was)(?:\s+(?:too|very|also|so))?\s+", s[subject[-1].end:start])):
            if subject and _attack(subject[-1], s) and _targets(given):     # 'Rock Throw is weak against Steel'
                return self._holds(_attack(subject[-1], s), _targets(given), lambda x: x < 1, neg)
        if not attacks:
            attacks = self._attacks(start, end, given)
        if kind == "resist" and not self.words and not self.scene.foe:
            return None
        who = self._near(start, given)
        return self._holds(attacks, [who] if who else [], test, neg)

    def _wrong_kinds(self) -> list[tuple[int, int]]:
        """'the Water-type Charizard', 'Charizard is a Water type'"""
        out = []
        for i, w in enumerate(self.words):
            tag = re.match(_KIND, self.s[w.end:]) if w.kind == "type" else None
            if not tag:
                continue
            near = [x for x in self.words[i + 1:i + 2] if x.kind in ("mon", "foe") and x.value
                    and re.fullmatch(r"\s+", self.s[w.end + tag.end():x.start])]
            if not near and not re.match(_ATTACKS, self.s[w.end + tag.end():]):
                near = [x for x in self.words[max(0, i - 1):i] if x.kind in ("mon", "foe") and x.value and re.fullmatch(
                    r"(?:'s| is| are| being| has)?(?: also| actually)?(?: an?| the)?(?: pure| dual)?\s+", self.s[x.end:w.start])]
            if near and near[0].value.types and not set(w.value) <= set(near[0].value.types):
                out.append((min(w.start, near[0].start), w.end + tag.end()))
        return out

    def wrong(self) -> list[tuple[int, int]]:
        """틀린 (또는 확인할 수 없는) 상성 이야기의 자리들"""
        bad = []
        for m in _CLAIM.finditer(self.s):
            if self._true(m) is False:
                if m.lastgroup == "uses":
                    at = [w.end for w in _list_at(self.words, self.s, m.end()) + self._against(m.end(), m.end())]
                    bad.append((m.start() + m.group(0).lower().index("adv"), max(at, default=m.end())))     # 'to take' 앞에서 자를 수 있게
                    continue
                to = re.match(r"\s*(?:to|against|by|vs\b\.?)?\s*", self.s[m.end():], re.I)
                listed = _list_at(self.words, self.s, m.end() + to.end())      # 'weak to Water and Grass' 는 통째로 뺀다
                bad.append((m.start(), max([m.end()] + [w.end for w in listed])))
        return sorted(bad + self._wrong_kinds())


# ---- 고치기 -----------------------------------------------------------------------------
_BREAK = re.compile(r"\s*,\s*(?:which|that|who|because|since|as|and|but|so)\b|\s*[,;:]\s+|\s+-+\s+|\s*\((?=\w)"
                    r"|\s+(?:because|since|due to|thanks to|given|knowing|considering|seeing|while|whose|which|and|but|so|as|for"
                    r"|to (?:exploit|take|hit|deal|capitalize|abuse|use|target|do|punish|get)|with (?:its|a|an|his|the)|that(?:'s| is| has))\b", re.I)
_HANGING = re.compile(r"(?:^|\s)(?:and|or|but|so|that|which|because|since|as|if|when|while|the|a|an|my|its|his|their|to|of|with|for|by|on|"
                      r"in|at|from|is|are|be|was|has|have|very|really|think|thinks|know|knows|see|sees|believe|believes|says|means|"
                      r"love|loves|like|likes|hope|hopes|sure|know that)$", re.I)
_OPENER = re.compile(r"(?:since|because|as|if|when|while|although|though|with|given|knowing|considering|seeing|and|but|or|which|that|due)\b", re.I)
_START = re.compile(r"(?:I|I'll|I'm|I've|let's|let|we|we'll|we're|time to|use|using|go|going|here|now|just|keep|try|switch|run|heal|throw|"
                    rf"{'|'.join(p.name for p in PERSONAS)})\b"
                    r"|.*\b(?:will|is|are|can|should|must|has|needs?|goes|does|gets?|stays?|comes?|leads?)\b|\S+'(?:ll|s) ", re.I)


_BARE = re.compile(r"\s*(?:moves?|attacks?|hits?|damage|options?|choices?)\b", re.I)
_VERB = re.compile(r"\b(?:will|is|are|was|were|can|should|must|has|have|needs?|goes|does|do|gets?|wins?|works?|helps?)\b|'(?:ll|s|re)\b", re.I)
_ANSWER = re.compile(r"[\"']?(?:nah|no|nope|yes|yeah|yep|yup|maybe|sure|absolutely|exactly)\b\s*[.,!?]", re.I)


def _tidy(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\b(a|an) (?=(\w))", lambda m: ("An " if m.group(1)[0] == "A" else "an ") if m.group(2).lower() in "aeiou"
               else ("A " if m.group(1)[0] == "A" else "a "), s, flags=re.I) if s else s
    return s[:1].upper() + s[1:]


def _whole(s: str, least: int = 3) -> bool:
    return len(s.split()) >= least and not _OPENER.match(s) and not _HANGING.search(s) and s.count("(") == s.count(")")


_LABEL = re.compile(r"\s*((?:[\w'-]+\s+){0,3}[\w'-]+)\s*:\s+")               # 'GLITCH mode activated: ...'
_ASKS = re.compile(r"(?:can|could|should|shall|will|would|do|does|did|is|are|am|what|who|how|why|which|where|when|ready)\b", re.I)


def _name_it(rest: str, gone: str) -> str:
    """'... , so I'll use it to ...': 잘려 나간 앞부분이 가리키던 기술 이름을 넣는다 (기술이 하나일 때만)"""
    hits = {m.group("hit").upper(): m.group("hit") for m in _NAMES.finditer(gone) if m.group("hit")}
    if len(hits) != 1:
        return rest
    return re.sub(r"\b(use|using|try|trying|pick|choose|go with|going with) (?:it|that)\b",
                  lambda m: f"{m.group(1)} {next(iter(hits.values()))}", rest, count=1, flags=re.I)


def _cut(s: str, spans: list[tuple[int, int]]) -> str:
    """틀린 부분을 뺀 문장. 말이 되게 뺄 수 없으면 빈 글"""
    stop = re.search(r"[.!?]+[\"']?$", s)
    body, end = (s[:stop.start()], stop.group(0)) if stop else (s, "")
    a, b = spans[0]
    # 1) 꾸미는 말만: 'a super effective Rock Throw' -> 'a Rock Throw'
    if re.match(r"(?:[24]x |super|ultra|extra|doubly|very|highly|extremely|really|incredibly|especially|not )", body[a:b], re.I) \
            and re.match(r"\s+(?:moves?|attacks?|hits?|damage|options?|choices?|[A-Z]\w+)\b", body[b:]) \
            and not re.search(r"(?:\b(?:is|was|are|were|be|being)|'s|'re)\s+(?:an?|the|my|our|such an?)\s+$", body[:a], re.I):
        left = body[:a] + body[b:].lstrip()
        # 피드백(game4): 'Super effective move? Nah...' 가 'Move? Nah...' 로 남음 -> 꾸미는 말로 시작한 토막은 통째로 뺀다
        if not body[:a].strip() and _BARE.match(left) and not _VERB.search(left):
            return ""
        return _tidy(left) + end
    # 피드백(game4): 'GLITCH mode activated: KADABRA is weak to ..., but I'm going to try SECRET POWER' 가
    # 'GLITCH mode activated?' 만 남음 -> 쌍점 앞의 짧은 머리말은 문장으로 치지 않고, 남는 뒷부분에 다시 붙인다
    label = _LABEL.match(body)
    label = label if label and label.end() <= a else None
    # 2) 앞부분만: '..., which is super effective' -> '...'
    for m in reversed(list(_BREAK.finditer(body, label.end() if label else 0, a))):
        head = body[:m.start()].strip()
        if _whole(head[label.end():] if label else head):
            asks = _ASKS.match(head[label.end():] if label else head)
            return _tidy(head) + (("!" if "!" in end else ".") if "?" in end and not asks else end or ".")
    # 3) 뒷부분만: 'Since it is weak to Normal, I will attack' -> 'I will attack'
    for m in re.finditer(r"\s*[,;:]\s+(?:(?:so|and|but|then|therefore)\s+)?|\s+(?:so|-+)\s+", body[spans[-1][1]:]):
        at = spans[-1][1] + m.end()
        rest = _name_it(body[at:].strip(), body[:at])
        if re.search(r"\b(?:it|them|that)\b", rest) and not _NAMES.search(rest):
            continue                                      # 'so I use it': 가리키던 말이 사라졌다
        if _whole(rest, 2 if re.match(r"I'(?:m|ll)|let's", rest, re.I) else 3) and _START.match(rest):
            # 피드백(game4): "GLITCH says: 'GIGA DRAIN is ..., so I'm ...'" 에서 여는 따옴표만 사라짐
            quote = re.match(r"\s*([\"'])", body[label.end() if label else 0:])
            return (label.group(1) + ": " if label else "") + (quote.group(1) if quote else "") + _tidy(rest) + end
    return ""


def _mend(s: str, scene: Scene) -> str:
    """문장 하나를 고친다. 맞는 말이면 그대로, 고칠 수 없으면 빈 글"""
    for _ in range(5):
        spans = _Reader(s, scene).wrong()
        if spans and scene.beside and scene.beside[1]:    # 2:2: 상대 둘 중 하나에게라도 맞는 말이면 둔다
            other = _Reader(s, replace(scene, foe=scene.beside[1], beside=(scene.beside[0], scene.foe))).wrong()
            spans = [x for x in spans if x in other]
        if not spans:
            return s
        if scene.chosen and scene.foe and times(scene.chosen, scene.foe) == 0:
            return ""                                     # 전혀 안 통하는 기술: 조금 빼는 것으로는 여전히 틀린 말
        s = _cut(s, spans)
        if not s:
            return ""
    return ""


def _name(text: str) -> str:
    return " ".join(w.capitalize() for w in text.split())


FACTS = {
    "none": ["{m} does nothing to {f}. I need another plan.", "No use: {m} can't touch {f}."],
    "low": ["{f} resists {m}, so this may take a while.", "{m} is not very effective on {f}, but here it goes."],
    "even": ["{m} on {f}. A plain, honest hit.", "Here comes {m}. Regular damage on {f}.", "Let's chip away at {f} with {m}."],
    "high": ["{m} is super effective against {f}!", "{f} is weak to this. Go, {m}!"],
    "status": ["{m} first. Let's set this up.", "A little trick before the big hits: {m}."],
    "fight": ["Time to hit {f} with my best move.", "{f} is still standing. Attack!"],
    "battle": ["Let me think about this {f} fight.", "One careful step against {f}."],
    "switch": ["Come back! Someone else takes this one.", "Time to swap Pokemon."],
    "send": ["Your turn, {p}!", "Go, {p}! Show them."],
    "walk": ["On we go!", "Let's keep moving.", "Next step, coming up."],
}


def _fact(scene: Scene, action: tuple | None, turn: int) -> str:
    """진짜 배율로 만든 짧은 문장"""
    tool, foe, hit = action[0] if action else "", scene.foe, scene.chosen
    kind, mate = "walk", None
    if foe:
        mate = scene.party.get(map_key(str(action[1].get("pokemon", "")))) if tool == "switch" else None
        kind = "send" if mate else "switch" if tool == "switch" else "fight" if tool == "fight" else "battle"
        if hit and tool == "fight":
            m = times(hit, foe)
            kind = "status" if not hit.power else "fight" if m is None else \
                "none" if m == 0 else "low" if m < 1 else "high" if m >= 2 else "even"
    lines = FACTS[kind]
    return lines[turn % len(lines)].format(m=_name(hit.name) if hit else "", f=_name(foe.name) if foe else "",
                                          p=_name(mate.name) if mate else "")


# ---- 밖에서 부르는 것 ------------------------------------------------------------------------
def _mon(m) -> Mon | None:
    if m is None:
        return None
    ability = getattr(m, "ability", 0) or (ABILITY_LEVITATE if m.species in FLOATS else 0)
    hits = tuple(Hit(v.type, v.name, v.power, _HITS[map_key(v.name)].effect if map_key(v.name) in _HITS else "")
                 for v in getattr(m, "moves", None) or [] if v.type)
    return Mon(m.species, types_of(m), ability, tuple(h for h in hits if h.power))


def _scene(state, action: tuple | None) -> Scene:
    fight = state is not None and getattr(state, "in_battle", False)
    foe, foe2 = (state.battle_enemy, getattr(state, "battle_enemy2", None)) if fight else (None, None)
    if foe2 is not None and (foe2.hp <= 0 or foe is None or foe.hp <= 0):
        foe, foe2 = (foe2, None) if foe2.hp > 0 else (foe, None)                 # 2:2: 쓰러진 상대는 이야기에서 뺀다
    side = (_mon(getattr(state, "battle_partner", None)), _mon(foe2)) if foe2 is not None else ()
    sc = Scene(me=_mon(state.battle_player) if fight else None, foe=_mon(foe), beside=side,
               party={map_key(m.species): _mon(m) for m in getattr(state, "party", None) or []})
    if fight and action and action[0] == "fight":
        sc.chosen = _HITS.get(map_key(str(action[1].get("move", ""))))
    return sc


def honest(text: str, state=None, action: tuple | None = None, turn: int = 0) -> str:
    """방송에 내보낼 말. 타입 상성 이야기가 맞으면 받은 그대로 돌려준다"""
    for _ in range(4):                                    # 잘라 낸 뒤의 말도 다시 확인한다
        better = _once(text, state, action, turn)
        if better == text:
            return text
        text = better
    return _fact(_scene(state, action), action, turn)


def _once(text: str, state, action: tuple | None, turn: int) -> str:
    scene = _scene(state, action)
    parts = re.split(r"(?<=[.!?])(?<!\b[Mm][Rr]\.)(?<!\b[LlMm][Tt]\.)(?<!\b[Vv][Ss]\.)\s+(?=[\"'A-Z0-9])", text.strip())
    out, changed, asked = [], False, False
    for s in parts:
        good = "" if asked and _ANSWER.match(s) else _mend(s, scene)     # 빠진 질문의 대답만 남지 않게
        asked = not good and s.rstrip("\"'").endswith("?")
        changed = changed or good != s
        if good:
            out.append(good)
        said = [w.value for w in _words(s, scene) if w.kind == "mon"]
        scene.last = said[-1] if said else scene.last
    if not changed:
        return text
    left = " ".join(out)
    return left if len(left.split()) >= 2 else f"{_fact(scene, action, turn)} {left}".strip()
