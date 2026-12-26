"""Turns whispered speech into the user's normal voice, by swapping each 20 ms of sound for the closest
moments in the user's own recordings (kNN-VC)."""
from functools import lru_cache

import numpy as np
import onnxruntime

from . import models
from .sound import FRAME, RATE

BEFORE, NOW, AFTER = 12, 6, 2  # frames of context, output (a multiple of 128 samples) and lookahead
WINDOW = (BEFORE + NOW + AFTER) * FRAME + 80
WARMUP = 4  # context frames the vocoder needs
INPUT_DB = -24.0
SHIFT = 160  # samples; covers one cycle of a voice as low as 100 Hz


@lru_cache(maxsize=2)
def _session(name: str) -> onnxruntime.InferenceSession:
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return onnxruntime.InferenceSession(models.path(name), options, providers=["CPUExecutionProvider"])


def _features(window: np.ndarray) -> np.ndarray:
    padded = np.pad(window, 40).astype(np.float32)
    return _session("encoder.int8.onnx").run(None, {"wav": padded[None]})[0][0]


def _vocode(features: np.ndarray) -> np.ndarray:
    return _session("vocoder.onnx").run(None, {"feat": features[None].astype(np.float32)})[0][0, 0]


def features_of(x: np.ndarray, progress=lambda done: None) -> np.ndarray:
    """Features of a whole recording, computed in the same windows as live sound."""
    frames = len(x) // FRAME
    padded = np.concatenate([np.zeros(BEFORE * FRAME, np.float32), x[: frames * FRAME],
                             np.zeros((NOW + AFTER) * FRAME, np.float32)])
    lead = 8
    parts, step = [], BEFORE + NOW - lead
    for start in range(0, frames, step):
        at = max(0, start - lead)
        window = padded[(at + BEFORE) * FRAME :][: WINDOW - 80]
        window = np.pad(window, (0, WINDOW - 80 - len(window)))
        parts.append(_features(window)[start - at : start - at + step])
        progress(min(1.0, (start + step) / frames))
    return np.concatenate(parts)[:frames]


class Rebuilder:
    def __init__(self, keys: np.ndarray, values: np.ndarray, output_gain: float = 1.0):
        keys = keys.astype(np.float32)
        self._keys = (keys / (np.linalg.norm(keys, axis=1, keepdims=True) + 1e-9)).T
        self._values = values.astype(np.float32)
        self._gain = output_gain

    def convert(self, window: np.ndarray, extra: int = 0, follow: np.ndarray | None = None) -> np.ndarray:
        """`window` holds BEFORE+NOW+AFTER frames of whisper; returns the NOW frames, plus `extra` samples.
        `follow` is how the previous piece carried on; the new one is shifted a few ms to line up with it."""
        found = _features(window)[BEFORE - WARMUP :]
        found = found / (np.linalg.norm(found, axis=1, keepdims=True) + 1e-9)
        closeness = found @ self._keys
        best = np.argpartition(-closeness, 4, axis=1)[:, :4]
        wav = _vocode(self._values[best].mean(1)) * self._gain
        start = WARMUP * FRAME + (_best_shift(wav, WARMUP * FRAME, follow) if follow is not None else 0)
        return wav[start : start + NOW * FRAME + extra]


def _best_shift(wav: np.ndarray, start: int, follow: np.ndarray) -> int:
    """How far to move `start` so that the sound there best matches `follow`."""
    if not follow.any():
        return 0
    places = np.lib.stride_tricks.sliding_window_view(wav[start - SHIFT : start + SHIFT + len(follow)], len(follow))
    return int(np.argmax(places @ follow / (np.linalg.norm(places, axis=1) + 1e-6))) - SHIFT


__all__ = ["Rebuilder", "features_of", "WINDOW", "RATE"]
