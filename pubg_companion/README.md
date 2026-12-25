# 나만의 배그 앱

PC용 PUBG 맨몸 존버 자리 찾기 (비공식 팬 도구).

- 낙하 전: 한적함, 엄폐, 첫 자기장 확률로 맵 전체를 점수 매겨 8곳 추천. 비행기 경로로 거를 수 있음
- 자기장 뜬 뒤: 흰 원과 내 위치를 표시하면 다음 자리와 걸어갈 길을 계산
- 자기장 예측: 남은 원을 6,000번 모의로 굴려 다음 원, 마지막 원 확률을 지도에 표시 (`forecast`)
- 내 기록: 조용했음 / 사람 만남을 남기면 근처 점수에 반영

`data/*.json`은 `tools/analyze.py`가 PUBG 공식 지도에서 뽑은 273x273 칸 자료입니다 (칸 1바이트: 엄폐 0-7, 초록 8, 건물 단계 <<4, 길 64, 갈 수 없음 128).
`tools/extract.py`, `tools/crowd.py`는 실제 경기 기록에서 붐비는 정도(`c`, `v`, `k`)를 계산합니다. 2026년 5월 스팀 122판 기준이며 https://github.com/denyschepelyuk/PUBG_Erangel_telemetry 의 원본을 썼습니다.
맵 지명, 추정용 낙하 비율은 `index.html`의 `M`, 주간 맵 일정은 `R`(2027년 1월 6일까지)에 있습니다.

로컬 실행: 이 폴더에서 `python3 -m http.server` 후 http://localhost:8000

지도: https://github.com/pubg/api-assets (© KRAFTON). 추정 맵 낙하 비율: PUBGEOS, PUBG.ARMY.
