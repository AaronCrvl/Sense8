#!/usr/bin/env python3
"""Monitor de Temperatura: CPU, GPU e NVMe, com o estado da guarda de temperatura,
modos (Normal, Gráfico, Jogo) e contramedidas automáticas contra calor e falta de memória."""
import json
import os
import signal
import sys
import time
import traceback
from collections import defaultdict, deque, namedtuple

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib, Gtk, Gdk  # noqa: E402

APP_ID = 'io.github.aaroncrvl.MonitorTemperatura'
LOG = os.path.expanduser('~/.local/state/monitor-temperatura/guarda.log')
ESTADO = os.path.expanduser('~/.local/state/monitor-temperatura/pausados.json')
CONFIG = os.path.expanduser('~/.config/monitor-temperatura/config.json')
INTERVALO = 3          # segundos
PONTOS = 20            # 20 x 3s = último minuto
HISTORICO = 300        # 300 x 3s = 15 minutos
LIMITE = 86
MODOS = ['Normal', 'Gráfico', 'Jogo']
JANELAS = {1: '1 min', 5: '5 min', 15: '15 min'}
TAMANHOS = {'Normal': (420, 760), 'Gráfico': (760, 560), 'Jogo': (320, 480)}

# contramedidas
PAUSA, RETOMA, SEGUNDOS, MAX_PAUSADOS = 84, 72, 10, 3
MEM_MIN, MEM_SEGUNDOS = 10, 15     # % de memória disponível, segundos seguidos
CPU_MIN = 5.0                      # não adianta pausar quem quase não usa CPU

UID = os.getuid()
TICK = os.sysconf('SC_CLK_TCK')
PAGINA = os.sysconf('SC_PAGE_SIZE')

# processos da sessão gráfica, áudio e afins: nunca são pausados
SESSAO_NOMES = {'(sd-pam)', 'Xorg', 'Xwayland', 'pulseaudio', 'wireplumber', 'reaper', 'kgx', 'ptyxis', 'bwrap', 'tempguard.sh'}
SESSAO_PREFIXOS = ('gnome-', 'gsd-', 'gdm', 'mutter', 'pipewire', 'dbus', 'systemd', 'xdg-', 'at-spi', 'gvfs',
                   'ibus', 'evolution', 'flatpak', 'steam', 'pressure-vessel', 'spotify')
SESSAO_CMD = ('spotify', 'tempguard', 'monitor-temperatura', 'MSBuild.dll', 'VBCSCompiler')

CSS = b"""
.temp { font-size: 64px; font-weight: 800; }
.media { font-size: 44px; font-weight: 800; }
.pequena { font-size: 30px; font-weight: 800; }
.frio { color: #2ec27e; }
.morno { color: #e5a50a; }
.quente { color: #e01b24; }
.sub { font-size: 15px; opacity: 0.8; }
.titulo { font-weight: 700; font-size: 13px; opacity: 0.7; }
.mono { font-family: monospace; font-size: 12px; }
.aviso { background-color: alpha(#e5a50a, 0.28); padding: 8px 14px; }
.aviso label { font-weight: 600; }
levelbar block.filled.frio { background-color: #2ec27e; }
levelbar block.filled.morno { background-color: #e5a50a; }
levelbar block.filled.quente { background-color: #e01b24; }
"""


def sensor(nome):
    base = '/sys/class/hwmon'
    for h in os.listdir(base):
        try:
            with open(f'{base}/{h}/name') as f:
                if f.read().strip() == nome:
                    with open(f'{base}/{h}/temp1_input') as t:
                        return int(t.read()) // 1000
        except OSError:
            continue
    return None


def memoria():
    """(% usada, % disponível) a partir do /proc/meminfo."""
    campos = {}
    with open('/proc/meminfo') as f:
        for linha in f:
            nome, valor = linha.split(':', 1)
            campos[nome] = int(valor.split()[0])
    livre = campos['MemAvailable'] / campos['MemTotal'] * 100
    return 100 - livre, livre


def classe(t):
    if t is None or t < 76:
        return 'frio'
    return 'morno' if t < 84 else 'quente'


def registrar(texto):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a') as f:
        f.write(f'{time.strftime("%H:%M:%S")} MONITOR {texto}\n')


def duracao(s):
    return f'{s // 60}min {s % 60:02d}s' if s >= 60 else f'{s}s'


# region Processos

Proc = namedtuple('Proc', 'pid ppid nome estado inicio cpu rss uid cmd')


class LeitorProcs:
    """Lê o /proc direto (sem chamar ps) e calcula o % de CPU entre uma leitura e outra."""

    def __init__(self):
        self.antes, self.t_antes, self.cmds = {}, None, {}

    def ler(self):
        agora, procs, jiffies, cmds = time.monotonic(), {}, {}, {}
        for d in os.listdir('/proc'):
            if not d.isdigit():
                continue
            try:
                with open(f'/proc/{d}/stat') as f:
                    s = f.read()
                uid = os.stat(f'/proc/{d}').st_uid
            except OSError:
                continue
            nome, c = s[s.index('(') + 1:s.rindex(')')], s[s.rindex(')') + 2:].split()
            pid, inicio, j = int(d), int(c[19]), int(c[11]) + int(c[12])
            chave = (pid, inicio, nome)
            cpu = 0.0
            if self.t_antes and chave in self.antes:
                cpu = (j - self.antes[chave]) / TICK / (agora - self.t_antes) * 100
            jiffies[chave] = j
            cmd = self.cmds.get(chave)
            if cmd is None and uid == UID:
                try:
                    with open(f'/proc/{d}/cmdline', 'rb') as f:
                        cmd = f.read().replace(b'\0', b' ').decode(errors='replace').strip()
                except OSError:
                    cmd = ''
            if cmd is not None:
                cmds[chave] = cmd
            procs[pid] = Proc(pid, int(c[1]), nome, c[0], inicio, cpu, int(c[21]) * PAGINA, uid, cmd or '')
        self.antes, self.t_antes, self.cmds = jiffies, agora, cmds
        return procs


def mesmo_processo(pid, inicio):
    """Confere que o pid ainda é o mesmo processo (o kernel reaproveita pids)."""
    try:
        with open(f'/proc/{pid}/stat') as f:
            s = f.read()
        return int(s[s.rindex(')') + 2:].split()[19]) == inicio
    except (OSError, ValueError, IndexError):
        return False


def eh_claude(p):
    exe = p.cmd.split(' ', 1)[0]
    return p.nome == 'claude' or os.path.basename(exe) == 'claude' or '/claude/versions/' in exe


def de_sessao(p):
    return (p.nome in SESSAO_NOMES or p.nome.startswith(SESSAO_PREFIXOS)
            or any(x in p.cmd for x in SESSAO_CMD))


def subarvore(filhos, raiz):
    vistos, pilha = set(), [raiz]
    while pilha:
        x = pilha.pop()
        if x not in vistos:
            vistos.add(x)
            pilha += filhos[x]
    return vistos


def intocaveis(procs, protegido=None, eu=None):
    """Pids que nunca são pausados: este app, as sessões do Claude e o jogo protegido (com filhos e pais)."""
    filhos = defaultdict(list)
    for p in procs.values():
        filhos[p.ppid].append(p.pid)
    fora = {os.getpid() if eu is None else eu}
    for p in procs.values():
        if eh_claude(p):
            fora |= subarvore(filhos, p.pid)
    if protegido in procs:
        fora |= subarvore(filhos, protegido)
        x = procs[protegido].ppid
        while x in procs and x > 1:
            fora.add(x)
            x = procs[x].ppid
    return fora


def candidatos(procs, protegido=None, eu=None, uid=UID):
    fora = intocaveis(procs, protegido, eu)
    nome_jogo = procs[protegido].nome if protegido in procs else None
    return [p for p in procs.values()
            if p.uid == uid and p.cmd and p.estado not in 'TtZX' and p.pid not in fora
            and p.nome != nome_jogo and not de_sessao(p)]


def escolher_alvo(procs, protegido=None, eu=None, uid=UID, minimo=CPU_MIN):
    """O processo mais pesado em CPU que pode ser pausado, ou None."""
    lista = [p for p in candidatos(procs, protegido, eu, uid) if p.cpu >= minimo]
    return max(lista, key=lambda p: p.cpu, default=None)


def pesados_memoria(procs, protegido=None, eu=None, n=3):
    eu = os.getpid() if eu is None else eu
    nome_jogo = procs[protegido].nome if protegido in procs else None
    lista = [p for p in procs.values() if p.pid not in (eu, protegido) and p.nome != nome_jogo]
    return sorted(lista, key=lambda p: -p.rss)[:n]


def detectar_jogo(procs, eu=None, uid=UID, so_jogos=False):
    """(pid, é jogo de verdade): Minecraft (java), jogo da Steam (filho do reaper) ou o maior uso de CPU."""
    meus = [p for p in procs.values() if p.uid == uid and p.cmd]
    mc = ([p for p in meus if p.nome == 'java' and 'minecraft' in p.cmd.lower()]
          or [p for p in meus if 'minecraft' in p.nome.lower() and 'launcher' not in p.nome.lower()])
    if mc:
        return max(mc, key=lambda p: p.cpu).pid, True
    filhos = defaultdict(list)
    for p in procs.values():
        filhos[p.ppid].append(p.pid)
    steam = set()
    for p in meus:
        if p.nome == 'reaper':
            steam |= subarvore(filhos, p.pid) - {p.pid}
    steam = [procs[x] for x in steam if x in procs and not de_sessao(procs[x])]
    if steam:
        return max(steam, key=lambda p: p.cpu).pid, True
    if so_jogos:
        return None, False
    resto = [p for p in candidatos(procs, None, eu, uid) if p.cpu >= CPU_MIN]
    topo = max(resto, key=lambda p: p.cpu, default=None)
    return (topo.pid if topo else None), False

# endregion

# region Contramedidas


class Sustentado:
    """Só dispara quando a condição se mantém por `segundos` seguidos: picos são ignorados."""

    def __init__(self, condicao, segundos):
        self.condicao, self.segundos, self.desde = condicao, segundos, None

    def alimentar(self, valor, agora):
        if valor is not None and self.condicao(valor):
            if self.desde is None:
                self.desde = agora
            return agora - self.desde >= self.segundos
        self.desde = None
        return False

    def zerar(self):
        self.desde = None


class Contramedidas:
    def __init__(self, sinal=os.kill, confere=mesmo_processo, arquivo=None,
                 pausa=PAUSA, retoma=RETOMA, segundos=SEGUNDOS, maximo=MAX_PAUSADOS):
        self.sinal, self.confere, self.arquivo, self.maximo = sinal, confere, arquivo, maximo
        self.quente = Sustentado(lambda t: t >= pausa, segundos)
        self.frio = Sustentado(lambda t: t <= retoma, segundos)
        self.pausados = {}   # pid -> (nome, inicio)

    def salvar(self):
        if self.arquivo:
            os.makedirs(os.path.dirname(self.arquivo), exist_ok=True)
            with open(self.arquivo, 'w') as f:
                json.dump({str(k): v for k, v in self.pausados.items()}, f)

    def pausar(self, p):
        if p.pid in self.pausados or len(self.pausados) >= self.maximo or not self.confere(p.pid, p.inicio):
            return False
        try:
            self.sinal(p.pid, signal.SIGSTOP)
        except OSError:
            return False
        self.pausados[p.pid] = (p.nome, p.inicio)
        self.salvar()
        return True

    def retomar(self, pid):
        nome, inicio = self.pausados.pop(pid)
        if self.confere(pid, inicio):
            try:
                self.sinal(pid, signal.SIGCONT)
            except OSError:
                pass
        self.salvar()
        return nome

    def retomar_todos(self):
        return [(pid, self.retomar(pid)) for pid in list(self.pausados)]

    def limpar(self, procs):
        """Esquece quem morreu ou foi retomado por fora."""
        for pid, (nome, inicio) in list(self.pausados.items()):
            p = procs.get(pid)
            if p is None or p.inicio != inicio or p.estado not in 'Tt':
                del self.pausados[pid]
                self.salvar()

    def passo(self, temp, procs, agora, protegido=None, eu=None):
        """Um ciclo: devolve [('pausou'|'retomou', pid, nome)]."""
        self.limpar(procs)
        quente, frio = self.quente.alimentar(temp, agora), self.frio.alimentar(temp, agora)
        eventos = []
        if quente and len(self.pausados) < self.maximo:
            alvo = escolher_alvo(procs, protegido, eu)
            if alvo and self.pausar(alvo):
                eventos.append(('pausou', alvo.pid, alvo.nome))
                self.quente.zerar()   # o próximo só depois de mais 10s de calor
        elif frio and self.pausados:
            eventos += [('retomou', pid, nome) for pid, nome in self.retomar_todos()]
        return eventos


def retomar_esquecidos(arquivo=ESTADO):
    """Se o app morreu sem retomar, retoma o que ficou pausado da última vez."""
    try:
        with open(arquivo) as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return []
    retomados = []
    for pid, (nome, inicio) in dados.items():
        if mesmo_processo(int(pid), inicio):
            try:
                os.kill(int(pid), signal.SIGCONT)
                retomados.append((int(pid), nome))
            except OSError:
                pass
    os.remove(arquivo)
    return retomados

# endregion


def ler_config():
    padrao = {'modo': 'Normal', 'janela_grafico': 5, 'contramedidas': False, 'contramedidas_jogo': True}
    try:
        with open(CONFIG) as f:
            padrao.update(json.load(f))
    except (OSError, ValueError):
        pass
    return padrao


def salvar_config(config):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, 'w') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


class Grafico(Gtk.DrawingArea):
    def __init__(self, historico, pontos=PONTOS, altura=90, linhas=(LIMITE,)):
        super().__init__()
        self.historico, self.pontos, self.linhas = historico, pontos, linhas
        self.set_content_height(altura)
        self.set_draw_func(self.desenhar)

    def desenhar(self, area, cr, largura, altura):
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.12)
        cr.rectangle(0, 0, largura, altura)
        cr.fill()

        def y(v):
            return altura - (max(30, min(95, v)) - 30) / 65 * altura

        # linhas de referência (limite e afins)
        cores = {80: (0.9, 0.65, 0.04), 84: (0.96, 0.45, 0.1), 86: (0.88, 0.11, 0.14)}
        cr.set_font_size(11)
        for v in self.linhas:
            cr.set_source_rgba(*cores.get(v, cores[86]), 0.6)
            cr.set_dash([4, 4])
            cr.move_to(0, y(v)); cr.line_to(largura, y(v)); cr.stroke()
            if altura > 150:
                cr.move_to(4, y(v) - 3); cr.show_text(f'{v}°C')
        cr.set_dash([])

        pontos = list(self.historico)[-self.pontos:]
        if len(pontos) < 2:
            return
        passo = largura / (self.pontos - 1)
        x0 = largura - passo * (len(pontos) - 1)
        cr.set_line_width(2.5 if self.pontos <= PONTOS else 1.8)
        cr.set_source_rgba(0.21, 0.52, 0.89, 1)
        for i, v in enumerate(pontos):
            (cr.move_to if i == 0 else cr.line_to)(x0 + i * passo, y(v))
        cr.stroke_preserve()
        cr.line_to(x0 + (len(pontos) - 1) * passo, altura)
        cr.line_to(x0, altura)
        cr.close_path()
        cr.set_source_rgba(0.21, 0.52, 0.89, 0.18)
        cr.fill()


class Janela(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='Monitor de Temperatura')
        self.config = ler_config()
        self.historico = deque(maxlen=HISTORICO)
        self.minimo, self.maximo = None, None
        self.leitor, self.procs = LeitorProcs(), {}
        self.contra = Contramedidas(arquivo=ESTADO)
        self.mem_baixa = Sustentado(lambda livre: livre < MEM_MIN, MEM_SEGUNDOS)
        self.avisou_memoria, self.alvo_memoria = False, None
        self.protegido, self.jogo_auto, self.jogo_real, self.tentativas = None, True, False, 0
        self.opcoes_jogo, self.mexendo, self.ultimos_pausados = [None], False, None
        for pid, nome in retomar_esquecidos():
            registrar(f'retomou {nome} (pid {pid}) que ficou pausado da última vez')

        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        cabecalho = Adw.HeaderBar()
        self.seletor_modo = Gtk.DropDown.new_from_strings(MODOS)
        self.seletor_modo.set_tooltip_text('Modo')
        cabecalho.set_title_widget(self.seletor_modo)
        caixa.append(cabecalho)

        # aviso de memória (o Adw.Banner só existe a partir da Adw 1.3)
        self.aviso = Gtk.Box(spacing=10, visible=False)
        self.aviso.add_css_class('aviso')
        self.lbl_aviso = Gtk.Label(xalign=0, wrap=True, hexpand=True)
        self.btn_aviso = Gtk.Button(valign=Gtk.Align.CENTER)
        self.btn_aviso.connect('clicked', self.pausar_memoria)
        self.aviso.append(self.lbl_aviso)
        self.aviso.append(self.btn_aviso)
        caixa.append(self.aviso)

        self.pilha = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pilha.add_named(self.pagina_normal(), 'Normal')
        self.pilha.add_named(self.pagina_grafico(), 'Gráfico')
        self.pilha.add_named(self.pagina_jogo(), 'Jogo')
        caixa.append(self.pilha)
        caixa.append(self.rodape())
        self.set_content(caixa)

        self.connect('close-request', lambda *_: self.encerrar() or False)
        self.atualizar()
        modo = self.config['modo'] if self.config['modo'] in MODOS else 'Normal'
        self.seletor_modo.set_selected(MODOS.index(modo))
        self.seletor_modo.connect('notify::selected', self.modo_escolhido)
        self.trocar_modo(modo)
        GLib.timeout_add_seconds(INTERVALO, self.atualizar)

    @staticmethod
    def rotulo(texto, css):
        lbl = Gtk.Label(label=texto, xalign=0, wrap=True)
        lbl.add_css_class(css)
        return lbl

    @staticmethod
    def margens(**extra):
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                       **{'margin_top': 12, 'margin_bottom': 12, 'margin_start': 18, 'margin_end': 18, **extra})

    # region Páginas

    def pagina_normal(self):
        conteudo = self.margens()
        conteudo.append(self.rotulo('CPU', 'titulo'))
        self.lbl_cpu = self.rotulo('--°C', 'temp')
        conteudo.append(self.lbl_cpu)

        self.barra = Gtk.LevelBar(min_value=30, max_value=95)
        for nome in ('low', 'high', 'full'):
            self.barra.remove_offset_value(nome)
        conteudo.append(self.barra)

        self.lbl_outros = self.rotulo('', 'sub')
        conteudo.append(self.lbl_outros)
        self.lbl_minmax = self.rotulo('', 'sub')
        conteudo.append(self.lbl_minmax)

        conteudo.append(self.rotulo('ÚLTIMO MINUTO', 'titulo'))
        self.grafico = Grafico(self.historico)
        conteudo.append(self.grafico)

        conteudo.append(self.rotulo('GUARDA', 'titulo'))
        self.lbl_guarda = self.rotulo('', 'sub')
        conteudo.append(self.lbl_guarda)

        conteudo.append(self.rotulo('EVENTOS RECENTES', 'titulo'))
        self.lbl_eventos = self.rotulo('', 'mono')
        conteudo.append(self.lbl_eventos)

        conteudo.append(self.rotulo('MAIOR USO DE CPU', 'titulo'))
        self.lbl_processos = self.rotulo('', 'mono')
        conteudo.append(self.lbl_processos)
        return Gtk.ScrolledWindow(child=conteudo, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def pagina_grafico(self):
        conteudo = self.margens()
        topo = Gtk.Box(spacing=14)
        self.lbl_cpu_g = self.rotulo('--°C', 'pequena')
        topo.append(self.lbl_cpu_g)
        self.lbl_stats = self.rotulo('', 'sub')
        self.lbl_stats.set_hexpand(True)
        topo.append(self.lbl_stats)

        janelas = Gtk.Box(valign=Gtk.Align.CENTER)
        janelas.add_css_class('linked')
        self.botoes_janela, grupo = {}, None
        for minutos, texto in JANELAS.items():
            b = Gtk.ToggleButton(label=texto, group=grupo)
            grupo = grupo or b
            b.connect('toggled', self.janela_escolhida, minutos)
            janelas.append(b)
            self.botoes_janela[minutos] = b
        topo.append(janelas)
        conteudo.append(topo)

        self.grafico_g = Grafico(self.historico, PONTOS * 5, 300, (80, 84, 86))
        self.grafico_g.set_vexpand(True)
        conteudo.append(self.grafico_g)
        self.lbl_acima = self.rotulo('', 'sub')
        conteudo.append(self.lbl_acima)
        minutos = self.config['janela_grafico'] if self.config['janela_grafico'] in JANELAS else 5
        self.botoes_janela[minutos].set_active(True)
        return conteudo

    def pagina_jogo(self):
        conteudo = self.margens()
        linha = Gtk.Box(spacing=16)
        self.lbl_cpu_j = self.rotulo('--°C', 'media')
        linha.append(self.lbl_cpu_j)
        lado = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.lbl_gpu_j = self.rotulo('GPU --°C', 'sub')
        self.lbl_ram_j = self.rotulo('RAM --%', 'sub')
        lado.append(self.lbl_gpu_j)
        lado.append(self.lbl_ram_j)
        linha.append(lado)
        conteudo.append(linha)

        self.grafico_j = Grafico(self.historico, PONTOS, 60, (80, LIMITE))
        conteudo.append(self.grafico_j)

        conteudo.append(self.rotulo('JOGO PROTEGIDO', 'titulo'))
        escolha = Gtk.Box(spacing=6)
        self.lista_jogo = Gtk.StringList.new(['Automático'])
        self.seletor_jogo = Gtk.DropDown(model=self.lista_jogo, hexpand=True)
        self.seletor_jogo.connect('notify::selected', self.jogo_escolhido)
        recarregar = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Atualizar a lista de processos')
        recarregar.connect('clicked', lambda *_: self.preencher_jogos())
        escolha.append(self.seletor_jogo)
        escolha.append(recarregar)
        conteudo.append(escolha)
        self.lbl_jogo = self.rotulo('', 'sub')
        conteudo.append(self.lbl_jogo)
        return conteudo

    def rodape(self):
        conteudo = self.margens(margin_top=6)
        conteudo.append(Gtk.Separator())
        linha = Gtk.Box(spacing=10)
        linha.append(Gtk.Label(label='Contramedidas automáticas', xalign=0, hexpand=True))
        self.chave = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.chave.connect('notify::active', self.chave_mudou)
        linha.append(self.chave)
        conteudo.append(linha)
        self.lbl_contra = self.rotulo('', 'sub')
        conteudo.append(self.lbl_contra)
        self.lista_pausados = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        conteudo.append(self.lista_pausados)
        return conteudo

    # endregion

    # region Modos e escolhas

    def modo_escolhido(self, *_):
        self.trocar_modo(MODOS[self.seletor_modo.get_selected()])

    def trocar_modo(self, modo):
        self.modo = modo
        self.pilha.set_visible_child_name(modo)
        self.set_default_size(*TAMANHOS[modo])
        self.config['modo'] = modo
        salvar_config(self.config)
        self.mexendo = True
        self.chave.set_active(self.config['contramedidas_jogo' if modo == 'Jogo' else 'contramedidas'])
        self.mexendo = False
        self.aplicar_chave()
        if modo == 'Jogo':
            self.preencher_jogos()
        self.atualizar_telas()

    def chave_mudou(self, *_):
        if self.mexendo:
            return
        self.config['contramedidas_jogo' if self.modo == 'Jogo' else 'contramedidas'] = self.chave.get_active()
        salvar_config(self.config)
        self.aplicar_chave()
        self.atualizar_telas()

    def aplicar_chave(self):
        if self.chave.get_active():
            self.tentativas = 3   # sem jogo à vista, protege o maior uso de CPU dos próximos ciclos
            if self.jogo_auto and self.protegido not in self.procs:
                self.protegido, self.jogo_real = detectar_jogo(self.procs)
        else:
            self.retomar_tudo('contramedidas desligadas')
            self.mem_baixa.zerar()
            self.contra.quente.zerar()

    def janela_escolhida(self, botao, minutos):
        if botao.get_active():
            self.grafico_g.pontos = minutos * 60 // INTERVALO
            self.config['janela_grafico'] = minutos
            salvar_config(self.config)
            if hasattr(self, 'modo'):
                self.atualizar_telas()

    def preencher_jogos(self):
        if self.jogo_auto:
            self.protegido, self.jogo_real = detectar_jogo(self.procs)
        topo = sorted((p for p in self.procs.values() if p.uid == UID and p.cmd and p.pid != os.getpid()),
                      key=lambda p: -p.cpu)[:8]
        if self.protegido in self.procs and self.procs[self.protegido] not in topo:
            topo.insert(0, self.procs[self.protegido])
        self.opcoes_jogo = [None] + [p.pid for p in topo]
        self.mexendo = True
        self.lista_jogo.splice(0, self.lista_jogo.get_n_items(),
                               [self.texto_auto()] + [f'{p.nome} (pid {p.pid}, {p.cpu:.0f}%)' for p in topo])
        indice = 0 if self.jogo_auto else self.opcoes_jogo.index(self.protegido) if self.protegido in self.opcoes_jogo else 0
        self.seletor_jogo.set_selected(indice)
        self.mexendo = False

    def texto_auto(self):
        p = self.procs.get(self.protegido) if self.jogo_auto else None
        return f'Automático: {p.nome} (pid {p.pid})' if p else 'Automático'

    def jogo_escolhido(self, *_):
        if self.mexendo:
            return
        i = self.seletor_jogo.get_selected()
        pid = self.opcoes_jogo[i] if i < len(self.opcoes_jogo) else None
        self.jogo_auto = pid is None
        if self.jogo_auto:
            self.protegido, self.jogo_real = detectar_jogo(self.procs)
        else:
            self.protegido, self.jogo_real = pid, True
        self.atualizar_telas()

    def nome_protegido(self):
        p = self.procs.get(self.protegido)
        return f'{p.nome} (pid {p.pid})' if p else 'nenhum'

    # endregion

    # region Contramedidas

    def notificar(self, chave, titulo, corpo):
        n = Gio.Notification.new(titulo)
        n.set_body(corpo)
        app = self.get_application()
        if app:
            app.send_notification(chave, n)

    def pausar_memoria(self, *_):
        p = self.alvo_memoria
        if p and self.contra.pausar(p):
            registrar(f'pausou {p.nome} (pid {p.pid}) por falta de memória')
            self.notificar('contramedidas', 'Processo pausado', f'{p.nome} (pid {p.pid}) foi pausado para aliviar a memória.')
        self.atualizar_telas()

    def retomar_um(self, botao, pid):
        if pid in self.contra.pausados:
            nome = self.contra.retomar(pid)
            registrar(f'retomou {nome} (pid {pid}) pelo botão')
        self.atualizar_telas()

    def retomar_tudo(self, motivo):
        retomados = self.contra.retomar_todos()
        for pid, nome in retomados:
            registrar(f'retomou {nome} (pid {pid}): {motivo}')
        if retomados and motivo != 'app fechado':
            self.notificar('contramedidas', 'Processos retomados', ', '.join(n for _, n in retomados) + f': {motivo}')

    def encerrar(self):
        self.retomar_tudo('app fechado')

    def contramedidas(self, cpu, livre):
        if not self.chave.get_active():
            return
        if self.jogo_auto and (self.protegido not in self.procs or not self.jogo_real):
            pid, real = detectar_jogo(self.procs, so_jogos=self.tentativas <= 0)
            if pid or self.protegido not in self.procs:
                self.protegido, self.jogo_real = pid, real
        if self.protegido in self.procs:
            self.tentativas = 0
        self.tentativas -= 1
        for acao, pid, nome in self.contra.passo(cpu, self.procs, time.monotonic(), self.protegido):
            registrar(f'{acao} {nome} (pid {pid}) a {cpu}°C')
            if acao == 'pausou':
                self.notificar('contramedidas', f'CPU a {cpu}°C: {nome} pausado',
                               f'{nome} (pid {pid}) ficou pausado até a CPU esfriar para {RETOMA}°C.')
            else:
                self.notificar('contramedidas', f'CPU a {cpu}°C: processos retomados', f'{nome} (pid {pid}) voltou a rodar.')

        if self.mem_baixa.alimentar(livre, time.monotonic()):
            pesados = pesados_memoria(self.procs, self.protegido)
            alvos = sorted(candidatos(self.procs, self.protegido), key=lambda p: -p.rss)
            self.alvo_memoria = alvos[0] if alvos else None
            if not self.avisou_memoria:
                lista = ', '.join(f'{p.nome} ({p.rss >> 20} MiB)' for p in pesados)
                registrar(f'memória baixa: {livre:.0f}% disponível; mais pesados: {lista}')
                self.notificar('memoria', f'Memória baixa: {livre:.0f}% disponível', f'Mais pesados: {lista}')
                self.avisou_memoria = True
        else:
            self.alvo_memoria, self.avisou_memoria = None, False

    # endregion

    def atualizar(self):
        try:
            self.cpu, self.gpu, nvme = sensor('k10temp'), sensor('amdgpu'), sensor('nvme')
            self.ram, livre = memoria()
            self.procs = self.leitor.ler()
            if self.cpu is not None:
                self.historico.append(self.cpu)
                self.minimo = self.cpu if self.minimo is None else min(self.minimo, self.cpu)
                self.maximo = self.cpu if self.maximo is None else max(self.maximo, self.cpu)
            self.nvme = nvme
            if hasattr(self, 'modo'):
                self.contramedidas(self.cpu, livre)
                self.atualizar_telas()
        except Exception:
            traceback.print_exc()
        return True

    def atualizar_telas(self):
        cpu, gpu = self.cpu, self.gpu
        texto = f'{cpu}°C' if cpu is not None else '--°C'
        for lbl in (self.lbl_cpu, self.lbl_cpu_g, self.lbl_cpu_j, self.barra):
            for c in ('frio', 'morno', 'quente'):
                lbl.remove_css_class(c)
            lbl.add_css_class(classe(cpu))
        for lbl in (self.lbl_cpu, self.lbl_cpu_g, self.lbl_cpu_j):
            lbl.set_label(texto)
        if cpu is not None:
            self.barra.set_value(max(30, min(95, cpu)))
        gpu_txt = gpu if gpu is not None else '--'

        # aviso de memória
        alvo = self.alvo_memoria
        self.aviso.set_visible(alvo is not None or self.avisou_memoria)
        if self.aviso.get_visible():
            self.lbl_aviso.set_label(f'Memória quase cheia: RAM em {self.ram:.0f}%')
            self.btn_aviso.set_visible(alvo is not None and alvo.pid not in self.contra.pausados)
            if alvo:
                self.btn_aviso.set_label(f'Pausar {alvo.nome}')

        # contramedidas
        ligada = self.chave.get_active()
        n = len(self.contra.pausados)
        if ligada:
            self.lbl_contra.set_label(f'pausa o mais pesado se ficar ≥{PAUSA}°C por {SEGUNDOS}s (até {MAX_PAUSADOS}), '
                                      f'retoma ≤{RETOMA}°C por {SEGUNDOS}s; avisa se a memória livre ficar <{MEM_MIN}%\n'
                                      f'jogo protegido: {self.nome_protegido()}')
        else:
            self.lbl_contra.set_label('desligadas')
        if tuple(self.contra.pausados) != self.ultimos_pausados:
            self.ultimos_pausados = tuple(self.contra.pausados)
            while (filho := self.lista_pausados.get_first_child()):
                self.lista_pausados.remove(filho)
            for pid, (nome, _) in self.contra.pausados.items():
                linha = Gtk.Box(spacing=10)
                linha.append(Gtk.Label(label=f'pausado: {nome} (pid {pid})', xalign=0, hexpand=True))
                b = Gtk.Button(label='Retomar')
                b.connect('clicked', self.retomar_um, pid)
                linha.append(b)
                self.lista_pausados.append(linha)

        if self.modo == 'Normal':
            nvme = self.nvme if self.nvme is not None else '--'
            self.lbl_outros.set_label(f'GPU {gpu_txt}°C     NVMe {nvme}°C     RAM {self.ram:.0f}%')
            self.lbl_minmax.set_label(f'mín {self.minimo}°C     máx {self.maximo}°C     limite {LIMITE}°C')
            self.grafico.queue_draw()

            guarda = any(p.cmd.endswith('tempguard.sh') for p in self.procs.values())
            parados = sum(p.estado == 'T' for p in self.procs.values())
            sessao = ('ativa: pausa se ficar ≥80°C por 6s, retoma ≤70°C' if guarda
                      else 'inativa: ela só roda durante as sessões do Claude')
            app = f'ligadas, {n} pausado{"s" if n != 1 else ""} pelo app' if ligada else 'desligadas'
            self.lbl_guarda.set_label(f'guarda da sessão: {sessao}\ncontramedidas do app: {app}\n'
                                      f'processos pausados agora: {parados}')

            try:
                with open(LOG) as f:
                    eventos = f.read().strip().splitlines()[-5:]
            except OSError:
                eventos = []
            self.lbl_eventos.set_label('\n'.join(eventos) if eventos else 'nenhum evento')
            topo = sorted(self.procs.values(), key=lambda p: -p.cpu)[:3]
            self.lbl_processos.set_label('\n'.join(f'{p.cpu:5.1f}%  {p.nome}' for p in topo))

        elif self.modo == 'Gráfico':
            janela = list(self.historico)[-self.grafico_g.pontos:]
            if janela:
                acima = sum(t >= 80 for t in janela) * INTERVALO
                self.lbl_stats.set_label(f'mín {min(janela)}°C   méd {sum(janela) / len(janela):.0f}°C   máx {max(janela)}°C\n'
                                         f'GPU {gpu_txt}°C   RAM {self.ram:.0f}%')
                self.lbl_acima.set_label(f'tempo acima de 80°C na janela: {duracao(acima)}     limite {LIMITE}°C')
            self.grafico_g.queue_draw()

        else:
            self.lbl_gpu_j.set_label(f'GPU {gpu_txt}°C')
            self.lbl_ram_j.set_label(f'RAM {self.ram:.0f}%')
            self.grafico_j.queue_draw()
            if self.jogo_auto and not self.mexendo and self.lista_jogo.get_string(0) != self.texto_auto():
                self.mexendo = True
                self.lista_jogo.splice(0, 1, [self.texto_auto()])
                self.seletor_jogo.set_selected(0)
                self.mexendo = False
            self.lbl_jogo.set_label('nunca é pausado pelas contramedidas' if self.protegido in self.procs
                                    else 'nenhum jogo encontrado')


class App(Adw.Application):
    def __init__(self, **kw):
        super().__init__(application_id=kw.pop('application_id', APP_ID), **kw)

    def do_startup(self):
        Adw.Application.do_startup(self)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.sair)

    def sair(self):
        janela = self.get_active_window()
        if janela:
            janela.encerrar()
        self.quit()
        return GLib.SOURCE_REMOVE

    def do_shutdown(self):
        for janela in self.get_windows():
            janela.encerrar()
        Adw.Application.do_shutdown(self)

    def do_activate(self):
        janela = self.get_active_window()
        if janela is None:
            provedor = Gtk.CssProvider()
            provedor.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provedor, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            janela = Janela(self)
        janela.present()


if __name__ == '__main__':
    sys.exit(App().run(sys.argv))
