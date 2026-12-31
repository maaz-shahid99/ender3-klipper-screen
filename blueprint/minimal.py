"""Minimal: white space, one smooth typeface, one accent, one idea on a page.

A page listed in PAGES is drawn here. It takes everything it shows and every
button from the page in screens.py, so nothing can be missing in one of them.
A page that is not listed looks as in Original."""
import time
from . import dwin as d
from .printer import clock, hm, outline, pretty
from .theme import RED, Theme


class Minimal(Theme):
    name = 'minimal'
    ground, ink, soft, line, faint, accent, hot, tile, alarm, paper_on = (d.rgb(h) for h in ('#F6F6F4', '#141414', '#6A6A6A', '#DEDEDE', '#ADADAD', '#FF5A1F', '#C23A08', '#EFEFEF', '#C8280C', '#FFFFFF'))
    pages = {}

    def paper(self, night=False): return self.ground
    def clean(self, box, paper): return d.rect(paper, *box)
    def blank(self, paper): return d.clear(paper)

    def rows(self, p, items, top=84, h=52, font=2, vfont=1, box=True):
        """items: (id, label, value, press or Edit)"""
        for i, (tid, a, v, act) in enumerate(items):
            y = top + i * h; edit = act if hasattr(act, 'step') else None; on = p.target(tid, None if edit else act, edit); held = on and p.editing and edit
            p.first, p.grp = 2 if on else 1, ('row', i); bg, fg = (self.ink, self.paper_on) if on else (self.ground, self.ink)
            if on: p.slab(10, y, 252, h - 4, bg)
            else: p.fill(10, y, 252, h - 4, bg)
            v = '◄ %s ►' % v if held else str(v); cw, ch = d.FONTS[font]; vw, vh = d.FONTS[vfont]
            p.text(24, y + (h - 4 - ch) // 2, a, font, fg, bg)
            if v: p.text(24, y + (h - 4 - vh) // 2, v, vfont, self.accent if held else fg if on else self.soft, bg, 'right', 224)
            p.first, p.grp = 0, None

    def acts(self, p, items, base=None):
        n = len(items); x = 16; f = 2 if max(len(it[1]) for it in items) * 10 <= (240 - 6 * (n - 1)) // n - 12 else 1; cw, ch = d.FONTS[f]
        for i, it in enumerate(items):
            tid, a, act = it[:3]; w = (240 - 6 * (n - 1)) * (i + 1) // n + 6 * i + 16 - x; on = p.target(tid, act); p.first, p.grp = 2 if on else 1, ('act', i)
            bg = self.tile if not on else self.alarm if RED in (it[3:] or (base,)) else self.ink
            p.slab(x, 396, w, 44, bg, 10); p.text(x, 396 + (44 - ch) // 2, a, f, self.paper_on if on else self.ink, bg, 'center', w); x += w + 6; p.first, p.grp = 0, None


MINIMAL = Minimal()
M = MINIMAL
END = 252   # right margin


def right(p, y, s, font=1, c=None, bg=None, x=END, w=120): p.text(x - w, y, s, font, M.soft if c is None else c, bg, 'right', w)


def short(s, n): return s if len(s) <= n else s[:n - 2].rstrip() + '..'


def menu(s, p):
    p.title('Home'); p.rows([(n, n, sub, go) for n, sub, go in s.entries()], 84, 52); p.hint('Choose', 'Open', 'Sleep')


def files(s, p):
    a, P = s.a, s.P; fs = P.files
    if not fs:
        p.title('No files yet' if fs is not None else 'Reading files'); p.para(20, 76, 'Send one from OrcaSlicer or Mainsail and it appears here.' if fs is not None else 'One moment.', 2, M.soft, 232, 4); p.acts([('b', 'Back', s.back)]); p.hint('', 'Back', 'Back'); return
    items, cur = s.entries(p); ids = [i[0] for i in items]; i = ids.index(cur); m = a.want_meta(cur)
    on = p.target('t', s.back)
    for it in items: p.target(it[0], it[3])
    on = p.target('b', s.back) or on
    for q in ids[i + 1:i + 4]: a.want_meta(q)
    # Large letters and the shape follow when the knob rests, so that the names keep up with it
    rest = time.time() - a.last_turn > .3
    if rest or not s.old.get('p'): s.old['p'] = cur
    else: a.loop.call_later(.32, a.touch)
    p.first = 0 if rest else 2; p.title(items[i][1][:46], quick=not rest)
    p.text(20, 62, ', '.join(x for x in (hm(m['estimated_time']) if m.get('estimated_time') else '', '%d g' % round(m['filament_weight_total']) if m.get('filament_weight_total') else '', '%.1f mm tall' % m['object_height'] if m.get('object_height') else '') if x)[:29], 1, M.soft); p.first = 1
    for k, it in enumerate(items[i + 1:i + 4]): p.text(20, 290 + 31 * k, short(it[1], 17), 2, M.soft if k else M.ink); right(p, 292 + 31 * k, it[2], w=56)
    p.first = 2 if on else 1; bg = M.ink if on else M.tile; p.slab(172, 396, 84, 44, bg, 10); p.text(172, 408, 'Back', 2, M.paper_on if on else M.ink, bg, 'center', 84); p.first = 1
    p.text(20, 410, '%d of %d' % (i + 1, len(items)), 1, M.soft); p.first = 0; p.hint('Choose', 'Back' if on else 'Open', 'Back')
    p.slab(16, 86, 240, 192, M.tile, 14); f = a.front(s.old['p'], rest)
    if f: o = outline(f, 200, 156); p.tower(136 - o[0] // 2, 260, o, 1, M.ink)
    elif s.old['p'] in a.fronts: p.text(36, 174, 'No drawing of this part', 1, M.soft, M.tile, 'center', 200)


def printing(s, p):
    a, P, w = s.a, s.P, s.a.part; m = s.mode()
    if m == 'heating': return heating(s, p)
    s.pause_clock(m); pct = s.percent(); L = P.left; soft = M.soft; name = pretty(P.file)[:29] if P.file else ''
    x = p.amount(12, 54, pct, 'XL'); p.first = 1; p.text(x + 4, 60, '%', 5, soft); left = hm(L) + ' left' if L is not None else 'Time not known'
    if m == 'paused': p.text(20, 170, 'Paused for ' + hm(time.time() - s.paused_at), 3, M.hot); p.text(20, 200, left, 1, soft)
    else: p.text(20, 170, left, 3, M.ink); L is not None and p.text(20, 200, 'Ready at ' + clock(time.time() + L), 1, soft)
    (n, nt), (b, bt) = P.nozzle, P.bed; p.text(20, 344, 'Nozzle %d°' % round(n), 1, M.hot if nt and abs(n - nt) > 5 else soft); p.text(20, 364, 'Bed %d°' % round(b), 1, M.hot if bt and abs(b - bt) > 4 else soft)
    s.acts(p, s.orders(m)); p.first = 0; p.text(20, 24, name, 1, soft); p.hint('Choose', 'Press', 'Sleep')
    z = P.g('gcode_move', 'gcode_position', [0, 0, 0, 0])[2]; ready = w.state == 'ready' and w.layers
    if ready and w.layer:
        p.amount(18, 236, w.layer, 'S'); p.text(20, 268, 'of %d layers' % w.layers, 1, soft); p.text(20, 292, '%.1f mm' % w.z, 1, M.ink); p.text(20, 310, '%d%% drawn' % round(w.frac * 100) if w.shape == 'flat' else 'of %.1f mm' % w.height, 1, soft)
    else: p.text(20, 292, '%.1f mm' % z, 1, M.ink)
    if w.front: o = outline(w.front, 116, 146); p.tower(END - o[0], 382, o, w.z / max(w.height, .01) if ready else 0)
    elif w.state == 'drawing': p.text(124, 366, 'Drawing the part', 1, soft)


def heating(s, p):
    P = s.P; st = s.steps(); p.title('Heating', pretty(P.file)[:29] if P.file else '')
    for i, (name, (v, to), (_, ok, eta)) in enumerate((('Nozzle', P.nozzle, st[1]), ('Bed', P.bed, st[0]))):
        y = 94 + i * 110; p.amount(16, y + 27, '%d' % round(v), 'M', M.ink if ok else M.hot); p.text(20, y, name, 2, M.ink); right(p, y + 2, 'to %d°' % to if to else 'off')
        right(p, y + 48, eta, 2, M.ink if ok else M.hot); p.meter(20, y + 82, 232, v / to if to else 0)
    for i, (name, ok, eta) in enumerate(st[2:]): p.text(20, 318 + i * 30, name, 2, M.ink if ok else M.soft); right(p, 318 + i * 30, eta, 2, M.ink if ok else M.soft)
    s.acts(p, s.orders('heating')); p.hint('Choose', 'Press', 'Sleep')


def tune(s, p):
    v, k = s.values(p); n, u, lo, hi, _, _ = s.spec(k); held = s.editing and p.sel == k
    p.title('Adjust', '%d to %d%s, was %d%s' % (lo, hi, u, round(s.start[k]), u) if p.sel in s.SPEC else 'While printing' if s.P.active else '')
    for i, q in enumerate(s.has()):
        y = 90 + i * 52; on = p.target(q, None, s.edit(q)); p.first, p.grp = 2 if on else 1, ('row', i); name, u, lo, hi, _, _ = s.spec(q); h = on and held; dl = round(v[q] - s.start[q])
        p.text(20, y, name, 2, M.ink if on else M.soft); right(p, y, '%d%s' % (round(v[q]), u), 2, M.hot if h else M.ink if on else M.soft, w=60)
        if dl: right(p, y + 2, '%+d' % dl, 1, M.hot, x=184, w=48)
        p.slider(20, y + 24, 232, (v[q] - lo) / max(1, hi - lo), on, h)
    on = p.target(*s.nudge()[:2]); p.first, p.grp = 2 if on else 1, ('row', 9); bg, fg = (M.ink, M.paper_on) if on else (M.tile, M.ink)
    p.slab(16, 350, 240, 38, bg, 10); p.text(28, 359, 'Nozzle height', 2, fg, bg); right(p, 361, s.nudge()[2], 1, fg if on else M.soft, bg, 244, 88); p.first, p.grp = 0, None
    if s.editing: p.hint('Change', 'Keep', 'Undo')
    else: p.acts(s.orders()); p.hint('Choose', 'Press', 'Back')


Minimal.pages = {'Menu': menu, 'Files': files, 'Print': printing, 'Tune': tune}
