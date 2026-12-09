"""Тесты локального хранилища чатов, проектов, 3-уровневой памяти, вложений и иерархии Ollama."""
import base64
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import attachments  # noqa: E402
import local_llm  # noqa: E402
from workspace_store import WorkspaceStore  # noqa: E402


class TestWorkspaceStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "workspace.db")
        self.store = WorkspaceStore(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_integrity_and_migration(self):
        info = self.store.check_integrity()
        self.assertTrue(info["ok"])
        self.assertGreaterEqual(info["schema_version"], 1)

    def test_chats_crud_branching_and_search(self):
        c1 = self.store.create_chat("Первый чат", category="normal")
        c2 = self.store.create_chat("Код-сессия", category="coding", model_override="qwen3.5:9b-q4_K_M", mode="deep")
        m1 = self.store.add_message(c1["id"], "user", "Привет, Mike!")
        m2 = self.store.add_message(c1["id"], "assistant", "Слушаю вас.")
        self.store.add_message(c1["id"], "user", "Третье сообщение")

        self.store.edit_message(m1["id"], "Привет, Mike! Обновлённый вопрос.")
        msgs = self.store.get_messages(c1["id"])
        self.assertEqual(msgs[0]["content"], "Привет, Mike! Обновлённый вопрос.")
        self.assertIsNotNone(msgs[0]["edited_at"])

        # Ветвление от m2 должно сохранить только первые 2 сообщения
        branch = self.store.branch_chat_from(c1["id"], m2["id"])
        self.assertIsNotNone(branch)
        self.assertEqual(len(self.store.get_messages(branch["id"])), 2)

        # Закрепление, архивация, поиск, экспорт
        self.store.update_chat(c2["id"], pinned=True)
        coding = self.store.list_chats(category="coding")
        self.assertEqual(len(coding), 1)
        self.assertEqual(coding[0]["model_override"], "qwen3.5:9b-q4_K_M")

        hits = self.store.search_messages("Обновлённый")
        self.assertTrue(any(h["chat_id"] == c1["id"] for h in hits))

        md = self.store.export_chat(c1["id"], fmt="markdown")
        self.assertIn("# Первый чат", md)
        self.assertIn("Слушаю вас.", md)

        # Восстановление после перезапуска
        reopened = WorkspaceStore(self.db_path)
        self.assertEqual(reopened.get_chat(c2["id"])["model_override"], "qwen3.5:9b-q4_K_M")

    def test_projects_isolation_and_3_level_memory(self):
        proj_dir = os.path.join(self.tmp.name, "my_proj")
        os.makedirs(proj_dir)
        with open(os.path.join(proj_dir, "main.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

        p1 = self.store.create_project("Альфа", description="Тест", folder_path=proj_dir, instructions="Пиши тесты", model_deep="custom:9b")
        p2 = self.store.create_project("Бета", description="Изолированный")

        tree = self.store.get_project_tree(p1["id"])
        self.assertEqual([e["path"] for e in tree], ["main.py"])

        chat_p1 = self.store.create_chat("Чат Альфы", category="coding", project_id=p1["id"])
        self.store.add_project_document(p1["id"], "Spec.md", content_preview="Требования")

        # 3 уровня памяти + дедупликация + строгая изоляция проектов
        self.store.remember("Люблю Python", scope="global")
        self.store.remember("люблю   python ", scope="global")  # дубликат не должен плодиться
        self.store.remember("Секрет проекта Альфа", scope="project", scope_id=p1["id"])
        self.store.remember("Секрет проекта Бета", scope="project", scope_id=p2["id"])
        self.store.remember("Временный факт чата", scope="chat", scope_id=chat_p1["id"])

        self.assertEqual(len(self.store.list_memory(scope="global", scope_id="")), 1)
        ctx1 = self.store.get_memory_context(project_id=p1["id"], chat_id=chat_p1["id"])
        self.assertIn("люблю", ctx1.lower())
        self.assertIn("Секрет проекта Альфа", ctx1)
        self.assertIn("Временный факт чата", ctx1)
        self.assertNotIn("Секрет проекта Бета", ctx1)

        ctx2 = self.store.get_memory_context(project_id=p2["id"])
        self.assertIn("Секрет проекта Бета", ctx2)
        self.assertNotIn("Секрет проекта Альфа", ctx2)

    def test_manual_backup_export_and_import(self):
        p = self.store.create_project("Бэкап-проект")
        c = self.store.create_chat("Бэкап-чат", project_id=p["id"])
        self.store.add_message(c["id"], "user", "Сообщение для бэкапа")
        self.store.remember("Факт бэкапа", scope="global")

        bundle_path = os.path.join(self.tmp.name, "backup.json")
        res = self.store.export_bundle(bundle_path)
        self.assertTrue(res["ok"])
        self.assertEqual(res["counts"]["messages"], 1)

        other_store = WorkspaceStore(os.path.join(self.tmp.name, "restored.db"))
        imp = other_store.import_bundle(bundle_path)
        self.assertTrue(imp["ok"])
        self.assertEqual(len(other_store.list_projects()), 1)
        self.assertEqual(len(other_store.list_memory(scope="global")), 1)
        self.assertEqual(other_store.get_messages(c["id"])[0]["content"], "Сообщение для бэкапа")

    def test_ollama_3_level_hierarchy_and_no_auto_pull(self):
        self.assertEqual(
            local_llm.resolve_model(
                "deep",
                chat_model="manual:7b",
                project_models={"deep": "proj:9b"},
                global_models={"deep": "glob:9b"},
            ),
            "manual:7b",
        )
        self.assertEqual(
            local_llm.resolve_model("deep", project_models={"deep": "proj:9b"}, global_models={"deep": "glob:9b"}),
            "proj:9b",
        )
        self.assertEqual(
            local_llm.resolve_model("deep", global_models={"deep": "glob:9b"}),
            "glob:9b",
        )
        with mock.patch.object(local_llm, "list_models_detailed", side_effect=local_llm.LocalModelError("offline")):
            status = local_llm.check_ollama_status()
            self.assertFalse(status["available"])
            self.assertFalse(status["auto_download"])
            self.assertIn("ollama.com", status["install_url"])

    def test_attachments_csv_zip_text_xlsx_and_clipboard(self):
        csv_p = os.path.join(self.tmp.name, "data.csv")
        with open(csv_p, "w", encoding="utf-8") as f:
            f.write("name,score\nMike,100\n")
        res_csv = attachments.inspect_attachment(csv_p)
        self.assertTrue(res_csv["ok"])
        self.assertEqual(res_csv["kind"], "csv")
        self.assertIn("Mike | 100", res_csv["preview_text"])

        zip_p = os.path.join(self.tmp.name, "pack.zip")
        with zipfile.ZipFile(zip_p, "w") as zf:
            zf.writestr("hello.txt", "world")
        res_zip = attachments.inspect_attachment(zip_p)
        self.assertTrue(res_zip["ok"])
        self.assertEqual(res_zip["kind"], "archive")
        self.assertIn("hello.txt", res_zip["preview_text"])

        # Валидный 1x1 PNG из буфера обмена
        png_1x1 = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode("ascii")
        clip = attachments.inspect_clipboard_image(f"data:image/png;base64,{png_1x1}", save_dir=self.tmp.name)
        self.assertTrue(clip["ok"])
        self.assertTrue(os.path.isfile(clip["path"]))


if __name__ == "__main__":
    unittest.main()
