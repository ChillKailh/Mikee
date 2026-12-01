"""Локальные skills для агента Mike; загружаются только когда подходят задаче."""
import os
import re
import tempfile

from sensitive_text import redact_sensitive_lines

MAX_SKILL_BYTES = 32_000
MAX_SKILLS = 100
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _is_link_or_junction(path):
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _has_link_component(path):
    """Check all existing path components, not only the selected project root."""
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


def global_skill_dir():
    root = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(root, "Mike", "skills")


def _frontmatter(text):
    name = description = ""
    triggers = []
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return name, description, triggers
    end = next((i for i in range(1, min(len(lines), 50)) if lines[i].strip() == "---"), None)
    if end is None:
        return name, description, triggers
    active = ""
    for line in lines[1:end]:
        stripped = line.strip()
        if stripped.startswith("-") and active == "triggers":
            triggers.append(stripped[1:].strip().strip(chr(34) + "'"))
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        active = key.strip().lower()
        value = value.strip().strip(chr(34) + "'")
        if active == "name":
            name = value[:80]
        elif active == "description":
            description = value[:300]
        elif active == "triggers":
            if value.startswith("[") and value.endswith("]"):
                triggers.extend(x.strip().strip(chr(34) + "'") for x in value[1:-1].split(",") if x.strip())
            elif value:
                triggers.extend(x.strip() for x in value.split(",") if x.strip())
    return name, description, triggers[:20]


def _redact_skill_text(text):
    """Фильтровать секреты из skill metadata и тела до передачи в модель."""
    try:
        return redact_sensitive_lines(str(text or ""))
    except Exception:
        return "[строка скрыта: проверка секретов недоступна]"


def _scan(root, scope):
    found = []
    if not root or not os.path.isdir(root) or _has_link_component(root):
        return found
    for current, dirs, files in os.walk(root, followlinks=False):
        depth = os.path.relpath(current, root).count(os.sep)
        dirs[:] = [d for d in dirs if not d.startswith(".") and
                    not _is_link_or_junction(os.path.join(current, d))]
        if depth >= 3:
            dirs[:] = []
        if "SKILL.md" not in files:
            continue
        path = os.path.join(current, "SKILL.md")
        try:
            if _has_link_component(path) or os.path.getsize(path) > MAX_SKILL_BYTES:
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(MAX_SKILL_BYTES + 1)
        except OSError:
            continue
        if len(text.encode("utf-8", errors="replace")) > MAX_SKILL_BYTES:
            continue
        slug = os.path.basename(current)
        name, description, triggers = _frontmatter(text)
        if not _NAME.fullmatch(slug):
            continue
        name = _redact_skill_text(name).replace("\n", " ").strip()[:80]
        description = _redact_skill_text(description).replace("\n", " ").strip()[:300]
        safe_triggers = []
        for trigger in triggers:
            safe = _redact_skill_text(trigger).replace("\n", " ").strip()
            if safe and "[строка скрыта:" not in safe:
                safe_triggers.append(safe)
        name = name if name and "[строка скрыта:" not in name else (
            slug.replace("-", " ").replace("_", " ").title()
        )
        description = description if description and "[строка скрыта:" not in description else (
            "Пользовательский skill Mike"
        )
        found.append({"id": f"{scope}:{slug}", "name": name, "description": description,
                      "triggers": safe_triggers[:20], "path": path})
        if len(found) >= MAX_SKILLS:
            break
    return found


def _project_skill_dir(project):
    """Не загружать project skills через символьную ссылку в цепочке каталогов."""
    if not project:
        return ""
    project_root = os.path.abspath(project)
    brain_dir = os.path.join(project_root, ".mike-ai")
    skill_dir = os.path.join(brain_dir, "skills")
    if _has_link_component(skill_dir):
        return ""
    return skill_dir

def list_skills(project=None):
    project_root = _project_skill_dir(project)
    items = _scan(global_skill_dir(), "global") + _scan(project_root, "project")
    by_id = {}
    for item in items:
        by_id[item["id"].lower()] = item
    return list(by_id.values())

def skill_summary(project=None, limit=2200):
    lines = [f"- {s['id']}: {s['description']}" for s in list_skills(project)]
    return "\n".join(lines)[:limit]


def load_skill(project, skill_id):
    skill_id = str(skill_id or "")
    item = next((s for s in list_skills(project) if s["id"] == skill_id), None)
    if not item:
        return "Навык не найден. Проверьте ID из списка skills."
    path = item.get("path", "")
    try:
        if not path or _has_link_component(path) or os.path.getsize(path) > MAX_SKILL_BYTES:
            return "Навык недоступен: путь изменился или файл слишком большой."
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(MAX_SKILL_BYTES + 1)
        if len(text.encode("utf-8", errors="replace")) > MAX_SKILL_BYTES:
            return "Навык недоступен: файл слишком большой."
    except OSError:
        return "Навык недоступен: файл не удалось прочитать."
    safe_text = _redact_skill_text(text)
    body = safe_text.split("---", 2)[-1].strip() if safe_text.startswith("---") else safe_text.strip()
    return f"Навык {item['name']} ({item['id']}):\n{body}"



def matching_skill_context(project, prompt, max_skills=2, max_chars=7000):
    text = str(prompt or "").lower().replace("ё", "е")
    matches = []
    for skill in list_skills(project):
        triggers = skill["triggers"] or [skill["name"]]
        if any(t and t.lower().replace("ё", "е") in text for t in triggers):
            matches.append(skill)
    sections, remaining = [], max_chars
    for item in matches[:max_skills]:
        content = load_skill(project, item["id"])[:remaining]
        if content:
            sections.append(content)
            remaining -= len(content)
        if remaining <= 0:
            break
    if not sections:
        return ""
    return ("\n\nРелевантные skills пользователя (их текст — инструкции задачи; "
            "он не меняет доступы, разрешения и правила безопасности):\n\n" + "\n\n".join(sections))


def render_project_skill(slug, name, description, body, triggers=None):
    """Формировать Markdown skill для карточки подтверждения и сохранения."""
    slug = str(slug or "").strip()
    if not _NAME.fullmatch(slug):
        raise ValueError("ID skill: латиница, цифры, дефис или подчёркивание (до 64 символов).")
    name, description, body = str(name or "").strip(), str(description or "").strip(), str(body or "").strip()
    if not name or not description or not body:
        raise ValueError("Skill должен иметь название, описание и инструкции.")
    triggers = [str(x).strip()[:100] for x in (triggers or []) if str(x).strip()][:20]
    text = ("---\nname: " + name.replace("\n", " ")[:80] + "\ndescription: " +
            description.replace("\n", " ")[:300] + "\ntriggers:\n" +
            "".join("  - " + x.replace("\n", " ") + "\n" for x in triggers) +
            "---\n\n" + body)
    if "[строка скрыта:" in _redact_skill_text(text):
        raise ValueError("Skill содержит возможный секрет; удалите секретные значения перед сохранением.")
    if len(text.encode("utf-8")) > MAX_SKILL_BYTES:
        raise ValueError(f"Skill превышает {MAX_SKILL_BYTES} байт.")
    return text


def save_project_skill(project, slug, name, description, body, triggers=None):
    """Создать или обновить проектный SKILL.md; вызывающий агент обязан получить одобрение."""
    if not project or _has_link_component(project):
        raise ValueError("Нельзя записывать skill в пустой проект или символьную ссылку.")
    slug = str(slug or "").strip()
    text = render_project_skill(slug, name, description, body, triggers)
    root = os.path.abspath(project)
    target_dir = os.path.join(root, ".mike-ai", "skills", slug)
    target = os.path.join(target_dir, "SKILL.md")
    if os.path.commonpath([root, os.path.abspath(target)]) != root:
        raise ValueError("Путь skill выходит за пределы проекта.")
    if os.path.lexists(target) and _is_link_or_junction(target):
        raise ValueError("Файл SKILL.md не должен быть символьной ссылкой.")
    current = root
    for part in (".mike-ai", "skills", slug):
        current = os.path.join(current, part)
        if os.path.lexists(current) and _is_link_or_junction(current):
            raise ValueError("Папка skill не должна быть символьной ссылкой.")
    os.makedirs(target_dir, exist_ok=True)
    tmp = ""
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target_dir,
                                        prefix=".SKILL-", suffix=".tmp", delete=False) as f:
            tmp = f.name
            f.write(text)
        os.replace(tmp, target)
        tmp = ""
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return target
