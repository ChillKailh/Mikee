"""Замер контекста режима «Код»: со всеми вашими MCP-серверами и без них."""
import json
import os
import subprocess
import tempfile

EXE = os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe")
EMPTY = os.path.join(tempfile.mkdtemp(), "empty.json")
with open(EMPTY, "w") as f:
    json.dump({"mcpServers": {}}, f)
proj = tempfile.mkdtemp()
VARIANTS = {
    "код: все MCP и навыки": [],
    "код: без ваших MCP": ["--strict-mcp-config", "--mcp-config", EMPTY],
    "код: без MCP и навыков": ["--strict-mcp-config", "--mcp-config", EMPTY, "--disable-slash-commands"],
}
for name, extra in VARIANTS.items():
    r = subprocess.run([EXE, "-p", "Ответь одним словом: ok", "--model", "haiku", "--output-format", "json",
                        "--no-session-persistence", *extra], capture_output=True, text=True, encoding="utf-8", cwd=proj)
    d = json.loads(r.stdout)
    u = d.get("usage", {})
    total = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    print(f"{name:26} контекст {total:>7} токенов")
