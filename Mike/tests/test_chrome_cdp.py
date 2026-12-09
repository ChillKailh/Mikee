"""Тесты реальной CDP-автоматизации Google Chrome (HTTP /json + RFC 6455 WebSocket)."""
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))

import chrome_control
import config


class _MockCDPServer:
    """Локальный mock HTTP + WebSocket CDP сервер на 127.0.0.1 для честных интеграционных тестов."""

    def __init__(self):
        self.received_ws_commands = []
        self.page_payload = {
            "title": "Пример страницы",
            "url": "https://example.com/docs",
            "text": "Основной текст документации Mike",
            "captcha_detected": False,
        }
        self._ws_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._ws_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._ws_sock.bind(("127.0.0.1", 0))
        self.ws_port = self._ws_sock.getsockname()[1]
        self._ws_sock.listen(5)
        self._stop = threading.Event()
        self._ws_thread = threading.Thread(target=self._ws_loop, daemon=True)

        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def _send_json(self, obj, code=200):
                body = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/json/version":
                    self._send_json({"Browser": "Chrome/130.0", "Protocol-Version": "1.3"})
                elif self.path == "/json/list":
                    self._send_json([
                        {
                            "id": "TAB-1",
                            "type": "page",
                            "title": "Главная",
                            "url": "https://example.com/",
                            "webSocketDebuggerUrl": f"ws://127.0.0.1:{parent.ws_port}/devtools/page/TAB-1",
                        },
                        {
                            "id": "EXT-1",
                            "type": "background_page",
                            "title": "Extension",
                            "url": "chrome-extension://abc",
                        },
                    ])
                elif self.path.startswith("/json/activate/"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"Target activated")
                elif self.path.startswith("/json/close/"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"Target is closing")
                elif self.path.startswith("/json/new"):
                    self._send_json({
                        "id": "TAB-NEW",
                        "type": "page",
                        "title": "",
                        "url": "https://example.com/new",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{parent.ws_port}/devtools/page/TAB-NEW",
                    })
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_PUT(self):
                self.do_GET()

        self._httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.http_port = self._httpd.server_address[1]
        self._http_thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def start(self):
        self._ws_thread.start()
        self._http_thread.start()

    def stop(self):
        self._stop.set()
        self._httpd.shutdown()
        self._httpd.server_close()
        try:
            self._ws_sock.close()
        except Exception:
            pass

    def _ws_loop(self):
        self._ws_sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self._ws_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                self._handle_ws(conn)

    def _handle_ws(self, conn: socket.socket):
        conn.settimeout(3.0)
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = conn.recv(4096)
            if not chunk:
                return
            raw += chunk
        headers = raw.decode("latin1").split("\r\n")
        ws_key = ""
        for h in headers:
            if h.lower().startswith("sec-websocket-key:"):
                ws_key = h.split(":", 1)[1].strip()
        accept = base64.b64encode(
            hashlib.sha1((ws_key + chrome_control._WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        conn.sendall(resp.encode("ascii"))

        # Read one masked client frame
        hdr = chrome_control._recv_exact(conn, 2)
        masked = (hdr[1] & 0x80) != 0
        length = hdr[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", chrome_control._recv_exact(conn, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", chrome_control._recv_exact(conn, 8))[0]
        mask_key = chrome_control._recv_exact(conn, 4) if masked else b""
        payload = chrome_control._recv_exact(conn, length)
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        req = json.loads(payload.decode("utf-8"))
        self.received_ws_commands.append(req)

        method = req.get("method", "")
        if method == "Page.navigate":
            result = {"frameId": "FRAME-42"}
        elif method == "Runtime.evaluate":
            expr = (req.get("params") or {}).get("expression", "")
            if "captcha_detected" in expr:
                result = {"result": {"type": "string", "value": json.dumps(self.page_payload)}}
            elif "dispatchEvent" in expr:
                result = {"result": {"type": "string", "value": json.dumps({"ok": True, "tag": "INPUT", "submitted": False})}}
            else:
                result = {"result": {"type": "string", "value": json.dumps({"ok": True, "tag": "BUTTON"})}}
        else:
            result = {}

        reply = json.dumps({"id": req.get("id", 1), "result": result}).encode("utf-8")
        frame = bytearray([0x81])
        if len(reply) < 126:
            frame.append(len(reply))
        elif len(reply) < 65536:
            frame.append(126)
            frame.extend(struct.pack("!H", len(reply)))
        else:
            frame.append(127)
            frame.extend(struct.pack("!Q", len(reply)))
        frame.extend(reply)
        conn.sendall(bytes(frame))


class TestChromeCDP(unittest.TestCase):
    def setUp(self):
        self.server = _MockCDPServer()
        self.server.start()
        self._orig_net = config.NETWORK_ENABLED
        config.NETWORK_ENABLED = True

    def tearDown(self):
        config.NETWORK_ENABLED = self._orig_net
        self.server.stop()

    def test_cdp_http_tabs_lifecycle(self):
        p = self.server.http_port
        self.assertTrue(chrome_control.cdp_is_running(port=p))
        tabs = chrome_control.list_tabs(port=p)
        self.assertTrue(tabs["ok"])
        self.assertEqual(len(tabs["tabs"]), 1)
        self.assertEqual(tabs["tabs"][0]["id"], "TAB-1")

        with mock.patch("web_tools.validate_public_url", return_value=None):
            created = chrome_control.new_tab("https://example.com/new", port=p)
        self.assertTrue(created["ok"])
        self.assertEqual(created["tab"]["id"], "TAB-NEW")

        act = chrome_control.activate_tab("TAB-1", port=p)
        self.assertTrue(act["ok"])
        closed = chrome_control.close_tab("TAB-1", port=p)
        self.assertTrue(closed["ok"])

    def test_cdp_websocket_navigate_extract_and_captcha_handoff(self):
        p = self.server.http_port
        with mock.patch("web_tools.validate_public_url", return_value=None):
            nav = chrome_control.navigate_tab("TAB-1", "https://example.com/docs", port=p)
        self.assertTrue(nav["ok"])
        self.assertEqual(nav["frame_id"], "FRAME-42")

        ext = chrome_control.extract_page_text("TAB-1", port=p)
        self.assertTrue(ext["ok"])
        self.assertEqual(ext["title"], "Пример страницы")
        self.assertFalse(ext["captcha_detected"])

        # Проверяем детекцию CAPTCHA (без обхода, с рекомендацией handoff)
        self.server.page_payload["captcha_detected"] = True
        ext_cap = chrome_control.extract_page_text("TAB-1", port=p)
        self.assertTrue(ext_cap["ok"])
        self.assertTrue(ext_cap["captcha_detected"])
        self.assertTrue(ext_cap["handoff_recommended"])
        self.assertIn("CAPTCHA", ext_cap["notice"])

    def test_cdp_fill_and_click_require_explicit_consent(self):
        p = self.server.http_port
        denied_fill = chrome_control.fill_form_field("TAB-1", "#q", "hello", port=p, explicit_consent=False)
        self.assertFalse(denied_fill["ok"])
        allowed_fill = chrome_control.fill_form_field("TAB-1", "#q", "hello", port=p, explicit_consent=True)
        self.assertTrue(allowed_fill["ok"])
        self.assertEqual(allowed_fill["tag"], "INPUT")

        denied_click = chrome_control.click_element("TAB-1", "button.go", port=p, explicit_consent=False)
        self.assertFalse(denied_click["ok"])
        allowed_click = chrome_control.click_element("TAB-1", "button.go", port=p, explicit_consent=True)
        self.assertTrue(allowed_click["ok"])
        self.assertEqual(allowed_click["tag"], "BUTTON")

    def test_cdp_security_guards_network_ssrf_and_remote_ws(self):
        p = self.server.http_port
        # Отключённая сеть блокирует переход и открытие новой вкладки
        config.NETWORK_ENABLED = False
        self.assertFalse(chrome_control.new_tab("https://example.com", port=p)["ok"])
        self.assertFalse(chrome_control.navigate_tab("TAB-1", "https://example.com", port=p)["ok"])
        config.NETWORK_ENABLED = True

        # Локальный/приватный SSRF URL блокируется
        self.assertFalse(chrome_control.navigate_tab("TAB-1", "http://127.0.0.1:8080/admin", port=p)["ok"])
        self.assertFalse(chrome_control.navigate_tab("TAB-1", "file:///etc/passwd", port=p)["ok"])

        # Удалённый WebSocket-хост запрещён
        res_remote = chrome_control._cdp_send_command("ws://evil.example.com:9222/devtools/page/1", "Page.navigate")
        self.assertFalse(res_remote["ok"])


if __name__ == "__main__":
    unittest.main()
