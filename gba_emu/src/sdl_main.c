/* 창이 있는 실행기 (SDL2). 여러 ROM 을 한 창에 바둑판처럼 띄워 동시에 돌린다. 방송(OBS) 용 옵션 포함.
 *
 *   gbaemu-sdl 게임1.gba [게임2.gba ...] [폴더] [옵션]
 *     --stream            방송 모드: 1920x1080, 정수 배율, 커서 자동 숨김 (아래 옵션으로 덮어쓸 수 있음)
 *     --size WxH          창 크기 (예: 1280x720)
 *     --borderless        테두리 없는 창 (OBS 창 캡처용)
 *     --bg RRGGBB         배경색 (예: 00FF00 = 크로마키용 초록)
 *     --gap N             화면 사이 간격 픽셀 (기본 8)
 *     --no-integer        방송 모드에서도 화면을 꽉 채우게 확대 (정수 배율이 아니라 픽셀이 약간 고르지 않을 수 있음)
 *     --no-border         선택 표시(노란 테두리) 끄기   (실행 중 F4 로도 전환)
 *     --pad-mode focus|each  focus: 모든 패드가 선택한 게임 조작 (기본)
 *                            each : 1번 패드 → 1번 게임, 2번 패드 → 2번 게임 ...
 *     --scale N           창 배율 (방송 모드가 아닐 때)
 *     --bios FILE         실제 BIOS 사용
 *     --ai                AI 연결 켜기: 1번 게임은 포트 8888, 2번은 8889 ... (pokemon_ai 가 접속)
 *     --ai-port N         AI 연결 시작 포트 (기본 8888). 바로 앞 번호(8887)는 방송 화면 프로그램이 쓴다 (screen.h)
 *     --old-screen        새 방송 화면 대신 예전 바둑판 화면으로 시작 (실행 중 V 로 전환)
 *
 * 키보드 (key_map 표를 고치면 바꿀 수 있다)
 *   방향키 = 십자키   Z = A   X = B   Enter = START   Backspace = SELECT   A = L   S = R
 *   마우스 클릭 / 숫자키 1~9 = 조작할 게임 선택    F2 = 동시 입력    F4 = 선택 테두리 표시
 *   Tab(누르고 있기) = 전체 빨리감기   P = 선택한 게임 일시정지   F3 = 전체 일시정지
 *   F5 / F8 = 상태 저장 / 불러오기   F12 = 선택 게임 스크린샷   F10 = 창 전체 스크린샷
 *   F9 = 선택한 게임을 처음부터 (리셋)
 *   M = 방송 음악 끄기/켜기, [ ] = 음악 작게/크게 (음악은 pokemon_ai 가 튼다. 게임 소리는 없음)
 *   F7 = 맨 위 비용 계기판 보이기/숨기기 (AI 비용 vs 후원, --no-meter 로 끄고 시작)
 *   F1 = 비용 계기판 글자 크기 바꾸기 (보통 -> 크게 -> 아주 크게 -> 보통, --meter-size 0~2 로 시작 크기)
 *   V = 새 방송 화면 / 예전 바둑판 화면 전환   C = 새 화면에서 큰 화면을 고른 게임에 고정 / 자동
 *   F6 = AI 자막 줄 보이기/숨기기 (--ai 일 때 게임 아래에 AI 의 생각을 영문으로 표시, --no-captions 로 끄고 시작)
 *   - / + (=) = 배속 내리기/올리기 (1~8배, --speed N 으로 시작 배속 지정)
 * 이어하기: 종료할 때와 1분마다 게임마다 지금 상태를 "게임이름.resume.state" 에 자동 저장하고,
 *   다음에 같은 ROM 을 열면 그 장면부터 이어서 시작한다. 처음부터 하려면 --fresh 또는 F9.
 *   ROM 없이 실행하면 지난번에 띄워 둔 게임 목록(exe 옆 gbaemu_session.txt)을 다시 연다. 빈 창은 --empty.
 *   F11 = 전체 화면   Esc = 종료
 * 게임패드: 십자키/왼쪽 스틱, A/B, L/R 숄더, START, BACK(=SELECT). pad_map 표에서 바꿀 수 있다.
 *   창이 포커스를 잃어도(OBS 를 만지는 중에도) 패드 입력은 계속 들어간다. 키보드는 창이 포커스일 때만.
 * 세이브(.sav)는 바뀌었으면 30초마다, 그리고 종료할 때 자동 저장한다.
 */
#define _DEFAULT_SOURCE /* realpath */
#include "ai_link.h"
#include "font7x13.h"
#include "machine.h"
#include "screen.h"
#include "sound.h"

#include <SDL.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <dirent.h>
#endif
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>


static const struct { SDL_Keycode sdl; int gba; } key_map[] = {
    {SDLK_z, KEY_A},          {SDLK_x, KEY_B},
    {SDLK_RETURN, KEY_START}, {SDLK_BACKSPACE, KEY_SELECT},
    {SDLK_RIGHT, KEY_RIGHT},  {SDLK_LEFT, KEY_LEFT},
    {SDLK_UP, KEY_UP},        {SDLK_DOWN, KEY_DOWN},
    {SDLK_a, KEY_L},          {SDLK_s, KEY_R},
    {SDLK_d, KEY_X},          {SDLK_f, KEY_Y},         /* DS 만 */
};

static const struct { SDL_GameControllerButton btn; int gba; } pad_map[] = {
    {SDL_CONTROLLER_BUTTON_A, KEY_A},           {SDL_CONTROLLER_BUTTON_B, KEY_B},
    {SDL_CONTROLLER_BUTTON_START, KEY_START},   {SDL_CONTROLLER_BUTTON_BACK, KEY_SELECT},
    {SDL_CONTROLLER_BUTTON_DPAD_RIGHT, KEY_RIGHT}, {SDL_CONTROLLER_BUTTON_DPAD_LEFT, KEY_LEFT},
    {SDL_CONTROLLER_BUTTON_DPAD_UP, KEY_UP},    {SDL_CONTROLLER_BUTTON_DPAD_DOWN, KEY_DOWN},
    {SDL_CONTROLLER_BUTTON_LEFTSHOULDER, KEY_L}, {SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, KEY_R},
    {SDL_CONTROLLER_BUTTON_X, KEY_X},           {SDL_CONTROLLER_BUTTON_Y, KEY_Y},
};
#define STICK_DEADZONE 16000

#define MAX_GAMES 16
#define MAX_PADS 16
#define FAST_FORWARD_FRAMES 4 /* 빨리감기 배속 */
#define FRAME_RATE 59.7275    /* GBA 실제 주사율 */
#define AUTOSAVE_SECONDS 30
#define RESUME_SECONDS 60     /* 이어하기 상태 자동 저장 간격 */
#define CURSOR_HIDE_MS 2000
#define CAPTION_BAND 44       /* 자막 줄 높이 (GBA 화면 픽셀 단위, 게임 화면 160 기준) */
#define MAX_SPEED 8
#define FOCUS_FRAME_MS 3000   /* 새 방송 화면: 게임을 고르면 이만큼만 노란 테두리를 보여 준다 */

typedef struct {
    GBA g;
    char rom_path[1024], real_path[4096], base_path[1024], sav_path[1100], state_path[1100], resume_path[1100], name[16];
    uint32_t saved_size;
    uint8_t *saved_copy; /* 마지막으로 파일에 쓴 세이브 (바뀐 경우에만 다시 쓰기 위해) */
    bool paused;
    int frames_to_run;
    bool quit;
    SDL_Thread *thread;
    SDL_sem *go, *done;
    SDL_Texture *tex;
    AiCaption cap;               /* AI 자막 */
    SDL_Texture *band_tex;       /* 자막 그림 (바뀔 때만 다시 그림) */
    SDL_Rect band_rect;
    int band_w, band_h;
    uint32_t band_key;           /* 마지막으로 그린 상태 */
    SDL_Rect rect;               /* 창 안에서 이 게임 화면의 위치 */
    uint16_t human_keys;         /* 사람(키보드/패드) 입력 */
    Touch human_touch;           /* 마우스로 누르고 있는 DS 아래 화면의 자리 */
    AiLink *ai;                  /* AI 연결 (--ai) */
    AiInput ai_in;               /* AI 가 지금 누르고 있는 키 */
    Clip *clip;                  /* 하이라이트용 최근 화면 (--ai 일 때만) */
} Game;

static Game *games[MAX_GAMES];
static int ngames = 0;
static bool g_fresh = false; /* --fresh: 이어하기 상태를 무시하고 처음부터 */
static volatile bool g_quit_requested = false; /* 콘솔 창 닫기 등 외부 종료 요청 */
static volatile bool g_shutdown_done = false;

/* 절대 경로 (UTF-8). 실패하면 받은 그대로 */
static void full_path(const char *in, char *out, size_t n) {
#ifdef _WIN32
    wchar_t win[4096], wout[4096];
    if (MultiByteToWideChar(CP_UTF8, 0, in, -1, win, 4096) && GetFullPathNameW(win, 4096, wout, NULL) &&
        WideCharToMultiByte(CP_UTF8, 0, wout, -1, out, (int)n, NULL, NULL))
        return;
#else
    char tmp[PATH_MAX];
    if (realpath(in, tmp)) { snprintf(out, n, "%s", tmp); return; }
#endif
    snprintf(out, n, "%s", in);
}

#ifdef _WIN32
/* 검은 콘솔 창의 X 를 눌러도 바로 죽지 않고 저장을 마친 뒤 끝나게 한다 (윈도우는 약 5초를 준다) */
static BOOL WINAPI console_close(DWORD type) {
    if (type == CTRL_CLOSE_EVENT || type == CTRL_C_EVENT || type == CTRL_BREAK_EVENT ||
        type == CTRL_LOGOFF_EVENT || type == CTRL_SHUTDOWN_EVENT) {
        g_quit_requested = true;
        for (int i = 0; i < 45 && !g_shutdown_done; i++) Sleep(100);
        return TRUE;
    }
    return FALSE;
}
#endif

/* 띄워 둔 게임 목록: exe 옆 gbaemu_session.txt (한 줄에 ROM 경로 하나) */
static void session_path(char *out, size_t n) {
    char *base = SDL_GetBasePath();
    snprintf(out, n, "%sgbaemu_session.txt", base ? base : "");
    if (base) SDL_free(base);
}

/* 이어하기 상태 저장 (게임 스레드가 쉬고 있을 때만 호출) */
static void save_resume(Game *gm) {
    if (!machine_save_state_file(&gm->g, gm->resume_path))
        fprintf(stderr, "이어하기 상태 저장 실패: %s\n", gm->resume_path);
}

/* ---- 파일 도우미 ---------------------------------------------------------- */
static bool write_file(const char *path, const void *data, size_t n) {
    FILE *f = gba_fopen(path, "wb");
    if (!f) return false;
    bool ok = fwrite(data, 1, n, f) == n;
    fclose(f);
    return ok;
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
    char *found[256];
    int nf = 0;
#ifdef _WIN32
    wchar_t wpath[4096], pattern[4200];
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wpath, 4096);
    DWORD attr = GetFileAttributesW(wpath);
    if (attr == INVALID_FILE_ATTRIBUTES || !(attr & FILE_ATTRIBUTE_DIRECTORY)) {
        if (*n < MAX_GAMES) out[(*n)++] = copy_str(path);
        return;
    }
    _snwprintf(pattern, 4200, L"%ls\\*", wpath);
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            char name[1024];
            WideCharToMultiByte(CP_UTF8, 0, fd.cFileName, -1, name, sizeof name, NULL, NULL);
            if (!machine_rom_name(name) || nf >= 256) continue;
            size_t len = strlen(path) + strlen(name) + 2;
            found[nf] = malloc(len);
            snprintf(found[nf++], len, "%s\\%s", path, name);
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
#else
    DIR *d = opendir(path);
    if (!d) {
        if (*n < MAX_GAMES) out[(*n)++] = copy_str(path);
        return;
    }
    struct dirent *e;
    while ((e = readdir(d)) && nf < 256) {
        if (!machine_rom_name(e->d_name)) continue;
        size_t len = strlen(path) + strlen(e->d_name) + 2;
        found[nf] = malloc(len);
        snprintf(found[nf++], len, "%s/%s", path, e->d_name);
    }
    closedir(d);
#endif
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
        for (int i = 0; i < gm->frames_to_run; i++) {
            /* 사람 입력 + AI 입력을 프레임마다 합쳐서 넣는다 (AI 의 '몇 프레임 누르기'가 정확하도록) */
            Touch touch;
            uint16_t keys = gm->human_keys | ai_input_frame(&gm->ai_in, &touch);
            if (touch.x < 0) touch = gm->human_touch;
            machine_run_frame(&gm->g, keys, touch);
        }
        SDL_SemPost(gm->done);
    }
    return 0;
}

static Game *open_game(const char *rom, const char *bios, int index) {
    Game *gm = calloc(1, sizeof *gm);
    if (!gm) return NULL;
    gm->human_touch = (Touch){-1, -1};
    snprintf(gm->rom_path, sizeof gm->rom_path, "%s", rom);
    full_path(rom, gm->real_path, sizeof gm->real_path);

    /* 세이브 파일 이름: 같은 ROM 이 앞에 이미 있으면 _2, _3 ... 을 붙인다 */
    int dup = 0;
    for (int i = 0; i < index; i++)
        if (games[i] && !strcmp(games[i]->real_path, gm->real_path)) dup++;
    char base[1024];
    snprintf(base, sizeof base, "%s", rom);
    char *dot = strrchr(base, '.');
    if (dot && !strchr(dot, '/') && !strchr(dot, '\\')) *dot = 0;
    if (dup) {
        size_t len = strlen(base);
        snprintf(base + len, sizeof base - len, "_%d", dup + 1);
    }
    snprintf(gm->base_path, sizeof gm->base_path, "%s", base);
    snprintf(gm->sav_path, sizeof gm->sav_path, "%s.sav", base);
    snprintf(gm->state_path, sizeof gm->state_path, "%s.state", base);
    snprintf(gm->resume_path, sizeof gm->resume_path, "%s.resume.state", base);

    if (!machine_open(&gm->g, rom, bios, gm->sav_path)) { fprintf(stderr, "ROM 을 열 수 없습니다: %s\n", rom); free(gm); return NULL; }
    machine_title(&gm->g, gm->name); /* ROM 헤더의 게임 제목 */
    uint32_t save_size;
    const uint8_t *save = machine_save_data(&gm->g, &save_size);
    gm->saved_copy = calloc(1, save_size ? save_size : 1);
    if (!gm->saved_copy) { machine_close(&gm->g); free(gm); return NULL; }
    if (save_size) memcpy(gm->saved_copy, save, save_size);
    gm->saved_size = save_size;
    if (!g_fresh && machine_load_state_file(&gm->g, gm->resume_path))
        printf("[%d] 이어하기: 지난번 종료한 장면부터 시작합니다 (%s)\n", index + 1, gm->resume_path);

    gm->go = SDL_CreateSemaphore(0);
    gm->done = SDL_CreateSemaphore(0);
    gm->thread = SDL_CreateThread(run_thread, "gba", gm);
    printf("[%d] %s  (%s)\n", index + 1, gm->name[0] ? gm->name : "?", rom);
    return gm;
}

/* 세이브가 바뀌었으면 파일에 쓴다 (게임 스레드가 멈춰 있을 때만 호출) */
static void flush_save(Game *gm, int index) {
    uint32_t n;
    const uint8_t *save = machine_save_data(&gm->g, &n);
    if (!n || (n == gm->saved_size && !memcmp(gm->saved_copy, save, n))) return;
    if (n != gm->saved_size) { /* 상태를 불러와 세이브 크기가 달라졌다 */
        uint8_t *d = realloc(gm->saved_copy, n);
        if (!d) return;
        gm->saved_copy = d;
        gm->saved_size = n;
    }
    if (write_file(gm->sav_path, save, n)) {
        memcpy(gm->saved_copy, save, n);
        printf("[%d] 세이브 저장: %s\n", index + 1, gm->sav_path);
    }
}

/* ---- 게임 추가: 시작 인자 또는 창에 끌어다 놓은 파일 ------------------------- */
static SDL_Renderer *g_ren;
static int g_ai_port;
static const char *g_bios;

static SDL_Texture *game_texture(const Game *gm) {
    int w, h;
    machine_screen(&gm->g, &w, &h);
    return SDL_CreateTexture(g_ren, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, w, h);
}

static void add_game(const char *rom) {
    if (!machine_rom_name(rom)) { /* 같이 끌어다 놓은 .sav / .state 같은 파일은 무시 */
        printf("ROM 파일이 아니라서 건너뜁니다: %s\n", rom);
        return;
    }
    if (ngames >= MAX_GAMES) { printf("게임은 최대 %d개까지입니다\n", MAX_GAMES); return; }
    Game *gm = open_game(rom, g_bios, ngames);
    if (!gm) return;
    if (g_ren) gm->tex = game_texture(gm);
    if (g_ai_port) {
        gm->ai = ai_link_open(g_ai_port + ngames);
        int w, h;
        machine_screen(&gm->g, &w, &h);
        gm->clip = clip_new(w, h);
        if (gm->ai) printf("[%d] AI 연결 대기: 127.0.0.1:%d\n", ngames + 1, g_ai_port + ngames);
        else fprintf(stderr, "[%d] 포트 %d 를 열 수 없습니다 (이미 사용 중?)\n", ngames + 1, g_ai_port + ngames);
    }
    games[ngames++] = gm;
}

static void save_session(void) {
    char path[4200];
    session_path(path, sizeof path);
    FILE *f = gba_fopen(path, "wb");
    if (!f) return;
    for (int i = 0; i < ngames; i++) fprintf(f, "%s\n", games[i]->real_path);
    fclose(f);
}

static int load_session(char **out) {
    char path[4200], line[4200];
    session_path(path, sizeof path);
    FILE *f = gba_fopen(path, "rb");
    if (!f) return 0;
    int n = 0;
    while (n < MAX_GAMES && fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!line[0]) continue;
        FILE *t = gba_fopen(line, "rb"); /* 옮겼거나 지운 ROM 은 건너뛴다 */
        if (!t) { printf("지난번 ROM 을 찾을 수 없어 건너뜁니다: %s\n", line); continue; }
        fclose(t);
        out[n++] = copy_str(line);
    }
    fclose(f);
    return n;
}

/* ---- 상태 저장/불러오기 --------------------------------------------------- */
static void save_state(Game *gm) {
    bool ok = machine_save_state_file(&gm->g, gm->state_path);
    printf(ok ? "상태 저장: %s\n" : "상태 저장 실패: %s\n", gm->state_path);
}

static void load_state(Game *gm) {
    if (machine_load_state_file(&gm->g, gm->state_path)) printf("상태 불러오기: %s\n", gm->state_path);
    else printf("상태를 불러올 수 없습니다(없거나 버전이 다름): %s\n", gm->state_path);
}

/* ---- 화면 배치 ------------------------------------------------------------ */
/* 출력 크기(w,h)에 게임 화면들을 가장 크게 들어가도록 배치. integer 면 정수 배율만(픽셀이 선명) */
static void layout(int w, int h, int gap, bool integer, int band) {
    double best = -1;
    int best_c = 1;
    int sw = SCREEN_W, sh = SCREEN_H; /* 한 칸의 크기: 가장 큰 게임 화면에 맞춘다 (GBA 와 DS 를 섞어도) */
    for (int i = 0; i < ngames; i++) {
        int gw, gh;
        machine_screen(&games[i]->g, &gw, &gh);
        if (gw > sw) sw = gw;
        if (gh > sh) sh = gh;
    }
    for (int c = 1; c <= ngames; c++) {
        int r = (ngames + c - 1) / c;
        double s = (double)(w - gap * (c + 1)) / (sw * c);
        double sy = (double)(h - gap * (r + 1)) / ((sh + band) * r);
        if (sy < s) s = sy;
        if (integer && s >= 1) s = (int)s;
        if (s > best + 1e-9) { best = s; best_c = c; }
    }
    if (best <= 0) best = 0.1;
    int c = best_c, r = (ngames + c - 1) / c;
    int cw = (int)(sw * best), gh = (int)(sh * best), bh = (int)(band * best), ch = gh + bh;
    int total_w = c * cw + (c - 1) * gap, total_h = r * ch + (r - 1) * gap;
    int x0 = (w - total_w) / 2, y0 = (h - total_h) / 2;
    for (int i = 0; i < ngames; i++) {
        int row = i / c, col = i % c;
        int in_row = (row == r - 1) ? ngames - row * c : c; /* 마지막 줄은 가운데 정렬 */
        int xr = x0 + (c - in_row) * (cw + gap) / 2;
        games[i]->rect = (SDL_Rect){xr + col * (cw + gap), y0 + row * (ch + gap), cw, gh};
        games[i]->band_rect = (SDL_Rect){games[i]->rect.x, games[i]->rect.y + gh, cw, bh};
    }
}

/* ---- AI 자막 줄 ------------------------------------------------------------ */
static void put_text(uint32_t *px, int w, int h, int x, int y, int fs, const char *t, uint32_t color) {
    for (; *t; t++, x += FONT_W * fs) {
        unsigned char c = (unsigned char)*t;
        if (c < 32 || c > 126) c = '?';
        const uint8_t *rows = font7x13[c - 32];
        for (int ry = 0; ry < FONT_H; ry++)
            for (int rx = 0; rx < FONT_W; rx++) {
                if (!(rows[ry] & (0x80 >> rx))) continue;
                for (int dy = 0; dy < fs; dy++)
                    for (int dx = 0; dx < fs; dx++) {
                        int X = x + rx * fs + dx, Y = y + ry * fs + dy;
                        if (X >= 0 && Y >= 0 && X < w && Y < h) px[Y * w + X] = color;
                    }
            }
    }
}

/* 단어 단위로 줄바꿈. 줄이 모자라면 마지막 줄 끝을 ... 로 */
static int wrap_text(const char *t, int cols, char lines[][160], int max_lines) {
    int n = 0;
    if (cols > 159) cols = 159;
    while (*t && n < max_lines) {
        while (*t == ' ') t++;
        int len = (int)strlen(t);
        if (len <= cols) { snprintf(lines[n++], 160, "%s", t); break; }
        int cut = cols;
        while (cut > 0 && t[cut] != ' ') cut--;
        if (cut == 0) cut = cols;
        if (n == max_lines - 1) {
            snprintf(lines[n], 160, "%.*s...", cols > 3 ? cols - 3 : cols, t);
            return n + 1;
        }
        snprintf(lines[n++], 160, "%.*s", cut, t);
        t += cut;
    }
    return n;
}

static void draw_band(SDL_Renderer *ren, Game *gm, int index, bool connected) {
    int w = gm->band_rect.w, h = gm->band_rect.h;
    if (w < 8 || h < 8) return;
    uint32_t phase = gm->cap.thinking ? (SDL_GetTicks() / 400) % 4 : 0;
    uint32_t key = gm->cap.version * 16 + phase * 2 + (connected ? 1 : 0);
    if (!gm->band_tex || gm->band_w != w || gm->band_h != h) {
        if (gm->band_tex) SDL_DestroyTexture(gm->band_tex);
        gm->band_tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, w, h);
        gm->band_w = w;
        gm->band_h = h;
        gm->band_key = key + 1; /* 강제로 다시 그림 */
    }
    if (gm->band_key != key && gm->band_tex) {
        gm->band_key = key;
        uint32_t *px = malloc((size_t)w * h * 4);
        if (!px) return;
        for (int i = 0; i < w * h; i++) px[i] = 0xFF14141C;
        int fs = w / 360 > 1 ? w / 360 : 1;
        int lh = FONT_H * fs + fs, cols = (w - 8 * fs) / (FONT_W * fs);
        int nlines = h / lh;
        int x = 4 * fs, y = (h - nlines * lh) / 2 + fs;
        char head[160];
        if (!connected) {
            snprintf(head, sizeof head, "#%d  AI not connected", index + 1);
            put_text(px, w, h, x, y, fs, head, 0xFF8A8A8A);
        } else {
            snprintf(head, sizeof head, "#%d  %s", index + 1, gm->cap.who[0] ? gm->cap.who : "AI");
            put_text(px, w, h, x, y, fs, head, 0xFF66DDFF);
            if (gm->cap.thinking) {
                static const char *dots[] = {"Thinking", "Thinking.", "Thinking..", "Thinking..."};
                int hx = x + ((int)strlen(head) + 2) * FONT_W * fs;
                put_text(px, w, h, hx, y, fs, dots[phase], 0xFFFFD24A);
            }
            int body = nlines - 2;
            if (body > 0 && gm->cap.thought[0]) {
                char lines[8][160];
                int n = wrap_text(gm->cap.thought, cols, lines, body > 8 ? 8 : body);
                for (int i = 0; i < n; i++) put_text(px, w, h, x, y + (i + 1) * lh, fs, lines[i], 0xFFEEEEEE);
            }
            if (nlines >= 2 && gm->cap.action[0]) {
                char act[160];
                snprintf(act, sizeof act, "> %.*s", cols > 2 ? cols - 2 : cols, gm->cap.action);
                put_text(px, w, h, x, y + (nlines - 1) * lh, fs, act, 0xFF7CFC9A);
            }
        }
        SDL_UpdateTexture(gm->band_tex, NULL, px, w * 4);
        free(px);
    }
    if (gm->band_tex) SDL_RenderCopy(ren, gm->band_tex, NULL, &gm->band_rect);
}

/* ---- 맨 위 비용 계기판 ------------------------------------------------------- */
static SDL_Texture *meter_tex;
static int meter_w, meter_h;
static uint32_t meter_key;

/* 사용자 요청: 계기판이 너무 작다 -> 기본을 한 단계 키우고 F1 로 더 키울 수 있게 */
static int meter_boost = 1;

static int meter_scale(int out_w) {
    int fs = out_w / 960 > 1 ? out_w / 960 : 1;
    return fs + meter_boost;
}

static int meter_height(int out_w) {
    int fs = meter_scale(out_w);
    return (FONT_H * fs + 3 * fs) * 2 + 4 * fs;
}

static void fill_rect(uint32_t *px, int w, int h, int x, int y, int rw, int rh, uint32_t c) {
    for (int yy = y; yy < y + rh && yy < h; yy++)
        for (int xx = x; xx < x + rw && xx < w; xx++)
            if (xx >= 0 && yy >= 0) px[yy * w + xx] = c;
}

static void draw_meter(SDL_Renderer *ren, int w, int h) {
    AiMeter *m = ai_meter();
    if (!meter_tex || meter_w != w || meter_h != h) {
        if (meter_tex) SDL_DestroyTexture(meter_tex);
        meter_tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, w, h);
        meter_w = w;
        meter_h = h;
        meter_key = m->version + 1;
    }
    if (meter_key != m->version && meter_tex) {
        meter_key = m->version;
        uint32_t *px = malloc((size_t)w * h * 4);
        if (!px) return;
        for (int i = 0; i < w * h; i++) px[i] = 0xFF0E1018;
        int fs = meter_scale(w);
        int lh = FONT_H * fs + 3 * fs, x = 8 * fs, y1 = 2 * fs, y2 = y1 + lh + 2 * fs;
        char a[96], b[96], c[96];
        snprintf(a, sizeof a, "AI COST today $%.2f", m->cost_today);
        snprintf(b, sizeof b, "FUNDED today $%.2f", m->fund_today);
        snprintf(c, sizeof c, "(month: cost $%.2f / funded $%.2f)", m->cost_month, m->fund_month);
        put_text(px, w, h, x, y1, fs, a, 0xFFFF8A65);
        int bx = x + ((int)strlen(a) + 3) * FONT_W * fs;
        put_text(px, w, h, bx, y1, fs, b, 0xFF7CFC9A);
        int cx = bx + ((int)strlen(b) + 3) * FONT_W * fs;
        put_text(px, w, h, cx, y1, fs, c, 0xFF9AA0AA);
        if (m->last[0]) {
            char d[96];
            snprintf(d, sizeof d, "Last supporter: %s", m->last);
            int dx = w - x - (int)strlen(d) * FONT_W * fs;
            if (dx > cx + ((int)strlen(c) + 2) * FONT_W * fs) put_text(px, w, h, dx, y1, fs, d, 0xFFFFD24A);
        }
        /* 오늘 비용 중 후원이 채운 비율 막대 */
        int bar_w = w / 5, bar_h = FONT_H * fs, bar_y = y2;
        double ratio = m->cost_today > 0 ? m->fund_today / m->cost_today : (m->fund_today > 0 ? 1.0 : 0.0);
        if (ratio > 1) ratio = 1;
        fill_rect(px, w, h, x, bar_y, bar_w, bar_h, 0xFF2A2E3A);
        fill_rect(px, w, h, x, bar_y, (int)(bar_w * ratio), bar_h, ratio >= 1 ? 0xFF4CD964 : 0xFFFFB347);
        char pct[64];
        int pv = m->cost_today > 0 ? (int)(100.0 * m->fund_today / m->cost_today + 0.5) : (m->fund_today > 0 ? 100 : 0);
        snprintf(pct, sizeof pct, "%d%% of today's AI bill covered", pv);
        put_text(px, w, h, x + bar_w + 8 * fs, y2, fs, pct, ratio >= 1 ? 0xFF4CD964 : 0xFFFFFFFF);
        int mx = x + bar_w + 8 * fs + ((int)strlen(pct) + 3) * FONT_W * fs;
        const char *msg = m->message[0] ? m->message : "Support keeps the AIs playing!";
        int room = (w - mx - x) / (FONT_W * fs); /* 화면 폭에 맞게 자르기 */
        if (room > 3) {
            char cut[200];
            if ((int)strlen(msg) > room) snprintf(cut, sizeof cut, "%.*s...", room - 3, msg);
            else snprintf(cut, sizeof cut, "%s", msg);
            put_text(px, w, h, mx, y2, fs, cut, 0xFFEEEEEE);
        }
        SDL_UpdateTexture(meter_tex, NULL, px, w * 4);
        free(px);
    }
    SDL_Rect r = {0, 0, w, h};
    if (meter_tex) SDL_RenderCopy(ren, meter_tex, NULL, &r);
}

static void save_window_shot(SDL_Renderer *ren, const char *path) {
    int w, h;
    SDL_GetRendererOutputSize(ren, &w, &h);
    uint32_t *px = malloc((size_t)w * h * 4);
    if (!px) return;
    if (SDL_RenderReadPixels(ren, NULL, SDL_PIXELFORMAT_RGB888, px, w * 4) == 0 && png_write_rgb(path, px, w, h))
        printf("창 스크린샷: %s\n", path);
    free(px);
}

static int g_speed = 1;

static void update_title(SDL_Window *win, int focus, bool broadcast, bool all_paused) {
    char t[200];
    if (ngames == 0) {
        SDL_SetWindowTitle(win, "나만의 GBA - 여기에 .gba 파일(또는 폴더)을 끌어다 놓으세요");
        return;
    }
    int ai = 0;
    for (int i = 0; i < ngames; i++) ai += ai_link_connected(games[i]->ai);
    char ai_txt[32] = "";
    if (games[0]->ai) snprintf(ai_txt, sizeof ai_txt, " | AI %d/%d 연결", ai, ngames);
    snprintf(t, sizeof t, "나만의 GBA - 게임 %d개 | %d배속 | 조작: %d번 %s%s | 동시입력 %s%s%s", ngames, g_speed, focus + 1,
             games[focus]->name, games[focus]->paused ? "(정지)" : "", broadcast ? "켬" : "끔",
             all_paused ? " | 전체 정지" : "", ai_txt);
    SDL_SetWindowTitle(win, t);
}

/* ---- 게임패드 ------------------------------------------------------------- */
static SDL_GameController *pads[MAX_PADS];

static void pad_added(int device) {
    SDL_JoystickID id = SDL_JoystickGetDeviceInstanceID(device);
    for (int i = 0; i < MAX_PADS; i++) /* 이미 열린 패드면 무시 */
        if (pads[i] && SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(pads[i])) == id) return;
    for (int i = 0; i < MAX_PADS; i++) {
        if (pads[i]) continue;
        pads[i] = SDL_GameControllerOpen(device);
        if (pads[i]) printf("게임패드 %d 연결: %s\n", i + 1, SDL_GameControllerName(pads[i]));
        return;
    }
}

static void pad_removed(SDL_JoystickID id) {
    for (int i = 0; i < MAX_PADS; i++) {
        if (pads[i] && SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(pads[i])) == id) {
            printf("게임패드 %d 연결 끊김\n", i + 1);
            SDL_GameControllerClose(pads[i]);
            pads[i] = NULL;
        }
    }
}

static void pad_state(SDL_GameController *p, bool keys[MACHINE_KEYS]) {
    for (size_t i = 0; i < sizeof pad_map / sizeof pad_map[0]; i++)
        if (SDL_GameControllerGetButton(p, pad_map[i].btn)) keys[pad_map[i].gba] = true;
    int x = SDL_GameControllerGetAxis(p, SDL_CONTROLLER_AXIS_LEFTX), y = SDL_GameControllerGetAxis(p, SDL_CONTROLLER_AXIS_LEFTY);
    if (x > STICK_DEADZONE) keys[KEY_RIGHT] = true;
    if (x < -STICK_DEADZONE) keys[KEY_LEFT] = true;
    if (y > STICK_DEADZONE) keys[KEY_DOWN] = true;
    if (y < -STICK_DEADZONE) keys[KEY_UP] = true;
}

static bool parse_hex_color(const char *s, SDL_Color *c) {
    if (s[0] == '#') s++;
    unsigned v;
    if (strlen(s) != 6 || sscanf(s, "%x", &v) != 1) return false;
    *c = (SDL_Color){(uint8_t)(v >> 16), (uint8_t)(v >> 8), (uint8_t)v, 255};
    return true;
}

int main(int argc, char **argv) {
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8); /* SDL2main 이 argv 는 이미 UTF-8 로 넘겨준다 */
#endif
    const char *bios = NULL, *exit_shot = NULL;
    int scale = 0, win_w = 0, win_h = 0, gap = 8, ai_port = 0;
    long max_frames = -1;
    bool start_empty = false, show_captions = true, show_meter = true;
    bool show_screen = true, camera_fixed = false, want_shot = false;
    bool stream = false, borderless = false, show_border = true, pad_each = false, integer = false, no_integer = false;
    SDL_Color bg = {24, 24, 24, 255};
    char *roms[MAX_GAMES];
    int nroms = 0;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        bool more = i + 1 < argc;
        if (!strcmp(a, "--bios") && more) bios = argv[++i];
        else if (!strcmp(a, "--scale") && more) scale = atoi(argv[++i]);
        else if (!strcmp(a, "--frames") && more) max_frames = atol(argv[++i]);
        else if (!strcmp(a, "--window-shot") && more) exit_shot = argv[++i]; /* 테스트용: 종료 직전 창 저장 */
        else if (!strcmp(a, "--stream")) stream = true;
        else if (!strcmp(a, "--fresh")) g_fresh = true;
        else if (!strcmp(a, "--empty")) start_empty = true;
        else if (!strcmp(a, "--no-captions")) show_captions = false;
        else if (!strcmp(a, "--no-meter")) show_meter = false;
        else if (!strcmp(a, "--old-screen")) show_screen = false;
        else if (!strcmp(a, "--meter-size") && i + 1 < argc) { meter_boost = atoi(argv[++i]); if (meter_boost < 0 || meter_boost > 2) meter_boost = 1; }
        else if (!strcmp(a, "--speed") && more) {
            g_speed = atoi(argv[++i]);
            if (g_speed < 1) g_speed = 1;
            if (g_speed > MAX_SPEED) g_speed = MAX_SPEED;
        }
        else if (!strcmp(a, "--ai")) { if (!ai_port) ai_port = 8888; }
        else if (!strcmp(a, "--ai-port") && more) ai_port = atoi(argv[++i]);
        else if (!strcmp(a, "--borderless")) borderless = true;
        else if (!strcmp(a, "--no-border")) show_border = false;
        else if (!strcmp(a, "--no-integer")) no_integer = true;
        else if (!strcmp(a, "--gap") && more) gap = atoi(argv[++i]);
        else if (!strcmp(a, "--size") && more) {
            if (sscanf(argv[++i], "%dx%d", &win_w, &win_h) != 2) { fprintf(stderr, "--size 는 1920x1080 형식\n"); return 2; }
        } else if (!strcmp(a, "--bg") && more) {
            if (!parse_hex_color(argv[++i], &bg)) { fprintf(stderr, "--bg 는 RRGGBB 형식 (예: 00FF00)\n"); return 2; }
        } else if (!strcmp(a, "--pad-mode") && more) {
            pad_each = !strcmp(argv[++i], "each");
        } else if (a[0] != '-') collect_roms(a, roms, &nroms);
        else { fprintf(stderr, "알 수 없는 옵션: %s\n", a); return 2; }
    }
    if (!nroms && !start_empty && !g_fresh) {
        nroms = load_session(roms);
        if (nroms) printf("지난번에 띄워 둔 게임 %d개를 다시 엽니다. (빈 창으로 시작하려면 --empty)\n", nroms);
    }
    if (!nroms) {
        printf("ROM 을 지정하지 않았습니다. 창에 .gba 파일(또는 폴더)을 끌어다 놓으면 게임이 추가됩니다.\n"
               "명령줄 사용법: gbaemu-sdl 게임1.gba [게임2.gba ...] [폴더] [--stream] [--size WxH] [--borderless]\n"
               "             [--bg RRGGBB] [--gap N] [--no-border] [--pad-mode focus|each] [--scale N] [--bios FILE] [--ai]\n");
    }
    if (gap < 0) gap = 0;
    if (stream) {
        integer = !no_integer;
        if (!win_w) { win_w = 1920; win_h = 1080; }
    }

    g_bios = bios;
    g_ai_port = ai_port;
    for (int i = 0; i < nroms; i++) add_game(roms[i]);
#ifdef _WIN32
    SetConsoleCtrlHandler(console_close, TRUE);
#endif

    /* 방송 대비: 다른 창(OBS)을 눌러도 전체 화면이 최소화되지 않게, 패드는 백그라운드에서도 받게 */
    SDL_SetHint(SDL_HINT_VIDEO_MINIMIZE_ON_FOCUS_LOSS, "0");
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "0"); /* 픽셀 그대로(뭉개짐 없이) 확대 */
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER) != 0) {
        fprintf(stderr, "SDL 초기화 실패: %s\n", SDL_GetError());
        return 1;
    }

    if (!win_w) { /* 창 크기 자동: 배율 지정 또는 대략 1600x900 안 */
        int shown = ngames ? ngames : 1;
        int c = 1;
        while (c * c < shown) c++;
        int r = (shown + c - 1) / c;
        int lw = c * ((ngames && machine_is_ds(&games[0]->g) ? DS_W : SCREEN_W) + gap) + gap;
        int lh = r * ((ngames && machine_is_ds(&games[0]->g) ? DS_H : SCREEN_H) + gap) + gap;
        if (scale < 1) {
            scale = 3;
            while (scale > 1 && (lw * scale > 1600 || lh * scale > 900)) scale--;
        }
        win_w = lw * scale;
        win_h = lh * scale;
    }
    Uint32 flags = SDL_WINDOW_RESIZABLE | (borderless ? SDL_WINDOW_BORDERLESS : 0);
    SDL_Window *win = SDL_CreateWindow("나만의 GBA", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, win_w, win_h, flags);
    SDL_Renderer *ren = win ? SDL_CreateRenderer(win, -1, SDL_RENDERER_ACCELERATED) : NULL;
    if (!ren && win) ren = SDL_CreateRenderer(win, -1, 0);
    if (!ren) { fprintf(stderr, "창 생성 실패: %s\n", SDL_GetError()); return 1; }
    g_ren = ren;
    if (ai_port) {
        screen_attach(win, ren);
        if (!screen_listen(ai_port - 1)) fprintf(stderr, "방송 화면 포트 %d 를 열 수 없어 예전 화면을 씁니다\n", ai_port - 1);
    }
    char sound_path[4200];
    char *base = SDL_GetBasePath();
    snprintf(sound_path, sizeof sound_path, "%sgbaemu_sound.txt", base ? base : "");
    SDL_free(base);
    sound_settings(sound_path);
    SDL_EventState(SDL_DROPFILE, SDL_ENABLE);
    for (int i = 0; i < ngames; i++)
        games[i]->tex = game_texture(games[i]);
    for (int i = 0; i < SDL_NumJoysticks(); i++)
        if (SDL_IsGameController(i)) pad_added(i);

    bool running = true, fast = false, broadcast = false, all_paused = false, fullscreen = false;
    bool held[MACHINE_KEYS] = {false};
    int focus = 0, shot_no = 0;
    uint64_t freq = SDL_GetPerformanceFrequency(), next = SDL_GetPerformanceCounter();
    uint64_t frame_ticks = (uint64_t)(freq / FRAME_RATE), next_clip = next;
    uint32_t last_autosave = SDL_GetTicks(), last_mouse = SDL_GetTicks(), last_resume = SDL_GetTicks();
    uint32_t focus_at = SDL_GetTicks() - FOCUS_FRAME_MS;
    ScreenState ss = {0};
    update_title(win, focus, broadcast, all_paused);

    while (running) {
        if (g_quit_requested) running = false;
        int out_w, out_h, win_cw, win_ch;
        SDL_GetRendererOutputSize(ren, &out_w, &out_h);
        SDL_GetWindowSize(win, &win_cw, &win_ch);
        bool captions = ai_port && show_captions;
        int top = (ai_port && show_meter && ai_meter()->valid) ? meter_height(out_w) : 0;
        layout(out_w, out_h - top, gap, integer, captions ? CAPTION_BAND : 0);
        for (int i = 0; i < ngames; i++) { games[i]->rect.y += top; games[i]->band_rect.y += top; }

        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            if (screen_event(&e)) continue; /* 두 번째(세로 방송) 창 */
            if (e.type == SDL_QUIT || (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_CLOSE)) running = false;
            if (e.type == SDL_DROPFILE) { /* 창에 끌어다 놓은 ROM/폴더 추가 */
                char *dropped[MAX_GAMES];
                int nd = 0;
                collect_roms(e.drop.file, dropped, &nd);
                for (int i = 0; i < nd; i++) { add_game(dropped[i]); free(dropped[i]); }
                save_session();
                SDL_free(e.drop.file);
                update_title(win, focus, broadcast, all_paused);
            }
            if (e.type == SDL_CONTROLLERDEVICEADDED) pad_added(e.cdevice.which);
            if (e.type == SDL_CONTROLLERDEVICEREMOVED) pad_removed(e.cdevice.which);
            if (e.type == SDL_MOUSEMOTION) { last_mouse = SDL_GetTicks(); SDL_ShowCursor(SDL_ENABLE); }
            if (e.type == SDL_MOUSEBUTTONDOWN) { /* 클릭한 화면으로 조작 대상 변경 (HiDPI 좌표 보정) */
                SDL_Point p = {e.button.x * out_w / (win_cw ? win_cw : 1), e.button.y * out_h / (win_ch ? win_ch : 1)};
                int hit = -1;
                if (screen_ready(&ss)) hit = screen_game_at(p.x, p.y);
                else
                    for (int i = 0; i < ngames; i++)
                        if (SDL_PointInRect(&p, &games[i]->rect)) hit = i;
                if (hit >= 0 && hit < ngames) { focus = hit; focus_at = SDL_GetTicks(); update_title(win, focus, broadcast, all_paused); }
            }
            if (e.type != SDL_KEYDOWN && e.type != SDL_KEYUP) continue;
            bool down = e.type == SDL_KEYDOWN;
            SDL_Keycode k = e.key.keysym.sym;
            for (size_t i = 0; i < sizeof key_map / sizeof key_map[0]; i++)
                if (key_map[i].sdl == k) held[key_map[i].gba] = down;
            if (k == SDLK_TAB) fast = down;
            if (!down || e.key.repeat) continue;
            Game *fg = ngames ? games[focus] : NULL;
            if (k >= SDLK_1 && k <= SDLK_9 && k - SDLK_1 < ngames) { focus = k - SDLK_1; focus_at = SDL_GetTicks(); }
            switch (k) {
            case SDLK_ESCAPE: running = false; break;
            case SDLK_F2: broadcast = !broadcast; break;
            case SDLK_F3: all_paused = !all_paused; break;
            case SDLK_F4: show_border = !show_border; break;
            case SDLK_F6: show_captions = !show_captions; break;
            case SDLK_F7: show_meter = !show_meter; break;
            case SDLK_v: show_screen = !show_screen; printf("방송 화면: %s\n", show_screen ? "새 화면" : "예전 화면"); break;
            case SDLK_c: camera_fixed = !camera_fixed; focus_at = SDL_GetTicks(); printf("큰 화면: %s\n", camera_fixed ? "고른 게임에 고정" : "자동"); break;
            case SDLK_m: sound_mute(); break;
            case SDLK_t: sound_talk(); break;
            case SDLK_LEFTBRACKET: sound_louder(-10); break;
            case SDLK_RIGHTBRACKET: sound_louder(10); break;
            case SDLK_F1: meter_boost = (meter_boost + 1) % 3; meter_w = 0; break;
            case SDLK_EQUALS: case SDLK_PLUS: case SDLK_KP_PLUS:
                if (g_speed < MAX_SPEED) g_speed++;
                printf("배속: %d배\n", g_speed);
                break;
            case SDLK_MINUS: case SDLK_KP_MINUS:
                if (g_speed > 1) g_speed--;
                printf("배속: %d배\n", g_speed);
                break;
            case SDLK_p: if (fg) fg->paused = !fg->paused; break;
            case SDLK_F5: if (fg) save_state(fg); break;
            case SDLK_F8: if (fg) load_state(fg); break;
            case SDLK_F9: /* 처음부터: 게임 세이브(.sav)는 남기고 전원을 껐다 켠 것처럼 */
                if (fg) { machine_reset(&fg->g); fg->ai_in = (AiInput){0}; printf("%s 리셋 (처음부터)\n", fg->name); }
                break;
            case SDLK_F11:
                fullscreen = !fullscreen;
                SDL_SetWindowFullscreen(win, fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                break;
            case SDLK_F10: want_shot = true; break; /* 이번 장면을 다 그린 뒤 저장 */
            case SDLK_F12: {
                if (!fg) break;
                char path[64];
                snprintf(path, sizeof path, "screenshot_%d_%03d.png", focus + 1, shot_no++);
                int w, h;
                const uint32_t *fb = machine_screen(&fg->g, &w, &h);
                if (png_write_rgb(path, fb, w, h)) printf("스크린샷: %s\n", path);
                break;
            }
            default: break;
            }
            update_title(win, focus, broadcast, all_paused);
        }
        if (stream && SDL_GetTicks() - last_mouse > CURSOR_HIDE_MS) SDL_ShowCursor(SDL_DISABLE);

        /* 입력 나눠주기: 키보드 + 패드. focus 모드면 선택한 게임(동시입력이면 전부), each 모드면 패드 i → 게임 i */
        bool shared[MACHINE_KEYS];
        memcpy(shared, held, sizeof shared);
        if (!pad_each)
            for (int p = 0; p < MAX_PADS; p++)
                if (pads[p]) pad_state(pads[p], shared);
        for (int i = 0; i < ngames; i++) {
            bool keys[MACHINE_KEYS] = {false};
            if (broadcast || i == focus) memcpy(keys, shared, sizeof keys);
            if (pad_each && i < MAX_PADS && pads[i]) pad_state(pads[i], keys);
            uint16_t mask = 0;
            for (int k = 0; k < MACHINE_KEYS; k++) if (keys[k]) mask |= (uint16_t)(1u << k);
            games[i]->human_keys = mask;
            games[i]->human_touch = (Touch){-1, -1};
            int mx, my;
            SDL_Rect r = games[i]->rect;
            if (i == focus && machine_is_ds(&games[i]->g) && !screen_ready(&ss) && SDL_GetMouseFocus() == win &&
                (SDL_GetMouseState(&mx, &my) & SDL_BUTTON_LMASK) && r.w > 0 && r.h > 0) { /* 아래 화면을 마우스로 터치 */
                int x = (mx * out_w / (win_cw ? win_cw : 1) - r.x) * DS_W / r.w;
                int y = (my * out_h / (win_ch ? win_ch : 1) - r.y) * DS_H / r.h - DS_SCREEN_H;
                if (x >= 0 && x < DS_W && y >= 0 && y < DS_SCREEN_H) games[i]->human_touch = (Touch){x, y};
            }
        }

        /* 모든 게임을 각자 스레드에서 한 프레임(빨리감기면 여러 프레임)씩 진행 */
        int n = g_speed * (fast ? FAST_FORWARD_FRAMES : 1);
        for (int i = 0; i < ngames; i++) {
            games[i]->frames_to_run = (all_paused || games[i]->paused) ? 0 : n;
            SDL_SemPost(games[i]->go);
        }
        for (int i = 0; i < ngames; i++) SDL_SemWait(games[i]->done);

        /* AI 명령 처리 (게임 스레드가 쉬는 지금) */
        if (ai_port) {
            uint64_t t = SDL_GetPerformanceCounter();
            if (t >= next_clip) { /* 하이라이트용 화면: 실제 시간으로 초당 30장 */
                next_clip = (t - next_clip > freq ? t : next_clip) + freq / CLIP_FPS;
                for (int i = 0; i < ngames; i++)
                    if (!all_paused && !games[i]->paused) { int w, h; clip_add(games[i]->clip, machine_screen(&games[i]->g, &w, &h)); }
            }
            int before = 0, after = 0;
            for (int i = 0; i < ngames; i++) before += ai_link_connected(games[i]->ai);
            for (int i = 0; i < ngames; i++) ai_link_poll(games[i]->ai, &games[i]->g, &games[i]->ai_in, &games[i]->cap, games[i]->clip, games[i]->base_path);
            for (int i = 0; i < ngames; i++) after += ai_link_connected(games[i]->ai);
            if (before != after) update_title(win, focus, broadcast, all_paused);
            ss = (ScreenState){.ngames = ngames, .focus = focus, .focus_frame = SDL_GetTicks() - focus_at < FOCUS_FRAME_MS,
                               .fixed = camera_fixed, .show = show_screen, .meter = show_meter, .captions = show_captions,
                               .speed = g_speed};
            for (int i = 0; i < ngames; i++) {
                ss.gba[i] = &games[i]->g;
                ss.cap[i] = &games[i]->cap;
                ss.connected[i] = ai_link_connected(games[i]->ai);
                ss.paused[i] = all_paused || games[i]->paused;
            }
            screen_poll(&ss);
        }

        /* 장시간 방송 대비 자동 세이브 (게임 스레드가 쉬는 지금 안전하게) */
        if (SDL_GetTicks() - last_resume > RESUME_SECONDS * 1000) {
            for (int i = 0; i < ngames; i++) save_resume(games[i]);
            save_session();
            last_resume = SDL_GetTicks();
        }
        if (SDL_GetTicks() - last_autosave > AUTOSAVE_SECONDS * 1000) {
            for (int i = 0; i < ngames; i++) flush_save(games[i], i);
            last_autosave = SDL_GetTicks();
        }

        if (ai_port && screen_ready(&ss)) {
            screen_draw(&ss);
        } else {
            SDL_SetRenderDrawColor(ren, bg.r, bg.g, bg.b, 255);
            SDL_RenderClear(ren);
            if (top) draw_meter(ren, out_w, top);
            for (int i = 0; i < ngames; i++) {
                SDL_Rect r = games[i]->rect;
                if (show_border && i == focus && ngames > 1) { /* 선택한 게임은 노란 테두리 */
                    int t = gap >= 6 ? 3 : (gap > 0 ? gap / 2 : 0);
                    int bh = captions ? games[i]->band_rect.h : 0;
                    SDL_Rect b = {r.x - t, r.y - t, r.w + 2 * t, r.h + bh + 2 * t};
                    SDL_SetRenderDrawColor(ren, 255, 210, 0, 255);
                    SDL_RenderFillRect(ren, &b);
                }
                int gw, gh;
                const uint32_t *fb = machine_screen(&games[i]->g, &gw, &gh);
                SDL_UpdateTexture(games[i]->tex, NULL, fb, gw * 4);
                SDL_RenderCopy(ren, games[i]->tex, NULL, &r);
                if (captions) draw_band(ren, games[i], i, ai_link_connected(games[i]->ai));
                if (all_paused || games[i]->paused) { /* 정지한 화면은 어둡게 */
                    SDL_SetRenderDrawBlendMode(ren, SDL_BLENDMODE_BLEND);
                    SDL_SetRenderDrawColor(ren, 0, 0, 0, 120);
                    SDL_RenderFillRect(ren, &r);
                }
            }
        }
        if (max_frames >= 0 && ngames && (long)games[0]->g.frame >= max_frames) {
            running = false;
            if (exit_shot) save_window_shot(ren, exit_shot);
        }
        if (want_shot) {
            char path[64];
            snprintf(path, sizeof path, "screenshot_all_%03d.png", shot_no++);
            save_window_shot(ren, path);
            want_shot = false;
        }
        SDL_RenderPresent(ren);
        if (ai_port) screen_draw_others(&ss);

        /* 실제 속도(약 59.73fps)에 맞춰 대기 */
        next += frame_ticks;
        uint64_t now = SDL_GetPerformanceCounter();
        if (now < next) SDL_Delay((uint32_t)((next - now) * 1000 / freq));
        else next = now;
    }

    screen_shutdown();
    sound_shutdown();
    save_session();
    for (int i = 0; i < ngames; i++) {
        Game *gm = games[i];
        gm->quit = true;
        SDL_SemPost(gm->go);
        SDL_WaitThread(gm->thread, NULL);
        flush_save(gm, i);
        save_resume(gm);
        printf("[%d] 이어하기 저장: %s\n", i + 1, gm->resume_path);
        ai_link_close(gm->ai);
        clip_free(gm->clip);
        SDL_DestroyTexture(gm->tex);
        if (gm->band_tex) SDL_DestroyTexture(gm->band_tex);
        machine_close(&gm->g);
        free(gm->saved_copy);
        free(gm);
    }
    for (int i = 0; i < MAX_PADS; i++)
        if (pads[i]) SDL_GameControllerClose(pads[i]);
    g_shutdown_done = true;
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
