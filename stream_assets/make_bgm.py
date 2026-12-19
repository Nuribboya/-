"""오리지널 칩튠 루프 (직접 작곡, 샘플 없음). 출력: 반복 재생해도 이음매 없는 WAV"""
import numpy as np, wave, sys, random
SR = 32000
BPM = 96
E8 = 60 / BPM / 2                    # 8분음표 길이
random.seed(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}
def hz(name, octv): return 440 * 2 ** ((NOTE[name] + 12 * (octv + 1) - 69) / 12)
def midi(name, octv): return NOTE[name] + 12 * (octv + 1)
def mhz(m): return 440 * 2 ** ((m - 69) / 12)

CH = {"C": ["C", "E", "G"], "F": ["F", "A", "C"], "G": ["G", "B", "D"], "Am": ["A", "C", "E"],
      "Em": ["E", "G", "B"], "Dm": ["D", "F", "A"]}
A = ["F", "G", "Em", "Am", "F", "G", "C", "C"]
B = ["Am", "F", "C", "G", "Am", "F", "Dm", "G"]
song = ["F", "G", "C", "C"] + A + A + B + A      # 인트로 4마디 + 32마디 = 36마디
lead_on = [False] * 4 + [True] * 32
n8 = len(song) * 8
total = int(n8 * E8 * SR)
mix = np.zeros(total)

def env(n, a=0.005, d=0.6, s=0.5, r=0.04):
    t = np.arange(n) / SR
    e = np.minimum(1, t / a) * (s + (1 - s) * np.exp(-t / max(d, 1e-3)))
    rel = int(r * SR)
    if n > rel: e[-rel:] *= np.linspace(1, 0, rel)
    return e

def square(f, n, duty=0.5):
    t = np.arange(n) / SR
    return np.where((t * f) % 1 < duty, 1.0, -1.0)

def tri(f, n):
    t = np.arange(n) / SR
    return 2 * np.abs(2 * ((t * f) % 1) - 1) - 1

def put(sig, start):
    i = int(start * SR) % total
    j = min(total, i + len(sig))
    mix[i:j] += sig[:j - i]
    if i + len(sig) > total:                  # 루프 이음매: 넘친 꼬리는 맨 앞으로
        mix[:i + len(sig) - total] += sig[j - i:]

# 멜로디: 코드음 위주, 앞 음에서 가까운 음으로 (직접 짠 리듬 패턴)
RHY = [[2, 1, 1, 2, 2], [1, 1, 1, 1, 2, 2], [3, 1, 2, 2], [2, 2, 1, 1, 2], [4, 2, 2], [1, 1, 2, 1, 1, 2]]
pool = lambda ch: sorted(midi(n, o) for n in CH[ch] for o in (4, 5)) + [midi(CH[ch][0], 6)]
scale = [m for m in range(60, 85) if (m % 12) in (0, 2, 4, 5, 7, 9, 11)]
motifs = {}
prev = 72
for bar, ch in enumerate(song):
    t0 = bar * 8 * E8
    # 베이스 (삼각파): 근음-5도 8분 펄스
    root = midi(CH[ch][0], 2)
    for k in range(8):
        m = root if k % 4 != 2 else root + 7
        n = int(E8 * SR * 0.9)
        put(0.28 * tri(mhz(m), n) * env(n, d=0.2, s=0.6), t0 + k * E8)
    # 아르페지오 (얇은 펄스파, 16분)
    tones = pool(ch)[:4]
    for k in range(16):
        m = tones[[0, 1, 2, 3, 2, 1, 0, 1][k % 8]]
        n = int(E8 / 2 * SR)
        put(0.05 * square(mhz(m), n, 0.125) * env(n, d=0.05, s=0.2, r=0.01), t0 + k * E8 / 2)
    # 드럼: 킥 1·3박, 하이햇 8분 뒷박, 스네어 2·4박
    for k in range(8):
        tt = t0 + k * E8
        if k in (0, 4):
            n = int(0.12 * SR); t = np.arange(n) / SR
            put(0.35 * np.sin(2 * np.pi * (60 + 90 * np.exp(-t * 40)) * t) * np.exp(-t * 25), tt)
        if k in (2, 6) and lead_on[bar]:
            n = int(0.1 * SR)
            put(0.07 * np.random.default_rng(bar * 8 + k).uniform(-1, 1, n) * np.exp(-np.arange(n) / SR * 30), tt)
        if k % 2 == 1:
            n = int(0.03 * SR)
            put(0.025 * np.random.default_rng(999 + k).uniform(-1, 1, n) * np.exp(-np.arange(n) / SR * 120), tt)
    if not lead_on[bar]:
        continue
    # 같은 구간 (A 의 1·2번째) 은 같은 동기를 다시 써서 귀에 남게
    sec = (bar - 4) // 8
    key = (song[4 + sec * 8: 12 + sec * 8] == A, (bar - 4) % 8, sec == 3)
    if key in motifs and random.random() < 0.85:
        notes = motifs[key]
    else:
        rhy = random.choice(RHY)
        notes, p = [], prev
        for i, d in enumerate(rhy):
            cands = pool(ch) if i == 0 or random.random() < 0.6 else scale
            cands = [c for c in cands if abs(c - p) <= 7 and 64 <= c <= 84] or pool(ch)
            p = random.choice(sorted(cands, key=lambda c: abs(c - p))[:3])
            notes.append((p, d))
        if (bar - 4) % 8 == 7:                # 구간 끝은 코드 근음으로 길게
            notes[-1] = (midi(CH[ch][0], 5), notes[-1][1])
        motifs[key] = notes
    k = 0
    for m, d in notes:
        n = int(d * E8 * SR * 0.95)
        t = np.arange(n) / SR
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, t / 0.25)
        ph = np.cumsum(mhz(m) * vib / SR)
        sig = np.where(ph % 1 < 0.25, 1.0, -1.0)
        put(0.11 * sig * env(n, d=0.35, s=0.55, r=0.05), t0 + k * E8)
        # 에코 (3/8 박자 뒤, 작게)
        put(0.035 * sig * env(n, d=0.35, s=0.55, r=0.05), t0 + k * E8 + 3 * E8)
        k += d
        prev = m

# 부드럽게: 간단한 저역통과, 노멀라이즈 (-3 dBFS)
k = 3
mix = np.convolve(np.concatenate([mix[-k:], mix]), np.ones(k) / k, mode="valid")[:total]
mix = mix / np.max(np.abs(mix)) * 0.7
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print(f"{len(song)} bars, {total / SR:.1f}s")
