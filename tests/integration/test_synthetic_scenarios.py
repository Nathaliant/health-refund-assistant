"""Objetivo: verificar a integração da avaliação com cenários existentes.

Entradas: casos, gabaritos e exportação fictícios.
Processamento: executa a avaliação determinística e compara os resultados.
Saídas: asserções de sucesso ou falha para o runner de testes.
"""
import json
import unittest
from datetime import date
from pathlib import Path

from health_refund_assistant.plan.assessment import avaliar_documento
from toolbox.test_paths import SYNTHETIC_DATA_DIR
from health_refund_assistant.plan.reconciliation import DEFAULT_MAPPING, load_json


def read_json(path: Path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


class SyntheticReimbursementScenariosTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = read_json(SYNTHETIC_DATA_DIR / "casos_teste.json")["casos"]
        cls.gold = read_json(SYNTHETIC_DATA_DIR / "gabarito.json")["casos"]
        cls.export = read_json(SYNTHETIC_DATA_DIR / "exportacao_ficticia.json")
        cls.mapping = load_json(DEFAULT_MAPPING)

    def test_all_fifteen_scenarios_match_deterministic_assessment(self):
        self.assertEqual(len(self.cases), 15)
        self.assertEqual(len(self.gold), 15)
        self.assertEqual(
            {case["id"] for case in self.cases},
            set(self.gold),
        )

        for case in self.cases:
            with self.subTest(case_id=case["id"]):
                expected = self.gold[case["id"]]["avaliacao"]
                result = avaliar_documento(
                    self.gold[case["id"]]["campos"],
                    [self.export],
                    self.mapping,
                    date.fromisoformat(case["data_referencia"]),
                )

                for field, value in expected.items():
                    if field == "status_financeiro":
                        statuses = {
                            candidate["financial_status"]
                            for candidate in result["candidatos"]
                        }
                        self.assertEqual(
                            statuses,
                            set() if value is None else {value},
                        )
                    else:
                        self.assertEqual(result[field], value, field)

                expected_candidates = {
                    "C01": ("SIN-SINT-C01", "em_analise", None, None),
                    "C02": ("SIN-SINT-C02", "reembolsado_integral", 300.0, "16/03/2026"),
                    "C03": ("SIN-SINT-C03", "reembolsado_parcial", 100.0, "20/03/2026"),
                    "C04": ("SIN-SINT-C04", "nao_liberado", None, None),
                    "C06": ("SIN-SINT-C06", "em_analise", None, None),
                    "C14": ("SIN-SINT-C14", "em_analise", None, None),
                    "C15": (
                        "SIN-SINT-C15",
                        "liberado_integral_aguardando_pagamento",
                        None,
                        None,
                    ),
                }
                if case["id"] in expected_candidates:
                    self.assertEqual(len(result["candidatos"]), 1)
                    candidate = result["candidatos"][0]
                    expected_candidate = expected_candidates[case["id"]]
                    self.assertEqual(
                        (
                            candidate["claim_number"],
                            candidate["financial_status"],
                            candidate["paid_amount"],
                            candidate["payment_date"],
                        ),
                        expected_candidate,
                    )
                    self.assertEqual(candidate["match_confidence"], "alta")
                else:
                    self.assertEqual(result["candidatos"], [])

    def test_deadline_cases_distinguish_existing_and_missing_requests(self):
        overdue_with_request = self.gold["C06"]["avaliacao"]
        self.assertIsNone(overdue_with_request["dias_desde_atendimento_ou_emissao"])
        self.assertEqual(overdue_with_request["situacao_prazo"], "nao_aplicavel_pedido_localizado")
        self.assertEqual(overdue_with_request["situacao_pedido"], "localizado")

        overdue_without_request = self.gold["C07"]["avaliacao"]
        self.assertEqual(
            overdue_without_request["dias_desde_atendimento_ou_emissao"],
            32,
        )
        self.assertEqual(
            overdue_without_request["situacao_pedido"],
            "nao_localizado_nas_exportacoes",
        )
        self.assertTrue(
            overdue_without_request["periodo_dos_datasets_cobre_data_base"]
        )

        missing_dates = self.gold["C13"]["avaliacao"]
        self.assertEqual(missing_dates["situacao_pedido"], "data_documento_indeterminada")
        self.assertIsNone(missing_dates["dias_desde_atendimento_ou_emissao"])
        case_13 = next(case for case in self.cases if case["id"] == "C13")
        self.assertFalse(case_13["falha_critica"])
        at_day_31 = avaliar_documento(
            self.gold["C11"]["campos"],
            [self.export],
            self.mapping,
            date(2026, 4, 20),
        )
        self.assertEqual(
            at_day_31["dias_desde_atendimento_ou_emissao"],
            31,
        )
        self.assertEqual(
            at_day_31["situacao_prazo"],
            "fora_do_prazo_simulado",
        )

    def test_paid_status_requires_confirmed_payment_evidence(self):
        paid = self.gold["C02"]["avaliacao"]
        approved_without_payment = self.gold["C15"]["avaliacao"]
        self.assertEqual(paid["status_financeiro"], "reembolsado_integral")
        self.assertEqual(
            approved_without_payment["status_financeiro"],
            "liberado_integral_aguardando_pagamento",
        )
        paid_result = avaliar_documento(
            self.gold["C02"]["campos"],
            [self.export],
            self.mapping,
            date(2026, 3, 20),
        )["candidatos"][0]
        self.assertEqual(paid_result["paid_amount"], 300.0)
        self.assertEqual(paid_result["payment_date"], "16/03/2026")
        self.assertEqual(paid_result["requested_minus_paid"], 0.0)

    def test_fixture_fiscal_identifiers_are_valid(self):
        for case_id, gold in self.gold.items():
            with self.subTest(case_id=case_id):
                result = avaliar_documento(
                    gold["campos"],
                    [self.export],
                    self.mapping,
                    date.fromisoformat(
                        next(
                            case["data_referencia"]
                            for case in self.cases
                            if case["id"] == case_id
                        )
                    ),
                )
                self.assertEqual(
                    result["identificacao_prestador"]["situacao"],
                    "valido",
                )


if __name__ == "__main__":
    unittest.main()
