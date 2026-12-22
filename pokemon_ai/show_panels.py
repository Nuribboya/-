"""방송 화면의 판(패널)들을 그린다. 모두 '내용 -> 그림' 함수라서 무엇을 언제 보여 줄지는 show_story.py / show.py 가 정한다.
로봇은 따로 움직여야 해서 판에 그리지 않고 자리만 비워 둔다 (show.py 가 그 위에 올린다).

배치 (가로 1920 x 세로 H, H 는 창에 맞춰 1000~1080):
  왼쪽 240      탑: 로봇 4대가 배지 8개를 지나 챔피언 트로피까지 올라가는 순위판
  가운데        주인공 게임 (GBA 5배 = 1200x800)
  오른쪽 480    나머지 세 게임 (2배) + 안내 칸
  아래 1440     주인공 AI: 로봇, 말풍선(AI 의 실제 생각), 팀
글자는 휴대폰에서도 읽히게 24px 이상으로 한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from . import show_art as art
from .show_art import BOTS, CARD, GREEN, LINE, NAVY, PANEL, RED, SOFT, WHITE, YELLOW, font, mix

W, SIDE, FEAT_W, FEAT_H = 1920, 240, 1200, 800
RIGHT = SIDE + FEAT_W                     # 오른쪽 줄 시작 x
SMALL_W, NOTE_H = 480, 120
TAG_H = 34


def small_h(height: int, rows: int) -> int:
    """작은 게임 하나의 높이. 창이 낮으면 (작업 표시줄 등) 안내 칸이 늘 보이게 게임 아래쪽 몇 줄을 줄인다 (2배 확대라 짝수)"""
    return min(320, (height - NOTE_H) // max(1, rows) // 2 * 2)


@dataclass(frozen=True)
class Slot:
    """팀 한 칸"""
    species: int
    name: str
    level: int
    hp: int
    max_hp: int
    active: bool = False
    shiny: bool = False


@dataclass(frozen=True)
class Hero:
    """아래 판에 나올 주인공 정보"""
    game: int                 # 0부터
    name: str
    title: str                # 성격 이름
    status: str               # 지금 목표나 상황
    alert: bool               # True 면 노란 띠 (보스전)
    action: str               # 방금 고른 행동
    place: str
    place_short: str          # 긴 이름이 안 들어갈 때
    time: str
    thought: str
    team: tuple = field(default_factory=tuple)


# ---- 글자 -----------------------------------------------------------------------
def text_w(text: str, f) -> int:
    return round(f.getlength(text))


def put(d: ImageDraw.ImageDraw, xy, text: str, f, fill, anchor: str = "ls") -> None:
    d.text(xy, text, font=f, fill=fill, anchor=anchor)


def wrap(text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        while text_w(word, f) > width and len(word) > 1:      # 한 낱말이 줄보다 길면 자른다
            n = len(word)
            while n > 1 and text_w(word[:n], f) > width:
                n -= 1
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:n])
            word = word[n:]
        if cur and text_w(cur + " " + word, f) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return lines + ([cur] if cur else [])


def fit(text: str, kind: str, sizes, width: int, rows: int):
    """상자에 들어가는 가장 큰 글씨 (글꼴, 줄들). 제일 작아도 넘치면 끝을 ... 로"""
    for size in sizes:
        f = font(kind, size)
        lines = wrap(text, f, width)
        if len(lines) <= rows:
            return f, lines or [""]
    lines = lines[:rows]
    while lines[-1] and text_w(lines[-1] + "...", f) > width:
        lines[-1] = lines[-1][:-1].rstrip()
    lines[-1] += "..."
    return f, lines


def cut(text: str, f, width: int) -> str:
    if text_w(text, f) <= width:
        return text
    while text and text_w(text + "...", f) > width:
        text = text[:-1].rstrip()
    return text + "..."


def pixel_box(d: ImageDraw.ImageDraw, box, fill, step: int = 6) -> None:
    """모서리가 계단처럼 깎인 상자 (게임 글상자 느낌)"""
    x0, y0, x1, y1 = box
    d.rectangle((x0 + step, y0, x1 - step - 1, y1 - 1), fill)
    d.rectangle((x0, y0 + step, x1 - 1, y1 - step - 1), fill)


def slant(im: Image.Image, box, a: str, b: str, lean: int) -> None:
    """두 색이 비스듬히 만나는 배경 (썸네일과 같은 무늬)"""
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(im)
    d.rectangle((x0, y0, x1 - 1, y1 - 1), b)
    mid = (x0 + x1) // 2
    d.polygon([(x0, y0), (mid + lean, y0), (mid - lean, y1 - 1), (x0, y1 - 1)], a)


def paste(im: Image.Image, part: Image.Image | None, x: int, y: int) -> None:
    if part is not None:
        im.paste(part, (int(x), int(y)), part)


def hp_color(hp: int, most: int) -> str:
    k = hp / most if most else 0
    return GREEN if k > 0.5 else "#ffc23d" if k > 0.2 else RED


# ---- 탑 (순위판) -------------------------------------------------------------------
TOWER_TOP, TOWER_FLOOR = 142, 736
LANE_X, LANE_W, BOT_PX = 44, 48, 3
FLOOR = (TOWER_FLOOR - TOWER_TOP) / 9


def tower_y(progress: float) -> int:
    """이 진행도(0~9)에서 로봇 발이 닿는 높이"""
    return round(TOWER_FLOOR - max(0.0, min(9.0, progress)) * FLOOR)


def lane_x(i: int, n: int) -> int:
    return LANE_X + (4 - min(n, 4)) * LANE_W // 2 + i * LANE_W


def tower(n: int, hero: int, best: int) -> Image.Image:
    """로봇 없는 순위판. n = 게임 수, best = 가장 많은 배지 (그만큼 배지에 색이 들어온다)"""
    im = Image.new("RGB", (SIDE, FEAT_H), NAVY)
    d = ImageDraw.Draw(im)
    f = font("head", 25)
    put(d, (SIDE // 2, 34), f"{n} AIs RACE" if n > 1 else "AN AI'S ROAD", f, WHITE, "ms")   # 처음 온 사람이 바로 알게
    put(d, (SIDE // 2, 62), "TO CHAMPION", f, YELLOW, "ms")
    lanes = [lane_x(i, n) for i in range(min(n, 4))]
    x0, x1 = lanes[0], lanes[-1] + LANE_W - 1
    for i, x in enumerate(lanes):
        b = BOTS[i % 4]
        d.rectangle((x, TOWER_TOP, x + LANE_W - 1, FEAT_H - 1), mix(NAVY, b["bg2"], 0.42 if i == hero else 0.16))
        d.rectangle((x + 4, TOWER_FLOOR + 10, x + LANE_W - 5, FEAT_H - 8), b["B"] if i == hero else mix(NAVY, b["B"], 0.55))
        put(d, (x + LANE_W // 2, FEAT_H - 20), str(i + 1), font("head", 30), WHITE, "ms")
    for k in range(1, 10):
        y = tower_y(k)
        d.line((x0, y, x1, y), YELLOW if k == 9 else LINE, 3 if k == 9 else 2)
        if k <= 8:
            paste(im, art.badge(k - 1, 32, k <= best), 6, y - 16)
    cup = art.trophy(4)
    paste(im, cup, (x0 + x1 - cup.width) // 2, TOWER_TOP - cup.height - 6)
    d.rectangle((x0, TOWER_FLOOR, x1, TOWER_FLOOR + 2), LINE)
    return im


def pillar(i: int, on: bool = True) -> Image.Image:
    """로봇이 딛고 올라가는 기둥 (늘이고 줄여서 쓴다)"""
    return Image.new("RGB", (LANE_W - 28, 8), BOTS[i % 4]["bg2"] if on else "#3a4060")


def climber(i: int, face: str, step: int, on: bool = True) -> Image.Image:
    bot = art.robot(i, BOT_PX, face, step)
    return bot if on else Image.blend(Image.new("RGBA", bot.size, (0, 0, 0, 0)), bot, 0.45)


# ---- 작은 게임 위의 이름표 -----------------------------------------------------------
def tag(game: int, name: str, note: str, badges: int, alert: bool = False, width: int = SMALL_W - 3) -> Image.Image:
    b = BOTS[game % 4]
    im = Image.new("RGB", (width, TAG_H), YELLOW if alert else mix(b["bg"], NAVY, 0.25))
    d = ImageDraw.Draw(im)
    ink = NAVY if alert else WHITE
    d.rectangle((0, 0, 37, TAG_H), b["B"])
    put(d, (19, 26), str(game + 1), font("head", 24), WHITE, "ms")
    put(d, (46, 26), name, font("head", 23), ink)
    left = 46 + text_w(name, font("head", 23)) + 14
    right = width - 8
    if badges and not alert:
        f = font("bold", 27)
        put(d, (right, 27), str(badges), f, ink, "rs")
        right -= text_w(str(badges), f) + 26
        paste(im, art.badge(badges - 1, 22), right, 6)
        right -= 10
    f = font("bold", 26)
    put(d, (right, 26), cut(note, f, max(0, right - left)), f, ink if alert else SOFT, "rs")
    return im


# ---- 주인공 판 ---------------------------------------------------------------------
def hero_px(height: int) -> int:
    """주인공 로봇의 한 칸 크기"""
    return 8 if height >= 250 else 5


def hero_spot(height: int) -> tuple[int, int]:
    """주인공 로봇을 올릴 자리 (판 왼쪽 위 기준)"""
    return (SIDE - art.ROBOT_W * hero_px(height)) // 2, 14 if height >= 250 else 8


def hero(h: Hero, height: int, icons=None, width: int = SIDE + FEAT_W) -> Image.Image:
    """icons(종 번호) -> 32x32 그림 또는 None"""
    b = BOTS[h.game % 4]
    tall = height >= 250
    im = Image.new("RGB", (width, height), PANEL)
    slant(im, (0, 0, SIDE, height), b["bg2"], b["bg"], 34)
    d = ImageDraw.Draw(im)
    big = font("head", 40 if tall else 32)
    put(d, (SIDE // 2, height - (46 if tall else 36)), h.name, big, WHITE, "ms")
    put(d, (SIDE // 2, height - (16 if tall else 10)), f"AI {h.game + 1} - {h.title}", font("bold", 25), b["L"], "ms")

    x0, x1 = SIDE + 26, width - 16
    base = 38 if tall else 32
    # 윗줄: 지금 상황 (보스전이면 노란 띠) | 고른 행동 | 장소와 플레이 시간
    f = font("bold", 31)
    where = next((w for w in (h.place, h.place_short) if text_w(f"{w.upper()}   {h.time}", f) <= 470), h.place_short)
    right = cut("   ".join(s for s in (where.upper(), h.time) if s), f, 470)
    put(d, (x1, base), right, f, SOFT, "rs")
    room = x1 - x0 - text_w(right, f) - 30
    s = cut(h.status, f, room - 24)
    end = x0 + text_w(s, f)
    if h.alert:
        d.rectangle((x0, base - 30, end + 24, base + 8), YELLOW)
        put(d, (x0 + 12, base), s, f, NAVY)
        end += 24
    else:
        put(d, (x0, base), s, f, YELLOW)
    left = x0 + room - end - 34
    if h.action and left > 150:
        put(d, (end + 34, base), cut("> " + h.action.upper(), f, left), f, "#7fe0a0")

    # 말풍선: AI 가 실제로 한 생각
    top, tall_box = base + 14, 108 if tall else 96
    pixel_box(d, (x0, top, x1, top + tall_box), "#f7f8ff")
    for i in range(3):                       # 로봇 쪽을 가리키는 꼬리
        d.rectangle((x0 - 6 * (i + 1), top + 38 + i * 6, x0 - 6 * i + 6, top + 70 - i * 6), "#f7f8ff")
    words = h.thought or "..."
    f, lines = fit(words, "text", (44, 40, 36, 32), x1 - x0 - 44, 2)
    step = f.size + 4
    y = top + (tall_box - step * len(lines)) // 2 + round(f.size * 0.86)
    for ln in lines:
        put(d, (x0 + 22, y), ln, f, "#141c3f")
        y += step

    # 팀
    y0 = top + tall_box + (12 if tall else 8)
    card_h = height - y0 - (12 if tall else 8)
    gap = 10
    cw = (x1 - x0 - gap * 5) // 6
    for i in range(6):
        cx = x0 + i * (cw + gap)
        if i < len(h.team):
            _card(im, d, cx, y0, cw, card_h, h.team[i], b, icons if tall else None)
        else:
            d.rectangle((cx, y0, cx + cw - 1, y0 + card_h - 1), outline=LINE, width=2)
    return im


def _card(im, d, x: int, y: int, w: int, h: int, m: Slot, b: dict, icons) -> None:
    out = m.hp <= 0
    if m.active:
        d.rectangle((x - 3, y - 3, x + w + 2, y + h + 2), YELLOW)
    d.rectangle((x, y, x + w - 1, y + h - 1), "#3a2036" if out else CARD)
    icon = icons(m.species) if icons else None
    tx = x + 10
    if icon is not None:
        pic = icon.resize((64, 64), Image.NEAREST)
        if out:
            pic = Image.blend(Image.new("RGBA", pic.size, (0, 0, 0, 0)), pic, 0.4)
        paste(im, pic, x + 2, y + (h - 14 - 64) // 2)
        tx = x + 68
    room = x + w - 8 - tx
    ink = "#c99aa8" if out else WHITE
    if h >= 70:
        f, lines = fit(m.name.upper(), "bold", (27, 25, 23, 21), room, 1)
        put(d, (tx, y + 33), lines[0], f, YELLOW if m.shiny else ink)
        f = font("bold", 33)
        if out:
            put(d, (tx, y + 68), "OUT", f, RED)
        else:
            put(d, (tx, y + 68), f"Lv {m.level}", f, b["L"])
    else:
        f = font("bold", 27)
        lv = "OUT" if out else str(m.level)
        put(d, (x + w - 8, y + 28), lv, f, RED if out else b["L"], "rs")
        put(d, (tx, y + 28), cut(m.name.upper(), f, room - text_w(lv, f) - 8), f, ink)
    bar = 10
    d.rectangle((x + 8, y + h - bar - 7, x + w - 9, y + h - 8), NAVY)
    k = max(0.0, min(1.0, m.hp / m.max_hp if m.max_hp else 0))
    if k > 0:
        d.rectangle((x + 8, y + h - bar - 7, x + 8 + max(3, round((w - 17) * k)), y + h - 8), hp_color(m.hp, m.max_hp))


def dots(game: int, on: int) -> Image.Image:
    """생각하는 중 표시: 점 세 개 중 on 번째가 진하다"""
    b = BOTS[game % 4]
    im = Image.new("RGBA", (52, 14), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(3):
        d.rectangle((i * 18, 2, i * 18 + 9, 11), b["B"] if i == on else mix("#f7f8ff", b["B"], 0.35))
    return im


def dots_spot(height: int) -> tuple[int, int]:
    """말풍선 오른쪽 아래 (판 왼쪽 위 기준)"""
    return SIDE + FEAT_W - 16 - 62, (38 + 14 + 108 if height >= 250 else 32 + 14 + 96) - 20


# ---- 오른쪽 아래 안내 칸 --------------------------------------------------------------
def note(title: str, lines: list[str], height: int, width: int = SMALL_W, color: str = YELLOW, icon=None) -> Image.Image:
    """제목 한 줄 + 설명 한두 줄. icon = 왼쪽 그림"""
    im = Image.new("RGB", (width, height), PANEL)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, width, 3), LINE)
    x = 18
    if icon is not None and height >= 90:
        paste(im, icon, 14, (height - icon.height) // 2)
        x = 14 + icon.width + 14
    room = width - x - 12
    lines = [ln for ln in lines if ln]
    if height < 70:
        f, one = fit(title, "head", (24, 22, 20, 18), room, 1)
        put(d, (x, height // 2 + round(f.size * 0.36)), one[0], f, color)
        return im
    f, head = fit(title, "head", (30, 27, 24, 21, 19), room, 1)
    body = font("bold", 27 if len(lines) > 1 else 30)
    step = body.size + 5
    total = f.size + 8 + step * len(lines)
    y = (height - total) // 2 + round(f.size * 0.86)
    put(d, (x, y), head[0], f, color)
    y += 8 + round(body.size * 0.9)
    for ln in lines:
        put(d, (x, y), cut(ln, body, room), body, WHITE)
        y += step
    return im


def poll(question: str, yes: int, no: int, height: int, width: int = SMALL_W, is_open: bool = True) -> Image.Image:
    """보스전 예상 투표: 채팅에 YES / NO"""
    im = Image.new("RGB", (width, height), PANEL)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, width, 3), YELLOW)
    low = height < 86
    f, q = fit(question, "head", (26, 23, 21, 19, 17), width - 28, 1)
    put(d, (width // 2, height // 2 + 8 if height < 60 else 30), q[0], f, YELLOW, "ms")
    if height < 60:
        return im
    y0, total = 40, yes + no
    y1 = height - (8 if low else 36)
    k = yes / total if total else 0.5
    mid = 14 + round((width - 28) * max(0.24, min(0.76, k)))
    d.rectangle((14, y0, mid - 3, y1), "#1f8f52")
    d.rectangle((mid + 3, y0, width - 15, y1), "#b23b3b")
    f, by = font("head", 24), (y0 + y1) // 2 + 9
    put(d, (26, by), f"YES {yes}" if total else "YES", f, WHITE)
    put(d, (width - 27, by), f"{no} NO" if total else "NO", f, WHITE, "rs")
    if not low:
        put(d, (width // 2, height - 11), "Vote now: type YES or NO in chat" if is_open else "Votes are locked. Good luck!",
            font("bold", 25), SOFT, "ms")
    return im


# ---- 큰 알림 -----------------------------------------------------------------------
def banner(game: int, title: str, sub: str, face: str = "happy", picture=None, width: int = FEAT_W,
           height: int = 220, gold: bool = False) -> Image.Image:
    """게임 화면을 가로지르는 띠. picture = 오른쪽에 놓을 포켓몬/트레이너 그림. 폭이 좁으면 작은 게임용"""
    b, small = BOTS[game % 4], width < 700
    im = Image.new("RGB", (width, height), NAVY)
    edge = 5 if small else 12
    slant(im, (0, edge, width, height - edge), "#ffc21f" if gold else b["bg2"], "#c98a08" if gold else b["bg"], 14 if small else 30)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, width, edge - 1), WHITE)
    d.rectangle((0, height - edge, width, height), WHITE)
    px, pad = (4, 12) if small else (8, 26)
    bot = art.robot(game, px, face)
    paste(im, bot, pad, (height - bot.height) // 2)
    x0, x1 = pad * 2 + bot.width, width - pad
    if picture is not None:
        k = max(1, min((height - 28) // picture.height, 240 // picture.width))
        pic = picture.resize((picture.width * k, picture.height * k), Image.NEAREST)
        paste(im, pic, width - 30 - pic.width, height - 14 - pic.height)
        x1 = width - 30 - pic.width - 22
    f, lines = fit(title, "head", (40, 36, 32, 28, 25, 22) if small else (92, 84, 76, 68, 60, 54, 48, 42), x1 - x0, 1)
    ink, soft = (NAVY, "#3a2a00") if gold else (WHITE, YELLOW)
    if not sub:
        put(d, (x0, height // 2 + round(f.size * 0.36)), lines[0], f, ink)
        return im
    g, subs = fit(sub, "bold", (28, 26, 24) if small else (46, 42, 38, 34), x1 - x0, 1 if not small or height < 120 else 2)
    total = f.size + (g.size + 4) * len(subs)
    y = (height - total) // 2 + round(f.size * 0.84)
    put(d, (x0, y), lines[0], f, ink)
    y += round(f.size * 0.12)
    for ln in subs:
        y += g.size + 4
        put(d, (x0, y), ln, g, soft)
    return im
