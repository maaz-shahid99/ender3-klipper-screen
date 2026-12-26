"""Replays a print on the real screen without printing: heaters and motors are never touched.
   sudo systemctl stop blueprint; python3 tests/demo.py FILE.gcode 120; sudo systemctl start blueprint"""
import asyncio, logging, os, sys, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, R)
from blueprint.app import App, settings
logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
name, secs = sys.argv[1], float(sys.argv[2]); G = os.path.expanduser('~/printer_data/gcodes/'); size = os.path.getsize(G + name)
a = App(settings(os.path.expanduser('~/printer_data/config/blueprint.conf')), None, readonly=True); P = a.P; real = P.merge; t0 = [None]; stop = [False]


def merge(st):
    real(st)
    if stop[0]: return
    m = P.meta.get(name) or {}; s, e = m.get('gcode_start_byte') or 0, m.get('gcode_end_byte') or size; f = 0.001 if t0[0] is None else min(1, .001 + (time.time() - t0[0]) / secs)
    real({'print_stats': {'state': 'printing', 'filename': name, 'print_duration': 60 + f * (m.get('estimated_time') or 3600), 'filament_used': 100}, 'virtual_sdcard': {'file_position': int(s + (e - s) * f), 'file_size': size, 'file_path': G + name},
          'extruder': {'temperature': 210.2, 'target': 210}, 'heater_bed': {'temperature': 60.1, 'target': 60}})


P.merge = merge


async def main():
    t = asyncio.ensure_future(a.main()); start = time.time()
    while a.part.state != 'ready': await asyncio.sleep(.1)
    print('part ready after %.1f s' % (time.time() - start), flush=True); t0[0] = time.time(); n = a.sent; lay = a.part.layer
    while time.time() - t0[0] < secs + 5:
        merge({}); a.touch(); await asyncio.sleep(.5)
        if int(time.time() - t0[0]) % 10 == 0: print('%d s, layer %d of %d, %.1f mm, %d bytes so far' % (time.time() - t0[0], a.part.layer, a.part.layers, a.part.z, a.sent - n), flush=True); await asyncio.sleep(.6)
    print('done', flush=True); t.cancel()
    os._exit(0)
asyncio.run(main())
