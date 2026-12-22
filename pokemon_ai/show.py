"""방송 화면 감독: 에뮬레이터(gba_emu)의 방송 화면을 꾸민다. START_ALL 이 띄우는 별도 프로세스.

- 에뮬레이터의 화면 포트(AI 포트 - 1 = 8887)로 게임 메모리를 직접 읽어서, AI 가 생각하는 동안에도 체력과 레벨이 바로 바뀐다.
- 가장 볼만한 게임을 크게(5배), 나머지를 작게(2배) 보여 주고, 순위탑 / AI 의 생각 / 팀 / 알림을 그린다.
- 에뮬레이터 창에서 V = 예전 바둑판 화면, C = 고른 게임에 카메라 고정, F7 = 후원 안내 끄기.
- 그림과 배치가 전부 이쪽에 있어서 화면을 고칠 때 exe 를 다시 받을 필요가 없다.
"""

from __future__ import annotations

import json
import re
import socket
import struct
import time
from pathlib import Path

from . import firered as fr, show_art as art, show_panels as panels
from .chatplay import put_json
from .show_story import Camera, Event, Note, Store, Track, leader, notes, place, pretty, titles

POLL = 0.35                 # 초
SLIDE = 650                 # ms: 카메라가 바뀔 때 화면이 움직이는 시간
NOTE_EVERY = 11.0           # 초: 안내 칸이 바뀌는 간격
CHAT_PICK = 45.0            # 초: 채팅이 고른 카메라가 유지되는 시간
CHAT_ALIVE = 240.0          # 초: 채팅 창이 이 안에 신호를 남겼으면 살아 있는 것
VOTE_OPEN = 120.0           # 초: 보스전 시작 뒤 예상 투표를 받는 시간
RESTART = 75                # 새 버전이 올라와서 다시 시작해야 함
BANNER_SECONDS = {"boss": 5.5, "badge": 9, "champion": 14, "loss": 7.5, "shiny": 9, "catch": 5, "evolution": 6, "tip": 9,
                  "request": 6}
BANNER_WAIT = {"badge": 60, "champion": 120, "tip": 120, "request": 40}    # 초: 차례가 이보다 늦어진 알림은 버린다
PICK_NOTE = 9.0             # 초: '채팅이 골랐다' 안내


class LinkError(RuntimeError):
    pass


class Link:
    """에뮬레이터 화면 포트. 명령을 모아 한꺼번에 보내고 답을 받는다 (답은 에뮬레이터의 한 프레임마다 온다)"""

    def __init__(self, port: int, timeout: float = 15.0):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.sock.settimeout(timeout)
        self.buf = b""
        if not self.ask("HELLO").startswith("gbaemu-screen"):
            raise LinkError("화면 포트가 아닙니다")

    def close(self) -> None:
        self.sock.close()

    def _line(self) -> str:
        while b"\n" not in self.buf:
            chunk = self.sock.recv(1 << 18)
            if not chunk:
                raise LinkError("에뮬레이터 연결이 끊겼습니다")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("ascii", "replace")

    def batch(self, commands: list[bytes]) -> list[str]:
        """명령마다 한 줄씩 온 답 그대로 ('OK ...' 또는 'ERR ...')"""
        if commands:
            self.sock.sendall(b"".join(commands))
        return [self._line() for _ in commands]

    def ask(self, line: str) -> str:
        r = self.batch([line.encode() + b"\n"])[0]
        if not r.startswith("OK"):
            raise LinkError(f"{line.split(' ')[0]} -> {r}")
        return r[3:]

    def state(self) -> dict:
        return json.loads(self.ask("STATE"))

    def read_many(self, wants: list[tuple[int, int, int]]) -> list[bytes]:
        """[(게임, 주소, 길이)] -> 바이트들. 한 묶음은 보통 같은 프레임에서 읽힌다"""
        out = self.batch([b"READ %d %x %d\n" % w for w in wants])
        if any(not r.startswith("OK") for r in out):
            raise LinkError("READ 실패")
        return [bytes.fromhex(r[3:]) for r in out]


class Memory:
    """게임 하나의 메모리. 미리 받은 조각에서 읽고, 없으면 그때 받는다. ROM 은 바뀌지 않으므로 계속 갖고 있는다"""
    ROM = 0x08000000
    TABLES = ((0x080000A0, 0x20), (fr.G_SPECIES_NAMES, 11 * 412), (fr.G_MOVE_NAMES, 13 * 355), (fr.G_BATTLE_MOVES, 12 * 355),
              (fr.G_TYPE_NAMES, 7 * 18))
    PARTIES = 0x02024028     # 여기부터 마리 수, 상대 파티(600), 우리 파티(600)가 붙어 있다
    FIRST = ((fr.G_SAVE_BLOCK1_PTR, 12), (PARTIES, 4 + 1200), (fr.G_MAIN_IN_BATTLE_BYTE, 1), (fr.G_BATTLE_TYPE_FLAGS, 4),
             (fr.G_BATTLE_MONS, 4 * fr.BATTLE_MON_SIZE), (fr.G_TRAINER_OPPONENT, 2))

    def __init__(self, link: Link, game: int):
        self.link, self.game = link, game
        self.rom: list[tuple[int, bytes]] = []
        self.ram: list[tuple[int, bytes]] = []
        self.ok = False                       # 파이어레드 영문판 v1.0 인지
        self.game_mem = fr.FireRedMemory(self)
        self.pictures = art.RomArt(self.once)

    def once(self, addr: int, n: int) -> bytes:
        return self.link.read_many([(self.game, addr, n)])[0]

    def read(self, addr: int, n: int) -> bytes:
        blocks = self.rom if addr >= self.ROM else self.ram
        for base, data in blocks:
            if base <= addr and addr + n <= base + len(data):
                return data[addr - base:addr - base + n]
        data = self.once(addr, n)
        blocks.append((addr, data))
        return data

    @staticmethod
    def second(p1: int, p2: int) -> tuple:
        """세이브 블록에서 읽을 조각들. 마지막에 포인터를 다시 읽어, 읽는 사이에 옮겨졌는지 확인한다"""
        return ((p1, 0x30), (p1 + fr.SB1_MONEY, 4), (p1 + fr.SB1_FLAGS, fr.FLAGS_BYTES + 0x200), (p2, 0x60),
                (p2 + fr.SB2_ENCRYPTION_KEY, 4), (fr.G_SAVE_BLOCK1_PTR, 12))


def snapshots(link: Link, mems: list[Memory]) -> list:
    """모든 게임의 상태를 두 번의 왕복으로 읽는다. 못 믿을 값이면 그 게임만 None"""
    fresh = [m for m in mems if not m.rom]
    if fresh:
        wants = [(m.game, a, n) for m in fresh for a, n in Memory.TABLES]
        got = link.read_many(wants)
        for k, m in enumerate(fresh):
            m.rom = [(a, got[k * len(Memory.TABLES) + j]) for j, (a, _) in enumerate(Memory.TABLES)]
            head = m.rom[0][1]
            m.ok = head[12:16] == b"BPRE" and head[0x1C] == 0
    good = [m for m in mems if m.ok]
    first = link.read_many([(m.game, a, n) for m in good for a, n in Memory.FIRST])
    ptrs, second, k = {}, [], len(Memory.FIRST)
    for j, m in enumerate(good):
        m.ram = [(a, first[j * k + i]) for i, (a, _) in enumerate(Memory.FIRST)]
        p = struct.unpack("<II", first[j * k][:8])
        if all(0x02000000 <= x < 0x02040000 for x in p):
            ptrs[m.game] = p
            second += [(m.game, a, n) for a, n in Memory.second(*p)]
    got, out = link.read_many(second), [None] * len(mems)
    at = 0
    for j, m in enumerate(mems):
        if m.game not in ptrs:
            continue
        want = Memory.second(*ptrs[m.game])
        part = got[at:at + len(want)]
        at += len(want)
        if struct.unpack("<II", part[-1][:8]) != ptrs[m.game]:
            continue                          # 읽는 사이에 세이브 블록이 옮겨졌다: 다음 번에
        m.ram += [(a, data) for (a, _), data in zip(want[:-1], part)]
        try:
            out[j] = m.game_mem.snapshot()
        except (struct.error, IndexError, ValueError, KeyError):
            out[j] = None
    return out


class Canvas:
    """화면 하나에 이미 보낸 것을 기억해서, 바뀐 것만 보낸다"""

    def __init__(self, screen: int = 0):
        self.s, self.queue = screen, []
        self.have: dict = {}
        self.spot: dict = {}

    def begin(self, w: int, h: int) -> None:
        self.have, self.spot = {}, {}
        self.queue = [f"DROP {self.s} * 0\n".encode(), f"CANVAS {self.s} {w} {h} {art.NAVY[1:]}\n".encode()]

    def image(self, name: str, key, make, x: int, y: int, z: int, ms: int = 0) -> None:
        if self.have.get(name) == key:
            return
        im = make().convert("RGBA")
        data = im.tobytes("raw", "BGRA")
        self.queue.append(f"IMAGE {self.s} {name} {x} {y} {im.width} {im.height} {z} {ms} {len(data)}\n".encode() + data)
        self.have[name], self.spot[name] = key, (x, y, im.width, im.height)

    def move(self, name: str, x: int, y: int, w: int, h: int, ms: int) -> None:
        if name in self.have and self.spot.get(name) != (x, y, w, h):
            self.queue.append(f"MOVE {self.s} {name} {x} {y} {w} {h} {ms}\n".encode())
            self.spot[name] = (x, y, w, h)

    def view(self, game: int, x: int, y: int, w: int, h: int, z: int, ms: int, lines: int = 160) -> None:
        """lines: 게임 화면 160줄 중 위에서부터 이만큼만 보여 준다"""
        if self.have.get(("view", game)) != (x, y, w, h, z):
            self.queue.append(f"VIEW {self.s} {game} {x} {y} {w} {h} {z} {ms} 0 0 240 {lines}\n".encode())
            self.have[("view", game)] = (x, y, w, h, z)

    def drop(self, name: str, ms: int = 0) -> None:
        if self.have.pop(name, None) is not None:
            self.queue.append(f"DROP {self.s} {name} {ms}\n".encode())

    def flush(self, link: Link) -> None:
        q, self.queue = self.queue, []
        bad = [r for r in link.batch(q) if not r.startswith("OK")]
        if bad:
            raise LinkError(f"화면 명령 실패: {bad[0]}")


class ChatDesk:
    """채팅 프로세스와 파일로 주고받는다: votes.json(합계만), poll.json(지금 묻는 것), alive.json"""

    def __init__(self, root: Path):
        self.dir = Path(root) / "chat"
        self.asked = None
        self.got: dict[str, dict] = {}        # 파일마다 마지막으로 제대로 읽은 것
        self.count: list[int] = []            # 마지막으로 읽은 카메라 표
        self.voted_at = 0.0
        self.ask("", False)                   # 지난번에 열어 둔 채 꺼진 투표를 닫는다

    def _load(self, name: str) -> dict:
        try:
            d = json.loads((self.dir / name).read_text(encoding="utf-8"))
            self.got[name] = d if isinstance(d, dict) else {}
        except FileNotFoundError:
            self.got.pop(name, None)
        except (OSError, ValueError):
            pass                              # 저쪽이 막 바꿔 쓰는 순간: 조금 전 것을 쓴다 (화면이 깜빡 바뀌지 않게)
        return self.got.get(name, {})

    def alive(self, now: float) -> bool:
        return now - self._load("alive.json").get("t", 0) < CHAT_ALIVE

    def pick(self, now: float, n: int, current: int) -> int | None:
        """채팅이 고른 카메라 (0부터)"""
        v = self._load("votes.json")
        self.count = count = [int(c) for c in v.get("camera", [])][:n]
        self.voted_at = v.get("t", 0)
        if now - self.voted_at >= CHAT_PICK or not any(count):
            return None
        most = max(count)
        return current if 0 <= current < len(count) and count[current] == most else count.index(most)

    def tally(self, poll_id: str) -> tuple[int, int]:
        p = self._load("votes.json").get("poll") or {}
        return (int(p.get("yes", 0)), int(p.get("no", 0))) if p.get("id") == poll_id else (0, 0)

    def ask(self, poll_id: str, is_open: bool) -> None:
        if self.asked == (poll_id, is_open):
            return
        if put_json(self.dir / "poll.json", {"id": poll_id, "open": is_open}):
            self.asked = (poll_id, is_open)


def model_name(who: str) -> str:
    """'[35:12] Speedrunner | Local qwen3-vl:4b-instruct' -> 'Open model: qwen3-vl 4b'"""
    name = who.rsplit("|", 1)[-1].strip() if "|" in who else ""
    if name.lower().startswith("local "):
        return "Open model: " + re.sub(r"[-:]instruct.*$", "", name[6:]).replace(":", " ")
    return name


class Director:
    def __init__(self, link: Link, root: Path, games: int):
        self.link, self.root = link, Path(root)
        self.store = Store(root)
        self.tracks = [Track(i, self.store) for i in range(games)]
        self.mems = [Memory(link, i) for i in range(games)]
        self.camera, self.chat = Camera(games), ChatDesk(root)
        self.canvas = Canvas(0)
        self.size = (0, 0)
        self.epoch = None
        self.hero = -1
        self.waiting: list[tuple[Event, float]] = []         # 띄울 차례를 기다리는 알림과 생긴 시각
        self.banner: tuple[Event, float] | None = None       # (사건, 내릴 시각)
        self.flash: dict[int, float] = {}
        self.note_at, self.note_no = 0.0, -1
        self.note = None
        self.picked: tuple[Note, float] | None = None        # '채팅이 골랐다' 안내와 내릴 시각
        self.picked_vote = time.time()
        self.poll: dict | None = None
        self.files_at, self.titles_at = -1e9, None
        self.tips = None
        self.last_say: dict[int, str] = {}
        self.climb: dict[int, float] = {}                    # 로봇이 올라가는 중이면 끝나는 시각
        self.known_tips = None
        self.took = 0.0                                      # 초: 한 번 읽고 그리는 데 걸리는 시간 (느린 평균)

    def report(self, s: dict) -> str:
        """멀리서 확인할 한 줄 (피드백 상황표에 올라간다)"""
        w, h = s["window"]
        return (f"on, {w}x{h}, {'new' if s['show'] else 'old'} screen, big game {self.hero + 1}, "
                f"games read {''.join(str(k.i + 1) if k.st else '-' for k in self.tracks)}, {self.took * 1000:.0f} ms per update, "
                f"chat {'on' if self.chat.alive(time.time()) else 'off'}")

    # ---- 읽기 ----
    def tick(self, t: float | None = None, s: dict | None = None) -> None:
        """한 번 읽고 그린다. s = 방금 받은 STATE (없으면 묻는다)"""
        t = time.monotonic() if t is None else t
        s = s or self.link.state()
        self._files(t)
        self._listen(s, t)
        events = []
        for k, st in zip(self.tracks, snapshots(self.link, self.mems)):
            if st is not None:
                events += k.feed(st, t)
        self._events(events, t)
        w, h = s["window"]
        size = (panels.W, max(1000, min(1080, round(panels.W * h / w))) if w > 0 and h > 0 else 1080)
        if not s["show"]:                                     # V 키: 예전 화면을 보는 중 (이야기만 계속 따라간다)
            self.size = (0, 0)
            return
        if size != self.size or s["epoch"] != self.epoch:
            self.size, self.epoch, self.hero = size, s["epoch"], -1
            self.canvas.begin(*size)
            self.banner, self.flash, self.climb = None, {}, {}
        forced = s["focus"] - 1 if s["fixed"] else self.chat.pick(time.time(), len(self.tracks), self.camera.game)
        if forced is not None and not s["fixed"]:
            self._thank_voters(forced, t)
        self._draw(self.camera.choose(self.tracks, t, forced), t, bool(s["meter"]))
        self.canvas.flush(self.link)

    def _wait(self, e: Event, t: float) -> None:
        self.waiting.append((e, t))

    def _thank_voters(self, game: int, t: float) -> None:
        """채팅이 고른 카메라: 표가 먹혔다는 걸 바로 보여 준다 (새 표가 왔을 때만, 잇달아 와도 화면을 차지하지 않게)"""
        fresh = self.chat.voted_at > self.picked_vote
        if not fresh or (game == self.camera.game and self.picked and t < self.picked[1] + 25):
            return
        self.picked_vote = self.chat.voted_at
        votes = "   ".join(f"{i + 1}: {c}" for i, c in enumerate(self.chat.count))
        self.picked = (Note(f"CHAT PICKED {self.tracks[game].name}!", [f"Votes   {votes}", "Type 1, 2, 3 or 4 to switch."],
                            ("robot", game, "happy")), t + PICK_NOTE)

    def _files(self, t: float) -> None:
        """몇 초마다: 진 횟수, 후원, 제목 후보"""
        if t - self.files_at < 5:
            return
        self.files_at = t
        for k in self.tracks:
            try:
                d = json.loads((self.root / f"game{k.i + 1}" / "gym_losses.json").read_text(encoding="utf-8"))
                k.gyms = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                pass
        from .costs import Ledger
        try:
            lg = Ledger(self.root, "-")
            _, month, last = lg.donation_totals()
            self.tips = (month, last, lg.message())
        except Exception as e:                                # 후원 기록 때문에 화면이 멈추면 안 된다
            print(f"후원 기록을 읽지 못했습니다: {e}", flush=True)
            month, last = self.known_tips or (0.0, "")
        if self.known_tips is not None and (month, last) != self.known_tips and month > self.known_tips[0]:
            self._wait(Event("tip", max(self.hero, 0), "THANK YOU!", last or "for the tip", 9, "happy", (), True), t)
        self.known_tips = (month, last)
        if self.titles_at is None:
            self.titles_at = t - 285                                        # 처음은 네 게임을 다 읽은 뒤 (15초쯤)
        if t - self.titles_at > 300 and any(k.st for k in self.tracks):
            self.titles_at = t
            try:
                p = self.root / "show" / "title_ideas.txt"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("방송 제목 후보 (지금 진행 상황으로 5분마다 새로 씁니다. 유튜브 스튜디오에서 바꿔 쓰세요)\n\n"
                             + "\n".join(titles(self.tracks, self.store, self.chat.alive(time.time()))) + "\n", encoding="utf-8")
            except OSError:
                pass

    def _listen(self, s: dict, t: float) -> None:
        """AI 들이 보낸 자막과 연결 상태"""
        for k, g in zip(self.tracks, s["games"]):
            k.on, k.paused, k.thinking = bool(g["on"]), bool(g["paused"]), bool(g["think"])
            k.act = pretty(g["act"])
            k.model = model_name(g["who"]) or k.model
            if g["say"] == self.last_say.get(k.i):
                continue
            first, self.last_say[k.i] = k.i not in self.last_say, g["say"]
            k.say = pretty(g["say"])
            if k.say.startswith("Viewer request") and not first:
                k.say = k.say.split(":", 1)[-1].strip()
                k.event_at = t
                self._wait(Event("request", k.i, f"CHAT ASKED {k.name}", k.say, 6, "happy"), t)

    # ---- 사건 -> 알림과 투표 ----
    def _events(self, events: list[Event], t: float) -> None:
        """events: 이번에 새로 생긴 사건만 (띄울 차례를 기다리는 것은 self.waiting)"""
        for e in events:
            if e.kind == "boss":
                self._open_poll(e, t)
            if e.kind in ("won", "beat", "champion", "loss"):               # 싸움이 끝났다: 아직 못 띄운 '시작' 알림은 버린다
                self.waiting = [w for w in self.waiting if w[0].game != e.game or w[0].kind != "boss"]
                if self.poll and e.game == self.poll["game"]:
                    self._close_poll(e.kind != "loss", t)
            if e.title:
                self._wait(e, t)
        if self.poll and self.poll["open"] and t - self.poll["at"] > VOTE_OPEN:
            self.poll["open"] = False
            self.chat.ask(self.poll["id"], False)
        if self.poll and self.tracks[self.poll["game"]].boss is None:      # 결과를 못 본 채 끝남 (에뮬레이터 상태 불러오기 등)
            self.chat.ask(self.poll["id"], False)
            self.poll = None

    def _open_poll(self, e: Event, t: float) -> None:
        k = self.tracks[e.game]
        if self.poll and self.tracks[self.poll["game"]].boss and self.poll["game"] != e.game:
            return                                                          # 이미 다른 보스전으로 투표 중
        if k.boss is None or k.boss.kind == "legend":
            return
        self.poll = {"id": f"{e.game + 1}-{k.trainer}-{int(time.time())}", "game": e.game, "boss": k.boss.name, "at": t, "open": True}
        self.chat.ask(self.poll["id"], True)

    def _close_poll(self, won: bool, t: float) -> None:
        p, self.poll = self.poll, None
        yes, no = self.chat.tally(p["id"])
        self.chat.ask(p["id"], False)
        if yes == no:
            return
        right = (yes > no) == won
        score = self.store.d["chat"]
        self.store.d["chat"] = [score[0] + right, score[1] + 1]
        self.store.save()
        self._wait(Event("chat", p["game"], "CHAT WAS RIGHT!" if right else "CHAT WAS WRONG!",
                         f"{max(yes, no)} of {yes + no} said {'YES' if yes > no else 'NO'}", 5, "happy" if won else "dizzy"), t)

    # ---- 그리기 ----
    def _slots(self, hero: int) -> list[int]:
        others = [i for i in range(len(self.tracks)) if i != hero]
        if len(others) > 3:                                                 # 5판 이상: 볼만한 셋만
            others = sorted(sorted(others, key=lambda i: -self.camera.heat(self.tracks[i], self.camera.since))[:3])
        return others

    def _draw(self, hero: int, t: float, meter: bool) -> None:
        c, H, ks = self.canvas, self.size[1], self.tracks
        ms = 0 if self.hero < 0 else SLIDE
        moved, self.hero = hero != self.hero, hero
        slots = self._slots(hero)
        small = panels.small_h(H, len(slots))
        top = leader(ks)

        # 게임 화면
        c.view(hero, panels.SIDE, 0, panels.FEAT_W, panels.FEAT_H, 3, ms)
        for i in range(len(ks)):
            if i in slots:
                c.view(i, panels.RIGHT, slots.index(i) * small, panels.SMALL_W, small, 2, ms, small // 2)
            elif i != hero:
                c.view(i, 0, 0, 0, 0, 1, 0)
        c.image("edge", H, lambda: panels.Image.new("RGB", (6, H), art.NAVY), panels.RIGHT - 3, 0, 4)

        # 이름표
        if moved:
            for i in list(self.flash):
                c.drop(f"flash{i}")
            self.flash.clear()
            for i in range(len(ks)):
                c.drop(f"tag{i}", 0)
        for i in slots:
            text, alert = ks[i].note()
            y = slots.index(i) * small
            c.image(f"tag{i}", (text, alert, ks[i].badges, y),
                    lambda i=i, text=text, alert=alert: panels.tag(i, ks[i].name, text, ks[i].badges, alert), panels.RIGHT + 3, y, 6, ms)

        self._draw_tower(hero, top, t)
        self._draw_hero(ks[hero], t)
        self._draw_note(len(slots) * small, t, meter)
        self._draw_banners(hero, slots, small, t)

    def _draw_tower(self, hero: int, top: int | None, t: float) -> None:
        c, ks = self.canvas, self.tracks[:4]
        best = max(k.badges for k in ks)
        c.image("tower", (len(ks), hero, best), lambda: panels.tower(len(ks), hero, best), 0, 0, 5)
        for k in ks:
            i, x = k.i, panels.lane_x(k.i, len(ks))
            y = panels.tower_y(k.progress)
            on = k.on or k.paused and bool(k.st and k.st.game_clear)
            bx, by, bh = x, y - art.ROBOT_H * panels.BOT_PX + 1, max(3, panels.TOWER_FLOOR - y + 1)
            new = f"bot{i}" not in c.have
            redrawn = c.have.get(f"pill{i}") != on       # 새로 그린 기둥은 제 키에서 시작하므로 바로 늘인다
            c.image(f"pill{i}", on, lambda: panels.pillar(i, on), x + 14, y, 6)
            old = c.spot.get(f"bot{i}")
            if old and old[1] != by:
                self.climb[i] = t + 1.8
            going = self.climb.get(i, 0) > t
            step = int(t * 5) % 2 if going else 0
            face = k.face(t) if not going else "happy"
            c.image(f"bot{i}", (face, step, on), lambda: panels.climber(i, face, step, on), bx, old[1] if old else by, 7)
            slide = 0 if new else 1600
            c.move(f"pill{i}", x + 14, y, panels.LANE_W - 28, bh, 0 if redrawn else slide)
            c.move(f"bot{i}", bx, by, art.ROBOT_W * panels.BOT_PX, art.ROBOT_H * panels.BOT_PX, slide)
            if i == top:
                cx, cy = x + (panels.LANE_W - 21) // 2 - 1, max(panels.TOWER_TOP - 40, by - 13)
                c.image("crown", "crown", lambda: art.crown(3), cx, cy, 8)
                c.move("crown", cx, cy, 21, 12, slide)
        if top is None:
            c.drop("crown")

    def _icon(self, k: Track):
        return self.mems[k.i].pictures.icon if self.mems[k.i].ok else None

    def _draw_hero(self, k: Track, t: float) -> None:
        c, H = self.canvas, self.size[1] - panels.FEAT_H
        y0 = panels.FEAT_H
        st = k.st
        team, where, near, clock = (), "", "", ""
        if st and not st.in_intro:
            front = st.battle_player if st.in_battle else None
            seen = False
            slots = []
            for m in st.party[:6]:
                now = not seen and front is not None and (m.species_id, m.level) == (front.species_id, front.level)
                seen |= now
                hp = front.hp if now and front.max_hp == m.max_hp else m.hp
                slots.append(panels.Slot(m.species_id, m.species, m.level, hp, m.max_hp, now, m.shiny))
            team = tuple(slots)
            where, near = place(st.map_name), place(st.map_name, short=True)
            clock = re.sub(r"^(\d+):(\d\d):\d\d$", lambda x: f"{x[1]}H {x[2]}M", st.play_time)
        text, alert = k.status()
        say = k.say or ("Waiting for the AI to connect..." if not k.on else "Let me look around first.")
        if k.paused:
            say = "I beat the game! I'm resting now." if st and st.game_clear else "This game is paused."
        h = panels.Hero(k.i, k.name, k.title, text, alert, k.act if k.on and not k.paused else "", where, near, clock, say, team)
        c.image("hero", (h, H), lambda: panels.hero(h, H, self._icon(k)), 0, y0, 5)
        face = k.face(t)
        if face in ("normal", "think") and t % 5.2 < 0.4:
            face = "blink"
        px = panels.hero_px(H)
        x, y = panels.hero_spot(H)
        c.image("face", (k.i, px, face), lambda: art.robot(k.i, px, face), x, y0 + y, 7)
        dx, dy = panels.dots_spot(H)
        if k.thinking and k.on and not k.paused:
            n = int(t / 0.4) % 3
            c.image("dots", (k.i, n), lambda: panels.dots(k.i, n), dx, y0 + dy, 7)
        else:
            c.drop("dots")

    def _draw_note(self, y: int, t: float, meter: bool) -> None:
        c, ks = self.canvas, self.tracks
        h, now = self.size[1] - y, time.time()
        chat = self.chat.alive(now)
        x = panels.RIGHT + 3
        width = panels.SMALL_W - 3
        if self.picked and t < self.picked[1]:
            self._put_note(self.picked[0], x, y, width, h)
            return
        if self.poll:
            p = self.poll
            q = f"WILL {ks[p['game']].name} BEAT {p['boss']}?"
            if chat:
                yes, no = self.chat.tally(p["id"])
                c.image("note", ("poll", p["id"], yes, no, p["open"], h),
                        lambda: panels.poll(q, yes, no, h, width, p["open"]), x, y, 5)
            else:
                c.image("note", ("ask", q, h), lambda: panels.note(q, ["YES or NO?", "Tell us in the chat!"], h, width), x, y, 5)
            self.note_at = 0.0
            return
        if t - self.note_at >= NOTE_EVERY or self.note is None:
            pages = notes(ks, self.store, now, chat, self.tips if meter else None, max(self.hero, 0))
            self.note_at, self.note_no = t, (self.note_no + 1) % len(pages)
            self.note = pages[self.note_no]
        self._put_note(self.note, x, y, width, h)

    def _put_note(self, n: Note, x: int, y: int, width: int, h: int) -> None:
        self.canvas.image("note", ("note", n.title, tuple(n.lines), h),
                          lambda: panels.note(n.title, n.lines, h, width, n.color, self._note_icon(n)), x, y, 5)

    @staticmethod
    def _note_icon(n):
        if not n.icon:
            return None
        if n.icon[0] == "robot":
            return art.robot(n.icon[1], 4, n.icon[2])
        return art.trophy(5) if n.icon[0] == "trophy" else art.badge(n.icon[1], 80)

    def _picture(self, e: Event):
        if not e.picture:
            return None
        kind, n = e.picture
        if kind == "badge":
            return art.badge(n, 150)
        m = self.mems[e.game]
        if not m.ok:
            return None
        return m.pictures.trainer(n) if kind == "trainer" else m.pictures.front(n)

    def _draw_banners(self, hero: int, slots: list[int], small_h: int, t: float) -> None:
        c = self.canvas
        if self.banner and (t >= self.banner[1] or self.banner[0].game != hero and self.banner[0].kind != "tip"):
            c.drop("banner", 250)
            self.banner = None
        for i, until in list(self.flash.items()):
            if t >= until or i not in slots:
                c.drop(f"flash{i}", 250)
                del self.flash[i]
        keep = []
        for e, at in sorted(self.waiting, key=lambda w: -w[0].rank):
            secs = BANNER_SECONDS.get(e.kind, 6.5)
            if t - at > BANNER_WAIT.get(e.kind, 20):
                continue
            if e.game == hero or e.kind == "tip":
                if self.banner is None:
                    big = lambda: panels.banner(e.game, e.title, e.sub, e.face, self._picture(e), gold=e.gold)
                    y = 300
                    c.image("banner", (e.title, e.sub, t), big, panels.SIDE, y, 9)
                    c.move("banner", panels.SIDE, y + 105, panels.FEAT_W, 10, 0)     # 가운데 선에서 펼쳐진다
                    c.move("banner", panels.SIDE, y, panels.FEAT_W, 220, 260)
                    self.banner = (e, t + secs)
                else:
                    keep.append((e, at))
            elif e.game in slots:
                if e.game not in self.flash:
                    small = lambda: panels.banner(e.game, e.title, e.sub, e.face, None, panels.SMALL_W - 3, 130, e.gold)
                    c.image(f"flash{e.game}", (e.title, t), small, panels.RIGHT + 3, slots.index(e.game) * small_h + 105, 9, 250)
                    self.flash[e.game] = t + secs
                else:
                    keep.append((e, at))
        self.waiting = keep[:6]


# ---- 켜 두기 ----------------------------------------------------------------------
def run(root: Path, port: int = 8887, stop_after: float | None = None, watcher=None) -> int:
    """에뮬레이터가 켜지면 붙어서 화면을 꾸민다. 꺼지면 기다렸다가 다시 붙는다"""
    from . import feedback
    from .updater import local_version
    start, told, errors, noted = time.monotonic(), "", set(), -1e9

    def say(msg: str) -> None:
        nonlocal told
        if msg != told:
            print(msg, flush=True)
        told = msg

    def report(e: Exception) -> None:
        text = feedback.crash_text(e)
        key = text[-300:]
        if key not in errors and len(errors) < 20:
            errors.add(key)
            print(text, flush=True)
            feedback.record(root, "crash", "screen", error=text, version=local_version())

    def note(text) -> None:
        """1분마다: 피드백 상황표가 읽을 한 줄"""
        nonlocal noted
        if time.monotonic() - noted > 60:
            noted = time.monotonic()
            feedback.write_beat(root, "screen", doing=text())

    def over() -> bool:
        return stop_after is not None and time.monotonic() - start >= stop_after

    while not over():
        link = None
        try:
            link = Link(port)
            d, bad, noted = None, 0, -1e9
            say("방송 화면 연결됨 (에뮬레이터 창에서 V = 예전 화면, C = 고른 게임에 고정, F7 = 후원 안내 끄기)")
            while not over():
                t0 = time.monotonic()
                s = link.state()
                n = len(s["games"])
                if d is None or len(d.tracks) != n:
                    if n == 0:
                        time.sleep(2)
                        continue
                    d = Director(link, root, n)
                try:
                    d.tick(s=s)
                    bad = 0
                    d.took += (time.monotonic() - t0 - d.took) * 0.1
                    note(lambda: d.report(s))
                except (OSError, LinkError):
                    raise
                except Exception as e:           # 그리기 오류 하나로 방송 화면이 꺼지지 않게: 새로 시작해 본다
                    report(e)
                    bad += 1
                    d = None
                    time.sleep(min(30, 2 * bad))
                if watcher is not None and watcher.due() and watcher.newer():
                    print("[업데이트] 새 버전이 있어 방송 화면도 새 코드로 다시 시작합니다...", flush=True)
                    return RESTART
                time.sleep(max(0.02, POLL - (time.monotonic() - t0)))
        except (OSError, LinkError) as e:
            note(lambda: "waiting for the emulator")
            if link is None:
                say("방송 화면을 기다리는 중입니다 (에뮬레이터가 꺼져 있거나, 새 gbaemu.exe 가 아닙니다)")
            else:
                say(f"방송 화면 연결이 끊겼습니다. 다시 연결합니다: {e}")
        finally:
            if link is not None:
                link.close()
        if not over():
            if watcher is not None and watcher.due() and watcher.newer():
                return RESTART
            time.sleep(min(15.0, stop_after or 15.0) if link is None else 2.0)
    return 0
