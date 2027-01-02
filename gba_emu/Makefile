CC ?= cc
CFLAGS ?= -O2 -std=c11 -Wall -Wextra -Wno-unused-parameter
LDLIBS = -lm

CORE = src/cpu.c src/bus.c src/ppu.c src/bios_hle.c src/png.c

all: gbaemu

gbaemu: $(CORE) src/main.c src/gba.h
	$(CC) $(CFLAGS) -o $@ $(CORE) src/main.c $(LDLIBS)

# 창이 있는 버전 (SDL2 필요)
ifeq ($(OS),Windows_NT)
NETLIBS = -lws2_32
endif

WINDOW = src/sdl_main.c src/machine.c src/ai_link.c src/clip.c src/screen.c src/feed.c src/sound.c
HEADERS = src/machine.h src/ds.h src/ai_link.h src/clip.h src/screen.h src/feed.h src/sound.h src/stb_vorbis.c src/net.h src/font7x13.h src/gba.h

gbaemu-sdl: $(CORE) $(WINDOW) $(HEADERS)
	$(CC) $(CFLAGS) -o $@ $(CORE) $(WINDOW) $(LDLIBS) $$(sdl2-config --cflags --libs) $(NETLIBS)

# 리눅스에서 윈도우용 exe 만들기 (SDL 정적 링크, exe 하나로 실행)
#   필요: x86_64-w64-mingw32-gcc, SDL2 mingw 개발 패키지 (SDL2-devel-2.x-mingw.tar.gz 를 풀어서 경로 지정)
#   make gbaemu.exe SDL2_MINGW=/경로/SDL2-2.30.9/x86_64-w64-mingw32
WINCC ?= x86_64-w64-mingw32-gcc
gbaemu.exe: $(CORE) $(WINDOW) $(HEADERS)
	$(WINCC) $(CFLAGS) -I$(SDL2_MINGW)/include/SDL2 -Dmain=SDL_main -o $@ $(CORE) $(WINDOW) \
	  -L$(SDL2_MINGW)/lib -lmingw32 -lSDL2main -Wl,-Bstatic -lSDL2 -Wl,-Bdynamic -lm -lws2_32 -lkernel32 -luser32 \
	  -lgdi32 -lwinmm -limm32 -lole32 -loleaut32 -lversion -luuid -ladvapi32 -lsetupapi -lshell32 -ldinput8 \
	  -static-libgcc -mconsole

test: gbaemu
	./tests/run_tests.sh

clean:
	rm -f gbaemu gbaemu-sdl gbaemu.exe

.PHONY: all test clean
