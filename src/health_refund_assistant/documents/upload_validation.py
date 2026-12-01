"""Objetivo: validar anexos de documentos antes de entrar no fluxo conversacional.

Entradas: nome do arquivo e bytes enviados pelo usuário.
Processamento: confere extensão, tamanho e assinatura estrutural real.
Saídas: tipo validado ou ValueError sem persistir o anexo inválido.
"""

from pathlib import Path

import pymupdf


MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
ALLOWED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg"}


def validar_anexo_documento(nome: str, conteudo: bytes) -> str:
    """Valida PDF/imagem e retorna o sufixo normalizado."""
    suffix = Path(nome).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("O documento deve ser PDF, PNG ou JPEG.")
    if not isinstance(conteudo, bytes) or not conteudo:
        raise ValueError("O documento enviado está vazio.")
    if len(conteudo) > MAX_DOCUMENT_BYTES:
        raise ValueError("O documento excede o limite de 25 MB.")

    try:
        if suffix == ".pdf":
            if not conteudo.startswith(b"%PDF-"):
                raise ValueError("O conteúdo não corresponde a um PDF.")
            with pymupdf.open(stream=conteudo, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("PDF protegido por senha não é suportado.")
                if document.page_count == 0:
                    raise ValueError("O PDF não contém páginas.")
                pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(0.1, 0.1))
                if pixmap.width <= 0 or pixmap.height <= 0:
                    raise ValueError("A primeira página do PDF é inválida.")
        else:
            is_png = conteudo.startswith(b"\x89PNG\r\n\x1a\n")
            is_jpeg = conteudo.startswith(b"\xff\xd8\xff")
            if (suffix == ".png" and not is_png) or (
                suffix in {".jpg", ".jpeg"} and not is_jpeg
            ):
                raise ValueError("O conteúdo não corresponde à extensão da imagem.")
            pixmap = pymupdf.Pixmap(conteudo)
            if (
                pixmap.width <= 0
                or pixmap.height <= 0
                or pixmap.colorspace is None
            ):
                raise ValueError("A imagem enviada é inválida.")
    except ValueError:
        raise
    except (
        RuntimeError,
        OSError,
        pymupdf.FileDataError,
        pymupdf.mupdf.FzErrorBase,
    ) as error:
        raise ValueError("O conteúdo não corresponde a um documento válido.") from error
    return suffix
