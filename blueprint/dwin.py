"""Commands for the knob screens of the Ender 3 V2 and its relatives.

Everything is drawn with what a TJC4827X243 can do, the pickiest of the 272 x 480
screens. use() chooses the screen, and wire() puts the commands into its words:
  tjc    Ender 3 V2, V2 Neo, S1 ... with a TJC label    as it is
  dwin   the same printers with a DWIN label            other brightness, text one pixel to the right
  dacai  the same printers, Ender 3 Max Neo             no slanted lines, other brightness and pictures
  v3se   Ender 3 V3 SE, 240 x 320 (TJC3224T132)         other command codes, smaller pages

A TJC screen copies the DWIN T5UIC1 command set, but not all of it. What it can
do was taken from Marlin, which drives real TJC screens (TJC_DISPLAY):
  - built-in letters only from 8x16 to 16x32 (fonts 1 to 5)
  - lines with two points; rectangles are the fastest thing it draws
  - brightness from 6 to 40
  - small JPEG pictures only on some units, so they are off until tested
  - no way to load our own letters or icons from the Pi
Nothing here can write to the screen's permanent memory.

Every command is AA, a code, data, then CC 33 C3 3C. Numbers are big-endian
and colours are RGB565.
"""
import functools, os
import struct

SCREENS = ('tjc', 'dwin', 'dacai', 'v3se')
screen = 'tjc'
W, H = 272, 480      # of the screen itself
KX = KY = 1          # pages are laid out on 272 x 480; a smaller screen gets them scaled
small = False
TAIL = b'\xcc\x33\xc3\x3c'
# Built-in font number -> cell size
FONTS = {0: (6, 12), 1: (8, 16), 2: (10, 20), 3: (12, 24), 4: (14, 28), 5: (16, 32), 6: (20, 40), 7: (24, 48), 8: (28, 56), 9: (32, 64)}
# Symbols the custom font keeps in unused slots (same places as klipper-dwin-ui)
GLYPHS = {'°': 1, '←': 2, '→': 3, '↑': 4, '↓': 5, '…': 6, '•': 7, '±': 0x0e, '×': 0x0f, '▲': 0x10, '▼': 0x11, '►': 0x12, '◄': 0x13, '✓': 0x14, 'µ': 0x15}
PLAIN = {'°': 'C', '←': '<', '→': '>', '↑': '^', '↓': 'v', '…': '.', '•': '*', '±': '~', '×': 'x', '▲': '^', '▼': 'v', '►': '>', '◄': '<', '✓': '*', 'µ': 'u', '’': "'", '–': '-'}
# Letters of a small screen that take the place of the larger ones, with room for the closer lines
SMALLER = {0: 0, 1: 0, 2: 1, 3: 1, 4: 1, 5: 3, 6: 3, 7: 5, 8: 5, 9: 6}
pictures = False     # True: send JPEG pictures (System > Screen > Pictures tests this)
SMALLEST, LARGEST = 1, 5     # fonts built into a TJC screen; larger text is drawn with boxes


def use(name):
    """Choose the screen. Before anything is drawn."""
    global screen, W, H, KX, KY, small, SMALLEST
    if name not in SCREENS: raise ValueError('unknown screen %r' % name)
    screen = name; small = name == 'v3se'; W, H = (240, 320) if small else (272, 480); SMALLEST = 0 if small else 1
    KX, KY = (W / 272, H / 480) if small else (1, 1)


def px(x): return round(x * KX) if small else x      # a place on the page -> on the screen
def py(y): return round(y * KY) if small else y
def lx(w): return w / KX if small else w             # and back
def ly(h): return h / KY if small else h
def has_pictures(): return screen != 'v3se'          # JPEG over the cable is not known to work there


def rgb(h):
    """'#0B2C63' -> RGB565"""
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3


def unrgb(c):
    r, g, b = c >> 11, c >> 5 & 63, c & 31
    return r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2


def frame(code, data=b''): return b'\xaa' + bytes((code,)) + data + TAIL


def _x(v): return max(0, min(W - 1, int(round(v))))
def _y(v): return max(0, min(H - 1, int(round(v))))


HELLO = frame(0x00)
UPDATE = frame(0x3D)
ANSWER = b'\xaa\x00OK'   # what the screen says to HELLO, once it has drawn everything before it


def answered(heard):
    """Now and then one byte of the answer arrives damaged. The screen says nothing else, so six of the eight are enough."""
    a = ANSWER + TAIL
    return ANSWER in heard or any(sum(x == y for x, y in zip(heard[i:i + 8], a)) >= 6 for i in range(len(heard) - 7))


def pieces(data, size=1500):
    """Cut between commands, into pieces of about this many bytes."""
    out, i = [], 0
    while len(data) - i > size:
        j = data.rfind(TAIL + b'\xaa', i, i + size)
        if j < 0: j = data.find(TAIL + b'\xaa', i)
        if j < 0: break
        out.append(data[i:j + 4]); i = j + 4
    return out + [data[i:]]


def upright(): return frame(0x34, b'\x5a\xa5\x01')
def backlight(level):
    """level 0 to 255. A TJC screen takes 6 to 40, and 0 for off."""
    v = max(0, min(255, int(level))); return frame(0x30, bytes((0 if v == 0 else 6 + round(v * 34 / 255),)))
def clear(c): return frame(0x01, struct.pack('>H', c))
def rect(c, x0, y0, x1, y1, mode=1): return frame(0x05, struct.pack('>BHHHHH', mode, c, _x(x0), _y(y0), _x(x1), _y(y1)))


def poly(c, pts):
    """Straight pieces become boxes, the rest are lines between two points."""
    p = [(_x(x), _y(y)) for x, y in pts]; out = b''
    q = [p[0]] + [b for a, b in zip(p, p[1:]) if a != b]
    if len(q) == 1: return rect(c, *q[0], *q[0])
    for (ax, ay), (bx, by) in zip(q, q[1:]):
        if ax == bx or ay == by: out += rect(c, min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        else: out += frame(0x03, struct.pack('>HHHHH', c, ax, ay, bx, by))
    return out


def encode(s):
    return bytes(ord(ch) if 32 <= ord(ch) < 127 else 63 for ch in (PLAIN.get(c, c) for c in s))


def boxes(rows):
    """Cover the marked cells of a grid with as few boxes as is quick to find: (x0, y0, x1, y1)."""
    m = [list(r) for r in rows]; out = []
    for r in range(len(m)):
        c = 0
        while c < len(m[r]):
            if not m[r][c]: c += 1; continue
            e = c
            while e + 1 < len(m[r]) and m[r][e + 1]: e += 1
            b = r
            while b + 1 < len(m) and all(m[b + 1][c:e + 1]): b += 1
            for q in range(r, b + 1): m[q][c:e + 1] = [0] * (e + 1 - c)
            out.append((c, r, e, b)); c = e + 1
    return out


@functools.lru_cache(None)
def _glyphs():
    return open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts', 'glyphs.bin'), 'rb').read()


@functools.lru_cache(None)
def big_glyph(font, ch):
    """A large letter as boxes, on a grid of 2 pixels."""
    w, h = FONTS[font]; st = (w + 7) // 8; n = GLYPHS.get(ch, ord(ch) if ord(ch) < 127 else 63)
    off = sum(((a + 7) // 8) * b * 128 for f, (a, b) in FONTS.items() if f < font) + n * st * h; g = _glyphs()[off:off + st * h]
    dot = lambda x, y: g[y * st + x // 8] >> (7 - x % 8) & 1
    rows = [[dot(x, y) + dot(x + 1, y) + dot(x, y + 1) + dot(x + 1, y + 1) >= 2 for x in range(0, w, 2)] for y in range(0, h, 2)]
    return [(a * 2, b * 2, c * 2 + 1, e * 2 + 1) for a, b, c, e in boxes(rows)]


def text(x, y, s, font, fg, bg=None):
    """bg=None leaves the background; otherwise every cell is painted."""
    cw, ch = FONTS[font]; x, y = int(x), int(y); room = max(0, (W - x) // cw)
    if font < SMALLEST: raise ValueError('a TJC screen has no letters this small')
    if font <= LARGEST: return frame(0x11, struct.pack('>BHHHH', (0x40 if bg is not None else 0) | font, fg, bg or 0, _x(x), _y(y)) + encode(s)[:room])
    s = s[:room]; out = rect(bg, x, y, x + cw * len(s) - 1, y + ch - 1) if bg is not None and s else b''
    for i, c in enumerate(s):
        for a, b, e, f in big_glyph(font, c): out += rect(fg, x + i * cw + a, y + b, x + i * cw + e, y + f)
    return out


# ---- the words of each screen ----
def stairs(x0, y0, x1, y1):
    """A slanted line as level and upright pieces, for a screen that has no other lines."""
    dx, dy = abs(x1 - x0), abs(y1 - y0); steep = dy > dx; n = max(dx, dy); run = []
    for i in range(n + 1):
        a = (y0 if steep else x0) + (i if (y1 > y0 if steep else x1 > x0) else -i); o = (2 * i * min(dx, dy) + n) // (2 * n) if n else 0; b = (x0 if steep else y0) + (o if (x1 > x0 if steep else y1 > y0) else -o)
        if run and run[-1][2] == b: run[-1][1] = a
        else: run.append([a, a, b])
    return [(b, min(a, e), b, max(a, e)) if steep else (min(a, e), b, max(a, e), b) for a, e, b in run]


V3_FONT = {0: 1, 1: 2, 3: 3, 5: 4, 6: 5, 7: 6, 8: 7, 9: 8}


def _v3se(c, p, st):
    """The Ender 3 V3 SE takes colours apart from shapes, and shows everything at once."""
    def ink(fg, bg=None):
        bg = st['bg'] if bg is None else bg
        if (st['fg'], st['bg']) == (fg, bg): return b''
        st.update(fg=fg, bg=bg); return frame(0x40, struct.pack('>HH', fg, bg))
    if c == 0x00: return frame(0x00)
    if c == 0x01: k, = struct.unpack('>H', p); return ink(st['fg'] or 0, k) + frame(0x52)
    if c == 0x03: k, = struct.unpack('>H', p[:2]); return ink(k) + frame(0x51, p[2:])
    if c == 0x05: m, k = struct.unpack('>BH', p[:3]); return ink(k) + frame(0x5B if m else 0x59, p[3:])
    if c == 0x11:
        m, fg, bg, x, y = struct.unpack('>BHHHH', p[:9]); return frame(0x98, struct.pack('>HHBBBHH', x, y, 0, 0x02 | m & 0x40, V3_FONT[m & 15], fg, bg) + p[9:])
    if c == 0x30: return frame(0x5F, bytes((round((p[0] - 6) * 60 / 34) + 4 if p[0] else 0,)))
    return b''   # upright, update and pictures: not needed or not there


def wire(data):
    """The commands in the words of this screen."""
    if screen == 'tjc' or not data: return data
    out = bytearray(); i = 0; st = {'fg': None, 'bg': 0}
    while i < len(data):
        j = data.find(TAIL, i + 2)
        if data[i] != 0xAA or j < 0: raise ValueError('not a command at %d' % i)
        c, p = data[i + 1], data[i + 2:j]; f = data[i:j + 4]; i = j + 4
        if screen == 'v3se': f = _v3se(c, p, st)
        elif c == 0x30: f = frame(0x30, bytes((0 if not p[0] else max(8, round((p[0] - 6) * 255 / 34)) if screen == 'dwin' else 4 + round((p[0] - 6) * 59 / 34),)))
        elif screen == 'dwin' and c == 0x11: x, = struct.unpack('>H', p[5:7]); f = frame(c, p[:5] + struct.pack('>H', max(0, x - 1)) + p[7:])
        elif screen == 'dacai' and c == 0x03:
            k, *q = struct.unpack('>HHHHH', p); f = b''.join(frame(0x05, struct.pack('>BHHHHH', 1, k, *v)) for v in stairs(*q))
        elif screen == 'dacai' and c == 0x24: x, y, _, a = struct.unpack('>HHBH', p); f = frame(0x70, struct.pack('>HHH', x, y, a))
        out += f
    return bytes(out)


def picture(x, y, jpeg, addr=0):
    """Store a small JPEG in the screen's memory and show it."""
    if len(jpeg) > 32768 - addr:
        raise ValueError('picture too large')
    if TAIL in jpeg:
        raise ValueError('picture contains the end marker')
    out = b''.join(frame(0x31, struct.pack('>BH', 0x5A, addr + i) + jpeg[i:i + 128]) for i in range(0, len(jpeg), 128))
    return out + frame(0x24, struct.pack('>HHBH', _x(x), _y(y), 0x80, addr))


def split_jpeg(j):
    """(header, place of the size in it, the rest). Pictures made alike share their header."""
    i, at = 2, None
    while j[i] == 0xFF:
        m = j[i + 1]; n = j[i + 2] << 8 | j[i + 3]
        if m == 0xC0: at = i + 5
        i += 2 + n
        if m == 0xDA: return j[:i], at, j[i:]
    raise ValueError('not a baseline JPEG')


def store(addr, data): return b''.join(frame(0x31, struct.pack('>BH', 0x5A, addr + i) + data[i:i + 128]) for i in range(0, len(data), 128))


def picture_again(x, y, jpeg, have):
    """Like picture(), when the screen's memory still holds the header 'have'. Returns (bytes, header now there)."""
    h, at, rest = split_jpeg(jpeg)
    if have is None or len(have) != len(h) or have[:at] != h[:at] or have[at + 4:] != h[at + 4:]: out = store(0, h)
    else: out = store(at, h[at:at + 4]) if have != h else b''
    return out + store(len(h), rest) + frame(0x24, struct.pack('>HHBH', _x(x), _y(y), 0x80, 0)), h


def jpeg_bytes(img, quality=88):
    """Baseline 4:2:0, the kind the screen decodes, without the end marker inside."""
    import io
    for q in range(quality, 40, -7):
        b = io.BytesIO(); img.save(b, 'JPEG', quality=q, subsampling=2, optimize=False)
        if TAIL not in b.getvalue() and len(b.getvalue()) < 32000:
            return b.getvalue()
    raise ValueError('cannot encode picture')


# ---- pictures without JPEG: a few flat colours, painted as boxes ----
SHADES = ['#0B2C63', '#1A427F', '#123F86', '#1A4F9E', '#2A62BC', '#5F8FD6', '#9CC2F7', '#CFE3FF', '#EAF3FF', '#FFD84D']


def flatten(img):
    """Reduce a picture to SHADES. The paper keeps its thin grid, everything else gets blocks of 2 x 2 pixels."""
    from PIL import Image, ImageChops
    def pal(cols):
        p = Image.new('P', (1, 1)); v = [int(h[i:i + 2], 16) for h in cols for i in (1, 3, 5)]; p.putpalette(v + v[-3:] * (256 - len(cols))); return p
    w, h = img.size; same = lambda hx: functools.reduce(ImageChops.darker, [c.point(lambda v, t=int(hx[i:i + 2], 16): 255 if v == t else 0) for c, i in zip(img.split(), (1, 3, 5))])
    grid = same(SHADES[1]); paper = ImageChops.lighter(same(SHADES[0]), grid); half = ((w + 1) // 2, (h + 1) // 2)
    full = Image.new('RGB', (half[0] * 2, half[1] * 2)); full.paste(img, (0, 0)); mask = Image.new('L', full.size, 255); mask.paste(paper, (0, 0))
    q = full.resize(half, Image.BOX).quantize(palette=pal(SHADES), dither=0).point(lambda v: min(v, len(SHADES) - 1)); out = Image.frombytes('L', half, q.tobytes()).resize(full.size, Image.NEAREST).crop((0, 0, w, h))
    plain = mask.resize(half, Image.BOX).point(lambda v: 255 if v > 250 else 0).resize(full.size, Image.NEAREST).crop((0, 0, w, h))
    out.paste(grid.point(lambda v: 1 if v else 0), (0, 0), plain); return out


def flat_boxes(tile):
    """A flattened tile as [(colour, x0, y0, x1, y1)]: its commonest colour first, the rest on top."""
    w, h = tile.size; b = tile.tobytes(); n = sorted(set(b), key=lambda v: -b.count(v)); out = [(rgb(SHADES[n[0]]), 0, 0, w - 1, h - 1)]
    for v in n[1:]: out += [(rgb(SHADES[v]), *q) for q in boxes([[c == v for c in b[y * w:y * w + w]] for y in range(h)])]
    return out


use(os.environ.get('BLUEPRINT_SCREEN', 'tjc'))   # for tests and the preview; blueprint.conf decides otherwise
