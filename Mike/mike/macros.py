"""Навыки голосом, без ИИ: Mike сам собирает «функции» из команд, которые уже понимает.

• «запиши навык рабочий режим» → шаги голосом → «готово»;
• «когда я говорю «кино», открой ютуб, потом полный экран, потом громкость 70»;
• «открой хром и потом новая вкладка» — цепочка без сохранения;
• «нажми ctrl shift escape», «нажми enter 3 раза» — клавиши голосом.

Здесь только разбор фраз (тестируется без Windows); выполнение — в skills.run и mike.py.
"""
import re

# разделители шагов в цепочке
CHAIN_SPLIT = re.compile(r"\s*(?:,\s*)?(?:\bи\s+)?\b(?:потом|затем|после этого|после чего|а потом)\b\s*,?\s*")
# фразы, внутри которых «потом» — часть текста, а не новый шаг
NO_CHAIN = re.compile(r"^(напомни|напоминай|запиши|запомни|напечатай|диктовка|добавь|отправь|найди|поищи|"
                      r"каждый|каждое|каждую|по будням|по выходным|если|скажи|когда я говорю|когда скажу|"
                      r"создай навык|новый навык|запиши навык|добавь в навык)\b")

# названия клавиш по-русски → имена библиотеки keyboard
KEY_WORDS = {
    "контрол": "ctrl", "контроль": "ctrl", "ктрл": "ctrl", "control": "ctrl", "ctrl": "ctrl",
    "шифт": "shift", "shift": "shift", "альт": "alt", "alt": "alt",
    "виндовс": "windows", "вин": "windows", "win": "windows", "windows": "windows", "пуск": "windows",
    "энтер": "enter", "ентер": "enter", "ввод": "enter", "enter": "enter",
    "эскейп": "esc", "искейп": "esc", "эскейт": "esc", "escape": "esc", "esc": "esc", "эск": "esc",
    "таб": "tab", "tab": "tab", "пробел": "space", "space": "space",
    "бэкспейс": "backspace", "backspace": "backspace", "стереть": "backspace",
    "делит": "delete", "делете": "delete", "delete": "delete", "del": "delete",
    "вверх": "up", "стрелка вверх": "up", "вниз": "down", "стрелка вниз": "down",
    "влево": "left", "стрелка влево": "left", "вправо": "right", "стрелка вправо": "right",
    "хоум": "home", "home": "home", "энд": "end", "end": "end",
    "пейдж ап": "page up", "page up": "page up", "пейдж даун": "page down", "page down": "page down",
    "принтскрин": "print screen", "print screen": "print screen",
    "плюс": "plus", "минус": "minus",
}
COUNT_WORDS = {"один": 1, "одну": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
               "семь": 7, "восемь": 8, "девять": 9, "десять": 10}
MAX_PRESSES = 20


def _norm(s: str) -> str:
    s = re.sub(r"[^\w\s+:./\-]", " ", s.lower().replace("ё", "е"))
    return re.sub(r"\s+", " ", s).strip()


def parse_keys(phrase: str):
    """«ctrl shift escape» / «контрол плюс с» / «enter 3 раза» → ("ctrl+shift+esc", 1). None — не клавиши."""
    t = _norm(phrase)
    times = 1
    m = re.search(r"\s+(\d+|" + "|".join(COUNT_WORDS) + r")\s+раз(а)?$", t)
    if m:
        n = m.group(1)
        times = int(n) if n.isdigit() else COUNT_WORDS[n]
        t = t[:m.start()].strip()
    t = re.sub(r"\b(клавиш[уиа]?|кнопк[уиа]?|сочетание|комбинаци[юя])\b", " ", t)
    t = t.replace("+", " ")
    words = t.split()
    keys, i = [], 0
    while i < len(words):
        two = " ".join(words[i:i + 2])
        if two in KEY_WORDS and two != words[i]:
            keys.append(KEY_WORDS[two])
            i += 2
            continue
        w = words[i]
        if w in ("и", "плюс"):          # «контрол плюс с» — «плюс» как разделитель, если это не последняя клавиша
            if i == len(words) - 1:
                keys.append("plus")
            i += 1
            continue
        if w in KEY_WORDS:
            keys.append(KEY_WORDS[w])
        elif re.fullmatch(r"f([1-9]|1[0-2])|ф([1-9]|1[0-2])", w):
            keys.append("f" + w[1:])
        elif re.fullmatch(r"[a-z0-9]", w):
            keys.append(w)
        elif re.fullmatch(r"[а-я]", w):
            keys.append(RU_TO_EN.get(w, w))   # «контрол с» — та же клавиша, что C
        else:
            return None
        i += 1
    if not keys:
        return None
    return "+".join(keys), max(1, min(times, MAX_PRESSES))


# русская буква → клавиша на той же позиции и латинская буква по звучанию («контрол цэ»)
RU_TO_EN = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "з": "z", "и": "i", "к": "k", "л": "l",
            "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "c", "т": "t", "у": "u", "ф": "f", "х": "h",
            "ц": "c", "ы": "y", "ж": "j", "ш": "w", "щ": "w", "э": "e", "я": "z", "й": "q", "ч": "x", "ю": "u"}


def split_chain(text: str) -> list:
    """«открой хром и потом новая вкладка» → ["открой хром", "новая вкладка"]. Одна часть — не цепочка."""
    t = text.strip()
    if NO_CHAIN.match(_norm(t)):
        return [t]
    parts = [p.strip(" ,.;") for p in CHAIN_SPLIT.split(t)]
    return [p for p in parts if p]


def split_steps(text: str) -> list:
    """Шаги навыка: как цепочка, плюс запятые и «и» между командами не нужны — только явные «потом»/«затем»
    или запятая/точка с запятой."""
    parts = []
    for p in CHAIN_SPLIT.split(text.strip()):
        parts += [x.strip(" ,.;") for x in re.split(r"\s*[;,]\s*", p)]
    return [p for p in parts if p]


def phrase_to_step(phrase: str) -> dict:
    """Фраза шага → шаг навыка. Всё, что не распознано как особый шаг, — «команда»: Mike выполнит её как
    обычную голосовую команду."""
    raw = phrase.strip()
    t = _norm(raw)
    m = re.fullmatch(r"(?:подожди|жди|пауза|подождать)\s*(\d+(?:[.,]\d+)?)?\s*(секунд\w*|сек|с)?", t)
    if m:
        sec = float((m.group(1) or "1").replace(",", "."))
        return {"type": "wait", "seconds": min(sec, 10)}
    m = re.fullmatch(r"(?:нажми|нажать|жми)\s+(.+)", t)
    if m:
        k = parse_keys(m.group(1))
        if k:
            step = {"type": "keys", "keys": k[0]}
            if k[1] > 1:
                step["times"] = k[1]
            return step
    m = re.match(r"^\s*(?:напечатай|напиши|введи)\s+(?:текст\s+)?(.+)$", raw, re.I)
    if m:
        return {"type": "text", "text": m.group(1).strip(" «»\"")}
    m = re.match(r"^\s*(?:скажи|произнеси)\s+(.+)$", raw, re.I)
    if m:
        return {"type": "say", "text": m.group(1).strip(" «»\"")}
    m = re.fullmatch(r"(?:открой\s+)?(?:ссылку\s+)?(https?://\S+)", t)
    if m:
        return {"type": "url", "url": m.group(1)}
    return {"type": "command", "text": raw}


def step_text(st: dict) -> str:
    """Короткое описание шага для ответа голосом / в окне."""
    t = st.get("type")
    if t == "command":
        return st.get("text", "")
    if t == "wait":
        return f"подождать {st.get('seconds', 1):g} с"
    if t == "keys":
        n = st.get("times", 1)
        return f"нажать {st.get('keys', '')}" + (f" ×{n}" if n > 1 else "")
    if t == "text":
        return f"напечатать «{st.get('text', '')}»"
    if t == "say":
        return f"сказать «{st.get('text', '')}»"
    if t == "volume":
        return f"громкость {st.get('level', 50)}%"
    if t == "url":
        return f"открыть {st.get('url', '')}"
    if t == "open":
        return f"открыть {st.get('target', '')}"
    if t == "powershell":
        return "скрипт PowerShell"
    if t == "plugin":
        return f"плагин {st.get('name', '')}"
    return t or "?"


_Q = r"[«\"'“„]?"
_EQ = r"[»\"'”“]?"


def parse_oneliner(text: str):
    """«когда я говорю «кино», открой ютуб, потом полный экран» / «создай навык кино: открой ютуб, потом …»
    → (имя, [шаги]). None — не похоже."""
    t = text.strip()
    m = re.match(rf"^(?:когда я (?:говорю|скажу)|если я скажу|на (?:фразу|слово))\s+{_Q}(.+?){_EQ}\s*[,:\-—]+\s*(.+)$", t, re.I)
    if not m:
        m = re.match(rf"^(?:создай|сделай|новый|добавь)\s+(?:навык|команду|сценарий)\s+{_Q}(.+?){_EQ}\s*[:\-—]+\s*(.+)$", t, re.I)
    if not m:
        return None
    name = m.group(1).strip(" «»\"',.")
    steps = [phrase_to_step(p) for p in split_steps(m.group(2))]
    if not name or not steps:
        return None
    return name, steps


def make_spec(name: str, steps: list) -> dict:
    name = re.sub(r"\s+", " ", name).strip()
    return {"name": name, "triggers": [name.lower()], "steps": steps, "reply": "Готово."}


# ---------- запись навыка голосом ----------
RE_START = re.compile(r"^(?:запиши|записывай|создай|новый|научись)\s+(?:новый\s+)?(?:навык|команду|сценарий)\s+(.+)$")
RE_DONE = re.compile(r"^(?:готово|все|всё|конец записи|закончи запись|сохрани навык|стоп запись|хватит)$")
RE_CANCEL = re.compile(r"^(?:отмена|отмени запись|отмени навык|не надо|забудь)$")
RE_UNDO = re.compile(r"^(?:убери|удали|отмени) (?:последний|прошлый) шаг$")
RE_ADD = re.compile(r"^(?:добавь|допиши)\s+(?:в навык|к навыку)\s+(.+?)\s+шаг\s+(.+)$")
RE_SHOW = re.compile(r"^(?:покажи|прочитай|расскажи) (?:навык|шаги навыка)\s+(.+)$")


class Recorder:
    """Запись навыка: каждая фраза — шаг, пока не скажете «готово»."""

    def __init__(self, name: str):
        self.name = name.strip(" «»\"")
        self.steps = []

    def feed(self, text: str, t: str):
        """Возвращает ("step", ответ) | ("undo", ответ) | ("done", spec|None) | ("cancel", ответ)."""
        if RE_DONE.match(t):
            return "done", (make_spec(self.name, self.steps) if self.steps else None)
        if RE_CANCEL.match(t):
            return "cancel", f"Запись навыка «{self.name}» отменена."
        if RE_UNDO.match(t):
            if not self.steps:
                return "undo", "Шагов пока нет."
            st = self.steps.pop()
            return "undo", f"Убрал шаг: {step_text(st)}."
        new = [phrase_to_step(p) for p in split_chain(text)]
        self.steps += new
        return "step", f"Шаг {len(self.steps)}: {'; '.join(step_text(s) for s in new)}. Дальше или «готово»."


# ---------- окна программ по названию: «переключись на телеграм», «закрой хром» ----------
NOT_APPS = re.compile(r"^(окно|окна|это|эту|все|всё|вкладку|вкладки|программу|текущее|активное|"
                      r"зависш\w*|дневник|файл|папку|раскладку|вставку)\b")


def match_windows(name: str, wins: list) -> list:
    """Окна (из desktop.windows()), подходящие под произнесённое название программы."""
    import difflib
    import os
    import apps
    s = re.sub(r"^(программу|приложение|окно)\s+", "", _norm(name))
    if not s or NOT_APPS.match(s):
        return []
    target = apps.ALIASES.get(s, s)
    close = difflib.get_close_matches(s, list(apps.ALIASES), n=1, cutoff=0.8)
    if target == s and close:
        target = apps.ALIASES[close[0]]
    variants = {s, target, target.translate(apps.TRANSLIT), s.translate(apps.TRANSLIT)}
    variants = {v for v in variants if len(v) >= 3}
    out = []
    for w in wins:
        exe = os.path.splitext(os.path.basename(w.get("exe") or ""))[0].lower()
        title = (w.get("title") or "").lower()
        if any(v in exe or v in title or (exe and difflib.SequenceMatcher(None, v, exe).ratio() >= 0.8)
               for v in variants):
            out.append(w)
    return out
