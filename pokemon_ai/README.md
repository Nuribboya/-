# 포켓몬스터 파이어레드 AI 플레이어

Claude가 게임 화면(스크린샷)과 RAM에서 읽은 정보(위치, 파티, 배틀 상태, 배지)를 보고
버튼을 눌러 포켓몬스터 파이어레드를 진행하는 프로그램입니다.

```
┌──────────── mGBA ────────────┐        TCP 8888        ┌──────── Python ────────┐
│ 파이어레드 롬                  │ ◀─ PRESS / READ / SHOT ─ │ agent.py  (Claude 루프) │
│ mgba_bridge.lua (스크립트)     │ ──── OK / 데이터 ──────▶ │ firered.py (RAM 해석)   │
└──────────────────────────────┘                         └────────────────────────┘
```

## 준비물

1. **mGBA 0.10 이상** (Lua 스크립팅 지원 버전) — https://mgba.io
2. **포켓몬스터 파이어레드 영문판 v1.0 롬** (게임코드 `BPRE`). 롬은 직접 가진 카트리지에서 추출해서 쓰세요.
   한국어 정발판은 없고, v1.1이나 다른 언어판은 RAM 주소가 달라서 동작하지 않습니다.
3. Python 3.10+, 그리고 `pip install -r pokemon_ai/requirements.txt`
4. Claude API 키: `export ANTHROPIC_API_KEY=...` (Windows는 `set ANTHROPIC_API_KEY=...`)

## 실행 순서

1. mGBA로 롬을 연다.
2. mGBA 메뉴 **Tools → Scripting...** → **File → Load script** 에서 `pokemon_ai/mgba_bridge.lua` 선택.
   스크립팅 창에 `[bridge] listening on 127.0.0.1:8888` 이 뜨면 성공.
3. 저장소 최상위 폴더에서 연결 확인 (API 키 필요 없음):

```bash
python -m pokemon_ai check
```

   게임 코드, 현재 맵/좌표/파티가 출력되면 정상입니다.

4. AI 플레이 시작:

```bash
python -m pokemon_ai play --max-actions 300
```

## 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--model` | `claude-opus-5-5` | 사용할 Claude 모델 |
| `--effort` | `medium` | 생각 깊이 (`low`~`max`). 높을수록 똑똑하지만 비싸고 느림 |
| `--max-actions` | 500 | 이 횟수만큼 행동하면 멈춤 (비용 상한) |
| `--episode-turns` | 30 | 이 턴 수마다 대화를 리셋하고 노트만 이어감 |
| `--save-every` | 50 | N 행동마다 세이브스테이트 저장 |
| `--save-slot` / `--load-slot` | 1 / 없음 | 세이브스테이트 슬롯, 시작 시 불러올 슬롯 |
| `--workdir` | `pokemon_ai_run` | 노트·교훈·지도·로그 저장 위치 |
| `--stuck-threshold` | 40 | 진척 없이 이만큼 행동하면 막힘 경고 |
| `--checkpoint-slot` | 2 | 새 맵 첫 방문/배지 획득 때 저장할 슬롯 |
| `--rewind-on-whiteout` | 꺼짐 | 전멸하면 마지막 체크포인트로 되돌림 |

Ctrl+C로 멈추면 세이브스테이트를 저장하고 끝납니다. 다음에 `--load-slot 1`로 이어서 하면 되고,
`notes.md`도 남아 있어서 AI가 목표를 이어받습니다.

## AI가 하는 일

- 매 턴 **스크린샷(2배 확대) + RAM 상태 텍스트**를 받습니다.
  - 맵 이름/좌표, 소지금, 배지, 파티(종족·레벨·HP·상태이상·기술과 PP)
  - 배틀 중이면 야생/트레이너 구분, 내 포켓몬과 상대 포켓몬의 타입·HP·기술
- 쓸 수 있는 도구는 네 가지입니다.
  - `walk(방향, 칸수)` — 좌표 변화를 확인하며 걷고, 막히면 몇 칸 갔는지 알려줌
  - `press_buttons([...])` — 대화 넘기기, 메뉴, 배틀 조작
  - `update_notes(텍스트)` — 현재 목표 메모. 대화가 리셋돼도 남음
  - `record_lesson(상황, 교훈)` — 다음 판에도 쓸 교훈 기록 (아래 "경험 학습" 참고)
- 30턴마다 대화를 새로 시작하고(맥락이 무한히 길어지는 것 방지) 노트만 넘겨줍니다.
- 전당 등록 플래그(`FLAG_SYS_GAME_CLEAR`)가 켜지면 자동으로 종료합니다.

## 경험 학습 (판을 거듭할수록 나아지게)

모델 자체를 재훈련하지는 않습니다. 대신 플레이하며 배운 것을 `--workdir` 폴더에 파일로 쌓고,
다음 판단 때마다 관련 있는 것을 골라 다시 보여줍니다. 이 파일들은 판이 바뀌어도 계속 남습니다.

| 기능 | 파일 | 하는 일 |
|---|---|---|
| 교훈 기록 | `lessons.json` | AI가 `record_lesson` 도구로 "상황 → 교훈"을 남김. 같은 맵·같은 상황(배틀/필드) 교훈을 우선 골라 에피소드 시작과 맵 이동 때 보여줌. 틀린 교훈은 번호로 덮어씀 |
| 지도 기억 | `maps.json` | 걸어간 칸, 막힌 방향, 다른 맵으로 이어지는 출구를 자동 기록. 매 턴 현재 위치 주변 미니맵(`@` 나, `.` 가본 칸, `#` 막힘, `E` 출구)과 출구 목록을 보여줌 |
| 막힘 감지 | — | 새 칸·새 맵·배지·레벨 상승이 없는 행동이 `--stuck-threshold`(기본 40)번 쌓이면 최근 행동 목록과 함께 경고하고, 실패한 방법을 교훈으로 남기게 함 (배틀 중 행동은 안 셈) |
| 전멸 반성 | — | 파티 전멸을 감지하면 원인을 교훈으로 남기게 함. `--rewind-on-whiteout`을 주면 마지막 체크포인트로 되돌림 |
| 체크포인트 | 세이브 슬롯 2 | 처음 가보는 맵에 들어가거나 배지를 따면 `--checkpoint-slot`에 자동 저장 |
| 판별 성적 | `runs.json` | 판마다 배지를 몇 번째 행동에서 땄는지, 전멸·막힘 횟수를 기록 |

```bash
python -m pokemon_ai stats      # 판별 성적 비교
```

```bash
python -m pokemon_ai lessons    # 쌓인 교훈 보기
```

**나아지는지 확인하는 방법:** 같은 세이브스테이트에서 여러 번 시작해 보세요(예: `--load-slot 3`).
`stats`에서 같은 배지를 더 적은 행동 수로 따면 학습이 효과가 있는 것입니다.
교훈은 사람이 `lessons.json`을 직접 고쳐서 넣어도 됩니다.

## 한 번에 시작 (윈도우: START_ALL.bat)

`pokemon_ai\windows\START_ALL.bat` 하나를 더블클릭하면 Ollama 확인 → 에뮬레이터 실행(방송 모드 + AI 연결,
지난 게임 이어서) → 떠 있는 게임마다 AI 창 열기까지 한 번에 합니다. 에뮬레이터가 이미 켜져 있으면 AI 만 붙입니다.
에뮬레이터 위치는 처음에 바탕 화면/다운로드 등에서 찾아 `pokemon_ai_run/autostart.json` 에 기억합니다.
설정(MODE=free/hybrid/claude, COUNT, 배속)은 bat 파일 맨 위에서 바꿉니다. 명령줄로는:

```bash
python -m pokemon_ai autostart --mode free
```

## 직접 만든 에뮬레이터로 여러 판 동시에 (방송용)

mGBA 대신 이 저장소의 `gba_emu` 에뮬레이터를 쓰면, 한 창에 파이어레드를 여러 개 띄우고
판마다 AI 를 하나씩 붙일 수 있습니다. mGBA 도, Lua 스크립트도 필요 없습니다.

1. 에뮬레이터 빌드 (`gba_emu/README.md` 참고, SDL2 필요):

```bash
cd gba_emu && make gbaemu-sdl && cd ..
```

2. 한 줄로 실행 (파이어레드 4판 + AI 4개, 1920×1080 방송 화면):

```bash
python -m pokemon_ai multi --rom firered.gba --count 4 -- --max-actions 300
```

- `--` 뒤는 각 AI 의 `play` 옵션입니다 (`--model`, `--effort`, `--max-actions` …).
- 판마다 기록이 따로 쌓입니다: `pokemon_ai_run/game1`, `game2` … (노트, 교훈, 지도, 성적)
- 같은 ROM 을 여러 번 띄워도 게임 세이브는 `firered.sav`, `firered_2.sav` … 로 따로 저장됩니다.
- 에뮬레이터 옵션은 `--emu-args "--stream --bg 00FF00"` 처럼 넘깁니다.
- AI 가 조작하는 중에도 키보드/패드로 끼어들 수 있습니다 (사람 입력과 AI 입력이 합쳐짐).
- **비용은 판 수만큼 늘어납니다.** 4판이면 API 호출도 4배입니다.

따로따로 띄우고 싶으면:

```bash
./gba_emu/gbaemu-sdl firered.gba firered.gba --stream --ai
```

```bash
python -m pokemon_ai --port 8888 play --workdir run/game1
```

```bash
python -m pokemon_ai --port 8889 play --workdir run/game2
```

## 내 그래픽 카드로 비용 줄이기 (로컬 모델 + Claude 코치)

평소 플레이는 내 그래픽 카드에서 도는 공개 비전 모델이 하고, 아래 순간에만 Claude 를 "코치"로 불러
몇 턴 직접 플레이 → 교훈 기록 → 로컬 모델이 따라갈 계획(노트) 작성을 시킵니다.

| Claude 를 부르는 순간 | 코치 턴 수 |
|---|---|
| 막힘 경고 (진척 없이 40번) | `--coach-turns` (기본 8) |
| 전멸 | 4 |
| 로컬 모델이 3번 연속 엉뚱한 출력 | 4 |
| 새 배지 획득 / 처음 가 보는 맵 | 3 |
| 로컬 행동 `--claude-every` 번마다 점검 (기본 100) | 3 |

1. [Ollama](https://ollama.com) 설치 후 모델 받기. **8GB 그래픽 카드(RTX 5060 8GB 등)는 `qwen3-vl:4b-instruct`** 를 쓰세요. 그냥 `qwen3-vl:4b` 는 thinking 버전이라 생각만 길게 하다 답이 비기 쉽습니다.
   `qwen3-vl:8b` 는 다운로드가 6.1GB 지만 실행하면 약 9.4GB(문맥 8192 기준)를 써서, 8GB 카드에서는
   일부가 CPU 로 넘어가 매우 느려집니다(`ollama ps` 의 PROCESSOR 가 `100% GPU` 인지 확인). 12GB 이상이면 8b.

```bash
ollama pull qwen3-vl:4b-instruct
```

2. 혼합 모드로 실행:

```bash
python -m pokemon_ai play --local-model qwen3-vl:8b --model claude-haiku-5-5
```

3. Claude 를 전혀 안 쓰는 완전 무료 모드 (API 키 불필요, 대신 막히면 오래 헤맬 수 있음):

```bash
python -m pokemon_ai play --local-model qwen3-vl:8b --local-only
```

여러 판 동시 실행에도 그대로 붙일 수 있습니다:

```bash
python -m pokemon_ai multi --rom firered.gba --count 2 -- --local-model qwen3-vl:8b --model claude-haiku-5-5
```

- 로그(`log.jsonl`)의 `by` 값으로 로컬/Claude 중 누가 한 행동인지 구분됩니다. 터미널에는 `[로컬]`, `[Claude]` 로 표시됩니다.
- 그래픽 카드는 하나라서 여러 판의 로컬 모델 요청은 차례로 처리됩니다. 판 수를 늘리면 판마다 행동이 느려집니다.
- thinking 버전 모델을 쓰면 `--local-think off` 로 생각을 꺼서 빠르게 할 수 있습니다.

## 방송 화면 (show.py)

`autostart` 가 같이 띄우는 `Screen` 프로세스가 에뮬레이터 창을 방송용 화면으로 꾸밉니다 (새 gbaemu 필요, 창에서 V = 예전 화면).

- **큰 화면 하나 + 작은 화면 셋.** 보스전, 이로치, 트레이너전, 처음 보는 포켓몬 순으로 볼만한 게임을 크게 보여 주고,
  조용하거나 2분 넘게 가만히 있는 게임은 다른 게임에 양보합니다. 사람이 고정하려면 숫자키로 고르고 C.
- **캐릭터 넷.** 게임마다 로봇과 이름이 있습니다: 1 SCOUT, 2 TURBO, 3 SAGE, 4 GLITCH (`personas.py`). 말풍선에는 AI 가 실제로
  한 말만 나오고(맵 이름만 읽기 쉽게 바꿈), 알림 띠와 안내 칸의 문구는 `show_story.py` 가 정합니다.
- **이야기.** 보스마다 몇 번째 도전인지 세고(이긴 횟수, 진 횟수), 배지/포획/진화/전멸/이로치를 띠로 알립니다.
  기록은 `pokemon_ai_run/show/state.json`, 지금 상황에 맞는 유튜브 제목 후보는 `pokemon_ai_run/show/title_ideas.txt`.
- **채팅.** 채팅 연결(`chat --set-key`)이 돼 있으면 시청자가 `2` 나 `turbo` 로 카메라를 고르고, 보스전마다 `yes` / `no` 로
  결과를 맞히고, `turbo leave out charmander` 처럼 부탁합니다. 낱말 규칙으로만 알아듣고 AI 모델에게 넘기지 않습니다.
  파일에는 표의 합계만 남고 누가 골랐는지는 남지 않습니다.

- **음악.** 큰 화면의 게임이 보스전이면 곡이 바뀌고, 승리와 패배와 새 포켓몬에는 효과음이 납니다 (`show_music.py`, 소리는 에뮬레이터가 냄).
- **목소리.** 큰 화면의 AI 가 말풍선의 말을 소리 내어 하고, 큰일이 생기면 다른 AI 가 끼어듭니다 (`show_voice.py` 가 고르고 `voice_worker.py` 가 만듦).
  Kokoro-82M (Apache 2.0) 을 CPU 로 돌립니다. `python -m pokemon_ai voice` (VOICE_SETUP.bat) 로 한 번 설치하며, 채팅 글은 읽지 않습니다.
- **틀린 상성 말 고치기.** AI 가 하는 말에 타입 상성 이야기가 있으면 내보내기 직전에 게임의 타입표로 확인하고, 틀렸으면 그 부분만 빼거나
  진짜 배율로 만든 문장으로 바꿉니다 (`typetalk.py`). 행동은 바뀌지 않습니다. 고친 말은 자동 보고에 원래 말과 함께 나옵니다.
- **세로 화면.** 같은 이야기를 휴대폰용 9:16 으로 다시 배치해 `http://127.0.0.1:8886/` 페이지로 내보냅니다 (`show_tall.py`, `show_web.py`).
  방송 프로그램의 브라우저 소스(720 x 1280)로 넣으면 됩니다. 휴대폰에서 버튼과 채팅이 덮는 위쪽과 아래쪽에는 없어도 되는 것만 둡니다.
  게임 화면은 에뮬레이터가 페이지로 바로 보내고(초당 30장), 페이지가 열려 있지 않으면 아무 일도 하지 않습니다.
  페이지는 이 컴퓨터에서만 열리고 다른 웹 사이트의 요청은 거절합니다. START_ALL 이나 에뮬레이터를 껐다 켜면 스스로 다시 붙습니다.
  Streamlabs 의 Dual Output 으로 유튜브에 "둘 다" 내보내면 방송과 채팅이 둘이 되는데, `chatplay.py` 가 둘 다 읽어 표를 합칩니다.
  설정 순서는 `windows/사용법.txt` 의 [세로 방송].

포켓몬과 트레이너 그림은 켜져 있는 ROM 에서 그때그때 읽습니다. 저장소에는 게임 그림이 없습니다.

## 방송 비용 계기판 (AI 비용 vs 후원)

에뮬레이터를 `--ai` 로 켜면 화면 맨 위에 오늘/이번 달 **AI API 비용**과 **후원 합계**, 오늘 비용 중 후원이 채운 비율 막대,
마지막 후원자, 안내 문구가 표시됩니다(F7, `--no-meter`). 비용은 각 AI 가 API 응답의 실제 토큰 수(입력/캐시 쓰기/캐시 읽기/출력)에
공식 단가를 곱해 `pokemon_ai_run/costs/<날짜>/<gameN>.json` 에 기록하고 모든 판을 합산합니다. 로컬 모델은 0원.

```bash
python -m pokemon_ai donate 5 "Alice"
```

```bash
python -m pokemon_ai meter
```

안내 문구는 `pokemon_ai_run/meter_message.txt` 로 바꿉니다. 청구 기준은 Claude Console 이고 계기판은 추정치입니다.

**Streamlabs 자동 반영:** Streamlabs Socket API(`https://sockets.streamlabs.com`, Socket.IO)에 접속해서 `donation`(팁)과
`superchat`(유튜브) 이벤트를 `donations.csv` 에 중복 없이 기록합니다. 토큰은 Streamlabs 대시보드 → Settings → API Settings →
API Tokens 의 "Your Socket API Token". `python -m pokemon_ai streamlabs --set-token <토큰>` 으로 한 번 저장하고
`python -m pokemon_ai streamlabs` 로 켜 둡니다(autostart 는 토큰이 있으면 자동으로 켭니다). USD 만 계기판 합계에 들어갑니다.

## 플레이 일지 (판 보고서 → 다음 판 반영)

AI 가 끝날 때마다(최대 행동 도달, 창 닫기, Ctrl+C) `--workdir` 아래에 문서를 남깁니다.

| 파일 | 내용 |
|---|---|
| `journal/run_001_날짜.md` | 판 하나의 보고서: 진행 기록(처음 간 맵/배지를 몇 번째 행동에), 오래 머문 곳, 막힘(어디서 무엇을 반복했는지)/전멸, 새 교훈, 한국어 요약, 다음 판 조언 |
| `JOURNAL.md` | 판마다 요약이 쌓이는 누적 일지 |
| `next_run_advice.md` | 다음 판 시작 브리핑에 자동으로 들어가는 조언(영문). 직접 고쳐서 힌트를 줘도 됨 |

Claude 를 쓸 수 있으면 판 끝에 Claude 가 보고서를 읽고 한국어 요약과 영어 조언을 씁니다(호출 1번).
`--local-only` 에서는 기록만으로 조언을 자동 생성합니다. 보기: `python -m pokemon_ai journal --workdir <폴더>`

## 미리 알아둘 점

- **엔딩까지 확실히 간다는 보장은 없습니다.** 비슷한 실험들(AI가 포켓몬을 플레이하는 공개 프로젝트들)을 보면
  미로 같은 던전(달맞이산, 로켓단 아지트, 실프주식회사), 퍼즐, HM 사용에서 오래 헤매는 일이 많습니다.
  막히면 직접 몇 걸음 진행시켜 주거나 `notes.md`에 힌트를 적어 주면 도움이 됩니다.
- **비용**: 행동 1번마다 API 호출 1번입니다. 엔딩까지는 보통 수천~수만 번의 행동이 필요하니
  처음엔 `--max-actions 100` 정도로 짧게 돌려서 `[usage]` 출력으로 토큰 사용량을 먼저 확인하세요.
  비용을 줄이려면 `--model claude-sonnet-5-5`나 `--effort low`를 쓸 수 있습니다(대신 덜 똑똑함).
- 게임 옵션에서 **TEXT SPEED를 FAST**로 바꿔두면 대화 진행이 훨씬 빠릅니다.
- mGBA의 빨리감기(Fast forward)를 켜 두면 걷기/대기 시간이 줄어듭니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| `mgba_bridge.lua` | mGBA 안에서 도는 TCP 서버. 버튼 입력·메모리 읽기·스크린샷·세이브스테이트 |
| `bridge.py` | 위 서버에 접속하는 Python 클라이언트 |
| `rom.py` | 게임마다 다른 숫자 (메모리 주소, 저장 데이터 자리, 배지 플래그, 바닥 타일). 파이어레드와 에메랄드 두 칸 |
| `emerald_check.py` | 에메랄드 롬 확인 (EMERALD_CHECK.bat): 롬의 지문과 새 게임 시작 직후의 값 |
| `world.py`, `world_emerald.json` | 세계 지도 길 안내: 어느 출구로 나가야 목표 맵에 가는지 계산 (tools/build_world.py 가 만든 자료) |
| `story_emerald.py` | 에메랄드의 이야기 38단계: 끝났는지 보는 플래그와 가야 할 맵 |
| `entry_emerald.py` | 에메랄드 엔트리: 게임마다 3마리, 잡는 풀숲, 비전머신 도우미 |
| `trainers_emerald.py` | 챔피언로드의 트레이너 16명: 사천왕 전에 상금과 경험치를 얻는다 |
| `spares_emerald.py` | 리그 상점에서 팔 물건: 가르칠 포켓몬이 없는 기술머신, 남은 볼, 금구슬 따위 -> 약값 |
| `agent_ahead.py`, `duel.py`, `duel.json` | 사천왕전에서 앞을 내다보기: 남은 배틀을 여러 번 끝까지 쳐 보고 가장 자주 이기는 행동을 고른다 (상대의 생각까지 원본 그대로. tools/build_duel.py 가 만든 자료) |
| `firered.py` | 파이어레드 RAM 해석 (파티 데이터 복호화, 배틀 정보, 배지, 소지금) |
| `maps.py` | 맵 번호 → 맵 이름 표 |
| `agent.py` | Claude 도구 호출 루프 |
| `agent_walk.py`, `pathing.py`, `nearby.py`, `boulders.py` | 이동(go_to) / 길 찾기 / 주변 사람·출구·표지판 목록 / 챔피언로드 바위 |
| `agent_fight.py`, `agent_battle.py` | 배틀 한 턴(기술 고르기, 교체, 2:2) / 배틀 앞뒤 판단(포획, 훈련, 회복, 대사) |
| `agent_moves.py`, `agent_items.py`, `agent_events.py`, `agent_common.py` | 기술 가르치기·공중날기 / 가방·상점 / PC·이벤트 / 같이 쓰는 이름 |
| `guide.py`, `advisor.py`, `gamedata.py` | 단계별 공략 / 상성·데미지·기술 배치 계산 / 원작 데이터 표 |
| `typetalk.py` | AI 가 한 말 속의 타입 상성이 맞는지 확인하고 고치기 |
| `hybrid.py` | 로컬 모델(Ollama) + Claude 코치 혼합 모드 |
| `journal.py` | 판 보고서, 누적 일지, 다음 판 조언 |
| `autostart.py` | 한 번에 시작 (Ollama, 에뮬레이터, 게임마다 AI) |
| `streamlabs.py` | Streamlabs 후원/슈퍼챗 자동 기록 (Socket API) |
| `costs.py` | API 비용 계산(공식 단가), 날짜별 비용/후원 기록, 계기판 문구 |
| `show.py`, `show_story.py`, `show_panels.py`, `show_art.py` | 방송 화면: 연결과 진행 / 판단과 문구 / 판 그리기 / 로봇·배지·ROM 그림 |
| `show_music.py`, `show_assets/music/` | 장면에 맞는 곡 고르기 / 직접 만든 곡 (`stream_assets/make_bgm_deep.py`, `make_scene_music.py`) |
| `show_canvas.py`, `show_tall.py`, `show_web.py`, `show_assets/vertical.html` | 두 화면이 같이 쓰는 그림판과 알림 차례 / 세로 배치 / 세로 페이지를 내주는 작은 웹 서버 / 그 페이지 |
| `chatplay.py`, `viewer_requests.py` | 유튜브 채팅 읽기(투표, 예상) / 시청자 부탁 들어주기 |
| `multi.py` | 직접 만든 에뮬레이터에 여러 판 + 판마다 AI |
| `learning.py` | 경험 학습 (교훈, 지도 기억, 막힘 감지, 판별 성적) |
| `__main__.py` | 명령줄 진입점 (`check` / `press` / `play`) |

RAM 주소와 구조체 오프셋은 pret/pokefirered 디컴파일 프로젝트(symbols 브랜치의 `pokefirered.sym`,
`include/global.h`, `include/pokemon.h`, `include/main.h`)에서 가져왔습니다.

## 테스트

롬/에뮬레이터/API 없이 돌아가는 테스트입니다 (Lua 스크립트는 `lupa`로 실제 Lua 5.4에서 실행해 검증).

```bash
pip install pytest lupa
python -m pytest tests/test_pokemon_ai.py
```
