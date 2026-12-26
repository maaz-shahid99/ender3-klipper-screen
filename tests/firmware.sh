#!/bin/bash
# Runs the mainboard relay on this computer against a pretend board, with memory and overflow checks on.
set -e
cd "$(dirname "$0")"; t=$(mktemp -d); sed '/^#include/d' ../firmware/blueprint_lcd.c > "$t/fw_body.c"
cc -O1 -g -w -fsanitize=address,undefined -I"$t" -o "$t/run" fw_harness.c; (cd "$t" && ./run); rm -rf "$t"
