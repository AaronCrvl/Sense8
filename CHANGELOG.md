# Changelog

As versões seguem os dias do [plano](docs/plano.md). O detalhe de cada mudança está no histórico do git.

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
