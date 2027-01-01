# Sense8

Monitor de temperatura com contramedidas (Python, GTK4 + libadwaita 1.2, GNOME 43, X11). PT-BR em nomes, textos e commits.

## Não leia o monitor.py inteiro

`src/monitor.py` tem ~5 mil linhas. Ache o trecho e leia só ele:

```bash
grep -nE '^(class |def |# (end)?region)' src/monitor.py   # mapa
grep -nE '^    def |^    # (end)?region' src/monitor.py    # métodos da janela
```

| Quero mexer em | Onde |
|---|---|
| Limites, listas de quem nunca pausa | constantes no topo |
| Temas e estilo | `TEMAS_CSS`, `CSS` |
| Sensores, bateria, energia, freio; frases e nomes da tela simples | regions `Leitura simples`, `Bateria`, `Energia` |
| Quem é pausado | regions `Processos` e `Contramedidas` |
| Desenhos em cairo | `Grafico`, `AnelTermico`, `UsoProgramas`, `FaixaDia` |
| Telas | `pagina_principal`, `pagina_jogo`, `pagina_logs`, `atualizar_telas` |

O estado atual do app rodando está em `~/.local/state/monitor-temperatura/agora.json` e o que ele fez em `guarda.log`.

## Comandos

```bash
python3 -m unittest                                           # testes, sem tela
ferramentas/foto.py <saida> Jogo Normal:detalhes=sim        # PNG da janela, sem roubar foco
./install.sh                                                  # instala; a instância em 2º plano só muda depois de reiniciar
```

## Cuidados

- Teste nunca chama o `pkexec`, nunca pausa processo e nunca usa o `APP_ID` real (isso só ativa o app que já está aberto).
- Não use `pkill -f monitor.py`: o padrão casa com o próprio shell. Pegue o pid antes.
- Leveza é requisito: meça CPU e PSS antes e depois. Animação redesenha a janela inteira.
- Aba nova ou rótulo grande pode alargar a janela mínima: confira com a foto.
- Toda lógica nova fica em função pura, com teste.
- A tela padrão é simples, sem jargão: informação técnica só atrás de "Mostrar detalhes".

## Commits

Um assunto por commit: emoji + frase em PT-BR; corpo em tópicos só quando precisar. Quem faz o push é o dono.
