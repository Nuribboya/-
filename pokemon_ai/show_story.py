"""방송 화면의 판단 부분 (그림도 통신도 없음): 보스전 알아채기, 순위, 카메라, 알림 문구, 안내 칸 내용, 제목 후보.

읽은 상태(GameState)와 시간만 받아서 정한다. 화면을 실제로 움직이는 건 show.py.
화면에 나오는 글은 영어(미국 시청자용)이고, AI 의 생각 칸에는 AI 가 실제로 한 말만 나온다 (여기 문구는 알림 띠와 안내 칸 전용).
"""

from __future__ import annotations

import contextlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import entry_plan, guide
from .advisor import map_key
from .gamedata import SPECIES, WILD
from .highlights import GYMS, Moments, gym_town
from .maps import MAP_NAMES
from .personas import character
from .rom import R


# ---- 보스 --------------------------------------------------------------------------
@dataclass(frozen=True)
class Boss:
    name: str
    kind: str          # champion, elite, leader, boss, legend, rival


HEAT = {"champion": 100, "elite": 90, "leader": 80, "boss": 72, "legend": 70, "rival": 60}
# 트레이너 번호: pret include/constants/opponents.h
BOSSES: dict[int, Boss] = {n: Boss(name, kind) for name, kind, ids in (
    ("LORELEI", "elite", (410, 735)), ("BRUNO", "elite", (411, 736)), ("AGATHA", "elite", (412, 737)),
    ("LANCE", "elite", (413, 738)), ("BROCK", "leader", (414,)), ("MISTY", "leader", (415,)),
    ("LT. SURGE", "leader", (416,)), ("ERIKA", "leader", (417,)), ("KOGA", "leader", (418,)),
    ("BLAINE", "leader", (419,)), ("SABRINA", "leader", (420,)), ("GIOVANNI", "leader", (350,)),
    ("GIOVANNI", "boss", (348, 349)), ("THE CHAMPION", "champion", (438, 439, 440, 739, 740, 741)),
    ("THE RIVAL", "rival", (*range(326, 335), *range(426, 438)))) for n in ids}
if R.name == "emerald":
    BOSSES = {n: Boss(name, kind) for name, kind, ids in (
        ("SIDNEY", "elite", (261,)),
        ("PHOEBE", "elite", (262,)),
        ("GLACIA", "elite", (263,)),
        ("DRAKE", "elite", (264,)),
        ("ROXANNE", "leader", (265, 770, 771, 772, 773)),
        ("BRAWLY", "leader", (266, 774, 775, 776, 777)),
        ("WATTSON", "leader", (267, 778, 779, 780, 781)),
        ("FLANNERY", "leader", (268, 782, 783, 784, 785)),
        ("NORMAN", "leader", (269, 786, 787, 788, 789)),
        ("WINONA", "leader", (270, 790, 791, 792, 793)),
        ("TATE AND LIZA", "leader", (271, 794, 795, 796, 797)),
        ("JUAN", "leader", (272, 798, 799, 800, 801)),
        ("WALLACE", "champion", (335,)),
        ("MAXIE", "boss", (601, 602, 734)),
        ("ARCHIE", "boss", (34,)),
        ("STEVEN", "boss", (804,)),
        ("WALLY", "rival", (519, 656, 657, 658, 659, 660)),
        ("THE RIVAL", "rival", (520, 521, 522, 523, 524, 525, 526, 527, 528, 529, 530, 531, 532, 533, 534, 535, 536, 537, 592, 593, 599, 600, 661, 662, 663, 664, 665, 666, 768, 769)),
        ) for n in ids}
KINDS = {b.name: b.kind for b in BOSSES.values()}
ELITE = [name for name, kind in KINDS.items() if kind == "elite"]          # 방 순서
LEGENDS = {143: "SNORLAX", 144: "ARTICUNO", 145: "ZAPDOS", 146: "MOLTRES", 150: "MEWTWO"}
if R.name == "emerald":
    LEGENDS = {404: "KYOGRE", 405: "GROUDON", 406: "RAYQUAZA"}
GYM_OF = {leader: f"{town}_Gym" + {"LavaridgeTown": "_1F", "SootopolisCity": "_1F"}.get(town, "") for town, leader in GYMS.items()}


def boss_of(st) -> Boss | None:
    if not st.in_battle:
        return None
    if st.foe_trainer:
        return BOSSES.get(st.foe_trainer)
    foe = st.battle_enemy
    return Boss(LEGENDS[foe.species_id], "legend") if foe and foe.species_id in LEGENDS else None


# ---- 진행도 ------------------------------------------------------------------------
_LEGS = (("starter", "parcel", "brock"), ("misty",), ("bill", "ssanne", "surge"), ("erika",), ("hideout", "tower", "koga"),
         ("safari", "silph", "sabrina"), ("zapdos", "blaine"), ("giovanni",))
_STAGES = {s.key: s for s in guide.STAGES}
GOALS = {"starter": "Pick a starter", "parcel": "Deliver Oak's parcel", "brock": "Beat Brock", "misty": "Beat Misty",
         "bill": "Get the S.S. Ticket", "ssanne": "Get Cut on the S.S. Anne", "surge": "Beat Lt. Surge", "erika": "Beat Erika",
         "hideout": "Raid the Rocket Hideout", "tower": "Save Mr. Fuji", "koga": "Beat Koga", "safari": "Get Surf",
         "silph": "Free Silph Co.", "sabrina": "Beat Sabrina", "zapdos": "Catch Zapdos", "blaine": "Beat Blaine",
         "giovanni": "Beat Giovanni", "articuno": "Catch Articuno", "hm02": "Learn Fly", "league": "Become Champion"}

LAST_ROOMS, LAST_ROAD = ("e4_lorelei", "e4_bruno", "e4_agatha", "e4_lance", "e4_champ"), ("Route23", "VictoryRoad", "IndigoPlateau", "PokemonLeague")
NEW_GAME = entry_plan.NEW_GAME
if R.name == "emerald":
    _LEGS = (("starter", "rival103", "pokedex", "dad", "roxanne"), ("cut", "goods", "goods_back", "pokenav", "letter", "shipyard", "goods_given", "rival110", "wally", "wattson"),
             ("smash", "meteor", "chimney", "flannery"), ("brawly",), ("norman",),
             ("surf", "strength", "weather", "fly", "scope", "winona"), ("orb", "expshare", "groudon", "harbor", "submarine", "tate"),
             ("space", "dive", "kyogre", "origin", "rayquaza", "waterfall", "juan"))
    GOALS = {"starter": "Pick a starter", "rival103": "Beat the rival", "pokedex": "Get the Pokédex", "dad": "Meet Dad in Petalburg",
             "cut": "Get Cut", "goods": "Chase Team Aqua", "goods_back": "Return the Devon Goods", "pokenav": "Meet Mr. Stone",
             "letter": "Find Steven", "shipyard": "Visit the shipyard", "goods_given": "Meet Captain Stern", "rival110": "Beat the rival again", "wally": "Battle Wally", "smash": "Get Rock Smash",
             "meteor": "Reach Meteor Falls", "chimney": "Stop Team Magma", "surf": "Get Surf", "strength": "Get Strength",
             "weather": "Save the Weather Institute", "fly": "Get Fly", "scope": "Get the Devon Scope", "orb": "Climb Mt. Pyre",
             "expshare": "Get the Exp. Share", "groudon": "Raid the Magma Hideout", "harbor": "Meet Captain Stern", "submarine": "Raid the Aqua Hideout",
             "space": "Defend the Space Center", "dive": "Get Dive", "kyogre": "Stop Archie", "origin": "Find Wallace",
             "rayquaza": "Wake Rayquaza", "waterfall": "Get Waterfall", "tate": "Beat Tate and Liza", "league": "Become Champion",
             **{k: f"Beat {k.title()}" for k in ("roxanne", "brawly", "wattson", "flannery", "norman", "winona", "juan")}}
    LAST_ROOMS, LAST_ROAD = ("e4_sidney", "e4_phoebe", "e4_glacia", "e4_drake"), ("VictoryRoad", "EverGrandeCity")


@contextlib.contextmanager
def _plan_of(plan: tuple):
    """이 게임의 추천 엔트리 (entry_plan.peek) 로 guide 에게 묻는다. 방송 화면은 네 게임을 한 프로세스에서 본다"""
    old = entry_plan.WANT, entry_plan.HUNTS
    entry_plan.WANT, entry_plan.HUNTS = plan
    try:
        yield
    finally:
        entry_plan.WANT, entry_plan.HUNTS = old


def progress(st) -> float:
    """0(시작) ~ 9(챔피언). 배지 하나가 한 층이고, 그 사이는 다음 배지까지의 이야기 단계로 나눈다"""
    if st.game_clear:
        return 9.0
    total = sum(sum(bool(_STAGES[k].done(st)) for k in leg) / len(leg) for leg in _LEGS)
    if len(st.badges) == 8:
        beaten = sum(bool(st.story.get(k)) for k in LAST_ROOMS)
        near = str(st.map_name).startswith(LAST_ROAD)
        return 8.0 + 0.1 * near + 0.17 * beaten
    return min(total, 7.95)


def goal(st, losses: dict, plan: tuple = ((), {})) -> str:
    """지금 목표 한 줄. guide 는 진 횟수와 추천 엔트리에 따라 순서를 바꾸므로 이 게임의 기록을 넣고 묻는다"""
    guide.GYM_LOSSES.clear()
    guide.GYM_LOSSES.update(losses)
    with _plan_of(plan):
        stage = guide.current(st)[1]
        if stage and stage.key == "zapdos" and entry_plan.WANT:
            return "Catch Pikachu"
    if stage and stage.key == "league" and guide.ice_trip(st):
        return "Get Blizzard for Lance"
    return GOALS.get(stage.key, stage.title) if stage else "The game is beaten!"


# ---- 장소 이름 ----------------------------------------------------------------------
_NICE = {"SSAnne": "S.S. Anne", "MtMoon": "Mt. Moon", "MtEmber": "Mt. Ember", "DiglettsCave": "Diglett's Cave",
         "SilphCo": "Silph Co.", "DepartmentStore": "Dept. Store", "PokemonCenter": "Pokémon Center",
         "PlayersHouse": "Home", "RivalsHouse": "Rival's House", "BrendansHouse": "Brendan's House", "MaysHouse": "May's House",
         "ProfessorBirchsLab": "Birch's Lab", "InsideOfTruck": "Moving Truck", "MtPyre": "Mt. Pyre", "MtChimney": "Mt. Chimney", "ProfessorOaksLab": "Oak's Lab", "Mart": "Poke Mart",
         "LoreleisRoom": "Lorelei's Room", "BrunosRoom": "Bruno's Room", "AgathasRoom": "Agatha's Room",
         "LancesRoom": "Lance's Room", "ChampionsRoom": "Champion's Room", "HallOfFame": "Hall of Fame",
         "MrFujisHouse": "Mr. Fuji's House", "CopycatsHouse": "Copycat's House", "WardensHouse": "Warden's House",
         "CaptainsOffice": "Captain's Office", "MrPsychicsHouse": "Mr. Psychic's House"}


def nice_name(text) -> str:
    """'LT. SURGE' -> 'Lt. Surge', "FARFETCH'D" -> "Farfetch'd" """
    return " ".join(w.capitalize() for w in str(text).split())


def _nice(part: str) -> str:
    return _NICE.get(part) or re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z][a-z])", " ", part)


def place(name: str, short: bool = False) -> str:
    """'CeladonCity_DepartmentStore_2F' -> 'Celadon City Dept. Store 2F' (short: 'Dept. Store 2F')"""
    parts = [p for p in str(name).split("_") if p]
    if "PokemonCenter" in parts:
        parts = [p for p in parts if not re.fullmatch(r"\dF", p)]
    if short and len(parts) > 1:
        if parts[1] == "Gym":
            parts[0] = re.sub(r"(City|Island|Town)$", "", parts[0])
        elif re.search(r"(City|Town|Island|Route\d+|League)$", parts[0]):
            parts = parts[1:]
    return " ".join(_nice(p) for p in parts)


_PLACES = {n.replace("_", "").lower(): place(n) for n in MAP_NAMES.values() if n != _nice(n)}


def pretty(text: str) -> str:
    """AI 말 속의 내부 맵 이름만 읽기 쉽게: 'reach MtMoon_B1F' -> 'reach Mt. Moon B1F'. 나머지 말은 그대로"""
    return re.sub(r"\b[A-Za-z]+[A-Z0-9_][A-Za-z0-9_]*\b",
                  lambda m: _PLACES.get(m.group(0).replace("_", "").lower(), m.group(0)), " ".join(str(text).split()))


# ---- 기록 (다시 켜도 이어지게) ----------------------------------------------------------
class Store:
    """pokemon_ai_run/show/state.json: 소식, 보스에게 진/이긴 횟수, 채팅 예상 성적"""

    def __init__(self, root: Path):
        self.path = Path(root) / "show" / "state.json"
        # start: 게임마다, 이 화면이 처음 봤을 때의 배지 수 (-1 = 새 게임부터 봤다). base: 그때 이미 적혀 있던 체육관 패배 횟수
        # clear: 게임마다 깬 시각 (게임 시계). 그 뒤에 이어서 놀아도 기록은 그대로다
        self.d = {"news": [], "losses": {}, "wins": {}, "chat": [0, 0], "start": {}, "base": {}, "clear": {}}
        try:
            self.d.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def add_news(self, t: float, game: int, kind: str, text: str) -> None:
        self.d["news"] = (self.d["news"] + [{"t": t, "game": game, "kind": kind, "text": text}])[-60:]
        self.save()

    def meet(self, game: int, st, gyms: dict) -> None:
        """게임을 볼 때마다. 새 게임이면 지난 판에서 센 횟수를 버린다 (AI 의 gym_losses.json 은 교훈이라 그대로 두고 빼고 센다)"""
        g = str(game)
        if not st.party and not st.badges and str(st.map_name).startswith(NEW_GAME):
            if self.d["start"].get(g) == -1 and not any(k.startswith(g + ":") for part in ("losses", "wins") for k in self.d[part]):
                return
            for part in ("losses", "wins"):
                self.d[part] = {k: v for k, v in self.d[part].items() if not k.startswith(g + ":")}
            self.d["start"][g], self.d["base"][g] = -1, dict(gyms)
            self.save()
        elif g not in self.d["start"]:
            self.d["start"][g] = len(st.badges)
            self.save()

    def finish(self, game: int, st) -> None:
        g, done = str(game), self.d["clear"]
        if st.game_clear and st.play_time and g not in done:
            done[g] = st.play_time
        elif not st.game_clear and g in done:                # 새 회차
            del done[g]
        else:
            return
        self.save()

    def sure(self, game: int, kind: str) -> bool:
        """이 보스와 몇 번 싸웠는지 정말 아는지. 판 중간부터 봤으면 그전에 라이벌이나 로켓단에게 졌는지 알 수 없다.
        체육관은 AI 가 따로 적어 왔고, 사천왕은 배지 8개 전에는 만날 수 없다"""
        start = self.d["start"].get(str(game), 8)
        return kind == "leader" or start < 0 or (kind in ("elite", "champion") and start < 8)

    def losses(self, game: int, boss: str, gyms: dict | None = None) -> int:
        """이 보스에게 진 횟수. 체육관은 AI 가 적는 gym_losses.json 과 비교해 큰 쪽"""
        gym = GYM_OF.get(boss, "")
        now, base = int((gyms or {}).get(gym, 0)), int(self.d["base"].get(str(game), {}).get(gym, 0))
        noted = now - base if now >= base else now          # 줄었으면 AI 가 지난 판 기록을 지운 것이다
        return max(int(self.d["losses"].get(f"{game}:{boss}", 0)), noted)

    def lost(self, game: int, boss: str, total: int) -> None:
        self.d["losses"][f"{game}:{boss}"] = total
        self.save()

    def wins(self, game: int, boss: str) -> int:
        return int(self.d["wins"].get(f"{game}:{boss}", 0))

    def won(self, game: int, b: Boss) -> None:
        """사천왕과 챔피언은 다시 붙으므로 이긴 횟수를 센다. 비주기와 라이벌은 다음에 만나면 다른 싸움이라 처음부터"""
        key = f"{game}:{b.name}"
        if b.kind in ("elite", "champion"):
            self.d["wins"][key] = self.wins(game, b.name) + 1
        else:
            self.d["losses"].pop(key, None)
        self.save()


# ---- 게임 하나의 이야기 --------------------------------------------------------------
@dataclass
class Event:
    kind: str
    game: int
    title: str
    sub: str
    rank: int                       # 클수록 중요 (Moments 와 같은 기준, boss = 7)
    face: str = "happy"
    picture: tuple = ()             # ("trainer", 번호) 또는 ("mon", 종 번호)
    gold: bool = False
    news: str = ""


FACE_FOR = {"happy": 14.0, "dizzy": 25.0}     # 초: 표정이 남아 있는 시간


def _many(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _loss_line(name: str, n: int, wins: int = 0) -> str:
    if wins:
        return f"{name} has {_many(wins, 'win', 'wins')} and {_many(n, 'loss', 'losses')} now"
    if n <= 1:
        return f"First loss for {name}. It will be back."
    if n == 2:
        return f"{name} is 0 for 2 now"
    return f"{name} is 0 for {n}." + (" Will it ever win?" if n % 3 == 0 else " Still not giving up." if n % 3 == 1 else "")


class Track:
    """게임 i(0부터) 의 지금 모습과 이야기. feed() 에 상태를 넣으면 새로 생긴 사건을 돌려준다"""

    def __init__(self, i: int, store: Store):
        who = character(i + 1)
        self.i, self.name, self.title, self.store = i, who.name, who.title, store
        self.st = None
        self.on = self.paused = self.thinking = False
        self.say = self.act = self.model = ""
        self.asked = ""                            # 시청자 부탁에서 온 말풍선 (소리 내어 읽지 않는다)
        self.gyms: dict = {}                       # gym_losses.json
        self.plan: tuple = ((), {})                # 추천 엔트리 (entry_plan.peek)
        self.odds: dict = {}                       # AI 가 남은 배틀을 여러 번 쳐 보고 적은 이길 확률 (agent_ahead)
        self.boss: Boss | None = None
        self.trainer, self.arena = 0, ""
        self.losses, self.wins, self.lost = 0, 0, False   # 지금 보스에게 (이 싸움 전까지) 진 / 이긴 횟수, 이번에 졌는지
        self.sure = True                                  # 그 횟수가 정말 전부인지 (Store.sure)
        self.area = ""                             # 마지막으로 본 풀숲 있는 곳 (부탁 예시용)
        self.moments, self._last = Moments(), None
        self.event_at, self.face_until, self.mood = -1e9, -1e9, ""
        self.moved_at, self._spot = None, None     # 마지막으로 무언가 달라진 시각 (막혀서 가만히 있는 게임 알아채기)
        self.shiny = False

    # ---- 지금 모습 ----
    @property
    def badges(self) -> int:
        return len(self.st.badges) if self.st else 0

    @property
    def progress(self) -> float:
        try:
            with _plan_of(self.plan):
                return progress(self.st) if self.st else 0.0
        except Exception:
            return float(self.badges)

    @property
    def record(self) -> str:
        """깬 게임의 기록 '79H 58M'. 아직이면 빈 글"""
        if not (self.st and self.st.game_clear):
            return ""
        h, m = (self.store.d["clear"].get(str(self.i)) or self.st.play_time or "0:00").split(":")[:2]
        return f"{int(h)}H {m}M"

    def face(self, t: float) -> str:
        if t < self.face_until:
            return self.mood
        st = self.st
        if self.record and not self.boss:
            return "happy"
        if self.boss:
            return "fight"
        if st and st.party and not st.in_intro and sum(m.hp for m in st.party) <= 0.2 * sum(m.max_hp for m in st.party):
            return "worry"
        return "think" if self.thinking else "normal"

    def status(self) -> tuple[str, bool]:
        """(지금 상황 한 줄, 보스전인지)"""
        st = self.st
        if st is None or st.in_intro:
            return "STARTING A NEW GAME", False
        if self.record and not self.boss:
            return f"CHAMPION AFTER {self.record}", True
        if self.boss:
            left = ""
            if st.foe_left and st.foe_left[1]:
                left = f"   {sum(m.hp > 0 for m in st.party)} VS {st.foe_left[0]} LEFT"
            count = f"   TRY {self.losses + self.wins + 1}" if self.sure else ""
            if (win := self.win_chance()) is not None:
                return f"BOSS: {self.boss.name}{left}   WIN CHANCE {win:.0%}", True
            return f"BOSS: {self.boss.name}{count}{left}", True
        if self.shiny:
            return "A SHINY POKÉMON!", True
        return "NEXT: " + goal(st, self.gyms, self.plan).upper(), False

    def win_chance(self) -> float | None:
        """지금 싸우는 보스를 이길 확률 (AI 가 2분 안에 계산한 것만)"""
        o = self.odds if isinstance(self.odds, dict) else {}
        try:
            fresh = self.st.foe_trainer and o.get("trainer") == self.st.foe_trainer and time.time() - float(o["t"]) < 120
            return min(1.0, max(0.0, float(o["win"]))) if fresh else None
        except (KeyError, TypeError, ValueError):
            return None

    def note(self) -> tuple[str, bool]:
        """작은 화면 이름표의 한마디"""
        if self.record and not self.boss:
            return f"CHAMPION! {self.record}", True
        if self.paused:
            return "PAUSED", False
        if not self.on:
            return "AI OFFLINE", False
        if self.boss:
            win = self.win_chance()
            return f"vs {self.boss.name}" + (f" {win:.0%}" if win is not None else ""), True
        if self.shiny:
            return "SHINY!", True
        return (place(self.st.map_name, short=True).upper(), False) if self.st and not self.st.in_intro else ("", False)

    # ---- 새 상태 ----
    @staticmethod
    def _key(st) -> tuple:
        foe = st.battle_enemy
        return (st.map_name, st.in_battle, st.foe_trainer, foe.species_id if foe and st.in_battle else 0, tuple(st.badges),
                st.game_clear, tuple((m.species_id, m.level, m.hp) for m in st.party), st.dex_owned)

    def feed(self, st, t: float) -> list[Event]:
        if st.in_intro:
            self.st, self.boss, self._last = st, None, None
            return []
        self.st = st
        if WILD.get(map_key(st.map_name), {}).get("land"):
            self.area = map_key(st.map_name)
        key = self._key(st)
        if (key, st.x, st.y) != self._spot:
            self._spot, self.moved_at = (key, st.x, st.y), t
        steady, self._last = key == self._last, key
        if not steady:                       # 한 번만 보인 값은 화면 전환 중의 엉터리일 수 있다: 두 번 연달아 같을 때만 사건으로
            return []
        self.store.meet(self.i, st, self.gyms)
        self.store.finish(self.i, st)
        out = self._watch(st, t)
        for e in out:
            if e.kind != "catch":
                self.event_at = t
            if e.face in FACE_FOR:
                self.mood, self.face_until = e.face, t + FACE_FOR[e.face]
            if e.news:
                self.store.add_news(time.time(), self.i, e.kind, e.news)
        return out

    def _watch(self, st, t: float) -> list[Event]:
        out, me = [], self.name
        shiny = bool(st.in_battle and st.foe_shiny)
        if shiny and not self.shiny:
            foe = st.battle_enemy
            name = foe.species.upper() if foe else "POKEMON"
            out.append(Event("shiny", self.i, f"SHINY {name}!", f"{me} found a 1 in 8,192 Pokémon", 8, "happy",
                             ("mon", foe.species_id if foe else 0), True, f"{me} found a shiny {name}"))
        self.shiny = shiny
        ev = self.moments.look(st)
        boss = boss_of(st)
        if boss and boss != self.boss:
            self.boss, self.trainer, self.lost, self.arena = boss, st.foe_trainer, False, st.map_name
            self.losses = before = self.store.losses(self.i, boss.name, self.gyms)
            self.wins, self.sure = self.store.wins(self.i, boss.name), self.store.sure(self.i, boss.kind)
            if boss.kind == "legend":
                sub = "One chance to catch it"
            elif not self.sure:
                sub = "It lost the last one. Rematch!" if before else "Can it win?"
            elif self.wins:
                sub = f"{_many(self.wins, 'win', 'wins')} and {_many(before, 'loss', 'losses')} so far"
            else:
                sub = f"Try {before + 1}. 0 for {before} so far." if before else "First try!"
            pic = ("mon", st.battle_enemy.species_id) if boss.kind == "legend" else ("trainer", st.foe_trainer)
            out.append(Event("boss", self.i, f"{me} vs {boss.name}", sub, 7, "fight", pic))
        if ev:
            out += self._moment(ev, st)
        if self.boss and not st.in_battle:
            b = self.boss
            if not self.lost and b.kind != "legend" and st.map_name != self.arena:
                out += self._moment({"kind": "down", "rank": 6, "foe": ""}, st)   # 전멸 장면을 놓쳤지만 센터로 돌아와 있다
            self.boss = None
            if not self.lost:
                out += self._beat(b)
        return out

    def _beat(self, b: Boss) -> list[Event]:
        me, pic, n = self.name, ("trainer", self.trainer), self.losses
        if b.kind in ("leader", "legend"):   # 배지 / 포획 사건이 곧 따로 온다
            return [Event("won", self.i, "", "", 0, "")]
        self.store.won(self.i, b)
        after = (f"win number {self.wins + 1}" if self.wins else f"after {_many(n, 'loss', 'losses')}" if n else "on the first try")
        if not self.sure:
            after = f"with {sum(m.hp > 0 for m in self.st.party)} of {len(self.st.party)} Pokémon standing"
        if b.kind == "champion":
            return [Event("champion", self.i, f"{me} IS THE CHAMPION!", f"It beat the whole game {after}", 10, "happy", pic, True,
                          f"{me} became the Champion")]
        if b.kind == "elite":
            left = len(ELITE) - ELITE.index(b.name)              # 피드백 12/29: 혁진을 이긴 순간 관동의 이름만 찾다가 화면이 꺼졌다
            return [Event("beat", self.i, f"{me} BEAT {b.name}!", f"{left} more to become Champion", 8, "happy", pic, False,
                          f"{me} beat {b.name} of the Elite Four")]
        return [Event("beat", self.i, f"{me} BEAT {b.name}!", after[0].upper() + after[1:], 6, "happy", pic, False, f"{me} beat {b.name}")]

    def _moment(self, ev: dict, st) -> list[Event]:
        me, kind, rank = self.name, ev["kind"], ev["rank"]
        if kind == "champion":               # 전당등록 표시. 챔피언전 승리에서 이미 알렸으면 조용히
            if self.store.d["news"] and self.store.d["news"][-1]["kind"] == "champion":
                return []
            return [Event(kind, self.i, f"{me} IS THE CHAMPION!", "It beat the whole game", 10, "happy", (), True,
                          f"{me} became the Champion")]
        if kind == "badge":
            n = self.store.losses(self.i, ev["leader"], self.gyms)
            sub = f"after {_many(n, 'loss', 'losses')}" if n else f"Badge {ev['count']} of 8"
            return [Event(kind, self.i, f"{me} BEAT {ev['leader']}!", sub, rank, "happy", ("badge", ev["count"] - 1), True,
                          f"{me} beat {ev['leader']} (badge {ev['count']})")]
        if kind == "down":
            b = self.boss
            self.lost = True
            if b and b.kind != "legend":
                n = self.losses + 1
                self.store.lost(self.i, b.name, n)
                line = _loss_line(me, n, self.wins) if self.sure else f"{me} will be back"
                return [Event("loss", self.i, f"{b.name} WINS!", line, 7, "dizzy", ("trainer", self.trainer), False,
                              f"{me} lost to {b.name}" + (f" ({n} times)" if n > 1 and self.sure else ""))]
            foe = nice_name(ev["foe"])
            return [Event("wipeout", self.i, "TOTAL WIPEOUT", f"{me} lost its whole team" + (f" to {foe}" if foe else ""), rank,
                          "dizzy", (), False, f"{me} lost its whole team" + (f" to {foe}" if foe else ""))]
        if kind == "evolution":
            return [Event(kind, self.i, f"{ev['species'].upper()}!", f"{me}'s {nice_name(ev['before'])} evolved", rank, "happy",
                          ("mon", ev["species_id"]), False, f"{me} has a {nice_name(ev['species'])} now")]
        if kind == "catch":
            return [Event(kind, self.i, f"GOT {ev['species'].upper()}!", f"{me} caught species number {ev['count']}", rank, "happy",
                          ("mon", ev["species_id"]), False, f"{me} caught {nice_name(ev['species'])}")]
        return [Event("clutch", self.i, "SO CLOSE!", f"{me} won with {ev['hp']} HP left", rank, "happy", (), False,
                      f"{me} won with {ev['hp']} HP left")]


def champions(tracks: list[Track]) -> list[Track]:
    """깬 게임들. 빨리 깬 순서"""
    return sorted((k for k in tracks if k.record), key=lambda k: ([int(n) for n in re.findall(r"\d+", k.record)], k.i))


def leader(tracks: list[Track]) -> int | None:
    """단독 선두 게임 (0부터). 같거나 아직 시작 전이면 None"""
    if done := champions(tracks):
        return done[0].i
    order = sorted(((round(k.progress, 2), k.i) for k in tracks), reverse=True)
    if not order or order[0][0] <= 0 or (len(order) > 1 and order[0][0] == order[1][0]):
        return None
    return order[0][1]


# ---- 카메라 ------------------------------------------------------------------------
class Camera:
    """지금 가장 볼만한 게임을 고른다. 너무 자주 바뀌면 정신없으므로 한 번 고르면 HOLD 초는 본다.
    반대로 아무 일 없이 BORED 초가 넘으면 (보스전은 BOSS_BORED) 점점 다른 게임에 양보한다"""
    HOLD, CUT = 40.0, 8.0
    BORED, BOSS_BORED, STILL = 150.0, 600.0, 120.0

    def __init__(self, n: int):
        self.game, self.since, self.seen = -1, 0.0, [None] * n      # seen: 마지막으로 큰 화면에 나온 시각

    def heat(self, k: Track, t: float) -> float:
        st = k.st
        if k.paused or st is None:
            return -100.0
        if not k.on:
            return -60.0
        h = 8.0
        if st.in_intro:
            h = 4.0
        elif k.boss:
            h = HEAT[k.boss.kind]
        elif k.shiny:
            h = 95.0
        elif st.in_battle:
            h = 30.0 if "trainer" in st.battle_kind else 12.0
            foe = st.battle_enemy
            if "trainer" not in st.battle_kind and foe and 0 < foe.species_id <= 151 and not st.owns(foe.species_id):
                h += 20.0                           # 처음 보는 포켓몬
        elif st.map_name in GYM_OF.values() and _gym_open(st):
            h = 35.0                                # 관장에게 가는 중
        if st.in_battle and "trainer" in st.battle_kind and sum(m.hp > 0 for m in st.party) == 1:
            h += 12.0                               # 마지막 한 마리
        if t - k.event_at < 20:
            h += 40.0
        if k.moved_at is not None and t - k.moved_at > self.STILL:
            h -= 30.0                               # 2분 넘게 아무것도 안 변함: 막혔다
        if k.i == self.game:
            over = t - max(self.since, k.event_at) - (self.BOSS_BORED if k.boss else self.BORED)
            h -= max(0.0, min(60.0, over / 6))
        return h + min(24.0, (t - self.seen[k.i]) / 10)      # 오래 안 나온 게임에 기회를 (4분이면 최대)

    def choose(self, tracks: list[Track], t: float, forced: int | None = None) -> int:
        """forced: 사람이 고정했거나(C 키) 채팅이 고른 게임"""
        self.seen = [t - 60 if s is None else s for s in self.seen]
        if forced is None and self.game >= 0 and all(k.paused and k.record for k in tracks):
            if t - self.since >= self.HOLD:              # 모두 깼다: 챔피언들을 차례로 보여 준다
                self.game, self.since = (self.game + 1) % len(tracks), t
            return self.game
        heats = [self.heat(k, t) for k in tracks]
        best = max(range(len(tracks)), key=lambda i: (heats[i], -i))
        cur = self.game
        if forced is not None and 0 <= forced < len(tracks):
            best = forced
        elif 0 <= cur < len(tracks) and best != cur:
            gap, held = heats[best] - heats[cur], t - self.since
            if heats[cur] <= -50:
                ok = gap > 0
            elif tracks[cur].boss:                  # 보스전 도중에는 웬만하면 떠나지 않는다
                ok = gap >= 15 and held >= self.CUT
            else:
                ok = held >= (self.CUT if gap >= 35 else self.HOLD) and gap >= 8
            if not ok:
                best = cur
        if best != cur:
            self.game, self.since = best, t
        self.seen[best] = t
        return best


def _gym_open(st) -> bool:
    from .highlights import LEADERS
    boss = GYMS.get(gym_town(st.map_name))
    return boss not in {LEADERS.get(b) for b in st.badges}


# ---- 안내 칸 ------------------------------------------------------------------------
@dataclass
class Note:
    title: str
    lines: list = field(default_factory=list)
    icon: tuple = ()            # ("robot", 게임, 표정) / ("trophy",) / ("badge", 번호)
    color: str = "#ffd23f"


def _ago(sec: float) -> str:
    m = int(sec // 60)
    return "just now" if m < 1 else f"{m} min ago" if m < 60 else "1 hour ago" if m < 120 else f"{m // 60} hours ago"


def nemesis(tracks: list[Track], store: Store) -> tuple[Track, str, int] | None:
    """가장 많이 진 보스 이야기: (게임, 보스, 진 횟수). 이미 이긴 보스는 뺀다"""
    from .highlights import LEADERS
    best = None
    for k in tracks:
        if k.record:
            continue
        won = {LEADERS.get(b) for b in (k.st.badges if k.st else [])}
        names = {g.split(":", 1)[1] for g in store.d["losses"] if g.startswith(f"{k.i}:")} | set(GYM_OF)
        for name in names - won:
            known = name in GYM_OF or store.sure(k.i, KINDS.get(name, ""))
            n = store.losses(k.i, name, k.gyms) if known and not store.wins(k.i, name) else 0
            if n >= 2 and (best is None or n > best[2]):
                best = (k, name, n)
    return best


HM_MOVES = {15, 19, 57, 70, 127, 148, 249, 291}      # agent_moves.HM_MOVE_IDS 와 같다


def examples(k: Track) -> list[str]:
    """지금 이 게임에 실제로 통하는 부탁 예시 (viewer_requests.parse_request 가 알아듣는 말)"""
    from .viewer_requests import family
    st, me, out = k.st, k.name.lower(), []
    party = list(st.party) if st and not st.in_intro else []

    def call(species: str) -> str:
        return species.lower().replace("♀", "").replace("♂", "")

    spare = [m for m in party if not any(mv.id in HM_MOVES for mv in m.moves)]
    if len(party) > 1 and spare:
        m = min(spare, key=lambda m: m.level)
        out.append(f"{me} leave out {call(m.species)}")
    grass = WILD.get(k.area, {}).get("land", ())
    mine = {family(m.species_id) for m in party}
    fresh = [g for g in grass if family(g[0]) not in mine and not st.owns(g[0])] if party else []
    if fresh and len(party) < 6:
        out.append(f"{me} catch {call(SPECIES[max(fresh, key=lambda g: g[3])[0]][0])}")
    elif len(party) > 1 and party[1].hp > 0:
        out.append(f"{me} {call(party[1].species)} first")
    return out


def notes(tracks: list[Track], store: Store, now: float, chat: bool, tips: tuple | None, hero: int = 0) -> list[Note]:
    """오른쪽 아래 칸에 돌아가며 나올 내용. now = 벽시계(초). tips = (이번 달 합계, 마지막 후원, 문구) 또는 None"""
    out = [Note(f"{len(tracks)} AIs RACE TO BEAT {R.title.upper()}" if len(tracks) > 1 else f"AN AI PLAYS {R.title.upper()}",
                ["No human is playing.", "Who becomes Champion first?" if len(tracks) > 1 else "Can it become Champion?"], ("trophy",))]
    top, done = leader(tracks), champions(tracks)
    if done:
        ranks = [f"{n}. {k.name} {k.record}" for n, k in enumerate(done, 1)]
        if len(done) < len(tracks):
            still = [k.name for k in tracks if not k.record]
            out = [Note(f"{done[0].name} WON THE RACE!", [f"Champion after {done[0].record}.",
                                                         f"{' and '.join(still[-2:])} still {'fights' if len(still) == 1 else 'fight'} for the title"],
                        ("trophy",))]
        else:
            out = [Note(f"ALL {len(tracks)} AIs BEAT {R.title.upper()}!" if len(tracks) > 1 else f"THE AI BEAT {R.title.upper()}!",
                        ["No human played.", f"{done[0].name} was the fastest."] if len(tracks) > 1 else ["No human played.", f"It took {done[0].record}."],
                        ("trophy",))]
        if len(tracks) > 1:
            out.append(Note("FINAL RESULT" if len(done) == len(tracks) else "RESULT SO FAR", ["    ".join(ranks[:2]), "    ".join(ranks[2:4])]))
    elif top is not None and len(tracks) > 1:
        k = tracks[top]
        second = max((x for x in tracks if x.i != top), key=lambda x: x.progress)
        gap = k.badges - second.badges
        out.append(Note(f"{k.name} LEADS THE RACE", [f"{k.badges} badge{'s' if k.badges != 1 else ''}. {goal(k.st, k.gyms)} next.",
                                                     f"{second.name} is {gap} badge{'s' if gap != 1 else ''} behind" if gap > 0
                                                     else f"{second.name} is right behind"], ("robot", top, "happy")))
    foe = nemesis(tracks, store)
    if foe:
        k, boss, n = foe
        out.append(Note(f"{k.name} vs {nice_name(boss)}: 0-{n}", [f"{n} losses so far.", "Can it ever win?"], ("robot", k.i, "dizzy")))
    if chat:
        out.append(Note("PICK THE CAMERA!", ["Type 1, 2, 3 or 4 in chat.", "The big screen follows your votes."]))
        ask = [] if tracks[hero].record else examples(tracks[hero])
        if ask:
            out.append(Note(f"TELL {tracks[hero].name} WHAT TO DO", [f"Type: {ask[0]}"] + [f"or: {a}" for a in ask[1:]],
                            ("robot", hero, "normal")))
    elif len(tracks) > 1 and not done:
        out.append(Note("WHO WINS THE RACE?", ["  ".join(f"{k.i + 1} {k.name}" for k in tracks), "Tell us in the chat!"]))
    recent = [n for n in store.d["news"] if now - n["t"] < 6 * 3600]
    if recent:
        last = recent[-1]
        out.append(Note("JUST IN" if now - last["t"] < 600 else "LATEST NEWS", [last["text"], _ago(now - last["t"])],
                        ("robot", last["game"], "normal")))
    if len(recent) >= 4:
        text = []
        for kind, one, many in (("badge", "badge", "badges"), ("loss", "boss loss", "boss losses"),
                                ("evolution", "evolution", "evolutions"), ("catch", "new Pokémon", "new Pokémon")):
            count = sum(n["kind"] == kind for n in recent)
            if count:
                text.append(f"{count} {one if count == 1 else many}")
        out.append(Note("LAST 6 HOURS", [", ".join(text[:2]), ", ".join(text[2:4])]))
    if store.d["chat"][1] >= 3:
        right, total = store.d["chat"]
        out.append(Note(f"CHAT IS {right} FOR {total}", ["at guessing boss battles.", "Vote YES or NO in the next one!"]))
    model = next((k.model for k in tracks if k.model), "")
    if model:
        out.append(Note("WHICH AI IS THIS?", [model] + (["running on one home PC"] if model.startswith("Open") else [])))
    if tips is not None:
        month, last, text = tips
        page = Note("SUPPORT THE RACE", [text, f"Last tip: {last}. Thank you!" if last else
                                         f"Tips this month: ${month:.2f}" if month else "Link in the description"], color="#7fe0a0")
        out = [n for i, x in enumerate(out) for n in ([x, page] if i % 3 == 2 or i == len(out) - 1 else [x])]   # 세 장마다 한 번
    return out


# ---- 방송 제목 후보 ------------------------------------------------------------------
def titles(tracks: list[Track], store: Store, chat: bool = False) -> list[str]:
    """지금 이야기로 만든 유튜브 제목 후보 (100자 안). 앞쪽 40자에 사건이 오게. chat = 채팅 투표가 켜져 있는지"""
    out, n = [], len(tracks)
    tail = f"{n} AIs Race Pokémon {R.title} 🔴 LIVE"
    if done := champions(tracks):
        first, took = done[0], done[0].record.lower()
        out = [f"{first.name} Beat Pokémon {R.title} in {took}! 🏆 {tail}", f"An AI Beat Pokémon {R.title} With No Human Help 🏆 {tail}"]
        if len(done) == n > 1:
            out = [f"All {n} AIs Beat Pokémon {R.title}! 🏆 Fastest: {took} 🔴 LIVE", f"{n} AIs, {n} Champions 🏆 Pokémon {R.title} Beaten Without a Human 🔴 LIVE"]
        return [x[:100] for x in out]
    foe = nemesis(tracks, store)
    if foe:
        k, boss, lost = foe
        out.append(f"{k.name} Can't Beat {nice_name(boss)} ({lost} Losses) 😭 {tail}")
    top = leader(tracks)
    if top is not None:
        k = tracks[top]
        nxt = goal(k.st, k.gyms)
        out.append(f"{k.name} Leads With {k.badges} Badge{'s' if k.badges != 1 else ''}! {tail}")
        if k.badges >= 7:
            out.insert(0, f"{k.name} Is Close to Champion! ({nxt}) 🏆 {tail}")
    out.append(f"Which AI Becomes Champion First? {tail}")
    if chat:
        out.append(f"{n} AIs Race Pokémon {R.title} 🔴 You Pick the Camera in Chat!")
    return [x[:100] for x in out]
