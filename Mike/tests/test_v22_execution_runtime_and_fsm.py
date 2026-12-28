"""Тесты v22 (Этап 1): ExecutionContext, версионируемый AgentProtocol, ToolRuntime и атомарная FSM/идемпотентность ActivityCenter."""
import os
import sys
import tempfile
import threading
import time
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import activity  # noqa: E402
import agent_orchestrator  # noqa: E402
import execution_runtime  # noqa: E402
import tool_registry  # noqa: E402


class TestV22ExecutionRuntimeAndFSM(unittest.TestCase):
    def test_delegation_narrows_permissions_and_blocks_escalation(self):
        with tempfile.TemporaryDirectory() as root:
            sub = os.path.join(root, "sub")
            os.makedirs(sub, exist_ok=True)
            parent = execution_runtime.ExecutionContext(
                mode="code",
                agent_id="orchestrator",
                workspace_root=root,
                allowed_dirs=(root,),
                permission_scope="B",
                allowed_tools=frozenset({"fs.read", "fs.write"}),
                max_delegation_depth=2,
            )

            # Успешное сужение полномочий
            child = parent.delegate(
                recipient="coding",
                permission_scope="A",
                allowed_tools={"fs.read"},
                allowed_dirs=(sub,),
            )
            self.assertEqual(child.parent_task_id, parent.task_id)
            self.assertEqual(child.session_id, parent.session_id)
            self.assertEqual(child.delegation_depth, 1)
            self.assertEqual(child.permission_scope, "A")
            self.assertEqual(child.allowed_tools, frozenset({"fs.read"}))
            self.assertTrue(child.is_path_allowed(os.path.join(sub, "app.py")))

            # Запрет повышения уровня разрешений (B -> C)
            with self.assertRaises(PermissionError):
                parent.delegate(recipient="coding", permission_scope="C")

            # Запрет расширения allowed_tools
            with self.assertRaises(PermissionError):
                parent.delegate(recipient="coding", allowed_tools={"fs.read", "shell.run"})

            # Запрет выхода за разрешённый каталог родителя
            with self.assertRaises(PermissionError):
                parent.delegate(recipient="coding", allowed_dirs=(os.path.dirname(root),))

            # Запрет превышения max_delegation_depth
            grandchild = child.delegate(recipient="verification", permission_scope="A", allowed_tools={"fs.read"})
            self.assertEqual(grandchild.delegation_depth, 2)
            with self.assertRaises(PermissionError):
                grandchild.delegate(recipient="security", permission_scope="A", allowed_tools={"fs.read"})

            # Отмена родителя мгновенно отменяет дочерние контексты
            parent.cancel()
            self.assertTrue(child.is_cancelled())
            self.assertTrue(grandchild.is_cancelled())

    def test_delegation_cannot_grant_directory_without_parent_scope(self):
        with tempfile.TemporaryDirectory() as root:
            parent = execution_runtime.ExecutionContext(
                mode="chat",
                agent_id="orchestrator",
                permission_scope="B",
                allowed_dirs=(),
                workspace_root="",
            )
            with self.assertRaises(PermissionError):
                parent.delegate(
                    recipient="coding",
                    permission_scope="A",
                    allowed_dirs=(root,),
                )
            self.assertFalse(parent.is_path_allowed(root))

    def test_agent_message_protocol_validation(self):
        msg = execution_runtime.AgentMessage(
            goal="Проверить тесты модуля",
            sender="orchestrator",
            recipient="verification",
            allowed_tools=("code.test",),
            permission_scope="A",
        )
        data = msg.to_dict()
        self.assertEqual(data["schema_version"], "1.0")
        self.assertEqual(data["sender"], "orchestrator")
        self.assertEqual(data["recipient"], "verification")

        with self.assertRaises(ValueError):
            execution_runtime.AgentMessage(goal="", sender="orchestrator", recipient="coding")
        with self.assertRaises(ValueError):
            execution_runtime.AgentMessage(goal="test", sender="unknown_role", recipient="coding")

    def test_tool_runtime_enforces_permissions_taint_scope_cancel_and_verify(self):
        reg = tool_registry.ToolRegistry()
        rt = execution_runtime.ToolRuntime(reg)

        read_desc = tool_registry.ToolDescriptor(
            "code.read", "code_agent", "read", title="Чтение файла", auto_approve=True
        )
        write_desc = tool_registry.ToolDescriptor(
            "code.write", "code_agent", "write", title="Запись файла", auto_approve=False
        )
        sys_desc = tool_registry.ToolDescriptor(
            "desktop.exec", "desktop", "system", title="Системная команда", auto_approve=False
        )

        ctx = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="coding",
            permission_scope="B",
            allowed_tools=frozenset({"code.read", "code.write", "desktop.exec"}),
        )

        # 1. Разрешённое чтение выполняется и проходит постусловие
        res_ok = rt.execute(ctx, read_desc, lambda: "hello", verify=lambda v: v == "hello")
        self.assertTrue(res_ok.ok)
        self.assertTrue(res_ok.verified)
        self.assertEqual(res_ok.value, "hello")

        # 2. Запись без explicit_consent блокируется fail-closed через ToolRegistry
        called = []
        res_deny = rt.execute(ctx, write_desc, lambda: called.append(1))
        self.assertFalse(res_deny.ok)
        self.assertEqual(res_deny.status, "confirmation_required")
        self.assertEqual(called, [])

        # 3. Системная команда (уровень C) блокируется контекстом уровня B даже с explicit_consent
        res_lvl = rt.execute(ctx, sys_desc, lambda: called.append(2), explicit_consent=True)
        self.assertFalse(res_lvl.ok)
        self.assertEqual(res_lvl.status, "denied_level")
        self.assertEqual(called, [])

        # 4. Taint-контекст требует явного подтверждения для мутации и разрешает её только с explicit_consent=True
        ctx.mark_tainted("web:example.com")
        res_taint_block = rt.execute(ctx, write_desc, lambda: called.append(3), explicit_consent=False)
        self.assertFalse(res_taint_block.ok)
        self.assertEqual(res_taint_block.status, "confirmation_required")
        res_taint_ok = rt.execute(ctx, write_desc, lambda: "written", explicit_consent=True)
        self.assertTrue(res_taint_ok.ok)

        # 5. Провал постусловия возвращает verification_failed
        res_bad_verify = rt.execute(ctx, read_desc, lambda: "bad", verify=lambda v: v == "expected")
        self.assertFalse(res_bad_verify.ok)
        self.assertEqual(res_bad_verify.status, "verification_failed")

        # 6. Отменённый контекст не запускает обработчик
        ctx.cancel()
        res_cancel = rt.execute(ctx, read_desc, lambda: called.append(4))
        self.assertFalse(res_cancel.ok)
        self.assertEqual(res_cancel.status, "cancelled")
        self.assertEqual(called, [])

    def test_orchestrator_creates_scoped_execution_context(self):
        with tempfile.TemporaryDirectory() as proj:
            orch = agent_orchestrator.AgentOrchestrator(project_root=proj)
            ctx = orch.create_execution_context(mode="code", permission_scope="B", tainted=False)
            self.assertEqual(ctx.agent_id, "orchestrator")
            self.assertTrue(ctx.is_path_allowed(os.path.join(proj, "main.py")))
            self.assertFalse(ctx.is_path_allowed(os.path.dirname(proj)))

    def test_activity_center_atomic_terminal_states_and_idempotency(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "act.db")
            ac = activity.ActivityCenter(db_path=db_path)
            task = ac.create_task("Долгая задача", status="running")
            tid = task["id"]

            # Идемпотентная регистрация побочной операции
            op1 = ac.record_operation(tid, "step1:write_file", status="started")
            self.assertEqual(op1["status"], "started")
            op2 = ac.record_operation(tid, "step1:write_file", status="completed", result_summary="ok")
            self.assertEqual(op2["status"], "completed")

            # После «перезапуска» (новый экземпляр ActivityCenter на ту же БД) запись сохранена
            ac2 = activity.ActivityCenter(db_path=db_path)
            found = ac2.get_operation(tid, "step1:write_file")
            self.assertIsNotNone(found)
            self.assertEqual(found["status"], "completed")

            # Завершаем задачу -> терминальное состояние нельзя откатить в running (в том числе из нескольких потоков)
            ac2.update_task(tid, status="completed", progress=100)
            errors = []

            def try_revert():
                try:
                    for _ in range(10):
                        ac2.update_task(tid, status="running", progress=10)
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=try_revert) for _ in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()

            self.assertEqual(errors, [])
            final_task = ac2.get_task(tid)
            self.assertEqual(final_task["status"], "completed")
            self.assertEqual(final_task["progress"], 100)

            # Просроченный deadline в ExecutionContext
            expired_ctx = execution_runtime.ExecutionContext(deadline=time.time() - 1.0)
            self.assertTrue(expired_ctx.is_expired())


    def test_tool_runtime_rejects_non_boolean_explicit_consent(self):
        registry = tool_registry.ToolRegistry()
        runtime = execution_runtime.ToolRuntime(registry)
        descriptor = tool_registry.ToolDescriptor(
            "code.write", "code_agent", "write", title="Запись файла", auto_approve=False
        )
        ctx = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="coding",
            permission_scope="B",
            allowed_tools=frozenset({"code.write"}),
        )
        calls = []
        for invalid_consent in (None, 0, 1, "true", {"allow": True}, []):
            with self.subTest(explicit_consent=invalid_consent):
                result = runtime.execute(
                    ctx,
                    descriptor,
                    lambda: calls.append("executed"),
                    explicit_consent=invalid_consent,
                )
                self.assertFalse(result.ok)
                self.assertEqual(result.status, "invalid_consent")
        self.assertEqual(calls, [])


    def test_voice_action_preserves_strict_explicit_consent_type(self):
        registry = tool_registry.ToolRegistry()
        runtime = execution_runtime.ToolRuntime(registry)
        ctx = execution_runtime.ExecutionContext(
            mode="voice",
            agent_id="orchestrator",
            permission_scope="B",
            allowed_tools=frozenset({"voice.write"}),
        )
        calls = []
        previous_runtime = execution_runtime.RUNTIME
        execution_runtime.RUNTIME = runtime
        try:
            for invalid_consent in (None, 0, 1, "false", {"allow": True}, []):
                with self.subTest(explicit_consent=invalid_consent):
                    result = execution_runtime.execute_voice_action(
                        "voice.write",
                        lambda: calls.append("executed"),
                        ctx=ctx,
                        explicit_consent=invalid_consent,
                        effect="write",
                    )
                    self.assertFalse(result.ok)
                    self.assertEqual(result.status, "invalid_consent")
            self.assertEqual(calls, [])

            denied = execution_runtime.execute_voice_action(
                "voice.write", lambda: calls.append("executed"),
                ctx=ctx, explicit_consent=False, effect="write",
            )
            self.assertFalse(denied.ok)
            self.assertEqual(denied.status, "confirmation_required")
            self.assertEqual(calls, [])

            granted = execution_runtime.execute_voice_action(
                "voice.write", lambda: calls.append("executed"),
                ctx=ctx, explicit_consent=True, effect="write",
            )
            self.assertTrue(granted.ok)
            self.assertEqual(calls, ["executed"])
        finally:
            execution_runtime.RUNTIME = previous_runtime


if __name__ == "__main__":
    unittest.main()
