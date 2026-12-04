# Implementador em Sonnet no ciclo 1; Opus na correção

Emenda a ADR 0026, que deixou o `implementador` no Opus em todos os ciclos. No piloto conjunto do
Excurfly (stacklabs3/excurfly, lotes 18 a 20, dezembro de 2026), a 1ª implementação rodou em Sonnet e
as correções em Opus. Isso funcionou porque, antes do código, o pré-implementador confere a entrada e o
contrato da issue, e depois dele vêm o revisor, o conferente e um ciclo a mais. Essas etapas pegam o
que um modelo menor deixa passar no 1º ciclo, e o limite semanal do plano deixa de ser o gargalo.

O humano decidiu (2026-12-04) levar ao método o que o Excurfly roda: `sonnet` no ciclo 1 e `opus` em
todo ciclo de correção.

**Consequências:** o arquivo do papel `implementador` continua com `model: opus`, que vale como padrão.
O orquestrador passa `model: sonnet` na chamada do ciclo 1, pela tabela de esforço do
`/orquestrar-issues`. O risco é a 1ª implementação voltar mais vezes; quem mede é a tabela da rodada
(ciclos por issue). Voltar ao Opus é trocar uma linha da tabela.
