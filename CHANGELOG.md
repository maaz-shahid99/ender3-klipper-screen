# Changelog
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
