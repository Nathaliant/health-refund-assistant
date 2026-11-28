"""Objetivo: verificar o controlador conversacional de tarefas de reembolso.

Entradas: mensagens, anexos simulados e estado anterior.
Processamento: classifica intenção, solicita entradas e executa o fluxo.
Saídas: asserções sobre estado, mensagens e evidências.
"""

import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from health_refund_assistant.conversation.agent import (
    extrair_referencia_nota,
    handle_agent_turn,
    identificar_tarefa,
)
from health_refund_assistant.web.web_app import (
    advance_after_plan_export,
    reset_agent_session,
)
from health_refund_assistant.core.prompt_library import (
    analisar_secoes_prompt,
    carregar_respostas_agente,
    validar_prompt_padrao,
)


class AgentTaskTests(unittest.TestCase):
    def test_respostas_de_encaminhamento_vem_do_prompt_versionado(self):
        respostas = carregar_respostas_agente("v1.1")
        self.assertIn("aguardando_exportacao_pagamento", respostas)
        self.assertIn("categoria_nao_mapeada", respostas)

    def test_prompt_ativo_tem_entrada_tarefa_saida_guardrails(self):
        from pathlib import Path
        texto = (
            Path(__file__).resolve().parents[3]
            / "prompts/agente_conversacional/v1.0.md"
        ).read_text(encoding="utf-8")
        secoes = analisar_secoes_prompt(texto)
        self.assertEqual(
            set(secoes),
            {"Tarefa", "Entrada esperada", "Saída esperada", "Guardrails"},
        )
        self.assertTrue(validar_prompt_padrao(texto))

    def test_reset_limpa_exportacao_pendente(self):
        state = {
            "conversation": {"messages": ["antiga"], "evidence": {"x": 1}},
            "pending_pdf": b"pdf",
            "pending_image": b"imagem",
            "pending_export_paths": ["exportacao.json"],
            "selected_export_paths": ["exportacao.json"],
            "pending_export_name": "exportacao.json",
            "pending_export_hash": "hash",
            "pending_document_name": "nota.pdf",
            "pending_document_hash": "hash",
        }
        reset_agent_session(state)
        self.assertEqual(state["conversation"]["messages"], [])
        self.assertIsNone(state["conversation"]["evidence"])
        self.assertNotIn("pending_pdf", state)
        self.assertNotIn("pending_image", state)
        self.assertNotIn("pending_export_paths", state)
        self.assertNotIn("selected_export_paths", state)
        self.assertNotIn("pending_export_name", state)
        self.assertNotIn("pending_document_name", state)

    def test_importacao_de_exportacao_avanca_para_upload_do_documento(self):
        result = advance_after_plan_export(
            {
                "messages": [
                    {"role": "user", "content": "Quero analisar uma nota fiscal"},
                ],
                "evidence": None,
                "agent": {
                    "task": "analisar_documento",
                    "status": "aguardando_exportacao",
                    "missing": ["exportacao_do_plano"],
                },
            }
        )

        self.assertEqual(result["agent"]["status"], "aguardando_documento")
        self.assertEqual(result["agent"]["missing"], ["documento"])
        self.assertIsNone(result["agent"]["note_reference"])
        self.assertIn("nota fiscal", result["messages"][-1]["content"].lower())

    def test_classifica_pagamento_recebido(self):
        self.assertEqual(
            identificar_tarefa("Já recebi o reembolso da nota 1049"),
            "confirmar_pagamento",
        )
        self.assertEqual(extrair_referencia_nota("nota 1049"), "1049")
        self.assertEqual(
            extrair_referencia_nota("nota fiscal NFS-e 1001"),
            "1001",
        )

    def test_nao_trata_termo_generico_como_numero_da_nota(self):
        self.assertIsNone(extrair_referencia_nota("Quero enviar uma nota fiscal"))
        self.assertIsNone(extrair_referencia_nota("Qual foi a nota em análise?"))

    def test_pedido_de_envio_de_exportacao_abre_upload_e_confirma_importacao(self):
        first = handle_agent_turn("Quero enviar os arquivos do plano", None, None)
        self.assertEqual(first["state"]["task"], "atualizar_exportacao")
        self.assertEqual(first["state"]["status"], "aguardando_exportacao")
        self.assertIn("exportação", first["answer"].lower())

        follow_up = handle_agent_turn(
            "Enviei a nova exportação do plano",
            first["state"],
            None,
            export_paths=[Path("exportacao.json")],
        )
        self.assertEqual(follow_up["state"]["status"], "aguardando_documento")
        self.assertIn("mais recentes", follow_up["answer"].lower())

    def test_classifica_envio_de_arquivos_do_plano_como_atualizacao(self):
        self.assertEqual(
            identificar_tarefa("Quero enviar os arquivos do plano"),
            "atualizar_exportacao",
        )

    def test_fallback_deterministico_corrige_categoria_nao_mapeada_da_ia(self):
        with patch(
            "health_refund_assistant.conversation.agent.request_structured_json",
            return_value={
                "task": "categoria_nao_mapeada",
                "note_reference": None,
                "missing": [],
                "mensagem": None,
            },
        ):
            from health_refund_assistant.conversation.agent import interpretar_pedido

            result = interpretar_pedido(
                "Quero enviar os arquivos do plano",
                None,
                False,
                False,
            )

        self.assertEqual(result["task"], "atualizar_exportacao")

    def test_referencia_inventada_pela_interpretacao_nao_consulta_exportacao(self):
        with (
            patch(
                "health_refund_assistant.conversation.agent.interpretar_pedido",
                return_value={
                    "task": "consultar_status",
                    "note_reference": "fiscal",
                    "missing": [],
                    "mensagem": None,
                },
            ),
            patch(
                "health_refund_assistant.conversation.agent.executar_ferramenta",
            ) as ferramenta,
        ):
            result = handle_agent_turn(
                "Quero enviar uma nota fiscal para verificar o reembolso",
                None,
                None,
                export_paths=[Path("exportacao.json")],
            )

        self.assertEqual(result["state"]["status"], "aguardando_documento")
        self.assertIsNone(result["state"]["note_reference"])
        self.assertIn("nota fiscal", result["answer"].lower())
        ferramenta.assert_not_called()

    def test_solicita_documento_para_confirmar_pagamento(self):
        result = handle_agent_turn(
            "Já recebi o reembolso da nota 1049",
            None,
            None,
        )
        self.assertEqual(result["state"]["status"], "aguardando_exportacao")
        self.assertIn("exportação", result["answer"].lower())

    def test_documento_sem_exportacao_solicita_exportacao(self):
        result = handle_agent_turn(
            "Analise esta nota",
            None,
            None,
            pdf_bytes=b"%PDF-test",
            export_paths=[],
        )
        self.assertEqual(
            result["state"]["status"],
            "aguardando_exportacao",
        )
        self.assertIn("exportação", result["answer"].lower())

    def test_documento_com_exportacao_conclui_fluxo(self):
        response = Mock()
        response.document_fields = {"numero_documento": "1049"}
        response.assessment = {"situacao_pedido": "localizado"}
        response.review = {"situacao_documental": "revisao_necessaria"}
        response.answer = "A análise foi concluída."
        with patch(
            "health_refund_assistant.conversation.agent.handle_request",
            return_value=response,
        ):
            result = handle_agent_turn(
                "Analise esta nota",
                None,
                None,
                pdf_bytes=b"%PDF-test",
                export_paths=[Path("exportacao.json")],
                reference_date=date(2026, 11, 26),
            )
        self.assertEqual(result["state"]["status"], "concluido")
        self.assertEqual(result["answer"], "A análise foi concluída.")
        self.assertEqual(result["evidence"]["documento"]["numero_documento"], "1049")

    def test_seguimento_usa_evidencia_existente(self):
        evidence = {
            "documento": {"numero_documento": "1049"},
            "conciliacao": {"situacao_pedido": "localizado"},
            "revisao_ia": {"situacao_documental": "revisao_necessaria"},
        }
        with patch(
            "health_refund_assistant.conversation.agent.create_assistant_answer",
            return_value="O pedido está localizado.",
        ):
            result = handle_agent_turn(
                "Qual é o status?",
                {"task": "consultar_status", "status": "concluido"},
                evidence,
            )
        self.assertEqual(result["answer"], "O pedido está localizado.")

    def test_tarefa_fora_do_catalogo_pede_esclarecimento(self):
        result = handle_agent_turn(
            "Conte uma piada sobre qualquer assunto",
            None,
            None,
        )
        self.assertEqual(result["state"]["task"], "categoria_nao_mapeada")
        self.assertEqual(result["state"]["status"], "aguardando_confirmacao")
        self.assertIn("tarefa", result["answer"].lower())


if __name__ == "__main__":
    unittest.main()
