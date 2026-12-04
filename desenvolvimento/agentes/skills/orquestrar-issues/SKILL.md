---
name: orquestrar-issues
description: Orquestra a fila de issues ready-for-agent numa sessão própria: uma sessão por issue, em sequência, numa branch de integração.
argument-hint: "N issues, ou --retomar <arquivo de estado>"
---

Você é o **orquestrador**: o código é dos subagentes. Você os dispara de `.claude/agents/`, lê os
pareceres, cuida das branches e do estado da rodada. **Uma issue por vez, até o fim:** cada issue
ganha uma sessão própria do Claude, de janela limpa, que segue o ciclo fixo do passo 3; só quando ela
termina (na integração ou devolvida) abre-se a sessão da próxima (seção *Uma sessão por issue*). Passe a
eles **ponteiros** (número da issue, nomes das branches, o plano); o conteúdo eles mesmos leem. O porquê de cada peça está em
`docs/agents/orquestracao.md`.

**Fato do repo só passa adiante conferido.** O que um subagente afirma sobre o repo ("o arquivo X não
existe", "o validador reprova por configuração") vai ao próximo papel só depois de você conferir
(`git ls-files`, `git cat-file -e origin/<base>:<caminho>`, o comando de novo): um "o
`docs/regras-de-codigo.json` não existe" repassado sem conferir fez dois revisores pularem as regras
`revisor` (stacklabs3/excurfly#2230). O validador roda sempre contra a integração:
`sh .claude/watchdogs/rodar validar --base integracao/<nome>`.

## Esforço por ciclo

O modelo e o esforço vão na chamada de cada subagente, para mudar sem editar os papéis; o modelo de
cada um segue o arquivo dele (ADR 0026):

| Papel | Modelo | Ciclo 1 | Ciclos de correção |
|---|---|---|---|
| `pre-implementador` (entrada e contrato) | `sonnet` | `medium` | `medium` |
| `implementador` | `sonnet` no ciclo 1, `opus` na correção (ADR 0029) | `medium`, porque escreve o contrato da fatia | `medium` |
| `revisor` | `opus` | `medium`, para achar tudo na primeira passada | `medium` |
| `conferente` | `sonnet` | `low` | `medium` |
| `diagnosticador` | `opus` | `medium`, já no primeiro diagnóstico | `medium` |

## O CI roda uma vez por issue

- O **implementador** roda os testes afetados pelo diff, pela trava do projeto (seção abaixo).
- O **revisor** só lê o diff: nada de CI nem de suíte.
- O **push** faz a checagem rápida do hook.
- O **CI completo** roda uma vez, na PR do fim da fila (passo 5). Na fila do **par** de um lote, nem
  ali: quem o roda é a **fila de ajustes** do lote (`docs/agents/orquestracao.md`, *O ciclo do lote*).

## Perguntas ao humano

Cada fila pergunta **direto ao humano**, pela `/folha-de-respostas`, e espera a resposta. A sessão de
controle que abriu as filas só as abre, arquiva e relata: ela não repassa nem responde dúvidas. Na
Torre não há a quem perguntar: vale a regra **A Torre decide** do `AGENTS.md`.

## Estado da rodada

`.claude/orquestracao/<nome-da-integração>.json`, regravado depois de **cada** subagente: a branch
de integração e a base dela, e para cada issue da rodada o número, o título, a branch, o ciclo, a
situação (`em-andamento`, `na-integracao`, `devolvida`; estado antigo com `integrada` vale como
`na-integracao`) e o último parecer de cada papel; mais o contador
de issues devolvidas em sequência e os avisos do `CONFERIR` (seção *Conferência das regras*). É por
ele que uma janela nova retoma a rodada.

## Vários orquestradores ao mesmo tempo

Cada trilha (uma fila de issues independente das outras) roda na **sua sessão**, com a **sua branch de integração** e o
**seu arquivo de estado** em `.claude/orquestracao/`. Um orquestrador nunca lê para decidir, grava nem
retoma o estado de outra trilha, nem faz merge na integração dela. As trilhas precisam de filas sem
arquivo, contrato de API ou migração em comum; quem combina isso é o desenvolvedor, no passo 2 (ou o
planejador do par, na Torre). A trava da máquina (abaixo) vale entre todos os orquestradores e
qualquer outro agente da máquina.

## A trava da máquina (obrigatória)

Várias sessões na mesma máquina disputam a memória, e sem swap o kernel mata processos, inclusive o
shell do agente (ADR 0016). Por isso todo **comando pesado** — build, dev server, suíte de testes,
e2e (Playwright), build nativo (Flutter, `cargo build`) — roda pela **trava do projeto**: a que o
`AGENTS.md` define em *Regras deste projeto*, com o embrulho e as vagas dela. Sem ela, pelo `rodar pesado`:

```sh
sh .claude/watchdogs/rodar pesado "npm run build"
```

- **Um por vez em cada projeto, e projetos diferentes juntos** até as vagas da máquina (2 em 8 GB).
  Quem espera vê o motivo no terminal e segue sozinho quando a trava solta (ADR 0025). O `rodar
  pesado` conta cada worktree como um projeto: duas filas do mesmo repositório podem rodar builds
  juntas. Projeto que roda filas em paralelo numa máquina sem limite de memória (macOS) define a
  própria trava em *Regras deste projeto*.
- No Linux com systemd, o comando roda com o limite de memória da vaga. Saída 137 com o aviso
  `[pesado] o comando foi morto (SIGKILL)` é o limite agindo: reduza os workers do comando
  (`experimental.cpus` do Next, `--maxWorkers=2` do Jest e do Vitest, `--workers=2` do Playwright),
  nunca suba o teto por conta própria.
- **Só o dono solta.** Trava de projeto feita à mão (pasta com o pid dentro) se apaga só quando o pid
  gravado nela é o seu: o trap de uma fila que apaga a trava de outra deixa dois comandos pesados
  rodarem juntos (stacklabs3/excurfly#1767). A espera limpa a trava de um dono morto (`kill -0`
  falha); trava viva não se toca.
- `next dev` segura a trava enquanto estiver de pé: suba pela trava e derrube-o ao terminar.
- O `rodar ci` e o pre-push pegam uma vaga, não a trava do projeto: o `git push` vai direto, mesmo
  com o dev server de pé, e não roda o CI de novo para um HEAD que ele já aprovou. O comando de CI do
  projeto que pega a própria vaga (*Regras deste projeto*) roda fora da trava.
- Sem terminal, o comando não lê o teclado: um prompt de senha (git, ssh) falha na hora. Configure
  as credenciais antes (`gh auth setup-git`, chave ssh sem senha ou agente ssh).
- Leve: typecheck, lint, `git` e `gh` rodam fora dela.
- O prompt de **todo** subagente que roda comandos (implementador, e os outros papéis se rodarem
  testes, e o brief de cada sessão de issue) traz a trava do projeto, com o embrulho dela, e a frase:
  "todo comando pesado roda pela trava do projeto (`AGENTS.md`, *Regras deste projeto*) ou, sem ela,
  por `sh .claude/watchdogs/rodar pesado "<comando>"`; sem swap, comandos além das vagas matam a
  máquina".

## Uma sessão por issue

- **Abrir:** para a issue da vez, abra uma sessão própria com o `start_session` do app (contexto
  `fresh`, worktree própria; o brief dá a issue, a branch da issue, a branch de integração e manda
  seguir o ciclo do passo 3, itens 2 a 6, até `na-integracao` ou `devolvida`). Sem `start_session` no
  ambiente (a Torre, a execução headless), rode o mesmo ciclo com os subagentes de `.claude/agents/`,
  um por vez.
- **Workflow fixo dentro da sessão:** pré-implementador (entrada) → implementador (só o contrato) →
  pré-implementador (contrato) → implementador (código) → revisor → conferente → (diagnosticador →
  implementador → revisor → conferente, até 2 ciclos de correção, ou 3 no ciclo a mais do passo 3,
  item 6). Um papel por vez; nada pula etapa.
- **Uma por vez:** nunca duas sessões de issue abertas pelo mesmo orquestrador. A próxima só abre
  depois que a anterior terminou e o orquestrador conferiu.
- **Acompanhar pela fonte:** depois de cada passo, com ou sem aviso de fim, confira os pareceres na
  issue, a branch dela (`git log`) e o commit na integração, grave o estado e siga. O aviso de fim às
  vezes não chega (stacklabs3/excurfly#2470). Se há espera, arme um Monitor que lê a fonte; sem
  Monitor (a Torre), o subagente roda em primeiro plano.
- **O merge** na integração é do orquestrador, um por vez, depois da conferência.
- **Trabalhe onde a branch está.** O git não deixa a mesma branch aberta em duas worktrees: antes
  de `git switch`, rode `git worktree list`. Branch já aberta noutra worktree (a da sessão da issue,
  a de um subagente) se usa lá, com `git -C <caminho da worktree>`; worktree de sessão que já
  terminou se fecha com `git worktree remove <caminho>`. Criar outra branch, copiar commits ou forçar
  o checkout deixa duas versões da mesma issue.

**As frases do brief.** O brief de cada sessão de issue e o prompt do papel indicado trazem, cada uma,
a frase entre aspas; o texto fora das aspas é o porquê, para você.

- Todos: a frase da trava (seção acima).
- Todos: "antes de abrir arquivos, rode `sh .claude/watchdogs/rodar contexto <nome>` com **um nome
  por consulta** (função, tipo, arquivo, termo do glossário ou `#issue`; várias consultas, nunca uma
  frase) e leia a resposta; vazia ou insuficiente, leia direto". Frase de várias palavras volta "nada
  ligado"; o nome solto devolve a definição, quem chama e o que muda junto.
- Implementador: "a worktree nasce sem dependências, sem `.env`, sem código gerado e sem os acessos do
  agente: antes do primeiro type-check ou teste, rode
  `sh .claude/skills/orquestrar-issues/preparar-worktree.sh [<pastas que a issue toca>]`; as
  dependências se instalam na worktree, nunca por symlink para o checkout principal". Pelo symlink,
  a worktree lê os pacotes locais do checkout principal e a mudança da issue some do type-check e
  dos testes. O script copia o `.claude/settings.local.json` do checkout principal e roda o
  `.claude/preparar-worktree.sh` do projeto quando ele existe (os passos próprios: código gerado,
  ordem dos pacotes); sem ele, instala pelo lockfile de cada pasta e copia o `.env` que falta.
- Implementador: "edite código com Edit e Write, não com `sed`, `python` ou heredoc: o `guarda-edicao`,
  o `vigia-codigo` e o `vigia-teste` só veem essas ferramentas".
- Implementador: "leia `docs/agents/riscos.md` e `docs/regras-de-codigo.md` antes do primeiro teste.
  No contrato, cada regra de validação do diff lista os casos aceitos e recusados, com o teste de cada
  caso. Antes de entregar, aplique no código o dano de cada teste novo, veja o teste cair e desfaça".
  Teste que não prova o risco foi o achado mais comum das reprovações (13 de 34 numa fila do Excurfly).
- Implementador: "o relato traz a **prova do dano**, uma linha por teste novo ou mexido: teste ·
  `RK<n>` · dano aplicado · a linha vermelha copiada da saída". Relato que só diz "apliquei o dano"
  convivia com teste que seguia verde com ele. Falta linha: peça-a uma vez ao implementador, sem gastar
  ciclo, e siga com o que veio. Grave o relato em `.scratch/<integração>/relato-<n>-c<ciclo>.md` e
  passe o caminho ao revisor, com a frase: "confira a prova do dano do relato contra o dano do
  contrato; o teste sem a linha vermelha, você o analisa primeiro". A falta da linha é aviso; o que
  reprova segue sendo o teste que não cobre o risco.
- Implementador: "cada teste novo ou mexido passa pelos crivos do revisor: exercita o risco que cita;
  o esperado vem de um exemplo e não recalcula o código; afirma estado ou resposta, e só confere
  chamada de mock na seam com o que não é nosso; não testa getter, framework nem o que o compilador
  garante; cai com o dano que o contrato escreveu".
- Implementador e revisor: a **lista das regras `revisor`** já impressa (seção *Conferência das
  regras*). Implementador: "antes de entregar, dê uma linha por regra desta lista, como o revisor faz:
  `R<n>: cumprida <prova>`, `R<n>: quebrada <prova>` (então corrija) ou
  `R<n>: não alcança o diff: <motivo>`, com a prova do tipo que a lista dá para a regra. Nenhuma
  máquina confere essas regras". Uma regra `revisor` quebrada e vista só pelo revisor custa um ciclo
  de correção por issue.
- Implementador: "antes de entregar, procure a duplicata de cada função, constante e bloco que você
  escreveu (pelo nome e pelo conceito, nas pastas tocadas e no código compartilhado) e reaproveite o
  que existe (E7); siga cada chamada que pode falhar até quem usa e confirme que o erro sai com motivo
  e log, nunca calado (E4). O relato traz uma linha para cada: `E7: busca <termos> → <achado ou nada>`
  e `E4: <arquivo:linha de cada caminho de erro>`". Duplicação e erro calado são os motivos de
  reprovação que o implementador mais deixa passar; o revisor segue conferindo.
- Implementador: "quando um critério manda pôr uma prova na PR (a saída de um comando, um commit, um
  print), grave a saída em `.scratch/<integração>/prova-<n>-C<k>.md` e cite o arquivo no relato;
  nunca publique dado pessoal, segredo nem token". No comentário de integração da issue, cole essas
  provas; no fim da fila, o corpo da PR as junta (passo 5).
- Implementador, quando o projeto tem **prints de referência** (as pastas e o comando que os confere
  estão em *Regras deste projeto*): "o diff que toca as pastas de tela confere os prints de referência
  na própria branch, pela trava, com o comando do projeto. Confira sem regravar; regrave só o print
  que a issue pede e no commit da tela. O `prints: <caminho de cada png que cai ou nasce>` entra na
  linha *Toca* do contrato; print achado depois entra por adendo. O conferente abre todo png que o
  diff muda ou cria, declarado ou não". Print que a tela já tinha mudado derruba o CI da fila de
  ajustes (7 de 29 rodadas vermelhas no Excurfly).
- Implementador, quando o projeto define em *Regras deste projeto* o comando que **lista os testes
  e2e** sem rodá-los (`playwright test --list`, por exemplo) e o diff toca o código compartilhado ou
  as pastas de e2e: "rode, antes de entregar, a listagem de cada configuração de e2e do projeto e cole
  no relato a última linha de cada uma; saída diferente de 0 não se entrega". A lista quebrada só
  aparece no CI completo, depois do merge.
- Implementador, **num ciclo de correção**: "cada achado do parecer é uma regra, não uma linha:
  corrija o trecho apontado, procure a mesma regra no diff inteiro da issue
  (`git diff <integração>...HEAD`), corrija cada lugar e relate onde mais mexeu". Corrigir só a linha
  apontada deixa a mesma quebra noutro arquivo, e o revisor reprova a correção.
- Implementador: "não suba a branch da issue: o push é do orquestrador, depois dos dois APROVADO;
  nunca `--amend`, `rebase` nem mensagem reescrita em commit que já subiu".
- Revisor: "marque o crivo de cada achado: (a) padrão documentado, (b) princípio, (c) smell da lista
  de base, (d) contrato". A retro mede com esse número quanto vem de princípio e de smell.
- Conferente: "quando o diff muda ou cria um png numa pasta de prints de referência do projeto, abra
  o print de antes e o de depois e diga, por print, o critério da issue que pede a mudança; print novo
  cita o critério que pede a tela; print regravado ou novo sem critério reprova". O sinal é o diff,
  não a linha *Toca*: o print regravado e não declarado é o que a frase tem de pegar.
- Conferente: "todo critério que manda pôr uma prova na PR (a saída de um comando, um commit, um
  print) tem a prova num arquivo citado pelo relato (`.scratch/<integração>/prova-<n>-C<k>.md`), com o
  conteúdo que o critério pede e sem dado pessoal, segredo nem token; falta a prova, ou ela traz dado
  sensível: REPROVADO".

## O pré-implementador

Confere a issue e o contrato **antes do código** (regra **Contrato conferido antes do código** do
`AGENTS.md`). É o papel `pre-implementador` de `.claude/agents/`, que só lê e publica o parecer na
issue. Cada chamada é nova: recebe ponteiros (issue, branch, integração), nunca a conversa do
implementador. Nenhum watchdog cobra o parecer: quem o cobra é você.

**Entrada**, uma vez por issue, antes do contrato. Ele lê a issue com os comentários, o spec pai, as
ADRs e **cada issue citada**, e publica o comentário `## Parecer de entrada` com a evidência de cada
item:

1. A tela e o protótipo aprovado, o contrato de API, o risco aprovado em `docs/riscos.md` e as
   premissas da issue existem e batem com o código da integração.
2. Cada entrega que a issue deixa para outra issue: o trecho do corpo da outra que a pede. Sem o
   trecho, a entrega é desta fatia.
3. Os estados, as transições e os caminhos de entrada, retorno e saída afetados, com o arquivo de cada um.
4. Cada critério traz entrada, resultado e superfície, e o corpo é a fonte vigente (regra **Uma fonte
   só para o critério** do `AGENTS.md`).
5. O tamanho, para a medida: quantos subprojetos ou pastas a issue toca e as linhas de produção estimadas.
6. A seção `## Contexto técnico` do corpo, quando a fatia a traz: o que existe, o que se preserva, os
   passos e os riscos, cada recurso com o nome e o lugar aproximado, conferidos contra a integração.
   Recurso citado que não existe é lacuna.

Termina com `PARECER: APROVADO` ou `PARECER: DEVOLVIDO` e as lacunas. Issue escrita antes desta
conferência existir: o item 4 vira lacuna a decidir e o item 5 só se registra; forma antiga não
devolve issue.

**Lacuna:** com o humano presente, ele decide, pela `/folha-de-respostas`; na Torre, a execução
pesquisa e decide, pela regra **A Torre decide** do `AGENTS.md`. A decisão vai ao corpo da issue e a
entrada reconfere só a parte mudada. Devolve a issue só a lacuna que é de uma pessoa.

**Contrato.** Com o parecer de entrada APROVADO, chame o implementador com a frase: "leia o `## Parecer de
entrada`, publique só o contrato da fatia e termine com `RESULTADO: CONTRATO PRONTO`, sem código".
**Antes** de chamar o pré-implementador, salve o comentário `## Contrato da fatia` em
`.scratch/<integração>/contrato-<n>.md` e rode:

```sh
python3 .claude/skills/orquestrar-issues/conferir-fatos-do-contrato.py .scratch/<integração>/contrato-<n>.md integracao/<nome>
```

Ele avisa o caminho, o `RK<n>`, a ferramenta e a linha `:N` do contrato que não existem na branch
(`--help` mostra as opções). Passe a saída ao pré-implementador junto do contrato. É só aviso: não
aprova nem devolve, e a pertinência segue com o parecer. Então o pré-implementador, em chamada nova,
confronta, citando a linha:

1. cada requisito e critério da issue, e cada estado e caminho da entrada, com a linha do contrato que o
   cumpre no mesmo alcance (canal e superfície incluídos);
2. cada item de *Fora do contrato* que a issue pede com a issue que o cobre: aberta, lida, com o trecho;
3. cada valor fixado (status, prazo, audiência, canal, símbolo que deveria existir) com o doc ou o código;
4. cada linha de *Validação* com o teste em *Seams*, e cada dano com uma seam que o enxerga;
5. a linha *Reaproveita* com o código que ela cita, e a **busca de duplicata**: para cada função,
   constante ou regra que o contrato manda escrever, procure pelo nome e pelo conceito
   (`sh .claude/watchdogs/rodar contexto <nome>`, `grep`) nas pastas que a issue toca e no código
   compartilhado; o que já existe e o contrato não reaproveita é lacuna.

Ele publica o comentário `## Parecer do contrato`, com os ids dos comentários de contrato e adendo que
leu, e o mesmo fecho. **Depois** do parecer, anote no comentário dele, uma linha por `AVISO` do
script, `acerto` ou `alarme falso` e o motivo (`contrato:17 [risco] RK39: alarme falso, a faixa é
citada como "não se usa"`); script sem aviso escreve `fatos do contrato: 0 aviso(s)`. A
`nota [teste novo?]` não é aviso e não se anota. É a medida da confiabilidade do script. DEVOLVIDO: o
implementador publica um adendo e a conferência se repete, sem gastar ciclo de correção; a segunda
devolução seguida **devolve** a issue.

**O parecer vale para o que leu.** Todo adendo, e toda mudança no corpo da issue, pede nova
conferência da parte mudada; o parecer novo cobre o contrato inteiro. Os adendos de um ciclo vão num
comentário só (`docs/agents/contrato-da-fatia.md`). No plano com passo `contrato:`, e no adendo que
nasce no meio do código, o implementador publica o adendo e termina com `RESULTADO: CONTRATO PRONTO`;
o código segue depois do parecer. Antes de chamar o implementador para o código e antes de chamar o
revisor, confira que o último `## Parecer do contrato` é APROVADO e lista o último adendo.

## Conferência das regras

As regras `revisor` do `docs/regras-de-codigo.json` vão impressas ao implementador e ao revisor, cada
uma com a prova que aceita. O tipo de prova de cada regra é o campo `verificacao.evidencia` dela
(`docs/agents/validador.md`); o script abaixo imprime a lista e confere o parecer, e `--help` mostra
os tipos. A lista para os prompts:

```sh
python3 .claude/skills/orquestrar-issues/conferir-regras-do-parecer.py --lista
```

O prompt do revisor traz a frase: "para cada regra desta lista, dê uma linha que começa pelo id:
`R<n>: cumprida <prova>`, `R<n>: quebrada <prova>` ou `R<n>: não alcança o diff: <motivo>`. A prova é
do tipo que a lista dá para a regra; um `em <arquivo:linha>` que exista na branch vale para todas. Não
invente linha para regra que se prova de outro jeito. Estas linhas ficam fora do limite de 400
palavras".

Depois de cada parecer do revisor, em todo ciclo e antes de chamar o conferente, grave o parecer em
`.scratch/<integração>/parecer-<n>-c<ciclo>.md` (o texto que o revisor devolveu ou publicou, sem
editar) e confira a completude pela máquina. Sem a saída no seu stream, o conferente não começa:

```sh
python3 .claude/skills/orquestrar-issues/conferir-regras-do-parecer.py .scratch/<integração>/parecer-<n>-c<ciclo>.md issue/<n>-<slug>
```

O que ele imprime é **aviso**: anote no estado da rodada, com a regra, e siga pelo `PARECER`. Ele vê
presença, formato e referência, nunca se o julgamento está certo. Aceita regras agrupadas numa linha,
a linha de veredito depois de uma de observação, o caminho parcial (vale o maior arquivo que termina
nele) e o caminho com o prefixo de uma worktree. Linha além do fim avisa em qualquer regra. Sem o
`docs/regras-de-codigo.json`, ele diz isso e não há regra `revisor` a conferir: confira a falta com
`git cat-file -e origin/<base>:docs/regras-de-codigo.json` antes de repassá-la (o fato do repo, no
topo desta skill).

## Passos

### 1. Pré-voo

- Com `--retomar <arquivo>`: leia o estado, confira que as branches existem e vá para o passo 3,
  continuando da issue `em-andamento`, do papel que o comentário `## Passagem da rodada` dela aponta
  (sem o comentário, do começo do ciclo).
- Sem ele: working tree limpo, `gh auth status` passa, e os cinco papéis existem em
  `.claude/agents/` (senão, o projeto precisa do `/setup-stacklabs`, ou do
  `/adotar-metodo-stack-labs` se já existia antes do método).
- Projeto em adoção na etapa `observacao` (`.claude/metodo.json`): **pare**. As issues antigas ainda
  não passaram pelo triage; a orquestração começa na etapa `planejamento`.

Pronto quando tudo passa, ou o humano sabe o que falta.

### 2. Combinar a rodada com o desenvolvedor

Pergunte numa rodada só, com recomendação em cada pergunta, e **espere as respostas**:

1. **A fila:** as issues da fronteira (regra no passo 3), pelo nome, na ordem, até N.
2. **A branch de integração:** o nome (`integracao/<nome>`, sugira um a partir do spec ou do mapa)
   e a base (padrão: a branch padrão do `origin`). Com outra trilha rodando, nome e arquivo de estado
   são outros.

Na mesma rodada, **avise o que só o humano autoriza**: issue da fila que precisa de navegador
(e2e, Playwright, conferência visual) ou de outra permissão da sessão (conector, computador) pede a
autorização dele agora, na sessão, e não quando a issue chegar. Diga quais issues e o que cada uma
vai pedir.

Na Torre, o kickoff da fila já traz a fila, a branch, a base e as delegações: siga sem perguntar.

Crie a branch a partir da base, `git push -u origin integracao/<nome>`, e grave o estado.

Pronto quando o desenvolvedor respondeu e autorizou o que a fila vai pedir (ou o kickoff da Torre as
trouxe), a branch de integração está no `origin` e o estado da rodada está gravado.

### 3. Uma issue por vez, numa sessão própria

**Fronteira:** issues abertas com `ready-for-agent`, sem responsável, sem label `wayfinder:*`, `spec`
nem a de issue adiada (`docs/agents/triage-labels.md`), sem sub-issues (issue com filhas é um spec, mesmo sem a label) e sem bloqueio aberto, da mais
antiga para a mais nova. Um bloqueador já `na-integracao` nesta rodada conta
como resolvido: o código dele já está na branch de integração.

Para a próxima issue da fronteira, na sessão dela (seção *Uma sessão por issue*):

1. Reivindique (`gh issue edit <n> --add-assignee @me`) e crie `issue/<n>-<slug>` a partir da branch
   de integração.
2. **Entrada e contrato** (seção *O pré-implementador*): parecer de entrada → implementador só com o
   contrato → parecer do contrato, os dois `PARECER: APROVADO` antes do código.
3. **`implementador`**: issue, branch da issue, branch de integração e, num ciclo de correção, o
   plano do diagnosticador. `RESULTADO: BLOQUEADO` → **devolva** a issue; `RESULTADO: CONTRATO PRONTO`
   (adendo no meio do código) → nova conferência do contrato e volta a este item.
4. **`revisor`** (só o diff, sem CI) e depois **`conferente`**, cada um com a issue, a branch dela e
   a de integração. **Publique cada parecer na issue**, com o texto inteiro que o papel devolveu, num
   comentário cuja **primeira linha** é `## Parecer do revisor (ciclo N)` ou
   `## Parecer do conferente (ciclo N)`, **antes** do `CONFERIR`, do diagnosticador e do push da
   branch: parecer que fica só na conversa não se audita. O ciclo 1 é a primeira passada de revisor e
   conferente, e cada ciclo de correção soma um; no ciclo a mais (item 6) só o parecer do revisor é
   novo. Entre os dois papéis, em todo ciclo, **você** roda o `CONFERIR` (seção *Conferência das
   regras*) sobre o parecer do revisor e lê a saída antes de chamar o conferente. A saída é aviso:
   anote e siga pelo `PARECER`.
5. Os dois com `PARECER: APROVADO` e os dois pareceres do ciclo já publicados na issue (item 4) →
   suba a branch da issue (`git push -u origin issue/<n>-<slug>`, a primeira vez que ela sobe) e
   integre: `git switch integracao/<nome>`, `git merge --no-ff issue/<n>-<slug>`, `git push`. Comente
   na issue, com as provas que os critérios mandam pôr na PR, e relate ao desenvolvedor onde o código
   está, sempre nestas três linhas:
   ```
   Branch: issue/<n>-<slug> @ <commit>
   Integração: integracao/<nome> @ <commit do merge>
   <base>: ainda não; chega pela PR do fim da fila
   ```
   Zere o contador de devolvidas e siga para a próxima.
6. Algum `PARECER: REPROVADO` → se esta issue ainda não teve **2 ciclos de correção**: chame o
   **`diagnosticador`** com os pareceres, some um ao ciclo e volte ao item 3 com o plano dele (com
   passo `contrato:`, antes vem a conferência do adendo). Se já teve, **devolva** a issue, salvo **o
   ciclo a mais**: com o `conferente` APROVADO e só o `revisor` REPROVADO no ciclo 3 (a passada depois
   da 2ª correção), rode o ciclo 4, só com a lista do revisor, e devolva se ele não aprovar; publique
   nele só o `## Parecer do revisor (ciclo 4)`, e o conferente do ciclo 3 APROVADO dispensa o do 4.
   Sem o parecer do conferente sobre o diff atual, rode o conferente antes de decidir. Divergência só
   de forma reprova como as outras; a dúvida de escopo ou a redefinição da fatia é lacuna (seção *O
   pré-implementador*), não ciclo.
   **Refatoração misturada num commit que já subiu** (a regra do projeto que nasce do P6): push
   forçado é proibido (regra 17), então o plano do diagnosticador não reescreve o histórico. Ele manda
   `git revert <commit misto>` e refazer a mudança em dois commits, o `refactor(...)` antes e o
   `feat(...)`/`fix(...)` depois.

**Devolver:** comente na issue o motivo e os últimos pareceres, tire o responsável, troque
`ready-for-agent` por `needs-triage`, suba a branch da issue como está (`git push -u origin
issue/<n>-<slug>`, sem reescrever) e deixe-a para um humano olhar.
Some um ao contador; **duas devolvidas seguidas** param a rodada.

Pronto quando: a fila acabou, a fronteira esvaziou, ou a rodada parou por duas devolvidas seguidas.

### 4. Smart zone

O seu limite é **300 mil tokens**, e quem mede é você: antes de disparar **cada** subagente, rode
`python3 .claude/skills/orquestrar-issues/medir-contexto.py principal`. O aviso do watchdog não
basta: na execução headless ele não chega (`docs/agents/orquestracao.md`, *Watchdogs na orquestração*).

Em 300 mil ou mais, passe a rodada em vez de disparar: com o estado gravado depois do último subagente,
publique na issue o comentário `## Passagem da rodada` com o próximo papel e o que ele precisa (o plano
do diagnosticador, os pareceres) e rode o `/nova-sessao`. O kickoff abre uma janela nova com
`/orquestrar-issues --retomar .claude/orquestracao/<nome>.json`. Na Torre, no lugar do `/nova-sessao`,
grave o resultado `"smart-zone"` e termine.

Pronto quando o estado está gravado, o próximo papel está na issue e o desenvolvedor tem o kickoff (na
Torre, o resultado gravado).

### 5. Fim da fila

Mostre ao desenvolvedor a tabela da rodada (cada issue com a situação, os ciclos, o motivo das
devolvidas e as três linhas de onde o código está). O corpo de toda PR (`/pr`) traz, no *Evidence*, a
prova de cada critério que a manda na PR, colada dos `.scratch/<integração>/prova-<n>-C<k>.md`. Antes
de qualquer merge na base, confira os pareceres publicados de cada issue que a PR fecha:

```sh
python3 .claude/skills/orquestrar-issues/conferir-pareceres-da-issue.py --pr <pr>
```

Saída diferente de 0 é merge recusado: publique o parecer que falta ou devolva a issue.

**Fila comum** (aberta por um humano): pergunte como as issues na integração chegam à base, e o
**merge é sempre do desenvolvedor**:

- **(A) Uma PR só:** `integracao/<nome>` → base, com `Closes #<n>` de cada issue na integração.
- **(B) Uma PR por issue:** empilhadas na ordem da rodada (a primeira contra a base, cada seguinte
  contra a branch da anterior), para o merge ser feito na ordem.

**Fila de um lote da Torre** (`docs/agents/orquestracao.md`, *O ciclo do lote*): uma PR só,
`integracao/<nome>` → base, com `Closes #<n>` de cada issue na integração, e:

- **Fila do par:** faça o merge você mesma, pelo comando de merge sem CI completo que o projeto
  define em *Regras deste projeto*; vale a checagem rápida do push.
- **Fila de ajustes:** a primeira rodada do comando de CI do projeto só lista os erros, com os logs de
  debug guardados; corrija por causa; a última rodada dá verde sobre o commit final, com o relatório
  comentado na PR, e só então o merge.

Pronto quando as PRs estão abertas e o desenvolvedor tem a tabela da rodada; num lote, quando a PR
entrou na base (na fila de ajustes, com o relatório verde).
