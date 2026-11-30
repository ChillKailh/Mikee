"""Значок Mike в области уведомлений (трее): быстрый доступ без окна."""
import threading

from PIL import Image, ImageDraw
import pystray

COLORS = {"idle": (63, 224, 255), "listening": (255, 181, 74), "thinking": (139, 157, 255),
          "speaking": (120, 240, 255), "off": (110, 130, 150)}


def make_icon(rgb, size=64) -> Image.Image:
    """Мини-«реактор»: тёмный круг, светящееся кольцо и ядро."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, size - 2, size - 2), fill=(6, 12, 22, 255), outline=rgb + (255,), width=4)
    d.ellipse((14, 14, size - 14, size - 14), outline=rgb + (200,), width=5)
    d.ellipse((24, 24, size - 24, size - 24), fill=rgb + (255,))
    return img


class Tray:
    def __init__(self, actions: dict, state_getters: dict):
        """actions: open, settings, toggle_wake, set_mode(level), restart, quit.
        state_getters: wake() -> bool, mode() -> 'auto'|'fast'|'default'|'deep'."""
        self.a, self.g = actions, state_getters
        self._images = {k: make_icon(v) for k, v in COLORS.items()}
        mode_item = lambda label, m: pystray.MenuItem(  # noqa: E731
            label, lambda: self.a["set_mode"](m), checked=lambda _: self.g["mode"]() == m, radio=True)
        menu = pystray.Menu(
            pystray.MenuItem("Открыть Mike", lambda: self.a["open"](), default=True),
            pystray.MenuItem("Слушать слово «Майк»", lambda: self.a["toggle_wake"](),
                             checked=lambda _: self.g["wake"]()),
            pystray.MenuItem("Модель Mike", pystray.Menu(
                mode_item("Авто", "auto"), mode_item("Быстрая (Qwen 2B)", "fast"),
                mode_item("Обычная (Qwen 4B)", "default"), mode_item("Глубокая (Qwen 9B)", "deep"))),
            pystray.MenuItem("Настройки", lambda: self.a["settings"]()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Перезапустить", lambda: self.a["restart"]()),
            pystray.MenuItem("Выход", lambda: self.a["quit"]()),
        )
        self.icon = pystray.Icon("Mike", self._images["idle"], "Mike — голосовой ассистент", menu)

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True).start()

    def status(self, name: str):
        try:
            self.icon.icon = self._images.get(name, self._images["idle"])
            self.icon.title = {"idle": "Mike — жду команду", "listening": "Mike — слушаю",
                               "thinking": "Mike — думаю", "speaking": "Mike — говорю"}.get(name, "Mike")
        except Exception:
            pass

    def notify(self, text: str, title: str = "Mike"):
        try:
            self.icon.notify(text, title)
        except Exception:
            pass

    def refresh(self):
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass
