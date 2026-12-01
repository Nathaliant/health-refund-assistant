"""Objetivo: verificar o rastreamento de testes da toolbox.

Entradas: diretórios temporários e resultados simulados de unittest.
Processamento: confere comandos, relatórios e códigos de falha.
Saídas: asserções de sucesso ou falha para o runner de testes.
"""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from toolbox.__main__ import main as toolbox_main
from toolbox.test_tracker import main


class ToolboxTrackerTests(unittest.TestCase):
    def test_fixtures_usam_layouts_danfse_e_receita_saude(self):
        import pymupdf
        from toolbox.gerar_fixtures_sinteticas import _criar_pdf

        fields = {
            "numero_documento": "NFS-001",
            "prestador": "Clínica Sintética",
            "cnpj_cpf_prestador": "111.222.333-44",
            "valor_total": 100.0,
            "data_emissao": "01/11/2026",
            "data_atendimento": "01/11/2026",
            "nome_profissional": "Dra. Fictícia",
            "descricao_servico": "Consulta médica",
            "registro_profissional": "CRM 123456/SP",
        }
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for case_id in ("C01", "C02"):
                target = Path(directory) / f"{case_id}.pdf"
                _criar_pdf({"id": case_id}, fields, target)
                with pymupdf.open(target) as document:
                    paths.append(document[0].get_text())
            self.assertIn("DANFSe v2.0", paths[0])
            self.assertIn("RECEITA SAÚDE", paths[1])

    def test_identificadores_sinteticos_possuem_digitos_validos(self):
        from toolbox.gerar_fixtures_sinteticas import (
            _cnpj_sintetico,
            _cpf_sintetico,
        )
        from health_refund_assistant.core.validacao_fiscal import (
            validar_identificacao_prestador,
        )

        for value in (_cnpj_sintetico(7), _cpf_sintetico(7)):
            self.assertEqual(
                validar_identificacao_prestador(value)["situacao"],
                "valido",
            )

    def test_dependencias_mlx_sao_exclusivas_do_macos(self):
        pyproject = (Path(__file__).resolve().parents[3] / "pyproject.toml").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            '"mlx-vlm[train]==0.8.1; sys_platform == \'darwin\'"',
            pyproject,
        )

    def test_criar_ambiente_instala_pip_quando_ausente(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ambiente = root / ".venv-teste"
            python = ambiente / "bin" / "python"
            python.parent.mkdir(parents=True)
            python.touch()
            pip_ausente = subprocess.CompletedProcess(
                [str(python), "-m", "pip", "--version"],
                1,
                stdout="",
                stderr="No module named pip",
            )
            sucesso = subprocess.CompletedProcess([], 0, stdout="", stderr="")
            with (
                patch("toolbox.operacoes.ROOT", root),
                patch(
                    "toolbox.operacoes.executar",
                    side_effect=[pip_ausente, sucesso, sucesso],
                ) as executar,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                from toolbox.operacoes import criar_ambiente
                self.assertEqual(
                    criar_ambiente(".venv-teste", "requirements/teste.txt"),
                    0,
                )
            self.assertEqual(
                [call.args[0] for call in executar.call_args_list],
                [
                    [str(python), "-m", "pip", "--version"],
                    [str(python), "-m", "ensurepip", "--upgrade"],
                    [
                        str(python),
                        "-m",
                        "pip",
                        "install",
                        "-r",
                        str(root / "requirements/teste.txt"),
                    ],
                ],
            )

    def test_setup_training_escolhe_dependencias_da_plataforma(self):
        with patch("toolbox.operacoes.criar_ambiente", return_value=0) as criar:
            from toolbox.operacoes import setup_training

            with patch("toolbox.operacoes.sys.platform", "darwin"):
                self.assertEqual(setup_training(), 0)
            criar.assert_called_once_with(
                ".venv-treinamento",
                "requirements/treinamento.txt",
                app_editavel=True,
            )

            criar.reset_mock()
            with patch("toolbox.operacoes.sys.platform", "linux"):
                self.assertEqual(setup_training(), 0)
            criar.assert_called_once_with(
                ".venv-treinamento",
                "requirements/treinamento-ci.txt",
                app_editavel=True,
            )

    def test_build_extension_creates_chrome_zip_and_sha256(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src" / "extension"
            source.mkdir(parents=True)
            (source / "manifest.json").write_text(
                json.dumps({
                    "manifest_version": 3,
                    "name": "Teste",
                    "version": "1.2.3",
                    "background": {"service_worker": "20_background/background.js"},
                    "action": {"default_popup": "10_popup/popup.html"},
                    "content_scripts": [{"js": ["30_content/bridge.js"]}],
                }),
                encoding="utf-8",
            )
            for origem in (
                "10_popup/popup.html",
                "10_popup/popup.js",
                "20_background/background.js",
                "30_content/bridge.js",
                "40_collector/collector.js",
                "60_schemas/export.schema.json",
            ):
                destination = source / origem
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text("teste", encoding="utf-8")
            with patch("toolbox.operacoes.ROOT", root):
                from toolbox.operacoes import build_extension
                self.assertEqual(build_extension(), 0)
            package = root / "build" / "care-plus-reembolsos-1.2.3.zip"
            checksum = root / "build" / "care-plus-reembolsos-1.2.3.sha256"
            self.assertTrue(package.is_file())
            self.assertTrue(checksum.is_file())
            with zipfile.ZipFile(package) as archive:
                names = set(archive.namelist())
            self.assertIn("manifest.json", names)
            self.assertIn("20_background/background.js", names)
            self.assertIn("30_content/bridge.js", names)
            self.assertIn("40_collector/collector.js", names)

    def test_toolbox_restart_assistant_calls_restart_operation(self):
        with (
            patch("sys.argv", ["toolbox", "restart_assistant"]),
            patch("toolbox.operacoes.restart_assistant", return_value=0) as executar,
        ):
            self.assertEqual(toolbox_main(), 0)
            executar.assert_called_once_with()

    def test_run_with_token_prefers_environment_and_normalizes_aliases(self):
        from toolbox.token_guard import obter_token

        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("OPENAI_API_KEY=token-do-arquivo\n", encoding="utf-8")
            solicitar = unittest.mock.Mock()

            self.assertEqual(
                obter_token(
                    {"OPENAPI_TOKEN": "token-do-ambiente"},
                    env_file,
                    solicitar,
                ),
                "token-do-ambiente",
            )
            solicitar.assert_not_called()

    def test_run_with_token_reads_env_file_before_prompting(self):
        from toolbox.token_guard import obter_token

        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                'export OPENAI_API_KEY="token-do-arquivo"\n',
                encoding="utf-8",
            )
            solicitar = unittest.mock.Mock()

            self.assertEqual(obter_token({}, env_file, solicitar), "token-do-arquivo")
            solicitar.assert_not_called()

    def test_run_with_token_prompts_without_echo_and_rejects_empty_input(self):
        from toolbox.token_guard import obter_token

        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            solicitar = unittest.mock.Mock(return_value="token-informado")
            self.assertEqual(obter_token({}, env_file, solicitar), "token-informado")
            solicitar.assert_called_once()

            with self.assertRaisesRegex(RuntimeError, "vazio ou é um valor de exemplo"):
                obter_token({}, env_file, lambda _: "")

    def test_run_with_token_propagates_canonical_and_compatible_names(self):
        with (
            patch("toolbox.token_guard.obter_token", return_value="token-seguro"),
            patch(
                "toolbox.token_guard.subprocess.run",
                return_value=subprocess.CompletedProcess([], 7),
            ) as executar,
        ):
            from toolbox.token_guard import main

            self.assertEqual(main(["comando", "--opcao"]), 7)
        ambiente = executar.call_args.kwargs["env"]
        self.assertEqual(ambiente["OPENAPI_TOKEN"], "token-seguro")
        self.assertEqual(ambiente["OPENAI_API_KEY"], "token-seguro")
        self.assertEqual(
            ambiente["STREAMLIT_BROWSER_GATHER_USAGE_STATS"],
            "false",
        )

    def test_toolbox_build_extension_calls_operation_without_arguments(self):
        with (
            patch("sys.argv", ["toolbox", "build_extension"]),
            patch("toolbox.operacoes.build_extension", return_value=0) as executar,
        ):
            self.assertEqual(toolbox_main(), 0)
            executar.assert_called_once_with()

    def test_toolbox_propagates_tracker_exit_code(self):
        with (
            patch("sys.argv", ["toolbox", "rastrear", "--mode", "run"]),
            patch("toolbox.test_tracker.main", return_value=3),
        ):
            self.assertEqual(toolbox_main(), 3)

    def test_run_uses_unittest_and_propagates_failure(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            falha = subprocess.CompletedProcess([], 3, stdout="saída\n", stderr="falha\n")
            with (
                patch("toolbox.test_tracker.EVALUATION_REPORTS_DIR", pasta),
                patch("toolbox.test_tracker.subprocess.run", return_value=falha) as executar,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(main(["--mode", "run", "--verbose"]), 3)
                self.assertEqual(main(["--mode", "report"]), 0)
            comando = executar.call_args.args[0]
            self.assertEqual(comando, [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
            relatorio = json.loads(next(pasta.glob("test_execution_*.json")).read_text())
            self.assertEqual(relatorio["codigo_saida"], 3)
            self.assertEqual(next(pasta.glob("*.log")).read_text(), "saída\nfalha\n")

    def test_timeout_returns_failure_and_writes_report(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            with (
                patch("toolbox.test_tracker.EVALUATION_REPORTS_DIR", pasta),
                patch("toolbox.test_tracker.subprocess.run", side_effect=subprocess.TimeoutExpired("unittest", 300)),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(main(["--mode", "run"]), 1)
            relatorio = json.loads(next(pasta.glob("test_execution_*.json")).read_text())
            self.assertEqual(relatorio["codigo_saida"], 1)


if __name__ == "__main__":
    unittest.main()
