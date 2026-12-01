/* AI 연결: 게임마다 TCP 포트를 하나 열고, pokemon_ai 의 mGBA 브리지(mgba_bridge.lua)와 같은
 * 한 줄 명령 규칙으로 버튼 입력/메모리 읽기/스크린샷/상태 저장을 받는다.
 *
 *   PING                         -> PONG
 *   CODE                         -> OK AGB-XXXX   (ROM 헤더의 게임 코드)
 *   READ <hex주소> <길이>         -> OK <hex데이터>
 *   SHOT <파일경로>               -> OK            (PNG 저장)
 *   PRESS <키+키> <누름> <대기>   -> OK            (프레임 단위, 끝난 뒤 응답)
 *   WAIT <프레임>                 -> OK
 *   SAVE <슬롯> / LOAD <슬롯>     -> OK
 */
#ifndef AI_LINK_H
#define AI_LINK_H

#include "gba.h"

/* 게임 스레드가 프레임마다 읽는 AI 입력 (PRESS/WAIT 진행 상태) */
typedef struct {
    uint16_t mask;     /* 누르고 있을 키 비트 (KEY_A = bit0 ...) */
    int hold, wait;    /* 남은 누름/대기 프레임 */
    bool active;       /* 진행 중 */
    bool finished;     /* 방금 끝남 -> 메인 스레드가 OK 응답 */
} AiInput;

typedef struct AiLink AiLink;

AiLink *ai_link_open(int port);
void ai_link_close(AiLink *l);
bool ai_link_connected(AiLink *l);

/* 메인 스레드에서, 게임 스레드가 쉬고 있을 때 호출: 접속 받기, 명령 처리, 끝난 PRESS 에 응답 */
void ai_link_poll(AiLink *l, GBA *g, AiInput *in, const char *state_base);

/* 게임 스레드에서 프레임마다: 이번 프레임에 AI 가 누를 키 마스크를 돌려주고 카운터를 진행 */
uint16_t ai_input_frame(AiInput *in);

#endif
