"""The sound path: microphone samples in, cleaned samples out. Knows nothing about devices or windows."""
import tempfile
import threading
from pathlib import Path

import numpy as np

from . import diary, rebuild
from .isolate import LAG, Isolator
from .profile import Profile, write_wav
from .rescue import SafeIsolator
from .sound import FRAME, RATE, frame_db, gain, level_db, voiced_fraction
from .voiceprint import Gate, voiceprint

FADE = 160
RAMP = np.linspace(0, 1, FADE, endpoint=False, dtype=np.float32)
QUIET_ENTER, QUIET_LEAVE = 8.0, 5.0
MAX_BOOST = 30.0
IDLE_HOPS = 5  # about 0.6 s without speech
TONED_HOPS = 3  # about 0.4 s of vocal tone before a whisper counts as quiet speech
TONELESS_HOPS = 3
UNSURE_HOPS = 8  # about 1 s of quiet before normal speech counts as quiet


def _limit(x: np.ndarray) -> np.ndarray:
    return np.clip(x, -0.98, 0.98)


class _Basic:
    """Isolation only. Short delay."""

    hop = 1024
    delay = hop + LAG
    status = "idle"

    def __init__(self, tools: "_Tools", only_me: bool):
        self._tools, self._only_me = tools, only_me
        self._gate_level = 1.0
        self._waiting = np.zeros(0, np.float32)
        if only_me:
            tools.normal.reset()
            tools.normal_gate.reset()

    def push(self, x: np.ndarray) -> np.ndarray:
        if not self._only_me:
            self.status = "normal"
            return x
        self._waiting = np.concatenate([self._waiting, x])
        done = [np.zeros(0, np.float32)]
        while len(self._waiting) >= self.hop:
            y, self.status = self._hop(self._waiting[: self.hop])
            self._waiting = self._waiting[self.hop :]
            done.append(y)
        return np.concatenate(done)

    def _hop(self, x: np.ndarray) -> tuple[np.ndarray, str]:
        y = self._tools.normal.push(x)
        volume = self._tools.own_volume(y)
        y = y * _glide(self._gate_level, volume, len(y))
        self._gate_level = volume
        return y, "normal" if volume else "blocked"


def _glide(a: float, b: float, n: int) -> np.ndarray:
    curve = np.full(n, b, np.float32)
    k = min(n, 2 * FADE)
    curve[:k] = np.linspace(a, b, k, dtype=np.float32)
    return curve


class _Full:
    """Isolation, plus raising or rebuilding quiet speech. Everything is delayed by the same amount, so
    changing between the three routes is seamless."""

    hop = rebuild.NOW * FRAME
    look = rebuild.AFTER * FRAME  # also covers LAG + FADE, which isolation needs
    delay = hop + look
    status = "idle"
    past = RATE * 4 // 5  # history for telling normal, quiet and whispered speech apart; costs no delay
    ahead = hop + rebuild.AFTER * FRAME  # samples the rebuilder sees from the start of a hop

    def __init__(self, tools: "_Tools", only_me: bool):
        self._tools, self._only_me = tools, only_me
        self._raw = np.zeros(self.past, np.float32)  # starts `past` samples before the current hop
        self._clean = np.zeros(0, np.float32)  # isolated sound from the start of the current hop
        self._isolating = False
        self._route, self._quiet_hops, self._toned_hops, self._toneless_hops = "normal", 0, 0, 0
        self._level = tools.profile.usual_db
        self._boost = 0.0
        self._tail = np.zeros(FADE, np.float32)
        self._idle = 99
        self._gate_level = 1.0

    def push(self, x: np.ndarray) -> np.ndarray:
        self._raw = np.concatenate([self._raw, x])
        done = [np.zeros(0, np.float32)]
        while len(self._raw) >= self.past + self.delay:
            y, self.status = self._hop()
            done.append(y)
        return np.concatenate(done)

    def _hop(self) -> tuple[np.ndarray, str]:
        speaking = self._choose_route()
        y, status = self._render(speaking)
        out = y[: self.hop].copy()
        out[:FADE] = self._tail * (1 - RAMP) + out[:FADE] * RAMP
        self._tail = y[self.hop : self.hop + FADE]
        self._raw = self._raw[self.hop :]
        return _limit(out), status

    def _choose_route(self) -> bool:
        """Pick normal, quiet or whisper for this hop. Returns whether anything is being said."""
        p = self._tools.profile
        window = self._raw[: self.past + self.delay]
        db = frame_db(window)
        loud = db > max(self._tools.floor_db, np.percentile(db, 95) - 25)
        if loud[-(self.delay // FRAME) :].mean() < 0.15:
            self._idle += 1
            return self._idle < IDLE_HOPS
        self._idle = 0
        self._level = float(10 * np.log10((10 ** (db[loud] / 10)).mean()))
        below = p.usual_db - self._level
        tone = voiced_fraction(window)
        # A whisper can be nearly as loud as speech, but it has no vocal tone for long stretches.
        toneless = tone < 0.1 and below > 3 and loud.sum() >= 20
        self._toneless_hops = self._toneless_hops + 1 if toneless else 0
        if self._route != "whisper" and self._toneless_hops >= TONELESS_HOPS:
            self._route, self._toned_hops = "whisper", 0
            return True
        if below < (QUIET_ENTER if self._route == "normal" else QUIET_LEAVE) and not (self._route == "whisper" and tone < 0.2):
            self._route, self._quiet_hops = "normal", 0
            return True
        self._quiet_hops += 1
        if self._route == "normal":
            # Sentences start and end softly, so wait for a second opinion unless it is plainly a whisper.
            certain = below > 12 and tone < 0.2 and loud.sum() >= 20
            if not certain and self._quiet_hops < UNSURE_HOPS:
                return True
        if self._route == "whisper":
            # One breathy or noisy moment is not a change of voice.
            self._toned_hops = self._toned_hops + 1 if tone >= 0.35 else 0
            if self._toned_hops < TONED_HOPS:
                return True
        self._toned_hops = 0
        self._route = "whisper" if tone < 0.2 else "quiet"
        return True

    def _render(self, speaking: bool) -> tuple[np.ndarray, str]:
        """This hop plus FADE extra samples, so the next hop can be blended in."""
        raw = self._raw[self.past : self.past + self.hop + FADE]
        if self._route == "whisper":
            self._isolating = False
            return self._rebuilt(speaking)
        if not self._only_me and (self._route == "normal" or not speaking):
            self._isolating = False
            return self._raised(raw, 0.0), "normal"
        return self._isolated(raw, speaking)

    def _rebuilt(self, speaking: bool) -> tuple[np.ndarray, str]:
        # No isolation here: it damages whispers, and matching against the user's own voice already drops noise.
        t = self._tools
        heard = self._raw[self.past + self.ahead - self.hop : self.past + self.ahead]
        volume = t.whisper_gate.feed(heard, t.floor_db)
        self._gate_level = volume if speaking else 0.0
        if not self._gate_level:
            return np.zeros(self.hop + FADE, np.float32), "idle" if volume else "blocked"
        window = self._raw[self.past - rebuild.BEFORE * FRAME : self.past + self.ahead] * gain(rebuild.INPUT_DB - self._level)
        return t.rebuilder.convert(np.clip(window, -1, 1), FADE, self._tail) * volume, "rebuilding"

    def _isolated(self, raw: np.ndarray, speaking: bool) -> tuple[np.ndarray, str]:
        t, n = self._tools, self.hop + FADE
        if self._isolating:
            new = self._raw[self.past + self.look : self.past + self.delay]
        else:
            t.normal.reset()
            t.normal_gate.reset()
            self._clean = np.zeros(0, np.float32)
            new = self._raw[self.past : self.past + self.delay]
            self._isolating = True
        fresh = t.normal.push(new)
        self._clean = np.concatenate([self._clean, fresh])
        volume = t.own_volume(fresh)
        if volume < 1 and not self._only_me:
            y, status = self._raised(raw, 0.0), "normal"  # other people are welcome, but not boosted
        else:
            # Only raise a voice already recognised as the user's, never an unknown one.
            quiet = self._route == "quiet" and speaking and (t.normal_gate.recognised or t.normal.active)
            boost = float(np.clip(t.profile.usual_db - self._level, 0, MAX_BOOST)) if quiet else 0.0
            y = self._raised(self._clean[:n], boost) * _glide(self._gate_level, volume, n)
            self._gate_level = volume
            status = "blocked" if not volume else ("raising" if boost else "normal")
        self._clean = self._clean[self.hop :]
        return y, status

    def _raised(self, x: np.ndarray, boost: float) -> np.ndarray:
        curve = np.full(len(x), boost, np.float32)
        curve[: self.hop // 2] = np.linspace(self._boost, boost, self.hop // 2)
        self._boost = boost
        return x * 10 ** (curve / 20)


class _Tools:
    """Loaded models and learned values shared by both modes."""

    def __init__(self, profile: Profile):
        self.profile = profile
        diary.note("loading voice isolation")
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder) / "sample.wav"
            write_wav(sample, profile.normal_sample)
            isolator = Isolator(str(sample))
        self.floor_db = max(-75.0, profile.whisper_db - 12)
        self.normal = SafeIsolator(isolator, profile.normal_print, profile.whisper_print, self.floor_db)
        diary.note("loading voiceprints")
        self.normal_gate = Gate(profile.normal_print, profile.normal_threshold)
        self.whisper_gate = Gate(profile.whisper_print, profile.whisper_threshold, trusting=False)
        diary.note("loading whisper rebuilding")
        self.rebuilder = rebuild.Rebuilder(profile.keys, profile.values, profile.rebuilt_gain)
        # Load every model now; otherwise the first whisper of a meeting would stall while they load.
        self.rebuilder.convert(np.zeros(rebuild.WINDOW - 80, np.float32))
        voiceprint(np.zeros(RATE, np.float32))
        diary.note("engine ready")

    def own_volume(self, isolated: np.ndarray) -> float:
        """1 while the user is speaking, 0 while it is someone else."""
        volume = self.normal_gate.feed(isolated, self.floor_db)
        return 1.0 if self.normal.active else volume


class Engine:
    """push() returns exactly as many samples as it is given, `delay` samples behind."""

    def __init__(self, profile: Profile, only_me: bool = True, sound_normal: bool = False):
        self._tools = _Tools(profile)
        self.only_me, self.sound_normal = only_me, sound_normal
        self.status, self.level = "idle", -120.0
        self._applied = None
        self._lock = threading.Lock()
        self._mode = None
        self._out = np.zeros(0, np.float32)
        self._recent = np.zeros(_Full.delay, np.float32)
        self._last = 0.0
        self._switch()

    @property
    def delay(self) -> int:
        return self._mode.delay

    @property
    def unfamiliar_mic(self) -> bool:
        """The user's voice sounds different from when it was learned, usually because the microphone changed."""
        return self._tools.normal.unfamiliar_mic

    def set(self, only_me: bool | None = None, sound_normal: bool | None = None) -> None:
        """Safe to call from the window while sound is running; takes effect at the next push."""
        with self._lock:
            if only_me is not None:
                self.only_me = only_me
            if sound_normal is not None:
                self.sound_normal = sound_normal

    def _switch(self) -> None:
        with self._lock:
            wanted = (self.only_me, self.sound_normal)
        if wanted == self._applied:
            return
        old_delay = self._mode.delay if self._mode else 0
        self._mode = (_Full if wanted[1] else _Basic)(self._tools, wanted[0])
        self._applied = wanted
        # Replay what the old mode had not played yet, so no words are lost where the delay allows it.
        self._out = np.zeros(max(0, self._mode.delay - old_delay), np.float32)
        self._skip = max(0, old_delay - self._mode.delay)
        self._fade_in, self._fade_out = old_delay > 0, self._last
        self._replay = self._recent[len(self._recent) - old_delay :]

    def push(self, x: np.ndarray) -> np.ndarray:
        self._switch()
        self.level = level_db(x) if len(x) >= FRAME else self.level
        self._recent = np.concatenate([self._recent, x])[-_Full.delay :]
        y = self._mode.push(np.concatenate([self._replay, x])).copy()
        self._replay = np.zeros(0, np.float32)
        self.status = self._mode.status
        cut = min(self._skip, len(y))
        self._skip -= cut
        y = y[cut:]
        if self._fade_in and len(y) >= FADE:
            y[:FADE] = y[:FADE] * RAMP
            self._fade_in = False
        self._out = np.concatenate([self._out, y])
        out, self._out = self._out[: len(x)], self._out[len(x) :]
        if self._fade_out and len(out):
            n = min(FADE, len(out))
            out = out.copy()
            out[:n] += self._fade_out * np.linspace(1, 0, n, dtype=np.float32)
            self._fade_out = 0.0
        self._last = float(out[-1]) if len(out) else self._last
        return out.astype(np.float32)
