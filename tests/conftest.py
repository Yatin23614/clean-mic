"""Real recordings (VCTK, via MS-SNSD) used by the tests. Set CLEAN_MIC_TEST_AUDIO to the clone's folder."""
import glob
import hashlib
import os
import tempfile
import wave
from pathlib import Path

import clean_mic  # noqa: F401  (first, so its processor settings apply to numpy)
import numpy as np
import pytest

from clean_mic import profile as profiles
from clean_mic.sound import RATE, simulate_whisper

AUDIO = os.environ.get("CLEAN_MIC_TEST_AUDIO", "")


def read(path):
    with wave.open(path) as f:
        assert f.getframerate() == RATE
        return np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768


def scaled(x, db):
    return (x * 10 ** (db / 20) / np.sqrt((x**2).mean())).astype(np.float32)


@pytest.fixture(scope="session")
def voice():
    if not AUDIO:
        pytest.skip("CLEAN_MIC_TEST_AUDIO is not set")

    def get(speaker, first, count, db=-26.0):
        files = sorted(glob.glob(f"{AUDIO}/clean_train/{speaker}_*.wav"))[first : first + count]
        return scaled(np.concatenate([read(f) for f in files]), db)

    return get


@pytest.fixture(scope="session")
def noise(voice):
    return lambda name, n, db: scaled(np.resize(read(f"{AUDIO}/noise_test/{name}.wav"), n), db)


def learn(voice, speaker):
    """Learning takes a while, so the result is kept until the code that learns changes."""
    here = Path(profiles.__file__).parent
    code = b"".join((here / f"{n}.py").read_bytes() for n in ("sound", "profile", "rebuild", "voiceprint"))
    kept = Path(tempfile.gettempdir()) / "clean-mic-tests" / f"{speaker}-{hashlib.sha256(code).hexdigest()[:12]}"
    profile = profiles.load(kept)
    if profile is None:
        profile = _learn(voice, speaker)
        profile.save(kept)
    return profile


def _learn(voice, speaker):
    whisper = scaled(simulate_whisper(voice(speaker, 45, 5), seed=3), -46)
    return profiles.build(voice(speaker, 0, 40), whisper)


@pytest.fixture(scope="session", params=["p234", "p245"])
def me(request, voice):
    other = {"p234": "p237", "p245": "p247"}[request.param]  # p245/p247 sound alike
    return request.param, other, learn(voice, request.param)
