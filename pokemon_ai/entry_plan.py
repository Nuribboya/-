"""스타팅별 추천 엔트리 (사용자: '3회차에 추천 엔트리 넣기').

공략 사이트 (Game8 등) 의 추천을 파이어레드에서 통신교환 없이 구할 수 있는 것으로 맞춘 목록이다. 스타팅을 받기 전부터
지켜본 판에서만 켜진다 (begin): 이미 진행 중인 판은 전과 똑같이 한다. AI 하나가 프로세스 하나라 guide.STARTER 처럼
모듈 전역으로 둔다. 좌표와 길은 pret map.json + map.bin 의 BFS 로 확인했다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .rom import R

NIDORAN, SNORLAX, LAPRAS, PARAS, DODUO, PIKACHU = 32, 143, 131, 46, 84, 25
MANKEY, DIGLETT, DROWZEE, GROWLITHE, FLAREON, JOLTEON = 56, 50, 96, 58, 136, 135
# 계열 -> 같은 계열로 치는 번호들. 이브이는 판마다 다르게 진화시켜서 진화한 쪽 번호로 부른다
LINES = {1: (1, 2, 3), 4: (4, 5, 6), 7: (7, 8, 9), NIDORAN: (32, 33, 34), SNORLAX: (143,), LAPRAS: (131,),
         FLAREON: (133, 136), JOLTEON: (133, 135), PARAS: (46, 47), DODUO: (84, 85), PIKACHU: (25, 26),
         MANKEY: (56, 57), DIGLETT: (50, 51), DROWZEE: (96, 97), GROWLITHE: (58, 59)}
NAMES = {1: "VENUSAUR", 4: "CHARIZARD", 7: "BLASTOISE", NIDORAN: "NIDOKING", SNORLAX: "SNORLAX", LAPRAS: "LAPRAS",
         FLAREON: "FLAREON", JOLTEON: "JOLTEON", PARAS: "PARASECT", DODUO: "DODRIO", PIKACHU: "RAICHU",
         MANKEY: "PRIMEAPE", DIGLETT: "DUGTRIO", DROWZEE: "HYPNO", GROWLITHE: "ARCANINE"}
# 사용자: '게임1~3 은 스타팅별로 다 다른 엔트리로 5마리, 게임4 는 가장 추천하는 포켓몬으로 4마리'. 게임1~3 은 한 마리도 겹치지
# 않는다. 사천왕 모의전에서 고른 것: 5마리는 스타팅 말고 12종을 셋으로 나눈 것 가운데, 4마리는 모든 조합 가운데 가장 멀리 간 것.
# 비전머신 담당 (풀베기/파도타기/괴력) 이 팀마다 안에 있다. 첫 번호 = 스타팅
PLANS = {1: (1, NIDORAN, PIKACHU, FLAREON, MANKEY),
         2: (4, LAPRAS, JOLTEON, DIGLETT, DROWZEE),
         3: (7, SNORLAX, PARAS, DODUO, GROWLITHE),
         4: (7, SNORLAX, DODUO, DIGLETT)}
# 사용자 (4회차부터): '3마리 집중으로 만들어줘'. 3회차에서 스타팅은 Lv40 -> 53 인데 나머지는 28 -> 30 으로 멈췄고, 모은 경험치를
# 똑같이 나눠도 다섯 마리면 Lv37 쯤이다. 사천왕 모의전 (같은 경험치): 3마리 평균 2.5방, 4마리 2.4방, 5마리 1.7방. 셋씩 짠 225 팀에서
# 멀리 가고 경험치를 일찍 나눠 받게 초반부터 구할 수 있는 쪽. 게임1~3 은 겹치지 않는다. 파도타기를 배울 포켓몬이 없는 게임1 은
# 실프의 라프라스가 태워 준다
SMALL = {1: (1, GROWLITHE, MANKEY),
         2: (4, NIDORAN, JOLTEON),
         3: (7, DODUO, DIGLETT),
         4: (7, NIDORAN, SNORLAX)}
# 관장에게 가기 전에 셋 모두 넘길 레벨 (단계 이름 -> 레벨). 3회차가 그때까지 모은 경험치를 셋으로 나눈 만큼이라 무리한 훈련이 아니다
FLOORS = {"surge": 20, "erika": 26, "koga": 33}
EXP_SHARE = 182                                    # 도구 번호 (두 게임이 같다)
AVOID: dict = {}
BEHIND: dict = {}
REAR: dict = {}
SEATS: dict = {}                                   # 에메랄드의 2:2 관장
LEAGUE_PLAN: dict = {}                             # (팀, 방) -> 사천왕전에서 앞에 설 포켓몬과 올릴 능력 (에메랄드)
DRILL, DRILL_MAX = "Route7", 25       # 민화 전: 7번도로 풀숲 (Lv17~22) 을 이만큼까지만 돈다
MARK = "entry_plan.on"                # 내용이 'small' 이면 SMALL, 아니면 PLANS (3회차에 시작한 판)
HUNTS_FILE = "hunts.json"
# 풀숲에서 기다리는 곳: 맵 -> (계열들, 단계들, 걸을 줄, 이만큼 돌아도 없으면 그만둠). pret wild_encounters: 피카츄 5%,
# 니드런♂ 14%, 망키 10%, 디그다 95%, 슬리프 25%, 가디 10%, 두두 35%. 줄은 pret map.bin 의 풀숲/동굴 바닥 (들어온 쪽에서 가까운 곳)
SPOTS = {"ViridianForest": ((PIKACHU,), ("brock",), [(x, 56) for x in range(31, 42)], 60),
         "Route3": ((NIDORAN, MANKEY), ("misty",), [(x, 13) for x in range(34, 46)], 50),
         "Route11": ((DROWZEE,), ("surge", "erika"), [(x, 13) for x in range(18, 31)], 40),
         # 피드백(3회차 game4): 볼이 안 나가던 때 20번을 다 써 버렸다 -> 40번, 그리고 마티스를 이긴 뒤에도 떠나기 전에 찾는다
         "DiglettsCave_B1F": ((DIGLETT,), ("surge", "erika", "koga"), [(x, 70) for x in range(74, 80)], 40),
         "Route7": ((GROWLITHE,), ("erika", "hideout", "tower"), [(x, 4) for x in range(11, 19)], 50),
         "Route16": ((DODUO,), ("hideout", "tower"), [(x, 6) for x in range(33, 42)], 40),
         # 사용자 ('피카츄 다시 찾기'): 상록숲에서 못 잡았으면 파도타기를 얻은 뒤 무인발전소에서 (25%, Lv22~26). 입구 바로 안쪽 줄
         "PowerPlant": ((PIKACHU,), ("zapdos",), [(x, 37) for x in range(1, 10)], 30)}
CAVE = "DiglettsCave_"
STORE = "CeladonCity_DepartmentStore_"
MANSION = "CeladonCity_Condominiums_"
STONE_PRICE = 2100

EVOLVES_AT: dict = {}
FLOORS_FOR: dict = {}      # (단계, 계열) 이나 (단계, 계열, 팀 번호) -> 그 포켓몬만 다른 기준
FLOORS_WITH_POTIONS: dict = {}
DRILLS: dict = {}          # 단계 -> (맵, 걸을 줄, 횟수)
SUPPORT: dict = {}         # (스타팅 계열, 배지) -> (그 배지를 딸 때까지만 함께 키울 도우미 계열, 이 이야기 뒤부터)
SUPPORT_NOW: tuple = ()    # 지금 함께 키우는 도우미 (supporting 이 채운다)
LEAGUE_FLOORS: dict = {}   # 팀 번호 -> 사천왕에게 가기 전 레벨 (에메랄드)
HELPERS: dict = {}         # 계열 -> 맡을 비전기술. 잡기만 하고 키우지 않는다 (에메랄드)
FLYER: dict = {}           # 팀 번호 -> 공중날기만 맡길 계열 (에메랄드)
NEW_GAME = ("PalletTown",)
ONE_BUMP: set = set()
RETRY_ONCE: set = set()
if R.name == "emerald":
    from .entry_emerald import AVOID, DRILLS, EVOLVES_AT, FLOORS, FLOORS_FOR, FLYER, HELPERS, LEAGUE_PLAN, LINES, NAMES, NEW_GAME, PLANS, SEATS, SPOTS, SUPPORT  # noqa: F811
    from .entry_emerald import TM_FOR as _TM_HOENN
    from .entry_emerald import BEHIND, FLOORS_WITH_POTIONS, LEAGUE_FLOORS, GYM_TMS, ONE_BUMP, RAISERS, REAR, RETRY_ONCE, TM_PLAN, TM_PLAN_FROM
    SMALL, DRILL = PLANS, ""

WANT: tuple = ()           # 이 판이 모을 계열 (비어 있으면 꺼짐)
BOXED: set = set()         # PC 박스에 있는 포켓몬 번호 (agent 가 채운다)
HUNTS: dict = {}          # 맵 -> 풀숲을 돈 횟수


def small() -> bool:
    return WANT in SMALL.values()


def team_no() -> int:
    """몇 번째 3마리 팀인지 (아니면 0)"""
    return next((k for k, v in SMALL.items() if v == WANT), 0)


def tm_table(st) -> tuple | None:
    """이제부터 기술머신은 이 표대로만: ((기술머신, 계열, 지울 기술), ...). 아직 자동 배치에 맡길 때면 None"""
    if R.name != "emerald" or not small():
        return None
    from .story_emerald import STAGES, current
    start = next(i for i, s in enumerate(STAGES) if s.key == TM_PLAN_FROM)
    return TM_PLAN[team_no()] if current(st)[0] >= start else None


def gym_tms(st) -> tuple:
    """다음 관장을 앞두고 이 팀이 먼저 배울 기술머신 (entry_emerald.GYM_TMS)"""
    if R.name != "emerald" or not small():
        return ()
    got = st.badges or ()
    return next((row for (team, have, need), row in GYM_TMS.items() if team == team_no() and have in got and need not in got), ())


def floor_of(m, stage: str) -> int:
    line = line_of(m.species_id)
    base = FLOORS_FOR.get((stage, line, team_no()), FLOORS_FOR.get((stage, line), FLOORS.get(stage, 0)))
    base = LEAGUE_FLOORS.get(team_no(), base) if stage == "league" else base
    # 피드백 12/29 (game2): 영치코 Lv37 로 민지에게 네 번 졌다. 레벨은 늘 지는 배틀에서 올라 번치코가 되지 못했다 -> 한 레벨만 더
    if base and _losses(stage) and m.level >= EVOLVES_AT.get(m.species_id, 100):
        return max(base, m.level + 1)
    # 사천왕은 졌다고 더 키우고 가지 않는다: 약을 아끼는 도전이 경험치와 상금을 함께 준다 (thrift_emerald)
    lost = 0 if stage == "league" else min(_losses(stage), 1) if (stage, team_no()) in ONE_BUMP else _losses(stage)
    if (stage, team_no()) in RETRY_ONCE:
        lost = max(lost - 1, 0)
    return base + (1 if stage == "rival110" else 2) * lost if base and line_of(m.species_id) in WANT else base


def _floor_now(st, m, stage: str) -> int:
    """floor_of 에서, 가방에 약이 넉넉하면 낮춰도 되는 관장은 낮춘 것"""
    from .advisor import bag_count
    need, lv = FLOORS_WITH_POTIONS.get((stage, line_of(m.species_id)), (0, 0))
    full = floor_of(m, stage)
    return min(lv, full) if need and not _losses(stage) and bag_count(st, ("SUPER POTION", "HYPER POTION")) >= need else full


PUPIL_LOSS = "_pupils"          # GYM_LOSSES 의 칸 (맵 이름 뒤에): 그 체육관에서 진 것 가운데 제자에게 진 횟수
TRAINED_LOSS = "EliteFour"      # GYM_LOSSES 의 칸: 기준 레벨을 채우고 도전한 사천왕전에서 진 횟수 (thrift_emerald)


def _losses(stage: str) -> int:
    """에메랄드: 이 관장에게 진 횟수 (둘까지). 질 때마다 2레벨 더 키우고 다시 간다. 사천왕은 다 키우고도 진 것만 센다 (TRAINED_LOSS)"""
    if stage not in DRILLS:
        return 0
    from .guide import GYM_LOSSES
    from .story_emerald import STAGES
    where = TRAINED_LOSS if stage == "league" else next(s.at[0] for s in STAGES if s.key == stage)
    return min(max(GYM_LOSSES.get(where, 0) - GYM_LOSSES.get(where + PUPIL_LOSS, 0), 0), 2)


# 종길 전에 키우는 사막 (111번도로) 과 걸어서 바로 이어지는 곳
BY_DESERT = ("LavaridgeTown", "Route112", "Route111", "MauvilleCity")


def low(st, stage: str) -> list:
    """3마리 팀에서 이 관장의 기준 레벨에 못 미친 포켓몬"""
    party = getattr(st, "party", None) or []
    # 피드백 12/29 (game3): 늪짱이 Lv34 인데 철구 (Lv19) 에게 예전에 한 번 졌다고 나머지를 Lv30 까지 (한 레벨에 한 시간) 키우고 있었다
    if stage in DRILLS and DRILLS and not DRILL and max((m.level for m in party), default=0) >= _boss_level(stage) + 12:
        return _low_by_desert(st) if stage == "brawly" else []
    # 피드백 1/2 02:39 (game4): 철구를 이긴 뒤 가보리 22 -> 24 때문에 무로마을에서 사막까지 되돌아가려 했다. 내다보기 모의전 (늪짱이 33 + 파비코 21,
    # 약 12개): 가보리 22 는 48판 중 81%, 23 과 24 는 8판 모두. 사막 가까이에서는 기준까지 키우고, 멀리서는 두 레벨까지 봐준다 (체육관의 제자들에게도 큰다).
    # 한 번 진 뒤에도 그렇다: 남은 제자들을 이기고 약을 채우는 것이 먼저 (puzzles_emerald.petalburg_door). 늪짱이 33 + 가보리 25 + 썬더라이 24 는 약 12개로 16판 모두
    slack = 2 if stage == "norman" and "Knuckle" in getattr(st, "badges", ()) and (not st.map_name.startswith(BY_DESERT) and not _losses(stage) or _losses(stage) == 1) else 0
    return [m for m in party if small() and line_of(m.species_id) and m.level < _floor_now(st, m, stage) - slack]


def _low_by_desert(st) -> list:
    """철구에게 가려고 사막 옆을 지날 때, 종길에게 모자란 레벨을 미리 키운다: 철구를 이긴 뒤에는 배를 타고 되돌아와야 한다"""
    return low(st, "norman") if "Heat" in getattr(st, "badges", ()) and st.map_name.startswith(BY_DESERT) else []


def _boss_level(stage: str) -> int:
    from .story_emerald import STAGES
    return next((s.level for s in STAGES if s.key == stage), 0) or 100


def seat(st, stage: str, row: int) -> int | None:
    """2:2 관장 앞에서 row 번째 칸 (0, 1) 에 세울 포켓몬의 칸. 정해진 것이 없거나 많이 다쳤으면 None"""
    for fam in SEATS.get(stage, ((), ()))[row] if small() else ():
        for i, m in enumerate(st.party):
            if line_of(m.species_id) == fam and fam in WANT and m.hp >= m.max_hp * 0.4:
                return i
    return None


def share_slot(st, stage: str) -> int | None:
    """학습장치를 지닐 포켓몬의 칸. 키우는 중이면 이 훈련 자리에서 앞에 서기 어려운 (BEHIND) 쪽, 그다음 가장 낮은 쪽"""
    late = low(st, stage) if stage in DRILLS else []
    team = late or [m for m in st.party if line_of(m.species_id) in WANT]
    weak = BEHIND.get(DRILLS[stage][0], ()) if late else ()
    best = min(team, key=lambda m: (line_of(m.species_id) not in weak, m.level), default=None)
    return next((i for i, m in enumerate(st.party) if m is best), None)


def rear(st, stage: str) -> list:
    """이 훈련 자리에서 싸우지 않고 학습장치로 크는 포켓몬. 학습장치를 지닌 것이 없으면 [] (그때는 앞에 서야 경험치를 받는다)"""
    team = low(st, stage) if stage in DRILLS else []
    # 피드백 01:50 (game3): 가보리 Lv31 도 쓰러져 (모의전 22%) 마을까지 다녀오느라 게임 시간 30분에 네 바퀴였다. 진화하면 (갱도라 4~6%) 앞에 선다
    weak = [m for m in team if line_of(m.species_id) in REAR.get(DRILLS[stage][0], ())
            or m.species == "ARON" and getattr(m, "item", 0) == EXP_SHARE and DRILLS[stage][0] in REAR]
    return weak if any(getattr(m, "item", 0) == EXP_SHARE for m in team) else []


def low_text(st, stage: str) -> str:
    return f"{' and '.join(m.species for m in low(st, stage))} Lv{max((_floor_now(st, m, stage) for m in low(st, stage)), default=0)}"


def drilling(st) -> bool:
    """민화에게 가기 전에 7번도로 풀숲에서 뒤처진 포켓몬을 키울지"""
    return bool(any(m.hp >= m.max_hp * 0.3 for m in low(st, "erika")) and HUNTS.get("drill", 0) < DRILL_MAX and _fit(st))


def drill(st, stage: str) -> tuple:
    """이 관장에게 가기 전에 뒤처진 포켓몬을 키울 (맵, 걸을 줄). 다 컸거나 충분히 돌았으면 ()"""
    if stage not in DRILLS or not low(st, stage) or HUNTS.get(f"drill {stage}", 0) >= DRILLS[stage][2] * (1 + _losses(stage)):
        return ()
    return DRILLS[stage][:2]


def _team(workdir) -> tuple:
    """이 게임 폴더의 추천 엔트리 (표시가 없으면 빈 목록)"""
    game = re.fullmatch(r"game(\d+)", Path(workdir).name)
    try:
        mark = (Path(workdir) / MARK).read_text(encoding="utf-8").strip()
    except OSError:
        return ()
    plans = SMALL if mark == "small" else PLANS
    return plans[(int(game.group(1)) - 1) % len(plans) + 1] if game else ()


def begin(workdir: Path, st=None) -> bool:
    """스타팅을 받기 전의 판이면 표시를 남기고 켠다. 표시가 있는 판은 다시 켜도 이어서 켜진다. True = 방금 켰다"""
    global WANT
    game = re.fullmatch(r"game(\d+)", Path(workdir).name)
    story = getattr(st, "story", None) or {}
    fresh = st is not None and bool(story) and not story.get("starter") and not st.party and not st.in_battle
    if fresh and HUNTS:
        HUNTS.clear()                              # 새 판: 지난 판에서 돈 횟수는 버린다
        _save_hunts(workdir)
    if fresh and (_team(workdir) or WANT) and not small():
        # 진행 중이던 판을 새 판으로 잘못 보지 않게 (전원을 껐다 켠 직후에는 플래그가 잠깐 0): 새 판은 태초마을에서 시작한다
        fresh = str(st.map_name).startswith(NEW_GAME)
    if not game or WANT and (small() or not fresh):
        return False
    if fresh:
        (Path(workdir) / MARK).write_text("small", encoding="utf-8")       # 지난 판의 표시가 남아 있어도 새 판은 3마리
    if not (team := _team(workdir)):
        return False
    WANT = team
    if not fresh:
        try:
            HUNTS.update(json.loads((Path(workdir) / HUNTS_FILE).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            pass
    return True


def peek(workdir) -> tuple:
    """방송 화면용: 다른 프로세스가 돌리는 판의 (모을 계열, 돈 횟수)"""
    if not (team := _team(workdir)):
        return (), {}
    try:
        hunts = json.loads((Path(workdir) / HUNTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hunts = {}
    return team, hunts if isinstance(hunts, dict) else {}


def _save_hunts(workdir) -> None:
    try:
        (Path(workdir) / HUNTS_FILE).write_text(json.dumps(HUNTS), encoding="utf-8")
    except OSError:
        pass


def hunted(workdir, spot: str) -> None:
    """풀숲을 한 번 더 돌았다. 업데이트로 AI 가 다시 켜질 때마다 0 부터 세면 '이만큼 돌면 그만' 이 끝나지 않아 파일에 남긴다"""
    HUNTS[spot] = HUNTS.get(spot, 0) + 1
    _save_hunts(workdir)


def line_of(species_id: int) -> int | None:
    """이 판이 모으는 계열이면 그 첫 번호"""
    return next((f for f in (*WANT, *SUPPORT_NOW) if species_id in LINES[f]), None)


def supporting(badges, story) -> None:
    global SUPPORT_NOW
    SUPPORT_NOW = tuple(f for (start, badge), (f, after) in SUPPORT.items() if WANT[:1] == (start,) and badge not in badges and story.get(after))


def names() -> set:
    from .gamedata import SPECIES
    return {SPECIES[s][0] for f in WANT for s in LINES[f]}


def missing(st) -> list:
    have = {m.species_id for m in st.party} | BOXED
    return [f for f in WANT if not have & set(LINES[f])]


def flyer(st) -> int | None:
    """공중날기를 맡길 도우미 계열. 날 수 있는 배지와 비전머신이 있고, 파티에 아무도 모를 때만"""
    fam = FLYER.get(team_no())
    ready = fam and "Feather" in getattr(st, "badges", ()) and (getattr(st, "story", None) or {}).get("hm_fly")
    return fam if ready and not any(mv.id == 19 for m in st.party for mv in m.moves) else None


def helpers_missing(st) -> list:
    """아직 없는 비전머신 도우미 계열"""
    have = {m.species_id for m in st.party} | BOXED
    return [f for f in (*HELPERS, flyer(st)) if f and WANT and not have & set(LINES[f])]


def wanted_name(species_id: int) -> str:
    return next((NAMES[f] for f in (*WANT, *HELPERS, *FLYER.values()) if species_id in LINES[f]), "")


def wants(st, species_id: int) -> bool:
    """추천 엔트리 (또는 비전머신 도우미) 인데 아직 파티에도 박스에도 없다"""
    return any(species_id in LINES[f] for f in (*missing(st), *helpers_missing(st)))


def text() -> str:
    team = ", ".join(NAMES[f] for f in WANT)
    return (f"Team plan: {len(WANT)} STRONG Pokemon: {team}. Catch these when the Advice says so and train only them, "
            "with their levels close together. "
            + (f"Also catch {' and '.join(NAMES[f] for f in HELPERS)} only to carry HM moves: never train them. " if HELPERS else "")
            + "Do not catch any other Pokemon." if WANT else "")


def note(st) -> str:
    """피드백용: 무엇이 모였고 무엇이 남았는지"""
    if not WANT:
        return ""
    from . import thrift_emerald
    from .guide import TEAM_LEVEL, to_train
    left, low = missing(st), len(to_train(st))
    tries = ", ".join([f"{k} {n}/{SPOTS[k][3]}" for k, n in HUNTS.items() if k in SPOTS and (left or not DRILLS)]
                      + [f"{k} {HUNTS[k]}/{DRILLS[k[6:]][2]}" for k in HUNTS if k[6:] in DRILLS])
    holder = next((m.species for m in st.party if getattr(m, "item", 0) == EXP_SHARE), "")
    share = holder or ("in the bag" if any(n == "EXP. SHARE" for n, _ in (getattr(st, "bag", None) or {}).get("Items", [])) else "")
    roads = (getattr(st, "story", None) or {}).get("roads_left") or {}
    walked = [k.split()[1] for k in HUNTS if k.startswith(("trainers ", "sea "))]
    return (f" | wanted team: {len(WANT) - len(left)}/{len(WANT)}"
            + (f", road trainers left {' '.join(f'{k[5:]}:{n}' for k, n in roads.items())}" + (f" (walked {' '.join(walked)})" if walked else "")
               if roads and drill(st, "tate") else "")
            + (f", missing {', '.join(NAMES[f] for f in left)}" if left else "")
            + (f", {low} below Lv{TEAM_LEVEL}" if low else "" if left else f", all Lv{TEAM_LEVEL}+")
            + (f", hunts {tries}" if tries else "") + (f", EXP. SHARE: {share}" if share else "")
            + (thrift_emerald.note(st) if R.name == "emerald" else "")
            + (f", {n} trainers left in the south of Victory Road" if (n := getattr(st, "story", {}).get("vr_left")) and st.story.get("league_seen") else ""))


# ---- 공략: 추천 엔트리를 얻으러 잠깐 들르는 곳 --------------------------------------------------------------------
def _bag(st, pocket: str = "Items") -> dict:
    return dict((getattr(st, "bag", {}) or {}).get(pocket, []))


def _balls(st) -> int:
    from .advisor import BALLS
    return sum(q for n, q in _bag(st, "Poke Balls").items() if n in BALLS and n != "MASTER BALL")


def _left(st, spot: str) -> list:
    """이 풀숲에서 아직 못 잡은 계열 (너무 오래 돌았으면 빈 목록)"""
    if spot not in SPOTS or HUNTS.get(spot, 0) >= SPOTS[spot][3]:
        return []
    return [f for f in (*missing(st), *helpers_missing(st)) if f in SPOTS[spot][0]]


def _wild(fams) -> str:
    from .gamedata import SPECIES
    return " or ".join(SPECIES[f][0] for f in fams)


def _fit(st) -> bool:
    """풀숲에서 기다릴 만한 상태. 피드백(3회차 game1): 이상해풀 공격기 PP 가 0 인데 상록숲을 계속 돌며 꼬렛과 구구로만 싸웠다"""
    from .advisor import lead_low_attacks
    from .guide import cut_catch_hp_ok
    return cut_catch_hp_ok(st) and not lead_low_attacks(st)


def hunting(st, spot: str = "") -> bool:
    """이 맵 (또는 spot) 의 풀숲에서 추천 포켓몬을 기다릴지"""
    return bool(WANT and _left(st, spot or st.map_name) and _balls(st) > 0 and _fit(st))


def skip_wild(st) -> bool:
    """찾는 포켓몬을 기다리는 풀숲에서 만난, 경험치가 거의 안 되는 (8레벨 넘게 낮은) 다른 야생: 싸우지 말고 도망"""
    from .guide import current
    foe, here = st.battle_enemy, st.map_name
    return (here in SPOTS and bool(WANT and _left(st, here)) and _balls(st) > 0 and not wants(st, foe.species_id)
            and getattr(current(st)[1], "key", "") in SPOTS[here][1] and foe.level <= max(m.level for m in st.party) - 8)


def hunt_note(st) -> str:
    return f"looking for {_wild(_left(st, st.map_name))}: use catch on it, fight anything else"


def balls_to_buy(st, mart: str) -> tuple | None:
    """추천 포켓몬을 잡으러 가기 전에 살 공"""
    money = getattr(st, "money", 0)
    snorlax = SNORLAX in missing(st) and not (st.story.get("snorlax12") and st.story.get("snorlax16"))
    good = sum(_bag(st, "Poke Balls").get(b, 0) for b in ("GREAT BALL", "ULTRA BALL"))
    if mart == "ViridianCity_Mart" and _left(st, "ViridianForest"):
        item, price, goal, keep = "POKE BALL", 200, 6, 300
    elif mart == "PewterCity_Mart" and (_left(st, "Route3") or PARAS in missing(st)):       # 파라스는 달맞이산 지하
        item, price, goal, keep = "POKE BALL", 200, 8, 600
    elif mart == "VermilionCity_Mart" and (_left(st, "Route11") or _left(st, "DiglettsCave_B1F")):
        item, price, goal, keep = "POKE BALL", 200, 6, 600
    elif mart == "CeruleanCity_Mart" and _left(st, "PowerPlant"):
        item, price, goal, keep = "POKE BALL", 200, 10, 0
    elif mart == "LavenderTown_Mart" and (snorlax or _left(st, "Route7") or _left(st, "Route16")):
        # 잠만보는 포획률 25 라 넉넉히. 처음 지날 때 (민화 단계) 는 가디와 두두 몫만
        item, price, goal, keep = "GREAT BALL", 600, 6, 1500
        if snorlax and st.story.get("poke_flute"):
            return ("GREAT BALL", n) if (n := min(12 - good, (money - keep) // price)) >= 2 else None
    elif mart == STORE + "2F" and _snorlax16(st):
        return ("GREAT BALL", n) if (n := min(12 - good, (money - 1500) // 600)) >= 2 else None
    else:
        return None
    n = min(goal - _balls(st), (money - keep) // price)
    return (item, n) if n >= 2 else None


def _stone(species_id: int) -> str:
    """이 판에서 이 포켓몬을 진화시키는 돌"""
    return {33: "MOON STONE", 25: "THUNDERSTONE", 58: "FIRE STONE",
            133: "THUNDERSTONE" if JOLTEON in WANT else "FIRE STONE"}.get(species_id, "") if line_of(species_id) else ""


def _stone_to_buy(st) -> str:
    """백화점 4층에서 살 진화의돌 ('' = 없음). 피카츄와 이브이가 같은 돌을 쓰는 팀은 없다"""
    owned = {m.species_id for m in st.party} | BOXED
    if getattr(st, "money", 0) < STONE_PRICE:
        return ""
    return next((_stone(s) for s in (133, 25, 58) if s in owned and _stone(s) and not _bag(st).get(_stone(s))
                 and not owned & set(LINES[line_of(s)][1:])), "")


# 돌로 진화하면 기술을 거의 더 안 배우니 먼저 배울 기술: 피카츄 10만볼트 (Lv26), 가디 화염자동차 (Lv31) / 화염방사
STONE_WAIT = {25: ((85,), 30), 58: ((172, 53, 126), 33)}


def stone_for(mon) -> str:
    """지금 써도 되는 진화의돌"""
    moves, level = STONE_WAIT.get(mon.species_id, ((), 0))
    if mon.level < level and not any(mv.id in moves for mv in mon.moves):
        return ""
    return _stone(mon.species_id)


# 한 번 쓰면 없어지는 TM 중 특정 포켓몬 몫: 쥬피썬더는 Lv25 에 진화해 THUNDER SHOCK (Lv16) 을 놓치고 전기 기술이 Lv52 까지 없다
# -> 마티스의 SHOCK WAVE. 니드킹은 스스로 배우는 땅 기술이 없다 -> DIG. 값 = (계열, 쓸 종, 기술 번호, 잡는 곳)
TM_FOR = {"TM34": (JOLTEON, (135,), 351, ""), "TM28": (NIDORAN, (32, 33, 34), 91, "Route3")}
if R.name == "emerald":
    TM_FOR = _TM_HOENN


def may_teach(st, mon, tm: str) -> bool:
    """이 TM 을 mon 에게 써도 되는지. 추천 엔트리 판에서는 엔트리에게만 (풀베기 담당 꼬렛 등에게 쓰면 아깝다)"""
    if not WANT:
        return True
    if line_of(mon.species_id) not in WANT:
        return False
    fam, species, move, spot = TM_FOR.get(tm, (0, (), 0, ""))
    if fam not in WANT or mon.species_id in species:
        return True
    if mon.species_id == 136 and tm == "TM28" and not any((mv.power or 0) >= 50 for mv in mon.moves):
        return True     # 피드백(3회차 game1): 부스터의 공격기가 QUICK ATTACK 뿐 (불꽃 기술은 Lv36). DIG 는 백화점에서 또 판다 ($2000)
    if any(m.species_id in species and any(mv.id == move for mv in m.moves) for m in st.party):
        return True
    return bool(spot) and fam in missing(st) and not _left(st, spot)      # 더 찾지 않는 포켓몬 몫은 풀어 준다


def _snorlax16(st) -> bool:
    """12번도로 잠만보를 놓쳤고 16번도로의 두 번째 잠만보 (pret Route16 (31,13), 같은 Lv30) 는 아직 있다"""
    s = getattr(st, "story", None) or {}
    return bool(SNORLAX in WANT and SNORLAX in missing(st) and s.get("poke_flute") and s.get("snorlax12") and not s.get("snorlax16"))


def _back_to_saffron(st) -> str:
    """두 번째 잠만보를 만난 뒤 초련에게 돌아가는 길 (초련 단계의 원래 안내에는 노랑시티 밖이 없다)"""
    from .guide import STAGE_NOW
    here = st.map_name
    if here == "Route16":
        return "go_to EAST (Celadon City)." if st.x >= 32 else ""
    if here == STORE + "2F":
        return f"go_to {STORE}1F at x=3, y=2 (the stairs down)."
    if here == STORE + "1F":
        return "go_to CeladonCity (the door at the bottom)."
    if here not in ("CeladonCity", "Route7", "Route7_EastEntrance"):
        return ""
    now = STAGE_NOW["silph"][here]
    return now(st) if callable(now) else now


def _second_snorlax(stage: str, st) -> str:
    """피드백(3회차 game4): 12번도로 잠만보를 놓치고 Lv43 거북왕 혼자 남았다 -> 무지개시티 서쪽의 두 번째를 잡고 독수에게 간다.
    보라타운보다 남쪽까지 갔으면 돌아오지 않고, 나중에 무지개시티를 지날 때 들른다"""
    from .guide import STAGE_NOW, _celadon_sw_closed, _hurt
    here = st.map_name
    if here == "Route16" and stage == "koga" and not _snorlax16(st):
        return "go_to EAST (Celadon City)." if st.x >= 32 else ""
    if stage == "sabrina" and not (_snorlax16(st) and (_balls(st) or balls_to_buy(st, STORE + "2F"))):
        return _back_to_saffron(st)
    if not _snorlax16(st):
        return ""
    if here == "Route16":
        return ("a second SNORLAX sleeps here at x=31, y=13: go_to Snorlax, press A and answer YES to play the POKE FLUTE. "
                "Weaken it, then use catch." if st.x >= 32 and st.y >= 11 and _balls(st) else "")
    buy = balls_to_buy(st, STORE + "2F")
    if here == "CeladonCity" and not _celadon_sw_closed(st):
        if _hurt(st):
            return "your Pokemon are hurt: go_to CeladonCity_PokemonCenter_1F and talk to the Nurse first."
        if buy:
            return f"buy {buy[1]} GREAT BALLs for the second SNORLAX first: go_to {STORE}1F at x=11, y=14 (the big store)."
        return "catch the second SNORLAX first: go_to WEST (Route 16)." if _balls(st) else ""
    if here == STORE + "1F":
        return f"go_to {STORE}2F at x=4, y=2 (the stairs up)." if buy else "go_to CeladonCity (the door at the bottom)."
    if here == STORE + "2F":
        return (f"use buy with item GREAT BALL and quantity {buy[1]}." if buy
                else f"go_to {STORE}1F at x=3, y=2 (the stairs down).")
    if stage == "sabrina" and not _hurt(st):
        # 피드백(3회차 game3/4): 실프를 끝낸 노랑시티에서는 무지개시티가 바로 옆이다 (7번도로 관문, TEA 로 열림)
        west = {"SaffronCity": "Route7_EastEntrance", "Route7_EastEntrance": "Route7 at x=1, y=5 (the west door)",
                "Route7": "WEST (Celadon City)"}.get(here)
        return f"to the second SNORLAX west of Celadon City: go_to {west}." if west else ""
    if stage == "koga" and (_balls(st) or buy):
        if here == "LavenderTown":
            return ("heal first: go_to LavenderTown_PokemonCenter_1F (x=6, y=5) and talk to the Nurse." if _hurt(st) else
                    "a second SNORLAX sleeps west of Celadon City: go_to WEST (Route 8).")
        if here in ("Route8", "Route7", "UndergroundPath_EastEntrance", "UndergroundPath_EastWestTunnel",
                    "UndergroundPath_WestEntrance"):
            return "to the second SNORLAX: " + STAGE_NOW["erika"][here]
    return ""


def _mart_line(st, town: str) -> str:
    plan = balls_to_buy(st, f"{town}_Mart")
    if not plan:
        return ""
    if st.map_name == town:
        return f"go_to {town}_Mart first and use buy with item {plan[0]} and quantity {plan[1]}."
    return f"use buy with item {plan[0]} and quantity {plan[1]}, then leave with go_to {town}."


def _celadon(st, stage: str) -> str:
    """무지개시티: 저택 뒷문 -> 옥상 방의 이브이, 백화점 4층의 불꽃의돌. 저택 앞문의 계단은 옥상 방으로 이어지지 않는다"""
    from .guide import _celadon_sw_closed, _exit_open, _hurt, _knows_cut, _potion_plan
    here = st.map_name
    eevee = next((f for f in missing(st) if 133 in LINES[f]), 0) if not st.story.get("got_eevee") else 0
    stone = _stone_to_buy(st)
    if here == "CeladonCity":
        if stage not in ("hideout", "tower") or _hurt(st) or _celadon_sw_closed(st):
            return ""
        if eevee:
            return (f"get EEVEE first (a gift, it becomes {NAMES[eevee]}): go_to {MANSION}1F at x=30, y=4 (the BACK door of "
                    "the big mansion).")
        if hunting(st, "Route7"):
            return "catch a GROWLITHE first (it becomes ARCANINE): go_to EAST (Route 7)."
        if stone:
            return f"buy a {stone} first: go_to {STORE}1F at x=11, y=14 (the big store)."
        return ("catch a DODUO first (it becomes DODRIO): go_to WEST (Route 16)." if hunting(st, "Route16") and _knows_cut(st)
                else "")
    if here == MANSION + "1F":
        if not _exit_open(st, 4, 2):
            return ""                                  # 앞문 쪽: TEA 를 받는 곳 (원래 안내)
        return f"go_to {MANSION}2F at x=4, y=2 (the stairs)." if eevee else "go_to CeladonCity at x=2, y=1 (the back door)."
    if here == MANSION + "2F" and _exit_open(st, 4, 2):
        return f"go_to {MANSION}3F at x=2, y=2 (the stairs)." if eevee else f"go_to {MANSION}1F at x=4, y=2 (the stairs)."
    if here == MANSION + "3F" and _exit_open(st, 2, 2):
        return f"go_to {MANSION}Roof at x=4, y=2 (the stairs)." if eevee else f"go_to {MANSION}2F at x=2, y=2 (the stairs)."
    if here == MANSION + "Roof" and _exit_open(st, 4, 2):
        return (f"go_to {MANSION}RoofRoom at x=2, y=12 (the door)." if eevee
                else f"go_to {MANSION}3F at x=4, y=2 (the stairs).")
    if here == MANSION + "RoofRoom":
        return ("go_to Poke Ball at x=7, y=3 and press A: EEVEE is inside." if eevee
                else f"go_to {MANSION}Roof at x=4, y=7 (the door at the bottom).")
    if here.startswith(STORE):
        floor = here[len(STORE):]
        if floor == "1F" and stone:
            return f"go_to {STORE}2F at x=4, y=2 (the stairs up)."
        if floor == "2F" and stone:
            from .advisor import PRICES
            plan = _potion_plan(st, here)
            if plan and st.money - plan[1] * PRICES[plan[0]] >= STONE_PRICE:
                # 피드백(3회차 game3): 타워 단계에서 1층은 '돌 사러 2층', 2층은 (상처약이 적으면) '1층으로' -> 끝없이 오르내림
                return f"use buy with item {plan[0]} and quantity {plan[1]} (the clerk at x=1, y=8 sells items)."
            return f"go_to {STORE}3F at x=9, y=2 (the stairs up): the {stone} is sold on 4F."
        if floor == "3F":
            return (f"go_to {STORE}4F at x=3, y=2 (the stairs up)." if stone
                    else f"go_to {STORE}2F at x=9, y=2 (the stairs down).")
        if floor == "4F":
            return (f"use buy with item {stone} and quantity 1." if stone
                    else f"go_to {STORE}3F at x=3, y=2 (the stairs down).")
        if stage == "tower" and floor in ("1F", "2F"):
            return "go_to CeladonCity (the door at the bottom)." if floor == "1F" else f"go_to {STORE}1F at x=3, y=2 (the stairs down)."
    return ""


def _surge(st) -> str:
    """갈색시티: 배지 전에 동쪽 11번도로 (슬리프) 와 그 입구의 디그다굴 (디그다: 풀베기도 배운다)"""
    from .guide import _hurt
    here, spots = st.map_name, ("Route11", CAVE + "B1F")
    todo = next((s for s in spots if hunting(st, s)), "")
    if here in ("VermilionCity", "VermilionCity_Mart"):
        if not any(_left(st, s) for s in spots):
            return ""
        if _hurt(st):
            return ("" if here != "VermilionCity" else
                    "your Pokemon are hurt: go_to VermilionCity_PokemonCenter_1F and talk to the Nurse first.")
        buy = _mart_line(st, "VermilionCity")
        if buy or not todo or here != "VermilionCity":
            return buy
        return f"catch a {_wild(_left(st, todo))} first: go_to EAST (Route 11)."
    if here == "Route11":
        return "go_to DiglettsCave_SouthEntrance (the cave house at x=6, y=7): DIGLETT live inside." if todo else ""
    if here == CAVE + "SouthEntrance":
        return "go_to DiglettsCave_B1F (the ladder down)." if todo == CAVE + "B1F" else "go_to Route11 (outside)."
    if here == CAVE + "B1F":
        return "go_to DiglettsCave_SouthEntrance at x=82, y=71 (the ladder at the bottom right)."
    return ""


GATE11 = "Route11_EastEntrance_"
ROUTE5_WAY = ("CeruleanCity", "CeruleanCity_House2", "Route5", "UndergroundPath_NorthEntrance",
              "UndergroundPath_NorthSouthTunnel", "UndergroundPath_SouthEntrance", "Route6")


def _cave_trip(stage: str, st) -> str:
    """마티스를 이긴 뒤에도 디그다 (갈색시티에서는 슬리프도) 를 찾으러 간다. 피드백(3회차 game4): 볼이 안 나가던 때 횟수를 다 쓰고
    못 잡은 채 블루시티로 떠났다. 민화 단계: 블루시티에서 남쪽으로 돌아간다. 거기도 지났으면 독수 단계에 12번도로에서 서쪽으로"""
    from .guide import STAGE_NOW, _edge_open
    here, cave = st.map_name, CAVE + "B1F"
    todo = bool(_left(st, cave) and _balls(st))
    if stage == "erika":
        if here in ROUTE5_WAY and todo:
            now = STAGE_NOW["surge"][here] if here != "Route6" else "go_to SOUTH (Vermilion City), to catch a DIGLETT."
            return now(st) if callable(now) else now
        if here == "Route9" and todo and _edge_open(st, "WEST"):
            return "a DIGLETT is still missing (it becomes DUGTRIO): go_to WEST (Cerulean City), then south."
        if here in ("Route11", CAVE + "SouthEntrance", cave):
            return _surge(st)
        left = _balls(st) and any(_left(st, s) for s in ("Route11", cave))
        # 체육관 앞마당 (자란 나무 뒤) 에서는 동쪽 길이 막혀 있다 -> 나무를 자르는 원래 안내대로
        if here == "VermilionCity" and left and _edge_open(st, "EAST"):
            return (_surge(st) if _fit(st) else
                    "your Pokemon are tired: go_to VermilionCity_PokemonCenter_1F and talk to the Nurse first.")
        return ""
    go = hunting(st, cave)
    if here == "Route12" and go and _edge_open(st, "WEST"):
        return "catch a DIGLETT first (it becomes DUGTRIO): go_to WEST (Route 11), to Diglett's Cave."
    if here == "Route11" and go:
        return STAGE_NOW["league"][here](st).replace(", toward Viridian City", ": DIGLETT live inside")
    if here in (GATE11 + "1F", GATE11 + "2F"):
        now = STAGE_NOW["league" if go else "articuno"][here]
        return now(st) if callable(now) else now
    if here == "Route11":
        return STAGE_NOW["articuno"][here](st)
    if here == CAVE + "SouthEntrance":
        return f"go_to {cave} (the ladder down)." if go else "go_to Route11 (outside)."
    return f"go_to {CAVE}SouthEntrance at x=82, y=71 (the ladder at the bottom right)." if here == cave and not go else ""


def plant_trip(st) -> bool:
    """무인발전소에 갈 일이 남았는지: 피카츄, 그리고 라이츄로 진화시킬 천둥의돌 (pret PowerPlant (45,4))"""
    if PIKACHU not in WANT:
        return False
    if PIKACHU in missing(st):
        return bool(_left(st, "PowerPlant")) and (_balls(st) > 0 or getattr(st, "money", 0) >= 1000)
    owned = {m.species_id for m in st.party} | BOXED
    return 26 not in owned and not _bag(st).get("THUNDERSTONE") and not st.story.get("thunder_stone")


def _plant(st) -> str:
    """피카츄를 잡으러 무인발전소로: 길은 썬더 때의 안내 (guide.STAGE_NOW["zapdos"]) 를 그대로 쓰고, 공과 할 일만 여기서"""
    from .guide import _badly_hurt, _blaine_route9
    here, need = st.map_name, PIKACHU in missing(st)
    if _badly_hurt(st):
        return ""
    if need and here in ("CeruleanCity", "CeruleanCity_Mart"):
        return _mart_line(st, "CeruleanCity")
    if need and not _balls(st):
        return {"PowerPlant": "you have no Poke Balls: leave (go_to Route10) and buy some in Cerulean City.",
                "Route10": "you have no Poke Balls: go_to WEST (Route 9) and buy some in Cerulean City.",
                "Route9": _blaine_route9(st)}.get(here, "")
    if here != "PowerPlant":
        return ""
    if need:
        return ("catch a PIKACHU here (for RAICHU): walk LEFT and RIGHT on the floor near the entrance (x=1..9, y=37) and "
                "use catch when one appears.")
    return "pick up the THUNDERSTONE (it makes RAICHU): go_to Poke Ball at x=45, y=4 and press A."


def _before_misty(st) -> str:
    """회색시티에서 달맞이산까지: 살 것, 달의돌, 3번도로에서 잡을 포켓몬"""
    from .guide import _hurt
    here = st.map_name
    if here in ("PewterCity", "PewterCity_Mart") and not (here == "PewterCity" and _hurt(st)):
        return _mart_line(st, "PewterCity")
    if here == "MtMoon_1F" and NIDORAN in WANT and not st.story.get("moon_stone"):
        return "pick up the MOON STONE first (it makes NIDOKING): go_to Poke Ball at x=3, y=2 and press A."
    if _left(st, "Route3") and _balls(st):
        # 피드백(3회차 game1): 공격기 PP 가 떨어져 3번도로를 떠난 뒤, 회복하고 돌아오지 않고 그대로 달맞이산에 들어갔다
        back = f"{_wild(_left(st, 'Route3'))} are still to be caught on Route 3"
        tired = not _fit(st) or _hurt(st)
        if here == "Route4_PokemonCenter_1F":
            return ("go_to Nurse and press A through her text to heal." if tired else
                    f"you are healed: leave with go_to Route4 ({back}).")
        if here == "MtMoon_1F":
            return f"{back}: go_to Route4 (the way you came in) first."
        if here == "Route4" and st.x < 26:
            return ("go_to Route4_PokemonCenter_1F and heal with the Nurse first." if tired else
                    f"{back}: go_to SOUTH (Route 3).")
    return ""


def line(stage: str, st) -> str:
    """RIGHT NOW 안내를 대신할 한 줄 ('' = 원래 공략대로)"""
    if not WANT:
        return ""
    from .guide import _flute_first, _hurt, _knows_cut
    here = st.map_name
    if stage == "zapdos":
        return _plant(st)
    if stage == "brock":
        if here in ("ViridianForest", "Route2_ViridianForest_SouthEntrance", "Route2") and _left(st, "ViridianForest") \
                and _balls(st) and not _fit(st) and (here != "Route2" or st.y > 40):
            # 피카츄를 기다리다 다치면 바로 아래 상록시티로 (숲을 지나 회색시티까지는 멀다)
            return ("your Pokemon are hurt: go_to " + {"ViridianForest": "Route2_ViridianForest_SouthEntrance",
                    "Route2": "SOUTH"}.get(here, "Route2") + ", back to the Viridian City Pokemon Center.")
        if here == "ViridianCity" and _left(st, "ViridianForest") and _hurt(st):
            return "your Pokemon are hurt: go_to ViridianCity_PokemonCenter_1F and talk to the Nurse first."
        if here in ("ViridianCity", "ViridianCity_Mart"):
            return _mart_line(st, "ViridianCity")
    if stage in ("koga", "safari", "silph", "sabrina", "hm02") and (second := _second_snorlax(stage, st)):
        return second
    spot = SPOTS.get(here)
    if spot and stage in spot[1]:
        grass, fams = spot[2], _left(st, here)
        if hunting(st) and (here != "Route16" or st.y <= 10):
            return (f"catch a {_wild(fams)} here (for {' and '.join(NAMES[f] for f in fams)}): walk in the "
                    f"{'cave' if here.startswith(CAVE) else 'tall grass'} (x={grass[0][0]}.."
                    f"{grass[-1][0]}, y={grass[0][1]}) and use catch when one appears.")
        if here == "Route16":
            tree = "go_to small tree (needs CUT) at x=41, y=11, press A and answer YES to cut it"
            if hunting(st) and _knows_cut(st):
                return f"DODUO live in the grass on the north side: {tree}, then go_to Route16 at x=41, y=8."
            return (f"go back: go_to EAST (Celadon City). If the small tree is in the way, {tree} first.")
    if stage == "erika" and drilling(st):
        if here == DRILL:
            grass = SPOTS[DRILL][2]
            return (f"train {low_text(st, 'erika')} before Erika: walk in the tall grass (x={grass[0][0]}..{grass[-1][0]}, "
                    f"y={grass[0][1]}) and fight what appears.")
        if here == "CeladonCity" and not _hurt(st):
            return f"train {low_text(st, 'erika')} before Erika: go_to EAST (Route 7), its tall grass is close."
    if stage == "surge":
        return _surge(st)
    if stage in ("erika", "koga") and (side := _cave_trip(stage, st)):
        return side
    if stage == "misty" and (text := _before_misty(st)):
        return text
    if (stage in ("erika", "koga") and here in ("LavenderTown", "LavenderTown_Mart") and not _hurt(st)
            and not (stage == "koga" and _flute_first(st))):
        return _mart_line(st, "LavenderTown")
    if here.startswith("CeladonCity") and not re.search(r"_(?:Gym|GameCorner|PokemonCenter_1F)$", here):
        return _celadon(st, stage)
    return ""
