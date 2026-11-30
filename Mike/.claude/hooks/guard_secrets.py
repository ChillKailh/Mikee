"""Хук PreToolUse: Claude Code не читает, не правит и не выводит секреты Mike.
Срабатывает всегда, в отличие от правил в CLAUDE.md. Код выхода 2 — действие запрещено,
текст из stderr Claude видит как причину."""
import json
import re
import sys

# файлы с ключами и токенами (см. .gitignore, раздел «секреты»)
SECRET = re.compile(
    r"(fish_api_key\.txt|telegram_token\.txt|telegram\.json|telegram_old_webhook\.txt|notes_key\.txt"
    r"|\.secret\b|\.key\b|\.pem\b|credentials[^\\/\s]*\.json|(^|[\\/\s'\"])token[^\\/\s]*\.json"
    r"|(^|[\\/\s'\"])\.env(\.|\b))",
    re.IGNORECASE)


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    if tool == "Bash":
        target = str(inp.get("command", ""))
    else:   # у Grep pattern — это текст для поиска, а не имя файла: проверяем только пути
        keys = ("file_path", "path", "notebook_path", "glob") + (("pattern",) if tool == "Glob" else ())
        target = " ".join(str(inp.get(k, "")) for k in keys)
    m = SECRET.search(target)
    if not m:
        return 0
    print(f"Заблокировано хуком guard_secrets: «{m.group(0).strip()}» — файл с секретами Mike. "
          "Не читай, не правь и не выводи его. Если без него никак, попроси пользователя сделать это самому.",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
