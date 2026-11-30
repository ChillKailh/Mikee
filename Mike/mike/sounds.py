"""Звуковые подсказки Mike: «слушаю» (начал слышать вас) и «услышал» (команда принята).

Звуки синтезируются один раз (numpy → WAV в cache) — без внешних файлов. Играются через winsound
(отдельно от голоса Mike, который идёт через sounddevice), выключаются настройкой SOUND_CUES.
"""
import os
import wave
import winsound

import numpy as np

import config

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache", "sounds")
RATE = 44100

# (частота, начало, длительность, громкость) — короткие тоны с мягкой атакой и затуханием
SOUNDS = {
    "listen": [(784, 0.000, 0.11, 0.22), (1175, 0.065, 0.16, 0.20)],   # восходящий «блип»: слушаю
    "heard": [(1047, 0.000, 0.09, 0.16)],                               # короткий мягкий «тик»: услышал
    "cancel": [(880, 0.000, 0.09, 0.15), (587, 0.06, 0.13, 0.15)],     # нисходящий: отменено
}


def _tone(freq, dur, vol):
    t = np.arange(int(dur * RATE)) / RATE
    attack = np.minimum(1.0, t / 0.008)                     # без щелчка в начале
    env = attack * np.exp(-t * 26)                          # быстрое мягкое затухание
    wave_ = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)   # немного «стекла»
    return vol * env * wave_ / 1.25


def _render(parts) -> np.ndarray:
    total = max(start + dur for _, start, dur, _ in parts) + 0.02
    out = np.zeros(int(total * RATE))
    for freq, start, dur, vol in parts:
        s = int(start * RATE)
        tone = _tone(freq, dur, vol)
        out[s:s + len(tone)] += tone
    return np.clip(out, -1, 1)


def path(name: str) -> str:
    p = os.path.join(CACHE, name + ".wav")
    if not os.path.exists(p):
        os.makedirs(CACHE, exist_ok=True)
        data = (_render(SOUNDS[name]) * 32767).astype("<i2")
        with wave.open(p, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data.tobytes())
    return p


def duration(name: str) -> float:
    parts = SOUNDS[name]
    return max(start + dur for _, start, dur, _ in parts)


def play(name: str, wait: bool = False):
    """wait=True — дождаться конца звука (перед записью: иначе микрофон услышит сам звук)."""
    if not getattr(config, "SOUND_CUES", True) or name not in SOUNDS:
        return
    try:
        flags = winsound.SND_FILENAME | winsound.SND_NODEFAULT | (0 if wait else winsound.SND_ASYNC)
        winsound.PlaySound(path(name), flags)
    except RuntimeError:
        pass
