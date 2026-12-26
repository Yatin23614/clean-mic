"""The user must never be deleted by mistake: not when whispering, and not on another microphone."""
import numpy as np
import pytest

from clean_mic.engine import Engine
from clean_mic.sound import RATE, level_db, simulate_whisper
from test_engine import run, scaled


def thin(x):
    """What a headset in call mode, or a tinny microphone, does to a voice."""
    f, hz = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / RATE)
    f[hz < 300] = 0
    return np.fft.irfft(f, len(x)).astype(np.float32)


@pytest.mark.parametrize("sound_normal", [False, True])
def test_my_voice_survives_a_different_microphone(me, voice, sound_normal):
    x = thin(voice(me[0], 60, 4))
    engine = Engine(me[2], True, sound_normal)
    y = run(engine, x)
    assert level_db(y[3 * RATE :]) > level_db(x[3 * RATE :]) - 6
    assert engine.unfamiliar_mic


def test_the_usual_microphone_is_not_called_unfamiliar(me, voice):
    engine = Engine(me[2], True, False)
    run(engine, voice(me[0], 60, 4))
    assert not engine.unfamiliar_mic


@pytest.mark.parametrize("level", [-46, -36])
def test_my_whisper_is_heard_with_sound_normal_off(me, voice, level):
    x = scaled(simulate_whisper(voice(me[0], 84, 4), seed=7), level)
    y = run(Engine(me[2], True, False), x)
    assert level_db(y[3 * RATE :]) > level - 8


def test_a_loud_whisper_is_rebuilt_with_sound_normal_on(me, voice):
    x = scaled(simulate_whisper(voice(me[0], 84, 4), seed=7), -36)
    y = run(Engine(me[2], True, True), x)
    assert level_db(y[3 * RATE :]) > me[2].usual_db - 6


@pytest.mark.parametrize("change", [lambda x: x, thin])
def test_someone_else_is_still_blocked(me, voice, change):
    x = change(voice(me[1], 60, 5))
    engine = Engine(me[2], True, False)
    y = run(engine, x)
    assert not engine._tools.normal.active
    assert level_db(y[3 * RATE :]) < level_db(x[3 * RATE :]) - 10  # one test voice is very like the user's
    assert not engine.unfamiliar_mic
