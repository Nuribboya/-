"""방송 음악: 큰 화면에 나오는 게임의 장면에 맞춰 곡을 고른다. 소리는 에뮬레이터가 낸다 (gba_emu/src/sound.c).

- 평소 = calm, 보스전(관장, 사천왕, 챔피언, 라이벌, 전설) = boss. 이기거나 지거나 새 포켓몬이 생기면 짧은 효과음.
- 곡은 전부 직접 만든 것이다 (stream_assets/make_bgm_deep.py, make_scene_music.py). 에뮬레이터 창에서 M = 끄기, [ ] = 크기.
"""

from __future__ import annotations

from pathlib import Path

MUSIC = Path(__file__).resolve().parent / "show_assets" / "music"
EFFECT = {"badge": "win", "beat": "win", "champion": "win", "loss": "lose", "wipeout": "lose",
          "catch": "catch", "evolution": "catch", "shiny": "catch"}
CALM_AFTER = 3.0            # 초: 보스전이 끝난 것이 확실할 때 평소 곡으로 (카메라가 잠깐 다녀올 때 곡이 흔들리지 않게)
RETRY = 10.0                # 초: 소리 장치가 없거나 실패했을 때 다시 해 보는 간격


class Music:
    def __init__(self, link):
        self.link = link
        self.now = ""                 # 지금 트는 곡
        self.boss_at = -1e9           # 마지막으로 보스전이던 시각
        self.wait, self.trouble = -1e9, ""

    def _ask(self, line: str, t: float) -> bool:
        reply = self.link.batch([line.encode("utf-8") + b"\n"])[0]
        self.trouble = "" if reply.startswith("OK") else reply[4:]
        if self.trouble:
            self.wait = t + RETRY
        return not self.trouble

    def tick(self, hero, events: list, sound: dict | None, t: float) -> None:
        """hero = 큰 화면의 게임(Track), events = 이번에 생긴 사건, sound = STATE 의 소리 상태 (예전 exe 면 None)"""
        if sound is None or t < self.wait:
            return
        if self.now and not sound["device"]:
            self.now = ""                                     # 소리 장치가 사라졌다: 다시 틀게 한다
        mine = [e for e in events if e.game == hero.i and e.kind in EFFECT]
        ended = any(EFFECT[e.kind] != "catch" for e in mine)
        fight = hero.boss and not hero.lost                   # 진 뒤에도 전투 화면은 잠깐 남아 있다
        if fight:
            self.boss_at = t
        want = "boss" if fight else self.now if self.now == "boss" and not ended and t - self.boss_at < CALM_AFTER else "calm"
        if want != self.now:
            # 보스전 곡은 늘 처음부터, 평소 곡은 멈췄던 자리에서
            ok = self._ask(f"MUSIC {250 if want == 'boss' else 1500} {int(want == 'boss')} {MUSIC / want}.ogg", t)
            if not ok:
                return
            self.now = want
        if mine:
            best = max(mine, key=lambda e: e.rank)
            self._ask(f"SFX {MUSIC / EFFECT[best.kind]}.ogg", t)

    def report(self, sound: dict | None) -> str:
        if sound is None:
            return "off (old gbaemu.exe)"
        if self.trouble:
            return f"trouble: {self.trouble}"
        return f"{self.now or 'off'}, volume {sound['volume']}" + (" MUTED" if sound["muted"] else "")
