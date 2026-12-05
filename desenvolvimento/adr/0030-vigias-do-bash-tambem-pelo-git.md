# Os vigias do Bash também conferem o que o git viu mudar durante o comando

Emenda a [ADR 0027](0027-watchdogs-pelo-alvo-da-escrita.md) no `vigia-codigo` e no `vigia-teste`. A
0027 acha o arquivo gravado pelo texto do comando, e ela mesma registra que o caminho montado numa
variável escapa. No Excurfly isso aconteceu em código de produto:

- #3045: `for a in organizer-web passenger-web; do …; cat > $a/src/pedacos/sessao/aviso-da-agencia.ts <<'EOF' … EOF; done`;
- #3045: `python3 - <<'EOF'` com `p=f'{a}/src/pedacos/sessao/marcas-do-cache.ts'; open(p,'w').write(…)`;
- #2948 (lote 19): código editado por `python` e `sed` com o caminho numa variável.

Nos três a regra quebrada só voltou no `rodar validar` ou na revisão. O Matheus decidiu (Q77, folha
do fim do lote 21, 2026-12-05) pela solução pequena que confira na hora, só no Claude Code.

**Decisão:** o `guarda-bash` (PreToolUse) grava o instante em que o comando começa em
`.claude/state/bash-em-curso/<tool_use_id>`. Depois do comando, o `vigia-codigo` e o `vigia-teste`
somam aos alvos do texto os arquivos que o git vê diferentes do HEAD ou não rastreados (sem os
ignorados) e que foram gravados depois da marca, com 100 ms de folga para o relógio do sistema de
arquivos. Ficam de fora:

- o caminho livre sem issue (`.scratch/`, `docs/`, `.claude/` e os `ajustes` do projeto), que não é
  código do produto;
- o comando que muda mais de 30 arquivos (formatador, gerador, troca de branch): o vigia fica com os
  alvos do texto e o resto vai para o `rodar validar` e o `ci`;
- a chamada sem `tool_use_id` ou sem marca: só os alvos do texto, como antes.

O git roda só em projeto com `docs/regras-de-codigo.json`. A pasta nova vem numa linha do
`git status --untracked-files=normal` e se abre num `git ls-files --others` só quando não é caminho
livre: no Excurfly, com 21 mil rascunhos não rastreados, as duas chamadas levam cerca de 0,17 s, contra
0,9 s do `--untracked-files=all`.

**Falso positivo:** a janela é a do comando. Entra nela o que outro processo gravou no mesmo checkout
enquanto o comando rodava: outra sessão editando código, um servidor de desenvolvimento que gera
arquivo rastreado. Num comando curto a janela é de segundos; num comando longo (suíte, build), cresce
junto. O vigia então devolve a regra quebrada num arquivo que o agente não tocou; a mensagem diz o
arquivo, e a correção é a mesma que o validador cobraria no commit. Comandos em paralelo na mesma
sessão podem repetir o mesmo achado. O arquivo sujo de antes do comando não volta.

**Consequências:** o código gravado pelo Bash recebe a regra na hora, qualquer que seja o jeito de
montar o caminho. O `guarda-edicao` (issue ativa, contrato da fatia) segue só no Write e no Edit: ele
barra antes da escrita, e o git só sabe depois. O Codex fica de fora por decisão do Matheus. Os
projetos recebem a mudança pelo `/setup-stacklabs`; o `.claude/settings.json` não muda, porque o
`guarda-bash` já ouve todo Bash.
