"""Permission-boundary regression tests for all built-in keyboard dispatch paths."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mike"))

import builtin  # noqa: E402
import features  # noqa: E402
import skills  # noqa: E402


class TestSharedKeyboardAdapter(unittest.TestCase):
    def test_send_keys_requires_consent_at_the_final_dispatch_boundary(self):
        with mock.patch.object(features.keyboard, "send") as send:
            self.assertFalse(features.send_keys("ctrl+a"))
            send.assert_not_called()

            self.assertTrue(features.send_keys("ctrl+a", explicit_consent=True))
        send.assert_called_once_with("ctrl+a")


class TestSkillKeyboardPermissions(unittest.TestCase):
    def _spec(self, step):
        return {"name": "keyboard-regression", "triggers": ["тест клавиш"], "steps": [step], "reply": "Готово."}

    def test_key_steps_use_the_permission_checked_adapter(self):
        with mock.patch.object(features, "send_keys", return_value=True) as send:
            skills.run(
                self._spec({"type": "keys", "keys": "ctrl+a", "times": 2}),
                lambda _text: None,
                explicit_consent=True,
            )
        self.assertEqual(
            send.call_args_list,
            [
                mock.call("ctrl+a", explicit_consent=True),
                mock.call("ctrl+a", explicit_consent=True),
            ],
        )

    def test_text_steps_use_the_permission_checked_adapter(self):
        with mock.patch.object(features, "type_text", return_value=True) as type_text:
            skills.run(
                self._spec({"type": "text", "text": "Привет"}),
                lambda _text: None,
                explicit_consent=True,
            )
        type_text.assert_called_once_with("Привет", explicit_consent=True)

    def test_skill_without_grant_cannot_reach_keyboard_adapter(self):
        with mock.patch.object(features, "send_keys") as send:
            reply = skills.run(
                self._spec({"type": "keys", "keys": "ctrl+alt+delete"}),
                lambda _text: None,
            )
        self.assertIn("не запущен", reply)
        send.assert_not_called()

    def test_volume_steps_use_permission_checked_key_dispatch(self):
        with mock.patch.object(features, "send_keys", return_value=True) as send:
            skills.run(
                self._spec({"type": "volume", "level": 100}),
                lambda _text: None,
                explicit_consent=True,
            )
        self.assertEqual(send.call_count, 100)
        self.assertTrue(all(call.kwargs["explicit_consent"] is True for call in send.call_args_list))


class TestBuiltinMediaKeyboardPermissions(unittest.TestCase):
    def test_media_action_requires_consent_and_uses_shared_adapter(self):
        with mock.patch.object(features, "send_keys", return_value=True) as send:
            self.assertFalse(builtin.media_action("volume up", times=2))
            send.assert_not_called()

            self.assertTrue(builtin.media_action("volume up", times=2, explicit_consent=True))
        self.assertEqual(send.call_args_list, [
            mock.call("volume up", explicit_consent=True),
            mock.call("volume up", explicit_consent=True),
        ])

    def test_media_action_stops_when_shared_adapter_denies(self):
        with mock.patch.object(features, "send_keys", return_value=False) as send:
            self.assertFalse(builtin.media_action("volume down", explicit_consent=True))
        send.assert_called_once_with("volume down", explicit_consent=True)


if __name__ == "__main__":
    unittest.main()