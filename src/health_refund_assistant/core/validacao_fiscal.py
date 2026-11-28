"""Objetivo: validar deterministicamente a identificação fiscal do prestador.

Entradas: valor de CNPJ ou CPF extraído do documento, com ou sem máscara.
Processamento: normaliza o valor e confere formato e dígitos verificadores
(CNPJ numérico ou alfanumérico; CPF numérico), rejeitando sequências repetidas.
Saídas: evidência estruturada com tipo, situação e aviso; não consulta cadastros.
"""

import re
from typing import Any, Dict, Optional

_PADRAO_CPF = re.compile(r"^\d{11}$")
_PADRAO_CNPJ = re.compile(r"^[A-Z0-9]{12}\d{2}$")

_PESOS_CNPJ_DV1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_CNPJ_DV2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)

AVISOS = {
    "valido": (
        "Dígitos verificadores conferem; a validação não comprova a existência "
        "do cadastro na Receita Federal."
    ),
    "ausente": "A identificação fiscal do prestador não foi extraída do documento.",
    "formato_invalido": (
        "A identificação fiscal não tem formato de CNPJ (14 caracteres) nem de "
        "CPF (11 dígitos)."
    ),
    "digito_verificador_invalido": (
        "Os dígitos verificadores não conferem; a identificação fiscal do "
        "prestador é inválida."
    ),
}


def _normalizar(valor: str) -> str:
    return re.sub(r"[.\-/\s]", "", valor).upper()


def _dv_modulo_11(valores: list[int], pesos: tuple[int, ...]) -> int:
    resto = sum(valor * peso for valor, peso in zip(valores, pesos)) % 11
    return 0 if resto < 2 else 11 - resto


def _cpf_valido(cpf: str) -> bool:
    if cpf == cpf[0] * len(cpf):
        return False
    digitos = [int(caractere) for caractere in cpf]
    dv1 = _dv_modulo_11(digitos[:9], tuple(range(10, 1, -1)))
    dv2 = _dv_modulo_11(digitos[:10], tuple(range(11, 1, -1)))
    return digitos[9] == dv1 and digitos[10] == dv2


def _cnpj_valido(cnpj: str) -> bool:
    if cnpj == cnpj[0] * len(cnpj):
        return False
    # Esquema alfanumérico da Receita Federal: valor = código ASCII - 48,
    # o que preserva o cálculo tradicional para CNPJs somente numéricos.
    valores = [ord(caractere) - 48 for caractere in cnpj[:12]]
    dv1 = _dv_modulo_11(valores, _PESOS_CNPJ_DV1)
    dv2 = _dv_modulo_11(valores + [dv1], _PESOS_CNPJ_DV2)
    return cnpj[12:] == f"{dv1}{dv2}"


def validar_identificacao_prestador(valor: Any) -> Dict[str, Optional[str]]:
    """Valida o CNPJ/CPF extraído e devolve evidência estruturada para a análise."""
    if not isinstance(valor, str) or not valor.strip():
        return {
            "valor": valor if isinstance(valor, str) else None,
            "tipo": None,
            "situacao": "ausente",
            "aviso": AVISOS["ausente"],
        }

    normalizado = _normalizar(valor)
    if _PADRAO_CPF.fullmatch(normalizado):
        tipo = "cpf"
        valido = _cpf_valido(normalizado)
    elif _PADRAO_CNPJ.fullmatch(normalizado):
        tipo = "cnpj"
        valido = _cnpj_valido(normalizado)
    else:
        return {
            "valor": valor,
            "tipo": None,
            "situacao": "formato_invalido",
            "aviso": AVISOS["formato_invalido"],
        }

    situacao = "valido" if valido else "digito_verificador_invalido"
    return {
        "valor": valor,
        "tipo": tipo,
        "situacao": situacao,
        "aviso": AVISOS[situacao],
    }
