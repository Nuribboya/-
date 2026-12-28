"""에메랄드의 이야기 순서. 단계마다 '끝났는지' (이벤트 플래그) 와 '어느 맵으로' 만 적고, 가는 길은 world.route 가 계산한다.

플래그 번호와 어디서 켜지는지는 pret/pokeemerald include/constants/flags.h, vars.h 와 data/maps/*/scripts.inc 에서 확인했다.
상대 레벨은 src/data/trainer_parties.h.
"""

from __future__ import annotations

from typing import Callable, NamedTuple

from . import entry_plan, world

BADGE_NAMES = ["Stone", "Knuckle", "Dynamo", "Heat", "Balance", "Feather", "Mind", "Rain"]
STORY_FLAGS = {
    "starter": 0x860, "pokedex": 0x861, "rival103": 0x082, "goods_found": 0x08F, "goods_back": 0x090, "pokenav": 0x0BC, "letter": 0x0BD,
    "shipyard": 0x094, "goods_given": 0x095, "hm_cut": 0x089, "hm_smash": 0x06B, "hm_strength": 0x06A, "hm_surf": 0x07A, "hm_fly": 0x06E,
    "hm_dive": 0x07B, "hm_waterfall": 0x138, "meteor": 0x0CF, "chimney": 0x08B, "goggles": 0x0DD, "castform": 0x097, "scope": 0x11D,
    "orb": 0x0D4, "groudon": 0x06F, "harbor": 0x061, "submarine": 0x070, "space": 0x075, "kyogre": 0x081,
    "e4_sidney": 0x4FB, "e4_phoebe": 0x4FC, "e4_glacia": 0x4FD, "e4_drake": 0x4FE,
    # SYSTEM_FLAGS 0x860 + 0xF~: 가 본 마을 = 공중날기로 갈 수 있는 곳
    **{f"map_{town}": 0x86F + i for i, town in enumerate((
        "LittlerootTown", "OldaleTown", "DewfordTown", "LavaridgeTown", "FallarborTown", "VerdanturfTown", "PacifidlogTown", "PetalburgCity",
        "SlateportCity", "MauvilleCity", "RustboroCity", "FortreeCity", "LilycoveCity", "MossdeepCity", "SootopolisCity", "EverGrandeCity"))},
}
# 플래그가 아니라 숫자로 남는 것 (vars.h)
VARS = {"petalburg_gym": 0x4085, "sootopolis": 0x405E, "elite4": 0x409C}


def read(mem, st, sb1: int) -> None:
    """VARS 를 st.story 에 적는다"""
    if not st.in_intro:
        for name, var in VARS.items():
            st.story[name] = mem.var(sb1, var)


class Stage(NamedTuple):
    key: str
    title: str
    done: Callable
    at: tuple            # 가야 하는 맵 (여러 개면 순서대로 가까운 것)
    here: str            # 그 맵에 도착하면 할 일
    level: int = 0       # 이 단계 상대의 최고 레벨


def _f(name: str) -> Callable:
    return lambda st: bool(st.story.get(name))


def _v(name: str, n: int) -> Callable:
    return lambda st: int(st.story.get(name) or 0) >= n


def _badge(name: str) -> Callable:
    return lambda st: name in st.badges


STAGES: list[Stage] = [
    Stage("starter", "Get your first Pokemon", lambda st: _f("starter")(st) or bool(st.party), ("Route101",),
          "Professor Birch is in trouble: go_to his bag on the ground, press A and choose your first Pokemon, then win the battle."),
    Stage("rival103", "Beat your rival on Route 103", _f("rival103"), ("Route103",), "go_to your rival and press A to battle.", 5),
    Stage("pokedex", "Get the Pokedex", _f("pokedex"), ("LittlerootTown_ProfessorBirchsLab",), "go_to Professor Birch and press A."),
    Stage("dad", "Meet your father in Petalburg City", _v("petalburg_gym", 2), ("PetalburgCity_Gym",),
          "go_to Norman, your father, and press A. Then help Wally catch a Pokemon."),
    Stage("roxanne", "Beat Roxanne (Rustboro City)", _badge("Stone"), ("RustboroCity_Gym",),
          "go_to Roxanne and press A. She uses Rock types: Water, Grass and Fighting moves are strong.", 15),
    Stage("cut", "Get HM01 Cut", _f("hm_cut"), ("RustboroCity_CuttersHouse",), "go_to the man in this house and press A to get HM01 CUT."),
    Stage("goods", "Take the Devon Goods back", _f("goods_found"), ("RusturfTunnel",),
          "go to the end of the tunnel and beat the Team Aqua grunt.", 11),
    Stage("goods_back", "Return the Devon Goods", _f("goods_back"), ("RustboroCity",), "go_to the Devon employee near the DEVON building and press A."),
    Stage("pokenav", "Meet the president of Devon", _f("pokenav"), ("RustboroCity_DevonCorp_3F",), "go_to Mr. Stone, the president, and press A."),
    Stage("letter", "Bring the letter to Steven", _f("letter"), ("GraniteCave_StevensRoom",), "go_to Steven and press A."),
    Stage("brawly", "Beat Brawly (Dewford Town)", _badge("Knuckle"), ("DewfordTown_Gym",),
          "go_to Brawly and press A. He uses Fighting types: Flying and Psychic moves are strong.", 19),
    Stage("shipyard", "Bring the Devon Goods to the shipyard", _f("shipyard"), ("SlateportCity_SternsShipyard_1F",), "go_to Dock and press A."),
    Stage("goods_given", "Give the goods to Captain Stern", _f("goods_given"), ("SlateportCity_OceanicMuseum_2F",),
          "go_to Captain Stern and press A, then beat the two Team Aqua grunts.", 15),
    Stage("wattson", "Beat Wattson (Mauville City)", _badge("Dynamo"), ("MauvilleCity_Gym",),
          "press the floor switches to turn off the electric gates, then go_to Wattson and press A. He uses Electric types: Ground moves are strong.", 24),
    Stage("smash", "Get HM06 Rock Smash", _f("hm_smash"), ("MauvilleCity_House1",), "go_to the man in this house and press A to get HM06 ROCK SMASH."),
    Stage("meteor", "Follow Team Magma to Meteor Falls", _f("meteor"), ("MeteorFalls_1F_1R",), "walk toward the bridge and watch the scene."),
    Stage("chimney", "Stop Team Magma on Mt. Chimney", _f("chimney"), ("MtChimney",), "go_to Maxie and press A to battle.", 25),
    Stage("flannery", "Beat Flannery (Lavaridge Town)", _badge("Heat"), ("LavaridgeTown_Gym_1F",),
          "find the way through the hot springs to Flannery. She uses Fire types: Water, Ground and Rock moves are strong.", 29),
    Stage("norman", "Beat your father Norman (Petalburg City)", _badge("Balance"), ("PetalburgCity_Gym",),
          "choose doors to reach Norman. He uses Normal types: Fighting moves are strong.", 31),
    Stage("surf", "Get HM03 Surf", _f("hm_surf"), ("PetalburgCity_WallysHouse",), "go_to Wally's father and press A to get HM03 SURF."),
    Stage("strength", "Get HM04 Strength", _f("hm_strength"), ("RusturfTunnel",),
          "break the rocks between the two people with ROCK SMASH and talk to the man to get HM04 STRENGTH."),
    Stage("weather", "Free the Weather Institute", _f("castform"), ("Route119_WeatherInstitute_2F",),
          "beat Team Aqua and Shelly, then talk to the scientist.", 28),
    Stage("fly", "Get HM02 Fly from your rival (Route 119)", _f("hm_fly"), ("Route119",),
          "walk north over the bridge past the Weather Institute: your rival battles you and gives HM02 FLY.", 31),
    Stage("scope", "Get the Devon Scope from Steven (Route 120)", _f("scope"), ("Route120",),
          "go_to Steven on the bridge and press A, then battle the hidden Kecleon.", 30),
    Stage("winona", "Beat Winona (Fortree City)", _badge("Feather"), ("FortreeCity_Gym",),
          "turn the gates to reach Winona. She uses Flying types: Electric, Ice and Rock moves are strong.", 33),
    Stage("orb", "Climb Mt. Pyre", _f("orb"), ("MtPyre_Summit",), "beat the Team Aqua grunts, then talk to the old couple.", 32),
    Stage("groudon", "Stop Maxie in the Magma Hideout", _f("groudon"), ("MagmaHideout_4F",), "go_to Maxie and beat him.", 39),
    Stage("harbor", "Meet Captain Stern in Slateport Harbor", _f("harbor"), ("SlateportCity_Harbor",),
          "go in from the city after the interview scene in front of the harbor and watch Team Aqua steal the submarine."),
    Stage("submarine", "Chase Team Aqua (Aqua Hideout, Lilycove City)", _f("submarine"), ("AquaHideout_B2F",), "beat Matt near the submarine.", 34),
    Stage("tate", "Beat Tate and Liza (Mossdeep City)", _badge("Mind"), ("MossdeepCity_Gym",),
          "ride the arrow panels to Tate and Liza. It is a double battle against Psychic types: Water, Dark, Ghost and Grass moves are strong.", 42),
    Stage("space", "Defend the Space Center", _f("space"), ("MossdeepCity_SpaceCenter_2F",), "beat Team Magma together with Steven.", 44),
    Stage("dive", "Get HM08 Dive from Steven", _f("hm_dive"), ("MossdeepCity_StevensHouse",), "go_to Steven and press A to get HM08 DIVE."),
    Stage("kyogre", "Stop Archie in the Seafloor Cavern", _f("kyogre"), ("SeafloorCavern_Room9",), "go_to Archie and beat him.", 43),
    Stage("origin", "Find Wallace in the Cave of Origin", _v("sootopolis", 3), ("CaveOfOrigin_B1F",), "go_to Wallace, press A and answer SKY PILLAR."),
    Stage("rayquaza", "Wake Rayquaza at the top of the Sky Pillar", _v("sootopolis", 5), ("SkyPillar_Top",), "walk up to Rayquaza."),
    Stage("waterfall", "Get HM07 Waterfall from Wallace (Sootopolis City)", _f("hm_waterfall"), ("SootopolisCity",), "go_to Wallace and press A."),
    Stage("juan", "Beat Juan (Sootopolis City)", _badge("Rain"), ("SootopolisCity_Gym_1F",),
          "step on every ice tile once to open the stairs, then go_to Juan. He uses Water types: Electric and Grass moves are strong.", 46),
    Stage("league", "Beat the Elite Four and Champion Wallace", lambda st: bool(getattr(st, "game_clear", False)),
          ("EverGrandeCity_ChampionsRoom",), "go_to Wallace and press A for the last battle.", 58),
]

# 비전머신: 기술 번호와 밖에서 쓸 때 필요한 배지 (pret party_menu.c / field_effect scripts)
HM = {"cut": (15, "Stone"), "smash": (249, "Dynamo"), "strength": (70, "Heat"), "surf": (57, "Balance"), "dive": (291, "Mind"),
      "waterfall": (127, "Rain")}


def caps(st) -> list[str]:
    known = {mv.id for m in st.party for mv in m.moves}
    return [c for c, (move, badge) in HM.items() if move in known and badge in st.badges]


def current(st) -> tuple[int, Stage | None]:
    """아직 안 끝난 첫 단계. 다 끝났으면 (len, None)"""
    return next(((i, s) for i, s in enumerate(STAGES) if not s.done(st)), (len(STAGES), None))


_HAND = ("dive", "emerge", "ride", "hole")          # Nearby 목록의 출구가 아닌 것


def _open_exits(st) -> dict | None:
    """지금 걸어서 닿는 출구들. 하나도 안 보이면 (사람이 막았거나 목록을 못 읽음) None = 모두 가능하다고 본다"""
    from .guide import _edge_open, _exit_open
    exits = world.world().get(st.map_name, ([], {}))[0]
    names = {"UP": "NORTH", "DOWN": "SOUTH", "LEFT": "WEST", "RIGHT": "EAST"}
    out = {(e.x, e.y): 0 for e in exits if not e.how.startswith(("edge", *_HAND)) and _exit_open(st, e.x, e.y)
           or e.how.startswith("edge") and _edge_open(st, names[e.how[5:]])}
    if not out:
        return None
    return {**out, **{(e.x, e.y): 0 for e in exits if e.how.startswith(_HAND)}}


def way(st, goals) -> str:
    """목표 맵으로 가는 다음 한 걸음. 기술이 없어서 못 가면 무엇이 필요한지"""
    have, seen = caps(st), _open_exits(st)
    for exits in (seen, None) if seen is not None else (None,):
        r = world.route(st.map_name, goals, have, exits)
        if r:
            return world.line(r[0]) + (f" (on the way to {r[-1].to})" if len(r) > 1 else "")
    if world.route(st.map_name, goals, world.CAPS):
        need = next((c for c in HM if c not in have and world.route(st.map_name, goals, [*have, c])), "")
        return f"the way to {next(iter(goals))} needs {need.upper() or 'more HM moves'}: teach it with the learn tool first."
    return ""


def now_line(stage: Stage, st) -> str:
    from .guide import _hurt
    here = st.map_name
    if _hurt(st):
        if here.endswith("_PokemonCenter_1F"):
            return "your team is hurt: go_to Nurse, press A and heal."
        centers = {m for m in world.world() if m.endswith("_PokemonCenter_1F")}
        if back := way(st, centers):
            return "your team is hurt, heal first: " + back
    if stage.key == "starter" and here in stage.at:
        from .entry_emerald import STARTER_KEYS
        from .guide import STARTER
        if keys := STARTER_KEYS.get(STARTER):
            return f"go_to Professor Birch's bag on the ground and press A. Take {STARTER}: {keys}, then YES. Then win the battle."
    if entry_plan.hunting(st) and stage.key in entry_plan.SPOTS[here][1]:
        # 실제로 줄을 걷는 것은 agent_caves._hunt_job: go_to 를 부르면 먼저 풀숲을 돈다
        return f"{entry_plan.hunt_note(st)}. Use go_to {way(st, set(stage.at)).partition('go_to ')[2] or 'the next exit'}"
    if here in stage.at:
        return stage.here
    return way(st, set(stage.at))


def goal_text(st) -> str:
    if getattr(st, "in_intro", False):
        return ""
    i, stage = current(st)
    if stage is None:
        return "The game is finished (you are the Champion)."
    from .guide import BATTLE_NOW
    now = BATTLE_NOW if st.in_battle else f"RIGHT NOW ({st.map_name}): {n}" if (n := now_line(stage, st)) else ""
    lines = [f"Step {i + 1}/{len(STAGES)}: {stage.title}", *([now] if now else []), f"At {stage.at[-1]}: {stage.here}"]
    if stage.level and st.party:
        best = max(m.level for m in st.party)
        lines.append(f"Train before this fight: {entry_plan.low_text(st, stage.key)}." if entry_plan.low(st, stage.key) else f"Your strongest Pokemon is Lv{best}, but this needs about Lv{stage.level + 1}. Train first in tall grass near a Pokemon "
                     "Center." if best < stage.level - 2 else f"Level check: your strongest is Lv{best}, the strongest enemy here is about Lv{stage.level}.")
    return "\n".join(lines)
