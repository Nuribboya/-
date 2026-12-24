#include "sound.h"
#include "gba.h"

#include <SDL.h>
#include <stdio.h>
#include <string.h>

#define STB_VORBIS_NO_PUSHDATA_API
#define STB_VORBIS_NO_STDIO
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wall"
#pragma GCC diagnostic ignored "-Wextra"
#pragma GCC diagnostic ignored "-Wunused-value"
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wmaybe-uninitialized"
#include "stb_vorbis.c"
#pragma GCC diagnostic pop

#define RATE 44100
#define CHUNK 1024
#define TRACKS 4      /* 갖고 있는 반복곡 수: 평소 곡은 보스전 동안 멈춰 있다가 그 자리에서 이어진다 */
#define EFFECTS 2
#define DUCK 0.35f    /* 효과음이 나는 동안 음악 크기 */
#define HUSH 0.4f     /* 말하는 동안 효과음 크기 */
#define TALK 1.5f     /* 목소리는 음악보다 이만큼 크게 */
#define RETRY 5000    /* ms: 소리 장치를 못 열었을 때 다시 해 보는 간격 */
#define MAX_FILE (32 << 20)

typedef struct {
    char path[1024];
    void *file;
    stb_vorbis *v;
    float gain, to, step;
    uint32_t used;
} Voice;

static Voice tracks[TRACKS], effects[EFFECTS], talk; /* talk = AI 의 목소리. 한 번에 한 마디 */
static int current = -1; /* 지금 트는 곡 */
static SDL_AudioDeviceID dev;
static uint32_t tried_at;
static bool tried, muted, talk_off;
static int volume = 60; /* % */
static float duck = 1, hush = 1, master, talk_master;
static char settings[4200];

/* ---- 소리 스레드 ------------------------------------------------------------ */
/* n 프레임을 채운다. 반복곡은 끝나면 처음으로 이어지고, 효과음은 끝나면 모자라게 돌려준다 */
static float clamp1(float x) { return x < -1 ? -1 : x > 1 ? 1 : x; }

static int fill(Voice *v, float *out, int n, bool loop) {
    int got = 0, empty = 0;
    while (got < n && empty < 2) {
        int k = stb_vorbis_get_samples_float_interleaved(v->v, 2, out + got * 2, (n - got) * 2);
        got += k;
        empty = k ? 0 : empty + 1;
        if (got < n && k == 0) {
            if (!loop) break;
            stb_vorbis_seek_start(v->v);
        }
    }
    memset(out + got * 2, 0, (size_t)(n - got) * 2 * sizeof *out);
    return got;
}

static void SDLCALL play(void *user, Uint8 *stream, int bytes) {
    static float mix[CHUNK * 2], part[CHUNK * 2], said[CHUNK * 2];
    int16_t *out = (int16_t *)stream;
    int left = bytes / 4;
    while (left > 0) {
        int n = left < CHUNK ? left : CHUNK;
        memset(mix, 0, sizeof mix);
        bool busy = talk.v && !talk_off;
        for (int e = 0; e < EFFECTS; e++) busy |= effects[e].v != NULL;
        float to = busy ? DUCK : 1, step = 1.0f / (RATE * (busy ? 0.08f : 0.9f)), d0 = duck;
        for (int i = 0; i < TRACKS; i++) {
            Voice *v = &tracks[i];
            if (!v->v || (v->gain == 0 && v->to == 0)) continue; /* 멈춰 둔 곡 */
            fill(v, part, n, true);
            float d = d0;
            for (int k = 0; k < n; k++) {
                v->gain = v->gain < v->to ? SDL_min(v->to, v->gain + v->step) : SDL_max(v->to, v->gain - v->step);
                d = d < to ? SDL_min(to, d + step) : SDL_max(to, d - step);
                mix[k * 2] += part[k * 2] * v->gain * d;
                mix[k * 2 + 1] += part[k * 2 + 1] * v->gain * d;
            }
        }
        duck = duck < to ? SDL_min(to, duck + step * n) : SDL_max(to, duck - step * n);
        hush += ((talk.v && !talk_off ? HUSH : 1) - hush) * n / (RATE * 0.06f); /* 말하는 동안 효과음도 작게 */
        for (int e = 0; e < EFFECTS; e++) {
            Voice *v = &effects[e];
            if (!v->v) continue;
            int got = fill(v, part, n, false);
            for (int k = 0; k < got * 2; k++) mix[k] += part[k] * hush;
            if (got < n) { stb_vorbis_close(v->v); v->v = NULL; }
        }
        memset(said, 0, sizeof said);
        if (talk.v && fill(&talk, said, n, false) < n) { stb_vorbis_close(talk.v); talk.v = NULL; }
        float want = muted ? 0 : volume / 100.0f;
        float speak = talk_off ? 0 : SDL_min(1, volume / 100.0f * TALK); /* M 은 음악만, T 는 목소리만 끈다 */
        for (int k = 0; k < n; k++) { /* 음소거와 크기도 갑자기 끊기지 않게 */
            master += (want - master) * 0.002f;
            talk_master += (speak - talk_master) * 0.002f;
            for (int c = 0; c < 2; c++) {
                *out++ = (int16_t)(clamp1(mix[k * 2 + c] * master + said[k * 2 + c] * talk_master) * 32767);
            }
        }
        left -= n;
    }
}

/* ---- 명령 ------------------------------------------------------------------- */
static bool ready(void) {
    if (dev && SDL_GetAudioDeviceStatus(dev) != SDL_AUDIO_STOPPED) return true;
    uint32_t now = SDL_GetTicks();
    if (tried && now - tried_at < RETRY) return false;
    tried = true;
    tried_at = now;
    if (dev) { SDL_CloseAudioDevice(dev); dev = 0; }
    if (!SDL_WasInit(SDL_INIT_AUDIO) && SDL_InitSubSystem(SDL_INIT_AUDIO) != 0) return false;
    SDL_AudioSpec want = {.freq = RATE, .format = AUDIO_S16SYS, .channels = 2, .samples = 2048, .callback = play};
    dev = SDL_OpenAudioDevice(NULL, 0, &want, NULL, 0);
    if (dev) SDL_PauseAudioDevice(dev, 0);
    return dev != 0;
}

static bool load(Voice *v, const char *path) {
    size_t n = 0;
    void *file = SDL_LoadFile(path, &n);
    stb_vorbis *s = file && n <= MAX_FILE ? stb_vorbis_open_memory(file, (int)n, NULL, NULL) : NULL;
    if (s && stb_vorbis_get_info(s).sample_rate != RATE) { stb_vorbis_close(s); s = NULL; }
    if (!s) { SDL_free(file); return false; }
    SDL_LockAudioDevice(dev);
    if (v->v) stb_vorbis_close(v->v);
    void *old = v->file;
    *v = (Voice){.file = file, .v = s, .used = SDL_GetTicks()};
    SDL_UnlockAudioDevice(dev);
    SDL_free(old);
    snprintf(v->path, sizeof v->path, "%s", path);
    return true;
}

const char *sound_music(const char *path, int fade_ms, bool restart) {
    if (!ready()) return "ERR no sound device";
    int k = -1;
    if (strcmp(path, "-")) {
        for (int i = 0; i < TRACKS; i++)
            if (tracks[i].v && !strcmp(tracks[i].path, path)) k = i;
        if (k < 0) { /* 빈 자리, 없으면 가장 오래 쉰 곡 자리 */
            for (int i = 0; i < TRACKS; i++)
                if (i != current && (k < 0 || !tracks[i].v || (tracks[k].v && tracks[i].used < tracks[k].used))) k = i;
            if (!load(&tracks[k], path)) return "ERR cannot play this file";
        }
    }
    SDL_LockAudioDevice(dev);
    if (k >= 0 && k != current && restart) stb_vorbis_seek_start(tracks[k].v);
    current = k;
    float step = 1.0f / (RATE * (SDL_max(fade_ms, 10) / 1000.0f));
    for (int i = 0; i < TRACKS; i++) {
        tracks[i].to = i == k;
        tracks[i].step = step;
    }
    if (k >= 0) tracks[k].used = SDL_GetTicks();
    SDL_UnlockAudioDevice(dev);
    return "OK";
}

const char *sound_effect(const char *path) {
    if (!ready()) return "ERR no sound device";
    SDL_LockAudioDevice(dev);
    int k = effects[0].v ? 1 : 0;
    SDL_UnlockAudioDevice(dev);
    return load(&effects[k], path) ? "OK" : "ERR cannot play this file";
}

const char *sound_say(const char *path) {
    if (!ready()) return "ERR no sound device";
    return load(&talk, path) ? "OK" : "ERR cannot play this file";
}

/* ---- 크기 ------------------------------------------------------------------- */
static void changed(void) {
    printf("방송 음악: %s, AI 목소리: %s (크기 %d%%)\n", muted ? "끔" : "켬", talk_off ? "끔" : "켬", volume);
    FILE *f = settings[0] ? gba_fopen(settings, "wb") : NULL;
    if (!f) return;
    fprintf(f, "%d %d %d\n", volume, muted, talk_off);
    fclose(f);
}

void sound_settings(const char *path) {
    snprintf(settings, sizeof settings, "%s", path);
    FILE *f = gba_fopen(path, "rb");
    if (!f) return;
    int v, m, t = 0;
    if (fscanf(f, "%d %d %d", &v, &m, &t) >= 2 && v >= 0 && v <= 100) { volume = v; muted = m != 0; talk_off = t != 0; }
    fclose(f);
}

void sound_mute(void) { muted = !muted; changed(); }

void sound_talk(void) { talk_off = !talk_off; changed(); }

void sound_louder(int percent) {
    volume = SDL_clamp(volume + percent, 0, 100);
    changed();
}

void sound_state(char *out, size_t n) {
    bool alive = dev && SDL_GetAudioDeviceStatus(dev) != SDL_AUDIO_STOPPED;
    snprintf(out, n, "{\"device\":%d,\"muted\":%d,\"volume\":%d,\"playing\":%d,\"voice\":%d}", alive, muted, volume,
             alive && current >= 0, !talk_off);
}

void sound_shutdown(void) {
    if (dev) SDL_CloseAudioDevice(dev);
    dev = 0;
    for (int i = 0; i <= TRACKS + EFFECTS; i++) {
        Voice *v = i < TRACKS ? &tracks[i] : i < TRACKS + EFFECTS ? &effects[i - TRACKS] : &talk;
        if (v->v) stb_vorbis_close(v->v);
        SDL_free(v->file);
        *v = (Voice){0};
    }
    current = -1;
}
