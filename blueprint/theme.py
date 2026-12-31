"""Themes: what a page's parts look like. A page says what it shows; the theme says how.

Original is the blueprint this screen has had from the start: navy squared paper, white lines, one yellow."""
import functools, json, math, os
from . import dwin as d

NAVY, GRID, LINE, WHITE, YELLOW, BLUE, RED = (d.rgb(h) for h in ('#0B2C63', '#1A427F', '#9CC2F7', '#EAF3FF', '#FFD84D', '#123F86', '#FF7A59'))
NIGHT, DUSK, DIM = d.rgb('#050F24'), d.rgb('#2B4A80'), d.rgb('#5F86BF')
def grid_x(): return range(16, d.W, 24)
def grid_y(): return range(0, d.H, 24)


@functools.lru_cache(None)
def letters():
    """Inter as boxes: size -> letter -> (width, [(x, y, w, h)])."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts', 'letters.json'), encoding='utf-8') as f: return json.load(f)


def rounded(c, x, y, w, h, r):
    """A box with round corners as plain boxes: (colour, x0, y0, x1, y1)."""
    r = min(r, h // 2, w // 2); out = []; last = None
    for j in range(r + 1):
        i = round(r - math.sqrt(max(0, r * r - (r - j - .5) ** 2))) if j < r else 0
        if last is None or last - i > 1 or not i: out.append((c, x + i, y + j, x + w - 1 - i, y + h - 1 - j)); last = i
        if not i: break
    return out


def draw(boxes): return b''.join(d.rect(*b) for b in boxes)


class Theme:
    """Parts that every theme has. Another theme gives other colours, or draws a part in its own way.
    They are made for the 272 x 480 screens; the small screen keeps Original."""
    SLOT = {'XL': (78, 100), 'M': (34, 45), 'S': (20, 30)}   # every digit has a place of its own, so only a digit that changed is sent
    LEFT, WIDE = 20, 232

    def paint(self, p, box, boxes, color=None):
        """Boxes that together fill one place on the page."""
        x, y, w, h = box; p.add((x, y, x + w - 1, y + h - 1), draw(boxes), True, color=color); p.items[-1].rects = boxes

    def slab(self, p, x, y, w, h, c, r=12, under=None):
        """A box with round corners."""
        self.paint(p, (x, y, w, h), [(self.ground if under is None else under, x, y, x + w - 1, y + h - 1)] + rounded(c, x, y, w, h, r))

    def write(self, p, x, y, s, size, c):
        """Large letters on whatever is there. One at a time, so that a click never waits for a whole word."""
        X = x
        for ch in s:
            adv, bx = letters()[size].get(ch) or letters()[size]['?']; q = [(c, round(X) + a, y + b, round(X) + a + w - 1, y + b + h - 1) for a, b, w, h in bx]; X += adv
            if q: p.add((min(b[1] for b in q), min(b[2] for b in q), max(b[3] for b in q), max(b[4] for b in q)), draw(q), color=c, geo=('letters', q[0][1], y, ch, size))

    def title(self, p, s, sub='', quick=False):
        """The name of a page. Built-in letters while the knob turns, and for what is too long or too much for large ones."""
        t = letters()['S']; q = [t.get(c) or t['?'] for c in s]
        if not quick and sum(v[0] for v in q) <= self.WIDE + 8 and sum(len(v[1]) for v in q) <= 115: self.write(p, self.LEFT - 2, 24, s, 'S', self.ink)
        elif len(s) <= 19: p.text(self.LEFT, 28, s, 4 if len(s) <= 16 else 3, self.ink)
        else:
            from .page import wrap
            for i, l in enumerate(wrap(s, 23)[:2]): p.text(self.LEFT, 16 + 21 * i, l[:23], 2, self.ink)
        if sub: p.text(self.LEFT, 62, sub, 1, self.soft)

    def amount(self, p, x, y, s, size, c=None):
        """A large number."""
        slot, h = self.SLOT[size]; c = self.ink if c is None else c
        for ch in str(s):
            adv, bx = letters()[size][ch]; w = slot if ch.isdigit() else math.ceil(adv); X = x + max(-min(b[0] for b in bx), min(w - max(b[0] + b[2] for b in bx), round((w - adv) / 2)))
            self.paint(p, (x, y - 2, w, h + 2), [(self.ground, x, y - 2, x + w - 1, y + h - 1)] + [(c, X + a, y + b, X + a + e - 1, y + b + f - 1) for a, b, e, f in bx]); x += w
        return x

    def meter(self, p, x, y, w, f, c=None):
        """How far something is."""
        n = round(max(0, min(1, f)) * w / 2) * 2; self.paint(p, (x, y, w, 4), [(self.line, x, y, x + w - 1, y + 3)] + ([(self.accent if c is None else c, x, y, x + n - 1, y + 3)] if n else []))

    def slider(self, p, x, y, w, f, on=False, held=False):
        """A value between two ends, 18 high."""
        c = self.accent if held else self.ink if on else self.faint; n = round(max(0, min(1, f)) * (w - 16))
        self.paint(p, (x, y, w, 18), [(self.ground, x, y, x + w - 1, y + 17), (self.line, x, y + 7, x + w - 1, y + 10), (c, x, y + 7, x + n + 7, y + 10)] + rounded(c, x + n, y + 1, 16, 16, 8))

    def tower(self, p, x, foot, shape, grown=1.0, c=None):
        """The front of a part (printer.outline), standing on foot. What exists so far has the accent."""
        w, h, boxes = shape; top = foot - h; edge = foot - max(2 * (grown > 0), round(h * max(0, min(1, grown)))); c = self.accent if c is None else c
        one = 'pic.front%x.' % hash((x, foot, tuple(boxes)))   # another part: the painter wipes all of the old one in one go
        for i, (x0, y0, x1, y1) in enumerate(boxes):   # a box each, so a new layer sends only the boxes it touches
            a, b = top + y0, top + y1; q = []
            if a < edge: q.append((self.line, x + x0, a, x + x1, min(b, edge - 1)))
            if b >= edge: q.append((c, x + x0, max(a, edge), x + x1, b))
            self.paint(p, (x + x0, a, x1 - x0 + 1, b - a + 1), q); p.items[-1].key = one + str(i)

    def hint(self, p, turn, press, hold=''):
        """What the knob does here: turn, press, hold."""
        for x, s, marks in ((20, turn, [(self.ink, 20, 460, 21, 467), (self.ink, 24, 458, 25, 469)]), (102, press, rounded(self.ink, 102, 460, 8, 8, 4)), (184, hold, [(self.ink, 184, 463, 193, 464)])):
            if s: p.add((x, 458, x + 9, 469), draw(marks), color=self.ink, geo=('mark', x)); p.text(x + (12 if x < 100 else 14), 456, s, 1, self.soft)


class Original(Theme):
    name = 'original'
    ground, ink, soft, line, faint, accent, hot, tile, alarm = NAVY, WHITE, LINE, BLUE, DIM, YELLOW, YELLOW, BLUE, RED
    pages = {}   # pages this theme draws in its own way; every other page is drawn as in Original

    def paper(self, night=False): return NIGHT if night else NAVY

    def clean(self, box, paper):
        x0, y0, x1, y1 = box; out = d.rect(paper, x0, y0, x1, y1)
        if paper == NAVY:
            for x in grid_x():
                if x0 <= x <= x1: out += d.poly(GRID, [(x, y0), (x, y1)])
            for y in grid_y():
                if y0 <= y <= y1: out += d.poly(GRID, [(x0, y), (x1, y)])
        return out

    def blank(self, paper):
        out = d.clear(paper)
        if paper == NAVY:
            out += b''.join(d.rect(GRID, x, 0, x, d.H - 1) for x in grid_x()) + b''.join(d.rect(GRID, 0, y, d.W - 1, y) for y in grid_y())
        return out

    # ---- parts of a page ----
    def big(self, p, x, y, s, unit='', night=False):
        """Large digits."""
        c = DIM if night else YELLOW; p.text(x, y + 4, s, 9, c); unit and p.text(x + 32 * len(s) + 2, y + 32, unit, 5, c)

    def num(self, p, x, y, s, unit='', c=YELLOW):
        p.text(x, y, s, 9, c)
        if unit: p.text(x + 32 * len(s) + 4, y + 26, unit, 5, c)

    def bar(self, p, x, y, w, f, c=YELLOW):
        p.line([(x, y - 7), (x, y + 7)], LINE); p.line([(x + w, y - 7), (x + w, y + 7)], LINE); x, y, w, _ = p.spot(x, y, w, 1); e = min(x + w - 1, int(x + w * max(0, min(1, f))))   # the end mark stays free
        p.add((x, y - 2, x + w, y + 2), (d.rect(c, x + 1, y - 2, e, y + 2) if e > x else b'') + (d.rect(NAVY, e + 1, y - 2, x + w - 1, y - 1) + d.rect(LINE, e + 1, y, x + w - 1, y) + d.rect(NAVY, e + 1, y + 1, x + w - 1, y + 2) if e < x + w - 1 else b''), True)

    def ruler(self, p, y, lo, hi, was, now):
        p.line([(16, y), (256, y)], LINE)
        for i in range(21): p.line([(16 + 12 * i, y), (16 + 12 * i, y - (14 if i % 5 == 0 else 7))], LINE)
        k = lambda v: 16 + 240 * max(0, min(1, (v - lo) / (hi - lo))); a, b = k(was), k(now)
        if abs(b - a) > 2: p.line([(a, y), (a, y + 12), (b, y + 12), (b, y)], YELLOW)
        p.shape([(b, y - 16), (b - 7, y - 30), (b + 7, y - 30)], YELLOW)

    def balloon(self, p, x, y, n, on=False):
        p.disc(x, y, 12, YELLOW if on else NAVY, YELLOW if on else WHITE); p.text(x - 4, y - 8, n, 1, NAVY if on else WHITE)

    def rows(self, p, items, top=246, h=38, font=2, vfont=1, box=True):
        """items: (id, label, value, press or Edit)"""
        for i, it in enumerate(items):
            tid, a, v, act = it; y = top + i * h; edit = act if hasattr(act, 'step') else None
            on = p.target(tid, None if edit else act, edit); ed = on and p.editing and edit; p.first, p.grp = 2 if on else 1, ('row', i)
            bg = NAVY if ed or not on else YELLOW; fg = YELLOW if ed else NAVY if on else WHITE
            if ed: p.fill(0, y, 272, h, NAVY, YELLOW, 3); v = '◄ %s ►' % v
            else: p.fill(0, y, 272, h, bg, None); p.fill(0, y, 272, 1, LINE)
            cw, ch = d.FONTS[font]; vw, vh = d.FONTS[vfont]; v = str(v)
            p.text(12, y + (h - ch) // 2 + 1, a, font, fg, bg, w=248 - len(v) * vw - 6 if v else 248)
            if v: p.text(12, y + (h - vh) // 2 + 1, v, vfont, fg if on else LINE, bg, 'right', 248)
            p.first, p.grp = 0, None

    def acts(self, p, items, base=YELLOW):
        n = len(items); x = 0
        for i, it in enumerate(items):
            tid, a, act = it[:3]; hot = it[3] if len(it) > 3 else base; w = 272 * (i + 1) // n - x; on = p.target(tid, act); p.first, p.grp = 2 if on else 1, ('act', i); f = 2 if len(a) * 10 <= w - 6 else 1; cw, ch = d.FONTS[f]
            p.fill(x, 436, w, 44, hot if on else NAVY, LINE); p.text(x + 1, 436 + (44 - ch) // 2, a, f, NAVY if on else WHITE, hot if on else NAVY, 'center', w - 2); x += w; p.first, p.grp = 0, None

    def top_back(self, p, act):
        """A second Back above a long list, one step up from its first line."""
        on = p.target('t', act); p.first, p.grp = 2 if on else 1, ('top', 0)
        p.fill(186, 6, 80, 27, YELLOW if on else NAVY, LINE); p.text(187, 10, '◄ Back', 2, NAVY if on else WHITE, YELLOW if on else NAVY, 'center', 78); p.first, p.grp = 0, None

    def cell(self, p, x, y, w, h, label, value, font=4, c=WHITE, bg=NAVY):
        p.fill(x, y, w, h, bg, LINE); k = NAVY if bg != NAVY else LINE
        p.text(x + 8, y + 4, label, 1, k, bg, w=w - 10); p.text(x + 8, y + 20, value, font, NAVY if bg != NAVY else c, bg, w=w - 10)

    def grid2(self, p, items, top, h):
        for i, (a, v, hot) in enumerate(items):
            p.cell((i % 2) * 135, top + i // 2 * (h - 1), 137 if i % 2 else 136, h, a, v, 3 if len(v) * 12 <= 126 else 2, WHITE, YELLOW if hot else NAVY)

    def head(self, p, a, b=''): p.text(12, 10, a, 3, WHITE); b and p.text(12, 36, b, 1, LINE)


ORIGINAL = Original()
