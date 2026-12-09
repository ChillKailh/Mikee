"""Regression tests for safe Knowledge Base folder-source synchronization."""
import os
import sys
import tempfile
import unittest
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import knowledge  # noqa: E402


class RecordingKB:
    def __init__(self):
        self.calls = []

    def sync_source(self, source, docs):
        self.calls.append((source, docs))
        return 0


class TestFolderConfigLoading(unittest.TestCase):
    def test_unreadable_or_invalid_config_is_not_an_empty_config(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "missing.json")
            malformed = os.path.join(directory, "malformed.json")
            with open(malformed, "w", encoding="utf-8") as stream:
                stream.write("{")
            self.assertIsNone(knowledge.load_folders_config(missing))
            self.assertIsNone(knowledge.load_folders_config(malformed))

    def test_valid_empty_config_remains_an_explicit_empty_list(self):
        with tempfile.TemporaryDirectory() as directory:
            config = os.path.join(directory, "folders.json")
            with open(config, "w", encoding="utf-8") as stream:
                stream.write("[]")
            self.assertEqual(knowledge.load_folders_config(config), [])


class TestKnowledgeServiceFolderSync(unittest.TestCase):
    def _service(self):
        service = knowledge.Service("memory.json", "notes.md", "history.json", project_dirs=lambda: [])
        service.kb = RecordingKB()
        return service

    def _stub_non_file_sources(self):
        patches = [
            mock.patch.object(knowledge, "memory_docs", return_value=[]),
            mock.patch.object(knowledge, "_lines_docs", return_value=[]),
            mock.patch.object(knowledge, "history_docs", return_value=[]),
            mock.patch.object(knowledge, "file_docs", return_value=[]),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_unavailable_folder_config_skips_destructive_file_sync(self):
        self._stub_non_file_sources()
        service = self._service()
        with mock.patch.object(knowledge, "load_folders_config", return_value=None):
            service.sync(full=True)
        self.assertNotIn("files", [source for source, _ in service.kb.calls])

    def test_valid_empty_folder_config_runs_complete_empty_file_sync(self):
        self._stub_non_file_sources()
        service = self._service()
        with mock.patch.object(knowledge, "load_folders_config", return_value=[]):
            service.sync(full=True)
        file_calls = [(source, docs) for source, docs in service.kb.calls if source == "files"]
        self.assertEqual(file_calls, [("files", [])])


class TestKnowledgeSQLiteFolderSyncEndToEnd(unittest.TestCase):
    def test_real_sqlite_index_preserved_on_invalid_config_and_cleared_on_valid_empty(self):
        import json
        import numpy as np

        def fake_embed(texts, query=False):
            return np.array([[1.0, 0.0, 0.0, 0.0] for _ in texts], dtype=np.float32)

        with tempfile.TemporaryDirectory() as directory:
            docs_dir = os.path.join(directory, "docs")
            os.makedirs(docs_dir, exist_ok=True)
            note_path = os.path.join(docs_dir, "plan.txt")
            with open(note_path, "w", encoding="utf-8") as stream:
                stream.write("Уникальный маркер базы знаний для проверки сохранности SQLite.")

            folders_file = os.path.join(directory, "knowledge_folders.json")
            with open(folders_file, "w", encoding="utf-8") as stream:
                json.dump([docs_dir], stream, ensure_ascii=False)

            kb = knowledge.KB(path=os.path.join(directory, "knowledge.db"), embed=fake_embed, dim=4)
            try:
                service = knowledge.Service(
                    os.path.join(directory, "memory.json"),
                    os.path.join(directory, "notes.md"),
                    os.path.join(directory, "history.json"),
                    project_dirs=lambda: [],
                )
                service.kb = kb
                service.ready.set()

                with mock.patch.object(knowledge, "FOLDERS_FILE", folders_file),                  mock.patch.object(knowledge, "KB_NOTES_FILE", os.path.join(directory, "kb.md")):
                    service.sync(full=True)
                    self.assertEqual(kb.stats()["by_source"].get("files"), 1)
                    hits = kb.search("маркер", k=5, sources=("files",))
                    self.assertEqual(len(hits), 1)

                    # Повреждённая конфигурация не должна удалять производный SQLite-индекс.
                    with open(folders_file, "w", encoding="utf-8") as stream:
                        stream.write("{broken json")
                    service.sync(full=True)
                    self.assertEqual(kb.stats()["by_source"].get("files"), 1)
                    self.assertEqual(len(kb.search("маркер", k=5, sources=("files",))), 1)

                    # Отсутствующий файл конфигурации также сохраняет прежний индекс.
                    os.remove(folders_file)
                    service.sync(full=True)
                    self.assertEqual(kb.stats()["by_source"].get("files"), 1)

                    # Валидный пустой список явно удаляет ранее индексированные файлы.
                    with open(folders_file, "w", encoding="utf-8") as stream:
                        stream.write("[]")
                    service.sync(full=True)
                    self.assertNotIn("files", kb.stats()["by_source"])
                    self.assertEqual(kb.search("маркер", k=5, sources=("files",)), [])
            finally:
                kb.close()

if __name__ == "__main__":
    unittest.main()
