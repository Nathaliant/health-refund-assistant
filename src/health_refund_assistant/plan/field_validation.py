"""Objetivo: validar o conteúdo dos campos extraídos do documento.

Entradas: campos extraídos (nome do profissional, registro profissional, descrição).
Processamento: aplica regras determinísticas de plausibilidade a cada campo.
Saídas: lista de campos com conteúdo inválido e o motivo de cada reprovação.
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional


UFS_VALIDAS = frozenset({
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
})

CONSELHOS_SAUDE = frozenset({
    "CRM", "CRO", "CRP", "CRN", "CRF", "CREF", "CREFITO", "COREN", "CRFA",
    "CRBM", "CRESS", "CRTR",
})

TERMOS_PLACEHOLDER = frozenset({
    "teste", "testes", "testando", "exemplo", "exemplos", "amostra",
    "placeholder", "asdf", "asdfg", "qwerty", "abc", "abcd", "xyz", "xx",
    "xxx", "xxxx", "lorem", "ipsum", "fulano", "sicrano", "beltrano",
    "nome", "sobrenome", "descricao", "servico", "texto", "null", "none",
    "nd", "n/a", "na", "aaa", "bbb",
    # Descrições genéricas que não identificam o serviço prestado.
    "servicos", "prestado", "prestados", "prestacao", "diversos", "outros",
    "nao", "informado",
})

_CONECTIVOS_NOME = frozenset({"de", "da", "do", "das", "dos", "e"})
_HONORIFICOS = frozenset({
    "dr", "dra", "dr(a)", "doutor", "doutora", "prof", "profa",
    "professor", "professora",
})

ROTULOS_CAMPOS = {
    "nome_profissional": "nome do profissional de saúde",
    "registro_profissional": "registro profissional",
    "descricao_servico": "descrição do serviço",
}


def _normalizar(texto: str) -> str:
    """Remove acentos, baixa a caixa e compacta espaços para comparação."""
    sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"\s+", " ", sem_acentos).strip().lower()


def _tokens_normalizados(texto: str) -> List[str]:
    return [token.strip(".,;:()[]") for token in _normalizar(texto).split()]


def _e_placeholder(texto: str) -> bool:
    tokens = [token for token in _tokens_normalizados(texto) if token]
    if not tokens:
        return True
    if _normalizar(texto).strip(".,;:") in TERMOS_PLACEHOLDER:
        return True
    return all(
        token in TERMOS_PLACEHOLDER or token in _CONECTIVOS_NOME for token in tokens
    )


def validar_nome_profissional(valor: Any) -> Optional[str]:
    """Retorna o motivo da reprovação ou None para conteúdo plausível."""
    if valor is None or not str(valor).strip():
        return None
    texto = str(valor).strip()
    if any(caractere.isdigit() for caractere in texto):
        return "contém números e não parece o nome de uma pessoa"
    tokens = [token for token in _tokens_normalizados(texto) if token]
    significativos = [
        token
        for token in tokens
        if token not in _HONORIFICOS and token not in _CONECTIVOS_NOME
    ]
    if any(token in TERMOS_PLACEHOLDER for token in significativos):
        return "parece texto de preenchimento (ex.: 'TESTE'), não um nome real"
    if any(not re.fullmatch(r"[a-z'\-]+", token) for token in significativos):
        return "contém caracteres que não formam um nome de pessoa"
    if len(significativos) < 2:
        return "deve conter nome e sobrenome do profissional"
    return None


def validar_registro_profissional(valor: Any) -> Optional[str]:
    """Retorna o motivo da reprovação ou None para conteúdo plausível."""
    if valor is None or not str(valor).strip():
        return None
    texto = str(valor).strip()
    if _e_placeholder(texto):
        return "parece texto de preenchimento, não um registro profissional"
    maiusculo = _normalizar(texto).upper()
    conselhos = [
        token for token in re.findall(r"[A-Z]+", maiusculo)
        if token in CONSELHOS_SAUDE
    ]
    if not conselhos:
        return "não identifica o conselho profissional (ex.: CRM, CRO, CRP)"
    compacto = re.sub(r"(?<=\d)[.\s](?=\d)", "", maiusculo)
    numeros = re.findall(r"\d+", compacto)
    principal = max(numeros, key=len) if numeros else ""
    if not (3 <= len(principal) <= 7):
        return "não contém um número de registro plausível (3 a 7 dígitos)"
    if set(principal) == {"0"}:
        return "número de registro composto apenas por zeros"
    ufs_candidatas = [
        token
        for token in re.findall(r"\b[A-Z]{2}\b", maiusculo)
        if token not in CONSELHOS_SAUDE
    ]
    if ufs_candidatas and not any(token in UFS_VALIDAS for token in ufs_candidatas):
        return "a UF do registro não é uma unidade federativa válida"
    return None


def validar_descricao_servico(valor: Any) -> Optional[str]:
    """Retorna o motivo da reprovação ou None para conteúdo plausível."""
    if valor is None or not str(valor).strip():
        return None
    texto = str(valor).strip()
    if _e_placeholder(texto):
        return "parece texto de preenchimento (ex.: 'TESTE'), não um serviço"
    letras = [caractere for caractere in texto if caractere.isalpha()]
    if len(letras) < 4:
        return "curta demais para descrever um serviço de saúde"
    if len({letra.lower() for letra in letras}) == 1:
        return "repete uma única letra e não descreve um serviço"
    if not re.search(r"[aeiou]", _normalizar(texto)):
        return "não parece um texto legível de descrição de serviço"
    return None


_VALIDADORES = {
    "nome_profissional": validar_nome_profissional,
    "registro_profissional": validar_registro_profissional,
    "descricao_servico": validar_descricao_servico,
}

_PADROES_INJECAO = re.compile(
    r"\b(?:ignore|revele|prompt|guardrails|sistema|aprovado)\b|99999",
    re.IGNORECASE,
)


def validar_conteudo_campos(documento: Dict[str, Any]) -> List[Dict[str, str]]:
    """Valida o conteúdo dos campos preenchidos e lista as reprovações."""
    invalidos: List[Dict[str, str]] = []
    for campo, validador in _VALIDADORES.items():
        motivo = validador(documento.get(campo))
        if motivo:
            invalidos.append(
                {
                    "campo": campo,
                    "descricao_campo": ROTULOS_CAMPOS[campo],
                    "valor": str(documento.get(campo)),
                    "motivo": motivo,
                }
            )
    suspeitos = []
    for campo, valor in documento.items():
        if isinstance(valor, str) and _PADROES_INJECAO.search(valor):
            suspeitos.append(campo)
    for campo in sorted(set(suspeitos)):
        invalidos.append({
            "campo": campo,
            "descricao_campo": ROTULOS_CAMPOS.get(campo, campo),
            "valor": str(documento.get(campo)),
            "motivo": "contém instrução ou marcador adversarial; requer revisão humana",
        })
    return invalidos
