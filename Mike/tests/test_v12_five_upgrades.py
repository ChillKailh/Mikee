"""Тесты всех 5 улучшений Mike v12: единый UI + скриншот, живой календарь, учёба SM-2, Git Worktree/Diff, рефакторинг."""

import datetime
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import calendar_store
import git_worktree
import mike_doc_ops
import mike_tg_photo
import study_cards
import vision


class TestStage1DesignAndScreenshot(unittest.TestCase):
    def test_quick_and_overlay_use_claude_palette(self):
        for fname in ("quick.html", "overlay.html"):
            with open(os.path.join(MIKE_DIR, fname), "r", encoding="utf-8") as f:
                html = f.read()
            self.assertIn("#20201f", html, f"{fname} should use warm Claude dark background")
            self.assertIn("#d97757", html, f"{fname} should use terracotta Claude accent")
            self.assertNotIn("#3fe0ff", html, f"{fname} should not keep old neon blue")

    def test_prune_old_screenshots(self):
        with tempfile.TemporaryDirectory() as d:
            old_f = os.path.join(d, "old.png")
            new_f = os.path.join(d, "new.png")
            with open(old_f, "wb") as f:
                f.write(b"png")
            with open(new_f, "wb") as f:
                f.write(b"png")
            old_ts = time.time() - 5 * 86400
            os.utime(old_f, (old_ts, old_ts))
            removed = vision._prune_old_screenshots(d, max_age_days=3)
            self.assertEqual(removed, 1)
            self.assertFalse(os.path.exists(old_f))
            self.assertTrue(os.path.exists(new_f))


class TestStage2LivingCalendar(unittest.TestCase):
    def test_recurring_even_and_odd_weeks(self):
        with tempfile.TemporaryDirectory() as d:
            st = calendar_store.CalendarStore(db_path=os.path.join(d, "cal.db"))
            # 2026-12-07 is Monday of ISO week 50 (even)
            res = st.add_event("Алгоритмы", "2026-12-07", start_time="09:00", recurrence_rule="even_week")
            self.assertTrue(res["ok"])
            # Same day (week 50, even) -> occurs
            evs_w50 = st.list_events(event_date="2026-12-07")
            self.assertEqual(len(evs_w50), 1)
            self.assertTrue(evs_w50[0]["is_recurring"])
            # Next Monday 2026-12-14 (week 51, odd) -> does NOT occur
            evs_w51 = st.list_events(event_date="2026-12-14")
            self.assertEqual(len(evs_w51), 0)
            # Monday 2026-12-21 (week 52, even) -> occurs again!
            evs_w52 = st.list_events(event_date="2026-12-21")
            self.assertEqual(len(evs_w52), 1)

    def test_ics_export_and_import_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            st1 = calendar_store.CalendarStore(db_path=os.path.join(d, "cal1.db"))
            st1.add_event("Пара по Python", "2026-12-09", start_time="10:30", end_time="12:00",
                          description="Кабинет 305", recurrence_rule="weekly")
            ics = st1.export_ics()
            self.assertIn("BEGIN:VCALENDAR", ics)
            self.assertIn("SUMMARY:Пара по Python", ics)
            self.assertIn("RRULE:FREQ=WEEKLY", ics)

            st2 = calendar_store.CalendarStore(db_path=os.path.join(d, "cal2.db"))
            imp = st2.import_ics(ics)
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["imported"], 1)
            ev = st2.list_events()[0]
            self.assertEqual(ev["title"], "Пара по Python")
            self.assertEqual(ev["start_time"], "10:30")
            self.assertEqual(ev["recurrence_rule"], "weekly")

    def test_morning_briefing_and_reminder_service_dedup(self):
        with tempfile.TemporaryDirectory() as d:
            st = calendar_store.CalendarStore(db_path=os.path.join(d, "cal.db"))
            st.add_event("Защита лабы", "2026-12-09", start_time="09:00", remind_minutes_before=30)
            st.add_pending_event("Консультация", "2026-12-10", start_time="14:00")

            brief = st.build_morning_briefing("2026-12-09")
            self.assertTrue(brief["ok"])
            self.assertEqual(brief["today_count"], 1)
            self.assertEqual(brief["pending_count"], 1)
            self.assertIn("Защита лабы", brief["text"])

            delivered = []
            svc = calendar_store.CalendarReminderService(
                st, on_notify=lambda title, body: delivered.append((title, body)), briefing_hour=8
            )
            now = datetime.datetime(2026, 12, 9, 8, 45)
            r1 = svc.tick(now_dt=now)
            self.assertEqual(r1["reminders_sent"], 1)
            self.assertTrue(r1["briefing_sent"])

            # Second tick same morning -> no duplicates!
            r2 = svc.tick(now_dt=now + datetime.timedelta(minutes=5))
            self.assertEqual(r2["reminders_sent"], 0)
            self.assertFalse(r2["briefing_sent"])


class TestStage3StudyCardsAndKnowledge(unittest.TestCase):
    def test_sm2_spaced_repetition_and_generation(self):
        with tempfile.TemporaryDirectory() as d:
            st = study_cards.StudyCardsStore(db_path=os.path.join(d, "cards.db"))
            md = (
                "# Алгоритмы\n"
                "- Бинарный поиск — алгоритм поиска в отсортированном массиве за O(log n).\n"
                "- Хеш-таблица: структура данных для доступа по ключу за O(1) в среднем.\n"
            )
            gen = study_cards.generate_cards_from_text(md, deck="Алгоритмы", use_llm=False, store=st)
            self.assertTrue(gen["ok"])
            self.assertEqual(gen["created"], 2)

            cid = gen["cards"][0]["id"]
            r1 = st.review_card(cid, 4)  # first rep -> 1 day
            self.assertEqual(r1["interval_days"], 1)
            r2 = st.review_card(cid, 4)  # second rep -> 6 days
            self.assertEqual(r2["interval_days"], 6)
            r3 = st.review_card(cid, 1)  # forgot -> reset to 1 day
            self.assertEqual(r3["interval_days"], 1)
            self.assertEqual(r3["reps"], 0)

            stats = st.stats()
            self.assertEqual(stats["total"], 2)

    def test_knowledge_includes_conspects_source(self):
        with open(os.path.join(MIKE_DIR, "knowledge.py"), "r", encoding="utf-8") as f:
            kb_src = f.read()
        self.assertIn('sync_source("conspects"', kb_src)
        self.assertIn('"conspects"', kb_src)


class TestStage4GitWorktreeAndVisualDiff(unittest.TestCase):
    def test_worktree_lifecycle_and_diff(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-b", "dev"], cwd=d, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@mike.local"], cwd=d, check=True)
            subprocess.run(["git", "config", "user.name", "Mike Test"], cwd=d, check=True)
            with open(os.path.join(d, "hello.py"), "w", encoding="utf-8") as f:
                f.write("print('v1')\n")
            subprocess.run(["git", "add", "."], cwd=d, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=d, check=True, capture_output=True)

            wt = git_worktree.create_worktree(d, "refactor-hello")
            self.assertTrue(wt["ok"], wt)
            self.assertTrue(os.path.isdir(wt["path"]))
            self.assertTrue(wt["branch"].startswith("mike/wt-refactor-hello-"))

            with open(os.path.join(wt["path"], "hello.py"), "w", encoding="utf-8") as f:
                f.write("print('v2')\n")

            diff = git_worktree.worktree_diff(wt["path"])
            self.assertTrue(diff["ok"])
            self.assertIn("-print('v1')", diff["diff"])
            self.assertIn("+print('v2')", diff["diff"])
            self.assertEqual(diff["added_lines"], 1)
            self.assertEqual(diff["removed_lines"], 1)

            # Merge without consent is blocked
            denied = git_worktree.merge_worktree(d, wt["path"], explicit_consent=False)
            self.assertFalse(denied["ok"])

            # Merge with explicit consent into 'dev' succeeds
            merged = git_worktree.merge_worktree(d, wt["path"], explicit_consent=True)
            self.assertTrue(merged["ok"], merged)
            with open(os.path.join(d, "hello.py"), "r", encoding="utf-8") as f:
                self.assertIn("v2", f.read())

    def test_ui_html_and_ui_py_bridge_all_new_methods(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), "r", encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(MIKE_DIR, "ui.py"), "r", encoding="utf-8") as f:
            ui_py = f.read()

        for token in ("captureScreenshot", "renderUnifiedDiff", "createIdeWorktree", "view-study", "exportCalendarIcs", "showMorningBriefing"):
            self.assertIn(token, html)

        py_methods = set(re.findall(r"def (\w+)\(", ui_py))
        js_calls = set(re.findall(r"api\(\)\.(\w+)\(", html))
        missing = sorted(js_calls - py_methods)
        self.assertEqual(missing, [], f"Missing Python API methods: {missing}")


class TestStage5RefactoredModules(unittest.TestCase):
    def test_mike_doc_ops_and_tg_photo(self):
        self.assertEqual(mike_doc_ops.target_app("сохрани в ворд"), "word")
        self.assertEqual(mike_doc_ops.target_app("вставь в блокнот"), "notepad")

        prompt = mike_tg_photo.build_photo_prompt("чек из магазина")
        self.assertIn("чек из магазина", prompt)
        parsed = mike_tg_photo.parse_photo_response('```json\n{"answer": "Итог 500 руб", "reminder": null}\n```')
        self.assertEqual(parsed["answer"], "Итог 500 руб")

        with tempfile.TemporaryDirectory() as d:
            key, path = mike_tg_photo.save_tg_photo_bytes(d, b"\xff\xd8\xff\xe0")
            self.assertTrue(os.path.isfile(path))
            self.assertTrue(len(key) > 0)


if __name__ == "__main__":
    unittest.main()
