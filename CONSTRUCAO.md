# Como eu construí o Sense8

Pair programming com IA (Claude): eu defini o problema, as restrições e a direção, revisei cada entrega e testei na minha máquina. A IA implementou dentro dessas regras.

## Regras do projeto

- **Leveza medida:** CPU e PSS medidos antes e depois de cada mudança.
- **Zero dependências extras:** tudo lido direto do `/proc` e do `/sys` (sem `psutil` nem `lm-sensors`).
- **Nunca matar processo:** pausar com `SIGSTOP` e retomar com `SIGCONT`.
- **Root mínimo:** ajudante com lista fechada de valores, liberado por uma regra do polkit.
- **Meu padrão de código:** nomes em PT-BR, regiões, comentários curtos.
- **Backup a cada etapa:** são esses backups que formam o histórico do git.

## Comandos

### Origem

1. `Monitore a temperatura enquanto eu jogo e ajuste o sistema para mantê-la estável.`
2. `Feche os processos que pressionam memória. Continue monitorando.`
3. `Transforme o que funcionou em script.`

Esse script virou o Monitor de Temperatura.

### Interface e uso diário

4. `Refatore a UI: layout limpo, sem texto solto. Temperatura principal fixa no topo durante a rolagem.`
5. `Implemente 5 melhorias: tema, controles e qualidade de vida. Documente o que mudou.`
6. `Gráfico do último minuto interativo (hover → temperatura × hora). Fonte principal mais sóbria. Versão mínima na barra de tarefas, configurável, abrindo a janela completa sob demanda.`

### Energia e contramedidas

7. `Integre os perfis do TLP como opção ao lado das contramedidas. Varra o sistema e otimize as contramedidas.`
8. `Ícone de logs distinto do de opções. Informação escondida por padrão, aberta pelo usuário. Mais 3 melhorias.`
9. `Gráfico e Jogo: 5 funcionalidades cada, foco em qualidade de vida.`

### Maturidade

10. `Sincronize o Sense8 com os ajustes feitos no sistema.`
11. `10 funcionalidades significativas.`
12. `10 melhorias de UI.`
13. `20 melhorias de UI e 10 otimizações nos controles e nas contramedidas.`

### Publicação

14. `Estruture como repositório: docs, testes, instalador e histórico do git.`

## Build

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
git clone <url-do-repo> Sense8 && cd Sense8
python3 src/monitor.py          # rodar sem instalar
./install.sh                    # instalar em ~/.local
./install.sh --energia          # + ajudante root (polkit)
python3 -m unittest             # testes
```

Detalhes: [arquitetura](docs/arquitetura.md) · [contramedidas](docs/contramedidas.md) · [segurança](docs/seguranca.md)
