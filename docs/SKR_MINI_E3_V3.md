# Ender 3 V2 screen on a BTT SKR Mini E3 V3.0

For an Ender 3, 3 Pro or similar printer with a **BIGTREETECH SKR Mini E3 V3.0** (chip STM32G0B1) that already runs Klipper over USB. You replace the 128 x 64 screen by the color knob screen of an Ender 3 V2. KlipperScreen and Mainsail keep working next to it.

**Not yet tried on a real board.** The firmware builds and passes its tests on a pretend board. The pins come from Marlin's file for this board. If you try it, please open an issue to say how it went.

## What you need
- The knob screen of an **Ender 3 V2**, 480 x 272. Its label says TJC4827..., DWIN, DMG... or DACAI. Not a touch screen.
- A cable you can rewire: single jumper wires, or a 10-wire cable and an adapter.
- A multimeter.

## 1. The cable
> [!WARNING]
> **Do not plug the screen's own cable into the board.** Three wires are in another place on this board, and one of them would end up on the board's RESET. Wrong wires on 5V and GND can destroy the board and the screen.

Do this with the printer switched off and its USB cable unplugged. Take the old screen's cable off EXP1 first.

| Screen (name on its circuit board) | SKR EXP1 pin | Chip pin | Same place as on a Creality 4.2.2? |
|---|---|---|---|
| RX | 3 | PA9 | Yes |
| TX | 5 | PA10 | **No**, there it is 4 |
| ENT | 1 | PB5 | **No**, there it is 5 |
| BEEP | 2 | PA15 | **No**, there it is 6 |
| B | 7 | PB8 | Yes |
| A | 8 | PD6 | Yes |
| GND | 9 | GND | Yes |
| VCC | 10 | 5V | Yes |

Nothing goes to EXP1 pin 4 (RESET) or pin 6 (PB9).

```
        EXP1 on the board
         -----------
  PB5   |  1     2  |  PA15
  PA9   |  3     4  |  RESET, leave empty
  PA10     5     6  |  PB9, leave empty
  PB8   |  7     8  |  PD6
  GND   |  9    10  |  5V
         -----------
```

Pins on these connectors are not always counted the same way, so trust the names and not the numbers. Before you connect the screen, switch the board on and measure: 5V must be between the wires that go to the screen's VCC and GND, the right way round. Switch it off again before you plug the screen in.

## 2. printer.cfg
Put a `#` before each line of these sections if you have them, because they use the same pins:
- `[display]` and any `[display_template]`, `[display_data]` or `[menu]` made for the old screen
- `[output_pin beeper]`

KlipperScreen needs none of them. `[display_status]` can stay.

## 3. Install
Follow steps 1 and 2 of the [README](../README.md#install-never-during-a-print) and set `screen:` to the make on the screen's label. Then:

1. Download `btt-skr-mini-e3-v3-....bin` from [Releases](https://github.com/maaz-shahid99/ender3-klipper-screen/releases/latest), or build it on the computer that runs Klipper:

       ~/ender3-klipper-screen/firmware/build.sh skr-mini-e3-v3

2. Copy that one file (your own build is `firmware/blueprint-lcd-skr-mini-e3-v3.bin`) to a FAT32 card and name it exactly **`firmware.bin`**.
3. Board off, card in the **board's** slot, board on, wait 30 seconds. The file is then called `FIRMWARE.CUR`.
4. `sudo systemctl restart moonraker klipper blueprint`, then `FIRMWARE_RESTART`.

It is your normal Klipper with the screen added: same 8 KiB bootloader, same USB connection. **Never flash the screen itself.**

The screen shows its own logo until Klipper has started. That is normal on this board.

## If something looks wrong
| You see | Do |
|---|---|
| "pin PB5 is reserved for blueprint_lcd", or PA9, PA10, PA15, PB8, PD6 | printer.cfg still uses the old screen: step 2 |
| The knob works, the screen keeps its logo | RX and TX are swapped or loose, or `screen:` is wrong |
| The screen draws, the knob does nothing | Check A, B and ENT |
| The knob goes the wrong way | System > Screen > Knob |

To go back: `install/uninstall.sh`, put printer.cfg back, flash your own Klipper firmware and plug the old screen in.
