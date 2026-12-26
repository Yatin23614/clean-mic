"""Connects the engine to the real microphone and to the virtual cable that meeting apps listen to."""
import threading
from collections import deque

import numpy as np
import sounddevice as sd

from .sound import RATE

BLOCK = 256
CABLE_IN = "cable input"  # we play into this; meeting apps see it as "CABLE Output"
MAX_BACKLOG = RATE // 2  # never fall more than half a second behind
START_CUSHION = {False: RATE // 16, True: RATE // 11}  # rebuilding is more work, so it needs more
MAX_CUSHION = int(RATE * 0.35)


class DeviceProblem(Exception):
    """A sound device can't be used. The message is written for the user."""


def _devices(kind: str) -> list[tuple[int, str]]:
    """Input or output devices, one entry each. Windows lists every device once per sound system; prefer WASAPI."""
    try:
        apis, found = sd.query_hostapis(), sd.query_devices()
    except sd.PortAudioError as error:
        raise DeviceProblem("Windows didn't let me list your sound devices. Restart the app and try again.") from error
    wanted = [i for i, api in enumerate(apis) if "WASAPI" in api["name"]] or list(range(len(apis)))[:1]
    return [(i, d["name"]) for i, d in enumerate(found) if d[f"max_{kind}_channels"] > 0 and d["hostapi"] in wanted]


def list_mics() -> list[tuple[int, str]]:
    """Real microphones, the one Windows uses by default first."""
    found = [(i, name) for i, name in _devices("input") if "cable" not in name.lower()]
    usual = {api.get("default_input_device") for api in sd.query_hostapis()}
    return sorted(found, key=lambda mic: mic[0] not in usual)


def find_cable() -> int | None:
    return next((i for i, name in _devices("output") if CABLE_IN in name.lower()), None)


def _shared():
    """Lets Windows convert to and from 16 kHz for us."""
    return sd.WasapiSettings(auto_convert=True) if hasattr(sd, "WasapiSettings") and _is_windows() else None


def _is_windows() -> bool:
    import sys
    return sys.platform == "win32"


def _open(stream, what: str, **options):
    try:
        opened = stream(samplerate=RATE, dtype="float32", latency="low", extra_settings=_shared(), **options)
        opened.start()
        return opened
    except (sd.PortAudioError, ValueError) as error:
        raise DeviceProblem(f"I couldn't open {what}. Check that it's plugged in, that no other app is using it "
                            "exclusively, and that Windows allows desktop apps to use the microphone.") from error


class Recorder:
    """Records the microphone until stopped."""

    def __init__(self, mic: int):
        self._parts: list[np.ndarray] = []
        self.level = 0.0
        self._stream = _open(sd.InputStream, "your microphone", device=mic, channels=1, callback=self._heard)

    def _heard(self, data, frames, time, status) -> None:
        x = data[:, 0].copy()
        self._parts.append(x)
        self.level = float(np.sqrt((x**2).mean()))

    def take(self) -> np.ndarray:
        """Everything heard since the last take."""
        parts, self._parts = self._parts, []
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)

    def stop(self) -> np.ndarray:
        self._stream.stop()
        self._stream.close()
        return self.take()


def _speakers() -> int | None:
    """None for the usual speakers. Installing VB-CABLE can make the cable itself the usual one, and sound played there
    is never heard, so then the first real speakers are used."""
    usual = sd.query_devices(kind="output")["name"].lower()
    if CABLE_IN not in usual and "cable in" not in usual:
        return None
    return next((i for i, name in _devices("output") if "cable" not in name.lower()), None)


def play(x: np.ndarray) -> None:
    """Play through the normal speakers without waiting for the end."""
    try:
        speakers = _speakers()
        sd.play(x, RATE, device=speakers, extra_settings=None if speakers is None else _shared())
    except (sd.PortAudioError, ValueError) as error:
        raise DeviceProblem("I couldn't play sound. Check that speakers or headphones are connected.") from error


class Live:
    """Microphone -> engine -> cable, until stopped. If the computer can't keep up, old sound is dropped
    instead of the delay growing."""

    def __init__(self, engine, mic: int, cable: int):
        self._engine = engine
        self._waiting: deque[np.ndarray] = deque()
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._out = np.zeros(0, np.float32)
        self._playing = False
        self._mode = engine.sound_normal
        self._cushion = START_CUSHION[self._mode]  # sound held ready, so uneven processing time is never heard
        self._running = True
        self.dropped = 0
        self.problem: str | None = None
        self._mic = _open(sd.InputStream, "your microphone", device=mic, channels=1, blocksize=BLOCK,
                          callback=self._heard)
        try:
            self._cable = _open(sd.OutputStream, "the virtual cable", device=cable, channels=1, blocksize=BLOCK,
                                callback=self._wanted)
        except DeviceProblem:
            self._mic.close()
            raise
        self._worker = threading.Thread(target=self._work, daemon=True)
        self._worker.start()

    def _heard(self, data, frames, time, status) -> None:
        self._waiting.append(data[:, 0].copy())
        self._ready.set()

    def _work(self) -> None:
        while self._running:
            if not self._ready.wait(0.2):
                continue
            self._ready.clear()
            parts = []
            while self._waiting:
                parts.append(self._waiting.popleft())
            if not parts:
                continue
            x = np.concatenate(parts)
            if len(x) > MAX_BACKLOG:
                self.dropped += len(x) - MAX_BACKLOG
                x = x[-MAX_BACKLOG:]
            try:
                y = self._engine.push(x)
            except Exception as error:  # keep the window alive and say what happened
                self.problem = f"Sound processing stopped: {error}"
                self._running = False
                return
            with self._lock:
                self._out = np.concatenate([self._out, y])[-(MAX_BACKLOG + self._cushion):]

    def _wanted(self, data, frames, time, status) -> None:
        with self._lock:
            if self._mode != self._engine.sound_normal:
                self._mode = self._engine.sound_normal
                self._cushion = START_CUSHION[self._mode]
            if not self._playing and len(self._out) >= self._cushion + frames:
                self._playing = True
            if self._playing and len(self._out) >= frames:
                data[:, 0], self._out = self._out[:frames], self._out[frames:]
                return
            if self._playing:  # ran dry: this computer needs a little more time, so hold more ready
                self._playing = False
                self._cushion = min(self._cushion + RATE // 50, MAX_CUSHION)
        data.fill(0)

    @property
    def alive(self) -> bool:
        """False once a device has been unplugged or processing has failed."""
        return self._running and self._mic.active and self._cable.active

    def stop(self) -> None:
        self._running = False
        for stream in (self._mic, self._cable):
            try:
                stream.stop()
                stream.close()
            except sd.PortAudioError:
                pass  # already gone, for example unplugged
        self._worker.join(2)
