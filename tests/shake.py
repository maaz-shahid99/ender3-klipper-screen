"""Turns the knob and changes pages at random while drawings are half finished. Afterwards the screen must look exactly like a fresh drawing.
python3 tests/shake.py [seed] [seconds]"""
import asyncio, collections, logging, os, random, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from PIL import ImageChops
from fake import Fake
from blueprint.app import App, settings; from blueprint.page import Painter; from blueprint.panel import Panel; from blueprint import dwin as d, screens as S
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 1; SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 40


async def main():
    logging.basicConfig(level=logging.ERROR); sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); port = 7900 + os.getpid() % 90; f = Fake(sock, port); await f.up(); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0)
    a = App(c, None, False, Panel()); asyncio.ensure_future(a.main()); rnd = random.Random(SEED)
    while a.P.link != 'ready' or a.P.files is None: await asyncio.sleep(.05)
    await asyncio.sleep(1); a.relay = False; await asyncio.sleep(.3)   # from here on this test draws, not the program
    pages = [getattr(S, n) for n in ('Files', 'Filament', 'Preheat', 'Move', 'LevelMenu', 'System', 'ScreenSet', 'Advanced', 'Nudge', 'Tune') if hasattr(S, n)]
    panel = Panel(); painter = Painter(); tries = collections.Counter(); bad = collections.Counter(); end = time.time() + SECONDS; saved = 0
    def step(budget):
        s, p = a.page(); out, more = painter.update(p, s.name(), budget); panel.show(out + d.UPDATE); return more
    def drain():
        a.last_turn = 0
        for _ in range(400):
            if not step(1500): return
        raise SystemExit('never finished: ' + a.top.name())
    printing = False
    while time.time() < end:
        if not printing and time.time() > end - SECONDS / 2:
            printing = True; f.begin('Phone_stand_frame.gcode', 19816, .4037); t = time.time()
            while (a.part.pic is None or a.part.z < 60) and time.time() - t < 15: await asyncio.sleep(.05)
        did = []
        if rnd.random() < .75:   # another page, or back to the first one
            if len(a.stack) > 1 and rnd.random() < .6: a.back(); did.append('back')
            else: q = rnd.choice(pages); a.go(q(a)); did.append('go ' + q.__name__)
        for _ in range(rnd.randint(1, 6)):
            for _ in range(rnd.randint(0, 5)): step(rnd.choice((150, 300, 300, 700, 1500)))
            a.top.editing = False; a.turn(rnd.choice((1, 1, -1, 2))); did.append('turn'); a.last_turn = rnd.choice((time.time(), 0))
        drain(); s, p = a.page(); clean = Panel(); b, _ = Painter().update(p, s.name(), 10 ** 9); clean.show(b + d.UPDATE); k = s.name(); tries[k] += 1
        box = ImageChops.difference(panel.view().convert('RGB'), clean.view().convert('RGB')).getbbox()
        if box:
            bad[k] += 1
            if bad[k] <= 2: print('DIFFERENT', k, box, did, flush=True)
            if os.environ.get('SHOTS') and saved < 6: saved += 1; panel.view().save('%s/bad-%d-%d-%s.png' % (os.environ['SHOTS'], SEED, saved, k)); clean.view().save('%s/bad-%d-%d-%s-clean.png' % (os.environ['SHOTS'], SEED, saved, k))
            painter.reset()
        if len(a.stack) > 5: del a.stack[1:-1]
        await asyncio.sleep(0)
    print('seed', SEED, 'tries', dict(tries)); print('wrong', dict(bad) or 'none', 'panel errors', panel.errors[:2] or 'none', flush=True); os._exit(bool(bad or panel.errors))
asyncio.run(main())
