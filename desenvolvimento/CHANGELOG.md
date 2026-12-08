# Changelog do método

Cada versão do método StackLabs, a mais nova primeiro. A versão vive em [VERSAO](VERSAO), segue
[SemVer](https://semver.org/lang/pt-BR/) e cada uma ganha a tag `v<versão>` no Stack-Labs
([ADR 0020](adr/0020-metodo-versionado-e-regras-por-projeto.md)).

- **Maior:** muda o que o projeto precisa fazer à mão na atualização (regra dura nova que reprova
  código existente, arquivo que muda de lugar, watchdog que passa a bloquear algo novo).
- **Menor:** regra, skill ou watchdog novo que o instalador aplica sozinho.
- **Correção:** texto, defeito de watchdog ou de skill, sem regra nova.

Toda PR que muda `desenvolvimento/agentes/` sobe a versão e acrescenta a entrada aqui.

## 6.3.1 (2026-12-08)

Vindo do Excurfly (stacklabs3/excurfly#3102): a fila de sobras mesclada reabria com o mesmo nome.

- **A Torre não reabre a fila de sobras que já entrou na branch base** (`skills/torre/torre.py`,
  `avancar_estado`). Quando a fila de sobras entra, as branches que ela tratou saem de
  `fora_da_dev.itens`. Antes, a varredura dessa volta era de antes do merge: o `planejar` da mesma
  volta reabria `ajustes-sobras-<n>` com um `aberta_em` novo, e a PR mesclada (criada antes dele)
  nunca mais contava. No Excurfly, em 08/12, isso deu quatro execuções a mais depois do merge. O
  teste `FilaDeSobrasMesclada` cobre o caso.

## 6.3.0 (2026-12-08)

Vindo do Prospeccao: a Torre do método decide pelas quatro lentes (`skills/torre/CICLO.md`,
*Decisão pelas quatro lentes*), mas o método não trazia duas delas. Sem elas, toda decisão da Torre
saía `bloqueado` com "Unknown skill".

- **`ceo-advisor` e `cto-advisor` entram nas recomendadas**, em `agentes/skills/recomendada/`, e o
  instalador as leva a cada projeto. A cópia é fiel a `alirezarezvani/claude-skills`
  (`c-level-advisor/skills/`, commit `40b19f3`, licença MIT, com o `LICENSE` em cada pasta). As
  referências a `../agent-protocol/`, `culture-architect/`, `board-deck-builder/` e
  `company-context.md` são do repositório de origem e não existem aqui: a lente segue sem elas.

## 6.2.0 (2026-12-05)

Vindo do Excurfly, onde código editado pelo Bash com o caminho numa variável passou sem vigia
(#3045, #2948; decisão Q77 do lote 21).

- **`vigia-codigo` e `vigia-teste` também pelo git**
  ([ADR 0030](adr/0030-vigias-do-bash-tambem-pelo-git.md)): o `guarda-bash` marca o início de cada
  comando, e os dois vigias conferem, além dos alvos lidos do texto, os arquivos que o git vê mudados
  e que foram gravados durante o comando. Passam a voltar na hora o `for a in …; do cat > $a/src/x.ts`,
  o `open(f'{a}/src/x.ts', 'w')` do `python` e o `sed -i "$f"`. Fora: caminho livre sem issue, comando
  que muda mais de 30 arquivos e chamada sem `tool_use_id`. Custo medido no Excurfly: cerca de 0,17 s
  por comando, só em projeto com `docs/regras-de-codigo.json`. Falso positivo possível: outro
  processo gravando código no mesmo checkout enquanto o comando roda.

**O que o projeto faz à mão na atualização:** nada.

## 6.1.1 (2026-12-04)

Dois defeitos do `pre-push` achados no Excurfly logo depois da 6.1.0.

- **Apagar branch não roda o CI:** o push em que toda linha manda o sha local em zeros
  (`git push origin --delete <branch>`) sai sem o `ci`, porque nada sobe. Apagar a `main` segue
  barrado. Antes, o CI conferia o checkout inteiro e barrava o delete pelo que estivesse na pasta.
- **O `pre-push` confere só o que sobe:** o `ci` ganhou `--so-commitado`, que o `pre-push` passa:
  o validador lê só os arquivos dos commits desde a base, sem o modificado sem commit e sem o não
  rastreado. No Excurfly, um rascunho de teste em `.scratch/` sem `RK` barrava todo push do checkout
  principal. O `ci` à mão segue lendo o que ainda não tem commit.

## 6.1.0 (2026-12-04)

Junta a 5.0.2, que ficou atrás da 6.0.0 sem sair, aos acertos que a validação da 6.0.0 contra o
Excurfly achou.

- **Skills encobertas, mesma regra nos dois lados** (era a 5.0.2, PR 80;
  [ADR 0028](adr/0028-skills-do-projeto-vencem-as-pessoais.md)): o watchdog e o instalador listam as
  skills do mesmo jeito. Uma skill do projeto que é link para uma pasta conta nos dois, e o
  `--mover-homonimas` a enxerga; dentro da skill, link não é seguido: compara-se o alvo dele. Pasta
  pessoal ilegível não derruba a instalação: a skill entra no relatório como `HOMÔNIMA`. O backup do
  `--mover-homonimas` fica ao lado da pasta real das skills pessoais, e a skill que não move vira
  `NÃO MOVIDA`. O watchdog compara só a skill chamada, e a mensagem diz como instalar ou atualizar a
  skill de máquina `setup-stacklabs`.
- **Lentes de *A Torre decide*:** `orquestracao.md` pede a `cpo-advisor` só quando a pergunta é de
  produto e ela ajuda, como o kickoff da Torre já dizia; a 6.0.0 a pedia sempre.
- **Claim sozinho:** `issue-tracker.md` diz que o `gh issue edit <n> --add-assignee @me` roda num
  comando só seu, porque o watchdog lê o responsável antes de o comando rodar e nega a cadeia com
  `&&` ou `;`.
- **Torre:** o `renderizar_kickoffs.py` volta a conferir que o kickoff de fila e o de retomada citam o
  pré-implementador.

**O que o projeto faz à mão na atualização:** nada além do que a 6.0.0 pede.

## 6.0.0 (2026-12-04)

Vindo do Excurfly, que roda assim desde o piloto conjunto de 02/12/2026 (lotes 18 a 20). Entra antes
de o piloto terminar, por decisão do humano: o que a medida descartar sai numa versão seguinte.

- **Torre autônoma (skill `torre`):** leva sozinha as issues do projeto até o fim, em execuções
  headless do Claude Code (Opus), cada uma na sua worktree. Ciclo do lote: a fila de ajustes deixa a
  base verde, o lote abre, um planejador divide o par em duas filas sem arquivo em comum, as filas
  rodam o `/orquestrar-issues` e fazem o merge, e a fila de ajustes fecha o lote. A configuração mora
  no projeto, em `.claude/torre/configuracao.json` (modelo em `configuracao.exemplo.json`); `repo`,
  `branch_base` e `comando_integrar` são obrigatórios, e as demais chaves, quando faltam, fazem a
  Torre pular o passo e avisar.
- **Pré-implementador:** papel novo, em Sonnet, que confere a entrada da issue e o contrato antes do
  código; todo adendo pede nova conferência.
- **Orquestração do piloto no `/orquestrar-issues`:** pareceres do revisor e do conferente publicados
  na issue a cada ciclo e conferidos antes do merge (`conferir-pareceres-da-issue.py`); um ciclo a
  mais; conferência das regras `revisor` por tipo de prova (`conferir-regras-do-parecer.py`, campo
  `verificacao.evidencia` em `docs/regras-de-codigo.json`); fatos do contrato conferidos antes do
  pré-implementador (`conferir-fatos-do-contrato.py`); limite de 300 mil medido pelo orquestrador
  (`medir-contexto.py`); fato do repo só passa adiante conferido.
- **Contrato curto:** linha *Reaproveita*, critérios citados pelo número (`C3 → teste`), só as regras
  que pedem decisão no diff, correção por adendo.
- **Regras duras novas (26 a 28):** contrato conferido antes do código, uma fonte só para o critério
  (o corpo da issue), a Torre decide.
- **Implementador em Sonnet no ciclo 1** e Opus na correção (ADR 0029, emenda a 0026).
- **Remendos nas skills do Matt**, aplicados pelo instalador por âncora: `to-tickets` (*Slices of
  this repo*, critérios `C1…`, `## Cobre`, `## Contexto técnico`, checagem de cobertura), `triage`
  (desfechos e `AGENT-BRIEF.md`; sai a trava, para a Torre triar) e `pr` (a prova que o critério
  pede). Âncora que some ou se repete no upstream faz a instalação falhar.

**O que o projeto faz à mão na atualização:** acrescentar `verificacao.evidencia` às regras `revisor`
de `docs/regras-de-codigo.json` que não aceitam linha (sem o campo, vale `linha`); quem usa a Torre
passa a configuração para as chaves novas (a do Excurfly está pronta em
`skills/torre/testes/configuracao-excurfly.json`) e sobe por `.claude/skills/torre/torre.py`.

## 5.0.1 (2026-11-28)

- **Endereço novo do Stack-Labs:** o repositório mudou para `stacklabs3/Stack-Labs`. O instalador
  baixa de lá e grava esse nome no `ORIGEM.json`, e as instruções de clone apontam para ele. O
  endereço antigo só funcionava pelo redirecionamento do GitHub.

## 5.0.0 (2026-11-28)

Maior: um watchdog passa a bloquear algo novo. No Claude Code, a skill pessoal em `~/.claude/skills/`
vence a de mesmo nome do projeto, e no Excurfly 23 skills do método rodavam de cópias pessoais
diferentes ([ADR 0028](adr/0028-skills-do-projeto-vencem-as-pessoais.md)).

- **Skill encoberta:** a skill do projeto com homônima pessoal de conteúdo diferente (fora
  `target/`). As três skills de máquina nunca contam. O glossário ganha o termo e a constituição a
  regra 25.
- **Watchdogs:** o `sessao-inicio` lista as encobertas; o `guarda-skill` (PreToolUse `Skill`, novo)
  e o `vigia-prompt` barram chamar ou digitar uma delas. Na etapa `observacao`, só avisam. O
  `.claude/settings.json` ganha o hook do `guarda-skill`.
- **Instalador:** o relatório ganha `HOMÔNIMA <nome>`, e o `--mover-homonimas` move as encobertas
  para `~/.claude/skills-encobertas/<data>/`, sem apagar. Com a pasta pessoal num repositório git,
  ele recusa e só lista.
- **Na atualização:** se o relatório trouxer `HOMÔNIMA`, o agente roda o `--mover-homonimas` (passo
  4 do `/setup-stacklabs`). Até lá, a skill encoberta fica barrada no projeto.

## 4.7.0 (2026-11-19)

Vindo do Excurfly, que separou o que só entra depois do lançamento de um cliente
(stacklabs3/excurfly#2375).

- **Issue adiada:** um terceiro eixo de label, ao lado da triagem e dos `wayfinder:*`, que marca a
  issue para depois de um marco do projeto sem trocar o rótulo dela. O nome mora numa tabela nova
  do `triage-labels.md` (padrão `adiada`); o setup não cria a label, o projeto cria quando precisar.
- **Fora das fronteiras:** a fronteira do `/orquestrar-issues` e a *Frontier query* do `/wayfinder`
  pulam a issue adiada, mesmo em `ready-for-agent`. O glossário ganha o termo e a *Fronteira* o cita.

## 4.6.1 (2026-11-12)

Ajustes vindos da validação da documentação do Excurfly, onde o projeto já roda assim.

- **Implementador roda os testes afetados**, não a suíte completa: a suíte roda uma vez, no CI da
  PR.
- **Implementador usa a trava do projeto:** o comando pesado vai pela trava que o `AGENTS.md` do
  projeto define em *Regras deste projeto*; sem ela, pelo `rodar pesado`.
- **Revisor só lê o diff:** não roda a suíte nem o `rodar ci`. Com isso, a revisão por modelo dos
  testes (ADR 0015) sai do caminho do revisor e fica para quem roda o `rodar ci` à mão.
- **`rodar contexto`:** o "chamado por" deixa de fora `.scratch/`, `.claude/` e os demais caminhos
  livres, como o índice dos termos já fazia.

## 4.6.0 (2026-11-09)

Ajustes vindos da retro das sessões de issue do Excurfly.

- **`guarda-bash` pelo alvo da escrita** ([ADR 0027](adr/0027-watchdogs-pelo-alvo-da-escrita.md)): barra
  o comando que grava, move ou apaga um caminho protegido, não o que só o cita. Passam
  `rodar ci > "$TMPDIR/log"`, o heredoc cujo texto cita `.claude/agents` e o `python` que grava
  `.claude/orquestracao/*.json`; passam a barrar `rm -rf .claude`, `bash -c "rm …"` e `find … -delete`.
- **`vigia-codigo` e `vigia-teste` também no Bash:** o arquivo gravado por `sed -i`, heredoc ou
  `python` volta com a regra quebrada na hora, como no Edit. O `.claude/settings.json` ganha o
  `Bash` nos dois. A constituição (regra 24) e o implementador mandam editar código com Edit e
  Write, porque o `guarda-edicao` só vê essas ferramentas.
- **`rodar contexto` com um nome por consulta:** frase com identificadores vira uma consulta por
  identificador, com as respostas juntas e os sem ligação numa linha; frase sem identificador segue
  como o texto livre da 4.5.0. O `#issue` acha os commits que o citam em qualquer branch e a branch `issue/<n>-*` que ainda não entrou: antes
  só via o primeiro pai do HEAD e voltava vazio para a issue integrada numa `integracao/*`. A regra 23,
  os quatro papéis e a `/orquestrar-issues` dizem "um nome por consulta".
- **Worktree de issue pronta:** a `/orquestrar-issues` traz o `preparar-worktree.sh`, que o
  implementador roda antes do primeiro type-check ou teste. Ele roda o `.claude/preparar-worktree.sh`
  do projeto, se houver, ou instala pelo lockfile de cada pasta, troca o `node_modules` em symlink
  para o checkout principal por instalação e copia o `.env` que falta.
- **Push por URL:** o `pre-push` acha o remoto de mesma URL (ou o `origin`) e compara com a branch
  padrão dele, em vez de `https://…/main`, que não existe. O `issue-tracker.md` manda `git push origin <branch>`.
- **Subprojeto com `CLAUDE.md`:** `docs/agents/subprojetos.md` registra o padrão do monorepo: a raiz
  manda ler o `CLAUDE.md` do subprojeto com Read, e ele é índice, com o detalhe em `docs/agents/`.

## 4.5.0 (2026-11-09)

Ajustes vindos da retro de 10 sessões do Organiza-ai: o `rodar contexto` rodou 28 vezes e só devolveu
termos do glossário, e o implementador seguiu com 47 buscas antes da primeira edição.

- **`rodar contexto` navega o código:** por termo da consulta, devolve as seções `código` e `testes`
  (cada teste com o código que testa), as ADRs que citam o termo do glossário, os riscos `RK<n>` dos
  testes achados e do registro, as issues desses arquivos e, quando o projeto tem, o ponteiro ao
  `docs/mapa-do-codigo.md`. Código e testes mostram o triplo do `--limite` (15 por padrão).
- **Guarda-bash sem falso positivo:** o comando é lido com as aspas, o cano e o heredoc do shell. Só
  conta como leitura de código um caminho que existe, dentro do projeto, fora do `.gitignore` e do
  `.claude/`; o padrão do `grep`, o script do `sed` e o texto entre aspas de um `gh` ficam de fora.
- **`.claude/metodo.json` é opcional:** o `docs/agents/watchdogs.md` diz que a ausência é a etapa
  `completo` com os ajustes no padrão.

## 4.4.0 (2026-11-04)

- **Conferente em Sonnet** ([ADR 0026](adr/0026-conferente-em-sonnet.md)), para poupar o limite
  semanal; implementador, revisor e diagnosticador seguem em Opus. Fecha a PR 33, que também punha a
  1ª implementação em Sonnet e foi superada pela ADR 0023 (o implementador escreve o contrato).
- **Linha de base da mutação:** o tipo `comando` do validador aceita `antes`, que roda primeiro (a
  suíte). Se ele falha, a violação começa por `linha de base falhou`, com o nome do teste vermelho, e
  a mutação nem roda; score baixo continua aparecendo como antes. Issue 60.
- **Regras que só o revisor cobra:** o revisor dá o veredito de cada regra `"tipo": "revisor"` em todo
  parecer (`R<n>: cumprida`, `quebrada em <arquivo:linha>` ou `não alcança o diff`), e a
  `/auditar-metodo` lista essas regras, confere a amostra de PRs e recomenda automatizar, manter ou
  tirar. Issue 61.

## 4.3.0 (2026-11-04)

Ajustes vindos da retro de uma rodada de orquestração do Organiza-ai.

- **Contrato da fatia:** cada teste traz o **dano**, a mudança no código que o deixa vermelho, e
  cada regra de validação que o diff cria ou muda traz a tabela de **aceitos e recusados**. O
  revisor aplica o dano de cabeça: teste que continuaria verde não cobre o risco que cita.
- **Revisor e conferente** revisam o diff inteiro a cada ciclo, também o trecho que um ciclo
  anterior aprovou: achado deixado para depois gasta um ciclo de correção.
- **`/orquestrar-issues`:**
  - no passo 2, avisa quais issues vão pedir autorização do humano (navegador, conector,
    computador) e pede já;
  - o estado `integrada` passa a se chamar `na-integracao` (o antigo continua valendo ao retomar), e
    cada issue aprovada é relatada em três linhas: branch, integração e `main`;
  - branch já aberta noutra worktree se usa lá (`git -C`), em vez de outra branch ou checkout forçado.
- **Trava do projeto:** quem espera vê o pid e o comando de quem a segura.

## 4.2.0 (2026-11-04)

- **Dois projetos rodam juntos na mesma máquina.** A trava global `~/.stacklabs/pesado.lock` deu
  lugar ao subcomando `sh .claude/watchdogs/rodar pesado "<comando>"`: um comando pesado por vez em
  cada projeto, e projetos diferentes juntos até as vagas da máquina (2 em 8 GB, 5 em 16 GB)
  ([ADR 0025](adr/0025-trava-por-projeto-e-vagas-de-memoria.md)). Os watchdogs passam a pedir Rust 1.89.
- No Linux com systemd de usuário, cada comando pesado roda com o limite de memória da vaga
  (cgroup): quem passa dele morre sozinho, não a máquina nem o shell do agente.
- Derrubar o `rodar pesado` derruba todos os processos do comando, e o que ele deixar para trás é
  encerrado com a trava: nenhum dev server órfão. Sem terminal (o agente), o comando não lê o
  teclado: um prompt de senha do git ou do ssh falha na hora em vez de travar; configure as
  credenciais antes.
- O heap do Node deixa de ser forçado (era 4096 MB); o pico se controla pelos workers de cada
  projeto. `STACKLABS_HEAP_MB` liga o teto quando a máquina precisa.
- **Push mais rápido:** o pre-push não roda a revisão por modelo (ela fica no `rodar ci`), não roda
  o CI de novo para um HEAD já aprovado contra a mesma base e não espera um dev server de pé no
  projeto (o CI pega uma vaga, não a trava do projeto).
- A revisão por modelo abre 1 `claude -p` por vez (eram 4, ~220 MB cada).
- O binário dos watchdogs fica guardado por versão em `~/.stacklabs/watchdogs/`: o segundo projeto
  copia em vez de compilar.
- A aprovação guardada do CI leva o hash do binário dos watchdogs: depois de atualizá-los, o push
  roda o CI de novo.
- **Instalador:** ao atualizar os watchdogs, apaga a compilação anterior do projeto
  (`.claude/watchdogs/target/`). Antes, com um clone local (`STACKLABS_ORIGEM`), a cópia guardava
  datas antigas, o cargo religava o artefato velho e o relatório dizia `COMPILADO` com o binário da
  versão anterior rodando.
- Guia humano: *Preparar a máquina para dois projetos* (swap, limite e workers) em
  `humanos/orquestracao.md`. Glossário: **comando pesado** e **vaga**. `docs/agents/watchdogs.md`:
  seção *Rodar um comando pesado* e os limites dela.
- **Base do CI:** o `pre-push`, o `rodar ci` sem `--base` e a regra `mensagem-de-commit` comparam
  com a branch padrão do remoto (`origin/HEAD`), não mais com `origin/main` fixo: projeto em que a
  `dev` faz o papel da `main` deixa de remendar o `pre_push.rs`. Sem `origin/HEAD`, continua a `main`;
  para gravá-lo, `git remote set-head origin -a`.

## 4.1.0 (2026-11-04)

- **Antes da primeira atualização, uma vez por máquina:** reinstale as skills com o comando do
  `AGENTS.md` do Stack-Labs. Depois disso, a skill se atualiza sozinha.
- O `/setup-stacklabs` atualiza sem intervenção: a pessoa só dispara a skill
  ([ADR 0024](adr/0024-atualizacao-do-metodo-sem-humano.md)). O `--atualizar-watchdogs` saiu, e o
  instalador atualiza os watchdogs por padrão, depois de compilar a fonte à parte.
- O instalador mescla `.gitignore` e `.claude/settings.json` sozinho e tira do projeto o arquivo de
  watchdog que saiu da fonte.
- Comandos novos: `--conferir-skill` (roda a cada `/setup-stacklabs` e `/adotar-metodo-stack-labs`),
  `--verificar` e `--concluir-pr <número>`.
- O `guarda-bash` barra `STACKLABS_ORIGEM`, `MATT_ORIGEM`, `--permitir-regressao` e a label
  `altera-watchdogs` aplicada direto pelo agente.

## 4.0.0 (2026-11-03)

- **Ao atualizar os watchdogs:** o `guarda-edicao` só libera código quando a issue ativa tem o
  comentário `## Contrato da fatia`: o que o diff toca e o vizinho que imita, as seams com os riscos,
  as regras de código que o alcançam, os termos, as ADRs e os critérios de aceite. Regra 24 do
  `AGENTS.md`, `docs/agents/contrato-da-fatia.md`, [ADR 0023](adr/0023-contrato-da-fatia-antes-do-codigo.md).
  Rode o `--atualizar-watchdogs`.
- Hook novo `vigia-codigo`: a cada edição de código, devolve na hora a regra de
  `docs/regras-de-codigo.json` que o arquivo quebra (`ast-grep`, `termo-evitado`, `todo-sem-issue`),
  com a regra de onde nasceu, em vez de esperar o validador no commit ou o `ci` no push.
- Os papéis da orquestração leem o contrato: o implementador o publica e implementa contra ele, o
  revisor e o conferente conferem o diff com ele, e o diagnosticador escreve o plano com a linha do
  contrato que cada passo preserva (passo `contrato:` quando precisa mudar uma).
- O implementador do primeiro ciclo roda em `medium`, porque escreve o contrato.

## 3.0.0 (2026-11-01)

- **Ao atualizar os watchdogs:** o `guarda-contexto` novo e o `guarda-bash` barram a leitura de código
  (`Read`, `Grep`, `Glob`, `cat`, `sed`, `grep`) enquanto a sessão ou o subagente não rodar
  `sh .claude/watchdogs/rodar contexto <consulta>`. Resposta vazia libera. Regra 23 do `AGENTS.md`,
  [ADR 0022](adr/0022-consulta-de-contexto-obrigatoria.md). Rode o `--atualizar-watchdogs`.
- O `rodar contexto` acha arquivo e pasta pelo nome, e enxerga `.claude/skills/` mesmo ignorada pelo git.

## 2.1.2 (2026-11-01)

- O `lint-cobre` mostra uma vez por execução o `analysis_options.yaml` por pasta, em vez de repeti-lo
  em cada regra.

## 2.1.1 (2026-11-01)

- Quem configura e quem audita acham o Dart: requisito e versão do preset no `dart.md`, Flutter e
  subpasta no `validador.md`, DT no mapa de Regras de código, e a `/auditar-metodo` vale para toda
  linguagem com arquivo de princípios.

## 2.1.0 (2026-11-01)

- O modelo Dart fica igual ao guia: caixa do E1, `avoid_print`, `implementation_imports` e as outras
  regras que o guia cita, DT5 e DT6 como `revisor`, `**/*.mocks.dart` fora do validador e do
  analisador, e a troca para `flutter analyze --fatal-infos` registrada.
- Uma receita só do OSV-Scanner, conferida na documentação da v2.7.0:
  `osv-scanner scan source --lockfile pubspec.lock`.
## 2.0.1 (2026-11-01)

- A revisão por modelo mostra o nome certo de `testWidgets`, `goldenTest` e `patrolTest`, também com a descrição na linha de
  baixo.
## 2.0.0 (2026-11-01)

- **Ao atualizar os watchdogs:** o `lint-cobre` passa a reprovar `analysis_options.yaml` versionado
  dentro da pasta de um `config` declarado e fora da lista de `config`, porque esse arquivo cala o
  lint da pasta. Um arquivo por pasta que passava pode reprovar: apague-o ou declare-o em `config`.
  Arquivo ignorado pelo git não dispara ([ADR 0021](adr/0021-dart-no-ci-local.md)).

## 1.0.0 (2026-10-25)

Primeira versão marcada: o método como estava no commit `c7c1fa1`, mais:

- `desenvolvimento/VERSAO` e este changelog; o instalador grava a versão em
  `.claude/skills/ORIGEM.json`, mostra a mudança de versão no relatório (`VERSÃO`) e instala uma
  versão marcada com `--versao <x.y.z>`.
- O `AGENTS.md` do modelo traz a seção `## Regras deste projeto`, com `### Acrescentadas` e
  `### Afastadas`. Na atualização, o instalador troca o resto do arquivo pelo modelo novo e mantém a
  seção (`MESCLADO`), sem mesclagem à mão.
- Instalação: label que o `gh` não cria (sem login ou sem `origin`) vira `FALHA` no relatório em vez
  de abortar no fim com o projeto já copiado; fora de um repositório git, o erro diz o que fazer; o
  `cp` das skills de entrada não depende de `{a,b}` do shell, e a pasta `.claude/skills` é criada.
- Watchdogs configuráveis por projeto: campo `ajustes` de `.claude/metodo.json` com
  `caminhosLivres`, `branchesDescartaveis` e `contexto` (limites da smart zone).
- O agente não abre mais PR no Stack-Labs com regra específica de um projeto: a regra fica no projeto
  (`AGENTS.md`, `metodo.json` ou `regras-de-codigo.json`); levar ao método só a pedido do humano.
