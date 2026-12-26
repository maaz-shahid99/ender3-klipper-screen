"""Plays the height map page on the real screen without moving or heating anything.
   sudo systemctl stop blueprint; python3 tests/demo_map.py; sudo systemctl start blueprint"""
import asyncio, os, sys, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, R)
from blueprint.app import App, settings
from blueprint import screens as S
a = App(settings(os.path.expanduser('~/printer_data/config/blueprint.conf')), None, readonly=True); P = a.P; real = P.merge; pos = [0, 0, 5, 0]


def merge(st): real(st); real({'motion_report': {'live_position': list(pos)}, 'toolhead': {'homed_axes': 'xyz'}, 'heater_bed': {'temperature': 60.0, 'target': 60}})


P.merge = merge


async def main():
    t = asyncio.ensure_future(a.main())
    while P.link != 'ready' or not a.relay: await asyncio.sleep(.1)
    await asyncio.sleep(1); c = P.cfg['bed_mesh']; lo, hi = c['mesh_min'], c['mesh_max']; b = P.cfg['bltouch']; a.go(S.Mapping(a)); await asyncio.sleep(1.5); ms = []
    for k in range(25):
        j, i = divmod(k, 5); i = i if j % 2 == 0 else 4 - i; pos[:2] = [lo[0] + (hi[0] - lo[0]) * i / 4 - b['x_offset'], lo[1] + (hi[1] - lo[1]) * j / 4 - b['y_offset']]
        t0, n = time.time(), a.sent; merge({}); a.touch(); await asyncio.sleep(.03)
        while (a.sent == n or a.waiting or not a.idle) and time.time() - t0 < 5: await asyncio.sleep(.01)
        ms.append((round((time.time() - t0) * 1000), a.sent - n)); await asyncio.sleep(max(0, .7 - (time.time() - t0)))
    print('ms and bytes for each point:', ms, flush=True); os._exit(0)
asyncio.run(main())
