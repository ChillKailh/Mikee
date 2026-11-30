"""Сравнение моделей распознавания речи на ваших записях: % ошибок в словах (WER) и скорость."""
import glob, os, re, sys, time, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mike"))
import cuda_setup  # noqa: E402  — подключает DLL CUDA из pip-пакетов nvidia-*
from record import PHRASES  # noqa: E402

HINT = ("Майк, открой окно. Майк, выведи текстом. Научись. Запомни команду. "
        "Какие у тебя навыки. Открой хром. Открой блокнот. Новый разговор. Да. Нет.")


def norm(s):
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


def load(path):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


files = sorted(glob.glob(os.path.join(HERE, "phrase_*.wav")), key=lambda p: int(re.findall(r"\d+", os.path.basename(p))[0]))
audios = [load(f) for f in files]
refs = PHRASES[: len(audios)]


def whisper_engine(name, device, compute):
    from faster_whisper import WhisperModel
    m = WhisperModel(name, device=device, compute_type=compute)
    def run(a):
        segs, _ = m.transcribe(a, language="ru", vad_filter=True, beam_size=5, initial_prompt=HINT,
                               condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs)
    return run


def gigaam_engine(name):
    import onnx_asr
    m = onnx_asr.load_model(name)
    def run(a):
        return m.recognize(a, sample_rate=16000)
    return run


CANDIDATES = [
    ("Whisper small, процессор (сейчас)", lambda: whisper_engine("small", "cpu", "int8")),
    ("Whisper large-v3-turbo, видеокарта", lambda: whisper_engine("large-v3-turbo", "cuda", "float16")),
    ("GigaAM v3 (Сбер), процессор", lambda: gigaam_engine("gigaam-v3-e2e-rnnt")),
]

results = []
for label, make in CANDIDATES:
    try:
        t = time.time(); run = make(); load_s = time.time() - t
        run(audios[0])  # прогрев
        errs, times, outs = [], [], []
        for a, ref in zip(audios, refs):
            t = time.time(); hyp = run(a); times.append(time.time() - t)
            errs.append(wer(ref, hyp)); outs.append(hyp)
        results.append((label, np.mean(errs), np.mean(times)))
        print(f"\n=== {label}: ошибок {np.mean(errs) * 100:.0f}%, {np.mean(times):.2f} с на фразу (загрузка {load_s:.0f} с)")
        for ref, hyp, e in zip(refs, outs, errs):
            mark = "✓" if e == 0 else f"{e * 100:.0f}%"
            print(f"  [{mark:>4}] {hyp}")
    except Exception as e:
        print(f"\n=== {label}: не удалось запустить — {type(e).__name__}: {str(e)[:200]}")

print("\nИТОГ:")
for label, e, t in sorted(results, key=lambda x: x[1]):
    print(f"  {e * 100:4.0f}% ошибок · {t:.2f} с/фраза · {label}")
