"""Themes: what a page's parts look like. A page says what it shows; the theme says how.

Original is the blueprint this screen has had from the start: navy squared paper, white lines, one yellow."""
from . import dwin as d

NAVY, GRID, LINE, WHITE, YELLOW, BLUE, RED = (d.rgb(h) for h in ('#0B2C63', '#1A427F', '#9CC2F7', '#EAF3FF', '#FFD84D', '#123F86', '#FF7A59'))
NIGHT, DUSK, DIM = d.rgb('#050F24'), d.rgb('#2B4A80'), d.rgb('#5F86BF')
def grid_x(): return range(16, d.W, 24)
def grid_y(): return range(0, d.H, 24)


class Original:
    name = 'original'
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
THEMES = {t.name: t for t in (ORIGINAL,)}
