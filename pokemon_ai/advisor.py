"""전투 상성, 가방 도구, 잡을 포켓몬을 미리 계산해서 AI 에게 알려 준다.

작은 로컬 모델은 "불꽃 -> 풀/독 = 2배" 같은 계산을 자주 틀린다. 그래서 상성표(게임 ROM 과 같은
pret gTypeEffectiveness)로 직접 계산한 결과를 짧은 문장으로 넘겨서, 모델은 고르기만 하면 되게 한다.
"""
from __future__ import annotations

import re

from .gamedata import (ABILITIES, ITEM_NAMES, LEARNSET, MOVES, SPECIES, TM_LEARN, TM_MOVE, TYPE_CHART, TYPE_ITEMS, TYPE_ORDER,
                       WEIGHT, WILD)
from .rom import R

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
# 능력을 10% 올려 주는 배지: 공격, 방어, 특공과 특방 (pret pokemon.c: 1번째, 5번째, 7번째. 두 게임이 같다)
_BADGE_UP = ("Boulder", "Soul", "Volcano")
if R.name == "emerald":
    _BADGE_UP = ("Stone", "Balance", "Mind")
    GYMS = [("roxanne", "Roxanne", ("ROCK",), ("ROCK",)), ("brawly", "Brawly", ("FIGHT",), ("FIGHT",)),
            ("wattson", "Wattson", ("ELECTR",), ("ELECTR",)), ("flannery", "Flannery", ("FIRE",), ("FIRE",)),
            ("norman", "Norman", ("NORMAL",), ("NORMAL",)), ("winona", "Winona", ("FLYING",), ("FLYING",)),
            ("tate", "Tate and Liza", ("PSYCHC",), ("PSYCHC",)), ("juan", "Juan", ("WATER",), ("WATER", "ICE")),
            ("league", "the Elite Four (Sidney first)", ("DARK",), ("DARK",))]

HEAL_HP = {"POTION": 20, "SUPER POTION": 50, "HYPER POTION": 200, "MAX POTION": 999, "FULL RESTORE": 999,
           "FRESH WATER": 50, "SODA POP": 60, "LEMONADE": 80, "MOOMOO MILK": 100, "BERRY JUICE": 20,
           "ORAN BERRY": 10, "SITRUS BERRY": 30, "ENERGYPOWDER": 50, "ENERGY ROOT": 200}
CURES = {"PSN": ("ANTIDOTE", "PECHA BERRY", "FULL HEAL"), "PAR": ("PARLYZ HEAL", "CHERI BERRY", "FULL HEAL"),
         "SLP": ("AWAKENING", "CHESTO BERRY", "FULL HEAL"), "BRN": ("BURN HEAL", "RAWST BERRY", "FULL HEAL"),
         "FRZ": ("ICE HEAL", "ASPEAR BERRY", "FULL HEAL")}
# pret data/maps/<Town>_Mart/scripts.inc 의 pokemart 목록 (위에서부터 순서) / src/data/items.h 가격
MART_ITEMS = {
    "ViridianCity_Mart": ["POKE BALL", "POTION", "ANTIDOTE", "PARLYZ HEAL"],
    "PewterCity_Mart": ["POKE BALL", "POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "BURN HEAL", "ESCAPE ROPE",
                        "REPEL"],
    "CeruleanCity_Mart": ["POKE BALL", "SUPER POTION", "POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "BURN HEAL",
                          "ESCAPE ROPE", "REPEL"],
    "VermilionCity_Mart": ["POKE BALL", "SUPER POTION", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "ICE HEAL", "REPEL"],
    "LavenderTown_Mart": ["GREAT BALL", "SUPER POTION", "REVIVE", "ANTIDOTE", "PARLYZ HEAL", "BURN HEAL", "ICE HEAL",
                          "ESCAPE ROPE", "SUPER REPEL"],
    "FuchsiaCity_Mart": ["ULTRA BALL", "GREAT BALL", "SUPER POTION", "REVIVE", "FULL HEAL", "MAX REPEL"],
    "SaffronCity_Mart": ["GREAT BALL", "HYPER POTION", "REVIVE", "FULL HEAL", "ESCAPE ROPE", "MAX REPEL"],
    # pret CeladonCity_DepartmentStore_2F: 점원 둘. TM 점원 (1,6) 목록 (아이템 점원 (1,8) 은 따로)
    "CeladonCity_DepartmentStore_2F": ["TM05", "TM15", "TM28", "TM31", "TM43", "TM45"],
    "CinnabarIsland_Mart": ["ULTRA BALL", "GREAT BALL", "HYPER POTION", "REVIVE", "FULL HEAL", "ESCAPE ROPE",
                            "MAX REPEL"],
}
# pret IndigoPlateau_PokemonCenter_1F: 센터 안 왼쪽 점원 (0,7). 고급상처약은 안 판다 (풀회복약/풀회복/기력의조각)
MART_ITEMS["IndigoPlateau_PokemonCenter_1F"] = ["ULTRA BALL", "GREAT BALL", "FULL RESTORE", "MAX POTION", "REVIVE",
                                                "FULL HEAL", "MAX REPEL"]
# pret CeladonCity_DepartmentStore_4F_Items (추천 엔트리의 불꽃의돌)
MART_ITEMS["CeladonCity_DepartmentStore_4F"] = ["POKE DOLL", "RETRO MAIL", "FIRE STONE", "THUNDERSTONE", "WATER STONE",
                                                "LEAF STONE"]
MART_CLERK = {"CeladonCity_DepartmentStore_2F": "shop clerk at x=1, y=6",
              "IndigoPlateau_PokemonCenter_1F": "shop clerk at x=0, y=7"}   # 점원이 여럿인 가게: MART_ITEMS 를 파는 점원
# 같은 가게의 둘째 점원 (물건 목록, 점원). pret CeladonCity_DepartmentStore_2F_Items / map.json 점원 (1,8)
MART_SECOND = {"CeladonCity_DepartmentStore_2F": (
    ["GREAT BALL", "SUPER POTION", "REVIVE", "ANTIDOTE", "PARLYZ HEAL", "AWAKENING", "BURN HEAL", "ICE HEAL",
     "SUPER REPEL"], "shop clerk at x=1, y=8")}
if R.name == "emerald":
    from .story_emerald import MART_CLERK, MART_ITEMS, MART_SECOND  # noqa: F811
PRICES = {"TM05": 1000, "TM15": 7500, "TM28": 2000, "TM31": 3000, "TM43": 3000, "TM45": 3000,   # pret items.json
          "POKE BALL": 200, "GREAT BALL": 600, "ULTRA BALL": 1200, "POTION": 300, "SUPER POTION": 700,
          "HYPER POTION": 1200, "REVIVE": 1500, "FULL HEAL": 600, "ANTIDOTE": 100, "PARLYZ HEAL": 200,
          "AWAKENING": 250, "BURN HEAL": 250, "ICE HEAL": 250, "ESCAPE ROPE": 550, "REPEL": 350, "SUPER REPEL": 500,
          "MAX REPEL": 700, "POKE DOLL": 1000, "RETRO MAIL": 50,
          "FIRE STONE": 2100, "THUNDERSTONE": 2100, "WATER STONE": 2100, "LEAF STONE": 2100, "FULL RESTORE": 3000, "MAX POTION": 2500,
          "X ATTACK": 500, "X SPECIAL": 350, "ENERGY ROOT": 800}

BALLS = ("POKE BALL", "GREAT BALL", "ULTRA BALL", "MASTER BALL", "SAFARI BALL", "NET BALL", "DIVE BALL",
         "NEST BALL", "REPEAT BALL", "TIMER BALL", "LUXURY BALL", "PREMIER BALL")
GRID = ["top-left", "top-right", "bottom-left", "bottom-right"]
WEAK_BST = 220
RODS = ("OLD ROD", "GOOD ROD", "SUPER ROD")


def mult(atk: str, defend) -> float:
    m = 1.0
    for d in defend:
        m *= 0.0 if atk == "GROUND" and d == "LEVITATE" else TYPE_CHART.get((atk, d), 1.0)       # LEVITATE: plan_foes 의 부유
    return m


def word(m: float) -> str:
    if m == 0:
        return "NO EFFECT"
    if m >= 4:
        return "4x SUPER EFFECTIVE"
    if m >= 2:
        return "2x super effective"
    # 점검 12/29: '0.5x weak' 를 작은 모델이 'weak to' (약점) 로 거꾸로 읽었다 -> 게임의 글과 같은 말로
    if m <= 0.25:
        return "0.25x barely hurts"
    if m < 1:
        return "0.5x not very effective"
    return "1x normal damage"


def types_of(mon) -> tuple:
    if mon is None:
        return ()
    if getattr(mon, "types", None):
        return tuple(mon.types)
    s = SPECIES.get(mon.species_id)
    return s[1] if s else ()


def map_key(name: str) -> str:
    """이름 비교용: 대문자와 숫자만 ('Lt. Surge' = 'LT SURGE', 'VINE WHIP' = 'VineWhip')"""
    return "".join(ch for ch in name.upper() if ch.isalnum())


def next_gym(state):
    from .guide import STAGES, current
    i, _ = current(state)
    keys = [s.key for s in STAGES[i:]]
    return next((g for k in keys for g in GYMS if g[0] == k), None)      # 이야기에 나오는 순서대로


def out_of_attacks(mon) -> bool:
    """공격기(위력 있는 기술) PP 가 하나도 안 남음"""
    moves = getattr(mon, "moves", None) or []
    # 공격기가 아예 없는 포켓몬(ABRA 의 TELEPORT 등)은 센터에 가도 달라지지 않으니 False
    return any(m.power for m in moves) and mon.hp > 0 and not any(m.power and m.pp > 0 for m in moves)


def lead_low_attacks(state, limit: int = 4) -> bool:
    """가장 센 포켓몬의 공격기 PP 합이 limit 이하 (피드백 game1/4: VINE WHIP 하나뿐인 VENUSAUR 가 터널/트레이너 앞에서
    PP 0 이 되어 GROWL 만 씀) -> 떨어지기 전에 센터로"""
    party = [m for m in getattr(state, "party", []) or [] if m.hp > 0 and getattr(m, "moves", None)]
    if not party:
        return False
    top = max(m.level for m in party)
    return any(any(mv.power for mv in m.moves) and sum(mv.pp for mv in m.moves if mv.power) <= limit
               for m in party if m.level == top)


def bag_count(state, names) -> int:
    return sum(q for pocket in state.bag.values() for (n, q) in pocket if n in names)


# ---- 실제 데미지 계산 (pret src/pokemon.c CalculateBaseDamage, src/battle_script_commands.c) ----
# 3세대는 기술 '타입'으로 물리/특수가 정해진다
PHYSICAL = {"NORMAL", "FIGHT", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL"}
STAGE_RATIO = [(10, 40), (10, 35), (10, 30), (10, 25), (10, 20), (10, 15), (10, 10),
               (15, 10), (20, 10), (25, 10), (30, 10), (35, 10), (40, 10)]          # gStatStageRatios
ACC_RATIO = [(33, 100), (36, 100), (43, 100), (50, 100), (60, 100), (75, 100), (1, 1),
             (133, 100), (166, 100), (2, 1), (233, 100), (133, 50), (3, 1)]          # sAccuracyStageRatios
ABILITY_LEVITATE, ABILITY_WONDER_GUARD = 26, 25
SHADOW_TAG, MAGNET_PULL, ARENA_TRAP = 23, 42, 71


def trapped(me, foe) -> bool:
    """교체도 도망도 막힌 대면인지 (pret battle_main.c: B_ACTION_SWITCH 와 IsRunningFromBattleImpossible). 쓰러지면 바꿀 수 있다.
    피드백 12/29 (game3): 개미지옥 톱치 앞에서 'switch MARSHTOMP' 만 되풀이했다 (막힌 교체는 턴도 쓰지 않는다)"""
    if not me or not foe or not me.hp:
        return False
    his, types = getattr(foe, "ability", 0), {str(t).upper() for t in types_of(me)}
    return bool(getattr(me, "held", False) or his == SHADOW_TAG or his == MAGNET_PULL and "STEEL" in types
                or his == ARENA_TRAP and "FLYING" not in types and getattr(me, "ability", 0) != ABILITY_LEVITATE)


FIXED = {"SONICBOOM": 20, "DRAGONRAGE": 40}           # _plain 이름
LEVEL_DAMAGE = {"SEISMICTOSS", "NIGHTSHADE"}
MULTI_HIT = {"DOUBLESLAP": 3, "COMET PUNCH": 3, "FURY ATTACK": 3, "PIN MISSILE": 3, "SPIKE CANNON": 3,
             "BARRAGE": 3, "FURY SWIPES": 3, "BONE RUSH": 3, "ARM THRUST": 3, "BULLET SEED": 3,
             "ICICLE SPEAR": 3, "ROCK BLAST": 3, "DOUBLE KICK": 2, "TWINEEDLE": 2, "BONEMERANG": 2}
HITS = {re.sub(r"[^A-Z]", "", k): v for k, v in MULTI_HIT.items()}       # 3 = 2~5번 (평균 3번)
TWO_TURN = {"SOLARBEAM", "SOLAR BEAM", "SKY ATTACK", "RAZOR WIND", "SKULL BASH", "HYPER BEAM", "BLAST BURN",
            "HYDRO CANNON", "FRENZY PLANT"}   # 한 턴을 더 쓰므로 턴당 절반으로 본다

# 첫 턴에 숨고 둘째 턴에 때린다. 숨은 동안은 안 맞으니 턴당 데미지는 그대로 보지만, 바로 끝낼 기술이 있으면 그쪽이 낫다
HIDE_FIRST = {"DIG", "FLY", "DIVE", "BOUNCE"}


def _stage(value: int, stage: int) -> int:
    n, d = STAGE_RATIO[max(0, min(12, stage))]
    return value * n // d


def real_stats(mon) -> tuple:
    """배틀에 나와 있으면 배틀 능력치, 벤치에 있으면 파티 능력치 (둘 다 atk, def, spe, spa, spd).
    2026-12-25 점검: 벤치 포켓몬은 stats 가 비어 있고 pstats 에만 있어서, 교체할 상대의 데미지를 늘 '모름' 으로 셈 ->
    better_switch 가 실제 게임에서 한 번도 교체를 못 했다 (시험은 벤치에도 stats 를 넣어 줘서 통과했음)"""
    return getattr(mon, "stats", ()) or getattr(mon, "pstats", ()) or ()


# 특성 번호 (pret include/constants/abilities.h). 이 타입의 기술은 아예 안 통한다
IMMUNE = {("ELECTR", 10), ("WATER", 11), ("FIRE", 18), ("GROUND", ABILITY_LEVITATE)}
PINCH = {("GRASS", 65), ("FIRE", 66), ("WATER", 67), ("BUG", 68)}      # OVERGROW, BLAZE, TORRENT, SWARM: HP 1/3 이하면 1.5배
THICK_FAT, HUSTLE, GUTS, MARVEL_SCALE, CLOUD_NINE, AIR_LOCK = 47, 55, 62, 63, 13, 77
HUGE_POWER, PURE_POWER, SOUNDPROOF = 37, 74, 43
SOUNDS = {"SNORE", "UPROAR", "HYPERVOICE"}              # pret sSoundMovesTable 중 데미지를 주는 것
# pret battle_moves.h MOVE_TARGET_BOTH 중 데미지를 주는 것: 2:2 에서 상대 둘이 서 있으면 데미지가 절반
HITS_BOTH = frozenset((13, 51, 57, 59, 75, 129, 145, 157, 181, 196, 239, 257, 284, 304, 314, 323, 330))
COMPOUND_EYES, SAND_VEIL = 14, 8
VITAL_THROW = 233
RAIN, RAIN_NOW, SANDSTORM, SUN, HAIL = 0x07, 0x01, 0x18, 0x60, 0x80    # gBattleWeather
CHOICE_BAND, LIGHT_BALL, THICK_CLUB = 186, 202, 224
FLAIL_POWER = ((1, 200), (4, 150), (9, 100), (16, 80), (32, 40), (48, 20))
WEIGHT_POWER = ((100, 20), (250, 40), (500, 60), (1000, 80), (2000, 100))


def _plain(name: str) -> str:
    return re.sub(r"[^A-Z]", "", name.upper())             # 이름표마다 SONICBOOM / SONIC BOOM 처럼 다르다


def _weather(user, foe) -> int:
    calm = {getattr(user, "ability", 0), getattr(foe, "ability", 0)} & {CLOUD_NINE, AIR_LOCK}
    return 0 if calm else getattr(foe, "weather", 0) or getattr(user, "weather", 0)


def _powers(user, foe, mv) -> tuple:
    """(낮을 때, 평균, 높을 때) 위력. 매번 달라지거나 지금 상태로 정해지는 기술 (pret battle_script_commands.c)"""
    name, status = _plain(mv.name), (user.status or "")[:3]
    p = mv.power
    if name == "MAGNITUDE":
        return 30, 71, 110                                 # 10~150 이지만 열에 아홉은 이 안
    if name in ("FLAIL", "REVERSAL"):
        left = max(1, user.hp * 48 // max(user.max_hp, 1)) if user.hp else 0
        p = next(v for top, v in FLAIL_POWER if left <= top)
    elif name == "LOWKICK" and foe.species_id in WEIGHT:
        p = next((v for top, v in WEIGHT_POWER if WEIGHT[foe.species_id] < top), 120)
    elif name in ("ERUPTION", "WATERSPOUT"):
        p = max(1, p * user.hp // max(user.max_hp, 1))
    elif name == "FACADE" and status in ("PSN", "BRN", "PAR") or name == "SMELLINGSALT" and "PAR" in (foe.status or ""):
        p *= 2
    return p, p, p


def _before_roll(user, foe, mv, power, two: bool = False) -> int:
    """pret CalculateBaseDamage + Cmd_typecalc 를 같은 순서와 같은 버림으로. 급소와 85~100% 난수는 빼고.
    two: 2:2 에서 맞는 쪽 둘이 다 서 있다"""
    us, fs = real_stats(user), real_stats(foe)
    st_u, st_f = user.stages or (6,) * 8, foe.stages or (6,) * 8
    mine, his = getattr(user, "ability", 0), getattr(foe, "ability", 0)
    phys = mv.type in PHYSICAL
    a, d = us[0 if phys else 3], fs[1 if phys else 4]
    if phys and mine in (HUGE_POWER, PURE_POWER):          # 점검 12/29: 마릴리, 요가램 계열의 물리 기술을 절반으로 셌다
        a *= 2
    badge_u, badge_f = getattr(user, "badges", ()), getattr(foe, "badges", ())
    if _BADGE_UP[0 if phys else 2] in badge_u:      # 배지는 우리 포켓몬만 10%
        a = a * 110 // 100
    if _BADGE_UP[1 if phys else 2] in badge_f:
        d = d * 110 // 100
    item, kind = getattr(user, "item", 0), user.species_id
    if TYPE_ITEMS.get(item, ("",))[0] == mv.type:
        a = a * (100 + TYPE_ITEMS[item][1]) // 100
    if phys:
        a = a * 150 // 100 if item == CHOICE_BAND else a
        a = a * 2 if item == THICK_CLUB and kind in (104, 105) else a
        a = a * 150 // 100 if mine == HUSTLE else a
        a = a * 150 // 100 if mine == GUTS and user.status else a
        d = d * 150 // 100 if his == MARVEL_SCALE and foe.status else d
        d = d // 2 if _self_ko(mv) else d                  # EXPLOSION / SELFDESTRUCT 는 상대 방어를 절반으로
    else:
        a = a * 2 if item == LIGHT_BALL and kind == 25 else a
        a = a // 2 if his == THICK_FAT and mv.type in ("FIRE", "ICE") else a
    if (mv.type, mine) in PINCH and user.hp <= user.max_hp // 3:
        power = power * 150 // 100
    a, d = _stage(a, st_u[1 if phys else 4]), max(1, _stage(d, st_f[2 if phys else 5]))
    base = a * power * (2 * user.level // 5 + 2) // d // 50
    if phys and "BRN" in (user.status or "") and mine != GUTS:
        base //= 2
    if getattr(foe, "screens", 0) & (1 if phys else 2):    # REFLECT / LIGHT SCREEN
        base = 2 * (base // 3) if two else base // 2
    if two and getattr(mv, "id", 0) in HITS_BOTH:
        base //= 2
    if phys:
        base = max(1, base)
    else:
        sky = _weather(user, foe)
        if sky & RAIN_NOW and mv.type in ("FIRE", "WATER"):
            base = base * 15 // 10 if mv.type == "WATER" else base // 2
        if sky & (RAIN | SANDSTORM | HAIL) and _plain(mv.name) == "SOLARBEAM":
            base //= 2
        if sky & SUN and mv.type in ("FIRE", "WATER"):
            base = base * 15 // 10 if mv.type == "FIRE" else base // 2
    base += 2
    if _plain(mv.name) == "STRUGGLE":
        return base                                        # 타입 상성도 자속도 없다
    if mv.type in types_of(user):
        base = base * 15 // 10
    for kind in TYPE_ORDER.get(mv.type, ()):
        if kind in types_of(foe):                          # 0배는 _damage 에서 먼저 걸러진다
            base = max(1, int(base * TYPE_CHART[mv.type, kind]))
    return base


def _hit_chance(user, foe, mv) -> float:
    if mv.accuracy == 0 or mv.id == VITAL_THROW:         # 표에는 100 이지만 빗나가지 않는다 (pret Cmd_accuracycheck: EFFECT_VITAL_THROW)
        return 1.0
    name, sky, acc = _plain(mv.name), _weather(user, foe), mv.accuracy
    if name == "THUNDER" and sky & RAIN:
        return 1.0
    if name == "THUNDER" and sky & SUN:
        acc = 50
    st_u, st_f = user.stages or (6,) * 8, foe.stages or (6,) * 8
    an, ad = ACC_RATIO[max(0, min(12, st_u[6] + 6 - st_f[7]))]
    calc = acc * an // ad
    if getattr(user, "ability", 0) == COMPOUND_EYES:
        calc = calc * 130 // 100
    if getattr(foe, "ability", 0) == SAND_VEIL and sky & SANDSTORM:
        calc = calc * 80 // 100
    if getattr(user, "ability", 0) == HUSTLE and mv.type in PHYSICAL:
        calc = calc * 80 // 100
    return min(1.0, calc / 100)


def damage(user, foe, mv) -> tuple[int, int, float] | None:
    """(최소, 최대 데미지, 명중 확률). 능력치를 못 읽었으면 None. 급소 (1/16, 2배) 는 운이라 넣지 않는다"""
    full = _damage(user, foe, mv)
    return full and (full[0], full[2], full[3])


def expected(user, foe, mv) -> float | None:
    """한 번 썼을 때 평균 데미지 (명중률 반영)"""
    full = _damage(user, foe, mv)
    return full and full[1] * full[3]


SPARE_TURNS = 0.3


def spare_slot(user, foe) -> int | None:
    """거의 같은 턴 수로 쓰러뜨릴 수 있는 기술 중 PP 가 가장 많이 남은 칸 (못 재면 None). 피드백(3회차 game4): 사천왕부터 챔피언까지
    PP 를 채울 곳이 없는데 센 기술만 써서, 그린의 RHYDON (물 4배) 앞에서 SURF 0, BLIZZARD 0, RETURN 1 이었다.
    모의 (PP 를 세고 회복약 8개, Lv82): 챔피언까지 깬 비율 0% -> 9%, 목호까지 이긴 비율 55% -> 79%"""
    turns = {}
    for k, mv in enumerate(user.moves):
        hit = expected(user, foe, mv) if mv.pp > 0 and mv.power and "DESTRUCT" not in _plain(mv.name) else 0
        rate = _hit_chance(user, foe, mv) if hit else 0
        if hit and rate:
            turns[k] = -(-foe.hp // max(1, hit / rate)) / rate
            if _plain(mv.name) in {_plain(n) for n in TWO_TURN} | HIDE_FIRST:
                turns[k] *= 2
    if not turns:
        return None
    soon = min(turns.values()) + SPARE_TURNS
    return max((k for k in turns if turns[k] <= soon), key=lambda k: (user.moves[k].pp, -turns[k]))


def times(mv, foe) -> float:
    """기술 하나가 이 상대에게 통하는 배율: 타입표에 특성 (부유, 축전, 저수, 타오르는불꽃, 방음, 불가사의부적) 까지. 효과가 정해진 기술은
    1 이나 0 뿐이다 (게임도 '효과가 굉장했다' 를 띄우지 않는다). 점검 12/29: 조언의 글이 타입표만 봐서, 부유인 루나톤에게 땅 기술을 '2x' 로 적었다"""
    name, his = _plain(mv.name), getattr(foe, "ability", 0)
    if name == "STRUGGLE":
        return 1.0
    m = mult(mv.type, types_of(foe))
    if (mv.type, his) in IMMUNE or his == ABILITY_WONDER_GUARD and m < 2 or his == SOUNDPROOF and name in SOUNDS:
        return 0.0
    return min(m, 1.0) if m and (name in FIXED or name in LEVEL_DAMAGE or name in ("PSYWAVE", "SUPERFANG")) else m


def _damage(user, foe, mv, two: bool = False):
    """(최소, 평균, 최대, 명중 확률) 또는 None. two: 2:2 에서 맞는 쪽 둘이 다 서 있다"""
    us, fs = real_stats(user), real_stats(foe)
    if not us or not fs or not us[0] or not fs[1]:
        return None
    hit, name = _hit_chance(user, foe, mv), _plain(mv.name)
    m = times(mv, foe)
    same = lambda n: (n, n, n, hit)
    if m == 0 or name == "DREAMEATER" and "SLP" not in (foe.status or ""):       # 잠든 상대에게만 통한다
        return same(0)
    if name in FIXED:
        return same(FIXED[name])
    if name in LEVEL_DAMAGE:
        return same(user.level)
    if name == "PSYWAVE":
        return max(1, user.level // 2), user.level, user.level * 3 // 2, hit
    if name == "SUPERFANG":
        return same(max(1, foe.hp // 2))
    low, mid, high = (_before_roll(user, foe, mv, p, two) for p in _powers(user, foe, mv))
    few, usual, many = (2, 3, 5) if HITS.get(name) == 3 else (HITS.get(name, 1),) * 3
    return max(1, low * 85 // 100) * few, max(1.0, mid * 0.925) * usual, high * many, hit


SELF_KO = {"EXPLOSION", "SELFDESTRUCT", "MEMENTO"}      # 이름은 빈칸/줄표 없이 비교 (이름표에는 SELF DESTRUCT)


def _self_ko(mv) -> bool:
    return re.sub(r"[^A-Z]", "", mv.name.upper()) in SELF_KO


def _worth_fainting(user, foe, dmg) -> bool:
    """피드백(game4): 키우는 중인 GEODUDE 24 가 HP 가 가득한데 야생 CUBONE 에게 자폭 -> 늘 쓰러져 있고 경험치도 못 받음.
    곧 쓰러질 때 (HP 30% 이하) 약하지 않은 상대에게, 또는 훨씬 센 (5레벨 이상) 멀쩡한 상대를 확실히 데려갈 때만"""
    if foe is None:
        return user.hp <= user.max_hp * 0.3
    if user.hp <= user.max_hp * 0.3:
        return foe.level >= user.level
    return dmg is not None and dmg[0] >= foe.hp > foe.max_hp * 0.5 and foe.level >= user.level + 5


def _move_scores(user, enemy_types, foe=None):
    """[(점수, 번호, 이름, 배율, 설명)] 위력 0 인 변화기는 점수 0.
    상대 능력치를 읽을 수 있으면 점수 = 한 턴 기대 데미지 (명중률 반영), 상대를 쓰러뜨릴 수 있으면 크게 가산."""
    utypes = types_of(user)
    out = []
    for i, mv in enumerate(user.moves):
        if not mv.type:
            continue
        m = times(mv, foe) if foe is not None else mult(mv.type, enemy_types)
        stab = 1.5 if mv.type in utypes else 1.0
        dmg = damage(user, foe, mv) if foe is not None and mv.power else None
        if mv.pp == 0:
            out.append((-1, i, mv.name, m, "no PP left"))
        elif mv.power == 0:
            out.append((0, i, mv.name, m, "status move, no damage"))
        elif mv.name.upper() == "DREAM EATER" and foe is not None and "SLP" not in (foe.status or ""):
            out.append((0, i, mv.name, m, "works only on a sleeping foe, no damage now"))
        elif _plain(mv.name) == "FAKEOUT":
            # 피드백 19:43 (game1): 마크탕이 훈련 내내 속여때리기를 골랐다. 나온 첫 턴에만 되고 그 뒤로는 실패한다 (pret jumpifnotfirstturn).
            # 첫 턴에 쓰는 것은 앞을 내다보는 쪽 (duel) 이 고른다
            out.append((1, i, mv.name, m, "works only on the first turn after coming out"))
        elif _self_ko(mv) and not _worth_fainting(user, foe, dmg):
            # 피드백(game4): GRAVELER 가 EXPLOSION (위력 250) 을 배움 -> 최고 기술로 골라 자폭할 수 있음
            out.append((1, i, mv.name, m, "makes your Pokemon faint, only when it is about to faint anyway"))
        elif dmg is not None:
            lo, hi, hit = dmg
            # 피드백 12/29 (game4, 민지): 코터스에게 반한 늪짱이가 구멍파기를 열두 번 골라 거의 못 맞혔다. 두 턴 모두 움직여야 맞는데
            # 턴마다 절반은 쉬고, 땅속으로 들어가 피하는 이득도 없어진다 -> 물대포
            stalls = mv.name.upper() in HIDE_FIRST and (getattr(user, "attracted", False) or getattr(user, "confused", False)
                                                        or "PAR" in (user.status or ""))
            per_turn = 0.5 if stalls or mv.name.upper() in TWO_TURN else 1.0
            score = expected(user, foe, mv) * per_turn
            ko = foe.hp and lo >= foe.hp
            if ko:
                # 확실히 쓰러뜨리는 기술 중에서는 잘 맞는 것. 피드백(3회차 game3): 라이츄 14/62 앞에서 물의파동 대신 두 턴짜리
                # 구멍파기를 골랐다 (그 사이 상대가 회복하거나 한 대 더 때릴 수 있다)
                # 사용자(3회차 game1): 이상해꽃의 GIGA DRAIN (PP 5) 이 약한 상대에게 다 쓰여 RHYHORN 앞에서 RETURN 만 남음 ->
                # 어느 기술로도 끝나면 PP 가 8 아래로 떨어진 기술은 아낀다
                slow = mv.name.upper() in HIDE_FIRST or mv.name.upper() in TWO_TURN
                score = (500 if slow else 1000) * hit + min(mv.pp, 8) + min(hi, 999) / 1000
            pct = f"{lo * 100 // max(foe.max_hp, 1)}-{hi * 100 // max(foe.max_hp, 1)}% of its max HP"
            desc = (f"{word(m)}" + (", same-type bonus" if stab > 1 else "") + f", {lo}-{hi} damage ({pct})"
                    + (f", {round(hit * 100)}% to hit" if hit < 1 else "") + (", KNOCKS IT OUT" if ko else ""))
            out.append((score, i, mv.name, m, desc))
        else:
            out.append((mv.power * m * stab, i, mv.name, m, word(m) + (", same-type bonus" if stab > 1 else "")))
    return out


def exchange(me, foe):
    """(내가 상대를 쓰러뜨리는 데 걸리는 턴, 내가 버티는 턴) 또는 None (능력치를 못 읽으면).
    기대 데미지 (명중률 반영) 로 센다"""
    if not me or not foe or not me.moves or not foe.moves:
        return None
    def best(user, target):
        # 피드백(3회차 game1): 두 턴짜리 SOLARBEAM 을 한 턴으로 세어, 라프라스와의 싸움을 실제의 두 배로 유리하게 보았다.
        # 우리 것만 절반으로 센다 (상대 것은 한 번에 맞는 데미지가 중요하다). 기술 점수 (_move_scores) 와 같은 기준
        hits = [(expected(user, target, mv), user is me and mv.name.upper() in TWO_TURN)
                for mv in user.moves if mv.power and mv.pp != 0 and not _self_ko(mv)]
        return None if not hits or any(h is None for h, _ in hits) else max(h / 2 if slow else h for h, slow in hits)
    deal, take = best(me, foe), best(foe, me)
    if deal is None or take is None:
        return None
    return foe.hp / max(deal, 0.5), me.hp / max(take, 0.5)


def winning(me, foe, fast_first: bool = True) -> bool:
    """지금 나와 있는 포켓몬이 이 상대를 먼저 쓰러뜨리는 싸움인지 (교체하면 오히려 한 대 공짜로 맞는다)"""
    ex = exchange(me, foe)
    if ex is None:
        return False
    to_ko, to_die = ex
    import math
    return math.ceil(to_ko - 1e-9) <= max(math.ceil(to_die - 1e-9) - (0 if fast_first else 1), 0) or to_ko <= 1


def switch_cost(m, foe, entering: bool = True, factor: float = 1.0):
    """교체 판단의 단 하나의 기준 (사용자: 교체 규칙 합치기). 상대를 쓰러뜨릴 때까지 잃는 HP 비율: 낮을수록 좋고 1 이상이면
    먼저 쓰러진다. entering: 바꿔 들어오면 한 대 더 맞는다 (쓰러져서 내보낼 때는 False). factor: 사천왕 기록에서 이 상대를
    잘 잡았으면 1 보다 크다 (bossbook.foe_factor). 능력치를 못 읽으면 None"""
    ex = exchange(m, foe)
    if ex is None:
        return None
    to_ko, to_die = ex
    # 상대 기술이 안 통해도 (유령 상대의 PIDGEY) 쓰러뜨리는 데 한참 걸리면 안전하지 않다: 그동안 맹독이나 혼란에 당한다
    return max((to_ko + (1 if entering else 0)) / max(to_die, 0.01), to_ko / LONG_FIGHT) / max(factor, 0.01)


LONG_FIGHT = 8          # 턴: 이만큼 걸리는 싸움은 진 것으로 친다


def _is_active(m, me, party) -> bool:
    """파티 목록의 m 이 지금 나와 있는 me 인지. 파티의 HP 는 배틀보다 조금 늦게 바뀐다 -> 같은 종과 레벨이 하나뿐이면 HP 는 안 본다"""
    if (m.species_id, m.level) != (me.species_id, me.level):
        return False
    return m.hp == me.hp or sum((x.species_id, x.level) == (me.species_id, me.level) for x in party) == 1


def free_switch(party, me, foe, factor=None, skip=None):
    """상대가 쓰러진 뒤 '포켓몬을 바꾸겠습니까?' 에서 내보낼 포켓몬: (포켓몬, 지금 손실, 그 포켓몬 손실) 또는 None.
    이때 바꾸면 한 대도 맞지 않으니 (entering=False) better_switch 보다 작은 차이에도 바꾼다. 사천왕 연속전 모의 (판마다 1000번):
    국화까지 이길 확률 game1 13% -> 40%, game3 8% -> 37%"""
    f = factor or (lambda m: 1.0)
    cost_me = switch_cost(me, foe, entering=False, factor=f(me))
    if cost_me is None or cost_me < 0.35:
        return None
    best = None
    for m in party:
        if m.hp == 0 or _is_active(m, me, party) or (skip and skip(m)):
            continue
        cost = switch_cost(m, foe, entering=False, factor=f(m))
        if cost is not None and cost < 0.9 and cost + 0.15 < cost_me and (best is None or cost < best[2]):
            best = (m, cost_me, cost)
    return best


def better_switch(state, factor=None):
    """사용자: 썬더 vs 롱스톤처럼 누가 봐도 불리한 대면이면 바꿔야 함 -> (바꿀 포켓몬, 지금 손실, 그 포켓몬 손실) 또는 None.
    지금 포켓몬이 이기더라도 HP 를 많이 잃고 (35% 이상), 훨씬 적게 잃는 (90% 미만, 0.3 이상 차이) 포켓몬이 있으면 바꾼다
    (다음 배틀까지 회복이 없으니). 손실은 switch_cost"""
    me, foe = getattr(state, "battle_player", None), getattr(state, "battle_enemy", None)
    if not me or not foe or me.hp == 0 or foe.hp == 0:
        return None
    f = factor or (lambda m: 1.0)
    cost_me = switch_cost(me, foe, entering=False, factor=f(me))
    if cost_me is None or cost_me < 0.35:
        return None
    best = None
    for m in getattr(state, "party", []) or []:
        if m.hp == 0 or _is_active(m, me, state.party):
            continue
        cost = switch_cost(m, foe, entering=True, factor=f(m))
        if cost is not None and cost < 0.9 and cost + 0.3 < cost_me and (best is None or cost < best[2]):
            best = (m, cost_me, cost)
    return best


SLEEP_TURNS = 2         # 막 잠든 상대가 쉬는 턴 (pret: 1~4 턴 중 하나, 두 턴 이상일 확률 75%)


def sleep_switch(state, factor=None, skip=None):
    """막 잠든 상대 앞에서는 교체에 턴이 들지 않는 셈이다 -> 상성이 좋은 포켓몬: (포켓몬, 지금 손실, 그 포켓몬 손실) 또는 None.
    보고(3회차 game1, 그린의 코뿌리): RETURN 과 SOLARBEAM PP 가 0 인 이상해꽃이 재워 놓고 TACKLE (178 중 16) 만 썼다. 니드킹의
    SURF 는 4배로 150 쯤. 모의 (Lv96, 회복약 4개, 650번): 목호까지 이긴 비율 63% -> 73%"""
    me, foe = getattr(state, "battle_player", None), getattr(state, "battle_enemy", None)
    if not me or not foe or me.hp == 0 or foe.hp == 0:
        return None
    f = factor or (lambda m: 1.0)

    def cost(m, entering):
        ex = exchange(m, foe)
        if ex is None:
            return None
        return 9.0 if ex[0] > LONG_FIGHT else max(0, ex[0] + entering - SLEEP_TURNS) / max(ex[1], 0.01) / max(f(m), 0.01)
    cost_me, best = cost(me, 0), None
    if cost_me is None or cost_me < 0.35:
        return None
    for m in getattr(state, "party", []) or []:
        if m.hp == 0 or _is_active(m, me, state.party) or (skip and skip(m)):
            continue
        c = cost(m, 1)
        if c is not None and c < 0.9 and c + 0.3 < cost_me and (best is None or c < best[2]):
            best = (m, cost_me, c)
    return best


def battle_tips(state) -> list[str]:
    me, foe = state.battle_player, state.battle_enemy
    if not me or not foe:
        return []
    ft = types_of(foe)
    tips = []
    scores = _move_scores(me, ft, foe)
    if "double" in (state.battle_kind or ""):
        from . import pairs
        two = pairs.tips(state)                    # 둘의 기술과 대상은 한꺼번에 정한다: 왼쪽 상대만 본 조언은 하지 않는다
        if two:
            return two + _care_tips(state, me)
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
    danger = max((taken(t, me) for t in ft), default=1.0)
    alive = [m for m in state.party if m.hp > 0 and m.species_id != me.species_id]
    # 사용자: 이길 수 있는 싸움에서 왜 교체하냐 -> 지금 포켓몬이 먼저 쓰러뜨리는 싸움이면 교체를 권하지 않는다
    # (예전엔 타입 배율 2배만 보고 권했고, 후보 점수(위력)와 지금 점수(데미지)의 단위도 달랐음)
    swap = better_switch(state) if me.hp > 0 else None
    if swap:
        m, c_me, c_m = swap
        tips.append(f"Bad matchup: {me.species} would lose about {min(c_me, 1) * 100:.0f}% of its HP"
                    + (" (it faints first)" if c_me >= 1 else "") + f" to beat {foe.species}, while {m.species} "
                    f"Lv{m.level} would lose about {c_m * 100:.0f}% even with the hit on the way in. SWITCH to "
                    f"{m.species} (switch tool, target {m.species}).")
    elif me.hp > 0 and winning(me, foe):
        tips.append(f"You win this exchange: {me.species} knocks {foe.species} out before it falls. Keep fighting, "
                    "do NOT switch (a switch gives the foe a free hit).")
    elif danger >= 2 or (scores and max(scores)[0] <= 0):
        better = []
        mine = exchange(me, foe)
        for m in alive:
            ex = exchange(m, foe)
            if ex is not None and mine is not None:
                # 같은 단위 (턴) 로 비교: 들어오면서 한 대 맞으니 버티는 턴에서 1을 뺀다
                to_ko, to_die = ex
                if to_die - 1 >= 1 and (to_die - 1) / max(to_ko, 0.05) > mine[1] / max(mine[0], 0.05):
                    better.append(((to_die - 1) / max(to_ko, 0.05), m))
                continue
            sc = _move_scores(m, ft)
            off = max((s[0] for s in sc), default=0)
            risk = max((taken(t, m) for t in ft), default=1.0)
            if m.hp > m.max_hp * 0.4 and (risk < danger or off > (max(scores)[0] if scores else 0)):
                better.append((off - risk * 20, m))
        if danger >= 2:
            tips.append(f"Danger: {foe.species}'s {'/'.join(ft)} moves hit your {me.species} {danger:g}x.")
        if better:
            m = max(better, key=lambda t: t[0])[1]
            tips.append(f"Consider switching to {m.species} Lv{m.level} (switch tool, target {m.species}).")
    tips += _care_tips(state, me)
    # 잡기
    if "wild" in state.battle_kind:
        tips += catch_tips(state, foe)
    me_party = next((m for m in state.party if m.species_id == me.species_id and m.level == me.level), None)
    if me_party:  # 전투 중 레벨업으로 새 기술을 배울 수 있음
        tips += learn_tips(state, [me_party], soon=0)
    return tips


def taken(kind: str, mon) -> float:
    """상대 타입의 공격이 이 포켓몬에게 몇 배인지 (특성까지: 부유인 플라이곤에게 땅은 0 배)"""
    return 0.0 if (kind, getattr(mon, "ability", 0)) in IMMUNE else mult(kind, types_of(mon))


def _care_tips(state, me) -> list[str]:
    """체력과 상태 이상"""
    tips = []
    if me.max_hp and me.hp / me.max_hp < 0.3:
        heals = [n for pocket in state.bag.values() for (n, q) in pocket if n in HEAL_HP and q > 0]
        if heals:
            tips.append(f"Your HP is low ({me.hp}/{me.max_hp}): use the heal tool ({heals[0]}), or switch.")
        elif "wild" in state.battle_kind:
            tips.append(f"Your HP is low ({me.hp}/{me.max_hp}) and you have no healing items: RUN and heal at a Pokemon Center.")
    if me.status and me.status[:3] in CURES:
        have = [c for c in CURES[me.status[:3]] if bag_count(state, (c,))]
        if have:
            tips.append(f"Your {me.species} is {me.status}: {have[0]} in the BAG cures it (heal tool, {have[0]}).")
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
    from . import entry_plan
    if entry_plan.wants(state, sid):
        return 2, f"it is on your wanted team ({entry_plan.wanted_name(sid)})"
    if entry_plan.WANT:
        return 0, "not on your wanted team"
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
    if len(state.party) < 6 and new:
        return 1, f"adds a new type ({'/'.join(new)}) to your team"
    return 0, ""


def catch_tips(state, foe) -> list[str]:
    score, why = catch_value(state, foe.species_id)
    from . import entry_plan
    if len(state.party) >= 6 and not entry_plan.wants(state, foe.species_id):
        return []
    if score == 0 and entry_plan.WANT:
        return []
    if score == 0:
        # 성격별 잡기 기준(탐험가/와일드카드는 새 종류도 잡음)을 따를 수 있게 '처음 보는 종류' 인지만 알려 준다
        if why != "already in your team" and foe.species_id not in {m.species_id for m in state.party} \
                and bag_count(state, BALLS):
            return [f"NEW SPECIES: you do not have {foe.species} yet (not needed for the next gym). Catch it only "
                    "if your style says to catch new Pokemon (weaken it, then the catch tool)."]
        return []
    balls = bag_count(state, BALLS)
    if not balls:
        return [f"{foe.species} would be good to catch ({why}), but you have no Poke Balls. Buy some at a Poke Mart."]
    hp = f"{foe.hp}/{foe.max_hp}"
    return [f"CATCH THIS {foe.species}: {why}. Weaken it first (its HP {hp}; aim below half), "
            f"do not knock it out, then use the catch tool (you have {balls} balls)."]


def _mart_hint(state) -> str:
    """상점 안이면 buy, 상점 출구가 보이면 go_to 상점 (사용자 요청: 볼 사기)"""
    if state.map_name.endswith("_Mart"):
        return " You are IN a Poke Mart: use the buy tool (5)."
    mart = next((n for n in state.nearby if "_Mart" in n), None)
    if mart:
        m = re.search(r"(\w+_Mart)", mart)
        if m:
            return f" The Mart is here: go_to {m.group(1)}, then use buy."
    return ""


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
    elif lead_low_attacks(state):
        tips.append("Your strongest Pokemon has (almost) no PP left for attacking moves: go heal at a Pokemon Center "
                    "(the nurse restores PP too).")
    elif hurt or fainted:
        tips.append("Some of your Pokemon are hurt or fainted: heal for free at a Pokemon Center (red roof, talk to the nurse).")
    try:
        from .agent import Agent
        tms = [n for n, q in state.bag.get("TMs & HMs", []) if q > 0]
        lead = Agent._cut_for_lead(state) if "HM01" in tms else None
    except Exception:
        lead = None
    if lead is not None:
        tips.append(f"{lead[1].species} has only one attacking move: use the learn tool now to teach it CUT "
                    "(HM01, a second attacking move).")
    if state.story.get("pokedex"):  # 상점에서 몬스터볼은 도감을 받은 뒤부터 판다
        if not bag_count(state, BALLS) and state.money >= 400:
            tips.append(f"You have no Poke Balls (${state.money}): buy 5 or more at the next Poke Mart (200 each)."
                        + _mart_hint(state))
        elif state.map_name.endswith("_Mart") and bag_count(state, BALLS) < 5 and state.money >= 1000:
            tips.append(f"You have only {bag_count(state, BALLS)} Poke Balls and ${state.money}: use the buy tool (5) "
                        "here, then leave the Mart.")
        if not heals and state.money >= 600:
            tips.append("You have no Potions: buy a few at the next Poke Mart (300 each).")
    tips += area_catch_tips(state)
    tips += learn_tips(state, state.party)
    tips += tm_tips(state)
    try:
        plan = plan_tm(state)
    except Exception:
        plan = None
    if plan:
        tips.append(f"Move plan: teach {plan[1]} {plan[5]}. Use the learn tool (it picks the Pokemon and the move to "
                    "forget by itself).")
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
# 표에 위력 1 로 적힌 기술 중 마음대로 때릴 수 없는 것: 두 턴을 맞고 돌려주기, 맞아야 되갚기, 일격기, HP 가 바닥이어야 센 것.
# 피드백(에메랄드): 참기를 위력 50 으로 쳐서 늪짱이가 네 칸 중 하나를 내내 참기로 채웠다
NOT_ATTACKS = {"BIDE", "COUNTER", "MIRROR COAT", "GUILLOTINE", "HORN DRILL", "FISSURE", "SHEER COLD", "FLAIL", "REVERSAL", "ENDEAVOR", "PRESENT"}
HM_MOVES = {15, 19, 57, 70, 148, 249, 127, 291}  # CUT FLY SURF STRENGTH FLASH ROCK SMASH WATERFALL DIVE


def move_value(mid: int, user_types, gym=None, known: int = 0) -> float:
    """기술 하나의 대략적인 가치. 위력 x 명중 x 자속(1.5) x 다음 체육관 상대로의 상성.
    known = 이 포켓몬이 이미 아는 기술의 실제 위력 (RETURN 처럼 표에 1 로 적힌 것만 쓴다)"""
    m = MOVES.get(mid)
    if not m:
        return 0
    name, mtype, power, acc, _pp, effect = m
    if effect in FIXED_DAMAGE:
        return FIXED_DAMAGE[effect]
    if power == 0:
        return GOOD_STATUS.get(effect, 5)
    if name in NOT_ATTACKS:
        return 12
    if power == 1:  # 위력이 상황에 따라 다른 기술
        power = known if known > 1 else 50
    acc = acc or 100
    v = power * MULTI_HIT.get(name, 1) * acc / 100 * (1.5 if mtype in user_types else 1.0)
    if effect == "FALSE_SWIPE":  # 쓰러뜨리지 못한다. 피드백 20:53 (game1): 나무킹이 따라가때리기를 지우고 배웠다
        v *= 0.3
    if effect in ("RECHARGE",):  # 파괴광선류: 다음 턴 쉼
        v *= 0.6
    if effect in ("SKULL_BASH", "SOLAR_BEAM", "RAZOR_WIND", "SKY_ATTACK"):  # 모으는 턴
        v *= 0.6
    if gym:
        gm = mult(mtype, gym[2])
        v *= 1.3 if gm >= 2 else 0.8 if gm < 1 else 1.0
    return v


def _few_uses(new_mid: int, old_mid: int) -> bool:
    """새 기술이 옛 기술보다 조금만 세고 PP 는 훨씬 적은지. 피드백(3회차 game1): GIGA DRAIN (60, PP 5) 이 RAZOR LEAF
    (55, PP 25) 를 지워 이상해꽃의 풀 공격이 5번뿐이 됨 -> 이런 때는 옛 기술도 남기고 다른 칸을 지운다"""
    new, old = MOVES.get(new_mid), MOVES.get(old_mid)
    return bool(new and old) and new[4] <= 5 and old[4] >= 15 and old[2] * 1.3 >= new[2] > 0


def _forget_choice(mon, new_mid: int, gym):
    """(지울 기술 이름, 칸 번호) 또는 None(배우지 않는 게 나음).
    사용자 요청: (1) 자속(자기 타입) 공격기는 반드시 하나 남긴다. (2) 같은 타입의 더 좋은 기술이 오면 그 약한 기술을
    대신 지운다 (예: MEGA DRAIN 을 아는데 GIGA DRAIN -> MEGA DRAIN 을 지움)"""
    types = types_of(mon)
    cur = [(move_value(mv.id, types, gym, mv.power or 0), i, mv) for i, mv in enumerate(mon.moves) if mv.id not in HM_MOVES]
    if not cur:
        return None
    new = MOVES.get(new_mid)
    ntype, npow = (new[1], new[2]) if new else ("", 0)
    new_v = move_value(new_mid, types, gym)
    stab = lambda mv: bool(mv.power) and mv.type in types
    new_stab = bool(npow) and ntype in types
    # 피드백(3회차 game1): 이상해꽃이 Lv65 에 기가드레인을 지우고 솔라빔 (두 턴에 한 번) 을 배웠다. 한 턴에 비슷하게 주는 같은 타입
    # 기술이 있으면 그 기술과 다른 쓸 만한 기술은 두고, 약한 공격기 (몸통박치기 등) 자리에만 배운다
    if new and new[0] in UNSTEADY and any(mv.type == ntype and mv.name.upper() not in UNSTEADY
                                          and (mv.power or 0) >= 0.45 * npow for mv in mon.moves):
        weak = [t for t in cur if 0 < _real_power(t[2].id, mon) <= 40]
        return (min(weak, key=lambda t: t[0])[2].name, min(weak, key=lambda t: t[0])[1]) if weak else None
    # (2) 같은 자속 타입의 더 약한 공격기와 바꾼다
    if new_stab:
        same = [t for t in cur if t[2].power and t[2].type == ntype and t[0] < new_v
                and not _few_uses(new_mid, t[2].id)]
        if same:
            worst = min(same, key=lambda t: t[0])
            return worst[2].name, worst[1]
    # (1) 지워도 자속 공격기가 남는 기술만 지운다 (HM 의 SURF 같은 자속기도 남는 것으로 친다). 자속 공격기가 처음부터 없으면
    # 지킬 것도 없다: 모의(3회차 엔트리)에서 니드킹이 THRASH 를, 쥬피썬더/부스터가 DOUBLE KICK/BITE 를 거절하고 LEER 를 남겼다
    keeps = lambda t: new_stab or not any(stab(mv) for mv in mon.moves) or any(stab(mv) for k, mv in enumerate(mon.moves) if k != t[1])
    allowed = [t for t in cur if keeps(t)]
    if not allowed:
        return None
    # 같은 타입 기술이 둘이면 약한 쪽을 먼저 지운다 (다양한 타입이 상성에 유리)
    same = {}
    for v, i, mv in cur:
        same.setdefault(mv.type, []).append((v, i, mv))
    # 같은 타입의 훨씬 센 기술이 이미 있으면 쓸 일이 없다: 가보리가 박치기와 돌진이 있는데 진흙뿌리기를 지우고 몸통박치기를 남겼다
    idle = lambda t: t[2].power and any(v >= 1.5 * t[0] for v, i, mv in same[t[2].type] if i != t[1] and mv.power)
    worst = min(allowed, key=lambda t: t[0] * (0.4 if idle(t) else 1) - (8 if len(same.get(t[2].type, [])) > 1 else 0))
    if new_stab and not any(stab(mv) for mv in mon.moves):
        return worst[2].name, worst[1]           # 자속 공격기가 하나도 없으면 가치와 상관없이 배운다
    # 피드백(3회차 game4): 거북왕이 파도타기 (HM 이라 위의 비교에서 빠진다) 가 있는데 지진을 지우고 하이드로펌프 (PP 5, 명중 80) 를
    # 배웠다 -> 거의 같은 세기의 같은 타입 기술이 남아 있으면 쓸 만한 공격기를 지우지 않는다. 변화기 자리면 배운다
    if npow and _real_power(worst[2].id, mon) >= 60 and any(
            mv.power and mv.type == ntype and mv.id != worst[2].id and mv.id in MOVES
            and mv.power * MOVES[mv.id][3] >= 0.8 * npow * new[3] for mv in mon.moves):
        return None
    if new_v <= worst[0]:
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
                           "When asked 'Delete a move to make room?', use the learn tool with NONE.")
            else:
                name, slot = choice
                out.append(f"At Lv{lv} {mon.species} wants to learn {new}: when asked to delete a move, use the "
                           f"learn tool with {name} (it forgets {name}).")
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
            if mid not in HM_MOVES and not _may_teach(state, mon, name):
                continue
            types = types_of(mon)
            gain = move_value(mid, types, gym)
            forget = None
            if len(mon.moves) >= 4:
                choice = _forget_choice(mon, mid, gym)
                if choice is None and mid not in HM_MOVES:
                    continue
                if choice is None:  # HM 은 꼭 필요하니 가장 약한 기술 자리에
                    cur = [(move_value(mv.id, types, gym, mv.power or 0), i, mv) for i, mv in enumerate(mon.moves) if mv.id not in HM_MOVES]
                    if not cur:
                        continue
                    w = min(cur, key=lambda t: t[0])
                    choice = (w[2].name, w[1])
                forget = choice
                gain -= min(move_value(mv.id, types, gym, mv.power or 0) for mv in mon.moves if mv.name == choice[0])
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
        off = max((move_value(mv.id, types, gym, mv.power or 0) for mv in m.moves), default=0)
        risk = max(mult(a, types) for a in gym[3])
        hp = m.hp / m.max_hp if m.max_hp else 0
        return off / risk * (0.3 if hp < 0.5 else 1.0) + m.level
    best = max(state.party, key=score)
    if best is state.party[0]:
        return [f"Gym tip: {best.species} is your best lead against {gym[1]}; keep it first in the party."]
    slot = state.party.index(best)
    return [f"Gym tip: put {best.species} FIRST before fighting {gym[1]} (START -> POKEMON -> pick {best.species} "
            f"(slot {slot + 1}) -> SWITCH -> pick the first Pokemon)."]


# ---- 사용자 요청: 가장 효율적인 기술 배치 (지금과 앞으로). 가방의 TM 을 누구에게, 무엇을 지우고 가르칠지 ----
# 상대: 다음 체육관 (타입) 또는 사천왕 + 챔피언 (pret src/data/trainer_parties.h, 첫 도전).
# 3세대는 기술 타입으로 물리/특수가 갈린다 (pret: IS_TYPE_PHYSICAL) -> 공격/특공 능력치를 곱한다
LEAGUE_FOES = [  # (종 번호, 레벨)
    (87, 52), (91, 51), (80, 52), (124, 54), (131, 54),                  # 칸나
    (95, 51), (107, 53), (106, 53), (95, 54), (68, 56),                  # 시바
    (94, 54), (42, 54), (93, 53), (24, 56), (94, 58),                    # 국화
    (130, 56), (148, 54), (148, 54), (142, 58), (149, 60),               # 목호
]
# 챔피언 (라이벌): 우리 스타팅의 약점을 찌르는 스타팅을 고른다 -> 이상해씨면 리자몽 팀
CHAMPION_FOES = {
    "GRASS": [(18, 59), (65, 57), (112, 59), (103, 59), (130, 61), (6, 63)],
    "FIRE": [(18, 59), (65, 57), (112, 59), (130, 59), (59, 61), (3, 63)],
    "WATER": [(18, 59), (65, 57), (112, 59), (59, 59), (103, 61), (9, 63)],
}
# 에메랄드 (pret trainer_parties.h, 관장은 첫 도전). 점검 12/29: 사천왕 앞의 기술 배치를 관동의 칸나와 목호를 보고 정하고 있었다
HOENN_FOES = {
    "roxanne": ("GEODUDE", "GEODUDE", "NOSEPASS"), "brawly": ("MACHOP", "MEDITITE", "MAKUHITA"),
    "wattson": ("VOLTORB", "ELECTRIKE", "MAGNETON", "MANECTRIC"), "flannery": ("NUMEL", "SLUGMA", "CAMERUPT", "TORKOAL"),
    "norman": ("SPINDA", "VIGOROTH", "LINOONE", "SLAKING"), "winona": ("SWABLU", "TROPIUS", "PELIPPER", "SKARMORY", "ALTARIA"),
    "tate": ("CLAYDOL", "XATU", "LUNATONE", "SOLROCK"), "juan": ("LUVDISC", "WHISCASH", "SEALEO", "CRAWDAUNT", "KINGDRA"),
    "league": ("MIGHTYENA", "SHIFTRY", "CACTURNE", "CRAWDAUNT", "ABSOL",                                   # 혁진
               "DUSCLOPS", "BANETTE", "SABLEYE", "BANETTE", "DUSCLOPS",                                    # 회연
               "SEALEO", "GLALIE", "SEALEO", "GLALIE", "WALREIN",                                          # 미혜
               "SHELGON", "ALTARIA", "KINGDRA", "FLYGON", "SALAMENCE",                                     # 권수
               "WAILORD", "TENTACRUEL", "LUDICOLO", "WHISCASH", "GYARADOS", "MILOTIC"),                    # 윤진
}
PHYSICAL_TYPES = {"NORMAL", "FIGHT", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL"}
_BAD_EFFECTS = {"DREAM_EATER": 0.0, "EXPLOSION": 0.2, "RECHARGE": 0.6, "SKULL_BASH": 0.6, "SOLAR_BEAM": 0.6,
                "RAZOR_WIND": 0.6, "SKY_ATTACK": 0.6, "FOCUS_PUNCH": 0.5, "SNORE": 0.0, "FAKE_OUT": 0.2, "FALSE_SWIPE": 0.5,
                "RECOIL": 0.9, "DOUBLE_EDGE": 0.9, "FUTURE_SIGHT": 0.5}


def _defends(sid: int) -> tuple:
    """맞는 쪽으로서의 타입. 특성이 부유뿐이면 땅 기술이 안 통한다 (mult 가 아는 'LEVITATE')"""
    return tuple(SPECIES[sid][1]) + (("LEVITATE",) if ABILITIES.get(sid, (0,))[0] == ABILITY_LEVITATE else ())


def plan_foes(state) -> tuple[str, list[tuple]]:
    """(설명, [상대 타입 튜플...]) : 앞으로 싸울 상대"""
    gym = next_gym(state)
    if R.name == "emerald":
        ids = {v[0]: k for k, v in SPECIES.items()}
        key, who = (gym[0], gym[1]) if gym and gym[0] != "league" else ("league", "the Elite Four and the Champion")
        return who, [_defends(ids[n]) for n in HOENN_FOES[key]]
    if gym and gym[0] != "league":
        return gym[1], [tuple(gym[2])] * 4
    starters = {t for m in getattr(state, "party", []) or [] if m.species_id in (1, 2, 3, 4, 5, 6, 7, 8, 9)
                for t in SPECIES[m.species_id][1][:1]}
    champ = CHAMPION_FOES.get(next(iter(starters), "GRASS"), CHAMPION_FOES["GRASS"])
    foes = [_defends(sid) for sid, _ in LEAGUE_FOES + champ]
    return "the Elite Four and the Champion", foes


def _real_power(mid: int, mon) -> int:
    """기술 표의 위력. 표에 1 로만 적힌 기술 (RETURN: 친밀도, MAGNITUDE ...) 은 이 포켓몬이 알고 있으면 읽어 둔 실제 위력, 모르면 60"""
    name, _type, power = (MOVES.get(mid) or ("", "", 0))[:3]
    if name in NOT_ATTACKS:
        return 12
    if power != 1:
        return (power or 0) * MULTI_HIT.get(name, 1)       # 피드백(3회차 game4): 두두가 FURY ATTACK (15 x 3번) 을 RAGE (20) 로 바꿈
    known = next((mv.power or 0 for mv in getattr(mon, "moves", None) or [] if mv.id == mid), 0)
    return known if known > 1 else 60


def _move_power(mid: int, user) -> float:
    m = MOVES.get(mid)
    if not m:
        return 0.0
    name, mtype, power, acc, _pp, effect = m
    if effect in FIXED_DAMAGE or effect == "LEVEL_DAMAGE":
        return float(getattr(user, "level", 50)) * 0.9      # NIGHT SHADE 등: 레벨만큼 (공격력 무시)
    if not power:
        return 0.0
    return _real_power(mid, user) * (acc or 100) / 100 * _BAD_EFFECTS.get(effect, 1.0)


def _move_hit(mid: int, user, foe_types) -> float:
    m = MOVES.get(mid)
    if not m:
        return 0.0
    mtype, effect = m[1], m[5]
    base = _move_power(mid, user)
    if not base:
        return 0.0
    if effect in FIXED_DAMAGE or effect == "LEVEL_DAMAGE":
        return base if mult(mtype, foe_types) > 0 else 0.0
    stab = 1.5 if mtype in types_of(user) else 1.0
    st = getattr(user, "pstats", ()) or ()
    stat = (st[0] if mtype in PHYSICAL_TYPES else st[3]) if len(st) >= 4 else 100
    return base * stab * mult(mtype, foe_types) * stat / 100


def team_value(party, movesets, foes, core) -> float:
    """상대마다 (팀에서 가장 센 한 수) + 0.2 x (각자 가장 센 한 수의 합). 누가 누구를 견제하는지를 본다:
    이미 다른 포켓몬이 잘 때리는 상대에겐 새 기술의 가치가 작다"""
    top = max((m.level for m in party), default=1)
    total = 0.0
    for ft in foes:
        hits = []
        for i, (mon, ids) in enumerate(zip(party, movesets)):
            w = (1.0 if i in core else 0.3) * (1.0 if getattr(mon, "pstats", ()) else mon.level / max(top, 1))
            hits.append(max([_move_hit(mid, mon, ft) for mid in ids] + [0.0]) * w)
        total += max(hits + [0.0]) + 0.2 * sum(hits)
    return total


def _may_teach(state, mon, tm: str) -> bool:
    from . import entry_plan
    return entry_plan.may_teach(state, mon, tm)


def plan_tm(state, banned=(), spend=False):
    """가방 TM 중 팀을 가장 강하게 만드는 (gain, TM 이름, 기술 번호, 파티 칸, 지울 칸 또는 None, 설명) 또는 None.
    TM 은 한 번 쓰면 없어지니 핵심 멤버 (레벨 상위 4) 를 우선한다. HM 기술은 지우지 않는다.
    자속 공격기를 하나도 안 남기는 배치는 하지 않는다 (사용자 규칙).
    spend: 사천왕만 남았으면 팀 점수가 조금만 올라도 한눈에 나은 TM 은 쓴다"""
    party = list(getattr(state, "party", []) or [])
    if not party:
        return None
    tms = [n for n, q in (getattr(state, "bag", {}) or {}).get("TMs & HMs", []) if q > 0 and n.startswith("TM")]
    if not tms:
        return None
    who, foes = plan_foes(state)
    last = spend and (next_gym(state) or ("league",))[0] == "league"
    core = {i for i, _ in sorted(enumerate(party), key=lambda im: -im[1].level)[:4]}
    sets = [[mv.id for mv in m.moves] for m in party]
    base = team_value(party, sets, foes, core)
    name_to_item = {v: k for k, v in ITEM_NAMES.items() if k in TM_MOVE}
    best = None
    for tm in tms:
        item = name_to_item.get(tm)
        mid = TM_MOVE.get(item)
        if not mid or mid not in MOVES or (tm, mid) in banned or not _move_power(mid, party[0]):
            continue
        for i, mon in enumerate(party):
            if (item not in TM_LEARN.get(mon.species_id, []) or any(mv.id == mid for mv in mon.moves)
                    or not _may_teach(state, mon, tm)):
                continue
            ids = sets[i]
            types = types_of(mon)
            stab = lambda ms: any(MOVES.get(x, ("", "", 0))[2] and MOVES[x][1] in types for x in ms)
            options = [(None, ids + [mid])] if len(ids) < 4 else [
                (k, ids[:k] + [mid] + ids[k + 1:]) for k in range(len(ids)) if ids[k] not in HM_MOVES]
            for drop, new_ids in options:
                if stab(ids) and not stab(new_ids):
                    continue
                trial = sets[:i] + [new_ids] + sets[i + 1:]
                gain = team_value(party, trial, foes, core) - base
                if gain <= 5.0 or gain <= base * 0.05 and not (last and _clear_upgrade(mon, mid, ids, drop)):
                    continue
                # 피드백(game3): DIG 이 WARTORTLE 의 WATER PULSE 를 지움 (WATER GUN, RAPID SPIN 은 남음). 다음 관장
                # (전기) 상대로는 DIG 이 가장 세서 어느 칸을 지워도 gain 이 같았고 첫 칸이 뽑혔다 -> 같으면 약한 기술을 지운다
                weak = _drop_value(mon, ids[drop], ids + [mid]) if drop is not None else -1.0
                if (best is None or gain > best[0] + 0.5
                        or (abs(gain - best[0]) <= 0.5 and best[3] == i and weak < best[6])):
                    lost = MOVES[ids[drop]][0] if drop is not None else ""
                    why = (f"{MOVES[mid][0]} for {mon.species} (vs {who}"
                           + (f", replaces {lost})" if lost else ")"))
                    best = (gain, tm, mid, i, drop, why, weak)
    return best[:6] if best else None


def cover_tm_plan(state, banned=()):
    """에메랄드: 종길의 TM42 FACADE (노말 70) 를, 자속이 안 통하는 상대에게 쓸 기술이 가장 약한 키우는 포켓몬에게.
    피드백 15:59 (game3): 썬더볼트 Lv27 이 로젤리아 (풀) 에게 QUICK ATTACK (40) 만 쓰다 졌고 TM42 는 가방에 있었다. plan_tm 은 다음 관장
    (은송, 비행) 만 보니 전기 기술이 있는 썬더볼트에게는 이득이 0 이었다"""
    from . import entry_plan
    tm, mid = "TM42", 263
    if R.name != "emerald" or (tm, mid) in banned or not any(
            n == tm and q > 0 for n, q in (getattr(state, "bag", {}) or {}).get("TMs & HMs", [])):
        return None
    best = None
    for i, mon in enumerate(state.party):
        if entry_plan.line_of(mon.species_id) not in entry_plan.WANT or any(mv.id == mid for mv in mon.moves):
            continue
        types = types_of(mon)
        other = max((_real_power(mv.id, mon) for mv in mon.moves if mv.power and mv.type not in types), default=0)
        ids = [mv.id for mv in mon.moves]
        weak = [(_real_power(x, mon), k) for k, x in enumerate(ids) if MOVES[x][1] == "NORMAL" and x not in HM_MOVES and _real_power(x, mon) < 70
                and MOVES[x][0] not in SLEEP_MOVES]
        if 70 - other < 20 or len(ids) >= 4 and not weak:
            continue
        drop = min(weak)[1] if len(ids) >= 4 else None
        if best is None or 70 - other > best[0]:
            best = (70 - other, tm, mid, i, drop, f"FACADE for {mon.species} (its strongest move against foes that resist its own type)")
    return best


def _clear_upgrade(mon, mid, ids, drop) -> bool:
    """사천왕만 남았을 때: 지우는 기술보다 한눈에 나은 TM 인지. 피드백(3회차 game2/3/4): 비주기의 TM26 EARTHQUAKE 로 DIG 을
    바꾸면 좋은데 팀 점수가 5% 까지는 안 올라서 끝까지 가방에 있었다. 뒤에 쓸 데가 없으니 아끼지 않는다"""
    name, mtype, _power, _acc, pp = MOVES[mid][:5]
    if name in UNSTEADY or pp < 10:
        return False
    if drop is None:
        return True
    value = _real_power(mid, mon) * (1.5 if mtype in types_of(mon) else 1.0)
    return MOVES[ids[drop]][0] not in SLEEP_MOVES and value >= 1.5 * _drop_value(mon, ids[drop], ids + [mid])


def _drop_value(mon, mid, kept=()) -> float:
    """지울 후보 기술의 값어치: 위력 x 자속(1.5). 같은 타입의 더 센 기술이 (새 기술 포함) 있으면 거의 0 (겹침).
    상태기 (수면가루 등) 는 30 으로 쳐서, 겹치는 약한 공격기보다는 남긴다"""
    mtype, power = MOVES.get(mid, ("", "", 0))[1], _real_power(mid, mon)
    if not power:                                # 피드백(game4): RETURN 을 표의 위력 1 로 보고 DIG 자리에 지움
        return 30.0
    value = power * (1.5 if mtype in types_of(mon) else 1.0)
    if any(x != mid and MOVES.get(x, ("", "", 0))[1] == mtype and _real_power(x, mon) > power
           and not _few_uses(x, mid) and MOVES[x][0] not in UNSTEADY for x in kept):     # OVERHEAT 이 있어도 불대문자는 남긴다
        value *= 0.1
    return value


SLEEP_MOVES = frozenset(("SLEEP POWDER", "SPORE", "HYPNOSIS", "SING", "LOVELY KISS"))
# 사천왕 연속전에서 못 미더운 기술: 쉬는 턴, 약해짐, 위력을 알 수 없음
UNSTEADY = frozenset(("HYPER BEAM", "SOLAR BEAM", "SOLARBEAM", "FOCUS PUNCH", "OVERHEAT", "FRUSTRATION", "HIDDEN POWER",
                      "DREAM EATER", "SKULL BASH", "SNORE"))


def spare_tm_plan(state, banned=()):
    """피드백(game4, 목호): ZAPDOS 의 공격기가 THUNDER 10번 + DRILL PECK 20번뿐이라 망나뇽 앞에서 PP 가 0. 나머지 두 칸은
    DETECT/THUNDER WAVE. 사천왕 앞에서는 레벨 상위 두 마리의 공격기가 3개 미만이면 변화기 자리에 가방의 공격 TM 을 가르쳐
    쓸 수 있는 횟수를 늘린다 (재우는 기술과 HM 은 남김). PP 까지 넣은 모의전: SHOCK WAVE 를 더하면 목호까지 이기는 비율이
    game1 22 -> 84%, game4 2 -> 32%. plan_tm 은 가장 센 한 수만 재서 이런 TM 을 안 고른다"""
    gym = next_gym(state)
    if gym and gym[0] != "league":
        return None
    party = list(getattr(state, "party", []) or [])
    tms = [n for n, q in (getattr(state, "bag", {}) or {}).get("TMs & HMs", []) if q > 0 and n.startswith("TM")]
    _who, foes = plan_foes(state)
    item_of = {v: k for k, v in ITEM_NAMES.items() if k in TM_MOVE}
    for i, mon in sorted(enumerate(party), key=lambda im: -im[1].level)[:2]:
        if sum(1 for mv in mon.moves if (mv.power or 0) >= 40) >= 3:
            continue
        idle = [k for k, mv in enumerate(mon.moves)
                if not mv.power and mv.id not in HM_MOVES and mv.name.upper() not in SLEEP_MOVES]
        if len(mon.moves) >= 4 and not idle:
            continue
        found = []
        for tm in tms:
            item = item_of.get(tm)
            mid = TM_MOVE.get(item)
            if (mid not in MOVES or (tm, mid) in banned or item not in TM_LEARN.get(mon.species_id, [])
                    or any(mv.id == mid for mv in mon.moves) or MOVES[mid][0] in UNSTEADY or MOVES[mid][4] < 10
                    or not _may_teach(state, mon, tm)):
                continue
            if MOVES[mid][2] and _real_power(mid, mon) >= 60:
                found.append((sum(_move_hit(mid, mon, ft) for ft in foes), tm, mid))
        if found:
            _v, tm, mid = max(found)
            drop = idle[-1] if len(mon.moves) >= 4 else None
            lost = f", replaces {mon.moves[drop].name}" if drop is not None else ""
            return 50.0, tm, mid, i, drop, f"{MOVES[mid][0]} for {mon.species} (more attacks for the Elite Four{lost})"
    return None


def stab_tm_plan(state, banned=()):
    """사용자(2회차): 썬더/라프라스만이 아니라 모든 포켓몬이 자기 타입 공격기를 갖게. 레벨 높은 순으로, 자기 타입
    (두 타입이면 첫 타입부터 각각) 의 데미지 기술이 없으면 가방의 그 타입 TM (pret tmhm_learnsets.h 로 배울 수 있는 것)
    중 가장 센 것을 가르친다. 예: 리자몽(불꽃/비행) 이 날개치기뿐이면 화염방사.
    plan_tm 과 같은 (gain, TM 이름, 기술 번호, 파티 칸, 지울 칸 또는 None, 설명) 또는 None"""
    party = list(getattr(state, "party", []) or [])
    tms = [n for n, q in (getattr(state, "bag", {}) or {}).get("TMs & HMs", []) if q > 0 and n.startswith("TM")]
    if not party or not tms:
        return None
    name_to_item = {v: k for k, v in ITEM_NAMES.items() if k in TM_MOVE}
    for i, mon in sorted(enumerate(party), key=lambda im: -im[1].level):
        types = [t[:6] for t in types_of(mon)]       # 'ELECTRIC' / 'ELECTR' 둘 다
        have = {(mv.type or "")[:6] for mv in mon.moves if mv.power}
        for want in [t for t in types if t not in have]:
            best = None
            for tm in tms:
                item = name_to_item.get(tm)
                mid = TM_MOVE.get(item)
                if (not mid or mid not in MOVES or (tm, mid) in banned or item not in TM_LEARN.get(mon.species_id, [])
                        or not _may_teach(state, mon, tm)):
                    continue
                name, mtype, power = MOVES[mid][0], MOVES[mid][1], MOVES[mid][2]
                if power and mtype[:6] == want and not any(mv.id == mid for mv in mon.moves):
                    if best is None or power > best[0]:
                        best = (power, tm, mid, name)
            if not best:
                continue
            drop = None
            if len(mon.moves) >= 4:
                # 지울 기술: HM 도, 이미 있는 자기 타입 공격기도 아닌 것 중 위력이 가장 낮은 것 (변화기 먼저)
                cands = [(mv.power or 0, k) for k, mv in enumerate(mon.moves)
                         if mv.id not in HM_MOVES
                         # 니드킹의 POISON STING (15) 같은 것은 자기 타입이어도 지킬 값어치가 없다
                         and not ((mv.power or 0) >= 40 and (mv.type or "")[:6] in types)]
                if not cands:
                    continue
                drop = min(cands)[1]
            lost = f", replaces {mon.moves[drop].name}" if drop is not None else ""
            return (100.0, best[1], best[2], i, drop,
                    f"{best[3]} for {mon.species} (it had no {want} attack of its own{lost})")
    return None
