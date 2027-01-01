"""Every screen. Layouts follow the design canvas; comments name the design where useful."""
import math, os, time
from . import art, dwin as d
from .page import *
from . import REPO, __version__ as VERSION
from .printer import clock, hm, pretty

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets')


class Screen:
    kind = None; night = False; sel = None; editing = False
    def __init__(self, app): self.a = app; self.P = app.P; self.off = 0; self.old = {}
    def name(self): return self.kind or type(self).__name__
    def draw(self, p): ...
    def back(self): self.a.back()
    def turn(self, n): return False       # True = handled here instead of moving the selection
    def leave(self): ...

    def listing(self, p, items, top, h, show, **k):
        """A list longer than the screen: everything can be selected, some of it is drawn."""
        if p.sel == 't': self.off = 0
        ids = [i[0] for i in items]; cur = ids.index(p.sel) if p.sel in ids else (0 if p.sel is None else None)
        if cur is not None: self.off = min(max(self.off, cur - show + 1), cur)
        self.off = max(0, min(self.off, len(items) - show)); vis = items[self.off:self.off + show]
        for it in items[:self.off]: p.target(it[0], it[3])
        p.rows(vis, top, h, **k)
        for it in items[self.off + show:]: p.target(it[0], it[3])
        if len(items) > show:
            y0, H = top + 2, show * h - 4; a = H * self.off / len(items); b = H * (self.off + show) / len(items); p.fill(268, int(y0 + a), 3, max(6, int(b - a)), LINE)


def temps(p, P, y, label='Bed'): ...


def percent(P): return min(99, int(P.progress * 100)) if P.active else 100


def job_cells(p, P, pct_color=YELLOW, left=None):
    """The title block under every printing screen."""
    pct = percent(P); L = P.left; n, nt = P.nozzle; b, bt = P.bed
    p.first = 1   # as important as the buttons: drawn before everything above it
    p.fill(0, 336, 130, 101, NAVY, LINE); p.text(8, 341, 'Printed', 1, LINE, NAVY); p.text(8, 364, '%d%%' % pct, 9, pct_color, NAVY)
    if left: p.cell(129, 336, 143, 51, left[0], left[1], 3)
    else: p.cell(129, 336, 143, 51, 'Left, %s' % clock(time.time() + L) if L is not None else 'Left', hm(L) if L is not None else '--', 3)
    p.cell(129, 386, 72, 51, 'Nozzle', '%d°' % round(n), 4, YELLOW if nt and abs(n - nt) > 5 else WHITE); p.cell(200, 386, 72, 51, 'Bed', '%d°' % round(b), 4, YELLOW if bt and abs(b - bt) > 4 else WHITE); p.first = 0


class Loading(Screen):
    def draw(self, p):
        art.printer(p); p.text(12, 252, self.a.conf['name'], 5); p.text(12, 294, 'Starting up', 2, LINE); st = self.P.link
        steps = [('Computer', st != 'offline'), ('Klipper', st in ('ready',)), ('Printer board', st == 'ready')]; n = sum(s for _, s in steps)
        p.bar(16, 338, 240, (n + .6) / 3.6); now = True
        for i, (a, ok) in enumerate(steps):
            c = WHITE if ok else YELLOW if now else LINE; p.text(14, 366 + i * 32, a, 2, c); p.text(14, 366 + i * 32, 'Ready' if ok else 'Connecting' if now else 'Waiting', 2, c, align='right', w=244)
            if not ok: now = False
    def back(self): ...


class Offline(Screen):
    def draw(self, p):
        art.printer(p); p.fill(96, 222, 80, 24, NAVY); p.line([(50, 234), (104, 234)], YELLOW, 2); p.line([(168, 234), (222, 234)], YELLOW, 2); p.line([(112, 226), (124, 242)], YELLOW, 2); p.line([(148, 226), (160, 242)], YELLOW, 2)
        p.text(12, 262, 'No connection', 5); p.para(12, 302, "Klipper isn't answering. The screen keeps trying.", 2); p.text(12, 400, 'Trying again...', 2, YELLOW)
    def back(self): ...


class Error(Screen):
    def name(self): return 'Away' if self.a.away() else 'Error'
    def draw(self, p):
        if self.a.away():
            art.printer(p); p.text(12, 262, 'Printer is off', 5); p.para(12, 302, 'Switch it on, or check its USB cable. It connects again by itself.', 2); p.text(12, 390, 'Looking for it...', 2, YELLOW); p.acts([('r', 'Try now', self.restart)]); return
        art.printer(p); p.fill(56, 70, 161, 97, NAVY, RED, 2); art.warn(p, 136, 120, 1.0, RED)
        p.text(12, 248, 'Printer stopped', 5, RED); msg = self.P.g('webhooks', 'state_message', 'Klipper reported a problem.').strip().split('\n')
        first, more = self.a.explain(msg); y = p.para(12, 290, first, 2, WHITE)
        if y < 400: p.para(12, y + 8, more, 1)
        p.acts([('r', 'Restart', self.restart), ('d', 'Details', lambda: self.a.go(Text(self.a, 'Details', ' '.join(msg))))], RED)
    def restart(self): self.a.restart('FIRMWARE_RESTART')
    def back(self): ...


class Text(Screen):
    def __init__(self, a, title, body): super().__init__(a); self.t, self.b = title, body
    def draw(self, p):
        p.head(self.t); ls = wrap(self.b, 31)[:22]
        for i, l in enumerate(ls): p.text(12, 44 + i * 17, l, 1, LINE)
        p.acts([('b', 'Back', self.back)])


class Menu(Screen):
    def draw(self, p):
        a = self.a
        # The drawing follows when the knob rests, so that the menu itself keeps up
        if time.time() - a.last_turn > .2 or not self.old.get('m'): self.old['m'] = p.sel or 'Print'
        else: a.loop.call_later(.22, a.touch)
        art_sel = self.old['m']
        spots = {'Print': (137, 174, 20, 164), 'Filament': (81, 29, 40, 29), 'Preheat': (144, 155, 250, 155), 'Move': (206, 128, 250, 104), 'Level': (94, 198, 20, 204), 'System': (214, 218, 250, 206)}
        art.printer(p, art_sel == 'Filament'); names = list(spots)
        for i, n in enumerate(names): x, y, X, Y = spots[n]; p.line([(x, y), (X, Y)], YELLOW if n == art_sel else LINE); p.balloon(X, Y, i + 1, n == art_sel)
        p.rows([(n, '%d %s' % (i + 1, n), sub, go) for i, (n, sub, go) in enumerate(self.entries())], 246, 39)
    def entries(self):
        P, a = self.P, self.a; dry = P.drying(); f = len(P.files or [])
        sub = {'Print': '%d files' % f if P.files is not None else '', 'Filament': 'Drying, ' + hm(dry['start'] + dry['total'] - time.time()) if dry else 'Load, dry' if P.can_dry else 'Load, unload', 'Preheat': '%d° / %d°' % (round(P.nozzle[0]), round(P.bed[0])) if 'heater_bed' in P.cfg else '%d°' % round(P.nozzle[0]), 'Move': 'X Y Z, home', 'Level': ', '.join((['screws'] if corner(P) and P.has_probe else []) + (['map'] if 'bed_mesh' in P.cfg and P.has_probe else []) or ['nozzle height']).capitalize(), 'System': 'See Setup' if any(s == 'needed' for _, s, _ in P.setup()) else 'Power was low' if a.low_power() else 'Info, restart'}
        go = {'Print': Files, 'Filament': Filament, 'Preheat': Preheat, 'Move': Move, 'Level': LevelMenu, 'System': System}
        return [(n, sub[n], lambda c=go[n]: a.go(c(a))) for n in go]
    def back(self): self.a.sleep()


class Confirm(Screen):
    """A question with two answers. The safe one is selected first."""
    def __init__(self, a, title, body, yes, act, no='Back', safe=True, icon='warn', color=YELLOW, other=None):
        super().__init__(a); self.t, self.b, self.yes, self.act, self.no, self.icon, self.color, self.other = title, body, yes, act, no, icon, color, other; self.sel = 'n' if safe else 'y'
    def name(self): return 'Confirm' + self.t
    def draw(self, p):
        if self.icon == 'warn': art.warn(p, 136, 112, 1.6, self.color)
        elif self.icon == 'save':
            p.shape([(76, 44), (168, 44), (200, 76), (200, 178), (76, 178)], BLUE, WHITE); p.line([(168, 44), (168, 76), (200, 76)]); p.fill(100, 128, 77, 51, NAVY, WHITE); p.line([(138, 66), (138, 112)], YELLOW, 3); p.line([(126, 100), (138, 112), (150, 100)], YELLOW, 3)
        elif self.icon == 'bed':
            p.shape([(136, 70), (250, 128), (136, 186), (22, 128)], BLUE, WHITE); p.line([(22, 128), (22, 138), (136, 196), (250, 138), (250, 128)]); p.line([(136, 186), (136, 196)])
            for q in (((136, 86), (218, 128)), ((218, 128), (136, 170)), ((136, 170), (54, 128)), ((54, 128), (136, 86))): p.dash(*q)
            p.line([(136, 36), (136, 104)], YELLOW, 2); p.line([(126, 94), (136, 104), (146, 94)], YELLOW, 2)
        p.text(12, 206, self.t, 5 if len(self.t) <= 15 else 3); p.para(12, 248, self.b, 2)
        go = lambda f: (self.a.back(), f and f())
        items = [('y', self.yes, lambda: go(self.act), self.color)]
        if self.other: items.append(('o', self.other[0], lambda: go(self.other[1])))
        p.acts(items + ([('n', self.no, self.back)] if self.act else []))


class Working(Screen):
    """Shown while the printer does something and can't take other orders."""
    def __init__(self, a, title, body='', progress=None, stop=True): super().__init__(a); self.t, self.b, self.pr, self.t0, self.stop = title, body, progress, time.time(), stop
    def draw(self, p):
        art.printer(p); p.text(12, 260, self.t, 5 if len(self.t) <= 15 else 3); p.para(12, 298, self.b, 2)
        f = self.pr() if self.pr else 1 - math.exp(-(time.time() - self.t0) / 20); p.bar(16, 356, 240, round(f, 2)); p.text(12, 376, 'Keep your hands clear', 2, WHITE); p.acts(self.a.ways_out() if self.stop else [('s', 'Emergency stop', self.a.ask_stop)])
    def back(self): self.a.cancel() if self.stop else self.a.ask_stop()


class Restarting(Screen):
    """Stays up while Klipper restarts: nothing can be drawn until it is back."""
    def __init__(self, a, title, body, takes=10): super().__init__(a); self.t, self.b, self.gone, self.t0, self.takes = title, body, False, time.time(), takes
    def name(self): return 'Restarting' + self.t
    def draw(self, p): art.printer(p); p.text(12, 262, self.t, 5); p.para(12, 302, self.b, 2); p.text(12, 400, 'Back in about %s' % ('a minute' if self.takes > 30 else '%d seconds' % self.takes), 2, YELLOW)
    def back(self): ...


# ---------------------------------------------------------------- printing
class Files(Screen):
    def draw(self, p):
        a, P = self.a, self.P; fs = P.files
        if not fs:
            p.shape([(86, 48), (158, 48), (190, 80), (190, 188), (86, 188)], BLUE, WHITE); p.line([(158, 48), (158, 80), (190, 80)])
            for y, x in ((112, 170), (134, 170), (156, 146)): p.dash((106, y), (x, y))
            t, b = self.empty(); p.text(12, 214, t, 5); p.para(12, 256, b); p.acts([('b', 'Back', self.back)]); return
        p.start = fs[0]['path']; p.sel = p.sel or p.start; p.top_back(self.back)
        items, cur = self.entries(p); m = a.want_meta(cur); i = [f['path'] for f in fs].index(cur)
        for f in fs[max(0, self.off - 1):self.off + 7]: a.want_meta(f['path'])
        p.text(12, 12, '%d of %d' % (i + 1, len(fs)), 1, LINE)
        # Previews are large: while the knob is turning keep the last one, and fetch the new one when it rests
        if time.time() - a.last_turn > .3 or not self.old.get('p'): self.old['p'] = cur
        else: a.loop.call_later(.32, a.touch)
        pic = a.photo(self.old['p'], 218, 152, 27, 38)
        if pic: p.picture(27, 38, pic)
        else: art.cube(p, 82, 44, 190, 176)
        if m: p.text(12, 196, ', '.join(x for x in (hm(m['estimated_time']) if m.get('estimated_time') else '', '%d g' % round(m['filament_weight_total']) if m.get('filament_weight_total') else '', '%.1f mm tall' % m['object_height'] if m.get('object_height') else '') if x), 1, LINE)
        self.listing(p, items, 220, 43, 5); p.acts([('b', 'Back', self.back)])
    def empty(self):
        if self.P.files is not None: return 'No files yet', 'Send one from OrcaSlicer or Mainsail and it appears here.'
        return ('Reading files', 'One moment.') if self.a.web_ok else ('No answer', 'Moonraker is not running. It keeps the files and starts prints. Restart the computer, or look in Mainsail.')
    def entries(self, p):
        """All files, and the one the page is about: the selected one, or the last one before Back was."""
        a, P = self.a, self.P; items = []; p.start = P.files[0]['path']; p.sel = p.sel or p.start
        for f in P.files: e = (P.meta.get(f['path']) or {}).get('estimated_time'); items.append((f['path'], pretty(f['path']), hm(e).replace(' ', '') if e else '', lambda f=f: a.go(File(a, f['path']))))
        have = {i[0] for i in items}; cur = p.sel if p.sel in have else self.old.get('f') if self.old.get('f') in have else p.start; self.old['f'] = cur; return items, cur


class File(Screen):
    def __init__(self, a, path): super().__init__(a); self.path = path; a.want_meta(path)
    def draw(self, p):
        m = self.P.meta.get(self.path) or {}; p.head(pretty(self.path)[:21]); pic = self.a.photo(self.path, 200, 204, 14, 40)
        if pic: p.picture(14, 40, pic)
        else: art.cube(p, 54, 56, 190, 228)
        if m.get('object_height'): p.dimv(246, 45, 243); p.line([(222, 45), (254, 45)], LINE); p.line([(222, 243), (254, 243)], LINE); s = '%.0f' % m['object_height']; p.fill(230, 134, 34, 18, NAVY); p.text(230, 135, s, 1, LINE, align='center', w=34)
        g = m.get('filament_weight_total'); p.grid2([('Time', hm(m['estimated_time']) if m.get('estimated_time') else '--', 0), ('Filament', '%d g' % round(g) if g else '--', 0), ('Nozzle', '%d°' % m['first_layer_extr_temp'] if m.get('first_layer_extr_temp') else '--', 0), ('Bed', '%d°' % m['first_layer_bed_temp'] if m.get('first_layer_bed_temp') else '--', 0)], 268, 56)
        h = self.a.history(self.path); p.text(12, 392, 'Printed before, took %s' % hm(h) if h else 'Not printed yet', 1, LINE); p.acts([('p', 'Print', self.go), ('b', 'Back', self.back)])
    def ask(self):
        a, m = self.a, self.P.meta.get(self.path) or {}
        ask = lambda: a.go(Confirm(a, 'Bed clear?', 'Remove the last part and the priming lines. The bed slides far forward.', 'Yes, print', lambda: a.start(self.path), icon='bed'))
        if a.low_power(now=True) and (m.get('estimated_time') or 0) > 3600: a.go(Confirm(a, 'Low power', "The computer isn't getting enough power right now. A long print could stop partway. Use a 5 V, 2.5 A supply with a short cable.", 'Print anyway', ask))
        else: ask()
    def go(self): self.a.do('print', self.ask, self.path)


class Print(Screen):
    """One screen for the whole print: heating, tall, wide or flat part, paused."""
    def __init__(self, a): super().__init__(a); self.paused_at = None
    def mode(self): P = self.P; return 'paused' if P.job == 'paused' else 'heating' if P.heating else self.a.part.shape or 'drawing' if self.a.part.state == 'ready' else 'drawing'
    def name(self): return 'Print' + self.mode()

    def draw(self, p):
        a, P, w = self.a, self.P, self.a.part; m = self.mode()
        if m == 'heating': return self.heat(p)
        self.pause_clock(m)
        z = P.g('gcode_move', 'gcode_position', [0, 0, 0, 0])[2]; h = w.height or (P.meta.get(P.file) or {}).get('object_height') or 0
        if w.state != 'ready' or not w.pic:
            art.cube(p, 46, 56, 226, 256); ph = a.photo(P.file, 176, 176, 48, 70)
            if ph: p.picture(48, 70, ph)
            p.text(12, 284, 'Drawing your part' if w.state == 'drawing' else 'Layer height %.2f mm' % z, 2)
        elif w.shape == 'flat':
            p.head('Layer %d of %d' % (w.layer, w.layers)); p.picture(w.x, w.y, w.pic); p.dimh(18, 254, 272); s = '%.1f mm' % (w.part.x1 - w.part.x0); p.fill(96, 262, 80, 20, NAVY); p.text(96, 264, s, 1, LINE, align='center', w=80); p.text(12, 296, 'This layer, %d%% drawn' % round(w.frac * 100), 2, LINE)
        else:
            top, now = w.tip, min(w.base, round(w.base - w.z * w.up))
            if w.shape == 'tall':
                p.line([(w.right, top), (262, top)], LINE); p.line([(w.right, w.base), (262, w.base)], LINE); p.dimv(256, top, w.base)
                if m == 'paused': p.text(164, 176, 'Paused', 4, YELLOW, align='right', w=84); p.text(164, 208, '%.1f mm' % w.z, 1, WHITE, align='right', w=84); art.hot(p, 208, 130, YELLOW, 1.2, 2)
                else:
                    ty = max(now + 4 if now + 64 < w.base else now - 62, top + 34); p.text(168, top + 12, '%.1f' % w.height, 1, LINE, align='right', w=82); p.line([(163, now), (196, now)], YELLOW)
                    if w.base - now > 20: p.dimv(176, now, w.base, YELLOW)
                    p.text(184, ty, '%.1f' % w.z, 3, YELLOW); p.text(184, ty + 24, 'Layer', 1); p.text(184, ty + 40, w.layer, 2)
                p.picture(w.x, w.y, w.pic)
            else:
                p.picture(w.x, w.y, w.pic)
                x = min(260, w.right + 20); p.line([(w.right, top), (x + 4, top)], LINE); p.line([(w.right, w.base), (x + 4, w.base)], LINE); p.dimv(x, top, w.base); p.text(x - 108, top - 19, '%.1f mm tall' % w.height, 1, LINE, align='right', w=112)
                if w.base - now > 20: p.dimv(x - 10, now, w.base, YELLOW)
                elif now < w.base - 1: p.line([(x - 10, now), (x - 10, w.base)], YELLOW); p.line([(x - 14, now), (x - 6, now)], YELLOW)
                if m == 'paused': p.text(12, 6, 'Paused', 3, YELLOW)
                p.text(12, 262, '%.1f mm' % w.z, 3, YELLOW); p.text(12, 292, 'Layer %d of %d' % (w.layer, w.layers), 2)
        if m == 'paused': job_cells(p, P, WHITE, self.pause_note())
        else: job_cells(p, P)
        self.acts(p, self.orders(m))

    def pause_clock(self, m): self.paused_at = (self.paused_at or time.time()) if m == 'paused' else None
    def pause_note(self):
        """Klipper switches the motors off in a long pause, and then the print is lost. Say how long there is."""
        if not self.P.homed(): return 'Motors are off', 'Print lost'
        s = self.a.resume_left()
        if s is not None and s < 7200: return 'Resume within', hm(s) if s >= 3600 else '%d min' % (s // 60) if s >= 60 else '%d s' % (s // 10 * 10)
        return 'Paused for', hm(time.time() - self.paused_at)
    def percent(self): return percent(self.P)
    def orders(self, m):
        a = self.a; stop = ('c', 'Cancel', self.cancel)
        if m == 'heating': return [stop]
        if m == 'paused': return [('r', 'Resume', lambda: a.do('resume', lambda: a.job('resume', 'Resuming'))), ('f', 'Filament', lambda: a.go(Filament(a))), stop]
        return [('p', 'Pause', lambda: a.job('pause', 'Pausing')), ('t', 'Tune', lambda: a.go(Tune(a))), ('s', 'Sleep', a.sleep), stop]

    def heat(self, p):
        P = self.P; (n, nt), (b, bt) = P.nozzle, P.bed; bed_ok = bt == 0 or b >= bt - 1.5; noz_ok = nt > 150 and n >= nt - 2; art.hot(p, 136, 128, YELLOW if not noz_ok else WHITE, 1.7, 2); art.bed(p, 36, 156, 201); not bed_ok and art.warmth(p, 196)
        p.cell(0, 210, 136, 76, 'Nozzle, to %d°' % nt if nt else 'Nozzle', '%d°' % round(n), 6, YELLOW if not noz_ok else WHITE); p.cell(135, 210, 137, 76, 'Bed, to %d°' % bt if bt else 'Bed', '%d°' % round(b), 6, YELLOW if not bed_ok else WHITE)
        now = True
        for i, (a, ok, eta) in enumerate(self.steps()):
            c = WHITE if ok else YELLOW if now else LINE; p.text(14, 300 + i * 32, a, 2, c); p.text(14, 300 + i * 32, eta, 2, c, align='right', w=244)
            if not ok: now = False
        self.acts(p, self.orders('heating'))
    def steps(self):
        """What happens before the first line: (name, done, how far)."""
        P = self.P; (n, nt), (b, bt) = P.nozzle, P.bed; bed_ok = bt == 0 or b >= bt - 1.5; r = self.a.rate; out = []; first = True
        for a, ok, eta in (('Bed', bed_ok, r('bed')), ('Nozzle', nt > 150 and n >= nt - 2, r('nozzle')), ('Home', P.homed() and bed_ok, ''), ('Priming lines', False, '')):
            out.append((a, ok, 'Ready' if ok else (eta or 'Now') if first else 'Next')); first = first and ok
        return out

    def acts(self, p, items):
        """An order was given and the printer has not followed it yet: say so, and take no second one."""
        a = self.a; p.acts([('w', a.job_busy, None), ('e', 'Emergency stop', a.ask_stop)] if a.job_busy else items)

    def cancel(self):
        dur = self.P.g('print_stats', 'print_duration'); self.a.go(Confirm(self.a, 'Cancel print?', "%s of printing will be lost. A cancelled print can't be resumed." % hm(dur) if dur > 60 else "A cancelled print can't be resumed.", 'Cancel it', lambda: self.a.job('cancel', 'Cancelling'), 'Keep going'))
    def back(self): self.a.sleep()


class Finished(Screen):
    def __init__(self, a, snap): super().__init__(a); self.f = snap
    def draw(self, p):
        a, P, f = self.a, self.P, self.f; w = a.part; tall = w.pic and w.shape == 'tall'; p.text(8 if tall else 12, 6, 'Finished', 4 if tall else 5, YELLOW)
        if w.pic and w.shape != 'flat': p.picture(268 - d.lx(w.pic.w) if tall else w.x, w.y if tall else w.y + 14, w.pic)
        else:
            ph = a.photo(f['file'], 200, 200, 36, 44); ph and p.picture(36, 44, ph)
        y = 330 if tall else 262
        if a.nudge and abs(a.nudge) > .001:
            p.fill(0, 330, 272, 106, NAVY, LINE); p.text(12, 338, 'Keep the new height?', 2); p.para(12, 362, 'You moved the nozzle %.3g mm %s. Saving restarts Klipper.' % (abs(a.nudge), 'closer' if a.nudge < 0 else 'away'), 1); p.acts([('y', 'Save it', a.save_nudge), ('n', 'Forget', self.forget)]); return
        if y == 262: p.text(12, 262, pretty(f['file'])[:25], 2); p.grid2([('Took', hm(f['dur']), 0), ('Filament', '%d g' % round(f['g']) if f['g'] else '%.1f m' % (f['mm'] / 1000), 0), ('Nozzle', '%d°' % round(P.nozzle[0]), 0), ('Bed', '%d°' % round(P.bed[0]), 0)], 288, 58); p.text(12, 408, 'Wait for the bed to cool' if P.bed[0] > 40 else 'Ready to take off', 1, LINE)
        else: p.grid2([('Took', hm(f['dur']), 0), ('Bed', '%d°%s' % (round(P.bed[0]), ', wait' if P.bed[0] > 40 else ''), 0)], 340, 58); p.text(12, 408, pretty(f['file'])[:30], 1, LINE)
        p.acts([('d', 'Done', a.home), ('a', 'Print again', lambda: a.go(File(a, f['file'])))])
    def forget(self): a = self.a; a.set_offset(a.z_offset() - a.nudge); self.sel = None
    def back(self): self.a.home()


# ---------------------------------------------------------------- tuning
class Tune(Screen):
    def __init__(self, a): super().__init__(a); self.start = self.snap(); self.mine = set()
    def snap(self): P = self.P; return {'speed': P.g('gcode_move', 'speed_factor', 1) * 100, 'flow': P.g('gcode_move', 'extrude_factor', 1) * 100, 'fan': P.g('fan', 'speed') * 100, 'nozzle': P.nozzle[1], 'bed': P.bed[1]}
    SPEC = {'speed': ('Speed', '%', 50, 150, 1, 'M220 S%d'), 'flow': ('Flow', '%', 80, 120, 1, 'M221 S%d'), 'fan': ('Fan', '%', 0, 100, 5, 'M106 S%d'), 'nozzle': ('Nozzle', '°', 150, 245, 1, 'SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d'), 'bed': ('Bed', '°', 0, 100, 1, 'SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=%d')}
    def spec(self, k):
        n, u, lo, hi, st, g = self.SPEC[k]; return n, u, max(lo, self.P.min_melt + 5) if k == 'nozzle' else lo, self.P.top_temp('extruder' if k == 'nozzle' else 'heater_bed') if k in ('nozzle', 'bed') else hi, st, g
    def has(self): return [k for k in self.SPEC if not (k == 'bed' and 'heater_bed' not in self.P.cfg or k == 'fan' and 'fan' not in self.P.cfg)]
    def edit(self, k):
        n, u, lo, hi, st, g = self.spec(k); return Edit(lambda: self.snap()[k], lambda v: (self.mine.add(k), self.a.tune(k, g % (round(v * 2.55) if k == 'fan' else round(v)), v)), st, lo, hi, live=True)
    def draw(self, p):
        v, k = self.values(p)
        n, u, lo, hi, _, _ = self.spec(k); p.text(14, 12, n + ', while printing' if self.P.active else n, 2, LINE); p.big(8, 40, '%d' % round(v[k]), u); p.ruler(174, lo, hi, self.start[k], v[k]); dl = round(v[k] - self.start[k])
        p.text(8, 192, lo, 1, LINE); p.text(204, 192, hi, 1, LINE, align='right', w=60)
        if dl: p.text(94, 192, '%+d' % dl, 1, YELLOW, align='center', w=84)
        p.rows([(q, self.SPEC[q][0], '%d%s' % (round(v[q]), self.SPEC[q][1]), self.edit(q)) for q in self.has()] + [('z', 'Z nudge', self.nudge()[2], self.nudge()[1])], 218, 36, vfont=2)
        if self.editing: p.fill(0, 436, 272, 44, NAVY); p.text(12, 448, 'Turn, then press to keep', 2, LINE)
        else: p.acts(self.orders())
    def values(self, p):
        """Every value as it is or is about to be, and the one the page is about."""
        v = dict(self.snap()); v.update({k: x for k, x in self.a.pending.items() if k in v}); k = p.sel if p.sel in self.SPEC else self.old.get('k', 'speed'); self.old['k'] = k
        if self.editing and p.sel == k: v[k] = self.a.value
        return v, k
    def nudge(self): return 'z', lambda: self.a.go(Nudge(self.a)), '%.3f mm' % self.P.g('gcode_move', 'homing_origin', [0, 0, 0, 0])[2]
    def orders(self): return [('k', 'Keep', self.back), ('u', 'Undo', self.undo), ('m', 'More', lambda: self.a.go(Advanced(self.a)))]
    def undo(self):
        for k in list(self.mine): self.edit(k).set(self.start[k])   # not what the print itself changed
        self.mine.clear()


class Nudge(Screen):
    """Live nozzle height. Saved only after the print, because saving restarts Klipper."""
    step = .01
    def __init__(self, a): super().__init__(a); self.z0 = self.z()
    def z(self): return self.a.z_offset()
    def move(self, v):
        if abs(self.z() + v) > .5 and abs(self.z() + v) > abs(self.z()): return self.a.notice('That is far', 'More than 0.5 mm from the saved height. Run the paper test instead.')
        self.a.do('nudge', lambda: self.a.set_offset(self.z() + v), v)
    def draw(self, p):
        z = self.z(); s = '%.3f' % z if abs(z) > .0005 else '0.000'; p.text(14, 12, 'Nozzle height', 2, LINE); p.num(12, 34, s, 'mm'); art.hot(p, 136, 222, WHITE, 2, 2); art.bed(p, 20, 238, 233); p.fill(40, 231, 95, 7, YELLOW); p.line([(150, 222), (226, 222)], LINE); p.line([(150, 238), (226, 238)], LINE); p.line([(214, 202), (214, 221)], YELLOW, 2); p.line([(214, 258), (214, 239)], YELLOW, 2)
        o = self.P.probe('z_offset'); p.para(12, 266, ('Closer to the bed than' if z < -.0005 else 'Farther from the bed than' if z > .0005 else 'Same as') + ' your saved %s' % ('%.3f mm' % o if o else 'height'), 2, WHITE)
        st = self.step; p.rows([('c', 'Closer', '-%.3g' % st, lambda: self.move(-st)), ('f', 'Farther', '+%.3g' % st, lambda: self.move(st)), ('s', 'Step', '%.3g mm' % st, self.cyc)], 322, 38); p.acts([('k', 'Keep', self.back), ('u', 'Undo', lambda: self.a.set_offset(self.z0))])
    def cyc(self): Nudge.step = {.01: .025, .025: .05, .05: .005, .005: .01}[self.step]


class Advanced(Screen):
    def draw(self, p):
        P, a = self.P, self.a; pa = P.g('extruder', 'pressure_advance'); rl = P.g('firmware_retraction', 'retract_length'); rs = P.g('firmware_retraction', 'retract_speed'); ac = P.g('toolhead', 'max_accel'); ve = P.g('toolhead', 'max_velocity'); V = {'pa': pa, 'rl': rl, 'rs': rs, 'ac': ac, 've': ve}; V.update({k: x for k, x in a.pending.items() if k in V})
        if self.editing and p.sel in V: V[p.sel] = a.value
        p.head('Plastic and motion', 'Until the next restart'); p.line([(40, 190), (40, 104), (44, 92), (56, 88), (120, 88)], BLUE, 11); p.line([(160, 190), (160, 90), (166, 88), (240, 88)], YELLOW, 11); p.dash((40, 190), (40, 88)); p.dash((40, 88), (120, 88)); p.text(56, 140, 'Low', 1, LINE); p.text(178, 140, '%.2f' % V['pa'], 1, YELLOW); p.text(12, 206, 'Corners by pressure adv.', 1, LINE)
        E = lambda k, g, st, lo, hi: Edit(lambda: V[k], lambda v: a.tune(k, g(v), v), st, lo, hi)
        r = [('pa', 'Pressure adv.', '%.2f' % V['pa'], E('pa', lambda v: 'SET_PRESSURE_ADVANCE ADVANCE=%.3f' % v, .01, 0, 1.5))]
        if 'firmware_retraction' in P.s and P.s['firmware_retraction']: r += [('rl', 'Retraction', '%.1f mm' % V['rl'], E('rl', lambda v: 'SET_RETRACTION RETRACT_LENGTH=%.2f' % v, .1, 0, 8)), ('rs', 'Retract speed', '%d mm/s' % V['rs'], E('rs', lambda v: 'SET_RETRACTION RETRACT_SPEED=%d UNRETRACT_SPEED=%d' % (v, v), 1, 5, 60))]
        r += [('ac', 'Acceleration', '%d' % V['ac'], E('ac', lambda v: 'SET_VELOCITY_LIMIT ACCEL=%d' % v, 100, 100, P.setting('printer', 'max_accel', 3000))), ('ve', 'Max speed', '%d mm/s' % V['ve'], E('ve', lambda v: 'SET_VELOCITY_LIMIT VELOCITY=%d' % v, 10, 10, P.setting('printer', 'max_velocity', 300)))]
        p.rows(r, 246, 38, vfont=2 if not self.editing else 1); p.acts([('b', 'Back', self.back)])


# ---------------------------------------------------------------- filament
class Filament(Screen):
    def draw(self, p):
        a, P = self.a, self.P; dry = P.drying(); art.path(p, 1); p.text(12, 104, 'Spool', 1, LINE); p.text(96, 82, 'Extruder', 1, LINE); p.text(118, 176, 'Nozzle', 1, LINE); p.text(12, 208, 'Nozzle %d°' % round(P.nozzle[0]), 2)
        L = a.conf['load_mm']; r = [('l', 'Load', 'To nozzle', a.load_filament), ('u', 'Unload', '%d mm' % L, lambda: a.do('feed', lambda: a.go(Feed(a, 'unload')))), ('p', 'Push or pull', 'By hand', lambda: a.go(Push(a))), ('c', 'Cold pull', 'You pull it', lambda: a.do('feed', lambda: a.go(ColdPull(a))))]
        if not P.active: r += ([('g', 'Purge line', 'On the bed', self.purge)] if P.has_macro('PURGE_LINE', 'TEMP') else []) + ([('d', 'Dry', hm(dry['start'] + dry['total'] - time.time()) if dry else 'On the bed', lambda: a.go(Drying(a) if dry else Dry(a)))] if P.can_dry else [])
        p.rows(r, 246, min(38, 190 // len(r))); p.acts([('b', 'Back', self.back)])
    def purge(self):
        t = self.a.conf['load_temp']; self.a.do('purge', lambda: self.a.go(Confirm(self.a, 'Bed clear?', 'Draws one thick line across the middle. Peel off the last one first.', 'Yes, draw', lambda: self.a.run('PURGE_LINE TEMP=%d' % t, 'Purge line', 'Heating, then one slow line', need='purge'), icon='bed')))


class Insert(Screen):
    def __init__(self, a): super().__init__(a); self.was = self.P.nozzle[1]; a.warm(a.conf['load_temp'])
    def draw(self, p):
        n, nt = self.P.nozzle; t = max(nt, self.a.conf['load_temp']); art.spool(p, 76, 96, 52); p.fill(180, 74, 57, 49, BLUE, WHITE); p.arc(198, 98, 11); p.arc(221, 98, 8); p.line([(76, 44), (100, 46), (122, 62), (140, 84), (156, 96), (172, 98)], YELLOW, 3); p.line([(162, 90), (172, 98), (162, 106)], YELLOW, 3)
        p.text(12, 184, 'Put filament in', 5); p.para(12, 226, 'Cut the tip at an angle. Squeeze the lever and push it in until you feel the gear grip.'); p.cell(0, 336, 272, 60, 'Nozzle, to %d°' % t, '%d°, %s' % (round(n), 'ready' if n > t - 4 else 'heating'), 4, YELLOW); p.acts([('s', 'Start', lambda: self.a.do('feed', lambda: (self.a.back(), self.a.go(Feed(self.a, 'load', self.was))))), ('b', 'Back', self.stop)])
    def stop(self): self.a.cool(self.was); self.a.back()
    back = stop


class Feed(Screen):
    """Loads or unloads in short steps, so Stop works at any moment."""
    def __init__(self, a, way, was=None): super().__init__(a); self.was = self.P.nozzle[1] if was is None else was; self.job = self.P.job; self.way, self.mm, self.on = way, 0, True; self.total = a.conf['load_mm']; a.warm(a.conf['load_temp']); a.spawn(self.work())
    def frac(self): return self.mm / self.total
    def draw(self, p):
        n, nt = self.P.nozzle; cold = self.on and self.mm == 0 and n < nt - 4; f = self.frac(); art.path(p, f if self.way == 'load' else 1 - f)
        p.para(12, 120, 'Heating first' if cold else 'Pushing plastic to the nozzle' if self.way == 'load' else 'Pulling the plastic out', 1, LINE, 136); p.num(12, 236, '%d' % (round(n) if cold else self.mm), '°' if cold else 'mm'); p.text(12, 318, 'to %d°' % nt if cold else 'of %d mm' % self.total, 2, LINE); p.bar(16, 358, 240, n / max(1, nt) if cold else f)
        p.text(12, 380, 'Nozzle %d°' % round(n), 2)
        if self.on: p.acts([('s', 'Stop', self.stop)])
        else: p.text(12, 404, 'Done' if f >= 1 else 'Stopped', 2, YELLOW); p.acts([('d', 'Done', self.stop)] + ([('m', 'Push more', lambda: (self.a.back(), self.a.go(Push(self.a))))] if self.way == 'load' else []))
    async def work(self):
        import asyncio
        a = self.a
        def mine():
            """Only while this page is open and the printer still does what it did when it was opened."""
            self.on = self.on and self in a.stack and self.P.link == 'ready' and self.P.job == self.job; return self.on
        if not await a.heated(mine): self.on = False; return a.touch()
        steps = [(20, 1500)] * ((self.total - 60) // 20) + [(10, 300)] * 6 if self.way == 'load' else [(8, 180), (-50, 2400)] + [(-20, 1500)] * ((self.total - 50) // 20)
        try:
            for mm, f in steps:
                todo = abs(mm)
                while todo:   # in pieces no longer than Klipper allows
                    if not mine(): return a.touch()
                    n = min(todo, self.P.longest_push); todo -= n
                    await a.gcode('SAVE_GCODE_STATE NAME=bp_feed\nM83\nG1 E%d F%d\nM400\nRESTORE_GCODE_STATE NAME=bp_feed' % (n if mm > 0 else -n, f)); self.mm = min(self.total, self.mm + (n if mm != 8 else 0)); a.touch()
            self.mm = self.total; a.beep(120)
        except Exception as e: a.fail(e)
        self.on = False; a.touch()
    def stop(self):
        self.on = False
        self.a.cool(self.was); self.a.back()
    back = stop
    def leave(self): self.on = False


class ColdPull(Screen):
    """Gets the nozzle ready for a cold pull; the pull itself is done by hand. Klipper moves no cold filament.
    A nozzle below 180 is heated and purged first. From 180 on the plastic is soft already, so it only cools down."""
    MELTED, AT = 180, 90
    def __init__(self, a):
        super().__init__(a); P = self.P; self.was = P.nozzle[1]; self.fan = P.g('fan', 'speed'); self.job = P.job; self.top = P.nozzle[0]; self.on = True; self.phase = 'heat' if self.top < self.MELTED else 'cool'
        if self.phase == 'heat': a.warm(a.conf['load_temp'])
        a.spawn(self.work())
    def draw(self, p):
        n, nt = self.P.nozzle; h = self.phase; art.path(p, 1); p.text(12, 206, 'Cold pull', 2, LINE)
        if not self.on: p.para(12, 120, 'Stopped', 1, LINE, 136); p.num(12, 236, '%d' % round(n), '°'); p.acts([('d', 'Back', self.stop)]); return
        if h == 'ready':
            p.text(12, 236, 'Pull now', 5, YELLOW); p.para(12, 282, 'Squeeze the lever and pull the filament out by hand, firmly and in one go.', 2)
            p.text(12, 396, 'Nozzle %d°, held at %d°' % (round(n), self.AT), 1, LINE); p.acts([('d', 'Done', self.stop)]); return
        goal = nt if h == 'heat' else self.AT; f = n / max(1, nt) if h == 'heat' else 1 if h == 'purge' else (self.top - n) / max(1, self.top - goal)
        p.para(12, 120, {'heat': 'Step 1 of 3. Heating', 'purge': 'Step 2 of 3. Pushing 10 mm', 'cool': 'Step 3 of 3. Cooling down'}[h], 1, LINE, 136); p.num(12, 236, '%d' % round(n), '°')
        p.text(12, 318, 'to %d°' % goal if h != 'purge' else 'Purging', 2, LINE); p.bar(16, 358, 240, max(0, min(1, f))); p.text(12, 380, 'Then you pull by hand', 2); p.acts([('s', 'Stop', self.stop)])
    async def work(self):
        import asyncio
        a, P = self.a, self.P; heat = 'SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d'; fan = 'fan' in P.cfg; changed = False
        def mine(): self.on = self.on and self in a.stack and P.link == 'ready' and P.job == self.job; return self.on
        try:
            if self.phase == 'heat':
                if not await a.heated(mine): return
                self.phase = 'purge'; a.touch(); await a.gcode('SAVE_GCODE_STATE NAME=bp_feed\nM83\n%s\nM400\nRESTORE_GCODE_STATE NAME=bp_feed' % '\n'.join(['G1 E%d F180' % min(10, P.longest_push)] * -(-10 // min(10, P.longest_push))))
                if not mine(): return
            self.top = P.nozzle[0]; self.phase = 'cool'; changed = True; a.touch(); await a.gcode(heat % 0 + ('\nM106 S255' if fan else ''))   # off, because aiming at the goal would creep up to it
            while P.nozzle[0] > self.AT:
                await asyncio.sleep(.3)
                if not mine(): return
            await a.gcode(heat % self.AT + ('\nM106 S%d' % round(self.fan * 255) if fan else '') + '\nSET_STEPPER_ENABLE STEPPER=extruder ENABLE=0')   # let go of the filament
            self.phase = 'ready'; a.wake(); a.beep(120); a.touch()
            while mine(): await asyncio.sleep(.3)
        except Exception as e: a.fail(e)
        finally:
            self.on = False; a.touch()
            if changed and P.link == 'ready':
                await asyncio.sleep(.4); same = P.job in (self.job, 'printing')   # after a cancel the heater stays off
                ours = P.nozzle[1] in (0, self.AT)   # not when something else has set it meanwhile, such as Load
                try: await a.gcode('\n'.join(([heat % self.was] if same and ours else []) + (['M106 S%d' % round((self.fan if same else 0) * 255)] if fan else [])) or 'M400')
                except Exception as e: a.fail(e)
    def stop(self): self.on = False; self.a.cool(self.was); self.a.back()
    back = stop
    def leave(self): self.on = False


class Push(Screen):
    mm, speed = 10, 5
    def draw(self, p):
        a = self.a; n, nt = self.P.nozzle; t = max(nt, 0); ok = self.P.g('extruder', 'can_extrude', False) and n > self.P.low_melt; art.hot(p, 76, 150, WHITE, 2, 2); p.line([(76, 10), (76, 54)], YELLOW, 3); p.line([(66, 44), (76, 54), (86, 44)], YELLOW, 3); p.line([(76, 152), (76, 210)], YELLOW, 3); p.line([(96, 152), (150, 152)], LINE); p.line([(96, 210), (150, 210)], LINE); p.dimv(140, 152, 210, YELLOW); mm = a.value if self.editing and p.sel == 'l' else self.mm; p.num(156, 66, '%d' % mm); p.text(156, 132, 'mm', 2, LINE)
        S = type(self); V = lambda k, v: a.value if self.editing and p.sel == k else v
        p.rows([('p', 'Push', 'Into nozzle', lambda: self.feed(1)), ('u', 'Pull', 'Out', lambda: self.feed(-1)), ('l', 'Length', '%d mm' % V('l', self.mm), Edit(lambda: self.mm, lambda v: setattr(S, 'mm', int(v)), 5, min(5, self.P.longest_push), self.P.longest_push)), ('s', 'Speed', '%d mm/s' % V('s', self.speed), Edit(lambda: self.speed, lambda v: setattr(S, 'speed', int(v)), 1, 1, 25)), ('t', 'Nozzle', '%d°, %s' % (round(n), 'ready' if ok else 'heating' if nt else 'cold'), lambda: a.go(SetTemp(a, 'extruder')))], 246, 38); p.acts([('b', 'Back', self.back)])
    def feed(self, s):
        self.a.do('push', lambda: self.push(s))
    def push(self, s):
        if self.P.nozzle[0] < min(self.P.low_melt, max(self.P.min_melt + 2, self.a.conf['load_temp'] - 4)): self.a.do('feed', lambda: self.a.go(Confirm(self.a, 'Too cold', 'Plastic moves only when the nozzle is hot. Heat it to %d°?' % self.a.conf['load_temp'], 'Heat', lambda: self.a.warm(self.a.conf['load_temp'])))); return
        self.a.run('SAVE_GCODE_STATE NAME=bp_push\nM83\nG1 E%d F%d\nRESTORE_GCODE_STATE NAME=bp_push' % (s * min(self.mm, self.P.longest_push), self.speed * 60), need='push')


class Dry(Screen):
    temp, hours = 55, 6
    def draw(self, p):
        a, S = self.a, type(self); V = lambda k, v: a.value if self.editing and p.sel == k else v; t, h = V('t', self.temp), V('h', self.hours); p.head('Dry filament'); art.spool(p, 136, 104, 60); art.bed(p, 30, 168, 213); art.warmth(p, 208)
        p.rows([('t', 'Bed', '%d°' % t, Edit(lambda: self.temp, lambda v: setattr(S, 'temp', int(v)), 1, 35, min(75, self.P.top_temp('heater_bed')))), ('h', 'Time', '%d hours' % h if h != 1 else '1 hour', Edit(lambda: self.hours, lambda v: setattr(S, 'hours', int(v)), 1, 1, 12)), ('s', 'Start', 'ends %s' % clock(time.time() + h * 3600), self.start)], 246, 46, 3, 2); p.para(12, 392, 'Lay the spool flat on the bed. It switches off by itself.', 1); p.acts([('b', 'Back', self.back)])
    def start(self): a = self.a; a.run('DRY_FILAMENT TEMP=%d HOURS=%d' % (self.temp, self.hours), then=lambda: (a.back(), a.go(Drying(a))), need='dry')


class Drying(Screen):
    def draw(self, p):
        dr = self.P.drying()
        if not dr: p.head('Drying ended'); art.spool(p, 136, 122, 60); p.para(12, 252, 'The bed is off. Take the spool while it is still dry, and keep it sealed.'); p.acts([('b', 'Back', self.back)]); return
        left = dr['start'] + dr['total'] - time.time(); f = max(0, min(1, round(left / dr['total'] * 240) / 240)); p.ring(136, 122, 90, f if f > .01 else 0, YELLOW, 7, BLUE, 5); p.arc(136, 122, 76, c=LINE); art.spool(p, 136, 122, 44)
        s = hm(left); p.text(12, 230, s, 9 if len(s) <= 7 else 7, YELLOW); p.text(12, 304, 'left, ends %s' % clock(time.time() + left), 2, LINE); p.grid2([('Bed', '%d°' % round(self.P.bed[0]), 0), ('Dried so far', hm(dr['total'] - left), 0)], 338, 58); p.text(12, 408, 'Printing locked until done', 1, LINE)
        p.acts([('s', 'Sleep', self.a.sleep), ('x', 'Stop', lambda: self.a.go(Confirm(self.a, 'Stop drying?', 'The bed switches off now.', 'Stop', lambda: self.a.run('STOP_DRYING', need='any'), 'Keep going')))])


# ---------------------------------------------------------------- heat and move
class Preheat(Screen):
    def draw(self, p):
        a, P = self.a, self.P; (n, nt), (b, bt) = P.nozzle, P.bed; art.hot(p, 136, 140, YELLOW if nt else WHITE, 1.9, 2); art.bed(p, 36, 168, 201); bt and art.warmth(p, 208)
        p.text(180, 58, '%d°' % round(n), 5); p.text(180, 92, 'to %d°' % nt if nt else 'Nozzle', 1, LINE); p.text(8, 118, '%d°' % round(b), 5); p.text(12, 150, 'to %d°' % bt if bt else 'Bed', 1, LINE)
        r = [(nm, nm, '%d° / %d°' % (x, y), lambda x=x, y=y: self.set(x, y)) for nm, x, y in a.conf['presets']][:3]
        p.rows(r + [('n', 'Nozzle', '%d°' % nt if nt else 'off', lambda: a.go(SetTemp(a, 'extruder')))] + ([('b', 'Bed', '%d°' % bt if bt else 'off', lambda: a.go(SetTemp(a, 'heater_bed')))] if 'heater_bed' in P.cfg else []) + [('o', 'Cool down', 'Off', lambda: self.set(0, 0))], 246, 32 if len(r) > 2 else 38); p.acts([('k', 'Back', self.back)])
    def set(self, n, b):
        if self.P.drying() and not n:
            return self.a.run('STOP_DRYING\nSET_HEATER_TEMPERATURE HEATER=extruder TARGET=0\nSET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0', need='cool')
        self.a.run('SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%d' % min(n, self.P.top_temp('extruder')) + ('\nSET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=%d' % min(b, self.P.top_temp('heater_bed')) if 'heater_bed' in self.P.cfg else ''), need='heat' if n else 'cool')


class SetTemp(Screen):
    def __init__(self, a, h): super().__init__(a); self.h = h; self.hi = self.P.top_temp(h); self.end = -(-self.hi // 10) * 10; self.t = self.P.g(h, 'target') or (a.conf['load_temp'] if h == 'extruder' else 60); self.was = self.P.g(h, 'target'); self.st = 5
    def draw(self, p):
        a = self.a; now = self.P.g(self.h, 'temperature'); t = a.value if self.editing else self.t; noz = self.h == 'extruder'; p.text(14, 12, 'Nozzle target' if noz else 'Bed target', 2, LINE); p.big(8, 46, '%d' % t, '°'); p.ruler(206, 0, self.end, self.was, t); p.text(8, 226, 0, 1, LINE); p.text(204, 226, self.end, 1, LINE, align='right', w=60); tg = self.P.g(self.h, 'target')
        p.text(12, 262, 'Now %d°, %s' % (round(now), 'off' if not tg else 'heating' if now < tg - 2 else 'cooling' if now > tg + 3 else 'steady'), 2)
        p.rows([('t', 'Target', '%d°' % t, Edit(lambda: self.t, self.keep, self.st, 0, self.hi)), ('s', 'Change by', '%d°' % self.st, self.cyc), ('o', 'Turn off', '', lambda: self.send(0))], 318, 39, vfont=2); p.acts([('y', 'Set', lambda: self.send(self.t)), ('b', 'Back', self.back)])
    def keep(self, v): self.t = int(v)
    def cyc(self): self.st = 1 if self.st == 5 else 5
    def send(self, t):
        need = 'bed' if self.h == 'heater_bed' and self.P.drying() else 'heat' if t else 'cool'
        self.a.do(need, lambda: (self.a.back(), self.a.run('SET_HEATER_TEMPERATURE HEATER=%s TARGET=%d' % (self.h, t), need=need)))


class Move(Screen):
    step = 10
    def draw(self, p):
        a, P = self.a, self.P; h = P.g('toolhead', 'homed_axes', ''); pos = [a.where(i) for i in range(3)]; cur = p.sel if p.sel in ('X', 'Y', 'Z') else None
        p.shape([(136, 132), (236, 182), (136, 232), (36, 182)], BLUE, WHITE); art.hot(p, 136, 146, WHITE, 1.1)
        for ax, pts, tip, tx in (('X', [(158, 122), (244, 78)], [(233, 77), (244, 78), (238, 88)], (246, 48)), ('Y', [(114, 122), (28, 78)], [(39, 77), (28, 78), (34, 88)], (14, 48)), ('Z', [(136, 90), (136, 24)], [(130, 34), (136, 24), (142, 34)], (150, 14))):
            c = YELLOW if ax == cur else WHITE; w = 3 if ax == cur else 1; p.line(pts, c, w); p.line(tip, c, w); p.text(tx[0], tx[1], ax, 3, c)
        E = lambda i, ax: Edit(lambda: a.where(i), lambda v: None, self.step, 0, 0, live=True) if not a.missing('move', ax.lower()) else (lambda: a.may('move', ax.lower()))
        val = lambda i, ax: ('%.1f mm' % (a.value if self.editing and p.sel == ax else pos[i])) if ax.lower() in h else 'not homed'
        p.rows([(ax, ax, val(i, ax), E(i, ax)) for i, ax in enumerate('XYZ')] + [('s', 'Step', '%g mm' % self.step, self.cyc), ('h', 'Home all', '', a.home_all), ('m', 'Motors off', '', lambda: a.do('motors', lambda: a.run('M84', need='motors')))], 244, 32, vfont=2 if not self.editing else 1); p.acts([('b', 'Back', self.back)])
    def cyc(self): Move.step = {10: 1, 1: .1, .1: 50, 50: 10}[self.step]
    def turn(self, n):
        """While an axis is selected for moving, each click moves it."""
        if not (self.editing and self.sel in ('X', 'Y', 'Z')): return False
        self.a.jog('XYZ'.index(self.sel), n * self.step); return True


# ---------------------------------------------------------------- levelling
def corner(P):
    """Screws from [screws_tilt_adjust], with where each one is on the bed."""
    c = P.cfg.get('screws_tilt_adjust', {}); out = []
    for i in range(1, 9):
        v = c.get('screw%d' % i)
        if v is None: break
        try: x, y = (float(q) for q in v.split(',')) if isinstance(v, str) else v
        except (ValueError, TypeError): break
        out.append({'n': i, 'key': 'screw%d' % i, 'name': (c.get('screw%d_name' % i) or 'Screw %d' % i).replace(' screw', '').capitalize(), 'x': x, 'y': y})
    return out


def verdict(r):
    """'00:03' turns -> (minutes of a full turn, direction)"""
    h, m = (int(q) for q in r['adjust'].split(':')); return h * 60 + m, r['sign']


class LevelMenu(Screen):
    def draw(self, p):
        a, P = self.a, self.P; res = P.g('screws_tilt_adjust', 'results', {}); zs = [r['z'] for r in res.values()]
        p.fill(46, 60, 181, 131, BLUE, WHITE)
        for x, y in ((46, 60), (226, 60), (46, 190), (226, 190)): art.knob(p, x, y, 17)
        if zs: p.text(66, 88, 'Last check', 2, align='center', w=140); p.text(66, 110, '%.3f' % (max(zs) - min(zs)), 5, YELLOW, align='center', w=140); p.text(66, 146, 'mm apart at most', 1, LINE, align='center', w=140)
        else: p.para(80, 104, 'Not checked since the restart' if corner(P) and P.has_probe else 'Set the nozzle height with paper' if not P.has_probe else 'Bed and nozzle height', 1, LINE, 120)
        _, m, live = P.mesh(); pts = sum(len(r) for r in m); o = P.probe('z_offset'); r = []
        if corner(P) and P.has_probe: r.append(('s', 'Screw check', '%d screws' % len(corner(P)), lambda: a.go(Level(a)) if zs else self.check()))
        if 'bed_mesh' in P.cfg and P.has_probe: r += [('m', 'Height map', ('In use' if live else 'Saved') if pts else 'none', lambda: a.go(Map(a)))]
        if o is not None: r += [('z', 'Nozzle height', '%.3f' % o, self.paper), ('p', 'Probe test', '10 taps', self.probe)]
        elif not P.has_probe and P.setting('stepper_z', 'position_endstop') is not None: r.append(('z', 'Nozzle height', '%.3f' % P.setting('stepper_z', 'position_endstop'), self.endstop))
        if r: p.rows(r, 246, 47)
        else: p.para(12, 262, 'Nothing to measure with yet. System, then Setup, shows what to add.')
        p.acts([('b', 'Back', self.back)])
    def check(self): screw_check(self.a)
    def paper(self): self.a.ready_bed('Paper test', 'Homes, then lowers the nozzle in the middle. Have a sheet of paper ready.', lambda: self.a.run('G28\nPROBE_CALIBRATE', 'Homing', 'Then the probe taps once', need='level'))
    def endstop(self): self.a.ready_bed('Paper test', 'Homes first. Have a sheet of paper ready.', lambda: self.a.run('G28\nG90\nG1 Z10 F600\nG1 X%.1f Y%.1f F3000\nZ_ENDSTOP_CALIBRATE' % self.P.middle, 'Homing', 'Then the nozzle goes to the middle', need='level'))
    def probe(self): self.a.ready_bed('Probe test', 'Homes, then taps ten times on the same spot.', lambda: self.a.go(Probe(self.a)))


def screw_check(a):
    g = 'SCREW_TILT' if a.P.has_macro('SCREW_TILT') else 'G28\nSCREWS_TILT_CALCULATE'
    a.ready_bed('Screw check', 'Homes, then taps next to each screw. Takes about 5 minutes.', lambda: show(a, Probing(a), g, lambda pg: a.swap(Level(a), pg)))


def show(a, pg, g, then):
    """Open a page that follows this work, and close it when the work ends or fails."""
    a.go(pg); a.run(g, then=lambda: then(pg), page=pg, need='level')


class Probing(Screen):
    """Follows the probe from corner to corner."""
    def __init__(self, a): super().__init__(a); self.seen = []
    def draw(self, p):
        P = self.P; sc = corner(P); p.head('Screw check', 'Touching each screw'); p.fill(24, 62, 225, 201, NAVY, WHITE); pos = P.g('motion_report', 'live_position', [0, 0, 0, 0]); b, bt = P.bed; heat = b < bt - 1.5; near = None
        if not heat and P.homed() and sc: near = min(sc, key=lambda s: math.hypot(s['x'] - pos[0], s['y'] - pos[1])); near = near if math.hypot(near['x'] - pos[0], near['y'] - pos[1]) < 6 else None
        if near and near['n'] not in self.seen and (near['n'] == len(self.seen) + 1): self.seen.append(near['n'])
        q = P.bed_plan([(s['x'], s['y']) for s in sc], (39, 77, 234, 248))
        for i in range(len(q) - 1): (p.line([q[i], q[i + 1]], YELLOW, 2) if sc[i + 1]['n'] in self.seen else p.dash(q[i], q[i + 1]))
        for s, (x, y) in zip(sc, q): p.balloon(x, y, s['n'], s['n'] in self.seen)
        cur = sc[len(self.seen) - 1] if self.seen else None; t = 'Warming the bed' if heat else '%d %s' % (cur['n'], cur['name']) if cur else 'Homing'; p.text(12, 280, t, 3); p.text(12, 310, 'Bed %d° of %d°' % (round(b), bt) if heat else 'Screw %d of %d' % (len(self.seen), len(sc)) if cur else 'Finding the bed', 1, LINE); p.bar(16, 346, 240, b / max(1, bt) * .3 if heat else .3 + .7 * len(self.seen) / max(1, len(sc))); p.grid2([('Bed', '%d°' % round(b), 0), ('Taps each', '%d' % (P.probe('samples', 1) or 1), 0)], 374, 58); p.acts(self.a.ways_out())
    def back(self): self.a.cancel()


def heat(v, top=.082):
    k = min(1, abs(v) / max(.01, top)) * .95; a, b = (0x0B, 0x2C, 0x63), (255, 216, 77) if v > 0 else (156, 194, 247); c = [round(x + (y - x) * k) for x, y in zip(a, b)]; return d.rgb('#%02X%02X%02X' % tuple(c)), k


class Level(Screen):
    """Bed plan: height map with the screws around it."""
    def draw(self, p):
        a, P = self.a, self.P; sc = corner(P); res = P.g('screws_tilt_adjust', 'results', {}); m = P.mesh()[1]; p.head('Bed plan', 'Height map, 0.01 mm steps' if m and m[0] else 'Where the screws are'); p.fill(12, 64, 248, 248, NAVY, WHITE)
        if m and m[0]:
            rows, cols = len(m), len(m[0]); cw, ch = 190 // cols, 190 // rows; top = max(.05, max(abs(v) for r in m for v in r)); f = 1; fw, fh = d.FONTS[f]
            for j, r in enumerate(reversed(m)):
                for i, v in enumerate(r):
                    c, k = heat(v, top); x, y = 136 - cols * cw // 2 + i * cw, 188 - rows * ch // 2 + j * ch; p.fill(x, y, cw, ch, c); n = round(v * 100); s = '%+d' % n if n else '0'; s = s if len(s) * fw <= cw else str(abs(n))   # the colour tells up from down
                    if len(s) * fw <= cw and fh <= ch: p.text(x + (cw - len(s) * fw) // 2, y + (ch - fh) // 2, s, f, NAVY if k > .55 else WHITE)
        worst = max((s for s in sc if s['key'] in res), key=lambda s: verdict(res[s['key']])[0], default=None); fix = worst and verdict(res[worst['key']])[0] >= a.conf['screw_ok']; mx = [s['x'] for s in sc] or [0]; my = [s['y'] for s in sc] or [0]
        def spot(s):
            """On the edge of the plan, clear of the numbers: corners in the corners, others along the side."""
            fx = (s['x'] - min(mx)) / max(1, max(mx) - min(mx)); fy = (s['y'] - min(my)) / max(1, max(my) - min(my))
            if .25 < fx < .75 and .25 < fy < .75: return 136, 188
            return (26 if fx <= .25 else 246 if fx >= .75 else round(26 + 220 * fx)), (298 if fy <= .25 else 78 if fy >= .75 else round(298 - 220 * fy))
        for s in sc: p.balloon(*spot(s), s['n'], fix and s is worst)
        cells = []
        # Room for four: with more screws, the ones that need the most
        four = sc if len(sc) <= 4 else sorted(sc, key=lambda s: -(verdict(res[s['key']])[0] if s['key'] in res else 0))[:4]
        for s in sorted(four, key=lambda s: (-(spot(s)[1] < 200), spot(s)[0])):
            r = res.get(s['key']); mi, sg = verdict(r) if r else (0, ''); v = '--' if not r else 'Reference' if r.get('is_base') else 'OK' if mi < a.conf['screw_ok'] else '%s %d min' % (sg, mi); cells.append((s['name'] if s['name'] == 'Screw %d' % s['n'] else '%d %s' % (s['n'], s['name']), v, fix and s is worst))
        p.grid2(cells, 322, 58); p.acts([('x', 'Fix %d' % worst['n'], lambda: a.go(Screw(a, worst))) if fix else ('x', 'Check', lambda: screw_check(a))] + ([('m', 'New map', lambda: new_map(a))] if 'bed_mesh' in P.cfg else []) + [('b', 'Back', self.back)])


class Screw(Screen):
    def __init__(self, a, s): super().__init__(a); self.s = s
    def draw(self, p):
        r = self.P.g('screws_tilt_adjust', 'results', {}).get(self.s['key'])
        if not r: return self.a.back()
        mi, sg = verdict(r); cw = sg == 'CW'; s = 1 if cw else -1; p.head(self.s['name'], 'Screw %d, from above' % self.s['n']); art.knob(p, 136, 166, 74); p.arc(136, 166, 12, c=LINE)
        for g in range(0, 360, 30): q = lambda k: (136 + k * math.sin(math.radians(g)), 166 - k * math.cos(math.radians(g))); p.line([q(88), q(94 if g % 90 else 100)], LINE)
        p.arc(136, 166, 91, 0, s * max(6, min(350, mi % 60 * 6 if mi < 60 else 350)), YELLOW, 7); p.arc(136, 166, 44, -50 * s, 70 * s, YELLOW, 3); e = math.radians(70 * s); x, y = 136 + 44 * math.sin(e), 166 - 44 * math.cos(e); p.line([(x - 2 * s - 9, y - 9), (x, y), (x + 11 - 2 * s, y - 7)], YELLOW, 3)
        t = '%d' % mi if mi < 60 else '%d:%02d' % (mi // 60, mi % 60); p.num(12, 272, t, 'min' if mi < 60 else ''); X = 12 + 32 * len(t) + (60 if mi < 60 else 12); p.para(X, 290, 'clockwise' if cw else 'counter clockwise', 2 if X < 150 else 1, WHITE, 260 - X)
        p.para(12, 356, 'Like minutes on a clock: 60 is a full turn. This one is %.2f mm off.' % abs(r['z'] - next((q['z'] for q in self.P.g('screws_tilt_adjust', 'results').values() if q.get('is_base')), r['z'])), 1); p.acts([('c', 'Check again', lambda: screw_check(self.a)), ('b', 'Back', self.back)])


def new_map(a): a.ready_bed('New height map', 'Warms the bed, homes and taps every point. Takes a few minutes.', lambda: show(a, Mapping(a), ('M190 S%d\n' % min(a.conf['level_bed'], a.P.top_temp('heater_bed')) if 'heater_bed' in a.P.cfg else '') + 'G28\nBED_MESH_CALIBRATE', lambda pg: a.swap(Map(a), pg) and a.ask_save('The new height map is kept after a restart. Klipper restarts now, which takes about 10 s.')))


class Map(Screen):
    def draw(self, p):
        a, P = self.a, self.P; m, q, live = P.mesh(); p.head('Height map', '' if not m else 'In use now' if live else 'Saved, loads with each print')
        if not m or len(m) < 2 or len(m[0]) < 2: p.para(12, 180, 'No height map yet. Make one, so the first layer follows the bed.'); p.acts([('n', 'New map', lambda: new_map(a)), ('b', 'Back', self.back)]); return
        st = max(1, (len(m) - 1) // 10 or 1); J = list(range(0, len(m), st)); I = list(range(0, len(m[0]), st)); J = J if J[-1] == len(m) - 1 else J + [len(m) - 1]; I = I if I[-1] == len(m[0]) - 1 else I + [len(m[0]) - 1]; v = [x for r in m for x in r]; span = max(.05, max(v) - min(v)); K = 90 / span; mid = (max(v) + min(v)) / 2; ni, nj = len(I) - 1, len(J) - 1
        at = lambda i, j, z: (136 + (i / ni - .5) * 138 + (j / nj - .5) * 84, 178 + (i / ni - .5) * 48 - (j / nj - .5) * 78 - (z - mid) * K); top = max(abs(x) for x in v)
        f = [at(0, 0, mid - span * .62), at(ni, 0, mid - span * .62), at(ni, nj, mid - span * .62), at(0, nj, mid - span * .62)]
        key = (id(m), len(m), sum(v))
        if self.old.get('key') != key:
            # Many small patches: cheaper as one picture than as separate lines
            from PIL import Image, ImageDraw
            from .printer import Pic, paper
            k3 = 3; x0, y0, w, h = 14, 74, d.px(244), d.py(212); im = paper(w, h, d.px(x0), d.py(y0)).resize((w * k3, h * k3), 0); D = ImageDraw.Draw(im); q3 = lambda c: ((c[0] - x0) * d.KX * k3, (c[1] - y0) * d.KY * k3)
            for a_, b_ in zip(f, f[1:] + f[:1]):
                L = math.dist(a_, b_); s_ = 0
                while s_ < L: e = min(L, s_ + 6); D.line([q3((a_[0] + (b_[0] - a_[0]) * u / L, a_[1] + (b_[1] - a_[1]) * u / L)) for u in (s_, e)], fill='#9CC2F7', width=3); s_ += 12
            for j in range(nj - 1, -1, -1):
                for i in range(ni):
                    c = [q3(at(x, y, m[J[y]][I[x]])) for x, y in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]; D.polygon(c, fill=d.unrgb(heat((m[J[j]][I[i]] + m[J[j + 1]][I[i + 1]]) / 2, top)[0])); D.line(c + c[:1], fill='#EAF3FF', width=2)
            pic = Pic(w, h); pic.put(0, im.resize((w, h), Image.LANCZOS)); self.old = {'key': key, 'pic': pic}
        p.picture(14, 74, self.old['pic'])
        p.text(12, 288, 'Front left', 1, LINE); p.text(174, 304, 'Front right', 1, LINE); w = [x for r in q for x in r] or v; p.grid2([('Highest', '%+.2f mm' % max(w), 0), ('Lowest', '%+.2f mm' % min(w), 0), ('Range', '%.3f mm' % (max(w) - min(w)), 1), ('Points', '%d' % len(w), 0)], 324, 56); p.acts([('n', 'New map', lambda: new_map(a)), ('b', 'Back', self.back)])


class Mapping(Screen):
    """Any number of points, square or round beds. A point counts when the probe is seen over it, in whatever order."""
    def __init__(self, a): super().__init__(a); self.seen = {}; self.t = None
    def points(self):
        """[(column, row, x, y)] of the probe's own path, from [bed_mesh]."""
        c = self.P.cfg.get('bed_mesh', {}); num = lambda v, n: [float(x) for x in (v.split(',') if isinstance(v, str) else v if isinstance(v, (list, tuple)) else [v])] if v is not None else n
        if c.get('mesh_radius'):
            r = float(c['mesh_radius']); n = int(c.get('round_probe_count') or 5); o = num(c.get('mesh_origin'), [0, 0]); g = lambda i: -r + 2 * r * i / max(1, n - 1)
            return n, n, [(i, j, o[0] + g(i), o[1] + g(j)) for j in range(n) for i in range(n) if math.hypot(g(i), g(j)) <= r + .1]
        q = num(c.get('probe_count'), [3]); cols, rows = int(q[0]), int(q[-1]); lo, hi = num(c.get('mesh_min'), [15, 15]), num(c.get('mesh_max'), [200, 200])
        return cols, rows, [(i, j, lo[0] + (hi[0] - lo[0]) * i / max(1, cols - 1), lo[1] + (hi[1] - lo[1]) * j / max(1, rows - 1)) for j in range(rows) for i in range(cols)]
    def draw(self, p):
        P = self.P; cols, rows, pts = self.points(); off = [P.probe('x_offset', 0) or 0, P.probe('y_offset', 0) or 0]; pos = P.g('motion_report', 'live_position', [0, 0, 0, 0]); b, bt = P.bed; heating = b < bt - 1.5; tot = len(pts)
        if not heating and P.homed():
            near = min(pts, key=lambda q: math.hypot(pos[0] + off[0] - q[2], pos[1] + off[1] - q[3]))
            if math.hypot(pos[0] + off[0] - near[2], pos[1] + off[1] - near[3]) < 4 and near[:2] not in self.seen: self.t = self.t or time.time(); self.seen[near[:2]] = 1
        n = len(self.seen); last = next(reversed(self.seen), None); dot = max(1.5, min(9, 70 / max(cols, rows)))
        p.head('New height map', 'Bed at %d°' % round(b)); p.fill(24, 62, 225, 201, NAVY, WHITE)
        for i, j, _, _ in pts: x, y = 48 + i * 176 / max(1, cols - 1), 242 - j * 160 / max(1, rows - 1); p.disc(x, y, dot, YELLOW, YELLOW) if (i, j) in self.seen else p.arc(x, y, dot, c=LINE)
        if last: i, j = last; art.hot(p, 48 + i * 176 / max(1, cols - 1), 238 - j * 160 / max(1, rows - 1))
        p.text(12, 272, str(n), 7, YELLOW); p.text(22 + 24 * len(str(n)), 292, 'of %d points' % tot if not heating else 'warming the bed', 2, LINE); p.bar(16, 342, 240, n / tot); el = time.time() - self.t if self.t else 0; p.grid2([('Left', hm(el / (n - 1) * (tot - n)) if n > 2 else '--', 0), ('Bed', '%d°' % round(b), 0)], 374, 58); p.acts(self.a.ways_out())
    def back(self): self.a.cancel()


class ZOffset(Screen):
    """Klipper's manual probe: opens by itself whenever one is running."""
    STEPS = 1, .5, .1, .05, .025, .01, .005
    def __init__(self, a): super().__init__(a); self.st = None; self.want = None; self.at = 0; self.top = None if a.was.get('mp0') else self.P.g('manual_probe', 'z_position', None)   # where it began; not known if it ran already when this program started
    def height(self):
        """Where the nozzle will be once every press so far is done. The printer reports it a moment later."""
        z = self.P.g('manual_probe', 'z_position') or 0; return min(z, self.want) if self.want is not None and (self.a.busy or time.time() - self.at < 1.5) else z
    def most(self): z = self.height(); return 1 if z > 4 else .5 if z > 2 else .1
    def step(self):
        """Klipper starts about 8 mm up: big steps there, small ones near the bed. A chosen step stays, unless it is too big this low."""
        return min(self.st, self.most()) if self.st else self.most() if self.height() > .5 else .05
    def draw(self, p):
        P = self.P; z = P.g('manual_probe', 'z_position') or 0; p.text(14, 12, 'Nozzle height, paper test', 2, LINE); p.num(12, 34, '%.3f' % z, 'mm'); art.hot(p, 136, 212, WHITE, 2, 2); art.bed(p, 20, 222, 233); p.line([(10, 217), (190, 217)], YELLOW, 3); p.line([(20, 200), (54, 200)], YELLOW, 2); p.line([(28, 194), (20, 200), (28, 206)], YELLOW, 2); p.line([(46, 194), (54, 200), (46, 206)], YELLOW, 2)
        p.para(12, 246, 'Slide paper under the nozzle. Stop when it just grips.' if z <= 2 else 'Too high for paper yet. Lower the nozzle first.', 2, WHITE); s = self.step(); p.rows([('l', 'Lower', '-%.3g' % s, lambda: self.go(-1)), ('r', 'Raise', '+%.3g' % s, lambda: self.go(1)), ('s', 'Step', '%.3g mm' % s, self.cyc)], 316, 40); p.acts([('y', 'Save', self.save), ('c', 'Cancel', self.back)])
    def go(self, way): v = way * self.step(); self.a.may('paper') and self.step_by(v)
    def step_by(self, v): self.want = self.height() + v; self.at = time.time(); self.a.run('TESTZ Z=%.3f' % v, need='paper')
    def cyc(self): s = self.step(); self.st = next((q for q in self.STEPS if q < s), self.most())
    def save(self):
        if self.old.get('sent'): return   # a second press would come after the test has ended
        a = self.a; no = []
        # Klipper takes this for a failed test, and says so without an error
        if self.top is not None and self.height() > self.top - .0005: return a.notice('Lower it first', 'The nozzle has not come down yet, so there is no height to save. Lower it until the paper just grips.')
        def heard(s): 'Manual probe failed' in s and no.append(s)
        def done():
            a.lines_to = None
            if no: a.notice('Nothing measured', 'Klipper ended the test because the nozzle was not lowered. Start the paper test again.')
            else: a.ask_save('The new nozzle height is kept after a restart. Klipper restarts now, which takes about 10 s.')
        if not a.may('paper'): return
        self.old['sent'] = 1; a.lines_to = heard; a.run('ACCEPT', then=done, need='paper')
    def back(self): self.a.run('ABORT', need='any')


class Probe(Screen):
    def __init__(self, a): super().__init__(a); self.z = []; self.done = None; a.lines_to = self.line; a.run('G28\nG90\nG1 Z10 F600\nG1 X%.1f Y%.1f F3000\nPROBE_ACCURACY SAMPLES=10' % a.P.middle, page=self, need='level')
    def line(self, s):
        import re
        m = re.search(r'z[=:] ?(-?\d+\.\d+)', s)
        if 'accuracy results' in s: v = dict(re.findall(r'(maximum|minimum|range|average|standard deviation) (-?\d+\.\d+)', s)); self.done = {k: float(x) for k, x in v.items()}
        elif m and ('probe at' in s or 'probe:' in s.lower()) and len(self.z) < 10: self.z.append(float(m.group(1)))
        self.a.touch()
    def draw(self, p):
        p.head('Probe test', '10 taps on the same spot'); z, f = self.z, self.done; mid = f['average'] if f else sum(z) / len(z) if z else 0; dv = max([abs(v - mid) for v in z] + [.003])
        for y in (80, 140, 200): p.dash((24, y), (250, y))
        q = [(34 + i * 23, 140 - (v - mid) / dv * 54) for i, v in enumerate(z)]
        if len(q) > 1: p.line(q)
        for x, y in q: p.disc(x, y, 5, YELLOW)
        p.text(180, 60, '%+.3f' % dv, 1, LINE, align='right', w=80); p.text(180, 204, '%+.3f' % -dv, 1, LINE, align='right', w=80)
        if f: r = f['range']; lim = self.P.probe('samples_tolerance', .06) or .06; p.grid2([('Spread', '%.3f mm' % r, 1), ('Result', 'Good' if r <= .025 else 'Usable' if r <= lim else 'Too much', 0), ('Highest', '%+.3f' % (f['maximum'] - mid), 0), ('Lowest', '%+.3f' % (f['minimum'] - mid), 0)], 246, 62); p.para(12, 384, 'Under 0.025 mm is fine' if r <= .025 else 'Check that the probe is tight and its pin is clean.', 1)
        else: p.text(12, 250, '%d of 10' % len(z) if z else 'Homing first', 3); p.bar(16, 300, 240, len(z) / 10)
        p.acts([('a', 'Again', self.again), ('b', 'Back', self.back)] if f else self.a.ways_out())
    def again(self): self.a.do('level', lambda: self.a.swap(Probe(self.a)))
    def leave(self):
        if self.a.lines_to == self.line: self.a.lines_to = None   # 'Again' has its own page listening already
    def back(self): self.a.back() if self.done else self.a.cancel()


# ---------------------------------------------------------------- system
class System(Screen):
    def draw(self, p):
        a = self.a; low = a.low_power(); art.pi(p, port=190); p.text(88, 174, 'Power was low' if low else 'Power is fine' if a.power_known() else '', 1, YELLOW if low else LINE); p.text(12, 206, a.address, 2, LINE); t = self.P.pi.get('cpu_temp')
        fan = lambda: round(self.P.g('fan', 'speed') * 100); now = a.value if self.editing and p.sel == 'f' else a.pending.get('fan', fan())
        r = [('h', 'Computer', '%d°' % t if t else '', lambda: a.go(Health(a))), *([('f', 'Part fan', '%d%%' % round(now) if now else 'Off', Edit(fan, lambda v: a.tune('fan', 'M106 S%d' % round(v * 2.55), v), 5, 0, 100, live=True))] if 'fan' in self.P.cfg else []), ('m', 'Macros', '%d' % len(self.P.macros()), lambda: a.go(Macros(a))), ('s', 'Screen', 'Sleep, light', lambda: a.go(ScreenSet(a))), ('c', 'Setup', 'Needs you' if any(s == 'needed' for _, s, _ in self.P.setup()) else '%d of %d on' % (sum(s == 'ok' for _, s, _ in self.P.setup()), len(self.P.setup())), lambda: a.go(Setup(a))), ('r', 'Restart or off', '', lambda: a.go(Restart(a))), ('i', 'About', 'Update ready' if a.update_ready() else 'Version ' + VERSION, lambda: a.go(About(a)))]; p.rows(r, 246, 190 // len(r))
        if self.editing: p.fill(0, 436, 272, 44, NAVY); p.text(12, 448, 'Turn, then press to keep', 2, LINE)
        else: p.acts([('b', 'Back', self.back)])


class Setup(Screen):
    """What this printer offers the screen, and what to add for the rest."""
    def draw(self, p):
        r = self.P.setup(self.a.versions); need = any(s == 'needed' for _, s, _ in r); p.head('Setup', 'Press a line to see what to add' if not need else 'Two basics come first'  if sum(s == 'needed' for _, s, _ in r) > 1 else 'One thing is needed'); p.start = p.sel = p.sel or r[0][0]; p.top_back(self.back)
        self.listing(p, [(n, n, {'ok': 'On', 'needed': 'Needed', 'optional': 'Not set up'}[s], lambda n=n, s=s, h=h: self.tell(n, s, h)) for n, s, h in r], 64, 41, 9); p.acts([('b', 'Back', self.back)])
    def tell(self, n, s, how): self.a.go(Confirm(self.a, n, 'This is set up and working.' if s == 'ok' else how, 'OK', None, safe=False, icon='save' if s == 'ok' else 'warn'))


class About(Screen):
    """Who made this, where it lives, and its updates."""
    def __init__(self, a): super().__init__(a); a.spawn(a.look_for_update())
    def qr(self, p, x, y, k=3, edge=4):
        """Plain boxes, not a picture: sharper, and the screen's JPEG decoder spoils a corner of it. Always square."""
        x, y = d.px(x), d.py(y)
        m = [[v == '1' for v in r] for r in open(os.path.join(ASSETS, 'qr.txt')).read().split()]; n = len(m); w = (n + 2 * edge) * k; out = d.rect(WHITE, x, y, x + w - 1, y + w - 1)
        for r in range(n):
            for c in range(n):
                if not m[r][c]: continue
                e = c; b = r
                while e + 1 < n and m[r][e + 1]: e += 1
                while b + 1 < n and all(m[b + 1][c:e + 1]): b += 1
                for q in range(r, b + 1): m[q][c:e + 1] = [False] * (e + 1 - c)
                out += d.rect(NAVY, x + (c + edge) * k, y + (r + edge) * k, x + (e + edge + 1) * k - 1, y + (b + edge + 1) * k - 1)
        p.add((x, y, x + w - 1, y + w - 1), out, True)
    def draw(self, p):
        a = self.a; who = a.conf['author'].strip()[:13]; ini = ''.join(w[0] for w in who.split()[:2]).upper() or 'E3'; p.fill(12, 14, 90, 90, NAVY, WHITE, 2)
        p.text(57 - 16 * len(ini), 27, ini, 9, YELLOW)
        p.text(114, 14, 'Ender 3', 4); p.text(114, 46, 'screen for Klipper', 1, LINE); who and p.text(114, 64, 'made by', 1, LINE)
        if who: p.text(114, 82, who, 3, YELLOW)
        p.line([(12, 118), (260, 118)], LINE); p.text(12, 128, 'On GitHub', 1, LINE); p.text(12, 146, REPO.split('/')[0] + '/', 2, WHITE); p.text(12, 168, REPO.split('/')[1], 2, WHITE)
        p.text(146, 210, 'Scan me', 3, WHITE); p.para(146, 244, 'Code, help and new versions', 1, LINE, 114)
        u = a.update_text(); p.fill(0, 346, 272, 90, NAVY, LINE); p.text(12, 354, u[0], 2, YELLOW if a.update_ready() else WHITE); p.para(12, 380, u[1], 1, LINE)
        self.qr(p, 12, 189, edge=3) if d.small else self.qr(p, 12, 200)
        p.acts(([('u', 'Update', self.update)] if a.update_ready() else [('c', 'Check', lambda: a.spawn(a.look_for_update(True)))]) + [('b', 'Back', self.back)])
        p.start = 'u' if a.update_ready() else 'b'
    def update(self):
        a = self.a
        a.do('update', lambda: a.go(Confirm(a, 'Update now?', 'Downloads the new version and restarts Klipper and the screen. About a minute.', 'Update', a.update_now, 'Not now', safe=False, icon='save')))


class Health(Screen):
    def draw(self, p):
        a, x, t = self.a, self.P.pi, self.P.totals; p.head('Computer'); art.pi(p, chip=True); p.text(98, 172, 'Runs Klipper', 2, LINE); m = x.get('system_memory') or {}
        p.grid2([('Heat', '%d°' % x['cpu_temp'] if x.get('cpu_temp') else '--', 0), ('Power', 'Low now' if a.low_power(True) else 'Was low' if a.low_power() else 'No sensor' if not a.power_known() else 'Fine', a.low_power()), ('Memory', '%d%% used' % round(100 * m['used'] / m['total']) if m.get('total') else '--', 0), ('On for', hm(x['system_uptime']) if x.get('system_uptime') else '--', 0), ('Printing time', '%dh' % (t.get('total_print_time', 0) // 3600), 0), ('Prints', '%d' % t.get('total_jobs', 0), 0)], 208, 58); p.text(12, 392, 'Wi-Fi, ' + a.address, 1, LINE); p.acts([('b', 'Back', self.back)])


class Macros(Screen):
    def draw(self, p):
        ms = self.P.macros(); p.head('Macros', 'New ones appear by themselves')
        if not ms: p.para(12, 120, 'No macros found.')
        if ms: p.start = 'm ' + ms[0]; p.sel = p.sel or p.start; p.top_back(self.back)
        self.listing(p, [('m ' + m, m.replace('_', ' ').capitalize()[:22], '', lambda m=m: self.pick(m)) for m in ms], 64, 41, 9); p.acts([('b', 'Back', self.back)])
    def pick(self, m):
        a = self.a; go = {'SCREW_TILT': (lambda: screw_check(a)) if corner(self.P) else None, 'DRY_FILAMENT': (lambda: a.go(Dry(a))) if self.P.can_dry else None, 'PURGE_LINE': (lambda: Filament(a).purge()) if self.P.has_macro('PURGE_LINE', 'TEMP') else None}.get(m.upper())
        if go: return go()
        d_ = self.P.setting('gcode_macro ' + m, 'description', '') or ''; d_ = '' if d_ == 'G-Code macro' else d_.split('.')[0] + '. '; a.do('macro', lambda: a.go(Confirm(a, 'Run it?', m.upper() + '. ' + d_[:90].strip() + ' It may heat or move the printer.', 'Run', lambda: a.run(m, 'Running', m, need=('macro', m)))), m)


class ScreenSet(Screen):
    def draw(self, p):
        a, c = self.a, self.a.conf; b = a.value if self.editing and p.sel == 'b' else c['brightness']; p.text(14, 12, 'Brightness', 2, LINE); p.big(8, 40, '%d' % b, '%'); p.ruler(174, 0, 100, c['brightness'], b); p.text(8, 192, 0, 1, LINE); p.text(204, 192, 100, 1, LINE, align='right', w=60)
        r = [('b', 'Brightness', '%d%%' % b, Edit(lambda: c['brightness'], lambda v: a.set('brightness', int(v)), 5, 10, 100, live=True)), ('s', 'Sleep', 'Settings', lambda: a.go(SleepSet(a))), ('k', 'Knob', 'Reversed' if c['knob_reversed'] else 'Normal', lambda: a.set('knob_reversed', not c['knob_reversed'])), ('c', 'Clicks', 'On' if c['clicks'] else 'Off', lambda: a.set('clicks', not c['clicks'])), *([('p', 'Pictures', 'Real' if c['pictures'] else 'Boxes', lambda: a.go(PicTest(a)))] if d.has_pictures() else []), *([('m', 'Theme', c['theme'].capitalize(), lambda: a.set_theme('original' if c['theme'] == 'minimal' else 'minimal'))] if not d.small else []), ('r', 'Redraw', 'All', a.repaint)]; p.rows(r, 216, min(36, 219 // len(r))); p.acts([('q', 'Back', self.back)])


class PicTest(Screen):
    """Some screens can show small pictures sent over the cable, others need newer software for it. Only the eye can tell."""
    tiles = None
    def draw(self, p):
        a = self.a; p.head('Picture test', 'Look inside the two frames')
        if not PicTest.tiles:
            from PIL import Image, ImageDraw
            PicTest.tiles = []
            for n in (0, 1):
                im = Image.new('RGB', (96, 96), '#0B2C63'); q = ImageDraw.Draw(im); (q.ellipse if n else q.polygon)((12, 12, 84, 84) if n else [(48, 10), (86, 84), (10, 84)], fill='#FFD84D'); PicTest.tiles.append(d.jpeg_bytes(im))
        for n, x in enumerate((24, 152)):
            p.fill(x - 4, 72, 104, 104, NAVY, WHITE, 2); X = x; p.add((X, 76, X + 95, 171), PicTest.tiles[n], True, 'test%d' % n); p.items[-1].jpeg = (X, 76, PicTest.tiles[n])
        p.para(12, 196, 'Do you see a yellow triangle on the left and a yellow circle on the right?', 2, WHITE)
        p.para(12, 296, 'Yes: real pictures. No, or only one of them: everything is drawn with boxes. That always works.', 1)
        p.acts([('n', 'No', lambda: self.pick(False)), ('y', 'Yes', lambda: self.pick(True))]); p.start = 'n'
    def pick(self, on): self.a.back(); self.a.set_pictures(on)


class SleepSet(Screen):
    def draw(self, p):
        a, c = self.a, self.a.conf; p.text(14, 12, 'Sleep', 2, LINE); M = [(168, 60), (140, 62), (116, 76), (102, 98), (98, 122), (104, 148), (120, 170), (144, 182), (170, 182), (192, 172), (208, 150), (188, 154), (170, 148), (156, 134), (148, 114), (148, 92), (156, 74)]; p.shape(M, BLUE, YELLOW, 2); p.line([(206, 62), (206, 78)]); p.line([(198, 70), (214, 70)]); p.line([(226, 96), (226, 106)]); p.line([(221, 101), (231, 101)])
        T = [0, 1, 2, 5, 10, 30]; f = lambda v: '%d min' % v if v else 'Never'; n = lambda k: (lambda: a.set(k, T[(T.index(c[k]) + 1) % len(T)] if c[k] in T else 10))
        p.rows([('n', 'Sleep now', '', a.sleep), ('p', 'In prints', f(c['sleep_print']), n('sleep_print')), ('d', 'While drying', f(c['sleep_dry']), n('sleep_dry')), ('i', 'When idle', f(c['sleep_idle']), n('sleep_idle')), ('s', 'Shows', 'Nothing' if c['sleep_dark'] else 'Dim numbers', lambda: a.set('sleep_dark', not c['sleep_dark'])), ('l', 'Night light', '%d%%' % (a.value if self.editing and p.sel == 'l' else c['sleep_brightness']), Edit(lambda: c['sleep_brightness'], lambda v: a.set('sleep_brightness', int(v)), 5, 5, 60))], 244, 32); p.acts([('b', 'Back', self.back)])


class Restart(Screen):
    def draw(self, p):
        a = self.a; busy = self.P.active; p.disc(136, 118, 62, BLUE, WHITE); p.arc(136, 126, 32, 38, 322, YELLOW, 5); p.line([(136, 80), (136, 120)], YELLOW, 5); p.text(12, 206, 'Locked while printing' if busy else 'What should restart?', 2, LINE)
        q = lambda t, b, f, i='warn': (lambda: a.do('restart', lambda: a.go(Confirm(a, t, b + (' Drying stops.' if self.P.drying() else ''), 'Yes', f))))
        p.rows([('k', 'Restart Klipper', 'Settings', q('Restart Klipper?', 'Reads the settings again. Takes about 10 s.', lambda: a.restart('RESTART', 'restart'))), ('b', 'Restart board', 'After error', q('Restart board?', 'Restarts Klipper and the printer board.', lambda: a.restart('FIRMWARE_RESTART', 'restart'))), ('p', 'Restart computer', '2 min', q('Restart it?', 'The screen comes back after about 2 minutes.', lambda: a.machine('reboot'))), ('o', 'Turn off', 'To unplug', q('Turn it off?', 'Wait 20 seconds before you cut the power.', lambda: a.machine('shutdown')))], 246, 47); p.acts([('q', 'Back', self.back)])


# ---------------------------------------------------------------- sleep
class Sleep(Screen):
    night = True
    def name(self): return 'Sleep' + ('p' if self.P.active else 'd' if self.P.drying() else 'i')
    def draw(self, p):
        P = self.P; dr = P.drying(); p.target('w', self.a.wake); MID = lambda y, s, f, c=DIM: p.text(0, y, s, f, c, align='center', w=272)
        if self.a.conf['sleep_dark']: return
        if P.active:
            pc = '%d%%' % min(99, int(P.progress * 100)); p.big(136 - 16 * len(pc), 134, pc, night=True); p.fill(36, 260, 200, 3, DUSK); e = int(200 * P.progress); e > 1 and p.fill(36, 260, e, 3, DIM); L = P.left
            if P.job == 'paused': MID(284, 'Paused', 3)
            elif L is not None: MID(284, hm(L) + ' left', 3); MID(316, 'ends ' + clock(time.time() + L), 2)
        elif dr:
            left = dr['start'] + dr['total'] - time.time(); f = round(left / dr['total'] * 240) / 240; p.ring(136, 196, 92, f if f > .01 else 0, DIM, 3, DUSK, 3); s = '%dh%02d' % (left // 3600, left % 3600 // 60) if left >= 3600 else '%dm' % (left // 60); MID(164, s, 9 if len(s) < 6 else 7); MID(312, 'Drying at %d°' % P.bed[1], 3); MID(342, 'ends ' + clock(time.time() + left), 2)
        else: MID(170, clock(), 9); MID(246, time.strftime('%A %d %B').replace(' 0', ' '), 2); MID(326, 'Nozzle %d°  Bed %d°' % (round(P.nozzle[0]), round(P.bed[0])), 2); MID(436, 'Turn the knob to wake', 1)
