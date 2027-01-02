/* AI 연결: 게임마다 TCP 포트를 하나 열고, pokemon_ai 의 mGBA 브리지(mgba_bridge.lua)와 같은
 * 한 줄 명령 규칙으로 버튼 입력/메모리 읽기/스크린샷/상태 저장을 받는다.
 *
 *   PING                         -> PONG
 *   CODE                         -> OK AGB-XXXX   (ROM 헤더의 게임 코드. DS 는 NTR-XXXX)
 *   READ <hex주소> <길이>         -> OK <hex데이터>
 *   SHOT <파일경로>               -> OK            (PNG 저장)
 *   PRESS <키+키> <누름> <대기>   -> OK            (프레임 단위, 끝난 뒤 응답)
 *   TOUCH <x> <y> <누름> <대기>   -> OK            (DS 아래 화면 256 x 192, 끝난 뒤 응답)
 *   WAIT <프레임>                 -> OK
 *   SAVE <슬롯> / LOAD <슬롯>     -> OK
 *   CLIP <초> <파일경로>          -> OK <장수>     (지나간 N 초의 화면을 저장, clip.h)
 * 방송 자막용 (화면 아래 자막 줄에 표시, ASCII 영문):
 *   WHO <이름>                    -> OK   누가 조작 중인지 (예: "Claude coach", "Local qwen3-vl:8b")
 *   THINK                         -> OK   "Thinking..." 표시
 *   SAY <생각>                    -> OK   AI 의 생각 한두 문장
 *   ACT <행동>                    -> OK   방금 한 행동 (예: "walk UP x3")
 *   METER <오늘비용> <이달비용> <오늘후원> <이달후원> |<마지막후원>|<문구>  -> OK  (화면 맨 위 계기판, 모든 게임 공통)
 */
#ifndef AI_LINK_H
#define AI_LINK_H

#include "machine.h"
#include "clip.h"

/* 게임 스레드가 프레임마다 읽는 AI 입력 (PRESS/WAIT 진행 상태) */
typedef struct {
    uint16_t mask;     /* 누르고 있을 키 비트 (KEY_A = bit0 ...) */
    int hold, wait;    /* 남은 누름/대기 프레임 */
    bool touching;     /* 누르는 동안 (x, y) 를 터치 (DS 아래 화면) */
    int x, y;
    bool active;       /* 진행 중 */
    bool finished;     /* 방금 끝남 -> 메인 스레드가 OK 응답 */
} AiInput;

/* 화면 자막 (메인 스레드에서만 읽고 쓴다) */
typedef struct {
    char who[48];
    char thought[400];
    char action[96];
    bool thinking;
    uint32_t version;  /* 바뀔 때마다 증가 -> 자막 그림을 다시 만든다 */
} AiCaption;

/* 방송 비용 계기판 (모든 게임 공통, 메인 스레드에서만 사용) */
typedef struct {
    bool valid;
    double cost_today, cost_month, fund_today, fund_month;
    char last[64];
    char message[160];
    uint32_t version;
} AiMeter;
AiMeter *ai_meter(void);

typedef struct AiLink AiLink;

AiLink *ai_link_open(int port);
void ai_link_close(AiLink *l);
bool ai_link_connected(AiLink *l);

/* 메인 스레드에서, 게임 스레드가 쉬고 있을 때 호출: 접속 받기, 명령 처리, 끝난 PRESS 에 응답 */
void ai_link_poll(AiLink *l, GBA *g, AiInput *in, AiCaption *cap, const Clip *clip, const char *state_base);

/* 게임 스레드에서 프레임마다: 이번 프레임에 AI 가 누를 키 마스크를 돌려주고 카운터를 진행 */
uint16_t ai_input_frame(AiInput *in, Touch *touch);

#endif
