"""Тонкий клиент к локальному API Ollama. Запросы уходят только на localhost."""
import base64
import json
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


_MODEL_GATE = threading.Lock()
MAX_IMAGE_BYTES = 15 * 1024 * 1024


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

def vision_chat(prompt, system, image_path, *, options=None, timeout=None, model=None):
    """Send an image and prompt to the configured local Ollama model."""
    model = model or getattr(config, "OLLAMA_VISION_MODEL", config.OLLAMA_MODEL)
    try:
        response = chat(vision_messages(prompt, system, image_path), options=options,
                        timeout=timeout, model=model)
    except LocalModelError as exc:
        error = str(exc).lower()
        if "image input is not supported" in error or "mmproj" in error:
            raise LocalModelError(
                f"Модель {model} установлена без Vision-компонента. Для экрана нужна мультимодальная сборка; "
                f"установите её командой: ollama pull {model}"
            ) from exc
        if "не нашла модель" in error or "model not found" in error:
            raise LocalModelError(
                f"Vision-модель {model} пока не установлена. Загрузите её командой: ollama pull {model}"
            ) from exc
        raise
    return str((response.get("message") or {}).get("content") or "").strip()


def chat(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None, model=None, think=False):
    """Единственный активный локальный запрос: очередь защищает VRAM и память Ollama."""
    deadline = time.monotonic() + max(float(timeout or config.OLLAMA_TIMEOUT), 0.1)
    while True:
        if cancel and cancel():
            raise LocalCancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LocalModelError("Локальная модель занята другим запросом. Попробуйте ещё раз.")
        if _MODEL_GATE.acquire(timeout=min(0.1, remaining)):
            break
    try:
        return _chat_unlocked(messages, tools=tools, options=options, on_text=on_text,
                              cancel=cancel, timeout=timeout, model=model, think=think)
    finally:
        _MODEL_GATE.release()


def _chat_unlocked(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None, model=None, think=False):
    """Вызвать /api/chat; потоковый текст передаётся в on_text, tool calls возвращаются целиком."""
    model = model or config.OLLAMA_MODEL
    data = {"model": model, "messages": messages, "stream": on_text is not None, "keep_alive": getattr(config, "OLLAMA_KEEP_ALIVE", "5m"),
            "think": bool(think), "options": options or {}}
    if tools:
        data["tools"] = tools
    req = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/chat",
        data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout or config.OLLAMA_TIMEOUT) as response:
            if on_text is None:
                result = json.loads(response.read().decode("utf-8"))
                if result.get("error"):
                    raise LocalModelError(str(result["error"]))
                return result
            content, tool_calls, final = [], [], {}
            for raw in response:
                if cancel and cancel():
                    raise LocalCancelled()
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if chunk.get("error"):
                    raise LocalModelError(str(chunk["error"]))
                message = chunk.get("message") or {}
                piece = message.get("content") or ""
                if piece:
                    content.append(piece)
                    on_text(piece)
                if message.get("tool_calls"):
                    tool_calls = message["tool_calls"]
                if chunk.get("done"):
                    final = chunk
            if cancel and cancel():
                raise LocalCancelled()
            message = dict(final.get("message") or {})
            message["role"] = "assistant"
            message["content"] = "".join(content)
            if tool_calls:
                message["tool_calls"] = tool_calls
            final["message"] = message
            return final
    except LocalCancelled:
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
    except json.JSONDecodeError as exc:
        raise LocalModelError("Ollama вернула ответ в неизвестном формате.") from exc
