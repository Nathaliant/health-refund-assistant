# Índice dos testes unitários

- `10_application/`: assistente, memória, avaliação, conciliação, prompts e interface.
- `20_training/`: OCR, Label Studio, dataset visual, exportação e modelo local.
- `30_toolbox/`: ferramentas independentes e utilitários.

Os testes de integração ficam em `tests/integration/`.

Os testes de navegador ficam em `tests/e2e/`. Eles abrem Chromium com storage
privado temporário e podem ser executados com `make test-e2e`.
