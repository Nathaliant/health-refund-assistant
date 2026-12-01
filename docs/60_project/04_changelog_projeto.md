# Changelog e versionamento

Registro de alterações relevantes do projeto. Consulte o histórico Git para os
detalhes de cada commit.

## Não lançado

### Entrega

- `entrega/01_caderno_projeto.pdf` foi substituído por uma versão diagramada em
  4 páginas, com resultados por caso (C01–C05), exemplo real de falha da v1,
  benchmark ampliado, tabela de riscos e mitigações e próximos passos. A seção
  de análise da evidência passa a registrar que v1 e v2 foram medidas sobre
  bases diferentes (35 e 45 campos) e que a comparação do prestador é tolerante, que a comparação do prestador é tolerante e
  incorpora a referência ao apêndice C01–C15 com as correções de `b4d94a1`.

### Testes ponta a ponta

- A suíte passa a exercer a jornada completa do usuário, incluindo conversação,
  upload e recuperação de erro com storage temporário. Novo `make test-e2e`
  abre Chromium via Playwright para validar login, anexo, resposta e logout; a
  tela também corrige os nomes invertidos das abas de autenticação. Anexos
  vazios, acima de 25 MB, corrompidos ou com conteúdo disfarçado são rejeitados
  antes de alterar o estado da conversa ou chamar o agente. Cenários de bypass
  verificam PIN incorreto, conta existente, instrução maliciosa, acesso ao chat
  sem login, troca de usuário após upload pendente e isolamento de exportações.

### Segurança e extração v4.4

- Contas existentes não podem ser recriadas para trocar o PIN, credenciais padrão
  e cadastro público exigem flags explícitas e o logout descarta anexos
  pendentes. Importações do plano ficam segregadas por usuário autenticado.
- O prompt `vlm_extractor/v4.4` distingue CNPJ/CPF de CRM/CRP e data de
  pagamento/emissão de data da sessão. Em 20 recibos públicos sintéticos,
  processados pela interface real e pelo VLM local, houve 163 acertos de 180
  campos (90,6%); valor, profissional, serviço, registro e data da sessão foram
  consistentes, e CNPJ de documento profissional permaneceu o principal ponto
  de revisão. Um lote posterior baseado nos layouts oficiais brasileiros — 10
  DANFSe v2.0 e 10 Recibos Eletrônicos Receita Saúde — atingiu 180/180 campos
  após correção OCR condicionada para número da NFS-e e CPF do profissional.

### Maestro conversacional

- O controlador passa a decidir o fluxo antes da IA: regras determinísticas
  escolhem a tarefa, a IA apenas auxilia mensagens ambíguas permitidas pelo
  catálogo e o resultado passa por validação de estado, anexos e evidência.
- Pedidos fora do escopo recebem recusa explicativa fixa. Evidências de outra
  nota/recibo são descartadas, status e pagamento usam somente campos
  canônicos, correspondências múltiplas são ambíguas e respostas com números,
  status, pagamento, aprovação ou previsão não sustentados são recusadas.
- Os casos C01–C15 foram preservados para os mesmos cenários de borda, mas os
  PDFs antigos genéricos foram regenerados como DANFSe v2.0 ou Receita Saúde
  sintéticos, mais próximos dos documentos oficiais usados pelo usuário.

### Documentação de testes

- `docs/40_testing/07_resultado_testes_c01_c15.md` registra a execução de
  C01–C15 em 2026-12-01 sobre a `main` com o PR #7, as melhorias priorizadas da
  checagem, a análise caso a caso, 29 testes de alteração (mutação), achados
  na plataforma, novos casos sugeridos (C16–C26) e o novo erro de Windows em
  `test_review_labels_v2.py`.

### Treinamento visual v2

- O fluxo de treino passa a coletar labels autenticadas por Playwright e
  confrontar cada região com o modelo visual local. O relatório privado inclui
  assinatura das anotações, tipo sugerido, conferência da transcrição e
  confiança; divergências bloqueiam `dataset_v2`. O prompt
  `treinamento_visual/extract_v2.txt` reforça a classificação semântica dos
  campos.

### Versão declarada

- **0.4.10**: a validação de descrição (`plan/field_validation.py`) passa a
  reprovar descrições genéricas como "serviços prestados", "prestação de
  serviços", "diversos", "outros" e "não informado", e textos que repetem uma
  única letra; conectivos ("de", "e") não impedem a detecção. Campos preenchidos
  só com espaços passam a contar como ausentes em `campos_incompletos`.
  `__version__` alinhado com `pyproject.toml`. Proposta de ajustes nos testes
  C01–C15 registrada em `docs/40_testing/06_melhorias_testes_c01_c15.md`.

- **0.4.9**: validações adicionais do documento fiscal. A avaliação confere
  formato e dígitos verificadores do CNPJ/CPF do prestador (incluindo o CNPJ
  alfanumérico da Receita Federal) e expõe a evidência `identificacao_prestador`;
  novas regras determinísticas de plausibilidade reprovam conteúdo inválido em
  `campos_invalidos` (nome, registro profissional e descrição); a descrição do
  serviço passa por classificação adicional por IA (`validacao_descricao/v1.0`)
  e o prompt de extração `vlm_extractor/v4.3` reforça a captura literal dos
  campos. A interface alerta identificação fiscal inválida, malformada ou
  ausente. As checagens não consultam cadastros externos.

- **0.4.8**: corrigido o fluxo de anexos do chat. Arquivos selecionados permanecem
  visíveis até o processamento, uploads idênticos do plano não geram cópias e
  pedidos para enviar arquivos/JSON iniciam a importação corretamente. Após a
  importação da exportação, a conversa avança imediatamente para o envio da
  nota; expressões como “nota fiscal” não são mais interpretadas como o número
  da nota e não localizam registros arbitrários. Nova intenção
  `atualizar_exportacao` (prompt `agente_conversacional/v1.2`) permite enviar
  exportações do plano a qualquer momento; as exportações são combinadas e,
  para o mesmo pedido, prevalece o registro da importação mais recente.

- **0.4.7**: correção de caminhos do pacote Chrome. O ZIP agora preserva os
  diretórios declarados no Manifest V3, valida service worker, popup e content
  scripts antes da publicação e entrega a extensão na versão 1.1.1.

- **0.4.6**: CI/CD da extensão Chrome gera pacote ZIP Manifest V3, checksum
  SHA-256 e ambos como artefatos da workflow. Em tags `v*.*.*`, ZIP e checksum
  são anexados à release. `make build-extension` continua produzindo a pasta
  descompactada para modo desenvolvedor.

- **0.4.5**: interface principal convertida para chat único. Importação de
  exportação e envio de PDF aparecem somente quando o agente solicita. Respostas
  neutras de encaminhamento foram movidas para `agente_conversacional/v1.1`;
  a classificação continua usando GPT-6 Luna com fallback determinístico.
  142 testes locais passaram.

- **0.4.4**: correção de reinício seguro no Codespaces. O startup agora encerra
  somente processos Streamlit desta aplicação na porta 8501 e inicia o código
  mais recente do checkout. Inclui `make restart`, execução automática no
  `postStartCommand` e teste de dispatch da ferramenta.

- **0.4.3**: a esteira de treinamento respeita o gate de consentimento sem
  bloquear o CI. Quando o consentimento está pendente, o workflow registra o
  motivo e pula treino, avaliação e conversão; dados privados só são processados
  após aprovação explícita.

- **0.4.2**: correções da esteira GitHub Actions e da toolbox. A operação
  `build_extension` recebe corretamente nenhum argumento quando chamada pelo
  CLI, o workflow de treino usa `PYTHONPATH=src` e foi adicionado teste de
  regressão para o dispatch. Todos os 139 testes locais passaram.

- **0.4.1**: autenticação local baseada em arquivo com usuário padrão de teste
  `Fernando Pimenta Quinino` e regras D-2/365 ativadas conforme a definição
  operacional acordada. D-2 exige D-2 dias em relação à importação e cobertura
  da exportação; 365 dias bloqueia novo pedido sem candidato localizado.
  O Codespaces instala Make, CMake e ferramentas de compilação antes do setup.

- **0.4.0**: implementação da evolução registrada nos insights do projeto.
  Inclui contrato central das tarefas, categoria não mapeada, autenticação local
  por usuário/PIN, memória e trilha JSONL por usuário, rastreamento na UI,
  regras D-2/365 opt-in, exportação/reimportação individual e testes sintéticos
  por grupo. Os recursos locais não substituem segurança de produção.

- **0.3.7**: consolidação do plano de evolução baseado nos insights do projeto.
  Os itens foram confirmados e transformados em critérios de implementação no
  plano `docs/60_project/05_plano_evolucao_insights.md`.

- **0.3.6**: correções finais de distribuição e observabilidade. O workflow de
  extensão passa a observar os caminhos Python atuais, o Label Studio usa
  telemetria somente por opt-in explícito e o repositório ganha validação
  automática de smoke da aplicação em ambiente Linux.

- **0.3.5**: auditoria final, Makefile sem duplicatas, scripts Shell removidos,
  prompts ativos validados e operação centralizada na toolbox Python.

- **0.3.4**: auditoria DRY/KISS concluída, prompts ativos estruturados,
  reset seguro de anexos pendentes, operações movidas para `src/toolbox/`,
  shell scripts operacionais removidos e Makefile como fluxo principal.

- **0.3.3**: auditoria documental e de prompts concluída; estado pendente
  isolado em nova conversa, prompts ativos padronizados e documentação operacional
  centralizada no Makefile.

- **0.3.2**: correções de auditoria; exportação pendente removida em nova
  conversa, prompts ativos padronizados com entrada/tarefa/saída/guardrails,
  registro básico de ferramentas do agente e comandos Makefile documentados
  nas guias operacionais.

- **0.3.1**: correções de consistência documental, Makefile principal,
  padronização dos prompts ativos, limpeza de estado pendente e registro
  explícito de ferramentas do agente.

- **0.3.0**: separação correta entre GPT-6 Luna para tarefas textuais e
  modelo SmolVLM GGUF para visão, runtime llama.cpp no Codespaces, avaliação
  reservada de adaptadores e ativação automática somente após aprovação.

- **0.2.0**: interface conversacional, estados de tarefa com interpretação
  estruturada GPT-6 Luna, anexos naturais, reorganização do repositório e
  pipelines de extensão/treinamento visual.

### Adicionado

- Contrato central em `json/config/agent_tasks.json`, tarefa
  `categoria_nao_mapeada`, autenticação local com PIN hash, memória por usuário,
  trilha JSONL privada e painel local de auditoria na interface.

- Exportação de análise individual em JSON e reimportação validada pelo
  assistente, além de regras D-2 e 365 ativáveis somente por configuração
  confirmada.

- Matriz sintética com cinco casos por grupo funcional e guardrails críticos
  para classificação desconhecida, prompt injection e acesso entre usuários.

- Plano de evolução consolidado em
  `docs/60_project/05_plano_evolucao_insights.md`, com confirmações do estado
  atual, fases de implementação, critérios de aceite, guardrails e matriz mínima
  de cinco casos por grupo.

- Workflow `containers.yml` para validar o JSON do devcontainer e iniciar a UI
  Streamlit em modo headless em um runner Linux durante pushes e pull requests.

- Configuração opcional de telemetria do Label Studio no `.env.example`, com
  ativação separada por `LABEL_STUDIO_TELEMETRIA=true` e DSNs explícitos.

- Dependências organizadas em `requirements/` por ambiente e `Makefile` com
  comandos para setup, testes, ingestão, labels, treino, conversão, extensão e limpeza.

- UI conversacional do assistente com estados da tarefa, anexos naturais,
  solicitação progressiva de documento/exportação e documentação dos casos de uso.

- Organização do repositório: scripts operacionais em
  `src/treinamento_visual/scripts/`, adaptadores em `models/adapters/` e testes
  por domínio em `tests/unit/10_application/`, `tests/unit/20_training/` e
  `tests/unit/30_toolbox/`.
- Extensão Chrome consolidada em `src/extension/`; `build_extension.sh` gera
  a cópia instalável sem manter uma segunda implementação na raiz.

- Pipeline Git para treino visual: workflow acionado por push, consentimento
  explícito de dados anonimizados, exportação segura do Codespaces e artefato
  de adaptador no GitHub Actions.
- Teste comparativo mostrou que os adaptadores curtos não devem ser ativados:
  o adaptador melhorado chegou a alucinar campos fictícios e repetir tokens
  visuais no documento reservado.

- Pipeline Git para treino visual: workflow acionado por push, consentimento
  explícito de dados anonimizados, exportação segura do Codespaces e artefato
  de adaptador no GitHub Actions.

- Pipeline de conversão do modelo visual para artefatos GGUF/mmproj, com
  ambiente separado, modelo leve SmolVLM, exportação LoRA MLX e execução
  automática ao iniciar um Codespace.
- Comutador `LOCAL_VLM_MODEL`/`LOCAL_VLM_ADAPTER` para avaliar modelos locais
  sem alterar o comportamento padrão da API remota.

- Configuração inicial de campos e transcrição por região e preparação de
  referências locais de tarefas para o Label Studio; isolamento de rede e
  integração de importação/exportação ainda pendentes.
- Ingestão local de PDFs e imagens JPG/PNG para treinamento visual: renderização
  dos PDFs a 300 DPI e OCR com palavras, caixas e linhas em área ignorada.
- Ambiente isolado e dependências fixadas para o conversor GGUF; a ajuda foi
  verificada, mas a conversão do modelo visual ainda não foi testada.
- Estrutura inicial do treinamento visual em `src/treinamento_visual/`, com
  pastas privadas para dados e modelos; as etapas ainda não estão implementadas.
- Preparação local de páginas de PDFs e conferência de anotações LabelMe para
  dataset visual, em `src/anotacao_documentos/`, com guia de privacidade,
  modelo sugerido e uso posterior em avaliação ou treino.
- Prompts versionados de extração `v4.2`, revisão `v1.1`, mapeamento `v1.2`
  e resposta `v1.2`; extração inclui trechos da IA para revisão humana.
- Prompts de extração `v4.1` e de mapeamento `v1.1`, sem duplicar o formato JSON.
- Instruções do Copilot para preservar a organização, os contratos e os padrões.
- Esta política de changelog e versionamento.

### Alterado

- O setup dos ambientes virtuais agora garante `pip` com `ensurepip`, aceita
  `PYTHON` como interpretador configurável e recupera venvs existentes sem
  `pip`, tanto no Makefile quanto no fluxo de criação do Codespaces. O treino
  seleciona MLX no macOS e PyTorch no Linux/Codespaces.

- O iniciador do Label Studio aceita telemetria apenas após opt-in; sem a
  configuração explícita, Sentry e analytics ficam desativados por padrão.

- O workflow da extensão Chrome passou a detectar mudanças na toolbox Python,
  sem referências aos scripts Shell removidos do treinamento visual.

- O vocabulário operacional passou a explicar que Sentry é externo e opcional,
  sem coletar dados privados por configuração automática.

- Label Studio isolado usa Sentry compatível; o iniciador local desativa Sentry
  e analytics, usa sandbox de rede do macOS e mantém o banco e os dados em
  `data/treinamento/`. O navegador ainda não está isolado.
- Registrada a versão do Tesseract verificada no Mac para o futuro fluxo de
  treinamento visual e a orientação de compatibilidade para o Codespace.
- Ferramentas operacionais migradas de `scripts/` para `src/toolbox/`; os comandos
  antigos foram substituídos. CI e execução local usam a mesma suíte unittest
  com fixtures versionadas, sem regenerá-las automaticamente.
- Rastreamento opcional usa unittest, retorna falhas e registra duração observada;
  logs de execução também são ignorados pelo Git.
- Cabeçalhos Python documentam objetivo, entradas, processamento e saídas.
- A interface seleciona as novas versões de extração, revisão e resposta, e o
  comando de mapeamento usa `v1.2` por padrão; contratos e prompts anteriores
  permanecem disponíveis. A IA continua a
  calcular a estimativa de pagamento, conferida de forma independente em Python.
- Guias de entrada, navegação e operação revisados; documentação histórica e
  propostas identificadas, com links JSON e limitações corrigidos.
- As tarefas de revisão, resposta e estimativa recebem, pelo código, o prompt,
  o schema JSON e um modelo gerado a partir do contrato.
- Módulos compartilhados de caminhos, contratos e prompts foram organizados em
  `src/health_refund_assistant/core/`; imports, documentação e testes foram atualizados.

### Compatibilidade

- Imports antigos `health_refund_assistant.paths`,
  `health_refund_assistant.json_contracts` e
  `health_refund_assistant.prompt_library` devem ser atualizados para os módulos
  correspondentes em `health_refund_assistant.core`.

## Histórico anterior

O commit `1695929` registra a reorganização do assistente, a estimativa de
processamento, os testes e a documentação. O histórico anterior está no Git;
não há release ou tag de versão registrada neste changelog.

## Política de versões

- A aplicação usa `MAJOR.MINOR.PATCH` (SemVer). A versão atualmente declarada é
  `0.4.10` em `pyproject.toml` e `src/health_refund_assistant/__init__.py`.
- Antes de `1.0.0`, `0.MINOR.0` pode incluir alterações incompatíveis ou novas
  funcionalidades; `0.MINOR.PATCH` registra correções compatíveis.
- A partir de `1.0.0`, incremente `MAJOR` para quebra de compatibilidade, `MINOR`
  para funcionalidade compatível e `PATCH` para correção compatível.
- Registre mudanças em **Não lançado** durante o desenvolvimento. Ao preparar
  uma release, escolha a versão conforme o impacto, atualize as duas declarações,
  mova as notas para uma seção com versão e data reais, valide e crie uma tag
  `vMAJOR.MINOR.PATCH`. Um commit ou push isolado não cria uma release.
- A extensão Chrome, os prompts e os schemas têm versões próprias; não os
  incremente automaticamente junto com a versão da aplicação.
