"""Динамическая мультиагентная система Mike (только локальные модели Ollama, квоты 6 ГБ VRAM / 16 ГБ RAM)."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import threading

import local_llm
import performance

SPECIALIZATIONS = {
    "researcher": "Исследователь: поиск фактов, документации и контекста без изменения файлов.",
    "architect": "Архитектор: проектирование структуры модулей, интерфейсов и рисков.",
    "coder": "Программист: реализация изменений в коде с учётом существующих правил.",
    "tester": "Тестировщик: составление и проверка тестов, поиск регрессий.",
    "security_auditor": "Аудитор безопасности: проверка разрешений, путей, секретов и опасных вызовов.",
    "analyst": "Аналитик: сравнение вариантов, оценка производительности и ограничений.",
    "tech_writer": "Технический писатель: обновление документации и инструкций.",
}

_KEYWORDS = {
    "researcher": ("найди", "исследуй", "изучи", "документац", "источник", "сравни"),
    "architect": ("архитектур", "спроектируй", "структур", "модул", "дизайн"),
    "coder": ("реализуй", "напиши", "исправь", "добавь", "код", "рефактор", "баг"),
    "tester": ("тест", "проверь", "покрыт", "регресс", "ci"),
    "security_auditor": ("безопасн", "уязвим", "разрешен", "аудит", "секрет", "доступ"),
    "analyst": ("проанализируй", "оцени", "производительност", "метрик", "нагрузк"),
    "tech_writer": ("документ", "инструкц", "readme", "roadmap", "опиши"),
}


class MultiAgentCoordinator:
    """Координатор субагентов: динамический подбор ролей, блокировка конфликтующих файлов и контроль ресурсов."""

    def __init__(self, *, activity=None, runner=None):
        self.activity = activity
        self.runner = runner or self._default_ollama_runner
        self._file_locks = {}
        self._locks_guard = threading.Lock()

    def _lock_for_file(self, path: str) -> threading.Lock:
        norm = os.path.normcase(os.path.abspath(path))
        with self._locks_guard:
            if norm not in self._file_locks:
                self._file_locks[norm] = threading.Lock()
            return self._file_locks[norm]

    @staticmethod
    def select_specializations(task: str) -> list:
        """Динамически определить нужные специализации субагентов по сути задачи."""
        low = str(task or "").lower()
        selected = []
        for role, hints in _KEYWORDS.items():
            if any(h in low for h in hints):
                selected.append(role)
        if not selected:
            selected = ["analyst", "coder"]
        return selected

    @staticmethod
    def _default_ollama_runner(role: str, prompt: str, *, model: str, context: str = "") -> str:
        messages = [
            {"role": "system", "content": f"Ты субагент Mike ({SPECIALIZATIONS.get(role, role)}). Отвечай кратко и по делу."},
            {"role": "user", "content": (f"Контекст:\n{context}\n\n" if context else "") + prompt},
        ]
        res = local_llm.chat(messages, model=model)
        return str((res.get("message") or {}).get("content") or "").strip()

    def run_task(
        self,
        task: str,
        *,
        subtasks: list = None,
        model: str = None,
        context: str = "",
        profile: str = None,
    ) -> dict:
        """Выполнить мультиагентную задачу с учётом лимитов VRAM/RAM и конфликтов по файлам."""
        limits = performance.recommend_execution_limits(profile)
        chosen_model = model or local_llm.resolve_model("default")
        if not subtasks:
            roles = self.select_specializations(task)
            subtasks = [
                {"role": r, "prompt": f"Задача: {task}\nВыполни свою часть как {r}.", "target_files": [], "mutating": r == "coder"}
                for r in roles
            ]

        task_record = None
        if self.activity:
            task_record = self.activity.create_task(
                f"Мультиагентная задача: {task[:80]}",
                kind="multi_agent",
                model_used=chosen_model,
                safe_to_resume=not any(st.get("mutating") for st in subtasks),
            )

        # Проверяем конфликты по целевым файлам и ограничения ресурсов
        all_targets = [os.path.normcase(os.path.abspath(f)) for st in subtasks for f in st.get("target_files", [])]
        has_file_conflict = len(all_targets) != len(set(all_targets))
        has_mutating = any(st.get("mutating") for st in subtasks)
        max_workers = 1 if (has_file_conflict or has_mutating or not limits["allow_parallel_heavy"]) else limits["max_parallel_agents"]

        results = []

        def _exec_one(idx: int, st: dict) -> dict:
            role = st.get("role", "analyst")
            targets = st.get("target_files") or []
            locks = [self._lock_for_file(p) for p in sorted(set(targets))]
            for lk in locks:
                lk.acquire()
            try:
                out = self.runner(role, st["prompt"], model=chosen_model, context=context)
                return {"index": idx, "role": role, "ok": True, "output": out, "target_files": targets}
            except Exception as exc:
                return {"index": idx, "role": role, "ok": False, "output": "", "error": f"{type(exc).__name__}: {exc}", "target_files": targets}
            finally:
                for lk in reversed(locks):
                    lk.release()

        if max_workers <= 1 or len(subtasks) <= 1:
            for idx, st in enumerate(subtasks):
                results.append(_exec_one(idx, st))
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = {pool.submit(_exec_one, idx, st): idx for idx, st in enumerate(subtasks)}
                for fut in as_completed(futs):
                    results.append(fut.result())
            results.sort(key=lambda r: r["index"])

        all_ok = all(r["ok"] for r in results)
        summary = "\n\n".join(
            f"[{r['role']}] {r['output'] if r['ok'] else 'Ошибка: ' + r.get('error', '')}"
            for r in results
        )
        if self.activity and task_record:
            self.activity.update_task(
                task_record["id"],
                status="completed" if all_ok else "error",
                progress=100,
                subagents=[{"role": r["role"], "ok": r["ok"]} for r in results],
                result_summary=summary[:4000],
            )
        return {
            "ok": all_ok,
            "model": chosen_model,
            "execution_mode": "sequential" if max_workers <= 1 else f"parallel({max_workers})",
            "limits": limits,
            "subagents": results,
            "summary": summary,
        }
