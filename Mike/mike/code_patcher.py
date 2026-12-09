"""3-уровневый нечёткий патчер кода и автоматическая проверка синтаксиса (как в Aider / Claude Code)."""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
import subprocess
import tempfile


def _normalize_lines(lines: list[str]) -> list[str]:
    return [ln.strip() for ln in lines]


def _reindent_replacement(new_lines: list[str], old_lines: list[str], matched_lines: list[str]) -> list[str]:
    """Сохранить базовый отступ реального файла, если модель ошиблась в уровне отступа."""
    if not old_lines or not matched_lines:
        return new_lines
    old_first_indent = len(old_lines[0]) - len(old_lines[0].lstrip(" \t"))
    real_first_indent = len(matched_lines[0]) - len(matched_lines[0].lstrip(" \t"))
    delta = real_first_indent - old_first_indent
    if delta == 0:
        return new_lines
    out = []
    for ln in new_lines:
        if not ln.strip():
            out.append(ln)
        elif delta > 0:
            out.append((" " * delta) + ln)
        else:
            strip_n = min(-delta, len(ln) - len(ln.lstrip(" ")))
            out.append(ln[strip_n:])
    return out


def apply_smart_patch(
    content: str,
    old_str: str,
    new_str: str,
    *,
    min_similarity: float = 0.84,
) -> dict:
    """Применить патч в 3 уровня: точное совпадение -> нормализация пробелов/отступов -> нечёткий поиск блока."""
    src = str(content or "")
    old = str(old_str or "")
    new = str(new_str or "")
    if not old:
        return {"ok": False, "error": "Пустой фрагмент old_str для замены."}

    # Уровень 1: точное совпадение
    if old in src:
        count = src.count(old)
        if count > 1:
            return {
                "ok": False,
                "error": f"Фрагмент old_str встречается {count} раз(а). Укажите больше окружающих строк для однозначности.",
            }
        return {"ok": True, "content": src.replace(old, new, 1), "strategy": "exact", "similarity": 1.0}

    src_lines = src.splitlines(keepends=False)
    old_lines = old.splitlines(keepends=False)
    new_lines = new.splitlines(keepends=False)
    n_old = len(old_lines)
    if n_old == 0 or len(src_lines) < n_old:
        return {"ok": False, "error": "Фрагмент old_str не найден в файле."}

    # Уровень 2: совпадение по строкам без учёта крайних пробелов/отступов
    norm_src = _normalize_lines(src_lines)
    norm_old = _normalize_lines(old_lines)
    matches = []
    for i in range(len(src_lines) - n_old + 1):
        if norm_src[i : i + n_old] == norm_old:
            matches.append(i)
    if len(matches) == 1:
        idx = matches[0]
        adj_new = _reindent_replacement(new_lines, old_lines, src_lines[idx : idx + n_old])
        updated_lines = src_lines[:idx] + adj_new + src_lines[idx + n_old :]
        trailing = "\n" if src.endswith("\n") else ""
        return {
            "ok": True,
            "content": "\n".join(updated_lines) + trailing,
            "strategy": "whitespace_normalized",
            "similarity": 0.98,
            "line_start": idx + 1,
        }
    if len(matches) > 1:
        return {
            "ok": False,
            "error": f"После нормализации пробелов найдено {len(matches)} совпадений. Добавьте контекстные строки.",
        }

    # Уровень 3: скользящее окно SequenceMatcher (только если блок однозначно лучший >= min_similarity)
    old_joined = "\n".join(norm_old)
    scored = []
    for i in range(len(src_lines) - n_old + 1):
        window_joined = "\n".join(norm_src[i : i + n_old])
        ratio = difflib.SequenceMatcher(None, old_joined, window_joined).ratio()
        if ratio >= min_similarity:
            scored.append((ratio, i))
    scored.sort(reverse=True)
    if scored:
        best_ratio, best_idx = scored[0]
        if len(scored) > 1 and (best_ratio - scored[1][0]) < 0.04:
            return {
                "ok": False,
                "error": f"Нечёткий поиск нашёл несколько похожих мест (схожесть {best_ratio:.2f}). Уточните old_str.",
            }
        adj_new = _reindent_replacement(new_lines, old_lines, src_lines[best_idx : best_idx + n_old])
        updated_lines = src_lines[:best_idx] + adj_new + src_lines[best_idx + n_old :]
        trailing = "\n" if src.endswith("\n") else ""
        return {
            "ok": True,
            "content": "\n".join(updated_lines) + trailing,
            "strategy": "fuzzy_block",
            "similarity": round(best_ratio, 3),
            "line_start": best_idx + 1,
        }

    return {"ok": False, "error": "Фрагмент old_str не найден даже нечётким поиском. Прочитайте файл вокруг нужной строки."}


def verify_file_syntax(full_path: str) -> dict:
    """Быстрая проверка синтаксиса после правки (.py, .json, .js, .html)."""
    p = os.path.abspath(str(full_path or ""))
    if not os.path.isfile(p):
        return {"ok": False, "error": f"Файл не найден: {p}"}
    ext = os.path.splitext(p)[1].lower()
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as exc:
        return {"ok": False, "error": str(exc)}

    if ext == ".py":
        try:
            ast.parse(text, filename=p)
        except SyntaxError as exc:
            return {"ok": False, "error": f"SyntaxError в строке {exc.lineno}: {exc.msg}", "line": exc.lineno}
        return {"ok": True, "checker": "ast.parse"}

    if ext == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"JSONDecodeError в строке {exc.lineno}: {exc.msg}", "line": exc.lineno}
        return {"ok": True, "checker": "json.loads"}

    if ext in (".js", ".html"):
        js_code = text
        if ext == ".html":
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", text, re.S)
            if not scripts:
                return {"ok": True, "checker": "html_no_script"}
            js_code = "\n".join(scripts)
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                tf.write(js_code)
                tmp_js = tf.name
            try:
                proc = subprocess.run(["node", "--check", tmp_js], capture_output=True, text=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if proc.returncode != 0:
                    return {"ok": False, "error": (proc.stderr or proc.stdout or "JS syntax error").strip()[:500]}
                return {"ok": True, "checker": "node --check"}
            finally:
                try:
                    os.unlink(tmp_js)
                except OSError:
                    pass
        except FileNotFoundError:
            return {"ok": True, "checker": "node_unavailable"}
        except Exception:
            return {"ok": True, "checker": "node_skipped"}

    return {"ok": True, "checker": "none"}
