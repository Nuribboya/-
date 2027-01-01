"""게임(롬)마다 다른 숫자를 모아 둔 곳: 메모리 주소, 저장 데이터의 자리, 배지 플래그, 바닥 타일.

다른 파일은 숫자를 직접 쓰지 않고 R.이름 으로 읽는다. 다음 판(에메랄드)은 이 표의 둘째 칸으로 돌아간다.
출처: pret/pokefirered (BPRE v1.0) 와 pret/pokeemerald (BPEE) 의 symbols 브랜치와 include/global.h, constants/flags.h.
에메랄드 칸은 심볼표에서 옮긴 값이다. 실제 롬으로는 emerald_check 가 보는 것 (저장, 파티, 맵, 표) 만 확인했다. None = 그 게임에 없는 것.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

# 이름: (파이어레드, 에메랄드)
ADDRESSES = {
    # RAM: 저장과 파티
    "SAVE_BLOCK1_PTR": (0x03005008, 0x03005D8C),
    "SAVE_BLOCK2_PTR": (0x0300500C, 0x03005D90),
    "POKEMON_STORAGE_PTR": (0x03005010, 0x03005D94),
    "PLAYER_PARTY_COUNT": (0x02024029, 0x020244E9),
    "PLAYER_PARTY": (0x02024284, 0x020244EC),
    "ENEMY_PARTY": (0x0202402C, 0x02024744),
    "PARTIES": (0x02024028, 0x020244E8),  # 여기부터 마리 수와 두 파티(600씩)가 붙어 있다 (순서는 판마다 다르다)
    # RAM: 화면과 필드
    "MAIN": (0x030030F0, 0x030022C0),
    "VBLANK_COUNTER": (0x03003114, 0x030022E4),  # gMain.vblankCounter1
    "MAP_HEADER": (0x02036DFC, 0x02037318),  # struct MapHeader: +0x04 = const struct MapEvents *events
    "OBJECT_EVENTS": (0x02036E38, 0x02037350),  # struct ObjectEvent[16], 0x24 바이트씩
    "BACKUP_MAP": (0x03005040, 0x03005DC0),  # {s32 Xsize, Ysize; u16 *map}
    "FIELD_LOCKED": (0x03000F9C, 0x03000F2C),  # 문, 계단, 배틀 시작 연출, 대사 중이면 1
    "TASKS": (0x03005090, 0x03005E00),  # 0x28 바이트 x 16: func +0, isActive +4, data +8
    "MENU": (0x0203ADE4, 0x0203CD90),  # menu.c sMenu (cursorPos +2). 같은 이름이 여럿이라 크기 0xC 인 것
    "START_MENU_CURSOR": (0x020370F4, 0x0203760E),
    "START_MENU_LIST": (None, 0x0203760F),  # sNumStartMenuActions, 바로 뒤에 sCurrentStartMenuActions[9]
    "TASK_OPTIONS": (None, 0x080BA86C),  # 설정 화면에서 고르는 중 (option_menu.c Task_OptionMenuProcessInput)
    "PARTY_MENU": (0x0203B0A0, 0x0203CEC8),  # slotId +9
    "TARGET_CURSOR": (0x03004FF4, 0x03005D74),  # gMultiUsePlayerCursor (u8): 2:2 에서 때릴 상대를 고르는 커서의 자리 번호
    "CHOSEN_ORDER": (None, 0x0203CEF8),  # gSelectedOrderFromParty: 함께 싸울 포켓몬 고르기 화면에서 고른 칸 + 1, 차례대로
    "BAG_STATE": (0x0203ACFC, 0x0203CE58),  # gBagMenuState / gBagPosition. 짜임은 BAG_LAYOUT
    "SHOP_ROW": (0x02039940, 0x02039F70),  # sShopData.selectedRow. 에메랄드는 포인터 (VIA 만큼 더한 곳)
    "SHOP_STOCK": (None, 0x02039F68),  # sMartInfo.itemList, 다음 4바이트에 itemCount (u16)
    "SUMMARY_MOVE_CURSOR": (0x0203B16D, 0x0203CF1C),  # 에메랄드는 sMonSummaryScreen->firstMoveIndex (포인터, VIA)
    # RAM: 배틀
    "BATTLE_TYPE_FLAGS": (0x02022B4C, 0x02022FEC),
    "BATTLE_MONS": (0x02023BE4, 0x02024084),
    "BATTLER_PARTY": (0x02023BCE, 0x0202406E),    # u16[4]: 자리마다 나와 있는 포켓몬의 파티 칸
    "LAST_LANDED": (0x02023DA0, 0x02024250),      # u16[4]: 자리마다 마지막으로 맞은 기술
    "STATUSES3": (0x02023DFC, 0x020242AC),        # u32[4]: 씨뿌리기, 하품, 땅속/하늘/물속
    "SIDE_TIMERS": (0x02023DE4, 0x02024294),      # struct SideTimer[2], 12바이트씩: 리플렉터와 빛의장막이 몇 턴 남았는지
    "WISH_FUTURE": (0x02023F20, 0x020243D0),      # struct WishFutureKnock: +0x28 날씨가 몇 턴 남았는지
    "BATTLE_RESULTS": (0x03004F90, 0x03005D10),   # struct BattleResults: +0x13 이 배틀이 몇 턴째인지
    "BATTLE_RESOURCES": (0x02023FF4, 0x020244A8), # 포인터. +0x18 이 struct BattleHistory (상대가 본 기술, 상대의 남은 약)
    "LAST_MOVES": (0x02023D98, 0x02024248),       # u16[4]: 자리마다 마지막으로 쓴 기술
    "DISABLE_STRUCTS": (0x02023E0C, 0x020242BC),  # struct DisableStruct[4], 0x1C 바이트씩: 사슬묶기, 앙코르, 도발
    "BATTLE_WEATHER": (0x02023F1C, 0x020243CC),  # u16
    "SIDE_STATUSES": (0x02023DDE, 0x0202428E),  # u16 두 개: 우리, 상대
    "BATTLE_SCRIPT": (0x02023D74, 0x02024214),
    "BATTLE_STRUCT": (0x02023FE8, 0x0202449C),  # 포인터
    "MOVE_TO_LEARN": (0x02024022, 0x020244E2),
    "TRAINER_OPPONENT": (0x020386AE, 0x02038BCA),  # u16: opponents.h 트레이너 번호
    "CONTROLLER_FUNCS": (0x03004FE0, 0x03005D60),
    # ROM: 표
    "SPECIES_NAMES": (0x08245EE0, 0x083185C8),  # 11바이트씩
    "MOVE_NAMES": (0x08247094, 0x0831977C),  # 13바이트씩
    "TYPE_NAMES": (0x0824F1A0, 0x0831AE38),  # 7바이트씩
    "BATTLE_MOVES": (0x08250C04, 0x0831C898),  # 12바이트씩 (effect, power, type, accuracy, pp, ...)
    "EVOLUTION_TABLE": (0x08259754, 0x0832531C),  # 종마다 5칸 x 8바이트
    "ICON_TABLE": (0x083D37A0, 0x0857BCA8),
    "ICON_PAL_INDEX": (0x083D3E80, 0x0857C388),
    "ICON_PALS": (0x083D3740, 0x08DDE1F8),
    "FRONT_PICS": (0x082350AC, 0x0830A18C),
    "FRONT_PALS": (0x0823730C, 0x08303678),
    "TRAINER_PICS": (0x0823957C, 0x08305654),
    "TRAINER_PALS": (0x08239A1C, 0x0830593C),
    "TRAINERS": (0x0823EAC8, 0x08310030),  # struct Trainer 40바이트
    # ROM: 화면 함수 (gMain.callback2, gTasks 의 func. 끝 비트는 지운 값)
    "CB2_BATTLE": (0x08011100, 0x08038420),
    "CB2_BAG": (0x08107EE0, 0x081AAD5C),
    "CB2_PARTY": (0x0811EBA0, 0x081B01B0),
    "CB2_PARTY_INIT": (0x0811EBD0, 0x081B01E0),  # 여는 중
    "CB2_SUMMARY": (0x08137EE8, 0x081BFAB4),  # pret CB2_RunPokemonSummaryScreen / pokemon_summary_screen.c 의 MainCB2
    "CB2_EVOLUTION_BEGIN": (0x080CDD18, 0x0813D9B0),
    "CB2_EVOLUTION_LOAD": (0x080CE0E8, 0x0813DD7C),
    "CB2_EVOLUTION": (0x080CE710, 0x0813E3A4),
    "TASK_EVOLUTION": (0x080CE8DC, 0x0813E570),  # Task_EvolutionScene. data[0] 단계, [6][7] 기술 배우기, [10] 파티 칸
    "CB2_STARTER": (None, 0x081341E0),  # CB2_StarterChoose: 가방에서 볼 셋이 나온 화면
    "TASK_STARTER": (None, 0x0813425C),  # Task_HandleStarterChooseInput: 고르는 중. data[0] = 커서
    "CB2_POKENAV": (None, 0x081C7400),
    "POKENAV": (None, 0x0203CF40),  # gPokenavResources (포인터): +4 화면 번호, +8 mode, +0x10 substructPtrs
    "CLEAR_SAVE_CB2": (None, 0x0817ADE4),  # clear_save_data_screen.c MainCB: 첫 화면의 세이브 지우기
    "SAVE_STATUS": (None, 0x03006210),  # gSaveFileStatus: 0 = 저장된 게임이 없다
    "CB2_RELEARN": (None, 0x0816082C),  # CB2_MoveRelearnerMain: 기술 가르치기의 목록 화면
    "RELEARN": (None, 0x0203BC34),  # sMoveRelearnerStruct (포인터): +0 상태 번호
    "RELEARN_MENU": (None, 0x0203BC38),  # sMoveRelearnerMenuState: 스크롤, 줄 (u16 둘)
    "CB2_HALL_LOAD": (0x080F1EFC, 0x08173694),  # CB2_DoHallOfFameScreen: 전당 화면을 여는 중
    "CB2_HALL": (0x080F1DC0, 0x08173560),  # 전당 화면 (CB2_HofIdle / CB2_HallOfFame)
    "TASK_HALL_END": (0x080F2804, 0x08174028),  # Task_Hof_ExitOnKeyPressed: 'LEAGUE CHAMPION!' 에서 A 를 기다린다
    "TASK_PC_MENU": (0x0808C39C, 0x080C7268),
    "TASK_SHOP_MENU": (None, 0x080DFB88),  # 점원의 BUY / SELL / QUIT 가 떠 있다 (pret shop.c Task_ShopMenu)
    "TASK_BAG_LIST": (None, 0x081ABD28),  # 가방에서 물건을 고르는 중 (item_menu.c Task_BagMenu_HandleInput)
    "TASK_SELL_COUNT": (None, 0x081AD794),  # 몇 개 팔지 고르는 중 (Task_ChooseHowManyToSell)
    "TASK_MULTICHOICE": (0x0809CC98, 0x080E2058),  # 파이어레드의 이름은 Task_MultichoiceMenu_HandleInput
    # ROM: 배틀 글 (gBattlescriptCurrInstr 가 여기면 그 질문이 떠 있다)
    "ASK_CHANGE": (0x081D874F, 0x082DA87F),  # 'Will you change POKeMON?'
    "ASK_LEARN": (0x081D8A1B, 0x082DABE3),
    "ASK_TEXT": (0x081D8A22, 0x082DABEA),
    "ASK_DELETE": (0x081D8A2C, 0x082DABF4),
    "ASK_STOP": (0x081D8A3B, 0x082DAC03),
    "ASK_END": (0x081D8A48, 0x082DAC10),
}

# 플레이어가 지금 보고 있는 배틀 화면 (gBattlerControllerFuncs 의 함수)
SCREENS = ({0x0802E438: "action", 0x08032BD4: "action", 0x08032B94: "action",
            0x0802EA10: "move", 0x08032C4C: "move", 0x0802EF58: "move",
            0x0802E674: "target", 0x08030628: "party", 0x08030684: "party",
            0x08030700: "bag", 0x0803073C: "bag", 0x0802E3B4: "busy",
            0x080DD5A4: "action",                           # 사파리존 (battle_controller_safari.c)
            0x080E763C: "action", 0x080E7988: "move"},      # 연구소 첫 배틀 (battle_controller_oak_old_man.c)
           {0x08057588: "action", 0x0805C044: "action", 0x0805C004: "action",
            0x08057BFC: "move", 0x0805C114: "move", 0x08058138: "move",
            0x08057824: "target", 0x080597CC: "party", 0x08059828: "party",
            0x080598A4: "bag", 0x080598E0: "bag", 0x08057504: "busy",
            0x081593D8: "action", 0x08159A54: "action"})    # 사파리존

# SaveBlock1/2 안의 자리와 플래그 번호: (파이어레드, 에메랄드)
SAVE = {
    "SB1_MONEY": (0x0290, 0x0490),
    "SB1_OBJ_TEMPLATES": (0x08E0, 0x0C70),
    "SB1_FLAGS": (0x0EE0, 0x1270),
    "SB1_VARS": (0x1000, 0x139C),        # VAR_0x4000 부터
    "SB2_ENCRYPTION_KEY": (0xF20, 0xAC),
    "FLAG_BADGE01_GET": (0x820, 0x867),
    "FLAG_SYS_GAME_CLEAR": (0x82C, 0x864),
    "FLAGS_BYTES": (0x120, 0x12C),
    # (주머니, 자리, 칸 수)
    "BAG_POCKETS": ((("Items", 0x310, 42), ("Key Items", 0x3B8, 30), ("Poke Balls", 0x430, 13),
                     ("TMs & HMs", 0x464, 58), ("Berries", 0x54C, 43)),
                    (("Items", 0x560, 30), ("Key Items", 0x5D8, 30), ("Poke Balls", 0x650, 16),
                     ("TMs & HMs", 0x690, 64), ("Berries", 0x790, 46))),
}
# 사람 그림 번호 (pret event_objects.h): 파도타기 중인 주인공, 괴력으로 미는 바위
PEOPLE = {"SURF_GFX": ((2, 9), (2, 92)), "GFX_BOULDER": (97, 87)}
# 메뉴 화면의 짜임
MENUS = {
    # (주머니 번호의 자리와 바이트 수, 커서[], 스크롤[], 주머니 수). pret item_menu.h
    "BAG_LAYOUT": ((6, 2, 14, 8, 3), (5, 1, 8, 18, 5)),
    "BAG_POCKET_INDEX": ({"Items": 0, "Key Items": 1, "Poke Balls": 2},
                         {"Items": 0, "Poke Balls": 1, "TMs & HMs": 2, "Berries": 3, "Key Items": 4}),
    # 위 주소가 포인터일 때 따라간 뒤 더할 자리 (pret shop.c ShopData, pokemon_summary_screen.c PokemonSummaryScreenData)
    "VIA": ({}, {"SHOP_ROW": 0x2006, "SUMMARY_MOVE_CURSOR": 0x40C6}),
}
# 바닥 타일 (pret constants/metatile_behaviors.h, metatile_behavior.c, fieldmap.h): (파이어레드, 에메랄드)
_ARROWS = {0x62: "RIGHT", 0x63: "LEFT", 0x64: "UP", 0x65: "DOWN"}
TILES = {
    "METATILES_IN_PRIMARY": (640, 512),
    "TILE_ATTRS": ((0x14, "I", 0x1FF), (0x10, "H", 0xFF)),   # struct Tileset 안의 자리, 한 칸의 크기, behavior 비트
    "TILE_WATER": (frozenset({0x10, 0x11, 0x12, 0x13, 0x15, 0x1A, 0x1B, 0x50, 0x51, 0x52, 0x53}),
                   frozenset({0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x19, 0x22, 0x2A, 0x50, 0x51, 0x52, 0x53, 0x6C, 0x6D, 0x6F})),
    # 피드백(game3): 지하통로 입구 (7,4) 계단(0x6F)에서 'DOWN 1, UP 1' 만 135번. pret field_control_avatar.c
    # IsDirectionalStairWarpMetatileBehavior: 옆으로 된 계단은 그 칸에 선 채 왼쪽/오른쪽으로 걸어야 작동
    "TILE_ARROW_WARPS": ({**_ARROWS, 0x6C: "RIGHT", 0x6D: "LEFT", 0x6E: "RIGHT", 0x6F: "LEFT"},
                         {**_ARROWS, 0x1B: "UP", 0x1C: "DOWN", 0x6D: "DOWN"}),
    # 밟으면 이동하는 출구: 동굴 입구, 사다리, 일반 워프, 문, 에스컬레이터, 구멍 등
    "TILE_STEP_WARPS": (frozenset({0x60, 0x61, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x6B, 0x71, 0x9C}),
                        frozenset({0x0E, 0x0F, 0x29, 0x60, 0x61, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6E})),
    # 화살표 바닥. 에메랄드의 미끄러지는 바닥(0x40~0x47, 얼음)은 움직임이 달라 따로 만들어야 한다
    "TILE_SPIN": ({0x54: (1, 0), 0x55: (-1, 0), 0x56: (0, -1), 0x57: (0, 1)}, {}),
}
GAMES = {"firered": (0, "BPRE"), "emerald": (1, "BPEE")}


def table(game: str) -> SimpleNamespace:
    """한 게임의 숫자들. R.PLAYER_PARTY 처럼 읽는다"""
    col, code = GAMES[game]
    return SimpleNamespace(name=game, code=code, title={"firered": "FireRed", "emerald": "Emerald"}[game], CONTROLLER_SCREENS=SCREENS[col],
                           **{k: v[col] for k, v in {**ADDRESSES, **SAVE, **PEOPLE, **MENUS, **TILES}.items()})


def home(root) -> Path:
    """사용자가 한 번 넣어 둔 것 (토큰, 목소리, 후원 기록) 이 있는 폴더. 에메랄드 기록은 pokemon_ai_run/emerald 에 따로 쌓지만 이것들은 같이 쓴다"""
    root = Path(root)
    return root.parent if root.name == "emerald" else root


R = table(os.environ.get("POKEMON_GAME", "").strip().lower() or "firered")
