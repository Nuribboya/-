/* 방송 화면 합성기 (screen.h 참고) */
#include "net.h"

#include "feed.h"
#include "sound.h"
#include "screen.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SCREENS 2
#define MAX_IMAGES 96
#define MAX_SIDE 4096
#define LINE_MAX_LEN 2048

typedef struct { float x, y, w, h; } Box;
typedef struct { Box from, to; uint32_t t0; int ms; } Slide;
typedef struct { bool on; Slide at; int z; SDL_Rect src; } View;
typedef struct {
    bool used, dying;
    char id[24];
    Slide at;
    int z, tw, th;
    int a0, a1, fade_ms; /* 투명도 a0 -> a1 */
    uint32_t fade_t0;
    SDL_Texture *tex;
} Image;
typedef struct {
    SDL_Window *win;
    SDL_Renderer *ren;
    int w, h;
    SDL_Color bg;
    SDL_Texture *target, *game[SCREEN_MAX_GAMES];
    View views[SCREEN_MAX_GAMES];
    Image images[MAX_IMAGES];
    bool set; /* CANVAS 와 VIEW 를 한 번이라도 받았다 */
} Canvas;

static Canvas cv[SCREENS];
static sock_t server = BAD_SOCK, client = BAD_SOCK;
static char *buf;
static size_t len, cap_bytes;
static uint8_t *blob; /* IMAGE 뒤에 붙어 오는 바이트 */
static size_t blob_len, blob_need;
static char blob_cmd[LINE_MAX_LEN];
static uint32_t lost_at;
static bool had_client, greeted, broken; /* broken: 응답을 다 못 보내 줄이 어긋남 -> 끊고 새로 접속하게 한다 */
static unsigned epoch; /* 그래픽 장치가 초기화돼 그림이 사라질 때마다 +1 -> 파이썬이 다시 보낸다 */
static char shot_path[1024];
static int shot_screen = -1;

/* 방금 접속해서 무엇을 하러 왔는지 아직 모르는 손님. 첫 줄을 보고 감독(HELLO)이나 그림 받아 가는 페이지(GET /frames)로 보낸다 */
#define GUESTS 4
#define GUEST_WAIT 10000 /* ms */
typedef struct { bool on; sock_t s; uint32_t t0; size_t n; char text[4096]; } Guest;
static Guest guests[GUESTS];

/* ---- 응답 ----------------------------------------------------------------- */
static void reply(const char *msg) {
    if (client == BAD_SOCK || broken) return;
    if (!send_all(client, msg, strlen(msg)) || !send_all(client, "\n", 1)) broken = true;
}

/* ---- 움직임 --------------------------------------------------------------- */
static Box slide_now(const Slide *s, uint32_t now) {
    uint32_t dt = now - s->t0;
    if (s->ms <= 0 || dt >= (uint32_t)s->ms) return s->to;
    float k = (float)dt / (float)s->ms;
    k = k * k * (3 - 2 * k); /* 천천히 출발해서 천천히 멈춤 */
    Box a = s->from, b = s->to;
    return (Box){a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.w + (b.w - a.w) * k, a.h + (b.h - a.h) * k};
}

static bool same_box(Box a, Box b) { return a.x == b.x && a.y == b.y && a.w == b.w && a.h == b.h; }

static void slide_to(Slide *s, Box to, int ms, bool jump) {
    uint32_t now = SDL_GetTicks();
    s->from = jump ? to : slide_now(s, now);
    s->to = to;
    s->t0 = now;
    s->ms = jump ? 0 : ms;
}

static SDL_Rect to_rect(Box b) {
    int x = (int)(b.x + (b.x < 0 ? -0.5f : 0.5f)), y = (int)(b.y + (b.y < 0 ? -0.5f : 0.5f));
    return (SDL_Rect){x, y, (int)(b.w + 0.5f), (int)(b.h + 0.5f)};
}

static int alpha_now(const Image *im, uint32_t now) {
    uint32_t dt = now - im->fade_t0;
    if (im->fade_ms <= 0 || dt >= (uint32_t)im->fade_ms) return im->a1;
    return im->a0 + (int)((im->a1 - im->a0) * (float)dt / (float)im->fade_ms);
}

static void fade_to(Image *im, int a, int ms) {
    uint32_t now = SDL_GetTicks();
    im->a0 = alpha_now(im, now);
    im->a1 = a;
    im->fade_t0 = now;
    im->fade_ms = ms;
}

/* ---- 그림 ----------------------------------------------------------------- */
static void free_image(Image *im) {
    if (im->tex) SDL_DestroyTexture(im->tex);
    memset(im, 0, sizeof *im);
}

static Image *find_image(Canvas *c, const char *id) {
    for (int i = 0; i < MAX_IMAGES; i++)
        if (c->images[i].used && !strcmp(c->images[i].id, id)) return &c->images[i];
    return NULL;
}

static const char *put_image(Canvas *c, const char *id, Box at, int z, int ms, const uint8_t *px) {
    if (!c->ren) return "ERR no such screen";
    Image *im = find_image(c, id);
    bool fresh = !im;
    if (fresh) {
        for (int i = 0; i < MAX_IMAGES && !im; i++)
            if (!c->images[i].used) im = &c->images[i];
        if (!im) return "ERR too many images";
        memset(im, 0, sizeof *im);
        snprintf(im->id, sizeof im->id, "%s", id);
        im->used = true;
    }
    int w = (int)at.w, h = (int)at.h;
    if (!im->tex || im->tw != w || im->th != h) {
        if (im->tex) SDL_DestroyTexture(im->tex);
        im->tex = SDL_CreateTexture(c->ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STATIC, w, h);
        if (!im->tex) { free_image(im); return "ERR cannot create the image"; }
        SDL_SetTextureBlendMode(im->tex, SDL_BLENDMODE_BLEND);
        SDL_SetTextureScaleMode(im->tex, SDL_ScaleModeLinear);
        im->tw = w;
        im->th = h;
    }
    SDL_UpdateTexture(im->tex, NULL, px, w * 4);
    im->z = z;
    if (fresh || !same_box(at, im->at.to)) slide_to(&im->at, at, 0, true); /* 가던 자리로 온 새 그림이면 움직임을 잇는다 */
    if (fresh || im->dying) {
        if (fresh) im->a1 = 0;
        im->dying = false;
        fade_to(im, 255, ms);
    }
    return "OK";
}

/* ---- 명령 ----------------------------------------------------------------- */
static size_t json_text(char *out, size_t n, const char *s) { /* 자막은 ASCII 뿐이라 " 와 \ 만 바꾸면 된다 */
    size_t j = 0;
    for (; *s && j + 3 < n; s++) {
        if (*s == '"' || *s == '\\') out[j++] = '\\';
        out[j++] = (*s >= 32 && *s < 127) ? *s : ' ';
    }
    out[j] = 0;
    return j;
}

static void send_state(const ScreenState *st) {
    static char out[SCREEN_MAX_GAMES * 1300 + 512];
    size_t n = sizeof out, j = 0;
    int ww = 0, wh = 0;
    char sound[140];
    sound_state(sound, sizeof sound);
    if (cv[0].ren) SDL_GetRendererOutputSize(cv[0].ren, &ww, &wh);
    j += (size_t)snprintf(out + j, n - j,
                          "OK {\"epoch\":%u,\"focus\":%d,\"fixed\":%d,\"show\":%d,\"meter\":%d,\"captions\":%d,"
                          "\"speed\":%d,\"window\":[%d,%d],\"second\":%d,\"feeds\":%d,\"sound\":%s,\"games\":[",
                          epoch, st->focus + 1, st->fixed, st->show, st->meter, st->captions, st->speed, ww, wh,
                          cv[1].win != NULL, feed_count(), sound);
    for (int i = 0; i < st->ngames; i++) {
        char who[128], say[900], act[220];
        const AiCaption *c = st->cap[i];
        json_text(who, sizeof who, c->who);
        json_text(say, sizeof say, c->thought);
        json_text(act, sizeof act, c->action);
        j += (size_t)snprintf(out + j, n - j,
                              "%s{\"on\":%d,\"paused\":%d,\"think\":%d,\"v\":%u,\"who\":\"%s\",\"say\":\"%s\",\"act\":\"%s\"}",
                              i ? "," : "", st->connected[i], st->paused[i], c->thinking, (unsigned)c->version, who, say, act);
    }
    snprintf(out + j, n - j, "]}");
    reply(out);
}

static Canvas *canvas_of(int s) { return s >= 0 && s < SCREENS ? &cv[s] : NULL; }

static void close_canvas(Canvas *c) {
    for (int i = 0; i < MAX_IMAGES; i++) free_image(&c->images[i]);
    for (int i = 0; i < SCREEN_MAX_GAMES; i++)
        if (c->game[i]) SDL_DestroyTexture(c->game[i]);
    if (c->target) SDL_DestroyTexture(c->target);
    if (c != &cv[0]) { /* 본 창은 본 프로그램 것 */
        if (c->ren) SDL_DestroyRenderer(c->ren);
        if (c->win) SDL_DestroyWindow(c->win);
    }
    memset(c, 0, sizeof *c);
}

static const char *open_canvas(int s, int w, int h, const char *title) {
    if (s < 1 || s >= SCREENS || w < 64 || h < 64 || w > MAX_SIDE || h > MAX_SIDE) return "ERR usage: OPEN <screen> <w> <h> <title>";
    Canvas *c = &cv[s];
    if (c->win) { SDL_SetWindowTitle(c->win, title); return "OK already open"; }
    SDL_Rect room; /* 모니터보다 크면 비율을 지키며 줄인다 */
    int ww = w, wh = h;
    if (SDL_GetDisplayUsableBounds(0, &room) == 0 && room.w > 100 && room.h > 100) {
        double k = 1, kw = (double)(room.w - 20) / w, kh = (double)(room.h - 40) / h;
        if (kw < k) k = kw;
        if (kh < k) k = kh;
        ww = (int)(w * k);
        wh = (int)(h * k);
    }
    c->win = SDL_CreateWindow(title, SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, ww, wh, SDL_WINDOW_RESIZABLE);
    if (c->win) c->ren = SDL_CreateRenderer(c->win, -1, SDL_RENDERER_ACCELERATED);
    if (c->win && !c->ren) c->ren = SDL_CreateRenderer(c->win, -1, 0);
    if (!c->ren) { close_canvas(c); return "ERR cannot open the window"; }
    return "OK";
}

static void read_memory(const ScreenState *st, const char *rest) {
    int g;
    unsigned addr, n;
    if (sscanf(rest, "%d %x %u", &g, &addr, &n) != 3 || g < 0 || g >= st->ngames || n > 0x10000) {
        reply("ERR usage: READ <game> <hexaddr> <len>");
        return;
    }
    char *out = malloc(4 + (size_t)n * 2 + 1);
    if (!out) { reply("ERR memory"); return; }
    static const char hx[] = "0123456789abcdef";
    memcpy(out, "OK ", 3);
    for (unsigned i = 0; i < n; i++) {
        uint8_t b = machine_read8(st->gba[g], addr + i);
        out[3 + i * 2] = hx[b >> 4];
        out[4 + i * 2] = hx[b & 15];
    }
    out[3 + (size_t)n * 2] = 0;
    reply(out);
    free(out);
}

/* IMAGE 첫 줄: 뒤에 올 바이트 수 (잘못된 명령이면 0) */
static size_t blob_size(const char *line) {
    int s, x, y, w, h, z, ms;
    char id[24];
    unsigned long n;
    if (sscanf(line, "IMAGE %d %23s %d %d %d %d %d %d %lu", &s, id, &x, &y, &w, &h, &z, &ms, &n) == 9 && w > 0 && h > 0 &&
        w <= MAX_SIDE && h <= MAX_SIDE && n == (unsigned long)w * (unsigned long)h * 4)
        return n;
    return 0;
}

static void run_blob(void) {
    int s, x, y, w, h, z, ms;
    char id[24];
    unsigned long n;
    if (sscanf(blob_cmd, "IMAGE %d %23s %d %d %d %d %d %d %lu", &s, id, &x, &y, &w, &h, &z, &ms, &n) != 9) return;
    Canvas *c = canvas_of(s);
    reply(c ? put_image(c, id, (Box){(float)x, (float)y, (float)w, (float)h}, z, ms, blob) : "ERR no such screen");
}

static void handle(const ScreenState *st, char *line) {
    char cmd[16] = {0}, id[24] = {0};
    int n = 0, s = 0, g, x, y, w, h, z, ms, sx, sy, sw, sh;
    sscanf(line, "%15s%n", cmd, &n);
    const char *rest = line + n;
    if (!strcmp(cmd, "HELLO") || !strcmp(cmd, "PING")) { reply("OK gbaemu-screen 1"); return; }
    if (!strcmp(cmd, "STATE")) { send_state(st); return; }
    if (!strcmp(cmd, "READ")) { read_memory(st, rest); return; }
    if (!strcmp(cmd, "OPEN")) {
        int used = 0;
        if (sscanf(rest, "%d %d %d %n", &s, &w, &h, &used) < 3 || !used) { reply("ERR usage: OPEN <screen> <w> <h> <title>"); return; }
        reply(open_canvas(s, w, h, rest + used));
        return;
    }
    if (!strcmp(cmd, "MUSIC")) {
        int used = 0, restart = 0;
        if (sscanf(rest, "%d %d %n", &ms, &restart, &used) < 2 || !used || !rest[used]) { reply("ERR usage: MUSIC <ms> <restart> <file>"); return; }
        reply(sound_music(rest + used, ms, restart != 0));
        return;
    }
    if (!strcmp(cmd, "SAY")) { reply(*rest ? sound_say(rest + 1) : "ERR usage: SAY <file>"); return; }
    if (!strcmp(cmd, "SFX")) { reply(*rest ? sound_effect(rest + 1) : "ERR usage: SFX <file>"); return; }
    if (sscanf(rest, "%d", &s) != 1 || !canvas_of(s)) { reply("ERR unknown command or screen"); return; }
    Canvas *c = canvas_of(s);
    if (!strcmp(cmd, "CLOSE")) {
        if (s > 0) close_canvas(c);
        reply("OK");
        return;
    }
    if (!c->ren) { reply("ERR no such screen"); return; }
    if (!strcmp(cmd, "CANVAS")) {
        unsigned rgb;
        if (sscanf(rest, "%d %d %d %x", &s, &w, &h, &rgb) != 4 || w < 64 || h < 64 || w > MAX_SIDE || h > MAX_SIDE) {
            reply("ERR usage: CANVAS <screen> <w> <h> <RRGGBB>");
            return;
        }
        if (c->target && (c->w != w || c->h != h)) { SDL_DestroyTexture(c->target); c->target = NULL; }
        c->w = w;
        c->h = h;
        c->bg = (SDL_Color){(Uint8)(rgb >> 16), (Uint8)(rgb >> 8), (Uint8)rgb, 255};
        reply("OK");
        return;
    }
    if (!strcmp(cmd, "VIEW")) {
        int got = sscanf(rest, "%d %d %d %d %d %d %d %d %d %d %d %d", &s, &g, &x, &y, &w, &h, &z, &ms, &sx, &sy, &sw, &sh);
        if ((got != 8 && got != 12) || g < 0 || g >= SCREEN_MAX_GAMES || w < 0 || h < 0) {
            reply("ERR usage: VIEW <screen> <game> <x> <y> <w> <h> <z> <ms> [sx sy sw sh]");
            return;
        }
        View *v = &c->views[g];
        if (!w || !h) { v->on = false; reply("OK"); return; }
        int gw = SCREEN_W, gh = SCREEN_H;
        if (g < st->ngames) machine_screen(st->gba[g], &gw, &gh);
        SDL_Rect all = {0, 0, gw, gh}, part = {sx, sy, sw, sh};
        v->src = all;
        if (got == 12) SDL_IntersectRect(&part, &all, &v->src);
        slide_to(&v->at, (Box){(float)x, (float)y, (float)w, (float)h}, ms, !v->on);
        v->z = z;
        v->on = true;
        if (c->w) c->set = true;
        reply("OK");
        return;
    }
    if (!strcmp(cmd, "MOVE")) {
        if (sscanf(rest, "%d %23s %d %d %d %d %d", &s, id, &x, &y, &w, &h, &ms) != 7) {
            reply("ERR usage: MOVE <screen> <id> <x> <y> <w> <h> <ms>");
            return;
        }
        Image *im = find_image(c, id);
        if (!im) { reply("ERR no such image"); return; }
        slide_to(&im->at, (Box){(float)x, (float)y, (float)(w > 0 ? w : im->tw), (float)(h > 0 ? h : im->th)}, ms, false);
        reply("OK");
        return;
    }
    if (!strcmp(cmd, "DROP")) {
        if (sscanf(rest, "%d %23s %d", &s, id, &ms) != 3) { reply("ERR usage: DROP <screen> <id|*> <ms>"); return; }
        for (int i = 0; i < MAX_IMAGES; i++) {
            Image *im = &c->images[i];
            if (!im->used || (strcmp(id, "*") && strcmp(id, im->id))) continue;
            if (ms <= 0) { free_image(im); continue; }
            if (im->dying) continue;
            im->dying = true;
            fade_to(im, 0, ms);
        }
        reply("OK");
        return;
    }
    if (!strcmp(cmd, "SHOT")) {
        int used = 0;
        if (sscanf(rest, "%d %n", &s, &used) < 1 || !rest[used]) { reply("ERR usage: SHOT <screen> <path>"); return; }
        if (!c->set || (s == 0 && !st->show)) { reply("ERR this screen is not showing"); return; }
        snprintf(shot_path, sizeof shot_path, "%s", rest + used);
        shot_screen = s; /* 다음에 그린 뒤 저장하고 응답 */
        return;
    }
    reply("ERR unknown command or screen");
}

/* ---- 연결 ----------------------------------------------------------------- */
bool screen_listen(int port) {
    server = listen_local(port);
    if (server == BAD_SOCK) return false;
    cap_bytes = 256 * 1024;
    buf = malloc(cap_bytes);
    return buf != NULL;
}

void screen_attach(SDL_Window *win, SDL_Renderer *ren) {
    cv[0].win = win;
    cv[0].ren = ren;
}

static void drop_client(void) {
    close_sock(client);
    client = BAD_SOCK;
    len = blob_need = blob_len = 0;
    free(blob);
    blob = NULL;
    broken = false;
    shot_screen = -1;
    lost_at = SDL_GetTicks();
    printf("[화면] 방송 화면 프로그램 연결 끊김\n");
}

/* 받은 만큼 처리. 더 받아야 하면 false */
static bool step(const ScreenState *st) {
    if (shot_screen >= 0) return false; /* 그림 저장이 끝난 뒤에 이어서 */
    if (blob_need) {
        size_t take = blob_need - blob_len < len ? blob_need - blob_len : len;
        memcpy(blob + blob_len, buf, take);
        blob_len += take;
        memmove(buf, buf + take, len - take);
        len -= take;
        if (blob_len < blob_need) return false;
        blob_need = 0;
        run_blob();
        return true;
    }
    char *nl = len ? memchr(buf, '\n', len) : NULL;
    if (!nl) return false;
    char line[LINE_MAX_LEN];
    size_t n = (size_t)(nl - buf);
    snprintf(line, sizeof line, "%.*s", (int)(n < sizeof line ? n : sizeof line - 1), buf);
    memmove(buf, nl + 1, len - n - 1);
    len -= n + 1;
    size_t end = strlen(line);
    if (end && line[end - 1] == '\r') line[end - 1] = 0;
    if (!greeted && strcmp(line, "HELLO")) { drop_client(); return false; }
    greeted = true;
    size_t need = blob_size(line);
    if (need) {
        free(blob);
        blob = malloc(need);
        if (!blob) { drop_client(); return false; }
        blob_len = 0;
        blob_need = need;
        snprintf(blob_cmd, sizeof blob_cmd, "%s", line);
        return true;
    }
    if (!strncmp(line, "IMAGE ", 6)) {
        /* 크기가 맞지 않으면 뒤에 오는 바이트를 명령으로 읽게 되므로 끊는다 */
        reply("ERR bad IMAGE header");
        drop_client();
        return false;
    }
    handle(st, line);
    return client != BAD_SOCK;
}

static void leave(Guest *g) {
    close_sock(g->s);
    g->on = false;
}

/* 감독 자리는 하나. 앞사람이 나갈 때까지 다음 감독은 손님 자리에서 기다린다 */
static void welcome(Guest *g) {
    int big = 4 << 20;
    setsockopt(g->s, SOL_SOCKET, SO_RCVBUF, (const char *)&big, sizeof big);
    setsockopt(g->s, SOL_SOCKET, SO_SNDBUF, (const char *)&big, sizeof big); /* READ 묶음의 긴 답이 한 번에 나가게 */
    client = g->s;
    had_client = true;
    greeted = false;
    memcpy(buf, g->text, g->n); /* HELLO 줄부터 그대로 넘긴다 */
    len = g->n;
    g->on = false;
    printf("[화면] 방송 화면 프로그램 접속\n");
}

static void meet_guests(void) {
    sock_t s;
    while ((s = accept(server, NULL, NULL)) != BAD_SOCK) {
        set_nonblock(s);
        Guest *g = NULL; /* 빈자리, 없으면 말없이 가장 오래 앉아 있던 손님의 자리 */
        for (int i = 0; i < GUESTS; i++) {
            Guest *q = &guests[i];
            if (!q->on) { g = q; break; }
            if (memcmp(q->text, "HELLO", 5) && (!g || q->t0 - g->t0 > UINT32_MAX / 2)) g = q;
        }
        if (!g) { close_sock(s); continue; }
        if (g->on) leave(g);
        g->on = true;
        g->s = s;
        g->t0 = SDL_GetTicks();
        g->n = 0;
        g->text[0] = 0;
    }
    for (int i = 0; i < GUESTS; i++) {
        Guest *g = &guests[i];
        if (!g->on) continue;
        size_t room = sizeof g->text - 1 - g->n;
        long r = room ? recv(g->s, g->text + g->n, (int)room, 0) : 0;
        if (r == 0 || (r < 0 && !would_block())) { leave(g); continue; }
        if (r > 0) g->n += (size_t)r;
        g->text[g->n] = 0;
        size_t line = strcspn(g->text, "\r\n");
        bool whole = g->text[line] != 0;
        if (whole && line == 5 && !memcmp(g->text, "HELLO", 5)) {
            if (client == BAD_SOCK) welcome(g);
            continue;
        }
        bool page = !strncmp(g->text, "GET /frames", line < 11 ? line : 11);
        if (page && strstr(g->text, "\r\n\r\n")) {
            if (feed_start(g->s, g->text)) g->on = false;
            else {
                static const char no[] = "HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
                send(g->s, no, sizeof no - 1, MSG_NOSIGNAL);
                leave(g);
            }
            continue;
        }
        if ((whole && !page) || SDL_GetTicks() - g->t0 > GUEST_WAIT) leave(g); /* 웹 페이지 등 엉뚱한 상대의 요청은 듣지 않는다 */
    }
}

void screen_poll(const ScreenState *st) {
    if (server == BAD_SOCK) return;
    meet_guests();
    feed_poll(st);
    if (client == BAD_SOCK) return;
    for (size_t total = 0; total < (64u << 20);) { /* 한 프레임에 너무 오래 붙잡혀 있지 않게 */
        while (!broken && step(st)) {}
        if (broken) drop_client();
        if (client == BAD_SOCK || shot_screen >= 0) return;
        long r;
        if (blob_need) { /* 큰 그림은 버퍼를 거치지 않고 바로 받는다 (step 이 버퍼를 다 비운 뒤다) */
            size_t want = blob_need - blob_len;
            r = recv(client, (char *)blob + blob_len, (int)(want > (1u << 20) ? 1u << 20 : want), 0);
            if (r > 0) blob_len += (size_t)r;
        } else {
            if (len >= cap_bytes) { drop_client(); return; } /* 줄이 끝나지 않는다: 잘못된 상대 */
            r = recv(client, buf + len, (int)(cap_bytes - len), 0);
            if (r > 0) len += (size_t)r;
        }
        if (r > 0) { total += (size_t)r; continue; }
        if (r == 0 || !would_block()) drop_client();
        return;
    }
}

bool screen_ready(const ScreenState *st) {
    if (!st->show || !cv[0].set) return false;
    return client != BAD_SOCK || (had_client && SDL_GetTicks() - lost_at < SCREEN_GRACE);
}

/* ---- 그리기 --------------------------------------------------------------- */
typedef struct { int z, order; View *v; Image *im; int game; } Item;

static int by_z(const void *a, const void *b) {
    const Item *p = a, *q = b;
    return p->z != q->z ? p->z - q->z : p->order - q->order;
}

static void compose(Canvas *c, const ScreenState *st, bool focus_frame) {
    uint32_t now = SDL_GetTicks();
    SDL_Renderer *r = c->ren;
    SDL_SetRenderDrawColor(r, c->bg.r, c->bg.g, c->bg.b, 255);
    SDL_RenderClear(r);
    Item items[SCREEN_MAX_GAMES + MAX_IMAGES];
    int n = 0;
    for (int i = 0; i < st->ngames && i < SCREEN_MAX_GAMES; i++)
        if (c->views[i].on) { items[n] = (Item){c->views[i].z, n, &c->views[i], NULL, i}; n++; }
    for (int i = 0; i < MAX_IMAGES; i++)
        if (c->images[i].used) { items[n] = (Item){c->images[i].z, n, NULL, &c->images[i], -1}; n++; }
    qsort(items, (size_t)n, sizeof items[0], by_z);
    for (int i = 0; i < n; i++) {
        if (items[i].im) {
            Image *im = items[i].im;
            int a = alpha_now(im, now);
            if (im->dying && a <= 0) { free_image(im); continue; }
            SDL_Rect to = to_rect(slide_now(&im->at, now));
            SDL_SetTextureAlphaMod(im->tex, (Uint8)a);
            SDL_RenderCopy(r, im->tex, NULL, &to);
            continue;
        }
        int g = items[i].game, gw, gh;
        const uint32_t *fb = machine_screen(st->gba[g], &gw, &gh);
        if (!c->game[g]) {
            c->game[g] = SDL_CreateTexture(r, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, gw, gh);
            if (!c->game[g]) continue;
            SDL_SetTextureScaleMode(c->game[g], SDL_ScaleModeNearest);
        }
        SDL_UpdateTexture(c->game[g], NULL, fb, gw * 4);
        SDL_Rect to = to_rect(slide_now(&items[i].v->at, now));
        SDL_RenderCopy(r, c->game[g], &items[i].v->src, &to);
        SDL_SetRenderDrawBlendMode(r, SDL_BLENDMODE_BLEND);
        if (st->paused[g]) { /* 정지한 화면은 어둡게 */
            SDL_SetRenderDrawColor(r, 0, 0, 0, 120);
            SDL_RenderFillRect(r, &to);
        }
        if (focus_frame && g == st->focus) {
            SDL_SetRenderDrawColor(r, 255, 210, 0, 255);
            for (int t = 0; t < 5; t++) {
                SDL_Rect b = {to.x + t, to.y + t, to.w - 2 * t, to.h - 2 * t};
                SDL_RenderDrawRect(r, &b);
            }
        }
    }
}

/* 그림판을 창 안에 비율대로 (창 픽셀 기준 자리) */
static SDL_Rect fit(const Canvas *c, int out_w, int out_h) {
    double k = (double)out_w / c->w, ky = (double)out_h / c->h;
    if (ky < k) k = ky;
    int w = (int)(c->w * k + 0.5), h = (int)(c->h * k + 0.5);
    return (SDL_Rect){(out_w - w) / 2, (out_h - h) / 2, w, h};
}

static void save_shot(Canvas *c) {
    const char *msg = "ERR cannot save";
    uint32_t *px = malloc((size_t)c->w * (size_t)c->h * 4);
    if (px && SDL_RenderReadPixels(c->ren, NULL, SDL_PIXELFORMAT_RGB888, px, c->w * 4) == 0 && png_write_rgb(shot_path, px, c->w, c->h))
        msg = "OK";
    free(px);
    shot_screen = -1;
    reply(msg);
}

static void draw(int s, const ScreenState *st) {
    Canvas *c = &cv[s];
    int ow, oh;
    SDL_GetRendererOutputSize(c->ren, &ow, &oh);
    if (!c->target) {
        c->target = SDL_CreateTexture(c->ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_TARGET, c->w, c->h);
        if (c->target) SDL_SetTextureBlendMode(c->target, SDL_BLENDMODE_NONE);
    }
    if (c->target && SDL_SetRenderTarget(c->ren, c->target) == 0) {
        compose(c, st, s == 0 && st->focus_frame);
        if (shot_screen == s) save_shot(c);
        SDL_SetRenderTarget(c->ren, NULL);
        SDL_Rect to = fit(c, ow, oh);
        /* 딱 맞는 배율이면 점 그대로, 아니면 부드럽게 */
        bool exact = to.w % c->w == 0 && to.h % c->h == 0;
        SDL_SetTextureScaleMode(c->target, exact ? SDL_ScaleModeNearest : SDL_ScaleModeLinear);
        SDL_SetRenderDrawColor(c->ren, 0, 0, 0, 255);
        SDL_RenderClear(c->ren);
        SDL_RenderCopy(c->ren, c->target, NULL, &to);
    } else { /* 중간 그림판을 못 쓰는 그래픽 장치: 창에 바로 그린다 */
        SDL_RenderSetLogicalSize(c->ren, c->w, c->h);
        compose(c, st, s == 0 && st->focus_frame);
        SDL_RenderSetLogicalSize(c->ren, 0, 0);
        if (shot_screen == s) { shot_screen = -1; reply("ERR no render target"); }
    }
}

void screen_draw(const ScreenState *st) { draw(0, st); }

void screen_draw_others(const ScreenState *st) {
    if ((shot_screen == 0 && !screen_ready(st)) || (shot_screen > 0 && !cv[shot_screen].set)) {
        shot_screen = -1; /* 저장을 기다리는 사이에 화면이 꺼짐 */
        reply("ERR this screen is not showing");
    }
    for (int s = 1; s < SCREENS; s++) {
        if (!cv[s].win) continue;
        if (cv[s].set) draw(s, st);
        else {
            SDL_SetRenderDrawColor(cv[s].ren, 16, 18, 28, 255);
            SDL_RenderClear(cv[s].ren);
        }
        SDL_RenderPresent(cv[s].ren);
    }
}

int screen_game_at(int x, int y) {
    Canvas *c = &cv[0];
    if (!c->set) return -1;
    int ow, oh, best = -1, best_z = 0;
    SDL_GetRendererOutputSize(c->ren, &ow, &oh);
    SDL_Rect to = fit(c, ow, oh);
    SDL_Point p = {(x - to.x) * c->w / (to.w ? to.w : 1), (y - to.y) * c->h / (to.h ? to.h : 1)};
    for (int i = 0; i < SCREEN_MAX_GAMES; i++) {
        if (!c->views[i].on) continue;
        SDL_Rect r = to_rect(slide_now(&c->views[i].at, SDL_GetTicks()));
        if (SDL_PointInRect(&p, &r) && (best < 0 || c->views[i].z >= best_z)) { best = i; best_z = c->views[i].z; }
    }
    return best;
}

bool screen_event(const SDL_Event *e) {
    if (e->type == SDL_RENDER_DEVICE_RESET || e->type == SDL_RENDER_TARGETS_RESET) {
        epoch++; /* 화면 잠금/해상도 변경 등으로 그림이 사라졌을 수 있다 */
        return false;
    }
    Uint32 id = e->type == SDL_WINDOWEVENT ? e->window.windowID : (e->type == SDL_KEYDOWN || e->type == SDL_KEYUP) ? e->key.windowID
              : (e->type == SDL_MOUSEBUTTONDOWN || e->type == SDL_MOUSEBUTTONUP) ? e->button.windowID : 0;
    if (!id) return false;
    for (int s = 1; s < SCREENS; s++) {
        if (!cv[s].win || SDL_GetWindowID(cv[s].win) != id) continue;
        if (e->type == SDL_WINDOWEVENT && e->window.event == SDL_WINDOWEVENT_CLOSE) close_canvas(&cv[s]);
        return true; /* 두 번째 창에서 누른 키가 게임이나 단축키로 가지 않게 */
    }
    return false;
}

void screen_shutdown(void) {
    feed_shutdown();
    for (int i = 0; i < GUESTS; i++)
        if (guests[i].on) leave(&guests[i]);
    if (client != BAD_SOCK) close_sock(client);
    if (server != BAD_SOCK) close_sock(server);
    client = server = BAD_SOCK;
    for (int s = SCREENS - 1; s >= 0; s--) close_canvas(&cv[s]);
    free(blob);
    free(buf);
    blob = NULL;
    buf = NULL;
}
