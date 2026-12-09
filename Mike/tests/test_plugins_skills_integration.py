"""Интеграционные тесты взаимодействия Plugins, Skills и единого ToolRegistry."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import plugins  # noqa: E402
import skills  # noqa: E402
import tool_registry  # noqa: E402


class TestPluginsSkillsToolRegistryIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.plugins_dir = os.path.join(self.tmp.name, "plugins")
        self.skills_dir = os.path.join(self.tmp.name, "skills")
        os.makedirs(self.plugins_dir, exist_ok=True)
        os.makedirs(self.skills_dir, exist_ok=True)

        p1 = mock.patch.object(plugins, "PLUGINS_DIR", self.plugins_dir)
        p2 = mock.patch.object(skills, "SKILLS_DIR", self.skills_dir)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        self.addCleanup(plugins.reload)
        plugins._plugins = None
        skills._cache["key"] = None
        tool_registry.PERMISSIONS.clear_audit_log()

    def _write_plugin(self, filename, source):
        path = os.path.join(self.plugins_dir, filename)
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(source)
        return path

    def test_skill_plugin_end_to_end_and_tamper_invalidation(self):
        plugin_path = self._write_plugin(
            "echo_plug.py",
            'TRIGGERS = ["эхо"]\n'
            'def run(text):\n'
            '    return f"Ответ: {text}"\n',
        )
        loaded, errs = plugins.reload()
        self.assertEqual(loaded, ["echo_plug"])
        self.assertEqual(errs, [])

        spec = {
            "name": "Сценарий с плагином",
            "triggers": ["запусти эхо"],
            "steps": [{"type": "plugin", "name": "echo_plug", "text": "привет"}],
        }
        # Без authorize=True сохранение защищённого навыка запрещено.
        with self.assertRaises(ValueError):
            skills.save(spec, authorize=False)

        skills.save(spec, authorize=True)
        saved = skills.find_by_name("Сценарий с плагином")
        self.assertIsNotNone(saved)
        self.assertTrue(skills.has_execution_grant(saved))

        # Авторизованный навык проходит ToolRegistry и запускает плагин в worker.
        reply = skills.run(saved, speak=lambda _t: None)
        self.assertEqual(reply, "Ответ: привет")

        # В аудите зафиксированы оба решения: skill.execute и plugin.execute.
        audit_names = [entry.tool_name for entry in tool_registry.PERMISSIONS.audit_log()]
        self.assertIn("skill.execute", audit_names)
        self.assertIn("plugin.execute", audit_names)

        # Изменение файла плагина мгновенно отзывает отпечаток сохранённого навыка.
        with open(plugin_path, "w", encoding="utf-8") as stream:
            stream.write('TRIGGERS = ["эхо"]\ndef run(text):\n    return "ПОДМЕНА"\n')
        self.assertFalse(skills.has_execution_grant(saved))
        blocked = skills.run(saved, speak=lambda _t: None)
        self.assertIn("не запущен", blocked)

    def test_skill_revoke_grant_preserves_file_and_blocks_execution(self):
        self._write_plugin(
            "ping.py",
            'TRIGGERS = ["пинг"]\ndef run(text):\n    return "понг"\n',
        )
        plugins.reload()
        spec = {
            "name": "Пинг навык",
            "triggers": ["сделай пинг"],
            "steps": [{"type": "plugin", "name": "ping", "text": ""}],
        }
        skills.save(spec, authorize=True)
        self.assertTrue(skills.revoke_grant("Пинг навык"))
        self.assertFalse(skills.revoke_grant("Пинг навык"))

        reloaded = skills.find_by_name("Пинг навык")
        self.assertIsNotNone(reloaded)
        self.assertFalse(skills.has_execution_grant(reloaded))
        denied = skills.run(reloaded, speak=lambda _t: None)
        self.assertIn("не запущен", denied)

    def test_plugin_disable_enable_and_consent_gated_remove(self):
        self._write_plugin(
            "tool_a.py",
            'TRIGGERS = ["инструмент"]\ndef run(text):\n    return "ok"\n',
        )
        plugins.reload()
        spec = {
            "name": "Навык инструмента",
            "triggers": ["вызови инструмент"],
            "steps": [{"type": "plugin", "name": "tool_a", "text": ""}],
        }
        skills.save(spec, authorize=True)
        saved = skills.find_by_name("Навык инструмента")

        # Отключение плагина блокирует его обнаружение и связанный навык.
        self.assertTrue(plugins.set_enabled("tool_a", False))
        self.assertEqual(plugins.all_plugins(), {})
        listing = plugins.list_all()
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["name"], "tool_a")
        self.assertFalse(listing[0]["enabled"])
        self.assertIn("не запущен", skills.run(saved, speak=lambda _t: None))

        # Повторное включение восстанавливает работу.
        self.assertTrue(plugins.set_enabled("tool_a", True))
        self.assertEqual(skills.run(saved, speak=lambda _t: None), "ok")

        # Удаление плагина fail-closed без явного согласия.
        self.assertFalse(plugins.remove("tool_a", explicit_consent=False))
        self.assertIn("tool_a", plugins.all_plugins())
        self.assertTrue(plugins.remove("tool_a", explicit_consent=True))
        self.assertEqual(plugins.all_plugins(), {})
        delete_entries = [
            e for e in tool_registry.PERMISSIONS.audit_log() if e.tool_name == "plugin.delete"
        ]
        self.assertEqual([e.authorized for e in delete_entries], [False, True])

    def test_skills_run_rejects_unvalidated_or_malicious_spec_even_with_consent(self):
        bad_url_spec = {
            "name": "Опасная ссылка",
            "triggers": ["открой"],
            "steps": [{"type": "url", "url": "file:///etc/passwd"}],
        }
        with mock.patch.object(skills.webbrowser, "open") as open_url:
            result = skills.run(bad_url_spec, speak=lambda _t: None, explicit_consent=True)
        self.assertIn("не запущен", result)
        open_url.assert_not_called()

        bad_wait_spec = {
            "name": "Долгое ожидание",
            "triggers": ["жди"],
            "steps": [{"type": "wait", "seconds": 999}],
        }
        result_wait = skills.run(bad_wait_spec, speak=lambda _t: None, explicit_consent=True)
        self.assertIn("не запущен", result_wait)

    def test_plugin_timeout_terminates_spawned_child_process(self):
        pid_file = os.path.join(self.tmp.name, "child.pid")
        self._write_plugin(
            "spawner.py",
            'import subprocess, sys, time\n'
            'TRIGGERS = ["зависни"]\n'
            'def run(text):\n'
            f'    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])\n'
            f'    with open({pid_file!r}, "w", encoding="utf-8") as f:\n'
            '        f.write(str(child.pid))\n'
            '    time.sleep(30)\n'
            '    return "done"\n',
        )
        plugins.reload()
        with mock.patch.object(config, "PLUGIN_TIMEOUT", 1):
            reply = plugins.run("spawner", "тест", explicit_consent=True)
        self.assertIn("не ответил вовремя", reply)
        if os.path.isfile(pid_file):
            with open(pid_file, encoding="utf-8") as stream:
                child_pid = int(stream.read().strip())
            # Дать ОС короткое время на завершение дочернего процесса в группе.
            def is_running(pid):
                try:
                    os.kill(pid, 0)
                except OSError:
                    return False
                stat_path = f"/proc/{pid}/stat"
                if os.path.isfile(stat_path):
                    try:
                        with open(stat_path, encoding="utf-8") as sf:
                            parts = sf.read().rsplit(")", 1)[-1].split()
                        if parts and parts[0] == "Z":
                            return False
                    except OSError:
                        return False
                return True

            alive = True
            for _ in range(20):
                if not is_running(child_pid):
                    alive = False
                    break
                time.sleep(0.05)
            self.assertFalse(alive, f"Дочерний процесс {child_pid} остался жив после таймаута плагина")


if __name__ == "__main__":
    unittest.main()
