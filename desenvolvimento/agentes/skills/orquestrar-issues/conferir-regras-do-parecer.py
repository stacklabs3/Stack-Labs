#!/usr/bin/env python3
"""Imprime as regras `revisor` com a prova que cada uma aceita, ou confere a completude de um parecer do revisor.

uso: conferir-regras-do-parecer.py --lista [--regras <caminho>]
     conferir-regras-do-parecer.py <parecer.md> <branch da issue> [--regras <caminho>]

As regras são as de `"tipo": "revisor"` em `docs/regras-de-codigo.json` (outro arquivo: `--regras`). O tipo de
prova de cada uma vem do campo opcional `verificacao.evidencia` da regra; sem ele, `linha`. Os tipos e o formato
que cada um aceita estão em `EVIDENCIA`, abaixo.

`--lista` imprime uma linha por regra, `R<n>: <texto> | prova: <formato>`, para colar no brief do implementador e
no prompt do revisor. Com o parecer, imprime uma linha por regra sem veredito, com evidência que não existe na
branch ou sem a prova do seu tipo. Tudo é aviso: vê presença, formato e referência, nunca se o julgamento está
certo. Linha `fim: N aviso(s)` no fim.

Sem o arquivo de regras, diz isso e sai 0: o projeto ainda não fechou o mapa de Regras de código, e não há regra
`revisor` a conferir. Saída 2, com a causa em stderr, quando o parecer, a branch ou o JSON não abrem.
"""
import argparse
import json
import os
import re
import subprocess
import sys

EVIDENCIA = {
    "linha": "`em <arquivo:linha>`",
    "linha_ou_ausencia": "`em <arquivo:linha>` ou `por ausência: sem chamada que falha`",
    "commit": "`pelo commit <sha da branch>`",
    "busca": "`pela busca <termos> → <achado ou nada>`",
    "ausencia": "`por ausência: <o que se olhou e não há>`",
    "arquivo": "`em <arquivo ou módulo>`, sem linha",
    "execucao": "`pelo teste <arquivo de teste>` ou `pela execução <comando> → <resultado>`",
}
TIPO_PADRAO = "linha"
VEREDITO = re.compile(r"(cumprida|quebrada|não alcança|não alcançam)", re.IGNORECASE)
SETA_COM_RESULTADO = r"[^→]*\w[^→]*(?:→|->)\W*\w"
SAIDA_DA_ENTRADA_QUE_NAO_ABRE = 2


def falhar(causa):
    print(f"conferir-regras-do-parecer: {causa}", file=sys.stderr)
    sys.exit(SAIDA_DA_ENTRADA_QUE_NAO_ABRE)


def regras_do_revisor(caminho_das_regras):
    if not os.path.exists(caminho_das_regras):
        print(f"sem {caminho_das_regras}: o projeto ainda não tem regras `revisor` a conferir "
              "(o arquivo nasce no mapa de Regras de código, docs/agents/validador.md)")
        print("fim: 0 aviso(s)")
        sys.exit(0)
    try:
        with open(caminho_das_regras, encoding="utf-8") as arquivo_das_regras:
            todas_as_regras = json.load(arquivo_das_regras)["regras"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as erro:
        falhar(f"não li as regras de {caminho_das_regras}: {erro}")
    return [regra for regra in todas_as_regras if regra.get("verificacao", {}).get("tipo") == "revisor"]


def tipo_da_regra(regra):
    tipo = regra.get("verificacao", {}).get("evidencia", TIPO_PADRAO)
    if tipo not in EVIDENCIA:
        print(f'{regra["id"]}: evidencia "{tipo}" fora de {", ".join(EVIDENCIA)}; vale `{TIPO_PADRAO}`')
        return TIPO_PADRAO
    return tipo


class Branch:
    """Lê a árvore e os arquivos da branch da issue pelo git, com a árvore lida uma vez só."""

    def __init__(self, nome_da_branch):
        self.nome = nome_da_branch
        self._arvore = None
        resultado = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{nome_da_branch}^{{commit}}"],
                                   capture_output=True, text=True)
        if resultado.returncode != 0:
            falhar(f"a branch {nome_da_branch} não existe neste repositório")

    def arquivos(self):
        if self._arvore is None:
            self._arvore = subprocess.run(["git", "ls-tree", "-r", "--name-only", self.nome],
                                          capture_output=True, text=True).stdout.splitlines()
        return self._arvore

    def linhas_do_arquivo(self, caminho):
        """O total de linhas; caminho parcial vale pelo maior arquivo que termina nele; None se não existe."""
        arquivo = subprocess.run(["git", "show", f"{self.nome}:{caminho}"], capture_output=True, text=True)
        if arquivo.returncode == 0:
            return len(arquivo.stdout.splitlines())
        achados = [completo for completo in self.arquivos() if completo.endswith("/" + caminho)]
        return max((self.linhas_do_arquivo(achado) for achado in achados), default=None)

    def existe(self, caminho):
        procurado = "/" + caminho.strip("./ ") + "/"
        return any(procurado in "/" + completo + "/" or ("/" + completo).endswith("/" + caminho)
                   for completo in self.arquivos())

    def tem_commit(self, sha):
        return subprocess.run(["git", "merge-base", "--is-ancestor", sha, self.nome],
                              capture_output=True).returncode == 0


def caminhos_citados(trecho):
    soltos = re.findall(r"[\w.@()\[\]-]*/[\w./@()\[\]-]*|[\w@()\[\]-][\w.@()\[\]-]*\.[A-Za-z]\w{0,5}\b", trecho)
    modulos = re.findall(r"`([\w@-]+)`", trecho)
    return [caminho.rstrip(".") for caminho in soltos + modulos]


def prova_sem_linha(branch, tipo, texto):
    julgado = re.search(r"\b(?:cumprida|quebrada)\b(.*)", texto, re.IGNORECASE)
    if not julgado:
        return False
    trecho = julgado.group(1)
    if tipo == "commit":
        return any(branch.tem_commit(sha) for sha in re.findall(r"\b[0-9a-f]{7,40}\b", trecho))
    if tipo == "busca":
        return bool(re.search(r"\bbusc(?:a|ad[oa]|ou)\b" + SETA_COM_RESULTADO, trecho, re.IGNORECASE))
    if tipo == "linha_ou_ausencia":
        return bool(re.search(r"\b(?:sem|nenhuma) chamadas? (?:nova )?(?:que|capaz de) (?:possa )?falh", trecho,
                              re.IGNORECASE))
    if tipo == "ausencia":
        return bool(re.search(r"^\W*(?:por ausência\W+\w+|(?:sem|nada|nenhuma?)\W+\w+)|\w\W+(?:inalterad|intocad)[oa]s?\b",
                              trecho, re.IGNORECASE))
    if tipo == "arquivo":
        return any(branch.existe(caminho) for caminho in caminhos_citados(trecho))
    if tipo == "execucao":
        if re.search(r"\bexecu(?:ção|tad[oa]|tou)\b" + SETA_COM_RESULTADO, trecho, re.IGNORECASE):
            return True
        return any(re.search(r"test|spec", caminho, re.IGNORECASE) and "." in caminho and branch.existe(caminho)
                   for caminho in caminhos_citados(trecho))
    return False


def linha_da_regra(parecer, identificador):
    """A linha que dá o veredito da regra: aceita regras agrupadas (`R2, R3 e R5: ...`) e a observação antes."""
    candidatas = [linha.group(2)
                  for linha in re.finditer(r"^\W*(R\d+\b(?:\s*(?:,|\be\b)\s*R\d+\b)*)\W*(.+)$", parecer,
                                           re.MULTILINE | re.IGNORECASE)
                  if identificador in re.findall(r"R\d+", linha.group(1))]
    return next((texto for texto in candidatas if VEREDITO.search(texto)), candidatas[0] if candidatas else None)


def avisos_do_parecer(parecer, branch, regras):
    avisos = []
    for regra in regras:
        identificador = regra["id"]
        linha = linha_da_regra(parecer, identificador)
        if linha is None:
            avisos.append(f"{identificador} sem linha")
            continue
        linha = re.sub(r"(?:/[^\s`:]*)?/\.claude/worktrees/[^/\s`]+/", "", linha)
        tipo = tipo_da_regra(regra)
        prova_com_linha = re.search(r"(?:cumprida|quebrada) em\b.*?([\w./@()\[\]-]+):(\d+)", linha, re.IGNORECASE)
        if prova_com_linha:
            total_de_linhas = branch.linhas_do_arquivo(prova_com_linha.group(1))
            if total_de_linhas is None or int(prova_com_linha.group(2)) > total_de_linhas:
                avisos.append(f"{identificador} evidência que não existe na branch: {prova_com_linha.group(0)}")
        elif not re.search(r"não alcança(?:m)? o diff\W+\w+", linha, re.IGNORECASE) \
                and not prova_sem_linha(branch, tipo, linha):
            avisos.append(f"{identificador} sem evidência ({tipo}) nem motivo: {linha[:80]}")
    return avisos


def ler_argumentos():
    leitor = argparse.ArgumentParser(prog="conferir-regras-do-parecer.py", description=__doc__.split("\n\n", 1)[0])
    leitor.add_argument("--lista", action="store_true", help="imprime as regras revisor com a prova de cada uma")
    leitor.add_argument("parecer", nargs="?", help="o parecer do revisor salvo num arquivo, sem editar")
    leitor.add_argument("branch", nargs="?", help="a branch da issue")
    leitor.add_argument("--regras", default="docs/regras-de-codigo.json",
                        help="o arquivo de regras (padrão: docs/regras-de-codigo.json)")
    argumentos = leitor.parse_args()
    if not argumentos.lista and not (argumentos.parecer and argumentos.branch):
        leitor.error("dê --lista, ou o parecer e a branch da issue")
    return argumentos


def main():
    argumentos = ler_argumentos()
    regras = regras_do_revisor(argumentos.regras)
    if argumentos.lista:
        for regra in regras:
            print(f'{regra["id"]}: {regra.get("texto", "")} | prova: {EVIDENCIA[tipo_da_regra(regra)]}')
        return
    try:
        with open(argumentos.parecer, encoding="utf-8") as arquivo_do_parecer:
            parecer = arquivo_do_parecer.read().replace(" · ", "\n")
    except (OSError, UnicodeDecodeError) as erro:
        falhar(f"não abri o parecer {argumentos.parecer}: {erro}")
    avisos = avisos_do_parecer(parecer, Branch(argumentos.branch), regras)
    for aviso in avisos:
        print(aviso)
    print(f"fim: {len(avisos)} aviso(s)")


if __name__ == "__main__":
    main()
