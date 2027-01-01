# Improvements and fixes

Everything that differs from [Blueprint 0.9.5 by iQ860](https://github.com/iq860/klipper-blueprint), the project this one started from.
The original drives the DWIN screen of the Ender 3 V2. This list says what was added, what was fixed, and how each part was checked.
By version: [CHANGELOG.md](CHANGELOG.md).

## Which fixes reach which screen

All pages, the conversation with Klipper and the drawing engine are shared, so every fix below is in all four screen types.

| | `tjc` | `dwin` | `dacai` | `v3se` |
|---|---|---|---|---|
| Pages | 272 x 480 | 272 x 480 | 272 x 480 | 240 x 320, scaled |
| Used on a real printer | **yes**, Ender 3 V2 | not yet | not yet | not yet |
| All automatic tests on a pretend screen | yes | yes | yes | yes |

## New

### Screens and boards
- **TJC screens** (`TJC4827X243`). They copy the DWIN commands only in part: fewer letter sizes, lines with two points only, another brightness range. Pages now use only what every one of these screens can do.
- **DWIN, DACAI and Ender 3 V3 SE screens** through one translation step (`wire()` in `blueprint/dwin.py`). DACAI has no slanted lines and another picture command. The V3 SE has other command codes and a smaller display.
- **Mainboard relay for the V2 family, the S1 and the V3 SE**, with STM32F103 or STM32F401, chosen when it is built.
- **Protection against the wrong firmware.** On a V2 board, pin PA2 is the bed heater; on the S1 and V3 SE it is the screen's data line. The S1 and V3 SE builds leave that pin alone until Klipper has accepted `printer.cfg`, and Klipper refuses one that uses PA2 for a heater.
- Works on boards other than a Raspberry Pi. Used on a Radxa Cubie A5E with Debian 11 and Python 3.9.

### Using it
- Nozzle height in steps of 0.005 and 0.025 mm, on Z nudge and in the paper test. Heights show three decimals.
- Cancel for macros, homing, probing and warming up, without an emergency stop. A macro also stops in the middle of a long move or wait.
- After Cancel the old temperatures, height map and positioning mode are put back inside Klipper, before the next command runs.
- System > Screen > Pictures tests whether a screen can show real pictures. Without them, previews are drawn with boxes.

## Faster
- After a click the screen gets small pieces, so the next click never waits long. The selected button is drawn first, large drawings last.
- Back on the print page, percentage, time and temperatures appear before the drawing of the part.
- Up to 10000 bytes a second when idle and 4000 while printing (was 5000 and 3000).
- A preview that goes away is wiped in one go instead of tile by tile.

## Fixed

### Drawing
- **Broken drawings when the knob was turned while a page was still being drawn.** Measured on a real TJC screen: it draws about 3400 bytes a second, holds about 4000 undrawn bytes, and silently loses the rest. Every piece now ends with a question, and the next one waits for the answer.
- **Damaged answers.** On a real screen 1 answer in about 1400 had one wrong byte and was thrown away. It is now understood. If an answer is missing, the program asks again before it draws the page again.
- No more standstill of several seconds after Klipper itself was stuck.
- The bed plan failed with dense height maps.
- A second screen program started by hand no longer paints over the first.
- A printer fault is never hidden by sleep.

### Moving and filament
- Move: a distance turned for one axis could go to another axis if it was changed while the first move was still running.
- Load and Unload stop for good when their page is left. Before, they could go on later, even in a print.
- Z nudge: Undo pressed twice no longer goes too far, the 0.5 mm limit holds, and Forget really forgets.

### Printing
- Pause shows "Pausing" at once, and a second press can no longer resume the print.
- A print started from the computer while something was being cancelled could lose its bed heating, or start with the wrong positioning mode.
- Tune: changes are dropped when the print has ended, and Undo no longer puts back what the file itself changed.
- Heating for a print, drying and loading no longer switch each other off. The drying time survives a restart of the screen program.
- A file uploaded again under the same name is read again. Files with very many arcs, objects printed one at a time and vase mode show the right layers.

### Buttons
- A press counts only for the button that was selected when the knob went down. For 0.7 seconds after a page changed by itself, a press does nothing.
- Turning while the knob is down is ignored.
- Questions that start a movement, save or cancel begin on the safe answer.

### Installing and settings
- Pillow goes into a folder of its own, so no system package is changed.
- `uninstall.sh` removes only its own lines and refuses while a print is running.
- The installer says so when `printer.cfg` uses pin PB13 (the `beeper` section in Klipper's Ender 3 V2 Neo example), which would keep Klipper from starting.
- Mistakes in `blueprint.conf` and odd answers from Moonraker no longer stop the program.
- The preview in a browser takes no commands from other websites, and never starts an update.

### Left out on purpose
- Everything that writes to the screen's permanent memory, and the original's screen files. Nothing here needs the screen to be flashed.

## How it is tested
| Test | What it does |
|---|---|
| `tests/tour.py` | walks through about 80 pages with the knob only; after every step the screen must equal a fresh drawing |
| `tests/weak.py` | a pretend screen as slow and forgetful as the real one, also with damaged, late and missing answers |
| `tests/shake.py`, `tests/spin.py` | random and very fast knob turns, and how long a click takes to show |
| `tests/bare.py` | printers without a probe, bed heater, macros and so on |
| `tests/needs.py` | every option with something missing (not homed, cold, drying, busy, paused): the right alert, and nothing sent |
| `tests/calm.py`, `tests/audit.py` | accidental presses; every command a page can send |
| `tests/firmware.sh` | the mainboard relay on a pretend board, for all three wirings |

For another screen: `BLUEPRINT_SCREEN=v3se python3 tests/tour.py` (`tjc`, `dwin`, `dacai` or `v3se`).

Not in this folder but also done: Cancel tried against real Klipper code with a simulated mainboard, and the five firmware builds tried with Klipper's own example settings for the right and the wrong printer.

## Known and not fixed
- File names in Cyrillic, Chinese and other scripts show as "?", because these screens only have Latin letters.
- Cancel waits for the current step while homing or probing, and for a single long move that was not sent by a macro.
- No real pictures on the V3 SE: whether its screen can take them over the cable is not known.
- The start-up "No connection" page of the S1 and V3 SE builds appears only after Klipper has connected once.
