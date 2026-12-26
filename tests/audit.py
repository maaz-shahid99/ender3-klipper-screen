"""Which pages redraw more than they should? Runs the tour and logs every update that stays on the same page."""
import collections, os, runpy, sys
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [R, os.path.join(R, 'tests')]
from blueprint import page as G
real = G.Painter.update; log = collections.defaultdict(list); full = {}; cur = {}


def update(self, page, kind, budget):
    if budget >= 10 ** 6:
        out = real(self, page, kind, budget); full[kind] = max(full.get(kind, 0), len(out[0])); return out
    fresh = self.shown is None or kind != self.kind; before = {} if fresh else {k: (o.want, o.box) for k, o in self.shown.items()}
    if fresh: cur[id(self)] = None
    elif cur.get(id(self), 0) is not None and id(self) not in cur: cur[id(self)] = [0, [], kind]
    out, more = real(self, page, kind, budget); c = cur.get(id(self))
    if c is not None:
        now = {k: (o.want, o.box) for k, o in self.shown.items()}; c[0] += len(out); c[1] += [v[1] for k, v in now.items() if before.get(k) != v] + [v[1] for k, v in before.items() if k not in now]
    if not more:
        if c and c[0]: log[kind].append((c[0], c[1]))
        cur.pop(id(self), None)
    return out, more


G.Painter.update = update
try: runpy.run_path(os.path.join(R, 'tests', 'tour.py'), run_name='__main__')
finally:
    rows = []
    for k, v in log.items():
        b = sorted(x[0] for x in v); w = max(v, key=lambda x: x[0]); rows.append((b[-1], k, len(b), b[len(b) // 2], full.get(k, 0), w[1]))
    print('%-28s %5s %7s %7s %7s  worst change' % ('page', 'n', 'median', 'worst', 'full'))
    for r in sorted(rows, reverse=True): print('%-28s %5d %7d %7d %7d  %d parts %s' % (r[1][:28], r[2], r[3], r[0], r[4], len(r[5]), r[5][:4]))
