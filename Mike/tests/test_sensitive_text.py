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
            "Backup Code: placeholder",
            "Passport Number: placeholder",
            "SSN: placeholder",
            "Date of Birth: placeholder",
            "Home Address: placeholder",
            "GPS Coordinates: placeholder",
        )
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(
                    sensitive_text.redact_sensitive_lines(sample),
                    "[строка скрыта: возможный секрет]",
                )

    def test_private_key_blocks_are_redacted_and_state_resets(self):
        blocks = (
            ("-----BEGIN RSA PRIVATE KEY-----", "-----END RSA PRIVATE KEY-----"),
            ("-----BEGIN OPENSSH PRIVATE KEY-----", "-----END OPENSSH PRIVATE KEY-----"),
            ("-----BEGIN PGP PRIVATE KEY BLOCK-----", "-----END PGP PRIVATE KEY BLOCK-----"),
        )
        for begin, end in blocks:
            with self.subTest(begin=begin):
                text = f"{begin}\\nprivate key material\\n{end}\\nafter block"
                self.assertEqual(
                    sensitive_text.redact_sensitive_lines(text),
                    "[строка скрыта: приватный ключ]\\n"
                    "[строка скрыта: приватный ключ]\\n"
                    "[строка скрыта: приватный ключ]\\n"
                    "after block",
                )

    def test_unterminated_private_key_block_redacts_remainder(self):
        text = "before\\n-----BEGIN PRIVATE KEY-----\\nprivate material\\nmore material"
        self.assertEqual(
            sensitive_text.redact_sensitive_lines(text),
            "before\\n[строка скрыта: приватный ключ]\\n"
            "[строка скрыта: приватный ключ]\\n[строка скрыта: приватный ключ]",
        )

    def test_non_sensitive_lines_remain_visible(self):
        text = "ordinary text\nVALUE = 42\n"
        self.assertEqual(sensitive_text.redact_sensitive_lines(text), text.rstrip())


if __name__ == "__main__":
    unittest.main()
