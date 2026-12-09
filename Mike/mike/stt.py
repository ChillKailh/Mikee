"""Распознавание речи Mike. Движки (config.STT_ENGINE):
  gigaam       — GigaAM v3 от Сбера, обучена на русской речи, с пунктуацией (onnx-asr, процессор);
  whisper-gpu  — Whisper large-v3-turbo на видеокарте NVIDIA;
  whisper-cpu  — Whisper small на процессоре (запасной, работает везде).
Если выбранный движок не запустился, Mike переходит на whisper-cpu.
"""
import gc
import threading
import time

import numpy as np

import config

SR = 16000
SILENCE_PEAK = 0.005  # мягкий порог для тихих ноутбучных микрофонов Realtek
_engine = None
NAME = {
    "gigaam": "GigaAM v3 (локально)",
    "whisper-gpu": "Whisper large-v3-turbo (видеокарта)",
    "whisper-cpu": "Whisper small (процессор)",
}.get(config.STT_ENGINE, "Whisper small (процессор)")
IDLE_UNLOAD = 600
_lock = threading.RLock()
_infer_lock = threading.Lock()
_active = 0
_last_used = 0.0
_warming = False
_watching = False



_HALLUCINATIONS = (
    "субтитры сделал",
    "субтитры подготовил",
    "продолжение следует",
    "спасибо за просмотр",
    "подписывайтесь на канал",
    "dimatorzok",
)


def prepare_audio(audio: np.ndarray) -> np.ndarray:
    """Убрать DC-смещение и мягко нормализовать тихий микрофон (до 12x усиления, пик 0.85)."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return arr
    arr = arr - float(np.mean(arr))
    peak = float(np.abs(arr).max(initial=0.0))
    if peak < SILENCE_PEAK:
        return arr
    target = 0.85
    if peak < target:
        gain = min(12.0, target / peak)
        arr = np.clip(arr * gain, -1.0, 1.0).astype(np.float32)
    return arr


def clean_transcript(text: str) -> str:
    """Отсечь известные артефакты/галлюцинации Whisper на тишине."""
    t = str(text or "").strip()
    if not t:
        return ""
    low = t.lower()
    if any(h in low for h in _HALLUCINATIONS) and len(low) < 70:
        return ""
    return t


def _whisper(model: str, device: str, compute: str):
    if device == "cuda":
        import importlib
        importlib.import_module("cuda_setup")  # подключает DLL библиотек CUDA из pip-пакетов nvidia-*
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device=device, compute_type=compute)

    def run(audio: np.ndarray, hint: bool) -> str:
        segs, _ = m.transcribe(audio, language="ru", vad_filter=True, beam_size=5,
                               initial_prompt=config.WHISPER_HINT if hint else None,
                               condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs).strip()

    run(np.zeros(SR, dtype=np.float32), False)  # прогрев (и проверка, что устройство работает)
    return run


def _gigaam():
    """GigaAM в сжатой версии int8: ~250 МБ памяти вместо ~900 при той же точности (замер на 30 фразах:
    9,6% против 9,1% «ошибок», почти все — «5» вместо «пять») и чуть быстрее. Без резерва памяти onnxruntime."""
    import onnx_asr
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False
    quant = getattr(config, "GIGAAM_QUANT", "int8") or None
    try:
        m = onnx_asr.load_model(config.GIGAAM_MODEL, quantization=quant, sess_options=so)
    except Exception as e:   # сжатая не скачалась — полная
        print(f"GigaAM int8 недоступна ({type(e).__name__}) — загружаю полную")
        m = onnx_asr.load_model(config.GIGAAM_MODEL, sess_options=so)

    def run(audio: np.ndarray, hint: bool) -> str:
        if float(np.abs(audio).max(initial=0)) < SILENCE_PEAK:   # тишина — сжатая модель иногда «слышит» «Спасибо»
            return ""
        return str(m.recognize(audio.astype(np.float32), sample_rate=SR)).strip()

    run(np.zeros(SR, dtype=np.float32), False)
    return run


def _start_idle_watcher():
    """Запустить контроль простоя; сбой фонового потока не отменяет загрузку модели."""
    global _watching
    if _watching:
        return
    try:
        watcher = threading.Thread(target=_watch_idle, daemon=True, name="stt-idle-unload")
        watcher.start()
    except Exception as e:
        print(f"не удалось запустить контроль простоя STT: {type(e).__name__}")
    else:
        _watching = True


def load():
    """Загрузить выбранный движок один раз; конкурентные вызовы ждут ту же загрузку."""
    global _engine, NAME, _last_used
    with _lock:
        if _engine is not None:
            _last_used = time.monotonic()
            _start_idle_watcher()
            return
        choice = config.STT_ENGINE
        makers = {
            "gigaam": ("GigaAM v3", _gigaam),
            "whisper-gpu": ("Whisper large-v3-turbo (видеокарта)",
                            lambda: _whisper("large-v3-turbo", "cuda", "int8_float16")),
            "whisper-cpu": ("Whisper small (процессор)",
                            lambda: _whisper(config.WHISPER_MODEL, "cpu", "int8")),
        }
        for key in (choice, "whisper-gpu", "whisper-cpu"):
            label, make = makers.get(key, makers["whisper-cpu"])
            try:
                engine = make()
                _engine, NAME = engine, label
                _last_used = time.monotonic()
                print(f"Распознавание речи: {NAME}")
                _start_idle_watcher()
                return
            except Exception as e:
                print(f"распознавание «{label}» не запустилось: {type(e).__name__}: {str(e)[:150]}")
        raise RuntimeError("не удалось загрузить распознавание речи")


def warm():
    """Загрузить распознавание в фоне после начала записи, не задерживая микрофон."""
    global _warming
    with _lock:
        if _engine is not None or _warming:
            return False
        _warming = True

    def work():
        global _warming
        try:
            load()
        except Exception as e:
            print(f"распознавание речи не загрузилось: {type(e).__name__}")
        finally:
            with _lock:
                _warming = False

    thread = threading.Thread(target=work, daemon=True, name="stt-warm")
    try:
        thread.start()
    except Exception as e:
        with _lock:
            _warming = False
        print(f"не удалось запустить предварительную загрузку STT: {type(e).__name__}")
        return False
    return True


def unload_if_idle(now=None):
    """Выгрузить STT только когда он долго простаивал и нет активной расшифровки."""
    global _engine, NAME
    now = time.monotonic() if now is None else now
    with _lock:
        if _engine is None or _active or now - _last_used < IDLE_UNLOAD:
            return False
        _engine = None
        NAME = {
            "gigaam": "GigaAM v3 (загрузится при речи)",
            "whisper-gpu": "Whisper large-v3-turbo (загрузится при речи)",
            "whisper-cpu": "Whisper small (загрузится при речи)",
        }.get(config.STT_ENGINE, "Whisper small (загрузится при речи)")
    gc.collect()
    return True


def _watch_idle():
    while True:
        time.sleep(60)
        unload_if_idle()


def transcribe(audio: np.ndarray, hint: bool = True) -> str:
    """Расшифровать; при необходимости загрузить модель и не выгружать её во время работы."""
    global _active, _last_used
    if len(audio) < SR * 0.4:
        return ""
    with _infer_lock:
        with _lock:
            if _engine is None:
                load()
            engine = _engine
            _active += 1
            _last_used = time.monotonic()
        try:
            norm_audio = prepare_audio(audio)
            if float(np.abs(norm_audio).max(initial=0.0)) < SILENCE_PEAK:
                return ""
            return clean_transcript(engine(norm_audio, hint))
        finally:
            with _lock:
                _active = max(0, _active - 1)
                _last_used = time.monotonic()
