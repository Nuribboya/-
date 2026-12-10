"""전투 상성, 가방 도구, 잡을 포켓몬을 미리 계산해서 AI 에게 알려 준다.

작은 로컬 모델은 "불꽃 -> 풀/독 = 2배" 같은 계산을 자주 틀린다. 그래서 상성표(게임 ROM 과 같은
pret gTypeEffectiveness)로 직접 계산한 결과를 짧은 문장으로 넘겨서, 모델은 고르기만 하면 되게 한다.
"""
from __future__ import annotations

from .gamedata import ITEM_NAMES, LEARNSET, MOVES, SPECIES, TM_LEARN, TM_MOVE, TYPE_CHART, WILD

# 단계(guide.STAGES key) -> 다음 체육관 (관장, 상대 타입들, 상대가 쓰는 공격 타입들)
GYMS = [
    ("brock", "Brock", ("ROCK", "GROUND"), ("ROCK", "GROUND")),
    ("misty", "Misty", ("WATER", "PSYCHC"), ("WATER",)),
    ("surge", "Lt. Surge", ("ELECTR",), ("ELECTR",)),
    ("erika", "Erika", ("GRASS", "POISON"), ("GRASS",)),
    ("koga", "Koga", ("POISON",), ("POISON",)),
    ("sabrina", "Sabrina", ("PSYCHC",), ("PSYCHC",)),
    ("blaine", "Blaine", ("FIRE",), ("FIRE",)),
    ("giovanni", "Giovanni", ("GROUND",), ("GROUND",)),
    ("league", "the Elite Four (Lorelei first)", ("ICE", "WATER"), ("ICE", "WATER")),
]

HEAL_HP = {"POTION": 20, "SUPER POTION": 50, "HYPER POTION": 200, "MAX POTION": 999, "FULL RESTORE": 999,
           "FRESH WATER": 50, "SODA POP": 60, "LEMONADE": 80, "MOOMOO MILK": 100, "BERRY JUICE": 20,
           "ORAN BERRY": 10, "SITRUS BERRY": 30, "ENERGYPOWDER": 50, "ENERGY ROOT": 200}
CURES = {"PSN": ("ANTIDOTE", "PECHA BERRY"), "PAR": ("PARLYZ HEAL", "CHERI BERRY"), "SLP": ("AWAKENING", "CHESTO BERRY"),
         "BRN": ("BURN HEAL", "RAWST BERRY"), "FRZ": ("ICE HEAL", "ASPEAR BERRY")}
BALLS = ("POKE BALL", "GREAT BALL", "ULTRA BALL", "MASTER BALL", "SAFARI BALL", "NET BALL", "DIVE BALL",
         "NEST BALL", "REPEAT BALL", "TIMER BALL", "LUXURY BALL", "PREMIER BALL")
GRID = ["top-left", "top-right", "bottom-left", "bottom-right"]
WEAK_BST = 220
RODS = ("OLD ROD", "GOOD ROD", "SUPER ROD")


def mult(atk: str, defend) -> float:
    m = 1.0
    for d in defend:
        m *= TYPE_CHART.get((atk, d), 1.0)
    return m


def word(m: float) -> str:
    if m == 0:
        return "NO EFFECT"
    if m >= 4:
        return "4x SUPER EFFECTIVE"
    if m >= 2:
        return "2x super effective"
    if m <= 0.25:
        return "0.25x very weak"
    if m < 1:
        return "0.5x weak"
    return "1x"


def types_of(mon) -> tuple:
    if mon is None:
        return ()
    if getattr(mon, "types", None):
        return tuple(mon.types)
    s = SPECIES.get(mon.species_id)
    return s[1] if s else ()


def map_key(name: str) -> str:
    return "".join(ch for ch in name.upper() if ch.isalnum())


def next_gym(state):
    from .guide import STAGES, current
    i, _ = current(state)
    keys = [s.key for s in STAGES[i:]]
    for g in GYMS:
        if g[0] in keys:
            return g
    return None


def bag_count(state, names) -> int:
    return sum(q for pocket in state.bag.values() for (n, q) in pocket if n in names)


def _move_scores(user, enemy_types):
    """[(점수, 번호, 이름, 배율, 설명)] 위력 0 인 변화기는 점수 0"""
    utypes = types_of(user)
    out = []
    for i, mv in enumerate(user.moves):
        if not mv.type:
            continue
        m = mult(mv.type, enemy_types)
        stab = 1.5 if mv.type in utypes else 1.0
        if mv.pp == 0:
            out.append((-1, i, mv.name, m, "no PP left"))
        elif mv.power == 0:
            out.append((0, i, mv.name, m, "status move, no damage"))
        else:
            out.append((mv.power * m * stab, i, mv.name, m, word(m) + (", same-type bonus" if stab > 1 else "")))
    return out


def battle_tips(state) -> list[str]:
    me, foe = state.battle_player, state.battle_enemy
    if not me or not foe:
        return []
    ft = types_of(foe)
    tips = []
    scores = _move_scores(me, ft)
    if scores:
        parts = [f"{name} = {desc}" for _, _, name, _, desc in scores]
        tips.append(f"Your moves vs {foe.species} <{'/'.join(ft)}>: " + "; ".join(parts))
        best = max(scores)
        if best[0] > 0:
            tips.append(f"BEST MOVE: {best[2]} (FIGHT menu, move {best[1] + 1}, {GRID[best[1]]}). "
                        f"Use the fight tool with {best[2]}: it moves the menu cursor for you.")
        bad = [s for s in scores if s[3] == 0 and s[0] >= 0]
        if bad:
            tips.append("Do NOT use " + ", ".join(s[2] for s in bad) + ": it has no effect on this Pokemon.")
    # 상대 타입으로 내 포켓몬이 얼마나 위험한지 (상대는 보통 자기 타입 기술을 씀)
    danger = max((mult(t, types_of(me)) for t in ft), default=1.0)
    alive = [m for m in state.party if m.hp > 0 and m.species_id != me.species_id]
    if danger >= 2 or (scores and max(scores)[0] <= 0):
        better = []
        for m in alive:
            sc = _move_scores(m, ft)
            off = max((s[0] for s in sc), default=0)
            risk = max((mult(t, types_of(m)) for t in ft), default=1.0)
            if risk < danger or off > (max(scores)[0] if scores else 0):
                better.append((off - risk * 20, m))
        if danger >= 2:
            tips.append(f"Danger: {foe.species}'s {'/'.join(ft)} moves hit your {me.species} {danger:g}x.")
        if better:
            m = max(better, key=lambda t: t[0])[1]
            tips.append(f"Consider switching (POKEMON menu) to {m.species} Lv{m.level}.")
    # 체력
    if me.max_hp and me.hp / me.max_hp < 0.3:
        heals = [n for pocket in state.bag.values() for (n, q) in pocket if n in HEAL_HP and q > 0]
        if heals:
            tips.append(f"Your HP is low ({me.hp}/{me.max_hp}): use {heals[0]} (BAG -> ITEMS -> {heals[0]} -> "
                        f"pick {me.species}), or switch.")
        elif "wild" in state.battle_kind:
            tips.append(f"Your HP is low ({me.hp}/{me.max_hp}) and you have no healing items: RUN and heal at a Pokemon Center.")
    if me.status and me.status[:3] in CURES:
        have = [c for c in CURES[me.status[:3]] if bag_count(state, (c,))]
        if have:
            tips.append(f"Your {me.species} is {me.status}: {have[0]} in the BAG cures it.")
    # 잡기
    if "wild" in state.battle_kind:
        tips += catch_tips(state, foe)
    me_party = next((m for m in state.party if m.species_id == me.species_id and m.level == me.level), None)
    if me_party:  # 전투 중 레벨업으로 새 기술을 배울 수 있음
        tips += learn_tips(state, [me_party], soon=0)
    return tips


def catch_value(state, sid: int) -> tuple[int, str]:
    """(점수, 이유). 점수 2 = 꼭 잡기, 1 = 잡으면 좋음, 0 = 굳이"""
    s = SPECIES.get(sid)
    if not s:
        return 0, ""
    name, types, _rate, bst = s
    owned = {m.species_id for m in state.party}
    if sid in owned:
        return 0, "already in your team"
    if bst < WEAK_BST:  # MAGIKARP, CATERPIE 처럼 처음엔 싸우지 못하는 포켓몬
        return 0, "too weak to fight with for now"
    gym = next_gym(state)
    if gym:
        _, leader, gtypes, gatk = gym
        off = max(mult(t, gtypes) for t in types)
        risk = max(mult(a, types) for a in gatk)
        if off >= 2 and risk <= 1:
            safe = "resists their attacks" if risk <= 0.5 else "is not weak to their attacks"
            return 2, f"its {'/'.join(types)} type is strong vs {leader} ({'/'.join(gtypes)}) and {safe}"
        if risk <= 0.5 and off >= 1:
            return 1, f"it resists {leader}'s {'/'.join(gatk)} attacks"
        if off >= 2:
            return 1, f"strong vs {leader}, but takes {risk:g}x from their attacks"
    team_types = {t for m in state.party for t in types_of(m)}
    new = [t for t in types if t not in team_types]
    if len(state.party) < 3 and new:
        return 1, f"adds a new type ({'/'.join(new)}) to your small team"
    return 0, ""


def catch_tips(state, foe) -> list[str]:
    score, why = catch_value(state, foe.species_id)
    if score == 0 or len(state.party) >= 6:
        return []
    balls = bag_count(state, BALLS)
    if not balls:
        return [f"{foe.species} would be good to catch ({why}), but you have no Poke Balls. Buy some at a Poke Mart."]
    hp = f"{foe.hp}/{foe.max_hp}"
    return [f"CATCH THIS {foe.species}: {why}. Weaken it first (its HP {hp}; aim below half), "
            f"do not knock it out, then BAG -> POKE BALLS pocket -> throw a ball (you have {balls})."]


def overworld_tips(state) -> list[str]:
    tips = []
    if state.bag:
        shown = []
        for pocket in ("Items", "Poke Balls"):
            shown += [f"{n} x{q}" for (n, q) in state.bag.get(pocket, [])]
        tips.append("Bag: " + (", ".join(shown[:10]) or "no items") + ".")
    hurt = [m for m in state.party if m.max_hp and 0 < m.hp / m.max_hp < 0.4]
    fainted = [m for m in state.party if m.hp == 0]
    heals = [n for pocket in state.bag.values() for (n, q) in pocket if n in HEAL_HP and q > 0]
    if hurt and heals:
        tips.append(f"{hurt[0].species} has low HP ({hurt[0].hp}/{hurt[0].max_hp}): use {heals[0]} "
                    "(START -> BAG -> ITEMS) or heal for free at a Pokemon Center.")
    elif hurt or fainted:
        tips.append("Some of your Pokemon are hurt or fainted: heal for free at a Pokemon Center (red roof, talk to the nurse).")
    if state.story.get("pokedex"):  # 상점에서 몬스터볼은 도감을 받은 뒤부터 판다
        if not bag_count(state, BALLS) and state.money >= 400:
            tips.append(f"You have no Poke Balls (${state.money}): buy 5 or more at the next Poke Mart (200 each).")
        if not heals and state.money >= 600:
            tips.append("You have no Potions: buy a few at the next Poke Mart (300 each).")
    tips += area_catch_tips(state)
    tips += learn_tips(state, state.party)
    tips += tm_tips(state)
    tips += lead_tips(state)
    return tips


def area_catch_tips(state) -> list[str]:
    area = WILD.get(map_key(state.map_name))
    if not area or not state.party:
        return []
    found = {}
    usable = {"land"}
    if bag_count(state, RODS):
        usable.add("fishing")
    if state.story.get("hm03") and "Soul" in state.badges:  # 파도타기: HM03 + 핑크배지
        usable.add("water")
    for kind, mons in area.items():
        if kind not in usable:
            continue
        for sid, lo, hi, pct in mons:
            score, why = catch_value(state, sid)
            if score and (sid not in found or found[sid][0] < score):
                found[sid] = (score, why, lo, hi, pct, kind)
    if not found:
        return []
    best = sorted(found.items(), key=lambda t: (-t[1][0], -t[1][4]))[:3]
    where = {"land": "in tall grass", "water": "while surfing", "fishing": "by fishing", "rock_smash": "with Rock Smash"}
    parts = [f"{SPECIES[sid][0]} Lv{lo}-{hi} ({where.get(kind, kind)}" + (f", {pct}%" if kind != "fishing" else "")
             + f"): {why}"
             for sid, (score, why, lo, hi, pct, kind) in best]
    return ["Worth catching around here: " + "; ".join(parts) + "."]


def tips(state) -> list[str]:
    if state.in_intro:
        return []
    try:
        return battle_tips(state) if state.in_battle else overworld_tips(state)
    except Exception:  # 조언이 틀려도 게임 상태 읽기는 멈추지 않게
        return []


# ---- 기술 배치 ----------------------------------------------------------------
# 위력이 없는 기술 중 쓸모 있는 것 (상대를 잠재우기/마비/맹독/씨뿌리기/능력 크게 올리기)
GOOD_STATUS = {"SLEEP": 45, "PARALYZE": 35, "TOXIC": 35, "LEECH_SEED": 30, "ATTACK_UP_2": 30, "SPECIAL_ATTACK_UP_2": 30,
               "DRAGON_DANCE": 35, "CALM_MIND": 30, "BULK_UP": 30, "CONFUSE": 20, "POISON": 15, "REST": 20,
               "RESTORE_HP": 25, "SOFTBOILED": 25, "MORNING_SUN": 25, "SYNTHESIS": 25, "MOONLIGHT": 25}
FIXED_DAMAGE = {"LEVEL_DAMAGE": 55, "DRAGON_RAGE": 40, "SONICBOOM": 20, "SUPER_FANG": 40, "PSYWAVE": 40}
HM_MOVES = {15, 19, 57, 70, 148, 249, 127, 291}  # CUT FLY SURF STRENGTH FLASH ROCK SMASH WATERFALL DIVE


def move_value(mid: int, user_types, gym=None) -> float:
    """기술 하나의 대략적인 가치. 위력 x 명중 x 자속(1.5) x 다음 체육관 상대로의 상성."""
    m = MOVES.get(mid)
    if not m:
        return 0
    name, mtype, power, acc, _pp, effect = m
    if effect in FIXED_DAMAGE:
        return FIXED_DAMAGE[effect]
    if power == 0:
        return GOOD_STATUS.get(effect, 5)
    if power == 1:  # 위력이 상황에 따라 다른 기술
        power = 50
    acc = acc or 100
    v = power * acc / 100 * (1.5 if mtype in user_types else 1.0)
    if effect in ("RECHARGE",):  # 파괴광선류: 다음 턴 쉼
        v *= 0.6
    if effect in ("SKULL_BASH", "SOLAR_BEAM", "RAZOR_WIND", "SKY_ATTACK"):  # 모으는 턴
        v *= 0.6
    if gym:
        gm = mult(mtype, gym[2])
        v *= 1.3 if gm >= 2 else 0.8 if gm < 1 else 1.0
    return v


def _forget_choice(mon, new_mid: int, gym):
    """(지울 기술 이름, 칸 번호) 또는 None(배우지 않는 게 나음)"""
    types = types_of(mon)
    cur = [(move_value(mv.id, types, gym), i, mv) for i, mv in enumerate(mon.moves) if mv.id not in HM_MOVES]
    if not cur:
        return None
    # 같은 타입 기술이 둘이면 약한 쪽을 먼저 지운다 (다양한 타입이 상성에 유리)
    same = {}
    for v, i, mv in cur:
        same.setdefault(mv.type, []).append((v, i, mv))
    worst = min(cur, key=lambda t: t[0] - (8 if len(same.get(t[2].type, [])) > 1 else 0))
    if move_value(new_mid, types, gym) <= worst[0]:
        return None
    return worst[2].name, worst[1]


def learn_tips(state, mons, soon: int = 2) -> list[str]:
    """곧 배울 기술: 4개가 차 있으면 무엇을 지울지 (또는 배우지 말지)"""
    gym = next_gym(state)
    out = []
    for mon in mons:
        upcoming = [(lv, mid) for lv, mid in LEARNSET.get(mon.species_id, []) if mon.level < lv <= mon.level + soon
                    or (soon == 0 and lv == mon.level)]
        known = {mv.id for mv in mon.moves}
        for lv, mid in upcoming[:2]:
            if mid in known or mid not in MOVES:
                continue
            new = MOVES[mid][0]
            if len(mon.moves) < 4:
                out.append(f"{mon.species} learns {new} at Lv{lv} automatically (it has a free move slot).")
                continue
            choice = _forget_choice(mon, mid, gym)
            if choice is None:
                out.append(f"At Lv{lv} {mon.species} wants to learn {new}: it is NOT better than its moves. "
                           "When asked 'Delete a move to make room?', answer NO, then answer YES to 'Stop learning'.")
            else:
                name, slot = choice
                out.append(f"At Lv{lv} {mon.species} wants to learn {new}: answer YES, then pick {name} "
                           f"(move {slot + 1} in the list, press DOWN {slot} time(s) then A) to forget it.")
    return out


def tm_tips(state) -> list[str]:
    """가방의 기술머신을 누구에게 가르칠지"""
    gym = next_gym(state)
    out = []
    for name, qty in state.bag.get("TMs & HMs", []):
        iid = next((k for k, v in ITEM_NAMES.items() if v == name), None)
        mid = TM_MOVE.get(iid)
        if mid is None or mid not in MOVES:
            continue
        best = None
        for slot, mon in enumerate(state.party):
            if iid not in TM_LEARN.get(mon.species_id, []) or any(mv.id == mid for mv in mon.moves):
                continue
            types = types_of(mon)
            gain = move_value(mid, types, gym)
            forget = None
            if len(mon.moves) >= 4:
                choice = _forget_choice(mon, mid, gym)
                if choice is None and mid not in HM_MOVES:
                    continue
                if choice is None:  # HM 은 꼭 필요하니 가장 약한 기술 자리에
                    cur = [(move_value(mv.id, types, gym), i, mv) for i, mv in enumerate(mon.moves) if mv.id not in HM_MOVES]
                    if not cur:
                        continue
                    w = min(cur, key=lambda t: t[0])
                    choice = (w[2].name, w[1])
                forget = choice
                gain -= min(move_value(mv.id, types, gym) for mv in mon.moves if mv.name == choice[0])
            if best is None or gain > best[0]:
                best = (gain, mon, forget)
        if best is None:
            continue
        gain, mon, forget = best
        is_hm = mid in HM_MOVES
        if gain <= 0 and not is_hm:
            continue
        how = "START -> BAG -> TM CASE -> " + name + " -> USE -> pick " + mon.species
        tail = f", and forget {forget[0]}" if forget else ""
        why = "needed to clear the way (field move)" if is_hm else f"a stronger move ({MOVES[mid][1]}, power {MOVES[mid][2]})"
        out.append(f"Teach {name} ({MOVES[mid][0]}) to {mon.species}: {why}. {how}{tail}.")
    return out[:3]


GYM_TOWNS = {"brock": "PewterCity", "misty": "CeruleanCity", "surge": "VermilionCity", "erika": "CeladonCity",
             "koga": "FuchsiaCity", "sabrina": "SaffronCity", "blaine": "CinnabarIsland", "giovanni": "ViridianCity",
             "league": "IndigoPlateau"}


def lead_tips(state) -> list[str]:
    """체육관 도시에서: 체육관 상대에 가장 강한 포켓몬을 맨 앞에"""
    gym = next_gym(state)
    if not gym or len(state.party) < 2 or not state.map_name.startswith(GYM_TOWNS.get(gym[0], "?")):
        return []
    if gym[0] == "giovanni" and len(state.badges) < 7:  # 상록 체육관은 배지 7개 뒤에만 열림
        return []

    def score(m):
        types = types_of(m)
        off = max((move_value(mv.id, types, gym) for mv in m.moves), default=0)
        risk = max(mult(a, types) for a in gym[3])
        hp = m.hp / m.max_hp if m.max_hp else 0
        return off / risk * (0.3 if hp < 0.5 else 1.0) + m.level
    best = max(state.party, key=score)
    if best is state.party[0]:
        return [f"Gym tip: {best.species} is your best lead against {gym[1]}; keep it first in the party."]
    slot = state.party.index(best)
    return [f"Gym tip: put {best.species} FIRST before fighting {gym[1]} (START -> POKEMON -> pick {best.species} "
            f"(slot {slot + 1}) -> SWITCH -> pick the first Pokemon)."]
