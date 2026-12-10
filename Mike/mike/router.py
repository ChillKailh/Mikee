"""Выбор локального профиля модели для запроса — без обращения к ИИ.

Приоритет:
1. Ручной режим (голосом «переключись на опус» или переключателем в окне).
2. Явная просьба в самом запросе: «подумай», «подробно» → умная; «быстро», «коротко» → быстрая.
3. Продолжение разговора («а почему?», «продолжай») — та же модель, что ответила перед этим.
4. Оценка по признакам запроса (config.ROUTE_*): сумма баллов ≥ ROUTE_DEEP_SCORE → умная,
   ≤ ROUTE_FAST_SCORE → быстрая, иначе обычная.
"""
import re

import config

NAMES = {"fast": "быстрая", "default": "обычная", "deep": "умная"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s?+\-*/=]", " ", text.lower().replace("ё", "е"))).strip()


def _has(t: str, words) -> list:
    return [w for w in words if w in t]


EFFORT_ASK = [(r"максимальн|изо всех сил|на максимум|самым тщательным", "max"),
              (r"подумай (как следует|глубоко|хорошенько)|очень тщательно|очень сложн|глубок\w* анализ", "xhigh"),
              (r"подумай|тщательно|внимательно|аккуратно|детально", "high"),
              (r"быстро|по-быстрому|на скорую руку|мелоч", "low")]
EFFORT_HARD = ["архитектур", "рефактор", "перепиши", "переписать", "спроектир", "оптимизир", "производительн",
               "безопасн", "уязвим", "многопоточ", "асинхрон", "утечк", "гонк", "миграц", "с нуля", "весь проект",
               "всю кодовую", "всего проекта", "алгоритм", "сложн", "почему не работает", "не могу понять"]
EFFORT_MID = ["баг", "ошибк", "исправ", "почини", "тест", "реализ", "добавь функц", "новую функц", "интеграц",
              "api", "база данных", "бд", "запрос"]
EFFORT_EASY = ["переименуй", "опечат", "комментари", "отформатируй", "docstring", "readme", "версию", "логирован",
               "покажи файл", "что в файле", "посмотри файл", "объясни функцию", "найди где"]
EFFORT_ORDER = ["low", "medium", "high", "xhigh"]


def route_effort(text: str) -> tuple:
    """Усилие модели для задачи в режиме «Код»: (low|medium|high|xhigh|max, причина).
    Просьба прямо в задаче главнее; максимум автоматически не выбирается — он самый затратный."""
    t = _norm(text)
    for pattern, level in EFFORT_ASK:
        m = re.search(pattern, t)
        if m:
            return level, f"вы попросили: «{m.group(0)}»"
    score, reasons = 0, []
    n = len(t.split())
    hard = [w for w in EFFORT_HARD if w in t]
    if n > 60:
        score += 2; reasons.append("большая задача")
    elif n > 25:
        score += 1; reasons.append("развёрнутая задача")
    elif n < 8 and not hard:   # коротко — не значит просто: «сделай рефакторинг» сложное и в трёх словах
        score -= 1; reasons.append("короткая задача")
    if hard:
        score += min(2 * len(hard), 4); reasons.append(f"сложное: «{hard[0]}»")
    elif any(w in t for w in EFFORT_MID):
        score += 1; reasons.append("обычная правка/отладка")
    if any(w in t for w in EFFORT_EASY):
        score -= 2; reasons.append("простое действие")
    level = "low" if score <= -1 else "medium" if score <= 1 else "high" if score <= 3 else "xhigh"
    return level, f"авто ({score:+d}): " + (", ".join(reasons[:2]) or "обычная задача")


ASSIST_EFFORT_BY_MODEL = {"fast": "low", "default": "medium", "deep": "high"}


def route_assist_effort(text: str, model_level: str, manual: str = "auto") -> tuple:
    """Усилие для обычного вопроса Mike: (low|medium|high|xhigh|max, причина).
    Ручной выбор главнее; иначе — просьба в самом вопросе («подумай как следует», «быстро»),
    иначе — по выбранной модели: быстрая → низкое, обычная → среднее, умная → высокое."""
    if manual and manual != "auto":
        return manual, "вручную"
    t = _norm(text)
    for pattern, level in EFFORT_ASK:
        m = re.search(pattern, t)
        if m:
            return level, f"вы попросили: «{m.group(0)}»"
    return ASSIST_EFFORT_BY_MODEL.get(model_level, "medium"), "по модели"


def route(text: str, text_mode: bool = False, manual=None, last_level=None):
    """Возвращает (уровень, причина): уровень — fast / default / deep."""
    if manual:
        return manual, f"ручной режим: {NAMES[manual]}"

    t = _norm(text)
    words = t.split()

    hit = _has(t, config.ROUTE_ASK_DEEP)
    if hit:
        return "deep", f"вы попросили: «{hit[0]}»"
    hit = _has(t, config.ROUTE_ASK_FAST)
    if hit:
        return "fast", f"вы попросили: «{hit[0]}»"

    if last_level and len(words) <= 6 and any(t.startswith(p) or t == p.strip() for p in config.ROUTE_FOLLOWUP):
        return last_level, "продолжение разговора"

    score, reasons = 0, []

    n = len(words)
    if n <= 6:
        score -= 2; reasons.append("короткий вопрос")
    elif n >= 35:
        score += 2; reasons.append("длинный запрос")
    elif n >= 16:
        score += 1; reasons.append("развёрнутый запрос")

    if re.search(r"\d+\s*[-+*/x×]\s*\d+", t) or _has(t, config.ROUTE_SIMPLE):
        score -= 2; reasons.append("простой бытовой вопрос")

    topic_score = 0
    for pattern, weight in config.ROUTE_COMPLEX.items():
        if pattern in t:
            topic_score += weight
            reasons.append(f"тема «{pattern}»")
    score += min(topic_score, 4)

    tasks = t.count("?") + len(re.findall(r"\b(а также|затем|потом|после этого|кроме того)\b", t))
    if tasks >= 2:
        score += 1; reasons.append("несколько задач")

    if text_mode:
        score += 1; reasons.append("ответ текстом")

    if score >= config.ROUTE_DEEP_SCORE:
        level = "deep"
    elif score <= config.ROUTE_FAST_SCORE:
        level = "fast"
    else:
        level = "default"
    reason = ", ".join(reasons[:3]) if reasons else "обычный запрос"
    return level, f"авто ({score:+d}): {reason}"


def route_with_resources(
    text: str,
    *,
    text_mode: bool = False,
    manual=None,
    last_level=None,
    vram_free_mb: int = None,
    installed_models: list = None,
    benchmark_hint: dict = None,
) -> dict:
    """Выбрать профиль (fast/default/deep), модель и безопасный контекст с учётом VRAM, наличия моделей и замеров.

    НИКОГДА не запускает автоскачивание отсутствующих моделей.
    """
    level, reason = route(text, text_mode=text_mode, manual=manual, last_level=last_level)
    chosen_model = config.OLLAMA_MODELS.get(level, config.OLLAMA_MODELS["default"])
    num_ctx = config.OLLAMA_CONTEXT_BY_LEVEL.get(level, config.OLLAMA_CONTEXT)
    warnings = []

    # 1. Защита от перегрузки VRAM (6 ГБ VRAM): мягко снижаем контекст/уровень при нехватке памяти
    if vram_free_mb is not None and int(vram_free_mb) < 2200:
        num_ctx = min(num_ctx, 4096)
        if level in ("deep", "default") and not manual:
            level = "fast"
            chosen_model = config.OLLAMA_MODELS.get("fast", chosen_model)
            reason += " · снижен до fast из-за нехватки VRAM"
        warnings.append(f"мало свободной VRAM ({vram_free_mb} МБ): контекст ограничен {num_ctx}")

    # 2. Учёт замеров производительности (если fast/default слишком медленный по замерам)
    if isinstance(benchmark_hint, dict) and benchmark_hint.get("tokens_per_sec"):
        tps = float(benchmark_hint["tokens_per_sec"])
        if tps < 6.0 and level == "deep" and not manual:
            level = "default"
            chosen_model = config.OLLAMA_MODELS.get("default", chosen_model)
            reason += f" · адаптация по замеру ({tps:.1f} tok/s)"

    # 3. Проверка фактического наличия модели в Ollama (без автоскачивания)
    available = True
    if installed_models is not None:
        inst_set = {str(m).strip() for m in installed_models if str(m).strip()}
        if chosen_model not in inst_set:
            available = False
            fallback = next((config.OLLAMA_MODELS[k] for k in ("default", "fast", "deep") if config.OLLAMA_MODELS.get(k) in inst_set), "")
            if fallback:
                warnings.append(f"модель {chosen_model} не установлена, использована {fallback}")
                chosen_model = fallback
                available = True
            else:
                warnings.append(f"модель {chosen_model} не установлена в Ollama (автоскачивание запрещено)")

    return {
        "level": level,
        "model": chosen_model,
        "num_ctx": int(num_ctx),
        "reason": reason,
        "model_available": available,
        "warnings": warnings,
    }
