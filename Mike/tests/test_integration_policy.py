"""Unit tests for conservative integration auto-approval policy."""
import os
import sys
import unittest

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import integration_policy  # noqa: E402


class TestIntegrationAutoApproval(unittest.TestCase):
    def test_clear_read_only_names_are_allowed(self):
        for name in (
            "mcp__Notion__search_pages",
            "mcp__Gmail__list_threads",
            "mcp__Drive__get_file_metadata",
        ):
            with self.subTest(name=name):
                self.assertTrue(integration_policy.integration_auto_allowed(name))

    def test_sensitive_credentials_and_account_names_require_confirmation(self):
        for name in (
            "mcp__provider__get_oauth_token",
            "mcp__provider__read_api_key",
            "mcp__provider__search_account",
            "mcp__provider__list_accounts",
            "mcp__provider__get_user_credentials",
        ):
            with self.subTest(name=name):
                self.assertFalse(integration_policy.integration_auto_allowed(name))

    def test_personal_profile_and_contact_data_require_confirmation(self):
        for name in (
            "mcp__provider__search_user_profile",
            "mcp__provider__list_contacts",
            "mcp__provider__get_email_address",
            "mcp__provider__find_personal_data",
        ):
            with self.subTest(name=name):
                self.assertFalse(integration_policy.integration_auto_allowed(name))

    def test_financial_operations_and_data_are_not_auto_approved(self):
        for name in (
            "mcp__provider__list_invoices",
            "mcp__provider__get_payment_status",
            "mcp__provider__search_billing",
        ):
            with self.subTest(name=name):
                self.assertFalse(integration_policy.integration_auto_allowed(name))

    def test_mixed_and_write_actions_require_confirmation(self):
        for name in (
            "mcp__provider__search_and_delete",
            "mcp__provider__send_message",
            "mcp__provider__create_item",
            "mcp__provider__notion_read_write",
            "mcp__provider__get_secret",
        ):
            with self.subTest(name=name):
                self.assertFalse(integration_policy.integration_auto_allowed(name))

    def test_invalid_names_fail_closed(self):
        for name in (None, "", "   ", "mcp__provider", "mcp__provider__"):
            with self.subTest(name=name):
                self.assertFalse(integration_policy.integration_auto_allowed(name))


if __name__ == "__main__":
    unittest.main()
