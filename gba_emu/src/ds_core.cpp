/* ds.h 를 melonDS 라이브러리로 구현한다. melonDS (GPLv3, https://github.com/melonDS-emu/melonDS) 의 소스는 이 저장소에 넣지 않고,
 * 고치지도 않는다: 받은 그대로 빌드해 링크한다 (ds/CMakeLists.txt). 이 파일을 넣어 만든 실행 파일은 GPLv3 을 따른다.
 *
 * 위쪽 절반은 엔진이 바깥에 부탁하는 일(Platform): 파일, 스레드, 시계. 무선 통신, 마이크, 카메라는 없는 것으로 한다.
 * 저장은 엔진이 파일을 직접 쓰지 않고, 부르는 쪽이 ds_save_data 를 30초마다 확인해서 쓴다 (GBA 와 같은 길). */
#include "ds.h"

#include "NDS.h"
#include "NDSCart.h"
#include "Platform.h"
#include "Savestate.h"

#include <chrono>
#include <condition_variable>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <memory>
#include <mutex>
#include <thread>

using namespace melonDS;

/* ---- 엔진이 바깥에 부탁하는 일 ---------------------------------------------- */
namespace melonDS::Platform {

struct Thread { std::thread t; };
struct Mutex { std::mutex m; };
struct Semaphore { std::mutex m; std::condition_variable cv; int n = 0; };

void SignalStop(StopReason, void *) {}

void Log(LogLevel level, const char *fmt, ...) {
    if (level < LogLevel::Error) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(stderr, fmt, a);
    va_end(a);
}

/* 파일은 쓰지 않는다 (SD 카드, 펌웨어 파일을 안 쓰므로) */
std::string GetLocalFilePath(const std::string &name) { return name; }
FileHandle *OpenFile(const std::string &, FileMode) { return nullptr; }
FileHandle *OpenLocalFile(const std::string &, FileMode) { return nullptr; }
bool FileExists(const std::string &) { return false; }
bool LocalFileExists(const std::string &) { return false; }
bool CheckFileWritable(const std::string &) { return false; }
bool CheckLocalFileWritable(const std::string &) { return false; }
bool CloseFile(FileHandle *) { return true; }
bool IsEndOfFile(FileHandle *) { return true; }
bool FileReadLine(char *, int, FileHandle *) { return false; }
u64 FilePosition(FileHandle *) { return 0; }
bool FileSeek(FileHandle *, s64, FileSeekOrigin) { return false; }
void FileRewind(FileHandle *) {}
u64 FileRead(void *, u64, u64, FileHandle *) { return 0; }
bool FileFlush(FileHandle *) { return false; }
u64 FileWrite(const void *, u64, u64, FileHandle *) { return 0; }
u64 FileWriteFormatted(FileHandle *, const char *, ...) { return 0; }
u64 FileLength(FileHandle *) { return 0; }

Thread *Thread_Create(std::function<void()> f) { return new Thread{std::thread(std::move(f))}; }
void Thread_Free(Thread *t) { if (t->t.joinable()) t->t.detach(); delete t; }
void Thread_Wait(Thread *t) { if (t->t.joinable()) t->t.join(); }

Semaphore *Semaphore_Create() { return new Semaphore; }
void Semaphore_Free(Semaphore *s) { delete s; }
void Semaphore_Reset(Semaphore *s) { std::lock_guard<std::mutex> l(s->m); s->n = 0; }
void Semaphore_Wait(Semaphore *s) { std::unique_lock<std::mutex> l(s->m); s->cv.wait(l, [s] { return s->n > 0; }); s->n--; }
bool Semaphore_TryWait(Semaphore *s, int ms) {
    std::unique_lock<std::mutex> l(s->m);
    if (!s->cv.wait_for(l, std::chrono::milliseconds(ms), [s] { return s->n > 0; })) return false;
    s->n--;
    return true;
}
void Semaphore_Post(Semaphore *s, int count) { { std::lock_guard<std::mutex> l(s->m); s->n += count; } s->cv.notify_all(); }

Mutex *Mutex_Create() { return new Mutex; }
void Mutex_Free(Mutex *m) { delete m; }
void Mutex_Lock(Mutex *m) { m->m.lock(); }
void Mutex_Unlock(Mutex *m) { m->m.unlock(); }
bool Mutex_TryLock(Mutex *m) { return m->m.try_lock(); }

void Sleep(u64 us) { std::this_thread::sleep_for(std::chrono::microseconds(us)); }
template <class T> static u64 clock_count() { return (u64)std::chrono::duration_cast<T>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
u64 GetMSCount() { return clock_count<std::chrono::milliseconds>(); }
u64 GetUSCount() { return clock_count<std::chrono::microseconds>(); }

void WriteNDSSave(const u8 *, u32, u32, u32, void *) {}
void WriteGBASave(const u8 *, u32, u32, u32, void *) {}
void WriteFirmware(const Firmware &, u32, u32, void *) {}
void WriteDateTime(int, int, int, int, int, int, void *) {}

void MP_Begin(void *) {}
void MP_End(void *) {}
int MP_SendPacket(u8 *, int, u64, void *) { return 0; }
int MP_RecvPacket(u8 *, u64 *, void *) { return 0; }
int MP_SendCmd(u8 *, int, u64, void *) { return 0; }
int MP_SendReply(u8 *, int, u64, u16, void *) { return 0; }
int MP_SendAck(u8 *, int, u64, void *) { return 0; }
int MP_RecvHostPacket(u8 *, u64 *, void *) { return 0; }
u16 MP_RecvReplies(u8 *, u64, u16, void *) { return 0; }
int Net_SendPacket(u8 *, int, void *) { return 0; }
int Net_RecvPacket(u8 *, void *) { return 0; }

void Camera_Start(int, void *) {}
void Camera_Stop(int, void *) {}
void Camera_CaptureFrame(int, u32 *, int, int, bool, void *) {}
void Mic_Start(void *) {}
void Mic_Stop(void *) {}
int Mic_ReadInput(s16 *, int, void *) { return 0; }

AACDecoder *AAC_Init() { return nullptr; }
void AAC_DeInit(AACDecoder *) {}
bool AAC_Configure(AACDecoder *, int, int) { return false; }
bool AAC_DecodeFrame(AACDecoder *, const void *, int, void *, int) { return false; }

bool Addon_KeyDown(KeyType, void *) { return false; }
void Addon_RumbleStart(u32, void *) {}
void Addon_RumbleStop(void *) {}
float Addon_MotionQuery(MotionQueryType, void *) { return 0; }

DynamicLibrary *DynamicLibrary_Load(const char *) { return nullptr; }
void DynamicLibrary_Unload(DynamicLibrary *) {}
void *DynamicLibrary_LoadFunction(DynamicLibrary *, const char *) { return nullptr; }

}

/* ---- ds.h ------------------------------------------------------------------- */
struct Ds {
    std::unique_ptr<NDS> nds;
    uint32_t screen[DS_W * DS_H] = {};
};

static void boot(Ds *d) {
    d->nds->Reset();
    std::time_t now = std::time(nullptr); /* 시간대별 이벤트가 있어서 DS 시계를 이 컴퓨터의 시각에 맞춘다 */
    if (const std::tm *t = std::localtime(&now))
        d->nds->RTC.SetDateTime(t->tm_year + 1900, t->tm_mon + 1, t->tm_mday, t->tm_hour, t->tm_min, t->tm_sec);
    d->nds->SetupDirectBoot("game.nds"); /* 본체 메뉴 없이 바로 게임으로 */
    d->nds->Start();
}

extern "C" {

Ds *ds_open(const uint8_t *rom, uint32_t rom_size, const uint8_t *save, uint32_t save_size) {
    NDSCart::NDSCartArgs args{};
    if (save && save_size) {
        args.SRAM = std::make_unique<u8[]>(save_size);
        std::memcpy(args.SRAM.get(), save, save_size);
        args.SRAMLength = save_size;
    }
    auto cart = NDSCart::ParseROM(rom, rom_size, nullptr, std::move(args));
    if (!cart) return nullptr;
    auto d = std::make_unique<Ds>();
    d->nds = std::make_unique<NDS>();
    d->nds->SetNDSCart(std::move(cart));
    boot(d.get());
    return d.release();
}

void ds_close(Ds *d) { delete d; }
void ds_reset(Ds *d) { boot(d); }

void ds_run_frame(Ds *d, uint16_t keys, int x, int y) {
    d->nds->SetKeyMask(~(u32)keys & 0xFFF); /* 0 = 눌림 */
    if (x >= 0) d->nds->TouchScreen((u16)(x < DS_W ? x : DS_W - 1), (u16)(y < 0 ? 0 : y < DS_SCREEN_H ? y : DS_SCREEN_H - 1));
    else d->nds->ReleaseScreen();
    d->nds->RunFrame();
    s16 junk[2048];
    while (d->nds->SPU.ReadOutput(junk, 1024) > 0) {} /* 소리는 아직 안 쓴다: 쌓이지 않게 버린다 */
    void *top = nullptr, *bottom = nullptr;
    if (d->nds->GPU.GetFramebuffers(&top, &bottom) && top && bottom) {
        std::memcpy(d->screen, top, DS_W * DS_SCREEN_H * 4);
        std::memcpy(d->screen + DS_W * DS_SCREEN_H, bottom, DS_W * DS_SCREEN_H * 4);
    }
}

const uint32_t *ds_screen(const Ds *d) { return d->screen; }

uint8_t ds_read8(Ds *d, uint32_t addr) { return addr >> 24 == 2 ? d->nds->MainRAM[addr & d->nds->MainRAMMask] : 0; }

uint8_t *ds_save_data(Ds *d, uint32_t *size) {
    *size = d->nds->GetNDSSaveLength();
    return *size ? d->nds->GetNDSSave() : nullptr;
}

uint8_t *ds_state_make(Ds *d, uint32_t *size) {
    Savestate s;
    *size = 0;
    if (s.Error || !d->nds->DoSavestate(&s)) return nullptr;
    s.Finish();
    if (s.Error) return nullptr;
    auto *out = (uint8_t *)std::malloc(s.Length());
    if (!out) return nullptr;
    std::memcpy(out, s.Buffer(), s.Length());
    *size = s.Length();
    return out;
}

bool ds_state_load(Ds *d, const uint8_t *data, uint32_t size) {
    /* 중간에 어긋나면 게임이 깨진 채 남으므로, 지금 상태를 먼저 떠 두었다가 되돌린다 */
    uint32_t n;
    uint8_t *back = ds_state_make(d, &n);
    if (!back) return false;
    auto load = [d](const uint8_t *p, uint32_t len) {
        Savestate s((void *)p, len, false);
        return !s.Error && d->nds->DoSavestate(&s) && !s.Error;
    };
    bool ok = load(data, size);
    if (!ok) load(back, n);
    std::free(back);
    return ok;
}

}
