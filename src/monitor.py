#!/usr/bin/env python3
"""Sense8: temperatura da CPU, GPU e NVMe, bateria e logs relevantes do sistema, com modos
(Principal, Jogo, Logs) e contramedidas automáticas contra calor e falta de memória."""
import datetime
import json
import re
import math
import os
import signal
import subprocess
import sys
import time
import traceback
from xml.sax.saxutils import escape
from collections import defaultdict, deque, namedtuple

# o renderizador cairo gasta ~1/3 da CPU do GL e ~20 MiB a menos numa janela pequena como esta (medido)
os.environ.setdefault('GSK_RENDERER', 'cairo')

import cairo  # noqa: E402
import gi  # noqa: E402
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Gdk, Pango  # noqa: E402

APP_ID = 'io.github.aaroncrvl.MonitorTemperatura'
NOME = 'Sense8'
GLib.set_prgname(APP_ID)   # WM_CLASS igual ao do atalho: o dock reconhece a janela e não abre outra
GLib.set_application_name(NOME)
MEMORIA_MAX = 350 * 1024   # KiB: acima disso o app se reinicia sozinho (rede de segurança contra vazamento)
LOG = os.path.expanduser('~/.local/state/monitor-temperatura/guarda.log')
ESTADO = os.path.expanduser('~/.local/state/monitor-temperatura/pausados.json')
CONFIG = os.path.expanduser('~/.config/monitor-temperatura/config.json')
HIST = os.path.expanduser('~/.local/state/monitor-temperatura/historico.json')
HOJE = os.path.expanduser('~/.local/state/monitor-temperatura/hoje.json')
AGORA = os.path.expanduser('~/.local/state/monitor-temperatura/agora.json')   # lido pelo indicador da barra
SEMANA = os.path.expanduser('~/.local/state/monitor-temperatura/semana.json')   # resumo dos últimos 7 dias
BANDEJA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bandeja.py')
AUTOSTART = os.path.expanduser('~/.config/autostart/io.github.aaroncrvl.MonitorTemperatura.desktop')
INTERVALO = 3          # segundos
PONTOS = 20            # 20 x 3s = último minuto
HISTORICO = 300        # 300 x 3s = 15 minutos
RESUMO = os.path.expanduser('~/.local/state/monitor-temperatura/resumo.json')
RESUMO_MAX = 1440      # uma média por minuto = 24 horas (1 h e 24 h saem daqui, não das leituras de 3 s)
LIMITE = 86
MODOS = ['Normal', 'Jogo', 'Logs']
NOMES_MODO = {'Normal': 'Principal', 'Jogo': 'Jogo', 'Logs': 'Logs'}   # 'Normal' por dentro, 'Principal' na tela
APELIDOS_MODO = {'Gráfico': 'Normal', 'Principal': 'Normal'}           # nomes antigos (config, bandeja, --modo)
ICONES_MODO = {'Normal': 'x-office-presentation-symbolic',
               'Jogo': 'applications-games-symbolic', 'Logs': 'io.github.aaroncrvl.Sense8-logs-symbolic'}
ICONE_SONECA = 'io.github.aaroncrvl.Sense8-soneca-symbolic'
CARTOES = ['hoje', 'semana', 'bateria', 'processos', 'eventos', 'guarda']   # subabas da gaveta, nesta ordem
TEMAS = {'sistema': ('Seguir o sistema', Adw.ColorScheme.DEFAULT), 'claro': ('Claro', Adw.ColorScheme.FORCE_LIGHT),
         'escuro': ('Escuro', Adw.ColorScheme.FORCE_DARK), 'grafite': ('Grafite', Adw.ColorScheme.FORCE_DARK),
         'meia_noite': ('Meia-noite', Adw.ColorScheme.FORCE_DARK), 'papel': ('Papel', Adw.ColorScheme.FORCE_LIGHT)}
# temas próprios: trocam as cores nomeadas da libadwaita (o resto do app segue sozinho)
TEMAS_CSS = {
    'grafite': """
@define-color window_bg_color #232528; @define-color headerbar_bg_color #232528; @define-color view_bg_color #1c1e21;
@define-color popover_bg_color #2c2f33; @define-color dialog_bg_color #2c2f33; @define-color card_bg_color alpha(white, 0.05);
window.background { background-color: #232528; }""",
    'meia_noite': """
@define-color window_bg_color #000000; @define-color headerbar_bg_color #000000; @define-color view_bg_color #0b0b0b;
@define-color popover_bg_color #161616; @define-color dialog_bg_color #161616; @define-color card_bg_color alpha(white, 0.06);
window.background { background-color: #000000; }""",
    'papel': """
@define-color window_bg_color #f5efe4; @define-color headerbar_bg_color #f5efe4; @define-color view_bg_color #fbf7f0;
@define-color popover_bg_color #fbf7f0; @define-color dialog_bg_color #fbf7f0;
@define-color window_fg_color #3a3127; @define-color view_fg_color #3a3127; @define-color headerbar_fg_color #3a3127;
@define-color popover_fg_color #3a3127;
window.background { background-color: #f5efe4; }""",
}
AMOSTRAS_TEMA = {'sistema': 'linear-gradient(135deg, #fafafa 50%, #303030 50%)', 'claro': '#fafafa', 'escuro': '#303030',
                 'grafite': '#232528', 'meia_noite': '#000000', 'papel': '#f5efe4'}
DESTAQUES = {'pessego': ('Pêssego', '#e38c59'), 'salvia': ('Sálvia', '#4fae8a'),
             'lavanda': ('Lavanda', '#9a7fd1'), 'ceu': ('Céu', '#4c9bd6'), 'rosa': ('Rosa', '#d96c9a'),
             'ambar': ('Âmbar', '#d4a03a'), 'menta': ('Menta', '#3fb0a9'), 'ardosia': ('Ardósia', '#7d8ca3'),
             'termica': ('Térmica (segue a CPU)', None)}
COR_TERMICA = {'frio': '#4fae8a', 'morno': '#d9933f', 'quente': '#d95f52'}
ATALHOS = [
    ('Modos', [("win.modo('Normal')", '<Ctrl>1', 'Principal'), ("win.modo('Jogo')", '<Ctrl>2', 'Modo Jogo'),
               ("win.modo('Logs')", '<Ctrl>3', 'Logs do sistema')]),
    ('Principal e Jogo', [('win.detalhes', '<Ctrl>d', 'Mostrar / esconder os detalhes técnicos'),
                        ('win.gaveta', '<Ctrl>i', 'Abrir / fechar a gaveta embaixo do gráfico'),
                        ('win.congelar', '<Ctrl>p', 'Congelar / soltar o gráfico'),
                        ('win.salvar_grafico', '<Ctrl>s', 'Salvar o gráfico como imagem'),
                        ('win.mini', '<Ctrl>m', 'Modo mini, sempre no topo (Jogo)'),
                        ('win.exportar', '<Ctrl><Shift>e', 'Exportar os últimos 15 min (CSV)'),
                        ('win.nova_sessao', '<Ctrl>n', 'Nova sessão de jogo')]),
    ('Logs', [('win.buscar', '<Ctrl>f', 'Buscar nos logs'), ('win.copiar_logs', '<Ctrl><Shift>c', 'Copiar os logs mostrados')]),
    ('Limites', [('win.limites', '<Ctrl>comma', 'Ajustar limites')]),
    ('Contramedidas', [('win.soneca(30)', '<Ctrl><Shift>s', 'Soneca de 30 min'),
                       ('win.retomar', '<Ctrl><Shift>r', 'Retomar processos pausados')]),
    ('Aparência', [('win.lateral', 'F9', 'Recolher / abrir a barra lateral'),
                   ('win.aparencia', '<Ctrl><Shift>a', 'Tema, cor de destaque e densidade')]),
    ('Janela', [('win.atalhos', '<Ctrl>question', 'Atalhos de teclado'), ('win.fechar', '<Ctrl>w', 'Fechar a janela'),
                ('win.sair', '<Ctrl>q', 'Sair de vez')]),
]
JANELAS = {1: '1 min', 5: '5 min', 15: '15 min', 60: '1 h', 1440: '24 h'}
TAMANHOS = {'Normal': (760, 600), 'Jogo': (400, 700), 'Logs': (560, 680)}
ESTADO_DISTRACOES = os.path.expanduser('~/.local/state/monitor-temperatura/distracoes.json')
ESTADO_TRAVADOS = os.path.expanduser('~/.local/state/monitor-temperatura/travados.json')
DIAS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom']
LOOP_CPU, LOOP_MIN = 90, 5         # % de um núcleo por minutos seguidos: cara de app travado em loop
BAT_AVISOS, BAT_CHEIA = (10, 20), 80   # % na bateria que avisam; carregando, parar em 80% poupa a bateria
SOM_CALOR = '/usr/share/sounds/freedesktop/stereo/dialog-warning.oga'
COR_FRIO, COR_QUENTE, COR_GPU = (0.31, 0.68, 0.54), (0.86, 0.36, 0.31), (0.47, 0.62, 0.95)
# cor das marcas de evento no gráfico, pela palavra que aparece na linha do log
MARCAS = (('freio', (0.96, 0.6, 0.2)), ('prioridade', (0.96, 0.6, 0.2)), ('PAUSADO', COR_QUENTE), ('pausou', COR_QUENTE),
          ('RETOMADO', COR_FRIO), ('retomou', COR_FRIO), ('ALERTA', (0.93, 0.75, 0.2)))
ANIMACOES = {'completas': ('Completas', 350), 'suaves': ('Suaves', 180), 'sistema': ('Seguir o sistema', None),
             'nenhuma': ('Desligadas', 0)}
TRANSICOES = {'deslizar': ('Deslizar', Gtk.StackTransitionType.SLIDE_LEFT_RIGHT),
              'esmaecer': ('Esmaecer', Gtk.StackTransitionType.CROSSFADE),
              'sobrepor': ('Sobrepor', Gtk.StackTransitionType.OVER_LEFT_RIGHT),
              'girar': ('Girar', Gtk.StackTransitionType.ROTATE_LEFT_RIGHT),
              'subir': ('Subir', Gtk.StackTransitionType.SLIDE_UP_DOWN)}
NAVEGACOES = {'lateral': 'Barra lateral', 'topo': 'Pílula no topo'}
DENSIDADES = {'confortavel': 'Confortável', 'compacta': 'Compacta'}
PERIODOS = {'Desde que ligou': ['-b'], 'Últimas 24 h': ['--since', '-24h'], 'Últimos 7 dias': ['--since', '-7d']}
# só o que importa para quem usa o notebook; o resto do journal fica escondido
# (categoria, ícone, padrão, texto; {x} é o nome capturado)
REGRAS_LOG = [(c, i, re.compile(p), t) for c, i, p, t in [
    ('Memória', 'dialog-warning-symbolic', r'Out of memory: Killed process \d+ \((?P<x>[^)]+)\)', 'OOM kill: o kernel encerrou {x}'),
    ('Memória', 'dialog-warning-symbolic', r'oom-kill.*task=(?P<x>[^,]+)', 'OOM kill: o kernel encerrou {x}'),
    ('Memória', 'dialog-warning-symbolic', r'(?i)earlyoom|systemd-oomd.*[Kk]illed (?P<x>\S+)', 'OOM kill (userspace): {x} encerrado'),
    ('Apps', 'dialog-error-symbolic', r'Process \d+ \((?P<x>[^)]+)\) of user \d+ dumped core', 'Parada de aplicação: {x} (core dump)'),
    ('Apps', 'dialog-error-symbolic', r'(?P<x>[\w.-]+)\[\d+\]: segfault at', 'Parada de aplicação: {x} (segfault)'),
    ('Apps', 'dialog-error-symbolic', r'(?P<x>[\w.-]+)\[\d+\]: (?:general protection|trap invalid opcode)',
     'Parada de aplicação: {x} (proteção de memória)'),
    ('Apps', 'dialog-error-symbolic', r'(?i)(?P<x>[\w.-]+) is not responding|App (?P<y>\S+) not responding',
     'Aplicação sem resposta: {x}'),
    ('Sistema', 'dialog-error-symbolic', r'(?i)task (?P<x>[\w.:/-]+):\d+ blocked for more than \d+ seconds',
     'Processo travado em I/O no kernel (hung task): {x}'),
    ('Sistema', 'dialog-error-symbolic', r'(?i)soft lockup.*\[(?P<x>[^:\]]+)', 'Soft lockup no kernel: {x}'),
    ('Temperatura', 'dialog-warning-symbolic', r'(?i)temperature above threshold|cpu clock throttled|thermal.*critical',
     'Throttle térmico da CPU pelo firmware'),
    ('Vídeo', 'video-display-symbolic', r'(?i)amdgpu.*(ring \S+ timeout|gpu reset|page fault)', 'GPU reset / timeout no amdgpu'),
    ('Disco', 'drive-harddisk-symbolic', r'(?i)i/o error|ext4-fs error|btrfs error|nvme\d.*(timeout|reset)',
     'Erro de I/O no disco'),
    ('USB', 'media-removable-symbolic', r'(?i)usb \S+: (device descriptor read.*error|device not accepting address|over-current)',
     'USB: o dispositivo não enumerou'),
    ('Energia', 'battery-level-40-symbolic', r'(?i)battery.*(critical|low)|critical.*battery', 'Bateria em nível crítico'),
    ('Energia', 'weather-clear-night-symbolic', r"Entering sleep state|System is going to sleep|Suspending system",
     'Suspend: o notebook entrou em suspensão'),
    ('Energia', 'weather-clear-night-symbolic', r'System returned from sleep', 'Resume: o notebook voltou da suspensão'),
    ('Serviços', 'system-run-symbolic', r'^(?P<x>[\w@.-]+?)(\.service)?: Failed with result', 'Falha de serviço: {x}'),
    ('Serviços', 'system-run-symbolic', r'^(?P<x>snap\.[\w.-]+?)(\.service)?: Main process exited, code=(killed|dumped)',
     'Parada de aplicação: {x}'),
    ('Rede', 'network-wireless-symbolic', r'(?i)device \((?P<x>wl\w+)\).*activation.*failed', 'Falha de conexão Wi-Fi ({x})'),
]]
OUTROS_LOG = ('Outros', 'dialog-information-symbolic')   # erros (prioridade ≤ 3) que não bateram com nenhuma regra

# contramedidas
PAUSA, RETOMA, SEGUNDOS, MAX_PAUSADOS = 84, 72, 10, 3
MEM_MIN, MEM_SEGUNDOS = 10, 15     # % de memória disponível, segundos seguidos
PSI_MAX = 20                       # % do tempo esperando memória: acima disso também conta como memória baixa
# limites ajustáveis pela interface: chave -> (padrão, mínimo, máximo, título, explicação)
LIMITES = {
    'limite': (LIMITE, 70, 100, 'Limite', 'linha vermelha nos gráficos'),
    'pausa': (PAUSA, 60, 99, 'Pausar a partir de', f'°C por {SEGUNDOS}s seguidos'),
    'retoma': (RETOMA, 50, 95, 'Retomar abaixo de', f'°C por {SEGUNDOS}s seguidos'),
    'memoria': (MEM_MIN, 5, 30, 'Aviso de memória', '% livre por 15s'),
    'gpu': (90, 60, 105, 'Aviso da GPU', '°C por 30s seguidos'),
    'nvme': (70, 50, 85, 'Aviso do SSD (NVMe)', '°C por 30s seguidos'),
}
SHELLS = {'bash', 'sh', 'zsh', 'fish', 'dash'}
GRUPOS_LIMITES = [('Temperatura da CPU', ('pausa', 'retoma', 'limite')), ('Avisos', ('memoria', 'gpu', 'nvme'))]
NICE_NAVEGADOR = 10                 # prioridade que a aba quente de navegador recebe antes de qualquer pausa
NAVEGADORES = {'chrome', 'brave', 'chromium', 'msedge', 'vivaldi', 'opera'}
CPU_MIN = 5.0                      # não adianta pausar quem quase não usa CPU

UID = os.getuid()
TICK = os.sysconf('SC_CLK_TCK')
PAGINA = os.sysconf('SC_PAGE_SIZE')

# processos da sessão gráfica, áudio e afins: nunca são pausados
SESSAO_NOMES = {'(sd-pam)', 'Xorg', 'Xwayland', 'pulseaudio', 'wireplumber', 'reaper', 'kgx', 'ptyxis', 'bwrap', 'tempguard.sh',
                # serviços da sessão que não começam com gnome-: configurações (dconf), notificações e extensões (gjs),
                # Bluetooth (obexd), chaves e certificados (ssh-agent, p11-kit). Pausar um deles trava apps que nem aparecem
                'gjs', 'dconf-service', 'obexd', 'ssh-agent', 'p11-kit-server'}
SESSAO_PREFIXOS = ('gnome-', 'gsd-', 'gdm', 'mutter', 'pipewire', 'dbus', 'systemd', 'xdg-', 'at-spi', 'gvfs',
                   'ibus', 'evolution', 'flatpak', 'steam', 'pressure-vessel', 'spotify', 'gpaste',
                   'goa-', 'gcr-')   # contas online (o Calendário usa) e o agente de chaves
SESSAO_CMD = ('spotify', 'tempguard', 'monitor-temperatura', 'MSBuild.dll', 'VBCSCompiler',
              'camera/camera.py')   # Câmera: pausar no meio de uma gravação estraga o vídeo e dessincroniza o áudio
# apps do usuário feitos em Python aparecem como "python3" no /proc: mostra o nome de verdade
APPS_PYTHON = {'camera.py': 'Câmera', 'fundo.py': 'Fundo vivo', 'writesome.py': 'WriteSome', 'pomodoro.py': 'Pomodoro',
               'calendario.py': 'Calendário', 'tunel.py': 'Túnel', 'monitor.py': 'Sense8',
               'bandeja.py': 'Sense8 (barra)'}

CSS = b"""
window.background { background-color: mix(@window_bg_color, #f4a261, 0.06); }
headerbar { background: none; box-shadow: none; }
.temp { font-family: Cantarell, sans-serif; font-size: 64px; font-weight: 300; letter-spacing: -2px; font-feature-settings: "tnum"; }
.media { font-family: Cantarell, sans-serif; font-size: 44px; font-weight: 300; letter-spacing: -1px; font-feature-settings: "tnum"; }
.pequena { font-family: Cantarell, sans-serif; font-size: 32px; font-weight: 400; letter-spacing: -1px; font-feature-settings: "tnum"; }
.frio { color: #4fae8a; }
.morno { color: #d9933f; }
.quente { color: #d95f52; }
.heroi { padding: 16px 20px; border-radius: 24px; background-color: alpha(currentColor, 0.05);
         transition: background-color 600ms ease-out; }
.temp, .media, .pequena { transition: color 600ms ease-out; }
.heroi.frio-fundo { background-color: alpha(#4fae8a, 0.10); }
.heroi.morno-fundo { background-color: alpha(#d9933f, 0.12); }
.heroi.quente-fundo { background-color: alpha(#d95f52, 0.14); }
.cartao { padding: 14px 16px; border-radius: 18px; background-color: alpha(currentColor, 0.05); }
.titulo { font-weight: 700; font-size: 12px; letter-spacing: 0.4px; opacity: 0.7; }
.suave { font-size: 12px; opacity: 0.65; }
.hora { font-family: monospace; font-size: 11px; opacity: 0.55; }
.chip { padding: 6px 10px; border-radius: 14px; background-color: alpha(currentColor, 0.06); }
.chip-valor { font-weight: 600; font-size: 15px; font-feature-settings: "tnum"; }
.chip-nome { font-size: 10px; font-weight: 600; opacity: 0.6; }
.pilula { padding: 2px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; background-color: alpha(currentColor, 0.08); }
.pilula.ok { background-color: alpha(#4fae8a, 0.20); color: #3d9474; }
.pilula.atencao { background-color: alpha(#d9933f, 0.22); color: #b9772a; }
.pilula.perigo { background-color: alpha(#d95f52, 0.22); color: #c04a3e; }
.aviso { background-color: alpha(#d9933f, 0.22); border-radius: 16px; padding: 10px 14px; margin: 0 14px 6px 14px; }
.aviso label { font-weight: 600; }
levelbar trough { min-height: 10px; border-radius: 999px; }
levelbar block, levelbar trough { transition: none; }   /* theme transition redrew the whole window every tick */
levelbar block { border-radius: 999px; }
levelbar.fina trough { min-height: 6px; }
.seletor { background-color: alpha(currentColor, 0.07); border-radius: 999px; padding: 3px; }
.seletor button { border-radius: 999px; min-height: 26px; padding: 0 10px; background: none; box-shadow: none; }
.seletor button:hover { background-color: alpha(currentColor, 0.07); }
.seletor button:checked { background-color: alpha(DESTAQUE, 0.24); color: DESTAQUE; }
.seletor button:checked label { font-weight: 700; }
.posicao { font-weight: 700; font-size: 11px; padding: 0 8px; border-radius: 999px;
           background-color: alpha(DESTAQUE, 0.22); color: DESTAQUE; }
.organizando .cartao { border: 1px dashed alpha(currentColor, 0.28); }
.soneca { padding: 2px 10px; border-radius: 999px; background-color: alpha(DESTAQUE, 0.22); color: DESTAQUE; }
.soneca label { font-weight: 700; font-size: 12px; }
.log-linha { padding: 8px 4px; }
.atual { font-weight: 700; opacity: 1; }
.log-categoria { font-size: 10px; font-weight: 700; padding: 1px 8px; border-radius: 999px; background-color: alpha(currentColor, 0.08); }
.cartao.alvo { background-color: alpha(DESTAQUE, 0.16); }
.cartao.minimizado { padding-top: 10px; padding-bottom: 10px; }
.resumo { font-size: 12px; opacity: 0.6; font-feature-settings: "tnum"; }
.resumo.morno, .resumo.quente { opacity: 1; font-weight: 700; }
.dia-logs { font-weight: 700; font-size: 11px; letter-spacing: 0.4px; opacity: 0.6; padding: 10px 12px 4px 12px; }
.original { font-family: monospace; font-size: 11px; opacity: 0.75; padding: 6px 8px; border-radius: 8px;
            background-color: alpha(currentColor, 0.05); }
.humor { font-size: 16px; }
.temp-principal { font-family: Cantarell, sans-serif; font-size: 46px; font-weight: 300; letter-spacing: -1.5px;
                  font-feature-settings: "tnum"; transition: color 600ms ease-out; }
.heroi.compacto { padding: 6px 16px 6px 18px; border-radius: 22px; }
.cartao-grafico { padding: 10px 10px 8px 10px; border-radius: 22px; }
.gaveta { padding: 0; border-radius: 18px; background-color: alpha(currentColor, 0.045); }
.gaveta .cabeca { padding: 9px 10px 9px 16px; }
.gaveta .linha-resumo { font-feature-settings: "tnum"; }
.gaveta .subabas { margin: 0 12px; }
.gaveta .subabas button { padding: 2px 12px; min-height: 26px; border-radius: 999px; background: none; box-shadow: none; }
.gaveta .subabas button:checked { background-color: alpha(currentColor, 0.10); }
.gaveta .corpo-aba { padding: 10px 16px 14px 16px; }
.info-titulo { font-weight: 700; }
.info-valor { font-weight: 700; font-feature-settings: "tnum"; }
.btn-cabecalho.ligado { color: DESTAQUE; }
.mono { font-family: "DejaVu Sans Mono", monospace; font-feature-settings: "tnum"; }
.medidor { font-size: 15px; }
.medidor-nome { font-size: 11px; font-weight: 700; opacity: 0.55; min-width: 36px; }
.medidor-valor { font-size: 15px; font-weight: 600; font-feature-settings: "tnum"; }
.jogo-status { font-size: 13px; }
.situacao { font-size: 17px; font-weight: 700; }
.insight { padding: 8px 12px; border-radius: 14px; background-color: alpha(DESTAQUE, 0.10); }
.modo-jogo button { padding: 2px 10px; min-height: 28px; }
.log-origem { font-family: monospace; font-size: 11px; padding: 1px 8px; border-radius: 999px;
              background-color: alpha(currentColor, 0.07); opacity: 0.8; }
.legenda-cpu { color: #e38c59; font-weight: 700; font-size: 12px; margin: 0 6px; }
.legenda-gpu { color: #789ef2; font-weight: 700; font-size: 12px; }
.legenda-gpu:not(:checked) { opacity: 0.45; }
.humor-anel { font-size: 24px; }
.humor-jogo { font-size: 40px; }
.saudacao { font-weight: 700; font-size: 14px; }
.tendencia { font-size: 12px; font-weight: 700; opacity: 0.75; }
.escudo { opacity: 0.35; min-height: 22px; min-width: 22px; padding: 0; }
.escudo.ligado { opacity: 1; color: DESTAQUE; }
.organizando .cartao.oculto { opacity: 0.45; }
.pip { min-width: 7px; min-height: 7px; border-radius: 999px; background-color: alpha(currentColor, 0.15); }
.pip.ligado { background-color: #d9933f; }
.clicavel:hover { background-color: alpha(currentColor, 0.03); border-radius: 12px; }
levelbar.frio block.filled { background-color: #4fae8a; }
levelbar.morno block.filled { background-color: #d9933f; }
levelbar.quente block.filled { background-color: #d95f52; }
@define-color accent_color DESTAQUE;
@define-color accent_bg_color DESTAQUE;
@define-color accent_fg_color #ffffff;
headerbar { transition: box-shadow 200ms ease-out; }
headerbar.rolado { box-shadow: inset 0 -1px alpha(currentColor, 0.12); }
.cartao { transition: background-color 200ms ease-out; }
.cartao:hover { background-color: alpha(currentColor, 0.075); }
.heroi levelbar block.filled { background-image: linear-gradient(to right, #4fae8a, #d9933f 75%, #d95f52); }
.heroi.pulso { background-color: alpha(#d95f52, 0.30); }
.lateral { padding: 8px 6px; background-color: alpha(currentColor, 0.03); border-right: 1px solid alpha(currentColor, 0.07); }
.lateral button.modo { border-radius: 12px; min-height: 38px; padding: 0 10px; background: none; box-shadow: none;
                       transition: background-color 200ms ease-out, box-shadow 200ms ease-out, color 200ms ease-out; }
.lateral button.modo:hover { background-color: alpha(currentColor, 0.07); }
.lateral button.modo:checked { background-color: alpha(DESTAQUE, 0.18); color: DESTAQUE; box-shadow: inset 3px 0 DESTAQUE; }
.lateral button.modo:checked label { font-weight: 700; }
.lateral .recolher { min-height: 30px; border-radius: 10px; opacity: 0.7; }
.lado-temp { font-weight: 700; font-size: 13px; font-feature-settings: "tnum"; padding: 4px 0; }
.selo { min-width: 15px; min-height: 15px; padding: 0 4px; border-radius: 999px; font-size: 9px; font-weight: 800;
        background-color: #d9933f; color: #ffffff; }
.selo.ponto { min-width: 8px; min-height: 8px; padding: 0; background-color: #4fae8a; }
.amostra { min-width: 28px; min-height: 28px; border-radius: 999px; box-shadow: inset 0 0 0 1px alpha(currentColor, 0.3); }
button.escolha { padding: 4px; border-radius: 999px; background: none; box-shadow: none; }
button.escolha:checked .amostra { box-shadow: 0 0 0 2px @popover_bg_color, 0 0 0 4px DESTAQUE; }
button.escolha label { font-size: 10px; opacity: 0.75; }
.aparencia .titulo { margin-top: 4px; }
.compacta .cartao { padding: 9px 12px; border-radius: 14px; }
.compacta .heroi { padding: 10px 14px; border-radius: 18px; }
.compacta .temp { font-size: 52px; }
.compacta .chip { padding: 4px 8px; }
.compacta .lateral button.modo { min-height: 30px; }
"""

ESTADOS_CPU = {'frio': ('tranquila', 'ok'), 'morno': ('aquecendo', 'atencao'), 'quente': ('quente', 'perigo')}
PILULAS = ('ok', 'atencao', 'perigo')


_sensores = {}


def sensor(nome):
    """Temperatura do hwmon `nome`. O caminho é procurado uma vez só (procurar custava ~1,5 ms por sensor)."""
    if nome in _sensores:
        caminho = _sensores[nome]
        if caminho is None:
            return None
        try:
            with open(caminho) as t:
                return int(t.read()) // 1000
        except OSError:
            del _sensores[nome]
    base = '/sys/class/hwmon'
    _sensores[nome] = None
    for h in os.listdir(base):
        try:
            with open(f'{base}/{h}/name') as f:
                if f.read().strip() == nome:
                    _sensores[nome] = f'{base}/{h}/temp1_input'
                    with open(_sensores[nome]) as t:
                        return int(t.read()) // 1000
        except OSError:
            continue
    return None


# region Leitura simples

NOMES_AMIGAVEIS = {'brave': 'Brave', 'chrome': 'Chrome', 'chromium': 'Chromium', 'firefox': 'Firefox', 'zen': 'Zen',
                   'Isolated Web Co': 'Navegador', 'Web Content': 'Navegador', 'code': 'VS Code', 'spotify': 'Spotify',
                   'Xorg': 'Tela e janelas', 'Xwayland': 'Tela e janelas', 'gnome-shell': 'Tela e janelas'}


def nome_amigavel(p, uid=None):
    """O nome que a pessoa reconhece: o jogo em vez de 'java', o navegador em vez do processo da aba."""
    if eh_claude(p):
        return 'Claude'
    if p.nome == 'java':
        return 'Minecraft' if 'minecraft' in p.cmd.lower() else 'Programa Java'
    if p.nome in NOMES_AMIGAVEIS:
        return NOMES_AMIGAVEIS[p.nome]
    if uid is not None and p.uid != uid:
        return 'Sistema'
    return p.nome[:1].upper() + p.nome[1:]


def quem_usa(procs, nucleos, uid=None, n=3, minimo=2.0):
    """([(nome, % do processador inteiro)] dos que mais usam, % total em uso). Soma os processos de cada programa."""
    soma = {}
    for p in procs:
        nome = nome_amigavel(p, uid)
        soma[nome] = soma.get(nome, 0.0) + p.cpu / nucleos
    topo = sorted(((nome, v) for nome, v in soma.items() if v >= minimo), key=lambda x: -x[1])[:n]
    return topo, min(100.0, sum(soma.values()))


def situacao(cpu, pausa, freio=0, pausados=0, ligada=True):
    """(título, explicação) em linguagem de gente: como está e o que o app está fazendo."""
    if cpu is None:
        return 'Sem leitura da temperatura', 'O sensor não respondeu'
    if pausados:
        quantos = f'{pausados} programas' if pausados > 1 else '1 programa'
        return f'Muito quente: pausei {quantos}', 'Nada foi fechado. Volta sozinho quando esfriar'
    if freio:
        return 'Segurando o calor', 'Deixei o processador um pouco mais lento'
    if cpu >= pausa:
        return 'Muito quente', 'Se continuar, pauso o programa mais pesado' if ligada else 'As proteções estão desligadas'
    if cpu >= pausa - 8:   # a mesma faixa que pinta o número de âmbar
        return 'Esquentando', 'Ainda não preciso fazer nada'
    return 'Tudo tranquilo', 'A temperatura está normal'

# endregion

# region Bateria

def _ler(caminho, padrao=None):
    try:
        with open(caminho) as f:
            return f.read().strip()
    except OSError:
        return padrao


_BAT = next((f'/sys/class/power_supply/{d}' for d in sorted(os.listdir('/sys/class/power_supply'))
             if d.startswith('BAT')), None) if os.path.isdir('/sys/class/power_supply') else None
_AC = next((f'/sys/class/power_supply/{d}' for d in sorted(os.listdir('/sys/class/power_supply'))
            if _ler(f'/sys/class/power_supply/{d}/type') == 'Mains'), None) if _BAT else None


_bat_cache = [0.0, None]


def bateria():
    """Carga, consumo, tempo restante e saúde lidos do /sys; None sem bateria.
    Guardada por 1 s: várias partes da tela pedem a mesma coisa no mesmo ciclo."""
    if not _BAT:
        return None
    if time.monotonic() - _bat_cache[0] < 1:
        return _bat_cache[1]
    num = lambda nome: int(_ler(f'{_BAT}/{nome}', '0') or 0)   # noqa: E731
    agora, cheia, projeto, potencia = num('energy_now'), num('energy_full'), num('energy_full_design'), num('power_now')
    status = _ler(f'{_BAT}/status', 'Unknown')
    restante = None
    if potencia > 0 and status == 'Discharging':
        restante = agora / potencia * 3600
    elif potencia > 0 and status == 'Charging':
        restante = (cheia - agora) / potencia * 3600
    dados = {'carga': num('capacity'), 'status': status, 'watts': round(potencia / 1e6, 1),
             'restante': int(restante) if restante else None, 'saude': round(cheia / projeto * 100) if projeto else None,
             'ciclos': num('cycle_count'), 'cheia_wh': round(cheia / 1e6, 1), 'tomada': _ler(f'{_AC}/online') == '1' if _AC else status != 'Discharging'}
    _bat_cache[:] = [time.monotonic(), dados]
    return dados


# region Energia

AJUDANTE = '/usr/local/bin/sense8-energia'   # instalado por sistema/instalar.sh (root); sem ele, energia e freio ficam parados
# perfil: (nome, EPP, MHz máximo ou None, nível da GPU)
PERFIS = {
    'auto': ('Automático', None, None, None),
    'desempenho': ('Desempenho', 'performance', None, 'auto'),
    'equilibrado': ('Equilibrado', 'balance_performance', None, 'auto'),
    'economia': ('Economia', 'balance_power', 3000, 'low'),
    'maxima': ('Economia máxima', 'power', 2000, 'low'),
    # CPU contida e GPU livre: na GPU integrada os dois dividem energia e calor, e shader pesado vive da GPU
    'shaders': ('Shaders', 'balance_performance', 3000, 'auto'),
}
EPP_PT = {'performance': 'desempenho', 'balance_performance': 'equilibrado', 'balance_power': 'economia',
          'power': 'economia máxima', 'default': 'padrão'}
FREIO_MHZ = [None, 3000, 2200, 1600]   # degraus do freio de CPU, antes de pausar qualquer processo
FREIO_VAIVEM, FREIO_SEGURA = 60, 300   # s: voltou a esquentar tão rápido? segura o 1º degrau
BATERIA_BAIXA = 20                     # % : no Automático, abaixo disso vai para Economia máxima


def cpu_agora():
    """(EPP, MHz máximo em vigor, MHz máximo do hardware), lidos do /sys sem root."""
    base = '/sys/devices/system/cpu/cpu0/cpufreq'
    return (_ler(f'{base}/energy_performance_preference', ''), int(_ler(f'{base}/scaling_max_freq', '0') or 0) // 1000,
            int(_ler(f'{base}/cpuinfo_max_freq', '0') or 0) // 1000)


_FREQS = sorted(f'/sys/devices/system/cpu/{d}/cpufreq/scaling_cur_freq' for d in os.listdir('/sys/devices/system/cpu')
                if re.fullmatch(r'cpu\d+', d)) if os.path.isdir('/sys/devices/system/cpu') else []


def frequencia():
    """(MHz médio, MHz do núcleo mais rápido) agora; (None, None) sem cpufreq."""
    mhz = [int(v) // 1000 for v in (_ler(c) for c in _FREQS) if v and v.isdigit()]
    return (sum(mhz) // len(mhz), max(mhz)) if mhz else (None, None)


def gpu_agora():
    for card in sorted(os.listdir('/sys/class/drm')) if os.path.isdir('/sys/class/drm') else []:
        nivel = _ler(f'/sys/class/drm/{card}/device/power_dpm_force_performance_level')
        if nivel:
            return nivel
    return 'auto'


def gpu_uso():
    """% de ocupação da GPU (amdgpu expõe no /sys); None se a placa não informa."""
    for card in sorted(os.listdir('/sys/class/drm')) if os.path.isdir('/sys/class/drm') else []:
        v = _ler(f'/sys/class/drm/{card}/device/gpu_busy_percent')
        if v and v.isdigit():
            return int(v)
    return None


_fps_cache = {'pasta': None, 'lido': 0.0, 'valor': None}


def pasta_mangohud():
    """output_folder do MangoHud.conf: é lá que ele grava o CSV com o FPS de cada jogo.
    Jogo em Flatpak lê a config de dentro da própria pasta (~/.var/app/<id>/config/MangoHud)."""
    flatpaks = os.path.expanduser('~/.var/app')
    confs = [os.path.expanduser('~/.config/MangoHud/MangoHud.conf')]
    if os.path.isdir(flatpaks):
        confs += [os.path.join(flatpaks, a, 'config/MangoHud/MangoHud.conf') for a in sorted(os.listdir(flatpaks))]
    for conf in confs:
        for linha in (_ler(conf, '') or '').splitlines():
            chave, _, valor = linha.partition('=')
            if chave.strip() == 'output_folder' and valor.strip():
                return os.path.expanduser(valor.strip())
    return None


def fps_mangohud(agora=None):
    """(fps, app) do CSV mais novo do MangoHud, se ele foi escrito nos últimos 5 s; senão None.
    Não existe FPS por app no Linux sem algo dentro do jogo: o MangoHud é esse algo, o Sense8 só lê o que ele grava."""
    agora = agora or time.time()
    if agora - _fps_cache['lido'] < 2:
        return _fps_cache['valor']
    _fps_cache['lido'], _fps_cache['valor'] = agora, None
    pasta = pasta_mangohud()
    if not pasta or not os.path.isdir(pasta):
        return None
    try:
        csvs = [os.path.join(pasta, n) for n in os.listdir(pasta) if n.endswith('.csv')]
        # o launcher também pode gravar um log: entre os vivos, o do jogo (java) ganha
        novo = max(csvs, key=lambda c: (agora - os.path.getmtime(c) <= 5, 'java' in os.path.basename(c),
                                        os.path.getmtime(c))) if csvs else None
        if not novo or agora - os.path.getmtime(novo) > 5:
            return None
        with open(novo, 'rb') as f:
            cabeca = f.read(2000).decode(errors='replace').splitlines()
            f.seek(max(0, os.path.getsize(novo) - 400))
            fim = f.read().decode(errors='replace').splitlines()
        colunas = next((l.split(',') for l in cabeca if l.startswith('fps,')), None)
        if not colunas or not fim:
            return None
        valor = float(fim[-1].split(',')[colunas.index('fps')])
        app = os.path.basename(novo).rsplit('_', 2)[0]
        _fps_cache['valor'] = (round(valor), app)
    except (OSError, ValueError, IndexError):
        pass
    return _fps_cache['valor']


def insight(cpu, pausa, uso_gpu=None, cpu_jogo=None, nivel_freio=0, mhz_freio=None, ram=0, fps=None, hz=None,
            na_bateria=False, telas=1, modo_jogo=None, jogando=True):
    """Uma frase só, a mais útil agora: o que está segurando o desempenho (ou que está tudo folgado)."""
    if na_bateria and not jogando:
        return 'Na bateria o notebook anda mais devagar. Para jogar, ligue na tomada'
    if na_bateria:
        return 'Na bateria o jogo roda bem mais lento. Ligue na tomada'
    if nivel_freio and mhz_freio:
        return 'Deixei o processador mais lento para esfriar: o jogo pode perder quadros. Vale ventilar o notebook'
    if cpu is not None and cpu >= pausa - 4:
        return 'Perto de esquentar demais: posso deixar o processador mais lento'
    if ram >= 88:
        return 'A memória está quase cheia: o jogo pode engasgar. Feche abas do navegador'
    if fps and hz and fps >= hz - 1:
        return 'A tela já mostra tudo que consegue. O modo Silencioso esfria sem você notar diferença'
    if uso_gpu is not None and uso_gpu >= 95:
        if modo_jogo != 'shaders' and cpu is not None and cpu >= pausa - 12:
            return 'A placa de vídeo está no limite. O modo Shaders dá mais folga para ela'
        if telas > 1:
            return f'A placa de vídeo está no limite com {telas} telas ligadas: desligar a do notebook ajuda'
        return 'A placa de vídeo está no limite: baixar a resolução ou as sombras deixa o jogo mais liso'
    if uso_gpu is not None and cpu_jogo is not None and cpu_jogo >= 90 and uso_gpu < 70:
        return 'O processador é que está segurando o jogo, não a placa de vídeo'
    if cpu is None:
        return 'Medindo…'
    return 'Tudo folgado: pode jogar'


# o que cada modo de jogo muda, para mostrar antes de escolher
MODOS_JOGO = {
    'nenhum': ('Não mexer', None, 'Deixa o notebook como está. O Sense8 só vigia.'),
    'economia': ('Silencioso', 'economia', 'Menos calor e ventoinha, um pouco menos fluido.'),
    'shaders': ('Shaders', 'shaders', 'Segura o processador para sobrar força para a placa de vídeo. Bom para shaders.'),
    'equilibrado': ('Equilibrado', 'equilibrado', 'O meio-termo: serve para a maioria dos jogos.'),
    'desempenho': ('Turbo', 'desempenho', 'O mais rápido possível, mas esquenta mais.'),
}

BLOCOS = ' ▁▂▃▄▅▆▇█'


def faisca(valores, minimo=None, maximo=None):
    """Linha de blocos ▁▂▃▅▇ dos valores, cada um com a cor da faixa dele (markup do Pango).
    A escala acompanha os próprios valores (com pelo menos 15° de altura), para o desenho ter forma."""
    if minimo is None and valores:
        minimo = min(valores) - 3
        maximo = max(max(valores) + 1, minimo + 15)
    minimo, maximo = minimo or 40, maximo or 100
    partes = []
    for v in valores:
        i = 1 + round((min(max(v, minimo), maximo) - minimo) / (maximo - minimo) * (len(BLOCOS) - 2))
        partes.append(f'<span foreground="{COR_TERMICA[classe(v)]}">{BLOCOS[i]}</span>')
    return ''.join(partes)


def barra_texto(valor, largura=24, maximo=100, cor=None):
    """━━━━━━╸──── com a parte cheia na cor dada."""
    cheio = max(0.0, min(1.0, valor / maximo)) * largura
    inteiro = int(cheio)
    ponta = '╸' if cheio - inteiro >= 0.5 and inteiro < largura else ''
    resto = largura - inteiro - len(ponta)
    corpo = '━' * inteiro + ponta
    corpo = f'<span foreground="{cor}">{corpo}</span>' if cor and corpo else corpo
    return f'{corpo}<span alpha="35%">{"─" * resto}</span>'


# guarda.log → linguagem de dev (o arquivo continua igual; só a leitura muda)
TRADUCOES_EVENTO = [
    (re.compile(r'^freio subiu para (?P<a>.+?) a (?P<t>\d+)°C(?P<r>.*)$'), 'CPU throttle: limite {a} a {t}°C{r}'),
    (re.compile(r'^freio (?:desceu|soltou) para sem limite a (?P<t>\d+)°C(?P<r>.*)$'), 'CPU throttle removido a {t}°C{r}'),
    (re.compile(r'^freio (?:desceu|soltou) para (?P<a>.+?) a (?P<t>\d+)°C(?P<r>.*)$'), 'CPU throttle aliviado: limite {a} a {t}°C{r}'),
    (re.compile(r'^prioridade de (?P<n>.+?) \(pid (?P<p>\d+)\) reduzida a (?P<t>\d+)°C(?P<r>.*)$'), 'Prioridade reduzida (nice +10): {n} (pid {p}) a {t}°C{r}'),
    (re.compile(r'^pausou (?P<n>.+?) \(pid (?P<p>\d+)\)(?P<r>.*)$'), 'Parada de processo: {n} (pid {p}, SIGSTOP){r}'),
    (re.compile(r'^retomou (?P<n>.+?) \(pid (?P<p>\d+)\)(?P<r>.*)$'), 'Processo retomado: {n} (pid {p}, SIGCONT){r}'),
    (re.compile(r'^memória baixa: (?P<x>.*)$'), 'Pressão de memória: {x}'),
    (re.compile(r'^ALERTA (?P<x>.*)$'), 'Alerta: {x}'),
    (re.compile(r'^PAUSADO após (?P<s>\d+)s acima de (?P<l>\d+)°C, agora (?P<t>\d+)°C \((?P<n>\d+) processos\)$'),
     'Guarda da sessão: parada de {n} processo(s) (SIGSTOP) a {t}°C, {s} s acima de {l}°C'),
    (re.compile(r'^RETOMADO a (?P<t>\d+)°C$'), 'Guarda da sessão: processos retomados (SIGCONT) a {t}°C'),
    (re.compile(r'^reiniciou para liberar memória (?P<x>.*)$'), 'Sense8 reiniciado para liberar memória {x}'),
    (re.compile(r'^soneca (?P<x>.*)$'), 'Soneca das contramedidas {x}'),
]


def traduzir_evento(texto):
    for padrao, modelo in TRADUCOES_EVENTO:
        achou = padrao.match(texto)
        if achou:
            r = achou.groupdict().get('r')
            if r is not None:   # ", travado em loop" / " a 86°C" viram um complemento depois de " · "
                r = r.strip().lstrip(',:').strip()
                achou_d = {**achou.groupdict(), 'r': f' · {r}' if r else ''}
            else:
                achou_d = achou.groupdict()
            return modelo.format(**achou_d)
    return texto


def ghz(mhz):
    return f'{mhz / 1000:.1f} GHz'.replace('.', ',')


class Freio:
    """Limita a frequência da CPU em degraus: sobe um a cada 10 s de calor (5 s se já passou da pausa),
    desce um a cada 20 s de alívio e solta tudo de uma vez quando esfria bem abaixo da retomada.
    Só quando já está no último degrau e o calor continua é que as contramedidas pausam processos.
    Se esquentar de novo até 1 min depois de soltar (jogo pesado), segura o primeiro degrau por 5 min."""

    def __init__(self, segundos=SEGUNDOS):
        self.nivel = 0
        self.soltou_em, self.segura_ate = None, 0
        self.ajustar(PAUSA, RETOMA)
        self.quente = Sustentado(lambda t: t >= self.sobe, segundos)
        self.fervendo = Sustentado(lambda t: t >= self.sobe + 4, segundos / 2)
        self.frio = Sustentado(lambda t: t <= self.desce, segundos * 2)
        self.gelado = Sustentado(lambda t: t <= self.desce - 8, segundos)

    def ajustar(self, pausa, retoma):
        self.sobe, self.desce = pausa - 4, retoma + 4

    def passo(self, temp, agora):
        rapido = self.fervendo.alimentar(temp, agora)
        if (self.quente.alimentar(temp, agora) or rapido) and self.nivel < len(FREIO_MHZ) - 1:
            if self.nivel == 0 and self.soltou_em is not None and agora - self.soltou_em <= FREIO_VAIVEM:
                self.segura_ate = agora + FREIO_SEGURA
            self.nivel += 1
            self.quente.zerar()
            self.fervendo.zerar()
            return 'subiu'
        if self.gelado.alimentar(temp, agora) and self.nivel > 1:   # esfriou de verdade: não precisa descer degrau por degrau
            self.soltar()
            self.soltou_em = agora
            return 'soltou'
        if self.frio.alimentar(temp, agora) and self.nivel > (1 if agora < self.segura_ate else 0):
            self.nivel -= 1
            self.frio.zerar()
            if self.nivel == 0:
                self.soltou_em = agora
            return 'desceu'
        return None

    def no_maximo(self):
        return self.nivel == len(FREIO_MHZ) - 1

    def soltar(self):
        self.nivel = 0
        for s in (self.quente, self.fervendo, self.frio, self.gelado):
            s.zerar()

# endregion


# faixas de consumo na bateria: (até W, nível, o que costuma ser, estilo da pílula)
FAIXAS_W = [
    (6, 'Ótimo', 'tela ligada, quase nada aberto', 'ok'),
    (10, 'Bom', 'navegar, escrever, ouvir música', 'ok'),
    (18, 'Moderado', 'vídeo, muitas abas, chamada de vídeo', 'atencao'),
    (30, 'Alto', 'compilar, Docker, jogos leves', 'perigo'),
    (None, 'Muito alto', 'jogo pesado, build grande ou algo travado em loop', 'perigo'),
]
ESCALA_W = 40   # fim da régua


def faixa_w(watts):
    return next(i for i, (limite, *_) in enumerate(FAIXAS_W) if limite is None or watts <= limite)


def horas(h):
    return f'{int(h)}h{int(h % 1 * 60):02d}'


def configuracao_tlp():
    """Valores efetivos do TLP (padrões < /etc/tlp.d < /etc/tlp.conf); lido uma vez."""
    valores = {}
    arquivos = ['/usr/share/tlp/defaults.conf']
    if os.path.isdir('/etc/tlp.d'):
        arquivos += sorted(f'/etc/tlp.d/{a}' for a in os.listdir('/etc/tlp.d') if a.endswith('.conf'))
    for arquivo in arquivos + ['/etc/tlp.conf']:
        for linha in (_ler(arquivo, '') or '').splitlines():
            linha = linha.strip()
            if linha and not linha.startswith('#') and '=' in linha:
                chave, valor = linha.split('=', 1)
                valores[chave.strip()] = valor.strip().strip('"')
    return valores if os.path.isdir('/run/tlp') else None


def resumo_tlp(tlp, tomada):
    if tlp is None:
        return 'TLP não está ativo'
    lado = 'AC' if tomada else 'BAT'
    partes = [f'governor {tlp.get(f"CPU_SCALING_GOVERNOR_ON_{lado}", "padrão")}']
    if tlp.get(f'CPU_BOOST_ON_{lado}') == '0':
        partes.append('turbo desligado')
    if tlp.get(f'CPU_MAX_PERF_ON_{lado}') not in (None, '', '100'):
        partes.append(f'CPU até {tlp[f"CPU_MAX_PERF_ON_{lado}"]}%')
    return f'TLP no modo {"tomada" if tomada else "bateria"}: ' + ', '.join(partes)

# endregion


_mem = [0, 0]   # KiB: total, em uso (da última leitura)


def memoria():
    """(% usada, % disponível) a partir do /proc/meminfo."""
    campos = {}
    with open('/proc/meminfo') as f:
        for linha in f:
            nome, valor = linha.split(':', 1)
            campos[nome] = int(valor.split()[0])
    livre = campos['MemAvailable'] / campos['MemTotal'] * 100
    _mem[:] = [campos['MemTotal'], campos['MemTotal'] - campos['MemAvailable']]
    return 100 - livre, livre


def pressao_memoria():
    """% do tempo (últimos 10 s) em que algum programa ficou parado esperando memória; 0 sem PSI.
    Pega o aperto de verdade mesmo quando o 'disponível' ainda parece folgado (swap no talo, zram)."""
    linha = _ler('/proc/pressure/memory', '') or ''
    achou = re.search(r'some avg10=([\d.]+)', linha)
    return float(achou.group(1)) if achou else 0.0


def classe(t, pausa=PAUSA):
    if t is None or t < pausa - 8:
        return 'frio'
    return 'morno' if t < pausa else 'quente'


def registrar(texto):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a') as f:
        f.write(f'{time.strftime("%H:%M:%S")} MONITOR {texto}\n')


def tamanho(b):
    return f'{b / 2 ** 30:.1f} GiB'.replace('.', ',') if b >= 2 ** 30 else f'{b >> 20} MiB'


def duracao(s):
    return f'{s // 60}min {s % 60:02d}s' if s >= 60 else f'{s}s'


def em_pouco(seg):
    return f'{round(seg / 60)} min' if seg >= 90 else f'{int(seg)} s'


_marcas_cache = [None, []]


def marcas_do_log(desde):
    """[(hora, cor)] dos eventos do guarda.log depois de 'desde'. Lê só o fim do arquivo e guarda até ele mudar."""
    try:
        st = os.stat(LOG)
    except OSError:
        return []
    if _marcas_cache[0] != (st.st_mtime, st.st_size):
        hoje = time.strftime('%Y-%m-%d')
        lidas = []
        with open(LOG, 'rb') as f:
            f.seek(max(0, st.st_size - 8000))
            for linha in f.read().decode(errors='replace').splitlines():
                cor = next((c for chave, c in MARCAS if chave in linha), None)
                try:
                    quando = time.mktime(time.strptime(f'{hoje} {linha[:8]}', '%Y-%m-%d %H:%M:%S'))
                except ValueError:
                    continue
                if quando > time.time() + 60:   # hora de ontem
                    quando -= 86400
                if cor:
                    lidas.append((quando, cor, evento(linha)[2]))
        _marcas_cache[:] = [(st.st_mtime, st.st_size), lidas]
    return [m for m in _marcas_cache[1] if m[0] >= desde]


_provedor = None


def cor_destaque(destaque, estado='frio'):
    """Hex da cor de destaque; a 'Térmica' acompanha a faixa de temperatura da CPU."""
    if destaque == 'termica':
        return COR_TERMICA.get(estado, COR_TERMICA['frio'])
    return (DESTAQUES.get(destaque) or DESTAQUES['pessego'])[1] or DESTAQUES['pessego'][1]


def css_amostras():
    """Bolinhas do popover de Aparência, uma classe por tema e por cor."""
    linhas = [f'.amostra-tema-{k} {{ background: {v}; }}' for k, v in AMOSTRAS_TEMA.items()]
    linhas += [f'.amostra-cor-{k} {{ background: {v}; }}' for k, (_, v) in DESTAQUES.items() if v]
    linhas.append('.amostra-cor-termica { background: linear-gradient(135deg, #4fae8a, #d9933f 55%, #d95f52); }')
    return '\n'.join(linhas)


def aplicar_tema(tema, destaque, estado='frio'):
    global _provedor
    cor = cor_destaque(destaque, estado)
    if _provedor is None:
        _provedor = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), _provedor,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    css = CSS.decode() + css_amostras() + TEMAS_CSS.get(tema, '')
    _provedor.load_from_data(css.replace('DESTAQUE', cor).encode())
    Adw.StyleManager.get_default().set_color_scheme(TEMAS.get(tema, TEMAS['sistema'])[1])
    Grafico.cor = tuple(int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))


class Diario:
    """Resumo do dia (pico, média, tempo quente, pausas); sobrevive ao reinício do app."""

    def __init__(self, arquivo=None, semana=None):
        self.arquivo, self.semana, self.arquivados = arquivo, semana, 0
        self.dados = self.vazio()
        try:
            with open(arquivo) as f:
                salvo = json.load(f)
            if salvo.get('data') == self.dados['data']:
                self.dados.update(salvo)
            else:   # o app ficou fechado na virada do dia: o dia de antes vai para a semana
                self.arquivar(salvo)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def arquivar(self, dados):
        if self.semana:
            arquivar_dia(dados, self.semana)
            self.arquivados += 1

    @staticmethod
    def vazio():
        return {'data': time.strftime('%Y-%m-%d'), 'pico': None, 'hora_pico': '', 'soma': 0, 'n': 0,
                'acima80': 0, 'acima_pausa': 0, 'pausas': 0, 'faixa': [None] * 48}

    def amostra(self, temp, pausa, segundos=INTERVALO):
        if self.dados['data'] != time.strftime('%Y-%m-%d'):
            self.arquivar(self.dados)
            self.dados = self.vazio()
        if temp is None:
            return
        d = self.dados
        if d['pico'] is None or temp > d['pico']:
            d['pico'], d['hora_pico'] = temp, time.strftime('%H:%M')
        d['soma'] += temp
        d['n'] += 1
        agora = time.localtime()
        i, faixa = agora.tm_hour * 2 + agora.tm_min // 30, d['faixa']
        faixa[i] = temp if faixa[i] is None else max(faixa[i], temp)
        d['acima80'] += segundos if temp >= 80 else 0
        d['acima_pausa'] += segundos if temp >= pausa else 0

    def pausou(self):
        self.dados['pausas'] += 1

    def media(self):
        return round(self.dados['soma'] / self.dados['n']) if self.dados['n'] else None

    def salvar(self):
        if self.arquivo:
            os.makedirs(os.path.dirname(self.arquivo), exist_ok=True)
            with open(self.arquivo, 'w') as f:
                json.dump(self.dados, f)


def ler_semana(arquivo=None):
    try:
        with open(arquivo or SEMANA) as f:
            return [d for d in json.load(f) if isinstance(d, dict) and 'data' in d]
    except (OSError, ValueError, TypeError):
        return []


def arquivar_dia(dados, arquivo=None):
    """Guarda o resumo de um dia que acabou; ficam só os últimos 7."""
    if not dados or not dados.get('n'):
        return
    arquivo = arquivo or SEMANA
    dia = {'data': dados['data'], 'pico': dados['pico'], 'media': round(dados['soma'] / dados['n']),
           'acima80': dados['acima80'], 'pausas': dados['pausas']}
    dias = sorted([d for d in ler_semana(arquivo) if d['data'] != dia['data']] + [dia], key=lambda d: d['data'])[-7:]
    os.makedirs(os.path.dirname(arquivo), exist_ok=True)
    with open(arquivo, 'w') as f:
        json.dump(dias, f)


def carregar_historico(arquivo=None):
    """Últimos 15 min salvos, como [(temp, hora)]; o tempo em que o app ficou fechado é descontado."""
    try:
        with open(arquivo or HIST) as f:
            salvo = json.load(f)
        perdidos = int((time.time() - salvo['salvo_em']) // INTERVALO)
        temps = [int(t) for t in salvo['temps']]
        horas = salvo.get('horas') or [salvo['salvo_em'] - (len(temps) - 1 - i) * INTERVALO for i in range(len(temps))]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    pares = list(zip(temps, horas))
    return pares[-(HISTORICO - perdidos):] if perdidos < HISTORICO else []


def salvar_historico(historico, arquivo=None, horas=None):
    arquivo = arquivo or HIST
    os.makedirs(os.path.dirname(arquivo), exist_ok=True)
    with open(arquivo, 'w') as f:
        json.dump({'salvo_em': time.time(), 'temps': list(historico), 'horas': list(horas or [])}, f)


def carregar_resumo(arquivo=None):
    """Médias por minuto das últimas 24 h, como [(cpu, gpu, hora)]; o que passou de 24 h fica de fora."""
    try:
        with open(arquivo or RESUMO) as f:
            linhas = json.load(f)
        corte = time.time() - RESUMO_MAX * 60
        return [(int(c), int(g), float(h)) for c, g, h in linhas if h > corte]
    except (OSError, ValueError, TypeError):
        return []


def salvar_resumo(linhas, arquivo=None):
    arquivo = arquivo or RESUMO
    os.makedirs(os.path.dirname(arquivo), exist_ok=True)
    with open(arquivo, 'w') as f:
        json.dump([[c, g, round(h)] for c, g, h in linhas], f, separators=(',', ':'))


def juntar(serie, k, f):
    """Junta a série de k em k a partir do fim (o pedaço incompleto mais velho fica de fora)."""
    return [f(serie[i:i + k]) for i in range(len(serie) % k, len(serie), k)]


def bandeja_rodando():
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                with open(f'/proc/{d}/cmdline', 'rb') as f:
                    if BANDEJA.encode() in f.read():
                        return True
            except OSError:
                continue
    return False


def iniciar_com_sistema(ligar, arquivo=None):
    arquivo = arquivo or AUTOSTART
    if ligar:
        os.makedirs(os.path.dirname(arquivo), exist_ok=True)
        with open(arquivo, 'w') as f:
            f.write(f'[Desktop Entry]\nType=Application\nName={NOME}\n'
                    f'Exec=python3 {os.path.abspath(__file__)} --segundo-plano\n'
                    'Icon=io.github.aaroncrvl.MonitorTemperatura\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n')
    elif os.path.exists(arquivo):
        os.remove(arquivo)


def origem_log(d):
    """Quem disparou: snap, flatpak, app da sessão, serviço ou o kernel."""
    for campo in ('_SYSTEMD_USER_UNIT', '_SYSTEMD_UNIT'):
        unidade = d.get(campo)
        if not isinstance(unidade, str) or unidade in ('init.scope', 'user@1000.service'):
            continue
        if unidade.startswith('snap.'):
            return f'snap {unidade.split(".")[1]}'
        achou = re.match(r'app-(?:flatpak-)?(?:gnome-)?(?P<a>[\w.-]+?)(?:-\d+)?\.scope$', unidade)
        if achou:
            return ('flatpak ' if 'flatpak' in unidade else '') + achou['a'].rsplit('.', 1)[-1]
        if unidade.endswith('.service') and not unidade.startswith(('session-', 'user@')):
            return unidade[:-8]
    ident = d.get('SYSLOG_IDENTIFIER') or d.get('_COMM')
    return ident if isinstance(ident, str) and ident else 'desconhecido'


def classificar_logs(linhas):
    """Fica com o que bate com REGRAS_LOG e com os erros de verdade (prioridade ≤ 3) que não batem com nenhuma;
    junta repetidos (contagem e última vez) e guarda quem disparou cada um."""
    juntos, vistos = {}, set()
    for linha in linhas:
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        msg = d.get('MESSAGE')
        if not isinstance(msg, str) or (d.get('__REALTIME_TIMESTAMP'), msg) in vistos:   # as consultas se sobrepõem
            continue
        vistos.add((d.get('__REALTIME_TIMESTAMP'), msg))
        origem = origem_log(d)
        achado = None
        for categoria, icone, padrao, texto in REGRAS_LOG:
            achou = padrao.search(msg)
            if achou:
                g = achou.groupdict()
                x = (g.get('x') or g.get('y') or '').strip() or origem or 'um app'
                achado = categoria, icone, texto.format(x=x)
                break
        if achado is None and str(d.get('PRIORITY', '9')) in ('0', '1', '2', '3') and origem != 'desconhecido':
            curta = re.sub(r'\s+', ' ', msg).strip()
            achado = (*OUTROS_LOG, f'Erro em {origem}: {curta[:90]}{"…" if len(curta) > 90 else ""}')
        if achado is None:
            continue
        categoria, icone, frase = achado
        momento = int(d.get('__REALTIME_TIMESTAMP', '0')) / 1e6
        e = juntos.setdefault((categoria, frase), {'categoria': categoria, 'icone': icone, 'texto': frase, 'origem': origem,
                                                   'vezes': 0, 'ultima': 0, 'original': msg[:300]})
        e['vezes'] += 1
        if momento >= e['ultima']:
            e['ultima'], e['original'], e['origem'] = momento, msg[:300], origem
    return sorted(juntos.values(), key=lambda e: -e['ultima'])[:120]


def quando(t):
    if not t:
        return ''
    dia = time.strftime('%Y-%m-%d', time.localtime(t))
    hoje = time.strftime('%Y-%m-%d')
    ontem = time.strftime('%Y-%m-%d', time.localtime(time.time() - 86400))
    prefixo = 'hoje' if dia == hoje else 'ontem' if dia == ontem else time.strftime('%d/%m', time.localtime(t))
    return f'{prefixo} {time.strftime("%H:%M", time.localtime(t))}'


def evento(linha):
    """'HH:MM:SS ORIGEM texto' do guarda.log vira (hora, ícone, texto legível)."""
    hora, _, resto = linha.partition(' ')
    if resto.startswith('MONITOR '):
        resto = resto[len('MONITOR '):]
    texto = traduzir_evento(resto.strip())
    texto = f'{texto[:1].upper()}{texto[1:]}'
    minusculo = texto.lower()
    if 'parada' in minusculo:
        icone = 'media-playback-pause-symbolic'
    elif 'retomad' in minusculo:
        icone = 'media-playback-start-symbolic'
    elif 'alerta' in minusculo or 'memória' in minusculo:
        icone = 'dialog-warning-symbolic'
    elif 'throttle' in minusculo:
        icone = 'power-profile-power-saver-symbolic'
    else:
        icone = 'dialog-information-symbolic'
    return hora, icone, texto


# region Processos

Proc = namedtuple('Proc', 'pid ppid nome estado inicio cpu rss uid cmd')


class LeitorProcs:
    """Lê o /proc direto (sem chamar ps) e calcula o % de CPU entre uma leitura e outra."""

    def __init__(self):
        self.antes, self.t_antes, self.cmds, self.donos = {}, None, {}, {}

    def ler(self):
        agora, procs, jiffies, cmds, donos = time.monotonic(), {}, {}, {}, {}
        for d in os.listdir('/proc'):
            if not d.isdigit():
                continue
            try:
                with open(f'/proc/{d}/stat') as f:
                    s = f.read()
                nome, c = s[s.index('(') + 1:s.rindex(')')], s[s.rindex(')') + 2:].split()
                pid, inicio, j = int(d), int(c[19]), int(c[11]) + int(c[12])
                chave = (pid, inicio, nome)
                uid = self.donos.get(chave)
                if uid is None:   # o dono não muda: só pergunta da primeira vez que vê o processo
                    uid = os.stat(f'/proc/{d}').st_uid
            except OSError:
                continue
            donos[chave] = uid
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
                if nome.startswith('python') and cmd:
                    nome = nome_python(cmd, nome)
            procs[pid] = Proc(pid, int(c[1]), nome, c[0], inicio, cpu, int(c[21]) * PAGINA, uid, cmd or '')
        self.antes, self.t_antes, self.cmds, self.donos = jiffies, agora, cmds, donos
        return procs


def nome_python(cmd, padrao):
    """'python3 .../camera/camera.py' -> 'Câmera'; script desconhecido vira o nome do arquivo."""
    for parte in cmd.split(' ')[1:3]:
        if parte.endswith('.py'):
            base = os.path.basename(parte)
            return APPS_PYTHON.get(base, base)
    return padrao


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
    return (p.nome in ('claude', 'claude-desktop') or os.path.basename(exe) == 'claude' or '/claude/versions/' in exe
            or exe.startswith('/usr/lib/claude-desktop/'))   # o app de desktop: pausado, a conversa inteira congela


def de_sessao(p):
    return (p.nome in SESSAO_NOMES or p.nome.startswith(SESSAO_PREFIXOS)
            or any(x in p.cmd for x in SESSAO_CMD))


def subarvore(filhos, raiz, parar=None):
    """O processo e todos os descendentes; `parar` corta o galho (não entra nele)."""
    vistos, pilha = set(), [raiz]
    while pilha:
        x = pilha.pop()
        if x not in vistos and not (parar and x != raiz and parar(x)):
            vistos.add(x)
            pilha += filhos[x]
    return vistos


def eh_navegador(p):
    """Processo de aba: Firefox/Zen (`-contentproc ... tab`) ou Chromium (`--type=renderer`). Não pega o processo principal."""
    if '-contentproc' in p.cmd:
        return p.cmd.rstrip().endswith(' tab')
    return '--type=renderer' in p.cmd and p.nome in NAVEGADORES


def baixar_prioridade(pid, valor=NICE_NAVEGADOR):
    """Sobe o nice de todas as threads do processo. Sem root só dá para subir (voltar exige root): vale até o processo morrer."""
    for t in os.listdir(f'/proc/{pid}/task'):
        os.setpriority(os.PRIO_PROCESS, int(t), valor)


def intocaveis(procs, protegido=None, eu=None, foco=None):
    """Pids que nunca são pausados: este app, as sessões do Claude, o jogo protegido (com filhos e pais)
    e o app da janela que você está usando (com os filhos)."""
    filhos = defaultdict(list)
    for p in procs.values():
        filhos[p.ppid].append(p.pid)
    fora = {os.getpid() if eu is None else eu}
    for p in procs.values():
        if eh_claude(p):
            fora |= subarvore(filhos, p.pid)
    if foco in procs and not de_sessao(procs[foco]):
        # o que roda num terminal dentro dele (um build no VS Code, por ex.) continua podendo ser pausado
        fora |= subarvore(filhos, foco, parar=lambda x: procs[x].nome in SHELLS if x in procs else False)
    if protegido in procs:
        fora |= subarvore(filhos, protegido)
        x = procs[protegido].ppid
        while x in procs and x > 1:
            fora.add(x)
            x = procs[x].ppid
    return fora


def candidatos(procs, protegido=None, eu=None, uid=UID, nunca=(), foco=None):
    """Quem pode ser pausado; `nunca` são os nomes que o usuário marcou com o escudo."""
    fora = intocaveis(procs, protegido, eu, foco)
    nome_jogo = procs[protegido].nome if protegido in procs else None
    return [p for p in procs.values()
            if p.uid == uid and p.cmd and p.estado not in 'TtZX' and p.pid not in fora
            and p.nome != nome_jogo and p.nome not in nunca and not de_sessao(p)]


def escolher_alvo(procs, protegido=None, eu=None, uid=UID, minimo=CPU_MIN, nunca=(), foco=None, peso=None):
    """O processo mais pesado em CPU que pode ser pausado, ou None. `peso` troca o % do instante por outro
    (a média suavizada das contramedidas), para não pausar quem só deu um pico."""
    peso = peso or (lambda p: p.cpu)
    lista = [p for p in candidatos(procs, protegido, eu, uid, nunca, foco) if peso(p) >= minimo]
    return max(lista, key=peso, default=None)


def pesados_memoria(procs, protegido=None, eu=None, n=3):
    eu = os.getpid() if eu is None else eu
    nome_jogo = procs[protegido].nome if protegido in procs else None
    lista = [p for p in procs.values() if p.pid not in (eu, protegido) and p.nome != nome_jogo]
    return sorted(lista, key=lambda p: -p.rss)[:n]


# processos do próprio Wine, que não são o jogo
WINE_SISTEMA = {'explorer.exe', 'services.exe', 'winedevice.exe', 'plugplay.exe', 'svchost.exe', 'rpcss.exe',
                'conhost.exe', 'start.exe', 'tabtip.exe', 'rundll32.exe', 'wineboot.exe', 'winemenubuilder',
                'steam.exe', 'steamwebhelper', 'epicgameslaunc', 'easyanticheat', 'crashreportcl'}


def detectar_jogo(procs, eu=None, uid=UID, so_jogos=False):
    """(pid, é jogo de verdade): Minecraft (java), jogo da Steam (filho do reaper), jogo do Wine (.exe,
    pelo Lutris, Heroic ou Bottles) ou o maior uso de CPU."""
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
    exe = [p for p in meus if (p.nome.lower().endswith('.exe') or p.cmd.split(' ', 1)[0].lower().endswith('.exe'))
           and p.nome.lower() not in WINE_SISTEMA]
    if exe:
        return max(exe, key=lambda p: p.cpu).pid, True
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
                 pausa=PAUSA, retoma=RETOMA, segundos=SEGUNDOS, maximo=MAX_PAUSADOS, nice=baixar_prioridade):
        self.sinal, self.confere, self.arquivo, self.maximo, self.nice = sinal, confere, arquivo, maximo, nice
        self.morno = Sustentado(lambda t: t >= pausa - 4, segundos)
        self.priorizados = {}   # pid -> inicio de quem já teve a prioridade reduzida
        self.quente = Sustentado(lambda t: t >= pausa, segundos)
        self.frio = Sustentado(lambda t: t <= retoma, segundos)
        self.pausados = {}   # pid -> (nome, inicio)
        self.nunca = frozenset()
        self.retoma = retoma
        self.media = {}      # (pid, inicio) -> % de CPU suavizado entre as leituras
        self.desde = {}      # pid -> quando foi pausado (hora do relógio), para a tela
        self.motivo = {}     # pid -> por que foi pausado, para a tela
        self.voltou = {}     # nome -> quando foi retomado da última vez
        self.vaivem = {}     # nome -> quantas vezes voltou a ser pausado logo depois de retomar

    def ajustar(self, pausa, retoma):
        self.retoma = retoma
        self.quente.condicao = lambda t: t >= pausa
        self.frio.condicao = lambda t: t <= retoma
        self.morno.condicao = lambda t: t >= pausa - 4
        self.morno.zerar()
        self.quente.zerar()
        self.frio.zerar()

    def suavizar(self, procs):
        """Média móvel do % de CPU: quem só deu um pico não vira o alvo."""
        antes, self.media = self.media, {}
        for p in procs.values():
            if p.cpu or (p.pid, p.inicio) in antes:
                v = antes.get((p.pid, p.inicio))
                self.media[(p.pid, p.inicio)] = p.cpu if v is None else v * 0.5 + p.cpu * 0.5

    def peso(self, p):
        return self.media.get((p.pid, p.inicio), p.cpu)

    def limite_retomar(self, nome):
        """Quem já voltou a ser pausado logo depois de retomar só volta mais frio: 3° a menos por vez (até 9°)."""
        return self.retoma - 3 * min(self.vaivem.get(nome, 0), 3)

    def salvar(self):
        if self.arquivo:
            os.makedirs(os.path.dirname(self.arquivo), exist_ok=True)
            with open(self.arquivo, 'w') as f:
                json.dump({str(k): v for k, v in self.pausados.items()}, f)

    def pausar(self, p, motivo='calor'):
        if p.pid in self.pausados or len(self.pausados) >= self.maximo or not self.confere(p.pid, p.inicio):
            return False
        try:
            self.sinal(p.pid, signal.SIGSTOP)
        except OSError:
            return False
        self.pausados[p.pid] = (p.nome, p.inicio)
        self.desde[p.pid], self.motivo[p.pid] = time.time(), motivo
        voltou = self.voltou.get(p.nome)
        self.vaivem[p.nome] = self.vaivem.get(p.nome, 0) + 1 if voltou and time.monotonic() - voltou < 120 else 0
        self.salvar()
        return True

    def retomar(self, pid):
        nome, inicio = self.pausados.pop(pid)
        self.desde.pop(pid, None)
        self.motivo.pop(pid, None)
        self.voltou[nome] = time.monotonic()
        if self.confere(pid, inicio):
            try:
                self.sinal(pid, signal.SIGCONT)
            except OSError:
                pass
        self.salvar()
        return nome

    def retomar_todos(self):
        return [(pid, self.retomar(pid)) for pid in list(self.pausados)]

    def baixar(self, procs, protegido=None, eu=None):
        """Etapa gentil, antes da pausa: a aba de navegador que mais pesa vai para a fila de trás (nice 10).
        Não congela nada, não precisa de foco e nunca repete o mesmo processo."""
        lista = [p for p in candidatos(procs, protegido, eu, nunca=self.nunca)
                 if eh_navegador(p) and self.priorizados.get(p.pid) != p.inicio and self.peso(p) >= CPU_MIN]
        alvo = max(lista, key=self.peso, default=None)
        if alvo is None:
            return None
        self.priorizados[alvo.pid] = alvo.inicio   # marca mesmo se falhar: não insiste
        try:
            self.nice(alvo.pid, NICE_NAVEGADOR)
        except OSError:
            return None
        return alvo

    def limpar(self, procs):
        """Esquece quem morreu ou foi retomado por fora."""
        for pid, inicio in list(self.priorizados.items()):
            if pid not in procs or procs[pid].inicio != inicio:
                del self.priorizados[pid]
        for pid, (nome, inicio) in list(self.pausados.items()):
            p = procs.get(pid)
            if p is None or p.inicio != inicio or p.estado not in 'Tt':
                del self.pausados[pid]
                self.desde.pop(pid, None)
                self.motivo.pop(pid, None)
                self.salvar()

    def passo(self, temp, procs, agora, protegido=None, eu=None, pausar_ok=True, foco=None):
        """Um ciclo: devolve [('pausou'|'retomou'|'baixou', pid, nome)]. `foco` é uma função que diz o pid da janela
        em uso; só é chamada na hora de pausar, que é rara."""
        self.limpar(procs)
        self.suavizar(procs)
        quente, frio = self.quente.alimentar(temp, agora), self.frio.alimentar(temp, agora)
        eventos = []
        if self.morno.alimentar(temp, agora):
            alvo = self.baixar(procs, protegido, eu)
            if alvo:
                eventos.append(('baixou', alvo.pid, alvo.nome))
                self.morno.zerar()   # o próximo (se houver) só depois de mais 10s
        if quente and pausar_ok and len(self.pausados) < self.maximo:
            alvo = escolher_alvo(procs, protegido, eu, nunca=self.nunca, foco=foco() if callable(foco) else foco,
                                 peso=self.peso)
            if alvo and self.pausar(alvo):
                eventos.append(('pausou', alvo.pid, alvo.nome))
                self.quente.zerar()   # o próximo só depois de mais 10s de calor
        elif frio and self.pausados:
            # um por vez, na ordem em que foram pausados: soltar todos juntos esquentava tudo de novo
            pid = next((pid for pid, (nome, _) in self.pausados.items() if temp <= self.limite_retomar(nome)), None)
            if pid is not None:
                eventos.append(('retomou', pid, self.retomar(pid)))
                self.frio.zerar()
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
    padrao = {'modo': 'Normal', 'janela_grafico': 5, 'contramedidas': False, 'contramedidas_jogo': True,
              'ordem': list(CARTOES), 'minimizados': list(CARTOES), 'limites': {}, 'tema': 'sistema', 'destaque': 'pessego', 'detalhes': False,
              'segundo_plano': True, 'avisou_segundo_plano': False, 'bandeja': True,
              'animacoes': 'completas', 'transicao': 'deslizar', 'periodo_logs': 'Desde que ligou',
              'energia': False, 'perfil': 'auto', 'detalhes_heroi': False,
              'grafico_gpu': True, 'grafico_eventos': True, 'turbo_jogo': False, 'modo_jogo': None, 'som_jogo': True, 'tamanhos': {},
              'nunca_pausar': [], 'aviso_bateria': True, 'aviso_componentes': True, 'aviso_loop': True, 'ocultos': [],
              'navegacao': 'lateral', 'lateral_aberta': False, 'densidade': 'confortavel',
              'gaveta': False, 'subaba': 'hoje'}
    try:
        with open(CONFIG) as f:
            padrao.update(json.load(f))
    except (OSError, ValueError):
        pass
    # cartões novos (ou que sumiram) entram/saem sem perder a ordem escolhida
    ordem = [c for c in padrao['ordem'] if c in CARTOES]
    for c in CARTOES:   # cartão novo entra na posição padrão dele
        if c not in ordem:
            ordem.insert(min(CARTOES.index(c), len(ordem)), c)
    padrao['ordem'] = ordem
    padrao['minimizados'] = [c for c in padrao['minimizados'] if c in CARTOES]
    padrao['ocultos'] = [c for c in padrao['ocultos'] if c in CARTOES]
    padrao['limites'] = {k: int(padrao['limites'].get(k, v[0])) for k, v in LIMITES.items()}
    padrao['modo'] = APELIDOS_MODO.get(padrao['modo'], padrao['modo'])   # Normal e Gráfico viraram o Principal
    if padrao['modo_jogo'] not in MODOS_JOGO:   # a chave Turbo virou um seletor de modos
        padrao['modo_jogo'] = 'desempenho' if padrao['turbo_jogo'] else 'nenhum'
    return padrao


def salvar_config(config):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, 'w') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def com_icone(titulo_, tamanho=22):
    """O ícone do app ao lado do título no cabeçalho: cada app com a sua cara."""
    caixa = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
    caixa.append(Gtk.Image(icon_name=APP_ID, pixel_size=tamanho))
    caixa.append(titulo_)
    return caixa


def modo_valido(modo):
    return APELIDOS_MODO.get(modo, modo)


class Grafico(Gtk.DrawingArea):
    cor = (0.89, 0.55, 0.35)
    faixas = (RETOMA, PAUSA)   # a linha muda de cor: fresca até 'retoma', destaque no meio, vermelha passando de 'pausa'

    def __init__(self, historico, pontos=PONTOS, altura=90, linhas=(LIMITE,), horas=None, extra=None):
        super().__init__()
        self.historico, self.pontos, self.linhas, self.horas = historico, pontos, linhas, horas
        self.extra, self.mostrar_extra = extra, False   # segunda linha (GPU), alinhada pela direita
        self.intervalo, self.agrupar = INTERVALO, 1     # segundos entre pontos; nas 24 h junta de 5 em 5 minutos
        self.marcas, self.foto = [], None              # eventos [(hora, cor)] e o retrato quando congelado
        self.simples = False                           # sem linhas, média, vale e marcas: só as faixas e a curva
        self.mouse = None
        self.set_content_height(altura)
        self.set_draw_func(self.desenhar)
        movimento = Gtk.EventControllerMotion()
        movimento.connect('motion', lambda _c, x, _y: self.passar(x))
        movimento.connect('leave', lambda *_: self.passar(None))
        self.add_controller(movimento)

    def passar(self, x):
        self.mouse = x
        self.queue_draw()

    def desenhar(self, area, cr, largura, altura):
        # fundo com cantos arredondados, que também recorta a curva
        r = min(12, altura / 4)
        cr.new_sub_path()
        cr.arc(largura - r, r, r, -math.pi / 2, 0)
        cr.arc(largura - r, altura - r, r, 0, math.pi / 2)
        cr.arc(r, altura - r, r, math.pi / 2, math.pi)
        cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.045)
        cr.fill_preserve()
        cr.clip()

        def y(v):
            return altura - (max(30, min(95, v)) - 30) / 65 * altura

        grande = altura > 150
        pausa = self.faixas[1]
        if grande:   # três faixas com nome: dá para ler o gráfico sem saber o que os graus significam
            for baixo, alto, cor, nome in ((30, pausa - 8, COR_FRIO, 'Normal'), (pausa - 8, pausa, self.cor, 'Quente'),
                                           (pausa, 95, COR_QUENTE, 'Muito quente')):
                cr.set_source_rgba(*cor, 0.07)
                cr.rectangle(0, y(alto), largura, y(baixo) - y(alto))
                cr.fill()
                if not self.simples:   # com as linhas de limite à mostra, os nomes ficariam em cima dos graus
                    continue
                cr.select_font_face('Cantarell', 0, 1)
                cr.set_font_size(11)
                cr.set_source_rgba(*cor, 0.9)
                cr.move_to(10, y(alto) + 15)
                cr.show_text(nome)
            cr.select_font_face('Cantarell', 0, 0)

        # linhas de referência (limite e afins)
        linhas = [] if self.simples else sorted(set(self.linhas), reverse=True)
        cores = [(0.88, 0.11, 0.14), (0.96, 0.45, 0.1), (0.9, 0.65, 0.04)]
        cr.set_font_size(11)
        x_texto, y_anterior = 8, None
        cr.set_line_width(1)
        for i, v in enumerate(linhas):
            cr.set_source_rgba(*cores[min(i, 2)], 0.38)
            cr.set_dash([2, 5])
            cr.move_to(0, y(v)); cr.line_to(largura, y(v)); cr.stroke()
            if altura > 150:
                # rótulos muito próximos vão um ao lado do outro
                x_texto = x_texto + 40 if y_anterior is not None and y(v) - y_anterior < 14 else 8
                cr.set_source_rgba(*cores[min(i, 2)], 0.75)
                cr.move_to(x_texto, y(v) - 4); cr.show_text(f'{v}°')
                y_anterior = y(v)
        cr.set_dash([])
        if grande:   # grade discreta a cada 10°, com o valor na direita (some perto das linhas de referência)
            cr.set_font_size(10)
            for v in (() if self.simples else (40, 50, 60, 70, 80, 90)):
                if any(abs(v - r) < 3 for r in linhas):
                    continue
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.07)
                cr.set_line_width(1)
                cr.move_to(0, y(v)); cr.line_to(largura, y(v)); cr.stroke()
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.45)
                rotulo = f'{v}°'
                cr.move_to(largura - cr.text_extents(rotulo).x_advance - 8, y(v) - 3); cr.show_text(rotulo)

        if self.foto:
            pontos, horas, extra = self.foto
        else:
            pontos, horas, extra = self.dados()
        if len(pontos) < 2:
            return
        margem = 96 if grande and self.simples else 0   # os nomes das faixas não ficam embaixo da curva
        passo = (largura - margem) / (self.pontos - 1)
        x0 = largura - passo * (len(pontos) - 1)
        x_fim = x0 + (len(pontos) - 1) * passo
        if grande and self.simples:
            cr.set_font_size(11)
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.8)
            antes = f'há {round((self.pontos - 1) * self.intervalo / 60)} min'
            cr.move_to(margem, altura - 6); cr.show_text(antes)
            cr.move_to(largura - cr.text_extents('agora').x_advance - 10, altura - 6); cr.show_text('agora')
        if grande and horas and not self.simples:   # horas de relógio embaixo: de 15 s em 15 s no gráfico de 1 min, de 1 min no de 5...
            total = (self.pontos - 1) * self.intervalo
            degrau = 15 if total <= 60 else 60 if total <= 300 else 180 if total <= 900 else 600 if total <= 3600 else 3 * 3600
            t_fim = horas[-1]
            t = (t_fim // degrau) * degrau
            cr.set_font_size(10)
            while t > t_fim - total:
                mx = x_fim - (t_fim - t) / self.intervalo * passo
                rotulo = time.strftime('%H:%M:%S' if degrau < 60 else '%H:%M', time.localtime(t))
                w = cr.text_extents(rotulo).x_advance
                if 4 <= mx - w / 2 and mx + w / 2 <= largura - 4:
                    cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
                    cr.move_to(mx, altura - 16); cr.line_to(mx, altura - 12); cr.stroke()
                    cr.set_source_rgba(0.5, 0.5, 0.5, 0.6)
                    cr.move_to(mx - w / 2, altura - 3); cr.show_text(rotulo)
                t -= degrau

        # marcas dos eventos (freio, pausas, alertas): traço vertical discreto e um ponto em cima
        t_fim = horas[-1] if horas else time.time()
        for quando, cor, *_ in ([] if self.simples else self.marcas):
            mx = x_fim - (t_fim - quando) / self.intervalo * passo
            if 0 <= mx <= largura:
                cr.set_source_rgba(*cor, 0.13)
                cr.set_line_width(1)
                cr.move_to(mx, 12); cr.line_to(mx, altura); cr.stroke()
                cr.set_source_rgba(*cor, 0.9)
                cr.arc(mx, 8, 3, 0, 2 * math.pi); cr.fill()

        cr.set_line_join(1)   # cairo.LINE_JOIN_ROUND
        cr.set_line_cap(1)    # cairo.LINE_CAP_ROUND
        if self.mostrar_extra and not self.simples and len(extra) >= 2:
            gx0 = largura - passo * (len(extra) - 1)
            cr.set_line_width(1.5)
            cr.set_source_rgba(*COR_GPU, 0.75)
            self.tracar(cr, [(gx0 + i * passo, y(v)) for i, v in enumerate(extra)], grande)
            cr.stroke()

        def degrade(alfa):
            def parada(t):
                return max(0, min(1, (t - 30) / 65))
            retoma, pausa = self.faixas
            g = cairo.LinearGradient(0, altura, 0, 0)
            for off, c in ((0, COR_FRIO), (parada(retoma), COR_FRIO), (parada(retoma + 3), self.cor),
                           (parada(pausa - 2), self.cor), (parada(pausa), COR_QUENTE), (1, COR_QUENTE)):
                g.add_color_stop_rgba(off, *c, alfa)
            return g

        xy = [(x0 + i * passo, y(v)) for i, v in enumerate(pontos)]
        # preenchimento: a cor da faixa embaixo da linha, sumindo até o chão
        cr.push_group()
        self.tracar(cr, xy, grande)
        cr.line_to(x_fim, altura)
        cr.line_to(x0, altura)
        cr.close_path()
        cr.set_source(degrade(0.30 if grande else 0.18))
        cr.fill()
        cr.pop_group_to_source()
        sumir = cairo.LinearGradient(0, min(p[1] for p in xy), 0, altura)
        sumir.add_color_stop_rgba(0, 0, 0, 0, 1)
        sumir.add_color_stop_rgba(1, 0, 0, 0, 0.05)
        cr.mask(sumir)
        cr.set_line_width(3.5 if self.simples else 2.5 if self.pontos <= PONTOS else 2.1)
        cr.set_source(degrade(1))
        self.tracar(cr, xy, grande)
        cr.stroke()
        if grande:
            if not self.simples:
                self.desenhar_extremos(cr, largura, pontos, x0, x_fim, passo, y)
            self.desenhar_agora(cr, largura, pontos, extra, x_fim, y)
        if self.mouse is not None:
            self.desenhar_dica(cr, largura, altura, pontos, x0, passo, y, horas, extra)

    @staticmethod
    def tracar(cr, xy, suave):
        """Caminho pelos pontos; no gráfico grande, curva de Catmull-Rom sem passar do pico nem do vale."""
        cr.move_to(*xy[0])
        if not suave or len(xy) < 3:
            for p in xy[1:]:
                cr.line_to(*p)
            return
        for i in range(len(xy) - 1):
            p0, p1, p2 = xy[max(i - 1, 0)], xy[i], xy[i + 1]
            p3 = xy[min(i + 2, len(xy) - 1)]
            baixo, alto = min(p1[1], p2[1]), max(p1[1], p2[1])
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, max(baixo, min(alto, p1[1] + (p2[1] - p0[1]) / 6)))
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, max(baixo, min(alto, p2[1] - (p3[1] - p1[1]) / 6)))
            cr.curve_to(*c1, *c2, *p2)

    def desenhar_agora(self, cr, largura, pontos, extra, x_fim, y):
        """O ponto de agora: brilho em volta e o valor numa etiqueta, com a GPU junto se estiver à mostra."""
        v = pontos[-1]
        cor = cor_temp(v)
        px, py = min(x_fim, largura - 6), y(v)
        cr.set_source_rgba(*cor, 0.18)
        cr.arc(px, py, 10, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgba(*cor, 1)
        cr.arc(px, py, 4.5, 0, 2 * math.pi); cr.fill()
        texto = f'{v}°' + (f'  GPU {extra[-1]}°' if self.mostrar_extra and not self.simples and extra else '')
        cr.select_font_face('Cantarell', 0, 1)
        cr.set_font_size(12)
        ext = cr.text_extents(texto)
        w, h = ext.x_advance + 16, 22
        bx, by = px - w - 16, max(4, py - h / 2)
        arredondado(cr, bx, by, w, h, h / 2)
        cr.set_source_rgba(*cor, 0.92)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 1)
        cr.move_to(bx + 8, by + h / 2 - ext.height / 2 - ext.y_bearing)
        cr.show_text(texto)

    def desenhar_extremos(self, cr, largura, pontos, x0, x_fim, passo, y):
        """Linha tracejada da média e o valor no pico e no vale da janela."""
        media = sum(pontos) / len(pontos)
        cr.set_source_rgba(*self.cor, 0.4)
        cr.set_line_width(1)
        cr.set_dash([1, 5])
        cr.move_to(x0, y(media)); cr.line_to(x_fim, y(media)); cr.stroke()
        cr.set_dash([])
        cr.select_font_face('Cantarell', 0, 1)
        cr.set_font_size(10)
        cr.move_to(max(x0, 0) + 8, y(media) - 4)
        cr.show_text(f'média {round(media)}°')
        alto, baixo = max(pontos), min(pontos)
        if alto == baixo:
            return
        for v, acima in ((alto, True), (baixo, False)):
            i = len(pontos) - 1 - pontos[::-1].index(v)   # a ocorrência mais recente
            px, py = x0 + i * passo, y(v)
            cor = COR_QUENTE if acima and v >= self.faixas[1] else self.cor if acima else COR_FRIO
            cr.set_source_rgba(*cor, 1)
            cr.arc(px, py, 3.5, 0, 2 * math.pi); cr.fill()
            rotulo = f'{"máx" if acima else "mín"} {v}°'
            w = cr.text_extents(rotulo).x_advance
            cr.move_to(min(max(px - w / 2, 4), largura - w - 4), py - 8 if acima else py + 16)
            cr.show_text(rotulo)

    def dados(self):
        n = self.pontos * self.agrupar
        pontos = list(self.historico)[-n:]
        horas = list(self.horas)[-len(pontos):] if self.horas else []
        extra = list(self.extra)[-n:] if self.extra is not None else []
        if self.agrupar > 1:
            k = self.agrupar
            pontos = juntar(pontos, k, lambda c: round(sum(c) / len(c)))
            horas = juntar(horas, k, lambda c: c[-1])
            extra = juntar(extra, k, lambda c: round(sum(c) / len(c)))
        return pontos, horas, extra

    def congelar(self, sim):
        self.foto = self.dados() if sim else None
        self.queue_draw()

    def salvar(self, caminho, titulo, largura=1400, altura=560, escuro=True):
        """Desenha o gráfico numa imagem PNG com um título em cima."""
        sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, largura, altura + 56)
        cr = cairo.Context(sup)
        fundo, texto = ((0.14, 0.13, 0.12), (1, 1, 1)) if escuro else ((0.98, 0.97, 0.96), (0.1, 0.1, 0.1))
        cr.set_source_rgb(*fundo)
        cr.paint()
        cr.select_font_face('Cantarell', 0, 1)
        cr.set_font_size(20)
        cr.set_source_rgb(*texto)
        cr.move_to(20, 36)
        cr.show_text(titulo)
        cr.translate(16, 56)
        mouse, self.mouse = self.mouse, None
        self.desenhar(self, cr, largura - 32, altura - 16)
        self.mouse = mouse
        sup.write_to_png(caminho)

    def desenhar_dica(self, cr, largura, altura, pontos, x0, passo, y, horas, extra):
        """Linha, ponto e balão com temperatura x hora no ponto mais perto do mouse."""
        i = max(0, min(len(pontos) - 1, round((self.mouse - x0) / passo)))
        px, v = x0 + i * passo, pontos[i]
        quando = horas[i] if len(horas) == len(pontos) else time.time() - (len(pontos) - 1 - i) * self.intervalo

        cr.set_source_rgba(0.5, 0.5, 0.5, 0.55)
        cr.set_line_width(1)
        cr.set_dash([3, 3])
        cr.move_to(px, 0); cr.line_to(px, altura); cr.stroke()
        cr.set_dash([])
        cr.arc(px, y(v), 4.5, 0, 2 * math.pi)
        cr.set_source_rgba(*self.cor, 1)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(2)
        cr.stroke()

        j = i - (len(pontos) - len(extra))
        gpu = f'  ·  GPU {extra[j]}°C' if self.mostrar_extra and not self.simples and 0 <= j < len(extra) else ''
        perto = min(self.marcas, key=lambda m: abs(m[0] - quando), default=None)
        fato = f'  ·  {perto[2][:40]}' if not self.simples and perto and len(perto) > 2 and abs(perto[0] - quando) <= self.intervalo * 1.5 else ''
        texto = f'{v}°C{gpu}  ·  {time.strftime("%H:%M:%S", time.localtime(quando))}{fato}'
        cr.select_font_face('Cantarell', 0, 1)
        cr.set_font_size(12)
        ext = cr.text_extents(texto)
        w, h = ext.width + 18, 24
        bx = min(max(px - w / 2, 4), largura - w - 4)
        by = y(v) - h - 10 if y(v) - h - 10 >= 4 else min(y(v) + 10, altura - h - 4)
        r = 8
        cr.new_sub_path()
        cr.arc(bx + w - r, by + r, r, -math.pi / 2, 0)
        cr.arc(bx + w - r, by + h - r, r, 0, math.pi / 2)
        cr.arc(bx + r, by + h - r, r, math.pi / 2, math.pi)
        cr.arc(bx + r, by + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.12, 0.11, 0.10, 0.92)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.move_to(bx + 9 - ext.x_bearing, by + h / 2 - ext.height / 2 - ext.y_bearing)
        cr.show_text(texto)


def arredondado(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def cor_texto(widget):
    return widget.get_color() if hasattr(widget, 'get_color') else widget.get_style_context().get_color()


def cor_temp(v):
    """Verde até a retomada, destaque no meio, vermelho da pausa para cima (igual à linha do gráfico)."""
    retoma, pausa = Grafico.faixas
    return COR_QUENTE if v >= pausa else Grafico.cor if v > retoma else COR_FRIO


def cor_evento(texto):
    """Classe de cor de um evento do guarda.log: pausa vermelha, retomada verde, freio e alerta âmbar."""
    t = texto.lower()
    if 'retom' in t or 'removido' in t or 'aliviado' in t:
        return 'frio'
    if 'paus' in t or 'parada' in t:
        return 'quente'
    return 'morno' if any(x in t for x in ('alerta', 'throttle', 'freio', 'memória', 'soneca')) else None


class AnelTermico(Gtk.Overlay):
    """O rosto dentro de um arco que enche e muda de cor com a temperatura; o risco marca onde pausa."""
    FRIO, CHEIO = 30, 100   # °C nas duas pontas do arco

    def __init__(self, rosto):
        super().__init__(valign=Gtk.Align.CENTER)
        self.temp, self.pausa = None, PAUSA
        self.area = Gtk.DrawingArea(content_width=62, content_height=62)
        self.area.set_draw_func(self.desenhar)
        self.set_child(self.area)
        rosto.set_halign(Gtk.Align.CENTER)
        self.add_overlay(rosto)

    def mostrar(self, temp, pausa):
        """Sem animação de propósito: cada quadro redesenha a janela inteira."""
        if temp == self.temp and pausa == self.pausa:
            return
        self.temp, self.pausa = temp, pausa
        self.area.queue_draw()

    def desenhar(self, area, cr, w, h):
        cx, cy, raio = w / 2, h / 2, min(w, h) / 2 - 4
        inicio, volta = math.pi * 0.75, math.pi * 1.5
        texto = cor_texto(area)
        cr.set_line_width(5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.10)
        cr.arc(cx, cy, raio, inicio, inicio + volta)
        cr.stroke()
        fracao = 0 if self.temp is None else max(0.0, min(1.0, (self.temp - self.FRIO) / (self.CHEIO - self.FRIO)))
        if fracao:
            cr.set_source_rgb(*cor_temp(self.temp))
            cr.arc(cx, cy, raio, inicio, inicio + volta * fracao)
            cr.stroke()
        marca = inicio + volta * (self.pausa - self.FRIO) / (self.CHEIO - self.FRIO)
        cr.set_line_width(2)
        cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.45)
        for i, r in enumerate((raio - 3.5, raio + 3.5)):
            (cr.line_to if i else cr.move_to)(cx + r * math.cos(marca), cy + r * math.sin(marca))
        cr.stroke()


class UsoProgramas(Gtk.Box):
    """Quem está usando o processador, com nome: três linhas e o total."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add_css_class('cartao')
        titulo = Gtk.Label(label='Quem está usando o processador', xalign=0)
        titulo.add_css_class('titulo')
        self.append(titulo)
        self.linhas = []
        for _ in range(3):
            linha = Gtk.Box(spacing=12, visible=False)
            nome = Gtk.Label(xalign=0, width_chars=16, max_width_chars=16, ellipsize=Pango.EllipsizeMode.END)
            barra = Gtk.LevelBar(min_value=0, max_value=100, hexpand=True, valign=Gtk.Align.CENTER)
            barra.add_css_class('fina')
            for n in ('low', 'high', 'full'):
                barra.remove_offset_value(n)
            valor = Gtk.Label(xalign=1, width_chars=5)
            valor.add_css_class('chip-valor')
            for w in (nome, barra, valor):
                linha.append(w)
            self.append(linha)
            self.linhas.append((linha, nome, barra, valor))
        self.rodape = Gtk.Label(label='Medindo…', xalign=0, wrap=True)
        self.rodape.add_css_class('suave')
        self.append(self.rodape)

    def mostrar(self, topo, total):
        for i, (linha, nome, barra, valor) in enumerate(self.linhas):
            linha.set_visible(i < len(topo))
            if i < len(topo):
                nome.set_label(topo[i][0])
                barra.set_value(min(100, topo[i][1]))
                valor.set_label(f'{topo[i][1]:.0f}%')
        self.rodape.set_label('Medindo…' if not total else f'{total:.0f}% do processador em uso' if topo
                              else f'Nada pesando agora ({total:.0f}% em uso)')


class FaixaDia(Gtk.DrawingArea):
    """O dia em 48 pedacinhos de meia hora, pintados pelo máximo de cada um; o de agora tem contorno."""

    def __init__(self):
        super().__init__(has_tooltip=True)
        self.faixa, self.atual = [None] * 48, None
        self.set_content_height(34)
        self.set_draw_func(self.desenhar)
        self.connect('query-tooltip', self.dica)

    def dica(self, _w, x, _y, _teclado, tooltip):
        i = max(0, min(47, int(x / (self.get_width() / 48))))
        inicio, fim = f'{i // 2:02d}:{i % 2 * 30:02d}', f'{(i + 1) // 2 % 24:02d}:{(i + 1) % 2 * 30:02d}'
        v = self.faixa[i]
        tooltip.set_text(f'{inicio}–{fim}: máxima de {v}°C' if v is not None else f'{inicio}–{fim}: sem leitura')
        return True

    def desenhar(self, area, cr, largura, altura):
        w, texto = largura / 48, cor_texto(self)
        for i, v in enumerate(self.faixa):
            if v is None:
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.12)
            else:
                cr.set_source_rgba(*cor_temp(v), 0.85)
            arredondado(cr, i * w + 0.75, 1, w - 1.5, 16, 3)
            cr.fill()
            if i == self.atual:
                arredondado(cr, i * w + 0.25, 0.5, w - 0.5, 17, 3.5)
                cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.8)
                cr.set_line_width(1.5)
                cr.stroke()
        cr.select_font_face('Cantarell', 0, 0)
        cr.set_font_size(10)
        cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.55)
        for h in (0, 6, 12, 18, 24):
            rotulo = f'{h}h'
            ext = cr.text_extents(rotulo)
            cr.move_to(min(max(h * 2 * w - ext.width / 2, 0), largura - ext.width), altura - 2)
            cr.show_text(rotulo)


class ZonasCPU(Gtk.DrawingArea):
    """Prévia dos limites no popover: as faixas de cor da CPU de 30 a 95°C e onde cada coisa acontece."""

    def __init__(self):
        super().__init__()
        self.lim, self.freio = {}, True
        self.set_content_height(58)
        self.set_draw_func(self.desenhar)

    def desenhar(self, area, cr, largura, altura):
        if not self.lim:
            return
        texto = cor_texto(self)

        def x(v):
            return (max(30, min(95, v)) - 30) / 65 * largura
        pausa = self.lim['pausa']
        for de, ate, cor in ((30, pausa - 8, COR_FRIO), (pausa - 8, pausa, (0.85, 0.58, 0.25)), (pausa, 95, COR_QUENTE)):
            cr.set_source_rgba(*cor, 0.75)
            cr.rectangle(x(de), 2, x(ate) - x(de), 10)
            cr.fill()
        marcas = [(self.lim['retoma'], 'retoma'), (pausa, 'pausa'), (self.lim['limite'], 'limite')]
        if self.freio:
            marcas.insert(1, (pausa - 4, 'freio'))
        cr.select_font_face('Cantarell', 0, 1)
        cr.set_font_size(10)
        fim_da_linha = [-99, -99, -99]   # onde termina o último rótulo de cada linha: o próximo vai na primeira que couber
        for v, nome in sorted(marcas):
            cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.9)
            cr.rectangle(x(v) - 1, 0, 2, 14)
            cr.fill()
            rotulo = f'{nome} {v}°'
            w = cr.text_extents(rotulo).x_advance
            esquerda = min(max(x(v) - w / 2, 0), largura - w)
            linha = next((i for i, fim in enumerate(fim_da_linha) if esquerda >= fim + 6), len(fim_da_linha) - 1)
            fim_da_linha[linha] = esquerda + w
            cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.7)
            cr.move_to(esquerda, 27 + linha * 13)
            cr.show_text(rotulo)


class MarcasBarra(Gtk.DrawingArea):
    """Tracinhos por cima da barra do herói: onde retoma (verde) e onde pausa (vermelho)."""

    def __init__(self):
        super().__init__(can_target=False)
        self.marcas = ()
        self.set_draw_func(self.desenhar)

    def desenhar(self, area, cr, largura, altura):
        for v, cor in self.marcas:
            x = round((max(30, min(95, v)) - 30) / 65 * largura)
            cr.set_source_rgba(*cor, 0.9)
            arredondado(cr, x - 1, 0, 2.5, altura, 1.2)
            cr.fill()


class GraficoSemana(Gtk.DrawingArea):
    """Uma barra por dia: a altura é o pico, a parte cheia de dentro é a média. Hoje é a última."""

    def __init__(self):
        super().__init__(has_tooltip=True)
        self.dias = []   # [(dia, pico, média, dica)], do mais antigo até hoje; pico None = sem dados
        self.foco = None
        self.set_content_height(110)
        self.set_draw_func(self.desenhar)
        self.connect('query-tooltip', self.dica)
        movimento = Gtk.EventControllerMotion()
        movimento.connect('motion', lambda _c, x, _y: self.focar(x))
        movimento.connect('leave', lambda *_: self.focar(None))
        self.add_controller(movimento)

    def focar(self, x):
        i = None if x is None or not self.dias else max(0, min(len(self.dias) - 1, int(x / (self.get_width() / len(self.dias)))))
        if i != self.foco:   # só redesenha quando muda de barra
            self.foco = i
            self.queue_draw()

    def dica(self, _w, x, _y, _teclado, tooltip):
        if not self.dias:
            return False
        i = max(0, min(len(self.dias) - 1, int(x / (self.get_width() / len(self.dias)))))
        tooltip.set_text(self.dias[i][3])
        return True

    def desenhar(self, area, cr, largura, altura):
        if not self.dias:
            return
        n, base, topo = len(self.dias), altura - 18, 16   # espaço do dia embaixo e do número em cima
        coluna = largura / n
        w = min(28, coluna * 0.55)
        texto = cor_texto(self)

        def y(v):
            return base - (max(30, min(95, v)) - 30) / 65 * (base - topo)

        cr.select_font_face('Cantarell', 0, 0)
        cr.set_font_size(10)
        retoma, pausa = Grafico.faixas
        cr.set_source_rgba(*COR_QUENTE, 0.4)
        cr.set_line_width(1)
        cr.set_dash([3, 3])
        cr.move_to(0, y(pausa)); cr.line_to(largura, y(pausa)); cr.stroke()
        cr.set_dash([])
        if self.foco is not None:
            arredondado(cr, coluna * self.foco + 2, 0, coluna - 4, altura, 10)
            cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.06)
            cr.fill()
        for i, (dia, pico, media, _) in enumerate(self.dias):
            cx, hoje = coluna * (i + 0.5), i == n - 1 or i == self.foco
            cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.9 if hoje else 0.55)
            ext = cr.text_extents(dia)
            cr.move_to(cx - ext.width / 2 - ext.x_bearing, altura - 4)
            cr.show_text(dia)
            if pico is None:
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
                arredondado(cr, cx - w / 2, base - 3, w, 3, 1.5)
                cr.fill()
                continue
            cor = cor_temp(pico)
            arredondado(cr, cx - w / 2, y(pico), w, base - y(pico), 7)
            cr.set_source_rgba(*cor, 0.45 if hoje else 0.28)
            cr.fill()
            if media is not None:
                arredondado(cr, cx - w / 2 + 3, y(media), w - 6, base - y(media), 5)
                cr.set_source_rgba(*cor, 1 if hoje else 0.8)
                cr.fill()
            valor = f'{pico}°'
            ext = cr.text_extents(valor)
            cr.set_source_rgba(texto.red, texto.green, texto.blue, 0.9 if hoje else 0.6)
            cr.move_to(cx - ext.width / 2 - ext.x_bearing, y(pico) - 4)
            cr.show_text(valor)


class Janela(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=NOME, icon_name=APP_ID)
        self.config = ler_config()
        pares = carregar_historico()
        self.historico = deque((t for t, _ in pares), maxlen=HISTORICO)
        self.horas = deque((h for _, h in pares), maxlen=HISTORICO)
        self.bandeja = None
        self.tlp = configuracao_tlp()
        self.freio = Freio()
        self.energia_ok = os.access(AJUDANTE, os.X_OK)
        epp, maximo, hw = cpu_agora()
        # como o TLP deixa: ele não limita a frequência deste processador, então um limite achado aqui
        # é sobra do freio de uma execução anterior (fechada à força) e não entra na base
        self.base_cpu = (epp or 'default', None, gpu_agora())
        self.sobra_freio = maximo < hw
        self.energia_aplicada, self.tomada_antes, self.ultimo_tick = None, None, time.monotonic()
        self.mostrado = None          # número que está na tela (para a contagem animada)
        self.animando = 0
        self.diario, self.ticks = Diario(HOJE, SEMANA), 0
        self.semana_lida, self.semana = None, {}
        self.soneca_ate, self.soneca_hora = None, ''
        self.saindo, self.segurando = False, False
        self.estado_tema, self.estado_antes, self.pulsando = 'frio', None, 0
        self.animacoes_cartoes, self.rolagens = [], {}
        aplicar_tema(self.config['tema'], self.config['destaque'])
        self.minimo, self.maximo = None, None
        self.leitor, self.procs, self.varreu = LeitorProcs(), {}, False
        self.contra = Contramedidas(arquivo=ESTADO)
        # distrações pausadas à mão no modo Jogo: guardadas à parte, o resfriamento não as retoma sozinho
        self.distracoes = Contramedidas(arquivo=ESTADO_DISTRACOES, maximo=6)
        # apps travados em loop pausados pela notificação: só voltam à mão (ou quando o app fecha)
        self.travados = Contramedidas(arquivo=ESTADO_TRAVADOS, maximo=6)
        self.contra.nunca = frozenset(self.config['nunca_pausar'])
        self.leitor_loop, self.em_loop = LeitorProcs(), {}
        self.bat_avisos, self.bat_antes = set(), None
        self.comp_quente = {c: Sustentado(lambda t, c=c: t >= self.lim[c], 30) for c in ('gpu', 'nvme')}
        self.avisou_comp = set()
        self.gpus = deque(maxlen=HISTORICO)
        resumo = carregar_resumo()
        self.r_cpu = deque((c for c, _, _ in resumo), maxlen=RESUMO_MAX)
        self.r_gpu = deque((g for _, g, _ in resumo), maxlen=RESUMO_MAX)
        self.r_horas = deque((h for _, _, h in resumo), maxlen=RESUMO_MAX)
        self.sessao, self.mini, self.avisou_som, self.ultimo_arquivo = None, False, False, None
        self.linhas_distracao, self.chave_distracoes = [], None
        self.fps, self.uso_gpu = None, None
        self.detalhes_pausados = []
        self.lim = self.config['limites']
        self.mem_baixa = Sustentado(lambda m: m[0] < MEM_MIN or m[1] >= PSI_MAX, MEM_SEGUNDOS)
        self.soneca_quente = Sustentado(lambda t: t >= self.lim['limite'], SEGUNDOS)
        self.energia_rodando, self.energia_pendente = None, False
        self.avisou_memoria, self.alvo_memoria = False, None
        self.protegido, self.jogo_auto, self.jogo_real, self.tentativas = None, True, False, 0
        self.opcoes_jogo, self.mexendo, self.ultimos_pausados = [None], False, None
        for pid, nome in retomar_esquecidos(ESTADO_TRAVADOS):
            registrar(f'retomou {nome} (pid {pid}), pausado por loop da última vez')
        for pid, nome in retomar_esquecidos(ESTADO_DISTRACOES):
            registrar(f'retomou {nome} (pid {pid}), uma distração que ficou pausada')
        for pid, nome in retomar_esquecidos():
            registrar(f'retomou {nome} (pid {pid}) que ficou pausado da última vez')

        self.botoes_detalhes = []
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        cabecalho = Adw.HeaderBar()
        self.titulo = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hhomogeneous=False)
        self.lbl_saudacao = Gtk.Label()
        self.lbl_saudacao.add_css_class('saudacao')
        self.titulo.add_named(self.lbl_saudacao, 'saudacao')
        self.titulo.add_named(self.seletor(), 'seletor')
        self.lbl_nome_modo = Gtk.Label()   # com a barra lateral, o topo mostra só o nome do modo
        self.lbl_nome_modo.add_css_class('saudacao')
        self.titulo.add_named(self.lbl_nome_modo, 'nome')
        self.titulo.set_visible_child_name(self.titulo_padrao())
        self.cabecalho = cabecalho
        cabecalho.set_title_widget(com_icone(self.titulo))
        # zzz da soneca: aparece só enquanto ela dura; clicar acaba com a soneca
        zzz = Gtk.Box(spacing=6)
        zzz.append(Gtk.Image.new_from_icon_name(ICONE_SONECA))
        self.lbl_soneca = Gtk.Label()
        zzz.append(self.lbl_soneca)
        self.btn_soneca = Gtk.Button(child=zzz, visible=False, tooltip_text='Em soneca. Clique para acabar com a soneca',
                                     valign=Gtk.Align.CENTER)
        self.btn_soneca.add_css_class('flat')
        self.btn_soneca.add_css_class('soneca')
        self.btn_soneca.connect('clicked', lambda *_: self.soneca(0))
        cabecalho.pack_start(self.btn_soneca)
        cabecalho.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', tooltip_text='Menu', menu_model=self.menu()))
        self.btn_limites = Gtk.MenuButton(icon_name='preferences-system-symbolic', tooltip_text='Ajustar limites (Ctrl+,)',
                                          popover=self.popover_limites())
        cabecalho.pack_end(self.btn_limites)
        self.btn_aparencia = Gtk.MenuButton(icon_name='color-select-symbolic', tooltip_text='Aparência (Ctrl+Shift+A)',
                                            popover=self.popover_aparencia())
        cabecalho.pack_end(self.btn_aparencia)
        contra, energia = self.controles()   # antes um rodapé fixo; agora dois ícones que abrem as chaves
        self.btn_energia = Gtk.MenuButton(icon_name='power-profile-balanced-symbolic', popover=Gtk.Popover(child=energia))
        self.btn_contra = Gtk.MenuButton(icon_name='security-high-symbolic', popover=Gtk.Popover(child=contra))
        for b in (self.btn_energia, self.btn_contra):
            b.add_css_class('btn-cabecalho')
            cabecalho.pack_start(b)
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

        # não homogênea: cada modo tem a própria largura mínima (senão todos herdam a do Gráfico)
        self.pilha = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               hhomogeneous=False, vhomogeneous=False, interpolate_size=True)
        self.pilha.add_named(self.pagina_principal(), 'Normal')
        self.pilha.add_named(self.pagina_jogo(), 'Jogo')
        self.pilha.add_named(self.pagina_logs(), 'Logs')
        corpo = Gtk.Box(vexpand=True)
        self.revela_lateral = Gtk.Revealer(child=self.barra_lateral(), reveal_child=self.config['navegacao'] == 'lateral',
                                           transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT)
        corpo.append(self.revela_lateral)
        self.pilha.set_hexpand(True)
        corpo.append(self.pilha)
        caixa.append(corpo)
        self.aplicar_densidade()
        self.toasts = Adw.ToastOverlay(child=caixa)   # avisos rápidos de confirmação, embaixo
        self.set_content(self.toasts)

        self.connect('close-request', self.fechar)
        self.acoes()
        self.mostrar_detalhes(self.config['detalhes'])
        teclas = Gtk.EventControllerKey()
        teclas.connect('key-pressed', self.tecla)
        self.add_controller(teclas)
        self.atualizar()
        modo = self.config['modo'] if self.config['modo'] in MODOS else 'Normal'
        self.botoes_modo[modo].set_active(True)
        self.aplicar_limites()
        self.aplicar_animacoes()
        self.ligar_bandeja(self.config['bandeja'])
        GLib.timeout_add_seconds(INTERVALO, self.atualizar)
        if self.energia_ok and (self.config['energia'] or self.sobra_freio):
            self.energia_aplicada = 'inicio'   # força: aplica o modo escolhido ou tira a sobra do freio
            self.aplicar_energia(forcar=True)

    @staticmethod
    def rotulo(texto, css):
        lbl = Gtk.Label(label=texto, xalign=0, wrap=True)
        lbl.add_css_class(css)
        return lbl

    @staticmethod
    def margens(**extra):
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                       **{'spacing': 10, 'margin_top': 12, 'margin_bottom': 12, 'margin_start': 14, 'margin_end': 14, **extra})

    @staticmethod
    def cartao(titulo=None, icone=None, **extra):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, **extra)
        caixa.add_css_class('cartao')
        if titulo:
            topo = Gtk.Box(spacing=8)
            if icone:
                img = Gtk.Image.new_from_icon_name(icone)
                img.add_css_class('titulo')
                topo.append(img)
            topo.append(Janela.rotulo(titulo, 'titulo'))
            caixa.append(topo)
        return caixa


    # region Menu, atalhos e segundo plano

    def menu(self):
        menu = Gio.Menu()   # tema e cor de destaque moram no popover de Aparência
        contra = Gio.Menu()
        contra.append('Soneca de 30 min', 'win.soneca(30)')
        contra.append('Soneca de 1 h', 'win.soneca(60)')
        contra.append('Acabar com a soneca', 'win.soneca(0)')
        contra.append('Retomar processos pausados', 'win.retomar')
        menu.append_section('Contramedidas', contra)
        animacoes = Gio.Menu()
        nivel = Gio.Menu()
        for chave, (nome, _) in ANIMACOES.items():
            nivel.append(nome, f'win.animacoes::{chave}')
        animacoes.append_section('Intensidade', nivel)
        transicao = Gio.Menu()
        for chave, (nome, _) in TRANSICOES.items():
            transicao.append(nome, f'win.transicao::{chave}')
        animacoes.append_section('Troca de modo', transicao)
        aparencia = Gio.Menu()
        aparencia.append('Mostrar detalhes técnicos', 'win.detalhes')
        aparencia.append_submenu('Animações', animacoes)
        menu.append_section(None, aparencia)
        avisos = Gio.Menu()
        avisos.append('Bateria baixa e carga em 80%', 'win.aviso_bateria')
        avisos.append('GPU e SSD quentes', 'win.aviso_componentes')
        avisos.append('Apps travados em loop', 'win.aviso_loop')
        menu.append_section('Avisos', avisos)
        geral = Gio.Menu()
        geral.append('Mostrar na barra de tarefas', 'win.bandeja')
        geral.append('Continuar em segundo plano ao fechar', 'win.segundo_plano')
        geral.append('Iniciar com o sistema', 'win.iniciar')
        menu.append_section(None, geral)
        fim = Gio.Menu()
        fim.append('Atalhos de teclado', 'win.atalhos')
        fim.append('Sair de vez', 'win.sair')
        menu.append_section(None, fim)
        return menu

    def acoes(self):
        def acao(nome, funcao, tipo=None):
            a = Gio.SimpleAction.new(nome, GLib.VariantType.new(tipo) if tipo else None)
            a.connect('activate', funcao)
            self.add_action(a)

        def estado(nome, valor, funcao):
            tipo = GLib.VariantType.new('s') if isinstance(valor, str) else None
            a = Gio.SimpleAction.new_stateful(nome, tipo, GLib.Variant('s' if tipo else 'b', valor))
            a.connect('change-state', funcao)
            self.add_action(a)

        acao('modo', lambda _a, v: self.botoes_modo[modo_valido(v.get_string())].set_active(True), 's')
        acao('gaveta', lambda *_: self.atalho_gaveta())
        acao('limites', lambda *_: self.btn_limites.popup())
        acao('congelar', lambda *_: self.modo == 'Normal' and self.btn_congelar.set_active(not self.btn_congelar.get_active()))
        acao('salvar_grafico', lambda *_: self.modo == 'Normal' and self.salvar_grafico())
        acao('abrir_imagem', self.abrir_imagem)
        acao('exportar', lambda *_: self.modo == 'Normal' and self.exportar_csv())
        acao('buscar', self.buscar_logs)
        acao('copiar_logs', lambda *_: self.modo == 'Logs' and self.copiar_logs())
        acao('mini', lambda *_: self.modo == 'Jogo' and self.btn_mini.set_active(not self.btn_mini.get_active()))
        acao('nova_sessao', lambda *_: self.modo == 'Jogo' and self.nova_sessao(avisar=True))
        acao('soneca', lambda _a, v: self.soneca(v.get_int32()), 'i')
        acao('retomar_pid', lambda _a, v: self.retomar_um(None, v.get_int32()), 'i')
        acao('nunca', lambda _a, v: self.nunca_pausar(v.get_string()[1:], v.get_string()[0] == '+'), 's')
        acao('retomar', lambda *_: self.retomar_tudo('pelo menu', travados=True) or self.atualizar_telas())
        acao('atalhos', lambda *_: self.janela_atalhos())
        acao('fechar', lambda *_: self.close())
        acao('sair', lambda *_: self.sair())
        estado('detalhes', self.config['detalhes'], self.detalhes_mudou)
        estado('tema', self.config['tema'], self.tema_mudou)
        estado('destaque', self.config['destaque'], self.tema_mudou)
        estado('segundo_plano', self.config['segundo_plano'], self.segundo_plano_mudou)
        estado('iniciar', os.path.exists(AUTOSTART), self.iniciar_mudou)
        estado('bandeja', self.config['bandeja'], self.bandeja_mudou)
        estado('animacoes', self.config['animacoes'], self.animacoes_mudou)
        estado('transicao', self.config['transicao'], self.animacoes_mudou)
        estado('navegacao', self.config['navegacao'], self.aparencia_mudou)
        estado('densidade', self.config['densidade'], self.aparencia_mudou)
        acao('lateral', lambda *_: self.alternar_lateral())
        acao('aparencia', lambda *_: self.btn_aparencia.popup())
        for nome in ('aviso_bateria', 'aviso_componentes', 'aviso_loop'):
            estado(nome, self.config[nome], self.aviso_mudou)

    def atalho_gaveta(self):
        if self.modo != 'Normal':
            return
        if not self.config['detalhes']:   # pedir a gaveta é pedir os detalhes
            self.lookup_action('detalhes').change_state(GLib.Variant('b', True))
            self.abrir_gaveta(True)
        else:
            self.abrir_gaveta(not self.revela_gaveta.get_reveal_child())

    def aviso_mudou(self, a, valor):
        a.set_state(valor)
        self.config[a.get_name()] = valor.get_boolean()
        salvar_config(self.config)

    def tecla(self, _c, tecla, _codigo, _mod):
        """Esc desfaz o que estiver aberto: modo mini, a gaveta de detalhes ou a busca nos logs."""
        if tecla != Gdk.KEY_Escape:
            return False
        if self.mini:
            self.btn_mini.set_active(False)
        elif self.modo == 'Normal' and self.revela_gaveta.get_reveal_child():
            self.abrir_gaveta(False)
        elif self.modo == 'Logs' and self.busca_logs.get_text():
            self.busca_logs.set_text('')
        else:
            return False
        return True

    def tema_mudou(self, a, valor):
        a.set_state(valor)
        self.config[a.get_name()] = valor.get_string()
        salvar_config(self.config)
        self.repintar_tema()

    def repintar_tema(self):
        aplicar_tema(self.config['tema'], self.config['destaque'], self.estado_tema)
        self.grafico_g.queue_draw()

    def segundo_plano_mudou(self, a, valor):
        a.set_state(valor)
        self.config['segundo_plano'] = valor.get_boolean()
        salvar_config(self.config)

    def animacoes_mudou(self, a, valor):
        a.set_state(valor)
        self.config[a.get_name()] = valor.get_string()
        salvar_config(self.config)
        self.aplicar_animacoes()

    def duracao_animacoes(self):
        """ms das animações; 'Seguir o sistema' respeita o 'reduzir animações' do GNOME."""
        duracao_ms = ANIMACOES.get(self.config['animacoes'], ANIMACOES['completas'])[1]
        if duracao_ms is None:
            fonte = Gio.SettingsSchemaSource.get_default()   # schema ausente derruba o processo, então confere antes
            ligadas = (not fonte or not fonte.lookup('org.gnome.desktop.interface', True)
                       or Gio.Settings.new('org.gnome.desktop.interface').get_boolean('enable-animations'))
            duracao_ms = ANIMACOES['suaves'][1] if ligadas else 0
        return duracao_ms

    def aplicar_animacoes(self):
        duracao_ms = self.duracao_animacoes()
        Gtk.Settings.get_default().set_property('gtk-enable-animations', duracao_ms > 0)
        self.pilha.set_transition_type(TRANSICOES.get(self.config['transicao'], TRANSICOES['deslizar'])[1]
                                       if duracao_ms else Gtk.StackTransitionType.NONE)
        self.pilha.set_transition_duration(duracao_ms)
        self.revela_gaveta.set_transition_duration(int(duracao_ms * 0.8))
        self.subabas.set_transition_duration(int(duracao_ms * 0.6))
        for r in list(self.nomes_modo.values()) + list(self.nomes_lado.values()):
            r.set_transition_duration(int(duracao_ms * 0.55))
        self.revela_lateral.set_transition_duration(int(duracao_ms * 0.7))

    def mostrar_temperatura(self, cpu):
        """Atualiza o número grande; em 'Completas' ele conta até o valor novo em ~0,4 s."""
        antes, self.animando = self.mostrado, self.animando + 1
        self.mostrado = cpu
        # 1 grau de diferença (o caso comum) não anima: cada quadro redesenha a janela inteira
        if (cpu is None or antes is None or abs(cpu - antes) <= 1 or self.config['animacoes'] != 'completas'
                or not self.get_visible()):
            self.pintar_temperatura(cpu)
            return
        geracao, passos = self.animando, min(abs(cpu - antes), 6)   # um quadro por grau, no máximo 6

        def passo(i=[0]):
            if geracao != self.animando:   # chegou um valor mais novo: este para
                return False
            i[0] += 1
            self.pintar_temperatura(round(antes + (cpu - antes) * i[0] / passos))
            return i[0] < passos
        GLib.timeout_add(60, passo)

    def pintar_temperatura(self, cpu):
        texto = f'{cpu}°C' if cpu is not None else '--°C'
        for lbl in (self.lbl_cpu, self.lbl_cpu_j):
            lbl.set_label(texto)
        self.lbl_lado_temp.set_label(texto.replace('C', ''))

    def bandeja_mudou(self, a, valor):
        a.set_state(valor)
        self.config['bandeja'] = valor.get_boolean()
        salvar_config(self.config)
        self.ligar_bandeja(self.config['bandeja'])

    def iniciar_mudou(self, a, valor):
        a.set_state(valor)
        iniciar_com_sistema(valor.get_boolean(), AUTOSTART)

    def janela_atalhos(self):
        grupos = ''
        for titulo, itens in ATALHOS:
            atalhos = ''.join(f'<child><object class="GtkShortcutsShortcut"><property name="title">{escape(t)}</property>'
                              f'<property name="accelerator">{escape(tecla)}</property></object></child>'
                              for _, tecla, t in itens)
            grupos += (f'<child><object class="GtkShortcutsGroup"><property name="title">{escape(titulo)}</property>'
                       f'{atalhos}</object></child>')
        xml = ('<interface><object class="GtkShortcutsWindow" id="atalhos"><property name="modal">1</property>'
               f'<child><object class="GtkShortcutsSection"><property name="section-name">geral</property>{grupos}'
               '</object></child></object></interface>')
        janela = Gtk.Builder.new_from_string(xml, -1).get_object('atalhos')
        janela.set_transient_for(self)
        janela.present()
        return janela

    def soneca(self, minutos):
        if minutos <= 0:
            self.soneca_ate = None
        else:
            self.retomar_tudo('soneca das contramedidas')
            self.freio.soltar()
            self.aplicar_energia()
            self.contra.quente.zerar()
            self.soneca_ate = time.monotonic() + minutos * 60
            self.soneca_hora = time.strftime('%H:%M', time.localtime(time.time() + minutos * 60))
            registrar(f'soneca das contramedidas até {self.soneca_hora}')
        self.escrever_agora()
        self.atualizar_telas()

    def em_soneca(self):
        if self.soneca_ate and time.monotonic() >= self.soneca_ate:
            self.soneca_ate = None
            self.notificar('contramedidas', 'Soneca acabou', 'As contramedidas automáticas voltaram a funcionar.')
        elif self.soneca_ate and self.soneca_quente.alimentar(self.cpu, time.monotonic()):
            # soneca não é desligar a segurança: passou do limite vermelho por 10 s, as contramedidas voltam
            self.soneca_ate = None
            registrar(f'ALERTA soneca cancelada: CPU a {self.cpu}°C')
            self.notificar('contramedidas', f'Soneca cancelada: CPU a {self.cpu}°C',
                           f'Passou do limite de {self.lim["limite"]}°C, então as contramedidas voltaram antes da hora.',
                           urgente=True)
        return self.soneca_ate is not None

    def fechar(self, *_):
        if self.config['segundo_plano'] and not self.saindo:
            self.esconder()
            if not self.config['avisou_segundo_plano']:
                self.notificar('segundo-plano', f'O {NOME} continua rodando',
                               'As contramedidas seguem ativas. Abra pelo dock para ver de novo, ou use "Sair de vez" no menu.')
                self.config['avisou_segundo_plano'] = True
                salvar_config(self.config)
            return True
        self.encerrar()
        return False

    def esconder(self):
        self.set_visible(False)
        if not self.segurando:
            self.get_application().hold()
            self.segurando = True

    def saudar(self):
        """Ao abrir a janela: 'Boa noite, Aaron 👋' no cabeçalho, depois volta o seletor de modos."""
        nome = (GLib.get_real_name() or GLib.get_user_name()).split()[0]
        nome = GLib.get_user_name() if nome in ('', 'Unknown') else nome
        hora = time.localtime().tm_hour
        periodo = 'Bom dia' if 5 <= hora < 12 else 'Boa tarde' if 12 <= hora < 18 else 'Boa noite'
        self.lbl_saudacao.set_label(f'{periodo}, {nome.capitalize()} 👋')
        self.titulo.set_visible_child_name('saudacao')
        if getattr(self, 'id_saudacao', None):
            GLib.source_remove(self.id_saudacao)

        def voltar():
            self.id_saudacao = None
            self.titulo.set_visible_child_name(self.titulo_padrao())
            return False
        self.id_saudacao = GLib.timeout_add(3500, voltar)

    def mostrar(self):
        self.saudar()
        if self.segurando:
            self.get_application().release()
            self.segurando = False
        self.procs = self.leitor.ler()   # escondida, a varredura pode ter ficado parada
        self.atualizar_telas()
        self.present()
        if self.modo == 'Logs':
            self.carregar_logs()

    def sair(self):
        self.saindo = True
        self.encerrar()
        app = self.get_application()
        if self.segurando:
            app.release()
            self.segurando = False
        app.quit()

    # endregion

    # region Limites

    def popover_limites(self):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=10, margin_bottom=10,
                        margin_start=10, margin_end=10, width_request=300)
        self.spins = {}
        for grupo, chaves in GRUPOS_LIMITES:
            caixa.append(self.rotulo(grupo, 'titulo'))
            if not self.spins:
                self.zonas = ZonasCPU()
                self.zonas.freio = self.energia_ok
                caixa.append(self.zonas)
            for chave in chaves:
                self.linha_limite(caixa, chave)
        self.lbl_limites = self.rotulo('', 'suave')
        self.lbl_limites.set_max_width_chars(44)   # rótulo com quebra pede a largura natural: sem isso o popover estica
        caixa.append(self.lbl_limites)
        padrao = Gtk.Button(label='Restaurar padrão', halign=Gtk.Align.END)
        padrao.add_css_class('flat')
        padrao.connect('clicked', self.limites_padrao)
        caixa.append(padrao)
        caixa.append(Gtk.Separator())
        caixa.append(self.rotulo('Nunca pausar', 'titulo'))
        self.caixa_nunca = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        caixa.append(self.caixa_nunca)
        self.preencher_nunca()
        return Gtk.Popover(child=caixa)

    def linha_limite(self, caixa, chave):
        _, minimo, maximo, titulo, explicacao = LIMITES[chave]
        linha = Gtk.Box(spacing=10)
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        textos.append(Gtk.Label(label=titulo, xalign=0))
        textos.append(self.rotulo(explicacao, 'suave'))
        linha.append(textos)
        spin = Gtk.SpinButton.new_with_range(minimo, maximo, 1)
        spin.set_valign(Gtk.Align.CENTER)
        spin.set_value(self.lim[chave])
        spin.connect('value-changed', self.limite_mudou, chave)
        linha.append(spin)
        caixa.append(linha)
        self.spins[chave] = spin

    def preencher_nunca(self):
        while (filho := self.caixa_nunca.get_first_child()):
            self.caixa_nunca.remove(filho)
        if not self.config['nunca_pausar']:
            vazio = self.rotulo('Ninguém por enquanto. Use o escudo no cartão "Maior uso de CPU".', 'suave')
            vazio.set_max_width_chars(44)
            self.caixa_nunca.append(vazio)
        for nome in sorted(self.config['nunca_pausar'], key=str.lower):
            linha = Gtk.Box(spacing=8)
            linha.append(Gtk.Image.new_from_icon_name('security-high-symbolic'))
            linha.append(Gtk.Label(label=nome, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            tirar = Gtk.Button(icon_name='list-remove-symbolic', tooltip_text=f'Deixar {nome} ser pausado de novo')
            tirar.add_css_class('flat')
            tirar.add_css_class('circular')
            tirar.connect('clicked', lambda _b, n=nome: self.nunca_pausar(n, False))
            linha.append(tirar)
            self.caixa_nunca.append(linha)

    def nunca_pausar(self, nome, sim):
        lista = self.config['nunca_pausar']
        if sim and nome not in lista:
            lista.append(nome)
        elif not sim and nome in lista:
            lista.remove(nome)
        salvar_config(self.config)
        self.contra.nunca = frozenset(lista)
        if sim:   # se já estava pausado, volta agora
            for pid, (n, _) in list(self.contra.pausados.items()):
                if n == nome:
                    self.contra.retomar(pid)
                    registrar(f'retomou {nome} (pid {pid}): entrou no "nunca pausar"')
        self.preencher_nunca()
        self.avisar(f'{nome} nunca será pausado' if sim else f'{nome} pode voltar a ser pausado', 'Desfazer',
                    f"win.nunca::{'-' if sim else '+'}{nome}")
        if hasattr(self, 'modo'):
            self.atualizar_telas()

    def limite_mudou(self, spin, chave):
        if self.mexendo:
            return
        self.lim[chave] = int(spin.get_value())
        # retomar precisa ficar abaixo de pausar, senão pausa e retoma no mesmo instante
        if chave == 'pausa' and self.lim['retoma'] > self.lim['pausa'] - 4:
            self.lim['retoma'] = self.lim['pausa'] - 4
        elif chave == 'retoma' and self.lim['pausa'] < self.lim['retoma'] + 4:
            self.lim['pausa'] = self.lim['retoma'] + 4
        self.aplicar_limites()

    def limites_padrao(self, *_):
        self.lim.update({k: v[0] for k, v in LIMITES.items()})
        self.aplicar_limites()

    def aplicar_limites(self):
        lim = self.lim
        self.mexendo = True
        for chave, spin in self.spins.items():
            spin.set_value(lim[chave])
        self.mexendo = False
        self.config['limites'] = lim
        salvar_config(self.config)
        self.contra.ajustar(lim['pausa'], lim['retoma'])
        self.freio.ajustar(lim['pausa'], lim['retoma'])
        self.mem_baixa.condicao = lambda m: m[0] < lim['memoria'] or m[1] >= PSI_MAX
        self.grafico_g.linhas = (80, lim['pausa'], lim['limite'])
        Grafico.faixas = (lim['retoma'], lim['pausa'])
        self.zonas.lim = dict(lim)
        self.zonas.queue_draw()
        self.lbl_limites.set_label(f'Cores: verde abaixo de {lim["pausa"] - 8}°C, âmbar até {lim["pausa"] - 1}°C, '
                                   f'vermelho a partir de {lim["pausa"]}°C. A guarda da sessão do Claude tem limites próprios.')
        if hasattr(self, 'modo'):
            self.atualizar_telas()

    # endregion

    # region Gaveta

    def aberto(self, chave):
        """A subaba está na tela: gaveta aberta e ela escolhida."""
        return self.revela_gaveta.get_reveal_child() and self.subabas.get_visible_child_name() == chave

    # endregion

    @staticmethod
    def chip(nome):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        caixa.add_css_class('chip')
        valor = Gtk.Label(label='--')
        valor.add_css_class('chip-valor')
        caixa.append(valor)
        rotulo = Gtk.Label(label=nome)
        rotulo.add_css_class('chip-nome')
        caixa.append(rotulo)
        return caixa, valor

    @staticmethod
    def pilula(texto='', estilo=None):
        lbl = Gtk.Label(label=texto, valign=Gtk.Align.CENTER)
        lbl.add_css_class('pilula')
        Janela.pintar(lbl, PILULAS, estilo)
        return lbl

    @staticmethod
    def pintar(widget, classes, nova):
        """Troca a classe de cor só se mudou: tirar e pôr a mesma classe força o GTK a recalcular o estilo."""
        if nova and widget.has_css_class(nova) and not any(widget.has_css_class(c) for c in classes if c != nova):
            return
        for c in classes:
            if c != nova:
                widget.remove_css_class(c)
        if nova:
            widget.add_css_class(nova)

    @staticmethod
    def linha_status(icone, texto):
        linha = Gtk.Box(spacing=10)
        linha.append(Gtk.Image.new_from_icon_name(icone))
        linha.append(Gtk.Label(label=texto, xalign=0, hexpand=True))
        pilula = Janela.pilula()
        linha.append(pilula)
        return linha, pilula

    def seletor(self):
        """Pílula com um botão por modo; o modo ativo mostra o nome, os outros só o ícone."""
        caixa = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        caixa.add_css_class('seletor')
        self.botoes_modo, self.nomes_modo, grupo = {}, {}, None
        for modo in MODOS:
            conteudo = Gtk.Box(spacing=0)
            conteudo.append(Gtk.Image.new_from_icon_name(ICONES_MODO[modo]))
            nome = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT, transition_duration=180,
                                child=Gtk.Label(label=NOMES_MODO[modo], margin_start=6))
            conteudo.append(nome)
            b = Gtk.ToggleButton(child=conteudo, group=grupo, tooltip_text=f'{NOMES_MODO[modo]} (Ctrl+{MODOS.index(modo) + 1})')
            grupo = grupo or b
            b.connect('toggled', self.modo_escolhido, modo)
            caixa.append(b)
            self.botoes_modo[modo], self.nomes_modo[modo] = b, nome
        return caixa

    # region Barra lateral e aparência

    def titulo_padrao(self):
        return 'nome' if self.config['navegacao'] == 'lateral' else 'seletor'

    def barra_lateral(self):
        """Navegação lateral: um botão por modo, selos de aviso e a temperatura sempre à vista."""
        lateral = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lateral.add_css_class('lateral')
        aberta = self.config['lateral_aberta']
        self.botoes_lado, self.nomes_lado, self.selos, grupo = {}, {}, {}, None
        for modo in MODOS:
            # folga em volta do ícone para o selo ficar no canto, sem tampar o desenho
            icone = Gtk.Overlay(child=Gtk.Image(icon_name=ICONES_MODO[modo], margin_end=7, margin_top=5))
            selo = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False, can_target=False)
            selo.add_css_class('selo')
            if modo == 'Jogo':
                selo.add_css_class('ponto')   # no Jogo o selo é um ponto: tem jogo rodando
            icone.add_overlay(selo)
            conteudo = Gtk.Box()
            conteudo.append(icone)
            nome = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT, reveal_child=aberta,
                                child=Gtk.Label(label=NOMES_MODO[modo], xalign=0, margin_start=6, margin_end=8))
            conteudo.append(nome)
            b = Gtk.ToggleButton(child=conteudo, group=grupo, tooltip_text=f'{NOMES_MODO[modo]} (Ctrl+{MODOS.index(modo) + 1})')
            b.add_css_class('modo')
            grupo = grupo or b
            b.connect('toggled', lambda bt, m=modo: bt.get_active() and self.botoes_modo[m].set_active(True))
            lateral.append(b)
            self.botoes_lado[modo], self.nomes_lado[modo], self.selos[modo] = b, nome, selo
        lateral.append(Gtk.Box(vexpand=True))
        self.lbl_lado_temp = Gtk.Label(label='--°', tooltip_text='Temperatura da CPU agora')
        self.lbl_lado_temp.add_css_class('lado-temp')
        lateral.append(self.lbl_lado_temp)
        recolher = Gtk.Button(icon_name='sidebar-show-symbolic', tooltip_text='Recolher / abrir a barra (F9)')
        recolher.add_css_class('flat')
        recolher.add_css_class('recolher')
        recolher.connect('clicked', lambda *_: self.alternar_lateral())
        lateral.append(recolher)
        return lateral

    def alternar_lateral(self):
        if self.config['navegacao'] != 'lateral':
            return
        self.config['lateral_aberta'] = aberta = not self.config['lateral_aberta']
        for r in self.nomes_lado.values():
            r.set_reveal_child(aberta)
        salvar_config(self.config)

    def popover_aparencia(self):
        """Tema e cor de destaque em bolinhas clicáveis, mais navegação e densidade."""
        caixa = self.margens(spacing=8, margin_top=10, margin_bottom=10, margin_start=10, margin_end=10)
        caixa.add_css_class('aparencia')
        curtos = {'sistema': 'Sistema', 'termica': 'Térmica'}

        def grade(titulo, opcoes, acao, colunas):
            caixa.append(self.rotulo(titulo, 'titulo'))
            g = Gtk.Grid(column_spacing=2, row_spacing=2, column_homogeneous=True)
            for i, (chave, (nome, _)) in enumerate(opcoes.items()):
                bolinha = Gtk.Box(halign=Gtk.Align.CENTER)
                bolinha.add_css_class('amostra')
                bolinha.add_css_class(f'amostra-{acao == "tema" and "tema" or "cor"}-{chave}')
                dentro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                dentro.append(bolinha)
                dentro.append(Gtk.Label(label=curtos.get(chave, nome), ellipsize=Pango.EllipsizeMode.END, max_width_chars=9))
                b = Gtk.ToggleButton(child=dentro, tooltip_text=nome, action_name=f'win.{acao}',
                                     action_target=GLib.Variant('s', chave))
                b.add_css_class('escolha')
                g.attach(b, i % colunas, i // colunas, 1, 1)
            caixa.append(g)

        grade('Tema', TEMAS, 'tema', 3)
        grade('Cor de destaque', DESTAQUES, 'destaque', 5)
        for titulo, opcoes, acao in (('Navegação', NAVEGACOES, 'navegacao'), ('Densidade', DENSIDADES, 'densidade')):
            caixa.append(self.rotulo(titulo, 'titulo'))
            linha = Gtk.Box(homogeneous=True)
            linha.add_css_class('linked')
            for chave, nome in opcoes.items():
                linha.append(Gtk.ToggleButton(label=nome, action_name=f'win.{acao}', action_target=GLib.Variant('s', chave)))
            caixa.append(linha)
        return Gtk.Popover(child=caixa)

    def aparencia_mudou(self, a, valor):
        a.set_state(valor)
        self.config[a.get_name()] = valor.get_string()
        salvar_config(self.config)
        if a.get_name() == 'densidade':
            self.aplicar_densidade()
            return
        self.revela_lateral.set_reveal_child(self.config['navegacao'] == 'lateral' and not self.mini)
        if self.titulo.get_visible_child_name() != 'saudacao':
            self.titulo.set_visible_child_name(self.titulo_padrao())

    def aplicar_densidade(self):
        (self.add_css_class if self.config['densidade'] == 'compacta' else self.remove_css_class)('compacta')

    def rolagem(self, modo, rolada):
        """Registra a rolagem do modo: o cabeçalho ganha uma linha só quando o conteúdo está rolado."""
        adj = rolada.get_vadjustment()
        self.rolagens[modo] = adj
        adj.connect('value-changed', lambda *_: self.sombra_cabecalho())
        return rolada

    def sombra_cabecalho(self):
        adj = self.rolagens.get(getattr(self, 'modo', None))
        (self.cabecalho.add_css_class if adj and adj.get_value() > 0 else self.cabecalho.remove_css_class)('rolado')


    def pulsar(self):
        """Três piscadas no fundo do herói quando a CPU entra na faixa quente."""
        if self.pulsando or not self.duracao_animacoes():
            return
        self.pulsando = 6

        def piscar():
            self.pulsando -= 1
            for caixa in (self.caixa_heroi, self.heroi_j):
                (caixa.add_css_class if self.pulsando % 2 else caixa.remove_css_class)('pulso')
            return self.pulsando > 0
        GLib.timeout_add(450, piscar)

    # region Páginas


    def humor(self, cpu):
        """Rostinho que esquenta junto com a CPU, com o motivo para o tooltip."""
        lim = self.lim
        if cpu is None:
            return '😶', 'sem leitura do sensor'
        if cpu >= lim['limite']:
            return '🥵', f'fervendo: passou do limite de {lim["limite"]}°C'
        if cpu >= lim['pausa']:
            return '🥵', f'quente: acima de {lim["pausa"]}°C, as contramedidas agem'
        if cpu >= lim['pausa'] - 6:
            return '😓', 'suando: está esquentando'
        if cpu > lim['retoma']:
            return '🙂', 'bem, morna'
        return '😊', 'tranquila e fresca'

    def tendencia(self):
        """Compara os últimos 15 s com os 15 s anteriores; None quando está estável."""
        h = self.historico
        if len(h) < 10:
            return None
        ultimos, antes = list(h)[-5:], list(h)[-10:-5]
        d = round(sum(ultimos) / 5 - sum(antes) / 5)
        return d if abs(d) >= 2 else None

    def pagina_principal(self):
        """O gráfico é a tela; o resto fica numa gaveta que só abre quando você quer."""
        pagina = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=6, margin_bottom=12,
                         margin_start=14, margin_end=14)

        # topo: temperatura, rosto, estado e a janela de tempo
        self.caixa_heroi = Gtk.Box(spacing=12)
        self.caixa_heroi.add_css_class('heroi')
        self.caixa_heroi.add_css_class('compacto')
        self.lbl_cpu = Gtk.Label(label='--°C', valign=Gtk.Align.CENTER)
        self.lbl_cpu.add_css_class('temp-principal')
        self.caixa_heroi.append(self.lbl_cpu)
        self.lbl_humor = Gtk.Label(label='😊', valign=Gtk.Align.CENTER)
        self.lbl_humor.add_css_class('humor-anel')
        self.anel = AnelTermico(self.lbl_humor)
        self.caixa_heroi.append(self.anel)
        estado = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER, hexpand=True)
        self.pil_cpu = self.pilula()
        self.pil_cpu.set_halign(Gtk.Align.START)
        estado.append(self.pil_cpu)
        self.lbl_situacao = Gtk.Label(xalign=0, wrap=True)
        self.lbl_situacao.add_css_class('situacao')
        self.lbl_explica = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
        self.lbl_explica.add_css_class('suave')
        estado.append(self.lbl_situacao)
        estado.append(self.lbl_explica)
        self.lbl_tendencia = Gtk.Label(xalign=0, visible=False)   # só aparece quando a temperatura está mudando
        self.lbl_tendencia.add_css_class('tendencia')
        self.lbl_tendencia_caixa = Gtk.Box()
        self.lbl_tendencia_caixa.append(self.lbl_tendencia)
        estado.append(self.lbl_tendencia_caixa)
        self.caixa_heroi.append(estado)
        janelas = Gtk.Box(valign=Gtk.Align.CENTER)
        janelas.add_css_class('linked')
        self.botoes_janela, grupo = {}, None
        for minutos, texto in JANELAS.items():
            b = Gtk.ToggleButton(label=texto, group=grupo)
            grupo = grupo or b
            b.connect('toggled', self.janela_escolhida, minutos)
            janelas.append(b)
            self.botoes_janela[minutos] = b
        self.caixa_heroi.append(janelas)
        self.janelas = janelas
        pagina.append(self.caixa_heroi)

        # o gráfico, com uma linha só de ferramentas embaixo
        cartao = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, vexpand=True)
        cartao.add_css_class('cartao')
        cartao.add_css_class('cartao-grafico')
        self.grafico_g = Grafico(self.historico, PONTOS * 5, 160, (80, 84, 86), self.horas, extra=self.gpus)
        self.grafico_g.set_vexpand(True)
        cartao.append(self.grafico_g)
        ferramentas = Gtk.Box(spacing=6)
        self.ferramentas = ferramentas
        cpu = Gtk.Label(label='● CPU')
        cpu.add_css_class('legenda-cpu')
        cpu.set_tooltip_text('A linha muda de cor: verde até a retomada, destaque no meio, vermelha passando da pausa')
        ferramentas.append(cpu)
        self.btn_gpu = Gtk.ToggleButton(label='● GPU', active=self.config['grafico_gpu'],
                                        tooltip_text='Mostrar a temperatura da GPU no mesmo gráfico')
        self.btn_gpu.add_css_class('legenda-gpu')
        self.btn_eventos = Gtk.ToggleButton(icon_name='find-location-symbolic', active=self.config['grafico_eventos'],
                                            tooltip_text='Marcar os eventos: laranja = freio, vermelho = pausa, '
                                                         'verde = retomada, amarelo = alerta')
        for b in (self.btn_gpu, self.btn_eventos):
            b.add_css_class('flat')
            b.connect('toggled', self.opcoes_grafico)
            ferramentas.append(b)
        ferramentas.append(Gtk.Box(hexpand=True))
        self.lbl_acima = self.pilula()
        self.lbl_acima.set_valign(Gtk.Align.CENTER)
        self.lbl_acima.set_tooltip_text('Quanto tempo da janela do gráfico ficou em 80°C ou mais')
        ferramentas.append(self.lbl_acima)
        self.pil_previsao = self.pilula()
        self.pil_previsao.set_valign(Gtk.Align.CENTER)
        self.pil_previsao.set_tooltip_text('Previsão pela inclinação do último minuto')
        ferramentas.append(self.pil_previsao)
        ferramentas.append(Gtk.Box(hexpand=True))
        self.pil_congelado = self.pilula('congelado', 'atencao')
        self.pil_congelado.set_visible(False)
        self.pil_congelado.set_valign(Gtk.Align.CENTER)
        ferramentas.append(self.pil_congelado)
        self.btn_congelar = Gtk.ToggleButton(icon_name='media-playback-pause-symbolic',
                                             tooltip_text='Congelar o gráfico para analisar (Ctrl+P)')
        self.btn_congelar.connect('toggled', self.congelar)
        salvar = Gtk.Button(icon_name='camera-photo-symbolic', tooltip_text='Salvar como imagem em Imagens/Sense8 (Ctrl+S)')
        salvar.connect('clicked', lambda *_: self.salvar_grafico())
        exportar = Gtk.Button(icon_name='document-save-symbolic',
                              tooltip_text='Exportar os últimos 15 min em CSV, em Documentos/Sense8 (Ctrl+Shift+E)')
        exportar.connect('clicked', lambda *_: self.exportar_csv())
        for b in (self.btn_congelar, salvar, exportar):
            b.add_css_class('flat')
            ferramentas.append(b)
        cartao.append(ferramentas)
        pagina.append(cartao)
        self.opcoes_grafico()
        minutos = self.config['janela_grafico'] if self.config['janela_grafico'] in JANELAS else 5
        self.botoes_janela[minutos].set_active(True)

        self.uso_principal = UsoProgramas()
        pagina.append(self.uso_principal)
        self.gaveta_principal = self.gaveta()
        pagina.append(self.gaveta_principal)
        pagina.append(self.botao_detalhes())
        return pagina

    def botao_detalhes(self):
        b = Gtk.Button(halign=Gtk.Align.CENTER, action_name='win.detalhes')
        b.add_css_class('flat')
        self.botoes_detalhes.append(b)
        return b

    def mostrar_detalhes(self, sim):
        """O padrão é o essencial; o técnico só aparece quando pedido."""
        for w in (self.janelas, self.ferramentas, self.gaveta_principal, self.pil_cpu, self.lbl_tendencia_caixa,
                  self.medidores_grade, self.pil_previsao_j):
            w.set_visible(sim)
        for w in (self.lbl_situacao, self.lbl_explica):
            w.set_visible(not sim)
        for b in self.botoes_detalhes:
            b.set_label('Esconder detalhes' if sim else 'Mostrar detalhes')
        self.grafico_g.simples = not sim
        minutos = self.config['janela_grafico'] if sim and self.config['janela_grafico'] in JANELAS else 5
        self.usar_janela(minutos)

    def detalhes_mudou(self, a, valor):
        a.set_state(valor)
        self.config['detalhes'] = valor.get_boolean()
        salvar_config(self.config)
        self.mostrar_detalhes(self.config['detalhes'])
        if self.config['detalhes'] and self.aberto('processos'):
            self.procs = self.leitor.ler()
        self.atualizar_telas()

    def gaveta(self):
        """Fechada: uma linha de texto e o ⓘ. Aberta: subabas com o resto."""
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        caixa.add_css_class('gaveta')
        cabeca = Gtk.Box(spacing=8)
        cabeca.add_css_class('cabeca')
        self.lbl_resumo = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.lbl_resumo.add_css_class('linha-resumo')
        cabeca.append(self.lbl_resumo)
        self.caixa_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=10, margin_bottom=10,
                                  margin_start=12, margin_end=12, width_request=320)
        pop = Gtk.Popover(child=self.caixa_info)
        pop.connect('show', lambda *_: self.preencher_info())
        self.btn_info = Gtk.MenuButton(icon_name='dialog-information-symbolic', popover=pop, valign=Gtk.Align.CENTER,
                                       tooltip_text='O que cada número quer dizer')
        self.btn_info.add_css_class('flat')
        self.btn_info.add_css_class('circular')
        cabeca.append(self.btn_info)
        self.seta_gaveta = Gtk.Image(icon_name='pan-up-symbolic')
        cabeca.append(self.seta_gaveta)
        cabeca.set_cursor(Gdk.Cursor.new_from_name('pointer'))
        clique = Gtk.GestureClick()
        clique.connect('released', lambda *_: self.abrir_gaveta(not self.revela_gaveta.get_reveal_child()))
        cabeca.add_controller(clique)
        caixa.append(cabeca)

        conteudo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.subabas = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vhomogeneous=False,
                                 interpolate_size=True, hhomogeneous=False)
        # no lugar do StackSwitcher: ele dá a todas a largura da maior e 7 abas alargavam a janela
        self.seletor_abas, self.botoes_aba = Gtk.Box(spacing=2, halign=Gtk.Align.START), {}
        self.seletor_abas.add_css_class('subabas')
        conteudo.append(self.seletor_abas)
        conteudo.append(self.subabas)
        self.revela_gaveta = Gtk.Revealer(child=conteudo, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        caixa.append(self.revela_gaveta)
        self.montar_subabas()
        self.subabas.set_visible_child_name(self.config['subaba'] if self.config['subaba'] in CARTOES else 'hoje')
        self.botoes_aba[self.subabas.get_visible_child_name()].set_active(True)
        self.subabas.connect('notify::visible-child-name', lambda *_: self.subaba_mudou())
        self.abrir_gaveta(self.config['gaveta'], guardar=False)
        return caixa

    def abrir_gaveta(self, aberta, guardar=True):
        self.revela_gaveta.set_reveal_child(aberta)
        self.seta_gaveta.set_from_icon_name('pan-down-symbolic' if aberta else 'pan-up-symbolic')
        if guardar:
            self.config['gaveta'] = aberta
            salvar_config(self.config)
            if aberta:
                self.subaba_mudou()

    def subaba_mudou(self):
        chave = self.subabas.get_visible_child_name()
        self.botoes_aba[chave].set_active(True)
        if chave != self.config['subaba']:
            self.config['subaba'] = chave
            salvar_config(self.config)
        if hasattr(self, 'modo') and self.aberto(chave):   # abriu: dados frescos na hora
            if chave in ('processos', 'guarda'):
                self.procs = self.leitor.ler()
            self.atualizar_telas()

    def aba(self, chave, titulo):
        corpo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        corpo.add_css_class('corpo-aba')
        rolar = Gtk.ScrolledWindow(child=corpo, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                   max_content_height=300)
        self.subabas.add_titled(rolar, chave, titulo)
        grupo = next(iter(self.botoes_aba.values()), None)
        botao = Gtk.ToggleButton(label=titulo, group=grupo, active=grupo is None)
        botao.connect('toggled', lambda b: b.get_active() and self.subabas.set_visible_child_name(chave))
        self.seletor_abas.append(botao)
        self.botoes_aba[chave] = botao
        return corpo

    def linha_resumo(self):
        """A linha da gaveta fechada: os números de relance, coloridos só quando pedem atenção."""
        cores = {'morno': '#d9933f', 'quente': '#d95f52'}

        def item(texto, cor=None):
            return f'<span foreground="{cores[cor]}">{texto}</span>' if cor in cores else texto
        partes = [item(f'GPU {self.gpu}°' if self.gpu is not None else 'GPU --', self.cor_componente(self.gpu, 'gpu')),
                  item(f'NVMe {self.nvme}°' if self.nvme is not None else 'NVMe --', self.cor_componente(self.nvme, 'nvme')),
                  item(f'RAM {self.ram:.0f}%', 'morno' if self.ram >= 100 - self.lim['memoria'] else None)]
        media_mhz, _ = frequencia()
        if media_mhz:
            partes.append(ghz(media_mhz))
        b = bateria() if _BAT else None
        if b:
            fora = b['status'] == 'Discharging'
            partes.append(item(f'{b["watts"]:.1f} W'.replace('.', ',') if fora else f'🔌 {b["carga"]}%',
                               ('quente' if b['carga'] <= BAT_AVISOS[-1] else 'morno' if faixa_w(b['watts']) >= 3 else None)
                               if fora else None))
        return '  ·  '.join(partes)

    def preencher_info(self):
        """O ⓘ: cada número com o que ele quer dizer agora. Informação extra só quando você pede."""
        while (filho := self.caixa_info.get_first_child()):
            self.caixa_info.remove(filho)

        def bloco(titulo, valor, texto):
            linha = Gtk.Box(spacing=8)
            linha.append(self.rotulo(titulo, 'info-titulo'))
            v = Gtk.Label(label=valor, hexpand=True, xalign=1)
            v.add_css_class('info-valor')
            linha.append(v)
            caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            caixa.append(linha)
            explica = self.rotulo(texto, 'suave')
            explica.set_max_width_chars(44)
            caixa.append(explica)
            self.caixa_info.append(caixa)

        total, uso = _mem
        bloco('GPU', f'{self.gpu}°C' if self.gpu is not None else '--',
              f'Placa de vídeo. Avisa se passar de {self.lim["gpu"]}°C por 30 s seguidos.')
        bloco('NVMe', f'{self.nvme}°C' if self.nvme is not None else '--',
              f'O SSD. Acima de {self.lim["nvme"]}°C por 30 s ele avisa; quente demais, ele fica mais lento para se proteger.')
        bloco('RAM', f'{self.ram:.0f}%', (f'{uso / 1048576:.1f} de {total / 1048576:.1f} GiB em uso. Com menos de '
                                          f'{self.lim["memoria"]}% livre o app avisa e sugere pausar o maior.').replace('.', ',', 2))
        media_mhz, topo_mhz = frequencia()
        if media_mhz:
            _, maximo, hw = cpu_agora()
            bloco('Frequência', ghz(media_mhz), f'Média dos {len(_FREQS)} núcleos; o mais rápido está em {ghz(topo_mhz)}. '
                  + ('Sem limite agora.' if maximo >= hw else f'Limitada a {ghz(maximo)} pelo freio ou pelo modo de energia.'))
        b = bateria() if _BAT else None
        if b and b['status'] == 'Discharging':
            _, nivel, exemplo, _ = FAIXAS_W[faixa_w(b['watts'])]
            resta = f' Nesse ritmo, faltam {b["restante"] // 3600}h{b["restante"] % 3600 // 60:02d}.' if b['restante'] else ''
            bloco('Bateria', f'{b["watts"]:.1f} W'.replace('.', ','),
                  f'Quanto o notebook puxa da bateria agora: nível {nivel.lower()}, o que costuma ser {exemplo}. '
                  f'Ocioso com a tela acesa fica entre 4 e 8 W; quanto menor, mais ela dura.{resta}')
        elif b:
            bloco('Bateria', f'{b["carga"]}%', 'Na tomada. Fora dela, aqui aparece o consumo em watts e quanto ainda dura.')

    def montar_subabas(self):
        hoje = self.aba('hoje', 'Hoje')
        chips = Gtk.Box(spacing=8, homogeneous=True)
        self.chips_hoje = {}
        for nome in ('pico', 'média', '≥80°C', 'pausas'):
            caixa, valor = self.chip(nome)
            self.chips_hoje[nome] = valor
            chips.append(caixa)
        hoje.append(chips)
        self.faixa_dia = FaixaDia()
        hoje.append(self.faixa_dia)
        self.lbl_hoje = self.rotulo('', 'suave')
        hoje.append(self.lbl_hoje)
        self.lbl_ontem = self.rotulo('', 'suave')
        hoje.append(self.lbl_ontem)

        semana = self.aba('semana', '7 dias')
        self.grafico_semana = GraficoSemana()
        semana.append(self.grafico_semana)
        self.lbl_semana = self.rotulo('', 'suave')
        semana.append(self.lbl_semana)

        bat = self.aba('bateria', 'Bateria')
        topo = Gtk.Box(spacing=10)
        self.icone_bateria = Gtk.Image(icon_name='battery-good-symbolic')
        topo.append(self.icone_bateria)
        self.barra_carga = Gtk.LevelBar(min_value=0, max_value=100, hexpand=True, valign=Gtk.Align.CENTER)
        self.barra_carga.add_css_class('fina')
        for n in ('low', 'high', 'full'):
            self.barra_carga.remove_offset_value(n)
        topo.append(self.barra_carga)
        bat.append(topo)
        chips = Gtk.Box(spacing=8, homogeneous=True)
        self.chips_bat = {}
        for nome in ('carga', 'consumo', 'restante', 'saúde'):
            caixa, valor = self.chip(nome)
            self.chips_bat[nome] = valor
            chips.append(caixa)
        bat.append(chips)
        self.lbl_bat = self.rotulo('', 'suave')
        self.lbl_tlp = self.rotulo('', 'suave')
        regua = Gtk.Box(spacing=10)
        regua.append(Gtk.Label(label='Consumo agora'))
        self.barra_w = Gtk.LevelBar(min_value=0, max_value=ESCALA_W, hexpand=True, valign=Gtk.Align.CENTER)
        self.barra_w.add_css_class('fina')
        for n in ('low', 'high', 'full'):
            self.barra_w.remove_offset_value(n)
        regua.append(self.barra_w)
        self.pil_w = self.pilula()
        regua.append(self.pil_w)
        self.linha_regua = regua
        bat.append(regua)
        tabela = Gtk.Grid(column_spacing=12, row_spacing=6, margin_top=6)
        for coluna, titulo in enumerate(('Faixa', 'Nível', 'O que costuma ser', 'Dura')):
            tabela.attach(self.rotulo(titulo, 'chip-nome'), coluna, 0, 1, 1)
        self.linhas_faixa, anterior = [], 0
        for i, (limite, nivel, exemplo, estilo) in enumerate(FAIXAS_W):
            faixa = Gtk.Label(label=f'{anterior}–{limite} W' if limite else f'+{anterior} W', xalign=0)
            faixa.add_css_class('hora')
            pil = self.pilula(nivel, estilo)
            pil.set_halign(Gtk.Align.START)
            texto = Gtk.Label(label=exemplo, xalign=0, wrap=True, hexpand=True)
            texto.add_css_class('suave')
            dura = Gtk.Label(xalign=1)
            dura.add_css_class('hora')
            for coluna, w in enumerate((faixa, pil, texto, dura)):
                tabela.attach(w, coluna, i + 1, 1, 1)
            self.linhas_faixa.append((faixa, texto, dura))
            anterior = limite
        explica = self.rotulo('"Dura" é quanto a bateria cheia aguenta naquela faixa, calculado com a capacidade real '
                              'dela hoje. O notebook ocioso com a tela acesa costuma ficar entre 4 e 8 W.', 'suave')
        caixa_ref = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6)
        for w in (self.lbl_bat, self.lbl_tlp, tabela, explica):
            caixa_ref.append(w)
        bat.append(Gtk.Expander(label='Detalhes e referências de consumo', child=caixa_ref))
        self.subabas.get_page(bat.get_parent().get_parent()).set_visible(_BAT is not None)
        self.botoes_aba['bateria'].set_visible(_BAT is not None)

        processos = self.aba('processos', 'Processos')
        self.linhas_processos = []
        for _ in range(5):
            linha = Gtk.Box(spacing=10)
            nome = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            barra = Gtk.LevelBar(min_value=0, max_value=100, valign=Gtk.Align.CENTER, width_request=90)
            barra.add_css_class('fina')
            for n in ('low', 'high', 'full'):
                barra.remove_offset_value(n)
            mem = Gtk.Label(xalign=1, width_chars=8)
            mem.add_css_class('hora')
            valor = Gtk.Label(xalign=1, width_chars=5)
            valor.add_css_class('hora')
            escudo = Gtk.Button(icon_name='security-low-symbolic', valign=Gtk.Align.CENTER)
            escudo.add_css_class('flat')
            escudo.add_css_class('escudo')
            escudo.connect('clicked', lambda b: self.nunca_pausar(b.nome, b.nome not in self.contra.nunca))
            for w in (nome, barra, mem, valor, escudo):
                linha.append(w)
            processos.append(linha)
            self.linhas_processos.append((linha, nome, barra, mem, valor, escudo))

        eventos = self.aba('eventos', 'Eventos')
        self.linhas_eventos = []
        for _ in range(5):
            linha = Gtk.Box(spacing=10)
            hora = Gtk.Label(valign=Gtk.Align.START)
            hora.add_css_class('hora')
            icone = Gtk.Image(valign=Gtk.Align.START)
            texto = Gtk.Label(xalign=0, hexpand=True, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END)
            for w in (hora, icone, texto):
                linha.append(w)
            eventos.append(linha)
            self.linhas_eventos.append((linha, hora, icone, texto))
        self.lbl_sem_eventos = self.rotulo('Nenhum evento por enquanto', 'suave')
        eventos.append(self.lbl_sem_eventos)
        todos = Gtk.Button(label='Ver todos os eventos', halign=Gtk.Align.START)
        todos.add_css_class('flat')
        todos.connect('clicked', lambda *_: self.janela_eventos())
        eventos.append(todos)

        guarda = self.aba('guarda', 'Guarda')
        linha, self.pil_sessao = self.linha_status('system-run-symbolic', 'Guarda da sessão')
        guarda.append(linha)
        linha, self.pil_app = self.linha_status('emblem-ok-symbolic', 'Contramedidas do app')
        guarda.append(linha)
        linha, self.pil_parados = self.linha_status('media-playback-pause-symbolic', 'Processos pausados agora')
        guarda.append(linha)

    def pagina_jogo(self):
        """Feito para rodar sozinho: medidores de texto que se mexem a cada leitura, um insight e o modo.
        O resto (sessão, distrações, qual jogo, som) mora na gaveta."""
        conteudo = self.margens(margin_top=6, spacing=10)
        heroi = Gtk.Box(spacing=12)
        heroi.add_css_class('heroi')
        heroi.add_css_class('compacto')
        self.heroi_j = heroi
        self.lbl_humor_j = Gtk.Label(label='😊', valign=Gtk.Align.CENTER)
        self.lbl_humor_j.add_css_class('humor-anel')
        self.anel_j = AnelTermico(self.lbl_humor_j)
        heroi.append(self.anel_j)
        self.lbl_cpu_j = Gtk.Label(label='--°C', valign=Gtk.Align.CENTER)
        self.lbl_cpu_j.add_css_class('temp-principal')
        heroi.append(self.lbl_cpu_j)
        meio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        self.lbl_status_j = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.lbl_status_j.add_css_class('jogo-status')
        meio.append(self.lbl_status_j)
        self.pil_previsao_j = self.pilula()
        self.pil_previsao_j.set_halign(Gtk.Align.START)
        self.pil_previsao_j.set_tooltip_text('Previsão pela inclinação do último minuto')
        meio.append(self.pil_previsao_j)
        heroi.append(meio)
        self.btn_mini = Gtk.ToggleButton(icon_name='view-pin-symbolic', valign=Gtk.Align.CENTER,
                                         tooltip_text='Modo mini: só a temperatura, sempre por cima do jogo (Ctrl+M)')
        self.btn_mini.add_css_class('flat')
        self.btn_mini.add_css_class('circular')
        self.btn_mini.connect('toggled', self.alternar_mini)
        heroi.append(self.btn_mini)
        conteudo.append(heroi)

        resto = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        # medidores: uma grade de nome · desenho em caracteres · valor
        medidores = Gtk.Grid(column_spacing=12, row_spacing=4)
        medidores.add_css_class('cartao')
        self.medidores = {}
        dicas = {'CPU': 'Últimas leituras da CPU, uma a cada 3 s: ▁ é 40°C e █ é 100°C',
                 'GPU': 'Temperatura da GPU nas últimas leituras',
                 'USO': 'Quanto da GPU está ocupado agora (o gargalo aparece aqui)',
                 'RAM': 'Memória em uso',
                 'FPS': 'Quadros por segundo do jogo, lidos do log do MangoHud'}
        for i, nome in enumerate(dicas):
            n = Gtk.Label(label=nome, xalign=0)
            n.add_css_class('medidor-nome')
            desenho = Gtk.Label(xalign=0, hexpand=True, use_markup=True, tooltip_text=dicas[nome],
                                ellipsize=Pango.EllipsizeMode.END)   # encolhe junto com a janela
            desenho.add_css_class('mono')
            desenho.add_css_class('medidor')
            valor = Gtk.Label(xalign=1, width_chars=6)
            valor.add_css_class('medidor-valor')
            for col, w in enumerate((n, desenho, valor)):
                medidores.attach(w, col, i, 1, 1)
            self.medidores[nome] = (n, desenho, valor)
        resto.append(medidores)
        self.medidores_grade = medidores
        self.animando, self.barras_antes = 0, {}

        self.uso_jogo = UsoProgramas()
        resto.append(self.uso_jogo)

        self.lbl_insight = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.lbl_insight.add_css_class('insight')
        resto.append(self.lbl_insight)

        # modos: escolher e ver o que muda antes mesmo de jogar
        modos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        botoes = Gtk.Box(homogeneous=True)
        botoes.add_css_class('linked')
        botoes.add_css_class('modo-jogo')
        grupo = None
        self.botoes_modo_jogo = {}
        for chave, (nome, _, explica) in MODOS_JOGO.items():
            b = Gtk.ToggleButton(label=nome, group=grupo, tooltip_text=explica)
            grupo = grupo or b
            b.set_active(chave == self.config['modo_jogo'])
            b.connect('toggled', self.modo_jogo_escolhido, chave)
            botoes.append(b)
            self.botoes_modo_jogo[chave] = b
        modos.append(botoes)
        self.lbl_modo_jogo = self.rotulo(MODOS_JOGO[self.config['modo_jogo']][2], 'suave')
        self.lbl_modo_jogo.set_max_width_chars(60)
        modos.append(self.lbl_modo_jogo)
        resto.append(modos)
        resto.append(self.gaveta_jogo())
        resto.append(self.botao_detalhes())
        self.resto_jogo = self.rolagem('Jogo', Gtk.ScrolledWindow(child=resto, vexpand=True,
                                                                  hscrollbar_policy=Gtk.PolicyType.NEVER))
        conteudo.append(self.resto_jogo)
        return conteudo

    def gaveta_jogo(self):
        """Mesma ideia da gaveta do Principal: uma linha; aberta, Sessão, Distrações, Jogo e Som."""
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        caixa.add_css_class('gaveta')
        cabeca = Gtk.Box(spacing=8)
        cabeca.add_css_class('cabeca')
        self.lbl_resumo_j = Gtk.Label(label='Opções do jogo', xalign=0, hexpand=True,
                                      ellipsize=Pango.EllipsizeMode.END)
        self.lbl_resumo_j.add_css_class('linha-resumo')
        cabeca.append(self.lbl_resumo_j)
        self.seta_gaveta_j = Gtk.Image(icon_name='pan-down-symbolic')
        cabeca.append(self.seta_gaveta_j)
        cabeca.set_cursor(Gdk.Cursor.new_from_name('pointer'))
        clique = Gtk.GestureClick()
        clique.connect('released', lambda *_: self.abrir_gaveta_jogo(not self.revela_gaveta_j.get_reveal_child()))
        cabeca.add_controller(clique)
        caixa.append(cabeca)
        conteudo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.subabas_j = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vhomogeneous=False,
                                   interpolate_size=True, hhomogeneous=False)
        seletor = Gtk.StackSwitcher(stack=self.subabas_j, halign=Gtk.Align.START)
        seletor.add_css_class('subabas')
        conteudo.append(seletor)
        conteudo.append(self.subabas_j)
        self.revela_gaveta_j = Gtk.Revealer(child=conteudo, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                            reveal_child=self.config.get('gaveta_jogo', False))
        self.seta_gaveta_j.set_from_icon_name('pan-up-symbolic' if self.revela_gaveta_j.get_reveal_child() else 'pan-down-symbolic')
        caixa.append(self.revela_gaveta_j)

        def aba(chave, titulo):
            corpo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            corpo.add_css_class('corpo-aba')
            self.subabas_j.add_titled(corpo, chave, titulo)
            return corpo

        sessao = aba('sessao', 'Sessão')
        chips = Gtk.Box(spacing=8, homogeneous=True)
        self.chips_sessao = {}
        for nome in ('tempo', 'pico', 'média', '≥80°C'):
            c, valor = self.chip(nome)
            self.chips_sessao[nome] = valor
            chips.append(c)
        sessao.append(chips)
        nova = Gtk.Button(label='Nova sessão', halign=Gtk.Align.START, tooltip_text='Zera o cronômetro e as marcas (Ctrl+N)')
        nova.add_css_class('flat')
        nova.connect('clicked', lambda *_: self.nova_sessao(avisar=True))
        sessao.append(nova)

        distracoes = aba('distracoes', 'Distrações')
        distracoes.append(self.rotulo('Pause o que pesa em segundo plano; tudo volta sozinho quando você sair do Jogo', 'suave'))
        for _ in range(3):
            linha = Gtk.Box(spacing=10)
            nome = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            valor = Gtk.Label(xalign=1, width_chars=5)
            valor.add_css_class('hora')
            botao = Gtk.Button(valign=Gtk.Align.CENTER)
            botao.connect('clicked', self.distracao_clicada)
            for w in (nome, valor, botao):
                linha.append(w)
            distracoes.append(linha)
            self.linhas_distracao.append((linha, nome, valor, botao))
        self.lbl_sem_distracao = self.rotulo('Nada pesando em segundo plano', 'suave')
        distracoes.append(self.lbl_sem_distracao)

        jogo = aba('jogo', 'Jogo')
        escolha = Gtk.Box(spacing=6)
        self.lista_jogo = Gtk.StringList.new(['Automático'])
        self.seletor_jogo = Gtk.DropDown(model=self.lista_jogo, hexpand=True)
        self.seletor_jogo.connect('notify::selected', self.jogo_escolhido)
        recarregar = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Atualizar a lista de processos')
        recarregar.connect('clicked', lambda *_: self.preencher_jogos())
        escolha.append(self.seletor_jogo)
        escolha.append(recarregar)
        jogo.append(escolha)
        self.lbl_jogo = self.rotulo('', 'suave')
        jogo.append(self.lbl_jogo)

        opcoes = aba('opcoes', 'Som')
        linha, self.chave_som = self.linha_chave('audio-volume-high-symbolic', 'Aviso sonoro de calor',
                                                 'Um som quando a CPU passa do limite de pausa',
                                                 self.config['som_jogo'], self.som_mudou)
        opcoes.append(linha)
        self.lbl_fps_ajuda = self.rotulo('', 'suave')
        self.lbl_fps_ajuda.set_max_width_chars(60)
        opcoes.append(self.lbl_fps_ajuda)
        return caixa

    def abrir_gaveta_jogo(self, aberta):
        self.revela_gaveta_j.set_reveal_child(aberta)
        self.seta_gaveta_j.set_from_icon_name('pan-up-symbolic' if aberta else 'pan-down-symbolic')
        self.config['gaveta_jogo'] = aberta
        salvar_config(self.config)
        if aberta:
            self.atualizar_telas()

    def hz_da_tela(self):
        try:
            monitor = self.get_display().get_monitor_at_surface(self.get_surface())
            return round(monitor.get_refresh_rate() / 1000) or None
        except (TypeError, AttributeError):
            return None

    def largura_medidor(self):
        """Quantos caracteres cabem no desenho, para os medidores usarem a janela toda."""
        desenho = self.medidores['CPU'][1]
        caractere = desenho.create_pango_layout('━' * 10).get_pixel_size()[0] / 10
        return max(20, min(72, int(desenho.get_width() / caractere) - 1)) if caractere else 30

    def desenhar_medidores(self, fase=1.0):
        """Redesenha os medidores; com fase < 1, a coluna mais nova ainda está crescendo e as barras andando."""
        largura = self.largura_medidor()
        cpus = list(self.historico)[-largura:]
        gpus = [g for g in list(self.gpus)[-largura:] if g is not None]
        if cpus and fase < 1:
            novo = cpus[-1]
            anterior = cpus[-2] if len(cpus) > 1 else 40
            cpus[-1] = round(anterior + (novo - anterior) * fase)
        _, d_cpu, v_cpu = self.medidores['CPU']
        d_cpu.set_markup(faisca(cpus) if cpus else '…')
        v_cpu.set_label(f'{self.cpu}°' if self.cpu is not None else '--')
        self.pintar(v_cpu, ('morno', 'quente'), None if classe(self.cpu, self.lim['pausa']) == 'frio'
                    else classe(self.cpu, self.lim['pausa']))
        n, d_gpu, v_gpu = self.medidores['GPU']
        for w in (n, d_gpu, v_gpu):
            w.set_visible(bool(gpus))
        if gpus:
            d_gpu.set_markup(faisca(gpus))
            v_gpu.set_label(f'{gpus[-1]}°')

        def barra(nome, valor, cor):
            alvo = valor or 0
            antes = self.barras_antes.get(nome, alvo)
            atual = antes + (alvo - antes) * fase
            if fase >= 1:
                self.barras_antes[nome] = alvo
            _, desenho, rotulo = self.medidores[nome]
            desenho.set_markup(barra_texto(atual, largura, 100, cor))
        uso = self.uso_gpu
        n, d_uso, v_uso = self.medidores['USO']
        for w in (n, d_uso, v_uso):
            w.set_visible(uso is not None)
        if uso is not None:
            barra('USO', uso, COR_TERMICA['quente'] if uso >= 95 else COR_TERMICA['morno'] if uso >= 75 else COR_TERMICA['frio'])
            v_uso.set_label(f'{uso}%')
        barra('RAM', self.ram, COR_TERMICA['morno'] if self.ram >= 85 else COR_TERMICA['frio'])
        self.medidores['RAM'][2].set_label(f'{self.ram:.0f}%')
        _, d_fps, v_fps = self.medidores['FPS']
        hz = self.hz_da_tela()
        if self.fps:
            barra('FPS', min(100, self.fps / (hz or 60) * 100), COR_TERMICA['frio'])
            v_fps.set_label(str(self.fps))
        else:
            d_fps.set_markup(f'<span alpha="45%">sem leitura · tela em {hz} Hz</span>' if hz else '<span alpha="45%">sem leitura</span>')
            v_fps.set_label('--')

    def animar_medidores(self):
        """Uma animação curta a cada leitura (6 quadros, ~240 ms); nada fica rodando entre uma leitura e outra."""
        if self.animando or not self.duracao_animacoes():
            self.desenhar_medidores()
            return
        self.animando = 1

        def quadro():
            self.animando += 1
            fase = min(1.0, self.animando / 6)
            self.desenhar_medidores(fase)
            if fase >= 1:
                self.animando = 0
                return False
            return True
        self.desenhar_medidores(1 / 6)
        GLib.timeout_add(40, quadro)

    def linha_chave(self, icone, titulo, dica, ativa, funcao):
        linha = Gtk.Box(spacing=10)
        linha.append(Gtk.Image.new_from_icon_name(icone))
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        textos.append(Gtk.Label(label=titulo, xalign=0))
        textos.append(self.rotulo(dica, 'suave'))
        linha.append(textos)
        chave = Gtk.Switch(valign=Gtk.Align.CENTER, active=ativa)
        chave.connect('notify::active', funcao)
        linha.append(chave)
        return linha, chave

    def pagina_logs(self):
        conteudo = self.margens(margin_top=6)
        topo = Gtk.Box(spacing=6)
        periodos = list(PERIODOS)
        self.periodo_logs = Gtk.DropDown.new_from_strings(periodos)
        if self.config['periodo_logs'] in periodos:
            self.periodo_logs.set_selected(periodos.index(self.config['periodo_logs']))
        self.periodo_logs.connect('notify::selected', self.periodo_mudou)
        topo.append(self.periodo_logs)
        self.categorias_logs, self.mexendo_logs = ['Tudo'] + sorted({r[0] for r in REGRAS_LOG}) + [OUTROS_LOG[0]], False
        self.filtro_logs = Gtk.DropDown.new_from_strings(self.categorias_logs)
        self.filtro_logs.connect('notify::selected', lambda *_: not self.mexendo_logs and self.mostrar_logs())
        topo.append(self.filtro_logs)
        self.busca_logs = Gtk.SearchEntry(hexpand=True, placeholder_text='Buscar (Ctrl+F)')
        self.busca_logs.connect('search-changed', lambda *_: self.mostrar_logs())
        self.busca_logs.connect('stop-search', lambda e: e.set_text(''))
        topo.append(self.busca_logs)
        self.girando_logs = Gtk.Spinner()
        topo.append(self.girando_logs)
        copiar = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar os logs mostrados (Ctrl+Shift+C)')
        copiar.connect('clicked', lambda *_: self.copiar_logs())
        topo.append(copiar)
        recarregar = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Ler os logs de novo')
        recarregar.connect('clicked', lambda *_: self.carregar_logs())
        topo.append(recarregar)
        conteudo.append(topo)

        self.lista_logs = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.lista_logs.add_css_class('boxed-list')
        self.lista_logs.set_header_func(self.cabecalho_dia)
        self.lista_logs.connect('row-activated', lambda _l, linha: getattr(linha.get_child(), 'original', None)
                                and linha.get_child().original.set_reveal_child(not linha.get_child().original.get_reveal_child()))
        self.vazio_logs = Adw.StatusPage(icon_name='emblem-ok-symbolic')
        self.lista_logs.set_placeholder(self.vazio_logs)
        conteudo.append(self.rolagem('Logs', Gtk.ScrolledWindow(child=self.lista_logs, vexpand=True,
                                                                 hscrollbar_policy=Gtk.PolicyType.NEVER)))
        self.lbl_logs = self.rotulo('', 'suave')
        conteudo.append(self.lbl_logs)
        self.logs, self.logs_mostrados = [], []
        return Adw.Clamp(maximum_size=760, tightening_threshold=560, child=conteudo)

    @staticmethod
    def cabecalho_dia(linha, antes):
        """Separa a lista por dia: Hoje, Ontem, 01/12..."""
        dia = getattr(linha.get_child(), 'dia', None)
        if not dia or (antes is not None and getattr(antes.get_child(), 'dia', None) == dia):
            linha.set_header(None)
            return
        rotulo = Gtk.Label(label=dia.upper(), xalign=0)
        rotulo.add_css_class('dia-logs')
        linha.set_header(rotulo)

    def periodo_mudou(self, *_):
        self.config['periodo_logs'] = list(PERIODOS)[self.periodo_logs.get_selected()]
        salvar_config(self.config)
        self.carregar_logs()

    def carregar_logs(self):
        """Lê o journal só quando a página Logs é aberta (nada roda em segundo plano)."""
        periodo = ' '.join(PERIODOS[self.config['periodo_logs']])
        campos = ('--output-fields=MESSAGE,SYSLOG_IDENTIFIER,_COMM,__REALTIME_TIMESTAMP,PRIORITY,'
                  '_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT')
        comando = (f'journalctl {periodo} -p 4 -n 4000 -o json -q --no-pager {campos}; '
                   f'journalctl {periodo} -p 3 -n 1500 -o json -q --no-pager {campos}; '
                   f'journalctl {periodo} -t systemd-sleep -n 200 -o json -q --no-pager {campos}; '
                   'journalctl -k -n 1 -q --no-pager -o cat | wc -l')
        self.girando_logs.start()
        try:
            processo = Gio.Subprocess.new(['sh', '-c', comando], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            processo.communicate_utf8_async(None, None, self.logs_lidos)
        except GLib.Error:
            self.girando_logs.stop()

    def logs_lidos(self, processo, resultado):
        self.girando_logs.stop()
        try:
            _, saida, _ = processo.communicate_utf8_finish(resultado)
        except GLib.Error:
            return
        linhas = (saida or '').splitlines()
        self.ve_kernel = bool(linhas) and linhas[-1].strip() not in ('', '0')
        self.logs, total = classificar_logs(linhas[:-1]), len(set(linhas[:-1]))   # as duas consultas se sobrepõem
        self.escondidos = max(0, total - sum(e['vezes'] for e in self.logs))
        self.contar_categorias()
        self.mostrar_logs()

    def contar_categorias(self):
        """'Apps (3)' no filtro: dá para ver onde está o problema antes de escolher."""
        n = defaultdict(int)
        for e in self.logs:
            n[e['categoria']] += 1
        textos = [f'Tudo ({len(self.logs)})'] + [f'{c} ({n[c]})' if n[c] else c for c in self.categorias_logs[1:]]
        escolhido = self.filtro_logs.get_selected()
        self.mexendo_logs = True
        modelo = self.filtro_logs.get_model()
        modelo.splice(0, modelo.get_n_items(), textos)
        self.filtro_logs.set_selected(escolhido)
        self.mexendo_logs = False

    def mostrar_logs(self):
        while (filho := self.lista_logs.get_first_child()):
            self.lista_logs.remove(filho)
        filtro = self.categorias_logs[min(self.filtro_logs.get_selected(), len(self.categorias_logs) - 1)]
        termo = self.busca_logs.get_text().strip().lower()
        if termo or filtro != 'Tudo':
            self.vazio_logs.set_title('Nada encontrado')
            self.vazio_logs.set_description(f'Nenhum log com "{termo}"' if termo else f'Nenhum log de {filtro} no período')
        else:
            self.vazio_logs.set_title('Nada importante por aqui')
            self.vazio_logs.set_description('Nenhum erro que mereça atenção no período escolhido')
        self.logs_mostrados = []
        if not getattr(self, 've_kernel', True):
            linha = Gtk.Box(spacing=10)
            linha.add_css_class('log-linha')
            linha.append(Gtk.Image.new_from_icon_name('dialog-information-symbolic'))
            texto = Gtk.Label(xalign=0, hexpand=True, wrap=True, selectable=True,
                              label='Só os logs da sua sessão estão visíveis. Para incluir kernel, disco e bateria, '
                                    'rode uma vez: sudo usermod -aG systemd-journal $USER (vale no próximo login)')
            texto.add_css_class('suave')
            linha.append(texto)
            self.lista_logs.append(linha)
        mostrados = 0
        for e in self.logs:
            if filtro != 'Tudo' and e['categoria'] != filtro:
                continue
            if termo and termo not in f'{e["texto"]} {e["original"]} {e["categoria"]} {e.get("origem", "")}'.lower():
                continue
            self.logs_mostrados.append(e)
            caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            caixa.dia = quando(e['ultima']).rsplit(' ', 1)[0] or 'sem data'
            caixa.set_tooltip_text('Clique para ver a mensagem original')
            linha = Gtk.Box(spacing=10)
            linha.add_css_class('log-linha')
            linha.append(Gtk.Image.new_from_icon_name(e['icone']))
            textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            textos.append(Gtk.Label(label=e['texto'], xalign=0, wrap=True))
            vezes = f'  ·  {e["vezes"]}×' if e['vezes'] > 1 else ''
            sub = Gtk.Box(spacing=8)
            sub.append(self.rotulo(f'{time.strftime("%H:%M", time.localtime(e["ultima"]))}{vezes}', 'suave'))
            if e.get('origem'):   # quem disparou: processo, snap, flatpak ou serviço
                origem = Gtk.Label(label=e['origem'], ellipsize=Pango.EllipsizeMode.END, max_width_chars=28,
                                   tooltip_text='Quem disparou: processo, snap, flatpak ou serviço')
                origem.add_css_class('log-origem')
                sub.append(origem)
            textos.append(sub)
            linha.append(textos)
            categoria = Gtk.Label(label=e['categoria'], valign=Gtk.Align.CENTER)
            categoria.add_css_class('log-categoria')
            linha.append(categoria)
            caixa.append(linha)
            original = Gtk.Label(label=e['original'], xalign=0, wrap=True, selectable=True,
                                 wrap_mode=Pango.WrapMode.WORD_CHAR, margin_start=30, margin_end=4, margin_bottom=8)
            original.add_css_class('original')
            caixa.original = Gtk.Revealer(child=original, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
            caixa.append(caixa.original)
            self.lista_logs.append(caixa)
            mostrados += 1
        self.lbl_logs.set_label(f'{mostrados} relevante{"s" if mostrados != 1 else ""} · '
                                f'{getattr(self, "escondidos", 0)} warnings sem impacto escondidos')

    def janela_eventos(self):
        """O fim do guarda.log inteiro, com busca. Montada na hora e jogada fora ao fechar: nada fica rodando."""
        try:
            with open(LOG, 'rb') as f:
                tamanho = os.path.getsize(LOG)
                f.seek(max(0, tamanho - 60000))
                linhas = f.read().decode(errors='replace').splitlines()[1 if tamanho > 60000 else 0:]
        except OSError:
            linhas = []
        eventos = [evento(l) for l in reversed(linhas) if l.strip()][:400]
        janela = Adw.Window(transient_for=self, modal=True, default_width=540, default_height=620, title='Eventos')
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        cabecalho = Adw.HeaderBar()
        busca = Gtk.SearchEntry(placeholder_text='Buscar nos eventos', hexpand=True, max_width_chars=40)
        cabecalho.set_title_widget(busca)
        caixa.append(cabecalho)
        lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, margin_top=6, margin_bottom=12, margin_start=12,
                            margin_end=12, valign=Gtk.Align.START)
        lista.add_css_class('boxed-list')
        lista.set_placeholder(Adw.StatusPage(icon_name='edit-find-symbolic', title='Nenhum evento'))
        for hora, icone, texto in eventos:
            linha = Gtk.Box(spacing=10)
            linha.add_css_class('log-linha')
            linha.texto = texto.lower()
            h = Gtk.Label(label=hora[:5], valign=Gtk.Align.START)
            h.add_css_class('hora')
            img = Gtk.Image.new_from_icon_name(icone)
            img.set_valign(Gtk.Align.START)
            self.pintar(img, ('frio', 'morno', 'quente'), cor_evento(texto))
            for w in (h, img, Gtk.Label(label=texto, xalign=0, wrap=True, hexpand=True, selectable=True)):
                linha.append(w)
            lista.append(linha)
        lista.set_filter_func(lambda row: busca.get_text().lower() in row.get_child().texto)
        busca.connect('search-changed', lambda *_: lista.invalidate_filter())
        busca.connect('stop-search', lambda *_: janela.close())
        caixa.append(Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=640, child=lista), vexpand=True,
                                        hscrollbar_policy=Gtk.PolicyType.NEVER))
        rodape = self.rotulo(f'{len(eventos)} eventos, do mais novo para o mais velho · o log guarda só a hora, não o dia',
                             'suave')
        rodape.set_margin_start(14)
        rodape.set_margin_bottom(10)
        caixa.append(rodape)
        teclas = Gtk.EventControllerKey()
        teclas.connect('key-pressed', lambda _c, tecla, *_: tecla == Gdk.KEY_Escape and (janela.close() or True))
        janela.add_controller(teclas)
        janela.set_content(caixa)
        janela.present()
        busca.grab_focus()
        return janela

    def buscar_logs(self, *_):
        if self.modo != 'Logs':
            self.botoes_modo['Logs'].set_active(True)
        self.busca_logs.grab_focus()

    def copiar_logs(self):
        """Copia o que está na lista (já filtrado), com a mensagem original de cada um: bom para colar num fórum."""
        if not self.logs_mostrados:
            self.avisar('Nada para copiar')
            return
        linhas = [f'Sense8 · logs relevantes ({self.config["periodo_logs"].lower()}) · {time.strftime("%d/%m/%Y %H:%M")}', '']
        for e in self.logs_mostrados:
            vezes = f' ({e["vezes"]}×)' if e['vezes'] > 1 else ''
            linhas += [f'{quando(e["ultima"])}  [{e["categoria"]}] [{e.get("origem", "?")}] {e["texto"]}{vezes}',
                       f'    {e["original"]}']
        self.get_clipboard().set_content(Gdk.ContentProvider.new_for_value('\n'.join(linhas)))
        n = len(self.logs_mostrados)
        self.avisar(f'{n} log{"s" if n != 1 else ""} copiado{"s" if n != 1 else ""}')

    def dias_semana(self):
        """Os últimos 7 dias (6 guardados + hoje) para o cartão Semana: [(dia, pico, média, dica)]."""
        if self.semana_lida != self.diario.arquivados:
            self.semana_lida, self.semana = self.diario.arquivados, {d['data']: d for d in ler_semana()}
        guardados = dict(self.semana)
        d = self.diario.dados
        if d['n']:
            guardados[d['data']] = {'pico': d['pico'], 'media': self.diario.media(), 'acima80': d['acima80'],
                                    'pausas': d['pausas']}
        hoje, dias = datetime.date.today(), []
        for i in range(6, -1, -1):
            data = hoje - datetime.timedelta(days=i)
            g = guardados.get(data.isoformat())
            nome = 'hoje' if i == 0 else DIAS[data.weekday()]
            if g and g.get('pico') is not None:
                pausas = f' · {g["pausas"]} pausa{"s" if g["pausas"] != 1 else ""}' if g.get('pausas') else ''
                dica = (f'{nome} {data:%d/%m}: pico {g["pico"]}° · média {g["media"]}° · '
                        f'≥80°C por {duracao(g.get("acima80", 0))}{pausas}')
                dias.append((nome, g['pico'], g['media'], dica))
            else:
                dias.append((nome, None, None, f'{nome} {data:%d/%m}: sem dados (o {NOME} estava fechado)'))
        return dias

    def atualizar_semana(self):
        dias = self.dias_semana()
        if dias != self.grafico_semana.dias:
            self.grafico_semana.dias = dias
            self.grafico_semana.queue_draw()
        com_dados = [x for x in dias if x[1] is not None]
        ontem = dias[-2]
        texto = ''
        if len(com_dados) > 1:
            quente = max(com_dados, key=lambda x: x[1])
            media = round(sum(x[2] for x in com_dados) / len(com_dados))
            texto = f'Média da semana {media}° · dia mais quente: {quente[0]} ({quente[1]}°)'
        self.lbl_semana.set_label(texto or 'Cada dia entra aqui quando vira a meia-noite.')
        # hoje x ontem
        hoje = dias[-1]
        if hoje[1] is not None and ontem[1] is not None:
            def diferenca(a, b):
                return 'igual' if a == b else f'{"↑" if a > b else "↓"}{abs(a - b)}°'
            self.lbl_ontem.set_label(f'Comparado a ontem: pico {diferenca(hoje[1], ontem[1])}, '
                                     f'média {diferenca(hoje[2], ontem[2])} (ontem: {ontem[1]}° / {ontem[2]}°)')
        self.lbl_ontem.set_visible(hoje[1] is not None and ontem[1] is not None)
        return com_dados


    def atualizar_bateria(self):
        b = bateria()
        if not b:
            return
        self.chips_bat['carga'].set_label(f'{b["carga"]}%')
        carregando = b['status'] in ('Charging', 'Full') or b['tomada']
        self.barra_carga.set_value(b['carga'])
        self.pintar(self.barra_carga, ('frio', 'morno', 'quente'),
                    'frio' if carregando or b['carga'] > 40 else 'morno' if b['carga'] > BAT_AVISOS[-1] else 'quente')
        nivel = min(100, b['carga'] // 10 * 10)
        icone = ('battery-level-100-charged-symbolic' if b['status'] == 'Full' or (nivel == 100 and carregando)
                 else f'battery-level-{nivel}{"-charging" if b["status"] == "Charging" else ""}-symbolic')
        img = self.icone_bateria
        if img.get_icon_name() != icone:
            img.set_from_icon_name(icone)
        self.chips_bat['consumo'].set_label(f'{b["watts"]:.1f} W'.replace('.', ','))
        self.chips_bat['restante'].set_label(f'{b["restante"] // 3600}h{b["restante"] % 3600 // 60:02d}'
                                             if b['restante'] else '--')
        self.chips_bat['saúde'].set_label(f'{b["saude"]}%' if b['saude'] else '--')
        na_bateria = b['status'] == 'Discharging'
        self.linha_regua.set_visible(na_bateria)
        if na_bateria:
            i = faixa_w(b['watts'])
            _, nivel, _, estilo = FAIXAS_W[i]
            self.barra_w.set_value(min(ESCALA_W, b['watts']))
            self.pintar(self.barra_w, ('frio', 'morno', 'quente'), {'ok': 'frio', 'atencao': 'morno'}.get(estilo, 'quente'))
            self.pil_w.set_label(nivel)
            self.pintar(self.pil_w, PILULAS, estilo)
        atual = faixa_w(b['watts']) if na_bateria else None
        for j, (faixa, texto, dura) in enumerate(self.linhas_faixa):
            limite, anterior = FAIXAS_W[j][0], FAIXAS_W[j - 1][0] if j else 0
            if b['cheia_wh']:
                dura.set_label(f'{horas(b["cheia_wh"] / limite)}+' if limite else f'< {horas(b["cheia_wh"] / anterior)}')
            for w in (faixa, texto):
                self.pintar(w, ('atual',), 'atual' if j == atual else None)
        situacao = {'Discharging': 'na bateria', 'Charging': 'carregando', 'Full': 'carregada',
                    'Not charging': 'na tomada, sem carregar'}.get(b['status'], b['status'].lower())
        previsto = ''
        if b['restante']:
            hora = time.strftime('%H:%M', time.localtime(time.time() + b['restante']))
            previsto = f' · acaba por volta das {hora}' if b['status'] == 'Discharging' else f' · cheia por volta das {hora}'
        self.chips_bat['restante'].get_parent().set_tooltip_text(previsto[3:].capitalize() or None)
        self.lbl_bat.set_label(f'{situacao}{previsto} · {b["ciclos"]} ciclos de carga')
        epp, maximo, hw = cpu_agora()
        sem_limite = not b['tomada'] and epp == 'performance' and maximo >= hw
        self.lbl_tlp.set_label(f'CPU agora: {EPP_PT.get(epp, epp)}, {"sem limite" if maximo >= hw else "até " + ghz(maximo)}'
                               + (' · na bateria sem limite: o TLP não consegue limitar este processador, '
                                  'use o Modo de energia' if sem_limite else ''))

    def controles(self):
        """Contramedidas e modo de energia, cada um no seu popover do cabeçalho."""
        contra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                         margin_start=12, margin_end=12, width_request=340)
        linha = Gtk.Box(spacing=10)
        linha.append(Gtk.Image.new_from_icon_name('security-high-symbolic'))
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        textos.append(Gtk.Label(label='Contramedidas automáticas', xalign=0))
        self.lbl_contra = self.rotulo('', 'suave')
        self.lbl_contra.set_max_width_chars(40)   # sem teto, o texto que muda a cada leitura estica e mexe o popover
        textos.append(self.lbl_contra)
        self.textos_contra = textos
        linha.append(textos)
        self.pips = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, margin_end=4, visible=False)
        for _ in range(len(FREIO_MHZ) - 1):
            pip = Gtk.Box()
            pip.add_css_class('pip')
            self.pips.append(pip)
        linha.append(self.pips)
        self.chave = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.chave.connect('notify::active', self.chave_mudou)
        linha.append(self.chave)
        contra.append(linha)
        self.lista_pausados = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
        contra.append(self.lista_pausados)

        energia_caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                                margin_start=12, margin_end=12, width_request=340)
        energia = Gtk.Box(spacing=10)
        energia.append(Gtk.Image.new_from_icon_name('power-profile-balanced-symbolic'))
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        textos.append(Gtk.Label(label='Modo de energia', xalign=0))
        self.lbl_energia = self.rotulo('', 'suave')
        self.lbl_energia.set_max_width_chars(40)   # idem: popover pulando de tamanho perdia o clique e travava
        textos.append(self.lbl_energia)
        self.textos_energia = textos
        energia.append(textos)
        self.chave_energia = Gtk.Switch(valign=Gtk.Align.CENTER, active=self.config['energia'] and self.energia_ok,
                                        sensitive=self.energia_ok)
        self.chave_energia.connect('notify::active', self.energia_mudou)
        energia.append(self.chave_energia)
        energia_caixa.append(energia)
        self.seletor_perfil = Gtk.DropDown.new_from_strings([p[0] for p in PERFIS.values()])
        self.seletor_perfil.set_selected(list(PERFIS).index(self.config['perfil']) if self.config['perfil'] in PERFIS else 0)
        self.seletor_perfil.connect('notify::selected', self.perfil_escolhido)
        self.revela_perfil = Gtk.Revealer(child=self.seletor_perfil, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                          reveal_child=self.config['energia'] and self.energia_ok)
        energia_caixa.append(self.revela_perfil)
        return contra, energia_caixa

    # endregion

    # region Modos e escolhas

    def modo_escolhido(self, botao, modo):
        self.nomes_modo[modo].set_reveal_child(botao.get_active())
        if botao.get_active():
            self.botoes_lado[modo].set_active(True)
            self.lbl_nome_modo.set_label(NOMES_MODO[modo])
            self.trocar_modo(modo)

    def trocar_modo(self, modo):
        antes = getattr(self, 'modo', None)
        if antes and self.get_visible() and not self.mini and antes != modo:   # lembra o tamanho que você deixou
            self.config['tamanhos'][antes] = list(self.get_default_size())   # o GTK4 atualiza ao redimensionar
        if antes == 'Jogo' and modo != 'Jogo':
            self.retomar_distracoes()
            if self.mini:
                self.btn_mini.set_active(False)
        if modo == 'Jogo' and antes != 'Jogo':
            self.nova_sessao()
        self.modo = modo
        self.turbo(modo == 'Jogo' and self.config['modo_jogo'] != 'nenhum')
        self.pilha.set_visible_child_name(modo)
        self.sombra_cabecalho()
        self.set_default_size(*self.tamanho_do_modo(modo))
        self.config['modo'] = modo
        salvar_config(self.config)
        self.mexendo = True
        self.chave.set_active(self.config['contramedidas_jogo' if modo == 'Jogo' else 'contramedidas'])
        self.mexendo = False
        self.aplicar_chave()
        if modo == 'Jogo':
            self.preencher_jogos()
            GLib.timeout_add(400, lambda: self.desenhar_medidores() or False)   # já com a largura de verdade
        if modo == 'Logs':
            self.carregar_logs()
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
            self.freio.soltar()
            self.aplicar_energia()

    # region Gráfico e Jogo

    def avisar(self, texto, botao=None, acao=None):
        toast = Adw.Toast(title=texto, timeout=3)
        if botao:
            toast.set_button_label(botao)
            toast.set_detailed_action_name(acao)
        self.toasts.add_toast(toast)

    def opcoes_grafico(self, *_):
        self.config['grafico_gpu'] = self.btn_gpu.get_active()
        self.config['grafico_eventos'] = self.btn_eventos.get_active()
        salvar_config(self.config)
        self.grafico_g.mostrar_extra = self.config['grafico_gpu']
        if not self.config['grafico_eventos']:
            self.grafico_g.marcas = []
        self.grafico_g.queue_draw()
        if hasattr(self, 'modo'):
            self.atualizar_telas()

    def congelar(self, *_):
        sim = self.btn_congelar.get_active()
        self.grafico_g.congelar(sim)
        self.pil_congelado.set_visible(sim)
        self.btn_congelar.set_icon_name('media-playback-start-symbolic' if sim else 'media-playback-pause-symbolic')

    def salvar_grafico(self):
        pasta = os.path.join(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser('~'),
                             'Sense8')
        os.makedirs(pasta, exist_ok=True)
        caminho = os.path.join(pasta, time.strftime('grafico-%Y-%m-%d-%H%M%S.png'))
        minutos = self.grafico_g.pontos * INTERVALO // 60
        escuro = Adw.StyleManager.get_default().get_dark()
        try:
            self.grafico_g.salvar(caminho, f'Sense8 · CPU nos últimos {minutos} min · {time.strftime("%d/%m %H:%M")}',
                                  escuro=escuro)
        except (OSError, cairo.Error) as e:
            self.avisar(f'Não deu para salvar: {e}')
            return
        self.ultimo_arquivo = caminho
        self.avisar('Gráfico salvo em Imagens/Sense8', 'Abrir', 'win.abrir_imagem')

    def exportar_csv(self):
        """Os últimos 15 min (CPU e GPU, uma linha a cada 3 s) num CSV com ';', que abre direto no LibreOffice."""
        pasta = os.path.join(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or os.path.expanduser('~'),
                             'Sense8')
        temps, horas, gpus = list(self.historico), list(self.horas), list(self.gpus)
        if not temps:
            self.avisar('Ainda não há leituras para exportar')
            return
        linhas = ['hora;cpu_c;gpu_c']
        for i, (t, h) in enumerate(zip(temps, horas)):
            j = i - (len(temps) - len(gpus))   # a GPU só começa a contar quando o app abre
            linhas.append(f'{time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(h))};{t};{gpus[j] if j >= 0 else ""}')
        caminho = os.path.join(pasta, time.strftime('temperaturas-%Y-%m-%d-%H%M%S.csv'))
        try:
            os.makedirs(pasta, exist_ok=True)
            with open(caminho, 'w') as f:
                f.write('\n'.join(linhas) + '\n')
        except OSError as e:
            self.avisar(f'Não deu para exportar: {e}')
            return
        self.ultimo_arquivo = caminho
        self.avisar(f'{len(temps)} leituras salvas em {os.path.basename(os.path.dirname(pasta))}/Sense8', 'Abrir',
                    'win.abrir_imagem')

    def abrir_imagem(self, *_):
        if self.ultimo_arquivo:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(self.ultimo_arquivo), None)

    def previsao(self):
        """(texto, estilo) pela reta que melhor passa pelo último minuto."""
        h = list(self.historico)[-20:]
        if len(h) < 8:
            return 'medindo…', None
        n, alvo, atual = len(h), self.lim['pausa'], h[-1]
        xm, ym = (n - 1) / 2, sum(h) / n
        a = sum((i - xm) * (v - ym) for i, v in enumerate(h)) / sum((i - xm) ** 2 for i in range(n))   # °C por leitura
        por_min = a * 60 / INTERVALO
        if atual >= alvo:
            return f'acima de {alvo}°C', 'perigo'
        if por_min >= 0.5:
            seg = (alvo - atual) / a * INTERVALO
            if seg <= 600:
                return f'{alvo}°C em ~{em_pouco(seg)}', 'perigo' if seg <= 120 else 'atencao'
            return f'subindo {por_min:.1f}°/min'.replace('.', ','), 'atencao'
        if por_min <= -0.5:
            return f'esfriando {abs(por_min):.1f}°/min'.replace('.', ','), 'ok'
        return 'estável', 'ok'

    def nova_sessao(self, avisar=False):
        self.sessao = {'inicio': time.time(), 'pico': None, 'soma': 0, 'n': 0, 'acima': 0}
        if avisar:
            self.avisar('Nova sessão começou')
            self.atualizar_telas()

    def durante_jogo(self):
        """A cada leitura no modo Jogo: soma a sessão e toca o aviso de calor uma vez por episódio."""
        if getattr(self, 'modo', None) != 'Jogo' or self.cpu is None:
            return
        if self.sessao is None:
            self.nova_sessao()
        s = self.sessao
        s['pico'] = self.cpu if s['pico'] is None else max(s['pico'], self.cpu)
        s['soma'] += self.cpu
        s['n'] += 1
        s['acima'] += INTERVALO if self.cpu >= 80 else 0
        pausa = self.lim['pausa']
        if self.cpu >= pausa and not self.avisou_som:
            self.avisou_som = True
            if self.config['som_jogo'] and os.path.exists(SOM_CALOR):
                try:
                    Gio.Subprocess.new(['paplay', SOM_CALOR], Gio.SubprocessFlags.STDERR_SILENCE)
                except GLib.Error:
                    pass
        elif self.cpu <= pausa - 3:
            self.avisou_som = False

    def modo_jogo_escolhido(self, botao, chave):
        if not botao.get_active() or chave == self.config['modo_jogo']:
            return
        self.config['modo_jogo'] = chave
        salvar_config(self.config)
        self.lbl_modo_jogo.set_label(MODOS_JOGO[chave][2])
        if getattr(self, 'modo', None) == 'Jogo':
            self.turbo(False, avisar=False)   # devolve o de antes e aplica o novo, sem acumular
            self.turbo(chave != 'nenhum')

    def turbo(self, ligar, avisar=True):
        """O modo de energia escolhido para o jogo enquanto estiver aqui; guarda o de antes na config
        para voltar nele mesmo se o app fechar."""
        if not self.energia_ok:
            return
        perfil = MODOS_JOGO[self.config['modo_jogo']][1]
        if ligar and perfil and 'antes_turbo' not in self.config:
            self.config['antes_turbo'] = self.config['perfil'] if self.config['energia'] else 'desligado'
            self.definir_energia(perfil)
            if avisar:
                self.avisar(f'{MODOS_JOGO[self.config["modo_jogo"]][0]} ligado durante o jogo')
        elif not ligar and 'antes_turbo' in self.config:
            antes = self.config.pop('antes_turbo')
            self.definir_energia(antes)
            salvar_config(self.config)
            if avisar:
                self.avisar('Modo de energia de volta ao de antes')

    def som_mudou(self, *_):
        self.config['som_jogo'] = self.chave_som.get_active()
        salvar_config(self.config)

    def lista_distracoes(self):
        """Os 3 mais pesados que não são o jogo, nem o Sense8, nem coisa da sessão; os já pausados primeiro."""
        pausados = [(pid, nome, None) for pid, (nome, _) in self.distracoes.pausados.items()]
        livres = sorted((p for p in candidatos(self.procs, self.protegido, os.getpid(), nunca=self.contra.nunca)
                         if p.cpu >= 3 and p.pid not in self.distracoes.pausados and p.pid != os.getpid()),
                        key=lambda p: -p.cpu)
        return (pausados + [(p.pid, p.nome, p.cpu) for p in livres])[:3]

    def distracao_clicada(self, botao):
        pid = botao.pid
        if pid in self.distracoes.pausados:
            nome = self.distracoes.retomar(pid)
            registrar(f'retomou {nome} (pid {pid}), distração do modo Jogo')
            self.avisar(f'{nome} voltou')
        elif pid in self.procs and self.distracoes.pausar(self.procs[pid]):
            nome = self.procs[pid].nome
            registrar(f'pausou {nome} (pid {pid}) como distração no modo Jogo')
            self.avisar(f'{nome} pausado até você sair do Jogo')
        self.atualizar_telas()

    def retomar_distracoes(self, avisar=True):
        voltaram = self.distracoes.retomar_todos()
        for pid, nome in voltaram:
            registrar(f'retomou {nome} (pid {pid}) ao sair do modo Jogo')
        if voltaram and avisar:
            self.avisar(f'{len(voltaram)} distraç{"ões voltaram" if len(voltaram) > 1 else "ão voltou"}')

    def alternar_mini(self, *_):
        self.mini = self.btn_mini.get_active()
        self.resto_jogo.set_visible(not self.mini)
        self.revela_lateral.set_reveal_child(not self.mini and self.config['navegacao'] == 'lateral')
        if self.mini:
            self.set_default_size(340, 1)
        else:
            self.set_default_size(*self.tamanho_do_modo('Jogo'))
        self.fixar_no_topo(self.mini)

    def fixar_no_topo(self, sim):
        """GTK4 não tem 'sempre no topo': no X11, pede ao gerenciador de janelas com o wmctrl."""
        try:
            gi.require_version('GdkX11', '4.0')
            from gi.repository import GdkX11
            superficie = self.get_surface()
            if not isinstance(superficie, GdkX11.X11Surface):
                return
            Gio.Subprocess.new(['wmctrl', '-i', '-r', hex(superficie.get_xid()), '-b', f'{"add" if sim else "remove"},above'],
                               Gio.SubprocessFlags.STDERR_SILENCE)
        except (ValueError, ImportError, GLib.Error):
            pass

    def tamanho_do_modo(self, modo):
        return tuple(self.config['tamanhos'].get(modo) or TAMANHOS[modo])

    # endregion

    def janela_escolhida(self, botao, minutos):
        if botao.get_active():
            self.config['janela_grafico'] = minutos
            salvar_config(self.config)
            self.usar_janela(minutos if self.config['detalhes'] else 5)

    def usar_janela(self, minutos):
        g = self.grafico_g
        if minutos <= 15:
            g.historico, g.horas, g.extra, g.intervalo, g.agrupar = self.historico, self.horas, self.gpus, INTERVALO, 1
            g.pontos = minutos * 60 // INTERVALO
        else:   # 1 h: uma média por minuto; 24 h: de 5 em 5 minutos (288 pontos, a linha continua leve)
            g.agrupar = 1 if minutos <= 60 else 5
            g.historico, g.horas, g.extra, g.intervalo = self.r_cpu, self.r_horas, self.r_gpu, 60 * g.agrupar
            g.pontos = minutos // g.agrupar
        g.queue_draw()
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

    def notificar(self, chave, titulo, corpo, botoes=(), urgente=False):
        """botoes: [(texto, ação do app, valor)], ex. ('Pausar', 'app.pausar', GLib.Variant(...))."""
        n = Gio.Notification.new(titulo)
        n.set_body(corpo)
        for texto, acao, valor in botoes:
            n.add_button_with_target(texto, acao, valor)
        if urgente:
            n.set_priority(Gio.NotificationPriority.URGENT)
        app = self.get_application()
        if app:
            app.send_notification(chave, n)

    def pid_em_foco(self):
        """Pid da janela que você está usando (X11, pelo xdotool); None se for o Sense8 ou não der para saber.
        Só é chamado na hora de pausar, então o subprocesso quase nunca roda."""
        if self.is_active():
            return None
        try:
            saida = subprocess.run(['xdotool', 'getactivewindow', 'getwindowpid'], capture_output=True, text=True,
                                   timeout=1).stdout
            return int(saida.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def pausar_memoria(self, *_):
        p = self.alvo_memoria
        if p and self.contra.pausar(p, 'memória'):
            registrar(f'pausou {p.nome} (pid {p.pid}) por falta de memória')
            self.diario.pausou()
            self.notificar('contramedidas', 'Processo pausado', f'{p.nome} (pid {p.pid}) foi pausado para aliviar a memória.')
        self.atualizar_telas()

    def retomar_um(self, botao, pid):
        for grupo in (self.contra, self.travados):
            if pid in grupo.pausados:
                nome = grupo.retomar(pid)
                registrar(f'retomou {nome} (pid {pid}) pelo botão')
        self.atualizar_telas()

    def retomar_tudo(self, motivo, travados=False):
        retomados = self.contra.retomar_todos() + (self.travados.retomar_todos() if travados else [])
        for pid, nome in retomados:
            registrar(f'retomou {nome} (pid {pid}): {motivo}')
        if retomados and motivo != 'app fechado':
            self.notificar('contramedidas', 'Processos retomados', ', '.join(n for _, n in retomados) + f': {motivo}')

    def encerrar(self):
        self.retomar_tudo('app fechado', travados=True)
        self.retomar_distracoes(avisar=False)
        if self.freio.nivel:   # nunca deixa a CPU freada depois de fechar
            self.freio.soltar()
            self.aplicar_energia(esperar=True)
        self.guardar()
        self.ligar_bandeja(False)

    def escrever_agora(self):
        """Resumo do momento para o indicador da barra de tarefas."""
        d = self.diario.dados
        agora = {'hora': time.time(), 'cpu': self.cpu, 'gpu': self.gpu, 'nvme': self.nvme, 'ram': round(self.ram),
                 'estado': classe(self.cpu, self.lim['pausa']), 'modo': self.modo, 'limites': self.lim,
                 'contramedidas': self.chave.get_active(), 'soneca': self.soneca_hora if self.soneca_ate else '',
                 'pausados': [nome for nome, _ in (*self.contra.pausados.values(), *self.travados.pausados.values())],
                 'bateria': bateria(),
                 'energia': {'texto': self.texto_energia(), 'ligada': self.config['energia'], 'perfil': self.config['perfil'],
                             'freio': self.freio.nivel, 'ok': self.energia_ok},
                 'hoje': {'pico': d['pico'], 'hora_pico': d['hora_pico'], 'media': self.diario.media(), 'acima80': d['acima80'],
                          'pausas': d['pausas']}}
        try:
            os.makedirs(os.path.dirname(AGORA), exist_ok=True)
            with open(AGORA + '.tmp', 'w') as f:
                json.dump(agora, f)
            os.replace(AGORA + '.tmp', AGORA)
        except OSError:
            pass

    def ligar_bandeja(self, ligar):
        if ligar and (self.bandeja is None or self.bandeja.poll() is not None):
            if not bandeja_rodando():
                self.bandeja = subprocess.Popen([sys.executable, BANDEJA])
        elif not ligar and self.bandeja and self.bandeja.poll() is None:
            self.bandeja.terminate()
            self.bandeja = None

    # region Energia

    def perfil_efetivo(self):
        perfil = self.config['perfil']
        if perfil != 'auto':
            return perfil
        b = bateria()
        if not b or b['tomada']:
            return 'equilibrado'
        return 'maxima' if b['carga'] <= BATERIA_BAIXA else 'economia'

    def alvo_energia(self):
        """(EPP, MHz ou None, GPU) que deveria estar valendo agora; None = deixar como o TLP deixou."""
        freio = FREIO_MHZ[self.freio.nivel]
        if self.config['energia']:
            _, epp, mhz, gpu = PERFIS[self.perfil_efetivo()]
        elif freio:
            epp, mhz, gpu = self.base_cpu
        else:
            return None
        if freio:
            mhz = min(mhz or freio, freio)
        return epp, mhz, gpu

    def aplicar_energia(self, forcar=False, esperar=False):
        if not self.energia_ok:
            return
        alvo = self.alvo_energia()
        if alvo is None:
            if self.energia_aplicada is None:
                return
            alvo = self.base_cpu   # desligou: devolve como estava
        if alvo == self.energia_aplicada and not forcar:
            return
        if self.energia_rodando and not esperar:
            # o pkexec anterior ainda não terminou: guarda e aplica o mais novo quando ele acabar,
            # em vez de empilhar várias chamadas (cada uma abre um processo root)
            self.energia_pendente = True
            return
        epp, mhz, gpu = alvo
        try:
            p = Gio.Subprocess.new(['pkexec', AJUDANTE, epp, str(mhz) if mhz else 'max', gpu],
                                   Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            if esperar:   # ao fechar: o polkit recusa se o pai (nós) já tiver saído
                p.wait()
            else:
                self.energia_rodando = p
                p.wait_async(None, self.energia_terminou)
        except GLib.Error:
            traceback.print_exc()
            return
        self.energia_aplicada = None if alvo == self.base_cpu and not self.config['energia'] else alvo

    def energia_terminou(self, p, resultado):
        try:
            p.wait_finish(resultado)
        except GLib.Error:
            pass
        self.energia_rodando = None
        if self.energia_pendente:
            self.energia_pendente = False
            self.aplicar_energia(forcar=True)

    def perfil_escolhido(self, *_):
        self.config['perfil'] = list(PERFIS)[self.seletor_perfil.get_selected()]
        salvar_config(self.config)
        self.aplicar_energia()
        self.atualizar_telas()

    def energia_mudou(self, *_):
        self.config['energia'] = self.chave_energia.get_active()
        self.revela_perfil.set_reveal_child(self.config['energia'])
        salvar_config(self.config)
        self.aplicar_energia()
        self.atualizar_telas()

    def definir_energia(self, chave):
        """Usado pela barra de tarefas: 'desligado' ou uma chave de PERFIS."""
        if chave == 'desligado':
            self.chave_energia.set_active(False)
        elif chave in PERFIS:
            self.seletor_perfil.set_selected(list(PERFIS).index(chave))
            self.chave_energia.set_active(True)

    def vigiar_energia(self, b):
        """O TLP reaplica o que é dele ao trocar de tomada/bateria e ao voltar da suspensão: reaplica o nosso logo depois."""
        agora = time.monotonic()
        voltou = agora - self.ultimo_tick > 15
        self.ultimo_tick = agora
        tomada = b['tomada'] if b else None
        if (tomada != self.tomada_antes and self.tomada_antes is not None) or voltou:
            GLib.timeout_add_seconds(5, lambda: self.aplicar_energia(forcar=True) and False)
        self.tomada_antes = tomada
        if self.config['energia'] and self.config['perfil'] == 'auto':
            self.aplicar_energia()   # só chama o ajudante se o alvo mudou (ex.: bateria passou de 20%)

    def texto_energia(self):
        epp, maximo, hw = cpu_agora()
        limite = 'sem limite' if maximo >= hw else f'até {ghz(maximo)}'
        if not self.energia_ok:
            return f'{EPP_PT.get(epp, epp)}, {limite} · instale o ajudante para controlar'
        if not self.config['energia']:
            return f'só o TLP: {EPP_PT.get(epp, epp)}, {limite}'
        perfil = self.perfil_efetivo()
        nome = PERFIS[perfil][0] + (' (automático)' if self.config['perfil'] == 'auto' else '')
        return f'{nome}: {limite}'

    # endregion

    def precisa_procs(self, livre):
        """Varrer o /proc é a parte mais cara do ciclo: só varre quando alguém vai usar o resultado."""
        modo = getattr(self, 'modo', 'Normal')
        if self.get_visible() and modo in ('Jogo', 'Normal'):   # as duas telas dizem quem está usando o processador
            return True
        if not self.chave.get_active() or self.soneca_ate:
            return False
        perto = self.cpu is not None and self.cpu >= self.lim['pausa'] - 6
        return perto or bool(self.contra.pausados) or livre < self.lim['memoria'] + 5 or self.mem_baixa.desde is not None

    def vigiar_memoria(self):
        """Rede de segurança: passando de 350 MiB, salva tudo e se reinicia no mesmo PID."""
        rss = int(next((l.split()[1] for l in open('/proc/self/status') if l.startswith('VmRSS')), 0))
        if rss <= MEMORIA_MAX:
            return
        registrar(f'reiniciou para liberar memória ({rss >> 10} MiB)')
        self.retomar_tudo('reinício por memória')
        self.guardar()
        argv = [sys.executable, os.path.abspath(__file__)] + ([] if self.get_visible() else ['--segundo-plano'])
        os.execv(sys.executable, argv)

    def resumir(self):
        """Fecha o minuto: média das últimas 20 leituras vira um ponto das janelas de 1 h e 24 h."""
        ultimas = list(self.historico)[-20:]
        if not ultimas:
            return
        gpus = list(self.gpus)[-20:] or ultimas
        self.r_cpu.append(round(sum(ultimas) / len(ultimas)))
        self.r_gpu.append(round(sum(gpus) / len(gpus)))
        self.r_horas.append(time.time())

    def guardar(self, resumo=True):
        try:
            salvar_historico(self.historico, horas=self.horas)
            if resumo and self.r_horas and self.r_horas[-1] != getattr(self, 'resumo_salvo', None):
                salvar_resumo(zip(self.r_cpu, self.r_gpu, self.r_horas))
                self.resumo_salvo = self.r_horas[-1]
            self.diario.salvar()
        except OSError:
            traceback.print_exc()

    def contramedidas(self, cpu, livre):
        if not self.chave.get_active() or self.em_soneca():
            return
        if self.jogo_auto and (self.protegido not in self.procs or not self.jogo_real):
            pid, real = detectar_jogo(self.procs, so_jogos=self.tentativas <= 0)
            if pid or self.protegido not in self.procs:
                self.protegido, self.jogo_real = pid, real
        if self.protegido in self.procs:
            self.tentativas = 0
        self.tentativas -= 1
        if self.energia_ok:
            mudou = self.freio.passo(cpu, time.monotonic())
            if mudou:
                mhz = FREIO_MHZ[self.freio.nivel]
                maior = max((p for p in self.procs.values() if p.pid != os.getpid()), key=lambda p: p.cpu, default=None)
                quem = f', maior uso: {maior.nome} (pid {maior.pid}, {maior.cpu:.0f}%)' if mudou == 'subiu' and maior else ''
                registrar(f'freio {mudou} para {ghz(mhz) if mhz else "sem limite"} a {cpu}°C{quem}')
                self.aplicar_energia()
        pausar_ok = not self.energia_ok or self.freio.no_maximo()
        for acao, pid, nome in self.contra.passo(cpu, self.procs, time.monotonic(), self.protegido, pausar_ok=pausar_ok,
                                                 foco=self.pid_em_foco):
            if acao == 'baixou':   # invisível para quem usa: só entra no log, sem aviso nem notificação
                registrar(f'prioridade de {nome} (pid {pid}) reduzida a {cpu}°C')
                continue
            registrar(f'{acao} {nome} (pid {pid}) a {cpu}°C')
            if self.get_visible():
                self.avisar(f'{nome} pausado a {cpu}°C' if acao == 'pausou' else f'{nome} voltou a {cpu}°C',
                            *(('Retomar', f'win.retomar_pid({pid})') if acao == 'pausou' else ()))
            if acao == 'pausou':
                self.diario.pausou()
                self.notificar('contramedidas', f'CPU a {cpu}°C: {nome} pausado',
                               f'{nome} (pid {pid}) ficou pausado até a CPU esfriar para {self.lim["retoma"]}°C.')
            else:
                self.notificar('contramedidas', f'CPU a {cpu}°C: processos retomados', f'{nome} (pid {pid}) voltou a rodar.')

        psi = pressao_memoria()
        if self.mem_baixa.alimentar((livre, psi), time.monotonic()):
            pesados = pesados_memoria(self.procs, self.protegido)
            alvos = sorted(candidatos(self.procs, self.protegido, nunca=self.contra.nunca), key=lambda p: -p.rss)
            self.alvo_memoria = alvos[0] if alvos else None
            if not self.avisou_memoria:
                lista = ', '.join(f'{p.nome} ({p.rss >> 20} MiB)' for p in pesados)
                aperto = f'{livre:.0f}% disponível' + (f', travando {psi:.0f}% do tempo' if psi >= PSI_MAX else '')
                registrar(f'memória baixa: {aperto}; mais pesados: {lista}')
                self.notificar('memoria', f'Memória baixa: {aperto}', f'Mais pesados: {lista}')
                self.avisou_memoria = True
        else:
            self.alvo_memoria, self.avisou_memoria = None, False

    # region Avisos

    def vigiar_bateria(self, b):
        """Um aviso ao chegar em 20% e outro em 10% na bateria; carregando, um quando passa de 80%."""
        if not b or not self.config['aviso_bateria']:
            return
        carga, antes = b['carga'], self.bat_antes
        self.bat_antes = carga
        if b['status'] == 'Discharging':
            self.bat_avisos.discard('cheia')
            for nivel in BAT_AVISOS:   # do menor para o maior: abrindo já em 8%, avisa dos 10%, não dos 20%
                if carga <= nivel and nivel not in self.bat_avisos:
                    self.bat_avisos.update(n for n in BAT_AVISOS if n >= nivel)
                    resta = f' Dá para mais uns {b["restante"] // 3600}h{b["restante"] % 3600 // 60:02d}.' if b['restante'] else ''
                    registrar(f'ALERTA bateria em {carga}%')
                    self.notificar('bateria', f'Bateria em {carga}%', f'Hora de procurar uma tomada.{resta}',
                                   urgente=nivel == BAT_AVISOS[0])
                    break
            return
        self.bat_avisos.difference_update(BAT_AVISOS)
        if b['status'] == 'Charging' and antes is not None and antes < BAT_CHEIA <= carga and 'cheia' not in self.bat_avisos:
            self.bat_avisos.add('cheia')
            self.notificar('bateria', f'Bateria em {carga}%',
                           f'Se não for sair agora, tirar da tomada por volta de {BAT_CHEIA}% ajuda a bateria a durar mais anos.')

    def vigiar_componentes(self):
        """GPU e SSD acima do limite por 30 s: avisa uma vez por episódio (de novo só depois de esfriar 5°)."""
        if not self.config['aviso_componentes']:
            return
        for chave, nome, temp in (('gpu', 'GPU', self.gpu), ('nvme', 'SSD (NVMe)', self.nvme)):
            if self.comp_quente[chave].alimentar(temp, time.monotonic()):
                if chave not in self.avisou_comp:
                    self.avisou_comp.add(chave)
                    registrar(f'ALERTA {nome} a {temp}°C')
                    dica = ('jogos e vídeo pesam nela' if chave == 'gpu'
                            else 'cópias grandes ou um disco quase cheio esquentam o SSD')
                    self.notificar(f'quente-{chave}', f'{nome} a {temp}°C',
                                   f'Passou de {self.lim[chave]}°C por 30 s seguidos; {dica}.')
            elif temp is not None and temp <= self.lim[chave] - 5:
                self.avisou_comp.discard(chave)

    def vigiar_loops(self):
        """Uma vez por minuto: quem passa de 90% de CPU por 5 min seguidos costuma ser um app travado em loop.
        Tem um leitor próprio, então o % é a média do minuto inteiro e não um pico."""
        if not (self.config['aviso_loop'] and self.modo != 'Jogo') and not self.travados.pausados:
            self.em_loop, self.leitor_loop.t_antes = {}, None
            return
        procs = self.leitor_loop.ler()
        self.travados.limpar(procs)
        if not self.config['aviso_loop'] or self.modo == 'Jogo':
            self.em_loop = {}
            return
        quentes = {(p.pid, p.inicio): p for p in candidatos(procs, self.protegido, nunca=self.contra.nunca)
                   if p.cpu >= LOOP_CPU}
        self.em_loop = {k: self.em_loop.get(k, 0) + 1 for k in quentes}
        for k, minutos in self.em_loop.items():
            if minutos == LOOP_MIN:
                p = quentes[k]
                registrar(f'ALERTA {p.nome} (pid {p.pid}) em {p.cpu:.0f}% de CPU há {LOOP_MIN} min')
                self.notificar(f'loop-{p.pid}', f'{p.nome} não larga a CPU',
                               f'Está em {p.cpu:.0f}% há {LOOP_MIN} minutos seguidos. Se não for você compilando ou '
                               'exportando algo, pode ter travado em loop.',
                               [('Pausar', 'app.pausar', GLib.Variant('(ix)', k)),
                                ('Nunca pausar', 'app.nunca', GLib.Variant('s', p.nome))])

    def pausar_travado(self, pid, inicio):
        """Pelo botão da notificação. Fica pausado até você retomar: esfriar não traz de volta."""
        p = next((c for c in candidatos(self.leitor.ler(), self.protegido) if c.pid == pid and c.inicio == inicio), None)
        if p and self.travados.pausar(p, 'em loop'):
            registrar(f'pausou {p.nome} (pid {pid}), travado em loop')
            self.diario.pausou()
            self.notificar(f'loop-{pid}', f'{p.nome} pausado',
                           f'Fica parado até você retomar no {NOME} (rodapé ou "Retomar processos pausados").',
                           [('Retomar', 'app.retomar', None)])
        if self.get_visible():
            self.atualizar_telas()

    # endregion

    def atualizar(self):
        try:
            self.cpu, self.gpu, nvme = sensor('k10temp'), sensor('amdgpu'), sensor('nvme')
            self.ram, livre = memoria()
            self.varreu = self.precisa_procs(livre)
            if self.varreu:
                self.procs = self.leitor.ler()
            if self.cpu is not None:
                self.historico.append(self.cpu)
                self.horas.append(time.time())
                self.gpus.append(self.gpu if self.gpu is not None else (self.gpus[-1] if self.gpus else self.cpu))
                self.durante_jogo()
                self.minimo = self.cpu if self.minimo is None else min(self.minimo, self.cpu)
                self.maximo = self.cpu if self.maximo is None else max(self.maximo, self.cpu)
            self.nvme = nvme
            self.diario.amostra(self.cpu, self.lim['pausa'])
            if self.energia_ok and (self.config['energia'] or self.freio.nivel):
                self.vigiar_energia(bateria())
            self.vigiar_componentes()
            self.ticks += 1
            if self.ticks % 10 == 1:   # a cada 30 s
                self.vigiar_bateria(bateria())
            if self.ticks % 20 == 0:   # a cada minuto
                self.resumir()
                self.guardar(resumo=self.ticks % 200 == 0)   # o resumo de 24 h vai pro disco a cada 10 min (e ao fechar)
                self.vigiar_memoria()
            if hasattr(self, 'modo'):
                if self.ticks % 20 == 0:
                    self.vigiar_loops()
                self.contramedidas(self.cpu, livre)
                if self.config['bandeja'] or self.ticks % 20 == 0:
                    self.escrever_agora()
                if self.get_visible():
                    self.atualizar_telas()
        except Exception:
            traceback.print_exc()
        return True

    def cor_componente(self, temp, chave):
        if temp is None or temp < self.lim[chave] - 8:
            return None
        return 'quente' if temp >= self.lim[chave] else 'morno'

    def atualizar_telas(self):
        cpu, gpu = self.cpu, self.gpu
        texto = f'{cpu}°C' if cpu is not None else '--°C'
        estado = classe(cpu, self.lim['pausa'])
        for lbl in (self.lbl_cpu, self.lbl_cpu_j, self.lbl_lado_temp):
            self.pintar(lbl, ('frio', 'morno', 'quente'), estado)
        if estado != self.estado_tema:
            self.estado_tema = estado
            if self.config['destaque'] == 'termica':   # a cor de destaque acompanha a faixa da CPU
                self.repintar_tema()
        if estado == 'quente' and self.estado_antes not in (None, 'quente'):
            self.pulsar()
        self.estado_antes = estado
        for caixa in (self.caixa_heroi, self.heroi_j):
            self.pintar(caixa, ('frio-fundo', 'morno-fundo', 'quente-fundo'), f'{estado}-fundo')
        self.mostrar_temperatura(cpu)
        for anel in (self.anel, self.anel_j):
            anel.mostrar(cpu, self.lim['pausa'])
        titulo = f'{cpu}°C · {NOME}' if cpu is not None else NOME   # aparece no Alt+Tab
        if self.get_title() != titulo:
            self.set_title(titulo)
        rosto, motivo = self.humor(cpu)
        for lbl in (self.lbl_humor, self.lbl_humor_j):
            lbl.set_label(rosto)
            lbl.set_tooltip_text(f'CPU {motivo}')
        self.btn_soneca.set_visible(bool(self.soneca_ate))
        self.lbl_soneca.set_label(f'até {self.soneca_hora}')
        gpu_txt = f'{gpu}°C' if gpu is not None else '--'
        ram_txt = f'{self.ram:.0f}%'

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
        freio = FREIO_MHZ[self.freio.nivel]
        if ligada and self.soneca_ate:
            self.lbl_contra.set_label(f'em soneca até {self.soneca_hora}')
        elif ligada and freio:
            self.lbl_contra.set_label(f'freio {self.freio.nivel}/{len(FREIO_MHZ) - 1}: CPU até {ghz(freio)} · '
                                      f'protege {self.nome_protegido()}')
        elif ligada:
            primeiro = f'freia ≥{self.lim["pausa"] - 4}°C, ' if self.energia_ok else ''
            self.lbl_contra.set_label(f'{primeiro}pausa ≥{self.lim["pausa"]}°C · retoma ≤{self.lim["retoma"]}°C · '
                                      f'protege {self.nome_protegido()}')
        else:
            self.lbl_contra.set_label('desligadas')
        self.lbl_energia.set_label(self.texto_energia())
        self.seletor_perfil.set_sensitive(self.energia_ok)
        self.lbl_energia.set_tooltip_text(None if self.energia_ok else
                                          'O controle de energia precisa de root. Revise e instale com: '
                                          f'pkexec sh {os.path.dirname(os.path.abspath(__file__))}/sistema/instalar.sh')
        self.textos_contra.set_tooltip_text(f'{self.lbl_contra.get_label()}\n\n'
                                            f'Pausa o processo mais pesado se a CPU ficar ≥{self.lim["pausa"]}°C por {SEGUNDOS}s '
                                            f'(até {MAX_PAUSADOS}) e retoma quando ficar ≤{self.lim["retoma"]}°C por {SEGUNDOS}s. '
                                            f'Avisa se a memória livre ficar abaixo de {self.lim["memoria"]}%.')
        self.pips.set_visible(ligada and self.energia_ok)
        pip, nivel = self.pips.get_first_child(), self.freio.nivel
        for i in range(len(FREIO_MHZ) - 1):
            self.pintar(pip, ('ligado',), 'ligado' if i < nivel else None)
            pip = pip.get_next_sibling()
        self.pips.set_tooltip_text(f'Freio de CPU no degrau {nivel} de {len(FREIO_MHZ) - 1}: até {ghz(freio)}' if nivel
                                   else f'Freio de CPU solto: começa a {self.lim["pausa"] - 4}°C')
        # o rodapé só fala quando há algo acontecendo; o resto fica no tooltip
        self.pintar(self.btn_contra, ('ligado',), 'ligado' if ligada else None)
        self.btn_contra.set_tooltip_text(f'Contramedidas: {self.lbl_contra.get_label()}')
        self.pintar(self.btn_energia, ('ligado',), 'ligado' if self.chave_energia.get_active() else None)
        self.btn_energia.set_tooltip_text(f'Modo de energia: {self.lbl_energia.get_label()}')
        if self.energia_ok:
            self.textos_energia.set_tooltip_text(self.lbl_energia.get_label())
        todos = {**self.contra.pausados, **self.travados.pausados}
        if tuple(todos) != self.ultimos_pausados:
            self.ultimos_pausados = tuple(todos)
            while (filho := self.lista_pausados.get_first_child()):
                self.lista_pausados.remove(filho)
            self.detalhes_pausados = []
            for pid, (nome, _) in todos.items():
                linha = Gtk.Box(spacing=10)
                linha.append(Gtk.Image.new_from_icon_name('media-playback-pause-symbolic'))
                textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
                textos.append(Gtk.Label(label=nome, xalign=0, ellipsize=Pango.EllipsizeMode.END))
                detalhe = self.rotulo('', 'suave')
                detalhe.set_max_width_chars(36)
                textos.append(detalhe)
                self.detalhes_pausados.append((detalhe, pid))
                linha.append(textos)
                pid_lbl = Gtk.Label(label=f'pid {pid}')
                pid_lbl.add_css_class('hora')
                linha.append(pid_lbl)
                b = Gtk.Button(label='Retomar')
                b.connect('clicked', self.retomar_um, pid)
                linha.append(b)
                self.lista_pausados.append(linha)
            self.lista_pausados.set_visible(bool(todos))
        for detalhe, pid in self.detalhes_pausados:
            grupo = self.travados if pid in self.travados.pausados else self.contra
            desde = grupo.desde.get(pid)
            detalhe.set_label(f'por {grupo.motivo.get(pid, "calor")}' + (f' · há {em_pouco(time.time() - desde)}' if desde else ''))

        if self.selos['Normal'].get_label() != str(n):   # muda raramente: só mexe quando muda
            self.selos['Normal'].set_label(str(n))
            self.selos['Normal'].set_visible(bool(n))
            self.selos['Normal'].set_tooltip_text(f'{n} pausado{"s" if n != 1 else ""} pelas contramedidas')
        jogo = bool(self.protegido and self.jogo_real)
        self.selos['Jogo'].set_visible(jogo)
        if self.modo == 'Normal':
            texto_estado, estilo = ESTADOS_CPU[estado]
            self.pil_cpu.set_label(texto_estado)
            self.pintar(self.pil_cpu, PILULAS, estilo)
            d_t = self.tendencia()
            self.lbl_tendencia.set_visible(d_t is not None)
            if d_t is not None:
                self.lbl_tendencia.set_label(f'{"↑" if d_t > 0 else "↓"} {abs(d_t)}° em 15 s')
                self.pintar(self.lbl_tendencia, ('quente', 'frio'), 'quente' if d_t > 0 else 'frio')
            titulo_s, explica_s = situacao(cpu, self.lim['pausa'], self.freio.nivel, n, ligada)
            self.lbl_situacao.set_label(titulo_s)
            self.lbl_explica.set_label(explica_s)
            self.uso_principal.mostrar(*quem_usa(self.procs.values(), os.cpu_count() or 1, UID))
            self.lbl_resumo.set_markup(self.linha_resumo())
            janela = list(self.historico)[-self.grafico_g.pontos:]
            acima = sum(t >= 80 for t in janela) * INTERVALO
            self.lbl_acima.set_label(f'≥80°C {duracao(acima)}')
            self.pintar(self.lbl_acima, PILULAS, 'atencao' if acima else 'ok')
            texto_p, estilo_p = self.previsao()
            self.pil_previsao.set_label(texto_p)
            self.pintar(self.pil_previsao, PILULAS, estilo_p)
            if self.config['grafico_eventos'] and not self.grafico_g.foto:
                self.grafico_g.marcas = marcas_do_log(time.time() - self.grafico_g.pontos * INTERVALO - 60)
            self.grafico_g.queue_draw()
            if self.btn_info.get_popover().get_visible():
                self.preencher_info()

            d = self.diario.dados
            media = self.diario.media()
            self.chips_hoje['pico'].set_label(f'{d["pico"]}°' if d['pico'] is not None else '--')
            self.chips_hoje['média'].set_label(f'{media}°' if media is not None else '--')
            self.chips_hoje['≥80°C'].set_label(duracao(d['acima80']))
            self.chips_hoje['pausas'].set_label(str(d['pausas']))
            self.lbl_hoje.set_label(f'pico às {d["hora_pico"] or "--"} · ≥{self.lim["pausa"]}°C por {duracao(d["acima_pausa"])}')
            agora = time.localtime()
            atual = agora.tm_hour * 2 + agora.tm_min // 30
            if self.aberto('hoje') and (d['faixa'] != self.faixa_dia.faixa or atual != self.faixa_dia.atual):
                self.faixa_dia.faixa, self.faixa_dia.atual = list(d['faixa']), atual
                self.faixa_dia.queue_draw()
            if self.aberto('hoje') or self.aberto('semana') or self.ticks % 20 == 0 or not self.grafico_semana.dias:
                self.atualizar_semana()

            self.atualizar_bateria()

            guarda = any(p.cmd.endswith('tempguard.sh') for p in self.procs.values())
            parados = sum(p.estado == 'T' for p in self.procs.values())
            self.pil_sessao.set_label('ativa' if guarda else 'inativa')
            self.pintar(self.pil_sessao, PILULAS, 'ok' if guarda else None)
            self.pil_sessao.set_tooltip_text('Pausa se ficar ≥80°C por 6s e retoma ≤70°C' if guarda
                                             else 'Ela só roda durante as sessões do Claude')
            self.pil_app.set_label(('soneca' if self.soneca_ate else f'{n} pausado{"s" if n != 1 else ""}' if n else 'ligadas')
                                   if ligada else 'desligadas')
            self.pintar(self.pil_app, PILULAS, ('atencao' if n else 'ok') if ligada else None)
            self.pil_parados.set_label(str(parados))
            self.pintar(self.pil_parados, PILULAS, 'atencao' if parados else None)

            try:
                with open(LOG) as f:
                    eventos = f.read().strip().splitlines()[-5:]
            except OSError:
                eventos = []
            eventos = [evento(e) for e in reversed(eventos) if e.strip()]
            for i, (linha, hora, icone, texto) in enumerate(self.linhas_eventos):
                linha.set_visible(i < len(eventos))
                if i < len(eventos):
                    h, ic, t = eventos[i]
                    hora.set_label(h[:5])
                    icone.set_from_icon_name(ic)
                    self.pintar(icone, ('frio', 'morno', 'quente'), cor_evento(t))
                    texto.set_label(t)
                    texto.set_tooltip_text(t)
            self.lbl_sem_eventos.set_visible(not eventos)

            topo = sorted(self.procs.values(), key=lambda p: -p.cpu)[:5]
            for i, (linha, nome, barra, mem, valor, escudo) in enumerate(self.linhas_processos):
                linha.set_visible(i < len(topo))
                if i < len(topo):
                    p = topo[i]
                    mem.set_label(tamanho(p.rss))
                    escudo.nome = p.nome
                    sessao = de_sessao(p) or p.uid != UID or p.pid == os.getpid() or eh_claude(p)
                    ligado = sessao or p.nome in self.contra.nunca
                    escudo.set_sensitive(not sessao)
                    icone = 'security-high-symbolic' if ligado else 'security-low-symbolic'
                    if escudo.get_icon_name() != icone:
                        escudo.set_icon_name(icone)
                    self.pintar(escudo, ('ligado',), 'ligado' if ligado else None)
                    escudo.set_tooltip_text('Do sistema: as contramedidas nunca pausam' if sessao else
                                            f'{p.nome} nunca é pausado. Clique para tirar da lista' if ligado else
                                            f'Nunca pausar {p.nome}')
                    nome.set_label(p.nome)
                    barra.set_value(min(100, p.cpu))
                    self.pintar(barra, ('frio', 'morno', 'quente'), 'frio' if p.cpu < 50 else 'morno' if p.cpu < 90 else 'quente')
                    valor.set_label(f'{p.cpu:.0f}%')

        else:
            fps = fps_mangohud()
            self.fps = (fps[0] if fps else None)
            self.uso_gpu = gpu_uso()
            jogo = self.procs.get(self.protegido)
            hz = self.hz_da_tela()
            b = bateria() if _BAT else None
            self.lbl_insight.set_label('💡 ' + insight(self.cpu, self.lim['pausa'], self.uso_gpu, jogo.cpu if jogo else None,
                                                     self.freio.nivel, FREIO_MHZ[self.freio.nivel], self.ram,
                                                     self.fps, hz, na_bateria=bool(b and b['status'] == 'Discharging'),
                                                     telas=self.get_display().get_monitors().get_n_items(),
                                                     modo_jogo=self.config['modo_jogo'],
                                                     jogando=bool(jogo and self.jogo_real)))
            texto_p, estilo_p = self.previsao()
            self.pil_previsao_j.set_label(texto_p)
            self.pintar(self.pil_previsao_j, PILULAS, estilo_p)
            s = self.sessao
            if s and s['n']:
                tempo = int(time.time() - s['inicio'])
                tempo_txt = f'{tempo // 3600}h{tempo % 3600 // 60:02d}' if tempo >= 3600 else f'{tempo // 60} min'
                media = round(s['soma'] / s['n'])
                for nome, valor in (('tempo', tempo_txt), ('pico', f'{s["pico"]}°'), ('média', f'{media}°'),
                                    ('≥80°C', duracao(s['acima']))):
                    self.chips_sessao[nome].set_label(valor)
                pausadas = len(self.distracoes.pausados)
                self.lbl_resumo_j.set_label('Opções do jogo' if not self.config['detalhes'] else f'Sessão {tempo_txt}  ·  pico {s["pico"]}°  ·  média {media}°'
                                            + (f'  ·  {pausadas} distraç{"ões" if pausadas > 1 else "ão"} pausada'
                                               f'{"s" if pausadas > 1 else ""}' if pausadas else ''))
            nome_jogo = f'{nome_amigavel(jogo)} protegido' if jogo else 'nenhum jogo encontrado'
            modo_txt = MODOS_JOGO[self.config['modo_jogo']][0]
            self.lbl_status_j.set_label(f'🎮 {nome_jogo}  ·  {modo_txt}' if self.config['detalhes'] else
                                        f'{situacao(self.cpu, self.lim["pausa"], self.freio.nivel, n, ligada)[0]}'
                                        f'  ·  {nome_jogo}')
            if self.config['detalhes']:
                self.animar_medidores()
            else:
                self.fps = None if not self.fps else self.fps
            if not self.mini:
                self.uso_jogo.mostrar(*quem_usa(self.procs.values(), os.cpu_count() or 1, UID))
            if not self.mini:
                lista = self.lista_distracoes() if self.procs else []
                for i, (linha, nome, valor, botao) in enumerate(self.linhas_distracao):
                    linha.set_visible(i < len(lista))
                    if i < len(lista):
                        pid, n, cpu_p = lista[i]
                        botao.pid = pid
                        nome.set_label(n)
                        valor.set_label('pausado' if cpu_p is None else f'{cpu_p:.0f}%')
                        botao.set_label('Retomar' if cpu_p is None else 'Pausar')
                        self.pintar(botao, ('suggested-action',), None if cpu_p is None else None)
                self.lbl_sem_distracao.set_visible(not lista)
                for b in self.botoes_modo_jogo.values():
                    b.set_sensitive(self.energia_ok)
                self.lbl_fps_ajuda.set_label(
                    'FPS: lido do MangoHud.' if pasta_mangohud() else
                    'FPS: o Linux não informa o FPS de um jogo de fora dele. Com o MangoHud instalado '
                    '(sudo apt install mangohud), coloque output_folder e autostart_log=1 no '
                    '~/.config/MangoHud/MangoHud.conf e rode o jogo com mangohud: o Sense8 lê o log sozinho.')
            if self.jogo_auto and not self.mexendo and self.lista_jogo.get_string(0) != self.texto_auto():
                self.mexendo = True
                self.lista_jogo.splice(0, 1, [self.texto_auto()])
                self.seletor_jogo.set_selected(0)
                self.mexendo = False
            self.lbl_jogo.set_label('Nunca é pausado pelas contramedidas' if self.protegido in self.procs
                                    else 'Nenhum jogo encontrado')


class App(Adw.Application):
    def __init__(self, **kw):
        self.oculto = kw.pop('oculto', False)
        self.modo_inicial = kw.pop('modo', None)
        super().__init__(application_id=kw.pop('application_id', APP_ID), **kw)

    def do_startup(self):
        Adw.Application.do_startup(self)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.sair)
        # ações do app (o indicador da barra chama pelo D-Bus)
        for nome, tipo, funcao in (('abrir', 's', self.abrir), ('soneca', 'i', lambda j, v: j.soneca(v.get_int32())),
                                   ('retomar', None, lambda j, _v: j.retomar_tudo('pela barra de tarefas', travados=True)),
                                   ('sair', None, lambda j, _v: j.sair()),
                                   ('energia', 's', lambda j, v: j.definir_energia(v.get_string())),
                                   ('pausar', '(ix)', lambda j, v: j.pausar_travado(*v.unpack())),
                                   ('nunca', 's', lambda j, v: j.nunca_pausar(v.get_string(), True))):
            a = Gio.SimpleAction.new(nome, GLib.VariantType.new(tipo) if tipo else None)
            a.connect('activate', lambda _a, v, f=funcao: self.janela() and f(self.janela(), v))
            self.add_action(a)
        for _, itens in ATALHOS:
            for acao, tecla, _ in itens:
                self.set_accels_for_action(acao, [tecla, 'F1'] if acao == 'win.atalhos' else [tecla])

    def sair(self):
        for janela in self.get_windows():
            if isinstance(janela, Janela):
                janela.saindo = True
                janela.encerrar()
        self.quit()
        return GLib.SOURCE_REMOVE

    def do_shutdown(self):
        for janela in self.get_windows():
            janela.encerrar()
        Adw.Application.do_shutdown(self)

    def janela(self):
        return next((j for j in self.get_windows() if isinstance(j, Janela)), None)

    def abrir(self, janela, valor):
        janela.mostrar()
        if modo_valido(valor.get_string()) in MODOS:
            janela.botoes_modo[modo_valido(valor.get_string())].set_active(True)

    def do_activate(self):
        janela = self.janela()
        if janela is None:
            janela = Janela(self)
            if self.oculto:   # aberto pelo início do sistema: só as contramedidas, sem janela
                self.oculto = False
                janela.esconder()
                return
        janela.mostrar()
        if modo_valido(self.modo_inicial) in MODOS:
            janela.botoes_modo[modo_valido(self.modo_inicial)].set_active(True)
            self.modo_inicial = None


if __name__ == '__main__':
    argv, modo = list(sys.argv), None
    if '--modo' in argv[:-1]:
        i = argv.index('--modo')
        modo = argv[i + 1]
        del argv[i:i + 2]
    oculto = '--segundo-plano' in argv
    sys.exit(App(oculto=oculto, modo=modo).run([a for a in argv if a != '--segundo-plano']))
