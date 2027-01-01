# Arquitetura

O Sense8 é basicamente dois scripts Python:

- [`src/monitor.py`](../src/monitor.py): o app de verdade (GTK4 + libadwaita). Lê os sensores, desenha a janela, toma as contramedidas e escreve os arquivos de estado.
- [`src/bandeja.py`](../src/bandeja.py): o indicador na barra (GTK3 + AyatanaAppIndicator). Ele não lê sensor nenhum: só lê o resumo que o monitor escreve e manda comandos de volta pelo D-Bus.

Ficaram separados porque o AppIndicator só existe para GTK3 e não dá para misturar GTK3 e GTK4 no mesmo processo.

## O ciclo de 3 s

Tudo gira em torno de um `GLib.timeout_add_seconds(INTERVALO, self.atualizar)`, com `INTERVALO = 3`. A cada ciclo o `atualizar()`:

1. Lê as temperaturas: `sensor('k10temp')` (CPU), `sensor('amdgpu')` (GPU) e `sensor('nvme')` (SSD).
2. Lê a memória do `/proc/meminfo` (% usada e % disponível).
3. Decide se precisa varrer o `/proc` (`precisa_procs`). Essa é a parte mais cara do ciclo, então só acontece quando alguém vai usar o resultado: janela aberta no Jogo ou com o cartão de processos aberto, CPU perto do limite de pausa, memória apertando ou algum processo já pausado.
4. Guarda a temperatura no histórico (15 min = 300 pontos) e alimenta o `Diario` (cartão Hoje).
5. Cuida da energia (perfil e freio), dos avisos de GPU/SSD e, de tempos em tempos, da bateria (a cada 30 s), dos apps em loop e da memória do próprio app (a cada minuto).
6. Roda as contramedidas (veja [contramedidas.md](contramedidas.md)).
7. Escreve o `agora.json` para a barra e só redesenha a tela se a janela estiver visível.

Com a janela escondida (segundo plano), o app continua vigiando, mas não desenha nada.

## Leitura do /sys e do /proc

Nada de `ps`, `sensors` ou `psutil`: tudo é lido direto dos arquivos do kernel, que é bem mais leve.

- **Temperaturas**: `/sys/class/hwmon/hwmonN/name` diz quem é o sensor e o `temp1_input` tem a temperatura em milésimos de grau. O caminho de cada sensor é procurado uma vez só e fica guardado (procurar toda vez custava ~1,5 ms por sensor).
- **Bateria**: `/sys/class/power_supply/BAT*` (carga, `power_now`, `energy_full`, `energy_full_design`, ciclos) e o adaptador `Mains` para saber se está na tomada. A leitura fica em cache por 1 s, porque várias partes da tela pedem a mesma coisa no mesmo ciclo.
- **Frequência e perfil da CPU**: `/sys/devices/system/cpu/cpu*/cpufreq/` (`scaling_cur_freq`, `scaling_max_freq`, `cpuinfo_max_freq`, `energy_performance_preference`). Ler não precisa de root; escrever precisa (veja [seguranca.md](seguranca.md)).
- **GPU**: `/sys/class/drm/card*/device/power_dpm_force_performance_level`.
- **Processos**: o `LeitorProcs` lê `/proc/<pid>/stat` e calcula o % de CPU pela diferença de jiffies entre uma leitura e outra. O dono (uid) e a linha de comando só são lidos da primeira vez que o processo aparece, depois ficam em cache pela chave `(pid, início, nome)`. Apps Python aparecem como `python3` no `/proc`, então o `nome_python` troca pelo nome do script.
- **Pressão de memória (PSI)**: `/proc/pressure/memory`, a linha `some avg10`.
- **Logs**: o modo Logs chama o `journalctl` (prioridade warning para cima, em JSON) e classifica as linhas com as `REGRAS_LOG`: falta de memória, app que fechou com erro, GPU que travou, erro de disco, USB, suspensão, serviço que falhou, Wi-Fi... Uma segunda consulta pega os erros (prioridade ≤ 3) que não batem com nenhuma regra e mostra em Outros; cada linha guarda a origem (`_SYSTEMD_UNIT`/`_SYSTEMD_USER_UNIT`: snap, flatpak, app ou serviço). O guarda.log continua no formato antigo e é traduzido só na leitura (`TRADUCOES_EVENTO`).
- **TLP**: se o `/run/tlp` existir, os arquivos de configuração do TLP são lidos uma vez para mostrar o que ele está fazendo.

## Modos

| Modo | Para quê |
|---|---|
| **Principal** (`Normal` no código) | Gráfico grande de 1, 5 ou 15 min com CPU e GPU, previsão de quando chega no limite, marcas dos eventos, congelar, salvar PNG e exportar CSV. Embaixo, a gaveta: uma linha de resumo com ⓘ e, aberta, as subabas Hoje, 7 dias, Bateria, Processos, Núcleos, Eventos e Guarda, que só se atualizam quando estão visíveis. |
| **Jogo** | Detecta o jogo (Minecraft, Steam, Wine/Proton) e protege ele. Medidores em caracteres (CPU e GPU em ▁▂▃▅▇, uso da GPU, RAM e FPS em barras ━━╸──) que se mexem a cada leitura, o mapa de núcleos (do `/proc/stat`, só com ele na tela), um insight do gargalo e os modos Não mexer, Silencioso, Shaders, Equilibrado e Turbo, cada um dizendo o que muda. Sessão, distrações, qual jogo e som ficam numa gaveta; modo mini sempre no topo. |
| **Logs** | O que importa no journal, em linguagem de dev (OOM kill, parada de aplicação, throttle, SIGSTOP/SIGCONT), com o processo, snap, flatpak ou serviço que disparou cada um, e os erros (prioridade ≤ 3) sem regra em Outros. |

Cada modo lembra o próprio tamanho de janela.

## Arquivos de estado e config

Tudo por usuário, nada global:

| Arquivo | O que guarda |
|---|---|
| `~/.config/monitor-temperatura/config.json` | Preferências: modo, tema, cor, limites, gaveta aberta e subaba, "nunca pausar", avisos... |
| `~/.config/monitor-temperatura/bandeja.json` | O que a barra mostra |
| `~/.config/autostart/io.github.aaroncrvl.MonitorTemperatura.desktop` | Criado quando você liga "Iniciar com o sistema" |
| `~/.local/state/monitor-temperatura/guarda.log` | Log de tudo que as contramedidas fizeram (vira as marcas no gráfico e a lista de eventos) |
| `~/.local/state/monitor-temperatura/pausados.json` | Quem está pausado agora. Se o app morrer, na próxima abertura ele retoma esses processos |
| `~/.local/state/monitor-temperatura/distracoes.json`, `travados.json` | O mesmo, para as distrações do modo Jogo e os apps pausados por loop |
| `~/.local/state/monitor-temperatura/historico.json` | Últimos 15 min, para o gráfico não começar vazio |
| `~/.local/state/monitor-temperatura/hoje.json` | Resumo do dia (pico, média, tempo acima de 80°C, pausas e a faixa de meia em meia hora) |
| `~/.local/state/monitor-temperatura/semana.json` | Resumo dos últimos 7 dias |
| `~/.local/state/monitor-temperatura/agora.json` | O momento atual, lido pela barra a cada 3 s |

## Barra e janela conversando

O monitor é uma `Adw.Application` com o id `io.github.aaroncrvl.MonitorTemperatura`, então ele exporta as ações no D-Bus. A barra usa `Gio.DBusActionGroup` para chamar `abrir`, `soneca`, `retomar`, `energia` e `sair`. Se o monitor não estiver rodando, ela abre ele com `--modo <modo>`. Os botões das notificações (Pausar, Nunca pausar) usam as mesmas ações.

O monitor sobe a barra sozinho quando ela está ligada nas preferências, e derruba quando sai.

## Rede de segurança

- Ao sair (pelo menu, Ctrl+Q, SIGTERM ou SIGINT), o app retoma tudo o que pausou e solta o freio da CPU (`encerrar()`).
- Se o processo passar de 350 MiB de memória (`MEMORIA_MAX`), ele salva tudo, retoma os pausados e se reinicia no mesmo PID com `os.execv`.
- Erros dentro do ciclo são impressos e engolidos: um sensor que sumiu não derruba a vigilância.
