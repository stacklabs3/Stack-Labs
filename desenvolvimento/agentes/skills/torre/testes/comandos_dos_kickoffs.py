"""O retrato dos comandos que a Torre gera: os trechos de código (entre crases) de cada kickoff, o comando e o ambiente do
`claude -p` e os comandos de git e gh que ela roda. Serve aos testes para provar que uma configuração gera os mesmos
comandos de antes: o retrato da Torre do excurfly (antes de virar skill) está gravado em
`excurfly-comandos-antes.json`, e o teste compara com o retrato da skill sob a configuração do excurfly.

Recebe o módulo da Torre já carregado; não lê o GitHub, não abre execução e não grava estado.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

MOMENTO_FIXO = datetime.datetime(2026, 12, 4, 10, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-3)))
PADRAO_TRECHO_DE_CODIGO = re.compile(r"`([^`\n]+)`")
VARIAVEIS_DO_AMBIENTE = ("CLAUDE_EFFORT", "ENABLE_CLAUDEAI_MCP_SERVERS", "CLAUDE_CONFIG_DIR")


def kickoffs_de_exemplo(torre: Any) -> List[Tuple[str, Callable[[str], str], int]]:
    """(nome, kickoff, tentativa) de cada execução que a Torre abre, com issues de exemplo do excurfly."""
    fila_servidor = {"nome": "fila-bn-servidor", "lado": "servidor", "issues": [2965, 2967, 2966], "faixa_rk": "RK385–RK394",
                     "notas": "exemplo"}
    fila_fronts = {"nome": "fila-bn-fronts", "lado": "fronts", "issues": [2993, 2994], "faixa_rk": "RK395–RK404", "notas": "—"}
    par = {"numero": 44, "filas": [fila_servidor, fila_fronts]}
    lote = {"numero": 16, "issues": [2965, 2967, 2966, 2993, 2994], "pares": [43]}
    candidatas = [{"numero": numero_da_issue, "titulo": f"issue {numero_da_issue}"} for numero_da_issue in lote["issues"]]
    semente = {"numero": 44, "servidor": [2965, 2967], "fronts": [2993]}
    ajustes_do_lote = {"nome": "ajustes-lote-16-0412", "filas_do_lote": ["fila-bn-servidor", "fila-bn-fronts"]}
    ajustes_de_issues = {"nome": "ajustes-issues-45-0412", "filas_do_par": [], "issues": [2559]}
    fora_da_base = [{"branch": "chore/exemplo", "so_na_branch": ["docs/research/exemplo.md"], "diferentes_da_dev": ["README.md"]}]
    frente_do_mapa = {"mapa": 2412, "etapa": "to-spec", "nota": "exemplo"}
    frente_da_issue = {"mapa": 2420, "etapa": "to-spec", "origem": "issue", "nota": "exemplo"}
    frente_de_tickets = {"mapa": 2412, "etapa": "to-tickets", "spec": 3010, "nota": "exemplo"}
    triagem = [{"numero": 3011, "titulo": "issue sem rótulo"}]
    grilling = {"numero": 3012, "titulo": "ticket de grilling", "rotulos": ["wayfinder:grilling"], "ultima": ""}
    mapa = {"numero": 3013, "titulo": "mapa", "rotulos": ["wayfinder:map"], "ultima": ""}
    prototipo = {"numero": 3014, "titulo": "ticket de protótipo", "rotulos": ["wayfinder:prototype"], "ultima": ""}
    ciclo = {"ciclo": 1, "M8_bloqueios_de_watchdog": [{"watchdog": "guarda-bash", "execucao": "fila-a", "comando": "git push",
                                                       "motivo": "exemplo"}]}
    return [
        ("fila", lambda nome: torre.kickoff_fila(fila_servidor, par, nome), 1),
        ("fila-retomada", lambda nome: torre.kickoff_fila(fila_servidor, par, nome), 2),
        ("ajustes-do-lote", lambda nome: torre.kickoff_ajustes(ajustes_do_lote, fora_da_base, nome), 1),
        ("ajustes-de-issues", lambda nome: torre.kickoff_ajustes(ajustes_de_issues, [], nome), 1),
        ("planejar-par", lambda nome: torre.kickoff_planejar_par(44, candidatas, None, nome, lote), 1),
        ("planejar-par-com-semente", lambda nome: torre.kickoff_planejar_par(44, candidatas, semente, nome, lote), 1),
        ("triagem", lambda nome: torre.kickoff_triagem(triagem, nome), 1),
        ("to-spec-do-mapa", lambda nome: torre.kickoff_spec(frente_do_mapa, nome), 1),
        ("to-spec-da-issue", lambda nome: torre.kickoff_spec(frente_da_issue, nome), 1),
        ("to-tickets", lambda nome: torre.kickoff_spec(frente_de_tickets, nome), 1),
        ("avaliar-grilling", lambda nome: torre.kickoff_avaliar(grilling, nome), 1),
        ("avaliar-mapa", lambda nome: torre.kickoff_avaliar(mapa, nome), 1),
        ("prototipo", lambda nome: torre.kickoff_prototipo(prototipo, nome), 1),
        ("melhorias", lambda nome: torre.kickoff_melhorias("| tabela |", ciclo, nome), 1),
    ]


def normalizar(texto: str, torre: Any) -> str:
    """Tira do texto o que muda de máquina para máquina: a raiz do checkout."""
    return texto.replace(str(torre.RAIZ), "<RAIZ>")


def comandos_de_git_e_gh(torre: Any) -> List[List[str]]:
    """Os comandos que a Torre roda ao tirar o retrato e ao criar a worktree de uma execução nova."""
    comandos_rodados: List[List[str]] = []

    def rodar_falso(comando: List[str], cwd: Path = Path("."), tolerante: bool = False) -> str:
        comandos_rodados.append([normalizar(parte, torre) for parte in comando])
        return ""

    rodar_original = torre.rodar
    torre.rodar = rodar_falso
    try:
        estado = {"codigo": {"ajustes": {"nome": "ajustes-lote-16-0412"}, "par": {"filas": [{"nome": "fila-bn-servidor"}]}},
                  "execucoes": {}, "eventos": []}
        torre.tirar_retrato(torre.CONFIGURACAO_ATUAL, estado, buscar=True)
        pasta_que_nao_existe = Path("/caminho/que/nao/existe")
        pasta_original = torre.PASTA_WORKTREES
        torre.PASTA_WORKTREES = pasta_que_nao_existe
        try:
            torre.preparar_worktree("fila-bn-servidor", {"M3_copias_de_acessos": 0}, estado, nova=True)
        finally:
            torre.PASTA_WORKTREES = pasta_original
    finally:
        torre.rodar = rodar_original
    return comandos_rodados


def retrato(torre: Any, configuracao: Dict[str, Any]) -> Dict[str, Any]:
    """O retrato dos comandos da Torre sob a configuração dada (que passa a ser a `CONFIGURACAO_ATUAL` do módulo)."""
    torre.CONFIGURACAO_ATUAL.clear()
    torre.CONFIGURACAO_ATUAL.update(configuracao)
    agora_original = torre.agora
    torre.agora = lambda: MOMENTO_FIXO
    try:
        execucoes: Dict[str, Any] = {}
        for nome, gerar_kickoff, tentativa in kickoffs_de_exemplo(torre):
            kickoff = gerar_kickoff(nome) + torre.retomada(tentativa, 0)
            comando, ambiente = torre.invocacao_da_execucao(kickoff, {"tipo": "fila", "nome": nome}, "1")
            execucoes[nome] = {
                "trechos_de_codigo": sorted({normalizar(trecho, torre) for trecho in PADRAO_TRECHO_DE_CODIGO.findall(kickoff)}),
                "comando": [("<kickoff>" if parte == kickoff else normalizar(parte, torre)) for parte in comando],
                "ambiente": {variavel: ambiente[variavel] for variavel in VARIAVEIS_DO_AMBIENTE if variavel in ambiente},
            }
        return {"execucoes": execucoes, "git_e_gh": comandos_de_git_e_gh(torre)}
    finally:
        torre.agora = agora_original
