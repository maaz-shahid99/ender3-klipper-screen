class Spy:
    def __init__(self, config):
        self.p = config.get_printer(); self.p.lookup_object('webhooks').register_endpoint('spy', self.go)
    def go(self, w):
        d = self.p.lookup_object('display'); f = d.lcd_chip.text_framebuffer; m = d.menu; u = self.p.lookup_object('ender3_menu')
        w.send({'rows': [bytes(f[i:i+16]).decode('latin-1') for i in (0, 32, 16, 48)], 'running': m.running, 'depth': len(m.menustack), 'working': u.working, 'feeding': u.feeding is not None, 'edit': bool(m.running and m.stack_peek().is_editing())})
def load_config(config): return Spy(config)
