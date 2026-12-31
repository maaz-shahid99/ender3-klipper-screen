"""A page is a list of drawn items. Only what changed is sent to the screen."""
import difflib, math
from . import dwin as d
from .theme import BLUE, DIM, DUSK, GRID, LINE, NAVY, NIGHT, ORIGINAL, RED, WHITE, YELLOW, grid_x, grid_y



class Item:
    """color: set when it paints one colour only. geo: its outline without the
    colour, so a new colour can go straight over the old one. pts: a thin line.
    first: 2 = the selected control, 1 = other controls. grp: drawn in one go."""
    __slots__ = ('key', 'box', 'cmd', 'solid', 'color', 'geo', 'pts', 'first', 'grp', 'glass', 'want', 'rects', 'jpeg', '_parts')

    def __init__(self, key, box, cmd, solid, color=None, geo=None, pts=None, first=0, grp=None):
        self.key, self.box, self.cmd, self.solid, self.color, self.geo, self.pts, self.first, self.grp = key, box, cmd, solid, color, geo, pts, first, grp; self.glass = None; self._parts = None; self.want = cmd; self.rects = None; self.jpeg = None

    @property
    def look(self): return ('solid', self.box) if self.solid else self.geo or self.cmd

    @property
    def parts(self):
        """Small boxes that follow a line, so a long slanted one doesn't claim everything around it."""
        if self._parts is None:
            if not self.pts: self._parts = [self.box]
            else:
                pts, m = self.pts; self._parts = q = []
                for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                    n = max(1, min(12, int(min(abs(bx - ax), abs(by - ay)) / 6)))
                    for i in range(n):
                        x0, x1 = ax + (bx - ax) * i / n, ax + (bx - ax) * (i + 1) / n; y0, y1 = ay + (by - ay) * i / n, ay + (by - ay) * (i + 1) / n; q.append((min(x0, x1) - m, min(y0, y1) - m, max(x0, x1) + m, max(y0, y1) + m))
        return self._parts


def over(a, b):
    """Does drawing a spoil b, which belongs on top of it?"""
    if not hits(a.box, b.box) or a.color is not None and a.color == b.color: return False
    return a.pts is None and b.pts is None or any(hits(x, y) for x in a.parts for y in b.parts)


def hits(a, b): return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def wrap(s, n):
    out = []
    for part in s.split('\n'):
        ln = ''
        for w in part.split(' '):
            while len(w) > n > 4:   # longer than a line, like a file path: break it
                k = n - len(ln) - 1 if ln else n
                if k < 5: out.append(ln); ln = ''; continue
                out.append((ln + ' ' if ln else '') + w[:k]); ln, w = '', w[k:]
            if ln and len(ln) + 1 + len(w) > n: out.append(ln); ln = w
            else: ln = (ln + ' ' + w) if ln else w
        out.append(ln)
    return out


class Page:
    def __init__(self, night=False, look=None):
        self.look = look or ORIGINAL; self.items = []; self.night = night; self.targets = []; self.sel = None; self.editing = False; self.n = 0; self.first = 0; self.grp = None; self.start = None

    def copy(self):
        """The same page with items of its own, so a second painter can draw it too."""
        q = Page(self.night, self.look); q.items = []
        for n, it in enumerate(self.items): c = Item(it.key if isinstance(it.key, str) else n, it.box, it.cmd, it.solid, it.color, it.geo, it.pts, it.first, it.grp); c.rects = it.rects; c.jpeg = it.jpeg; q.items.append(c)
        return q

    # ---- primitives ----
    # Pages say where things go on 272 x 480. These turn it into places on the
    # screen, and everything after that (items, painter) knows only the screen.
    def add(self, box, cmd, solid=False, key=None, color=None, geo=None, pts=None):
        self.n += 1
        x0, y0, x1, y1 = box
        self.items.append(Item(key or self.n, (max(0, int(x0)), max(0, int(y0)), min(d.W - 1, math.ceil(x1)), min(d.H - 1, math.ceil(y1))), cmd, solid, color, geo, pts, self.first, self.grp))

    @staticmethod
    def spot(x, y, w, h):
        if not d.small: return x, y, w, h
        X, Y = d.px(x), d.py(y); return X, Y, max(1, d.px(x + w) - X), max(1, d.py(y + h) - Y)

    def fill(self, x, y, w, h, c, border=None, bw=1):
        x, y, w, h = self.spot(x, y, w, h)
        if d.small: bw = min(bw, 2)
        cmd = d.rect(border if border is not None else c, x, y, x + w - 1, y + h - 1)
        if border is not None: cmd += d.rect(c, x + bw, y + bw, x + w - 1 - bw, y + h - 1 - bw)
        self.add((x, y, x + w - 1, y + h - 1), cmd, True, color=c if border is None or border == c else None)
        if min(x, y) >= 0 and x + w <= d.W and y + h <= d.H and min(w, h) > 2 * bw and all(v == int(v) for v in (x, y, w, h)):
            self.items[-1].rects = [(border if border is not None else c, x, y, x + w - 1, y + h - 1)] + ([(c, x + bw, y + bw, x + w - 1 - bw, y + h - 1 - bw)] if border is not None else [])

    def frame(self, x, y, w, h, c, bw=1):
        x, y, w, h = self.spot(x, y, w, h)
        self.add((x, y, x + w - 1, y + h - 1), b''.join(d.rect(c, x + i, y + i, x + w - 1 - i, y + h - 1 - i, 0) for i in range(bw)), color=c, geo=('frame', x, y, w, h, bw))

    def text(self, x, y, s, font=2, c=WHITE, bg=None, align='left', w=0):
        cw, ch = d.FONTS[font]; s = str(s)
        if d.small:
            wide = w or font > 5 and cw * len(s); align = align if w else 'center' if wide else 'left'   # large digits stay in the middle of their old place
            font = d.SMALLER[font]; mid = d.py(y + ch / 2); cw, ch = d.FONTS[font]; y = max(0, min(d.H - ch, mid - ch // 2)); w = wide and d.px(x + wide) - d.px(x); x = d.px(x)
        if w: s = s[:max(0, int(w // cw))]
        if not s: s = ' '
        tw = len(s) * cw
        if align == 'right': x = x + w - tw
        elif align == 'center': x = x + (w - tw) // 2
        self.add((x, y, x + tw - 1, y + ch - 1), d.text(x, y, s, font, c, bg), bg is not None, color=c if bg is None or bg == c else None, geo=('text', x, y, s, font) if bg is None else None)

    def para(self, x, y, s, font=2, c=LINE, w=252, gap=0):
        cw, ch = d.FONTS[font]
        if d.small: cw, q = d.FONTS[d.SMALLER[font]]; cw, ch = d.lx(cw), max(ch, d.ly(q))
        for ln in wrap(s, int(w // cw)):
            self.text(x, y, ln, font, c); y += ch + gap
        return y

    def line(self, pts, c=WHITE, w=1, close=False):
        pts = list(pts)
        if close: pts.append(pts[0])
        if d.small: pts = [(x * d.KX, y * d.KY) for x, y in pts]; w = max(1, round(w * .75))
        lo, hi = -((w - 1) // 2), w // 2; cmd = b''; q = [(round(x), round(y)) for x, y in pts]
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            if ax == bx or ay == by: cmd += d.rect(c, min(ax, bx) + lo, min(ay, by) + lo, max(ax, bx) + hi, max(ay, by) + hi)
            else:   # side by side along the short way
                for i in range(lo, hi + 1): cmd += d.poly(c, [(ax, ay + i), (bx, by + i)] if abs(bx - ax) >= abs(by - ay) else [(ax + i, ay), (bx + i, by)])
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]; m = w // 2 + 1
        self.add((min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m), cmd, color=c, geo=('line', tuple((round(x), round(y)) for x, y in pts), w), pts=(pts, m))

    def dash(self, a, b, c=LINE, on=6, off=6):
        a, b = [(x * d.KX, y * d.KY) for x, y in (a, b)]
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1; u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L); k = 0; cmd = b''
        while k < L:
            e = min(L, k + on); cmd += d.poly(c, [(a[0] + u[0] * k, a[1] + u[1] * k), (a[0] + u[0] * e, a[1] + u[1] * e)]); k += on + off
        self.add((min(a[0], b[0]) - 1, min(a[1], b[1]) - 1, max(a[0], b[0]) + 1, max(a[1], b[1]) + 1), cmd, color=c, geo=('dash', a, b, on, off), pts=((a, b), 1))

    def arc(self, cx, cy, r, a0=0, a1=360, c=WHITE, w=1):
        """Degrees clockwise from the top."""
        n = max(3, int(abs(a1 - a0) / 360 * max(14, min(60, r * .9)))); k = d.KY / d.KX   # round also when the page is squeezed
        self.line([(cx + k * r * math.sin(math.radians(a0 + (a1 - a0) * i / n)), cy - r * math.cos(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)], c, w)

    def ring(self, cx, cy, r, f, c, w, base, bw):
        """A ring that is full for f of the way round, in 20 pieces, so only the piece where it ends is redrawn."""
        def piece(a0, a1, c, w):
            n = max(1, round((a1 - a0) / 6)); a0 -= 1.2 * (w > 3); at = lambda k, q: (cx + d.KY / d.KX * q * math.sin(math.radians(a0 + (a1 - a0) * k / n)), cy - q * math.cos(math.radians(a0 + (a1 - a0) * k / n))); pts = [at(k, r) for k in range(n + 1)]
            if w <= 3: self.line(pts, c, w); return
            o, q = r + w / 2, r - w / 2   # a slight overlap closes the joints
            self.shape([at(k, o) for k in range(n + 1)] + [at(k, q) for k in range(n, -1, -1)], c)
        end = 360 * max(0, min(1, f))
        for i in range(20):
            if (i + 1) * 18 > end: piece(i * 18, i * 18 + 18, base, bw)
        for i in range(20):
            if i * 18 < end: piece(i * 18, min(end, i * 18 + 18), c, w)

    def shape(self, pts, c, border=None, w=1):
        """Filled outline, painted as boxes of equal width."""
        page = pts
        if d.small: pts = [(x * d.KX, y * d.KY) for x, y in pts]
        ys = [p[1] for p in pts]; z = []; run = []; n = len(pts)
        for y in range(math.ceil(min(ys)), math.floor(max(ys)) + 1):
            xs = sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) for a, b in ((pts[i], pts[(i + 1) % n]) for i in range(n)) if (a[1] <= y < b[1]) or (b[1] <= y < a[1]))
            if len(xs) >= 2:
                e = (round(xs[0]), round(xs[-1])); z += [(e[0], y), (e[1], y)]
                if run and tuple(run[-1][:2]) == e and run[-1][3] == y - 1: run[-1][3] = y
                else: run.append([*e, y, y])
        if z:
            q = [p[0] for p in pts]; self.add((min(q), min(ys), max(q), max(ys)), b''.join(d.rect(c, a, y0, b, y1) for a, b, y0, y1 in run), color=c, geo=('shape', tuple((round(x), round(y)) for x, y in z)))
        if border is not None: self.line(page, border, w, True)

    def disc(self, cx, cy, r, c, border=None, w=1):
        self.shape([(cx + d.KY / d.KX * r * math.sin(i * math.pi / 14), cy - r * math.cos(i * math.pi / 14)) for i in range(28)], c, border, w)

    def picture(self, x, y, pic):
        """pic.tiles: [(column, row, width, height, jpeg)]. A picture is made in the size of the screen."""
        x, y = d.px(x), d.py(y)
        if pic:
            for i, j, w, h, t in pic.tiles:
                X, Y = x + i, y + j; jp = isinstance(t, bytes)
                self.add((X, Y, X + w - 1, Y + h - 1), t if jp else b''.join(d.rect(c, X + a, Y + b, X + e, Y + f) for c, a, b, e, f in t), True, 'pic%d.%d.%d.%d' % (x, y, i, j))
                if jp: self.items[-1].jpeg = (X, Y, t)

    # ---- drawing marks ----
    def dimv(self, x, y0, y1, c=LINE): self.line([(x, y0), (x, y1)], c); self.line([(x - 4, y0 + 8), (x, y0), (x + 4, y0 + 8)], c); self.line([(x - 4, y1 - 8), (x, y1), (x + 4, y1 - 8)], c)
    def dimh(self, x0, x1, y, c=LINE): self.line([(x0, y), (x1, y)], c); self.line([(x0 + 8, y - 4), (x0, y), (x0 + 8, y + 4)], c); self.line([(x1 - 8, y - 4), (x1, y), (x1 - 8, y + 4)], c)

    # ---- controls ----
    # How these look is up to the theme (theme.py)
    def title(self, s, sub='', quick=False): self.look.title(self, s, sub, quick)
    def amount(self, x, y, s, size, c=None): return self.look.amount(self, x, y, s, size, c)
    def slab(self, x, y, w, h, c, r=12, under=None): self.look.slab(self, x, y, w, h, c, r, under)
    def meter(self, x, y, w, f, c=None): self.look.meter(self, x, y, w, f, c)
    def slider(self, x, y, w, f, on=False, held=False): self.look.slider(self, x, y, w, f, on, held)
    def tower(self, x, foot, shape, grown=1.0, c=None): self.look.tower(self, x, foot, shape, grown, c)
    def hint(self, turn, press, hold=''): self.look.hint(self, turn, press, hold)
    def big(self, x, y, s, unit='', night=False): return self.look.big(self, x, y, s, unit, night)
    def num(self, x, y, s, unit='', c=YELLOW): return self.look.num(self, x, y, s, unit, c)
    def bar(self, x, y, w, p, c=YELLOW): return self.look.bar(self, x, y, w, p, c)
    def ruler(self, y, lo, hi, was, now): return self.look.ruler(self, y, lo, hi, was, now)
    def balloon(self, x, y, n, on=False): return self.look.balloon(self, x, y, n, on)
    def rows(self, items, top=246, h=38, font=2, vfont=1, box=True): return self.look.rows(self, items, top, h, font, vfont, box)
    def acts(self, items, base=YELLOW): return self.look.acts(self, items, base)
    def top_back(self, act): return self.look.top_back(self, act)
    def cell(self, x, y, w, h, label, value, font=4, c=WHITE, bg=NAVY): return self.look.cell(self, x, y, w, h, label, value, font, c, bg)
    def grid2(self, items, top, h): return self.look.grid2(self, items, top, h)
    def head(self, a, b=''): return self.look.head(self, a, b)

    def target(self, tid, press=None, edit=None):
        self.targets.append((tid, press, edit))
        if self.sel is None: self.sel = tid
        return self.sel == tid



class Edit:
    """A value changed with the knob: press, turn, press."""
    def __init__(self, get, set, step, lo, hi, live=False, undo=True):
        self.get, self.set, self.step, self.lo, self.hi, self.live, self.undo = get, set, step, lo, hi, live, undo


class Painter:
    """Knows what is on the screen, and works out the smallest update."""
    def __init__(self):
        self.shown = None; self.kind = None; self.look = ORIGINAL; self.paper = None; self.seq = 0; self.header = None

    def reset(self): self.shown = None; self.header = None

    def _match(self, items):
        """Give each item the key of the same thing on the screen, also when something was added or removed before it."""
        old = list(self.shown.values()); sig = lambda it: it.key if isinstance(it.key, str) else (it.want, it.box); a, b = [sig(o) for o in old], [sig(it) for it in items]; n = 0; keys = [None] * len(items)
        while n < len(a) and n < len(b) and a[n] == b[n]: keys[n] = old[n].key; n += 1
        e = 0
        while e < len(a) - n and e < len(b) - n and a[-1 - e] == b[-1 - e]: keys[-1 - e] = old[-1 - e].key; e += 1
        A, B = a[n:len(a) - e], b[n:len(b) - e]
        if len(A) == len(B) and sum(x != y for x, y in zip(A, B)) <= 6: pairs = [('replace', 0, len(A), 0, len(B))]
        else: pairs = difflib.SequenceMatcher(None, A, B, False).get_opcodes()
        for tag, i0, i1, j0, j1 in pairs:
            for i, j in zip(range(i0, i1), range(j0, j1)): keys[n + j] = old[n + i].key
        for it, k in zip(items, keys):
            if isinstance(it.key, str): continue
            if k is None or isinstance(k, str): self.seq += 1; k = self.seq
            it.key = k

    def _patch(self, box, items):
        """Clean one spot: the paper, then the plain areas that lie there. Nothing else of those is repainted."""
        under = [it for it in items if it.rects and hits(it.box, box)]; out = b''
        for i in range(len(under) - 1, -1, -1):
            c, x0, y0, x1, y1 = under[i].rects[-1]
            if x0 <= box[0] and y0 <= box[1] and x1 >= box[2] and y1 >= box[3]: under = under[i:]; break
        else: out = self.look.clean(box, self.paper)
        for it in under:
            for c, x0, y0, x1, y1 in it.rects:
                x0, y0, x1, y1 = max(x0, box[0]), max(y0, box[1]), min(x1, box[2]), min(y1, box[3])
                if x0 <= x1 and y0 <= y1: out += d.rect(c, x0, y0, x1, y1)
        return out

    def update(self, page, kind, budget):
        """Bytes to send now (about budget), and whether more is waiting."""
        paper = page.look.paper(page.night); out = b''
        if self.shown is None or kind != self.kind or paper != self.paper or page.look is not self.look:
            self.look, self.paper, self.kind, self.shown = page.look, paper, kind, {}; out = page.look.blank(paper)
        self._match(page.items); old = self.shown; keys = {it.key for it in page.items}; damage = []; gone = []; new = {}
        # glass is what this item last left on the screen: (look, box), or None
        for k, o in old.items():
            if k not in keys and o.glass: (gone if isinstance(k, str) and k.startswith('pic') else damage).append(o.glass[1])
        # A picture that went away is wiped in one go, not tile by tile
        if len(gone) > 3: gone = [(min(b[0] for b in gone), min(b[1] for b in gone), max(b[2] for b in gone), max(b[3] for b in gone))]
        damage += gone
        for it in page.items:
            o = old.get(it.key); new[it.key] = it
            if o is None: continue
            it.glass = o.glass
            if it.glass and it.glass[0] != it.look: damage.append(it.glass[1]); it.glass = None
        same = lambda it: it.key in old and old[it.key].cmd == it.cmd and it.glass is not None
        plain = [it for it in page.items if it.rects and same(it)]
        for dm in damage: out += self._patch(dm, plain)
        spots = [Item(None, dm, None, True) for dm in damage]; touched = []; todo = []
        for it in page.items:
            if not same(it) or any(over(t, it) for t in touched) or not it.rects and any(over(t, it) for t in spots):
                todo.append(it); touched.append(it)
        self.shown = new
        # Controls first, the selected one before the others, each with whatever lies under it
        order, seen = [], set()
        def put(i):
            if i in seen: return
            seen.add(i); it = todo[i]
            for j in range(i):
                if j not in seen and hits(todo[j].box, it.box): put(j)
            order.append(it)
        waited = {k for k, o in old.items() if o.cmd is None}
        # Large pictures, and whatever is written across them, come last: numbers must not wait for them
        pics = [it for it in todo if isinstance(it.key, str) and it.key.startswith('pic')]; late = {id(it) for it in todo if not it.first and any(it is q or hits(it.box, q.box) for q in pics)} if pics else ()
        for want in (2, 1, 0, -1):
            for turn in (True, False):   # what already waited goes before what just changed again
                for i, it in enumerate(todo):
                    if (-1 if id(it) in late else it.first) == want and (it.key in waited) == turn: put(i)
        prev = None
        for i, it in enumerate(order):
            if out and (len(out) >= budget and not (it.grp and it.grp == prev) or i and budget < 10 ** 6 and order[i - 1].first and not it.first):   # show controls at once
                # The rest waits. cmd None: must still be drawn, whatever it looks like then
                for w in order[i:]:
                    s = Item(w.key, w.box, None, w.solid); s.glass = w.glass; s.want = w.cmd; self.shown[w.key] = s
                return out, True
            if it.jpeg: b, self.header = d.picture_again(*it.jpeg, self.header); out += b
            else: out += it.cmd
            it.glass = (it.look, it.box); prev = it.grp
        return out, False
