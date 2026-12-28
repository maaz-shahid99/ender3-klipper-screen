import atexit, json, os, pty, shutil, socket, subprocess, sys, time, tty
B = os.path.dirname(os.path.abspath(__file__))
class Rig:
    def __init__(s, name, cfg=lambda t: t):
        s.dir = B + '/run/' + name; shutil.rmtree(s.dir, True); os.makedirs(s.dir + '/gcodes'); s.sock = s.dir + '/k.sock'; s.log = s.dir + '/klippy.log'
        m, sl = pty.openpty(); tty.setraw(sl); s.sl = sl; os.symlink(os.ttyname(sl), s.dir + '/tty'); r, w = os.pipe(); s.fd = w
        def pre(): os.dup2(m, 50); os.dup2(r, 52); os.dup2(50, 0); os.dup2(52, 5)
        s.mcu = subprocess.Popen([B + '/k/out/klipper.elf'], preexec_fn=pre, close_fds=False, env=dict(os.environ, SIM_STATE=s.dir + '/state'), stdout=subprocess.DEVNULL)
        open(s.dir + '/printer.cfg', 'w').write(cfg(open(B + '/printer.cfg').read()).replace('@DIR@', s.dir))
        s.gcode(); s.kl = None; atexit.register(s.stop); s.up()
    def gcode(s):
        g = '; estimated printing time (normal mode) = 1h 2m 3s\n; filament used [g] = 12.5\nSET_PRINT_STATS_INFO TOTAL_LAYER=9 CURRENT_LAYER=2\nG90\nM83\n' + ''.join('G1 X%d Y%d F1200\n' % (60 + i % 2 * 60, 60 + i % 7 * 5) for i in range(400))
        open(s.dir + '/gcodes/Box one.gcode', 'w').write(g); time.sleep(.02); open(s.dir + '/gcodes/bad;name.gcode', 'w').write(g); os.utime(s.dir + '/gcodes/bad;name.gcode', (1, 1))
    def up(s): s.kl = subprocess.Popen([B + '/venv/bin/python', B + '/k/klippy/klippy.py', s.dir + '/printer.cfg', '-a', s.sock, '-l', s.log], stderr=open(s.dir + '/err', 'w')); s.connect()
    def connect(s):
        for _ in range(300):
            try: s.c = socket.socket(socket.AF_UNIX); s.c.connect(s.sock); s.c.settimeout(90); s.buf = b''; s.n = 0; i = s.call('info')
            except (OSError, ConnectionError): time.sleep(.1); continue
            if i['state'] == 'ready': time.sleep(1.5); return
            if i['state'] == 'error': raise SystemExit(i['state_message'])
            time.sleep(.2)
        raise SystemExit('klippy did not start: ' + open(s.log).read()[-1500:])
    def post(s, m, **p): s.n += 1; s.c.send(json.dumps({'id': s.n, 'method': m, 'params': p}).encode() + b'\x03'); return s.n
    def call(s, m, **p):
        n = s.post(m, **p)
        while True:
            while b'\x03' not in s.buf:
                d = s.c.recv(65536)
                if not d: raise ConnectionError
                s.buf += d
            x, s.buf = s.buf.split(b'\x03', 1); j = json.loads(x)
            if j.get('id') == n: return j.get('result', j.get('error'))
    def g(s, script): return s.call('gcode/script', script=script)
    def st(s, o, k): return s.call('objects/query', objects={o: None})['status'][o][k]
    def spy(s): return s.call('spy')
    def pin(s, p, v): os.write(s.fd, bytes((p, v)))
    def turn(s, d=1):
        a, b = (30, 26) if d > 0 else (26, 30)
        for x in ((a, 1), (b, 1), (a, 0), (b, 0)): s.pin(*x); time.sleep(.012)
    def press(s, t=.06): s.pin(18, 1); time.sleep(t); s.pin(18, 0); time.sleep(.25)
    def hold(s): s.press(1.)
    def rows(s): time.sleep(.13); return s.spy()['rows']
    def cur(s): return next((r[1:].strip() for r in s.rows() if r[0] in '>*'), None)
    def to(s, text):
        """Turn the knob until the cursor is on the line that starts so"""
        for d in (1, -1):
            last, same = None, 0
            while same < 2:
                c = s.cur()
                if c and c.startswith(text): return s
                r = s.rows(); same = same + 1 if r == last else 0; last = r; s.turn(d)
        raise AssertionError('no line %r on %r' % (text, s.rows()))
    def go(s, *path):
        for t in path: s.to(t).press(); time.sleep(.55)
        return s
    def wait(s, f, t=60, what=''):
        e = time.time() + t
        while time.time() < e:
            if f(): return True
            time.sleep(.1)
        raise AssertionError('timeout %s %r' % (what, s.rows()))
    def open(s):
        if not s.spy()['running']: s.press()
        return s
    def close(s):
        for _ in range(8):
            if not s.spy()['running']: return s
            s.hold(); time.sleep(.7)
        raise AssertionError('menu does not close %r' % s.rows())
    def sees(s, t): return any(t in r for r in s.rows())
    def bad(s): return [l.rstrip() for l in open(s.log, errors='replace') if any(w in l for w in ('Traceback', 'Internal error', 'Unhandled', 'drawing error', 'Error during', 'ender3_menu: error', 'blueprint_lcd: error', 'Timer too close'))]
    def state(s): return [float(x) for x in open(s.dir + '/state').read().split()]
    def stop(s):
        for p in (s.kl, s.mcu):
            if p and p.poll() is None: p.kill(); p.wait()
def noprobe(t):
    import re
    for sec in ('bltouch', 'safe_z_home', 'screws_tilt_adjust'): t = re.sub(r'(?ms)^\[%s\]\n.*?(?=^\[)' % sec, '', t)
    return t.replace('endstop_pin: probe:z_virtual_endstop\nposition_min: -3', 'endstop_pin: ^PA7\nposition_endstop: 0\nposition_min: -3')
