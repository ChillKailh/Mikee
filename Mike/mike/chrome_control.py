"""Автоматизация установленного Google Chrome (без встроенного браузера и без обхода CAPTCHA)."""
import os
import shutil
import subprocess
import sys

import config
import web_tools

CHROME_CANDIDATES_WIN = [
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), r"Google\Chrome\Application\chrome.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
]


def find_chrome_executable() -> str:
    """Найти установленный Google Chrome в системе."""
    if sys.platform == "win32":
        for path in CHROME_CANDIDATES_WIN:
            if path and os.path.isfile(path):
                return path
    for name in ("google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def build_launch_command(
    url: str = "about:blank",
    *,
    profile_dir: str = "",
    use_existing_session: bool = False,
    explicit_consent: bool = False,
    remote_debugging_port: int = 0,
) -> dict:
    """Подготовить безопасную команду запуска установленного Chrome."""
    if not getattr(config, "NETWORK_ENABLED", True) and str(url).startswith(("http://", "https://")):
        return {"ok": False, "error": "Сетевой доступ отключён для текущей сессии."}
    if use_existing_session and not explicit_consent:
        return {
            "ok": False,
            "error": "Доступ к существующей авторизованной сессии Chrome требует явного разрешения пользователя.",
        }
    target_url = str(url or "about:blank").strip()
    if target_url != "about:blank":
        try:
            web_tools.validate_public_url(target_url)
        except Exception as exc:
            return {"ok": False, "error": f"Небезопасный URL: {exc}"}

    chrome_bin = find_chrome_executable()
    if not chrome_bin:
        return {"ok": False, "error": "Установленный Google Chrome не найден в системе."}

    cmd = [chrome_bin, "--no-first-run", "--no-default-browser-check"]
    if not use_existing_session:
        iso_dir = profile_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "chrome_profile")
        cmd.append(f"--user-data-dir={iso_dir}")
    if remote_debugging_port:
        cmd.append(f"--remote-debugging-port={int(remote_debugging_port)}")
    cmd.append(target_url)
    return {"ok": True, "command": cmd, "isolated": not use_existing_session, "executable": chrome_bin}


def open_url_in_chrome(url: str, *, use_existing_session: bool = False, explicit_consent: bool = False) -> dict:
    """Открыть URL в установленном Google Chrome (изолированно по умолчанию)."""
    plan = build_launch_command(url, use_existing_session=use_existing_session, explicit_consent=explicit_consent)
    if not plan["ok"]:
        return plan
    try:
        subprocess.Popen(plan["command"])
        return {"ok": True, "url": url, "isolated": plan["isolated"]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
