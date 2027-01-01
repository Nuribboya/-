"""지금 자리에서 보이는 것과 갈 수 있는 길 (firered.FireRedMemory.surroundings 가 부른다).

사람/물건, 표지판/기계, 출구(문/계단/사다리), 맵 끝을 찾아 AI 에게 보여 줄 문장으로 만들고, 각 목표까지의 길을
mem.routes 에 남긴다 (go_to 가 그대로 걷는다)."""

from __future__ import annotations

import struct
import time

from .firered import (DIR_NAMES, G_MAP_HEADER, G_OBJECT_EVENTS, MAP_OFFSET, MB_COUNTER, OBJECT_EVENT_COUNT,
                      OBJECT_EVENT_SIZE, SURF_GFX, gfx_name, relative)
from .maps import map_name
from .pathing import (OPPOSITE, STEP, WATER, MapGrid, compress, edge_tiles, is_rom, neighbours, read_connections, route_to,
                      warp_kind)
from .rom import R
from . import puzzles_emerald

GFX_BOULDER = R.GFX_BOULDER              # OBJ_EVENT_GFX_PUSHABLE_BOULDER: 챔피언로드 바위 밀기 (boulders.py)
SIGN_SEEN = 8                 # 표지판/기계는 이만큼 가까워야 목록에 보인다 (길은 멀어도 남긴다)
NO_PATH = "; no walkable path from here"


class Nearby:
    def __init__(self, mem, group: int, num: int, px: int, py: int, radius: int):
        self.mem, self.group, self.num, self.px, self.py, self.radius = mem, group, num, px, py, radius
        self.found: list[tuple[int, str]] = []                 # (거리, 문장)
        self.people: list[tuple[int, int, int, str]] = []      # (x, y, 거리, 이름)
        self.far_people: list[tuple[int, int, int, str]] = []
        self.unseen: set[tuple[int, int]] = set()              # 투명해서 목록에 없지만 길을 막는 것 (켈리몬)
        self.facing = ""
        self.player_z = None
        self.grid = self.reach = None                          # 맵 충돌 정보, 갈 수 있는 칸 -> 길

    def look(self, limit: int) -> tuple[str, list[str]]:
        """(플레이어가 보는 쪽, 문장들). mem 에 boulders / surfing / reach / routes 를 남긴다"""
        self._find_people()
        try:
            self._find_paths()
        except Exception:     # 못 읽으면 예전처럼 방향만 알려 준다
            self.grid = self.reach = None
        self.mem.routes = {}
        self.mem.edge_spots = set()
        self._list_people()
        try:
            self._list_signs()
        except Exception:
            pass
        self._list_exits()
        edges = self._map_edges() if self.grid is not None and self.reach is not None else []
        self.found.sort(key=lambda t: t[0])
        # 출구는 멀어도 전부 남긴다. 피드백(스크린샷): 달맞이산 B2F (31,13) 에서 진짜 길인 (5,10) 사다리가 26칸 떨어져
        # 가까운 사람/아이템 10개에 밀려 목록에서 빠짐 -> 공략이 '목록에서 사다리를 찾아라' 로 바뀌고, 가장 가까운
        # (방금 내려온) 사다리로 올라가 B1F (17,5) <-> B2F (31,11) 를 4판이 같이 맴돎
        exits = [t for t in self.found if t[1].startswith(("EXIT", "You are standing ON"))]
        others = [t for t in self.found if t not in exits][:max(limit - len(exits), 4)]
        return self.facing, [t[1] for t in sorted(exits + others, key=lambda t: t[0])] + edges

    # ---- 읽기 ----
    def _find_people(self) -> None:
        """게임이 띄워 둔 사람/물건 (pret struct ObjectEvent) + 화면 밖이라 지워진 사람"""
        live_ids: set[int] = set()
        boulders: set[tuple[int, int]] = set()
        self.mem.boulders = boulders
        raw = self.mem.r.read(G_OBJECT_EVENTS, OBJECT_EVENT_SIZE * OBJECT_EVENT_COUNT)
        for i in range(OBJECT_EVENT_COUNT):
            o = raw[i * OBJECT_EVENT_SIZE:(i + 1) * OBJECT_EVENT_SIZE]
            if not o[0] & 1:          # active
                continue
            if o[2] & 1:              # isPlayer
                self.facing = DIR_NAMES.get(o[0x18] & 0xF, "")
                self.mem.surfing = o[5] in SURF_GFX  # event_objects.h OBJ_EVENT_GFX_RED_SURF 2 / GREEN_SURF 9
                self.player_z = o[0x0B] & 0xF  # currentElevation (pret struct ObjectEvent +0x0B, 낮은 4비트)
                continue
            if o[9] != self.num or o[10] != self.group:
                continue
            live_ids.add(o[8])        # 게임이 이미 띄운 사람 (보이지 않게 해 둔 사람도)
            ox, oy = struct.unpack_from("<hh", o, 0x10)
            ox, oy = ox - MAP_OFFSET, oy - MAP_OFFSET
            if o[1] >> 5 & 1:         # invisible
                # 피드백 16:29 (game1/4): 120번도로 (20,11) 의 투명한 켈리몬에게 막혀 'DOWN 0' 만 되풀이했다 -> 안 보여도 막힌 칸
                if R.name == "emerald" and o[5] == puzzles_emerald.GFX_KECLEON:
                    self.unseen.add((ox, oy))
                continue
            if o[5] == GFX_BOULDER:
                boulders.add((ox, oy))
            dist = self._dist(ox, oy)
            # 먼 사람은 목록엔 안 넣지만 길 계산/go_to 에는 쓴다. 피드백(game2): 갈색 체육관 입구 (5,19) 에서 17칸 위
            # 서지 (5,2) 가 빠져 공략의 'go_to Lt. Surge' 가 no route
            (self.far_people if dist > self.radius else self.people).append((ox, oy, dist, gfx_name(o[5])))
        # 화면 밖 인물은 게임이 메모리에서 지운다 (피드백: 연구소 (11,11) 에서 8칸 위 오크가 목록에 없어
        # 'go_to Professor Oak' -> no route). 맵 데이터(ROM)의 인물 배치를 읽어 숨김 플래그가 꺼진 사람을 더한다
        try:
            self.people += self.mem._offscreen_people(self.px, self.py, self.radius, live_ids)
        except Exception:
            pass
        if R.name == "emerald":
            hidden = [p for p in self.people if p[3] == "Kecleon"]
            self.unseen |= {(p[0], p[1]) for p in hidden}
            self.people = [p for p in self.people if p not in hidden]

    def _find_paths(self) -> None:
        """실제로 걸어갈 수 있는 길 (맵 충돌 정보)"""
        mem, here = self.mem, (self.px, self.py)
        self.grid = grid = MapGrid.read(mem.r, G_MAP_HEADER, mem._grid_cache)
        if grid is None:
            return
        grid.can_surf = bool(getattr(mem, "can_surf", False))
        grid.can_climb = "waterfall" in getattr(mem, "caps", ())
        now = time.time()
        avoid = {t for t, until in getattr(mem, "bad_tiles", {}).get((self.group, self.num), {}).items() if until > now}
        if R.name == "emerald":
            avoid |= puzzles_emerald.grim_sight(map_name(self.group, self.num))
        people = {(o[0], o[1]) for o in self.people + self.far_people}
        # 에메랄드: 풀베기/바위깨기를 쓸 수 있으면 나무와 금 간 바위는 막힌 칸이 아니다 (go_to 가 치우고 지나간다)
        clear = getattr(mem, "can_clear", ())
        grid.walls = {(o[0], o[1]) for o in self.people + self.far_people if o[3] in clear}
        mem.walls = grid.walls
        people = (people | self.unseen) - grid.walls
        blocked = people | avoid
        # 피드백(game2): 1F 에서 (5,6) 사다리로 가는 경로가 중간의 다른 사다리 (19,14) 를 밟고 지나가
        # B1F 로 떨어짐 -> 다시 올라와 또 떨어지는 순환. 밟으면 이동하는 칸(사다리/구멍)은 목적지일 때만 밟는다
        blocked |= mem._step_warp_tiles(grid) - {here}
        name = map_name(self.group, self.num) if R.name == "emerald" else ""
        from .world import GATES
        need, shut = GATES.get(R.name, {}).get(name, ("", frozenset()))
        if need and need not in getattr(mem, "caps", ()):
            blocked |= shut
        gates = puzzles_emerald.read_gates(mem, name)
        self.reach = puzzles_emerald.routes(name, grid, *here, blocked, start_z=self.player_z, gates=gates)
        if avoid:
            # 피드백(game4): 블루시티 체육관 이슬 앞 (8,8) 에서 출구가 'no walkable path'. 원작 맵으로는 길이 있음
            # (7번 줄 -> 오른쪽 기둥 -> 아래). 트레이너가 다가오며 막았던 칸을 잠깐 '못 가는 칸'으로 기억해 하나뿐인
            # 통로가 끊긴 것. 잠깐 피하는 칸 때문에 아예 못 가게 되진 않게, 그 칸을 빼고 다시 찾은 길로 채운다.
            # 지금 사람이 서 있는 칸은 계속 막힌 칸이다 (피드백 game4: 13번도로 다리에서 사람 쪽으로 'UP 0' 만 8번)
            for xy, path in puzzles_emerald.routes(name, grid, *here, blocked - (avoid - people), start_z=self.player_z, gates=gates).items():
                if xy not in avoid:
                    self.reach.setdefault(xy, path)
        mem.reach, mem.reach_from = self.reach, here
        if R.name == "emerald":                                # 괴력 바위 풀기 (boulders_hoenn): 화면 밖 바위까지
            mem.floor = (grid, blocked, {(o[0], o[1]) for o in self.people + self.far_people if o[3].startswith("boulder")}, self.player_z)

    def _events(self) -> bytes | None:
        """pret struct MapEvents: 사람/출구/표지판 수와 위치"""
        events = self.mem.u32(G_MAP_HEADER + 4)
        return self.mem.r.read(events, 0x14) if is_rom(events) else None

    # ---- 길 설명 ----
    def _dist(self, x: int, y: int) -> int:
        return abs(x - self.px) + abs(y - self.py)

    def _side(self, x: int, y: int) -> str:
        return relative(x - self.px, y - self.py)

    def _remember(self, kind: str, path: list | None, *names: str) -> None:
        """go_to 가 이 이름들로 이 길을 찾는다 (먼저 적힌 길이 우선)"""
        if path is not None:
            for n in names:
                self.mem.routes.setdefault(n.lower(), (kind, path))

    def _way_to_talk(self, spots: list) -> tuple[str, list | None]:
        """spots = [(설 칸, 바라볼 쪽)] 중 가장 가까운 곳까지. (설명, 길): 길의 마지막 한 걸음 = 그쪽을 바라봄"""
        if self.reach is None:
            return "", None
        ways = [(self.reach[t], face) for t, face in spots if self.reach.get(t) is not None]
        if not ways:
            return NO_PATH, None
        path, face = min(ways, key=lambda w: len(w[0]))
        return f"; to talk: {compress(path) + ', ' if path else ''}then face {face} and press A", path + [face]

    def _way_out(self, tiles: list, kinds: dict) -> tuple[str, list | None]:
        """출구 칸들 중 가장 가까운 곳까지. 화살표 출구는 그 칸까지 가서 화살표 방향으로 한 걸음 더"""
        if self.reach is None:
            return "", None
        path = None
        for t in tiles:
            p = self.reach.get(t)
            if p is None:
                continue
            p = p + ([kinds[t]] if kinds.get(t) in STEP else [])
            if p and (path is None or len(p) < len(path)):
                path = p
        if path is None:  # 목표 칸 자체가 막힌 칸(문)일 수 있음: 옆 칸에서 들어간다
            for t in tiles:
                for nb, face in neighbours(*t):
                    p = self.reach.get(nb)
                    if p is not None and (path is None or len(p) + 1 < len(path)):
                        path = p + [face]
        return (NO_PATH if path is None else f"; walk: {compress(path)}"), path

    def _talk_spots(self, ox: int, oy: int) -> list:
        """옆 칸 + 계산대 너머 칸. pret field_control_avatar.c: 바라본 칸이 MB_COUNTER(0x80) 면 한 칸 더 너머의
        사람과 말한다 (피드백: 포켓몬센터 간호사 'no walkable path' -> 'go_to Nurse' 40번)"""
        spots = neighbours(ox, oy)
        if R.name == "emerald" and self.grid is not None:
            # 피드백 16:29 (game1/4): 다리 위의 성호에게 말을 걸러 다리 밑 물 (13,14) 로 가려 했다. 물과 땅은 높이가 달라 말이 안 걸린다
            wet = lambda x, y: self.grid.inside(x, y) and self.grid.behavior(x, y) in WATER
            spots = [s for s in spots if not wet(*s[0]) or wet(ox, oy)]
        if self.grid is not None:
            for (nx, ny), face in list(spots):
                try:
                    counter = self.grid.inside(nx, ny) and self.grid.behavior(nx, ny) == MB_COUNTER
                except Exception:
                    counter = False
                if counter:
                    dx, dy = STEP[face]
                    spots.append(((nx - dx, ny - dy), face))
        return spots

    # ---- 목록 만들기 ----
    def _list_people(self) -> None:
        for ox, oy, dist, name in self.people:
            text, path = self._way_to_talk(self._talk_spots(ox, oy))
            self.found.append((dist, f"{name} at x={ox}, y={oy} ({self._side(ox, oy)}{text})"))
            self._remember("talk", path, name, f"{name} at x={ox}, y={oy}")
        for ox, oy, _, name in self.far_people:
            self._remember("talk", self._way_to_talk(self._talk_spots(ox, oy))[1], name, f"{name} at x={ox}, y={oy}")

    def _list_signs(self) -> None:
        """표지판/PC/기계 (pret BgEvent, 12바이트: x, y, elevation, kind). 피드백(game3): 빌의 집에서 '기계(PC)를
        쓰라' 는데 PC 가 목록에 없어 위아래만 왕복 -> 가까운 것은 말 걸 수 있는 목표로 넣는다"""
        ev = self._events()
        if ev is None:
            return
        count, ptr = ev[3], struct.unpack_from("<I", ev, 0x10)[0]
        if not (0 < count <= 64 and is_rom(ptr)):
            return
        for bx, by, _z, kind in struct.iter_unpack("<hhBB6x", self.mem.r.read(ptr, 12 * count)):
            if kind > 4:   # 5 이상 = 숨은 도구/비밀기지
                continue
            # kind 1~4 = 그 방향을 보고 있을 때만 반응 (pret BG_EVENT_PLAYER_FACING_NORTH/SOUTH/EAST/WEST).
            # 피드백(game3/4): 저택 1F 석상 (5,5) 는 NORTH 전용인데 위쪽 (5,4) 에서 아래를 보고 A 만 반복
            need = {1: "UP", 2: "DOWN", 3: "RIGHT", 4: "LEFT"}.get(kind)
            text, path = self._way_to_talk([t for t in self._talk_spots(bx, by) if need is None or t[1] == need])
            dist = self._dist(bx, by)
            if dist <= SIGN_SEEN:
                self.found.append((dist, f"sign or machine at x={bx}, y={by} ({self._side(bx, by)}{text})"))
            # 먼 것도 go_to 경로는 남긴다. 피드백(game1~4): 갈색 체육관 스위치 쓰레기통이 9칸 이상
            # 떨어져 있어 공략의 'go_to sign or machine at x=9, y=12' 가 no route -> 입구에서 맴돔
            self._remember("talk", path, f"sign or machine at x={bx}, y={by}", f"sign at x={bx}, y={by}")

    def _list_exits(self) -> None:
        """문/계단/사다리/매트 (pret WarpEvent, 8바이트)"""
        ev = self._events()
        if ev is None:
            return
        count, ptr = ev[1], struct.unpack_from("<I", ev, 8)[0]
        if not (0 < count <= 64 and is_rom(ptr)):
            return
        groups = self._exit_groups(self.mem.r.read(ptr, 8 * count))
        # 출구 칸의 실제 동작 (메타타일 behavior). 이벤트에 출구로 적혀 있어도 작동하지 않는 칸이 있다
        # (피드백: 집 1층 매트 (4,8)(5,8) 중 (4,8) 만 SOUTH_ARROW_WARP -> (5,8) 에서 DOWN 만 반복)
        kinds = {}
        if self.grid is not None:
            kinds = {t: warp_kind(self.grid.behavior(*t)) for _, _, tiles in groups for t in tiles if self.grid.inside(*t)}
        trust = any(k is not None for k in kinds.values())  # 하나도 안 보이면 behavior 를 못 읽은 것
        for dest, wy, tiles in groups:
            if trust:
                tiles = [t for t in tiles if kinds.get(t) is not None]
            if tiles:
                self._list_exit(dest, wy, tiles, kinds, trust)

    @staticmethod
    def _exit_groups(raw: bytes) -> list[tuple]:
        """(목적지, y, 칸들): 같은 줄에 붙어 있고 같은 곳으로 가는 칸은 한 출구"""
        rows: dict[tuple, list[tuple[int, int]]] = {}
        for wx, wy, _elev, _wid, wnum, wgroup in struct.iter_unpack("<hhBBBB", raw):
            dest = "the previous area" if (wnum, wgroup) == (0x7F, 0x7F) else map_name(wgroup, wnum)
            rows.setdefault((dest, wy), []).append((wx, wy))
        # 피드백(game1/4): 15번도로 관문 서쪽 문 (1,6) 과 동쪽 문 (11,6) 이 같은 줄, 같은 목적지라 한 출구로 묶임 ->
        # 동쪽 문 위에서 'Route15 at x=1, y=6' 이 'RIGHT 1' (들어온 문) 이 됨. 붙어 있지 않은 칸은 다른 출구로 나눈다
        out: list[tuple] = []
        for (dest, wy), tiles in rows.items():
            run: list = []
            for t in sorted(set(tiles)):
                if not run or t[0] - run[-1][0] > 1:
                    run = []
                    out.append((dest, wy, run))
                run.append(t)
        return out

    def _list_exit(self, dest: str, wy: int, tiles: list, kinds: dict, trust: bool) -> None:
        px, py = self.px, self.py
        xs = [t[0] for t in tiles]
        # 같은 곳으로 가는 출구가 여럿 (달맞이산 사다리): 'MtMoon_B1F at x=5, y=6' 처럼 집어서 갈 수 있게.
        # 피드백(game3/4): 아지트 B3F 계단 (18,2) 위에서도 공략의 'RocketHideout_B2F at x=18, y=2' 가 통하게 늘 적는다
        names = [dest, *(f"{dest} at x={tx}, y={wy}" for tx in xs)]
        nx = min(xs, key=lambda v: abs(v - px))            # 가장 가까운 칸 기준으로 방향을 알려 준다
        dist = self._dist(nx, wy)
        here = kinds.get((px, py)) if (px, py) in tiles else None
        if dist == 0 and here == "step" and self.reach:
            # 피드백(스크린샷): 달맞이산 B1F 사다리 (17,5)(22,18) 위에 도착한 채로 go_to -> 'DOWN 0' 반복.
            # 사다리/구멍처럼 밟으면 이동하는 칸은 위에 서 있어서는 작동하지 않는다: 내려섰다가 다시 밟는다
            off = next((d for d in ("DOWN", "UP", "LEFT", "RIGHT")
                        if self.reach.get((px + STEP[d][0], py + STEP[d][1])) == [d]), None)
            if off:
                self.found.append((-1, f"You are standing ON the EXIT to {dest} (a ladder/hole works only when you "
                                       f"step onto it): walk {off} 1, then {OPPOSITE[off]} 1 to use it"))
                self._remember("exit", [off, OPPOSITE[off]], *names)
                return
        if dist == 0 and (not trust or here):  # 출구 매트: 올라선 뒤 화살표 방향으로 한 번 더
            d = here if here in STEP else "DOWN"
            self.found.append((-1, f"You are standing ON the EXIT to {dest}: walk {d} 1 more step to go through it"
                                   + ("" if trust else " (an exit on a top or side wall needs UP/LEFT/RIGHT instead)")))
            self._remember("exit", [d], *names)
            return
        where = f"x={xs[0]}" if len(xs) == 1 else f"x={xs[0]}..{xs[-1]}"
        text, path = self._way_out(tiles, kinds)
        self.found.append((dist, f"EXIT (door/stairs/mat) at {where}, y={wy} -> {dest} ({self._side(nx, wy)}{text})"))
        self._remember("exit", path, *names)

    def _map_edges(self) -> list[str]:
        """맵 끝으로 이어지는 길 (Route 1 등)"""
        try:
            conns = read_connections(self.mem.r, G_MAP_HEADER)
        except Exception:
            conns = []
        edges = []
        for direction, cg, cn in conns:
            dest = map_name(cg, cn)
            tiles, step = edge_tiles(self.grid, direction)
            if R.name == "emerald" and sum(d == direction for d, _, _ in conns) > 1:      # 한쪽 끝에 맵이 둘: 이 맵으로 나가는 칸만
                from .world import forked
                tiles = [(e.x, e.y) for e in forked(map_name(self.group, self.num)) if e.to == dest and e.how == f"edge {step}"] or tiles
            path = route_to(self.reach, tiles, step)
            edges.append(f"MAP EDGE {direction} -> {dest}" + (": no walkable path from here" if path is None
                                                             else f"; walk: {compress(path)}"))
            self._remember("exit", path, direction, f"MAP EDGE {direction}", dest)
        if R.name == "emerald":
            from .world import forked
            for e in forked(map_name(self.group, self.num)):       # 'go_to Route117 at x=19, y=10' 로 어느 칸인지까지 고른다
                if (path := self.reach.get((e.x, e.y))) is not None:
                    self.mem.edge_spots.add((e.x, e.y))
                    self._remember("exit", path + [e.how[5:]], f"{e.to} at x={e.x}, y={e.y}")
        return edges
