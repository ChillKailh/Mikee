"""Unit tests for the metadata-only incremental tool-registry contract."""
import os
import sys
import unittest
import threading
import time
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import tool_registry  # noqa: E402


class TestToolDescriptor(unittest.TestCase):
    def test_default_is_fail_closed(self):
        descriptor = tool_registry.ToolDescriptor("mcp.read_page", "mcp", "read")
        registry = tool_registry.ToolRegistry()
        registry.register(descriptor)
        decision = registry.evaluate("mcp.read_page")
        self.assertFalse(decision.auto_allowed)
        self.assertTrue(decision.requires_confirmation)

    def test_dynamic_skill_and_plugin_descriptors_require_explicit_consent(self):
        registry = tool_registry.ToolRegistry()
        for origin, effect in (("skill", "system"), ("plugin", "system")):
            descriptor = tool_registry.ToolDescriptor("local.execute", origin, effect)
            denied = registry.evaluate_descriptor(descriptor)
            self.assertTrue(denied.requires_confirmation)
            self.assertFalse(denied.authorized)
            allowed = registry.evaluate_descriptor(descriptor, explicit_consent=True)
            self.assertFalse(allowed.auto_allowed)
            self.assertFalse(allowed.requires_confirmation)
            self.assertTrue(allowed.authorized)

    def test_unknown_tool_stays_denied_even_with_consent(self):
        decision = tool_registry.ToolRegistry().evaluate("missing.tool", explicit_consent=True)
        self.assertTrue(decision.requires_confirmation)
        self.assertFalse(decision.authorized)

    def test_pending_system_actions_require_explicit_consent(self):
        for kind in ("shutdown", "forget_all", "empty_bin", "memory_cleanup"):
            with self.subTest(kind=kind):
                denied = tool_registry.evaluate_pending_action(kind)
                self.assertTrue(denied.requires_confirmation)
                self.assertFalse(denied.authorized)
                allowed = tool_registry.evaluate_pending_action(kind, explicit_consent=True)
                self.assertFalse(allowed.requires_confirmation)
                self.assertTrue(allowed.authorized)
        unknown = tool_registry.evaluate_pending_action("unknown", explicit_consent=True)
        self.assertTrue(unknown.requires_confirmation)
        self.assertFalse(unknown.authorized)

    def test_explicit_mcp_read_can_be_auto_approved(self):
        registry = tool_registry.ToolRegistry()
        registry.register(tool_registry.ToolDescriptor(
            "mcp.read_page", "mcp", "read", auto_approve=True))
        decision = registry.evaluate("mcp.read_page")
        self.assertTrue(decision.auto_allowed)
        self.assertFalse(decision.requires_confirmation)

    def test_explicit_builtin_read_can_be_auto_approved(self):
        registry = tool_registry.ToolRegistry()
        registry.register(tool_registry.ToolDescriptor(
            "builtin.get_status", "builtin", "read", auto_approve=True))
        self.assertTrue(registry.evaluate("builtin.get_status").auto_allowed)

    def test_mutating_effects_require_confirmation(self):
        for effect in ("write", "destructive", "system", "secret"):
            with self.subTest(effect=effect):
                descriptor = tool_registry.ToolDescriptor(
                    f"mcp.{effect}", "mcp", effect)
                registry = tool_registry.ToolRegistry()
                registry.register(descriptor)
                decision = registry.evaluate(descriptor.name)
                self.assertFalse(decision.auto_allowed)
                self.assertTrue(decision.requires_confirmation)

    def test_sensitive_read_requires_confirmation(self):
        descriptor = tool_registry.ToolDescriptor(
            "mcp.read_private", "mcp", "read", sensitive=True)
        registry = tool_registry.ToolRegistry()
        registry.register(descriptor)
        self.assertTrue(registry.evaluate(descriptor.name).requires_confirmation)

    def test_user_local_origins_cannot_opt_into_auto_approval(self):
        for origin in ("plugin", "skill", "desktop", "screen_agent"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                tool_registry.ToolDescriptor(
                    f"{origin}.read", origin, "read", auto_approve=True)

    def test_code_agent_read_tools_can_be_explicitly_auto_approved(self):
        descriptor = tool_registry.ToolDescriptor("code_agent.read_file", "code_agent", "read", auto_approve=True)
        registry = tool_registry.ToolRegistry()
        registry.register(descriptor)
        self.assertTrue(registry.evaluate(descriptor.name).auto_allowed)


    def test_local_code_tools_use_registry_read_and_mutation_contract(self):
        import local_code
        tools = local_code._tool_definitions(True, project=None, web_enabled=True)
        registry = local_code._registry_for_tools(tools)
        for name in ("list_files", "read_file", "search_files", "mike_web_search", "mike_open_page"):
            with self.subTest(name=name):
                self.assertTrue(registry.evaluate(name).auto_allowed)
                self.assertEqual(registry.get(name).effect, "read")
        for name in ("write_file", "edit_file", "write_skill", "remember_project", "run_command"):
            with self.subTest(name=name):
                decision = registry.evaluate(name)
                self.assertFalse(decision.auto_allowed)
                self.assertTrue(decision.requires_confirmation)
        self.assertTrue(registry.get("remember_project").sensitive)

    def test_skill_read_tool_is_registered_only_when_skills_exist(self):
        import local_code
        with mock.patch.object(local_code.agent_extensions, "list_skills", return_value=[
            {"id": "safe-skill", "description": "test skill"}
        ]):
            tools = local_code._tool_definitions(True, project="fake-project", web_enabled=False)
        registry = local_code._registry_for_tools(tools)
        decision = registry.evaluate("load_skill")
        self.assertTrue(decision.auto_allowed)
        self.assertEqual(registry.get("load_skill").effect, "read")

    def test_plan_mode_registry_contains_only_read_tools(self):
        import local_code
        tools = local_code._tool_definitions(False, project=None, web_enabled=False)
        registry = local_code._registry_for_tools(tools)
        self.assertEqual({item.name for item in registry.snapshot()},
                         {"list_files", "read_file", "search_files"})

    def test_auto_approval_origins_are_explicitly_limited(self):
        for origin in ("builtin", "mcp", "code_agent"):
            with self.subTest(origin=origin):
                descriptor = tool_registry.ToolDescriptor(
                    f"{origin}.safe_read", origin, "read", auto_approve=True)
                registry = tool_registry.ToolRegistry()
                registry.register(descriptor)
                self.assertTrue(registry.evaluate(descriptor.name).auto_allowed)

    def test_auto_approval_rejects_non_read_and_sensitive_descriptors(self):
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.write", "mcp", "write", auto_approve=True)
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.secret", "mcp", "read",
                                        auto_approve=True, sensitive=True)

    def test_descriptor_fields_are_validated(self):
        for name in ("", "Upper", "invalid name", "a", "x" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                tool_registry.ToolDescriptor(name, "mcp", "read")
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.valid", "unknown", "read")
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.valid", "mcp", "unknown")

    def test_non_string_origin_effect_and_registry_names_fail_closed(self):
        for origin, effect in (([], "read"), ("mcp", [])):
            with self.subTest(origin=origin, effect=effect), self.assertRaises(ValueError):
                tool_registry.ToolDescriptor("mcp.valid", origin, effect)
        registry = tool_registry.ToolRegistry()
        self.assertIsNone(registry.get(None))
        self.assertFalse(registry.unregister(None))

    def test_title_and_description_limits(self):
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", title="x" * 161)
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", description="x" * 2001)

    def test_metadata_rejects_control_characters(self):
        for title in ("bad\x00title", "bad\x1ftitle"):
            with self.subTest(title=repr(title)), self.assertRaises(ValueError):
                tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", title=title)
        for description in ("bad\x00description", "bad\x07description"):
            with self.subTest(description=repr(description)), self.assertRaises(ValueError):
                tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", description=description)
        # Newlines and tabs are allowed in descriptions, but not in titles.
        tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", description="line one\nline two\tindented")
        with self.assertRaises(ValueError):
            tool_registry.ToolDescriptor("mcp.valid", "mcp", "read", title="two\nlines")

    def test_registry_rejects_duplicate_and_wrong_type(self):
        registry = tool_registry.ToolRegistry()
        descriptor = tool_registry.ToolDescriptor("mcp.read", "mcp", "read")
        registry.register(descriptor)
        with self.assertRaises(ValueError):
            registry.register(descriptor)
        with self.assertRaises(TypeError):
            registry.register(object())

    def test_unknown_tools_fail_closed(self):
        decision = tool_registry.ToolRegistry().evaluate("missing.tool")
        self.assertFalse(decision.auto_allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertIn("unknown", decision.reason)

    def test_snapshot_is_sorted_and_immutable_tuple(self):
        registry = tool_registry.ToolRegistry()
        registry.register(tool_registry.ToolDescriptor("mcp.z", "mcp", "read"))
        registry.register(tool_registry.ToolDescriptor("mcp.a", "mcp", "read"))
        snapshot = registry.snapshot()
        self.assertIsInstance(snapshot, tuple)
        self.assertEqual([x.name for x in snapshot], ["mcp.a", "mcp.z"])

    def test_concurrent_unique_registration_is_thread_safe(self):
        registry = tool_registry.ToolRegistry()
        workers = [
            threading.Thread(
                target=lambda n=n: registry.register(
                    tool_registry.ToolDescriptor(f"mcp.tool_{n}", "mcp", "read")
                )
            )
            for n in range(40)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=2)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertEqual(len(registry.snapshot()), 40)
        self.assertEqual(len({d.name for d in registry.snapshot()}), 40)

    def test_concurrent_duplicate_registration_only_succeeds_once(self):
        registry = tool_registry.ToolRegistry()
        barrier = threading.Barrier(8)
        successes, failures = [], []
        def register_same():
            barrier.wait(timeout=2)
            try:
                registry.register(tool_registry.ToolDescriptor("mcp.shared", "mcp", "read"))
                successes.append(True)
            except ValueError:
                failures.append(True)
        workers = [threading.Thread(target=register_same) for _ in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=2)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 7)
        self.assertEqual(len(registry.snapshot()), 1)

    def test_unregister_is_idempotent(self):
        registry = tool_registry.ToolRegistry()
        registry.register(tool_registry.ToolDescriptor("mcp.read", "mcp", "read"))
        self.assertTrue(registry.unregister("mcp.read"))
        self.assertFalse(registry.unregister("mcp.read"))

    def test_audit_log_records_decisions_and_enforces_bound(self):
        registry = tool_registry.ToolRegistry(audit_limit=3)
        read_desc = tool_registry.ToolDescriptor("mcp.read", "mcp", "read", auto_approve=True)
        write_desc = tool_registry.ToolDescriptor("plugin.execute", "plugin", "system")
        registry.register(read_desc)
        registry.register(write_desc)

        registry.evaluate("mcp.read")
        registry.evaluate("plugin.execute")
        registry.evaluate("plugin.execute", explicit_consent=True)
        registry.evaluate("missing.tool", explicit_consent=True)

        log = registry.audit_log()
        self.assertIsInstance(log, tuple)
        self.assertEqual(len(log), 3)
        self.assertEqual([entry.tool_name for entry in log], ["plugin.execute", "plugin.execute", "missing.tool"])
        self.assertEqual([entry.authorized for entry in log], [False, True, False])
        self.assertEqual(log[-1].origin, "unknown")
        self.assertEqual(registry.audit_log(limit=1)[-1].tool_name, "missing.tool")
        self.assertEqual(registry.audit_log(limit=0), ())
        registry.clear_audit_log()
        self.assertEqual(registry.audit_log(), ())


    def test_request_lifecycle_records_pending_before_grant_and_consumes_once(self):
        registry = tool_registry.ToolRegistry()
        descriptor = tool_registry.ToolDescriptor("plugin.execute", "plugin", "system")
        args = {"operation": "build", "target": "sample"}
        request_id = registry.request_authorization(
            descriptor, args, task_id="task-1", session_id="session-1"
        )
        self.assertIsInstance(request_id, str)
        self.assertTrue(request_id)
        self.assertEqual(registry.authorization_state(request_id), "pending")
        before = registry.audit_log()
        self.assertEqual([entry.lifecycle_status for entry in before], ["requested", "pending"])
        self.assertTrue(all(not entry.authorized for entry in before))
        self.assertTrue(all(entry.request_id == request_id for entry in before))
        self.assertTrue(all(entry.task_id == "task-1" for entry in before))
        self.assertTrue(all(entry.session_id == "session-1" for entry in before))
        self.assertTrue(all(not hasattr(entry, "args") for entry in before))

        self.assertTrue(registry.resolve_authorization_request(
            request_id, descriptor, args, task_id="task-1",
            session_id="session-1", approved=True,
        ))
        self.assertEqual(registry.authorization_state(request_id), "granted")
        self.assertTrue(registry.audit_log()[-1].authorized)
        self.assertTrue(registry.consume_authorization_grant(
            request_id, descriptor, args, task_id="task-1", session_id="session-1"
        ))
        self.assertFalse(registry.consume_authorization_grant(
            request_id, descriptor, args, task_id="task-1", session_id="session-1"
        ))
        self.assertEqual(registry.audit_log()[-1].lifecycle_status, "execution_started")

    def test_request_binding_mismatch_and_denial_fail_closed(self):
        registry = tool_registry.ToolRegistry()
        descriptor = tool_registry.ToolDescriptor("plugin.execute", "plugin", "system")
        args = {"operation": "build"}
        request_id = registry.request_authorization(
            descriptor, args, task_id="task-1", session_id="session-1"
        )
        self.assertFalse(registry.resolve_authorization_request(
            request_id, descriptor, {"operation": "delete"}, task_id="task-1",
            session_id="session-1", approved=True,
        ))
        self.assertFalse(registry.resolve_authorization_request(
            request_id, descriptor, args, task_id="task-2",
            session_id="session-1", approved=True,
        ))
        self.assertEqual(registry.authorization_state(request_id), "pending")
        self.assertFalse(registry.resolve_authorization_request(
            request_id, descriptor, args, task_id="task-1",
            session_id="session-1", approved=False,
        ))
        self.assertEqual(registry.authorization_state(request_id), "denied")
        self.assertFalse(registry.consume_authorization_grant(
            request_id, descriptor, args, task_id="task-1", session_id="session-1"
        ))
        self.assertFalse(registry.resolve_authorization_request(
            request_id, descriptor, args, task_id="task-1",
            session_id="session-1", approved=True,
        ))

    def test_request_invalid_response_cancellation_and_expiry_fail_closed(self):
        registry = tool_registry.ToolRegistry()
        descriptor = tool_registry.ToolDescriptor("plugin.execute", "plugin", "system")
        args = {"operation": "build"}

        invalid_id = registry.request_authorization(
            descriptor, args, task_id="task-1", session_id="session-1"
        )
        self.assertFalse(registry.resolve_authorization_request(
            invalid_id, descriptor, args, task_id="task-1",
            session_id="session-1", approved={"allow": True},
        ))
        self.assertEqual(registry.authorization_state(invalid_id), "denied")

        cancelled_id = registry.request_authorization(
            descriptor, args, task_id="task-2", session_id="session-1"
        )
        self.assertTrue(registry.cancel_authorization_request(
            cancelled_id, descriptor, args, task_id="task-2", session_id="session-1"
        ))
        self.assertEqual(registry.authorization_state(cancelled_id), "cancelled")
        self.assertFalse(registry.resolve_authorization_request(
            cancelled_id, descriptor, args, task_id="task-2",
            session_id="session-1", approved=True,
        ))

        expired_id = registry.request_authorization(
            descriptor, args, task_id="task-3", session_id="session-1", ttl_seconds=0.001
        )
        time.sleep(0.01)
        self.assertFalse(registry.resolve_authorization_request(
            expired_id, descriptor, args, task_id="task-3",
            session_id="session-1", approved=True,
        ))
        self.assertEqual(registry.authorization_state(expired_id), "expired")

    def test_concurrent_grant_consumption_succeeds_at_most_once(self):
        registry = tool_registry.ToolRegistry()
        descriptor = tool_registry.ToolDescriptor("plugin.execute", "plugin", "system")
        args = {"operation": "build"}
        request_id = registry.request_authorization(
            descriptor, args, task_id="task-1", session_id="session-1"
        )
        self.assertTrue(registry.resolve_authorization_request(
            request_id, descriptor, args, task_id="task-1",
            session_id="session-1", approved=True,
        ))
        barrier = threading.Barrier(8)
        results = []

        def consume():
            barrier.wait(timeout=2)
            results.append(registry.consume_authorization_grant(
                request_id, descriptor, args, task_id="task-1", session_id="session-1"
            ))

        workers = [threading.Thread(target=consume) for _ in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=3)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 7)
