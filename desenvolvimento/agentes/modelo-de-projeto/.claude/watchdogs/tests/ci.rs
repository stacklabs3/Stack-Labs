// Testes do subcomando ci e da revisão por modelo: cada um roda o binário num repositório git de
// verdade, com um `claude` falso no PATH que devolve o JSON do `claude -p` e anota cada chamada.

use serde_json::json;
use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

const REGISTRO: &str = "| Risco | O que dá errado | Dano | Onde | Origem | Situação |\n|---|---|---|---|---|---|\n\
| RK1 | Frete grátis cobrado | cliente perdido | frete | #12 | |\n\
| RK2 | Cupom vencido aceito | margem perdida | cupom | #13 | |\n";

const TESTE_DO_FRETE: &str = "#[test]\nfn rk1_frete_gratis_acima_de_cem() {\n    assert_eq!(frete(150), 0);\n}\n";
const TESTE_DO_CUPOM: &str =
    "#[test]\nfn rk2_recusa_cupom_vencido() {\n    let cupom = Cupom::novo(\"X\", data(2026, 1, 1));\n    assert_eq!(cupom.codigo(), \"X\");\n}\n";

// O claude falso responde pelo nome do teste no prompt: o do cupom não exercita o risco.
const CLAUDE_QUE_RESPONDE: &str = r#"#!/bin/sh
echo chamada >> "$(dirname "$0")/chamadas"
case "$*" in
  *rk2_recusa_cupom_vencido*) echo '{"type":"result","is_error":false,"structured_output":{"exercita":false,"motivo":"só confere o código do cupom, não a recusa"}}' ;;
  *) echo '{"type":"result","is_error":false,"structured_output":{"exercita":true,"motivo":"afirma o frete zero"}}' ;;
esac
"#;

struct Projeto {
    raiz: PathBuf,
    pasta_do_claude: PathBuf,
}

impl Projeto {
    // Repositório com a main na base e a branch da issue com os dois testes novos.
    fn novo(regras: serde_json::Value) -> Self {
        // O relógio do macOS tem resolução de microssegundo: o contador separa testes paralelos.
        static PROXIMO: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
        let ordem = PROXIMO.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let sufixo = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos();
        let raiz = std::env::temp_dir().join(format!("ci-{}-{ordem}-{sufixo}", std::process::id()));
        let pasta_do_claude = raiz.join(".claude-falso");
        fs::create_dir_all(&pasta_do_claude).unwrap();
        let projeto = Projeto { raiz, pasta_do_claude };
        projeto.escrever(".gitignore", ".claude-falso/\n.claude/state/\n");
        projeto.escrever("docs/riscos.md", REGISTRO);
        projeto.escrever("docs/regras-de-codigo.json", &json!({ "versao": 1, "regras": regras }).to_string());
        projeto.escrever("docs/regras-de-codigo.md", &tabela_de_cobertura());
        for argumentos in [
            &["init", "-q", "-b", "main"][..],
            &["config", "user.email", "t@t"],
            &["config", "user.name", "t"],
            &["add", "-A"],
            &["commit", "-q", "-m", "base"],
            &["switch", "-q", "-c", "issue/7-cupom"],
        ] {
            projeto.git(argumentos);
        }
        projeto.escrever("tests/frete.rs", TESTE_DO_FRETE);
        projeto.escrever("tests/cupom.rs", TESTE_DO_CUPOM);
        projeto.git(&["add", "-A"]);
        projeto.git(&["commit", "-q", "-m", "testes"]);
        projeto.claude_falso(CLAUDE_QUE_RESPONDE);
        projeto
    }
    fn escrever(&self, caminho: &str, conteudo: &str) {
        let destino = self.raiz.join(caminho);
        fs::create_dir_all(destino.parent().unwrap()).unwrap();
        fs::write(destino, conteudo).unwrap();
    }
    fn git(&self, argumentos: &[&str]) {
        Command::new("git").args(argumentos).current_dir(&self.raiz).output().unwrap();
    }
    fn claude_falso(&self, script: &str) {
        let caminho = self.pasta_do_claude.join("claude");
        fs::write(&caminho, script).unwrap();
        Command::new("chmod").arg("+x").arg(&caminho).output().unwrap();
    }
    fn chamadas_ao_claude(&self) -> usize {
        fs::read_to_string(self.pasta_do_claude.join("chamadas"))
            .map(|texto| texto.lines().count())
            .unwrap_or(0)
    }
    // Roda o binário com o claude falso à frente do PATH; `com_claude` falso tira o claude do PATH.
    fn rodar(&self, argumentos: &[&str], entrada: &str, com_claude: bool) -> (i32, String) {
        let caminho = if com_claude {
            format!("{}:/usr/bin:/bin", self.pasta_do_claude.display())
        } else {
            "/usr/bin:/bin".to_string()
        };
        let mut processo = Command::new(env!("CARGO_BIN_EXE_watchdogs"))
            .args(argumentos)
            .current_dir(&self.raiz)
            .env("PATH", caminho)
            .env_remove("STACKLABS_WATCHDOGS")
            // As travas dos comandos pesados ficam na pasta do teste, nunca no ~/.stacklabs da máquina.
            .env("STACKLABS_TRAVAS", self.raiz.with_extension("travas"))
            .env_remove("STACKLABS_PESADO")
            // Sem a sonda do systemd: o limite de memória tem testes próprios (tests/trava.rs).
            .env("STACKLABS_LIMITE_DE_MEMORIA", "desligado")
            .env("STACKLABS_MEMORIA_POR_VAGA_MB", "64")
            .env_remove("STACKLABS_PERMITIR_PUSH_MAIN")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        if let Err(erro) = processo.stdin.take().unwrap().write_all(entrada.as_bytes()) {
            assert_eq!(erro.kind(), std::io::ErrorKind::BrokenPipe, "falha ao escrever a entrada: {erro}");
        }
        let saida = processo.wait_with_output().unwrap();
        let tudo = format!("{}{}", String::from_utf8_lossy(&saida.stdout), String::from_utf8_lossy(&saida.stderr));
        (saida.status.code().unwrap_or(-1), tudo)
    }
    fn ci(&self) -> (i32, String) {
        self.rodar(&["ci", "--base", "main"], "", true)
    }
}

impl Drop for Projeto {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.raiz);
    }
}

// E1 e P5 nunca se afastam: E1 fica com o revisor (R3) e P5 com teste-cobre-risco (R1).
fn tabela_de_cobertura() -> String {
    let mut texto = String::from("| Princípio | Decisão | Onde ou por quê |\n|---|---|---|\n");
    for principio in watchdogs::validador::PRINCIPIOS {
        let linha = match principio {
            "E1" => "adotado | R3",
            "P5" => "adotado | R1",
            _ => "afastado | fora do escopo deste teste",
        };
        texto.push_str(&format!("| {principio} | {linha} |\n"));
    }
    texto
}

fn regras_com_revisao() -> serde_json::Value {
    json!([
        { "id": "R1", "principio": "P5", "verificacao": { "tipo": "teste-cobre-risco", "testes": ["tests/**"] } },
        { "id": "R2", "principio": "P5", "verificacao": { "tipo": "revisao-por-modelo", "modelo": "claude-haiku-5-5", "consultivo": true, "testes": ["tests/**"] } },
        { "id": "R3", "principio": "E1", "verificacao": { "tipo": "revisor" } }
    ])
}

// Risco: o teste que só cita o RK2 e não o exercita passa despercebido até o revisor.
#[test]
fn ci_mostra_o_teste_que_cita_o_risco_sem_exercitar() {
    let projeto = Projeto::novo(regras_com_revisao());
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 0, "a revisão é consultiva: {saida}");
    assert!(
        saida.contains("tests/cupom.rs:1") && saida.contains("RK2") && saida.contains("só confere o código do cupom, não a recusa"),
        "{saida}"
    );
    assert!(!saida.contains("tests/frete.rs"), "o teste que exercita o risco não é suspeito: {saida}");
    assert!(saida.contains("CI: APROVADO"), "{saida}");
}

// Risco: repetir o ci paga o modelo de novo, ou o veredito muda entre duas rodadas sobre o mesmo teste.
#[test]
fn segunda_rodada_usa_o_cache_sem_chamar_o_modelo() {
    let projeto = Projeto::novo(regras_com_revisao());
    let (_, primeira) = projeto.ci();
    assert_eq!(projeto.chamadas_ao_claude(), 2, "{primeira}");
    assert!(primeira.contains("2 chamada(s) ao modelo, 0 do cache"), "{primeira}");

    projeto.claude_falso("#!/bin/sh\necho chamada >> \"$(dirname \"$0\")/chamadas\"\necho '{\"is_error\":false,\"structured_output\":{\"exercita\":true,\"motivo\":\"mudou\"}}'\n");
    let (codigo, segunda) = projeto.ci();
    assert_eq!(codigo, 0);
    assert_eq!(projeto.chamadas_ao_claude(), 2, "a segunda rodada não chama o claude: {segunda}");
    assert!(segunda.contains("0 chamada(s) ao modelo, 2 do cache"), "{segunda}");
    assert!(segunda.contains("só confere o código do cupom, não a recusa"), "o veredito não muda: {segunda}");
}

// Risco: sem o claude, sem rede ou sem login, a revisão consultiva trava o push de quem não a tem.
#[test]
fn sem_claude_ou_com_claude_falhando_o_ci_avisa_e_aprova() {
    let projeto = Projeto::novo(regras_com_revisao());
    let (codigo, saida) = projeto.rodar(&["ci", "--base", "main"], "", false);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("o claude não está no PATH") && saida.contains("O ci segue sem ela"), "{saida}");
    assert!(saida.contains("CI: APROVADO"), "{saida}");

    projeto.claude_falso("#!/bin/sh\necho '{\"type\":\"result\",\"is_error\":true,\"result\":\"Failed to authenticate\"}'\n");
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("o claude respondeu com erro: Failed to authenticate"), "{saida}");
    assert!(saida.contains("2 teste(s) ficaram sem veredito") && saida.contains("CI: APROVADO"), "{saida}");

    projeto.claude_falso("#!/bin/sh\necho 'sem rede' >&2\nexit 1\n");
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("sem a resposta em JSON") && saida.contains("sem rede"), "{saida}");

    let (_, saida) = projeto.ci();
    assert!(saida.contains("0 do cache"), "falha não entra no cache: {saida}");
}

fn regras_com_lint_vermelho() -> serde_json::Value {
    let mut regras = regras_com_revisao();
    regras
        .as_array_mut()
        .unwrap()
        .push(json!({ "id": "R4", "principio": "E1", "verificacao": { "tipo": "comando", "executar": "echo 'lint: nome de uma letra'; exit 3" } }));
    regras
}

// Risco: código que quebra lint, typecheck ou regra do validador sobe para a PR sem ninguém ver.
#[test]
fn validador_vermelho_reprova_o_ci_e_o_pre_push() {
    let tabela_com_r4 = tabela_de_cobertura().replace("| E1 | adotado | R3 |", "| E1 | adotado | R3, R4 |");
    let projeto = Projeto::novo(regras_com_lint_vermelho());
    projeto.escrever("docs/regras-de-codigo.md", &tabela_com_r4);
    projeto.escrever("tests/soma.rs", "#[test]\nfn soma() {\n    assert_eq!(somar(1, 2), 3);\n}\n");

    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 1, "{saida}");
    assert!(saida.contains("❌ R4 (E1) comando") && saida.contains("lint: nome de uma letra"), "{saida}");
    assert!(saida.contains("tests/soma.rs:1  o teste não cita o risco"), "{saida}");
    assert!(saida.trim_end().ends_with("CI: REPROVADO"), "{saida}");

    let (codigo, saida) = projeto.rodar(&["pre-push", "origin"], "refs/heads/issue/7-cupom abc refs/heads/issue/7-cupom def\n", true);
    assert_eq!(codigo, 1, "{saida}");
    assert!(saida.contains("[pre-push] BLOQUEADO") && saida.contains("CI: REPROVADO"), "{saida}");

    let (codigo, saida) = projeto.rodar(&["pre-push", "origin"], "refs/heads/issue/7-cupom abc refs/heads/main def\n", true);
    assert_eq!(codigo, 1);
    assert!(
        saida.contains("push direto para \"main\"") && !saida.contains("[ci]"),
        "a regra da main vem antes do ci: {saida}"
    );

    projeto.escrever(".claude/metodo.json", "{\"etapaDeAdocao\": \"observacao\"}");
    let (codigo, saida) = projeto.rodar(&["pre-push", "origin"], "refs/heads/issue/7-cupom abc refs/heads/issue/7-cupom def\n", true);
    assert_eq!(codigo, 0, "na observação o ci só avisa: {saida}");
    assert!(saida.contains("CI: REPROVADO") && saida.contains("etapa de observação"), "{saida}");
}

// Risco: o veredito sai com o nome errado ou vazio, e o revisor confere o teste errado.
#[test]
fn revisao_mostra_o_nome_do_testwidgets_na_mesma_linha_e_na_de_baixo() {
    let projeto = Projeto::novo(json!([
        { "id": "R1", "principio": "P5", "verificacao": { "tipo": "teste-cobre-risco", "testes": ["test/**"] } },
        { "id": "R2", "principio": "P5", "verificacao": { "tipo": "revisao-por-modelo", "modelo": "claude-haiku-5-5", "consultivo": true, "testes": ["test/**"] } },
        { "id": "R3", "principio": "E1", "verificacao": { "tipo": "revisor" } }
    ]));
    projeto.escrever(
        "test/frete_test.dart",
        "void main() {\n  testWidgets('RK1 mostra frete grátis', (tester) async {\n    expect(1, 1);\n  });\n\n  testWidgets(\n    'RK2 recusa cupom vencido em tela de checkout bem comprida',\n    (tester) async {\n      expect(2, 2);\n    },\n  );\n}\n",
    );
    projeto.claude_falso(
        "#!/bin/sh\necho '{\"type\":\"result\",\"is_error\":false,\"structured_output\":{\"exercita\":false,\"motivo\":\"nao afirma o risco\"}}'\n",
    );
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("test/frete_test.dart:2 RK1 mostra frete grátis (RK1)"), "{saida}");
    assert!(
        saida.contains("test/frete_test.dart:6 RK2 recusa cupom vencido em tela de checkout bem comprida (RK2)"),
        "{saida}"
    );
}

// Risco: sem o SDK na máquina, a regra que depende dele passa como aprovada.
#[test]
fn ferramenta_ausente_reprova_o_ci() {
    let mut regras = regras_com_revisao();
    regras
        .as_array_mut()
        .unwrap()
        .push(json!({ "id": "R4", "principio": "E1", "verificacao": { "tipo": "comando", "executar": "dart_que_nao_existe analyze --fatal-infos" } }));
    let projeto = Projeto::novo(regras);
    projeto.escrever(
        "docs/regras-de-codigo.md",
        &tabela_de_cobertura().replace("| E1 | adotado | R3 |", "| E1 | adotado | R3, R4 |"),
    );
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 1, "{saida}");
    assert!(saida.contains("❌ R4 (E1) comando") && saida.contains("não encontrada"), "{saida}");
    assert!(saida.trim_end().ends_with("CI: REPROVADO"), "{saida}");
}

// Risco: o veredito de um golden ou de um teste do patrol sai sem nome, e o revisor confere o teste errado.
#[test]
fn revisao_mostra_o_nome_de_goldentest_e_patroltest() {
    let projeto = Projeto::novo(json!([
        { "id": "R1", "principio": "P5", "verificacao": { "tipo": "teste-cobre-risco", "testes": ["test/**"] } },
        { "id": "R2", "principio": "P5", "verificacao": { "tipo": "revisao-por-modelo", "modelo": "claude-haiku-5-5", "consultivo": true, "testes": ["test/**"] } },
        { "id": "R3", "principio": "E1", "verificacao": { "tipo": "revisor" } }
    ]));
    projeto.escrever(
        "test/tela_test.dart",
        "void main() {\n  goldenTest(\n    'RK1 tela de frete',\n    fileName: 'frete',\n    builder: () {\n      return 1;\n    },\n  );\n\n  patrolTest('RK2 cupom vencido', (tester) async {\n    expect(2, 2);\n  });\n}\n",
    );
    projeto.claude_falso(
        "#!/bin/sh\necho '{\"type\":\"result\",\"is_error\":false,\"structured_output\":{\"exercita\":false,\"motivo\":\"nao afirma o risco\"}}'\n",
    );
    let (codigo, saida) = projeto.ci();
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("test/tela_test.dart:2 RK1 tela de frete (RK1)"), "{saida}");
    assert!(saida.contains("test/tela_test.dart:10 RK2 cupom vencido (RK2)"), "{saida}");
}

fn sha(projeto: &Projeto, referencia: &str) -> String {
    let saida = Command::new("git").args(["rev-parse", referencia]).current_dir(&projeto.raiz).output().unwrap();
    String::from_utf8_lossy(&saida.stdout).trim().to_string()
}

// O push da branch da issue com o sha do HEAD, como o git escreve no stdin do hook.
fn pre_push(projeto: &Projeto) -> (i32, String) {
    let linha = format!(
        "refs/heads/issue/7-cupom {} refs/heads/issue/7-cupom {}\n",
        sha(projeto, "HEAD"),
        "0".repeat(40)
    );
    projeto.rodar(&["pre-push", "origin"], &linha, true)
}

// Risco: o push espera minutos pelo mesmo CI que já passou para exatamente o mesmo conteúdo.
#[test]
fn pre_push_nao_repete_o_ci_de_um_conteudo_ja_aprovado() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    let (codigo, saida) = projeto.rodar(&["ci", "--base", "origin/main"], "", true);
    assert_eq!(codigo, 0, "{saida}");
    let chamadas_do_ci = projeto.chamadas_ao_claude();

    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "{saida}");
    assert!(
        saida.contains("já passou no CI local contra origin/main") && !saida.contains("[ci] base"),
        "{saida}"
    );
    assert_eq!(projeto.chamadas_ao_claude(), chamadas_do_ci, "{saida}");

    // Arquivo não commitado também entra no ci: com a árvore suja, o ci roda de novo.
    projeto.escrever("tests/novo.rs", "#[test]\nfn rk1_frete_zero() {\n    assert_eq!(frete(200), 0);\n}\n");
    let (_, saida) = pre_push(&projeto);
    assert!(saida.contains("[ci] base origin/main"), "árvore suja não usa o cache: {saida}");

    // Commit novo é conteúdo novo: roda de novo e grava a aprovação dele.
    projeto.git(&["add", "-A"]);
    projeto.git(&["commit", "-q", "-m", "novo teste"]);
    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("[ci] base origin/main"), "commit novo roda o ci: {saida}");
    assert!(pre_push(&projeto).1.contains("já passou no CI local"), "a aprovação do pre-push também vale");

    // Base que andou muda o que o ci confere: roda de novo.
    projeto.git(&["update-ref", "refs/remotes/origin/main", "HEAD~1"]);
    assert!(pre_push(&projeto).1.contains("[ci] base origin/main"), "base nova roda o ci");
}

// Risco: o push espera a revisão por modelo, que é consultiva e a parte mais lenta do ci.
#[test]
fn pre_push_roda_o_ci_sem_a_revisao_por_modelo() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("pulada aqui") && saida.contains("CI: APROVADO"), "{saida}");
    assert_eq!(projeto.chamadas_ao_claude(), 0, "{saida}");
}

// O teste sem RK que reprova o R1, deixado na pasta sem commit, como um rascunho.
const RASCUNHO_SEM_RISCO: &str = "#[test]\nfn soma() {\n    assert_eq!(somar(1, 2), 3);\n}\n";

// Risco: apagar uma branch remota fica barrado pelo CI de um conteúdo que nem sobe.
#[test]
fn pre_push_que_so_apaga_branch_nao_roda_o_ci() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    projeto.escrever("tests/rascunho.rs", RASCUNHO_SEM_RISCO);
    let apaga_a_branch = format!("(delete) {} refs/heads/chore/velha {}\n", "0".repeat(40), sha(&projeto, "HEAD"));

    let (codigo, saida) = projeto.rodar(&["pre-push", "origin"], &apaga_a_branch, true);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("só apaga") && !saida.contains("[ci]"), "{saida}");

    let apaga_a_main = format!("(delete) {} refs/heads/main {}\n", "0".repeat(40), sha(&projeto, "HEAD"));
    let (codigo, saida) = projeto.rodar(&["pre-push", "origin"], &apaga_a_main, true);
    assert_eq!(codigo, 1, "apagar a main segue barrado: {saida}");
    assert!(saida.contains("push direto para \"main\""), "{saida}");
}

// Risco: um arquivo sem commit na pasta, que não sobe, barra o push de quem não o escreveu.
#[test]
fn pre_push_confere_so_o_que_foi_commitado() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    projeto.escrever("tests/rascunho.rs", RASCUNHO_SEM_RISCO);

    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "o rascunho não sobe: {saida}");
    assert!(saida.contains("CI: APROVADO") && !saida.contains("tests/rascunho.rs"), "{saida}");

    let (codigo, saida) = projeto.rodar(&["ci", "--base", "origin/main", "--sem-revisao"], "", true);
    assert_eq!(codigo, 1, "o ci da sessão segue lendo o que ainda não tem commit: {saida}");
    assert!(saida.contains("tests/rascunho.rs:1  o teste não cita o risco"), "{saida}");

    projeto.git(&["add", "-A"]);
    projeto.git(&["commit", "-q", "-m", "rascunho"]);
    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 1, "commitado, sobe e é conferido: {saida}");
    assert!(saida.contains("tests/rascunho.rs:1  o teste não cita o risco"), "{saida}");
}

// Risco: um CI reprovado fica gravado como aprovado e o push seguinte passa sem conferir.
#[test]
fn ci_reprovado_nao_vira_aprovacao_guardada() {
    let tabela_com_r4 = tabela_de_cobertura().replace("| E1 | adotado | R3 |", "| E1 | adotado | R3, R4 |");
    let projeto = Projeto::novo(regras_com_lint_vermelho());
    projeto.escrever("docs/regras-de-codigo.md", &tabela_com_r4);
    projeto.git(&["add", "-A"]);
    projeto.git(&["commit", "-q", "-m", "r4"]);
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    for _ in 0..2 {
        let (codigo, saida) = pre_push(&projeto);
        assert_eq!(codigo, 1, "{saida}");
        assert!(saida.contains("CI: REPROVADO") && !saida.contains("já passou"), "{saida}");
    }
}

// Risco: com o HEAD aprovado, o push de outra branch sobe sem conferir o conteúdo dela.
#[test]
fn push_de_outro_commit_nao_usa_a_aprovacao_do_head() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    assert!(pre_push(&projeto).1.contains("CI: APROVADO"));
    assert!(pre_push(&projeto).1.contains("já passou no CI local"), "o HEAD aprovado usa o cache");
    let outra = format!("refs/heads/outra {} refs/heads/outra {}\n", sha(&projeto, "HEAD~1"), "0".repeat(40));
    let (_, saida) = projeto.rodar(&["pre-push", "origin"], &outra, true);
    assert!(saida.contains("[ci] base origin/main") && !saida.contains("já passou"), "{saida}");
}

// Risco: um dev server de pé no projeto segura a trava dele, e o git push espera sem fim.
#[test]
fn dev_server_de_pe_no_projeto_nao_segura_o_push() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    let travas = projeto.raiz.with_extension("travas");
    fs::create_dir_all(&travas).unwrap();
    let nome = watchdogs::trava::arquivo_da_trava_do_projeto(&watchdogs::trava::projeto_da_pasta(&projeto.raiz));
    let trava_do_dev_server = fs::OpenOptions::new().create(true).truncate(false).write(true).open(travas.join(nome)).unwrap();
    trava_do_dev_server.lock().unwrap();
    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("CI: APROVADO"), "{saida}");
}

// Risco: depois de atualizar os watchdogs com regras mais rígidas, o push reaproveita a aprovação
// que os antigos deram e sobe sem conferir.
#[test]
fn watchdogs_novos_nao_reaproveitam_a_aprovacao_dos_antigos() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    assert!(pre_push(&projeto).1.contains("CI: APROVADO"));
    assert!(pre_push(&projeto).1.contains("já passou no CI local"));

    // Outro binário: o mesmo com um byte a mais no fim, como uma versão nova dos watchdogs.
    let binario_novo = projeto.raiz.with_extension("watchdogs-novo");
    let mut conteudo = fs::read(env!("CARGO_BIN_EXE_watchdogs")).unwrap();
    conteudo.push(0);
    fs::write(&binario_novo, conteudo).unwrap();
    Command::new("chmod").arg("+x").arg(&binario_novo).output().unwrap();
    let linha = format!(
        "refs/heads/issue/7-cupom {} refs/heads/issue/7-cupom {}\n",
        sha(&projeto, "HEAD"),
        "0".repeat(40)
    );
    let mut processo = Command::new(&binario_novo)
        .args(["pre-push", "origin"])
        .current_dir(&projeto.raiz)
        .env("PATH", "/usr/bin:/bin")
        .env("STACKLABS_TRAVAS", projeto.raiz.with_extension("travas"))
        .env("STACKLABS_LIMITE_DE_MEMORIA", "desligado")
        .env("STACKLABS_MEMORIA_POR_VAGA_MB", "64")
        .env_remove("STACKLABS_PESADO")
        .env_remove("STACKLABS_WATCHDOGS")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    processo.stdin.take().unwrap().write_all(linha.as_bytes()).unwrap();
    let saida = processo.wait_with_output().unwrap();
    let tudo = format!("{}{}", String::from_utf8_lossy(&saida.stdout), String::from_utf8_lossy(&saida.stderr));
    assert!(tudo.contains("[ci] base origin/main") && !tudo.contains("já passou"), "{tudo}");
}

// Risco: no projeto em que a dev faz o papel da main, o push confere o diff contra a main.
#[test]
fn ci_e_pre_push_comparam_com_a_branch_padrao_do_remoto() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["update-ref", "refs/remotes/origin/main", "main"]);
    projeto.git(&["update-ref", "refs/remotes/origin/dev", "main"]);
    projeto.git(&["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/dev"]);
    let (codigo, saida) = pre_push(&projeto);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("[ci] base origin/dev"), "{saida}");
    let (codigo, saida) = projeto.rodar(&["ci", "--sem-revisao"], "", true);
    assert_eq!(codigo, 0, "{saida}");
    assert!(saida.contains("[ci] base origin/dev"), "{saida}");
}

// Risco: o push por URL faz o pre-push comparar com uma base que não existe e ler o repositório inteiro.
#[test]
fn push_por_url_compara_com_a_base_do_remoto_de_mesma_url() {
    let projeto = Projeto::novo(regras_com_revisao());
    projeto.git(&["remote", "add", "origin", "https://github.com/org/proj.git"]);
    projeto.git(&["update-ref", "refs/remotes/origin/dev", "main"]);
    projeto.git(&["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/dev"]);
    assert_eq!(watchdogs::pre_push::remoto_do_push(&projeto.raiz, "https://github.com/org/proj"), "origin");
    assert_eq!(watchdogs::pre_push::remoto_do_push(&projeto.raiz, "https://outro.example/x.git"), "origin");

    let (_, saida) = projeto.rodar(
        &["pre-push", "https://github.com/org/proj.git", "https://github.com/org/proj.git"],
        "refs/heads/issue/7-cupom abc refs/heads/issue/7-cupom def\n",
        true,
    );
    assert!(
        saida.contains("[ci] base origin/dev") && !saida.contains("https://github.com/org/proj.git/"),
        "{saida}"
    );
}
