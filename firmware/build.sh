#!/bin/bash
# Build the mainboard firmware from a Klipper checkout, without changing it:
#   ./build.sh BOARD [~/klipper]     -> firmware/blueprint-lcd-BOARD.bin
set -e
here=$(cd "$(dirname "$0")" && pwd); board=$1; src=${2:-$HOME/klipper}; conf=$here/boards/$board.config
if [ -z "$board" ] || [ ! -f "$conf" ]; then
    echo "Which board? $0 BOARD [~/klipper], where BOARD is one of:"
    for f in "$here"/boards/*.config; do printf '  %-10s %s\n' "$(basename "$f" .config)" "$(sed -n '1s/^# //p' "$f")"; done
    echo "Read the board's name on the mainboard itself. Firmware for the wrong board does not work and can be dangerous."; exit 1
fi
[ -d "$src/src/stm32" ] || { echo "No Klipper in $src"; exit 1; }
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
git clone -q --shared "$src" "$work/k"; cd "$work/k"
cp "$here/blueprint_lcd.c" src/stm32/
python3 - <<'P'
p='src/stm32/Kconfig';s=open(p).read().rstrip();i=s.rindex('endif')
open(p,'w').write(s[:i]+'''config BLUEPRINT_LCD
    bool "Creality Ender 3 screen relay on the LCD connector" if LOW_LEVEL_OPTIONS
    depends on ((MACH_STM32F103 || MACH_STM32F401) && STM32_SERIAL_USART1) || (MACH_STM32G0B1 && USBSERIAL)
    default n
choice
    prompt "Which printer the screen belongs to"
    depends on BLUEPRINT_LCD
    config BLUEPRINT_LCD_V2
        bool "Ender 3 V2, V2 Neo, 3 Max Neo (4.2.2, 4.2.7)" if MACH_STM32F103
    config BLUEPRINT_LCD_S1
        bool "Ender 3 S1" if !MACH_STM32G0B1
    config BLUEPRINT_LCD_V3SE
        bool "Ender 3 V3 SE" if !MACH_STM32G0B1
    config BLUEPRINT_LCD_SKR3
        bool "Ender 3 V2 screen on a BTT SKR Mini E3 V3.0" if MACH_STM32G0B1
endchoice

endif
''')
p='src/stm32/Makefile';s=open(p).read();a='src-$(CONFIG_WANT_HARD_PWM) += stm32/hard_pwm.c\n';assert a in s
open(p,'w').write(s.replace(a,a+'src-$(CONFIG_BLUEPRINT_LCD) += stm32/blueprint_lcd.c\n'))
P
cp "$conf" .config; make olddefconfig >/dev/null
# olddefconfig drops what it doesn't know: never build something else than was asked for
grep '^CONFIG' "$conf" | while read -r x; do grep -qx "$x" .config || { echo "This Klipper does not know $x. Nothing was built."; exit 1; }; done
make -j"$(nproc)"
cp out/klipper.bin "$here/blueprint-lcd-$board.bin"; ls -l "$here/blueprint-lcd-$board.bin"
