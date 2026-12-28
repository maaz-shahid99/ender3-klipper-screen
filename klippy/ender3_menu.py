# Text menu for the stock 128x64 knob screen of the Ender 3, 3 Pro and others
#
# Klipper's own [display] drives the screen and the knob. This replaces its menu
# and start page with one that offers what the Ender 3 V2 screen program does:
# printing, live tuning, filament, levelling, macros, and a Cancel that works
# while homing, probing and warming up. No special mainboard firmware is needed.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging, os, re, shutil, socket, textwrap, threading, time
from .display import menu as M
from .blueprint_lcd import BlueprintLCD, CANCELLED

WIDTH = 15           # letters in a line, after the cursor
HIDDEN = ('start_print end_print pause resume cancel_print prime_line'
          ' set_pause_next_layer set_pause_at_layer set_print_stats_info')
PROBES = ('probe', 'bltouch', 'smart_effector', 'load_cell_probe')
SAVE, BACK = 'SAVE_GCODE_STATE NAME=_e3\n', '\nRESTORE_GCODE_STATE NAME=_e3'

def clean(text):
    return str(text).encode('ascii', 'replace').decode().replace('~', '-')

def hm(seconds):
    m = int(max(0, seconds) // 60)
    return '%dh%02dm' % (m // 60, m % 60) if m >= 60 else '%dm' % m

def value(x):
    return x() if callable(x) else x


class Item(M.MenuCommand):
    """One line. text, do and when may be functions."""
    def __init__(self, ui, text, do=None, when=True):
        self.text, self.do, self.when = text, do, when
        super(Item, self).__init__(ui.menu, None, name='', gcode=self._go)
    def _go(self, element, context):
        if self.do is not None:
            self.do()
        return ''
    def _render_name(self):
        return clean(value(self.text))
    def is_enabled(self):
        return bool(value(self.when))


class Value(M.MenuInput):
    """A line with a number. Press, turn, press again to keep; hold to undo.
    With live, the printer follows while the knob turns."""
    def __init__(self, ui, text, get, put, lo, hi, step=1., live=False,
                 fast=False, when=True, ready=None):
        self.text, self.get, self.put, self.lo, self.hi = text, get, put, lo, hi
        self.step, self.live, self.fast = step, live, fast
        self.when, self.ready = when, ready
        self.sent = self.start = None
        super(Value, self).__init__(ui.menu, None, name='', gcode=self._go,
                                    realtime=live)
    def _go(self, element, context):
        v = self._input_value
        if v is not None and v != self.sent:
            self.sent = v
            self.put(v)
        return ''
    def _render_name(self):
        v = self._input_value
        return clean(self.text % (self._now() if v is None else v))
    def _now(self):
        return float(self.get())
    def _eval_value(self, context):
        return self._now()
    def _eval_min(self, context):
        return float(value(self.lo))
    def _eval_max(self, context):
        return float(value(self.hi))
    def _get_input_step(self, fast_rate=False):
        return value(self.step) * (10. if fast_rate and self.fast else 1.)
    def is_enabled(self):
        return bool(value(self.when))
    def start_editing(self):
        if self.ready is not None and not self.ready():
            return
        super(Value, self).start_editing()
        self.sent = self.start = self._input_value
    def undo(self):
        if self.live and self.sent != self.start:
            self.put(self.start)
        self.stop_editing()


class Page(M.MenuList):
    def __init__(self, ui, text, build, first=1, back='< Back', when=True,
                 leave=None):
        self.text, self.build, self.first, self.when = text, build, first, when
        self.fresh = True
        super(Page, self).__init__(ui.menu, None, name='')
        self._itemBack = Item(ui, back, ui.menu.back) if back else None
        if leave is not None:
            self._scripts['leave'] = lambda element, context: leave() or ''
    def _render_name(self):
        return clean(value(self.text))
    def is_enabled(self):
        return bool(value(self.when))
    def _populate(self):
        self.fresh = True
        self._viewport_top = 0
        for item in ([self._itemBack] if self._itemBack else []) + self.build():
            self.insert_item(item)
    def init_selection(self):
        # Coming back from a page below: stay where the knob was
        n = self.first if self.fresh or self.selected is None else self.selected
        self.fresh = False
        self.select_at(max(0, min(n, len(self) - 1)))


class Ask:
    """Stands in for a request from outside, to use the relay's Cancel."""
    def __init__(self, error, heaters, mesh):
        self.error, self.heaters, self.mesh = error, heaters, mesh
    def get_dict(self, name, default=None):
        return self.heaters
    def get_str(self, name, default=None):
        return self.mesh
    def send(self, answer):
        pass


class Ender3Menu(BlueprintLCD):
    # Only the Cancel part of BlueprintLCD is used, not its screen relay
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.cancel = self.stopped = self.usable = False
        self.depth, self.modes = 0, None
        if config.has_section('blueprint_lcd'):
            raise config.error("[blueprint_lcd] is for the colour screen of the"
                               " Ender 3 V2. Remove it or [ender3_menu]")
        self.presets = []
        for line in config.get('presets', 'PLA 210 60, PETG 235 75').split(','):
            try:
                name, nozzle, bed = line.split()
                self.presets.append((name, int(nozzle), int(bed)))
            except ValueError:
                raise config.error("ender3_menu presets: write name, nozzle and"
                                   " bed, like: PLA 210 60, PETG 235 75")
        self.load_temp = config.getint('load_temp', 200, minval=150, maxval=300)
        self.load_mm = config.getint('load_mm', 450, minval=60, maxval=1500)
        self.level_bed = config.getint('level_bed', 60, minval=0, maxval=110)
        self.screw_ok = config.getint('screw_ok', 3, minval=0, maxval=30)
        self.hidden = config.get('macros_hide', HIDDEN).lower().split()
        self.queue, self.working, self.title, self.word = [], False, '', ''
        self.before, self.heard, self.files = ({}, ''), [], {}
        self.page_working = self.feeding = None
        self.fed, self.changed, self.cfg = 0, 0., {}
        self.old_map, self.goal = '', None
        self.jog, self.nudge, self.paper = 10., .01, .05
        self.push_mm, self.dry_temp, self.dry_hours = 10., 45., 4.
        self.display = self.printer.load_object(config, 'display')
        self.menu = self.display.menu
        self.menu.root = Page(self, 'Main', self.main, back='< Close')
        self.menu._click_callback = self._click
        if config.getsection('display').get('display_group', None) is None:
            self.display.show_data_group = Start(self)
        self.printer.register_event_handler('klippy:ready', self._start)

    def _start(self):
        self.cfg = self.printer.lookup_object('configfile').get_status(
            self.reactor.monotonic())['settings']
        self.gcode.register_output_handler(self._hear)
        self._ready()   # from here on, homing and macros can be cancelled

    def _hear(self, msg):
        self.heard = self.heard[-30:] + [msg]

    # ---- what the printer says ----
    def get(self, name, key, default=0.):
        o = self.printer.lookup_object(name, None)
        if o is None:
            return default
        v = o.get_status(self.reactor.monotonic()).get(key, default)
        return default if v is None else v
    def has(self, name):
        return name in self.cfg
    def command(self, name):
        return name in self.gcode.ready_gcode_handlers
    def macro(self, name, *params):
        for k, v in self.cfg.items():
            if k.lower() == 'gcode_macro ' + name.lower():
                body = str(v.get('gcode', '')).lower()
                return all('params.' + p.lower() in body for p in params)
        return False
    @property
    def job(self):
        return self.get('print_stats', 'state', 'standby')
    def active(self):
        return self.job in ('printing', 'paused')
    def busy(self):
        return self.gcode.get_mutex().test() and not self._printing()
    def probe(self):
        return any(k in PROBES or k.startswith('probe_eddy_current ')
                   for k in self.cfg)
    def testing(self):
        return bool(self.get('manual_probe', 'is_active', False))
    def homed(self, axes='xyz'):
        return all(a in self.get('toolhead', 'homed_axes', '') for a in axes)
    def top_temp(self, heater):
        top = 300 if heater == 'extruder' else 120
        return min(self.cfg.get(heater, {}).get('max_temp', top) - 5, top)
    def longest(self):
        return max(5., min(100., self.cfg.get('extruder', {}).get(
            'max_extrude_only_distance', 50.)))
    def low_melt(self):
        return max(150., self.cfg.get('extruder', {}).get('min_extrude_temp',
                                                          170.) + 15.)
    def drying(self):
        base = self.cfg.get('idle_timeout', {}).get('timeout', 600.)
        return (self.macro('STOP_DRYING') and not self.active()
                and self.get('idle_timeout', 'idle_timeout', base) > base + 60.
                and 30. <= self.get('heater_bed', 'target') <= 80.)
    def middle(self):
        lo = self.get('toolhead', 'axis_minimum', (0., 0.))
        hi = self.get('toolhead', 'axis_maximum', (235., 235.))
        return [(max(0., lo[i]) + hi[i]) / 2. for i in (0, 1)]

    # ---- pages and commands ----
    def show(self, page):
        """Put a page up, also when the menu is closed."""
        self.changed = self.reactor.monotonic()
        if not self.menu.running:
            self.menu.begin(self.changed)
        top = self.menu.stack_peek()
        if top.is_editing():
            top.stop_editing()
        self.menu.push_container(page)
        self.display.request_redraw()

    def lines(self, text):
        return [Item(self, l) for l in textwrap.wrap(clean(text), WIDTH)]

    def notice(self, text):
        self.show(Page(self, '', lambda: self.lines(text)))

    def ask(self, question, yes, do, no='No, go back'):
        """The knob starts on the safe answer."""
        lines = self.lines(question)
        def go():
            self.menu.back()
            do()
        self.show(Page(self, '', lambda: lines + [
            Item(self, no, self.menu.back), Item(self, yes, go)],
            first=len(lines), back=None))

    def _click(self, eventtime, event):
        menu = self.menu
        if not menu.is_running():
            return menu.begin(eventtime)
        if eventtime < self.changed + .7:
            return   # meant for the page that was there before
        item = menu.stack_peek().selected_item()
        if event == 'long_click':
            if isinstance(item, Value) and item.is_editing():
                return item.undo()
            return menu.back()
        menu.press(event)

    def idle(self, do):
        """For everything that moves the printer: not in a print, not twice."""
        def go():
            if self._printing():
                self.notice('A print is running. This has to wait.')
            elif self.testing():
                self.notice('Finish the paper test first.')
            elif self.busy() or self.working or self.feeding:
                self.notice('The printer is still busy.')
            else:
                do()
        return go

    def run(self, script, title='', then=None):
        """Commands for the printer. With a title, a page with Cancel is shown
        until they have ended."""
        self.queue.append((script, title, then))
        if not self.working:
            self.working = True
            self.reactor.register_callback(self._work)
        if title:
            self.title = title
            self.page_working = Page(self, '', lambda: [
                Item(self, lambda: self.title), Item(self, 'Cancel', self.end),
                Item(self, 'Emergency stop', self.emergency)], back=None)
            self.show(self.page_working)

    def _work(self, eventtime):
        try:
            while self.queue:
                script, title, then = self.queue.pop(0)
                failed = None
                self.heard = []
                self.before = self._targets()
                try:
                    self.gcode.run_script(script)
                except self.printer.command_error as e:
                    self.queue, failed = [], str(e)
                if title:
                    self._close_working()
                if failed is not None:
                    self.word = ''
                    if CANCELLED not in failed:
                        self.notice(failed)
                elif then is not None:
                    then()
        except Exception:
            # The screen is never worth a print
            logging.exception("ender3_menu: error after a command")
            self.queue = []
        finally:
            self.working, self.word = False, ''
            self.goal = None

    def _targets(self):
        return ({h: self.get(h, 'target') for h in ('extruder', 'heater_bed')
                 if self.has(h)}, self.get('bed_mesh', 'profile_name', ''))

    def _close_working(self):
        page, self.page_working = self.page_working, None
        while page in self.menu.menustack:
            self.menu.stack_pop()
        self.changed = self.reactor.monotonic()
        self.display.request_redraw()

    def end(self):
        """End homing, probing, warming up or a macro. No emergency stop."""
        self.title = 'Cancelling...'
        self.queue = []
        heaters, mesh = self.before if self.working else ({}, '')
        def work(eventtime):
            try:
                self._wh_cancel(Ask(self.printer.command_error, heaters, mesh))
            except self.printer.command_error as e:
                logging.info("ender3_menu: cancel: %s", e)
        self.reactor.register_callback(work)

    def emergency(self):
        self.ask('Stop at once? Then restart.', 'Yes, stop',
                 lambda: self.printer.invoke_shutdown('Stopped on the screen'))

    # ---- main page ----
    def main(self):
        no = lambda: not self.active()
        P = lambda text, build, when=no: Page(self, text, build, when=when)
        return [
            Item(self, 'Cancel action', self.end,
                 lambda: self.busy() and not self.testing()),
            Item(self, 'Paper test', self.paper_page, self.testing),
            Item(self, self._pause_text, self.pause, self.active),
            P('Tune', self.tune, self.active),
            P('Print', self.file_list,
              lambda: no() and self.has('virtual_sdcard')),
            Item(self, 'Print again', self.again, lambda: self.job in (
                'complete', 'cancelled', 'error')
                and self.get('print_stats', 'filename', '')),
            P('Filament', self.filament, lambda: self.job != 'printing'),
            P('Preheat', self.preheat),
            P('Move', self.move_page),
            P('Level', self.level),
            Item(self, 'Cancel print', self.cancel_print, self.active),
            P('Macros', self.macros),
            Item(self, 'Save settings', self.idle(self.save), lambda: no()
                 and self.get('configfile', 'save_config_pending', False)),
            P('System', self.system, True)]

    def save(self):
        self.ask('Save? Restarts Klipper.', 'Yes, save',
                 lambda: self.run('SAVE_CONFIG', 'Saving...'), 'Not now')
    def save_if_changed(self):
        if self.get('configfile', 'save_config_pending', False):
            self.save()

    # ---- printing ----
    def _pause_text(self):
        return self.word or ('Resume' if self.job == 'paused' else 'Pause')
    def pause(self):
        if self.word:
            return   # a second press must not turn it around
        go = self.job == 'paused'
        if go and (self.busy() or self.feeding):
            return self.notice('The printer is still busy.')
        self.word = 'Resuming...' if go else 'Pausing...'
        names = ('RESUME', 'M24') if go else ('PAUSE', 'M25')
        self.run(names[0] if self.command(names[0]) else names[1])

    def cancel_print(self):
        def go():
            if not self.active():
                return
            s = 'CANCEL_PRINT' if self.command('CANCEL_PRINT') else \
                'M25\nSDCARD_RESET_FILE'
            if not self.macro('CANCEL_PRINT'):
                # Klipper's own command leaves the heaters on
                s += '\nTURN_OFF_HEATERS\nM107'
            self.word = 'Cancelling...'
            self.run(s)
            self.menu.exit(True)
        self.ask("Cancel print? No way back.", 'Yes, cancel', go)

    def file_list(self):
        sd = self.printer.lookup_object('virtual_sdcard')
        def age(name):
            try:
                return -os.path.getmtime(os.path.join(sd.sdcard_dirname, name))
            except OSError:
                return 0
        try:
            names = sorted((f[0] for f in sd.get_file_list(True)
                            if not os.path.basename(f[0]).startswith('.')),
                           key=age)
        except Exception:
            logging.exception("ender3_menu: file list")
            return self.lines("Files can't be read.")
        return [Page(self, os.path.splitext(os.path.basename(n))[0],
                     lambda n=n: self.file_page(n)) for n in names[:200]] \
            or self.lines('No files yet.')

    def file_page(self, name):
        info = self.about(name)
        return [Item(self, 'Print it', self.idle(lambda: self.start(name))),
                Item(self, os.path.basename(name)),
                Item(self, lambda: 'Time ' + hm(info['time'])
                     if 'time' in info else 'Time not known'),
                Item(self, lambda: 'Weight %.0f g' % info['grams']
                     if 'grams' in info else 'Length %.1f m' % info['metres']
                     if 'metres' in info else 'Weight not known')]

    def about(self, name):
        """Time and filament, as written by the slicer. Read in a thread: a slow
        card must never hold up Klipper."""
        sd = self.printer.lookup_object('virtual_sdcard')
        path = os.path.join(sd.sdcard_dirname, name)
        if path not in self.files:
            if len(self.files) > 50:
                self.files = {}
            self.files[path] = {}
            threading.Thread(target=self._read, args=(path, self.files[path]),
                             daemon=True).start()
        return self.files[path]

    @staticmethod
    def _read(path, info):
        try:
            with open(path, 'rb') as f:
                text = f.read(32768)
                f.seek(max(0, os.path.getsize(path) - 65536))
                text = (text + b'\n' + f.read()).decode('latin-1')
            m = (re.search(r';\s*estimated printing time \(normal mode\)\s*=\s*'
                           r'([\d dhms]+)', text)
                 or re.search(r'total estimated time\s*[:=]\s*([\d dhms]+)',
                              text))
            if m:
                unit = {'d': 86400, 'h': 3600, 'm': 60, 's': 1}
                info['time'] = sum(int(n) * unit[u] for n, u in
                                   re.findall(r'(\d+)\s*([dhms])', m.group(1)))
            else:
                m = re.search(r'^;TIME:(\d+)', text, re.M)
                if m:
                    info['time'] = int(m.group(1))
            m = re.search(r'filament used \[g\]\s*=\s*([\d.]+)', text)
            if m:
                info['grams'] = float(m.group(1))
            m = re.search(r'^;Filament used:\s*([\d.]+)\s*m', text, re.M)
            if m:
                info['metres'] = float(m.group(1))
        except Exception:
            logging.info("ender3_menu: can't read %s", path)

    def start(self, name):
        if re.search(r'["\\;#*\n]', name):
            # Klipper reads these as the end of a command
            return self.notice('Rename the file: no " \\ ; # or * please.')
        self.run('SDCARD_PRINT_FILE FILENAME="%s"' % name)
        self.menu.exit(True)

    def again(self):
        name = self.get('print_stats', 'filename', '')
        self.idle(lambda: self.ask('Bed clear? ' + os.path.basename(name)[:WIDTH],
                                   'Yes, print', lambda: self.start(name)))()

    # ---- live tuning ----
    def heat(self, heater, target):
        self.run('SET_HEATER_TEMPERATURE HEATER=%s TARGET=%d' % (heater, target))
    def heater(self, text, heater, lo):
        return Value(self, text, lambda: self.get(heater, 'target'),
                     lambda v: self.heat(heater, v), lo,
                     lambda: self.top_temp(heater), 1., fast=True,
                     when=self.has(heater))
    def fan(self):
        return Value(self, 'Fan %.0f%%', lambda: self.get('fan', 'speed') * 100.,
                     lambda v: self.run('M106 S%d' % round(v * 2.55)), 0, 100, 5,
                     live=True, when=self.has('fan'))
    def tune(self):
        z = self.height
        return [
            Value(self, 'Speed %.0f%%',
                  lambda: self.get('gcode_move', 'speed_factor', 1.) * 100.,
                  lambda v: self.run('M220 S%d' % round(v)), 50, 150, live=True),
            Value(self, 'Flow %.0f%%',
                  lambda: self.get('gcode_move', 'extrude_factor', 1.) * 100.,
                  lambda v: self.run('M221 S%d' % round(v)), 80, 120, live=True),
            self.fan(),
            self.heater('Nozzle %.0f', 'extruder', 150),
            self.heater('Bed %.0f', 'heater_bed', 0),
            Page(self, lambda: 'Height %.3f' % z(), self.nudge_page),
            Page(self, 'More', self.more)]

    def height(self):
        # In a print a command waits for its turn: count from where it will be
        if self.working and self.goal is not None:
            return self.goal
        return self.get('gcode_move', 'homing_origin', (0, 0, 0))[2]
    def nudge_page(self):
        z = self.height
        first = z()
        def move(by):
            new = round(z() + by, 4)
            if abs(new) > .5 and abs(new) > abs(z()):
                return self.notice('Over 0.5 mm. Do the paper test instead.')
            put(new)
        def put(new):
            self.goal = new
            self.run('SET_GCODE_OFFSET Z=%.4f MOVE=%d' % (new, self.homed('z')))
        def step():
            s = [.005, .01, .025, .05]
            self.nudge = s[(s.index(self.nudge) + 1) % len(s)]
        return [Item(self, 'Closer', lambda: move(-self.nudge)),
                Item(self, 'Farther', lambda: move(self.nudge)),
                Item(self, lambda: 'Now %.3f' % z()),
                Item(self, lambda: 'Step %g mm' % self.nudge, step),
                Item(self, 'Undo', lambda: put(first)),
                Item(self, 'Save height', self.idle(self.save_nudge),
                     lambda: not self.active())]
    def save_nudge(self):
        name = 'Z_OFFSET_APPLY_PROBE' if self.probe() else \
            'Z_OFFSET_APPLY_ENDSTOP'
        if not self.command(name):
            return self.notice("This printer can't store it.")
        self.run(name, then=self.save_if_changed)

    def more(self):
        lim = lambda k, d: self.cfg.get('printer', {}).get(k, d)
        r = self.has('firmware_retraction')
        return [
            Value(self, 'Pr.adv. %.3f',
                  lambda: self.get('extruder', 'pressure_advance'),
                  lambda v: self.run('SET_PRESSURE_ADVANCE ADVANCE=%.3f' % v),
                  0, 1.5, .005, fast=True),
            Value(self, 'Accel %.0f', lambda: self.get('toolhead', 'max_accel'),
                  lambda v: self.run('SET_VELOCITY_LIMIT ACCEL=%d' % v),
                  100, lim('max_accel', 3000), 100),
            Value(self, 'Max %.0f mm/s',
                  lambda: self.get('toolhead', 'max_velocity'),
                  lambda v: self.run('SET_VELOCITY_LIMIT VELOCITY=%d' % v),
                  10, lim('max_velocity', 300), 10),
            Value(self, 'Retract %.1f',
                  lambda: self.get('firmware_retraction', 'retract_length'),
                  lambda v: self.run('SET_RETRACTION RETRACT_LENGTH=%.2f' % v),
                  0, 8, .1, when=r),
            Value(self, 'Retr. %.0f mm/s',
                  lambda: self.get('firmware_retraction', 'retract_speed'),
                  lambda v: self.run('SET_RETRACTION RETRACT_SPEED=%d'
                                     ' UNRETRACT_SPEED=%d' % (v, v)),
                  5, 60, when=r)]

    # ---- filament ----
    def filament(self):
        no = lambda: not self.active()
        return [
            Item(self, 'Load', lambda: self.feed_ask(1)),
            Item(self, 'Unload', lambda: self.feed_ask(-1)),
            Page(self, 'Push or pull', self.push_page),
            Item(self, 'Purge line', self.idle(lambda: self.ask(
                'Bed clear? Draws one line.', 'Yes, draw', lambda: self.run(
                    'PURGE_LINE TEMP=%d' % self.load_temp, 'Purge line'))),
                lambda: no() and self.macro('PURGE_LINE', 'TEMP')),
            Item(self, 'Stop drying', lambda: self.run('STOP_DRYING'),
                 self.drying),
            Page(self, 'Dry', self.dry_page, when=lambda: no()
                 and self.macro('DRY_FILAMENT', 'TEMP', 'HOURS')
                 and not self.drying())]

    def feed_ask(self, way):
        def go():
            if self.job == 'printing' or self.busy() or self.feeding:
                return self.notice('The printer is still busy.')
            self.feed(way)
        self.ask('Filament in up to the gear?' if way > 0 else
                 'Pull the filament out?', 'Start, %d C' % max(
                     self.load_temp, self.get('extruder', 'target')), go)

    def feed(self, way):
        """In short steps, so that Stop works at any moment."""
        was, job, total = self.get('extruder', 'target'), self.job, self.load_mm
        me = self.feeding = object()
        self.fed, state = 0, ['Heating']
        if was < self.load_temp:
            self.heat('extruder', self.load_temp)
        mine = lambda: self.feeding is me and self.job == job
        def leave():
            if self.feeding is me:
                self.feeding = None
            state[0] = 'Stopped'
            if self.job == job and self.get('extruder', 'target') > was:
                self.heat('extruder', was)
        def text():
            if state[0] == 'Heating':
                return 'Heating %d' % self.get('extruder', 'temperature')
            return '%s %d mm' % (state[0], self.fed)
        def work(eventtime):
            most = self.longest()
            if way > 0:
                steps = [(20, 1500)] * ((total - 60) // 20) + [(10, 300)] * 6
            else:
                steps = [(8, 180)] + [(-25, 2400)] * 2
                steps += [(-20, 1500)] * ((total - 50) // 20)
            try:
                while mine() and (self.get('extruder', 'temperature')
                                  < max(150., self.get('extruder', 'target') - 3.)):
                    self.reactor.pause(self.reactor.monotonic() + .3)
                for mm, speed in steps:
                    left = abs(mm)
                    while left > 0 and mine():
                        n = min(left, most)
                        left -= n
                        state[0] = 'Loading' if way > 0 else 'Unloading'
                        self.gcode.run_script(SAVE + 'M83\nG1 E%.1f F%d\nM400' % (
                            n if mm > 0 else -n, speed) + BACK)
                        if mm != 8:
                            self.fed += n
                if mine():
                    state[0] = 'Done,'
            except self.printer.command_error as e:
                if mine():
                    self.notice(str(e))
            except Exception:
                logging.exception("ender3_menu: filament")
            if self.feeding is me:
                self.feeding = None
        self.show(Page(self, '', lambda: [
            Item(self, text), Item(self, lambda: 'Close' if state[0] in
                                   ('Done,', 'Stopped') else 'Stop',
                                   self.menu.back)], back=None, leave=leave))
        self.reactor.register_callback(work)

    def push_page(self):
        def push(way):
            if self.job == 'printing' or self.busy() or self.feeding:
                return self.notice('The printer is still busy.')
            if (self.get('extruder', 'temperature') < self.low_melt()
                    or not self.get('extruder', 'can_extrude', False)):
                return self.notice('Too cold. Set Nozzle below and wait.')
            self.run(SAVE + 'M83\nG1 E%.1f F300' % (
                way * min(self.push_mm, self.longest())) + BACK)
        def length(v):
            self.push_mm = v
        return [Item(self, 'Push', lambda: push(1)),
                Item(self, 'Pull', lambda: push(-1)),
                Value(self, 'Length %.0f mm', lambda: self.push_mm, length, 5,
                      self.longest, 5),
                self.heater('Nozzle %.0f', 'extruder', 0),
                Item(self, lambda: 'Is %d C now' % self.get('extruder',
                                                            'temperature'))]

    def dry_page(self):
        def temp(v): self.dry_temp = v
        def hours(v): self.dry_hours = v
        def start():
            self.run('DRY_FILAMENT TEMP=%d HOURS=%d' % (
                self.dry_temp, self.dry_hours), then=lambda: self.notice(
                'Drying. The bed goes off by itself.'))
            self.menu.back()
        return [Value(self, 'Bed %.0f', lambda: self.dry_temp, temp, 35,
                      min(75, self.top_temp('heater_bed'))),
                Value(self, 'Hours %.0f', lambda: self.dry_hours, hours, 1, 12),
                Item(self, 'Start', self.idle(start))]

    # ---- heat and move ----
    def preheat(self):
        def both(nozzle, bed):
            s = 'STOP_DRYING\n' if self.drying() else ''
            for h, t in (('extruder', nozzle), ('heater_bed', bed)):
                if self.has(h):
                    s += 'SET_HEATER_TEMPERATURE HEATER=%s TARGET=%d\n' % (
                        h, min(t, self.top_temp(h)))
            self.run(s.strip())
        return [Item(self, '%s %d/%d' % p, lambda p=p: both(p[1], p[2]))
                for p in self.presets] + [
            Item(self, 'Cool down', lambda: both(0, 0)),
            self.heater('Nozzle %.0f', 'extruder', 0),
            self.heater('Bed %.0f', 'heater_bed', 0), self.fan()]

    def move_page(self):
        pos = lambda i: self.get('gcode_move', 'gcode_position', (0,) * 4)[i]
        def limit(i, key):
            shift = self.get('gcode_move', 'position', (0,) * 4)[i] - pos(i)
            return self.get('toolhead', key, (0,) * 4)[i] - shift
        def ready(axis):
            ok = []
            self.idle(lambda: ok.append(1))()
            if not ok:
                return False
            if self.homed(axis):
                return True
            self.ask('Home first?', 'Yes, home',
                     lambda: self.run('G28', 'Homing'))
            return False
        def step():
            s = [.1, 1., 10., 50.]
            self.jog = s[(s.index(self.jog) + 1) % len(s)]
        def axis(i, a, speed):
            return Value(
                self, a + ' %.1f', lambda: pos(i), lambda v: self.run(
                    SAVE + 'G90\nG1 %s%.3f F%d' % (a, v, speed) + BACK),
                lambda: limit(i, 'axis_minimum'),
                lambda: limit(i, 'axis_maximum'), lambda: self.jog, live=True,
                ready=lambda: ready(a.lower()))
        go = lambda s: self.idle(lambda: self.run(s, 'Homing'))
        return [axis(0, 'X', 6000), axis(1, 'Y', 6000), axis(2, 'Z', 300),
                Item(self, lambda: 'Step %g mm' % self.jog, step),
                Item(self, 'Home all', go('G28')),
                Item(self, 'Home X Y', go('G28 X Y')),
                Item(self, 'Motors off', self.idle(lambda: self.run('M84')))]

    # ---- levelling ----
    def level(self):
        probe, mesh = self.probe(), self.has('bed_mesh')
        paper = 'PROBE_CALIBRATE' if probe else 'Z_ENDSTOP_CALIBRATE'
        return [
            Item(self, 'Screw check', self.idle(self.screws),
                 probe and self.has('screws_tilt_adjust')),
            Page(self, 'Last check', self.screw_page,
                 when=lambda: self.get('screws_tilt_adjust', 'results', {})),
            Page(self, 'Corners, paper', self.corners,
                 leave=self._map_again),
            Item(self, 'New height map', self.idle(self.new_map), mesh),
            Page(self, 'Height map', self.map_page, when=mesh),
            Item(self, 'Nozzle height', self.idle(lambda: self.ask(
                'Nozzle clean? Paper ready?', 'Yes, start', lambda: self.run(
                    self.flat() + self.go_middle() + paper, 'Moving',
                    self.paper_page))), self.command(paper)),
            Item(self, 'Probe test', self.idle(lambda: self.ask(
                'Touches the bed 10 times.', 'Start', lambda: self.run(
                    self.flat() + self.go_middle() + 'PROBE_ACCURACY',
                    'Probe test', self.accuracy))),
                self.command('PROBE_ACCURACY'))]

    def flat(self):
        """Home, and put a height map away: these need the plain bed."""
        s = 'G28\n' if not self.homed() else ''
        return s + ('BED_MESH_CLEAR\n' if self.get(
            'bed_mesh', 'profile_name', '') else '')
    def go_middle(self):
        x, y = self.middle()
        return (SAVE + 'G90\nG1 Z10 F300\nG1 X%.1f Y%.1f F6000' % (x, y) + BACK
                + '\n')

    def accuracy(self):
        m = re.search(r'range ([\d.]+).*?standard deviation ([\d.]+)',
                      ' '.join(self.heard), re.S)
        if m:
            r, d = float(m.group(1)), float(m.group(2))
            self.notice('Range %.4f mm, dev. %.4f. %s' % (
                r, d, 'Good.' if r <= .025 else 'Too much: check the probe.'))

    def screws(self):
        def go():
            if self.macro('SCREW_TILT', 'BED'):
                s = 'SCREW_TILT BED=%d' % self.level_bed
            else:
                s = self.flat() + 'SCREWS_TILT_CALCULATE\n' + SAVE \
                    + 'G90\nG1 Z30 F300' + BACK
            self.run(s, 'Screw check', lambda: self.show(
                Page(self, '', self.screw_page)))
        self.ask('Bed clear? Probes screws.', 'Start', go)

    def screw_page(self):
        c, out = self.cfg.get('screws_tilt_adjust', {}), []
        res = self.get('screws_tilt_adjust', 'results', {})
        for key in sorted(res):
            r = res[key]
            name = str(c.get(key + '_name') or key).replace(' screw', '')
            words = name.split()
            name = ''.join(w[0] for w in words).upper() if len(words) > 1 \
                else name[:7]
            h, m = (int(q) for q in r['adjust'].split(':'))
            t = h * 60 + m
            out.append(Item(self, '%s %s' % (name, 'base' if r['is_base'] else
                'OK' if t <= self.screw_ok else '%s %d/60' % (r['sign'], t))))
        return out + self.lines('60/60 is one full turn')

    def corners(self):
        c = self.cfg.get('screws_tilt_adjust') or self.cfg.get('bed_screws', {})
        spots = []
        for i in range(1, 9):
            p = c.get('screw%d' % i)
            if p is None:
                break
            if isinstance(p, str):
                p = [float(q) for q in p.split(',')]
            name = c.get('screw%d_name' % i) or 'Screw %d' % i
            spots.append((str(name).replace(' screw', ''), p[0], p[1]))
        if not spots or c is self.cfg.get('screws_tilt_adjust'):
            # Those are places for the probe, not for the nozzle
            lo = self.get('toolhead', 'axis_minimum', (0., 0.))
            hi = self.get('toolhead', 'axis_maximum', (235., 235.))
            x, y = [(max(0., lo[i]) + 30., hi[i] - 30.) for i in (0, 1)]
            spots = [('Front left', x[0], y[0]), ('Front right', x[1], y[0]),
                     ('Back right', x[1], y[1]), ('Back left', x[0], y[1])]
        spots.append(('Middle',) + tuple(self.middle()))
        self.old_map = ''
        def go(x, y):
            self.old_map = self.old_map or self.get('bed_mesh', 'profile_name',
                                                    '')
            self.run(self.flat() + SAVE + 'G90\nG1 Z5 F300\nG1 X%.1f Y%.1f F6000'
                     '\nG1 Z0 F300' % (x, y) + BACK, 'Moving')
        return [Item(self, n, self.idle(lambda x=x, y=y: go(x, y)))
                for n, x, y in spots]
    def _map_again(self):
        # Also runs when the "Moving" page opens; then there is more to come
        def later(eventtime):
            if self.old_map and not self.working and not self._printing():
                name, self.old_map = self.old_map, ''
                self.run('%sG90\nG1 Z10 F300%s\nBED_MESH_PROFILE LOAD="%s"' % (
                    SAVE, BACK, name))
        self.reactor.register_callback(later)

    def new_map(self):
        def go():
            s, was = '', self.get('heater_bed', 'target')
            if self.has('heater_bed') and self.level_bed:
                s = 'M190 S%d\n' % max(self.level_bed, was)
            self.run(s + 'G28\nBED_MESH_CALIBRATE', 'Height map', done(was))
        def done(was):
            def then():
                if self.testing():
                    return self.paper_page()   # no probe: by hand
                if self.has('heater_bed'):
                    self.heat('heater_bed', was)
                self.show(Page(self, '', self.map_page))
                self.save_if_changed()
            return then
        self.ask('Bed clear? Heats, probes.', 'Start', go)

    def map_page(self):
        st = self.printer.lookup_object('bed_mesh').get_status(
            self.reactor.monotonic())
        now, rows = st['profile_name'], st['probed_matrix']
        out = []
        if rows and rows[0]:
            z = [v for r in rows for v in r]
            out = [Item(self, 'Range %.3f mm' % (max(z) - min(z))),
                   Item(self, 'Low  %+.3f' % min(z)),
                   Item(self, 'High %+.3f' % max(z))]
        def go(script):
            def do():
                self.run(script)
                self.menu.back()
            return self.idle(do)
        for name in sorted(st['profiles']):
            if name != now and '"' not in name:
                out.append(Item(self, 'Use ' + name, go(
                    'BED_MESH_PROFILE LOAD="%s"' % name)))
        if out and rows and rows[0]:
            out.append(Item(self, 'Put map away', go('BED_MESH_CLEAR')))
            # x from the left, y from the front
            out += [Item(self, 'x%d y%d %+.3f' % (x + 1, y + 1, v))
                    for y, r in enumerate(rows) for x, v in enumerate(r)]
        return out or self.lines('No height map yet.')

    def paper_page(self):
        z = lambda: self.get('manual_probe', 'z_position')
        def test(way):
            if self.testing() and not self.working:
                self.run('TESTZ Z=%+.3f' % (way * self.paper))
        def step():
            s = [.005, .025, .05, .1, 1.]
            self.paper = s[(s.index(self.paper) + 1) % len(s)]
        def end(word):
            def then():
                if self.testing():
                    return   # a height map by hand: the next point
                if page in self.menu.menustack:
                    self.menu.back()
                if word == 'ACCEPT':
                    self.save_if_changed()
            if self.testing():
                self.run(word, then=then)
            else:
                self.menu.back()
        page = Page(self, '', lambda: [
            Item(self, lambda: 'Height %.3f' % z()),
            Item(self, 'Lower', lambda: test(-1)),
            Item(self, 'Raise', lambda: test(1)),
            Item(self, lambda: 'Step %g mm' % self.paper, step),
            Item(self, 'Paper grips: OK', lambda: end('ACCEPT')),
            Item(self, 'Stop the test', lambda: end('ABORT'))], back=None)
        self.show(page)

    # ---- macros and system ----
    def macros(self):
        names = [k.split(' ', 1)[1] for k in self.cfg
                 if k.startswith('gcode_macro ')]
        def pick(n):
            return self.idle(lambda: self.ask(
                'Run it? May heat or move.', 'Yes, run',
                lambda: self.run(n.upper(), n)))
        return [Item(self, n.replace('_', ' ').capitalize(), pick(n))
                for n in sorted(names, key=str.lower) if not n.startswith('_')
                and n.lower() not in self.hidden] or self.lines('No macros.')

    def system(self):
        no = lambda: not self.active()
        def again(script, text):
            return lambda: self.ask(text, 'Yes, restart',
                                    lambda: self.run(script, 'Restarting'))
        return [Page(self, 'Computer', self.computer),
                Item(self, 'Restart Klipper', again('RESTART',
                     'Restart Klipper?'), no),
                Item(self, 'Restart board', again('FIRMWARE_RESTART',
                     'Restart Klipper and the board?'), no),
                Item(self, 'Emergency stop', self.emergency)]

    def computer(self):
        out = []
        def add(text, get):
            try:
                out.append(Item(self, text % get()))
            except Exception:
                pass   # not on this computer
        def address():
            # Sends nothing: it only asks which way out would be used
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(('10.255.255.255', 9))
                return s.getsockname()[0]
            finally:
                s.close()
        def memory():
            m = dict(l.split(':') for l in open('/proc/meminfo'))
            a, t = (int(m[k].split()[0]) for k in ('MemAvailable', 'MemTotal'))
            return 100. * (t - a) / t
        def heat():
            with open('/sys/class/thermal/thermal_zone0/temp') as f:
                return int(f.read()) / 1000.
        add('%s', address)
        add('Heat %.0f C', heat)
        add('Memory %.0f%%', memory)
        add('Load %.2f', lambda: os.getloadavg()[0])
        add('Disk %.1f GB', lambda: shutil.disk_usage(
            os.path.expanduser('~')).free / 1e9)
        add('On for %s', lambda: hm(float(open('/proc/uptime').read().split()[0])))
        return out

    # ---- the page without a menu ----
    def left(self):
        """Seconds to go: first what the slicer said, later the real speed."""
        p = self.get('virtual_sdcard', 'progress')
        d = self.get('print_stats', 'print_duration')
        name = self.get('print_stats', 'filename', '')
        est = self.about(name).get('time') if name and self.has(
            'virtual_sdcard') else None
        real = d / p - d if p > .02 and d > 60. else None
        if est is None:
            return real
        plan = est * (1. - p)
        return plan if real is None else real * p + plan * (1. - p)

    def show_rows(self):
        t = lambda c, h: '%s%d/%d' % (c, self.get(h, 'temperature'), self.get(
            h, 'target')) if self.get(h, 'target') else '%s%d' % (
            c, self.get(h, 'temperature'))
        bed = t('B', 'heater_bed') if self.has('heater_bed') else ''
        job, msg = self.job, self.get('display_status', 'message', '')
        pos = self.get('gcode_move', 'gcode_position', (0., 0., 0.))
        rows = [t('N', 'extruder').ljust(16 - len(bed)) + bed]
        if job in ('printing', 'paused'):
            z = 'Z%.2f' % pos[2] if pos[2] < 100. else 'Z%.1f' % pos[2]
            rows.append('%4d%%' % (self.get('display_status', 'progress') * 100.)
                        + z.rjust(11))
            left = self.left()
            if self.word or job == 'paused':
                rows.append(self.word or 'Paused')
            elif left is None:
                rows.append('Printing ' + hm(self.get('print_stats',
                                                      'total_duration')))
            else:
                rows.append((hm(left) + ' left').ljust(11) + time.strftime(
                    '%H:%M', time.localtime(time.time() + left)))
            info = self.get('print_stats', 'info', {})
            layer, of = info.get('current_layer'), info.get('total_layer')
            if layer and self.reactor.monotonic() % 8. < 4.:
                rows.append('Layer %s/%s' % (layer, of or '?'))
            else:
                rows.append(msg or os.path.splitext(os.path.basename(
                    self.get('print_stats', 'filename', '')))[0])
        else:
            rows.append('X%.0f Y%.0f Z%.1f' % tuple(pos[:3]) if self.homed()
                        else 'Not homed')
            done = {'complete': 'Done, ' + hm(self.get('print_stats',
                                                       'total_duration')),
                    'cancelled': 'Print cancelled', 'error': 'Print failed'}
            rows.append('Working...' if self.busy() else 'Drying'
                        if self.drying() else done.get(job, 'Ready'))
            rows.append(msg or 'Press for menu')
        return [clean(r)[:16] for r in rows]

    # Klipper calls this twice a second in place of its own [display_data]
    def show_status(self, display, eventtime):
        rows = self.show_rows()
        for y, r in enumerate(rows):
            display.draw_text(y, 0, r, eventtime)


class Start:
    """Has the one method that Klipper expects of a display group."""
    def __init__(self, ui):
        self.ui = ui
    def show(self, display, templates, eventtime):
        self.ui.show_status(display, eventtime)


def load_config(config):
    return Ender3Menu(config)
