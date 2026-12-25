"""Where the speech models live, and how the public ones are fetched."""
import io
import os
import shutil
import tarfile
import urllib.request
from pathlib import Path

_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
_VOXLOCK = f"{_SHERPA}/speech-enhancement-models/sherpa-onnx-voxlock-int8.tar.bz2"
_PRINT = f"{_SHERPA}/speaker-recongition-models/wespeaker_en_voxceleb_CAM++.onnx"

# file name -> smallest plausible size in bytes (catches cut-off downloads)
FILES = {
    "enroll.onnx": 12_000_000,
    "chunk_int8.onnx": 66_000_000,
    "voiceprint.onnx": 29_000_000,
    "encoder.int8.onnx": 120_000_000,
    "vocoder.onnx": 50_000_000,
}


def model_dir() -> Path:
    override = os.environ.get("CLEAN_MIC_MODELS")
    return Path(override) if override else Path(__file__).resolve().parent.parent / "models"


def path(name: str) -> str:
    return str(model_dir() / name)


def missing() -> list[str]:
    folder = model_dir()
    return [
        name
        for name, smallest in FILES.items()
        if not (folder / name).is_file() or (folder / name).stat().st_size < smallest
    ]


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as reply:
        return reply.read()


def _store(name: str, data: bytes) -> None:
    """Write beside the target first, so an interrupted run never leaves half a model."""
    target = model_dir() / name
    part = target.with_suffix(".part")
    part.write_bytes(data)
    shutil.move(part, target)


def download(progress=print) -> list[str]:
    """Fetch the public models. Returns whatever is still missing afterwards."""
    model_dir().mkdir(parents=True, exist_ok=True)
    need = set(missing())
    if need & {"enroll.onnx", "chunk_int8.onnx"}:
        progress("Downloading voice isolation (about 60 MB)...")
        with tarfile.open(fileobj=io.BytesIO(_fetch(_VOXLOCK)), mode="r:bz2") as tar:
            for member in tar:
                name = Path(member.name).name
                if member.isfile() and name in ("enroll.onnx", "chunk_int8.onnx"):
                    _store(name, tar.extractfile(member).read())
    if "voiceprint.onnx" in need:
        progress("Downloading voiceprint (29 MB)...")
        _store("voiceprint.onnx", _fetch(_PRINT))
    return missing()


if __name__ == "__main__":
    left = download()
    print("All models are ready." if not left else "Still missing: " + ", ".join(left))
    raise SystemExit(1 if left else 0)
