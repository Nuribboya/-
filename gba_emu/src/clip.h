/* 하이라이트 녹화: 게임마다 최근 화면을 메모리에 계속 담아 두고(초당 30장), AI 가 CLIP 을 보내면
 * 지나간 N 초를 파일로 쓴다. 바뀐 점만 저장하므로 보통 게임당 수 MB, 아무리 커도 CLIP_MAX_BYTES 까지.
 *
 * 파일(.gbclip, 리틀 엔디언): "GBCLIP1\0", u32 너비, 높이, 초당 장수, 장수,
 *   장마다 u32 길이 (맨 위 비트 = 앞 장과 상관없는 첫 장) + { u16 건너뛸 점, u16 새 점 개수, u16 RGB555 x 개수 }...
 */
#ifndef CLIP_H
#define CLIP_H
#include "gba.h"

#define CLIP_FPS 30
#define CLIP_SECONDS 120
#define CLIP_MAX_BYTES (48u << 20)

typedef struct Clip Clip;
Clip *clip_new(int w, int h);
void clip_free(Clip *c);
void clip_add(Clip *c, const uint32_t *framebuffer);
/* 최근 seconds 초를 path 에 쓴다. 쓴 장수 (실패하면 -1) */
int clip_write(const Clip *c, int seconds, const char *path);
#endif
