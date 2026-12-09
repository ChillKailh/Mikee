"""Тесты Windows UI Automation (UIA), политики безопасности и временной передачи управления ControlHandoff."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))

import computer_control
import workspace_bridge


class TestControlHandoffAndUIA(unittest.TestCase):
    def setUp(self):
        self.handoff = computer_control.get_handoff()
        self.handoff.bind_ui(None, None)
        self.handoff.finish()

    def tearDown(self):
        self.handoff.bind_ui(None, None)
        self.handoff.finish()

    def test_handoff_lifecycle_and_ui_callbacks(self):
        events = []
        self.handoff.bind_ui(
            on_show=lambda app, reason: events.append(("show", app, reason)),
            on_clear=lambda: events.append(("clear",)),
        )
        with self.handoff.session("Notepad", "Ввод заметки"):
            self.assertTrue(self.handoff.is_active())
            st = self.handoff.status()
            self.assertEqual(st["target_app"], "Notepad")
            self.assertEqual(st["reason"], "Ввод заметки")
        self.assertFalse(self.handoff.is_active())
        self.assertEqual(events[0], ("show", "Notepad", "Ввод заметки"))
        self.assertEqual(events[-1], ("clear",))

    def test_handoff_cancel_clears_immediately(self):
        cleared = []
        self.handoff.bind_ui(on_show=lambda a, r: None, on_clear=lambda: cleared.append(True))
        self.handoff.begin("Chrome", "Клик")
        self.assertTrue(self.handoff.is_active())
        snap = workspace_bridge.handoff_cancel("Нажата кнопка Стоп")
        self.assertFalse(snap["active"])
        self.assertTrue(snap["cancelled"])
        self.assertTrue(len(cleared) >= 1)

    def test_handoff_clears_on_exception(self):
        cleared = []
        self.handoff.bind_ui(on_show=lambda a, r: None, on_clear=lambda: cleared.append(True))
        with self.assertRaises(RuntimeError):
            with self.handoff.session("Calc", "Тест"):
                raise RuntimeError("boom")
        self.assertFalse(self.handoff.is_active())
        self.assertEqual(len(cleared), 1)

    def test_uia_policy_tiers_and_fail_closed(self):
        # normal
        self.assertTrue(computer_control.evaluate_computer_action("uia_inspect")["allowed"])
        # work: requires consent or work_grant
        self.assertFalse(computer_control.evaluate_computer_action("uia_click")["allowed"])
        self.assertTrue(computer_control.evaluate_computer_action("uia_click", work_grant=True)["allowed"])
        self.assertTrue(computer_control.evaluate_computer_action("uia_set_text", explicit_consent=True)["allowed"])
        # critical: work_grant alone is NOT enough
        self.assertFalse(computer_control.evaluate_computer_action("delete_data", work_grant=True)["allowed"])
        self.assertTrue(computer_control.evaluate_computer_action("delete_data", explicit_consent=True)["allowed"])

        # Without consent, uia_click_control / uia_set_text must fail closed without invoking PowerShell
        with mock.patch("computer_control._run_uia_powershell") as mock_ps:
            r1 = computer_control.uia_click_control("OK", window_title="Dialog", explicit_consent=False)
            r2 = computer_control.uia_set_text("Search", "hello", window_title="App", explicit_consent=False)
            self.assertFalse(r1["ok"])
            self.assertTrue(r1["requires_confirmation"])
            self.assertFalse(r2["ok"])
            self.assertTrue(r2["requires_confirmation"])
            mock_ps.assert_not_called()

    def test_uia_windows_powershell_env_isolation_and_handoff(self):
        fake_proc = mock.Mock(
            returncode=0,
            stdout=json.dumps({"ok": True, "pattern": "Value", "name": "Поле"}),
            stderr="",
        )
        events = []
        self.handoff.bind_ui(
            on_show=lambda app, reason: events.append(("show", app)),
            on_clear=lambda: events.append(("clear",)),
        )
        dangerous_input = "'; Start-Process calc.exe; #"
        with mock.patch.object(computer_control.sys, "platform", "win32"):
            with mock.patch("computer_control.subprocess.run", return_value=fake_proc) as mock_run:
                res = computer_control.uia_set_text(
                    "Поле",
                    dangerous_input,
                    window_title="Блокнот",
                    explicit_consent=True,
                )
        self.assertTrue(res["ok"])
        self.assertEqual(res["pattern"], "Value")
        # Проверяем, что опасный ввод передан строго через env, а не в тело скрипта
        args, kwargs = mock_run.call_args
        cmd_script = args[0][-1]
        self.assertNotIn("Start-Process calc.exe", cmd_script)
        self.assertEqual(kwargs["env"]["MIKE_UIA_TEXT"], dangerous_input)
        # И что handoff был показан и убран
        self.assertEqual(events, [("show", "Блокнот"), ("clear",)])


if __name__ == "__main__":
    unittest.main()
