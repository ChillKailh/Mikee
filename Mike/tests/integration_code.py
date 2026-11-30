"""Проверка режима «Код» без окна: настоящий Claude Code (Haiku) во временной папке,
разрешения идут через mike_mcp.py → мост. Тратит немного лимита.
Запуск: python tests\\integration_code.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))
import code_agent  # noqa: E402

code_agent.PROJECTS_FILE = os.path.join(tempfile.mkdtemp(), "projects.json")   # не трогаем ваши проекты
asked = []


def on_request(p):
    asked.append((p["tool_name"], str(p.get("input", {}))[:80]))
    print(f"  [разрешение] {p['tool_name']} -> разрешаю", flush=True)
    return {"allow": True}


events = []
bridge = code_agent.Bridge(on_request)
cfg = bridge.write_mcp_config()
s = code_agent.CodeSession(lambda: os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe"),
                           lambda e: (events.append(e), print(f"  [{e['t']}] {e.get('title') or e.get('text', '')[:100]}", flush=True)
                                      if e["t"] != "text_delta" else None))
proj = tempfile.mkdtemp(prefix="mike_code_test_")
s.set_project(proj)
s.model = "haiku"
s.effort = "low"   # проверка, а не работа: минимум лимита
r = s.run("Создай файл hello.py, который печатает 'Привет от Mike', запусти его через python и скажи, что он вывел.", cfg)
print("\nИТОГ:", r)
print("файл создан:", os.path.exists(os.path.join(proj, "hello.py")))
print("запрошено разрешений:", asked)
print("сессия сохранена:", bool(s.session_id()))
r2 = s.run("Какой файл ты только что создал? Ответь одним словом.", cfg)   # продолжение той же сессии
print("продолжение сессии:", r2["text"][:80])
os._exit(0 if os.path.exists(os.path.join(proj, "hello.py")) and asked else 1)
