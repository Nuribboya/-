"""방송 화면 그림 재료: 글꼴, 로봇 캐릭터(표정 포함), 배지, 트로피, 그리고 사용자의 ROM 에서 그때그때 읽는 포켓몬/트레이너 그림.

로봇과 배지는 직접 그린 도트/도형이다 (stream_assets/promo 의 썸네일과 같은 캐릭터).
게임 그림은 저장소에 넣지 않는다. 에뮬레이터에 떠 있는 ROM 에서 읽어서 보여 주기만 한다.
"""

from __future__ import annotations

import math
import struct
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .rom import R

HERE = Path(__file__).resolve().parent
FONTS = {"head": HERE / "highlight_assets" / "BowlbyOne-Regular.ttf",       # 이름, 큰 제목
         "bold": HERE / "show_assets" / "BarlowCondensed-Bold.ttf",         # 숫자, 짧은 표시
         "text": HERE / "show_assets" / "BarlowCondensed-SemiBold.ttf"}     # 읽는 글

NAVY, PANEL, CARD, LINE = "#0b1026", "#131b3d", "#1c2654", "#2c3a78"
WHITE, SOFT, YELLOW, RED, GREEN = "#ffffff", "#b9c6f2", "#ffd23f", "#ff5a4d", "#5ddc78"

# 로봇마다: 밝은 색 L, 몸 B, 어두운 색 D, 눈 E, 배경 bg / bg2
BOTS = (
    dict(top="sprout", B="#3fbf5f", L="#a5f08a", D="#23814a", E="#d9ff8a", bg="#1d6b45", bg2="#2a8f58"),
    dict(top="flame", B="#ff7a2f", L="#ffc46b", D="#c24a16", E="#ffe27a", bg="#a83a18", bg2="#d6541f"),
    dict(top="dish", B="#3d9bff", L="#a8dcff", D="#2160b8", E="#9ff3ff", bg="#1b4c9c", bg2="#2a6bd0"),
    dict(top="bolt", B="#b45cff", L="#e2b8ff", D="#7430b8", E="#ffd6ff", bg="#5a2496", bg2="#7d38c9"),
)
_TOPS = {
    "sprout": ("...LL....LL.....", "...LBL..LBL.....", "....OBLLBO......", "......OO........"),
    "flame": (".......Y........", "......YLY.......", ".....YLLLY......", "......OLO......."),
    "dish": ("..O.......O.....", "..OLO...OLO.....", "...OLLLLLO......", "......OO........"),
    "bolt": (".......OO.......", ".....OYYO.......", ".......OYYO.....", "......OYO......."),
}
_BODY = ("..OOOOOOOOOOO...", ".OBLLLLLLLLLBO..", ".OBfffffffffBO..", ".OBfffffffffBO..", ".OBfffffffffBO..",
         ".OBfffffffffBO..", ".ODBBBBBBBBBDO..", "..OOOOOOOOOOO...", "...OBBBBBBBBO...", "..OBBOOOOOOOOO..",
         "..OBBOGGGGGGGO..", "..OBBOGSSSSGYO..", "..ODBOGSSSSGYO..", "..ODDOGGGGGGGO..", "...OOOOOOOOOOO..")
_LEGS = (("...OBBO..OBBO...", "..ODDO...ODDO...", "..OOOO...OOOO..."),
         ("..OBBO....OBBO..", ".ODDO......ODDO.", ".OOO........OOO."))
_FACES = {   # 얼굴 창 9 x 4 칸 (E = 눈)
    "normal": ("FFFFFFFFF", "FFEEFFEEF", "FFEEFFEEF", "FFFFFFFFF"),
    "blink": ("FFFFFFFFF", "FFFFFFFFF", "FFEEFFEEF", "FFFFFFFFF"),
    "think": ("FFFEEFFEE", "FFFEEFFEE", "FFFFFFFFF", "FFFFFFFFF"),
    "happy": ("FFFFFFFFF", "FEFFFFFEF", "EFEFFFEFE", "FFFFFFFFF"),
    "dizzy": ("EFEFFFEFE", "FEFFFFFEF", "EFEFFFEFE", "FFFFFFFFF"),
    "fight": ("FEFFFFFEF", "FEEFFFEEF", "FFEFFFEFF", "FFFFFFFFF"),
    "worry": ("FFFFFFFFF", "FEEFFFEEF", "FEEFFFEEF", "FFFFEFFFF"),
}
_CUP = (".OOOOOOOOOOOO...", ".OYYLLYYYYYDO...", "OOYLLYYYYYYDOO..", "O.OLYYYYYYDO.O..", "O.OLYYYYYYDO.O..",
        "OOOYYYYYYYDOOO..", "...OYYYYYDO.....", "....OYYYDO......", ".....OYDO.......", ".....OYDO.......",
        "....OYYYDO......", "...OOOOOOOO.....", "...OLYYYYDO.....", "...OOOOOOOO.....")
_CROWN = ("Y..Y..Y", "YYYYYYY", "YLYLYLY", "YYYYYYY")
ROBOT_W, ROBOT_H = 16, 22     # 칸


def rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def mix(a: str, b: str, k: float) -> str:
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * k) for x, y in zip(rgb(a), rgb(b)))


@lru_cache(maxsize=256)
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS[kind]), size)


def _pixels(rows, pal: dict, px: int) -> Image.Image:
    im = Image.new("RGBA", (len(rows[0]), len(rows)), (0, 0, 0, 0))
    put = im.load()
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != ".":
                put[x, y] = (*rgb(pal[ch]), 255)
    return im.resize((im.width * px, im.height * px), Image.NEAREST)


@lru_cache(maxsize=256)
def robot(i: int, px: int, face: str = "normal", step: int = 0) -> Image.Image:
    """AI i (0부터) 의 로봇. px = 한 칸의 픽셀 수, step 0/1 = 걷는 다리 모양"""
    bot = BOTS[i % len(BOTS)]
    rows = list(_TOPS[bot["top"]]) + list(_BODY) + list(_LEGS[step % 2])
    for n, line in enumerate(_FACES[face]):
        rows[6 + n] = rows[6 + n].replace("f" * 9, line)
    return _pixels(rows, {"O": NAVY, "F": PANEL, "G": "#e8ecf7", "S": "#7fe0a0", "Y": YELLOW,
                          **{k: bot[k] for k in "BLDE"}}, px)


@lru_cache(maxsize=16)
def trophy(px: int) -> Image.Image:
    return _pixels(_CUP, {"O": NAVY, "Y": "#ffc928", "L": "#fff3b0", "D": "#d98a0b"}, px)


@lru_cache(maxsize=16)
def crown(px: int) -> Image.Image:
    return _pixels(_CROWN, {"Y": YELLOW, "L": "#ff7a2f"}, px)


BADGES = (("rock", "#b9bfcc"), ("drop", "#4aa8ff"), ("sun", "#ffb02e"), ("flower", "#7ddc6a"),
          ("heart", "#ff6fae"), ("ring", "#ffd23f"), ("fire", "#ff6a3d"), ("leaf", "#46b765"))


@lru_cache(maxsize=64)
def badge(i: int, size: int, on: bool = True) -> Image.Image:
    """체육관 배지 i (0부터) 를 뜻하는 단순한 도형"""
    shape, color = BADGES[i]
    n = size * 4
    im = Image.new("RGBA", (n, n), (*rgb(color), 0))
    d = ImageDraw.Draw(im)
    fill = (*rgb(color if on else "#3a4678"), 255)
    c, r = n / 2, n * 0.44

    def star(points: int, inner: float):
        d.polygon([(c + (r if k % 2 == 0 else r * inner) * math.sin(math.pi * k / points),
                    c - (r if k % 2 == 0 else r * inner) * math.cos(math.pi * k / points)) for k in range(points * 2)], fill)

    if shape == "rock":
        d.polygon([(c + r * math.cos(math.pi * (k + .5) / 4), c + r * math.sin(math.pi * (k + .5) / 4)) for k in range(8)], fill)
    elif shape == "drop":
        d.ellipse((c - r * .72, c - r * .42, c + r * .72, c + r), fill)
        d.polygon([(c, c - r), (c + r * .62, c - r * .02), (c - r * .62, c - r * .02)], fill)
    elif shape == "sun":
        star(8, .68)
    elif shape == "flower":
        for k in range(8):
            a = math.pi * k / 4
            x, y = c + r * .62 * math.cos(a), c + r * .62 * math.sin(a)
            d.ellipse((x - r * .34, y - r * .34, x + r * .34, y + r * .34), fill)
        d.ellipse((c - r * .5, c - r * .5, c + r * .5, c + r * .5), fill)
    elif shape == "heart":
        d.ellipse((c - r, c - r * .85, c + r * .06, c + r * .2), fill)
        d.ellipse((c - r * .06, c - r * .85, c + r, c + r * .2), fill)
        d.polygon([(c - r * .93, c - r * .1), (c + r * .93, c - r * .1), (c, c + r)], fill)
    elif shape == "ring":
        d.ellipse((c - r, c - r, c + r, c + r), fill)
        d.ellipse((c - r * .5, c - r * .5, c + r * .5, c + r * .5), (*rgb(PANEL), 255))
        d.ellipse((c - r * .26, c - r * .26, c + r * .26, c + r * .26), fill)
    elif shape == "fire":
        d.polygon([(c, c - r), (c + r * .5, c - r * .2), (c + r * .85, c - r * .5), (c + r * .8, c + r * .45), (c, c + r),
                   (c - r * .8, c + r * .45), (c - r * .85, c - r * .5), (c - r * .5, c - r * .2)], fill)
    else:
        d.polygon([(c, c - r), (c + r * .8, c), (c + r * .35, c + r * .75), (c, c + r), (c - r * .35, c + r * .75), (c - r * .8, c)], fill)
        d.line((c, c - r * .5, c, c + r), (*rgb(PANEL), 255), max(2, int(n * .06)))
    return im.resize((size, size), Image.LANCZOS)


# ---- 사용자의 ROM 에서 읽는 그림 --------------------------------------------------
# 주소: rom.py. 구조: include/graphics.h CompressedSpriteSheet {data, size, tag} 8바이트,
# include/battle.h struct Trainer 40바이트 (+0x03 trainerPic), 아이콘은 압축 없는 4bpp 32x32 두 장
ICON_TABLE, ICON_PAL_INDEX, ICON_PALS = R.ICON_TABLE, R.ICON_PAL_INDEX, R.ICON_PALS
FRONT_PICS, FRONT_PALS = R.FRONT_PICS, R.FRONT_PALS
TRAINER_PICS, TRAINER_PALS, TRAINERS = R.TRAINER_PICS, R.TRAINER_PALS, R.TRAINERS


def lz77(data: bytes) -> bytes:
    """GBA BIOS LZ77 (첫 바이트 0x10, 그다음 3바이트가 풀린 크기)"""
    if len(data) < 4 or data[0] != 0x10:
        raise ValueError("not LZ77 data")
    size, out, pos = data[1] | data[2] << 8 | data[3] << 16, bytearray(), 4
    if size > 0x10000:
        raise ValueError("LZ77 data too large")
    while len(out) < size:
        flags = data[pos]
        pos += 1
        for bit in range(7, -1, -1):
            if len(out) >= size:
                break
            if flags >> bit & 1:
                a, b = data[pos], data[pos + 1]
                pos += 2
                back = ((a & 15) << 8 | b) + 1
                for _ in range((a >> 4) + 3):
                    out.append(out[-back])
            else:
                out.append(data[pos])
                pos += 1
    return bytes(out[:size])


def tiles_4bpp(data: bytes, palette: bytes, w: int, h: int) -> Image.Image:
    """8x8 타일이 왼쪽 위부터 줄지어 있는 4bpp 그림 (w, h = 타일 수). 0번 색은 투명"""
    colors = [(0, 0, 0, 0)]
    for c in struct.unpack("<16H", palette[:32])[1:]:
        r, g, b = c & 31, c >> 5 & 31, c >> 10 & 31
        colors.append((r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2, 255))
    im = Image.new("RGBA", (w * 8, h * 8), (0, 0, 0, 0))
    put = im.load()
    for i in range(w * h * 32):
        t = i // 32
        x, y = (t % w) * 8 + (i % 4) * 2, (t // w) * 8 + i % 32 // 4
        put[x, y], put[x + 1, y] = colors[data[i] & 15], colors[data[i] >> 4]
    return im


class RomArt:
    """read(주소, 길이) 로 게임 그림을 읽는다. 못 읽으면 None (화면은 글자만으로도 된다)."""

    def __init__(self, read):
        self.read, self.cache = read, {}

    def _get(self, key, make):
        if key not in self.cache:
            try:
                self.cache[key] = make()
            except Exception:
                self.cache[key] = None
        return self.cache[key]

    def _ptr(self, addr: int) -> int:
        p = struct.unpack("<I", self.read(addr, 4))[0]
        if not 0x08000000 <= p < 0x0A000000:
            raise ValueError("bad ROM pointer")
        return p

    def _lz(self, addr: int, most: int) -> bytes:
        return lz77(self.read(self._ptr(addr), most) + bytes(64))

    def icon(self, species: int) -> Image.Image | None:
        def make():
            if not 0 < species < 440:
                return None
            pal = self.read(ICON_PALS + 32 * (self.read(ICON_PAL_INDEX + species, 1)[0] % 3), 32)
            return tiles_4bpp(self.read(self._ptr(ICON_TABLE + 4 * species), 512), pal, 4, 4)
        return self._get(("icon", species), make)

    def front(self, species: int) -> Image.Image | None:
        def make():
            if not 0 < species < 440:
                return None
            return self._crop(tiles_4bpp(self._lz(FRONT_PICS + 8 * species, 3000), self._lz(FRONT_PALS + 8 * species, 80), 8, 8))
        return self._get(("front", species), make)

    def trainer(self, number: int) -> Image.Image | None:
        def make():
            if not 0 < number < 743:
                return None
            pic = self.read(TRAINERS + 40 * number + 3, 1)[0]
            return self._crop(tiles_4bpp(self._lz(TRAINER_PICS + 8 * pic, 3000), self._lz(TRAINER_PALS + 8 * pic, 80), 8, 8))
        return self._get(("trainer", number), make)

    @staticmethod
    def _crop(im: Image.Image) -> Image.Image | None:
        box = im.getbbox()
        return im.crop(box) if box else None
