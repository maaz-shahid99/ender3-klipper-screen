# Ender 3 screen for Klipper

Keep using the **original knob screen** of your Ender 3 with Klipper, on its original cable: files with previews, live printing, tuning, levelling, height map, filament, macros and settings.

<p align="center">
<img src="docs/img/blueprint-building.gif" width="265" alt="A part building up layer by layer on the screen">
<img src="docs/img/blueprint-interface.gif" width="265" alt="A walk through the menus: files, live tuning, filament, bed levelling, height map">
<br><sub>GIFs by <a href="https://github.com/iq860">iQ860</a>, from the original <a href="https://github.com/iq860/klipper-blueprint">Blueprint</a> (GPLv3). They show the original version, so some pages look a little different here.</sub>
</p>

![Pages on the 272 x 480 screen](docs/img/pages-272x480.png)

## Credits
This is a changed version of **[Blueprint](https://github.com/iq860/klipper-blueprint) by [iQ860](https://github.com/iq860)**, version 0.9.5. The idea, the look, the page design and the way it talks to Klipper are iQ860's work. If you like this, give the original a star too.

What was added and fixed here: **[IMPROVEMENTS.md](IMPROVEMENTS.md)**.

Screen commands and pins were learned from [Marlin](https://github.com/MarlinFirmware/Marlin), [Klipper](https://github.com/Klipper3d/klipper), and the Ender 3 V3 SE and DACAI screen work of [jpcurti](https://github.com/jpcurti/ender3-v3-se-klipper-with-display) and the Petrel projects.

## Which printers

| Printer | `screen:` | Firmware | State |
|---|---|---|---|
| Ender 3 V2 (board 4.2.2 or 4.2.7), TJC screen | `tjc` | `v2` | **Works on a real printer** (4.2.2, TJC4827X243_011) |
| Ender 3 V2, DWIN or DACAI screen | `dwin`, `dacai` | `v2` | Not yet tried on a real one |
| Ender 3 V2 Neo, Ender 3 Max Neo | see the label | `v2` | Not yet tried on a real one |
| Ender 3 S1 (not Pro or Plus), STM32F103 | see the label | `s1` | Not yet tried on a real one |
| Ender 3 S1 (not Pro or Plus), STM32F401 | see the label | `s1-f401` | Not yet tried on a real one |
| Ender 3 V3 SE, board CR4NS200320C13 | `v3se` | `v3se` | Not yet tried on a real one |
| Ender 3 V3 SE, board CR4NS200320C14 | `v3se` | `v3se-f401` | Not yet tried on a real one |
| Any printer with a BTT SKR Mini E3 V3.0 and an Ender 3 V2 screen | see the label | `skr-mini-e3-v3` | Not yet tried on a real one. **Needs a rewired cable: [docs/SKR_MINI_E3_V3.md](docs/SKR_MINI_E3_V3.md)** |

"Not yet tried" means: every page passes the tests on a pretend screen with that screen's commands, and the firmware builds and passes its tests on a pretend board. Stay next to the printer the first times, and please open an issue to say how it went.

**Ender 3 and Ender 3 Pro** (the older 128 x 64 screen): there is a text menu with the same functions. It installs differently and needs no special firmware: **[docs/ENDER3.md](docs/ENDER3.md)**.

**Not possible:** printers with a touch screen (S1 Pro, S1 Plus, V3, V3 KE, V3 Plus).

## Two warnings
- **Never flash the screen.** Nothing here needs it, and files for another make of screen can ruin it.
- **Flash the firmware for your own board.** Read the name printed on the mainboard. On a V2 board the bed heater is on the pin that an S1 or V3 SE uses for the screen. The S1 and V3 SE builds leave that pin alone until Klipper has accepted your settings, but don't rely on that.

## What you need
- Klipper and Moonraker already working, with the mainboard connected by USB
- Raspberry Pi 3B or better, or a similar board. Used on a Radxa Cubie A5E

## Install (never during a print)
1. On the computer that runs Klipper:

       git clone https://github.com/maaz-shahid99/ender3-klipper-screen ~/ender3-klipper-screen
       ~/ender3-klipper-screen/install/install.sh

   It backs up `printer.cfg` and `moonraker.conf`, adds a few lines and restarts nothing.
2. Look at the label on the back of the screen and set `screen:` in `~/printer_data/config/blueprint.conf`:
   `tjc` (TJC4827...), `dwin` (DWIN or DMG...), `dacai` (DACAI) or `v3se` (Ender 3 V3 SE).
   If the installer mentioned pin PB13, put a `#` before each line of that section in `printer.cfg`.
3. Get the mainboard firmware. Either download the file for your board from **[Releases](https://github.com/maaz-shahid99/ender3-klipper-screen/releases/latest)**,
   or build it from your own Klipper, with the name from the table above, for example:

       ~/ender3-klipper-screen/firmware/build.sh v2

   If `arm-none-eabi-gcc` is missing: `sudo apt install gcc-arm-none-eabi libnewlib-arm-none-eabi make`.
   The builds for Creality boards use USB serial at 250000 baud. The bootloader is 28 KiB on STM32F103 and 64 KiB on STM32F401.
4. Copy the `.bin` file (your own build is `firmware/blueprint-lcd-....bin`) to an empty FAT32 card under a **name the board has not seen**.
   On an STM32F401 board put it in a folder called `STM32F4_UPDATE`. On the SKR Mini E3 V3.0 the name must be `firmware.bin`.
   Printer off, card in the **printer's** slot (not the screen's), printer on, wait 30 seconds.
5. `sudo systemctl restart moonraker klipper blueprint`, then `FIRMWARE_RESTART`.

To go back: `install/uninstall.sh`, then flash your own Klipper firmware again.

## Using it
**Turn** to move, **press** to choose, **hold** to go back.

**System > Screen > Pictures** shows two test pictures. Answer Yes only if you see both. Until then previews and the growing part are drawn with small boxes, which every screen can do. The V3 SE always uses boxes.

**System > Screen > Theme** changes between Original and Minimal, a light and quiet look. So far Minimal draws Home, Files, Print and Tune, and every other page looks as in Original. The V3 SE always uses Original.

![Pages on the 240 x 320 screen](docs/img/pages-240x320.png)

## If something looks wrong
| You see | Do |
|---|---|
| Nothing, or nonsense | Try another `screen:` in `blueprint.conf`, then `sudo systemctl restart blueprint` |
| Missing pieces or stray marks | In `printer.cfg`, under `[blueprint_lcd]`, add `rate_idle: 3000` and `rate_printing: 2000`, then restart Klipper |
| "Waiting for the Pi" | `systemctl status blueprint` |
| "pin PB13 is reserved for blueprint_lcd" | Remove the `[output_pin beeper]` section from `printer.cfg` |
| "pin PA2 is reserved for blueprint_lcd" | **This firmware is for another board.** Flash the right one |
| Klipper log: "no screen relay" | The new firmware is not on the board yet. Printing works as normal |
| The knob goes the wrong way | System > Screen > Knob |

Low-power warnings only exist on a Raspberry Pi. Elsewhere the screen says "No sensor".

## License
[GPLv3](LICENSE), like the original. Letters: IBM Plex Mono and Inter (SIL Open Font License, see [fonts](fonts)).
