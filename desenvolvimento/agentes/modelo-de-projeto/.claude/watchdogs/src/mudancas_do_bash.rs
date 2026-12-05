// O que um comando do Bash mudou no projeto, pelo git e não pelo texto do comando (ADR 0030). O leitor
// de shell (`escrita_por_bash.rs`) não vê o caminho montado numa variável (`for a in …; do cat >
// $a/src/x.ts`, `open(f'{a}/src/x.ts', 'w')`): a escrita acontece, o texto não a mostra.
//
// O guarda-bash (PreToolUse) grava o instante em que o comando começa, numa marca com o id da chamada
// (`tool_use_id`). Depois do comando, o vigia-codigo e o vigia-teste (PostToolUse) pedem ao git os
// arquivos que diferem do HEAD ou que ele não rastreia e ficam com os que foram gravados depois da
// marca. Fica de fora o caminho livre sem issue (`.scratch/`, `docs/`, `.claude/`…), que não é código
// do produto.

use crate::comum::{caminho_eh_livre_sem_issue, ler_ajustes_do_projeto};
use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

// Mais arquivos que isso mudaram no mesmo comando: é formatador, gerador ou troca de branch, não a
// edição do agente. O vigia fica com os alvos do texto e deixa o resto para o `rodar validar` e o ci.
pub const LIMITE_DE_ARQUIVOS: usize = 30;
// O relógio que carimba o arquivo pode andar atrás do relógio do processo (no Linux, o carimbo usa o
// relógio grosso do kernel): a janela começa um pouco antes da marca.
const FOLGA_DO_RELOGIO: Duration = Duration::from_millis(100);
// Marca de comando que não chegou ao PostToolUse (o guarda-bash barrou, a sessão caiu).
const VALIDADE_DA_MARCA: Duration = Duration::from_secs(6 * 3600);

fn pasta_das_marcas(diretorio_projeto: &Path) -> PathBuf {
    diretorio_projeto.join(".claude").join("state").join("bash-em-curso")
}

// O id da chamada vira nome de arquivo: só letras, números, `_` e `-`.
fn caminho_da_marca(diretorio_projeto: &Path, entrada_hook: &Value) -> Option<PathBuf> {
    let id_da_chamada = entrada_hook["tool_use_id"].as_str().unwrap_or("");
    let id_valido = !id_da_chamada.is_empty() && id_da_chamada.chars().all(|letra| letra.is_ascii_alphanumeric() || letra == '_' || letra == '-');
    id_valido.then(|| pasta_das_marcas(diretorio_projeto).join(id_da_chamada))
}

// PreToolUse do Bash: grava o início do comando e apaga as marcas velhas.
pub fn marcar_inicio(entrada_hook: &Value, diretorio_projeto: &Path) {
    let Some(caminho_marca) = caminho_da_marca(diretorio_projeto, entrada_hook) else {
        return;
    };
    let agora = SystemTime::now();
    let pasta = pasta_das_marcas(diretorio_projeto);
    if let Ok(marcas) = fs::read_dir(&pasta) {
        for marca in marcas.flatten() {
            let velha = marca
                .metadata()
                .and_then(|metadados| metadados.modified())
                .ok()
                .and_then(|gravada_em| agora.duration_since(gravada_em).ok())
                .is_some_and(|idade| idade > VALIDADE_DA_MARCA);
            if velha {
                let _ = fs::remove_file(marca.path());
            }
        }
    }
    let nanos_desde_epoca = agora.duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
    let _ = fs::create_dir_all(&pasta);
    let _ = fs::write(caminho_marca, nanos_desde_epoca.to_string());
}

fn ler_inicio(entrada_hook: &Value, diretorio_projeto: &Path) -> Option<SystemTime> {
    let texto_marca = fs::read_to_string(caminho_da_marca(diretorio_projeto, entrada_hook)?).ok()?;
    let nanos_desde_epoca: u64 = texto_marca.trim().parse().ok()?;
    Some(UNIX_EPOCH + Duration::from_nanos(nanos_desde_epoca))
}

// Caminhos separados por NUL, como o `-z` do git devolve.
fn git_z(diretorio_projeto: &Path, argumentos_git: &[&str]) -> Option<Vec<u8>> {
    let saida = Command::new("git")
        .args(argumentos_git)
        .current_dir(diretorio_projeto)
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .ok()?;
    saida.status.success().then_some(saida.stdout)
}

// Os arquivos que diferem do HEAD ou que o git não rastreia (sem os ignorados). A pasta nova inteira
// vem numa linha só (`-unormal`, barato mesmo com milhares de rascunhos); ela se abre num segundo
// `ls-files` só quando não é caminho livre.
fn arquivos_sujos(diretorio_projeto: &Path, eh_livre: &dyn Fn(&str) -> bool) -> Vec<String> {
    let Some(saida_status) = git_z(
        diretorio_projeto,
        &[
            "-c",
            "core.quotepath=off",
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=normal",
            "--no-renames",
        ],
    ) else {
        return Vec::new();
    };
    let mut arquivos = Vec::new();
    let mut pastas_novas: Vec<String> = Vec::new();
    for linha in saida_status.split(|byte| *byte == 0).filter(|linha| linha.len() > 3) {
        let caminho = String::from_utf8_lossy(&linha[3..]).to_string();
        if eh_livre(&caminho) {
            continue;
        }
        if caminho.ends_with('/') {
            pastas_novas.push(caminho);
        } else {
            arquivos.push(caminho);
        }
    }
    if !pastas_novas.is_empty() {
        let mut argumentos_ls = vec!["-c", "core.quotepath=off", "ls-files", "-z", "--others", "--exclude-standard", "--"];
        argumentos_ls.extend(pastas_novas.iter().map(String::as_str));
        if let Some(saida_ls) = git_z(diretorio_projeto, &argumentos_ls) {
            arquivos.extend(
                saida_ls
                    .split(|byte| *byte == 0)
                    .filter(|caminho| !caminho.is_empty())
                    .map(|caminho| String::from_utf8_lossy(caminho).to_string())
                    .filter(|caminho| !eh_livre(caminho)),
            );
        }
    }
    arquivos
}

// PostToolUse do Bash: os arquivos do projeto que o comando gravou, achados pelo git. Vazio quando não
// há marca (o guarda-bash não rodou, ou a chamada não trouxe id) e quando passa do LIMITE_DE_ARQUIVOS.
pub fn arquivos_mudados_pelo_comando(entrada_hook: &Value, diretorio_projeto: &Path) -> Vec<String> {
    let Some(inicio) = ler_inicio(entrada_hook, diretorio_projeto) else {
        return Vec::new();
    };
    let inicio_da_janela = inicio.checked_sub(FOLGA_DO_RELOGIO).unwrap_or(inicio);
    let ajustes = ler_ajustes_do_projeto(diretorio_projeto);
    let eh_livre = |caminho: &str| caminho_eh_livre_sem_issue(caminho, &ajustes);
    let mudados: Vec<String> = arquivos_sujos(diretorio_projeto, &eh_livre)
        .into_iter()
        .filter(|caminho| {
            fs::metadata(diretorio_projeto.join(caminho))
                .ok()
                .filter(|metadados| metadados.is_file())
                .and_then(|metadados| metadados.modified().ok())
                .is_some_and(|gravado_em| gravado_em >= inicio_da_janela)
        })
        .collect();
    if mudados.len() > LIMITE_DE_ARQUIVOS {
        return Vec::new();
    }
    mudados
}
