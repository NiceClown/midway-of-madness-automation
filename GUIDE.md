# Illustrated shop guide

[Back to the project](README.md) · [See one complete roll](#what-a-roll-does)

## English shop examples

In the beta, set **Dota 2 language** to **English** and select the hero and item. Use **Open Image** with a saved PNG, JPEG or WebP shop screenshot. Each row in the log describes a separate column. A component number counts from the top of that column. Full-size originals give the best results.

| Reference | What to look for with **Skip items with penalties** enabled |
| --- | --- |
| [Arc Warden, four offers](https://github.com/ValveSoftware/Dota2-Gameplay/issues/38382) | Bracer has a shaded penalty on component 2. Crystalys has a red Eldritch card on component 1. Maelstrom's cooldown and mana cost reductions are beneficial. The side offer is separate. |
| [Troll Warlord, second screenshot](https://github.com/ValveSoftware/Dota2-Gameplay/issues/37790) | Sange has a red penalty below its normal augment. Specialist's Array in column 3 has Fervor. |
| [Hoodwink, narrow HUD](https://github.com/ValveSoftware/Dota2-Gameplay/issues/38418) | Reject Maelstrom in column 3. Its second component increases shop costs. A positive number can be a penalty. |
| [Gyrocopter shop in the CyberScore guide](https://cyberscore.live/en/articles/midway-of-madness-complete-guide-and-tips/) | Compare Call Down on Pelt of the Old Wolf with Call Down on Crystalys. The stat pairs differ. |

These third-party screenshots are linked for reference and excluded from the installer. Image inspection can work on layouts that cannot be used for input. Before enabling clicks, run **Dry Run** inside the game with the 2560 × 1440 HUD. Some small labels remain unreadable.

The screenshots below show a Russian client and the earlier launcher. In the beta, pick the game language in **Dota 2 language**. The language switch at the top changes the launcher text. Steps 1–5 require no game clicks.

### Four-column example

Count the four item headings from the left. Ignore the side offers. In our recorded English Marci shop the columns read Pipe of Insight, Vampire Fangs, Vanguard and Power Treads. Choose **Column 2** to roll Vampire Fangs. Its Voodoo Mask had Unleash with strikes per fury and duration. Vanguard in column 3 had a different Unleash effect. A penalty on columns 1 or 4 does not apply to either mask.

The manual transaction went from 23,208 to 21,108 gold, then back to 23,208 after the scroll and masks were sold. Only column 2 changed. Its new Mask of Madness had a penalty on the second component. **Skip items with penalties** excludes it as a target. Temporary rolls remain possible. If the shop closes during a sale, the worker stops. Reopen it and inspect any remaining purchases before starting again.

## 1. Choose the hero and starting column

In this example we want **Phase Boots** for **Muerta**. Choose Muerta manually and set **Starting column** to **Column 3** (shown as **Right** in the older screenshot). Select your actual hero in your own session. The launcher uses this choice to decide which items and augments to show.

**Quick clicks** sits next to the assembly option. It starts enabled. To compare timings, use a single roll with a budget you have checked. The **Timing** line shows the complete cycle, the lock step and the sum of all sales. The lock and sales times are included in the cycle. They cover opening the context menu, finding the command and waiting for its visible result. A dry run never sends a click and cannot measure the game’s response time.

**GPU capture (DXGI)** appears below **Quick clicks** in beta 3. Start with a **Dry Run**. After F8, check the **Capture** line. **DXGI** means the GPU reader passed the initial color check. **Background MSS** means the reader switched to the standard Windows capture in a worker thread, for example if highlights looked too bright. This does not change your monitor settings. Uncheck **GPU capture (DXGI)** to use synchronous MSS from the start.

If an action fails to register, press **F12** or **Esc**, check the remaining items and gold, then turn off **Quick clicks** for a longer button hold. A new run does not automatically undo an interrupted purchase.

Leave **Buy and assemble matches** unchecked to stop with the matching offer still in the shop. Keep **Skip items with penalties** checked to exclude any offer with a red penalty on a component.

![Launcher with Muerta, Right, Phase Boots and Skip items with penalties selected](docs/guide/01-target.png)

## 2. Pick the item by picture

Open **Catalog** or press **Ctrl+F** in the main window and start typing an item name. Select the exact card or suggestion. The gold outline and check mark show the selected item.

The **Midway** tab contains event items for the selected hero. A hero can have an item in their catalog before it becomes available in the current round.

![Muerta’s item catalog with Phase Boots outlined in gold](docs/guide/02-catalog.png)

## 3. Approve specific augment cards

Open **Augments**. The top row filters by ability. The small badge in the corner of each picture helps distinguish different effects on the same ability.

Here we selected **Dead Shot · Cooldown and mana cost** and **Gunslinger · Chance**. Both cards turn green. Click **Save** to keep this pool for Muerta.

![Two approved augment cards and the At least one approved option](docs/guide/03-augments.png)

| Choose | Result |
| --- | --- |
| **At least one approved** | A single selected effect on the target offer is enough. Other positive bonuses are allowed. |
| **Approved augments only** | Every visible augment must be approved. At least one must be present. You do not need to roll every selected effect at once. |
| **Also apply to “Build first”** | The prerequisite must pass the same filter when purchased. |
| **Clear selection → No filter** | Any augment is acceptable. The penalty checkbox still applies independently. |

## 4. Set a spending limit

Open **Limits** and uncheck **Continue until a match or manual stop** to set a fixed number of rolls. The example allows four rolls with a reserve of 2,000 gold, a recipe cap of 2,300 and a maximum of 7,000 per roll. The total budget is 28,000 in gross purchases. These are example limits, not a guarantee that every item will be affordable.

![Limits dialog with four rolls, a gold reserve and separate purchase caps](docs/guide/04-limits.png)

## 5. Check the result without buying

Choose **Dry Run**. Bring the open shop to the foreground, move the cursor clear of the offers and press **F8**. The worker reads one frame. It sends no mouse input.

### Read the correct column

This is one recorded shop frame. The reader checks the item heading first, then the ability and all stat lines on the same component inside that column.

![Three shop columns with the Force Staff penalty and Phase Boots match highlighted](docs/guide/05-columns.png)

- **Left** has Vampire Fangs, a different item.
- **Middle** has Gunslinger on Force Staff. That bonus cannot count toward Phase Boots. The red bar below the first component also shows a strength penalty.
- **Right** has Dead Shot on Blades of Attack under Phase Boots. The two reductions lower cooldown and mana cost. These are beneficial and do not trigger the penalty filter.

### Compare the log

This result came from a dry run on the frame above. **FOUND** identifies Phase Boots in column 3 with 10,264 gold. The **3. Dead Shot** entry identifies component 3 inside the matched offer. The column and component numbers happen to be the same here.

![Dry-run result showing Phase Boots, column 3, Dead Shot and 10,264 gold](docs/guide/06-match.png)

Stop if the result disagrees with your screen. The bundled profiles expect a 2560 × 1440 game area. See [calibration and troubleshooting](DEVELOPMENT.md#profiles-and-privacy) for different layouts.

## 6. Decide whether to buy

**Start** enables live input after you return to the shop and press **F8**. Even with automatic assembly off, rolling involves temporary purchases and sales. Use this only for controlled solo testing. Review the [project notes](README.md) before enabling live input.

To buy a match automatically, enable **Buy and assemble matches**. Here the target is **Daedalus** and **Build first** is set to **Crystalys**. Clear the prerequisite field for a direct build. This example shows the configuration, not a guaranteed drop.

![Optional two-stage assembly with Crystalys as the prerequisite for Daedalus](docs/guide/07-build.png)

## What a roll does

This separate recording starts with **10,284 gold**. The worker buys Staff of Wizardry for 820, locks combining, buys Fluffy Hat for 258 and takes the 979-gold recipe. Only the left column changes. The worker then sells the temporary scroll and both purchased parts.

![Six stages of a recorded Force Staff roll, including the lock command, paid recipe, Keen Optic replacement, sale and balance check](docs/guide/08-roll.png)

The balance went from **10,284 → 8,227 → 10,284** in this recording. Other rolls can have different prices or refunds. The worker checks the actual balance before continuing.

**Stop immediately** with **F12** or **Esc**. Switching away from Dota 2 also stops input. A stop can leave temporary items or a locked component behind. Check the inventory, backpack and gold before restarting.
