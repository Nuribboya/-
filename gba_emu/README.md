# 나만의 GBA 에뮬레이터

C로 처음부터 만든 게임보이 어드밴스(GBA) 에뮬레이터입니다. 외부 라이브러리 없이 돌아가고,
창으로 플레이하는 버전만 SDL2를 씁니다. 코드가 작고 한국어 주석이 달려 있어서 원하는 대로 고치기 쉽습니다.

## 지금 되는 것

| 부분 | 상태 |
|---|---|
| CPU (ARM7TDMI) | ARM·Thumb 명령어 전부, 레지스터 뱅크, 예외/인터럽트, 2단 프리페치 |
| 화면 | 모드 0~5, 일반/회전 배경, 일반/회전 스프라이트, 윈도우, 반투명·밝기 효과 |
| 하드웨어 | DMA 4채널, 타이머 4개(연쇄 포함), 키 입력, HBlank/VBlank/VCount 인터럽트 |
| BIOS | BIOS 파일 없이 동작 (자주 쓰는 BIOS 함수를 C로 구현). 본인 BIOS 파일을 넣어도 됨 |
| 세이브 | SRAM, Flash 64KB/128KB (파이어레드는 Flash 128KB) |
| 편의 기능 | 빨리감기, 일시정지, 상태 저장/불러오기, 스크린샷 |

**아직 없는 것:** 소리, EEPROM 세이브, 모자이크 효과, 정밀한 메모리 대기 시간.

## 정확도 검사

공개 테스트 롬 모음 [jsmolka/gba-tests](https://github.com/jsmolka/gba-tests) 9개를 모두 통과합니다
(ARM, Thumb, 메모리, BIOS, NES 파이프라인, SRAM, Flash 64K/128K, 세이브 없음).

```bash
make test
```

## 빌드

명령줄 버전(창 없음)은 C 컴파일러만 있으면 됩니다.

```bash
make
```

창으로 플레이하는 버전은 SDL2가 필요합니다.

- Ubuntu/Debian: `sudo apt install libsdl2-dev`
- macOS: `brew install sdl2`
- Windows: [MSYS2](https://www.msys2.org) 의 MINGW64 터미널에서 `pacman -S mingw-w64-x86_64-gcc mingw-w64-x86_64-SDL2 make`

```bash
make gbaemu-sdl
```

## 실행

```bash
./gbaemu-sdl 게임.gba
```

| 키 | 기능 |
|---|---|
| 방향키 | 십자키 |
| Z / X | A / B |
| Enter / Backspace | START / SELECT |
| A / S | L / R |
| Tab (누르고 있기) | 빨리감기 (4배) |
| P | 일시정지 |
| F5 / F8 | 상태 저장 / 불러오기 (`게임.state`) |
| F12 | 스크린샷 |
| Esc | 종료 (게임 세이브는 `게임.sav` 로 자동 저장) |

창 없이 실행해서 스크린샷만 뽑을 수도 있습니다 (자동화·테스트용).

```bash
./gbaemu 게임.gba --frames 600 --press 300:START --screenshot out.png --regs
```

## 입맛대로 고치기 좋은 곳

| 바꾸고 싶은 것 | 위치 |
|---|---|
| 키 배치 | `src/sdl_main.c` 의 `key_map` 표 |
| 빨리감기 배속 | `src/sdl_main.c` 의 `FAST_FORWARD_FRAMES` |
| 창 크기 | 실행 옵션 `--scale N` (기본 3배) |
| 화면 색감 (필터, 색 보정) | `src/ppu.c` 의 `to_rgb` 함수 — 모든 픽셀이 여기를 거침 |
| 게임 메모리 엿보기/조작 (치트, AI 연결) | `bus_read8` / `bus_write8` (`src/bus.c`), 매 프레임은 `gba_run_frame` |

## 파일 구성

| 파일 | 역할 |
|---|---|
| `src/cpu.c` | ARM7TDMI CPU |
| `src/bus.c` | 메모리 맵, I/O 레지스터, DMA, 타이머, 인터럽트, 화면 타이밍, 세이브 메모리 |
| `src/ppu.c` | 화면 그리기 |
| `src/bios_hle.c` | BIOS 대체 구현 |
| `src/png.c` | PNG 저장 |
| `src/main.c` | 명령줄 실행기 |
| `src/sdl_main.c` | 창 실행기 |

ROM 과 BIOS 파일은 직접 가진 기기/카트리지에서 추출한 것을 사용하세요.
