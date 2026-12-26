"""Builds dist/CleanMic-Setup.exe on Linux.

Needs: makensis, x86_64-w64-mingw32-gcc and windres, pip, and the model files in models/.
Usage: python installer/build.py [CACHE_FOLDER] [--folder-only]
"""
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
PYTHON = "3.12.10"
PYTHON_URL = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg"

# Parts of Python and the packages that the app never uses.
SKIP_LIB = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages", "venv", "pydoc_data")
SKIP_DLLS = re.compile(r"^(tcl|tk|_tkinter|_test|_ctypes_test|xxlimited|sqlite3|_sqlite3)", re.I)
QT = re.compile(r"PySide6/(__init__\.py|_config\.py|_git_pyside_version\.py|support/.*|Qt(Core|Gui|Widgets)\.pyd"
                r"|pyside6\.abi3\.dll|Qt6(Core|Gui|Widgets)\.dll|plugins/(platforms/qwindows|styles/.*)\.dll)$")
SKIP_SITE = re.compile(r"(\.data/|\.pyi$|\.lib$|/tests?/|^onnxruntime/(transformers|quantization|tools)/|^numpy/f2py/"
                       r"|_sounddevice_data/.*(32bit|arm64|asio))")
# Microsoft's C++ runtime. It must be at least as new as the compiler onnxruntime was built with (14.44), so it comes
# from a newer Qt package than the one shipped, and older copies inside other packages are left out.
RUNTIME = ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll")
RUNTIME_FROM = "PySide6-Essentials==6.12.1"
OLD_RUNTIME = re.compile(r"/(msvcp140|vcruntime140|concrt140|vcomp140|vccorlib140|vcamp140)[^/]*\.dll$", re.I)


def fetch(cache: Path) -> tuple[Path, Path, Path]:
    wheels, runtime, python = cache / "wheels", cache / "runtime", cache / f"python-{PYTHON}.zip"
    shutil.rmtree(wheels, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--only-binary=:all:", "--platform", "win_amd64",
                    "--python-version", "3.12", "-d", wheels, "-r", HERE / "packages.txt"], check=True)
    if not runtime.exists():
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--platform",
                        "win_amd64", "--python-version", "3.12", "-d", runtime, RUNTIME_FROM], check=True)
    if not python.exists():
        urllib.request.urlretrieve(PYTHON_URL, python)
    return wheels, runtime, python


def unpack(archive: Path, target: Path, choose) -> None:
    """Extract the members for which choose(name) returns a path, to that path."""
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            place = None if info.is_dir() else choose(info.filename)
            if place:
                out = target / place
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(info))


def python_file(name: str) -> str | None:
    if not name.startswith("tools/"):
        return None
    parts = name.split("/")[1:]
    if len(parts) == 1:
        return parts[0] if parts[0].endswith(".dll") or parts[0] == "LICENSE.txt" else None
    if parts[0] == "DLLs":
        return None if SKIP_DLLS.match(parts[1]) else "/".join(parts)
    if parts[0] == "Lib":
        return None if parts[1] in SKIP_LIB or "__pycache__" in parts else "/".join(parts)
    return None


def package_file(name: str) -> str | None:
    if name.startswith("PySide6/") and not QT.match(name) or OLD_RUNTIME.search(name):
        return None
    return None if SKIP_SITE.search(name) else f"site/{name}"


def assemble(target: Path, wheels: Path, runtime: Path, python: Path) -> None:
    from clean_mic import models

    shutil.rmtree(target, ignore_errors=True)
    unpack(python, target, python_file)
    (target / "LICENSE.txt").rename(target / "DLLs" / "PYTHON-LICENSE.txt")
    for wheel in sorted(wheels.glob("*.whl")):
        unpack(wheel, target, package_file)
    newer, = runtime.glob("*.whl")
    unpack(newer, target, lambda n: Path(n).name if n in [f"PySide6/{r}" for r in RUNTIME] else None)
    # Search only our own folders, whatever else is installed on the computer.
    (target / "python312._pth").write_text("Lib\nDLLs\nsite\napp\n")
    shutil.copytree(ROOT / "clean_mic", target / "app" / "clean_mic", ignore=shutil.ignore_patterns("__pycache__"))
    left = models.missing()
    if left:
        raise SystemExit(f"Missing models: {left}. Run python -m clean_mic.models and tools/export_models.py first.")
    (target / "app" / "models").mkdir()
    for name in models.FILES:
        shutil.copy2(models.path(name), target / "app" / "models" / name)
    shutil.copy2(HERE / "THIRD-PARTY.txt", target)


def launcher(target: Path, cache: Path) -> None:
    resources = cache / "launcher.o"
    subprocess.run(["x86_64-w64-mingw32-windres", "launcher.rc", resources], cwd=HERE, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-O2", "-Wall", "-municode", "-mwindows", "-static", "-s", "launcher.c",
                    resources, "-o", target / "CleanMic.exe"], cwd=HERE, check=True)


def main() -> None:
    from clean_mic import __version__

    folders = [a for a in sys.argv[1:] if not a.startswith("--")]
    cache = Path(folders[0] if folders else ROOT / "dist" / "cache").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    target, output = cache / "program", ROOT / "dist" / "CleanMic-Setup.exe"
    output.parent.mkdir(exist_ok=True)
    assemble(target, *fetch(cache))
    launcher(target, cache)
    if "--folder-only" in sys.argv:
        print(target)
        return
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"Program folder: {size / 1e6:.0f} MB. Packing...", flush=True)
    subprocess.run(["makensis", "-V2", "-WX", f"-DSOURCE={target}", f"-DOUTPUT={output}", f"-DVERSION={__version__}",
                    "installer.nsi"], cwd=HERE, check=True)
    print(f"{output}: {output.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
