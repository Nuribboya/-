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

gbaemu-sdl: $(CORE) src/sdl_main.c src/ai_link.c src/ai_link.h src/gba.h
	$(CC) $(CFLAGS) -o $@ $(CORE) src/sdl_main.c src/ai_link.c $(LDLIBS) $$(sdl2-config --cflags --libs) $(NETLIBS)

test: gbaemu
	./tests/run_tests.sh

clean:
	rm -f gbaemu gbaemu-sdl

.PHONY: all test clean
