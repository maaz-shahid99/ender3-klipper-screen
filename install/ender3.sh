#!/bin/bash
# Text menu for the stock 128x64 knob screen (Ender 3, 3 Pro and others). Safe to run again.
#   install/ender3.sh 422      32-bit Creality board 4.2.2 or 4.2.7
#   install/ender3.sh melzi    8-bit Creality board 1.1.x
#   install/ender3.sh          any board, if your printer.cfg already has a [display] section
#   install/ender3.sh remove   takes it out again
# Klipper or its data somewhere else? KLIPPER=~/my-klipper PRINTER_DATA=~/printer_1_data MOONRAKER_PORT=7126 install/ender3.sh ...
set -e
dir=$(cd "$(dirname "$0")/.." && pwd); k=${KLIPPER:-$HOME/klipper}; c=${PRINTER_DATA:-$HOME/printer_data}/config; port=${MOONRAKER_PORT:-7125}
stop() { echo "$1 Nothing was changed."; exit 1; }
[ "$EUID" -ne 0 ] || stop "Run this without sudo."
[ -d "$k/klippy/extras" ] && [ -f "$c/printer.cfg" ] || stop "Klipper or printer.cfg was not found in $k and $c."
case "$(curl -s -m 5 "http://127.0.0.1:$port/printer/objects/query?print_stats=state" 2>/dev/null)" in *'"printing"'*|*'"paused"'*) stop "A print is running. Run this again when it has finished.";; esac
t=$(readlink -f "$c/printer.cfg")   # it may be a link
begin='# --- Ender 3 text menu: begin ---'; end='# --- Ender 3 text menu: end ---'
without() { sed "/^$begin\$/,/^$end\$/d" "$t"; }
if grep -qxF "$begin" "$t" && ! grep -qxF "$end" "$t"; then stop "printer.cfg has the line '$begin' but not the one that ends it. Remove that part by hand."; fi
if [ "$1" = remove ]; then
    cp "$t" "$c/printer-before-ender3-remove.cfg"; without > "$t.new"; chmod --reference="$t" "$t.new"; mv "$t.new" "$t"
    rm -f "$k/klippy/extras/ender3_menu.py"
    grep -qE '^\[blueprint_lcd\]' "$t" || rm -f "$k/klippy/extras/blueprint_lcd.py"
    echo "Removed. Backup: printer-before-ender3-remove.cfg. Restart with: sudo systemctl restart klipper"; exit
fi
! without | grep -qE '^\[blueprint_lcd\]' || stop "printer.cfg has [blueprint_lcd]: that is for the colour screen of the Ender 3 V2."
own=$(without | grep -cE '^\[display\]' || true); [ "$own" != 0 ] || own=$(cat "$c"/*.cfg 2>/dev/null | sed "/^$begin\$/,/^$end\$/d" | grep -cE '^\[display\]' || true)
[ -n "$1" ] || ! grep -qxF "$begin" "$t" || { [ "$own" != 0 ] || stop "Say which board: $0 422, or $0 melzi."; }
case "$1" in
    422) pins='cs_pin: PB12\nsclk_pin: PB13\nsid_pin: PB15\nencoder_pins: ^PB14, ^PB10\nclick_pin: ^!PB2';;
    melzi) pins='cs_pin: PA3\nsclk_pin: PA1\nsid_pin: PC1\nencoder_pins: ^PD2, ^PD3\nclick_pin: ^!PC0';;
    '') [ "$own" != 0 ] || stop "Which board? $0 422 (Creality 4.2.2 or 4.2.7) or $0 melzi (Creality 1.1.x). For another board, first add its [display] section to printer.cfg.";;
    *) stop "Unknown: $1. Use 422, melzi or remove.";;
esac
for f in ender3_menu blueprint_lcd; do
    ln -sfn "$dir/klippy/$f.py" "$k/klippy/extras/$f.py"
    [ ! -d "$k/.git/info" ] || grep -qx "klippy/extras/$f.py" "$k/.git/info/exclude" 2>/dev/null || echo "klippy/extras/$f.py" >> "$k/.git/info/exclude"
done
cp "$t" "$c/printer-before-ender3.cfg"
{ echo "$begin"
  if [ "$own" = 0 ]; then printf '[display]\nlcd_type: st7920\n%b\n' "$pins"; else echo "# The [display] section that was already there is used"; fi
  printf '[ender3_menu]\n# All of these may be left out\n#presets: PLA 210 60, PETG 235 75\n#load_temp: 200\n#load_mm: 450\n#level_bed: 60\n'
  echo "$end"; without; } > "$t.new"
chmod --reference="$t" "$t.new"; mv "$t.new" "$t"
echo "Done. Backup: printer-before-ender3.cfg. Nothing was restarted."
for s in virtual_sdcard pause_resume; do cat "$c"/*.cfg | grep -qE "^\[$s\]" || echo "Note: no [$s] in your .cfg files. Without it, printing from the screen is limited."; done
echo "Now: sudo systemctl restart klipper"
