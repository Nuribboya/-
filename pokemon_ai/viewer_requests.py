"""시청자 부탁: 평소처럼 AI 가 하고, 채팅에 '게임1 파이리 빼고 가줘' / 'game 1 leave out Charmander' 라고 치면 들어준다.

들어주는 것 (낱말 규칙으로만 알아듣는다. 채팅 글을 AI 모델에게 넘기지 않아서 채팅으로 AI 를 속일 수 없다)
- bench: 빼기. 바로 맨 앞/교체에서 빼고, 포켓몬센터에 가면 PC 에 맡긴다. BENCH_FOR 뒤 다시 데려온다
- back : 데려오기 (PC 에서 꺼내기, 또는 빼기 취소)      - lead: 맨 앞에 세우기 (관장/사천왕전은 제외)
- catch: 야생에서 만나면 잡기
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .personas import PERSONAS

BENCH_FOR = 3600.0        # 초: 센 포켓몬을 뺀 채 영영 막히지 않게 1시간 뒤엔 돌아온다
LEAD_FOR = 1200.0
CATCH_FOR = 7200.0
MAX_TRIES = 4             # PC 가 이만큼 안 되면 그 부탁은 포기

KOREAN = """이상해씨 이상해풀 이상해꽃 파이리 리자드 리자몽 꼬부기 어니부기 거북왕 캐터피 단데기 버터플 뿔충이 딱충이 독침붕
구구 피죤 피죤투 꼬렛 레트라 깨비참 깨비드릴조 아보 아보크 피카츄 라이츄 모래두지 고지 니드런♀ 니드리나 니드퀸 니드런♂ 니드리노
니드킹 삐삐 픽시 식스테일 나인테일 푸린 푸크린 주뱃 골뱃 뚜벅쵸 냄새꼬 라플레시아 파라스 파라섹트 콘팡 도나리 디그다 닥트리오
나옹 페르시온 고라파덕 골덕 망키 성원숭 가디 윈디 발챙이 슈륙챙이 강챙이 캐이시 윤겔라 후딘 알통몬 근육몬 괴력몬 모다피 우츠동
우츠보트 왕눈해 독파리 꼬마돌 데구리 딱구리 포니타 날쌩마 야돈 야도란 코일 레어코일 파오리 두두 두트리오 쥬쥬 쥬레곤 질퍽이 질뻐기
셀러 파르셀 고오스 고우스트 팬텀 롱스톤 슬리프 슬리퍼 크랩 킹크랩 찌리리공 붐볼 아라리 나시 탕구리 텅구리 시라소몬 홍수몬 내루미
또가스 또도가스 뿔카노 코뿌리 럭키 덩쿠리 캥카 쏘드라 시드라 콘치 왕콘치 별가사리 아쿠스타 마임맨 스라크 루주라 에레브 마그마 쁘사이저
켄타로스 잉어킹 갸라도스 라프라스 메타몽 이브이 샤미드 쥬피썬더 부스터 폴리곤 암나이트 암스타 투구 투구푸스 프테라 잠만보 프리저 썬더
파이어 미뇽 신뇽 망나뇽 뮤츠 뮤""".split()

# 진화 계열의 (첫 번호, 마리 수). 나머지는 한 마리짜리
_LINES = [(1, 3), (4, 3), (7, 3), (10, 3), (13, 3), (16, 3), (19, 2), (21, 2), (23, 2), (25, 2), (27, 2), (29, 3), (32, 3),
          (35, 2), (37, 2), (39, 2), (41, 2), (43, 3), (46, 2), (48, 2), (50, 2), (52, 2), (54, 2), (56, 2), (58, 2), (60, 3),
          (63, 3), (66, 3), (69, 3), (72, 2), (74, 3), (77, 2), (79, 2), (81, 2), (84, 2), (86, 2), (88, 2), (90, 2), (92, 3),
          (96, 2), (98, 2), (100, 2), (102, 2), (104, 2), (109, 2), (111, 2), (116, 2), (118, 2), (120, 2), (129, 2),
          (133, 4), (138, 2), (140, 2), (147, 3)]
FAMILY = {i: first for first, n in _LINES for i in range(first, first + n)}


def family(species_id: int) -> int:
    """'파이리' 라고 해도 리자드/리자몽을 가리키게: 진화 계열의 첫 번호"""
    return FAMILY.get(species_id, species_id)


def _names() -> list[tuple[re.Pattern, int]]:
    from .gamedata import SPECIES
    pairs = []
    for i in range(1, 152):
        en = SPECIES[i][0].lower().replace("♀", "").replace("♂", "")
        pat = r"['’.\s-]*".join(re.escape(w) for w in re.findall(r"[a-z0-9]+", en))
        pairs.append((len(en), re.compile(rf"(?<![a-z]){pat}(?:['’]?s)?(?![a-z])"), i))
        ko = KOREAN[i - 1].rstrip("♀♂")
        ko = ko.replace("프리저", "프리[저져]")            # 두 가지로 다 적는다
        pairs.append((len(ko), re.compile(rf"(?<![가-힣]){ko}" + ("(?![가-힣])" if len(ko) == 1 else "")), i))
    return [(p, i) for _, p, i in sorted(pairs, key=lambda x: -x[0])]


_NAMES: list = []
NAMES = [p.name.lower() for p in PERSONAS]      # 로봇 이름으로도 부를 수 있다: 'turbo leave out charmander'
_GAME = re.compile(r"(?:(?<![a-z])(?:game|ai|g)|게임|겜)\s*#?\s*([1-4])(?!\d)\s*번?|(?<!\d)([1-4])\s*번|"
                   rf"(?<![a-z])({'|'.join(NAMES)})(?![a-z])[,:]?")
_QUESTION = re.compile(r"^\W*(why|who|what|when|where|how|did|does|is|are|was|has|왜|누가|언제|어디|어떻게)(?![a-z])")
_NOT = re.compile(r"(?:\bdon'?t|\bdo not|\bnever|\bstop)\s+(?:\w+\s+)?(?:drop|bench|box|remove|leave|kick|catch)|지\s*(?:마|말)")
_ACTIONS = (
    ("back", r"\bback\b|out of (?:the )?(?:box|pc)|박스에서|피씨에서|pc에서|다시|데려|데리고|꺼내|넣어"),
    ("bench", r"\b(?:drop|bench|box|remove|leave|without|kick|deposit)\b|\bget rid\b|\bdon'?t use\b|\bdo not use\b|"
              r"\bstop using\b|\b(?:take|put)\b.*\bout\b|\bto (?:the )?(?:box|pc)\b|빼|뺴|제외|두고|맡기|맡겨|박스"),
    ("lead", r"\b(?:lead|first|front|start with)\b|선두|선봉|맨\s*앞|앞에|먼저"),
    ("catch", r"\b(?:catch|capture|get)\b|잡"),
    ("back", r"\b(?:bring|add|use|take|put|withdraw)\b|써\s*줘|써줘|쓰자|사용"),
)


def parse_request(text: str) -> tuple[int | None, str, int] | None:
    """(게임 번호 또는 None, 부탁, 종 번호). 포켓몬 이름과 할 일이 둘 다 있을 때만"""
    t = str(text)[:200].lower().replace("’", "'")
    m = _GAME.search(t)
    game = (NAMES.index(m.group(3)) + 1 if m.group(3) else int(m.group(1) or m.group(2))) if m else None
    if m:
        t = t[:m.start()] + " " + t[m.end():]
    if _QUESTION.search(t) or _NOT.search(t):
        return None
    if not _NAMES:
        _NAMES.extend(_names())
    hit = next(((p, i) for p, i in _NAMES if p.search(t)), None)
    if hit is None:
        return None
    rest = hit[0].sub(" ", t)
    act = next((a for a, pat in _ACTIONS if re.search(pat, rest)), None)
    return (game, act, hit[1]) if act else None


class Requests:
    """한 게임이 받은 부탁들 (game 폴더의 viewer.json 에 남아서 다시 켜도 이어진다)"""

    def __init__(self, workdir: Path, inbox: Path, game: int):
        self.path, self.inbox, self.game = Path(workdir) / "viewer.json", Path(inbox), game
        self.d = {"seen": time.time() - 60, "bench": {}, "want": {}, "lead": [], "catch": {}}
        try:
            self.d.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.d), encoding="utf-8")
        except OSError:
            pass

    def new(self) -> list[tuple[str, int]]:
        try:
            lines = self.inbox.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out, seen = [], self.d["seen"]
        for line in lines[-200:]:
            try:
                r = json.loads(line)
                if r["t"] > seen and r["game"] == self.game and time.time() - r["t"] < 900:
                    out.append((str(r["act"]), int(r["species"])))
                    self.d["seen"] = max(self.d["seen"], r["t"])
            except (ValueError, KeyError, TypeError):
                continue
        if out:
            self.save()
        return out

    # ---- 물어보기 ----
    def benched(self, species_id: int) -> bool:
        return self.d["bench"].get(str(family(species_id)), 0) > time.time()

    def lead(self) -> int | None:
        d = self.d["lead"]
        return d[0] if d and d[1] > time.time() else None

    def wants_catch(self, species_id: int) -> bool:
        return self.d["catch"].get(str(family(species_id)), 0) > time.time()

    def pc_job(self, party) -> tuple[str, int] | None:
        """PC 에서 할 일: ('bench'|'back', 계열)"""
        for f, until in list(self.d["bench"].items()):
            here = any(family(m.species_id) == int(f) for m in party)
            if until > time.time():
                if here:
                    return "bench", int(f)
            else:                                   # 시간이 지남: 맡겨 둔 상태면 다시 데려온다
                del self.d["bench"][f]
                if not here:
                    self.d["want"][f] = 0
                self.save()
        for f in list(self.d["want"]):
            if any(family(m.species_id) == int(f) for m in party):
                del self.d["want"][f]
                self.save()
            else:
                return "back", int(f)
        return None

    def failed(self, kind: str, fam: int) -> bool:
        """PC 가 안 됐다. 너무 많이 안 되면 부탁을 지우고 True"""
        tries = self.d.setdefault("tries", {})
        key = f"{kind}{fam}"
        tries[key] = tries.get(key, 0) + 1
        gone = tries[key] >= MAX_TRIES
        if gone:
            self.done(kind, fam)
            if kind == "bench":
                self.d["bench"].pop(str(fam), None)
        self.save()
        return gone

    def done(self, kind: str, fam: int) -> None:
        self.d.setdefault("tries", {}).pop(f"{kind}{fam}", None)
        if kind == "back":
            self.d["want"].pop(str(fam), None)
        self.save()


class ViewerMixin:
    _viewer = None

    def _viewer_tick(self) -> list[str]:
        """새 부탁을 받아 화면에 답하고, 모델에게 줄 알림을 돌려준다"""
        v = self._viewer
        if v is None:
            return []
        notes = []
        for act, sp in v.new():
            try:
                text = self._viewer_accept(act, sp)
            except Exception as e:
                text = f"could not do that ({type(e).__name__})"
            print(f"  [시청자 부탁] {act} #{sp} -> {text}")
            self.log(event="viewer_request", act=act, species=sp, result=text)
            self.caption("say", f"Viewer request: {text}")
            notes.append(f"A viewer asked for something: {text} This is handled for you; continue your plan.")
        return notes

    def _viewer_accept(self, act: str, sp: int) -> str:
        from .gamedata import SPECIES
        v, now, f = self._viewer, time.time(), family(sp)
        st = self.mem.state()
        name = SPECIES[sp][0]
        mine = next((m for m in st.party if family(m.species_id) == f), None)
        if st.in_intro or not st.party:
            return "the game has not started yet, so there is no team to change."
        if act == "bench":
            if mine is None:
                return f"{name} is not on this team."
            others = [m for m in st.party if family(m.species_id) != f and not v.benched(m.species_id)]
            if not any(m.hp > 0 and any(mv.power for mv in m.moves) for m in others):
                return f"{mine.species} has to stay, because nobody else can fight right now."
            for mv in mine.moves:
                if mv.id in self.HM_MOVE_IDS and not any(o.id == mv.id for m in others for o in m.moves):
                    return f"{mine.species} has to stay, because only it knows {mv.name}, which the story needs."
            v.d["bench"][str(f)] = now + BENCH_FOR
            v.d["want"].pop(str(f), None)
            if v.lead() == f:
                v.d["lead"] = []
            v.save()
            return (f"OK, going on without {mine.species}! It goes into the PC at the next Pokemon Center "
                    "and comes back after an hour.")
        if act in ("back", "lead"):
            was = v.d["bench"].pop(str(f), None)
            if mine is None:
                if not any(family(s) == f for _, _, s in self.mem.read_boxes()[1]):
                    v.save()
                    return f"this game does not have {name}."
                v.d["want"][str(f)] = 0
            if act == "lead":
                v.d["lead"] = [f, now + LEAD_FOR]
            v.save()
            if mine is None:
                return f"OK, {name} comes out of the PC at the next Pokemon Center!"
            if act == "lead":
                return f"OK, {mine.species} goes first for a while!"
            return f"OK, {mine.species} {'stays on the team' if was else 'is already on the team'}!"
        if act == "catch":
            if mine is not None:
                return f"{mine.species} is already on the team."
            if len(st.party) >= 6:
                return f"the team is full, so ask to leave one out before catching {name}."
            v.d["catch"][str(f)] = now + CATCH_FOR
            v.save()
            return f"OK, if a wild {name} shows up, the AI tries to catch it!"
        return "that is not something the AI can do."

    def _viewer_benched(self, m) -> bool:
        return self._viewer is not None and self._viewer.benched(m.species_id)

    def _viewer_lead(self, st, slot, strongest: bool):
        """맨 앞에 세울 칸을 부탁에 맞게 고친다"""
        v = self._viewer
        if v is None or not st.party:
            return slot
        want = v.lead()
        if want is not None and not strongest:
            i = next((i for i, m in enumerate(st.party) if family(m.species_id) == want and m.hp > 0), None)
            if i is not None:
                return i
        if self._viewer_benched(st.party[slot or 0]):
            ok = [(m.level, -i) for i, m in enumerate(st.party) if m.hp > 0 and not self._viewer_benched(m)]
            if ok:
                return -max(ok)[1]
        return slot

    def _viewer_center(self, target: str) -> str:
        """맡기거나 찾을 포켓몬이 있고 마을에 있으면 포켓몬센터부터 들른다"""
        v = self._viewer
        if v is None:
            return target
        st = self.mem.state()
        from .guide import CENTER_TOWNS
        job = v.pc_job(st.party) if st.map_name in CENTER_TOWNS and not st.in_battle else None
        center = f"{st.map_name}_PokemonCenter_1F"
        if job is None or target == center or self._find_route(center)[1] is None:
            return target
        return target if v.failed(*job) else center

    def _viewer_pc(self, st) -> str:
        """포켓몬센터 안: 부탁받은 포켓몬을 PC 에 맡기거나 꺼낸다"""
        v = self._viewer
        if v is None or st.in_battle or not st.map_name.endswith("_PokemonCenter_1F"):
            return ""
        job = v.pc_job(st.party)
        if job is None:
            return ""
        kind, f = job
        if kind == "bench":
            slot = next(i for i, m in enumerate(st.party) if family(m.species_id) == f)
            if not any(m.hp > 0 for i, m in enumerate(st.party) if i != slot):
                return ""                           # 회복부터 (간호사)
            name = st.party[slot].species
            out = self.do_pc_swap(None, drop=slot)
        else:
            pick = next((x for x in self.mem.read_boxes()[1] if family(x[2]) == f), None)
            if pick is None:
                v.done(kind, f)
                return ""
            name = self.mem.species_name(pick[2])
            out = self.do_pc_swap(pick, teach=False)
        here = any(family(m.species_id) == f for m in self.mem.state().party)
        if here == (kind == "back"):
            v.done(kind, f)
            self.caption("say", f"Viewer request done: {name} "
                                + ("is back on the team!" if here else "is resting in the PC now."))
        else:
            v.failed(kind, f)
        return out
