"""에메랄드 엔트리: 게임마다 3마리 집중 (사용자: '3마리 집중으로 짜기'). entry_plan 이 읽는다.

고른 방법: 이 버전에서 교환 없이 구할 수 있는 14종으로 짠 273 팀을 사천왕 + 윤진의 실제 팀 (pret trainer_parties.h) 과 모의전.
평균 진출 방 수 (스타팅 Lv56 나머지 Lv53 / Lv62 와 Lv59, 팀마다 200판):
  게임1 3.44 / 4.02   게임2 2.98 / 4.63 (윤진까지 이김 74%)   게임3 3.23 / 3.85   게임4 2.56 / 4.01
가디안이 든 팀도 비슷했지만 랄토스는 4% 라 뺐다. 출현율은 wild_encounters.json, 풀숲 줄은 map.bin 에서 걸어서 닿는 가까운 줄.
"""

from .gamedata import SPECIES

_ID = {name: i for i, (name, *_rest) in SPECIES.items() if i > 251 or name in ("MARILL", "AZUMARILL")}
_LINE = {"SCEPTILE": "TREECKO GROVYLE", "BLAZIKEN": "TORCHIC COMBUSKEN", "SWAMPERT": "MUDKIP MARSHTOMP", "HARIYAMA": "MAKUHITA",
         "AGGRON": "ARON LAIRON", "MANECTRIC": "ELECTRIKE", "FLYGON": "TRAPINCH VIBRAVA", "ALTARIA": "SWABLU",
         "AZUMARILL": "MARILL", "LINOONE": "ZIGZAGOON", "PELIPPER": "WINGULL"}
F = {last: _ID[(before + " " + last).split()[0]] for last, before in _LINE.items()}          # 최종 진화 이름 -> 계열의 첫 번호
LINES = {F[last]: tuple(_ID[n] for n in (before + " " + last).split()) for last, before in _LINE.items()}
NAMES = {fam: last for last, fam in F.items()}

PLANS = {i + 1: tuple(F[n] for n in team.split()) for i, team in enumerate((
    "SCEPTILE HARIYAMA AGGRON", "BLAZIKEN MANECTRIC FLYGON", "SWAMPERT MANECTRIC AGGRON", "SWAMPERT AGGRON ALTARIA"))}
# 비전머신 도우미: 경험치를 주지 않고 길만 연다. 싸우는 3마리의 기술 칸을 비전머신에 쓰지 않게 (비전기술은 못 지운다).
# pret tmhm_learnsets.h: 마릴은 풀베기/공중날기 말고 다 배우고, 지그제구리는 풀베기와 바위깨기를 배운다
HELPERS = {F["LINOONE"]: ("CUT", "ROCK SMASH"), F["AZUMARILL"]: ("SURF", "STRENGTH", "DIVE", "WATERFALL")}
HM_JOBS = {mv: frozenset(LINES[fam]) for fam, moves in HELPERS.items() for mv in moves}
# 공중날기는 도우미가 못 배운다: 있으면 싸우는 쪽이 (플라이곤/파비코리)
# 도우미가 이미 배웠어도 함께 배울 싸우는 쪽 (비전머신은 없어지지 않는다). 피드백 12/29 15:32 (game3/4): 대짱이 Lv36 의 물 기술이 물대포
# (40) 뿐인데 파도타기 (95, 자속) 는 마릴 Lv5 만 배웠다. 대짱이가 스스로 배우는 더 센 물 기술은 Lv46 (진화 후) 부터
# 하리뭉은 비행에 통하는 기술이 정신차리기 60 뿐이다. 은송 모의전 (게임1, 36/36/35, HYPER POTION 3개): 29% -> 괴력을 넣으면 83%
HM_POWER = {"SURF": frozenset(LINES[F["SWAMPERT"]]), "STRENGTH": frozenset(LINES[F["HARIYAMA"]])}
HM_JOBS["FLY"] = frozenset((*LINES[F["FLYGON"]][2:], *LINES[F["ALTARIA"]], *LINES[F["PELIPPER"]]))
# 사용자 요청 (12/31): 싸우는 셋 가운데 날 수 있는 포켓몬이 없는 팀은 갈모매를 잡아 공중날기만 맡긴다. 캐스퐁 자리에 넣는다.
# 은송을 이긴 뒤의 물길 (어느 바다든 갈모매 35%, 패리퍼 5%) 이나 121번도로 쪽 풀숲 (9%) 에서 만나면 잡고, 일부러 찾아다니지는 않는다
FLYER = {1: F["PELIPPER"], 3: F["PELIPPER"]}

# 맵 -> (계열들, 단계들, 걸을 줄, 이만큼 돌아도 없으면 그만둠). 모두 이야기가 지나가는 길 위에 있다
_row = lambda x0, x1, y: [(x, y) for x in range(x0, x1 + 1)]
# 바위동굴 지하 1층은 둘로 나뉜다. 피드백(game3): 입구에서 가까운 사다리 (17,11) 는 서쪽 (4,21) 으로 내려가는데 줄이 동쪽에만 있어
# 1층과 지하 1층을 오르내리기만 했다 -> 양쪽에 하나씩, 닿는 쪽을 걷는다
CAVE = _row(8, 17, 13) + _row(24, 29, 12)
SPOTS = {
    "Route102": ((F["LINOONE"],), ("dad", "roxanne"), _row(19, 26, 17), 50),                       # 15%, Lv3~4
    "Route104": ((F["AZUMARILL"],), ("roxanne",), _row(21, 29, 58), 45),                           # 20%, Lv4~5
    "GraniteCave_1F": ((F["HARIYAMA"],), ("letter", "shipyard"), _row(30, 37, 10), 30),              # 50%, Lv6~10
    "GraniteCave_B1F": ((F["AGGRON"],), ("letter", "shipyard"), CAVE, 35),               # 40%, Lv9~11
    "Route110": ((F["MANECTRIC"],), ("rival110", "wattson"), _row(10, 14, 95), 40),                           # 30%, Lv12~13
    "Route114": ((F["ALTARIA"],), ("meteor",), _row(18, 24, 42), 35),                              # 40%, Lv15~17
    "Route111": ((F["FLYGON"],), ("brawly", "norman"), _row(11, 17, 58), 40),                               # 35%, Lv19~21 (사막: 고고고글)
}
# 관장에게 가기 전에 3마리 모두 넘길 레벨 (단계 -> 레벨): 그 관장의 가장 높은 레벨에서 2~3 아래 (여러 마리로 싸우니까)
FLOORS = {"roxanne": 14, "rival110": 0, "wattson": 21, "flannery": 26, "brawly": 28, "norman": 28, "winona": 31, "groudon": 37, "tate": 42, "rayquaza": 45, "juan": 43, "league": 56}
# 상성이 나쁜 관장은 진화해서 (불꽃인 아차모는 원규의 바위에 반감: Lv16 영치코의 두번치기가 2배)
# 풍과 란 모의전 (400판): 대짱이 48 + 파비코리 37 뒤에 갱도라 40 이면 51%, 42 로 진화한 보스로라면 75%. 파비코는 37 이면 된다
# 앞을 내다보고 싸우면서 (agent_ahead) 다시 잰 것 (12/30, 레벨마다 12~24판): 원규 물짱이 12 97%, 영치코 16 혼자 100% (두번치기) / 110번도로 나무돌이
# 21 + 20 + 14 95%, 영치코 26 91%, 늪짱이 21 + 18 87% / 암페어 나무돌이 24 + 하리뭉 24 + 가보리 14 91%, 영치코 30 + 썬더라이 16 91%, 늪짱이 18 + 14 둘
# 91% 넘게 / 민지 늪짱이 30 + 22 둘 100%, 28 + 파비코 20 + 가보리 20 91% / 종길 늪짱이 32 + 24 둘 91% / 은송 번치코 38 + 28 둘 91%
# 피드백 18:02 (game2): 마릴 12 뒤에 아차모를 16 까지 기다리며 게임 시간 70분에 2레벨. 다시 재 보니 (내다보기, 약 없이 60판) 마릴 14 + 아차모 13 이
# 93% (고급상처약 하나면 100%), 마릴 12 + 아차모 13~15 는 8~12% -> 물대포를 배운 마릴을 14 까지
FLOORS_FOR = {("roxanne", F["BLAZIKEN"]): 13, ("roxanne", F["SWAMPERT"]): 12, ("roxanne", F["AZUMARILL"]): 14, ("brawly", F["SCEPTILE"]): 26,
              # 피드백 1/2 03:09 (game1): 리프블레이드 (Lv29) 까지 사막에서 나무돌이를 키우며 HP 1, 4 로 버티고 있었다. 내다보기 모의전 (하리뭉 29 + 가보리 25):
              # 나무돌이 27 로 철구 16판 모두, 종길 (약 12개) 81%, 29 여도 88%
              # 암페어 모의전 (고급상처약 4개): 나무돌이 팀 Lv20 28%, Lv24 57% / 영치코 Lv24 34%, Lv28 82% / 늪짱이는 Lv22 에 96%
              ("wattson", F["SCEPTILE"]): 24, ("wattson", F["HARIYAMA"]): 24, ("wattson", F["BLAZIKEN"]): 30,
              ("wattson", F["SWAMPERT"]): 18, ("wattson", F["MANECTRIC"]): 14, ("wattson", F["AGGRON"]): 14,
              # 110번도로 라이벌 모의전 (약 없이): 늪짱이 Lv22 + 가보리 Lv18 76%, Lv20 99% / 나무돌이 팀 Lv20 0%, Lv23 + Lv21 둘 80%
              ("rival110", F["SWAMPERT"]): 21, ("rival110", F["AGGRON"]): 19, ("rival110", F["AGGRON"], 1): 14, ("rival110", F["SCEPTILE"]): 21,
              ("rival110", F["HARIYAMA"]): 20, ("rival110", F["BLAZIKEN"]): 24,
              # 민지 모의전 (3000판). 피드백 16:54: 산길에서 한 시간에 1레벨씩 크고 있었는데, 늪짱이 Lv32 팀은 이미 98%, 영치코 Lv35 +
              # 마릴리 Lv21 은 98% (약 4개) 였다. 나무돌이 팀은 Lv30 에도 45% 지만 마릴리 Lv18 을 앞세우면 80%대
              ("flannery", F["SWAMPERT"]): 30, ("flannery", F["BLAZIKEN"]): 34, ("flannery", F["AZUMARILL"]): 18,
              ("flannery", F["SWAMPERT"], 4): 28, ("flannery", F["AGGRON"], 4): 20,
              # 피드백 1/2 02:28 (game2): 땅 타입이 많은 산길에서 썬더라이 한 레벨 (21 -> 22) 에 게임 시간 30분을 넘게 썼다. 민지에게는 어차피 약하다.
              # 내다보기 모의전 24판 (약 12개): 영치코 35 + 마릴리 22 + 썬더라이 19 96%, 늪짱이 30 + 가보리 22 + 썬더라이 18 92%
              ("flannery", F["MANECTRIC"]): 19, ("flannery", F["AGGRON"]): 22, ("flannery", F["ALTARIA"]): 18,
              ("flannery", F["SCEPTILE"]): 25,
              # 종길 모의전 (1500판, 약 8개): 늪짱이 Lv34 + Lv25 둘 97%, 번치코 Lv38 + Lv26 97%, 하리뭉 Lv30 + Lv26 둘 100%
              # 약 6개면 늪짱이 Lv35 + Lv26 + 썬더라이 Lv25 98%, 3개면 79%, 없으면 29%: 레벨 하나보다 약이 중요하다 (story_emerald.shop)
              **{(stage, F[who]): lv for stage in ("brawly", "norman") for who, lv in (("MANECTRIC", 24), ("AGGRON", 25), ("ALTARIA", 20), ("HARIYAMA", 26))},
              # 피드백 21:12 (game4): 철구를 이기자마자 가보리 한 레벨 (24 -> 25) 때문에 무로마을에서 사막까지 되돌아가려 했다. 내다보기 모의전:
              # 늪짱이 33 + 가보리 24 + 파비코 21 이 29판 모두 (25 는 28판 중 25), 번치코 36 + 썬더라이 22 는 38판 모두 이긴다. 게임3 은 22 둘로 76%
              ("norman", F["AGGRON"], 4): 24, ("norman", F["MANECTRIC"], 2): 22,
              # 피드백 22:27 (game3): 땅 타입뿐인 사막에서 썬더라이가 30분 동안 한 레벨도 못 올렸다. 가보리 24 + 썬더라이 23 이면 약 8개 91%, 12개 97%
              ("norman", F["AGGRON"], 3): 24, ("norman", F["MANECTRIC"], 3): 23,
              ("norman", F["SCEPTILE"]): 26, ("brawly", F["FLYGON"]): 0,
              # 은송 모의전 (800판, 약 4~8개): 늪짱이 계열 Lv38 + Lv30 둘 97%, 번치코 Lv43 71%, Lv45 100%, 나무돌이 팀 Lv33 46%, Lv35 68%
              ("winona", F["SWAMPERT"]): 38, ("winona", F["BLAZIKEN"]): 38, ("winona", F["MANECTRIC"], 2): 28, ("winona", F["MANECTRIC"]): 30, ("winona", F["AGGRON"]): 30,
              # 내다보기 모의전 (게임1, 여섯 마리 그대로, 센 약 14~18개): 하리뭉 34 + 나무돌이 31 + 가보리 30 이 13%, 35 + 33 + 32 가 50~69%
              ("winona", F["HARIYAMA"], 1): 34, ("winona", F["SCEPTILE"], 1): 34, ("winona", F["AGGRON"], 1): 32,
              ("winona", F["ALTARIA"]): 25, ("winona", F["FLYGON"]): 28,
              # 피드백 1/2 17:21 (game3): 120번도로 훈련이 게임 시간 1시간 반째. 내다보기 모의전 24판 (HYPER POTION 10개, 아이언테일): 대짱이 36 + 둘 29 92%,
              # 37 + 30 88%, 38 + 30 96% -> 차이가 없으니 바로 간다
              ("winona", F["SWAMPERT"], 3): 36, ("winona", F["MANECTRIC"], 3): 29, ("winona", F["AGGRON"], 3): 29,
              # 풍과 란 모의전 (2:2, 400판, 약 8개). 하나만 키우면 진다: 대짱이 Lv56 + Lv36 둘 67%, 번치코 Lv56 + Lv37 둘 4%
              # 나무킹 Lv46 + Lv42 둘 84%, 대짱이 Lv46 + 파비코리 + 보스로라 Lv42 77%, + 썬더볼트 + 보스로라 Lv44 68%, 번치코 팀은 Lv45 셋 37%, Lv50 셋 81%
              # 아지트의 셋 중 둘은 꼬마돌과 데구리라 전기가 안 통한다 (피드백 09:32: 썬더볼트가 두 판에서 기절): 121번도로에서 키운다
              # 파비코도 바위 기술에 약해 한 시간 반 동안 그대로였다 (피드백 10:02 game4)
              ("groudon", F["MANECTRIC"]): 0, ("groudon", F["ALTARIA"]): 0,
              # 피드백 1/2 17:31 (game4): 가보리 혼자 31 에서 37 까지 키우려 했다. 마적 내다보기 모의전 (24판, 약 6~14개): 대짱이 40 + 가보리 31 과
              # 대짱이 37 + 썬더볼트 30 + 가보리 30, 번치코 46 + 둘 32 모두 100%. 나무돌이 팀은 셋 다 35 81%, 나무킹 36 + 둘 36 100%
              ("groudon", F["AGGRON"]): 30, ("groudon", F["FLYGON"]): 30,
              ("groudon", F["SCEPTILE"], 1): 36, ("groudon", F["HARIYAMA"], 1): 36, ("groudon", F["AGGRON"], 1): 36,
              # 사용자 (1/2): 풍과 란 훈련 시간을 줄여라 (2회차에 4~8시간). 2:2 도 내다보고 싸우면서 (agent_pair) 다시 잰 것 (도우미까지 여섯 마리, 약 9~12개,
              # 14~16판): 나무킹 41 + 37 + 37 78%, 번치코 47 + 플라이곤 45 + 썬더볼트 33 92% (비브라바 42 면 75%, 40 이면 16%), 대짱이 45 + 썬더볼트 40 +
              # 보스로라 42 75%, 대짱이 45 + 파비코리 35 + 보스로라 42 78% (갱도라 39 면 8%). 진화가 경계다. 모자란 레벨은 하늘기둥 (두 배 넘게 번다) 에서
              ("tate", F["SCEPTILE"], 1): 41, ("tate", F["HARIYAMA"], 1): 37, ("tate", F["AGGRON"], 1): 37, ("tate", F["BLAZIKEN"], 2): 47,
              ("tate", F["FLYGON"], 2): 45, ("tate", F["MANECTRIC"], 2): 33, ("tate", F["SWAMPERT"]): 45, ("tate", F["MANECTRIC"], 3): 40, ("tate", F["ALTARIA"]): 35,
              # 아단 모의전 (1:1, 200판, 상대의 기술 선택은 pret battle_ai_scripts.s 그대로). 킹드라가 잠자기로 오래 버텨서 레벨보다 약의 개수가 정한다.
              # 피드백 17:13: 하늘기둥에서 40분에 8~16번 싸우며 (센터가 멀다) 두 마리씩 더 키우고 있었는데, 그때 레벨로도 HYPER POTION 16개면
              # 나무킹 53 + 44 + 45 100% / 번치코 51 + 썬더볼트 51 + 플라이곤 48 98% / 대짱이 47 + 썬더볼트 49 + 보스로라 45 100% /
              # 대짱이 48 + 보스로라 48 + 파비코리 42 94% (8개면 96%, 86%, 76%, 35%). 남은 약은 사천왕에게 쓴다 (story_emerald.shop)
              # 1/2 20:07 (3회차, 풍과 란을 낮은 레벨로 이긴 뒤) 내다보기로 다시 잰 것 (8~12판, HYPER POTION 16개): 나무킹 44 + 43 + 42 100%, 갱도라 41 이면 87%,
              # 번치코 49 + 플라이곤 46 + 썬더볼트 38 100%, 대짱이 45 + 썬더볼트 40 + 보스로라 42 100%, 대짱이 46 + 파비코리 38 + 보스로라 42 100%.
              # 모자란 레벨은 챔피언로드에서: 경험치는 비슷한데 (740) 센터가 45걸음이다 (하늘기둥은 161걸음)
              **{(stage, F[who]): lv for stage in ("rayquaza", "juan") for who, lv in (
                  ("SCEPTILE", 44), ("HARIYAMA", 42), ("AGGRON", 41), ("SWAMPERT", 45), ("ALTARIA", 37), ("MANECTRIC", 37),
                  ("BLAZIKEN", 48), ("FLYGON", 45))},
              ("norman", F["FLYGON"]): 0}          # 막 잡은 톱치 Lv21 없이도 번치코 Lv38 팀이 98%: 사막에서 7레벨을 올리고 가지 않는다
# 약이 이만큼 있으면 낮춰도 되는 기준: (단계, 계열) -> (SUPER POTION 이상의 개수, 레벨). 한 번이라도 졌으면 쓰지 않는다.
# 피드백 1/1 23:42 (game2): 고급상처약 4개를 들고 마릴을 14 까지 키우느라 게임 시간 한 시간에 3레벨. 내다보기 모의전 (아차모 13, 60판):
# 마릴 12 는 약 없이 7%, 2개 80%, 4개 100% / 13 은 75%, 2개 100% / 14 는 92%
# 1/2 00:33: 110번도로 라이벌, 늪짱이 팀 (60~100판, 늪짱이 20~21): 가보리 17 은 약 없이 23%, 4개 75~80% / 18 은 45~53%, 3개 77% / 19 는 52~72% / 20 은 81~93%
FLOORS_WITH_POTIONS = {("roxanne", F["AZUMARILL"]): (3, 12), ("rival110", F["AGGRON"]): (3, 18)}
# 진화할 레벨을 넘겼는데 그 배틀을 져서 진화하지 못한 스타팅 (3세대는 이긴 배틀에서 레벨이 올라야 진화한다)
EVOLVES_AT = {_ID["COMBUSKEN"]: 36, _ID["MARSHTOMP"]: 36, _ID["GROVYLE"]: 36}
# 스타팅이 불리한 관장 앞에서만 함께 키우는 도우미: (스타팅 계열, 배지) -> (계열, 이 이야기 뒤부터). 모의전 (원규, 4000판): 영치코 Lv20 혼자 9%,
# 물대포 (Lv10) 를 배운 마릴 Lv12 를 앞세우면 71%
SUPPORT = {(F["BLAZIKEN"], "Stone"): (F["AZUMARILL"], "pokedex"), (F["BLAZIKEN"], "Heat"): (F["AZUMARILL"], "chimney")}
# 나무킹 팀은 민지 앞에서 마릴을 키우지 않는다. 피드백 21:52 (game1) 모의전: 약 8개 90%, 마릴을 9에서 18로 올리면 96%, 그 대신 약 12개면 97%
# 기준에 못 미치면 도는 풀숲: 단계 -> (맵, 걸을 줄, 이만큼만). 그 관장 마을 옆에서 레벨이 가장 맞는 곳 (줄은 map.bin 에서 걸어서 닿는지 확인)
DRILLS = {
    "roxanne": ("Route116", _row(5, 13, 14), 80),                # Lv6~8, 금탄시티 옆
    "rival110": ("Route110", _row(10, 14, 95), 80),              # Lv12~13, 라이벌에게 가기 전 잿빛시티 쪽
    "wattson": ("Route117", _row(28, 33, 16), 80),               # Lv13~14, 보라시티 옆
    # 피드백 16:09 (game3): 112번도로 동쪽 풀숲 (Lv14~16) 은 턱 때문에 용암마을로 못 돌아가, 다칠 때마다 보라시티까지 갔다
    # -> 굴뚝산에서 내려오는 산길 (Lv20~22). 위에서만 닿고, 아래로 내려가면 바로 용암마을
    "flannery": ("JaggedPass", _row(17, 22, 32), 50),
    "brawly": ("Route111", _row(11, 17, 58), 50),                # 용암마을을 떠나기 전에 (철구와 종길은 그 뒤에 이어서 만난다)
    "norman": ("Route111", _row(11, 17, 58), 50),                # Lv19~21, 플라이곤을 찾는 사막
    # 피드백 17:11 (game1): 은송에게 지고도 키울 곳이 없어 거의 같은 레벨로 다시 갔다 -> 바로 동쪽의 긴 풀숲 (Lv25~27)
    "winona": ("Route120", _row(23, 31, 7), 60),
    # 풍과 란 전에 갈 수 있는 곳 중 경험치가 가장 많다 (한 번에 평균 450: 꼬마돌, 코터스, 데구리 Lv27~33). 바위로 나뉜 입구 쪽과 안쪽에 한 줄씩
    "groudon": ("MagmaHideout_1F", _row(8, 12, 32) + _row(14, 22, 10), 60),
    # (한 줄 위 y=9 는 양 끝에 트레이너가 서 있고, 싸운 뒤 옆 칸에 남아 길을 막는다)
    "tate": ("Route121", _row(66, 71, 10), 180),                  # Lv26~28 (평균 340), 해안시티로 떠나는 마을의 센터 바로 옆
    # 레쿠쟈를 부르러 가는 탑의 1층, 문 바로 앞 줄: Lv33~38 (평균 780, 121번도로의 두 배가 넘는다). 가까운 센터까지 161걸음
    "rayquaza": ("SkyPillar_1F", _row(1, 12, 12), 140),
    "juan": ("SkyPillar_1F", _row(1, 12, 12), 60),                # 아단에게 진 뒤에만 (기준이 위보다 2레벨 아래)
    # 리그 쪽 출구 바로 안의 줄: Lv36~40 (평균 740). 리그 건물의 간호사까지 45걸음
    "league": ("VictoryRoad_1F", _row(30, 39, 4), 600),
}
# 사천왕에게 가기 전 레벨 (팀마다). 모의전 (12/29 의 레벨, 돈, 가방에서 클리어까지의 게임 시간): 바로 도전만 되풀이하면 게임4 13.9시간,
# 먼저 키우면 6.1시간. 셋 다 이 레벨이 된 뒤의 첫 도전 (모의전 160판): 게임1 Lv55 88% (Lv58 도 90%, 훈련만 1.8시간 더), 게임4 Lv56 58%, Lv58 93%
# 앞을 내다보고 싸우면 (agent_ahead) 덜 커도 된다. 21:35 의 가방으로 다섯 방을 이어서: 게임2 Lv55/55/56 81%, 게임3 Lv53/56/52 93%, 게임4 Lv48/55/51 6%.
# 약을 아끼는 값을 고친 뒤 (duel.worth): 게임1 Lv52/52/58, 약 55개 100%, 게임4 Lv52/55/53, 약 49개 75%
LEAGUE_FLOORS = {1: 52, 2: 55, 3: 52, 4: 53}
# 질 때마다 2레벨씩 두 번까지 올리는 기준을 한 번만 올리는 관장 (관장, 팀). 게임1 은 괴력 없이 두 번 졌다: 36/36/35 에 괴력과 약이면 83~85%,
# 38 까지는 게임 시간 두 시간이 더 든다
ONE_BUMP = {("winona", 1)}
# 첫 번째로 진 것은 운으로 보고 바로 다시 가는 관장 (관장, 팀). 피드백 1/2 02:06 (game4): 민지에게 헤롱헤롱으로 두 번 굳어 졌다.
# 그때의 레벨 (늪짱이 31 + 파비코 19 + 가보리 22) 로 내다보기 모의전 48판: 약 12개 98%, 8개 98%, 한 레벨씩 더 키워도 94%
# 풍과 란도: 78% 로 이기는 레벨에서 한 번 진 것은 운이고, 두 레벨을 더 키우는 데는 두 시간이 든다
RETRY_ONCE = {("flannery", 4), *(("tate", n) for n in (1, 2, 3, 4))}
# 이 맵들에서는 맨 앞에 세우지 않는 계열. 피드백 10:32 (game2/3): 마적에게 가는 길에도 썬더볼트가 앞에 서서 데구리에게 쓰러지고 되돌아갔다
# 11:38 (game2): 톱치 계열도 꼬마돌의 자폭에 세 번 쓰러져 그때마다 되돌아갔다 (갱도라는 노말과 바위를 1/4 로 받는다)
AVOID = {"MagmaHideout": (F["MANECTRIC"], F["ALTARIA"], F["FLYGON"])}
# 훈련 자리마다 앞에 서지 않고 학습장치로 뒤에서 크는 계열. 하리뭉은 골뱃에게 한 번에 HP 의 66% 를 잃는다 (모의전 150판. 나머지 여덟은 모든 야생에
# 평균 0~10%)
# 마그마단 아지트의 야생 한 판 (모의전 600판): 톱치 34 는 42% (꼬마돌, 데구리의 자폭), 썬더볼트 31 은 75% 가 쓰러진다. 갱도라 36 은 3%, 번치코 45 는 0%
# -> REAR: 학습장치만 있으면 혼자 남아도 앞에 서지 않는다 (하리뭉은 혼자 남으면 앞에 선다)
REAR = {"MagmaHideout_1F": AVOID["MagmaHideout"]}
BEHIND = {"VictoryRoad_1F": (F["HARIYAMA"],), **REAR}
# 2:2 관장: 앞의 두 마리 (첫 계열이 맨 앞, 둘째 칸은 있는 쪽부터). 모의전: 대짱이 Lv46 뒤에 파비코리 87%, 보스로라 64% / 하리뭉을 맨 앞에 두면 0%
SEATS = {"tate": ((F["SCEPTILE"], F["SWAMPERT"], F["BLAZIKEN"]), (F["HARIYAMA"], F["ALTARIA"], F["FLYGON"], F["MANECTRIC"], F["AGGRON"]))}
# 사천왕과 챔피언: (팀, 방) -> (맨 앞에 설 계열, {계열: (올릴 것, 몇 번)}). X 도구는 한 턴에 한 단계, 용의춤은 공격과 스피드를 함께 올린다.
# 모의전 (상대의 기술 선택까지 pret 그대로, 셋 다 Lv56, 방마다 60~120번) 으로 고른 표. 다섯 방을 이어서 이긴 비율:
# 게임1 3% -> 55%, 게임2 23% -> 60%, 게임3 6% -> 72%, 게임4 5% -> 60%. 적지 않은 방은 올리지 않아도 90% 넘게 이긴다
LEAGUE_PLAN = {(team, room): (F[first], {F[who]: (what, times)}) for team, room, first, who, what, times in (
    (1, "PhoebesRoom", "SCEPTILE", "SCEPTILE", "X SPECIAL", 1), (1, "GlaciasRoom", "HARIYAMA", "HARIYAMA", "X ATTACK", 1),
    (1, "DrakesRoom", "HARIYAMA", "HARIYAMA", "X ATTACK", 3), (1, "ChampionsRoom", "SCEPTILE", "SCEPTILE", "X SPECIAL", 3),
    (2, "PhoebesRoom", "MANECTRIC", "MANECTRIC", "X SPECIAL", 1), (2, "DrakesRoom", "FLYGON", "FLYGON", "X ATTACK", 1),
    (2, "ChampionsRoom", "MANECTRIC", "MANECTRIC", "X SPECIAL", 1),
    (3, "PhoebesRoom", "SWAMPERT", "SWAMPERT", "X ATTACK", 1), (3, "DrakesRoom", "SWAMPERT", "SWAMPERT", "X SPECIAL", 3),
    (3, "ChampionsRoom", "MANECTRIC", "MANECTRIC", "X SPECIAL", 1),
    (4, "PhoebesRoom", "SWAMPERT", "SWAMPERT", "X ATTACK", 1), (4, "GlaciasRoom", "SWAMPERT", "SWAMPERT", "X ATTACK", 3),
    (4, "DrakesRoom", "SWAMPERT", "SWAMPERT", "X ATTACK", 3), (4, "ChampionsRoom", "SWAMPERT", "ALTARIA", "DRAGON DANCE", 5))}
# 한 번 도전할 때 쓰는 X 도구: (평균, 열에 아홉은 이 안). 같은 모의전에서 센 것
RAISERS = {1: {"X ATTACK": (6, 8), "X SPECIAL": (6, 10)}, 2: {"X ATTACK": (3, 5), "X SPECIAL": (3, 5)},
           3: {"X ATTACK": (1, 1), "X SPECIAL": (6, 7)}, 4: {"X ATTACK": (11, 14)}}
# 한 번 쓰면 없어지는 기술머신의 임자: 썬더볼트는 Lv45 까지 스파크뿐이고 (암페어의 SHOCK WAVE), 플라이곤은 모래지옥 말고 땅 기술을
# 스스로 못 배운다 (114번도로의 DIG). 값 = (계열, 쓸 종, 기술 번호, 잡는 곳)
TM_FOR = {"TM34": (F["MANECTRIC"], LINES[F["MANECTRIC"]], 351, "Route110"), "TM28": (F["FLYGON"], LINES[F["FLYGON"]], 91, "Route111")}
# 해저동굴부터 리그까지는 기술머신을 이 표대로만 가르친다: (기술머신, 누가, 지울 기술). 자동 배치 (advisor.plan_tm) 는 한 방의 세기만 보아
# 용의춤을 지우고 강철날개를, 전광석화를 지우고 10만볼트를 넣으려 했다. 모의전 (셋 다 Lv56, 다섯 방을 이어서 이긴 비율):
# 게임1 38 -> 55%, 게임2 0 -> 60%, 게임3 12 -> 78%. 10만볼트의 자리는 객기 76%, 전광석화 70%, 물기 69%, 번개 50%
TM_PLAN = {1: (("TM31", F["HARIYAMA"], "SMELLINGSALT"),),
           2: (("TM24", F["MANECTRIC"], "FACADE"), ("TM26", F["FLYGON"], "DIG"), ("TM31", F["BLAZIKEN"], "QUICK ATTACK")),
           3: (("TM24", F["MANECTRIC"], "FACADE"),), 4: ()}
TM_PLAN_FROM = "kyogre"
# 관장 하나를 앞두고 가르칠 것: (팀 번호, 이 배지가 있고, 이 배지가 없을 때) -> (기술머신, 누가, 지울 기술). 은송 모의전 (게임2, 번치코 40):
# 비행에 센 기술이 없어 55%, 가방에 남은 암석봉인을 객기 자리에 넣으면 79%. 팀 점수는 조금만 올라 자동 배치는 고르지 않는다
GYM_TMS = {(2, "Balance", "Feather"): (("TM39", F["BLAZIKEN"], "FACADE"),)}
NEW_GAME = ("InsideOfTruck", "LittlerootTown")

# 스타팅 고르는 화면: 커서는 가운데 (아차모) 에서 시작한다 (pret starter_choose.c tStarterSelection = 1)
STARTER_KEYS = {"TREECKO": "press LEFT once, then A", "TORCHIC": "press A (it is in the middle)", "MUDKIP": "press RIGHT once, then A"}
