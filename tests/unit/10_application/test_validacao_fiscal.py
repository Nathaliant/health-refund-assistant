"""Objetivo: verificar a validação determinística de CNPJ/CPF do prestador.

Entradas: identificações fiscais válidas, inválidas, ausentes e malformadas.
Processamento: exercita normalização, formato e dígitos verificadores.
Saídas: asserções de sucesso ou falha para o runner de testes.
"""
import unittest

from health_refund_assistant.core.validacao_fiscal import (
    validar_identificacao_prestador,
)


class ValidacaoFiscalTests(unittest.TestCase):
    def test_cnpj_numerico_valido_com_mascara(self):
        resultado = validar_identificacao_prestador("11.222.333/0001-81")
        self.assertEqual(resultado["tipo"], "cnpj")
        self.assertEqual(resultado["situacao"], "valido")

    def test_cnpj_com_digito_verificador_invalido(self):
        resultado = validar_identificacao_prestador("11.222.333/0001-80")
        self.assertEqual(resultado["tipo"], "cnpj")
        self.assertEqual(resultado["situacao"], "digito_verificador_invalido")

    def test_cnpj_alfanumerico_valido(self):
        resultado = validar_identificacao_prestador("12.ABC.345/01DE-35")
        self.assertEqual(resultado["tipo"], "cnpj")
        self.assertEqual(resultado["situacao"], "valido")

    def test_cnpj_sequencia_repetida_e_invalido(self):
        resultado = validar_identificacao_prestador("00.000.000/0000-00")
        self.assertEqual(resultado["situacao"], "digito_verificador_invalido")

    def test_cpf_valido_e_invalido(self):
        valido = validar_identificacao_prestador("529.982.247-25")
        self.assertEqual(valido["tipo"], "cpf")
        self.assertEqual(valido["situacao"], "valido")

        digito_errado = validar_identificacao_prestador("529.982.247-26")
        self.assertEqual(digito_errado["situacao"], "digito_verificador_invalido")

        repetido = validar_identificacao_prestador("111.111.111-11")
        self.assertEqual(repetido["situacao"], "digito_verificador_invalido")

    def test_valor_ausente(self):
        for valor in (None, "", "   "):
            resultado = validar_identificacao_prestador(valor)
            self.assertEqual(resultado["situacao"], "ausente")
            self.assertIsNone(resultado["tipo"])

    def test_formato_invalido(self):
        for valor in ("123", "11.222.333/0001-8X", "ABCDEFGHIJKLMN"):
            resultado = validar_identificacao_prestador(valor)
            self.assertEqual(resultado["situacao"], "formato_invalido")


if __name__ == "__main__":
    unittest.main()
