"""Objetivo: verificar a revisão visual v2 sem acessar documentos reais.

Entradas: anotações e imagem sintéticas, além de resposta local simulada.
Processamento: associa regiões, cria recortes e avalia o gate semântico.
Saídas: asserções sobre contrato, assinatura e aprovação do relatório.
"""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

from treinamento_visual.train.review_labels_v2 import (
    assinatura_coleta,
    extrair_regioes,
    revisar_tasks,
)
from treinamento_visual.train.build_dataset import build


def _task(label: str = "valor_total") -> dict:
    region = {
        "original_width": 100,
        "original_height": 100,
        "id": "r1",
        "from_name": "campo",
        "type": "rectanglelabels",
        "value": {
            "x": 10,
            "y": 10,
            "width": 20,
            "height": 10,
            "rectanglelabels": [label],
        },
    }
    transcription = {
        "original_width": 100,
        "original_height": 100,
        "id": "r1",
        "from_name": "transcricao",
        "type": "textarea",
        "value": {
            "x": 10,
            "y": 10,
            "width": 20,
            "height": 10,
            "text": ["150,00"],
        },
    }
    return {
        "id": 1,
        "data": {"documento": "doc_" + "a" * 64, "pagina": 1},
        "annotations": [{"result": [region, transcription]}],
    }


def _image() -> bytes:
    image = Image.new("RGB", (100, 100), "white")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class ReviewLabelsV2Tests(unittest.TestCase):
    def test_associa_rotulo_e_transcricao_pelo_id(self):
        regions = extrair_regioes(_task()["annotations"][0])
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0]["rotulo"], "valor_total")
        self.assertEqual(regions[0]["transcricao"], "150,00")

    def test_aprova_quando_modelo_confirma_rotulo_e_transcricao(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps({"regions": [{
                        "id": "r1",
                        "rotulo_correto": True,
                        "rotulo_sugerido": "valor_total",
                        "transcricao_bate": True,
                        "confianca": 0.9,
                        "motivo": "Título da coluna confirma o total.",
                    }]})
                }
            }]
        }
        post = Mock(return_value=response)
        report = revisar_tasks(
            [_task()], lambda _task: _image(), post=post
        )
        self.assertTrue(report["aprovado"])
        self.assertEqual(report["divergencias"], [])
        payload = post.call_args.kwargs["json"]
        images = [
            item for item in payload["messages"][0]["content"]
            if item["type"] == "image_url"
        ]
        self.assertEqual(len(images), 2)

    def test_bloqueia_rotulo_divergente_e_muda_assinatura(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps([{
                        "id": "r1",
                        "rotulo_correto": False,
                        "rotulo_sugerido": "nome_profissional",
                        "transcricao_bate": True,
                        "confianca": 0.91,
                        "motivo": "O texto é um nome próximo da assinatura.",
                    }])
                }
            }]
        }
        task = _task()
        before = assinatura_coleta([task])
        report = revisar_tasks(
            [task], lambda _task: _image(), post=Mock(return_value=response)
        )
        self.assertFalse(report["aprovado"])
        self.assertEqual(len(report["divergencias"]), 1)
        task["annotations"][0]["result"][0]["value"]["rectanglelabels"] = [
            "nome_profissional"
        ]
        self.assertNotEqual(before, assinatura_coleta([task]))

    def test_rejeita_confianca_nao_finita(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps({"regions": [{
                        "id": "r1",
                        "rotulo_correto": True,
                        "rotulo_sugerido": "valor_total",
                        "transcricao_bate": True,
                        "confianca": float("nan"),
                        "motivo": "inválido",
                    }]})
                }
            }]
        }
        with self.assertRaisesRegex(ValueError, "confiança"):
            revisar_tasks(
                [_task()], lambda _task: _image(), post=Mock(return_value=response)
            )

    def test_nao_veta_tipo_correto_por_alerta_de_transcricao(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps({"regions": [{
                        "id": "r1",
                        "rotulo_correto": True,
                        "rotulo_sugerido": "valor_total",
                        "transcricao_bate": False,
                        "confianca": 0.9,
                        "motivo": "O texto coincide, mas usa pontuação adicional.",
                    }]})
                }
            }]
        }
        report = revisar_tasks(
            [_task()], lambda _task: _image(), post=Mock(return_value=response)
        )
        self.assertTrue(report["aprovado"])

    def test_build_v2_nao_cria_pasta_sem_revisao_aprovada(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = root / "label_studio.sqlite3"
            dataset = root / "dataset_v2"
            review = root / "revisao.json"
            prompt = root / "prompt.txt"
            prompt.write_text("prompt", encoding="utf-8")
            task = _task()
            with closing(sqlite3.connect(database)) as connection:
                connection.executescript(
                    "CREATE TABLE task (id INTEGER, data TEXT, project_id INTEGER);"
                    "CREATE TABLE task_completion (id INTEGER, task_id INTEGER, result TEXT);"
                )
                connection.execute(
                    "INSERT INTO task VALUES (?, ?, 1)",
                    (1, json.dumps(task["data"])),
                )
                connection.execute(
                    "INSERT INTO task_completion VALUES (1, 1, ?)",
                    (json.dumps(task["annotations"][0]["result"]),),
                )
            review.write_text(json.dumps({
                "versao": "visual-v2",
                "aprovado": False,
                "assinatura": "",
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "não foi aprovada"):
                build(dataset, database, prompt, review)
            self.assertFalse(dataset.exists())


if __name__ == "__main__":
    unittest.main()
