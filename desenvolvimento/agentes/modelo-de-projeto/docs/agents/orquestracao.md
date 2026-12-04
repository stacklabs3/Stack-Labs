# Orquestração de issues

Como a casa implementa a fila de issues `ready-for-agent` (ADRs 0005 e 0016 do método). Uma sessão própria,
aberta com `/orquestrar-issues <N>`, tem um **orquestrador** que dispara os papéis de
`.claude/agents/` numa **sessão do Claude por issue**, de janela limpa, que leva a issue até o fim
por um ciclo fixo, um papel por vez; só então abre a sessão da próxima. Os passos, o
esforço por ciclo e o estado da rodada estão na skill `/orquestrar-issues`; aqui está o porquê de
cada peça.

## Quando recomendar

Ao terminar um `/to-tickets` ou um `/triage` que deixou issues em `ready-for-agent`, recomende a
orquestração ao humano e gere, com o `/nova-sessao`, o kickoff da janela do orquestrador. Num projeto
em adoção, só a partir da etapa `planejamento` ([adocao.md](adocao.md)). O agente pode chamar a skill
sozinho (o kickoff colado não trava); a fila e a branch continuam decisão do humano, no passo 2. Sem
humano na linha, quem abre as filas é a Torre (*O ciclo do lote*, abaixo).

- **Trilhas independentes** (filas sem arquivo em comum): uma sessão de orquestrador por trilha, cada uma
  com a sua branch de integração e o seu estado em `.claude/orquestracao/`.
- **Dentro de uma trilha, nada em paralelo:** uma issue por vez, até o fim. Paralelismo só entre
  trilhas, e só com filas sem arquivo, contrato ou migração em comum.
- Em qualquer caso, **todo comando pesado roda pela trava do projeto** (a do `AGENTS.md`, *Regras
  deste projeto*) ou, sem ela, por `sh .claude/watchdogs/rodar pesado "<comando>"` (detalhe na
  skill): um por vez em cada projeto, e projetos diferentes juntos até as vagas de memória da máquina
  (ADR 0025).

## Os papéis

| Papel | Faz | Edita? |
|---|---|---|
| `pre-implementador` | Confere a entrada da issue e o contrato da fatia antes do código, e publica o parecer | Não |
| `implementador` | `/tdd` na branch da issue; num ciclo de correção, só o plano do diagnosticador | Sim |
| `revisor` | Eixo *Standards* do `/code-review`: padrões do projeto, testes, vocabulário | Não |
| `conferente` | Eixo *Spec* do `/code-review`: o feito bate com a issue e o spec? | Não |
| `diagnosticador` | Causa raiz dos achados reprovados e plano de correção | Não |

Revisão e conferência são separadas de propósito: código que segue todos os padrões pode fazer a
coisa errada, e código que faz a coisa certa pode quebrar os padrões. Um eixo não esconde o outro.

Todos leem o mesmo **contrato da fatia**, com os adendos, publicado na issue pelo implementador antes
do código ([contrato-da-fatia.md](contrato-da-fatia.md)): a primeira escrita já sai dos documentos, e
o ciclo de correção resolve o achado dentro do que o contrato fixa, em vez de deixar o código à
deriva.

## O ciclo de uma issue

```
pré-implementador (entrada) → implementador (contrato) → pré-implementador (contrato)
  → implementador (código) → revisor → conferente
  ├─ dois APROVADO → merge na branch de integração → próxima issue
  └─ algum REPROVADO → diagnosticador → implementador (plano) → revisor → conferente → …
                        (até 2 ciclos de correção, e um a mais se só o revisor reprova;
                         depois, a issue volta para needs-triage)
```

Cada issue roda este ciclo numa sessão própria (o `start_session` do app; sem ele, subagentes). O
orquestrador acompanha pela fonte, com ou sem aviso de fim: confere os pareceres e a branch, faz o
merge e só então abre a sessão da próxima.

Duas issues devolvidas seguidas param a rodada: algo comum a elas precisa de um humano.

### Por que cada peça

| Peça | Por quê | Onde está |
|---|---|---|
| Pré-implementador | um contrato pôs fora dele o que a issue pedia, e ninguém o conferiu antes do código (stacklabs3/excurfly#2965); premissa falsa custa uma pergunta, não um ciclo | `/orquestrar-issues`, *O pré-implementador* |
| Fatos do contrato pela máquina | caminho, risco e linha inventados no contrato passavam pelo parecer | `conferir-fatos-do-contrato.py`, na skill |
| Contrato curto, com *Reaproveita* | o contrato longo perdia critério, e a duplicação era o motivo de reprovação mais comum | [contrato-da-fatia.md](contrato-da-fatia.md) |
| Uma fonte só para o critério | decisões ficavam em comentário ou divergiam da ADR | `AGENTS.md`, a regra; [contrato-da-fatia.md](contrato-da-fatia.md) |
| Um ciclo a mais | das issues devolvidas, a maioria tinha o conferente aprovado, e a triagem só repetia a lista do revisor | `/orquestrar-issues`, passo 3, item 6 |
| Prova do dano no relato | relatos diziam "apliquei o dano" e o teste seguia verde com ele | `/orquestrar-issues`, *As frases do brief* |
| Regras `revisor` impressas, com a prova de cada uma | nenhuma máquina as confere, e a prova que não cabe numa linha obrigava o revisor a inventar uma | `/orquestrar-issues`, *Conferência das regras*; [validador.md](validador.md) |
| Parecer publicado na issue | o parecer que fica só na conversa não se audita | `/orquestrar-issues`, passo 3, item 4; `conferir-pareceres-da-issue.py` |
| Andamento pela fonte | o aviso de fim às vezes não chega (stacklabs3/excurfly#2470) | `/orquestrar-issues`, *Uma sessão por issue* |
| Buscar antes de criar | sessões em paralelo criavam a mesma issue (stacklabs3/excurfly#2471) | [issue-tracker.md](issue-tracker.md) |

Os avisos (`CONFERIR`, fatos do contrato, prova do dano que falta) nascem como aviso e não bloqueiam:
viram bloqueio só depois de a medida mostrar que o alarme falso é raro.

## Branches

O desenvolvedor escolhe o nome da **branch de integração** e a base. No fim da fila ele decide:
uma PR só da integração para a base, ou uma PR por issue, empilhadas na ordem. O merge na base é
do desenvolvedor, salvo a fila do par de um lote da Torre (*O ciclo do lote*). Antes de qualquer
merge, o `conferir-pareceres-da-issue.py --pr <pr>` confere os pareceres de cada ciclo nas issues que
a PR fecha.

Cada orquestrador tem a **sua** branch de integração e o **seu** estado
(`.claude/orquestracao/<nome-da-integração>.json`) e não toca nos de outra trilha. A sessão de
cada issue trabalha na sua worktree, criada a partir da integração. Como o git não abre a mesma
branch em duas worktrees, quem precisa de uma branch trabalha na worktree onde ela já está.

Uma issue aprovada fica **na integração**, não na base: só chega lá pela PR do fim da fila. Por
isso o relato de cada issue diz sempre as três posições (branch, integração, base).

## Autorizações do humano

Navegador, conector e computador são autorizados pelo humano, na sessão. O orquestrador avisa no
passo 2, junto com a fila, quais issues vão pedir o quê: pedida no meio da rodada, a autorização
para a issue até alguém responder.

## Esforço e modelo

No primeiro ciclo, o implementador, que escreve o contrato da fatia (ADR 0023), e o revisor, que
precisa achar tudo na primeira passada, já rodam em `medium`: numa fila do Excurfly, 4 de 12 ciclos de
correção vieram de problema que já estava no commit revisado antes. O pré-implementador roda em
`medium` e o conferente começa em `low`; o diagnosticador e os ciclos de correção rodam em `medium`.
Modelo e esforço vão em cada chamada, para mudar sem editar os papéis. O pré-implementador e o
conferente rodam em Sonnet, para poupar o limite semanal do plano: eles conferem lista contra lista.
Quem escreve, julga ou conserta fica em Opus (ADR 0026).

## A Torre

A **Torre** é a execução das filas sem humano na linha: ela abre o lote, planeja os pares, abre as
filas e a fila de ajustes, cada uma numa execução headless do Claude Code com worktree própria. Num
projeto com a Torre, a sessão principal de toda execução e todo subagente rodam com o modelo explícito
na chamada (`--model`, `model:`): sem ele, o `claude` herda o padrão da conta.

### A Torre decide

Sem humano a quem perguntar, a decisão de produto e o conflito entre regras ou ADRs se decidem na
própria execução (regra **A Torre decide** do `AGENTS.md`):

1. **Pesquise** e cite as fontes (regra 2).
2. **Passe pelas lentes:** `human-architect-mindset` e `domain-modeling`, e, quando o projeto as tem,
   `ceo-advisor` e `cto-advisor`; a `cpo-advisor` entra quando a pergunta é de produto e ela ajuda.
3. **Confira as decisões que já existem:** para cada ADR, decisão ou item de spec do assunto, o trecho
   citado e `concorda` ou `exige alteração`. A que exige alteração atualiza o documento contraditório no
   mesmo trabalho (a emenda da ADR vai na PR da issue).
4. **Registre** a decisão no corpo da issue (regra **Uma fonte só para o critério**), com o link do
   comentário que traz as fontes.

Com o humano presente, ele decide. Fica com ele, em `ready-for-human`, só o que só a pessoa faz:
pagar, inserir credencial, enviar algo a alguém, aparelho físico, conta real ou informação que só ele
tem. O grilling com ele na linha (regra 10) e a aprovação de protótipo (regra 11) ficam como são.

## O ciclo do lote

O CI completo em toda PR era o maior gargalo das filas, e a fila de ajustes depois de cada par tomava
cerca de 40% do tempo. Por isso a Torre roda as filas em **lotes**, e o merge na base é sempre dela,
nunca de uma sessão de controle:

1. **O lote:** antes do primeiro par, a Torre escolhe até N issues `ready-for-agent`, as mais antigas
   primeiro. Issue que fica `ready-for-agent` depois disso (triagem, issue aberta por uma fila) entra
   no lote seguinte.
2. **Os pares do lote:** um atrás do outro, cada um planejado só com as issues do lote que faltam. No
   **par**, duas filas de orquestradores em paralelo, sem arquivo, contrato ou migração em comum. Cada
   uma mantém o ciclo da issue, com revisor e conferente, e ao terminar faz o merge direto na base pelo
   comando de merge sem CI completo que o projeto define em *Regras deste projeto*; vale a checagem
   rápida do push. Entre dois pares do lote não há fila de ajustes. O lote acaba quando nenhuma issue
   dele segue `ready-for-agent`, ou quando o planejador deixa de fora todas as que restam.
3. **A fila de ajustes do lote:** com a última fila do lote na base, abre sozinha. A primeira rodada é
   o comando de CI do projeto com os logs de debug guardados, sem corrigir nada, para listar os erros.
   Depois corrige por causa; a última rodada é completa e dá verde sobre o commit final, com o
   relatório comentado na PR, e só então o merge. Lote que acaba sem nenhuma fila na base não abre
   fila de ajustes.
4. **A trava do lote:** lote novo só abre com a base verde por uma fila de ajustes.

Risco aceito: a base pode ficar vermelha durante o lote inteiro, e o que publica a cada push nela
publica o vermelho junto. O projeto que adota o lote diz em *Regras deste projeto* o comando de merge
do par, o comando de CI e o que publica a cada push na base.

## Watchdogs na orquestração

- Cada subagente aparece para os hooks com o próprio `agent_id`: a regra de uma issue ativa vale por
  subagente implementador, e os demais papéis não editam.
- **Limite de 300 mil.** O orquestrador mede a própria transcrição antes de disparar cada subagente
  (`medir-contexto.py`) e, em 300 mil ou mais, passa a rodada a uma janela nova (passo 4 do
  `SKILL.md`). Nas
  sessões normais vale o `ajustes.contexto` do `.claude/metodo.json`; sem ele, 450k e 550k.
- O `vigia-prompt` roda a cada prompt. Na execução headless a volta de um subagente em primeiro plano
  não é prompt (a de um em segundo plano é): execuções da Torre passaram do aviso de 450 mil sem
  recebê-lo. Por isso quem mede é o orquestrador.
- O `guarda-edicao` mede a transcrição da principal em toda edição, também na do subagente: principal
  acima do limite duro barra o implementador, e o contexto do próprio implementador não o limita.
