"""MCP-сервер «mike» для Claude Code: инструмент approve спрашивает разрешение у пользователя в окне Mike.

Claude Code запускает этот файл сам (через --mcp-config) и вызывает approve перед действиями,
которые требуют разрешения (правка файлов, команды). Ответ берётся из окна Mike по локальному
каналу 127.0.0.1 с секретным ключом (MIKE_BRIDGE_PORT / MIKE_BRIDGE_TOKEN).
"""
import json
import os
import urllib.request

from mcp.server import MCPServer

PORT = os.environ.get("MIKE_BRIDGE_PORT", "")
TOKEN = os.environ.get("MIKE_BRIDGE_TOKEN", "")
server = MCPServer("mike")


# structured_output=False: ответ — обычный текст с JSON {"behavior": ...}, как ждёт --permission-prompt-tool
@server.tool(name="approve", description="Спросить у пользователя разрешение на действие инструмента.",
             structured_output=False)
def approve(tool_name: str, input: dict, tool_use_id: str = "") -> str:  # noqa: A002 — имя задано Claude Code
    payload = json.dumps({"tool_name": tool_name, "input": input, "tool_use_id": tool_use_id}).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/approve", data=payload, method="POST",
                                 headers={"Content-Type": "application/json", "X-Mike-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=3600) as r:
            decision = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # Mike закрыт или не ответил — безопасный отказ
        return json.dumps({"behavior": "deny", "message": f"Нет связи с Mike: {e}"}, ensure_ascii=False)
    if decision.get("allow"):
        return json.dumps({"behavior": "allow", "updatedInput": input}, ensure_ascii=False)
    return json.dumps({"behavior": "deny",
                       "message": decision.get("message") or "Пользователь отклонил это действие."},
                      ensure_ascii=False)


if __name__ == "__main__":
    server.run("stdio")
