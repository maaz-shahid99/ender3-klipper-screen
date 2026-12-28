set -e; cd "$(dirname "$0")"; B=$PWD
[ -d k ] || { git clone -q https://github.com/Klipper3d/klipper k; git -C k checkout -q f0892d82; }
[ -d venv ] || { python3 -m venv venv; venv/bin/pip install -q cffi greenlet jinja2 pyserial setuptools; }
cd k; git checkout -q src; cp ../simx.c src/simulator/
sed -i 's# simulator/gpio.c# simulator/simx.c#; s# simulator/serial.c##' src/simulator/Makefile
python3 - <<'P'
p='src/generic/serial_irq.c'; s=open(p).read(); a='static uint8_t receive_buf[RX_BUFFER_SIZE], receive_pos;'; assert a in s; open(p,'w').write(s.replace(a,'uint8_t receive_buf[RX_BUFFER_SIZE]; static uint8_t receive_pos;'))
p='src/simulator/timer.c'; s=open(p).read(); i=s.index('irq_poll(void)\n{\n'); s=s[:i]+'irq_poll(void)\n{\n    sim_poll();\n'+s[i+len('irq_poll(void)\n{\n'):]
s=s.replace('static uint32_t next_wake_time;','static uint32_t next_wake_time;\nvoid sim_poll(void);',1); s=s.replace('    return (uint32_t)(t * CONFIG_CLOCK_FREQ);','    static double t0; if (!t0) t0 = t; return (uint32_t)(uint64_t)((t - t0) * CONFIG_CLOCK_FREQ);'); open(p,'w').write(s)
P
printf 'CONFIG_LOW_LEVEL_OPTIONS=y\nCONFIG_MACH_SIMU=y\n' > .config; make olddefconfig >/dev/null; make -j6 2>&1 | grep -iE "error|warning: impl" || true; ls -la out/klipper.elf
