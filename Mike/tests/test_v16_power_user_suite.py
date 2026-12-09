"""Тесты v16: 6 фич ежедневного удобства + самообучаемый словарик без ИИ."""

from __future__ import annotations

import datetime
import os
import sys
import tempfile
import time
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import calendar_store  # noqa: E402
import crash_fixer  # noqa: E402
import daily_review  # noqa: E402
import no_ai_dict  # noqa: E402
import pattern_learner  # noqa: E402
import repo_map  # noqa: E402
import selection_actions  # noqa: E402
import study_cards  # noqa: E402
import telegram_bot  # noqa: E402
import vision  # noqa: E402
import vram_guard  # noqa: E402


class TestV16PowerUserSuite(unittest.TestCase):
    def test_01_no_ai_dict_and_pattern_promotion(self):
        with tempfile.TemporaryDirectory() as td:
            dfile = os.path.join(td, "no_ai_dict.json")
            pfile = os.path.join(td, "patterns.json")

            cmd = no_ai_dict.parse_inline_command("запомни без ии: мой ip -> 192.168.1.50")
            self.assertEqual(cmd["action"], "add")
            add_res = no_ai_dict.add_entry(cmd["trigger"], cmd["response"], dict_file=dfile)
            self.assertTrue(add_res["ok"])

            hit = no_ai_dict.match("Мой IP?!", dict_file=dfile)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["response"], "192.168.1.50")
            self.assertEqual(hit["hits"], 1)

            # Повторяющийся запрос -> автоперенос в словарик без ИИ
            pattern_learner.record_task("Какое расписание звонков в универе?", last_reply="Первая пара в 08:30.", patterns_file=pfile)
            rec2 = pattern_learner.record_task("Какое расписание звонков в универе?", last_reply="Первая пара в 08:30.", patterns_file=pfile)
            self.assertTrue(rec2["suggested"])
            self.assertTrue(rec2["pattern"]["no_ai_ready"])

            promo = pattern_learner.promote_to_no_ai(rec2["signature"], patterns_file=pfile, dict_file=dfile)
            self.assertTrue(promo["ok"])
            hit2 = no_ai_dict.match("какое расписание звонков в универе", dict_file=dfile)
            self.assertIsNotNone(hit2)
            self.assertEqual(hit2["response"], "Первая пара в 08:30.")

            stats = no_ai_dict.get_stats(dict_file=dfile)
            self.assertEqual(stats["entries_count"], 2)
            self.assertEqual(stats["today_hits"], 2)

            rem = no_ai_dict.remove_entry("мой ip", dict_file=dfile)
            self.assertTrue(rem["ok"])
            self.assertIsNone(no_ai_dict.match("мой ip", dict_file=dfile))

    def test_02_repo_map_and_mike_md(self):
        with tempfile.TemporaryDirectory() as td:
            sample_py = os.path.join(td, "app.py")
            with open(sample_py, "w", encoding="utf-8") as f:
                f.write("class Engine:\n    def start(self):\n        pass\n\ndef run_pipeline(x, y):\n    return x + y\n")

            mk = repo_map.create_default_mike_md(td)
            self.assertTrue(mk["ok"])
            self.assertTrue(mk["created"])

            rm = repo_map.build_repo_map(td)
            self.assertTrue(rm["ok"])
            self.assertIn("app.py", rm["map_text"])
            self.assertIn("class Engine(start)", rm["map_text"])
            self.assertIn("def run_pipeline(x, y)", rm["map_text"])
            self.assertTrue(rm["instructions"]["found"])

            ctx = repo_map.build_agent_context_block(td)
            self.assertIn("MIKE.md", ctx)
            self.assertIn("Карта репозитория", ctx)

    def test_03_crash_fixer_traceback_and_prompt(self):
        ok, _ = crash_fixer.is_safe_command("rm -rf /")
        self.assertFalse(ok)

        with tempfile.TemporaryDirectory() as td:
            bad_py = os.path.join(td, "broken.py")
            with open(bad_py, "w", encoding="utf-8") as f:
                f.write("def boom():\n    return 1 / 0\n\nboom()\n")

            res = crash_fixer.run_project_command(td, f'"{sys.executable}" broken.py', timeout=15)
            self.assertFalse(res["ok"])
            self.assertNotEqual(res["exit_code"], 0)
            self.assertIsNotNone(res["crash"])
            self.assertEqual(res["crash"]["error_type"], "ZeroDivisionError")
            self.assertEqual(res["crash"]["primary_frame"]["line"], 2)

            prompt = crash_fixer.build_fix_prompt(td)
            self.assertIn("ZeroDivisionError", prompt)
            self.assertIn("return 1 / 0", prompt)

    def test_04_selection_actions_all_four(self):
        with tempfile.TemporaryDirectory() as td:
            cal = calendar_store.CalendarStore(db_path=os.path.join(td, "cal.db"))
            cards = study_cards.StudyCardsStore(db_path=os.path.join(td, "cards.db"))

            r_exp = selection_actions.execute_selection_action("explain", "Что такое хеш-таблица?")
            self.assertTrue(r_exp["ok"] and r_exp["needs_llm"])

            r_tr = selection_actions.execute_selection_action("translate", "Dependency injection makes testing easier.")
            self.assertTrue(r_tr["ok"] and r_tr["needs_llm"])
            self.assertIn("на русский", r_tr["prompt"])

            r_card = selection_actions.execute_selection_action(
                "study_card", "Граф — структура данных из вершин и рёбер", cards_store=cards
            )
            self.assertTrue(r_card["ok"] and not r_card["needs_llm"])
            self.assertEqual(cards.stats()["total"], 1)

            r_cal = selection_actions.execute_selection_action(
                "calendar", "2026-12-15 14:30 Защита курсовой", cal_store=cal
            )
            self.assertTrue(r_cal["ok"] and not r_cal["needs_llm"])
            evs = cal.list_events(event_date="2026-12-15")
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["start_time"], "14:30")

    def test_05_vram_guard_snapshot_and_idle_unload(self):
        snap = vram_guard.get_resource_snapshot(force=True)
        self.assertTrue(snap["ok"])
        self.assertIn("vram", snap)
        self.assertIn("ram", snap)

        called = []
        guard = vram_guard.IdleVramUnloader(idle_minutes=5, unload_fn=lambda: (called.append(1) or {"ok": True}))
        vram_guard.touch_activity()
        now = time.time()
        # Пока прошло меньше 5 минут — не выгружаем
        r1 = guard.check_once(now=now + 60)
        self.assertFalse(r1["unloaded"])
        self.assertEqual(len(called), 0)

        # Прошло > 5 минут — выгружаем ровно 1 раз
        r2 = guard.check_once(now=now + 360)
        self.assertTrue(r2["unloaded"])
        self.assertEqual(len(called), 1)

        # Повторный тик без новой активности не дёргает unload повторно
        r3 = guard.check_once(now=now + 720)
        self.assertFalse(r3["unloaded"])
        self.assertEqual(len(called), 1)

    def test_06_daily_review_evening_tick_and_telegram_slash(self):
        with tempfile.TemporaryDirectory() as td:
            cal = calendar_store.CalendarStore(db_path=os.path.join(td, "cal.db"))
            cards = study_cards.StudyCardsStore(db_path=os.path.join(td, "cards.db"))
            dfile = os.path.join(td, "no_ai.json")
            pfile = os.path.join(td, "patterns.json")

            ev = cal.add_event("Сдать лабу по сетям", "2026-12-09", start_time="16:00")
            cal.add_event("Пара: Алгоритмы", "2026-12-10", start_time="10:00")
            cards.add_card("Что такое TCP?", "Протокол с гарантией доставки")

            rev = daily_review.build_evening_review(
                "2026-12-09", cal_store=cal, cards_store=cards, conspects_dir=td, patterns_file=pfile, dict_file=dfile
            )
            self.assertTrue(rev["ok"])
            self.assertIn("Итоги дня (2026-12-09)", rev["text"])
            self.assertIn("Пара: Алгоритмы", rev["text"])

            # Перенос события на завтра
            mv = daily_review.carry_over_events([ev["event"]["id"]], to_date="2026-12-10", cal_store=cal)
            self.assertEqual(mv["moved"], 1)
            self.assertEqual(len(cal.list_events(event_date="2026-12-10")), 2)

            # Telegram /review
            tg_reply = telegram_bot.handle_local_slash_command("/review", cal_store=cal, cards_store=cards)
            self.assertIn("Итоги дня", tg_reply)

            # Вечерний тик сервиса напоминаний в 21:05
            delivered = []
            svc = calendar_store.CalendarReminderService(
                cal, on_notify=lambda t, b: delivered.append((t, b)), briefing_hour=8, evening_hour=21
            )
            tick_res = svc.tick(datetime.datetime(2026, 12, 9, 21, 5))
            self.assertTrue(tick_res["evening_sent"])
            self.assertTrue(any("Вечерний разбор дня" in t for t, _ in delivered))

    def test_07_vision_understand_screen_safe_without_vlm(self):
        res = vision.understand_screen("Что на экране?", capture=False)
        self.assertIn("summary", res)
        self.assertIn("source", res)


    def test_08_issue_watcher_accepts_available_and_reachable(self):
        import issue_watcher
        # Когда Ollama запущена (available=True, даже без ключа reachable) — ошибки ollama_offline быть не должно
        res = issue_watcher.detect_issues(
            ollama_info={"available": True, "models": [{"name": "qwen3.5:9b-q4_K_M"}]},
            resources_info={"ram_pct": 40.0, "vram_pct": 50.0},
            recent_tasks=[],
            chrome_info={},
            catalog_info={},
        )
        ids = [i["id"] for i in res.get("issues", [])]
        self.assertNotIn("ollama_offline", ids)


if __name__ == "__main__":
    unittest.main()
