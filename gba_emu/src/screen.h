/* 방송 화면 합성기: 바깥 프로그램(pokemon_ai 의 show.py)이 TCP 로 방송 화면을 꾸민다.
 * 게임 화면을 놓을 자리와 그림(글자, 순위판, 배너 등)을 받아서 합쳐 그리기만 한다. 무엇을 어떻게 보여 줄지는
 * 전부 파이썬 쪽이 정하므로, 방송 화면을 고칠 때 이 프로그램(exe)을 다시 만들 필요가 없다.
 *
 * 포트: AI 포트 시작 번호 - 1 (기본 8887). 이 컴퓨터 안에서만, 한 번에 한 프로그램만 접속.
 * (같은 포트로 세로 방송 페이지가 게임 그림만 받아 가는 길은 feed.h)
 * 한 줄 명령 (IMAGE 는 그 줄 바로 뒤에 날 바이트가 붙는다). 첫 명령은 HELLO 여야 하고, 아니면 끊는다:
 *   HELLO                                            -> OK gbaemu-screen 1
 *   STATE                                            -> OK {json}   게임마다 연결/정지/자막, 고른 게임, 켜고 끈 것들
 *   READ <게임> <hex주소> <길이>                      -> OK <hex>    그림 등을 ROM 에서 읽을 때
 *   CANVAS <화면> <w> <h> <RRGGBB>                    -> OK   그림판 크기와 배경. 창 크기에 맞춰 통째로 확대/축소된다
 *   VIEW <화면> <게임> <x> <y> <w> <h> <z> <ms> [sx sy sw sh]  -> OK   게임 화면을 이 자리로 ms 동안 옮긴다 (w=0 숨김)
 *   IMAGE <화면> <id> <x> <y> <w> <h> <z> <ms> <바이트수>      -> OK   BGRA 그림. 처음이면 ms 동안 서서히 나타난다.
 *        같은 id 를 다시 보내면 그림만 바뀐다. 자리가 가던 곳(MOVE 의 목적지)과 같으면 움직임도 이어진다
 *   MOVE <화면> <id> <x> <y> <w> <h> <ms>             -> OK   그림을 옮긴다 (w=0 이면 원래 크기)
 *   DROP <화면> <id 또는 *> <ms>                      -> OK   ms 동안 서서히 지운다
 *   OPEN <화면> <창w> <창h> <제목>                     -> OK   두 번째 창 (세로 방송용)
 *   CLOSE <화면>                                      -> OK
 *   MUSIC <ms> <처음부터 0/1> <파일 또는 ->           -> OK   반복곡을 ms 동안 바꿔 튼다. 같은 곡이면 그대로 (sound.h)
 *   SAY <파일>                                        -> OK   AI 의 목소리 한마디. 그동안 음악과 효과음은 작아진다 (T 키로 끔)
 *   SFX <파일>                                        -> OK   효과음 한 번. 그동안 음악은 작아진다
 *   SHOT <화면> <경로>                                -> OK   지금 그림판을 PNG 로
 * z 가 작은 것부터 그린다. 연결이 끊기고 SCREEN_GRACE 가 지나면 원래 화면(바둑판 + 자막)으로 돌아간다.
 */
#ifndef SCREEN_LINK_H
#define SCREEN_LINK_H

#include "ai_link.h"

#include <SDL.h>

#define SCREEN_MAX_GAMES 16
#define SCREEN_GRACE 20000 /* ms */

/* 본 프로그램이 매 프레임 채워서 넘긴다 */
typedef struct {
    int ngames;
    GBA *gba[SCREEN_MAX_GAMES];
    const AiCaption *cap[SCREEN_MAX_GAMES];
    bool connected[SCREEN_MAX_GAMES], paused[SCREEN_MAX_GAMES];
    int focus;        /* 사람이 고른 게임 */
    bool focus_frame; /* 방금 골라서 테두리를 잠깐 보여 줄 때 */
    bool fixed;       /* C 키: 카메라를 고른 게임에 고정 */
    bool show;        /* V 키: 이 방송 화면을 쓸지 */
    bool meter, captions;
    int speed;
} ScreenState;

bool screen_listen(int port);
void screen_attach(SDL_Window *win, SDL_Renderer *ren); /* 화면 0 = 본 창 */
void screen_poll(const ScreenState *st);                /* 게임 스레드가 쉬는 동안 호출 */
bool screen_ready(const ScreenState *st);               /* 지금 본 창을 이걸로 그릴 차례인가 */
void screen_draw(const ScreenState *st);                /* 본 창 (Present 는 부르는 쪽이) */
void screen_draw_others(const ScreenState *st);         /* 두 번째 창 (Present 까지) */
int screen_game_at(int x, int y);                       /* 본 창의 픽셀 -> 게임 번호, 없으면 -1 */
bool screen_event(const SDL_Event *e);                  /* 두 번째 창의 일이면 처리하고 true */
void screen_shutdown(void);

#endif
