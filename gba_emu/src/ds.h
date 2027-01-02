/* DS 엔진 연결 (C 에서 부르는 쪽). 실제 엔진은 melonDS 라이브러리이고, 그 소스는 고치지 않고 그대로 링크한다 (ds_core.cpp).
 * WITH_DS 없이 만들면 DS 부분이 통째로 빠지고 예전과 같은 GBA 전용 프로그램이 된다.
 *
 * 화면: 위 화면과 아래 화면을 세로로 붙인 256 x 384 그림 (0x00RRGGBB)
 * 키: KEY_A..KEY_L (gba.h) 에 KEY_X, KEY_Y 가 더 있다
 */
#ifndef DS_ENGINE_H
#define DS_ENGINE_H

#include <stdbool.h>
#include <stdint.h>

#define DS_W 256
#define DS_SCREEN_H 192
#define DS_H (DS_SCREEN_H * 2)
#define KEY_X 10
#define KEY_Y 11

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Ds Ds;

/* rom 은 복사해 쓴다. save 는 없으면 NULL */
Ds *ds_open(const uint8_t *rom, uint32_t rom_size, const uint8_t *save, uint32_t save_size);
void ds_close(Ds *d);
void ds_reset(Ds *d);
void ds_run_frame(Ds *d, uint16_t keys, int touch_x, int touch_y); /* touch_x < 0 이면 손을 뗀 것. 아래 화면 기준 */
const uint32_t *ds_screen(const Ds *d);
/* 배틀 계산 등에 쓰는 읽기: 메인 램 (0x02000000~) 과 그 거울만. 장치 레지스터는 읽기만 해도 상태가 변해서 0 을 준다 */
uint8_t ds_read8(Ds *d, uint32_t addr);
uint8_t *ds_save_data(Ds *d, uint32_t *size);
uint8_t *ds_state_make(Ds *d, uint32_t *size); /* free() 로 돌려준다 */
bool ds_state_load(Ds *d, const uint8_t *data, uint32_t size);

#ifdef __cplusplus
}
#endif
#endif
