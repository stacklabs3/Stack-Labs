#!/usr/bin/env python3
"""Renderiza, pelas funções do `torre.py` e com a configuração do projeto de agora (`.claude/torre/configuracao.json`), os
kickoffs que a Torre mandaria (fila, ajustes, planejar, triagem, spec, avaliação, protótipo e retomada), com o comando e a
conta de cada um, e confere os textos que todo kickoff precisa ter. Sai com 1 se algo faltar. Não abre execução, não lê
o GitHub e não grava estado.

    python3 .claude/skills/torre/renderizar_kickoffs.py [--saida <pasta>]

Com `--saida`, grava cada kickoff em `<pasta>/<tipo>-<nome>.md`. Rode antes de subir a Torre depois de mudar a
configuração.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

PASTA_DA_TORRE = Path(__file__).resolve().parent
especificacao = importlib.util.spec_from_file_location("torre", PASTA_DA_TORRE / "torre.py")
torre = importlib.util.module_from_spec(especificacao)
sys.modules["torre"] = torre
especificacao.loader.exec_module(torre)

# Os textos de todo kickoff e os de cada tipo.
EM_TODOS = ["## Decisões conferidas", "## Lentes"]
POR_TIPO: Dict[str, List[str]] = {
    "fila": ["pré-implementador", "pela regra do passo 3"],
    "triagem": ["Slices of this repo"],
    "to-tickets": ["cobertura"],
    "retomada": ["## Retomada", "pré-implementador", "pela regra do passo 3"],
}
PROIBIDOS_POR_TIPO: Dict[str, List[str]] = {
    "fila": ["dois ciclos de correção"],
    "retomada": ["dois ciclos de correção"],
}
# Skills que o kickoff cita para dizer que a execução não as usa (o `/loop` e a `/nova-sessao` do bloco headless).
CITADAS_SEM_USO = {"loop", "nova-sessao"}


def issues_da_fila_de_exemplo() -> List[int]:
    """As issues de `branches_a_continuar` (para conferir que o kickoff aponta cada branch), ou duas de exemplo."""
    branches = torre.CONFIGURACAO_ATUAL.get("branches_a_continuar") or {}
    return [int(numero_da_issue) for numero_da_issue in branches] or [101, 102]


def kickoffs_de_exemplo() -> List[Tuple[str, str, Callable[[str], str], Dict[str, Any]]]:
    """(tipo da conferência, nome, kickoff, parâmetros do `lancar`) de cada execução que a Torre abre."""
    lados = [lado["nome"] for lado in torre.lados_do_par()[:2]] or ["a", "b"]
    fila_um = {"nome": f"fila-x-{lados[0]}", "lado": lados[0], "issues": issues_da_fila_de_exemplo(), "faixa_rk": "RK1–RK10",
               "notas": "exemplo do gerador"}
    fila_dois = {"nome": f"fila-x-{lados[-1]}", "lado": lados[-1], "issues": [201, 202], "faixa_rk": "RK11–RK20", "notas": "—"}
    par = {"numero": 1, "filas": [fila_um, fila_dois]}
    lote = {"numero": 1, "issues": fila_um["issues"] + fila_dois["issues"], "pares": []}
    candidatas = [{"numero": numero_da_issue, "titulo": f"issue {numero_da_issue} do lote"} for numero_da_issue in lote["issues"]]
    ajustes = {"nome": "ajustes-lote-1-0101", "filas_do_lote": [fila_um["nome"], fila_dois["nome"]]}
    frente_spec = {"mapa": 301, "etapa": "to-spec", "nota": "exemplo do gerador"}
    frente_tickets = {"mapa": 301, "etapa": "to-tickets", "spec": 302, "nota": "exemplo do gerador"}
    triagem = [{"numero": 303, "titulo": "issue sem rótulo de exemplo"}]
    grilling = {"numero": 304, "titulo": "ticket de grilling de exemplo", "rotulos": ["wayfinder:grilling"], "ultima": ""}
    prototipo = {"numero": 305, "titulo": "ticket de protótipo de exemplo", "rotulos": [torre.ROTULO_DE_PROTOTIPO], "ultima": ""}
    return [
        ("fila", fila_um["nome"], lambda nome: torre.kickoff_fila(fila_um, par, nome), {}),
        ("ajustes", "ajustes-lote-1", lambda nome: torre.kickoff_ajustes(ajustes, [], nome), {}),
        ("planejar-par", "planejar-par-1", lambda nome: torre.kickoff_planejar_par(1, candidatas, None, nome, lote), {}),
        ("triagem", "triagem-303", lambda nome: torre.kickoff_triagem(triagem, nome), {}),
        ("to-spec", "to-spec-301", lambda nome: torre.kickoff_spec(frente_spec, nome), {}),
        ("to-tickets", "to-tickets-301", lambda nome: torre.kickoff_spec(frente_tickets, nome), {}),
        ("avaliar", "avaliar-304", lambda nome: torre.kickoff_avaliar(grilling, nome), {}),
        ("prototipo", "prototipo-305", lambda nome: torre.kickoff_prototipo(prototipo, nome), {}),
        ("retomada", fila_um["nome"], lambda nome: torre.kickoff_fila(fila_um, par, nome), {"tentativa": 2}),
    ]


def skills_desligadas() -> set:
    arquivo_de_settings = torre.settings_das_execucoes()
    if not arquivo_de_settings:
        return set()
    overrides = json.loads(arquivo_de_settings.read_text(encoding="utf-8")).get("skillOverrides", {})
    return {skill for skill, valor in overrides.items() if valor == "off"}


def conferir(tipo: str, kickoff: str, comando: List[str], ambiente: Dict[str, str], conta: Any,
             desligadas: set) -> Tuple[List[str], List[str]]:
    """(faltas, avisos) de um kickoff."""
    faltas = [f"falta o texto {texto!r}" for texto in EM_TODOS + POR_TIPO.get(tipo, []) if texto not in kickoff]
    faltas += [f"traz o texto velho {texto!r}" for texto in PROIBIDOS_POR_TIPO.get(tipo, []) if texto in kickoff]
    if tipo in {"fila", "retomada"}:
        branches = [item["branch"] for item in (torre.CONFIGURACAO_ATUAL.get("branches_a_continuar") or {}).values()]
        faltas += [f"falta a branch a continuar {branch}" for branch in branches if f"`{branch}`" not in kickoff]
    arquivo_de_settings = torre.settings_das_execucoes()
    if arquivo_de_settings:
        if "--settings" not in comando:
            faltas.append("o comando sai sem --settings")
        elif comando[comando.index("--settings") + 1] != str(arquivo_de_settings) or not arquivo_de_settings.exists():
            faltas.append(f"o --settings não é o arquivo da configuração que existe ({arquivo_de_settings})")
        if ambiente.get("ENABLE_CLAUDEAI_MCP_SERVERS") != "false":
            faltas.append("o ambiente sai com os conectores do claude.ai")
    elif "--settings" in comando:
        faltas.append("o comando sai com --settings sem a chave settings_das_execucoes")
    if conta not in torre.contas_da_torre():
        faltas.append(f"a conta {conta} não está em contas_da_torre ({torre.contas_da_torre()})")
    if comando[comando.index("--model") + 1] != "opus":
        faltas.append("o modelo não é o opus")
    abertura = kickoff.splitlines()[0]
    pedidas_na_abertura = set(re.findall(r"/([a-z][a-z0-9-]+)", abertura.split(" e execute")[0])) if abertura.startswith("Invoque") else set()
    obrigatorias = pedidas_na_abertura | set(torre.LENTES_DE_DECISAO)
    faltas += [f"a skill /{skill} é pedida e está off no --settings" for skill in sorted(obrigatorias & desligadas)]
    citadas = set(re.findall(r"`/([a-z][a-z0-9-]+)`", kickoff)) - obrigatorias - CITADAS_SEM_USO
    avisos = [f"cita /{skill}, que está off no --settings" for skill in sorted(citadas & desligadas)]
    return faltas, avisos


def principal() -> int:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analisador.add_argument("--saida", type=Path, help="pasta onde gravar cada kickoff renderizado")
    argumentos = analisador.parse_args()

    try:
        _, linhas_da_subida = torre.carregar_configuracao(torre.ler_json(torre.ARQUIVO_CONFIGURACAO, None))
    except ValueError as erro:
        print(f"FALHA a configuração não sobe: {erro}")
        return 1
    for linha_da_subida in linhas_da_subida:
        print(f"aviso da subida: {linha_da_subida}")
    torre.registrar = lambda mensagem: None
    desligadas = skills_desligadas()
    falhou = False
    for tipo, nome, gerar, parametros_do_lancar in kickoffs_de_exemplo():
        if tipo == "prototipo" and torre.prototipo_parado():
            print(f"OK   prototipo    {torre.prototipo_parado()}")
            continue
        estado = {"execucoes": {}, "historico": [], "eventos": [], "para_o_humano": []}
        conta = torre.conta_disponivel(estado)
        kickoff = gerar(nome) + torre.retomada(parametros_do_lancar.get("tentativa", 1), 0)
        acao = {"tipo": "fila" if tipo == "retomada" else tipo, "nome": nome}
        comando, ambiente = torre.invocacao_da_execucao(kickoff, acao, conta or torre.contas_da_torre()[0])
        faltas, avisos = conferir(tipo, kickoff, comando, ambiente, conta, desligadas)
        comando_curto = " ".join("<kickoff>" if parte == kickoff else parte for parte in comando)
        extra = " ENABLE_CLAUDEAI_MCP_SERVERS=false" if ambiente.get("ENABLE_CLAUDEAI_MCP_SERVERS") == "false" else ""
        print(f"{'OK  ' if not faltas else 'FALHA'} {tipo:<12} {nome:<18} conta {conta}  {extra.strip()} {comando_curto}")
        for falta in faltas:
            print(f"      - {falta}")
        for aviso in avisos:
            print(f"      aviso: {aviso}")
        falhou = falhou or bool(faltas)
        if argumentos.saida:
            argumentos.saida.mkdir(parents=True, exist_ok=True)
            (argumentos.saida / f"{tipo}-{nome}.md").write_text(kickoff, encoding="utf-8")
    print("Resultado:", "FALTOU ALGO" if falhou else "todos os kickoffs com os textos, o modelo, a conta e o --settings da configuração")
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(principal())
