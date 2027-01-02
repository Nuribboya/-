/* 하이라이트 녹화 (clip.h 참고). 1초 묶음마다 첫 장은 통째로, 나머지는 앞 장과 달라진 점만 담는다. */
#include "clip.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define KEY_BIT 0x80000000u
#define FRAME_MAX(points) ((size_t)(points) * 2 + ((size_t)(points) / 4 + 2) * 4 + 4) /* 한 장의 가장 큰 크기 */

typedef struct { uint8_t *data; size_t len, cap; int frames; } Chunk;

struct Clip {
    Chunk chunk[CLIP_SECONDS + 1]; /* 둥근 버퍼: first 부터 count 개, 마지막이 지금 쓰는 묶음 */
    int first, count;
    size_t bytes;
    int w, h, points;
    uint16_t *prev, *cur;
};

Clip *clip_new(int w, int h) {
    Clip *c = calloc(1, sizeof(Clip));
    if (!c) return NULL;
    c->w = w;
    c->h = h;
    c->points = w * h;
    c->prev = calloc((size_t)c->points, 2);
    c->cur = calloc((size_t)c->points, 2);
    if (!c->prev || !c->cur) { clip_free(c); return NULL; }
    return c;
}

static void drop_first(Clip *c) {
    Chunk *k = &c->chunk[c->first];
    c->bytes -= k->len;
    free(k->data);
    memset(k, 0, sizeof *k);
    c->first = (c->first + 1) % (CLIP_SECONDS + 1);
    c->count--;
}

void clip_free(Clip *c) {
    if (!c) return;
    while (c->count) drop_first(c);
    free(c->prev);
    free(c->cur);
    free(c);
}

static void put16(uint8_t **p, unsigned v) { (*p)[0] = (uint8_t)v; (*p)[1] = (uint8_t)(v >> 8); *p += 2; }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }

static size_t encode(const uint16_t *prev, const uint16_t *cur, int points, uint8_t *out) {
    uint8_t *p = out;
    int i = 0;
    while (i < points) {
        int s = i;
        while (i < points && prev[i] == cur[i]) i++;
        if (i == points) break;
        int from = i, end = i, same = 0;
        for (; i < points && same < 4; i++) { /* 4점 이상 그대로면 끊는다 (머리말 4바이트보다 이득일 때만) */
            if (prev[i] == cur[i]) same++;
            else { same = 0; end = i + 1; }
        }
        for (; from - s > 0xFFFF; s += 0xFFFF) { put16(&p, 0xFFFF); put16(&p, 0); } /* 큰 화면 (DS) 은 16비트를 넘게 건너뛸 수 있다 */
        put16(&p, (unsigned)(from - s));
        for (; end - from > 0xFFFF; from += 0xFFFF) {
            put16(&p, 0xFFFF);
            for (int k = from; k < from + 0xFFFF; k++) put16(&p, cur[k]);
            put16(&p, 0);
        }
        put16(&p, (unsigned)(end - from));
        for (int k = from; k < end; k++) put16(&p, cur[k]);
        i = end;
    }
    return (size_t)(p - out);
}

void clip_add(Clip *c, const uint32_t *fb) {
    if (!c) return;
    const int ring = CLIP_SECONDS + 1;
    for (int i = 0; i < c->points; i++)
        c->cur[i] = (uint16_t)(((fb[i] >> 9) & 0x7C00) | ((fb[i] >> 6) & 0x03E0) | ((fb[i] >> 3) & 0x001F));
    Chunk *k = c->count ? &c->chunk[(c->first + c->count - 1) % ring] : NULL;
    bool key = !k || k->frames >= CLIP_FPS;
    if (key) {
        if (c->count == ring) drop_first(c);
        k = &c->chunk[(c->first + c->count++) % ring];
        memset(c->prev, 0, (size_t)c->points * 2);
    }
    if (k->cap - k->len < FRAME_MAX(c->points)) {
        size_t cap = k->len + FRAME_MAX(c->points) + 65536;
        uint8_t *d = realloc(k->data, cap);
        if (!d) { while (c->count) drop_first(c); return; } /* 메모리가 모자라면 녹화만 비우고 게임은 계속 */
        k->data = d;
        k->cap = cap;
    }
    size_t n = encode(c->prev, c->cur, c->points, k->data + k->len + 4);
    put32(k->data + k->len, (uint32_t)n | (key ? KEY_BIT : 0));
    k->len += n + 4;
    k->frames++;
    c->bytes += n + 4;
    memcpy(c->prev, c->cur, (size_t)c->points * 2);
    if (k->frames == CLIP_FPS) { /* 다 찬 묶음은 남는 메모리를 돌려준다 */
        uint8_t *d = realloc(k->data, k->len);
        if (d) { k->data = d; k->cap = k->len; }
    }
    while (c->bytes > CLIP_MAX_BYTES && c->count > 1) drop_first(c);
}

int clip_write(const Clip *c, int seconds, const char *path) {
    if (!c || !c->count || seconds < 1) return -1;
    int n = seconds + 1 < c->count ? seconds + 1 : c->count, frames = 0; /* +1: 마지막 묶음은 덜 찼을 수 있다 */
    for (int i = c->count - n; i < c->count; i++) frames += c->chunk[(c->first + i) % (CLIP_SECONDS + 1)].frames;
    FILE *f = gba_fopen(path, "wb");
    if (!f) return -1;
    uint8_t h[24] = "GBCLIP1";
    put32(h + 8, (uint32_t)c->w); put32(h + 12, (uint32_t)c->h); put32(h + 16, CLIP_FPS); put32(h + 20, (uint32_t)frames);
    bool ok = fwrite(h, 1, sizeof h, f) == sizeof h;
    for (int i = c->count - n; ok && i < c->count; i++) {
        const Chunk *k = &c->chunk[(c->first + i) % (CLIP_SECONDS + 1)];
        ok = fwrite(k->data, 1, k->len, f) == k->len;
    }
    if (fclose(f) != 0) ok = false;
    return ok ? frames : -1;
}
