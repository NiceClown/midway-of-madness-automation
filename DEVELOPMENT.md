# Development and calibration

The application supports **the Russian Dota 2 client only**. The display language is independent of game recognition. Russian phrases in recognition profiles, search aliases, tests and translations are intentional.

## Run the source

Use Windows x64, CPython 3.12 with Tkinter, Windows PowerShell 5.1 and Russian and US English Windows OCR. The tested Python package versions are listed in [requirements.txt](requirements.txt). The source and build scripts never download packages. Release users can run the offline installer.

From a checkout where the dependencies are available, run these commands in PowerShell.

```powershell
python -B -X utf8 shop.py doctor
python -B -X utf8 launcher.py
```

The launcher uses the single-column profile. Look for `--column | samples ready`. The separate legacy general mode needs a recipe sample in an inventory slot and is not used by the launcher. The GUI reads `local/language.json`. A process can select a display language with `MIDWAY_LANGUAGE=en` or `MIDWAY_LANGUAGE=ru`. This does not change the language of OCR.

## Offline checks

```powershell
python -B -X utf8 -m unittest discover -s tests -v
```

The public tests exercise the transaction model, UI, recognition primitives and translation boundaries without capturing a desktop or controlling a game. Full private shop captures and recovery journals are excluded from the repository and release. For a local file, a dry run can be invoked as follows.

```powershell
python -B -X utf8 shop.py scan --dry-run --file local/shop.png --native-frame --profile muerta --manual-hero --hero Muerta --item "Phase Boots" --column 3 --find-only --any-effect --approve deadshot-45ece7cb --skip-negative --fast --max-recipe 2300
```

Use `--approve` once per approved ID from [the catalog](assets/augments.json). Add `--approved-only` to require every visible augment to be approved. The launcher passes its selections explicitly. A direct command does not load the UI's saved approval list.

## Profiles and privacy

The launcher seeds `local/samples.json` and `local/muerta.json` from [calibration](calibration) only if the local files are missing. The profile name describes the HUD samples. The selected hero determines the actual item pool and effects. Check the display size, HUD scale and shop position before testing. The shipped configuration is for a 2560 × 1440 game area.

Back up your local profiles and settings before teaching new samples. Manual calibration is experimental. A hero-specific profile takes precedence over the shared one. Test changes with a dry run at every stage. The commands below require your own matching frames. The capture command waits for F8 and saves a local image without clicking.

```powershell
python shop.py capture
python shop.py teach layout local/shop.png
python shop.py teach base local/shop.png --slot 2
python shop.py teach lock-menu local/menu-lock.png --slot 1
python shop.py teach sell-menu local/menu-sell.png --slot 1
python shop.py teach locked local/locked.png --slot 1
python shop.py teach active local/active.png --col 2
```

For layout, select columns left to right, from the title plate to the bottom edge, excluding the global reroll button. Use a visible empty slot for the base frame. For menu samples select one label without a price or an adjacent action. Use separate images for each state. The `learn` command asks for two F8 captures to learn the free recipe and backpack. Always inspect the selected profile before any live use.

Keep `local/` private. Screenshots can contain player names and chat. Logs can contain personal paths. Only reviewed static calibration crops are packaged.

## Build an installer

On a provisioned 64-bit Windows build machine with CPython 3.12 and the .NET Framework 4.8 C# compiler, run the following from the repository root.

```powershell
python -B -X utf8 packaging/build.py
```

The build reads an explicit application file list, selected Python standard library files, Tcl/Tk and the installed distributions listed in the build script. It checks package files against wheel metadata and preserves license notices. It excludes external Python environments, installers, user settings and screenshots. Only the resulting Setup.exe is intended for distribution.

For isolated verification, copy Setup.exe into a fresh writable test directory and run it with `--verify`. This mode creates a new `verification` subdirectory, checks installation, removal and reinstallation there, and keeps the test copy for inspection. It refuses to reuse an existing verification folder. It does not write desktop shortcuts or modify the real installation. Use the test copy's `runtime/python.exe` to run `app/shop.py doctor` from the test directory. The installer is unsigned.
