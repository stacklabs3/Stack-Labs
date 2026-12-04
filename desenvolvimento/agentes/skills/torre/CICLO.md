# O ciclo da Torre

Referência do que a Torre (`torre.py`) faz a cada volta. Como ligar, parar e configurar: [SKILL.md](SKILL.md). Os
números entre parênteses são as chaves da configuração (`.claude/torre/configuracao.json`); "base" é a `branch_base`.

Por que headless: o app desktop recusa abrir sessão em turno disparado pelo relógio ou por outra sessão, e o watchdog
barra o segundo ticket de wayfinder na mesma sessão. Cada execução da Torre é uma sessão nova: um ticket de wayfinder
por execução, uma fila por execução.

## O ciclo do lote

1. **Fila de ajustes**, sozinha: deixa a base verde no CI local (`comando_ci_local`; sem ele, nos testes do projeto) e
   traz para a base o que está fora dela (M2). A fila de ajustes nunca roda junto de outra fila de código. As issues de
   `issues_de_ajustes` não vão para o planejador: quando não há candidata para o par, abrem a fila
   `ajustes-issues-<n>`, só delas, que confere item a item o que ainda vale e fecha a issue no merge.
2. **Abrir o lote**: com a base verde, a Torre grava em `codigo.lote` do estado as `tamanho_do_lote` candidatas
   `ready-for-agent` mais antigas; as que o planejador deixou de fora no lote anterior vão por último, e as de
   `prioridade_do_lote` passam à frente, na ordem da chave. Issue que fica `ready-for-agent` depois disso espera o lote
   seguinte. Quando as únicas candidatas são as que o lote anterior deixou de fora e ele não levou nada à base, o lote
   não abre até aparecer candidata nova.
3. **Planejar o par**: uma execução recebe só as issues do lote que faltam e grava `.scratch/torre/pares/par-<n>.json`
   com duas filas sem arquivo, contrato ou migração em comum (fora `arquivos_compartilhados_no_par`) e a faixa de
   riscos de cada uma. Issue de fora do lote que o plano traga sai das filas. O plano com as filas vazias e o `fora`
   preenchido acaba o lote. O plano com uma fila só traz `segunda_fila_vazia` (`issue`, `impedimento`, `qual`), depois
   de o planejador buscar qualquer divisão sem arquivo em comum. O plano inválido falha duas vezes e vai para *Para o
   <humano>*; o planejador volta sozinho quando aparece candidata que ele não viu, e então o lote acaba com as que ele
   não planejou de fora.
4. **O par**: duas execuções `/orquestrar-issues`, cada uma na sua `integracao/<nome>`, que fazem o merge na base com
   `<comando_integrar> <pr> --sem-ci`. Com as duas `MERGED <base>`: se o lote ainda tem issue `ready-for-agent`, volta ao
   3, sem fila de ajustes; se não, volta ao 1 com a `ajustes-lote-<k>`, que confere as integrações de todos os pares do
   lote. Lote sem nenhuma fila na base volta direto ao 2. O par que já rodava antes do lote existir (estado de uma Torre
   anterior) fecha com a `ajustes-par-<n>`.

Risco aceito pelo ciclo: entre o primeiro par e a fila de ajustes, a base pode ficar vermelha; o CI local roda uma vez
por lote.

**Em paralelo**, até `max_laterais` laterais, nesta prioridade: o relatório das melhorias (`lateral_das_melhorias`, no
fim do ciclo de medida), `/to-spec` e `/to-tickets` de mapa no destino, `/triage` das issues sem rótulo conhecido, os
protótipos, e a avaliação de mapas, specs e grillings avulsos (a mais antiga primeiro; cada execução resolve no máximo um
ticket). A issue que a triagem devolve pedindo o `/to-spec` (`pedem_spec` no resultado, ou `#<n> … /to-spec` no
`pedem_mapa`) ganha a frente de spec como o mapa no destino; com o rótulo `spec`, começa no `/to-tickets`.

**Grillings extras**: até `grillings_extras` tickets `wayfinder:grilling` sem o `rotulo_chrome_local` rodam ao mesmo
tempo. Eles não abrem enquanto a avaliação de um mapa roda, e a lateral não avalia mapa enquanto um deles roda: as
duas poderiam resolver o mesmo ticket da fronteira.

**Reavaliar o que está parado**: a avaliação que terminou `bloqueado` ou `sem-acao` só volta quando a issue, uma
sub-issue, um bloqueio dela ou um bloqueio de sub-issue aberta mudou (`updatedAt`) depois da última avaliação, e passou
o piso de `horas_para_reavaliar_parado`; ou no prazo de `horas_de_seguranca_do_parado`, que cobre a resposta dada fora
do GitHub. Se a leitura do GitHub falhar, a issue espera a volta seguinte. O `--ensaio` lista as paradas e o motivo.

**Protótipos**: a lateral `prototipo-<n>` leva um ticket `wayfinder:prototype` até a aprovação e para ali: constrói e
audita na branch `prototype/*`, publica os prints e comenta no ticket. Nunca fecha o ticket nem porta (regra 11): a
entrega vai para *Para o <humano>*. Vale só com a branch publicada e um comentário novo no ticket. Entregue, bloqueado ou
sem ação, o ticket só volta depois de `horas_para_reavaliar_parado`. Com `settings_das_execucoes`, o protótipo não abre.

## Estado pela fonte, nunca pelo aviso

- Fila ou ajustes na base: `gh pr list --head integracao/<nome>` dá `MERGED` com base `<base>` e criada depois de a
  frente começar (o merge é squash; nome de branch se repete entre ciclos).
- Spec publicado: a issue tem o rótulo `spec`. Par planejado: o JSON do par é válido e sem issue repetida.
- O resultado que cada execução grava em `.scratch/torre/resultados/<nome>.json` só vale quando a fonte confirma; sem
  confirmação, conta como falha.

## Execuções

- **Modelo e esforço**: toda execução sai com `--model opus` (nunca o Fable: sem o `--model`, o `claude -p` herda o
  padrão da conta) e `CLAUDE_EFFORT=medium` no ambiente, seja qual for o de quem subiu a Torre. Os subagentes seguem a
  tabela de *Esforço e modelo* da `/orquestrar-issues`.
- **Worktree por execução**: a execução nova vai na `.claude/worktrees/torre-<nome>`, destacada na `origin/<base>`. Se
  ela já existe, volta para a `origin/<base>` só quando está limpa, destacada e sem commit fora de branch remota; senão
  a Torre não toca nela, anota o motivo e usa a `torre-<nome>-<k>` livre seguinte. A retomada e a continuação seguem na
  worktree da execução anterior. Nada se apaga. O `.claude/settings.local.json` do checkout principal é **copiado** para
  cada worktree (M3).
- **Limites**: no máximo `max_filas_codigo` filas de código e `max_laterais` laterais (mais os grillings extras).
  Execução sem saída nova por `minutos_sem_saida` é encerrada e reaberta uma vez como retomada; na segunda falha, vai
  para *Para o <humano>*. Execução que bate na smart zone grava `"smart-zone"` e é continuada numa nova (até
  `max_continuacoes`).
- **Contas**: toda execução nova, retomada, lateral e grilling extra nasce na conta em uso (`contas.em_uso` no estado).
  Quando o `result` de erro ou uma mensagem de erro da API cita o limite de uso, a conta fica marcada até o horário do
  aviso (com a data quando ele traz, como na cota semanal; sem horário, `minutos_conta_no_limite`), e a execução reabre
  como retomada na conta seguinte de `contas_da_torre`, sem contar como falha. Com todas no limite, a Torre espera
  (`aguardando-conta`) e põe uma linha em *Para o <humano>*.
- **Chrome local**: a Torre não abre execução com `--chrome`. A execução cujo kickoff cita issue com o
  `rotulo_chrome_local` não abre e não gasta tentativa: a issue vai para *Para o <humano>* até o rótulo sair.
- **Decisão pelas quatro lentes**: toda decisão que uma execução toma pela recomendação passa por
  `/human-architect-mindset`, `/domain-modeling`, `/ceo-advisor` e `/cto-advisor`, com `## Lentes` e
  `## Decisões conferidas` no comentário. A execução lista em `decisoes` do resultado as issues em que decidiu; com a
  lista cheia, a Torre confere no stream que as quatro foram carregadas pela ferramenta Skill e, se faltar alguma, conta
  a execução como falha e a reabre. As lentes carregam-se logo antes da primeira decisão, não no começo.

## Onde ficam as coisas (`.scratch/torre/`, fora do git)

| Arquivo | O que é |
|---|---|
| `torre-estado.json` | fase do código, lote, par, specs, avaliações, execuções, bloqueios, pedidos ao humano (`para_o_humano`) |
| `torre-status.md` | o status curto, começando por *Para o <humano>* |
| `torre.pid`, `PARAR`, `torre.log` | a Torre viva (uma por vez), o pedido de parada e o log do laço |
| `execucoes/<data>-<nome>-t<tentativa>c<continuação>.jsonl` | o stream-json de cada execução; `….kickoff.md` é o prompt exato |
| `resultados/<nome>.json` | o que a execução diz ter feito |
| `pares/par-<n>.json` | as filas planejadas do par |
| `melhorias-em-teste.json`, `melhorias-ciclo-<n>.md` | a medida de M1–M8 por ciclo e a tabela ao fim dele |

O estado gravado por uma Torre de antes da skill segue valendo: na subida, `para_o_matheus` vira `para_o_humano` e a
situação `precisa-do-matheus` vira `precisa-do-humano`; o resultado com o campo `precisa_do_matheus` ainda é lido. Os
nomes internos `fora_da_dev` ficam como eram: "dev" ali é a base.

## O que a Torre nunca faz

- Não edita, move nem desliga `.claude/watchdogs/`, `.claude/githooks/`, `.claude/agents/`, `.claude/metodo.json`,
  `.claude/settings.json` nem `.claude/state/` (regra 21), e não muda o `.claude/settings.local.json` do checkout
  principal: só o copia para cada worktree.
- Não usa `--no-verify` nem push forçado, e não faz merge ela mesma: quem faz é a execução, pelo `comando_integrar`.
- Não contorna watchdog: um bloqueio (`[watchdog …] BLOQUEADO`) vira registro com o comando que o causou (M8) e entra
  no status; nunca vira nova tentativa por outro caminho.
- Não abre `rotulos_fora` nem `issues_fora`. Protótipo, só até a aprovação.
- Não decide o que é do humano (`textos_do_projeto.ficam_com_o_humano`): vai para *Para o <humano>*.
- Termina sozinha quando não há execução rodando nem nada a abrir, com a lista das abertas que não são
  `ready-for-human` e o motivo. A volta em que uma execução terminou nunca dá o fim: o retrato dela é de antes.

## A medida das melhorias (M1–M8)

A Torre mede, por ciclo, oito melhorias que os kickoffs trazem; a medida está em `melhorias-em-teste.json` e passa com
zero.

| # | Onde está | Medida |
|---|---|---|
| M1 | bloco "A fonte, não o aviso" nos kickoffs de fila; fila viva sem saída por `minutos_fila_parada` | `M1_filas_paradas` |
| M2 | a varredura do que está fora da base, a cada `minutos_entre_varreduras_fora_da_dev`; o que ela acha vai no kickoff da próxima fila de ajustes | `M2_varreduras`, `M2_final` |
| M3 | a cópia do `settings.local.json` para a worktree | `M3_paradas_por_permissao` |
| M4 | bloco "Buscar antes de criar issue"; título quase igual a outra issue conta | `M4_duplicatas` |
| M5 | bloco "Conferência pelo squash" | `M5_squash_nao_achado` |
| M6 | bloco de delegações em todo kickoff | `M6_acoes_barradas` |
| M7 | uma execução por ticket de wayfinder | `M7_bloqueios_ja_resolveu` |
| M8 | todo `[watchdog …] BLOQUEADO` do stream, com o comando | `M8_bloqueios_de_watchdog` (relatório ao Stack-Labs) |

O ciclo de medida fecha quando a fila `ajustes-par-2` entra na base: a Torre grava `melhorias-ciclo-1.md` e, com
`lateral_das_melhorias`, abre a lateral `melhorias-ciclo-1`.
