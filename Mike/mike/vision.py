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


def ocr_image_local(image_path: str) -> dict:
    """Извлечь текст со скриншота 100% локально (pytesseract или встроенный Windows OCR через PowerShell)."""
    import os
    import subprocess
    import sys

    path = str(image_path or "").strip()
    if not path or not os.path.isfile(path):
        return {"ok": False, "text": "", "engine": "none", "error": "Файл изображения не найден."}

    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
        txt = pytesseract.image_to_string(Image.open(path), lang="rus+eng").strip()
        if txt:
            return {"ok": True, "text": txt[:4000], "engine": "pytesseract"}
    except Exception:
        pass

    if sys.platform == "win32":
        ps_script = (
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
            "$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]; "
            "$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]; "
            "$null = [Windows.Media.Ocr.OcrEngine,Windows.Media.Ocr,ContentType=WindowsRuntime]; "
            "function Await($op, $t) { "
            "$m = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod })[0].MakeGenericMethod($t); "
            "$task = $m.Invoke($null, @($op)); $task.Wait(); return $task.Result }; "
            f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{path.replace(chr(39), chr(39)*2)}')) ([Windows.Storage.StorageFile]); "
            "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
            "$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
            "$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
            "$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
            "$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]); "
            "Write-Output $res.Text"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8.0, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            txt = (proc.stdout or "").strip()
            if proc.returncode == 0 and txt:
                return {"ok": True, "text": txt[:4000], "engine": "windows_ocr"}
        except Exception:
            pass

    return {"ok": False, "text": "", "engine": "none", "error": "Локальный OCR недоступен."}


def understand_screen(prompt: str = "", *, capture: bool = True, image_path: str = "") -> dict:
    """Понять, что открыто на экране: скриншот + UIA + установленная Vision-модель или локальный OCR."""
    shot_path = str(image_path or "").strip()
    shot_info = {}
    if capture and not shot_path:
        shot_info = capture_screenshot_file()
        if shot_info.get("ok"):
            shot_path = shot_info.get("path", "")

    uia = computer_control.inspect_active_window_uia()
    active_title = uia.get("title", "") if isinstance(uia, dict) else ""
    controls = uia.get("controls", []) if isinstance(uia, dict) else []

    if shot_path and find_installed_vision_model():
        vis_res = analyze_screen(
            prompt or "Кратко опиши, что открыто на экране, и обрати внимание на ошибки или ключевые данные.",
            image_path=shot_path,
        )
        if vis_res.get("ok"):
            vis_res["screenshot_path"] = shot_path
            return vis_res

    ocr_res = ocr_image_local(shot_path) if shot_path else {"ok": False, "text": "", "engine": "none"}
    parts = []
    if active_title:
        parts.append(f"Активное окно: {active_title}")
    if ocr_res.get("text"):
        parts.append("Текст на экране (локальный OCR):\n" + ocr_res["text"][:2500])
    elif controls:
        ctrl_names = [str(c.get("name") or "") for c in controls[:20] if isinstance(c, dict) and c.get("name")]
        if ctrl_names:
            parts.append("Элементы окна (UIA): " + "; ".join(ctrl_names))

    context_text = "\n\n".join(parts) or "Не удалось прочитать экран (нет активного окна Windows или OCR)."
    return {
        "ok": bool(parts or shot_path),
        "source": ocr_res.get("engine") if ocr_res.get("ok") else ("uia" if parts else "unavailable"),
        "screenshot_path": shot_path,
        "active_window": active_title,
        "ocr_text": ocr_res.get("text", ""),
        "uia": uia,
        "summary": context_text,
    }
