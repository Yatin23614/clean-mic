from clean_mic import models


def test_missing_and_cut_off_files_are_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEAN_MIC_MODELS", str(tmp_path))
    assert models.missing() == list(models.FILES)
    (tmp_path / "enroll.onnx").write_bytes(b"cut off")
    assert "enroll.onnx" in models.missing()
    with open(tmp_path / "enroll.onnx", "wb") as f:
        f.truncate(models.FILES["enroll.onnx"])
    assert "enroll.onnx" not in models.missing()
