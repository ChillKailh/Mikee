"""Тесты для Календаря, Студии записи (Пары/Мысли), Telegram-моста и Детектора повторяющихся задач."""
import json
import os
import sys
import tempfile
import time
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import calendar_store
import catalog_presets
import pattern_learner
import recording_studio
import telegram_bridge


class TestCalendarStore(unittest.TestCase):
    def test_crud_and_pending_workflow(self):
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "cal.db")
            st = calendar_store.CalendarStore(db_path=db)

            res = st.add_event("Экзамен по Python", "2026-12-15", start_time="10:00", description="Аудитория 305")
            self.assertTrue(res["ok"])
            ev_id = res["event"]["id"]

            by_month = st.list_events(month="2026-12")
            self.assertEqual(len(by_month), 1)
            self.assertEqual(by_month[0]["title"], "Экзамен по Python")

            digest = st.get_day_digest("2026-12-15")
            self.assertIn("Экзамен по Python", digest)
            self.assertIn("10:00", digest)

            # Предложенное событие из записи — не попадает в events до подтверждения
            p1 = st.add_pending_event("Сдача курсовой", "2026-12-20", start_time="14:00", source_recording="lec1.md")
            p2 = st.add_pending_event("Собрание кружка", "2026-12-21", source_recording="lec1.md")
            self.assertTrue(p1["ok"] and p2["ok"])
            self.assertEqual(len(st.list_pending_events()), 2)
            self.assertEqual(len(st.list_events(month="2026-12")), 1)

            # Подтверждаем p1 и отклоняем p2
            appr = st.approve_pending_event(p1["pending"]["id"])
            self.assertTrue(appr["ok"])
            self.assertTrue(st.dismiss_pending_event(p2["pending"]["id"])["ok"])
            self.assertEqual(len(st.list_pending_events()), 0)
            self.assertEqual(len(st.list_events(month="2026-12")), 2)

            # Удаление
            self.assertTrue(st.delete_event(ev_id)["ok"])
            self.assertEqual(len(st.list_events(month="2026-12")), 1)


class TestRecordingStudio(unittest.TestCase):
    def test_trim_silence_chunks(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed")
        sr = 16000
        silence = np.zeros(sr * 2, dtype=np.float32)
        speech = (np.sin(np.linspace(0, 200, sr)) * 0.25).astype(np.float32)
        audio = np.concatenate([silence, speech, silence])
        trimmed = recording_studio.trim_silence_chunks(audio, sr=sr)
        self.assertLess(len(trimmed), len(audio))
        self.assertGreaterEqual(len(trimmed), sr // 2)

    def test_analyze_save_and_verified_wav_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            vault = os.path.join(td, "vault")
            conspects = os.path.join(td, "conspects")
            cal_db = os.path.join(td, "cal.db")
            os.makedirs(vault, exist_ok=True)

            wav_path = os.path.join(vault, "lecture_2026-12-10.wav")
            meta_path = os.path.join(vault, "lecture_2026-12-10.json")
            with open(wav_path, "wb") as f:
                f.write(b"RIFF" + b"\x00" * 100)
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({"mode": "lecture", "markers": [{"label": "Пара 1", "at_sec": 12}]}, f)

            fake_json = json.dumps({
                "title": "Алгоритмы и структуры данных",
                "summary_md": "## Главные тезисы\n- Бинарный поиск работает за O(log n).",
                "calendar_candidates": [
                    {"title": "Контрольная по алгоритмам", "event_date": "2026-12-18", "start_time": "11:30", "description": "Повторить графы"}
                ],
                "memory_facts": ["Пользователь изучает алгоритмы в колледже"],
            }, ensure_ascii=False)

            analysis = recording_studio.analyze_transcript(
                "Сегодня разбирали бинарный поиск. 18 декабря в 11:30 будет контрольная по алгоритмам.",
                mode="lecture",
                markers=[{"label": "Пара 1", "at_sec": 12}],
                chat_fn=lambda msgs, mdl: {"message": {"content": fake_json}},
                model="qwen3.5:9b-q4_K_M",
            )
            self.assertTrue(analysis["ok"])
            self.assertEqual(analysis["title"], "Алгоритмы и структуры данных")
            self.assertEqual(len(analysis["calendar_candidates"]), 1)

            cal = calendar_store.CalendarStore(db_path=cal_db)
            saved = recording_studio.save_conspect_and_cleanup(
                analysis,
                source_audio_path=wav_path,
                delete_source_after_extract=True,
                conspects_dir=conspects,
                cal_store=cal,
            )
            self.assertTrue(saved["ok"])
            self.assertTrue(saved["deleted_audio"])
            self.assertTrue(os.path.isfile(saved["conspect_path"]))
            # Исходный WAV и meta JSON должны быть удалены после сохранения конспекта
            self.assertFalse(os.path.exists(wav_path))
            self.assertFalse(os.path.exists(meta_path))
            # Событие должно попасть в pending_events (предложение), а не сразу в events
            self.assertEqual(len(cal.list_pending_events()), 1)
            self.assertEqual(len(cal.list_events()), 0)

    def test_cleanup_expired_recordings_3_days(self):
        with tempfile.TemporaryDirectory() as td:
            old_wav = os.path.join(td, "old.wav")
            fresh_wav = os.path.join(td, "fresh.wav")
            for p in (old_wav, fresh_wav):
                with open(p, "wb") as f:
                    f.write(b"1234")
            old_mtime = time.time() - (4 * 86400)
            os.utime(old_wav, (old_mtime, old_mtime))

            removed = recording_studio.cleanup_expired_recordings(keep_days=3, vault_dir=td)
            self.assertEqual(removed.get("removed"), 1)
            self.assertFalse(os.path.exists(old_wav))
            self.assertTrue(os.path.exists(fresh_wav))


class TestPatternLearner(unittest.TestCase):
    def test_detect_and_promote_recurring_task(self):
        with tempfile.TemporaryDirectory() as td:
            p_file = os.path.join(td, "patterns.json")
            orig_state = catalog_presets._STATE_FILE
            catalog_presets._STATE_FILE = os.path.join(td, "state.json")
            try:
                for _ in range(2):
                    r = pattern_learner.record_task("Сделай краткий конспект лекции по Python", patterns_file=p_file)
                    self.assertFalse(r["suggested"])
                r3 = pattern_learner.record_task("Сделай краткий конспект лекции по Python!", patterns_file=p_file)
                self.assertTrue(r3["suggested"])

                suggs = pattern_learner.list_suggestions(patterns_file=p_file)
                self.assertEqual(len(suggs), 1)
                sig = suggs[0]["signature"]

                promo = pattern_learner.promote_to_skill(sig, name="Конспект Python", kind="skills", patterns_file=p_file)
                self.assertTrue(promo["ok"])
                # После превращения в навык предложение исчезает
                self.assertEqual(len(pattern_learner.list_suggestions(patterns_file=p_file)), 0)
            finally:
                catalog_presets._STATE_FILE = orig_state


class TestTelegramBridge(unittest.TestCase):
    def test_token_pair_and_mocked_send(self):
        with tempfile.TemporaryDirectory() as td:
            tok_f = os.path.join(td, "telegram_token.txt")
            st_f = os.path.join(td, "telegram.json")

            self.assertFalse(telegram_bridge.save_token("bad")["ok"])
            self.assertTrue(telegram_bridge.save_token("123456:ABCDEF_valid_token_999", token_file=tok_f)["ok"])

            pair = telegram_bridge.generate_pair_code(state_file=st_f)
            self.assertTrue(pair["ok"])
            self.assertEqual(len(pair["code"]), 6)

            st = telegram_bridge.status(token_file=tok_f, state_file=st_f)
            self.assertTrue(st["token_configured"])
            self.assertEqual(st["pair_code"], pair["code"])

            # Привязываем тестовый чат и проверяем отправку конспекта
            raw = telegram_bridge._read_state(st_f)
            raw["chat_id"] = 777
            raw["username"] = "Leon"
            telegram_bridge._write_state(raw, st_f)

            sent_payloads = []
            class _FakeResp:
                ok = True
            orig_post = telegram_bridge.requests.post
            telegram_bridge.requests.post = lambda url, json=None, timeout=8: (sent_payloads.append(json) or _FakeResp())
            try:
                res = telegram_bridge.send_conspect_summary(
                    "Лекция по сетям",
                    "## Тезисы\n- TCP гарантирует доставку.",
                    pending_events=[{"title": "Лаба №3", "event_date": "2026-12-19", "start_time": "12:00"}],
                    token_file=tok_f,
                    state_file=st_f,
                )
                self.assertTrue(res["ok"])
                self.assertEqual(len(sent_payloads), 1)
                self.assertIn("Лекция по сетям", sent_payloads[0]["text"])
                self.assertIn("Лаба №3", sent_payloads[0]["text"])
            finally:
                telegram_bridge.requests.post = orig_post


class TestSpecIncludesNewModules(unittest.TestCase):
    def test_mike_spec_hiddenimports(self):
        spec_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "installer", "mike.spec"))
        txt = open(spec_path, "r", encoding="utf-8").read()
        for mod in ("calendar_store", "recording_studio", "pattern_learner", "telegram_bridge"):
            self.assertIn(f'"{mod}"', txt)


if __name__ == "__main__":
    unittest.main()
