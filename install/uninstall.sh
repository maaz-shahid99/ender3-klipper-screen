#!/bin/bash
# Removes Blueprint. Installed with KLIPPER= or PRINTER_DATA=? Give the same ones here.
# To take the relay off the mainboard too, flash your own Klipper firmware again.
sudo systemctl disable -q --now blueprint 2>/dev/null; sudo rm -f /etc/systemd/system/blueprint.service; sudo systemctl daemon-reload
k=${KLIPPER:-$HOME/klipper}; data=${PRINTER_DATA:-$HOME/printer_data}
rm -f "$k/klippy/extras/blueprint_lcd.py"; rm -rf "$HOME/blueprint-env"
c=$data/config; sed -i '/^# Screen relay, added by Blueprint$/d; /^\[blueprint_lcd\]$/d' "$c/printer.cfg"
[ ! -f "$c/moonraker.conf" ] || sed -i '/^# Updates for the screen, added by Blueprint$/d; /^\[update_manager blueprint\]$/,/^managed_services: blueprint klipper$/d' "$c/moonraker.conf"
[ ! -f "$data/moonraker.asvc" ] || sed -i '/^blueprint$/d' "$data/moonraker.asvc"
echo "Removed. Restart with: sudo systemctl restart moonraker klipper"
