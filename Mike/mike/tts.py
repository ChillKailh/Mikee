"""Локальный синтез речи Mike (100% офлайн, без облачных API).

Основной движок — нейросетевой офлайн-синтез Piper (поддержка русского и английского языков).
Запасной движок — встроенный офлайн-синтез Windows (SAPI5), если голосовая модель Piper ещё не установлена.
"""
import io
import os
import re
import subprocess
import sys
import threading
import wave

import numpy as np

import config

HERE = os.path.dirname(os.path.abspath(__file__))
VOICES_DIR = os.path.join(HERE, "voices")

_piper_voices = {}
_piper_lock = threading.Lock()
_cache = {}
_WARM_LOCK = threading.RLock()
_WARM_THREAD = None
_WARM_STOP = None
_WARM_RESTART = False

COMMON_PHRASES = [
    "Секунду.",
    "Окно открыто.",
    "Закрываю.",
    "Готово.",
    "Готово, вывел в окно.",
    "Хорошо, отменил.",
    "Снова слушаю.",
    "Хорошо, начинаем с чистого листа.",
]


def detect_language(text: str) -> str:
    """Определить язык фразы ('ru' или 'en') с учётом настройки VOICE_LANG."""
    preferred = str(getattr(config, "VOICE_LANG", "auto") or "auto").strip().lower()
    if preferred in ("ru", "en"):
        return preferred
    cyr = len(re.findall(r"[а-яА-ЯёЁ]", text or ""))
    lat = len(re.findall(r"[a-zA-Z]", text or ""))
    if lat > cyr and cyr == 0:
        return "en"
    if lat > cyr * 2 and lat >= 4:
        return "en"
    return "ru"


def _piper_model_path(lang: str = "ru") -> str:
    if lang == "en":
        voice_name = str(getattr(config, "VOICE_EN", "lessac") or "lessac").strip()
        candidates = [
            os.path.join(VOICES_DIR, f"en_US-{voice_name}-medium.onnx"),
            os.path.join(VOICES_DIR, f"en_GB-{voice_name}-medium.onnx"),
        ]
    else:
        voice_name = str(getattr(config, "VOICE", "dmitri") or "dmitri").strip()
        candidates = [
            os.path.join(VOICES_DIR, f"ru_RU-{voice_name}-medium.onnx"),
            os.path.join(VOICES_DIR, f"ru_RU-{voice_name}-low.onnx"),
        ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    if os.path.isdir(VOICES_DIR):
        prefix = "en_" if lang == "en" else "ru_"
        for fname in sorted(os.listdir(VOICES_DIR)):
            if fname.startswith(prefix) and fname.endswith(".onnx"):
                return os.path.join(VOICES_DIR, fname)
    return candidates[0]


def list_local_voices() -> list:
    """Список установленных локальных голосовых моделей Piper в каталоге voices/."""
    if not os.path.isdir(VOICES_DIR):
        return []
    voices = []
    for fname in sorted(os.listdir(VOICES_DIR)):
        if fname.endswith(".onnx"):
            lang = "en" if fname.startswith("en_") else ("ru" if fname.startswith("ru_") else "other")
            voices.append({"file": fname, "path": os.path.join(VOICES_DIR, fname), "lang": lang})
    return voices


def get_tts_status() -> dict:
    """Состояние локальной системы синтеза речи."""
    voices = list_local_voices()
    engine = _effective_engine()
    return {
        "engine": engine,
        "local_only": True,
        "voices_dir": VOICES_DIR,
        "installed_piper_voices": voices,
        "piper_available": len(voices) > 0,
        "sapi5_available": sys.platform == "win32",
        "voice_ru": getattr(config, "VOICE", "dmitri"),
        "voice_en": getattr(config, "VOICE_EN", "lessac"),
        "speed": float(getattr(config, "VOICE_SPEED", 1.0) or 1.0),
        "volume": float(getattr(config, "VOICE_VOLUME", 1.0) or 1.0),
        "lang": getattr(config, "VOICE_LANG", "auto"),
    }


def _effective_engine() -> str:
    raw = str(getattr(config, "TTS_ENGINE", "piper") or "piper").strip().lower()
    if raw in ("piper", "sapi5"):
        return raw
    return "piper"


def _get_piper(lang: str = "ru"):
    model_path = _piper_model_path(lang)
    with _piper_lock:
        cached = _piper_voices.get(model_path)
        if cached is not None:
            return cached
        from piper import PiperVoice, SynthesisConfig

        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Голосовая модель Piper не найдена: {model_path}")
        voice = PiperVoice.load(model_path)
        speed = max(0.5, min(2.0, float(getattr(config, "VOICE_SPEED", 1.0) or 1.0)))
        syn = SynthesisConfig(length_scale=1.0 / speed)
        _piper_voices[model_path] = (voice, syn)
        return voice, syn


def preload():
    """Предзагрузить локальный голос Piper, если файл модели присутствует."""
    if _effective_engine() == "piper" and os.path.isfile(_piper_model_path("ru")):
        try:
            _get_piper("ru")
        except Exception as exc:
            print(f"голос Piper (предзагрузка): {type(exc).__name__}")


def split_sentences(text: str) -> list:
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text or "") if p.strip()]
    merged = []
    for p in parts:
        if merged and len(p) < 12:
            merged[-1] += " " + p
        else:
            merged.append(p)
    return merged


def voice_fx(x: np.ndarray, sr: int) -> np.ndarray:
    """Лёгкая пространственная обработка и срез низкочастотного гула."""
    if len(x) == 0:
        return x.astype(np.float32)
    rng = np.random.default_rng(1)
    n = max(1, int(sr * 0.35))
    ir = rng.normal(0, 1, n) * np.exp(-np.linspace(0, 9, n))
    ir /= np.abs(ir).sum()
    wet = np.convolve(x, ir)[: len(x)]
    d = int(sr * 0.012)
    dbl = np.concatenate([np.zeros(d, dtype=np.float32), x[:-d]]) if d < len(x) else np.zeros_like(x)
    y = 0.82 * x + 0.22 * dbl + 0.55 * wet
    y = y - np.convolve(y, np.ones(200) / 200, mode="same")
    return (y / (np.abs(y).max() + 1e-9) * 0.9).astype(np.float32)


jarvis_fx = voice_fx  # совместимость со старыми тестами/вызовами


def _apply_volume_and_fx(audio: np.ndarray, sr: int) -> np.ndarray:
    if getattr(config, "VOICE_FX", False):
        audio = voice_fx(audio, sr)
    vol = max(0.0, min(1.5, float(getattr(config, "VOICE_VOLUME", 1.0) or 1.0)))
    if vol != 1.0:
        audio = np.clip(audio * vol, -1.0, 1.0).astype(np.float32)
    return audio.astype(np.float32)


def _piper_chunks(text: str, lang: str = "ru"):
    voice, syn = _get_piper(lang)
    for ch in voice.synthesize(text, syn_config=syn):
        yield _apply_volume_and_fx(ch.audio_float_array, ch.sample_rate), ch.sample_rate


def piper_synth(text: str, lang: str = None):
    """Синтезировать фразу локально через Piper; возвращает (audio, sr) или None."""
    lang = lang or detect_language(text)
    cache_key = (lang, text)
    if cache_key in _cache:
        return _cache[cache_key]
    try:
        chunks = list(_piper_chunks(text, lang=lang))
        if not chunks:
            return None
        sr = chunks[0][1]
        audio = np.concatenate([c[0] for c in chunks]).astype(np.float32)
        if len(text) <= 40:
            _cache[cache_key] = (audio, sr)
        return audio, sr
    except Exception as exc:
        print(f"голос Piper: {type(exc).__name__}: {str(exc)[:120]}")
        return None


def _sapi5_synth(text: str):
    """Запасной 100% офлайн-синтез через встроенный Windows SpeechSynthesizer."""
    if sys.platform != "win32" or not text.strip():
        return None
    speed = max(0.5, min(2.0, float(getattr(config, "VOICE_SPEED", 1.0) or 1.0)))
    rate = max(-10, min(10, int(round((speed - 1.0) * 6))))
    ps_script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.Rate = {rate};"
        "$ms = New-Object System.IO.MemoryStream;"
        "$s.SetOutputToWaveStream($ms);"
        "$t = [Console]::In.ReadToEnd();"
        "$s.Speak($t);"
        "$b = $ms.ToArray();"
        "[Console]::OpenStandardOutput().Write($b, 0, $b.Length);"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=15,
            check=True,
        )
        if not res.stdout:
            return None
        with wave.open(io.BytesIO(res.stdout), "rb") as wf:
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            sw = wf.getsampwidth()
            ch = wf.getnchannels()
        if sw == 2:
            arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            arr = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        if ch > 1:
            arr = arr.reshape(-1, ch).mean(axis=1)
        return _apply_volume_and_fx(arr, sr), sr
    except Exception as exc:
        print(f"голос SAPI5: {type(exc).__name__}")
        return None


def warm_cache(stop_event=None):
    """Заранее синтезировать частые фразы локально; можно остановить между фразами."""
    stop_event = stop_event if stop_event is not None else threading.Event()
    if _effective_engine() != "piper":
        return
    for phrase in COMMON_PHRASES:
        if stop_event.is_set():
            break
        piper_synth(phrase, lang="ru")


def _warm_worker(stop_event):
    global _WARM_THREAD, _WARM_RESTART
    try:
        warm_cache(stop_event)
    finally:
        current = threading.current_thread()
        with _WARM_LOCK:
            restart = _WARM_THREAD is current and _WARM_RESTART
            if restart:

                def restart_after_exit():
                    global _WARM_THREAD, _WARM_RESTART
                    current.join()
                    with _WARM_LOCK:
                        if _WARM_THREAD is current:
                            _WARM_THREAD = None
                            if _WARM_RESTART:
                                _WARM_RESTART = False
                                start_warm_cache()

                helper = threading.Thread(
                    target=restart_after_exit,
                    name="Mike-TTS-warm-restart",
                    daemon=True,
                )
                try:
                    helper.start()
                except Exception:
                    _WARM_THREAD = None
                    _WARM_RESTART = False
                    raise
            elif _WARM_THREAD is current:
                _WARM_THREAD = None


def start_warm_cache() -> bool:
    """Запустить не более одного потока прогрева TTS."""
    global _WARM_THREAD, _WARM_STOP, _WARM_RESTART
    with _WARM_LOCK:
        if _WARM_THREAD is not None and _WARM_THREAD.is_alive():
            if _WARM_STOP and _WARM_STOP.is_set():
                _WARM_RESTART = True
            return True
        stop_event = threading.Event()
        thread = threading.Thread(
            target=_warm_worker,
            args=(stop_event,),
            name="Mike-TTS-warm-cache",
            daemon=True,
        )
        _WARM_STOP, _WARM_THREAD = stop_event, thread
        try:
            thread.start()
        except Exception:
            _WARM_THREAD = None
            _WARM_STOP = None
            raise
        return True


def stop_warm_cache(timeout=1.0) -> bool:
    """Попросить прогрев завершиться и дождаться его в пределах тайм-аута."""
    global _WARM_RESTART
    with _WARM_LOCK:
        _WARM_RESTART = False
        stop_event, thread = _WARM_STOP, _WARM_THREAD
        if stop_event is not None:
            stop_event.set()
    if thread is None:
        return True
    if thread is threading.current_thread():
        return False
    thread.join(timeout=max(0.0, float(timeout)))
    return not thread.is_alive()


def clear_cache():
    """Сбросить кэш синтезированных фраз (например, при смене голоса или скорости)."""
    _cache.clear()
    with _piper_lock:
        _piper_voices.clear()


def synth_chunks(text: str, lang: str = None):
    """Отдаёт (звук, частота) по предложениям: 100% локально (Piper -> Windows SAPI5)."""
    engine = _effective_engine()
    for sentence in split_sentences(text):
        sentence_lang = lang or detect_language(sentence)
        if engine == "piper":
            res = piper_synth(sentence, lang=sentence_lang)
            if res is not None:
                yield res
                continue
        sapi = _sapi5_synth(sentence)
        if sapi is not None:
            yield sapi
