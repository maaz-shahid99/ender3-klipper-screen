#!/bin/bash
# Installs the screen program on the computer that runs Klipper. Safe to run again.
# Klipper or its data somewhere else? KLIPPER=~/my-klipper PRINTER_DATA=~/printer_1_data MOONRAKER_PORT=7126 install/install.sh
# It never restarts Klipper by itself and refuses to run during a print.
set -e
dir=$(cd "$(dirname "$0")/.." && pwd); k=${KLIPPER:-$HOME/klipper}; data=${PRINTER_DATA:-$HOME/printer_data}; conf=$data/config; port=${MOONRAKER_PORT:-7125}; force=; [ "$1" = "--force" ] && force=1
stop() { echo "$1"; exit 1; }
[ "$EUID" -ne 0 ] || stop "Run this without sudo."
[ -d "$k/klippy/extras" ] && [ -f "$conf/printer.cfg" ] || stop "Klipper or printer.cfg was not found in $k and $conf. If yours are elsewhere: KLIPPER=~/my-klipper PRINTER_DATA=~/printer_1_data $0"
read -r state mcu <<<"$(python3 - $port 2>/dev/null <<'P' || true
import json, sys, urllib.request
r = json.load(urllib.request.urlopen('http://127.0.0.1:' + sys.argv[1] + '/printer/objects/query?print_stats&mcu', timeout=5))['result']['status']
print(r['print_stats']['state'], r.get('mcu', {}).get('mcu_constants', {}).get('MCU', '?'))
P
)"
[ -n "$state" ] || [ -n "$force" ] || stop "Can't reach the printer to check that nothing is printing. Start Klipper and try again, or add --force."
case "$state" in printing|paused) stop "A print is running. Run this again when it has finished.";; esac
if [ -n "$mcu" ] && [ "$mcu" != "?" ] && [ "$mcu" != "stm32f103xe" ] && [ "$mcu" != "stm32f401xc" ] && [ "$mcu" != "stm32g0b1xx" ] && [ -z "$force" ]; then
    stop "This printer's mainboard uses a $mcu. This works with Creality boards that have an STM32F103 (or GD32F303) or an STM32F401, and with the BTT SKR Mini E3 V3.0 (STM32G0B1). Nothing was changed."
fi
echo "1/6 Python and compiler"
command -v cc >/dev/null || sudo apt-get install -y -q --no-upgrade gcc libc6-dev >/dev/null
# Pillow goes into a folder of its own, so no system package is added or changed
py=/usr/bin/python3; env=$HOME/blueprint-env
if ! $py -c 'import PIL' 2>/dev/null; then
    [ -x "$env/bin/python" ] || $py -m venv "$env" || stop "Python's venv is missing: sudo apt-get install python3-venv, then run this again. Klipper was not changed."
    py=$env/bin/python; $py -c 'import PIL' 2>/dev/null || $py -m pip install -q --disable-pip-version-check pillow || stop "Pillow could not be downloaded. Klipper was not changed."
fi
echo "2/6 Drawing engine"; "$py" -c "import sys; sys.path.insert(0,'$dir'); from blueprint.part import _load; _load()"
echo "3/6 Klipper add-on"; ln -sfn "$dir/klippy/blueprint_lcd.py" "$k/klippy/extras/blueprint_lcd.py"
[ ! -d "$k/.git/info" ] || grep -qx 'klippy/extras/blueprint_lcd.py' "$k/.git/info/exclude" 2>/dev/null || echo 'klippy/extras/blueprint_lcd.py' >> "$k/.git/info/exclude"
if [ ! -f "$conf/blueprint.conf" ]; then
    cp "$dir/install/blueprint.conf" "$conf/blueprint.conf"
    [ "$data" = "$HOME/printer_data" ] || printf 'klipper: %s\n' "$data/comms/klippy.sock" >> "$conf/blueprint.conf"
    [ "$port" = 7125 ] || printf 'moonraker: http://127.0.0.1:%s\n' "$port" >> "$conf/blueprint.conf"
fi
if ! grep -q '^\[blueprint_lcd\]' "$conf/printer.cfg"; then
    cp "$conf/printer.cfg" "$conf/printer-before-blueprint.cfg"
    t=$(readlink -f "$conf/printer.cfg")   # it may be a link
    { printf '# Screen relay, added by Blueprint\n[blueprint_lcd]\n'; cat "$conf/printer-before-blueprint.cfg"; } > "$t.new"
    chmod --reference="$t" "$t.new"; mv "$t.new" "$t"; echo "     Backup: printer-before-blueprint.cfg"
fi
e() { printf '%s' "$1" | sed 's/[&|\\]/\\&/g'; }
echo "4/6 Service"; sed "s|@USER@|$USER|; s|@DIR@|$(e "$dir")|; s|@PY@|$(e "$py")|; s|@CONF@|$(e "$conf/blueprint.conf")|" "$dir/install/blueprint.service" | sudo tee /etc/systemd/system/blueprint.service >/dev/null
a=$data/moonraker.asvc; [ ! -f "$a" ] || grep -qx blueprint "$a" || { [ -z "$(tail -c1 "$a")" ] || echo >> "$a"; echo blueprint >> "$a"; }
sudo systemctl daemon-reload; sudo systemctl enable -q blueprint
echo "5/6 Updates"; m=$conf/moonraker.conf; url=
# Only this folder's own repository, and never the original project: that is a different program
[ ! -e "$dir/.git" ] || url=$(git -C "$dir" remote get-url origin 2>/dev/null || true)
case "${url,,}" in *iq860/klipper-blueprint*) url=;; esac
if [ -f "$m" ] && grep -A8 '^\[update_manager blueprint\]' "$m" | grep -qi '^origin.*iq860/klipper-blueprint'; then
    echo "     Note: moonraker.conf still updates the original Blueprint. Remove its [update_manager blueprint] section."
fi
if [ -n "$url" ] && [ -f "$m" ] && ! grep -q '^\[update_manager blueprint\]' "$m"; then
    cp "$m" "$conf/moonraker-before-blueprint.conf"
    printf '\n# Updates for the screen, added by Blueprint\n[update_manager blueprint]\ntype: git_repo\npath: %s\norigin: %s\nprimary_branch: main\nmanaged_services: blueprint klipper\n' "$dir" "$url" >> "$m"; echo "     Backup: moonraker-before-blueprint.conf"
fi
echo "6/6 Done. Nothing was restarted."; echo
echo "What your printer offers the screen:"; (cd "$dir" && "$py" -m blueprint -c "$conf/blueprint.conf" --check) || true; echo
if grep -qE '^[^#]*pin *[:=] *[!^~]*PB13' "$conf/printer.cfg"; then
    echo "Note: printer.cfg uses pin PB13, usually as [output_pin beeper]. On a V2, V2 Neo or S1 that is the screen's buzzer"
    echo "      and the relay needs it: put a # before each line of that section, or Klipper will not start with the new firmware."; echo
fi
if [ "$mcu" = "stm32g0b1xx" ]; then
    echo "SKR Mini E3 V3.0: the screen needs a rewired cable. Do NOT plug in its own cable. First read $dir/docs/SKR_MINI_E3_V3.md"
    if grep -qE '^\[(display|output_pin beeper)\]' "$conf/printer.cfg"; then
        echo "Note: printer.cfg still has a [display] or [output_pin beeper] section. Put a # before each of its lines, or Klipper"
        echo "      will not start with the new firmware. KlipperScreen does not use them."
    fi
    echo
fi
echo "Which screen do you have? Set it in $conf/blueprint.conf (now: $(sed -n 's/^screen *[:=] *//p' "$conf/blueprint.conf" | grep . || echo tjc)). README, step 2."
echo "Next: flash the mainboard (README, step 3). Do NOT flash the screen."
echo "Then: sudo systemctl restart moonraker klipper blueprint"
