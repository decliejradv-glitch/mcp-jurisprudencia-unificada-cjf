# Changelog

Todas as mudanças relevantes deste projeto ficam registradas aqui.
O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa
[versionamento semântico](https://semver.org/lang/pt-BR/).

## [0.2.2] - 2026-12-07

### Corrigido
- A instalação pelo arquivo `.mcpb` ainda falhava no Windows com "O arquivo já está sendo usado
  por outro processo (os error 32)", agora ao instalar o pacote `pywin32`, que o SDK do MCP pede
  no Windows mas só usa do lado cliente. O `pywin32` saiu da instalação (`override-dependencies`)
  e o conector carrega o SDK sem ele (`_sem_pywin32.py`). Nenhum pacote restante traz programas
  ou DLLs próprios fora do lugar padrão, que era o que o antivírus segurava.
- O Python fica fixo na versão 3.13 (`.python-version`), em vez da mais nova que o uv achar.
- Saiu o extra `[cli]` do SDK do MCP (ferramentas de desenvolvedor), com menos pacotes a instalar.

### Adicionado
- Teste no Windows de verdade a cada mudança (job `windows`): instala do zero, confere que o
  `pywin32` não entrou e abre o servidor como o Claude Desktop abre (`scripts/teste_instalacao.py`).

## [0.2.1] - 2026-12-06

### Corrigido
- A instalação pelo arquivo `.mcpb` falhava no Windows com "O arquivo já está sendo usado por
  outro processo (os error 32)" ao compilar o pacote. O conector não é mais compilado nem
  instalado como pacote: o uv instala só as dependências e o código roda direto de `src/`
  pelo novo `servidor.py`. A configuração manual passa a usar `uv run python servidor.py`.

## [0.2.0] - 2026-12-06

Adoção do padrão comum v1, compartilhado com o conector do TJTO (`mcp-jurisprudencia-tjto`).

### Mudanças incompatíveis
- Ferramentas renomeadas com o sufixo do portal: `buscar_jurisprudencia_cjf`, `busca_semantica_cjf`,
  `ler_decisao_cjf`, `buscar_similares_cjf`, `verificar_citacao_cjf` e `listar_tribunais_cjf`.
- Parâmetros renomeados: `query` → `termo`; `limite` → `resultados_por_pagina`;
  `incluir_estatisticas` → `contagens`; `relatores` → `magistrados`; `tipos` → `tipo`
  (valores `acordaos`, `decisoes_monocraticas`, `sumulas`); `numero_ou_doc_id` → `id_ou_numero`;
  `doc_id` (em similares) → `id`.
- As ferramentas devolvem texto em Markdown no layout comum (cabeçalho, linha de filtros, linha de
  sintaxe, fichas com rótulos padrão, fonte e lembrete), e não mais dicionários com chaves técnicas.
- A "citação ABNT pronta" montada pelo conector saiu. No lugar, cada julgado traz a citação oficial no
  formato do botão "Copiar citação" do próprio portal, reproduzida com a mesma regra do site.

### Adicionado
- Instruções ao modelo no servidor e lembrete no fim de cada resultado: sem deduções, filtros só a pedido,
  palavras da pessoa, zero resultados sem refazer buscas, seções separadas para o que é de fora do portal.
- Linha de filtros com o TRF1 declarado como "padrão do conector" e linha com a sintaxe do portal.
- Corte de ementa que mantém começo e final (60/40) com aviso do conector; `tamanho_maximo_ementa`
  (100 a 8000, padrão 4000) e `modo: "resumo"`.
- Resiliência: fila única com intervalo e variação aleatória, cache de 10 minutos (até 200 itens),
  orçamento de consultas por janela, disjuntor em 403/429/página HTML com horário de retorno em Brasília,
  limite por requisição de 20 s e prazo total de 45 s por chamada, devolvendo o que já foi lido.
- Configuração por ambiente: `CJF_ORCAMENTO`, `CJF_JANELA_S`, `CJF_PAUSA_BLOQUEIO_MIN`, `CJF_TIMEOUT_S`,
  `CJF_PRAZO_TOTAL_S` (e `user_config` no instalador).
- Datas em DD/MM/AAAA, DD-MM-AAAA ou AAAA-MM-DD, com recusa de data inexistente e período invertido;
  ponta faltante completada e mostrada na linha de filtros.
- `verificar_citacao_cjf` para no primeiro achado e informa a cobertura (textos de fato conferidos).
- `ler_decisao_cjf` lê o inteiro teor em partes (`a_partir_de`, `tamanho`).
- `title` em português e anotações `readOnlyHint`, `openWorldHint` e `idempotentHint` em todas as ferramentas.
- Instalador `.mcpb` (tipo `uv`), `scripts/teste_real.py` e GitHub Actions (testes a cada push, teste
  semanal no portal real e instalador anexado a cada release).
- Versão definida só no `pyproject.toml`, com teste que falha se outro arquivo divergir.

### Corrigido
- A ementa longa era cortada só no final, perdendo dispositivo e valores.
- O aviso de zero resultados levava o modelo a refazer buscas e acrescentar termos por conta própria.
- Descrição duplicada (expressão solta) em `busca_semantica`.

## [0.1.0] - 2026-12-06

### Adicionado
- Primeira versão: busca textual e semântica na API JSON do portal novo, leitura de decisões,
  precedentes similares, verificação de citação e lista de tribunais.
