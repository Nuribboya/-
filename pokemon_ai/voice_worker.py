"""AI 목소리를 만드는 별도 프로그램. show.py 가 띄우고 한 줄에 하나씩 일을 준다 (다른 파이썬 환경에서 돌아서 pokemon_ai 를 쓰지 않는다).

받는 줄: {"id":1,"text":"...","voice":"am_puck","speed":1.1,"effect":""}
주는 줄: {"ready":true} / {"id":1,"path":"...ogg","seconds":2.1,"took":0.8} / {"id":1,"error":"..."}
"""

import json
import os
import sys
import time

KEEP = 16          # 번갈아 쓰는 파일 수. 에뮬레이터는 파일을 통째로 읽고 놓으므로 말한 뒤에는 덮어써도 된다
OUT_RATE = 44100   # 에뮬레이터가 받는 소리
PATIENCE = 40.0    # 초: 다른 프로그램이 잡고 있는 파일을 기다리는 시간
ENGLISH = ("phon", "intonations", "en_dict", os.path.join("lang", "gmw", "en"))     # espeak-ng 이 영어를 읽을 때 쓰는 자료


def robot(np, x, rate):
    """GLITCH: 살짝 떨리고 겹치는 기계 목소리"""
    y = 0.72 * x + 0.4 * x * np.sin(2 * np.pi * 70 * np.arange(len(x)) / rate)
    d = int(0.011 * rate)
    y[d:] += 0.35 * x[:-d]
    return y


def copy(src, dst):
    """파일 하나를 옮긴다. 이미 같은 것이 있으면 그대로 둔다. 안 되면 그 이유를 돌려준다"""
    import filecmp
    import shutil
    try:
        if not (os.path.exists(dst) and filecmp.cmp(src, dst)):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
        return ""
    except OSError as e:
        return e.strerror or type(e).__name__


def plain_data():
    """espeak-ng 은 한글이 든 폴더 이름을 열지 못한다: 그럴 때만 발음 자료를 영문 이름의 폴더로 옮겨 쓴다.

    사용자 PC: 방금 깐 364개 가운데 쓰지도 않는 다른 언어의 파일 하나를 다른 프로그램이 잡고 있어서 (WinError 32) 설치 전체가
    실패했다. 영어에 쓰는 것만 옮기고, 잡혀 있으면 기다렸다가 그것만 다시 한다"""
    import tempfile
    import espeakng_loader
    here = str(espeakng_loader.get_data_path())
    if here.isascii():
        return None
    to = os.path.join(os.environ.get("PROGRAMDATA") or tempfile.gettempdir(), "pokemon_ai_voice", os.path.basename(here))
    names = [os.path.relpath(os.path.join(d, f), here) for d, _, files in os.walk(here) for f in files]
    left, end = {n: "" for n in names if n.startswith(ENGLISH)}, time.time() + PATIENCE
    while True:
        left = {n: why for n in left if (why := copy(os.path.join(here, n), os.path.join(to, n)))}
        if not left:
            return to
        if time.time() > end:
            raise OSError("; ".join(f"{n}: {why}" for n, why in list(left.items())[:3]))
        time.sleep(0.5)


def main(model_dir, out_dir, threads):
    out = sys.stdout                       # 라이브러리가 찍는 글이 답에 섞이지 않게
    sys.stdout = sys.stderr

    def reply(**d):
        out.write(json.dumps(d) + "\n")
        out.flush()

    try:
        import numpy as np
        import onnxruntime as ort
        import soundfile as sf
        from kokoro_onnx import EspeakConfig, Kokoro
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = threads
        opt.add_session_config_entry("session.intra_op.allow_spinning", "0")     # 쉬는 동안 CPU 를 쓰지 않게
        session = ort.InferenceSession(os.path.join(model_dir, "kokoro.onnx"), opt, providers=["CPUExecutionProvider"])
        k = Kokoro.from_session(session, os.path.join(model_dir, "voices.bin"),
                                espeak_config=EspeakConfig(data_path=plain_data()))
        k.create("Ready.", voice="am_puck", speed=1.0, lang="en-us")              # 첫 번은 느리다
        os.makedirs(out_dir, exist_ok=True)
    except Exception as e:
        reply(error=f"{type(e).__name__}: {e}"[:300])
        return 1
    reply(ready=True)
    n = 0
    for line in sys.stdin:
        try:
            job = json.loads(line)
        except ValueError:
            continue
        try:
            t0 = time.time()
            voice = job["voice"]
            x, rate = k.create(job["text"], voice=voice, speed=float(job["speed"]), lang="en-gb" if voice[0] == "b" else "en-us")
            x = np.asarray(x, dtype=np.float64)
            if job.get("effect") == "robot":
                x = robot(np, x, rate)
            m = round(len(x) * OUT_RATE / rate)
            spec = np.fft.rfft(x)
            full = np.zeros(m // 2 + 1, dtype=complex)
            full[:len(spec)] = spec[:len(full)]
            x = np.fft.irfft(full, m) * (m / len(x))
            x *= 0.8 / max(float(np.abs(x).max()), 1e-6)
            n += 1
            path = os.path.abspath(os.path.join(out_dir, f"say{n % KEEP:02d}.ogg"))
            stereo = np.repeat(x[:, None], 2, axis=1).astype("float32")
            with sf.SoundFile(path, "w", OUT_RATE, 2, format="OGG", subtype="VORBIS") as f:
                for i in range(0, m, 4096):              # 한 번에 길게 쓰면 멈추는 판이 있다
                    f.write(stereo[i:i + 4096])
            reply(id=job["id"], path=path, seconds=round(m / OUT_RATE, 2), took=round(time.time() - t0, 2))
        except Exception as e:
            reply(id=job.get("id"), error=f"{type(e).__name__}: {e}"[:300])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
