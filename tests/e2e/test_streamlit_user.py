"""Objetivo: validar a aplicação Streamlit em um navegador Chromium real.

Entradas: servidor temporário, perfil privado e arquivos sintéticos.
Processamento: simula usuário criando sessão, anexando imagem e conversando.
Saídas: asserções de interface sem chamadas externas ou dados pessoais.
"""

import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]


def _porta_livre() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class StreamlitBrowserJourneyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("RUN_BROWSER_E2E") != "1":
            raise unittest.SkipTest("Defina RUN_BROWSER_E2E=1 para abrir Chromium.")
        cls.temporary = TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        wrapper = cls.root / "browser_app.py"
        wrapper.write_text(
            """
from health_refund_assistant.web import web_app

def handle_turn(**kwargs):
    if kwargs.get("image_bytes"):
        return {
            "answer": "Documento sintético analisado pelo navegador.",
            "evidence": None,
            "state": {"task": "analisar_documento", "status": "concluido", "missing": []},
        }
    return {
        "answer": "Envie a nota fiscal para continuar.",
        "evidence": None,
        "state": {
            "task": "analisar_documento",
            "status": "aguardando_documento",
            "missing": ["documento"],
        },
    }

web_app.handle_agent_turn = handle_turn
web_app.main()
""".lstrip(),
            encoding="utf-8",
        )
        cls.port = _porta_livre()
        env = dict(os.environ)
        env.update({
            "PYTHONPATH": str(ROOT / "src"),
            "HEALTH_REFUND_PRIVATE_ROOT": str(cls.root / "privado"),
            "HEALTH_REFUND_ENABLE_DEFAULT_TEST_USER": "true",
            "HEALTH_REFUND_ALLOW_USER_REGISTRATION": "true",
            "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false",
        })
        cls.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(wrapper),
                "--server.headless",
                "true",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                str(cls.port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 30
        url = f"http://127.0.0.1:{cls.port}"
        import requests

        while time.monotonic() < deadline:
            try:
                if requests.get(url, timeout=1).status_code == 200:
                    break
            except requests.RequestException:
                time.sleep(0.2)
        else:
            cls.process.terminate()
            cls.temporary.cleanup()
            raise RuntimeError("O servidor Streamlit não iniciou.")

        cls.url = url

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "process", None):
            cls.process.terminate()
            try:
                cls.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.process.kill()
                cls.process.wait(timeout=10)
            if cls.process.stdout:
                cls.process.stdout.close()
        if getattr(cls, "temporary", None):
            cls.temporary.cleanup()

    def test_jornada_real_de_usuario_no_chromium(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(self.url)
            page.get_by_text("Identidade local").wait_for()

            self.assertEqual(
                page.get_by_placeholder(
                    "Fale com o assistente sobre seu reembolso"
                ).count(),
                0,
            )
            page.get_by_role("tab", name="Criar usuário").click()
            page.locator('input[aria-label="Usuário"]:visible').fill("../outro")
            page.locator('input[aria-label="PIN"]:visible').fill("12")
            page.get_by_role("button", name="Criar usuário local").click()
            page.get_by_text(
                "O usuário deve ter 3 a 32 caracteres alfanuméricos"
            ).wait_for()
            page.get_by_role("tab", name="Entrar").click()
            page.locator('input[aria-label="Usuário"]:visible').fill(
                "fernando-pimenta-quinino"
            )
            page.locator('input[aria-label="PIN"]:visible').fill("000000")
            page.get_by_role("button", name="Entrar").click()
            page.get_by_text("Não foi possível validar o usuário.").wait_for()
            page.locator('input[aria-label="PIN"]:visible').fill("123456")
            page.get_by_role("button", name="Entrar").click()
            page.get_by_text("Olá! Posso consultar", exact=False).wait_for()

            chat = page.get_by_placeholder(
                "Fale com o assistente sobre seu reembolso"
            )
            chat.fill("Quero analisar uma nota.")
            chat.press("Enter")
            page.get_by_text("Envie a nota fiscal ou o recibo").wait_for()
            image = self.root / "nota.png"
            Image.new("RGB", (2, 2), "white").save(image, format="PNG")
            fake = self.root / "disfarcado.png"
            fake.write_bytes(b"texto-disfarcado")
            page.locator('[data-testid="stFileUploaderDropzoneInput"]').set_input_files(
                str(fake)
            )
            page.get_by_text(
                "O conteúdo não corresponde à extensão da imagem."
            ).wait_for()
            page.locator('[data-testid="stFileUploaderDropzoneInput"]').set_input_files(
                str(image)
            )
            page.get_by_text(
                "Documento recebido: nota.png. Continue no chat."
            ).wait_for()
            chat = page.get_by_placeholder(
                "Fale com o assistente sobre seu reembolso"
            )
            chat.fill("Analise o documento.")
            chat.press("Enter")
            page.get_by_text(
                "Documento sintético analisado pelo navegador."
            ).wait_for()

            page.get_by_role("button", name="Sair").click()
            page.get_by_text("Identidade local").wait_for()
            self.assertEqual(
                page.get_by_placeholder(
                    "Fale com o assistente sobre seu reembolso"
                ).count(),
                0,
            )
            browser.close()


if __name__ == "__main__":
    unittest.main()
