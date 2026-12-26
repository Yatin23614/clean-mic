"""The window: switches, level, learning a voice, and the before/after test."""
import json
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QHBoxLayout, QLabel, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import audio, diary, profile as profiles, script
from .engine import Engine
from .sound import RATE, level_db
from .widgets import ACCENT, GOOD, SOFT, STYLE, WARN, Meter, Panel, Switch, box, button, label, terminal_font

CABLE_PAGE = "https://vb-audio.com/Cable/"
TEST_SECONDS = 10
NEW_MIC = ("Your voice sounds different on this microphone, so noise removal is limited. Press L on the main page to "
           "learn your voice again with it.")
DOING = {
    "idle": ("listening", SOFT),
    "normal": ("your voice is coming through", GOOD),
    "blocked": ("blocking someone else", WARN),
    "raising": ("quieter than usual, raising your voice", ACCENT),
    "rebuilding": ("whisper heard, using your normal voice", ACCENT),
}


class Job(QThread):
    """Runs slow work away from the window."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(float)

    def __init__(self, work, parent):
        super().__init__(parent)
        self._work = work

    def run(self) -> None:
        try:
            self.done.emit(self._work(self.progress.emit))
        except (profiles.BadSample, audio.DeviceProblem) as problem:
            self.failed.emit(str(problem))
        except Exception as error:
            diary.note("problem:\n" + traceback.format_exc())
            self.failed.emit(f"Something went wrong: {error}")


class Window(QWidget):
    def __init__(self, folder: Path | None = None):
        super().__init__()
        self._folder = folder or profiles.default_folder()
        self._profile = profiles.load(self._folder)
        self._engine = self._live = self._recorder = None
        self._job = None
        self._takes: list[np.ndarray] = []
        self._before = self._after = None
        self._closing = False

        self.setWindowTitle("Clean Mic")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFont(terminal_font())
        self.setStyleSheet(STYLE + f'* {{ font-family: "{self.font().family()}"; }}')
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFixedWidth(560)

        self._pages = QStackedWidget()
        self._main, self._learn, self._test = self._build_main(), self._build_learn(), self._build_test()
        for page in (self._main, self._learn, self._test):
            self._pages.addWidget(page)
        panel = Panel()
        inside = QVBoxLayout(panel)
        inside.setContentsMargins(24, 14, 24, 22)
        inside.setSpacing(14)
        inside.addLayout(self._build_titlebar())
        inside.addWidget(self._pages)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)

        for key, action in {"V": self.only_me.click, "N": self.sound_normal.click, "T": self.start_test,
                            "L": self.open_learn, "Space": self._space, "Esc": self.back}.items():
            QShortcut(QKeySequence(key), self, activated=action)
        self._timer = QTimer(self, interval=60, timeout=self._tick)
        self._timer.start()
        self.refresh_devices()
        self._show(self._main)
        self.start()
        self.setFocus()

    # ---- building -------------------------------------------------------------------------------------------

    def _build_titlebar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        mark = QLabel("◖●◗")
        mark.setStyleSheet(f"color: {ACCENT}; font-size: 17px;")
        row.addWidget(mark)
        row.addWidget(label("Clean Mic", "title"), 1)
        for text, name, action in (("–", "Minimise", self.showMinimized), ("×", "Close", self.close)):
            b = button(text, action, "window")
            b.setFixedSize(34, 30)
            b.setAccessibleName(name)
            row.addWidget(b)
        return row

    @staticmethod
    def _page(*items) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        for item in items:
            column.addLayout(item) if isinstance(item, QHBoxLayout) else column.addWidget(item)
        column.addStretch(1)
        return page

    @staticmethod
    def _row(*items) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        for item in items:
            row.addWidget(item, 1)
        return row

    def _build_main(self) -> QWidget:
        self.headline, self.detail = label(role="big"), label(role="soft")
        self.main_button = button("", lambda: None, "main")
        self.meter, self.doing = Meter(), label(role="soft")
        self.only_me = Switch("Only my voice", "removes other people and noise", "V")
        self.only_me.setChecked(True)
        self.sound_normal = Switch("Make it sound normal", "only when you're quieter than usual", "N")
        for switch in (self.only_me, self.sound_normal):
            switch.toggled.connect(self._switched)
        self.mics = QComboBox()
        self.mics.setAccessibleName("Microphone")
        self.mics.activated.connect(self._mic_chosen)
        self.test_button = button("T  test my sound", self.start_test)
        self.learn_button = button("L  learn my voice", self.open_learn)
        self.delete_button = button("Delete my voice", self._delete)
        self.message = label(role="warn")
        self.message.hide()
        return self._page(
            box(self.headline, self.detail, self.meter, self.doing, self.main_button, role="hero"),
            self.message, self.only_me, self.sound_normal, label("Microphone", "soft"), self.mics,
            self._row(self.test_button, self.learn_button), self.delete_button)

    def _build_learn(self) -> QWidget:
        self.step, self.sentence, self.hint = label(role="soft"), label(role="big"), label(role="soft")
        self.sentence.setMinimumHeight(130)
        self.sentence.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.learn_meter = Meter()
        self.next_button = button("", self._next, "main")
        return self._page(self.step, box(self.sentence, self.learn_meter, role="hero"), self.hint, self.next_button,
                          button("Esc  cancel", self.back))

    def _build_test(self) -> QWidget:
        self.test_title, self.test_note, self.test_meter = label(role="big"), label(role="soft"), Meter()
        self.hear_before = button("Play before", lambda: self._play(self._before))
        self.hear_after = button("Play after", lambda: self._play(self._after), "main")
        self.again = button("T  test again", self.start_test)
        return self._page(box(self.test_title, self.test_note, self.test_meter, role="hero"),
                          self._row(self.hear_before, self.hear_after), self._row(self.again, button("Esc  back", self.back)))

    # ---- main page ------------------------------------------------------------------------------------------

    def say(self, text: str = "") -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self._fit()

    def refresh_devices(self) -> None:
        self.mics.clear()
        try:
            for index, name in audio.list_mics():
                self.mics.addItem(name, index)
        except audio.DeviceProblem as problem:
            self.say(str(problem))
        self.mics.setCurrentIndex(max(0, self.mics.findText(self._saved_mic())))

    def _saved_mic(self) -> str:
        try:
            return json.loads((self._folder / "settings.json").read_text("utf-8"))["mic"]
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    def _mic_chosen(self) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / "settings.json").write_text(json.dumps({"mic": self.mics.currentText()}), "utf-8")
        self.setFocus()
        self.stop()
        self.start()

    def _switched(self) -> None:
        if self._engine:
            self._engine.set(self.only_me.isChecked(), self.sound_normal.isChecked())

    def _run(self, work, done) -> None:
        self._job = Job(work, self)
        self._job.done.connect(lambda result: None if self._closing else done(result))
        self._job.failed.connect(self._job_failed)
        self._job.progress.connect(lambda share: self.hint.setText(f"Learning your voice... {share:.0%}"))
        self._job.start()

    def _busy(self) -> bool:
        return self._job is not None and self._job.isRunning()

    def _job_failed(self, text: str) -> None:
        self.back()
        self.say(text)

    def start(self) -> None:
        """Go live if everything needed is there; otherwise show what is missing."""
        self.say()
        if self._profile and self.mics.count() and self._cable() is not None:
            if self._engine:
                self._go_live(self._engine)
            elif not self._busy():
                p, me, normal = self._profile, self.only_me.isChecked(), self.sound_normal.isChecked()
                self._run(lambda _: Engine(p, me, normal), self._go_live)
        self._describe()

    def _go_live(self, engine) -> None:
        self._engine = engine
        diary.note("going live")
        engine.set(self.only_me.isChecked(), self.sound_normal.isChecked())
        try:
            self._live = audio.Live(engine, self.mics.currentData(), self._cable())
        except audio.DeviceProblem as problem:
            self.say(str(problem))
        self._describe()

    def stop(self) -> None:
        if self._live:
            self._live.stop()
            self._live = None
        self._describe()

    def _cable(self) -> int | None:
        try:
            return audio.find_cable()
        except audio.DeviceProblem:
            return None

    def _describe(self) -> None:
        """Show the one thing that matters now, with the button that moves things forward."""
        if not self.mics.count():
            text = ("No microphone found", "Plug one in, then check again. If one is connected, allow desktop apps to use it "
                    "in Windows Settings, Privacy, Microphone.", "Space  check again", self._check_again)
        elif not self._profile:
            text = ("Let's learn your voice", "Read a few sentences aloud. It takes about 2 minutes and stays on this "
                    "computer.", "Space  start", self.open_learn)
        elif self._cable() is None:
            text = ("One thing to install", "Meeting apps need a free virtual cable (VB-CABLE) to hear Clean Mic. "
                    "Install it, restart Windows, then open Clean Mic again.", "Space  open the download page",
                    lambda: QDesktopServices.openUrl(QUrl(CABLE_PAGE)))
        elif self._live:
            text = ("Your clean mic is live", "In Zoom, Meet or Teams, choose “CABLE Output” as the microphone.",
                    "Space  pause", self.stop)
        elif self._busy():
            text = ("Getting ready...", "Loading your voice.", "Space  pause", self.stop)
        else:
            text = ("Paused", "Meetings hear nothing until you start again.", "Space  start", self.start)
        self.headline.setText(text[0])
        self.detail.setText(text[1])
        self.main_button.setText(text[2])
        self._main_action = text[3]
        self.main_button.clicked.disconnect()
        self.main_button.clicked.connect(lambda: self._main_action())
        ready = self._profile is not None and self.mics.count() > 0
        self.test_button.setEnabled(ready)
        self.delete_button.setVisible(self._profile is not None)
        self.delete_button.setText("Delete my voice")
        self.learn_button.setText("L  learn again" if self._profile else "L  learn my voice")
        for widget in (self.meter, self.doing):
            widget.setVisible(self._live is not None)
        self._fit()

    def _fit(self) -> None:
        """Size the window to the page being shown, with room for every line of wrapped text."""
        def fit():
            for text in self._pages.currentWidget().findChildren(QLabel):
                if text.wordWrap() and text.width() > 200:
                    text.setMinimumHeight(max(text.heightForWidth(text.width()), 130 if text is self.sentence else 0))
            page = self._pages.currentWidget().layout()  # the stack itself would keep room for its tallest page
            page.activate()
            wraps = page.hasHeightForWidth()
            self._pages.setFixedHeight(page.totalHeightForWidth(self._pages.width()) if wraps else page.sizeHint().height())
            self.adjustSize()
        QTimer.singleShot(0, fit)
        QTimer.singleShot(30, fit)  # wrapped text settles one layout pass later

    def _check_again(self) -> None:
        self.refresh_devices()
        self.start()

    def _delete(self) -> None:
        if self.delete_button.text() != "Press again to delete it for good":
            self.delete_button.setText("Press again to delete it for good")
            return
        self.stop()
        profiles.delete(self._folder)
        self._profile = self._engine = None
        self._describe()

    def _space(self) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QAbstractButton):  # reached with Tab: Space presses it, as everywhere in Windows
            focused.click()
            return
        if isinstance(focused, QComboBox):
            focused.showPopup()
            return
        page = self._pages.currentWidget()
        if page is self._main:
            self._main_action()
        elif page is self._learn and self.next_button.isEnabled():
            self._next()

    def back(self) -> None:
        if self._recorder:
            self._recorder.stop()
            self._recorder = None
        if self._pages.currentWidget() is not self._main:
            self._show(self._main)
            self.start()

    def _show(self, page: QWidget) -> None:
        self._pages.setCurrentWidget(page)
        for i in range(self._pages.count()):  # hidden pages must not hold the window open
            fits = QSizePolicy.Policy.Preferred if self._pages.widget(i) is page else QSizePolicy.Policy.Ignored
            self._pages.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, fits)
        self.setFocus()
        self._fit()

    def _record(self) -> bool:
        self.stop()
        try:
            self._recorder = audio.Recorder(self.mics.currentData())
            return True
        except audio.DeviceProblem as problem:
            self.say(str(problem))
            return False

    # ---- learning -------------------------------------------------------------------------------------------

    def open_learn(self) -> None:
        if self._pages.currentWidget() is not self._main or self._busy() or not self.mics.count():
            return
        if self._record():
            self._takes = []
            self._show(self._learn)
            self._show_sentence()

    def _show_sentence(self, hint: str = "") -> None:
        i, spoken = len(self._takes), len(script.NORMAL)
        whisper = i >= spoken
        lines = script.WHISPERED if whisper else script.NORMAL
        j = i - spoken if whisper else i
        self.step.setText(f"{'Now whisper' if whisper else 'Read aloud in your normal voice'}   {j + 1} of {len(lines)}")
        self.sentence.setText(lines[j])
        self.hint.setText(hint or ("Whisper it, as if someone is asleep next to you." if whisper else
                                   "Read it the way you'd talk in a meeting, then press Space."))
        self.next_button.setText("Space  next")
        self.next_button.setEnabled(True)

    def _next(self) -> None:
        if not self._recorder:
            return
        take = self._recorder.take()
        if len(take) < RATE or level_db(take) < -70:
            self._show_sentence("I didn't hear that one. Please read it again.")
            return
        self._takes.append(take)
        if len(self._takes) < len(script.NORMAL) + len(script.WHISPERED):
            self._show_sentence()
            return
        self._recorder.stop()
        self._recorder = None
        self.step.setText("Done reading")
        self.sentence.setText("Thank you! Learning your voice now. This can take a minute.")
        self.next_button.setEnabled(False)
        n = len(script.NORMAL)
        normal, whisper = np.concatenate(self._takes[:n]), np.concatenate(self._takes[n:])
        self._run(lambda progress: profiles.build(normal, whisper, progress), self._learned)

    def _learned(self, profile) -> None:
        if self._pages.currentWidget() is not self._learn:
            return  # cancelled meanwhile
        profile.save(self._folder)
        self._profile, self._engine = profile, None
        self._show(self._main)
        # the job that called us is still finishing, so start once it has
        self._job.wait()
        self.start()

    # ---- before / after -------------------------------------------------------------------------------------

    def start_test(self) -> None:
        if not self._profile or self._busy() or self._recorder or self._pages.currentWidget() is self._learn:
            return
        if not self._record():
            return
        diary.note("test: recording")
        self._show(self._test)
        self.test_title.setText("Say something")
        self.test_note.setText(("Try your normal voice, then a whisper." if self.sound_normal.isChecked() else
                                "Talk in your normal voice. A whisper stays a whisper, because “Make it sound normal” is off.")
                               + " Your meeting mic is paused meanwhile.")
        for b in (self.hear_before, self.hear_after, self.again):
            b.setEnabled(False)
        QTimer.singleShot(TEST_SECONDS * 1000, self._test_recorded)

    def _test_recorded(self) -> None:
        if not self._recorder or self._pages.currentWidget() is not self._test:
            return
        x = self._recorder.stop()
        self._recorder = None
        diary.note(f"test: recorded {len(x) / RATE:.1f} s, only my voice {self.only_me.isChecked()}, "
                   f"sound normal {self.sound_normal.isChecked()}")
        self.test_title.setText("Cleaning it up...")
        p, me, normal = self._profile, self.only_me.isChecked(), self.sound_normal.isChecked()
        def work(_):
            engine = Engine(p, me, normal)
            return x, clean(engine, x), engine.unfamiliar_mic

        self._run(work, self._tested)

    def _tested(self, result) -> None:
        self._before, self._after, unfamiliar = result
        before, after = level_db(self._before), level_db(self._after)
        diary.note(f"test: ready to play, before {before:.0f} dB, after {after:.0f} dB, unfamiliar mic {unfamiliar}")
        self.test_title.setText("Hear the difference")
        on = [s for s, w in (("only my voice", self.only_me), ("sound normal", self.sound_normal)) if w.isChecked()]
        note = "Switched on: " + (", ".join(on) or "nothing") + ". Nothing you recorded is kept."
        if before < -60:
            note = "I hardly heard anything. Check that the right microphone is chosen and not muted, then test again."
        elif unfamiliar:
            note = NEW_MIC
        elif after < before - 15:
            note = "Most of this was removed, because it didn't sound like the voice I learned. If it was you, go back " \
                   "and press L to learn your voice again."
        self.test_note.setText(note)
        self._fit()
        for b in (self.hear_before, self.hear_after, self.again):
            b.setEnabled(True)

    def _play(self, x) -> None:
        diary.note(f"playing {level_db(x):.0f} dB")
        try:
            audio.play(x)
        except audio.DeviceProblem as problem:
            self.test_note.setText(str(problem))

    # ---- window ---------------------------------------------------------------------------------------------

    def _tick(self) -> None:
        if self._recorder:
            level = 20 * np.log10(self._recorder.level + 1e-6)
            for meter in (self.learn_meter, self.test_meter):
                meter.show_level(level, None)
        if self._live:
            if not self._live.alive:
                reason = self._live.problem or "The microphone or virtual cable was disconnected. Press Space to start again."
                self.stop()
                self.refresh_devices()
                self._describe()
                self.say(reason)
                return
            self.meter.show_level(self._engine.level, self._profile.usual_db)
            text, colour = DOING[self._engine.status]
            if self._engine.unfamiliar_mic and not self.message.text():
                self.say(NEW_MIC)
            if self._live.dropped > RATE:
                text, colour = "this computer is struggling; close other heavy apps", WARN
            self.doing.setText(f"● {text}")
            self.doing.setStyleSheet(f"color: {colour};")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def closeEvent(self, event) -> None:
        self._closing = True
        self._timer.stop()
        self.stop()
        if self._recorder:
            self._recorder.stop()
        if self._job:
            self._job.wait()
        event.accept()


def clean(engine: Engine, x: np.ndarray) -> np.ndarray:
    """Run a whole recording through the engine, lined up with the original."""
    padded = np.concatenate([x, np.zeros(engine.delay, np.float32)])
    done = [engine.push(padded[i : i + 1024]) for i in range(0, len(padded), 1024)]
    return np.concatenate(done)[engine.delay :]
