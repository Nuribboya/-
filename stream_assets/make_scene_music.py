"""방송 장면별 오리지널 음악 (직접 작곡, 샘플 없음): 보스전 반복곡과 짧은 효과음 셋.

  python make_scene_music.py 폴더      -> boss.wav win.wav lose.wav catch.wav      (numpy 만 필요)

평소 곡은 make_bgm_deep.py. 보스전은 같은 라단조, 150 BPM, 56마디 = 1분 29.6초이고 끝이 처음으로 이어진다.
"""
import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
rng = np.random.default_rng(5)
hz = lambda m: 440 * 2 ** ((np.asarray(m, float) - 69) / 12)


class Song:
    def __init__(self, bpm, beats, loop):
        self.beat, self.loop = 60 / bpm, loop
        self.n = round(beats * self.beat * SR)
        self.dry, self.wet = np.zeros((2, self.n)), np.zeros((2, self.n))
        self.kicks = []

    def put(self, sig, at, pan=0.0, send=0.2):
        a = (pan + 1) * np.pi / 4
        sig = np.stack([sig * np.cos(a), sig * np.sin(a)]) * 1.414
        i = int(at * self.beat * SR)
        idx = np.arange(i, i + sig.shape[1])
        if self.loop:
            idx %= self.n
        else:
            idx = idx[idx < self.n]
            sig = sig[:, :len(idx)]
        self.dry[:, idx] += sig
        self.wet[:, idx] += send * sig

    def t(self, beats, tail=0.0):
        return np.arange(int((beats * self.beat + tail) * SR)) / SR

    def tone(self, m, at, beats, vol, kind="saw", cut=3000.0, a=0.004, r=0.06, decay=0.0, pan=0.0, send=0.2, det=0.0, vib=0.0):
        """배음을 하나씩 더해 만드는 소리 (깨지는 고음이 생기지 않는다). cut = 고음을 깎는 곳"""
        t = self.t(beats, r)
        hold = max(beats * self.beat, a)
        env = np.clip(t / a, 0, 1) * np.clip(1 - (t - hold) / r, 0, 1) * np.exp(-t * decay)
        out = np.zeros(len(t))
        for d in ((-det, det) if det else (0.0,)):
            f = hz(m + d)
            ph = 2 * np.pi * f * t + (vib * f / 5.5 * 0.0595 * np.cos(2 * np.pi * 5.5 * t) * np.clip((t - .2) / .3, 0, 1) if vib else 0)
            for k in range(1, 40):
                if k * f > 12000:
                    break
                if kind == "square" and k % 2 == 0:
                    continue
                out += np.sin(k * ph) / k / (1 + (k * f / cut) ** 2)
        self.put(vol * out * env, at, pan, send)

    def bell(self, m, at, vol, pan=0.0, length=1.6):
        t = np.arange(int(length * SR)) / SR
        w = 2 * np.pi * hz(m) * t
        s = np.sin(w + 1.1 * np.exp(-t * 6) * np.sin(3.01 * w)) + 0.25 * np.sin(2 * w) * np.exp(-t * 4)
        self.put(vol * s * np.exp(-t * 3.2) * np.clip(t / .003, 0, 1) * np.clip((length - t) / .2, 0, 1), at, pan, 0.5)

    @staticmethod
    def noise(n, lo, hi):
        f = np.fft.rfftfreq(n, 1 / SR)
        x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) / np.sqrt((1 + (lo / np.maximum(f, 1)) ** 4) * (1 + (f / hi) ** 4)), n)
        return x / x.std()

    def kick(self, at, v=1.0):
        t = np.arange(int(.3 * SR)) / SR
        ph = 2 * np.pi * np.cumsum(50 + 130 * np.exp(-t * 38)) / SR
        self.put(.42 * v * np.sin(ph) * np.exp(-t * 11) * np.clip((.3 - t) / .05, 0, 1), at, 0, 0)
        self.kicks.append(at)

    def snare(self, at, v=1.0):
        t = np.arange(int(.24 * SR)) / SR
        s = .13 * self.noise(len(t), 900, 7000) * np.exp(-t * 20) + .2 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28)
        self.put(v * s * np.clip(t / .001, 0, 1) * np.clip((.24 - t) / .03, 0, 1), at, .05, .25)

    def hat(self, at, v=1.0, long=False):
        t = np.arange(int((.22 if long else .06) * SR)) / SR
        self.put(.045 * v * self.noise(len(t), 6500, 10500) * np.exp(-t * (16 if long else 70)) * np.clip((t[-1] - t) / .01, 0, 1), at, .3, .05)

    def tom(self, m, at, v=1.0, pan=0.0):
        t = np.arange(int(.4 * SR)) / SR
        ph = 2 * np.pi * np.cumsum(hz(m) * (1 + .6 * np.exp(-t * 25))) / SR
        self.put(.3 * v * np.sin(ph) * np.exp(-t * 9) * np.clip((.4 - t) / .05, 0, 1), at, pan, .3)

    def crash(self, at, v=1.0):
        t = np.arange(int(2.2 * SR)) / SR
        self.put(.07 * v * self.noise(len(t), 3000, 9500) * np.exp(-t * 2.4) * np.clip((2.2 - t) / .3, 0, 1), at, -.2, .3)

    def mix(self, rms, room=1.6):
        n = int(room * SR)
        t = np.arange(n) / SR
        size = self.n if self.loop else self.n + n
        f = np.fft.rfftfreq(size, 1 / SR)
        out = np.zeros((2, self.n))
        for ch in (0, 1):
            ir = self.noise(n, 250, 5000) * np.exp(-t * 6.9 / room) * np.clip((t - .012) / .01, 0, 1) * np.clip((room - t) / .2, 0, 1)
            ir /= np.sqrt((ir ** 2).sum())
            spec = np.fft.rfft(self.dry[ch], size) + np.fft.rfft(self.wet[ch], size) * np.fft.rfft(ir, size)
            spec *= 1 / np.sqrt((1 + (32 / np.maximum(f, .01)) ** 8) * (1 + (f / 11000) ** 4))
            out[ch] = np.fft.irfft(spec, size)[:self.n]
        loud = out if self.loop else out[:, np.abs(out).max(0) > .1 * np.abs(out).max()]
        out = np.tanh(out / np.sqrt((loud ** 2).mean()) * rms * 1.05)
        out *= min(1, .88 / np.abs(out).max())
        if not self.loop:
            k = int(.25 * SR)
            out[:, -k:] *= np.linspace(1, 0, k)
        return out


# ---- 보스전 ----
R = {"Dm": (38, (62, 65, 69)), "Bb": (34, (62, 65, 70)), "C": (36, (60, 64, 67)), "Gm": (31, (62, 67, 70)),
     "A": (33, (61, 64, 69)), "F": (29, (60, 65, 69)), "Eb": (39, (63, 67, 70))}
A = "Dm Dm Bb C Dm Dm Gm A".split()
B = "Bb C Dm F Gm Bb A A".split()
C = "Gm Gm Dm Dm Eb Eb A A".split()
MA = [(0, 1.5, 74), (1.5, .5, 77), (2, 1, 76), (3, 1, 74), (4, 2.5, 69), (7, .5, 69), (7.5, .5, 72), (8, 1.5, 74), (9.5, .5, 77), (10, 2, 82),
      (12, 1.5, 79), (13.5, .5, 76), (14, 2, 72), (16, 1.5, 74), (17.5, .5, 77), (18, 1, 81), (19, 1, 79), (20, 3, 77), (23, 1, 74),
      (24, 1, 70), (25, 1, 74), (26, 2, 79), (28, 1.5, 76), (29.5, .5, 73), (30, 2, 69)]
MB = [(0, 3, 77), (3, 1, 74), (4, 3, 79), (7, 1, 76), (8, 2, 81), (10, 1, 77), (11, 1, 74), (12, 3, 72), (15, 1, 77),
      (16, 2, 82), (18, 1, 79), (19, 1, 74), (20, 2, 77), (22, 2, 74), (24, 4, 76), (28, 2, 73), (30, 1, 76), (31, 1, 81)]
MC = [(0, 4, 70), (4, 4, 67), (8, 4, 69), (12, 4, 65), (16, 4, 67), (20, 2, 70), (22, 2, 75), (24, 4, 73), (28, 4, 76)]
# 구간(8마디): 화음, 멜로디, 잘게 구르는 소리, 드럼(1 톰만 / 2 전부 / 3 더 빽빽하게)
FORM = [(A, None, 1, 2), (A, MA, 1, 2), (B, MB, 1, 3), (C, MC, 0, 1), (A, None, 1, 3), (A, MA, 1, 3), (B, MB, 1, 3)]


def clashes():
    """긴 멜로디 음이 화음 음과 반음으로 부딪치는 곳"""
    bad = []
    for si, (prog, mel, *_r) in enumerate(FORM):
        for b, d, m in mel or []:
            tones = {x % 12 for x in R[prog[int(b // 4)]][1]}
            if d >= 1.5 and m % 12 not in tones and (m - 1) % 12 in tones:
                bad.append((si, b, m, prog[int(b // 4)]))
    return bad


def boss():
    s = Song(150, len(FORM) * 32, True)
    for si, (prog, mel, arp, dr) in enumerate(FORM):
        s.crash(si * 32)
        for i, name in enumerate(prog):
            at, (root, ch) = (si * 8 + i) * 4, R[name]
            low = root if root >= 33 else root + 12
            for k in range(8):                                             # 달리는 베이스
                s.tone(low + (12 if k in (3, 6) else 0), at + k / 2, .42, .15 if dr > 1 else .10, cut=700, decay=3, send=.03)
            for j, m in enumerate(ch):                                     # 화음을 밀어 준다
                pan = (-.5, 0, .5)[j]
                if dr == 1:
                    s.tone(m, at, 3.9, .035, cut=1300, a=.15, r=.3, det=.07, pan=pan, send=.6)
                else:
                    for b, d in ((0, 1.2), (1.5, .4), (3, .7)):
                        s.tone(m - 12, at + b, d, .05, cut=2000, det=.06, decay=2.5, pan=pan, send=.3)
            if arp:
                seq = (ch[0], ch[1], ch[2], ch[1] + 12, ch[2], ch[1], ch[2], ch[0] + 12)
                for k in range(16):
                    s.tone(seq[k % 8] + 12, at + k / 4, .16, .024 if mel else .036, "square", 3500, decay=9,
                           pan=.55 if k % 2 else -.55, send=.35)
            last = i == 7
            if dr == 1:
                for b, m, p in ((0, 41, -.3), (.75, 41, -.3), (1.5, 45, 0), (2.5, 41, -.3), (3, 48, .3), (3.5, 45, 0)):
                    s.tom(m, at + b, .8, p)
                if last:
                    for k in range(8):
                        s.snare(at + 2 + k / 4, .3 + .09 * k)
            else:
                for b in (0, 1.5, 2, 3.5) if dr == 3 else (0, 2.5) if i % 2 else (0, 1.5, 2.5):
                    s.kick(at + b, 1.0 if b in (0, 2) else .8)
                s.snare(at + 1); s.snare(at + 3)
                for k in range(16 if dr == 3 else 8):
                    s.hat(at + k * (.25 if dr == 3 else .5), 1.0 if k % 2 else .6, long=k == 15)
                if last:
                    for k, (m, p) in enumerate(((52, -.4), (50, -.1), (47, .1), (43, .4))):
                        s.tom(m, at + 3 + k / 4, 1, p)
        for b, d, m in mel or []:
            s.tone(m, si * 32 + b, d * .92, .062, cut=3200, a=.012, r=.12, det=.05, vib=.14, send=.4)
            s.tone(m - 12, si * 32 + b, d * .92, .035, "square", 2200, a=.012, r=.12, send=.25)
    dip = 1 - .3 * np.exp(-np.arange(int(.25 * SR)) / SR * 16)              # 킥이 칠 때 나머지가 살짝 비켜 준다
    duck = np.ones(s.n)
    for b in s.kicks:
        idx = (int(b * s.beat * SR) + np.arange(len(dip))) % s.n
        duck[idx] = np.minimum(duck[idx], dip)
    s.wet *= duck
    return s.mix(.14)


# ---- 효과음 ----
def win():
    s = Song(132, 11, False)
    for b, d, m in ((0, .3, 69), (.33, .3, 74), (.67, .3, 78), (1, .9, 81), (2, .45, 79), (2.5, .45, 83), (3, 3.6, 86)):
        for k, v in ((0, .13), (-12, .08)):
            s.tone(m + k, b, d, v, cut=3600, a=.012, r=.18, det=.05, vib=.12 if d > 1 else 0, send=.35)
    for b, d, chord in ((0, .9, (50, 57, 62, 66)), (1, .9, (50, 57, 62, 66)), (2, .9, (43, 55, 59, 62)), (3, 3.6, (38, 50, 57, 62, 66, 69))):
        for m in chord:
            s.tone(m, b, d, .06, cut=1800, a=.01, r=.3, det=.04, send=.4)
    for k in range(4):
        s.snare(k / 4 + 2, .35 + .15 * k)
    s.kick(0); s.kick(1); s.kick(3); s.crash(3, 1.3)
    for k, m in enumerate((86, 90, 93, 98, 102)):
        s.bell(m, 3.25 + k / 4, .05, (-.5, .5)[k % 2])
    return s.mix(.15)


def lose():
    s = Song(84, 7, False)
    for b, d, m in ((0, .7, 69), (.75, .7, 67), (1.5, .7, 65), (2.25, 2.6, 62)):
        s.tone(m, b, d, .11, cut=1500, a=.02, r=.35, det=.06, vib=.2 if d > 1 else 0, send=.5)
        s.tone(m - 12, b, d, .08, "square", 900, a=.02, r=.35, send=.3)
    for b, d, chord in ((0, 1.4, (45, 53, 57)), (1.5, .7, (43, 50, 58)), (2.25, 2.6, (38, 50, 53, 57))):
        for m in chord:
            s.tone(m, b, d, .06, cut=900, a=.05, r=.6, det=.05, send=.5)
    s.tom(38, 2.25, 1.2)
    return s.mix(.13)


def catch():
    s = Song(150, 5, False)
    for b, m in ((0, 74), (.25, 78), (.5, 81), (1, 86)):
        s.bell(m, b, .16, 0, 1.4)
        s.tone(m - 12, b, .22 if b < 1 else .9, .06, "square", 2500, r=.2, decay=3, send=.4)
    return s.mix(.12, 1.0)


if __name__ == "__main__":
    assert not clashes(), clashes()
    out = Path(sys.argv[1])
    for name, make in (("boss", boss), ("win", win), ("lose", lose), ("catch", catch)):
        x = make()
        pcm = (x.T * 32767).round().astype("<i2")
        with wave.open(str(out / f"{name}.wav"), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
        db = lambda v: round(float(20 * np.log10(np.sqrt((v ** 2).mean()) + 1e-9)), 1)
        p = np.abs(np.fft.rfft(x.mean(0))) ** 2
        fr = np.fft.rfftfreq(x.shape[1], 1 / SR)
        bands = [round(float(100 * p[(fr >= a) & (fr < b)].sum() / p.sum()), 1) for a, b in ((20, 120), (120, 500), (500, 2000), (2000, 12000))]
        print(name, f"{x.shape[1] / SR:.2f}s rms {db(x)} dB peak {np.abs(x).max():.2f} bands% {bands}",
              "sections", [db(q) for q in np.array_split(x, 7, axis=1)], "loop jump", round(float(np.abs(x[:, 0] - x[:, -1]).max()), 3))
