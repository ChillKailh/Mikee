"""Автоматизация установленного Google Chrome через CDP (без встроенного браузера и без обхода CAPTCHA)."""
import base64
import hashlib
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import config
import web_tools

DEFAULT_CDP_PORT = 9222
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

CHROME_CANDIDATES_WIN = [
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), r"Google\Chrome\Application\chrome.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
]


def find_chrome_executable() -> str:
    """Найти установленный Google Chrome в системе."""
    if sys.platform == "win32":
        for path in CHROME_CANDIDATES_WIN:
            if path and os.path.isfile(path):
                return path
    for name in ("google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def _validate_target_url(url: str) -> tuple[bool, str]:
    """Проверить сетевой флаг, политику EgressManager и безопасность публичного URL."""
    target = str(url or "about:blank").strip()
    if target == "about:blank":
        return True, target
    if not getattr(config, "NETWORK_ENABLED", True) and target.startswith(("http://", "https://")):
        return False, "Сетевой доступ отключён для текущей сессии."
    try:
        import egress_manager
        eg = egress_manager.EGRESS.evaluate(
            target,
            category="public_search",
            data_class=egress_manager.DATA_PUBLIC,
        )
        if not eg.allowed:
            return False, f"Заблокировано EgressManager: {eg.reason}"
    except Exception as exc:
        return False, f"Ошибка проверки EgressManager: {exc}"
    try:
        web_tools.validate_public_url(target)
    except Exception as exc:
        return False, f"Небезопасный URL: {exc}"
    return True, target


def build_launch_command(
    url: str = "about:blank",
    *,
    profile_dir: str = "",
    use_existing_session: bool = False,
    explicit_consent: bool = False,
    remote_debugging_port: int = 0,
) -> dict:
    """Подготовить безопасную команду запуска установленного Chrome."""
    ok_url, target_or_err = _validate_target_url(url)
    if not ok_url:
        return {"ok": False, "error": target_or_err}
    if use_existing_session and not explicit_consent:
        return {
            "ok": False,
            "error": "Доступ к существующей авторизованной сессии Chrome требует явного разрешения пользователя.",
        }

    chrome_bin = find_chrome_executable()
    if not chrome_bin:
        return {"ok": False, "error": "Установленный Google Chrome не найден в системе."}

    cmd = [chrome_bin, "--no-first-run", "--no-default-browser-check"]
    if not use_existing_session:
        iso_dir = profile_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "chrome_profile")
        cmd.append(f"--user-data-dir={iso_dir}")
    if remote_debugging_port:
        port = int(remote_debugging_port)
        if not (1024 <= port <= 65535):
            return {"ok": False, "error": f"Недопустимый порт CDP: {port}"}
        cmd.append(f"--remote-debugging-port={port}")
        cmd.append("--remote-debugging-address=127.0.0.1")
    cmd.append(target_or_err)
    return {
        "ok": True,
        "command": cmd,
        "isolated": not use_existing_session,
        "executable": chrome_bin,
        "port": int(remote_debugging_port or 0),
    }


def open_url_in_chrome(
    url: str,
    *,
    use_existing_session: bool = False,
    explicit_consent: bool = False,
    remote_debugging_port: int = 0,
) -> dict:
    """Открыть URL в установленном Google Chrome (изолированно по умолчанию)."""
    plan = build_launch_command(
        url,
        use_existing_session=use_existing_session,
        explicit_consent=explicit_consent,
        remote_debugging_port=remote_debugging_port,
    )
    if not plan["ok"]:
        return plan
    try:
        subprocess.Popen(plan["command"])
        return {"ok": True, "url": url, "isolated": plan["isolated"], "port": plan["port"]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Chrome DevTools Protocol (CDP): строго локальный 127.0.0.1
# ---------------------------------------------------------------------------

def _cdp_http_request(path: str, *, port: int = DEFAULT_CDP_PORT, method: str = "GET", timeout: float = 3.0) -> tuple[bool, object]:
    """Выполнить локальный HTTP-запрос к CDP-интерфейсу Chrome."""
    port = int(port)
    if not (1024 <= port <= 65535):
        return False, f"Недопустимый порт CDP: {port}"
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return True, json.loads(raw)
            except Exception:
                return True, raw
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def cdp_is_running(port: int = DEFAULT_CDP_PORT, timeout: float = 1.5) -> bool:
    """Проверить, отвечает ли локальный Chrome CDP на 127.0.0.1:<port>."""
    ok, data = _cdp_http_request("/json/version", port=port, timeout=timeout)
    return bool(ok and isinstance(data, dict) and data.get("Browser"))


def launch_chrome_with_cdp(
    url: str = "about:blank",
    *,
    port: int = DEFAULT_CDP_PORT,
    profile_dir: str = "",
    use_existing_session: bool = False,
    explicit_consent: bool = False,
    wait_ready: bool = True,
    timeout: float = 6.0,
) -> dict:
    """Запустить Google Chrome с локальным CDP-портом (изолированный профиль по умолчанию)."""
    if cdp_is_running(port=port, timeout=1.0):
        return {"ok": True, "already_running": True, "port": int(port), "isolated": not use_existing_session}
    plan = build_launch_command(
        url,
        profile_dir=profile_dir,
        use_existing_session=use_existing_session,
        explicit_consent=explicit_consent,
        remote_debugging_port=port,
    )
    if not plan["ok"]:
        return plan
    try:
        subprocess.Popen(plan["command"])
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    if wait_ready:
        deadline = time.monotonic() + max(0.5, float(timeout))
        while time.monotonic() < deadline:
            if cdp_is_running(port=port, timeout=0.6):
                return {"ok": True, "already_running": False, "port": int(port), "isolated": plan["isolated"]}
            time.sleep(0.25)
        return {
            "ok": False,
            "error": f"Chrome запущен, но CDP на 127.0.0.1:{port} не ответил за {timeout:.1f} с.",
            "port": int(port),
        }
    return {"ok": True, "already_running": False, "port": int(port), "isolated": plan["isolated"]}


def list_tabs(port: int = DEFAULT_CDP_PORT, timeout: float = 3.0) -> dict:
    """Получить список открытых вкладок (page) через CDP."""
    ok, data = _cdp_http_request("/json/list", port=port, timeout=timeout)
    if not ok:
        return {"ok": False, "error": f"CDP недоступен: {data}", "tabs": []}
    if not isinstance(data, list):
        return {"ok": False, "error": "Некорректный ответ CDP /json/list", "tabs": []}
    tabs = []
    for item in data:
        if not isinstance(item, dict) or item.get("type") != "page":
            continue
        tabs.append({
            "id": str(item.get("id", "")),
            "title": str(item.get("title", "")),
            "url": str(item.get("url", "")),
            "ws_url": str(item.get("webSocketDebuggerUrl", "")),
        })
    return {"ok": True, "tabs": tabs, "port": int(port)}


def new_tab(url: str = "about:blank", *, port: int = DEFAULT_CDP_PORT, timeout: float = 3.0) -> dict:
    """Открыть новую вкладку в запущенном Chrome через CDP."""
    ok_url, target_or_err = _validate_target_url(url)
    if not ok_url:
        return {"ok": False, "error": target_or_err}
    encoded = urllib.parse.quote(target_or_err, safe="")
    # Chrome 111+ предпочитает PUT /json/new?url, более старые принимают GET.
    ok, data = _cdp_http_request(f"/json/new?{encoded}", port=port, method="PUT", timeout=timeout)
    if not ok:
        ok, data = _cdp_http_request(f"/json/new?{encoded}", port=port, method="GET", timeout=timeout)
    if not ok or not isinstance(data, dict):
        return {"ok": False, "error": f"Не удалось создать вкладку: {data}"}
    return {
        "ok": True,
        "tab": {
            "id": str(data.get("id", "")),
            "title": str(data.get("title", "")),
            "url": str(data.get("url", target_or_err)),
            "ws_url": str(data.get("webSocketDebuggerUrl", "")),
        },
    }


def activate_tab(tab_id: str, *, port: int = DEFAULT_CDP_PORT, timeout: float = 3.0) -> dict:
    """Активировать (переключиться на) вкладку по ID."""
    tid = urllib.parse.quote(str(tab_id or "").strip(), safe="")
    if not tid:
        return {"ok": False, "error": "Не указан ID вкладки."}
    ok, data = _cdp_http_request(f"/json/activate/{tid}", port=port, timeout=timeout)
    if not ok:
        return {"ok": False, "error": f"Не удалось переключить вкладку: {data}"}
    return {"ok": True, "tab_id": tid, "response": str(data)}


def close_tab(tab_id: str, *, port: int = DEFAULT_CDP_PORT, timeout: float = 3.0) -> dict:
    """Закрыть вкладку по ID."""
    tid = urllib.parse.quote(str(tab_id or "").strip(), safe="")
    if not tid:
        return {"ok": False, "error": "Не указан ID вкладки."}
    ok, data = _cdp_http_request(f"/json/close/{tid}", port=port, timeout=timeout)
    if not ok:
        return {"ok": False, "error": f"Не удалось закрыть вкладку: {data}"}
    return {"ok": True, "tab_id": tid, "response": str(data)}


# ---------------------------------------------------------------------------
# Pure-Python RFC 6455 WebSocket клиент для локального CDP
# ---------------------------------------------------------------------------

def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Соединение WebSocket закрыто до получения данных.")
        buf.extend(chunk)
    return bytes(buf)


def _ws_send_frame(sock: socket.socket, payload: bytes, opcode: int = 0x1) -> None:
    """Отправить клиентский маскированный WebSocket-фрейм (RFC 6455)."""
    mask_key = secrets.token_bytes(4)
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + mask_key + masked)


def _ws_recv_message(sock: socket.socket) -> str:
    """Прочитать полное текстовое WebSocket-сообщение (с поддержкой фрагментации и ping/pong)."""
    fragments = bytearray()
    while True:
        hdr = _recv_exact(sock, 2)
        fin = (hdr[0] & 0x80) != 0
        opcode = hdr[0] & 0x0F
        masked = (hdr[1] & 0x80) != 0
        length = hdr[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        mask_key = _recv_exact(sock, 4) if masked else b""
        data = _recv_exact(sock, length) if length else b""
        if masked:
            data = bytes(b ^ mask_key[i % 4] for i, b in enumerate(data))
        if opcode == 0x8:  # Close
            raise ConnectionError("WebSocket закрыт удалённой стороной.")
        if opcode == 0x9:  # Ping -> Pong
            _ws_send_frame(sock, data, opcode=0xA)
            continue
        if opcode == 0xA:  # Pong
            continue
        fragments.extend(data)
        if fin:
            return fragments.decode("utf-8", errors="replace")


def _cdp_send_command(ws_url: str, method: str, params: dict | None = None, *, timeout: float = 8.0) -> dict:
    """Отправить одну CDP-команду по локальному WebSocket (только 127.0.0.1 / localhost)."""
    parsed = urllib.parse.urlparse(str(ws_url or ""))
    if parsed.scheme != "ws" or parsed.hostname not in ("127.0.0.1", "localhost"):
        return {"ok": False, "error": "CDP WebSocket разрешён только для 127.0.0.1 / localhost."}
    host = parsed.hostname
    port = parsed.port or DEFAULT_CDP_PORT
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
    expected_accept = base64.b64encode(
        hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
    ).decode("ascii")

    req_lines = [
        f"GET {path} HTTP/1.1",
        f"Host: {host}:{port}",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {ws_key}",
        "Sec-WebSocket-Version: 13",
        "",
        "",
    ]
    cmd_id = 1
    body = json.dumps({"id": cmd_id, "method": method, "params": params or {}}, ensure_ascii=False).encode("utf-8")

    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall("\r\n".join(req_lines).encode("ascii"))
            # Читаем HTTP-заголовки ответа до \r\n\r\n
            resp_buf = bytearray()
            while b"\r\n\r\n" not in resp_buf:
                chunk = sock.recv(4096)
                if not chunk:
                    return {"ok": False, "error": "Незавершённый handshake WebSocket."}
                resp_buf.extend(chunk)
                if len(resp_buf) > 65536:
                    return {"ok": False, "error": "Слишком большой заголовок ответа WebSocket."}
            head_raw = bytes(resp_buf).split(b"\r\n\r\n", 1)[0].decode("latin1", errors="replace")
            if "101" not in head_raw.splitlines()[0]:
                return {"ok": False, "error": f"Ошибка handshake WebSocket: {head_raw.splitlines()[0]}"}
            if expected_accept not in head_raw:
                return {"ok": False, "error": "Неверный Sec-WebSocket-Accept в ответе CDP."}

            _ws_send_frame(sock, body, opcode=0x1)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                msg_text = _ws_recv_message(sock)
                try:
                    msg = json.loads(msg_text)
                except Exception:
                    continue
                if msg.get("id") == cmd_id:
                    if "error" in msg:
                        err = msg["error"]
                        return {"ok": False, "error": err.get("message", str(err)) if isinstance(err, dict) else str(err)}
                    return {"ok": True, "result": msg.get("result", {})}
            return {"ok": False, "error": f"Таймаут ожидания ответа CDP на {method}."}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _resolve_tab_ws_url(tab_id: str, port: int = DEFAULT_CDP_PORT) -> tuple[bool, str]:
    tabs_res = list_tabs(port=port)
    if not tabs_res["ok"]:
        return False, tabs_res.get("error", "CDP недоступен.")
    target = str(tab_id or "").strip()
    if not target:
        if tabs_res["tabs"]:
            ws = tabs_res["tabs"][0].get("ws_url", "")
            return (True, ws) if ws else (False, "У активной вкладки нет WebSocket URL.")
        return False, "Нет открытых вкладок Chrome."
    for tab in tabs_res["tabs"]:
        if tab["id"] == target:
            ws = tab.get("ws_url", "")
            return (True, ws) if ws else (False, "У вкладки нет WebSocket URL.")
    return False, f"Вкладка не найдена: {target}"


def navigate_tab(tab_id: str, url: str, *, port: int = DEFAULT_CDP_PORT, timeout: float = 10.0) -> dict:
    """Перейти по безопасному URL в указанной вкладке через CDP Page.navigate."""
    ok_url, target_or_err = _validate_target_url(url)
    if not ok_url:
        return {"ok": False, "error": target_or_err}
    ok_ws, ws_or_err = _resolve_tab_ws_url(tab_id, port=port)
    if not ok_ws:
        return {"ok": False, "error": ws_or_err}
    res = _cdp_send_command(ws_or_err, "Page.navigate", {"url": target_or_err}, timeout=timeout)
    if not res["ok"]:
        return res
    return {"ok": True, "url": target_or_err, "frame_id": (res.get("result") or {}).get("frameId", "")}


def extract_page_text(tab_id: str = "", *, port: int = DEFAULT_CDP_PORT, max_chars: int = 16000, timeout: float = 10.0) -> dict:
    """Извлечь заголовок, URL, текст страницы и проверить наличие CAPTCHA (без обхода)."""
    ok_ws, ws_or_err = _resolve_tab_ws_url(tab_id, port=port)
    if not ok_ws:
        return {"ok": False, "error": ws_or_err}
    limit = max(200, min(int(max_chars), 100000))
    expr = (
        "(() => {"
        "const text = (document.body ? document.body.innerText : '') || '';"
        "const html = (document.documentElement ? document.documentElement.innerHTML : '').toLowerCase();"
        "const captcha = /g-recaptcha|h-captcha|cf-turnstile|captcha-container|id=\"captcha\"/i.test(html)"
        " || !!document.querySelector('iframe[src*=\"recaptcha\"],iframe[src*=\"hcaptcha\"],iframe[src*=\"turnstile\"]');"
        f"return JSON.stringify({{title: document.title || '', url: location.href || '', text: text.slice(0, {limit}), captcha_detected: captcha}});"
        "})()"
    )
    res = _cdp_send_command(
        ws_or_err,
        "Runtime.evaluate",
        {"expression": expr, "returnByValue": True},
        timeout=timeout,
    )
    if not res["ok"]:
        return res
    val = ((res.get("result") or {}).get("result") or {}).get("value", "")
    try:
        parsed = json.loads(val) if isinstance(val, str) else {}
    except Exception:
        parsed = {"title": "", "url": "", "text": str(val), "captcha_detected": False}
    raw_text = str(parsed.get("text", ""))
    if hasattr(web_tools, "sanitize_untrusted_web_text"):
        raw_text = web_tools.sanitize_untrusted_web_text(raw_text)
    out = {
        "ok": True,
        "title": str(parsed.get("title", "")),
        "url": str(parsed.get("url", "")),
        "text": raw_text,
        "captcha_detected": bool(parsed.get("captcha_detected", False)),
    }
    if out["captcha_detected"]:
        out["handoff_recommended"] = True
        out["notice"] = "Обнаружена CAPTCHA. Mike не обходит CAPTCHA — передайте управление пользователю."
    return out


def fill_form_field(
    tab_id: str,
    selector: str,
    value: str,
    *,
    port: int = DEFAULT_CDP_PORT,
    submit: bool = False,
    explicit_consent: bool = False,
    timeout: float = 10.0,
) -> dict:
    """Заполнить поле формы по CSS-селектору (требует явного согласия пользователя)."""
    if not explicit_consent:
        return {"ok": False, "error": "Заполнение полей формы в браузере требует явного разрешения пользователя."}
    sel = str(selector or "").strip()
    if not sel:
        return {"ok": False, "error": "Не указан CSS-селектор поля."}
    import re as _re
    import egress_manager as _eg
    if _re.search(r"(password|passwd|passcode|cvv|cvc|otp|2fa|pin|token|secret|card)", sel, _re.I):
        return {
            "ok": False,
            "handoff_recommended": True,
            "error": "Ввод в поля паролей, кодов 2FA и платёжных данных заблокирован. Передайте управление пользователю.",
        }
    if _eg.contains_secret_pattern(str(value or "")):
        return {
            "ok": False,
            "handoff_recommended": True,
            "error": "Обнаружен секрет/токен в значении поля формы. Автоматический ввод запрещён.",
        }
    ok_ws, ws_or_err = _resolve_tab_ws_url(tab_id, port=port)
    if not ok_ws:
        return {"ok": False, "error": ws_or_err}
    expr = (
        f"((sel, val, doSubmit) => {{"
        "const el = document.querySelector(sel);"
        "if (!el) return JSON.stringify({ok: false, error: 'Элемент не найден: ' + sel});"
        "el.focus();"
        "const proto = Object.getPrototypeOf(el);"
        "const desc = proto && Object.getOwnPropertyDescriptor(proto, 'value');"
        "if (desc && desc.set) desc.set.call(el, val); else el.value = val;"
        "el.dispatchEvent(new Event('input', {bubbles: true}));"
        "el.dispatchEvent(new Event('change', {bubbles: true}));"
        "if (doSubmit && el.form) { if (el.form.requestSubmit) el.form.requestSubmit(); else el.form.submit(); }"
        "return JSON.stringify({ok: true, tag: el.tagName, submitted: !!(doSubmit && el.form)});"
        f"}})({json.dumps(sel)}, {json.dumps(str(value or ''))}, {json.dumps(bool(submit))})"
    )
    res = _cdp_send_command(
        ws_or_err,
        "Runtime.evaluate",
        {"expression": expr, "returnByValue": True},
        timeout=timeout,
    )
    if not res["ok"]:
        return res
    val = ((res.get("result") or {}).get("result") or {}).get("value", "")
    try:
        parsed = json.loads(val) if isinstance(val, str) else {}
    except Exception:
        return {"ok": False, "error": f"Неожиданный ответ CDP: {val}"}
    return parsed if isinstance(parsed, dict) else {"ok": False, "error": "Некорректный результат заполнения."}


def click_element(
    tab_id: str,
    selector: str,
    *,
    port: int = DEFAULT_CDP_PORT,
    explicit_consent: bool = False,
    timeout: float = 10.0,
) -> dict:
    """Нажать на элемент страницы по CSS-селектору (требует явного согласия пользователя)."""
    if not explicit_consent:
        return {"ok": False, "error": "Клик по элементам в браузере требует явного разрешения пользователя."}
    sel = str(selector or "").strip()
    if not sel:
        return {"ok": False, "error": "Не указан CSS-селектор элемента."}
    ok_ws, ws_or_err = _resolve_tab_ws_url(tab_id, port=port)
    if not ok_ws:
        return {"ok": False, "error": ws_or_err}
    expr = (
        f"((sel) => {{"
        "const el = document.querySelector(sel);"
        "if (!el) return JSON.stringify({ok: false, error: 'Элемент не найден: ' + sel});"
        "el.click();"
        "return JSON.stringify({ok: true, tag: el.tagName});"
        f"}})({json.dumps(sel)})"
    )
    res = _cdp_send_command(
        ws_or_err,
        "Runtime.evaluate",
        {"expression": expr, "returnByValue": True},
        timeout=timeout,
    )
    if not res["ok"]:
        return res
    val = ((res.get("result") or {}).get("result") or {}).get("value", "")
    try:
        parsed = json.loads(val) if isinstance(val, str) else {}
    except Exception:
        return {"ok": False, "error": f"Неожиданный ответ CDP: {val}"}
    return parsed if isinstance(parsed, dict) else {"ok": False, "error": "Некорректный результат клика."}


def background_browser_search(
    query: str,
    *,
    port: int = DEFAULT_CDP_PORT,
    explicit_consent: bool = False,
    wait_sec: float = 2.0,
) -> dict:
    """Найти информацию через изолированный фоновый Chrome CDP, не перехватывая мышь на Рабочем столе 1."""
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "Не указан поисковый запрос."}
    import urllib.parse
    import time

    url = q if q.startswith(("http://", "https://")) else (
        "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(q)
    )
    if not cdp_is_running(port=port):
        if not explicit_consent:
            return {
                "ok": False,
                "needs_cdp": True,
                "url": url,
                "error": "Фоновый Chrome CDP не запущен. Разрешите запуск изолированного Chrome CDP.",
            }
        launched = launch_chrome_with_cdp(url=url, port=port, use_existing_session=False, explicit_consent=True)
        if not launched.get("ok"):
            return launched
        time.sleep(min(4.0, max(0.5, float(wait_sec))))
    else:
        opened = new_tab(url, port=port)
        if not opened.get("ok"):
            return opened
        time.sleep(min(3.0, max(0.3, float(wait_sec))))

    extracted = extract_page_text("", port=port)
    if not extracted.get("ok"):
        return {"ok": True, "url": url, "text": "", "note": "Страница открыта в фоновом Chrome CDP."}
    return {
        "ok": True,
        "url": extracted.get("url") or url,
        "title": extracted.get("title") or "",
        "text": str(extracted.get("text") or "")[:3000],
    }


# ---------------------------------------------------------------------------
# Единый контур ToolRuntime / ExecutionContext для Browser Agent (v28)
# ---------------------------------------------------------------------------

_BROWSER_READ_ACTIONS = frozenset({"list_tabs", "extract_page_text"})
_BROWSER_WRITE_ACTIONS = frozenset({
    "new_tab",
    "activate_tab",
    "close_tab",
    "navigate_tab",
    "fill_form_field",
    "click_element",
    "background_browser_search",
})


def browser_tool_descriptor(action: str):
    """Построить строгий ToolDescriptor для действия Browser Agent."""
    import tool_registry

    act = str(action or "").strip().lower()
    if act in _BROWSER_READ_ACTIONS:
        return tool_registry.ToolDescriptor(
            name=f"browser.{act}",
            origin="builtin",
            effect="read",
            title=f"Chrome CDP: {act}",
            description="Безопасное чтение состояния вкладок или текста страницы через локальный CDP.",
            auto_approve=True,
            sensitive=False,
        )
    safe_act = act if act in _BROWSER_WRITE_ACTIONS else "unknown"
    return tool_registry.ToolDescriptor(
        name=f"browser.{safe_act}",
        origin="desktop",
        effect="write",
        title=f"Chrome CDP: {safe_act}",
        description="Изменяющее действие в браузере через локальный CDP (требует согласия).",
        auto_approve=False,
        sensitive=False,
    )


def execute_browser_action(
    action: str,
    params: dict = None,
    *,
    ctx=None,
    explicit_consent: bool = False,
) -> dict:
    """Выполнить действие Browser Agent строго через ToolRuntime и ExecutionContext."""
    import execution_runtime

    act = str(action or "").strip().lower()
    payload = dict(params or {})
    if ctx is None:
        ctx = execution_runtime.ExecutionContext(
            mode="browser",
            agent_id="browser",
            permission_scope="B",
        )

    port = int(payload.get("port", DEFAULT_CDP_PORT))
    handlers = {
        "list_tabs": lambda: list_tabs(port=port),
        "extract_page_text": lambda: extract_page_text(
            str(payload.get("tab_id", "")),
            port=port,
            max_chars=int(payload.get("max_chars", 16000)),
        ),
        "new_tab": lambda: new_tab(str(payload.get("url", "about:blank")), port=port),
        "activate_tab": lambda: activate_tab(str(payload.get("tab_id", "")), port=port),
        "close_tab": lambda: close_tab(str(payload.get("tab_id", "")), port=port),
        "navigate_tab": lambda: navigate_tab(
            str(payload.get("tab_id", "")),
            str(payload.get("url", "")),
            port=port,
        ),
        "fill_form_field": lambda: fill_form_field(
            str(payload.get("tab_id", "")),
            str(payload.get("selector", "")),
            str(payload.get("value", "")),
            port=port,
            submit=bool(payload.get("submit", False)),
            explicit_consent=bool(explicit_consent),
        ),
        "click_element": lambda: click_element(
            str(payload.get("tab_id", "")),
            str(payload.get("selector", "")),
            port=port,
            explicit_consent=bool(explicit_consent),
        ),
        "background_browser_search": lambda: background_browser_search(
            str(payload.get("query", "")),
            port=port,
            explicit_consent=bool(explicit_consent),
        ),
    }

    if act not in handlers:
        return {"ok": False, "status": "unknown_action", "error": f"Неизвестное действие браузера: {act}"}

    desc = browser_tool_descriptor(act)
    res = execution_runtime.RUNTIME.execute(
        ctx,
        desc,
        handlers[act],
        explicit_consent=bool(explicit_consent),
    )
    if not res.ok:
        return {"ok": False, "status": res.status, "error": res.error}

    out = res.value if isinstance(res.value, dict) else {"ok": True, "result": res.value}
    if act in ("extract_page_text", "background_browser_search") and out.get("ok"):
        ctx.mark_tainted(f"browser:{act}")
    return out
