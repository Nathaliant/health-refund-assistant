"""Objetivo: validar por IA a descrição do serviço extraída do documento.

Entradas: descrição extraída, nome do profissional e versão do prompt.
Processamento: solicita classificação estruturada e confere consistência.
Saídas: classificação validada ou erro; não comprova a execução do serviço.
"""

import json
from typing import Any, Optional

from ..core.prompt_library import carregar_prompt
from .structured_ai import request_structured_json


def validar_descricao_servico_ia(
    descricao: str,
    nome_profissional: Optional[str] = None,
    prompt_version: str = "v1.0",
) -> dict[str, Any]:
    """Classifica se a descrição corresponde a um serviço de saúde."""
    if not descricao or not descricao.strip():
        raise ValueError("A descrição do serviço está vazia; validação não executada.")
    prompt, _ = carregar_prompt("validacao_descricao", prompt_version)
    content = [
        {
            "type": "text",
            "text": json.dumps(
                {
                    "descricao_servico": descricao,
                    "nome_profissional": nome_profissional,
                },
                ensure_ascii=False,
            ),
        }
    ]
    resultado = request_structured_json(
        prompt, content, "service_description_check.schema.json"
    )
    if not resultado["justificativa"].strip():
        raise ValueError("A validação da descrição não apresentou justificativa.")
    e_saude = resultado["categoria"] != "nao_e_servico_saude"
    if resultado["descricao_e_servico_saude"] is not e_saude:
        raise ValueError(
            "A validação da descrição retornou categoria e veredito contraditórios."
        )
    return resultado
