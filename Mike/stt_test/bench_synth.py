"""Проверка движков распознавания на синтезированной русской речи с шумом (когда нет записей голоса)."""
import os, sys, time, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mike"))
import importlib  # noqa: E402
importlib.import_module("cuda_setup")

SAMPLES = sys.argv[1] if len(sys.argv) > 1 else HERE
CLIPS = {"a": "Майк, открой окно.", "b2": "Открой блокнот.", "c": "Сегодня очень хорошая погода.",
         "wait": "Подожди.", "ostanov": "Остановись."}
rng = np.random.default_rng(0)


def norm(s):
    import re
    return re.sub(r"[^\w\s]", " ", s.lower().replace("ё", "е")).split()


def wer(ref, hyp):
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(len(r), 1)


def load(name):
    with wave.open(os.path.join(SAMPLES, f"tts_{name}.wav")) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    a = np.concatenate([np.zeros(4000, np.float32), a, np.zeros(8000, np.float32)])
    return (a + rng.normal(0, 0.008, len(a))).astype(np.float32)


def whisper(name, device, compute):
    from faster_whisper import WhisperModel
    m = WhisperModel(name, device=device, compute_type=compute)
    return lambda a: " ".join(s.text.strip() for s in m.transcribe(
        a, language="ru", vad_filter=True, beam_size=5, condition_on_previous_text=False)[0])


def gigaam():
    import onnx_asr
    m = onnx_asr.load_model("gigaam-v3-e2e-rnnt")
    return lambda a: str(m.recognize(a, sample_rate=16000))


if __name__ == "__main__":
    for label, make in [("Whisper small CPU", lambda: whisper("small", "cpu", "int8")),
                        ("Whisper turbo GPU", lambda: whisper("large-v3-turbo", "cuda", "float16")),
                        ("GigaAM v3", gigaam)]:
        run = make(); run(load("a"))
        errs, ts, outs = [], [], []
        for k, ref in CLIPS.items():
            t = time.time(); h = run(load(k)); ts.append(time.time() - t); errs.append(wer(ref, h)); outs.append(h)
        print(f"{label}: ошибок {np.mean(errs) * 100:.0f}%, {np.mean(ts):.2f} с/фраза | " + " | ".join(outs), flush=True)
