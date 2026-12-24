import numpy as np
import pytest

from clean_mic.engine import Engine
from clean_mic.sound import RATE, level_db, simulate_whisper, voiced_fraction

from conftest import scaled


def run(engine, x, block=1024):
    return np.concatenate([engine.push(x[i : i + block]) for i in range(0, len(x), block)])


def aligned(engine, x):
    """Output lined up with the input, delay removed."""
    y = run(engine, np.concatenate([x, np.zeros(engine.delay, np.float32)]))
    return y[engine.delay :][: len(x)]


def test_everything_off_passes_sound_through(me, voice):
    x = voice(me[0], 60, 2)
    e = Engine(me[2], only_me=False, sound_normal=False)
    assert np.allclose(aligned(e, x), x, atol=1e-4)


@pytest.mark.parametrize("block", [160, 1000, 5000])
@pytest.mark.parametrize("sound_normal", [False, True])
def test_output_is_as_long_as_input(me, voice, block, sound_normal):
    x = voice(me[0], 60, 1)
    assert len(run(Engine(me[2], True, sound_normal), x, block)) == len(x)


def test_normal_speech_is_not_changed_by_sound_normal(me, voice):
    x = voice(me[0], 60, 5)
    y = aligned(Engine(me[2], only_me=False, sound_normal=True), x)
    assert np.corrcoef(x, y)[0, 1] > 0.95


def test_whisper_becomes_my_voice_only_with_the_button_on(me, voice):
    whisper = scaled(simulate_whisper(voice(me[0], 60, 5), seed=9), -46)
    on = Engine(me[2], True, True)
    y = aligned(on, whisper)
    assert voiced_fraction(y) > 0.35
    assert abs(level_db(y) - me[2].usual_db) < 5
    off = aligned(Engine(me[2], True, False), whisper)
    assert voiced_fraction(off) < 0.2
    assert level_db(off) < level_db(whisper) + 1


def test_quiet_voice_is_raised_to_usual_level(me, voice):
    y = aligned(Engine(me[2], True, True), voice(me[0], 60, 5, db=-44))
    assert abs(level_db(y) - me[2].usual_db) < 5


@pytest.mark.parametrize("sound_normal", [False, True])
@pytest.mark.parametrize("db", [-26, -40])
def test_someone_else_is_silenced(me, voice, sound_normal, db):
    x = voice(me[1], 70, 6, db=db)
    y = aligned(Engine(me[2], True, sound_normal), x)
    start = 2 * RATE  # the first moments are let through while the voice is being checked
    drop = 10 * np.log10((x[start:] ** 2).mean() / ((y[start:] ** 2).mean() + 1e-12))
    assert drop > 12


def test_my_voice_is_never_cut(me, voice):
    x = voice(me[0], 80, 8)
    y = aligned(Engine(me[2], True, False), x)
    n = RATE // 2
    for i in range(0, len(x) - n, n):
        if level_db(x[i : i + n]) > -32:
            assert level_db(y[i : i + n]) > level_db(x[i : i + n]) - 6, f"cut at {i / RATE:.1f}s"


@pytest.mark.parametrize("kind", ["silence", "Typing_1", "AirConditioner_1", "Babble_1"])
def test_no_ghost_speech_when_i_am_silent(me, noise, kind):
    n = 6 * RATE
    x = np.zeros(n, np.float32) if kind == "silence" else noise(kind, n, -50)
    y = aligned(Engine(me[2], True, True), x)
    assert level_db(y[RATE:]) < -45


def test_switching_mid_sentence_has_no_click(me, voice):
    x = voice(me[0], 60, 5)
    e = Engine(me[2], True, False)
    out = []
    for i in range(0, len(x), 1024):
        if i // 1024 % 20 == 10:
            e.set(sound_normal=not e.sound_normal)
        if i // 1024 % 20 == 15:
            e.set(only_me=not e.only_me)
        out.append(e.push(x[i : i + 1024]))
    y = np.concatenate(out)
    assert len(y) == len(x)
    assert np.abs(np.diff(y)).max() < 2.0 * np.abs(np.diff(x)).max()


def test_whisper_in_a_noisy_room_is_still_rebuilt(me, voice, noise):
    whisper = scaled(simulate_whisper(voice(me[0], 60, 4), seed=9), -46)
    y = aligned(Engine(me[2], True, True), whisper + noise("AirConditioner_1", len(whisper), -60))
    assert voiced_fraction(y) > 0.3 and abs(level_db(y) - me[2].usual_db) < 5
