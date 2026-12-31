"""The Minimal theme: every page small enough for the cable, a quick answer to every click, no text cut or on top
of other text, and the same buttons as Original.  python3 tests/minimal.py [folder for pictures]"""
import asyncio, os, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from fake import Fake, G
from blueprint.app import App, settings; from blueprint.page import Page, Painter, hits; from blueprint.panel import Panel; from blueprint.theme import ORIGINAL; from blueprint import dwin as d, screens as S
PAGE, FIRST = 3800, 450
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None; bad = []; sizes = {}; quick = {}; cut = []


def watch_text():
    old = Page.text
    def text(self, x, y, s, font=2, c=0, bg=None, align='left', w=0):
        cw, ch = d.FONTS[font]; n = len(str(s)) * cw
        if self.look is not ORIGINAL and (w and n > w or not w and x + n > d.W - 8 or x < 0 or y + ch > d.H): cut.append(str(s))
        old(self, x, y, s, font, c, bg, align, w)
    Page.text = text


def ids(s, look, draw):
    p = Page(s.night, look); p.sel = s.sel; p.editing = s.editing; draw(p); return [t[0] for t in p.targets]


async def main():
    port = 7700 + os.getpid() % 90; sock = os.path.join(tempfile.mkdtemp(), 'k.sock'); f = Fake(sock, port); await f.up(); c = settings(None); c.update(klipper=sock, moonraker='http://127.0.0.1:%d' % port, sleep_idle=0, sleep_print=0, sleep_dry=0, theme='minimal')
    a = App(c, None, False, Panel()); asyncio.ensure_future(a.main()); watch_text()
    if d.small: print('a small screen keeps Original')
    async def until(q, t=40):
        e = time.time() + t
        while not q():
            if time.time() > e: raise AssertionError('timeout')
            await asyncio.sleep(.02)
    def look(n):
        """The page as it is now: size, text, buttons, and what a turn of the knob sends first."""
        cut.clear(); s, p = a.page(); mine = p.look is not ORIGINAL
        if mine == d.small: bad.append((n, 'wrong theme'))
        out, _ = Painter().update(p.copy(), s.name(), 10 ** 9); sizes[n] = len(out); panel = Panel(); panel.show(out + d.UPDATE); SHOTS and panel.view().save('%s/%s.png' % (SHOTS, n)); bad.extend((n, e) for e in panel.errors)
        if d.small: return
        if len(out) > PAGE: bad.append((n, '%d bytes for the page' % len(out)))
        first, _ = Painter().update(p.copy(), s.name(), 300); quick[n + ', opening'] = len(first)
        if cut: bad.append((n, 'text cut: %s' % cut))
        t = [it for it in p.items if it.geo and it.geo[0] in ('text', 'letters')]
        for i, x in enumerate(t):
            for y in t[i + 1:]:
                if hits(x.box, y.box) and not x.geo[0] == y.geo[0] == 'letters': bad.append((n, 'text on text: %s, %s' % (x.geo[3], y.geo[3])))
        if not s.editing:
            m, o = [t[0] for t in p.targets], ids(s, ORIGINAL, s.draw)
            if m != o: bad.append((n, 'buttons %s, in Original %s' % (m, o)))
        # every click from here, at the pace of a fast hand and in a print
        was = s.sel, s.editing, a.last_turn, a.value
        for step in (1, -1):
            s.sel, s.editing, _, a.value = was; painter = Painter(); painter.update(p.copy(), s.name(), 10 ** 9); a.turn(step); _, q = a.page()
            out, _ = painter.update(q.copy(), s.name(), 150 if a.P.active else 300); quick['%s, turn %+d' % (n, step)] = len(out)
        s.sel, s.editing, a.last_turn, a.value = was
    await until(lambda: a.P.link == 'ready' and a.P.files); await asyncio.sleep(.5)
    look('Home'); a.top.sel = 'Level'; look('Home_level'); files = a.P.files; a.P.files = []; a.go(S.Files(a)); look('Files_none'); a.P.files = None; look('Files_reading'); a.P.files = files; a.back(); a.go(S.Files(a)); s = a.top; a.page(); names = [x['path'] for x in files]
    for i, x in enumerate(names):
        s.sel = x; a.last_turn = 0; a.page(); real = os.path.exists(G + x)
        if real and not d.small: await until(lambda: x in a.fronts)
        if real or i in (1, len(names) - 1): await asyncio.sleep(.1); look('Files_%02d' % i)
    s.sel = 't'; look('Files_back'); a.back()
    f.put(print_stats={'state': 'printing', 'filename': 'Phone_stand_frame.gcode'}, extruder={'temperature': 148, 'target': 210}, heater_bed={'temperature': 52, 'target': 60}); await until(lambda: type(a.top) is S.Print and a.top.mode() == 'heating'); a.temps['nozzle'] = [(time.time() - 20 + k * 2.5, 100 + k * 6, 210) for k in range(8)]; look('Heating'); s = a.top
    for g, fr, dur in (('Phone_stand_frame.gcode', .003, 20), ('Phone_stand_frame.gcode', .4037, 19816), ('Phone_stand_cap_no_brim.gcode', .3, 3000), ('Sensor_snug_rings.gcode', .6, 3000), ('Sensor_fit_test_flat.gcode', .055, 160), ('Phone_stand_frame.gcode', .97, 46000)):
        f.begin(g, dur, fr); await asyncio.sleep(.1); fr == .003 and look('Print_start'); await until(lambda: (getattr(a.part, 'name', None) or ('',))[0] == g and a.part.state == 'ready' and a.part.layer and a.P.progress and abs(a.P.progress - fr) < .01); await asyncio.sleep(2.2); look('Print_%s_%d' % (g.split('.')[0], fr * 100))
    a.job_busy = 'Pausing'; look('Print_busy'); a.job_busy = None; f.begin('Phone_stand_frame.gcode', 19816, .4037); f.put(print_stats={'state': 'paused'}); await until(lambda: a.top.mode() == 'paused'); await asyncio.sleep(2.2); look('Paused'); f.put(print_stats={'state': 'printing'}); await until(lambda: a.top.mode() != 'paused')
    a.go(S.Tune(a)); s = a.top; look('Tune')
    for k in s.has() + ['z', 'k', 'm']: s.sel = k; look('Tune_' + k)
    s.sel = 'speed'; a.press(); a.turn(18); look('Tune_edit'); a.hold(); a.back()
    for k, v in quick.items():
        if v > FIRST: bad.append((k, '%d bytes before anything shows' % v))
    print('pages', len(sizes), 'largest', sorted(sizes.items(), key=lambda x: -x[1])[:4]); quick and print('first answer, largest', sorted(quick.items(), key=lambda x: -x[1])[:4])
    if a.panel.errors: bad.append(('panel', a.panel.errors))
    for b in bad: print('WRONG', *b)
    print('wrong:', len(bad) or 'none'); sys.stdout.flush(); os._exit(bool(bad))


async def run():
    try: await main()
    except BaseException:
        import traceback; traceback.print_exc(); sys.stdout.flush(); os._exit(1)
asyncio.run(run())
