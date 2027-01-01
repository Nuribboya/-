"""맵 충돌 정보로 실제로 걸어갈 수 있는 길을 찾는다 (BFS).

AI 가 "출구가 4칸 위"만 보고 울타리에 대고 계속 위로 걷는 문제(피드백: Pallet Town (16,17))를 막으려고,
게임 ROM 의 맵 블록(충돌/높이)과 메타타일 behavior(물, 턱)를 읽어 돌아가는 길까지 알려 준다.

구조체는 pret/pokefirered include/global.fieldmap.h 기준:
  MapHeader  +0x00 mapLayout*, +0x0C connections*
  MapLayout  +0x00 width s32, +0x04 height s32, +0x0C map u16*, +0x10 primaryTileset*, +0x14 secondaryTileset*
  Tileset    +0x14 metatileAttributes u32* (에메랄드는 +0x10 u16*, rom.py TILE_ATTRS)
  map 블록 u16: 비트 0-9 메타타일 ID, 10-11 충돌, 12-15 높이
  behavior = attributes & 0x1FF, 메타타일 640 개 미만은 primary, 나머지는 secondary
  MapConnections: s32 count, MapConnection* (12 바이트: u8 direction, u32 offset @4, u8 group @8, u8 num @9)
"""
from __future__ import annotations

import struct

from .rom import R
from collections import deque

NUM_METATILES_IN_PRIMARY = R.METATILES_IN_PRIMARY
NUM_METATILES_TOTAL = 1024
ATTR_PTR, ATTR_TYPE, ATTR_BEHAVIOR = R.TILE_ATTRS
ATTR_SIZE = struct.calcsize(ATTR_TYPE)

MB_JUMP = {0x38: (1, 0), 0x39: (-1, 0), 0x3A: (0, -1), 0x3B: (0, 1)}  # 동, 서, 북, 남 턱
WATER = R.TILE_WATER  # 파도타기가 필요한 물
CONNECTION_DIRS = {1: "SOUTH", 2: "NORTH", 3: "WEST", 4: "EAST"}
# pret metatile_behaviors.h MB_SPIN_RIGHT..DOWN (0x54-0x57), MB_STOP_SPINNING (0x58). field_player_avatar.c
# TryUpdatePlayerSpinDirection / DoForcedMovement: 화살표 칸을 밟으면 그 방향으로 계속 미끄러지고, 다른 화살표 칸에서
# 방향이 바뀌며, 멈춤 칸(0x58)에 닿거나 앞이 막히면 선다 (로켓단 아지트 B2F/B3F, 상록 체육관)
MB_SPIN = R.TILE_SPIN
MB_STOP_SPINNING = 0x58
# 물살 (pret MB_EASTWARD_CURRENT..SOUTHWARD, field_player_avatar.c ForcedMovement_Pushed*Current, 두 게임이 같다): 올라타면
# 칸마다 적힌 방향으로 밀려가다가 잔잔한 칸에 닿거나 앞이 막히면 선다. 피드백 15:07 (에메랄드 game3): 이걸 모르고
# 해저동굴 물살 방을 곧장 가로지르는 길을 짜서 20분 넘게 밀려나기만 했다
MB_CURRENT = {0x50: (1, 0), 0x51: (-1, 0), 0x52: (0, -1), 0x53: (0, 1)}
if R.name == "emerald":                 # MB_SLIDE_*: 이 게임에서는 루네시티 체육관의 얼음 계단뿐 (남쪽으로 미끄러진다)
    MB_CURRENT |= {0x44: (1, 0), 0x45: (-1, 0), 0x46: (0, -1), 0x47: (0, 1)}
# 폭포: 위나 옆에서 들어서면 아래로 떠내려가고 (ForcedMovement_PushedSouthByCurrent), 아래에서는 폭포오르기로만 올라간다.
# 물줄기가 끝나는 칸까지 한 번에 간다 (field_effect.c WaterfallFieldEffect_ContinueRideOrEnd)
MB_WATERFALL = 0x13
MB_CURRENT[MB_WATERFALL] = (0, 1)

# 물 위에 놓인 다리 (pret MB_BRIDGE_OVER_OCEAN, _POND_MED, _POND_HIGH): 칸의 높이가 1 이거나 15 (여러 층) 면 파도타기로 밑을 지난다
# (IsElevationMismatchAt). 이걸 몰라 110번도로 자전거도로 밑에 있는 뉴보라 입구까지 길이 없다고 했다
BRIDGES = frozenset({0x70, 0x72, 0x73}) if R.name == "emerald" else frozenset()

ARROW_WARPS, STEP_WARPS = R.TILE_ARROW_WARPS, R.TILE_STEP_WARPS
# pret metatile_behaviors.h MB_IMPASSABLE_* -> 그 칸의 막힌 면 (event_object_movement.c IsMetatileDirectionallyImpassable:
# 지금 칸의 나가는 면, 또는 들어갈 칸의 들어오는 면이 막혀 있으면 못 감). 피드백: 달맞이산 B2F 14번째 줄은 전부
# IMPASSABLE_NORTH 라 위에서 못 내려가는데, 이걸 몰라 'DOWN' 경로를 안내 -> 동쪽 구간을 몇 시간 맴돎
BLOCKED_SIDES = {0x30: {(1, 0)}, 0x31: {(-1, 0)}, 0x32: {(0, -1)}, 0x33: {(0, 1)},
                 0x34: {(0, -1), (1, 0)}, 0x35: {(0, -1), (-1, 0)}, 0x36: {(0, 1), (1, 0)}, 0x37: {(0, 1), (-1, 0)}}


def warp_kind(behavior: int) -> str | None:
    """출구 칸의 동작: 화살표 방향(그 칸에서 한 번 더 걸어야 함), 'step'(밟으면 이동), None(작동 안 함)"""
    if behavior in ARROW_WARPS:
        return ARROW_WARPS[behavior]
    if behavior in STEP_WARPS:
        return "step"
    return None


STEPS = (("UP", 0, -1), ("DOWN", 0, 1), ("LEFT", -1, 0), ("RIGHT", 1, 0))
STEP = {d: (dx, dy) for d, dx, dy in STEPS}
OPPOSITE = {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT"}
MAX_TILES = 200 * 200


VMAP = R.BACKUP_MAP     # pret fieldmap.c COMMON_DATA struct BackupMapLayout VMap {s32 Xsize, Ysize; u16 *map} (BPRE)
VMAP_PAD = 7          # MAP_OFFSET: VMap 은 맵 둘레에 7칸씩 (Xsize = w + 15, Ysize = h + 14)


def _live_blocks(r, w: int, h: int, ring: dict | None = None) -> list[int] | None:
    """VMap 안의 이 맵 칸들. ring 을 주면 맵 바로 바깥 한 줄 (옆 맵이 이어 붙은 칸, VMAP_PAD 안쪽) 도 채운다."""
    try:
        xs, ys, mp = struct.unpack("<iiI", r.read(VMAP, 12))
        if xs != w + 2 * VMAP_PAD + 1 or ys != h + 2 * VMAP_PAD or not 0x02000000 <= mp < 0x02040000:
            return None
        raw = r.read(mp + 2 * ((VMAP_PAD - 1) * xs), 2 * xs * (h + 2))
        rows = struct.unpack(f"<{xs * (h + 2)}H", raw)
        out = []
        for y in range(h):
            out.extend(rows[(y + 1) * xs + VMAP_PAD:(y + 1) * xs + VMAP_PAD + w])
        if ring is not None:
            for y in range(-1, h + 1):
                for x in range(-1, w + 1):
                    if x in (-1, w) or y in (-1, h):
                        ring[(x, y)] = rows[(y + 1) * xs + VMAP_PAD + x]
        return out if any(out) else None
    except Exception:
        return None


def is_rom(p: int) -> bool:
    """롬 주소인지 (맵 데이터 포인터 확인)"""
    return 0x08000000 <= p < 0x0A000000


class MapGrid:
    walls: frozenset | set = frozenset()    # 비전기술로 치울 수 있는 나무와 바위 (에메랄드): 그 칸으로 가는 걸음은 'CLEAR_<방향>'

    def __init__(self, width: int, height: int, blocks: list[int], behavior: dict[int, int]):
        self.w, self.h = width, height
        self.blocks = blocks
        self.behavior_of = behavior  # 메타타일 ID -> behavior
        self.can_surf = False        # SURF 를 아는 포켓몬 + Soul 배지: 땅(높이 3)에서 물로 들어갈 수 있음
        self.can_climb = False       # 폭포오르기를 쓸 수 있음
        self.beyond: dict = {}       # 맵 바로 바깥 칸 (옆 맵) -> 블록. 모르면 비어 있음

    @classmethod
    def read(cls, r, header_addr: int, cache: dict | None = None) -> "MapGrid | None":
        """r: read(addr, n) 를 가진 객체. 읽을 수 없으면 None.
        칸 정보는 게임이 실제로 쓰는 VMap(RAM) 을 먼저 읽는다: 스크립트의 setmetatile 로 바뀐 칸(갈색 체육관 전기 문,
        pret VermilionCity_Gym SetBeamsOff)은 ROM 레이아웃에는 그대로 '막힘' 이라, 스위치를 다 찾아도 서지까지 길이
        없다고 계산됐다 (피드백 game1~4: 'go_to Lt. Surge' no route)."""
        u32 = lambda a: struct.unpack("<I", r.read(a, 4))[0]
        layout = u32(header_addr)
        if not is_rom(layout):
            return None
        if cache is not None and layout in cache:
            w, h, rom_blocks, behavior, attrs_of = cache[layout]
        else:
            w, h, _border, mp, prim, sec = struct.unpack("<iiIIII", r.read(layout, 0x18))
            if not (0 < w and 0 < h and w * h <= MAX_TILES and is_rom(mp)):
                return None
            rom_blocks = list(struct.unpack(f"<{w * h}H", r.read(mp, w * h * 2)))
            behavior, attrs_of = {}, []
            for ts, base, count in ((prim, 0, NUM_METATILES_IN_PRIMARY),
                                    (sec, NUM_METATILES_IN_PRIMARY, NUM_METATILES_TOTAL - NUM_METATILES_IN_PRIMARY)):
                if is_rom(ts) and is_rom(attrs := u32(ts + ATTR_PTR)):
                    attrs_of.append((attrs, base, count))
            if cache is not None:
                cache[layout] = (w, h, rom_blocks, behavior, attrs_of)
        ring: dict = {}
        blocks = _live_blocks(r, w, h, ring) or rom_blocks
        for attrs, base, count in attrs_of:   # 처음 보는 메타타일만 behavior 를 읽는다
            ids = sorted({b & 0x3FF for b in blocks if base <= (b & 0x3FF) < base + count} - behavior.keys())
            if not ids:
                continue
            lo, hi = ids[0] - base, ids[-1] - base + 1
            data = r.read(attrs + ATTR_SIZE * lo, ATTR_SIZE * (hi - lo))
            for mid in ids:
                behavior[mid] = struct.unpack_from("<" + ATTR_TYPE, data, ATTR_SIZE * (mid - base - lo))[0] & ATTR_BEHAVIOR
        grid = cls(w, h, blocks, behavior)
        grid.beyond = ring
        return grid

    def inside(self, x: int, y: int) -> bool:
        return 0 <= x < self.w and 0 <= y < self.h

    def block(self, x: int, y: int) -> int:
        return self.blocks[y * self.w + x]

    def behavior(self, x: int, y: int) -> int:
        return self.behavior_of.get(self.block(x, y) & 0x3FF, 0)

    def elevation(self, x: int, y: int) -> int:
        return self.block(x, y) >> 12

    def solid(self, x: int, y: int) -> bool:
        return bool(self.block(x, y) >> 10 & 3)

    def step(self, x: int, y: int, z: int, dx: int, dy: int, blocked: set) -> tuple[int, int, int] | None:
        """(x,y) 높이 z 에서 한 칸 걸으면 도착하는 (x,y,z). 화살표 칸이나 물살이면 미끄러져 멈추는 곳. 못 가면 None."""
        r = self._step1(x, y, z, dx, dy, blocked)
        if r is None:
            return None
        if self.falls(x, y, dx, dy):
            if self.behavior(x, y) not in WATER:
                return None                              # 땅에서 폭포로는 올라타지 못한다
            if dy < 0:
                return self._climb(r, blocked)
        if self.behavior(r[0], r[1]) in MB_CURRENT:
            return self._drift(r, blocked)
        if self.behavior(r[0], r[1]) not in MB_SPIN:
            return r
        d = MB_SPIN[self.behavior(r[0], r[1])]
        for _ in range(100):
            b = self.behavior(r[0], r[1])
            if b == MB_STOP_SPINNING:
                break
            d = MB_SPIN.get(b, d)
            nxt = self._step1(*r, *d, blocked)
            if nxt is None:
                break
            r = nxt
        return r

    def falls(self, x: int, y: int, dx: int, dy: int) -> bool:
        """(x,y) 에서 이쪽 칸이 폭포인가 (이미 폭포 위라면 아니다)"""
        return (self.inside(x + dx, y + dy) and self.behavior(x + dx, y + dy) == MB_WATERFALL
                and self.behavior(x, y) != MB_WATERFALL)

    def _climb(self, r: tuple[int, int, int] | None, blocked: set) -> tuple[int, int, int] | None:
        while r and self.behavior(r[0], r[1]) == MB_WATERFALL:
            r = self._step1(*r, 0, -1, blocked)
        return r if self.can_climb else None

    def _drift(self, r: tuple[int, int, int], blocked: set) -> tuple[int, int, int] | None:
        """물살에 올라탄 칸에서 밀려가 멈추는 칸. 끝없이 도는 물살이면 None"""
        for _ in range(400):
            d = MB_CURRENT.get(self.behavior(r[0], r[1]))
            nxt = d and self._step1(*r, *d, blocked)
            if not nxt:
                return r
            r = nxt
        return None

    def afloat(self, x: int, y: int, z: int) -> bool:
        """(x,y) 에 높이 z 로 있으면 물 위인가: 물 칸이거나, 다리 밑을 지나는 중 (높이 1)"""
        b = self.behavior(x, y)
        return b in WATER or z == 1 and b in BRIDGES

    def _step1(self, x: int, y: int, z: int, dx: int, dy: int, blocked: set) -> tuple[int, int, int] | None:
        nx, ny = x + dx, y + dy
        if not self.inside(nx, ny) or (nx, ny) in blocked:
            return None
        b = self.behavior(nx, ny)
        if (dx, dy) in BLOCKED_SIDES.get(self.behavior(x, y), ()) or (-dx, -dy) in BLOCKED_SIDES.get(b, ()):
            return None
        if b in MB_JUMP:  # 턱: 그 방향으로만 넘어서 두 칸 이동
            if MB_JUMP[b] != (dx, dy):
                return None
            nx, ny = nx + dx, ny + dy
            if not self.inside(nx, ny) or (nx, ny) in blocked or self.solid(nx, ny):
                return None
            # 내린 칸의 높이가 된다 (ObjectEventUpdateElevation). 피드백 11:28 (에메랄드 game1): 위층 높이 5 를 그대로 들고 내려,
            # 턱 아래 (높이 3) 로만 갈 수 있는 LilycoveCity 바닷가와 아쿠아단 아지트까지 '길이 없다' 고 했다
            t = self.elevation(nx, ny)
            return nx, ny, (z if t == 15 or self.elevation(x, y) == 15 else t)
        if self.solid(nx, ny):
            return None
        # pret field_player_avatar.c: 물 위(파도타기 중)에서는 물로만 가고, 높이 3 인 땅으로만 내린다 (CanStopSurfing).
        # 땅에서 물로는 SURF 가 있을 때 높이 3 에서만 (IsPlayerFacingSurfableFishableWater). 물 칸 높이는 1
        on_water = self.afloat(x, y, z)
        if b in WATER:
            if on_water:
                return nx, ny, 1
            return (nx, ny, 1) if self.can_surf and z == 3 else None
        if on_water:
            if b in BRIDGES and self.elevation(nx, ny) in (1, 15):
                return nx, ny, 1
            return (nx, ny, 3) if self.elevation(nx, ny) == 3 else None
        t = self.elevation(nx, ny)
        if z not in (0, 15) and t not in (0, 15) and t != z:  # 높이가 다르면 못 감 (다리/절벽)
            return None
        # pret event_object_movement.c ObjectEventUpdateElevation: 지금 칸이나 떠난 칸이 15 면 높이 유지, 아니면 지금
        # 칸 높이 (0 이면 0 -> IsElevationMismatchAt 은 높이 0 이면 어디든 갈 수 있음: 계단 칸). 전에는 0 칸에서 이전
        # 높이를 유지해 사파리존 바위 계단 (MB_ROCK_STAIRS, 높이 0) 위 높은 땅에 못 올라가는 것으로 계산했다
        return nx, ny, (z if t == 15 or self.elevation(x, y) == 15 else t)

    def routes(self, sx: int, sy: int, blocked: set, limit: int = 4000,
               start_z: int | None = None) -> dict[tuple[int, int], list[str]]:
        """시작점에서 걸어서 닿는 모든 칸 -> 방향 목록. start_z: 게임이 기억하는 플레이어 높이.
        피드백: 달맞이산 B2F (31,13) 사다리 칸(높이 0)에 서 있으면 실제 높이를 몰라 3 으로 가정 ->
        지도로는 'UP 2' 인데 높이가 달라 못 감 -> go_to 를 40번 반복."""
        if not self.inside(sx, sy):
            return {}
        z = self.elevation(sx, sy)
        if z in (0, 15):
            # pret IsElevationMismatchAt: 높이 0 이면 어느 높이로도 나갈 수 있다. 동굴 입구 (높이 0) 로 막 나왔을 때가 그렇다
            # (에메랄드 그랜드시티 챔피언로드 출구 (18,27) 은 둘레가 모두 높이 7)
            z = 0 if start_z == 0 and z == 0 else start_z if start_z not in (None, 0, 15) else 3
        start = (sx, sy, z)
        prev: dict[tuple, tuple | None] = {start: None}
        q = deque([start])
        while q and len(prev) < limit:
            cur = q.popleft()
            for name, dx, dy in STEPS:
                nxt = self.step(*cur, dx, dy, blocked)
                if nxt and nxt not in prev:
                    # 땅 -> 물 한 걸음은 'SURF_<방향>': go_to 가 물을 보고 A, YES 로 파도타기를 시작한다
                    surf = self.behavior(nxt[0], nxt[1]) in WATER and not self.afloat(*cur)
                    prev[nxt] = (cur, "SURF_" + name if surf else "FALLS_" + name if self.falls(*cur[:2], dx, dy)
                                 else "CLEAR_" + name if nxt[:2] in self.walls else name)
                    q.append(nxt)
        out: dict[tuple[int, int], list[str]] = {}
        for node in prev:
            xy = node[:2]
            if xy in out:
                continue
            path, n = [], node
            while prev[n] is not None:
                n, name = prev[n]
                path.append(name)
            out[xy] = path[::-1]
        return out


def compress(path: list[str]) -> str:
    """['LEFT','LEFT','UP'] -> 'LEFT 2, UP 1'"""
    parts: list[list] = []
    for d in path:
        if parts and parts[-1][0] == d:
            parts[-1][1] += 1
        else:
            parts.append([d, 1])
    return ", ".join(f"{d} {n}" for d, n in parts)


def route_to(reach: dict, targets: list[tuple[int, int]], final: str | None = None) -> list[str] | None:
    """targets 중 가장 짧게 닿는 칸까지의 경로. final 이 있으면 마지막에 한 걸음 더."""
    best = None
    for t in targets:
        p = reach.get(t)
        if p is not None and (best is None or len(p) < len(best)):
            best = p
    if best is None:
        return None
    return best + ([final] if final else [])


def neighbours(x: int, y: int) -> list[tuple[tuple[int, int], str]]:
    """사람/물건 옆 칸과, 그 칸에서 바라봐야 하는 방향."""
    return [((x, y + 1), "UP"), ((x, y - 1), "DOWN"), ((x + 1, y), "LEFT"), ((x - 1, y), "RIGHT")]


def read_connections(r, header_addr: int) -> list[tuple[str, int, int]]:
    """[(방향 이름, group, num)]"""
    u32 = lambda a: struct.unpack("<I", r.read(a, 4))[0]
    conns = u32(header_addr + 0x0C)
    if not is_rom(conns):
        return []
    count, ptr = struct.unpack("<iI", r.read(conns, 8))
    if not (0 < count <= 8 and is_rom(ptr)):
        return []
    raw = r.read(ptr, 12 * count)
    out = []
    for i in range(count):
        d = raw[i * 12]
        if d in CONNECTION_DIRS:
            out.append((CONNECTION_DIRS[d], raw[i * 12 + 8], raw[i * 12 + 9]))
    return out


def edge_tiles(grid: MapGrid, direction: str) -> tuple[list[tuple[int, int]], str]:
    """맵 가장자리 칸들과, 그 칸에서 한 번 더 걸어야 하는 방향.
    피드백(game3): 연분홍시티 (47,23) 에서 RIGHT 0 반복 - pret 연결 offset 10 이라 15번도로 (0,13) 은 벽. 옆 맵 쪽 칸이
    막혀 있으면 (VMap 바깥 줄의 충돌 비트) 그 가장자리 칸은 뺀다"""
    if direction == "NORTH":
        tiles, d, out = [(x, 0) for x in range(grid.w)], "UP", (0, -1)
    elif direction == "SOUTH":
        tiles, d, out = [(x, grid.h - 1) for x in range(grid.w)], "DOWN", (0, 1)
    elif direction == "WEST":
        tiles, d, out = [(0, y) for y in range(grid.h)], "LEFT", (-1, 0)
    else:
        tiles, d, out = [(grid.w - 1, y) for y in range(grid.h)], "RIGHT", (1, 0)
    beyond = getattr(grid, "beyond", {}) or {}
    if beyond:
        # 피드백(에메랄드 game1): 106번도로 (48,19) 아래는 연결된 맵이 없는 칸 (pret offset 60: 무로마을은 x=60 부터).
        # 게임은 그런 칸을 MAPGRID_UNDEFINED (0x3FF) 로 채우고 막힌 것으로 본다
        shut = lambda b: b == 0x3FF or b >> 10 & 3
        open_ = [(x, y) for x, y in tiles if not shut(beyond.get((x + out[0], y + out[1]), 0))]
        if open_:
            tiles = open_
    return tiles, d
