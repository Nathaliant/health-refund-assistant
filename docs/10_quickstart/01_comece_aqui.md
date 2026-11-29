# Início rápido

Consulte o [README](../../README.md) para detalhes do fluxo e limitações.

## Preparar o ambiente

Na raiz do repositório, com Python 3.10 ou superior:

```bash
make setup
```

Em Codespaces use o fluxo completo:

```bash
make setup-codespace
make run
```

Configure `OPENAPI_TOKEN` no ambiente ou como segredo do Codespaces. Os comandos
`make setup-codespace`, `make run` e `make restart`
também aceitam `OPENAI_API_KEY` e, se nenhum token estiver definido no ambiente
ou em `.env`, solicita a chave sem eco no terminal, sem
compartilhar seu valor. A aplicação não lê o arquivo diretamente; o Make faz a
validação antes de iniciá-la.
`OPENAI_BASE_URL` é opcional; a disponibilidade do modelo padrão `gpt-6-luna`
depende do provedor configurado.

## Testar e iniciar

```bash
make test
make run
```

Abra a porta 8501. Converse com o agente e anexe os documentos quando ele solicitar.
Teste com dados sintéticos. Testes automatizados não comprovam a disponibilidade
da API nem uma execução real no Codespaces.

O [dev container](../../.devcontainer/devcontainer.json) usa Make no início e
encaminha a porta `8501`. Não compartilhe a porta nem use dados reais: a
autenticação local é para testes e não substitui segurança de produção.

Para a extensão de navegador, consulte o [guia da extensão](03_comece_aqui_extension.md).
