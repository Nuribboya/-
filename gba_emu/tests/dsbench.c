/* DS 엔진 점검과 속도 재기: 게임 n 개를 각자 스레드에서 실제 속도 (초당 59.8장) 로 돌리고, 한 장을 만드는 데 걸린 시간과
 * 늦은 장 (16.7ms 를 넘긴 것) 을 센다. 남는 시간에는 쉬므로 방송 중에 돌려도 CPU 를 다 차지하지 않는다.
 *   dsbench ROM.nds [게임 수] [몇 초] [스크린샷.png] */
#include "machine.h"

#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#include <windows.h>
#endif

#define FRAME (1.0 / 59.8261)

typedef struct { GBA *g; double seconds, busy, worst; long frames, late; } Job;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec + (double)t.tv_nsec / 1e9; }

static void rest(double s) {
    if (s <= 0) return;
#ifdef _WIN32
    Sleep((DWORD)(s * 1000));
#else
    nanosleep(&(struct timespec){0, (long)(s * 1e9)}, NULL);
#endif
}

static void *work(void *p) {
    Job *j = p;
    double start = now(), next = start;
    while (next - start < j->seconds) {
        double t = now();
        /* 제목 화면을 지나가게 2초마다 A 를 잠깐 누른다 */
        machine_run_frame(j->g, j->frames % 120 < 4 ? 1u << KEY_A : 0, (Touch){-1, -1});
        double d = now() - t;
        j->busy += d;
        if (j->frames > 30) { /* 처음 몇 장은 준비하느라 느리다 */
            if (d > j->worst) j->worst = d;
            j->late += d > FRAME;
        }
        j->frames++;
        next += FRAME;
        if (now() > next) next = now();
        else rest(next - now());
    }
    j->seconds = now() - start;
    return NULL;
}

int main(int argc, char **argv) {
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8);
    timeBeginPeriod(1);
#endif
    if (argc < 2) { fprintf(stderr, "dsbench ROM.nds [게임 수] [초] [스크린샷.png]\n"); return 2; }
    int n = argc > 2 ? atoi(argv[2]) : 1, bad = 0;
    double seconds = argc > 3 ? atof(argv[3]) : 5;
    if (n < 1 || n > 8) return 2;
    Job jobs[8] = {0};
    pthread_t th[8];
    for (int i = 0; i < n; i++) {
        jobs[i] = (Job){.g = calloc(1, sizeof(GBA)), .seconds = seconds};
        if (!machine_open(jobs[i].g, argv[1], NULL, "")) { fprintf(stderr, "ROM 을 열 수 없습니다\n"); return 1; }
    }
    char code[16];
    machine_code(jobs[0].g, code);
    for (int i = 0; i < n; i++) pthread_create(&th[i], NULL, work, &jobs[i]);
    for (int i = 0; i < n; i++) pthread_join(th[i], NULL);
    for (int i = 0; i < n; i++)
        printf("게임%d %s: 초당 %.1f장, 한 장에 평균 %.1fms (여유 %.1f배), 가장 느린 장 %.1fms, 늦은 장 %ld / %ld\n", i + 1, code,
               (double)jobs[i].frames / jobs[i].seconds, jobs[i].busy / (double)jobs[i].frames * 1000,
               FRAME * (double)jobs[i].frames / jobs[i].busy, jobs[i].worst * 1000, jobs[i].late, jobs[i].frames);
    int w, h;
    const uint32_t *fb = machine_screen(jobs[0].g, &w, &h);
    if (argc > 4) png_write_rgb(argv[4], fb, w, h);
    /* 상태 저장: 저장 -> 60장 -> 불러오기 -> 60장을 두 번 해서 램과 화면이 똑같은지 */
    uint8_t *ram[2];
    uint32_t *pic[2];
    if (!machine_save_state_file(jobs[0].g, "dsbench.state")) { printf("상태 저장 실패\n"); return 1; }
    for (int k = 0; k < 2; k++) {
        if (!machine_load_state_file(jobs[0].g, "dsbench.state")) { printf("상태 불러오기 실패\n"); return 1; }
        for (int i = 0; i < 60; i++) machine_run_frame(jobs[0].g, 0, (Touch){-1, -1});
        ram[k] = malloc(0x400000);
        pic[k] = malloc((size_t)(w * h) * 4);
        for (uint32_t a = 0; a < 0x400000; a++) ram[k][a] = machine_read8(jobs[0].g, 0x02000000 + a);
        memcpy(pic[k], machine_screen(jobs[0].g, &w, &h), (size_t)(w * h) * 4);
    }
    bad = memcmp(ram[0], ram[1], 0x400000) || memcmp(pic[0], pic[1], (size_t)(w * h) * 4);
    printf("상태 저장과 불러오기: %s\n", bad ? "다르다" : "같다");
    remove("dsbench.state");
    for (int i = 0; i < n; i++) machine_close(jobs[i].g);
    return bad;
}
