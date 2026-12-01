"""Разбор составных голосовых команд без запуска их отдельных действий.

Модуль только делит распознанный текст на команды. Выполнение и разрешения остаются
в Mike и не переносятся в этот парсер.
"""
import difflib
import re


COMPOUND_VERBS = (r"открой|запусти|включи|выключи|зайди|перейди|найди|поищи|сверни|разверни|закрой|поставь|"
                  r"громче|тише|пауза|вставь|верни|покажи|сделай громче|сделай тише|заблокируй|напомни")
NO_SPLIT = re.compile(r"^(майк[, ]+)?(агент|научись|в коде|запиши|запомни|напомни|каждое|каждый|каждую|по будням|"
                      r"по выходным|если|дневник|добавь в базу|напиши в|отправь в|переведи|диктовка|найди в интернете|исследуй|глубокий поиск|"
                      r"найди в базе|что я)\b", re.I)

WRITE_TO_APP = re.compile(r"\b(в|во) (блокнот\w*|ворд\w*|word|документ\w*|файл\w*)\b")


def split_compound(text: str) -> list:
    """Части составной команды — только если каждая часть начинается с глагола-команды
    (иначе «найди рецепт борща и салата» не разрежется)."""
    t = text.strip()
    if NO_SPLIT.match(t.lower()) or WRITE_TO_APP.search(t.lower()):
        return [t]
    parts = re.split(rf"\s*,?\s*(?:\bи\b|\bа потом\b|\bпотом\b|\bзатем\b|\bпосле этого\b|\bа также\b)\s+(?=(?:(?:в нём|в нем|там|в браузере)(?: же)?\s+)?(?:{COMPOUND_VERBS})\b)",
                     t, flags=re.I)
    parts = [p.strip(" ,.") for p in parts if p.strip(" ,.")]
    first = re.sub(r"^(майк|mike)[, ]+", "", parts[0].lower()) if parts else ""
    if len(parts) < 2 or not re.match(rf"({COMPOUND_VERBS})\b", first):
        return [t]
    return parts


VERBS = ("открой", "запусти", "включи", "выключи", "отключи", "покажи", "закрой", "скрой", "выведи", "удали")


def canonical_verbs(t: str) -> str:
    """Первое слово команды приводим к нужному глаголу: «открою окно» -> «открой окно»."""
    parts = t.split(" ", 1)
    if len(parts) < 2 or parts[0] in VERBS:
        return t
    best = max(VERBS, key=lambda v: difflib.SequenceMatcher(None, parts[0], v).ratio())
    if difflib.SequenceMatcher(None, parts[0], best).ratio() >= 0.75:
        return best + " " + parts[1]
    return t
