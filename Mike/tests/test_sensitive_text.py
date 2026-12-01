"""Regression tests for the shared sensitive-text sanitizer."""
import os
import sys
import unittest

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import sensitive_text  # noqa: E402


class TestSensitiveText(unittest.TestCase):
    def test_named_sensitive_fields_are_redacted(self):
        samples = (
            "PIN: placeholder",
            "Credit Card Number: placeholder",
            "Bank Account: placeholder",
            "Security Code: placeholder",
            "Recovery Phrase: placeholder",
            "Private Key: placeholder",
            "Backup Code: placeholder",\n            "Passport Number: placeholder",\n            "SSN: placeholder",\n            "Date of Birth: placeholder",\n            "Home Address: placeholder",\n            "GPS Coordinates: placeholder",
        )
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(
                    sensitive_text.redact_sensitive_lines(sample),
                    "[строка скрыта: возможный секрет]",
                )

    def test_non_sensitive_lines_remain_visible(self):
        text = "ordinary text\nVALUE = 42\n"
        self.assertEqual(sensitive_text.redact_sensitive_lines(text), text.rstrip())


if __name__ == "__main__":
    unittest.main()
