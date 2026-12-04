---
name: torre
description: Liga, vigia e para a Torre autônoma, que leva as issues do projeto ao fim em execuções headless do Claude Code, lote atrás de lote.
argument-hint: "(nada) para subir e vigiar, ou parar"
disable-model-invocation: true
---

# Torre de controle

A **Torre** (`torre.py`, nesta pasta) leva ao fim as issues abertas que não são `ready-for-human`. No lugar de
sessões do app, abre execuções headless do Claude Code (`claude -p … --model opus`), cada uma numa worktree própria e
numa sessão nova para os watchdogs. Esta skill é a **Torre de controle**: sobe a Torre, vigia de 10 em 10 minutos e
para. O ciclo que ela segue, o estado e os limites estão em [CICLO.md](CICLO.md).

- **Sem argumento:** siga *Subir*.
- **`parar`:** siga *Parar*.

Rode tudo do checkout principal, a pasta que tem `.scratch/torre/`. Um `cd` numa worktree da Torre vira o diretório da
sessão; volte para o checkout principal antes do comando seguinte.

## Primeira vez no projeto

1. Copie o `configuracao.exemplo.json` desta pasta para `.claude/torre/configuracao.json` do projeto e ajuste cada
   chave pela tabela de *Configuração*. A configuração mora no projeto: o `/setup-stacklabs` sobrescreve esta pasta a
   cada atualização, nunca a `.claude/torre/`.
2. Rode `python3 .claude/skills/torre/renderizar_kickoffs.py`. Ele diz cada chave que falta e o que a Torre pula por
   ela (*aviso da subida*), e confere os kickoffs.

Pronto quando o `renderizar_kickoffs.py` sai com `Resultado: todos os kickoffs…` e cada *aviso da subida* que sobrou é
um passo que o projeto aceita pular.

## Subir

1. **Pré-voo, só leitura.**
   - Se houver handoff da Torre (`ls -t .scratch/torre/handoff-torre-*.md | head -1`), leia o mais novo inteiro: é a
     fonte do que mudou e do que é do humano.
   - Confira `test -f .scratch/torre/torre.pid`, `ls .scratch/torre/PARAR` e `tail -5 .scratch/torre/torre.log`.
   - Confira se outra sessão de Torre de controle está rodando (`mcp__ccd_session_mgmt__list_sessions`, quando houver).

   Pronto quando você sabe se a Torre está viva, se há `PARAR`, qual foi o último evento e se outra sessão já vigia.
   Se outra sessão vigia, ou se há `PARAR` que você não criou, relate e pergunte. Com a Torre viva e ninguém vigiando,
   pule para o passo 4.
2. **Ensaio.** `python3 .claude/skills/torre/torre.py --ensaio | sed -n '/^abriria agora/,$p'`. Cada ação sai numa
   linha própria (`  - <tipo> <nome>: <motivo>`) abaixo do cabeçalho; um `grep` pelo cabeçalho as esconde. A recusa
   (`A Torre não sobe: …`) diz a chave que falta: corrija a configuração e rode de novo.
   - Com ação na lista, siga para o passo 3.
   - Com a lista vazia, deixe a Torre parada, porque ela sairia na primeira volta. Diga ao humano o que a segura (as
     candidatas do ensaio e o *Para o <humano>* do status) e pergunte se arma o loop assim mesmo.
3. **Subir.** Apague o `PARAR` se existir e rode o laço, com o `setsid` que a mantém viva quando a sessão fecha:

   ```bash
   nohup python3 -c "import os; os.setsid(); os.execvp('python3',['python3','.claude/skills/torre/torre.py'])" >> .scratch/torre/torre.log 2>&1 < /dev/null &
   ```

   Espere numa espera em segundo plano a linha nova `Torre no ar (pid N)` no `torre.log` e o arquivo `torre.pid`.
   Pronto quando os dois existem e a primeira volta abriu a ação do ensaio.
4. **Armar o loop.** `CronCreate` com `*/10 * * * *`, `recurring: true` e o prompt
   `Torre de controle: siga .claude/skills/torre/VOLTA.md.` Rode a primeira volta agora, pelo [VOLTA.md](VOLTA.md).

Pronto quando a Torre está viva com uma execução aberta (ou o motivo de não estar está dito), o loop está armado e o id
dele foi dado ao humano, e o primeiro status saiu.

## Parar

1. `touch .scratch/torre/PARAR` e espere o **arquivo** `torre.pid` sumir, com um laço em `test -f` numa espera em
   segundo plano. `kill -0 $(cat …)` vira `kill -0 0` com o arquivo apagado e dá certo para sempre. As execuções
   seguem e são retomadas na próxima subida; para matá-las também, `kill -TERM -<pid>` de cada uma (o pid está em
   `torre-estado.json`, `execucoes.<nome>.pid`; cada execução tem o próprio grupo de processos).
2. Apague o job do loop com `CronDelete` (o `CronList` dá o id).
3. Escreva no handoff mais novo (ou num `.scratch/torre/handoff-torre-<data>.md` novo) um *Onde parou*: a hora, a
   fase do código, as execuções, o que entrou na branch base e o que é do humano.

Para parar só depois de um lote, ponha `"parar_depois_do_lote": <n>` na configuração: a Torre fecha o lote `<n>` com
a fila de ajustes dele, não abre o seguinte e sai com `FIM: Parada pedida`.

## Mexer na Torre

- **Torre parada antes de editar** o estado (`torre-estado.json`) ou a configuração: a Torre regrava o estado da
  memória a cada volta. Guarde uma cópia antes (`torre-estado.antes-<motivo>.json`).
- **O `torre.py` é do método.** Mudança nele vai ao Stack-Labs (`desenvolvimento/agentes/skills/torre/`) e chega ao
  projeto pelo `/setup-stacklabs`. Antes de levar, rode `python3 .claude/skills/torre/testes/test_torre.py` e veja os
  testes passarem; o `ConfiguracaoDoExcurfly` prova que a configuração do excurfly gera os mesmos comandos de antes.
- **O que é do projeto vai na configuração**, nunca no `torre.py`: caminho de script, branch, texto de kickoff que
  cita pasta ou serviço do projeto. Chave nova entra na tabela abaixo, com o que acontece quando falta.

## Configuração

Arquivo: `.claude/torre/configuracao.json` na raiz do projeto. A coluna *Excurfly* é o valor do projeto de onde a Torre
veio, como exemplo. Toda chave que falta aparece no log da subida (e no `--ensaio`) com o padrão usado ou o passo
pulado; nenhuma falta passa em silêncio.

### Sem estas, a Torre não sobe

A recusa diz a chave que falta. Sem elas o ciclo não fecha: a Torre acompanha o merge na branch base.

| Chave | O que é | Excurfly |
|---|---|---|
| `repo` | O repositório no GitHub, `dono/nome`. | `stacklabs3/excurfly` |
| `branch_base` | A branch que recebe o merge das filas (a `main` do método, ou a que faz o papel dela). | `dev` |
| `comando_integrar` | O script que faz o merge da PR na base. A Torre o chama como `<comando> <pr> --sem-ci` (filas do par), `<comando> <pr> --relatorio <arquivo>` (relatório do CI) e `<comando> <pr> --fechar <n>` (fecha a issue no merge). | `scripts/agents/integrar-item.sh` |

Também recusam a subida: arquivo de configuração ausente, `settings_das_execucoes` que aponta para arquivo que não
existe, e conta de `contas_da_torre` fora de `contas_do_claude`.

### Comandos e caminhos do projeto: sem a chave, a Torre pula o passo e avisa

| Chave | O que é | Excurfly | Sem a chave |
|---|---|---|---|
| `comando_ci_local` | O CI local que a fila de ajustes roda. | `scripts/ci-local.sh` | A fila de ajustes não roda CI: roda os testes dos projetos que o lote tocou e diz na PR "CI local: não configurado na Torre". |
| `ambiente_do_ci_local_nos_ajustes` | Variáveis (`{"NOME": "valor"}`) na frente de toda rodada do CI local da fila de ajustes, com o tempo e o pico de memória de cada rodada na PR. | `{}` (no lote 20: `CI_LOCAL_JOBS_POR_VEZ=2`, `CI_LOCAL_AMOSTRA_DA_MEMORIA=5`) | Nada muda; sem `comando_ci_local`, fica sem efeito e a subida avisa. |
| `trava_dos_comandos_pesados` | A trava de comando pesado que o kickoff cita. | `$HOME/.stacklabs/pesado.lock` | Junto com `comando_com_trava` ausente: o kickoff manda o comando pesado pelo `rodar pesado` dos watchdogs, a trava do método. |
| `comando_com_trava` | O script que roda um comando dentro da trava. | `scripts/homologacao/agente/com-trava.sh` | Idem. |
| `comando_preparar_worktree` | O preparo da worktree antes do primeiro teste. | o padrão | Padrão: `.claude/skills/orquestrar-issues/preparar-worktree.sh`, o do método. |
| `comando_conferir_prototipo` | O conferidor do protótipo que a rotina pronta pede. | `node scripts/prototipo/conferir.mjs` | A rotina de protótipo não pede conferidor. |
| `workflows_a_conferir_depois_dos_ajustes` | Os workflows do GitHub que a fila de ajustes confere verdes depois do merge. | `["Excurfly admin CI", "Shellcheck CI"]` | A fila de ajustes não confere workflow. |
| `settings_das_execucoes` | Um `--settings` para toda execução, com `ENABLE_CLAUDEAI_MCP_SERVERS=false`; o caminho é relativo à raiz. Com ele, **o protótipo para** (a variante do excurfly desliga o `/auditar-ui` e o `/design-audit` que o kickoff pede): a Torre anota o motivo e não abre protótipo. Molde: `settings-das-execucoes.exemplo.json`. | `.claude/torre/settings-piloto.json` | A execução sobe sem `--settings`, com os conectores, e o protótipo abre. |
| `contas_do_claude` | As contas do Claude Code: nome → `CLAUDE_CONFIG_DIR` (com `~`), ou `null` para o `claude` padrão. | `{"1": null, "2": "~/.claude-conta2"}` | Só a conta `"1"`, a padrão. |
| `contas_da_torre` | As contas em que a Torre abre execução, na ordem de uso; com uma no limite de uso, vai na seguinte; com todas, espera. | `["1"]` | Todas as de `contas_do_claude`, na ordem. |
| `rotulo_chrome_local` | O rótulo da issue que precisa do Chrome local. A Torre não abre execução com `--chrome`: a execução que cita a issue espera, e a issue vai para *Para o humano*. | `chrome-local` | Nenhuma issue é segurada. |
| `chrome_device_id`, `chrome_nome` | O navegador do bloco *Chrome local* do kickoff. Hoje sem efeito: nenhuma ação sobe com `--chrome`. | o id e o nome do Chrome do Mac | Nada muda. |
| `lados_do_par` | Os dois lados em que o planejador divide as candidatas (`[{"nome", "pastas"}]`); o nome entra no nome da fila (`fila-<letra>-<lado>`). | `servidor` (backend, organizer-web, excurfly-admin) e `fronts` (passenger-web, passenger-app, shared, design-karavana, docs, scripts) | Duas filas sem arquivo em comum, sem lado sugerido (`fila-<letra>-a` e `-b`). |
| `semente` | O estado da primeira subida: `ajustes_em_curso` (fila de ajustes já aberta, `externa: true` quando outra sessão a roda), `proximo_par` (o número e, por lado, as issues do ponto de partida) e `specs` (frentes de `/to-spec`). | a fila `ajustes-2011` de outra sessão, o par 2 e o mapa #2412 | O estado novo começa planejando o lote 1, sem fila de ajustes antes. |
| `lateral_das_melhorias` | A execução que leva adiante as melhorias que passaram no ciclo de medida M1–M8 (`titulo`, `handoff`, `branch`, `na_pr`, `pelo_triage`). | a retrospectiva de 20/11 (`chore/melhorias-retro-2011`) | A tabela do ciclo fica em `.scratch/torre/melhorias-ciclo-<n>.md` e nenhuma execução a leva adiante. |
| `parar_depois_do_lote` | O último lote que a Torre abre (veja *Parar*). | `21` | Segue lote atrás de lote. |

### Limites e listas: sem a chave, o padrão

| Chave | O que é | Padrão (Excurfly, quando difere) |
|---|---|---|
| `intervalo_segundos` | O intervalo entre duas voltas do laço. | `120` |
| `minutos_sem_saida` | Execução sem saída nova por este tempo é encerrada e reaberta uma vez como retomada; na segunda falha, vai para *Para o humano*. | `45` |
| `minutos_fila_parada` | Fila viva sem saída por este tempo conta como parada (M1). | `20` |
| `minutos_entre_varreduras_fora_da_dev` | O intervalo da varredura do que está fora da branch base (M2). | `30` |
| `dias_de_branch_para_varrer` | A idade máxima da branch que a varredura olha. | `21` |
| `horas_para_reavaliar_parado` | O piso antes de a avaliação parada (`bloqueado`, `sem-acao`) voltar quando algo mudou. | `12` |
| `horas_de_seguranca_do_parado` | O prazo em que a avaliação parada volta mesmo sem mudança no GitHub. | `72` |
| `max_filas_codigo` | As filas de código ao mesmo tempo (as duas do par). | `2` |
| `tamanho_do_lote` | As issues `ready-for-agent` de um lote. | `10` |
| `max_laterais` | As execuções laterais ao mesmo tempo (spec, triagem, protótipo, avaliação). | `1` (Excurfly: `0`) |
| `grillings_extras` | Tickets `wayfinder:grilling` a mais, em paralelo à lateral. | `0` |
| `max_continuacoes` | As continuações de uma execução que bate na smart zone. | `6` |
| `minutos_conta_no_limite` | Quanto a conta fica no limite quando o aviso não traz o horário. | `60` |
| `rotulos_fora` | Rótulos que a Torre nunca abre. | `ready-for-human`, `depois-do-lancamento`, `needs-info`, `wontfix` |
| `rotulos_de_triagem`, `rotulos_do_metodo` | Os rótulos conhecidos: issue sem nenhum deles vai para a triagem. | os do método (Excurfly soma `depois-do-lancamento`) |
| `issues_fora` | Issue → motivo: a Torre não abre. | `{}` (Excurfly: as que esperam resposta externa ou o protótipo segurado) |
| `issues_de_ajustes` | Issue → motivo: roda numa fila de ajustes só dela, quando não há candidata para o par. | `{}` |
| `prioridade_do_lote` | Issue → motivo: passa à frente na abertura do lote, na ordem da chave. | `{}` |
| `branches_a_continuar` | Issue → `{"branch", "nota"}`: a fila continua da branch empurrada antes. Tire a entrada quando a issue fechar. | `{}` |
| `humano` | Quem decide o que a Torre não decide: o nome em *Para o <humano>* e nos kickoffs. | `"humano"` (Excurfly: `Matheus`) |

### `textos_do_projeto`: os textos do projeto nos kickoffs

Cada valor entra no kickoff como está (com crases e links). Sem a chave, o padrão; padrão vazio tira a linha.

| Chave | Onde entra | Excurfly | Padrão |
|---|---|---|---|
| `ficam_com_o_humano` | *Delegações*: o que a execução nunca faz. | pagar, credencial, enviar algo a alguém, painel do Asaas e contas externas (Meta), aparelho físico, conta real, informação que só ele tem | pagar, credencial, enviar algo a alguém, contas externas, aparelho físico, conta real, informação que só ele tem |
| `dependencias_do_humano` | Avaliação de mapa: os tickets que só andam com o humano. | dinheiro, credenciais, Asaas, Meta, advogado | dinheiro, credenciais, contas externas |
| `delegacao_de_risco` | Quem aprova o risco novo (`RK<n>`). | a coordenação, por delegação (exceção Q11) | a regra 15: a execução propõe e põe a aprovação em `precisa_do_humano` |
| `direcao_visual` | *Delegações*: as skills e a fonte da verdade visual. | `/ui-ux-pro-max`, `/bencium-impact-designer`, `/emil-design-eng`, `design-karavana/`, ADR-0026 | sai |
| `etapa_antes_do_codigo` | Fila: o passo de cada issue antes do código. | o pré-implementador | sai |
| `arquivos_compartilhados_no_par`, `quem_junta_os_compartilhados` | Fila e planejador: o que as duas filas podem tocar, e quem junta. | mensagens (três idiomas e ARB) e contrato gerado; a que entra por último junta | nenhum arquivo em comum, sem exceção |
| `exemplos_de_comando_pesado`, `worktree_nasce_sem`, `nunca_no_preparo` | *Comandos pesados*. | `next dev`, `pnpm install`; `node_modules`, `backend/.env`, o gerado do passenger-app | genéricos (build, dependências, `.env`, código gerado) |
| `prototipo_fonte_visual`, `evidencia_visual` | Protótipo: a pasta que é a fonte da verdade e onde vão os prints. | `design-karavana/`; a branch `evidencias` | sai; os prints anexados ao comentário do ticket |
| `ci_local_rodada_recortada` | Ajustes: a rodada só com os jobs que caíram. | a `--jobs` do `ci-local.sh` | sai |
| `doc_ciclo_do_lote`, `doc_regra_do_lote` | Onde o projeto escreve o ciclo do lote e a regra do par. | `docs/agents/orquestracao.md`, *O ciclo do lote*; `AGENTS.md`, *CI por lote* | o [CICLO.md](CICLO.md) desta skill |
| `doc_torre_decide` | Onde o projeto escreve o que a Torre decide sem o humano. | `AGENTS.md`, *A Torre decide* | sai |
| `doc_comandos_pesados`, `doc_prototipos` | Os docs do projeto sobre comando pesado e protótipos. | `docs/agents/comandos-pesados.md`; `docs/agents/prototipos.md` | a skill `/orquestrar-issues`; sai |

## Arquivos desta pasta

| Arquivo | O que é |
|---|---|
| `torre.py` | A Torre. `--ensaio` imprime o que abriria agora sem abrir nada nem gravar estado (`--sem-fetch` pula o `git fetch`); `--uma-lateral` abre só a próxima lateral e acompanha até ela terminar. |
| `renderizar_kickoffs.py` | Renderiza e confere os kickoffs com a configuração de agora (`--saida <pasta>` grava cada um). |
| `VOLTA.md` | O que a Torre de controle faz a cada 10 minutos. |
| `CICLO.md` | O ciclo do lote, o estado pela fonte, os limites, as contas, as worktrees e o que a Torre nunca faz. |
| `configuracao.exemplo.json`, `settings-das-execucoes.exemplo.json` | Os moldes da configuração e do `--settings`, com os valores do excurfly. |
| `testes/` | Os testes (`python3 .claude/skills/torre/testes/test_torre.py`) e o retrato dos comandos do excurfly de antes da skill. |
