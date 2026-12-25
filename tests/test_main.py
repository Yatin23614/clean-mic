import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

import clean_mic.__main__ as start
from clean_mic import models, ui


@pytest.fixture
def told(monkeypatch, tmp_path):
    app, said = QApplication.instance() or QApplication([]), []
    monkeypatch.setattr(start, "QApplication", lambda _: app)
    monkeypatch.setattr(start.QMessageBox, "critical", lambda *a: said.append(a[2]))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(start.sys, "excepthook", start.sys.excepthook)
    return said


def test_missing_files_are_named(told, monkeypatch):
    monkeypatch.setattr(models, "missing", lambda: ["vocoder.onnx"])
    assert start.main() == start.EXPLAINED
    assert "vocoder.onnx" in told[0] and "install it again" in told[0]


def test_a_failed_start_is_explained_and_logged(told, monkeypatch, tmp_path):
    def broken():
        raise RuntimeError("no luck")

    monkeypatch.setattr(models, "missing", lambda: [])
    monkeypatch.setattr(ui, "Window", broken)
    assert start.main() == start.EXPLAINED
    log = tmp_path / "CleanMic" / "error.log"
    assert str(log) in told[0] and "no luck" in log.read_text("utf-8")
