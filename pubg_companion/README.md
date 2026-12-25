# 나만의 배그 앱

PC용 PUBG 맨몸 존버 자리 찾기 (비공식 팬 도구).

- 낙하 전: 한적함, 실제 생존 비율, 엄폐, 첫 자기장 확률로 맵 전체를 점수 매겨 8곳 추천. 비행기 경로로 거를 수 있음
- 자기장 뜬 뒤: 흰 원과 내 위치를 표시하면 다음 자리와 걸어갈 길을 계산
- 자기장 예측: 남은 원을 6,000번 모의로 굴려 다음 원, 마지막 원 확률을 지도에 표시 (`forecast`)
- 내 기록: 조용했음 / 사람 만남을 남기면 근처 점수에 반영

`data/*.json`은 `tools/analyze.py`가 PUBG 공식 지도에서 뽑은 273x273 칸 자료입니다 (칸 1바이트: 엄폐 0-7, 초록 8, 건물 단계 <<4, 길 64, 갈 수 없음 128).
`tools/fetch.py`는 PUBG 공식 API에서 최근 2주 표본 경기를 받고(무료 API 키 필요), `tools/crowd.py`는 그 기록으로 붐비는 정도와 생존 비율을 계산해 같은 파일에 넣습니다. 지금 자료는 2026-12-11~24 스팀 8,026판입니다. 계정 정보는 저장하지 않습니다.

새 자료로 바꾸기: `python3 tools/fetch.py <폴더>` 다음 맵마다 `python3 tools/crowd.py <폴더> erangel`. 패치로 원 크기가 바뀔 수 있으니 `python3 tools/zones.py <폴더>`로 잰 값을 `index.html`의 `z`, `sh`와 비교합니다.

맵 지명과 자기장 값은 `index.html`의 `M`, 주간 맵 일정은 `R`(2027년 1월 6일까지)에 있습니다.

로컬 실행: 이 폴더에서 `python3 -m http.server` 후 http://localhost:8000

지도: https://github.com/pubg/api-assets (© KRAFTON).
