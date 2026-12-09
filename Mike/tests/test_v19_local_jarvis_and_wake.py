"""Тесты v19: локальный голос Джарвиса (DSP + XTTS fallback) и стабильный захват слова «Майк» без обрывов."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import numpy as np

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import settings  # noqa: E402
import tts  # noqa: E402


class TestV19LocalJarvisAndWake(unittest.TestCase):
    def test_01_anti_cutoff_and_sensitive_wake_defaults(self):
        self.assertGreaterEqual(config.VAD_SILENCE_SEC, 1.2)
        self.assertGreaterEqual(config.FOLLOWUP_SILENCE_SEC, 1.3)
        self.assertGreaterEqual(config.VAD_MAX_SEC, 15)
        self.assertLessEqual(config.WAKE_MIN_UTTER_LEVEL, 0.003)
        self.assertLessEqual(config.VAD_THRESHOLD, 0.38)
        self.assertLessEqual(config.VOICE_REL_LEVEL, 0.2)
        self.assertIn("VAD_SILENCE_SEC", settings.SCHEMA)

    def test_02_fuzzy_split_wake_handles_real_speech_variants(self):
        try:
            import voice  # noqa: E402
        except ImportError as exc:
            self.skipTest(f"voice module requires Windows audio libs: {exc}")
        for phrase, expected_rest in (
            ("Майк, какая сегодня погода", "какая сегодня погода"),
            ("Эй, слушай, Майк, открой хром", "открой хром"),
            ("Маик проверь календарь", "проверь календарь"),
            ("Майг расскажи про Python", "расскажи про Python"),
        ):
            ok, rest = voice.split_wake(phrase)
            self.assertTrue(ok, f"Failed to detect wake word in: {phrase!r}")
            self.assertEqual(rest, expected_rest)

        ok_no, _ = voice.split_wake("обычный разговор на фоне без обращения")
        self.assertFalse(ok_no)

    def test_03_jarvis_fx_produces_clean_audio(self):
        sr = 22050
        t = np.linspace(0, 0.4, int(sr * 0.4), dtype=np.float32)
        wave = 0.5 * np.sin(2 * np.pi * 160 * t).astype(np.float32)
        out = tts.jarvis_fx(wave, sr)
        self.assertEqual(out.dtype, np.float32)
        self.assertGreater(len(out), len(wave))
        self.assertFalse(np.isnan(out).any())
        self.assertLessEqual(float(np.abs(out).max()), 1.0)

    def test_04_xtts_engine_falls_back_gracefully_to_piper(self):
        self.assertIn("xtts", settings.SCHEMA["TTS_ENGINE"][2])
        self.assertIn("JARVIS_REF_WAV", settings.SCHEMA)
        old_engine = config.TTS_ENGINE
        old_ref = config.JARVIS_REF_WAV
        try:
            config.TTS_ENGINE = "xtts"
            config.JARVIS_REF_WAV = "voices/nonexistent_jarvis_sample_12345.wav"
            dummy = (np.zeros(100, dtype=np.float32), 22050)
            with mock.patch.object(tts, "piper_synth", return_value=dummy) as m_piper:
                chunks = list(tts.synth_chunks("Проверка связи."))
            self.assertEqual(len(chunks), 1)
            m_piper.assert_called_once()
        finally:
            config.TTS_ENGINE = old_engine
            config.JARVIS_REF_WAV = old_ref


    def test_05_stt_audio_autogain_and_hallucination_filter(self):
        import stt

        quiet = np.full(1600, 0.02, dtype=np.float32) * np.sin(np.linspace(0, 20, 1600, dtype=np.float32))
        boosted = stt.prepare_audio(quiet)
        self.assertGreater(float(np.abs(boosted).max()), 0.2)
        self.assertLessEqual(float(np.abs(boosted).max()), 1.0)
        self.assertEqual(stt.clean_transcript("Субтитры сделал DimaTorzok"), "")
        self.assertEqual(stt.clean_transcript("Майк, какая погода?"), "Майк, какая погода?")

if __name__ == "__main__":
    unittest.main()
