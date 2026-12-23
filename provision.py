"""Seed the default HUD profiles once. User calibration always takes priority."""
from pathlib import Path
import shutil


def seed_profiles(root=Path(__file__).resolve().parent):
    folder = root / "local"
    folder.mkdir(exist_ok=True)
    for name in ("samples.json", "muerta.json"):
        source = root / "calibration" / name
        dest = folder / name
        if not source.is_file() or dest.exists():
            continue
        try:
            with source.open("rb") as data, dest.open("xb") as output:
                shutil.copyfileobj(data, output)
        except FileExistsError:
            pass
