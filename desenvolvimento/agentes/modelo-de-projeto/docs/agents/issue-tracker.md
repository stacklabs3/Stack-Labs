# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. Use a heredoc for multi-line bodies. **Search first:** before every `gh issue create`, run `gh issue list --state all --search "<main term of the title> created:>=<today>"` and the same search without the date; when the same issue, or nearly the same, exists, use it and say so instead of creating another. Sessions running in parallel created the same issue twice (stacklabs3/excurfly#2471). Sibling slices of one `/to-tickets` run are not duplicates.
- **Read an issue**: `gh issue view <number> --comments`, filtering comments by `jq` and also fetching labels.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

Infer the repo from `git remote -v` — `gh` does this automatically when run inside a clone.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues, using the `gh pr` equivalents:

- **Read a PR**: `gh pr view <number> --comments` and `gh pr diff <number>` for the diff.
- **List external PRs for triage**: `gh pr list --state open --json number,title,body,labels,author,authorAssociation,comments` then keep only `authorAssociation` of `CONTRIBUTOR`, `FIRST_TIME_CONTRIBUTOR`, or `NONE` (drop `OWNER`/`MEMBER`/`COLLABORATOR`).
- **Comment / label / close**: `gh pr comment`, `gh pr edit --add-label`/`--remove-label`, `gh pr close`.

GitHub shares one number space across issues and PRs, so a bare `#42` may be either — resolve with `gh pr view 42` and fall back to `gh issue view 42`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <number> --comments`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body. `gh issue create --label wayfinder:map`.
- **Child ticket**: an issue linked to the map as a GitHub sub-issue (`gh api` on the sub-issues endpoint). Where sub-issues aren't enabled, add the child to a task list in the map body and put `Part of #<map>` at the top of the child body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: GitHub's **native issue dependencies** — the canonical, UI-visible representation. Add an edge with `gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`, where `<blocker-db-id>` is the blocker's numeric **database id** (`gh api repos/<owner>/<repo>/issues/<n> --jq .id`, _not_ the `#number` or `node_id`). GitHub reports `issue_dependencies_summary.blocked_by` (open blockers only — the live gate). Where dependencies aren't available, fall back to a `Blocked by: #<n>, #<n>` line at the top of the child body. A ticket is unblocked when every blocker is closed.
- **Frontier query**: list the map's open children (`gh issue list --state open`, scoped to the map's sub-issues / task list), drop any with an open blocker (`issue_dependencies_summary.blocked_by > 0`, or an open issue in the `Blocked by` line), an assignee, or the *issue adiada* label ([triage-labels.md](triage-labels.md)); first in map order wins.
- **Claim**: `gh issue edit <n> --add-assignee @me` — the session's first write, run alone in its own command: the watchdog reads the assignee before the command runs and denies a command that chains the claim with `&&` or `;` to the close.
- **Resolve**: `gh issue comment <n> --body "<answer>"`, then `gh issue close <n>`, then append a context pointer (gist + link) to the map's Decisions-so-far.

## Convenções da StackLabs (vigiadas pelos watchdogs)

- **Repositório:** o do `origin` deste clone.
- **Mapas iniciais:** além de `wayfinder:map`, cada um leva a sua `mapa-inicial:<tipo>`
  ([mapas-iniciais.md](mapas-iniciais.md)).
- **Resolução com fontes:** regra 2 do `AGENTS.md` ([pesquisa-antes-de-recomendar.md](pesquisa-antes-de-recomendar.md)).
- **Spec:** troque `ready-for-agent` por `spec` logo depois do `/to-spec`; as fatias, sub-issues
  dele, recebem `ready-for-agent` ([caminho-ate-ready-for-agent.md](caminho-ate-ready-for-agent.md)).
- **Fora de escopo:** `gh issue close <n> --reason "not planned"`. Não conta no limite de um ticket por sessão.
- **Ativar, branches e PR:** regras 3 e 17 do `AGENTS.md`.
- **Push:** pelo nome do remoto, `git push -u origin <branch>`. O push pela URL não atualiza
  `refs/remotes/origin/*`, e o `git status` passa a dizer "ahead N" de um commit que já subiu. Sem
  chave SSH, ponha o `origin` em `https://` e rode `gh auth setup-git` uma vez.

## Labels do método

O `/setup-stacklabs` cria estas labels. Para recriar à mão:

```bash
for label in wayfinder:map wayfinder:research wayfinder:prototype wayfinder:grilling wayfinder:task \
  mapa-inicial:prototipo mapa-inicial:arquitetura mapa-inicial:fases mapa-inicial:regras-de-codigo \
  mapa-inicial:infra \
  needs-triage needs-info ready-for-agent ready-for-human wontfix spec altera-watchdogs; do
  gh label create "$label" --force
done
```

A label de issue adiada não entra no setup: crie-a quando o projeto precisar, com o nome da tabela
de [triage-labels.md](triage-labels.md) (`gh label create adiada`).
