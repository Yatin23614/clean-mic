"""Recognises whether a stretch of speech is the user."""
from functools import lru_cache

import numpy as np
import sherpa_onnx

from . import models
from .sound import FRAME, RATE, frame_db

CLIP = int(1.2 * RATE)
WHISPER_CLIP = 3 * RATE
ENOUGH = int(0.8 * RATE)
PAUSE = int(0.3 * RATE)
RECHECK = int(0.2 * RATE)
WARY_FOR = 10 * RATE
WARY_ENOUGH = int(0.5 * RATE)
FAINT = 0.18  # about -15 dB
CLEARLY = 0.1  # this far under the threshold is certainly someone else


@lru_cache(maxsize=1)
def _extractor():
    return sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=models.path("voiceprint.onnx"), num_threads=1)
    )


def voiceprint(x: np.ndarray) -> np.ndarray:
    stream = _extractor().create_stream()
    stream.accept_waveform(RATE, x)
    stream.input_finished()
    v = np.array(_extractor().compute(stream), np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def learn(x: np.ndarray) -> tuple[np.ndarray, float]:
    """Average print over short clips, and how alike the user's own weakest clips are."""
    db = frame_db(x)
    x = x[: len(db) * FRAME][np.repeat(db > np.percentile(db, 95) - 25, FRAME)]  # pauses blur the print
    prints = np.array([voiceprint(x[i : i + CLIP]) for i in range(0, len(x) - CLIP + 1, CLIP)])
    mean = prints.mean(0)
    mean /= np.linalg.norm(mean)
    return mean, float(np.percentile(prints @ mean, 5))


class Gate:
    """Says how loud the current speaker should be: 1 for the user, 0 for someone else.

    Each new utterance starts at 1, so the user is never cut off while the evidence builds up. The exception is
    the few seconds after someone with a similar voice was caught: then it starts faint until confirmed.
    With trusting=False (for whispers, which look like room noise) it stays wary until the user has been recognised
    once, and gathers more evidence, across pauses, because short whispers say little about who is whispering."""

    def __init__(self, print_: np.ndarray, threshold: float, trusting: bool = True):
        self._print, self._threshold, self._trusting = print_, threshold, trusting
        self._clip = CLIP if trusting else WHISPER_CLIP
        self.recognised = False  # whether the last voice that was checked was the user's
        self.reset()

    def reset(self) -> None:
        self._wary = 0 if self._trusting else 1
        self._rejected = True
        self._new_utterance()

    def _new_utterance(self) -> None:
        if not self._trusting and not self._rejected:
            self._quiet = 0
            return
        self._rejected = False
        self._heard = np.zeros(0, np.float32)
        self._total = self._quiet = self._unchecked = self._doubts = 0
        self.volume = FAINT if self._wary > 0 else 1.0

    def _likeness(self, x: np.ndarray) -> float:
        return float(self._print @ voiceprint(x))

    def feed(self, x: np.ndarray, floor_db: float) -> float:
        if self._trusting:
            self._wary = max(0, self._wary - len(x))
        db = frame_db(x)
        speaking = np.repeat(db > floor_db, FRAME)
        if not speaking.any():
            self._quiet += len(x)
            if self._quiet >= PAUSE:
                self._new_utterance()
            return self.volume
        self._quiet = 0
        new = x[: len(speaking)][speaking]
        self._heard = np.concatenate([self._heard, new])[-self._clip :]
        self._total += len(new)
        self._unchecked += len(new)
        if self._total >= (WARY_ENOUGH if self._wary else ENOUGH) and self._unchecked >= RECHECK:
            self._unchecked = 0
            likeness = self._likeness(self._heard)
            if likeness < self._threshold and len(self._heard) > ENOUGH:
                likeness = max(likeness, self._likeness(self._heard[-ENOUGH:]))
            self._judge(likeness)
        return self.volume

    def _judge(self, likeness: float) -> None:
        """One close call must never mute the user, so blocking takes clear or repeated evidence."""
        if likeness >= self._threshold:
            self._doubts, self._rejected = 0, False
            self.recognised, self.volume, self._wary = True, 1.0, 0
            return
        self._doubts += 1
        if self._total >= ENOUGH and (likeness < self._threshold - CLEARLY or self._doubts >= 3):
            self.recognised, self.volume, self._wary = False, 0.0, WARY_FOR
            self._rejected = True
