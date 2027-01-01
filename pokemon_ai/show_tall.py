"""세로 방송 화면 (1080 x 1920): 휴대폰으로 보는 유튜브 세로 라이브(쇼츠 피드)용. 보내는 일은 show_web.py 가 한다.

휴대폰에서는 위쪽에 버튼이, 아래쪽 3할에 채팅과 채널 이름이 화면을 덮는다. 그래서 꼭 봐야 하는 것은 가운데(y 147~1320)에 둔다:
  위 147       경주 트랙: 로봇 4대가 트로피를 향해 간다 (가려져도 되는 장식)
  147~345     큰 글씨 한마디: 지금 무슨 일인지, 보스전 투표, 채팅으로 할 수 있는 일
  345~600     로봇과 말풍선 (AI 의 실제 생각)
  600~1320    주인공 게임 (가로 꽉 차게)
  1320~1560   나머지 세 게임
  1560~1710   팀, 그 아래는 채팅이 잘 읽히게 비워 둔다
모든 자리가 3의 배수라서 720 x 1280 으로 줄여 쓰면 게임 화면이 정확히 3배, 1배가 되어 가장 또렷하다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

from PIL import Image, ImageDraw

from . import show_art as art, show_panels as panels
from .show_art import BOTS, CARD, LINE, NAVY, PANEL, RED, SOFT, WHITE, YELLOW, font, mix
from .rom import R
from .show_canvas import Alerts
from .show_panels import cut, fit, hp_color, paste, pixel_box, put, slant, text_w, wrap
from .show_story import KINDS, Track, champions, goal, leader, nice_name, notes
from .show_web import PageCanvas

W, H = 1080, 1920
RACE_H = 147
HEAD_Y, HEAD_H = 147, 198
MIND_Y, MIND_H = 345, 255
GAME_Y, GAME_H = 600, 720
ROW_Y, SMALL_W, SMALL_H = 1320, 360, 240
TEAM_Y, TEAM_H = 1560, 150
FOOT_Y = 1710
FACE_W = 204                 # 말풍선 왼쪽 로봇 칸
SLIDE = 650                  # ms: 카메라가 바뀔 때 화면이 움직이는 시간
HERO_SECONDS, NOTE_SECONDS = 10.0, 8.0


@dataclass(frozen=True)
class Head:
    """큰 글씨 한마디"""
    title: str
    sub: str = ""
    top: str = "4 AIs RACE TO BEAT POKÉMON"
    game: int = 0             # 배경색의 주인
    alert: bool = False       # 노란 배경 (보스전)
    votes: tuple = ()         # (YES 수, NO 수): 아래 줄 대신 투표 막대


def one_line(parts) -> str:
    """여러 줄을 한 줄로. 문장이 끝난 자리가 아니면 점으로 나눈다"""
    out = ""
    for p in filter(None, parts):
        out += (" " if out[-1] in ".!?" else " · ") + p if out else p
    return out


def mission(k: Track) -> Head:
    """주인공이 지금 무엇을 하려는지 한마디"""
    st, me = k.st, k.name
    if k.record and not k.boss:
        return Head(f"{me} BEAT THE GAME!", f"Champion after {k.record}", game=k.i)
    if k.paused:
        return Head(f"{me} IS PAUSED", game=k.i)
    if st is None or st.in_intro:
        return Head(f"{me} STARTS A NEW GAME", "No human is playing.", game=k.i)
    if k.boss:
        so_far = "One chance to catch it" if k.boss.kind == "legend" else "" if not k.sure else \
            f"Try {k.losses + k.wins + 1}" if k.losses + k.wins else "First try!"
        left = f"{sum(m.hp > 0 for m in st.party)} vs {st.foe_left[0]} Pokémon left" if st.foe_left and st.foe_left[1] else ""
        return Head(f"{me} vs {k.boss.name}", one_line((so_far, left)), game=k.i, alert=True)
    if k.shiny:
        return Head("A SHINY POKÉMON!", f"{me} found a 1 in 8,192 Pokémon", game=k.i, alert=True)
    aim = goal(st, k.gyms, k.plan)
    have = f"{k.badges} of 8 badges"
    boss = aim[5:].upper() if aim.startswith("Beat ") else ""
    lost = k.store.losses(k.i, boss, k.gyms) if KINDS.get(boss) == "leader" else 0
    return Head(f"{me}: {aim.upper()}", f"0 for {lost} against {nice_name(boss)}. {have}." if lost else f"{have} so far", game=k.i)


# ---- 그림 (모두 '내용 -> 그림') ------------------------------------------------------
TRACK_X, STEP, GROUND, BOT_GAP = 54, 105, 93, 54


def track_x(progress: float) -> int:
    """이 진행도(0~9)에 해당하는 트랙 위의 자리"""
    return round(TRACK_X + max(0.0, min(9.0, progress)) * STEP)


def line_up(progress: list[float]) -> list[int]:
    """로봇마다 가운데 x. 나란히 있으면 서로 가리지 않게 조금씩 벌려 세운다 (앞뒤 순서는 그대로)"""
    order = sorted(range(len(progress)), key=lambda i: (progress[i], i))
    x = [float(track_x(progress[i])) for i in order]
    for _ in range(60):
        for a in range(len(x) - 1):
            short = BOT_GAP - (x[a + 1] - x[a])
            if short > 0:
                x[a] -= short / 2
                x[a + 1] += short / 2
        x[0] = max(x[0], 30.0)
        x[-1] = min(x[-1], W - 30.0)
    return [round(x[order.index(i)] / 3) * 3 for i in range(len(progress))]


def race(best: int) -> Image.Image:
    """로봇 없는 경주 트랙. best = 가장 많은 배지 (그만큼 배지에 색이 들어온다)"""
    im = Image.new("RGB", (W, RACE_H), "#101a40")
    d = ImageDraw.Draw(im)
    for x, y in ((66, 18), (171, 45), (312, 15), (441, 39), (588, 21), (717, 48), (855, 24), (1035, 57), (243, 66), (930, 9)):
        d.rectangle((x, y, x + 5, y + 5), LINE)
    d.rectangle((0, GROUND, W, RACE_H), mix(NAVY, LINE, 0.5))
    d.rectangle((0, GROUND, W, GROUND + 2), mix(LINE, WHITE, 0.35))
    for k in range(1, 9):
        x = track_x(k)
        d.rectangle((x - 1, GROUND, x + 1, GROUND + 12), mix(LINE, WHITE, 0.35))
        paste(im, art.badge(k - 1, 39, k <= best), x - 19, GROUND + 9)
    cup = art.trophy(6)
    paste(im, cup, track_x(9) - cup.width // 2 + 12, GROUND - cup.height + 30)
    return im


def head(h: Head) -> Image.Image:
    b = BOTS[h.game % 4]
    im = Image.new("RGB", (W, HEAD_H), NAVY)
    d = ImageDraw.Draw(im)
    put(d, (W // 2, 41), h.top, font("head", 36), YELLOW if h.votes else SOFT, "ms")       # É 의 점까지 들어가게
    top, bottom = 51, HEAD_H
    slant(im, (0, top, W, bottom), YELLOW if h.alert else b["bg2"], "#ffb01f" if h.alert else b["bg"], 24)
    ink, soft = (NAVY, "#4a3300") if h.alert else (WHITE, "#ffe9a8")
    f, line = fit(h.title, "head", (75, 69, 63, 57, 51, 45, 39), W - 54, 1)
    if not (h.sub or h.votes):
        put(d, (W // 2, (top + bottom) // 2 + round(f.size * 0.36)), line[0], f, ink, "ms")
        return im
    put(d, (W // 2, top + 42 + round(f.size * 0.36)), line[0], f, ink, "ms")
    if not h.votes:
        g, sub = fit(h.sub, "bold", (54, 51, 48, 45, 42), W - 54, 1)
        put(d, (W // 2, bottom - 18), sub[0], g, soft, "ms")
        return im
    yes, no = h.votes
    y0, y1, total = bottom - 60, bottom - 9, yes + no
    mid = 27 + round((W - 54) * max(0.22, min(0.78, yes / total if total else 0.5)))
    d.rectangle((21, y0 - 6, W - 22, y1 + 6), NAVY)
    d.rectangle((27, y0, mid - 3, y1), "#1f9a57")
    d.rectangle((mid + 3, y0, W - 28, y1), "#c23c3c")
    g = font("head", 39)
    put(d, (45, y1 - 12), f"YES {yes}" if total else "YES", g, WHITE)
    put(d, (W - 46, y1 - 12), f"{no} NO" if total else "NO", g, WHITE, "rs")
    return im


def fit_box(text: str, kind: str, sizes, width: int, height: int):
    """상자에 들어가는 가장 큰 글씨 (글꼴, 줄들, 줄 간격)"""
    for size in sizes:
        f, step = font(kind, size), round(size * 1.08)
        lines = wrap(text, f, width)
        if len(lines) * step <= height:
            for w in range(width - 24, width // 2, -24):       # 마지막 줄에 한 단어만 남지 않게 줄 길이를 고르게
                even = wrap(text, f, w)
                if len(even) > len(lines) or any(text_w(ln, f) > w for ln in even):
                    break
                lines = even
            return f, lines, step
    lines = lines[:height // step]
    lines[-1] = cut(lines[-1] + " " + "." * 60, f, width)
    return f, lines, step


def mind(h: panels.Hero, first: bool = False) -> Image.Image:
    """로봇 자리 + 행동과 장소 + 말풍선. first = 단독 선두 (왕관)"""
    b = BOTS[h.game % 4]
    im = Image.new("RGB", (W, MIND_H), PANEL)
    slant(im, (0, 0, FACE_W, MIND_H), b["bg2"], b["bg"], 30)
    d = ImageDraw.Draw(im)
    f, line = fit(h.name, "head", (39, 36, 33, 30), FACE_W - 12, 1)
    put(d, (FACE_W // 2, MIND_H - 12), line[0], f, WHITE, "ms")
    if first:
        paste(im, art.crown(6), 6, 9)
    x0, x1 = FACE_W + 27, W - 18
    f = font("bold", 42)
    where = cut((h.place_short or h.place).upper(), f, 420)
    put(d, (x1, 43), where, f, SOFT, "rs")
    room = x1 - x0 - text_w(where, f) - 24
    if h.action and room > 120:
        put(d, (x0, 43), cut("> " + h.action.upper(), f, room), f, "#7fe0a0")
    top, bottom = 60, MIND_H - 12
    pixel_box(d, (x0, top, x1, bottom), "#f7f8ff")
    for i in range(3):                       # 로봇 쪽을 가리키는 꼬리
        d.rectangle((x0 - 6 * (i + 1), top + 48 + i * 6, x0 - 6 * i + 6, top + 84 - i * 6), "#f7f8ff")
    f, lines, step = fit_box(h.thought or "...", "text", (66, 60, 57, 54, 51, 48, 45, 42), x1 - x0 - 42, bottom - top - 12)
    y = (top + bottom - step * len(lines)) // 2 + round(f.size * 0.86)
    for ln in lines:
        put(d, (x0 + 21, y), ln, f, "#141c3f")
        y += step
    return im


def tag(game: int, name: str, badges: int, first: bool) -> Image.Image:
    """작은 게임 위의 이름표. first = 단독 선두"""
    b = BOTS[game % 4]
    im = Image.new("RGB", (SMALL_W - 3, 45), mix(b["bg"], NAVY, 0.2))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 44, 45), b["B"])
    put(d, (22, 34), str(game + 1), font("head", 33), WHITE, "ms")
    f, line = fit(name, "head", (32, 30, 28, 26), 178, 1)
    put(d, (54, 34), line[0], f, WHITE)
    if first:
        paste(im, art.crown(4), 54 + text_w(line[0], f) + 10, 13)
    f = font("bold", 42)
    put(d, (im.width - 9, 37), str(badges), f, WHITE, "rs")
    paste(im, art.badge(max(0, badges - 1), 33, badges > 0), im.width - 9 - text_w(str(badges), f) - 41, 6)
    return im


def label(text: str, alert: bool) -> Image.Image:
    """작은 게임 아래쪽의 한마디 (보스전, AI 꺼짐)"""
    f, line = fit(text, "head", (30, 27, 24, 21), SMALL_W - 27, 1)
    im = Image.new("RGB", (SMALL_W - 3, 42), YELLOW if alert else PANEL)
    put(ImageDraw.Draw(im), (im.width // 2, 32), line[0], f, NAVY if alert else SOFT, "ms")
    return im


def team(game: int, slots: tuple, icons=None) -> Image.Image:
    """포켓몬 여섯 칸: 그림, 레벨, 체력"""
    b = BOTS[game % 4]
    im = Image.new("RGB", (W, TEAM_H), NAVY)
    d = ImageDraw.Draw(im)
    w, h = 172, TEAM_H - 18
    for i in range(6):
        x, y = 9 + i * (w + 6), 9
        if i >= len(slots):
            d.rectangle((x, y, x + w - 1, y + h - 1), outline=LINE, width=3)
            continue
        m = slots[i]
        out = m.hp <= 0
        if m.active:
            d.rectangle((x - 4, y - 4, x + w + 3, y + h + 3), YELLOW)
        d.rectangle((x, y, x + w - 1, y + h - 1), "#3a2036" if out else CARD)
        icon = icons(m.species) if icons else None
        if icon is not None:
            pic = icon.resize((96, 96), Image.NEAREST)
            if out:
                pic = Image.blend(Image.new("RGBA", pic.size, (0, 0, 0, 0)), pic, 0.4)
            paste(im, pic, x, y + 9)
        else:
            f, line = fit(m.name.upper(), "bold", (36, 33, 30, 27, 24), w - 15, 1)
            put(d, (x + 9, y + 42), line[0], f, WHITE)
        put(d, (x + w - 9, y + 90), "OUT" if out else str(m.level), font("bold", 45 if out else 57), RED if out else YELLOW if m.shiny else WHITE, "rs")
        if not out:
            put(d, (x + w - 9, y + 38), "LV", font("bold", 30), b["L"], "rs")
        d.rectangle((x + 9, y + h - 24, x + w - 10, y + h - 10), NAVY)
        k = max(0.0, min(1.0, m.hp / m.max_hp if m.max_hp else 0))
        if k > 0:
            d.rectangle((x + 9, y + h - 24, x + 9 + max(4, round((w - 19) * k)), y + h - 10), hp_color(m.hp, m.max_hp))
    return im


def foot() -> Image.Image:
    """채팅이 덮는 곳: 글자 없이 어둡게"""
    im = Image.new("RGB", (W, H - FOOT_Y), NAVY)
    d = ImageDraw.Draw(im)
    dim = mix(NAVY, LINE, 0.28)
    for y in range(24, im.height, 48):
        for x in range(24 + (y // 48 % 2) * 48, W, 96):
            d.rectangle((x, y, x + 5, y + 5), dim)
    return im


# ---- 배치 -------------------------------------------------------------------------
class Tall:
    def __init__(self, director, web):
        self.d, self.web, self.canvas = director, web, PageCanvas(web)
        self.alerts = Alerts()
        self.joined, self.hero = 0, -1               # 마지막으로 처음부터 그렸을 때의 web.joined
        self.climb: dict[int, float] = {}
        self.telling, self.turn_at = False, -1e9     # 큰 글씨: 지금 안내 차례인지, 차례가 바뀌는 시각
        self.page_no, self.page = -1, None

    def tick(self, hero: int, t: float, meter: bool) -> None:
        if not self.web.pages:                       # 아무도 안 보고 있으면 그리지 않는다
            self.joined = 0
            return
        c = self.canvas
        if self.joined != self.web.joined:
            self.joined, self.hero, self.climb = self.web.joined, -1, {}
            c.begin(W, H)
            self.alerts.reset()
            c.image("foot", "foot", foot, 0, FOOT_Y, 1)
        ms = 0 if self.hero < 0 else SLIDE
        moved, self.hero = hero != self.hero, hero
        if moved:                                    # 주인공이 바뀌면 주인공 이야기부터
            self.telling, self.turn_at = False, t + HERO_SECONDS
        self._games(hero, moved, ms, t)
        self._race(t)
        h, n = self._headline(t, meter), len(self.d.tracks)
        if len(champions(self.d.tracks)) == n > 1 and h.top == Head.top:
            h = replace(h, top=f"ALL {n} AIs BEAT POKÉMON {R.title.upper()}")
        c.image("head", h, lambda: head(h), 0, HEAD_Y, 5)
        self._mind(self.d.tracks[hero], t, leader(self.d.tracks) == hero)
        c.flush()

    def _games(self, hero: int, moved: bool, ms: int, t: float) -> None:
        c, ks = self.canvas, self.d.tracks
        slots, first = self.d.slots(hero), leader(ks)
        pad = (W - SMALL_W * len(slots)) // 2
        spot = lambda n: pad + n * SMALL_W
        c.view(hero, 0, GAME_Y, W, GAME_H, 3, ms)
        for k in ks:
            if k.i in slots:
                c.view(k.i, spot(slots.index(k.i)), ROW_Y, SMALL_W, SMALL_H, 2, ms)
            elif k.i != hero:
                c.view(k.i, 0, 0, 0, 0, 1, 0)
        if moved:
            self.alerts.clear_small(c)
            for k in ks:
                c.drop(f"tag{k.i}")
                c.drop(f"label{k.i}")
        for n, i in enumerate(slots):
            k = ks[i]
            c.image(f"tag{i}", (k.badges, i == first, n), lambda: tag(i, k.name, k.badges, i == first), spot(n), ROW_Y, 6, ms)
            text, alert = k.note()
            if alert or k.paused or not k.on:
                c.image(f"label{i}", (text, alert, n), lambda: label(text, alert), spot(n), ROW_Y + SMALL_H - 42, 6, ms)
            else:
                c.drop(f"label{i}")
        self.alerts.draw(c, hero, slots, t, self.d.picture, (0, GAME_Y + 249, W, 222),
                         lambda n: (spot(n), ROW_Y + 72, SMALL_W - 3, 126))

    def _race(self, t: float) -> None:
        c, ks = self.canvas, self.d.tracks[:4]
        best = max(k.badges for k in ks)
        c.image("race", best, lambda: race(best), 0, 0, 1)
        w, h = art.ROBOT_W * 3, art.ROBOT_H * 3
        y = GROUND - h + 3
        for k, mid in zip(ks, line_up([k.progress for k in ks])):
            i, name, x = k.i, f"run{k.i}", mid - w // 2
            old = c.spot.get(name) if name in c.have else None
            if old and old[0] != x:
                self.climb[i] = t + 1.8
            going = self.climb.get(i, 0) > t
            step = int(t * 5) % 2 if going else 0
            face = "happy" if going else k.face(t)
            c.image(name, (face, step), lambda: art.robot(i, 3, face, step), old[0] if old else x, y, 2)
            c.move(name, x, y, w, h, 1600)

    def _mind(self, k: Track, t: float, first: bool) -> None:
        c, d = self.canvas, self.d
        h = d.portrait(k)
        c.image("mind", (h.game, h.action, h.place, h.thought, first), lambda: mind(h, first), 0, MIND_Y, 5)
        face = d.live_face(k, t)
        px = 9
        c.image("face", (k.i, face), lambda: art.robot(k.i, px, face), (FACE_W - art.ROBOT_W * px) // 2 + 3, MIND_Y + 6, 7)
        if k.thinking and k.on and not k.paused:
            n = int(t / 0.4) % 3
            c.image("dots", (k.i, n), lambda: panels.dots(k.i, n), W - 84, MIND_Y + MIND_H - 33, 7)
        else:
            c.drop("dots")
        c.image("team", (k.i, h.team), lambda: team(k.i, h.team, d.icon(k)), 0, TEAM_Y, 5)

    # ---- 큰 글씨 ----
    def _headline(self, t: float, meter: bool) -> Head:
        d = self.d
        k = d.tracks[self.hero]
        if d.picked and t < d.picked[1]:
            n = d.picked[0]
            return Head(n.title, n.lines[0], "TYPE 1, 2, 3 OR 4 TO SWITCH", self.hero)
        says = d.talking(t)
        if says and not d.poll:
            return Head(says.title, " ".join(says.lines), game=says.icon[1])
        if d.poll:
            p = d.poll
            chat = d.chat.alive(time.time())
            q = f"WILL {d.tracks[p['game']].name} BEAT {p['boss']}?"
            if not chat:
                return Head(q, "Tell us in the chat!", game=p["game"])
            return Head(q, "", "VOTE: TYPE YES OR NO IN CHAT" if p["open"] else "VOTES ARE LOCKED. GOOD LUCK!", p["game"], votes=d.chat.tally(p["id"]))
        if t >= self.turn_at:                                           # 주인공 이야기와 안내를 번갈아
            self.telling = not self.telling
            self.turn_at = t + (NOTE_SECONDS if self.telling else HERO_SECONDS)
            if self.telling:
                pages = [n for n in notes(d.tracks, d.store, time.time(), d.chat.alive(time.time()), d.tips if meter else None, self.hero)
                         if not n.title.endswith(f"BEAT {R.title.upper()}")]       # 이 말은 늘 맨 윗줄에 있다
                self.page_no += 1
                self.page = pages[self.page_no % len(pages)] if pages else None
        if not self.telling or self.page is None or k.boss or k.shiny:
            return mission(k)
        n = self.page
        whole = one_line(n.lines)
        return Head(n.title, whole if text_w(whole, font("bold", 42)) <= W - 54 else n.lines[0] if n.lines else "", game=self.hero)
