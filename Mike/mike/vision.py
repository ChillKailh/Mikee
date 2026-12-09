"""Локальное компьютерное зрение Mike (UIA + установленные локальные Vision-модели Ollama без автоскачивания)."""
import threading

import computer_control
import config
import local_llm

VISION_MODES = {
    "on_demand": "По запросу",
    "task": "Во время выполнения задачи",
    "continuous": "Постоянное наблюдение (вручную)",
}

_STATE_LOCK = threading.Lock()
_CAPTURING = False
_STOP_EVENT = threading.Event()


def get_mode() -> str:
    raw = str(getattr(config, "VISION_MODE", "on_demand") or "on_demand").strip().lower()
    return raw if raw in VISION_MODES else "on_demand"


def is_capturing() -> bool:
    with _STATE_LOCK:
        return _CAPTURING


def start_capture(mode: str = "on_demand", *, manual_consent: bool = False) -> dict:
    global _CAPTURING
    if mode == "continuous" and not manual_consent:
        return {"ok": False, "error": "Постоянное наблюдение за экраном включается только вручную."}
    with _STATE_LOCK:
        _STOP_EVENT.clear()
        _CAPTURING = True
    return {"ok": True, "capturing": True, "mode": mode if mode in VISION_MODES else "on_demand"}


def stop_capture() -> dict:
    """Мгновенно остановить захват экрана."""
    global _CAPTURING
    with _STATE_LOCK:
        _STOP_EVENT.set()
        _CAPTURING = False
    return {"ok": True, "capturing": False}


def find_installed_vision_model() -> str:
    """Найти уже установленную мультимодальную модель Ollama (без скачивания новых)."""
    try:
        models = local_llm.list_models_detailed(timeout=2.0)
    except local_llm.LocalModelError:
        return ""
    configured = str(getattr(config, "OLLAMA_VISION_MODEL", "") or "")
    for m in models:
        if m["name"] == configured and m["supports_vision"]:
            return m["name"]
    for m in models:
        if m["supports_vision"]:
            return m["name"]
    return ""


def analyze_screen(prompt: str = "Опиши активное окно и элементы интерфейса.", *, image_path: str = "") -> dict:
    """Проанализировать экран: приоритет Windows UI Automation, затем уже установленная Vision-модель Ollama."""
    uia = computer_control.inspect_active_window_uia()
    if not image_path:
        return {
            "ok": True,
            "source": "uia" if uia.get("available") else "unavailable",
            "uia": uia,
            "summary": f"Активное окно: {uia.get('title')}" if uia.get("title") else "UIA недоступен без экрана Windows.",
        }

    model = find_installed_vision_model()
    if not model:
        return {
            "ok": False,
            "source": "uia",
            "uia": uia,
            "error": "Установленная локальная Vision-модель Ollama не найдена. Новые модели автоматически не скачиваются.",
        }
    answer = local_llm.vision_chat(
        prompt,
        "Ты локальная система зрения Mike. Кратко опиши состояние интерфейса и ключевые элементы.",
        image_path,
        model=model,
    )
    return {"ok": True, "source": "ollama_vision", "model": model, "uia": uia, "summary": answer}
