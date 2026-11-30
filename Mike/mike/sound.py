"""Звук Windows без нажатий клавиш: точная громкость, звук отдельных программ, устройство вывода (pycaw, Core Audio)."""
import re


def _com():
    import comtypes
    try:
        comtypes.CoInitialize()        # COM нужен в каждом потоке Mike; повторный вызов безвреден
    except OSError:
        pass


def _speakers():
    from pycaw.pycaw import AudioUtilities
    _com()
    return AudioUtilities.GetSpeakers().EndpointVolume


def get_volume() -> tuple:
    """(громкость в процентах, выключен ли звук)."""
    ev = _speakers()
    return round(ev.GetMasterVolumeLevelScalar() * 100), bool(ev.GetMute())


def set_volume(percent: int) -> int:
    ev = _speakers()
    percent = max(0, min(100, int(percent)))
    ev.SetMasterVolumeLevelScalar(percent / 100, None)
    if percent > 0 and ev.GetMute():
        ev.SetMute(0, None)
    return percent


def change_volume(delta: int) -> int:
    vol, _ = get_volume()
    return set_volume(vol + delta)


def set_mute(on: bool):
    _speakers().SetMute(1 if on else 0, None)


# ---------- звук отдельных программ ----------
APP_ALIASES = {
    "хром": "chrome", "гугл хром": "chrome", "браузер": ("chrome", "msedge", "firefox", "opera", "browser", "yandex"),
    "эдж": "msedge", "edge": "msedge", "файрфокс": "firefox", "яндекс": "browser",
    "спотифай": "spotify", "дискорд": "discord", "телеграм": "telegram", "телеграмм": "telegram",
    "стим": "steam", "игра": None, "ютуб": ("chrome", "msedge", "firefox", "browser"), "зум": "zoom", "вк": "vk",
}


def _sessions(app: str) -> list:
    from pycaw.pycaw import AudioUtilities
    _com()
    key = APP_ALIASES.get(app.strip().lower(), app.strip().lower())
    keys = key if isinstance(key, tuple) else (key,)
    out = []
    for s in AudioUtilities.GetAllSessions():
        if s.Process and any(k and k.replace(" ", "") in s.Process.name().lower() for k in keys):
            out.append(s)
    return out


def set_app_volume(app: str, percent: int = None, delta: int = None, mute: bool = None) -> int:
    """Громкость программы (только своя, общая не меняется). Возвращает, скольким сессиям применили."""
    sessions = _sessions(app)
    for s in sessions:
        v = s.SimpleAudioVolume
        if mute is not None:
            v.SetMute(1 if mute else 0, None)
            continue
        cur = v.GetMasterVolume() * 100
        new = percent if percent is not None else cur + (delta or 0)
        v.SetMasterVolume(max(0, min(100, new)) / 100, None)
        if new > 0:
            v.SetMute(0, None)
    return len(sessions)


def playing_apps() -> list:
    from pycaw.pycaw import AudioUtilities
    _com()
    return sorted({s.Process.name().replace(".exe", "") for s in AudioUtilities.GetAllSessions() if s.Process})


# ---------- устройство вывода ----------
DEVICE_HINTS = {
    "наушник": ("наушник", "headphone", "headset", "гарнитур", "airpods", "buds"),
    "гарнитур": ("гарнитур", "headset", "наушник", "headphone"),
    "колонк": ("динамик", "speaker", "колонк", "realtek"),
    "динамик": ("динамик", "speaker", "realtek"),
    "монитор": ("hdmi", "display", "монитор", "nvidia", "amd high definition", "intel"),
    "телевизор": ("hdmi", "tv", "телевизор", "display"),
    "блютуз": ("bluetooth", "hands-free", "airpods", "buds"),
}


def outputs() -> list:
    """[(id, имя)] — включённые устройства вывода звука."""
    from pycaw.pycaw import AudioUtilities
    from pycaw.constants import EDataFlow, DEVICE_STATE
    _com()
    devs = AudioUtilities.GetAllDevices(data_flow=EDataFlow.eRender.value, device_state=DEVICE_STATE.ACTIVE.value)
    return [(d.id, d.FriendlyName) for d in devs if d.FriendlyName]


def current_output() -> str:
    from pycaw.pycaw import AudioUtilities
    _com()
    return AudioUtilities.GetSpeakers().FriendlyName or ""


def find_output(query: str):
    q = query.lower().strip()
    devs = outputs()
    for stem, hints in DEVICE_HINTS.items():
        if stem in q:
            for dev_id, name in devs:
                if any(h in name.lower() for h in hints):
                    return dev_id, name
    words = [w[:max(3, len(w) - 2)] for w in re.findall(r"[\w]+", q) if len(w) > 2]
    for dev_id, name in devs:
        if words and all(w in name.lower() for w in words):
            return dev_id, name
    return None


def set_output(dev_id: str):
    from pycaw.pycaw import AudioUtilities
    _com()
    AudioUtilities.SetDefaultDevice(dev_id)
