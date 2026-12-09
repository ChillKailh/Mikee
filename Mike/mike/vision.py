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


def _prune_old_screenshots(folder: str, max_age_days: int = 3) -> int:
    """Удалить старые временные скриншоты старше max_age_days дней."""
    import os, time
    removed = 0
    if not os.path.isdir(folder):
        return 0
    cutoff = time.time() - max(1, int(max_age_days)) * 86400
    for name in os.listdir(folder):
        if not name.lower().endswith(".png"):
            continue
        full = os.path.join(folder, name)
        try:
            if os.path.isfile(full) and os.path.getmtime(full) < cutoff:
                os.remove(full)
                removed += 1
        except OSError:
            pass
    return removed


def capture_screenshot_file(region=None, out_dir: str = "") -> dict:
    """Сделать локальный скриншот экрана (или области (x1, y1, x2, y2)) и сохранить PNG."""
    import datetime, os
    base_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "screenshots")
    os.makedirs(base_dir, exist_ok=True)
    _prune_old_screenshots(base_dir, max_age_days=3)

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(base_dir, f"screen_{stamp}.png")
    bbox = None
    if isinstance(region, (list, tuple)) and len(region) == 4:
        try:
            x1, y1, x2, y2 = [int(v) for v in region]
            if x2 > x1 and y2 > y1:
                bbox = (x1, y1, x2, y2)
        except (TypeError, ValueError):
            bbox = None

    err = ""
    try:
        from PIL import ImageGrab  # type: ignore
        img = ImageGrab.grab(bbox=bbox)
        img.save(out_path, "PNG")
        uia = computer_control.inspect_active_window_uia()
        return {
            "ok": True,
            "path": out_path,
            "name": os.path.basename(out_path),
            "width": img.width,
            "height": img.height,
            "active_window": uia.get("title", "") if isinstance(uia, dict) else "",
        }
    except Exception as exc:
        err = str(exc)

    try:
        import mss  # type: ignore
        import mss.tools  # type: ignore
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            if bbox:
                mon = {"left": bbox[0], "top": bbox[1], "width": bbox[2] - bbox[0], "height": bbox[3] - bbox[1]}
            shot = sct.grab(mon)
            mss.tools.to_png(shot.rgb, shot.size, output=out_path)
        uia = computer_control.inspect_active_window_uia()
        return {
            "ok": True,
            "path": out_path,
            "name": os.path.basename(out_path),
            "width": shot.size[0],
            "height": shot.size[1],
            "active_window": uia.get("title", "") if isinstance(uia, dict) else "",
        }
    except Exception as exc2:
        err = f"{err}; {exc2}" if err else str(exc2)

    return {"ok": False, "error": f"Не удалось сделать скриншот экрана: {err}"}
