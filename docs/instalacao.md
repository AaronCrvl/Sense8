# Instalação e testes

## Requisitos

Linux com GNOME e Python 3 (eu uso o 3.11, no X11; no Wayland a janela funciona, mas a proteção da janela em foco e o modo mini sempre no topo não). No Debian/Ubuntu:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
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

### Pelo pacote .deb

Baixe o `sense8.deb` da [última release](https://github.com/AaronCrvl/Sense8/releases/latest) e rode `sudo apt install ./sense8.deb`. O app fica em `/usr/share/sense8/`. Para a parte root (opcional): `pkexec sh /usr/share/sense8/sistema/instalar.sh`. Remover o pacote não remove essa parte: ela sai com `sudo rm /usr/local/bin/sense8-energia /etc/polkit-1/rules.d/50-sense8.rules`.

Para montar o pacote você mesmo: `ferramentas/pacote.sh`.

### Pelo código-fonte

```bash
git clone https://github.com/AaronCrvl/Sense8.git Sense8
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

Opções de linha de comando: `--modo Jogo` (abre direto num modo: Principal, Jogo ou Logs) e `--segundo-plano` (abre escondido, só vigiando).

### Parte root (opcional)

O modo de energia e o freio de CPU precisam escrever no `/sys`, o que só o root pode. Para isso tem um ajudante pequeno e uma regra do polkit que libera **só ele**, sem senha, para o seu usuário:

```bash
./install.sh --energia
# ou, depois de instalado:
pkexec sh ~/.local/share/monitor-temperatura/sistema/instalar.sh
```

Sem essa parte, todo o resto funciona e as contramedidas vão direto para a pausa de processos. O que o ajudante aceita e o que a regra libera está explicado em [docs/seguranca.md](seguranca.md).

### Desinstalar

Feche o Sense8 antes (menu > Sair), porque ao sair ele retoma o que pausou e solta o freio.

```bash
./uninstall.sh            # app, ícones, atalho e início automático
./uninstall.sh --tudo     # também apaga histórico e configurações
./uninstall.sh --energia  # também remove a parte root
```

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
