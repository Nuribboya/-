/* AI 연결 서버 (ai_link.h 참고). 블로킹 없는 소켓을 메인 루프에서 매 프레임 확인한다. */
#include "ai_link.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
typedef SOCKET sock_t;
#define BAD_SOCK INVALID_SOCKET
#define close_sock closesocket
static void set_nonblock(sock_t s) { u_long on = 1; ioctlsocket(s, FIONBIO, &on); }
static bool would_block(void) { return WSAGetLastError() == WSAEWOULDBLOCK; }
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
static void set_nonblock(sock_t s) { fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK); }
static bool would_block(void) { return errno == EAGAIN || errno == EWOULDBLOCK; }
#endif

struct AiLink {
    sock_t server, client;
    int port;
    char buf[8192];
    size_t len;
    bool pending; /* PRESS/WAIT 가 끝나기를 기다리는 중 */
};

static AiMeter g_meter;
AiMeter *ai_meter(void) { return &g_meter; }

static const char *key_names[] = {"A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L"};

AiLink *ai_link_open(int port) {
#ifdef _WIN32
    static bool wsa = false;
    if (!wsa) { WSADATA d; WSAStartup(MAKEWORD(2, 2), &d); wsa = true; }
#endif
    sock_t s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == BAD_SOCK) return NULL;
    int on = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, (const char *)&on, sizeof on);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((uint16_t)port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); /* 이 컴퓨터 안에서만 접속 가능 */
    if (bind(s, (struct sockaddr *)&a, sizeof a) != 0 || listen(s, 1) != 0) {
        close_sock(s);
        return NULL;
    }
    set_nonblock(s);
    AiLink *l = calloc(1, sizeof *l);
    l->server = s;
    l->client = BAD_SOCK;
    l->port = port;
    return l;
}

void ai_link_close(AiLink *l) {
    if (!l) return;
    if (l->client != BAD_SOCK) close_sock(l->client);
    close_sock(l->server);
    free(l);
}

bool ai_link_connected(AiLink *l) { return l && l->client != BAD_SOCK; }

static void reply(AiLink *l, const char *msg) {
    if (l->client == BAD_SOCK) return;
    size_t n = strlen(msg);
    /* 응답은 짧고 상대가 바로 읽으므로 보통 한 번에 다 나간다. 남으면 조금 재시도 */
    for (int tries = 0; n && tries < 1000; tries++) {
        long w = send(l->client, msg, (int)n, 0);
        if (w > 0) { msg += w; n -= (size_t)w; }
        else if (!would_block()) break;
    }
    send(l->client, "\n", 1, 0);
}

static void drop_client(AiLink *l, AiInput *in) {
    close_sock(l->client);
    l->client = BAD_SOCK;
    l->len = 0;
    l->pending = false;
    *in = (AiInput){0};
    printf("[AI:%d] 연결 끊김\n", l->port);
}

static bool parse_keys(const char *spec, uint16_t *mask) {
    *mask = 0;
    char tmp[64];
    snprintf(tmp, sizeof tmp, "%s", spec);
    for (char *tok = strtok(tmp, "+"); tok; tok = strtok(NULL, "+")) {
        int k = -1;
        for (int i = 0; i < 10; i++)
            if (!strcmp(tok, key_names[i])) k = i;
        if (k < 0) return false;
        *mask |= (uint16_t)(1u << k);
    }
    return *mask != 0;
}

/* 자막에는 출력 가능한 ASCII 만 (글꼴이 영문 전용) */
static void set_caption_text(char *dst, size_t n, const char *src) {
    size_t j = 0;
    bool space = false;
    for (const unsigned char *p = (const unsigned char *)src; *p && j + 1 < n; p++) {
        unsigned char ch = *p;
        if (ch < 32 || ch > 126) ch = (ch >= 0x80) ? 0 : ' ';
        if (!ch) continue;
        if (ch == ' ') { if (space || j == 0) continue; space = true; }
        else space = false;
        dst[j++] = (char)ch;
    }
    while (j && dst[j - 1] == ' ') j--;
    dst[j] = 0;
}

static void handle(AiLink *l, GBA *g, AiInput *in, AiCaption *cap, const Clip *clip, const char *state_base, char *line) {
    char cmd[16] = {0}, a1[1024] = {0};
    char *rest = line;
    while (*rest == ' ') rest++;
    int n = 0;
    sscanf(rest, "%15s%n", cmd, &n);
    rest += n;
    while (*rest == ' ') rest++;
    for (char *p = cmd; *p; p++) if (*p >= 'a' && *p <= 'z') *p -= 32;

    if (!strcmp(cmd, "PING")) { reply(l, "PONG"); return; }
    if (!strcmp(cmd, "METER")) {
        double ct, cm, dt, dm;
        if (sscanf(rest, "%lf %lf %lf %lf", &ct, &cm, &dt, &dm) != 4) { reply(l, "ERR usage: METER ct cm dt dm |last|message"); return; }
        g_meter.cost_today = ct; g_meter.cost_month = cm; g_meter.fund_today = dt; g_meter.fund_month = dm;
        g_meter.last[0] = g_meter.message[0] = 0;
        char *p1 = strchr(rest, '|');
        if (p1) {
            char *p2 = strchr(p1 + 1, '|');
            if (p2) {
                *p2 = 0;
                set_caption_text(g_meter.last, sizeof g_meter.last, p1 + 1);
                set_caption_text(g_meter.message, sizeof g_meter.message, p2 + 1);
            }
        }
        g_meter.valid = true;
        g_meter.version++;
        reply(l, "OK");
        return;
    }
    if (!strcmp(cmd, "WHO") || !strcmp(cmd, "THINK") || !strcmp(cmd, "SAY") || !strcmp(cmd, "ACT")) {
        if (cap) {
            if (cmd[0] == 'W') set_caption_text(cap->who, sizeof cap->who, rest);
            else if (cmd[0] == 'T') cap->thinking = true;
            else if (cmd[0] == 'S') { set_caption_text(cap->thought, sizeof cap->thought, rest); cap->thinking = false; }
            else { set_caption_text(cap->action, sizeof cap->action, rest); cap->thinking = false; }
            cap->version++;
        }
        reply(l, "OK");
        return;
    }
    if (!strcmp(cmd, "CODE")) {
        char out[16] = "OK AGB-";
        for (int i = 0; i < 4; i++) out[7 + i] = (0xAC + i < (int)g->rom_size) ? (char)g->rom[0xAC + i] : '?';
        reply(l, out);
        return;
    }
    if (!strcmp(cmd, "READ")) {
        unsigned addr, len;
        if (sscanf(rest, "%x %u", &addr, &len) != 2 || len > 0x10000) { reply(l, "ERR usage: READ <hexaddr> <len>"); return; }
        char *out = malloc(4 + len * 2 + 1);
        strcpy(out, "OK ");
        static const char hx[] = "0123456789abcdef";
        for (unsigned i = 0; i < len; i++) {
            uint8_t b = bus_read8(g, addr + i);
            out[3 + i * 2] = hx[b >> 4];
            out[4 + i * 2] = hx[b & 15];
        }
        out[3 + len * 2] = 0;
        reply(l, out);
        free(out);
        return;
    }
    if (!strcmp(cmd, "SHOT")) {
        if (!*rest) { reply(l, "ERR usage: SHOT <path>"); return; }
        reply(l, png_write_rgb(rest, g->framebuffer, SCREEN_W, SCREEN_H) ? "OK" : "ERR cannot write png");
        return;
    }
    if (!strcmp(cmd, "CLIP")) {
        int secs = 0, used = 0;
        if (sscanf(rest, "%d %n", &secs, &used) != 1 || secs < 1 || !rest[used]) { reply(l, "ERR usage: CLIP <seconds> <path>"); return; }
        int frames = clip_write(clip, secs, rest + used);
        char out[32];
        snprintf(out, sizeof out, "OK %d", frames);
        reply(l, frames < 0 ? "ERR cannot write clip" : out);
        return;
    }
    if (!strcmp(cmd, "PRESS")) {
        int hold, wait;
        uint16_t mask;
        if (sscanf(rest, "%63s %d %d", a1, &hold, &wait) != 3) { reply(l, "ERR usage: PRESS <KEY+KEY> <hold> <wait>"); return; }
        for (char *p = a1; *p; p++) if (*p >= 'a' && *p <= 'z') *p -= 32;
        if (!parse_keys(a1, &mask)) { reply(l, "ERR unknown key"); return; }
        *in = (AiInput){mask, hold < 0 ? 0 : hold, wait < 0 ? 0 : wait, true, false};
        l->pending = true;
        return;
    }
    if (!strcmp(cmd, "WAIT")) {
        int wait;
        if (sscanf(rest, "%d", &wait) != 1) { reply(l, "ERR usage: WAIT <frames>"); return; }
        *in = (AiInput){0, 0, wait < 0 ? 0 : wait, true, false};
        l->pending = true;
        return;
    }
    if (!strcmp(cmd, "SAVE") || !strcmp(cmd, "LOAD")) {
        int slot = atoi(rest);
        char path[1200];
        snprintf(path, sizeof path, "%s.slot%d.state", state_base, slot);
        bool ok = cmd[0] == 'S' ? gba_save_state_file(g, path) : gba_load_state_file(g, path);
        reply(l, ok ? "OK" : "ERR state file");
        return;
    }
    reply(l, "ERR unknown command");
}

void ai_link_poll(AiLink *l, GBA *g, AiInput *in, AiCaption *cap, const Clip *clip, const char *state_base) {
    if (!l) return;
    if (l->client == BAD_SOCK) {
        sock_t c = accept(l->server, NULL, NULL);
        if (c == BAD_SOCK) return;
        set_nonblock(c);
        l->client = c;
        l->len = 0;
        l->pending = false;
        printf("[AI:%d] AI 접속\n", l->port);
    }
    /* 받은 데이터 모으기 */
    for (;;) {
        if (l->len >= sizeof l->buf - 1) { drop_client(l, in); return; }
        long r = recv(l->client, l->buf + l->len, (int)(sizeof l->buf - 1 - l->len), 0);
        if (r > 0) { l->len += (size_t)r; continue; }
        if (r == 0 || !would_block()) { drop_client(l, in); return; }
        break;
    }
    if (l->pending && in->finished) {
        in->finished = false;
        l->pending = false;
        reply(l, "OK");
    }
    /* 대기 중인 PRESS 가 없을 때만 다음 줄을 처리 (명령 순서 보장) */
    while (!l->pending) {
        char *nl = memchr(l->buf, '\n', l->len);
        if (!nl) break;
        *nl = 0;
        if (nl > l->buf && nl[-1] == '\r') nl[-1] = 0;
        handle(l, g, in, cap, clip, state_base, l->buf);
        size_t used = (size_t)(nl - l->buf) + 1;
        memmove(l->buf, l->buf + used, l->len - used);
        l->len -= used;
    }
}

uint16_t ai_input_frame(AiInput *in) {
    if (!in->active) return 0;
    uint16_t keys = 0;
    if (in->hold > 0) { keys = in->mask; in->hold--; }
    else if (in->wait > 0) in->wait--;
    if (in->hold == 0 && in->wait == 0) { in->active = false; in->finished = true; }
    return keys;
}
