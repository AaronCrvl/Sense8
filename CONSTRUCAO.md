# Como eu construí o Sense8

Este documento conta como o Sense8 saiu do papel: o método que usei, os comandos que dei à IA em cada etapa e o passo a passo para montar o app do zero. Não está tudo aqui (foram dezenas de idas e vindas), mas estão os comandos que definiram o rumo do projeto.

## O método

Trabalhei em **pair programming com IA** (Claude). Eu fiquei com a parte de produto e de engenharia: definir o problema, escolher a abordagem, impor as restrições, revisar cada mudança e testar na minha máquina. A IA ficou no teclado: escrevia, media e corrigia sob essas regras.

As regras que impus desde o começo, e que valeram para todas as etapas:

- **Leveza medida, não estimada.** Toda mudança tinha que ser medida em CPU e memória (PSS) antes e depois. Um monitor que esquenta a máquina não serve para nada.
- **Sem dependências desnecessárias.** Nada de `psutil`, `lm-sensors` ou `ps`: tudo lido direto do `/proc` e do `/sys`.
- **Nunca matar processo.** As contramedidas pausam (`SIGSTOP`) e retomam (`SIGCONT`). Nada se perde.
- **Root mínimo.** Só um ajudante pequeno, que aceita uma lista fechada de valores, liberado por uma regra do polkit.
- **Meu estilo de código.** Nomes em português, regiões, comentários curtos. A IA se adapta ao meu código, não o contrário.
- **Backup antes de cada etapa.** Cada versão anterior ficou guardada (`monitor.py.antes-*`), e foi com elas que remontei o histórico do git.

## Os comandos

### Origem: um problema real

Tudo começou com o notebook esquentando enquanto eu jogava. Os primeiros comandos ainda nem eram sobre um app:

1. > Vou começar a jogar. Monitore a temperatura e faça os ajustes necessários para manter o sistema estável.
2. > Feche os outros apps que possam afetar a memória e continue monitorando a temperatura.
3. > Gere um script com o que você fez para rodar o Minecraft. Funcionou, e a temperatura ficou baixa.

O que funcionava como roteiro manual virou o **Monitor de Temperatura**: ler os sensores, achar o processo mais pesado e pausá-lo antes do limite.

### Etapa 1: interface e uso diário

4. > Melhore a interface do Monitor. Quero algo aconchegante, sem textos soltos e desorganizados. E resolva a rolagem: ao descer a tela eu perco a temperatura principal, e ela deveria ficar fixa.
5. > Pense em 5 funcionalidades e melhorias (tema, controles melhores, qualidade de vida), aplique e depois descreva o que fez.
6. > Melhore o ícone e torne o gráfico do último minuto interativo: ao passar o mouse, mostre temperatura × hora. Troque a fonte da medida principal por algo mais sério. E crie uma versão minimalista que fique na barra de tarefas, onde eu escolha o que aparece e abra a janela completa só quando precisar.

Daqui saíram o cartão **Hoje**, os temas, a soneca, o segundo plano e o **indicador na barra** (GTK3 + AppIndicator, conversando com a janela pelo D-Bus).

### Etapa 2: energia e contramedidas

7. > Traga os modos de bateria do TLP para o programa, como uma opção ao lado das contramedidas. Faça uma varredura completa do sistema para melhorar e otimizar as contramedidas.
8. > Troque o ícone de logs, que está igual ao de opções. Deixe a interface mais harmônica: temos muita informação, e a regra é que ela fique escondida e só se abra quando o usuário quiser. Pense em mais 3 melhorias e aplique.
9. > Melhore as páginas de Gráfico e de Jogo: 5 funcionalidades úteis para cada uma e melhorias consideráveis de interface, pensando em qualidade de vida.

Foi aqui que nasceu o **freio de CPU em degraus** (3,0 → 2,2 → 1,6 GHz), com o ajudante root e a regra do polkit, e que o app ganhou o nome **Sense8**.

### Etapa 3: maturidade

10. > Atualize o Sense8 com os ajustes que foram feitos no sistema.
11. > Adicione 10 funcionalidades e melhorias significativas ao Sense8.
12. > Faça 10 melhorias na interface.
13. > Faça 20 melhorias significativas na interface e 10 otimizações nos controles e nas contramedidas.

O resultado dessa etapa:

- cartão **Últimos 7 dias**, com a faixa do dia;
- lista "Nunca pausar";
- vigia de apps travados em loop;
- avisos de bateria, GPU, SSD e pressão de memória (PSI);
- freio adaptativo e retomada escalonada com anti-vaivém;
- proteção da janela em foco;
- soneca segura;
- exportação em CSV.

### Etapa 4: virar projeto

14. > Monte uma pasta no workspace para eu publicar os apps no GitHub como um projeto meu em parceria com a IA. Quero o nível dos meus projetos: documentação, padrões e histórico do git.

## O que eu revisei de perto

- **Contramedidas:**
  - que processo pode ser pausado (nunca a sessão gráfica, o jogo protegido ou a janela em foco);
  - em que ordem as coisas voltam;
  - como evitar o vaivém de pausar e retomar em sequência.
- **Ajudante root:** ele só aceita valores conhecidos, e a regra do polkit libera só ele, só para o meu usuário.
- **Consumo:**
  - com a janela escondida o app não desenha nada;
  - a varredura de processos só roda quando precisa;
  - o renderizador do GTK fica em Cairo, que gasta menos que o GL.
  - Medição final: 0,2% de CPU e cerca de 96 MiB de memória rodando em segundo plano.
- **Testes:** a lógica das contramedidas e da leitura dos sensores tem testes com `unittest`, sem precisar de tela.

## Do zero ao app rodando

### 1. Dependências

No Debian/Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-ayatanaappindicator3-0.1
# opcionais: proteção da janela em foco e modo mini (X11), e perfis de energia
sudo apt install xdotool wmctrl tlp
```

### 2. Código

```bash
git clone <url-do-repo> Sense8
cd Sense8
```

### 3. Rodar sem instalar

```bash
python3 src/monitor.py
```

### 4. Instalar (só para o seu usuário, em `~/.local`)

```bash
./install.sh             # app, indicador, ícones e atalho no menu
./install.sh --energia   # também a parte root: ajudante de energia + regra do polkit
```

### 5. Testes

```bash
python3 -m unittest
```

### 6. Desinstalar

```bash
./uninstall.sh           # mantém histórico e configurações
./uninstall.sh --tudo    # apaga tudo
```

A arquitetura está em [docs/arquitetura.md](docs/arquitetura.md), as contramedidas em [docs/contramedidas.md](docs/contramedidas.md) e a parte de segurança em [docs/seguranca.md](docs/seguranca.md).
