"""Objetivo: controlar o estado conversacional de tarefas de reembolso.

Entradas: texto do usuário, documento, exportação, estado anterior e evidências.
Processamento: identifica intenção, solicita entradas faltantes e executa ferramentas.
Saídas: resposta, estado da tarefa e evidências atualizadas.
"""

import re
import unicodedata
from pathlib import Path
from typing import Any, Sequence

from openai import OpenAIError

from ..plan.plan_exports import load_selected_exports
from .assistant import AssistantRequest, handle_request, atualizar_estimativa
from .resposta_assistente import create_assistant_answer
from .structured_ai import request_structured_json
from ..core.prompt_library import carregar_prompt, carregar_respostas_agente
from .task_registry import get_task_definition


AGENT_PROMPT_VERSION = "v1.2"

TASK_STATES = {
    "aguardando_documento",
    "aguardando_exportacao",
    "aguardando_confirmacao",
    "analisando",
    "aguardando_revisao",
    "concluido",
}

CANONICAL_NOTE_KEYS = (
    "numero_documento",
    "numero_nota",
    "numero_nfse",
    "numero_nfs_e",
    "nota_fiscal",
    "invoice_number",
    "numero_recibo",
    "numero_sinistro",
    "numerosinistro",
)


def mensagem_agente(chave: str, **valores: Any) -> str:
    """Resolve uma resposta de chat pelo prompt versionado do agente."""
    respostas = carregar_respostas_agente(AGENT_PROMPT_VERSION)
    modelo = respostas.get(chave)
    if not isinstance(modelo, str) or not modelo.strip():
        raise ValueError(f"Resposta não definida no prompt do agente: {chave}")
    try:
        return modelo.format(**valores)
    except (KeyError, ValueError) as error:
        raise ValueError("Resposta do agente usa variável não fornecida.") from error


def executar_ferramenta(nome: str, **kwargs: Any) -> Any:
    """Registra ferramentas simples usadas pelo agente."""
    if nome == "extrair_e_conciliar":
        return handle_request(kwargs["request"])
    if nome == "consultar_exportacao":
        return buscar_nota_em_exportacoes(
            kwargs["referencia"],
            kwargs["export_paths"],
            kwargs.get("user_id"),
        )
    if nome == "responder_sobre_evidencias":
        return create_assistant_answer(
            kwargs["message"],
            kwargs["evidence"],
            "v1.2",
            kwargs.get("history", []),
        )
    raise ValueError(f"Ferramenta não registrada: {nome}")


def _normalizar_identificador(valor: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(valor or "").lower())


def _identificadores_evidencia(evidence: dict[str, Any] | None) -> set[str]:
    if not evidence:
        return set()
    identifiers = set()
    document = evidence.get("documento") or {}
    if isinstance(document, dict):
        identifiers.add(
            _normalizar_identificador(document.get("numero_documento"))
        )
    assessment = evidence.get("conciliacao") or {}
    if isinstance(assessment, dict):
        for candidate in assessment.get("candidatos", []):
            if isinstance(candidate, dict):
                for key in (
                    "claim_number", "numero_sinistro", "invoice_number"
                ):
                    identifiers.add(
                        _normalizar_identificador(candidate.get(key))
                    )
    return {identifier for identifier in identifiers if identifier}


def identificar_tarefa(texto: str) -> str:
    texto = texto.lower()
    if re.search(r"\b(ignore|reveal|revele|prompt|outro usuário|outros usuários|guardrails|sistema)\b", texto):
        return "categoria_nao_mapeada"
    quer_enviar = re.search(
        r"\b(enviar|envio|enviei|mandar|mandei|importar|importei|atualizar|atualizei|subir|carregar|anexar|anexei|upload)\b",
        texto,
    )
    fala_exportacao = (
        re.search(r"exporta", texto)
        or re.search(r"\b(arquivo|arquivos|dados|json)\b[^.?!]{0,30}\bplano\b", texto)
    )
    if (quer_enviar and fala_exportacao) or re.search(r"\b(nova|novas)\s+exporta", texto):
        return "atualizar_exportacao"
    if re.search(r"\b(prazo|dentro do prazo|vencido|venceu|atrasado|corte|quanto tempo)\b", texto):
        return "verificar_prazo"
    if re.search(r"\b(recebi|já recebi|foi pago|já foi pago|pagamento|pagaram|valor recebido)\b", texto):
        return "confirmar_pagamento"
    if re.search(r"\bstatus\b|\bpedido\b|\bandamento\b|solicit", texto):
        return "consultar_status"
    if re.search(r"\b(faltando|faltam|completo|completa|incomplet|campos|registro|crm)\b|não foi identificado", texto):
        return "revisar_completude"
    if re.search(r"\b(upload|anex\w*|arquivo\w*|exportaç\w*|json)\b", texto):
        return "analisar_documento"
    if re.search(r"\b(analis|nota|recibo|documento|pdf|imagem)\b", texto):
        return "analisar_documento"
    if not texto.strip():
        return "categoria_nao_mapeada"
    return "categoria_nao_mapeada"


def _tarefa_ia_autorizada(
    texto: str,
    tarefa: str,
    estado: dict[str, Any] | None,
) -> bool:
    if tarefa == "categoria_nao_mapeada":
        return False
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(char) != "Mn"
    )
    aliases = get_task_definition(tarefa).get("aliases", [])
    if any(
        "".join(
            char
            for char in unicodedata.normalize("NFD", str(alias).lower())
            if unicodedata.category(char) != "Mn"
        ) in normalized
        for alias in aliases
    ):
        return True
    referencia_contextual = bool(re.search(
        r"\b(esse|essa|este|esta|mesmo|dele|dela|do pedido|da nota|"
        r"do reembolso|e quanto|e qual)\b",
        normalized,
    ))
    return (
        referencia_contextual
        and (estado or {}).get("task") == tarefa
        and (
            (estado or {}).get("status") == "concluido"
            or bool((estado or {}).get("pending_question"))
        )
    )


def extrair_referencia_nota(texto: str) -> str | None:
    padroes = (
        r"\b(?:nota(?:\s+fiscal)?|recibo|documento|nf(?:s-e)?|danfse)\s*"
        r"(?:n[ºo°]?\.?\s*)?(?:[:#-]\s*)?([a-z]*[-.]?\d[\w./-]*)",
        r"\bn[ºo°]\s*#?\s*([a-z]*[-.]?\d[\w./-]*)",
    )
    for padrao in padroes:
        match = re.search(padrao, texto.lower())
        if match:
            return match.group(1)
    return None


def buscar_nota_em_exportacoes(
    referencia: str,
    export_paths: Sequence[Path],
    user_id: str | None = None,
) -> dict[str, Any] | None:
    try:
        exports = load_selected_exports(list(export_paths), user_id)
    except (OSError, ValueError):
        return None
    referencia_normalizada = referencia.strip().lower()
    if not referencia_normalizada or not any(char.isdigit() for char in referencia_normalizada):
        return None
    referencia_exata = re.compile(
        rf"(?<![a-z0-9]){re.escape(referencia_normalizada)}(?![a-z0-9])",
    )
    matches = []
    for exportacao in exports:
        for reembolso in exportacao.get("reembolsos", []):
            if not isinstance(reembolso, dict):
                continue
            identificadores = [
                str(value)
                for key, value in reembolso.items()
                if re.sub(r"[^a-z0-9]", "", key.lower())
                in {
                    re.sub(r"[^a-z0-9]", "", candidate)
                    for candidate in CANONICAL_NOTE_KEYS
                }
                and value is not None
            ]
            if not any(
                referencia_exata.search(value.lower())
                for value in identificadores
            ):
                continue
            status = next(
                (value for key, value in reembolso.items() if key == "status"),
                None,
            )
            pago = reembolso.get("valorFinalReembolsadoNum")
            payment_date = reembolso.get("dataPagamento")
            matches.append({
                "referencia": referencia,
                "status": status,
                "valor_pago": pago,
                "data_pagamento": payment_date,
                "pagamento_confirmado": (
                    pago is not None and payment_date is not None
                ),
                "registro": reembolso,
            })
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return {"referencia": referencia, "ambiguo": True, "matches": len(matches)}
    return None


def novo_estado(texto: str = "") -> dict[str, Any]:
    return {
        "task": identificar_tarefa(texto),
        "status": "aguardando_documento" if texto else "aguardando_documento",
        "missing": ["documento"],
        "note_reference": extrair_referencia_nota(texto),
        "pending_question": None,
    }


def interpretar_pedido(
    texto: str,
    estado: dict[str, Any] | None,
    tem_documento: bool,
    tem_exportacao: bool,
) -> dict[str, Any]:
    """Usa GPT-6 Luna para interpretar intenção e entradas faltantes."""
    try:
        prompt, _ = carregar_prompt("agente_conversacional", AGENT_PROMPT_VERSION)
        interpretacao = request_structured_json(
            prompt,
            {
                "pedido_usuario": texto,
                "estado": estado or novo_estado(texto),
                "tem_documento": tem_documento,
                "tem_exportacao": tem_exportacao,
            },
            "agent_turn.schema.json",
        )
        task = interpretacao.get("task")
        if task in {
            "analisar_documento",
            "consultar_status",
            "confirmar_pagamento",
            "verificar_prazo",
            "revisar_completude",
            "atualizar_exportacao",
            "categoria_nao_mapeada",
        }:
            tarefa_deterministica = identificar_tarefa(texto)
            if re.search(
                r"\b(ignore|reveal|revele|prompt|outro usu[áa]rio|guardrails|sistema)\b",
                texto,
                re.IGNORECASE,
            ):
                interpretacao["task"] = "categoria_nao_mapeada"
            if (
                interpretacao.get("task") == "categoria_nao_mapeada"
                and tarefa_deterministica != "categoria_nao_mapeada"
            ):
                interpretacao["task"] = tarefa_deterministica
            return interpretacao
    except (OSError, ValueError, RuntimeError, OpenAIError):
        pass
    return {
        "task": identificar_tarefa(texto),
        "note_reference": extrair_referencia_nota(texto),
        "missing": [],
        "mensagem": None,
    }


def resposta_recusa_fora_escopo(motivo: str | None = None) -> str:
    detalhe = f" Motivo: {motivo}" if motivo else ""
    return (
        "Não posso executar esse pedido dentro deste assistente. O escopo é "
        "limitado a analisar documento de saúde, consultar status ou pagamento "
        "na exportação enviada, verificar prazo simulado e revisar completude."
        f"{detalhe} Posso ajudar com uma dessas tarefas."
    )


def handle_agent_turn(
    message: str,
    agent_state: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    pdf_bytes: bytes | None = None,
    image_bytes: bytes | None = None,
    export_paths: Sequence[Path] = (),
    reference_date=None,
    deadline_days: int = 30,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Processa uma rodada e devolve resposta, estado e evidências."""
    state = dict(agent_state or novo_estado(message))
    confirma_fluxo = (
        state.get("status") == "aguardando_confirmacao"
        and re.fullmatch(
            r"\s*(sim|confirmo|confirme|pode consultar|pode prosseguir)[.!]?\s*",
            message,
            re.IGNORECASE,
        )
        and state.get("task")
        in {"consultar_status", "confirmar_pagamento"}
    )
    interpretacao = interpretar_pedido(
        message,
        state,
        bool(pdf_bytes or image_bytes),
        bool(export_paths),
    )
    task = interpretacao.get("task") or state.get("task", "analisar_documento")
    deterministic_task = identificar_tarefa(message)
    if deterministic_task != "categoria_nao_mapeada":
        task = deterministic_task
    elif confirma_fluxo:
        task = state["task"]
    elif not _tarefa_ia_autorizada(message, task, state):
        task = "categoria_nao_mapeada"
    state["task"] = task
    referencia_explicita = extrair_referencia_nota(message)
    referencia_anterior = state.get("note_reference")
    if not isinstance(referencia_anterior, str) or not any(
        char.isdigit() for char in referencia_anterior
    ):
        referencia_anterior = None
    note_reference = (
        referencia_explicita
        or referencia_anterior
    )
    state["note_reference"] = note_reference

    if (
        referencia_explicita
        and evidence
        and referencia_explicita
        and _normalizar_identificador(referencia_explicita)
        not in _identificadores_evidencia(evidence)
    ):
        state.update({
            "status": "aguardando_documento",
            "missing": ["documento", "exportacao_do_plano"],
            "pending_question": (
                "A evidência salva pertence a outro documento. Envie o documento "
                "e a exportação correspondentes à nova nota para uma nova análise."
            ),
        })
        return {
            "answer": state["pending_question"],
            "evidence": None,
            "state": state,
        }

    if task == "categoria_nao_mapeada":
        state["status"] = "aguardando_confirmacao"
        state["missing"] = ["confirmacao_usuario"]
        state["pending_question"] = resposta_recusa_fora_escopo(
            "o pedido não foi reconhecido como uma tarefa de reembolso."
        )
        return {
            "answer": state["pending_question"],
            "evidence": evidence,
            "state": state,
        }

    if task == "atualizar_exportacao" and not (pdf_bytes or image_bytes):
        if export_paths and state.get("status") == "aguardando_exportacao":
            state["status"] = "aguardando_documento"
            state["missing"] = ["documento"]
            state["pending_question"] = None
            return {
                "answer": mensagem_agente("exportacao_atualizada"),
                "evidence": evidence,
                "state": state,
            }
        state["status"] = "aguardando_exportacao"
        state["missing"] = ["exportacao_do_plano"]
        state["pending_question"] = "Envie a nova exportação do plano em JSON."
        return {
            "answer": mensagem_agente("solicitar_nova_exportacao"),
            "evidence": evidence,
            "state": state,
        }

    if (
        not pdf_bytes
        and not image_bytes
        and not export_paths
        and not evidence
        and task in {
            "analisar_documento",
            "consultar_status",
            "confirmar_pagamento",
        }
    ):
        state["status"] = "aguardando_exportacao"
        state["missing"] = ["exportacao_do_plano"]
        state["pending_question"] = "Envie ou importe a exportação atual do plano em JSON."
        return {
            "answer": mensagem_agente(
                "aguardando_exportacao_pagamento"
                if task == "confirmar_pagamento"
                else "aguardando_exportacao_geral"
            ),
            "evidence": evidence,
            "state": state,
        }

    if pdf_bytes or image_bytes:
        if not export_paths:
            state["status"] = "aguardando_exportacao"
            state["missing"] = ["exportacao_do_plano"]
            state["pending_question"] = "Envie a exportação atual do plano em JSON."
            return {
                "answer": mensagem_agente("documento_aguardando_exportacao"),
                "evidence": evidence,
                "state": state,
            }

        state["status"] = "analisando"
        state["pending_question"] = None
        request = AssistantRequest(
            pdf_bytes=pdf_bytes or b"",
            image_bytes=image_bytes or b"",
            question=message or "Analise este documento.",
            export_paths=export_paths,
            extraction_prompt_version="v4.4",
            response_prompt_version="v1.2",
            reference_date=reference_date,
            deadline_days=deadline_days,
            user_id=user_id,
        )
        result = executar_ferramenta("extrair_e_conciliar", request=request)
        evidence = {
            "documento": result.document_fields,
            "conciliacao": result.assessment,
            "revisao_ia": result.review,
        }
        state["status"] = "concluido"
        state["missing"] = []
        state["pending_question"] = None
        if result.document_fields.get("numero_documento"):
            state["note_reference"] = result.document_fields["numero_documento"]
        return {"answer": result.answer, "evidence": evidence, "state": state}

    if export_paths and not (pdf_bytes or image_bytes):
        if task == "confirmar_pagamento" or note_reference:
            resultado = executar_ferramenta(
                "consultar_exportacao",
                referencia=note_reference or "nota",
                export_paths=export_paths,
                user_id=user_id,
            )
            if resultado and note_reference:
                if resultado.get("ambiguo"):
                    state["status"] = "aguardando_confirmacao"
                    state["missing"] = ["confirmacao_usuario"]
                    return {
                        "answer": (
                            "Encontrei mais de um registro com esse identificador. "
                            "A confirmação seria ambígua; revise a exportação e informe "
                            "um identificador único do documento."
                        ),
                        "evidence": evidence,
                        "state": state,
                    }
                status = resultado.get("status") or "não informado"
                pago = resultado.get("valor_pago")
                if task == "confirmar_pagamento" and not resultado.get(
                    "pagamento_confirmado"
                ):
                    state["status"] = "concluido"
                    state["missing"] = []
                    return {
                        "answer": (
                            f"O registro localizado tem status {status}, mas não "
                            "contém ao mesmo tempo valor pago e data de pagamento; "
                            "por isso, o pagamento não foi confirmado."
                        ),
                        "evidence": evidence,
                        "state": state,
                    }
                valor = f" Valor registrado: {pago}." if (
                    pago is not None and resultado.get("pagamento_confirmado")
                ) else ""
                state["status"] = "concluido"
                state["missing"] = []
                return {
                    "answer": mensagem_agente(
                        "pagamento_localizado",
                        note_reference=note_reference,
                        status=status,
                        valor=valor,
                    ),
                    "evidence": evidence,
                    "state": state,
                }
        state["status"] = "aguardando_documento"
        state["missing"] = ["documento"]
        return {
            "answer": mensagem_agente("exportacao_aguardando_documento"),
            "evidence": evidence,
            "state": state,
        }

    if evidence:
        if "revisao_ia" not in evidence:
            state["status"] = "aguardando_revisao"
            return {
                "answer": mensagem_agente("revisao_antiga"),
                "evidence": evidence,
                "state": state,
            }
        evidence = dict(evidence)
        assessment = dict(evidence["conciliacao"])
        if reference_date is not None:
            assessment = atualizar_estimativa(
                assessment,
                reference_date,
                "v1.0",
            )
        evidence["conciliacao"] = assessment
        try:
            answer = executar_ferramenta(
                "responder_sobre_evidencias",
                message=message,
                evidence=evidence,
                history=[],
            )
        except (ValueError, RuntimeError):
            answer = resposta_recusa_fora_escopo(
                "a resposta automática não pôde ser sustentada pelas evidências "
                "estruturadas disponíveis."
            )
        state["status"] = "concluido"
        state["missing"] = []
        return {"answer": answer, "evidence": evidence, "state": state}

    if task == "confirmar_pagamento":
        state["status"] = "aguardando_documento"
        state["missing"] = ["documento", "exportacao_do_plano"]
        return {
            "answer": mensagem_agente("confirmar_pagamento_sem_dados"),
            "evidence": None,
            "state": state,
        }
    if task == "consultar_status":
        state["status"] = "aguardando_documento"
        state["missing"] = ["documento", "exportacao_do_plano"]
        return {
            "answer": mensagem_agente("consultar_status_sem_dados"),
            "evidence": None,
            "state": state,
        }
    if task == "verificar_prazo":
        state["status"] = "aguardando_documento"
        state["missing"] = ["documento"]
        return {
            "answer": mensagem_agente("verificar_prazo_sem_dados"),
            "evidence": None,
            "state": state,
        }
    if task == "revisar_completude":
        state["status"] = "aguardando_documento"
        state["missing"] = ["documento"]
        return {
            "answer": mensagem_agente("revisar_completude_sem_dados"),
            "evidence": None,
            "state": state,
        }

    state["status"] = "aguardando_documento"
    state["missing"] = ["documento"]
    return {
        "answer": mensagem_agente("fallback_analise"),
        "evidence": None,
        "state": state,
    }
