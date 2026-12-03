# Segurança: a parte root

O Sense8 roda como o seu usuário, sem root. Só que mudar a frequência máxima da CPU, o perfil de energia (EPP) e o nível da GPU exige escrever em arquivos do `/sys` que só o root pode mexer. Por isso existe uma parte opcional, em [`sistema/`](../sistema):

- [`sense8-energia`](../sistema/sense8-energia): um script `sh` pequeno que faz só essas três escritas;
- [`50-sense8.rules`](../sistema/50-sense8.rules): uma regra do polkit que deixa o seu usuário rodar **só esse script** pelo `pkexec`, sem pedir senha;
- [`instalar.sh`](../sistema/instalar.sh): copia os dois para o lugar certo.

Sem essa parte o Sense8 funciona normal: só ficam desligados o modo de energia e o freio de CPU, e as contramedidas vão direto para a pausa de processos.

## Instalar e remover

```bash
pkexec sh ~/.local/share/monitor-temperatura/sistema/instalar.sh
```

(ou `./install.sh --energia`, que faz a mesma coisa no fim da instalação)

O `instalar.sh` instala o ajudante em `/usr/local/bin/sense8-energia` (dono root, `0755`) e a regra em `/etc/polkit-1/rules.d/50-sense8.rules`, trocando o nome de usuário da regra por quem chamou o `pkexec` (ou o `sudo`). Ele se recusa a rodar se não souber quem é esse usuário ou se for o próprio root.

Para remover: `./uninstall.sh --energia`, ou na mão:

```bash
sudo rm /usr/local/bin/sense8-energia /etc/polkit-1/rules.d/50-sense8.rules
```

## Por que o ajudante só aceita valores conhecidos

Se um script roda como root sem pedir senha, qualquer programa do seu usuário pode chamar ele. Então ele não pode confiar em nada do que recebe. Por isso:

- recebe **exatamente 3 argumentos**: `sense8-energia <epp> <mhz|max> <gpu>`; qualquer outra coisa sai com erro;
- o **EPP** precisa ser um destes: `default`, `performance`, `balance_performance`, `balance_power`, `power`;
- o nível da **GPU** precisa ser `auto`, `low` ou `high`;
- os **MHz** precisam ser só dígitos (ou `max`) e ficar entre **1200 MHz** e a frequência máxima do próprio hardware (`cpuinfo_max_freq`). Não dá para travar a CPU lá embaixo nem pedir mais do que ela aguenta;
- o `PATH` é fixo (`/usr/sbin:/usr/bin:/sbin:/bin`), para ninguém trocar um `cat` por outro programa;
- ele só escreve em três lugares: `energy_performance_preference` e `scaling_max_freq` de cada CPU, e `power_dpm_force_performance_level` das placas de vídeo. Nenhum valor recebido vira caminho de arquivo ou comando.

O valor chega no shell sempre dentro de um `case` com a lista fechada, ou depois de conferir que é número. Não tem `eval` nem nada que interprete o texto.

No pior caso, alguém que já roda código como você consegue deixar o notebook mais lento ou mais rápido dentro da faixa normal do hardware, que é o mesmo que o TLP ou as configurações de energia do GNOME já deixam fazer.

## O que a regra do polkit libera

```js
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.policykit.exec" &&
        action.lookup("program") == "/usr/local/bin/sense8-energia" &&
        subject.user == "seu-usuario" && subject.local && subject.active) {
        return polkit.Result.YES;
    }
});
```

Ela responde "sim, sem senha" só quando **tudo** isso é verdade:

- a ação é o `pkexec` (`org.freedesktop.policykit.exec`);
- o programa pedido é exatamente `/usr/local/bin/sense8-energia`;
- quem pede é o seu usuário;
- numa sessão **local** e **ativa** (quem entrou por SSH ou está numa sessão bloqueada em segundo plano não ganha nada).

Para qualquer outro programa ou usuário a regra não diz nada, e o polkit segue pedindo senha como sempre.

## Cuidados

- O ajudante instalado é uma **cópia** com dono root em `/usr/local/bin`. Mudar o arquivo em `~/.local/share/monitor-temperatura/sistema/` depois não muda o que roda como root: para atualizar, rode o `instalar.sh` de novo. É importante que seja assim, porque se o root rodasse um arquivo que o seu usuário pode editar, a regra virava um root sem senha.
- O Sense8 nunca empilha chamadas: se um `pkexec` ainda está rodando, ele guarda só o pedido mais novo e aplica quando o anterior terminar.
- Ao sair, o app espera o `pkexec` terminar antes de fechar, porque o polkit recusa o pedido se o processo pai já tiver morrido. Assim a CPU nunca fica freada depois que o app fecha.
- A pausa de processos (`SIGSTOP`/`SIGCONT`) não usa nada disso: ela só funciona nos processos do seu próprio usuário, com as permissões normais.
