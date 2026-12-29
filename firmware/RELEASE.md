Ready-made firmware for the printer's **mainboard**, so you don't have to build it yourself.

## Which file
Choose by printer and mainboard chip. The make of the screen does not change the file: you set it with `screen:` in `blueprint.conf`.

| File | Printer and mainboard | Chip | `screen:` | Tried on a real printer |
|---|---|---|---|---|
| `ender3-v2-@V@.bin` | Ender 3 V2, V2 Neo, 3 Max Neo (4.2.2, 4.2.7) | STM32F103 or GD32F303 | `tjc`, `dwin` or `dacai` | The same code on an Ender 3 V2 (4.2.2) with a TJC screen |
| `ender3-s1-f103-@V@.bin` | Ender 3 S1 (CR-FDM24S1_301) | STM32F103 | `tjc`, `dwin` or `dacai` | No |
| `ender3-s1-f401-@V@.bin` | Ender 3 S1 (CR-FDM24S1_301) | STM32F401 | `tjc`, `dwin` or `dacai` | No |
| `ender3-v3se-f103-@V@.bin` | Ender 3 V3 SE (CR4NS200320C13) | GD32F303 | `v3se` | No |
| `ender3-v3se-f401-@V@.bin` | Ender 3 V3 SE (CR4NS200320C14) | STM32F401 | `v3se` | No |
| `btt-skr-mini-e3-v3-@V@.bin` | BTT SKR Mini E3 V3.0 with an Ender 3 V2 screen. **Needs a [rewired cable](https://github.com/maaz-shahid99/ender3-klipper-screen/blob/@TAG@/docs/SKR_MINI_E3_V3.md)** | STM32G0B1 | `tjc`, `dwin` or `dacai` | No |

Not for the S1 Pro, S1 Plus, V3, V3 KE or V3 Plus.

> [!WARNING]
> - **Read the name on your mainboard and the text on its chip first.** On a V2 board the bed heater is on the pin that an S1 or V3 SE uses for the screen.
> - **Never put these files on the screen.** They go into the printer's own card slot.
> - This replaces the printer's normal firmware with Klipper. The printer then needs a computer running Klipper.

## Install
1. Install the screen program first: [README](https://github.com/maaz-shahid99/ender3-klipper-screen#install-never-during-a-print), steps 1 and 2.
2. Copy the one file for your board to an empty FAT32 card. On an STM32F401 board put it in a folder called `STM32F4_UPDATE`. On the SKR Mini E3 V3.0 name it `firmware.bin`.
3. Printer off, card into the **printer's** slot, printer on, wait 30 seconds. If nothing happens, give the file a new name and try again.
4. `sudo systemctl restart moonraker klipper blueprint`, then `FIRMWARE_RESTART`.

USB serial, 250000 baud (the SKR Mini E3 V3.0 uses its own USB port). If Klipper reports a protocol error, your Klipper is too different from the one used here: build the file yourself (README, step 3).

## Source
Built by GitHub from [this version's source](https://github.com/maaz-shahid99/ender3-klipper-screen/tree/@TAG@) and [Klipper @KLIPPER@](https://github.com/Klipper3d/klipper/tree/@KLIPPER@), GPLv3. Based on [Blueprint](https://github.com/iq860/klipper-blueprint) by iQ860.
