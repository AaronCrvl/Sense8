# Plano: o Sense8 em uma semana

Organizei o desenvolvimento como um plano de uma semana, um tema por dia. Cada dia fecha com o app funcionando e rodando na minha máquina, para eu usar de verdade e sentir o que precisava melhorar no dia seguinte. Tudo feito com desenvolvimento guiado por IA (Claude): eu descrevia o problema, discutia a abordagem, revisava e testava; a IA ajudava a escrever, medir e corrigir.

Os commits seguem essa mesma ordem.

## Dia 1: a base

**Objetivo:** ver a temperatura e não deixar o notebook fritar.

- Ler CPU, GPU e NVMe direto do `/sys/class/hwmon`, sem `lm-sensors`.
- Ler os processos direto do `/proc`, sem `ps` nem `psutil`.
- Contramedidas com `SIGSTOP`/`SIGCONT`: pausa o mais pesado quando passa de 84°C e retoma quando esfria.
- Modos Normal, Gráfico e Jogo.
- Interface nova com cartões, limites ajustáveis e organização dos cartões.

## Dia 2: usar no dia a dia

**Objetivo:** deixar o app rodando o dia inteiro sem atrapalhar.

- Cartão **Hoje** (pico, média, tempo acima de 80°C), salvo entre reinícios.
- Temas, cor de destaque e atalhos de teclado.
- Soneca das contramedidas e segundo plano ao fechar a janela.
- Iniciar com o sistema.
- **Indicador na barra** (GTK3 + AppIndicator), conversando com a janela pelo D-Bus.

## Dia 3: virou Sense8

**Objetivo:** olhar além da temperatura.

- Nome novo e ícone.
- Modo **Logs**: o que importa no journal, em português, sem os milhares de avisos técnicos.
- Cartão de **bateria** (carga, consumo, tempo restante, saúde) e o que o TLP está fazendo.
- Consumo em watts com faixas de referência.
- Animações configuráveis.

## Dia 4: energia e freio

**Objetivo:** frear antes de pausar.

- Ajudante root mínimo (`sense8-energia`) e regra do polkit só para ele.
- Perfis de energia (Desempenho, Equilibrado, Economia, Automático pela bateria).
- **Freio de CPU em degraus** (3,0 → 2,2 → 1,6 GHz): a pausa de processos vira o último recurso.
- Medir o próprio consumo: animações mais leves, menos redesenho.

## Dia 5: acabamento

**Objetivo:** deixar bonito e fácil de ler de relance.

- Barra com bateria, energia e freio; ícones próprios para CPU, GPU e RAM.
- Cartões recolhíveis com uma linha de resumo e a tendência da temperatura.
- O humor da CPU (😊 → 🥵) e uma saudação ao abrir.

## Dia 6: Gráfico, Jogo e a semana

**Objetivo:** dar mais motivo para abrir cada modo.

- Gráfico com previsão, marcas dos eventos, congelar, salvar PNG e exportar CSV.
- Jogo com detecção (Minecraft, Steam, Wine), sessão, turbo, aviso sonoro, distrações e modo mini.
- Cartão **Últimos 7 dias**, "Nunca pausar" e avisos de bateria, GPU/SSD e apps travados em loop.

## Dia 7: contramedidas mais espertas e entrega

**Objetivo:** errar menos o alvo e deixar pronto para outras pessoas.

- Pressão de memória (**PSI**) além da memória disponível.
- Proteção da **janela em foco**, média suavizada do uso de CPU e **anti-vaivém** na retomada.
- Faixa do dia, zonas de cor dos limites e lista de eventos com busca.
- Testes de lógica com `unittest`.
- Instalador por usuário, parte root separada e opcional, documentação.
