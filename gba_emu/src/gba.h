/* 나만의 GBA 에뮬레이터 - 공용 헤더
 *
 * 구성
 *   cpu.c  : ARM7TDMI (ARM + Thumb 명령어)
 *   bus.c  : 메모리 맵, I/O 레지스터, 인터럽트, DMA, 타이머
 *   ppu.c  : 화면 그리기 (스캔라인 단위)
 *   png.c  : 스크린샷 저장 (외부 라이브러리 없이 PNG)
 *   main.c : 명령줄 실행기
 */
#ifndef GBA_H
#define GBA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdint.h>

#define SCREEN_W 240
#define SCREEN_H 160

#define CYCLES_PER_LINE 1232   /* 960 (그리기) + 272 (HBlank) */
#define HDRAW_CYCLES 960
#define LINES_PER_FRAME 228    /* 160 (보이는 줄) + 68 (VBlank) */
#define CYCLES_PER_FRAME (CYCLES_PER_LINE * LINES_PER_FRAME)

/* CPU 모드 */
enum {
    MODE_USR = 0x10, MODE_FIQ = 0x11, MODE_IRQ = 0x12, MODE_SVC = 0x13,
    MODE_ABT = 0x17, MODE_UND = 0x1B, MODE_SYS = 0x1F,
};

/* CPSR 비트 */
#define FLAG_N (1u << 31)
#define FLAG_Z (1u << 30)
#define FLAG_C (1u << 29)
#define FLAG_V (1u << 28)
#define FLAG_I (1u << 7)
#define FLAG_F (1u << 6)
#define FLAG_T (1u << 5)

/* 인터럽트 비트 (IE / IF) */
enum {
    IRQ_VBLANK = 1 << 0, IRQ_HBLANK = 1 << 1, IRQ_VCOUNT = 1 << 2,
    IRQ_TIMER0 = 1 << 3, IRQ_DMA0 = 1 << 8, IRQ_KEYPAD = 1 << 12,
};

/* 키 (KEYINPUT 비트 순서) */
enum {
    KEY_A = 0, KEY_B, KEY_SELECT, KEY_START, KEY_RIGHT, KEY_LEFT, KEY_UP, KEY_DOWN, KEY_R, KEY_L,
};

typedef struct GBA GBA;

typedef struct {
    uint32_t r[16];         /* 현재 모드에서 보이는 레지스터. r[15] = 다음에 가져올 명령 주소 */
    uint32_t cpsr;
    uint32_t bank_r8_12[2][5];  /* [0]=FIQ 외 모드, [1]=FIQ */
    uint32_t bank_r13_14[6][2]; /* usr/sys, fiq, irq, svc, abt, und */
    uint32_t spsr[6];
    bool halted;
    bool branched;          /* 이번 명령이 PC 를 바꿨는지 */
    uint32_t cur_pc;        /* 지금 실행 중인 명령의 주소 */
    uint32_t pipe[2];       /* 미리 가져온 명령 2개 (실제 ARM7 파이프라인처럼) */
    bool pipe_valid;
    uint64_t instructions;
} Cpu;

typedef struct {
    uint32_t src, dst, count;    /* 내부 카운터 */
    bool active;
} DmaChannel;

typedef struct {
    int type;               /* SAVE_NONE / SAVE_SRAM / SAVE_FLASH64 / SAVE_FLASH128 */
    int state;              /* Flash 명령 시퀀스 단계 */
    bool id_mode, erase_armed, write_armed, bank_armed;
    int bank;
} SaveChip;

typedef struct {
    uint16_t reload;
    uint16_t counter;
    uint32_t sub;               /* 분주기 누적 */
    bool running;
} Timer;

struct GBA {
    Cpu cpu;

    uint8_t bios[0x4000];
    bool has_bios;
    uint8_t ewram[0x40000];
    uint8_t iwram[0x8000];
    uint8_t io[0x400];
    uint8_t palette[0x400];
    uint8_t vram[0x18000];
    uint8_t oam[0x400];
    uint8_t *rom;
    uint32_t rom_size;
    uint8_t save[0x20000];
    SaveChip sv;
    bool intr_wait_pending;     /* BIOS IntrWait 대기 중 */

    DmaChannel dma[4];
    Timer timer[4];

    uint16_t keys_pressed;      /* 1 = 눌림 (KEYINPUT 은 반대로 0 = 눌림) */

    /* 화면 */
    uint32_t line_cycles;
    uint16_t vcount;
    uint32_t framebuffer[SCREEN_W * SCREEN_H]; /* 0x00RRGGBB */
    int32_t affine_ref[2][2];   /* BG2/BG3 내부 기준점 (x, y) */
    bool affine_reload[2];
    uint32_t bios_latch;       /* BIOS 읽기 보호용: 마지막으로 가져온 BIOS 명령 */
    uint64_t frame;
    uint64_t cycles;
};

/* bus.c */
FILE *gba_fopen(const char *path_utf8, const char *mode); /* 윈도우에서도 한글 경로(UTF-8)가 열리는 fopen */
void gba_init(GBA *g);
bool gba_load_rom(GBA *g, const char *path);
bool gba_load_bios(GBA *g, const char *path);
void gba_reset(GBA *g);
void gba_run_frame(GBA *g);
uint8_t bus_read8(GBA *g, uint32_t addr);
uint16_t bus_read16(GBA *g, uint32_t addr);
uint32_t bus_read32(GBA *g, uint32_t addr);
void bus_write8(GBA *g, uint32_t addr, uint8_t v);
void bus_write16(GBA *g, uint32_t addr, uint16_t v);
void bus_write32(GBA *g, uint32_t addr, uint32_t v);
void gba_request_irq(GBA *g, uint16_t bits);
void gba_set_key(GBA *g, int key, bool pressed);
uint16_t io_get16(GBA *g, uint32_t off);
void dma_on_event(GBA *g, int timing); /* 1=VBlank, 2=HBlank */
int gba_save_size(GBA *g);
bool gba_save_state_file(GBA *g, const char *path);
bool gba_load_state_file(GBA *g, const char *path);

/* cpu.c */
void cpu_reset(GBA *g, bool skip_bios);
int cpu_step(GBA *g);                    /* 실행한 사이클 수(근사) 반환 */
void cpu_check_irq(GBA *g);
void cpu_set_mode(Cpu *c, uint32_t mode);

/* ppu.c */
void ppu_render_line(GBA *g, int line);

/* png.c */
bool png_write_rgb(const char *path, const uint32_t *pixels, int w, int h);

#endif
