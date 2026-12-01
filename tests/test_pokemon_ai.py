"""pokemon_ai 오프라인 테스트: 롬/에뮬레이터/API 없이 합성 메모리와 목(mock)으로 검증한다."""

import struct
import threading
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from pokemon_ai import firered as fr
from pokemon_ai.bridge import MGBABridge
from pokemon_ai.maps import map_name

ENC = {c: 0xBB + i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}
ENC.update({c: 0xD5 + i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")})
ENC.update({str(i): 0xA1 + i for i in range(10)})
ENC[" "] = 0x00


def enc_text(s: str, length: int) -> bytes:
    b = bytes(ENC[c] for c in s) + b"\xff"
    return (b + b"\xff" * length)[:length]


class FakeMemory:
    def __init__(self):
        self.mem = bytearray()
        self.regions: dict[int, bytearray] = {}

    def write(self, addr: int, data: bytes):
        for base, buf in self.regions.items():
            if base <= addr < base + len(buf):
                buf[addr - base:addr - base + len(data)] = data
                return
        raise KeyError(hex(addr))

    def region(self, base: int, size: int):
        self.regions[base] = bytearray(size)

    def read(self, addr: int, length: int) -> bytes:
        for base, buf in self.regions.items():
            if base <= addr and addr + length <= base + len(buf):
                return bytes(buf[addr - base:addr - base + length])
        raise KeyError(hex(addr))


def make_party_mon(personality, ot_id, species, moves, pps, level, hp, max_hp, nickname, status=0):
    raw = bytearray(100)
    struct.pack_into("<II", raw, 0, personality, ot_id)
    raw[8:18] = enc_text(nickname, 10)
    subs = [bytearray(12) for _ in range(4)]
    struct.pack_into("<HHI", subs[0], 0, species, 0, 0)
    struct.pack_into("<4H4B", subs[1], 0, *moves, *pps)
    pos = fr.SUBSTRUCT_POSITIONS[personality % 24]
    slots = [None] * 4
    for typ, slot in enumerate(pos):
        slots[slot] = subs[typ]
    plain = b"".join(slots)
    key = personality ^ ot_id
    enc = b"".join(struct.pack("<I", struct.unpack_from("<I", plain, i)[0] ^ key) for i in range(0, 48, 4))
    raw[0x20:0x50] = enc
    struct.pack_into("<IB", raw, 0x50, status, level)
    struct.pack_into("<HH", raw, 0x56, hp, max_hp)
    return bytes(raw)


def build_world(in_battle=False):
    m = FakeMemory()
    m.region(0x02000000, 0x40000)          # EWRAM
    m.region(0x03000000, 0x8000)           # IWRAM
    m.region(0x08245EE0, 0x11B4)           # species names
    m.region(0x08247094, 0x1207)           # move names
    m.region(0x0824F1A0, 0x7E)             # type names
    m.region(0x08250C04, 0x10A4)           # battle moves
    sb1, sb2 = 0x02025000, 0x02027000
    m.write(fr.G_SAVE_BLOCK1_PTR, struct.pack("<I", sb1))
    m.write(fr.G_SAVE_BLOCK2_PTR, struct.pack("<I", sb2))
    m.write(sb1, struct.pack("<hhbb", 5, 8, 3, 0))  # PalletTown (5,8)
    key = 0xDEADBEEF
    m.write(sb2 + fr.SB2_ENCRYPTION_KEY, struct.pack("<I", key))
    m.write(sb1 + fr.SB1_MONEY, struct.pack("<I", 3000 ^ key))
    m.write(sb2, enc_text("RED", 8))
    m.write(sb1 + fr.SB1_FLAGS + 0x104, bytes([0b00000011]))  # Boulder, Cascade
    # ROM 테이블
    m.write(fr.G_SPECIES_NAMES + 11 * 4, enc_text("CHARMANDER", 11))
    m.write(fr.G_SPECIES_NAMES + 11 * 16, enc_text("PIDGEY", 11))
    m.write(fr.G_MOVE_NAMES + 13 * 10, enc_text("SCRATCH", 13))
    m.write(fr.G_MOVE_NAMES + 13 * 45, enc_text("GROWL", 13))
    m.write(fr.G_MOVE_NAMES + 13 * 33, enc_text("TACKLE", 13))
    m.write(fr.G_TYPE_NAMES + 7 * 0, enc_text("NORMAL", 7))
    m.write(fr.G_TYPE_NAMES + 7 * 2, enc_text("FLYING", 7))
    m.write(fr.G_TYPE_NAMES + 7 * 10, enc_text("FIRE", 7))
    m.write(fr.G_BATTLE_MOVES + 12 * 10, bytes([0, 40, 0, 100, 35]))
    m.write(fr.G_BATTLE_MOVES + 12 * 45, bytes([18, 0, 0, 100, 40]))
    m.write(fr.G_BATTLE_MOVES + 12 * 33, bytes([0, 35, 0, 95, 35]))
    # 파티: 성격값 % 24 가 서로 다른 두 마리로 서브구조체 순서 검증
    m.write(fr.G_PLAYER_PARTY_COUNT, bytes([2]))
    m.write(fr.G_PLAYER_PARTY, make_party_mon(0x12345677, 0xABCD1234, 4, (10, 45, 0, 0), (35, 40, 0, 0), 9, 25, 27, "CHARMANDER"))
    m.write(fr.G_PLAYER_PARTY + 100, make_party_mon(0x0000002F, 0x11112222, 16, (33, 0, 0, 0), (30, 0, 0, 0), 4, 0, 17, "Birdy", status=1 << 3))
    if in_battle:
        m.write(fr.G_MAIN_IN_BATTLE_BYTE, bytes([0b10]))
        m.write(fr.G_BATTLE_TYPE_FLAGS, struct.pack("<I", fr.BATTLE_TYPE_TRAINER))
        enemy = bytearray(fr.BATTLE_MON_SIZE)
        struct.pack_into("<H", enemy, 0, 16)
        struct.pack_into("<4H", enemy, 0x0C, 33, 0, 0, 0)
        enemy[0x21], enemy[0x22] = 0, 2
        enemy[0x24] = 35
        struct.pack_into("<HBBH", enemy, 0x28, 10, 5, 70, 19)
        enemy[0x30:0x3B] = enc_text("PIDGEY", 11)
        m.write(fr.G_BATTLE_MONS + fr.BATTLE_MON_SIZE, bytes(enemy))
    return m, sb1


def test_decode_text():
    assert fr.decode_text(enc_text("Hello 123", 12)) == "Hello 123"


def test_map_names():
    assert map_name(3, 0) == "PalletTown"
    assert map_name(4, 1) == "PalletTown_PlayersHouse_2F"


def test_substruct_table_is_permutations():
    assert len(fr.SUBSTRUCT_POSITIONS) == 24
    assert len(set(fr.SUBSTRUCT_POSITIONS)) == 24
    assert all(sorted(p) == [0, 1, 2, 3] for p in fr.SUBSTRUCT_POSITIONS)


def test_overworld_state():
    m, _ = build_world()
    st = fr.FireRedMemory(m).state()
    assert st.player_name == "RED"
    assert (st.map_name, st.x, st.y) == ("PalletTown", 5, 8)
    assert st.money == 3000
    assert st.badges == ["Boulder", "Cascade"]
    assert not st.in_battle and not st.game_clear
    a, b = st.party
    assert (a.species, a.level, a.hp, a.max_hp) == ("CHARMANDER", 9, 25, 27)
    assert [(mv.name, mv.pp, mv.power) for mv in a.moves] == [("SCRATCH", 35, 40), ("GROWL", 40, 0)]
    assert (b.species, b.nickname, b.status, b.hp) == ("PIDGEY", "Birdy", "PSN", 0)
    text = st.summary()
    assert "Birdy(PIDGEY)" in text and "Badges (2/8)" in text


def test_battle_state():
    m, _ = build_world(in_battle=True)
    st = fr.FireRedMemory(m).state()
    assert st.in_battle and st.battle_kind == "trainer"
    assert st.battle_enemy.species == "PIDGEY"
    assert st.battle_enemy.types == ["NORMAL", "FLYING"]
    assert (st.battle_enemy.hp, st.battle_enemy.max_hp, st.battle_enemy.level) == (10, 19, 5)
    assert st.battle_player is None  # 슬롯 0을 채우지 않았음
    assert "IN BATTLE (trainer)" in st.summary()


def test_game_clear_flag():
    m, sb1 = build_world()
    m.write(sb1 + fr.SB1_FLAGS + 0x105, bytes([1 << 4]))  # FLAG_SYS_GAME_CLEAR = 0x82C
    assert fr.FireRedMemory(m).state().game_clear


# ---- Lua 브리지: 실제 Lua 5.4 로 실행하고 mGBA API 를 흉내낸다 -------------
lupa = pytest.importorskip("lupa.lua54")

LUA_HARNESS = r"""
sent = {}
keys = 0
frameCbs, keysReadCbs = {}, {}
inbox = {}
C = {}
console = { log = function(self, m) end, error = function(self, m) error(m) end }
callbacks = { add = function(self, ev, fn)
  if ev == "frame" then table.insert(frameCbs, fn) elseif ev == "keysRead" then table.insert(keysReadCbs, fn) end
end }
local function mkclient()
  local c = { cbs = {} }
  function c:add(ev, fn) self.cbs[ev] = fn end
  function c:send(s) table.insert(sent, s) end
  function c:receive(n)
    if #inbox == 0 then return nil, "again" end
    return table.remove(inbox, 1)
  end
  function c:close() end
  return c
end
client = mkclient()
server = { cbs = {} }
function server:add(ev, fn) self.cbs[ev] = fn end
function server:listen() return true end
function server:accept() return client end
socket = { ERRORS = { AGAIN = "again" }, bind = function(a, p) return server end }
ram = {}
emu = {
  getGameCode = function(self) return "AGB-BPRE" end,
  readRange = function(self, addr, len)
    local t = {} for i = 0, len - 1 do t[#t+1] = string.char(ram[addr + i] or 0) end return table.concat(t)
  end,
  screenshot = function(self, p) shot = p end,
  addKeys = function(self, m) keys = keys | m end,
  clearKeys = function(self, m) keys = keys & ~m end,
  saveStateSlot = function(self, s) saved = s end,
  loadStateSlot = function(self, s) loaded = s end,
}
function deliver(s) table.insert(inbox, s); client.cbs["received"](client) end
function frame() for _, f in ipairs(keysReadCbs) do f() end; for _, f in ipairs(frameCbs) do f() end end
"""


@pytest.fixture
def lua():
    rt = lupa.LuaRuntime()
    rt.execute(LUA_HARNESS)
    rt.execute(Path("pokemon_ai/mgba_bridge.lua").read_text(encoding="utf-8"))
    rt.globals().server.cbs["received"]()  # 클라이언트 접속
    return rt


def sent(rt):
    return list(rt.globals().sent.values())


def test_lua_ping_code_read(lua):
    lua.execute("ram[0x02000000] = 0xAB; ram[0x02000001] = 0x01")
    lua.globals().deliver("PING\nCODE\nREAD 2000000 3\n")
    assert sent(lua) == ["PONG\n", "OK AGB-BPRE\n", "OK ab0100\n"]


def test_lua_partial_lines_and_errors(lua):
    lua.globals().deliver("PI")
    lua.globals().deliver("NG\nPRESS X 1 1\nFOO\n")
    assert sent(lua)[0] == "PONG\n"
    assert sent(lua)[1].startswith("ERR unknown key")
    assert sent(lua)[2].startswith("ERR unknown command")


def test_lua_press_timing(lua):
    g = lua.globals()
    g.deliver("PRESS UP+B 3 2\n")
    held = []
    for _ in range(10):
        g.frame()
        held.append(g["keys"])
    # UP(bit6)+B(bit1) = 0x42 을 3프레임 누르고, 2프레임 대기 후 OK
    assert held[:3] == [0x42, 0x42, 0x42]
    assert all(k == 0 for k in held[3:])
    assert sent(lua) == ["OK\n"]


def test_lua_shot_save_load(lua):
    g = lua.globals()
    g.deliver("SHOT /tmp/a b.png\nSAVE 3\nLOAD 2\n")
    assert g.shot == "/tmp/a b.png" and g.saved == 3 and g.loaded == 2
    assert sent(lua) == ["OK\n", "OK\n", "OK\n"]


# ---- Python 브리지 클라이언트 ---------------------------------------------
def test_bridge_client_roundtrip():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        buf = b""
        while True:
            data = conn.recv(1024)
            if not data:
                break
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                cmd = line.decode().split()
                if cmd[0] == "PING":
                    conn.sendall(b"PONG\n")
                elif cmd[0] == "READ":
                    conn.sendall(b"OK 78563412\n")
                elif cmd[0] == "PRESS":
                    conn.sendall(b"OK\n")
                else:
                    conn.sendall(b"ERR nope\n")
        conn.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    b = MGBABridge("127.0.0.1", port, timeout=5)
    assert b.ping()
    assert b.u32(0x03005008) == 0x12345678
    b.press("A")
    with pytest.raises(ValueError):
        b.press("Z")
    with pytest.raises(Exception):
        b.save_state(1)
    b.close()
    srv.close()


# ---- 에이전트 루프 (Claude API 는 가짜 클라이언트로 대체) -------------------
class FakeBridge:
    """FakeMemory 위에서 walk/press 를 흉내낸다."""

    def __init__(self, mem, sb1):
        self.mem, self.sb1 = mem, sb1
        self.pressed = []
        self.saved = []

    def read(self, a, n):
        return self.mem.read(a, n)

    def u8(self, a):
        return self.mem.read(a, 1)[0]

    def u32(self, a):
        return struct.unpack("<I", self.mem.read(a, 4))[0]

    def screenshot(self, path):
        from PIL import Image
        Image.new("RGB", (240, 160), (10, 20, 30)).save(path)

    def press(self, key, hold=6, wait=20):
        self.pressed.append(key)
        x, y = struct.unpack("<hh", self.mem.read(self.sb1, 4))
        if key == "RIGHT" and x < 7:  # x=7 에 벽이 있다고 가정
            self.mem.write(self.sb1, struct.pack("<hh", x + 1, y))

    def wait(self, n):
        self.pressed.append("WAIT")

    def save_state(self, slot):
        self.saved.append(slot)


def fake_response(*blocks, stop="tool_use"):
    return SimpleNamespace(
        content=list(blocks), stop_reason=stop, stop_details=None,
        usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0),
    )


def tool(name, inp, id_):
    return SimpleNamespace(type="tool_use", name=name, input=inp, id=id_)


def text(t):
    return SimpleNamespace(type="text", text=t)


def test_agent_walk_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    from pokemon_ai.agent import Agent
    mem, sb1 = build_world()
    agent = Agent(FakeBridge(mem, sb1), workdir=tmp_path)
    out = agent.do_walk("RIGHT", 5)
    assert "moved 2/5" in out and "blocked" in out and "(5,8) -> (7,8)" in out


def test_agent_episode(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    from pokemon_ai.agent import Agent
    mem, sb1 = build_world()
    bridge = FakeBridge(mem, sb1)
    agent = Agent(bridge, workdir=tmp_path, episode_turns=2, save_every=2)

    calls = []
    script = iter([
        fake_response(text("Talk to mom."), tool("press_buttons", {"buttons": ["A", "WAIT"]}, "t1")),
        fake_response(tool("walk", {"direction": "RIGHT", "steps": 1}, "t2"), tool("bogus", {}, "t3")),
        fake_response(tool("update_notes", {"notes": "Goal: go to Oak's lab."}, "t4")),
    ])

    def create(**kw):
        calls.append(kw)
        return next(script)

    agent.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    agent.run(max_actions=3)

    assert bridge.pressed[:2] == ["A", "WAIT"]
    assert "RIGHT" in bridge.pressed
    assert agent.actions == 3 and bridge.saved == [1]
    assert agent.notes == "Goal: go to Oak's lab."
    kw = calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    # 두 번째 요청: 도구 결과 마지막에 상태 텍스트 + 스크린샷이 붙어 있어야 한다
    results = calls[1]["messages"][2]["content"]
    assert results[0]["type"] == "tool_result" and results[0]["tool_use_id"] == "t1"
    assert results[0]["content"][-1]["type"] == "image"
    # 잘못된 도구는 is_error 로 돌려준다
    third = calls[2]["messages"][4]["content"]
    assert third[1]["is_error"] is True and "unknown tool" in third[1]["content"][0]["text"]
    assert (tmp_path / "log.jsonl").exists()
