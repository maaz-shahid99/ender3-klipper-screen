#!/bin/bash
# Rebuild the mainboard firmware from a Klipper checkout, without changing it:
#   ./build.sh ~/klipper     -> firmware/blueprint-lcd-v1.bin
set -e
here=$(cd "$(dirname "$0")" && pwd); src=${1:-$HOME/klipper}; work=$(mktemp -d)
git clone -q --shared "$src" "$work/k"; cd "$work/k"
cp "$here/blueprint_lcd.c" src/stm32/
python3 - <<'P'
p='src/stm32/Kconfig';s=open(p).read().rstrip();i=s.rindex('endif')
open(p,'w').write(s[:i]+'''config BLUEPRINT_LCD
    bool "Ender 3 V2 screen relay on the LCD connector (USART3)" if LOW_LEVEL_OPTIONS
    depends on MACH_STM32F103 && !STM32_SERIAL_USART3
    default n

endif
''')
p='src/stm32/Makefile';s=open(p).read();a='src-$(CONFIG_WANT_HARD_PWM) += stm32/hard_pwm.c\n';assert a in s
open(p,'w').write(s.replace(a,a+'src-$(CONFIG_BLUEPRINT_LCD) += stm32/blueprint_lcd.c\n'))
P
cp "$here/klipper.config" .config; make olddefconfig >/dev/null; make -j"$(nproc)"
cp out/klipper.bin "$here/blueprint-lcd-v1.bin"; rm -rf "$work"; ls -l "$here/blueprint-lcd-v1.bin"
