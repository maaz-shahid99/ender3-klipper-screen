#!/bin/bash
# Runs the mainboard relay on this computer against a pretend board, with memory and overflow checks on.
set -e
cd "$(dirname "$0")"; t=$(mktemp -d); sed '/^#include/d' ../firmware/blueprint_lcd.c > "$t/fw_body.c"
for b in V2 S1 V3SE SKR3; do g0=; [ $b != SKR3 ] || g0=-DCONFIG_MACH_STM32G0=1; echo "== $b"; cc -O1 -g -w -fsanitize=address,undefined -DCONFIG_BLUEPRINT_LCD_$b=1 $g0 -I"$t" -o "$t/run" fw_harness.c; (cd "$t" && ./run); done; rm -rf "$t"
