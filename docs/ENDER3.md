# Ender 3 and Ender 3 Pro: text menu for the original screen

The stock 128 x 64 knob screen stays, on its own cable. No drawings, only text, but with the functions of the Ender 3 V2 version.
It runs inside Klipper. **You don't need the firmware files from the Releases page**: normal Klipper firmware for your board is enough.

**State:** tested with real Klipper on a pretend printer, with and without a probe. **Not yet tried on a real one.** Stay next to the printer the first times, and please open an issue to say how it went.

## Install (never during a print)
On the computer that runs Klipper:

    git clone https://github.com/maaz-shahid99/ender3-klipper-screen ~/ender3-klipper-screen
    ~/ender3-klipper-screen/install/ender3.sh 422
    sudo systemctl restart klipper

Use `422` for the 32-bit Creality boards 4.2.2 and 4.2.7, and `melzi` for the 8-bit boards 1.1.x. The name is printed on the board. For any other board, first add the `[display]` section from Klipper's example for that board to `printer.cfg`, then run `ender3.sh` without a name. That is also the way for a BTT SKR Mini E3 V3.0, where this screen fits with its own cable.

It makes a copy of `printer.cfg` first. To take it out: `install/ender3.sh remove`.

## Using it
**Turn** to move, **press** to choose, **hold** to go back. On a number: press, turn, press to keep, or hold to undo.

| Page | What it does |
|---|---|
| Start page | temperatures, height, percentage, time left and when it ends, layer, file name |
| Pause, Tune, Cancel print | speed, flow, fan and height follow while you turn; also nozzle, bed, pressure advance, acceleration, retraction |
| Tune > Height | steps of 0.005, 0.01, 0.025 and 0.05 mm |
| Print | files, newest first, with the time and weight from the slicer |
| Filament | load and unload with a Stop that works at once, push or pull, purge line and drying if you have those macros |
| Preheat, Move | your own presets; moving by 0.1, 1, 10 or 50 mm |
| Level | screw check, corners with paper, height map, nozzle height with paper, probe test. Only what your printer can do is shown |
| Macros | everything in `printer.cfg` that does not start with `_` |
| System | address, heat and memory of the computer, restart, emergency stop |

**Cancel** works while homing, probing, warming up and in macros, without an emergency stop. Questions always start on the safe answer, and errors from Klipper are shown.

## Settings
In `printer.cfg`, under `[ender3_menu]`: `presets`, `load_temp`, `load_mm`, `level_bed`, `screw_ok`, `macros_hide`.
If the knob turns the wrong way, swap the two `encoder_pins` under `[display]`.

## Good to know
- After an emergency stop or a printer fault the screen stands still. Restart from the computer: this screen is driven by Klipper itself, and Klipper has stopped.
- Names of files with `"`, `\`, `;`, `#` or `*` can't be printed from the screen. Other scripts than Latin show as "?".
- Should also fit other printers with this screen, such as the Ender 3 Neo, 3 Max and CR-10, and other 128 x 64 screens that Klipper supports. Not tried.
