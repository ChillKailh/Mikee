"""Read-only web search and public page reader for Mike's local model."""
import html
import http.client
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from xml.etree import ElementTree

import config

MAX_QUERY_CHARS = 400
MAX_RESPONSE_BYTES = 1_000_000
MAX_RESULTS = 6
MAX_RESULT_CHARS = 7_500
TIMEOUT = 15
USER_AGENT = "MikeLocalAssistant/1.0"
SEARCH_URL = "https://www.bing.com/search"

_SECRET_QUERY = re.compile(
    r"(?:password|парол\w*|token|session(?:[_-]?id)?|oauth|auth(?:entication)?|"
    r"api[-_ ]?key|secret|cookie|authorization|private[-_ ]?key|"
    r"код\s+из\s+смс|код\s+подтверждения|cvv|cvc)\s*(?:is|=|:|равен|это)\s*"
    r"(?:bearer\s+)?\S+|"
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|"
    r"(?<!\d)(?:\+?\d[\d(). -]{8,}\d)(?!\d)|\beyJ[A-Za-z0-9_-]{20,}",
    re.I,
)
_SECRET_QUERY_KEYS = re.compile(r"(?:token|secret|auth|password|session|cookie|credential|signature|oauth|state|code)", re.I)
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home", ".test", ".invalid")

TOOL_NAMES = {"mike_web_search", "mike_open_page"}
_TOOL_DEFINITIONS = [
    {"type": "function", "function": {
        "name": "mike_web_search",
        "description": "Найти свежие сведения в публичном интернете. Передай короткий поисковый запрос без личных данных. Возвращает заголовки, ссылки и фрагменты источников.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "minLength": 2, "maxLength": MAX_QUERY_CHARS}},
            "required": ["query"], "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "mike_open_page",
        "description": "Прочитать текст публичной веб-страницы по HTTPS или HTTP. Не использует cookies, сессии браузера или пароли.",
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string", "minLength": 8, "maxLength": 2000}},
            "required": ["url"], "additionalProperties": False},
    }},
]


class WebError(RuntimeError):
    """A safe, user-displayable web tool error."""


def tool_definitions():
    """Return a fresh copy of the Ollama-compatible read-only tool schemas."""
    return json.loads(json.dumps(_TOOL_DEFINITIONS))


def needs_search(prompt, hints=None):
    """Only expose web tools on an explicit request or a freshness cue."""
    text = str(prompt or "").lower().replace("ё", "е")
    if re.search(r"https?://\S+", text):
        return True
    if hints is None:
        try:
            import config
            hints = config.WEB_HINTS
        except (ImportError, AttributeError):
            hints = ("найди", "поищи", "в интернете", "сегодня", "актуальн", "последн", "прочитай страницу")
    return any(str(hint).lower().replace("ё", "е") in text for hint in hints if hint)


def _validate_url(url, *, resolve=True, return_addresses=False):
    raw = str(url or "").strip()
    if not raw or len(raw) > 2000 or any(ord(ch) < 32 for ch in raw):
        raise WebError("Некорректный или слишком длинный URL.")
    parts = urllib.parse.urlsplit(raw)
    host = (parts.hostname or "").rstrip(".").lower()
    try:
        port = parts.port
    except ValueError as exc:
        raise WebError("В URL указан неверный порт.") from exc
    if parts.scheme.lower() not in ("https", "http") or not host or parts.username or parts.password:
        raise WebError("Разрешены только публичные HTTP/HTTPS-адреса без логина и пароля.")
    if port not in (None, 80, 443):
        raise WebError("Нестандартные порты для веб-страниц закрыты.")
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
        raise WebError("Локальные и внутренние адреса недоступны веб-инструменту.")
    for key, _value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
        if _SECRET_QUERY_KEYS.search(key):
            raise WebError("URL похож на ссылку с секретом или данными входа; чтение отменено.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [literal]
    elif resolve:
        try:
            records = socket.getaddrinfo(host, port or (443 if parts.scheme.lower() == "https" else 80),
                                         type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(item[4][0].split("%", 1)[0]) for item in records]
        except (OSError, ValueError) as exc:
            raise WebError("Не удалось проверить адрес сайта через DNS.") from exc
        if not addresses:
            raise WebError("У сайта нет доступного сетевого адреса.")
    else:
        addresses = []
    normalized = [address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped else address
                  for address in addresses]
    if any(not address.is_global for address in normalized):
        raise WebError("Локальные, зарезервированные и частные IP-адреса недоступны.")
    safe_url = urllib.parse.urlunsplit(
        (parts.scheme.lower(), parts.netloc, parts.path or "/", parts.query, parts.fragment))
    return (safe_url, normalized) if return_addresses else safe_url


def validate_public_url(url):
    """Проверить URL и DNS-ответы, чтобы запретить доступ к локальной сети."""
    return _validate_url(url, resolve=True)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP-соединение с закреплённым, уже проверенным IP-адресом."""

    def __init__(self, host, *, pinned_ip, **kwargs):
        self._pinned_ip = pinned_ip
        super().__init__(host, **kwargs)
        # HTTPConnection may install its own _create_connection instance
        # attribute, which would shadow a subclass method. Override it only
        # after base initialization so the validated IP is always used.
        self._create_connection = self._create_pinned_connection

    def _create_pinned_connection(self, address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
        return socket.create_connection((self._pinned_ip, address[1]), timeout, source_address)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS сохраняет исходный host для TLS/SNI, но TCP подключает к проверенному IP."""

    def __init__(self, host, *, pinned_ip, **kwargs):
        self._pinned_ip = pinned_ip
        super().__init__(host, **kwargs)
        # HTTPSConnection has the same instance-attribute shadowing behavior.
        self._create_connection = self._create_pinned_connection

    def _create_pinned_connection(self, address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
        return socket.create_connection((self._pinned_ip, address[1]), timeout, source_address)


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        _safe_url, addresses = _validate_url(req.full_url, resolve=True, return_addresses=True)
        return self.do_open(_PinnedHTTPConnection, req, pinned_ip=str(addresses[0]))


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        _safe_url, addresses = _validate_url(req.full_url, resolve=True, return_addresses=True)
        # The SSLContext already carries hostname verification settings. The
        # HTTPSHandler has no _check_hostname attribute on supported Python versions.
        return self.do_open(
            _PinnedHTTPSConnection, req, pinned_ip=str(addresses[0]),
            context=self._context)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_repeats = 3
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        source_scheme = urllib.parse.urlsplit(req.full_url).scheme.lower()
        target_scheme = urllib.parse.urlsplit(target).scheme.lower()
        if source_scheme == "https" and target_scheme != "https":
            raise WebError("Переход с HTTPS на незащищённый HTTP запрещён.")
        _validate_url(target, resolve=True)
        return super().redirect_request(req, fp, code, msg, headers, target)


def _request(url, *, accept, max_bytes=MAX_RESPONSE_BYTES, timeout=TIMEOUT):
    safe_url = validate_public_url(url)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _SafeRedirectHandler(),
        _PinnedHTTPHandler(), _PinnedHTTPSHandler())
    request = urllib.request.Request(safe_url, headers={
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "ru,en;q=0.8",
    })
    try:
        with opener.open(request, timeout=timeout) as response:
            final_url = validate_public_url(response.geturl())
            content_type = response.headers.get_content_type().lower()
            length = response.headers.get("Content-Length")
            if length and int(length) > max_bytes:
                raise WebError("Страница слишком большая для чтения.")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise WebError("Ответ слишком большой для чтения.")
            charset = response.headers.get_content_charset() or "utf-8"
    except WebError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise WebError(f"Не удалось открыть страницу ({type(exc).__name__}).") from exc
    return body, content_type, charset, final_url


def _clean(value, limit=1000):
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _safe_search_query(query):
    query = " ".join(str(query or "").split()).strip()
    if len(query) < 2 or len(query) > MAX_QUERY_CHARS:
        raise WebError(f"Поисковый запрос должен быть длиной от 2 до {MAX_QUERY_CHARS} символов.")
    if _SECRET_QUERY.search(query):
        raise WebError("Похоже, запрос содержит личные данные или секрет. В интернет он не отправлен.")
    return query


def search(query):
    import egress_manager
    if egress_manager.contains_secret_pattern(str(query or "")):
        raise WebError("Поиск отклонён политикой безопасности: в запросе обнаружены секреты или токены.")
    if not getattr(config, "NETWORK_ENABLED", True):
        raise WebError("Сетевой доступ отключён пользователем для текущей сессии.")
    """Use Bing's public RSS results; the only outbound user content is the search query."""
    query = _safe_search_query(query)
    url = SEARCH_URL + "?" + urllib.parse.urlencode({"q": query, "format": "rss", "setlang": "ru-RU"})
    body, content_type, charset, _final = _request(
        url, accept="application/rss+xml, application/xml;q=0.9, text/xml;q=0.8", max_bytes=500_000)
    if content_type not in {"application/rss+xml", "application/xml", "text/xml"}:
        raise WebError("Поиск вернул не RSS-ленту; попробуйте ещё раз позже.")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise WebError("Не удалось разобрать результаты поиска.") from exc
    items = root.findall("./channel/item")[:MAX_RESULTS]
    if not items:
        return f"По запросу «{query}» поиск не вернул ссылок. Попробуй переформулировать запрос."
    results = [f"Результаты Bing по запросу «{query}»:"]
    for index, item in enumerate(items, 1):
        title = _clean(item.findtext("title"), 220) or "Страница без заголовка"
        link = _clean(item.findtext("link"), 2000)
        try:
            link = _validate_url(link, resolve=False)
        except WebError:
            continue
        snippet = _clean(item.findtext("description"), 650)
        results.append(f"{index}. {title}\n   {link}" + (f"\n   {snippet}" if snippet else ""))
    if len(results) == 1:
        return "Поиск вернул только небезопасные или некорректные ссылки."
    return "\n".join(results)[:MAX_RESULT_CHARS]


class _PageText(HTMLParser):
    _BLOCKED = {"script", "style", "noscript", "template", "svg", "iframe", "form", "nav", "footer"}
    _BLOCKS = {"address", "article", "blockquote", "br", "dd", "div", "dt", "h1", "h2", "h3",
               "h4", "h5", "h6", "li", "main", "p", "section", "td", "th", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.body_parts = []
        self.description = ""
        self._title = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self._BLOCKED:
            self._skip += 1
        if tag == "title":
            self._title = True
        if tag == "meta" and not self.description:
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            if name in {"description", "og:description"}:
                self.description = _clean(attrs.get("content", ""), 500)
        if not self._skip and tag in self._BLOCKS:
            self.body_parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        if tag in self._BLOCKED and self._skip:
            self._skip -= 1
        if not self._skip and tag in self._BLOCKS:
            self.body_parts.append("\n")

    def handle_data(self, data):
        if self._title:
            self.title_parts.append(data)
        elif not self._skip:
            self.body_parts.append(data)


def open_page(url):
    if not getattr(config, "NETWORK_ENABLED", True):
        raise WebError("Сетевой доступ отключён пользователем для текущей сессии.")
    """Fetch one public text page without browser cookies, credentials, or scripts."""
    body, content_type, charset, final_url = _request(
        url, accept="text/html, application/xhtml+xml, text/plain;q=0.9", max_bytes=MAX_RESPONSE_BYTES)
    if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
        raise WebError(f"Тип страницы {content_type} для чтения не поддерживается.")
    try:
        source = body.decode(charset, errors="replace")
    except LookupError:
        source = body.decode("utf-8", errors="replace")
    if content_type == "text/plain":
        title, description, text = final_url, "", _clean(source, MAX_RESULT_CHARS)
    else:
        parser = _PageText()
        try:
            parser.feed(source)
            parser.close()
        except Exception as exc:
            raise WebError("Не удалось разобрать текст страницы.") from exc
        title = _clean(" ".join(parser.title_parts), 220) or final_url
        description = parser.description
        text = "\n".join(" ".join(line.split()) for line in "".join(parser.body_parts).splitlines())
        text = "\n".join(line for line in text.splitlines() if line)[:MAX_RESULT_CHARS]
    if not text:
        text = description or "На странице не найден читаемый текст."
    return f"Страница: {title}\nИсточник: {final_url}\n\n{text[:MAX_RESULT_CHARS]}"


def call(tool_name, arguments):
    """Dispatch a local read-only web tool call."""
    if not isinstance(arguments, dict):
        raise WebError("Аргументы веб-инструмента должны быть объектом.")
    if tool_name == "mike_web_search":
        return search(arguments.get("query", ""))
    if tool_name == "mike_open_page":
        return open_page(arguments.get("url", ""))
    raise WebError("Такой веб-инструмент не разрешён.")