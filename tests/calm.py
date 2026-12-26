"""A press must only do what the person saw: pages that change by themselves, turning while the knob is down, double presses.
python3 tests/calm.py"""
import asyncio, logging, os, sys, tempfile
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from fake import Fake
from blueprint.app import App, settings, CALM; from blueprint.panel import Panel; from blueprint import screens as S


async def main():
    logging.basicConfig(level=logging.WARNING); sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); port = 7700 + os.getpid() % 90; f = Fake(sock, port); await f.up(); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0)
    a = App(c, None, False, Panel()); asyncio.ensure_future(a.main()); bad = []
    def ok(what, good): print('ok   ' if good else 'WRONG', what); good or bad.append(what)
    async def rest(t=.15):
        await asyncio.sleep(t)
        while a.dirty.is_set() or not a.idle or a.waiting: await asyncio.sleep(.01)
    asked = lambda: [x for x in f.log if x.startswith('pause_resume')]
    while a.P.link != 'ready' or a.P.files is None: await asyncio.sleep(.05)
    await rest(1); f.begin('Phone_stand_frame.gcode', 3000, .3); await rest(.2); ok('the print page came by itself', type(a.top) is S.Print)
    a.knob(0, 1, False); await rest(.1); ok('a press right after it does nothing', type(a.top) is S.Print and not asked())
    await rest(CALM + .1); a.knob(0, 0, True); await asyncio.sleep(.05); sel = a.top.sel; a.knob(1, 0, True); await asyncio.sleep(.05); ok('a turn with the knob down does not move', a.top.sel == sel)
    a.knob(0, 1, False); a.knob(0, 1, False); await rest(.6); ok('a double press on Pause pauses once', asked() == ['pause_resume/pause'])
    await rest(CALM + .1); a.go(S.Tune(a)); await rest(CALM + .1); a.knob(0, 0, True); await asyncio.sleep(.05); f.put(print_stats={'state': 'complete'}); await rest(.2); n = len(f.log); top = a.top; a.knob(0, 1, False); await rest(.2)
    ok('a press begun on Tune does nothing on the page after the print', a.top is top and not [x for x in f.log[n:] if not x.startswith('/')])
    print('wrong:', bad or 'none'); sys.stdout.flush(); os._exit(bool(bad))
asyncio.run(main())
