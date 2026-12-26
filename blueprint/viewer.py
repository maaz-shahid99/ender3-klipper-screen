"""The virtual screen in a browser (preview only, this computer only)."""
import asyncio, io, urllib.parse

HTML = b'''<!doctype html><meta charset=utf-8><title>Blueprint preview</title><style>body{margin:0;background:#1b1d21;color:#cfd6e0;font:15px/1.5 system-ui;display:flex;gap:36px;justify-content:center;align-items:center;min-height:100vh;flex-wrap:wrap}img{width:408px;height:720px;image-rendering:pixelated;border:14px solid #0b0c0e;border-radius:10px}.k{width:120px;height:120px;border-radius:60px;border:0;background:#30343b;color:#fff;font:600 15px system-ui;display:block;margin:0 auto 18px}main{max-width:300px;text-align:center}b{color:#fff}</style>
<img id=s src=/screen alt="Printer screen"><main><button class=k id=k>Press</button><p><b>Scroll</b> over the screen or use the <b>arrow keys</b> to turn the knob.<br><b>Click</b> or <b>Enter</b> to press.<br><b>Esc</b> or a long press to go back.</p><p id=n></p></main>
<script>const q=u=>fetch(u,{method:'POST'});let v=0,a=0,t;addEventListener('wheel',e=>{a+=e.deltaY;if(Math.abs(a)>40){q('/turn?n='+(a>0?1:-1));a=0}e.preventDefault()},{passive:false});
addEventListener('keydown',e=>{if(e.repeat&&(e.key=='Enter'||e.key=='Escape'))return;if(e.key=='ArrowDown'||e.key=='ArrowRight')q('/turn?n=1');else if(e.key=='ArrowUp'||e.key=='ArrowLeft')q('/turn?n=-1');else if(e.key=='Enter')q('/press');else if(e.key=='Escape')q('/hold');else return;e.preventDefault()});
for(const i of['s','k']){const x=document.getElementById(i);x.addEventListener('pointerdown',()=>{t=setTimeout(()=>{t=0;q('/hold')},600)});x.addEventListener('pointerup',()=>{if(t){clearTimeout(t);t=0;q('/press')}})}
(async()=>{for(;;){try{const r=await fetch('/wait?v='+v);v=+await r.text();document.getElementById('s').src='/screen?'+v}catch(e){await new Promise(r=>setTimeout(r,1000))}}})()</script>'''


async def serve(app, port):
    st = {'v': 0, 'sent': -1}

    async def handle(r, w):
        try:
            line = (await r.readline()).decode().split(); host = org = ''
            while True:
                h = await r.readline()
                if h in (b'\r\n', b''): break
                if h.lower().startswith(b'host:'): host = h[5:].strip().decode()
                if h.lower().startswith(b'origin:'): org = h[7:].strip().decode()
            u = urllib.parse.urlparse(line[1]); q = dict(urllib.parse.parse_qsl(u.query)); body, ct = b'', 'text/plain'
            if host.split(':')[0] not in ('127.0.0.1', 'localhost'): raise ValueError('host')
            if org and org != 'http://' + host: raise ValueError('another website')
            if u.path == '/': body, ct = HTML, 'text/html'
            elif u.path == '/screen': b = io.BytesIO(); app.panel.view().save(b, 'PNG'); body, ct = b.getvalue(), 'image/png'
            elif u.path == '/wait':
                for _ in range(200):
                    if app.sent != st['sent']: st['sent'] = app.sent; st['v'] += 1
                    if st['v'] != int(q.get('v', 0)): break
                    await asyncio.sleep(.05)
                body = str(st['v']).encode()
            elif line[0] == 'POST' and u.path == '/turn': app.knob(1 if int(q['n']) > 0 else -1, 0, False)
            elif line[0] == 'POST' and u.path == '/press': app.knob(0, 1, False)
            elif line[0] == 'POST' and u.path == '/hold': app.wake() if app.sleeping else app.hold()
            w.write(('HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n' % (ct, len(body))).encode() + body); await w.drain()
        except (ValueError, IndexError, KeyError, ConnectionError): pass
        finally: w.close()
    await asyncio.start_server(handle, '127.0.0.1', port); print('Open http://127.0.0.1:%d in your browser. Ctrl+C stops it.' % port)
