import numpy as np
import pytest

from clean_mic import profile as profiles
from clean_mic.sound import RATE, level_db, simulate_whisper, voiced_fraction

from conftest import scaled


def test_level_and_tone_measures(voice):
    x = voice("p234", 0, 4)
    assert -27 < level_db(x) < -22
    assert voiced_fraction(x) > 0.5
    assert voiced_fraction(simulate_whisper(x)) < 0.15
    assert level_db(np.zeros(RATE, np.float32)) < -90


def test_saves_loads_and_deletes_everything(me, tmp_path):
    _, _, profile = me
    folder = tmp_path / "voice"
    profile.save(folder)
    again = profiles.load(folder)
    assert again.usual_db == pytest.approx(profile.usual_db)
    assert np.array_equal(again.keys, profile.keys) and np.array_equal(again.values, profile.values)
    profiles.delete(folder)
    assert not folder.exists()
    assert profiles.load(folder) is None


def test_damaged_profile_counts_as_none(tmp_path):
    (tmp_path / "profile.npz").write_bytes(b"not a profile")
    assert profiles.load(tmp_path) is None


@pytest.mark.parametrize("case, words", [("silence", "couldn't hear"), ("short", "more"), ("faint", "too quiet"),
                                         ("no whisper", "whisper"), ("spoken whisper", "whisper")])
def test_bad_samples_are_refused_with_a_reason(voice, case, words):
    normal, spoken = voice("p234", 0, 40), voice("p234", 45, 5)
    whisper = scaled(simulate_whisper(spoken), -46)
    if case == "silence":
        normal = np.zeros(RATE * 60, np.float32)
    elif case == "short":
        normal = normal[: RATE * 10]
    elif case == "faint":
        normal = scaled(normal, -68)
    elif case == "no whisper":
        whisper = np.zeros(RATE * 10, np.float32)
    else:
        whisper = scaled(spoken, -46)
    with pytest.raises(profiles.BadSample, match=words):
        profiles.build(normal, whisper)
