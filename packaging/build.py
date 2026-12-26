"""Build the offline Windows installer from the active, already provisioned CPython."""
import base64
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
PY = Path(sys.base_prefix)
VERSION = "1.1.0-beta.3"
PRODUCT = "MidwayOfMadnessAutomation"
MODULES = """augment_scan augment_ui augments column_roll desktop driver engine english_shop fastcapture gallery
guided shop_profiles i18n launch_options launcher ocr penalties provision recipes samples setup_ui shop
single ui_theme vision""".split()
FILES = """settings.json choices.json roll.json winocr.ps1 README.md NOTICE.md DEVELOPMENT.md requirements.txt GUIDE.md
calibration/controls.json calibration/digits.json calibration/muerta.json calibration/samples.json locales/ru.json locales/stats.json
assets/balagan.ico assets/balagan.png assets/catalog.json assets/pools.json assets/augments.json""".split()
WHEELS = {"numpy": ("numpy", "numpy.libs"), "opencv-python": ("cv2",),
          "mss": ("mss",), "pillow": ("PIL",)}


def application(z):
    for file in [name + ".py" for name in MODULES] + FILES:
        z.write(ROOT / file, "app/" + file)
    for image in sorted((ROOT / "docs/guide").glob("*.png")):
        z.write(image, "app/docs/guide/" + image.name)
    for group in ("heroes", "items", "abilities"):
        for file in sorted((ROOT / "assets" / group).glob("*.webp")):
            z.write(file, "app/" + file.relative_to(ROOT).as_posix())


def runtime(z):
    # An isolated interpreter: no external packages, user site, registry paths or PYTHONPATH.
    z.writestr("runtime/python312._pth", ".\nLib\nDLLs\nLib/site-packages\n../app\n")
    for name in ("python.exe","pythonw.exe","python312.dll","python3.dll",
                 "vcruntime140.dll","vcruntime140_1.dll","LICENSE.txt"):
        z.write(PY / name, "runtime/" + name)
    for file in sorted((PY / "DLLs").iterdir()):
        if file.suffix.lower() in (".dll", ".pyd") and not file.name.startswith(("_test","_ctypes_test")):
            z.write(file, "runtime/DLLs/" + file.name)
    # Read only the standard library. Never include the full site-packages directory.
    for name in sorted(sys.stdlib_module_names):
        if name in ("ensurepip", "idlelib", "turtledemo", "test", "venv", "lib2to3"):
            continue
        path = PY / "Lib" / name
        if path.is_dir():
            files = path.rglob("*")
        else:
            files = [path.with_suffix(".py")]
        for file in sorted(files):
            if file.is_file() and file.suffix in (".py",".pem",".pickle",".txt") and not (
                    {"test","tests","__pycache__"} & set(file.relative_to(PY).parts)):
                z.write(file, "runtime/" + file.relative_to(PY).as_posix())
    for name in ("tcl8","tcl8.6","tk8.6"):
        for file in sorted((PY/"tcl"/name).rglob("*")):
            if file.is_file() and "demos" not in file.parts:
                z.write(file, "runtime/" + file.relative_to(PY).as_posix())
    for package, folders in WHEELS.items():
        dist = metadata.distribution(package)
        print(package, dist.version, flush=True)
        licenses = 0
        for entry in dist.files:
            top = entry.parts[0]
            license_file = "license" in entry.name.lower() or "licenses" in entry.parts
            if top not in folders and not (top.endswith(".dist-info") and
                    (license_file or entry.name == "METADATA")):
                continue
            if ".." in entry.parts or {"__pycache__", "tests", "test"} & set(entry.parts):
                continue
            if entry.suffix in (".pyc",".pyi",".h",".lib",".a",".cpp",".c") or entry.name.startswith("opencv_videoio_"):
                continue
            if not entry.hash or entry.hash.mode != "sha256":
                raise ValueError("Unverified wheel entry: " + str(entry))
            data = entry.locate().read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            if digest != entry.hash.value:
                raise ValueError("Wheel checksum mismatch: " + str(entry))
            licenses += int(license_file)
            z.writestr("runtime/Lib/site-packages/" + entry.as_posix(), data)
        if not licenses:
            raise ValueError("Missing license for " + package)


def build():
    if sys.platform != "win32" or sys.version_info[:2] != (3,12) or struct.calcsize("P") != 8:
        raise RuntimeError("Build with 64-bit CPython 3.12 for Windows.")
    DIST.mkdir(exist_ok=True)
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    dest = DIST / (PRODUCT + "-" + VERSION + "-Setup.exe")
    with tempfile.TemporaryDirectory(dir=DIST) as folder:
        folder = Path(folder)
        with zipfile.ZipFile(folder / "payload.bin", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            application(z)
            runtime(z)
            if len(set(z.namelist())) != len(z.namelist()):
                raise ValueError("Duplicate installer files")
            print(len(z.namelist()), "packaged files", flush=True)
        subprocess.run([str(compiler), "/nologo", "/optimize+", "/debug-", "/platform:x64",
                        "/target:winexe", "/codepage:65001", "/out:Setup.exe",
                        "/win32icon:" + str(ROOT / "assets/balagan.ico"), "/resource:payload.bin,Payload",
                        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.IO.Compression.dll",
                        "/r:Microsoft.CSharp.dll", str(ROOT / "packaging/Setup.cs")], cwd=folder, check=True)
        (folder/"Setup.exe").replace(dest)
    print(dest, dest.stat().st_size, hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
