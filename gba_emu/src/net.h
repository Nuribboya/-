/* 이 컴퓨터 안에서만 접속되는, 기다리지 않는(논블로킹) TCP 소켓 도우미. ai_link.c 와 screen.c 가 같이 쓴다. */
#ifndef NET_H
#define NET_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
typedef SOCKET sock_t;
#define BAD_SOCK INVALID_SOCKET
#define close_sock closesocket
static inline void set_nonblock(sock_t s) { u_long on = 1; ioctlsocket(s, FIONBIO, &on); }
static inline bool would_block(void) { return WSAGetLastError() == WSAEWOULDBLOCK; }
#else
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
typedef int sock_t;
#define BAD_SOCK (-1)
#define close_sock close
static inline void set_nonblock(sock_t s) { fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK); }
static inline bool would_block(void) { return errno == EAGAIN || errno == EWOULDBLOCK; }
#endif

#ifndef MSG_NOSIGNAL /* 리눅스: 끊긴 상대에게 보내도 프로그램이 죽지 않게 */
#define MSG_NOSIGNAL 0
#endif

static inline sock_t listen_local(int port) {
#ifdef _WIN32
    static bool wsa = false;
    if (!wsa) { WSADATA d; WSAStartup(MAKEWORD(2, 2), &d); wsa = true; }
#endif
    sock_t s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == BAD_SOCK) return BAD_SOCK;
    int on = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, (const char *)&on, sizeof on);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((uint16_t)port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); /* 이 컴퓨터 안에서만 접속 가능 */
    if (bind(s, (struct sockaddr *)&a, sizeof a) != 0 || listen(s, 1) != 0) {
        close_sock(s);
        return BAD_SOCK;
    }
    set_nonblock(s);
    return s;
}

/* 짧은 응답을 다 보낼 때까지 조금 재시도. 상대가 바로 읽으므로 보통 한 번에 나간다 */
static inline bool send_all(sock_t s, const char *p, size_t n) {
    for (int tries = 0; n && tries < 1000; tries++) {
        long w = send(s, p, (int)n, MSG_NOSIGNAL);
        if (w > 0) { p += w; n -= (size_t)w; }
        else if (!would_block()) break;
    }
    return n == 0;
}

#endif
