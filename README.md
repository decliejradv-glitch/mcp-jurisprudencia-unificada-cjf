# Jurisprudência Unificada CJF para o Claude

> **Projeto independente e não oficial.** Não é mantido nem endossado pelo Conselho da Justiça Federal (CJF) nem por nenhum tribunal. Os dados vêm do portal público <https://jurisprudencia.cjf.jus.br/>; confira sempre o documento original antes de citar. Uso por sua conta e risco, sem garantias.

Conector (servidor [MCP](https://modelcontextprotocol.io)) que permite ao Claude pesquisar a **Jurisprudência Unificada da Justiça Federal**: TRF1 a TRF6, STJ, STF, TNU, Turmas Recursais e o Colegiado do CJF, numa só base. Por padrão, consulta o **TRF1**.

## O que faz

Depois de instalado, basta pedir ao Claude em linguagem natural, por exemplo:

- "Busque acórdãos da Terceira Turma do TRF1 sobre desapropriação ADJ indireta julgados desde 2024, mais recentes primeiro."
- "Tenho um cliente cujo imóvel foi ocupado pelo DNIT para obra de rodovia, sem indenização. Faça uma busca semântica no TRF1 e no STJ."
- "Leia a decisão 1026464-33.2024.4.01.3300 e me dê a citação oficial."
- "Antes de eu citar, verifique se este trecho está na decisão: '…'."
- "Quantos julgados sobre improbidade administrativa existem por tribunal?" (contagens)

Cada resposta traz, nesta ordem: o total encontrado, o tempo da consulta, a **linha de filtros** (com o TRF1 marcado como "padrão do conector"), a sintaxe do portal, a ficha de cada julgado (processo, tribunal, classe, relator(a), órgão julgador, datas, **citação oficial**, ementa, link e id) e a fonte.

**Citação oficial.** O portal tem um botão "Copiar citação" que monta a citação no próprio site a partir dos dados do documento, no formato `(AC 1026464-33.2024.4.01.3300, Relator(a): …, TRF 1ª Região - TERCEIRA TURMA, julgado em 19-11-2026, PJe 19/11/2026 PAG.)`. A API não entrega essa citação pronta; o conector a reproduz com a mesma regra do site, sem completar nem corrigir dados, e manda o Claude transcrevê-la literalmente.

## Onde funciona

| Versão do Claude | Funciona? |
|---|---|
| Claude Desktop (Windows e Mac) | ✅ Sim, com o instalador ou a instalação manual |
| Claude Code (terminal, VS Code, JetBrains) | ✅ Sim, com a instalação manual |
| Outros programas compatíveis com MCP | ✅ Sim, com a instalação manual |
| claude.ai no navegador | ❌ Não |
| Aplicativo do Claude no celular | ❌ Não |

Por quê: este conector roda **dentro do seu computador** e consulta o portal a partir da sua internet. O claude.ai e o aplicativo de celular só aceitam conectores remotos, hospedados num servidor na internet.

## Como instalar

### Claude Desktop: o jeito mais fácil

1. Instale o [Claude Desktop](https://claude.ai/download) (Windows ou Mac), se ainda não tiver.
2. Baixe o arquivo **`mcp-jurisprudencia-unificada-cjf.mcpb`** na página de [Releases](../../releases) deste repositório.
3. Dê dois cliques no arquivo (ou, no Claude Desktop, vá em **Configurações → Extensões** e arraste o arquivo para lá) e clique em **Instalar**.
4. Abra uma conversa nova e peça uma pesquisa no TRF1.

Não é preciso instalar mais nada: na primeira execução, o próprio Claude Desktop prepara o Python e as dependências do conector (por isso a primeira pesquisa pode demorar um pouco mais). Na tela da extensão dá para ajustar o limite de consultas e os prazos; os padrões já são os recomendados.

Se você já tinha instalado o conector pela instalação manual, apague a entrada `"jurisprudencia-cjf"` do `claude_desktop_config.json` antes, para as ferramentas não aparecerem em dobro.

### Instalação manual (para quem já usa o uv)

Requisitos: [uv](https://docs.astral.sh/uv/) (ele baixa o Python 3.12+ sozinho).

```bash
git clone https://github.com/decliejradv-glitch/mcp-jurisprudencia-unificada-cjf.git
cd mcp-jurisprudencia-unificada-cjf
uv sync
```

**Claude Desktop:** em Configurações → Desenvolvedor → Editar configuração, acrescente em `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "jurisprudencia-cjf": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/mcp-jurisprudencia-unificada-cjf", "run", "python", "servidor.py"]
    }
  }
}
```

No Windows, use o caminho completo do `uv.exe` e barras duplas (`C:\\Users\\voce\\mcp-jurisprudencia-unificada-cjf`). Se o Claude Desktop for o da Microsoft Store, o arquivo fica em `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Roaming\Claude\` e pode ser preciso apontar `UV_PYTHON_INSTALL_DIR` (no bloco `env`) para uma pasta fora de `AppData`. Feche totalmente o Claude Desktop (ícone na bandeja → Sair) e abra de novo.

**Claude Code:**

```bash
claude mcp add --scope user jurisprudencia-cjf -- uv --directory /caminho/para/mcp-jurisprudencia-unificada-cjf run python servidor.py
```

**Atualizando da 0.1.x:** a 0.2.0 renomeou as ferramentas e os parâmetros (veja o [CHANGELOG](CHANGELOG.md)). Basta atualizar o código (`git pull` e `uv sync`) e reiniciar o Claude Desktop; a configuração não muda.

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `buscar_jurisprudencia_cjf` | busca textual com operadores e filtros de tribunal, tipo, órgão julgador, classe, UF, relator(a), período, número do processo, referência legislativa e ordenação |
| `busca_semantica_cjf` | descreva o caso com suas palavras; o portal acha decisões de sentido próximo (até 150) |
| `ler_decisao_cjf` | decisão completa pelo número CNJ ou id: ementa e dispositivo inteiros, metadados, citação oficial, link e inteiro teor em partes, quando o portal o fornece |
| `buscar_similares_cjf` | julgados semelhantes a uma decisão já encontrada |
| `verificar_citacao_cjf` | confere se um trecho aparece literalmente na decisão antes de citá-lo entre aspas |
| `listar_tribunais_cjf` | códigos aceitos no filtro de tribunal |

Parâmetros comuns (mesmos nomes do conector do TJTO): `termo`, `tipo` (`acordaos`, `decisoes_monocraticas`, `sumulas`), `data_inicio`, `data_fim`, `numero_processo`, `ordenacao` (`relevancia`, `recentes`, `antigos`), `pagina`, `resultados_por_pagina`, `contagens`, `modo` (`completo`, `resumo`), `tamanho_maximo_ementa` (100 a 8000, padrão 4000), `classes`, `orgaos_julgadores`, `magistrados`.

**Tribunais:** `TRF1` (padrão), `TRF2`, `TRF3`, `TRF4`, `TRF5`, `TRF6`, `STJ`, `STF`, `TNU`, `JEF1`, `CJF`. Peça "todos os tribunais" (ou `tribunais=[]`) para ampliar.

**Datas:** `DD/MM/AAAA`, `DD-MM-AAAA` ou `AAAA-MM-DD`. Data inexistente e período invertido são recusados. Se vier só uma ponta, o conector completa a outra (01/01/1900 ou hoje) e mostra isso na linha de filtros.

## Dicas de busca

Neste portal, **espaço entre palavras = E** (no conector do TJTO é o contrário: espaço = OU).

| Termo | Efeito |
|---|---|
| `desapropriação indireta` | as duas palavras, em qualquer lugar do documento |
| `desapropriação ADJ indireta` ou `"desapropriação indireta"` | expressão exata |
| `termo1 OU termo2` | qualquer um |
| `termo1 NÃO termo2` | exclui o segundo |
| `termo1 PROX5 termo2` | até 5 palavras de distância |
| `termo1 COM termo2` | no mesmo campo |
| `termo1 MESMO termo2` | no mesmo campo, incluindo o inteiro teor |

Não há truncamento por radical (`desapropria$` é lido literalmente): para variações, use `OU` ou a busca semântica. Os operadores vão em MAIÚSCULAS. O conector nunca reescreve o termo pesquisado.

## Limites e cuidados

- **Ementas longas.** Quem corta é o conector, nunca o portal: fica o começo (ementa-síntese) e o final (dispositivo, tese, valores), com um aviso no ponto do corte. Use `ler_decisao_cjf` ou aumente `tamanho_maximo_ementa` para ler tudo.
- **Busca semântica.** Considera só os 150 documentos mais próximos; totais e contagens se referem a esse recorte.
- **Total aproximado.** Acima de 10.000 resultados, o portal só informa "mais de 10000", e o conector diz isso.
- **Inteiro teor.** O link aponta para a consulta pública do tribunal, que às vezes abre a página de busca do processo. O texto só vem quando o portal o fornece.
- **Respeito ao portal.** Uma consulta por vez (1 a 1,5 s entre elas), cache de 10 minutos, no máximo 30 consultas a cada 2 minutos, limite de 20 s por requisição e 45 s por pedido do Claude. Se o portal recusar as consultas (403, 429 ou página HTML no lugar dos dados), o conector para por 10 minutos e informa o horário de retorno; nunca tenta contornar a proteção do site. Tudo ajustável por variável de ambiente (tabela abaixo).
- **API não documentada.** O conector usa a API interna do portal, que pode mudar sem aviso. Um teste semanal no portal real avisa o mantenedor quando isso acontecer.
- **Chat JurIA não incluído.** O portal restringe a JurIA a servidores da Justiça Federal, do STJ e do STF, com login institucional. O conector não acessa nem tenta contornar essa restrição.
- **Uso responsável.** Consultas pontuais de pesquisa jurídica; nada de varredura em massa do acervo.

| Variável | Padrão | Efeito |
|---|---|---|
| `CJF_ORCAMENTO` | `30` | consultas permitidas por janela |
| `CJF_JANELA_S` | `120` | tamanho da janela, em segundos |
| `CJF_PAUSA_BLOQUEIO_MIN` | `10` | pausa após recusa do portal, em minutos |
| `CJF_TIMEOUT_S` | `20` | limite por requisição, em segundos |
| `CJF_PRAZO_TOTAL_S` | `45` | prazo por chamada de ferramenta (máximo 55) |
| `CJF_INTERVALO` | `1.0` | pausa mínima entre requisições, em segundos (mais até `CJF_VARIACAO`, padrão `0.5`) |
| `CJF_BACKEND` | `httpx` | `navegador` usa o Chromium do Playwright, sem disfarce de automação (`uv sync --extra navegador` e `uv run playwright install chromium`) |
| `CJF_USER_AGENT` | identifica o projeto | cabeçalho User-Agent |
| `CJF_BASE_URL` | `https://jurisprudencia.cjf.jus.br` | endereço do portal |

## Problemas conhecidos e corrigidos

Veja [docs/PROBLEMAS_CORRIGIDOS.md](docs/PROBLEMAS_CORRIGIDOS.md): sintoma, causa e correção de
cada problema já resolvido, como o erro "os error 32" ao instalar no Windows.

## Para desenvolvedores

```bash
uv run pytest -q                    # testes automáticos, sem acessar o portal
uv run python scripts/teste_real.py # 1 busca textual, 1 semântica, 1 leitura e 1 verificação no portal real
npx -y @anthropic-ai/mcpb pack      # gera o instalador .mcpb
```

- Estrutura: `client.py` (API, fila, cache, orçamento, disjuntor, prazos), `models.py` (decisão, datas, citação do portal), `formatacao.py` (layout comum e regras ao modelo), `resumir.py` (corte de ementa) e `server.py` (ferramentas).
- A versão é definida só no `pyproject.toml`; um teste falha se o `manifest.json` ou o `CHANGELOG.md` divergirem.
- GitHub Actions: testes a cada push e pull request; teste no portal real toda segunda às 9h (Brasília) e sob demanda, com as respostas brutas guardadas como artefato; ao publicar uma Release (tag `vX.Y.Z`), o instalador é gerado e anexado sozinho.
- Atenção: em dez/2026 o portal do CJF não respondia aos servidores do GitHub Actions (nem a outros servidores fora do Brasil). Nesse caso o teste semanal termina com um aviso, sem falhar; o teste real que vale é o `scripts/teste_real.py` rodado num computador no Brasil.
- O estudo do portal (endpoints, campos, sintaxe testada, proteção e decisões de projeto) está em [`docs/ENGENHARIA_REVERSA.md`](docs/ENGENHARIA_REVERSA.md).

## Roteiro

- [ ] Autocompletar de relatores (`GET /api/jurisprudencia/sugestoes/relator?q=…`, já mapeado), para os filtros por nome exato
- [ ] Link "Ver a busca no site" com o termo e os filtros já preenchidos (falta mapear os parâmetros de URL do portal)
- [ ] Chat JurIA, apenas se o CJF ampliar o acesso, usando o token do próprio usuário autorizado

## Licença

MIT. Veja [LICENSE](LICENSE).
