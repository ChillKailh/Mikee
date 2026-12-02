"""Встроенные команды Mike — выполняются без ИИ и без расхода лимита.

Время и дата, таймеры, напоминания (переживают перезапуск), громкость, музыка,
поиск в интернете, сайты, блокировка экрана, снимок экрана. Действия проходят
общую проверку разрешений непосредственно перед выполнением.
"""
import ctypes
import datetime as dt
import json
import logging
import math
import os
import re
import tempfile
import threading
import time
import urllib.parse
import webbrowser

import tool_registry
from tool_registry import ToolDescriptor, ToolRegistry

HERE = os.path.dirname(os.path.abspath(__file__))
REMINDERS_FILE = os.path.join(HERE, "reminders.json")

# ---------- числа словами ----------
UNITS = {"ноль": 0, "один": 1, "одну": 1, "одна": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5,
         "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12,
         "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17,
         "восемнадцать": 18, "девятнадцать": 19}
TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50}


def words_to_numbers(t: str) -> str:
    """«через двадцать пять минут» -> «через 25 минут», «полчаса» -> «30 минут»."""
    t = re.sub(r"\bполчаса\b", "30 минут", t)
    t = re.sub(r"\bполторы минуты\b", "90 секунд", t)
    t = re.sub(r"\bполтора часа\b", "90 минут", t)
    words, out, i = t.split(), [], 0
    while i < len(words):
        w = words[i]
        if w in TENS:
            n = TENS[w]
            if i + 1 < len(words) and words[i + 1] in UNITS and UNITS[words[i + 1]] < 10:
                n += UNITS[words[i + 1]]; i += 1
            out.append(str(n))
        elif w in UNITS:
            out.append(str(UNITS[w]))
        else:
            out.append(w)
        i += 1
    t = " ".join(out)
    t = re.sub(r"(^|\s)(минуту|минутку)\b", r"\1 1 минуту", t) if not re.search(r"\d\s*минут", t) else t
    t = re.sub(r"(^|\s)час\b", r"\1 1 час", t) if not re.search(r"\d\s*час", t) else t
    return re.sub(r"\s+", " ", t).strip()


def parse_duration(t: str) -> int:
    """Секунды из «5 минут 30 секунд», «1 час», «2 часа». 0 — если не нашли."""
    total = 0
    for n, unit in re.findall(r"(\d+)\s*(час|мин|сек)", t):
        total += int(n) * {"час": 3600, "мин": 60, "сек": 1}[unit]
    return total


_CALC_WORDS = [(r"умножить на|умножь на|помножить на|умноженное на|умножено на|\bх\b|\bx\b|×", "*"),
               (r"разделить на|раздели на|делить на|поделить на|поделенное на|деленное на|÷|:", "/"),
               (r"\bплюс\b|прибавить|сложить с", "+"), (r"\bминус\b|отнять|вычесть", "-"),
               (r"в степени|\^", "**"), (r",", ".")]


def calc(text: str):
    """«Сколько будет 17*23?», «двадцать плюс пять» → «391», «25». Без ИИ; None — если это не пример."""
    import ast
    import operator
    t = words_to_numbers(text.lower().replace("ё", "е"))
    t = re.sub(r"^(?:сколько будет|сколько|посчитай|вычисли|реши)\s+", "", t.strip(" ?!.")).strip()
    t = re.sub(r"\s*(?:ответь одним числом|одним числом)\s*[.!]?$", "", t).strip(" ?!.")
    for pat, op in _CALC_WORDS:
        t = re.sub(pat, op, t)
    t = t.replace(" ", "")
    if not re.fullmatch(r"[\d.+\-*/()]+", t or "") or not re.search(r"\d[+\-*/]", t):
        return None
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 100 or abs(a) > 10**6):
                raise ValueError("слишком большая степень")
            return ops[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError("не пример")
    try:
        v = ev(ast.parse(t, mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if isinstance(v, float):
        v = int(v) if v.is_integer() else round(v, 6)
    return str(v).replace(".", ",")


def fmt_duration(sec: int) -> str:
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    parts = []
    if h:
        parts.append(f"{h} ч")
    if m:
        parts.append(f"{m} мин")
    if s and not h:
        parts.append(f"{s} сек")
    return " ".join(parts) or "0 сек"


# ---------- напоминания и таймеры ----------
class Scheduler:
    """Хранит напоминания в reminders.json и вызывает alert(text), когда подошло время."""

    def __init__(self, alert):
        self.alert = alert
        self.items = self._load()
        self._lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def _load(self):
        try:
            with open(REMINDERS_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, UnicodeError, json.JSONDecodeError):
            return []
        if not isinstance(data, list):
            return []
        valid = []
        for item in data:
            if not isinstance(item, dict):
                continue
            when, text, kind = item.get("when"), item.get("text"), item.get("kind")
            if (isinstance(when, bool) or not isinstance(when, (int, float))
                    or not isinstance(text, str) or not text.strip() or len(text) > 2000
                    or not isinstance(kind, str) or not kind.strip() or len(kind) > 40):
                continue
            try:
                if not math.isfinite(float(when)):
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
            valid.append({"when": float(when), "text": text, "kind": kind})
        return valid

    def _save(self):
        """Атомарно сохранить напоминания, не повреждая файл при сбое записи."""
        target = os.path.abspath(REMINDERS_FILE)
        directory = os.path.dirname(target)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                    "w", encoding="utf-8", dir=directory,
                    prefix=".reminders-", suffix=".tmp", delete=False) as stream:
                temporary = stream.name
                json.dump(self.items, stream, ensure_ascii=False, indent=1)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            temporary = None
        finally:
            if temporary and os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except OSError:
                    pass

    def add(self, when: float, text: str, kind: str):
        if (isinstance(when, bool) or not isinstance(when, (int, float))
                or not math.isfinite(float(when)) or not isinstance(text, str)
                or not text.strip() or len(text) > 2000 or not isinstance(kind, str)
                or not kind.strip() or len(kind) > 40):
            raise ValueError("Некорректное напоминание.")
        item = {"when": float(when), "text": text, "kind": kind}
        with self._lock:
            self.items.append(item)
            try:
                self._save()
            except Exception:
                self.items.remove(item)
                raise

    def cancel_all(self, kind=None) -> int:
        with self._lock:
            before = self.items
            self.items = [i for i in before if kind and i["kind"] != kind]
            try:
                self._save()
            except Exception:
                self.items = before
                raise
            return len(before) - len(self.items)

    def cancel(self, when: float, text: str) -> bool:
        """Отменить одно напоминание (из окна приложения)."""
        with self._lock:
            for index, item in enumerate(self.items):
                if abs(item["when"] - when) < 1 and item["text"] == text:
                    removed = self.items.pop(index)
                    try:
                        self._save()
                    except Exception:
                        self.items.insert(index, removed)
                        raise
                    return True
        return False

    def upcoming(self):
        return sorted(self.items, key=lambda i: i["when"])

    def _loop(self):
        while True:
            now = time.time()
            due = []
            with self._lock:
                for i in list(self.items):
                    if i["when"] <= now:
                        due.append(i)
                        self.items.remove(i)
                if due:
                    try:
                        self._save()
                    except OSError:
                        self.items.extend(due)
                        due = []
            for i in due:
                late = now - i["when"] > 120  # Mike был выключен, когда подошло время
                try:
                    self.alert(i["text"] + (" (пропущено, пока я был выключен)" if late else ""))
                except Exception:
                    # Ошибка доставки одного уведомления не должна завершать цикл
                    # напоминаний и блокировать остальные события.
                    logging.exception("Не удалось доставить напоминание")
            time.sleep(2)


# ---------- система ----------
_MEDIA_ACTION_KEYS = frozenset({
    "play/pause media", "next track", "previous track", "volume up", "volume down", "volume mute",
})


def media_action(key: str, times: int = 1, explicit_consent=False) -> bool:
    if (key not in _MEDIA_ACTION_KEYS or not isinstance(times, int) or isinstance(times, bool)
            or times < 1 or times > 10 or not _action_allowed("media.write", explicit_consent)):
        return False
    import features
    for _ in range(times):
        if not features.send_keys(key, explicit_consent=explicit_consent):
            return False
        time.sleep(0.02)
    return True


SITES = {"ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com", "гугл": "https://www.google.com",
         "google": "https://www.google.com", "яндекс": "https://ya.ru", "почту": "https://mail.google.com",
         "почта": "https://mail.google.com", "вк": "https://vk.com", "вконтакте": "https://vk.com",
         "гитхаб": "https://github.com", "github": "https://github.com", "карты": "https://yandex.ru/maps",
         "переводчик": "https://translate.google.com", "чатгпт": "https://chatgpt.com"}

def site_url(name: str):
    """Адрес сайта по названию в любой форме («ютуба», «на ютубе») или по домену («example.com»)."""
    name = name.strip().lower()
    if re.fullmatch(r"(https?://)?[\w\-.]+\.(com|ru|org|net|io|dev|app|ai|рф|me|tv|info|su|by|kz|ua|co|xyz|site|online|"
                    r"pro|tech|store|edu|gov|de|uk)(/\S*)?", name):   # «отчёт.docx» — не сайт
        return name if name.startswith("http") else "https://" + name
    if name in SITES:
        return SITES[name]
    words = name.split()
    if len(words) > 2:
        return None
    for key, url in SITES.items():
        if len(key) >= 4 and any(w.startswith(key[:max(4, len(key) - 1)]) for w in words):
            return url
    return None


WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]


# Pure read-only built-ins are registered centrally. Side-effecting commands keep
# their existing handler and UX, with a shared permission check immediately before execution.
_READ_COMMANDS = (
    ("builtin.current_time", re.compile(r"\b(который час|сколько времени|сколько сейчас времени|какое время)\b")),
    ("builtin.current_date", re.compile(r"\b(какое сегодня число|какой сегодня день|какая сегодня дата|какое число)\b")),
)
_READ_COMMAND_REGISTRY = ToolRegistry()
for _name, _pattern in _READ_COMMANDS:
    _READ_COMMAND_REGISTRY.register(ToolDescriptor(
        _name, "builtin", "read",
        title=_name.rsplit(".", 1)[-1],
        description="Pure read-only built-in query.",
        auto_approve=True,
    ))
_READ_COMMAND_REGISTRY.register(ToolDescriptor(
    "builtin.calculate", "builtin", "read",
    title="calculate",
    description="Evaluate a bounded arithmetic AST without executing arbitrary code.",
    auto_approve=True,
))

_ACTION_DESCRIPTORS = {
    "scheduler.read": ToolDescriptor(
        "builtin.scheduler_read", "builtin", "read", title="Просмотреть напоминания", sensitive=True,
    ),
    "scheduler.write": ToolDescriptor(
        "builtin.scheduler_write", "builtin", "write", title="Изменить таймеры и напоминания",
    ),
    "media.write": ToolDescriptor(
        "desktop.media_control", "desktop", "write", title="Изменить звук или управлять музыкой",
    ),
    "browser.open": ToolDescriptor(
        "desktop.open_url", "desktop", "system", title="Открыть сайт или поиск",
    ),
    "desktop.lock": ToolDescriptor(
        "desktop.lock_screen", "desktop", "system", title="Заблокировать экран",
    ),
    "desktop.capture": ToolDescriptor(
        "desktop.capture_screen", "desktop", "system", title="Открыть инструмент снимка экрана",
    ),
}
_ACTION_DENIED = "Действие не выполнено: требуется явное разрешение пользователя."


def _action_allowed(name: str, explicit_consent=False) -> bool:
    descriptor = _ACTION_DESCRIPTORS.get(name)
    try:
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(
            descriptor, explicit_consent=explicit_consent,
        )
    except Exception as exc:
        logging.error("Проверка разрешения %s завершилась ошибкой: %s", name, type(exc).__name__)
        return False
    return bool(decision.authorized)


def _read_tool_allowed(tool_name: str) -> bool:
    descriptor = _READ_COMMAND_REGISTRY.get(tool_name)
    decision = tool_registry.PERMISSIONS.evaluate_descriptor(descriptor)
    return bool(descriptor is not None and descriptor.origin == "builtin"
                and descriptor.effect == "read" and decision.auto_allowed)


def handle_read_command(t: str):
    """Dispatch only explicitly registered, side-effect-free built-in queries."""
    tool_name = next((name for name, pattern in _READ_COMMANDS if pattern.search(t)), None)
    if tool_name is not None:
        if not _read_tool_allowed(tool_name):
            return None
        now = dt.datetime.now()
        if tool_name == "builtin.current_time":
            return f"Сейчас {now:%H:%M}."
        if tool_name == "builtin.current_date":
            return f"Сегодня {WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]}."
        return None

    # The existing calculator accepts only a bounded arithmetic AST; unrelated
    # natural-language text returns None and continues through the normal route.
    if not _read_tool_allowed("builtin.calculate"):
        return None
    return calc(t)

def handle(t: str, scheduler: Scheduler, explicit_consent=False):
    """t — нормализованный текст команды. Возвращает ответ или None, если это не встроенная команда."""
    read_reply = handle_read_command(t)
    if read_reply is not None:
        return read_reply

    # Remaining built-ins may use the current time to calculate reminder deadlines.
    now = dt.datetime.now()
    tn = words_to_numbers(t)

    # таймер
    m = re.search(r"\b(?:поставь |заведи |запусти )?таймер(?: на)? (.+)", tn)
    if m and parse_duration(m.group(1)):
        if not _action_allowed("scheduler.write", explicit_consent):
            return _ACTION_DENIED
        sec = parse_duration(m.group(1))
        scheduler.add(time.time() + sec, f"Таймер на {fmt_duration(sec)} закончился.", "timer")
        return f"Таймер на {fmt_duration(sec)} запущен."

    # напоминание: «напомни через 10 минут позвонить маме», «напомни в 18:30 выключить плиту»
    m = re.match(r"напомни(?:те)?(?: мне)? (.+)", tn)
    if m:
        rest = m.group(1)
        when, what = None, rest
        mm = re.match(r"через ((?:\d+\s*(?:час\w*|мин\w*|сек\w*)\s*(?:и\s+)?)+)(.*)$", rest)
        if mm and parse_duration(mm.group(1)) and mm.group(2).strip():
            when = time.time() + parse_duration(mm.group(1))
            what = mm.group(2)
        mm = re.match(r"(?:(завтра) )?в (\d{1,2})(?:[: ](\d{2}))?(?: часов| часа| час)?(?: (утра|дня|вечера|ночи))? (.+)$", rest)
        if not when and mm:
            tomorrow, h, mi, part, what = mm.groups()
            h, mi = int(h), int(mi or 0)
            if h > 23 or mi > 59:
                return "Время указано некорректно. Используйте часы от 0 до 23 и минуты от 00 до 59."
            if part:
                if h < 1 or h > 12:
                    return "Время с указанием утра, дня, вечера или ночи должно быть от 1 до 12."
                if part in ("дня", "вечера"):
                    h = h % 12 + 12
                else:
                    h = h % 12
            target = now.replace(hour=h, minute=mi, second=0, microsecond=0)
            if tomorrow or target <= now:
                target += dt.timedelta(days=1)
            when = target.timestamp()
        if not when:
            return "Когда напомнить? Скажите, например: «напомни через 10 минут…» или «напомни в 18:30…»."
        if not _action_allowed("scheduler.write", explicit_consent):
            return _ACTION_DENIED
        what = re.sub(r"^(что|чтобы|про|о|об) ", "", what).strip()
        scheduler.add(when, f"Напоминаю: {what}.", "reminder")
        return f"Хорошо, напомню {dt.datetime.fromtimestamp(when):%d.%m в %H:%M}: {what}."

    if re.search(r"\b(какие|покажи|список).*(напоминани|таймер)", t):
        if not _action_allowed("scheduler.read", explicit_consent):
            return _ACTION_DENIED
        items = scheduler.upcoming()
        if not items:
            return "Напоминаний и таймеров нет."
        return "Запланировано: " + "; ".join(
            f"{dt.datetime.fromtimestamp(i['when']):%H:%M} — {i['text'].replace('Напоминаю: ', '')}" for i in items[:5])
    if re.search(r"\b(отмени|удали|сбрось).*(напоминани|таймер)", t):
        if not _action_allowed("scheduler.write", explicit_consent):
            return _ACTION_DENIED
        n = scheduler.cancel_all("timer" if "таймер" in t and "напомин" not in t else None)
        return f"Отменено: {n}." if n else "Отменять нечего."

    # громкость и музыка
    if re.fullmatch(r"(сделай )?(громче|погромче|прибавь звук|добавь звук)", t):
        if not media_action("volume up", 5, explicit_consent):
            return _ACTION_DENIED
        return "Громче."
    if re.fullmatch(r"(сделай )?(тише|потише|убавь звук)", t):
        if not media_action("volume down", 5, explicit_consent):
            return _ACTION_DENIED
        return "Тише."
    if re.fullmatch(r"(выключи звук|без звука|включи звук|отключи звук)", t):
        if not media_action("volume mute", explicit_consent=explicit_consent):
            return _ACTION_DENIED
        return "Готово."
    if re.fullmatch(r"(пауза|поставь на паузу|продолжи|продолжай музыку|включи музыку|играй|воспроизведи)", t):
        if not media_action("play/pause media", explicit_consent=explicit_consent):
            return _ACTION_DENIED
        return ""
    if re.fullmatch(r"(следующий трек|следующая песня|дальше трек|переключи трек)", t):
        if not media_action("next track", explicit_consent=explicit_consent):
            return _ACTION_DENIED
        return ""
    if re.fullmatch(r"(предыдущий трек|предыдущая песня|верни трек)", t):
        if not media_action("previous track", explicit_consent=explicit_consent):
            return _ACTION_DENIED
        return ""

    # интернет
    m = re.match(r"(?:найди в интернете|найди в гугле|загугли|поищи в интернете|найди в яндексе) (.+)", t)
    if m:
        if not _action_allowed("browser.open", explicit_consent):
            return _ACTION_DENIED
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(m.group(1)))
        return f"Ищу: {m.group(1)}."
    # поиск прямо на YouTube: «найди на ютубе лекции по физике», «включи на ютубе …»
    m = re.match(r"(?:найди|поищи|включи|открой|покажи) (?:на|в) (?:ютубе|youtube)\s+(.+)", t)
    if m:
        if not _action_allowed("browser.open", explicit_consent):
            return _ACTION_DENIED
        webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(m.group(1)))
        return f"Ищу на YouTube: {m.group(1)}."
    # сайты в любой форме: «зайди на страницу ютуба», «перейди на гитхаб в браузере», «открой сайт example.com»
    m = re.match(r"(?:открой|открыть|зайди|зайти|перейди|перейти)(?: на| в)?(?: главную)?(?: страниц\w*| сайт\w*)?"
                 r"(?: в браузере)?\s+(.+?)(?: в браузере)?$", t)
    if m:
        name = re.sub(r"^(в нем|в нём|там|в браузере)\s+", "", m.group(1).strip())
        url = site_url(name)
        if url:
            if not _action_allowed("browser.open", explicit_consent):
                return _ACTION_DENIED
            webbrowser.open(url)
            return f"Открываю {name}."

    # система
    if re.fullmatch(r"(заблокируй (компьютер|экран|пк)|блокировка)", t):
        if not _action_allowed("desktop.lock", explicit_consent):
            return _ACTION_DENIED
        ctypes.windll.user32.LockWorkStation(); return "Блокирую."
    if re.fullmatch(r"(сделай )?(скриншот|снимок экрана)", t):
        if not _action_allowed("desktop.capture", explicit_consent):
            return _ACTION_DENIED
        os.startfile("ms-screenclip:"); return ""   # «Ножницы» без Win+Shift+S: синтетический Win сбоил при русской раскладке
    return None
