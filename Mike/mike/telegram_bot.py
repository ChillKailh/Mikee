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
MAX_LEN = 3900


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
        self.username = ""
        self.error = ""
        self.running = False
        self._denied = {}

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
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self):
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"owner": self.owner, "owner_name": self.owner_name}, f, ensure_ascii=False)

    @property
    def ready(self) -> bool:
        return bool(self.token and self.owner and self.running)

    def new_pair_code(self) -> str:
        self.pair_code = f"{secrets.randbelow(900000) + 100000}"
        self.pair_until = time.time() + PAIR_TTL
        return self.pair_code

    def unpair(self):
        self.owner, self.owner_name = None, ""
        self._save()

    # --- API ---
    def call(self, method: str, _timeout: float = 20, **params):
        """Метод Bot API. _timeout — ожидание HTTP (у getUpdates есть свой параметр timeout)."""
        r = requests.post(API.format(token=self.token, method=method), json=params, timeout=_timeout)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"{method}: {data.get('error_code')} {data.get('description', '')}")
        return data["result"]

    def send(self, text: str, buttons=None, chat_id=None) -> list:
        """Сообщение владельцу (или в chat_id). buttons: [[(подпись, data), …], …]. Возвращает id сообщений."""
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
                    self.log(f"telegram: не отправил: {e}")
        return ids

    def edit(self, message_id: int, text: str):
        try:
            self.call("editMessageText", chat_id=self.owner, message_id=message_id, text=to_html(text), parse_mode="HTML")
        except Exception as e:
            self.log(f"telegram: не обновил сообщение: {type(e).__name__}: {e}")

    def typing(self, chat_id):
        try:
            self.call("sendChatAction", _timeout=5, chat_id=chat_id, action="typing")
        except Exception:
            pass

    # --- приём ---
    def start(self):
        if not self.token:
            self.error = "нет ключа бота (telegram_token.txt)"
            return False
        threading.Thread(target=self._loop, daemon=True).start()
        return True

    def _loop(self):
        offset, delay = None, 5
        try:
            me = self.call("getMe")
            self.username = me.get("username", "")
            self.call("setMyCommands", commands=[
                {"command": "status", "description": "Состояние Mike и локальных моделей Ollama"},
                {"command": "tasks", "description": "Регулярные задачи по расписанию"},
                {"command": "help", "description": "Что умеет Mike"}])
        except Exception as e:
            self.error = str(e)
            self.log(f"telegram: {e}")
        self.running = True
        while True:
            try:
                params = {"timeout": 50, "allowed_updates": ["message", "callback_query"]}
                if offset is not None:
                    params["offset"] = offset
                updates = self.call("getUpdates", _timeout=65, **params)
                self.error, delay = "", 5
                for u in updates:
                    offset = u["update_id"] + 1
                    threading.Thread(target=self._handle, args=(u,), daemon=True).start()
            except Exception as e:
                msg = str(e)
                if "409" in msg:      # у бота есть webhook (другое приложение) — Mike его не трогает
                    self.error = "бот занят: у него настроен webhook другого приложения"
                    if delay == 5:
                        self.log("telegram: " + self.error)
                    delay = 300
                else:
                    self.error = msg[:200]
                    delay = min(delay * 2, 120)
                time.sleep(delay)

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
            if m.get("voice") or m.get("audio"):
                return self._handle_voice(chat_id, m.get("voice") or m.get("audio"))
            doc = m.get("document") or {}
            if self.on_photo and (m.get("photo") or str(doc.get("mime_type", "")).startswith("image/")):
                return self._handle_photo(chat_id, m)
            if text:
                self.typing(chat_id)
                self.send(self.on_text(text) or "Готово.")
        except Exception as e:
            self.log(f"telegram: ошибка обработки: {type(e).__name__}: {e}")
            try:
                self.send("Не получилось выполнить — подробности в журнале Mike.")
            except Exception:
                pass

    def _handle_stranger(self, chat_id, user, text):
        code = re.sub(r"\D", "", text.replace("/start", ""))
        if self.pair_code and code == self.pair_code and time.time() < self.pair_until:
            self.owner = chat_id
            self.owner_name = (user.get("first_name") or "") + (" @" + user["username"] if user.get("username") else "")
            self.pair_code = ""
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
        data = requests.get(FILE_API.format(token=self.token, path=info["file_path"]), timeout=60).content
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
        data = requests.get(FILE_API.format(token=self.token, path=info["file_path"]), timeout=60).content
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
            self.log(f"telegram: не ответил на кнопку: {type(e).__name__}: {e}")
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
