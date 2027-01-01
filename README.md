# Sense8

Monitor de temperatura para Linux, com contramedidas automáticas contra o calor. Ele freia a CPU e pausa processos antes que o notebook chegue ao limite.

**Python 3 · GTK4 · libadwaita · D-Bus · polkit · `/proc` e `/sys`**

| Principal | Núcleos | Jogo |
|---|---|---|
| ![Principal](docs/imagens/principal.png) | ![Núcleos](docs/imagens/principal-detalhes.png) | ![Jogo](docs/imagens/jogo.png) |

## Problema e solução

Meu notebook esquentava até travar durante jogos e builds. O Sense8 lê os sensores a cada 3 s e reage em degraus:

1. freia a frequência da CPU (3,0 → 2,2 → 1,6 GHz) e, se esquentar de novo logo depois de soltar, segura o freio por 5 min;
2. baixa a prioridade da aba de navegador mais pesada;
3. se não for suficiente, pausa o processo mais pesado, sem matar nada;
4. quando a temperatura cai, retoma tudo, um processo por vez.

## O que dá para ver

- **Gráfico** de 1 min a 24 h, com as linhas de limite.
- **Anel térmico** em volta do rosto, com um risco onde começa a pausa.
- **Núcleos:** um bloco por thread, que mostra quando o programa está preso em poucos núcleos.
- **Modo Jogo:** medidores em caracteres, uma frase sobre o que segura o desempenho e os modos de energia.
- **Logs** do sistema traduzidos para linguagem de dev.

## Resultados nesta máquina

Notebook Vaio VJFE69F11X, Ryzen 7 5825U (16 threads), GPU integrada e 7,2 GiB de RAM. Os números saem dos registros do próprio Sense8 (`guarda.log` e o resumo de cada dia), lidos em 01/01/2027.

| O que foi medido | Resultado |
|---|---|
| Acionamentos do freio de CPU desde dezembro de 2026 | 253 |
| Efeito típico de um acionamento (medianas) | de 87 °C para 70,5 °C em 33 s |
| Processos pausados enquanto o freio atuava | nenhum |
| Pausas nos 7 dias de 25 a 31/12 | 0, mesmo com picos de 90 °C em dois deles |
| Tempo acima de 80 °C nesses 7 dias | 46 min, 37 deles em 30/12 |
| Quem mais pesava quando o freio entrou | `java`, em 113 acionamentos |
| Custo do monitor em segundo plano | 0,29% de CPU e 74 MiB (versão 1.4) |

Na prática, nesses 253 acionamentos bastou baixar o clock: nenhum programa precisou ser congelado enquanto o freio atuava.

**O que esses números não mostram:**

- Não há medição desta máquina sem o Sense8, então não dá para dizer quantos graus ele economiza em relação a não ter nada.
- A queda de temperatura também inclui os casos em que a carga acabou sozinha.
- Em 159 dos 253 acionamentos, o freio voltou menos de 1 min depois de soltar. A versão 1.4 ataca esse vaivém, mas o efeito dela ainda não foi medido.

## Destaques técnicos

- **Sem dependências de monitoramento:** processos e sensores lidos direto do `/proc` e do `/sys`, sem `psutil` nem `lm-sensors`.
- **Contramedidas seguras:**
  - `SIGSTOP`/`SIGCONT` com retomada escalonada e anti-vaivém;
  - nunca pausa a janela em foco, o jogo, a sessão gráfica ou o app do Claude.
- **Privilégio mínimo:** um ajudante root aceita só uma lista fechada de valores, liberado por uma regra do polkit ([segurança](docs/seguranca.md)).
- **Leve de verdade:** 0,3% de CPU e cerca de 74 MiB em segundo plano, medidos a cada mudança.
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
