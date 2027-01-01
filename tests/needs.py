"""Every option with something missing: nothing may be sent, and the alert must say what to do first. Then the same options with
everything in place: no alert may be in the way.  python3 tests/needs.py [folder for pictures]"""
import asyncio, copy, os, re, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
import fake
from blueprint import app as A, dwin as d, screens as S; from blueprint.app import App, settings; from blueprint.page import Page, hits; from blueprint.panel import Panel; from blueprint.net import Closed
A.CALM = 0; SHOTS = sys.argv[1] if len(sys.argv) > 1 else None; bad = []; cut = []; seen = {}; shot = set()
FRAME, CAP = 'Phone_stand_frame.gcode', 'Phone_stand_cap_no_brim.gcode'
HOT = dict(extruder={'temperature': 200, 'target': 200, 'can_extrude': True}); HOMED = dict(toolhead={'homed_axes': 'xyz'})
PAUSED = dict(print_stats={'state': 'paused', 'filename': FRAME}, **HOT); DRY = dict(heater_bed={'temperature': 55, 'target': 55}, idle_timeout={'idle_timeout': 22200}); BUSY = dict(idle_timeout={'state': 'Printing'})
MOTION = r'G28|G1 |G0 |M84|PROBE|SCREW|BED_MESH|PURGE|TEST_SPEED|MOVER'
def cfg(**k):
    def f(x):
        for s, v in k.items(): x.cfg.setdefault(s.replace('__', ' '), {}).update(v)
    return f
MOVER = cfg(gcode_macro__mover={'gcode': 'G90\nG1 X10 F3000', 'description': 'x'}); SENSOR = cfg(filament_switch_sensor__runout={})
def sensor(f): SENSOR(f); f.st['filament_switch_sensor runout'] = {'enabled': True, 'filament_detected': False}
# name, settings of this printer, its state, page, buttons to press, what must not be sent, title of the alert, its first step
file = lambda a: S.File(a, FRAME); temp = lambda h: lambda a: S.SetTemp(a, h)
CASES = [
    ('move, not homed', None, {}, S.Move, 'X', MOTION, 'Not yet', 'Home now'),
    ('move Z, only X homed', None, dict(toolhead={'homed_axes': 'x'}), S.Move, 'Z', MOTION, 'Not yet', 'Home now'),
    ('home after a print', None, {'then': [dict(print_stats={'state': 'printing', 'filename': FRAME}), dict(print_stats={'state': 'complete'})]}, S.Move, 'h', MOTION, 'Bed clear?', 'Yes, home'),
    ('home while drying', None, DRY, S.Move, 'h', MOTION, 'Drying is on', 'Stop drying'),
    ('home while busy', None, BUSY, S.Move, 'h', MOTION, 'Printer is busy', None),
    ('move while busy', None, {**HOMED, **BUSY}, S.Move, 'X', MOTION, 'Printer is busy', None), ('motors off while busy', None, {**HOMED, **BUSY}, S.Move, 'm', MOTION, 'Printer is busy', None),
    ('motors off in a pause', None, PAUSED, S.Move, 'm', MOTION, 'Print is running', None),
    ('print while drying', None, DRY, file, 'p y', 'start', 'Drying is on', 'Stop drying'),
    ('print while busy', None, BUSY, file, 'p y', 'start', 'Printer is busy', None),
    ('print, file gone', None, {}, lambda a: S.File(a, 'gone.gcode'), 'p y', 'start', 'File is gone', None),
    ('print, no SD', lambda f: f.cfg.pop('virtual_sdcard'), {}, file, 'p y', 'start', 'Not set up', None),
    ('print, too hot', cfg(extruder={'max_temp': 205}), {}, file, 'p y', 'start', 'Too hot for it', 'Print anyway'),
    ('print, bed too hot', cfg(heater_bed={'max_temp': 55}), {}, file, 'p y', 'start', 'Too hot for it', 'Print anyway'),
    ('print, too tall', None, dict(toolhead={'axis_maximum': [237, 237, 200, 0]}), file, 'p y', 'start', 'Too tall for it', 'Print anyway'),
    ('print, no filament', sensor, {}, file, 'p y', 'start', 'No filament seen', 'Load'),
    ('print, no Moonraker', None, {'web': False}, file, 'p y', 'start', 'No answer', None),
    ('resume, motors off', None, PAUSED, None, 'r', 'resume|G28', 'Place is lost', 'Cancel it'),
    ('resume, cold', None, {**PAUSED, **HOMED, 'extruder': {'temperature': 60, 'target': 0, 'can_extrude': False}}, None, 'r', 'resume|G28', 'Nozzle is cold', 'Heat'),
    ('resume, still heating', None, {**PAUSED, **HOMED, 'extruder': {'temperature': 120, 'target': 210, 'can_extrude': False}}, None, 'r', 'resume|G28', 'Nozzle is cold', None),
    ('resume, no filament', sensor, {**PAUSED, **HOMED}, None, 'r', 'resume|G28', 'No filament seen', 'Load'),
    *[('%s while drying' % n, None, {**DRY, **HOT}, S.Filament, k, 'G1 |EXTRUD|extruder|PURGE', 'Drying is on', 'Stop drying') for n, k in (('load', 'l s'), ('unload', 'u'), ('cold pull', 'c'), ('purge', 'p y'.replace('p', 'g')))],
    ('push while drying', None, {**DRY, **HOT}, S.Push, 'p', 'G1 ', 'Drying is on', 'Stop drying'),
    ('push, cold', None, {}, S.Push, 'p', 'G1 ', 'Too cold', 'Heat'),
    ('load while busy', None, BUSY, S.Filament, 'l s', 'G1 |HEATER', 'Printer is busy', None),
    ('load, heat set too low', cfg(extruder={'min_extrude_temp': 210}), {}, S.Filament, 'l s', 'G1 |HEATER', 'Heat set too low', None),
    ('load, heat set too high', cfg(extruder={'max_temp': 190}), {}, S.Filament, 'l s', 'G1 |HEATER', 'Heat set too high', None),
    ('purge, heat does not fit', cfg(gcode_macro__purge_line={'gcode': '{% set TEMP = params.TEMP %}\n{% if TEMP < 210 or TEMP > 240 %}'}), {}, S.Filament, 'g y', 'PURGE', 'Heat does not fit', None),
    ('dry while busy', None, BUSY, S.Dry, 's', 'DRY', 'Printer is busy', None),
    ('dry in a pause', None, PAUSED, S.Dry, 's', 'DRY', 'Print is running', None),
    ('preheat while drying', None, DRY, S.Preheat, 'PLA', 'HEATER', 'Drying is on', 'Stop drying'),
    ('cool down in a pause', None, PAUSED, S.Preheat, 'o', 'HEATER', 'Print is running', None),
    ('nozzle while drying', None, DRY, temp('extruder'), 'y', 'HEATER', 'Drying is on', 'Stop drying'),
    ('bed while drying', None, DRY, temp('heater_bed'), 'y', 'HEATER', 'Drying is on', 'Stop drying'),
    ('bed off while drying', None, DRY, temp('heater_bed'), 'o', 'HEATER', 'Drying is on', 'Stop drying'),
    ('nozzle off in a pause', None, PAUSED, temp('extruder'), 'o', 'HEATER', 'Print is running', None),
    ('nozzle height, end of travel', None, dict(toolhead={'homed_axes': 'xyz', 'position': [0, 0, -3, 0]}), S.Nudge, 'c', 'OFFSET', "Can't go lower", None),
    *[('%s while %s' % (n, w), None, st, S.LevelMenu, k, MOTION, t, x) for n, k in (('screw check', 's y'), ('paper test', 'z y'), ('probe test', 'p y')) for w, st, t, x in (('drying', DRY, 'Drying is on', 'Stop drying'), ('busy', BUSY, 'Printer is busy', None), ('paused', PAUSED, 'Print is running', None))],
    ('new map while drying', None, DRY, S.Map, 'n y', MOTION, 'Drying is on', 'Stop drying'),
    ('paper test, save at once', None, dict(manual_probe={'is_active': True, 'z_position': 8.28}), None, 'y', 'ACCEPT|SAVE', 'Lower it first', None),
    ('macro while drying', None, DRY, S.Macros, 'm~test_speed y', MOTION, 'Drying is on', 'Stop drying'),
    ('macro in a pause', None, PAUSED, S.Macros, 'm~test_speed y', MOTION, 'Print is running', None),
    ('macro that moves, not homed', MOVER, {}, S.Macros, 'm~mover y', MOTION, 'Not yet', 'Home now'),
    ('update, changed by hand', None, {'versions': {'version': 'v1', 'remote_version': 'v2', 'commits_behind': [1], 'is_dirty': True}}, S.About, 'u y', 'update', 'Changed by hand', None),
    ('update while drying', None, {'versions': {'version': 'v1', 'remote_version': 'v2', 'commits_behind': [1]}, **DRY}, S.About, 'u y', 'update', 'Drying is on', 'Stop drying'),
    ('restart in a pause', None, PAUSED, S.Restart, 'k y', 'restart', 'Print is running', None),
    ('turn off in a pause', None, PAUSED, S.Restart, 'o y', 'shutdown', 'Print is running', None),
]
# The same with all in place: name, settings, state, page, buttons, what must be sent
GOOD = [
    ('home', None, {}, S.Move, 'h', 'G28'), ('motors off', None, HOMED, S.Move, 'm', 'M84'), ('print', None, {}, file, 'p y', 'start ' + FRAME),
    ('print, filament seen', cfg(filament_switch_sensor__runout={}), {}, file, 'p y', 'start ' + FRAME),
    ('resume', None, {**PAUSED, **HOMED}, None, 'r', 'pause_resume/resume'), ("resume, Mainsail heats again", cfg(gcode_macro__resume={'gcode': 'variable last_extruder_temp'}), {**PAUSED, **HOMED, 'extruder': {'temperature': 60, 'target': 0, 'can_extrude': False}}, None, 'r', 'pause_resume/resume'),
    ('push', None, HOT, S.Push, 'p', 'G1 E10 F300'), ('purge', None, {}, S.Filament, 'g y', 'PURGE_LINE TEMP=200'), ('dry', None, {}, S.Dry, 's', 'DRY_FILAMENT TEMP=55 HOURS=6'),
    ('preheat', None, {}, S.Preheat, 'PLA', 'SET_HEATER_TEMPERATURE HEATER=extruder TARGET=210'), ('cool down', None, HOT, S.Preheat, 'o', 'SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0'), ('cool down ends drying', None, DRY, S.Preheat, 'o', 'STOP_DRYING'),
    ('screw check', None, {}, S.LevelMenu, 's y', 'SCREW_TILT'), ('paper test', None, {}, S.LevelMenu, 'z y', 'PROBE_CALIBRATE'), ('probe test', None, {}, S.LevelMenu, 'p y', 'PROBE_ACCURACY SAMPLES=10'), ('new map', None, {}, S.Map, 'n y', 'BED_MESH_CALIBRATE'),
    ('macro', None, {}, S.Macros, 'm~test_speed y', 'test_speed'), ('macro that moves, homed', MOVER, HOMED, S.Macros, 'm~mover y', 'mover'), ('restart', None, {}, S.Restart, 'k y', 'gcode/restart'), ('unload', None, HOT, S.Filament, 'u', 'G1 E8 F180'),
]


def watch_text():
    old = Page.text
    def text(self, x, y, s, font=2, c=old.__defaults__[1], bg=None, align='left', w=0):
        n = len(str(s)) * d.FONTS[font][0]
        if not d.small and (w and n > w or not w and x + n > d.W): cut.append(str(s))
        old(self, x, y, s, font, c, bg, align, w)
    Page.text = text


async def main():
    port = 7700 + os.getpid() % 90; sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); f = fake.Fake(sock, port); await f.up(); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0)
    a = App(c, None, False, Panel()); asyncio.ensure_future(a.main()); watch_text(); clean = copy.deepcopy(f.st), copy.deepcopy(f.cfg)
    async def until(q, t=8):
        e = time.time() + t
        while not q():
            if time.time() > e: return False
            await asyncio.sleep(.01)
        return True
    async def fresh(change, st):
        """This printer, in this state, as after starting the program."""
        f.st.clear(); f.st.update(copy.deepcopy(clean[0])); f.cfg.clear(); f.cfg.update(copy.deepcopy(clean[1])); change and change(f); f.hold = {}; f.fail = {}
        for x in a.stack: x.leave()
        await asyncio.sleep(.02); a.stack = [S.Menu(a)]; a.was.clear(); a.part_on = a.foreign = False; a.still = None; a.hot = a.sent_at = a.busy = 0; a.z_want = None; a.versions = {}; a.jogged.clear(); a.lines_to = None; a.job_busy = None
        a.P.cfg = copy.deepcopy(f.cfg); a.P.s = {}; f.put(**copy.deepcopy(f.st)); await asyncio.sleep(.04)
        for s in [{k: v for k, v in st.items() if k not in ('then', 'web', 'versions')}] + st.get('then', []): f.put(**copy.deepcopy(s)); await asyncio.sleep(.03)
        a.versions = f.updates = st.get('versions', {'version': 'v1', 'remote_version': 'v1', 'commits_behind': []}); a.want_meta(FRAME); await until(lambda: FRAME in a.P.meta, 3)
    async def push(tid):
        tid = tid.replace('~', ' '); a.page(); ids = [t[0] for t in a.top.targets]
        if tid not in ids: return False
        a.top.sel = tid; a.press(); await asyncio.sleep(.06); return True
    def look(name):
        """The alert must fit: no text cut, none under the buttons."""
        cut.clear(); s, p = a.page(); t = [i for i in p.items if i.geo and i.geo[0] == 'text']
        if cut: bad.append((name, 'text cut', cut[:]))
        for i, x in enumerate(t):
            for y in t[i + 1:]:
                if hits(x.box, y.box): bad.append((name, 'text on text', x.geo[3], y.geo[3]))
        if p.errors if hasattr(p, 'errors') else None: bad.append((name, p.errors))
        if SHOTS and s.name() not in shot:
            from blueprint.page import Painter
            shot.add(s.name()); q = Panel(); q.show(Painter().update(p.copy(), s.name(), 10 ** 9)[0] + d.UPDATE); q.view().save('%s/%02d_%s.png' % (SHOTS, len(shot), re.sub(r'\W', '_', s.name())))
    await until(lambda: a.P.link == 'ready' and a.P.files)
    for name, change, st, page, keys, never, title, first in CASES:
        await fresh(change, st); page and a.go(page(a)); await asyncio.sleep(.05); n = len(f.log); real = a.web.post; got = None
        if st.get('web') is False:
            async def dead(*_, **k): raise Closed("URLError(ConnectionRefusedError(111, 'Connection refused'))")
            a.web.post = dead
        for k in keys.split():
            if not await push(k): break
            if a.top.name() == 'Confirm' + title: got = a.top; break
        await asyncio.sleep(.1); sent = [x for x in f.log[n:] if re.search(never, x, re.I)]; a.web.post = real
        if got is None and a.top.name() == 'Confirm' + title: got = a.top
        if got is None: bad.append((name, 'no alert, on page ' + a.top.name()))
        else:
            look(name); yes = got.yes if got.act else None
            if yes != first: bad.append((name, 'button %r, expected %r' % (yes, first)))
        if sent: bad.append((name, 'sent', sent))
        seen[name] = title
    print('%d options with something missing' % len(CASES), flush=True)
    for name, change, st, page, keys, must in GOOD:
        await fresh(change, st); page and a.go(page(a)); await asyncio.sleep(.05); n = len(f.log)
        for k in keys.split():
            if not await push(k): bad.append((name, 'no button ' + k, a.top.name())); break
        if not await until(lambda: must in f.log[n:], 2): bad.append((name, 'not sent: ' + must, a.top.name(), f.log[n:]))
    print('%d options with all in place' % len(GOOD), flush=True)
    # the first step of an alert works, and the option works afterwards
    await fresh(None, {}); a.go(S.Move(a)); await push('X'); await push('y'); await until(lambda: a.P.homed()); await asyncio.sleep(.1); await push('X'); a.turn(1); await asyncio.sleep(.2)
    if type(a.top) is not S.Move or not any(x.startswith('G1 X127.5') for x in f.log): bad.append(('home, then move', a.top.name(), f.log[-5:]))
    # the motors go off while an axis is being moved
    f.put(toolhead={'homed_axes': ''}); await asyncio.sleep(.05); n = len(f.log); a.turn(1); await asyncio.sleep(.2)
    if a.top.name() != 'ConfirmNot yet' or any(x.startswith('G1') for x in f.log[n:]): bad.append(('motors off while moving', a.top.name(), f.log[n:]))
    # everything changes between the question and the answer
    await fresh(None, HOMED); a.go(S.Restart(a)); await push('k'); a.P.s['print_stats']['state'] = 'paused'; n = len(f.log); await push('y')
    if f.log[n:] or a.top.name() != 'ConfirmPrint is running': bad.append(('restart, a print began meanwhile', a.top.name(), f.log[n:]))
    # an error in a pause never offers homing
    await fresh(None, {**PAUSED, **HOMED}); a.fail(Exception('Must home axis first: 0 0 0')); await asyncio.sleep(.05)
    if getattr(a.top, 'act', None) == a.home_all or 'ome now' in (getattr(a.top, 'yes', '') or ''): bad.append(('homing offered in a pause', a.top.name(), a.top.yes))
    # Klipper refuses the paper test itself, for example when this program was started in the middle of it
    await fresh(None, {}); a.was['mp'] = None; f.put(manual_probe={'is_active': True, 'z_position': 8.28}); f.z0 = 8.28; await asyncio.sleep(.1); await push('y'); await asyncio.sleep(.2)
    if a.top.name() == 'ConfirmSave this?': bad.append(('a failed paper test is offered for saving',))
    # the heater goes off while Load waits for it
    await fresh(None, {}); await asyncio.sleep(.05); a.go(S.Feed(a, 'unload')); await asyncio.sleep(.7); f.put(extruder={'target': 0}); await asyncio.sleep(.9)
    if a.top.name() != 'ConfirmHeating stopped': bad.append(('heater off while waiting', a.top.name()))
    # Unload in pieces this extruder takes
    await fresh(cfg(extruder={'max_extrude_only_distance': 30}), HOT); n = len(f.log); a.go(S.Feed(a, 'unload')); pg = a.top; await until(lambda: not pg.on, 5); e = [float(x.split()[1][1:]) for x in f.log[n:] if x.startswith('G1 E')]
    if min(e or [-99]) < -30 or sum(x for x in e if x < 0) != -450: bad.append(('unload in short steps', a.top.name(), e))
    # Tune never goes below what Klipper extrudes at
    await fresh(None, {**PAUSED, **HOMED}); t = S.Tune(a)
    if t.edit('nozzle').lo < 171: bad.append(('Tune lets the nozzle go to', t.edit('nozzle').lo))
    # a heater's limit is not a place the head can't reach
    await fresh(None, {}); a.fail(Exception('Requested temperature (300.0) out of range (0.0:250.0)')); await asyncio.sleep(.05)
    if a.top.name() == 'ConfirmOut of reach': bad.append(('heater limit told as out of reach',))
    # own work is never taken for someone else's
    async def g28(fk): fk.put(idle_timeout={'state': 'Printing'}); await asyncio.sleep(.2)
    await fresh(None, {}); f.hold['G28'] = g28; a.go(S.Move(a)); await push('h'); await until(lambda: a.P.homed(), 2); await asyncio.sleep(.1); await push('h'); await asyncio.sleep(.05)
    if a.top.name() == 'ConfirmPrinter is busy': bad.append(('own homing taken for other work',))
    # how long a pause may last
    if hasattr(a, 'resume_left'):
        await fresh(None, {**PAUSED, **HOMED, 'idle_timeout': {'state': 'Printing', 'idle_timeout': 600}}); f.put(idle_timeout={'state': 'Ready'}); await asyncio.sleep(.1); s = a.resume_left()
        if not s or not 595 < s <= 600: bad.append(('time left in a pause', s))
        else: look('Paused')
        t = [0]; old = a.touch; a.touch = lambda *k: (t.__setitem__(0, t[0] + 1), old(*k))[1]   # the countdown must not redraw more and more often
        for _ in range(40): a.page()
        await asyncio.sleep(5.3); a.touch = old
        if t[0] > 12: bad.append(('the countdown redraws itself', t[0]))
        f.put(toolhead={'homed_axes': ''}, idle_timeout={'state': 'Idle'}); await asyncio.sleep(.1); look('Paused, motors off'); SHOTS and shot.discard('Printpaused')
    else: bad.append(('no time left is shown in a pause',))
    # no way around the door: every command names its needs
    src = open(os.path.join(R, 'blueprint', 'screens.py'), encoding='utf-8').read()
    for m in re.finditer(r'\ba\.run\(', src):
        i = m.end(); k = 1
        while k: k += {'(': 1, ')': -1}.get(src[i], 0); i += 1
        if 'need=' not in src[m.end():i]: bad.append(('command without needs', src[m.start():i][:90]))
    for m in re.finditer(r'\bk\.call\(|web\.post\(', src): bad.append(('command past the door', src[m.start():m.start() + 80]))
    if a.panel.errors: bad.append(('panel', a.panel.errors[:3]))
    for b in bad: print('WRONG', *b)
    print('wrong:', len(bad) or 'none'); sys.stdout.flush(); os._exit(bool(bad))


async def run():
    try: await main()
    except BaseException:
        import traceback; traceback.print_exc(); [print('WRONG', *b) for b in bad]; sys.stdout.flush(); os._exit(1)
asyncio.run(run())
