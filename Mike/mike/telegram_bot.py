"""Mike в Telegram: вопросы и команды текстом и голосовыми с телефона, уведомления, разрешения кнопками.

Безопасность:
- бот слушается только владельца. Привязка — одноразовым кодом из окна Mike (действует 10 минут);
  остальным бот отвечает «доступ закрыт» и ничего не выполняет;
- ключ бота — в telegram_token.txt (не в настройках и не в журнале), владелец — в telegram.json;
- сообщения с телефона не озвучиваются на компьютере.
Работает, пока включён компьютер с Mike (long polling, без сервера).
"""
import html
import io
import json
import os
import queue
import re
import secrets
import threading
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "telegram_token.txt")
STATE_FILE = os.path.join(HERE, "telegram.json")
API = "https://api.telegram.org/bot{token}/{method}"
FILE_API = "https://api.telegram.org/file/bot{token}/{path}"
PAIR_TTL = 600
MAX_PAIR_ATTEMPTS = 5
MAX_LEN = 3900
MESSAGE_WORKERS = 3
CALLBACK_WORKERS = 2
BACKGROUND_WORKERS = 2
MESSAGE_QUEUE_SIZE = 24
CALLBACK_QUEUE_SIZE = 16
BACKGROUND_QUEUE_SIZE = 8
SEND_QUEUE_SIZE = 64


def to_html(text: str) -> str:
    """Ответ Mike (markdown-лайт) → HTML Telegram: экранируем всё, затем **жирный** и `код`."""
    s = html.escape(str(text or ""), quote=False)
    s = re.sub(r"```[\w+-]*\n?(.*?)```", lambda m: "<pre>" + m.group(1).rstrip() + "</pre>", s, flags=re.S)
    s = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)
    s = re.sub(r"^#{1,4} (.+)$", r"<b>\1</b>", s, flags=re.M)
    return s


def chunks(text: str, size: int = MAX_LEN) -> list:
    text = str(text or "").strip() or "Готово."
    out = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        cut = cut if cut > size // 2 else size
        out.append(text[:cut])
        text = text[cut:].lstrip()
    return out + [text]




def handle_local_slash_command(text: str, *, cal_store=None, cards_store=None) -> str | None:
    """Локальные слэш-команды Telegram-бота: /briefing, /cal, /study."""
    raw = str(text or "").strip()
    low = raw.lower()
    if low in ("/review", "/evening", "/итоги"):
        import daily_review
        rev = daily_review.build_evening_review(cal_store=cal_store, cards_store=cards_store)
        return rev.get("text") or "Итоги дня пока пусты."

    if low == "/briefing":
        import calendar_store
        st = cal_store or calendar_store.get_calendar_store()
        return st.build_morning_briefing().get("text") or "На сегодня событий нет."

    if low == "/cal" or low.startswith("/cal "):
        import calendar_store
        st = cal_store or calendar_store.get_calendar_store()
        rest = raw[4:].strip()
        if not rest:
            return st.get_day_digest()
        # Формат: /cal 2026-12-10 14:00 Защита лабы  ИЛИ  /cal 14:00 Защита лабы  ИЛИ  /cal Защита лабы
        parts = rest.split()
        ev_date = ""
        ev_time = ""
        idx = 0
        if idx < len(parts) and len(parts[idx]) == 10 and parts[idx][4:5] == "-" and parts[idx][7:8] == "-":
            ev_date = parts[idx]
            idx += 1
        if idx < len(parts) and ":" in parts[idx] and len(parts[idx]) <= 5:
            ev_time = parts[idx]
            idx += 1
        title = " ".join(parts[idx:]).strip()
        if not title:
            return "Формат: /cal [YYYY-MM-DD] [ЧЧ:ММ] Название события"
        res = st.add_event(title, ev_date, start_time=ev_time, source="telegram")
        if res.get("ok"):
            ev = res["event"]
            tm = f" в {ev['start_time']}" if ev.get("start_time") else ""
            return f"Добавлено в календарь Mike: {ev['title']} ({ev['event_date']}{tm})."
        return res.get("error") or "Не удалось добавить событие."

    if low == "/study" or low.startswith("/study "):
        import study_cards
        st = cards_store or study_cards.get_study_cards_store()
        due = st.list_cards(due_only=True, limit=3)
        stats = st.stats()
        if not due:
            return f"Все карточки на сегодня повторены! Всего в базе: {stats['total']}, выучено: {stats['mastered']}."
        lines = [f"Учёба Mike (к повторению сегодня: {stats['due']}):"]
        for i, c in enumerate(due, 1):
            lines.append(f"\n{i}. [{c['deck']}] {c['question']}\nОтвет: {c['answer']}")
        return "\n".join(lines)

    return None


class Bot:
    def __init__(self, on_text, on_voice, on_callback, log=print, on_photo=None):
        """on_text(text) -> ответ; on_voice(audio_np) -> (распознано, ответ); on_callback(data) -> подпись;
        on_photo(путь, подпись) -> (ответ, кнопки)."""
        self.on_text, self.on_voice, self.on_callback, self.log = on_text, on_voice, on_callback, log
        self.on_photo = on_photo
        self.token = self._read_token()
        st = self._load()
        self.owner = st.get("owner")
        self.owner_name = st.get("owner_name", "")
        self.pair_code, self.pair_until = "", 0.0
        self._pair_attempts = 0
        self._pair_lock = threading.Lock()
        self.username = ""
        self.error = ""
        self.running = False
        self._denied = {}
        self._stop_event = threading.Event()
        self._stop_event.set()
        self._lifecycle_lock = threading.RLock()
        self._started = False
        self._stopping = False
        self._generation = 0
        self._worker_context = threading.local()
        self._threads = []
        self._restart_thread = None
        self._restart_requested = False
        self._message_queue = queue.Queue(maxsize=MESSAGE_QUEUE_SIZE)
        self._callback_queue = queue.Queue(maxsize=CALLBACK_QUEUE_SIZE)
        self._background_queue = queue.Queue(maxsize=BACKGROUND_QUEUE_SIZE)
        self._send_queue = queue.Queue(maxsize=SEND_QUEUE_SIZE)

    # --- состояние ---
    @staticmethod
    def _read_token() -> str:
        """Ключ бота — зашифрован (secret_store); старый telegram_token.txt шифруется при первом чтении."""
        import secret_store
        if os.path.dirname(TOKEN_FILE) != HERE:          # тесты подменяют путь — читаем как есть
            try:
                with open(TOKEN_FILE, encoding="utf-8") as f:
                    return f.read().strip()
            except OSError:
                return ""
        return secret_store.read("telegram_token")

    @staticmethod
    def _load() -> dict:
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        owner = data.get("owner")
        if isinstance(owner, str) and owner.isdigit():
            owner = int(owner)
        if isinstance(owner, bool) or not isinstance(owner, int) or owner <= 0:
            owner = None
        name = data.get("owner_name", "")
        if not isinstance(name, str):
            name = ""
        return {"owner": owner, "owner_name": name[:128]}

    def _save(self):
        path = STATE_FILE
        tmp = path + f".{os.getpid()}.{threading.get_ident()}.tmp"
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"owner": self.owner, "owner_name": str(self.owner_name or "")[:128]}, f, ensure_ascii=False)
            os.replace(tmp, path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    def _redact(self, value) -> str:
        text = str(value)
        return text.replace(self.token, "[REDACTED]") if self.token else text

    @property
    def ready(self) -> bool:
        return bool(self.token and self.owner and self.running)

    def new_pair_code(self) -> str:
        with self._pair_lock:
            self.pair_code = f"{secrets.randbelow(900000) + 100000}"
            self.pair_until = time.time() + PAIR_TTL
            self._pair_attempts = 0
            return self.pair_code

    def unpair(self):
        self.owner, self.owner_name = None, ""
        self._save()

    # --- API ---
    def call(self, method: str, _timeout: float = 20, **params):
        """Метод Bot API. _timeout — ожидание HTTP (у getUpdates есть свой параметр timeout)."""
        try:
            r = requests.post(API.format(token=self.token, method=method), json=params, timeout=_timeout)
            data = r.json()
        except Exception as e:
            # requests errors may include the Bot API URL with the secret token.
            detail = str(e).replace(self.token, "[REDACTED]") if self.token else str(e)
            raise RuntimeError(f"{method}: {type(e).__name__}: {detail}") from None
        if not data.get("ok"):
            description = str(data.get("description", "")).replace(self.token, "[REDACTED]") if self.token else str(data.get("description", ""))
            raise RuntimeError(f"{method}: {data.get('error_code')} {description}")
        return data["result"]

    def _download_file(self, path: str) -> bytes:
        """Download a Telegram file without leaking the token-bearing URL in errors."""
        try:
            response = requests.get(FILE_API.format(token=self.token, path=path), timeout=60)
            response.raise_for_status()
            return response.content
        except Exception as exc:
            detail = self._redact(exc)
            raise RuntimeError(f"downloadFile: {type(exc).__name__}: {detail}") from None

    def send(self, text: str, buttons=None, chat_id=None) -> list:
        """Сообщение владельцу (или в chat_id). buttons: [[(подпись, data), …], …]. Возвращает id сообщений."""
        if not self._worker_is_current():
            return []
        chat_id = chat_id or self.owner
        if not self.token or not chat_id:
            return []
        ids = []
        parts = chunks(text)
        for i, part in enumerate(parts):
            params = {"chat_id": chat_id, "text": to_html(part), "parse_mode": "HTML", "disable_web_page_preview": True}
            if buttons and i == len(parts) - 1:
                params["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                                              for row in buttons]}
            try:
                ids.append(self.call("sendMessage", **params)["message_id"])
            except Exception:
                params.pop("parse_mode")
                params["text"] = part           # не разобрался HTML — шлём как есть
                try:
                    ids.append(self.call("sendMessage", **params)["message_id"])
                except Exception as e:
                    self.log(f"telegram: не отправил: {self._redact(e)}")
        return ids

    def edit(self, message_id: int, text: str):
        try:
            self.call("editMessageText", chat_id=self.owner, message_id=message_id, text=to_html(text), parse_mode="HTML")
        except Exception as e:
            self.log(f"telegram: не обновил сообщение: {type(e).__name__}: {self._redact(e)}")

    def typing(self, chat_id):
        if not self._worker_is_current():
            return
        try:
            self.call("sendChatAction", _timeout=5, chat_id=chat_id, action="typing")
        except Exception:
            pass

    # --- приём ---
    def _launch_worker(self, target, args, name, generation):
        def run():
            self._worker_context.generation = generation
            try:
                target(*args)
            finally:
                try:
                    del self._worker_context.generation
                except AttributeError:
                    pass

        thread = threading.Thread(target=run, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    def _worker_is_current(self):
        with self._lifecycle_lock:
            if not self._started or self._stop_event.is_set():
                return False
            generation = getattr(self._worker_context, "generation", None)
            return generation is None or generation == self._generation

    def start(self):
        """Запустить изолированное поколение worker-пула; повторный вызов не дублирует потоки."""
        if not self.token:
            self.error = "нет ключа бота (telegram_token.txt)"
            return False
        with self._lifecycle_lock:
            if self._started:
                return True
            alive = [thread for thread in self._threads if thread.is_alive()]
            self._threads = alive
            if self._stopping or alive:
                self.error = "предыдущие потоки Telegram ещё завершаются"
                return False
            self._generation += 1
            generation = self._generation
            stop_event = threading.Event()
            self._stop_event = stop_event
            self._message_queue = queue.Queue(maxsize=MESSAGE_QUEUE_SIZE)
            self._callback_queue = queue.Queue(maxsize=CALLBACK_QUEUE_SIZE)
            self._background_queue = queue.Queue(maxsize=BACKGROUND_QUEUE_SIZE)
            self._send_queue = queue.Queue(maxsize=SEND_QUEUE_SIZE)
            message_queue, callback_queue = self._message_queue, self._callback_queue
            self._threads = []
            self.running = False
            self._started = True
            try:
                for index in range(MESSAGE_WORKERS):
                    self._launch_worker(self._consume_updates, (message_queue, stop_event),
                                        f"Mike-TG-message-{index + 1}", generation)
                for index in range(CALLBACK_WORKERS):
                    self._launch_worker(self._consume_updates, (callback_queue, stop_event),
                                        f"Mike-TG-callback-{index + 1}", generation)
                for index in range(BACKGROUND_WORKERS):
                    self._launch_worker(self._consume_background, (self._background_queue, stop_event),
                                        f"Mike-TG-task-{index + 1}", generation)
                self._launch_worker(self._consume_sends, (self._send_queue, stop_event),
                                    "Mike-TG-send", generation)
                self._launch_worker(self._loop, (stop_event, message_queue, callback_queue, generation),
                                    "Mike-TG-poll", generation)
            except Exception as exc:
                stop_event.set()
                self._started = False
                self.running = False
                self.error = f"не удалось запустить фоновые потоки: {type(exc).__name__}"
                self.log("telegram: " + self.error)
                return False
            return True

    def stop(self, timeout: float = 5.0) -> bool:
        """Остановить worker и дождаться активных обработчиков перед закрытием зависимых служб."""
        with self._lifecycle_lock:
            if self._stopping:
                return False
            self._restart_requested = False
            self._stopping = True
            stop_event = self._stop_event
            generation = self._generation
            stop_event.set()
            self.running = False
            self._started = False
            threads = list(self._threads)

        deadline = time.monotonic() + max(0.0, float(timeout))
        current = threading.current_thread()
        for thread in threads:
            if thread is not current:
                try:
                    thread.join(timeout=max(0.0, deadline - time.monotonic()))
                except RuntimeError:
                    pass
        alive = [thread for thread in threads if thread.is_alive()]
        with self._lifecycle_lock:
            if generation == self._generation:
                self._threads = alive
            self._stopping = False
        if alive:
            self.log("telegram: ещё выполняются потоки: " + ", ".join(t.name for t in alive))
            return False
        return True

    def restart_when_idle(self) -> bool:
        """Восстановить пул после отменённого выхода только после завершения старых worker."""
        with self._lifecycle_lock:
            if self._started:
                return True
            if self._stopping:
                return False
            alive = [thread for thread in self._threads if thread.is_alive()]
            self._threads = alive
            if not alive:
                return self.start()
            self._restart_requested = True
            if self._restart_thread is not None and self._restart_thread.is_alive():
                return True

            def wait_and_restart():
                current = threading.current_thread()
                for old_thread in alive:
                    if old_thread is not current:
                        old_thread.join()
                with self._lifecycle_lock:
                    should_start = (self._restart_requested and not self._stopping
                                    and not self._started)
                    self._restart_requested = False
                    if self._restart_thread is current:
                        self._restart_thread = None
                    if should_start:
                        self.start()

            thread = threading.Thread(target=wait_and_restart,
                                      name="Mike-TG-restart", daemon=True)
            self._restart_thread = thread
            try:
                thread.start()
            except Exception:
                self._restart_thread = None
                self._restart_requested = False
                raise
            return True

    def is_worker_thread(self) -> bool:
        """True, если вызов пришёл из собственного обработчика Telegram."""
        return getattr(self._worker_context, "generation", None) is not None

    def _dispatch_update(self, update, *, message_queue=None, callback_queue=None):
        """Развести сообщения и кнопки по отдельным ограниченным очередям."""
        is_callback = "callback_query" in update
        inbox = (callback_queue if callback_queue is not None else self._callback_queue) if is_callback else (
            message_queue if message_queue is not None else self._message_queue)
        try:
            inbox.put_nowait(update)
            return True
        except queue.Full:
            self.log("telegram: очередь " + ("кнопок" if is_callback else "сообщений") + " переполнена; обновление пропущено")
            if is_callback:
                callback = update.get("callback_query") or {}
                callback_id = callback.get("id")
                if callback_id:
                    try:
                        self.call("answerCallbackQuery", _timeout=5, callback_query_id=callback_id,
                                  text="Mike сейчас занят. Повторите нажатие.")
                    except Exception:
                        pass
            else:
                message = update.get("message") or {}
                chat = message.get("chat") or {}
                if chat.get("id") == self.owner and chat.get("type") == "private":
                    self.send_later("Сейчас много сообщений в очереди Mike. Повторите запрос чуть позже.")
            return False

    def _consume_updates(self, inbox, stop_event):
        while not stop_event.is_set():
            try:
                update = inbox.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self._handle(update)
            finally:
                inbox.task_done()

    def submit_background(self, function, *args, **kwargs):
        """Поставить длительную фоновую задачу только в очередь активного поколения."""
        with self._lifecycle_lock:
            generation = getattr(self._worker_context, "generation", None)
            if (not self._started or self._stop_event.is_set()
                    or (generation is not None and generation != self._generation)):
                return False
            try:
                self._background_queue.put_nowait((function, args, kwargs))
                return True
            except queue.Full:
                self.log("telegram: очередь фоновых задач переполнена")
                return False

    def _consume_background(self, inbox, stop_event):
        while not stop_event.is_set():
            try:
                function, args, kwargs = inbox.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                function(*args, **kwargs)
            except Exception as exc:
                self.log(f"telegram: фоновая задача завершилась ошибкой: {type(exc).__name__}: {self._redact(exc)}")
            finally:
                inbox.task_done()

    def send_later(self, text, buttons=None, chat_id=None):
        """Отправить сообщение через очередь активного поколения."""
        with self._lifecycle_lock:
            generation = getattr(self._worker_context, "generation", None)
            if (not self._started or self._stop_event.is_set()
                    or (generation is not None and generation != self._generation)):
                return False
            recipient = self.owner if chat_id is None else chat_id
            if not self.token or not recipient:
                return False
            try:
                self._send_queue.put_nowait((text, buttons, recipient))
                return True
            except queue.Full:
                self.log("telegram: очередь отправки переполнена; сообщение не поставлено")
                return False

    def _consume_sends(self, inbox, stop_event):
        while not stop_event.is_set():
            try:
                text, buttons, chat_id = inbox.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self.send(text, buttons, chat_id=chat_id)
            except Exception as exc:
                self.log(f"telegram: фоновая отправка завершилась ошибкой: {type(exc).__name__}: {self._redact(exc)}")
            finally:
                inbox.task_done()

    def _loop(self, stop_event, message_queue, callback_queue, generation):
        offset, delay = None, 5
        try:
            if stop_event.is_set():
                return
            me = self.call("getMe", _timeout=5)
            self.username = me.get("username", "")
            if stop_event.is_set():
                return
            self.call("setMyCommands", _timeout=5, commands=[
                {"command": "status", "description": "Состояние Mike и локальных моделей Ollama"},
                {"command": "tasks", "description": "Регулярные задачи по расписанию"},
                {"command": "help", "description": "Что умеет Mike"}])
        except Exception as e:
            self.error = self._redact(e)
            self.log(f"telegram: {self._redact(e)}")
        with self._lifecycle_lock:
            if generation == self._generation and self._started:
                self.running = not stop_event.is_set()
        while not stop_event.is_set():
            try:
                params = {"timeout": 2, "allowed_updates": ["message", "callback_query"]}
                if offset is not None:
                    params["offset"] = offset
                updates = self.call("getUpdates", _timeout=4, **params)
                self.error, delay = "", 5
                for u in updates:
                    offset = u["update_id"] + 1
                    if stop_event.is_set():
                        break
                    self._dispatch_update(u, message_queue=message_queue, callback_queue=callback_queue)
            except Exception as e:
                msg = self._redact(e)
                if "409" in msg:      # у бота есть webhook (другое приложение) — Mike его не трогает
                    self.error = "бот занят: у него настроен webhook другого приложения"
                    if delay == 5:
                        self.log("telegram: " + self.error)
                    delay = 300
                else:
                    self.error = msg[:200]
                    delay = min(delay * 2, 120)
                if stop_event.wait(delay):
                    break
        with self._lifecycle_lock:
            if generation == self._generation:
                self.running = False

    def _handle(self, u: dict):
        try:
            if "callback_query" in u:
                return self._handle_callback(u["callback_query"])
            m = u.get("message") or {}
            chat_id = (m.get("chat") or {}).get("id")
            user = m.get("from") or {}
            if not chat_id or (m.get("chat") or {}).get("type") != "private":
                return
            text = (m.get("text") or "").strip()
            if chat_id != self.owner:
                return self._handle_stranger(chat_id, user, text)
            if text in ("/start", "/help"):
                return self.send(HELP)
            if text == "/status":
                return self.send(self.on_text("/status") or "Mike на связи.")
            if text == "/tasks":
                return self.send(self.on_text("какие регулярные задачи") or "Регулярных задач нет.")
            slash_reply = handle_local_slash_command(text)
            if slash_reply is not None:
                return self.send(slash_reply)
            if m.get("voice") or m.get("audio"):
                return self._handle_voice(chat_id, m.get("voice") or m.get("audio"))
            doc = m.get("document") or {}
            if self.on_photo and (m.get("photo") or str(doc.get("mime_type", "")).startswith("image/")):
                return self._handle_photo(chat_id, m)
            if text:
                self.typing(chat_id)
                self.send(self.on_text(text) or "Готово.")
        except Exception as e:
            self.log(f"telegram: ошибка обработки: {type(e).__name__}: {self._redact(e)}")
            try:
                self.send("Не получилось выполнить — подробности в журнале Mike.")
            except Exception:
                pass

    def _handle_stranger(self, chat_id, user, text):
        # Accept only a bare six-digit code or Telegram's standard /start payload.
        match = re.fullmatch(r"(?:/start\s+)?(\d{6})", str(text or "").strip())
        paired = False
        if match:
            candidate = match.group(1)
            with self._pair_lock:
                now = time.time()
                if self.pair_code and now < self.pair_until:
                    if candidate == self.pair_code:
                        self.owner = chat_id
                        self.owner_name = (user.get("first_name") or "") + (" @" + user["username"] if user.get("username") else "")
                        self.pair_code = ""
                        self.pair_until = 0.0
                        self._pair_attempts = 0
                        paired = True
                    else:
                        self._pair_attempts += 1
                        if self._pair_attempts >= MAX_PAIR_ATTEMPTS:
                            self.pair_code = ""
                            self.pair_until = 0.0
                            self._pair_attempts = 0
                elif self.pair_code:
                    self.pair_code = ""
                    self.pair_until = 0.0
                    self._pair_attempts = 0
        if paired:
            self._save()
            self.log(f"telegram: привязан владелец {self.owner_name}")
            self.send("Готово, сэр. Теперь я слушаюсь вас здесь: пишите или присылайте голосовые.\n\n" + HELP)
            return
        if time.time() - self._denied.get(chat_id, 0) > 3600:   # не отвечаем чаще раза в час
            self._denied[chat_id] = time.time()
            self.send("Это личный ассистент. Доступ закрыт.", chat_id=chat_id)
        self.log(f"telegram: сообщение от чужого ({user.get('username') or chat_id}) — проигнорировано")

    def _handle_voice(self, chat_id, voice: dict):
        if int(voice.get("file_size") or 0) > 20 * 1024 * 1024:
            return self.send("Слишком длинное голосовое — до 20 МБ.")
        self.typing(chat_id)
        info = self.call("getFile", file_id=voice["file_id"])
        data = self._download_file(info["file_path"])
        from faster_whisper import decode_audio
        audio = decode_audio(io.BytesIO(data), sampling_rate=16000)
        heard, reply = self.on_voice(audio)
        if not heard:
            return self.send("Не расслышал голосовое — попробуйте ещё раз.")
        self.send(f"🎙 «{heard}»\n\n{reply or 'Готово.'}")

    def _handle_photo(self, chat_id, m: dict):
        """Фото (или картинка файлом): берём размер до ~1600 px — текст читается, а токенов меньше."""
        if m.get("photo"):
            sizes = sorted(m["photo"], key=lambda p: p.get("width", 0))
            pick = next((p for p in reversed(sizes) if max(p.get("width", 0), p.get("height", 0)) <= 1600), sizes[-1])
        else:
            pick = m["document"]
            if int(pick.get("file_size") or 0) > 10 * 1024 * 1024:
                return self.send("Картинка больше 10 МБ — пришлите обычным фото.")
        self.typing(chat_id)
        info = self.call("getFile", file_id=pick["file_id"])
        data = self._download_file(info["file_path"])
        reply, buttons = self.on_photo(data, (m.get("caption") or "").strip())
        self.send(reply or "Готово.", buttons)

    def _handle_callback(self, q: dict):
        chat_id = ((q.get("message") or {}).get("chat") or {}).get("id")
        if chat_id != self.owner:
            return
        label = self.on_callback(str(q.get("data", ""))) or ""
        try:
            self.call("answerCallbackQuery", callback_query_id=q["id"], text=label[:190])
        except Exception as e:
            self.log(f"telegram: не ответил на кнопку: {type(e).__name__}: {self._redact(e)}")
        mid = (q.get("message") or {}).get("message_id")
        if mid and label:
            old = (q.get("message") or {}).get("text", "")
            self.edit(mid, f"{old}\n\n→ {label}")


HELP = ("Пишите или присылайте голосовые — как Майку дома:\n"
        "• любой вопрос — отвечу локальной моделью Ollama;\n"
        "• «напомни через 30 минут …», «какие напоминания», «запиши заметку …»;\n"
        "• «найди в базе …», «что я говорил про …»;\n"
        "• «каждое утро в 9 присылай новости про ИИ» — регулярная задача;\n"
        "• «в коде: …» — задача для локального кодового агента на компьютере; разрешения — кнопками здесь;\n"
        "• фото: подпись — что сделать («что тут самое дорогое», «поставь напоминание», «перепиши текст»);\n"
        "• «как себя чувствует компьютер», «заблокируй компьютер».\n"
        "/status — состояние и модели Ollama · /tasks — регулярные задачи")
