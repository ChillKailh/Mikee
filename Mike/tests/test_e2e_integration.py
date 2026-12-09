"""Сквозные интеграционные тесты Mike: чат+проект+память+модель, сетевой тумблер, мультиагент, Chrome и ui.Api."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mike"))

import activity  # noqa: E402
import config  # noqa: E402
import hooks  # noqa: E402
import local_llm  # noqa: E402
import mcp_connectors  # noqa: E402
import workspace_bridge  # noqa: E402
from workspace_store import WorkspaceStore  # noqa: E402


class TestEndToEndIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = WorkspaceStore(os.path.join(self.tmp.name, "ws.db"))
        self.act = activity.ActivityCenter(os.path.join(self.tmp.name, "act.db"))
        self._orig_store = workspace_bridge._STORE
        self._orig_act = workspace_bridge._ACTIVITY
        self._orig_net = getattr(config, "NETWORK_ENABLED", True)
        workspace_bridge._STORE = self.store
        workspace_bridge._ACTIVITY = self.act

    def tearDown(self):
        workspace_bridge._STORE = self._orig_store
        workspace_bridge._ACTIVITY = self._orig_act
        config.NETWORK_ENABLED = self._orig_net
        self.tmp.cleanup()

    def test_build_chat_context_isolation_and_3_level_model_priority(self):
        p1 = self.store.create_project(
            "Проект Альфа",
            instructions="Используй строгую типизацию.",
            model_fast="qwen-fast-proj",
            model_default="qwen-default-proj",
        )
        p2 = self.store.create_project("Проект Бета", instructions="Секретный контекст Беты.")
        self.store.remember("Глобальное предпочтение: краткость.", scope="global")
        self.store.remember("Факт Альфы: порт 8081.", scope="project", scope_id=p1["id"])
        self.store.remember("Факт Беты: порт 9999.", scope="project", scope_id=p2["id"])

        c1 = self.store.create_chat("Чат 1", category="normal", project_id=p1["id"], model_override="manual-chat-model")
        self.store.add_message(c1["id"], "user", "Привет")
        self.store.add_message(c1["id"], "assistant", "Привет! Чем помочь?")
        self.store.add_message(c1["id"], "user", "Какой порт у Альфы?")

        ctx = workspace_bridge.build_chat_context(
            chat_id=c1["id"],
            question="Какой порт у Альфы?",
            attachments_list=[{"name": "notes.txt", "kind": "text", "text_preview": "Порт подтверждён: 8081"}],
        )
        self.assertIn("строгую типизацию", ctx["system_extra"])
        self.assertIn("порт 8081", ctx["system_extra"])
        self.assertNotIn("Секретный контекст Беты", ctx["system_extra"])
        self.assertNotIn("порт 9999", ctx["system_extra"])
        self.assertIn("notes.txt", ctx["attachments_text"])
        self.assertEqual(len(ctx["history"]), 2)
        self.assertEqual(ctx["model_override"], "manual-chat-model")

        # Ручной выбор в чате имеет высший приоритет над проектом и глобальными настройками
        resolved_chat = local_llm.resolve_model(
            "default", project_models=ctx["project_overrides"], chat_model=ctx["model_override"]
        )
        self.assertEqual(resolved_chat, "manual-chat-model")
        # Без ручного выбора в чате побеждает уровень проекта
        resolved_proj = local_llm.resolve_model(
            "default", project_models=ctx["project_overrides"], chat_model=None
        )
        self.assertEqual(resolved_proj, "qwen-default-proj")

    def test_network_toggle_disables_web_search_in_mcp_connectors(self):
        config.NETWORK_ENABLED = False
        self.assertFalse(mcp_connectors.needs_web("какая сегодня погода в Алматы и свежие новости"))
        config.NETWORK_ENABLED = True
        self.assertIsInstance(mcp_connectors.needs_web("свежие новости python"), bool)

    def test_run_multi_agent_tracks_activity_and_hooks(self):
        p = self.store.create_project("Тест-проект", instructions="Отвечай на русском.")
        events = []
        hm = hooks.get_manager()
        hm.register("e2e_ma_hook", "on_multi_agent_done", lambda payload: events.append(payload))
        hid = "e2e_ma_hook"
        try:
            res = workspace_bridge.run_multi_agent(
                "Проанализируй архитектуру и напиши тесты",
                project_id=p["id"],
                model="local-test-model",
                profile="eco",
                runner=lambda role, prompt, model, context: f"{role}:{model}:ok",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["model"], "local-test-model")
            self.assertEqual(res["execution_mode"], "sequential")
            tasks = self.act.list_tasks()
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0]["kind"], "multi_agent")
            self.assertEqual(tasks[0]["status"], "completed")
            self.assertEqual(len(events), 1)
            self.assertTrue(events[0]["ok"])
        finally:
            hm.unregister(hid)

    def test_chrome_bridge_enforces_network_and_session_consent(self):
        config.NETWORK_ENABLED = False
        r1 = workspace_bridge.chrome_open("https://example.com", use_existing_session=False, explicit_consent=False)
        self.assertFalse(r1["ok"])
        self.assertIn("Сетевой доступ", r1["error"])

        config.NETWORK_ENABLED = True
        r2 = workspace_bridge.chrome_open("https://example.com", use_existing_session=True, explicit_consent=False)
        self.assertFalse(r2["ok"])
        self.assertIn("явного разрешения", r2["error"])

        r3 = workspace_bridge.chrome_open("http://127.0.0.1:8080/admin", use_existing_session=False, explicit_consent=False)
        self.assertFalse(r3["ok"])


if __name__ == "__main__":
    unittest.main()
