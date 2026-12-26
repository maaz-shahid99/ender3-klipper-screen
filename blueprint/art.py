"""Line drawings shared by the screens."""
import math
from .page import *


def hot(p, x, y, c=WHITE, k=1.0, w=1):
    P = lambda *q: [(x + a * k, y + b * k) for a, b in q]
    p.fill(int(x - 15 * k), int(y - 46 * k), int(30 * k) + 1, int(34 * k) + 1, NAVY, c, w)
    for i in (-38, -31, -24): p.line(P((-9, i), (9, i)), c, w)
    p.shape(P((-8, -12), (-8, -7), (-2, 0), (2, 0), (8, -7), (8, -12)), NAVY); p.line(P((-8, -12), (-8, -7), (-2, 0), (2, 0), (8, -7), (8, -12)), c, w)


def spool(p, x, y, r, c=WHITE, w=1): p.arc(x, y, r, c=c, w=w); p.arc(x, y, r * .62, c=c, w=w); p.arc(x, y, r * .25, c=c, w=w)


def printer(p, thread=None):
    c = WHITE
    p.fill(62, 60, 13, 147, NAVY, c); p.fill(198, 60, 13, 147, NAVY, c); p.fill(56, 50, 161, 13, NAVY, c); p.fill(48, 206, 177, 25, NAVY, c); p.fill(66, 122, 141, 13, NAVY, c); p.fill(186, 211, 29, 15, NAVY, c)
    y = YELLOW if thread else c; w = 2 if thread else 1
    p.line([(119, 29), (126, 34), (131, 48), (134, 70), (136, 95), (137, 111)], y, w); p.arc(100, 29, 19, c=y, w=w); p.arc(100, 29, 6, c=y, w=w)
    p.fill(122, 112, 31, 35, NAVY, c); p.shape([(130, 146), (130, 152), (137, 160), (144, 152), (144, 146)], NAVY, c); p.fill(84, 182, 105, 8, NAVY, c); p.line([(94, 190), (94, 206)]); p.line([(178, 190), (178, 206)]); p.fill(122, 168, 31, 14, NAVY, c)


def bed(p, x, y, w): p.fill(x, y, w, 11, BLUE, WHITE)
def warmth(p, y, xs=(70, 136, 202)):
    for x in xs: p.line([(x, y), (x - 4, y - 5), (x - 3, y - 9), (x + 2, y - 13), (x + 3, y - 17), (x, y - 22)], YELLOW, 2)


def pi(p, chip=False, port=False):
    p.fill(46, 40, 181, 123, BLUE, WHITE)
    for x in (58, 214):
        for y in (52, 150): p.arc(x, y, 4)
    p.fill(72, 48, 105, 13, BLUE, WHITE)
    for i in range(12): p.line([(78 + i * 8, 51), (78 + i * 8, 57)])
    p.fill(98, 82, 37, 37, YELLOW if chip else BLUE, YELLOW if chip else WHITE); p.fill(154, 86, 23, 27, BLUE, WHITE); p.fill(204, 70, 31, 27, NAVY, WHITE); p.fill(204, 106, 31, 27, NAVY, WHITE); p.fill(112, 150, 35, 19, NAVY, WHITE)
    if port: p.fill(64, 152, 23, 17, NAVY, YELLOW, 2); p.line([(75, 169), (75, port)], YELLOW, 2)


def warn(p, x, y, k, c):
    p.line([(x, y - 30 * k), (x + 34 * k, y + 28 * k), (x - 34 * k, y + 28 * k)], c, 2, True); p.line([(x, y - 10 * k), (x, y + 10 * k)], c, 3); p.line([(x, y + 18 * k), (x, y + 19 * k)], c, 3)


def path(p, frac):
    """Spool, extruder, tube, nozzle; frac of the way is filled with plastic."""
    spool(p, 60, 58, 34); p.fill(112, 44, 35, 31, NAVY, WHITE); p.arc(123, 59, 7); p.arc(137, 59, 5); hot(p, 206, 206, WHITE, 1.3)
    p.line([(147, 54), (180, 60), (198, 82), (207, 112), (210, 144)], LINE); p.line([(147, 64), (174, 69), (190, 90), (198, 116), (201, 144)], LINE)
    w = [(60, 24), (78, 28), (92, 44), (104, 56), (112, 59), (147, 59), (172, 63), (188, 78), (199, 104), (205, 144), (205, 196)]
    L = [0]
    for a, b in zip(w, w[1:]): L.append(L[-1] + math.dist(a, b))
    e = L[-1] * max(0, min(1, frac)); q = [w[0]]
    for i in range(1, len(w)):
        if L[i] <= e: q.append(w[i])
        else:
            k = (e - L[i - 1]) / (L[i] - L[i - 1]); q.append((w[i - 1][0] + (w[i][0] - w[i - 1][0]) * k, w[i - 1][1] + (w[i][1] - w[i - 1][1]) * k)); break
    if len(q) > 1: p.line(q, YELLOW, 3)


def knob(p, x, y, r, on=False):
    c = YELLOW if on else WHITE; p.disc(x, y, r, NAVY, c, 2 if on else 1)
    for i in range(12): a = i * math.pi / 6; p.line([(x + (r - 4) * math.cos(a), y + (r - 4) * math.sin(a)), (x + r * math.cos(a), y + r * math.sin(a))], c)


def cube(p, x0, y0, x1, y1):
    cx = (x0 + x1) / 2; h = (y1 - y0) * .25
    q = [(cx, y0), (x1, y0 + h), (x1, y1 - h), (cx, y1), (x0, y1 - h), (x0, y0 + h)]
    for a, b in zip(q, q[1:] + q[:1]): p.dash(a, b)
    m = (cx, y0 + 2 * h)
    for a in (q[5], q[1], q[3]): p.dash(m, a)
