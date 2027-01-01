"""A stand-in for Klipper and Moonraker that behaves like the author's Ender 3 V2."""
import asyncio, json, os, re, sys, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
G = os.environ.get('BLUEPRINT_GCODE', os.path.join(HERE, 'data', '')).rstrip('/') + '/'
MESH = [[0.011277,0.028777,0.051277,0.056277,-0.006223],[0.033777,0.028777,0.023777,0.031277,0.028777],[-0.028723,-0.026223,0.041277,0.016277,0.058777],[0.006277,0.006277,0.031277,-0.063723,0.081277],[-0.016223,0.021277,0.043777,0.023777,-0.018723]]
FILES = {'Phone_stand_frame.gcode': dict(object_height=207.2, estimated_time=40258, filament_weight_total=181.65), 'Phone_stand_cap_no_brim.gcode': dict(object_height=65.4, estimated_time=8432, filament_weight_total=33.67), 'Sensor_snug_rings.gcode': dict(object_height=5.0, estimated_time=1003, filament_weight_total=4.25), 'Sensor_fit_test_flat.gcode': dict(object_height=14.8, estimated_time=3215, filament_weight_total=13.81)}


def fine(m, n=13):
    out = []
    for j in range(n):
        y = j / (n - 1) * 4; a = min(3, int(y)); fy = y - a; row = []
        for i in range(n): x = i / (n - 1) * 4; b = min(3, int(x)); fx = x - b; row.append((m[a][b] * (1 - fx) + m[a][b + 1] * fx) * (1 - fy) + (m[a + 1][b] * (1 - fx) + m[a + 1][b + 1] * fx) * fy)
        out.append(row)
    return out


class Fake:
    def __init__(self, sock, port): self.sock, self.port = sock, port; self.clients = []; self.log = []; self.state = 'ready'; self.msg = 'Printer is ready'; self.extra = 12; self.hold = {}; self.speed = 1; self.fail = {}; self.stuck = (); self.off = None; self.updates = {'version': 'v0.9.0', 'remote_version': 'v0.9.0', 'commits_behind': []}; self.reset()
    def reset(self):
        self.st = {'webhooks': {'state': 'ready', 'state_message': 'Printer is ready'}, 'print_stats': {'state': 'standby', 'filename': '', 'print_duration': 0, 'total_duration': 0, 'filament_used': 0, 'message': ''}, 'virtual_sdcard': {'file_path': None, 'progress': 0, 'file_position': 0, 'file_size': 0, 'is_active': False}, 'pause_resume': {'is_paused': False}, 'idle_timeout': {'state': 'Idle', 'printing_time': 0, 'idle_timeout': 600}, 'fan': {'speed': 0}, 'extruder': {'temperature': 24.2, 'target': 0, 'pressure_advance': .25, 'can_extrude': False}, 'heater_bed': {'temperature': 23.1, 'target': 0}, 'gcode_move': {'speed_factor': 1., 'extrude_factor': 1., 'homing_origin': [0, 0, 0, 0], 'gcode_position': [117.5, 117.5, 10, 0]}, 'motion_report': {'live_position': [117.5, 117.5, 10, 0]}, 'toolhead': {'homed_axes': '', 'position': [0, 0, 0, 0], 'axis_minimum': [0, 0, -3, 0], 'axis_maximum': [237, 237, 250, 0], 'max_velocity': 600, 'max_accel': 3000}, 'bed_mesh': {'profile_name': 'default', 'probed_matrix': MESH, 'mesh_matrix': fine(MESH), 'mesh_min': [15, 15], 'mesh_max': [188, 191]}, 'screws_tilt_adjust': {'error': False, 'max_deviation': None, 'results': {}}, 'manual_probe': {'is_active': False, 'z_position': None}, 'firmware_retraction': {'retract_length': 5., 'retract_speed': 40., 'unretract_extra_length': 0, 'unretract_speed': 40}}
        self.cfg = {'extruder': {'max_temp': 250, 'min_extrude_temp': 170, 'max_extrude_only_distance': 100}, 'heater_bed': {'max_temp': 130}, 'fan': {}, 'virtual_sdcard': {'path': G}, 'pause_resume': {}, 'firmware_retraction': {}, 'stepper_z': {'position_endstop': 0.5}, 'printer': {'max_velocity': 600, 'max_accel': 3000}, 'idle_timeout': {'timeout': 600}, 'bltouch': {'z_offset': 1.65, 'x_offset': -42., 'y_offset': -10., 'samples': 3, 'samples_tolerance': .06}, 'bed_mesh': {'probe_count': [5, 5], 'mesh_min': [15, 15], 'mesh_max': [188, 191]}, 'screws_tilt_adjust': {'screw1': [70, 35.5], 'screw1_name': 'front left screw', 'screw2': [236, 35.5], 'screw2_name': 'front right screw', 'screw3': [236, 207.5], 'screw3_name': 'rear right screw', 'screw4': [70, 207.5], 'screw4_name': 'rear left screw'}}
        for m in 'START_PRINT END_PRINT PRIME_LINE TEST_SPEED DRY_FILAMENT STOP_DRYING SCREW_TILT UNLOAD_FILAMENT PURGE_LINE PAUSE RESUME CANCEL_PRINT _CLIENT_EXTRUDE'.split(): self.cfg['gcode_macro ' + m.lower()] = {'gcode': 'params.TEMP params.HOURS', 'description': 'G-Code macro'}
    def put(self, **k):
        for o, v in k.items(): self.st[o].update(v)
        self.push({o: v for o, v in k.items()})
    def push(self, st): [c(st) for c in self.clients]

    async def gcode(self, s):
        for ln in s.split('\n'):
            self.log.append(ln); c = ln.split()[0].upper() if ln.split() else ''; a = dict(x.split('=', 1) for x in ln.split()[1:] if '=' in x); S = lambda k: next((float(x[1:]) for x in ln.split()[1:] if x[0] == k and '=' not in x), None)
            if c in self.fail: raise ValueError(self.fail[c])
            if c == 'G1' and '=' not in ln: self.check_move(S)
            w = self.hold.get(c)
            if w:
                self.off = asyncio.Event(); done, rest = await asyncio.wait([asyncio.ensure_future(w(self)), asyncio.ensure_future(self.off.wait())], return_when=asyncio.FIRST_COMPLETED); [x.cancel() for x in rest]; off, self.off = self.off.is_set(), None
                if off: raise ValueError('Cancelled on the screen')
            if c == 'G28': self.put(toolhead={'homed_axes': ''.join(sorted(set(self.st['toolhead']['homed_axes']) | {x[0].lower() for x in ln.split()[1:] if x[0] in 'XYZ'})) if any(x[0] in 'XYZ' for x in ln.split()[1:]) else 'xyz'})
            elif c == 'M84': self.put(toolhead={'homed_axes': ''})
            elif c == 'M220': self.put(gcode_move={'speed_factor': S('S') / 100})
            elif c == 'M221': self.put(gcode_move={'extrude_factor': S('S') / 100})
            elif c == 'M106': self.put(fan={'speed': S('S') / 255})
            elif c == 'SET_HEATER_TEMPERATURE':
                top = self.cfg.get(a['HEATER'], {}).get('max_temp')
                if top is None: raise ValueError("The value '%s' is not valid for HEATER" % a['HEATER'])
                if float(a['TARGET']) > top: raise ValueError('Requested temperature (%s) out of range (0.0:%s)' % (a['TARGET'], top))
                self.put(**{a['HEATER']: {'target': float(a['TARGET'])}})
            elif c == 'SET_GCODE_OFFSET': z = float(a['Z']) if 'Z' in a else self.st['gcode_move']['homing_origin'][2] + float(a['Z_ADJUST']); self.put(gcode_move={'homing_origin': [0, 0, z, 0]})
            elif c == 'SET_PRESSURE_ADVANCE': self.put(extruder={'pressure_advance': float(a['ADVANCE'])})
            elif c == 'SET_VELOCITY_LIMIT': self.put(toolhead={'max_' + {'ACCEL': 'accel', 'VELOCITY': 'velocity'}[k]: float(v) for k, v in a.items()})
            elif c == 'G1' and '=' not in ln:
                q = list(self.st['gcode_move']['gcode_position'])
                for i, k in enumerate('XYZ'): q[i] = S(k) if S(k) is not None else q[i]
                self.put(gcode_move={'gcode_position': q})
            elif c == 'DRY_FILAMENT': self.put(heater_bed={'target': float(a['TEMP'])}, idle_timeout={'idle_timeout': float(a['HOURS']) * 3600 + 600})
            elif c == 'STOP_DRYING': self.put(heater_bed={'target': 0}, idle_timeout={'idle_timeout': 600})
            elif c == 'PROBE_CALIBRATE': self.put(manual_probe={'is_active': True, 'z_position': 8.28}); self.z0 = 8.28
            elif c in ('TESTZ', 'ACCEPT', 'ABORT') and not self.st['manual_probe']['is_active']: raise ValueError('Unknown command:"%s"' % c)
            elif c == 'TESTZ': self.put(manual_probe={'z_position': round(self.st['manual_probe']['z_position'] + float(a['Z']), 3)})
            elif c in ('ACCEPT', 'ABORT'):
                if c == 'ACCEPT' and self.st['manual_probe']['z_position'] >= self.z0: self.out('// Manual probe failed! Use TESTZ commands to position the'); self.out('// nozzle prior to running ACCEPT.')
                self.put(manual_probe={'is_active': False})
            elif c == 'SCREW_TILT': self.put(screws_tilt_adjust={'results': {'screw1': {'z': 1.65, 'sign': 'CW', 'adjust': '00:00', 'is_base': True}, 'screw2': {'z': 1.66, 'sign': 'CW', 'adjust': '00:01', 'is_base': False}, 'screw3': {'z': 1.685, 'sign': 'CCW', 'adjust': '00:03', 'is_base': False}, 'screw4': {'z': 1.655, 'sign': 'CW', 'adjust': '00:01', 'is_base': False}}})
    def check_move(self, S):
        """Klipper's own rules for a move."""
        t = self.st['toolhead']; x = self.cfg['extruder']; e = S('E'); moved = [i for i, k in enumerate('XYZ') if S(k) is not None]
        for i in moved:
            if 'xyz'[i] not in t['homed_axes']: raise ValueError('Must home axis first: 0.0 0.0 0.0 [0.0]')
            z = S('XYZ'[i]) + self.st['gcode_move']['homing_origin'][i]
            if not t['axis_minimum'][i] <= z <= t['axis_maximum'][i]: raise ValueError('Move out of range: %.3f' % z)
        if e is not None and self.st['extruder']['temperature'] < x.get('min_extrude_temp', 170): raise ValueError("Extrude below minimum temp\nSee the 'min_extrude_temp' config option for details")
        if e is not None and not moved and abs(e) > x.get('max_extrude_only_distance', 50): raise ValueError('Extrude only move too long (%.3fmm vs %.3fmm)' % (e, x.get('max_extrude_only_distance', 50)))
    def begin(self, f, dur=0, frac=0, **k):
        sz = os.path.getsize(G + f); self.put(print_stats={'state': 'printing', 'filename': f, 'print_duration': dur, 'filament_used': dur * 1.2}, virtual_sdcard={'file_path': G + f, 'file_size': sz, 'file_position': int(sz * frac), 'progress': frac, 'is_active': True}, toolhead={'homed_axes': 'xyz'}, extruder={'temperature': 210, 'target': 210}, heater_bed={'temperature': 60, 'target': 60}, fan={'speed': .6})

    async def client(self, r, w):
        buf = b''; subs = []
        def send(o):
            if not w.is_closing(): w.write(json.dumps(o).encode() + b'\x03')
        async def one(j):
            m, p, i = j['method'], j.get('params', {}), j.get('id')
            try:
                if m == 'info': res = {'state': self.state, 'state_message': self.msg}
                elif m == 'objects/query': res = {'status': {'configfile': {'settings': self.cfg}}}
                elif m == 'objects/subscribe':
                    t = p['response_template']; f = lambda st: send(dict(t, params={'status': json.loads(json.dumps(st))})); self.clients.append(f); subs.append(f); res = {'status': self.st}
                elif m == 'gcode/subscribe_output': t2 = p['response_template']; self.out = lambda s: send(dict(t2, params={'response': s})); res = {}
                elif m == 'gcode/script': await self.gcode(p['script']); res = {}
                elif m.startswith('pause_resume/'):
                    self.log.append(m)
                    if m.endswith('resume') and 'xyz' != self.st['toolhead']['homed_axes']: raise ValueError('Must home axis first: 0.0 0.0 0.0 [0.0]')
                    k = m[13:]; self.put(print_stats={'state': {'pause': 'paused', 'resume': 'printing', 'cancel': 'cancelled'}[k]}); res = {}
                elif m == 'emergency_stop': self.log.append(m); self.put(webhooks={'state': 'shutdown', 'state_message': 'Shutdown due to webhooks request\nOnce the underlying issue is corrected, use the FIRMWARE_RESTART'}); res = {}
                elif getattr(self, 'lcd', None) and m in ('blueprint_lcd/subscribe', 'blueprint_lcd/send'): res = self.lcd(m, p, send)
                elif m == 'blueprint_lcd/cancel':
                    self.log.append(m); await asyncio.sleep(1.2)
                    if self.off: self.off.set()
                    for h, x in p.get('heaters', {}).items():
                        if self.st.get(h, {}).get('target', 0) > x: await self.gcode('SET_HEATER_TEMPERATURE HEATER=%s TARGET=%d' % (h, x))
                    if p.get('mesh') in self.st['bed_mesh'].get('profiles', {}) and not self.st['bed_mesh'].get('profile_name'): await self.gcode('BED_MESH_PROFILE LOAD="%s"' % p['mesh'])
                    res = {'cancelled': True}
                elif m in self.stuck: self.log.append(m); await asyncio.sleep(3600)
                else: self.log.append(m); res = {}
                send({'id': i, 'result': res})
            except Exception as e: send({'id': i, 'error': {'message': str(e)}})
        try:
            while True:
                c = await r.read(65536)
                if not c: break
                *ms, buf = (buf + c).split(b'\x03'); [asyncio.ensure_future(one(json.loads(m))) for m in ms]
        except ConnectionError: pass
        for f in subs: self.clients.remove(f)

    async def http(self, r, w):
        ln = (await r.readline()).decode().split()
        while (await r.readline()) not in (b'\r\n', b''): pass
        u = urllib.parse.urlparse(ln[1]); q = dict(urllib.parse.parse_qsl(u.query)); raw = None; res = {}
        if u.path == '/server/files/list': res = [{'path': f, 'modified': 100 - i, 'size': 1} for i, f in enumerate(FILES)] + [{'path': 'Old_part_%d_0.2mm_PLA_Generic_1h2m.gcode' % i, 'modified': i, 'size': 1} for i in range(self.extra)] if self.extra >= 0 else []
        elif u.path == '/server/files/metadata':
            f = q['filename']
            if f in FILES: res = dict(FILES[f], first_layer_extr_temp=210., first_layer_bed_temp=60., gcode_start_byte=1000, gcode_end_byte=os.path.getsize(G + f) - 500, thumbnails=[{'width': 300, 'height': 300, 'relative_path': '.thumbs/x.png'}] if 'frame' in f else [])
            else: res = {'estimated_time': 3720}
        elif u.path.endswith('.png'): raw = open(os.path.join(HERE, 'data', 'thumb.png'), 'rb').read()
        elif u.path == '/server/history/list': res = {'jobs': [{'filename': 'Phone_stand_cap_no_brim.gcode', 'status': 'completed', 'total_duration': 9259}]}
        elif u.path == '/server/history/totals': res = {'job_totals': {'total_jobs': 35, 'total_print_time': 40989}}
        elif u.path.startswith('/machine/update/'):
            if 'status' in u.path: res = {'version_info': {'blueprint': self.updates}} if self.updates is not None else {'version_info': {}}
            else: self.log.append(u.path + '?' + u.query)
        elif u.path == '/machine/services/restart': self.log.append(u.path + '?' + u.query)
        elif u.path == '/machine/proc_stats': res = {'cpu_temp': 34.8, 'throttled_state': {'flags': ['Previously Under-Volted']}, 'system_uptime': 28056, 'system_memory': {'total': 943120, 'used': 213276}}
        elif u.path == '/printer/print/start': self.log.append('start ' + q['filename']); self.put(print_stats={'state': 'printing', 'filename': q['filename'], 'print_duration': 0, 'filament_used': 0}, extruder={'target': 210}, heater_bed={'target': 60}, virtual_sdcard={'file_path': G + q['filename'], 'file_size': os.path.getsize(G + q['filename']), 'file_position': 0})
        b = raw or json.dumps({'result': res}).encode(); w.write(b'HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n' % len(b) + b); await w.drain(); w.close()
    async def up(self): self.a = await asyncio.start_unix_server(self.client, self.sock); self.b = await asyncio.start_server(self.http, '127.0.0.1', self.port)
