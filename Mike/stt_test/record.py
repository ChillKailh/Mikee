"""Запись тестовых фраз для сравнения моделей распознавания речи.
Перед каждой фразой — короткий сигнал, затем 7 секунд на чтение."""
import os
import sys
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 16000
PHRASES = [
    "Майк, открой блокнот и запусти браузер",
    "Напомни мне завтра в девять утра позвонить в банк",
    "Какая погода будет в Москве на выходных",
    "Напиши скрипт на питоне, который переименует фотографии по дате",
    "Сравни две стратегии продвижения и выбери лучшую для маленького бизнеса",
    "Переключись на умную модель и объясни, как работает нейросеть",
]


def main():
    import winsound
    import numpy as np
    import sounddevice as sd
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mike"))
    import audio_devices
    device = audio_devices.pick("auto")
    print("Микрофон:", audio_devices.name_of(device), flush=True)
    for i, p in enumerate(PHRASES, 1):
        print(f"\n[{i}/{len(PHRASES)}] Прочитайте после сигнала:\n    {p}", flush=True)
        time.sleep(1.5)
        winsound.Beep(1000, 200)
        audio = sd.rec(int(7 * SR), samplerate=SR, channels=1, dtype="int16", device=device)
        sd.wait()
        peak = int(np.abs(audio).max())
        with wave.open(os.path.join(HERE, f"phrase_{i}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(audio.tobytes())
        print("    записано" + ("" if peak > 1500 else "  (очень тихо — говорите ближе к микрофону)"), flush=True)
    winsound.Beep(600, 300)
    print("\nГотово, спасибо!")


if __name__ == "__main__":
    main()
