"""The growing part: a thin wrapper around native/partview.c."""
import ctypes as C, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'native', 'partview.c')
_lib = None


def _load():
    """Load the engine, building it the first time (or after an update)."""
    global _lib
    if _lib:
        return _lib
    so = os.path.join(HERE, '..', 'native', 'libpartview-%s.so' % (os.uname().machine,))
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(SRC):
        tmp = so + '.%d' % os.getpid()
        subprocess.run(['cc', '-O2', '-shared', '-fPIC', '-o', tmp, SRC, '-lm'], check=True, capture_output=True)
        os.replace(tmp, so)
    L = C.CDLL(so)
    P, F, I, B = C.c_void_p, C.POINTER(C.c_float), C.c_int, C.POINTER(C.c_uint8)
    for name, res, args in [('part_load', P, [C.c_char_p]), ('part_free', None, [P]), ('part_info', None, [P, F]),
                            ('part_seg_at', I, [P, C.c_uint32]), ('part_layer_of', I, [P, I]), ('part_layer_z', C.c_float, [P, I]),
                            ('part_layer_end', I, [P, I]), ('part_paint', I, [P, I]), ('part_view', I, [P, C.c_float, C.c_float, I, I, I, F]),
                            ('part_marks', None, [P, I, I]), ('part_dirty', I, [P, C.POINTER(I)]), ('part_rows', I, [P, I, I, I, I, I, B]),
                            ('part_front', I, [P, I, I, B]),
                            ('part_flat', I, [P, I, I, I, I, I, I, B, F])]:
        f = getattr(L, name); f.restype = res; f.argtypes = args
    _lib = L
    return L


class Part:
    def __init__(self, path):
        self.L = _load()
        self.p = self.L.part_load(os.fsencode(path))
        if not self.p:
            raise ValueError('no printable lines in %s' % path)
        o = (C.c_float * 7)(); self.L.part_info(self.p, o)
        self.x0, self.y0, self.x1, self.y1, self.height = o[:5]
        self.layers, self.segments = int(o[5]), int(o[6])
        self.w = self.h = 0

    def close(self):
        if self.p:
            self.L.part_free(self.p); self.p = None

    __del__ = close

    def seg_at(self, pos): return self.L.part_seg_at(self.p, max(0, int(pos)))
    def layer_of(self, seg): return self.L.part_layer_of(self.p, seg)
    def layer_z(self, layer): return round(self.L.part_layer_z(self.p, layer), 2)
    def layer_end(self, layer): return self.L.part_layer_end(self.p, layer)

    @property
    def shape(self):
        """'flat' has too few layers to see growth, 'tall' fits beside the numbers, 'wide' is the rest."""
        side = max(self.x1 - self.x0, self.y1 - self.y0, 1)
        if self.layers <= 10 or self.height < .03 * side:
            return 'flat'
        return 'tall' if self.height > 1.25 * side else 'wide'

    def view(self, az, el, w, h, ss=3):
        o = (C.c_float * 7)()
        if self.L.part_view(self.p, az, el, w, h, ss, o):
            raise MemoryError
        self.w, self.h, self.up, self.scale, self.detail, self.foot, self.tip = int(o[0]), int(o[1]), o[2], o[3], o[4], o[5], o[6]
        self.az, self.el = az, el

    def best_view(self, w, h, ss=3):
        """Look from the corner that shows the most of the part's shape."""
        side = max(self.x1 - self.x0, self.y1 - self.y0, 1); r = self.height / side
        el = 24 if r > 1.25 else 30 if r > .35 else 42
        best = (-1, -30)
        for az in (-30, 60, 150, 240):
            self.view(az, el, w // 2, h // 2, 1)
            fill = self.detail / max(1, self.w * self.h)
            if fill > best[0] * (1.08 if best[0] > 0 else 1):
                best = (fill, az)
        self.view(best[1], el, w, h, ss)

    def marks(self, top, foot): self.L.part_marks(self.p, top, foot)
    def paint(self, seg): return bool(self.L.part_paint(self.p, seg))

    def dirty(self):
        o = (C.c_int * 2)()
        return (o[0], o[1]) if self.L.part_dirty(self.p, o) else None

    def rows(self, r0, r1, hot=True, gx=0, gy=0):
        buf = (C.c_uint8 * (self.w * (r1 - r0 + 1) * 3))()
        if self.L.part_rows(self.p, r0, r1, int(hot), gx, gy, buf):
            raise MemoryError
        return bytes(buf)

    def front(self, most=240):
        """The part seen straight from the front, as a picture of 0 and 255."""
        from PIL import Image
        w, h = max(self.x1 - self.x0, .1), max(self.height, .1); k = most / max(w, h); w, h = max(1, round(w * k)), max(1, round(h * k)); buf = (C.c_uint8 * (w * h))()
        self.L.part_front(self.p, w, h, buf); return Image.frombytes('L', (w, h), bytes(buf)).point(lambda v: 255 if v else 0)

    def flat(self, layer, seg, w, h, gx=0, gy=0):
        buf = (C.c_uint8 * (w * h * 3))(); o = (C.c_float * 2)()
        if self.L.part_flat(self.p, layer, seg, w, h, gx, gy, buf, o):
            raise MemoryError
        return bytes(buf), (o[0], o[1])
