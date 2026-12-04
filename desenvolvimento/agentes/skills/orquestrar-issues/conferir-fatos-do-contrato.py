#!/usr/bin/env python3
"""Confere os fatos de um `## Contrato da fatia` contra um commit, antes do parecer do contrato.

uso: conferir-fatos-do-contrato.py <contrato.md> <commit ou branch> [<raiz do repo>]
                                   [--riscos <caminho>] [--ferramenta <nome> ...]

Só avisa, nunca aprova nem devolve: o pré-implementador decide a pertinência no parecer do contrato. Avisa:
  - o caminho entre crases que não existe no commit, salvo o que a linha declara novo ("novo", "cria", "nasce");
  - `arquivo:N` ou `arquivo:N-M` além do fim do arquivo;
  - o `RK<n>` que não está no registro de riscos do commit (padrão `docs/riscos.md`), salvo o declarado novo;
  - a ferramenta citada que `command -v` não acha (uma lista de ferramentas comuns, mais as de `--ferramenta`).
Só confere caminho que começa por uma entrada da raiz do commit (pasta ou arquivo), para não tomar nome de
variável por caminho. Arquivo de teste ausente vira `nota`, que não conta no fim.

Saída 0 com os avisos que houver (`fim: N aviso(s)`); saída 2, com a causa em stderr, quando o contrato, o
commit ou o registro de riscos não abrem: nunca "0 aviso" em silêncio.
"""
import argparse
import re
import shutil
import subprocess
import sys

PALAVRAS_DE_NOVO = re.compile(r'\b(nov[oa]s?|cria(r|d[oa]s?)?|nasce)\b', re.IGNORECASE)
FERRAMENTAS_COMUNS = ('shellcheck', 'knip', 'ast-grep', 'sg', 'jq', 'yq', 'dart', 'flutter', 'docker', 'ruby',
                      'python3', 'node', 'pnpm', 'npm', 'yarn', 'bun', 'gh', 'rg', 'cargo', 'go', 'java', 'mvn',
                      'gradle', 'psql', 'act')
CARACTERES_DE_PADRAO = '*?{}<>$'
PASTAS_GERADAS = ('/node_modules', '/.dart_tool')
PADRAO_DE_TESTE = re.compile(r'(/__tests__/|\.test\.|\.spec\.|_test\.(dart|go|py)$|Test\.java$)')
SAIDA_DA_ENTRADA_QUE_NAO_ABRE = 2


def falhar(causa):
    print(f'conferir-fatos-do-contrato: {causa}', file=sys.stderr)
    sys.exit(SAIDA_DA_ENTRADA_QUE_NAO_ABRE)


def rodar_git(raiz_do_repo, argumentos, modo_texto=False):
    try:
        return subprocess.run(['git', '-C', raiz_do_repo, *argumentos], capture_output=True, text=modo_texto)
    except OSError as erro:
        falhar(f'não consegui rodar git em {raiz_do_repo} ({" ".join(argumentos)}): {erro}')


def ler_contrato(caminho_do_contrato):
    try:
        with open(caminho_do_contrato, encoding='utf-8') as arquivo_do_contrato:
            return arquivo_do_contrato.read()
    except (OSError, UnicodeDecodeError) as erro:
        falhar(f'não abri o contrato {caminho_do_contrato}: {erro}')


def confirmar_commit(raiz_do_repo, commit_da_base):
    resultado = rodar_git(raiz_do_repo, ['rev-parse', '--verify', '--quiet', f'{commit_da_base}^{{commit}}'],
                          modo_texto=True)
    if resultado.returncode != 0:
        falhar(f'o commit ou branch {commit_da_base} não existe em {raiz_do_repo}: '
               f'{resultado.stderr.strip() or "git rev-parse sem saída"}')


def entradas_da_raiz(raiz_do_repo, commit_da_base):
    """Pastas (com `/` no fim) e arquivos da raiz do commit: só caminho que começa por uma delas se confere."""
    resultado = rodar_git(raiz_do_repo, ['ls-tree', commit_da_base], modo_texto=True)
    if resultado.returncode != 0:
        falhar(f'git ls-tree {commit_da_base} falhou em {raiz_do_repo}: {resultado.stderr.strip() or "sem saída"}')
    entradas = []
    for linha_da_arvore in resultado.stdout.splitlines():
        cabecalho, _, nome = linha_da_arvore.partition('\t')
        entradas.append(f'{nome}/' if ' tree ' in f' {cabecalho} ' else nome)
    return entradas


def comeca_na_raiz(caminho, raizes_do_commit):
    return any(caminho == raiz or caminho.startswith(raiz) for raiz in raizes_do_commit if raiz.endswith('/')) \
        or caminho in raizes_do_commit or f'{caminho}/' in raizes_do_commit


def existe_no_commit(raiz_do_repo, commit_da_base, caminho):
    """Saída vazia do `ls-tree` é "não existe"; o git que falha sai 2 com a causa, nunca vira aviso de caminho."""
    caminho_sem_barra = caminho.rstrip('/')
    resultado = rodar_git(raiz_do_repo, ['ls-tree', '--name-only', commit_da_base, '--', caminho_sem_barra],
                          modo_texto=True)
    if resultado.returncode != 0:
        falhar(f'git ls-tree {commit_da_base} -- {caminho_sem_barra} falhou em {raiz_do_repo}: '
               f'{resultado.stderr.strip() or "sem saída"}')
    return resultado.stdout.strip() != ''


def linhas_no_commit(raiz_do_repo, commit_da_base, caminho):
    resultado = rodar_git(raiz_do_repo, ['show', f'{commit_da_base}:{caminho}'])
    if resultado.returncode != 0:
        falhar(f'git show {commit_da_base}:{caminho} falhou em {raiz_do_repo}: '
               f'{resultado.stderr.decode("utf-8", "replace").strip() or "sem saída"}')
    return len(resultado.stdout.splitlines())


def riscos_do_commit(raiz_do_repo, commit_da_base, caminho_dos_riscos):
    resultado = rodar_git(raiz_do_repo, ['show', f'{commit_da_base}:{caminho_dos_riscos}'], modo_texto=True)
    if resultado.returncode != 0:
        falhar(f'{caminho_dos_riscos} não abre em {commit_da_base}: {resultado.stderr.strip() or "git show sem saída"}'
               ' (outro registro de riscos: --riscos <caminho>)')
    return set(re.findall(r'\|\s*(RK\d+)\s*\|', resultado.stdout))


def trecho_que_nao_se_confere(trecho, linha_de_tabela):
    return (linha_de_tabela or '...' in trecho or '…' in trecho
            or any(pasta_gerada in trecho for pasta_gerada in PASTAS_GERADAS)
            or any(caractere in trecho for caractere in CARACTERES_DE_PADRAO))


def conferir_linha(contexto, numero_da_linha, linha_do_contrato):
    """Devolve os avisos e as notas da linha, sem imprimir nada."""
    avisos_da_linha = []
    notas_da_linha = []
    linha_sem_trechos_entre_crases = re.sub(r'`[^`\n]+`', '', linha_do_contrato)
    declara_novo = bool(PALAVRAS_DE_NOVO.search(linha_sem_trechos_entre_crases))
    linha_de_tabela = linha_do_contrato.lstrip().startswith('|')
    for trecho_entre_crases in re.findall(r'`([^`\n]+)`', linha_do_contrato):
        trecho = trecho_entre_crases.strip()
        primeira_palavra = trecho.split()[0] if trecho.split() else ''
        if primeira_palavra in contexto['ferramentas']:
            if shutil.which(primeira_palavra) is None:
                avisos_da_linha.append(('ferramenta', f'`{primeira_palavra}` não está instalada (command -v)'))
            continue
        if ' ' in trecho or trecho_que_nao_se_confere(trecho, linha_de_tabela):
            continue
        referencia = re.match(r'^(?P<caminho>[^:]+?)(?::(?P<inicio>\d+)(?:-(?P<fim>\d+))?)?$', trecho)
        if not referencia or not comeca_na_raiz(referencia.group('caminho'), contexto['raizes']):
            continue
        caminho = referencia.group('caminho')
        if not existe_no_commit(contexto['repo'], contexto['commit'], caminho):
            if PADRAO_DE_TESTE.search(caminho) and not declara_novo:
                notas_da_linha.append(('teste novo?', f'`{caminho}` não existe ainda'))
            elif not declara_novo:
                avisos_da_linha.append(('caminho', f'`{caminho}` não existe em {contexto["commit"][:9]}'))
            continue
        ultima_linha_citada = referencia.group('fim') or referencia.group('inicio')
        if ultima_linha_citada:
            total_de_linhas = linhas_no_commit(contexto['repo'], contexto['commit'], caminho)
            if int(ultima_linha_citada) > total_de_linhas:
                avisos_da_linha.append(('linha', f'`{trecho}` passa do fim ({total_de_linhas} linhas)'))
    for risco_citado in sorted(set(re.findall(r'\bRK\d+\b', linha_do_contrato))):
        if risco_citado not in contexto['riscos'] and not declara_novo:
            avisos_da_linha.append(('risco', f'{risco_citado} não está em {contexto["caminho_dos_riscos"]}'))
    return avisos_da_linha, notas_da_linha


def conferir_contrato(contexto, texto_do_contrato):
    """Devolve as linhas da saída na ordem do contrato (`nota` e `AVISO`) e quantos avisos há."""
    linhas_da_saida = []
    total_de_avisos = 0
    for numero_da_linha, linha_do_contrato in enumerate(texto_do_contrato.splitlines(), start=1):
        avisos_da_linha, notas_da_linha = conferir_linha(contexto, numero_da_linha, linha_do_contrato)
        linhas_da_saida.extend(f'nota contrato:{numero_da_linha} [{especie}] {mensagem}'
                               for especie, mensagem in notas_da_linha)
        linhas_da_saida.extend(f'AVISO contrato:{numero_da_linha} [{especie}] {mensagem}'
                               for especie, mensagem in avisos_da_linha)
        total_de_avisos += len(avisos_da_linha)
    return linhas_da_saida, total_de_avisos


def ler_argumentos():
    leitor = argparse.ArgumentParser(
        prog='conferir-fatos-do-contrato.py', description=__doc__.split('\n\n', 1)[0],
        epilog='Saída 0 com os avisos (`fim: N aviso(s)`); 2 quando uma entrada não abre.')
    leitor.add_argument('contrato', help='o comentário `## Contrato da fatia` salvo num arquivo')
    leitor.add_argument('commit', help='o commit ou a branch da integração')
    leitor.add_argument('raiz', nargs='?', default='.', help='a raiz do repositório (padrão: .)')
    leitor.add_argument('--riscos', default='docs/riscos.md', help='o registro de riscos (padrão: docs/riscos.md)')
    leitor.add_argument('--ferramenta', action='append', default=[],
                        help='ferramenta a mais para conferir com command -v (repetível)')
    return leitor.parse_args()


def principal():
    argumentos = ler_argumentos()
    texto_do_contrato = ler_contrato(argumentos.contrato)
    confirmar_commit(argumentos.raiz, argumentos.commit)
    contexto = {
        'repo': argumentos.raiz,
        'commit': argumentos.commit,
        'raizes': entradas_da_raiz(argumentos.raiz, argumentos.commit),
        'riscos': riscos_do_commit(argumentos.raiz, argumentos.commit, argumentos.riscos),
        'caminho_dos_riscos': argumentos.riscos,
        'ferramentas': set(FERRAMENTAS_COMUNS) | set(argumentos.ferramenta),
    }
    linhas_da_saida, total_de_avisos = conferir_contrato(contexto, texto_do_contrato)
    for linha_da_saida in linhas_da_saida:
        print(linha_da_saida)
    print(f'fim: {total_de_avisos} aviso(s)')


if __name__ == '__main__':
    principal()
