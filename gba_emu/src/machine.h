/* 게임기 고르기: 창, AI 연결, 방송 화면은 GBA 인지 DS 인지 몰라도 된다.
 * ROM 확장자가 .nds 면 DS 엔진(ds.h), 아니면 우리 GBA 코어(gba.h)가 돈다.
 * GBA 구조체는 상태 저장 파일에 그대로 쓰이므로 칸을 늘리지 않는다. DS 는 옆에 있는 표로 찾는다 (ds_of). */
#ifndef MACHINE_H
#define MACHINE_H

#include "ds.h"
#include "gba.h"

#define MACHINE_KEYS 12            /* GBA 는 앞의 10개만 쓴다 */
#define MACHINE_MAX_PIXELS (DS_W * DS_H)

typedef struct { int x, y; } Touch; /* x < 0 = 손을 뗀 것 */

bool machine_rom_name(const char *name);                    /* 열 수 있는 확장자인가 (.gba, DS 를 넣어 만들었으면 .nds) */
bool machine_is_ds(const GBA *g);
bool machine_open(GBA *g, const char *rom, const char *bios, const char *sav_path); /* 세이브까지 읽는다 */
void machine_close(GBA *g);
void machine_reset(GBA *g);
void machine_run_frame(GBA *g, uint16_t keys, Touch touch);
uint8_t machine_read8(GBA *g, uint32_t addr);
const uint32_t *machine_screen(const GBA *g, int *w, int *h);
void machine_code(const GBA *g, char out[16]);              /* "AGB-BPEE", "NTR-CPUE" */
void machine_title(const GBA *g, char out[13]);
uint8_t *machine_save_data(GBA *g, uint32_t *size);         /* 배터리 세이브. 없으면 size 0 */
bool machine_save_state_file(GBA *g, const char *path);
bool machine_load_state_file(GBA *g, const char *path);

#endif
