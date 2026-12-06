# MCP Jurisprudência Unificada (CJF)

Servidor [MCP](https://modelcontextprotocol.io) que permite ao Claude pesquisar a
**Jurisprudência Unificada da Justiça Federal**, no portal oficial
[jurisprudencia.cjf.jus.br](https://jurisprudencia.cjf.jus.br/?tribunal=trf1), em
linguagem natural: busca textual com operadores, busca semântica, filtro de
tribunal (TRF1 por padrão), leitura integral de decisões, precedentes similares
e verificação de citações antes de colocá-las numa peça.

Inspirado na arquitetura do
[MCP-TRF1-Jurisprudencia](https://github.com/fxbarros/MCP-TRF1-Jurisprudencia),
que consulta o portal antigo. Este projeto usa a API JSON do portal novo, sem
raspagem de HTML. O estudo completo está em
[`docs/ENGENHARIA_REVERSA.md`](docs/ENGENHARIA_REVERSA.md).

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `buscar_jurisprudencia` | busca textual com operadores (E, OU, NÃO, ADJ, PROXn, COM, MESMO) e filtros de tribunal, tipo, órgão julgador, classe, UF, relator, período, número do processo e ordenação |
| `busca_semantica` | descreva o caso com suas palavras; o portal encontra decisões de sentido próximo (até 150) |
| `ler_decisao` | decisão completa pelo número CNJ ou `doc_id`: ementa e dispositivo integrais, metadados, link do inteiro teor e citação ABNT |
| `buscar_similares` | precedentes semelhantes a uma decisão já encontrada |
| `verificar_citacao` | confere se um trecho aparece literalmente na decisão antes de citá-lo entre aspas |
| `listar_tribunais` | códigos aceitos no filtro de tribunal |

**Tribunais:** `TRF1` (padrão), `TRF2`, `TRF3`, `TRF4`, `TRF5`, `TRF6`, `STJ`,
`STF`, `TNU`, `JEF1`, `CJF`. Passe `tribunais=[]` para pesquisar em todos.

### Operadores (diferenças em relação ao portal antigo)

| Query | Efeito |
|---|---|
| `desapropriação indireta` | **espaço = E** (no portal antigo era expressão exata) |
| `desapropriação ADJ indireta` ou `"desapropriação indireta"` | expressão exata |
| `termo1 OU termo2` | qualquer um |
| `termo1 NÃO termo2` | exclui o segundo |
| `termo1 PROX5 termo2` | até 5 palavras de distância |
| `termo1 COM termo2` | no mesmo campo |
| `termo1 MESMO termo2` | no mesmo campo, incluindo o inteiro teor |

Não há truncamento por radical (`desapropria$` é lido literalmente). Para
variações, use `OU` ou a busca semântica.

## Exemplos de uso no Claude

- *Busque acórdãos da Terceira Turma do TRF1 sobre desapropriação indireta julgados desde 2024, mais recentes primeiro.*
- *Tenho um cliente cujo imóvel foi ocupado pelo DNIT para obra de rodovia, sem indenização. Encontre precedentes do TRF1 e do STJ.*
- *Leia a decisão 1026464-33.2024.4.01.3300 e me dê a citação ABNT.*
- *Antes de eu citar, verifique se este trecho está na ementa: "…".*
- *Quantos acórdãos do TRF1 sobre improbidade administrativa existem por turma?* (estatísticas)

## Requisitos

- Python 3.12+ e [uv](https://docs.astral.sh/uv/)
- Claude Desktop e/ou Claude Code (o servidor roda no seu computador)

## Instalação

```bash
git clone https://github.com/decliejradv-glitch/mcp-jurisprudencia-unificada-cjf.git
cd mcp-jurisprudencia-unificada-cjf
uv sync
uv run pytest -q          # opcional: 26 testes, sem acesso à rede
```

### Claude Desktop

Em `claude_desktop_config.json` (Configurações → Desenvolvedor → Editar configuração):

```json
{
  "mcpServers": {
    "jurisprudencia-cjf": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/mcp-jurisprudencia-unificada-cjf", "run", "jurisprudencia-cjf-mcp"]
    }
  }
}
```

No Windows, use o caminho com barras duplas (`C:\\Users\\voce\\mcp-jurisprudencia-unificada-cjf`).
Feche totalmente o Claude Desktop e abra de novo.

### Claude Code

```bash
claude mcp add --scope user jurisprudencia-cjf -- uv --directory /caminho/para/mcp-jurisprudencia-unificada-cjf run jurisprudencia-cjf-mcp
```

## Configuração (bloco `env`)

| Variável | Padrão | Efeito |
|---|---|---|
| `CJF_BACKEND` | `httpx` | `httpx`: requisições diretas. `navegador`: Chromium do Playwright, se o portal recusar requisições diretas |
| `CJF_HEADLESS` | `1` | `0` mostra a janela do navegador |
| `CJF_INTERVALO` | `0.5` | intervalo mínimo entre requisições, em segundos |
| `CJF_USER_AGENT` | identifica o projeto | cabeçalho User-Agent |
| `CJF_BASE_URL` | `https://jurisprudencia.cjf.jus.br` | endereço do portal |

Para o modo navegador: `uv sync --extra navegador` e `uv run playwright install chromium`.

## Arquitetura

```
mcp-jurisprudencia-unificada-cjf/
├── pyproject.toml
├── docs/ENGENHARIA_REVERSA.md     # estudo do original + mapa da API nova
├── src/jurisprudencia_cjf_mcp/
│   ├── server.py                  # 6 ferramentas MCP (FastMCP)
│   ├── client.py                  # cliente da API (httpx ou navegador)
│   └── models.py                  # decisão, datas, ABNT, normalização
└── tests/                         # transporte simulado + fixtures
```

Cada busca é **uma** requisição `POST /api/jurisprudencia/pesquisar` (ou
`/pesquisa-semantica`) com corpo JSON idêntico ao que o próprio portal envia.
`ler_decisao` localiza o documento e busca ementa, dispositivo e inteiro teor
pelo endpoint de campos, que devolve o texto sem corte.

## Avisos importantes

- **Chat JurIA não incluído.** O portal restringe a JurIA a servidores da
  Justiça Federal, do STJ e do STF, com login institucional. Este projeto não
  acessa nem tenta contornar essa restrição.
- **Anti-alucinação.** Ementas e dispositivos vêm do índice oficial. Antes de
  citar entre aspas, rode `verificar_citacao`. O inteiro teor só é conferido
  quando o portal o fornece; caso contrário, confira no link `url_inteiro_teor`.
- **API não documentada.** O projeto usa a API interna do portal, que pode
  mudar sem aviso. Se o portal passar a recusar acesso automatizado, o
  servidor informa o bloqueio em vez de insistir.
- **Uso responsável.** Consultas pontuais de pesquisa jurídica; nada de
  varredura em massa do acervo.

## Roteiro

- [ ] Autocompletar de relatores e órgãos (`/api/jurisprudencia/sugestoes/{campo}`)
- [ ] Chat JurIA, apenas se o CJF ampliar o acesso, usando o token do próprio usuário autorizado
- [ ] Teste de integração opcional contra o portal (marcado e desligado por padrão)

## Licença

Distribuído sob a licença MIT (veja o arquivo `LICENSE`). Uso por sua conta e risco, sem garantias.
