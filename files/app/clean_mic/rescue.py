"""Makes sure isolation never deletes the user.

Isolation compares sound with a voice sample. It works well on the microphone the sample was made with, but it removes
whispers, and on a microphone that sounds different it can remove the user's normal voice too. So whenever it takes
away most of what was said, the untouched sound is compared with the user's voiceprints, which cope with both. If it is
the user, the untouched sound is let through instead."""
import numpy as np

from .isolate import Isolator
from .sound import FRAME, RATE, frame_db, voiced_fraction
from .voiceprint import voiceprint

REMOVED, KEPT = -12.0, -7.0  # dB left after isolation: clearly deleted, clearly fine
ENOUGH, RECHECK, CLIP = RATE, RATE // 2, 3 * RATE  # whispers need the longer clip to be told apart
PAUSE = int(0.3 * RATE)
VOICE_NEEDED = 0.42  # other people reached 0.25 through a different microphone, the user 0.44 and up
WHISPER_NEEDED = 0.38
STRANGER_FOR = 10 * RATE


class SafeIsolator:
    """Like Isolator, with `active` saying whether the untouched sound is being let through."""

    def __init__(self, isolator: Isolator, voice_print: np.ndarray, whisper_print: np.ndarray, floor_db: float):
        self._isolator, self._floor = isolator, floor_db
        self._voice, self._whisper = voice_print, whisper_print
        self.unfamiliar_mic = False  # the user's normal voice was deleted at least once
        self.active = False
        self._stranger = 0
        self.reset()

    def reset(self) -> None:
        self._isolator.reset()
        self._waiting = np.zeros(0, np.float32)
        self._share = float(self.active)
        self._forget()

    def _forget(self) -> None:
        self._deleted = np.zeros(0, np.float32)  # sound that isolation took away, up to CLIP
        self._unchecked = self._quiet = self._kept = 0
        self._rejected = False

    def push(self, x: np.ndarray) -> np.ndarray:
        clean = self._isolator.push(x)
        self._waiting = np.concatenate([self._waiting, x])
        raw, self._waiting = self._waiting[: len(clean)], self._waiting[len(clean) :]
        self._watch(raw, clean)
        if not len(clean) or self._share == self.active == 0:
            return clean
        share = np.full(len(clean), float(self.active), np.float32)
        n = min(len(clean), 320)
        share[:n] = np.linspace(self._share, float(self.active), n, dtype=np.float32)
        self._share = float(self.active)
        return clean * (1 - share) + raw * share

    def _watch(self, raw: np.ndarray, clean: np.ndarray) -> None:
        self._stranger = max(0, self._stranger - len(raw))
        speaking = np.repeat(frame_db(raw) > self._floor, FRAME)
        if not speaking.any():
            self._quiet += len(raw)
            if self._quiet >= PAUSE and self._rejected:  # whoever that was has stopped
                self._forget()
                # On an unfamiliar microphone, start the next sentence with the user let through.
                self.active = self.unfamiliar_mic and not self._stranger
            return
        self._quiet = 0
        said, left = raw[: len(speaking)][speaking], clean[: len(speaking)][speaking]
        change = 10 * np.log10(((left**2).mean() + 1e-12) / ((said**2).mean() + 1e-12))
        if change > KEPT:
            self._kept += len(said)
            if self._kept >= ENOUGH:  # isolation is doing fine
                self._forget()
                self.active = False
            return
        if change > REMOVED:
            return
        self._kept = 0
        self._deleted = np.concatenate([self._deleted, said])[-CLIP:]
        self._unchecked += len(said)
        if len(self._deleted) >= ENOUGH and self._unchecked >= RECHECK:
            self._unchecked = 0
            self._judge()

    def _judge(self) -> None:
        """Was the deleted sound the user?"""
        found = voiceprint(self._deleted)
        if voiced_fraction(self._deleted) < 0.25:
            self.active = float(self._whisper @ found) >= WHISPER_NEEDED
        else:
            self.active = float(self._voice @ found) >= VOICE_NEEDED
            self.unfamiliar_mic = self.unfamiliar_mic or self.active
        self._rejected = not self.active
        self._stranger = 0 if self.active else STRANGER_FOR
