"""The whole way to a screen that behaves like the real one: it draws slowly, holds 4000 bytes and silently loses the rest.
Pages are left and the knob is turned while they are still being drawn. python3 tests/weak.py [seed] [seconds] [mute] [noisy]
noisy: one answer in ten has a damaged byte, one in ten never arrives, one in twenty comes late."""
import asyncio, base64, collections, logging, os, random, statistics as st, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from PIL import ImageChops
from fake import Fake
from blueprint.app import App, settings; from blueprint.page import Painter; from blueprint.panel import Panel; from blueprint import dwin as d, screens as S
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 1; SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 45; MUTE = 'mute' in sys.argv; NOISY = 'noisy' in sys.argv; dice = random.Random(SEED); again = []
LINK, DRAW, HOLD = 10000, 3400, 4000   # measured on a TJC4827X243_011: about 3400 bytes a second, losses above 4000 waiting


class Weak:
    def __init__(self): self.panel = Panel(); self.queue = b''; self.wait = b''; self.lost = 0; self.send = None; self.got = self.done = 0; self.marks = []; self.most = 0
    def __call__(self, m, p, send):
        if m.endswith('subscribe'): t = p['response_template']; self.send = lambda e: send(dict(t, params=e)); return {'usable': True}
        b = base64.b64decode(p['data']); self.queue += b; self.got += len(b); self.marks.append([time.time(), self.got, None]); return {}
    async def run(self):
        last = time.time(); a = c = 0.
        while True:
            await asyncio.sleep(.004); now = time.time(); a = min(a + (now - last) * LINK, 500); c = min(c + (now - last) * DRAW, 200); last = now
            n = int(a); b, self.queue = self.queue[:n], self.queue[n:]; a -= n
            if b:
                room = HOLD - len(self.wait); self.lost += max(0, len(b) - room); self.done += max(0, len(b) - room); self.wait += b[:max(0, room)]; self.most = max(self.most, len(self.wait))
                if not self.queue: self.send({'idle': True})
            while True:   # whole commands only
                j = self.wait.find(d.TAIL)
                if j < 0 or j + 4 > c: break
                f, self.wait = self.wait[:j + 4], self.wait[j + 4:]; c -= len(f); self.done += len(f); self.panel.feed(f)
                if f == d.HELLO and not MUTE:
                    r = bytearray(d.ANSWER + d.TAIL); x = dice.random() if NOISY else 1; say = lambda r=r: self.send({'reply': base64.b64encode(bytes(r)).decode()})
                    if x < .1: r[dice.randrange(8)] ^= 1 << dice.randrange(8)
                    if x < .1 or x >= .25: say()
                    elif x >= .2: asyncio.get_running_loop().call_later(dice.uniform(.5, 1.5), say)
            for k in self.marks:
                if k[2] is None and self.done >= k[1]: k[2] = now


async def main():
    logging.basicConfig(level=logging.INFO, format='%(message)s'); logging.getLogger().handlers[0].addFilter(lambda r: 'drawing again' not in r.getMessage() or again.append(1)); sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); port = 7900 + os.getpid() % 90; f = Fake(sock, port); w = f.lcd = Weak(); await f.up(); asyncio.ensure_future(w.run()); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0)
    a = App(c, None, False, None); asyncio.ensure_future(a.main()); rnd = random.Random(SEED)
    async def rest():
        await asyncio.sleep(.35)
        while a.dirty.is_set() or not a.idle or a.waiting or w.queue or w.wait: await asyncio.sleep(.01)
    while a.P.link != 'ready' or a.P.files is None: await asyncio.sleep(.05)
    await rest(); pages = [S.Move, S.Files, S.Preheat, S.LevelMenu, S.System, S.ScreenSet, S.Filament, S.Tune]; tries = collections.Counter(); bad = collections.Counter(); ms = []; end = time.time() + SECONDS
    while time.time() < end:
        for go in (lambda q=rnd.choice(pages): a.go(q(a)), a.back):
            go()
            for _ in range(rnd.randint(1, 4)):
                await asyncio.sleep(rnd.uniform(.02, .6)); t = time.time(); n = len(w.marks); a.top.editing = False; a.knob(rnd.choice((1, 1, -1)), 0, False); await asyncio.sleep(.03); ms.append((t, n))
            await rest(); s, p = a.page(); clean = Panel(); b, _ = Painter().update(p, s.name(), 10 ** 9); clean.show(b + d.UPDATE); tries[s.name()] += 1
            box = ImageChops.difference(w.panel.view().convert('RGB'), clean.view().convert('RGB')).getbbox()
            if box: bad[s.name()] += 1; bad[s.name()] < 2 and print('WRONG', s.name(), box, flush=True); a.repaint(); await rest()
    lat = [round((k[2] - t) * 1000) for t, n in ms for k in w.marks[n:n + 1] if k[2]]
    print('seed %d%s: %d pages, wrong: %s, bytes lost: %d, drawn again: %d, most waiting: %d, click drawn after: median %d ms, worst %d ms' % (SEED, ' mute' if MUTE else ' noisy' if NOISY else '', sum(tries.values()), dict(bad) or 'none', w.lost, len(again), w.most, st.median(lat), max(lat)), flush=True); os._exit(bool(bad))
asyncio.run(main())
