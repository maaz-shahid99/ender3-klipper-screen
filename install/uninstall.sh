#!/bin/bash
# Removes Blueprint. Installed with KLIPPER= or PRINTER_DATA=? Give the same ones here.
# To take the relay off the mainboard too, flash your own Klipper firmware again.
k=${KLIPPER:-$HOME/klipper}; data=${PRINTER_DATA:-$HOME/printer_data}; port=${MOONRAKER_PORT:-7125}; c=$data/config
stop() { echo "$1 Nothing was changed."; exit 1; }
[ -f "$c/printer.cfg" ] && [ -d "$k/klippy/extras" ] || stop "Klipper or printer.cfg was not found in $k and $c. If yours are elsewhere: KLIPPER=~/my-klipper PRINTER_DATA=~/printer_1_data $0."
case "$(curl -s -m 5 "http://127.0.0.1:$port/printer/objects/query?print_stats=state" 2>/dev/null)" in *'"printing"'*|*'"paused"'*) stop "A print is running. Run this again when it has finished.";; esac
set -e
# Only our own lines: the section, its two options and the comment above it
cp "$c/printer.cfg" "$c/printer-before-uninstall.cfg"
sed -i --follow-symlinks -e '/^# Screen relay, added by Blueprint$/d' -e '/^\[blueprint_lcd\]/,/^\[/{/^\[blueprint_lcd\]/d;/^rate_\(idle\|printing\) *[:=]/d}' "$c/printer.cfg"
if [ -f "$c/moonraker.conf" ] && grep -q '^\[update_manager blueprint\]' "$c/moonraker.conf"; then
    cp "$c/moonraker.conf" "$c/moonraker-before-uninstall.conf"
    sed -i --follow-symlinks -e '/^# Updates for the screen, added by Blueprint$/d' -e '/^\[update_manager blueprint\]/,/^\[/{/^\[update_manager blueprint\]/d;/^\(type\|path\|origin\|primary_branch\|managed_services\) *[:=]/d}' "$c/moonraker.conf"
fi
[ ! -f "$data/moonraker.asvc" ] || sed -i --follow-symlinks '/^blueprint$/d' "$data/moonraker.asvc"
sudo systemctl disable -q --now blueprint 2>/dev/null || true; sudo rm -f /etc/systemd/system/blueprint.service; sudo systemctl daemon-reload
rm -f "$k/klippy/extras/blueprint_lcd.py"; rm -rf "$HOME/blueprint-env"
echo "Removed. Backups: printer-before-uninstall.cfg and, if it was changed, moonraker-before-uninstall.conf"
echo "Restart with: sudo systemctl restart moonraker klipper"
