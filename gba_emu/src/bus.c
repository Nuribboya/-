/* 메모리 버스: 메모리 맵, I/O 레지스터, 인터럽트, DMA, 타이머, 화면 타이밍, 세이브 메모리.
 * 레지스터 명세 참고: GBATEK
 */
#include "gba.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#endif

void hle_install(GBA *g); /* bios_hle.c */

/* ---- 세이브 메모리 (SRAM / Flash) ---------------------------------------- */
enum { SAVE_NONE, SAVE_SRAM, SAVE_FLASH64, SAVE_FLASH128 };
static void detect_save_type(GBA *g) {
    memset(&g->sv, 0, sizeof g->sv);
    g->sv.type = SAVE_NONE;
    const char *tags[] = {"FLASH1M_V", "FLASH512_V", "FLASH_V", "SRAM_V", "SRAM_F_V", "EEPROM_V"};
    int types[] = {SAVE_FLASH128, SAVE_FLASH64, SAVE_FLASH64, SAVE_SRAM, SAVE_SRAM, SAVE_NONE};
    for (uint32_t i = 0; i + 12 < g->rom_size; i += 4) {
        for (int t = 0; t < 6; t++) {
            size_t n = strlen(tags[t]);
            if (memcmp(g->rom + i, tags[t], n) == 0) {
                g->sv.type = types[t];
                if (t == 5) fprintf(stderr, "[save] EEPROM 세이브는 아직 미구현입니다\n");
                return;
            }
        }
    }
}

int gba_save_size(GBA *g) {
    switch (g->sv.type) {
    case SAVE_SRAM: return 0x8000;
    case SAVE_FLASH64: return 0x10000;
    case SAVE_FLASH128: return 0x20000;
    default: return 0;
    }
}

static uint8_t save_read(GBA *g, uint32_t addr) {
    addr &= 0xFFFF;
    if (g->sv.type == SAVE_SRAM) return g->save[addr & 0x7FFF];
    if (g->sv.type == SAVE_FLASH64 || g->sv.type == SAVE_FLASH128) {
        if (g->sv.id_mode && addr < 2) {
            /* 제조사/장치 ID: 128K = Sanyo(0x62,0x13), 64K = Panasonic(0x32,0x1B) */
            if (g->sv.type == SAVE_FLASH128) return addr == 0 ? 0x62 : 0x13;
            return addr == 0 ? 0x32 : 0x1B;
        }
        return g->save[g->sv.bank * 0x10000 + addr];
    }
    return 0xFF;
}

static void save_write(GBA *g, uint32_t addr, uint8_t v) {
    addr &= 0xFFFF;
    if (g->sv.type == SAVE_SRAM) { g->save[addr & 0x7FFF] = v; return; }
    if (g->sv.type != SAVE_FLASH64 && g->sv.type != SAVE_FLASH128) return;

    if (g->sv.write_armed) {
        g->save[g->sv.bank * 0x10000 + addr] = v;
        g->sv.write_armed = false;
        return;
    }
    if (g->sv.bank_armed && addr == 0) {
        g->sv.bank = (g->sv.type == SAVE_FLASH128) ? (v & 1) : 0;
        g->sv.bank_armed = false;
        return;
    }
    if (g->sv.state == 0 && addr == 0x5555 && v == 0xAA) { g->sv.state = 1; return; }
    if (g->sv.state == 1 && addr == 0x2AAA && v == 0x55) { g->sv.state = 2; return; }
    if (g->sv.state == 2) {
        g->sv.state = 0;
        if (g->sv.erase_armed) {
            g->sv.erase_armed = false;
            if (addr == 0x5555 && v == 0x10) memset(g->save, 0xFF, sizeof g->save);           /* 전체 지우기 */
            else if (v == 0x30) memset(g->save + g->sv.bank * 0x10000 + (addr & 0xF000), 0xFF, 0x1000); /* 섹터 */
            return;
        }
        if (addr != 0x5555) return;
        switch (v) {
        case 0x90: g->sv.id_mode = true; break;
        case 0xF0: g->sv.id_mode = false; break;
        case 0x80: g->sv.erase_armed = true; break;
        case 0xA0: g->sv.write_armed = true; break;
        case 0xB0: g->sv.bank_armed = true; break;
        }
        return;
    }
    g->sv.state = 0;
}

/* ---- I/O 레지스터 ------------------------------------------------------- */
uint16_t io_get16(GBA *g, uint32_t off) {
    off &= 0x3FE;
    return (uint16_t)(g->io[off] | (g->io[off + 1] << 8));
}
static void io_set16(GBA *g, uint32_t off, uint16_t v) {
    off &= 0x3FE;
    g->io[off] = (uint8_t)v;
    g->io[off + 1] = (uint8_t)(v >> 8);
}

void gba_request_irq(GBA *g, uint16_t bits) {
    io_set16(g, 0x202, io_get16(g, 0x202) | bits);
}

void gba_set_key(GBA *g, int key, bool pressed) {
    if (pressed) g->keys_pressed |= 1u << key;
    else g->keys_pressed &= ~(1u << key);
}

/* ---- DMA ----------------------------------------------------------------- */
static void dma_transfer(GBA *g, int ch) {
    uint32_t base = 0xB0 + ch * 12;
    uint16_t cnt = io_get16(g, base + 10);
    DmaChannel *d = &g->dma[ch];
    bool word = cnt & (1 << 10);
    int step = word ? 4 : 2;
    int dctl = (cnt >> 5) & 3, sctl = (cnt >> 7) & 3;
    int dstep = dctl == 0 || dctl == 3 ? step : dctl == 1 ? -step : 0;
    int sstep = sctl == 0 ? step : sctl == 1 ? -step : 0;

    for (uint32_t i = 0; i < d->count; i++) {
        if (word) bus_write32(g, d->dst & ~3u, bus_read32(g, d->src & ~3u));
        else bus_write16(g, d->dst & ~1u, bus_read16(g, d->src & ~1u));
        d->src += sstep;
        d->dst += dstep;
    }
    if (cnt & (1 << 14)) gba_request_irq(g, (uint16_t)(IRQ_DMA0 << ch));

    int timing = (cnt >> 12) & 3;
    if ((cnt & (1 << 9)) && timing != 0) { /* 반복 */
        uint32_t n = io_get16(g, base + 8);
        d->count = n ? n : (ch == 3 ? 0x10000 : 0x4000);
        if (dctl == 3) {
            uint32_t dad = io_get16(g, base + 4) | ((uint32_t)io_get16(g, base + 6) << 16);
            d->dst = dad & (ch == 3 ? 0x0FFFFFFF : 0x07FFFFFF);
        }
    } else {
        io_set16(g, base + 10, cnt & ~0x8000);
        d->active = false;
    }
}

static void dma_on_enable(GBA *g, int ch, uint16_t old, uint16_t cnt) {
    uint32_t base = 0xB0 + ch * 12;
    DmaChannel *d = &g->dma[ch];
    if (!(cnt & 0x8000)) { d->active = false; return; }
    if (!(old & 0x8000)) { /* 새로 켜짐: 주소/개수 래치 */
        uint32_t sad = io_get16(g, base) | ((uint32_t)io_get16(g, base + 2) << 16);
        uint32_t dad = io_get16(g, base + 4) | ((uint32_t)io_get16(g, base + 6) << 16);
        uint32_t n = io_get16(g, base + 8);
        d->src = sad & (ch == 0 ? 0x07FFFFFF : 0x0FFFFFFF);
        d->dst = dad & (ch == 3 ? 0x0FFFFFFF : 0x07FFFFFF);
        d->count = n ? n : (ch == 3 ? 0x10000 : 0x4000);
        d->active = true;
        if (((cnt >> 12) & 3) == 0) dma_transfer(g, ch);
    }
}

void dma_on_event(GBA *g, int timing) {
    for (int ch = 0; ch < 4; ch++) {
        uint16_t cnt = io_get16(g, 0xB0 + ch * 12 + 10);
        if (g->dma[ch].active && (cnt & 0x8000) && ((cnt >> 12) & 3) == timing) dma_transfer(g, ch);
    }
}

/* ---- 타이머 --------------------------------------------------------------- */
static const uint32_t prescale[4] = {1, 64, 256, 1024};

static void timer_overflow(GBA *g, int i);

static void timer_tick(GBA *g, int i, uint32_t ticks) {
    Timer *t = &g->timer[i];
    while (ticks--) {
        if (++t->counter == 0) {
            t->counter = t->reload;
            timer_overflow(g, i);
        }
    }
}

static void timer_overflow(GBA *g, int i) {
    uint16_t ctl = io_get16(g, 0x102 + i * 4);
    if (ctl & (1 << 6)) gba_request_irq(g, (uint16_t)(IRQ_TIMER0 << i));
    if (i < 3) {
        uint16_t next = io_get16(g, 0x102 + (i + 1) * 4);
        if ((next & 0x80) && (next & 0x04)) timer_tick(g, i + 1, 1);
    }
}

static void timers_step(GBA *g, uint32_t cycles) {
    for (int i = 0; i < 4; i++) {
        Timer *t = &g->timer[i];
        uint16_t ctl = io_get16(g, 0x102 + i * 4);
        if (!(ctl & 0x80) || (i > 0 && (ctl & 0x04))) continue;
        uint32_t p = prescale[ctl & 3];
        t->sub += cycles;
        if (t->sub >= p) {
            uint32_t ticks = t->sub / p;
            t->sub %= p;
            /* 큰 틱은 한 번에 계산 */
            uint32_t to_overflow = 0x10000 - t->counter;
            if (ticks < to_overflow) { t->counter += ticks; continue; }
            timer_tick(g, i, ticks);
        }
    }
}

/* ---- I/O 읽기/쓰기 ------------------------------------------------------- */
static uint16_t io_read16(GBA *g, uint32_t off) {
    off &= 0x3FE;
    switch (off) {
    case 0x006: return g->vcount;
    case 0x100: case 0x104: case 0x108: case 0x10C: return g->timer[(off - 0x100) / 4].counter;
    case 0x130: return (uint16_t)(~g->keys_pressed & 0x3FF);
    default: return io_get16(g, off);
    }
}

static void io_write16(GBA *g, uint32_t off, uint16_t v) {
    off &= 0x3FE;
    if (off >= 0x400) return;
    switch (off) {
    case 0x004: io_set16(g, off, (io_get16(g, off) & 0x7) | (v & ~0x7)); return; /* DISPSTAT 상태비트는 읽기전용 */
    case 0x006: case 0x130: return;                                               /* 읽기 전용 */
    case 0x202: io_set16(g, off, io_get16(g, off) & ~v); return;                  /* IF: 1 을 쓰면 지움 */
    case 0x100: case 0x104: case 0x108: case 0x10C:
        g->timer[(off - 0x100) / 4].reload = v;
        return;
    case 0x102: case 0x106: case 0x10A: case 0x10E: {
        int i = (off - 0x102) / 4;
        uint16_t old = io_get16(g, off);
        io_set16(g, off, v);
        if (!(old & 0x80) && (v & 0x80)) {
            g->timer[i].counter = g->timer[i].reload;
            g->timer[i].sub = 0;
        }
        return;
    }
    case 0xBA: case 0xC6: case 0xD2: case 0xDE: {
        int ch = (off - 0xBA) / 12;
        uint16_t old = io_get16(g, off);
        io_set16(g, off, v);
        dma_on_enable(g, ch, old, v);
        return;
    }
    case 0x300: /* POSTFLG + HALTCNT 를 16비트로 쓴 경우 */
        io_set16(g, off, v);
        g->cpu.halted = true;
        return;
    default:
        io_set16(g, off, v);
        if (off >= 0x28 && off < 0x30) g->affine_reload[0] = true;  /* BG2X/BG2Y */
        if (off >= 0x38 && off < 0x40) g->affine_reload[1] = true;  /* BG3X/BG3Y */
    }
}

static void io_write8(GBA *g, uint32_t off, uint8_t v) {
    off &= 0x3FF;
    if (off == 0x301) { /* HALTCNT */
        g->io[off] = v;
        g->cpu.halted = true; /* STOP(bit7=1)도 일단 HALT 로 처리 */
        return;
    }
    if (off == 0x202 || off == 0x203) { /* IF 바이트 쓰기 */
        io_write16(g, 0x202, (uint16_t)(off & 1 ? v << 8 : v));
        return;
    }
    uint16_t cur = io_get16(g, off & ~1u);
    uint16_t nv = (off & 1) ? (uint16_t)((cur & 0x00FF) | (v << 8)) : (uint16_t)((cur & 0xFF00) | v);
    io_write16(g, off & ~1u, nv);
}

/* ---- 메모리 맵 ------------------------------------------------------------ */
static inline uint32_t vram_off(uint32_t addr) {
    uint32_t o = addr & 0x1FFFF;
    return o >= 0x18000 ? o - 0x8000 : o;
}

uint8_t bus_read8(GBA *g, uint32_t addr) {
    switch (addr >> 24) {
    case 0x00:
        if (addr >= 0x4000) return 0;
        if (g->cpu.cur_pc < 0x4000) return g->bios[addr];
        return (uint8_t)(g->bios_latch >> ((addr & 3) * 8)); /* BIOS 보호: 마지막으로 가져온 BIOS 명령 */
    case 0x02: return g->ewram[addr & 0x3FFFF];
    case 0x03: return g->iwram[addr & 0x7FFF];
    case 0x04: {
        uint32_t off = addr & 0xFFFFFF;
        if (off >= 0x400) return 0;
        return (uint8_t)(io_read16(g, off & ~1u) >> ((off & 1) * 8));
    }
    case 0x05: return g->palette[addr & 0x3FF];
    case 0x06: return g->vram[vram_off(addr)];
    case 0x07: return g->oam[addr & 0x3FF];
    case 0x08: case 0x09: case 0x0A: case 0x0B: case 0x0C: case 0x0D: {
        uint32_t o = addr & 0x1FFFFFF;
        if (o < g->rom_size) return g->rom[o];
        return (uint8_t)((o >> 1) >> ((o & 1) * 8)); /* ROM 범위 밖: 주소 패턴 */
    }
    case 0x0E: case 0x0F: return save_read(g, addr);
    default: return 0;
    }
}

uint16_t bus_read16(GBA *g, uint32_t addr) {
    addr &= ~1u;
    switch (addr >> 24) {
    case 0x04: {
        uint32_t off = addr & 0xFFFFFF;
        return off < 0x400 ? io_read16(g, off) : 0;
    }
    case 0x0E: case 0x0F: return save_read(g, addr) * 0x0101;
    default: return (uint16_t)(bus_read8(g, addr) | (bus_read8(g, addr + 1) << 8));
    }
}

uint32_t bus_read32(GBA *g, uint32_t addr) {
    addr &= ~3u;
    if ((addr >> 24) == 0x0E || (addr >> 24) == 0x0F) return save_read(g, addr) * 0x01010101u;
    return bus_read16(g, addr) | ((uint32_t)bus_read16(g, addr + 2) << 16);
}

void bus_write8(GBA *g, uint32_t addr, uint8_t v) {
    switch (addr >> 24) {
    case 0x02: g->ewram[addr & 0x3FFFF] = v; return;
    case 0x03: g->iwram[addr & 0x7FFF] = v; return;
    case 0x04: if ((addr & 0xFFFFFF) < 0x400) io_write8(g, addr & 0xFFFFFF, v); return;
    case 0x05: /* 팔레트/VRAM 바이트 쓰기는 같은 값이 하프워드 양쪽에 써진다 */
        g->palette[addr & 0x3FE] = v; g->palette[(addr & 0x3FE) + 1] = v; return;
    case 0x06: {
        uint32_t o = vram_off(addr) & ~1u;
        uint32_t limit = ((io_get16(g, 0) & 7) >= 3) ? 0x14000 : 0x10000; /* OBJ 영역 바이트 쓰기는 무시 */
        if (o < limit) { g->vram[o] = v; g->vram[o + 1] = v; }
        return;
    }
    case 0x07: return; /* OAM 바이트 쓰기는 무시 */
    case 0x0E: case 0x0F: save_write(g, addr, v); return;
    default: return;
    }
}

void bus_write16(GBA *g, uint32_t addr, uint16_t v) {
    if ((addr >> 24) == 0x0E || (addr >> 24) == 0x0F) { /* 8비트 버스: 주소에 맞는 바이트만 */
        save_write(g, addr, (uint8_t)(v >> ((addr & 1) * 8)));
        return;
    }
    addr &= ~1u;
    switch (addr >> 24) {
    case 0x02: memcpy(&g->ewram[addr & 0x3FFFF], &v, 2); return;
    case 0x03: memcpy(&g->iwram[addr & 0x7FFF], &v, 2); return;
    case 0x04: if ((addr & 0xFFFFFF) < 0x400) io_write16(g, addr & 0xFFFFFF, v); return;
    case 0x05: memcpy(&g->palette[addr & 0x3FF], &v, 2); return;
    case 0x06: memcpy(&g->vram[vram_off(addr)], &v, 2); return;
    case 0x07: memcpy(&g->oam[addr & 0x3FF], &v, 2); return;
    default: return;
    }
}

void bus_write32(GBA *g, uint32_t addr, uint32_t v) {
    if ((addr >> 24) == 0x0E || (addr >> 24) == 0x0F) { save_write(g, addr, (uint8_t)(v >> ((addr & 3) * 8))); return; }
    addr &= ~3u;
    bus_write16(g, addr, (uint16_t)v);
    bus_write16(g, addr + 2, (uint16_t)(v >> 16));
}

/* ---- 파일 열기 (윈도우 한글 경로 대응) ------------------------------------ */
FILE *gba_fopen(const char *path, const char *mode) {
#ifdef _WIN32
    wchar_t wpath[4096], wmode[16];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, 4096) &&
        MultiByteToWideChar(CP_UTF8, 0, mode, -1, wmode, 16))
        return _wfopen(wpath, wmode);
    return fopen(path, mode); /* UTF-8 이 아니면 시스템 코드페이지로 */
#else
    return fopen(path, mode);
#endif
}

/* ---- 초기화 / 로드 ------------------------------------------------------- */
void gba_init(GBA *g) {
    memset(g, 0, sizeof *g);
    memset(g->save, 0xFF, sizeof g->save);
    hle_install(g);
}

static uint8_t *read_file(const char *path, size_t *size) {
    FILE *f = gba_fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc(n > 0 ? (size_t)n : 1);
    if (buf && fread(buf, 1, (size_t)n, f) != (size_t)n) { free(buf); buf = NULL; }
    fclose(f);
    *size = (size_t)n;
    return buf;
}

bool gba_load_rom(GBA *g, const char *path) {
    size_t n;
    uint8_t *data = read_file(path, &n);
    if (!data) return false;
    if (n > 0x2000000) n = 0x2000000;
    free(g->rom);
    g->rom = data;
    g->rom_size = (uint32_t)n;
    detect_save_type(g);
    return true;
}

bool gba_load_bios(GBA *g, const char *path) {
    size_t n;
    uint8_t *data = read_file(path, &n);
    if (!data || n != 0x4000) { free(data); return false; }
    memcpy(g->bios, data, 0x4000);
    free(data);
    g->has_bios = true;
    return true;
}

void gba_reset(GBA *g) {
    cpu_reset(g, !g->has_bios);
    g->bios_latch = 0xE129F000; /* 부팅 직후 BIOS 가 마지막으로 가져온 명령 */
    memset(g->io, 0, sizeof g->io);
    io_set16(g, 0x000, 0x0080); /* DISPCNT: 강제 블랭크 */
    io_set16(g, 0x088, 0x0200); /* SOUNDBIAS */
    /* BIOS 가 부팅 때 해 두는 것: BG2/BG3 회전 행렬 = 단위 행렬 (PA = PD = 1.0) */
    io_set16(g, 0x020, 0x0100); io_set16(g, 0x026, 0x0100);
    io_set16(g, 0x030, 0x0100); io_set16(g, 0x036, 0x0100);
    g->vcount = 0;
    g->line_cycles = 0;
    g->frame = 0;
}

/* ---- 한 프레임 실행 ------------------------------------------------------- */
static void set_dispstat_bit(GBA *g, int bit, bool on) {
    uint16_t s = io_get16(g, 4);
    io_set16(g, 4, on ? s | (1 << bit) : s & ~(1 << bit));
}

static bool advance(GBA *g, uint32_t cycles) {
    bool frame_done = false;
    g->cycles += cycles;
    timers_step(g, cycles);
    g->line_cycles += cycles;

    uint16_t stat = io_get16(g, 4);
    if (!(stat & 2) && g->line_cycles >= HDRAW_CYCLES) { /* HBlank 시작 */
        set_dispstat_bit(g, 1, true);
        if (g->vcount < SCREEN_H) {
            ppu_render_line(g, g->vcount);
            dma_on_event(g, 2);
        }
        if (stat & (1 << 4)) gba_request_irq(g, IRQ_HBLANK);
    }
    if (g->line_cycles >= CYCLES_PER_LINE) { /* 다음 줄 */
        g->line_cycles -= CYCLES_PER_LINE;
        set_dispstat_bit(g, 1, false);
        g->vcount = (uint16_t)((g->vcount + 1) % LINES_PER_FRAME);
        stat = io_get16(g, 4);
        if (g->vcount == SCREEN_H) {
            set_dispstat_bit(g, 0, true);
            if (stat & (1 << 3)) gba_request_irq(g, IRQ_VBLANK);
            dma_on_event(g, 1);
            g->frame++;
            frame_done = true;
        } else if (g->vcount == LINES_PER_FRAME - 1) {
            set_dispstat_bit(g, 0, false);
        }
        bool match = g->vcount == (stat >> 8);
        set_dispstat_bit(g, 2, match);
        if (match && (stat & (1 << 5))) gba_request_irq(g, IRQ_VCOUNT);
    }
    return frame_done;
}

void gba_run_frame(GBA *g) {
    for (;;) {
        cpu_check_irq(g);
        uint32_t cycles;
        if (g->cpu.halted) {
            /* 멈춤 상태면 다음 이벤트(HBlank 또는 줄 끝)까지 건너뛴다 */
            cycles = g->line_cycles < HDRAW_CYCLES ? HDRAW_CYCLES - g->line_cycles : CYCLES_PER_LINE - g->line_cycles;
            if (cycles == 0) cycles = 1;
        } else {
            cycles = (uint32_t)cpu_step(g);
        }
        if (advance(g, cycles)) return;
    }
}

/* ---- 상태 저장/불러오기: GBA 구조체를 통째로 (ROM 포인터만 제외) ----------- */
bool gba_save_state_file(GBA *g, const char *path) {
    FILE *f = gba_fopen(path, "wb");
    if (!f) return false;
    uint8_t *rom = g->rom;
    g->rom = NULL;
    bool ok = fwrite(g, 1, sizeof *g, f) == sizeof *g;
    g->rom = rom;
    fclose(f);
    return ok;
}

bool gba_load_state_file(GBA *g, const char *path) {
    GBA *tmp = malloc(sizeof *tmp);
    if (!tmp) return false;
    FILE *f = gba_fopen(path, "rb");
    bool ok = f && fread(tmp, 1, sizeof *tmp, f) == sizeof *tmp;
    if (f) fclose(f);
    if (ok) {
        tmp->rom = g->rom;
        tmp->rom_size = g->rom_size;
        *g = *tmp;
    }
    free(tmp);
    return ok;
}
