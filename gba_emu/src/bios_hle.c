/* BIOS 대체(HLE). 실제 BIOS 파일이 없을 때 게임이 부르는 BIOS 함수(SWI)를 C 로 흉내낸다.
 * 인터럽트 진입 코드만은 진짜 BIOS 와 같은 ARM 명령 6개를 BIOS 영역에 넣어 둔다.
 * 동작 명세 참고: GBATEK (BIOS Functions)
 */
#include "gba.h"

#include <math.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#include <stdio.h>
#include <string.h>

/* 0x18: IRQ 벡터 -> [0x03FFFFFC] (= 0x03007FFC 미러) 에 등록된 게임의 핸들러 호출 */
static const uint32_t irq_stub[] = {
    0xE92D500F, /* stmfd sp!, {r0-r3, r12, lr} */
    0xE3A00301, /* mov   r0, #0x04000000       */
    0xE28FE000, /* add   lr, pc, #0            */
    0xE510F004, /* ldr   pc, [r0, #-4]         */
    0xE8BD500F, /* ldmfd sp!, {r0-r3, r12, lr} */
    0xE25EF004, /* subs  pc, lr, #4            */
};

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }

void hle_install(GBA *g) {
    memset(g->bios, 0, sizeof g->bios);
    /* 진짜 BIOS 와 같은 위치: 0x18 에서 0x128 의 IRQ 핸들러로 분기 */
    put32(g->bios + 0x18, 0xEA000042); /* b 0x128 */
    memcpy(g->bios + 0x128, irq_stub, sizeof irq_stub);
    /* BIOS 보호 읽기 값이 진짜 BIOS 와 같아지도록 해당 위치의 명령 값을 채워 둔다 */
    put32(g->bios + 0xE4, 0xE129F000);  /* 부팅 직후 */
    put32(g->bios + 0x144, 0xE55EC002); /* IRQ 복귀 후 */
    put32(g->bios + 0x190, 0xE3A02004); /* SWI 후 */
}

static bool intr_wait_pending = false;

static int16_t sin_lut(uint32_t angle) { /* 각도 0..0xFFFF -> 1.14 고정소수점 */
    return (int16_t)lround(sin((angle & 0xFFFF) * (2.0 * M_PI / 65536.0)) * 16384.0);
}
static int16_t cos_lut(uint32_t angle) { return sin_lut(angle + 0x4000); }

static int32_t arctan(int32_t i) {
    int32_t a = -((i * i) >> 14);
    int32_t b = ((0xA9 * a) >> 14) + 0x390;
    b = ((b * a) >> 14) + 0x91C;
    b = ((b * a) >> 14) + 0xFB6;
    b = ((b * a) >> 14) + 0x16AA;
    b = ((b * a) >> 14) + 0x2081;
    b = ((b * a) >> 14) + 0x3651;
    b = ((b * a) >> 14) + 0xA2F9;
    return (i * b) >> 16;
}

static int32_t arctan2(int32_t x, int32_t y) {
    if (y == 0) return x >= 0 ? 0 : 0x8000;
    if (x == 0) return y >= 0 ? 0x4000 : 0xC000;
    if (y >= 0) {
        if (x >= 0) {
            if (x >= y) return arctan((y << 14) / x);
        } else if (-x >= y) {
            return arctan((y << 14) / x) + 0x8000;
        }
        return 0x4000 - arctan((x << 14) / y);
    }
    if (x <= 0) {
        if (-x > -y) return arctan((y << 14) / x) + 0x8000;
    } else if (x >= -y) {
        return arctan((y << 14) / x) + 0x10000;
    }
    return 0xC000 - arctan((x << 14) / y);
}

static void cpu_set(GBA *g, bool fast) {
    uint32_t *r = g->cpu.r;
    uint32_t src = r[0], dst = r[1], cnt = r[2];
    bool fill = cnt & (1 << 24);
    bool word = fast || (cnt & (1 << 26));
    uint32_t n = cnt & 0x1FFFFF;
    if (fast) n = (n + 7) & ~7u;
    if (word) {
        src &= ~3u; dst &= ~3u;
        uint32_t v = bus_read32(g, src);
        for (uint32_t i = 0; i < n; i++) {
            if (!fill) v = bus_read32(g, src + i * 4);
            bus_write32(g, dst + i * 4, v);
        }
    } else {
        src &= ~1u; dst &= ~1u;
        uint16_t v = bus_read16(g, src);
        for (uint32_t i = 0; i < n; i++) {
            if (!fill) v = bus_read16(g, src + i * 2);
            bus_write16(g, dst + i * 2, v);
        }
    }
}

/* VRAM 은 8비트 쓰기가 안 되므로 16비트로 모아서 쓴다 */
typedef struct { GBA *g; uint32_t dst; bool vram; uint16_t pending; int has; } Writer;
static void out_byte(Writer *w, uint8_t b) {
    if (!w->vram) { bus_write8(w->g, w->dst++, b); return; }
    if (w->has) { bus_write16(w->g, w->dst - 1, w->pending | (b << 8)); w->has = 0; }
    else { w->pending = b; w->has = 1; }
    w->dst++;
}

static void lz77(GBA *g, bool vram) {
    uint32_t src = g->cpu.r[0];
    uint32_t header = bus_read32(g, src & ~3u);
    uint32_t size = header >> 8;
    src += 4;
    Writer w = {g, g->cpu.r[1], vram, 0, 0};
    uint32_t start = w.dst;
    while (w.dst - start < size) {
        uint8_t flags = bus_read8(g, src++);
        for (int i = 0; i < 8 && w.dst - start < size; i++, flags <<= 1) {
            if (flags & 0x80) {
                uint8_t b1 = bus_read8(g, src++), b2 = bus_read8(g, src++);
                uint32_t len = (b1 >> 4) + 3, disp = (((b1 & 0xF) << 8) | b2) + 1;
                for (uint32_t k = 0; k < len && w.dst - start < size; k++) {
                    uint32_t from = w.dst - disp;
                    uint8_t b = (vram && w.has && from == w.dst - 1) ? (uint8_t)w.pending : bus_read8(g, from);
                    out_byte(&w, b);
                }
            } else {
                out_byte(&w, bus_read8(g, src++));
            }
        }
    }
}

static void rl(GBA *g, bool vram) {
    uint32_t src = g->cpu.r[0];
    uint32_t size = bus_read32(g, src & ~3u) >> 8;
    src += 4;
    Writer w = {g, g->cpu.r[1], vram, 0, 0};
    uint32_t start = w.dst;
    while (w.dst - start < size) {
        uint8_t f = bus_read8(g, src++);
        if (f & 0x80) {
            uint32_t len = (f & 0x7F) + 3;
            uint8_t b = bus_read8(g, src++);
            for (uint32_t k = 0; k < len && w.dst - start < size; k++) out_byte(&w, b);
        } else {
            uint32_t len = (f & 0x7F) + 1;
            for (uint32_t k = 0; k < len && w.dst - start < size; k++) out_byte(&w, bus_read8(g, src++));
        }
    }
}

static void bit_unpack(GBA *g) {
    uint32_t *r = g->cpu.r;
    uint32_t src = r[0], dst = r[1], info = r[2];
    uint16_t len = bus_read16(g, info);
    uint8_t sw = bus_read8(g, info + 2), dw = bus_read8(g, info + 3);
    uint32_t off = bus_read32(g, info + 4);
    bool zero_flag = off & 0x80000000;
    off &= 0x7FFFFFFF;
    uint32_t out = 0;
    int outbits = 0;
    for (uint32_t i = 0; i < len; i++) {
        uint8_t b = bus_read8(g, src + i);
        for (int bit = 0; bit < 8; bit += sw) {
            uint32_t v = (b >> bit) & ((1u << sw) - 1);
            if (v || zero_flag) v += off;
            out |= v << outbits;
            outbits += dw;
            if (outbits >= 32) {
                bus_write32(g, dst, out);
                dst += 4; out = 0; outbits = 0;
            }
        }
    }
}

static void bg_affine_set(GBA *g) {
    uint32_t *r = g->cpu.r;
    uint32_t src = r[0], dst = r[1];
    for (uint32_t i = 0; i < r[2]; i++, src += 20, dst += 16) {
        int32_t ox = (int32_t)bus_read32(g, src), oy = (int32_t)bus_read32(g, src + 4);
        int16_t cx = (int16_t)bus_read16(g, src + 8), cy = (int16_t)bus_read16(g, src + 10);
        int16_t sx = (int16_t)bus_read16(g, src + 12), sy = (int16_t)bus_read16(g, src + 14);
        uint16_t theta = bus_read16(g, src + 16) >> 8 << 8;
        int32_t s = sin_lut(theta), c = cos_lut(theta);
        int16_t pa = (int16_t)((c * sx) >> 14), pb = (int16_t)((-s * sx) >> 14);
        int16_t pc = (int16_t)((s * sy) >> 14), pd = (int16_t)((c * sy) >> 14);
        bus_write16(g, dst, pa); bus_write16(g, dst + 2, pb);
        bus_write16(g, dst + 4, pc); bus_write16(g, dst + 6, pd);
        bus_write32(g, dst + 8, ox - (pa * cx + pb * cy));
        bus_write32(g, dst + 12, oy - (pc * cx + pd * cy));
    }
}

static void obj_affine_set(GBA *g) {
    uint32_t *r = g->cpu.r;
    uint32_t src = r[0], dst = r[1], stride = r[3];
    for (uint32_t i = 0; i < r[2]; i++, src += 8) {
        int16_t sx = (int16_t)bus_read16(g, src), sy = (int16_t)bus_read16(g, src + 2);
        uint16_t theta = bus_read16(g, src + 4) >> 8 << 8;
        int32_t s = sin_lut(theta), c = cos_lut(theta);
        bus_write16(g, dst, (uint16_t)((c * sx) >> 14)); dst += stride;
        bus_write16(g, dst, (uint16_t)((-s * sx) >> 14)); dst += stride;
        bus_write16(g, dst, (uint16_t)((s * sy) >> 14)); dst += stride;
        bus_write16(g, dst, (uint16_t)((c * sy) >> 14)); dst += stride;
    }
}

static void register_ram_reset(GBA *g, uint32_t flags) {
    if (flags & 0x01) memset(g->ewram, 0, sizeof g->ewram);
    if (flags & 0x02) memset(g->iwram, 0, 0x7E00); /* 스택 영역은 남김 */
    if (flags & 0x04) memset(g->palette, 0, sizeof g->palette);
    if (flags & 0x08) memset(g->vram, 0, sizeof g->vram);
    if (flags & 0x10) memset(g->oam, 0, sizeof g->oam);
    if (flags & 0x80) { /* 그 외 I/O */
        for (uint32_t a = 0x04000000; a < 0x04000060; a += 2)
            if (a != 0x04000000) bus_write16(g, a, 0);
        bus_write16(g, 0x04000000, 0x0080);
    }
}

void hle_swi(GBA *g, uint32_t num) {
    Cpu *c = &g->cpu;
    uint32_t *r = c->r;
    g->bios_latch = 0xE3A02004; /* 진짜 BIOS 의 SWI 복귀 직후 값 */
    switch (num) {
    case 0x00: /* SoftReset */
        memset(g->iwram + 0x7E00, 0, 0x200);
        cpu_reset(g, true);
        c->branched = true;
        return;
    case 0x01: register_ram_reset(g, r[0]); return;
    case 0x02: /* Halt */
        c->halted = true;
        return;
    case 0x03: c->halted = true; return; /* Stop: Halt 로 근사 */
    case 0x04: case 0x05: { /* IntrWait / VBlankIntrWait */
        uint32_t discard = num == 5 ? 1 : r[0];
        uint16_t mask = num == 5 ? IRQ_VBLANK : (uint16_t)r[1];
        uint32_t flag_addr = 0x03007FF8;
        bus_write16(g, 0x04000208, 1); /* IME = 1 */
        if (!intr_wait_pending && discard)
            bus_write16(g, flag_addr, bus_read16(g, flag_addr) & ~mask);
        uint16_t flags = bus_read16(g, flag_addr);
        if (flags & mask) {
            bus_write16(g, flag_addr, flags & ~mask);
            intr_wait_pending = false;
            return;
        }
        /* 아직이면 멈춰 있다가 인터럽트 후에 이 SWI 를 다시 실행 */
        intr_wait_pending = true;
        c->halted = true;
        c->r[15] = c->cur_pc;
        c->branched = true;
        return;
    }
    case 0x06: case 0x07: { /* Div / DivArm */
        int32_t num_ = (int32_t)(num == 6 ? r[0] : r[1]), den = (int32_t)(num == 6 ? r[1] : r[0]);
        if (den == 0) { r[0] = num_ < 0 ? -1 : 1; r[1] = num_; r[3] = 1; return; }
        if (num_ == INT32_MIN && den == -1) { r[0] = (uint32_t)INT32_MIN; r[1] = 0; r[3] = (uint32_t)INT32_MIN; return; }
        int32_t q = num_ / den, rem = num_ % den;
        r[0] = (uint32_t)q; r[1] = (uint32_t)rem; r[3] = (uint32_t)(q < 0 ? -q : q);
        return;
    }
    case 0x08: r[0] = (uint32_t)sqrt((double)r[0]); return;
    case 0x09: r[0] = (uint32_t)arctan((int16_t)r[0]); return;
    case 0x0A: r[0] = (uint32_t)(arctan2((int16_t)r[0], (int16_t)r[1]) & 0xFFFF); return;
    case 0x0B: cpu_set(g, false); return;
    case 0x0C: cpu_set(g, true); return;
    case 0x0D: r[0] = 0xBAAE187F; return;
    case 0x0E: bg_affine_set(g); return;
    case 0x0F: obj_affine_set(g); return;
    case 0x10: bit_unpack(g); return;
    case 0x11: lz77(g, false); return;
    case 0x12: lz77(g, true); return;
    case 0x14: rl(g, false); return;
    case 0x15: rl(g, true); return;
    case 0x19: return; /* SoundBias: 소리 미구현 */
    default: {
        static uint32_t warned[8];
        if (!(warned[num >> 5 & 7] & (1u << (num & 31)))) {
            warned[num >> 5 & 7] |= 1u << (num & 31);
            fprintf(stderr, "[bios] 아직 구현되지 않은 SWI 0x%02X (PC=%08X)\n", num, c->cur_pc);
        }
        return;
    }
    }
}
