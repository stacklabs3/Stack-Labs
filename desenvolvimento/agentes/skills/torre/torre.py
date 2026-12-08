#!/usr/bin/env python3
"""Torre de controle autônoma do método StackLabs (skill `torre`).

Leva ao fim as issues abertas que não são `ready-for-human`, abrindo execuções headless do
Claude Code (`claude -p`) no lugar de sessões do app. Segue o ciclo do lote: escolhe até N issues
`ready-for-agent`, roda par atrás de par só com elas e, quando a última fila do lote entra na branch base,
a fila de ajustes sozinha; tickets de wayfinder, triagem e spec em paralelo, um por execução. Confere o estado pela fonte (git e gh), nunca pelo aviso.

Roda de `.claude/skills/torre/torre.py` do projeto. A configuração é do projeto, em `.claude/torre/configuracao.json`
(o `/setup-stacklabs` sobrescreve a pasta da skill, nunca a do projeto). Como ligar, o ciclo e cada chave:
`.claude/skills/torre/SKILL.md` e `CICLO.md`.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import difflib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PASTA_DA_SKILL = Path(__file__).resolve().parent


def raiz_do_projeto() -> Path:
    """A raiz do repositório do projeto. A skill mora em `<raiz>/.claude/skills/torre/`; `TORRE_RAIZ` no ambiente a troca
    (os testes e o ensaio sobre um repositório falso)."""
    raiz_do_ambiente = os.environ.get("TORRE_RAIZ")
    if raiz_do_ambiente:
        return Path(raiz_do_ambiente).expanduser().resolve()
    return PASTA_DA_SKILL.parents[2]


RAIZ = raiz_do_projeto()
PASTA_TORRE = RAIZ / ".scratch" / "torre"
ARQUIVO_ESTADO = PASTA_TORRE / "torre-estado.json"
ARQUIVO_STATUS = PASTA_TORRE / "torre-status.md"
ARQUIVO_MELHORIAS = PASTA_TORRE / "melhorias-em-teste.json"
ARQUIVO_PARAR = PASTA_TORRE / "PARAR"
ARQUIVO_PID = PASTA_TORRE / "torre.pid"
PASTA_EXECUCOES = PASTA_TORRE / "execucoes"
PASTA_RESULTADOS = PASTA_TORRE / "resultados"
PASTA_PARES = PASTA_TORRE / "pares"
PASTA_WORKTREES = RAIZ / ".claude" / "worktrees"
ARQUIVO_ACESSOS = RAIZ / ".claude" / "settings.local.json"
# A configuração é do projeto, nunca da skill: o instalador sobrescreve a pasta da skill a cada atualização.
ARQUIVO_CONFIGURACAO = RAIZ / ".claude" / "torre" / "configuracao.json"
# O caminho do script como o kickoff o cita, relativo à raiz do projeto.
CAMINHO_DO_SCRIPT = ".claude/skills/torre/torre.py"
# A skill que documenta o ciclo: o kickoff aponta para ela quando a configuração não traz o doc do projeto.
DOC_DO_CICLO = "`.claude/skills/torre/CICLO.md`"

# Chaves sem as quais a Torre não sobe: o ciclo depende delas (o merge na branch base é o que a Torre acompanha).
CHAVES_OBRIGATORIAS = {
    "repo": "o repositório no GitHub, `dono/nome`",
    "branch_base": "a branch que recebe o merge das filas (a `main` do método, ou a que faz o papel dela)",
    "comando_integrar": "o script que faz o merge da PR na branch base (`<comando> <pr> --sem-ci`, "
                        "`--relatorio <arquivo>`, `--fechar <n>`)",
}
# Limites e listas com valor padrão: a chave que falta usa o padrão, e a Torre diz isso no log da subida.
VALORES_PADRAO: Dict[str, Any] = {
    "intervalo_segundos": 120,
    "minutos_sem_saida": 45,
    "minutos_fila_parada": 20,
    "minutos_entre_varreduras_fora_da_dev": 30,
    "dias_de_branch_para_varrer": 21,
    "horas_para_reavaliar_parado": 12,
    "horas_de_seguranca_do_parado": 72,
    "max_filas_codigo": 2,
    "tamanho_do_lote": 10,
    "max_laterais": 1,
    "grillings_extras": 0,
    "max_continuacoes": 6,
    "rotulos_fora": ["ready-for-human", "depois-do-lancamento", "needs-info", "wontfix"],
    "rotulos_de_triagem": ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"],
    "rotulos_do_metodo": ["wayfinder:map", "wayfinder:research", "wayfinder:grilling", "wayfinder:prototype",
                          "wayfinder:task", "spec", "mapa-inicial:arquitetura", "mapa-inicial:prototipo",
                          "mapa-inicial:fases", "mapa-inicial:regras-de-codigo", "mapa-inicial:infra"],
    "issues_fora": {},
    "issues_de_ajustes": {},
    "prioridade_do_lote": {},
    "branches_a_continuar": {},
    "humano": "humano",
    "comando_preparar_worktree": ".claude/skills/orquestrar-issues/preparar-worktree.sh",
}
# Os textos do projeto que entram nos kickoffs (`textos_do_projeto` da configuração). Sem a chave, o texto padrão; o que
# tem padrão vazio some do kickoff, e a subida diz no log o que ficou de fora.
TEXTOS_PADRAO: Dict[str, str] = {
    "ficam_com_o_humano": "pagar, inserir credencial, enviar algo a alguém, contas externas, aparelho físico, conta real "
                          "e informação que só ele tem",
    "dependencias_do_humano": "dinheiro, credenciais, contas externas",
    "delegacao_de_risco": "proponha a linha em `docs/riscos.md` e ponha a aprovação em `precisa_do_humano` (regra 15: "
                          "quem aprova risco é o humano).",
    "direcao_visual": "",
    "etapa_antes_do_codigo": "",
    "arquivos_compartilhados_no_par": "",
    "quem_junta_os_compartilhados": "",
    "exemplos_de_comando_pesado": "build, servidor de desenvolvimento, e2e, instalação de dependências",
    "worktree_nasce_sem": "o que o git não versiona (dependências instaladas, `.env`, código gerado)",
    "nunca_no_preparo": "ligue as dependências do checkout principal por symlink",
    "prototipo_fonte_visual": "",
    "evidencia_visual": "anexados ao comentário do ticket",
    "ci_local_rodada_recortada": "",
    "doc_ciclo_do_lote": DOC_DO_CICLO,
    "doc_regra_do_lote": DOC_DO_CICLO,
    "doc_torre_decide": "",
    "doc_comandos_pesados": "a skill `/orquestrar-issues`",
    "doc_prototipos": "",
}

TIPOS_DE_CODIGO = {"fila", "ajustes", "planejar-par"}
TIPOS_LATERAIS = {"spec", "triagem", "avaliar", "melhorias", "prototipo"}
RESULTADOS_DE_AVALIACAO = {"ticket-resolvido", "destino", "bloqueado", "fechado", "sem-acao"}
# A frente de protótipo: constrói e audita o ticket `wayfinder:prototype` e para na aprovação dele.
RESULTADOS_DE_PROTOTIPO = {"entregue", "bloqueado", "sem-acao"}
ROTULO_DE_PROTOTIPO = "wayfinder:prototype"

PADRAO_BLOQUEIO = re.compile(r"\[watchdog ([a-z0-9-]+)\] BLOQUEADO")
PADRAO_JA_RESOLVEU = re.compile(r"já resolveu|ja resolveu")
PADRAO_PERMISSAO = re.compile(
    r"(?i)(permission[^\n]{0,80}(denied|negad)|requires approval|não autorizad|sem autorização)"
)


def padrao_squash_perdido() -> "re.Pattern[str]":
    """O "não achei na <base>" (M5): a execução que procurou o squash pelo git e não o achou na branch base."""
    return re.compile(r"(?i)n[aã]o (achei|encontrei|est[aá])[^\n]{0,60}\bna (" + re.escape(branch_base()) + r"|integra)")


# Limite de uso do Claude Code, lido só no `result` de erro e nas mensagens de erro da API do stream.
# Textos reais (transcrições de duas contas): "You've hit your session limit · resets 7:40pm
# (America/Sao_Paulo)" e "You've hit your 5-hour limit · resets 6:20am (America/Sao_Paulo)", com
# `"error": "rate_limit"` na mensagem.
PADRAO_LIMITE = re.compile(r"(?i)(usage limit|hit your [\w -]{0,20}limit|limit reached|rate.limit)")
PADRAO_PEDE_SPEC = re.compile(r"#(\d+)[^#]*?/to-spec")
PADRAO_LIMITE_EPOCH = re.compile(r"\|(\d{10})\b")
PADRAO_LIMITE_HORA = re.compile(r"(?i)resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)")
# O aviso da cota semanal traz a data: "resets Dec 4 at 9pm" (sem ler a data, ele caía no padrão de 60 min).
PADRAO_LIMITE_DATA = re.compile(
    r"(?i)resets?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})"
    r"(?:,?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm))?")
MESES_DO_AVISO = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

# As contas do Claude Code (`contas_do_claude` da configuração): o nome da conta → o CLAUDE_CONFIG_DIR dela, ou null
# para o `claude` padrão (um alias do shell não existe no subprocess). Sem a chave, só a conta "1", a padrão.
CONTAS_DO_CLAUDE_PADRAO: Dict[str, Optional[str]] = {"1": None}
# As contas em que a Torre abre execução vêm de `contas_da_torre` na configuração; sem a chave, todas as de
# `contas_do_claude`, na ordem. Toda execução nova e toda retomada nasce na conta em uso; com ela no limite, vai na
# seguinte da lista. Com todas no limite, a Torre espera.
# O modelo da sessão principal de toda execução (orquestrador de fila e de ajustes, planejador, triagem,
# avaliação, spec): Opus, nunca o Fable. Sem `--model`, o `claude -p` herda o padrão do ~/.claude/settings.json da
# conta, que pode ser o Fable (num projeto da casa, a cota semanal dele acabou assim). Os subagentes seguem a tabela
# de *Esforço e modelo* da skill `orquestrar-issues`, na chamada de cada um.
MODELO_DA_EXECUCAO = "opus"
# O esforço da sessão principal de toda execução: medium. Sem ele, a execução herda o CLAUDE_EFFORT de quem subiu a
# Torre (num projeto da casa, o orquestrador rodou em high por herança).
ESFORCO_DA_EXECUCAO = "medium"


def comando_da_execucao(kickoff: str, chrome: bool, arquivo_de_settings: Optional[Path] = None) -> List[str]:
    return ["claude", "-p", kickoff, "--model", MODELO_DA_EXECUCAO, *(["--chrome"] if chrome else []),
            *(["--settings", str(arquivo_de_settings)] if arquivo_de_settings else []),
            "--permission-mode", "bypassPermissions", "--output-format", "stream-json", "--verbose"]
# O repositório do método, que recebe o relatório dos bloqueios de watchdog (M8): o watchdog é protegido (regra 21).
REPO_DO_METODO = "stacklabs3/Stack-Labs"
# Decisão pela recomendação só vale passada pelas quatro lentes: a Torre confere no stream que cada uma foi
# carregada pela ferramenta Skill.
LENTES_DE_DECISAO = ["human-architect-mindset", "domain-modeling", "ceo-advisor", "cto-advisor"]

processos_vivos: Dict[str, subprocess.Popen] = {}


# ---------------------------------------------------------------- tempo e arquivos


def agora() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


def agora_iso() -> str:
    return agora().isoformat(timespec="seconds")


def ler_iso(texto: Optional[str]) -> Optional[datetime.datetime]:
    if not texto:
        return None
    return datetime.datetime.fromisoformat(texto.replace("Z", "+00:00"))


def minutos_desde(texto: Optional[str]) -> float:
    momento = ler_iso(texto)
    if momento is None:
        return float("inf")
    return (agora() - momento).total_seconds() / 60


def ler_json(caminho: Path, padrao: Any) -> Any:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return padrao
    except json.JSONDecodeError as erro:
        registrar(f"JSON inválido em {caminho}: {erro}")
        return padrao


def gravar_json(caminho: Path, conteudo: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    temporario.write_text(json.dumps(conteudo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporario.replace(caminho)


def registrar(mensagem: str) -> None:
    print(f"[torre {agora().strftime('%d/%m %H:%M:%S')}] {mensagem}", flush=True)


# ---------------------------------------------------------------- a configuração do projeto


def chaves_obrigatorias_que_faltam(configuracao: Dict[str, Any]) -> List[str]:
    """As chaves sem as quais a Torre não sobe, cada uma com o que ela é."""
    return [f"`{chave}` ({descricao})" for chave, descricao in CHAVES_OBRIGATORIAS.items() if not configuracao.get(chave)]


def com_valores_padrao(configuracao: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """A configuração com os padrões nas chaves que faltam, e uma linha de log por padrão usado."""
    completa = dict(configuracao)
    usados = []
    for chave, valor_padrao in VALORES_PADRAO.items():
        if chave not in completa:
            completa[chave] = copy.deepcopy(valor_padrao)
            usados.append(f"sem `{chave}`: usa o padrão {json.dumps(valor_padrao, ensure_ascii=False)}")
    return completa, usados


def avisos_da_configuracao(configuracao: Dict[str, Any]) -> List[str]:
    """O que a Torre pula ou troca por faltar uma chave opcional: uma linha por passo, para o log da subida e o ensaio."""
    avisos = []
    if not configuracao.get("comando_ci_local"):
        avisos.append("sem `comando_ci_local`: a fila de ajustes não roda CI local; traz o que ficou fora da base, roda os "
                      "testes que o projeto tiver e diz na PR que o CI local não rodou")
        if configuracao.get("ambiente_do_ci_local_nos_ajustes"):
            avisos.append("`ambiente_do_ci_local_nos_ajustes` fica sem efeito: não há `comando_ci_local`")
    if not configuracao.get("trava_dos_comandos_pesados") and not configuracao.get("comando_com_trava"):
        avisos.append("sem `trava_dos_comandos_pesados` nem `comando_com_trava`: os kickoffs mandam o comando pesado pelo "
                      "`sh .claude/watchdogs/rodar pesado`, a trava do método")
    if not configuracao.get("comando_conferir_prototipo"):
        avisos.append("sem `comando_conferir_prototipo`: a rotina de protótipo não pede o conferidor do projeto")
    if not configuracao.get("workflows_a_conferir_depois_dos_ajustes"):
        avisos.append("sem `workflows_a_conferir_depois_dos_ajustes`: a fila de ajustes não confere workflow do GitHub "
                      "depois do merge")
    if not configuracao.get("lados_do_par"):
        avisos.append("sem `lados_do_par`: o planejador divide as candidatas em duas filas sem lado sugerido")
    if not configuracao.get("semente"):
        avisos.append("sem `semente`: o estado novo começa planejando o lote 1, sem fila de ajustes antes")
    if not configuracao.get("lateral_das_melhorias"):
        avisos.append("sem `lateral_das_melhorias`: no fim do ciclo de medida, a tabela das melhorias fica em "
                      "`.scratch/torre/` e nenhuma execução a leva adiante")
    if not configuracao.get("rotulo_chrome_local"):
        avisos.append("sem `rotulo_chrome_local`: nenhuma issue é segurada por precisar do Chrome local")
    textos_configurados = configuracao.get("textos_do_projeto") or {}
    for chave_do_texto, texto_padrao in TEXTOS_PADRAO.items():
        if chave_do_texto not in textos_configurados:
            destino = f"usa o padrão \"{texto_padrao}\"" if texto_padrao else "a linha sai do kickoff"
            avisos.append(f"sem `textos_do_projeto.{chave_do_texto}`: {destino}")
    return avisos


def texto_do_projeto(chave_do_texto: str) -> str:
    """Um texto do projeto para os kickoffs (`textos_do_projeto`), ou o padrão."""
    textos_configurados = CONFIGURACAO_ATUAL.get("textos_do_projeto") or {}
    return str(textos_configurados.get(chave_do_texto, TEXTOS_PADRAO[chave_do_texto]))


def branch_base() -> str:
    return CONFIGURACAO_ATUAL["branch_base"]


def humano() -> str:
    """Quem decide o que a Torre não decide: o nome que aparece em *Para o <humano>* e nos kickoffs."""
    return CONFIGURACAO_ATUAL.get("humano") or VALORES_PADRAO["humano"]


def repo() -> str:
    return CONFIGURACAO_ATUAL["repo"]


def comando_integrar() -> str:
    return CONFIGURACAO_ATUAL["comando_integrar"]


def comando_ci_local() -> Optional[str]:
    return CONFIGURACAO_ATUAL.get("comando_ci_local") or None


def migrar_estado(estado: Dict[str, Any]) -> Dict[str, Any]:
    """O estado gravado por uma Torre de antes da skill: `para_o_matheus` vira `para_o_humano`, e a situação
    `precisa-do-matheus` vira `precisa-do-humano`. O resto do estado não muda de nome."""
    if "para_o_matheus" in estado and "para_o_humano" not in estado:
        estado["para_o_humano"] = estado.pop("para_o_matheus")
    for execucao in list(estado.get("execucoes", {}).values()) + list(estado.get("historico", [])):
        if execucao.get("situacao") == "precisa-do-matheus":
            execucao["situacao"] = "precisa-do-humano"
    return estado


# ---------------------------------------------------------------- a fonte: git e gh


class FalhaDaFonte(RuntimeError):
    pass


def rodar(comando: List[str], cwd: Path = RAIZ, tolerante: bool = False) -> str:
    processo = subprocess.run(comando, cwd=str(cwd), capture_output=True, text=True)
    if processo.returncode != 0 and not tolerante:
        raise FalhaDaFonte(f"{' '.join(comando)} saiu com {processo.returncode}: {processo.stderr.strip()[:400]}")
    return processo.stdout


def gh_json(argumentos: List[str]) -> Any:
    saida = rodar(["gh"] + argumentos)
    return json.loads(saida) if saida.strip() else None


def pr_da_branch(repo: str, branch: str) -> Optional[Dict[str, Any]]:
    """A PR mais recente da branch. O merge é squash: o estado vem do gh, não do git (M5)."""
    prs = gh_json(["pr", "list", "--repo", repo, "--state", "all", "--head", branch,
                   "--json", "number,state,mergedAt,baseRefName,createdAt", "--limit", "5"]) or []
    if not prs:
        return None
    return sorted(prs, key=lambda pr: pr["number"])[-1]


def tirar_retrato(configuracao: Dict[str, Any], estado: Dict[str, Any], buscar: bool = True) -> Dict[str, Any]:
    repo = configuracao["repo"]
    if buscar:
        rodar(["git", "fetch", "origin", "--prune", "--quiet"], tolerante=True)
    issues = gh_json(["issue", "list", "--repo", repo, "--state", "open", "--limit", "1000",
                      "--json", "number,title,labels,createdAt"]) or []
    issues_abertas = {
        str(issue["number"]): {
            "numero": issue["number"],
            "titulo": issue["title"],
            "rotulos": sorted(rotulo["name"] for rotulo in issue["labels"]),
            "criada_em": issue["createdAt"],
        }
        for issue in issues
    }
    branches = {}
    for linha in rodar(["git", "ls-remote", "--heads", "origin"]).splitlines():
        sha, referencia = linha.split("\t")
        branches[referencia.replace("refs/heads/", "")] = sha
    prs_das_integracoes = {}
    for nome_integracao in integracoes_acompanhadas(estado):
        prs_das_integracoes[nome_integracao] = pr_da_branch(repo, nome_integracao)
    return {
        "momento": agora_iso(),
        "issues_abertas": issues_abertas,
        "branches": branches,
        "prs_das_integracoes": prs_das_integracoes,
    }


def integracoes_acompanhadas(estado: Dict[str, Any]) -> List[str]:
    codigo = estado["codigo"]
    nomes = []
    if codigo.get("ajustes"):
        nomes.append(f"integracao/{codigo['ajustes']['nome']}")
    for fila in (codigo.get("par") or {}).get("filas", []):
        nomes.append(f"integracao/{fila['nome']}")
    return nomes


def integracao_mesclada(retrato: Dict[str, Any], nome_fila: str, desde: Optional[str] = None) -> bool:
    """PR da integração MERGED na branch base, aberta depois de a frente começar: nome de branch se repete entre ciclos."""
    pr = retrato["prs_das_integracoes"].get(f"integracao/{nome_fila}")
    if not (pr and pr["state"] == "MERGED" and pr.get("baseRefName") == branch_base()):
        return False
    inicio = ler_iso(desde)
    criada = ler_iso(pr.get("createdAt"))
    return inicio is None or (criada is not None and criada >= inicio)


# ---------------------------------------------------------------- o que está fora de escopo


def motivo_de_fora(issue: Dict[str, Any], configuracao: Dict[str, Any]) -> Optional[str]:
    numero = str(issue["numero"])
    if numero in configuracao["issues_fora"]:
        return configuracao["issues_fora"][numero]
    for rotulo in issue["rotulos"]:
        if rotulo in configuracao["rotulos_fora"]:
            return f"rótulo {rotulo}"
    return None


def issues_de_ajustes_abertas(retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> List[Dict[str, Any]]:
    """As issues que o humano mandou rodar numa fila de ajustes só delas (`issues_de_ajustes`), abertas no retrato."""
    numeros = configuracao.get("issues_de_ajustes") or {}
    abertas = [issue for numero, issue in retrato["issues_abertas"].items() if numero in numeros]
    return sorted(abertas, key=lambda issue: issue["numero"])


def candidatas_de_codigo(retrato: Dict[str, Any], configuracao: Dict[str, Any], estado: Dict[str, Any]) -> List[Dict[str, Any]]:
    em_fila = set()
    for fila in (estado["codigo"].get("par") or {}).get("filas", []):
        em_fila.update(fila["issues"])
    de_ajustes = set(configuracao.get("issues_de_ajustes") or {})
    candidatas = []
    for issue in retrato["issues_abertas"].values():
        if "ready-for-agent" not in issue["rotulos"] or motivo_de_fora(issue, configuracao):
            continue
        if str(issue["numero"]) in de_ajustes:
            continue
        if any(rotulo.startswith("wayfinder:") or rotulo == "spec" for rotulo in issue["rotulos"]):
            continue
        if issue["numero"] in em_fila:
            continue
        candidatas.append(issue)
    return sorted(candidatas, key=lambda issue: issue["numero"])


def candidatas_do_lote(retrato: Dict[str, Any], configuracao: Dict[str, Any], estado: Dict[str, Any]) -> List[Dict[str, Any]]:
    """As candidatas de código que são do lote aberto. Sem lote, nenhuma: o planejador só planeja dentro de um lote."""
    lote = estado["codigo"].get("lote")
    if not lote:
        return []
    do_lote = set(lote["issues"])
    return [issue for issue in candidatas_de_codigo(retrato, configuracao, estado) if issue["numero"] in do_lote]


def lote_alem_da_parada(numero_do_lote: int, configuracao: Dict[str, Any]) -> bool:
    """Se a configuração manda parar depois de um lote (`parar_depois_do_lote`) e este já passa dele."""
    ultimo_lote_permitido = configuracao.get("parar_depois_do_lote")
    return ultimo_lote_permitido is not None and numero_do_lote > int(ultimo_lote_permitido)


def parada_depois_do_lote(estado: Dict[str, Any], configuracao: Dict[str, Any]) -> Optional[str]:
    """O motivo do fim quando o lote da parada já fechou com a fila de ajustes dele na branch base; senão, nada."""
    codigo = estado["codigo"]
    ultimo_numero = int((codigo.get("ultimo_lote") or {}).get("numero", 0))
    if codigo.get("lote") or codigo.get("ajustes") or not lote_alem_da_parada(ultimo_numero + 1, configuracao):
        return None
    return (f"Parada pedida: o lote {configuracao['parar_depois_do_lote']} fechou e a Torre não abre o seguinte "
            f"(`parar_depois_do_lote` da configuração). Para seguir, aumente ou tire a chave e suba a Torre de novo.")


def abrir_lote(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Escolhe o lote: as `tamanho_do_lote` candidatas mais antigas, as que o planejador deixou de fora no lote anterior por último.

    Issue que aparece depois (triagem, issue aberta por uma fila) só entra no lote seguinte. Quando as únicas candidatas são
    as que o lote anterior deixou de fora e ele não levou nada à branch base, não abre: o planejador as deixaria de fora de novo."""
    codigo = estado["codigo"]
    ultimo = codigo.get("ultimo_lote") or {}
    deixadas = set(ultimo.get("fora") or [])
    candidatas = candidatas_de_codigo(retrato, configuracao, estado)
    novas = [issue["numero"] for issue in candidatas if issue["numero"] not in deixadas]
    if not novas and not ultimo.get("mesclou", True):
        return None
    ordem = novas + [issue["numero"] for issue in candidatas if issue["numero"] in deixadas]
    # A `prioridade_do_lote` da configuração (o que afeta o uso vai na frente) passa à frente, na ordem dela.
    prioridade = [int(numero_da_issue) for numero_da_issue in configuracao.get("prioridade_do_lote") or {}]
    ordem = [numero for numero in prioridade if numero in ordem] + [numero for numero in ordem if numero not in prioridade]
    escolhidas = ordem[:int(configuracao.get("tamanho_do_lote", 10))]
    if not escolhidas:
        return None
    numero = int(ultimo.get("numero", 0)) + 1
    if lote_alem_da_parada(numero, configuracao):
        return None
    codigo["lote"] = {"numero": numero, "issues": escolhidas, "aberto_em": agora_iso(), "pares": [], "filas": []}
    anotar(estado, f"lote {numero} aberto: {escolhidas}")
    return codigo["lote"]


def fechar_lote(estado: Dict[str, Any], fora: List[int]) -> None:
    """Fecha o lote: com fila na branch base, abre a fila de ajustes dele (o CI local roda uma vez por lote); sem nenhuma, volta a planejar."""
    codigo = estado["codigo"]
    lote = codigo["lote"]
    codigo["lote"] = None
    codigo["ultimo_lote"] = {"numero": lote["numero"], "fora": sorted(fora), "mesclou": bool(lote["filas"])}
    if lote["filas"]:
        codigo["ajustes"] = {"nome": f"ajustes-lote-{lote['numero']}-{agora().strftime('%d%m')}", "externa": False,
                             "aberta_em": agora_iso(), "filas_do_lote": list(lote["filas"])}
        codigo["fase"] = "ajustes"
        anotar(estado, f"lote {lote['numero']} na {branch_base()} (pares {lote['pares']}); abre a fila de ajustes {codigo['ajustes']['nome']}")
    else:
        codigo["fase"] = "planejar-par"
        anotar(estado, f"lote {lote['numero']} fecha sem fila na {branch_base()}; de fora: {sorted(fora)}")


def candidatas_de_triagem(retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> List[Dict[str, Any]]:
    conhecidos = set(configuracao["rotulos_de_triagem"]) | set(configuracao["rotulos_do_metodo"])
    candidatas = []
    for issue in retrato["issues_abertas"].values():
        if motivo_de_fora(issue, configuracao):
            continue
        rotulos = set(issue["rotulos"])
        if "needs-triage" in rotulos or not (rotulos & conhecidos):
            candidatas.append(issue)
    return sorted(candidatas, key=lambda issue: issue["numero"])


def espera_da_parada(avaliacao: Dict[str, Any], ultima_mudanca: Optional[str], configuracao: Dict[str, Any]) -> Optional[str]:
    """Por que a issue parada ou sem ação ainda não volta à avaliação, ou None quando volta .

    Volta quando ela, uma sub-issue ou um bloqueio mudou depois da `ultima` avaliação, ou no prazo de segurança. A `ultima` é
    gravada depois que a execução terminou: o comentário que a própria avaliação escreve é anterior a ela e não conta. O piso
    de `horas_para_reavaliar_parado` segue valendo: sem ele, o spec com fatias andando na fila voltaria a cada comentário."""
    if avaliacao.get("situacao") not in {"parado", "sem-acao"}:
        return None
    horas_desde_a_ultima = minutos_desde(avaliacao.get("ultima")) / 60
    if horas_desde_a_ultima >= configuracao["horas_de_seguranca_do_parado"]:
        return None
    mudou_em = ler_iso(ultima_mudanca)
    mudou = mudou_em is not None and mudou_em > ler_iso(avaliacao["ultima"])
    if not mudou:
        return "nada mudou desde a última avaliação" if ultima_mudanca else "mudança ainda não lida no GitHub"
    if horas_desde_a_ultima < configuracao["horas_para_reavaliar_parado"]:
        return "mudou, mas ainda no piso de horas"
    return None


CAMPOS_DE_BLOQUEIO = "blockedBy(first: 50) { nodes { updatedAt } }"
CAMPOS_DA_MUDANCA = f"updatedAt {CAMPOS_DE_BLOQUEIO} subIssues(first: 100) {{ nodes {{ updatedAt state {CAMPOS_DE_BLOQUEIO} }} }}"


def ultima_mudanca_da_issue(issue_do_github: Dict[str, Any]) -> str:
    """O `updatedAt` mais novo entre a issue, as sub-issues, os bloqueios dela e os bloqueios das sub-issues abertas."""
    sub_issues = issue_do_github["subIssues"]["nodes"]
    mudancas = [issue_do_github["updatedAt"]]
    mudancas += [bloqueio["updatedAt"] for bloqueio in issue_do_github["blockedBy"]["nodes"]]
    mudancas += [sub_issue["updatedAt"] for sub_issue in sub_issues]
    mudancas += [bloqueio["updatedAt"] for sub_issue in sub_issues if sub_issue["state"] == "OPEN"
                 for bloqueio in sub_issue["blockedBy"]["nodes"]]
    return max(mudancas)


def ler_mudancas_das_paradas(retrato: Dict[str, Any], configuracao: Dict[str, Any], estado: Dict[str, Any], todas: bool) -> Dict[str, str]:
    """A última mudança de cada parada aberta, numa consulta só. Fora do ensaio (`todas`), só das que já passaram do piso e
    ainda não chegaram à segurança. Se a fonte falhar, nenhuma volta nesta volta do laço: a próxima confere de novo."""
    piso = 0 if todas else configuracao["horas_para_reavaliar_parado"]
    numeros = [numero for numero, avaliacao in estado["avaliacoes"].items()
               if numero in retrato["issues_abertas"] and avaliacao.get("situacao") in {"parado", "sem-acao"}
               and piso * 60 <= minutos_desde(avaliacao.get("ultima")) < configuracao["horas_de_seguranca_do_parado"] * 60]
    if not numeros:
        return {}
    dono, nome_do_repo = configuracao["repo"].split("/")
    campos = " ".join(f"issue_{numero}: issue(number: {numero}) {{ {CAMPOS_DA_MUDANCA} }}" for numero in numeros)
    consulta = f'{{ repository(owner: "{dono}", name: "{nome_do_repo}") {{ {campos} }} }}'
    try:
        resposta = gh_json(["api", "graphql", "-f", f"query={consulta}"])
    except FalhaDaFonte as erro:
        registrar(f"não li as mudanças das paradas {numeros}: {erro}")
        return {}
    issues_lidas = resposta["data"]["repository"]
    return {numero: ultima_mudanca_da_issue(issues_lidas[f"issue_{numero}"]) for numero in numeros}


def candidatas_de_avaliacao(retrato: Dict[str, Any], configuracao: Dict[str, Any], estado: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Mapas, specs e grillings avulsos: cada execução avalia um e resolve no máximo um ticket (M7)."""
    em_spec = {str(frente["mapa"]) for frente in estado["specs"]}  # mapa que já virou spec não volta à rotação
    candidatas = []
    for issue in retrato["issues_abertas"].values():
        rotulos = set(issue["rotulos"])
        if not rotulos & {"wayfinder:map", "spec", "wayfinder:grilling"}:
            continue
        if motivo_de_fora(issue, configuracao) or str(issue["numero"]) in em_spec:
            continue
        avaliacao = estado["avaliacoes"].get(str(issue["numero"]), {})
        if espera_da_parada(avaliacao, (retrato.get("mudancas_das_paradas") or {}).get(str(issue["numero"])), configuracao):
            continue
        candidatas.append(dict(issue, ultima=avaliacao.get("ultima") or ""))
    return sorted(candidatas, key=lambda issue: (issue["ultima"], issue["numero"]))


def candidatas_de_prototipo(retrato: Dict[str, Any], configuracao: Dict[str, Any], estado: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tickets `wayfinder:prototype` a construir ou a rever. O que foi entregue, bloqueado ou estava sem ação espera
    `horas_para_reavaliar_parado` antes de voltar: a execução seguinte só refaz se houver pedido de ajuste novo."""
    horas_parado = configuracao["horas_para_reavaliar_parado"]
    candidatas = []
    for issue in retrato["issues_abertas"].values():
        if ROTULO_DE_PROTOTIPO not in issue["rotulos"] or motivo_de_fora(issue, configuracao):
            continue
        prototipo = estado.setdefault("prototipos", {}).get(str(issue["numero"]), {})
        if prototipo.get("situacao") in {"entregue", "bloqueado", "sem-acao"} and minutos_desde(prototipo.get("ultima")) < horas_parado * 60:
            continue
        candidatas.append(dict(issue, ultima=prototipo.get("ultima") or ""))
    return sorted(candidatas, key=lambda issue: (issue["ultima"], issue["numero"]))


# ---------------------------------------------------------------- estado


def estado_inicial(configuracao: Dict[str, Any]) -> Dict[str, Any]:
    """O estado da primeira subida. Com `semente` na configuração, começa pela fila de ajustes dela (`ajustes_em_curso`),
    com o próximo par e as frentes de spec dela; sem a chave, começa planejando o lote 1."""
    semente = configuracao.get("semente") or {}
    ajustes_da_semente = semente.get("ajustes_em_curso")
    return {
        "versao": 1,
        "iniciado_em": agora_iso(),
        "ciclo": 1,
        "codigo": {
            "fase": "ajustes" if ajustes_da_semente else "planejar-par",
            "ajustes": dict(ajustes_da_semente) if ajustes_da_semente else None,
            "par": None,
            "proximo_par": dict(semente.get("proximo_par") or {"numero": 1}),
        },
        "specs": [dict(frente) for frente in semente.get("specs") or []],
        "avaliacoes": {},
        "prototipos": {},
        "execucoes": {},
        "historico": [],
        "bloqueios": [],
        "para_o_humano": [],
        "eventos": [],
        "fora_da_dev": {"quando": None, "itens": []},
        "melhorias_pendentes": False,
        "fim": None,
    }


def anotar(estado: Dict[str, Any], texto: str) -> None:
    registrar(texto)
    estado["eventos"].append({"quando": agora_iso(), "texto": texto})
    del estado["eventos"][:-200]


def pedir_ao_humano(estado: Dict[str, Any], texto: str, origem: str) -> None:
    if any(pedido["texto"] == texto for pedido in estado["para_o_humano"]):
        return
    estado["para_o_humano"].append({"quando": agora_iso(), "texto": texto, "origem": origem, "feito": False})


# ---------------------------------------------------------------- as contas do Claude Code


def contas_do_claude() -> Dict[str, Optional[str]]:
    """As contas do Claude Code da configuração (`contas_do_claude`: nome → CLAUDE_CONFIG_DIR, ou null para o padrão);
    sem a chave, só a conta "1", a padrão."""
    contas_configuradas = CONFIGURACAO_ATUAL.get("contas_do_claude") or CONTAS_DO_CLAUDE_PADRAO
    return {str(nome_da_conta): (str(Path(pasta).expanduser()) if pasta else None)
            for nome_da_conta, pasta in contas_configuradas.items()}


def contas_da_torre() -> List[str]:
    """As contas da configuração (`contas_da_torre`), na ordem de uso; sem a chave, todas as de `contas_do_claude`."""
    contas_conhecidas = contas_do_claude()
    contas_configuradas = [str(conta) for conta in CONFIGURACAO_ATUAL.get("contas_da_torre") or list(contas_conhecidas)]
    desconhecidas = [conta for conta in contas_configuradas if conta not in contas_conhecidas]
    if desconhecidas:
        raise ValueError(f"contas_da_torre traz conta fora de contas_do_claude: {desconhecidas}")
    return contas_configuradas


def contas_do_estado(estado: Dict[str, Any]) -> Dict[str, Any]:
    contas = estado.setdefault("contas", {})
    contas.setdefault("em_uso", contas_da_torre()[0])
    contas.setdefault("limitada_ate", {})
    contas.setdefault("contador", 0)
    return contas


def avancar_contador(estado: Dict[str, Any]) -> Dict[str, int]:
    contas = contas_do_estado(estado)
    contas["contador"] += 1
    return {"contador": contas["contador"]}


def prazo_do_limite(texto: str) -> datetime.datetime:
    """Até quando a conta fica no limite: o epoch do aviso, a data do "resets Dec 4 at 9pm", a hora do
    "resets 3pm" ou o padrão da configuração."""
    achado_epoch = PADRAO_LIMITE_EPOCH.search(texto)
    if achado_epoch:
        return datetime.datetime.fromtimestamp(int(achado_epoch.group(1))).astimezone()
    achado_data = PADRAO_LIMITE_DATA.search(texto)
    if achado_data:
        mes = MESES_DO_AVISO.index(achado_data.group(1).lower()) + 1
        dia = int(achado_data.group(2))
        hora = 0
        if achado_data.group(3):
            hora = int(achado_data.group(3)) % 12 + (12 if achado_data.group(5).lower() == "pm" else 0)
        minuto = int(achado_data.group(4)) if achado_data.group(4) else 0
        momento = agora().replace(month=mes, day=dia, hour=hora, minute=minuto, second=0, microsecond=0)
        return momento if momento > agora() else momento.replace(year=momento.year + 1)
    achado_hora = PADRAO_LIMITE_HORA.search(texto)
    if achado_hora:
        hora = int(achado_hora.group(1)) % 12 + (12 if achado_hora.group(3).lower() == "pm" else 0)
        minuto = int(achado_hora.group(2)) if achado_hora.group(2) else 0
        momento = agora().replace(hour=hora, minute=minuto, second=0, microsecond=0)
        return momento if momento > agora() else momento + datetime.timedelta(days=1)
    return agora() + datetime.timedelta(minutes=CONFIGURACAO_ATUAL.get("minutos_conta_no_limite", 60))


def issue_do_chrome_local(acao: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> Optional[str]:
    """A primeira issue que o kickoff cita com o rótulo do Chrome local, ou None."""
    rotulo_do_chrome = configuracao.get("rotulo_chrome_local")
    if not rotulo_do_chrome or "kickoff" not in acao:
        return None
    issues_citadas = sorted(set(re.findall(r"#(\d+)", acao["kickoff"](acao["nome"]))), key=int)
    return next((numero_da_issue for numero_da_issue in issues_citadas
                 if rotulo_do_chrome in retrato["issues_abertas"].get(numero_da_issue, {}).get("rotulos", [])), None)


def segurar_chrome_local(acao: Dict[str, Any], estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> bool:
    """True quando a ação precisa do Chrome local e não abre, sem gastar tentativa.

    A Torre não abre execução com `--chrome`: a issue com o rótulo espera, mesmo na conta do Chrome local."""
    numero_da_issue = issue_do_chrome_local(acao, retrato, configuracao)
    if numero_da_issue is None:
        return False
    pedir_ao_humano(estado, f"a #{numero_da_issue} precisa do Chrome local, e a Torre não abre execução com o Chrome",
                     acao["nome"])
    return True


def conta_disponivel(estado: Dict[str, Any]) -> Optional[str]:
    """A conta em uso; no limite, a seguinte de `contas_da_torre`; None com todas no limite (a Torre espera e avisa).
    Não anda o contador."""
    contas = contas_do_estado(estado)
    contas_permitidas = contas_da_torre()
    conta_em_uso = contas["em_uso"] if contas["em_uso"] in contas_permitidas else contas_permitidas[0]
    for conta in [conta_em_uso] + [outra for outra in contas_permitidas if outra != conta_em_uso]:
        limitada_ate = ler_iso(contas["limitada_ate"].get(conta))
        if limitada_ate is not None and limitada_ate > agora():
            continue
        contas["limitada_ate"].pop(conta, None)
        if conta != conta_em_uso:
            anotar(estado, f"a conta {conta_em_uso} está no limite: a execução vai na conta {conta}")
        contas["em_uso"] = conta
        return conta
    prazos = ", ".join(f"conta {conta} até {contas['limitada_ate'][conta][11:16]}" for conta in contas_permitidas)
    sujeito = "A conta da Torre está" if len(contas_permitidas) == 1 else "Todas as contas da Torre estão"
    pedir_ao_humano(estado, f"{sujeito} no limite do Claude Code ({prazos}): a Torre espera, sem gastar tentativas.", "torre")
    return None


def marcar_limite(estado: Dict[str, Any], conta: str, texto: str) -> None:
    contas = contas_do_estado(estado)
    prazo = prazo_do_limite(texto)
    contas["limitada_ate"][conta] = prazo.isoformat(timespec="seconds")
    anotar(estado, f"a conta {conta} do Claude Code bateu no limite até {prazo.strftime('%d/%m %H:%M')}")


def ambiente_da_conta(conta: str) -> Dict[str, str]:
    ambiente = {**os.environ, "CLAUDE_EFFORT": ESFORCO_DA_EXECUCAO}
    pasta_da_conta = contas_do_claude()[conta]
    if pasta_da_conta:
        ambiente["CLAUDE_CONFIG_DIR"] = pasta_da_conta
    else:
        ambiente.pop("CLAUDE_CONFIG_DIR", None)
    return ambiente


def skill_do_uso(uso_de_ferramenta: Dict[str, Any]) -> Optional[str]:
    """O nome da skill que um `tool_use` da ferramenta Skill pediu, sem barra nem prefixo de plugin."""
    if uso_de_ferramenta.get("name") != "Skill" or not isinstance(uso_de_ferramenta.get("input"), dict):
        return None
    nome = str(uso_de_ferramenta["input"].get("skill") or "").lstrip("/")
    return nome.split(":")[-1] or None


def lentes_que_faltam(execucao: Dict[str, Any], resultado: Optional[Dict[str, Any]]) -> List[str]:
    """As lentes não carregadas por uma execução que diz ter decidido pela recomendação."""
    if not resultado or not resultado.get("decisoes"):
        return []
    carregadas = set(execucao.get("skills_carregadas") or [])
    return [lente for lente in LENTES_DE_DECISAO if lente not in carregadas]


def texto_de_limite(evento: Dict[str, Any], partes: List[Dict[str, Any]]) -> Optional[str]:
    """O texto do limite quando o evento é um `result` de erro ou uma mensagem de erro da API que o cita."""
    if evento.get("type") == "result":
        texto = str(evento.get("result", ""))
        erro = evento.get("is_error") or (evento.get("subtype") or "success") != "success"
        return texto if erro and PADRAO_LIMITE.search(texto) else None
    if evento.get("type") == "assistant" and (evento.get("error") or evento.get("isApiErrorMessage")):
        texto = " ".join(parte.get("text", "") for parte in partes if parte.get("type") == "text") or str(evento.get("error"))
        return texto if evento.get("error") == "rate_limit" or PADRAO_LIMITE.search(texto) else None
    return None


def execucoes_rodando(estado: Dict[str, Any], tipos: set) -> List[Dict[str, Any]]:
    return [execucao for execucao in estado["execucoes"].values()
            if execucao["situacao"] == "rodando" and execucao["tipo"] in tipos]


# ---------------------------------------------------------------- melhorias em teste (M1–M8)


def melhorias_vazias(numero_ciclo: int) -> Dict[str, Any]:
    return {
        "ciclo": numero_ciclo,
        "inicio": agora_iso(),
        "fim": None,
        "M1_filas_paradas": [],
        "M2_varreduras": [],
        "M2_final": None,
        "M3_copias_de_acessos": 0,
        "M3_paradas_por_permissao": [],
        "M4_execucoes_com_busca": 0,
        "M4_duplicatas": [],
        "M5_squash_nao_achado": [],
        "M6_acoes_barradas": [],
        "M7_execucoes_de_wayfinder": 0,
        "M7_bloqueios_ja_resolveu": [],
        "M8_bloqueios_de_watchdog": [],
    }


def carregar_melhorias(estado: Dict[str, Any]) -> Dict[str, Any]:
    melhorias = ler_json(ARQUIVO_MELHORIAS, {"ciclos": {}})
    chave = str(estado["ciclo"])
    if chave not in melhorias["ciclos"]:
        melhorias["ciclos"][chave] = melhorias_vazias(estado["ciclo"])
    return melhorias


def ciclo_das_melhorias(melhorias: Dict[str, Any], estado: Dict[str, Any]) -> Dict[str, Any]:
    return melhorias["ciclos"][str(estado["ciclo"])]


def tabela_das_melhorias(ciclo: Dict[str, Any]) -> str:
    linhas = [
        ("M1", "Orquestrador confere a fonte", len(ciclo["M1_filas_paradas"]), "filas paradas por mais de um ciclo"),
        ("M2", "Nada fora da base", ciclo["M2_final"] if ciclo["M2_final"] is not None else "—", "itens fora da branch base ao fim do ciclo"),
        ("M3", "Worktree nasce com os acessos", len(ciclo["M3_paradas_por_permissao"]), f"paradas por permissão ({ciclo['M3_copias_de_acessos']} cópias)"),
        ("M4", "Buscar antes de criar issue", len(ciclo["M4_duplicatas"]), f"duplicatas suspeitas ({ciclo['M4_execucoes_com_busca']} execuções)"),
        ("M5", "Conferência pelo squash", len(ciclo["M5_squash_nao_achado"]), "\"não achei na base\""),
        ("M6", "Delegações em todo kickoff", len(ciclo["M6_acoes_barradas"]), "ações barradas por autorização"),
        ("M7", "Um ticket por execução", len(ciclo["M7_bloqueios_ja_resolveu"]), f"bloqueios \"já resolveu\" ({ciclo['M7_execucoes_de_wayfinder']} execuções)"),
        ("M8", "Falsos positivos do guarda-bash", len(ciclo["M8_bloqueios_de_watchdog"]), "bloqueios registrados (lista para o relatório)"),
    ]
    texto = ["| # | Melhoria | Medida | O que conta | Passou? |", "|---|---|---|---|---|"]
    for codigo, nome, medida, explicacao in linhas:
        if codigo == "M8":
            veredito = "relatório"
        else:
            veredito = "sim" if medida == 0 else ("—" if medida == "—" else "não")
        texto.append(f"| {codigo} | {nome} | {medida} | {explicacao} | {veredito} |")
    return "\n".join(texto)


# ---------------------------------------------------------------- M2: o que está fora da branch base
# (os nomes internos `fora_da_dev` ficam do estado de antes da skill: "dev" é a branch base da configuração)


def e_ancestral(ancestral: str, descendente: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", ancestral, descendente],
                          cwd=str(RAIZ), capture_output=True).returncode == 0


def igual_em_alguma(caminho: str, remota: str, integracoes: List[str]) -> bool:
    """O arquivo da branch já está, igual, numa integração aberta: está a caminho da branch base."""
    return any(subprocess.run(["git", "diff", "--quiet", integracao, remota, "--", caminho],
                              cwd=str(RAIZ), capture_output=True).returncode == 0 for integracao in integracoes)


def varrer_fora_da_dev(configuracao: Dict[str, Any], retrato: Dict[str, Any], estado: Dict[str, Any]) -> List[Dict[str, Any]]:
    repo = configuracao["repo"]
    limite = time.time() - configuracao["dias_de_branch_para_varrer"] * 86400
    prs = gh_json(["pr", "list", "--repo", repo, "--state", "all", "--limit", "1500",
                   "--json", "headRefName,state"]) or []
    abertas = {pr["headRefName"] for pr in prs if pr["state"] == "OPEN"}
    mescladas = {pr["headRefName"] for pr in prs if pr["state"] == "MERGED"}
    integracoes_abertas = [branch for branch in retrato["branches"]
                           if branch.startswith("integracao/") and branch in abertas]
    integracoes_abertas += [nome for nome in integracoes_acompanhadas(estado) if nome in retrato["branches"]]
    datas = {}
    for linha in rodar(["git", "for-each-ref", "--format=%(refname:short) %(committerdate:unix)", "refs/remotes/origin/"]).splitlines():
        partes = linha.split(" ")
        if len(partes) == 2:
            datas[partes[0].replace("origin/", "", 1)] = int(partes[1])
    itens = []
    for branch in sorted(retrato["branches"]):
        if not branch.startswith(("research/", "chore/", "issue/")):
            continue
        if datas.get(branch, 0) < limite or branch in abertas or branch.startswith("chore/torre-autonoma"):
            continue
        if estado.get("fora_da_dev_tratadas", {}).get(branch) == retrato["branches"][branch]:
            continue
        remota = f"origin/{branch}"
        if any(e_ancestral(remota, f"origin/{integracao}") for integracao in set(integracoes_abertas)):
            continue
        if branch.startswith("issue/"):
            numero = re.match(r"issue/(\d+)", branch)
            if not numero or numero.group(1) not in retrato["issues_abertas"] or branch in mescladas:
                continue
            if any(numero_fila == int(numero.group(1)) for fila in (estado["codigo"].get("par") or {}).get("filas", []) for numero_fila in fila["issues"]):
                continue
        base = rodar(["git", "merge-base", f"origin/{branch_base()}", remota], tolerante=True).strip()
        if not base:
            continue
        mudados = [caminho for caminho in rodar(["git", "diff", "--name-only", "--diff-filter=AM", base, remota], tolerante=True).splitlines() if caminho]
        if not mudados:
            continue
        ausentes = [caminho for caminho in mudados
                    if subprocess.run(["git", "cat-file", "-e", f"origin/{branch_base()}:{caminho}"], cwd=str(RAIZ), capture_output=True).returncode != 0]
        diferentes = []
        if branch not in mescladas:
            diferentes = [caminho for caminho in rodar(["git", "diff", "--name-only", f"origin/{branch_base()}", remota, "--"] + mudados, tolerante=True).splitlines() if caminho and caminho not in ausentes]
        integracoes_vivas = [f"origin/{integracao}" for integracao in set(integracoes_abertas)]
        ausentes = [caminho for caminho in ausentes if not igual_em_alguma(caminho, remota, integracoes_vivas)]
        diferentes = [caminho for caminho in diferentes if not igual_em_alguma(caminho, remota, integracoes_vivas)]
        if ausentes or diferentes:
            itens.append({"branch": branch, "so_na_branch": ausentes, "diferentes_da_dev": diferentes,
                          "pesquisa_so_na_branch": [caminho for caminho in ausentes if caminho.startswith("docs/research/")]})
    return itens


# ---------------------------------------------------------------- kickoffs (M4, M5, M6 dentro)


def bloco_headless(nome_execucao: str) -> str:
    resultado = PASTA_RESULTADOS / f"{nome_execucao}.json"
    return f"""## Como esta execução roda
Você roda headless (`claude -p`), aberta pelo `{CAMINHO_DO_SCRIPT}`, a Torre autônoma. Não há humano no chat nem turno seguinte:
- não termine a resposta enquanto houver trabalho; a execução acaba quando você responde pela última vez;
- rode subagentes **em primeiro plano** (sem `run_in_background`) e espere cada um; não use `/loop`, `ScheduleWakeup`, `CronCreate`, `start_session`, `SendMessage` à Torre nem Monitor de espera;
- pergunta ou folha de decisão: decida você, pela delegação abaixo, e registre na issue;
- se o `vigia-prompt` pedir `/nova-sessao` (smart zone), grave o estado da rodada no git e na issue, grave o resultado com `"resultado": "smart-zone"` e termine: a Torre abre a continuação;
- bloqueio de watchdog é informação, não obstáculo: leia o motivo, siga a rota que ele indica e **nunca** tente o mesmo efeito por outro caminho (AGENTS.md, regra 21). Anote o bloqueio no resultado.

**Antes de terminar**, grave `{resultado}` (caminho absoluto, fora da worktree) com:
`{{"resultado": "<valor pedido abaixo>", "resumo": "<3 linhas>", "issues_criadas": [<números>], "precisa_do_humano": ["<o que só ele faz, com a issue>"], "bloqueios": ["<watchdog: comando>"], "decisoes": [<números das issues em que você decidiu algo pela recomendação>], "detalhe": {{}}}}`
Com `decisoes` não vazio, a Torre confere no seu stream que as quatro lentes (`{"`, `".join(LENTES_DE_DECISAO)}`) foram carregadas pela ferramenta Skill; sem elas, a execução conta como falha.
"""


def entre_parenteses(texto: str) -> str:
    """` (<texto>)`, ou vazio sem texto."""
    return f" ({texto})" if texto else ""


def frase(texto: str) -> str:
    """` <texto>`, ou vazio sem texto: a frase opcional que entra no meio de um parágrafo."""
    return f" {texto}" if texto else ""


def bloco_delegacoes() -> str:
    base = branch_base()
    return f"""## Delegações do {humano()} (valem nesta execução, não se pergunta de novo)
- **Decidir pela recomendação, sempre pelas quatro lentes (obrigatório).** Antes da primeira decisão, carregue pela ferramenta Skill as quatro: `/human-architect-mindset`, `/domain-modeling`, `/ceo-advisor` e `/cto-advisor`, e passe cada decisão por todas. No comentário da decisão na issue, a seção `## Lentes` traz uma linha por lente com o que ela pesou (sem a linha, a decisão não vale). Liste em `decisoes` do resultado cada issue em que decidiu.{frase(texto_do_projeto("direcao_visual"))} Cada decisão vai à issue num comentário com `## Fontes` (regra 2), e você segue sem esperar humano.
- **Confira o que já está decidido**{entre_parenteses(texto_do_projeto("doc_torre_decide"))}. Antes de decidir, leia cada ADR, decisão de ticket e item de spec do assunto e ponha no comentário a seção `## Decisões conferidas`: por item, o trecho citado, o link e `concorda` ou `exige alteração`. Sem a seção, a decisão não vale. Conflito entre ADRs, ou entre regra e spec, você decide; o que exige alteração atualiza o documento contraditório no mesmo trabalho (a emenda da ADR vai na PR da issue; sem PR, numa branch `chore/torre-<execução>` empurrada, que entra na próxima fila de ajustes). A `/cpo-advisor` entra quando a pergunta é de produto e ela ajuda; não é uma das quatro obrigatórias.
- **Risco novo:** {texto_do_projeto("delegacao_de_risco")}
- **Merge na `{base}`:** você faz, pelo `{comando_integrar()}`, **sem prova no sandbox** e sem perguntar.
- **Subagentes:** cada issue de fila roda em subagente (implementador, revisor, conferente), sem sessão filha.
- **Nada se perde:** todo trabalho termina mergeado na `{base}` ou numa branch empurrada que a Torre leva à próxima fila de ajustes.
- **Ficam com o {humano()}** (não faça; ponha em `precisa_do_humano`): {texto_do_projeto("ficam_com_o_humano")}. O simulador é seu. Decisão de produto e conflito de ADR são seus.
"""


def bloco_squash() -> str:
    base = branch_base()
    return f"""## Conferência pelo squash (uma fonte só)
O merge na `{base}` é squash: a integração nunca vira ancestral da `{base}`, e `git branch --contains` mente.
- Issue já na integração: `git log --first-parent origin/{base}..origin/integracao/<nome>` (o merge da issue aparece ali).
- Integração na `{base}`: `gh pr view <n> --repo {repo()} --json state,baseRefName` dá `MERGED {base}`.
- Issue fechada: `gh issue view <n> --repo {repo()} --json state`.
- O GitHub fecha no máximo 10 issues por PR com `Closes`: confira e feche à mão as que sobrarem.
"""


def bloco_fonte_nao_aviso() -> str:
    return """## A fonte, não o aviso
O aviso de fim de subagente ou de sessão às vezes não chega. Depois de cada passo, confira pela fonte (branch, `git log`, `gh pr view`, `gh issue view`) e siga. Nunca fique parado esperando aviso com uma issue já aprovada.
"""


def bloco_buscar_antes(termos: str) -> str:
    hoje = agora().strftime("%Y-%m-%d")
    return f"""## Buscar antes de criar issue
Antes de **todo** `gh issue create`, rode `gh issue list --repo {repo()} --state all --search "<termo> created:>={hoje}"` com o termo principal do título ({termos}) e também sem a data. Se achar uma igual ou quase igual, **não crie**: relate no resultado e use a que existe.
"""


def rota_dos_comandos_pesados() -> str:
    """Por onde passa o comando pesado: a trava e o script do projeto, ou a trava do método (`rodar pesado`)."""
    trava = CONFIGURACAO_ATUAL.get("trava_dos_comandos_pesados")
    comando_com_trava = CONFIGURACAO_ATUAL.get("comando_com_trava")
    if trava and comando_com_trava:
        return f"passa pela `{trava}`, com o bloco da trava da skill `/orquestrar-issues` ou pelo `{comando_com_trava} <comando>`"
    if trava:
        return f"passa pela `{trava}`, com o bloco da trava da skill `/orquestrar-issues`"
    if comando_com_trava:
        return f"passa pelo `{comando_com_trava} <comando>`"
    return "passa pelo `sh .claude/watchdogs/rodar pesado \"<comando>\"` (a trava do método: um por vez no projeto)"


def bloco_trava() -> str:
    ci_local = comando_ci_local()
    doc_dos_comandos_pesados = texto_do_projeto("doc_comandos_pesados")
    if ci_local:
        sobre_o_ci = f" O `{ci_local}` roda na própria vaga, um por vez{entre_parenteses(doc_dos_comandos_pesados)}."
    else:
        sobre_o_ci = frase(f"Detalhe em {doc_dos_comandos_pesados}." if doc_dos_comandos_pesados else "")
    return f"""## Comandos pesados
Todo comando pesado ({texto_do_projeto("exemplos_de_comando_pesado")}, `preparar-worktree.sh`) {rota_dos_comandos_pesados()}.{sobre_o_ci} A worktree nasce sem {texto_do_projeto("worktree_nasce_sem")}: antes do primeiro type-check ou teste, `sh {CONFIGURACAO_ATUAL.get("comando_preparar_worktree") or VALORES_PADRAO["comando_preparar_worktree"]} <projetos>`; nunca {texto_do_projeto("nunca_no_preparo")}.
"""


def bloco_leitura() -> str:
    doc_dos_comandos_pesados = texto_do_projeto("doc_comandos_pesados")
    comandos_pesados = f", os comandos pesados em {doc_dos_comandos_pesados}" if doc_dos_comandos_pesados else ""
    return f"""## Leia primeiro
- `AGENTS.md` (regras duras e *Exceções*), `CLAUDE.md` da raiz e, antes de mexer num subprojeto, o `CLAUDE.md` dele pela ferramenta Read.
- O ciclo do lote em {texto_do_projeto("doc_ciclo_do_lote")}{comandos_pesados} e `docs/agents/watchdogs.md`.
- Antes de abrir código: `sh .claude/watchdogs/rodar contexto <nome>`, um nome por consulta (regra 23).
"""


def cabecalho(skills: List[str], titulo: str) -> str:
    """O começo de todo kickoff. As quatro lentes não entram no carregamento inicial: só antes da primeira decisão."""
    lentes = ", ".join(f"/{lente}" for lente in LENTES_DE_DECISAO)
    lista = ", ".join(f"/{skill}" for skill in skills)
    abertura = f"Invoque as skills {lista} e execute a tarefa abaixo." if skills else "Execute a tarefa abaixo."
    return f"""{abertura} O planejamento já foi feito e validado: não re-planejar, não reabrir decisões.
Não carregue as quatro lentes ({lentes}) no começo: carregue as quatro pela ferramenta Skill logo antes da primeira decisão. Sem decisão a tomar, não as carregue, salvo a que a tarefa pedir pelo nome.

# {titulo}
Mensagem gerada em {agora().strftime('%Y-%m-%d %H:%M')} pela Torre autônoma, no repo `{repo()}`. A execução roda numa worktree própria, criada pela Torre em modo destacado a partir da `origin/{branch_base()}`; o checkout principal é `{RAIZ}` e você não escreve nele.
"""


def retomada(tentativa: int, continuacao: int, por_limite: bool = False) -> str:
    if tentativa <= 1 and continuacao == 0 and not por_limite:
        return ""
    return """
## Retomada
Esta é uma **retomada**: uma execução anterior desta mesma tarefa parou (sem saída por 45 min, terminou sem concluir, passou a rodada na smart zone ou a conta do Claude Code bateu no limite de uso). Antes de qualquer escrita, confira pela fonte o que já está feito: branches, `git log`, PRs, comentários e estado das issues, e o `.claude/orquestracao/*.json` da worktree se houver. Continue de onde parou; não refaça o que já está no git ou no GitHub. Decisão da execução anterior sem as seções `## Lentes` e `## Decisões conferidas` no comentário não vale: carregue as quatro lentes, refaça a decisão por elas e acrescente as seções.
"""


def bloco_branches_a_continuar(issues_da_fila: List[int]) -> str:
    """As issues da fila que continuam de uma branch empurrada antes (`branches_a_continuar` da configuração), ou vazio."""
    branches = CONFIGURACAO_ATUAL.get("branches_a_continuar") or {}
    linhas = [f"   - #{numero}: `{branches[str(numero)]['branch']}`. {branches[str(numero)].get('nota', '')}".rstrip()
              for numero in issues_da_fila if str(numero) in branches]
    if not linhas:
        return ""
    return ("\n- **Continuar das branches empurradas**: estas issues já têm diff, contrato, adendos e pareceres. "
            "A branch da issue é a de baixo: o implementador continua nela, sem recomeçar, e traz a `integracao/<fila>` para ela "
            "por merge (nunca rebase nem push forçado). Antes do primeiro ciclo, leia nos comentários da issue o contrato, os "
            "adendos, a devolução e o *Agent Brief* que veio depois dela.\n" + "\n".join(linhas))


def arquivos_compartilhados_no_par() -> str:
    """Os arquivos que as duas filas do par podem tocar (`textos_do_projeto.arquivos_compartilhados_no_par`), ou vazio."""
    return texto_do_projeto("arquivos_compartilhados_no_par")


def kickoff_fila(fila: Dict[str, Any], par: Dict[str, Any], nome_execucao: str) -> str:
    base = branch_base()
    ci_local = comando_ci_local()
    outra = [outra_fila["nome"] for outra_fila in par["filas"] if outra_fila["nome"] != fila["nome"]]
    ordem = "\n".join(f"{posicao + 1}. #{numero}" for posicao, numero in enumerate(fila["issues"]))
    faixa = fila.get("faixa_rk") or f"o próximo número livre de `docs/riscos.md` na `origin/{base}`"
    continuadas = bloco_branches_a_continuar(fila["issues"])
    if ci_local:
        partida = (f"- O lote desta fila partiu de uma `{base}` verde: a última PR `integracao/ajustes-*` está `MERGED {base}` com o "
                   f"relatório do `{ci_local}` comentado. Os pares anteriores do mesmo lote entraram sem o CI local: falha que eles "
                   f"deixaram na `{base}` e que esta fila não causou fica para a fila de ajustes do fim do lote.")
        sem_ci = f" Sem `{ci_local}`: ele fica para a fila de ajustes do fim do lote."
    else:
        partida = (f"- O projeto não configurou CI local para a Torre: a fila de ajustes do fim do lote confere a `{base}`. Falha que "
                   f"os pares anteriores do mesmo lote deixaram na `{base}` e que esta fila não causou fica para ela.")
        sem_ci = f" A conferência da `{base}` fica para a fila de ajustes do fim do lote."
    compartilhados = arquivos_compartilhados_no_par()
    sobre_os_compartilhados = (f" Só {compartilhados} podem ser tocados pelas duas"
                               f"{'; ' + texto_do_projeto('quem_junta_os_compartilhados') if texto_do_projeto('quem_junta_os_compartilhados') else ''}."
                               if compartilhados else "")
    etapa_antes_do_codigo = texto_do_projeto("etapa_antes_do_codigo")
    linha_antes_do_codigo = f"- {etapa_antes_do_codigo}\n" if etapa_antes_do_codigo else ""
    return cabecalho(["orquestrar-issues", "pr"], f"Par {par['numero']}: fila `{fila['nome']}` ({fila.get('lado', '')})") + f"""
## Pré-voo
{partida}
- As issues abaixo seguem abertas e `ready-for-agent`.
- `git ls-remote --heads origin integracao/{fila['nome']}`: vazio numa execução nova; numa retomada, é a sua.
Se uma premissa falhar, não escreva nada: grave o resultado `"premissa-falsa"` com o estado encontrado.

## Tarefa
Implementar, revisar e conferir pelo `/orquestrar-issues`, uma issue por vez, nesta ordem:
{ordem}

{linha_antes_do_codigo}- Branch de integração: `integracao/{fila['nome']}`, criada por você a partir da `origin/{base}` atualizada.
- Faixa de riscos novos desta fila: {faixa}.
- A outra fila do par ({', '.join(outra) or 'nenhuma'}) roda ao mesmo tempo, na integração dela, sem arquivo em comum.{sobre_os_compartilhados}
- Notas do planejamento: {fila.get('notas', '—')}{continuadas}

## Fim
1. PR `integracao/{fila['nome']}` → `{base}`, título em Conventional Commits, corpo pela `/pr`, `Closes` de cada issue.
2. Merge direto na `{base}` com `{comando_integrar()} <pr> --sem-ci` ({texto_do_projeto("doc_regra_do_lote")}).{sem_ci}
3. Confira pela fonte: PR `MERGED {base}` e cada issue `CLOSED`.
4. Resultado: `"fila-mesclada"` com `"detalhe": {{"pr": <n>, "issues_fechadas": [...], "devolvidas": [...]}}`. Issue devolvida (pela regra do passo 3 da `/orquestrar-issues`) volta para `needs-triage` com o motivo, e a fila segue.
""" + bloco_fonte_nao_aviso() + bloco_squash() + bloco_delegacoes() + bloco_trava() + bloco_leitura() + bloco_headless(nome_execucao)


def bloco_ambiente_do_ci_local() -> str:
    """As variáveis do CI local que a configuração pede na fila de ajustes (`ambiente_do_ci_local_nos_ajustes`). Sem a
    chave, ou sem `comando_ci_local`, nada."""
    variaveis_do_ci_local = CONFIGURACAO_ATUAL.get("ambiente_do_ci_local_nos_ajustes") or {}
    ci_local = comando_ci_local()
    if not variaveis_do_ci_local or not ci_local:
        return ""
    prefixo = " ".join(f"{nome_da_variavel}={valor}" for nome_da_variavel, valor in variaveis_do_ci_local.items())
    return f"""
## Medida do CI local nesta fila
Rode **toda** rodada do `{ci_local}` desta fila (completas e recortadas) com `{prefixo}` na frente do comando. Na PR, junte para cada rodada o tempo total do relatório e o pico de memória do `memoria-<pr>.tsv` da pasta dela; uma rodada que caiu por memória (contêiner morto, `137`) se anota com a linha do log e se refaz sem essas variáveis.
"""


def workflows_a_conferir() -> str:
    """A frase que manda conferir os workflows do GitHub depois do merge dos ajustes, ou vazio sem a chave."""
    workflows = CONFIGURACAO_ATUAL.get("workflows_a_conferir_depois_dos_ajustes") or []
    if not workflows:
        return ""
    nomes = [f"o `{nome_do_workflow}`" for nome_do_workflow in workflows]
    lista = nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]
    verbo = "saiu verde" if len(nomes) == 1 else "saíram verdes"
    return (f" Depois confira que {lista} da `{branch_base()}` {verbo} no GitHub; se vermelhos, corrija numa rodada nova "
            "desta fila.")


def kickoff_ajustes(ajustes: Dict[str, Any], fora_da_dev: List[Dict[str, Any]], nome_execucao: str) -> str:
    base = branch_base()
    ci_local = comando_ci_local()
    filas = ajustes.get("filas_do_lote") or ajustes.get("filas_do_par") or []
    prs = ", ".join(f"`integracao/{nome}`" for nome in filas) or "nenhuma (fila de sobras)"
    if fora_da_dev:
        linhas_fora = "\n".join(
            f"   - `{item['branch']}`: só na branch {', '.join(item['so_na_branch'][:8]) or '—'}; diferente da {base} {', '.join(item['diferentes_da_dev'][:8]) or '—'}"
            for item in fora_da_dev
        )
    else:
        linhas_fora = "   - nada, pela varredura da Torre; confira de novo."
    issues_da_fila = ajustes.get("issues") or []
    if issues_da_fila:
        lista_das_issues = "\n".join(f"   - #{numero_da_issue}" for numero_da_issue in issues_da_fila)
        bloco_das_issues = f"""
2b. **As issues desta fila** (o {humano()} decidiu que rodam numa fila de ajustes, sozinhas):
{lista_das_issues}
   Leia o corpo de cada uma e confira item a item, pela `{base}` de hoje, o que ainda vale. Faça o que falta com um commit por item; o que não vale mais, anote na PR com o motivo. No merge (passo 6), feche cada uma com `--fechar <n>`, e liste-as em `"fechadas"` no resultado."""
        fechar = " " + " ".join(f"--fechar {numero_da_issue}" for numero_da_issue in issues_da_fila)
    else:
        bloco_das_issues, fechar = "", ""
    risco_novo = f"Risco novo: {texto_do_projeto('delegacao_de_risco')}"
    if ci_local:
        objetivo = (f"Deixar a `{base}` verde no `{ci_local}`, com o relatório comentado na PR da fila, depois de trazer para dentro "
                    f"dela o trabalho que ficou fora ({texto_do_projeto('doc_ciclo_do_lote')}).")
        rodadas = f"""3. **Primeira rodada sem corrigir nada:** `{ci_local}` com os logs guardados em `.scratch/{ajustes['nome']}/` da worktree. Liste cada erro com o job, o arquivo e a causa provável, inclusive os "não reproduzível".
4. **Correção por causa:** um commit por causa (`fix(<projeto>): …`); `/diagnose` para a falha que não se explica sozinha. {risco_novo}{frase(texto_do_projeto("ci_local_rodada_recortada"))}
5. **Última rodada** verde sobre o commit final. PR `integracao/{ajustes['nome']}` → `{base}`, título `fix: fila de ajustes {ajustes['nome']} — {base} verde`, corpo pela `/pr`; relatório com `{comando_integrar()} <pr> --relatorio <arquivo>`.
6. **Merge** pelo `{comando_integrar()} <pr>{fechar}`, com o CI verde, sem perguntar sobre sandbox.{workflows_a_conferir()}"""
    else:
        objetivo = (f"Trazer para dentro da `{base}` o trabalho que ficou fora e deixá-la com os testes do projeto verdes "
                    f"({texto_do_projeto('doc_ciclo_do_lote')}). O projeto não configurou CI local para a Torre "
                    "(`comando_ci_local`): diga isso na PR, no lugar do relatório do CI.")
        rodadas = f"""3. **Primeira rodada sem corrigir nada:** os testes e o type-check dos projetos que o lote tocou, pela rota dos comandos pesados abaixo, com os logs guardados em `.scratch/{ajustes['nome']}/` da worktree. Liste cada erro com o arquivo e a causa provável.
4. **Correção por causa:** um commit por causa (`fix(<projeto>): …`); `/diagnose` para a falha que não se explica sozinha. {risco_novo}
5. **Última rodada** verde sobre o commit final. PR `integracao/{ajustes['nome']}` → `{base}`, título `fix: fila de ajustes {ajustes['nome']} — {base} verde`, corpo pela `/pr`, com a linha "CI local: não configurado na Torre".
6. **Merge** pelo `{comando_integrar()} <pr>{fechar}`, sem perguntar sobre sandbox.{workflows_a_conferir()}"""
    return cabecalho(["orquestrar-issues", "diagnose", "pr"], f"Fila de ajustes `{ajustes['nome']}`") + bloco_ambiente_do_ci_local() + f"""
## Pré-voo
- As integrações do lote estão na `{base}` por squash: {prs}. Confira cada uma por `gh pr view` (`MERGED {base}`).
- `git ls-remote --heads origin 'integracao/{ajustes['nome']}'` vem vazio (numa retomada, é a sua).
- Nenhuma outra fila de código está aberta: a fila de ajustes roda sozinha.
Se uma premissa falhar, não escreva nada: grave `"premissa-falsa"` com o estado encontrado.

## Tarefa
{objetivo}

1. Branch `integracao/{ajustes['nome']}` a partir da `origin/{base}` atualizada.
2. **Trazer o que está fora da `{base}`** (varredura da Torre, M2):
{linhas_fora}
   Pesquisa (`docs/research/*.md`) entra sem mudar o texto, num commit `docs(research): …`. Para cada `chore/*` ou `issue/*`: o que já está na `{base}`, anote na PR e não traga; o que falta e ainda vale, traga com um commit por branch; o que não vale mais, anote o motivo na PR. Issue aberta com trabalho só em branch e sem fila: anote e devolva para `needs-triage`.{bloco_das_issues}
{rodadas}
7. Resultado: `"fila-mesclada"` com `"detalhe": {{"pr": <n>, "trazidas": [...], "anotadas": [...]}}`.
""" + bloco_squash() + bloco_delegacoes() + bloco_trava() + bloco_leitura() + bloco_headless(nome_execucao)


def lados_do_par() -> List[Dict[str, str]]:
    """Os lados em que o planejador divide as candidatas (`lados_do_par`: nome e pastas de cada um), ou vazio."""
    return [lado for lado in CONFIGURACAO_ATUAL.get("lados_do_par") or [] if isinstance(lado, dict) and lado.get("nome")]


def lados_da_semente(semente: Optional[Dict[str, Any]], numero_par: int) -> List[Tuple[str, Any]]:
    """O ponto de partida que a semente traz para este par: cada lado com as issues dele, na ordem da semente."""
    if not semente or semente.get("numero") != numero_par:
        return []
    return [(nome_do_lado, issues) for nome_do_lado, issues in semente.items() if nome_do_lado != "numero" and isinstance(issues, list)]


def kickoff_planejar_par(numero_par: int, candidatas: List[Dict[str, Any]], semente: Optional[Dict[str, Any]], nome_execucao: str,
                         lote: Optional[Dict[str, Any]] = None) -> str:
    base = branch_base()
    regra_do_lote = texto_do_projeto("doc_regra_do_lote")
    lista = "\n".join(f"- #{issue['numero']} — {issue['titulo']}" for issue in candidatas)
    if lote:
        sobre_o_lote = (f"Este par é do **lote {lote['numero']}** ({lote['issues']}; pares já na `{base}`: {lote['pares'] or 'nenhum'}). "
                        "As candidatas acima são as do lote que faltam: issue fora da lista fica para o lote seguinte, mesmo que já esteja "
                        "`ready-for-agent`. Entre os pares do lote não há fila de ajustes; o CI local roda uma vez, quando a última fila do lote "
                        f"entra na `{base}` ({regra_do_lote}). Candidata que fica de fora deste par por bloqueio ou conflito volta no "
                        "próximo par do lote. Se nenhuma das candidatas cabe num par, grave o plano com `\"filas\": []` e todas em `fora`: "
                        "o lote acaba aqui.")
    else:
        sobre_o_lote = ""

    lados = lados_do_par()
    nomes_dos_lados = [lado["nome"] for lado in lados[:2]] if len(lados) >= 2 else ["a", "b"]
    ponto_de_partida = lados_da_semente(semente, numero_par)
    if ponto_de_partida:
        partida = ", ".join(f"{nome_do_lado} {issues}" for nome_do_lado, issues in ponto_de_partida)
        sugestao = f"Ponto de partida já decidido pela Torre anterior: {partida}, nessa ordem. Só estas issues entram neste par; as outras candidatas ficam para o par seguinte. Confirme que não há arquivo, contrato ou migração em comum entre os dois lados; se houver, mova a issue para o lado que já a toca ou para fora do par. Issue já fechada sai da lista."
    elif len(lados) >= 2:
        descricao_dos_lados = " e ".join(f"{lado['nome']} ({lado.get('pastas', '')})" for lado in lados[:2])
        sugestao = f"Divida as candidatas em dois lados: {descricao_dos_lados}. Ordene cada lado do menor risco ao maior, com quem toca arquivo das outras por último."
    else:
        sugestao = "Divida as candidatas em duas filas sem arquivo em comum. Ordene cada fila do menor risco ao maior, com quem toca arquivo das outras por último."
    compartilhados = arquivos_compartilhados_no_par()
    excecao_da_regra = f"{compartilhados} são a exceção" if compartilhados else "não há exceção"
    excecao_na_busca = (f"A exceção não muda: só {compartilhados} se dividem entre as filas, e o bloqueador segue antes, na mesma fila."
                        if compartilhados else "Nenhum arquivo se divide entre as filas, e o bloqueador segue antes, na mesma fila.")
    divisao_obvia = f"não só {nomes_dos_lados[0]} × {nomes_dos_lados[1]}" if len(lados) >= 2 else "não só a primeira que aparecer"
    arquivo_par = PASTA_PARES / f"par-{numero_par}.json"
    primeiro_lado, segundo_lado = nomes_dos_lados
    return cabecalho([], f"Planejar o par {numero_par}") + f"""
## Tarefa
Montar as duas filas do par {numero_par}, **sem implementar nada**. Candidatas (`ready-for-agent`, fora das exclusões):
{lista}

{sobre_o_lote}

{sugestao}

Para cada issue, leia o corpo e o contrato (se houver) e liste os arquivos que ela deve tocar (`sh .claude/watchdogs/rodar contexto #<n>` ajuda). Regra do par: as duas filas não têm arquivo, contrato ou migração em comum ({regra_do_lote}); {excecao_da_regra}. Issue com bloqueio nativo aberto (`gh api repos/{repo()}/issues/<n>` → `issue_dependencies_summary.blocked_by`) só entra se o bloqueador estiver antes dela na mesma fila; senão fica de fora. Issue que pede decisão antes de código, ou que conflita com as duas filas, fica de fora com o motivo. Prefira fatias de um mesmo spec numa fila só, em ordem de dependência. Reserve uma faixa de dez riscos por fila, a partir do primeiro `RK<n>` livre em `git show origin/{base}:docs/riscos.md`.

Antes de gravar um plano com uma fila só, procure a segunda fila entre as candidatas do lote: tente qualquer divisão sem arquivo, contrato ou migração em comum, {divisao_obvia} (vale também com o ponto de partida acima, quando só um lado vier preenchido; não vale para o plano que acaba o lote, com `"filas": []`, que não tem candidata a buscar). {excecao_na_busca} Se, depois da busca, o plano ficar com uma fila só, acrescente a ele `"segunda_fila_vazia": [{{"issue": <n>, "impedimento": "arquivo|contrato|migração|bloqueio", "qual": "<o arquivo ou o número do bloqueador>"}}]`, uma entrada por candidata que não coube na segunda fila. Com duas filas o campo não existe.

Grave `{arquivo_par}` com:
`{{"numero": {numero_par}, "filas": [{{"nome": "fila-<letra>-{primeiro_lado}", "lado": "{primeiro_lado}", "issues": [<em ordem>], "faixa_rk": "RKa–RKb", "notas": "..."}}, {{"nome": "fila-<letra>-{segundo_lado}", "lado": "{segundo_lado}", "issues": [...], "faixa_rk": "...", "notas": "..."}}], "fora": [{{"issue": <n>, "motivo": "..."}}], "arquivos_em_comum": "nenhum | lista"}}`
Use nomes de fila novos (confira `git ls-remote --heads origin 'integracao/*'`). Um lado vazio pode sair da lista. Resultado: `"par-planejado"`.
""" + bloco_delegacoes() + bloco_leitura() + bloco_headless(nome_execucao)


def origem_da_frente(frente: Dict[str, Any]) -> str:
    """De onde a frente de spec nasceu: o mapa no destino ou a issue que a triagem devolveu pedindo o `/to-spec`."""
    return f"da issue #{frente['mapa']}" if frente.get("origem") == "issue" else f"do mapa #{frente['mapa']}"


def kickoff_spec(frente: Dict[str, Any], nome_execucao: str) -> str:
    branch_docs = f"chore/torre-{nome_execucao}"
    if frente["etapa"] == "to-spec":
        if frente.get("origem") == "issue":
            pedido = (f"A issue #{frente['mapa']} tem as decisões fechadas e a triagem pediu o `/to-spec` dela. Rode o `/to-spec`: "
                      "o spec pode ser a própria issue (troque `needs-info` por `spec`) ou uma issue nova com o rótulo `spec`.")
        else:
            pedido = f"O mapa #{frente['mapa']} chegou ao destino. Rode o `/to-spec` dele (Regra 0: mapa no destino vira spec)."
        corpo = f"""## Tarefa
{pedido}
- Nota da Torre: {frente.get('nota', '—')}
- Logo depois de publicar, troque `ready-for-agent` por `spec` na issue do spec (AGENTS.md, *A rota*).
- Verbete do `GLOSSARY.md` e emenda de ADR que o spec leva: escreva pelo `/domain-modeling` numa branch `{branch_docs}` a partir da `origin/{branch_base()}`, com commit `docs(...)` e `git push origin {branch_docs}`. Não abra PR: a Torre leva a branch à próxima fila de ajustes (M2).
- Não rode o `/to-tickets` aqui: a Torre abre outra execução para ele.
Resultado: `"spec-publicado"` com `"detalhe": {{"spec": <número da issue do spec>, "branch_docs": "{branch_docs} ou null"}}`."""
    else:
        corpo = f"""## Tarefa
Rode o `/to-tickets` do spec #{frente['spec']} ({origem_da_frente(frente)}): fatias verticais com bloqueios nativos, cada uma `ready-for-agent` só depois da definição de pronto (`docs/agents/caminho-ate-ready-for-agent.md`).
- Nota da Torre: {frente.get('nota', '—')}
- Fatia que depende de decisão em aberto (issue bloqueada por outra do {humano()}) nasce com o bloqueio nativo e sem `ready-for-agent`.
- Antes de publicar, a tabela história × fatia e a conferência do spec com as fatias juntas (`/to-tickets`, passo 4). Ponha a tabela num comentário do spec. Contradição e pergunta de produto, você decide pelas delegações.
Resultado: `"tickets-publicados"` com `"detalhe": {{"tickets": [<números>], "bloqueadas": [<números>], "cobertura": {{"historias": <n>, "sem_dona": [<histórias sem fatia>]}}}}`."""
    skills = ["to-spec" if frente["etapa"] == "to-spec" else "to-tickets"]
    return cabecalho(skills, f"{frente['etapa']} {origem_da_frente(frente)}") + "\n" + corpo + "\n\n" + \
        bloco_buscar_antes("o nome da fatia ou do spec") + bloco_delegacoes() + bloco_leitura() + bloco_headless(nome_execucao)


def kickoff_triagem(issues: List[Dict[str, Any]], nome_execucao: str) -> str:
    lista = "\n".join(f"- #{issue['numero']} — {issue['titulo']}" for issue in issues)
    return cabecalho(["triage"], "Triagem das issues sem rótulo") + f"""
## Tarefa
Passe pelo `/triage` cada issue abaixo e deixe cada uma com um rótulo de triagem (`ready-for-agent`, `ready-for-human`, `needs-info`, `wontfix`) ou fechada como duplicata, com o motivo e as `## Fontes` num comentário:
{lista}

- `ready-for-agent` só depois da definição de pronto (`docs/agents/caminho-ate-ready-for-agent.md`).
- `ready-for-agent` segue *Slices of this repo* da `/to-tickets`: critérios numerados e contexto técnico no corpo da issue, teto de 400 linhas estimadas, e a issue de preparação quando o trecho passa dele.
- Ideia grande demais para uma fatia: não abra mapa aqui; anote no resultado em `"detalhe": {{"pedem_mapa": [...]}}`.
- Issue com as decisões fechadas que só pede o `/to-spec` → `/to-tickets` (o spec ainda não existe): não escreva o spec aqui; deixe-a com `needs-info` e ponha o número em `"detalhe": {{"pedem_spec": [<n>]}}`. A Torre abre o `/to-spec` dela numa execução própria.
- Duplicata de issue ou mapa existente: feche apontando a existente.
Resultado: `"triagem-feita"` com `"detalhe": {{"rotuladas": {{"<n>": "<rótulo>"}}, "pedem_spec": [<n>]}}`.
""" + bloco_buscar_antes("o assunto da issue") + bloco_delegacoes() + bloco_leitura() + bloco_headless(nome_execucao)


def kickoff_avaliar(issue: Dict[str, Any], nome_execucao: str) -> str:
    tipo = "mapa" if "wayfinder:map" in issue["rotulos"] else ("spec" if "spec" in issue["rotulos"] else "ticket de grilling")
    return cabecalho(["wayfinder", "grilling"],
                     f"Avaliar o {tipo} #{issue['numero']}") + f"""
## Tarefa
Avalie o {tipo} #{issue['numero']} — {issue['titulo']}. Uma execução resolve **no máximo um** ticket de decisão (AGENTS.md, regra 5; o watchdog barra o segundo).
- **Mapa:** leia *Decisions so far*, a névoa e os tickets abertos com os bloqueios (`issue_dependencies_summary`). Se houver ticket da fronteira sem bloqueio aberto e que não dependa do {humano()}, reivindique (`gh issue edit <n> --add-assignee @me`, primeira escrita), carregue as quatro lentes, resolva pela recomendação por elas, como manda a delegação, escreva o comentário com a resposta e as `## Fontes`, feche e ponha o ponteiro em *Decisions so far* (regra 7). Protótipo (`wayfinder:prototype`) não se resolve aqui. Mapa sem ticket aberto e com o destino claro: resultado `"destino"`. Mapa cujos tickets só andam com o {humano()} ({texto_do_projeto("dependencias_do_humano")}): `"bloqueado"`, com cada item em `precisa_do_humano`. Mapa cujo trabalho já acabou: feche-o pelo método e dê `"fechado"`.
- **Spec:** confira se as fatias existem e se fecharam. Todas fechadas: feche o spec e dê `"fechado"`. Faltam fatias e o spec está fechado em decisão: dê `"destino"` (a Torre roda o `/to-tickets`). Fatias abertas andando nas filas: `"sem-acao"`.
- **Ticket de grilling avulso:** antes de tudo, confira `issue_dependencies_summary.blocked_by` (`gh api repos/{repo()}/issues/<n>`): com bloqueio aberto, não resolva e dê `"sem-acao"` (o mapa dele o pega na ordem). Sem bloqueio, resolva-o como ticket de decisão (mesmas três partes, ponteiro no mapa pai) ou, se depende do {humano()}, `"bloqueado"`.
- **Ponteiro no mapa:** outra execução pode estar editando o mesmo mapa agora. Leia o corpo do mapa logo antes do `gh issue edit` e, depois, leia de novo e confira que o seu ponteiro está lá e que os ponteiros dos outros não sumiram; se algum sumiu, ponha-o de volta.
Resultado: um de `"ticket-resolvido"`, `"destino"`, `"bloqueado"`, `"fechado"`, `"sem-acao"`, com `"detalhe": {{"ticket": <n ou null>, "proximo": "<o que falta>"}}`.
""" + bloco_buscar_antes("o assunto do ticket") + bloco_squash() + bloco_delegacoes() + bloco_leitura() + bloco_headless(nome_execucao)


def kickoff_prototipo(issue: Dict[str, Any], nome_execucao: str) -> str:
    doc_dos_prototipos = texto_do_projeto("doc_prototipos")
    leituras = f"{doc_dos_prototipos} e `docs/agents/roteiro-de-prototipo.md`" if doc_dos_prototipos else "`docs/agents/roteiro-de-prototipo.md`"
    conferidor = CONFIGURACAO_ATUAL.get("comando_conferir_prototipo")
    conferencia = f", `{conferidor}` aprovado" if conferidor else ""
    return cabecalho(["integrar-ao-prototipo", "melhorar-prototipo", "auditar-prototipo"],
                     f"Construir ou rever o protótipo #{issue['numero']}") + f"""
## Tarefa
Leve o ticket de protótipo #{issue['numero']} — {issue['titulo']} — até o ponto da aprovação do {humano()}, e pare ali. **A aprovação é dele (AGENTS.md, regra 11): não feche o ticket, não porte (`/portar-prototipo`) e não escreva aprovação.**

1. **Pré-voo.** `gh issue view {issue['numero']} --repo {repo()} --comments` e `gh api repos/{repo()}/issues/{issue['numero']}` (`issue_dependencies_summary.blocked_by`).
   - Com bloqueio aberto: não construa; resultado `"bloqueado"`.
   - Já há uma entrega para aprovação (comentário com os prints e os pontos) e, depois dela, nenhum pedido de ajuste do {humano()} (no ticket ou em `.scratch/torre/decisoes-*.md` do checkout principal): resultado `"sem-acao"`.
   - Há pedido de ajuste depois da última entrega: faça a rodada seguinte só com o que foi pedido, sem reabrir o que ele não pediu.
2. **Onde.** Leia {leituras}, e o `CLAUDE.md` do protótipo pela ferramenta Read.{frase(texto_do_projeto("prototipo_fonte_visual"))} Se os comentários do ticket (ou de outro ticket do mesmo mapa) apontam uma branch `prototype/*` do lote, trabalhe nela (`git fetch origin <branch>` e `git switch <branch>`); senão, crie `prototype/<slug-do-lote>` a partir desta worktree.
3. **Como.** Siga *Como um lote anda*: construção com `/integrar-ao-prototipo`, acabamento, `/auditar-prototipo` até não sobrar defeito, `/melhorar-prototipo` nas correções. Na rodada de ajuste, use também `/melhorar-prototipo` e uma crítica de UI (`/auditar-ui` ou `/design-audit`). Onde houver dúvida real de aparência, A/B no protótipo. Rotina pronta: estados, claro e escuro, console limpo, tokens, os idiomas do projeto, vocabulário do `GLOSSARY.md`{conferencia}.
4. **Entrega.** Commit e push na branch `prototype/*`; os pontos para aprovação em `.scratch/<lote>/pontos-para-aprovacao.md`; os prints de antes e depois tirados **e abertos** e {texto_do_projeto("evidencia_visual")}; um comentário novo no ticket com os prints, a tabela de telas, os pontos numerados e o que depende de outra pessoa. O que só o {humano()} decide fica como opção visível, sem decidir.

Resultado: `"entregue"` (com `"detalhe": {{"branch": "prototype/<nome>", "comentario": "<url do comentário>"}}`), `"bloqueado"` ou `"sem-acao"`.
""" + bloco_delegacoes() + bloco_trava() + bloco_leitura() + bloco_headless(nome_execucao)


def kickoff_melhorias(tabela: str, ciclo: Dict[str, Any], nome_execucao: str) -> str:
    """A lateral que leva adiante as melhorias que passaram no ciclo de medida (`lateral_das_melhorias` da configuração)."""
    lateral = CONFIGURACAO_ATUAL.get("lateral_das_melhorias") or {}
    ci_local = comando_ci_local()
    bloqueios = "\n".join(f"- `{bloqueio['watchdog']}` em `{bloqueio['execucao']}`: `{bloqueio['comando'][:200]}` → {bloqueio['motivo'][:200]}"
                          for bloqueio in ciclo["M8_bloqueios_de_watchdog"]) or "- nenhum"
    prova_da_pr = (f"`{ci_local}` verde, relatório com `{comando_integrar()} <pr> --relatorio <arquivo>` e merge pelo `{comando_integrar()} <pr>`"
                   if ci_local else f"merge pelo `{comando_integrar()} <pr>` (o projeto não configurou CI local para a Torre: diga isso na PR)")
    return cabecalho(["pr", "triage", "writing-for-agents"], f"{lateral.get('titulo', 'Melhorias em teste')}: fim do ciclo {ciclo['ciclo']}") + f"""
## Tarefa
O ciclo de teste terminou. A medida de cada melhoria (`.scratch/torre/melhorias-em-teste.json` do checkout principal):

{tabela}

Leia a tabela das melhorias do `{lateral.get('handoff', '.scratch/torre/handoff-torre-autonoma.md')}` do checkout principal. Só entra o que **passou**:
1. PR `{lateral.get('branch', 'chore/melhorias-da-torre')}` com {lateral.get('na_pr', 'as melhorias de docs e de kickoff')} (as que passaram), pela `/writing-for-agents` nos docs e pela `/pr` no corpo; {prova_da_pr}. Caminhos protegidos da regra 21 ficam de fora.
2. Issues de {lateral.get('pelo_triage', 'as melhorias de código')} (as que passaram), pelo `/triage`.
3. Relatório de M8 ao Stack-Labs: issue em `{REPO_DO_METODO}` com os casos abaixo (o watchdog é protegido, regra 21):
{bloqueios}
Resultado: `"melhorias-abertas"` com `"detalhe": {{"pr": <n>, "issues": [...], "relatorio_stack_labs": "<url>"}}`.
""" + bloco_buscar_antes("o nome da melhoria") + bloco_delegacoes() + bloco_trava() + bloco_leitura() + bloco_headless(nome_execucao)


# ---------------------------------------------------------------- avançar o estado pela fonte


def liberar_planejador_parado(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], numero: int,
                              plano: Optional[Dict[str, Any]]) -> None:
    """O planejador que caiu duas vezes (sem filas, por falta de backlog) volta quando chega candidata que ele não viu.

    Vistas são as candidatas registradas na abertura e as que o plano gravado já cita (filas e `fora`). Sem nenhuma das
    duas fontes, não há como saber o que é novo, e ele segue com o humano."""
    nome = f"planejar-par-{numero}"
    execucao = estado["execucoes"].get(nome)
    if not execucao or execucao["situacao"] != "precisa-do-humano":
        return
    vistas = set(execucao.get("candidatas") or [])
    if plano:
        vistas |= {item["issue"] for item in plano.get("fora", []) if isinstance(item, dict) and isinstance(item.get("issue"), int)}
        vistas |= {issue for fila in plano.get("filas", []) if isinstance(fila, dict) for issue in fila.get("issues", [])}
    if not vistas:
        return
    novas = sorted(issue["numero"] for issue in candidatas_de_codigo(retrato, configuracao, estado) if issue["numero"] not in vistas)
    if not novas:
        return
    execucao["situacao"] = "concluida"
    execucao["liberada"] = {"quando": agora_iso(), "candidatas_novas": novas}
    for pedido in estado["para_o_humano"]:
        if pedido.get("origem") == nome:
            pedido["feito"] = True
    anotar(estado, f"{nome} volta: candidatas novas {novas} desde que caiu")
    if estado["codigo"].get("lote"):
        # A candidata nova é de fora do lote: o lote acaba com o que o planejador não conseguiu planejar, e ela entra no seguinte.
        estado["codigo"]["proximo_par"] = {"numero": numero + 1}
        fechar_lote(estado, [issue["numero"] for issue in candidatas_do_lote(retrato, configuracao, estado)])


def avancar_estado(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], melhorias: Dict[str, Any]) -> None:
    codigo = estado["codigo"]
    if codigo["fase"] == "ajustes" and codigo.get("ajustes"):
        nome = codigo["ajustes"]["nome"]
        if integracao_mesclada(retrato, nome, codigo["ajustes"].get("aberta_em")):
            anotar(estado, f"fila de ajustes {nome} está MERGED na {branch_base()} (pela fonte)")
            tratadas = [] if codigo["ajustes"].get("externa") else estado["fora_da_dev"]["itens"]
            for item in tratadas:
                estado.setdefault("fora_da_dev_tratadas", {})[item["branch"]] = retrato["branches"].get(item["branch"])
            # A varredura desta volta é de antes do merge: sem tirar as tratadas, o `planejar` da mesma volta reabre a
            # fila de sobras com o mesmo nome e um `aberta_em` novo, e a PR já mesclada nunca mais conta.
            estado["fora_da_dev"]["itens"] = [item for item in estado["fora_da_dev"]["itens"] if item not in tratadas]
            concluir_execucoes_do_alvo(estado, f"ajustes:{nome}")
            if nome.startswith(f"ajustes-par-{estado['ciclo'] + 1}"):
                fechar_ciclo(estado, melhorias)
            codigo["ajustes"] = None
            codigo["fase"] = "planejar-par"
    if codigo["fase"] == "planejar-par" and codigo.get("lote") and not candidatas_do_lote(retrato, configuracao, estado):
        fechar_lote(estado, [])
    if codigo["fase"] == "planejar-par" and not codigo.get("lote") and parada_depois_do_lote(estado, configuracao):
        # O lote da parada fechou: nada de lote novo nem de plano de par; o `conferir_fim` encerra a Torre.
        return
    if codigo["fase"] == "planejar-par":
        if not codigo.get("lote"):
            abrir_lote(estado, retrato, configuracao)
        lote = codigo.get("lote")
        numero = codigo["proximo_par"]["numero"]
        plano = recortar_ao_lote(ler_json(PASTA_PARES / f"par-{numero}.json", None), lote, estado)
        if plano_valido(plano) and (not lote or any(fila["issues"] for fila in plano["filas"])):
            codigo["par"] = {"numero": numero, "filas": [dict(fila, feita=False, aberta_em=agora_iso()) for fila in plano["filas"] if fila["issues"]]}
            codigo["fase"] = "par"
            concluir_execucoes_do_alvo(estado, f"planejar-par:{numero}")
            anotar(estado, f"par {numero} planejado: " + "; ".join(f"{fila['nome']} {fila['issues']}" for fila in codigo["par"]["filas"]))
        elif lote and plano_esgota_o_lote(plano):
            # O planejador deixou de fora tudo o que resta do lote: o lote acaba aqui.
            concluir_execucoes_do_alvo(estado, f"planejar-par:{numero}")
            codigo["proximo_par"] = {"numero": numero + 1}
            fechar_lote(estado, [item["issue"] for item in plano["fora"] if isinstance(item, dict) and isinstance(item.get("issue"), int)])
        else:
            liberar_planejador_parado(estado, retrato, configuracao, numero, plano)
    if codigo["fase"] == "par" and codigo.get("par"):
        for fila in codigo["par"]["filas"]:
            if not fila["feita"] and integracao_mesclada(retrato, fila["nome"], fila.get("aberta_em")):
                fila["feita"] = True
                concluir_execucoes_do_alvo(estado, f"fila:{fila['nome']}")
                anotar(estado, f"fila {fila['nome']} está MERGED na {branch_base()} (pela fonte)")
        if all(fila["feita"] for fila in codigo["par"]["filas"]):
            numero = codigo["par"]["numero"]
            filas_do_par = [fila["nome"] for fila in codigo["par"]["filas"]]
            codigo["par"] = None
            codigo["proximo_par"] = {"numero": numero + 1}
            lote = codigo.get("lote")
            if lote:
                # Entre dois pares do mesmo lote não há fila de ajustes: o CI local roda no fim do lote.
                lote["pares"].append(numero)
                lote["filas"].extend(filas_do_par)
                codigo["fase"] = "planejar-par"
                restantes = [issue["numero"] for issue in candidatas_do_lote(retrato, configuracao, estado)]
                if restantes:
                    anotar(estado, f"par {numero} na {branch_base()}; o lote {lote['numero']} segue com {restantes}, sem fila de ajustes")
                else:
                    fechar_lote(estado, [])
            else:
                # Par de antes do lote (estado de uma Torre anterior): a fila de ajustes do par, como era.
                codigo["ajustes"] = {"nome": f"ajustes-par-{numero}-{agora().strftime('%d%m')}", "externa": False, "aberta_em": agora_iso(),
                                     "filas_do_par": filas_do_par}
                codigo["fase"] = "ajustes"
                anotar(estado, f"par {numero} na {branch_base()}; abre a fila de ajustes ajustes-par-{numero}")


def recortar_ao_lote(plano: Any, lote: Optional[Dict[str, Any]], estado: Dict[str, Any]) -> Any:
    """Tira das filas do plano a issue que não é do lote: ela fica para o lote seguinte."""
    if not lote or not plano_valido(plano):
        return plano
    do_lote = set(lote["issues"])
    recortado = dict(plano, filas=[dict(fila, issues=[numero for numero in fila["issues"] if numero in do_lote]) for fila in plano["filas"]])
    tiradas = sorted({numero for fila in plano["filas"] for numero in fila["issues"]} - do_lote)
    if tiradas and not lote.get("avisou_recorte"):
        lote["avisou_recorte"] = True
        anotar(estado, f"o plano do par {plano.get('numero')} trouxe {tiradas}, fora do lote {lote['numero']}: ficam para o lote seguinte")
    return recortado


def plano_esgota_o_lote(plano: Any) -> bool:
    """Plano sem issue nas filas e com o `fora` preenchido: o planejador deixou de fora tudo o que restava do lote."""
    if not isinstance(plano, dict) or not isinstance(plano.get("filas"), list) or not isinstance(plano.get("fora"), list):
        return False
    filas_vazias = all(isinstance(fila, dict) and not fila.get("issues") for fila in plano["filas"])
    return filas_vazias and bool(plano["fora"])


def plano_valido(plano: Any) -> bool:
    if not isinstance(plano, dict) or not isinstance(plano.get("filas"), list) or not plano["filas"]:
        return False
    vistas = set()
    for fila in plano["filas"]:
        if not isinstance(fila, dict) or not fila.get("nome") or not isinstance(fila.get("issues"), list):
            return False
        if vistas & set(fila["issues"]):
            return False
        vistas.update(fila["issues"])
    return True


def fechar_ciclo(estado: Dict[str, Any], melhorias: Dict[str, Any]) -> None:
    ciclo = ciclo_das_melhorias(melhorias, estado)
    ciclo["fim"] = agora_iso()
    if ciclo["M2_varreduras"]:
        ciclo["M2_final"] = ciclo["M2_varreduras"][-1]["itens"]
    tabela = tabela_das_melhorias(ciclo)
    (PASTA_TORRE / f"melhorias-ciclo-{ciclo['ciclo']}.md").write_text(f"# Melhorias em teste — ciclo {ciclo['ciclo']}\n\n{tabela}\n", encoding="utf-8")
    anotar(estado, f"fim do ciclo {ciclo['ciclo']} das melhorias; tabela em .scratch/torre/melhorias-ciclo-{ciclo['ciclo']}.md")
    if ciclo["ciclo"] == 1:
        estado["melhorias_pendentes"] = True
        if not CONFIGURACAO_ATUAL.get("lateral_das_melhorias"):
            anotar(estado, "sem `lateral_das_melhorias` na configuração: nenhuma execução leva a tabela adiante")
    estado["ciclo"] += 1
    melhorias["ciclos"][str(estado["ciclo"])] = melhorias_vazias(estado["ciclo"])


def concluir_execucoes_do_alvo(estado: Dict[str, Any], alvo: str) -> None:
    for execucao in estado["execucoes"].values():
        if execucao["alvo"] == alvo and execucao["situacao"] != "concluida":
            execucao["situacao"] = "concluida"
            execucao["fim"] = agora_iso()


# ---------------------------------------------------------------- planejar o que abrir


def planejar(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], melhorias: Dict[str, Any]) -> List[Dict[str, Any]]:
    acoes: List[Dict[str, Any]] = []
    codigo = estado["codigo"]
    rodando_codigo = execucoes_rodando(estado, TIPOS_DE_CODIGO)
    rodando_lateral = execucoes_rodando(estado, TIPOS_LATERAIS)
    alvos_ocupados = {execucao["alvo"] for execucao in estado["execucoes"].values()
                      if execucao["situacao"] in {"rodando", "precisa-do-humano", "aguardando-conta"}}

    if codigo["fase"] == "ajustes" and codigo.get("ajustes"):
        ajustes = codigo["ajustes"]
        alvo = f"ajustes:{ajustes['nome']}"
        if ajustes.get("externa"):
            acoes.append({"tipo": "acompanhar", "alvo": alvo, "motivo": ajustes.get("nota", "fila externa")})
        elif alvo not in alvos_ocupados and not rodando_codigo:
            acoes.append({"tipo": "ajustes", "alvo": alvo, "nome": f"ajustes-{ajustes['nome'].replace('ajustes-', '')}",
                          "motivo": f"o lote está na {branch_base()}; a fila de ajustes roda sozinha",
                          "kickoff": lambda nome, ajustes=ajustes: kickoff_ajustes(ajustes, estado["fora_da_dev"]["itens"], nome)})
    elif codigo["fase"] == "planejar-par":
        numero = codigo["proximo_par"]["numero"]
        alvo = f"planejar-par:{numero}"
        candidatas = candidatas_do_lote(retrato, configuracao, estado)
        if not candidatas:
            pesquisa_fora = [item for item in estado["fora_da_dev"]["itens"] if item["so_na_branch"]]
            de_ajustes = issues_de_ajustes_abertas(retrato, configuracao)
            if de_ajustes and not rodando_codigo:
                numeros = [issue["numero"] for issue in de_ajustes]
                codigo["ajustes"] = {"nome": f"ajustes-issues-{numero}-{agora().strftime('%d%m')}", "externa": False, "aberta_em": agora_iso(),
                                     "filas_do_par": [], "issues": numeros}
                codigo["fase"] = "ajustes"
                acoes.append({"tipo": "nota", "motivo": f"sem candidata para o par; as issues de ajustes {numeros} viram a fila ajustes-issues-{numero}"})
            elif pesquisa_fora and not rodando_lateral and not rodando_codigo and alvo not in alvos_ocupados:
                codigo["ajustes"] = {"nome": f"ajustes-sobras-{numero}-{agora().strftime('%d%m')}", "externa": False, "aberta_em": agora_iso(), "filas_do_par": []}
                codigo["fase"] = "ajustes"
                acoes.append({"tipo": "nota", "motivo": f"sem ready-for-agent; {len(pesquisa_fora)} branches fora da {branch_base()} viram a fila ajustes-sobras-{numero}"})
            elif candidatas_de_codigo(retrato, configuracao, estado):
                deixadas = (codigo.get("ultimo_lote") or {}).get("fora")
                acoes.append({"tipo": "nota", "motivo": f"as candidatas {deixadas} ficaram de fora do último lote; o próximo abre com candidata nova"})
            else:
                acoes.append({"tipo": "nota", "motivo": "sem issue ready-for-agent para o próximo par"})
        elif alvo not in alvos_ocupados and not rodando_codigo:
            semente = codigo.get("proximo_par")
            lote = codigo["lote"]
            acoes.append({"tipo": "planejar-par", "alvo": alvo, "nome": f"planejar-par-{numero}",
                          "motivo": f"lote {lote['numero']}: {len(candidatas)} de {len(lote['issues'])} issues ainda por planejar",
                          "candidatas": [issue["numero"] for issue in candidatas],
                          "kickoff": lambda nome, numero=numero, candidatas=candidatas, semente=semente, lote=lote: kickoff_planejar_par(numero, candidatas, semente, nome, lote)})
    elif codigo["fase"] == "par" and codigo.get("par"):
        vagas = configuracao["max_filas_codigo"] - len(rodando_codigo)
        for fila in codigo["par"]["filas"]:
            alvo = f"fila:{fila['nome']}"
            if fila["feita"] or alvo in alvos_ocupados or vagas <= 0:
                continue
            vagas -= 1
            acoes.append({"tipo": "fila", "alvo": alvo, "nome": fila["nome"],
                          "motivo": f"par {codigo['par']['numero']}, issues {fila['issues']}",
                          "kickoff": lambda nome, fila=fila: kickoff_fila(fila, codigo["par"], nome)})

    motivo_do_prototipo = prototipo_parado()
    prototipos_esperando = [issue["numero"] for issue in candidatas_de_prototipo(retrato, configuracao, estado)] if motivo_do_prototipo else []
    if prototipos_esperando:
        acoes.append({"tipo": "nota", "motivo": f"{motivo_do_prototipo}; esperam {prototipos_esperando}"})
        if estado.get("prototipo_parado") != motivo_do_prototipo:
            estado["prototipo_parado"] = motivo_do_prototipo
            anotar(estado, f"{motivo_do_prototipo}; esperam {prototipos_esperando}")
    laterais_comuns = [execucao for execucao in rodando_lateral if not execucao.get("extra")]
    grillings_extras = [execucao for execucao in rodando_lateral if execucao.get("extra")]
    if len(laterais_comuns) < configuracao["max_laterais"]:
        lateral = proxima_lateral(estado, retrato, configuracao, melhorias, alvos_ocupados, pular_mapas=bool(grillings_extras))
        if lateral:
            acoes.append(lateral)
            alvos_ocupados = alvos_ocupados | {lateral["alvo"]}
    acoes.extend(grillings_extras_a_abrir(estado, retrato, configuracao, alvos_ocupados, len(grillings_extras),
                                          rodando_lateral + [acao for acao in acoes if acao["tipo"] in TIPOS_LATERAIS]))
    return acoes


def grillings_extras_a_abrir(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], alvos_ocupados: set,
                             extras_rodando: int, laterais_em_curso: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tickets de grilling a mais, em paralelo à lateral comum, nas contas da Torre como tudo.

    Só `wayfinder:grilling` sem o rótulo do Chrome local. Não abre enquanto a avaliação de um mapa roda: ela pode
    resolver o mesmo ticket da fronteira, e a reivindicação pelo assignee não separa execuções da mesma pessoa."""
    vagas = configuracao.get("grillings_extras", 0) - extras_rodando
    if vagas <= 0 or any(lateral.get("avalia_mapa") for lateral in laterais_em_curso):
        return []
    rotulo_do_chrome = configuracao.get("rotulo_chrome_local")
    extras = []
    for issue in candidatas_de_avaliacao(retrato, configuracao, estado):
        if vagas <= 0:
            break
        alvo = f"avaliar:{issue['numero']}"
        if alvo in alvos_ocupados or "wayfinder:grilling" not in issue["rotulos"] or rotulo_do_chrome in issue["rotulos"]:
            continue
        vagas -= 1
        extras.append({"tipo": "avaliar", "alvo": alvo, "nome": f"avaliar-{issue['numero']}", "extra": True,
                       "motivo": f"grilling extra: {issue['titulo'][:70]} (última avaliação: {issue['ultima'] or 'nunca'})",
                       "kickoff": lambda nome, issue=issue: kickoff_avaliar(issue, nome)})
    return extras


def proxima_lateral(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], melhorias: Dict[str, Any], alvos_ocupados: set,
                    pular_mapas: bool = False) -> Optional[Dict[str, Any]]:
    if estado["melhorias_pendentes"] and "melhorias:1" not in alvos_ocupados and configuracao.get("lateral_das_melhorias"):
        ciclo = melhorias["ciclos"].get("1")
        if ciclo:
            tabela = tabela_das_melhorias(ciclo)
            return {"tipo": "melhorias", "alvo": "melhorias:1", "nome": "melhorias-ciclo-1", "motivo": "fim do ciclo 1",
                    "kickoff": lambda nome: kickoff_melhorias(tabela, ciclo, nome)}
    for frente in estado["specs"]:
        if frente["etapa"] == "feito":
            continue
        alvo = f"spec:{frente['mapa']}:{frente['etapa']}"
        if alvo in alvos_ocupados:
            continue
        return {"tipo": "spec", "alvo": alvo, "nome": f"{frente['etapa']}-{frente['mapa']}",
                "motivo": f"issue #{frente['mapa']} pede /to-spec" if frente.get("origem") == "issue" else f"mapa #{frente['mapa']} no destino",
                "kickoff": lambda nome, frente=frente: kickoff_spec(frente, nome)}
    triagem = candidatas_de_triagem(retrato, configuracao)
    if triagem and "triagem" not in alvos_ocupados:
        return {"tipo": "triagem", "alvo": "triagem", "nome": "triagem-" + "-".join(str(issue["numero"]) for issue in triagem[:4]),
                "motivo": f"{len(triagem)} sem rótulo: {[issue['numero'] for issue in triagem]}",
                "kickoff": lambda nome, triagem=triagem: kickoff_triagem(triagem, nome)}
    for issue in ([] if prototipo_parado() else candidatas_de_prototipo(retrato, configuracao, estado)):
        alvo = f"prototipo:{issue['numero']}"
        if alvo in alvos_ocupados:
            continue
        return {"tipo": "prototipo", "alvo": alvo, "nome": f"prototipo-{issue['numero']}",
                "motivo": f"{issue['titulo'][:70]} (última passada: {issue['ultima'] or 'nunca'})",
                "kickoff": lambda nome, issue=issue: kickoff_prototipo(issue, nome)}
    for issue in candidatas_de_avaliacao(retrato, configuracao, estado):
        alvo = f"avaliar:{issue['numero']}"
        avalia_mapa = "wayfinder:map" in issue["rotulos"]
        if alvo in alvos_ocupados or (pular_mapas and avalia_mapa):
            continue
        return {"tipo": "avaliar", "alvo": alvo, "nome": f"avaliar-{issue['numero']}", "avalia_mapa": avalia_mapa,
                "motivo": f"{issue['titulo'][:70]} (última avaliação: {issue['ultima'] or 'nunca'})",
                "kickoff": lambda nome, issue=issue: kickoff_avaliar(issue, nome)}
    return None


# ---------------------------------------------------------------- execuções headless


def motivo_para_nao_reaproveitar(caminho: Path) -> Optional[str]:
    """Por que a worktree que já existe não pode ir para a `origin/<base>`, ou None quando pode: limpa, destacada e sem
    commit fora de branch remota. A Torre nunca descarta trabalho de uma worktree."""
    try:
        if rodar(["git", "status", "--porcelain"], cwd=caminho).strip():
            return "tem mudança não commitada"
        if rodar(["git", "symbolic-ref", "-q", "HEAD"], cwd=caminho, tolerante=True).strip():
            return "está numa branch, não destacada"
        if rodar(["git", "rev-list", "--max-count=1", "HEAD", "--not", "--remotes"], cwd=caminho).strip():
            return "tem commit fora de branch remota"
    except FalhaDaFonte as erro:
        return f"não responde ao git ({erro})"
    return None


def pasta_livre(caminho: Path) -> Path:
    """O primeiro `<caminho>-<k>` que não existe."""
    sufixo = 2
    while caminho.with_name(f"{caminho.name}-{sufixo}").exists():
        sufixo += 1
    return caminho.with_name(f"{caminho.name}-{sufixo}")


def preparar_worktree(nome_execucao: str, melhorias_ciclo: Dict[str, Any], estado: Dict[str, Any],
                      nova: bool = True) -> Path:
    """A worktree da execução. Na execução nova, a que já existe vai para a `origin/<base>` só quando
    `motivo_para_nao_reaproveitar` deixa; senão fica como está e a execução usa outra pasta. A retomada segue na
    worktree da execução anterior (`cwd` dela no estado). Nada se apaga."""
    anterior = estado["execucoes"].get(nome_execucao)
    caminho = PASTA_WORKTREES / f"torre-{nome_execucao}"
    if not nova and anterior and Path(anterior["cwd"]).exists():
        caminho = Path(anterior["cwd"])
    elif not caminho.exists():
        rodar(["git", "worktree", "add", "--detach", str(caminho), f"origin/{branch_base()}"], cwd=RAIZ)
    elif nova:
        motivo = motivo_para_nao_reaproveitar(caminho)
        if motivo is None:
            rodar(["git", "checkout", "--detach", f"origin/{branch_base()}"], cwd=caminho)
        else:
            outra_pasta = pasta_livre(caminho)
            anotar(estado, f"{caminho.name} {motivo}: a Torre não toca nela, e {nome_execucao} vai em {outra_pasta.name}")
            caminho = outra_pasta
            rodar(["git", "worktree", "add", "--detach", str(caminho), f"origin/{branch_base()}"], cwd=RAIZ)
    if ARQUIVO_ACESSOS.exists():
        destino = caminho / ".claude" / "settings.local.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ARQUIVO_ACESSOS, destino)
        melhorias_ciclo["M3_copias_de_acessos"] += 1
    return caminho


def bloco_chrome(acao: Dict[str, Any]) -> str:
    """O Chrome local: sem `--chrome` o `claude -p` não tem as ferramentas, e com dois Chromes ligados ele não escolhe
    sozinho. O navegador vem da configuração (`chrome_device_id`)."""
    if not acao.get("chrome"):
        return ""
    navegador = acao["chrome"].get("device_id")
    escolha = (f"chame `mcp__claude-in-chrome__select_browser` com o deviceId `{navegador}` "
               f"({acao['chrome'].get('nome') or 'o Chrome deste Mac'}) antes de qualquer ação no navegador"
               if navegador else "escolha o Chrome deste Mac pelo `list_connected_browsers`")
    return f"\n\n## Chrome local\nEsta execução sobe com `--chrome`. Carregue as ferramentas `mcp__claude-in-chrome__*` numa só chamada ao ToolSearch e {escolha}.\n"


def settings_das_execucoes() -> Optional[Path]:
    """O `--settings` de toda execução (`settings_das_execucoes` da configuração, relativo à raiz: a variante com menos
    skills e plugins), ou None sem a chave. A configuração que aponta para um arquivo que não existe para a Torre na
    subida (`carregar_configuracao`)."""
    caminho_configurado = CONFIGURACAO_ATUAL.get("settings_das_execucoes")
    return RAIZ / caminho_configurado if caminho_configurado else None


def prototipo_parado() -> Optional[str]:
    """Por que a Torre não abre protótipo, ou None. O `--settings` das execuções é a variante com menos skills (no
    excurfly, desliga o `/auditar-ui` e o `/design-audit`, que o kickoff de protótipo pede): com ele, protótipo não abre."""
    if CONFIGURACAO_ATUAL.get("settings_das_execucoes"):
        return (f"protótipo parado: com `settings_das_execucoes` ({CONFIGURACAO_ATUAL['settings_das_execucoes']}) a Torre "
                "não abre protótipo, que pede o /auditar-ui e o /design-audit")
    return None


def invocacao_da_execucao(kickoff: str, acao: Dict[str, Any], conta: str) -> Tuple[List[str], Dict[str, str]]:
    """O comando e o ambiente com que a execução sobe: a conta, o `--settings` da configuração e, com ele, sem os
    conectores do claude.ai."""
    arquivo_de_settings = settings_das_execucoes()
    sem_conectores = {"ENABLE_CLAUDEAI_MCP_SERVERS": "false"} if arquivo_de_settings else {}
    comando = comando_da_execucao(kickoff, bool(acao.get("chrome")), arquivo_de_settings)
    return comando, {**ambiente_da_conta(conta), **sem_conectores}


def lancar(acao: Dict[str, Any], estado: Dict[str, Any], melhorias_ciclo: Dict[str, Any], conta: str,
           tentativa: int = 1, continuacao: int = 0, por_limite: bool = False) -> Dict[str, Any]:
    nome = acao["nome"]
    carimbo = agora().strftime("%Y%m%d-%H%M")
    cwd = preparar_worktree(nome, melhorias_ciclo, estado, nova=tentativa <= 1 and continuacao == 0 and not por_limite)
    resultado = PASTA_RESULTADOS / f"{nome}.json"
    if resultado.exists():
        resultado.rename(resultado.with_name(f"{nome}.{carimbo}.anterior.json"))
    kickoff = acao["kickoff"](nome) + retomada(tentativa, continuacao, por_limite) + bloco_chrome(acao)
    PASTA_EXECUCOES.mkdir(parents=True, exist_ok=True)
    base = PASTA_EXECUCOES / f"{carimbo}-{nome}-t{tentativa}c{continuacao}"
    base.with_suffix(".kickoff.md").write_text(kickoff, encoding="utf-8")
    log = base.with_suffix(".jsonl")
    comando, ambiente = invocacao_da_execucao(kickoff, acao, conta)
    with open(log, "w", encoding="utf-8") as saida:
        processo = subprocess.Popen(
            comando, cwd=str(cwd), stdout=saida, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            start_new_session=True, env=ambiente,
        )
    processos_vivos[nome] = processo
    execucao = {
        "nome": nome, "tipo": acao["tipo"], "alvo": acao["alvo"], "cwd": str(cwd), "log": str(log),
        "kickoff": str(base.with_suffix(".kickoff.md")), "resultado_arquivo": str(resultado), "pid": processo.pid,
        "inicio": agora_iso(), "ultima_saida": agora_iso(), "fim": None, "tentativa": tentativa, "continuacao": continuacao,
        "situacao": "rodando", "lido_ate": 0, "ferramentas_pendentes": {}, "session_id": None, "resultado": None,
        "parada_aberta": False, "motivo": acao.get("motivo", ""), "conta": conta, "limite": None,
        **avancar_contador(estado),
        **({"candidatas": acao["candidatas"]} if "candidatas" in acao else {}),
        **{chave: acao[chave] for chave in ("extra", "avalia_mapa") if acao.get(chave)},
    }
    if nome in estado["execucoes"]:
        estado["historico"].append(estado["execucoes"][nome])
        del estado["historico"][:-300]
    estado["execucoes"][nome] = execucao
    if acao["tipo"] in {"triagem", "avaliar", "spec"}:
        melhorias_ciclo["M4_execucoes_com_busca"] += 1
    if acao["tipo"] == "avaliar":
        melhorias_ciclo["M7_execucoes_de_wayfinder"] += 1
    anotar(estado, f"abriu {nome} ({acao['tipo']}, tentativa {tentativa}, continuação {continuacao}, conta {conta}, "
                   f"execução nº {execucao['contador']}"
                   + (", retomada por limite" if por_limite else "") + f") em {cwd}")
    return execucao


def processo_vivo(execucao: Dict[str, Any]) -> bool:
    processo = processos_vivos.get(execucao["nome"])
    if processo is not None and processo.pid == execucao["pid"]:
        return processo.poll() is None
    try:
        os.kill(execucao["pid"], 0)
    except (ProcessLookupError, PermissionError):
        return False
    comando = rodar(["ps", "-p", str(execucao["pid"]), "-o", "command="], tolerante=True)
    return "claude" in comando


def encerrar(execucao: Dict[str, Any]) -> None:
    try:
        os.killpg(execucao["pid"], signal.SIGTERM)
        time.sleep(10)
        os.killpg(execucao["pid"], signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def texto_do_resultado(conteudo: Any) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        return "\n".join(parte.get("text", "") for parte in conteudo if isinstance(parte, dict))
    return ""


def ler_log(execucao: Dict[str, Any], estado: Dict[str, Any], melhorias_ciclo: Dict[str, Any]) -> None:
    """Lê o stream-json novo da execução: bloqueios de watchdog (M8, M7), permissões (M3, M6), squash (M5)."""
    caminho = Path(execucao["log"])
    if not caminho.exists():
        return
    tamanho = caminho.stat().st_size
    if tamanho > execucao["lido_ate"]:
        execucao["ultima_saida"] = datetime.datetime.fromtimestamp(caminho.stat().st_mtime).astimezone().isoformat(timespec="seconds")
    with open(caminho, "rb") as arquivo:
        arquivo.seek(execucao["lido_ate"])
        bruto = arquivo.read()
    ultimo_fim_de_linha = bruto.rfind(b"\n")
    if ultimo_fim_de_linha < 0:
        return
    execucao["lido_ate"] += ultimo_fim_de_linha + 1
    pendentes = execucao["ferramentas_pendentes"]
    for linha in bruto[: ultimo_fim_de_linha + 1].decode("utf-8", errors="replace").splitlines():
        try:
            evento = json.loads(linha)
        except json.JSONDecodeError:
            continue
        if evento.get("type") == "system" and evento.get("subtype") == "init":
            execucao["session_id"] = evento.get("session_id")
        if not isinstance(evento, dict):
            continue
        mensagem = evento.get("message") if isinstance(evento.get("message"), dict) else {}
        partes = [parte for parte in (mensagem.get("content") or []) if isinstance(parte, dict)] if isinstance(mensagem.get("content"), list) else []
        limite = texto_de_limite(evento, partes)
        if limite:
            execucao["limite"] = limite[:500]
        if evento.get("type") == "assistant":
            for parte in partes:
                if parte.get("type") == "tool_use":
                    pendentes[parte["id"]] = {"nome": parte.get("name"), "entrada": parte.get("input")}
                elif parte.get("type") == "text" and padrao_squash_perdido().search(parte.get("text", "")):
                    melhorias_ciclo["M5_squash_nao_achado"].append({"execucao": execucao["nome"], "quando": agora_iso(),
                                                                    "texto": padrao_squash_perdido().search(parte["text"]).group(0)})
        elif evento.get("type") == "user":
            for parte in partes:
                if parte.get("type") != "tool_result":
                    continue
                texto = texto_do_resultado(parte.get("content"))
                chamada = pendentes.pop(parte.get("tool_use_id"), {}) or {}
                entrada = chamada.get("entrada") or {}
                # A lente conta só quando a ferramenta Skill a carregou: "Unknown skill" volta com is_error.
                skill_carregada = skill_do_uso({"name": chamada.get("nome"), "input": entrada})
                if skill_carregada and not parte.get("is_error") and skill_carregada not in execucao.setdefault("skills_carregadas", []):
                    execucao["skills_carregadas"].append(skill_carregada)
                comando = entrada.get("command") if isinstance(entrada, dict) and entrada.get("command") else json.dumps(entrada, ensure_ascii=False)[:500]
                achado = PADRAO_BLOQUEIO.search(texto)
                if achado:
                    bloqueio = {"execucao": execucao["nome"], "quando": agora_iso(), "watchdog": achado.group(1),
                                "ferramenta": chamada.get("nome"), "comando": comando[:1000], "motivo": texto[:600]}
                    estado["bloqueios"].append(bloqueio)
                    del estado["bloqueios"][:-300]
                    melhorias_ciclo["M8_bloqueios_de_watchdog"].append(bloqueio)
                    if PADRAO_JA_RESOLVEU.search(texto):
                        melhorias_ciclo["M7_bloqueios_ja_resolveu"].append(bloqueio)
                elif parte.get("is_error") and PADRAO_PERMISSAO.search(texto):
                    negacao = {"execucao": execucao["nome"], "quando": agora_iso(), "ferramenta": chamada.get("nome"),
                               "comando": comando[:500], "texto": texto[:300]}
                    melhorias_ciclo["M3_paradas_por_permissao"].append(negacao)
                    melhorias_ciclo["M6_acoes_barradas"].append(negacao)
        elif evento.get("type") == "result":
            execucao["fim_do_stream"] = {"subtype": evento.get("subtype"), "is_error": evento.get("is_error"),
                                         "texto": str(evento.get("result", ""))[:1500]}
    if len(pendentes) > 60:
        for chave in list(pendentes)[:-60]:
            del pendentes[chave]


def conferir_duplicatas(execucao: Dict[str, Any], configuracao: Dict[str, Any], melhorias_ciclo: Dict[str, Any]) -> None:
    """M4: issue criada durante a execução com título quase igual a outra = duplicata suspeita."""
    inicio = ler_iso(execucao["inicio"])
    if inicio is None:
        return
    criadas = gh_json(["issue", "list", "--repo", configuracao["repo"], "--state", "all", "--limit", "200",
                       "--search", f"created:>={inicio.strftime('%Y-%m-%d')}", "--json", "number,title,createdAt"]) or []
    novas = [issue for issue in criadas if ler_iso(issue["createdAt"]) and ler_iso(issue["createdAt"]) >= inicio]
    if not novas:
        return
    todas = gh_json(["issue", "list", "--repo", configuracao["repo"], "--state", "all", "--limit", "1500", "--json", "number,title"]) or []
    for nova in novas:
        numeros_novos = {issue["number"] for issue in novas}
        for outra in todas:
            if outra["number"] in numeros_novos:
                continue
            semelhanca = difflib.SequenceMatcher(None, nova["title"].lower(), outra["title"].lower()).ratio()
            if semelhanca >= 0.85:
                melhorias_ciclo["M4_duplicatas"].append({"execucao": execucao["nome"], "nova": nova["number"],
                                                         "parecida": outra["number"], "semelhanca": round(semelhanca, 2)})
                break


def acompanhar_execucoes(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], melhorias_ciclo: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Devolve as execuções a reabrir (retomada ou continuação)."""
    reabrir = []
    for execucao in list(estado["execucoes"].values()):
        if execucao["situacao"] != "rodando":
            continue
        ler_log(execucao, estado, melhorias_ciclo)
        ocioso = minutos_desde(execucao["ultima_saida"])
        if execucao["tipo"] == "fila" and processo_vivo(execucao):
            if ocioso >= configuracao["minutos_fila_parada"] and not execucao["parada_aberta"]:
                execucao["parada_aberta"] = True
                melhorias_ciclo["M1_filas_paradas"].append({"execucao": execucao["nome"], "quando": agora_iso(), "minutos": round(ocioso)})
            elif ocioso < configuracao["minutos_fila_parada"]:
                execucao["parada_aberta"] = False
        if processo_vivo(execucao) and execucao.get("limite"):
            anotar(estado, f"{execucao['nome']} parou no limite da conta {execucao.get('conta', '1')}: encerrada")
            encerrar(execucao)
        if processo_vivo(execucao):
            if ocioso >= configuracao["minutos_sem_saida"]:
                anotar(estado, f"{execucao['nome']} sem saída há {round(ocioso)} min: encerrada")
                encerrar(execucao)
                reabrir.append(falhar(execucao, estado, f"sem saída por {configuracao['minutos_sem_saida']} min"))
            continue
        execucao["fim"] = agora_iso()
        resultado = ler_json(Path(execucao["resultado_arquivo"]), None)
        execucao["resultado"] = resultado
        if execucao.get("limite") and not resultado:
            # Limite de uso não é falha: a mesma tentativa reabre como retomada na conta seguinte, ou espera.
            marcar_limite(estado, execucao.get("conta", "1"), execucao["limite"])
            execucao["situacao"] = "aguardando-conta"
            reabrir.append({"execucao": execucao, "tentativa": execucao["tentativa"],
                            "continuacao": execucao["continuacao"], "por_limite": True})
            continue
        if resultado:
            # `precisa_do_matheus` é o nome do campo antes da skill: uma execução aberta por ela ainda pode gravá-lo.
            for pedido in (resultado.get("precisa_do_humano") or []) + (resultado.get("precisa_do_matheus") or []):
                pedir_ao_humano(estado, str(pedido), execucao["nome"])
        if execucao["tipo"] in {"triagem", "avaliar", "spec"}:
            try:
                conferir_duplicatas(execucao, configuracao, melhorias_ciclo)
            except FalhaDaFonte as erro:
                anotar(estado, f"M4 não conferiu {execucao['nome']}: {erro}")
        if resultado and resultado.get("resultado") == "smart-zone":
            if execucao["continuacao"] < configuracao["max_continuacoes"]:
                execucao["situacao"] = "continuada"
                reabrir.append({"execucao": execucao, "tentativa": execucao["tentativa"], "continuacao": execucao["continuacao"] + 1})
            else:
                reabrir.append(falhar(execucao, estado, "smart zone demais"))
            continue
        faltam = lentes_que_faltam(execucao, resultado)
        if faltam:
            anotar(estado, f"{execucao['nome']} decidiu {resultado.get('decisoes')} sem as lentes {faltam}")
            reabrir.append(falhar(execucao, estado, f"decidiu sem as lentes {', '.join(faltam)}"))
            continue
        if aplicar_resultado(execucao, resultado, estado, retrato):
            execucao["situacao"] = "concluida"
            anotar(estado, f"{execucao['nome']} concluída: {(resultado or {}).get('resultado')}")
        else:
            reabrir.append(falhar(execucao, estado, f"terminou sem concluir ({(resultado or {}).get('resultado', 'sem resultado')})"))
    return [item for item in reabrir if item]


def falhar(execucao: Dict[str, Any], estado: Dict[str, Any], motivo: str) -> Optional[Dict[str, Any]]:
    execucao["fim"] = agora_iso()
    execucao["falha"] = motivo
    if execucao["tentativa"] < 2:
        execucao["situacao"] = "falhou"
        return {"execucao": execucao, "tentativa": execucao["tentativa"] + 1, "continuacao": execucao["continuacao"]}
    execucao["situacao"] = "precisa-do-humano"
    pedir_ao_humano(estado, f"A execução {execucao['nome']} falhou duas vezes ({motivo}). Log: {execucao['log']}", execucao["nome"])
    anotar(estado, f"{execucao['nome']} falhou pela segunda vez: {motivo}")
    return None


def issues_que_pedem_spec(detalhe: Dict[str, Any]) -> List[int]:
    """As issues que a triagem devolveu pedindo o `/to-spec`: a lista `pedem_spec` e o `#<n> … /to-spec` escrito no `pedem_mapa`."""
    numeros = set()
    for valor_pedido in detalhe.get("pedem_spec") or []:
        texto_do_numero = str(valor_pedido).strip().lstrip("#")
        if texto_do_numero.isdigit():
            numeros.add(int(texto_do_numero))
    for texto_do_pedido in detalhe.get("pedem_mapa") or []:
        for achado in PADRAO_PEDE_SPEC.finditer(str(texto_do_pedido)):
            numeros.add(int(achado.group(1)))
    return sorted(numeros)


def abrir_frente_de_spec_da_issue(estado: Dict[str, Any], retrato: Dict[str, Any], numero: int, resumo: str) -> None:
    """A issue avulsa com as decisões fechadas entra nas frentes de spec, como o mapa no destino (só se está aberta no retrato)."""
    if any(str(frente["mapa"]) == str(numero) for frente in estado["specs"]):
        return
    issue = retrato["issues_abertas"].get(str(numero))
    if issue is None:
        anotar(estado, f"a triagem pediu o /to-spec da #{numero}, que não está aberta: nenhuma frente nova")
        return
    frente: Dict[str, Any] = {"mapa": numero, "etapa": "to-spec", "origem": "issue", "nota": resumo[:400]}
    if "spec" in issue["rotulos"]:
        frente.update(etapa="to-tickets", spec=numero)
    estado["specs"].append(frente)
    anotar(estado, f"a triagem pediu o /to-spec da #{numero}: frente {frente['etapa']}-{numero} aberta")


def aplicar_resultado(execucao: Dict[str, Any], resultado: Optional[Dict[str, Any]], estado: Dict[str, Any], retrato: Dict[str, Any]) -> bool:
    """Confere pela fonte o que a execução diz ter feito. Verdadeiro só quando a fonte confirma."""
    tipo = execucao["tipo"]
    valor = (resultado or {}).get("resultado")
    detalhe = (resultado or {}).get("detalhe") or {}
    if tipo in {"fila", "ajustes"}:
        nome_fila = execucao["alvo"].split(":", 1)[1]
        pr = pr_da_branch_seguro(f"integracao/{nome_fila}")
        return bool(pr and pr["state"] == "MERGED")
    if tipo == "planejar-par":
        numero = execucao["alvo"].split(":", 1)[1]
        plano = ler_json(PASTA_PARES / f"par-{numero}.json", None)
        return plano_valido(plano) or plano_esgota_o_lote(plano)
    if tipo == "spec":
        _, mapa, etapa = execucao["alvo"].split(":")
        frente = next((frente for frente in estado["specs"] if str(frente["mapa"]) == mapa and frente["etapa"] == etapa), None)
        if frente is None:
            return False
        if etapa == "to-spec" and valor == "spec-publicado" and detalhe.get("spec"):
            rotulos = issue_rotulos_seguro(int(detalhe["spec"]))
            if rotulos is not None and "spec" in rotulos:
                frente["spec"] = int(detalhe["spec"])
                frente["etapa"] = "to-tickets"
                return True
            return False
        if etapa == "to-tickets" and valor == "tickets-publicados" and detalhe.get("tickets"):
            frente["etapa"] = "feito"
            frente["tickets"] = detalhe["tickets"]
            return True
        return False
    if tipo == "triagem":
        if valor != "triagem-feita":
            return False
        for numero in issues_que_pedem_spec(detalhe):
            abrir_frente_de_spec_da_issue(estado, retrato, numero, (resultado or {}).get("resumo", ""))
        return True
    if tipo == "avaliar":
        if valor not in RESULTADOS_DE_AVALIACAO:
            return False
        numero = execucao["alvo"].split(":", 1)[1]
        situacao = {"ticket-resolvido": "rotacao", "destino": "destino", "bloqueado": "parado", "fechado": "fechado", "sem-acao": "sem-acao"}[valor]
        estado["avaliacoes"][numero] = {"ultima": agora_iso(), "situacao": situacao, "nota": (resultado or {}).get("resumo", "")[:400]}
        if valor == "destino" and not any(str(frente["mapa"]) == numero for frente in estado["specs"]):
            issue = retrato["issues_abertas"].get(numero, {"rotulos": []})
            if "spec" in issue["rotulos"]:
                estado["specs"].append({"mapa": int(numero), "spec": int(numero), "etapa": "to-tickets", "nota": "spec com fatias faltando"})
            else:
                estado["specs"].append({"mapa": int(numero), "etapa": "to-spec", "nota": (resultado or {}).get("resumo", "")[:400]})
        return True
    if tipo == "prototipo":
        if valor not in RESULTADOS_DE_PROTOTIPO:
            return False
        numero = execucao["alvo"].split(":", 1)[1]
        if valor == "entregue" and not entrega_de_prototipo_confirmada(int(numero), detalhe, execucao.get("inicio")):
            return False
        estado.setdefault("prototipos", {})[numero] = {"ultima": agora_iso(), "situacao": valor,
                                                     "branch": detalhe.get("branch"), "nota": (resultado or {}).get("resumo", "")[:400]}
        if valor == "entregue":
            pedir_ao_humano(estado, f"#{numero}: protótipo pronto para a sua aprovação ({detalhe.get('comentario') or 'comentário no ticket'})",
                             execucao["nome"])
        return True
    if tipo == "melhorias":
        if valor == "melhorias-abertas":
            estado["melhorias_pendentes"] = False
            return True
        return False
    return False


def pr_da_branch_seguro(branch: str) -> Optional[Dict[str, Any]]:
    try:
        return pr_da_branch(CONFIGURACAO_ATUAL["repo"], branch)
    except FalhaDaFonte:
        return None


def issue_rotulos_seguro(numero: int) -> Optional[List[str]]:
    try:
        dados = gh_json(["issue", "view", str(numero), "--repo", CONFIGURACAO_ATUAL["repo"], "--json", "labels"])
        return [rotulo["name"] for rotulo in dados["labels"]]
    except (FalhaDaFonte, TypeError, KeyError):
        return None


def entrega_de_prototipo_confirmada(numero: int, detalhe: Dict[str, Any], desde: Optional[str]) -> bool:
    """A entrega vale só com a branch `prototype/*` publicada e um comentário no ticket depois do início da execução."""
    branch = str(detalhe.get("branch") or "")
    if not branch.startswith("prototype/"):
        return False
    if not rodar(["git", "ls-remote", "--heads", "origin", branch], tolerante=True).strip():
        return False
    inicio = ler_iso(desde)
    try:
        comentarios = gh_json(["issue", "view", str(numero), "--repo", CONFIGURACAO_ATUAL["repo"], "--json", "comments"])["comments"]
    except (FalhaDaFonte, TypeError, KeyError):
        return False
    return any(inicio is None or (ler_iso(comentario.get("createdAt")) or inicio) > inicio for comentario in comentarios)


CONFIGURACAO_ATUAL: Dict[str, Any] = {}


# ---------------------------------------------------------------- status para o humano


def escrever_status(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], acoes: List[Dict[str, Any]]) -> str:
    linhas = [f"# Torre autônoma — {agora().strftime('%d/%m %H:%M')}", ""]
    pendentes = [pedido for pedido in estado["para_o_humano"] if not pedido["feito"]]
    linhas.append(f"## Para o {humano()}")
    linhas += [f"- {pedido['texto']} ({pedido['origem']})" for pedido in pendentes] or ["- nada novo"]
    codigo = estado["codigo"]
    contas = contas_do_estado(estado)
    linhas += ["", "## Contas do Claude Code",
               f"- execuções abertas: {contas['contador']}; as contas 1 e 2 abrem e retomam, a em uso primeiro "
               f"(a Torre não abre execução com o Chrome local)",
               f"- última usada: conta {contas['em_uso']}"
               + "".join(f"; conta {conta} no limite até {prazo[11:16]}" for conta, prazo in sorted(contas["limitada_ate"].items()))]
    linhas += ["", "## Código", f"- fase: **{codigo['fase']}**"]
    if codigo.get("lote"):
        lote = codigo["lote"]
        linhas.append(f"- lote {lote['numero']}: {lote['issues']}; pares na {branch_base()} {lote['pares'] or 'nenhum'} (o CI local roda no fim do lote)")
    if codigo.get("ajustes"):
        linhas.append(f"- fila de ajustes: `{codigo['ajustes']['nome']}`" + (" (externa, só acompanha)" if codigo["ajustes"].get("externa") else ""))
    for fila in (codigo.get("par") or {}).get("filas", []):
        linhas.append(f"- `{fila['nome']}` {fila['issues']}: {'na ' + branch_base() if fila['feita'] else 'andando'}")
    linhas += ["", "## Execuções rodando"]
    rodando = execucoes_rodando(estado, TIPOS_DE_CODIGO | TIPOS_LATERAIS)
    linhas += [f"- `{execucao['nome']}` ({execucao['tipo']}), t{execucao['tentativa']}, sem saída há {round(minutos_desde(execucao['ultima_saida']))} min"
               for execucao in rodando] or ["- nenhuma"]
    linhas += ["", "## Próximo passo de cada frente"]
    linhas += [f"- **{acao['tipo']}** `{acao.get('nome', acao.get('alvo', ''))}`: {acao.get('motivo', '')}" for acao in acoes] or ["- nada a abrir agora"]
    linhas += ["", "## Laterais"]
    linhas += [f"- spec do mapa #{frente['mapa']}: {frente['etapa']}" for frente in estado["specs"]]
    linhas += [f"- #{numero}: {avaliacao['situacao']} ({avaliacao['ultima'][:16]})" for numero, avaliacao in sorted(estado["avaliacoes"].items())]
    linhas += ["", "## Bloqueios de watchdog (últimos 5)"]
    linhas += [f"- {bloqueio['quando'][:16]} `{bloqueio['watchdog']}` em `{bloqueio['execucao']}`: `{bloqueio['comando'][:120]}`" for bloqueio in estado["bloqueios"][-5:]] or ["- nenhum"]
    linhas += ["", f"## Fora da {branch_base()} (M2, varredura {str(estado['fora_da_dev']['quando'])[:16]})"]
    linhas += [f"- `{item['branch']}`: {len(item['so_na_branch'])} só na branch, {len(item['diferentes_da_dev'])} diferentes" for item in estado["fora_da_dev"]["itens"]] or ["- nada"]
    if estado.get("fim"):
        linhas += ["", "## FIM", estado["fim"]]
    texto = "\n".join(linhas) + "\n"
    ARQUIVO_STATUS.write_text(texto, encoding="utf-8")
    return texto


def conferir_fim(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], acoes: List[Dict[str, Any]],
                 inicio_da_volta: str = "") -> Optional[str]:
    if execucoes_rodando(estado, TIPOS_DE_CODIGO | TIPOS_LATERAIS):
        return None
    # A execução que terminou nesta volta pode ter criado issues que o retrato, tirado antes, ainda não vê.
    if inicio_da_volta and any((execucao.get("fim") or "") >= inicio_da_volta for execucao in estado["execucoes"].values()):
        return None
    if any(acao["tipo"] not in {"nota"} for acao in acoes):
        return None
    if estado["codigo"]["fase"] not in {"planejar-par"}:
        return None
    motivo_da_parada = parada_depois_do_lote(estado, configuracao)
    if motivo_da_parada:
        return motivo_da_parada
    sobras = []
    for issue in sorted(retrato["issues_abertas"].values(), key=lambda issue: issue["numero"]):
        if "ready-for-human" in issue["rotulos"]:
            continue
        motivo = motivo_de_fora(issue, configuracao)
        avaliacao = estado["avaliacoes"].get(str(issue["numero"]))
        if avaliacao:
            motivo = (motivo + "; " if motivo else "") + f"avaliação: {avaliacao['situacao']}"
        sobras.append(f"#{issue['numero']} ({motivo or 'sem ação automática'}) — {issue['titulo'][:70]}")
    return "Nada mais a abrir. Abertas que não são ready-for-human:\n" + "\n".join(f"- {sobra}" for sobra in sobras)


# ---------------------------------------------------------------- o laço


def uma_volta(configuracao: Dict[str, Any], estado: Dict[str, Any], melhorias: Dict[str, Any], ensaio: bool, so_lateral: bool, buscar: bool = True) -> List[Dict[str, Any]]:
    inicio_da_volta = agora_iso()
    retrato = tirar_retrato(configuracao, estado, buscar=buscar)
    retrato["mudancas_das_paradas"] = ler_mudancas_das_paradas(retrato, configuracao, estado, todas=ensaio)
    ciclo = ciclo_das_melhorias(melhorias, estado)
    if not ensaio:
        reabrir = acompanhar_execucoes(estado, retrato, configuracao, ciclo)
        reabrir_por_limite(estado, retrato, configuracao, ciclo)
        for item in reabrir:
            antiga = item["execucao"]
            acao = acao_de_reabertura(antiga, estado, retrato, configuracao)
            conta = None if acao and segurar_chrome_local(acao, estado, retrato, configuracao) else conta_disponivel(estado)
            if conta is None:
                antiga["situacao"] = "aguardando-conta"
                estado.setdefault("aguardando_conta", []).append(
                    {"nome": antiga["nome"], "tentativa": item["tentativa"], "continuacao": item["continuacao"],
                     "por_limite": bool(item.get("por_limite"))})
                continue
            if acao:
                lancar(acao, estado, ciclo, conta, tentativa=item["tentativa"], continuacao=item["continuacao"],
                       por_limite=bool(item.get("por_limite")))
    avancar_estado(estado, retrato, configuracao, melhorias)
    if minutos_desde(estado["fora_da_dev"]["quando"]) >= configuracao["minutos_entre_varreduras_fora_da_dev"]:
        try:
            itens = varrer_fora_da_dev(configuracao, retrato, estado)
            estado["fora_da_dev"] = {"quando": agora_iso(), "itens": itens}
            ciclo_das_melhorias(melhorias, estado)["M2_varreduras"].append(
                {"quando": agora_iso(), "itens": len(itens), "pesquisa_so_na_branch": sum(len(item["pesquisa_so_na_branch"]) for item in itens)})
        except FalhaDaFonte as erro:
            anotar(estado, f"varredura fora da {branch_base()} falhou: {erro}")
    acoes = planejar(estado, retrato, configuracao, melhorias)
    if so_lateral:
        acoes = [acao for acao in acoes if acao["tipo"] in TIPOS_LATERAIS]
        if any(execucao["tipo"] in TIPOS_LATERAIS for execucao in estado["execucoes"].values()):
            acoes = []
    if not ensaio:
        for acao in acoes:
            if "kickoff" in acao:
                if segurar_chrome_local(acao, estado, retrato, configuracao):
                    continue
                conta = conta_disponivel(estado)
                if conta is None:
                    break
                lancar(acao, estado, ciclo_das_melhorias(melhorias, estado), conta)
        # O fim vale só para esta volta: o de uma subida anterior não pode derrubar a Torre que acabou de subir.
        estado["fim"] = conferir_fim(estado, retrato, configuracao, acoes, inicio_da_volta) if not so_lateral else None
        escrever_status(estado, retrato, configuracao, acoes)
    else:
        imprimir_ensaio(estado, retrato, configuracao, acoes)
    return acoes


def reabrir_por_limite(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], ciclo: Dict[str, Any]) -> None:
    """Reabre as execuções que esperavam uma conta fora do limite, a mais antiga primeiro.

    A que precisa do Chrome local fica na fila sem segurar as seguintes; com a conta no limite, todas esperam."""
    fila_de_espera = estado.setdefault("aguardando_conta", [])
    seguem_esperando = []
    conta_no_limite = False
    for item in fila_de_espera:
        antiga = estado["execucoes"].get(item["nome"])
        if antiga is None or antiga["situacao"] != "aguardando-conta":
            continue
        if conta_no_limite:
            seguem_esperando.append(item)
            continue
        acao = acao_de_reabertura(antiga, estado, retrato, configuracao)
        if acao and segurar_chrome_local(acao, estado, retrato, configuracao):
            seguem_esperando.append(item)
            continue
        conta = conta_disponivel(estado)
        if conta is None:
            conta_no_limite = True
            seguem_esperando.append(item)
            continue
        if acao:
            lancar(acao, estado, ciclo, conta, tentativa=item["tentativa"], continuacao=item["continuacao"],
                   por_limite=item["por_limite"])
        else:
            antiga["situacao"] = "falhou"
    fila_de_espera[:] = seguem_esperando


def acao_de_reabertura(antiga: Dict[str, Any], estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    tipo, alvo = antiga["tipo"], antiga["alvo"]
    base = {"tipo": tipo, "alvo": alvo, "nome": antiga["nome"], "motivo": f"reabertura: {antiga.get('falha', 'continuação')}",
            **{chave: antiga[chave] for chave in ("extra", "avalia_mapa") if antiga.get(chave)}}
    if tipo == "fila":
        fila = next((fila for fila in (estado["codigo"].get("par") or {}).get("filas", []) if f"fila:{fila['nome']}" == alvo), None)
        if fila:
            return dict(base, kickoff=lambda nome: kickoff_fila(fila, estado["codigo"]["par"], nome))
    elif tipo == "ajustes" and estado["codigo"].get("ajustes"):
        ajustes = estado["codigo"]["ajustes"]
        return dict(base, kickoff=lambda nome: kickoff_ajustes(ajustes, estado["fora_da_dev"]["itens"], nome))
    elif tipo == "planejar-par":
        numero = int(alvo.split(":")[1])
        candidatas = candidatas_do_lote(retrato, configuracao, estado)
        semente = estado["codigo"].get("proximo_par")
        lote = estado["codigo"].get("lote")
        if not candidatas:
            return None
        return dict(base, candidatas=[issue["numero"] for issue in candidatas],
                    kickoff=lambda nome: kickoff_planejar_par(numero, candidatas, semente, nome, lote))
    elif tipo == "spec":
        _, mapa, etapa = alvo.split(":")
        frente = next((frente for frente in estado["specs"] if str(frente["mapa"]) == mapa and frente["etapa"] == etapa), None)
        if frente:
            return dict(base, kickoff=lambda nome: kickoff_spec(frente, nome))
    elif tipo == "triagem":
        triagem = candidatas_de_triagem(retrato, configuracao)
        if triagem:
            return dict(base, kickoff=lambda nome: kickoff_triagem(triagem, nome))
    elif tipo == "avaliar":
        issue = retrato["issues_abertas"].get(alvo.split(":")[1])
        if issue:
            return dict(base, kickoff=lambda nome: kickoff_avaliar(dict(issue, ultima=""), nome))
    elif tipo == "prototipo":
        issue = retrato["issues_abertas"].get(alvo.split(":")[1])
        if issue and not prototipo_parado():
            return dict(base, kickoff=lambda nome: kickoff_prototipo(dict(issue, ultima=""), nome))
    elif tipo == "melhorias":
        return None
    return None


def imprimir_ensaio(estado: Dict[str, Any], retrato: Dict[str, Any], configuracao: Dict[str, Any], acoes: List[Dict[str, Any]]) -> None:
    codigo = estado["codigo"]
    print("== ENSAIO A SECO: nada foi aberto ==")
    print(f"retrato: {len(retrato['issues_abertas'])} issues abertas, {len(retrato['branches'])} branches")
    print(f"código: fase {codigo['fase']}; lote {codigo.get('lote')}; ajustes {codigo.get('ajustes')}; par {codigo.get('par')}; próximo par {codigo.get('proximo_par')}")
    for nome, pr in retrato["prs_das_integracoes"].items():
        print(f"  PR de {nome}: {pr}")
    print("specs:", estado["specs"])
    print("candidatas de código:", [issue["numero"] for issue in candidatas_de_codigo(retrato, configuracao, estado)])
    print("candidatas do lote:", [issue["numero"] for issue in candidatas_do_lote(retrato, configuracao, estado)])
    print("candidatas de triagem:", [issue["numero"] for issue in candidatas_de_triagem(retrato, configuracao)])
    print("fila de avaliação:", [issue["numero"] for issue in candidatas_de_avaliacao(retrato, configuracao, estado)])
    print("paradas fora da avaliação:")
    for numero, avaliacao in sorted(estado["avaliacoes"].items(), key=lambda par_do_estado: int(par_do_estado[0])):
        issue = retrato["issues_abertas"].get(numero)
        if issue is None or motivo_de_fora(issue, configuracao):
            continue
        ultima_mudanca = retrato["mudancas_das_paradas"].get(numero)
        espera = espera_da_parada(avaliacao, ultima_mudanca, configuracao)
        if espera:
            mudanca_local = ler_iso(ultima_mudanca).astimezone().isoformat(timespec="minutes") if ultima_mudanca else "não lida"
            print(f"  #{numero} {avaliacao['situacao']}: {espera} (avaliada {avaliacao['ultima'][:16]}, última mudança {mudanca_local[:16]})")
    fora = [f"#{issue['numero']} ({motivo_de_fora(issue, configuracao)})" for issue in retrato["issues_abertas"].values() if motivo_de_fora(issue, configuracao)]
    print("fora de escopo:", ", ".join(sorted(fora, key=lambda texto: int(texto[1:].split(" ")[0]))))
    print(f"fora da {branch_base()} (M2): {len(estado['fora_da_dev']['itens'])} branches")
    for item in estado["fora_da_dev"]["itens"]:
        print(f"  {item['branch']}: só na branch {item['so_na_branch'][:4]}, diferentes {item['diferentes_da_dev'][:4]}")
    print("abriria agora:")
    for acao in acoes:
        print(f"  - {acao['tipo']} {acao.get('nome', acao.get('alvo', ''))}: {acao.get('motivo', '')}")


def segurar_pid() -> None:
    if ARQUIVO_PID.exists():
        try:
            pid_anterior = int(ARQUIVO_PID.read_text().strip())
            os.kill(pid_anterior, 0)
            if "torre.py" in rodar(["ps", "-p", str(pid_anterior), "-o", "command="], tolerante=True):
                sys.exit(f"Outra Torre já roda (pid {pid_anterior}). Pare-a antes: touch {ARQUIVO_PARAR}")
        except (ValueError, ProcessLookupError, PermissionError):
            pass
    ARQUIVO_PID.write_text(str(os.getpid()))


def carregar_configuracao(configuracao_lida: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """A configuração do projeto com os padrões, posta em `CONFIGURACAO_ATUAL`, e as linhas do log da subida: o padrão
    usado em cada chave que falta e o passo que a Torre pula. ValueError com a chave quando a Torre não pode subir."""
    if not isinstance(configuracao_lida, dict):
        raise ValueError(f"sem configuração em {ARQUIVO_CONFIGURACAO}; copie o `configuracao.exemplo.json` da skill para lá "
                         "e ajuste cada chave (SKILL.md, *Configuração*)")
    faltam = chaves_obrigatorias_que_faltam(configuracao_lida)
    if faltam:
        raise ValueError(f"falta na {ARQUIVO_CONFIGURACAO}: " + "; ".join(faltam))
    configuracao, padroes_usados = com_valores_padrao(configuracao_lida)
    CONFIGURACAO_ATUAL.clear()
    CONFIGURACAO_ATUAL.update(configuracao)
    contas_da_torre()
    arquivo_de_settings = settings_das_execucoes()
    if arquivo_de_settings and not arquivo_de_settings.exists():
        raise ValueError(f"settings_das_execucoes aponta para {arquivo_de_settings}, que não existe")
    return configuracao, padroes_usados + avisos_da_configuracao(configuracao)


def principal() -> None:
    analisador = argparse.ArgumentParser(description="Torre de controle autônoma do método StackLabs")
    analisador.add_argument("--ensaio", action="store_true", help="imprime o que abriria agora, sem abrir nada nem gravar estado")
    analisador.add_argument("--uma-lateral", action="store_true", help="abre só a próxima execução lateral e acompanha até ela terminar")
    analisador.add_argument("--sem-fetch", action="store_true", help="não roda git fetch (só no ensaio)")
    argumentos = analisador.parse_args()

    try:
        configuracao, linhas_da_subida = carregar_configuracao(ler_json(ARQUIVO_CONFIGURACAO, None))
    except ValueError as erro:
        sys.exit(f"A Torre não sobe: {erro}")
    for linha_da_subida in linhas_da_subida:
        registrar(linha_da_subida)
    for pasta in (PASTA_TORRE, PASTA_EXECUCOES, PASTA_RESULTADOS, PASTA_PARES):
        pasta.mkdir(parents=True, exist_ok=True)
    estado = migrar_estado(ler_json(ARQUIVO_ESTADO, None) or estado_inicial(configuracao))
    melhorias = carregar_melhorias(estado)

    if argumentos.ensaio:
        uma_volta(configuracao, copy.deepcopy(estado), copy.deepcopy(melhorias), ensaio=True, so_lateral=False, buscar=not argumentos.sem_fetch)
        return

    segurar_pid()
    registrar(f"Torre no ar (pid {os.getpid()}); estado em {ARQUIVO_ESTADO}")
    lateral_aberta: Optional[str] = None
    try:
        while True:
            if ARQUIVO_PARAR.exists():
                registrar("achou o arquivo PARAR: a Torre sai; as execuções em curso seguem e são retomadas na próxima subida")
                break
            try:
                acoes = uma_volta(configuracao, estado, melhorias, ensaio=False, so_lateral=argumentos.uma_lateral)
            except FalhaDaFonte as erro:
                anotar(estado, f"a fonte falhou nesta volta: {erro}")
                acoes = []
            except Exception as erro:  # a Torre não cai por um evento inesperado: registra e segue
                anotar(estado, f"erro inesperado nesta volta: {type(erro).__name__}: {erro}")
                acoes = []
            gravar_json(ARQUIVO_ESTADO, estado)
            gravar_json(ARQUIVO_MELHORIAS, melhorias)
            if argumentos.uma_lateral:
                if lateral_aberta is None:
                    abertas = [acao["nome"] for acao in acoes if acao["tipo"] in TIPOS_LATERAIS and "kickoff" in acao]
                    lateral_aberta = abertas[0] if abertas else None
                    if lateral_aberta is None:
                        registrar("nenhuma lateral a abrir")
                        break
                execucao = estado["execucoes"].get(lateral_aberta)
                if execucao and execucao["situacao"] not in {"rodando"}:
                    registrar(f"{lateral_aberta} terminou: {execucao['situacao']}")
                    if execucao["situacao"] in {"concluida", "precisa-do-humano"}:
                        break
            if estado.get("fim"):
                registrar("FIM: " + estado["fim"].splitlines()[0])
                break
            time.sleep(configuracao["intervalo_segundos"])
    finally:
        gravar_json(ARQUIVO_ESTADO, estado)
        gravar_json(ARQUIVO_MELHORIAS, melhorias)
        if ARQUIVO_PID.exists() and ARQUIVO_PID.read_text().strip() == str(os.getpid()):
            ARQUIVO_PID.unlink()


if __name__ == "__main__":
    principal()
