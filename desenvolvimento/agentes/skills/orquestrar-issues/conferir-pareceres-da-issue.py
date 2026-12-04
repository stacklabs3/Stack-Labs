#!/usr/bin/env python3
"""Confere que a issue tem os pareceres publicados de cada ciclo antes de a PR dela entrar.

uso: conferir-pareceres-da-issue.py --pr <número da PR> [--repo <dono/nome>]
     conferir-pareceres-da-issue.py <número da issue> [--repo <dono/nome>]
     conferir-pareceres-da-issue.py <número da issue> <comentarios.json> [<título da issue>]

Com `--pr`, confere cada issue de um `Closes #n` (ou `Fixes`, `Resolves`) do corpo da PR. Com o número da issue
só, lê os comentários e o título pelo `gh`. Com o arquivo, não usa a rede: o JSON é o que
`gh api --paginate --slurp repos/<repo>/issues/<n>/comments` devolve (lista de páginas) ou a lista plana.

Só conta o comentário que ABRE (primeira linha) com `## Parecer do revisor (ciclo N)` ou
`## Parecer do conferente (ciclo N)`, N inteiro >= 1. O ciclo 1 é a primeira passada; cada ciclo de correção
soma um. Ciclos exigidos: de 1 até o maior N achado. O revisor é exigido em todos; o conferente também, salvo o
último ciclo N >= 3 sem conferente, aceito quando o conferente do ciclo N-1 disse `PARECER: APROVADO` (o ciclo a
mais, que só relê a lista do revisor). Sem nenhum parecer de ciclo, passa só a fila de ajustes: título com
"fila de ajustes" ou issue sem `## Contrato da fatia`.

Saída 0 sem falta; 1 com uma linha `#<n>: falta o parecer do <papel> do ciclo <N>` por falta; 2, com a causa em
stderr e stdout vazio, quando a entrada não abre: nunca "tudo certo" em silêncio.
"""
import argparse
import json
import re
import subprocess
import sys

PAPEIS = ('revisor', 'conferente')
ABERTURA_DO_PARECER = re.compile(r'^## Parecer do (revisor|conferente) \(ciclo ([0-9]+)\)\s*$')
ABERTURA_DO_CONTRATO = '## Contrato da fatia'
TITULO_DA_FILA_DE_AJUSTES = 'fila de ajustes'
VEREDITO_DE_APROVACAO = 'PARECER: APROVADO'
PRIMEIRO_CICLO_DO_CICLO_A_MAIS = 3
ISSUES_FECHADAS_PELA_PR = re.compile(r'\b(?:closes|fixes|resolves)\s+#([0-9]+)', re.IGNORECASE)
SAIDA_COM_FALTA = 1
SAIDA_DA_ENTRADA_QUE_NAO_ABRE = 2


def falhar(causa):
    print(f'conferir-pareceres-da-issue: {causa}', file=sys.stderr)
    sys.exit(SAIDA_DA_ENTRADA_QUE_NAO_ABRE)


def ler_numero(texto_do_numero, especie):
    if not re.fullmatch(r'[0-9]+', texto_do_numero or ''):
        falhar(f'o número da {especie} "{texto_do_numero}" não é um inteiro')
    return int(texto_do_numero)


def rodar_gh(argumentos, o_que_se_le):
    try:
        resultado = subprocess.run(['gh', *argumentos], capture_output=True, text=True)
    except OSError as erro:
        falhar(f'não consegui rodar o gh para ler {o_que_se_le}: {erro}')
    if resultado.returncode != 0:
        falhar(f'o gh não leu {o_que_se_le} (gh {" ".join(argumentos)}): {resultado.stderr.strip() or "sem saída"}')
    return resultado.stdout


def caminho_do_repo(repo):
    return f'repos/{repo}' if repo else 'repos/{owner}/{repo}'


def com_repo(argumentos, repo):
    return [*argumentos, '--repo', repo] if repo else argumentos


def comentarios_da_lista(paginas_ou_comentarios, origem):
    if not isinstance(paginas_ou_comentarios, list):
        falhar(f'os comentários de {origem} não são uma lista')
    comentarios_da_issue = []
    for pagina_ou_comentario in paginas_ou_comentarios:
        comentarios_da_pagina = pagina_ou_comentario if isinstance(pagina_ou_comentario, list) else [pagina_ou_comentario]
        for comentario in comentarios_da_pagina:
            if not isinstance(comentario, dict):
                falhar(f'um comentário de {origem} não é um objeto')
            comentarios_da_issue.append(comentario.get('body') or '')
    return comentarios_da_issue


def ler_comentarios_do_arquivo(caminho_dos_comentarios):
    try:
        with open(caminho_dos_comentarios, encoding='utf-8') as arquivo_dos_comentarios:
            return comentarios_da_lista(json.load(arquivo_dos_comentarios), caminho_dos_comentarios)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        falhar(f'não abri os comentários {caminho_dos_comentarios}: {erro}')


def ler_comentarios_pelo_gh(numero_da_issue, repo):
    saida = rodar_gh(['api', '--paginate', '--slurp', f'{caminho_do_repo(repo)}/issues/{numero_da_issue}/comments'],
                     f'os comentários da issue #{numero_da_issue}')
    try:
        return comentarios_da_lista(json.loads(saida), f'#{numero_da_issue}')
    except json.JSONDecodeError as erro:
        falhar(f'os comentários da issue #{numero_da_issue} não são JSON: {erro}')


def ler_titulo_pelo_gh(numero_da_issue, repo):
    return rodar_gh(com_repo(['issue', 'view', str(numero_da_issue), '--json', 'title', '--jq', '.title'], repo),
                    f'o título da issue #{numero_da_issue}').strip()


def issues_da_pr(numero_da_pr, repo):
    corpo_da_pr = rodar_gh(com_repo(['pr', 'view', str(numero_da_pr), '--json', 'body', '--jq', '.body'], repo),
                           f'o corpo da PR #{numero_da_pr}')
    return sorted({int(numero) for numero in ISSUES_FECHADAS_PELA_PR.findall(corpo_da_pr)})


def primeira_linha(corpo_do_comentario):
    return corpo_do_comentario.lstrip().split('\n', 1)[0].strip()


def pareceres_por_papel_e_ciclo(comentarios_da_issue):
    pareceres = {}
    for corpo_do_comentario in comentarios_da_issue:
        abertura = ABERTURA_DO_PARECER.match(primeira_linha(corpo_do_comentario))
        if abertura is None or int(abertura.group(2)) < 1:
            continue
        pareceres.setdefault((abertura.group(1), int(abertura.group(2))), []).append(corpo_do_comentario)
    return pareceres


def tem_contrato(comentarios_da_issue):
    return any(primeira_linha(corpo_do_comentario) == ABERTURA_DO_CONTRATO for corpo_do_comentario in comentarios_da_issue)


def conferente_dispensado(pareceres, ciclo, ultimo_ciclo):
    if ciclo != ultimo_ciclo or ciclo < PRIMEIRO_CICLO_DO_CICLO_A_MAIS:
        return False
    conferentes_do_ciclo_anterior = pareceres.get(('conferente', ciclo - 1), [])
    return bool(conferentes_do_ciclo_anterior) and VEREDITO_DE_APROVACAO in conferentes_do_ciclo_anterior[-1]


def papeis_faltantes(pareceres, ciclo, ultimo_ciclo):
    papeis_sem_parecer = [papel for papel in PAPEIS if (papel, ciclo) not in pareceres]
    if 'conferente' in papeis_sem_parecer and conferente_dispensado(pareceres, ciclo, ultimo_ciclo):
        papeis_sem_parecer.remove('conferente')
    return papeis_sem_parecer


def conferir(numero_da_issue, comentarios_da_issue, titulo_da_issue):
    pareceres = pareceres_por_papel_e_ciclo(comentarios_da_issue)
    if not pareceres:
        if tem_contrato(comentarios_da_issue) and TITULO_DA_FILA_DE_AJUSTES not in titulo_da_issue.lower():
            return [f'#{numero_da_issue}: falta o parecer do {papel} do ciclo 1' for papel in PAPEIS]
        print(f'#{numero_da_issue}: sem pareceres de ciclo: fila de ajustes')
        return []
    ultimo_ciclo = max(ciclo for _, ciclo in pareceres)
    faltas = []
    for ciclo in range(1, ultimo_ciclo + 1):
        for papel_faltante in papeis_faltantes(pareceres, ciclo, ultimo_ciclo):
            faltas.append(f'#{numero_da_issue}: falta o parecer do {papel_faltante} do ciclo {ciclo}')
    return faltas


def ler_argumentos():
    leitor = argparse.ArgumentParser(
        prog='conferir-pareceres-da-issue.py', description=__doc__.split('\n\n', 1)[0],
        epilog='Saída 0 sem falta; 1 com as faltas; 2 quando uma entrada não abre.')
    leitor.add_argument('issue', nargs='?', help='o número da issue (sem --pr)')
    leitor.add_argument('comentarios', nargs='?', help='o JSON dos comentários; sem ele, o gh os lê')
    leitor.add_argument('titulo', nargs='?', default=None, help='o título da issue (com o arquivo)')
    leitor.add_argument('--pr', help='confere cada issue de um Closes #n do corpo desta PR')
    leitor.add_argument('--repo', help='dono/nome do repositório (padrão: o do diretório atual)')
    argumentos = leitor.parse_args()
    if bool(argumentos.pr) == bool(argumentos.issue):
        leitor.error('dê o número da issue ou --pr <número>, um dos dois')
    return argumentos


def main():
    argumentos = ler_argumentos()
    if argumentos.pr:
        numeros_das_issues = issues_da_pr(ler_numero(argumentos.pr, 'PR'), argumentos.repo)
        if not numeros_das_issues:
            print(f'PR #{argumentos.pr}: sem Closes #n no corpo, nenhuma issue a conferir')
    else:
        numeros_das_issues = [ler_numero(argumentos.issue, 'issue')]
    faltas = []
    for numero_da_issue in numeros_das_issues:
        if argumentos.comentarios:
            comentarios_da_issue = ler_comentarios_do_arquivo(argumentos.comentarios)
            titulo_da_issue = argumentos.titulo or ''
        else:
            comentarios_da_issue = ler_comentarios_pelo_gh(numero_da_issue, argumentos.repo)
            titulo_da_issue = ler_titulo_pelo_gh(numero_da_issue, argumentos.repo)
        faltas.extend(conferir(numero_da_issue, comentarios_da_issue, titulo_da_issue))
    for falta in faltas:
        print(falta)
    sys.exit(SAIDA_COM_FALTA if faltas else 0)


if __name__ == '__main__':
    main()
