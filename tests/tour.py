"""Walks through every screen with the knob only, on the virtual screen."""
import asyncio, os, sys, time, logging
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from fake import *; from PIL import Image, ImageChops
from blueprint.app import App, settings; import blueprint.app; blueprint.app.CALM = 0; from blueprint.panel import Panel; from blueprint.page import Painter; from blueprint import dwin as d, screens as S
SHOT = '/tmp/shots'; os.makedirs(SHOT, exist_ok=True); [os.remove(os.path.join(SHOT, f)) for f in os.listdir(SHOT)]
logging.basicConfig(level=logging.WARNING); names = []; sizes = []; bad = []


class T:
    async def up(self):
        self.f = Fake('/tmp/fk.sock', 7999); os.path.exists('/tmp/fk.sock') and os.remove('/tmp/fk.sock'); await self.f.up(); c = settings(None); c.update(klipper='/tmp/fk.sock', moonraker='http://127.0.0.1:7999', sleep_idle=0, sleep_print=0, sleep_dry=0); self.panel = Panel(); self.a = App(c, None, False, self.panel); self.t = asyncio.ensure_future(self.a.main()); await self.wait(lambda: self.a.P.link == 'ready'); self.a.address = '192.168.1.50'; await self.settle()
    async def wait(self, f, t=20):
        e = time.time() + t
        while not f():
            if time.time() > e: raise AssertionError('timeout')
            await asyncio.sleep(.02)
    async def settle(self, t=.12):
        a = self.a; a.touch(); await asyncio.sleep(t)
        for _ in range(300):
            if not a.dirty.is_set():
                await asyncio.sleep(.04)
                if not a.dirty.is_set(): break
            await asyncio.sleep(.02)
        n = len(bad); self.check()
        if len(bad) > n: del bad[n:]; await asyncio.sleep(.5); self.check()   # a picture may have arrived in between
    def check(self):
        """The screen after many small updates must equal a fresh full drawing."""
        (n, p) = self.a.last; s = __import__('types').SimpleNamespace(name=lambda: n); q = Panel(); out, more = Painter().update(p.copy(), n, 10 ** 9); q.show(out + d.UPDATE); b = ImageChops.difference(q.shown, self.panel.shown).getbbox()
        if b: bad.append((s.name(), b)); q.shown.save(SHOT + '/BAD_%s_want.png' % s.name().replace('?', '')); self.panel.shown.save(SHOT + '/BAD_%s_got.png' % s.name().replace('?', ''))
        for e in self.panel.errors + q.errors: bad.append((s.name(), e))
        self.panel.errors = []; sizes.append((len(out), s.name()))
    async def shot(self, n): await self.settle(); self.panel.view().save('%s/%02d_%s.png' % (SHOT, len(names), n)); names.append(n)
    async def turn(self, n):
        for _ in range(abs(n)): self.a.knob(1 if n > 0 else -1, 0, False); await asyncio.sleep(.06)
        await self.settle(.05)
    async def press(self): self.a.knob(0, 1, True); await asyncio.sleep(.03); self.a.knob(0, 0, False); await self.settle(.08)
    async def hold(self): self.a.knob(0, 1, True); await asyncio.sleep(.68); self.a.knob(0, 0, False); await self.settle(.05)
    async def pick(self, tid):
        s = self.a.top; ids = [t[0] for t in s.targets]; await self.turn(ids.index(tid) - ids.index(s.sel)); assert s.sel == tid, (s.sel, tid); await self.press()
    def at(self, c): assert type(self.a.top) is c, type(self.a.top).__name__


async def pics(t, a):
    if d.small: assert 'm' not in [x[0] for x in a.top.targets]
    else:
        was = a.conf['theme']; await t.pick('m'); assert a.conf['theme'] != was and a.saved['theme'] == a.conf['theme']; await t.settle(); await t.press(); assert a.conf['theme'] == was; await t.settle()
    if not d.has_pictures(): assert 'p' not in [x[0] for x in a.top.targets]; return
    await t.pick('p'); await t.shot('PicTest'); assert t.panel.pictures == 2 and a.top.sel == 'n'; await t.pick('y'); assert d.pictures and a.conf['pictures']; t.at(S.ScreenSet); await t.pick('p'); await t.press(); assert not d.pictures


async def main():
    t = T(); await t.up(); a, f = t.a, t.f; L = f.log
    t.at(S.Menu); await t.turn(1); await t.shot('Menu'); await t.turn(-1)
    # files and starting
    await t.pick('Print'); await t.settle(.5); assert a.top.sel == a.P.files[0]['path'], 'start on the newest file, not on Back'
    await t.turn(-1); assert a.top.sel == 't'; await t.shot('Files_top'); await t.press(); t.at(S.Menu); await t.pick('Print'); await t.settle(.4)
    n0 = a.sent
    for _ in range(9): a.knob(1, 0, False); await asyncio.sleep(.06)
    spin = a.sent - n0; await t.settle(.6); print('9 quick clicks in the file list: %d bytes while turning, %d after' % (spin, a.sent - n0 - spin)); a.knob(-60, 0, False); await t.settle(.5); assert a.top.sel == 't' and a.top.off == 0; a.knob(60, 0, False); await t.settle(.5); assert a.top.sel == 'b'; await t.press(); t.at(S.Menu)
    await t.pick('Print'); await t.settle(.5); await t.shot('Files'); await t.turn(8); await t.shot('Files_scrolled'); await t.turn(-7); await t.pick('Phone_stand_cap_no_brim.gcode'); await t.settle(.4); await t.shot('File'); await t.hold(); await t.pick('Phone_stand_frame.gcode'); await t.settle(.6); await t.shot('File_photo')
    await t.pick('p'); await t.shot('BedClear'); assert a.top.sel == 'n'; await t.pick('n'); t.at(S.File); assert 'start Phone_stand_frame.gcode' not in L; await t.pick('p'); await t.pick('y'); await t.wait(lambda: 'start Phone_stand_frame.gcode' in L); t.at(S.Print)
    for k in range(8): f.put(extruder={'temperature': 100 + k * 6}, heater_bed={'temperature': 52 + k}); a.temps.setdefault('nozzle', []).append((time.time() - 20 + k * 2.5, 100 + k * 6, 210))
    f.put(extruder={'temperature': 148}, heater_bed={'temperature': 60}); await t.shot('Heating')
    f.begin('Phone_stand_frame.gcode', 20, .003); await t.settle(.2); await t.shot('Drawing'); await t.wait(lambda: a.part.pic is not None, 40)
    f.begin('Phone_stand_frame.gcode', 19816, .4037); await t.wait(lambda: a.part.z > 60, 10); await t.settle(.5); await t.shot('Printing')
    n0 = a.sent; f.put(virtual_sdcard={'file_position': f.st['virtual_sdcard']['file_position'] + 60000}); await asyncio.sleep(2.6); await t.settle(); print('one more layer costs %d bytes' % (a.sent - n0), 'layer', a.part.layer)
    n0 = a.sent; f.put(extruder={'temperature': 211}); await t.settle(); print('one temperature costs %d bytes' % (a.sent - n0)); n0 = a.sent; await t.turn(1); print('one knob click costs %d bytes' % (a.sent - n0)); await t.turn(-1)
    # tune
    await t.pick('t'); await t.pick('speed') if a.top.sel != 'speed' else await t.press(); await t.turn(18); await t.shot('Edit'); await t.press(); await t.settle(.8); assert f.st['gcode_move']['speed_factor'] == 1.18, f.st['gcode_move']; await t.shot('Tune')
    await t.press(); await t.turn(5); await t.hold(); await t.settle(.8); assert f.st['gcode_move']['speed_factor'] == 1.18, 'hold must undo'
    await t.pick('u'); await t.settle(.8); assert f.st['gcode_move']['speed_factor'] == 1.0; await t.pick('fan'); await t.turn(2); await t.press(); await t.settle(.8); assert abs(f.st['fan']['speed'] - .7) < .01, f.st['fan']
    await t.pick('z'); await t.press(); await t.press(); await t.settle(.2); await t.shot('Nudge'); assert round(f.st['gcode_move']['homing_origin'][2], 3) == -.02; await t.hold(); await t.pick('m'); await t.shot('Advanced'); await t.press(); await t.turn(3); await t.press(); await t.settle(.8); assert f.st['extruder']['pressure_advance'] == .28; await t.hold(); await t.hold()
    # sleep during a print; any touch only wakes
    t.at(S.Print); await t.pick('s'); await t.shot('SleepPrint'); assert a.sleeping; b4 = len(L); await t.press(); assert not a.sleeping and len(L) == b4; t.at(S.Print)
    a.conf['sleep_print'] = 10; a.last_input = time.time() - 700; await asyncio.sleep(1.2); assert a.sleeping; f.put(print_stats={'state': 'paused'}, extruder={'temperature': 150, 'target': 150, 'can_extrude': False}); await t.settle(.2); assert not a.sleeping, 'pause must wake'; a.conf['sleep_print'] = 0; a.top.paused_at = time.time() - 250; await t.shot('Paused')
    await t.pick('f'); await t.shot('Filament'); await t.hold(); await t.pick('r'); await t.shot('NozzleCold'); assert a.top.name() == 'ConfirmNozzle is cold' and L[-1] != 'pause_resume/resume'; await t.hold(); f.put(extruder={'temperature': 210, 'target': 210, 'can_extrude': True}); await t.settle(.2); await t.pick('r'); await t.settle(.2); assert L[-1] == 'pause_resume/resume'; await t.pick('c'); await t.shot('Cancel'); assert a.top.sel == 'n'; await t.press(); t.at(S.Print)
    # finished with a nudge to keep
    f.begin('Phone_stand_frame.gcode', 46000, 1); f.put(print_stats={'state': 'complete'}, extruder={'temperature': 96, 'target': 0}, heater_bed={'temperature': 41, 'target': 0}); await t.settle(1.5); t.at(S.Finished); await t.shot('KeepNudge'); await t.pick('n'); await t.shot('Finished'); await t.pick('d'); t.at(S.Menu)
    for g, fr, n in (('Phone_stand_cap_no_brim.gcode', .3, 'Wide'), ('Sensor_snug_rings.gcode', .6, 'Rings')):
        f.begin(g, 3000, fr); await t.wait(lambda: a.part.name[0] == g and a.part.pic is not None and a.part.state == 'ready', 20); await asyncio.sleep(2.2); await t.shot(n); f.put(print_stats={'state': 'cancelled'}); await t.settle(); t.at(S.Menu)
    import blueprint.part as BP; old = BP.Part.shape; BP.Part.shape = property(lambda s: 'flat'); f.begin('Sensor_fit_test_flat.gcode', 160, .055); await t.wait(lambda: a.part.name[0].startswith('Sensor_fit') and a.part.pic is not None, 20); await t.shot('Flat'); BP.Part.shape = old; f.put(print_stats={'state': 'cancelled'}, extruder={'temperature': 24, 'target': 0}, heater_bed={'temperature': 23, 'target': 0}, toolhead={'homed_axes': ''}); await t.settle()
    a.P.pi['throttled_state'] = {'flags': ['Under-Voltage Detected']}; await t.pick('Print'); await t.settle(.3); await t.press(); await t.pick('p'); await t.shot('LowPower'); assert a.top.sel == 'n'; await t.hold(); await t.hold(); await t.hold(); a.P.pi['throttled_state'] = {'flags': ['Previously Under-Volted']}
    # filament
    await t.pick('Filament'); await t.pick('l'); f.put(extruder={'temperature': 164}); await t.shot('Insert'); f.put(extruder={'temperature': 200, 'can_extrude': True}); 
    async def slow(_): await asyncio.sleep(.4)
    f.hold['M400'] = slow; await t.pick('s'); await asyncio.sleep(1.2); await t.shot('Load'); await t.pick('s'); k = L.count('M400'); await asyncio.sleep(.5); assert L.count('M400') <= k + 1, 'stop must stop'; f.hold = {}
    await t.pick('u'); await t.wait(lambda: not a.top.on, 8); await t.shot('Unload_done'); await t.pick('d'); await t.pick('p'); f.put(extruder={'temperature': 24, 'target': 0, 'can_extrude': False}); await t.press(); await t.shot('TooCold'); await t.hold(); f.put(extruder={'temperature': 210, 'target': 210, 'can_extrude': True}); await t.press(); assert 'G1 E10 F300' in L; await t.shot('Push'); await t.hold()
    # cold pull: a hot nozzle only cools, a cold one is heated and purged first; the pull is by hand, so no move below Klipper's limit
    f.put(extruder={'temperature': 180, 'target': 0}, fan={'speed': .2}); n = len(L); await t.shot('Filament_all'); await t.pick('c'); await t.settle(.4); await t.shot('Cold_cooling'); assert L[n:] == ['SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0', 'M106 S255'], L[n:]
    f.put(extruder={'temperature': 91, 'can_extrude': False}); await asyncio.sleep(.7); assert a.top.phase == 'cool'; f.put(extruder={'temperature': 90}); await t.wait(lambda: a.top.phase == 'ready', 3); await t.settle(.3); await t.shot('Cold_ready'); assert f.st['extruder']['target'] == 90 and abs(f.st['fan']['speed'] - .2) < .01
    await asyncio.sleep(.8); await t.press(); t.at(S.Filament); await asyncio.sleep(1); assert f.st['extruder']['target'] == 0; assert not any(x.startswith('G1') or 'FORCE' in x for x in L[n:]), L[n:]
    f.put(extruder={'temperature': 179}); n = len(L); await t.pick('c'); await t.settle(.3); await t.shot('Cold_heating'); assert f.st['extruder']['target'] == 200 and 'G1 E10 F180' not in L[n:]; f.put(extruder={'temperature': 199, 'can_extrude': True}); await t.wait(lambda: 'M106 S255' in L[n:], 5); await t.settle(.3); assert L[n:].index('G1 E10 F180') < L[n:].index('M106 S255') and f.st['extruder']['target'] == 0
    await t.pick('s'); await asyncio.sleep(1); f.put(extruder={'temperature': 60}); await asyncio.sleep(.6); assert f.st['extruder']['target'] == 0 and abs(f.st['fan']['speed'] - .2) < .01, 'stop must stop'
    f.put(print_stats={'state': 'paused'}, extruder={'temperature': 210, 'target': 210}); await t.settle(.3); a.go(S.ColdPull(a)); await asyncio.sleep(.6); f.put(extruder={'temperature': 88}); await t.wait(lambda: a.top.phase == 'ready', 3); await asyncio.sleep(.8); a.top.stop(); await asyncio.sleep(1); assert f.st['extruder']['target'] == 210, 'a paused print gets its heat back'
    f.put(extruder={'temperature': 210}); a.go(S.ColdPull(a)); await asyncio.sleep(.6); f.put(print_stats={'state': 'cancelled'}, extruder={'target': 0}); await asyncio.sleep(1.2); assert f.st['extruder']['target'] == 0 and f.st['fan']['speed'] == 0, 'a cancelled print stays cold'
    f.put(extruder={'temperature': 210, 'target': 210, 'can_extrude': True}); await t.settle(.3); a.home(); t.at(S.Menu); await t.settle(.3); await t.pick('Filament')
    await t.pick('d'); await t.shot('Dry'); await t.pick('s'); await t.settle(.4); t.at(S.Drying); a.P.dry['start'] -= 6900; await t.shot('Drying'); assert 'DRY_FILAMENT TEMP=55 HOURS=6' in L; await t.pick('s'); await t.shot('SleepDry'); await t.press(); await t.hold(); await t.hold(); t.at(S.Menu); await t.shot('Menu_drying')
    await t.pick('Print'); await t.settle(.3); await t.press(); await t.pick('p'); await t.shot('Locked_drying'); assert type(a.top) is S.Confirm; await t.hold(); await t.hold(); await t.hold(); f.put(heater_bed={'target': 0}, idle_timeout={'idle_timeout': 600}); await t.settle()
    # heat, move
    await t.pick('Preheat'); await t.press(); await t.settle(.2); assert f.st['extruder']['target'] == 210; await t.shot('Preheat'); await t.pick('n'); await t.press(); await t.turn(2); await t.shot('SetTemp'); await t.press(); await t.pick('y'); assert f.st['extruder']['target'] == 220, f.st['extruder']; await t.pick('o'); assert f.st['extruder']['target'] == 0; await t.hold()
    await t.pick('Move'); await t.shot('Move_unhomed'); await t.press(); await t.shot('Notice')
    ev = asyncio.Event()
    async def wait(_): await ev.wait()
    f.hold['G28'] = wait; assert a.top.sel == 'n'; await t.pick('y'); await t.settle(.2); await t.shot('Working'); await t.pick('s'); await t.shot('StopNow'); await t.hold(); t.at(S.Working); await t.turn(-1); await t.press(); await t.shot('Cancelling'); t.at(S.Working); await t.settle(1.4); t.at(S.Move); assert 'blueprint_lcd/cancel' in L and 'emergency_stop' not in L; f.hold = {}; await t.press(); await t.pick('y'); await t.settle(.4); t.at(S.Move); await t.press(); await t.turn(3); await t.settle(.3); await t.shot('Move'); assert f.st['gcode_move']['gcode_position'][0] == 147.5, f.st['gcode_move']; await t.press(); await t.hold()
    # level
    await t.pick('Level'); await t.shot('LevelMenu'); pos = [(70, 35.5), (236, 35.5), (236, 207.5)]; ev2 = asyncio.Event()
    async def probe(fk):
        fk.put(heater_bed={'target': 60, 'temperature': 60}, toolhead={'homed_axes': 'xyz'})
        for q in pos: fk.put(motion_report={'live_position': [q[0], q[1], 5, 0]}); await asyncio.sleep(.3)
        await ev2.wait()
    f.hold['SCREW_TILT'] = probe; await t.press(); await t.shot('Confirm_bed'); await t.pick('y'); await asyncio.sleep(1.1); await t.shot('Probing'); ev2.set(); await t.settle(.3); f.hold = {}; t.at(S.Level); await t.shot('Level'); await t.pick('x'); await t.shot('Screw'); await t.hold(); await t.hold(); await t.shot('LevelMenu_after')
    await t.pick('m'); await t.shot('Map'); ev3 = asyncio.Event()
    async def mesh(fk):
        for k in range(13): j, i = divmod(k, 5); i = i if j % 2 == 0 else 4 - i; fk.put(motion_report={'live_position': [15 + 43.25 * i + 42, 15 + 44 * j + 10, 5, 0]}); await asyncio.sleep(.09); a.touch()
        await ev3.wait()
    # cancel while the bed warms up for a new map: back to the page before, bed off again, old map loaded again, no emergency stop
    async def warm(fk): fk.put(heater_bed={'target': 60, 'temperature': 31}, bed_mesh={'profile_name': '', 'profiles': {'default': {'points': f.st['bed_mesh']['probed_matrix']}}}); await asyncio.sleep(99)
    f.put(heater_bed={'target': 0}); f.hold['M190'] = warm; n0 = len(L); await t.press(); await t.pick('y'); await t.settle(.4); await t.shot('Mapping_warm'); await t.press(); await t.settle(1.7); t.at(S.Map); new = L[n0:]; assert 'SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0' in new and 'BED_MESH_PROFILE LOAD="default"' in new and 'BED_MESH_CALIBRATE' not in new and 'emergency_stop' not in new, new; f.hold = {}; f.put(bed_mesh={'profile_name': 'default'}, heater_bed={'target': 60, 'temperature': 60}); await t.settle(.2)
    f.hold['BED_MESH_CALIBRATE'] = mesh; await t.press(); await t.pick('y'); await asyncio.sleep(1.8); await t.shot('Mapping'); ev3.set(); await t.settle(.3); await t.shot('Save'); await t.pick('n'); t.at(S.Map); f.hold = {}; await t.hold()
    # after a restart Klipper has no map loaded: show the saved one, and say so
    keep = dict(f.st['bed_mesh']); SAVED = [[.014, .017, .054, .052, -.028], [-.001, .039, .047, .019, .009], [-.016, -.028, .044, -.006, .037], [-.013, .007, .039, -.058, .079], [.022, .059, .054, .029, -.003]]
    f.put(bed_mesh={'profile_name': '', 'probed_matrix': [[]], 'mesh_matrix': [[]], 'profiles': {'default': {'points': SAVED}}}); await t.settle(.2); await t.shot('LevelMenu_saved'); m, q, live = a.P.mesh(); assert len(m) == 13 and len(m[0]) == 13 and m[3][3] == .039 and not live, (len(m), live); await t.pick('m'); await t.shot('Map_saved'); await t.hold()
    f.put(bed_mesh={'profiles': {}}); await t.pick('m'); await t.shot('Map_none'); await t.hold(); f.put(bed_mesh=keep); await t.settle()
    await t.pick('z'); await t.pick('y'); await t.settle(.4); t.at(S.ZOffset); await t.shot('ZOffset_high'); zs = [8.28]
    # paper test: starts 5 mm above the probe's height. Big steps first, small ones near the bed, also when the knob is pressed faster than the printer answers
    async def late(fk): await asyncio.sleep(.25)
    f.hold['TESTZ'] = late; [a.top.go(-1) for _ in range(12)]; await asyncio.sleep(2); await t.settle(.2); z = f.st['manual_probe']['z_position']; assert z >= 1.4, z; f.hold = {}; await asyncio.sleep(1.6)
    while f.st['manual_probe']['z_position'] > .06: zs.append(f.st['manual_probe']['z_position']); await t.press(); await t.settle(.1); assert len(zs) < 45, zs
    assert all(p - q <= .1001 for p, q in zip(zs[1:], zs[2:]) if p <= 2) and all(p - q <= .0501 for p, q in zip(zs[1:], zs[2:]) if p <= .5), zs
    await t.shot('ZOffset'); a.top.cyc(); assert a.top.step() == .025; a.top.cyc(); a.top.cyc(); assert a.top.step() == .005; a.top.cyc(); assert a.top.step() == .1; a.top.cyc(); assert a.top.step() == .05; await t.hold(); await t.settle(.3); t.at(S.LevelMenu)
    async def acc(fk):
        import random; random.seed(4); v = [1.65 + random.uniform(-.003, .003) for _ in range(10)]
        for x in v: fk.out('// probe at 75.500,107.500 is z=%.6f' % x); await asyncio.sleep(.03)
        fk.out('// probe accuracy results: maximum %.6f, minimum %.6f, range %.6f, average %.6f, median 1.65, standard deviation 0.0012' % (max(v), min(v), max(v) - min(v), sum(v) / 10))
    f.hold['PROBE_ACCURACY'] = acc; await t.pick('p'); await t.pick('y'); await t.settle(1); await t.shot('Probe'); f.hold = {}; await t.hold(); await t.hold()
    # system
    await t.pick('System'); await t.shot('System'); f.put(fan={'speed': .5}); await t.pick('f'); await t.turn(2); await t.shot('System_fan'); await t.wait(lambda: abs(f.st['fan']['speed'] - .6) < .01, 3); await t.turn(-30); await t.press(); await t.settle(.8); assert f.st['fan']['speed'] == 0 and L[-1] == 'M106 S0', (f.st['fan'], L[-1]); await t.turn(-1); assert a.top.sel == 'h'; await t.press(); await t.settle(.2); await t.shot('Health'); await t.hold(); await t.pick('m'); await t.shot('Macros'); await t.pick('m test_speed'); await t.shot('RunMacro'); await t.hold(); await t.hold(); await t.pick('s'); await t.press(); await t.turn(-6); await t.shot('Screen'); await t.hold(); assert a.conf['brightness'] == 80; assert t.panel.pictures == 0, 'no JPEG may be sent before the test'; await pics(t, a); t.at(S.ScreenSet); await t.pick('s'); await t.shot('SleepSet'); await t.pick('n'); await t.shot('SleepIdle'); await t.turn(1); await t.hold(); await t.hold(); await t.pick('r'); await t.shot('Restart'); await t.hold(); await t.hold(); t.at(S.Menu)
    # about and updates
    keep = a.P.cfg; a.P.cfg = {k: v for k, v in keep.items() if k not in ('screws_tilt_adjust', 'firmware_retraction')}; await t.pick('System'); await t.pick('c'); await t.settle(.3); await t.shot('Setup'); await t.turn(5); await t.press(); await t.shot('Setup_tell'); await t.hold(); await t.hold(); a.P.cfg = keep; await t.pick('i'); await t.settle(.4); await t.shot('About'); assert a.update_text()[0] == 'Up to date'; f.updates = None; await t.pick('c'); await t.settle(.4); assert a.update_text()[0] == 'Updates are off'
    f.updates = {'version': 'v0.9.0', 'remote_version': 'v1.0.0', 'commits_behind': [1, 2, 3]}; await t.pick('c'); await t.settle(.4); await t.shot('About_update'); await t.pick('u'); await t.pick('y'); await t.wait(lambda: any('update/client?name=blueprint' in x for x in L), 6); t.at(S.Restarting); await t.shot('Updating'); f.state = 'ready'; a.k.close(); await t.wait(lambda: a.P.link == 'offline', 3); await t.wait(lambda: a.P.link == 'ready', 5); await t.settle(.4); t.at(S.Menu)
    # faults
    f.fail['G28'] = 'Endstop z still triggered after retract'; await t.pick('Move'); await t.pick('h'); await t.settle(.2); await t.shot('PrinterSaidNo'); f.fail = {}; await t.hold(); await t.hold()
    f.put(webhooks={'state': 'shutdown', 'state_message': 'ADC out of range\nThis generally occurs when a heater temperature exceeds its limits.\nOnce the underlying issue is corrected, use the "FIRMWARE_RESTART" command.'}); await t.settle(.2); t.at(S.Error); await t.shot('Error'); await t.pick('d'); await t.shot('Details'); await t.hold(); await t.pick('r'); await t.settle(.4); assert 'gcode/firmware_restart' in L; t.at(S.Restarting); f.st['webhooks']['state'] = 'ready'; f.state = 'startup'; a.k.close(); await t.wait(lambda: a.P.link == 'startup', 5); await t.shot('Loading'); f.state = 'ready'; await t.wait(lambda: a.P.link == 'ready', 5); await t.settle(); t.at(S.Menu)
    # a stop in the middle of homing can leave Klipper stuck: it never answers the restart, so its service is restarted instead
    f.stuck = ('gcode/firmware_restart',); f.put(webhooks={'state': 'shutdown', 'state_message': 'Shutdown due to webhooks request'}); await t.settle(.2); t.at(S.Error); await t.pick('r'); await t.wait(lambda: '/machine/services/restart?service=klipper' in L, 12); t.at(S.Restarting); await t.shot('Stuck')
    f.stuck = (); f.st['webhooks'].update(state='ready', state_message=''); a.k.close(); await t.wait(lambda: a.P.link == 'offline', 3); await t.wait(lambda: a.P.link == 'ready', 6); await t.settle(.4); t.at(S.Menu)
    n0 = L.count('/machine/services/restart?service=klipper'); a.restart('FIRMWARE_RESTART'); await t.settle(.6); assert L.count('/machine/services/restart?service=klipper') == n0, 'a healthy Klipper only needs the normal restart'; a.k.close(); await t.wait(lambda: a.P.link == 'offline', 3); await t.wait(lambda: a.P.link == 'ready', 6); await t.settle(.4); a.home(); await t.settle()
    # the printer was switched off: come back alone. After a fault or during a print: never
    a.auto = True; a.board_here = lambda: here[0]; here = [False]; LOST = {'state': 'shutdown', 'state_message': "Lost communication with MCU 'mcu'"}; fr = lambda: L.count('gcode/firmware_restart'); n0 = fr()
    f.put(webhooks=LOST); await t.settle(.2); t.at(S.Error); assert a.away(); await t.shot('Away'); await asyncio.sleep(5.5); assert fr() == n0, 'no board, no restart'; here[0] = True; await t.wait(lambda: fr() == n0 + 1, 12); f.put(webhooks={'state': 'ready', 'state_message': ''}); await t.settle(.2); t.at(S.Menu); await asyncio.sleep(9)
    n0 = fr(); f.put(webhooks={'state': 'shutdown', 'state_message': 'ADC out of range'}); await t.settle(.2); assert not a.away(); await asyncio.sleep(6); assert fr() == n0, 'a fault needs a person'; f.put(webhooks={'state': 'ready'}); await t.settle(.2)
    f.begin('Phone_stand_frame.gcode', 900, .1); await t.settle(.3); f.put(webhooks=LOST); await t.settle(.2); assert not a.away(); await asyncio.sleep(6); assert fr() == n0, 'a lost print needs a person'; f.put(webhooks={'state': 'ready', 'state_message': ''}, print_stats={'state': 'standby', 'filename': ''}, extruder={'temperature': 24, 'target': 0}, heater_bed={'temperature': 23, 'target': 0}); await t.settle(.3); a.home(); await t.settle(); a.auto = False
    # saving restarts Klipper: the message must be on the screen before the link goes, stay there, and leave by itself
    seen = []
    async def saved(fk): seen.append((type(a.top).__name__, a.dirty.is_set() or a.waiting)); t.check(); a.k.close()
    f.hold['SAVE_CONFIG'] = saved; a.ask_save('The new height map is kept.'); await t.settle(); assert a.top.sel == 'n'; await t.pick('y'); await t.wait(lambda: seen, 5); await t.shot('Saving'); t.at(S.Restarting); assert seen == [('Restarting', False)], seen; await t.wait(lambda: a.P.link == 'ready', 6); await t.settle(.3); t.at(S.Menu); f.hold = {}
    f.fail['SAVE_CONFIG'] = 'disk is full'; a.ask_save('x'); await t.settle(); await t.pick('y'); await t.settle(.5); t.at(S.Confirm); f.fail = {}; await t.hold()
    f.extra = -1
    f2 = __import__('types').SimpleNamespace(); a.P.files = []; await t.pick('Print'); await t.shot('Empty'); await t.hold()
    a.k.close(); await t.settle(.3); t.at(S.Offline); await t.shot('Offline')
    # random knob: nothing may break
    await t.wait(lambda: a.P.link == 'ready', 10); import random; random.seed(1)
    for i in range(700):
        r = random.random(); a.knob(random.choice((-3, -1, 1, 1, 2)), 0, False) if r < .6 else a.knob(0, 1, False) if r < .92 else a.hold(); await asyncio.sleep(.004)
        if i % 25 == 0: await t.settle(.02)
    print('screens', len(names), 'largest full drawing', max(sizes), 'median', sorted(sizes)[len(sizes) // 2][0]); print('PROBLEMS' if bad else 'no drawing errors', bad[:12]); t.t.cancel(); sys.stdout.flush(); os._exit(bool(bad))
asyncio.run(main())
