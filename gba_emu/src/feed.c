/* 게임 화면 나눠 주기 (feed.h 참고) */
#include "feed.h"
#include "machine.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FEEDS 3 /* 방송 프로그램 + 미리 보기 창 정도. 넘치면 가장 오래된 것을 끊는다 */
#define POINTS (SCREEN_W * SCREEN_H)
#define PIC_BYTES (POINTS * 2)
#define HEAD 16
#define STUCK_MS 10000

typedef struct {
    bool on;
    sock_t s;
    uint32_t born, looked, sent, moved; /* 접속 / 마지막으로 살펴본 / 묶음을 만든 / 조금이라도 나간 시각 */
    float every;                        /* ms */
    uint16_t *last;                     /* 이 손님이 마지막으로 받은 그림들 */
    unsigned have, paused;              /* last 에 든 게임, 마지막으로 알린 정지 상태 */
    int ngames;
    uint8_t *out;
    size_t len, pos;
} Feed;

static Feed feeds[FEEDS];
static uint16_t pic[SCREEN_MAX_GAMES][POINTS];
static uint32_t last_poll;

static void drop(Feed *f) {
    if (!f->on) return;
    close_sock(f->s);
    free(f->last);
    free(f->out);
    memset(f, 0, sizeof *f);
    printf("[화면] 세로 방송 페이지 연결 끊김\n");
}

/* 이 컴퓨터에서 연 페이지인지. 아무 웹 사이트나 게임 화면을 가져가지 못하게 한다 */
static bool origin_ok(const char *request, char *out, size_t n) {
    static const char name[] = "origin:";
    for (const char *p = strchr(request, '\n'); p; p = strchr(p, '\n')) {
        p++;
        size_t k = 0;
        while (name[k] && tolower((unsigned char)p[k]) == name[k]) k++;
        if (name[k]) continue;
        p += k;
        while (*p == ' ') p++;
        size_t len = strcspn(p, "\r\n");
        if (len >= n) return false;
        memcpy(out, p, len);
        out[len] = 0;
        const char *port = !strncmp(out, "http://127.0.0.1:", 17) ? out + 17 : !strncmp(out, "http://localhost:", 17) ? out + 17 : NULL;
        return port && *port && strspn(port, "0123456789") == strlen(port);
    }
    return false;
}

bool feed_start(sock_t s, const char *request) {
    char origin[64];
    int fps = 30;
    if (strncmp(request, "GET /frames", 11) || (request[11] != ' ' && request[11] != '?') || !origin_ok(request, origin, sizeof origin)) return false;
    sscanf(request, "GET /frames?fps=%d", &fps);
    if (fps < 1) fps = 1;
    if (fps > 60) fps = 60;
    uint32_t now = SDL_GetTicks();
    Feed *f = &feeds[0];
    for (int i = 0; i < FEEDS; i++) {
        if (!feeds[i].on) { f = &feeds[i]; break; }
        if (now - feeds[i].born > now - f->born) f = &feeds[i];
    }
    drop(f);
    f->last = malloc((size_t)SCREEN_MAX_GAMES * PIC_BYTES);
    f->out = malloc(HEAD + (size_t)SCREEN_MAX_GAMES * PIC_BYTES);
    if (!f->last || !f->out) {
        free(f->last);
        free(f->out);
        memset(f, 0, sizeof *f);
        return false;
    }
    int room = 1 << 20; /* 묶음 서너 개: 느린 쪽에 지난 장면이 쌓이지 않게 */
    setsockopt(s, SOL_SOCKET, SO_SNDBUF, (const char *)&room, sizeof room);
    f->on = true;
    f->s = s;
    f->born = f->looked = f->sent = f->moved = now;
    f->every = 1000.0f / (float)fps;
    f->len = (size_t)snprintf((char *)f->out, HEAD + PIC_BYTES,
                              "HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nCache-Control: no-store\r\n"
                              "X-Content-Type-Options: nosniff\r\nAccess-Control-Allow-Origin: %s\r\nVary: Origin\r\n"
                              "Connection: close\r\n\r\n", origin);
    printf("[화면] 세로 방송 페이지 접속 (초당 %d장)\n", fps);
    return true;
}

static void put(uint8_t *p, uint32_t v, int bytes) {
    for (int i = 0; i < bytes; i++) p[i] = (uint8_t)(v >> (8 * i));
}

static void take_pictures(const ScreenState *st, int n) {
    for (int g = 0; g < n; g++) {
        int w, h;
        const uint32_t *fb = machine_screen(st->gba[g], &w, &h);
        if (w != SCREEN_W) { /* DS: 위 화면을 줄여 가운데에 (페이지는 240 x 160 만 안다) */
            const int pw = SCREEN_H * DS_W / DS_SCREEN_H, left = (SCREEN_W - pw) / 2;
            memset(pic[g], 0, PIC_BYTES);
            for (int y = 0; y < SCREEN_H; y++)
                for (int x = 0; x < pw; x++) {
                    uint32_t c = fb[(y * DS_SCREEN_H / SCREEN_H) * w + x * DS_W / pw];
                    pic[g][y * SCREEN_W + left + x] = (uint16_t)(((c >> 9) & 0x7C00) | ((c >> 6) & 0x03E0) | ((c >> 3) & 0x001F));
                }
            continue;
        }
        for (int i = 0; i < POINTS; i++)
            pic[g][i] = (uint16_t)(((fb[i] >> 9) & 0x7C00) | ((fb[i] >> 6) & 0x03E0) | ((fb[i] >> 3) & 0x001F));
    }
}

static void pack(Feed *f, const ScreenState *st, int n, uint32_t now) {
    unsigned changed = 0, paused = 0;
    size_t len = HEAD;
    for (int g = 0; g < n; g++) {
        uint16_t *was = f->last + (size_t)g * POINTS;
        if (st->paused[g]) paused |= 1u << g;
        if ((f->have >> g & 1) && !memcmp(was, pic[g], PIC_BYTES)) continue;
        memcpy(was, pic[g], PIC_BYTES);
        memcpy(f->out + len, pic[g], PIC_BYTES);
        len += PIC_BYTES;
        changed |= 1u << g;
    }
    if (!changed && f->have && paused == f->paused && n == f->ngames && now - f->sent < 1000) return;
    f->have |= changed;
    f->paused = paused;
    f->ngames = n;
    f->sent = now;
    memset(f->out, 0, HEAD);
    memcpy(f->out, "GBF1", 4);
    put(f->out + 4, (uint32_t)n, 1);
    put(f->out + 6, changed, 2);
    put(f->out + 8, paused, 2);
    put(f->out + 12, (uint32_t)(len - HEAD), 4);
    f->len = len;
    f->pos = 0;
}

void feed_poll(const ScreenState *st) {
    uint32_t now = SDL_GetTicks(), lap = now - last_poll;
    int n = st->ngames < SCREEN_MAX_GAMES ? st->ngames : SCREEN_MAX_GAMES;
    bool fresh = false;
    last_poll = now;
    for (int i = 0; i < FEEDS; i++) {
        Feed *f = &feeds[i];
        if (!f->on) continue;
        char junk[256];
        long r = recv(f->s, junk, sizeof junk, 0);
        if (r == 0 || (r < 0 && !would_block())) { drop(f); continue; }
        /* 원하는 간격에 가장 가까운 바퀴에서 보낸다 (16.7ms 마다 부르는데 33.3ms 를 딱 채우려 하면 간격이 들쭉날쭉해진다) */
        if (f->pos == f->len && (float)(now - f->looked) + (float)(lap < 60 ? lap : 60) / 2 >= f->every) {
            if (!fresh) take_pictures(st, n);
            fresh = true;
            f->looked = now;
            pack(f, st, n, now);
        }
        if (f->pos == f->len) { f->moved = now; continue; }
        long w = send(f->s, (const char *)f->out + f->pos, (int)(f->len - f->pos), MSG_NOSIGNAL);
        if (w > 0) { f->pos += (size_t)w; f->moved = now; }
        else if (!would_block() || now - f->moved > STUCK_MS) drop(f);
    }
}

int feed_count(void) {
    int n = 0;
    for (int i = 0; i < FEEDS; i++) n += feeds[i].on;
    return n;
}

void feed_shutdown(void) {
    for (int i = 0; i < FEEDS; i++) drop(&feeds[i]);
}
