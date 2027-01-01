"""깊은 분위기의 오리지널 배경음악 (직접 작곡, 샘플 없음). 72 BPM, 96마디 = 5분 20초, 이음매 없는 반복.

  python make_bgm_deep.py out.wav      (numpy 만 필요)

모든 소리를 '둥근' 버퍼에 쓰고 잔향/필터도 원형 FFT 로 계산해서, 끝의 울림이 곡의 처음으로 그대로 이어진다.
"""
import sys
import wave

import numpy as np

SR, BPM, BARS = 44100, 72, 96
BEAT = 60 / BPM
N = round(BARS * 4 * BEAT * SR)
rng = np.random.default_rng(11)
hz = lambda m: 440 * 2 ** ((m - 69) / 12)

# 이름: (베이스 음, 화음 음들)
CH = {"Dm9": (38, [53, 57, 60, 64]), "Bbmaj7": (34, [53, 57, 58, 62]), "Gm9": (31, [53, 57, 58, 62]),
      "Asus": (33, [55, 57, 62, 64]), "A7": (33, [55, 57, 61, 64]), "Fmaj9": (29, [55, 57, 60, 64]),
      "C/E": (28, [55, 60, 62, 64]), "Bbmaj9": (34, [53, 57, 60, 62]), "Am7": (33, [55, 57, 60, 64]),
      "C6": (36, [55, 57, 60, 64]), "C7sus": (36, [53, 55, 58, 60]), "Fmaj7": (29, [53, 57, 60, 64])}
P1 = "Dm9 Dm9 Bbmaj7 Bbmaj7 Gm9 Gm9 Asus A7".split()
P2 = "Fmaj9 C/E Dm9 Bbmaj9 Gm9 Am7 Bbmaj9 A7".split()
P3 = "Bbmaj9 C6 Am7 Dm9 Gm9 C7sus Fmaj7 A7".split()
# 멜로디: (시작 박, 길이 박, 음)
M1 = [(0, 2, 69), (2, 1, 72), (3, 1, 74), (4, 3, 76), (7, 1, 74), (8, 2, 74), (10, 1, 72), (11, 1, 69), (12, 3, 65),
      (16, 1, 67), (17, 1, 70), (18, 2, 74), (20, 3, 69), (24, 1, 67), (25, 1, 69), (26, 2, 74), (28, 3, 73)]
M2 = [(0, 1.5, 76), (1.5, .5, 72), (2, 2, 79), (4, 2, 76), (6, 1, 74), (7, 1, 72), (8, 1.5, 77), (9.5, .5, 76),
      (10, 2, 69), (12, 3, 74), (16, 1, 70), (17, 1, 74), (18, 2, 77), (20, 1.5, 76), (21.5, .5, 72), (22, 2, 69),
      (24, 1, 74), (25, 1, 72), (26, 2, 77), (28, 2, 76), (30, 2, 73)]
M3 = [(0, 4, 69), (4, 4, 67), (8, 3, 76), (12, 2, 77), (14, 2, 76), (16, 4, 74), (20, 4, 72), (24, 4, 69), (28, 4, 73)]
# 8마디 구간: 화음, 멜로디, 멜로디 악기, 전자피아노, 종소리, 드럼(0 없음 / 1 약하게 / 2 전부), 패드 밝기
SECTIONS = [(P1, None, "", 0, 0, 0, 3.0), (P1, None, "", 1, 0, 0, 3.4), (P1, M1, "lead", 1, 0, 1, 2.8),
            (P1, M1, "bell", 1, 0, 2, 3.0), (P2, M2, "lead", 1, 0, 2, 5.0), (P2, None, "", 1, 1, 2, 5.0),
            (P3, None, "", 0, 1, 0, 3.2), (P3, M3, "lead", 0, 1, 0, 3.6), (P2, M2, "lead", 1, 1, 2, 5.5),
            (P1, M1, "lead", 1, 0, 2, 3.2), (P1, None, "", 1, 0, 1, 2.6), (P1, None, "", 0, 0, 0, 3.0)]

stem = {k: np.zeros((2, N), np.float32) for k in ("pad", "bass", "ep", "lead", "bell", "drum", "air")}


def put(name, sig, beat, pan=0.0, late=0.0):
    """원형 버퍼에 더한다. sig: 모노 또는 (2, n)"""
    i = int((beat * BEAT + late) * SR) % N
    if sig.ndim == 1:
        a = (pan + 1) * np.pi / 4
        sig = np.stack([sig * np.cos(a), sig * np.sin(a)]) * 1.414
    n, buf = sig.shape[1], stem[name]
    k = min(n, N - i)
    buf[:, i:i + k] += sig[:, :k]
    if k < n:
        buf[:, :n - k] += sig[:, k:]


def tt(beats, tail=0.0):
    return np.arange(int((beats * BEAT + tail) * SR)) / SR


def swell(t, hold, a, r):
    """천천히 열리고 닫히는 모양 (코사인)"""
    up = 0.5 - 0.5 * np.cos(np.pi * np.clip(t / a, 0, 1))
    return up * (0.5 + 0.5 * np.cos(np.pi * np.clip((t - hold) / r, 0, 1)))


def pad(m, beat, beats, bright):
    t = tt(beats, 2.5)
    e = swell(t, beats * BEAT, 1.6, 2.4)
    cut = bright * (1 + 0.35 * np.sin(2 * np.pi * (t + beat * BEAT) / 26.667))   # 필터가 숨쉬듯 열리고 닫힘
    out = np.zeros((2, len(t)))
    dark = np.exp(-1 / cut)
    for ch in (0, 1):
        for det in (-0.07, 0.0, 0.06):
            ph = 2 * np.pi * hz(m + det + (0.025 if ch else -0.025)) * t + rng.uniform(0, 6.28)
            z = np.exp(1j * ph)                       # 배음 8개의 합을 한 번에 (sin 을 8번 부르는 것보다 빠름)
            acc = np.full(len(t), 1 / 8, complex)
            for k in range(7, 0, -1):
                acc = acc * z * dark + 1 / k
            out[ch] += (acc * z).imag
    put("pad", 0.024 * out * e, beat)


def bass(m, beat, beats):
    t = tt(beats, 0.35)
    ph = 2 * np.pi * hz(m) * t
    s = np.sin(ph) + 0.55 * np.sin(2 * ph) * np.exp(-t * 0.7) + 0.24 * np.sin(3 * ph) * np.exp(-t * 1.5)
    put("bass", 0.115 * np.tanh(1.3 * s) * swell(t, beats * BEAT, 0.03, 0.33), beat)


def epiano(m, beat, beats, vel):
    t = tt(beats, 1.4)
    w = 2 * np.pi * hz(m) * t
    s = np.sin(w + 1.3 * vel * np.exp(-t * 3) * np.sin(w)) + 0.16 * np.exp(-t * 10) * np.sin(7 * w)
    trem = 0.22 * np.sin(2 * np.pi * 0.9 * (t + beat * BEAT))
    s = 0.17 * vel * s * np.exp(-t * 1.25) * swell(t, beats * BEAT + 0.4, 0.006, 1.0)
    put("ep", np.stack([s * (1 + trem), s * (1 - trem)]), beat, late=rng.uniform(0, 0.014))


def bell(m, beat, vel, pan):
    t = tt(4)
    w = 2 * np.pi * hz(m) * t
    s = np.sin(w + 0.9 * np.exp(-t * 5) * np.sin(3.01 * w)) + 0.3 * np.sin(2.003 * w) * np.exp(-t * 3)
    put("bell", 0.10 * vel * s * np.exp(-t * 1.7) * swell(t, 2.6, 0.004, 0.7), beat, pan)


def lead(m, beat, beats, vel=1.0):
    t = tt(beats, 0.5)
    vib = 0.13 * np.clip((t - 0.35) / 0.8, 0, 1) * np.sin(2 * np.pi * 4.6 * t)
    slide = -0.5 * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(hz(m + vib + slide)) / SR
    s = np.sin(ph) + 0.34 * np.sin(2 * ph) + 0.20 * np.sin(3 * ph) + 0.10 * np.sin(4 * ph) + 0.06 * np.sin(5 * ph)
    put("lead", 0.092 * vel * s * swell(t, beats * BEAT * 0.94, 0.09, 0.45), beat, 0.0)


def noise(n, lo, hi):
    """lo~hi Hz 만 남긴 잡음 (크기 1 로 맞춤)"""
    f = np.fft.rfftfreq(n, 1 / SR)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) / np.sqrt((1 + (lo / np.maximum(f, 1)) ** 4) * (1 + (f / hi) ** 4)), n)
    return x / x.std()


kicks = []


def drums(beat, level, bar):
    def kick(b, v):
        t = np.arange(int(0.42 * SR)) / SR
        ph = 2 * np.pi * np.cumsum(47 + 75 * np.exp(-t * 32)) / SR
        put("drum", 0.30 * v * np.sin(ph) * np.exp(-t * 9) * swell(t, 0.3, 0.003, 0.11), b)
        kicks.append(b)
    kick(beat, 1.0)
    if level == 2:
        kick(beat + 2.5, 0.7)
        for b in (1, 3):
            t = np.arange(int(0.3 * SR)) / SR
            put("drum", 0.075 * noise(len(t), 500, 4200) * np.exp(-t * 17) * np.clip(t / 0.002, 0, 1)
                + 0.07 * np.sin(2 * np.pi * 185 * t) * np.exp(-t * 26), beat + b, 0.08, late=0.012)
    for k in range(8):
        if level == 1 and k % 2 == 0:
            continue
        t = np.arange(int(0.09 * SR)) / SR
        v = (0.5 if k % 2 == 0 else 1.0) * rng.uniform(0.7, 1.0)
        put("drum", 0.045 * v * noise(len(t), 5500, 9500) * np.exp(-t * 55) * np.clip(t / 0.002, 0, 1),
            beat + k / 2 + (0.07 if k % 2 else 0), 0.3)


def clashes():
    """긴 멜로디 음이 화음 음과 반음으로 부딪치는 곳 (위로 반음 = 거슬림)"""
    bad = []
    for si, (prog, mel, *_r) in enumerate(SECTIONS):
        for b, d, m in mel or []:
            tones = {x % 12 for x in CH[prog[int(b // 4)]][1]} | {CH[prog[int(b // 4)]][0] % 12}
            if d >= 1 and m % 12 not in tones and (m - 1) % 12 in tones:
                bad.append((si, b, m, prog[int(b // 4)]))
    return bad


def render():
    for si, (prog, mel, inst, ep, bl, dr, bright) in enumerate(SECTIONS):
        for i, name in enumerate(prog):
            root, notes = CH[name]
            at = (si * 8 + i) * 4
            if i == 0 or prog[i - 1] != name:              # 같은 화음이 이어지면 한 번에 길게
                n = 1
                while i + n < 8 and prog[i + n] == name:
                    n += 1
                for m in notes:
                    pad(m, at, 4 * n, bright)
                pad(notes[0] - 12, at, 4 * n, bright * 0.7)
            if dr == 2:
                bass(root, at, 2.4); bass(root, at + 2.5, 1.0); bass(root + 12 if root < 32 else root + 7, at + 3.5, 0.45)
            else:
                bass(root, at, 3.8)
            if ep:
                pat = [(0, 0), (.5, 1), (1, 2), (1.5, 3), (2.5, 2), (3, 1)] if i % 2 == 0 else [(0, 1), (1, 3), (1.5, 2), (2.5, 0), (3.5, 2)]
                for b, k in pat:
                    epiano(notes[k] + (0 if si % 2 else 12 * (k == 0)), at + b, 1.2, rng.uniform(0.55, 0.9))
            if bl:
                for j, b in enumerate((0.5, 1.75, 3.0)):
                    bell(notes[(i + j * 2) % 4] + 24, at + b, rng.uniform(0.45, 0.75), (-0.6, 0.5, -0.1)[j])
            if dr:
                drums(at, dr, i)
        for b, d, m in mel or []:
            if inst == "lead":
                lead(m, si * 32 + b, d, 0.75 if dr == 0 else 1.0)
            else:
                bell(m, si * 32 + b, 1.5, 0.15)
    # 공기 소리: 아주 작은 바람 같은 잡음 (구간마다 천천히 커졌다 작아짐)
    t = np.arange(N) / N
    for ch in (0, 1):
        stem["air"][ch] = 0.007 * noise(N, 300, 3500) * (1 + 0.6 * np.sin(2 * np.pi * (7 * t + ch * 0.25)))


def mixdown():
    f = np.fft.rfftfreq(N, 1 / SR)
    duck = np.ones(N, np.float32)                        # 킥이 칠 때 패드/베이스가 살짝 비켜 준다
    shape = 1 - 0.28 * np.exp(-np.arange(int(0.5 * SR)) / SR * 7) * np.clip(np.arange(int(0.5 * SR)) / 200, 0, 1)
    for b in kicks:
        idx = (int(b * BEAT * SR) + np.arange(len(shape))) % N
        duck[idx] = np.minimum(duck[idx], shape)
    stem["pad"] *= duck
    stem["bass"] *= duck
    wet = {"pad": .50, "bass": 0, "ep": .38, "lead": .55, "bell": .85, "drum": .10, "air": .2}
    # 점8분음표 메아리 (좌우로 번갈아)
    for name, g in (("lead", .30), ("bell", .38), ("ep", .16)):
        s, src = stem[name], stem[name].copy()
        for k in range(1, 5):
            s += g ** k * np.roll(src if k % 2 == 0 else src[::-1] * np.array([[1.0], [.6]], np.float32), int(k * .75 * BEAT * SR), axis=1)
    n = int(4.5 * SR)
    t = np.arange(n) / SR
    out = np.zeros((2, N))
    for ch in (0, 1):
        ir = noise(n, 180, 5200) * np.exp(-t * 2.6) * 0.45 + noise(n, 180, 1500) * np.exp(-t * 1.35) * 0.55
        ir *= np.clip((t - 0.022) / 0.02, 0, 1) * np.clip((4.5 - t) / 0.5, 0, 1)
        ir /= np.sqrt((ir ** 2).sum())
        dry = sum(stem[k][ch] for k in stem)
        send = sum(wet[k] * stem[k][ch] for k in stem)
        spec = np.fft.rfft(dry) + np.fft.rfft(send) * np.fft.rfft(ir, N)
        spec *= 1 / np.sqrt((1 + (27 / np.maximum(f, .01)) ** 8) * (1 + (f / 11500) ** 4))   # 너무 낮은 소리/날카로운 소리 정리
        out[ch] = np.fft.irfft(spec, N)
    out /= np.sqrt((out ** 2).mean()) / 0.13
    return np.tanh(out * 1.05)


if __name__ == "__main__":
    assert not clashes(), clashes()
    render()
    x = mixdown()
    x *= min(1, 0.84 / np.abs(x).max())
    pcm = (x.T * 32767 + rng.uniform(-.5, .5, (N, 2))).round().astype("<i2")
    with wave.open(sys.argv[1], "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    print(f"{BARS} bars, {N / SR:.1f}s, peak {np.abs(x).max():.2f}")
    if "--check" in sys.argv:
        for k, s in stem.items():
            print(f"  {k:5s} rms {20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-9):6.1f} dB")
        q = N // 12
        print("  section dB", [round(float(20 * np.log10(np.sqrt((x[:, i * q:(i + 1) * q] ** 2).mean()))), 1) for i in range(12)])
        print("  loop jump", np.abs(x[:, 0] - x[:, -1]).max().round(4), "typical max step", np.abs(np.diff(x[:, :SR * 5])).max().round(4))
        p = np.abs(np.fft.rfft(x.mean(0))) ** 2
        fr = np.fft.rfftfreq(N, 1 / SR)
        for lo, hi in ((20, 60), (60, 120), (120, 250), (250, 500), (500, 1000), (1000, 2000), (2000, 5000), (5000, 16000)):
            print(f"  {lo:5d}-{hi:5d} Hz {100 * p[(fr >= lo) & (fr < hi)].sum() / p.sum():5.1f}%")
        print("  mono/stereo", round(float((x.mean(0) ** 2).mean() / (x ** 2).mean()), 2))
