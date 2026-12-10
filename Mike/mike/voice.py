"""Голос Mike: озвучка ответов (в том числе потоковая), микрофон, запись фразы, распознавание речи,
проверка слова «Майк», счётчик отказов по чужой речи.

Перенесено из mike.py. Тяжёлые STT и wake-модели загружаются лениво при первом использовании.
Что делать с услышанной фразой (handle_wake_audio, handle_followup_audio, wake_loop) и begin_listening
остаются в mike.py: им нужны process_text и база знаний.
"""
import collections
import difflib
import queue
import re
import threading
import time

import keyboard
import numpy as np
import sounddevice as sd

import audio_devices
import config
import stt
import tts
from vad_gate import should_run_vad
from core import busy, state, ui


SAMPLE_RATE = 16000


# ---------- Голос (tts.py: Microsoft Edge Neural, запасной — офлайн Piper) ----------
print("Загружаю голос...")


tts.preload()


_speak_gen = 0                    # номер текущей реплики: новая реплика или стоп отменяют старую


_speaking = threading.Event()
# sd.play и sd.stop работают с одним общим потоком звука; одновременный вызов из двух потоков
# («стоп» в окне + поток озвучки) ронял Mike с 0xc0000005 — поэтому только по очереди
_sd_lock = threading.Lock()


_listen_cancel = threading.Event()  # кнопка «отмена» на плашке «СЛУШАЮ»: бросить запись, ничего не выполнять
_voice_shutdown = threading.Event()  # закрытие Mike: остановить захват и не открывать микрофон повторно
_SPEECH_LOCK = threading.RLock()
_SPEECH_THREADS = set()


def _start_speech_thread(target, args=(), name="Mike-speech"):
    """Запустить worker синтеза/проигрывания и сохранить ссылку до его фактического выхода."""
    with _SPEECH_LOCK:
        if _voice_shutdown.is_set():
            return None

        def run():
            try:
                target(*args)
            finally:
                with _SPEECH_LOCK:
                    _SPEECH_THREADS.discard(threading.current_thread())

        thread = threading.Thread(target=run, name=name, daemon=True)
        _SPEECH_THREADS.add(thread)
        try:
            thread.start()
        except Exception:
            _SPEECH_THREADS.discard(thread)
            raise
        return thread


def _stream_texts(inbox, generation):
    """Читать потоковые предложения с тайм-аутом, чтобы отмена не ждала feed()."""
    while generation == _speak_gen and not _voice_shutdown.is_set():
        try:
            item = inbox.get(timeout=0.1)
        except queue.Empty:
            continue
        if item is None:
            return
        yield item


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)        # блоки кода не читаем вслух
    text = re.sub(r"https?://\S+", "ссылка", text)
    text = re.sub(r"[*_`#>|]+", "", text)                     # разметка markdown
    return re.sub(r"\s+", " ", text).strip()


def speak(text: str):
    """Озвучить текст. Новая реплика прерывает старую."""
    global _speak_gen
    if _voice_shutdown.is_set():
        return
    stop_speaking()
    text = clean_for_speech(text)
    if not text:
        return
    _speak_gen += 1
    _spoken[:] = [text]
    _speaking.set()
    ui.status("speaking")
    generation = _speak_gen
    try:
        worker = _start_speech_thread(_speak_worker, ([text], generation), "Mike-TTS-playback")
    except Exception as exc:
        print("не удалось запустить поток озвучки:", exc)
        worker = None
    if worker is None and generation == _speak_gen:
        _speaking.clear()
        _spoken.clear()
        if not _voice_shutdown.is_set():
            ui.status("idle")


_spoken = []   # что Mike говорит сейчас: его собственное «стой» из колонок не должно останавливать его самого


def own_words(heard: str) -> bool:
    """Стоп-слово из фразы, которую Mike сейчас сам произносит, — это эхо из колонок, а не вы."""
    def words(s):
        return re.sub(r"[^\w\s]", " ", s.lower().replace("ё", "е")).split()
    said = words(" ".join(_spoken))
    stems = [s for w in words(heard) for s in config.STOP_STEMS if w.startswith(s)]
    return bool(stems) and all(any(x.startswith(s) for x in said) for s in stems)


class SpeechStream:
    """Потоковая озвучка: feed(предложение) ставит фразу в очередь, close() завершает поток."""

    def __init__(self):
        self.q, self.gen, self.fed = queue.Queue(), None, 0
        self._lock = threading.Lock()
        self._closed = False

    def feed(self, text: str):
        global _speak_gen
        text = clean_for_speech(text)
        if not text:
            return
        # Сериализуем feed/close: sentinel всегда идёт после всех принятых фраз.
        with self._lock:
            if self._closed or _voice_shutdown.is_set():
                return
            if self.gen is None:  # первая фраза запускает worker, прежняя реплика прерывается
                stop_speaking()
                _speak_gen += 1
                self.gen = _speak_gen
                _spoken.clear()
                _speaking.set()
                ui.status("speaking")
                try:
                    worker = _start_speech_thread(
                        _speak_worker, (_stream_texts(self.q, self.gen), self.gen),
                        "Mike-TTS-stream",
                    )
                except Exception as exc:
                    print("не удалось запустить поток озвучки:", exc)
                    worker = None
                if worker is None:
                    self._closed = True
                    _speaking.clear()
                    if not _voice_shutdown.is_set():
                        ui.status("idle")
                    return
            elif self.gen != _speak_gen:  # реплику уже перебили или остановили
                self._closed = True
                return
            self.q.put(text)
            _spoken[:] = (_spoken + [text])[-3:]
            self.fed += 1

    def close(self):
        """Завершить поток ровно один раз; после закрытия feed() игнорируется."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self.gen is not None:
                self.q.put(None)


def _speak_worker(texts, gen: int):
    chunks = queue.Queue()

    def synth():  # следующее предложение синтезируется, пока звучит текущее
        try:
            for text in texts:            # список фраз или очередь потокового ответа
                if gen != _speak_gen:
                    break
                for audio, sr in tts.synth_chunks(text):
                    if gen != _speak_gen:
                        break
                    chunks.put((audio, sr))
        except Exception as e:
            print("голос:", e)
        chunks.put(None)

    try:
        worker = _start_speech_thread(synth, name="Mike-TTS-synthesis")
    except Exception as exc:
        print("не удалось запустить поток синтеза:", exc)
        worker = None
    if worker is None:
        chunks.put(None)
    try:
        while gen == _speak_gen and not _voice_shutdown.is_set():
            try:
                ch = chunks.get(timeout=0.1)
            except queue.Empty:
                continue
            if ch is None:
                break
            audio, sr = ch
            with _sd_lock:
                if gen != _speak_gen:     # пока ждали кусок, вас перебили — не начинаем играть
                    break
                sd.play(audio, sr)
            end = time.time() + len(audio) / sr
            while time.time() < end:
                if gen != _speak_gen:
                    with _sd_lock:
                        sd.stop()
                    return
                time.sleep(0.02)
    finally:
        if gen == _speak_gen:
            _speaking.clear()
            state["quiet_until"] = time.time() + 0.6  # не принимать эхо собственного голоса
            if (not _voice_shutdown.is_set() and state.pop("expect_followup", False)
                    and config.FOLLOWUP_CONVERSATION and state.get("wake")):
                open_followup_window()
            elif not _voice_shutdown.is_set():
                ui.status("idle")


def open_followup_window():
    """Несколько секунд после ответа Mike слушает уточнение без слова «Майк» (плашка «СЛУШАЮ»)."""
    until = time.time() + config.FOLLOWUP_CONVERSATION_SEC
    state["followup_until"] = until
    ui.status("listening", config.FOLLOWUP_CONVERSATION_SEC)

    def close():
        if state.get("followup_until") == until and ui.status_name == "listening" and not busy.locked():
            state["followup_until"] = 0
            ui.status("idle")

    timer = threading.Timer(config.FOLLOWUP_CONVERSATION_SEC + 0.3, close)
    timer.daemon = True
    timer.start()


def stop_speaking():
    global _speak_gen
    if _speaking.is_set():
        _speak_gen += 1
        with _sd_lock:
            sd.stop()
        _speaking.clear()
        state["quiet_until"] = time.time() + 0.5


def stop_speech_workers(timeout=3.0) -> bool:
    """Отменить реплику, разбудить playback-worker и дождаться синтеза."""
    global _speak_gen
    with _SPEECH_LOCK:
        _speak_gen += 1
        threads = list(_SPEECH_THREADS)
    if _speaking.is_set():
        with _sd_lock:
            sd.stop()
    _speaking.clear()
    _spoken.clear()
    deadline = time.monotonic() + max(0.0, float(timeout))
    current = threading.current_thread()
    if current in threads:
        return False
    for thread in threads:
        thread.join(timeout=max(0.0, deadline - time.monotonic()))
    alive = [thread for thread in threads if thread.is_alive()]
    with _SPEECH_LOCK:
        _SPEECH_THREADS.intersection_update(alive)
    if alive:
        print("[голос] ещё синтезируются потоки: " + ", ".join(t.name for t in alive))
        return False
    return True


# ---------- Запись и распознавание ----------
print("Модель распознавания загрузится при первой команде.")


_wake_whisper = None
_vad = None
_voice_model_lock = threading.Lock()


def _get_wake_whisper():
    global _wake_whisper
    if _wake_whisper is None:
        with _voice_model_lock:
            if _wake_whisper is None:
                from faster_whisper import WhisperModel
                _wake_whisper = WhisperModel(config.WAKE_MODEL, device="cpu", compute_type="int8")
    return _wake_whisper


def _get_vad():
    global _vad
    if _vad is None:
        with _voice_model_lock:
            if _vad is None:
                from faster_whisper.vad import get_vad_model
                _vad = get_vad_model()
    return _vad


BLOCK = 512  # 32 мс при 16 кГц (размер окна детектора речи Silero)




class Mic:
    """Один поток микрофона. Открыт, только пока включено прослушивание по слову."""

    def __init__(self):
        self.q = queue.Queue(maxsize=3000)
        self.rec = None
        self.stream = None
        self._stream_lock = threading.RLock()
        self.device = audio_devices.pick(config.MIC_DEVICE)
        self.silent_blocks = 0   # подряд идущие блоки «цифровой тишины»
        self.rms_sum, self.rms_n = 0.0, 0   # средняя громкость фона за последнюю минуту
        self.last_check = time.time()
        self.dead_backoff_until = 0.0
        print(f"Микрофон: {audio_devices.name_of(self.device)}")

    def _cb(self, indata, frames, t, status):
        b = indata[:, 0].copy()
        if float(np.abs(b).max()) < audio_devices.SILENCE:
            self.silent_blocks += 1
        else:
            self.silent_blocks = 0
        rms = float(np.sqrt(np.mean(b * b)))
        self.rms_sum += rms
        self.rms_n += 1
        if self.rec is not None:
            self.rec.append(b)
            ui.level(max(rms * rms - _noise * _noise, 0.0) ** 0.5)   # F9: эквалайзер на плашке
        try:
            self.q.put_nowait(b)
        except queue.Full:
            pass

    def _open(self):
        return sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                              blocksize=BLOCK, callback=self._cb, device=self.device)

    def check_alive(self):
        """Переподключать микрофон только пока режим пробуждения включён."""
        if _voice_shutdown.is_set() or not state.get("wake"):
            return
        # Сериализуем восстановление с ручным включением/выключением микрофона.
        # Иначе watchdog мог бы заново открыть устройство уже после команды «выключи прослушивание».
        with self._stream_lock:
            if _voice_shutdown.is_set() or not state.get("wake") or self.stream is None:
                return
            dead = self.silent_blocks >= int(20 * SAMPLE_RATE / BLOCK)
            quiet = False
            if time.time() - self.last_check > 60 and self.rms_n:
                quiet = self.rms_sum / self.rms_n < 0.002 and config.MIC_DEVICE == "auto"
                self.rms_sum, self.rms_n, self.last_check = 0.0, 0, time.time()
            if not dead and not quiet:
                return
            if dead and time.time() < self.dead_backoff_until:
                self.silent_blocks = 0
                return  # этот микрофон в тишине отдаёт ровный ноль — не дёргаем его каждые 20 с
            if busy.locked() or _speaking.is_set():
                return  # не мешаем записи и речи — проверим в следующий раз
            print("микрофон молчит — ищу работающий" if dead else "микрофон подозрительно тихий — сравниваю с другими")
            old = self.device
            self.stop()
            if _voice_shutdown.is_set() or not state.get("wake"):
                return
            self.device = audio_devices.pick("auto" if config.MIC_DEVICE == "auto" else config.MIC_DEVICE)
            self.silent_blocks = 0
            if dead and self.device == old:
                self.dead_backoff_until = time.time() + 15 * 60
                print("  тот же микрофон; следующая такая проверка — через 15 минут")
            if quiet and self.device == old:
                self.start()
                return
            print(f"Микрофон: {audio_devices.name_of(self.device)}")
            ui.info(mic=audio_devices.name_of(self.device))
            self.start()

    def start_temporary(self):
        """Открыть микрофон для разовой записи, даже если режим wake выключен.

        Возвращает True только если этот вызов создал временный поток, который
        вызывающий код обязан закрыть. Уже работающий постоянный поток не трогаем.
        """
        with self._stream_lock:
            if _voice_shutdown.is_set() or self.stream is not None:
                return False
            stream = self._open()
            try:
                stream.start()
            except Exception:
                try:
                    stream.close()
                except Exception:
                    pass
                raise
            self.stream = stream
            return True

    def start(self):
        """Открыть микрофон один раз; после завершения приложения повторно не запускать."""
        with self._stream_lock:
            if _voice_shutdown.is_set() or not state.get("wake"):
                return False
            if self.stream is not None:
                return True
            stream = self._open()
            try:
                stream.start()
            except Exception:
                try:
                    stream.close()
                except Exception:
                    pass
                raise
            self.stream = stream
            return True

    def stop(self):
        """Безопасно закрыть текущий поток и очистить очередь захвата."""
        with self._stream_lock:
            stream, self.stream = self.stream, None
            if stream is not None:
                try:
                    stream.stop()
                finally:
                    stream.close()
        self.drain()

    def drain(self):
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass

    def record_while_held(self, hotkey: str) -> np.ndarray:
        temp = None
        chunks = []
        if _voice_shutdown.is_set():
            return np.zeros(0, dtype="float32")
        if self.stream is None:  # прослушивание выключено: открываем микрофон только на время записи
            temp = self._open()
            try:
                temp.start()
            except Exception:
                temp.close()
                raise
        self.rec = chunks
        try:
            while (is_hotkey_held(hotkey) and not _listen_cancel.is_set()
                   and not _voice_shutdown.is_set()):
                _voice_shutdown.wait(0.03)
        finally:
            self.rec = None
            if temp is not None:
                try:
                    temp.stop()
                finally:
                    temp.close()
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype="float32")

    def start_hold_recording(self) -> bool:
        """Начать запись по удержанию кнопки микрофона в окне (Claude-style hold-to-talk)."""
        if _voice_shutdown.is_set():
            return False
        with self._stream_lock:
            if getattr(self, "_hold_active", False):
                return True
            chunks = []
            temp = None
            if self.stream is None:
                temp = self._open()
                try:
                    temp.start()
                except Exception:
                    temp.close()
                    raise
            self._hold_chunks = chunks
            self._hold_temp = temp
            self._hold_active = True
            self.rec = chunks
            return True

    def stop_hold_recording(self) -> np.ndarray:
        """Остановить запись по отпусканию кнопки микрофона и вернуть аудио."""
        with self._stream_lock:
            active = getattr(self, "_hold_active", False)
            chunks = getattr(self, "_hold_chunks", None) or []
            temp = getattr(self, "_hold_temp", None)
            self._hold_active = False
            self._hold_chunks = None
            self._hold_temp = None
            self.rec = None
        if temp is not None:
            try:
                temp.stop()
            finally:
                temp.close()
        if not active or not chunks:
            return np.zeros(0, dtype="float32")
        return np.concatenate(chunks)


_WIN_VK_MAP = {
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "pause": 0x13, "scroll lock": 0x91, "insert": 0x2D, "home": 0x24, "end": 0x23,
}


def is_hotkey_held(hotkey: str) -> bool:
    """Надёжно проверить удержание клавиши (WinAPI GetAsyncKeyState на Windows + fallback keyboard)."""
    key = str(hotkey or "").strip().lower()
    if not key or key == "off":
        return False
    import sys
    if sys.platform == "win32" and key in _WIN_VK_MAP:
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetAsyncKeyState(_WIN_VK_MAP[key]) & 0x8000)
        except Exception:
            pass
    try:
        return bool(keyboard.is_pressed(hotkey))
    except Exception:
        return False


mic = Mic()


_noise = 0.005


def is_speaking() -> bool:
    return _speaking.is_set() or time.time() < state.get("quiet_until", 0)


def capture_utterance(start_timeout=None, gated=False, max_sec=None, silence_sec=None, ref_level=None):
    """Ждёт фразу. Возвращает аудио или None, если речи не было за start_timeout.
    gated=True: игнорировать звук, пока Mike говорит/занят или прослушивание выключено.
    Речью считаются только блоки, которые громче VOICE_REL_LEVEL от громкости вашего голоса
    (ref_level, либо среднее первых блоков фразы): тихий разговор на фоне отсекается.
    Громкость фразы (за вычетом шума) сохраняется в state["last_level"]."""
    global _noise
    block_sec = BLOCK / SAMPLE_RATE
    silence_blocks = int((silence_sec or config.VAD_SILENCE_SEC) / block_sec)
    max_blocks = int((max_sec or config.VAD_MAX_SEC) / block_sec)
    pre = collections.deque(maxlen=18)
    utter, in_speech, loud, quiet = [], False, 0, 0
    prev = np.zeros(BLOCK, dtype="float32")
    speech_rms = []
    ref = ref_level
    t0 = time.time()

    def finish():
        state["last_level"] = float(np.median(speech_rms)) if speech_rms else 0.0
        state["barge"] = barge  # фраза прозвучала, пока Mike говорил
        return np.concatenate(utter)

    was_busy = False
    barge = False
    while True:
        if _voice_shutdown.is_set():
            return None
        if not gated and _listen_cancel.is_set():
            return None   # «отмена» на плашке: запись бросаем
        if gated and busy.locked():
            # Mike занят (F9, диктовка из окна): звук из очереди не трогаем — его читает диктовка.
            pre.clear()
            utter, in_speech, loud, quiet = [], False, 0, 0
            was_busy = True
            time.sleep(0.05)
            continue
        if was_busy:  # занятость кончилась: выбрасываем накопленный за это время звук
            was_busy = False
            mic.drain()
        try:
            b = mic.q.get(timeout=0.5)
        except queue.Empty:
            if start_timeout and not in_speech and time.time() - t0 > start_timeout:
                return None
            continue
        speaking_now = gated and config.STOP_BY_VOICE and _speaking.is_set()
        if gated and (not state.get("wake") or (not speaking_now and is_speaking())):
            pre.clear()
            utter, in_speech, loud, quiet = [], False, 0, 0
            barge = False
            continue
        if speaking_now and not in_speech and not barge:
            # Mike говорит: слушаем только короткие и громкие фразы — «стоп», «подожди», «Майк, …».
            # Его собственный голос из колонок заметно тише вашего и не проходит порог STOP_MIN_LEVEL.
            barge = True
            silence_blocks = int(config.STOP_SILENCE_SEC / block_sec)
            max_blocks = int(config.STOP_MAX_SEC / block_sec)
        rms_total = float(np.sqrt(np.mean(b * b)))
        if should_run_vad(rms_total, _noise):
            # Нейросетевой VAD нужен для слышимых блоков; фоновую тишину отсекает порог RMS.
            p = float(np.asarray(_get_vad()(np.concatenate([prev, b]), num_samples=BLOCK)).reshape(-1)[-1])
        else:
            p = 0.0
        prev = b
        if p <= config.VAD_THRESHOLD:  # не речь: уточняем уровень постоянного шума
            _noise = 0.98 * _noise + 0.02 * rms_total
        rms = float(np.sqrt(max(rms_total ** 2 - _noise ** 2, 0.0)))  # громкость голоса за вычетом шума
        ui.level(rms)   # эквалайзер на плашке «СЛУШАЮ»
        is_voice = p > config.VAD_THRESHOLD and rms >= (config.STOP_MIN_LEVEL if barge else config.WAKE_MIN_LEVEL)
        if is_voice and ref and config.VOICE_REL_LEVEL:
            is_voice = rms >= ref * config.VOICE_REL_LEVEL  # заметно тише вашего голоса — это фон
        if is_voice:
            loud, quiet = loud + 1, 0
            if in_speech:
                speech_rms.append(rms)
                if ref is None and len(speech_rms) >= 8:
                    ref = float(np.median(speech_rms))  # опорная громкость: ваш голос в начале фразы
        else:
            quiet, loud = quiet + 1, 0
        if not in_speech:
            pre.append(b)
            if loud >= 3:
                in_speech, utter = True, list(pre)
                state["utter_start"] = time.time()
                speech_rms = [float(np.sqrt(max(np.mean(x * x) - _noise ** 2, 0.0))) for x in list(pre)[-3:]]
            elif start_timeout and time.time() - t0 > start_timeout:
                return None
            elif barge and not speaking_now:  # Mike договорил, а фраза так и не началась
                barge = False
                silence_blocks = int((silence_sec or config.VAD_SILENCE_SEC) / block_sec)
                max_blocks = int((max_sec or config.VAD_MAX_SEC) / block_sec)
        else:
            utter.append(b)
            if quiet >= silence_blocks or len(utter) >= max_blocks:
                return finish()


def split_wake(text: str):
    """(есть слово «Майк» в начале фразы, остаток фразы)."""
    words = text.strip().split()
    for i in range(min(3, len(words))):  # допускаем «эй, майк», «привет, слушай, майк»
        w = re.sub(r"[^\w]", "", words[i].lower())
        if not w:
            continue
        min_ratio = 0.82 if len(w) >= 4 else 0.9
        if any(w == k or difflib.SequenceMatcher(None, w, k).ratio() >= min_ratio for k in config.WAKE_WORDS):
            return True, " ".join(words[i + 1:]).strip(" ,.!?:;-—")
    return False, ""


def wake_dropped(quick: str, full: str):
    """Быстрая модель услышала «Майк, …», а точная записала фразу без «Майк» («Сверни все окна.» или
    «Мак, сверни все окна»). Если начало точного текста похоже на то, что быстрая услышала после «Майк»,
    команда — точный текст (без первого слова, если «Майк» исказилось). Иначе None — фраза отклоняется."""
    ok, qrest = split_wake(quick)
    if not ok or not qrest or not full.strip():
        return None

    def head(s):
        return re.sub(r"[^\w ]", "", s.lower().replace("ё", "е")).strip()[:12]
    words = full.split()
    cands = [c for c in (full, " ".join(words[1:]) if len(words) > 1 else "") if c]
    score, best = max((difflib.SequenceMatcher(None, head(qrest), head(c)).ratio(), c) for c in cands)
    return best.strip(" ,.!?:;-—") if score >= 0.6 else None


def tiny_transcribe(audio: np.ndarray) -> str:
    """Быстрая проверка «это Майк?»: первые 2,2 с фразы.
    Если Whisper tiny не расслышал «Майк», а GigaAM v3 уже в памяти — даём второй шанс через GigaAM."""
    head = audio[: int(2.2 * SAMPLE_RATE)]
    segments, _ = _get_wake_whisper().transcribe(
        head, language="ru", beam_size=1, condition_on_previous_text=False)
    res = " ".join(s.text.strip() for s in segments).strip()
    if not split_wake(res)[0] and getattr(stt, "_engine", None) is not None:
        try:
            giga = stt.transcribe(head, hint=False)
            if giga and split_wake(giga)[0]:
                return giga
        except Exception:
            pass
    return res


def looks_like_loop(text: str) -> bool:
    """Зацикливание или галлюцинация Whisper: «открой, открой, открой…»."""
    words = [w for w in re.sub(r"[^\w\s]", " ", text.lower()).split() if w]
    if len(words) >= 4 and len(set(words)) / len(words) < 0.45:
        return True
    run = 1
    for a, b in zip(words, words[1:]):
        run = run + 1 if a == b else 1
        if run >= 3:
            return True
    return False


_rejects = collections.Counter()


_rejects_since = [time.time()]


def note_reject(kind: str):
    """Отказ по чужой речи: в журнал — только счётчик раз в REJECT_SUMMARY_SEC, без самих слов."""
    _rejects[kind] += 1
    if time.time() - _rejects_since[0] >= config.REJECT_SUMMARY_SEC:
        flush_rejects()


def flush_rejects():
    if _rejects and config.WAKE_DEBUG:
        mins = max(1, round((time.time() - _rejects_since[0]) / 60))
        print(f"[отказы за {mins} мин] " + ", ".join(f"{k} — {n}" for k, n in _rejects.most_common()))
    _rejects.clear()
    _rejects_since[0] = time.time()


def is_stop_phrase(text: str) -> bool:
    """Короткая фраза со стоп-словом. Сравниваем корни: «останавливай», «подождите», «хватит уже»."""
    words = re.sub(r"[^\w\s]", " ", text.lower().replace("ё", "е")).split()
    if not words or len(words) > 4:  # стоп-фраза короткая; длинная — скорее чужая речь
        return False
    return any(w.startswith(stem) for w in words for stem in config.STOP_STEMS)


def barge_transcribe(audio: np.ndarray) -> str:
    """Быстрая модель с подсказкой стоп-слов. Подсказка здесь безопасна: сюда доходят только
    громкие фразы во время речи Mike (эхо из колонок отсекается порогом STOP_MIN_LEVEL)."""
    segments, _ = _get_wake_whisper().transcribe(
        audio[: int(3 * SAMPLE_RATE)], language="ru", beam_size=1, condition_on_previous_text=False,
        initial_prompt="Стоп. Подожди. Остановись. Хватит. Майк, открой окно.")
    return " ".join(s.text.strip() for s in segments).strip()


def mic_watchdog(stop_event=None):
    """Проверять микрофон, пока живёт владелец фоновых потоков."""
    stop_event = stop_event if stop_event is not None else _voice_shutdown
    while not stop_event.wait(5):
        if _voice_shutdown.is_set():
            break
        try:
            mic.check_alive()
        except Exception as e:
            print("микрофон:", e)


def request_voice_shutdown():
    """Разбудить захват речи, не закрывая устройство до завершения слушателя."""
    _voice_shutdown.set()
    _listen_cancel.set()


def resume_voice_services():
    """Отменить неудачную попытку выхода и восстановить прослушивание."""
    _voice_shutdown.clear()
    _listen_cancel.clear()
    if state.get("wake"):
        try:
            started = mic.start()
        except Exception as exc:
            print(f"микрофон: не удалось восстановить прослушивание: {type(exc).__name__}: {exc}")
            started = False
        if started is False and not _voice_shutdown.is_set() and state.get("wake"):
            # Не оставлять UI/режим пробуждения включённым при недоступном устройстве.
            state["wake"] = False
            try:
                ui.info(wake=False)
            except Exception:
                pass
            return False
    return True


def stop_voice_services(timeout=3.0):
    """Дождаться синтеза/проигрывания и закрыть микрофон после остановки слушателей."""
    request_voice_shutdown()
    if not stop_speech_workers(timeout=timeout):
        return False
    try:
        mic.stop()
        return True
    except Exception as exc:
        print(f"микрофон: не удалось закрыть поток: {type(exc).__name__}: {exc}")
        return False


def voice_shutdown_requested() -> bool:
    return _voice_shutdown.is_set()


def set_wake(on: bool):
    if on and _voice_shutdown.is_set():
        return False
    state["wake"] = on
    if on:
        mic.start()
    else:
        mic.stop()
    ui.info(wake=on)
    return True


def transcribe(audio: np.ndarray, hint: bool = True) -> str:
    """hint=True: подсказка с именем и частыми командами (для F9, где вы точно говорите).
    hint=False: для слушания по слову, где вокруг может быть шум и чужая речь.
    Движок выбирается в настройках (stt.py): GigaAM, Whisper на видеокарте или на процессоре."""
    try:
        return stt.transcribe(audio, hint)
    except Exception as e:
        print("распознавание:", e)
        return ""


VOICE_CONTROL_COMMANDS = {
    "pause": ("подожди", "подождите", "пауза", "wait", "hold on"),
    "resume": ("продолжай", "продолжите", "дальше", "continue", "resume"),
    "cancel": ("отмени", "отмена", "отменить", "cancel"),
    "stop": ("остановись", "стоп", "хватит", "замолчи", "stop"),
}


def parse_voice_control_command(text: str) -> str:
    """Распознать голосовую команду управления ('pause', 'resume', 'cancel', 'stop' или '')."""
    clean = re.sub(r"[^\w\sа-яА-ЯёЁ]", " ", str(text or "").lower()).strip()
    tokens = clean.split()
    if not tokens or len(tokens) > 4:
        return ""
    for action, phrases in VOICE_CONTROL_COMMANDS.items():
        for phrase in phrases:
            if clean == phrase or clean.startswith(phrase + " ") or tokens[0] == phrase:
                return action
    return ""


def split_bilingual_wake(text: str) -> tuple[bool, str]:
    """Поддержка «Привет, Mike …» / «Hey Mike …» и обычного обращения по имени Mike."""
    raw = str(text or "").strip()
    m = re.match(r"^(?:привет|здравствуй|слушай|hey|hi|hello)[,\s]+(?:майк|mike|майкл)[,!.:\s]*(.*)$", raw, re.IGNORECASE)
    if m:
        return True, (m.group(1) or "").strip()
    return split_wake(raw)
