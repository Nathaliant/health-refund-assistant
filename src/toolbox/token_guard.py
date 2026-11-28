"""Objetivo: garantir o token da API antes de iniciar processos do projeto.

Entradas: ambiente, arquivo .env opcional e comando a executar.
Processamento: resolve o token, solicita-o sem eco quando ausente e prepara o ambiente.
Saídas: código de saída do processo iniciado e erros explícitos de configuração.
"""

import getpass
import os
import subprocess
from pathlib import Path
from typing import Callable, Mapping


ROOT = Path(__file__).resolve().parents[2]
TOKEN_NAMES = ("OPENAPI_TOKEN", "OPENAI_API_KEY")
TOKEN_PLACEHOLDERS = frozenset({"sua_chave_aqui", "your_key_here"})


def _token_valido(valor: str | None) -> str:
    token = (valor or "").strip()
    if not token or token in TOKEN_PLACEHOLDERS:
        return ""
    return token


def _token_do_arquivo(caminho: Path) -> str:
    if not caminho.is_file():
        return ""
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        declaracao = linha.strip()
        if not declaracao or declaracao.startswith("#"):
            continue
        if declaracao.startswith("export "):
            declaracao = declaracao[7:].lstrip()
        nome, separador, valor = declaracao.partition("=")
        if not separador or nome.strip() not in TOKEN_NAMES:
            continue
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in {"'", '"'}:
            valor = valor[1:-1]
        token = _token_valido(valor)
        if token:
            return token
    return ""


def obter_token(
    ambiente: Mapping[str, str] | None = None,
    arquivo_env: Path = ROOT / ".env",
    solicitar: Callable[[str], str] = getpass.getpass,
) -> str:
    ambiente = os.environ if ambiente is None else ambiente
    for nome in TOKEN_NAMES:
        token = _token_valido(ambiente.get(nome))
        if token:
            return token

    token = _token_do_arquivo(arquivo_env)
    if token:
        return token

    try:
        token = _token_valido(solicitar("OPENAPI_TOKEN não configurado. Informe o token da API: "))
    except (EOFError, KeyboardInterrupt) as error:
        raise RuntimeError(
            "Token da API não informado. Configure OPENAPI_TOKEN ou OPENAI_API_KEY."
        ) from error
    if not token:
        raise RuntimeError("O token informado está vazio ou é um valor de exemplo.")
    return token


def main(argumentos: list[str]) -> int:
    if not argumentos:
        raise RuntimeError("Informe o comando que deve ser iniciado após a validação do token.")
    token = obter_token()
    ambiente = os.environ.copy()
    ambiente["OPENAPI_TOKEN"] = token
    ambiente["OPENAI_API_KEY"] = token
    ambiente["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    concluido = subprocess.run(argumentos, cwd=ROOT, env=ambiente, check=False)
    return concluido.returncode
