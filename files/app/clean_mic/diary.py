"""A small record of what the app was doing, so a crash can be traced. Holds no sound and nothing you said."""
import faulthandler
import os
import platform
import time
from pathlib import Path

NAME, PREVIOUS = "activity.log", "activity.previous.log"
_file = None


def start(folder: Path) -> None:
    """Begin a new record and keep the last one. A hard crash writes its own trace at the end."""
    global _file
    from . import __version__
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / NAME).exists():
            (folder / NAME).replace(folder / PREVIOUS)
        _file = open(folder / NAME, "w", encoding="utf-8", buffering=1)
        faulthandler.enable(_file)
    except OSError:  # never a reason not to start
        _file = None
    note(f"Clean Mic {__version__}, {platform.platform()}, {platform.processor()}, {os.cpu_count()} processors")


def note(text: str) -> None:
    if _file:
        try:
            _file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except (OSError, ValueError):
            pass


def end() -> None:
    global _file
    note("closed normally")
    if _file:
        faulthandler.disable()
        _file.close()
        _file = None
