"""사천왕 배틀 기록으로 배우는 선두/교체 순서 (boss_record.json).

사용자 요청: "학습하는거 만들어줘 예를들면 내보내는 순서를 수정한다던가".
사천왕 방에서 행동마다 바로 전 상태와 지금 상태를 비교해 센다:
- 내 포켓몬이 상대를 쓰러뜨림 (ko) / 내 포켓몬이 쓰러짐 (fainted)  -> 방별, 상대 종별
- 그 방 배틀에서 맨 처음 나간 포켓몬과 이겼는지 (led / won)
다음 도전 때 선두는 '방 타입 상성 + 이 기록' 으로 고르고, 쓰러진 뒤 교체도 이 상대에게 잘 싸운 쪽에 가산점을 준다.
기록은 판이 바뀌어도 남는다 (공유 폴더가 있으면 4판이 함께 쓴다: 같은 사천왕 같은 포켓몬은 결과도 비슷하다).
"""
from __future__ import annotations

from pathlib import Path

from .learning import _load, _save, file_lock
from .rom import R

# 방마다 상대 주력 타입 (pret trainer_parties.h: 칸나 얼음/물, 시바 격투/바위, 국화 고스트/독, 목호 드래곤/비행.
# 챔피언은 섞여 있어 타입 없이 기록과 레벨로)
LEAGUE_TYPES = {
    "PokemonLeague_LoreleisRoom": ("ICE", "WATER"),
    "PokemonLeague_BrunosRoom": ("FIGHT", "ROCK"),
    "PokemonLeague_AgathasRoom": ("GHOST", "POISON"),
    "PokemonLeague_LancesRoom": ("DRAGON", "FLYING"),
    "PokemonLeague_ChampionsRoom": (),
} if R.name != "emerald" else {
    # 혁진 악, 회연 고스트, 미혜 얼음 (다섯 중 셋이 물도), 권수 드래곤, 윤진 물
    "EverGrandeCity_SidneysRoom": ("DARK",),
    "EverGrandeCity_PhoebesRoom": ("GHOST",),
    "EverGrandeCity_GlaciasRoom": ("ICE", "WATER"),
    "EverGrandeCity_DrakesRoom": ("DRAGON", "FLYING"),
    "EverGrandeCity_ChampionsRoom": ("WATER",),
}
FIRST_ROOM = next(iter(LEAGUE_TYPES))
# 사천왕 방과 그 사이 (한번 들어서면 센터도 상점도 없다). 석영고원과 호연 리그 건물 1층은 아니다
_HALLS = ("PokemonLeague_",) if R.name != "emerald" else (*LEAGUE_TYPES, "EverGrandeCity_Hall")          # Hall1~5, HallOfFame


def in_league(name) -> bool:
    return str(name or "").startswith(_HALLS)


SHORT = {k: k.split("_")[1].replace("sRoom", "").replace("Room", "") for k in LEAGUE_TYPES}


def _key(m) -> tuple:
    return (m.species_id, m.level)


class BossBook:
    def __init__(self, path: Path):
        self.path = path
        self.data = _load(path, {})
        self._pending: list[tuple] = []        # (구역, 이름, 하위이름, 칸, +n) -> flush 때 잠그고 더한다
        self._lead: tuple | None = None         # (방, 선두 종)

    # ---- 기록 -----------------------------------------------------------
    def _add(self, section: str, a: str, b: str, field: str, n: int = 1) -> None:
        self._pending.append((section, a, b, field, n))
        d = self.data.setdefault(section, {}).setdefault(a, {}).setdefault(b, {})
        d[field] = d.get(field, 0) + n

    def flush(self) -> None:
        if not self._pending:
            return
        pend, self._pending = self._pending, []
        try:
            with file_lock(self.path):
                data = _load(self.path, {})
                for section, a, b, field, n in pend:
                    d = data.setdefault(section, {}).setdefault(a, {}).setdefault(b, {})
                    d[field] = d.get(field, 0) + n
                _save(self.path, data)
                self.data = data
        except Exception as e:   # 기록 실패로 플레이가 멈추면 안 된다
            print(f"  [bossbook] 저장 실패: {type(e).__name__}: {e}")

    def observe(self, prev, cur) -> list[str]:
        """행동 전/후 상태를 비교해 기록한다. 새로 배운 것을 짧은 문장으로 돌려준다 (자막/로그용)"""
        out: list[str] = []
        room = str(getattr(prev, "map_name", "") or "")
        if prev is None or cur is None or room not in LEAGUE_TYPES:
            return out
        p_battle, c_battle = getattr(prev, "in_battle", False), getattr(cur, "in_battle", False)
        cur_room = str(getattr(cur, "map_name", "") or "")
        party = [m for m in (getattr(cur, "party", None) or [])]
        wiped = not in_league(cur_room) or (party and all(m.hp == 0 for m in party))
        if not p_battle and c_battle and getattr(cur, "battle_player", None) is not None:
            # 피드백: 챔피언 방 기록이 없고 목호 방에 'Golbat 0W0L' -> 방에 들어서자마자 라이벌이 걸어와 배틀이 시작돼
            # 바로 전 상태는 아직 목호 방. 배틀이 시작된 방은 지금 상태의 방
            lroom = cur_room if cur_room in LEAGUE_TYPES else room
            self._lead = (lroom, cur.battle_player.species)
            self._add("lead", lroom, cur.battle_player.species, "led")
        if not p_battle:
            self.flush()
            return out
        me, foe = getattr(prev, "battle_player", None), getattr(prev, "battle_enemy", None)
        # 쓰러짐: 전에 살아 있던 내 포켓몬이 지금 0
        before = {_key(m): m for m in (getattr(prev, "party", None) or []) if m.hp > 0}
        for m in party:
            if m.hp == 0 and _key(m) in before and foe is not None:
                self._add("room", room, m.species, "fainted")
                self._add("foe", foe.species, m.species, "fainted")
                out.append(f"{m.species} fainted to {foe.species}")
        # 쓰러뜨림: 상대가 살아 있었는데 지금 0 이거나 다른 상대로 바뀜 / 배틀이 끝남 (전멸이 아니면)
        if me is not None and foe is not None and foe.hp > 0 and me.hp > 0 and not wiped:
            nf = getattr(cur, "battle_enemy", None) if c_battle else None
            gone = (not c_battle) or nf is None or nf.hp == 0 or _key(nf) != _key(foe)
            if gone:
                self._add("room", room, me.species, "ko")
                self._add("foe", foe.species, me.species, "ko")
                out.append(f"{me.species} knocked out {foe.species}")
        if not c_battle:
            if self._lead and self._lead[0] in (room, cur_room):
                lr = self._lead[0]
                self._add("lead", lr, self._lead[1], "lost" if wiped else "won")
                out.append(f"{SHORT[lr]}: led with {self._lead[1]} and {'lost' if wiped else 'won'}")
            self._lead = None
        self.flush()
        return out

    # ---- 쓰기 -----------------------------------------------------------
    def room_bonus(self, room: str, species: str) -> float:
        """-2..+2: 이 방에서 잘 싸웠으면 +, 자꾸 쓰러졌으면 -; 선두로 이겼으면 +, 졌으면 -"""
        r = self.data.get("room", {}).get(room, {}).get(species, {})
        ko, fainted = r.get("ko", 0), r.get("fainted", 0)
        lead = self.data.get("lead", {}).get(room, {}).get(species, {})
        won, lost = lead.get("won", 0), lead.get("lost", 0)
        return 1.5 * (ko - fainted) / (ko + fainted + 2) + 0.5 * (won - lost) / (won + lost + 1)

    def foe_factor(self, foe: str, species: str) -> float:
        """0.5..2: 이 상대 종을 자주 쓰러뜨렸으면 크게, 이 상대에게 자주 쓰러졌으면 작게 (교체 점수에 곱한다)"""
        r = self.data.get("foe", {}).get(foe, {}).get(species, {})
        ko, fainted = r.get("ko", 0), r.get("fainted", 0)
        return 2 ** ((ko - fainted) / (ko + fainted + 2))

    def summary(self, limit: int = 5) -> str:
        """피드백 한 줄: 방마다 선두 전적"""
        parts = []
        for room, leads in self.data.get("lead", {}).items():
            if room not in SHORT:
                continue
            best = sorted(leads.items(), key=lambda kv: -kv[1].get("led", 0))[:2]
            parts.append(SHORT[room] + " " + ", ".join(
                f"{s.title()} {v.get('won', 0)}W{v.get('lost', 0)}L" for s, v in best))
        return "; ".join(parts[:limit])
