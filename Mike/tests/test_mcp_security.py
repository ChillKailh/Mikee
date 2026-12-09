"""Regression tests for MCP configuration validation and DNS pinning."""
import asyncio
import os
import sys
import unittest
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import mcp_connectors  # noqa: E402
import tool_registry  # noqa: E402


class TestMCPToolPermissions(unittest.TestCase):
    def test_readonly_config_is_explicit_consent_through_registry(self):
        descriptor = mcp_connectors._mcp_tool_descriptor(True)
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(descriptor, explicit_consent=True)
        self.assertFalse(decision.auto_allowed)
        self.assertFalse(decision.requires_confirmation)
        self.assertTrue(decision.authorized)

    def test_unconfigured_mcp_call_requires_confirmation(self):
        descriptor = mcp_connectors._mcp_tool_descriptor(False)
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(descriptor)
        self.assertTrue(decision.requires_confirmation)
        self.assertFalse(decision.authorized)


class TestMCPConfigValidation(unittest.TestCase):
    def _stdio(self, **overrides):
        item = {
            "name": "local",
            "transport": "stdio",
            "command": "python",
            "args": ["-m", "server"],
        }
        item.update(overrides)
        return {"servers": [item]}

    def _http(self, url, **overrides):
        item = {"name": "remote", "transport": "http", "url": url}
        item.update(overrides)
        return {"servers": [item]}

    def test_empty_configuration_is_valid(self):
        self.assertEqual(mcp_connectors.validate_config({}), {"servers": []})

    def test_stdio_configuration_normalizes_names_and_keywords(self):
        result = mcp_connectors.validate_config({
            "servers": [{
                "name": " LOCAL ",
                "transport": " STDIO ",
                "command": "python",
                "keywords": ["  notes  "],
            }]
        })
        self.assertEqual(result["servers"][0]["name"], "local")
        self.assertEqual(result["servers"][0]["keywords"], ["notes"])
        self.assertEqual(result["servers"][0]["args"], [])
        self.assertEqual(result["servers"][0]["env"], {})

    def test_http_localhost_is_allowed(self):
        self.assertEqual(mcp_connectors.validate_config(
            self._http("http://localhost:8000/mcp"))["servers"][0]["url"],
            "http://localhost:8000/mcp",
        )

    def test_remote_http_is_rejected(self):
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config(self._http("http://example.com/mcp"))

    def test_remote_https_is_allowed_without_network_during_validation(self):
        self.assertEqual(mcp_connectors.validate_config(
            self._http("https://example.com/mcp"))["servers"][0]["transport"], "http")

    def test_duplicate_server_names_rejected_case_insensitively(self):
        value = {"servers": [
            {"name": "same", "transport": "stdio", "command": "python"},
            {"name": "SAME", "transport": "stdio", "command": "python"},
        ]}
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config(value)

    def test_unknown_fields_rejected(self):
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config(self._stdio(extra="unexpected"))

    def test_secret_values_must_use_dpapi_reference_in_sensitive_env(self):
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config(self._stdio(env={"API_TOKEN": "raw-token"}))
        accepted = mcp_connectors.validate_config(
            self._stdio(env={"API_TOKEN": "${secret:mcp_example}"}))
        self.assertEqual(accepted["servers"][0]["env"]["API_TOKEN"], "${secret:mcp_example}")

    def test_secret_values_must_use_dpapi_reference_in_sensitive_headers(self):
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config(
                self._http("https://example.com/mcp", headers={"Authorization": "Bearer raw"}))
        accepted = mcp_connectors.validate_config(
            self._http("https://example.com/mcp", headers={"Authorization": "${secret:mcp_example}"}))
        self.assertEqual(accepted["servers"][0]["headers"]["Authorization"], "${secret:mcp_example}")

    def test_url_credentials_query_and_fragment_rejected(self):
        for url in (
            "https://user:pass@example.com/mcp",
            "https://example.com/mcp?token=abc",
            "https://example.com/mcp#fragment",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                mcp_connectors.validate_config(self._http(url))

    def test_private_and_local_remote_hosts_rejected(self):
        for url in ("https://127.0.0.1/mcp", "https://192.168.1.1/mcp",
                    "https://service.local/mcp", "https://host.internal/mcp"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                mcp_connectors.validate_config(self._http(url))

    def test_server_count_limit(self):
        servers = [{"name": f"s{i}", "transport": "stdio", "command": "python"}
                   for i in range(mcp_connectors.MAX_SERVERS + 1)]
        with self.assertRaises(ValueError):
            mcp_connectors.validate_config({"servers": servers})


class TestMCPPinnedNetworkBackend(unittest.IsolatedAsyncioTestCase):
    class Backend:
        def __init__(self):
            self.calls = []

        async def connect_tcp(self, **kwargs):
            self.calls.append(kwargs)
            return "connected"

        async def connect_unix_socket(self, **kwargs):
            return "unix"

        async def sleep(self, seconds):
            return None

    async def test_connect_uses_checked_ip_not_hostname(self):
        backend = self.Backend()
        pinned = mcp_connectors._PinnedNetworkBackend(
            backend, "example.com", 443, ["203.0.113.1"])
        # Documentation IP is deliberately used as a mocked target; no network call.
        result = await pinned.connect_tcp("EXAMPLE.COM.", 443, timeout=1)
        self.assertEqual(result, "connected")
        self.assertEqual(backend.calls[0]["host"], "203.0.113.1")

    async def test_origin_mismatch_rejected_before_backend_call(self):
        backend = self.Backend()
        pinned = mcp_connectors._PinnedNetworkBackend(
            backend, "example.com", 443, ["203.0.113.1"])
        with self.assertRaises(OSError):
            await pinned.connect_tcp("other.example", 443)
        with self.assertRaises(OSError):
            await pinned.connect_tcp("example.com", 444)
        self.assertEqual(backend.calls, [])

    async def test_checked_addresses_are_tried_in_order(self):
        class FailingBackend(self.Backend):
            async def connect_tcp(self, **kwargs):
                self.calls.append(kwargs)
                if kwargs["host"] == "203.0.113.1":
                    raise OSError("first IP unavailable")
                return "second"

        backend = FailingBackend()
        pinned = mcp_connectors._PinnedNetworkBackend(
            backend, "example.com", 443, ["203.0.113.1", "203.0.113.2"])
        self.assertEqual(await pinned.connect_tcp("example.com", 443), "second")
        self.assertEqual([x["host"] for x in backend.calls],
                         ["203.0.113.1", "203.0.113.2"])


class TestMCPHostValidation(unittest.TestCase):
    def test_dns_with_private_address_is_rejected(self):
        records = [(None, None, None, None, ("10.0.0.1", 443))]
        with mock.patch.object(mcp_connectors.socket, "getaddrinfo", return_value=records):
            with self.assertRaises(mcp_connectors.MCPError):
                mcp_connectors._validate_public_host("example.com", 443)

    def test_dns_failure_has_safe_error(self):
        with mock.patch.object(mcp_connectors.socket, "getaddrinfo",
                              side_effect=OSError("internal resolver details")):
            with self.assertRaisesRegex(mcp_connectors.MCPError, "Не удалось проверить DNS"):
                mcp_connectors._validate_public_host("example.com", 443)


    def test_dns_mixed_public_and_private_answers_rejected(self):
        records = [
            (None, None, None, None, ("8.8.8.8", 443)),
            (None, None, None, None, ("10.0.0.2", 443)),
        ]
        with mock.patch.object(mcp_connectors.socket, "getaddrinfo", return_value=records):
            with self.assertRaises(mcp_connectors.MCPError):
                mcp_connectors._validate_public_host("example.com", 443)

    def test_empty_dns_result_rejected(self):
        with mock.patch.object(mcp_connectors.socket, "getaddrinfo", return_value=[]):
            with self.assertRaisesRegex(mcp_connectors.MCPError, "нет IP-адресов"):
                mcp_connectors._validate_public_host("example.com", 443)

    def test_ipv4_mapped_private_ipv6_rejected(self):
        with self.assertRaises(mcp_connectors.MCPError):
            mcp_connectors._validate_public_host("::ffff:192.168.1.1", 443)


class TestMCPToolCallLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_call_tool_cancellable_returns_successful_result(self):
        class Session:
            async def call_tool(self, name, arguments, read_timeout_seconds):
                return {"name": name, "arguments": arguments}

        result = await mcp_connectors._call_tool_cancellable(
            Session(), "lookup", {"query": "hello"}, timeout=1
        )
        self.assertEqual(result, {"name": "lookup", "arguments": {"query": "hello"}})

    async def test_call_tool_cancellable_times_out_and_cancels_pending_call(self):
        class Session:
            def __init__(self):
                self.cancelled = False

            async def call_tool(self, name, arguments, read_timeout_seconds):
                try:
                    await asyncio.sleep(1)
                except asyncio.CancelledError:
                    self.cancelled = True
                    raise

        session = Session()
        with self.assertRaises(asyncio.TimeoutError):
            await mcp_connectors._call_tool_cancellable(
                session, "slow", {}, timeout=0.01
            )
        self.assertTrue(session.cancelled)

    async def test_call_tool_cancellable_honors_external_cancellation(self):
        import local_llm

        started = asyncio.Event()

        class Session:
            def __init__(self):
                self.cancelled = False

            async def call_tool(self, name, arguments, read_timeout_seconds):
                started.set()
                try:
                    await asyncio.sleep(1)
                except asyncio.CancelledError:
                    self.cancelled = True
                    raise

        session = Session()
        with self.assertRaises(local_llm.LocalCancelled):
            await mcp_connectors._call_tool_cancellable(
                session, "slow", {}, cancel=started.is_set, timeout=1
            )
        self.assertTrue(session.cancelled)


class TestMCPHubCleanup(unittest.TestCase):
    def test_chat_closes_entered_resources_after_partial_connect_failure(self):
        class Resource:
            def __init__(self):
                self.closed = False

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, traceback):
                self.closed = True

        resource = Resource()

        async def fail_after_entering(hub, server):
            await hub.stack.enter_async_context(resource)
            raise RuntimeError("simulated initialization failure")

        with mock.patch.object(mcp_connectors, "matching_servers",
                               return_value=[{"name": "partial"}]), \
             mock.patch.object(mcp_connectors, "needs_web", return_value=False), \
             mock.patch.object(mcp_connectors._Hub, "_connect", new=fail_after_entering):
            with self.assertRaises(mcp_connectors.MCPError):
                mcp_connectors.chat([], mcp_config={}, prompt="test")

        self.assertTrue(resource.closed)

    def test_mixed_partial_failure_rolls_back_failed_server_immediately_and_closes_healthy_once(self):
        events = []

        class TrackedResource:
            def __init__(self, name):
                self.name = name
                self.close_count = 0

            async def __aenter__(self):
                events.append(("enter", self.name))
                return self

            async def __aexit__(self, exc_type, exc, traceback):
                self.close_count += 1
                events.append(("exit", self.name))

        a_outer = TrackedResource("a_outer")
        a_inner = TrackedResource("a_inner")
        b_outer = TrackedResource("b_outer")
        b_inner = TrackedResource("b_inner")

        async def connect_with_stack(hub, server, server_stack):
            if server["name"] == "server_a":
                await server_stack.enter_async_context(a_outer)
                await server_stack.enter_async_context(a_inner)
                raise RuntimeError("session init failed")
            await server_stack.enter_async_context(b_outer)
            await server_stack.enter_async_context(b_inner)
            fn_name, definition = mcp_connectors._mcp_tool_definition(
                "server_b", "ping", {"type": "object", "properties": {}},
            )
            hub.sessions["server_b"] = object()
            hub.tools.append(definition)
            hub.tool_map[fn_name] = (server, "ping", hub.sessions["server_b"], True, "mcp")

        async def scenario():
            servers = [
                {"name": "server_a", "readonly_tools": [], "include_tools": []},
                {"name": "server_b", "readonly_tools": ["ping"], "include_tools": []},
            ]
            hub = mcp_connectors._Hub(servers)
            with mock.patch.object(mcp_connectors._Hub, "_connect_with_stack", new=connect_with_stack):
                await hub.open()
                # Ресурсы упавшего server_a закрыты в обратном порядке ещё до работы с server_b.
                self.assertEqual([e for e in events if e[0] == "exit"], [("exit", "a_inner"), ("exit", "a_outer")])
                self.assertEqual(a_outer.close_count, 1)
                self.assertEqual(a_inner.close_count, 1)
                # Здоровый server_b остаётся активным и доступен для вызовов.
                self.assertEqual(b_outer.close_count, 0)
                self.assertEqual(b_inner.close_count, 0)
                self.assertIn("mcp_server_b_ping", hub.tool_map)
                self.assertNotIn("server_a", hub.sessions)
                self.assertEqual(hub.failures, ["server_a"])
                await hub.close()

        asyncio.run(scenario())
        self.assertEqual(a_outer.close_count, 1)
        self.assertEqual(a_inner.close_count, 1)
        self.assertEqual(b_outer.close_count, 1)
        self.assertEqual(b_inner.close_count, 1)
        self.assertEqual(
            [e for e in events if e[0] == "exit"],
            [("exit", "a_inner"), ("exit", "a_outer"), ("exit", "b_inner"), ("exit", "b_outer")],
        )


if __name__ == "__main__":
    unittest.main()
