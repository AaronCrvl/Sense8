# Changelog

As versões seguem os dias do [plano](docs/plano.md). O detalhe de cada mudança está no histórico do git.

## [1.4.1]

### Adicionado
- Pacote `.deb` em cada release, com link de download no README.

### Mudado
- Logo novo: o "8" termômetro, mais cheio, com os arcos do sensor.

## [1.4.0]

### Adicionado
- Contramedida de **prioridade de navegador**: a aba (Firefox/Zen/Chromium) que mais pesa recebe `nice` 10 quando a CPU esquenta, antes de qualquer pausa. Sem root, sem congelar a aba. Ver [contramedidas](docs/contramedidas.md).
- **Quem está usando o processador**: os três programas que mais pesam, pelo nome (Minecraft, Brave, Claude), no Principal e no Jogo.
- **Mostrar detalhes** (Ctrl+D): gaveta, janelas de tempo, medidores e números técnicos só aparecem quando pedidos.
- O gráfico ganhou três faixas de cor; na tela simples elas têm nome (Normal, Quente, Muito quente).
- **Anel térmico** em volta do rosto, com um risco onde começa a pausa.
- Releases no GitHub criadas sozinhas a partir deste changelog (`ferramentas/releases.py`).
- `CLAUDE.md` com o mapa do código e `ferramentas/foto.py`, que fotografa a janela sem roubar o foco.

### Mudado
- Os medidores do Jogo ocupam a largura da janela.
- As telas abrem no modo simples, com frases sem jargão sobre o que está acontecendo.
- As subabas do Principal usam a largura do próprio nome.
- Freio sem vaivém: se esquentar de novo até 1 min depois de soltar, segura 3,0 GHz por 5 min.

### Corrigido
- O app de desktop do Claude (e o que ele abre) podia ser pausado; agora nunca é.
- Sem jogo aberto, o insight da bateria não fala mais em shader.

## [1.3.2]

### Adicionado
- Janelas de **1 h** e **24 h** no gráfico. Saem de um resumo com a média de cada minuto (1.440 pontos, salvo em `resumo.json` a cada 10 min e ao fechar); as de 1 a 15 min continuam com as leituras de 3 s. Nas 24 h a linha junta de 5 em 5 minutos (288 pontos), então o desenho continua leve.

### Corrigido
- Popovers de Energia e Contramedidas mudavam de tamanho a cada leitura (rótulo com quebra sem largura máxima): o clique para fechar falhava às vezes e a janela engasgava.

## [1.3.1]

### Adicionado
- Modo **Shaders** (no Jogo e no modo de energia): CPU até 3,0 GHz, EPP equilibrado e GPU automática. Na GPU integrada, CPU e GPU dividem energia e calor; conter a CPU sobra mais para o shader.
- Insights: jogando na bateria, GPU no máximo com a CPU quente (sugere o Shaders) e GPU no máximo com duas telas ligadas.
- FPS do MangoHud de jogos em Flatpak (config em `~/.var/app/<id>/config/MangoHud`); entre os logs vivos, o do jogo (java) ganha do launcher.

## [1.3.0]

### Mudado
- **Jogo minimalista**: o gráfico saiu e entraram medidores em caracteres. CPU e GPU em blocos ▁▂▃▅▇ coloridos pela faixa, uso da GPU, RAM e FPS em barras ━━╸──. A coluna nova cresce e as barras andam a cada leitura (6 quadros, ~240 ms; nada roda entre uma leitura e outra).
- A chave Turbo virou um **seletor de modos** (Não mexer, Silencioso, Equilibrado, Turbo) que mostra o que cada um muda: limite da CPU, EPP, nível da GPU e o efeito esperado. Quem tinha o Turbo ligado continua no Turbo.
- Sessão, distrações, qual jogo proteger e o som foram para uma gaveta, como no Principal.
- **Logs em linguagem de dev**: OOM kill, parada de aplicação (core dump, segfault), GPU reset, erro de I/O, falha de serviço. Nos eventos, "freio" virou **CPU throttle** e "pausou/retomou" viraram **parada de processo (SIGSTOP)** e **processo retomado (SIGCONT)**. O guarda.log não muda; a tradução é feita na leitura, então o histórico antigo também aparece no formato novo.

### Adicionado
- **Insight** no Jogo: uma frase com o que segura o desempenho agora (throttle, GPU no máximo, gargalo na CPU, FPS no teto da tela, RAM alta).
- **FPS** lido do log do MangoHud, quando ele está configurado (o Linux não expõe o FPS de um jogo de fora dele). Sem MangoHud, aparece a taxa da tela e como ligar.
- Uso da GPU (%) lido do amdgpu.
- **Origem de cada log**: o processo, snap, flatpak ou serviço que disparou.
- Logs um nível acima: erros (prioridade ≤ 3) sem regra aparecem em **Outros**. Novas regras: OOM do userspace, hung task, soft lockup, app sem resposta e snap que caiu.
- O throttle registra o processo que mais pesava quando entrou.

## [1.2.0]

Feito para bater o olho e fechar: o gráfico é a tela, o resto só aparece quando você pede.

### Mudado
- **Normal e Gráfico viraram um modo só, o Principal** (Ctrl+1). Jogo e Logs passaram para Ctrl+2 e Ctrl+3. Configurações e atalhos antigos que apontam para "Gráfico" abrem o Principal.
- O gráfico ocupa a tela e ficou mais suave: curva arredondada (sem passar do pico real), preenchimento que some até o chão, grade e linhas de limite mais leves.
- Contramedidas e modo de energia saíram do rodapé e viraram **dois ícones no cabeçalho**, que ficam na cor de destaque quando ligados e abrem as chaves num popover.
- Os cartões viraram as subabas da gaveta. Saiu a organização dos cartões (mover, minimizar e esconder).

### Adicionado
- **Gaveta embaixo do gráfico**: fechada, é uma linha só (GPU · NVMe · RAM · GHz · watts da bateria), colorida só quando algo pede atenção. Um clique abre as subabas Hoje, 7 dias, Bateria, Processos, Eventos e Guarda. Ctrl+I abre e fecha, e o Esc fecha.
- **Ícone ⓘ** na gaveta, que explica cada número na hora. Por exemplo: "8,4 W: quanto o notebook puxa da bateria agora, nível bom, o que costuma ser navegar e escrever".
- Ponto de agora no gráfico, com brilho e uma etiqueta com o valor (e a GPU, se estiver à mostra).
- A aba Processos mostra os 5 mais pesados.
- A gaveta lembra se ficou aberta e em qual aba.

### Desempenho
- As subabas só se atualizam com a gaveta aberta e na aba visível.

## [1.1.0]

### Adicionado
- **Barra lateral de navegação** com um botão por modo, que recolhe para só ícones (F9) e lembra como você deixou. A pílula no topo continua como opção.
- Indicador do modo ativo na barra (faixa e fundo na cor de destaque, com transição).
- Temperatura da CPU sempre à vista no pé da barra, colorida pela faixa.
- Selos na barra: quantos processos estão pausados (Normal) e um ponto quando tem jogo rodando (Jogo).
- Popover de **Aparência** (Ctrl+Shift+A) com bolinhas de tema e de cor, navegação e densidade. Tema e destaque saíram do menu, que ficou mais enxuto.
- Temas **Grafite**, **Meia-noite** (preto puro) e **Papel** (claro e quente).
- Cores de destaque Rosa, Âmbar, Menta e Ardósia, e a **Térmica**, que muda com a temperatura da CPU.
- A cor de destaque vale no app todo: chaves, seleções e foco.
- Densidade **Compacta**.
- Barra da temperatura em degradê térmico.
- Cartões com realce ao passar o mouse.
- Cartões entram em cascata ao abrir a janela (uma vez; nada fica rodando).
- O herói pisca três vezes quando a CPU entra na faixa quente.
- Linha embaixo do cabeçalho só quando o conteúdo está rolado.
- Transição de modo **Sobrepor** e animações **Seguir o sistema** (respeita o "reduzir animações" do GNOME).

## [1.0.1]

### Corrigido
- Serviços da sessão que não começam com `gnome-` (`dconf-service`, `gjs`, `goa-*`, `gcr-*`, `obexd`, `ssh-agent`, `p11-kit-server`) entraram na lista de quem nunca é pausado. Pausar o `dconf-service` ou as notificações (`gjs`) travava outros apps sem aparecer na lista.

## [1.0.0]

Primeira versão publicada.

### Adicionado
- Instalador por usuário (`install.sh`) e desinstalador (`uninstall.sh`), com a parte root opcional e separada.
- O `sistema/instalar.sh` preenche a regra do polkit com o usuário que chamou o `pkexec`/`sudo`, em vez de um nome fixo.
- Modelo do atalho (`.desktop`) preenchido pelo instalador.
- Testes de lógica com `unittest`.
- Documentação: arquitetura, contramedidas, segurança e plano.

## Dia 7: contramedidas mais espertas
- Pressão de memória (PSI) também conta como memória baixa.
- A janela em foco nunca é pausada (mas o build num terminal dentro dela pode ser).
- Alvo escolhido pela média suavizada do uso de CPU; anti-vaivém na retomada.
- Detecção de jogos do Wine (Lutris, Heroic, Bottles).
- Faixa do dia, zonas de cor nos limites, lista de eventos com busca, Esc desfaz o que estiver aberto.
- Marcas de retomada e pausa na barra da CPU; logs separados por dia.

## Dia 6: Gráfico, Jogo e a semana
- Cartão Últimos 7 dias, "Nunca pausar", busca e cópia nos logs, exportar CSV.
- Avisos de bateria, GPU/SSD quentes e apps travados em loop.
- Gráfico com previsão, marcas de eventos, congelar e salvar PNG.
- Jogo com sessão, turbo, aviso sonoro, distrações e modo mini.
- Nomes dos apps Python na lista de processos.

## Dia 5: acabamento
- Barra com bateria, energia, freio e ícones de CPU, GPU e RAM.
- Cartões recolhíveis com resumo e tendência.
- Humor da CPU e saudação ao abrir.

## Dia 4: energia e freio
- Ajudante root `sense8-energia` e regra do polkit.
- Perfis de energia e freio de CPU em degraus.
- Animações mais leves.

## Dia 3: Sense8
- Nome novo e ícone.
- Modo Logs, cartão de bateria, TLP, consumo em watts e animações.

## Dia 2: dia a dia
- Cartão Hoje, temas, atalhos, soneca, segundo plano e iniciar com o sistema.
- Indicador na barra.

## Dia 1: a base
- Temperatura da CPU, GPU e NVMe; contramedidas com SIGSTOP/SIGCONT.
- Modos Normal, Gráfico e Jogo; cartões e limites ajustáveis.
