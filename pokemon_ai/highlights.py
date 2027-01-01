"""하이라이트 자동 제작: 배지/전멸/포획/진화 순간의 화면을 에뮬레이터에서 받아 쇼츠용 세로 영상으로 만든다.

- Recorder: AI 프로세스 안. 순간을 알아채고 몇 초 뒤 에뮬레이터에 CLIP 을 보내 raw 폴더에 저장 (gba_emu 전용).
- watch(): START_ALL 이 띄우는 별도 프로세스. raw 를 하나씩 mp4 로 만들고 raw 는 지운다.
- 영상은 pokemon_ai_run/highlights/ 에 쌓인다. 올리는 건 사용자가 골라서 직접 한다.
- 영상 만들기에는 ffmpeg 가 필요하다 (windows\\HIGHLIGHT_SETUP.bat 이 imageio-ffmpeg 를 설치).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .bridge import BridgeError, EmulatorGone

from .rom import R

ASSETS = Path(__file__).resolve().parent / "highlight_assets"
CLIP_SECONDS = 110         # 에뮬레이터는 최근 2분을 갖고 있다
AFTER = 6.0                # 초: 순간이 지난 뒤 이만큼 더 담는다
MIN_GAP = 45.0             # 초: 같은 게임에서 연달아 너무 많이 만들지 않게
RAW_LIMIT = 1 << 30        # 영상 만들기가 멈춰 있으면(ffmpeg 없음 등) 원본이 이만큼 쌓인 뒤로는 저장하지 않는다
DONE_LIMIT = 10 << 30      # 완성 영상이 이만큼 쌓이면 멈추고 알린다 (사용자 영상은 지우지 않는다)
LEADERS = {"Boulder": "BROCK", "Cascade": "MISTY", "Thunder": "LT. SURGE", "Rainbow": "ERIKA", "Soul": "KOGA",
           "Marsh": "SABRINA", "Volcano": "BLAINE", "Earth": "GIOVANNI"}
GYMS = {"PewterCity": "BROCK", "CeruleanCity": "MISTY", "VermilionCity": "LT. SURGE", "CeladonCity": "ERIKA",
        "FuchsiaCity": "KOGA", "SaffronCity": "SABRINA", "CinnabarIsland": "BLAINE", "ViridianCity": "GIOVANNI"}

if R.name == "emerald":
    LEADERS = {"Stone": "ROXANNE", "Knuckle": "BRAWLY", "Dynamo": "WATTSON", "Heat": "FLANNERY", "Balance": "NORMAN", "Feather": "WINONA",
               "Mind": "TATE AND LIZA", "Rain": "JUAN"}
    GYMS = {"RustboroCity": "ROXANNE", "DewfordTown": "BRAWLY", "MauvilleCity": "WATTSON", "LavaridgeTown": "FLANNERY",
            "PetalburgCity": "NORMAN", "FortreeCity": "WINONA", "MossdeepCity": "TATE AND LIZA", "SootopolisCity": "JUAN"}


def gym_town(name: str) -> str:
    """체육관 맵이면 그 마을 ('LavaridgeTown_Gym_1F' -> 'LavaridgeTown'), 아니면 ''"""
    m = re.fullmatch(r"(\w+?)_Gym(?:_B?1F)?", str(name))
    return m.group(1) if m and m.group(1) in GYMS else ""


def folder(root: Path) -> Path:
    return Path(root) / "highlights"


def _size(d: Path, pattern: str) -> int:
    return sum(p.stat().st_size for p in d.glob(pattern)) if d.exists() else 0


def _gym_losses(gym_map: str) -> int:
    from . import guide
    return int(guide.GYM_LOSSES.get(gym_map, 0))


def _times(n: int) -> str:
    return "1 loss" if n == 1 else f"{n} losses"


class Moments:
    """이어지는 두 상태를 비교해 볼만한 순간을 알아챈다 (하이라이트와 방송 화면이 같이 쓴다).

    kind: champion, badge(leader, count), down(gym 또는 "", foe), evolution(before, species), catch(species, count),
    clutch(hp). rank 가 클수록 중요."""

    def __init__(self):
        self.prev = None

    def look(self, st) -> dict | None:
        party = list(st.party or [])
        owned = sum(bin(b).count("1") for b in (st.dex_owned or b""))
        now = {"badges": set(st.badges or []), "owned": owned, "clear": bool(st.game_clear),
               "party": [(m.species_id, m.nickname, m.level, m.species) for m in party],
               "down": bool(party) and all(m.hp == 0 for m in party), "battle": bool(st.in_battle),
               "kind": st.battle_kind if st.in_battle else "",
               "foe": st.battle_enemy.species if st.in_battle and st.battle_enemy else "",
               "up": sum(m.hp > 0 for m in party), "hp": sum(m.hp for m in party), "max": sum(m.max_hp for m in party)}
        old, self.prev = self.prev, now
        if old is None:
            return None
        if now["clear"] and not old["clear"]:
            return dict(kind="champion", rank=9)
        new = now["badges"] - old["badges"]
        if new:
            return dict(kind="badge", rank=8, leader=LEADERS.get(sorted(new)[0], "THE GYM"), gym=st.map_name,
                        count=len(now["badges"]))
        if now["down"] and not old["down"]:
            town = gym_town(st.map_name)
            gym = str(st.map_name) if town else ""
            return dict(kind="down", rank=6 if gym else 4, gym=gym, leader=GYMS.get(town, "") if gym else "",
                        foe=now["foe"] or old["foe"])
        if owned == old["owned"] + 1 and len(old["party"]) == len(now["party"]):
            for a, b in zip(old["party"], now["party"]):
                if a[0] != b[0] and b[2] >= a[2] and a[0]:
                    return dict(kind="evolution", rank=5, before=a[3], species=b[3], species_id=b[0])
        if owned == old["owned"] + 1:
            joined = now["party"][-1] if len(now["party"]) == len(old["party"]) + 1 else None
            name = joined[3] if joined else old["foe"]
            if name:
                return dict(kind="catch", rank=2, species=name, species_id=joined[0] if joined else 0, count=owned)
        if (old["battle"] and not now["battle"] and "trainer" in str(old["kind"]).lower() and len(party) >= 3
                and now["up"] == 1 and 0 < now["hp"] <= 0.12 * now["max"]):
            return dict(kind="clutch", rank=5, hp=now["hp"])
        return None


class Recorder:
    """after_action 뒤마다 observe(state). 어떤 오류도 게임 진행을 막지 않는다."""

    def __init__(self, bridge, workdir: Path):
        self.bridge, self.workdir = bridge, Path(workdir)
        self.root, self.game = self.workdir.parent, self.workdir.name
        m = re.search(r"(\d+)$", self.game)
        self.number = int(m.group(1)) if m else 1
        self.on = True
        self.moments = Moments()
        self.pending: dict | None = None
        self.last_at = 0.0

    def observe(self, st) -> None:
        if not self.on or getattr(st, "in_intro", False):
            return
        try:
            found = self._detect(st)
            # 순간이 겹치면 더 중요한 것 하나만 (체육관 승리 > 진화 > 포획)
            if found and (self.pending is None or found["rank"] > self.pending["rank"]):
                if found["rank"] >= 3 or time.time() - self.last_at > MIN_GAP:
                    self.pending = {**found, "due": time.time() + AFTER}
            if self.pending and time.time() >= self.pending["due"]:
                self._save()
        except EmulatorGone:
            raise
        except BridgeError as e:   # 예전 에뮬레이터: CLIP 명령을 모름
            self.on = False
            print(f"  [하이라이트] 이 에뮬레이터는 녹화를 지원하지 않습니다 (새 gbaemu.exe 필요): {e}")
        except Exception as e:
            self.pending = None
            print(f"  [하이라이트] 건너뜀: {type(e).__name__}: {e}")

    def _detect(self, st) -> dict | None:
        ev = self.moments.look(st)
        if ev is None:
            return None
        me, kind, rank = f"AI {self.number}", ev["kind"], ev["rank"]
        if kind == "champion":
            return dict(kind=kind, rank=rank, title="NEW CHAMPION!", sub=f"{me} beat the game")
        if kind == "badge":
            lost = _gym_losses(st.map_name)
            return dict(kind=kind, rank=rank, title=f"{me} BEAT {ev['leader']}!",
                        sub=f"after {_times(lost)}" if lost else f"badge number {ev['count']}")
        if kind == "down" and ev["gym"]:
            # 진 횟수는 전멸 대사 동안 기록되므로 저장할 때 다시 읽는다
            return dict(kind="gymloss", rank=rank, title=f"{ev['leader']} WINS", sub=f"{me} lost the gym battle", gym=ev["gym"])
        if kind == "down":
            return dict(kind="wipeout", rank=rank, title="TOTAL WIPEOUT",
                        sub=f"{me} lost its whole team" + (f" to {ev['foe'].title()}" if ev["foe"] else ""))
        if kind == "evolution":
            return dict(kind=kind, rank=rank, title=f"{ev['species'].upper()}!", sub=f"{me}'s {ev['before'].title()} evolved")
        if kind == "catch":
            return dict(kind=kind, rank=rank, title=f"GOT {ev['species'].upper()}!",
                        sub=f"{me} caught species number {ev['count']}")
        return dict(kind=kind, rank=rank, title="SO CLOSE!", sub=f"{me} won with {ev['hp']} HP left")

    def _save(self) -> None:
        ev, self.pending = self.pending, None
        self.last_at = time.time()
        raw = folder(self.root) / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        if _size(raw, "*.gbclip") > RAW_LIMIT:
            print("  [하이라이트] 원본이 너무 많이 쌓여서 저장하지 않습니다 (HIGHLIGHT_SETUP.bat 을 실행했는지 확인)")
            return
        if ev["kind"] == "gymloss":
            n = _gym_losses(ev["gym"])
            if n > 1:
                ev["title"] = ev["title"] + " AGAIN"
                ev["sub"] = f"AI {self.number} has lost {n} times"
        name = f"{time.strftime('%Y%m%d_%H%M%S')}_{self.game}_{ev['kind']}"
        path = (raw / (name + ".gbclip")).resolve()
        self.bridge.clip(CLIP_SECONDS, str(path))
        meta = {"title": ev["title"], "sub": ev["sub"], "kind": ev["kind"], "number": self.number}
        tmp = raw / (name + ".tmp")
        tmp.write_text(json.dumps(meta), encoding="utf-8")
        tmp.replace(raw / (name + ".json"))   # json 이 생기면 다 저장된 것
        print(f"  [하이라이트] 저장: {ev['title']} ({ev['sub']})")


# ---- 영상 만들기 ----------------------------------------------------------------
KEEP_STILL = 12            # 장: 화면이 멈춰 있으면(AI 가 생각하는 중) 0.4초만 남긴다
STILL_PIXELS = 160         # 이보다 적게 바뀌면(깜빡이는 화살표) 멈춘 것으로 본다
MAX_SECONDS, MAX_SPEED = 45, 2.5


def read_clip(path: Path):
    """(너비, 높이, 초당 장수, [장마다 (RGB555 바이트, 앞 장과 달라진 점 수)] 을 하나씩 내는 이터레이터)"""
    data = Path(path).read_bytes()
    if data[:8] != b"GBCLIP1\0":
        raise ValueError("not a gbclip file")
    w, h, fps, count = struct.unpack_from("<4I", data, 8)
    if not (0 < w <= 1024 and 0 < h <= 1024 and 0 < fps <= 120):
        raise ValueError("bad gbclip header")

    def frames():
        pos, cur, size = 24, bytearray(w * h * 2), w * h * 2
        unpack = struct.Struct("<HH").unpack_from
        for _ in range(count):
            n = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            key, end = n >> 31, pos + (n & 0x7FFFFFFF)
            old = bytes(cur) if key else b""
            if key:
                cur = bytearray(size)
            at = changed = 0
            while pos < end:
                skip, m = unpack(data, pos)
                pos += 4
                at += skip * 2
                if at + m * 2 > size or pos + m * 2 > end:
                    raise ValueError("broken gbclip frame")
                cur[at:at + m * 2] = data[pos:pos + m * 2]
                at += m * 2
                pos += m * 2
                changed += m
            if key:   # 묶음의 첫 장: 앞 장과 직접 비교
                changed = 0 if cur == old else sum(cur[i:i + 32] != old[i:i + 32] for i in range(0, size, 32)) * 8
            yield bytes(cur), changed
    return w, h, fps, frames()


def pick_frames(frames, fps: int) -> list[bytes]:
    """멈춘 장면을 줄이고, 그래도 길면 빠르게 돌리고, 그래도 길면 끝부분(결정적 순간)만 남긴다."""
    kept, still = [], 0
    for img, changed in frames:
        still = still + 1 if changed < STILL_PIXELS else 0
        if still <= KEEP_STILL:
            kept.append(img)
    want = MAX_SECONDS * fps
    kept = kept[-int(want * MAX_SPEED):]
    speed = max(1.0, len(kept) / want)
    return [kept[int(i * speed)] for i in range(int(len(kept) / speed))]


def find_ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or ""


def _wrap(text: str, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append(word)
        else:
            lines[-1] = (lines[-1] + " " + word).strip()
    return lines


def title_layout(title: str) -> tuple[list[str], int]:
    """제목을 1~2줄로 나누고, 화면 폭 1080 에 들어가는 글자 크기를 고른다 (Bowlby One 은 글자 폭이 크기의 약 0.80)"""
    best = ([title], 0)
    for width in range(6, max(7, len(title) + 1)):
        lines = _wrap(title, width)
        if len(lines) <= 2:
            size = min(150, int(980 / (0.80 * max(map(len, lines)))))
            if size > best[1]:
                best = (lines, size)
    return best


def _ascii(text: str) -> str:
    return re.sub(r"\s+", " ", "".join(c if 32 <= ord(c) < 127 else " " for c in str(text))).strip()


def render(clip: Path, meta: dict, out: Path, ffmpeg: str) -> float:
    """gbclip + 제목 -> 1080x1920 mp4. 영상 길이(초)를 돌려준다."""
    w, h, fps, it = read_clip(clip)
    frames = pick_frames(it, fps)
    if len(frames) < fps * 2:
        raise ValueError("too short")
    secs = len(frames) / fps
    lines, size = title_layout(_ascii(meta["title"]))
    sub = _ascii(meta["sub"])
    n = (int(meta.get("number", 1)) - 1) % 4 + 1
    flags = 0x00004000 if sys.platform == "win32" else 0       # BELOW_NORMAL: 게임/AI 를 느리게 하지 않게
    if sys.platform == "win32":
        flags |= 0x08000000                                    # 검은 창 안 뜨게
    with tempfile.TemporaryDirectory() as td:
        # 글꼴/글자를 임시 폴더에 두고 거기서 실행: 윈도우 경로의 ':' 나 특수문자를 필터 문법에 맞게 바꿀 필요가 없다
        shutil.copy(ASSETS / "BowlbyOne-Regular.ttf", Path(td) / "f.ttf")
        texts, y = [], 330 - (len(lines) * size * 1.12) / 2
        for i, line in enumerate(lines):
            texts.append((line, size, "0xFFD23F", int(y + i * size * 1.12)))
        texts.append((sub, min(52, int(960 / (0.70 * max(1, len(sub))))), "white", int(y + len(lines) * size * 1.12 + 34)))
        chain = "[0:v]scale=1080:720:flags=neighbor,setsar=1[g];[1:v][g]overlay=0:620:shortest=1"
        for i, (t, s, color, ty) in enumerate(texts):
            (Path(td) / f"t{i}.txt").write_text(t, encoding="utf-8")
            chain += f",drawtext=fontfile=f.ttf:textfile=t{i}.txt:expansion=none:fontsize={s}:fontcolor={color}:x=(w-text_w)/2:y={ty}"
        chain += ",format=yuv420p[v]"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb555le", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
               "-loop", "1", "-framerate", str(fps), "-i", str((ASSETS / f"bg{n}.png").resolve()),
               "-stream_loop", "-1", "-i", str((ASSETS / "bgm.mp3").resolve()),
               "-filter_complex", chain, "-map", "[v]", "-map", "2:a", "-t", f"{secs:.3f}",
               "-af", f"afade=t=out:st={max(0, secs - 1.5):.3f}:d=1.5",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "2",
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-f", "mp4", str(Path(out).resolve())]
        with open(Path(td) / "err.txt", "w+b") as err:
            p = subprocess.Popen(cmd, cwd=td, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, creationflags=flags) \
                if flags else subprocess.Popen(cmd, cwd=td, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err)
            try:
                for f in frames:
                    p.stdin.write(f)
                p.stdin.close()
            except OSError:
                pass            # ffmpeg 가 먼저 끝남: 아래에서 이유를 읽는다
            if p.wait(timeout=600) != 0:
                err.seek(0)
                raise RuntimeError("ffmpeg: " + err.read().decode("utf-8", "replace").strip()[-400:])
    return secs


def make_pending(root: Path, ffmpeg: str) -> int:
    """raw 에 다 저장된 하이라이트를 영상으로. 만든 개수"""
    base, made = folder(root), 0
    for meta_path in sorted((base / "raw").glob("*.json")):
        clip = meta_path.with_suffix(".gbclip")
        tmp = base / (meta_path.stem + ".part")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            secs = render(clip, meta, tmp, ffmpeg)
            os.replace(tmp, base / (meta_path.stem + ".mp4"))
            made += 1
            print(f"완성: {meta_path.stem}.mp4 ({secs:.0f}초) - {meta['title']}")
        except Exception as e:
            print(f"만들지 못함: {meta_path.stem}: {e}")
            tmp.unlink(missing_ok=True)
            meta_path.replace(meta_path.with_suffix(".failed"))    # 같은 것을 끝없이 다시 하지 않게. 원본은 남겨 둔다
            continue
        meta_path.unlink(missing_ok=True)       # 영상이 완성됐으니 이 프로그램이 만든 원본만 지운다
        clip.unlink(missing_ok=True)
    return made


def watch(root: Path, once: bool = False) -> int:
    base = folder(root)
    (base / "raw").mkdir(parents=True, exist_ok=True)
    print(f"하이라이트 영상이 여기에 쌓입니다: {base}")
    told = ""
    while True:
        ffmpeg = find_ffmpeg()
        why = ""
        if not ffmpeg:
            why = "영상을 만들려면 windows\\HIGHLIGHT_SETUP.bat 을 한 번 실행하세요 (장면은 계속 저장됩니다)."
        elif _size(base, "*.mp4") > DONE_LIMIT:
            why = "하이라이트 영상이 10GB 를 넘었습니다. 필요 없는 영상을 지우면 다시 만듭니다."
        if why:
            if why != told:
                print(why)
        else:
            make_pending(root, ffmpeg)
        told = why
        if once:
            return 1 if why else 0
        time.sleep(15)
