"""Проверка механизмов: флаг --effort, Context7 в режиме «Код», коннектор claude.ai через мост разрешений Mike.
Тратит немного лимита (Haiku)."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))
import code_agent  # noqa: E402

EXE = os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe")
HOME = os.path.expanduser("~")


def run(args, cwd=HOME):
    r = subprocess.run([EXE, "-p", *args, "--output-format", "json"], capture_output=True, text=True,
                       encoding="utf-8", cwd=cwd, timeout=240)
    try:
        d = json.loads(r.stdout)
        u = d.get("usage", {})
        ctx = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
        return d.get("result", ""), ctx, d.get("is_error")
    except json.JSONDecodeError:
        return (r.stderr or r.stdout)[:300], 0, True


# 1) усилие
for model, effort in (("haiku", "low"), ("sonnet", "high")):
    res, ctx, err = run(["Ответь одним словом: ok", "--model", model, "--effort", effort, "--tools", "",
                         "--no-session-persistence"])
    print(f"[effort] {model}/{effort}: ошибка={err} → {res[:60]!r}")

# 2) Context7 в режиме «Код» (только mike + context7)
cfg = os.path.join(tempfile.mkdtemp(), "c7.json")
json.dump({"mcpServers": {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}}}, open(cfg, "w"))
res, ctx, err = run(["Через Context7 найди документацию библиотеки requests (Python) и назови одной строкой, "
                     "как передать таймаут в requests.get.", "--model", "haiku", "--strict-mcp-config",
                     "--mcp-config", cfg, "--tools", "", "--allowedTools", "mcp__context7",
                     "--no-session-persistence"], cwd=tempfile.mkdtemp())
print(f"[context7] ошибка={err}, контекст {ctx} → {res[:160]!r}")

# 3) коннектор claude.ai (Vercel, только чтение) через мост разрешений Mike
asked = []
bridge = code_agent.Bridge(lambda p: (asked.append(p["tool_name"]), {"allow": True})[1])
mike_cfg = bridge.write_mcp_config()
res, ctx, err = run(["Сколько у меня проектов в Vercel? Ответь одним числом.", "--model", "haiku", "--tools", "",
                     "--mcp-config", mike_cfg, "--permission-prompt-tool", "mcp__mike__approve",
                     "--disable-slash-commands", "--no-session-persistence"])
print(f"[интеграция] ошибка={err}, контекст {ctx}, запрошены разрешения: {asked} → {res[:160]!r}")
