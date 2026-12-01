"""Objetivo: testar correções OCR de layouts oficiais brasileiros.

Entradas: campos VLM ambíguos e texto OCR simulado.
Processamento: recupera número da NFS-e ou CPF profissional.
Saídas: asserções sem alterar os demais campos.
"""

import base64
import io
import unittest
from unittest.mock import patch

from PIL import Image

from health_refund_assistant.documents.ocr_corrections import (
    corrigir_campos_por_ocr,
)


class OcrCorrectionsTests(unittest.TestCase):
    def setUp(self):
        image = io.BytesIO()
        Image.new("RGB", (2, 2), "white").save(image, format="PNG")
        self.image = base64.b64encode(image.getvalue()).decode("ascii")

    def test_corrige_chave_danfse_para_numero_da_nfse(self):
        fields = {
            "numero_documento": "1234567890" * 5,
            "cnpj_cpf_prestador": "11.222.333/0001-81",
            "prestador": "Clínica",
        }
        ocr = (
            "NÚMERO DA NFS-E COMPETÊNCIA\n"
            "NFS-SINT-001 11/2026\n"
            "CHAVE DE ACESSO\n12345678901234567890"
        )
        with patch(
            "health_refund_assistant.documents.ocr_corrections."
            "pytesseract.image_to_string",
            return_value=ocr,
        ):
            result = corrigir_campos_por_ocr(self.image, fields)
        self.assertEqual(result["numero_documento"], "NFS-SINT-001")
        self.assertEqual(result["prestador"], "Clínica")

    def test_corrige_cpf_profissional_receita_saude(self):
        fields = {
            "numero_documento": "RS-001",
            "cnpj_cpf_prestador": None,
            "nome_profissional": "Dra. Fictícia",
        }
        ocr = (
            "CPF DO PROFISSIONAL REGISTRO PROFISSIONAL\n"
            "111.222.333-44 CRM 123456/SP\n"
            "CPF DO PAGADOR\n000.000.000-00"
        )
        with patch(
            "health_refund_assistant.documents.ocr_corrections."
            "pytesseract.image_to_string",
            return_value=ocr,
        ):
            result = corrigir_campos_por_ocr(self.image, fields)
        self.assertEqual(result["cnpj_cpf_prestador"], "111.222.333-44")

    def test_nao_executa_ocr_quando_campos_nao_sao_ambiguos(self):
        fields = {
            "numero_documento": "NF-123",
            "cnpj_cpf_prestador": "11.222.333/0001-81",
            "prestador": "Clínica Sintética",
        }
        with patch(
            "health_refund_assistant.documents.ocr_corrections."
            "pytesseract.image_to_string"
        ) as ocr:
            result = corrigir_campos_por_ocr(self.image, fields)
        ocr.assert_not_called()
        self.assertIs(result, fields)


if __name__ == "__main__":
    unittest.main()
