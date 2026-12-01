"""Objetivo: verificar a importação de exportações do plano.

Entradas: conteúdo JSON e diretórios temporários de teste.
Processamento: exercita importação, listagem e validação de períodos.
Saídas: asserções de sucesso ou falha para o runner de testes.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from health_refund_assistant.plan.assessment import ExportPeriodError
from health_refund_assistant.plan import plan_exports


class PlanExportsTests(unittest.TestCase):
    def test_exportacoes_ficam_isoladas_por_usuario(self):
        export = {
            "periodo": {"de": "01/03/2026", "ate": "31/03/2026"},
            "reembolsos": [],
        }
        content = json.dumps(export).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", root):
                alice = plan_exports.import_plan_export(
                    "alice.json", content, "alice"
                )
                bob = plan_exports.import_plan_export(
                    "bob.json", b'{"periodo":{"de":"01/04/2026","ate":"30/04/2026"},"reembolsos":[]}',
                    "bob",
                )
                self.assertEqual(plan_exports.available_plan_exports("alice"), [alice])
                self.assertEqual(plan_exports.available_plan_exports("bob"), [bob])
                with self.assertRaisesRegex(ValueError, "não pertence"):
                    plan_exports.load_selected_exports([alice], "bob")

    def test_import_rejects_export_without_period_before_saving(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", target):
                with self.assertRaisesRegex(
                    ExportPeriodError, "Análise não executada"
                ):
                    plan_exports.import_plan_export(
                        "export.json",
                        json.dumps({"reembolsos": []}).encode("utf-8"),
                    )

            self.assertEqual(list(target.iterdir()), [])

    def test_import_saves_valid_period_export_with_safe_filename(self):
        export = {
            "periodo": {"de": "01/03/2026", "ate": "31/03/2026"},
            "reembolsos": [],
        }
        content = json.dumps(export).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", Path(directory)):
                saved = plan_exports.import_plan_export("../plano.json", content)

            self.assertEqual(saved.parent, Path(directory))
            self.assertTrue(saved.name.endswith("_plano.json"))
            saved_data = json.loads(saved.read_text(encoding="utf-8"))
            self.assertEqual(saved_data["reembolsos"], [])
            self.assertIn("importado_em", saved_data)

    def test_import_reuses_existing_file_for_identical_content(self):
        export = {
            "periodo": {"de": "01/03/2026", "ate": "31/03/2026"},
            "reembolsos": [],
        }
        content = json.dumps(export).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", Path(directory)):
                first = plan_exports.import_plan_export("plano.json", content)
                second = plan_exports.import_plan_export("plano-2.json", content)

            self.assertEqual(first, second)
            self.assertEqual(list(Path(directory).glob("*.json")), [first])

    def test_import_reuses_existing_file_when_reuploaded_with_import_metadata(self):
        export = {
            "periodo": {"de": "01/03/2026", "ate": "31/03/2026"},
            "reembolsos": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", Path(directory)):
                first = plan_exports.import_plan_export(
                    "plano.json",
                    json.dumps(export).encode("utf-8"),
                )
                stored = json.loads(first.read_text(encoding="utf-8"))
                second = plan_exports.import_plan_export(
                    "reexportado.json",
                    json.dumps(stored).encode("utf-8"),
                )

            self.assertEqual(first, second)
            self.assertEqual(list(Path(directory).glob("*.json")), [first])

    def test_import_rejects_non_object_reimbursement_records(self):
        export = {
            "periodo": {"de": "01/03/2026", "ate": "31/03/2026"},
            "reembolsos": [None],
        }
        content = json.dumps(export).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            with patch.object(plan_exports, "PLAN_EXPORTS_DIR", target):
                with self.assertRaisesRegex(ExportPeriodError, "plan_export.schema"):
                    plan_exports.import_plan_export("plano.json", content)

            self.assertEqual(list(target.iterdir()), [])

    def test_assessment_round_trip_preserves_document_and_reconciliation(self):
        evidence = {
            "documento": {"numero_documento": "1049"},
            "conciliacao": {"situacao_pedido": "localizado"},
            "revisao_ia": {"situacao_documental": "revisao_necessaria"},
        }
        content = plan_exports.export_assessment_json(evidence)
        imported = plan_exports.import_assessment_json(content)
        self.assertEqual(imported, evidence)

    def test_assessment_round_trip_rejects_missing_sections(self):
        with self.assertRaisesRegex(ValueError, "dados documentais"):
            plan_exports.export_assessment_json({"conciliacao": {}})
        with self.assertRaisesRegex(ValueError, "documento"):
            plan_exports.import_assessment_json(b'{"conciliacao": {}}')


if __name__ == "__main__":
    unittest.main()
