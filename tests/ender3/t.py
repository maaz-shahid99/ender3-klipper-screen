import sys, random, time, traceback
from kit import *
name = sys.argv[1]; T0 = time.time()
def ok(c, what, r=None): print(('ok   ' if c else 'FAIL ') + what + ('' if c or r is None else '   %r' % (r,)), flush=True)
def walk(r, part):
    seen = []
    def page(path):
        r.spy(); rows = []; last = None; same = 0
        while same < 2:
            c = r.cur(); x = r.rows(); rows.append(c) if c not in rows else 0; same = same + 1 if x == last else 0; last = x; r.turn(1)
        seen.append((path, rows)); print('PAGE %-34s %s' % (' / '.join(path) or 'main', ' | '.join(str(q) for q in rows)), flush=True); return rows
    if part == 0: r.open(); page(())
    for p in [q for i, q in enumerate((('Tune',), ('Tune', 'Height'), ('Tune', 'More'), ('Print',), ('Print', 'Box one'), ('Filament',), ('Filament', 'Push or pull'), ('Preheat',), ('Move',), ('Level',), ('Level', 'Height map'), ('Level', 'Corners'), ('Macros',), ('System',), ('System', 'Computer'))) if i % 3 == part]:
        r.close(); r.open()
        if p[0] == 'Tune': continue
        r.go(*p); page(p)
def s_pages(r):
    print(r.rows()); walk(r, int(sys.argv[2])); r.close(); print(r.rows())
    r.open().go('System', 'Emergency stop'); print(r.rows()); ok(r.cur().startswith('No'), 'question starts on No'); r.press(); time.sleep(.8); ok(r.call('info')['state'] == 'ready', 'No does nothing')
def s_cancel(r):
    r.open().go('Move', 'Home all'); time.sleep(.6); print(r.rows()); ok(r.sees('Homing'), 'homing page'); r.go('Cancel'); r.wait(lambda: not r.spy()['working'], 40); ok(r.call('info')['state'] == 'ready', 'cancel homing'); print(r.rows())
def s_cancel2(r):
    r.close().open().go('Preheat', 'PLA'); time.sleep(.5); ok(r.st('extruder', 'target') == 210, 'preheat'); r.to('Cool').press(); time.sleep(.5); ok(r.st('extruder', 'target') == 0, 'cool down')
    r.close().open().go('Macros', 'Long wait', 'Yes'); time.sleep(1); t = time.time(); r.go('Cancel'); r.wait(lambda: not r.spy()['working'], 15); ok(time.time() - t < 6, 'cancel a macro', time.time() - t); print(r.rows())
    time.sleep(1); r.go('Bad one', 'Yes'); time.sleep(1); print(r.rows()); ok(r.sees('home') or r.sees('Must') or r.sees('range'), 'error is shown', r.rows())
    r.close(); r.post('gcode/script', script='G4 P9000\nM400'); time.sleep(.5); ok(r.sees('Working'), 'busy from outside', r.rows()); r.open(); ok(r.sees('Cancel action'), 'cancel offered', r.rows()); r.go('Move', 'Home all'); time.sleep(.3); print(r.rows()); ok(r.sees('busy'), 'refuses while busy', r.rows())
def s_print(r):
    r.g('G28'); r.open().go('Print', 'bad;name', 'Print it'); time.sleep(.5); ok(r.sees('Rename'), 'odd name refused', r.rows()); r.close().open()
    r.go('Print', 'Box one'); time.sleep(.6); r.turn(); r.turn(); ok(r.sees('Time 1h02m'), 'slicer time', r.rows()); r.go('Print it'); r.wait(lambda: r.st('print_stats', 'state') == 'printing', 5); time.sleep(1); a = r.rows(); print(a); time.sleep(4); print(r.rows()); ok('left' in a[2], 'time left', a)
    r.open().go('Tune', 'Speed'); r.turn(); r.turn(); r.turn(); time.sleep(1.3); ok(abs(r.st('gcode_move', 'speed_factor') - 1.03) < .001, 'speed follows live', r.st('gcode_move', 'speed_factor')); r.hold(); time.sleep(1); ok(abs(r.st('gcode_move', 'speed_factor') - 1) < .001, 'hold undoes', r.st('gcode_move', 'speed_factor'))
    r.go('Height', 'Closer'); r.press(); ok(r.sees('-0.020'), 'both presses count at once', r.rows()); r.wait(lambda: not r.spy()['working'], 20); ok(abs(r.st('gcode_move', 'homing_origin')[2] + .02) < 1e-6, 'closer twice', r.st('gcode_move', 'homing_origin')); r.go('Step', 'Farther'); r.wait(lambda: not r.spy()['working'], 20); ok(abs(r.st('gcode_move', 'homing_origin')[2] - .005) < 1e-6, '0.025 step', r.st('gcode_move', 'homing_origin'))
    r.hold(); time.sleep(.7); r.go('Nozzle'); r.turn(); r.turn(); r.press(); r.wait(lambda: not r.spy()['working'], 20); ok(r.st('extruder', 'target') == 152, 'nozzle target', r.st('extruder', 'target')); r.g('M104 S0')
def s_print2(r):
    r.g('G28'); r.g('SDCARD_PRINT_FILE FILENAME="Box one.gcode"'); time.sleep(3)
    r.close().open().go('Pause'); r.press(); r.press(); r.wait(lambda: r.st('print_stats', 'state') == 'paused', 10); time.sleep(1); ok(r.st('print_stats', 'state') == 'paused', 'paused, extra presses ignored'); print(r.rows())
    ok(r.cur().startswith('Resume'), 'says Resume', r.rows()); r.press(); r.wait(lambda: r.st('print_stats', 'state') == 'printing', 10); ok(True, 'resumed')
    r.close().open().go('Cancel print'); print(r.rows()); r.g('M140 S50'); r.go('Yes'); r.wait(lambda: r.st('print_stats', 'state') == 'cancelled', 15); time.sleep(1); ok(r.st('heater_bed', 'target') == 0, 'cancel turns heaters off'); print(r.rows()); r.open(); r.to('Print again'); ok(True, 'print again offered')
def s_tune(r):
    r.g('G28'); r.g('SDCARD_PRINT_FILE FILENAME="Box one.gcode"'); time.sleep(2)
    for p in ((), ('Tune',), ('Tune', 'More'), ('Tune', 'Height')):
        r.close().open().go(*p); seen = []; same = 0; last = None
        while same < 2: c = r.cur(); x = r.rows(); seen += [c] if c not in seen else []; same = same + 1 if x == last else 0; last = x; r.turn(1)
        print('PAGE', p, seen)
def s_busyprint(r):
    r.g('G28'); r.g('SDCARD_PRINT_FILE FILENAME="Box one.gcode"'); s_monkey(r)
def s_filament(r):
    r.open().go('Filament', 'Push or pull', 'Push'); ok(r.sees('Too cold'), 'cold push refused', r.rows()); r.close().open()
    r.go('Filament', 'Load', 'Start'); time.sleep(1); print(r.rows()); ok(r.sees('Heating'), 'heating'); r.wait(lambda: r.sees('Loading'), 40); r.wait(lambda: r.sees('Done, 100'), 60); ok(True, 'loaded 100'); r.go('Close'); time.sleep(.5); ok(r.st('extruder', 'target') == 0, 'heater back off')
    r.g('M104 S200'); time.sleep(1); r.go('Unload', 'Start'); r.wait(lambda: r.sees('Unloading'), 40); r.hold(); time.sleep(3); ok(not r.spy()['feeding'], 'hold stops it'); ok(r.st('extruder', 'target') == 200, 'keeps own target'); e = r.st('toolhead', 'position')[3]; time.sleep(2); ok(e == r.st('toolhead', 'position')[3], 'no more movement')
    r.close().open().go('Filament', 'Push or pull', 'Length'); r.turn(); r.press(); time.sleep(.3); ok(r.sees('Length 15'), 'length', r.rows()); r.go('Push'); time.sleep(1); d = r.st('toolhead', 'position')[3] - e; ok(abs(d - 15) < .01, 'pushed 15', d)
def s_level(r):
    r.open().go('Move', 'X'); ok(r.sees('Home first'), 'asks to home', r.rows()); r.go('Yes'); r.wait(lambda: not r.spy()['working'], 60); time.sleep(.8); ok(r.st('toolhead', 'homed_axes') == 'xyz', 'homed')
    x = r.st('gcode_move', 'gcode_position')[0]; r.go('X'); r.turn(); time.sleep(1.5); r.press(); x2 = r.st('gcode_move', 'gcode_position')[0]; ok(abs(x2 - x - 10) < .01, 'jog 10', (x, x2)); r.close().open()
    r.go('Level', 'Screw check', 'Start'); r.wait(lambda: not r.spy()['working'], 90); time.sleep(.8); a = r.rows(); print(a); ok('FL base' in a[1], 'screw result', a); r.close().open()
def s_level2(r):
    r.open(); r.go('Level', 'Probe test', 'Start'); r.wait(lambda: not r.spy()['working'], 90); time.sleep(.8); print(r.rows()); ok(r.sees('Range'), 'probe result', r.rows()); r.close()
def s_map(r):
    r.g('G28'); r.open().go('Level', 'New height', 'Start'); r.wait(lambda: not r.spy()['working'], 170); time.sleep(1); print(r.rows()); ok(r.sees('Save?'), 'asks to save', r.rows()); r.go('Not now'); print(r.rows()); ok(r.sees('Range'), 'map shown', r.rows()); r.close().open(); r.to('Save settings')
    r.go('Save settings', 'Yes'); time.sleep(3); r.c.close(); r.connect(); ok('default' in r.st('bed_mesh', 'profiles'), 'stored after restart'); print(r.rows())
def s_paper(r):
    r.open().go('Level', 'Nozzle height', 'Yes'); r.wait(lambda: r.st('manual_probe', 'is_active'), 90); time.sleep(1.2); print(r.rows()); z = r.st('manual_probe', 'z_position'); r.go('Lower'); time.sleep(1); z2 = r.st('manual_probe', 'z_position'); ok(abs(z - z2 - .05) < .004, 'lower .05', (z, z2))
    r.hold(); time.sleep(.8); r.close().open(); r.go('Paper test'); ok(r.sees('Height'), 'back to the test', r.rows()); r.go('Step', 'Step'); r.go('Lower'); time.sleep(2); r.go('Paper grips'); time.sleep(1.5); print(r.rows()); ok(not r.st('manual_probe', 'is_active') and r.sees('Save?'), 'accept, asks to save', r.rows())
def s_mapstop(r):
    r.open().go('Level', 'New height', 'Start'); time.sleep(1); ok(r.st('heater_bed', 'target') == 60, 'bed warms'); r.go('Cancel'); r.wait(lambda: not r.spy()['working'], 20); time.sleep(.5); ok(r.st('heater_bed', 'target') == 0, 'cancel puts the bed back'); ok(r.call('info')['state'] == 'ready', 'still ready'); print(r.rows())
    r.close(); time.sleep(.8); r.open().go('System', 'Emergency stop', 'Yes'); time.sleep(1); ok(r.call('info')['state'] == 'shutdown', 'emergency stop')
def s_paper0(r): s_paper(r)
def s_corners0(r):
    r.open().go('Level', 'Corners', 'Front left'); r.wait(lambda: not r.spy()['working'], 90); time.sleep(1); p = r.st('toolhead', 'position'); ok(abs(p[2]) < .01 and p[0] == 30, 'corner', p); r.go('Front right'); r.wait(lambda: not r.spy()['working'], 30); r.g('M400'); p = r.state(); ok(abs(p[0] - 205) < 1, 'real position', p)
def s_monkey(r):
    random.seed(int(sys.argv[2])); e = time.time() + 55; name == 'monkey' and r.g('G28'); n = 0
    while time.time() < e:
        x = random.random(); n += 1
        if r.sees('Emergency') and r.cur().startswith('Emerg'): r.turn(-1); continue
        if x < .55: [r.turn(random.choice((1, 1, -1))) for _ in range(random.randint(1, 5))]
        elif x < .92:
            if r.cur() and r.cur().startswith(('Yes, stop', 'Yes, save', 'Yes, rest')): r.hold(); continue
            r.press()
        else: r.hold()
    ok(r.call('info')['state'] == 'ready', '%d random actions' % n); print(r.rows())
r = Rig('_'.join(sys.argv[1:]), noprobe if name.endswith('0') else lambda t: t.replace('load_mm: 100', 'load_mm: 100\nlevel_bed: 26') if name == 'map' else t)
try: globals()['s_' + (name if 's_' + name in globals() else name.rstrip('0'))](r)
except AssertionError as e: ok(False, str(e))
except Exception: traceback.print_exc(); ok(False, 'crash')
b = r.bad(); ok(not b, 'log clean', b[:6]); print('%s %.0f s' % (name, time.time() - T0))
