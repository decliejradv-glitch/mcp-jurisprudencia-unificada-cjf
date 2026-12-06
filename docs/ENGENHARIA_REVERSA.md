# Engenharia reversa: do MCP-TRF1-Jurisprudencia à Jurisprudência Unificada

Estudo feito em 06/12/2026. Parte 1 disseca o repositório de referência
([fxbarros/MCP-TRF1-Jurisprudencia](https://github.com/fxbarros/MCP-TRF1-Jurisprudencia),
commit `a041070`, de 06/11/2026). Parte 2 documenta a API do portal novo
(`jurisprudencia.cjf.jus.br`), mapeada observando o próprio front-end do portal
em uso normal. Parte 3 explica as decisões deste projeto.

---

## Parte 1 — Como o repositório original funciona

### 1.1 Visão geral

| Item | Original |
|---|---|
| Fonte | `antiga-jurisprudencia.cjf.jus.br` (portal JSF/PrimeFaces 6.2) |
| Bases | `trf1` (TRF1 + JEF1) e `colegiado` (TNU e afins) |
| Linguagem | Python 3.12+, `uv`, FastMCP (SDK `mcp` 1.x) |
| Transporte | Camoufox (padrão, desde nov/2026) ou `httpx` puro |
| Ferramentas | `buscar_jurisprudencia`, `ler_decisao`, `verificar_citacao` |
| Código | `server.py` (256 linhas) e `cjf_client.py` (740 linhas), sem testes |

### 1.2 Fluxo de uma busca (o "handshake" JSF)

O portal antigo é uma aplicação JSF: o servidor guarda a árvore de componentes
da tela e só aceita campos que existam nela. Por isso cada busca exige
2 a 4 requisições, numa sessão nova:

1. **GET `index.xhtml`** → cookie `JSESSIONID` + `javax.faces.ViewState`
   (extraído por regex do HTML).
2. **Se houver filtro avançado**: POST parcial AJAX (`Faces-Request:
   partial/ajax`) que simula o clique no checkbox `formulario:ckbAvancada`.
   Sem esse passo o JSF ignora silenciosamente os filtros, porque o painel
   avançado não existe na árvore do servidor. A resposta (XML
   `partial-response`) traz um ViewState renovado e o HTML do painel.
3. **POST do formulário** (`formulario:textoLivre`, `selectTiposDocumento`,
   `j_idt62` = fontes TRF1/JEF1, campos avançados) → HTML com até 30
   resultados, ementa e dispositivo já inline.
4. **Se página > 1 ou 50 por página**: POST parcial de paginação do
   `DataTable` do PrimeFaces (`tabelaDocumentos_first`, `_rows`).

### 1.3 Técnicas de destaque

- **Mapeamento dinâmico de campos.** Os `name` dos inputs avançados
  (`formulario:j_idt28`…) mudam a cada deploy. O cliente lê os `<label for>`
  estáveis (`proc`, `rel`, `combo_orgaos`…) no HTML do painel e associa cada
  um ao primeiro `<input>` seguinte; um dicionário fixo serve de reserva.
- **Parser por rótulos.** Cada resultado é cortado por `<table
  id="doc_N">`, os scripts PrimeFaces são removidos, as tags viram quebras de
  linha e uma máquina de estados captura o valor entre um rótulo conhecido
  ("Relator(a)", "Ementa"…) e o próximo.
- **Reconstituição de texto.** Ementa e dispositivo são re-unidos porque o
  destaque de termos quebra linhas no meio das frases; o número do processo
  aparece duas vezes (pontuado e só dígitos) e fica só o pontuado.
- **Duas vias de transporte com a mesma interface** (`abrir`, `enviar`,
  `ajax`): `httpx` direto ou o navegador Camoufox, que submete formulários
  pela própria página e serializa as consultas com um `asyncio.Lock`. O
  `stdout` do navegador é desviado para `stderr` para não corromper o canal
  do protocolo MCP.
- **Anti-alucinação.** Docstrings longas ensinam o modelo a usar os
  operadores, exigem `verificar_citacao` antes de aspas e mandam não
  inventar resultados em caso de erro. A verificação normaliza acentos,
  caixa e espaços.
- **ABNT.** Referência montada a partir dos metadados.

### 1.4 Limitações observadas

- Depende de raspagem de HTML: qualquer reforma do layout quebra o parser.
- Não expõe inteiro teor (só link para o PJe).
- Sem testes automatizados.
- O navegador padrão (Camoufox) é um Firefox modificado para mascarar
  automação; isso adiciona um download pesado e é desnecessário quando há API.
- Cobre só TRF1/JEF1 e Colegiado; o portal antigo pode ser desativado.

---

## Parte 2 — A API do portal novo (Jurisprudência Unificada)

### 2.1 Arquitetura

- Front-end Angular (`main.<hash>.js`) servido em `jurisprudencia.cjf.jus.br`.
- Back-end JSON sob `/api`, com índice **Elasticsearch** (as respostas trazem
  `_index`, `_id`, `_score`, `_source`, `highlight`, `aggregations`; o índice
  do TRF1 é `.ds-app-jurisprudencia_trf1-AAAA.MM.DD-…`).
- Base **unificada**: TRF1 a TRF6, STJ, STF, TNU, Turmas Recursais (JEF1) e CJF.
- Camada de proteção **F5 BIG-IP ASM** (requisições `/TSPD/…`), que roda
  desafios em JavaScript no carregamento da página. Nos testes, a API
  respondeu normalmente mesmo sem cookies; não foi possível testar
  requisições fora de um navegador.
- Login por **Keycloak** (`sso-2.cjf.jus.br`, realm `Gov`, cliente
  `cjf_jurisprudencia_frontend_gov`, OIDC com PKCE). A busca não exige login.

### 2.2 Endpoints

| Método e rota | Uso | Acesso |
|---|---|---|
| `POST /api/jurisprudencia/pesquisar` | busca textual | público |
| `POST /api/jurisprudencia/pesquisa-semantica` | busca semântica (até 150) | público |
| `POST /api/jurisprudencia/analytics` | registro de uso do front-end | público (não usado) |
| `GET /api/jurisprudencia/documento/{id}` | documento completo | público |
| `GET /api/jurisprudencia/documento/{id}/campo/{campo}` | `ementa`, `decisao`, `inteiro_teor` sem corte → `{"campo","texto"}` | público |
| `GET /api/jurisprudencia/similar/{id}` | precedentes semelhantes | público |
| `GET /api/jurisprudencia/sugestoes/{campo}` | autocompletar de filtros | não mapeado |
| `/api/chat`, `/api/chat/stream`, `/api/chat/sessoes`, `/api/chat/narracao`, `/chat/acesso` | Chat JurIA | **login institucional** |
| `/api/favoritos/pesquisas` | buscas salvas | login |

### 2.3 Corpo da busca (idêntico para textual e semântica)

```json
{
  "query": "desapropriação indireta",
  "filters": {"TRIBUNAL": ["TRF1"]},
  "sort": [],
  "page_size": 10,
  "current_page": 1,
  "process_number": null,
  "decision_date_start": null,
  "decision_date_end": null,
  "date_type": "DATA_DECISAO",
  "rapporteurs": [],
  "revisors": [],
  "relator_convocado": "",
  "relator_acordaos": [],
  "ref_legislativa": ""
}
```

Comportamentos confirmados em testes:

- `filters` aceita `TRIBUNAL`, `TIPO_DOCUMENTO` (`ACÓRDÃO`, `DECISÃO
  MONOCRÁTICA`), `ORGAO_JULGADOR`, `CLASSE` (sigla) e `UF`. O filtro de
  tribunal não diferencia maiúsculas e minúsculas, embora os documentos
  gravem valores irregulares (`TRF1`, `trf5`, `stj`).
- Ordenação: `[{"field": "DATA_DECISAO", "order": "desc"}]`. O formato do
  Elasticsearch (`{"DATA_DECISAO": "desc"}`) é **ignorado sem erro**.
- Datas no formato `AAAA-MM-DD`; `date_type` `DATA_DECISAO` ou `DATA_PUBLICACAO`.
- `process_number` aceita o número com ou sem pontuação.
- `rapporteurs` filtra por relator (ex.: `["NEY BELLO"]`).
- `page_size` aceita até 50.
- Totais acima de 10.000 vêm como `{"value": 10000, "relation": "gte"}`.
- A busca semântica devolve `semantic_limit: 150`: estatísticas e totais se
  referem só a esse recorte.

### 2.4 Operadores da busca textual

Botões do próprio portal: **E, OU, ADJ, NÃO, PROX, MESMO, COM**. Contagens com
`filters: {TRIBUNAL: ["TRF1"]}`:

| Query | Resultados |
|---|---|
| `desapropriação indireta` | 4.153 |
| `desapropriação E indireta` | 4.153 |
| `desapropriação ADJ indireta` | 2.488 |
| `"desapropriação indireta"` | 2.488 |
| `desapropriação PROX5 indireta` | 3.830 |
| `desapropria$` / `desapropria*` / `desapropria` | 18 (iguais) |

Conclusões: **espaço equivale a E** (no portal antigo equivalia a expressão
exata); expressão exata se faz com `ADJ` ou aspas; **não há truncamento por
radical**.

### 2.5 Campos de cada documento (`_source`)

`TIPO_DOCUMENTO, PROCESSO, PROCESSO_CITACAO, CLASSE, CLASSE_SIGLA, RELATOR,
RELATOR_ACORDAO, RELATOR_CONVOCADO, REF_LEGISLATIVA, ORGAO_JULGADOR, TRIBUNAL,
ORGAO_ORIGEM, ORIGEM, UF, DATA_DECISAO, DATA_PUBLICACAO_PESQ,
FONTE_PUBLICACAO, EMENTA, DECISAO, DECISAO_TRUNCADA, INTEIRO_TEOR,
LINK_INTEIRO_TEOR, REPRESENTATIVO_CONTROVERSIA, PRECEDENTE_RELEVANTE,
OBSERVACOES, HAS_IT3` + `fields.INTEIRO_TEOR_PREVIEW` e `highlight.EMENTA`.

- Datas vêm como meia-noite de Brasília em UTC (`T03:00:00.000Z`, ou `T02:00`
  na época do horário de verão). Converter pelo fuso, não cortar a string.
- `DECISAO` pode vir cortada nas listas (`DECISAO_TRUNCADA`); o endpoint
  `/campo/decisao` devolve o texto inteiro.
- `INTEIRO_TEOR` veio vazio nos documentos do TRF1 testados; o link aponta
  para o PJe ou para o arquivo do TRF1.

### 2.6 Chat JurIA

Ao abrir o chat, o portal exibe o aviso de que a JurIA é **restrita a
servidores da Justiça Federal, do STJ e do STF** que entrem com o e-mail
institucional, e redireciona para o login. Este projeto **não acessa o chat**:
não há forma legítima de um usuário externo usá-lo, e contornar o login
violaria a restrição do próprio CJF. Se o acesso for ampliado, o caminho é
mapear `/api/chat` a partir de uma sessão autorizada e usar o token do
próprio usuário (ver Roteiro no README).

---

## Parte 3 — Decisões deste projeto

| Tema | Original | Este projeto | Motivo |
|---|---|---|---|
| Fonte | portal antigo (HTML) | API JSON do portal novo | estável, completa, sem raspagem |
| Requisições por busca | 2–4 | 1 (+1 por campo em `ler_decisao`) | sem ViewState |
| Tribunais | TRF1/JEF1/Colegiado | TRF1–6, STJ, STF, TNU, JEF1, CJF | base unificada |
| Busca semântica | não | sim | recurso do portal novo |
| Similares | não | sim | recurso do portal novo |
| Leitura | busca por número | número CNJ ou `doc_id` + campos sem corte | dispositivo integral |
| Navegador | Camoufox (anti-detecção) | opcional, Chromium do Playwright, sem disfarce | respeitar a proteção do portal |
| Ritmo | livre | intervalo mínimo configurável (0,5 s) | uso responsável |
| Testes | nenhum | 26 testes com transporte simulado | regressão sem rede |
| SDK MCP | `mcp>=1.27` | `mcp>=1.27,<2` | a v2 renomeou o FastMCP |

### Riscos

1. A API é interna do portal, sem documentação pública nem garantia de
   estabilidade: nomes de campos e rotas podem mudar.
2. A proteção F5 pode passar a recusar clientes fora do navegador. O cliente
   detecta a resposta HTML e devolve `ConsultaBloqueada` com orientação, em
   vez de insistir.
3. O nome do arquivo JS do front-end muda a cada deploy; ele não é usado em
   tempo de execução, só serviu ao mapeamento.
