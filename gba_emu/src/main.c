/* 명령줄 실행기 (화면 창 없이 실행).
 *
 *   gbaemu ROM.gba [옵션]
 *     --bios FILE          실제 BIOS 사용 (없으면 내장 HLE BIOS)
 *     --frames N           N 프레임 실행 (기본 60)
 *     --screenshot OUT.png 마지막 화면 저장
 *     --press F:KEY[:LEN]  F 번째 프레임부터 LEN 프레임(기본 5) 동안 KEY 누름. 여러 번 사용 가능
 *                          KEY: A B SELECT START RIGHT LEFT UP DOWN R L
 *     --save FILE          세이브 파일 불러오기/종료 시 저장
 *     --regs               종료 시 CPU 레지스터 출력
 */
#include "gba.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int gba_save_size(GBA *g); /* bus.c */

static const char *key_names[] = {"A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L"};

typedef struct { long frame, len; int key; } Press;

static int parse_key(const char *s) {
    for (int i = 0; i < 10; i++)
        if (strcmp(s, key_names[i]) == 0) return i;
    return -1;
}

static void usage(void) {
    fprintf(stderr, "사용법: gbaemu ROM.gba [--bios FILE] [--frames N] [--screenshot OUT.png] "
                    "[--press FRAME:KEY[:LEN]] [--save FILE] [--regs]\n");
}

int main(int argc, char **argv) {
    if (argc < 2) { usage(); return 2; }
    const char *rom = NULL, *bios = NULL, *shot = NULL, *save = NULL;
    long frames = 60;
    bool regs = false;
    Press presses[64];
    int npress = 0;

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (!strcmp(a, "--bios") && i + 1 < argc) bios = argv[++i];
        else if (!strcmp(a, "--frames") && i + 1 < argc) frames = strtol(argv[++i], NULL, 10);
        else if (!strcmp(a, "--screenshot") && i + 1 < argc) shot = argv[++i];
        else if (!strcmp(a, "--save") && i + 1 < argc) save = argv[++i];
        else if (!strcmp(a, "--regs")) regs = true;
        else if (!strcmp(a, "--press") && i + 1 < argc && npress < 64) {
            char buf[64], *k, *l;
            snprintf(buf, sizeof buf, "%s", argv[++i]);
            k = strchr(buf, ':');
            if (!k) { usage(); return 2; }
            *k++ = 0;
            l = strchr(k, ':');
            if (l) *l++ = 0;
            int key = parse_key(k);
            if (key < 0) { fprintf(stderr, "알 수 없는 키: %s\n", k); return 2; }
            presses[npress++] = (Press){strtol(buf, NULL, 10), l ? strtol(l, NULL, 10) : 5, key};
        } else if (a[0] != '-' && !rom) rom = a;
        else { usage(); return 2; }
    }
    if (!rom) { usage(); return 2; }

    static GBA g; /* 크기가 커서 정적 할당 */
    gba_init(&g);
    if (!gba_load_rom(&g, rom)) { fprintf(stderr, "ROM 을 열 수 없습니다: %s\n", rom); return 1; }
    if (bios && !gba_load_bios(&g, bios)) { fprintf(stderr, "BIOS 를 열 수 없습니다(16KB 여야 함): %s\n", bios); return 1; }
    if (save) {
        FILE *f = fopen(save, "rb");
        if (f) { size_t n = fread(g.save, 1, sizeof g.save, f); (void)n; fclose(f); }
    }
    gba_reset(&g);

    for (long f = 0; f < frames; f++) {
        for (int k = 0; k < 10; k++) gba_set_key(&g, k, false);
        for (int p = 0; p < npress; p++)
            if (f >= presses[p].frame && f < presses[p].frame + presses[p].len) gba_set_key(&g, presses[p].key, true);
        gba_run_frame(&g);
    }

    if (shot && !png_write_rgb(shot, g.framebuffer, SCREEN_W, SCREEN_H)) {
        fprintf(stderr, "스크린샷 저장 실패: %s\n", shot);
        return 1;
    }
    if (save && gba_save_size(&g)) {
        FILE *f = fopen(save, "wb");
        if (f) { fwrite(g.save, 1, (size_t)gba_save_size(&g), f); fclose(f); }
    }
    if (regs) {
        for (int i = 0; i < 16; i++) printf("r%d=%08X%s", i, g.cpu.r[i], i % 4 == 3 ? "\n" : " ");
        printf("cpsr=%08X frames=%llu instructions=%llu\n", g.cpu.cpsr,
               (unsigned long long)g.frame, (unsigned long long)g.cpu.instructions);
    }
    return 0;
}
