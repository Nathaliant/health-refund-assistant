"""Objetivo: validar anexos fora do contrato sem processá-los como documentos.

Entradas: bytes vazios, extensão falsa, imagem mínima e PDF sintético.
Processamento: valida extensão, assinatura, tamanho e páginas.
Saídas: asserções de erro explícito ou tipo aceito.
"""

import io
import unittest

import pymupdf
from PIL import Image

from health_refund_assistant.documents.upload_validation import (
    MAX_DOCUMENT_BYTES,
    validar_anexo_documento,
)


class UploadValidationTests(unittest.TestCase):
    def test_rejeita_extensoes_e_conteudo_falso(self):
        invalid = [
            ("nota.txt", b"texto"),
            ("nota.png", b""),
            ("nota.png", b"not-image"),
            ("nota.jpg", b"\x89PNG\r\n\x1a\n"),
            ("nota.pdf", b"%PDF-not-real"),
        ]
        for name, content in invalid:
            with self.subTest(name=name, content=content[:12]):
                with self.assertRaises(ValueError):
                    validar_anexo_documento(name, content)

    def test_rejeita_arquivo_acima_do_limite(self):
        with self.assertRaisesRegex(ValueError, "25 MB"):
            validar_anexo_documento(
                "nota.png", b"\x00" * (MAX_DOCUMENT_BYTES + 1)
            )

    def test_aceita_imagem_e_pdf_reais(self):
        image = io.BytesIO()
        Image.new("RGB", (2, 2), "white").save(image, format="PNG")
        self.assertEqual(
            validar_anexo_documento("nota.PNG", image.getvalue()),
            ".png",
        )

        document = pymupdf.open()
        document.new_page(width=10, height=10)
        pdf = document.tobytes()
        document.close()
        self.assertEqual(validar_anexo_documento("nota.pdf", pdf), ".pdf")

    def test_rejeita_pdf_com_estrutura_invalida(self):
        with self.assertRaises(ValueError):
            validar_anexo_documento("vazio.pdf", b"%PDF-1.7\nsem objetos")


if __name__ == "__main__":
    unittest.main()
