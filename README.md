# Midway of Madness Automation

**1.1.0 beta 3** · Windows x64 · English and Russian Dota 2 clients · Three or four main shop columns

[Download the 1.1.0 beta 3 Windows installer](https://github.com/NiceClown/midway-of-madness-automation/releases/download/v1.1.0-beta.3/MidwayOfMadnessAutomation-1.1.0-beta.3-Setup.exe) · [Stable installer 1.0.0 (Russian client only)](https://github.com/NiceClown/midway-of-madness-automation/releases/download/v1.0.0/MidwayOfMadnessAutomation-1.0.0-Setup.exe) · [Illustrated guide](GUIDE.md) · [Release notes](https://github.com/NiceClown/midway-of-madness-automation/releases/tag/v1.1.0-beta.3) · [Credits](NOTICE.md)

Choose a hero, an item and the augments you want in Dota 2’s **Midway of Madness**. The launcher reads the visible shop, checks each matching column separately and can stop with the offer still in the shop. You can also opt into automatic assembly.

> **Start with Dry Run.** It reads one shop frame without sending mouse input. Live mode can buy and sell items and spend in-game gold. This experimental tool is intended for controlled solo testing. It cannot verify your game mode or guarantee a refund. Check the [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/#4) before use.

## See how it works

[![A recorded Force Staff roll showing how one column changes and the temporary purchases are refunded](docs/guide/08-roll.png)](GUIDE.md#what-a-roll-does)

[Follow the illustrated walkthrough](GUIDE.md) to choose an item, approve augments by picture and check a dry-run match against the correct shop column.

## Capture and quick clicks in beta 3

**GPU capture (DXGI)** is on by default. After F8 the launcher compares the first shop image with a standard Windows capture. If the colors disagree or a fresh image is unavailable, it switches to background MSS. The log identifies the active reader. Leave the display settings as they are. Clear the checkbox to use the original synchronous MSS reader.

The worker requests a single image at a time and discards older work after mouse input. It reuses recognition results only for identical small image patches with the same processing settings. It still checks the visible result of each action.

**Quick clicks** is on by default. It shortens the mouse hold from 24 ms to 8 ms and looks for a visible change in the lower HUD before checking a fresh full frame. The log reports the duration of each completed roll, including the time spent locking and selling. A two-component roll with a paid scroll normally needs eleven separate mouse actions. Each action depends on the game rendering its result. Frame rate and capture latency affect the time.

If the game misses an input, **stop and inspect the shop and inventory**. Clear **Quick clicks** for the longer hold and full-frame polling. The same gold, slot, lock, menu and refund checks apply in both modes. The faster timing has been tested with a virtual mouse on saved frames. Live timing in Dota 2 is unverified. See the [replay measurements](DEVELOPMENT.md#beta-3-replay-measurements).

## Shop layouts

Choose **Dota 2 language** separately from the launcher's display language. Count the main offers from left to right. **Column 4** is available only when the shop shows four main items. The augment panel and limited offers are excluded. The worker checks the shop borders and inventory position when you press F8. If the language, geometry or selected column cannot be confirmed, it stops before buying.

| Action | What it checks |
| --- | --- |
| **Open Image** | Reads a local file without controlling the desktop. English screenshots support flexible shop layouts and show a result for each column. Russian screenshots require a native capture. |
| **Dry Run** | Checks the calibrated HUD, both gold counters, slots and offers. Reports a match or the first proposed action. No mouse input. |
| **Start** | Enables real input after F8. Rolling buys, locks and resells temporary components. Auto-assembly is a separate option. |

**Verification status.** We replayed two manual four-column sessions with a virtual mouse. Bracer changed to Yasha in Russian column 4 and Vampire Fangs changed to Mask of Madness in English column 2. Missing intermediate views were simulated from adjacent captures. We also tested assembly with simulated inventory results. English input and four-column input have not been tested in a running game. Start with a single roll and check the result. See the [English examples](GUIDE.md#english-shop-examples).

## Install

1. Download the **Setup.exe** release asset and run it. Choose **Install**. The installer is unsigned. It includes a private Python runtime, the launcher, icons and calibration profiles. No separate Python installation or package downloads are required.
2. Select **Open launcher** or use the optional **Beta 3** desktop shortcut. The app opens idle. Use the matching installer to open or uninstall a build. Uninstall keeps local preferences and calibration.
3. Choose **English** or **Russian** in the upper-right language selector. Changing the launcher language does not change what the shop reader recognizes.
4. Both clients need Windows OCR for **English (US)**. The Russian client also needs **Russian** OCR. Both modes use Windows PowerShell 5.1 and .NET Framework 4.8. The app does not install Windows features. F8 capture requires an unlocked desktop with the game in the foreground and the shop fully visible.

### Moving from an earlier beta

Beta 3 installs into `%LOCALAPPDATA%\MidwayOfMadnessAutomationBeta3`. Beta 2 uses `%LOCALAPPDATA%\MidwayOfMadnessAutomationBeta2`. Beta 1 stays in `%LOCALAPPDATA%\MidwayOfMadnessAutomationBeta`. The stable build uses `%LOCALAPPDATA%\MidwayOfMadnessAutomation`.

To reuse preferences, close both launchers. Before opening beta 3 for the first time, copy any existing `launcher.json`, `approved.json` and `language.json` from the old `app/local` folder to the new one. Review the limits in the new launcher.

## First run

1. Set **Dota 2 language** to match the game. **Hero** is a manual selection. Choose the hero you are actually playing and a starting column. The catalog filters items by hero, not by round.
2. Type an item name or open **Catalog**. Choose an exact match. Use **Ctrl+F** to return to search.
3. Open **Augments**. Click multiple illustrated cards, then **Save**. The large icon identifies an ability. The corner badge distinguishes its effects. For Marci, try **Unleash → Duration · Strikes per fury**.
4. Review **Limits**. Set the gold reserve, maximum recipe price and per-roll budget. Turn off continuous mode for a fixed roll count and total budget.
5. Click **Dry Run**, switch to the open shop and press **F8**. Check the item, column, gold, effect and proposed action. Stop here if anything differs from the screen.
6. For live input, choose **Start**, return to the shop and press **F8**. **F12**, **Esc**, the launcher’s **Stop** button or losing game focus stops input. Do not move the mouse or rearrange inventory while it runs.

| Option | What it accepts |
| --- | --- |
| At least one approved | One visible augment on the target offer must match. Other bonuses are allowed. |
| Approved augments only | At least one bonus must be present and every visible augment must be approved. Plain components are ignored. |
| Also apply to “Build first” | Applies the same rules when purchasing the prerequisite. An item already in inventory is not graded again. |
| Skip items with penalties | A red penalty on any component excludes the offer, even if a selected augment matches. |
| Quick clicks | On by default. Shortens button holds and uses a small HUD capture while waiting for a response. |
| Buy and assemble matches | Off by default. When enabled, buys the target in the active column after checking its components and price. |

Selections are saved per hero in `app/local/approved.json`. Use **Clear selection → No filter** to accept any augment. **Esc** in the picker discards edits. The search checks the ability and stat labels on the same card. It ignores bonus magnitude and rarity.

## How rolling works

The worker temporarily buys a component, locks combining, buys other required parts and confirms the recipe. It sells temporary purchases, verifies the returned gold and checks the next offer. A rejected variant can still be used for a temporary roll. After two unchanged offers with confirmed refunds, it can switch columns. The global reroll button is never used.

For a two-stage build, enable assembly and set **Build first**. For example, choose **Crystalys** before **Daedalus**. If the prerequisite is already present, its icon must be recognizable. Clear the field for a direct build.

Unclear prices, covered menus, ambiguous stat labels, insufficient space or an unexpected balance stop the operation. **A stop can leave temporary purchases in inventory.** Check inventory and gold before restarting. A match in another column can stop assembly so you can inspect it.

## Compatibility and verification

The included live profiles use a **2560 × 1440 game client area** and the default HUD scale. The three-column English control layout was tested with simulated geometry. Even at the same resolution, HUD scale and shop position can affect recognition. Test your setup before enabling input. Interface checks are based on visible pixels and local Windows OCR. There is no process injection, memory reader or anti-cheat integration.

The catalog covers 31 heroes, 568 ability variants and six item modifiers. Recorded shop frames from Marci and Muerta were used to evaluate recognition. The full catalog has not been validated in live play. Different game updates or labels may require new samples. See the [source and calibration guide](DEVELOPMENT.md).
