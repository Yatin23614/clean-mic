import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__, diary, models
from .profile import default_folder

EXPLAINED = 3  # exit code: the user has already been told what went wrong


def _explain(text: str) -> int:
    QMessageBox.critical(None, "Clean Mic", text)
    return EXPLAINED


def _log_problem(kind, error, trace) -> Path:
    log = default_folder() / "error.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    diary.note(f"problem: {kind.__name__}: {error}")
    log.write_text(f"Clean Mic {__version__}\n" + "".join(traceback.format_exception(kind, error, trace)), "utf-8")
    return log


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Clean Mic")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    diary.start(default_folder())
    sys.excepthook = _log_problem  # a slip while running is written down but doesn't close the window
    gone = models.missing()
    if gone:
        return _explain("Some of Clean Mic's files are missing or damaged:\n\n" + "\n".join(gone)
                        + "\n\nPlease install it again.")
    try:
        from .ui import Window
        window = Window()
        window.show()
    except Exception:
        log = _log_problem(*sys.exc_info())
        return _explain(f"Clean Mic couldn't start. The details are in:\n\n{log}")
    code = app.exec()
    diary.end()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
