# Contramedidas

Meu notebook esquenta fácil, então a ideia aqui é simples: antes de a CPU chegar no limite, o Sense8 tenta resolver sozinho, do jeito menos chato possível. Primeiro ele freia a CPU e baixa a prioridade da aba de navegador mais pesada; só se não adiantar é que ele pausa algum processo. E tudo volta sozinho quando esfria.

As contramedidas começam desligadas. Você liga no rodapé da janela (ou pela barra).

Os números abaixo são os padrões, e dá para mudar em **Limites** (Ctrl+,):

| Limite | Padrão | O que faz |
|---|---|---|
| Pausar a partir de | 84°C por 10 s | Começa a pausar processos |
| Retomar abaixo de | 72°C por 10 s | Começa a retomar |
| Limite | 86°C | Linha vermelha nos gráficos; também cancela a soneca |

Quase tudo usa o `Sustentado`: uma condição só conta quando fica verdadeira por X segundos seguidos. Um pico de 3 s não dispara nada.

## 1. Freio de CPU em degraus

Precisa da parte root instalada (veja [seguranca.md](seguranca.md)). Sem ela, o Sense8 pula direto para a pausa.

O `Freio` limita a frequência máxima da CPU em três degraus: **3,0 GHz → 2,2 GHz → 1,6 GHz** (`FREIO_MHZ`).

- **Sobe** um degrau depois de 10 s a partir de `pausa - 4` (80°C no padrão), ou depois de 5 s se já passou da pausa.
- **Desce** um degrau a cada 20 s abaixo de `retoma + 4` (76°C).
- **Solta tudo de uma vez** quando fica 10 s abaixo de `retoma - 4` (68°C): esfriou de verdade, não precisa descer degrau por degrau.

- **Sem vaivém:** se esquentar de novo até 1 min depois de soltar tudo (jogo pesado), ele segura o primeiro degrau por 5 min antes de soltar outra vez.

Enquanto o freio não estiver no último degrau, nenhum processo é pausado (`pausar_ok`). Na prática, o freio resolve quase sempre e ninguém precisa parar.

Se o app tinha um perfil de energia escolhido (Economia, por exemplo), o freio usa o menor entre os dois limites. Ao sair, o freio é sempre solto.

## 1.5. Prioridade da aba de navegador

Quando a CPU fica 10 s a partir de `pausa - 4` (o mesmo gatilho do freio), o Sense8 procura a **aba de navegador** que mais pesa e sobe o `nice` dela para 10. É o jeito gentil: nada é congelado, então chamada de voz e download continuam. A aba quente passa a ceder CPU ao resto do sistema.

- Reconhece processo de aba de Firefox/Zen (`-contentproc ... tab`) e de Chromium (`--type=renderer` em chrome, brave, chromium, msedge, vivaldi, opera). O processo principal do navegador fica de fora.
- Vale para o navegador em foco também (a aba que esquenta quase sempre é a que você está usando), por isso não passa pela proteção de janela em foco.
- Mexe em todas as threads do processo, sem root. Sem root só dá para **subir** o nice: ele vale até o processo morrer.
- Um processo recebe uma vez só; o próximo alvo, se houver, só depois de mais 10 s de calor. "Nunca pausar" também vale aqui.
- Não aparece aviso nem notificação, só uma linha no log (`prioridade de ... reduzida`), com marca laranja no gráfico.

## 2. Pausa com SIGSTOP

Se a CPU continua acima da pausa por 10 s (e o freio já está no máximo), o Sense8 manda `SIGSTOP` para o processo que mais pesa. O processo não morre nem perde nada: ele só fica congelado até receber o `SIGCONT`.

Quem pode ser pausado (`candidatos`):

- só processos do seu usuário, com linha de comando e que não estejam já parados;
- nunca o próprio Sense8, as sessões do Claude (terminal e app de desktop) e tudo que roda dentro delas;
- nunca a sessão gráfica, o áudio e afins (`SESSAO_NOMES`, `SESSAO_PREFIXOS`, `SESSAO_CMD`: GNOME, Xorg, PipeWire, systemd, Steam, e também os serviços sem `gnome-` no nome: `dconf-service`, `gjs`, contas online `goa-*`, chaves `gcr-*`/`ssh-agent`, Bluetooth `obexd`);
- nunca o jogo protegido do modo Jogo, nem os filhos e os pais dele;
- nunca os nomes que você marcou com o escudo ("Nunca pausar");
- e nunca quem usa menos de 5% de CPU, porque pausar não ia adiantar nada.

No máximo 3 ficam pausados ao mesmo tempo, e o próximo só depois de mais 10 s de calor.

### Média suavizada

O alvo não é escolhido pelo % do instante, e sim por uma média móvel (`suavizar`): metade da leitura anterior, metade da atual. Assim, um processo que só deu um pico naquele ciclo não leva a culpa no lugar do build que está esquentando tudo há minutos.

### Janela em foco

Antes de pausar, o Sense8 pergunta ao `xdotool` qual é o pid da janela que você está usando, e protege esse app com os filhos. Assim ele não congela o editor onde você está digitando.

Só que um build rodando num terminal dentro do VS Code continua podendo ser pausado: a proteção para nos shells (`bash`, `zsh`, `fish`...), então o que roda dentro deles fica de fora.

O `xdotool` só é chamado na hora de pausar, que é rara. Sem ele (ou no Wayland), essa proteção simplesmente não acontece.

## 3. Retomada escalonada

Quando a CPU fica 10 s abaixo da retomada, o Sense8 devolve **um processo por vez**, na ordem em que foram pausados, e espera mais 10 s de frio para o próximo. Soltar todos juntos fazia tudo esquentar de novo na hora.

## 4. Anti-vaivém

Tem processo que volta e em poucos segundos esquenta tudo de novo. Se alguém é pausado de novo menos de 2 minutos depois de ser retomado, ele ganha um "vaivém", e cada vaivém faz ele só voltar 3°C mais frio (até 9°C a menos). Com a retomada em 72°C, o segundo vaivém só volta a 66°C.

## 5. Memória (PSI)

Além do calor, o Sense8 fica de olho na memória. Conta como memória baixa quando, por 15 s seguidos:

- a memória disponível fica abaixo de 10% (ajustável), **ou**
- a pressão de memória (PSI, `/proc/pressure/memory`) passa de 20%, ou seja, algum programa passou 20% do tempo parado esperando memória.

O PSI pega o aperto de verdade mesmo quando o "disponível" ainda parece folgado (swap no talo, zram). Nesse caso o Sense8 não pausa nada sozinho: ele avisa quem são os 3 mais pesados e mostra um botão "Pausar" para o maior. A decisão fica com você.

## 6. Apps travados em loop

Uma vez por minuto, um leitor separado olha quem passou de 90% de um núcleo. Quem ficar assim por 5 minutos seguidos gera uma notificação com "Pausar" e "Nunca pausar". Quem é pausado por aqui não volta quando esfria: fica parado até você retomar. No modo Jogo esse aviso fica desligado.

## 7. Soneca segura

A soneca (30 min ou 1 h) desliga as contramedidas por um tempo, por exemplo para deixar um build pesado terminar. Só que soneca não é desligar a segurança: se a CPU passar do **limite vermelho** (86°C) por 10 s, a soneca é cancelada na hora, as contramedidas voltam e chega uma notificação urgente.

## Outros avisos

- **Bateria**: um aviso em 20% e outro (urgente) em 10%. Se o app abrir já em 8%, só avisa o de 10%. Carregando, avisa uma vez quando passa de 80%.
- **GPU e SSD**: acima do limite (90°C e 70°C) por 30 s, avisa uma vez por episódio e só avisa de novo depois de esfriar 5°C.

## Se algo der errado

- Ao sair, tudo é retomado e o freio é solto.
- Quem está pausado fica salvo em `pausados.json`. Se o app morrer (kill, queda de energia na sessão...), na próxima vez que abrir ele retoma o que ficou para trás. Antes de mandar o `SIGCONT`, ele confere se o pid ainda é o mesmo processo (pelo horário de início), para não acordar um processo novo que pegou o mesmo número.
- Tem sempre o botão **Retomar** no rodapé e o atalho Ctrl+Shift+R.
- Tudo que acontece fica no `guarda.log` e na lista de eventos.
