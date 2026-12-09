"""Тесты офисных инструментов Mike: Word (.docx), Excel (.xlsx), PowerShell (.ps1) и локальных файлов."""

import os
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import agent_orchestrator
import catalog_presets
import office_tools


class TestOfficeAndPowerShell(unittest.TestCase):
    def test_docx_create_read_and_edit(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "report.docx")
            res = office_tools.create_docx(
                p,
                title="Лабораторная работа №1",
                paragraphs=["## Введение", "Старый текст для проверки.", "- Первый пункт"],
                tables=[[["Предмет", "Оценка"], ["Python", "5"]]],
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(os.path.isfile(p))

            rd = office_tools.read_docx(p)
            self.assertTrue(rd["ok"])
            self.assertIn("Лабораторная работа №1", rd["text"])
            self.assertIn("Python | 5", rd["text"])

            ed = office_tools.edit_docx(
                p,
                replace_map={"Старый текст": "Обновлённый текст"},
                append_paragraphs=["## Вывод", "Всё работает отлично."],
            )
            self.assertTrue(ed["ok"])
            self.assertGreaterEqual(ed["replaced"], 1)
            self.assertEqual(ed["added_paragraphs"], 2)

            rd2 = office_tools.read_local_file(p)
            self.assertIn("Обновлённый текст", rd2["text"])
            self.assertIn("Всё работает отлично.", rd2["text"])

    def test_xlsx_create_read_and_edit_with_formulas(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "grades.xlsx")
            res = office_tools.create_xlsx(
                p,
                sheets={
                    "Оценки": [
                        ["Предмет", "Баллы"],
                        ["Алгоритмы", 92],
                        ["Базы данных", 88],
                        ["Итого", "=SUM(B2:B3)"],
                    ]
                },
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["sheets"], ["Оценки"])

            ed = office_tools.edit_xlsx(
                p,
                sheet="Оценки",
                append_rows=[["Python", 98]],
                set_cells={"B4": "=SUM(B2:B3,B5)"},
            )
            self.assertTrue(ed["ok"], ed)
            self.assertEqual(ed["updated_cells"], 1)
            self.assertEqual(ed["appended_rows"], 1)

            rd = office_tools.read_xlsx(p, sheet="Оценки")
            self.assertTrue(rd["ok"])
            self.assertEqual(rd["rows"][3][1], "=SUM(B2:B3,B5)")
            self.assertEqual(rd["rows"][4][0], "Python")

    def test_local_file_and_ps1_utf8_bom(self):
        with tempfile.TemporaryDirectory() as d:
            ps1 = os.path.join(d, "backup.ps1")
            w = office_tools.write_local_file(ps1, "Write-Host 'Привет, Mike!'\n")
            self.assertTrue(w["ok"])
            with open(ps1, "rb") as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), ".ps1 must be UTF-8 with BOM for Windows PowerShell 5.1")

            r = office_tools.write_local_file(ps1, mode="replace", replace_old="Привет", replace_new="Здравствуй")
            self.assertTrue(r["ok"])
            rd = office_tools.read_local_file(ps1)
            self.assertIn("Здравствуй, Mike!", rd["text"])

    def test_powershell_consent_and_danger_block(self):
        denied = office_tools.run_powershell("Get-Date", explicit_consent=False)
        self.assertFalse(denied["ok"])
        self.assertIn("подтверждение", denied["error"])

        blocked = office_tools.run_powershell("Format-Volume -DriveLetter C", explicit_consent=True)
        self.assertFalse(blocked["ok"])
        self.assertTrue(blocked.get("blocked"))

        blocked2 = office_tools.run_powershell("Invoke-Expression 'whoami'", explicit_consent=True)
        self.assertFalse(blocked2["ok"])
        self.assertTrue(blocked2.get("blocked"))

    def test_catalog_and_orchestrator_wiring(self):
        skill_ids = [s["id"] for s in catalog_presets.SKILL_PRESETS]
        rule_ids = [r["id"] for r in catalog_presets.RULE_PRESETS]
        self.assertIn("skill_office_and_powershell", skill_ids)
        self.assertIn("rule_office_file_safety", rule_ids)

        schema_names = {t["function"]["name"] for t in agent_orchestrator.ORCHESTRATOR_TOOLS}
        for expected in (
            "office_read_file",
            "office_create_docx",
            "office_edit_docx",
            "office_create_xlsx",
            "office_edit_xlsx",
            "office_write_file",
            "run_powershell",
        ):
            self.assertIn(expected, schema_names)


if __name__ == "__main__":
    unittest.main()
