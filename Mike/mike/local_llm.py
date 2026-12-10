"""Тонкий клиент к локальному API Ollama. Запросы уходят только на localhost."""
import base64
import json
import math
import os
import threading
import time
import urllib.error
import urllib.request

import config


class LocalModelError(RuntimeError):
    pass


class LocalCancelled(Exception):
    pass


# Serializes generation requests; the small /api/tags metadata lookup is independent.
_MODEL_GATE = threading.Lock()
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_TAGS_RESPONSE_BYTES = 1_000_000
MAX_REQUEST_TIMEOUT = 3600.0


def vision_messages(prompt, system, image_path):
    """Build a local Ollama vision request from a bounded-size image."""
    try:
        if os.path.getsize(image_path) > MAX_IMAGE_BYTES:
            raise LocalModelError(f"Изображение слишком большое (лимит {MAX_IMAGE_BYTES // (1024 * 1024)} МБ).")
        with open(image_path, "rb") as image_file:
            raw = image_file.read(MAX_IMAGE_BYTES + 1)
    except OSError as exc:
        raise LocalModelError("Не удалось прочитать изображение для Vision.") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise LocalModelError("Изображение слишком большое.")
    if not raw:
        raise LocalModelError("Файл изображения пуст.")
    image = base64.b64encode(raw).decode("ascii")
    return [
        {"role": "system", "content": str(system or "")},
        {"role": "user", "content": str(prompt or ""), "images": [image]},
    ]

_NON_VISION_MODELS = set()


def pick_fastest_installed_vision_model(*, exclude=None, timeout=2.0) -> str:
    """Выбрать самую быструю (компактную) уже установленную Vision-модель Ollama без автоскачивания."""
    excluded = {str(x).strip() for x in (exclude or ()) if x} | set(_NON_VISION_MODELS)
    try:
        models = list_models_detailed(timeout=timeout)
    except LocalModelError:
        return ""
    candidates = [
        m for m in models
        if m.get("supports_vision") and m.get("name") and m["name"] not in excluded
    ]
    if not candidates:
        return ""
    candidates.sort(key=lambda m: (
        1 if "q4km" in m["name"].lower() else 0,
        int(m.get("size_bytes") or 0) if int(m.get("size_bytes") or 0) > 0 else 10**15,
        m["name"],
    ))
    return candidates[0]["name"]


def vision_chat(prompt, system, image_path, *, options=None, timeout=None, model=None,
                auto_fallback=True, used_model_out=None):
    """Send an image and prompt to an installed local Ollama Vision model (fastest fallback, no auto-download)."""
    requested = model or getattr(config, "OLLAMA_VISION_MODEL", config.OLLAMA_MODEL)
    messages = vision_messages(prompt, system, image_path)
    tried = set()
    current = requested
    if auto_fallback and current in _NON_VISION_MODELS:
        alt = pick_fastest_installed_vision_model(exclude={current})
        if alt:
            current = alt

    last_exc = None
    for _ in range(4):
        if not current or current in tried:
            break
        tried.add(current)
        try:
            response = chat(messages, options=options, timeout=timeout, model=current)
            if isinstance(used_model_out, dict):
                used_model_out["model"] = current
            return str((response.get("message") or {}).get("content") or "").strip()
        except LocalModelError as exc:
            last_exc = exc
            error = str(exc).lower()
            is_no_vision = "image input is not supported" in error or "mmproj" in error
            is_missing = "не нашла модель" in error or "model not found" in error
            if is_no_vision:
                _NON_VISION_MODELS.add(current)
            if auto_fallback and (is_no_vision or is_missing):
                alt = pick_fastest_installed_vision_model(exclude=tried)
                if alt:
                    current = alt
                    continue
            if is_no_vision:
                raise LocalModelError(
                    f"Модель {current} установлена без поддержки изображений (Vision). Откройте Настройки → «Модели и Ollama» и выберите установленную мультимодальную модель в поле «Модель зрения»."
                ) from exc
            if is_missing:
                raise LocalModelError(
                    f"Vision-модель {current} не найдена среди установленных моделей Ollama. Выберите доступную модель в настройках."
                ) from exc
            raise
    if last_exc is not None:
        raise LocalModelError(
            f"Модель {requested} установлена без поддержки изображений (Vision). Откройте Настройки → «Модели и Ollama» и выберите установленную мультимодальную модель в поле «Модель зрения»."
        ) from last_exc
    raise LocalModelError("Не найдена установленная локальная Vision-модель Ollama.")


def _valid_tool_calls(value) -> list:
    """Проверить структуру tool_calls до передачи MCP-диспетчеру."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 64:
        raise LocalModelError("Ollama вернула некорректный список вызовов инструментов.")
    for call in value:
        if not isinstance(call, dict):
            raise LocalModelError("Ollama вернула некорректный вызов инструмента.")
        function = call.get("function")
        if not isinstance(function, dict):
            raise LocalModelError("Ollama вернула вызов инструмента без function.")
        name = function.get("name")
        arguments = function.get("arguments", {})
        if (not isinstance(name, str) or not name or len(name) > 200
                or not isinstance(arguments, (str, dict))):
            raise LocalModelError("Ollama вернула некорректное имя или аргументы инструмента.")
        if isinstance(arguments, str) and len(arguments) > 100_000:
            raise LocalModelError("Аргументы инструмента превышают допустимый размер.")
    return value


def list_models(*, timeout=3.0) -> list:
    """Return installed model tags from Ollama's bounded /api/tags response."""
    try:
        request_timeout = float(timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise LocalModelError("Некорректный тайм-аут запроса к каталогу Ollama.") from exc
    if not math.isfinite(request_timeout) or request_timeout <= 0:
        raise LocalModelError("Тайм-аут каталога Ollama должен быть положительным числом.")
    request_timeout = min(request_timeout, MAX_REQUEST_TIMEOUT)
    request = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/tags",
        headers={"Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=request_timeout) as response:
            length = response.headers.get("Content-Length")
            if length:
                try:
                    if int(length) > MAX_TAGS_RESPONSE_BYTES:
                        raise LocalModelError("Каталог моделей Ollama превышает допустимый размер.")
                except ValueError as exc:
                    raise LocalModelError("Ollama вернула некорректный Content-Length каталога моделей.") from exc
            raw = response.read(MAX_TAGS_RESPONSE_BYTES + 1)
            if len(raw) > MAX_TAGS_RESPONSE_BYTES:
                raise LocalModelError("Каталог моделей Ollama превышает допустимый размер.")
    except LocalModelError:
        raise
    except urllib.error.HTTPError as exc:
        detail = exc.read(800).decode("utf-8", "replace") if exc.fp else ""
        raise LocalModelError(f"Ollama ответила HTTP {exc.code} при чтении каталога: {detail[:300]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LocalModelError(
            f"Нет соединения с Ollama по адресу {config.OLLAMA_URL} ({reason}). Запустите Ollama и повторите."
        ) from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LocalModelError("Ollama вернула каталог моделей в неизвестном формате.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise LocalModelError("Ollama вернула каталог без корректного списка models.")
    return [
        item["name"] for item in payload["models"]
        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]
    ]



GENERATION_PROFILES = {
    "code": {"temperature": 0.1, "top_p": 0.9, "repeat_penalty": 1.08},
    "tools": {"temperature": 0.1, "top_p": 0.9, "repeat_penalty": 1.08},
    "analysis": {"temperature": 0.25, "top_p": 0.92, "repeat_penalty": 1.05},
    "chat": {"temperature": 0.65, "top_p": 0.95, "repeat_penalty": 1.05},
}


def resolve_generation_options(profile: str = None, *, has_tools: bool = False, base_options: dict = None) -> dict:
    """Собрать оптимальные параметры Ollama (temperature, top_p, repeat_penalty) под тип задачи."""
    eff = dict(base_options or {})
    prof_key = str(profile or "").strip().lower()
    if not prof_key:
        prof_key = "tools" if has_tools else "chat"
    preset = GENERATION_PROFILES.get(prof_key, GENERATION_PROFILES["chat"])
    for k, v in preset.items():
        if k not in eff:
            eff[k] = v
    return eff


def chat(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None, model=None, think=False):
    """Сериализованный запрос генерации: очередь и сеть используют общий тайм-аут."""
    raw_timeout = config.OLLAMA_TIMEOUT if timeout is None else timeout
    try:
        request_timeout = float(raw_timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise LocalModelError("Некорректный тайм-аут запроса к Ollama.") from exc
    if not math.isfinite(request_timeout) or request_timeout <= 0:
        raise LocalModelError("Тайм-аут запроса к Ollama должен быть положительным числом.")
    request_timeout = min(request_timeout, MAX_REQUEST_TIMEOUT)
    deadline = time.monotonic() + request_timeout
    while True:
        if cancel and cancel():
            raise LocalCancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LocalModelError("Истекло время ожидания локальной модели.")
        if _MODEL_GATE.acquire(timeout=min(0.1, remaining)):
            break
    try:
        if cancel and cancel():
            raise LocalCancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LocalModelError("Истекло время ожидания локальной модели.")
        return _chat_unlocked(messages, tools=tools, options=options, on_text=on_text,
                              cancel=cancel, timeout=remaining, model=model, think=think)
    finally:
        _MODEL_GATE.release()


def _chat_unlocked(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None, model=None, think=False):
    """Вызвать /api/chat с ограничением времени и размера ответа."""
    model = model or config.OLLAMA_MODEL
    raw_timeout = config.OLLAMA_TIMEOUT if timeout is None else timeout
    try:
        request_timeout = float(raw_timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise LocalModelError("Некорректный тайм-аут запроса к Ollama.") from exc
    if not math.isfinite(request_timeout) or request_timeout <= 0:
        raise LocalModelError("Тайм-аут запроса к Ollama должен быть положительным числом.")
    request_timeout = min(request_timeout, MAX_REQUEST_TIMEOUT)
    eff_options = resolve_generation_options(has_tools=bool(tools), base_options=options)
    eff_keep_alive = getattr(config, "OLLAMA_KEEP_ALIVE", "60s")
    try:
        import performance as _perf
        _lim = _perf.recommend_execution_limits()
        if "num_ctx" not in eff_options and _lim.get("context_cap"):
            eff_options["num_ctx"] = int(_lim["context_cap"])
        if _lim.get("keep_alive"):
            eff_keep_alive = _lim["keep_alive"]
    except Exception:
        pass
    effort = str(getattr(config, "EFFORT_LEVEL", "normal") or "normal").strip().lower()
    eff_think = bool(think) or (effort == "high")
    if effort == "low" and "num_ctx" in eff_options and not (options and "num_ctx" in options):
        eff_options["num_ctx"] = min(int(eff_options["num_ctx"]), 3072)
    data = {"model": model, "messages": messages, "stream": on_text is not None,
            "keep_alive": eff_keep_alive,
            "think": eff_think, "options": eff_options}
    if tools:
        data["tools"] = tools
    req = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/chat",
        data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=request_timeout) as response:
            length = response.headers.get("Content-Length")
            if length:
                try:
                    if int(length) > MAX_RESPONSE_BYTES:
                        raise LocalModelError("Ответ Ollama превышает допустимый размер.")
                except ValueError as exc:
                    raise LocalModelError("Ollama вернула некорректный Content-Length.") from exc
            if on_text is None:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise LocalModelError("Ответ Ollama превышает допустимый размер.")
                result = json.loads(raw.decode("utf-8"))
                if not isinstance(result, dict):
                    raise LocalModelError("Ollama вернула ответ не в формате JSON-объекта.")
                if result.get("error"):
                    raise LocalModelError(str(result["error"]))
                message = result.get("message")
                if not isinstance(message, dict):
                    raise LocalModelError("Ollama вернула ответ без корректного объекта message.")
                content = message.get("content", "")
                if content is not None and not isinstance(content, str):
                    raise LocalModelError("Ollama вернула содержимое message в неверном формате.")
                message = dict(message)
                message["content"] = content or ""
                if "tool_calls" in message:
                    message["tool_calls"] = _valid_tool_calls(message["tool_calls"])
                result["message"] = message
                return result
            content, tool_calls, final = [], [], {}
            received_bytes = 0
            for raw in response:
                received_bytes += len(raw)
                if received_bytes > MAX_RESPONSE_BYTES:
                    raise LocalModelError("Потоковый ответ Ollama превышает допустимый размер.")
                if cancel and cancel():
                    raise LocalCancelled()
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise LocalModelError("Ollama прислала некорректный фрагмент потокового ответа.") from exc
                if not isinstance(chunk, dict):
                    raise LocalModelError("Ollama прислала фрагмент не в формате JSON-объекта.")
                if chunk.get("error"):
                    raise LocalModelError(str(chunk["error"]))
                message = chunk.get("message") or {}
                if not isinstance(message, dict):
                    raise LocalModelError("Ollama прислала некорректное поле message.")
                piece = message.get("content") or ""
                if not isinstance(piece, str):
                    raise LocalModelError("Ollama прислала текст ответа в неверном формате.")
                if piece:
                    content.append(piece)
                    on_text(piece)
                if message.get("tool_calls"):
                    tool_calls = _valid_tool_calls(message["tool_calls"])
                if chunk.get("done"):
                    final = chunk
            if cancel and cancel():
                raise LocalCancelled()
            final_message = final.get("message") or {}
            if not isinstance(final_message, dict):
                raise LocalModelError("Ollama завершила запрос некорректным сообщением.")
            message = dict(final_message)
            message["role"] = "assistant"
            message["content"] = "".join(content)
            if tool_calls:
                message["tool_calls"] = tool_calls
            final["message"] = message
            return final
    except LocalCancelled:
        raise
    except LocalModelError:
        raise
    except urllib.error.HTTPError as exc:
        detail = exc.read(800).decode("utf-8", "replace") if exc.fp else ""
        if exc.code == 404:
            raise LocalModelError(f"Ollama не нашла модель {model}. Проверьте, что она установлена.") from exc
        raise LocalModelError(f"Ollama ответила HTTP {exc.code}: {detail[:300]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LocalModelError(
            f"Нет соединения с Ollama по адресу {config.OLLAMA_URL} ({reason}). Запустите Ollama и повторите."
        ) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LocalModelError("Ollama вернула ответ в неизвестном формате.") from exc


def list_models_detailed(*, timeout=3.0) -> list:
    """Вернуть подробный список установленных моделей Ollama (без загрузки новых моделей)."""
    request = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/tags",
        headers={"Accept": "application/json"},
    )
    request_timeout = min(max(0.5, float(timeout)), MAX_REQUEST_TIMEOUT)
    try:
        with urllib.request.urlopen(request, timeout=request_timeout) as response:
            raw = response.read(MAX_TAGS_RESPONSE_BYTES + 1)
            if len(raw) > MAX_TAGS_RESPONSE_BYTES:
                raise LocalModelError("Каталог моделей Ollama превышает допустимый размер.")
    except LocalModelError:
        raise
    except urllib.error.HTTPError as exc:
        raise LocalModelError(f"Ollama ответила HTTP {exc.code} при чтении списка моделей.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LocalModelError(
            f"Нет соединения с Ollama по адресу {config.OLLAMA_URL} ({reason}). Запустите Ollama и повторите."
        ) from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LocalModelError("Ollama вернула каталог моделей в неизвестном формате.") from exc
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise LocalModelError("Ollama вернула каталог без корректного списка models.")
    result = []
    for item in models:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            continue
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        families = details.get("families") if isinstance(details.get("families"), list) else []
        name_low = item["name"].lower()
        supports_vision = any(
            tok in name_low or any(tok in str(f).lower() for f in families)
            for tok in ("vl", "vision", "llava", "minicpm-v", "moondream", "qwen3.5", "qwen2.5vl")
        )
        result.append({
            "name": item["name"],
            "size_bytes": int(item.get("size") or 0),
            "family": str(details.get("family") or ""),
            "parameter_size": str(details.get("parameter_size") or ""),
            "quantization": str(details.get("quantization_level") or ""),
            "supports_vision": supports_vision,
            "modified_at": str(item.get("modified_at") or ""),
        })
    return result


def check_ollama_status(*, timeout=2.0) -> dict:
    """Проверить доступность локального сервера Ollama и уже установленные модели."""
    try:
        models = list_models_detailed(timeout=timeout)
        return {
            "available": True,
            "reachable": True,
            "url": config.OLLAMA_URL,
            "models": models,
            "model_names": [m["name"] for m in models],
            "error": "",
            "install_url": "https://ollama.com/download",
            "auto_download": False,
        }
    except LocalModelError as exc:
        return {
            "available": False,
            "reachable": False,
            "url": config.OLLAMA_URL,
            "models": [],
            "model_names": [],
            "error": str(exc),
            "install_url": "https://ollama.com/download",
            "auto_download": False,
        }


def resolve_model(mode="default", *, chat_model=None, project_models=None, global_models=None) -> str:
    """Выбрать модель по строгой иерархии: чат (ручной) -> проект -> глобальный режим."""
    if isinstance(chat_model, str) and chat_model.strip():
        return chat_model.strip()
    norm_mode = mode if mode in ("fast", "default", "deep") else "default"
    if isinstance(project_models, dict):
        proj = project_models.get(norm_mode)
        if isinstance(proj, str) and proj.strip():
            return proj.strip()
    if isinstance(global_models, dict):
        glob = global_models.get(norm_mode)
        if isinstance(glob, str) and glob.strip():
            return glob.strip()
    configured = getattr(config, "OLLAMA_MODELS", {})
    if isinstance(configured, dict) and configured.get(norm_mode):
        return str(configured[norm_mode])
    return str(getattr(config, "OLLAMA_MODEL", ""))


def unload_model(model: str = None, *, timeout: float = 5.0) -> dict:
    """Немедленно выгрузить локальную модель из VRAM (keep_alive=0), не удаляя её с диска."""
    target = str(model or resolve_model("default") or config.OLLAMA_MODEL or "").strip()
    if not target:
        return {"ok": False, "error": "Не указана модель для выгрузки."}
    payload = {"model": target, "messages": [], "keep_alive": 0}
    req = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=max(1.0, float(timeout))) as resp:
            resp.read(4096)
        return {"ok": True, "model": target, "unloaded": True}
    except Exception as exc:
        return {"ok": False, "model": target, "error": f"{type(exc).__name__}: {exc}"}


def get_effort_level() -> str:
    raw = str(getattr(config, "EFFORT_LEVEL", "normal") or "normal").strip().lower()
    return raw if raw in ("low", "normal", "high") else "normal"


def set_effort_level(level: str) -> dict:
    """Переключить уровень рассуждений (/effort low|normal|high)."""
    lvl = str(level or "").strip().lower()
    if lvl not in ("low", "normal", "high"):
        return {"ok": False, "error": f"Неизвестный уровень effort: {level}. Используйте low, normal или high."}
    config.EFFORT_LEVEL = lvl
    return {
        "ok": True,
        "effort": lvl,
        "think_enabled": lvl == "high",
        "message": f"Уровень рассуждений: {lvl}" + (" (включён режим think=True)" if lvl == "high" else ""),
    }
