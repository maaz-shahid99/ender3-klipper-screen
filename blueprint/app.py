"""The knob screen of an Ender 3 V2, V2 Neo, S1 or V3 SE as a Klipper interface."""
import argparse, asyncio, base64, configparser, glob, json, zlib, logging, os, re, sys, tempfile, threading, time
from . import dwin as d, needs as N, screens as S
from .minimal import MINIMAL
from .net import Closed, Klipper, Moonraker, Refused, quote
from .page import Page, Painter
from .printer import WATCH, PartWorker, Printer, blueprint_photo
from .theme import ORIGINAL

log = logging.getLogger('blueprint')
HOLD = .6
CALM = .7   # seconds after a page changed by itself in which a press is not meant for it
DEFAULTS = dict(name='Ender 3', author='', screen=os.environ.get('BLUEPRINT_SCREEN', 'tjc'), klipper='~/printer_data/comms/klippy.sock', moonraker='http://127.0.0.1:7125', brightness=80, sleep_brightness=35, sleep_print=10, sleep_dry=2, sleep_idle=10, sleep_off=20, sleep_dark=False, pictures=False, theme=os.environ.get('BLUEPRINT_THEME') or 'original',
                knob_reversed=False, clicks=True, load_temp=200, load_mm=450, level_bed=60, screw_ok=3, presets='PLA 210 60, PETG 235 75', macros_hide='start_print end_print pause resume cancel_print set_pause_next_layer set_pause_at_layer set_print_stats_info prime_line')


THEMES = {t.name: t for t in (ORIGINAL, MINIMAL)}
CHIPS = ('stm32f103xe', 'stm32f401xc', 'stm32g0b1xx')
LIMITS = dict(brightness=(10, 100), sleep_brightness=(5, 100), sleep_print=(0, 1440), sleep_dry=(0, 1440), sleep_idle=(0, 1440), sleep_off=(0, 1440), load_temp=(170, 300), load_mm=(80, 3000), level_bed=(0, 120), screw_ok=(1, 60))


def limited(k, v): return max(LIMITS[k][0], min(LIMITS[k][1], v)) if k in LIMITS else v


def settings(path):
    c = dict(DEFAULTS); f = configparser.ConfigParser(inline_comment_prefixes=('#',), interpolation=None, strict=False)
    try: path and os.path.exists(path) and f.read(path, encoding='utf-8')
    except (configparser.Error, UnicodeDecodeError, OSError) as e: log.warning('%s has a mistake, so the standard settings are used: %s', path, e); f = {}
    for k, v in (f['blueprint'].items() if 'blueprint' in f else []):
        if k not in c: log.warning('unknown setting %s', k); continue
        t = type(DEFAULTS[k])
        try: c[k] = v.strip().lower() in ('1', 'true', 'yes', 'on') if t is bool else limited(k, t(v.rstrip(' %') if t is int else v))
        except ValueError: log.warning('setting %s: %r is not valid', k, v)
    good = []
    for x in filter(str.strip, c['presets'].split(',')):
        m = re.match(r'\s*(.+?)\s+(\d+)[^\s\d]*\s+(\d+)[^\s\d]*\s*$', x)
        if m: good.append((m[1], int(m[2]), int(m[3])))
        else: log.warning('preset %r is not valid: it needs a name, a nozzle and a bed temperature', x.strip())
    c['screen'] = c['screen'].strip().lower()
    if c['screen'] not in d.SCREENS: log.warning('screen %r is not known, so tjc is used. It can be: %s', c['screen'], ', '.join(d.SCREENS)); c['screen'] = 'tjc'
    c['theme'] = c['theme'].strip().lower()
    if c['theme'] not in THEMES: log.warning('theme %r is not known, so original is used. It can be: %s', c['theme'], ', '.join(THEMES)); c['theme'] = 'original'
    c['presets'] = good; c['macros_hide'] = c['macros_hide'].lower(); return c


class App:
    def __init__(self, conf, state=None, readonly=False, panel=None):
        self.conf, self.state_file, self.readonly, self.panel = conf, state, readonly, panel
        self.saved = {}; self.versions = None; self.checking = False
        if state and os.path.exists(state):
            try:
                j = json.load(open(state)); self.saved = {k: limited(k, v) if k in LIMITS else v for k, v in (j if isinstance(j, dict) else {}).items() if k not in DEFAULTS or type(v) is type(DEFAULTS[k])}; conf.update({k: v for k, v in self.saved.items() if k in DEFAULTS})
            except (ValueError, OSError): pass
        d.use(conf['screen']); d.pictures = bool(conf['pictures']) and d.has_pictures()
        self.P = Printer(conf); self.painter = Painter(); self.stack = [S.Loading(self)]; self.k = None; self.web = Moonraker(conf['moonraker']); self.address = ''
        self.dirty = asyncio.Event(); self.soon = asyncio.Event(); self.idle = True; self.relay = panel is not None; self.lines_to = None; self.pending = {}; self.value = 0; self.nudge = 0; self.photos = {}; self.fronts = {}; self.fronting = False; self.asked = set(); self.hist = {}
        self.part = PartWorker(self.touch_threadsafe); self.busy = 0; self.last_input = time.time(); self.down_at = None; self.held = False; self.was = {}; self.sleeping = False; self.temps = {}; self.last_turn = 0; self.tasks = set(); self.light = None; self.sent = 0; self.last_send = 0; self.jogging = False; self.jog_to = {}; self.jogged = {}; self.job_busy = None; self.z_want = None; self.z_ok = 0; self.z_n = 0; self.is_down = False; self.down_on = None; self.mine = None; self.page_seen = None; self.page_at = 0; self.own = True; self.held_value = 0; self.marks = {}; self.waiting = False; self.hurt = False; self.cancelling = False; self.before = None; self.auto = False
        self.line = []; self.piece = 0; self.size = 0; self.heard = b''; self.answers = False; self.silent = 0; self.again = False; self.deaf = 0
        self.busy_since = 0; self.address = ''; self.asked_updates = 0
        self.foreign = False; self.part_on = False; self.hot = 0; self.still = None; self.sending = 0; self.sent_at = 0; self.web_ok = True

    # ---- small helpers used by the screens ----
    @property
    def top(self): return self.stack[-1]
    def touch(self): self.dirty.set()
    def touch_threadsafe(self): self.loop.call_soon_threadsafe(self.dirty.set)
    def spawn(self, co): t = asyncio.ensure_future(co); self.tasks.add(t); t.add_done_callback(self.tasks.discard); return t
    def go(self, s): self.top.editing = False; self.stack.append(s); self.touch()
    def swap(self, s, old=None):
        """Replace a passing screen, and any question asked on top of it, unless the person already went elsewhere."""
        old = old or self.top
        if old not in self.stack: return False
        i = self.stack.index(old); gone = self.stack[i:]; self.stack = self.stack[:i] + [s]
        for x in gone: x.leave()
        for i, x in enumerate(self.stack[:-1]):
            if type(x) is type(s): self.stack = self.stack[:i] + [s]; break   # don't pile up the same screen
        self.touch(); return True
    def restack(self, new):
        old = self.stack; self.stack = new or [S.Menu(self)]
        for x in old:
            if x not in self.stack: x.leave()
        self.touch()
    def back(self):
        if len(self.stack) > 1: self.stack.pop().leave()
        self.touch()
    def home(self):
        for s in self.stack: s.leave()
        self.stack = [S.Menu(self)] + ([S.Print(self)] if self.P.active else []); self.touch()
    def root(self, s):
        for x in self.stack: x.leave()
        self.stack = [s]; self.touch()
    def notice(self, title, body): self.go(S.Confirm(self, title, body, 'OK', None, safe=False))
    # One door for everything the printer is asked to do: see needs.py
    def alert(self, title, body, yes=None, act=None, anyway=None):
        """Nothing was sent. Say what is missing, with the first step as a button."""
        if self.top.name() == 'Confirm' + title: return
        if not act and anyway: (yes, act), anyway = anyway, None
        self.go(S.Confirm(self, title, body, yes, act, other=anyway) if act else S.Confirm(self, title, body, 'OK', None, safe=False))
    def do(self, what, act, *arg, skip=()):
        """Do this if nothing is missing. Questions are asked one after the other."""
        for n in N.NEEDS[what]:
            m = n not in skip and n(self, *arg)
            if m: return self.alert(*m, anyway=(n.anyway, lambda: self.do(what, act, *arg, skip=(*skip, n))) if hasattr(n, 'anyway') else None)
        act()
    def may(self, what, *arg):
        """Asked again just before anything is sent: the printer may have changed since the button was pressed."""
        m = self.missing(what, *arg)
        if m: self.alert(*m)
        return not m
    def missing(self, what, *arg): return next(filter(None, (n(self, *arg) for n in N.NEEDS[what] if not hasattr(n, 'anyway'))), None)
    def home_first(self):
        return ('Not yet', 'Home the printer first, so it knows where the nozzle is.' + (' Take the last part off the bed before you do.' if self.part_on else ''), 'Home now', lambda: self.home_all(True))
    def need_home(self): self.alert(*(N.place_known(self) or ('Place is lost', "The printer doesn't know where the nozzle is. Don't home with the part on the bed.")) if self.P.active else self.home_first())
    def home_all(self, clear=False): self.do('home', lambda: self.run('G28', 'Homing', 'Finding the bed corner', need='home', then=lambda: setattr(self, 'part_on', False)), skip=(N.bed_clear,) if clear else ())
    def load_filament(self): self.do('feed', lambda: self.go(S.Insert(self)))
    def resume_left(self):
        """Seconds until Klipper switches the motors off in a pause, and the print is lost. None when that is not known."""
        g = self.P.setting('idle_timeout', 'gcode'); limit = self.P.g('idle_timeout', 'idle_timeout', 0)
        if not self.still or not limit or g and not re.search(r'M84|M18|STEPPER', g.upper()): return None
        return max(0, limit - (time.time() - self.still))
    def ask_stop(self): self.go(S.Confirm(self, 'Stop now?', 'Heaters and motors switch off at once. The printer needs a restart and must home again.', 'Stop now', self.estop, 'Keep going', color=S.RED))
    def ways_out(self): return [('c', 'Cancel', self.cancel), ('s', 'Emergency stop', self.ask_stop)]
    def ask_save(self, body):
        if self.top.name() != 'ConfirmSave this?': self.go(S.Confirm(self, 'Save this?', body, 'Save', self.save, 'Not now', icon='save'))
    def ready_bed(self, title, body, act):
        self.do('level', lambda: self.go(S.Confirm(self, title, 'Clear the bed first. ' + body, 'Start', lambda: self.may('level') and act(), icon='bed')))
    def power_known(self):
        """Only a Raspberry Pi reports low power. Other boards say nothing, which doesn't mean it is fine."""
        return self.P.pi.get('throttled_state') is not None
    def low_power(self, now=False):
        f = (self.P.pi.get('throttled_state') or {}).get('flags') or []; return any('Under' in x and (not now or not x.startswith('Previously')) for x in f)
    def explain(self, msg):
        m = ' '.join(msg)
        for k, a, b in (('ADC out of range', 'A temperature sensor gave an impossible reading. The heaters are off.', 'Check the sensor wires at the nozzle and the bed, then restart.'), ('not heating at expected rate', 'A heater is not warming up as it should. It was switched off.', 'Check the heater and its wires before you restart.'), ('Timer too close', 'The computer could not keep up.', 'Low power is a common cause. Check the supply, then restart.'), ('Lost communication', 'The computer lost contact with the printer board.', 'Check the USB cable, then restart.'), ('Shutdown due to', 'You stopped the printer.', 'Restart when it is safe.'), ('MCU error', 'The computer cannot reach the printer board.', 'Check that the printer is switched on, then restart.')):
            if k in m: return a, b
        return (msg[0] or 'Klipper reported a problem.')[:90], 'Details shows the full message. Restart when it is fixed.'
    def rate(self, k):
        """Time until a heater is at its target, from its recent pace."""
        h = self.temps.get(k) or []; t, tg = self.P.nozzle if k == 'nozzle' else self.P.bed
        if len(h) < 6 or not tg or h[-1][1] - h[0][1] < 1 or h[-1][0] - h[0][0] < 3: return ''
        
        if tg - t < 2: return ''
        s = (tg - t) / ((h[-1][1] - h[0][1]) / (h[-1][0] - h[0][0])); return '%dm left' % (s // 60) if s >= 60 else '%ds left' % s
    def beep(self, ms=15):
        if self.k and self.relay and not self.panel and self.conf['clicks']: self.spawn(self.quiet('blueprint_lcd/beep', {'ms': ms}))
    async def quiet(self, m, p=None):
        try: return await self.k.call(m, p)
        except (Closed, Refused) as e: log.info('%s: %s', m, e)

    # ---- talking to the printer ----
    async def gcode(self, script, timeout=3600):
        if self.readonly: raise Refused('PREVIEW')
        self.sending += 1
        try: return await self.k.call('gcode/script', {'script': script}, timeout)
        finally: self.sending -= 1; self.sent_at = time.time()

    def fail(self, e):
        m = str(e); low = m.lower()
        if m == 'PREVIEW': return self.notice('Preview only', 'This copy can look at the printer but never changes anything.')
        if isinstance(e, Closed): return
        if 'pause_resume' in low and ('callback' in low or 'method' in low or 'endpoint' in low): return self.notice('Not set up', dict((n, h) for n, _, h in self.P.setup())['Pause and cancel'])
        if 'must home' in low or 'home axis' in low: return self.need_home()
        known = next((x for x in N.SAID if x[0] in low), None)
        if known: return self.go(S.Confirm(self, known[1], known[2], 'OK', None, safe=False, other=('Details', lambda: self.go(S.Text(self, 'Details', ' '.join(m.split()))))))
        self.go(S.Confirm(self, 'Printer said no', ' '.join(m.replace('"', ' ').split())[:150], 'OK', None, safe=False))

    def run(self, script, busy=None, body='', then=None, soon=False, page=None, *, need):
        scr = None; need = need if isinstance(need, tuple) else (need,)
        if not self.may(*need):
            if page in self.stack: alert = self.stack.pop(); self.restack(self.stack[:self.stack.index(page)] + [alert])
            return
        if not self.busy: self.before = (self.P.bed[1], self.P.nozzle[1], self.P.g('bed_mesh', 'profile_name') or '')
        if busy and not self.readonly: scr = S.Working(self, busy, body); self.go(scr)
        async def work():
            self.busy += 1
            try:
                await self.gcode(script); then and then()
            except (Closed, Refused) as e:
                if not (soon and isinstance(e, Closed)) and 'Cancelled on the screen' not in str(e):
                    if page in self.stack: self.restack(self.stack[:self.stack.index(page)])   # it only showed this work
                    self.fail(e)
            finally:
                self.busy -= 1
                if scr in self.stack: self.stack.remove(scr)
                self.touch()
        return self.spawn(work())

    def tune(self, k, script, value):
        """Show the new value at once, send only the last one if the knob spins fast."""
        self.pending[k] = value; job = self.P.job
        self.old_tune = getattr(self, 'old_tune', {}); fresh = k not in self.old_tune; self.old_tune[k] = script
        if fresh:
            async def later():
                await asyncio.sleep(.15); s = self.old_tune.pop(k)
                try:
                    if self.P.job == job: await self.gcode(s); await asyncio.sleep(.4)   # never into the next print, or after this one
                except (Closed, Refused) as e: self.top.editing = False; self.fail(e)
                if k not in self.old_tune: self.pending.pop(k, None)
                self.touch()
            self.spawn(later())

    def jog(self, axis, mm):
        P = self.P; lo, hi = P.g('toolhead', 'axis_minimum', [0] * 3)[axis], P.g('toolhead', 'axis_maximum', [235] * 3)[axis]
        if not self.may('move', 'xyz'[axis]): self.jog_to.clear(); self.jogged.clear(); return
        o = P.g('gcode_move', 'homing_origin', [0] * 4)[axis]; lo = max(0 if axis == 2 or lo > -20 else lo, lo - o); hi -= max(0, o); self.value = min(hi, max(lo, round(self.value + mm, 2)))
        self.jog_to[axis] = self.jogged[axis] = self.value   # an axis and its own target always stay together
        if not self.jogging:
            async def go():
                try:
                    while self.jog_to:
                        axis = next(iter(self.jog_to)); to = self.jog_to.pop(axis)
                        if not self.may('move', 'xyz'[axis]): break
                        await self.gcode('SAVE_GCODE_STATE NAME=bp_jog\nG90\nG1 %s%.2f F%d\nRESTORE_GCODE_STATE NAME=bp_jog' % ('XYZ'[axis], to, 300 if axis == 2 else 6000))
                except (Closed, Refused) as e: self.top.editing = False; self.fail(e)
                finally: self.jogging = False; self.jog_to.clear(); self.loop.call_later(.6, lambda: self.jogging or (self.jogged.clear(), self.touch())); self.touch()
            self.jogging = True; self.spawn(go())
        self.touch()
    def where(self, axis): return self.jogged.get(axis, self.P.g('gcode_move', 'gcode_position', [0, 0, 0, 0])[axis])

    def z_offset(self):
        z = self.P.g('gcode_move', 'homing_origin', [0, 0, 0, 0])[2]; return z if self.z_want is None else self.z_want
    def set_offset(self, z):
        """Always the whole offset, never a step: asking twice then changes nothing."""
        if self.z_want is None: self.z_ok = self.z_offset()
        self.z_want = z = round(z, 4); self.z_n += 1; n = self.z_n; self.touch()
        async def work():
            try: await self.gcode('SET_GCODE_OFFSET Z=%.4f MOVE=%d' % (z, 1 if self.P.homed() else 0)); self.nudge = round(self.nudge + z - self.z_ok, 4); self.z_ok = z; await asyncio.sleep(.5)
            except (Closed, Refused) as e: self.fail(e)
            finally:
                if n == self.z_n: self.z_want = None
                self.touch()
        self.spawn(work())

    def warm(self, t):
        if self.P.nozzle[1] < t - 1: self.run('SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d' % t, need='any')
    def cool(self, to=0):
        if not self.P.active: self.run('SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d' % to, need='any')
    async def heated(self, mine):
        """Wait for the nozzle. False when the page was left, or when the heater went off: after a long wait, or by someone else."""
        P = self.P; on = False; t = time.time()
        while P.nozzle[0] < P.nozzle[1] - 3 or P.nozzle[1] < P.min_melt:
            await asyncio.sleep(.3)
            if not mine(): return False
            on = on or P.nozzle[1] >= P.min_melt
            if P.nozzle[1] < P.min_melt and (on or time.time() - t > 10): self.alert('Heating stopped', 'The nozzle heater was switched off, so nothing was moved. Start again when you are ready.'); return False
        return True
    def job(self, what, busy):
        if self.job_busy: return
        self.job_busy = busy; was = self.P.job
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.k.call('pause_resume/' + what, {}, 600); t = time.time()
                while self.P.job == was and time.time() - t < 2: await asyncio.sleep(.05)
            except (Closed, Refused) as e: self.fail(e)
            finally: self.job_busy = None; self.touch()
        self.spawn(work())
    def no_answer(self, e, body):
        """Moonraker starts prints, updates and restarts. Say so when it is not there."""
        self.notice('No answer', 'Moonraker is not running, so nothing was sent. Restart the computer, or look in Mainsail.' if 'refused' in str(e).lower() else body)
    def start(self, path):
        if not self.may('print', path): return
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.web.post('/printer/print/start?filename=' + quote(path))
            except Closed as e: self.P.active or self.no_answer(e, 'The print may still start. Watch the printer before you try again.')
            except Refused as e: self.fail(e)
            except UnicodeEncodeError: self.notice('Odd file name', 'This name has letters that cannot be sent. Rename the file and try again.')
        self.spawn(work())
    def cancel(self):
        """End homing, probing or warming up without an emergency stop. Whatever the procedure changed is put back."""
        if self.readonly: return self.fail(Refused('PREVIEW'))
        if self.cancelling: return
        self.cancelling = True; was = self.top; wait = S.Working(self, 'Cancelling', 'Ends in a moment. Nothing else to do.', stop=False); self.go(wait); before = self.before
        async def work():
            try:
                # The add-on puts everything back itself: a print that waits in line starts right after, and must keep its own temperatures
                await self.k.call('blueprint_lcd/cancel', {'heaters': {'heater_bed': before[0] or 0, 'extruder': before[1] or 0}, 'mesh': before[2]} if before else {}, 180)
            except Closed: pass
            except Refused as e:
                log.info('cancel: %s', e)
                if self.P.g('webhooks', 'state', 'ready') == 'ready' and was in self.stack: self.ask_stop()
                return
            finally:
                self.cancelling = False
                if wait in self.stack: self.stack.remove(wait)
                self.touch()
            for x in [x for x in self.stack[1:] if x is was]: self.stack.remove(x); x.leave()
            self.touch()
        self.spawn(work())
    def estop(self): self.spawn(self.quiet('emergency_stop')) if not self.readonly else self.fail(Refused('PREVIEW'))
    def restart(self, g, need='any'):
        if not self.may(need): return
        if self.readonly: return self.fail(Refused('PREVIEW'))
        async def work():
            await self.announce('Restarting', 'Klipper reads its settings again.' if g == 'RESTART' else 'Klipper and the printer board start again.')
            await self.klipper_restart('gcode/restart' if g == 'RESTART' else 'gcode/firmware_restart')
        self.spawn(work())
    async def klipper_restart(self, method):
        """Klipper can't restart itself while a command hangs, for example after a stop in the middle of homing.
        Then its service is started again instead, through Moonraker."""
        try: return await self.k.call(method, {}, 6)
        except Closed: return   # it went away to restart, as asked
        except Refused as e: log.info('%s: %s', method, e)
        if self.P.link != 'ready' or self.P.g('webhooks', 'state', 'ready') == 'ready': return   # it did restart, or it is no fault
        log.info('Klipper is stuck: restarting its service'); self.hurt = False   # a person asked for this restart
        await self.announce('Restarting', 'Klipper was stuck. Starting it from scratch.', 25)
        try: await self.web.post('/machine/services/restart?service=klipper')
        except (Closed, Refused) as e: self.home(); self.fail(e)
    def save(self, first=''):
        if not self.may('save'): return
        if self.readonly: return self.fail(Refused('PREVIEW'))
        if first: self.nudge = 0
        async def work():
            await self.announce('Saving', 'Klipper stores this and restarts. The screen stands still meanwhile.')
            try: await self.gcode(first + 'SAVE_CONFIG')
            except Closed: pass   # it restarts before it can answer
            except Refused as e: self.home(); self.fail(e)
        self.spawn(work())
    async def announce(self, title, body, takes=10):
        """Put a message up and wait until it is really on the screen."""
        self.root(S.Restarting(self, title, body, takes)); t = time.time(); await asyncio.sleep(.05)
        while (self.dirty.is_set() or self.waiting or not self.idle) and time.time() - t < 4: await asyncio.sleep(.02)
        await asyncio.sleep(.12)   # the last bytes are still on the cable
    def machine(self, what):
        if not self.may('restart'): return
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.web.post('/machine/' + what)
            except Closed as e: 'refused' in str(e).lower() and self.no_answer(e, '')   # otherwise it is already going down
            except Refused as e: self.fail(e)
        self.spawn(work())
    def save_nudge(self): self.save('Z_OFFSET_APPLY_PROBE\n' if self.P.has_probe else 'Z_OFFSET_APPLY_ENDSTOP\n')

    def set(self, k, v):
        self.conf[k] = v; self.saved.update({x: self.conf[x] for x in ('brightness', 'sleep_brightness', 'sleep_print', 'sleep_dry', 'sleep_idle', 'sleep_dark', 'knob_reversed', 'clicks', 'pictures', 'theme')}); self.remember()
    def remember(self):
        if self.state_file:
            try:
                with open(self.state_file + '.new', 'w') as f: json.dump(self.saved, f)
                os.replace(self.state_file + '.new', self.state_file)
            except OSError as e: log.warning('settings not saved: %s', e)
        self.touch()

    def set_theme(self, name): self.set('theme', name); self.repaint()
    def set_pictures(self, on):
        """Real pictures or boxes. Everything drawn so far was made for the other kind."""
        self.set('pictures', bool(on)); d.pictures = bool(on) and d.has_pictures(); self.photos.clear(); self.asked = {x for x in self.asked if not isinstance(x, tuple)}
        w = self.part; w.state != 'none' and w.clear(); w.name = None; self.repaint()

    # ---- updates, through Moonraker's update manager ----
    async def look_for_update(self, fresh=False):
        if self.checking: return
        self.checking = fresh; self.touch()
        try:
            if fresh and not self.readonly: await self.web.post('/machine/update/refresh?name=blueprint')
            self.versions = (await self.web.get('/machine/update/status'))['version_info'].get('blueprint', {})
        except (Closed, Refused, KeyError, TypeError, AttributeError) as e: log.info('updates: %s', e); self.versions = self.versions or None
        self.checking = False; self.touch()
    def update_ready(self):
        v = self.versions or {}; return bool(v.get('commits_behind')) or bool(v.get('remote_version')) and v.get('version') not in (None, '?') and v.get('remote_version') not in ('?', v.get('version'))
    def update_text(self):
        if self.checking: return 'Looking for updates', 'Asking GitHub.'
        if self.versions is None or not self.versions: return 'Updates are off', 'Add Blueprint to moonraker.conf. The guide shows how.'
        if self.update_ready(): n = len(self.versions.get('commits_behind') or []); return 'Update ready', '%s is out%s.' % (self.versions.get('remote_version', 'A new version'), ', %d changes' % n if n > 1 else '')
        return 'Up to date', 'Also shown in the update list of Mainsail or Fluidd.'
    def update_now(self):
        if not self.may('update'): return
        if self.readonly: return self.fail(Refused('PREVIEW'))
        async def work():
            await self.announce('Updating', 'Downloading the new version. The screen comes back by itself.', 60)
            try: await self.web.post('/machine/update/client?name=blueprint')
            except Closed as e:   # it restarts us
                if 'refused' in str(e).lower(): self.home(); self.no_answer(e, '')
            except Refused as e: self.home(); self.fail(e)
        self.spawn(work())

    # ---- files and pictures ----
    def want_meta(self, path):
        m = self.P.meta.get(path)
        if m is None and path and path not in self.asked:
            self.asked.add(path)
            async def get():
                try:
                    j = await self.web.get('/server/files/metadata?filename=' + quote(path))
                    if isinstance(j, dict): self.P.meta[path] = j; self.touch()
                except (Closed, Refused, UnicodeEncodeError): self.loop.call_later(10, lambda: (self.asked.discard(path), self.touch()))   # perhaps it is still being read
            self.spawn(get())
        return m or {}

    def photo(self, path, w, h, x, y):
        k = (path, w, h, x, y); m = self.want_meta(path)
        if k in self.photos: return self.photos[k]
        th = sorted((t for t in m.get('thumbnails') or [] if t.get('width') and t.get('relative_path')), key=lambda t: t['width'])
        if th and ('p', k) not in self.asked:
            self.asked.add(('p', k)); t = next((t for t in th if t['width'] >= 200), th[-1])
            async def get():
                try:
                    raw = await self.web.get('/server/files/gcodes/' + quote(os.path.join(os.path.dirname(path), t['relative_path'])), raw=True); pic = await self.loop.run_in_executor(None, blueprint_photo, raw, d.px(w), d.py(h), d.px(x), d.py(y))
                    if len(self.photos) > 24: self.photos.pop(next(iter(self.photos)))
                    self.photos[k] = pic
                except Exception as e: log.info('preview of %s: %s', path, e)
                self.asked.discard(('p', k)) if k in self.photos else None; self.touch()
            self.spawn(get())
        return None

    def front(self, path, load=True):
        """The part in this file seen from the front, or None while it is being worked out."""
        w = self.part
        if w.front and (getattr(w, 'name', None) or ('',))[0] == path: return w.front
        if path in self.fronts or not load or self.fronting: return self.fronts.get(path)
        real = os.path.join(os.path.expanduser(self.P.setting('virtual_sdcard', 'path', '')), path); self.fronting = True
        def work():
            im = None
            try:
                w._nice(); from .part import Part
                if os.path.exists(real): p = Part(real); im = p.front(); p.close()
            except Exception as e: log.info('shape of %s: %s', path, e)
            self.loop.call_soon_threadsafe(done, im)
        def done(im):
            self.fronting = False; len(self.fronts) > 40 and self.fronts.pop(next(iter(self.fronts))); self.fronts[path] = im; self.touch()
        threading.Thread(target=work, daemon=True).start(); return None

    def history(self, path): return self.hist.get(path)

    async def load_files(self):
        try:
            f = await self.web.get('/server/files/list?root=gcodes'); f = sorted(f, key=lambda x: -x['modified']); new = {x['path']: (x['modified'], x.get('size')) for x in f}
            for p in [p for p, m in self.marks.items() if new.get(p) != m]:   # another file under the same name
                if (getattr(self.part, 'name', None) or ('',))[0] == p: self.part.name = None   # drawn again, also when the size is the same
                self.P.meta.pop(p, None); self.fronts.pop(p, None); self.asked = {x for x in self.asked if x != p and not (isinstance(x, tuple) and x[1][0] == p)}; self.photos = {k: v for k, v in self.photos.items() if k[0] != p}
            self.marks = new; self.P.files = f; self.web_ok = True; self.touch()
            h = await self.web.get('/server/history/list?limit=200&order=asc'); self.hist = {j['filename']: j['total_duration'] for j in h['jobs'] if j['status'] == 'completed'}
            self.P.totals = (await self.web.get('/server/history/totals'))['job_totals']
        except (Closed, Refused, KeyError, TypeError, AttributeError) as e: log.info('files: %s', e); self.web_ok = not isinstance(e, Closed); self.touch()

    async def local_file(self, path):
        real = self.P.g('virtual_sdcard', 'file_path', '')
        if real and os.path.exists(real): return real
        dest = os.path.join(tempfile.gettempdir(), 'blueprint-' + base64.urlsafe_b64encode(path.encode()).decode()[-60:] + '.gcode'); size = self.P.g('virtual_sdcard', 'file_size')
        for old in glob.glob(os.path.join(tempfile.gettempdir(), 'blueprint-*.gcode')): old != dest and os.remove(old)
        if not (os.path.exists(dest) and os.path.getsize(dest) == size): await self.web.get('/server/files/gcodes/' + quote(path), raw=True, dest=dest)
        return dest

    async def follow_part(self):
        """Keeps the drawing level with the print."""
        while True:
            await asyncio.sleep(2)
            try:
                P, w = self.P, self.part
                if P.job in ('printing', 'paused') and P.file:
                    key = (P.file, P.g('virtual_sdcard', 'file_size'))
                    if w.state == 'none' or getattr(w, 'name', None) != key: w.clear(); w.name = key; w.start(await self.local_file(P.file))
                    elif w.state == 'ready' and not P.heating:
                        if await self.loop.run_in_executor(None, w.advance, P.g('virtual_sdcard', 'file_position')): self.touch()
            except Exception as e: log.warning('part picture: %s', e); await asyncio.sleep(20)

    def away(self):
        """True when the printer board only went away (switched off, cable out) and a restart brings it back.
        Never after a fault, and never when a print was running: then a person should look first."""
        m = self.P.g('webhooks', 'state_message', '')
        return not self.hurt and (self.P.link == 'error' or self.P.g('webhooks', 'state', 'ready') in ('shutdown', 'error')) and any(x in m for x in ('Lost communication with MCU', 'Unable to connect', 'config as it is shutdown', 'Failed automated reset of MCU'))

    async def reconnect(self):
        wait = 4
        while True:
            await asyncio.sleep(1)
            if not self.away() or self.readonly or self.panel and not self.auto: wait = 4; continue
            await asyncio.sleep(wait)
            if self.away() and self.board_here():
                log.info('printer board was away: restarting it'); wait = min(60, wait * 2)
                await self.klipper_restart('gcode/firmware_restart'); await asyncio.sleep(8)

    def board_here(self): return bool(glob.glob('/dev/serial/by-id/*'))

    def find_address(self):
        import socket
        try: k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); k.connect(('10.255.255.255', 1)); self.address = k.getsockname()[0]; k.close()
        except OSError: self.address = 'not connected'

    async def slow(self):
        while True:
            if not self.panel: self.find_address()   # the network may come up after we do
            try:
                try: r = await self.web.get('/machine/proc_stats'); self.P.pi = {k: r.get(k) for k in ('cpu_temp', 'throttled_state', 'system_uptime', 'system_memory')}
                except (Closed, Refused): pass
                if not self.P.active or self.P.files is None: await self.load_files()
                if self.versions is None or time.time() - self.asked_updates > 3600: self.asked_updates = time.time(); await self.look_for_update()
            except Exception: log.exception('news from Moonraker')   # never a reason to stop the screen
            await asyncio.sleep(15)

    # ---- connection ----
    def event(self, j):
        t, p = j.get('m'), j.get('params', {})
        if t == 'st': self.P.merge(p.get('status', {})); self.sync(); self.touch()
        elif t == 'out':
            for ln in p.get('response', '').split('\n'):
                if self.lines_to: self.lines_to(ln)
        elif t == 'lcd':
            if 'knob' in p: k = p['knob']; self.knob(-k['turn'], k['presses'], k['down'])   # clockwise counts down on this board
            if 'redraw' in p: self.repaint(); self.free()
            if 'reply' in p:
                self.heard = (self.heard + base64.b64decode(p['reply']))[-24:]
                if time.time() < self.deaf: self.heard = b''   # the second answer to a question asked twice
                elif d.answered(self.heard):
                    self.heard = b''; self.answers = True; self.silent = 0
                    if self.again: self.again = False; self.deaf = time.time() + .3; self.loop.call_later(.31, self.next_piece, self.piece)
                    else: self.next_piece(self.piece)
            # A screen that never answers gets time to draw instead
            if 'idle' in p and not self.answers: self.loop.call_later(max(0, self.last_send + self.size / 3000 - time.time()), self.next_piece, self.piece)

    def repaint(self): self.painter.reset(); self.light = None; self.touch()
    def free(self): self.line = []; self.piece += 1; self.idle = True; self.again = False

    async def connect(self):
        first = True
        while True:
            try:
                self.k = Klipper(os.path.expanduser(self.conf['klipper']), self.event); await self.k.open(); self.painter.reset()
                await self.k.call('info', {'client_info': {'program': 'blueprint', 'version': '1.0'}})
                while True:
                    i = await self.k.call('info'); st = i['state']
                    if st == 'ready': break
                    self.P.link = 'startup' if st == 'startup' else 'error'; self.P.merge({'webhooks': {'state': st, 'state_message': i['state_message']}}); await self.relay_on(); self.sync(); self.touch(); await asyncio.sleep(1)
                c = await self.k.call('objects/query', {'objects': {'configfile': ['settings']}}); self.P.cfg = c['status']['configfile'].get('settings', {})
                r = await self.k.call('objects/subscribe', {'objects': {**WATCH, **{x: None for x in self.P.sensors}}, 'response_template': {'m': 'st'}}); self.P.s = {}; self.P.merge(r['status']); self.P.link = 'ready'; await self.k.call('gcode/subscribe_output', {'response_template': {'m': 'out'}}); await self.relay_on(); self.sync(); self.touch(); log.info('connected')
                await self.k.task
            except (OSError, Closed, Refused, asyncio.TimeoutError, asyncio.IncompleteReadError) as e: log.info('connection: %s', e)
            except Exception: log.exception('connection')
            if self.k: self.k.close()
            self.P.link = 'offline'; self.relay = self.panel is not None; self.free(); self.was.clear(); self.nudge = 0 if first else self.nudge; self.sync(); self.touch(); await asyncio.sleep(1.5)

    async def relay_on(self):
        if self.panel or self.relay: return
        try: r = await self.k.call('blueprint_lcd/subscribe', {'response_template': {'m': 'lcd'}}); self.relay = bool(r.get('usable')); self.repaint(); self.free(); self.answers = False; self.heard = b''
        except Refused as e: log.warning('screen relay: %s', e)

    def sync(self):
        """Bring the right screen up when the printer changes by itself."""
        P = self.P; root = type(self.stack[0]); link = P.link; st = P.g('webhooks', 'state', 'ready')
        if link == 'offline':
            if root is S.Restarting and time.time() - self.stack[0].t0 < 20 + self.stack[0].takes: self.stack[0].gone = True; return
            if root not in (S.Loading, S.Offline): self.wake(); self.root(S.Offline(self))
            return
        if root is S.Restarting and not self.stack[0].gone and time.time() - self.stack[0].t0 < 10 + self.stack[0].takes: return   # it is about to go
        if link == 'error' or link == 'ready' and st in ('shutdown', 'error'):
            if self.was.get('job') in ('printing', 'paused'): self.hurt = True
            if root is not S.Error: self.wake(); self.root(S.Error(self)); self.away() or self.beep(300)
            return
        if link == 'startup':
            if root is not S.Loading: self.root(S.Loading(self))
            return
        self.hurt = False
        if root in (S.Loading, S.Offline, S.Error, S.Restarting): self.home()
        job, old = P.job, self.was.get('job'); self.was['job'] = job
        # Klipper's own word for moving or waiting for heat is 'Printing', whoever asked for it
        at, before = P.g('idle_timeout', 'state', 'Idle'), self.was.get('moving'); self.was['moving'] = at
        if at == 'Printing':
            self.still = None
            if before != at: self.foreign = not (self.sending or self.busy or self.jogging or self.cancelling or time.time() - self.sent_at < 1.5)
        else:
            self.foreign = False
            if before == 'Printing': self.still = time.time()
        if P.active: self.foreign = False
        if job == 'printing' and P.nozzle[1]: self.hot = P.nozzle[1]
        home = P.homed()
        if job != old and job in ('complete', 'cancelled', 'error'): self.part_on = True
        elif home and self.was.get('home') is False and not P.active: self.part_on = False   # homed since, so it was clear
        self.was['home'] = home
        if job in ('printing', 'paused'):
            self.want_meta(P.file); self.was['snap'] = {'file': P.file, 'dur': P.g('print_stats', 'print_duration'), 'mm': P.g('print_stats', 'filament_used'), 'g': (P.meta.get(P.file) or {}).get('filament_weight_total')}
            if old not in ('printing', 'paused'): self.nudge = 0; self.wake(); self.home(); self.spawn(self.load_files())
            elif job != old: self.wake(); self.home(); job == 'paused' and self.beep(120)
        elif old in ('printing', 'paused'):
            self.wake(); snap = self.was.get('snap'); self.restack([S.Menu(self)])
            if job == 'complete' and snap:
                self.stack.append(S.Finished(self, snap)); self.beep(300)
                async def last():
                    if await self.loop.run_in_executor(None, self.part.advance, 0, True): self.touch()
                self.spawn(last())
            elif job == 'error': self.notice('Print stopped', P.g('print_stats', 'message', '')[:150] or 'Klipper stopped the print.')
            self.touch()
        mp = bool(P.g('manual_probe', 'is_active', False))
        old = self.was.get('mp'); self.was['mp'] = mp
        if mp != bool(old):
            self.was['mp0'] = old is None   # it ran already when this program came
            if mp: self.wake(); self.restack([s for s in self.stack if type(s) is not S.Working]); self.go(S.ZOffset(self))
            else: self.restack([s for s in self.stack if type(s) is not S.ZOffset])
        dr = P.drying(); dry = dr is not None; s = self.saved.get('dry')
        if dry and not self.was.get('dry'):   # just begun, or this program was started again meanwhile
            if isinstance(s, dict) and s.get('total') == dr['total'] and isinstance(s.get('start'), (int, float)) and 0 <= time.time() - s['start'] < dr['total']: dr['start'] = s['start']
            else: self.saved['dry'] = {'total': dr['total'], 'start': dr['start']}; self.remember()
        elif self.was.get('dry') and not dry and P.link == 'ready' and self.saved.pop('dry', None): self.remember()
        if self.was.get('dry') and not dry and not P.active: self.wake(); self.beep(300)
        self.was['dry'] = dry; now = time.time()
        for k, (t, tg) in (('nozzle', P.nozzle), ('bed', P.bed)):
            h = self.temps.setdefault(k, [])
            if h and h[-1][2] != tg: h.clear()
            if not h or now - h[-1][0] > 1: h.append((now, t, tg)); del h[:-25]

    # ---- knob ----
    def knob(self, turn, presses, down):
        now = time.time(); self.last_input = now; self.soon.set()
        if self.sleeping:
            if turn or presses: self.wake(); self.held = down; self.down_at = None
            self.is_down = down; self.mine = self.key(); return
        if self.conf['knob_reversed']: turn = -turn
        was, self.is_down = self.is_down, down
        if turn and not was: self.turn(turn)   # pressing can wobble the knob
        if was and (presses or not down):
            self.down_at = None
            if not self.held: self.fire(self.down_on)
        if presses > bool(down):
            spot = self.spot() if not self.startled() else None
            for _ in range(presses - bool(down)): self.fire(spot)   # pressed and let go in between
        if presses and down: self.down_at, self.held = now, False; self.down_on = None if self.startled() else self.spot(); self.loop.call_later(HOLD, self.maybe_hold, now)
        self.mine = self.key()

    # A press is meant for what was selected when the finger went down. A page that came up by itself gets none at first.
    def key(self): s = self.top; return id(s), s.name()
    def spot(self): s = self.top; return id(s), s.name(), s.sel, s.editing
    def startled(self):
        k = self.key(); return CALM and k != self.mine and (k != self.page_seen or not self.own and time.time() - self.page_at < CALM)
    def fire(self, spot):
        if spot and spot == self.spot(): self.press()

    def maybe_hold(self, t):
        if self.down_at != t: return
        self.held = True; self.down_at = None
        if self.down_on and self.down_on[0] == id(self.top): self.hold(); self.mine = self.key()

    def turn(self, n):
        s = self.top; gap = time.time() - self.last_turn; self.last_turn = time.time()
        if s.turn(n): return
        ids = [t[0] for t in s.targets] if hasattr(s, 'targets') else []; cur = next((t for t in getattr(s, 'targets', []) if t[0] == s.sel), None)
        if s.editing and cur and cur[2]:
            e = cur[2]; k = 5 if gap < .045 and (e.hi - e.lo) / e.step > 30 else 1; v = self.value + n * k * e.step; v = round(v / e.step) * e.step if k > 1 else v; self.value = round(min(max(e.hi, self.value), max(min(e.lo, self.value), v)), 4)   # set outside the range elsewhere: no jump
            if e.live: e.set(self.value)
        elif ids: i = ids.index(s.sel) if s.sel in ids else 0; n *= 3 if len(ids) > 12 and gap < .05 else 1; s.sel = ids[max(0, min(len(ids) - 1, i + n))]
        self.touch()

    def press(self):
        s = self.top; self.beep(); cur = next((t for t in getattr(s, 'targets', []) if t[0] == s.sel), None)
        if not cur: return
        try:
            if cur[2]:
                e = cur[2]
                if s.editing: s.editing = False; (not e.live) and e.set(self.value)
                else: self.value = self.held_value = e.get(); s.editing = True
            elif cur[1]: cur[1]()
        except Exception: log.exception('press on %s', s.name())
        self.touch()

    def hold(self):
        s = self.top; self.beep(40)
        if s.editing:
            cur = next((t for t in s.targets if t[0] == s.sel), None); s.editing = False
            if cur and cur[2] and cur[2].live and type(s) is not S.Move: self.value = self.held_value; cur[2].set(self.held_value)
        else: s.back()
        self.touch()

    # ---- sleep ----
    def sleep(self):
        if self.sleeping: return
        self.sleeping = True; self.slept = time.time(); self.top.editing = False; self.night = S.Sleep(self); self.touch()
    def wake(self):
        self.last_input = time.time()
        if self.sleeping: self.sleeping = False; self.touch()
    def lights_out(self):
        """The screen is an LCD: only the backlight uses power, so switch it off when there is nothing to show."""
        return bool(self.conf['sleep_off']) and not self.P.active and self.P.drying() is None and not self.P.bed[1] and not self.P.nozzle[1] and time.time() - self.slept > self.conf['sleep_off'] * 60
    def maybe_sleep(self):
        P = self.P
        if self.sleeping or P.link != 'ready' or P.g('manual_probe', 'is_active', False) or self.busy and not P.active or P.job == 'paused' or type(self.top) in (S.Finished, S.Feed, S.Error): return
        m = self.conf['sleep_print' if P.active else 'sleep_dry' if P.drying() else 'sleep_idle']
        if m and time.time() - self.last_input > m * 60: self.sleep()

    # ---- drawing ----
    def page(self):
        s = self.night if self.sleeping else self.top; n = s.name()
        if getattr(s, 'last_name', n) != n: s.sel = None; s.editing = False   # new buttons: start on the first, safe one
        s.last_name = n
        if not self.sleeping and (id(s), n) != self.page_seen: self.page_seen = id(s), n; self.own = self.page_seen == self.mine; self.page_at = time.time()
        look = ORIGINAL if d.small else THEMES.get(self.conf['theme'], ORIGINAL); own = look.pages.get(type(s).__name__)   # the small screen has only Original
        if not own: look = ORIGINAL   # a page this theme does not draw yet
        for _ in range(3):
            p = Page(s.night, look); p.sel = s.sel; p.editing = s.editing; own(s, p) if own else s.draw(p); ids = [t[0] for t in p.targets]
            if s.sel is None or ids and s.sel not in ids: s.sel = (p.start if p.start in ids else ids[0]) if ids else None; s.editing = False
            s.targets = p.targets
            if p.sel == s.sel or not ids: break
        return s, p

    async def send(self, data):
        self.sent += len(data)
        if self.panel: self.panel.show(data); return
        self.idle = False; self.line = d.pieces(d.wire(data)); await self.put()

    async def put(self):
        """The screen can hold about 4000 bytes that it has not drawn yet, and loses what comes on top of that without a word.
        So every piece ends with a question, and the next one waits for the answer."""
        if not self.line: return   # two answers at once
        b = self.line.pop(0) + d.HELLO; self.piece += 1; self.size = len(b); self.last_send = time.time(); self.again = False
        try: await self.k.call('blueprint_lcd/send', {'data': base64.b64encode(b).decode()})
        except (Closed, Refused) as e: log.info('send: %s', e); self.painter.reset(); self.free(); await asyncio.sleep(5 if 'another program' in str(e) else .5)

    def next_piece(self, n):
        if self.idle or n != self.piece: return
        if self.line: self.spawn(self.put())
        else: self.idle = True; self.touch()

    async def render(self):
        """One small update at a time, so a turn of the knob never waits long."""
        tick = 0
        while True:
            try: await asyncio.wait_for(self.dirty.wait(), 1)
            except asyncio.TimeoutError: pass
            self.dirty.clear(); self.maybe_sleep()
            if not self.relay: continue
            if not self.idle:
                late = time.time() - self.last_send
                if self.answers and not self.again and late > .8 + self.size / 1000:   # only the answer got lost? Ask again before drawing again
                    self.again = True; await self.quiet('blueprint_lcd/send', {'data': base64.b64encode(d.HELLO).decode()}); continue
                if late < (2.5 + self.size / 500 if self.answers else 15): continue
                self.silent += 1; self.answers = self.answers and self.silent < 3; log.info('the screen did not answer: drawing again'); self.repaint(); self.free()
            try: s, p = self.page()
            except Exception: log.exception('drawing %s', self.top.name()); self.stack = self.stack[:1] if len(self.stack) > 1 else [S.Menu(self)]; await asyncio.sleep(.2); self.touch(); continue
            self.last = (s.name(), p); busy = self.P.job == 'printing'; fresh = time.time() - self.last_input < 1.2
            # Right after the knob moved it may move again: small pieces, so that the next click waits for little
            out, more = self.painter.update(p, s.name(), (150 if busy else 300) if fresh else 700 if busy else 1500); level = (0 if self.conf['sleep_dark'] or self.lights_out() else self.conf['sleep_brightness']) if self.sleeping else self.conf['brightness']
            if self.top.editing and self.top.sel == 'b' and type(self.top) is S.ScreenSet: level = self.value
            pre = b''
            if self.light != level: pre = (d.upright() if self.light is None else b'') + d.backlight(round(level * 2.55)); self.light = level
            if out or pre: await self.send(pre + out + d.UPDATE)
            elif time.time() - self.last_send > 3 and not self.panel: await self.send(b'')   # tells the board we are alive
            self.waiting = more
            if more: self.touch()
            if self.panel: await asyncio.sleep(0)
            if not more:
                # Rest between updates, but never make the knob wait
                self.soon.clear()
                try: await asyncio.wait_for(self.soon.wait(), .03 if time.time() - self.last_input < 5 else .25)
                except asyncio.TimeoutError: pass

    async def remote(self, r, w):
        """Turn the knob from the Pi, for testing: python3 -m blueprint --knob "turn 1, press, hold, where\""""
        try:
            for c in (await asyncio.wait_for(r.readline(), 5)).decode().split(','):
                c = c.split() or ['where']; t0 = time.time()
                if c[0] == 'turn': self.knob(int(c[1]) * (-1 if self.conf['knob_reversed'] else 1), 0, False)
                elif c[0] == 'press': self.knob(0, 1, False)
                elif c[0] == 'hold': self.hold()
                elif c[0] == 'wait': await asyncio.sleep(float(c[1]))
                n0 = self.sent; await asyncio.sleep(.02)
                while (self.dirty.is_set() or not self.idle or self.waiting) and time.time() - t0 < 5: await asyncio.sleep(.005)
                w.write(('%s: %s, on %s, %d ms, %d bytes\n' % (' '.join(c), 'Sleep' if self.sleeping else self.top.name(), self.top.sel, (time.time() - t0) * 1000, self.sent - n0)).encode())
            await w.drain()
        except Exception as e: log.info('remote: %s', e)
        w.close()

    async def main(self):
        self.loop = asyncio.get_running_loop(); self.find_address()
        if not self.panel and self.conf['klipper'].endswith('klippy.sock'):
            f = os.path.join(os.path.dirname(os.path.expanduser(self.conf['klipper'])), 'blueprint.sock')
            try: os.path.exists(f) and os.remove(f); self.door = await asyncio.start_unix_server(self.remote, f); os.chmod(f, 0o600)
            except OSError as e: log.warning('test socket: %s', e)
        await asyncio.gather(self.connect(), self.render(), self.slow(), self.follow_part(), self.reconnect())


def check(conf):
    """Say what this printer offers the screen and what to add for the rest. Changes nothing."""
    import urllib.request
    get = lambda p: json.load(urllib.request.urlopen(conf['moonraker'].rstrip('/') + p, timeout=6))['result']
    try: st = get('/printer/objects/query?configfile=settings&mcu')['status']
    except (OSError, KeyError, ValueError) as e: print("Can't read the printer at %s (%s). Is Klipper ready?" % (conf['moonraker'], e)); return 1
    P = Printer(conf); P.cfg = st['configfile'].get('settings', {}); mcu = (st.get('mcu', {}).get('mcu_constants') or {}).get('MCU', '?')
    try: ver = get('/machine/update/status')['version_info'].get('blueprint', {})
    except (OSError, KeyError, ValueError): ver = None
    rows = [('Mainboard chip', 'ok' if mcu in CHIPS else 'needed', 'This board has a %s. The relay firmware is made for the STM32F103, STM32F401 and STM32G0B1.' % mcu), ('Screen relay', 'ok' if 'blueprint_lcd' in P.cfg else 'needed', 'Add [blueprint_lcd] to printer.cfg. install.sh does it for you.')] + P.setup(ver)
    for n, s, how in rows: print('  %-22s %s' % (n, {'ok': 'on', 'needed': 'NEEDED.  ', 'optional': 'not set up.  '}[s] + ('' if s == 'ok' else how)))
    bad = [n for n, s, _ in rows if s == 'needed']; print('\n' + ('Still needed: ' + ', '.join(bad) + '.' if bad else 'The basics are in place. Whatever is not set up is left out on the screen.')); return 1 if bad else 0


def cli():
    a = argparse.ArgumentParser(prog='blueprint', description=__doc__); a.add_argument('-c', '--config', default='~/printer_data/config/blueprint.conf'); a.add_argument('--preview', metavar='PRINTER', help='show the interface in a browser, connected to this printer, without changing anything on it'); a.add_argument('--control', action='store_true', help='with --preview: let it control the printer'); a.add_argument('--port', type=int, default=8272); a.add_argument('--screen', choices=d.SCREENS, help='use this screen instead of the one in the settings'); a.add_argument('--knob', metavar='STEPS', help='turn the knob of the running screen: "turn 1, press, hold, wait 0.5, where"'); a.add_argument('--check', nargs='?', const='', metavar='PRINTER', help='list what this printer offers the screen and what to add for the rest'); a.add_argument('-v', action='store_true'); o = a.parse_args()
    logging.basicConfig(level=logging.DEBUG if o.v else logging.INFO, format='%(levelname)s %(message)s'); logging.getLogger('PIL').setLevel(logging.INFO); logging.getLogger('asyncio').setLevel(logging.WARNING); cfg = settings(os.path.expanduser(o.config)); panel = None
    if o.check is not None:
        if o.check: cfg['moonraker'] = 'http://%s' % (o.check if ':' in o.check else o.check + ':7125')
        raise SystemExit(check(cfg))
    if o.knob:
        import socket
        k = socket.socket(socket.AF_UNIX); k.settimeout(60); k.connect(os.path.join(os.path.dirname(os.path.expanduser(cfg['klipper'])), 'blueprint.sock')); k.sendall(o.knob.encode() + b'\n'); f = k.makefile()
        for ln in f: print(ln, end='')
        return
    state = os.path.join(os.path.dirname(os.path.dirname(os.path.expanduser(cfg['klipper']))), 'blueprint-state.json')
    if o.screen: cfg['screen'] = o.screen
    if o.preview: from .panel import Panel; d.use(cfg['screen']); panel = Panel(); h = o.preview.replace('http://', '').strip('/').split(':')[0]; cfg['klipper'] = 'ws://%s:7125/klippysocket' % h; cfg['moonraker'] = 'http://%s:7125' % h; state = None
    async def go():
        app = App(cfg, state, bool(o.preview) and not o.control, panel)
        if panel: from .viewer import serve; await serve(app, o.port); app.address = cfg['moonraker'][7:].split(':')[0]
        try: await app.main()
        except Exception: log.exception('the screen program stops'); os._exit(1)   # the service starts it again
    try: asyncio.run(go())
    except KeyboardInterrupt: pass


if __name__ == '__main__': cli()
