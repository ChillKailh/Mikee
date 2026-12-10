"""Тесты v28 (Итерация 7): Browser Agent, Voice Mode в ToolRuntime/EgressManager и Research Engine."""
import os
import sys
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import chrome_control  # noqa: E402
import execution_runtime  # noqa: E402
import web_tools  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV28BrowserVoiceResearch(unittest.TestCase):
    def test_chrome_validate_target_url_enforces_egress_manager(self):
        ok_cloud, err_cloud = chrome_control._validate_target_url("https://api.openai.com/v1/chat/completions")
        self.assertFalse(ok_cloud)
        self.assertIn("EgressManager", err_cloud)

        ok_secret, err_secret = chrome_control._validate_target_url("https://example.org/?key=sk-1234567890abcdefghij")
        self.assertFalse(ok_secret)
        self.assertIn("EgressManager", err_secret)

        ok_ssrf, err_ssrf = chrome_control._validate_target_url("http://127.0.0.1:8080/admin")
        self.assertFalse(ok_ssrf)
        self.assertIn("EgressManager", err_ssrf)

    def test_chrome_fill_form_field_blocks_password_selectors_and_secrets(self):
        res_pwd = chrome_control.fill_form_field(
            "t1",
            'input[type="password"]',
            "ordinary-value",
            explicit_consent=True,
        )
        self.assertFalse(res_pwd["ok"])
        self.assertTrue(res_pwd.get("handoff_recommended"))

        res_sec = chrome_control.fill_form_field(
            "t1",
            "#comment",
            "token: sk-1234567890abcdefghijklmnop",
            explicit_consent=True,
        )
        self.assertFalse(res_sec["ok"])
        self.assertTrue(res_sec.get("handoff_recommended"))

    def test_chrome_execute_browser_action_enforces_runtime_scope_taint_and_cancel(self):
        ctx = execution_runtime.ExecutionContext(mode="browser", agent_id="browser", permission_scope="B")
        with mock.patch.object(
            chrome_control,
            "_cdp_http_request",
            return_value=(True, [{
                "type": "page",
                "id": "t1",
                "title": "Docs",
                "url": "https://example.org",
                "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/t1",
            }]),
        ):
            tabs_res = chrome_control.execute_browser_action("list_tabs", ctx=ctx)
            self.assertTrue(tabs_res["ok"])
            self.assertEqual(len(tabs_res["tabs"]), 1)

        with mock.patch.object(
            chrome_control,
            "extract_page_text",
            return_value={"ok": True, "url": "https://example.org", "title": "Docs", "text": "Hello"},
        ):
            ext_res = chrome_control.execute_browser_action("extract_page_text", {"tab_id": "t1"}, ctx=ctx)
            self.assertTrue(ext_res["ok"])
            self.assertTrue(ctx.tainted)
            self.assertIn("browser:extract_page_text", ctx.taint_sources)

        # После чтения внешней страницы мутация без явного согласия блокируется ToolRuntime
        click_res = chrome_control.execute_browser_action(
            "click_element",
            {"tab_id": "t1", "selector": "#submit"},
            ctx=ctx,
            explicit_consent=False,
        )
        self.assertFalse(click_res["ok"])
        self.assertEqual(click_res["status"], "confirmation_required")

        # Уровень A запрещает write-действия браузера даже с explicit_consent=True
        ctx_a = execution_runtime.ExecutionContext(mode="browser", agent_id="browser", permission_scope="A")
        denied_a = chrome_control.execute_browser_action(
            "new_tab",
            {"url": "about:blank"},
            ctx=ctx_a,
            explicit_consent=True,
        )
        self.assertFalse(denied_a["ok"])
        self.assertEqual(denied_a["status"], "denied_level")

        # Отменённый контекст блокирует даже чтение
        ctx.cancel()
        cancelled = chrome_control.execute_browser_action("list_tabs", ctx=ctx)
        self.assertFalse(cancelled["ok"])
        self.assertEqual(cancelled["status"], "cancelled")

        # Неизвестное действие отклоняется fail-closed
        unknown = chrome_control.execute_browser_action("eval_arbitrary_js")
        self.assertFalse(unknown["ok"])
        self.assertEqual(unknown["status"], "unknown_action")

    def test_voice_mode_actions_run_through_tool_runtime_with_strict_policy(self):
        v_ctx_a = execution_runtime.create_voice_execution_context(permission_scope="A", session_id="voice-sess-1")
        read_res = execution_runtime.execute_voice_action(
            "voice.status_check",
            lambda: {"ok": True, "msg": "ready"},
            ctx=v_ctx_a,
            effect="read",
        )
        self.assertTrue(read_res.ok)
        self.assertEqual(read_res.value["msg"], "ready")

        # Чувствительное чтение не автоодобряется без explicit_consent
        sens_read = execution_runtime.execute_voice_action(
            "voice.read_private_note",
            lambda: {"ok": True},
            ctx=v_ctx_a,
            effect="read",
            sensitive=True,
            explicit_consent=False,
        )
        self.assertFalse(sens_read.ok)
        self.assertEqual(sens_read.status, "confirmation_required")

        # Уровень A запрещает write-действие в голосовом режиме
        denied = execution_runtime.execute_voice_action(
            "voice.write_note",
            lambda: {"ok": True},
            ctx=v_ctx_a,
            explicit_consent=True,
            effect="write",
        )
        self.assertFalse(denied.ok)
        self.assertEqual(denied.status, "denied_level")

        # Уровень B с tainted=True без explicit_consent требует подтверждения
        v_ctx_b = execution_runtime.create_voice_execution_context(permission_scope="B", tainted=True)
        needs_confirm = execution_runtime.execute_voice_action(
            "voice.write_note",
            lambda: {"ok": True},
            ctx=v_ctx_b,
            explicit_consent=False,
            effect="write",
        )
        self.assertFalse(needs_confirm.ok)
        self.assertEqual(needs_confirm.status, "confirmation_required")

        # С explicit_consent=True и проверкой постусловия выполняется успешно
        ok_write = execution_runtime.execute_voice_action(
            "voice.write_note",
            lambda: {"ok": True, "saved": True},
            ctx=v_ctx_b,
            explicit_consent=True,
            effect="write",
            verify=lambda out: bool(isinstance(out, dict) and out.get("saved")),
        )
        self.assertTrue(ok_write.ok)
        self.assertTrue(ok_write.verified)

    def test_research_engine_sanitizes_and_detects_freshness_and_contradictions(self):
        dirty = "Тест\u200b скрытой\u202e инъекции\ufeff!"
        self.assertEqual(web_tools.sanitize_untrusted_web_text(dirty), "Тест скрытой инъекции!")

        sources = [
            {
                "title": "Официальная документация Mikee 2026",
                "url": "https://docs.example.org/mikee",
                "published_at": "2026-05-01",
                "text": "Локальный режим Mikee поддерживает модели до 16 ГБ RAM и работает полностью оффлайн.",
            },
            {
                "title": "Старый обзор Mikee 2020",
                "url": "https://blog.example.com/old-review",
                "published_at": "2020-03-10",
                "text": "Локальный режим Mikee не поддерживает модели свыше 8 ГБ RAM в этом обзоре.",
            },
            {
                "title": "Заметка без даты о кулинарии",
                "url": "https://recipes.example.net/soup",
                "text": "Классический рецепт овощного супа без упоминания ИИ.",
            },
        ]
        report = web_tools.assess_research_sources(sources, reference_year=2026)
        self.assertTrue(report["ok"])
        self.assertTrue(report["requires_taint"])
        self.assertEqual(report["source_count"], 3)
        self.assertEqual(report["fresh_count"], 1)
        self.assertEqual(report["stale_count"], 1)
        self.assertEqual(report["undated_count"], 1)
        self.assertEqual(len(report["unique_domains"]), 3)
        self.assertTrue(report["has_contradictions"])
        types = {c["type"] for c in report["contradictions"]}
        self.assertIn("polarity_conflict", types)
        self.assertIn("numeric_conflict", types)

    def test_workspace_bridge_exposes_browser_runtime_and_research_assessment(self):
        bad_browser = workspace_bridge.run_browser_action("click_element", {"tab_id": "t1", "selector": "#ok"}, explicit_consent=False)
        self.assertFalse(bad_browser["ok"])
        self.assertEqual(bad_browser["status"], "confirmation_required")

        res = workspace_bridge.assess_research_sources(
            [{"title": "Release 2026", "url": "https://example.org/rel", "text": "Python 3.11 поддерживается."}],
            reference_year=2026,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["fresh_count"], 1)


if __name__ == "__main__":
    unittest.main()
