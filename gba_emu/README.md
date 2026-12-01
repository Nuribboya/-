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
| 여러 게임 동시 실행 | 한 창에 최대 16개를 바둑판처럼 띄워 동시에 실행 (게임마다 스레드 1개) |
| 편의 기능 | 빨리감기, 일시정지, 상태 저장/불러오기, 스크린샷, 전체 화면 |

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

게임 하나:

```bash
./gbaemu-sdl 게임.gba
```

여러 게임 동시에 (파일 여러 개, 또는 폴더를 주면 안의 .gba 전부):

```bash
./gbaemu-sdl 파이어레드.gba 리프그린.gba 에메랄드.gba
```

```bash
./gbaemu-sdl roms/
```

- 같은 ROM 을 여러 번 넣어도 됩니다. 세이브는 `게임.sav`, `게임_2.sav`, `게임_3.sav` … 로 따로 저장됩니다.
- 화면은 게임 수에 맞춰 바둑판으로 배치됩니다 (4개면 2×2, 9개면 3×3).
- 창 크기는 자동으로 화면에 맞추고, `--scale N` 으로 직접 정할 수 있습니다.

| 키 | 기능 |
|---|---|
| 방향키 | 십자키 |
| Z / X | A / B |
| Enter / Backspace | START / SELECT |
| A / S | L / R |
| 마우스 클릭, 숫자키 1~9 | 조작할 게임 선택 (노란 테두리) |
| F2 | 동시 입력 켜기/끄기 (모든 게임에 같은 키) |
| Tab (누르고 있기) | 전체 빨리감기 (4배) |
| P / F3 | 선택한 게임 일시정지 / 전체 일시정지 (정지한 화면은 어둡게) |
| F5 / F8 | 선택한 게임 상태 저장 / 불러오기 (`게임.state`) |
| F12 / F10 | 선택한 게임 스크린샷 / 창 전체 스크린샷 |
| F11 | 전체 화면 |
| Esc | 종료 (모든 게임의 세이브 자동 저장) |

**몇 개까지 제속도로 도나:** 4코어 CPU에서 테스트 롬 기준으로 9개는 제속도(60fps), 16개는 약 51fps 였습니다.
실제 게임은 CPU 를 쉬게 하는 구간이 많아서 보통 이보다 가볍지만, 게임마다 다릅니다.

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
| `src/sdl_main.c` | 창 실행기 (여러 게임 동시 실행) |

ROM 과 BIOS 파일은 직접 가진 기기/카트리지에서 추출한 것을 사용하세요.
