"""Синтез речи Mike.

Основной движок — нейросетевые голоса Microsoft Edge (нужен интернет, текст реплики уходит в Microsoft).
Запасной — Piper (офлайн): если сервер не ответил, фраза всё равно прозвучит.
"""
import asyncio
import io
import os
import re
import threading
import time

import numpy as np

import config

HERE = os.path.dirname(os.path.abspath(__file__))
EDGE_SR = 24000

_piper = None
_piper_syn = None
_cache = {}  # готовый звук частых коротких фраз («Секунду.», «Окно открыто.»)
_WARM_LOCK = threading.RLock()
_WARM_THREAD = None
_WARM_STOP = None
_WARM_RESTART = False


def _get_piper():
    global _piper, _piper_syn
    if _piper is None:
        from piper import PiperVoice, SynthesisConfig
        _piper = PiperVoice.load(os.path.join(HERE, "voices", f"ru_RU-{config.VOICE}-medium.onnx"))
        _piper_syn = SynthesisConfig(length_scale=1.0 / config.VOICE_SPEED)
    return _piper, _piper_syn


def preload():
    """Офлайн-голос Piper (~80 МБ) держим в памяти, только если он основной. Если основной — Fish или Edge,
    Piper загрузится сам при первом сбое сети (≈1,5 с один раз)."""
    if config.TTS_ENGINE == "piper":
        _get_piper()


def split_sentences(text: str) -> list:
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    merged = []
    for p in parts:  # совсем короткие куски приклеиваем к предыдущему — меньше обращений к серверу
        if merged and len(p) < 12:
            merged[-1] += " " + p
        else:
            merged.append(p)
    return merged


# ---------- Edge ----------
async def _edge_bytes(text: str) -> bytes:
    import edge_tts
    data = b""
    comm = edge_tts.Communicate(text, config.EDGE_VOICE, rate=config.EDGE_RATE, pitch=config.EDGE_PITCH)
    async for m in comm.stream():
        if m["type"] == "audio":
            data += m["data"]
    if not data:
        raise RuntimeError("пустой ответ")
    return data


def _decode_mp3(data: bytes) -> np.ndarray:
    import av
    c = av.open(io.BytesIO(data))
    r = av.AudioResampler(format="flt", layout="mono", rate=EDGE_SR)
    parts = [f.to_ndarray().reshape(-1) for fr in c.decode(audio=0) for f in r.resample(fr)]
    c.close()
    return np.concatenate(parts).astype(np.float32)


def edge_synth(text: str):
    """Звук фразы голосом Edge или None, если сервер не ответил.
    Повтор только при мгновенном отказе; если сервер завис — сразу запасной голос."""
    if text in _cache:
        return _cache[text]
    for attempt in range(2):
        t0 = time.time()
        try:
            audio = _decode_mp3(asyncio.run(asyncio.wait_for(_edge_bytes(text), config.EDGE_TIMEOUT)))
            if config.VOICE_FX:
                audio = jarvis_fx(audio, EDGE_SR)
            if len(text) <= 40:
                _cache[text] = audio
            return audio
        except Exception as e:
            print(f"голос Edge: {type(e).__name__}")
            if time.time() - t0 > 2.5:
                break
    return None


COMMON_PHRASES = ["Секунду.", "Майк на связи.", "Окно открыто.", "Закрываю.", "Готово.",
                  "Готово, вывел в окно.", "Хорошо, отменил.", "Снова слушаю.", "Хорошо, начинаем с чистого листа."]


def warm_cache(stop_event=None):
    """Заранее синтезировать частые фразы; можно остановить между сетевыми запросами."""
    stop_event = stop_event if stop_event is not None else threading.Event()
    synth = {"edge": edge_synth, "fish": fish_synth}.get(config.TTS_ENGINE)
    if synth is None or (config.TTS_ENGINE == "fish" and not fish_key()):
        return
    for phrase in COMMON_PHRASES:
        if stop_event.is_set():
            break
        synth(phrase)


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

                helper = threading.Thread(target=restart_after_exit,
                                          name="Mike-TTS-warm-restart", daemon=True)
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
        thread = threading.Thread(target=_warm_worker, args=(stop_event,),
                                  name="Mike-TTS-warm-cache", daemon=True)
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


# ---------- обработка «как у Джарвиса» ----------
def jarvis_fx(x: np.ndarray, sr: int) -> np.ndarray:
    """Тонкое удвоение голоса, небольшое «пространство», срез гула."""
    rng = np.random.default_rng(1)
    n = int(sr * 0.35)
    ir = rng.normal(0, 1, n) * np.exp(-np.linspace(0, 9, n))
    ir /= np.abs(ir).sum()
    wet = np.convolve(x, ir)[: len(x)]
    d = int(sr * 0.012)
    dbl = np.concatenate([np.zeros(d, dtype=np.float32), x[:-d]])
    y = 0.82 * x + 0.22 * dbl + 0.55 * wet
    y = y - np.convolve(y, np.ones(200) / 200, mode="same")  # срез низких частот (гула)
    return (y / (np.abs(y).max() + 1e-9) * 0.9).astype(np.float32)


# ---------- Fish Audio (голос «Джарвис 2.0») ----------
FISH_SR = 24000
_fish = None
_fish_warned = False


def fish_key() -> str:
    """Ключ API: переменная окружения FISH_API_KEY или файл fish_api_key.txt рядом с mike.py."""
    key = os.environ.get("FISH_API_KEY", "").strip()
    if not key:
        import secret_store      # зашифрованный fish_api_key.secret (старый .txt шифруется при первом чтении)
        key = secret_store.read("fish_api_key")
    return key


def fish_synth(text: str):
    """Звук фразы голосом Fish Audio или None (нет ключа или сервер не ответил)."""
    global _fish, _fish_warned
    if text in _cache:
        return _cache[text]
    key = fish_key()
    if not key:
        if not _fish_warned:
            print("Fish Audio: нет ключа (fish_api_key.txt) — говорю запасным голосом")
            _fish_warned = True
        return None
    try:
        from fishaudio import FishAudio
        from fishaudio.types.tts import TTSConfig
        if _fish is None:
            _fish = FishAudio(api_key=key, timeout=config.FISH_TIMEOUT)
        pcm = _fish.tts.convert(
            text=text, reference_id=config.FISH_VOICE_ID, model=config.FISH_MODEL,
            speed=config.FISH_SPEED, config=TTSConfig(format="pcm", sample_rate=FISH_SR, latency="balanced"))
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
        if config.VOICE_FX:
            audio = jarvis_fx(audio, FISH_SR)
        if len(text) <= 40:
            _cache[text] = audio
        return audio
    except Exception as e:
        print(f"Fish Audio: {type(e).__name__}: {str(e)[:120]}")
        return None


# ---------- общий интерфейс ----------
def synth_chunks(text: str):
    """Отдаёт (звук, частота) по предложениям: первое можно играть, пока готовятся следующие."""
    if config.TTS_ENGINE == "fish":
        for sentence in split_sentences(text):
            audio = fish_synth(sentence)
            if audio is not None:
                yield audio, FISH_SR
            else:
                yield from _piper_chunks(sentence)
    elif config.TTS_ENGINE == "edge":
        for sentence in split_sentences(text):
            audio = edge_synth(sentence)
            if audio is not None:
                yield audio, EDGE_SR
            else:
                print("голос Edge недоступен — говорю запасным голосом")
                yield from _piper_chunks(sentence)
    else:
        yield from _piper_chunks(text)


def _piper_chunks(text: str):
    voice, syn = _get_piper()
    for ch in voice.synthesize(text, syn_config=syn):
        yield ch.audio_float_array, ch.sample_rate
