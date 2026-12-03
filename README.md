# Sense8

Monitor de temperatura, bateria e logs para Linux (GNOME), com contramedidas automáticas contra calor. Feito em Python com GTK4 e libadwaita.

<p align="center">
  <img src="docs/imagens/normal.png" width="420" alt="Modo Normal">
</p>

## Por que eu fiz isso

O Sense8 nasceu como um app Linux para resolver um problema meu: meu notebook esquenta fácil e eu queria ver o que estava acontecendo e, principalmente, que ele se virasse sozinho antes de chegar no limite. Ele faz parte de um conjunto de apps pequenos que fui criando para melhorar o meu próprio ambiente de trabalho, todos desenvolvidos com o apoio de IA (Claude).

Também foi um projeto de aprendizado. Sou dev C#/.NET, e aqui quis explorar o desenvolvimento guiado por IA numa linguagem e num ecossistema diferentes do meu dia a dia: Python, GTK4/libadwaita, `/proc`, `/sys`, D-Bus e polkit. Eu definia o problema, discutia a abordagem, revisava e testava na minha máquina; a IA ajudava a escrever, medir e corrigir. E, claro, ele entra no meu portfólio.

O plano de desenvolvimento, dividido em uma semana, está em [docs/plano.md](docs/plano.md).

## Como eu construí

Conduzi o Sense8 em pair programming com IA: eu defini o problema, as restrições e a direção; a IA escreveu sob essas regras; e eu revisei, medi e testei cada etapa. Os comandos que dei, etapa por etapa, e o passo a passo para montar o app do zero estão em **[CONSTRUCAO.md](CONSTRUCAO.md)**.

Resumo do caminho:

1. **Origem:** monitorar a temperatura enquanto eu jogava virou um script, e o script virou o Monitor.
2. **Uso diário:** interface aconchegante com a temperatura fixa no topo, temas, cartão Hoje e indicador na barra.
3. **Energia:** modos do TLP, freio de CPU em degraus com um ajudante root mínimo e o nome Sense8.
4. **Maturidade:** histórico da semana, avisos, contramedidas adaptativas e proteção da janela em foco.
5. **Projeto:** documentação, testes, instalador e histórico do git.

## Prints

| Normal | Gráfico | Jogo |
|---|---|---|
| ![Normal](docs/imagens/normal.png) | ![Gráfico](docs/imagens/grafico.png) | ![Jogo](docs/imagens/jogo.png) |

| Logs | Limites |
|---|---|
| ![Logs](docs/imagens/logs.png) | ![Limites](docs/imagens/limites.png) |

## Recursos

- **Temperatura** da CPU, GPU e SSD (NVMe), RAM e frequência, lidas direto do `/sys` a cada 3 s.
- **Modos**:
  - **Normal**: cartões que dá para arrastar, recolher e esconder (Hoje, Últimos 7 dias, Bateria, Gráfico, Guarda, Eventos, Maior uso de CPU).
  - **Gráfico**: 1, 5 ou 15 min de CPU e GPU, previsão de quando chega no limite, marcas dos eventos, salvar PNG e exportar CSV.
  - **Jogo**: detecta o jogo (Minecraft, Steam, Wine/Proton) e protege ele, conta a sessão, tem turbo, aviso sonoro, pausa de distrações e modo mini sempre no topo.
  - **Logs**: só o que importa do journal (falta de memória, app que fechou com erro, GPU que travou, disco, USB, suspensão...), em português e separado por dia.
- **Contramedidas contra calor** (detalhes em [docs/contramedidas.md](docs/contramedidas.md)):
  - freio da frequência da CPU em degraus (3,0 → 2,2 → 1,6 GHz);
  - se não adiantar, pausa o processo mais pesado com `SIGSTOP`, sem matar nada;
  - retomada um por vez quando esfria, com anti-vaivém;
  - nunca pausa a janela que você está usando, o jogo protegido, a sessão gráfica nem o que você marcar como "Nunca pausar";
  - soneca segura: se passar do limite vermelho, a soneca é cancelada.
- **Avisos**: memória baixa (incluindo pressão de memória, PSI), bateria em 20%/10% (e 80% carregando), GPU e SSD quentes, apps travados em loop.
- **Energia**: perfis Desempenho, Equilibrado, Economia e Automático (pela bateria), convivendo com o TLP.
- **Cartões Hoje e Últimos 7 dias**: pico, média, tempo acima de 80°C e pausas, com a faixa do dia de meia em meia hora.
- **Indicador na barra** com a temperatura, menu com o resumo e atalhos para os modos e a soneca.
- Temas claro/escuro, cor de destaque e atalhos de teclado.
- Leve: lê tudo direto do `/proc` e do `/sys`, só varre os processos quando precisa e não desenha nada com a janela escondida.

## Requisitos

Linux com GNOME e Python 3 (eu uso o 3.11, no X11; no Wayland a janela funciona, mas a proteção da janela em foco e o modo mini sempre no topo não). No Debian/Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
```

- `gir1.2-ayatanaappindicator3-0.1`: só para o indicador na barra. No GNOME também precisa da extensão [AppIndicator](https://extensions.gnome.org/extension/615/appindicator-support/) (no Ubuntu já vem).
- Opcionais:
  - `xdotool`: proteger a janela em foco das contramedidas (X11);
  - `wmctrl`: modo mini sempre no topo (X11);
  - `pulseaudio-utils` (`paplay`): aviso sonoro de calor no modo Jogo;
  - `tlp`: o Sense8 mostra o que o TLP está fazendo e convive com ele.
- O modo Logs usa o `journalctl` (systemd). Para ver os logs do kernel, seu usuário precisa estar no grupo `adm` ou `systemd-journal`.

### Limitação de hardware

Eu fiz o Sense8 para o meu notebook, que é **AMD**. Os sensores são procurados pelo nome no `/sys/class/hwmon`:

| Peça | Nome do sensor |
|---|---|
| CPU | `k10temp` (AMD Ryzen) |
| GPU | `amdgpu` |
| SSD | `nvme` |

Em máquinas Intel ou com placa NVIDIA, a CPU/GPU aparecem como `--` e as contramedidas de calor ficam paradas, porque não têm leitura. Para adaptar, é só trocar os nomes na primeira linha do `atualizar()` em `src/monitor.py` (por exemplo, `coretemp` na CPU Intel). Para ver os nomes da sua máquina:

```bash
cat /sys/class/hwmon/hwmon*/name
```

O freio de CPU também depende do `cpufreq` com `energy_performance_preference` (amd-pstate ou intel_pstate), e o nível da GPU, do `power_dpm_force_performance_level` (AMD).

## Instalação

```bash
git clone <url-do-repo> Sense8
cd Sense8
./install.sh
```

O `install.sh` instala só para o seu usuário, sem root:

- o app e o indicador em `~/.local/share/monitor-temperatura/`;
- os ícones em `~/.local/share/icons/hicolor/`;
- o atalho no menu em `~/.local/share/applications/`.

Depois é só procurar **Sense8** no menu, ou rodar:

```bash
python3 ~/.local/share/monitor-temperatura/monitor.py
```

Opções de linha de comando: `--modo Gráfico` (abre direto num modo) e `--segundo-plano` (abre escondido, só vigiando).

### Parte root (opcional)

O modo de energia e o freio de CPU precisam escrever no `/sys`, o que só o root pode. Para isso tem um ajudante pequeno e uma regra do polkit que libera **só ele**, sem senha, para o seu usuário:

```bash
./install.sh --energia
# ou, depois de instalado:
pkexec sh ~/.local/share/monitor-temperatura/sistema/instalar.sh
```

Sem essa parte, todo o resto funciona e as contramedidas vão direto para a pausa de processos. O que o ajudante aceita e o que a regra libera está explicado em [docs/seguranca.md](docs/seguranca.md).

### Desinstalar

Feche o Sense8 antes (menu > Sair), porque ao sair ele retoma o que pausou e solta o freio.

```bash
./uninstall.sh            # app, ícones, atalho e início automático
./uninstall.sh --tudo     # também apaga histórico e configurações
./uninstall.sh --energia  # também remove a parte root
```

## Atalhos

| Atalho | O quê |
|---|---|
| Ctrl+1 … Ctrl+4 | Modo Normal, Gráfico, Jogo e Logs |
| Ctrl+P | Congelar / soltar o gráfico |
| Ctrl+S | Salvar o gráfico como imagem |
| Ctrl+Shift+E | Exportar os últimos 15 min (CSV) |
| Ctrl+M | Modo mini, sempre no topo (Jogo) |
| Ctrl+N | Nova sessão de jogo |
| Ctrl+F | Buscar nos logs |
| Ctrl+Shift+C | Copiar os logs mostrados |
| Ctrl+O | Organizar cartões |
| Ctrl+, | Ajustar limites |
| Ctrl+E | Abrir / recolher todos os cartões |
| Ctrl+Shift+S | Soneca de 30 min |
| Ctrl+Shift+R | Retomar processos pausados |
| Ctrl+? | Todos os atalhos |
| Ctrl+W | Fechar a janela (continua em segundo plano) |
| Ctrl+Q | Sair de vez |

## Testes

Os testes cobrem a lógica que não depende da tela: freio, escolha do alvo, retomada um por vez, anti-vaivém, janela em foco, detecção de jogo do Wine, cartões Hoje e Últimos 7 dias, avisos de bateria e de loop. Usam só o `unittest` e apontam todo o estado para uma pasta temporária, então não mexem no seu `~/.local/state` nem no `~/.config`.

```bash
python3 -m unittest -v
```

Precisam dos mesmos pacotes do app (`python3-gi`, GTK4 e libadwaita), mas não precisam de tela.

## Estrutura

```
src/        monitor.py (o app) e bandeja.py (o indicador na barra)
sistema/    ajudante root de energia, regra do polkit e instalador da parte root
data/       ícones e o modelo do atalho (.desktop)
tests/      testes de lógica (unittest)
docs/       arquitetura, contramedidas, segurança, plano e prints
```

## Documentação

- [Arquitetura](docs/arquitetura.md): o ciclo de 3 s, a leitura do `/proc` e do `/sys`, os modos e os arquivos de estado.
- [Contramedidas](docs/contramedidas.md): freio, pausa, retomada, anti-vaivém, janela em foco, PSI e soneca segura.
- [Segurança](docs/seguranca.md): a parte root e a regra do polkit.
- [Plano](docs/plano.md): o desenvolvimento dividido em uma semana.
- [CHANGELOG](CHANGELOG.md)

## Licença

[MIT](LICENSE)
