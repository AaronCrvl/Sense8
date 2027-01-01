<p align="center"><img src="data/icons/hicolor/scalable/apps/io.github.aaroncrvl.MonitorTemperatura.svg" width="128" alt="Logo do Sense8"></p>

# Sense8

Monitor de temperatura para Linux, com contramedidas automáticas contra o calor. Ele freia a CPU e pausa processos antes que o notebook chegue ao limite.

**Python 3 · GTK4 · libadwaita · D-Bus · polkit · `/proc` e `/sys`**

## Baixar e testar

**[⬇ Baixar para Linux (.deb)](https://github.com/AaronCrvl/Sense8/releases/latest/download/sense8.deb)**

Para Debian 12+ e Ubuntu 23.04+. Na pasta do download:

```bash
sudo apt install ./sense8.deb
```

Depois procure **Sense8** no menu. Para remover: `sudo apt remove sense8`.

A leitura de temperatura é feita para hardware AMD. Em Intel ou NVIDIA a CPU e a GPU aparecem como `--` ([detalhes](docs/instalacao.md#limitação-de-hardware)).

| Principal | Com detalhes | Jogo |
|---|---|---|
| ![Principal](docs/imagens/principal.png) | ![Detalhes](docs/imagens/principal-detalhes.png) | ![Jogo](docs/imagens/jogo.png) |

## Por que fiz

Meu notebook esquentava até travar jogando e compilando. O Sense8 olha a temperatura a cada 3 segundos e age antes disso:

1. deixa o processador um pouco mais lento;
2. diminui a prioridade da aba mais pesada do navegador;
3. se não bastar, pausa o programa mais pesado, sem fechar nada;
4. quando esfria, volta tudo ao normal.

## O que ele mostra

- Como está a temperatura e o que ele está fazendo.
- Quem está usando o processador, pelo nome: Minecraft, navegador, VS Code.
- Um modo Jogo, com uma dica do que está segurando o desempenho.
- O resto (histórico, bateria, processos, medidores) só se você pedir, em **Mostrar detalhes**.

## Na minha máquina

Testado em um Ryzen 7 de 16 threads com 8 GB.

- O processador foi desacelerado 253 vezes. Em geral, caiu de 87 °C para 70 °C em cerca de 30 segundos.
- Nesse meio tempo, nenhum programa precisou ser pausado.
- Em segundo plano ele usa menos de 1% do processador e uns 75 MB de memória.

Não medi a máquina sem o Sense8, então não sei dizer quantos graus ele economiza.

## Como é por dentro

- Lê tudo direto do Linux, sem instalar ferramentas de sensor.
- Nunca pausa o que você está usando: a janela da frente, o jogo, o sistema ou o Claude.
- A parte que precisa de administrador só aceita uma lista fechada de comandos ([segurança](docs/seguranca.md)).
- A lógica de proteção tem testes.

## Rodar pelo código-fonte

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
git clone https://github.com/AaronCrvl/Sense8.git && cd Sense8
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
