# Usando o Sense8

## Recursos

- **Temperatura** da CPU, GPU e SSD (NVMe), RAM e frequência, lidas direto do `/sys` a cada 3 s.
- **Modos**:
  - **Principal**: o gráfico de 1, 5 ou 15 min de CPU e GPU, com previsão de quando chega no limite, marcas dos eventos, salvar PNG e exportar CSV. Embaixo dele, uma gaveta de uma linha (GPU · NVMe · RAM · GHz · watts) com um ⓘ que explica cada número. Um clique abre as subabas Hoje, 7 dias, Bateria, Processos, Núcleos, Eventos e Guarda.
  - **Jogo**: detecta o jogo (Minecraft, Steam, Wine/Proton) e protege ele. Medidores em caracteres (CPU e GPU em ▁▂▃▅▇, uso da GPU, RAM e FPS em barras ━━╸──) que se mexem a cada leitura, o mapa de núcleos (um bloco por thread), um insight do gargalo e os modos Não mexer, Silencioso, Shaders, Equilibrado e Turbo, cada um dizendo o que muda. Sessão, distrações, qual jogo e som ficam numa gaveta; modo mini sempre no topo.
  - **Logs**: o que importa no journal, em linguagem de dev (OOM kill, parada de aplicação, throttle, SIGSTOP/SIGCONT), com o processo, snap, flatpak ou serviço que disparou cada um, e os erros (prioridade ≤ 3) sem regra em Outros. Separado por dia.
- **Tela simples por padrão:** temperatura, o que o app está fazendo, o gráfico dos últimos 5 minutos e quem usa o processador. O resto (gaveta, outras janelas de tempo, GPU no gráfico, medidores do Jogo) aparece em **Mostrar detalhes**.
- **Contramedidas contra calor** (detalhes em [docs/contramedidas.md](contramedidas.md)):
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

## Atalhos

| Atalho | O quê |
|---|---|
| Ctrl+1 … Ctrl+3 | Principal, Jogo e Logs |
| Ctrl+D | Mostrar / esconder os detalhes técnicos |
| Ctrl+I | Abrir / fechar a gaveta de detalhes |
| Ctrl+P | Congelar / soltar o gráfico |
| Ctrl+S | Salvar o gráfico como imagem |
| Ctrl+Shift+E | Exportar os últimos 15 min (CSV) |
| Ctrl+M | Modo mini, sempre no topo (Jogo) |
| Ctrl+N | Nova sessão de jogo |
| Ctrl+F | Buscar nos logs |
| Ctrl+Shift+C | Copiar os logs mostrados |
| Ctrl+, | Ajustar limites |
| Ctrl+Shift+S | Soneca de 30 min |
| Ctrl+Shift+R | Retomar processos pausados |
| Ctrl+? | Todos os atalhos |
| Ctrl+W | Fechar a janela (continua em segundo plano) |
| Ctrl+Q | Sair de vez |
