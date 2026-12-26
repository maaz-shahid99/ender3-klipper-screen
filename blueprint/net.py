"""Talks to Klipper (API socket, directly or through Moonraker) and to Moonraker."""
import http.client
import asyncio, base64, json, os, struct, urllib.parse, urllib.request


class Closed(Exception): pass
class Refused(Exception): pass


class Klipper:
    """JSON over Klipper's own socket. target: a socket path, or ws://host:7125/klippysocket"""
    def __init__(self, target, on_event):
        self.target, self.on_event = target, on_event; self.n = 0; self.wait = {}; self.w = None; self.task = None

    async def open(self):
        if self.target.startswith('ws://'):
            u = urllib.parse.urlparse(self.target); self.r, self.w = await asyncio.wait_for(asyncio.open_connection(u.hostname, u.port or 80), 8)
            key = base64.b64encode(os.urandom(16)).decode()
            self.w.write(('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (u.path or '/', u.netloc, key)).encode())
            head = await asyncio.wait_for(self.r.readuntil(b'\r\n\r\n'), 8)
            if b' 101 ' not in head.split(b'\r\n')[0]: raise Closed(head.split(b'\r\n')[0].decode())
            self.ws = True
        else:
            self.r, self.w = await asyncio.open_unix_connection(self.target, limit=8 << 20); self.ws = False
        self.task = asyncio.ensure_future(self._read())

    def _send(self, b):
        if self.ws:
            m = os.urandom(4); n = len(b); h = bytes((0x81,)) + (bytes((0x80 | n,)) if n < 126 else bytes((0xFE,)) + struct.pack('>H', n) if n < 65536 else bytes((0xFF,)) + struct.pack('>Q', n))
            pad = (m * (n // 4 + 1))[:n]; self.w.write(h + m + (int.from_bytes(b, 'big') ^ int.from_bytes(pad, 'big')).to_bytes(n, 'big'))
        else: self.w.write(b + b'\x03')

    async def _frames(self):
        if not self.ws:
            buf = b''
            while True:
                c = await self.r.read(65536)
                if not c: return
                *ms, buf = (buf + c).split(b'\x03')
                for m in ms: yield m
        part = b''
        while True:
            a, b = await self.r.readexactly(2); n = b & 127
            if n == 126: n = struct.unpack('>H', await self.r.readexactly(2))[0]
            elif n == 127: n = struct.unpack('>Q', await self.r.readexactly(8))[0]
            p = await self.r.readexactly(n); op = a & 15
            if op == 8: return
            if op == 9: self.w.write(bytes((0x8A, 0x80 | len(p))) + b'\0\0\0\0' + p); continue
            if op == 10: continue
            part += p
            if a & 0x80:
                for m in part.split(b'\x03'):
                    if m: yield m
                part = b''

    async def _read(self):
        try:
            async for m in self._frames():
                try: j = json.loads(m)
                except ValueError: continue
                f = self.wait.pop(j.get('id'), None) if 'id' in j else None
                if f and not f.done():
                    if 'error' in j: f.set_exception(Refused(str(j['error'].get('message', j['error']) if isinstance(j['error'], dict) else j['error'])))
                    else: f.set_result(j.get('result'))
                elif 'id' not in j: self.on_event(j)
        except (OSError, asyncio.IncompleteReadError): pass
        finally: self.close()

    def close(self):
        for f in self.wait.values():
            if not f.done(): f.set_exception(Closed('connection lost'))
        self.wait = {}
        if self.w: self.w.close()
        self.w = None

    async def call(self, method, params=None, timeout=10):
        if not self.w: raise Closed('not connected')
        self.n += 1; n = self.n; f = asyncio.get_running_loop().create_future(); self.wait[n] = f
        self._send(json.dumps({'id': n, 'method': method, 'params': params or {}}).encode())
        try: return await asyncio.wait_for(f, timeout)
        except asyncio.TimeoutError: self.wait.pop(n, None); raise Refused('no answer to %s' % method)


class Moonraker:
    def __init__(self, base): self.base = base.rstrip('/')

    def _do(self, path, post, raw, dest):
        data = None if post is None else json.dumps(post).encode(); q = urllib.request.Request(self.base + path, data, {'Content-Type': 'application/json'} if data else {})
        try:
            with urllib.request.urlopen(q, timeout=20) as r:
                if dest:
                    with open(dest + '.part', 'wb') as f:
                        while True:
                            c = r.read(1 << 18)
                            if not c: break
                            f.write(c)
                    os.replace(dest + '.part', dest); return dest
                b = r.read(); return b if raw else json.loads(b)['result']
        except urllib.error.HTTPError as e:
            try: m = json.loads(e.read())['error']['message']
            except Exception: m = str(e)
            raise Refused(m)
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e: raise Closed(repr(e))

    async def get(self, path, raw=False, dest=None): return await asyncio.get_running_loop().run_in_executor(None, self._do, path, None, raw, dest)
    async def post(self, path, body=None): return await asyncio.get_running_loop().run_in_executor(None, self._do, path, body or {}, False, None)


quote = urllib.parse.quote
