"""What the app has learned about the user's voice. Kept only on this computer."""
import os
import shutil
import wave
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import rebuild, voiceprint
from .sound import RATE, frame_db, gain, level_db, simulate_whisper, voiced_fraction

NEED_NORMAL = 40  # seconds of actual speech
NEED_WHISPER = 5


class BadSample(Exception):
    """The recording can't be used. The message is written for the user."""


@dataclass
class Profile:
    usual_db: float
    whisper_db: float
    normal_print: np.ndarray
    normal_threshold: float
    whisper_print: np.ndarray
    whisper_threshold: float
    keys: np.ndarray
    values: np.ndarray
    rebuilt_gain: float
    normal_sample: np.ndarray

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / "profile.part.npz"
        np.savez(part, **asdict(self))
        part.replace(folder / "profile.npz")


def default_folder() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "CleanMic"


def load(folder: Path) -> Profile | None:
    try:
        with np.load(folder / "profile.npz", allow_pickle=False) as data:
            values = {k: (float(data[k]) if data[k].ndim == 0 else data[k]) for k in Profile.__annotations__}
        return Profile(**values)
    except (OSError, ValueError, KeyError, EOFError):
        return None
    except Exception as error:  # zipfile.BadZipFile and friends: a damaged file means "not learned yet"
        if type(error).__name__ == "BadZipFile":
            return None
        raise


def delete(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def write_wav(path: Path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def _speech_seconds(x: np.ndarray) -> float:
    db = frame_db(x)
    return float((db > max(level_db(x) - 20, -80)).sum()) / 50


def _at(x: np.ndarray, db: float) -> np.ndarray:
    return np.clip(x * gain(db - level_db(x)), -1, 1).astype(np.float32)


def check_normal(x: np.ndarray) -> None:
    level = level_db(x)
    if level < -80:
        raise BadSample("I couldn't hear anything. Check that the right microphone is selected and not muted.")
    if level < -55:
        raise BadSample("Your normal voice came through too quiet. Move closer or turn the microphone up.")
    if voiced_fraction(x) < 0.25:
        raise BadSample("That didn't sound like normal speech. Please read the sentences aloud.")


def check_whisper(x: np.ndarray, usual_db: float) -> None:
    if level_db(x) < -80 or _speech_seconds(x) < NEED_WHISPER:
        raise BadSample("I couldn't hear enough of your whisper. Whisper a little closer to the microphone.")
    if voiced_fraction(x) > 0.3:
        raise BadSample("That sounded spoken, not whispered. Please whisper the last sentences.")
    if level_db(x) > usual_db - 5:
        raise BadSample("Your whisper was as loud as your voice. Please whisper more softly.")


def build(normal: np.ndarray, whisper: np.ndarray, progress=lambda done: None) -> Profile:
    check_normal(normal)
    if _speech_seconds(normal) < NEED_NORMAL:
        raise BadSample("I need a little more of your normal voice. Please read all the sentences.")
    usual = level_db(normal)
    check_whisper(whisper, usual)

    level = _at(normal, rebuild.INPUT_DB)
    breathy = _at(simulate_whisper(level), rebuild.INPUT_DB)
    values = rebuild.features_of(level, lambda d: progress(d * 0.45)).astype(np.float16)
    keys = rebuild.features_of(breathy, lambda d: progress(0.45 + d * 0.45)).astype(np.float16)

    trial = rebuild.Rebuilder(keys, values)
    size = rebuild.WINDOW - 80
    spoken = [trial.convert(breathy[i : i + size]) for i in range(0, min(len(breathy) - size, RATE * 20), size // 2)]
    rebuilt_gain = gain(usual - level_db(np.concatenate(spoken)))

    normal_print, own = voiceprint.learn(normal)
    whisper_print, own_whisper = voiceprint.learn(_at(whisper, rebuild.INPUT_DB))
    progress(1.0)
    return Profile(
        usual_db=usual, whisper_db=level_db(whisper),
        normal_print=normal_print, normal_threshold=float(np.clip(own - 0.12, 0.35, 0.5)),
        whisper_print=whisper_print, whisper_threshold=float(np.clip(own_whisper - 0.15, 0.28, 0.4)),
        keys=keys, values=values, rebuilt_gain=rebuilt_gain,
        normal_sample=level[: RATE * 15])
