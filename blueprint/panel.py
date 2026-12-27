"""A virtual screen: reads the exact bytes sent to the real one and draws them.
It behaves like the screen chosen with dwin.use(). Anything that one can't do is an error."""
import io, os, struct
from PIL import Image, ImageDraw
from . import dwin as d

GLYPHS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts', 'glyphs.bin')


class Panel:
    def __init__(self):
        self.img = Image.new('RGB', (d.W, d.H)); self.draw = ImageDraw.Draw(self.img)
        self.shown = self.img.copy(); self.buf = b''; self.sram = bytearray(32768); self.light = 255
        self.bytes = 0; self.commands = 0; self.errors = []; self.hello = 0
        self.font = open(GLYPHS, 'rb').read(); self.cache = {}; self.pictures = 0; self.fg = self.bg = 0

    def show(self, data):
        """Commands as the pages make them, on their way through wire() like in real life."""
        self.feed(d.wire(data))

    def feed(self, data):
        self.bytes += len(data); self.buf += data
        while True:
            i = self.buf.find(b'\xaa')
            if i < 0:
                self.buf = b''; return
            j = self.buf.find(d.TAIL, i + 1)
            if j < 0:
                self.buf = self.buf[i:]; return
            if i:
                junk = self.buf[:i]
                if junk != d.TAIL: self.errors.append('stray bytes %r' % junk[:12])
            f = self.buf[i + 1:j]; self.buf = self.buf[j + 4:]
            try:
                self.run(f)
            except Exception as e:
                self.errors.append('%s in %r' % (e, f[:24]))
            self.commands += 1

    def glyph(self, font, ch, fg, bg):
        k = (font, ch, fg, bg)
        if k in self.cache: return self.cache[k]
        w, h = d.FONTS[font]; st = (w + 7) // 8
        off = sum(((a + 7) // 8) * b * 128 for f, (a, b) in d.FONTS.items() if f < font) + ch * st * h
        m = Image.frombytes('1', (st * 8, h), self.font[off:off + st * h]).crop((0, 0, w, h)) if self.font else Image.new('1', (w, h))
        self.cache[k] = m; return m

    def run(self, f):
        c, p = f[0], f[1:]; D = self.draw; col = lambda v: d.unrgb(v)
        if len(f) > 260: raise ValueError('command of %d bytes' % len(f))
        if d.screen == 'v3se': return self.run_v3se(c, p)
        if c == 0x00: self.hello += 1
        elif c == 0x01: D.rectangle((0, 0, d.W, d.H), fill=col(struct.unpack('>H', p)[0]))
        elif c == 0x03:
            v = struct.unpack('>%dH' % (len(p) // 2), p); pts = list(zip(v[1::2], v[2::2]))
            if len(pts) != 2: raise ValueError('line with %d points' % len(pts))
            if any(x >= d.W or y >= d.H for x, y in pts): raise ValueError('point off screen')
            if d.screen == 'dacai' and pts[0][0] != pts[1][0] and pts[0][1] != pts[1][1]: raise ValueError('a DACAI screen has no slanted lines')
            D.line(pts, fill=col(v[0])); D.point(pts, fill=col(v[0]))
        elif c == 0x05:
            m, k, a, b, x, y = struct.unpack('>BHHHHH', p)
            if x < a or y < b: raise ValueError('rectangle inside out')
            D.rectangle((a, b, x, y), fill=col(k) if m else None, outline=col(k))
        elif c == 0x11:
            m, fg, bg, x, y = struct.unpack('>BHHHH', p[:9]); n = m & 15; w, h = d.FONTS[n]; s = p[9:]
            if not 1 <= n <= 5: raise ValueError('a TJC screen has no font %d' % n)
            if d.screen == 'dwin': x += 1   # as on the real one
            if x + w * len(s) > d.W or y + h > d.H: raise ValueError('text off screen')
            for ch in s:
                if m & 0x40: D.rectangle((x, y, x + w - 1, y + h - 1), fill=col(bg))
                self.img.paste(col(fg), (x, y, x + w, y + h), self.glyph(n, ch & 127, fg, bg)); x += w
        elif c == (0x70 if d.screen == 'dacai' else 0x24):
            x, y, m, a = struct.unpack('>HHBH', p) if c == 0x24 else (*struct.unpack('>HH', p[:4]), 0, *struct.unpack('>H', p[4:])); im = Image.open(io.BytesIO(bytes(self.sram[a:]))).convert('RGB')
            if x + im.width > d.W or y + im.height > d.H: raise ValueError('picture off screen')
            self.img.paste(im, (x, y)); self.pictures += 1
        elif c == 0x30:
            lo, hi = {'tjc': (6, 40), 'dwin': (0, 255), 'dacai': (4, 63)}[d.screen]
            if p[0] and not lo <= p[0] <= hi: raise ValueError('brightness %d' % p[0])
            self.light = 0 if not p[0] else round((p[0] - lo) * 255 / (hi - lo))
        elif c == 0x31:
            m, a = struct.unpack('>BH', p[:3]); self.sram[a:a + len(p) - 3] = p[3:]
            if m != 0x5A: raise ValueError('write to permanent memory')
        elif c == 0x34: pass
        elif c == 0x3D: self.shown = self.img.copy()
        else: raise ValueError('unknown command %02x' % c)

    def run_v3se(self, c, p):
        D = self.draw; n = lambda k: struct.unpack('>%dH' % k, p)
        if c == 0x00: self.hello += 1
        elif c == 0x40: self.fg, self.bg = n(2)
        elif c == 0x52: D.rectangle((0, 0, d.W, d.H), fill=d.unrgb(self.bg))
        elif c in (0x51, 0x59, 0x5B):
            a, b, x, y = n(4); k = d.unrgb(self.fg)
            if max(a, x) >= d.W or max(b, y) >= d.H: raise ValueError('off screen')
            if c == 0x51: D.line(((a, b), (x, y)), fill=k); D.point(((a, b), (x, y)), fill=k)
            elif x < a or y < b: raise ValueError('rectangle inside out')
            else: D.rectangle((a, b, x, y), fill=k if c == 0x5B else None, outline=k)
        elif c == 0x5F:
            if p[0] > 64: raise ValueError('brightness %d' % p[0])
            self.light = p[0] and round((p[0] - 4) * 255 / 60)
        elif c == 0x98:
            x, y, lib, m, size, fg, bg = struct.unpack('>HHBBBHH', p[:11]); font = {v: k for k, v in d.V3_FONT.items()}[size]; w, h = d.FONTS[font]; s = p[11:]
            if x + w * len(s) > d.W or y + h > d.H: raise ValueError('text off screen')
            for ch in s:
                if m & 0x40: D.rectangle((x, y, x + w - 1, y + h - 1), fill=d.unrgb(bg))
                self.img.paste(d.unrgb(fg), (x, y, x + w, y + h), self.glyph(font, ch & 127, fg, bg)); x += w
        else: raise ValueError('unknown command %02x' % c)
        self.shown = self.img   # there is no "show it now" command

    def view(self):
        """What the eye sees, backlight included."""
        if self.light >= 200: return self.shown
        k = .12 + .88 * self.light / 200 if self.light else 0
        return self.shown.point(lambda v: int(v * k))
