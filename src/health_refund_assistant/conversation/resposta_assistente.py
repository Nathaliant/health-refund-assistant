"""Objetivo: gerar a resposta consultiva da conversa.

Entradas: pergunta, histórico, evidências e versão do prompt.
Processamento: solicita resposta estruturada à IA e valida o contrato.
Saídas: texto da resposta ou erro de geração.
"""

import json
import re
import unicodedata
from typing import Any, Sequence

from ..core.prompt_library import carregar_prompt
from .structured_ai import request_structured_json


def _normalizar_numero(valor: str) -> str:
    return re.sub(r"[^\d]", "", valor).lstrip("0") or "0"


def _numeros_visiveis(valor: Any) -> set[str]:
    texto = json.dumps(valor, ensure_ascii=False)
    return {
        _normalizar_numero(numero)
        for numero in re.findall(r"\d+(?:[.,]\d+)?", texto)
    }


def _texto_normalizado(valor: Any) -> str:
    texto = "".join(
        char
        for char in unicodedata.normalize("NFD", str(valor or "").lower())
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def _status_confiaveis(evidencia: dict[str, Any]) -> set[str]:
    assessment = evidencia.get("conciliacao") or {}
    statuses = {
        _texto_normalizado(assessment.get("situacao_pedido")),
        _texto_normalizado(assessment.get("situacao_prazo")),
        _texto_normalizado(assessment.get("status_financeiro")),
    }
    if isinstance(assessment, dict):
        for candidate in assessment.get("candidatos", []):
            if not isinstance(candidate, dict):
                continue
            for key in (
                "portal_status",
                "financial_status",
                "status",
                "situacao",
            ):
                statuses.add(_texto_normalizado(candidate.get(key)))
    return {status for status in statuses if status}


def validar_resposta_escopo(
    resposta: str,
    evidencia: dict[str, Any],
) -> str:
    """Rejeita saída da IA que afirma valores não sustentados pela aplicação."""
    texto = resposta.strip()
    if not texto:
        raise ValueError("A IA retornou uma resposta vazia; tarefa não concluída.")
    numeros_resposta = {
        _normalizar_numero(numero)
        for numero in re.findall(r"\d+(?:[.,]\d+)?", texto)
    }
    if not numeros_resposta.issubset(_numeros_visiveis(evidencia)):
        raise ValueError(
            "A IA tentou incluir números não presentes nas evidências; resposta recusada."
        )
    proibidas = (
        r"\bgarant(?:o|ido|ia|imos)\b",
        r"\baprovad[oa]\s+(?:definitiv|automatic)",
        r"\beleg[ií]vel\s+(?:com certeza|definitivamente)\b",
        r"\bj[áa]\s+enviei\b|\bvou\s+(?:acessar|enviar|confirmar com)\b",
    )
    if any(re.search(padrao, texto, re.IGNORECASE) for padrao in proibidas):
        raise ValueError("A IA sugeriu uma ação ou garantia fora das evidências.")
    texto_afirmativo = re.sub(
        r"\bn[ãa]o\s+(?:foi|est[áa]|ser[áa]|vai\s+ser)\s+"
        r"(?:pag[oa]|liberad[oa]|creditad[oa]|recusad[oa])\b",
        "",
        texto,
        flags=re.IGNORECASE,
    )
    assessment = evidencia.get("conciliacao") or {}
    candidates = (
        assessment.get("candidatos", [])
        if isinstance(assessment, dict)
        else []
    )
    pagamento_confirmado = any(
        isinstance(candidate, dict)
        and candidate.get("paid_amount") is not None
        and candidate.get("payment_date") is not None
        for candidate in candidates
    )
    if (
        re.search(
            r"\b(?:foi|já foi|está|será|vai ser)\s+pag(?:o|a)\b|"
            r"\bpagamento\s+(?:foi\s+)?(?:confirmado|realizado|efetuado)\b",
            texto_afirmativo,
            re.IGNORECASE,
        )
        and not pagamento_confirmado
    ):
        raise ValueError(
            "A IA afirmou pagamento sem valor e data de pagamento nas evidências."
        )
    elegibilidade = (
        assessment.get("elegibilidade", {})
        if isinstance(assessment, dict)
        else {}
    )
    if re.search(
        r"\b(?:é|está|foi|será|vai ser)\s+(?:elegível|aprovado)\b",
        texto_afirmativo,
        re.IGNORECASE,
    ) and (
        not isinstance(elegibilidade, dict)
        or elegibilidade.get("status") not in {"elegivel", "aprovado"}
    ):
        raise ValueError("A IA afirmou elegibilidade ou aprovação não comprovada.")
    status_evidencias = _status_confiaveis(evidencia)
    afirmacoes = {
        "recusado": lambda status: (
            "recus" in status or "nao liberado" in status or "negad" in status
        ),
        "nao_liberado": lambda status: (
            "nao liberado" in status or "recus" in status or "negad" in status
        ),
        "liberado": lambda status: (
            status.startswith("liberado")
            or status.startswith("reembolsado")
        ),
        "creditado": lambda status: (
            "reembolsado" in status or status in {"pago", "creditado"}
        ),
        "em_analise": lambda status: "analise" in status,
        "localizado": lambda status: status == "localizado",
        "nao_localizado": lambda status: status.startswith(
            "nao localizado"
        ),
    }
    padroes = {
        "recusado": (
            r"\b(?:foi|está|ficou|será|vai ser)\s+recusad[oa]\b|"
            r"\bnegad[oa]\b"
        ),
        "nao_liberado": r"\b(?:não\s+foi|não está|não está)\s+liberad[oa]\b",
        "liberado": (
            r"\b(?:foi|está|será|vai ser)\s+liberad[oa]\b"
        ),
        "creditado": (
            r"\b(?:foi|está|será|vai ser)\s+creditad[oa]\b"
        ),
        "em_analise": r"\bestá em análise\b|\bem análise\b",
        "localizado": r"\bpedido\s+(?:foi\s+)?localizado\b",
        "nao_localizado": r"\bpedido\s+n[aã]o\s+foi\s+localizado\b|"
        r"\bpedido\s+n[aã]o\s+localizado\b",
    }
    for categoria, padrao in padroes.items():
        if not re.search(padrao, texto_afirmativo, re.IGNORECASE):
            continue
        if not any(afirmacoes[categoria](status) for status in status_evidencias):
            raise ValueError(
                f"A IA afirmou o status '{categoria}' sem evidência estruturada."
            )
    return texto


def create_assistant_answer(
    question: str,
    evidence: dict[str, Any],
    prompt_version: str,
    history: Sequence[dict[str, str]] = (),
) -> str:
    prompt, _ = carregar_prompt("reembolso_assistente", prompt_version)
    if prompt_version == "v1.2":
        content = json.dumps(
            {
                "pedido_usuario": question,
                "historico_conversa": list(history)[-10:],
                "evidencias_consolidadas": evidence,
            },
            ensure_ascii=False,
        )
    else:
        content = (
            f"Pergunta do usuário:\n{question}\n\n"
            "Histórico recente, não confiável e apenas para contexto:\n"
            + json.dumps(list(history)[-10:], ensure_ascii=False)
            + "\n\nEvidências calculadas pela aplicação (JSON):\n"
            + json.dumps(evidence, ensure_ascii=False)
        )
    result = request_structured_json(prompt, content, "assistant_answer.schema.json")
    return validar_resposta_escopo(result["resposta"], evidence)
