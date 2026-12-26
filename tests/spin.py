"""How long after a click of the knob does the screen show it? A pretend printer and a screen that takes its bytes at a given speed.
python3 tests/spin.py [bytes per second]"""
import asyncio, logging, os, statistics as st, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from fake import Fake
from blueprint.app import App, settings; from blueprint.panel import Panel; from blueprint import screens as S
RATE = int(sys.argv[1]) if len(sys.argv) > 1 else 10000


class Slow(App):
    """Sends like the real relay: the program hears back when the bytes have gone out."""
    clicks = 0; shown = (); look = None
    async def send(self, data):
        self.sent += len(data); self.panel.feed(data); self.idle = False; self.last_send = time.time(); n = self.clicks; self.look and self.look()
        def done(): self.idle = True; self.shown = (*self.shown, (time.time(), n)); self.touch()
        self.loop.call_later(len(data) / RATE, done)


async def main():
    logging.basicConfig(level=logging.WARNING); sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); port = 7900 + os.getpid() % 90; f = Fake(sock, port); await f.up(); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0)
    a = Slow(c, None, False, Panel()); asyncio.ensure_future(a.main())
    async def rest():
        await asyncio.sleep(.45)
        while a.dirty.is_set() or not a.idle or a.waiting: await asyncio.sleep(.01)
    while a.P.link != 'ready' or a.P.files is None: await asyncio.sleep(.05)
    await rest(); worst = 0
    for name, page in (('Menu', None), ('Files', S.Files), ('Preheat', S.Preheat), ('Level', S.LevelMenu), ('System', S.System), ('Screen', S.ScreenSet)):
        if page: a.go(page(a))
        await rest(); lat = []; full = []; size = a.sent
        # quick spins with short stops: the stop lets a picture start loading, the next click must not wait for it
        for burst in (3, 3, -3, -3, 2, -2):
            for _ in range(abs(burst)):
                a.shown = (); t = time.time(); a.clicks += 1; n = a.clicks; a.knob(1 if burst > 0 else -1, 0, False); await asyncio.sleep(.06)
                lat.append((t, n)); keep = a.shown
                lat[-1] = (t, n, next((x for x, m in keep if m >= n), None))
                if lat[-1][2] is None:
                    while not any(m >= n for _, m in a.shown) and (a.dirty.is_set() or not a.idle or a.waiting or time.time() - t < .1): await asyncio.sleep(.002)
                    lat[-1] = (t, n, next((x for x, m in a.shown if m >= n), None))
            await asyncio.sleep(.4)
        t = time.time(); await rest(); ms = [round((e - t0) * 1000) for t0, _, e in lat if e]; worst = max(worst, max(ms))
        print('%-8s click shown after: median %4d ms, worst %4d ms   %6d bytes, all drawn %.1f s after the last stop' % (name, st.median(ms), max(ms), a.sent - size, time.time() - t), flush=True); page and a.back()
    # back on the print page: the numbers must not wait for the picture of the part
    global RATE
    RATE = 4000; f.begin('Phone_stand_frame.gcode', 19816, .4037)
    while a.part.pic is None or a.part.z < 60: await asyncio.sleep(.05)
    await asyncio.sleep(1); await rest(); info = lambda: a.panel.shown.crop((0, 337, 272, 480)).tobytes(); want = info(); a.go(S.Tune(a)); await rest(); seen = []
    a.look = lambda: seen or info() != want or seen.append(time.time()); a.back(); t = time.time(); await asyncio.sleep(.1)
    while a.dirty.is_set() or not a.idle or a.waiting: await asyncio.sleep(.003)
    seen = seen and seen[0] - t
    print('Print    at 4000 bytes/s: numbers and buttons after %s s, everything after %.1f s' % (seen and round(seen, 2), time.time() - t), flush=True)
    print('panel errors', a.panel.errors[:3] or 'none', ' worst', worst, 'ms', flush=True); os._exit(bool(a.panel.errors))
asyncio.run(main())
