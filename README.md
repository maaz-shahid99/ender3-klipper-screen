# Blueprint for TJC

Use an Ender 3 V2's **TJC** screen (label `TJC4827X243...`) with Klipper, on its original cable.
A changed copy of [klipper-blueprint](https://github.com/iq860/klipper-blueprint) 0.9.5 by iQ860, which is for DWIN screens only.

> **Not yet tried on a real TJC screen.** What the screen can do was taken from Marlin's TJC support.
> Tested without a printer: every page on a virtual TJC screen, the mainboard firmware build, and the whole
> chain with real Klipper and Moonraker on a pretend mainboard. Stay near the printer the first times. The screen's own files are never changed.

## Do not flash the screen
Nothing here needs it. DWIN screen files on a TJC screen can make it unusable.

## What you need
- Ender 3 V2, Creality 4.2.2 board (4.2.7 has the same connector) with an **STM32F103** chip
- Klipper and Moonraker already working, on a Raspberry Pi 3B or better, or a similar board such as the Radxa Cubie A5E

## Install (never during a print)
1. Copy this folder to the computer that runs Klipper as `~/blueprint-tjc`, then run:

       chmod +x ~/blueprint-tjc/install/*.sh ~/blueprint-tjc/firmware/build.sh
       ~/blueprint-tjc/install/install.sh

   It backs up `printer.cfg` and `moonraker.conf`, adds a few lines and restarts nothing.
2. Check `firmware/klipper.config`: STM32F103, 28 KiB bootloader, USART1, 250000 baud. Change it if your Klipper was built differently.
3. Build the mainboard firmware from your own Klipper: `~/blueprint-tjc/firmware/build.sh ~/klipper`.
   If it says `arm-none-eabi-gcc` is missing: `sudo apt install gcc-arm-none-eabi libnewlib-arm-none-eabi make`.
   Copy `firmware/blueprint-lcd-v1.bin` to an empty FAT32 card under a **name the board has not seen**.
   Printer off, card in the **printer's** slot (not the screen's), printer on, wait 30 seconds.
4. `sudo systemctl restart moonraker klipper blueprint`, then `FIRMWARE_RESTART`.

The cable stays where it is. To go back: `install/uninstall.sh`, then flash your own Klipper firmware again.

## Radxa and other boards
Low-power warnings only exist on a Raspberry Pi. Elsewhere the screen says "No sensor".
Not yet tried on a Radxa.

## Using it
**Turn** to move, **press** to choose, **hold** to go back.

**System > Screen > Pictures** shows two test pictures. Answer Yes only if you see both.
Until then file previews and the growing part are drawn with small boxes, which every TJC should manage.

## If something looks wrong
| You see | Do |
|---|---|
| Missing pieces or stray marks | The screen can't keep up. In `printer.cfg`, under `[blueprint_lcd]`, add `rate_idle: 3000` and `rate_printing: 2000`, then restart Klipper |
| It is correct, but slow | Raise them in steps, to at most `rate_idle: 10000` and `rate_printing: 4000` |
| "Waiting for the Pi" | `systemctl status blueprint` |
| Klipper log: "no screen relay" | Step 3 has not worked yet. Printing works as normal |
| The knob goes the wrong way | System > Screen > Knob |

## What was changed
- Only commands Marlin sends to TJC screens: fonts 1 to 5, two-point lines, boxes, brightness 6 to 40
- Large digits are drawn with boxes instead of a flashed font
- Part drawing and previews use boxes, or JPEG after the picture test
- Writing to the screen's permanent memory (start picture) and the screen files are removed
- Slower sending, and a lower backlight for the board's own "No connection" page
- The virtual screen used by the tests refuses everything a TJC can't do

GPLv3, like the original. Letters: IBM Plex Mono (SIL Open Font License).
