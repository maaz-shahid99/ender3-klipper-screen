"""Blueprint for TJC: the Ender 3 V2 TJC screen as a Klipper interface."""
import argparse, asyncio, base64, configparser, glob, json, zlib, logging, os, sys, tempfile, time
from . import dwin as d, screens as S
from .net import Closed, Klipper, Moonraker, Refused, quote
from .page import Page, Painter
from .printer import WATCH, PartWorker, Printer, blueprint_photo

log = logging.getLogger('blueprint')
HOLD = .6
DEFAULTS = dict(name='Ender 3', author='', klipper='~/printer_data/comms/klippy.sock', moonraker='http://127.0.0.1:7125', brightness=80, sleep_brightness=35, sleep_print=10, sleep_dry=2, sleep_idle=10, sleep_off=20, sleep_dark=False, pictures=False,
                knob_reversed=False, clicks=True, load_temp=200, load_mm=450, level_bed=60, screw_ok=3, presets='PLA 210 60, PETG 235 75', macros_hide='start_print end_print pause resume cancel_print set_pause_next_layer set_pause_at_layer set_print_stats_info prime_line')


def settings(path):
    c = dict(DEFAULTS); f = configparser.ConfigParser(inline_comment_prefixes=('#',))
    if path and os.path.exists(path): f.read(path)
    for k, v in (f['blueprint'].items() if 'blueprint' in f else []):
        if k not in c: log.warning('unknown setting %s', k); continue
        t = type(DEFAULTS[k])
        try: c[k] = v.strip().lower() in ('1', 'true', 'yes', 'on') if t is bool else t(v)
        except ValueError: log.warning('setting %s: %r is not valid', k, v)
    c['presets'] = [(w[0], int(w[1]), int(w[2])) for w in (x.split() for x in c['presets'].split(',')) if len(w) == 3]; c['macros_hide'] = c['macros_hide'].lower(); return c


class App:
    def __init__(self, conf, state=None, readonly=False, panel=None):
        self.conf, self.state_file, self.readonly, self.panel = conf, state, readonly, panel
        self.saved = {}; self.versions = None; self.checking = False
        if state and os.path.exists(state):
            try: self.saved = json.load(open(state)); conf.update({k: v for k, v in self.saved.items() if k in DEFAULTS})
            except (ValueError, OSError): pass
        d.pictures = bool(conf['pictures'])
        self.P = Printer(conf); self.painter = Painter(); self.stack = [S.Loading(self)]; self.k = None; self.web = Moonraker(conf['moonraker']); self.address = ''
        self.dirty = asyncio.Event(); self.soon = asyncio.Event(); self.idle = True; self.relay = panel is not None; self.lines_to = None; self.pending = {}; self.value = 0; self.nudge = 0; self.photos = {}; self.asked = set(); self.hist = {}
        self.part = PartWorker(self.touch_threadsafe); self.busy = 0; self.last_input = time.time(); self.down_at = None; self.held = False; self.was = {}; self.sleeping = False; self.temps = {}; self.last_turn = 0; self.tasks = set(); self.light = None; self.sent = 0; self.jogging = None; self.last_send = 0; self.waiting = False; self.hurt = False; self.cancelling = False; self.before = None; self.auto = False
        self.line = []; self.piece = 0; self.size = 0; self.heard = b''; self.answers = False; self.silent = 0
        self.busy_since = 0; self.address = ''; self.asked_updates = 0

    # ---- small helpers used by the screens ----
    @property
    def top(self): return self.stack[-1]
    def touch(self): self.dirty.set()
    def touch_threadsafe(self): self.loop.call_soon_threadsafe(self.dirty.set)
    def spawn(self, co): t = asyncio.ensure_future(co); self.tasks.add(t); t.add_done_callback(self.tasks.discard); return t
    def go(self, s): self.top.editing = False; self.stack.append(s); self.touch()
    def swap(self, s):
        """Replace a passing screen, unless the person already went elsewhere."""
        self.top.leave(); self.stack[-1] = s
        for i, x in enumerate(self.stack[:-1]):
            if type(x) is type(s): self.stack = self.stack[:i] + [s]; break   # don't pile up the same screen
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
    def need_home(self): self.go(S.Confirm(self, 'Not yet', 'Home the printer first, so it knows where the nozzle is.', 'Home now', self.home_all, safe=False))
    def home_all(self): self.run('G28', 'Homing', 'Finding the bed corner')
    def ask_stop(self): self.go(S.Confirm(self, 'Stop now?', 'Heaters and motors switch off at once. The printer needs a restart and must home again.', 'Stop now', self.estop, 'Keep going', color=S.RED))
    def ways_out(self): return [('c', 'Cancel', self.cancel), ('s', 'Emergency stop', self.ask_stop)]
    def ask_save(self, body): self.go(S.Confirm(self, 'Save this?', body, 'Save', self.save, 'Not now', safe=False, icon='save'))
    def ready_bed(self, title, body, act):
        if self.P.active: return self.notice('Print is running', 'This has to wait until the print has ended.')
        if self.P.drying(): return self.notice('Drying is on', 'Take the filament off the bed and stop drying first.')
        self.go(S.Confirm(self, title, 'Clear the bed first. ' + body, 'Start', act, icon='bed'))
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
        return await self.k.call('gcode/script', {'script': script}, timeout)

    def fail(self, e):
        m = str(e); low = m.lower()
        if m == 'PREVIEW': return self.notice('Preview only', 'This copy can look at the printer but never changes anything.')
        if isinstance(e, Closed): return
        if 'pause_resume' in low and ('callback' in low or 'method' in low or 'endpoint' in low): return self.notice('Not set up', dict((n, h) for n, _, h in self.P.setup())['Pause and cancel'])
        if 'must home' in low or 'home axis' in low: return self.need_home()
        self.go(S.Confirm(self, 'Printer said no', m.strip().strip('"')[:150], 'OK', None, safe=False))

    def run(self, script, busy=None, body='', then=None, soon=False):
        scr = None
        if not self.busy: self.before = (self.P.bed[1], self.P.nozzle[1], self.P.g('bed_mesh', 'profile_name') or '')
        if busy and not self.readonly: scr = S.Working(self, busy, body); self.go(scr)
        async def work():
            self.busy += 1
            try:
                await self.gcode(script); then and then()
            except (Closed, Refused) as e:
                if not (soon and isinstance(e, Closed)) and 'Cancelled on the screen' not in str(e): self.fail(e)
            finally:
                self.busy -= 1
                if scr in self.stack: self.stack.remove(scr)
                self.touch()
        return self.spawn(work())

    def tune(self, k, script):
        """Show the new value at once, send only the last one if the knob spins fast."""
        self.pending[k] = self.value if self.top.editing else self.pending.get(k, 0)
        self.old_tune = getattr(self, 'old_tune', {}); fresh = k not in self.old_tune; self.old_tune[k] = script
        if fresh:
            async def later():
                await asyncio.sleep(.15); s = self.old_tune.pop(k)
                try: await self.gcode(s); await asyncio.sleep(.4)
                except (Closed, Refused) as e: self.top.editing = False; self.fail(e)
                if k not in self.old_tune: self.pending.pop(k, None)
                self.touch()
            self.spawn(later())

    def jog(self, axis, mm):
        P = self.P; lo, hi = P.g('toolhead', 'axis_minimum', [0] * 3)[axis], P.g('toolhead', 'axis_maximum', [235] * 3)[axis]; lo = max(0, lo); self.value = min(hi, max(lo, round(self.value + mm, 2)))
        if self.jogging is None:
            async def go():
                try:
                    while self.jogging != self.value and self.top.editing:
                        self.jogging = self.value; await self.gcode('SAVE_GCODE_STATE NAME=bp_jog\nG90\nG1 %s%.2f F%d\nRESTORE_GCODE_STATE NAME=bp_jog' % ('XYZ'[axis], self.jogging, 300 if axis == 2 else 6000))
                except (Closed, Refused) as e: self.top.editing = False; self.fail(e)
                finally: self.jogging = None; self.touch()
            self.jogging = self.value + 1; self.spawn(go())
        self.touch()

    def warm(self, t):
        if self.P.nozzle[1] < t - 1: self.run('SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d' % t)
    def cool(self):
        if not self.P.active and self.P.nozzle[1]: self.run('SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0')
    def job(self, what, busy):
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.k.call('pause_resume/' + what, {}, 600)
            except (Closed, Refused) as e: self.fail(e)
        self.spawn(work())
    def start(self, path):
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.web.post('/printer/print/start?filename=' + quote(path))
            except (Closed, Refused) as e: self.fail(e)
        self.spawn(work())
    def cancel(self):
        """End homing, probing or warming up without an emergency stop. Whatever the procedure changed is put back."""
        if self.readonly: return self.fail(Refused('PREVIEW'))
        if self.cancelling: return
        self.cancelling = True; was = self.top; wait = S.Working(self, 'Cancelling', 'Ends after this move. Nothing else to do.', stop=False); self.go(wait); before = self.before
        async def work():
            try:
                await self.k.call('blueprint_lcd/cancel', {}, 180)
                put = ['SET_HEATER_TEMPERATURE HEATER=%s TARGET=%d' % (h, t or 0) for h, t, now in (('heater_bed', before[0], self.P.bed[1]), ('extruder', before[1], self.P.nozzle[1])) if (t or 0) < (now or 0)] if before else []
                if before and before[2] in (self.P.g('bed_mesh', 'profiles') or {}) and not self.P.g('bed_mesh', 'profile_name'): put.append('BED_MESH_PROFILE LOAD="%s"' % before[2])
                if put: await self.gcode('\n'.join(put))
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
    def restart(self, g):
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
        if self.readonly: return self.fail(Refused('PREVIEW'))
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
        async def work():
            try:
                if self.readonly: raise Refused('PREVIEW')
                await self.web.post('/machine/' + what)
            except (Closed, Refused) as e: self.fail(e)
        self.spawn(work())
    def save_nudge(self): self.nudge = 0; self.save('Z_OFFSET_APPLY_PROBE\n' if self.P.has_probe else 'Z_OFFSET_APPLY_ENDSTOP\n')

    def set(self, k, v):
        self.conf[k] = v; self.saved.update({x: self.conf[x] for x in ('brightness', 'sleep_brightness', 'sleep_print', 'sleep_dry', 'sleep_idle', 'sleep_dark', 'knob_reversed', 'clicks', 'pictures')}); self.remember()
    def remember(self):
        if self.state_file:
            try:
                with open(self.state_file + '.new', 'w') as f: json.dump(self.saved, f)
                os.replace(self.state_file + '.new', self.state_file)
            except OSError as e: log.warning('settings not saved: %s', e)
        self.touch()

    def set_pictures(self, on):
        """Real pictures or boxes. Everything drawn so far was made for the other kind."""
        self.set('pictures', bool(on)); d.pictures = bool(on); self.photos.clear(); self.asked = {x for x in self.asked if not isinstance(x, tuple)}
        w = self.part; w.state != 'none' and w.clear(); w.name = None; self.repaint()

    # ---- updates, through Moonraker's update manager ----
    async def look_for_update(self, fresh=False):
        if self.checking: return
        self.checking = fresh; self.touch()
        try:
            if fresh and not self.readonly: await self.web.post('/machine/update/refresh?name=blueprint')
            self.versions = (await self.web.get('/machine/update/status'))['version_info'].get('blueprint', {})
        except (Closed, Refused, KeyError, TypeError) as e: log.info('updates: %s', e); self.versions = self.versions or None
        self.checking = False; self.touch()
    def update_ready(self):
        v = self.versions or {}; return bool(v.get('commits_behind')) or bool(v.get('remote_version')) and v.get('version') not in (None, '?') and v.get('remote_version') not in ('?', v.get('version'))
    def update_text(self):
        if self.checking: return 'Looking for updates', 'Asking GitHub.'
        if self.versions is None or not self.versions: return 'Updates are off', 'Add Blueprint to moonraker.conf. The guide shows how.'
        if self.update_ready(): n = len(self.versions.get('commits_behind') or []); return 'Update ready', '%s is out%s.' % (self.versions.get('remote_version', 'A new version'), ', %d changes' % n if n > 1 else '')
        return 'Up to date', 'Also shown in the update list of Mainsail or Fluidd.'
    def update_now(self):
        async def work():
            await self.announce('Updating', 'Downloading the new version. The screen comes back by itself.', 60)
            try: await self.web.post('/machine/update/client?name=blueprint')
            except Closed: pass   # it restarts us
            except Refused as e: self.home(); self.fail(e)
        self.spawn(work())

    # ---- files and pictures ----
    def want_meta(self, path):
        m = self.P.meta.get(path)
        if m is None and path and path not in self.asked:
            self.asked.add(path)
            async def get():
                try: self.P.meta[path] = await self.web.get('/server/files/metadata?filename=' + quote(path)); self.touch()
                except (Closed, Refused): self.P.meta[path] = {}
            self.spawn(get())
        return m or {}

    def photo(self, path, w, h, x, y):
        k = (path, w, h, x, y); m = self.want_meta(path)
        if k in self.photos: return self.photos[k]
        th = sorted(m.get('thumbnails') or [], key=lambda t: t['width'])
        if th and ('p', k) not in self.asked:
            self.asked.add(('p', k)); t = next((t for t in th if t['width'] >= 200), th[-1])
            async def get():
                try:
                    raw = await self.web.get('/server/files/gcodes/' + quote(os.path.join(os.path.dirname(path), t['relative_path'])), raw=True); pic = await self.loop.run_in_executor(None, blueprint_photo, raw, w, h, x, y)
                    if len(self.photos) > 24: self.photos.pop(next(iter(self.photos)))
                    self.photos[k] = pic
                except Exception as e: log.info('preview of %s: %s', path, e)
                self.asked.discard(('p', k)) if k in self.photos else None; self.touch()
            self.spawn(get())
        return None

    def history(self, path): return self.hist.get(path)

    async def load_files(self):
        try:
            f = await self.web.get('/server/files/list?root=gcodes'); self.P.files = sorted(f, key=lambda x: -x['modified']); self.touch()
            h = await self.web.get('/server/history/list?limit=200&order=asc'); self.hist = {j['filename']: j['total_duration'] for j in h['jobs'] if j['status'] == 'completed'}
            self.P.totals = (await self.web.get('/server/history/totals'))['job_totals']
        except (Closed, Refused, KeyError) as e: log.info('files: %s', e)

    async def local_file(self, path):
        real = self.P.g('virtual_sdcard', 'file_path', '')
        if real and os.path.exists(real): return real
        dest = os.path.join(tempfile.gettempdir(), 'blueprint-' + base64.urlsafe_b64encode(path.encode()).decode()[-60:] + '.gcode'); size = self.P.g('virtual_sdcard', 'file_size')
        if not (os.path.exists(dest) and os.path.getsize(dest) == size): await self.web.get('/server/files/gcodes/' + quote(path), raw=True, dest=dest)
        return dest

    async def follow_part(self):
        """Keeps the drawing level with the print."""
        while True:
            await asyncio.sleep(2)
            try:
                P, w = self.P, self.part
                if P.job in ('printing', 'paused') and P.file:
                    if w.state == 'none' or getattr(w, 'name', None) != P.file:
                        w.name = P.file; path = await self.local_file(P.file); w.start(path); w.name = P.file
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
            if self.P.link != 'offline' or self.web:
                try: r = await self.web.get('/machine/proc_stats'); self.P.pi = {k: r.get(k) for k in ('cpu_temp', 'throttled_state', 'system_uptime', 'system_memory')}
                except (Closed, Refused): pass
                if not self.P.active or self.P.files is None: await self.load_files()
                if self.versions is None or time.time() - self.asked_updates > 3600: self.asked_updates = time.time(); await self.look_for_update()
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
                if d.ANSWER in self.heard: self.heard = b''; self.answers = True; self.silent = 0; self.next_piece(self.piece)
            # A screen that never answers gets time to draw instead
            if 'idle' in p and not self.answers: self.loop.call_later(max(0, self.last_send + self.size / 3000 - time.time()), self.next_piece, self.piece)

    def repaint(self): self.painter.reset(); self.light = None; self.touch()
    def free(self): self.line = []; self.piece += 1; self.idle = True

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
                r = await self.k.call('objects/subscribe', {'objects': WATCH, 'response_template': {'m': 'st'}}); self.P.s = {}; self.P.merge(r['status']); self.P.link = 'ready'; await self.k.call('gcode/subscribe_output', {'response_template': {'m': 'out'}}); await self.relay_on(); self.sync(); self.touch(); log.info('connected')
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
        if job in ('printing', 'paused'):
            self.want_meta(P.file); self.was['snap'] = {'file': P.file, 'dur': P.g('print_stats', 'print_duration'), 'mm': P.g('print_stats', 'filament_used'), 'g': (P.meta.get(P.file) or {}).get('filament_weight_total')}
            if old not in ('printing', 'paused'): self.nudge = 0; self.wake(); self.home()
            elif job != old and job == 'paused': self.wake(); self.home(); self.beep(120)
        elif old in ('printing', 'paused'):
            self.wake(); snap = self.was.get('snap'); self.stack = [S.Menu(self)]
            if job == 'complete' and snap:
                self.stack.append(S.Finished(self, snap)); self.beep(300)
                async def last():
                    if await self.loop.run_in_executor(None, self.part.advance, 0, True): self.touch()
                self.spawn(last())
            elif job == 'error': self.notice('Print stopped', P.g('print_stats', 'message', '')[:150] or 'Klipper stopped the print.')
            self.touch()
        mp = bool(P.g('manual_probe', 'is_active', False))
        if mp != self.was.get('mp', False):
            self.was['mp'] = mp
            if mp: self.wake(); self.stack = [s for s in self.stack if type(s) is not S.Working]; self.go(S.ZOffset(self))
            else: self.stack = [s for s in self.stack if type(s) is not S.ZOffset] or [S.Menu(self)]; self.touch()
        dry = P.drying() is not None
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
            return
        if self.conf['knob_reversed']: turn = -turn
        if turn: self.turn(turn)
        if presses and down: self.down_at, self.held = now, False; self.loop.call_later(HOLD, self.maybe_hold, now)
        elif presses and not down: self.press()
        elif not down and self.down_at: self.down_at = None; not self.held and self.press()

    def maybe_hold(self, t):
        if self.down_at == t: self.held = True; self.down_at = None; self.hold()

    def turn(self, n):
        s = self.top; gap = time.time() - self.last_turn; self.last_turn = time.time()
        if s.turn(n): return
        ids = [t[0] for t in s.targets] if hasattr(s, 'targets') else []; cur = next((t for t in getattr(s, 'targets', []) if t[0] == s.sel), None)
        if s.editing and cur and cur[2]:
            e = cur[2]; k = 5 if gap < .045 and (e.hi - e.lo) / e.step > 30 else 1; v = self.value + n * k * e.step; v = round(v / e.step) * e.step if k > 1 else v; self.value = round(min(e.hi, max(e.lo, v)), 4)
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
                else: self.value = self.before = e.get(); s.editing = True
            elif cur[1]: cur[1]()
        except Exception: log.exception('press on %s', s.name())
        self.touch()

    def hold(self):
        s = self.top; self.beep(40)
        if s.editing:
            cur = next((t for t in s.targets if t[0] == s.sel), None); s.editing = False
            if cur and cur[2] and cur[2].live and type(s) is not S.Move: self.value = self.before; cur[2].set(self.before)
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
        if self.sleeping or P.link != 'ready' or P.g('manual_probe', 'is_active', False) or self.busy and not P.active or P.job == 'paused' or type(self.top) in (S.Finished, S.Feed): return
        m = self.conf['sleep_print' if P.active else 'sleep_dry' if P.drying() else 'sleep_idle']
        if m and time.time() - self.last_input > m * 60: self.sleep()

    # ---- drawing ----
    def page(self):
        s = self.night if self.sleeping else self.top; n = s.name()
        if getattr(s, 'last_name', n) != n: s.sel = None; s.editing = False   # new buttons: start on the first, safe one
        s.last_name = n
        for _ in range(3):
            p = Page(s.night); p.sel = s.sel; p.editing = s.editing; s.draw(p); ids = [t[0] for t in p.targets]
            if s.sel is None or ids and s.sel not in ids: s.sel = (p.start if p.start in ids else ids[0]) if ids else None; s.editing = False
            s.targets = p.targets
            if p.sel == s.sel or not ids: break
        return s, p

    async def send(self, data):
        self.sent += len(data)
        if self.panel: self.panel.feed(data); return
        self.idle = False; self.line = d.pieces(data); await self.put()

    async def put(self):
        """The screen can hold about 4000 bytes that it has not drawn yet, and loses what comes on top of that without a word.
        So every piece ends with a question, and the next one waits for the answer."""
        b = self.line.pop(0) + d.HELLO; self.piece += 1; self.size = len(b); self.last_send = time.time()
        try: await self.k.call('blueprint_lcd/send', {'data': base64.b64encode(b).decode()})
        except (Closed, Refused) as e: log.info('send: %s', e); self.painter.reset(); self.free(); await asyncio.sleep(.5)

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
                if time.time() - self.last_send < (2.5 + self.size / 500 if self.answers else 15): continue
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
    rows = [('Mainboard chip', 'ok' if mcu == 'stm32f103xe' else 'needed', 'This board has a %s. The relay firmware is made for the STM32F103.' % mcu), ('Screen relay', 'ok' if 'blueprint_lcd' in P.cfg else 'needed', 'Add [blueprint_lcd] to printer.cfg. install.sh does it for you.')] + P.setup(ver)
    for n, s, how in rows: print('  %-22s %s' % (n, {'ok': 'on', 'needed': 'NEEDED.  ', 'optional': 'not set up.  '}[s] + ('' if s == 'ok' else how)))
    bad = [n for n, s, _ in rows if s == 'needed']; print('\n' + ('Still needed: ' + ', '.join(bad) + '.' if bad else 'The basics are in place. Whatever is not set up is left out on the screen.')); return 1 if bad else 0


def cli():
    a = argparse.ArgumentParser(prog='blueprint', description=__doc__); a.add_argument('-c', '--config', default='~/printer_data/config/blueprint.conf'); a.add_argument('--preview', metavar='PRINTER', help='show the interface in a browser, connected to this printer, without changing anything on it'); a.add_argument('--control', action='store_true', help='with --preview: let it control the printer'); a.add_argument('--port', type=int, default=8272); a.add_argument('--knob', metavar='STEPS', help='turn the knob of the running screen: "turn 1, press, hold, wait 0.5, where"'); a.add_argument('--check', nargs='?', const='', metavar='PRINTER', help='list what this printer offers the screen and what to add for the rest'); a.add_argument('-v', action='store_true'); o = a.parse_args()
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
    if o.preview: from .panel import Panel; panel = Panel(); h = o.preview.replace('http://', '').strip('/').split(':')[0]; cfg['klipper'] = 'ws://%s:7125/klippysocket' % h; cfg['moonraker'] = 'http://%s:7125' % h; state = None
    async def go():
        app = App(cfg, state, bool(o.preview) and not o.control, panel)
        if panel: from .viewer import serve; await serve(app, o.port); app.address = cfg['moonraker'][7:].split(':')[0]
        await app.main()
    try: asyncio.run(go())
    except KeyboardInterrupt: pass


if __name__ == '__main__': cli()
