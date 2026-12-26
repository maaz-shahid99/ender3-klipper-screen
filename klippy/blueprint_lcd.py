# Relay between the Blueprint screen program and the printer's own LCD
#
# This does no drawing. It moves bytes from a client on Klipper's API socket
# to the mainboard, never faster than the board confirms, and reports the knob
# back. The interface itself is a separate program, so a fault there cannot
# stop a print.
#
# API: blueprint_lcd/subscribe {response_template}  -> events
#      blueprint_lcd/send {data: base64}            -> {queued}
#      blueprint_lcd/beep {ms}
#      blueprint_lcd/cancel {heaters: {name: target}, mesh: name}
#                                 -> {cancelled}, once the printer has let go
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import base64, functools, logging, math, re, sys

CHUNK = 40           # a Klipper message holds 64 bytes in all; never exceed it
WINDOW_MARGIN = 64
MAX_QUEUE = 48 * 1024
MASK = 0xffffffff

# An exception that leaves a Klipper callback stops the printer. The screen is
# never worth a print, so every way in is guarded and just switches it off.
# Lets every timed command (heaters, motors, probe) go first, like Klipper's own
# displays do. Without it a large redraw can make one late: "Timer too close".
BACKGROUND = 0x7fffffff00000000

# Cancelling homing, probing and warming up. Klipper runs one command at a time
# and has no way to end one early, except for an emergency stop. But it asks its
# modules after every homing or probing move whether something is wrong, and
# reports the temperature once a second while it waits. An ordinary command
# error raised there ends the whole procedure the normal way: the probe is put
# away, the motors stay in step and no restart is needed.
# A macro is also stopped between two of its commands. Its long moves and waits
# are handed over in short pieces, so that they can end early too: the nozzle
# slows down the normal way. Nothing of this touches the lines of a print.
CANCELLED = "Cancelled on the screen"
TEMPERATURES = re.compile(r'^[A-Z]\d*:-?[\d.]+ /')
SAFE_Z = 10.
PIECE = .25          # seconds of a long move or wait in a macro

def guarded(func):
    @functools.wraps(func)
    def wrapper(self, *args):
        try:
            return func(self, *args)
        except Exception:
            logging.exception("blueprint_lcd: error in %s, screen is now off"
                              % (func.__name__,))
            self.usable = False
            return self.reactor.NEVER
    return wrapper

def guarded_api(func):
    @functools.wraps(func)
    def wrapper(self, web_request):
        try:
            func(self, web_request)
        except web_request.error:
            raise
        except Exception as e:
            logging.exception("blueprint_lcd: bad request")
            raise web_request.error("blueprint_lcd: %s" % (e,))
    return wrapper

class BlueprintLCD:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.mcu = self.printer.lookup_object('mcu')
        # Bytes per second sent to the screen. If pieces of the picture go
        # missing, the screen can't keep up: lower these in printer.cfg
        self.rate_idle = config.getint('rate_idle', 10000, minval=500,
                                       maxval=11000)
        self.rate_print = config.getint('rate_printing', 4000, minval=500,
                                        maxval=8000)
        self.queue = bytearray()
        self.sent = self.confirmed = self.dropped = self.fallbacks = 0
        self.window = 0
        self.budget = 0.
        self.last_pump = 0.
        self.last_progress = 0.
        self.synced = False
        self.usable = False
        self.clients = {}
        self.knob = None
        self.cancel = self.stopped = False
        self.depth = 0
        self.modes = None
        self.send_cmd = self.beep_cmd = self.query_cmd = None
        self.pump_timer = self.reactor.register_timer(self._pump)
        self.mcu.register_config_callback(self._build_config)
        self.printer.register_event_handler('klippy:connect', self._connect)
        self.printer.register_event_handler('klippy:ready', self._ready)
        self.printer.register_event_handler('klippy:disconnect',
                                            self._disconnect)
        wh = self.printer.lookup_object('webhooks')
        wh.register_endpoint('blueprint_lcd/subscribe', self._wh_subscribe)
        wh.register_endpoint('blueprint_lcd/send', self._wh_send)
        wh.register_endpoint('blueprint_lcd/beep', self._wh_beep)
        wh.register_endpoint('blueprint_lcd/cancel', self._wh_cancel)

    def _build_config(self):
        if self.mcu.try_lookup_command('blueprint_lcd_query') is None:
            # Never block the printer because the screen firmware is missing
            logging.warning("blueprint_lcd: the mainboard firmware has no"
                            " screen relay. The screen stays off.")
            return
        cq = self.mcu.alloc_command_queue()
        self.send_cmd = self.mcu.lookup_command(
            'blueprint_lcd_send data=%*s', cq=cq)
        self.beep_cmd = self.mcu.lookup_command(
            'blueprint_lcd_beep ms=%hu', cq=cq)
        self.query_cmd = self.mcu.lookup_command('blueprint_lcd_query', cq=cq)
        size = self.mcu.get_constants().get('BLUEPRINT_LCD_BUFFER', 1024)
        self.window = int(size) - WINDOW_MARGIN
        self.mcu.register_serial_response(
            self._handle_state,
            "blueprint_lcd_state sent=%u dropped=%u fallbacks=%c")
        self.mcu.register_serial_response(
            self._handle_knob,
            "blueprint_lcd_knob pos=%hi presses=%hu down=%c")
        self.mcu.register_serial_response(
            self._handle_reply, "blueprint_lcd_reply data=%*s")

    @guarded
    def _connect(self):
        if self.query_cmd is None:
            return
        self.synced = False
        self.usable = True
        self.query_cmd.send(reqclock=BACKGROUND)

    def _disconnect(self):
        self.usable = False
        self.reactor.update_timer(self.pump_timer, self.reactor.NEVER)

    # ---- from the mainboard (serial thread: hand over to the reactor) ----
    def _handle_state(self, params):
        self.reactor.register_async_callback(
            lambda e, p=params: self._on_state(e, p))

    def _handle_knob(self, params):
        self.reactor.register_async_callback(
            lambda e, p=params: self._on_knob(p))

    def _handle_reply(self, params):
        data = base64.b64encode(bytes(bytearray(params['data']))).decode()
        self.reactor.register_async_callback(
            lambda e: self._emit({'reply': data}))

    @guarded
    def _on_state(self, eventtime, params):
        if not self.synced:
            # Counters run since the board was powered on
            self.synced = True
            self.sent = self.confirmed = params['sent']
            self.dropped, self.fallbacks = (params['dropped'],
                                            params['fallbacks'])
            self._wake()
            self._emit({'redraw': 'start'})
            return
        self.confirmed = params['sent']
        self.last_progress = eventtime
        if (self.sent - self.confirmed) & MASK > MASK >> 1:
            # Bytes from before a "No connection" page went out after we had
            # started counting again. Never let the difference go below zero
            self.sent = self.confirmed
        if params['dropped'] != self.dropped:
            # Should never happen; if it does, repaint instead of guessing
            lost = (params['dropped'] - self.dropped) & MASK
            self.dropped = params['dropped']
            self.sent = (self.sent - lost) & MASK
            logging.warning("blueprint_lcd: board dropped %d bytes", lost)
            self._emit({'redraw': 'dropped'})
        if params['fallbacks'] != self.fallbacks:
            # The board drew its own "No connection" screen in between
            self.fallbacks = params['fallbacks']
            self.synced = False
            self.query_cmd.send(reqclock=BACKGROUND)
            return
        self._wake()

    @guarded
    def _on_knob(self, p):
        now = (p['pos'], p['presses'], p['down'])
        old, self.knob = self.knob, now
        if old is None:
            return   # starting position, reported because we asked
        turn = ((now[0] - old[0] + 0x8000) & 0xffff) - 0x8000
        self._emit({'knob': {'turn': turn,
                             'presses': (now[1] - old[1]) & 0xffff,
                             'down': bool(now[2])}})

    # ---- to the mainboard ----
    def _wake(self):
        if self.usable and self.queue:
            self.reactor.update_timer(self.pump_timer, self.reactor.NOW)

    def _busy(self, eventtime):
        """Printing, moving, probing or heating: leave most of the link free."""
        for name in ('print_stats', 'idle_timeout'):
            o = self.printer.lookup_object(name, None)
            if o is not None and o.get_status(eventtime)['state'].lower() == 'printing':
                return True
        for name in ('heater_bed', 'extruder'):
            o = self.printer.lookup_object(name, None)
            if o is not None and o.get_status(eventtime).get('target'):
                return True
        return False

    @guarded
    def _pump(self, eventtime):
        if not self.usable or not self.synced:
            return self.reactor.NEVER
        rate = self.rate_print if self._busy(eventtime) else self.rate_idle
        elapsed = min(.05, max(0., eventtime - self.last_pump))
        self.last_pump = eventtime
        self.budget = min(self.budget + elapsed * rate, max(CHUNK, rate * .05))
        while self.queue and self.budget >= CHUNK:
            inflight = (self.sent - self.confirmed) & MASK
            data = bytes(self.queue[:CHUNK])
            if inflight + len(data) > self.window:
                if eventtime > self.last_progress + 2.:
                    # A confirmation was lost: ask again
                    self.last_progress = eventtime
                    self.query_cmd.send(reqclock=BACKGROUND)
                return eventtime + .1
            self.send_cmd.send([bytearray(data)], reqclock=BACKGROUND)
            if not inflight:
                self.last_progress = eventtime
            del self.queue[:len(data)]
            self.sent = (self.sent + len(data)) & MASK
            self.budget -= len(data)
        if not self.queue:
            self._emit({'idle': True})
            return self.reactor.NEVER
        return eventtime + .01

    # ---- API ----
    @guarded
    def _emit(self, event):
        owner = self._owner()
        if owner is not None:
            owner[0].send(dict(owner[1], params=event))

    def _owner(self):
        """One screen, one owner: the program that came last. When it leaves,
        the one before it has the screen again."""
        while self.clients:
            cid = list(self.clients)[-1]
            if not self.clients[cid][0].is_closed():
                return self.clients[cid]
            del self.clients[cid]
            self.queue = bytearray()
        return None

    @guarded_api
    def _wh_subscribe(self, web_request):
        conn = web_request.get_client_connection()
        template = web_request.get_dict('response_template', {})
        self.clients = {k: c for k, c in self.clients.items()
                        if c[0] is not conn and not c[0].is_closed()}
        self.clients[id(conn)] = (conn, template)
        self.queue = bytearray()
        web_request.send({'usable': self.usable, 'rate_idle': self.rate_idle,
                          'rate_printing': self.rate_print})

    @guarded_api
    def _wh_send(self, web_request):
        data = base64.b64decode(web_request.get_str('data'))
        if not self.usable:
            raise web_request.error("blueprint_lcd: screen relay not available")
        owner = self._owner()
        if owner is None or owner[0] is not web_request.get_client_connection():
            raise web_request.error("blueprint_lcd: another program has the"
                                    " screen")
        if len(self.queue) + len(data) > MAX_QUEUE:
            raise web_request.error("blueprint_lcd: queue full")
        self.queue += data
        self._wake()
        web_request.send({'queued': len(self.queue)})

    @guarded_api
    def _wh_beep(self, web_request):
        ms = web_request.get_int('ms', 20)
        if self.usable:
            self.beep_cmd.send([max(0, min(500, ms))], reqclock=BACKGROUND)

    # ---- cancel ----
    @guarded
    def _ready(self):
        # As late as possible, so that every other module has done its part
        # of the move before the error is raised
        self.printer.register_event_handler('homing:homing_move_end',
                                            self._move_end)
        self.printer.lookup_object('gcode').register_output_handler(
            self._output)
        # Once every module is ready: they still change these themselves
        self.reactor.register_callback(self._watch_macros)

    def _stop(self):
        self.stopped = True
        raise self.printer.command_error(CANCELLED)

    def _move_end(self, hmove):
        if self.cancel:
            self._stop()

    def _output(self, msg):
        if self.cancel and TEMPERATURES.match(msg):
            self._stop()

    @guarded
    def _watch_macros(self, eventtime):
        self.gcode = self.printer.lookup_object('gcode')
        self.gcode_move = self.printer.lookup_object('gcode_move')
        self.toolhead = self.printer.lookup_object('toolhead')
        self.move_class = sys.modules[type(self.toolhead).__module__].Move
        self.run_lines = self.gcode._process_commands
        self.move = self.gcode_move.move_with_transform
        handlers = self.gcode.ready_gcode_handlers
        self.wait = handlers.get('G4')
        self.gcode._process_commands = self._commands
        self.gcode_move.move_with_transform = self._long_move
        if getattr(self.wait, '__name__', '') == 'cmd_G4':
            handlers['G4'] = self._long_wait

    def _commands(self, commands, need_ack=True):
        if need_ack:   # typed in a terminal, where every line needs its answer
            return self.run_lines(commands, need_ack)
        if not self.depth:
            self.modes = (self.gcode_move.absolute_coord,
                          self.gcode_move.allow_absolute_extrude)
        self.depth += 1
        try:
            for line in commands:
                if self.cancel:
                    self.printer.send_event("gcode:command_error")
                    self._stop()
                self.run_lines([line], need_ack)
        finally:
            self.depth -= 1
            if not self.depth:
                # Only this script was meant, not one that waits in line
                self.cancel = False
                if self.stopped:
                    # A macro may have left these changed, and a print that
                    # waits in line starts right after this
                    self.stopped = False
                    (self.gcode_move.absolute_coord,
                     self.gcode_move.allow_absolute_extrude) = self.modes

    def _in_macro(self):
        return self.depth > 1 and not self._printing()

    def _pieces(self, start, end, speed):
        """How many pieces for this move. One if Klipper would refuse it: then
        it must see the whole move, before anything has moved."""
        try:
            th = self.toolhead
            move = self.move_class(th, start, end, speed)
            if move.is_kinematic_move:
                th.kin.check_move(move)
            for i, axis in enumerate(th.get_extra_axes()[3:]):
                if move.axes_d[i + 3]:
                    axis.check_move(move, i + 3)
            # Filament alone stops between pieces, so take longer ones
            return int(math.ceil(move.min_move_t / (
                PIECE if move.is_kinematic_move else 4. * PIECE)))
        except Exception:
            return 1

    def _long_move(self, newpos, speed):
        if not self._in_macro():
            return self.move(newpos, speed)
        end = list(newpos)
        start = list(self.gcode_move.position_with_transform())
        n = self._pieces(start, end, speed)
        for i in range(1, n):
            if self.cancel:
                self._stop()
            self.move([a + (b - a) * i / n for a, b in zip(start, end)], speed)
        if self.cancel:
            self._stop()
        self.move(end, speed)

    def _long_wait(self, gcmd):
        delay = gcmd.get_float('P', 0., minval=0.) / 1000.
        if delay <= 2. * PIECE or not self._in_macro():
            return self.wait(gcmd)
        n = int(math.ceil(delay / PIECE))
        for i in range(n):
            if self.cancel:
                self._stop()
            self.toolhead.dwell(delay / n)

    def _printing(self):
        now = self.reactor.monotonic()
        o = self.printer.lookup_object('print_stats', None)
        if o is not None and o.get_status(now)['state'] in ('printing',
                                                            'paused'):
            return True
        o = self.printer.lookup_object('virtual_sdcard', None)
        return o is not None and o.is_active()

    @guarded_api
    def _wh_cancel(self, web_request):
        if self._printing():
            raise web_request.error("blueprint_lcd: a print is running")
        if self.cancel:
            raise web_request.error("blueprint_lcd: already cancelling")
        heaters = {str(k): float(v) for k, v
                   in web_request.get_dict('heaters', {}).items()}
        mesh = web_request.get_str('mesh', '')
        gcode = self.printer.lookup_object('gcode')
        mutex = gcode.get_mutex()
        self.cancel = busy = mutex.test()
        self.stopped = False
        try:
            with mutex:   # ours as soon as the running command has ended
                self.cancel = False
                if busy and not self.printer.is_shutdown():
                    # Before anyone else gets a turn: a print that waits in
                    # line sets its own temperatures, and those must stay
                    if not self._printing():
                        self._put_back(gcode, heaters, mesh)
                    self._tidy_up(gcode)
        finally:
            self.cancel = False
        web_request.send({'cancelled': busy})

    def _put_back(self, gcode, heaters, mesh):
        """Heaters go back down to what they were, never up. A height map that
        the procedure put away is loaded again."""
        now = self.reactor.monotonic()
        lines = []
        for name, target in heaters.items():
            o = self.printer.lookup_object(name, None)
            if o is not None and o.get_status(now).get('target', 0.) > target:
                lines.append('SET_HEATER_TEMPERATURE HEATER=%s TARGET=%.1f'
                             % (name.split()[-1], max(0., target)))
        o = self.printer.lookup_object('bed_mesh', None)
        if o is not None and mesh and '"' not in mesh:
            st = o.get_status(now)
            if not st.get('profile_name') and mesh in st.get('profiles', {}):
                lines.append('BED_MESH_PROFILE LOAD="%s"' % mesh)
        for line in lines:
            try:
                gcode.run_script_from_command(line)
            except self.printer.command_error as e:
                logging.info("blueprint_lcd: after cancel: %s", e)

    def _tidy_up(self, gcode):
        """Leave the nozzle clear of the bed."""
        try:
            now = self.reactor.monotonic()
            o = self.printer.lookup_object('manual_probe', None)
            if o is not None and o.get_status(now).get('is_active'):
                gcode.run_script_from_command('ABORT')
            toolhead = self.printer.lookup_object('toolhead')
            st = toolhead.get_status(now)
            if ('z' in st['homed_axes'] and toolhead.get_position()[2] < SAFE_Z
                    and st['axis_maximum'][2] >= SAFE_Z):
                toolhead.manual_move([None, None, SAFE_Z], 5.)
        except self.printer.command_error as e:
            logging.info("blueprint_lcd: after cancel: %s", e)

def load_config(config):
    return BlueprintLCD(config)
