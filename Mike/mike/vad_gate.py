"""Дешёвый энергетический порог перед нейросетевым детектором речи."""


MIN_RMS = 0.0008
NOISE_MULTIPLIER = 1.25


def should_run_vad(rms: float, noise_floor: float) -> bool:
    """Тишину около адаптивного шумового пола не отправлять в Silero."""
    return float(rms) > max(float(noise_floor) * NOISE_MULTIPLIER, MIN_RMS)
