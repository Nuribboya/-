/* 창이 있는 실행기 (SDL2). 여러 ROM 을 한 창에 바둑판처럼 띄워 동시에 돌린다.
 *
 *   gbaemu-sdl 게임1.gba [게임2.gba ...] [폴더] [--bios FILE] [--scale N]
 *     - 폴더를 주면 그 안의 .gba 파일을 모두 불러온다 (최대 16개)
 *     - 같은 ROM 을 여러 번 넣어도 되고, 각자 따로 세이브된다
 *
 * 조작 (아래 key_map 표를 고치면 원하는 대로 바꿀 수 있다)
 *   방향키 = 십자키   Z = A   X = B   Enter = START   Backspace = SELECT   A = L   S = R
 *   마우스 클릭 / 숫자키 1~9 = 조작할 게임 선택 (노란 테두리)
 *   F2 = 동시 입력 켜기/끄기 (모든 게임에 같은 키 입력)
 *   Tab(누르고 있기) = 전체 빨리감기   P = 선택한 게임 일시정지   F3 = 전체 일시정지
 *   F5 / F8 = 선택한 게임 상태 저장 / 불러오기   F12 = 선택한 게임 스크린샷   F10 = 창 전체 스크린샷
 *   F11 = 전체 화면   Esc = 종료 (게임 세이브 .sav 는 자동 저장)
 *
 * 게임마다 스레드를 하나씩 써서 CPU 코어를 나눠 쓴다.
 */
#define _DEFAULT_SOURCE /* realpath */
#include "gba.h"

#include <SDL.h>
#include <limits.h>
#include <dirent.h>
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

#define MAX_GAMES 16
#define FAST_FORWARD_FRAMES 4 /* 빨리감기 배속 */
#define FRAME_RATE 59.7275    /* GBA 실제 주사율 */
#define GAP 4                 /* 화면 사이 간격(테두리 자리) */

typedef struct {
    GBA g;
    char rom_path[1024], real_path[4096], sav_path[1100], state_path[1100], name[16];
    bool paused;
    int frames_to_run;
    bool quit;
    SDL_Thread *thread;
    SDL_sem *go, *done;
    SDL_Texture *tex;
} Game;

static Game *games[MAX_GAMES];
static int ngames = 0;

/* ---- 파일 도우미 ---------------------------------------------------------- */
static bool write_file(const char *path, const void *data, size_t n) {
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    bool ok = fwrite(data, 1, n, f) == n;
    fclose(f);
    return ok;
}

static bool has_gba_ext(const char *name) {
    size_t n = strlen(name);
    return n > 4 && (!strcmp(name + n - 4, ".gba") || !strcmp(name + n - 4, ".GBA"));
}

static char *copy_str(const char *s) {
    size_t n = strlen(s) + 1;
    char *d = malloc(n);
    if (d) memcpy(d, s, n);
    return d;
}

static int cmp_str(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

/* 경로가 폴더면 안의 .gba 를 이름순으로, 파일이면 그대로 목록에 추가 */
static void collect_roms(const char *path, char **out, int *n) {
    DIR *d = opendir(path);
    if (!d) {
        if (*n < MAX_GAMES) out[(*n)++] = copy_str(path);
        return;
    }
    char *found[256];
    int nf = 0;
    struct dirent *e;
    while ((e = readdir(d)) && nf < 256) {
        if (!has_gba_ext(e->d_name)) continue;
        size_t len = strlen(path) + strlen(e->d_name) + 2;
        found[nf] = malloc(len);
        snprintf(found[nf++], len, "%s/%s", path, e->d_name);
    }
    closedir(d);
    qsort(found, (size_t)nf, sizeof found[0], cmp_str);
    for (int i = 0; i < nf; i++) {
        if (*n < MAX_GAMES) out[(*n)++] = found[i];
        else free(found[i]);
    }
}

/* ---- 게임 하나 준비 ------------------------------------------------------- */
static int run_thread(void *arg) {
    Game *gm = arg;
    for (;;) {
        SDL_SemWait(gm->go);
        if (gm->quit) break;
        for (int i = 0; i < gm->frames_to_run; i++) gba_run_frame(&gm->g);
        SDL_SemPost(gm->done);
    }
    return 0;
}

static Game *open_game(const char *rom, const char *bios, int index) {
    Game *gm = calloc(1, sizeof *gm);
    if (!gm) return NULL;
    gba_init(&gm->g);
    if (!gba_load_rom(&gm->g, rom)) { fprintf(stderr, "ROM 을 열 수 없습니다: %s\n", rom); free(gm); return NULL; }
    if (bios && !gba_load_bios(&gm->g, bios)) fprintf(stderr, "BIOS 를 열 수 없어서 내장 BIOS 를 씁니다: %s\n", bios);
    snprintf(gm->rom_path, sizeof gm->rom_path, "%s", rom);
#ifdef _WIN32
    if (!_fullpath(gm->real_path, rom, sizeof gm->real_path))
#else
    if (!realpath(rom, gm->real_path))
#endif
        snprintf(gm->real_path, sizeof gm->real_path, "%s", rom);

    /* 세이브 파일 이름: 같은 ROM 이 앞에 이미 있으면 _2, _3 ... 을 붙인다 */
    int dup = 0;
    for (int i = 0; i < index; i++)
        if (games[i] && !strcmp(games[i]->real_path, gm->real_path)) dup++;
    char base[1024];
    snprintf(base, sizeof base, "%s", rom);
    char *dot = strrchr(base, '.');
    if (dot && !strchr(dot, '/')) *dot = 0;
    if (dup) {
        size_t len = strlen(base);
        snprintf(base + len, sizeof base - len, "_%d", dup + 1);
    }
    snprintf(gm->sav_path, sizeof gm->sav_path, "%s.sav", base);
    snprintf(gm->state_path, sizeof gm->state_path, "%s.state", base);

    /* ROM 헤더의 게임 제목 (0xA0, 12글자) */
    for (int i = 0; i < 12 && 0xA0 + i < (int)gm->g.rom_size; i++) {
        char ch = (char)gm->g.rom[0xA0 + i];
        gm->name[i] = (ch >= 32 && ch < 127) ? ch : 0;
    }

    FILE *f = fopen(gm->sav_path, "rb");
    if (f) { size_t n = fread(gm->g.save, 1, sizeof gm->g.save, f); fclose(f); printf("[%d] 세이브 불러옴: %s (%zu바이트)\n", index + 1, gm->sav_path, n); }
    gba_reset(&gm->g);

    gm->go = SDL_CreateSemaphore(0);
    gm->done = SDL_CreateSemaphore(0);
    gm->thread = SDL_CreateThread(run_thread, "gba", gm);
    printf("[%d] %s  (%s)\n", index + 1, gm->name[0] ? gm->name : "?", rom);
    return gm;
}

/* ---- 상태 저장/불러오기: GBA 구조체를 통째로 (ROM 포인터만 제외) ------------- */
static void save_state(Game *gm) {
    GBA *g = &gm->g;
    uint8_t *rom = g->rom;
    g->rom = NULL;
    bool ok = write_file(gm->state_path, g, sizeof *g);
    g->rom = rom;
    printf(ok ? "상태 저장: %s\n" : "상태 저장 실패: %s\n", gm->state_path);
}

static void load_state(Game *gm) {
    static GBA tmp;
    FILE *f = fopen(gm->state_path, "rb");
    if (!f) { printf("저장된 상태가 없습니다: %s\n", gm->state_path); return; }
    size_t n = fread(&tmp, 1, sizeof tmp, f);
    fclose(f);
    if (n != sizeof tmp) { printf("상태 파일이 이 버전과 맞지 않습니다: %s\n", gm->state_path); return; }
    tmp.rom = gm->g.rom;
    tmp.rom_size = gm->g.rom_size;
    gm->g = tmp;
    printf("상태 불러오기: %s\n", gm->state_path);
}

/* ---- 화면 배치 ------------------------------------------------------------ */
static int cols, rows, logical_w, logical_h;

/* 창 전체(모든 게임 화면)를 PNG 로 저장 */
static void save_window_shot(SDL_Renderer *ren, const char *path) {
    int w, h;
    SDL_GetRendererOutputSize(ren, &w, &h);
    uint32_t *px = malloc((size_t)w * h * 4);
    if (!px) return;
    if (SDL_RenderReadPixels(ren, NULL, SDL_PIXELFORMAT_RGB888, px, w * 4) == 0 && png_write_rgb(path, px, w, h))
        printf("창 스크린샷: %s\n", path);
    free(px);
}

static void layout(void) {
    cols = 1;
    while (cols * cols < ngames) cols++;
    rows = (ngames + cols - 1) / cols;
    logical_w = cols * (SCREEN_W + GAP) + GAP;
    logical_h = rows * (SCREEN_H + GAP) + GAP;
}

static SDL_Rect cell_rect(int i) {
    SDL_Rect r = {GAP + (i % cols) * (SCREEN_W + GAP), GAP + (i / cols) * (SCREEN_H + GAP), SCREEN_W, SCREEN_H};
    return r;
}

static void update_title(SDL_Window *win, int focus, bool broadcast, bool all_paused) {
    char t[160];
    snprintf(t, sizeof t, "나만의 GBA - 게임 %d개 | 조작: %d번 %s%s | 동시입력 %s%s", ngames, focus + 1,
             games[focus]->name, games[focus]->paused ? "(정지)" : "", broadcast ? "켬" : "끔",
             all_paused ? " | 전체 정지" : "");
    SDL_SetWindowTitle(win, t);
}

int main(int argc, char **argv) {
    const char *bios = NULL;
    int scale = 0;
    long max_frames = -1;
    const char *exit_shot = NULL;
    char *roms[MAX_GAMES];
    int nroms = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--bios") && i + 1 < argc) bios = argv[++i];
        else if (!strcmp(argv[i], "--scale") && i + 1 < argc) scale = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--frames") && i + 1 < argc) max_frames = atol(argv[++i]);
        else if (!strcmp(argv[i], "--window-shot") && i + 1 < argc) exit_shot = argv[++i]; /* 종료 직전 창 전체 저장 (테스트용) */
        else if (argv[i][0] != '-') collect_roms(argv[i], roms, &nroms);
    }
    if (!nroms) {
        fprintf(stderr, "사용법: gbaemu-sdl 게임1.gba [게임2.gba ...] [폴더] [--bios FILE] [--scale N]\n");
        return 2;
    }

    for (int i = 0; i < nroms; i++) {
        Game *gm = open_game(roms[i], bios, ngames);
        if (gm) games[ngames++] = gm;
    }
    if (!ngames) return 1;
    layout();

    if (SDL_Init(SDL_INIT_VIDEO) != 0) { fprintf(stderr, "SDL 초기화 실패: %s\n", SDL_GetError()); return 1; }
    if (scale < 1) { /* 기본: 대략 1600x900 안에 들어가는 가장 큰 배율 (최대 3배) */
        scale = 3;
        while (scale > 1 && (logical_w * scale > 1600 || logical_h * scale > 900)) scale--;
    }
    SDL_Window *win = SDL_CreateWindow("나만의 GBA", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                       logical_w * scale, logical_h * scale, SDL_WINDOW_RESIZABLE);
    SDL_Renderer *ren = win ? SDL_CreateRenderer(win, -1, 0) : NULL;
    if (!ren) { fprintf(stderr, "창 생성 실패: %s\n", SDL_GetError()); return 1; }
    SDL_RenderSetLogicalSize(ren, logical_w, logical_h);
    for (int i = 0; i < ngames; i++)
        games[i]->tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, SCREEN_W, SCREEN_H);

    bool running = true, fast = false, broadcast = false, all_paused = false, fullscreen = false;
    bool held[10] = {false};
    int focus = 0, shot_no = 0;
    uint64_t freq = SDL_GetPerformanceFrequency(), next = SDL_GetPerformanceCounter();
    uint64_t frame_ticks = (uint64_t)(freq / FRAME_RATE);
    update_title(win, focus, broadcast, all_paused);

    while (running) {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT) running = false;
            if (e.type == SDL_MOUSEBUTTONDOWN) { /* 클릭한 화면으로 조작 대상 변경 */
                for (int i = 0; i < ngames; i++) {
                    SDL_Rect r = cell_rect(i);
                    SDL_Point p = {e.button.x, e.button.y};
                    if (SDL_PointInRect(&p, &r)) { focus = i; update_title(win, focus, broadcast, all_paused); }
                }
            }
            if (e.type != SDL_KEYDOWN && e.type != SDL_KEYUP) continue;
            bool down = e.type == SDL_KEYDOWN;
            SDL_Keycode k = e.key.keysym.sym;
            for (size_t i = 0; i < sizeof key_map / sizeof key_map[0]; i++)
                if (key_map[i].sdl == k) held[key_map[i].gba] = down;
            if (k == SDLK_TAB) fast = down;
            if (!down || e.key.repeat) continue;
            Game *fg = games[focus];
            if (k >= SDLK_1 && k <= SDLK_9 && k - SDLK_1 < ngames) focus = k - SDLK_1;
            switch (k) {
            case SDLK_ESCAPE: running = false; break;
            case SDLK_F2: broadcast = !broadcast; break;
            case SDLK_F3: all_paused = !all_paused; break;
            case SDLK_p: fg->paused = !fg->paused; break;
            case SDLK_F5: save_state(fg); break;
            case SDLK_F8: load_state(fg); break;
            case SDLK_F11:
                fullscreen = !fullscreen;
                SDL_SetWindowFullscreen(win, fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                break;
            case SDLK_F10: {
                char path[64];
                snprintf(path, sizeof path, "screenshot_all_%03d.png", shot_no++);
                save_window_shot(ren, path);
                break;
            }
            case SDLK_F12: {
                char path[64];
                snprintf(path, sizeof path, "screenshot_%d_%03d.png", focus + 1, shot_no++);
                if (png_write_rgb(path, fg->g.framebuffer, SCREEN_W, SCREEN_H)) printf("스크린샷: %s\n", path);
                break;
            }
            default: break;
            }
            update_title(win, focus, broadcast, all_paused);
        }

        /* 키 입력 나눠주기: 선택한 게임만, 또는 동시 입력이면 전부 */
        for (int i = 0; i < ngames; i++)
            for (int k = 0; k < 10; k++)
                gba_set_key(&games[i]->g, k, held[k] && (broadcast || i == focus));

        /* 모든 게임을 각자 스레드에서 한 프레임(빨리감기면 여러 프레임)씩 진행 */
        int n = fast ? FAST_FORWARD_FRAMES : 1;
        for (int i = 0; i < ngames; i++) {
            games[i]->frames_to_run = (all_paused || games[i]->paused) ? 0 : n;
            SDL_SemPost(games[i]->go);
        }
        for (int i = 0; i < ngames; i++) SDL_SemWait(games[i]->done);

        SDL_SetRenderDrawColor(ren, 24, 24, 24, 255);
        SDL_RenderClear(ren);
        for (int i = 0; i < ngames; i++) {
            SDL_Rect r = cell_rect(i);
            if (i == focus) { /* 선택한 게임은 노란 테두리 */
                SDL_Rect b = {r.x - 2, r.y - 2, r.w + 4, r.h + 4};
                SDL_SetRenderDrawColor(ren, 255, 210, 0, 255);
                SDL_RenderFillRect(ren, &b);
            }
            SDL_UpdateTexture(games[i]->tex, NULL, games[i]->g.framebuffer, SCREEN_W * 4);
            SDL_RenderCopy(ren, games[i]->tex, NULL, &r);
            if (all_paused || games[i]->paused) { /* 정지한 화면은 어둡게 */
                SDL_SetRenderDrawBlendMode(ren, SDL_BLENDMODE_BLEND);
                SDL_SetRenderDrawColor(ren, 0, 0, 0, 120);
                SDL_RenderFillRect(ren, &r);
            }
        }
        if (max_frames >= 0 && (long)games[0]->g.frame >= max_frames) {
            running = false;
            if (exit_shot) save_window_shot(ren, exit_shot);
        }
        SDL_RenderPresent(ren);

        /* 실제 속도(약 59.73fps)에 맞춰 대기 */
        next += frame_ticks;
        uint64_t now = SDL_GetPerformanceCounter();
        if (now < next) SDL_Delay((uint32_t)((next - now) * 1000 / freq));
        else next = now;
    }

    for (int i = 0; i < ngames; i++) {
        Game *gm = games[i];
        gm->quit = true;
        SDL_SemPost(gm->go);
        SDL_WaitThread(gm->thread, NULL);
        if (gba_save_size(&gm->g) && write_file(gm->sav_path, gm->g.save, (size_t)gba_save_size(&gm->g)))
            printf("[%d] 세이브 저장: %s\n", i + 1, gm->sav_path);
        SDL_DestroyTexture(gm->tex);
        free(gm->g.rom);
        free(gm);
    }
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
