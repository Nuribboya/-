"""에메랄드 롬 확인 (EMERALD_CHECK.bat): 롬이 맞는 판인지, rom.py 의 에메랄드 숫자가 실제 게임에서 맞는지 본다.

1) 롬 파일의 지문(SHA-1)이 pret/pokeemerald 의 rom.sha1 과 같으면 심볼표의 주소가 그대로 맞는 판이다.
2) 에뮬레이터로 새 게임을 시작해서 (A 만 눌러 트럭까지) 이름, 맵, 돈을 읽어 본다.

사용자의 파일은 건드리지 않는다: 롬과 에뮬레이터를 pokemon_ai_run/emerald_check 에 복사해서 돌리고 끝나면 지운다
(에뮬레이터는 exe 옆에 '지난번 게임 목록' 을, 롬 옆에 세이브를 쓴다). 롬은 어디에도 보내지 않는다.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import time
from pathlib import Path

from .rom import R, table

SHA1 = "f3ae088181bf583e55daf962a92bb46f4f1d07b7"      # pret/pokeemerald rom.sha1 (US)
PORT = 8988                 # 방송 중인 게임(8888~)과 겹치지 않게
BOOT_SECONDS = 240
FIRST_MAP = "InsideOfTruck"
START_MONEY = 3000          # pret new_game.c NewGameInitData: SetMoney(3000)


def game_code(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0xAC)
            return f.read(4).decode("ascii", "replace")
    except OSError:
        return ""


def find_rom(roots: list[Path], depth: int = 3) -> Path | None:
    """폴더들에서 에메랄드(BPEE) 롬 찾기. 미국판 원본과 지문이 같은 것을 먼저"""
    hits: list[Path] = []

    def walk(d: Path, left: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            try:
                if e.is_file() and e.name.lower().endswith(".gba"):
                    if game_code(Path(e.path)) == "BPEE":
                        hits.append(Path(e.path))
                elif left and e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$")) \
                        and e.name not in ("AppData", "node_modules", "pokemon_ai_run"):
                    walk(Path(e.path), left - 1)
            except OSError:
                continue
    for r in dict.fromkeys(roots):
        walk(r, depth)
    return next((h for h in hits if hashlib.sha1(h.read_bytes()).hexdigest() == SHA1), hits[0] if hits else None)


def check_file(data: bytes) -> tuple[bool, list[str]]:
    """(지문이 같은가, 줄들). 지문이 달라도 표가 제자리인지는 본다"""
    from .firered import decode_text
    em = table("emerald")
    same = hashlib.sha1(data).hexdigest() == SHA1
    code, ver = data[0xAC:0xB0].decode("ascii", "replace"), data[0xBC] if len(data) > 0xBC else -1
    lines = [f"game code {code}, version 1.{ver}, {len(data)} bytes",
             "SHA-1: " + ("matches the US release" if same else "DIFFERENT from the US release (" + hashlib.sha1(data).hexdigest() + ")")]
    for what, addr, size, want in (("species 1", em.SPECIES_NAMES + 11, 11, "BULBASAUR"), ("species 277", em.SPECIES_NAMES + 11 * 277, 11, "TREECKO"),
                                   ("move 1", em.MOVE_NAMES + 13, 13, "POUND"), ("type 10", em.TYPE_NAMES + 70, 7, "FIRE")):
        at = addr - 0x08000000
        got = decode_text(data[at:at + size])
        lines.append(f"{what}: {got!r} " + ("ok" if got == want else f"(expected {want})"))
    return same, lines


def play_intro(bridge, seconds: float = BOOT_SECONDS, clock=time.time) -> tuple[bool, list[str]]:
    """새 게임을 시작해 트럭까지 가 본다. (갔는가, 줄들). A 만 누른다: 이름 칸이 다 차면 커서가 스스로 OK 로 간다"""
    from .firered import FireRedMemory, SB1_LOCATION, SB1_MONEY, SB2_ENCRYPTION_KEY, SB2_NAME, decode_text
    from .maps import map_name
    mem, lines, end = FireRedMemory(bridge), [], clock() + seconds
    a = bridge.u32(R.VBLANK_COUNTER)
    bridge.wait(30)
    b = bridge.u32(R.VBLANK_COUNTER)
    lines.append(f"frame counter: {a} -> {b} " + ("ok" if b != a else "NOT moving"))
    where, presses = "nothing", 0
    while clock() < end:
        bridge.press("A", wait=24)
        presses += 1
        sb1 = bridge.u32(R.SAVE_BLOCK1_PTR)
        if 0x02000000 <= sb1 < 0x02040000:
            group, num = bridge.read(sb1 + SB1_LOCATION, 2)
            where = map_name(group, num)
            if where == FIRST_MAP:
                break
    bridge.wait(120)
    screen = bridge.u32(R.MAIN + 4)
    lines.append(f"after {presses} A presses: map {where}, screen function {screen:08X}")
    if where != FIRST_MAP:
        return False, lines
    sb1, sb2 = bridge.u32(R.SAVE_BLOCK1_PTR), bridge.u32(R.SAVE_BLOCK2_PTR)
    name = decode_text(bridge.read(sb2 + SB2_NAME, 8))
    money = bridge.u32(sb1 + SB1_MONEY) ^ bridge.u32(sb2 + SB2_ENCRYPTION_KEY)
    lines.append(f"player name {name!r}, money {money} " + ("ok" if money == START_MONEY and name else f"(expected {START_MONEY})"))
    try:
        st = mem.state()
        lines.append(f"full read: {st.map_name} ({st.x},{st.y}), badges {len(st.badges)}, party {len(st.party)}, "
                     f"game clear {st.game_clear}, nearby {len(st.nearby)}")
    except Exception as e:
        lines.append(f"full read failed: {type(e).__name__}: {e}")
    return bool(name) and money == START_MONEY, lines


def run_live(rom: Path, exe: Path, root: Path, seconds: float = BOOT_SECONDS) -> tuple[bool, list[str]]:
    from .autostart import port_open, wait_port
    from .bridge import MGBABridge
    if port_open(PORT):
        return False, [f"port {PORT} is already in use (another check is open?)"]
    work = root / "emerald_check"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    p = bridge = None
    try:
        shutil.copy2(exe, work / exe.name)
        shutil.copyfile(rom, work / "emerald.gba")
        p = subprocess.Popen([str(work / exe.name), str(work / "emerald.gba"), "--fresh", "--speed", "8", "--ai", "--ai-port", str(PORT)],
                             cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_port(PORT, 40):
            return False, ["the emulator did not open its AI port"]
        bridge = MGBABridge(port=PORT)
        return play_intro(bridge, seconds)
    except Exception as e:
        return False, [f"live check stopped: {type(e).__name__}: {e}"]
    finally:
        if bridge:
            bridge.close()
        if p:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(10)
        for _ in range(10):         # 윈도우는 프로그램이 닫힌 직후 잠깐 파일을 놓지 않는다
            shutil.rmtree(work, ignore_errors=True)
            if not work.exists():
                break
            time.sleep(0.5)


def run(rom: str = "", emu: str = "", root: Path = Path("pokemon_ai_run")) -> int:
    from . import feedback
    from .autostart import BASE, find_emulator
    if R.name != "emerald":
        print("EMERALD_CHECK.bat 으로 실행해 주세요 (POKEMON_GAME=emerald 가 필요합니다).")
        return 2
    root = Path(root).resolve()
    home = Path.home()
    path = Path(rom.strip('" ')) if rom.strip('" ') else None
    if path is None:
        print("에메랄드 롬을 찾는 중입니다 (이 폴더, 바탕 화면, 다운로드)...")
        path = find_rom([Path(BASE), home / "OneDrive" / "Desktop", home / "Desktop", home / "Downloads", Path("C:/GBA")])
    if path is None or not path.is_file():
        print("에메랄드 롬(.gba)을 찾지 못했습니다. 롬 파일을 EMERALD_CHECK.bat 위로 끌어다 놓아 주세요.\n"
              "zip 파일이면 먼저 압축을 풀어 주세요.")
        return 1
    print(f"롬: {path}")
    if game_code(path) != "BPEE":
        print(f"이 파일은 에메랄드 영문판이 아닙니다 (게임 코드 {game_code(path)!r}, 필요한 것 'BPEE').")
        return 1
    same, lines = check_file(path.read_bytes())
    exe = Path(emu) if emu else find_emulator()
    live = False
    if exe and exe.is_file():
        print("에뮬레이터로 새 게임을 시작해 봅니다. 창이 하나 뜹니다. 최대 4분, 아무것도 누르지 마세요.")
        live, more = run_live(path, exe, root)
        lines += more
    else:
        lines.append("gbaemu.exe not found: live check skipped")
    verdict = "PASS" if same and live else "NOT YET"
    report = f"### Emerald check: {verdict}\n" + "\n".join("- " + feedback.scrub(x) for x in lines)
    print("\n" + report + "\n")
    print("롬도 맞고 게임 값도 제대로 읽힙니다." if same and live else
          "미국판 원본과 다른 롬입니다. 개조판이거나 다른 판일 수 있습니다." if not same else
          "롬은 맞습니다. 게임을 읽는 부분에 고칠 것이 있습니다.")
    if feedback.load_token(root):
        try:
            feedback.post_comment(root, report)
            print("결과를 피드백으로 보냈습니다. (롬과 PC 경로는 보내지 않습니다)")
        except Exception as e:
            print(f"결과를 보내지 못했습니다 ({type(e).__name__}). 위 내용을 채팅에 붙여 주세요.")
    else:
        print("위 내용을 채팅에 붙여 주세요.")
    return 0 if same and live else 1
