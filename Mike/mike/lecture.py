"""Запись лекции или созвона: микрофон + звук компьютера → WAV → расшифровка GigaAM у вас на ПК.

Звук пишется сразу на диск (16 кГц, моно), а не в память: полтора часа — ~170 МБ на каждый источник.
Записи лежат в %LOCALAPPDATA%\\Mike\\recordings (не в OneDrive) и удаляются через RECORDING_KEEP_DAYS дней.
"""
import glob
import os
import threading
import time
import wave
import warnings

import numpy as np

SR = 16000
BLOCK = SR // 2           # полсекунды
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Mike", "recordings")


class Recorder:
    def __init__(self):
        self.running = False
        self.started = 0.0
        self.title = ""
        self.paths = {}
        self.errors = []
        self._threads = []
        self._stop = threading.Event()

    def seconds(self) -> int:
        return int(time.time() - self.started) if self.running else 0

    def start(self, title: str, use_mic: bool = True, use_system: bool = True) -> list:
        """Начать запись. Возвращает список источников, которые удалось открыть."""
        import soundcard as sc
        os.makedirs(DATA_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        sources = []
        if use_mic:
            try:
                sources.append(("mic", sc.default_microphone()))
            except Exception as e:
                self.errors.append(f"микрофон: {e}")
        if use_system:
            try:
                spk = sc.default_speaker()
                sources.append(("system", sc.get_microphone(id=str(spk.name), include_loopback=True)))
            except Exception as e:
                self.errors.append(f"звук компьютера: {e}")
        if not sources:
            raise RuntimeError("не открылся ни микрофон, ни звук компьютера")
        self._stop.clear()
        self.paths, self._threads = {}, []
        self.title, self.started, self.running = title, time.time(), True
        for name, dev in sources:
            path = os.path.join(DATA_DIR, f"{stamp}-{name}.wav")
            self.paths[name] = path
            th = threading.Thread(target=self._record, args=(dev, path, name), daemon=True)
            th.start()
            self._threads.append(th)
        return [n for n, _ in sources]

    def _record(self, dev, path: str, name: str):
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")      # «data discontinuity» при нагрузке — не страшно
                    with dev.recorder(samplerate=SR, channels=1, blocksize=BLOCK) as rec:
                        while not self._stop.is_set():
                            data = rec.record(numframes=BLOCK)
                            mono = data.mean(axis=1) if data.ndim > 1 else data
                            w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())
            except Exception as e:
                self.errors.append(f"{name}: {type(e).__name__}: {e}")

    def stop(self) -> str:
        """Остановить и свести источники в один файл. Возвращает путь к нему."""
        self._stop.set()
        for th in self._threads:
            th.join(5)
        self.running = False
        return mix(list(self.paths.values()))


def _read(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def mix(paths: list) -> str:
    """Свести дорожки (микрофон и звук ПК) в одну. Каждую нормируем отдельно — тихий микрофон не потеряется."""
    paths = [p for p in paths if os.path.exists(p) and os.path.getsize(p) > 44]
    if not paths:
        raise RuntimeError("запись пустая")
    if len(paths) == 1:
        return paths[0]
    tracks = []
    for p in paths:
        a = _read(p).astype(np.float32) / 32768
        peak = float(np.percentile(np.abs(a), 99.9)) if len(a) else 0
        if peak > 0.003:                      # совсем тихую дорожку (никто не говорил) не усиливаем — только шум
            tracks.append(a * min(8.0, 0.5 / peak))
    if not tracks:
        tracks = [_read(paths[0]).astype(np.float32) / 32768]
    n = max(len(t) for t in tracks)
    out = np.zeros(n, dtype=np.float32)
    for t in tracks:
        out[:len(t)] += t
    out = np.clip(out, -1, 1)
    path = paths[0].rsplit("-", 1)[0] + "-mix.wav"
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype(np.int16).tobytes())
    for p in paths:
        os.remove(p)
    return path


def segments(audio: np.ndarray, max_sec: float = 22, min_sec: float = 8) -> list:
    """Куски до max_sec, разрезанные в самом тихом месте (паузе) — слова не рвутся пополам."""
    win = SR // 10
    out, pos, n = [], 0, len(audio)
    while pos < n:
        end = min(n, pos + int(max_sec * SR))
        if end < n:
            lo = pos + int(min_sec * SR)
            frames = audio[lo:end][: (end - lo) // win * win].reshape(-1, win)
            if len(frames):
                end = lo + int(np.argmin(np.abs(frames).mean(axis=1))) * win + win // 2
        out.append((pos, end))
        pos = end
    return out


def transcribe_file(path: str, transcribe, progress=None) -> str:
    """Расшифровать запись кусками; transcribe(audio_float32) -> текст; progress(доля 0..1)."""
    audio = _read(path).astype(np.float32) / 32768
    parts, segs = [], segments(audio)
    for i, (a, b) in enumerate(segs):
        chunk = audio[a:b]
        if float(np.abs(chunk).max(initial=0)) >= 0.01:     # тишина — пропускаем
            text = (transcribe(chunk) or "").strip()
            if text:
                parts.append(text)
        if progress and (i % 10 == 0 or i == len(segs) - 1):
            progress((i + 1) / len(segs))
    return " ".join(parts)


def cleanup(keep_days: int):
    for p in glob.glob(os.path.join(DATA_DIR, "*.wav")):
        try:
            if time.time() - os.path.getmtime(p) > keep_days * 86400:
                os.remove(p)
        except OSError:
            pass
