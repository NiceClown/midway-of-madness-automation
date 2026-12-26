# Notices

Midway of Madness Automation is an independent tool. It is not affiliated with or endorsed by Valve. Dota 2, in-game artwork, ability icons, hero portraits and recognizable game interface elements belong to their respective rights holders.

## Catalog and recognition data

- [Valve's update notes](https://www.dota2.com/news/updates/16749/) identify the mode as Midway of Madness.
- Item and hero illustrations come from [Midway Builds](https://midwaybuilds.me/items/).
- [Battlepass](https://battlepass.ru/dota2/temnyy-karnaval/balagan-bezumiya/primochki) and [Unlucky](https://unlucky.rip/#balagan/bafy) supplied reference data for the augment catalog. Russian game labels are kept for recognition. English display labels describe the same effects.
- The [item pools](assets/pools.json) and [augment catalog](assets/augments.json) include source links. A catalog entry does not guarantee availability in a particular round.
- Calibration profiles contain small in-game UI samples and positions. They do not contain complete desktop images or game recordings.

## Included runtime

The Windows installer contains an isolated copy of CPython 3.12 with Tcl/Tk, NumPy, OpenCV, Pillow and MSS. Upstream license notices are distributed in the runtime folder. See `runtime/LICENSE.txt`, the Tcl/Tk license files under `runtime/tcl`, the distribution metadata in `runtime/Lib/site-packages` and OpenCV's license and third-party notice files under `cv2`. The app uses the Windows OCR components provided by Windows. No language packs are included. The optional GPU reader uses Windows Direct3D 11 and DXGI through Python ctypes. It requires no separate capture driver or package.
