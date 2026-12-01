"""Screen-agent guard tests for sensitive-input refusal."""
import os
import sys
import unittest
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import agent  # noqa: E402


class TestSensitiveInputGuard(unittest.TestCase):
    def test_sensitive_actions_require_confirmation(self):
        instance = agent.Agent(lambda *args: "", lambda *args: True, lambda *args: None,
                               lambda *args: None)
        with mock.patch.object(instance, "_terminal_is_foreground", return_value=False):
            for target in ("Transfer funds", "Withdraw", "Cancel subscription",
                           "Refund", "Close account", "Delete account", "Revoke access",\n                           "Отменить подписку", "Возврат средств", "Закрыть аккаунт", "Отозвать доступ"):
                with self.subTest(target=target):
                    self.assertTrue(instance.needs_confirm({"action": "click", "target": target}))
            self.assertFalse(instance.needs_confirm({"action": "click", "target": "Open article"}))

    def test_secret_in_user_goal_blocks_input_even_if_step_is_generic(self):
        step = {"action": "type", "target": "text field", "text": "example"}
        self.assertTrue(agent.sensitive_input("Enter my password in the form", step))

    def test_secret_field_label_blocks_input(self):
        step = {"action": "type", "target": "OTP verification code", "text": "123456"}
        self.assertTrue(agent.sensitive_input("Fill this form", step))

    def test_pin_label_is_sensitive(self):
        step = {"action": "type", "target": "PIN", "text": "1111"}
        self.assertTrue(agent.sensitive_input("Fill this field", step))

    def test_common_credential_labels_are_refused(self):
        for label in ("credit card", "bank account", "security code", "passcode",
                      "recovery phrase", "private key", "backup code"):
            with self.subTest(label=label):
                step = {"action": "type", "target": label, "text": "placeholder"}
                self.assertTrue(agent.sensitive_input("Complete this form", step))

    def test_ordinary_text_is_not_mistaken_for_secret(self):
        step = {"action": "type", "target": "search box", "text": "hello world"}
        self.assertFalse(agent.sensitive_input("Search for a public article", step))

    def test_secret_terms_in_proposed_text_are_blocked(self):
        step = {"action": "type", "target": "input", "text": "password reset"}
        self.assertTrue(agent.sensitive_input("Complete the form", step))


if __name__ == "__main__":
    unittest.main()
