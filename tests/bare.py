"""Printers that are not the author's: no probe, no height map, no screws, no macros. Random knob use must never break a page,
and the program must never offer or send something this printer doesn't have."""
import asyncio, logging, os, random, sys
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
import fake
from blueprint.app import App, settings
import blueprint.app; blueprint.app.CALM = 0   # this test presses at once
from blueprint.panel import Panel
from blueprint import dwin, screens as S
errs = []


class H(logging.Handler):
    def emit(self, r):
        if r.exc_info: errs.append(repr(r.exc_info[1]) + ' in ' + r.getMessage())


def three_screws(c): c['screws_tilt_adjust'] = {'screw1': [30, 30], 'screw2': [200, 30], 'screw3': [115, 200]}
def eight_screws(c): c['screws_tilt_adjust'] = {'screw%d' % (i + 1): list(q) for i, q in enumerate([(20, 20), (150, 20), (280, 20), (280, 150), (280, 280), (150, 280), (20, 280), (20, 150)])}
def mesh(**k):
    def f(c): c['bed_mesh'] = k
    return f
def hot_end(c): c['extruder'].update(max_temp=310, max_extrude_only_distance=30); c['heater_bed']['max_temp'] = 90
def other_macros(c): c['gcode_macro dry_filament'] = {'gcode': 'M140 S50'}; c['gcode_macro purge_line'] = {'gcode': 'G1 X10 E5'}; c['idle_timeout']['timeout'] = 600
OTHERS = {'3x3 map, three screws': [mesh(probe_count=[3, 3], mesh_min=[10, 10], mesh_max=[200, 200]), three_screws], '11x9 map, eight screws': [mesh(probe_count='11, 9', mesh_min='10, 10', mesh_max='280, 280'), eight_screws], 'round bed': [mesh(mesh_radius=100, round_probe_count=7)], 'map with one number': [mesh(probe_count=7, mesh_min=[10, 10], mesh_max=[200, 200])],
          'hotter nozzle, cooler bed': [hot_end], "someone else's macros": [other_macros], 'no bed heater, no fan': [lambda c: [c.pop(k) for k in ('heater_bed', 'fan')]], 'no pause, no SD': [lambda c: [c.pop(k) for k in ('pause_resume', 'virtual_sdcard')]]}
KINDS = {'bare': ('bltouch', 'bed_mesh', 'screws_tilt_adjust', 'firmware_retraction', 'macros'), 'probe only': ('screws_tilt_adjust', 'firmware_retraction', 'macros', 'bltouch>probe'), 'no probe, with macros': ('bltouch', 'bed_mesh', 'screws_tilt_adjust')}


async def one(kind, drop, port, change=()):
    f = fake.Fake('/tmp/bare%d.sock' % port, port); os.path.exists(f.sock) and os.remove(f.sock)
    if 'bltouch>probe' in drop: f.cfg['probe'] = f.cfg.pop('bltouch')
    for d in drop:
        if d == 'macros': f.cfg = {k: v for k, v in f.cfg.items() if not k.startswith('gcode_macro')}
        else: f.cfg.pop(d, None); f.st.pop(d, None)
    if 'bltouch' in drop: f.st.pop('manual_probe', None)
    for g in change: g(f.cfg)
    if 'other_macros' in [g.__name__ for g in change]: f.st['idle_timeout']['idle_timeout'] = 86400; f.st['heater_bed']['target'] = 60   # a long timeout is not drying
    if kind.startswith('11x9'): f.st['toolhead'].update(axis_maximum=[300, 300, 300, 0]); f.st['bed_mesh'].update(probed_matrix=[[.01] * 11] * 9, mesh_matrix=[[.01] * 31] * 25)
    await f.up(); c = settings(None); c.update(klipper=f.sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0); p = Panel(); a = App(c, None, False, p); t = asyncio.ensure_future(a.main())
    while a.P.link != 'ready': await asyncio.sleep(.05)
    seen = set(); random.seed(port); await asyncio.sleep(.5)
    for i in range(1500):
        if i % 400 == 200: f.begin('Sensor_snug_rings.gcode', 3000, .5)
        if i % 400 == 390: f.put(print_stats={'state': 'standby'})
        r = random.random(); a.knob(random.choice((-3, -1, 1, 1, 2)), 0, False) if r < .55 else a.knob(0, 1, False) if r < .93 else a.hold(); await asyncio.sleep(.008); seen.add(a.top.name())
    sent = {x.split()[0].upper() for x in f.log if x.split()}; bad = set()
    if 'bltouch' in drop: bad |= sent & {'PROBE_ACCURACY', 'PROBE_CALIBRATE', 'BED_MESH_CALIBRATE', 'SCREWS_TILT_CALCULATE', 'Z_OFFSET_APPLY_PROBE'}
    if 'macros' in drop: bad |= sent & {'DRY_FILAMENT', 'STOP_DRYING', 'PURGE_LINE', 'UNLOAD_FILAMENT', 'SCREW_TILT'}
    if 'firmware_retraction' in drop: bad |= sent & {'SET_RETRACTION'}
    if any(g.__name__ == 'other_macros' for g in change): assert a.P.drying() is None, 'a long timeout was taken for drying'; bad |= sent & {'DRY_FILAMENT TEMP'}
    if kind.startswith('no bed heater'): bad |= {x for x in f.log if 'heater_bed' in x or x.startswith(('M190', 'M106'))}
    if kind.startswith('hotter'): bad |= {x for x in f.log if 'HEATER=heater_bed' in x and float(x.split('TARGET=')[1]) > 85} | {x for x in f.log if x.startswith('G1 E') and abs(float(x.split()[1][1:])) > 50}
    for pg in (S.Setup, S.LevelMenu, S.Level, S.Mapping, S.Probing, S.Tune, S.Preheat):   # every page that depends on the set-up, drawn once
        s = pg(a); q = __import__('blueprint.page', fromlist=['Page']).Page(); s.draw(q); assert all(i.box[2] < dwin.W and i.box[3] < dwin.H for i in q.items)
        if pg is S.Mapping:
            cols, rows, pts = s.points(); off = a.P.probe('x_offset', 0) or 0, a.P.probe('y_offset', 0) or 0; f.st['toolhead']['homed_axes'] = 'xyz'; a.P.s['toolhead']['homed_axes'] = 'xyz'; a.P.s.setdefault('heater_bed', {})['target'] = 0
            for _, _, x, y in pts: a.P.s['motion_report'] = {'live_position': [x - off[0], y - off[1], 5, 0]}; s.draw(__import__('blueprint.page', fromlist=['Page']).Page())
            assert len(s.seen) == len(pts), (kind, len(s.seen), len(pts)); pn = len(pts)
    kind += ' (%d points, %d of %d set up)' % (pn, sum(s == 'ok' for _, s, _ in a.P.setup()), len(a.P.setup()))
    print('%-55s %d pages, not possible here but sent: %s, panel errors: %s' % (kind, len(seen), sorted(bad) or 'none', p.errors[:2] or 'none')); t.cancel(); return bool(bad or p.errors)


async def main():
    logging.basicConfig(level=logging.CRITICAL); logging.getLogger('blueprint').addHandler(H()); logging.getLogger('blueprint').setLevel(logging.INFO); logging.getLogger('blueprint').propagate = False
    n = 0
    for i, (k, d) in enumerate(KINDS.items()): n += await one(k, d, 8101 + i)
    for i, (k, g) in enumerate(OTHERS.items()): n += await one(k, (), 8121 + i, g)
    for e in sorted(set(errs)): print('EXCEPTION', e)
    print('OK' if not n and not errs else 'FAILED'); os._exit(bool(n or errs))
asyncio.run(main())
