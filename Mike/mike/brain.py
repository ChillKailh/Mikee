"""Локальный мозг Mike: Ollama, веб-инструменты и подключённые MCP-серверы."""
import re

import config
import local_llm
import router


Cancelled = local_llm.LocalCancelled


class SentenceSplitter:
    """Преобразует поток токенов в готовые предложения, не разрезая блоки кода."""
    END = re.compile(r"[.!?…](?=\s)|\n")

    def __init__(self, emit, min_len: int = 25):
        self.emit, self.min_len, self.buf = emit, min_len, ""

    def feed(self, text: str):
        self.buf += text
        while True:
            if self.buf.count("```") % 2:
                return
            cut = None
            for match in self.END.finditer(self.buf):
                if match.end() >= self.min_len:
                    cut = match.end()
                    break
            if cut is None:
                return
            piece, self.buf = self.buf[:cut], self.buf[cut:]
            if piece.strip():
                self.emit(piece)

    def flush(self):
        if self.buf.strip():
            self.emit(self.buf)
        self.buf = ""


def model_name(model=None) -> str:
    """Принимает уровень fast/default/deep или точный тег Ollama."""
    if model in config.OLLAMA_MODELS:
        return config.OLLAMA_MODELS[model]
    if model in config.OLLAMA_MODELS.values():
        return model
    return config.OLLAMA_MODELS["default"]


def ollama_chat(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None,
                model=None, think=False):
    return local_llm.chat(messages, tools=tools, options=options, on_text=on_text, cancel=cancel,
                          timeout=timeout or config.OLLAMA_TIMEOUT,
                          model=model_name(model), think=think)


def local_oneshot(prompt: str, system: str, model: str = "default", tools: str = "",
                  cwd: str = None, effort: str = "", status: bool = True,
                  timeout: int = 0, foreground: bool = True) -> str:
    """Один запрос без истории; автоматически подключает нужные веб-инструменты и MCP-коннекторы."""
    if status:
        from core import ui
        ui.status("thinking")
    import mcp_connectors
    selected = model_name(model)
    level = next((key for key, value in config.OLLAMA_MODELS.items() if value == selected), "default")
    question = str(prompt or "")
    if tools and any(name in str(tools).lower() for name in ("websearch", "webfetch")):
        if not mcp_connectors.needs_web(question):
            question = "найди в интернете " + question
    messages = [{"role": "system", "content": str(system or "")},
                {"role": "user", "content": str(prompt or "")}]
    response = mcp_connectors.chat(
        messages, mcp_config=config.MCP_SERVERS, prompt=question,
        options={"temperature": 0.2 if level == "deep" else 0.4,
                 "num_ctx": config.OLLAMA_CONTEXT_BY_LEVEL.get(level, config.OLLAMA_CONTEXT),
                 "num_predict": 1600 if level == "deep" else 1000},
        timeout=timeout or config.OLLAMA_TIMEOUT,
        model=selected, think=(level == "deep"),
    )
    return str((response.get("message") or {}).get("content") or "").strip()


def local_vision(prompt: str, system: str, model: str, image_path: str, effort: str = "low",
                 status: bool = False, timeout: int = 180, foreground: bool = True) -> str:
    """Анализ изображения локальной Vision-моделью без сетевого API."""
    if status:
        from core import ui
        ui.status("thinking")
    return local_llm.vision_chat(
        prompt, system, image_path, timeout=timeout or config.OLLAMA_TIMEOUT,
        model=config.OLLAMA_VISION_MODEL,
        options={"temperature": 0.2, "num_ctx": 8192, "num_predict": 1200},
    )


# Совместимые имена для постепенного переезда старых внутренних вызовов.
claude_oneshot = local_oneshot
claude_vision = local_vision


def needs_web(text: str) -> bool:
    import mcp_connectors
    return mcp_connectors.needs_web(text)


def needs_integration(text: str) -> bool:
    return bool(re.search(config.INTEGRATION_PATTERN, str(text or "").lower()))


def pick_model(prompt: str, text_mode: bool = False) -> str:
    level, reason = router.route(prompt, text_mode=text_mode)
    return config.OLLAMA_MODELS[level]


def save_conversation():
    """Сессия локального чата хранится только в памяти процесса Mike."""
    return None
