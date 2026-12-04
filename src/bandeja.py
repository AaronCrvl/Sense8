#!/usr/bin/env python3
"""Indicador do Sense8 na barra de tarefas: mostra o principal, deixa escolher o que aparece
e abre a janela completa quando precisar. Lê o resumo que o Monitor escreve a cada 3s (agora.json)."""
import json
import os
import subprocess
import sys
import time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import AyatanaAppIndicator3 as Indicador, Gio, GLib, Gtk  # noqa: E402

APP_ID = 'io.github.aaroncrvl.MonitorTemperatura'
CAMINHO = '/io/github/aaroncrvl/MonitorTemperatura'
ICONE = 'io.github.aaroncrvl.MonitorTemperatura-symbolic'
ICONE_SONECA = 'io.github.aaroncrvl.Sense8-soneca-symbolic'
ICONE_CPU = 'io.github.aaroncrvl.Sense8-cpu-symbolic'   # com números na barra, o chip diz que é a CPU
AGORA = os.path.expanduser('~/.local/state/monitor-temperatura/agora.json')
CONFIG = os.path.expanduser('~/.config/monitor-temperatura/bandeja.json')
MONITOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'monitor.py')
INTERVALO = 3
EXIBICOES = {'cpu': 'Só a CPU', 'cpu_gpu': 'CPU e GPU', 'cpu_ram': 'CPU e RAM', 'tudo': 'CPU, GPU e RAM',
             'icone': 'Só o ícone'}
MODOS = ['Principal', 'Jogo', 'Logs']   # o app traduz Principal para o modo Normal
ENERGIA = {'desligado': 'Só o TLP', 'auto': 'Automático', 'desempenho': 'Desempenho', 'equilibrado': 'Equilibrado',
           'economia': 'Economia', 'maxima': 'Economia máxima', 'shaders': 'Shaders'}
ESTADOS = {'frio': 'tranquila', 'morno': 'aquecendo', 'quente': 'quente'}


def ler(arquivo, padrao):
    try:
        with open(arquivo) as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def graus(v, sufixo='°'):
    return f'{v}{sufixo}' if v is not None else '--'


def duracao(s):
    return f'{s // 60}min {s % 60:02d}s' if s >= 60 else f'{s}s'


def rotulo_barra(a, exibir):
    """Texto ao lado do ícone, conforme a escolha do usuário."""
    if not a or exibir == 'icone':
        return '' if exibir == 'icone' else '--°'
    cpu, gpu, ram = graus(a.get('cpu')), graus(a.get('gpu')), f'{a.get("ram", "--")}%'
    return {'cpu': cpu, 'cpu_gpu': f'{cpu}\u2009·\u2009{gpu}', 'cpu_ram': f'{cpu}\u2009·\u2009{ram}',
            'tudo': f'{cpu}\u2009·\u2009{gpu}\u2009·\u2009{ram}'}.get(exibir, cpu)   # espaço fino: ocupa menos


def texto_bateria(b):
    if not b:
        return ''
    restante = f' · {b["restante"] // 3600}h{b["restante"] % 3600 // 60:02d} restantes' if b.get('restante') else ''
    lugar = 'na tomada' if b.get('tomada') else f'{b["watts"]:.1f} W'.replace('.', ',')
    return f'Bateria  {b["carga"]}% · {lugar}{restante}'


def linhas_menu(a):
    """Os dados mais relevantes, um por linha do menu."""
    if not a:
        return {'cpu': 'Sense8 fechado', 'gpu': '', 'ram': '', 'bateria': '', 'energia': '', 'hoje': '', 'contra': ''}
    h = a.get('hoje', {})
    if not a.get('contramedidas'):
        contra = 'Contramedidas desligadas'
    elif a.get('energia', {}).get('freio'):
        contra = f'Freio de CPU no degrau {a["energia"]["freio"]}'
    elif a.get('soneca'):
        contra = f'💤 Soneca até {a["soneca"]}'
    elif a.get('pausados'):
        contra = f'Pausados: {", ".join(a["pausados"])}'
    else:
        contra = f'Contramedidas ligadas · pausa ≥{a["limites"]["pausa"]}°C'
    return {
        'cpu': f'CPU  {graus(a.get("cpu"), "°C")}  ·  {ESTADOS.get(a.get("estado"), "")}',
        'gpu': f'GPU  {graus(a.get("gpu"), "°C")}    NVMe  {graus(a.get("nvme"), "°C")}',   # na barra: CPU · GPU · RAM
        'ram': f'RAM  {a.get("ram", "--")}%',
        'bateria': texto_bateria(a.get('bateria')),
        'energia': f'Energia  {a["energia"]["texto"]}' if a.get('energia') else '',
        'hoje': f'Hoje: pico {graus(h.get("pico"))} às {h.get("hora_pico") or "--"} · média {graus(h.get("media"))} · '
                f'≥80°C por {duracao(h.get("acima80", 0))}',
        'contra': contra,
    }


class Bandeja:
    def __init__(self):
        self.config = {'exibir': 'cpu', **ler(CONFIG, {})}
        self.pai = os.getppid()
        self.conexao = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.grupo = Gio.DBusActionGroup.get(self.conexao, APP_ID, CAMINHO)

        self.ind = Indicador.Indicator.new(f'{APP_ID}.Bandeja', ICONE, Indicador.IndicatorCategory.HARDWARE)
        self.ind.set_title('Sense8')
        self.icone_atual = None
        self.mexendo = False
        self.ind.set_status(Indicador.IndicatorStatus.ACTIVE)

        menu = Gtk.Menu()
        self.itens = {}
        for chave in ('cpu', 'gpu', 'ram', 'bateria', 'energia', 'hoje', 'contra'):
            item = Gtk.MenuItem(label='')
            item.set_sensitive(False)
            menu.append(item)
            self.itens[chave] = item
        menu.append(Gtk.SeparatorMenuItem())

        abrir = Gtk.MenuItem(label='Abrir o Sense8')
        abrir.connect('activate', lambda *_: self.abrir(''))
        menu.append(abrir)
        modos = Gtk.Menu()
        for modo in MODOS:
            item = Gtk.MenuItem(label=modo)
            item.connect('activate', lambda _i, m=modo: self.abrir(m))
            modos.append(item)
        item = Gtk.MenuItem(label='Abrir no modo')
        item.set_submenu(modos)
        menu.append(item)

        exibir, grupo = Gtk.Menu(), None
        for chave, nome in EXIBICOES.items():
            item = Gtk.RadioMenuItem.new_with_label_from_widget(grupo, nome)
            grupo = grupo or item
            item.set_active(chave == self.config['exibir'])
            item.connect('toggled', self.exibicao, chave)
            exibir.append(item)
        item = Gtk.MenuItem(label='Mostrar na barra')
        item.set_submenu(exibir)
        menu.append(item)
        energia, grupo = Gtk.Menu(), None
        self.itens_energia = {}
        for chave, nome in ENERGIA.items():
            item = Gtk.RadioMenuItem.new_with_label_from_widget(grupo, nome)
            grupo = grupo or item
            item.connect('toggled', lambda i, c=chave: i.get_active() and not self.mexendo
                         and self.acao('energia', GLib.Variant('s', c)))
            energia.append(item)
            self.itens_energia[chave] = item
        self.item_energia = Gtk.MenuItem(label='Modo de energia')
        self.item_energia.set_submenu(energia)
        menu.append(self.item_energia)
        menu.append(Gtk.SeparatorMenuItem())

        for texto, acao, valor in (('Soneca de 30 min', 'soneca', GLib.Variant('i', 30)),
                                   ('Retomar processos pausados', 'retomar', None),
                                   ('Sair do Sense8', 'sair', None)):
            item = Gtk.MenuItem(label=texto)
            item.connect('activate', lambda _i, a=acao, v=valor: self.acao(a, v))
            menu.append(item)
        menu.show_all()
        self.ind.set_menu(menu)
        self.ind.set_secondary_activate_target(abrir)   # clique do meio abre a janela

        self.atualizar()
        GLib.timeout_add_seconds(INTERVALO, self.atualizar)

    def rodando(self):
        try:
            return self.conexao.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                                          'NameHasOwner', GLib.Variant('(s)', (APP_ID,)), GLib.VariantType('(b)'),
                                          Gio.DBusCallFlags.NONE, -1, None).unpack()[0]
        except GLib.Error:
            return False

    def acao(self, nome, valor=None):
        if self.rodando():
            self.grupo.activate_action(nome, valor)

    def abrir(self, modo):
        if self.rodando():
            self.grupo.activate_action('abrir', GLib.Variant('s', modo))
        else:
            subprocess.Popen([sys.executable, MONITOR] + (['--modo', modo] if modo else []), start_new_session=True)

    def exibicao(self, item, chave):
        if item.get_active():
            self.config['exibir'] = chave
            os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
            with open(CONFIG, 'w') as f:
                json.dump(self.config, f)
            self.atualizar()

    def atualizar(self):
        if os.getppid() != self.pai:   # o Monitor fechou: o indicador sai junto
            Gtk.main_quit()
            return False
        a = ler(AGORA, {})
        if not a or time.time() - a.get('hora', 0) > 15:
            a = {}
        texto = rotulo_barra(a, self.config['exibir'])
        soneca = bool(a.get('soneca'))
        icone = ICONE_SONECA if soneca else ICONE if self.config['exibir'] == 'icone' else ICONE_CPU
        if icone != self.icone_atual:   # zzz enquanto as contramedidas estão em soneca
            self.icone_atual = icone
            self.ind.set_icon_full(icone, 'Em soneca' if soneca else 'Sense8')
        self.ind.set_label(texto, '00° · 00° · 00%')
        e = a.get('energia') or {}
        self.item_energia.set_sensitive(bool(e.get('ok')))
        atual = (e.get('perfil') if e.get('ligada') else 'desligado') if e else None
        if atual in self.itens_energia and not self.itens_energia[atual].get_active():
            self.mexendo = True
            self.itens_energia[atual].set_active(True)
            self.mexendo = False
        for chave, linha in linhas_menu(a).items():
            self.itens[chave].set_label(linha)
            self.itens[chave].set_visible(bool(linha))
        return True


if __name__ == '__main__':
    Bandeja()
    Gtk.main()
