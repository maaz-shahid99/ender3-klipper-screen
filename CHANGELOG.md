# Changelog
## 1.1 (29 December 2026)
An Ender 3 V2 or other Creality board that already has the relay firmware does not need new firmware.
- Text menu for the original 128 x 64 screen of the Ender 3 and 3 Pro ([docs/ENDER3.md](docs/ENDER3.md)). Not yet tried on a real printer.
- BTT SKR Mini E3 V3.0 with an Ender 3 V2 screen on a rewired cable ([docs/SKR_MINI_E3_V3.md](docs/SKR_MINI_E3_V3.md)). Not yet tried on a real board.

## 1.0.1 (28 December 2026)
- Ready-made mainboard firmware for every supported board on the Releases page. The firmware itself has not changed.

## 1.0 (27 December 2026)
A V2 that already has the relay firmware does not need new firmware.
- New screens: DWIN, DACAI and the 240 x 320 screen of the Ender 3 V3 SE. Set `screen:` in blueprint.conf.
- New mainboard firmware for the Ender 3 S1 and V3 SE. `firmware/build.sh` now asks which board.
- About shows this repository and its QR code. The credit to the original is in the README.
- The installer warns when printer.cfg uses the pin of the screen's buzzer.

## TJC 6 (27 December 2026)
Restart Klipper after this update. The mainboard does not need new firmware.
- Cancel also stops a macro that only moves or waits, within about two seconds. Before, it went on until its last command. Relative or absolute positioning is put back as it was.
- Now and then one byte of the screen's answer arrives damaged. Such an answer is now understood, and when one is missing the program asks again before it draws the whole page again.

## TJC 5 (27 December 2026)
Restart Klipper after this update. The mainboard does not need new firmware.
- Cancel: the old temperatures and height map are now put back inside Klipper, before the next command. Before, a print that was started from the computer at the same moment could lose its bed heating.
- The screen no longer stands still for several seconds after Klipper itself was stuck.
- A second screen program started by hand no longer paints over the first. When it ends, the first one has the screen again.

## TJC 4 (27 December 2026)
Faults found by trying to break the program on purpose.
- Move: a distance turned for one axis could be sent to another axis when it was changed while the first move was still running.
- Load and Unload stop for good when their page is left. Before, they could go on later, even in a print.
- A press counts only for the button that was selected when the knob went down. For 0.7 seconds after a page changed by itself a press does nothing. Turning while the knob is down is ignored.
- Pause shows "Pausing" at once, and a second press can no longer resume the print.
- Questions that start a movement, save or cancel now start on the safe answer.
- Z nudge: Undo pressed twice no longer goes too far, the 0.5 mm limit holds, and Forget really forgets.
- Tune: changes are dropped when the print has ended, and Undo no longer puts back what the file itself changed.
- Heating for a print, drying and loading no longer switch each other off by accident. The drying time survives a restart of the screen program.
- A printer fault is never hidden by sleep.
- A file uploaded again under the same name is read again. Files with very many arcs, objects printed one at a time and vase mode show the right layers.
- Mistakes in blueprint.conf and odd answers from Moonraker no longer stop the program.
- The preview in a browser takes no commands from other web sites, and never starts an update.
- uninstall.sh removes only its own lines and refuses while a print is running.

## TJC 3 (26 December 2026)
- Fixed: drawings stayed broken when the knob was turned while a page was still being drawn. The screen holds about 4000 bytes that it has not drawn yet and silently loses the rest. Now every piece ends with a question to the screen, and the next piece waits for the answer. No answer: the page is drawn again.
- tests/weak.py tests this with a pretend screen that has the same limits, tests/shake.py turns the knob at random on every page.

## TJC 2 (26 December 2026)
- Faster knob: after a click the screen gets small pieces, so the next click waits for little; the menu drawing follows when the knob rests; previews are wiped in one go.
- Back on the print page, percentage, time and temperatures appear before the drawing of the part.
- Sends up to 10000 bytes a second when idle and 4000 while printing (was 5000 and 3000).
- Nozzle height steps of 0.005 and 0.025 mm, on Z nudge and in the paper test. Heights show three decimals.
- tests/spin.py measures how long a click takes to show.

## TJC 1 (26 December 2026)
- First version for TJC screens, from 0.9.5. See "What was changed" in README.md.
- The About page shows who made the TJC version (`author` in blueprint.conf) and credits Blueprint by iQ860.
- The installer keeps Pillow in ~/blueprint-env instead of using system packages, which Debian 11 no longer serves reliably.
- Fixed: the bed plan failed with dense height maps, because it used letters a TJC screen does not have.

## 0.9.5 (26 December 2026)
- Homing, warming up, height maps, screw checks, probe tests and the start of a paper test now have a Cancel button. The current move ends, the probe goes away, the nozzle lifts clear of the bed, and heaters and height map go back to how they were. The printer doesn't need a restart.
- Emergency stop is still there, as a separate button.

## 0.9.4 (26 December 2026)
- Restart now works after an emergency stop in the middle of homing. Klipper can hang there and ignore every command, so the screen restarts its service instead.

## 0.9.3 (26 December 2026)
- Works with printers set up differently: height maps of any size, round beds, three to eight screws, no probe, no bed heater, no macros.
- Temperature and filament limits come from your own printer.cfg.
- A long idle timeout from a start macro is no longer taken for filament drying.
- System > Setup, and `python3 -m blueprint --check`, list what's on and what to add for the rest.
- Printers without a probe can set the nozzle height with paper.
- The installer accepts other folders for Klipper and its data.

## 0.9.2 (26 December 2026)
- About: the QR code is drawn with plain boxes. The real screen spoiled a small corner of the picture version, so some phones may not have scanned it.

## 0.9.1 (26 December 2026)
- The height line now runs beside the whole part, touches it at both ends and has the height written above it. On wide parts it used to float next to the part.

## 0.9 (26 December 2026)
First public version.
