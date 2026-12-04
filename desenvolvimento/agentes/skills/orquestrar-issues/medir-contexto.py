#!/usr/bin/env python3
"""Tokens de contexto da última resposta, lidos da transcrição da sessão do Claude Code.

uso: medir-contexto.py principal | implementador

`principal` é a transcrição desta sessão; `implementador` é a do subagente desse tipo mexida por último
na sessão. Imprime `<tokens> <caminho da transcrição>`. O orquestrador roda antes de cada subagente e
passa a rodada em 300 mil ou mais (`/orquestrar-issues`, passo 4): na execução headless o aviso do
watchdog não chega.

Saída 0 com a medida; 1 quando não há transcrição ou uso de tokens; 2 fora de uma sessão do Claude Code
(sem `CLAUDE_CODE_SESSION_ID`) ou com o argumento errado.
"""
import json
import os
import sys
from pathlib import Path

CAMPOS_DE_ENTRADA = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
ALVOS = ("principal", "implementador")


def tokens_da_ultima_resposta(transcricao: Path) -> int:
    tokens = 0
    for linha in transcricao.read_text(errors="replace").splitlines():
        if '"usage"' not in linha:
            continue
        try:
            registro = json.loads(linha)
        except json.JSONDecodeError:  # a última linha pode estar sendo gravada agora
            continue
        mensagem = registro.get("message")
        uso = mensagem.get("usage") if isinstance(mensagem, dict) else None
        if uso:
            tokens = sum(uso.get(campo) or 0 for campo in CAMPOS_DE_ENTRADA) or tokens
    return tokens


def eh_implementador(transcricao: Path) -> bool:
    ficha = transcricao.with_suffix(".meta.json")
    return ficha.exists() and json.loads(ficha.read_text()).get("agentType") == "implementador"


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    alvo = sys.argv[1] if len(sys.argv) == 2 else ""
    id_sessao = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if alvo not in ALVOS or not id_sessao:
        print("uso: medir-contexto.py principal|implementador (dentro de uma sessão do Claude Code)", file=sys.stderr)
        return 2
    casa_do_claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    if alvo == "principal":
        transcricoes = list(casa_do_claude.glob(f"projects/*/{id_sessao}.jsonl"))
    else:
        subagentes = casa_do_claude.glob(f"projects/*/{id_sessao}/subagents/**/agent-*.jsonl")
        transcricoes = [transcricao for transcricao in subagentes if eh_implementador(transcricao)]
    if not transcricoes:
        print(f"nenhuma transcrição de {alvo} da sessão {id_sessao} em {casa_do_claude}/projects", file=sys.stderr)
        return 1
    mais_recente = max(transcricoes, key=lambda transcricao: transcricao.stat().st_mtime)
    tokens = tokens_da_ultima_resposta(mais_recente)
    if not tokens:
        print(f"sem uso de tokens em {mais_recente}", file=sys.stderr)
        return 1
    print(f"{tokens} {mais_recente}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
