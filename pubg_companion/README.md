# 나만의 배그 앱

PC용 PUBG 맨몸 존버 자리 찾기 (비공식 팬 도구).

- 낙하 전: 한적함, 실제 생존 비율, 엄폐, 첫 자기장 확률로 맵 전체를 점수 매겨 8곳 추천. 비행기 경로로 거를 수 있음
- 자기장 뜬 뒤: 흰 원과 내 위치를 표시하면 다음 자리와 걸어갈 길을 계산. 점수는 실제 경기에서 조용히 걷던 사람이 세 단계 뒤까지 산 비율에 맞춤 (`LIVE`, `tools/ingame.py`)
- 숨을 자리: 실제 경기에서 서로 다른 2판 이상이 40초 넘게 가만히 숨어 있던 자리를 1m 단위로 모은 것. 원 안에서는 이 자리들을 추천 순이나 가까운 순으로 보여 주고, 낙하 전에는 내릴 곳마다 동서남북으로 옮겨 숨을 자리를 하나씩 보여 줌 (`hidden`, `order`, `around`, `tools/hides.py`)
- 게임 중 화면(`#game`): 두 번째 모니터에 한 장으로 띄워 두는 화면. 실제 크기 원을 눌러서 놓으면 "그대로 / 어느 쪽 몇 m", 나침반 숫자, 자기장이 닫히는 시간을 크게 보여 줌. 게임 화면 위에 겹치거나 게임을 읽는 기능은 넣지 않음(운영정책 위반)
- 자기장 예측: 남은 원을 6,000번 모의로 굴려 다음 원, 마지막 원 확률을 지도에 표시 (`forecast`)

## 윈도우 exe

`sh exe/build.sh`로 `dist/BaegeuApp.exe`를 만듭니다(Go만 있으면 됨). 앱 파일이 exe 안에 다 들어 있고, 켤 때마다

1. `%LOCALAPPDATA%\BaegeuApp`에 풀고, 이 브랜치에 새 자료나 새 화면이 있으면 바뀐 파일만 받습니다. 인터넷이 안 되면 있는 것으로 엽니다.
2. 엣지(없으면 크롬, 웨일)의 앱 창으로 띄워 게임을 안 하는 쪽 모니터에 꽉 채웁니다.
3. 몇 초 안에(시험에서 1~5초) 스스로 꺼집니다. 게임 중에 남는 것은 엣지 창뿐입니다.

지울 때는 exe와 위 폴더를 지웁니다. `exe/`나 `index.html`이 바뀌면 깃허브가 진짜 윈도우와 엣지에서 눌러 보고 백신 검사까지 합니다(`.github/workflows/baegeu-app-exe.yml`).

## 자료 갱신

매주 수요일 자동으로 갱신하도록 예약되어 있습니다. 직접 할 때:

```bash
pip install numpy scipy orjson
PUBG_API_KEY=... python3 tools/refresh.py /tmp/bg-$(date +%F)
```

20분쯤 걸리고, 끊기면 같은 명령으로 이어서 합니다. 최근 2주 경기를 받아 자기장 값을 다시 재고, 추천을 만들 때 쓰지 않은 경기로 채점하고, 화면까지 점검한 뒤에만 `data/`를 바꿉니다. 문제가 있으면 이유를 보여 주고 아무것도 바꾸지 않습니다.

`data/meta.json`의 `rot`는 AS 서버 일반전의 이번 주 맵 일정입니다. `["시작", "끝", "erangel,taego,..."]` (UTC, 수요일 02:00 교체)이고 공식 공지를 보고 직접 추가합니다. `refresh.py`가 실제로 나온 맵과 비교해 줍니다.

| 파일 | 하는 일 |
|---|---|
| `tools/refresh.py` | 아래를 순서대로 돌리고 문제가 없을 때만 자료 교체 |
| `tools/fetch.py` | PUBG 공식 API에서 경기를 받아 원, 착지, 이동 위치, 숨은 기록, 문과 창문 위치만 추림. 계정 정보는 저장하지 않음 |
| `tools/zones.py` | 맵별 첫 원 크기, 줄어드는 비율, 닫히는 시간 |
| `tools/crowd.py` | 붐비는 정도, 생존 비율, 비행기 경로 영향 |
| `tools/hides.py` | 숨을 자리와 안 들킨 비율. 다른 경기로 채점하는 `test`도 여기 있음 |
| `tools/check.js` | 맵 7개를 열어 오류와 화면 넘침 확인, 추천 자리 추출, 게임 중 화면을 모니터 크기 7가지로 눌러 보기 |
| `tools/ingame.py` | 자기장이 뜬 뒤 점수(`LIVE`)와 "그대로 있기 / 옮기기" 판단의 근거. 매주 돌리지 않음 |
| `exe/` | 윈도우 exe. `files.go` 자료 풀기와 받기, `main_windows.go` 창 띄우기, `host.js` 파일로 열 때 자료 읽기 |
| `tools/analyze.py` | 공식 지도 그림에서 엄폐, 건물, 길, 물 추출. 지도가 바뀔 때만 |
| `tools/ground.py` | 공식 지도 그림에서 구조물과 길을 4m 칸으로 골라 `ground.npz`에 저장(숨을 자리의 종류를 나누는 데 씀). 지도가 바뀔 때만 |

`data/<맵>.json`의 `g`는 273x273 칸 지형(칸 1바이트: 엄폐 0-7, 초록 8, 건물 단계 <<4, 길 64, 갈 수 없음 128)이고 나머지는 `tools/crowd.py`와 `tools/hides.py`(`h`, `ha`) 맨 위에 설명이 있습니다. 맵 지명은 `index.html`의 `M`에 있습니다.

로컬 실행: 이 폴더에서 `python3 -m http.server` 후 http://localhost:8000

지도: https://github.com/pubg/api-assets (© KRAFTON). `maps/`는 저해상도 그림(지명 있음), `maps/hi/`는 고해상도 그림(지명 없음, 8192px)을 4096px WebP(품질 62)로 줄인 것입니다. 고해상도 원본은 `https://media.githubusercontent.com/media/pubg/api-assets/master/Assets/Maps/<맵>_Main_No_Text_High_Res.png`에서 받습니다.
