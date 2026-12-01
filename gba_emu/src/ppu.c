/* 화면 그리기 (스캔라인 단위).
 * 지원: 모드 0~5, 일반/회전 배경, 일반/회전 스프라이트(OBJ), 윈도우(0/1/OBJ), 반투명/밝기 효과.
 * 미지원: 모자이크.
 */
#include "gba.h"

#include <string.h>

#define TRANSPARENT 0x8000u /* 15비트 색 위에 쓰는 '투명' 표시 */

static inline uint16_t rd16(const uint8_t *p, uint32_t off) { return (uint16_t)(p[off] | (p[off + 1] << 8)); }
static inline uint16_t io16(GBA *g, uint32_t off) { return rd16(g->io, off); }
static inline uint16_t pal(GBA *g, uint32_t idx) { return rd16(g->palette, idx * 2) & 0x7FFF; }

static inline uint32_t to_rgb(uint16_t c) {
    uint32_t r = c & 31, gg = (c >> 5) & 31, b = (c >> 10) & 31;
    return ((r << 3 | r >> 2) << 16) | ((gg << 3 | gg >> 2) << 8) | (b << 3 | b >> 2);
}

/* ---- 배경 ---------------------------------------------------------------- */
static void render_text_bg(GBA *g, int bg, int line, uint16_t *out) {
    uint16_t cnt = io16(g, 0x08 + bg * 2);
    uint32_t char_base = ((cnt >> 2) & 3) * 0x4000, screen_base = ((cnt >> 8) & 0x1F) * 0x800;
    bool color256 = cnt & 0x80;
    int size = cnt >> 14;
    int w = (size & 1) ? 512 : 256, h = (size & 2) ? 512 : 256;
    int hofs = io16(g, 0x10 + bg * 4) & 0x1FF, vofs = io16(g, 0x12 + bg * 4) & 0x1FF;
    int py = (line + vofs) & (h - 1);

    for (int x = 0; x < SCREEN_W; x++) {
        int px = (x + hofs) & (w - 1);
        int tx = px >> 3, ty = py >> 3;
        int sbb = (tx >> 5) + (ty >> 5) * (w >> 8);
        uint32_t map = screen_base + sbb * 0x800 + (((ty & 31) * 32 + (tx & 31)) * 2);
        uint16_t e = rd16(g->vram, map & 0xFFFF);
        int col = px & 7, row = py & 7;
        if (e & 0x400) col = 7 - col;
        if (e & 0x800) row = 7 - row;
        uint32_t tile = e & 0x3FF;
        uint32_t idx;
        if (color256) {
            uint32_t a = char_base + tile * 64 + row * 8 + col;
            if (a >= 0x10000) { out[x] = TRANSPARENT; continue; }
            idx = g->vram[a];
        } else {
            uint32_t a = char_base + tile * 32 + row * 4 + (col >> 1);
            if (a >= 0x10000) { out[x] = TRANSPARENT; continue; }
            idx = (g->vram[a] >> ((col & 1) * 4)) & 0xF;
            if (idx) idx += (e >> 12) * 16;
        }
        out[x] = idx ? pal(g, idx) : TRANSPARENT;
    }
}

/* 회전 배경 / 비트맵 모드 공통: 화면 x 마다 텍스처 좌표 계산 */
static void render_affine_bg(GBA *g, int bg, int mode, uint16_t *out) {
    int n = bg - 2;
    uint32_t base = 0x20 + n * 0x10;
    int32_t pa = (int16_t)io16(g, base), pc = (int16_t)io16(g, base + 4);
    int32_t rx = g->affine_ref[n][0], ry = g->affine_ref[n][1];
    uint16_t cnt = io16(g, 0x08 + bg * 2);
    uint16_t dispcnt = io16(g, 0);
    uint32_t frame = (dispcnt & 0x10) ? 0xA000 : 0;

    for (int x = 0; x < SCREEN_W; x++, rx += pa, ry += pc) {
        int tx = rx >> 8, ty = ry >> 8;
        out[x] = TRANSPARENT;
        if (mode == 3) {
            if (tx < 0 || ty < 0 || tx >= 240 || ty >= 160) continue;
            out[x] = rd16(g->vram, (ty * 240 + tx) * 2) & 0x7FFF;
        } else if (mode == 4) {
            if (tx < 0 || ty < 0 || tx >= 240 || ty >= 160) continue;
            uint8_t idx = g->vram[frame + ty * 240 + tx];
            if (idx) out[x] = pal(g, idx);
        } else if (mode == 5) {
            if (tx < 0 || ty < 0 || tx >= 160 || ty >= 128) continue;
            out[x] = rd16(g->vram, frame + (ty * 160 + tx) * 2) & 0x7FFF;
        } else {
            int size = 128 << (cnt >> 14);
            if (cnt & 0x2000) { tx &= size - 1; ty &= size - 1; }
            else if (tx < 0 || ty < 0 || tx >= size || ty >= size) continue;
            uint32_t char_base = ((cnt >> 2) & 3) * 0x4000, screen_base = ((cnt >> 8) & 0x1F) * 0x800;
            uint8_t tile = g->vram[(screen_base + (ty >> 3) * (size >> 3) + (tx >> 3)) & 0xFFFF];
            uint32_t a = char_base + tile * 64 + (ty & 7) * 8 + (tx & 7);
            if (a >= 0x10000) continue;
            uint8_t idx = g->vram[a];
            if (idx) out[x] = pal(g, idx);
        }
    }
}

/* ---- 스프라이트 ----------------------------------------------------------- */
static const uint8_t obj_size[3][4][2] = {
    {{8, 8}, {16, 16}, {32, 32}, {64, 64}},
    {{16, 8}, {32, 8}, {32, 16}, {64, 32}},
    {{8, 16}, {8, 32}, {16, 32}, {32, 64}},
};

typedef struct {
    uint16_t color[SCREEN_W];
    uint8_t prio[SCREEN_W];
    bool semi[SCREEN_W];
    bool window[SCREEN_W];
} ObjLine;

static void render_objs(GBA *g, int line, ObjLine *o) {
    uint16_t dispcnt = io16(g, 0);
    bool map1d = dispcnt & 0x40;
    bool bitmap = (dispcnt & 7) >= 3;
    for (int x = 0; x < SCREEN_W; x++) { o->color[x] = TRANSPARENT; o->prio[x] = 4; o->semi[x] = false; o->window[x] = false; }

    for (int i = 0; i < 128; i++) {
        uint16_t a0 = rd16(g->oam, i * 8), a1 = rd16(g->oam, i * 8 + 2), a2 = rd16(g->oam, i * 8 + 4);
        bool affine = a0 & 0x100;
        if (!affine && (a0 & 0x200)) continue; /* 숨김 */
        int shape = a0 >> 14;
        if (shape == 3) continue;
        int w = obj_size[shape][a1 >> 14][0], h = obj_size[shape][a1 >> 14][1];
        int bw = w, bh = h;
        if (affine && (a0 & 0x200)) { bw *= 2; bh *= 2; }
        int y = a0 & 0xFF;
        if (y >= 160) y -= 256;
        int x0 = a1 & 0x1FF;
        if (x0 >= 240) x0 -= 512;
        int by = line - y;
        if (by < 0 || by >= bh) continue;

        int mode = (a0 >> 10) & 3;
        bool color256 = a0 & 0x2000;
        uint32_t tile = a2 & 0x3FF;
        if (bitmap && tile < 512) continue;
        int prio = (a2 >> 10) & 3, palbank = a2 >> 12;
        int16_t pa = 256, pb = 0, pc = 0, pd = 256;
        if (affine) {
            int p = (a1 >> 9) & 0x1F;
            pa = (int16_t)rd16(g->oam, p * 32 + 6);
            pb = (int16_t)rd16(g->oam, p * 32 + 14);
            pc = (int16_t)rd16(g->oam, p * 32 + 22);
            pd = (int16_t)rd16(g->oam, p * 32 + 30);
        }

        for (int bx = 0; bx < bw; bx++) {
            int sx = x0 + bx;
            if (sx < 0 || sx >= SCREEN_W) continue;
            int tx, ty;
            if (affine) {
                int cx = bx - bw / 2, cy = by - bh / 2;
                tx = ((pa * cx + pb * cy) >> 8) + w / 2;
                ty = ((pc * cx + pd * cy) >> 8) + h / 2;
                if (tx < 0 || ty < 0 || tx >= w || ty >= h) continue;
            } else {
                tx = (a1 & 0x1000) ? w - 1 - bx : bx;
                ty = (a1 & 0x2000) ? h - 1 - by : by;
            }
            uint32_t t;
            int step = color256 ? 2 : 1;
            if (map1d) t = tile + (ty >> 3) * (w >> 3) * step + (tx >> 3) * step;
            else t = tile + (ty >> 3) * 32 + (tx >> 3) * step;
            uint32_t idx;
            if (color256) {
                idx = g->vram[(0x10000 + (t & 0x3FF) * 32 + (ty & 7) * 8 + (tx & 7)) & 0x17FFF];
            } else {
                uint8_t b = g->vram[(0x10000 + (t & 0x3FF) * 32 + (ty & 7) * 4 + ((tx & 7) >> 1)) & 0x17FFF];
                idx = (b >> ((tx & 1) * 4)) & 0xF;
                if (idx) idx += palbank * 16;
            }
            if (!idx) continue;
            if (mode == 2) { o->window[sx] = true; continue; }
            if (prio < o->prio[sx]) {
                o->color[sx] = pal(g, 256 + idx);
                o->prio[sx] = (uint8_t)prio;
                o->semi[sx] = mode == 1;
            }
        }
    }
}

/* ---- 합성 ---------------------------------------------------------------- */
static inline uint16_t blend(uint16_t a, uint16_t b, int eva, int evb) {
    int r = ((a & 31) * eva + (b & 31) * evb) >> 4;
    int gg = (((a >> 5) & 31) * eva + ((b >> 5) & 31) * evb) >> 4;
    int bl = (((a >> 10) & 31) * eva + ((b >> 10) & 31) * evb) >> 4;
    if (r > 31) r = 31;
    if (gg > 31) gg = 31;
    if (bl > 31) bl = 31;
    return (uint16_t)(r | gg << 5 | bl << 10);
}

static inline uint16_t brighten(uint16_t c, int evy, bool up) {
    int ch[3] = {c & 31, (c >> 5) & 31, (c >> 10) & 31};
    for (int i = 0; i < 3; i++) ch[i] = up ? ch[i] + (((31 - ch[i]) * evy) >> 4) : ch[i] - ((ch[i] * evy) >> 4);
    return (uint16_t)(ch[0] | ch[1] << 5 | ch[2] << 10);
}

/* 윈도우 범위: 시작 > 끝이면 감싸서(끝 너머 ~ 처음) 적용 */
static bool in_range(int v, int lo, int hi, int max) {
    if (hi > max) hi = max;
    if (lo <= hi) return v >= lo && v < hi;
    return v >= lo || v < hi;
}

void ppu_render_line(GBA *g, int line) {
    uint32_t *fb = g->framebuffer + line * SCREEN_W;
    uint16_t dispcnt = io16(g, 0);
    int mode = dispcnt & 7;

    /* 회전 배경 기준점: 프레임 첫 줄 또는 레지스터가 바뀌었을 때 다시 읽는다 */
    for (int n = 0; n < 2; n++) {
        if (line == 0 || g->affine_reload[n]) {
            uint32_t b = 0x28 + n * 0x10;
            g->affine_ref[n][0] = (int32_t)((uint32_t)(io16(g, b) | io16(g, b + 2) << 16) << 4) >> 4;
            g->affine_ref[n][1] = (int32_t)((uint32_t)(io16(g, b + 4) | io16(g, b + 6) << 16) << 4) >> 4;
            g->affine_reload[n] = false;
        }
    }

    if (dispcnt & 0x80) { /* 강제 블랭크: 흰색 */
        for (int x = 0; x < SCREEN_W; x++) fb[x] = 0xFFFFFF;
        return;
    }

    static uint16_t bgline[4][SCREEN_W];
    bool bg_on[4] = {false, false, false, false};
    for (int bg = 0; bg < 4; bg++) {
        if (!(dispcnt & (0x100 << bg))) continue;
        bool valid = mode == 0 || (mode == 1 && bg <= 2) || (mode == 2 && bg >= 2) || (mode >= 3 && bg == 2);
        if (!valid) continue;
        bg_on[bg] = true;
        if (mode == 0 || (mode == 1 && bg < 2)) render_text_bg(g, bg, line, bgline[bg]);
        else render_affine_bg(g, bg, mode, bgline[bg]);
    }
    static ObjLine obj;
    bool obj_on = dispcnt & 0x1000;
    if (obj_on || (dispcnt & 0x8000)) render_objs(g, line, &obj);

    /* 윈도우 */
    bool win_any = dispcnt & 0xE000;
    uint16_t winin = io16(g, 0x48), winout = io16(g, 0x4A);
    bool w0y = false, w1y = false;
    if (dispcnt & 0x2000) { uint16_t v = io16(g, 0x44); w0y = in_range(line, v >> 8, v & 0xFF, 228); }
    if (dispcnt & 0x4000) { uint16_t v = io16(g, 0x46); w1y = in_range(line, v >> 8, v & 0xFF, 228); }
    uint16_t w0h = io16(g, 0x40), w1h = io16(g, 0x42);

    uint16_t bldcnt = io16(g, 0x50), bldalpha = io16(g, 0x52);
    int effect = (bldcnt >> 6) & 3;
    int eva = bldalpha & 31, evb = (bldalpha >> 8) & 31, evy = io16(g, 0x54) & 31;
    if (eva > 16) eva = 16;
    if (evb > 16) evb = 16;
    if (evy > 16) evy = 16;
    uint16_t backdrop = pal(g, 0);

    for (int x = 0; x < SCREEN_W; x++) {
        uint8_t mask = 0x3F; /* bit0-3 BG, bit4 OBJ, bit5 효과 */
        if (win_any) {
            if (w0y && in_range(x, w0h >> 8, w0h & 0xFF, 240)) mask = winin & 0x3F;
            else if (w1y && in_range(x, w1h >> 8, w1h & 0xFF, 240)) mask = (winin >> 8) & 0x3F;
            else if ((dispcnt & 0x8000) && obj.window[x]) mask = (winout >> 8) & 0x3F;
            else mask = winout & 0x3F;
        }
        /* 가장 위 두 레이어 찾기: key 가 작을수록 위 */
        int top_key = 1000, sec_key = 1000, top_layer = 5, sec_layer = 5;
        uint16_t top = backdrop, sec = backdrop;
        for (int bg = 0; bg < 4; bg++) {
            if (!bg_on[bg] || !(mask & (1 << bg)) || (bgline[bg][x] & TRANSPARENT)) continue;
            int key = (io16(g, 0x08 + bg * 2) & 3) * 8 + 1 + bg;
            if (key < top_key) { sec_key = top_key; sec = top; sec_layer = top_layer; top_key = key; top = bgline[bg][x]; top_layer = bg; }
            else if (key < sec_key) { sec_key = key; sec = bgline[bg][x]; sec_layer = bg; }
        }
        if (obj_on && (mask & 0x10) && !(obj.color[x] & TRANSPARENT)) {
            int key = obj.prio[x] * 8;
            if (key < top_key) { sec = top; sec_layer = top_layer; sec_key = top_key; top = obj.color[x]; top_layer = 4; top_key = key; }
            else if (key < sec_key) { sec = obj.color[x]; sec_layer = 4; }
        }

        uint16_t out = top;
        bool first_ok = bldcnt & (1 << top_layer), second_ok = bldcnt & (0x100 << sec_layer);
        if (top_layer == 4 && obj.semi[x] && second_ok) {
            out = blend(top, sec, eva, evb); /* 반투명 OBJ 는 효과 설정과 무관하게 알파 */
        } else if ((mask & 0x20) && first_ok) {
            if (effect == 1 && second_ok) out = blend(top, sec, eva, evb);
            else if (effect == 2) out = brighten(top, evy, true);
            else if (effect == 3) out = brighten(top, evy, false);
        }
        fb[x] = to_rgb(out);
    }

    /* 다음 줄을 위해 회전 기준점 이동 */
    for (int n = 0; n < 2; n++) {
        uint32_t b = 0x20 + n * 0x10;
        g->affine_ref[n][0] += (int16_t)io16(g, b + 2); /* PB */
        g->affine_ref[n][1] += (int16_t)io16(g, b + 6); /* PD */
    }
}
