# Development and calibration

The beta supports English and Russian clients with three or four main shop columns. Only Start or an explicit live command with confirmation can create a mouse device. Launcher language is independent of game recognition. Russian phrases in recognition profiles, search aliases, tests and translations are intentional.

## Run the source

Use Windows x64, CPython 3.12 with Tkinter, Windows PowerShell 5.1 and US English Windows OCR. The Russian client also requires Russian OCR. The tested Python package versions are listed in [requirements.txt](requirements.txt). The source and build scripts never download packages. Release users can run the offline installer.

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

## Click timing and recognition

The launcher adds `--rapid` by default. This flag implies `--fast` and needs a selected column. It never authorizes input. Use `--fast` alone for the longer button hold and full-frame polling. For example, the following command reads a native frame and has no input device.

```powershell
python -B -X utf8 shop.py scan --dry-run --file local/shop.png --native-frame --profile muerta --manual-hero --hero Marci --item Daedalus --column 4 --find-only --any-effect --rapid --max-recipe 2300
```

The quick path holds a mouse button for 8 ms, uses a high-resolution timer for short waits and polls a bottom strip of the HUD. A strip can only signal a possible transition. A second, full image must confirm a stable change. If the strip is unavailable, the driver uses full captures. Focus, inventory, budget, menu, lock and refund checks remain active. The **Timing** line measures the transaction from preflight through the validated refund. Initial arming, shop binding and startup OCR are outside that interval.

Gold and prices can bypass Windows OCR only when every digit mask matches the local table in [calibration/digits.json](calibration/digits.json) exactly. Unrecognized amounts use Windows OCR. The HUD and shop balances must still agree. OCR requests stay local and larger grayscale images are compressed losslessly. Column mode checks all titles while limiting component recognition to the active offer. Augment filters still evaluate each candidate in its own column.

### Capture in beta 3

The default `MIDWAY_CAPTURE=auto` tries DXGI Desktop Duplication after F8. The only target is the visible game rectangle on one unrotated monitor. The first full image must agree with a reference MSS image on at least 85% of the sampled midtones within four levels per channel. Unsupported displays, large color differences, access loss and timeouts switch the session to background MSS. A second failure uses synchronous MSS. Set `MIDWAY_CAPTURE=mss` in the worker environment or clear **GPU capture (DXGI)** to use that path directly. Opening a file bypasses the live readers.

A worker owns its graphics resources and handles one outstanding request. It copies the full area or the requested HUD rectangle. A mouse event invalidates pending work. DXGI ignores pointer-only updates, timeouts and presentations at or before the last input or accepted presentation. MSS timestamps the beginning of a new read because it lacks a presentation counter. Neither backend can confirm a transaction using a HUD probe alone. Changing readers resets the stability comparison. The worker drops results older than 65 ms. The main thread continues checking focus and cancellation while waiting.

The recognition caches hold up to 128 text tiles, 192 price tiles and 256 pairs of inventory icons. Keys include exact pixel bytes, shape and processing parameters. Failed price segmentation is never memoized. Native columns stay views into the current image. No cache replaces the check for a new observation.

### Beta 3 replay measurements

Median elapsed time in milliseconds on a single Windows PC. The comparison uses six timed runs per build and client after warm-up. Both builds used quick clicks, a virtual mouse with button holds, HUD probes, copies of recorded frames and the Windows OCR worker with its text cache reset between runs. Timings include initial stabilization, recognition, eleven actions and the final refund.

| Four-column replay | Beta 2 | Beta 3 | Reduction |
| --- | ---: | ---: | ---: |
| Russian Bracer | 390.3 | 340.0 | 12.9% |
| English Vampire Fangs | 424.2 | 363.4 | 14.3% |

All click positions and final balances matched. These replays exclude desktop capture, layout binding, OCR startup and game rendering. Some transitions were reconstructed from adjacent frames. The results measure the software path only. Separate checks used a generated test window on two monitors to verify GPU capture, color fallback and cropped reads. Live Dota 2 latency remains unmeasured.

### Beta 2 replay measurements

Median milliseconds on one Windows PC, nine timed rolls for each build and language. The first two timing columns cover initial stabilization, shop reading, all eleven actions and the final refund. The launcher’s **Timing** line starts later, at the transaction preflight. Lock and sales are parts of that transaction.

| Four-column replay | Beta 1 total | Beta 2 total | Beta 2 transaction | Lock | Three sales |
| --- | ---: | ---: | ---: | ---: | ---: |
| Russian Bracer | 2,563 | 492 | 392 | 45 | 139 |
| English Vampire Fangs | 2,756 | 576 | 444 | 49 | 148 |

The harness alternated builds in groups of three after a warm-up, used the Windows OCR worker and cleared its text cache before each roll. It simulated screen capture with copies of in-memory frames, including the missing views described below. A virtual mouse replayed the configured button holds and waits. Each build produced the same button sequence, click coordinates and final gold. These timings exclude OCR startup, initial layout binding, actual desktop capture and the game’s response time. They cannot predict a live frame rate or refund speed.

## English client inspection

The English path uses only the en-US OCR engine. Image inspection reads an English file at several scales. For the calibrated purchase preflight, add `--column` and `--native-frame` with a native 2560 × 1440 screenshot. Omit `--file` for a single F8 capture.

```powershell
python -B -X utf8 shop.py doctor --client en
python -B -X utf8 shop.py scan --client en --file local/shop.png --hero "Arc Warden" --item Crystalys --skip-negative
python -B -X utf8 shop.py scan --client en --file local/shop.png --hero Gyrocopter --item Crystalys --approve calldown-41519894
python -B -X utf8 shop.py english-menu local/menu.png
python -B -X utf8 shop.py scan --client en --file local/shop.png --native-frame --hero Marci --item Vanguard --column 2 --max-recipe 2300 --max-per-roll 7000 --max-gross 7000 --skip-negative --fast
python -B -X utf8 shop.py scan --file local/shop.png --native-frame --manual-hero --hero Marci --item Daedalus --column 4 --any-effect --find-only --max-recipe 2300 --fast
```

The menu diagnostic expects a tight crop of three complete rows with equal height, starting with Show in Shop. It distinguishes Lock Combining from Unlock Combining and rejects longer sale labels. It cannot validate a slot or infer which item owns a menu. Live controls use spatially anchored templates instead. They check the source icon, the menu action and its lock state together. A sale must restore the expected gold. The shop language, column count and inventory edge must stay fixed throughout a transaction.

Private regression runs used real English and Russian frames with simulated intermediate views. They covered the component lock, paid recipe, backpack scroll, reverse sales and a full refund. A closed shop, a wrong language, a lock mismatch or a partial refund stopped the replay. The assembly test used mock inventory results. Full game input on the new layouts remains unverified.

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

For four-column manual calibration use `teach layout local/shop.png --columns 4`. For layout, select columns left to right, from the title plate to the bottom edge, excluding the global reroll button. Use a visible empty slot for the base frame. For menu samples select one label without a price or an adjacent action. Use separate images for each state. The `learn` command asks for two F8 captures to learn the free recipe and backpack. Always inspect the selected profile before any live use.

Keep `local/` private. Screenshots can contain player names and chat. Logs can contain personal paths. Only reviewed static calibration crops are packaged.

## Build an installer

On a provisioned 64-bit Windows build machine with CPython 3.12 and the .NET Framework 4.8 C# compiler, run the following from the repository root.

```powershell
python -B -X utf8 packaging/build.py
```

The build reads an explicit application file list, selected Python standard library files, Tcl/Tk and the installed distributions listed in the build script. It checks package files against wheel metadata and preserves license notices. It excludes external Python environments, installers, user settings and screenshots. Only the resulting Setup.exe is intended for distribution.

For isolated verification, copy Setup.exe into a fresh writable test directory and run it with `--verify`. This mode creates a new `verification` subdirectory, checks installation, removal and reinstallation there, and keeps the test copy for inspection. It refuses to reuse an existing verification folder. It does not write desktop shortcuts or modify the real installation. Use the test copy's `runtime/python.exe` to run `app/shop.py doctor` from the test directory. The installer is unsigned.
