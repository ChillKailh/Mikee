"""Замер расхода токенов на один вопрос Mike при разных настройках запуска Claude Code."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))
import config  # noqa: E402

EXE = os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe")
Q = "Сколько будет 17 умножить на 23? Ответь одним числом."
EMPTY_MCP = os.path.join(tempfile.mkdtemp(), "empty_mcp.json")
with open(EMPTY_MCP, "w") as f:
    json.dump({"mcpServers": {}}, f)

VARIANTS = {
    "как сейчас (полный Claude Code)": ["--append-system-prompt", config.SYSTEM_PROMPT, "--allowedTools", "WebSearch,WebFetch"],
    "лёгкий, без инструментов": ["--system-prompt", config.SYSTEM_PROMPT, "--tools", "", "--strict-mcp-config",
                                 "--mcp-config", EMPTY_MCP, "--disable-slash-commands", "--no-session-persistence"],
    "лёгкий + веб-поиск": ["--system-prompt", config.SYSTEM_PROMPT, "--tools", "WebSearch,WebFetch",
                           "--allowedTools", "WebSearch,WebFetch", "--strict-mcp-config", "--mcp-config", EMPTY_MCP,
                           "--disable-slash-commands", "--no-session-persistence"],
}
for name, extra in VARIANTS.items():
    r = subprocess.run([EXE, "-p", Q, "--model", "haiku", "--output-format", "json", *extra],
                       capture_output=True, text=True, encoding="utf-8", cwd=os.path.expanduser("~"))
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        print(name, "— ошибка:", (r.stderr or r.stdout)[:200]); continue
    u = d.get("usage", {})
    total = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    print(f"{name:34} контекст {total:>7} токенов (новых в кэш {u.get('cache_creation_input_tokens', 0)}), "
          f"ответ {u.get('output_tokens', 0)}, {d.get('duration_ms', 0) / 1000:.1f} с → «{d.get('result', '')[:30]}»")
