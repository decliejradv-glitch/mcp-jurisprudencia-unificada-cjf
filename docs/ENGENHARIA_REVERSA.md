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
| `GET /api/jurisprudencia/sugestoes/{tipo}?q=<texto>` | autocompletar; `tipo` em minúsculas: `processo`, `relator`, `revisor`, `relator_acordao` (outros dão 404 "Campo de sugestão desconhecido"). Ex.: `relator?q=NEY` → `["NEY BELLO", …]` | público |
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
| Ritmo | livre | fila única, 1–1,5 s entre requisições, orçamento 30/2 min, disjuntor de 10 min | uso responsável (0.2.0) |
| Testes | nenhum | 69 testes com transporte simulado + teste real semanal | regressão sem rede |
| SDK MCP | `mcp>=1.27` | `mcp>=1.27,<2` | a v2 renomeou o FastMCP |

### Riscos

1. A API é interna do portal, sem documentação pública nem garantia de
   estabilidade: nomes de campos e rotas podem mudar.
2. A proteção F5 pode passar a recusar clientes fora do navegador. O cliente
   detecta a resposta HTML e devolve `ConsultaBloqueada` com orientação, em
   vez de insistir.
3. O nome do arquivo JS do front-end muda a cada deploy; ele não é usado em
   tempo de execução, só serviu ao mapeamento.

## Parte 4 — Padrão comum v1 (versão 0.2.0)

Levantamentos feitos em 06/12/2026 no portal real, a partir de um computador
comum (User-Agent do conector, ≥ 1 s entre requisições).

### 4.1 Citação: o portal publica, mas monta no navegador

- A API **não** tem campo com citação pronta. Os únicos campos com "CITA",
  "REFER" ou "FONTE" no nome são `PROCESSO_CITACAO` (igual a `PROCESSO` nos
  casos vistos), `FONTE_PUBLICACAO` (ex.: `DJ 12/12/1991 PAG 31971`,
  `PJe 19/11/2026 PAG`) e `REF_LEGISLATIVA`. `GET /documento/{id}` não traz
  campos novos.
- O front-end tem o botão **"Copiar citação"** (aria-label "Copiar processo
  formatado"). Ele copia a ementa (ou a decisão), uma linha em branco e a
  citação montada a partir dos campos, nesta regra:

  ```
  "(" + partes.join(", ") + ".)", com as partes não vazias, nesta ordem:
    CLASSE_SIGLA (ou CLASSE cortada antes de " - ", se o " - " não estiver no início) + " " + (PROCESSO_CITACAO ?? PROCESSO)
    "Relator(a): " + (RELATOR_CONVOCADO ?? RELATOR_ACORDAO ?? RELATOR)
    órgão = ORGAO_ORIGEM + " - " + ORGAO_JULGADOR  (só ORGAO_JULGADOR se a origem for STF ou STJ;
            ORGAO_JULGADOR "CJF" vira "Colegiado do CJF")
    "julgado em " + DATA_DECISAO em DD-MM-AAAA (10 primeiros caracteres da data ISO)
    FONTE_PUBLICACAO ?? ("publicado em " + DATA_PUBLICACAO_PESQ em DD-MM-AAAA)
  ```

  Uma função auxiliar trata string vazia e "Sem Informação" como ausentes, de
  modo que o `??` também pula valores vazios. Há uma variante para listas, sem
  os rótulos "Relator(a):" e "julgado em".
- Decisão: o conector reproduz essa regra (`Decisao.citacao_do_portal`) e a
  entrega como **"Citação oficial (formato do botão "Copiar citação" do
  portal, transcrever literalmente)"**. A antiga "citação ABNT" montada pelo
  conector saiu, para não haver duas citações concorrentes.
- Risco: se o portal mudar a regra do botão, a citação do conector diverge até
  uma atualização. O teste real semanal confere que os campos usados existem.

### 4.2 Ritmo e proteção

- 12 buscas seguidas com 1 s de intervalo: todas HTTP 200 JSON, entre 0,28 e
  0,45 s, sem nenhum sinal de bloqueio (nem 403, 429 ou HTML). Documento e
  campos respondem em ~0,06 s.
- Como não se observou limite, o orçamento padrão (30 requisições a cada
  2 minutos, ou seja, uma a cada 4 s em média sustentada, com rajadas de até 30
  a 1–1,5 s) é conservador e serve de proteção contra uso em massa, não como
  medida de um limite conhecido. O disjuntor (10 min) cobre a hipótese de o F5
  passar a recusar.
- Prazos: limite de 20 s por requisição e 45 s por chamada de ferramenta (o
  Claude desiste por volta de 60 s). `ler_decisao_cjf` faz até 4 requisições;
  se o prazo acabar, devolve o que leu e avisa o que faltou.

### 4.3 Outras constatações

- O portal não respondeu (timeout de 20 s) a partir dos servidores do GitHub
  Actions nem de um ambiente de nuvem fora do Brasil; de um computador no
  Brasil, respondeu normalmente. Por isso o teste real semanal no GitHub só
  avisa quando o portal está inacessível, e o teste que vale é o local.

- O total vem como `{"value": 10000, "relation": "gte"}` acima de 10.000
  resultados; o conector escreve "mais de 10000".
- `INTEIRO_TEOR` costuma vir `null`/vazio no TRF1, e `/campo/inteiro_teor`
  devolve `{"texto": ""}`; o link `LINK_INTEIRO_TEOR` aponta para a consulta
  pública do PJe ou do arquivo do tribunal, nem sempre para o documento.
- Parâmetros de URL do front-end (para um link "ver a busca no site" já
  preenchido): ainda não mapeados; o conector aponta para
  `https://jurisprudencia.cjf.jus.br/?tribunal=trf1`.
