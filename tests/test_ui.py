import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from clean_mic import audio, profile as profiles, script, ui
from clean_mic.sound import RATE


class FakeEngine:
    delay, status, level, unfamiliar_mic = 0, "normal", -30.0, False

    def __init__(self, profile, only_me=True, sound_normal=False):
        self.state = (only_me, sound_normal)

    def set(self, only_me, sound_normal):
        self.state = (only_me, sound_normal)

    def push(self, x):
        return x


class FakeLive:
    alive, dropped, problem = True, 0, None

    def __init__(self, engine, mic, cable):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeRecorder:
    level, loud = 0.1, True

    def __init__(self, mic):
        pass

    def take(self):
        return np.full(RATE * 3, 0.1 if self.loud else 0.0, np.float32)

    stop = take


def a_profile():
    one = np.ones(4, np.float32)
    return profiles.Profile(-25.0, -45.0, one, 0.5, one, 0.4, one[None], one[None], 1.0, one)


@pytest.fixture
def app(monkeypatch):
    made = QApplication.instance() or QApplication([])
    monkeypatch.setattr(audio, "list_mics", lambda: [(1, "Headset"), (2, "Laptop mic")])
    monkeypatch.setattr(audio, "find_cable", lambda: 9)
    monkeypatch.setattr(audio, "Live", FakeLive)
    monkeypatch.setattr(audio, "Recorder", FakeRecorder)
    monkeypatch.setattr(ui, "Engine", FakeEngine)
    monkeypatch.setattr(ui, "TEST_SECONDS", 0.05)
    return made


def settle(window, until, seconds=3):
    for _ in range(int(seconds * 50)):
        if until():
            return
        QTest.qWait(20)
    raise AssertionError(f"still showing: {window.headline.text()}")


def shown(folder):
    w = ui.Window(folder)
    w.show()
    w.activateWindow()
    QTest.qWait(50)
    return w


@pytest.fixture
def window(app, tmp_path):
    a_profile().save(tmp_path)
    w = ui.Window(tmp_path)
    w.show()
    w.activateWindow()
    settle(w, lambda: w._live)
    yield w
    w.close()


def test_starts_live_with_the_right_defaults(window):
    assert window.headline.text() == "Your clean mic is live"
    assert window._engine.state == (True, False)


def test_keys_flip_the_switches_and_reach_the_engine(window):
    QTest.keyClick(window, Qt.Key.Key_N)
    assert window.sound_normal.isChecked() and window._engine.state == (True, True)
    QTest.keyClick(window, Qt.Key.Key_V)
    assert window._engine.state == (False, True)


def test_space_pauses_and_starts(window):
    live = window._live
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert live.stopped and window.headline.text() == "Paused"
    QTest.keyClick(window, Qt.Key.Key_Space)
    settle(window, lambda: window._live)


def test_first_run_learns_a_voice_then_goes_live(app, tmp_path, monkeypatch):
    heard = {}

    def build(normal, whisper, progress):
        heard.update(normal=len(normal), whisper=len(whisper))
        progress(1.0)
        return a_profile()

    monkeypatch.setattr(profiles, "build", build)
    w = shown(tmp_path)
    assert w.headline.text() == "Let's learn your voice" and not w.test_button.isEnabled()
    QTest.keyClick(w, Qt.Key.Key_Space)
    for i in range(len(script.NORMAL) + len(script.WHISPERED)):
        if i == len(script.NORMAL):
            assert "whisper" in w.step.text().lower()
        QTest.keyClick(w, Qt.Key.Key_Space)
    settle(w, lambda: w._live)
    assert heard == {"normal": 3 * RATE * len(script.NORMAL), "whisper": 3 * RATE * len(script.WHISPERED)}
    assert profiles.load(tmp_path) is not None
    w.close()


def test_a_silent_sentence_is_asked_again(app, tmp_path, monkeypatch):
    w = shown(tmp_path)
    w.open_learn()
    monkeypatch.setattr(FakeRecorder, "loud", False)
    QTest.keyClick(w, Qt.Key.Key_Space)
    assert "didn't hear" in w.hint.text() and "1 of" in w.step.text()
    w.close()


def test_a_bad_sample_is_explained(app, tmp_path, monkeypatch):
    def build(*_):
        raise profiles.BadSample("Please whisper more softly.")

    monkeypatch.setattr(profiles, "build", build)
    w = ui.Window(tmp_path)
    w.show()
    w.open_learn()
    for _ in range(len(script.NORMAL) + len(script.WHISPERED)):
        w._next()
    settle(w, lambda: w.message.text())
    assert w.message.text() == "Please whisper more softly." and profiles.load(tmp_path) is None
    w.close()


def test_missing_cable_and_missing_mic_say_what_to_do(app, tmp_path, monkeypatch):
    a_profile().save(tmp_path)
    monkeypatch.setattr(audio, "find_cable", lambda: None)
    w = ui.Window(tmp_path)
    assert w.headline.text() == "One thing to install"
    w.close()
    monkeypatch.setattr(audio, "find_cable", lambda: 9)
    monkeypatch.setattr(audio, "list_mics", lambda: [])
    w = ui.Window(tmp_path)
    assert w.headline.text() == "No microphone found"
    w.close()


def test_unplugging_is_reported(window):
    window._live.alive = False
    window._tick()
    assert window._live is None and "disconnected" in window.message.text()


def test_before_and_after(window):
    QTest.keyClick(window, Qt.Key.Key_T)
    settle(window, lambda: window.hear_after.isEnabled())
    assert len(window._before) == len(window._after) == 3 * RATE
    QTest.keyClick(window, Qt.Key.Key_Escape)
    settle(window, lambda: window._live)


def test_deleting_needs_two_presses(window, tmp_path):
    window.delete_button.click()
    assert profiles.load(tmp_path) is not None
    window.delete_button.click()
    assert not tmp_path.exists() and window.headline.text() == "Let's learn your voice"


def test_space_presses_the_button_reached_with_tab(window):
    window.sound_normal.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(window.sound_normal, Qt.Key.Key_Space)
    assert window.sound_normal.isChecked() and window._live


def test_no_text_is_cut_off(window):
    window.say("The microphone or virtual cable was disconnected. Press Space to start again.")
    QTest.qWait(100)
    for text in (window.headline, window.detail, window.message):
        assert text.height() >= text.heightForWidth(text.width())
    assert window.main_button.height() >= window.main_button.sizeHint().height()


def test_first_run_without_a_microphone_says_so(app, tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "list_mics", lambda: [])
    w = shown(tmp_path)
    assert w.headline.text() == "No microphone found"
    monkeypatch.setattr(audio, "list_mics", lambda: [(1, "Headset")])
    QTest.keyClick(w, Qt.Key.Key_Space)
    assert w.headline.text() == "Let's learn your voice"
    w.close()


def test_window_shrinks_to_the_page_shown(app, tmp_path):
    w = shown(tmp_path)
    QTest.qWait(80)
    tall = w.height()
    w._show(w._test)
    w.test_note.setText("Long enough to need a second line, as the real instructions on this page do every time.")
    QTest.qWait(80)
    assert w.height() < 400 < tall
    w.back()
    QTest.qWait(80)
    assert w.height() == tall
    w.close()


def finished_test(w):
    w.start_test()
    settle(w, lambda: w.test_title.text() == "Hear the difference")
    return w.test_note.text()


def test_the_test_page_only_asks_for_a_whisper_when_it_will_be_rebuilt(window):
    window.start_test()
    assert "then a whisper" not in window.test_note.text()
    settle(window, lambda: window.test_title.text() == "Hear the difference")
    window.back()
    window.sound_normal.click()
    window.start_test()
    assert "then a whisper" in window.test_note.text()


def test_a_deleted_voice_is_explained(window, monkeypatch):
    monkeypatch.setattr(FakeEngine, "push", lambda self, x: x * 0.01)
    assert "learn your voice again" in finished_test(window)


def test_an_unfamiliar_microphone_is_explained(window, monkeypatch):
    monkeypatch.setattr(FakeEngine, "unfamiliar_mic", True)
    assert "different on this microphone" in finished_test(window)


def test_an_unfamiliar_microphone_is_mentioned_while_live(window, monkeypatch):
    monkeypatch.setattr(FakeEngine, "unfamiliar_mic", True)
    settle(window, lambda: "different on this microphone" in window.message.text())
