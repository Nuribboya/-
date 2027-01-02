/* 게임기 고르기 (machine.h 참고) */
#include "machine.h"

#include <stdlib.h>
#include <string.h>

#ifdef WITH_DS
typedef struct { const GBA *g; Ds *ds; } Slot;
static Slot slots[16];

static Ds *ds_of(const GBA *g) {
    for (size_t i = 0; i < sizeof slots / sizeof *slots; i++)
        if (slots[i].ds && slots[i].g == g) return slots[i].ds;
    return NULL;
}

static uint8_t *read_all(const char *path, uint32_t *size) {
    *size = 0;
    FILE *f = gba_fopen(path, "rb");
    if (!f) return NULL;
    uint8_t *d = NULL;
    if (!fseek(f, 0, SEEK_END)) {
        long n = ftell(f);
        rewind(f);
        if (n > 0 && n <= 512L << 20 && (d = malloc((size_t)n))) {
            if (fread(d, 1, (size_t)n, f) == (size_t)n) *size = (uint32_t)n;
            else { free(d); d = NULL; }
        }
    }
    fclose(f);
    return d;
}

static bool open_ds(GBA *g, const char *rom_path, const char *sav_path) {
    Slot *slot = NULL;
    for (size_t i = 0; i < sizeof slots / sizeof *slots && !slot; i++)
        if (!slots[i].ds) slot = &slots[i];
    if (!slot) return false;
    uint32_t rom_size, save_size;
    uint8_t *rom = read_all(rom_path, &rom_size);
    if (!rom) return false;
    uint8_t *save = read_all(sav_path, &save_size);
    Ds *d = rom_size >= 0x200 ? ds_open(rom, rom_size, save, save_size) : NULL;
    free(save);
    if (!d) { free(rom); return false; }
    /* 제목과 게임 코드만 남긴다 */
    uint8_t *head = realloc(rom, 0x200);
    g->rom = head ? head : rom;
    g->rom_size = 0x200;
    *slot = (Slot){g, d};
    return true;
}
#else
static Ds *ds_of(const GBA *g) { (void)g; return NULL; }
/* DS 없이 만들 때: 부를 일이 없지만 이름은 있어야 한다 */
void ds_close(Ds *d) { (void)d; }
void ds_reset(Ds *d) { (void)d; }
void ds_run_frame(Ds *d, uint16_t k, int x, int y) { (void)d; (void)k; (void)x; (void)y; }
const uint32_t *ds_screen(const Ds *d) { (void)d; return NULL; }
uint8_t ds_read8(Ds *d, uint32_t a) { (void)d; (void)a; return 0; }
uint8_t *ds_save_data(Ds *d, uint32_t *n) { (void)d; *n = 0; return NULL; }
uint8_t *ds_state_make(Ds *d, uint32_t *n) { (void)d; *n = 0; return NULL; }
bool ds_state_load(Ds *d, const uint8_t *p, uint32_t n) { (void)d; (void)p; (void)n; return false; }
#endif

static bool ends_with(const char *name, const char *ext) {
    size_t n = strlen(name), k = strlen(ext);
    if (n <= k) return false;
    for (size_t i = 0; i < k; i++)
        if ((name[n - k + i] | 32) != (ext[i] | 32)) return false;
    return true;
}

bool machine_rom_name(const char *name) {
#ifdef WITH_DS
    if (ends_with(name, ".nds")) return true;
#endif
    return ends_with(name, ".gba");
}

bool machine_is_ds(const GBA *g) { return ds_of(g) != NULL; }

bool machine_open(GBA *g, const char *rom, const char *bios, const char *sav_path) {
    gba_init(g);
#ifdef WITH_DS
    if (ends_with(rom, ".nds")) return open_ds(g, rom, sav_path);
#endif
    if (!gba_load_rom(g, rom)) return false;
    if (bios && !gba_load_bios(g, bios)) fprintf(stderr, "BIOS 를 열 수 없어서 내장 BIOS 를 씁니다: %s\n", bios);
    FILE *f = gba_fopen(sav_path, "rb");
    if (f) {
        size_t n = fread(g->save, 1, sizeof g->save, f);
        fclose(f);
        printf("세이브 불러옴: %s (%zu바이트)\n", sav_path, n);
    }
    gba_reset(g);
    return true;
}

void machine_close(GBA *g) {
    Ds *d = ds_of(g);
    if (d) {
#ifdef WITH_DS
        for (size_t i = 0; i < sizeof slots / sizeof *slots; i++)
            if (slots[i].ds == d) slots[i] = (Slot){0};
#endif
        ds_close(d);
    }
    free(g->rom);
    g->rom = NULL;
}

void machine_reset(GBA *g) {
    Ds *d = ds_of(g);
    if (d) ds_reset(d);
    else gba_reset(g);
}

void machine_run_frame(GBA *g, uint16_t keys, Touch touch) {
    Ds *d = ds_of(g);
    if (d) {
        ds_run_frame(d, keys, touch.x, touch.y);
        g->frame++;
        return;
    }
    for (int k = 0; k <= KEY_L; k++) gba_set_key(g, k, keys & (1u << k));
    gba_run_frame(g);
}

uint8_t machine_read8(GBA *g, uint32_t addr) {
    Ds *d = ds_of(g);
    return d ? ds_read8(d, addr) : bus_read8(g, addr);
}

const uint32_t *machine_screen(const GBA *g, int *w, int *h) {
    Ds *d = ds_of(g);
    *w = d ? DS_W : SCREEN_W;
    *h = d ? DS_H : SCREEN_H;
    return d ? ds_screen(d) : g->framebuffer;
}

static void header_text(const GBA *g, uint32_t at, int n, char *out, char unknown) {
    for (int i = 0; i < n; i++) {
        char ch = at + (uint32_t)i < g->rom_size ? (char)g->rom[at + (uint32_t)i] : 0;
        out[i] = ch >= 32 && ch < 127 ? ch : unknown;
    }
    out[n] = 0;
}

void machine_code(const GBA *g, char out[16]) {
    bool ds = machine_is_ds(g);
    memcpy(out, ds ? "NTR-" : "AGB-", 4);
    header_text(g, ds ? 0x0C : 0xAC, 4, out + 4, '?');
}

void machine_title(const GBA *g, char out[13]) { header_text(g, machine_is_ds(g) ? 0 : 0xA0, 12, out, 0); }

uint8_t *machine_save_data(GBA *g, uint32_t *size) {
    Ds *d = ds_of(g);
    if (d) return ds_save_data(d, size);
    *size = (uint32_t)gba_save_size(g);
    return g->save;
}

bool machine_save_state_file(GBA *g, const char *path) {
    Ds *d = ds_of(g);
    if (!d) return gba_save_state_file(g, path);
    uint32_t n;
    uint8_t *data = ds_state_make(d, &n);
    if (!data) return false;
    FILE *f = gba_fopen(path, "wb");
    bool ok = f && fwrite(data, 1, n, f) == n;
    if (f && fclose(f)) ok = false;
    free(data);
    return ok;
}

bool machine_load_state_file(GBA *g, const char *path) {
    Ds *d = ds_of(g);
    if (!d) return gba_load_state_file(g, path);
#ifdef WITH_DS
    uint32_t n;
    uint8_t *data = read_all(path, &n);
    bool ok = data && ds_state_load(d, data, n);
    free(data);
    return ok;
#else
    return false;
#endif
}
