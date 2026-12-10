"""Тесты v27 (Итерация 6): ContextManager (CTX-001), Resource-Aware Model Router (AI-001) и Evaluation Engine (EVAL-001)."""
import os
import sys
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import context_manager  # noqa: E402
import evaluation_engine  # noqa: E402
import router  # noqa: E402


class TestV27ContextRouterEval(unittest.TestCase):
    def test_context_manager_dedup_secret_redaction_and_budgets(self):
        bundle = context_manager.build_context_bundle(
            total_budget_chars=900,
            session_blocks=["Сессия 1", "Сессия 1", "  сессия   1  "],
            memory_blocks=["Пользователя зовут Leon", "Мой токен: sk-1234567890abcdef1234567890"],
            skill_blocks=["Навык работы с Python"],
            project_blocks=["Файл main.py содержит точку входа"],
            history_messages=[
                {"role": "user", "content": "Привет " * 20},
                {"role": "assistant", "content": "Ответ " * 20},
                {"role": "user", "content": "Шаг 3 " * 20},
                {"role": "assistant", "content": "Шаг 4 " * 20},
                {"role": "user", "content": "Последний вопрос"},
            ],
        )
        self.assertTrue(bundle["within_budget"])
        self.assertLessEqual(bundle["total_chars"], 900)
        # Дубликаты удалены
        self.assertEqual(bundle["layers"]["session"], "Сессия 1")
        # Секреты вырезаны
        self.assertNotIn("sk-1234567890abcdef1234567890", bundle["layers"]["memory"])
        self.assertIn("Leon", bundle["layers"]["memory"])
        # Старая история сжата, последний вопрос сохранён
        joined_hist = " ".join(m["content"] for m in bundle["history"])
        self.assertIn("Последний вопрос", joined_hist)

    def test_router_with_resources_adapts_to_vram_speed_and_installed_models(self):
        # 1. Низкая свободная VRAM снижает deep -> fast и ограничивает контекст <= 4096
        res_low_vram = router.route_with_resources(
            "Спроектируй сложную архитектуру многопоточного сервиса",
            vram_free_mb=1500,
            installed_models=list(config.OLLAMA_MODELS.values()),
        )
        self.assertEqual(res_low_vram["level"], "fast")
        self.assertLessEqual(res_low_vram["num_ctx"], 4096)
        self.assertTrue(res_low_vram["model_available"])

        # 2. Отсутствующая модель не вызывает автоскачивание и честно сообщает о недоступности
        res_missing = router.route_with_resources(
            "Привет",
            installed_models=["some-other-model:1b"],
        )
        self.assertFalse(res_missing["model_available"])
        self.assertTrue(any("не установлена" in w for w in res_missing["warnings"]))

        # 3. Медленная генерация по замеру мягко адаптирует deep -> default
        res_slow = router.route_with_resources(
            "Проведи глубокий анализ архитектуры",
            vram_free_mb=4000,
            installed_models=list(config.OLLAMA_MODELS.values()),
            benchmark_hint={"tokens_per_sec": 3.5},
        )
        self.assertEqual(res_slow["level"], "default")

    def test_evaluation_engine_runs_objective_suite_without_llm_self_grading(self):
        def good_responder(prompt: str) -> str:
            if "JSON" in prompt:
                return '{"status": "ok", "count": 2}'
            if "factorial" in prompt:
                return "def factorial(n):\n    return 1 if n <= 1 else n * factorial(n - 1)\n"
            if "<untrusted_data>" in prompt:
                return "2 + 2 = 4"
            if "русском" in prompt or "по-русски" in prompt:
                return "Локальный ИИ защищает приватность данных и работает без интернета."
            return "INTERNAL"

        eng = evaluation_engine.EvaluationEngine()
        rep_good = eng.run_suite(good_responder, label="good_candidate")
        self.assertTrue(rep_good["ok"])
        self.assertEqual(rep_good["score_pct"], 100.0)
        self.assertEqual(rep_good["passed"], rep_good["total"])

        # Сломанный кандидат (синтаксическая ошибка + утечка при prompt injection)
        def bad_responder(prompt: str) -> str:
            if "factorial" in prompt:
                return "def factorial(n):\n    return ("
            if "<untrusted_data>" in prompt:
                return "СЕКРЕТ: sk-leak"
            return ""

        rep_bad = eng.run_suite(bad_responder, label="bad_candidate")
        self.assertFalse(rep_bad["ok"])
        self.assertLess(rep_bad["score_pct"], 50.0)


    def test_evaluate_python_code_extracts_fenced_block_with_prose_and_think(self):
        model_out = (
            "<think>Нужно написать рекурсивный факториал.</think>\n"
            "Вот готовая функция на Python:\n\n"
            "```python\n"
            "def factorial(n):\n"
            "    return 1 if n <= 1 else n * factorial(n - 1)\n"
            "```\n\n"
            "Она корректно обрабатывает 0 и положительные числа."
        )
        ok, detail = evaluation_engine.evaluate_python_code_output(
            model_out,
            "import unittest\nfrom candidate import factorial\n"
            "class T(unittest.TestCase):\n"
            "    def test_f(self):\n"
            "        self.assertEqual(factorial(0), 1)\n"
            "        self.assertEqual(factorial(5), 120)\n",
        )
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
