# Midway of Madness Automation

**Russian Dota 2 client only.** Windows x64 · English and Russian launcher · 2560 × 1440 calibration

[Download the Windows installer](https://github.com/NiceClown/midway-of-madness-automation/releases/latest/download/MidwayOfMadnessAutomation-1.0.0-Setup.exe) · [Illustrated guide](GUIDE.md) · [Release notes](https://github.com/NiceClown/midway-of-madness-automation/releases/latest) · [Credits](NOTICE.md)

Choose a hero, an item and the augments you want in Dota 2’s **Midway of Madness**. The launcher reads the visible shop, checks each matching column separately and can stop with the offer still in the shop. You can also opt into automatic assembly.

> **Start with Dry Run.** It reads one shop frame without sending mouse input. Live mode can buy and sell items and spend in-game gold. This experimental tool is intended for controlled solo testing. It cannot verify your game mode or guarantee a refund. Check the [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/#4) before use.

## See how it works

[![A recorded Force Staff roll showing how one column changes and the temporary purchases are refunded](docs/guide/08-roll.png)](GUIDE.md#what-a-roll-does)

[Follow the illustrated walkthrough](GUIDE.md) to choose an item, approve augments by picture and check a dry-run match against the correct shop column.

## Install

1. Download the **Setup.exe** release asset and run it. Choose **Install**. The installer is unsigned. It includes a private Python runtime, the launcher, icons and calibration profiles. No separate Python installation or package downloads are required.
2. Select **Open launcher** or use the optional desktop shortcut. The app opens idle. It installs under `%LOCALAPPDATA%\MidwayOfMadnessAutomation` for the current user. Run the same installer again to open or uninstall it. Uninstall keeps local preferences and calibration.
3. Choose **English** or **Russian** in the upper-right language selector. Changing the launcher language does not change what the shop reader recognizes.
4. Windows OCR for **Russian and English (US)**, Windows PowerShell 5.1 and .NET Framework 4.8 are required. The app does not install Windows features. The game must be running on an unlocked desktop, in the foreground, with the shop fully visible.

## First run

1. **Hero** is a manual selection. Choose the hero you are actually playing and a starting column. The catalog filters items by hero, not by round.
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
| Buy and assemble matches | Off by default. When enabled, buys the target in the active column after checking its components and price. |

Selections are saved per hero in `app/local/approved.json`. Use **Clear selection → No filter** to accept any augment. **Esc** in the picker discards edits. The search checks the ability and stat labels on the same card. It ignores bonus magnitude and rarity.

## How rolling works

The worker temporarily buys a component, locks combining, buys other required parts and confirms the recipe. It sells temporary purchases, verifies the returned gold and checks the next offer. A rejected variant can still be used for a temporary roll. After two unchanged offers with confirmed refunds, it can switch columns. The global reroll button is never used.

For a two-stage build, enable assembly and set **Build first**. For example, choose **Crystalys** before **Daedalus**. If the prerequisite is already present, its icon must be recognizable. Clear the field for a direct build.

Unclear prices, covered menus, ambiguous stat labels, insufficient space or an unexpected balance stop the operation. **A stop can leave temporary purchases in inventory.** Check inventory and gold before restarting. A match in another column can stop assembly so you can inspect it.

## Compatibility and verification

The included profiles use a **2560 × 1440 game client area** and a Russian HUD. English game menus and other layouts are unsupported. Even at the same resolution, HUD scale and shop position can affect recognition. Test your setup before enabling input. Interface checks are based on visible pixels and local Windows OCR. There is no process injection, memory reader or anti-cheat integration.

The catalog covers 31 heroes, 568 ability variants and six item modifiers. Recorded shop frames from Marci and Muerta were used to evaluate recognition. The full catalog has not been validated in live play. Different game updates or labels may require new samples. See the [source and calibration guide](DEVELOPMENT.md).
