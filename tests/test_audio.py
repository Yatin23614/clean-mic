import time

import numpy as np
import pytest

from clean_mic import audio
from clean_mic.sound import RATE

DEVICES = [
    {"name": "Microphone (USB)", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0},
    {"name": "Microphone (USB)", "hostapi": 1, "max_input_channels": 1, "max_output_channels": 0},
    {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 1, "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Speakers", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2},
    {"name": "CABLE Input (VB-Audio Virtual Cable)", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2},
]


class FakeStream:
    made = []

    def __init__(self, callback=None, device=None, **options):
        self.callback, self.device, self.active, self.closed = callback, device, False, False
        FakeStream.made.append(self)

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.closed, self.active = True, False


class SlowEngine:
    sound_normal = False

    def __init__(self, pause=0.0):
        self.pause, self.sizes = pause, []

    def push(self, x):
        self.sizes.append(len(x))
        time.sleep(self.pause)
        return x


@pytest.fixture
def devices(monkeypatch):
    FakeStream.made = []
    monkeypatch.setattr(audio.sd, "query_hostapis", lambda: [{"name": "MME"}, {"name": "Windows WASAPI"}])
    monkeypatch.setattr(audio.sd, "query_devices", lambda: DEVICES)
    monkeypatch.setattr(audio.sd, "InputStream", FakeStream)
    monkeypatch.setattr(audio.sd, "OutputStream", FakeStream)


def speak(live, seconds, value=0.1):
    for _ in range(int(seconds * RATE / audio.BLOCK)):
        live._heard(np.full((audio.BLOCK, 1), value, np.float32), audio.BLOCK, None, None)


def test_finds_each_mic_once_and_the_cable(devices):
    assert audio.list_mics() == [(1, "Microphone (USB)")]
    assert audio.find_cable() == 4


def test_the_default_mic_comes_first(devices, monkeypatch):
    second = {"name": "Headset", "hostapi": 1, "max_input_channels": 1, "max_output_channels": 0}
    monkeypatch.setattr(audio.sd, "query_devices", lambda: DEVICES + [second])
    monkeypatch.setattr(audio.sd, "query_hostapis",
                        lambda: [{"name": "MME"}, {"name": "Windows WASAPI", "default_input_device": 5}])
    assert audio.list_mics() == [(5, "Headset"), (1, "Microphone (USB)")]


def test_no_cable_installed(devices, monkeypatch):
    monkeypatch.setattr(audio.sd, "query_devices", lambda: DEVICES[:2])
    assert audio.find_cable() is None


def test_sound_reaches_the_cable(devices):
    live = audio.Live(SlowEngine(), 1, 4)
    speak(live, 0.3)
    time.sleep(0.2)
    out = np.zeros((audio.BLOCK, 1), np.float32)
    live._wanted(out, audio.BLOCK, None, None)
    assert np.allclose(out, 0.1)
    live.stop()
    assert all(s.closed for s in FakeStream.made)


def test_running_dry_adds_a_little_delay_up_to_a_limit(devices):
    live = audio.Live(SlowEngine(), 1, 4)
    before, out = live._cushion, np.zeros((audio.BLOCK, 1), np.float32)
    for _ in range(20):
        live._playing = True
        live._wanted(out, audio.BLOCK, None, None)
        assert not out.any()
    assert before < live._cushion == audio.MAX_CUSHION
    live.stop()


def test_slow_computer_drops_old_sound_instead_of_lagging(devices):
    engine = SlowEngine(pause=0.3)
    live = audio.Live(engine, 1, 4)
    speak(live, 0.1)
    time.sleep(0.1)
    speak(live, 5)
    time.sleep(0.8)
    assert live.dropped > 4 * RATE
    assert max(engine.sizes) <= audio.MAX_BACKLOG
    assert len(live._out) <= audio.MAX_BACKLOG + live._cushion
    live.stop()


def test_missing_microphone_gives_a_plain_message(devices, monkeypatch):
    def refuse(**_):
        raise audio.sd.PortAudioError("Invalid device")

    monkeypatch.setattr(audio.sd, "InputStream", refuse)
    with pytest.raises(audio.DeviceProblem, match="your microphone"):
        audio.Live(SlowEngine(), 1, 4)


def test_microphone_is_released_when_the_cable_fails(devices, monkeypatch):
    def refuse(**_):
        raise audio.sd.PortAudioError("Invalid device")

    monkeypatch.setattr(audio.sd, "OutputStream", refuse)
    with pytest.raises(audio.DeviceProblem, match="virtual cable"):
        audio.Live(SlowEngine(), 1, 4)
    assert FakeStream.made[0].closed


def test_unplugging_and_engine_errors_are_noticed(devices):
    live = audio.Live(SlowEngine(), 1, 4)
    assert live.alive
    FakeStream.made[0].active = False
    assert not live.alive
    live.stop()

    class Broken(SlowEngine):
        def push(self, x):
            raise RuntimeError("boom")

    live = audio.Live(Broken(), 1, 4)
    speak(live, 0.1)
    time.sleep(0.4)
    assert not live.alive and "boom" in live.problem
    live.stop()


@pytest.mark.parametrize("usual, expected", [("Speakers", None), ("CABLE Input (VB-Audio Virtual Cable)", 3)])
def test_playback_never_goes_into_the_cable(devices, monkeypatch, usual, expected):
    played = []
    monkeypatch.setattr(audio.sd, "query_devices", lambda kind=None: {"name": usual} if kind else DEVICES)
    monkeypatch.setattr(audio.sd, "play", lambda x, rate, device, extra_settings: played.append(device))
    audio.play(np.zeros(10, np.float32))
    assert played == [expected]
