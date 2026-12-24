import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from . import models


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Clean Mic")
    app.setStyle("Fusion")
    gone = models.missing()
    if gone:
        QMessageBox.critical(None, "Clean Mic", "Some model files are missing:\n\n" + "\n".join(gone)
                             + "\n\nRun setup.bat again.")
        return 1
    from .ui import Window
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
