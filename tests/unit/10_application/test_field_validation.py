"""Objetivo: verificar a validação determinística do conteúdo dos campos.

Entradas: valores plausíveis e implausíveis de nome, registro e descrição.
Processamento: exercita os validadores e a agregação de reprovações.
Saídas: asserções de sucesso ou falha para o runner de testes.
"""
import unittest

from health_refund_assistant.plan.field_validation import (
    validar_conteudo_campos,
    validar_descricao_servico,
    validar_nome_profissional,
    validar_registro_profissional,
)


class NomeProfissionalTests(unittest.TestCase):
    def test_aceita_nomes_plausiveis(self):
        for nome in (
            "Dra. Fictícia Ana",
            "João da Silva",
            "MARIA DE SOUZA-LIMA",
            None,
            "",
        ):
            self.assertIsNone(validar_nome_profissional(nome), nome)

    def test_termos_de_descricao_generica_nao_afetam_nomes_reais(self):
        for nome in ("Dra. Ana Prestes", "João Outeiro", "Maria Diniz"):
            self.assertIsNone(validar_nome_profissional(nome), nome)

    def test_rejeita_placeholder(self):
        self.assertIn("preenchimento", validar_nome_profissional("TESTE"))
        self.assertIn("preenchimento", validar_nome_profissional("Dr. Teste"))
        self.assertIn("preenchimento", validar_nome_profissional("Fulano de Tal"))

    def test_rejeita_nome_com_numeros_ou_incompleto(self):
        self.assertIn("números", validar_nome_profissional("Ana 123"))
        self.assertIn("sobrenome", validar_nome_profissional("Ana"))
        self.assertIn("sobrenome", validar_nome_profissional("Dra. Ana"))


class RegistroProfissionalTests(unittest.TestCase):
    def test_aceita_registros_plausiveis(self):
        for registro in (
            "CRM 100001/SP",
            "CRM/SP 123456",
            "CRO-RJ 45678",
            "COREN 123456 MG",
            None,
            "",
        ):
            self.assertIsNone(validar_registro_profissional(registro), registro)

    def test_rejeita_placeholder_e_sem_conselho(self):
        self.assertIn("preenchimento", validar_registro_profissional("TESTE"))
        self.assertIn("conselho", validar_registro_profissional("123456/SP"))

    def test_rejeita_numero_invalido(self):
        self.assertIn("número", validar_registro_profissional("CRM/SP"))
        self.assertIn("número", validar_registro_profissional("CRM/SP 12"))
        self.assertIn("número", validar_registro_profissional("CRM/SP 123456789"))
        self.assertIn("zeros", validar_registro_profissional("CRM/SP 000000"))

    def test_rejeita_uf_invalida(self):
        self.assertIn("UF", validar_registro_profissional("CRM/ZZ 123456"))


class DescricaoServicoTests(unittest.TestCase):
    def test_aceita_descricoes_plausiveis(self):
        for descricao in (
            "Consulta médica",
            "Exames laboratoriais de rotina",
            "Psicoterapia",
            None,
            "",
        ):
            self.assertIsNone(validar_descricao_servico(descricao), descricao)

    def test_rejeita_placeholder_e_texto_ilegivel(self):
        self.assertIn("preenchimento", validar_descricao_servico("TESTE"))
        self.assertIn("preenchimento", validar_descricao_servico("teste teste"))
        self.assertIn("curta", validar_descricao_servico("ab1"))
        self.assertIn("legível", validar_descricao_servico("xkcd qwrtp"))

    def test_rejeita_descricoes_genericas(self):
        for descricao in (
            "Serviços prestados",
            "serviço prestado",
            "Prestação de serviços",
            "Diversos",
            "Outros",
            "Não informado",
        ):
            with self.subTest(descricao=descricao):
                self.assertIn("preenchimento", validar_descricao_servico(descricao))

    def test_rejeita_letra_repetida(self):
        self.assertIn("única letra", validar_descricao_servico("aaaa"))
        self.assertIn("única letra", validar_descricao_servico("AAAA AAA"))

    def test_descricoes_especificas_com_termos_genericos_continuam_validas(self):
        for descricao in (
            "Serviços de fisioterapia",
            "Outros exames laboratoriais",
            "Hemograma completo",
        ):
            with self.subTest(descricao=descricao):
                self.assertIsNone(validar_descricao_servico(descricao))


class ValidarConteudoCamposTests(unittest.TestCase):
    def test_lista_reprovacoes_com_campo_e_motivo(self):
        documento = {
            "nome_profissional": "TESTE",
            "registro_profissional": "TESTE",
            "descricao_servico": "TESTE",
        }
        invalidos = validar_conteudo_campos(documento)
        self.assertEqual(
            [item["campo"] for item in invalidos],
            ["nome_profissional", "registro_profissional", "descricao_servico"],
        )
        for item in invalidos:
            self.assertEqual(item["valor"], "TESTE")
            self.assertTrue(item["motivo"])
            self.assertTrue(item["descricao_campo"])

    def test_documento_plausivel_nao_gera_reprovacao(self):
        documento = {
            "nome_profissional": "Dra. Fictícia Ana",
            "registro_profissional": "CRM 100001/SP",
            "descricao_servico": "Consulta médica",
        }
        self.assertEqual(validar_conteudo_campos(documento), [])


if __name__ == "__main__":
    unittest.main()
