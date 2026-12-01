"""Unit tests for conservative integration auto-approval policy."""
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import integration_policy  # noqa: E402


class TestIntegrationAutoApproval(unittest.TestCase):
    def test_clear_read_only_names_are_allowed(self):
        for name in (
            "mcp__Notion__search_pages",
            "mcp__Gmail__list_threads",
            "mcp__Drive__get_file_metadata",
            "mcp__provider__read_api_documentation",
            "mcp__provider__read_security_advisories",
            "mcp__provider__read_social_feed",
            "mcp__provider__get_national_park_info",
            "mcp__provider__get_birth_rate_statistics",
            "mcp__provider__read_статистика_рождаемости",
            "mcp__provider__get_показатели_рождения",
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
            "mcp__provider__get_passport_number",
            "mcp__provider__search_ssn",
            "mcp__provider__get_national_id",
            "mcp__provider__get_birthdate",
            "mcp__provider__get_tax_records",
            "mcp__provider__get_location",
            "mcp__provider__search_gps_coordinates",
            "mcp__provider__get_ip_address",
            "mcp__provider__получить_паспорт",
            "mcp__provider__поиск_геолокации",
            "mcp__provider__получить_дату_рождения",
            "mcp__provider__get_date_рождения",
            "mcp__provider__get_birth_рождения",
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


class TestIntegrationAllowlistPersistence(unittest.TestCase):
    def test_missing_and_malformed_files_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            self.assertEqual(integration_policy.load_integration_allowlist(path), set())
            with open(path, "w", encoding="utf-8") as file:
                file.write("{broken")
            self.assertEqual(integration_policy.load_integration_allowlist(path), set())

    def test_wrong_json_shape_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"tool": "mcp__service__read"}, file)
            self.assertEqual(integration_policy.load_integration_allowlist(path), set())

    def test_load_rejects_invalid_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            with open(path, "w", encoding="utf-8") as file:
                json.dump(["read", "", 4, None, "x" * 201, "mcp__service__read"], file)
            # Invalid persisted values make the whole allowlist fail closed.
            self.assertEqual(integration_policy.load_integration_allowlist(path), set())

    def test_oversized_allowlist_file_fails_closed_before_json_parse(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            with open(path, "wb") as file:
                file.write(b" " * (integration_policy._ALLOWLIST_MAX_FILE_BYTES + 1))
            self.assertEqual(integration_policy.load_integration_allowlist(path), set())

    def test_write_deduplicates_sorts_and_roundtrips(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            self.assertTrue(integration_policy.write_integration_allowlist(
                path, ["b", "a", "a", "", 3, "mcp__service__read"]))
            with open(path, encoding="utf-8") as file:
                self.assertEqual(json.load(file), ["a", "b", "mcp__service__read"])
            self.assertEqual(integration_policy.load_integration_allowlist(path),
                             {"a", "b", "mcp__service__read"})

    def test_failed_atomic_replace_preserves_previous_file_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            with open(path, "w", encoding="utf-8") as file:
                file.write('["original"]')
            with mock.patch.object(integration_policy.os, "replace", side_effect=OSError("simulated")):
                self.assertFalse(integration_policy.write_integration_allowlist(path, ["new"]))
            with open(path, encoding="utf-8") as file:
                self.assertEqual(json.load(file), ["original"])
            self.assertEqual(os.listdir(temp), ["allow.json"])

    def test_concurrent_additions_are_not_lost(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            errors = []

            def add(name):
                if not integration_policy.add_integration_allowlist(path, name):
                    errors.append(name)

            threads = [threading.Thread(target=add, args=(f"tool_{index}",))
                       for index in range(12)]
            for worker in threads:
                worker.start()
            for worker in threads:
                worker.join(timeout=3)
            self.assertFalse(any(worker.is_alive() for worker in threads))
            self.assertEqual(errors, [])
            self.assertEqual(integration_policy.load_integration_allowlist(path),
                             {f"tool_{index}" for index in range(12)})

    def test_invalid_write_input_fails_without_exception(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "allow.json")
            self.assertFalse(integration_policy.write_integration_allowlist(path, None))

if __name__ == "__main__":
    unittest.main()
