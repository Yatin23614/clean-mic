import subprocess
import sys

from clean_mic import diary


def test_a_hard_crash_leaves_the_last_step_and_a_trace(tmp_path):
    code = ("import sys, faulthandler, pathlib; from clean_mic import diary; diary.start(pathlib.Path(sys.argv[1])); "
            "diary.note('loading voice isolation'); faulthandler._sigsegv()")
    assert subprocess.run([sys.executable, "-c", code, str(tmp_path)]).returncode != 0
    text = (tmp_path / diary.NAME).read_text("utf-8")
    assert "loading voice isolation" in text and "Fatal Python error" in text and "closed normally" not in text


def test_the_last_record_is_kept_when_the_app_starts_again(tmp_path):
    for step in ("first", "second"):
        diary.start(tmp_path)
        diary.note(step)
        diary.end()
    assert "first" in (tmp_path / diary.PREVIOUS).read_text("utf-8")
    text = (tmp_path / diary.NAME).read_text("utf-8")
    assert "second" in text and text.rstrip().endswith("closed normally")


def test_notes_without_a_record_are_harmless():
    diary.note("nothing open")
