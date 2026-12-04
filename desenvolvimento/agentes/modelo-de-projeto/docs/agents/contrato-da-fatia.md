# Contrato da fatia

O comentário `## Contrato da fatia` que você publica na issue **antes da primeira linha de código**
(regra 24 da constituição, ADR 0023 do método). Ele traduz os documentos do projeto para este diff:
cada linha diz o que o código vai cumprir e de qual documento isso veio. O `guarda-edicao` libera o
código só depois que ele está na issue; o revisor e o conferente leem o diff com ele na mão.

O contrato é **compromisso**, não fonte: a verdade continua na issue, no spec, em
`docs/regras-de-codigo.md`, no `GLOSSARY.md`, em `docs/adr/` e em `docs/riscos.md`. Quando o
contrato e um documento divergem, o documento vence e o contrato se corrige por escrito.

## Escrever o contrato

1. **Ache o terreno.** Rode a consulta de contexto (regra 23) com cada termo da issue e cada símbolo
   que vai mudar, e abra os trechos citados. Para cada arquivo que vai nascer ou mudar, escolha o
   **vizinho**: o arquivo existente que faz o mesmo tipo de coisa e que o seu vai imitar em forma,
   nomes, tratamento de erro e testes (P8: consistência vence preferência). Leia o vizinho inteiro.
   Pronto quando todo arquivo de *Toca* tem vizinho, ou a palavra `primeiro` com o porquê.
   Liste também o que **já existe** e o diff vai usar (função, componente, regra, estado), com os
   estados e os caminhos que ele afeta e o arquivo de cada um; procure pelo nome e pelo conceito
   (consulta de contexto, `grep`) antes de escrever algo novo. Nada achado: `primeiro`, com a busca
   feita. É a linha *Reaproveita*.
2. **Recolha o que alcança o diff**, documento a documento, só o que alcança:
   - `docs/regras-de-codigo.md`: só a regra que **pede decisão neste diff**, com **como** o diff a
     cumpre em meia linha. A que o lint ou o validador já pega, ou que se cumpre sem escolha, fica
     fora, e a falta dela no contrato não é achado: o contrato curto se lê inteiro, o longo perde
     critério (numa issue do Excurfly, 11,5 mil caracteres viraram 89,4 mil de contrato, que ainda
     perdeu dois critérios).
   - `GLOSSARY.md`: cada conceito que o diff nomeia, com o nome que ele terá no código. Conceito sem
     termo é lacuna: `BLOQUEADO` com a pergunta ao humano, pelo `/domain-modeling`.
   - `docs/adr/`: cada ADR que fixa algo neste trecho, com o que ela fixa aqui.
   - `docs/riscos.md`: cada seam que a issue ou o spec combinam, o `RK<n>` que o teste nela cobre, o
     nome do teste que vai existir e o **dano**: a mudança no código que deixa esse teste vermelho
     (`aceitar cupom vencido`). Teste cujo dano você não consegue escrever não exercita o risco que
     cita. Fatia sem risco a cobrir escreve `sem teste, pela issue`.
   - Cada **regra de validação** que o diff cria ou muda (formato, limite, campo obrigatório): a
     tabela de **aceitos e recusados**, com os casos de borda, cada linha com o teste que a prova.
   - A issue e o spec: **cada** critério de aceite, pelo número em que aparece no corpo da issue
     (`C3 → <teste>`), sem transcrever o texto, com o teste ou a conferência que o prova. O corpo da
     issue é o critério vigente (regra **Uma fonte só para o critério** do `AGENTS.md`).
   Pronto quando toda regra que pede decisão tem linha, todo critério tem prova, todo teste tem
   `RK<n>` e dano, toda regra de validação tem a tabela, todo conceito tem termo e toda ADR do
   trecho está citada.
3. **Publique** na issue, no modelo abaixo, com `gh issue comment <n> --body-file <arquivo>` (o
   arquivo em `.scratch/`). Pronto quando o comentário está na issue: é ele que o `guarda-edicao`
   procura antes de liberar o código.

## Modelo

```markdown
## Contrato da fatia

**Toca:** ~~`src/cupom/aplicar.ts`~~ (vizinho: ~~`src/pedido/fechar.ts`~~) · ~~`src/cupom/aplicar.test.ts`~~ (vizinho: ~~`src/pedido/fechar.test.ts`~~)
**Reaproveita:** ~~`src/pedido/total.ts`~~ `calcularTotal` (estados `aberto` e `fechado`) · ~~`src/cupom/codigo.ts`~~ `normalizarCodigo`
**Seams e riscos:** `aplicarCupom(pedido, cupom)` → RK2 em `recusa cupom vencido` (dano: aceitar cupom vencido) · RK7 em `aplica uma vez por pedido` (dano: somar o desconto duas vezes)
**Validação:** código do cupom → aceita `NATAL10`, `natal10` (vira maiúsculo) · recusa `""`, `NATAL 10`, 21 caracteres → `valida o código do cupom`
**Regras de código:** R3 erro esperado vira `ResultadoDeCupom`, não exceção · R6 o relógio entra por parâmetro, `src/cupom/` não importa `src/infra/`
**Linguagem:** Cupom → `Cupom` · Comanda → `Comanda` (nunca `Ticket`)
**ADRs:** ADR 0003 (cupom vence à meia-noite do fuso da loja): a data vem de `RelogioDaLoja`
**Critérios de aceite:** C1 → `recusa cupom vencido` · C2 → `aplica o desconto no total` · C3 → conferência no print da tela do carrinho
**Fora do contrato:** cupom cumulativo (a issue não pede)
```

Uma linha por item, com o ID do documento de onde veio. O contrato cabe na tela: o que não alcança
este diff fica fora dele. Os caminhos do modelo vêm riscados porque são inventados: o `docs-check`
de um projeto não os toma por arquivos dele.

## Implementar contra o contrato

Cada edição começa pela linha do contrato que ela cumpre e pelo vizinho que ela imita. O
`vigia-codigo` e o `vigia-teste` devolvem na hora a regra quebrada, com o porquê de
`docs/regras-de-codigo.md`: a correção vai para o arquivo, do jeito que a regra pede. Correção que
sai de uma linha do contrato (outra seam, outro nome, outro teste) muda o contrato por escrito antes
de seguir, num **adendo**: um comentário novo que diz o ciclo em que entrou e a linha que muda. O
contrato publicado não se reescreve, para o parecer e a revisão lerem o que valia em cada ciclo; os
adendos de um ciclo vão num comentário só. Na orquestração, todo adendo volta ao pré-implementador
antes do código (`/orquestrar-issues`, *O pré-implementador*).

Antes de dizer "pronto", percorra o contrato linha a linha e aponte onde cada uma está no diff.
Pronto quando toda linha tem o seu trecho, e nenhum trecho do diff está fora de uma linha ou de
*Fora do contrato*.

## Na revisão e no ciclo de correção

- Todos os papéis leem o contrato **e todos os adendos**.
- O **pré-implementador** confere o contrato antes do código: cada critério e cada caminho com a
  linha que o cumpre, *Fora do contrato* com a issue que o cobre, *Reaproveita* com o código que ela
  cita e a busca de duplicata (`/orquestrar-issues`, *O pré-implementador*).
- O **revisor** lê o diff com o contrato e com os documentos: cada linha do contrato cumprida no
  diff, e cada regra de `docs/regras-de-codigo.md` que pede decisão neste diff e **falta no
  contrato** é achado, porque mostra o documento que não foi lido. Em cada teste, aplica o dano do contrato de
  cabeça: se o teste continuaria verde, ele não cobre o risco que cita.
- O **conferente** confere a coluna *Critérios de aceite* contra a issue e contra o diff: critério da
  issue fora do contrato é achado (a); trecho fora de *Fora do contrato* é achado (b).
- O **diagnosticador** escreve cada passo do plano com a linha do contrato que ele preserva. Achado
  que exige sair do contrato vira um passo `contrato:` que diz a linha nova; assim a correção muda o
  compromisso por escrito em vez de deixar o código à deriva do documento.
- O **implementador** de um ciclo de correção relê o contrato antes do primeiro edit e cumpre o
  plano item a item. A correção **cumpre o contrato**: resolve o achado dentro das linhas que ele
  fixa, e muda uma linha só pelo passo `contrato:` do plano.
