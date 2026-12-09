"""Мост Telegram-бота Mike: настройка из UI, привязка кодом, отправка конспектов и напоминаний из календаря."""

from __future__ import annotations

import json
import os
import secrets
import time

import requests

import calendar_store
import telegram_bot

_HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = telegram_bot.TOKEN_FILE
STATE_FILE = telegram_bot.STATE_FILE


def _read_token(token_file: str = None) -> str:
    p = token_file or TOKEN_FILE
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _read_state(state_file: str = None) -> dict:
    p = state_file or STATE_FILE
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_state(state: dict, state_file: str = None) -> None:
    p = state_file or STATE_FILE
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def status(*, token_file: str = None, state_file: str = None) -> dict:
    tok = _read_token(token_file)
    st = _read_state(state_file)
    chat_id = st.get("chat_id") or st.get("owner_id")
    return {
        "token_configured": bool(tok),
        "paired": bool(chat_id),
        "owner_label": st.get("username") or (f"ID {chat_id}" if chat_id else ""),
        "pair_code": st.get("pair_code") if (st.get("pair_until", 0) > time.time()) else "",
    }


def save_token(token: str, *, token_file: str = None) -> dict:
    tok = str(token or "").strip()
    if not tok or ":" not in tok or len(tok) < 20:
        return {"ok": False, "error": "Некорректный токен Telegram-бота (получите его у @BotFather)."}
    p = token_file or TOKEN_FILE
    with open(p, "w", encoding="utf-8") as f:
        f.write(tok)
    return {"ok": True, "message": "Токен сохранён в telegram_token.txt (не попадает в настройки и логи)."}


def generate_pair_code(*, state_file: str = None) -> dict:
    code = f"{secrets.randbelow(900000) + 100000}"
    st = _read_state(state_file)
    st["pair_code"] = code
    st["pair_until"] = time.time() + telegram_bot.PAIR_TTL
    _write_state(st, state_file)
    return {
        "ok": True,
        "code": code,
        "ttl_sec": telegram_bot.PAIR_TTL,
        "message": f"Отправьте боту в Telegram код: {code} (действует 10 минут).",
    }


def send_text(text: str, *, token_file: str = None, state_file: str = None, timeout: float = 8.0) -> dict:
    """Отправить текст владельцу в Telegram (безопасно режется на чанки <= 3900 символов)."""
    tok = _read_token(token_file)
    st = _read_state(state_file)
    chat_id = st.get("chat_id") or st.get("owner_id")
    if not tok:
        return {"ok": False, "error": "Токен Telegram не настроен."}
    if not chat_id:
        return {"ok": False, "error": "Telegram-бот ещё не привязан к вашему аккаунту."}
    parts = telegram_bot.chunks(str(text or "").strip())
    if not parts:
        return {"ok": False, "error": "Пустое сообщение."}
    url = telegram_bot.API.format(token=tok, method="sendMessage")
    sent = 0
    for part in parts:
        try:
            r = requests.post(
                url,
                json={"chat_id": chat_id, "text": telegram_bot.to_html(part), "parse_mode": "HTML"},
                timeout=timeout,
            )
            if r.ok:
                sent += 1
        except Exception as exc:
            return {"ok": False, "sent": sent, "error": f"{type(exc).__name__}: {exc}"}
    return {"ok": sent > 0, "sent": sent}


def send_daily_digest(date_str: str = None, *, cal_store: calendar_store.CalendarStore = None, token_file: str = None, state_file: str = None) -> dict:
    store = cal_store or calendar_store.get_calendar_store()
    digest = store.get_day_digest(date_str)
    return send_text(digest, token_file=token_file, state_file=state_file)


def send_conspect_summary(title: str, summary_md: str, pending_events: list = None, *, token_file: str = None, state_file: str = None) -> dict:
    body = f"📝 {title}\n\n{summary_md}"
    if pending_events:
        body += "\n\n📅 Найденные события (открой Календарь в Mike, чтобы добавить):\n" + "\n".join(
            f"• {e.get('event_date', '')} {e.get('start_time', '')} — {e.get('title', '')}"
            for e in pending_events
        )
    return send_text(body, token_file=token_file, state_file=state_file)


def send_notification(text: str, *, token_file: str = None, state_file: str = None, timeout: float = 8.0) -> dict:
    """Отправить уведомление или утренний брифинг владельцу в Telegram (используется CalendarReminderService)."""
    return send_text(text, token_file=token_file, state_file=state_file, timeout=timeout)


class _TelegramBridgeFacade:
    def status(self, **kw):
        return status(**kw)

    def send_text(self, text: str, **kw):
        return send_text(text, **kw)

    def send_notification(self, text: str, **kw):
        return send_notification(text, **kw)

    def send_daily_digest(self, date_str: str = None, **kw):
        return send_daily_digest(date_str, **kw)

    def send_conspect_summary(self, title: str, summary_md: str, pending_events: list = None, **kw):
        return send_conspect_summary(title, summary_md, pending_events, **kw)


_BRIDGE = _TelegramBridgeFacade()


def get_telegram_bridge() -> _TelegramBridgeFacade:
    return _BRIDGE
