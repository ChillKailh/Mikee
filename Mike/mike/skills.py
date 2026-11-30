"""Навыки Mike: фраза-триггер -> набор шагов. Выполняются локально, без ИИ.

ИИ участвует только при ОБУЧЕНИИ (один раз составляет навык) и в шаге "ask",
если навык по смыслу требует ответа нейросети.
"""
import copy
import difflib
import json
import os
import re
import subprocess
import time
import webbrowser

import keyboard

import config

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = getattr(config, "SKILLS_DIR", os.path.join(HERE, "skills"))

STEP_TYPES = {"open", "url", "keys", "text", "wait", "powershell", "say", "ask", "volume", "task", "command", "plugin"}
MAX_DEPTH = 3   # навык может звать команды и другие навыки, но не бесконечно
DELIVER = ("window", "telegram", "voice")   # куда отдавать результат сценария по клавише/расписанию
QUIET_STEPS = {"task", "say", "wait", "url", "ask"}   # не трогают клавиатуру — можно параллельно с разговором
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MATCH_THRESHOLD = 0.86


def norm(s: str) -> str:
    s = re.sub(r"[^\w\s]", " ", s.lower().replace("ё", "е"))
    s = re.sub(r"^(майк|mike)\s+", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


# ---------- хранилище ----------
def _path(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip().lower()) or "skill"
    return os.path.join(SKILLS_DIR, slug + ".json")


_cache = {"key": None, "skills": []}


def _folder_key():
    """Отпечаток папки навыков: имена, размеры и время изменения файлов (без чтения самих файлов)."""
    with os.scandir(SKILLS_DIR) as it:
        return (SKILLS_DIR, tuple(sorted((e.name, e.stat().st_mtime_ns, e.stat().st_size)
                                         for e in it if e.name.endswith(".json"))))


def load_all() -> list:
    """Все навыки. Файлы перечитываются, только когда в папке что-то изменилось (каждая фраза зовёт match)."""
    os.makedirs(SKILLS_DIR, exist_ok=True)
    key = _folder_key()
    if key != _cache["key"]:
        skills = []
        for fn in sorted(n for n, _t, _s in key[1]):
            try:
                with open(os.path.join(SKILLS_DIR, fn), encoding="utf-8") as f:
                    s = json.load(f)
                ok, _ = validate(s)
                if ok:
                    skills.append(s)
            except (OSError, json.JSONDecodeError):
                pass
        _cache["key"], _cache["skills"] = key, skills
    return copy.deepcopy(_cache["skills"])   # копия: вызывающий может менять навык, кэш не портится


def save(spec: dict):
    os.makedirs(SKILLS_DIR, exist_ok=True)
    with open(_path(spec["name"]), "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)


def delete(name: str) -> bool:
    p = _path(name)
    if os.path.exists(p):
        os.remove(p)
        return True
    return False


def find_by_name(name: str):
    n = norm(name)
    best, best_r = None, 0.0
    for s in load_all():
        r = difflib.SequenceMatcher(None, n, norm(s["name"])).ratio()
        if n and (n in norm(s["name"]) or norm(s["name"]) in n):
            r = max(r, 0.95)
        if r > best_r:
            best, best_r = s, r
    return best if best_r >= 0.7 else None


# ---------- проверка и описание ----------
def validate(spec) -> tuple:
    if not isinstance(spec, dict):
        return False, "ответ не является объектом"
    if not str(spec.get("name", "")).strip():
        return False, "нет названия"
    trig = spec.get("triggers")
    if not isinstance(trig, list) or not [t for t in trig if str(t).strip()]:
        return False, "нет фраз-триггеров"
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps:
        return False, "нет шагов"
    for st in steps:
        if not isinstance(st, dict) or st.get("type") not in STEP_TYPES:
            return False, f"неизвестный шаг: {st}"
    dl = spec.get("deliver")
    if dl is not None and (not isinstance(dl, list) or any(d not in DELIVER for d in dl)):
        return False, "непонятно, куда отдавать результат"
    hk = spec.get("hotkey")
    if hk not in (None, "") and not re.fullmatch(r"[\w +]+", str(hk)):
        return False, "непонятная клавиша запуска"
    sch = spec.get("schedule")
    if sch:
        if not isinstance(sch, dict) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(sch.get("time", ""))):
            return False, "время расписания должно быть в виде ЧЧ:ММ"
        days = sch.get("days")
        if not isinstance(days, list) or not days or any(d not in range(7) for d in days):
            return False, "выберите дни недели для расписания"
    return True, ""


def due(spec: dict, now) -> bool:
    """Пора ли запустить сценарий по расписанию (now — datetime)."""
    sch = spec.get("schedule") or {}
    return bool(sch) and now.weekday() in sch.get("days", []) and now.strftime("%H:%M") == sch.get("time")


def parse_import(raw: str) -> tuple:
    """Сценарий из файла (обмен с друзьями). Возвращает (spec, None) или (None, ошибка)."""
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError:
        return None, "это не файл сценария Mike"
    ok, err = validate(spec)
    if not ok:
        return None, err
    allowed = {"name", "triggers", "steps", "reply", "hotkey", "schedule", "deliver"}
    return {k: v for k, v in spec.items() if k in allowed}, None


def has_script(spec: dict) -> bool:
    return any(s["type"] in ("powershell", "keys", "text", "plugin") for s in spec["steps"])


def describe(spec: dict) -> str:
    lines = [f"**Навык: {spec['name']}**", "", "Фразы: " + ", ".join(f"«{t}»" for t in spec["triggers"]), "", "Шаги:"]
    for i, st in enumerate(spec["steps"], 1):
        t = st["type"]
        if t == "open":
            lines.append(f"{i}. открыть `{st.get('target', '')}`")
        elif t == "url":
            lines.append(f"{i}. открыть ссылку `{st.get('url', '')}`")
        elif t == "keys":
            lines.append(f"{i}. нажать `{st.get('keys', '')}`")
        elif t == "text":
            lines.append(f"{i}. напечатать «{st.get('text', '')}»")
        elif t == "wait":
            lines.append(f"{i}. подождать {st.get('seconds', 1)} с")
        elif t == "say":
            lines.append(f"{i}. сказать «{st.get('text', '')}»")
        elif t == "ask":
            lines.append(f"{i}. спросить ИИ: «{st.get('prompt', '')}» (единственный шаг с ИИ)")
        elif t == "powershell":
            lines.append(f"{i}. скрипт PowerShell:\n```\n{st.get('script', '')}\n```")
        elif t == "volume":
            lines.append(f"{i}. громкость {st.get('level', 50)}%")
        elif t == "command":
            lines.append(f"{i}. команда «{st.get('text', '')}»")
        elif t == "plugin":
            lines.append(f"{i}. плагин `{st.get('name', '')}`")
        elif t == "task":
            lines.append(f"{i}. задача для ИИ: «{st.get('prompt', '')}» (тратит лимит)")
    if spec.get("hotkey"):
        lines += ["", f"Клавиши: {spec['hotkey']}"]
    if spec.get("schedule"):
        sch = spec["schedule"]
        lines += ["", f"Расписание: {', '.join(WEEKDAYS[d] for d in sch['days'])} в {sch['time']}"]
    if spec.get("reply"):
        lines += ["", f"Ответ голосом: «{spec['reply']}»"]
    return "\n".join(lines)


# ---------- поиск навыка по фразе ----------
def match(text: str):
    t = norm(text)
    if not t:
        return None
    best, best_r = None, 0.0
    for s in load_all():
        for trig in s["triggers"]:
            nt = norm(str(trig))
            if not nt:
                continue
            r = 1.0 if t == nt else difflib.SequenceMatcher(None, t, nt).ratio()
            if r > best_r:
                best, best_r = s, r
    return best if best_r >= MATCH_THRESHOLD else None


# ---------- выполнение ----------
def _open(target: str):
    target = config.APPS.get(norm(target), target)
    os.startfile(target)   # без оболочки: «&» или кавычки в имени не выполнят лишнего


def set_volume(level: int):
    """Громкость в процентах без сторонних библиотек: в ноль, затем вверх (каждое нажатие — 2%)."""
    level = max(0, min(100, level))
    for _ in range(50):
        keyboard.send("volume down")
    for _ in range(round(level / 2)):
        keyboard.send("volume up")


_depth = [0]


def run(spec: dict, speak, show=None, command=None, ask=None, task=None) -> str:
    """Выполнить навык. speak(text), show(text) — колбэки Mike; command(phrase) — выполнить фразу как
    голосовую команду Mike (шаг «command»); ask(prompt)->str и task(prompt)->str — ИИ (шаги «ask», «task»).
    Возвращает фразу для озвучки (для задач ИИ — их результат)."""
    if _depth[0] >= MAX_DEPTH:
        return f"Навык «{spec['name']}» зовёт сам себя — остановил."
    _depth[0] += 1
    try:
        return _run(spec, speak, show, command, ask, task)
    finally:
        _depth[0] -= 1


def _run(spec: dict, speak, show, command, ask, task) -> str:
    reply = spec.get("reply") or "Готово."
    said = []
    for st in spec["steps"]:
        t = st["type"]
        try:
            if t == "open":
                _open(str(st.get("target", "")))
            elif t == "url":
                webbrowser.open(str(st.get("url", "")))
            elif t == "keys":
                for _ in range(max(1, min(int(st.get("times", 1)), 20))):
                    keyboard.send(str(st.get("keys", "")))
                    time.sleep(0.05)
            elif t == "text":
                keyboard.write(str(st.get("text", "")), delay=0.01)
            elif t == "wait":
                time.sleep(min(float(st.get("seconds", 1)), 10))
            elif t == "say":
                speak(str(st.get("text", "")))
            elif t == "volume":
                set_volume(int(st.get("level", 50)))
            elif t == "command":
                if command is None:
                    return "Шаг «команда» здесь не поддерживается."
                r = command(str(st.get("text", "")))
                if r is None:
                    return f"Не понял шаг «{st.get('text', '')}» — навык остановлен."
                if r:
                    said.append(r)
                time.sleep(0.3)   # окну нужно время открыться перед следующим шагом
            elif t == "plugin":
                import plugins
                r = plugins.run(str(st.get("name", "")), str(st.get("text", "")))
                if r:
                    said.append(r)
            elif t == "powershell":
                subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", str(st.get("script", ""))],
                    timeout=60, creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True,
                )
            elif t in ("ask", "task"):
                fn = (task or ask) if t == "task" else ask
                if fn is None:
                    return f"Шаг «{t}» здесь не поддерживается."
                answer = fn(str(st.get("prompt", "")))
                if t == "ask" and show:
                    show(answer)
                reply = answer
        except Exception as e:
            print(f"навык «{spec['name']}», шаг {t}: {e}")
            return f"Шаг «{t}» не выполнился: {e}"
    if not spec.get("reply") and len(said) == 1:
        return said[0]        # навык из одной команды отвечает её словами («Сейчас 15:20»)
    return reply
