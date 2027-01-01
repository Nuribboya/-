/* 게임 화면 나눠 주기: 세로 방송 페이지가 네 게임의 그림을 계속 받아 간다. 보기만 할 수 있고 명령은 못 한다.
 *
 * 페이지는 파이썬(pokemon_ai/show_web.py)이 만들고, 방송 프로그램의 브라우저 소스가 띄운다.
 * 화면 포트(screen.h)로 이렇게 물어 오면 끊길 때까지 묶음을 흘려보낸다:
 *   GET /frames?fps=30 HTTP/1.1    (머리말에 Origin: http://127.0.0.1:번호 또는 http://localhost:번호 가 있어야 한다)
 * 묶음 하나 = 머리말 16바이트 + 바뀐 게임마다 240 x 160 점 x 2바이트 (작은 자리부터, RGB 5비트씩):
 *   "GBF1" | 게임 수 (1) | 0 (1) | 바뀐 게임 비트 (2) | 멈춘 게임 비트 (2) | 0 (2) | 뒤에 오는 바이트 수 (4)
 * 받는 쪽이 느리면 그 사이 장면은 건너뛴다. 바뀐 게 없으면 1초에 한 번 머리말만 보낸다.
 */
#ifndef FEED_H
#define FEED_H

#include "net.h"
#include "screen.h"

bool feed_start(sock_t s, const char *request); /* 받아 줄 요청이면 이 소켓을 맡는다. 아니면 false (소켓은 부른 쪽 것) */
void feed_poll(const ScreenState *st);
int feed_count(void);
void feed_shutdown(void);

#endif
