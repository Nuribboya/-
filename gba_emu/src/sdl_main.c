/* 창이 있는 실행기 (SDL2).
 *
 *   gbaemu-sdl ROM.gba [--bios FILE] [--scale N] [--frames N]
 *
 * 조작 (아래 key_map 표를 고치면 원하는 대로 바꿀 수 있다)
 *   방향키 = 십자키   Z = A   X = B   Enter = START   Backspace = SELECT   A = L   S = R
 *   Tab(누르고 있기) = 빨리감기   P = 일시정지   F5 = 상태 저장   F8 = 상태 불러오기
 *   F12 = 스크린샷   Esc = 종료
 * 게임 세이브(.sav)는 ROM 옆에 자동으로 읽고/저장한다.
 */
#include "gba.h"

#include <SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int gba_save_size(GBA *g); /* bus.c */

static const struct { SDL_Keycode sdl; int gba; } key_map[] = {
    {SDLK_z, KEY_A},          {SDLK_x, KEY_B},
    {SDLK_RETURN, KEY_START}, {SDLK_BACKSPACE, KEY_SELECT},
    {SDLK_RIGHT, KEY_RIGHT},  {SDLK_LEFT, KEY_LEFT},
    {SDLK_UP, KEY_UP},        {SDLK_DOWN, KEY_DOWN},
    {SDLK_a, KEY_L},          {SDLK_s, KEY_R},
};

#define FAST_FORWARD_FRAMES 4 /* 빨리감기 배속 */
#define FRAME_RATE 59.7275    /* GBA 실제 주사율 */

static void with_ext(char *out, size_t n, const char *rom, const char *ext) {
    snprintf(out, n, "%s", rom);
    char *dot = strrchr(out, '.');
    if (dot && !strchr(dot, '/')) *dot = 0;
    strncat(out, ext, n - strlen(out) - 1);
}

static bool write_file(const char *path, const void *data, size_t n) {
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    bool ok = fwrite(data, 1, n, f) == n;
    fclose(f);
    return ok;
}

/* 상태 저장: GBA 구조체를 통째로 저장 (ROM 포인터만 제외) */
static void save_state(GBA *g, const char *path) {
    uint8_t *rom = g->rom;
    uint32_t rom_size = g->rom_size;
    g->rom = NULL;
    bool ok = write_file(path, g, sizeof *g);
    g->rom = rom;
    g->rom_size = rom_size;
    printf(ok ? "상태 저장: %s\n" : "상태 저장 실패: %s\n", path);
}

static void load_state(GBA *g, const char *path) {
    static GBA tmp;
    FILE *f = fopen(path, "rb");
    if (!f) { printf("저장된 상태가 없습니다: %s\n", path); return; }
    size_t n = fread(&tmp, 1, sizeof tmp, f);
    fclose(f);
    if (n != sizeof tmp) { printf("상태 파일이 이 버전과 맞지 않습니다: %s\n", path); return; }
    tmp.rom = g->rom;
    tmp.rom_size = g->rom_size;
    *g = tmp;
    printf("상태 불러오기: %s\n", path);
}

int main(int argc, char **argv) {
    const char *rom = NULL, *bios = NULL;
    int scale = 3;
    long max_frames = -1;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--bios") && i + 1 < argc) bios = argv[++i];
        else if (!strcmp(argv[i], "--scale") && i + 1 < argc) scale = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--frames") && i + 1 < argc) max_frames = atol(argv[++i]);
        else if (argv[i][0] != '-') rom = argv[i];
    }
    if (!rom) {
        fprintf(stderr, "사용법: gbaemu-sdl ROM.gba [--bios FILE] [--scale N]\n");
        return 2;
    }
    if (scale < 1) scale = 1;

    static GBA g;
    gba_init(&g);
    if (!gba_load_rom(&g, rom)) { fprintf(stderr, "ROM 을 열 수 없습니다: %s\n", rom); return 1; }
    if (bios && !gba_load_bios(&g, bios)) { fprintf(stderr, "BIOS 를 열 수 없습니다: %s\n", bios); return 1; }

    char sav_path[1024], state_path[1024], shot_path[1024];
    with_ext(sav_path, sizeof sav_path, rom, ".sav");
    with_ext(state_path, sizeof state_path, rom, ".state");
    FILE *f = fopen(sav_path, "rb");
    if (f) { size_t n = fread(g.save, 1, sizeof g.save, f); fclose(f); printf("세이브 불러옴: %s (%zu바이트)\n", sav_path, n); }
    gba_reset(&g);

    if (SDL_Init(SDL_INIT_VIDEO) != 0) { fprintf(stderr, "SDL 초기화 실패: %s\n", SDL_GetError()); return 1; }
    SDL_Window *win = SDL_CreateWindow("나만의 GBA", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                       SCREEN_W * scale, SCREEN_H * scale, SDL_WINDOW_RESIZABLE);
    SDL_Renderer *ren = win ? SDL_CreateRenderer(win, -1, 0) : NULL;
    SDL_Texture *tex = ren ? SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, SCREEN_W, SCREEN_H) : NULL;
    if (!tex) { fprintf(stderr, "창 생성 실패: %s\n", SDL_GetError()); return 1; }
    SDL_RenderSetLogicalSize(ren, SCREEN_W, SCREEN_H);

    bool running = true, paused = false, fast = false;
    uint64_t freq = SDL_GetPerformanceFrequency(), next = SDL_GetPerformanceCounter();
    uint64_t frame_ticks = (uint64_t)(freq / FRAME_RATE);
    int shot_no = 0;

    while (running) {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT) running = false;
            if (e.type != SDL_KEYDOWN && e.type != SDL_KEYUP) continue;
            bool down = e.type == SDL_KEYDOWN;
            SDL_Keycode k = e.key.keysym.sym;
            for (size_t i = 0; i < sizeof key_map / sizeof key_map[0]; i++)
                if (key_map[i].sdl == k) gba_set_key(&g, key_map[i].gba, down);
            if (k == SDLK_TAB) fast = down;
            if (!down || e.key.repeat) continue;
            switch (k) {
            case SDLK_ESCAPE: running = false; break;
            case SDLK_p: paused = !paused; SDL_SetWindowTitle(win, paused ? "나만의 GBA (일시정지)" : "나만의 GBA"); break;
            case SDLK_F5: save_state(&g, state_path); break;
            case SDLK_F8: load_state(&g, state_path); break;
            case SDLK_F12:
                snprintf(shot_path, sizeof shot_path, "screenshot_%03d.png", shot_no++);
                if (png_write_rgb(shot_path, g.framebuffer, SCREEN_W, SCREEN_H)) printf("스크린샷: %s\n", shot_path);
                break;
            default: break;
            }
        }

        if (!paused) {
            int n = fast ? FAST_FORWARD_FRAMES : 1;
            for (int i = 0; i < n; i++) gba_run_frame(&g);
        }
        SDL_UpdateTexture(tex, NULL, g.framebuffer, SCREEN_W * 4);
        SDL_RenderClear(ren);
        SDL_RenderCopy(ren, tex, NULL, NULL);
        SDL_RenderPresent(ren);

        if (max_frames >= 0 && (long)g.frame >= max_frames) running = false;

        /* 실제 속도(약 59.73fps)에 맞춰 대기 */
        next += frame_ticks;
        uint64_t now = SDL_GetPerformanceCounter();
        if (now < next) SDL_Delay((uint32_t)((next - now) * 1000 / freq));
        else next = now;
    }

    if (gba_save_size(&g)) {
        if (write_file(sav_path, g.save, (size_t)gba_save_size(&g))) printf("세이브 저장: %s\n", sav_path);
    }
    SDL_DestroyTexture(tex);
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
