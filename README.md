# Sense8

Monitor de temperatura para Linux, com contramedidas automáticas contra o calor. Ele freia a CPU e pausa processos antes que o notebook chegue ao limite.

**Python 3 · GTK4 · libadwaita · D-Bus · polkit · `/proc` e `/sys`**

| Principal | Principal com detalhes | Jogo |
|---|---|---|
| ![Principal](docs/imagens/principal.png) | ![Detalhes](docs/imagens/principal-detalhes.png) | ![Jogo](docs/imagens/jogo.png) |

## Problema e solução

Meu notebook esquentava até travar durante jogos e builds. O Sense8 lê os sensores a cada 3 s e reage em degraus:

1. freia a frequência da CPU (3,0 → 2,2 → 1,6 GHz);
2. se não for suficiente, pausa o processo mais pesado, sem matar nada;
3. quando a temperatura cai, retoma tudo, um processo por vez.

## Destaques técnicos

- **Sem dependências de monitoramento:** processos e sensores lidos direto do `/proc` e do `/sys`, sem `psutil` nem `lm-sensors`.
- **Contramedidas seguras:**
  - `SIGSTOP`/`SIGCONT` com retomada escalonada e anti-vaivém;
  - nunca pausa a janela em foco, o jogo ou a sessão gráfica.
- **Privilégio mínimo:** um ajudante root aceita só uma lista fechada de valores, liberado por uma regra do polkit ([segurança](docs/seguranca.md)).
- **Leve de verdade:** 0,2% de CPU e cerca de 96 MiB em segundo plano, medidos a cada mudança.
- **Dois processos:**
  - a janela em GTK4;
  - o indicador na barra, em GTK3 + AppIndicator.
  - Os dois conversam pelo D-Bus.
- **Testes** com `unittest` para a lógica das contramedidas, sem precisar de tela.

## Rodar

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
git clone <url-do-repo> Sense8 && cd Sense8
./install.sh          # ou, sem instalar: python3 src/monitor.py
python3 -m unittest
```

Feito para hardware AMD (`k10temp`/`amdgpu`). Requisitos completos e adaptação para Intel em [docs/instalacao.md](docs/instalacao.md).

## Documentação

| | |
|---|---|
| [Como eu construí](CONSTRUCAO.md) | método, comandos dados à IA e build |
| [Uso](docs/uso.md) | recursos e atalhos |
| [Instalação](docs/instalacao.md) | requisitos, parte root, testes e estrutura |
| [Arquitetura](docs/arquitetura.md) | ciclo de leitura, modos e estado |
| [Contramedidas](docs/contramedidas.md) | freio, pausa e retomada |
| [Segurança](docs/seguranca.md) | ajudante root e polkit |
| [Plano](docs/plano.md) · [CHANGELOG](CHANGELOG.md) | evolução do projeto |

## Sobre

Sou dev C#/.NET, e aqui quis sair do meu ecossistema: Python, GTK e as interfaces do Linux. Usei IA em pair programming: eu defini o problema, as restrições e a arquitetura, e revisei e testei cada entrega. O processo está em [CONSTRUCAO.md](CONSTRUCAO.md).

Licença [MIT](LICENSE).
