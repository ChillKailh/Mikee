"""Навыки Mike: фраза-триггер -> набор шагов. Выполняются локально, без ИИ.

ИИ участвует только при ОБУЧЕНИИ (один раз составляет навык) и в шаге "ask",
если навык по смыслу требует ответа нейросети. Действия требуют разрешения после
просмотра плана; его изменение отзывает сохранённый grant.
"""
import copy
import hashlib
import difflib
import json
import os
import re
import tempfile
import subprocess
import threading
import time
import webbrowser

import config
import tool_registry

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = getattr(config, "SKILLS_DIR", os.path.join(HERE, "skills"))

STEP_TYPES = {"open", "url", "keys", "text", "wait", "powershell", "say", "ask", "volume", "task", "command", "plugin"}
MAX_DEPTH = 3   # навык может звать команды и другие навыки, но не бесконечно
MAX_SKILL_FILE_BYTES = 100_000
DELIVER = ("window", "telegram", "voice")   # куда отдавать результат сценария по клавише/расписанию
QUIET_STEPS = {"task", "say", "wait", "url", "ask"}   # не трогают клавиатуру — можно параллельно с разговором
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MATCH_THRESHOLD = 0.86
PROTECTED_STEP_EFFECTS = {
    "open": "write", "url": "write", "keys": "write", "text": "write",
    "volume": "write", "command": "system", "plugin": "system", "powershell": "system",
}
_PERMISSION_PLAN_FIELDS = ("name", "triggers", "steps", "reply", "hotkey", "schedule", "deliver")


def norm(s: str) -> str:
    s = re.sub(r"[^\w\s]", " ", s.lower().replace("ё", "е"))
    s = re.sub(r"^(майк|mike)\s+", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


# ---------- хранилище ----------
def _is_link_or_junction(path):
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _has_link_component(path):
    absolute = os.path.abspath(path)
    drive, tail = os.path.splitdrive(absolute)
    current = drive + os.sep
    for part in tail.strip(os.sep).split(os.sep):
        if not part:
            continue
        current = os.path.join(current, part)
        if os.path.lexists(current) and _is_link_or_junction(current):
            return True
    return False


def _safe_skill_dir(create=False):
    directory = os.path.abspath(SKILLS_DIR)
    if _has_link_component(directory):
        raise OSError("папка skills содержит ссылку или junction")
    if create:
        os.makedirs(directory, exist_ok=True)
    return directory


def _path(name: str) -> str:
    slug = re.sub(r"[^\w-]+", "_", str(name or "").strip().lower()) or "skill"
    directory = _safe_skill_dir()
    target = os.path.abspath(os.path.join(directory, slug + ".json"))
    if os.path.commonpath([directory, target]) != directory:
        raise ValueError("путь skill выходит за пределы папки")
    if os.path.lexists(target) and _is_link_or_junction(target):
        raise OSError("файл skill является ссылкой")
    return target


_cache = {"key": None, "skills": []}


def requires_authorization(spec: dict) -> bool:
    steps = spec.get("steps", []) if isinstance(spec, dict) else []
    return any(isinstance(step, dict) and step.get("type") in PROTECTED_STEP_EFFECTS for step in steps)


def _permission_plan_fingerprint(spec: dict) -> str:
    plan = {key: copy.deepcopy(spec[key]) for key in _PERMISSION_PLAN_FIELDS if key in spec}
    dependencies = []
    for step in spec.get("steps", []):
        if not isinstance(step, dict) or step.get("type") != "plugin":
            continue
        try:
            import plugins
            digest = plugins.execution_fingerprint(str(step.get("name", "")))
        except Exception:
            digest = None
        dependencies.append([step.get("name"), digest])
    payload = json.dumps(
        {"plan": plan, "plugin_dependencies": dependencies},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def has_execution_grant(spec: dict) -> bool:
    if not isinstance(spec, dict) or not requires_authorization(spec):
        return False
    grant = spec.get("_execution_grant")
    if not isinstance(grant, dict) or grant.get("version") != 1:
        return False
    fingerprint = grant.get("fingerprint")
    return isinstance(fingerprint, str) and fingerprint == _permission_plan_fingerprint(spec)


def execution_fingerprint(spec: dict) -> str:
    """Отпечаток плана и файлов плагинов для одноразового подтверждения."""
    return _permission_plan_fingerprint(spec)


def _step_decision(step_type: str, explicit_consent: bool):
    descriptor = tool_registry.ToolDescriptor(
        "skill.execute", "skill", PROTECTED_STEP_EFFECTS[step_type],
        title=f"Шаг навыка: {step_type}", description="Действие из сохранённого сценария.",
    )
    return tool_registry.PERMISSIONS.evaluate_descriptor(
        descriptor, explicit_consent=explicit_consent,
    )


def _permission_message(spec: dict) -> str:
    return f"Навык «{spec.get('name', 'без названия')}» не запущен: требуется подтвердить шаги и сохранить разрешение."


def _folder_key():
    """Fingerprint regular skill files only; exclude symlinks/junctions."""
    directory = _safe_skill_dir(create=True)
    items = []
    with os.scandir(directory) as it:
        for entry in it:
            if not entry.name.endswith(".json") or entry.is_symlink() or _is_link_or_junction(entry.path):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                digest = hashlib.sha256()
                with open(entry.path, "rb") as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
                items.append((entry.name, digest.hexdigest()))
            except OSError:
                continue
    return directory, tuple(sorted(items))


def load_all() -> list:
    """Load validated skills, ignoring unsafe paths and malformed files."""
    try:
        key = _folder_key()
    except OSError:
        return []
    if key != _cache["key"]:
        directory, items = key
        skills = []
        for fn, _digest in items:
            path = os.path.join(directory, fn)
            try:
                if _has_link_component(path) or os.path.getsize(path) > MAX_SKILL_FILE_BYTES:
                    continue
                with open(path, encoding="utf-8") as f:
                    s = json.load(f)
                ok, _ = validate(s)
                if ok:
                    skills.append(s)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError):
                pass
        _cache["key"], _cache["skills"] = key, skills
    return copy.deepcopy(_cache["skills"])


def save(spec: dict, authorize: bool = False):
    ok, reason = validate(spec)
    if not ok:
        raise ValueError(f"некорректный навык: {reason}")
    spec = copy.deepcopy(spec)
    spec.pop("_execution_grant", None)
    if requires_authorization(spec) and authorize is not True:
        raise ValueError("Для такого сценария нужно явно подтвердить разрешение при сохранении.")
    if requires_authorization(spec):
        spec["_execution_grant"] = {
            "version": 1,
            "fingerprint": _permission_plan_fingerprint(spec),
        }
    serialized = json.dumps(spec, ensure_ascii=False, indent=2)
    if len(serialized.encode("utf-8")) > MAX_SKILL_FILE_BYTES:
        raise ValueError(f"Навык превышает лимит файла {MAX_SKILL_FILE_BYTES} байт.")
    directory = _safe_skill_dir(create=True)
    target = _path(spec["name"])
    tmp = ""
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory,
                                        prefix=".skill-", suffix=".tmp", delete=False) as f:
            tmp = f.name
            f.write(serialized)
            f.flush()
            os.fsync(f.fileno())
        if _is_link_or_junction(target):
            raise OSError("файл skill стал ссылкой")
        os.replace(tmp, target)
        tmp = ""
        _cache["key"] = None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def revoke_grant(name: str) -> bool:
    """Отозвать сохранённое разрешение навыка без удаления самого сценария."""
    target = _path(name)
    if not os.path.isfile(target) or _is_link_or_junction(target):
        return False
    if os.path.getsize(target) > MAX_SKILL_FILE_BYTES:
        raise ValueError(f"Навык превышает лимит файла {MAX_SKILL_FILE_BYTES} байт.")
    with open(target, encoding="utf-8") as f:
        spec = json.load(f)
    if not isinstance(spec, dict) or "_execution_grant" not in spec:
        return False
    spec.pop("_execution_grant", None)
    serialized = json.dumps(spec, ensure_ascii=False, indent=2)
    directory = _safe_skill_dir(create=False)
    tmp = ""
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory,
                                        prefix=".skill-", suffix=".tmp", delete=False) as f:
            tmp = f.name
            f.write(serialized)
            f.flush()
            os.fsync(f.fileno())
        if _is_link_or_junction(target):
            raise OSError("файл skill стал ссылкой")
        os.replace(tmp, target)
        tmp = ""
        _cache["key"] = None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return True


def delete(name: str) -> bool:
    p = _path(name)
    if os.path.isfile(p) and not _is_link_or_junction(p):
        os.remove(p)
        _cache["key"] = None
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
    raw_name = spec.get("name", "")
    if not isinstance(raw_name, str):
        return False, "название навыка должно быть строкой"
    name = raw_name.strip()
    if not name or len(name) > 80:
        return False, "название навыка должно быть от 1 до 80 символов"
    reply = spec.get("reply", "")
    if not isinstance(reply, str) or len(reply) > 2000:
        return False, "ответ навыка должен быть строкой до 2000 символов"
    trig = spec.get("triggers")
    if not isinstance(trig, list) or not trig or len(trig) > 20:
        return False, "нужно от 1 до 20 фраз-триггеров"
    if any(not isinstance(t, str) or not t.strip() or len(t) > 100 for t in trig):
        return False, "триггеры должны быть непустыми строками до 100 символов"
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps or len(steps) > 30:
        return False, "нужно от 1 до 30 шагов"
    for index, st in enumerate(steps, 1):
        step_type = st.get("type") if isinstance(st, dict) else None
        if not isinstance(step_type, str) or step_type not in STEP_TYPES:
            return False, f"шаг {index}: неизвестный тип"
        t = step_type
        text_fields = {
            "open": ("target", 300), "url": ("url", 2000), "keys": ("keys", 80),
            "text": ("text", 2000), "say": ("text", 2000), "ask": ("prompt", 2000),
            "task": ("prompt", 2000), "command": ("text", 300), "plugin": ("name", 80),
        }
        if t in text_fields:
            field, limit = text_fields[t]
            value = st.get(field, "")
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                return False, f"шаг {index}: поле {field} должно быть непустой строкой до {limit} символов"
        if t == "url":
            from urllib.parse import urlsplit
            try:
                parts = urlsplit(st["url"])
                _port = parts.port  # ValueError на неверном порте
                valid = (parts.scheme in ("http", "https") and bool(parts.hostname) and
                         not parts.username and not parts.password and not any(ch.isspace() for ch in st["url"]))
            except ValueError:
                valid = False
            if not valid:
                return False, f"шаг {index}: разрешена только корректная ссылка HTTP/HTTPS без логина"
        if t == "keys":
            keys = st["keys"].lower().replace(" ", "")
            if not re.fullmatch(r"[a-z0-9_+]{1,80}", keys):
                return False, f"шаг {index}: неверный формат клавиш"
            times = st.get("times", 1)
            if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= 20:
                return False, f"шаг {index}: число нажатий должно быть от 1 до 20"
        if t == "wait":
            seconds = st.get("seconds", 1)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds <= 10:
                return False, f"шаг {index}: ожидание должно быть от 0 до 10 секунд"
        if t == "volume":
            level = st.get("level", 50)
            if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100:
                return False, f"шаг {index}: громкость должна быть от 0 до 100"
        if t == "powershell":
            script = st.get("script")
            if not isinstance(script, str) or not script.strip() or len(script) > 10000:
                return False, f"шаг {index}: скрипт PowerShell должен быть от 1 до 10000 символов"
    dl = spec.get("deliver")
    if dl is not None and (not isinstance(dl, list) or len(dl) > 3 or any(d not in DELIVER for d in dl)):
        return False, "непонятно, куда отдавать результат"
    hk = spec.get("hotkey")
    if hk not in (None, "") and (not isinstance(hk, str) or len(hk) > 50 or not re.fullmatch(r"[\w +]+", hk)):
        return False, "непонятная клавиша запуска"
    sch = spec.get("schedule")
    if sch:
        if not isinstance(sch, dict) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(sch.get("time", ""))):
            return False, "время расписания должно быть в виде ЧЧ:ММ"
        days = sch.get("days")
        if not isinstance(days, list) or not days or len(days) > 7 or any(isinstance(d, bool) or not isinstance(d, int) or d not in range(7) for d in days):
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
    return requires_authorization(spec)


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
            detail = f" с текстом «{st['text']}»" if st.get("text") else ""
            lines.append(f"{i}. плагин `{st.get('name', '')}`{detail}")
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


def set_volume(level: int, explicit_consent=False) -> bool:
    """Изменить громкость через общий permission-aware keyboard adapter."""
    import features

    level = max(0, min(100, level))
    for _ in range(50):
        if not features.send_keys("volume down", explicit_consent=explicit_consent):
            return False
    for _ in range(round(level / 2)):
        if not features.send_keys("volume up", explicit_consent=explicit_consent):
            return False
    return True


_depth = threading.local()


def run(
    spec: dict, speak, show=None, command=None, ask=None, task=None,
    explicit_consent=False, expected_fingerprint=None,
) -> str:
    """Выполнить навык. speak(text), show(text) — колбэки Mike; command(phrase) — выполнить фразу как
    голосовую команду Mike (шаг «command»); ask(prompt)->str и task(prompt)->str — ИИ (шаги «ask», «task»).
    Возвращает фразу для озвучки (для задач ИИ — их результат)."""
    ok, reason = validate(spec)
    if not ok:
        return f"Навык не запущен: некорректное описание ({reason})."
    depth = getattr(_depth, "value", 0)
    if depth >= MAX_DEPTH:
        return f"Навык «{spec['name']}» зовёт сам себя — остановил."
    authorized = explicit_consent is True or has_execution_grant(spec)
    fingerprint = _permission_plan_fingerprint(spec)
    if expected_fingerprint is not None and expected_fingerprint != fingerprint:
        return _permission_message(spec)
    if requires_authorization(spec):
        for step in spec["steps"]:
            step_type = step["type"]
            if step_type in PROTECTED_STEP_EFFECTS and not _step_decision(step_type, authorized).authorized:
                return _permission_message(spec)
    _depth.value = depth + 1
    try:
        return _run(spec, speak, show, command, ask, task, explicit_consent is True, fingerprint)
    finally:
        _depth.value = depth


def _run(spec: dict, speak, show, command, ask, task, explicit_consent=False, expected_fingerprint=None) -> str:
    reply = spec.get("reply") or "Готово."
    said = []
    for st in spec["steps"]:
        t = st["type"]
        try:
            step_consent = explicit_consent is True or has_execution_grant(spec)
            if t in PROTECTED_STEP_EFFECTS:
                if expected_fingerprint != _permission_plan_fingerprint(spec):
                    return _permission_message(spec)
                if not _step_decision(t, step_consent).authorized:
                    return _permission_message(spec)
            if t == "open":
                _open(str(st.get("target", "")))
            elif t == "url":
                webbrowser.open(str(st.get("url", "")))
            elif t == "keys":
                import features
                for _ in range(max(1, min(int(st.get("times", 1)), 20))):
                    if not features.send_keys(str(st.get("keys", "")), explicit_consent=step_consent):
                        return f"Навык «{spec['name']}»: отправка клавиш не выполнена."
                    time.sleep(0.05)
            elif t == "text":
                import features
                if not features.type_text(str(st.get("text", "")), explicit_consent=step_consent):
                    return f"Навык «{spec['name']}»: ввод текста не выполнен."
            elif t == "wait":
                time.sleep(min(float(st.get("seconds", 1)), 10))
            elif t == "say":
                speak(str(st.get("text", "")))
            elif t == "volume":
                if not set_volume(int(st.get("level", 50)), explicit_consent=step_consent):
                    return f"Навык «{spec['name']}»: изменение громкости не выполнено."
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
                plugin_name = str(st.get("name", ""))
                plugin_fingerprint = plugins.execution_fingerprint(plugin_name)
                if not plugin_fingerprint:
                    return f"Плагин «{plugin_name}» недоступен или изменился."
                r = plugins.run(
                    plugin_name, str(st.get("text", "")),
                    explicit_consent=step_consent,
                    expected_fingerprint=plugin_fingerprint,
                )
                if r:
                    said.append(r)
            elif t == "powershell":
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", str(st.get("script", ""))],
                    timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), capture_output=True,
                )
                if result.returncode != 0:
                    return f"PowerShell-шаг навыка «{spec['name']}» завершился с кодом {result.returncode}."
            elif t in ("ask", "task"):
                fn = (task or ask) if t == "task" else ask
                if fn is None:
                    return f"Шаг «{t}» здесь не поддерживается."
                answer = fn(str(st.get("prompt", "")))
                if t == "ask" and show:
                    show(answer)
                reply = answer
        except Exception as e:
            error_type = type(e).__name__
            print(f"навык «{spec['name']}», шаг {t}: {error_type}")
            return f"Шаг «{t}» не выполнился ({error_type})."
    if not spec.get("reply") and len(said) == 1:
        return said[0]        # навык из одной команды отвечает её словами («Сейчас 15:20»)
    return reply
