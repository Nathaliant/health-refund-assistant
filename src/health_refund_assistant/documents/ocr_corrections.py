"""Objetivo: corrigir ambiguidades de layout usando OCR local determinístico.

Entradas: imagem base64 e campos já validados pelo extrator visual.
Processamento: executa OCR somente para chave/NFS-e ou CPF profissional ausente.
Saídas: campos corrigidos sem alterar as demais inferências.
"""

import base64
import binascii
import io
import re
import unicodedata
from typing import Any

from PIL import Image, UnidentifiedImageError
import pytesseract


def _normalizar_ocr(texto: str) -> str:
    sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texto.upper())
        if unicodedata.category(caractere) != "Mn"
    )
    return re.sub(r"[ \t]+", " ", sem_acentos)


def _primeiro_identificador(
    trecho: str, quantidade_digitos: int
) -> str | None:
    for candidato in re.findall(r"[\d./-]+", trecho):
        if len(re.sub(r"\D", "", candidato)) == quantidade_digitos:
            return candidato
    return None


def corrigir_campos_por_ocr(
    imagem_base64: str,
    campos: dict[str, Any],
) -> dict[str, Any]:
    """Corrige apenas ambiguidades estruturais conhecidas de DANFSe/Receita Saúde."""
    numero = str(campos.get("numero_documento") or "")
    numero_parece_chave = len(re.sub(r"\D", "", numero)) >= 15
    identificador_ausente = not campos.get("cnpj_cpf_prestador")
    prestador_ausente = not campos.get("prestador")
    if (
        not numero_parece_chave
        and not identificador_ausente
        and not prestador_ausente
    ):
        return campos

    try:
        conteudo = base64.b64decode(imagem_base64, validate=True)
        with Image.open(io.BytesIO(conteudo)) as imagem:
            texto = _normalizar_ocr(
                pytesseract.image_to_string(
                    imagem.convert("RGB"), lang="por", config="--psm 6"
                )
            )
    except (
        binascii.Error,
        OSError,
        UnidentifiedImageError,
        pytesseract.TesseractError,
        ValueError,
    ):
        return campos

    corrigidos = dict(campos)
    if numero_parece_chave:
        linhas = texto.splitlines()
        for indice, linha in enumerate(linhas):
            if "NUMERO DA NFS" not in linha:
                continue
            candidatos = " ".join(linhas[indice + 1:indice + 3]).split()
            if candidatos:
                corrigidos["numero_documento"] = candidatos[0]
                break

    if identificador_ausente:
        linhas = texto.splitlines()
        for indice, linha in enumerate(linhas):
            if re.search(r"CPF\s*DO\s*PROFISSIONAL", linha):
                trecho = " ".join(linhas[indice + 1:indice + 3])
                corrigidos["cnpj_cpf_prestador"] = (
                    _primeiro_identificador(trecho, 11)
                    or corrigidos.get("cnpj_cpf_prestador")
                )
                break
        if not corrigidos.get("cnpj_cpf_prestador"):
            for trecho in re.findall(r"\bCPF\s+([\d./-]+)", texto):
                if len(re.sub(r"\D", "", trecho)) == 11:
                    corrigidos["cnpj_cpf_prestador"] = trecho
                    break
        documento_profissional = re.search(
            r"DOCUMENTO PROFISSIONAL\s*\n?"
            r"(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})",
            texto,
        )
        if (
            not corrigidos.get("cnpj_cpf_prestador")
            and documento_profissional
        ):
            corrigidos["cnpj_cpf_prestador"] = documento_profissional.group(1)
    if not corrigidos.get("prestador") and "NOME DO PROFISSIONAL" in texto:
        linhas = texto.splitlines()
        for indice, linha in enumerate(linhas):
            if not re.search(r"NOME DO PROFISSIONAL", linha):
                continue
            trecho = linhas[indice + 1] if indice + 1 < len(linhas) else ""
            trecho = re.split(
                r"\s+(?:CPF|CRM|CRP|CRO|CREFITO|CRFA|CRN)\b",
                trecho,
                maxsplit=1,
            )[0].strip()
            if trecho and len(trecho) <= 100:
                corrigidos["prestador"] = trecho
            break
    return corrigidos
