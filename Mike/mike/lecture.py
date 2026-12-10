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


class TranscriptionJob:
    """Один долгий job расшифровки; активную задачу нельзя незаметно бросить при выходе."""
    def __init__(self):
        self._lock = threading.Lock()
        self._thread = None

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self, target, name="Mike-lecture-transcription") -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False

            def run():
                try:
                    target()
                finally:
                    with self._lock:
                        if self._thread is threading.current_thread():
                            self._thread = None

            thread = threading.Thread(target=run, name=name, daemon=True)
            self._thread = thread
            try:
                thread.start()
            except Exception:
                self._thread = None
                raise
            return True

    def wait(self, timeout=None) -> bool:
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        with self._lock:
            return self._thread is None or not self._thread.is_alive()


class Recorder:
    def __init__(self, out_dir: str = "", include_system: bool = True):
        self.out_dir = str(out_dir or "").strip() or DATA_DIR
        self.default_use_system = bool(include_system)
        self.running = False
        self.started = 0.0
        self.title = ""
        self.paths = {}
        self.errors = []
        self._threads = []
        self._stop = threading.Event()
        self._stop.set()
        self._lock = threading.RLock()
        self._stop_lock = threading.Lock()
        self._finalizing = False
        self.output_path = ""

    @property
    def busy(self) -> bool:
        """Запись ещё пишется или её дорожки сейчас сводятся в итоговый WAV."""
        with self._lock:
            return self.running or self._finalizing

    def seconds(self) -> int:
        return int(time.time() - self.started) if self.running else 0

    def start(self, title: str = "Запись", use_mic: bool = True, use_system: bool = None) -> list:
        """Начать запись. Нельзя запускать новый сеанс поверх незавершённых потоков."""
        with self._lock:
            if self.running or self._finalizing or any(thread.is_alive() for thread in self._threads):
                raise RuntimeError("Предыдущая запись ещё не завершена.")
            eff_system = self.default_use_system if use_system is None else bool(use_system)
            target_dir = self.out_dir or DATA_DIR
            os.makedirs(target_dir, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            sources = []
            sc = None
            try:
                import soundcard as _sc
                sc = _sc
            except Exception as e:
                self.errors.append(f"soundcard: {e}")
            if use_mic:
                if sc is not None:
                    try:
                        sources.append(("mic", sc.default_microphone(), "soundcard"))
                    except Exception as e:
                        self.errors.append(f"микрофон (soundcard): {e}")
                if not any(s[0] == "mic" for s in sources):
                    try:
                        import sounddevice as _sd  # noqa: F401
                        sources.append(("mic", None, "sounddevice"))
                    except Exception as e:
                        self.errors.append(f"микрофон (sounddevice): {e}")
            if eff_system and sc is not None:
                try:
                    spk = sc.default_speaker()
                    sources.append(("system", sc.get_microphone(id=str(spk.name), include_loopback=True), "soundcard"))
                except Exception as e:
                    self.errors.append(f"звук компьютера: {e}")
            if not sources:
                raise RuntimeError("не открылся ни микрофон, ни звук компьютера")

            stop_event = threading.Event()
            self._stop = stop_event
            self.paths, self._threads = {}, []
            self.output_path = ""
            self.title, self.started, self.running = str(title or "Запись"), time.time(), True
            started = []
            try:
                for name, dev, backend in sources:
                    path = os.path.join(target_dir, f"{stamp}-{name}.wav")
                    self.paths[name] = path
                    target_fn = self._record if backend == "soundcard" else self._record_sounddevice
                    args = (dev, path, name, stop_event) if backend == "soundcard" else (path, name, stop_event)
                    thread = threading.Thread(
                        target=target_fn, args=args,
                        name=f"Mike-record-{name}", daemon=True)
                    thread.start()
                    started.append(thread)
                self._threads = started
            except Exception:
                stop_event.set()
                for thread in started:
                    thread.join(timeout=1)
                self._threads = [thread for thread in started if thread.is_alive()]
                self.running = bool(self._threads)
                raise
            return [name for name, _, _ in sources]

    def _record(self, dev, path: str, name: str, stop_event):
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")      # «data discontinuity» при нагрузке — не страшно
                    with dev.recorder(samplerate=SR, channels=1, blocksize=BLOCK) as rec:
                        while not stop_event.is_set():
                            data = rec.record(numframes=BLOCK)
                            mono = data.mean(axis=1) if data.ndim > 1 else data
                            w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())
            except Exception as e:
                self.errors.append(f"{name}: {type(e).__name__}: {e}")

    def _record_sounddevice(self, path: str, name: str, stop_event):
        import sounddevice as sd
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            try:
                with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=BLOCK) as stream:
                    while not stop_event.is_set():
                        data, _ = stream.read(BLOCK)
                        mono = data.mean(axis=1) if data.ndim > 1 else data
                        w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())
            except Exception as e:
                self.errors.append(f"{name}: {type(e).__name__}: {e}")

    def stop(self, timeout: float = 5.0) -> str:
        """Остановить все дорожки; смешивать их только после реального выхода worker."""
        with self._stop_lock:
            with self._lock:
                if not self._threads:
                    if self.output_path:
                        return self.output_path
                    raise RuntimeError("Сейчас запись не выполняется.")
                stop_event = self._stop
                threads = list(self._threads)
                paths = list(self.paths.values())
                stop_event.set()

            deadline = time.monotonic() + max(0.0, float(timeout))
            for thread in threads:
                thread.join(timeout=max(0.0, deadline - time.monotonic()))
            alive = [thread for thread in threads if thread.is_alive()]
            if alive:
                names = ", ".join(thread.name for thread in alive)
                raise TimeoutError(f"Не удалось остановить аудиопотоки: {names}")

            with self._lock:
                if self._threads == threads:
                    self._threads = []
                    self.running = False
                self._finalizing = True
            try:
                output = mix(paths)
            except Exception:
                # Исходные дорожки остаются на диске даже если сведение не получилось.
                with self._lock:
                    self.output_path = next((path for path in paths if os.path.isfile(path)), "")
                    self._finalizing = False
                raise
            with self._lock:
                self.output_path = output
                self._finalizing = False
            return output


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
