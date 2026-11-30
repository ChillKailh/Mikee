"""Выбор микрофона. Windows иногда сама переключает устройство ввода по умолчанию
(например, на пустое гнездо гарнитуры) — тогда Mike «глохнет». Здесь мы находим живой микрофон."""
import re

import numpy as np
import sounddevice as sd

SILENCE = 0.0005   # громкость «цифровой тишины»: устройство не передаёт звук


def list_inputs() -> list:
    """[(индекс, имя)] устройств ввода через MME — самый совместимый интерфейс Windows."""
    out = []
    try:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and apis[d["hostapi"]]["name"] == "MME":
                name = d["name"]
                if "Переназначение" in name or "Sound Mapper" in name:
                    continue
                out.append((i, name))
    except Exception as e:
        print("микрофоны:", e)
    return out


def level(device, sec: float = 1.0) -> float:
    """Громкость фона. Первые 0,4 с не считаем: только что открытый микрофон отдаёт нули.
    Отдельный поток, а не sd.rec: sd.rec делит общий поток с sd.play и оборвал бы речь Mike."""
    try:
        with sd.InputStream(samplerate=16000, channels=1, dtype="float32", device=device) as s:
            a, _ = s.read(int(sec * 16000))
        tail = a[int(0.4 * 16000):]
        return float(np.sqrt((tail ** 2).mean()))
    except Exception:
        return -1.0


def pick(preferred: str = "auto"):
    """Индекс устройства (или None — системное по умолчанию).
    preferred: часть имени устройства или "auto" — проверить, что звук идёт, иначе найти живой."""
    inputs = list_inputs()
    if preferred and preferred != "auto":
        for i, name in inputs:
            if preferred.lower() in name.lower():
                return i
        print(f"микрофон «{preferred}» не найден — выбираю автоматически")
    # Сравниваем все микрофоны: пустое гнездо гарнитуры даёт не идеальную тишину, а слабый шум (~0.001),
    # живой микрофон — заметно больше (~0.005-0.01). Системный по умолчанию оставляем, только если он
    # не сильно тише лучшего. При запуске процессор занят моделями — до трёх попыток подольше.
    for sec in (1.0, 2.0, 3.0):
        default_lvl = level(None, sec)
        best, best_lvl = None, SILENCE
        for i, name in inputs:
            lv = level(i, sec)
            if lv > best_lvl:
                best, best_lvl = i, lv
        if best is None and default_lvl <= SILENCE:
            continue
        if max(best_lvl, default_lvl) < 0.002:
            # в тихой комнате по фону живой микрофон не отличить от пустого гнезда —
            # предпочитаем встроенный «набор микрофонов» ноутбука, если он есть
            arrays = [i for i, n in inputs if re.search(r"набор микрофонов|microphone array", n, re.I)]
            if arrays:
                return arrays[0]
        if best is None or default_lvl >= best_lvl * 0.5:
            return None  # системный микрофон по умолчанию работает нормально
        print(f"микрофон по умолчанию почти молчит ({default_lvl:.4f}) — использую «{dict(inputs)[best]}» ({best_lvl:.4f})")
        return best
    print("ни один микрофон не передаёт звук — проверьте, не выключен ли он")
    return None


def name_of(device) -> str:
    if device is None:
        try:
            return sd.query_devices(kind="input")["name"]
        except Exception:
            return "по умолчанию"
    try:
        return sd.query_devices(device)["name"]
    except Exception:
        return str(device)
