#!/usr/bin/env python3
"""Renderiza a janela do Sense8 em PNG sem aparecer na tela nem pegar foco (X11).
uso: ferramentas/foto.py <saida_dir> <cenario...>   cenário = modo[:opção=valor,...]
     modos: Normal, Jogo, Logs.  detalhes=sim mostra o técnico.  gaveta=<subaba> abre a gaveta do Principal.  ATRASO=ms muda a espera por foto.
Roda com um HOME temporário: não lê nem grava a config e o histórico de quem chama."""
import ctypes, os, shutil, subprocess, sys, tempfile
saida, cenarios = os.path.abspath(sys.argv[1]), sys.argv[2:]
os.makedirs(saida, exist_ok=True)
casa = tempfile.mkdtemp(prefix='sense8-foto-')
os.environ.setdefault('XAUTHORITY', os.path.expanduser('~/.Xauthority'))
os.environ.update(HOME=casa, GSETTINGS_BACKEND='memory', PULSE_SERVER='none')
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
foco = subprocess.run(['xdotool', 'getactivewindow'], capture_output=True, text=True).stdout.strip()
import monitor as m
from gi.repository import Adw, GLib, Gtk, Gdk
m.AJUDANTE = '/nao/existe'                       # nada de pkexec / energia de verdade
m.Janela.contramedidas = lambda *a, **k: None    # nunca pausar processo no teste
m.Janela.aplicar_energia = lambda *a, **k: None  # nem mexer no modo de energia do sistema (o Jogo chama o ajudante)
m.Janela.ligar_bandeja = lambda *a, **k: None
gtk = ctypes.CDLL('libgtk-4.so.1')
for nome, res, args in (('gtk_widget_paintable_new', ctypes.c_void_p, [ctypes.c_void_p]),
                        ('gtk_snapshot_new', ctypes.c_void_p, []),
                        ('gdk_paintable_snapshot', None, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_double, ctypes.c_double]),
                        ('gtk_snapshot_free_to_node', ctypes.c_void_p, [ctypes.c_void_p]),
                        ('gtk_native_get_renderer', ctypes.c_void_p, [ctypes.c_void_p]),
                        ('gsk_renderer_render_texture', ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]),
                        ('gdk_texture_save_to_png', ctypes.c_int, [ctypes.c_void_p, ctypes.c_char_p])):
    fn = getattr(gtk, nome); fn.restype = res; fn.argtypes = args
ptr = lambda o: ctypes.c_void_p.from_address(id(o) + 16).value  # PyGObject guarda o GObject* logo após o cabeçalho

class App(m.App):
    def __init__(self):
        super().__init__(application_id='io.github.aaroncrvl.Sense8Teste')
    def do_activate(self):
        w = m.Janela(self); self.w = w
        tecla = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        tecla.connect('key-pressed', lambda *a: True); w.add_controller(tecla)
        w.connect('realize', lambda *_: self.sem_foco(w))
        if hasattr(w, 'btn_aparencia'):   # versões antigas não têm o popover
            pop = w.btn_aparencia.get_popover()
            pop.connect('realize', lambda p: self.transparente(p))
            pop.set_autohide(False)
        w.mostrar()
        self.fila = list(cenarios)
        GLib.timeout_add(900, self.proximo)
    def sem_foco(self, w):
        self.transparente(w)
        if foco: subprocess.run(['xdotool', 'windowactivate', foco])
    def transparente(self, w):
        try:
            from gi.repository import GdkX11
            sup = w.get_surface(); sup.set_user_time(0)
            # transparente só no compositor: o GTK continua desenhando normal
            x11 = ctypes.CDLL('libX11.so.6')
            x11.XOpenDisplay.restype = ctypes.c_void_p; x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
            x11.XInternAtom.restype = ctypes.c_ulong; x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
            x11.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                            ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
            x11.XFlush.argtypes = [ctypes.c_void_p]
            d = x11.XOpenDisplay(None)
            zero = (ctypes.c_ulong * 1)(0)
            x11.XChangeProperty(d, sup.get_xid(), x11.XInternAtom(d, b'_NET_WM_WINDOW_OPACITY', 0), 6, 32, 0, zero, 1)
            x11.XFlush(d)
        except Exception as e: print('aviso', e)
    def proximo(self):
        w = self.w
        if not self.fila:
            GLib.timeout_add_seconds(int(os.environ.get('ESPERA', '0')), lambda: self.quit()); return False
        nome = self.fila.pop(0)
        modo, _, opcoes = nome.partition(':')
        for par in filter(None, opcoes.split(',')):
            k, _, v = par.partition('=')
            acao = w.lookup_action(k)
            estado = acao.get_state() if acao else None
            if estado is not None and estado.get_type_string() == 'b': acao.change_state(GLib.Variant('b', v == 'sim'))
            elif estado is not None: acao.change_state(GLib.Variant('s', v))
            elif acao: acao.activate(None)
        w.botoes_modo[modo].set_active(True)
        gaveta = dict(p.partition('=')[::2] for p in opcoes.split(',')).get('gaveta')
        if gaveta:
            w.subabas.set_visible_child_name(gaveta)
            w.abrir_gaveta(True)
        GLib.timeout_add(int(os.environ.get('ATRASO', '900')), self.foto, nome)
        return False
    def foto(self, nome):
        w = self.w; c = w
        if nome.endswith('pop'):
            c = w.btn_aparencia.get_popover()
        larg, alt = w.get_width(), w.get_height()
        snap = gtk.gtk_snapshot_new()
        p = gtk.gtk_widget_paintable_new(ptr(c))
        gtk.gdk_paintable_snapshot(p, snap, larg, alt)
        no = gtk.gtk_snapshot_free_to_node(snap)
        larg, alt = c.get_width(), c.get_height()
        snap2 = gtk.gtk_snapshot_new(); gtk.gdk_paintable_snapshot(gtk.gtk_widget_paintable_new(ptr(c)), snap2, larg, alt)
        no = gtk.gtk_snapshot_free_to_node(snap2)
        r = gtk.gtk_native_get_renderer(ptr(c))
        tex = gtk.gsk_renderer_render_texture(r, no, None)
        arq = os.path.join(saida, nome.replace(':', '_').replace('=', '-').replace(',', '_') + '.png')
        gtk.gdk_texture_save_to_png(tex, arq.encode())
        print('foto', arq, larg, alt, flush=True)
        GLib.timeout_add(100, self.proximo)
        return False

try:
    App().run([])
finally:
    shutil.rmtree(casa, ignore_errors=True)
