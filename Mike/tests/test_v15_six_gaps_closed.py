"""Тесты закрытия всех 6 интеграционных разрывов Mike v15."""

import os
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import agent_orchestrator
import calendar_store
import hooks
import mcp_connectors
import recording_studio
import study_cards
import telegram_bot
import telegram_bridge


class TestV15SixGapsClosed(unittest.TestCase):
    def test_gap1_telegram_bridge_has_facade_and_send_notification(self):
        bridge = telegram_bridge.get_telegram_bridge()
        self.assertTrue(hasattr(bridge, "send_notification"))
        with tempfile.TemporaryDirectory() as d:
            res = bridge.send_notification(
                "Тест напоминания",
                token_file=os.path.join(d, "no_tok.txt"),
                state_file=os.path.join(d, "no_state.json"),
            )
            self.assertFalse(res["ok"])
            self.assertIn("Токен", res["error"])

    def test_gap2_mcp_connectors_has_public_call_tool(self):
        self.assertTrue(callable(getattr(mcp_connectors, "call_tool", None)))
        res = mcp_connectors.call_tool(
            "missing_srv", "some_tool", {}, explicit_consent=True, mcp_config={},
        )
        self.assertFalse(res["ok"])
        self.assertIn("не настроен", res["error"])

    def test_gap3_workspace_bridge_wires_hooks_to_orchestrator(self):
        with open(os.path.join(MIKE_DIR, "workspace_bridge.py"), "r", encoding="utf-8") as f:
            wb_src = f.read()
        self.assertGreaterEqual(wb_src.count("hook_manager=hooks.get_manager()"), 3)

        hm = hooks.HookManager()
        orch = agent_orchestrator.AgentOrchestrator(project_root=".", hook_manager=hm)
        self.assertIs(orch._hook_manager, hm)

    def test_gap4_recording_studio_lists_conspects_and_ui_has_cards_button(self):
        with tempfile.TemporaryDirectory() as d:
            md_path = os.path.join(d, "2026-12-09_algo.md")
            with open(md_path, "w", encoding="utf-8") as f:
                f.write("# Алгоритмы и структуры данных\n- Бинарный поиск — O(log n)\n")
            items = recording_studio.list_conspects(vault_dir=d)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["title"], "Алгоритмы и структуры данных")

        with open(os.path.join(MIKE_DIR, "ui.html"), "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("recConspectsList", html)
        self.assertIn("createCardsFromConspect", html)

    def test_gap5_telegram_bot_slash_commands_briefing_cal_study(self):
        with tempfile.TemporaryDirectory() as d:
            cal = calendar_store.CalendarStore(db_path=os.path.join(d, "cal.db"))
            cards = study_cards.StudyCardsStore(db_path=os.path.join(d, "cards.db"))

            add_msg = telegram_bot.handle_local_slash_command("/cal 2026-12-10 14:30 Защита лабы", cal_store=cal)
            self.assertIn("Добавлено в календарь", add_msg)
            self.assertIn("Защита лабы", add_msg)

            brief_msg = telegram_bot.handle_local_slash_command("/briefing", cal_store=cal)
            self.assertIn("Утренний брифинг Mike", brief_msg)

            cards.add_card("Что такое GIL?", "Global Interpreter Lock в CPython", deck="Python")
            study_msg = telegram_bot.handle_local_slash_command("/study", cards_store=cards)
            self.assertIn("Что такое GIL?", study_msg)
            self.assertIn("Global Interpreter Lock", study_msg)

            self.assertIsNone(telegram_bot.handle_local_slash_command("обычный вопрос"))

    def test_gap6_ui_has_ide_todo_box_and_checkpoint_picker(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), "r", encoding="utf-8") as f:
            html = f.read()
        for token in ("ideTodoBox", "renderIdeTodo", "ideCheckpointSelect", "refreshIdeCheckpoints"):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
