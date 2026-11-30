"""Подключает библиотеки CUDA (cuBLAS, cuDNN), установленные pip-пакетами nvidia-*,
чтобы Whisper мог работать на видеокарте без отдельной установки CUDA Toolkit."""
import glob
import os
import sys


def setup():
    found = []
    for base in sys.path:
        for d in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
            if os.path.isdir(d) and d not in found:
                found.append(d)
    for d in found:
        try:
            os.add_dll_directory(d)
        except (OSError, AttributeError):
            pass
    if found:
        os.environ["PATH"] = os.pathsep.join(found) + os.pathsep + os.environ.get("PATH", "")
    return found


DLL_DIRS = setup()
