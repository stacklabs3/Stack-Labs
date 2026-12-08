"""Testes da Torre: o `--settings` do `lancar`, o protótipo parado, as contas da configuração, o reaproveitamento de
worktree, a parada depois do lote, o ambiente do CI local, a configuração do excurfly (os mesmos comandos de antes da
skill) e as chaves opcionais (sem elas a Torre pula o passo e avisa). Rodam sobre pastas temporárias, sem gh, sem rede e
sem tocar no checkout em que estão.

    python3 .claude/skills/torre/testes/test_torre.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

PASTA_DOS_TESTES = Path(__file__).resolve().parent
PASTA_DA_TORRE = PASTA_DOS_TESTES.parent
# A raiz do projeto dos testes é uma pasta vazia: a Torre não lê nem grava o checkout em que a skill está.
RAIZ_DOS_TESTES = Path(tempfile.mkdtemp(prefix="torre-raiz-"))
os.environ["TORRE_RAIZ"] = str(RAIZ_DOS_TESTES)
especificacao = importlib.util.spec_from_file_location("torre", PASTA_DA_TORRE / "torre.py")
torre = importlib.util.module_from_spec(especificacao)
sys.modules["torre"] = torre
especificacao.loader.exec_module(torre)
torre.registrar = lambda mensagem: None  # o log da Torre não interessa aqui; o estado guarda as anotações
sys.path.insert(0, str(PASTA_DOS_TESTES))
import comandos_dos_kickoffs  # noqa: E402  (depende do sys.path acima)

SETTINGS_DO_PILOTO = ".claude/torre/settings-piloto.json"
# As chaves sem as quais a Torre não sobe, com valores de exemplo.
CONFIGURACAO_MINIMA = {"repo": "dono/projeto", "branch_base": "main", "comando_integrar": "scripts/integrar.sh"}


def estado_vazio() -> Dict[str, Any]:
    return {"execucoes": {}, "historico": [], "eventos": [], "para_o_humano": [], "codigo": {"par": None}}


def melhorias_vazias() -> Dict[str, int]:
    return {"M3_copias_de_acessos": 0, "M4_execucoes_com_busca": 0, "M7_execucoes_de_wayfinder": 0}


def git(argumentos: List[str], cwd: Path) -> str:
    return subprocess.run(["git", *argumentos], cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


def ler_fixture(nome_do_arquivo: str) -> Any:
    return json.loads((PASTA_DOS_TESTES / nome_do_arquivo).read_text(encoding="utf-8"))


class ComConfiguracao(unittest.TestCase):
    """Cada teste começa com a configuração do excurfly só nas chaves obrigatórias e a devolve como estava."""

    def setUp(self) -> None:
        self.configuracao_original = dict(torre.CONFIGURACAO_ATUAL)
        torre.CONFIGURACAO_ATUAL.clear()
        torre.CONFIGURACAO_ATUAL.update({"repo": "stacklabs3/excurfly", "branch_base": "dev",
                                         "comando_integrar": "scripts/agents/integrar-item.sh",
                                         "comando_ci_local": "scripts/ci-local.sh"})

    def tearDown(self) -> None:
        torre.CONFIGURACAO_ATUAL.clear()
        torre.CONFIGURACAO_ATUAL.update(self.configuracao_original)


class LancarComSettings(ComConfiguracao):
    def setUp(self) -> None:
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix="torre-lancar-"))
        self.worktree = self.pasta / "worktree"
        self.worktree.mkdir()
        self.remendos = [
            mock.patch.object(torre, "RAIZ", self.pasta),
            mock.patch.object(torre, "PASTA_EXECUCOES", self.pasta / "execucoes"),
            mock.patch.object(torre, "PASTA_RESULTADOS", self.pasta / "resultados"),
            mock.patch.object(torre, "preparar_worktree", return_value=self.worktree),
            mock.patch.object(torre.subprocess, "Popen"),
        ]
        for remendo in self.remendos:
            remendo.start()
        self.preparar = torre.preparar_worktree
        self.popen = torre.subprocess.Popen
        self.popen.return_value.pid = 4242

    def tearDown(self) -> None:
        for remendo in reversed(self.remendos):
            remendo.stop()
        super().tearDown()

    def lancar(self, tipo: str = "fila", **parametros: Any) -> None:
        acao = {"tipo": tipo, "alvo": f"{tipo}:x", "nome": f"{tipo}-x", "kickoff": lambda nome: f"kickoff de {nome}"}
        torre.lancar(acao, estado_vazio(), melhorias_vazias(), "1", **parametros)

    def comando_e_ambiente(self) -> tuple:
        chamada = self.popen.call_args
        return chamada.args[0], chamada.kwargs["env"]

    def test_com_a_chave_toda_execucao_nova_sobe_com_o_settings_e_sem_conectores(self) -> None:
        torre.CONFIGURACAO_ATUAL["settings_das_execucoes"] = SETTINGS_DO_PILOTO
        for tipo in ("fila", "ajustes", "planejar-par", "triagem", "avaliar", "spec"):
            self.lancar(tipo)
            comando, ambiente = self.comando_e_ambiente()
            indice = comando.index("--settings")
            self.assertEqual(comando[indice + 1], str(self.pasta / SETTINGS_DO_PILOTO), tipo)
            self.assertEqual(ambiente.get("ENABLE_CLAUDEAI_MCP_SERVERS"), "false", tipo)

    def test_com_a_chave_a_retomada_sobe_com_o_settings_na_propria_worktree(self) -> None:
        torre.CONFIGURACAO_ATUAL["settings_das_execucoes"] = SETTINGS_DO_PILOTO
        for parametros in ({"tentativa": 2}, {"continuacao": 1}, {"por_limite": True}):
            self.lancar(**parametros)
            comando, ambiente = self.comando_e_ambiente()
            self.assertIn("--settings", comando, parametros)
            self.assertEqual(ambiente.get("ENABLE_CLAUDEAI_MCP_SERVERS"), "false", parametros)
            self.assertFalse(self.preparar.call_args.kwargs["nova"], parametros)

    def test_a_execucao_nova_pede_a_worktree_como_nova(self) -> None:
        self.lancar()
        self.assertTrue(self.preparar.call_args.kwargs["nova"])

    def test_toda_execucao_sobe_em_medium_mesmo_com_outro_esforco_no_ambiente_de_quem_subiu(self) -> None:
        with mock.patch.dict(os.environ, {"CLAUDE_EFFORT": "high"}):
            for tipo in ("fila", "ajustes", "planejar-par", "triagem", "avaliar", "spec"):
                for parametros in ({}, {"tentativa": 2}, {"continuacao": 1}, {"por_limite": True}):
                    self.lancar(tipo, **parametros)
                    _, ambiente = self.comando_e_ambiente()
                    self.assertEqual(ambiente.get("CLAUDE_EFFORT"), "medium", (tipo, parametros))

    def test_sem_a_chave_nada_muda_no_comando(self) -> None:
        self.lancar()
        comando, ambiente = self.comando_e_ambiente()
        self.assertNotIn("--settings", comando)
        self.assertEqual(ambiente.get("ENABLE_CLAUDEAI_MCP_SERVERS"), os.environ.get("ENABLE_CLAUDEAI_MCP_SERVERS"))


class PrototipoParado(ComConfiguracao):
    def setUp(self) -> None:
        super().setUp()
        torre.CONFIGURACAO_ATUAL.update({"horas_para_reavaliar_parado": 12, "issues_fora": {}, "rotulos_fora": []})
        self.ticket = {"numero": 1800, "titulo": "Protótipo da tela", "rotulos": [torre.ROTULO_DE_PROTOTIPO]}
        self.retrato = {"issues_abertas": {"1800": self.ticket}}
        self.estado = estado_vazio()
        self.estado.update({"melhorias_pendentes": False, "specs": [], "prototipos": {}, "avaliacoes": {}})

    def lateral(self) -> Any:
        with mock.patch.object(torre, "candidatas_de_triagem", return_value=[]), \
             mock.patch.object(torre, "candidatas_de_avaliacao", return_value=[]):
            return torre.proxima_lateral(self.estado, self.retrato, torre.CONFIGURACAO_ATUAL, {"ciclos": {}}, set())

    def test_sem_a_chave_o_prototipo_abre(self) -> None:
        self.assertEqual(self.lateral()["tipo"], "prototipo")

    def test_com_a_chave_o_prototipo_nao_abre_nem_na_retomada(self) -> None:
        torre.CONFIGURACAO_ATUAL["settings_das_execucoes"] = SETTINGS_DO_PILOTO
        self.assertIsNone(self.lateral())
        antiga = {"tipo": "prototipo", "alvo": "prototipo:1800", "nome": "prototipo-1800"}
        self.assertIsNone(torre.acao_de_reabertura(antiga, self.estado, self.retrato, torre.CONFIGURACAO_ATUAL))

    def test_com_a_chave_o_planejamento_anota_o_motivo_uma_vez(self) -> None:
        torre.CONFIGURACAO_ATUAL.update({"settings_das_execucoes": SETTINGS_DO_PILOTO, "max_laterais": 1, "grillings_extras": 0})
        self.estado["codigo"] = {"fase": "espera", "par": None}
        for _ in range(2):
            with mock.patch.object(torre, "candidatas_de_triagem", return_value=[]), \
                 mock.patch.object(torre, "candidatas_de_avaliacao", return_value=[]):
                acoes = torre.planejar(self.estado, self.retrato, torre.CONFIGURACAO_ATUAL, {"ciclos": {}})
        notas = [acao["motivo"] for acao in acoes if acao["tipo"] == "nota"]
        self.assertTrue(any("protótipo parado" in nota and "1800" in nota for nota in notas))
        self.assertFalse(any(acao["tipo"] == "prototipo" for acao in acoes))
        self.assertEqual(sum("protótipo parado" in evento["texto"] for evento in self.estado["eventos"]), 1)


class BranchesAContinuar(ComConfiguracao):
    def kickoff(self, issues: List[int]) -> str:
        fila = {"nome": "fila-a-servidor", "lado": "servidor", "issues": issues}
        return torre.kickoff_fila(fila, {"numero": 44, "filas": [fila]}, "fila-a-servidor")

    def test_a_fila_aponta_so_a_branch_das_issues_dela(self) -> None:
        torre.CONFIGURACAO_ATUAL["branches_a_continuar"] = {
            "2965": {"branch": "issue/2965-remarcar-dono-confirma", "nota": "devolvida no ciclo 2"},
            "2967": {"branch": "issue/2967-encerrar-vendas-operacoes"},
        }
        kickoff = self.kickoff([2965, 2966])
        self.assertIn("#2965: `issue/2965-remarcar-dono-confirma`. devolvida no ciclo 2", kickoff)
        self.assertIn("Continuar das branches empurradas", kickoff)
        self.assertNotIn("issue/2967-encerrar-vendas-operacoes", kickoff)

    def test_sem_a_chave_a_fila_nao_fala_de_branch_a_continuar(self) -> None:
        self.assertNotIn("Continuar das branches empurradas", self.kickoff([2965, 2967]))


class ContasDaConfiguracao(ComConfiguracao):
    def test_so_a_conta_1_mesmo_com_a_conta_2_no_estado(self) -> None:
        torre.CONFIGURACAO_ATUAL["contas_da_torre"] = ["1"]
        estado = estado_vazio()
        estado["contas"] = {"em_uso": "2", "limitada_ate": {}, "contador": 0}
        self.assertEqual(torre.conta_disponivel(estado), "1")

    def test_com_a_unica_conta_no_limite_a_torre_espera_e_avisa(self) -> None:
        torre.CONFIGURACAO_ATUAL["contas_da_torre"] = ["1"]
        estado = estado_vazio()
        torre.marcar_limite(estado, "1", "You've hit your 5-hour limit · resets 11:59pm (America/Sao_Paulo)")
        with mock.patch.object(torre, "agora", return_value=torre.agora().replace(hour=12, minute=0)):
            self.assertIsNone(torre.conta_disponivel(estado))
        avisos = [pedido["texto"] for pedido in estado["para_o_humano"]]
        self.assertTrue(any(aviso.startswith("A conta da Torre está no limite") and "conta 1" in aviso for aviso in avisos))
        self.assertFalse(any("conta 2" in aviso for aviso in avisos))

    def test_sem_contas_da_torre_valem_todas_as_de_contas_do_claude_e_a_segunda_cobre_o_limite(self) -> None:
        torre.CONFIGURACAO_ATUAL["contas_do_claude"] = {"1": None, "2": "~/.claude-conta2"}
        estado = estado_vazio()
        torre.marcar_limite(estado, "1", "You've hit your 5-hour limit · resets 11:59pm (America/Sao_Paulo)")
        with mock.patch.object(torre, "agora", return_value=torre.agora().replace(hour=12, minute=0)):
            self.assertEqual(torre.conta_disponivel(estado), "2")

    def test_conta_sem_pasta_conhecida_e_recusada(self) -> None:
        torre.CONFIGURACAO_ATUAL["contas_da_torre"] = ["3"]
        with self.assertRaises(ValueError):
            torre.contas_da_torre()

    def test_sem_contas_do_claude_so_a_conta_padrao(self) -> None:
        self.assertEqual(torre.contas_da_torre(), ["1"])
        torre.CONFIGURACAO_ATUAL["contas_da_torre"] = ["1", "2"]
        with self.assertRaises(ValueError):
            torre.contas_da_torre()

    def test_a_conta_com_pasta_sobe_com_o_config_dir_expandido(self) -> None:
        torre.CONFIGURACAO_ATUAL["contas_do_claude"] = {"1": None, "2": "~/.claude-conta2"}
        self.assertEqual(torre.ambiente_da_conta("2")["CLAUDE_CONFIG_DIR"], str(Path("~/.claude-conta2").expanduser()))
        self.assertNotIn("CLAUDE_CONFIG_DIR", torre.ambiente_da_conta("1"))


class ReaproveitarWorktree(ComConfiguracao):
    """Um repositório com origem própria numa pasta temporária; a `origin/dev` anda um commit depois de cada worktree."""

    def setUp(self) -> None:
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix="torre-worktree-"))
        origem = self.pasta / "origem.git"
        git(["init", "--bare", "-b", "dev", str(origem)], self.pasta)
        self.raiz = self.pasta / "checkout"
        git(["clone", str(origem), str(self.raiz)], self.pasta)
        for chave, valor in (("user.name", "Torre"), ("user.email", "torre@exemplo.test"), ("commit.gpgsign", "false"),
                             ("core.hooksPath", "/dev/null")):
            git(["config", chave, valor], self.raiz)
        git(["switch", "-c", "dev"], self.raiz)
        self.commit_e_push("primeiro")
        self.worktrees = self.raiz / ".claude" / "worktrees"
        self.remendos = [
            mock.patch.object(torre, "RAIZ", self.raiz),
            mock.patch.object(torre, "PASTA_WORKTREES", self.worktrees),
            mock.patch.object(torre, "ARQUIVO_ACESSOS", self.pasta / "sem-acessos.json"),
        ]
        for remendo in self.remendos:
            remendo.start()
        self.estado = estado_vazio()

    def tearDown(self) -> None:
        for remendo in reversed(self.remendos):
            remendo.stop()
        super().tearDown()

    def commit_e_push(self, texto: str) -> str:
        (self.raiz / "arquivo.txt").write_text(texto, encoding="utf-8")
        git(["add", "arquivo.txt"], self.raiz)
        git(["commit", "-m", texto], self.raiz)
        git(["push", "-q", "origin", "dev"], self.raiz)
        return git(["rev-parse", "origin/dev"], self.raiz)

    def preparar(self, nova: bool = True) -> Path:
        return torre.preparar_worktree("fila-a", melhorias_vazias(), self.estado, nova=nova)

    def worktree_velha(self) -> Path:
        caminho = self.preparar()
        self.dev_nova = self.commit_e_push("segundo")
        return caminho

    def test_sem_worktree_nasce_destacada_na_origin_dev(self) -> None:
        caminho = self.preparar()
        self.assertEqual(caminho, self.worktrees / "torre-fila-a")
        self.assertEqual(git(["rev-parse", "HEAD"], caminho), git(["rev-parse", "origin/dev"], self.raiz))

    def test_limpa_e_destacada_vai_para_a_origin_dev(self) -> None:
        caminho = self.worktree_velha()
        self.assertEqual(self.preparar(), caminho)
        self.assertEqual(git(["rev-parse", "HEAD"], caminho), self.dev_nova)

    def assert_nao_toca(self, caminho: Path, cabeca: str, motivo: str) -> None:
        nova_pasta = self.preparar()
        self.assertEqual(nova_pasta, self.worktrees / "torre-fila-a-2")
        self.assertEqual(git(["rev-parse", "HEAD"], nova_pasta), self.dev_nova)
        self.assertEqual(git(["rev-parse", "HEAD"], caminho), cabeca)
        self.assertTrue(any(motivo in evento["texto"] for evento in self.estado["eventos"]))

    def test_com_mudanca_nao_commitada_fica_como_esta_e_usa_outra_pasta(self) -> None:
        caminho = self.worktree_velha()
        (caminho / "rascunho.md").write_text("trabalho não salvo", encoding="utf-8")
        self.assert_nao_toca(caminho, git(["rev-parse", "HEAD"], caminho), "mudança não commitada")
        self.assertTrue((caminho / "rascunho.md").exists())

    def test_numa_branch_fica_como_esta_e_usa_outra_pasta(self) -> None:
        caminho = self.worktree_velha()
        git(["switch", "-c", "issue/1-trabalho"], caminho)
        self.assert_nao_toca(caminho, git(["rev-parse", "HEAD"], caminho), "numa branch")

    def test_com_commit_fora_do_remoto_fica_como_esta_e_usa_outra_pasta(self) -> None:
        caminho = self.worktree_velha()
        (caminho / "local.txt").write_text("só aqui", encoding="utf-8")
        git(["add", "local.txt"], caminho)
        git(["commit", "-m", "só local"], caminho)
        self.assert_nao_toca(caminho, git(["rev-parse", "HEAD"], caminho), "commit fora de branch remota")

    def test_a_retomada_segue_na_worktree_da_execucao_anterior_sem_mexer(self) -> None:
        caminho = self.worktree_velha()
        cabeca = git(["rev-parse", "HEAD"], caminho)
        (caminho / "rascunho.md").write_text("em andamento", encoding="utf-8")
        self.estado["execucoes"]["fila-a"] = {"cwd": str(caminho)}
        self.assertEqual(self.preparar(nova=False), caminho)
        self.assertEqual(git(["rev-parse", "HEAD"], caminho), cabeca)
        self.assertTrue((caminho / "rascunho.md").exists())


class PararDepoisDoLote(ComConfiguracao):
    """Com `parar_depois_do_lote`, a Torre fecha esse lote (e a fila de ajustes dele) e não abre o seguinte."""

    def setUp(self) -> None:
        super().setUp()
        self.retrato = {"issues_abertas": {}}
        self.remendo = mock.patch.object(torre, "candidatas_de_codigo", return_value=[{"numero": 2989}, {"numero": 3045}])
        self.remendo.start()

    def tearDown(self) -> None:
        self.remendo.stop()
        super().tearDown()

    def estado_depois_do_lote(self, numero_do_ultimo_lote: int) -> Dict[str, Any]:
        estado = estado_vazio()
        estado["avaliacoes"] = {}
        estado["codigo"] = {"fase": "planejar-par", "lote": None, "ajustes": None, "par": None, "proximo_par": {"numero": 51},
                            "ultimo_lote": {"numero": numero_do_ultimo_lote, "fora": [], "mesclou": True}}
        return estado

    def test_sem_a_chave_abre_o_lote_seguinte(self) -> None:
        estado = self.estado_depois_do_lote(19)
        lote = torre.abrir_lote(estado, self.retrato, {"tamanho_do_lote": 10})
        self.assertEqual(lote["numero"], 20)
        self.assertIsNone(torre.parada_depois_do_lote(estado, {}))

    def test_abre_o_lote_da_parada(self) -> None:
        estado = self.estado_depois_do_lote(19)
        lote = torre.abrir_lote(estado, self.retrato, {"tamanho_do_lote": 10, "parar_depois_do_lote": 20})
        self.assertEqual(lote["issues"], [2989, 3045])

    def test_depois_do_lote_da_parada_nao_abre_e_termina(self) -> None:
        configuracao = {"tamanho_do_lote": 10, "parar_depois_do_lote": 20}
        estado = self.estado_depois_do_lote(20)
        torre.avancar_estado(estado, self.retrato, configuracao, melhorias_vazias())
        self.assertIsNone(estado["codigo"]["lote"])
        self.assertEqual(estado["codigo"]["fase"], "planejar-par")
        fim = torre.conferir_fim(estado, self.retrato, configuracao, [])
        self.assertTrue(fim.startswith("Parada pedida: o lote 20 fechou"))

    def test_com_a_fila_de_ajustes_do_lote_aberta_nao_termina(self) -> None:
        configuracao = {"tamanho_do_lote": 10, "parar_depois_do_lote": 20}
        estado = self.estado_depois_do_lote(20)
        estado["codigo"]["ajustes"] = {"nome": "ajustes-lote-20-0412"}
        self.assertIsNone(torre.parada_depois_do_lote(estado, configuracao))


class FilaDeSobrasMesclada(ComConfiguracao):
    """A fila de sobras mesclada não reabre com o mesmo nome na mesma volta, pelas branches que ela já tratou (o laço da
    ajustes-sobras-2-0812, 08/12/2026: quatro execuções depois do merge da #3101)."""

    def test_depois_do_merge_a_volta_nao_reabre_a_fila_de_sobras(self) -> None:
        branches = {"chore/torre-chrome-conta-1": "abc123", "issue/884-politica-de-cookies": "def456"}
        estado = estado_vazio()
        estado.update({"avaliacoes": {}, "ciclo": 0})
        estado["fora_da_dev"] = {"itens": [{"branch": branch, "so_na_branch": ["arquivo.md"], "diferentes_da_dev": [],
                                            "pesquisa_so_na_branch": []} for branch in branches]}
        estado["codigo"] = {"fase": "ajustes", "lote": None, "par": None, "proximo_par": {"numero": 2},
                            "ultimo_lote": {"numero": 1, "fora": [], "mesclou": True},
                            "ajustes": {"nome": "ajustes-sobras-2-0812", "externa": False,
                                        "aberta_em": "2026-12-08T17:39:00-03:00", "filas_do_par": []}}
        retrato = {"issues_abertas": {}, "branches": branches,
                   "prs_das_integracoes": {"integracao/ajustes-sobras-2-0812": {
                       "state": "MERGED", "baseRefName": "dev", "createdAt": "2026-12-08T17:44:00-03:00"}}}
        with mock.patch.object(torre, "candidatas_do_lote", return_value=[]), \
             mock.patch.object(torre, "candidatas_de_codigo", return_value=[]), \
             mock.patch.object(torre, "issues_de_ajustes_abertas", return_value=[]):
            torre.avancar_estado(estado, retrato, {}, melhorias_vazias())
            acoes = torre.planejar(estado, retrato, {"max_laterais": 0}, melhorias_vazias())
        self.assertIsNone(estado["codigo"]["ajustes"])
        self.assertEqual(estado["codigo"]["fase"], "planejar-par")
        self.assertEqual([acao for acao in acoes if acao["tipo"] == "ajustes"], [])


class AmbienteDoCiLocalNosAjustes(ComConfiguracao):
    """A configuração leva variáveis ao CI local da fila de ajustes (no excurfly, dois jobs e a amostra da memória)."""

    AJUSTES = {"nome": "ajustes-lote-20-0412", "filas_do_lote": ["fila-bw"]}

    def test_com_a_chave_o_kickoff_manda_rodar_com_as_variaveis(self) -> None:
        torre.CONFIGURACAO_ATUAL["ambiente_do_ci_local_nos_ajustes"] = {"CI_LOCAL_JOBS_POR_VEZ": "2", "CI_LOCAL_AMOSTRA_DA_MEMORIA": "5"}
        kickoff = torre.kickoff_ajustes(self.AJUSTES, [], "ajustes-lote-20")
        self.assertIn("`CI_LOCAL_JOBS_POR_VEZ=2 CI_LOCAL_AMOSTRA_DA_MEMORIA=5` na frente do comando", kickoff)

    def test_sem_a_chave_o_kickoff_fica_como_era(self) -> None:
        kickoff = torre.kickoff_ajustes(self.AJUSTES, [], "ajustes-lote-20")
        self.assertNotIn("CI_LOCAL_JOBS_POR_VEZ", kickoff)


class ConfiguracaoDoExcurfly(unittest.TestCase):
    """A configuração do excurfly (a de antes da skill, mais as chaves novas com os valores dele) gera os mesmos comandos
    que a Torre do excurfly gerava: o `claude -p`, o ambiente, o git e o gh, e cada trecho de código de cada kickoff.

    `excurfly-comandos-antes.json` é o retrato tirado da Torre do excurfly antes de virar skill, com a
    `configuracao-excurfly-antes.json` (`comandos_dos_kickoffs.retrato`). As únicas diferenças aceitas estão em
    `TROCAS_ESPERADAS` e `TRECHOS_QUE_SAIRAM`, cada uma com o porquê."""

    # (texto de antes, texto de agora) dentro dos trechos de código.
    TROCAS_ESPERADAS = [
        (".claude/torre/torre.py", ".claude/skills/torre/torre.py"),  # o script mora na skill
        ("precisa_do_matheus", "precisa_do_humano"),  # o campo do resultado não leva o nome de uma pessoa
    ]
    # Trechos que saíram do kickoff por serem só a história do excurfly (o precedente da primeira fila de ajustes).
    TRECHOS_QUE_SAIRAM = {".scratch/torre/kickoff-ajustes-2011.md"}

    def setUp(self) -> None:
        self.configuracao_original = dict(torre.CONFIGURACAO_ATUAL)
        self.antes = ler_fixture("excurfly-comandos-antes.json")
        self.configuracao = ler_fixture("configuracao-excurfly.json")

    def tearDown(self) -> None:
        torre.CONFIGURACAO_ATUAL.clear()
        torre.CONFIGURACAO_ATUAL.update(self.configuracao_original)

    def trocar(self, trecho: str) -> str:
        for texto_de_antes, texto_de_agora in self.TROCAS_ESPERADAS:
            trecho = trecho.replace(texto_de_antes, texto_de_agora)
        return trecho

    def test_a_configuracao_nova_so_soma_chaves_a_de_antes(self) -> None:
        configuracao_de_antes = ler_fixture("configuracao-excurfly-antes.json")
        for chave, valor in configuracao_de_antes.items():
            self.assertEqual(self.configuracao[chave], valor, chave)

    def test_a_configuracao_do_excurfly_sobe_sem_pular_passo(self) -> None:
        configuracao_sem_settings = {chave: valor for chave, valor in self.configuracao.items() if chave != "settings_das_execucoes"}
        _, linhas_da_subida = torre.carregar_configuracao(configuracao_sem_settings)
        self.assertEqual(linhas_da_subida, [])

    def test_os_mesmos_comandos_de_antes(self) -> None:
        agora = comandos_dos_kickoffs.retrato(torre, torre.com_valores_padrao(self.configuracao)[0])
        self.assertEqual(agora["git_e_gh"], self.antes["git_e_gh"])
        self.assertEqual(sorted(agora["execucoes"]), sorted(self.antes["execucoes"]))
        for nome, execucao_de_antes in self.antes["execucoes"].items():
            execucao_de_agora = agora["execucoes"][nome]
            self.assertEqual(execucao_de_agora["comando"], execucao_de_antes["comando"], nome)
            self.assertEqual(execucao_de_agora["ambiente"], execucao_de_antes["ambiente"], nome)
            trechos_esperados = {self.trocar(trecho) for trecho in execucao_de_antes["trechos_de_codigo"]} - self.TRECHOS_QUE_SAIRAM
            self.assertEqual(set(execucao_de_agora["trechos_de_codigo"]) - trechos_esperados, set(), f"{nome}: trechos a mais")
            self.assertEqual(trechos_esperados - set(execucao_de_agora["trechos_de_codigo"]), set(), f"{nome}: trechos a menos")


class SemChavesOpcionais(ComConfiguracao):
    """Só com as chaves obrigatórias, a Torre sobe, pula cada passo que depende de uma chave opcional e diz isso no log."""

    AJUSTES = {"nome": "ajustes-lote-1-0412", "filas_do_lote": ["fila-a"]}

    def setUp(self) -> None:
        super().setUp()
        self.configuracao, self.linhas_da_subida = torre.carregar_configuracao(dict(CONFIGURACAO_MINIMA))

    def assert_avisa(self, trecho: str) -> None:
        self.assertTrue(any(trecho in linha for linha in self.linhas_da_subida), f"o log da subida não diz {trecho!r}")

    def test_a_subida_diz_cada_padrao_e_cada_passo_pulado(self) -> None:
        for chave in ("comando_ci_local", "trava_dos_comandos_pesados", "comando_conferir_prototipo",
                      "workflows_a_conferir_depois_dos_ajustes", "lados_do_par", "semente", "lateral_das_melhorias",
                      "rotulo_chrome_local", "textos_do_projeto.direcao_visual", "intervalo_segundos"):
            self.assert_avisa(f"sem `{chave}`")

    def test_sem_ci_local_a_fila_de_ajustes_nao_roda_ci_e_diz_na_pr(self) -> None:
        torre.CONFIGURACAO_ATUAL["ambiente_do_ci_local_nos_ajustes"] = {"CI_LOCAL_JOBS_POR_VEZ": "2"}
        kickoff = torre.kickoff_ajustes(self.AJUSTES, [], "ajustes-lote-1")
        self.assertNotIn("ci-local", kickoff)
        self.assertNotIn("CI_LOCAL_JOBS_POR_VEZ", kickoff)
        self.assertIn("CI local: não configurado na Torre", kickoff)
        self.assertIn("`scripts/integrar.sh <pr>`", kickoff)
        self.assertIn("`MERGED main`", kickoff)

    def test_sem_trava_o_comando_pesado_vai_pela_trava_do_metodo(self) -> None:
        bloco = torre.bloco_trava()
        self.assertIn("rodar pesado", bloco)
        self.assertNotIn("pesado.lock", bloco)

    def test_sem_os_textos_do_projeto_o_kickoff_nao_fala_do_excurfly(self) -> None:
        fila = {"nome": "fila-a", "lado": "a", "issues": [7]}
        kickoffs = [torre.kickoff_fila(fila, {"numero": 1, "filas": [fila]}, "fila-a"),
                    torre.kickoff_ajustes(self.AJUSTES, [], "ajustes-lote-1"),
                    torre.kickoff_planejar_par(1, [{"numero": 7, "titulo": "t"}], None, "planejar-par-1", None),
                    torre.kickoff_prototipo({"numero": 8, "titulo": "p", "rotulos": []}, "prototipo-8"),
                    torre.kickoff_avaliar({"numero": 9, "titulo": "m", "rotulos": ["wayfinder:map"]}, "avaliar-9")]
        for kickoff in kickoffs:
            for termo_do_excurfly in ("excurfly", "Excurfly", "Matheus", "Asaas", "Karavana", "pnpm", "passenger", "organizer",
                                      "`dev`", "Q34", "Q11", "conferir.mjs", "evidencias"):
                self.assertNotIn(termo_do_excurfly, kickoff)
            self.assertIn("dono/projeto", kickoff)

    def test_sem_lados_o_planejador_divide_em_duas_filas_sem_lado_sugerido(self) -> None:
        kickoff = torre.kickoff_planejar_par(1, [{"numero": 7, "titulo": "t"}], None, "planejar-par-1", None)
        self.assertIn("Divida as candidatas em duas filas sem arquivo em comum", kickoff)
        self.assertIn('"nome": "fila-<letra>-a"', kickoff)

    def test_sem_semente_o_estado_novo_comeca_planejando_o_lote_1(self) -> None:
        estado = torre.estado_inicial(self.configuracao)
        self.assertEqual(estado["codigo"]["fase"], "planejar-par")
        self.assertIsNone(estado["codigo"]["ajustes"])
        self.assertEqual(estado["codigo"]["proximo_par"], {"numero": 1})
        self.assertEqual(estado["specs"], [])

    def test_sem_lateral_das_melhorias_o_fim_do_ciclo_nao_abre_execucao(self) -> None:
        estado = estado_vazio()
        estado.update({"melhorias_pendentes": True, "specs": [], "avaliacoes": {}, "prototipos": {}})
        with mock.patch.object(torre, "candidatas_de_triagem", return_value=[]), \
             mock.patch.object(torre, "candidatas_de_avaliacao", return_value=[]), \
             mock.patch.object(torre, "candidatas_de_prototipo", return_value=[]):
            lateral = torre.proxima_lateral(estado, {"issues_abertas": {}}, self.configuracao, {"ciclos": {"1": {}}}, set())
        self.assertIsNone(lateral)

    def test_a_integracao_conta_na_branch_base_da_configuracao(self) -> None:
        retrato = {"prs_das_integracoes": {"integracao/fila-a": {"state": "MERGED", "baseRefName": "dev"}}}
        self.assertFalse(torre.integracao_mesclada(retrato, "fila-a"))
        retrato["prs_das_integracoes"]["integracao/fila-a"]["baseRefName"] = "main"
        self.assertTrue(torre.integracao_mesclada(retrato, "fila-a"))


class ChavesObrigatorias(ComConfiguracao):
    """Sem uma chave do ciclo, a Torre não sobe, e a mensagem diz a chave que falta."""

    def test_sem_cada_chave_obrigatoria_a_torre_recusa_dizendo_a_chave(self) -> None:
        for chave in ("repo", "branch_base", "comando_integrar"):
            configuracao = {outra: valor for outra, valor in CONFIGURACAO_MINIMA.items() if outra != chave}
            with self.assertRaises(ValueError) as recusa:
                torre.carregar_configuracao(configuracao)
            self.assertIn(f"`{chave}`", str(recusa.exception))

    def test_sem_arquivo_de_configuracao_a_torre_recusa_apontando_o_exemplo(self) -> None:
        with self.assertRaises(ValueError) as recusa:
            torre.carregar_configuracao(None)
        self.assertIn("configuracao.exemplo.json", str(recusa.exception))

    def test_settings_que_nao_existe_e_recusado(self) -> None:
        with self.assertRaises(ValueError) as recusa:
            torre.carregar_configuracao(dict(CONFIGURACAO_MINIMA, settings_das_execucoes=".claude/torre/nao-existe.json"))
        self.assertIn("settings_das_execucoes", str(recusa.exception))

    def test_o_exemplo_da_skill_sobe(self) -> None:
        exemplo = json.loads((PASTA_DA_TORRE / "configuracao.exemplo.json").read_text(encoding="utf-8"))
        exemplo.pop("settings_das_execucoes", None)
        configuracao, _ = torre.carregar_configuracao(exemplo)
        self.assertEqual(configuracao["branch_base"], exemplo["branch_base"])


class OndeMoraAConfiguracao(unittest.TestCase):
    """A skill mora em `<raiz>/.claude/skills/torre/`; a configuração e o estado moram no projeto."""

    def test_a_configuracao_e_o_estado_ficam_no_projeto_e_nao_na_skill(self) -> None:
        self.assertEqual(torre.ARQUIVO_CONFIGURACAO, RAIZ_DOS_TESTES.resolve() / ".claude" / "torre" / "configuracao.json")
        self.assertEqual(torre.ARQUIVO_ESTADO, RAIZ_DOS_TESTES.resolve() / ".scratch" / "torre" / "torre-estado.json")

    def test_sem_torre_raiz_a_raiz_e_tres_pastas_acima_da_skill(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TORRE_RAIZ", None)
            with mock.patch.object(torre, "PASTA_DA_SKILL", Path("/projeto/.claude/skills/torre")):
                self.assertEqual(torre.raiz_do_projeto(), Path("/projeto"))


class MigrarEstado(unittest.TestCase):
    """O estado gravado pela Torre de antes da skill segue valendo: os pedidos e as execuções paradas mudam só de nome."""

    def test_o_estado_de_antes_da_skill_vira_o_de_agora(self) -> None:
        estado = {"para_o_matheus": [{"texto": "pagar"}], "execucoes": {"fila-a": {"situacao": "precisa-do-matheus"}},
                  "historico": [{"situacao": "precisa-do-matheus"}]}
        torre.migrar_estado(estado)
        self.assertEqual(estado["para_o_humano"], [{"texto": "pagar"}])
        self.assertNotIn("para_o_matheus", estado)
        self.assertEqual(estado["execucoes"]["fila-a"]["situacao"], "precisa-do-humano")
        self.assertEqual(estado["historico"][0]["situacao"], "precisa-do-humano")


if __name__ == "__main__":
    unittest.main(verbosity=1)
